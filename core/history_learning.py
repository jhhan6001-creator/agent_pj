"""Engine 4.36.0 · 개인 업무 이력 학습과 추천 비교 (RD-AX 5.0 작업 단위 24, ADR 102).

설계 기준: 통합설계안 v1.2 29장(개인별 업무 이력의 학습 · 활용 · 정정) · 30.3 순서 ⑤(반복 학습) · 26.1(반복 학습은 시범 동의와
비교 결과 검토 뒤 공개), AX 코파일럿 · AI 엔진 통합개발기준 2.12(사건 연결 · 수정 해석 · 기억 후보 · 검색 · 충돌 · 삭제 · 추천 전환),
2.7(새 순위는 비교 전용 계산), 4.1 단위 24 행(완료 조건: 이후 기간 이득 확인 전 실제 순위 불변, 동의 철회 · 삭제 뒤 재사용 0).

- 두 동의를 따로 받는다(29.1 「각각 선택」): behavior(반복 수정에서 선호 후보 찾기 · 내 이력 사례 참고), ranking(내 추천 순서 비교).
  둘 다 기본 꺼짐이고, 운영 스위치 history_learning 이 허락한 사람(기본: 시범 명단)만 켤 수 있다. 끄면 그 동의로 모은 것을 바로 지운다.
- 사건 연결: 질문 → 제안 → 부분 채택 → 직접 수정 → 저장 → 검증 · 정정을 같은 작업 번호로 잇는다. 본문은 남기지 않는다 —
  수정은 이 모듈이 그 자리에서 해석하고 종류 · 형식 표지만 남긴다. 화면 녹화 · 키 입력 · 다른 앱 이력은 받지 않는다.
- 수정 해석: 서식 · 수치 · 업무 조건 · 담당 · 시점 · 연결 장애를 부분별로 나누고, 모르면 「미상」. 서식만 바뀐 부분만 선호 후보 근거가 된다.
  「완료」 → 「측정 예정」은 업무 조건 정정이지 표현 취향이 아니다(29.3 첫 주).
- 기억 후보: 같은 종류 최종본 최근 4건 중 3건 이상에서 같은 서식 수정, 서로 다른 최종본일 때만(자동 저장 · 재시도 · 같은 주 갈래 제외).
  작업을 마칠 때 한 번만 묻는다. 무응답은 올리지 않고, 확정하지 않은 후보는 30일 뒤 「버릴까요」로 바꾼다(지우지는 않는다).
  「다음에도」를 고르면 코파일럿 기억(ADR 085, 모든 곳)으로 옮긴다 — 그때부터는 본인이 고른 명시 기억이라 내 기억 화면에서 고치고 지운다.
- 검색: 본인 것만 → 업무 종류 · 대상 · 판본 → 같은 기록 번호는 정확히 조회 → 유사 사례만 BM25 와 글자 조각 유사도를 RRF 로 합침 →
  중복 제거 → 검증된 것 먼저. 첫 시범은 개인 서식 1 · 관련 검토 1 · 반례 1 이내. 공식 근거는 개수 제한 없이 그대로 넘긴다.
  사례 글에는 수치를 넣지 않는다(검증된 값은 원본 번호로만, 29.1).
- 추천 비교: 동의한 뒤의 내 노출 기록 중 위치 · 정책 · 확률 · 후속 결과가 이어진 것만 쓴다. 남의 기록 · 팀 모형을 초기값으로 섞지 않고
  업무별 기본값(PRIOR)에서 시작한다. 앞 기간으로 맞추고 뒤 기간으로 평가한다. 결과는 비교 기록에만 남고 실제 순위 · 학습 계수 표는 건드리지 않는다.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import math
import re
import uuid
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Sequence

from . import retrieval as rt
from .db_utils import connect, retry_locked

CONSENTS = ("behavior", "ranking")
CONSENT_LABEL = {"behavior": "반복 수정에서 선호 후보 찾기 · 내 이력 사례 참고", "ranking": "내 추천 순서 비교"}
STAGES = ("question", "proposal", "adopt_part", "edit", "save", "verify", "correct", "failure")
CLASSES = ("format", "number", "condition", "owner", "timing", "connection", "unknown")
CLASS_LABEL = {"format": "서식", "number": "수치", "condition": "업무 조건", "owner": "담당", "timing": "시점",
               "connection": "연결 장애", "unknown": "미상"}
OUTPUT_KINDS = {"weekly_report": "주간보고", "report": "보고서", "mail": "메일", "review": "검토 기록", "plan": "기획서"}
CASE_KINDS = {"format": "개인 서식", "review": "검토 경험", "counter": "반례"}
ANSWERS = ("apply", "once", "later", "discard")

WINDOW = 4                  # 같은 종류 최종본 최근 4건
NEED = 3                    # 그중 3건 이상
STALE_DAYS = 30             # 확정하지 않은 후보 → 폐기 제안
LATER_DAYS = 7              # 「나중에」 다시 묻는 시점
RECALL_LIMIT = {"format": 1, "review": 1, "counter": 1}
MIN_PREP, MIN_EVAL = 20, 10  # 추천 비교의 앞 · 뒤 기간 최소 표본
EVAL_DAYS = 7               # 뒤 기간(평가)
GAIN_MIN = 0.02             # 로그 손실이 이만큼(상대) 줄고 첫 자리 적중이 줄지 않아야 「이득」
MAX_REF, MAX_CASE = 120, 400

# 선호 후보로 물을 수 있는 서식 표지와 물음 · 기억 문장. 그 밖의 서식 수정(띄어쓰기 · 강조 · 순서)은 근거로만 남는다
SIGN_ASK = {"unit_column": ("표에 단위 열을 둘까요?", "표에 단위 열을 둔다"),
            "terse_ending": ("문장을 개조식(…함)으로 끝낼까요?", "문장을 개조식(…함)으로 끝낸다"),
            "polite_ending": ("문장을 …습니다체로 끝낼까요?", "문장을 …습니다체로 끝낸다"),
            "heading_split": ("내용을 소제목으로 나눠 둘까요?", "내용을 소제목으로 나눠 둔다")}
_BULLETS = {"-": "-", "*": "*", "•": "•", "·": "·", "▪": "▪", "○": "○", "num": "1."}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse(ts: str) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(ts))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _new(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _ref(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:MAX_REF]


def sign_ask(sig: str) -> Optional[tuple[str, str]]:
    if sig in SIGN_ASK:
        return SIGN_ASK[sig]
    if sig.startswith("bullet:"):
        b = sig.split(":", 1)[1]
        if b == "none":
            return "목록 기호 없이 쓸까요?", "목록 기호 없이 쓴다"
        return f"목록 기호를 「{b}」로 맞출까요?", f"목록 기호를 「{b}」로 맞춘다"
    return None


# ================================================================ 수정 해석 (순수)
_BULLET = re.compile(r"^\s*(?:([-*•·▪○])|(\d+[.)]))\s+")
_HEADING = re.compile(r"^\s*(?:#{1,6}\s+\S|【[^】]+】\s*$|■\s*\S|\[[^\]]{1,20}\]\s*$|[^\s:：]{1,12}\s*[:：]\s*$)")
_TIME = re.compile(r"\d{4}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{1,2}|\b\d{1,2}\s*/\s*\d{1,2}\b|\d{1,2}\s*월(?:\s*\d{1,2}\s*일)?|\d{1,2}\s*일|[월화수목금토일]요일|"
                   r"(?:이번|다음|지난)\s*주|오전|오후|\d{1,2}\s*시(?:\s*\d{1,2}\s*분)?|\d{1,2}:\d{2}|내일|모레|어제|오늘|\d+\s*주\s*(?:차|뒤|후)")
_NUM = re.compile(r"[-+]?\d+(?:[.,]\d+)?")
_STATUS = re.compile(r"완료|종료|끝냄|끝남|예정|진행\s*중|진행|대기|보류|중단|미완|시험\s*중|측정|검증|확인\s*중|확인|승인|반려|입고|발주|착수")
_OWNER = re.compile(r"담당\s*[:：]?\s*\S+|@\S+|\S+\s*(?:님|씨)(?=\s|$|[,.)])|(?:팀장|선임|책임|대리|주임)\b")
_UNIT_CELL = re.compile(r"^(?:단위|unit|units|\(?(?:mAh|mA|μA|uA|A|mV|kV|V|mW|W|Wh|mm|cm|μm|um|m|kg|g|mg|Ω|kΩ|Hz|kHz|MHz|°C|℃|ms|us|s|dB|%)\)?)$", re.I)
_EMPH = re.compile(r"\*\*|__|~~|`")
_ENDINGS = ((re.compile(r"(?:하였습니다|했습니다|했음|하였음|함)$"), "함"), (re.compile(r"(?:합니다)$"), "함"),
            (re.compile(r"(?:입니다|임)$"), "임"), (re.compile(r"(?:되었습니다|됐습니다|됩니다|되었음|됨)$"), "됨"),
            (re.compile(r"(?:있습니다|있음)$"), "있음"), (re.compile(r"(?:없습니다|없음)$"), "없음"),
            (re.compile(r"(?:예정입니다|예정임)$"), "예정"))
_POLITE = re.compile(r"(?:습니다|니다|세요)[.\s]*$")
_TERSE = re.compile(r"(?:함|음|임|됨|있음|없음|예정)[.\s]*$")


def _lines(text: str) -> list[str]:
    return [ln.rstrip() for ln in str(text or "").replace("\r\n", "\n").split("\n") if ln.strip()]


def _bullet(line: str) -> str:
    m = _BULLET.match(line)
    if not m:
        return "none"
    return m.group(1) if m.group(1) else "num"


def _cells(line: str) -> Optional[list[str]]:
    s = line.strip()
    if s.count("|") < 2:
        return None
    return [c.strip() for c in s.strip("|").split("|")]


def _is_rule(line: str) -> bool:
    return bool(re.fullmatch(r"\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*", line))


def _norm(line: str) -> str:
    """서식만 다른 두 줄이 같아지도록: 목록 기호 · 강조 · 제목 표시 · 표 칸막이 · 끝맺음 · 문장부호 · 띄어쓰기를 뺀다."""
    s = _BULLET.sub("", line)
    s = _EMPH.sub("", s)
    s = re.sub(r"^\s*#{1,6}\s*", "", s)
    s = s.replace("|", " ")
    s = re.sub(r"[.。!?~,;]+\s*$", "", s.strip())
    for rx, to in _ENDINGS:
        s = rx.sub(to, s)
    s = re.sub(r"\s+", "", s)
    return s


def _format_sigs(old: str, new: str) -> list[str]:
    sigs: list[str] = []
    ob, nb = _bullet(old), _bullet(new)
    if ob != nb:
        sigs.append(f"bullet:{_BULLETS.get(nb, 'none') if nb != 'none' else 'none'}")
    if _POLITE.search(old.strip()) and _TERSE.search(new.strip()):
        sigs.append("terse_ending")
    elif _TERSE.search(old.strip()) and _POLITE.search(new.strip()):
        sigs.append("polite_ending")
    if bool(_EMPH.search(old)) != bool(_EMPH.search(new)):
        sigs.append("emphasis")
    if bool(re.match(r"^\s*#", old)) != bool(re.match(r"^\s*#", new)):
        sigs.append("heading")
    return sigs


def _unit_column(old: str, new: str) -> bool:
    """표 한 줄에 단위 칸만 더해졌는가(머리줄의 「단위」 또는 본문의 단위 기호)."""
    oc, nc = _cells(old), _cells(new)
    if oc is None or nc is None or len(nc) <= len(oc):
        return False
    it = iter(nc)
    if not all(any(c == x for x in it) for c in oc):  # 원래 칸이 순서대로 그대로 있다
        return False
    extra = list(nc)
    for c in oc:
        extra.remove(c)
    return all(_UNIT_CELL.match(x) for x in extra)


def _part(classes: list[str], old: str = "", new: str = "", sigs: Iterable[str] = ()) -> dict[str, Any]:
    cl = [c for c in CLASSES if c in set(classes)] or ["unknown"]
    return {"classes": cl, "labels": [CLASS_LABEL[c] for c in cl], "signatures": sorted(set(sigs)),
            "pure_format": cl == ["format"], "had_before": bool(old.strip()), "has_after": bool(new.strip())}


def _pair(old: str, new: str) -> dict[str, Any]:
    if _is_rule(old) and _is_rule(new):
        return _part(["format"], old, new, ["table_rule"])
    if _unit_column(old, new):
        return _part(["format"], old, new, ["unit_column"])
    if _norm(old) == _norm(new):
        return _part(["format"], old, new, _format_sigs(old, new) or ["spacing"])
    classes: list[str] = []
    t_old, t_new = _TIME.findall(old), _TIME.findall(new)
    if [re.sub(r"\s", "", t) for t in t_old] != [re.sub(r"\s", "", t) for t in t_new]:
        classes.append("timing")
    n_old = _NUM.findall(_TIME.sub(" ", old))
    n_new = _NUM.findall(_TIME.sub(" ", new))
    if n_old != n_new:
        classes.append("number")
    if [re.sub(r"\s", "", s) for s in _STATUS.findall(old)] != [re.sub(r"\s", "", s) for s in _STATUS.findall(new)]:
        classes.append("condition")
    if [re.sub(r"\s", "", s) for s in _OWNER.findall(old)] != [re.sub(r"\s", "", s) for s in _OWNER.findall(new)]:
        classes.append("owner")
    sigs = _format_sigs(old, new)
    if sigs:
        classes.append("format")
    return _part(classes or ["unknown"], old, new, sigs)


def _insert(new: str) -> dict[str, Any]:
    if _HEADING.match(new):
        return _part(["format"], "", new, ["heading_split"])
    if _is_rule(new):
        return _part(["format"], "", new, ["table_rule"])
    return _part(["unknown"], "", new)


def interpret_edit(before: str, after: str) -> list[dict[str, Any]]:
    """AI 제안(before)과 사람이 낸 최종본(after)의 차이를 부분별로 해석한다. 본문은 돌려주지 않는다(종류 · 표지만).

    한 부분에 이유가 여럿이면 모두 적는다. 줄 순서만 바뀌면 서식(line_order) 한 건이다. 바뀐 것이 없으면 빈 목록."""
    a, b = _lines(before), _lines(after)
    if a == b:
        return []
    na, nb = [_norm(x) for x in a], [_norm(x) for x in b]
    if Counter(na) == Counter(nb) and na != nb and sorted(a) == sorted(b):
        return [_part(["format"], "x", "x", ["line_order"])]
    parts: list[dict[str, Any]] = []
    sm = difflib.SequenceMatcher(a=na, b=nb, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                if a[i] != b[j]:
                    parts.append(_pair(a[i], b[j]))
            continue
        old, new = a[i1:i2], b[j1:j2]
        if tag == "replace":
            for k in range(max(len(old), len(new))):
                o, n = (old[k] if k < len(old) else ""), (new[k] if k < len(new) else "")
                parts.append(_pair(o, n) if o and n else (_insert(n) if n else _part(["unknown"], o, "")))
        elif tag == "insert":
            parts.extend(_insert(n) for n in new)
        else:
            parts.extend(_part(["unknown"], o, "") for o in old)
    return parts


def summarize(parts: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """부분 해석을 건수로 묶는다. 서식만 바뀐 부분의 표지만 선호 후보 근거로 남긴다."""
    counts = Counter(c for p in parts for c in p["classes"])
    pure = sorted({s for p in parts if p["pure_format"] for s in p["signatures"]})
    return {"classes": {c: counts[c] for c in CLASSES if counts[c]}, "format_signatures": pure, "parts": len(parts)}


# ================================================================ 표현 충돌 순서 (순수, 2.12 · 29.2 ⑤)
EXPRESSION_ORDER = ("now", "work", "kind", "common", "default")
EXPRESSION_LABEL = {"now": "이번 지시", "work": "이 작업 · 방 설정", "kind": "업무 유형 설정", "common": "공통 선호", "default": "기본값"}


def resolve_expression(layers: dict[str, Any]) -> dict[str, Any]:
    """표현 선호는 이번 지시 → 작업 · 방 → 업무 유형 → 공통 → 기본값 순으로 하나를 고른다. 권한 · 승인 기준과 사실은 여기서 정하지 않는다."""
    for key in EXPRESSION_ORDER:
        v = layers.get(key)
        if v not in (None, ""):
            return {"value": v, "from": key, "label": EXPRESSION_LABEL[key],
                    "overridden": [k for k in EXPRESSION_ORDER[EXPRESSION_ORDER.index(key) + 1:] if layers.get(k) not in (None, "")]}
    return {"value": None, "from": "", "label": "", "overridden": []}


# ================================================================ 유사도 (모델 없음)
def _grams(text: str) -> Counter:
    s = re.sub(r"\s+", " ", str(text or "").lower()).strip()
    return Counter(s[i:i + 3] for i in range(max(0, len(s) - 2)))


def char_cosine(a: str, b: str) -> float:
    """글자 3조각 코사인. 의미 검색 자리의 기본값이다 — 임베딩을 붙이면 similar= 로 바꿔 끼운다."""
    ga, gb = _grams(a), _grams(b)
    if not ga or not gb:
        return 0.0
    dot = sum(v * gb.get(k, 0) for k, v in ga.items())
    return dot / (math.sqrt(sum(v * v for v in ga.values())) * math.sqrt(sum(v * v for v in gb.values())))


# ================================================================ 추천 비교 (순수 수치)
def _sigmoid(z: Any) -> Any:
    import numpy as np

    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def fit_personal(x: Any, y: Any, prior: Any, lam: float = 1.0, steps: int = 25) -> Any:
    """업무별 기본값(prior)을 평균으로 둔 능형 로지스틱 회귀. 뉴턴법. 다른 사람 기록 · 팀 모형은 쓰지 않는다."""
    import numpy as np

    beta = np.array(prior, dtype=float)
    eye = np.eye(len(beta)) * lam
    for _ in range(steps):
        p = _sigmoid(x @ beta)
        grad = x.T @ (p - y) + lam * (beta - prior)
        hess = (x.T * (p * (1 - p))) @ x + eye
        try:
            step = np.linalg.solve(hess, grad)
        except np.linalg.LinAlgError:
            break
        beta = beta - step
        if float(np.max(np.abs(step))) < 1e-6:
            break
    return beta


def _logloss(p: Any, y: Any) -> float:
    import numpy as np

    q = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(q) + (1 - y) * np.log1p(-q)))


def compare_rows(rows: Sequence[dict[str, Any]], *, split_at: str, prior: Sequence[float]) -> dict[str, Any]:
    """노출 기록(앞 · 뒤 기간)으로 새 개인 순위를 비교용으로만 계산한다.

    rows: ts · request_id · position · features(list) · p_accept(당시 정책 예측, 없으면 기본값) · y(실행 1 · 아니면 0).
    돌려주는 값: 표본 수 · 두 기간의 로그 손실 · 첫 자리 적중 · 판정. 실제 순위를 바꾸는 값(계수)은 돌려주지 않는다."""
    import numpy as np

    prep = [r for r in rows if r["ts"] < split_at]
    test = [r for r in rows if r["ts"] >= split_at]
    out: dict[str, Any] = {"prep_n": len(prep), "eval_n": len(test), "split_at": split_at, "applied": False}
    if len(prep) < MIN_PREP or len(test) < MIN_EVAL:
        out.update(verdict="insufficient", verdict_label="표본 부족 · 기본 순위 유지",
                   note=f"앞 기간 {MIN_PREP}건 · 뒤 기간 {MIN_EVAL}건이 모이면 비교합니다.")
        return out
    width = len(prior)
    prep = [r for r in prep if len(r["features"]) == width]
    test = [r for r in test if len(r["features"]) == width]
    pri = np.array(prior, dtype=float)
    beta = fit_personal(np.array([r["features"] for r in prep], dtype=float), np.array([r["y"] for r in prep], dtype=float), pri)
    x = np.array([r["features"] for r in test], dtype=float)
    y = np.array([r["y"] for r in test], dtype=float)
    base = np.array([r["p_accept"] if r.get("p_accept") is not None else float(_sigmoid(np.dot(r["features"], pri))) for r in test])
    mine = _sigmoid(x @ beta)
    by_req: dict[str, list[int]] = {}
    for i, r in enumerate(test):
        by_req.setdefault(r["request_id"], []).append(i)
    hit_b = hit_m = n_req = 0
    for idx in by_req.values():
        if len(idx) < 2 or not any(y[i] for i in idx):
            continue
        n_req += 1
        first = min(idx, key=lambda i: test[i]["position"])
        hit_b += int(y[first] == 1)
        best = max(idx, key=lambda i: (mine[i], -test[i]["position"]))
        hit_m += int(y[best] == 1)
    lb, lm = _logloss(base, y), _logloss(mine, y)
    out.update(baseline={"logloss": round(lb, 4), "top_hit": hit_b}, personal={"logloss": round(lm, 4), "top_hit": hit_m},
               requests=n_req)
    if lm <= lb * (1 - GAIN_MIN) and hit_m >= hit_b:
        out.update(verdict="gain", verdict_label="뒤 기간 이득 확인 · 적용은 검토 뒤 결정",
                   note="비교 기록일 뿐입니다. 실제 추천 순서는 바뀌지 않았습니다.")
    elif lm > lb or hit_m < hit_b:
        out.update(verdict="worse", verdict_label="뒤 기간에 나빠짐 · 기본 순위 유지", note="기본 순위를 그대로 씁니다.")
    else:
        out.update(verdict="no_gain", verdict_label="뚜렷한 이득 없음 · 기본 순위 유지", note="기본 순위를 그대로 씁니다.")
    return out


# ================================================================ 저장소
_DDL = (
    """CREATE TABLE IF NOT EXISTS hl_consent(owner TEXT NOT NULL, kind TEXT NOT NULL, on_at TEXT NOT NULL DEFAULT '',
        off_at TEXT NOT NULL DEFAULT '', PRIMARY KEY(owner, kind))""",
    """CREATE TABLE IF NOT EXISTS hl_events(
        event_id TEXT PRIMARY KEY, owner TEXT NOT NULL, work_id TEXT NOT NULL, seq INTEGER NOT NULL, stage TEXT NOT NULL,
        output_kind TEXT NOT NULL DEFAULT '', target_ref TEXT NOT NULL DEFAULT '', revision TEXT NOT NULL DEFAULT '',
        final_ref TEXT NOT NULL DEFAULT '', week TEXT NOT NULL DEFAULT '', autosave INTEGER NOT NULL DEFAULT 0,
        retry INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '', summary_json TEXT NOT NULL DEFAULT '{}', at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS hl_events_owner ON hl_events(owner, output_kind, stage, at)",
    "CREATE INDEX IF NOT EXISTS hl_events_work ON hl_events(owner, work_id, seq)",
    """CREATE TABLE IF NOT EXISTS hl_candidates(
        cand_id TEXT PRIMARY KEY, owner TEXT NOT NULL, output_kind TEXT NOT NULL, signature TEXT NOT NULL, state TEXT NOT NULL,
        evidence_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL, asked_at TEXT NOT NULL DEFAULT '',
        shown_at TEXT NOT NULL DEFAULT '', later_until TEXT NOT NULL DEFAULT '', decided_at TEXT NOT NULL DEFAULT '',
        memory_id TEXT NOT NULL DEFAULT '', UNIQUE(owner, output_kind, signature))""",
    """CREATE TABLE IF NOT EXISTS hl_cases(
        case_id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL, work_kind TEXT NOT NULL DEFAULT '',
        target_ref TEXT NOT NULL DEFAULT '', revision TEXT NOT NULL DEFAULT '', conditions TEXT NOT NULL DEFAULT '',
        text TEXT NOT NULL, source_ref TEXT NOT NULL DEFAULT '', verified INTEGER NOT NULL DEFAULT 0,
        last_used_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS hl_cases_owner ON hl_cases(owner, kind, work_kind)",
    "CREATE TABLE IF NOT EXISTS hl_rev(owner TEXT PRIMARY KEY, rev INTEGER NOT NULL DEFAULT 0)",
    """CREATE TABLE IF NOT EXISTS hl_compare(
        compare_id TEXT PRIMARY KEY, owner TEXT NOT NULL, created_at TEXT NOT NULL, result_json TEXT NOT NULL)""",
)

_NUMERIC = re.compile(r"\d+(?:[.,]\d+)?\s*(?:mAh|mA|μA|uA|A|mV|kV|V|mW|kW|W|Wh|mm|cm|μm|um|nm|m|kg|mg|g|Ω|ohm|kΩ|MΩ|kHz|MHz|GHz|Hz|°C|℃|ms|us|μs|ns|dB|%)(?![A-Za-z])")


class Refused(ValueError):
    """사용자에게 그대로 보일 문장과 HTTP 상태."""

    def __init__(self, message: str, status: int = 400, code: str = "invalid"):
        super().__init__(message)
        self.status = status
        self.code = code


def _row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: row[i] for i, d in enumerate(cur.description)}


class HistoryStore:
    """개인 이력 학습 저장소. 모든 공개 메서드는 불변 계정 번호(owner)를 받는다. 남의 것은 없는 것처럼 다룬다."""

    def __init__(self, db_path: Path, *, clock: Callable[[], str] = now_iso):
        self._db = Path(db_path)
        self._now = clock
        with closing(self._conn()) as conn, conn:
            for stmt in _DDL:
                conn.execute(stmt)

    def _conn(self) -> Any:
        conn = connect(self._db)
        conn.row_factory = _row
        return conn

    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(self._conn()) as conn:
            return conn.execute(sql, args).fetchall()

    def _one(self, sql: str, args: tuple[Any, ...] = ()) -> Optional[dict[str, Any]]:
        with closing(self._conn()) as conn:
            return conn.execute(sql, args).fetchone()

    def _bump(self, conn: Any, owner: str) -> None:
        conn.execute("INSERT INTO hl_rev(owner, rev) VALUES(?,1) ON CONFLICT(owner) DO UPDATE SET rev=rev+1", (owner,))

    def rev(self, owner: str) -> int:
        r = self._one("SELECT rev FROM hl_rev WHERE owner=?", (owner,))
        return int(r["rev"]) if r else 0

    # ------------------------------------------------------------ 동의
    def consent(self, owner: str) -> dict[str, dict[str, Any]]:
        rows = {r["kind"]: r for r in self._all("SELECT * FROM hl_consent WHERE owner=?", (owner,))} if owner else {}
        return {k: {"on": bool((rows.get(k) or {}).get("on_at")), "since": (rows.get(k) or {}).get("on_at", ""),
                    "label": CONSENT_LABEL[k]} for k in CONSENTS}

    def is_on(self, owner: str, kind: str) -> bool:
        return bool(owner) and self.consent(owner)[kind]["on"]

    @retry_locked
    def set_consent(self, owner: str, kind: str, on: bool) -> dict[str, Any]:
        """켜면 지금부터 모은다. 끄면 그 동의로 모은 것을 바로 지우고 변경 번호를 올린다(재사용 0)."""
        if kind not in CONSENTS:
            raise Refused("동의 종류가 올바르지 않습니다.")
        if not owner:
            raise Refused("로그인한 계정만 고를 수 있습니다.", 403)
        now = self._now()
        removed: dict[str, int] = {}
        with closing(self._conn()) as conn, conn:
            cur = conn.execute("SELECT on_at FROM hl_consent WHERE owner=? AND kind=?", (owner, kind)).fetchone()
            was = bool(cur and cur["on_at"])
            if on and not was:
                conn.execute("INSERT INTO hl_consent(owner, kind, on_at, off_at) VALUES(?,?,?,'') "
                             "ON CONFLICT(owner, kind) DO UPDATE SET on_at=excluded.on_at, off_at=''", (owner, kind, now))
            elif not on:
                conn.execute("INSERT INTO hl_consent(owner, kind, on_at, off_at) VALUES(?,?,'',?) "
                             "ON CONFLICT(owner, kind) DO UPDATE SET on_at='', off_at=excluded.off_at", (owner, kind, now))
                removed = self._purge(conn, owner, kind)
            self._bump(conn, owner)
        return {"consent": self.consent(owner), "removed": removed, "rev": self.rev(owner)}

    def _purge(self, conn: Any, owner: str, kind: str) -> dict[str, int]:
        if kind == "behavior":
            return {"events": conn.execute("DELETE FROM hl_events WHERE owner=?", (owner,)).rowcount,
                    "candidates": conn.execute("DELETE FROM hl_candidates WHERE owner=?", (owner,)).rowcount,
                    "cases": conn.execute("DELETE FROM hl_cases WHERE owner=?", (owner,)).rowcount}
        return {"comparisons": conn.execute("DELETE FROM hl_compare WHERE owner=?", (owner,)).rowcount}

    @retry_locked
    def forget_all(self, owner: str) -> dict[str, Any]:
        """둘 다 끄고 모두 지운다. 「다음에도」로 옮긴 기억은 본인이 고른 명시 기억이라 내 기억 화면에 남는다."""
        out: dict[str, int] = {}
        for k in CONSENTS:
            out.update(self.set_consent(owner, k, False)["removed"])
        return {"removed": out, "rev": self.rev(owner)}

    @retry_locked
    def forget_ranking(self, owner: str) -> int:
        """코파일럿 행동 기록을 지우면(/api/me/copilot/memory) 그 기록으로 만든 비교도 지운다."""
        if not owner:
            return 0
        with closing(self._conn()) as conn, conn:
            n = conn.execute("DELETE FROM hl_compare WHERE owner=?", (owner,)).rowcount
            self._bump(conn, owner)
        return n

    @retry_locked
    def purge_account(self, owner: str, room_id: str = "") -> None:
        """계정 정리(방 저장소의 purge_hooks). room_id 가 있으면 방 하나를 지운 것이라 여기서는 할 일이 없다."""
        if room_id or not owner:
            return
        with closing(self._conn()) as conn, conn:
            for t in ("hl_events", "hl_candidates", "hl_cases", "hl_compare", "hl_consent", "hl_rev"):
                conn.execute(f"DELETE FROM {t} WHERE owner=?", (owner,))

    # ------------------------------------------------------------ 사건 연결
    @retry_locked
    def record(self, owner: str, *, work_id: str, stage: str, output_kind: str = "", target_ref: str = "", revision: str = "",
               final_ref: str = "", week: str = "", autosave: bool = False, retry: bool = False, reason: str = "",
               before: Optional[str] = None, after: Optional[str] = None) -> dict[str, Any]:
        """사건 한 건. 수정(edit)은 before · after 를 여기서 해석하고 글은 버린다. 동의가 없으면 아무것도 남기지 않는다."""
        if not self.is_on(owner, "behavior"):
            return {"recorded": False, "why": "consent_off"}
        work_id, stage = _ref(work_id), str(stage or "")
        if not work_id:
            raise Refused("작업 번호(work_id)가 필요합니다.")
        if stage not in STAGES:
            raise Refused(f"단계는 {', '.join(STAGES)} 중 하나입니다.")
        kind = output_kind if output_kind in OUTPUT_KINDS else ""
        summary: dict[str, Any] = {}
        if stage == "edit":
            summary = summarize(interpret_edit(before or "", after or ""))
        elif stage == "failure":
            summary = {"classes": {"connection": 1}, "format_signatures": [], "parts": 1,
                       "note": "인증 실패 · 시간 초과 · 무반응은 연결 장애다. 거절로 배우지 않는다."}
        elif stage == "correct":
            summary = {"classes": {"unknown": 1}, "format_signatures": [], "parts": 1}
        now = self._now()
        with closing(self._conn()) as conn, conn:
            seq = conn.execute("SELECT COALESCE(MAX(seq),0)+1 AS n FROM hl_events WHERE owner=? AND work_id=?", (owner, work_id)).fetchone()["n"]
            eid = _new("he")
            conn.execute("INSERT INTO hl_events(event_id, owner, work_id, seq, stage, output_kind, target_ref, revision, final_ref, week, "
                         "autosave, retry, reason, summary_json, at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (eid, owner, work_id, seq, stage, kind, _ref(target_ref), _ref(revision), _ref(final_ref), _ref(week)[:10],
                          int(bool(autosave)), int(bool(retry)), _ref(reason)[:40], json.dumps(summary, ensure_ascii=False), now))
            self._bump(conn, owner)
        out: dict[str, Any] = {"recorded": True, "event_id": eid, "seq": seq, "summary": summary}
        if stage == "save" and final_ref and not autosave and not retry and kind:
            ask = self._maybe_candidate(owner, kind)
            if ask:
                out["ask"] = ask
        return out

    def chain(self, owner: str, work_id: str) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM hl_events WHERE owner=? AND work_id=? ORDER BY seq", (owner, _ref(work_id)))
        return [{k: r[k] for k in ("seq", "stage", "output_kind", "target_ref", "revision", "final_ref", "week", "at")}
                | {"summary": json.loads(r["summary_json"] or "{}")} for r in rows]

    def _finals(self, conn: Any, owner: str, kind: str) -> list[dict[str, Any]]:
        """서로 다른 최종본: 자동 저장 · 재시도 제외, 같은 작업의 같은 주 갈래는 하나로(가장 늦은 것), 같은 최종본 번호도 하나로."""
        rows = conn.execute("SELECT * FROM hl_events WHERE owner=? AND output_kind=? AND stage='save' AND final_ref<>'' "
                            "AND autosave=0 AND retry=0 ORDER BY at DESC, seq DESC", (owner, kind)).fetchall()
        seen_work, seen_final, out = set(), set(), []
        for r in rows:
            wk = (r["work_id"], r["week"] or r["at"][:10])
            if wk in seen_work or r["final_ref"] in seen_final:
                continue
            seen_work.add(wk)
            seen_final.add(r["final_ref"])
            out.append(r)
        return out

    def _sigs_for(self, conn: Any, owner: str, save: dict[str, Any]) -> set[str]:
        """그 최종본에 이르기까지(같은 작업 · 같은 주, 저장 시각 이전)의 사람 수정에서 서식만 바뀐 표지."""
        rows = conn.execute("SELECT summary_json, week, at FROM hl_events WHERE owner=? AND work_id=? AND stage='edit' AND at<=?",
                            (owner, save["work_id"], save["at"])).fetchall()
        wk = save["week"]
        out: set[str] = set()
        for r in rows:
            if wk and r["week"] and r["week"] != wk:
                continue
            out.update(json.loads(r["summary_json"] or "{}").get("format_signatures") or [])
        return out

    def _maybe_candidate(self, owner: str, kind: str) -> Optional[dict[str, Any]]:
        """최근 최종본 4건 중 3건 이상에 같은 서식 수정 → 비공개 후보. 작업을 마친 지금 한 번만 묻는다."""
        now = self._now()
        with closing(self._conn()) as conn, conn:
            finals = self._finals(conn, owner, kind)[:WINDOW]
            if len(finals) < WINDOW:
                return None
            per = [self._sigs_for(conn, owner, f) for f in finals]
            count = Counter(s for sigs in per for s in sigs if sign_ask(s))
            hits = [(n, s) for s, n in count.items() if n >= NEED]
            if not hits:
                return None
            made = None
            for n, sig in sorted(hits, reverse=True):
                if conn.execute("SELECT 1 FROM hl_candidates WHERE owner=? AND output_kind=? AND signature=?", (owner, kind, sig)).fetchone():
                    continue  # 이미 물었거나 고른 것 — 같은 것을 다시 만들지 않는다
                cid = _new("hc")
                evidence = [f["final_ref"] for f, sigs in zip(finals, per) if sig in sigs]
                conn.execute("INSERT INTO hl_candidates(cand_id, owner, output_kind, signature, state, evidence_json, created_at, asked_at) "
                             "VALUES(?,?,?,?,?,?,?,?)", (cid, owner, kind, sig, "asked" if made is None else "pending",
                                                         json.dumps(evidence), now, now if made is None else ""))
                if made is None:
                    made = cid
            if made:
                self._bump(conn, owner)
        return self.candidate(owner, made) if made else None

    # ------------------------------------------------------------ 후보
    def _cand_out(self, r: dict[str, Any]) -> dict[str, Any]:
        q, rule = sign_ask(r["signature"]) or ("", "")
        kind = OUTPUT_KINDS.get(r["output_kind"], r["output_kind"])
        ev = json.loads(r["evidence_json"] or "[]")
        return {"id": r["cand_id"], "output_kind": r["output_kind"], "kind_label": kind, "signature": r["signature"],
                "question": f"다음 {kind}에도 {q}" if q else "", "rule": f"{kind}에서는 {rule}" if rule else "",
                "state": r["state"], "evidence": len(ev), "window": WINDOW,
                "because": f"최근 {kind} 최종본 {WINDOW}건 중 {len(ev)}건에서 같은 서식으로 고쳤습니다.",
                "created_at": r["created_at"], "asked_at": r["asked_at"], "decided_at": r["decided_at"], "memory_id": r["memory_id"]}

    def candidate(self, owner: str, cand_id: str) -> dict[str, Any]:
        r = self._one("SELECT * FROM hl_candidates WHERE cand_id=? AND owner=?", (cand_id, owner)) if owner else None
        if r is None:
            raise Refused("후보를 찾을 수 없습니다.", 404, "not_found")
        return self._cand_out(r)

    @retry_locked
    def sweep(self, owner: str) -> int:
        """확정하지 않은 후보(물음 · 나중에)는 30일 뒤 「버릴까요」로 바꾼다. 지우지 않는다 — 본인이 고른다."""
        cut = (_parse(self._now()) or datetime.now(timezone.utc)) - timedelta(days=STALE_DAYS)
        with closing(self._conn()) as conn, conn:
            n = conn.execute("UPDATE hl_candidates SET state='stale' WHERE owner=? AND state IN ('pending','asked','later') AND created_at<?",
                             (owner, cut.isoformat(timespec="seconds"))).rowcount
            if n:
                self._bump(conn, owner)
        return n

    def candidates(self, owner: str) -> list[dict[str, Any]]:
        if not owner:
            return []
        self.sweep(owner)
        return [self._cand_out(r) for r in self._all("SELECT * FROM hl_candidates WHERE owner=? ORDER BY created_at DESC", (owner,))]

    @retry_locked
    def next_ask(self, owner: str) -> Optional[dict[str, Any]]:
        """작업을 마친 뒤 화면이 한 번 묻는다. 한 번 보인 물음은 다시 띄우지 않는다(설정 화면에는 남는다). 「나중에」는 그 날짜가 지나면 한 번 더."""
        if not self.is_on(owner, "behavior"):
            return None
        self.sweep(owner)
        now = self._now()
        with closing(self._conn()) as conn, conn:
            r = conn.execute("SELECT * FROM hl_candidates WHERE owner=? AND ((state='asked' AND shown_at='') OR "
                             "(state='later' AND later_until<>'' AND later_until<=?)) ORDER BY created_at LIMIT 1", (owner, now)).fetchone()
            if r is None:
                r = conn.execute("SELECT * FROM hl_candidates WHERE owner=? AND state='pending' ORDER BY created_at LIMIT 1", (owner,)).fetchone()
                if r is None:
                    return None
            conn.execute("UPDATE hl_candidates SET state=CASE WHEN state IN ('pending','later') THEN 'asked' ELSE state END, "
                         "asked_at=CASE WHEN asked_at='' THEN ? ELSE asked_at END, shown_at=?, later_until='' WHERE cand_id=?",
                         (now, now, r["cand_id"]))
        return self.candidate(owner, r["cand_id"])

    @retry_locked
    def answer(self, owner: str, cand_id: str, answer: str, *, teach: Optional[Callable[[str, str], str]] = None) -> dict[str, Any]:
        """apply: 본인 기억으로 옮김 · once: 이번만(올리지 않음) · later: 7일 뒤 한 번 더 · discard: 버림(같은 것을 다시 만들지 않음)."""
        if answer not in ANSWERS:
            raise Refused(f"답은 {', '.join(ANSWERS)} 중 하나입니다.")
        c = self.candidate(owner, cand_id)
        if c["state"] in ("confirmed", "declined", "once"):
            raise Refused("이미 고른 후보입니다.", 409, "already_decided")
        now = self._now()
        memory_id = ""
        if answer == "apply":
            if teach is None:
                raise Refused("기억 저장소를 열지 못했습니다.", 503, "no_memory")
            memory_id = teach(owner, c["rule"])
        state = {"apply": "confirmed", "once": "once", "later": "later", "discard": "declined"}[answer]
        later = ((_parse(now) or datetime.now(timezone.utc)) + timedelta(days=LATER_DAYS)).isoformat(timespec="seconds") if answer == "later" else ""
        with closing(self._conn()) as conn, conn:
            conn.execute("UPDATE hl_candidates SET state=?, decided_at=?, later_until=?, memory_id=?, shown_at=CASE WHEN ?='later' THEN '' "
                         "ELSE shown_at END WHERE cand_id=? AND owner=?",
                         (state, "" if answer == "later" else now, later, memory_id, answer, cand_id, owner))
            self._bump(conn, owner)
        return self.candidate(owner, cand_id)

    # ------------------------------------------------------------ 사례 · 검색
    @retry_locked
    def add_case(self, owner: str, *, kind: str, text: str, work_kind: str = "", target_ref: str = "", revision: str = "",
                 conditions: str = "", source_ref: str = "", verified: bool = False) -> dict[str, Any]:
        """본인이 남기는 검토 경험 · 반례(· 개인 서식). 수치는 넣지 않는다 — 값은 원본 번호(source_ref)로만 잇는다."""
        if not self.is_on(owner, "behavior"):
            raise Refused("이력 사례를 남기려면 먼저 「반복 수정에서 선호 후보 찾기 · 내 이력 사례 참고」를 켜 주세요.", 403, "consent_off")
        if kind not in CASE_KINDS:
            raise Refused("사례 종류가 올바르지 않습니다.")
        t = re.sub(r"\s+", " ", str(text or "")).strip()
        cond = re.sub(r"\s+", " ", str(conditions or "")).strip()
        if len(t) < 4:
            raise Refused("사례를 한 문장 이상 적어 주세요.", 422, "case_rejected")
        if len(t) > MAX_CASE or len(cond) > MAX_CASE:
            raise Refused(f"사례 한 건은 {MAX_CASE}자까지입니다.", 422, "case_rejected")
        if _NUMERIC.search(t) or _NUMERIC.search(cond):
            raise Refused("측정값 · 설계값은 사례에 적지 않습니다. 값은 원본 번호로 이어 주세요(다음 과제에서 현재 원본으로 다시 계산합니다).",
                          422, "case_value")
        cid = _new("hk")
        now = self._now()
        with closing(self._conn()) as conn, conn:
            conn.execute("INSERT INTO hl_cases(case_id, owner, kind, work_kind, target_ref, revision, conditions, text, source_ref, verified, "
                         "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (cid, owner, kind, work_kind if work_kind in OUTPUT_KINDS else "", _ref(target_ref), _ref(revision), cond, t,
                          _ref(source_ref), int(bool(verified)), now))
            self._bump(conn, owner)
        return self._case_out(self._one("SELECT * FROM hl_cases WHERE case_id=?", (cid,)))  # type: ignore[arg-type]

    @staticmethod
    def _case_out(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["case_id"], "kind": r["kind"], "kind_label": CASE_KINDS.get(r["kind"], r["kind"]), "work_kind": r["work_kind"],
                "work_label": OUTPUT_KINDS.get(r["work_kind"], ""), "target_ref": r["target_ref"], "revision": r["revision"],
                "conditions": r["conditions"], "text": r["text"], "source_ref": r["source_ref"], "verified": bool(r["verified"]),
                "last_used_at": r["last_used_at"], "created_at": r["created_at"]}

    def cases(self, owner: str) -> list[dict[str, Any]]:
        return [self._case_out(r) for r in self._all("SELECT * FROM hl_cases WHERE owner=? ORDER BY created_at DESC", (owner,))] if owner else []

    @retry_locked
    def delete_case(self, owner: str, case_id: str) -> dict[str, Any]:
        with closing(self._conn()) as conn, conn:
            n = conn.execute("DELETE FROM hl_cases WHERE case_id=? AND owner=?", (case_id, owner)).rowcount if owner else 0
            if not n:
                raise Refused("사례를 찾을 수 없습니다.", 404, "not_found")
            self._bump(conn, owner)
        return {"deleted": case_id, "rev": self.rev(owner)}

    def recall(self, owner: str, query: str, *, work_kind: str = "", target_ref: str = "", revision: str = "", exact_ref: str = "",
               as_of: str = "", exclude_refs: Iterable[str] = (), exclude_ids: Iterable[str] = (),
               official: Sequence[dict[str, Any]] = (), similar: Callable[[str, str], float] = char_cosine,
               touch: bool = False) -> dict[str, Any]:
        """다음 요청에 참고할 내 이력(2.12 검색). 동의가 꺼져 있으면 비운다. 공식 근거(official)는 개수 제한 없이 그대로 돌려준다.

        as_of · exclude_refs 는 시간 분할 평가용이다: 평가 대상 최종본과 그 뒤의 사례는 섞지 않는다."""
        base = {"official": list(official), "rev": self.rev(owner), "limits": RECALL_LIMIT}
        if not self.is_on(owner, "behavior"):
            return {**base, "cases": [], "why": "consent_off", "left_out": []}
        skip_refs, skip_ids = {_ref(x) for x in exclude_refs if x}, {str(x) for x in exclude_ids if x}
        rows = self._all("SELECT * FROM hl_cases WHERE owner=?", (owner,))   # ① 권한 · 범위: 본인 것만
        left_out: list[dict[str, str]] = []
        pool: list[dict[str, Any]] = []
        for r in rows:
            why = ""
            if r["case_id"] in skip_ids:
                why = "이번만 제외"
            elif as_of and r["created_at"] >= as_of:
                why = "평가 기간 뒤의 기록"
            elif r["source_ref"] and r["source_ref"] in skip_refs:
                why = "평가 대상 최종본"
            elif work_kind and r["work_kind"] and r["work_kind"] != work_kind:
                why = "다른 업무 종류"        # ② 업무 종류 · 대상
            elif target_ref and r["target_ref"] and r["target_ref"] != _ref(target_ref):
                why = "다른 대상"
            if why:
                left_out.append({"id": r["case_id"], "why": why})
                continue
            pool.append(r)
        exact = [r for r in pool if exact_ref and r["source_ref"] == _ref(exact_ref)]      # ③ 같은 기록 번호는 정확히
        rest = [r for r in pool if r not in exact]
        q = str(query or "")
        docs = [f"{r['text']} {r['conditions']}" for r in rest]
        bm = rt.bm25_scores(q, docs) if q and docs else [0.0] * len(docs)
        sim = [similar(q, d) for d in docs] if q else [0.0] * len(docs)
        keyed = [r["case_id"] for r in rest]
        fused = rt.rrf_fuse([([keyed[i] for i in sorted(range(len(rest)), key=lambda i: -bm[i]) if bm[i] > 0], 1.0),
                             ([keyed[i] for i in sorted(range(len(rest)), key=lambda i: -sim[i]) if sim[i] >= 0.12], 1.0)])
        related = [r for r in rest if r["case_id"] in fused]                                 # ④ 관련 없는 것은 비운다
        related.sort(key=lambda r: (-int(r["verified"]), -fused[r["case_id"]], r["created_at"]))  # ⑥ 검증된 것 먼저
        seen_text: set[str] = set()
        picked: list[dict[str, Any]] = []
        per: Counter = Counter()
        for r in exact + related:
            sig = hashlib.sha1(re.sub(r"\s+", "", r["text"]).encode()).hexdigest()          # ⑤ 중복 사본 제거
            if sig in seen_text:
                left_out.append({"id": r["case_id"], "why": "같은 내용의 사본"})
                continue
            if per[r["kind"]] >= RECALL_LIMIT.get(r["kind"], 1):
                left_out.append({"id": r["case_id"], "why": "첫 시범 개수 제한"})
                continue
            seen_text.add(sig)
            per[r["kind"]] += 1
            out = self._case_out(r)
            out["match"] = "exact" if r in exact else "similar"
            out["same_revision"] = (not revision or not r["revision"] or r["revision"] == _ref(revision))
            out["carry"] = ("절차 · 확인 항목만 참고합니다. 수치와 합격 여부는 현재 원본으로 다시 확인합니다."
                            if r["kind"] != "format" else "표현만 참고합니다.")
            picked.append(out)
        if touch and picked:
            with closing(self._conn()) as conn, conn:
                conn.executemany("UPDATE hl_cases SET last_used_at=? WHERE case_id=?", [(self._now(), p["id"]) for p in picked])
        return {**base, "cases": picked, "left_out": left_out}

    # ------------------------------------------------------------ 추천 비교
    @retry_locked
    def compare(self, owner: str, email: str, impressions: Any, *, prior: Sequence[float], now: Optional[datetime] = None,
                policy_vars: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """내 추천 순서 비교를 한 번 돌리고 비교 기록으로만 남긴다. impressions 는 코파일럿 저장소(_rows 가 있는 것)다."""
        from .work_calendar import KST

        if not self.is_on(owner, "ranking"):
            raise Refused("추천 순서 비교를 켜야 돌릴 수 있습니다.", 403, "consent_off")
        since = _parse(self.consent(owner)["ranking"]["since"])
        moment = (now or datetime.now(KST)).astimezone(KST)
        since_kst = since.astimezone(KST).isoformat() if since else moment.isoformat()
        rows = impressions._rows(
            "SELECT i.impression_id, i.request_id, i.ts, i.position, i.ranker, i.propensity, i.features_json, i.p_accept, "
            "max(o.outcome='executed') AS y FROM copilot_impressions i JOIN copilot_outcomes o USING(impression_id) "
            "WHERE i.user_email=? AND i.position>0 AND i.ts>=? AND i.propensity>0 AND i.ranker<>'' "
            "AND o.outcome IN ('executed','expired','dismissed','not_needed') GROUP BY i.impression_id ORDER BY i.ts",
            (str(email or "").strip().lower(), since_kst))
        data = [{"ts": r["ts"], "request_id": r["request_id"], "position": int(r["position"]),
                 "features": json.loads(r["features_json"] or "[]"), "p_accept": r["p_accept"], "y": int(r["y"] or 0)} for r in rows]
        split = (moment - timedelta(days=EVAL_DAYS)).isoformat()
        result = compare_rows(data, split_at=split, prior=prior)
        result.update(since=since_kst, created_at=self._now(), policy=policy_vars or {},
                      basis="동의한 뒤의 내 노출 기록 중 위치 · 정책 · 확률 · 후속 결과가 이어진 것만. 다른 사람 기록 · 팀 모형 미사용.")
        cid = _new("hq")
        with closing(self._conn()) as conn, conn:
            conn.execute("INSERT INTO hl_compare(compare_id, owner, created_at, result_json) VALUES(?,?,?,?)",
                         (cid, owner, result["created_at"], json.dumps(result, ensure_ascii=False)))
        return {"id": cid, **result}

    def comparisons(self, owner: str, limit: int = 5) -> list[dict[str, Any]]:
        rows = self._all("SELECT * FROM hl_compare WHERE owner=? ORDER BY created_at DESC LIMIT ?", (owner, limit)) if owner else []
        return [{"id": r["compare_id"], **json.loads(r["result_json"])} for r in rows]

    # ------------------------------------------------------------ 운영 건수(이름 없음)
    def team_counts(self) -> dict[str, Any]:
        """관리 화면용 건수. 누가 켰는지 · 개인별 수락 성향은 내보내지 않는다(C5)."""
        on = {k: int((self._one("SELECT count(*) AS n FROM hl_consent WHERE kind=? AND on_at<>''", (k,)) or {}).get("n", 0)) for k in CONSENTS}
        states = {r["state"]: int(r["n"]) for r in self._all("SELECT state, count(*) AS n FROM hl_candidates GROUP BY state")}
        verdicts: Counter = Counter()
        for r in self._all("SELECT result_json FROM hl_compare"):
            verdicts[json.loads(r["result_json"]).get("verdict", "")] += 1
        return {"consent_on": on, "candidates": states, "comparisons": dict(verdicts), "applied": 0}


# ================================================================ 주간보고 연결 (단위 15 의 제출 지점)
def weekly_chain(draft: dict[str, Any]) -> tuple[str, str]:
    """개인 초안의 AI 줄(lines.results · plans)과 낸 글. AI 줄이 없으면 제안이 없던 것이다."""
    ln = draft.get("lines") or {}
    ai_r = [r.get("text", "") for r in ln.get("results", []) if isinstance(r, dict) and r.get("text")]
    ai_p = [r.get("text", "") for r in ln.get("plans", []) if isinstance(r, dict) and r.get("text")]
    before = "\n".join(f"- {t}" for t in ai_r + ai_p)  # 초안 작성기와 같은 모양(weekly_writer: 「- 」 줄)
    after = "\n".join([str(draft.get("result") or ""), str(draft.get("plan") or "")])
    return before, after


class HistoryLearning:
    """저장소 + 운영 스위치 + 기억 연결. 스위치(history_learning)가 허락하지 않으면 새로 모으지 않는다(읽기 · 끄기 · 지우기는 된다)."""

    SWITCH = "history_learning"

    def __init__(self, engine: Any, store: Optional[HistoryStore] = None):
        self.engine = engine
        self.store = store or HistoryStore(engine.settings.db_path)

    def allowed(self, email: str) -> bool:
        ro = getattr(self.engine, "rollout", None)
        return bool(email) and (ro is None or ro.allowed(self.SWITCH, email))

    def account(self, email: str) -> str:
        return self.engine.ops.account_id(email, create=False) if email else ""

    def teach(self, owner: str, text: str) -> str:
        mem = getattr(self.engine, "copilot_memory", None)
        if mem is None:
            raise Refused("기억 저장소를 열지 못했습니다.", 503, "no_memory")
        out = mem.teach(owner, text, origin="behavior", said="반복한 수정을 확인함", route="history")
        return str(out["memory"]["id"])

    def observe_weekly(self, email: str, week: Any, drafts: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        """주간보고 제출 한 번: 과제마다 제안 → 수정 → 저장을 잇는다. 동의 · 스위치가 없으면 아무것도 남기지 않는다."""
        owner = self.account(email)
        if not owner or not self.allowed(email) or not self.store.is_on(owner, "behavior"):
            return []
        wk = week.isoformat() if hasattr(week, "isoformat") else str(week)
        asks = []
        for iid, d in drafts.items():
            before, after = weekly_chain(d)
            work = f"weekly:{wk}:{iid}"
            common = {"work_id": work, "output_kind": "weekly_report", "target_ref": f"report_item:{iid}", "week": wk}
            if before:
                self.store.record(owner, stage="proposal", **common)
                self.store.record(owner, stage="edit", before=before, after=after, **common)
            got = self.store.record(owner, stage="save", final_ref=f"{work}:v{d.get('version', '')}", **common)
            if got.get("ask"):
                asks.append(got["ask"])
        return asks
