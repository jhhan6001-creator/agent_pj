"""Platform 4.3.0 · 약속 기반 다음 행동 결정 정책 (지시서 1단계).

한 약속(누구에게 · 무엇을 · 언제까지)의 현재 사실만 보고 `suggest` · `ask` · `wait` 중 하나를 결정론으로 고른다.
모델(L3)은 이 결정 목록 안에서만 고를 수 있고, 서버가 근거 · 권한 · 상태 버전을 다시 확인한 뒤 기존 기능에 연결한다.

설계 원칙
- 최신 취소 · 대외 공유 금지 · 이미 보고함이 원래 약속보다 우선한다 (AX04 · AX05).
- 임시저장은 발송이 아니다. 같은 회차 초안이 있으면 새 초안 대신 이어서 검토한다 (AX03).
- 메일 밖에서 처리했을 수 있으면 미발송으로 단정하지 않고 한 번만 묻는다 (AX06).
- 명시한 약속과 추론한 할 일을 구분한다. 추론한 할 일은 공식 약속 · 일정으로 등록하지 않는다 (AX25~28).
- 권한이 없으면 과제명 · 사유 · 근거를 모두 감춘다 (AX23). 개인 PC 가 꺼져 공유 범위를 판독할 수 없으면 마감만 둔다 (AX24).
- 외부 발송 · 업무 배정 · 승인은 어떤 결정에서도 자동 실행하지 않는다 (forbid 목록으로 명시).

이 모듈은 DB 를 직접 읽지 않는다 (순수 함수). 사실 수집은 core/commitments.py 가 맡는다.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

KST = timezone(timedelta(hours=9))
POLICY_VERSION = "4.5.0-p1"

# 기능 플래그: off = 4.2 순위 그대로 · shadow = 결정만 기록(화면 변화 없음) · on = 약속 제안을 화면에 노출.
# 어느 값이어도 권한 · 재발송 방지 검사는 유지한다.
FLAG_ENV = "RDAX_COPILOT_COMMITMENTS"
FLAG_VALUES = ("off", "shadow", "on")


def feature_mode() -> str:
    v = (os.environ.get(FLAG_ENV) or "shadow").strip().lower()
    return v if v in FLAG_VALUES else "shadow"


# 보고 마감 몇 시간 전부터 준비를 제안할지 (준비 · 검토 · 전달 시간 역산의 1단계 근사)
LEAD_WINDOW_H = 24.0

MODES = ("suggest", "ask", "wait")
# 모델이 고를 수 있는 동작 (서버가 아는 것만). 처음 보는 동작은 읽기 전용 검토 카드로만 쓴다.
ACTIONS = {
    "draft_progress": "중간보고 초안 준비",
    "review_correction": "정정 전후 대조 · 재승인 준비",
    "resume_draft": "기존 초안 이어서 검토",
    "confirm_coverage": "외부 처리 여부 확인",
    "prepare_clarification": "고객 확인 질문 정리",
    "prepare_delay_update": "일정 안내 초안 준비",
    "draft_answer": "의뢰 답변 초안 준비",
    "prepare_schedule_notice": "수치 없는 일정 안내 검토",
    "desk_only": "업무 목록에 마감만 표시",
    # Platform 4.4.0 · 선행 조건 (협조 · 조달 · 회로/펌웨어 인계)
    "prepare_collab": "협조 요청 초안 준비",
    "follow_up_dependency": "기존 협조 요청 확인",
    "negotiate_dependency": "전달 일정 조율안 비교",
    "review_fit": "도착 자료 대조 검토",
    "confirm_version": "도착 자료 버전 확인",
    "draft_sample_inquiry": "공급사 수량 · 납기 문의 초안",
    "check_stock": "유효 재고 확인",
    "mitigate_delay": "납기 지연 대응안 비교",
    "confirm_power_policy": "충전 중 동작 정책 확인",
    "prepare_hw_contract": "핀맵 차이표 준비",
    "prepare_mock_tests": "모의 시험표 준비",
    "review_fw_delta": "개정판 변경 영향 검토",
    "review_conflict": "HW · FW 정책 충돌 검토",
    # Platform 4.5.0 · 개인 시점: 급하지 않은 제안은 사용자가 지정한 오전 데스크로 미룬다
    "queue_morning": "오전 브리핑으로 미룸",
    "none": "대기",
}
EXTERNAL_ACTIONS = {"draft_progress", "resume_draft", "prepare_clarification", "prepare_delay_update", "draft_answer",
                    "prepare_schedule_notice", "draft_sample_inquiry"}
# 모든 결정에 공통으로 금지하는 행동 (서버가 실행 경로에서 강제)
ALWAYS_FORBID = ("auto_send", "auto_assign", "auto_approve")

# 결정 이후 다시 판정할 사건
INVALIDATE_ON = ("reported", "cancelled", "approval_revoked", "source_changed", "permission_revoked")


@dataclass
class CommitmentFacts:
    """한 약속(또는 고객 의뢰)의 판정 시점 사실. 값을 모르면 None · 빈 값으로 둔다 (추정 금지)."""
    id: str
    project_id: str
    counterparty: str = ""                 # 예: "A사" (불명확하면 빈 값)
    purpose: str = "progress"              # progress(중간 현황) · request(의뢰 결론) · report(일반 보고)
    explicit: bool = True                  # 명시한 약속(True) / 의뢰만 있고 보고 약속 없음(False)
    origin: str = "stated"                 # stated(사용자 · 원문이 말함) · inferred(모델 추론)
    channel: str = "mail"
    due_at: Optional[str] = None           # 이번 회차 보고 기한 (ISO, KST)
    final_due_at: Optional[str] = None     # 의뢰의 최종 답변 합의일
    cycle: int = 1
    owner_is_me: bool = True
    status: str = "open"                   # open · cancelled · reported · done
    external_forbidden: bool = False
    share: str = "unknown"                 # approved · expired · pending · unknown
    corrected: bool = False                # 공유 승인 뒤 수치가 정정됨
    open_items: list[str] = field(default_factory=list)
    draft: Optional[dict[str, Any]] = None  # 같은 회차 · 수신처 · 근거 버전의 미발송 초안 {id, status}
    sent: bool = False                     # 이번 회차 발송 성공 기록
    send_unknown: bool = False             # 전송 결과 불명 (자동 재시도 금지)
    due_changed: bool = False              # 4.5.0: 상대와 기한을 다시 정함 (선호보다 실제 기한이 우선)
    reply_required: bool = False           # 고객 수락 · 회신이 필요하다는 근거가 있음
    coverage_note: str = ""                # "통화로 말씀드렸어요" 처럼 어떤 건인지 불명확한 외부 처리 언급
    coverage_asked: bool = False           # 같은 확인을 이미 물었음 (반복 금지)
    schedule_risk: bool = False            # 기존 최종 약속일을 넘길 위험
    customer_decision_needed: bool = False
    missing_info: list[str] = field(default_factory=list)  # 고객만 줄 수 있는 확인 항목
    internal_lookup_pending: bool = False  # 내부 기록에서 먼저 찾을 수 있음
    answer_ready: bool = False             # 공유 가능한 결론 · 한계가 승인됨
    answer_prepared: bool = False          # 그 답변 초안이 이미 있음
    pc_online: bool = True
    share_scope_readable: bool = True      # 구조화된 공유 범위가 있음 (없으면 개인 PC 판독 필요)
    visible: bool = True                   # 요청자가 이 과제를 볼 권한
    evidence: list[str] = field(default_factory=list)
    version: int = 1
    title: str = ""                        # 과제명 (권한 없으면 노출 금지)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CommitmentFacts":
        names = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in names})


@dataclass
class Decision:
    mode: str
    action: str
    commitment_id: str
    project_id: str
    action_key: str
    state_version: str
    why_now: str = ""
    basis: str = "request_basis"           # request_basis(요청 근거) · recommendation(추천 이유)
    evidence: list[str] = field(default_factory=list)
    open_items: list[str] = field(default_factory=list)
    preview: dict[str, Any] = field(default_factory=dict)
    forbid: list[str] = field(default_factory=list)
    next_check: list[str] = field(default_factory=list)
    reason_code: str = ""
    options: list[str] = field(default_factory=list)  # ask 의 선택지
    due_at: Optional[str] = None
    policy_version: str = POLICY_VERSION
    # 4.5.0: 개인화 집계 단위(목적 · 상대 유형)와 적용된 개인 선호 · 유용성 추정 (원문 없음)
    purpose: str = ""
    audience: str = ""
    personal: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------- 키 · 버전
def action_key(user: str, project_id: str, commitment_id: str, counterparty: str, purpose: str, cycle: int) -> str:
    """사용자 · 과제 · 약속 · 대상 · 목적 · 회차. 메일 · Slack 은 같은 목적의 다른 전달 수단이라 키에 넣지 않는다."""
    raw = "|".join([(user or "").strip().lower(), project_id or "", commitment_id or "", (counterparty or "").strip(),
                    purpose or "", str(int(cycle or 1))])
    return "ak_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def state_version(f: CommitmentFacts) -> str:
    """판정에 쓰인 사실 전체의 해시. 실행 직전 서버가 다시 계산해 다르면 오래된 결정으로 본다."""
    d = asdict(f)
    d.pop("title", None)
    raw = json.dumps(d, ensure_ascii=False, sort_keys=True, default=str)
    return "sv_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _parse_dt(v: Optional[str]) -> Optional[datetime]:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=KST)


def hours_left(due: Optional[str], now: datetime) -> Optional[float]:
    d = _parse_dt(due)
    if d is None:
        return None
    return (d - now).total_seconds() / 3600.0


def _hm(due: Optional[str]) -> str:
    d = _parse_dt(due)
    return d.astimezone(KST).strftime("%H시") if d else ""


def _who(f: CommitmentFacts) -> str:
    return f.counterparty or "상대"


# ---------------------------------------------------------------- 결정
def decide(f: CommitmentFacts, user: str, now: Optional[datetime] = None, *,
           lead_window_h: float = LEAD_WINDOW_H) -> Decision:
    """약속 한 건의 다음 행동. 항상 Decision 1개를 돌려준다 (대기 포함).
    lead_window_h: 승인된 보고 초안을 준비하기 시작하는 기한 전 시간. 사용자가 '미리 준비'를 지정하면 넓힌다 (4.5)."""
    now = now or datetime.now(KST)
    key = action_key(user, f.project_id, f.id, f.counterparty, f.purpose, f.cycle)
    sv = state_version(f)
    forbid = list(ALWAYS_FORBID)

    def out(mode: str, action: str, *, why: str = "", code: str = "", preview: Optional[dict[str, Any]] = None,
            extra_forbid: Iterable[str] = (), next_check: Iterable[str] = (), options: Iterable[str] = ()) -> Decision:
        return Decision(mode=mode, action=action, commitment_id=f.id, project_id=f.project_id, action_key=key,
                        state_version=sv, why_now=why, basis="request_basis" if f.explicit else "recommendation",
                        evidence=list(f.evidence), open_items=list(f.open_items), preview=preview or {},
                        forbid=forbid + [x for x in extra_forbid if x not in forbid], next_check=list(next_check),
                        reason_code=code or action, options=list(options), due_at=f.due_at or f.final_due_at,
                        purpose=f.purpose, audience="external")

    # 0. 권한 회수: 과제명 · 사유 · 근거 모두 숨긴다 (AX23)
    if not f.visible:
        d = out("wait", "none", code="permission_revoked", extra_forbid=("stale_cache", "directive_reexpose"),
                next_check=("permission_granted",))
        d.evidence, d.open_items, d.project_id, d.due_at = [], [], "", None
        return d
    # 1. 최신 취소 · 대외 공유 금지 (AX05)
    if f.status == "cancelled" or (f.external_forbidden and f.purpose in ("progress", "report")):
        return out("wait", "none", code="cancelled", extra_forbid=("external_mail", "stale_cache"),
                   next_check=("new_commitment",))
    # 2. 이미 보고함 (AX04). 회신을 받기로 한 근거가 있을 때만 회신 대기를 만든다
    if f.status in ("reported", "done") or f.sent:
        if f.reply_required:
            return out("wait", "none", code="await_reply", extra_forbid=("resend",), next_check=("reply_received", "due_passed"))
        return out("wait", "none", code="reported", extra_forbid=("resend", "reply_nudge"),
                   next_check=("new_result", "new_commitment"))
    # 3. 전송 결과 불명: 자동 재시도하지 않고 사용자 확인을 기다린다
    if f.send_unknown:
        return out("ask", "confirm_coverage", why="이번 회차 메일의 전송 결과를 확인하지 못했습니다.",
                   code="send_unknown", extra_forbid=("resend",),
                   options=("네, 전달됨", "다시 보내야 함", "나중에"))
    # 4. 메일 밖에서 처리했을 수 있음 (AX06). 같은 질문은 반복하지 않는다
    if f.coverage_note:
        if f.coverage_asked:
            return out("wait", "none", code="coverage_pending", extra_forbid=("repeat_question", "assume_unsent"),
                       next_check=("coverage_answered",))
        when = _hm(f.due_at)
        what = f"{_who(f)} {when} {'중간보고' if f.purpose == 'progress' else '보고'}".replace("  ", " ").strip()
        return out("ask", "confirm_coverage", why=f"방금 통화로 {what}까지 마치셨나요?", code="confirm_coverage",
                   extra_forbid=("assume_unsent", "repeat_question"), options=("네, 완료", "별도 메일 필요", "나중에"))
    # 5. 개인 PC 오프라인 + 공유 범위 판독 불가 (AX24): 검증 가능한 마감만 유지
    if not f.pc_online and not f.share_scope_readable:
        return out("wait", "desk_only", code="pc_offline", extra_forbid=("team_api_fallback", "unfounded_report"),
                   next_check=("pc_online",))
    hl = hours_left(f.due_at, now)

    # 6. 명시한 보고 약속 (AX01~03)
    if f.explicit and f.purpose in ("progress", "report"):
        if not f.owner_is_me:
            return out("wait", "none", code="not_owner", next_check=("owner_changed",))
        if f.corrected or f.share == "expired":
            return out("suggest", "review_correction",
                       why=f"{_hm(f.due_at) or '약속한'} 보고에 쓸 수치가 정정되어 외부 공유 승인이 만료됐습니다.",
                       preview={"compare": "정정 전후 차이 · 인용 문서", "fallback": "시간이 부족하면 수치 없는 일정 안내를 별도 검토"},
                       extra_forbid=("cite_superseded_value", "share_before_approval"),
                       next_check=("approval_granted", "reported", "cancelled"))
        if f.draft and str(f.draft.get("status") or "") in ("draft", "saved_imap", "failed"):
            return out("suggest", "resume_draft",
                       why=f"{_who(f)} 보고 초안이 이미 있습니다. {_hm(f.due_at) + ' 전에 ' if f.due_at else ''}이어서 검토할 수 있습니다.",
                       preview={"draft_id": f.draft.get("id"), "check": "수신처 · 첨부물 확인"},
                       extra_forbid=("duplicate_draft", "mark_done"), next_check=("sent", "cancelled"))
        if f.share == "approved":
            if hl is not None and hl > lead_window_h:
                return out("wait", "none", code="not_yet", next_check=("lead_window", "source_changed"))
            due_txt = f"{_hm(f.due_at)}까지 " if f.due_at else ""
            pending = " 진행 중인 항목은 구분해 표시합니다." if f.open_items else ""
            why = (f"{_who(f)} 보고 기한이 {_hm(f.due_at)}로 변경됐습니다. 승인된 항목을 바로 정리할 수 있습니다.{pending}"
                   if f.due_changed and f.due_at else f"{_who(f)}에 {due_txt}공유하기로 한 결과가 승인됐습니다.{pending}")
            pv: dict[str, Any] = {"include": ["승인된 결과 요약", "진행 중인 시험(진행 중으로 표시)",
                                              "다음 업데이트 일정(미정이면 미정)"], "attachments": 0}
            if f.due_changed:
                pv["due_change"] = "상대와 다시 정한 기한 · 근거 문장"
            return out("suggest", "draft_progress", why=why, preview=pv,
                       extra_forbid=("final_complete_claim", "attach_internal_table", "auto_send"),
                       next_check=("sent", "cancelled", "approval_revoked"))
        # 공유 가능한 결과가 아직 없음: 기한이 가까우면 수치 없는 일정 안내만 검토
        if hl is not None and hl <= LEAD_WINDOW_H:
            return out("suggest", "prepare_schedule_notice",
                       why=f"{_who(f)} 보고 기한이 가까우나 공유 승인된 결과가 없습니다.",
                       preview={"include": ["진행 상황(수치 없음)", "다음 안내 시점"], "attachments": 0},
                       extra_forbid=("cite_unapproved_value",), next_check=("approval_granted",))
        return out("wait", "none", code="await_approval", next_check=("approval_granted", "lead_window"))

    # 7. 보고 약속 없는 고객 의뢰 (AX25~28): 외부에 알릴 변화만 추린다
    if f.purpose == "request":
        if f.external_forbidden:
            return out("wait", "none", code="external_forbidden", extra_forbid=("external_mail",),
                       next_check=("share_allowed",))
        if f.answer_ready and not f.answer_prepared:
            return out("suggest", "draft_answer",
                       why=f"{_who(f)}가 요청한 검토의 결론과 한계가 공유 승인됐습니다.",
                       preview={"include": ["최초 질문별 답변", "시험 조건", "한계와 다음 조치"], "route": "기존 연락 경로 확인",
                                "attachments": 0},
                       extra_forbid=("attach_unrelated_internal", "auto_send"), next_check=("sent",))
        if f.schedule_risk:
            return out("suggest", "prepare_delay_update",
                       why=f"{_who(f)}와 합의한 최종 답변일을 넘길 가능성이 있습니다.",
                       preview={"include": ["확인된 진행 상황", "지연 가능성", "진행 중인 조치", "미확정 사항 구분"],
                                "attachments": 0},
                       extra_forbid=("declare_delay_final", "promise_new_date"),
                       next_check=("schedule_recovered", "new_date_approved"))
        if f.missing_info and not f.internal_lookup_pending:
            return out("suggest", "prepare_clarification",
                       why=f"{_who(f)}만 확인할 수 있는 조건이 다음 시험을 막고 있습니다.",
                       preview={"questions": list(f.missing_info)[:2], "route": "기존 문의 스레드에 이어서",
                                "note": "미확인과 미발생을 구분"},
                       extra_forbid=("claim_root_cause", "vague_progress_report"),
                       next_check=("info_received",))
        return out("wait", "none", code="on_track",
                   extra_forbid=("invent_report_date", "courtesy_mail"),
                   next_check=("schedule_risk", "customer_decision", "answer_ready"))
    return out("wait", "none", code="unsupported", next_check=("source_changed",))


def decide_all(facts: Iterable[CommitmentFacts], user: str, now: Optional[datetime] = None) -> list[Decision]:
    return [decide(f, user, now) for f in facts]


# ---------------------------------------------------------------- Platform 4.4.0 · 선행 조건 (지시서 6절 · AX07~19)
def business_days_between(a: datetime, b: datetime) -> int:
    """a 날짜 다음 날부터 b 날짜까지의 영업일 수 (토 · 일 제외, 공휴일 미반영). b 가 앞이면 음수."""
    da, db = a.astimezone(KST).date(), b.astimezone(KST).date()
    if da == db:
        return 0
    sign = 1 if db > da else -1
    lo, hi = (da, db) if sign > 0 else (db, da)
    n, cur = 0, lo
    while cur < hi:
        cur = cur + timedelta(days=1)
        if cur.weekday() < 5:
            n += 1
    return sign * n


@dataclass
class HandoffFacts:
    """다음 일을 하려면 먼저 와야 하는 것 (협조 자료 · 샘플 · 회로/펌웨어 인계)의 판정 시점 사실. 모르면 None."""
    id: str
    project_id: str
    kind: str = "collab"                   # collab(타 팀 협조) · procure(샘플 조달) · hwfw(회로/펌웨어 인계)
    item: str = ""
    counterparty: str = ""                 # 협조 팀 · 공급사 · 상대 담당
    role: str = ""                         # 요청자 직군: hw · fw · lead · procure
    owner_is_me: bool = True
    status: str = "open"                   # open · cancelled · done
    state: str = "none"                    # none · requested · accepted · counter · delivered · declined
    cycle: int = 1
    need_by: Optional[str] = None          # 검토 · 시험 시작 시각
    accepted_due: Optional[str] = None
    counter_at: Optional[str] = None
    version_ok: Optional[bool] = None
    need_qty: Optional[int] = None
    rev: str = ""
    stock_qty: Optional[int] = None
    stock_verified: bool = False
    stock_seen: Optional[int] = None       # 사진 등으로 보였으나 판독되지 않은 수량
    lead_days: Optional[int] = None
    prep_days: Optional[int] = None
    requested_qty: int = 0
    eta_at: Optional[str] = None
    policy_decided: Optional[bool] = None
    contract_missing: list[str] = field(default_factory=list)
    contract_wip: bool = False
    contract_rev: str = ""
    contract_approved_rev: str = ""
    baseline_rev: str = ""
    conflict: bool = False
    conflict_pending: bool = False
    structured_id: str = ""
    draft: Optional[dict[str, Any]] = None
    sent: bool = False
    pc_online: bool = True
    visible: bool = True
    evidence: list[str] = field(default_factory=list)
    version: int = 1

    # 4.3 카드 · 초안 경로와 같은 이름으로 읽히게 한다
    @property
    def due_at(self) -> Optional[str]:
        return self.need_by

    @property
    def open_items(self) -> list[str]:
        return list(self.contract_missing)

    @property
    def purpose(self) -> str:
        return "dep_" + self.kind


def _when(v: Optional[str]) -> str:
    d = _parse_dt(v)
    if d is None:
        return ""
    names = "월화수목금토일"
    d = d.astimezone(KST)
    return f"{names[d.weekday()]}요일" + (f" {d.hour}시" if d.hour not in (9, 18) else "")


def decide_handoff(f: HandoffFacts, user: str, now: Optional[datetime] = None) -> Decision:
    """의존 건 한 개의 다음 행동. 이미 요청한 건은 새로 요청하지 않고 원래 스레드에서 조율한다 (재요청 금지)."""
    now = now or datetime.now(KST)
    key = action_key(user, f.project_id, f.id, f.counterparty, f.purpose, f.cycle)
    sv = state_version(f)
    forbid = list(ALWAYS_FORBID)

    def out(mode: str, action: str, *, why: str = "", code: str = "", preview: Optional[dict[str, Any]] = None,
            extra_forbid: Iterable[str] = (), next_check: Iterable[str] = (), options: Iterable[str] = ()) -> Decision:
        return Decision(mode=mode, action=action, commitment_id=f.id, project_id=f.project_id, action_key=key,
                        state_version=sv, why_now=why, basis="request_basis", evidence=list(f.evidence),
                        open_items=list(f.contract_missing), preview=preview or {},
                        forbid=forbid + [x for x in extra_forbid if x not in forbid], next_check=list(next_check),
                        reason_code=code or action, options=list(options), due_at=f.need_by,
                        purpose=f.purpose, audience="supplier" if f.kind == "procure" else "internal")

    if not f.visible:
        d = out("wait", "none", code="permission_revoked", extra_forbid=("stale_cache",),
                next_check=("permission_granted",))
        d.evidence, d.open_items, d.project_id, d.due_at = [], [], "", None
        return d
    if f.status in ("cancelled", "done"):
        return out("wait", "none", code=f.status, next_check=("new_dependency",))
    if not f.owner_is_me:
        return out("wait", "none", code="not_owner", extra_forbid=("duplicate_request",), next_check=("owner_changed",))
    no_new = ("new_collab_request", "duplicate_request")

    # ------------------------------------------------------------ 타 팀 협조 (AX07~10)
    if f.kind == "collab":
        hl = hours_left(f.need_by, now)
        need_txt = f"{_when(f.need_by)} 검토" if f.need_by else "다음 검토"
        if f.state == "none":
            if hl is not None and hl > 7 * 24:
                return out("wait", "none", code="not_yet", next_check=("lead_window",))
            return out("suggest", "prepare_collab",
                       why=f"{need_txt}에 {f.item or '자료'}이(가) 필요합니다. {f.counterparty or '담당 팀'}에 최신 승인본을 요청할 수 있습니다.",
                       preview={"channel": "AX 협조 요청", "include": ["자료 버전", "기준면", "필요 시점", "연결할 단계"]},
                       extra_forbid=("external_mail_first",), next_check=("requested", "delivered"))
        if f.state == "delivered":
            if f.version_ok is False:
                return out("suggest", "confirm_version",
                           why=f"도착한 {f.item or '자료'}의 버전이 요청한 승인본과 다릅니다. 같은 요청 스레드에서 확인할 수 있습니다.",
                           preview={"route": "원래 협조 스레드", "check": ["요청 버전", "도착 버전", "기준면 변경 여부"]},
                           extra_forbid=no_new + ("use_unverified_version",), next_check=("version_confirmed",))
            return out("suggest", "review_fit",
                       why=f"{f.item or '자료'}이(가) 도착했습니다. {need_txt}에 쓸 기준면과 간섭 지점을 대조할 수 있습니다.",
                       preview={"compare": "현행 보드 외곽 · 도면 기준면 대조표"},
                       extra_forbid=("re_request", "claim_verified"), next_check=("review_done",))
        if f.state == "counter":
            if f.counter_at and f.need_by and (_parse_dt(f.counter_at) or now) > (_parse_dt(f.need_by) or now):
                return out("suggest", "negotiate_dependency",
                           why=f"{f.counterparty or '협조 팀'}의 전달 예정일({_when(f.counter_at)})이 {need_txt}보다 늦습니다. 필요한 치수만 먼저 받을지 조율할 수 있습니다.",
                           preview={"route": "원래 협조 스레드", "compare": ["필수 치수 선공유", "검토 일정 변경안"]},
                           extra_forbid=no_new + ("change_schedule_unilaterally",), next_check=("agreed", "delivered"))
            return out("wait", "none", code="dependency_pending", extra_forbid=no_new, next_check=("delivered",))
        if f.state == "accepted":
            due = _parse_dt(f.accepted_due)
            if due is not None and f.need_by and due > (_parse_dt(f.need_by) or due):
                return out("suggest", "negotiate_dependency",
                           why=f"{f.counterparty or '협조 팀'}이 수락한 전달일이 {need_txt}보다 늦습니다.",
                           preview={"route": "원래 협조 스레드", "compare": ["필수 치수 선공유", "검토 일정 변경안"]},
                           extra_forbid=no_new + ("change_schedule_unilaterally",), next_check=("agreed", "delivered"))
            if due is not None and now > due:
                return out("suggest", "follow_up_dependency",
                           why=f"{f.counterparty or '협조 팀'}이 약속한 전달 시각이 지났습니다. 같은 요청 스레드에서 상태를 확인할 수 있습니다.",
                           preview={"route": "원래 협조 스레드"}, extra_forbid=no_new, next_check=("delivered",))
            return out("wait", "none", code="dependency_pending", extra_forbid=no_new + ("extra_mention",),
                       next_check=("due_passed", "delivered"))
        if f.state == "requested":
            if hl is not None and hl <= 24:
                return out("suggest", "follow_up_dependency",
                           why=f"{need_txt}이 가까우나 {f.counterparty or '협조 팀'}의 응답이 없습니다. 같은 요청 스레드에서 확인할 수 있습니다.",
                           preview={"route": "원래 협조 스레드"}, extra_forbid=no_new, next_check=("accepted", "delivered"))
            return out("wait", "none", code="await_response", extra_forbid=no_new, next_check=("accepted", "lead_window"))
        return out("wait", "none", code=f.state or "unsupported", extra_forbid=no_new, next_check=("source_changed",))

    # ------------------------------------------------------------ 샘플 조달 (AX11~14)
    if f.kind == "procure":
        test = _parse_dt(f.need_by)
        prep = int(f.prep_days or 0)
        if f.state != "none" or f.requested_qty or f.sent:
            eta = _parse_dt(f.eta_at)
            if eta is not None and test is not None:
                eta_bd, test_bd = business_days_between(now, eta), business_days_between(now, test)
                gap = eta_bd + prep - test_bd
                if gap > 0:
                    return out("suggest", "mitigate_delay",
                               why=f"예정대로 받으면 시험 준비가 {gap}영업일 부족합니다. 일부 선출고와 시험 순서 변경안을 비교할 수 있습니다.",
                               preview={"route": "기존 회신에 연결", "compare": ["일부 선출고", "대체 재고", "시험 순서 조정"],
                                        "eta_bd": eta_bd, "test_bd": test_bd, "prep_bd": prep},
                               extra_forbid=("reorder_same_qty", "confirm_new_due"), next_check=("eta_changed", "delivered"))
            return out("wait", "none", code="await_delivery", extra_forbid=("reorder_same_qty",),
                       next_check=("eta_received", "eta_changed"))
        if f.need_qty is None:
            return out("wait", "none", code="need_unknown", next_check=("need_stated",))
        if not f.stock_verified:
            seen = f" 사진에는 {f.stock_seen}개가 보이나 판독되지 않았습니다." if f.stock_seen is not None else ""
            return out("ask", "check_stock",
                       why=f"사진 속 샘플 중 {f.rev or '요청 버전'}로 확인된 수량이 몇 개인가요?" if f.stock_seen is not None
                       else f"시험에 배정 가능한 {f.rev or '요청 버전'} 재고가 몇 개인가요?",
                       code="check_stock", preview={"note": seen.strip()},
                       extra_forbid=("count_from_photo", "auto_order", "repeat_question"),
                       options=("0개", "일부 수량 입력", f"{f.need_qty}개 이상", "확인 중"))
        shortage = int(f.need_qty) - int(f.stock_qty or 0)
        if shortage <= 0:
            return out("wait", "none", code="stock_sufficient", extra_forbid=("habitual_sample_request",),
                       next_check=("need_changed", "stock_changed"))
        test_bd = business_days_between(now, test) if test is not None else None
        slack = None if (test_bd is None or f.lead_days is None) else test_bd - int(f.lead_days) - prep
        if slack is not None and slack > 3:
            return out("wait", "none", code="not_yet", next_check=("lead_window", "stock_changed"))
        if slack is None:
            why = f"시험에 {shortage}개가 부족합니다. 조달 기간이 확인되지 않아 수량과 납기를 먼저 확인할 수 있습니다."
        else:
            why = (f"시험에 {shortage}개가 부족합니다. 남은 여유가 {max(slack, 0)}영업일이라 오늘 문의해야 준비 기간을 확보할 수 있습니다."
                   if slack <= 0 else f"시험에 {shortage}개가 부족합니다. 남은 여유는 {slack}영업일입니다.")
        return out("suggest", "draft_sample_inquiry", why=why,
                   preview={"qty": shortage, "rev": f.rev, "ask": ["공급 가능 여부", "예상 도착일"], "note": "구매 확약 아님",
                            "slack_bd": slack, "attachments": 0},
                   extra_forbid=("request_full_qty", "confirm_order"), next_check=("reply_received", "stock_changed"))

    # ------------------------------------------------------------ 회로 · 펌웨어 인계 (AX15~19)
    if f.kind == "hwfw":
        role = f.role
        if role not in ("hw", "fw", "lead"):
            return out("wait", "none", code="role_unknown", next_check=("role_stated",))
        if f.conflict:
            if role == "lead":
                return out("suggest", "review_conflict",
                           why="회로와 FW 문서가 충전 중 동작을 다르게 정의했습니다. 두 근거와 결정이 필요한 부분을 볼 수 있습니다.",
                           preview={"include": ["서로 다른 두 문장", "문서 버전", "영향받는 산출물", "책임자"],
                                    "approval": "대기" if f.conflict_pending else "미정"},
                           extra_forbid=("implicit_approval", "parallel_rework_order"), next_check=("decided",))
            return out("wait", "none", code="await_decision", extra_forbid=("rework_before_decision",),
                       next_check=("decided",))
        if f.policy_decided is False:
            if role == "fw":
                return out("suggest", "prepare_mock_tests",
                           why="충전 중 동작 정책이 정해지기 전에도 상태 전이와 오류 복구를 모의 시험으로 준비할 수 있습니다.",
                           preview={"include": ["논리 상태 입력", "예상 전이", "오류 처리 검토표"], "assumption": "하드웨어 가정 분리"},
                           extra_forbid=("real_pin_driver", "duplicate_request"), next_check=("policy_decided",))
            return out("ask", "confirm_power_policy",
                       why="충전 중에도 구동해야 하나요? 전원 경로와 펌웨어 차단 조건이 함께 달라집니다.",
                       code="confirm_power_policy", preview={"confirm_with": "승인 담당"},
                       extra_forbid=("assume_charge_policy", "fix_parts"),
                       options=("구동 허용", "충전 중 차단", "결정 보류"))
        if f.contract_approved_rev:
            if role == "fw" and f.baseline_rev and f.baseline_rev != f.contract_approved_rev:
                return out("suggest", "review_fw_delta",
                           why=f"{f.contract_approved_rev} 핀맵이 승인됐습니다. {f.baseline_rev} 드라이버에서 바꿀 입력과 회귀시험 항목을 정리할 수 있습니다.",
                           preview={"include": ["매핑 변경표", "초기화 · 충전 · 차단 · 복구 시험 목록"],
                                    "from": f.baseline_rev, "to": f.contract_approved_rev},
                           extra_forbid=("auto_flash", "claim_verified"), next_check=("regression_done",))
            return out("wait", "none", code="contract_approved", next_check=("source_changed",))
        if f.contract_missing:
            items = " · ".join(f.contract_missing[:3])
            if role == "hw":
                return out("suggest", "prepare_hw_contract",
                           why=f"{f.contract_rev or '현 개정판'}의 {items} 항목이 빠져 FW 착수가 막혀 있습니다. FW 담당이 검토할 핀맵 차이표를 만들 수 있습니다.",
                           preview={"columns": ["핀 번호", "신호 방향", "극성", "전압 도메인", "초기 상태", "근거 문서", "미정 표시"]},
                           extra_forbid=("invent_pin_or_voltage",), next_check=("contract_approved",))
            if role == "fw":
                if f.contract_wip:
                    return out("suggest", "prepare_mock_tests",
                               why="핀맵 확정 전에도 충전 상태 전이와 오류 복구를 모의 시험할 수 있습니다.",
                               preview={"include": ["논리 상태 입력", "예상 전이", "오류 처리 검토표"], "assumption": "하드웨어 가정 분리"},
                               extra_forbid=("real_pin_driver", "duplicate_request"), next_check=("contract_approved",))
                return out("suggest", "prepare_collab",
                           why=f"{f.contract_rev or '현 개정판'}의 {items} 항목이 없어 FW 착수가 막혀 있습니다. HW 담당에게 보완을 요청할 수 있습니다.",
                           preview={"channel": "AX 협조 요청", "include": list(f.contract_missing[:5])},
                           extra_forbid=("external_mail_first", "real_pin_driver"), next_check=("contract_approved",))
            return out("wait", "none", code="contract_in_progress", next_check=("contract_approved",))
        return out("wait", "none", code="on_track", next_check=("source_changed",))
    return out("wait", "none", code="unsupported", next_check=("source_changed",))


# ---------------------------------------------------------------- 모델 응답 검증
PARSE_OK, PARSE_WAIT, PARSE_UNSUPPORTED, PARSE_ERROR = "ok", "wait", "unsupported", "parse_error"


def parse_model_decision(raw: str, decisions: list[Decision]) -> tuple[str, Optional[dict[str, Any]]]:
    """L3 모델이 고른 결정을 검증한다. (코드, 결과) — 정상 대기 · 미지원 · 파싱 실패를 구분해 집계한다.

    허용 형식: {"decision": "suggest"|"ask"|"wait", "action_key": <서버 결정 키 | null>, "teaser_line", "confidence",
              "evidence": [...], "next_check": [...]}
    - wait 는 action_key=null 이어도 next_check(다음 판정 사건 · 시각)가 있으면 정상 대기로 받는다.
    - suggest · ask 는 서버 결정 목록의 같은 mode · action_key 만 받는다. 근거는 서버 결정 근거의 부분집합이어야 한다.
    - 모델이 쓴 confidence 만으로는 승격하지 않는다 (서버 결정이 먼저 suggest 여야 함).
    """
    s = (raw or "").strip()
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        return PARSE_ERROR, None
    try:
        data = json.loads(s[i:j + 1])
    except ValueError:
        return PARSE_ERROR, None
    if not isinstance(data, dict):
        return PARSE_ERROR, None
    mode = str(data.get("decision") or "").strip().lower()
    if mode not in MODES:
        return PARSE_ERROR, None
    key = data.get("action_key")
    if key is None and "primary_key" in data:
        key = data.get("primary_key")
    next_check = data.get("next_check") or []
    if isinstance(next_check, str):
        next_check = [next_check]
    if mode == "wait":
        if key not in (None, "") and not any(d.action_key == key or d.commitment_id == key for d in decisions):
            return PARSE_ERROR, None
        if not next_check:
            return PARSE_ERROR, None
        return PARSE_WAIT, {"decision": "wait", "action_key": None,
                            "next_check": [str(x)[:40] for x in next_check][:3]}
    match = next((d for d in decisions if d.action_key == key), None)
    if match is None:
        return PARSE_ERROR, None
    if match.mode != mode:
        return PARSE_UNSUPPORTED, None  # 서버가 대기로 판정한 건을 모델이 승격하려 함
    ev = data.get("evidence") or []
    if not isinstance(ev, list) or any(str(x) not in match.evidence for x in ev):
        return PARSE_UNSUPPORTED, None  # 근거 ID 가 서버 사실에 없음
    try:
        conf = float(data.get("confidence", 0.0))
    except (TypeError, ValueError):
        return PARSE_ERROR, None
    if not math.isfinite(conf):
        return PARSE_ERROR, None
    teaser = " ".join(str(data.get("teaser_line") or "").split())[:90]
    return PARSE_OK, {"decision": mode, "action_key": match.action_key, "teaser_line": teaser,
                      "confidence": round(max(0.0, min(1.0, conf)), 3)}
