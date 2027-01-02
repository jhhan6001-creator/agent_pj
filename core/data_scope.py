"""Platform 4.77.0 · 계정 · 역할 · 개인 / 팀 / 팀장 자료 경계 (5.0 설계안 작업 단위 01, ADR 078).

접근은 한 곳에서 판정한다. 화면 단추를 숨기는 것으로 끝내지 않고 목록 · 제목 · 건수 · 미리보기 · 내려받기에 같은 판정을 쓴다.
판정은 「계정 활성 · 역할 · 현재 대상 권한 · 자료 등급 · 행동」의 교집합이다(설계안 12장 1절).

자료 등급
- personal       : 개인 대화 · 기억 · 원본 첨부 · 공유 전 제안 · 주간보고 개인 초안 · 개인 작업. 본인만.
- lead_private   : 팀장 상담 · 1:1 준비 초안. 작성한 팀장만.
- project        : 과제 자료. 원래 과제 권한 범위(화면에서 받은 can_view_project 판정을 그대로 쓴다).
- team_submitted : 팀에 제출한 사본. 목적지(과제) 권한이 있는 동안.
- ops            : 운영 진단. 본문 없이 상태 · 수량만. 운영 권한자.

기본값(설계안 18.1 추천 초기값, Ziaco 확정 전): 개인 자료는 본인만, 과제 자동 참조 꺼짐, 팀장과 운영자는 개인 자료 본문 불가.
거절 이유는 자료가 있는지를 드러내지 않도록 한 문장(NOT_FOUND)으로 돌려준다. 판정 근거는 서버 기록용 reason 에만 남긴다.

계정 식별값: 이메일은 바뀔 수 있고 퇴사자 이메일이 새 직원에게 다시 발급될 수 있다. 새 자료의 소유자는 OpsStore.account_id()
의 불변 번호로 적는다. 기존 표의 이메일 소유 열은 그대로 두고 읽는다(이전 자료를 옮기지 않는다).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

GRADES = ("personal", "lead_private", "project", "team_submitted", "ops")
ACTIONS = ("read", "list", "write", "delete", "share", "export")
NOT_FOUND = "찾을 수 없거나 볼 수 없는 자료입니다."

# 설계안 18.1 의 추천 초기값. confirmed=False 인 동안 화면과 PR 에 「확정 전 기본값」으로 표시한다.
POLICY_DEFAULTS: dict[str, Any] = {
    "personal_visibility": "owner_only",        # 개인방 초기 공개 범위: 본인만
    "project_auto_reference": False,            # 개인방에서 과제 자동 참조: 꺼짐
    "lead_reads_personal": False,               # 팀장은 개인방 · 개인 초안 본문에 접근하지 않음
    "ops_reads_personal_body": False,           # 운영자 화면은 용량 · 장애 상태만
    "lead_private_visibility": "author_only",   # 팀장 상담 초안은 작성한 팀장만
    "confirmed": False,
}

# 판정에 쓰는 권한 열쇠(rbac.PERMISSIONS). ops 등급은 관리자 권한자만 본다.
OPS_PERMISSION = "manage_users_permissions"


@dataclass(frozen=True)
class Subject:
    """요청한 사람. account 는 불변 계정 번호, role 은 실제 역할(미리보기 중이어도 낮은 쪽을 쓴다)."""
    account: str
    role: str
    active: bool = True
    permissions: dict[str, bool] = field(default_factory=dict)

    def can(self, key: str) -> bool:
        return bool(self.permissions.get(key))


@dataclass(frozen=True)
class Resource:
    grade: str
    owner: str = ""          # personal · lead_private: 소유 계정 번호
    project_id: str = ""     # project · team_submitted: 과제 번호

    def __post_init__(self) -> None:
        if self.grade not in GRADES:
            raise ValueError(f"알 수 없는 자료 등급: {self.grade}")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str               # 서버 기록용. 사용자에게는 NOT_FOUND 만 보인다
    body: bool = True         # False 면 존재 · 상태만(ops 의 본문 불가)

    @property
    def message(self) -> str:
        return "" if self.allowed else NOT_FOUND


def decide(subject: Subject, resource: Resource, action: str = "read", *,
           can_view_project: Optional[Callable[[str], bool]] = None,
           policy: Optional[dict[str, Any]] = None) -> Decision:
    """한 자료에 대한 한 행동을 판정한다. 순수 함수."""
    if action not in ACTIONS:
        raise ValueError(f"알 수 없는 행동: {action}")
    pol = {**POLICY_DEFAULTS, **(policy or {})}
    if not subject.active or not subject.account:
        return Decision(False, "inactive_or_anonymous")
    g = resource.grade
    if g == "personal":
        if resource.owner and resource.owner == subject.account:
            return Decision(True, "owner")
        # 팀장 · 운영자라도 남의 개인 자료는 본문 · 제목 · 건수 모두 보지 않는다(정책 값과 무관하게 쓰기 · 공유는 불가)
        if action == "read" and subject.role == "lead" and pol["lead_reads_personal"]:
            return Decision(True, "lead_policy_override")
        return Decision(False, "personal_not_owner")
    if g == "lead_private":
        if subject.role == "lead" and resource.owner and resource.owner == subject.account:
            return Decision(True, "lead_author")
        return Decision(False, "lead_private_not_author")
    if g in ("project", "team_submitted"):
        if not resource.project_id:
            return Decision(False, "no_project")
        if can_view_project is None or not can_view_project(resource.project_id):
            return Decision(False, "project_not_visible")
        return Decision(True, "project_visible")
    # ops
    if subject.can(OPS_PERMISSION):
        return Decision(True, "ops_status_only", body=False)
    return Decision(False, "ops_not_permitted")


def visible(subject: Subject, items: Iterable[dict[str, Any]], *, grade_of: Callable[[dict[str, Any]], Resource],
            can_view_project: Optional[Callable[[str], bool]] = None,
            policy: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
    """목록 거르기. 볼 수 없는 줄은 제목도 건수도 남기지 않는다."""
    return [it for it in items
            if decide(subject, grade_of(it), "list", can_view_project=can_view_project, policy=policy).allowed]


def subject_of(ctx: Any, account: str) -> Subject:
    """rbac.UserContext → Subject. 팀장 미리보기(preview) 중에는 낮은 역할 그대로 판정한다."""
    return Subject(account=account or "", role=str(getattr(ctx, "role", "") or ""),
                   active=bool(getattr(ctx, "active", False)),
                   permissions=dict(getattr(ctx, "permissions", {}) or {}))


def public_policy() -> dict[str, Any]:
    """화면에 보일 정책 요약. 확정 전이면 confirmed=False."""
    return dict(POLICY_DEFAULTS)
