"""Engine 4.26.0 · AX 코파일럿의 기억: 사용자가 가르친 작업 방식을 다음 대화에서도 쓴다 (ADR 085).

- 알아듣기(`detect_teaching`)는 규칙으로만 한다. 모델이 도구를 쓰지 않는 답(심층 분석 · 한도 초과 · 모델 실패)에서도 같게 동작한다.
  「기억해줘」 · 「앞으로」 · 「항상」은 바로 저장하고, 답을 고쳐 준 말(「아니야, …」, 「… 말고 …」)은 한 번 묻기만 한다.
- 본인이 이 대화창에 직접 친 말만 기억이 된다. 첨부 · 웹 · 도구 결과 · 모델의 답에서는 만들지 않는다.
- 비밀번호 · 키 · 토큰과 설계값 · 측정값은 저장하지 않는다. 값은 과제 기준에 둔다.
- 기억은 불변 계정 번호(ADR 078)에 매인다. 팀장 · 운영자도 남의 기억을 읽는 길이 없다.
- 과제를 정하지 않은 기억은 「나의 워크스페이스」(core/me_rooms.py, ADR 083)의 답에도 쓴다. 저장소는 여기 한 곳이다.
- 같은 자리의 새 지시는 앞의 것을 바꾼다(서로 어긋나는 두 기억을 함께 두지 않는다). 되돌리면 앞의 것이 살아난다.
"""
from __future__ import annotations

import hashlib
import re
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

MAX_TEXT = 200
MAX_ACTIVE = 60
PROMPT_MAX_CHARS = 1500       # 답 하나에 넣는 기억의 합계 상한
PROPOSAL_DAYS = 7             # 답하지 않은 「다음에도 이렇게 할까요?」는 이 뒤에 지운다
SAME_RATIO = 0.62             # 같은 일을 다르게 시킨 말로 보는 글자 겹침
ORIGINS = {"say": "대화에서 가르침", "fix": "답을 고쳐 준 말", "legacy": "예전 답변 형식 설정",
           "behavior": "반복한 수정을 본인이 확인함"}  # 4.100.0 (단위 24, ADR 102): 개인 이력 학습 후보에서 「다음에도」


class MemoryRefused(ValueError):
    """저장하지 않는 까닭이 있는 말. reason = secret | value | long | empty | full."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class Teaching:
    kind: str                 # say(바로 저장) | fix(묻기) | vague(무엇을 기억할지 모름)
    text: str                 # 기억할 글
    said: str                 # 사용자가 한 말 그대로
    rest: str = ""            # 기억할 말을 뺀 나머지 요청. 비면 가르치기만 한 말이다


# ================================================================ 알아듣기
_REMEMBER = re.compile(r"기억\s*(?:해|하고\s*있어)\s*(?:줘|주세요|둬|두세요|놔|줄래|주라)|잊지\s*(?:마|말아)(?:\s*(?:줘|주세요))?")
_MARK = re.compile(r"(?:^|(?<=\s))(앞으로(?:는|도)?|항상|언제나|늘|매번|다음부터(?:는)?|이제부터(?:는)?)(?=\s)")
_ORDER = re.compile(r"(?:줘|줘요|주세요|줄래|주라|하세요|쓰세요|하자|써|적어|넣어|빼|말아|지?\s마|마세요|부탁해|부탁해요|부탁드려요|부탁합니다|바랍니다|할\s*것"
                    r"|(?:정리|작성|답|말|표시|표기|설명|요약|번역|계산|비교|확인|포함|제외|사용|인용|검토|보고|기록|시작|참조|추가|통일|첨부|생략|구분|강조)해(?:요)?)\s*[.!~]*$")
# 「앞으로 남은 일정 정리해줘」 · 「일정을 앞으로 당겨줘」처럼 가르치는 말이 아닌 것
_FUTURE = re.compile(r"앞으로\s*(?:남은|할\s*일|해야|일정|계획|예정|진행할|\d|한\s*달|일주일|이번|다음|어떻게|뭐|무엇|뭘|며칠|몇|당겨|옮겨|이동|가\s|보내|넘)")
_ADNOMINAL = re.compile(r"(?:항상|언제나|늘|매번)\s+(?:\S+\s+){0,2}?\S*(?:하는|있는|없는|되는|지는|나는|뜨는|가는|오는|생기는|켜진|꺼진)\s")
_HOW = re.compile(r"(?:말해|답해|대답해|써|적어|작성해|정리해|설명해|요약해|번역해|표시해|표기해|넣어|빼|하지\s*(?:마|말아))\s*(?:줘|줘요|주세요|줄래)?\s*[.!~]*$")
_EVENT = re.compile(r"(?:올라오|생기|나오|들어오|바뀌|변경되|업데이트되|등록되)면")
_FIX_HEAD = re.compile(r"^(?:아니(?:야|요|에요|예요|지)?|아냐|그게\s*아니(?:라|고|야)|틀렸(?:어|어요|습니다)|잘못\s*(?:됐|했|알)\S*)[\s,.!~]+")
_FIX_BODY = re.compile(r"\S(?:이|가)\s*아니(?:라|고)\s|\S\s*말고\s")
_FIX_END = re.compile(r"(?:이야|야|예요|이에요|입니다|이다|적어|써|쓴다|적는다|적습니다|씁니다|해|해요|한다|합니다|줘|주세요)\s*[.!~]*$")
_ONE_OFF = re.compile(r"이거|그거|저거|이것|그것|(?:이|그|저)\s*(?:파일|자료|표|그림|장)\b|방금|아까|다시|어제|오늘|내일|이번|열어|보여|찾아|이동|취소|됐어|괜찮|그만|삭제|지워|왜|뭐|무슨|어디|언제까지")
_DEPENDS = re.compile(r"(?:수신자|받는\s*사람|참조|제목|첨부|기한|담당자?)(?:은|는)\s")
_VAGUE = re.compile(r"^(?:이거|그거|이것|그것|이걸|그걸|방금\s*(?:한\s*)?(?:말한?\s*)?(?:거|것|말)?|지금\s*말한\s*(?:거|것)|위(?:에)?\s*(?:말한\s*)?(?:거|것|내용)|이\s*(?:내용|규칙|방식)|그\s*(?:내용|규칙|방식)|이렇게|그렇게|꼭|좀|잘|다음에도)?$")
_ASK_LIST = re.compile(r"(?:뭐|뭘|무엇을|어떤\s*(?:걸|것을))\s*(?:\S+\s*)?기억\s*(?:하|해|했)|내가\s*가르친\s*(?:거|것|걸|말)|기억(?:하는|하고\s*있는)\s*(?:거|것|목록|내용)")
_ASK_FORGET = re.compile(r"기억.{0,10}(?:지워|삭제|잊어)|잊어\s*(?:줘|주세요|버려)\s*[.!]*$")


def _sentences(message: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?。])\s+|\n+", message) if s.strip()]


def _trim_remember(body: str) -> str:
    """「…라고 기억해줘」에서 앞말만 남긴다."""
    t = body.strip(" ,:：.\"'「」“”")
    t = re.sub(r"\s(?:좀|꼭|잘|이거|이걸|이것)$", "", t)
    t = re.sub(r"(?:이?라고|이?라는\s*(?:거|것|걸|것을))$", "", t)
    t = re.sub(r"다(?:고|는\s*(?:거|것|걸|것을))$", "다", t)
    t = re.sub(r"(?<=는)\s*(?:거|걸|것을|것도)$", " 것", t)
    return t.strip(" ,:：.\"'「」“”")


def _lead_off(text: str) -> str:
    """맨 앞의 「앞으로(는)」 · 「다음부터」만 뗀다. 「항상」은 뜻이 있어 둔다."""
    return re.sub(r"^(?:앞으로(?:는|도)?|다음부터(?:는)?|이제부터(?:는)?)\s+", "", text).strip().rstrip(".!~")


def teaches_how(message: str) -> bool:
    """답하는 방식을 시킨 말인가. 상시 관심 지시(「올라오면 알려줘」)로 잘못 잡힌 말을 가려내는 데 쓴다."""
    m = (message or "").strip()
    return bool(_HOW.search(m)) and not _EVENT.search(m) and not _FUTURE.search(m)


def detect_teaching(message: str, history: Iterable[dict[str, Any]] = ()) -> Optional[Teaching]:
    """이 말이 가르치는 말이면 무엇을 기억할지 돌려준다. 저장은 하지 않는다."""
    msg = (message or "").strip()
    if len(msg) < 4:
        return None
    parts = _sentences(msg)
    for i, s in enumerate(parts):
        hit = _REMEMBER.search(s)
        if not hit:
            continue
        others = [p for j, p in enumerate(parts) if j != i]
        tail = s[hit.end():].strip(" ,:：.!~")
        head = _trim_remember(s[:hit.start()])
        if s.endswith("?") and "줄래" not in hit.group(0):
            continue
        if tail and not re.fullmatch(r"(?:요|응|알겠지|알았지|부탁해|꼭)", tail):
            return Teaching("say", _lead_off(tail), s, " ".join(others))
        if not _VAGUE.match(head):
            return Teaching("say", _lead_off(head), s, " ".join(others))
        if others:    # 「수신자는 구매팀이야. 기억해줘」
            return Teaching("say", _lead_off(" ".join(others)), msg, "")
        last = next((str(h.get("content") or "").strip() for h in reversed(list(history)) if h.get("role") == "user"), "")
        return Teaching("fix", _lead_off(last), msg, "") if 4 <= len(last) <= MAX_TEXT else Teaching("vague", "", msg, "")
    if len(msg) > MAX_TEXT + 100 or re.search(r"(?m)^\s*>", msg):
        return None           # 붙여 넣은 메일 · 문서 속의 「앞으로 …해 주세요」는 본인의 지시로 보지 않는다
    for i, s in enumerate(parts):
        mark = _MARK.search(s)
        if (mark and not s.endswith("?") and _ORDER.search(s) and not _FUTURE.search(s) and not _ADNOMINAL.search(s)
                and not _EVENT.search(s)):
            return Teaching("say", _lead_off(s.rstrip(" .!~")), s, " ".join(p for j, p in enumerate(parts) if j != i))
    return _detect_fix(msg, list(history))


def _detect_fix(msg: str, history: list[dict[str, Any]]) -> Optional[Teaching]:
    """답을 고쳐 준 말. 앞에 답이 있을 때만, 이번 한 번으로 보이는 말은 뺀다."""
    if msg.endswith("?") or not any(h.get("role") == "assistant" and str(h.get("content") or "").strip() for h in history):
        return None
    head = _FIX_HEAD.match(msg)
    body = msg[head.end():].strip() if head else msg
    if not (head or _FIX_BODY.search(body)) or len(body) < 5 or len(body) > MAX_TEXT or _ONE_OFF.search(body) or not _FIX_END.search(body):
        return None
    body = body.rstrip(" .!~")
    alone = len(body) < 15 and not re.search(r"\S(?:은|는)\s", body)
    if alone or _DEPENDS.match(body):
        asked = next((str(h.get("content") or "").strip() for h in reversed(history) if h.get("role") == "user"), "")
        if 4 <= len(asked) <= 80:       # 「수신자는 …」은 그 메일에 대한 말이다. 무엇을 시켰을 때였는지 같이 남긴다
            body = f"「{asked.rstrip(' .!?~')}」라고 하면: {body}"
        elif alone:
            return None                 # 무엇에 대한 말인지 남길 수 없으면 묻지 않는다
    return Teaching("fix", body, msg, msg)


def asks_list(message: str) -> bool:
    m = (message or "").strip()
    return len(m) <= 40 and bool(_ASK_LIST.search(m))


def asks_forget(message: str) -> bool:
    m = (message or "").strip()
    return len(m) <= 60 and bool(_ASK_FORGET.search(m))


def scope_of(text: str, projects: dict[str, str], current: str = "") -> str:
    """이 기억을 쓸 과제. 「이 과제」이거나 과제 이름이 하나로 읽힐 때만 그 과제, 아니면 모든 곳(빈 값)."""
    if current and re.search(r"(?:이|현재|지금)\s*(?:과제|프로젝트)", text):
        return current
    low = text.lower()
    hits = [pid for pid, name in projects.items() if len(name.strip()) >= 2 and name.strip().lower() in low]
    hits = [p for p in hits if not any(p != q and projects[p].strip().lower() in projects[q].lower() and projects[p] != projects[q] for q in hits)]
    if hits:                  # 둘 이상을 말했으면 한 과제로 좁히지 않는다. 「칫솔」과 「칫솔 2세대」가 함께 맞으면 긴 이름이다
        return hits[0] if len(hits) == 1 else ""
    for m in re.finditer(r"([^\s,「」]{2,16})\s*(?:과제|프로젝트)", low):
        near = [pid for pid, name in projects.items() if m.group(1) in name.lower()]
        if len(near) == 1:
            return near[0]
    return ""


# ================================================================ 저장하지 않는 것
_SECRET_WORD = re.compile(r"비밀\s*번호|비번|패스워드|암호(?!화)|password|passwd|passcode|인증\s*키|비밀\s*키|api\s*키|api[\s_-]*key|secret|주민\s*등록|카드\s*번호|계좌\s*번호", re.I)
_SECRET_VALUE = re.compile(r"\b(?:sk|pk|ghp|gho|xox[abp]|glpat|AIza|AKIA)[-_A-Za-z0-9]{8,}|\b\d{6}-[1-4]\d{6}\b|\b(?:\d{4}[- ]){3}\d{4}\b"
                           r"|(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])\b[A-Za-z0-9_\-]{24,}\b|토큰\S*\s*[:=은는]?\s*[A-Za-z0-9_\-]{10,}")
_VALUE = re.compile(r"\d+(?:\.\d+)?\s*(?:mA|µA|μA|uA|A|V|mV|kV|W|mW|kW|Ω|옴|ohm|kΩ|MΩ|mm|um|µm|μm|nm|Hz|kHz|MHz|℃|°C|J|mJ|J/cm²|ms|us|µs|pF|nF|uF|µF|uH|µH|N|kPa|MPa|dB|lux|lx)(?![A-Za-z가-힣0-9])"
                    r"|\d+(?:\.\d+)?\s*(?:mA|V|mm|℃|Ω|W|Hz|ms|nm)(?=(?:이|야|로|으로|예|입|까지|이하|이상|를|을|은|는))")


def check_text(text: str) -> str:
    """저장할 수 있는 글로 다듬는다. 안 되면 MemoryRefused."""
    t = re.sub(r"\s+", " ", str(text or "")).replace("<", "‹").replace(">", "›").strip()
    if len(t) < 2:
        raise MemoryRefused("empty", "무엇을 기억할지 한 문장으로 적어 주세요.")
    if _SECRET_WORD.search(t) or _SECRET_VALUE.search(t):
        raise MemoryRefused("secret", "비밀번호 · 키 · 토큰 같은 비밀 값은 기억하지 않습니다.")
    if _VALUE.search(t) and not re.search(r"단위|자리", t):
        raise MemoryRefused("value", "설계값과 측정값은 개인 기억에 두지 않습니다. 과제의 기준에 등록하면 팀이 같은 값을 씁니다.")
    if len(t) > MAX_TEXT:
        raise MemoryRefused("long", f"기억 한 건은 {MAX_TEXT}자까지입니다. 한 가지씩 짧게 나눠 적어 주세요.")
    return t


# ================================================================ 같은 자리인가
_TOPICS = (("길이", re.compile(r"간단|짧|간략|상세|자세|길게|한\s*줄|요약만")),
           ("순서", re.compile(r"결론(?:부터|을?\s*먼저)|배경부터|이유부터")),
           ("형식", re.compile(r"표(?:로|는|\s*말고|\s*대신)|글로|그래프로|목록으로|불릿|개조식|줄글")),
           ("언어", re.compile(r"영어로|한국어로|우리말로|영문으로|국문으로")),
           ("말투", re.compile(r"존댓말|반말|말투")),
           ("받는 사람", re.compile(r"수신자|받는\s*사람")), ("참조", re.compile(r"참조")))
_TARGET = re.compile(r"메일|보고서|회의록|답변|발표\s*자료|슬라이드|PPT|도면|회로|시험|CSV|엑셀|코드|일정|절차|제안서", re.I)
_STYLE = {"길이", "순서", "형식", "언어", "말투"}


def _topics(text: str) -> set[str]:
    return {name for name, rx in _TOPICS if rx.search(text)}


def _plain(text: str) -> str:
    return re.sub(r"(?:항상|언제나|늘|매번|앞으로)|[\s.,!~]", "", text.lower())


def _subject(text: str) -> str:
    """무엇에 대한 말인가(「보고서 수치는」 → 보고서수치). 답 전체를 가리키는 말이면 빈 값."""
    when = re.match(r"「(.+?)」라고 하면:\s*", text)
    m = re.match(r"(.{1,24}?)(?:은|는|을|를)\s", re.sub(r"(?:항상|언제나|늘|매번)\s+", "", text[when.end():] if when else text))
    s = _plain(m.group(1)) if m else ""
    if when:
        return f"{_plain(when.group(1))}|{s}"
    return "" if s in ("답", "답변", "설명", "정리", "말", "내용", "대답") else s


def same_place(old: str, new: str) -> bool:
    """새 지시가 앞의 지시를 바꾸는가. 말하는 대상이 같고 정하는 것이 같거나, 거의 같은 문장일 때."""
    sa, sb = _subject(old), _subject(new)
    if sa and sb and sa != sb:
        return False
    a, b = {m.lower() for m in _TARGET.findall(old)}, {m.lower() for m in _TARGET.findall(new)}
    if a != b:
        return False
    shared = _topics(old) & _topics(new)
    if shared & _STYLE and _topics(old) == _topics(new):
        return True
    return SequenceMatcher(None, _plain(old), _plain(new), autojunk=False).ratio() >= SAME_RATIO


def _mark(scope: str, text: str) -> str:
    return hashlib.sha256(f"{scope}|{_plain(text)}".encode()).hexdigest()[:24]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ================================================================ 저장소
class CopilotMemory:
    """계정 번호마다의 기억. 상태: active · off(본인이 꺼 둠) · proposed(물어본 것) · replaced(되돌릴 앞의 것) · declined(글 없이 지문만)."""

    def __init__(self, db_path: Path):
        self._lock = threading.RLock()
        self.watchers: list[Callable[[str, set[str]], None]] = []    # (계정, 지운 기억 번호). 쓰기를 마친 뒤 부른다
        self._conn = db_connect(Path(db_path))
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS copilot_memories (
                    id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    text TEXT NOT NULL,
                    scope_project TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    origin TEXT NOT NULL DEFAULT 'say',
                    said TEXT NOT NULL DEFAULT '',
                    where_route TEXT NOT NULL DEFAULT '',
                    where_project TEXT NOT NULL DEFAULT '',
                    mark TEXT NOT NULL DEFAULT '',
                    prev_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_copilot_memories ON copilot_memories(account_id, status, updated_at DESC);
            """)
            if self._conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='account_ids'").fetchone():
                # 퇴사 · 삭제로 번호가 은퇴하면 그 사람의 기억도 지운다 (같은 이메일이 다시 와도 잇지 않는다)
                self._conn.executescript("""
                    CREATE TRIGGER IF NOT EXISTS trg_copilot_memories_retire AFTER UPDATE OF retired_at ON account_ids
                    WHEN NEW.retired_at <> '' BEGIN DELETE FROM copilot_memories WHERE account_id = NEW.account_id; END;
                """)

    def close(self) -> None:
        self._conn.close()

    def _tell(self, acct: str, gone: Iterable[str] = ()) -> None:
        for fn in self.watchers:
            fn(acct, set(gone))

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    def _get(self, acct: str, mid: str, *status: str) -> dict[str, Any]:
        rows = self._rows("SELECT * FROM copilot_memories WHERE id=? AND account_id=?", (mid, acct)) if acct else []
        if not rows or (status and rows[0]["status"] not in status):
            raise KeyError(mid)
        return rows[0]

    def _drop(self, acct: str, mid: str) -> None:
        """한 건과 그 앞의 것들을 지운다 (잠금 안에서 부른다)."""
        while mid:
            row = self._conn.execute("SELECT prev_id FROM copilot_memories WHERE id=? AND account_id=?", (mid, acct)).fetchone()
            self._conn.execute("DELETE FROM copilot_memories WHERE id=? AND account_id=?", (mid, acct))
            mid = row["prev_id"] if row else ""

    # ------------------------------------------------------------ 읽기
    def active(self, acct: str) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM copilot_memories WHERE account_id=? AND status='active' ORDER BY updated_at DESC, rowid DESC", (acct,)) if acct else []

    def proposed(self, acct: str) -> list[dict[str, Any]]:
        since = (datetime.now(timezone.utc) - timedelta(days=PROPOSAL_DAYS)).isoformat()
        return self._rows("SELECT * FROM copilot_memories WHERE account_id=? AND status='proposed' AND created_at>=? "
                          "ORDER BY created_at DESC, rowid DESC", (acct, since)) if acct else []

    def shared(self, acct: str, *, off: bool = False) -> list[dict[str, Any]]:
        """과제를 정하지 않은 기억(오래된 것부터). 개인방은 이것만 읽는다. off=True 면 꺼 둔 것도 함께."""
        return self._rows("SELECT * FROM copilot_memories WHERE account_id=? AND scope_project='' AND status IN ('active', ?) "
                          "ORDER BY created_at, rowid", (acct, "off" if off else "active")) if acct else []

    def paused(self, acct: str) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM copilot_memories WHERE account_id=? AND status='off' ORDER BY updated_at DESC, rowid DESC", (acct,)) if acct else []

    # ------------------------------------------------------------ 쓰기
    @retry_locked
    def _save(self, acct: str, text: str, *, scope: str, status: str, origin: str, said: str, route: str, where: str,
              take: str = "") -> dict[str, Any]:
        """새 기억 한 건. take 는 받아들인 제안의 번호(그 줄은 없앤다). {"memory", "replaced", "same"}"""
        at = now_iso()
        if _SECRET_WORD.search(said) or _SECRET_VALUE.search(said):
            said = ""          # 기억할 글 옆에 적힌 비밀 값까지 남기지 않는다
        with self._lock, self._conn:
            if not self._conn.in_transaction:
                self._conn.execute("BEGIN IMMEDIATE")      # 같은 사람이 두 창에서 한꺼번에 가르쳐도 하나만 남는다
            rows = [dict(r) for r in self._conn.execute(
                "SELECT * FROM copilot_memories WHERE account_id=? AND status='active'", (acct,)).fetchall()]
            mark = _mark(scope, text)
            same = next((r for r in rows if r["mark"] == mark), None)
            if take:
                self._conn.execute("DELETE FROM copilot_memories WHERE id=? AND account_id=?", (take, acct))
            if same:
                return {"memory": same, "replaced": None, "same": True}
            old = None
            if status == "active":
                old = next((r for r in rows if r["scope_project"] == scope and same_place(r["text"], text)), None)
                if old is None and len(rows) >= MAX_ACTIVE:
                    raise MemoryRefused("full", f"기억은 {MAX_ACTIVE}건까지 둘 수 있습니다. 내 기억에서 쓰지 않는 것을 지운 뒤 다시 말해 주세요.")
                # 답하지 않은 같은 제안은 거둔다
                self._conn.execute("DELETE FROM copilot_memories WHERE account_id=? AND status IN ('proposed','declined') AND mark=?", (acct, mark))
            if old:
                self._drop(acct, old["prev_id"])
                self._conn.execute("UPDATE copilot_memories SET status='replaced', prev_id='' WHERE id=?", (old["id"],))
            mid = f"cm_{uuid.uuid4().hex[:16]}"
            self._conn.execute(
                "INSERT INTO copilot_memories(id, account_id, text, scope_project, status, origin, said, where_route, where_project, mark, prev_id, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (mid, acct, text, scope, status, origin if origin in ORIGINS else "say", said[:MAX_TEXT], route[:40], where, mark,
                 old["id"] if old else "", at, at))
        return {"memory": self._get(acct, mid), "replaced": old, "same": False}

    def teach(self, acct: str, text: str, *, scope: str = "", origin: str = "say", said: str = "", route: str = "",
              where: str = "", take: str = "") -> dict[str, Any]:
        """가르친 말을 바로 저장한다."""
        if not acct:
            raise MemoryRefused("empty", "사용자를 확인할 수 없어 저장하지 않았습니다.")
        out = self._save(acct, check_text(text), scope=scope, status="active", origin=origin, said=said, route=route, where=where, take=take)
        if not out["same"]:
            self._tell(acct)
        return out

    @retry_locked
    def adopt(self, acct: str, mid: str, text: str, *, created_at: str, on: bool = True, route: str = "") -> dict[str, Any]:
        """개인방에 있던 기억을 번호 그대로 들인다(지난 답이 이 번호로 가리킨다). 같은 글이 이미 있으면 그것을 돌려준다."""
        mark = _mark("", text)
        with self._lock, self._conn:
            same = self._conn.execute("SELECT id FROM copilot_memories WHERE account_id=? AND mark=? AND status='active'", (acct, mark)).fetchone()
            if same is None:
                self._conn.execute(
                    "INSERT OR IGNORE INTO copilot_memories(id, account_id, text, status, origin, said, where_route, mark, created_at, updated_at) "
                    "VALUES(?,?,?,?,'say',?,?,?,?,?)", (mid, acct, text, "active" if on else "off", text, route, mark, created_at, now_iso()))
        return self._get(acct, same["id"] if same else mid)

    @retry_locked
    def release(self, acct: str, mid: str) -> None:
        """개인방으로 옮겨 간 기억을 여기서 뺀다. 지운 것이 아니라 알리지 않는다."""
        self._get(acct, mid, "active", "off")
        with self._lock, self._conn:
            self._drop(acct, mid)

    @retry_locked
    def turn(self, acct: str, mid: str, on: bool) -> dict[str, Any]:
        """끄기 · 켜기. 꺼 둔 기억은 어느 답에도 쓰지 않는다."""
        row = self._get(acct, mid, "active", "off")
        if (row["status"] == "active") != on:
            with self._lock, self._conn:
                self._conn.execute("UPDATE copilot_memories SET status=?, updated_at=? WHERE id=? AND account_id=?",
                                   ("active" if on else "off", now_iso(), mid, acct))
            self._tell(acct)
        return self._get(acct, mid)

    def propose(self, acct: str, text: str, *, scope: str = "", said: str = "", route: str = "", where: str = "") -> Optional[dict[str, Any]]:
        """「다음에도 이렇게 할까요?」 한 건. 이미 기억하거나, 묻고 있거나, 거절한 말이면 묻지 않는다."""
        if not acct:
            return None
        text = check_text(text)
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM copilot_memories WHERE account_id=? AND status='proposed' AND created_at<?",
                               (acct, (datetime.now(timezone.utc) - timedelta(days=PROPOSAL_DAYS)).isoformat()))
            if self._conn.execute("SELECT 1 FROM copilot_memories WHERE account_id=? AND mark=? AND status IN ('active','proposed','declined')",
                                  (acct, _mark(scope, text))).fetchone():
                return None
        return self._save(acct, text, scope=scope, status="proposed", origin="fix", said=said, route=route, where=where)["memory"]

    def accept(self, acct: str, mid: str) -> dict[str, Any]:
        row = self._get(acct, mid, "proposed")
        return self.teach(acct, row["text"], scope=row["scope_project"], origin=row["origin"], said=row["said"],
                          route=row["where_route"], where=row["where_project"], take=mid)

    @retry_locked
    def decline(self, acct: str, mid: str) -> None:
        """거절한 말은 글을 지우고 지문만 남겨 같은 것을 다시 묻지 않는다."""
        self._get(acct, mid, "proposed")
        with self._lock, self._conn:
            self._conn.execute("UPDATE copilot_memories SET status='declined', text='', said='', updated_at=? WHERE id=? AND account_id=?",
                               (now_iso(), mid, acct))

    @retry_locked
    def undo(self, acct: str, mid: str) -> Optional[dict[str, Any]]:
        """방금 저장한 것을 없던 일로. 앞의 기억을 바꾼 것이면 앞의 것을 되살려 돌려준다."""
        row = self._get(acct, mid, "active")
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM copilot_memories WHERE id=? AND account_id=?", (mid, acct))
            if row["prev_id"]:
                self._conn.execute("UPDATE copilot_memories SET status='active' WHERE id=? AND account_id=?", (row["prev_id"], acct))
        self._tell(acct, {mid})
        return self._get(acct, row["prev_id"]) if row["prev_id"] else None

    @retry_locked
    def update(self, acct: str, mid: str, *, text: Optional[str] = None, scope: Optional[str] = None) -> dict[str, Any]:
        row = self._get(acct, mid, "active", "off", "proposed")
        t = check_text(text) if text is not None else row["text"]
        s = row["scope_project"] if scope is None else scope
        with self._lock, self._conn:
            self._conn.execute("UPDATE copilot_memories SET text=?, scope_project=?, mark=?, updated_at=? WHERE id=? AND account_id=?",
                               (t, s, _mark(s, t), now_iso(), mid, acct))
        self._tell(acct)
        return self._get(acct, mid)

    @retry_locked
    def delete(self, acct: str, mid: str) -> None:
        self._get(acct, mid, "active", "off", "proposed")
        with self._lock, self._conn:
            self._drop(acct, mid)
        self._tell(acct, {mid})

    @retry_locked
    def forget(self, acct: str) -> int:
        """이 계정의 기억 전부. 지운 기억 수(물어본 것 · 지문은 세지 않음)를 돌려준다."""
        if not acct:
            return 0
        gone = {r["id"] for r in self.active(acct) + self.paused(acct)}
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM copilot_memories WHERE account_id=?", (acct,))
        self._tell(acct, gone)
        return len(gone)

    # ------------------------------------------------------------ 답에 넣기
    def prompt(self, acct: str, *, projects: dict[str, str], current: str = "", message: str = "") -> tuple[str, int, int]:
        """지시문에 넣을 글, 넣은 건수, 한도 때문에 뺀 건수. 과제용 기억은 그 과제 화면이거나 말에 그 과제가 나올 때만 넣는다."""
        named = scope_of(message, projects, current)
        here = {"", current, named}
        rows = [r for r in self.active(acct) if r["scope_project"] in here and (not r["scope_project"] or r["scope_project"] in projects)]
        words = {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", message.lower())}
        rows.sort(key=lambda r: (not r["scope_project"], -sum(w in r["text"].lower() for w in words)))    # 과제용 → 말과 겹치는 것 → 최근
        lines, used, cut = [], 0, 0
        for r in rows:
            line = f"- [{projects[r['scope_project']] if r['scope_project'] else '모든 곳'}] {r['text']}"
            if used + len(line) > PROMPT_MAX_CHARS:
                cut += 1
                continue
            used += len(line)
            lines.append(line)
        if not lines:
            return "", 0, cut
        return ("<my_memory>\n이 사용자가 직접 가르친 작업 방식이다. 이번 요청이 다르게 시키지 않는 한 따른다. 형식 · 표현 · 상대 · 순서에만 쓴다. "
                "승인된 과제 기준, 팀 규칙, 권한, 승인 절차와 부딪히면 그쪽을 따르고 부딪힌 점을 한 문장으로 알려라.\n"
                + "\n".join(lines) + "\n</my_memory>"), len(lines), cut


def public(row: dict[str, Any], projects: dict[str, str]) -> dict[str, Any]:
    """화면에 줄 모양. 볼 수 없게 된 과제는 이름을 주지 않는다."""
    def name(pid: str) -> str:
        return projects.get(pid, "지금은 볼 수 없는 과제") if pid else ""
    return {"id": row["id"], "text": row["text"], "status": row["status"], "scope_project_id": row["scope_project"],
            "scope_name": name(row["scope_project"]), "origin": row["origin"], "origin_label": ORIGINS.get(row["origin"], ""),
            "said": row["said"], "where_route": row["where_route"], "where_project_id": row["where_project"],
            "where_name": name(row["where_project"]), "created_at": row["created_at"], "updated_at": row["updated_at"]}


_LEGACY = {"결론부터": "답은 결론부터 말해줘", "표로": "정리는 표로 해줘", "그래프로": "정리는 그래프로 해줘",
           "간단히": "답은 간단히 해줘", "상세히": "답은 상세히 해줘"}


def adopt_legacy(engine: Any, email: str) -> None:
    """3.6.0 부터 다섯 낱말로만 남기던 답변 형식 설정을 기억으로 옮긴다. 같은 것을 정한 기억이 이미 있으면 버린다."""
    profiles, store = getattr(engine, "work_profiles", None), getattr(engine, "copilot_memory", None)
    if profiles is None or store is None or not email:
        return
    for word in profiles.take_preferences(email):
        text = _LEGACY.get(word)
        acct = engine.ops.account_id(email) if text else ""
        if acct and not any(_topics(r["text"]) & _topics(text) for r in store.active(acct) if not r["scope_project"]):
            store.teach(acct, text, origin="legacy", said=word)
