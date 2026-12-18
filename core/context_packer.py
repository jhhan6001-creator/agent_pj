"""Core PR 5: 토큰 예산 기반 컨텍스트 패커 · 실행 캐시 · 2-Strike 차단기.

1. `TokenCounter`
   - tiktoken(cl100k_base) BPE 파일이 로컬 캐시에 있으면 정확 계수(`method="tiktoken:cl100k_base"`).
   - 없으면 결정적 근사(`method="heuristic"`): 한글·CJK 1자 ≈ 1토큰, 그 외 4자 ≈ 1토큰.
     사내망에서 BPE 파일을 내려받지 못해도 호출이 멈추지 않도록 네트워크 다운로드는 기본 금지
     (`RDAX_TIKTOKEN_DOWNLOAD=1` 일 때만 허용). 근사치는 항상 "estimated" 로 표기한다.
2. `pack_context(items, budget_tokens)` — 2계층 Water-Filling 배낭
   - Stratum 0(절대 보존): 활성 CONFLICTS_WITH, BoardBaseline 잠금값, 요구사항·SignalNet 계약, 직군 안전 규칙.
     잘라내지 않는다. 예산의 70%를 넘으면 자르는 대신 `split_required=True` 와 분할 계획을 돌려준다.
   - Stratum 1: u_j = w_auth · e^(−0.45·dag_hop) · rel, 밀도 u_j / c_j 내림차순으로 남은 예산을 채운다
     (들어가지 않는 후보는 건너뛰고 더 작은 후보로 계속 채움).
   - 64-bit SimHash: 이미 채택된 본문과 해밍 거리 ≤ 8 이고 수치 토큰이 모두 같은 후보는 본문을 빼고 인용 ID 만 병합한다
     (수치가 하나라도 다르면 별개 근거로 본다). 동명 개정판은 `superseded_by` 로 구판 본문을 제외한다.
   - Lost-in-the-Middle 배치: 핵심 제약(top) → 근거(유용도 순) → 충돌·금지 규칙(end, 지시 직전).
3. `ExecutionCache` (U01) — key = SHA256(normalized_intent||input_tree_hash||generator_ver||model_id||prompt_ver||acl_scope).
   같은 근거·조건 재요청이면 LLM 을 다시 부르지 않는다. acl_scope 가 다르면 키도 달라 타인의 개인 캐시를 공유하지 않는다.
4. `TwoStrikeBreaker` — 실패 시그니처(error_class, file, symbol, line_bucket)가 연속 2회 같으면 자동 재시도를
   즉시 멈추고 담당자 판단을 요청한다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import sqlite3
import tempfile
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

log = logging.getLogger("rdax.context")

HOP_DECAY = 0.45
SIMHASH_MAX_HAMMING = 8
STRATUM0_MAX_RATIO = 0.70
TIKTOKEN_ENCODING = "cl100k_base"
_TIKTOKEN_URL = "https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken"

# Stratum 0 종류 → 배치 위치. 핵심 제약은 맨 앞, 충돌·금지 규칙은 지시 바로 앞.
STRATUM0_KINDS: dict[str, str] = {
    "baseline_lock": "top",      # BoardBaseline 잠금값
    "requirement": "top",        # Requirement 계약
    "signal_contract": "top",    # SignalNet 계약
    "key_constraint": "top",     # 과제 헌장·GPS 같은 상위 제약
    "conflict": "end",           # 활성 CONFLICTS_WITH
    "safety_rule": "end",        # 직군 안전 규칙·금지 규칙
}
STRATUM1_KINDS = ("function_slice", "datasheet_row", "footnote", "counterexample", "verification_case",
                  "previous_artifact", "upstream_excerpt", "knowledge", "attachment", "web", "summary", "memory",
                  "evidence")


# =============================================================================
# 토큰 계수
# =============================================================================
def _tiktoken_cache_file() -> Path:
    if "TIKTOKEN_CACHE_DIR" in os.environ:
        base = Path(os.environ["TIKTOKEN_CACHE_DIR"])
    elif "DATA_GYM_CACHE_DIR" in os.environ:
        base = Path(os.environ["DATA_GYM_CACHE_DIR"])
    else:
        base = Path(tempfile.gettempdir()) / "data-gym-cache"
    return base / hashlib.sha1(_TIKTOKEN_URL.encode()).hexdigest()


def _heuristic_count(text: str) -> int:
    if not text:
        return 0
    wide = 0
    narrow = 0
    for ch in text:
        o = ord(ch)
        if o >= 0x1100 and (0x1100 <= o <= 0x11FF or 0x2E80 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF
                            or 0xF900 <= o <= 0xFAFF or 0x3130 <= o <= 0x318F or 0xFF00 <= o <= 0xFFEF):
            wide += 1
        else:
            narrow += 1
    return wide + math.ceil(narrow / 4)


class TokenCounter:
    """tiktoken 이 쓸 수 있으면 정확 계수, 아니면 결정적 근사. `exact` 로 구분한다."""

    _shared: Optional["TokenCounter"] = None
    _shared_lock = threading.Lock()

    def __init__(self, *, allow_download: Optional[bool] = None, force_heuristic: bool = False):
        self._enc: Any = None
        self.method = "heuristic"
        if force_heuristic or os.getenv("RDAX_TOKENIZER", "").lower() == "heuristic":
            return
        if allow_download is None:
            allow_download = os.getenv("RDAX_TIKTOKEN_DOWNLOAD", "") == "1"
        try:
            import tiktoken  # type: ignore[import-not-found]
        except ImportError:
            return
        if not allow_download and not _tiktoken_cache_file().is_file():
            return
        try:
            self._enc = tiktoken.get_encoding(TIKTOKEN_ENCODING)
            self.method = f"tiktoken:{TIKTOKEN_ENCODING}"
        except Exception:  # noqa: BLE001  (BPE 파일 손상·다운로드 실패 → 근사)
            log.info("tiktoken 인코딩을 읽지 못해 근사 계수로 대체합니다.", exc_info=True)
            self._enc = None

    @property
    def exact(self) -> bool:
        return self._enc is not None

    def count(self, text: str) -> int:
        if not text:
            return 0
        if self._enc is not None:
            return len(self._enc.encode(text, disallowed_special=()))
        return _heuristic_count(text)

    @classmethod
    def shared(cls) -> "TokenCounter":
        with cls._shared_lock:
            if cls._shared is None:
                cls._shared = TokenCounter()
            return cls._shared


def estimate_tokens(text: str) -> int:
    return TokenCounter.shared().count(text)


# =============================================================================
# SimHash
# =============================================================================
_WORD = re.compile(r"[0-9A-Za-z_]+|[\uac00-\ud7af]+|[^\s\w]", re.UNICODE)


def _features(text: str) -> list[str]:
    norm = unicodedata.normalize("NFKC", text or "").lower()
    toks = _WORD.findall(norm)
    if len(toks) < 3:
        return toks or [norm]
    return [" ".join(toks[i:i + 3]) for i in range(len(toks) - 2)]


def simhash64(text: str) -> int:
    weights = [0] * 64
    for feat in _features(text):
        h = int.from_bytes(hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest(), "big")
        for i in range(64):
            weights[i] += 1 if (h >> i) & 1 else -1
    out = 0
    for i, w in enumerate(weights):
        if w > 0:
            out |= 1 << i
    return out


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


_NUM = re.compile(r"[-+]?\d+(?:[.,]\d+)*")


def numeric_tokens(text: str) -> tuple[str, ...]:
    """수치가 하나라도 다르면 중복이 아니다 (4.20 V ↔ 4.35 V 를 합치지 않게)."""
    return tuple(sorted(_NUM.findall(unicodedata.normalize("NFKC", text or ""))))


# =============================================================================
# 패킹
# =============================================================================
@dataclass
class ContextItem:
    item_id: str
    text: str
    kind: str = "evidence"
    stratum: int = 1
    w_auth: float = 1.0          # 근거 권위 가중치 (데이터시트·승인 산출물 1.0 … 웹 0.4)
    dag_hop: int = 0             # 변경·요청 노드로부터 의존 그래프 거리
    rel: float = 1.0             # 검색 관련도 0~1
    citation: str = ""           # 인용 ID (dedup 시 병합 대상)
    block: str = ""              # 조립 시 묶을 블록 이름
    order: int = 0               # 같은 블록 안 원래 순서
    superseded_by: str = ""      # 동명 개정판: 후속판 item_id (후속판이 후보에 있으면 본문 제외, 인용만 병합)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def utility(self) -> float:
        return max(0.0, self.w_auth) * math.exp(-HOP_DECAY * max(0, self.dag_hop)) * max(0.0, self.rel)

    @property
    def placement(self) -> str:
        return STRATUM0_KINDS.get(self.kind, "top") if self.stratum == 0 else "middle"


@dataclass
class PackResult:
    budget_tokens: int
    tokenizer: str
    token_source: str                         # actual(tiktoken) | estimated(근사)
    selected: list[ContextItem]
    dropped: list[str]
    deduped: dict[str, list[str]]             # 채택 item_id → 병합된 인용 ID
    stratum0_tokens: int
    stratum1_tokens: int
    split_required: bool
    split_plan: list[list[str]]
    oversize_items: list[str]

    @property
    def used_tokens(self) -> int:
        return self.stratum0_tokens + self.stratum1_tokens

    @property
    def selected_ids(self) -> list[str]:
        return [i.item_id for i in self.selected]

    def ordered(self) -> list[ContextItem]:
        """Lost-in-the-Middle 배치: top(stratum 0) → middle(stratum 1, 유용도 내림차순) → end(stratum 0)."""
        top = [i for i in self.selected if i.placement == "top"]
        mid = sorted((i for i in self.selected if i.placement == "middle"), key=lambda i: -i.utility)
        end = [i for i in self.selected if i.placement == "end"]
        return top + mid + end

    def citations_for(self, item_id: str) -> list[str]:
        return self.deduped.get(item_id, [])

    def summary(self) -> dict[str, Any]:
        return {
            "budget_tokens": self.budget_tokens, "used_tokens": self.used_tokens, "tokenizer": self.tokenizer,
            "token_source": self.token_source, "stratum0_tokens": self.stratum0_tokens,
            "stratum1_tokens": self.stratum1_tokens, "selected": len(self.selected), "dropped": len(self.dropped),
            "deduped": sum(len(v) for v in self.deduped.values()), "split_required": self.split_required,
            "split_groups": len(self.split_plan), "oversize_items": list(self.oversize_items),
        }


def split_paragraphs(text: str, max_tokens: int = 600, counter: Optional[TokenCounter] = None) -> list[str]:
    """빈 줄 경계로 나누고, 너무 긴 단락은 줄 경계로 더 나눈다 (Water-Filling 이 작은 조각으로 채울 수 있게)."""
    counter = counter or TokenCounter.shared()
    out: list[str] = []
    for para in re.split(r"\n\s*\n", (text or "").strip()):
        para = para.strip()
        if not para:
            continue
        if counter.count(para) <= max_tokens:
            out.append(para)
            continue
        buf: list[str] = []
        size = 0
        for line in para.splitlines():
            c = counter.count(line) + 1
            if buf and size + c > max_tokens:
                out.append("\n".join(buf))
                buf, size = [], 0
            buf.append(line)
            size += c
        if buf:
            out.append("\n".join(buf))
    return out


def _split_stratum0(items: list[ContextItem], costs: dict[str, int], cap: int) -> tuple[list[list[str]], list[str]]:
    """Stratum 0 를 자르지 않고 cap 이하 묶음으로 나눈다 (First-Fit Decreasing). cap 을 넘는 단일 항목은 oversize."""
    groups: list[tuple[int, list[str]]] = []
    oversize: list[str] = []
    for it in sorted(items, key=lambda i: -costs[i.item_id]):
        c = costs[it.item_id]
        if c > cap:
            oversize.append(it.item_id)
            groups.append((c, [it.item_id]))
            continue
        for gi, (size, ids) in enumerate(groups):
            if size + c <= cap and not (len(ids) == 1 and ids[0] in oversize):
                groups[gi] = (size + c, ids + [it.item_id])
                break
        else:
            groups.append((c, [it.item_id]))
    return [ids for _, ids in groups], oversize


def pack_context(items: Sequence[ContextItem], budget_tokens: int, *, counter: Optional[TokenCounter] = None,
                 min_rel: float = 0.0, dedup: bool = True) -> PackResult:
    counter = counter or TokenCounter.shared()
    budget = max(1, int(budget_tokens))
    costs = {i.item_id: max(1, counter.count(i.text)) for i in items}
    s0 = [i for i in items if i.stratum == 0]
    s1 = [i for i in items if i.stratum != 0]
    s0_tokens = sum(costs[i.item_id] for i in s0)
    cap0 = int(budget * STRATUM0_MAX_RATIO)
    split_required = s0_tokens > cap0
    split_plan: list[list[str]] = []
    oversize: list[str] = []
    if split_required:
        split_plan, oversize = _split_stratum0(s0, costs, cap0)

    selected: list[ContextItem] = list(s0)        # 절대 보존
    texts = {i.item_id: i.text for i in items}
    hashes: list[tuple[str, int]] = [(i.item_id, simhash64(i.text)) for i in s0] if dedup else []
    deduped: dict[str, list[str]] = {}
    dropped: list[str] = []
    remaining = max(0, budget - s0_tokens)
    s1_tokens = 0
    present = {i.item_id for i in items}
    superseded: list[ContextItem] = []
    for it in s1:
        if it.superseded_by and it.superseded_by in present:
            superseded.append(it)            # 구판 본문은 넣지 않는다 (후속판에 인용 ID 만 병합)
            deduped.setdefault(it.superseded_by, []).append(f"구판 {it.citation or it.item_id}")
    gone = {i.item_id for i in superseded}
    ranked = sorted((i for i in s1 if i.item_id not in gone),
                    key=lambda i: (-(i.utility / costs[i.item_id]), -i.utility, i.order, i.item_id))
    for it in ranked:
        if it.rel < min_rel or it.utility <= 0:
            dropped.append(it.item_id)
            continue
        if dedup:
            h = simhash64(it.text)
            nums = numeric_tokens(it.text)
            twin = next((iid for iid, hh in hashes
                         if hamming(h, hh) <= SIMHASH_MAX_HAMMING and numeric_tokens(texts[iid]) == nums), None)
            if twin is not None:
                deduped.setdefault(twin, []).append(it.citation or it.item_id)
                continue
        c = costs[it.item_id]
        if c > remaining:
            dropped.append(it.item_id)        # 더 작은 다음 후보로 계속 채운다 (Water-Filling)
            continue
        selected.append(it)
        remaining -= c
        s1_tokens += c
        if dedup:
            hashes.append((it.item_id, h))
    dropped.extend(i.item_id for i in superseded)
    return PackResult(
        budget_tokens=budget, tokenizer=counter.method,
        token_source="actual" if counter.exact else "estimated",
        selected=selected, dropped=dropped, deduped=deduped,
        stratum0_tokens=s0_tokens, stratum1_tokens=s1_tokens,
        split_required=split_required, split_plan=split_plan, oversize_items=oversize,
    )


def legacy_char_cut(items: Sequence[ContextItem], char_budget: int) -> list[ContextItem]:
    """비교용 기존 방식: 주어진 순서대로 이어 붙이고 고정 글자 수에서 자른다 (stratum 무시)."""
    out: list[ContextItem] = []
    used = 0
    for it in items:
        if used >= char_budget:
            break
        room = char_budget - used
        if len(it.text) <= room:
            out.append(it)
            used += len(it.text)
        else:
            out.append(ContextItem(**{**it.__dict__, "text": it.text[:room], "meta": {**it.meta, "truncated": True}}))
            used = char_budget
    return out


# =============================================================================
# 실행 캐시 (U01)
# =============================================================================
def normalize_intent(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text or "").lower()
    norm = re.sub(r"[\s\u200b]+", " ", norm).strip()
    return re.sub(r"[.!?。,]+$", "", norm)


def sha256_hex(*parts: str) -> str:
    return hashlib.sha256("||".join(parts).encode("utf-8")).hexdigest()


def input_tree_hash(parts: Iterable[str]) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(hashlib.sha256((p or "").encode("utf-8")).digest())
    return h.hexdigest()


def cache_key(*, normalized_intent: str, input_tree_hash: str, generator_ver: str, model_id: str,
              prompt_ver: str, acl_scope: str) -> str:
    return sha256_hex(normalized_intent, input_tree_hash, generator_ver, model_id, prompt_ver, acl_scope)


def acl_scope_for(email: str = "", *, system: bool = False) -> str:
    """팀 공용 실행은 'team', 팀원 개인 경로는 'user:<email>' — 다른 사람의 개인 캐시는 키가 달라 공유되지 않는다."""
    email = (email or "").strip().lower()
    return "team" if system or not email else f"user:{email}"


_CACHE_SCHEMA = """
CREATE TABLE IF NOT EXISTS exec_cache (
    cache_key   TEXT PRIMARY KEY,
    acl_scope   TEXT NOT NULL,
    agent_id    TEXT NOT NULL DEFAULT '',
    model_id    TEXT NOT NULL DEFAULT '',
    output_json TEXT NOT NULL,
    usage_json  TEXT NOT NULL DEFAULT '{}',
    hits        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    last_hit_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_exec_cache_scope ON exec_cache(acl_scope);
"""


class ExecutionCache:
    def __init__(self, db_path: Path):
        from .db_utils import connect as db_connect

        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._conn:
            self._conn.executescript(_CACHE_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def get(self, key: str, acl_scope: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM exec_cache WHERE cache_key = ?", (key,)).fetchone()
            if row is None or row["acl_scope"] != acl_scope:
                return None
            with self._conn:
                self._conn.execute("UPDATE exec_cache SET hits = hits + 1, last_hit_at = ? WHERE cache_key = ?",
                                   (_now_iso(), key))
        return {"output_json": row["output_json"], "usage": json.loads(row["usage_json"] or "{}"),
                "hits": int(row["hits"]) + 1, "created_at": row["created_at"]}

    def put(self, key: str, acl_scope: str, output_json: str, *, agent_id: str = "", model_id: str = "",
            usage: Optional[dict[str, Any]] = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO exec_cache(cache_key, acl_scope, agent_id, model_id, output_json, usage_json, "
                "hits, created_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                (key, acl_scope, agent_id, model_id, output_json,
                 json.dumps(usage or {}, ensure_ascii=False, default=str), _now_iso()))

    def stats(self) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS n, COALESCE(SUM(hits), 0) AS hits FROM exec_cache").fetchone()
        return {"entries": int(row["n"]), "hits": int(row["hits"])}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# =============================================================================
# 2-Strike 차단기
# =============================================================================
FailureSignature = tuple[str, str, str, int]


def line_bucket(line: int, size: int = 10) -> int:
    return max(0, int(line or 0)) // size


def signature_from_exception(exc: BaseException) -> FailureSignature:
    """(error_class, file, symbol, line_bucket). 가장 안쪽 프레임 기준."""
    tb = exc.__traceback__
    file, symbol, line = "", "", 0
    while tb is not None:
        file = Path(tb.tb_frame.f_code.co_filename).name
        symbol = tb.tb_frame.f_code.co_name
        line = tb.tb_lineno
        tb = tb.tb_next
    return (type(exc).__name__, file, symbol, line_bucket(line))


def signature_from_review(agent_id: str, issues: Sequence[Any]) -> FailureSignature:
    """리뷰 반려 시그니처: 치명·주요 지적(없으면 전체)의 범주와 정규화한 수정 지시."""
    key = [i for i in issues if getattr(i, "severity", "") in ("critical", "major")] or list(issues)
    cats = ",".join(sorted({str(getattr(i, "category", "")) for i in key}))
    body = "|".join(sorted(normalize_intent(str(getattr(i, "fix_instruction", "") or getattr(i, "description", "")))
                           for i in key))
    return (f"review_reject:{cats}", agent_id, hashlib.sha1(body.encode("utf-8")).hexdigest()[:12], 0)


class TwoStrikeBreaker:
    """같은 시그니처가 연속 2회면 trip. 다른 시그니처가 끼면 카운트를 새로 시작한다."""

    def __init__(self, strikes: int = 2):
        self.strikes = max(2, strikes)
        self._last: Optional[FailureSignature] = None
        self._count = 0
        self.tripped: Optional[FailureSignature] = None

    def record(self, sig: FailureSignature) -> bool:
        if sig == self._last:
            self._count += 1
        else:
            self._last, self._count = sig, 1
        if self._count >= self.strikes:
            self.tripped = sig
            return True
        return False

    def reset(self) -> None:
        self._last, self._count, self.tripped = None, 0, None

    @staticmethod
    def describe(sig: FailureSignature) -> str:
        cls, file, symbol, bucket = sig
        loc = f"{file}:{symbol}" if symbol else file
        return f"{cls} @ {loc}" + (f" (줄 {bucket * 10}~{bucket * 10 + 9})" if bucket else "")
