"""v0.6 운영 데이터 저장소 (data/blackboard.db 의 v0.6 테이블 접근).

- users                  : 이메일 ↔ Slack ID ↔ 직군 ↔ 역할(lead/member)
- team_activity_logs     : Slack 팀원 활동 (Team Pulse)
- milestones_and_meetings: 필요 미팅 · 작은 마일스톤
- rag_catalog            : Qdrant 문서와 1:1 인 RAG 메타 카탈로그 (카테고리·격리·히트 수)
- project_flags          : 과제 비공개 표시
- share_links            : 부분 공유 패키지 링크
- artifacts.sub_category / visibility

여러 프로세스(본체 + MCP 서버)가 같은 DB 를 쓰므로 WAL + busy_timeout.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from . import change_log
from .blackboard import ARTIFACT
from .change_log import Entity, Field, Target, tracking
from .db_utils import connect as db_connect, retry_locked
from .db_v6_migration import DEFAULT_SUB_CATEGORY
from .db_v085_migration import migrate

DISCIPLINES = ("lead", "planner", "hw", "fw", "me")
DISCIPLINE_LABELS = {"lead": "팀장", "planner": "기획", "hw": "회로", "fw": "펌웨어", "me": "기구"}
ROLE_LABELS = {"lead": "팀장", "member": "팀원"}
ACTION_TYPES = ("mention", "message", "file_upload", "override", "approve", "command", "urgent_task", "milestone")
ACTIVITY_SOURCES = ("slack", "dashboard", "mobile", "ai_engine")
ITEM_TYPES = ("meeting", "milestone")
ITEM_STATUSES = ("open", "in_progress", "done", "dismissed")
ITEM_SOURCES = ("ai_detected", "slack_extracted", "manual", "collab")  # 3.5.0: 협조 요청 수락으로 등록
RAG_TIERS = ("company", "project", "domain")
RAG_CATEGORIES = ("test_report", "paper", "patent", "datasheet", "ppt", "meeting", "spec", "other")
RAG_CATEGORY_LABELS = {"test_report": "테스트 리포트", "paper": "논문", "patent": "특허", "datasheet": "데이터시트",
                       "ppt": "과거 PPT", "meeting": "회의록", "spec": "규격·사양", "other": "기타"}
VISIBILITIES = ("team", "lead_only", "shared_link")

# 산출물 라이브러리 필터 (전체 | 테스트 리포트 | 회로 | 펌웨어 | 기구 | 기획/PPT | 회의록)
LIBRARY_GROUPS = {"test": "테스트 리포트", "circuit": "회로", "firmware": "펌웨어", "mechanical": "기구",
                  "planning": "기획/PPT", "meeting": "회의록", "other": "기타"}
_GROUP_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("meeting", re.compile(r"meeting|minutes|회의", re.I)),
    ("test", re.compile(r"test|waveform|measure|thermal|battery|report|검증|측정|시험", re.I)),
    ("circuit", re.compile(r"circuit|schematic|bom|pcb|hw|회로", re.I)),
    ("firmware", re.compile(r"firmware|fw|code|펌웨어", re.I)),
    ("mechanical", re.compile(r"jig|mechanical|me_|enclosure|cad|기구|지그", re.I)),
    ("planning", re.compile(r"prd|business|research|wbs|ppt|plan|기획", re.I)),
]

_RAG_CATEGORY_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("test_report", re.compile(r"test|report|측정|시험|검증|thermal|열화상|오실로|waveform", re.I)),
    ("patent", re.compile(r"patent|특허|kipris|^(us|kr|ep|wo|jp|cn)[-_ ]?\d{5,}", re.I)),
    ("paper", re.compile(r"paper|journal|논문|doi|pubmed|arxiv|proceedings", re.I)),
    ("datasheet", re.compile(r"datasheet|data[-_ ]?sheet|데이터\s*시트|_ds[_.]|\bds\d", re.I)),
    ("meeting", re.compile(r"meeting|minutes|회의|미팅", re.I)),
    ("spec", re.compile(r"spec|사양|규격|규정|iec|iso|kc|regulat|가이드라인|guideline|prd", re.I)),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def library_group(sub_category: str) -> str:
    for group, pat in _GROUP_RULES:
        if pat.search(sub_category or ""):
            return group
    return "other"


def effective_sub_category(artifact_type: str, sub_category: str) -> str:
    return sub_category or DEFAULT_SUB_CATEGORY.get(artifact_type, "other")


def rag_doc_id(tier: str, project_id: str, domain: str, source_file: str) -> str:
    raw = f"{tier}|{project_id}|{domain}|{source_file}"
    return "doc_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def infer_rag_category(source_file: str, tier: str = "", domain: str = "") -> str:
    name = source_file or ""
    for cat, pat in _RAG_CATEGORY_RULES:
        if pat.search(name):
            return cat
    if name.lower().endswith(".pptx"):
        return "ppt"
    if tier == "domain" and domain == "regulatory":
        return "spec"
    return "other"


def _parse_iso(value: str) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


ITEM_AUTHOR_COLUMNS = ("owner_email", "created_by", "updated_by", "updated_at", "notes_by", "notes_at")

# ---------------------------------------------------------------- Platform 4.29.0: 변경 이력에 남길 항목 (core/change_log.py)
ITEM = Entity("item", "일정", "schedule", "milestones_and_meetings", (
    Field("title", "제목"), Field("item_type", "구분", "choice", {"meeting": "미팅", "milestone": "마일스톤"}),
    Field("due_date", "날짜", "date"),
    Field("status", "상태", "choice", {"open": "예정", "in_progress": "진행 중", "done": "완료", "dismissed": "취소"}, first="open"),
    Field("owner_email", "담당자", "person"), Field("owner_discipline", "담당 직군", "choice", DISCIPLINE_LABELS),
    Field("attendees_json", "참석", "list", DISCIPLINE_LABELS), Field("agenda_or_notes", "메모", "long"),
    Field("project_id", "과제", "project")), need="view_milestones_meetings")
OWNER = Entity("owner", "과제 담당자", "info", "project_owners", (Field("owner_email", "담당자", "person"),),
               pk="project_id", title="", blank={"owner_email": ""})
PRIVACY = Entity("privacy", "과제 공개 범위", "info", "project_flags", (
    Field("is_private", "공개 범위", "choice", {0: "팀 전체", 1: "비공개"}),),
    pk="project_id", title="", blank={"is_private": 0})
USER = Entity("user", "팀원", "team", "users", (
    Field("display_name", "이름"), Field("role", "역할", "choice", ROLE_LABELS),
    Field("discipline", "직군", "choice", DISCIPLINE_LABELS), Field("slack_user_id", "Slack ID"),
    Field("is_active", "사용", "choice", {0: "정지", 1: "사용 중"}, first=1)),
    pk="email", title=lambda r: r["display_name"] or r["email"], project="", need="manage_users_permissions")
SIGNUP = Entity("signup", "가입 요청", "team", "signup_requests", (
    Field("status", "상태", "choice", {"pending": "승인 대기", "rejected": "거절"}),),
    pk="email", title="email", project="", need="manage_users_permissions")
SIGNUP_POLICY = Entity("signup_policy", "가입 승인 방식", "team", "account_policy", (
    Field("required", "가입", "choice", {0: "바로 사용", 1: "관리자 승인 뒤 사용"}),),
    title="", project="", need="manage_users_permissions", blank={"required": 0})
RAG_DOC = Entity("rag_doc", "지식창고 문서", "file", "rag_catalog", (
    Field("source_file", "파일"), Field("category", "분류", "choice", RAG_CATEGORY_LABELS),
    Field("status", "검색", "choice", {"active": "사용", "quarantined": "검색 제외"}, first="active"),
    Field("tier", "범위", "choice", {"company": "회사 공통", "project": "과제", "domain": "분야별"})),
    pk="doc_id", title="source_file", need="view_rag_map")
SHARE = Entity("share", "공유 링크", "command", "share_links", (
    Field("title", "제목"), Field("artifact_ids", "담은 산출물", read=lambda v: f"{len(json.loads(v or '[]'))}건"),
    Field("expires_at", "만료", "time"), Field("revoked", "상태", "choice", {0: "열림", 1: "회수"}, first=0)),
    pk="token", need="create_partial_share",
    ident=lambda r: hashlib.sha256(r["token"].encode()).hexdigest()[:12])  # 주소를 열 수 있는 토큰은 남기지 않는다


class OpsStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        migrate(self.db_path)
        self._lock = threading.RLock()
        # v0.61: WAL + synchronous=NORMAL + busy_timeout=5000 (core/db_utils.py)
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:  # v0.61: 업로드 원본 파일명 보관 (디스크에는 정제된 이름으로 저장)
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS uploaded_files (stored_name TEXT PRIMARY KEY, original_name TEXT NOT NULL, "
                "project_id TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'slack', "
                "source_file_id TEXT NOT NULL DEFAULT '', uploaded_by TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)")
            # Platform 1.22.0: 모바일 전송 시도별 고유 번호 → 통신 재시도는 한 건으로 합친다
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS client_requests (req_key TEXT PRIMARY KEY, kind TEXT NOT NULL, "
                "project_id TEXT NOT NULL DEFAULT '', actor TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', "
                "response TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)")

            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS account_policy(id INTEGER PRIMARY KEY, required INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS signup_requests(email TEXT PRIMARY KEY, status TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS clear_signup_on_activation AFTER UPDATE OF is_active ON users
                WHEN NEW.is_active=1 BEGIN DELETE FROM signup_requests WHERE email=NEW.email; END;
                CREATE TRIGGER IF NOT EXISTS clear_signup_on_delete AFTER DELETE ON users
                BEGIN DELETE FROM signup_requests WHERE email=OLD.email; END;
                CREATE TABLE IF NOT EXISTS project_owners(project_id TEXT PRIMARY KEY,
                    created_by TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT '',
                    owner_email TEXT NOT NULL DEFAULT '', owner_set_by TEXT NOT NULL DEFAULT '',
                    owner_set_at TEXT NOT NULL DEFAULT '');
                -- Platform 4.77.0 (ADR 078): 불변 계정 번호. 이메일이 바뀌어도 번호는 그대로이고,
                -- 팀원을 지우면 번호를 은퇴시켜 같은 이메일을 새로 받은 사람에게 이어 주지 않는다.
                CREATE TABLE IF NOT EXISTS account_ids(account_id TEXT PRIMARY KEY, email TEXT NOT NULL,
                    created_at TEXT NOT NULL, retired_at TEXT NOT NULL DEFAULT '');
                CREATE UNIQUE INDEX IF NOT EXISTS account_ids_live ON account_ids(email) WHERE retired_at='';
            """)
            # Platform 1.9.0: 일정 · 마일스톤의 담당자와 작성 · 수정 · 메모 작성자(추적용). 이전 행은 빈 값(미상)으로 둔다.
            have = {r[1] for r in self._conn.execute("PRAGMA table_info(milestones_and_meetings)")}
            for col in ITEM_AUTHOR_COLUMNS:
                if have and col not in have:
                    self._conn.execute(f"ALTER TABLE milestones_and_meetings ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
            # Engine 2.7 / Platform 1.18: Slack 자동 동기화 출처 및 Slack vs 대시보드 활동 구분
            # Platform 4.79.0 (ADR 079): 같은 요청 번호로 다른 내용이 오면 거절하도록 내용 지문을 함께 둔다
            if "body_hash" not in {r[1] for r in self._conn.execute("PRAGMA table_info(client_requests)")}:
                self._conn.execute("ALTER TABLE client_requests ADD COLUMN body_hash TEXT NOT NULL DEFAULT ''")
            have_users = {r[1] for r in self._conn.execute("PRAGMA table_info(users)")}
            if have_users and "auth_origin" not in have_users:
                self._conn.execute("ALTER TABLE users ADD COLUMN auth_origin TEXT NOT NULL DEFAULT 'manual'")
            have_logs = {r[1] for r in self._conn.execute("PRAGMA table_info(team_activity_logs)")}
            if have_logs:
                if "source" not in have_logs:
                    self._conn.execute("ALTER TABLE team_activity_logs ADD COLUMN source TEXT NOT NULL DEFAULT 'slack'")
                if "actor_email" not in have_logs:
                    self._conn.execute("ALTER TABLE team_activity_logs ADD COLUMN actor_email TEXT NOT NULL DEFAULT ''")

    def approval_required(self) -> bool:
        return bool(self._one("SELECT 1 FROM account_policy WHERE required=1"))

    def set_approval(self, required: bool) -> None:
        self._exec("INSERT OR REPLACE INTO account_policy VALUES(1,?)", (int(required),), SIGNUP_POLICY.at(1))

    def access_state(self, email: str) -> str:
        row = self._one("SELECT status FROM signup_requests WHERE email=?", (email.lower(),))
        return row["status"] if row else "suspended"

    def request_access(self, email: str) -> bool:
        email = email.strip().lower()
        if "@" not in email or len(email) > 254:
            return False
        with self._lock, self._conn, tracking(self._conn, SIGNUP.at(email)):
            inserted = self._conn.execute(
                "INSERT OR IGNORE INTO users(email,display_name,is_active,created_at) VALUES(?,?,0,?)",
                (email, email.split("@")[0], now_iso()))
            if not inserted.rowcount:
                return False
            self._conn.execute("INSERT INTO signup_requests VALUES(?, 'pending')", (email,))
        return True

    def approve_access(self, email: str) -> bool:
        return bool(self._exec(
            "UPDATE users SET is_active=1, role='member' WHERE email=? AND is_active=0 "
            "AND email IN (SELECT email FROM signup_requests WHERE status='pending')", (email.lower(),),
            USER.at(email.lower(), verb="가입 승인")))

    def reject_access(self, email: str) -> bool:
        return bool(self._exec("UPDATE signup_requests SET status='rejected' WHERE email=? AND status='pending'",
                               (email.lower(),), SIGNUP.at(email.lower(), verb="거절")))

    def slack_allowed(self, user_id: str) -> bool:
        user = self.get_user_by_slack(user_id)
        return bool(user["is_active"]) if user else not self.approval_required()

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    def _one(self, sql: str, args: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    @retry_locked
    def _exec(self, sql: str, args: Any = (), change: Optional[Target] = None) -> int:
        """change: 앞뒤 값을 변경 이력에 남길 행 (같은 거래에 함께 적는다)."""
        params = args if isinstance(args, dict) else tuple(args)
        with self._lock, self._conn, tracking(self._conn, change):
            return self._conn.execute(sql, params).rowcount

    # ================================================================ v0.61: 업로드 파일명
    def record_upload(self, *, stored_name: str, original_name: str, project_id: str = "", source: str = "slack",
                      source_file_id: str = "", uploaded_by: str = "") -> None:
        self._exec("INSERT OR REPLACE INTO uploaded_files(stored_name, original_name, project_id, source, source_file_id, "
                   "uploaded_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (stored_name, original_name, project_id, source, source_file_id, uploaded_by, now_iso()))

    def original_name(self, stored_name: str) -> str:
        row = self._one("SELECT original_name FROM uploaded_files WHERE stored_name = ?", (stored_name,))
        return row["original_name"] if row else stored_name

    def upload_source_id(self, stored_name: str) -> str:
        """Platform 1.21: Slack 파일 ID(재전송 판별용). 기록이 없으면 빈 값."""
        row = self._one("SELECT source_file_id FROM uploaded_files WHERE stored_name = ?", (stored_name,))
        return (row["source_file_id"] or "") if row else ""

    # ================================================================ 전송 시도 중복 제거
    @staticmethod
    def client_request_key(kind: str, actor: str, project_id: str, request_id: str) -> str:
        """같은 사용자 · 같은 과제 · 같은 시도 번호만 같은 요청. 다른 과제 첨부는 별도 요청."""
        return f"{kind}|{(actor or '').lower()}|{project_id}|{request_id}"

    def claim_client_request(self, key: str, *, kind: str, project_id: str, actor: str,
                             body_hash: str = "") -> Optional[dict[str, Any]]:
        """처음 보는 시도면 선점하고 None. 이미 있으면 그 기록(status pending|done, response dict, body_hash)을 돌려준다.
        body_hash: 4.79.0 요청 내용 지문(core/request_numbers). 비교는 부르는 쪽이 한다."""
        stale_before = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat()
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO client_requests(req_key, kind, project_id, actor, status, created_at, body_hash) "
                "VALUES (?, ?, ?, ?, 'pending', ?, ?)", (key, kind, project_id, actor, now_iso(), body_hash))
            if cur.rowcount:
                return None
            row = self._conn.execute("SELECT * FROM client_requests WHERE req_key = ?", (key,)).fetchone()
            if row and row["status"] == "pending" and row["created_at"] < stale_before:
                # 처리 도중 중단된 선점(2분 경과)은 회수 후 다시 선점
                self._conn.execute("UPDATE client_requests SET created_at = ? WHERE req_key = ?", (now_iso(), key))
                return None
        rec = dict(row) if row else {"status": "pending", "response": ""}
        try:
            rec["response"] = json.loads(rec.get("response") or "{}")
        except ValueError:
            rec["response"] = {}
        return rec

    def finish_client_request(self, key: str, response: dict[str, Any]) -> None:
        self._exec("UPDATE client_requests SET status='done', response=? WHERE req_key = ?",
                   (json.dumps(response, ensure_ascii=False), key))

    def release_client_request(self, key: str) -> None:
        """처리 실패 시 선점 해제 → 같은 번호로 다시 보내면 처음부터 처리."""
        self._exec("DELETE FROM client_requests WHERE req_key = ? AND status = 'pending'", (key,))

    # ================================================================ users
    def list_users(self) -> list[dict[str, Any]]:
        return [self._user_out(u) for u in self._rows("SELECT * FROM users ORDER BY role, display_name, email")]

    @staticmethod
    def _user_out(u: dict[str, Any]) -> dict[str, Any]:
        return {**u, "is_active": bool(u.get("is_active"))}

    def get_user(self, email: str) -> Optional[dict[str, Any]]:
        if not email:
            return None
        u = self._one("SELECT * FROM users WHERE lower(email) = lower(?)", (email.strip(),))
        return self._user_out(u) if u else None

    def get_user_by_slack(self, slack_user_id: str) -> Optional[dict[str, Any]]:
        if not slack_user_id:
            return None
        u = self._one("SELECT * FROM users WHERE slack_user_id = ? ORDER BY is_active DESC LIMIT 1", (slack_user_id,))
        return self._user_out(u) if u else None

    def upsert_user(self, email: str, *, slack_user_id: Optional[str] = None, display_name: Optional[str] = None,
                    discipline: Optional[str] = None, role: Optional[str] = None,
                    is_active: Optional[bool] = None, auth_origin: Optional[str] = None) -> dict[str, Any]:
        email = (email or "").strip().lower()
        if not email or "@" not in email:
            raise ValueError("올바른 이메일을 입력해 주세요.")
        if discipline is not None and discipline not in DISCIPLINES:
            raise ValueError(f"직군은 {DISCIPLINES} 중 하나여야 합니다.")
        cur = self.get_user(email) or {"email": email, "slack_user_id": "", "display_name": email.split("@")[0],
                                       "discipline": "planner", "role": "member", "is_active": True,
                                       "auth_origin": "manual", "created_at": now_iso()}
        row = {
            "email": email,
            "slack_user_id": (slack_user_id if slack_user_id is not None else cur["slack_user_id"]).strip(),
            "display_name": (display_name if display_name is not None else cur["display_name"]).strip() or email.split("@")[0],
            "discipline": discipline or cur["discipline"],
            "role": (role or cur["role"]).strip(),
            "is_active": 1 if (cur["is_active"] if is_active is None else is_active) else 0,
            "auth_origin": (auth_origin or cur.get("auth_origin") or "manual").strip(),
            "created_at": cur["created_at"],
        }
        self._exec(
            "INSERT INTO users(email, slack_user_id, display_name, discipline, role, is_active, auth_origin, created_at) "
            "VALUES (:email, :slack_user_id, :display_name, :discipline, :role, :is_active, :auth_origin, :created_at) "
            "ON CONFLICT(email) DO UPDATE SET slack_user_id=excluded.slack_user_id, display_name=excluded.display_name, "
            "discipline=excluded.discipline, role=excluded.role, is_active=excluded.is_active, "
            "auth_origin=excluded.auth_origin", row, USER.at(email))
        return self.get_user(email)  # type: ignore[return-value]

    def sync_slack_members(self, members: Iterable[dict[str, Any]], *, lead_emails: Iterable[str] = ()) -> dict[str, int]:
        """Slack 초대 멤버를 users 표에 자동 동기화한다 (대시보드 접근 권한 자동 부여).
        - 이미 관리자가 비활성화(status='rejected' 또는 수동 정지)한 계정은 덮어쓰지 않고 유지한다.
        - 가입 승인 대기(pending) 중이던 Slack 멤버는 즉시 활성화한다."""
        leads = {str(e).strip().lower() for e in lead_emails if str(e).strip()}
        added = updated = skipped = 0
        for m in members:
            if m.get("is_bot") or m.get("deleted"):
                skipped += 1
                continue
            email = str(m.get("email") or "").strip().lower()
            uid = str(m.get("slack_user_id") or m.get("id") or "").strip()
            name = str(m.get("display_name") or m.get("real_name") or m.get("name") or "").strip()
            if not email or "@" not in email:
                skipped += 1
                continue
            existing = self.get_user(email)
            req = self._one("SELECT status FROM signup_requests WHERE email=?", (email,))
            req_status = req["status"] if req else ""
            if existing is None:
                role = "lead" if email in leads else "member"
                self.upsert_user(
                    email,
                    slack_user_id=uid,
                    display_name=name or email.split("@")[0],
                    role=role,
                    is_active=True,
                    auth_origin="slack_synced",
                )
                added += 1
            else:
                if not existing["is_active"] and req_status != "pending":
                    # 관리자가 명시적으로 비활성화/거절한 계정은 존중
                    skipped += 1
                    continue
                new_uid = uid or existing["slack_user_id"]
                cur_name = existing["display_name"]
                new_name = name if (name and (not cur_name or cur_name == email.split("@")[0])) else cur_name
                activate = True if req_status == "pending" else existing["is_active"]
                new_role = "lead" if (email in leads and existing["role"] != "lead") else existing["role"]
                if (new_uid != existing["slack_user_id"] or new_name != cur_name
                        or activate != existing["is_active"] or new_role != existing["role"]):
                    self.upsert_user(
                        email,
                        slack_user_id=new_uid,
                        display_name=new_name,
                        discipline=existing["discipline"],
                        role=new_role,
                        is_active=activate,
                        auth_origin=existing.get("auth_origin") or "slack_synced",
                    )
                    updated += 1
        return {"added": added, "updated": updated, "skipped": skipped, "total_synced": added + updated}

    def delete_user(self, email: str) -> bool:
        email = (email or "").strip().lower()
        gone = self._exec("DELETE FROM users WHERE lower(email) = ?", (email,), USER.at(email)) > 0
        if gone:
            self.retire_account(email)
        return gone

    # ================================================================ Platform 4.77.0 · 불변 계정 번호 (ADR 078)
    def account_id(self, email: str, *, create: bool = True) -> str:
        """이메일(또는 'local')의 현재 계정 번호. 처음 보는 계정이면 새 번호를 만든다. 이메일이 비면 빈 값."""
        em = (email or "").strip().lower()
        if not em:
            return ""
        row = self._one("SELECT account_id FROM account_ids WHERE email=? AND retired_at=''", (em,))
        if row or not create:
            return row["account_id"] if row else ""
        with self._lock, self._conn:
            self._conn.execute("INSERT OR IGNORE INTO account_ids(account_id, email, created_at) VALUES(?,?,?)",
                               (f"acct_{uuid.uuid4().hex}", em, now_iso()))
        row = self._one("SELECT account_id FROM account_ids WHERE email=? AND retired_at=''", (em,))
        return row["account_id"] if row else ""

    def retire_account(self, email: str) -> bool:
        """퇴사 · 삭제: 번호를 은퇴시킨다. 같은 이메일이 다시 들어오면 새 번호를 받는다(개인 공간을 잇지 않는다)."""
        em = (email or "").strip().lower()
        with self._lock, self._conn:
            cur = self._conn.execute("UPDATE account_ids SET retired_at=? WHERE email=? AND retired_at=''", (now_iso(), em))
        return cur.rowcount > 0

    def move_account_email(self, old: str, new: str) -> str:
        """로그인 이메일 변경: 같은 번호를 새 이메일에 잇는다. 새 이메일에 이미 번호가 있으면 ValueError."""
        o, n = (old or "").strip().lower(), (new or "").strip().lower()
        if not o or not n or "@" not in n:
            raise ValueError("이메일이 올바르지 않습니다.")
        if o == n:
            return self.account_id(o)
        if self.account_id(n, create=False):
            raise ValueError("새 이메일에 이미 다른 계정이 있습니다.")
        acct = self.account_id(o)
        with self._lock, self._conn:
            self._conn.execute("UPDATE account_ids SET email=? WHERE account_id=?", (n, acct))
        return acct

    # ================================================================ 팀원 활동
    @retry_locked
    def log_activity(self, *, slack_user_id: str = "", action_type: str = "message", summary: str = "",
                     project_id: str = "", channel_name: str = "", user_name: str = "", discipline: str = "",
                     source: str = "slack", actor_email: str = "",
                     created_at: Optional[str] = None) -> dict[str, Any]:
        if action_type not in ACTION_TYPES:
            action_type = "message"
        src = source if source in ACTIVITY_SOURCES else "slack"
        email_norm = (actor_email or "").strip().lower()
        mapped = self.get_user_by_slack(slack_user_id) if slack_user_id else (self.get_user(email_norm) if email_norm else None)
        if mapped:
            slack_user_id = slack_user_id or mapped.get("slack_user_id", "")
            email_norm = email_norm or mapped.get("email", "")
            user_name = mapped["display_name"] or user_name
            discipline = mapped["discipline"] or discipline
        default_ch = {"dashboard": "웹 대시보드", "mobile": "모바일", "ai_engine": "AX 엔진"}.get(src, "")
        row = {"slack_user_id": slack_user_id or "", "user_name": user_name or email_norm or slack_user_id or "알 수 없음",
               "discipline": discipline or "", "project_id": project_id or "",
               "channel_name": channel_name or default_ch,
               "action_type": action_type, "summary": re.sub(r"\s+", " ", summary or "").strip()[:200],
               "source": src, "actor_email": email_norm,
               "created_at": created_at or now_iso()}
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO team_activity_logs(slack_user_id, user_name, discipline, project_id, channel_name, "
                "action_type, summary, source, actor_email, created_at) VALUES (:slack_user_id, :user_name, :discipline, "
                ":project_id, :channel_name, :action_type, :summary, :source, :actor_email, :created_at)", row)
        return {"id": cur.lastrowid, **row}

    def list_activity(self, *, since: Optional[str] = None, project_ids: Optional[set[str]] = None,
                      source: str = "", limit: int = 50, actor_email: str = "") -> list[dict[str, Any]]:
        sql = "SELECT * FROM team_activity_logs WHERE 1=1"
        args: list[Any] = []
        if actor_email:
            sql += " AND actor_email=?"
            args.append(actor_email.strip().lower())
        if since:
            sql += " AND created_at >= ?"
            args.append(since)
        if source == "slack":
            sql += " AND (source = 'slack' OR source = '')"
        elif source == "dashboard":
            sql += " AND source IN ('dashboard', 'mobile')"
        elif source in ACTIVITY_SOURCES:
            sql += " AND source = ?"
            args.append(source)
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        args.append(max(1, min(limit * 4 if project_ids is not None else limit, 2000)))
        rows = self._rows(sql, args)
        if project_ids is not None:
            rows = [r for r in rows if not r["project_id"] or r["project_id"] in project_ids]
        return rows[:limit]

    def project_ids_for_slack_user(self, slack_user_id: str) -> set[str]:
        if not slack_user_id:
            return set()
        return {r["project_id"] for r in self._rows(
            "SELECT DISTINCT project_id FROM team_activity_logs WHERE slack_user_id = ? AND project_id != ''",
            (slack_user_id,))}

    def team_pulse(self, *, days: int = 7, now: Optional[datetime] = None,
                   hidden_projects: Optional[set[str]] = None, source: str = "") -> dict[str, Any]:
        """팀원 카드 (최근 활동 · 상태 점 · Slack/대시보드 활동 건수 구분) + 타임라인."""
        now = now or datetime.now(timezone.utc)
        since = (now - timedelta(days=max(1, days))).isoformat()
        sql = "SELECT * FROM team_activity_logs WHERE created_at >= ?"
        args: list[Any] = [since]
        if source == "slack":
            sql += " AND (source = 'slack' OR source = '')"
        elif source == "dashboard":
            sql += " AND source IN ('dashboard', 'mobile')"
        elif source in ACTIVITY_SOURCES:
            sql += " AND source = ?"
            args.append(source)
        sql += " ORDER BY created_at DESC, id DESC"
        logs = self._rows(sql, args)
        hidden = hidden_projects or set()

        def mask(r: dict[str, Any]) -> dict[str, Any]:
            src = r.get("source") or "slack"
            base = {**r, "source": src}
            if r["project_id"] in hidden:
                return {**base, "summary": "(비공개 과제 활동)", "channel_name": "비공개 채널", "project_id": ""}
            return base

        local_today = now.astimezone().date()
        members: dict[str, dict[str, Any]] = {}
        email_to_key: dict[str, str] = {}
        for u in self.list_users():
            if not u["is_active"]:
                continue
            key = u["slack_user_id"] or f"email:{u['email']}"
            if u["email"]:
                email_to_key[u["email"].lower()] = key
            members[key] = {"key": key, "slack_user_id": u["slack_user_id"], "email": u["email"],
                            "name": u["display_name"], "discipline": u["discipline"], "role": u["role"],
                            "auth_origin": u.get("auth_origin", "manual"),
                            "last_at": None, "last_summary": "", "last_action": "", "last_channel": "",
                            "last_source": "", "channels": [], "today_count": 0, "week_count": 0,
                            "slack_count": 0, "dashboard_count": 0}
        spark_days = [local_today - timedelta(days=i) for i in range(6, -1, -1)]
        for r in logs:
            src = r.get("source") or "slack"
            actor_em = (r.get("actor_email") or "").lower()
            key = (r["slack_user_id"]
                   or (email_to_key.get(actor_em) if actor_em else None)
                   or (f"email:{actor_em}" if actor_em else f"name:{r['user_name']}"))
            m = members.get(key)
            if m is None:
                m = members[key] = {"key": key, "slack_user_id": r["slack_user_id"], "email": actor_em,
                                    "name": r["user_name"], "discipline": r["discipline"], "role": "",
                                    "auth_origin": "manual",
                                    "last_at": None, "last_summary": "", "last_action": "", "last_channel": "",
                                    "last_source": "", "channels": [], "today_count": 0, "week_count": 0,
                                    "slack_count": 0, "dashboard_count": 0}
            shown = mask(r)
            if m["last_at"] is None:
                m.update(last_at=r["created_at"], last_summary=shown["summary"], last_action=r["action_type"],
                         last_channel=shown["channel_name"], last_source=src)
            ch = shown["channel_name"]
            if ch and ch not in m["channels"] and len(m["channels"]) < 4:
                m["channels"].append(ch)
            m["week_count"] += 1
            if src == "slack":
                m["slack_count"] += 1
            elif src in ("dashboard", "mobile"):
                m["dashboard_count"] += 1
            dt = _parse_iso(r["created_at"])
            if dt and dt.astimezone().date() == local_today:
                m["today_count"] += 1
            if dt:
                d = dt.astimezone().date()
                if d in spark_days:
                    m.setdefault("daily", [0] * 7)[spark_days.index(d)] += 1
        for m in members.values():
            m.setdefault("daily", [0] * 7)
            dt = _parse_iso(m["last_at"]) if m["last_at"] else None
            if dt and now - dt <= timedelta(minutes=30):
                m["status"] = "active"
            elif dt and dt.astimezone().date() == local_today:
                m["status"] = "today"
            else:
                m["status"] = "idle"
        order = {"active": 0, "today": 1, "idle": 2}
        cards = sorted(members.values(), key=lambda m: (order[m["status"]], -(_parse_iso(m["last_at"]).timestamp()
                                                                              if m["last_at"] else 0), m["name"]))
        total_slack = sum(m["slack_count"] for m in cards)
        total_dash = sum(m["dashboard_count"] for m in cards)
        return {"members": cards, "timeline": [mask(r) for r in logs[:40]],
                "days": [d.isoformat() for d in spark_days],
                "counts": {s: sum(1 for m in cards if m["status"] == s) for s in order},
                "source_counts": {"slack": total_slack, "dashboard": total_dash}}

    # ================================================================ 미팅 / 마일스톤
    @staticmethod
    def _item_out(r: dict[str, Any]) -> dict[str, Any]:
        try:
            attendees = json.loads(r.get("attendees_json") or "[]")
        except json.JSONDecodeError:
            attendees = []
        out = {k: v for k, v in r.items() if k != "attendees_json"}
        out["attendees"] = attendees
        return out

    def get_item(self, item_id: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM milestones_and_meetings WHERE id = ?", (item_id,))
        return self._item_out(r) if r else None

    def upsert_item(self, *, item_type: str, title: str, project_id: str = "", item_id: Optional[str] = None,
                    owner_discipline: Optional[str] = None, attendees: Optional[list[str]] = None,
                    due_date: Optional[str] = None, status: Optional[str] = None,
                    agenda_or_notes: Optional[str] = None, source: Optional[str] = None,
                    actor: str = "", owner_email: Optional[str] = None) -> dict[str, Any]:
        """actor: 등록 · 수정한 사람 이메일(웹 로그인). AI · MCP 자동 등록은 빈 값이고 source 로 구분한다."""
        if item_type not in ITEM_TYPES:
            raise ValueError(f"item_type 은 {ITEM_TYPES} 중 하나입니다.")
        title = (title or "").strip()
        cur = self.get_item(item_id) if item_id else None
        if cur is None and not title:
            raise ValueError("제목이 필요합니다.")
        if cur is None and item_id is None:
            # 같은 과제·같은 제목의 열린 항목이 있으면 새로 만들지 않고 갱신 (AI 자동 감지 중복 방지)
            dup = self._one("SELECT id FROM milestones_and_meetings WHERE item_type = ? AND project_id = ? AND title = ? "
                            "AND status IN ('open', 'in_progress')", (item_type, project_id, title))
            if dup:
                cur = self.get_item(dup["id"])
        if status is not None and status not in ITEM_STATUSES:
            raise ValueError(f"status 는 {ITEM_STATUSES} 중 하나입니다.")
        if source is not None and source not in ITEM_SOURCES:
            source = "manual"
        due = normalize_due_date(due_date) if due_date is not None else None
        base = cur or {"id": item_id or f"{item_type[:2]}_{uuid.uuid4().hex[:10]}", "item_type": item_type,
                       "project_id": project_id, "title": title, "owner_discipline": "", "attendees": [],
                       "due_date": "", "status": "open", "agenda_or_notes": "", "source": source or "manual",
                       "created_at": now_iso(), **{c: "" for c in ITEM_AUTHOR_COLUMNS}}
        actor = (actor or "").strip().lower()
        stamp = now_iso()
        notes = agenda_or_notes if agenda_or_notes is not None else base["agenda_or_notes"]
        notes_changed = (notes or "") != (base.get("agenda_or_notes") or "") and bool((notes or "").strip())
        row = {
            "id": base["id"], "item_type": item_type, "project_id": project_id or base["project_id"],
            "title": title or base["title"],
            "owner_discipline": owner_discipline if owner_discipline is not None else base["owner_discipline"],
            "attendees_json": json.dumps(attendees if attendees is not None else base["attendees"], ensure_ascii=False),
            "due_date": due if due is not None else base["due_date"],
            "status": status or base["status"],
            "agenda_or_notes": agenda_or_notes if agenda_or_notes is not None else base["agenda_or_notes"],
            "source": source or base["source"], "created_at": base["created_at"],
            "owner_email": (owner_email.strip().lower() if owner_email is not None else base.get("owner_email", "")) or "",
            "created_by": base.get("created_by", "") if cur else actor,
            "updated_by": actor if cur else base.get("updated_by", ""),
            "updated_at": stamp if cur else base.get("updated_at", ""),
            "notes_by": actor if notes_changed else base.get("notes_by", ""),
            "notes_at": stamp if notes_changed else base.get("notes_at", ""),
        }
        self._exec(
            "INSERT INTO milestones_and_meetings(id, item_type, project_id, title, owner_discipline, attendees_json, "
            "due_date, status, agenda_or_notes, source, created_at, owner_email, created_by, updated_by, updated_at, "
            "notes_by, notes_at) VALUES (:id, :item_type, :project_id, :title, "
            ":owner_discipline, :attendees_json, :due_date, :status, :agenda_or_notes, :source, :created_at, "
            ":owner_email, :created_by, :updated_by, :updated_at, :notes_by, :notes_at) "
            "ON CONFLICT(id) DO UPDATE SET project_id=excluded.project_id, title=excluded.title, "
            "owner_discipline=excluded.owner_discipline, attendees_json=excluded.attendees_json, "
            "due_date=excluded.due_date, status=excluded.status, agenda_or_notes=excluded.agenda_or_notes, "
            "source=excluded.source, owner_email=excluded.owner_email, updated_by=excluded.updated_by, "
            "updated_at=excluded.updated_at, notes_by=excluded.notes_by, notes_at=excluded.notes_at", row,
            ITEM.at(row["id"]))
        return self.get_item(row["id"])  # type: ignore[return-value]

    # ---------------------------------------------------------------- Platform 1.9.0 사람 표시 · 과제 담당자
    def people(self, emails: Iterable[str]) -> dict[str, str]:
        """이메일 → 표시 이름(없으면 이메일 앞부분). 달력 · 간트에서 담당자 · 작성자를 보여 줄 때 쓴다."""
        want = sorted({(e or "").strip().lower() for e in emails if e and "@" in e})
        out: dict[str, str] = {}
        for i in range(0, len(want), 200):
            chunk = want[i:i + 200]
            for r in self._rows(f"SELECT lower(email) AS email, display_name FROM users WHERE lower(email) IN "
                                f"({','.join('?' * len(chunk))})", chunk):
                out[r["email"]] = r["display_name"] or ""
        return {e: out.get(e) or e.split("@")[0] for e in want}

    def project_owners(self) -> dict[str, dict[str, Any]]:
        return {r["project_id"]: dict(r) for r in self._rows("SELECT * FROM project_owners", [])}

    def set_project_owner(self, project_id: str, owner_email: str, actor: str) -> dict[str, Any]:
        stamp = now_iso()
        self._exec("INSERT INTO project_owners(project_id, owner_email, owner_set_by, owner_set_at) VALUES (?,?,?,?) "
                   "ON CONFLICT(project_id) DO UPDATE SET owner_email=excluded.owner_email, "
                   "owner_set_by=excluded.owner_set_by, owner_set_at=excluded.owner_set_at",
                   (project_id, (owner_email or "").strip().lower(), (actor or "").lower(), stamp), OWNER.at(project_id))
        return self._one("SELECT * FROM project_owners WHERE project_id=?", (project_id,)) or {}

    def delete_item(self, item_id: str) -> bool:
        return self._exec("DELETE FROM milestones_and_meetings WHERE id = ?", (item_id,), ITEM.at(item_id)) > 0

    def list_items(self, *, project_id: Optional[str] = None, item_type: Optional[str] = None,
                   statuses: Optional[Iterable[str]] = None, limit: int = 200) -> list[dict[str, Any]]:
        sql = "SELECT * FROM milestones_and_meetings WHERE 1=1"
        args: list[Any] = []
        if project_id:
            sql += " AND project_id = ?"
            args.append(project_id)
        if item_type:
            sql += " AND item_type = ?"
            args.append(item_type)
        st = list(statuses or [])
        if st:
            sql += f" AND status IN ({','.join('?' * len(st))})"
            args += st
        sql += " ORDER BY CASE WHEN due_date = '' THEN 1 ELSE 0 END, due_date, created_at DESC LIMIT ?"
        args.append(limit)
        return [self._item_out(r) for r in self._rows(sql, args)]

    # ================================================================ RAG 카탈로그
    def upsert_rag_doc(self, *, tier: str, project_id: str, domain: str, source_file: str, chunk_count: int,
                       status: Optional[str] = None, category: Optional[str] = None,
                       is_test: Optional[bool] = None) -> dict[str, Any]:
        from .blackboard import is_test_source
        from .db_utils import is_test_env

        doc_id = rag_doc_id(tier, project_id, domain, source_file)
        cur = self.get_rag_doc(doc_id)
        if is_test is None:  # v0.62: rf-demo.* · 테스트 과제 문서 · RD_AX_ENV=test 면 테스트 문서
            is_test = bool(cur and cur.get("is_test")) or is_test_source(source_file, project_id) or is_test_env()
        row = {"doc_id": doc_id, "tier": tier, "project_id": project_id, "domain": domain or "general",
               "source_file": source_file,
               "category": category or (cur["category"] if cur else infer_rag_category(source_file, tier, domain)),
               "status": status or (cur["status"] if cur else "active"), "chunk_count": int(chunk_count),
               "hit_count": cur["hit_count"] if cur else 0, "updated_at": now_iso(), "is_test": int(bool(is_test))}
        self._exec(
            "INSERT INTO rag_catalog(doc_id, tier, category, project_id, domain, source_file, status, chunk_count, "
            "hit_count, updated_at, is_test) VALUES (:doc_id, :tier, :category, :project_id, :domain, :source_file, "
            ":status, :chunk_count, :hit_count, :updated_at, :is_test) ON CONFLICT(doc_id) DO UPDATE SET "
            "category=excluded.category, status=excluded.status, chunk_count=excluded.chunk_count, "
            "updated_at=excluded.updated_at, is_test=excluded.is_test", row)
        row["is_test"] = bool(row["is_test"])
        return row

    def test_doc_ids(self) -> set[str]:
        """v0.62: is_test=1 인 RAG 문서 doc_id (search_knowledge 이중 필터용)."""
        return {r["doc_id"] for r in self._rows("SELECT doc_id FROM rag_catalog WHERE is_test = 1")}

    def set_rag_test_flag(self, doc_id: str, is_test: bool) -> None:
        self._exec("UPDATE rag_catalog SET is_test = ?, updated_at = ? WHERE doc_id = ?",
                   (int(bool(is_test)), now_iso(), doc_id))

    def get_rag_doc(self, doc_id: str) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM rag_catalog WHERE doc_id = ?", (doc_id,))

    def list_rag_docs(self, *, tier: Optional[str] = None, category: Optional[str] = None,
                      status: Optional[str] = None, include_test: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM rag_catalog WHERE 1=1"
        args: list[Any] = []
        if not include_test:  # v0.62
            sql += " AND is_test = 0"
        for col, val in (("tier", tier), ("category", category), ("status", status)):
            if val:
                sql += f" AND {col} = ?"
                args.append(val)
        sql += " ORDER BY tier, category, source_file"
        return self._rows(sql, args)

    def set_rag_status(self, doc_id: str, status: str) -> None:
        self._exec("UPDATE rag_catalog SET status = ?, updated_at = ? WHERE doc_id = ?", (status, now_iso(), doc_id),
                   RAG_DOC.at(doc_id))

    def set_rag_category(self, doc_id: str, category: str) -> Optional[dict[str, Any]]:
        if category not in RAG_CATEGORIES:
            raise ValueError(f"category 는 {RAG_CATEGORIES} 중 하나입니다.")
        self._exec("UPDATE rag_catalog SET category = ?, updated_at = ? WHERE doc_id = ?", (category, now_iso(), doc_id),
                   RAG_DOC.at(doc_id))
        return self.get_rag_doc(doc_id)

    @retry_locked
    def record_rag_edit(self, doc_id: str, before: str, after: str) -> None:
        """문서 본문은 벡터 저장소에 있다. 고친 앞뒤 값만 이력에 남긴다."""
        with self._lock, self._conn:
            RAG_DOC.note(self._conn, doc_id, "본문 수정", changes=[change_log.change("본문", before, after, "long")])

    def delete_rag_doc(self, doc_id: str) -> bool:
        return self._exec("DELETE FROM rag_catalog WHERE doc_id = ?", (doc_id,), RAG_DOC.at(doc_id)) > 0

    @retry_locked
    def delete_rag_docs_matching(self, source_file: str, tier: Optional[str] = None,
                                 project_id: Optional[str] = None) -> int:
        where = "source_file = ?"
        args: list[Any] = [source_file]
        if tier:
            where += " AND tier = ?"
            args.append(tier)
        if project_id:
            where += " AND project_id = ?"
            args.append(project_id)
        with self._lock:
            ids = [r["doc_id"] for r in self._rows(f"SELECT doc_id FROM rag_catalog WHERE {where}", args)]
            with self._conn, tracking(self._conn, *(RAG_DOC.at(i) for i in ids)):
                return self._conn.execute(f"DELETE FROM rag_catalog WHERE {where}", args).rowcount

    @retry_locked
    def add_rag_hits(self, doc_ids: Iterable[str]) -> None:
        ids = list(doc_ids)
        if not ids:
            return
        with self._lock, self._conn:
            self._conn.executemany("UPDATE rag_catalog SET hit_count = hit_count + 1 WHERE doc_id = ?",
                                   [(d,) for d in ids])

    def rag_stats(self, include_test: bool = True) -> dict[str, Any]:
        """tier × category 별 문서 수 · 청크 수 · 격리 수 · 히트 수. (v0.62: include_test=False 면 테스트 문서 제외)"""
        where = "" if include_test else "WHERE is_test = 0 "
        rows = self._rows(
            "SELECT tier, category, COUNT(*) AS docs, SUM(chunk_count) AS chunks, "
            "SUM(CASE WHEN status = 'quarantined' THEN 1 ELSE 0 END) AS quarantined, SUM(hit_count) AS hits "
            f"FROM rag_catalog {where}GROUP BY tier, category ORDER BY tier, category")
        cells = [{**r, "chunks": r["chunks"] or 0, "hits": r["hits"] or 0,
                  "category_label": RAG_CATEGORY_LABELS.get(r["category"], r["category"])} for r in rows]
        tiers: dict[str, dict[str, int]] = {}
        for c in cells:
            t = tiers.setdefault(c["tier"], {"docs": 0, "chunks": 0, "quarantined": 0, "hits": 0})
            for k in ("docs", "chunks", "quarantined", "hits"):
                t[k] += c[k]
        total = {k: sum(t[k] for t in tiers.values()) for k in ("docs", "chunks", "quarantined", "hits")}
        hidden = 0
        if not include_test:
            hidden = (self._one("SELECT COUNT(*) AS n FROM rag_catalog WHERE is_test = 1") or {}).get("n", 0)
        return {"cells": cells, "tiers": tiers, "total": total, "categories": RAG_CATEGORY_LABELS,
                "include_test": include_test, "hidden_test_docs": hidden}

    # ================================================================ 과제 비공개
    def private_projects(self) -> set[str]:
        return {r["project_id"] for r in self._rows("SELECT project_id FROM project_flags WHERE is_private = 1")}

    def set_project_private(self, project_id: str, is_private: bool) -> None:
        self._exec("INSERT INTO project_flags(project_id, is_private, updated_at) VALUES (?, ?, ?) "
                   "ON CONFLICT(project_id) DO UPDATE SET is_private=excluded.is_private, updated_at=excluded.updated_at",
                   (project_id, 1 if is_private else 0, now_iso()), PRIVACY.at(project_id))

    # ================================================================ 산출물 분류
    def artifact_meta(self, project_id: Optional[str] = None) -> dict[str, dict[str, str]]:
        sql = "SELECT artifact_id, artifact_type, sub_category, visibility FROM artifacts"
        args: list[Any] = []
        if project_id:
            sql += " WHERE project_id = ?"
            args.append(project_id)
        return {r["artifact_id"]: {"sub_category": effective_sub_category(r["artifact_type"], r["sub_category"]),
                                   "visibility": r["visibility"] or "team"} for r in self._rows(sql, args)}

    def set_artifact_meta(self, artifact_id: str, *, sub_category: Optional[str] = None,
                          visibility: Optional[str] = None) -> bool:
        if visibility is not None and visibility not in VISIBILITIES:
            raise ValueError(f"visibility 는 {VISIBILITIES} 중 하나입니다.")
        sets, args = [], []
        if sub_category is not None:
            sets.append("sub_category = ?")
            args.append(re.sub(r"[^\w\-]", "_", sub_category.strip().lower())[:40])
        if visibility is not None:
            sets.append("visibility = ?")
            args.append(visibility)
        if not sets:
            return False
        args.append(artifact_id)
        return self._exec(f"UPDATE artifacts SET {', '.join(sets)} WHERE artifact_id = ?", args,
                          ARTIFACT.at(artifact_id)) > 0

    # ================================================================ 공유 링크
    def create_share(self, row: dict[str, Any]) -> dict[str, Any]:
        row = {"created_at": now_iso(), "revoked": 0, "md_path": "", "project_id": "", "created_by": "",
               "removed_lines": 0, **row}
        row["artifact_ids"] = json.dumps(row.get("artifact_ids") or [], ensure_ascii=False)
        self._exec("INSERT INTO share_links(token, title, artifact_ids, project_id, html_path, md_path, created_by, "
                   "removed_lines, expires_at, revoked, created_at) VALUES (:token, :title, :artifact_ids, :project_id, "
                   ":html_path, :md_path, :created_by, :removed_lines, :expires_at, :revoked, :created_at)", row,
                   SHARE.at(row["token"]))
        return self.get_share(row["token"])  # type: ignore[return-value]

    def get_share(self, token: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM share_links WHERE token = ?", (token,))
        if not r:
            return None
        r["artifact_ids"] = json.loads(r["artifact_ids"] or "[]")
        exp = _parse_iso(r["expires_at"])
        r["expired"] = bool(exp and exp < datetime.now(timezone.utc))
        r["revoked"] = bool(r["revoked"])
        return r

    def list_shares(self) -> list[dict[str, Any]]:
        return [self.get_share(r["token"]) for r in  # type: ignore[misc]
                self._rows("SELECT token FROM share_links ORDER BY created_at DESC LIMIT 100")]

    def revoke_share(self, token: str) -> bool:
        return self._exec("UPDATE share_links SET revoked = 1 WHERE token = ?", (token,), SHARE.at(token, verb="회수")) > 0


# ---------------------------------------------------------------- 날짜
_DUE_PATTERNS = [
    (re.compile(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})$"), "ymd"),
    (re.compile(r"^(\d{1,2})[-./](\d{1,2})$"), "md"),
    (re.compile(r"^(\d{1,2})\s*월\s*(\d{1,2})\s*일?$"), "md"),
    (re.compile(r"^[dD]\s*-\s*(\d{1,3})$"), "dminus"),
]


def normalize_due_date(value: Optional[str], today: Optional[date] = None) -> str:
    """'2026-12-15', '12/15', '12월 15일', 'D-3', '' → 'YYYY-MM-DD' 또는 ''."""
    v = (value or "").strip()
    if not v:
        return ""
    today = today or datetime.now().date()
    for pat, kind in _DUE_PATTERNS:
        m = pat.match(v)
        if not m:
            continue
        try:
            if kind == "ymd":
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
            if kind == "md":
                d = date(today.year, int(m.group(1)), int(m.group(2)))
                if d < today - timedelta(days=60):  # 연말에 1월 날짜를 쓰면 내년
                    d = date(today.year + 1, d.month, d.day)
                return d.isoformat()
            return (today + timedelta(days=int(m.group(1)))).isoformat()
        except ValueError:
            return ""
    if v in ("오늘",):
        return today.isoformat()
    if v in ("내일",):
        return (today + timedelta(days=1)).isoformat()
    if v in ("이번주", "이번 주"):
        return (today + timedelta(days=(4 - today.weekday()) % 7)).isoformat()
    return ""


# Slack 메시지에서 작은 할 일 추출: "TODO: Eval-Kit 발주 ~12/15", "[ ] 1차 온도 측정 (D-3)", "할 일: ..."
_TODO_LINE = re.compile(r"^\s*(?:[-*•]\s*)?(?:\[\s?\]|☐|TODO\s*[:：]|할\s*일\s*[:：]|마일스톤\s*[:：]|AI\s*[:：])\s*(.+)$",
                        re.I | re.M)
_DUE_IN_TEXT = re.compile(r"(?:~|까지|due\s*[:：]?|마감\s*[:：]?|\()\s*(\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}[-./]\d{1,2}|"
                          r"\d{1,2}\s*월\s*\d{1,2}\s*일|[dD]\s*-\s*\d{1,3})\)?", re.I)
_DUE_BARE = re.compile(r"(\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일|[dD]\s*-\s*\d{1,3})\s*(?:까지)?")


def extract_micro_milestones(text: str) -> list[dict[str, str]]:
    """Slack 메시지에서 작은 마일스톤 후보를 뽑는다 (LLM 호출 없음)."""
    out = []
    for m in _TODO_LINE.finditer(text or ""):
        line = m.group(1).strip()
        due = ""
        dm = _DUE_IN_TEXT.search(line) or _DUE_BARE.search(line)
        if dm:
            due = normalize_due_date(re.sub(r"\s+", "", dm.group(1)))
            line = (line[:dm.start()] + line[dm.end():]).strip(" -~,()")
        title = re.sub(r"\s+", " ", line).strip()[:120]
        if len(title) >= 2:
            out.append({"title": title, "due_date": due})
    return out[:10]
