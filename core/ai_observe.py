"""Engine 4.17.0: AI 요청 관측 (통합 실행계획안 03장 2 ~ 6절 · 13장 AI-01, ADR 069).

요청 한 건마다 무엇을 하려는 요청인지(의도 · 처리 경로), 모델에 어떤 근거를 얼마나 보냈는지(근거 범위),
모델을 몇 번 불렀고 토큰이 얼마였는지(호출 · 토큰), 첫 내용과 끝까지 걸린 시간을 남긴다.
같은 입력을 여러 번 실행한 결과를 나란히 보고, 사람이 맞음 · 틀림을 고른 건수로 「완료 한 건당 토큰」을 낸다.

원칙
- 원문은 남기지 않는다. 입력은 정규화한 글의 지문과 길이만 남긴다(05절). 질문과 답변 글은 사람이 과제 화면에서
  「비교 실행」으로 고른 실행에만 남고, 그 과제를 볼 수 있는 사람에게만 보인다.
- 분류는 결정적 규칙이다. 모델을 부르지 않는다. 분류 결과는 기록과 예산 대조에만 쓰고 처리 경로를 바꾸지 않는다.
- 토큰은 제공사 실제값 · 추정값 · 미제공을 섞지 않는다. 미제공 호출 수와 누락률을 함께 보인다. 현금으로 바꾸지 않는다.
- 완료 한 건당 토큰 = 판정한 실행들의 모든 호출(최초 · 실패 · 보정) 입출력 토큰 합 ÷ 맞음으로 판정한 건수.
  맞음이 0 건이면 「산출 불가」. 판정 전 실행은 분모와 분자 어디에도 넣지 않는다.
- 시간은 개별 값과 중앙값을 보인다. 95 백분위는 같은 묶음이 P95_MIN 건 이상 쌓였을 때만 낸다(06절).
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import statistics
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from .context_packer import TokenCounter, normalize_intent
from .db_utils import connect as db_connect, retry_locked

P95_MIN = 20                 # 이 건수 이상 쌓인 묶음만 95 백분위를 낸다
KEEP_TEXT_MAX = 4000         # 비교 실행에 남기는 질문 · 답변 글 상한 (글자)
TARGET_SAVING = 0.30         # 06절 목표: 결과당 토큰 30% 절감

# ---------------------------------------------------------------------- ① 의도 (03장 2절 ②)
INTENTS: dict[str, str] = {
    "lookup": "조회", "change": "변경", "create": "생성", "verify": "검증", "deliver": "전달", "physical": "실물 실행",
}
_INTENT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("physical", re.compile(r"(보드|기판|장비|MCU|칩)\S*\s*(에|에다|로)?\s*(기록|굽|플래시|써\s*넣|올려|다운로드)|펌웨어\S*\s*(기록|굽|올려)|"
                            r"플래시해|기록해\s*줘|측정\s*시작|장비\s*(켜|돌려|가동)|전원\s*(넣|켜)", re.I)),
    ("deliver", re.compile(r"공유해|공유\s*해|보내|발송|전송|전달해|회신|답장|메일|알려\s*줘라|올려\s*줘|게시", re.I)),
    ("verify", re.compile(r"검증|검토해|확인해\s*줘|맞는지|맞아\?|틀린\s*곳|대조|시험해|테스트해|점검", re.I)),
    ("change", re.compile(r"수정|변경|바꿔|바꾸|고쳐|고치|조정|늘려|줄여|당겨|미뤄|옮겨|길게|짧게|삭제|지워|빼\s*줘|추가해|넣어", re.I)),
    ("create", re.compile(r"작성|만들|생성|초안|설계해|그려|정리해|요약해|보고서|기획서|PPT|슬라이드|품의", re.I)),
    ("lookup", re.compile(r"어디|언제|몇|무엇|뭐야|뭔지|누가|얼마|현황|상태|진행|일정|마감|버전|있어|있나|알려|보여|찾아|검색|\?$", re.I)),
]

# ---------------------------------------------------------------------- ② 처리 경로와 기본 예산 (03장 4절 표)
# calls = 기본 호출 수, extra = 보정 한도, lo/hi = 모델에 보낼 근거량 초기 목표(토큰). hi 0 은 근거 없이 저장값만 읽는 경로
ROUTES: dict[str, dict[str, Any]] = {
    "stored_lookup": {"label": "저장값 조회", "calls": 0, "extra": 0, "lo": 0, "hi": 0},
    "structured_change": {"label": "날짜 · 정형 치수 변경", "calls": 1, "extra": 0, "lo": 0, "hi": 1000},
    "single_question": {"label": "단일 기능 질문", "calls": 1, "extra": 0, "lo": 1000, "hi": 3000},
    "summary_report": {"label": "활동 요약 · 주간보고", "calls": 1, "extra": 1, "lo": 2000, "hi": 4000},
    "design": {"label": "회로 · 기구 설계", "calls": 1, "extra": 1, "lo": 3000, "hi": 6000},
    "firmware": {"label": "펌웨어 변경", "calls": 1, "extra": 1, "lo": 4000, "hi": 8000},
    "purchase": {"label": "견적 · 구매 품의", "calls": 1, "extra": 0, "lo": 2000, "hi": 4000},
    "general": {"label": "일반 요청", "calls": None, "extra": None, "lo": None, "hi": None},  # 계획안에 예산이 없는 요청
}
_ROUTE_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("purchase", re.compile(r"견적|구매|품의|발주|단가\s*비교|부가세|공급가", re.I)),
    ("firmware", re.compile(r"펌웨어|FW\b|HEX|타이머|인터럽트|레지스터|ADC|PWM|UART|핀\s*설정", re.I)),
    ("design", re.compile(r"회로|기구|케이스|PCB|부품\s*(선정|추천)|토폴로지|설계|치수\s*(잡|설계)|STEP|하우징", re.I)),
    ("summary_report", re.compile(r"주간\s*(보고|업무)|요약|정리해|활동|보고서|브리핑|회의록", re.I)),
    ("structured_change", re.compile(r"(날짜|일정|마감|기한|치수|길이|폭|높이|간격).{0,15}(수정|변경|바꿔|당겨|미뤄|옮겨|조정)|"
                                     r"\d+\s*(mm|일|주)\s*(로|으로)\s*(바꿔|변경|수정|조정)", re.I)),
    ("single_question", re.compile(r"(핀|PA\d+|PB\d+|PC\d+)\S*\s*.*(기능|역할|뭐|무엇|되나|가능)", re.I)),
    ("stored_lookup", re.compile(r"(지금|현재|최신)\s*(버전|판본)|오늘\s*(일정|할\s*일)|마지막\s*(실패|오류|결과)|"
                                 r"(일정|마감|현황|상태|진행\s*상황)\s*(알려|보여|뭐|어때|는\?|\?)", re.I)),
]

# ---------------------------------------------------------------------- ③ 근거 묶음 (03장 3절 표)
BUCKETS: dict[str, str] = {"common": "공통", "required": "필수", "related": "관련", "optional": "선택"}
DROP_REASONS: dict[str, str] = {
    "over_limit": "상한을 넘어 잘라 냄", "old_history": "오래된 대화", "not_relevant": "요청과 관련 없는 자료",
    "duplicate": "같은 내용 중복", "no_permission": "볼 권한 없음", "cut": "글자 상한으로 일부만 보냄",
}

STATUS_KO = {"ok": "답변", "clarify": "역질문", "fallback": "규칙 처리", "failed": "실패", "blocked": "차단"}
VERDICTS = {"pass": "맞음", "fail": "틀림"}
SURFACES = {"copilot": "코파일럿", "command": "과제 지시", "compare": "비교 실행"}


def classify(message: str) -> dict[str, Any]:
    """요청 하나를 (의도들, 처리 경로) 로 나눈다. 의도는 여럿일 수 있다(「고치고 공유해」 = 변경 · 전달).
    결정적 규칙이며 모델을 부르지 않는다. 아무 규칙에도 맞지 않으면 의도는 비워 「분류 안 됨」, 경로는 general."""
    m = re.sub(r"\s+", " ", (message or "").strip())
    kinds = [k for k, pat in _INTENT_RULES if pat.search(m)]
    if "lookup" in kinds and len(kinds) > 1:
        kinds.remove("lookup")  # 「알려 줘」 · 「보여 줘」는 다른 행동이 같이 있으면 조회가 아니다
    route = next((r for r, pat in _ROUTE_RULES if pat.search(m)), "general")
    if route == "stored_lookup" and kinds != ["lookup"]:
        route = "general"  # 저장값 조회는 다른 행동이 없을 때만
    order = list(INTENTS)
    kinds.sort(key=order.index)
    return {"kinds": kinds, "kind_labels": [INTENTS[k] for k in kinds], "primary": kinds[0] if kinds else "",
            "route": route, "route_label": ROUTES[route]["label"], "budget": budget_of(route)}


def budget_of(route: str) -> dict[str, Any]:
    b = ROUTES.get(route) or ROUTES["general"]
    return {k: b[k] for k in ("calls", "extra", "lo", "hi")}


def fingerprint(message: str, project_id: str = "") -> str:
    """같은 입력의 지문. 공백 · 대소문자 · 전각 기호를 정규화하고 과제를 함께 묶는다(다른 과제의 같은 문장은 다른 입력)."""
    return hashlib.sha256(f"{project_id}\x1f{normalize_intent(message)}".encode("utf-8")).hexdigest()[:24]


# ---------------------------------------------------------------------- 근거 범위 기록기
@dataclass
class Scope:
    """모델에 보낸 근거 묶음. 원문은 남기지 않고 묶음 · 이름 · 토큰 수 · 뺀 이유만 남긴다."""
    items: list[dict[str, Any]] = field(default_factory=list)
    counter: TokenCounter = field(default_factory=TokenCounter.shared)

    def add(self, bucket: str, label: str, text: str = "", *, tokens: Optional[int] = None, kept: bool = True,
            reason: str = "", count: int = 1) -> "Scope":
        if bucket not in BUCKETS:
            raise ValueError(f"근거 묶음이 아닙니다: {bucket}")
        if reason and reason not in DROP_REASONS:
            raise ValueError(f"뺀 이유가 아닙니다: {reason}")
        n = int(tokens if tokens is not None else (self.counter.count(text) if text else 0))
        self.items.append({"bucket": bucket, "label": str(label)[:60], "tokens": max(0, n), "kept": bool(kept),
                           "reason": reason, "count": max(1, int(count))})
        return self

    def summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {"buckets": {}, "kept_tokens": 0, "dropped": [], "method": self.counter.method}
        for b in BUCKETS:
            rows = [i for i in self.items if i["bucket"] == b]
            kept = [i for i in rows if i["kept"]]
            out["buckets"][b] = {"label": BUCKETS[b], "tokens": sum(i["tokens"] for i in kept),
                                 "parts": [i["label"] for i in kept]}
        out["kept_tokens"] = sum(v["tokens"] for v in out["buckets"].values())
        # 일부만 보낸 것(cut)은 보낸 쪽에도 남고, 뺀 쪽에도 이유와 함께 적는다
        out["dropped"] = [{"bucket": i["bucket"], "label": i["label"], "count": i["count"], "reason": i["reason"],
                           "reason_label": DROP_REASONS.get(i["reason"], "")} for i in self.items if not i["kept"] or i["reason"] == "cut"]
        return out


def scope_from(summary: Any) -> dict[str, Any]:
    return summary if isinstance(summary, dict) else {"buckets": {}, "kept_tokens": 0, "dropped": [], "method": ""}


# ---------------------------------------------------------------------- 호출 한 번 (usage dict → 기록)
def call_row(u: dict[str, Any], seq: int, stage: str = "") -> dict[str, Any]:
    """llm_clients 의 usage dict 하나. 출처(actual · estimated · unavailable)와 캐시 재사용을 나눠 적는다."""
    src = str(u.get("token_source") or "")
    if u.get("cache_hit"):
        src = "cache_hit"
    elif src not in ("actual", "estimated", "unavailable"):
        src = "actual" if int(u.get("input_tokens") or 0) or int(u.get("output_tokens") or 0) else "unavailable"
    if src == "estimated":
        tin, tout = int(u.get("estimated_input_tokens") or 0), int(u.get("estimated_output_tokens") or 0)
    elif src in ("unavailable", "cache_hit"):
        tin = tout = 0
    else:
        tin, tout = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
    outcome = "fallback" if (u.get("fallback_from") or u.get("byok_failed")) else ("failed" if u.get("error") else "ok")
    return {"seq": seq, "stage": str(stage or u.get("stage") or u.get("tier") or u.get("kind") or "")[:24],
            "provider": str(u.get("provider") or "")[:24], "model": str(u.get("model") or "")[:60],
            "tier": str(u.get("tier") or "")[:16], "token_source": src, "input_tokens": tin, "output_tokens": tout,
            "elapsed_ms": int(u.get("elapsed_ms") or 0), "outcome": outcome, "error_class": str(u.get("error") or "")[:40]}


ERRORS = {"timeout": "응답 시간 초과", "auth": "인증 · 결제 거절", "busy": "연결 · 호출 한도", "empty": "빈 응답",
          "garbled": "글자 손상", "permission": "권한 없음", "budget": "사용 한도", "off": "기능 꺼짐", "other": "기타 오류"}
_ERROR_ALIASES = {"model_timeout": "timeout", "model_auth": "auth", "no_team_key": "auth", "model_busy": "busy",
                  "model_empty": "empty", "model_error": "other", "quick_limit": "budget", "daily_limit": "budget",
                  "team_limit": "budget", "copilot_off": "off", "quick_off": "off", "no_quick": "off"}


def error_class(text: str) -> str:
    """오류 문구를 분류만 한다(원문은 남기지 않음). 05절의 오류 분류."""
    if text in ERRORS:
        return text
    if text in _ERROR_ALIASES:
        return _ERROR_ALIASES[text]
    t = (text or "").lower()
    for key, pat in (("timeout", r"timeout|시간\s*초과|timed out"), ("auth", r"auth|인증|결제|401|403|quota|한도"),
                     ("busy", r"429|rate|busy|overload|연결|connection"), ("empty", r"비어|empty|받지 못"),
                     ("garbled", r"깨져|손상|garbl"), ("permission", r"권한"), ("budget", r"비용\s*한도|차단")):
        if re.search(pat, t):
            return key
    return "other" if t else ""


# ---------------------------------------------------------------------- 저장
_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_requests (
    id          TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL,
    actor       TEXT NOT NULL DEFAULT '',
    project_id  TEXT NOT NULL DEFAULT '',
    surface     TEXT NOT NULL,
    input_fp    TEXT NOT NULL,
    input_chars INTEGER NOT NULL DEFAULT 0,
    kinds       TEXT NOT NULL DEFAULT '[]',
    route       TEXT NOT NULL DEFAULT 'general',
    scope_json  TEXT NOT NULL DEFAULT '{}',
    status      TEXT NOT NULL DEFAULT 'running',
    error_class TEXT NOT NULL DEFAULT '',
    mode        TEXT NOT NULL DEFAULT '',
    tools       TEXT NOT NULL DEFAULT '[]',
    first_ms    INTEGER,
    total_ms    INTEGER,
    run_id      TEXT NOT NULL DEFAULT '',
    case_label  TEXT NOT NULL DEFAULT '',
    input_text  TEXT NOT NULL DEFAULT '',
    answer_text TEXT NOT NULL DEFAULT '',
    verdict     TEXT NOT NULL DEFAULT '',
    verdict_by  TEXT NOT NULL DEFAULT '',
    verdict_at  TEXT NOT NULL DEFAULT '',
    verdict_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_aireq_project ON ai_requests(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_aireq_fp ON ai_requests(input_fp, created_at);
CREATE TABLE IF NOT EXISTS ai_calls (
    request_id    TEXT NOT NULL,
    seq           INTEGER NOT NULL,
    stage         TEXT NOT NULL DEFAULT '',
    provider      TEXT NOT NULL DEFAULT '',
    model         TEXT NOT NULL DEFAULT '',
    tier          TEXT NOT NULL DEFAULT '',
    token_source  TEXT NOT NULL DEFAULT 'unavailable',
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    elapsed_ms    INTEGER NOT NULL DEFAULT 0,
    outcome       TEXT NOT NULL DEFAULT 'ok',
    error_class   TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (request_id, seq)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Trace:
    """요청 한 건의 관측. begin → scope · calls · first → finish. 기록이 실패해도 요청 처리는 멈추지 않는다."""

    def __init__(self, store: "ObserveStore", rid: str, started: float):
        self.store, self.id, self.started = store, rid, started
        self.first_ms: Optional[int] = None
        self.calls: list[dict[str, Any]] = []
        self.answer: list[str] = []
        self.done = False

    def scope(self, scope: Scope | dict[str, Any]) -> None:
        s = scope.summary() if isinstance(scope, Scope) else scope_from(scope)
        self.store._update(self.id, scope_json=json.dumps(s, ensure_ascii=False))

    def first(self) -> None:
        """첫 유용한 내용(답변 첫 조각)이 나간 시각. 접수 문구는 넣지 않는다."""
        if self.first_ms is None:
            self.first_ms = int((time.monotonic() - self.started) * 1000)

    def add_calls(self, usages: Iterable[dict[str, Any]], stage: str = "") -> None:
        for u in usages:
            if isinstance(u, dict) and u:
                self.calls.append(call_row(u, len(self.calls) + 1, stage))

    def text(self, chunk: str) -> None:
        self.answer.append(chunk or "")

    def finish(self, status: str, *, mode: str = "", tools: Iterable[str] = (), error: str = "", run_id: str = "") -> None:
        if self.done:
            return
        self.done = True
        total = int((time.monotonic() - self.started) * 1000)
        self.store._finish(self, status=status if status in STATUS_KO else "failed", mode=mode, tools=list(tools),
                           error=error_class(error), run_id=run_id,
                           total_ms=total)


class _NullTrace(Trace):
    def __init__(self) -> None:  # noqa: D107 — 관측 저장이 없을 때 쓰는 빈 기록기
        self.id, self.first_ms, self.calls, self.answer, self.done = "", None, [], [], False

    def scope(self, scope: Any) -> None:
        return None

    def finish(self, status: str, **_: Any) -> None:
        self.done = True


NULL = _NullTrace()


class ObserveStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        with self._lock, self._db() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """쓸 때마다 열고 닫는다. 요청 한 건에 몇 번뿐이라 연결을 붙잡아 두지 않는다(엔진을 여럿 만드는 시험 · 도구에서 파일 핸들이 쌓이지 않게)."""
        conn = db_connect(self.db_path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def close(self) -> None:
        return None

    # ------------------------------------------------------------ 쓰기
    def begin(self, *, surface: str, message: str, actor: str = "", project_id: str = "", keep: bool = False,
              case_label: str = "") -> Trace:
        if surface not in SURFACES:
            raise ValueError(f"요청 경로가 아닙니다: {surface}")
        c = classify(message)
        rid = f"ai_{uuid.uuid4().hex[:12]}"
        text = (message or "").strip()[:KEEP_TEXT_MAX] if keep else ""
        try:
            self._insert({"id": rid, "created_at": _now(), "actor": actor, "project_id": project_id, "surface": surface,
                          "input_fp": fingerprint(message, project_id), "input_chars": len((message or "").strip()),
                          "kinds": json.dumps(c["kinds"]), "route": c["route"], "case_label": case_label[:40] if keep else "",
                          "input_text": text})
        except Exception:  # noqa: BLE001 — 관측 실패가 요청을 막지 않는다
            return NULL
        tr = Trace(self, rid, time.monotonic())
        tr.keep = keep  # type: ignore[attr-defined]
        return tr

    @retry_locked
    def _insert(self, row: dict[str, Any]) -> None:
        cols = ", ".join(row)
        with self._lock, self._db() as conn:
            conn.execute(f"INSERT INTO ai_requests ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))

    @retry_locked
    def _update(self, rid: str, **vals: Any) -> None:
        if not rid or not vals:
            return
        with self._lock, self._db() as conn:
            conn.execute(f"UPDATE ai_requests SET {', '.join(f'{k} = ?' for k in vals)} WHERE id = ?", (*vals.values(), rid))

    def _finish(self, tr: Trace, *, status: str, mode: str, tools: list[str], error: str, run_id: str, total_ms: int) -> None:
        keep = bool(getattr(tr, "keep", False))
        try:
            with self._lock, self._db() as conn:
                conn.executemany(
                    "INSERT OR REPLACE INTO ai_calls (request_id, seq, stage, provider, model, tier, token_source, input_tokens, "
                    "output_tokens, elapsed_ms, outcome, error_class) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(tr.id, c["seq"], c["stage"], c["provider"], c["model"], c["tier"], c["token_source"], c["input_tokens"],
                      c["output_tokens"], c["elapsed_ms"], c["outcome"], c["error_class"]) for c in tr.calls])
                conn.execute(
                    "UPDATE ai_requests SET status = ?, mode = ?, tools = ?, error_class = ?, run_id = ?, first_ms = ?, total_ms = ?, "
                    "answer_text = ? WHERE id = ?",
                    (status, mode[:16], json.dumps(tools[:8]), error[:24], run_id[:40], tr.first_ms, total_ms,
                     "".join(tr.answer).strip()[:KEEP_TEXT_MAX] if keep else "", tr.id))
        except Exception:  # noqa: BLE001
            pass

    def judge(self, rid: str, verdict: str, *, by: str, note: str = "") -> dict[str, Any]:
        """사람이 답변을 보고 맞음 · 틀림을 고른다. 빈 값은 판정 취소. 완료 한 건당 토큰의 분모가 된다."""
        if verdict not in ("", *VERDICTS):
            raise ValueError("판정은 맞음 · 틀림 · 취소 중 하나입니다.")
        row = self.get(rid)
        if not row:
            raise KeyError(rid)
        if row["status"] == "running":
            raise ValueError("아직 끝나지 않은 요청은 판정할 수 없습니다.")
        self._update(rid, verdict=verdict, verdict_by=by if verdict else "", verdict_at=_now() if verdict else "",
                     verdict_note=(note or "").strip()[:200] if verdict else "")
        return self.get(rid) or {}

    # ------------------------------------------------------------ 읽기
    def get(self, rid: str) -> Optional[dict[str, Any]]:
        with self._lock, self._db() as conn:
            r = conn.execute("SELECT * FROM ai_requests WHERE id = ?", (rid,)).fetchone()
        return self._view([dict(r)])[0] if r else None

    def recent(self, *, project_id: Optional[str] = None, actor: Optional[str] = None, fp: str = "",
               since: str = "", limit: int = 200) -> list[dict[str, Any]]:
        q, args = "SELECT * FROM ai_requests WHERE 1=1", []
        for col, val in (("project_id", project_id), ("actor", actor)):
            if val is not None:
                q += f" AND {col} = ?"
                args.append(val)
        if fp:
            q += " AND input_fp = ?"
            args.append(fp)
        if since:
            q += " AND created_at >= ?"
            args.append(since)
        q += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        args.append(max(1, min(int(limit), 1000)))
        with self._lock, self._db() as conn:
            rows = [dict(r) for r in conn.execute(q, args).fetchall()]
        return self._view(rows)

    def _view(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not rows:
            return []
        ids = [r["id"] for r in rows]
        with self._lock, self._db() as conn:
            calls = [dict(c) for c in conn.execute(
                f"SELECT * FROM ai_calls WHERE request_id IN ({','.join('?' * len(ids))}) ORDER BY request_id, seq", ids).fetchall()]
        by: dict[str, list[dict[str, Any]]] = {}
        for c in calls:
            by.setdefault(c.pop("request_id"), []).append(c)
        out = []
        for r in rows:
            kinds = json.loads(r.pop("kinds") or "[]")
            r["kinds"], r["kind_labels"] = kinds, [INTENTS.get(k, k) for k in kinds]
            r["route_label"] = ROUTES.get(r["route"], ROUTES["general"])["label"]
            r["budget"] = budget_of(r["route"])
            r["scope"] = scope_from(json.loads(r.pop("scope_json") or "{}"))
            r["tools"] = json.loads(r.get("tools") or "[]")
            r["calls"] = by.get(r["id"], [])
            r["status_label"] = STATUS_KO.get(r["status"], "진행 중")
            r["verdict_label"] = VERDICTS.get(r["verdict"], "")
            r["surface_label"] = SURFACES.get(r["surface"], r["surface"])
            r["error_label"] = ERRORS.get(r["error_class"], "")
            r["tokens"] = tokens_of(r["calls"])
            r["model_path"] = " → ".join(dict.fromkeys(f"{c['tier'] + ':' if c['tier'] else ''}{c['model'] or c['provider']}"
                                                       for c in r["calls"] if c["model"] or c["provider"]))
            r["over"] = over_budget(r)
            out.append(r)
        return out


# ---------------------------------------------------------------------- 셈 (순수 함수)
def tokens_of(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """호출 묶음의 토큰. 실제값 · 추정값을 따로 더하고 미제공 · 재사용 호출 수를 센다. 모델 호출 수에 재사용은 넣지 않는다."""
    t = {"actual": 0, "estimated": 0, "unavailable_calls": 0, "cache_hits": 0, "model_calls": 0,
         "input": 0, "output": 0, "failed_calls": 0}
    for c in calls:
        src = c.get("token_source")
        if src == "cache_hit":
            t["cache_hits"] += 1
            continue
        t["model_calls"] += 1
        n = int(c.get("input_tokens") or 0) + int(c.get("output_tokens") or 0)
        if src == "estimated":
            t["estimated"] += n
        elif src == "unavailable":
            t["unavailable_calls"] += 1
        else:
            t["actual"] += n
        t["input"] += int(c.get("input_tokens") or 0)
        t["output"] += int(c.get("output_tokens") or 0)
        if c.get("outcome") in ("failed", "fallback"):
            t["failed_calls"] += 1
    t["total"] = t["actual"] + t["estimated"]
    return t


def over_budget(r: dict[str, Any]) -> list[str]:
    """경로의 기본 예산을 넘은 항목. 예산이 없는 경로(general)는 비교하지 않는다."""
    b = r.get("budget") or {}
    out: list[str] = []
    calls = (r.get("tokens") or {}).get("model_calls", 0)
    if b.get("calls") is not None and calls > b["calls"] + (b.get("extra") or 0):
        out.append("calls")
    kept = int((r.get("scope") or {}).get("kept_tokens") or 0)
    if b.get("hi") is not None and b["hi"] > 0 and kept > b["hi"]:
        out.append("evidence")
    if b.get("hi") == 0 and calls > 0:
        out.append("calls")  # 저장값 조회인데 모델을 불렀다
    return list(dict.fromkeys(out))


def _quantile(xs: list[int], q: float) -> int:
    s = sorted(xs)
    k = (len(s) - 1) * q
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return int(round(s[lo] + (s[hi] - s[lo]) * (k - lo)))


def times(values: Iterable[Optional[int]]) -> dict[str, Any]:
    """개별 시간과 중앙값. 95 백분위는 P95_MIN 건 이상일 때만(작은 표본에서 내지 않는다)."""
    xs = [int(v) for v in values if v is not None]
    return {"n": len(xs), "values": xs, "median": int(statistics.median(xs)) if xs else None,
            "p95": _quantile(xs, 0.95) if len(xs) >= P95_MIN else None}


def per_result(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """06절: 완료 한 건당 토큰 = 판정한 실행의 전체 호출 입출력 토큰 ÷ 맞음 건수. 판정 전 실행은 빼고 따로 센다."""
    judged = [r for r in rows if r.get("verdict") in VERDICTS]
    passed = sum(1 for r in judged if r["verdict"] == "pass")
    tok = {"actual": 0, "estimated": 0, "unavailable_calls": 0, "model_calls": 0, "cache_hits": 0}
    for r in judged:
        t = r.get("tokens") or tokens_of(r.get("calls") or [])
        for k in tok:
            tok[k] += int(t.get(k) or 0)
    total = tok["actual"] + tok["estimated"]
    missing = round(tok["unavailable_calls"] / tok["model_calls"], 3) if tok["model_calls"] else 0.0
    value = round(total / passed, 1) if passed else None
    return {"judged": len(judged), "passed": passed, "unjudged": len(rows) - len(judged),
            "pass_rate": round(passed / len(judged), 3) if judged else None, **tok, "total": total,
            "missing_rate": missing, "per_result": value, "label": "산출 불가" if value is None else "",
            "calls_per_result": round(tok["model_calls"] / passed, 2) if passed else None}


def compare(base: list[dict[str, Any]], cand: list[dict[str, Any]]) -> dict[str, Any]:
    """기준 묶음과 개선안 묶음. 결과당 토큰이 줄어도 맞음 비율이 내려가면 채택을 보류한다(06절 예시)."""
    a, b = per_result(base), per_result(cand)
    out: dict[str, Any] = {"base": a, "cand": b, "saving": None, "decision": "산출 불가", "reasons": []}
    if a["per_result"] is None or b["per_result"] is None:
        out["reasons"].append("맞음으로 판정한 실행이 없는 묶음이 있습니다.")
        return out
    out["saving"] = round(1 - b["per_result"] / a["per_result"], 3) if a["per_result"] else None
    if (b["pass_rate"] or 0) < (a["pass_rate"] or 0):
        out["decision"] = "보류"
        out["reasons"].append("맞음 비율이 기준보다 낮습니다.")
    elif out["saving"] is not None and out["saving"] >= TARGET_SAVING:
        out["decision"] = "목표 달성"
    else:
        out["decision"] = "목표 미달"
    if a["missing_rate"] or b["missing_rate"]:
        out["reasons"].append("사용량을 받지 못한 호출이 있어 실제보다 적게 셌을 수 있습니다.")
    if a["estimated"] or b["estimated"]:
        out["reasons"].append("추정 토큰이 섞여 있습니다.")
    return out


def cases(rows: list[dict[str, Any]], *, only_kept: bool = False) -> list[dict[str, Any]]:
    """같은 입력(지문)끼리 묶는다. 실행마다 처리 시간 · 호출 · 토큰 · 판정을 나란히 보이고, 첫 실행과 반복 실행을 구분한다."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in sorted(rows, key=lambda x: (x["created_at"], x["id"])):
        groups.setdefault(r["input_fp"], []).append(r)
    out = []
    for fp, rs in groups.items():
        if only_kept and not any(r["input_text"] for r in rs):
            continue
        for i, r in enumerate(rs, 1):
            r["attempt"] = i
        last = rs[-1]
        label = next((r["case_label"] for r in reversed(rs) if r["case_label"]), "")
        text = next((r["input_text"] for r in reversed(rs) if r["input_text"]), "")
        out.append({"fp": fp, "label": label, "input_text": text, "runs": list(reversed(rs)), "n": len(rs),
                    "kinds": last["kinds"], "kind_labels": last["kind_labels"], "route": last["route"],
                    "route_label": last["route_label"], "last_at": last["created_at"],
                    "first_ms": times(r["first_ms"] for r in rs), "total_ms": times(r["total_ms"] for r in rs),
                    "per_result": per_result(rs)})
    out.sort(key=lambda c: c["last_at"], reverse=True)
    return out


def by_route(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """경로별 요약: 건수 · 모델 호출 수 · 근거량 중앙값 · 예산 초과 건수 · 결과당 토큰."""
    out = []
    for route, meta in ROUTES.items():
        rs = [r for r in rows if r["route"] == route]
        if not rs:
            continue
        ev = [int(r["scope"].get("kept_tokens") or 0) for r in rs if r["scope"].get("buckets")]
        out.append({"route": route, "label": meta["label"], "n": len(rs), "budget": budget_of(route),
                    "model_calls": sum(r["tokens"]["model_calls"] for r in rs),
                    "evidence_median": int(statistics.median(ev)) if ev else None,
                    "over": sum(1 for r in rs if r["over"]),
                    "failed": sum(1 for r in rs if r["status"] == "failed"),
                    "total_ms": times(r["total_ms"] for r in rs), "per_result": per_result(rs)})
    return out


def public(r: dict[str, Any], *, tokens: bool) -> dict[str, Any]:
    """화면으로 보낼 한 건. 토큰은 「API 비용 · 토큰 보기」 권한이 있을 때만. 비용(USD)은 어디에도 넣지 않는다."""
    x = {k: v for k, v in r.items() if k not in ("verdict_by",)}
    x["verdict_by"] = r.get("verdict_by", "")
    if not tokens:
        x["calls"] = [{k: c[k] for k in ("seq", "stage", "tier", "outcome", "elapsed_ms")} for c in r.get("calls", [])]
        x["tokens"] = {k: r["tokens"][k] for k in ("model_calls", "cache_hits", "failed_calls")}
        sc = dict(r.get("scope") or {})
        sc["buckets"] = {b: {"label": v["label"], "parts": v["parts"]} for b, v in (sc.get("buckets") or {}).items()}
        sc.pop("kept_tokens", None)
        x["scope"] = sc
        x["over"] = [o for o in r.get("over", []) if o == "calls"]
    return x


def public_summary(s: dict[str, Any], *, tokens: bool) -> dict[str, Any]:
    if tokens:
        return s
    keep = ("judged", "passed", "unjudged", "pass_rate", "model_calls", "cache_hits", "calls_per_result")
    return {k: s[k] for k in keep if k in s}
