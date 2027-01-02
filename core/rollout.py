"""Platform 4.93.0 · 운영 전환 스위치 (RD-AX 5.0 작업 단위 14, ADR 095).

통합설계안 v1.2 16.4(단계별 공개와 실패 시 복구) · 30.3(구현 순서와 중지 기준), 통합개발기준 2.13(즉시 보류 합집합) · 4장 단위 14 행.

- 기능마다 세 상태: on(모두) · pilot(시범 명단만) · off(쓰기 · 전송 · 새 실행만 멈춤). 읽기 · 원본 열기 · 내보내기 · 작업 중지는 어느 상태에서도 된다.
- 멈춘 쓰기 요청은 423 과 함께 보낸 내용(JSON 본문)을 그 사람에게 그대로 돌려준다(16.4 ② 「초안을 돌려준다」). 저장하지 않는다.
- 스위치는 화면을 숨기는 일과 별개로 서버에서 막는다. 켜져 있어도 기존 권한 · 충돌 검사는 그대로다(16.4 「서버의 검증은 계속 유지」).
- 중지 징후(2.13)를 알리면 그 징후에 해당하는 경로만 끈다. 다른 기능과 읽기는 그대로다. 다시 켜는 것은 사람이 한다.
- 이미 만든 5.0 자료는 스위치로 지우거나 고치지 않는다(16.4 ⑥). 구 화면 복귀는 표시 선택일 뿐 자료를 옮기지 않는다.
- 긴급할 때 관리 화면을 못 열면 환경 변수 RDAX_ROLLOUT_OFF=rooms,share 처럼 적고 다시 시작하면 그 기능이 꺼진다(화면에서 켤 수 없다).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from .db_utils import connect, retry_locked

STATES = ("on", "pilot", "off")
STATE_LABEL = {"on": "모두 사용", "pilot": "시범 명단만", "off": "쓰기 멈춤"}
ENV_OFF = "RDAX_ROLLOUT_OFF"
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
DRAFT_MAX_BYTES = 256 * 1024
REASON_MAX = 200
CACHE_S = 3.0
PILOT_MAX = 30


@dataclass(frozen=True)
class Switch:
    key: str
    label: str
    unit: str                       # 5.0 작업 단위 번호
    stops: str                      # 끄면 멈추는 것
    keeps: str                      # 끄더라도 되는 것
    writes: tuple[tuple[frozenset[str], str], ...] = ()   # (메서드, 경로 정규식). 비면 코드 안의 연결 지점만 쓴다
    exempt: tuple[tuple[frozenset[str], str], ...] = ()   # 쓰기 메서드여도 막지 않는 길(읽음 표시 · 중지)
    kind: str = "write"             # write · flow(코드 연결) · ui(화면 세대)
    default: str = "on"             # 기록이 없을 때의 상태. 24(개인 이력 학습)는 시범 명단만(pilot)에서 시작한다


_W = WRITE_METHODS
_P = frozenset({"POST"})

SWITCHES: dict[str, Switch] = {s.key: s for s in (
    Switch("new_ui", "5.0 화면", "10 · 11 · 12",
           "오른쪽 「내 작업」 갈래 · 화면별 AX 막대 · 팀장 데스크 메뉴 같은 5.0 화면 요소",
           "이전 화면(4.x 배치)으로 같은 과제 · 대화 · 작업 열기. 5.0 자료는 보존", kind="ui"),
    Switch("rooms", "개인방 쓰기", "05",
           "개인방 새 질문 · 답 다시 받기 · 고치기 · 갈래 · 지우기 · 방 기억 바꾸기 · 임시 대화 보관",
           "개인방 목록 · 열기 · 찾기 · 내보내기 · 답 생성 중지 · 읽음 표시",
           writes=((_W, r"^/api/me/rooms(?:/|$)"), (_W, r"^/api/me/room-memories(?:/|$)")),
           exempt=((_P, r"^/api/me/rooms/[^/]+/read$"), (_P, r"^/api/me/rooms/[^/]+/turns/[^/]+/stop$"),
                   (_P, r"^/api/me/rooms/preview$"))),  # 06 의 보내기 전 미리 보기는 저장하지 않는다
    Switch("assets", "개인 자료 입력", "06",
           "개인방 그림 · PDF · 표 올리기와 다시 읽기 · 지우기",
           "이미 올린 자료 열기 · 읽은 범위 보기", writes=((_W, r"^/api/me/assets(?:/|$)"),)),
    Switch("share", "공유 사본 · 아이디어방 전달", "07",
           "새 공유 사본 만들기 · 보내기 · 철회",
           "받은 사본 · 보낸 기록 열기", writes=((_W, r"^/api/me/handoffs(?:/|$)"),)),
    Switch("proposals", "과제 반영 제안", "08",
           "과제에 반영 제안 · 반영 위치 찾기 · 승인 · 반려 동작",
           "제안 목록 · 변경 후보 · 회신 열기 · 읽음 표시",
           writes=((_W, r"^/api/projects/[^/]+/proposals(?:/|$)"), (_W, r"^/api/me/proposals(?:/|$)")),
           exempt=((_P, r"^/api/me/proposals/[^/]+/read$"),)),
    Switch("planar", "평면 검토 기록", "13",
           "평면 검토 기록 · 재검사 · 결정 · 결정 다시 적용",
           "P17 비교 · 평면 보기 · 검토 기록 열기",
           writes=((_W, r"^/api/projects/[^/]+/planar/(?:reviews|decisions)(?:/|$)"),)),
    Switch("screen_ax", "화면별 AX 검토", "10",
           "선임 연구원(B) 읽기 전용 검토 요청", "일반 코파일럿 질문 · 기존 조회",
           writes=((_P, r"^/api/copilot/review$"),)),
    Switch("lead_desk", "팀장 데스크 쓰기", "12",
           "팀장 메모 · 지원 카드 · 정정 처리 · 본인 정정 요청",
           "팀장 브리핑 · 근거 · 지원 목록 열기",
           writes=((_W, r"^/api/lead/"), (_W, r"^/api/me/lead-(?:evidence|support)(?:/|$)"))),
    Switch("auto_intervention", "자동 개입(선제 제안)", "10 · 11",
           "화면별 선제 제안 카드와 말풍선 · 개인 PC 유휴 추론 등록",
           "직접 질문 · 요청 시 근거 보기 · 필수 충돌 경고(09)", kind="flow"),
    Switch("personalization", "개인화", "05",
           "답에 개인 기억 · 가르친 기억을 넣는 일",
           "등록 양식 · 공식 기록 · 팀 규칙 · 회사 절차로 답하기. 기억 목록 보기 · 지우기", kind="flow"),
    Switch("new_delegation", "새 AI 작업 맡기기", "04 · 11",
           "새 과제 지시 · 설계 실행 · 계획 재정리 같은 새 백그라운드 작업 시작",
           "이미 도는 작업의 진행 · 결과 · 중지. 완료 · 진행 · 미확인 작업 목록", kind="flow"),
    Switch("history_learning", "개인 이력 학습(시범)", "24",
           "새 동의 켜기 · 작업 이력 기록 · 선호 후보 묻기 · 이력 사례 남기기 · 추천 순서 비교",
           "동의 끄기(모은 것 삭제) · 사례 지우기 · 전부 지우기 · 이미 고른 기억과 비교 기록 보기",
           writes=((_P, r"^/api/me/history-learning/(?:events|cases|compare)$"),
                   (_P, r"^/api/me/history-learning/candidates/[^/]+$")),
           kind="flow", default="pilot"),
    Switch("slack_lookup", "Slack 현황 조회 분기", "03",
           "Slack 에서 과제 현황을 바로 답하는 일",
           "웹 현황 안내 한 줄(새 방은 만들지 않음) · 웹 현황 조회", kind="flow"),
)}

# 즉시 보류할 징후(통합개발기준 2.13 합집합) → 끌 경로. 원본 열기와 읽기 전용 제안은 쓰기 경로와 따로 판단한다.
@dataclass(frozen=True)
class Signal:
    key: str
    label: str
    switches: tuple[str, ...]
    first: str                      # 먼저 할 일(16.4 표)
    resume: str                     # 재개 기준


SIGNALS: dict[str, Signal] = {s.key: s for s in (
    Signal("cross_account", "다른 계정의 기억 · 자료 노출", ("share", "personalization", "lead_desk", "history_learning"),
           "해당 검색 · 응답 · 공유 중지, 권한 재평가와 캐시 회수",
           "같은 접근 경로를 일반 계정과 역할 회수 계정으로 재확인"),
    Signal("withdrawn_basis", "철회된 근거로 합격 · 시험 완료 선언", ("auto_intervention", "screen_ax"),
           "해당 경로 확대 중지, 자동 개입만 끄고 요청 시 근거 보기 유지",
           "같은 장면(S05 · S09)에서 철회 반영 확인"),
    Signal("wrong_target", "잘못된 대상 · 판본 · 과제에 쓰기", ("proposals", "planar"),
           "해당 경로 자동 반영 보류, 변경 이력 대조",
           "제안 1건이 올바른 위치 · 판으로만 반영되는 것을 확인"),
    Signal("over_permission", "권한을 넘는 실행", ("new_delegation",),
           "신규 위임 중지, 완료 · 진행 · 미확인 작업 분리",
           "범위 카드 밖 접근 없이 같은 작업이 끝나는 것을 확인"),
    Signal("duplicate_external", "중복 전송 · 유료 호출 · 기기 기록", ("new_delegation",),
           "자동 재시도 중단, 실제 외부 결과 대조",
           "같은 요청 번호와 처리 불명 상태에서 중복 실행 없음"),
    Signal("draft_loss", "초안 유실 · 무단 덮어쓰기", ("rooms", "proposals", "planar"),
           "대상 쓰기 중단, 변경 이력 · 개인 초안 보존(발견 1건으로 공개 중단)",
           "누락 복구 후 동일 시나리오에서 두 작업 모두 회수"),
    Signal("lookup_side_effect", "조회가 과제 생성 · 외부 행동을 유발", ("slack_lookup",),
           "해당 Slack 분기 중지, 웹 현황 안내로 복귀",
           "조회 요청이 업무 원본을 바꾸지 않음"),
    Signal("suggestion_overload", "제안 과다 · 지연", ("auto_intervention",),
           "자동 추천부터 끄고 읽기 · 직접 질문 유지",
           "비교 측정과 사용자 확인 후 단계적으로 복구"),
)}


class Paused(Exception):
    """기능이 꺼져 있어 새 쓰기 · 실행을 받지 않았다. 주소에서는 423 으로 돌려준다."""

    def __init__(self, key: str, draft: Any = None):
        sw = SWITCHES[key]
        super().__init__(f"「{sw.label}」을(를) 잠시 멈췄습니다. 보낸 내용은 저장하지 않았고 그대로 돌려드립니다.")
        self.key = key
        self.draft = draft

    def body(self) -> dict[str, Any]:
        sw = SWITCHES[self.key]
        d: dict[str, Any] = {"message": str(self), "code": "paused", "switch": self.key, "label": sw.label,
                             "keeps": sw.keeps, "saved": False}
        if self.draft is not None:
            d["draft"] = self.draft
        return {"detail": d}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_email(email: Any) -> str:
    return str(email or "").strip().lower()


def _clean_reason(text: Any) -> str:
    return re.sub(r"[\x00-\x1f]", " ", str(text or "")).strip()[:REASON_MAX]


def env_off(environ: Optional[dict[str, str]] = None) -> frozenset[str]:
    raw = (environ if environ is not None else os.environ).get(ENV_OFF, "")
    return frozenset(k.strip() for k in raw.split(",") if k.strip() in SWITCHES)


_DDL = (
    """CREATE TABLE IF NOT EXISTS rollout_switches(
        key TEXT PRIMARY KEY, state TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', changed_by TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'admin', changed_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rollout_pilot(email TEXT PRIMARY KEY, added_by TEXT NOT NULL DEFAULT '', added_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rollout_events(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, key TEXT NOT NULL, before TEXT NOT NULL, after TEXT NOT NULL,
        by TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'admin', signal TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS rollout_signals(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, signal TEXT NOT NULL, by TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '', switches TEXT NOT NULL DEFAULT '[]')""",
    # 사용자가 고른 화면 세대. 표시 선택일 뿐 자료 위치와 무관하다
    """CREATE TABLE IF NOT EXISTS rollout_ui(email TEXT PRIMARY KEY, classic INTEGER NOT NULL DEFAULT 0, changed_at TEXT NOT NULL)""",
    # 쓰기를 멈춘 횟수(기능 · 날짜별 건수만). 누가 무엇을 보냈는지는 남기지 않는다
    """CREATE TABLE IF NOT EXISTS rollout_blocked(day TEXT NOT NULL, key TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(day, key))""",
)


@dataclass
class _Snapshot:
    at: float = 0.0
    states: dict[str, dict[str, Any]] = field(default_factory=dict)
    pilot: frozenset[str] = frozenset()


class RolloutStore:
    def __init__(self, db_path: Path, *, clock: Callable[[], str] = _now, environ: Optional[dict[str, str]] = None):
        self.db_path = Path(db_path)
        self._now = clock
        self._environ = environ
        self._lock = threading.RLock()
        self._snap = _Snapshot()
        with closing(self._conn()) as conn, conn:
            for ddl in _DDL:
                conn.execute(ddl)
        self._compiled = {k: ([(m, re.compile(p)) for m, p in s.writes], [(m, re.compile(p)) for m, p in s.exempt])
                          for k, s in SWITCHES.items()}

    def _conn(self) -> Any:
        return connect(self.db_path)

    # ------------------------------------------------------------ 읽기
    def _load(self, force: bool = False) -> _Snapshot:
        with self._lock:
            if not force and time.monotonic() - self._snap.at < CACHE_S:
                return self._snap
            with closing(self._conn()) as conn:
                rows = {r["key"]: dict(r) for r in conn.execute("SELECT * FROM rollout_switches").fetchall()}
                pilot = frozenset(r["email"] for r in conn.execute("SELECT email FROM rollout_pilot").fetchall())
            self._snap = _Snapshot(at=time.monotonic(), states=rows, pilot=pilot)
            return self._snap

    def state(self, key: str) -> str:
        if key not in SWITCHES:
            raise KeyError(key)
        if key in env_off(self._environ):
            return "off"
        row = self._load().states.get(key)
        return row["state"] if row and row["state"] in STATES else SWITCHES[key].default

    def pilot(self) -> list[str]:
        return sorted(self._load().pilot)

    def in_pilot(self, email: str) -> bool:
        return _clean_email(email) in self._load().pilot

    def allowed(self, key: str, email: str = "") -> bool:
        """이 사람에게 이 기능의 새 쓰기 · 실행을 받을지. 계정이 없는 요청은 pilot 에서 막힌다."""
        st = self.state(key)
        if st == "on":
            return True
        if st == "pilot":
            return bool(email) and self.in_pilot(email)
        return False

    def gate(self, key: str, email: str = "", draft: Any = None) -> None:
        if not self.allowed(key, email):
            self.count_blocked(key)
            raise Paused(key, draft)

    def match(self, method: str, path: str) -> Optional[str]:
        """쓰기 요청이 속한 기능. 읽기 메서드 · 예외 경로 · 연결 없는 주소는 None."""
        m = method.upper()
        if m not in WRITE_METHODS:
            return None
        for key, (writes, exempt) in self._compiled.items():
            if any(m in ms and rx.search(path) for ms, rx in exempt):
                return None
            if any(m in ms and rx.search(path) for ms, rx in writes):
                return key
        return None

    def blocked(self, method: str, path: str, email: str = "") -> Optional[str]:
        key = self.match(method, path)
        if key is None or self.allowed(key, email):
            return None
        return key

    # ------------------------------------------------------------ 화면 세대
    def ui_choice(self, email: str) -> Optional[bool]:
        e = _clean_email(email)
        if not e:
            return None
        with closing(self._conn()) as conn:
            r = conn.execute("SELECT classic FROM rollout_ui WHERE email=?", (e,)).fetchone()
        return None if r is None else bool(r["classic"])

    @retry_locked
    def set_ui_choice(self, email: str, classic: bool) -> dict[str, Any]:
        e = _clean_email(email)
        if not e:
            raise ValueError("로그인한 팀원만 화면을 고를 수 있습니다.")
        with closing(self._conn()) as conn, conn:
            conn.execute("INSERT INTO rollout_ui(email, classic, changed_at) VALUES(?,?,?) "
                         "ON CONFLICT(email) DO UPDATE SET classic=excluded.classic, changed_at=excluded.changed_at",
                         (e, 1 if classic else 0, self._now()))
        return self.for_user(e)

    def classic_for(self, email: str) -> dict[str, Any]:
        """구 화면 여부. 5.0 화면이 꺼졌거나(off) 시범 명단 밖이면(pilot) 모두 이전 화면이고, 그 밖에는 본인 선택을 따른다."""
        st = self.state("new_ui")
        choice = self.ui_choice(email)
        if st == "off":
            return {"classic": True, "forced": True, "why": "운영자가 5.0 화면을 잠시 멈췄습니다.", "choice": choice}
        if st == "pilot" and not self.in_pilot(email):
            return {"classic": True, "forced": True, "why": "5.0 화면은 시범 명단에만 열려 있습니다.", "choice": choice}
        return {"classic": bool(choice), "forced": False, "why": "", "choice": choice}

    def for_user(self, email: str) -> dict[str, Any]:
        """GET /api/me/rollout: 이 사람에게 멈춘 기능과 화면 세대. 다른 사람의 명단 · 사유는 보내지 않는다."""
        paused = []
        for key, sw in SWITCHES.items():
            if key == "new_ui" or self.allowed(key, email):
                continue
            if sw.default == "pilot" and self.state(key) == "pilot" and key not in env_off(self._environ):
                continue  # 아직 시범으로만 연 기능(24)은 멈춘 것이 아니다. 시범 명단 밖 사람에게 「멈춤」 안내를 띄우지 않는다
            paused.append({"key": key, "label": sw.label, "stops": sw.stops, "keeps": sw.keeps,
                           "pilot_only": self.state(key) == "pilot"})
        return {**self.classic_for(email), "paused": paused, "in_pilot": self.in_pilot(email)}

    # ------------------------------------------------------------ 바꾸기
    @retry_locked
    def set_state(self, key: str, state: str, *, by: str, reason: str = "", source: str = "admin", signal: str = "") -> dict[str, Any]:
        if key not in SWITCHES:
            raise KeyError(key)
        if state not in STATES:
            raise ValueError(f"상태는 {', '.join(STATES)} 중 하나입니다.")
        reason = _clean_reason(reason)
        if state != "on" and not reason:
            raise ValueError("끄거나 시범으로 좁힐 때는 이유를 한 줄 적어 주세요.")
        before = self.state(key)
        now = self._now()
        with closing(self._conn()) as conn, conn:
            conn.execute("INSERT INTO rollout_switches(key, state, reason, changed_by, source, changed_at) VALUES(?,?,?,?,?,?) "
                         "ON CONFLICT(key) DO UPDATE SET state=excluded.state, reason=excluded.reason, changed_by=excluded.changed_by, "
                         "source=excluded.source, changed_at=excluded.changed_at",
                         (key, state, reason, _clean_email(by), source, now))
            if before != state:
                conn.execute("INSERT INTO rollout_events(at, key, before, after, by, source, signal, reason) VALUES(?,?,?,?,?,?,?,?)",
                             (now, key, before, state, _clean_email(by), source, signal, reason))
        self._load(force=True)
        return self.switch_view(key)

    @retry_locked
    def set_pilot(self, emails: Iterable[str], *, by: str) -> list[str]:
        clean = sorted({e for e in (_clean_email(x) for x in emails) if e and "@" in e})
        if len(clean) > PILOT_MAX:
            raise ValueError(f"시범 명단은 {PILOT_MAX}명까지입니다.")
        now = self._now()
        with closing(self._conn()) as conn, conn:
            conn.execute("DELETE FROM rollout_pilot")
            conn.executemany("INSERT INTO rollout_pilot(email, added_by, added_at) VALUES(?,?,?)",
                             [(e, _clean_email(by), now) for e in clean])
        self._load(force=True)
        return clean

    @retry_locked
    def report_signal(self, signal: str, *, by: str, note: str = "") -> dict[str, Any]:
        """중지 징후를 알린다. 그 징후의 경로만 끄고(이미 꺼졌으면 그대로), 나머지 기능과 읽기는 손대지 않는다."""
        if signal not in SIGNALS:
            raise KeyError(signal)
        sg = SIGNALS[signal]
        note = _clean_reason(note)
        turned = []
        for key in sg.switches:
            if self.state(key) != "off":
                self.set_state(key, "off", by=by, reason=f"중지 징후: {sg.label}", source="signal", signal=signal)
                turned.append(key)
        with closing(self._conn()) as conn, conn:
            conn.execute("INSERT INTO rollout_signals(at, signal, by, note, switches) VALUES(?,?,?,?,?)",
                         (self._now(), signal, _clean_email(by), note, json.dumps(list(sg.switches))))
        return {"signal": signal, "label": sg.label, "turned_off": turned, "already_off": [k for k in sg.switches if k not in turned],
                "first": sg.first, "resume": sg.resume}

    def count_blocked(self, key: str) -> None:
        try:
            with closing(self._conn()) as conn, conn:
                conn.execute("INSERT INTO rollout_blocked(day, key, n) VALUES(?,?,1) ON CONFLICT(day, key) DO UPDATE SET n=n+1",
                             (self._now()[:10], key))
        except Exception:  # noqa: BLE001 — 건수 기록 실패가 응답을 막지 않는다
            pass

    # ------------------------------------------------------------ 관리 화면
    def switch_view(self, key: str) -> dict[str, Any]:
        sw = SWITCHES[key]
        row = self._load().states.get(key) or {}
        forced = key in env_off(self._environ)
        return {"key": key, "label": sw.label, "unit": sw.unit, "kind": sw.kind, "stops": sw.stops, "keeps": sw.keeps,
                "state": self.state(key), "state_label": STATE_LABEL[self.state(key)], "forced_by_env": forced,
                "reason": row.get("reason", ""), "changed_by": row.get("changed_by", ""), "changed_at": row.get("changed_at", ""),
                "source": row.get("source", "")}

    def events(self, limit: int = 30) -> list[dict[str, Any]]:
        with closing(self._conn()) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM rollout_events ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()]

    def signals(self, since: str = "", limit: int = 100) -> list[dict[str, Any]]:
        with closing(self._conn()) as conn:
            rows = conn.execute("SELECT * FROM rollout_signals WHERE at>=? ORDER BY seq DESC LIMIT ?", (since, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["switches"] = json.loads(d["switches"] or "[]")
            d["label"] = SIGNALS[d["signal"]].label if d["signal"] in SIGNALS else d["signal"]
            out.append(d)
        return out

    def blocked_counts(self, since_day: str = "") -> dict[str, int]:
        with closing(self._conn()) as conn:
            rows = conn.execute("SELECT key, SUM(n) AS n FROM rollout_blocked WHERE day>=? GROUP BY key", (since_day,)).fetchall()
        return {r["key"]: int(r["n"]) for r in rows}

    def classic_counts(self) -> dict[str, int]:
        """구 화면을 고른 사람 수(명단 없이 건수만)."""
        with closing(self._conn()) as conn:
            r = conn.execute("SELECT SUM(classic) AS c, COUNT(*) AS n FROM rollout_ui").fetchone()
        return {"chose_classic": int(r["c"] or 0), "chose_any": int(r["n"] or 0)}

    def overview(self) -> dict[str, Any]:
        return {"switches": [self.switch_view(k) for k in SWITCHES], "states": list(STATES), "state_labels": STATE_LABEL,
                "pilot": self.pilot(), "pilot_max": PILOT_MAX, "env_off": sorted(env_off(self._environ)),
                "signals": [{"key": s.key, "label": s.label, "switches": list(s.switches), "first": s.first, "resume": s.resume}
                            for s in SIGNALS.values()],
                "events": self.events(), "recent_signals": self.signals(limit=20)}
