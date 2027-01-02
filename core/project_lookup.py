"""Platform 4.82.0 · 과제 조회 분기와 이름 찾기 (5.0 설계안 작업 단위 03, ADR 082).

Slack 에서 링크 없이 「P17 어디까지 됐어?」, 「칫솔 과제 보여줘」, 「지금 우리 과제 뭐 진행 중이야?」처럼 물어도
새 아이디어방 · 과제 · 연구 의뢰를 만들지 않고 02 의 공통 현황(core/project_status.py)으로 답하게 한다(설계안 10.1 · 10.4).

- classify: 규칙으로만 조회 의도를 가린다. 모델을 부르지 않는다. 쓰기 · 작성 · 조사 동사가 있으면 조회로 보지 않는다.
- resolve: 그 사람이 볼 수 있는 과제 안에서만 찾는다(02 의 Viewer.allowed). 볼 수 없는 과제는 후보 · 건수에도 넣지 않는다.
  찾는 순서는 명시한 과제 코드 → 이름(과제명 · 개요서 제목 · 채널 이름) → 본인이 직전에 고른 과제 → 연결된 스레드.
  이름과 스레드가 서로 다른 과제를 가리키면 어느 쪽인지 먼저 묻는다.
- 이 모듈은 읽기만 한다. bb.get_project(없으면 만든다)를 부르지 않는다.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Optional

MAX_CANDIDATES = 5
MAX_LEN = 100
RECENT_TTL = 15 * 60  # 설계안 10.4: 후속 질문 대상은 짧게 유지(예: 15분)

CODE = re.compile(r"\b([A-Za-z]{2,5})-(\d{2,4})-(\d{2,3})\b")
CODE_TAIL = re.compile(r"^\d{2,4}-\d{2,3}$")
_MENTION = re.compile(r"<[@#!][^>]*>")
_URL = re.compile(r"<https?://[^>]*>|https?://\S+")

# 조회가 아닌 일(작성 · 변경 · 조사 · 해석). 이런 말이 있으면 기존 경로로 보낸다.
WORK = re.compile(
    r"(만들|작성|설계해|검토해|비교해|분석|조사|올려|등록|발의|요약|정리해|해소|승인|바꿔|바꾸|수정|추가해|생성|삭제|지워|"
    r"보내|공유해|초안|계산|추천|제안해|써\s*줘|그려|옮겨|배정|지정해|예약|취소|반론|검증해|"
    r"문헌|특허|논문|방법|원리|이유|왜|원인|해결책|대안|아이디어로|어떻게\s*(하|풀|해야|만))"
)
REPORT = re.compile(r"(습니다|합니다|입니다|했어요|했음|했다|예정|공유)")
# 강한 조회 표현: 이것만으로 조회로 본다(대상을 못 찾으면 「찾지 못함」으로 답하고 새 방을 만들지 않는다).
STRONG = re.compile(
    r"(어디\s*까지|현황|진행\s*(상황|상태|률|율|도)|진행\s*중|진척|상태\s*(는|가|좀|알려|보여|어때|$)|"
    r"몇\s*(건|개|단계)|어떻게\s*(됐|되었|돼\s*가|되어\s*가)|얼마나\s*(됐|되었|남았|진행)|다\s*(됐|끝났)|"
    r"(완료|끝)\s*(됐|났|되었)|남은\s*(일|단계|거|것)|병목\s*(은|이|몇|있|현황|수)|막힌\s*(거|것|게)\s*(있|뭐|몇))"
)
# 약한 조회 표현: 과제를 실제로 찾았을 때만 조회로 본다.
WEAK = re.compile(r"(보여\s*줘|보여\s*주세요|보여\s*줄래|알려\s*줘|알려\s*주세요|알려\s*줄래)")
PROJECT_WORD = re.compile(r"(과제|프로젝트)")
LIST = re.compile(r"(뭐|무엇|뭘|뭣|목록|리스트|몇\s*개|몇\s*건|전체|전부|다\s*보여|있어|있나|있는지|진행\s*중|하고\s*있)")
MINE = re.compile(r"(내\s*(거|것|꺼|담당|과제|프로젝트)|나한테|내가\s*맡|제\s*(담당|과제))")
ALL = re.compile(r"(전체|전부|모든|팀\s*전체)")

# 대상 이름을 뽑을 때 지우는 표현
_STRIP = re.compile(
    r"(어디\s*까지|현황|진행\s*(상황|상태|률|율|도|중인|중|하는)|진행|진척|상태|상황|몇\s*(건|개|단계)|"
    r"어떻게\s*(됐|되었|돼\s*가|되어\s*가)\S*|얼마나\s*(됐|되었|남았|진행)\S*|다\s*(됐|끝났)\S*|(완료|끝)\s*(됐|났|되었)\S*|"
    r"남은\s*(일|단계|거|것)|병목|막힌\s*(거|것|게)|보여\s*(줘|주세요|줄래)|알려\s*(줘|주세요|줄래)|"
    r"내\s*(거|것|꺼|담당|과제|프로젝트)|나한테|내가\s*맡은|과제|프로젝트|지금|현재|우리|좀|혹시|전체|전부|모든|목록|리스트)"
)
_STOP = {"이", "그", "저", "이거", "그거", "저거", "이번", "이번주", "여기", "거기", "스레드", "이스레드", "뭐", "뭐야", "무엇", "뭘",
         "어디", "까지", "됐어", "됐나", "됐니", "되었나", "있어", "있나", "있는지", "있는", "있어요", "중", "중인", "중이야",
         "이야", "야", "요", "만", "다", "건", "개", "거", "것", "꺼", "팀", "나", "내", "제", "하고", "하는", "어때", "어때요",
         "주세요", "줘", "은", "는", "가", "를", "을", "의", "도", "돼", "되어", "가고", "있니", "인가", "인지"}
_PARTICLES = ("이야", "에서", "으로", "은", "는", "이", "가", "을", "를", "의", "도", "만", "요", "야", "로", "에", "랑", "과", "와")
_NORM = re.compile(r"[^0-9a-z가-힣]+")


def norm(text: str) -> str:
    return _NORM.sub("", (text or "").lower())


@dataclass
class Intent:
    kind: str                 # list · project
    scope: str = "visible"    # list 범위: visible · mine
    terms: list[str] = field(default_factory=list)  # 이름 후보 낱말
    codes: list[str] = field(default_factory=list)  # 명시한 과제 코드(대문자)
    strong: bool = True       # False 면 과제를 실제로 찾았을 때만 조회로 본다


def _clean(text: str) -> str:
    return _URL.sub(" ", _MENTION.sub(" ", text or "")).strip()


def _terms(text: str) -> list[str]:
    body = CODE.sub(" ", _STRIP.sub(" ", text))
    out: list[str] = []
    for raw in re.split(r"[\s,./!?~…·:;()\[\]{}'\"“”‘’]+", body):
        tok = raw.strip()
        if not tok or tok in _STOP:
            continue
        for p in _PARTICLES:
            if len(tok) > len(p) + 1 and tok.endswith(p):
                tok = tok[: -len(p)]
                break
        if tok in _STOP or len(norm(tok)) < 2:
            continue
        out.append(tok)
    return out


def classify(text: str) -> Optional[Intent]:
    """조회 질문이면 Intent, 아니면 None. 규칙만 쓴다(모델 0회)."""
    t = _clean(text)
    # 여러 줄 · 긴 글 · 「…입니다」식 보고는 질문이 아니라 공유 글로 본다(기존처럼 아이디어방으로 간다)
    if not t or "\n" in t or len(t) > MAX_LEN or WORK.search(t) or (REPORT.search(t) and "?" not in t):
        return None
    strong, weak = bool(STRONG.search(t)), bool(WEAK.search(t))
    project_word = bool(PROJECT_WORD.search(t))
    mine = bool(MINE.search(t)) and not ALL.search(t)
    codes = [f"{a.upper()}-{b}-{c}" for a, b, c in CODE.findall(t)]
    terms = _terms(t)
    if not (strong or weak or mine):
        return None
    if not codes and not terms:
        # 대상이 없는 질문: 「지금 우리 과제 뭐 진행 중이야?」 「내 거만 보여줘」 → 목록, 「어디까지 됐어?」 → 스레드 · 직전 대상
        if mine or (project_word and (LIST.search(t) or strong or weak)):
            return Intent("list", scope="mine" if mine else "visible")
        return Intent("project", strong=strong) if strong else None
    return Intent("project", codes=codes, terms=terms, strong=strong or (project_word and weak))


# ---------------------------------------------------------------- 대상 찾기
@dataclass
class Resolution:
    status: str               # one · many · confirm · none
    project_ids: list[str] = field(default_factory=list)
    via: str = ""             # code · name · recent · thread
    total: int = 0            # 찾은 후보 수(MAX_CANDIDATES 를 넘을 수 있음)


def _names(engine: Any, pid: str, project: Any, meta: dict[str, Any], channels: dict[str, str]) -> list[str]:
    from .project_names import display_name
    brief = (meta.get("brief") or {}) if isinstance(meta.get("brief"), dict) else {}
    m = {**meta, "brief_title": brief.get("title", "") or meta.get("brief_title", "")}
    out = [display_name(pid, getattr(project, "project_name", "") or "", m, channels),
           getattr(project, "project_name", "") or "", m.get("brief_title", "")]
    ch = channels.get(pid) or channels.get(meta.get("main_channel_id") or pid.split(":", 1)[0]) or ""
    if ch:
        out.append(ch)
    return [n for n in out if n and n != pid]


def _name_score(names: list[str], terms: list[str]) -> int:
    keys = [norm(n) for n in names if norm(n)]
    toks = [norm(t) for t in terms if norm(t)]
    if not keys or not toks:
        return 0
    if any(all(t in k for t in toks) for k in keys):
        return 2
    return 0


def resolve(engine: Any, viewer: Any, intent: Intent, *, thread_pid: str = "", recent_pid: str = "",
            include_test: bool = False) -> Resolution:
    """볼 수 있는 과제에서만 찾는다. 없는 과제와 볼 수 없는 과제는 똑같이 none."""
    allowed = lambda pid: bool(pid) and engine.bb.project_exists(pid) and viewer.allowed(pid)  # noqa: E731
    if intent.codes or intent.terms:
        rows = engine.bb.list_project_rows(include_test=include_test)
        metas = engine.ax.all_project_meta()
        channels = engine.ax.names("channel")
        visible = [(r["project"].project_id, r["project"]) for r in rows if viewer.allowed(r["project"].project_id)]
        if intent.codes:
            want = set(intent.codes)
            hits = [pid for pid, _ in visible if (metas.get(pid, {}).get("project_code") or "").upper() in want]
            if hits:
                return Resolution("one" if len(hits) == 1 else "many", hits[:MAX_CANDIDATES], "code", len(hits))
        tail = [t for t in intent.terms if CODE_TAIL.match(t)]
        if tail:
            hits = [pid for pid, _ in visible
                    if any((metas.get(pid, {}).get("project_code") or "").endswith("-" + t) for t in tail)]
            if hits:
                return Resolution("one" if len(hits) == 1 else "many", hits[:MAX_CANDIDATES], "code", len(hits))
        if intent.terms:
            scored = []
            for pid, project in visible:
                meta = metas.get(pid, {})
                s = _name_score(_names(engine, pid, project, meta, channels), intent.terms)
                if s:
                    archived = meta.get("lifecycle_stage") == "ARCHIVED"
                    scored.append((archived, pid))
            scored.sort()
            hits = [pid for _, pid in scored]
            if len(hits) == 1:
                if thread_pid and thread_pid != hits[0] and allowed(thread_pid):
                    return Resolution("confirm", [hits[0], thread_pid], "name", 1)
                return Resolution("one", hits, "name", 1)
            if hits:
                return Resolution("many", hits[:MAX_CANDIDATES], "name", len(hits))
        return Resolution("none")
    if recent_pid and allowed(recent_pid):
        return Resolution("one", [recent_pid], "recent", 1)
    if thread_pid and allowed(thread_pid):
        return Resolution("one", [thread_pid], "thread", 1)
    return Resolution("none")


# ---------------------------------------------------------------- 후속 질문 대상(조직 · 사용자 · 대화 위치)
class Recent:
    """본인이 직전에 고른 과제와 목록 범위. 다른 사람 · 다른 대화 위치로 넘어가지 않는다."""

    def __init__(self, ttl: float = RECENT_TTL, size: int = 1000):
        self.ttl, self.size = ttl, size
        self._rows: dict[tuple[str, str, str], tuple[float, str, str]] = {}

    def put(self, key: tuple[str, str, str], *, project_id: str = "", scope: str = "") -> None:
        now = time.monotonic()
        self._rows = {k: v for k, v in self._rows.items() if v[0] > now}
        if len(self._rows) >= self.size:
            self._rows.pop(next(iter(self._rows)))
        old = self._rows.get(key)
        pid = project_id or (old[1] if old else "")
        self._rows[key] = (now + self.ttl, pid, scope or (old[2] if old else ""))

    def get(self, key: tuple[str, str, str]) -> tuple[str, str]:
        row = self._rows.get(key)
        if not row or row[0] <= time.monotonic():
            return "", ""
        return row[1], row[2]
