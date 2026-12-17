"""Engine 3.4.0 · 프로젝트 PM 지정 · @멘션 협업 요청(수락/조율 → 일정·할 일 자동 등록) · 과제 입력물(회로도·기구·도면·논문) 통합 관리."""
from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

log = logging.getLogger("rdax.collab")

INPUT_CATEGORIES = {
    "circuit": "회로도 · BOM",
    "mechanical": "기구물 · 사진",
    "drawing": "설계도 · CAD · 스펙",
    "paper": "논문 · 특허 · 근거",
    "test_data": "시험 · 측정 데이터",
    "other": "기타 참고 자료",
}

COLLAB_STATUS_LABELS = {
    "pending": "수락 대기",
    "discussing": "의견 조율 중",
    "accepted": "수락됨 (일정 등록)",
    "declined": "거절됨",
    "done": "완료",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_filename(name: str) -> str:
    base = Path(name or "file").name
    cleaned = re.sub(r"[^0-9A-Za-z가-힣._ -]+", "_", base).strip()
    return (cleaned[:120] or "upload.bin")


class CollabAndInputsStore:
    """프로젝트 PM · @멘션 협업 요청 수락 루프 · 과제 입력물 업로드 통합 저장소."""

    def __init__(self, engine: Any):
        self.engine = engine
        self.db_path = Path(engine.settings.db_path)
        self.workspace_dir = Path(engine.settings.workspace_dir)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS project_pms (
                    project_id TEXT PRIMARY KEY,
                    pm_email TEXT NOT NULL DEFAULT '',
                    pm_name TEXT NOT NULL DEFAULT '',
                    assigned_by TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS collab_requests (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    stage_id TEXT NOT NULL DEFAULT '',
                    requester_email TEXT NOT NULL,
                    requester_name TEXT NOT NULL DEFAULT '',
                    assignee_email TEXT NOT NULL,
                    assignee_name TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    due_date TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    responses_json TEXT NOT NULL DEFAULT '[]',
                    linked_milestone_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_collab_proj ON collab_requests(project_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_collab_assignee ON collab_requests(assignee_email, status);

                CREATE TABLE IF NOT EXISTS project_inputs (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'other',
                    original_name TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    url_path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    memo TEXT NOT NULL DEFAULT '',
                    uploaded_by TEXT NOT NULL DEFAULT '',
                    uploaded_by_name TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_proj_inputs_pid ON project_inputs(project_id, created_at DESC);
            """)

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
    def _exec(self, sql: str, args: Any = ()) -> int:
        params = args if isinstance(args, dict) else tuple(args)
        with self._lock, self._conn:
            return self._conn.execute(sql, params).rowcount

    # ------------------------------------------------------------------ 1. 프로젝트 PM 지정
    def get_pm(self, project_id: str) -> dict[str, Any]:
        row = self._one("SELECT * FROM project_pms WHERE project_id=?", (project_id,))
        if not row:
            return {"project_id": project_id, "pm_email": "", "pm_name": "", "assigned_by": "", "updated_at": ""}
        return row

    def set_pm(self, project_id: str, pm_email: str, *, assigned_by: str = "") -> dict[str, Any]:
        em = (pm_email or "").strip().lower()
        name = ""
        if em:
            u = self.engine.ops.get_user(em)
            name = (u or {}).get("display_name") or em.split("@")[0]
        now = now_iso()
        self._exec(
            "INSERT INTO project_pms(project_id, pm_email, pm_name, assigned_by, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(project_id) DO UPDATE SET pm_email=excluded.pm_email, pm_name=excluded.pm_name, "
            "assigned_by=excluded.assigned_by, updated_at=excluded.updated_at",
            (project_id, em, name, (assigned_by or "").strip().lower(), now),
        )
        return self.get_pm(project_id)

    def all_pms(self) -> dict[str, dict[str, Any]]:
        return {r["project_id"]: r for r in self._rows("SELECT * FROM project_pms")}

    # ------------------------------------------------------------------ 2. @멘션 협업 요청 · 수락/조율 루프
    def _hydrate_collab(self, row: dict[str, Any]) -> dict[str, Any]:
        try:
            responses = json.loads(row.get("responses_json") or "[]")
        except ValueError:
            responses = []
        proj_name = row["project_id"]
        try:
            p = self.engine.bb.get_project(row["project_id"])
            proj_name = p.project_name or proj_name
        except Exception:  # noqa: BLE001
            pass
        return {
            **row,
            "project_name": proj_name,
            "status_label": COLLAB_STATUS_LABELS.get(row["status"], row["status"]),
            "responses": responses if isinstance(responses, list) else [],
        }

    def list_collabs(
        self,
        *,
        project_id: str = "",
        assignee_email: str = "",
        requester_email: str = "",
        include_closed: bool = True,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        args: list[Any] = []
        if project_id:
            where.append("project_id=?")
            args.append(project_id)
        if assignee_email:
            where.append("lower(assignee_email)=lower(?)")
            args.append(assignee_email.strip())
        if requester_email:
            where.append("lower(requester_email)=lower(?)")
            args.append(requester_email.strip())
        if not include_closed:
            where.append("status IN ('pending', 'discussing', 'accepted')")
        sql = "SELECT * FROM collab_requests"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'discussing' THEN 1 WHEN 'accepted' THEN 2 ELSE 3 END, updated_at DESC LIMIT ?"
        args.append(max(1, min(limit, 100)))
        return [self._hydrate_collab(r) for r in self._rows(sql, args)]

    def get_collab(self, req_id: str) -> Optional[dict[str, Any]]:
        row = self._one("SELECT * FROM collab_requests WHERE id=?", (req_id,))
        return self._hydrate_collab(row) if row else None

    def _resolve_assignee(self, assignee_email: str, raw_text: str) -> tuple[str, str]:
        em = (assignee_email or "").strip().lower()
        users = self.engine.ops.list_users()
        if em:
            u = next((x for x in users if (x.get("email") or "").lower() == em), None)
            return em, (u or {}).get("display_name") or em.split("@")[0]
        # @이름 멘션 자동 파싱
        for m in re.finditer(r"@([가-힣A-Za-z0-9._-]+)", raw_text or ""):
            token = m.group(1).strip().lower()
            for u in users:
                u_em = (u.get("email") or "").lower()
                u_nm = (u.get("display_name") or "").lower()
                if token and (token == u_nm or token in u_nm or u_em.startswith(token)):
                    return u_em, u.get("display_name") or u_em.split("@")[0]
        return "", ""

    def create_collab(
        self,
        *,
        project_id: str,
        requester_email: str,
        requester_name: str = "",
        assignee_email: str = "",
        title: str,
        description: str = "",
        due_date: str = "",
        stage_id: str = "",
    ) -> dict[str, Any]:
        req_em = (requester_email or "local").strip().lower()
        req_nm = requester_name.strip() or (self.engine.ops.get_user(req_em) or {}).get("display_name") or req_em.split("@")[0]
        asg_em, asg_nm = self._resolve_assignee(assignee_email, f"{title} {description}")
        if not asg_em:
            raise ValueError("협조 요청을 받을 팀원을 선택하거나 '@이름'으로 멘션해 주세요.")
        clean_title = (title or "").strip()[:160]
        if not clean_title:
            raise ValueError("협조 요청 제목을 입력해 주세요.")
        rid = f"col_{uuid.uuid4().hex[:10]}"
        now = now_iso()
        self._exec(
            "INSERT INTO collab_requests(id, project_id, stage_id, requester_email, requester_name, "
            "assignee_email, assignee_name, title, description, due_date, status, responses_json, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', '[]', ?, ?)",
            (rid, project_id, stage_id, req_em, req_nm, asg_em, asg_nm, clean_title, (description or "").strip()[:1500],
             (due_date or "").strip()[:10], now, now),
        )
        return self.get_collab(rid)  # type: ignore[return-value]

    def respond_collab(
        self,
        req_id: str,
        *,
        actor_email: str,
        actor_name: str = "",
        action: str,  # accept | discuss | decline | done
        note: str = "",
        proposed_due_date: str = "",
    ) -> dict[str, Any]:
        cur = self._one("SELECT * FROM collab_requests WHERE id=?", (req_id,))
        if not cur:
            raise LookupError("협조 요청을 찾을 수 없습니다.")
        act = action.strip().lower()
        if act not in ("accept", "discuss", "decline", "done"):
            raise ValueError("action은 accept, discuss, decline, done 중 하나여야 합니다.")
        now = now_iso()
        try:
            responses = json.loads(cur.get("responses_json") or "[]")
        except ValueError:
            responses = []
        actor_em = (actor_email or "local").strip().lower()
        actor_nm = actor_name.strip() or (self.engine.ops.get_user(actor_em) or {}).get("display_name") or actor_em.split("@")[0]
        responses.append({
            "id": f"cr_{uuid.uuid4().hex[:8]}",
            "actor_email": actor_em,
            "actor_name": actor_nm,
            "action": act,
            "note": (note or "").strip()[:800],
            "proposed_due_date": (proposed_due_date or "").strip()[:10],
            "created_at": now,
        })
        new_status = {"accept": "accepted", "discuss": "discussing", "decline": "declined", "done": "done"}[act]
        new_due = (proposed_due_date or "").strip()[:10] or cur["due_date"]
        linked_mid = cur["linked_milestone_id"]

        # 수락 확정 시 자동으로 일정(milestones_and_meetings)에 등록 → 달력 & 내 업무 데스크 자동 연동!
        if act == "accept" and not linked_mid:
            try:
                u = self.engine.ops.get_user(cur["assignee_email"])
                disc = (u or {}).get("discipline") or ""
                ms = self.engine.ops.upsert_item(
                    project_id=cur["project_id"],
                    item_type="milestone",
                    title=f"[협업] {cur['title']}",
                    due_date=new_due,
                    status="in_progress",
                    owner_discipline=disc,
                    owner_email=cur["assignee_email"],
                    agenda_or_notes=f"PM/요청자: {cur['requester_name']} · {cur['description'][:180]}",
                    source="collab_accept",
                )
                linked_mid = str(ms.get("id") or "")
            except Exception:  # noqa: BLE001
                log.debug("협업 수락 마일스톤 자동 등록 실패", exc_info=True)
        elif act == "done" and linked_mid:
            try:
                self.engine.ops.set_item_status(linked_mid, "done")
            except Exception:  # noqa: BLE001
                pass

        self._exec(
            "UPDATE collab_requests SET status=?, due_date=?, responses_json=?, linked_milestone_id=?, updated_at=? WHERE id=?",
            (new_status, new_due, json.dumps(responses, ensure_ascii=False), linked_mid, now, req_id),
        )
        return self.get_collab(req_id)  # type: ignore[return-value]

    # ------------------------------------------------------------------ 3. 과제 입력물(회로도·기구·도면·논문) 통합 관리
    def inputs_dir(self, project_id: str) -> Path:
        d = self.workspace_dir / project_id / "inputs"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def list_inputs(self, project_id: str) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT * FROM project_inputs WHERE project_id=? ORDER BY created_at DESC LIMIT 200",
            (project_id,),
        )
        return [{**r, "category_label": INPUT_CATEGORIES.get(r["category"], "기타 참고 자료")} for r in rows]

    def add_input(
        self,
        *,
        project_id: str,
        original_name: str,
        content: bytes,
        category: str = "other",
        memo: str = "",
        uploaded_by: str = "",
        uploaded_by_name: str = "",
    ) -> dict[str, Any]:
        if not content:
            raise ValueError("비어 있는 파일은 올릴 수 없습니다.")
        if len(content) > 25 * 1024 * 1024:
            raise ValueError("파일 크기는 25MB 이하만 지원합니다.")
        cat = category if category in INPUT_CATEGORIES else "other"
        iid = f"inp_{uuid.uuid4().hex[:10]}"
        safe_name = _safe_filename(original_name)
        stored_name = f"{iid}_{safe_name}"
        dest = self.inputs_dir(project_id) / stored_name
        dest.write_bytes(content)
        url_path = f"/static/workspace/{project_id}/inputs/{stored_name}"
        now = now_iso()
        up_em = (uploaded_by or "").strip().lower()
        up_nm = uploaded_by_name.strip() or (self.engine.ops.get_user(up_em) or {}).get("display_name") or up_em.split("@")[0]
        self._exec(
            "INSERT INTO project_inputs(id, project_id, category, original_name, stored_path, url_path, "
            "size_bytes, memo, uploaded_by, uploaded_by_name, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (iid, project_id, cat, original_name[:200], str(dest), url_path, len(content),
             (memo or "").strip()[:600], up_em, up_nm, now),
        )
        # 과제 근거 매트릭스에도 팀 입력물로 자동 등록해 AI 에이전트가 참조하도록 연결
        try:
            self.engine.ax.add_evidences(
                project_id,
                [{
                    "sub_agent": "team_input",
                    "source_type": "internal_input",
                    "source_title": f"[{INPUT_CATEGORIES[cat]}] {original_name}",
                    "claim_summary": (memo or f"팀원({up_nm})이 업로드한 {INPUT_CATEGORIES[cat]} 자료: {original_name}")[:400],
                    "source_url": url_path,
                    "evidence_grade": "B",
                    "verified_by_sub_verifier": True,
                }],
            )
        except Exception:  # noqa: BLE001
            log.debug("입력물 근거 등록 생략", exc_info=True)
        row = self._one("SELECT * FROM project_inputs WHERE id=?", (iid,))
        return {**row, "category_label": INPUT_CATEGORIES.get(cat, "기타 참고 자료")}  # type: ignore[misc]

    def delete_input(self, project_id: str, input_id: str) -> bool:
        row = self._one("SELECT stored_path FROM project_inputs WHERE id=? AND project_id=?", (input_id, project_id))
        if not row:
            return False
        try:
            Path(row["stored_path"]).unlink(missing_ok=True)
        except OSError:
            pass
        return self._exec("DELETE FROM project_inputs WHERE id=? AND project_id=?", (input_id, project_id)) > 0
