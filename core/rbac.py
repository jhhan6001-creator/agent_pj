"""v0.6 동적 RBAC (명세서 v0.6 4장).

역할 판별
  1. 이 PC 에서 직접(127.0.0.1) 접속 → .env 의 LOCAL_DEV_ROLE (기본 lead)
     - 이때만 `X-Dev-Role: member` 헤더(대시보드의 '팀원 화면 미리보기')로 낮은 권한 화면을 확인할 수 있다.
  2. Cloudflare Access 이메일 → users 테이블의 role (비활성 사용자는 모든 권한 없음)
  3. users 에 없으면 .env 의 LEAD_EMAILS 에 있으면 lead, 아니면 DEFAULT_ROLE (기본 member)

권한표
  - 기본값: config/permissions.json (코드와 함께 배포)
  - 관리자 화면에서 바꾼 값: data/permissions.json (업데이트해도 data 폴더만 옮기면 유지)
  - 코드에 새 권한이 생기면 위 파일에 없어도 기본값(DEFAULT_PERMISSIONS)으로 채운다.
  - 파일이 바뀌면 다음 요청부터 즉시 반영 (재시작 불필요)

백엔드: `Depends(rbac.require("perm_key"))` → 권한이 true 가 아니면 403.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import HTTPException, Request

from .config import PROJECT_ROOT, Settings
from .ops_store import OpsStore

log = logging.getLogger("rdax.rbac")

DEFAULT_PERMISSIONS_FILE = PROJECT_ROOT / "config" / "permissions.json"
LOCAL_USER = "local"
DEV_ROLE_HEADER = "x-dev-role"

# (설명, 기본 lead, 기본 member). 새 기능은 여기에 추가하면 permissions.json 에 없어도 동작한다.
PERMISSIONS: dict[str, tuple[str, bool, bool]] = {
    "view_all_projects": ("모든 과제 보기 (끄면 본인이 Slack 에서 참여한 과제만)", True, True),
    "view_private_projects": ("비공개로 표시한 과제 보기", True, False),
    "view_team_pulse": ("팀원 활동 현황(Team Pulse) 보기", True, True),
    "view_milestones_meetings": ("필요 미팅 · 작은 마일스톤 보기", True, True),
    "manage_milestones_meetings": ("미팅 · 마일스톤 등록/수정/완료 처리", True, False),
    "view_artifacts": ("세부 산출물 · 테스트 리포트 보기", True, True),
    "view_lead_only_artifacts": ("'팀장 전용'으로 표시한 산출물 보기", True, False),
    "manage_artifacts": ("산출물 분류 · 공개 범위 변경", True, False),
    "create_partial_share": ("부분 공유 패키지(링크) 만들기", True, False),
    "view_rag_map": ("RAG DB 카테고리 맵 · 청크 열람", True, False),
    "edit_delete_rag": ("RAG 청크 수정 · 격리 · 영구 삭제", True, False),
    "view_api_costs": ("API 비용 · 토큰 보기", True, False),
    "run_commands": ("대시보드에서 과제 지시 · 에이전트 재실행", True, False),
    "approve_gates": ("승인 · 수정 요청 · PoC 헌장 수정", True, False),
    "manage_rules": ("설계·검토 기준 확정/수정/삭제 · 표준 레퍼런스 과제 지정 · 지식·기준 관리", True, False),
    "manage_users_permissions": ("팀원 매핑 · 권한 설정 (관리자 모드)", True, False),
    # v0.8: 팀원별 개인 LLM
    "use_personal_llm": ("내 모델 설정: 개인 API 키 등록 · 개인 MCP 토큰 발급", True, True),
    "commit_external_work": ("개인 AI 작업 결과 커밋 (MCP · 붙여넣기)", True, True),
    # v0.85: 공용 자산 권한 분리 · 병목 보고
    "propose_rules": ("설계·검토 기준 신규 제안", True, True),
    "report_bottlenecks": ("병목·지연 보고 등록 · 해소 처리", True, True),
    # Platform 3.1.0: 합의형 과제 계획 (단계 편집 · 의견 · AI 재정리 · 진행 표시). 확정(Lock)은 approve_gates
    "edit_project_plans": ("과제 계획 편집 · 의견 · 진행 표시", True, True),
    # Platform 4.25.0: 새 아이디어방 만들기. AI 실행 지시(run_commands)와 나눠 팀원에게도 연다
    "create_ideas": ("새 아이디어방 만들기", True, True),
    # 코어 PR 2: 팀장 전용 사내 기준 자료실 (팀원은 켤 수 없고 존재도 보이지 않음)
    "manage_reference_vault": ("사내 기준 자료실(팀장 전용 보안 금고) 업로드 · 열람 · 공개 전환 · 툴체인 관리", True, False),
    # Engine 4.22.0: 회사 ERP 대응표(창고 · 품목 코드 · 거래처 · 서식 · 비용). 구매 건 자체는 edit_project_plans
    "manage_erp_mapping": ("ERP 대응표 관리(창고 · 품목 코드 · 거래처 · 서식 · 비용)", True, False),
    "register_erp_entries": ("이카운트 구매 입력 전송(승인 후 등록)", True, False),
    # Platform 4.87.0: 팀장 전용 결정 · 지원 · 근거 화면(5.0 단위 12). 켜도 실제 역할이 팀장이어야 열린다(관리자 권한만으로는 불가)
    "view_team_operations": ("팀 운영 화면(팀장 전용 결정 · 지원 · 근거) 보기", True, False),
}
DEFAULT_PERMISSIONS: dict[str, dict[str, bool]] = {
    "lead": {k: v[1] for k, v in PERMISSIONS.items()},
    "member": {k: v[2] for k, v in PERMISSIONS.items()},
}
PERMISSION_LABELS = {k: v[0] for k, v in PERMISSIONS.items()}
# 팀장이 실수로 관리자 모드를 잃지 않도록 고정
LOCKED = {("lead", "manage_users_permissions"), ("lead", "manage_reference_vault")}


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("권한 파일을 읽지 못했습니다 (%s): %s — 기본값을 씁니다.", path, exc)
        return {}


class PermissionStore:
    """기본값(config) + 저장값(data) 병합. 파일 수정 시각이 바뀌면 다시 읽는다."""

    def __init__(self, saved_path: Path, default_path: Path = DEFAULT_PERMISSIONS_FILE):
        self.saved_path = Path(saved_path)
        self.default_path = Path(default_path)
        self._lock = threading.Lock()
        self._cache: Optional[dict[str, dict[str, bool]]] = None
        self._stamp: tuple[float, float] = (-1.0, -1.0)

    def _mtimes(self) -> tuple[float, float]:
        def m(p: Path) -> float:
            try:
                return p.stat().st_mtime_ns / 1e9
            except OSError:
                return 0.0
        return m(self.default_path), m(self.saved_path)

    def load(self) -> dict[str, dict[str, bool]]:
        with self._lock:
            stamp = self._mtimes()
            if self._cache is not None and stamp == self._stamp:
                return self._cache
            merged: dict[str, dict[str, bool]] = {r: dict(p) for r, p in DEFAULT_PERMISSIONS.items()}
            for source in (_read_json(self.default_path), _read_json(self.saved_path)):
                for role, perms in source.items():
                    if not isinstance(perms, dict) or role.startswith("_"):
                        continue
                    base = merged.setdefault(role, {k: False for k in PERMISSIONS})
                    for key, val in perms.items():
                        if key in PERMISSIONS and isinstance(val, bool):
                            base[key] = val
            for role, key in LOCKED:
                if role in merged:
                    merged[role][key] = True
            self._cache, self._stamp = merged, stamp
            return merged

    def roles(self) -> list[str]:
        return list(self.load())

    def for_role(self, role: str) -> dict[str, bool]:
        perms = self.load().get(role)
        return dict(perms) if perms else {k: False for k in PERMISSIONS}

    def update(self, changes: dict[str, dict[str, Any]]) -> dict[str, dict[str, bool]]:
        """{"member": {"view_rag_map": true}} 형태로 일부만 바꿔 data/permissions.json 에 저장."""
        current = {r: dict(p) for r, p in self.load().items()}
        for role, perms in (changes or {}).items():
            if not isinstance(perms, dict) or not role or not role.replace("_", "").isalnum():
                raise ValueError(f"잘못된 역할 이름: {role}")
            target = current.setdefault(role, {k: False for k in PERMISSIONS})
            for key, val in perms.items():
                if key not in PERMISSIONS:
                    raise ValueError(f"알 수 없는 권한 항목: {key}")
                if not isinstance(val, bool):
                    raise ValueError(f"{key} 값은 true/false 여야 합니다.")
                if (role, key) in LOCKED and not val:
                    raise ValueError("팀장의 '권한 설정' 권한은 끌 수 없습니다 (관리자 모드 잠김 방지).")
                target[key] = val
        self.saved_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.saved_path.with_suffix(".tmp")
        payload = {"_comment": "관리자 모드에서 저장한 권한표입니다. 지우면 config/permissions.json 기본값으로 돌아갑니다."}
        payload.update(current)
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.saved_path)
        with self._lock:
            self._cache = None
        return self.load()


@dataclass
class UserContext:
    email: Optional[str]
    role: str
    permissions: dict[str, bool] = field(default_factory=dict)
    display_name: str = ""
    discipline: str = ""
    slack_user_id: str = ""
    local: bool = False
    registered: bool = False
    active: bool = True
    preview: bool = False   # 팀장이 X-Dev-Role 로 낮은 권한 화면을 미리 보는 중

    def can(self, key: str) -> bool:
        return bool(self.permissions.get(key))

    def to_dict(self) -> dict[str, Any]:
        return {"email": self.email, "role": self.role, "permissions": self.permissions,
                "display_name": self.display_name, "discipline": self.discipline,
                "slack_user_id": self.slack_user_id, "local": self.local, "registered": self.registered,
                "active": self.active, "preview": self.preview}


class RBAC:
    def __init__(self, settings: Settings, ops: OpsStore, store: Optional[PermissionStore] = None):
        self.settings = settings
        self.ops = ops
        self.store = store or PermissionStore(settings.permissions_path)

    def resolve(self, state: Any, headers: Any) -> UserContext:
        email = getattr(state, "user_email", None)
        local = bool(getattr(state, "local_direct", False))
        if email in (None, "", LOCAL_USER):
            if local:
                role = self.settings.local_dev_role
                ctx = UserContext(email=LOCAL_USER, role=role, permissions=self.store.for_role(role),
                                  display_name="이 PC (로컬)", discipline="lead" if role == "lead" else "", local=True)
                want = (headers.get(DEV_ROLE_HEADER) or "").strip() if headers is not None else ""
                if want and want != role and want in self.store.roles() and ctx.can("manage_users_permissions"):
                    ctx.role, ctx.permissions, ctx.preview = want, self.store.for_role(want), True
                return ctx
            if self.ops.approval_required():
                return UserContext(email=None, role="anonymous", active=False)
            # Cloudflare Access 를 끈 상태에서 로그인 없이 들어온 외부 요청 → 기본 역할(member, 조회 위주)
            role = self.settings.default_role
            return UserContext(email=None, role=role, permissions=self.store.for_role(role), display_name="익명")
        user = self.ops.get_user(email)
        if user is not None:
            if not user["is_active"]:
                return UserContext(email=email, role=user["role"], permissions=self.store.for_role("__none__"),
                                   display_name=user["display_name"], discipline=user["discipline"],
                                   slack_user_id=user["slack_user_id"], local=local, registered=True, active=False)
            role = user["role"]
            return UserContext(email=email, role=role, permissions=self.store.for_role(role),
                               display_name=user["display_name"], discipline=user["discipline"],
                               slack_user_id=user["slack_user_id"], local=local, registered=True)
        if email.lower() not in self.settings.lead_emails and self.ops.approval_required():
            return UserContext(email=email, role="unregistered", active=False)
        role = "lead" if email.lower() in self.settings.lead_emails else self.settings.default_role
        return UserContext(email=email, role=role, permissions=self.store.for_role(role),
                           display_name=email.split("@")[0], local=local)

    def context(self, request: Request) -> UserContext:
        cached = getattr(request.state, "rbac_ctx", None)
        if cached is not None:
            return cached
        ctx = self.resolve(request.state, request.headers)
        request.state.rbac_ctx = ctx
        return ctx

    def require(self, key: str) -> Callable[[Request], UserContext]:
        if key not in PERMISSIONS:
            raise KeyError(key)

        def dep(request: Request) -> UserContext:
            ctx = self.context(request)
            if not ctx.active:
                raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
            if not ctx.can(key):
                raise HTTPException(403, f"권한이 없습니다: {PERMISSION_LABELS[key]}")
            return ctx

        dep.__name__ = f"require_{key}"
        return dep
