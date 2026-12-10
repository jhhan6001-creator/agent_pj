"""필요 미팅 & 작은 마일스톤 MCP 서버 (명세서 v0.6 5.3, HTTP 포트 8007, v0.61).

- register_needed_meeting(...)  : 직군 간 충돌·Go/No-Go 판단이 필요할 때 대시보드에 '필요 미팅' 등록
- upsert_micro_milestone(...)   : Eval-Kit 발주, 1차 온도 측정 같은 작은 할 일 등록/완료 처리
- list_meetings_and_milestones  : 과제별 목록
- set_item_status               : open | in_progress | done | dismissed

엔진은 리뷰 에스컬레이션이 나면 자동으로 필요 미팅을 등록하고(source=ai_detected),
Slack 메시지의 'TODO:' / '[ ]' / '할 일:' 줄은 작은 마일스톤으로 등록한다(source=slack_extracted).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Settings, load_settings  # noqa: E402
from core.mcp_response import guarded_sync  # noqa: E402
from core.ops_store import DISCIPLINES, OpsStore  # noqa: E402

# 에이전트 → 직군 (자동 감지 미팅의 참석 직군 태그)
AGENT_DISCIPLINE = {"researcher": "planner", "strategist": "planner", "planner": "planner", "hw_eng": "hw",
                    "fw_eng": "fw", "me_eng": "me", "pmo_wbs": "planner", "ppt_builder": "planner"}


class MeetingMilestoneService:
    def __init__(self, settings: Settings, ops: Optional[OpsStore] = None):
        self.settings = settings
        settings.ensure_dirs()
        self.ops = ops or OpsStore(settings.db_path)

    def register_needed_meeting(self, project_id: str, title: str, attendees: Optional[list[str]] = None,
                                agenda: str = "", source: str = "ai_detected", due_date: str = "") -> dict[str, Any]:
        att = [a.strip().lower() for a in (attendees or []) if a and a.strip()]
        return self.ops.upsert_item(item_type="meeting", project_id=project_id, title=title, attendees=att,
                                    agenda_or_notes=agenda, source=source, due_date=due_date,
                                    owner_discipline="lead")

    def upsert_micro_milestone(self, project_id: str, title: str, owner_discipline: str = "", due_date: str = "",
                               status: str = "open", milestone_id: str = "",
                               source: str = "manual", notes: Optional[str] = None) -> dict[str, Any]:
        owner = owner_discipline.strip().lower() if owner_discipline else ""
        if owner and owner not in DISCIPLINES:
            owner = ""
        return self.ops.upsert_item(item_type="milestone", item_id=milestone_id or None, project_id=project_id,
                                    title=title, owner_discipline=owner or None, due_date=due_date or None,
                                    status=status or None, source=source, agenda_or_notes=notes)

    def list_meetings_and_milestones(self, project_id: str = "", include_done: bool = False) -> dict[str, Any]:
        statuses = None if include_done else ("open", "in_progress")
        return {"meetings": self.ops.list_items(project_id=project_id or None, item_type="meeting", statuses=statuses),
                "milestones": self.ops.list_items(project_id=project_id or None, item_type="milestone",
                                                  statuses=statuses)}

    def set_item_status(self, item_id: str, status: str) -> dict[str, Any]:
        cur = self.ops.get_item(item_id)
        if cur is None:
            raise ValueError(f"항목을 찾을 수 없습니다: {item_id}")
        return self.ops.upsert_item(item_type=cur["item_type"], item_id=item_id, title=cur["title"],
                                    project_id=cur["project_id"], status=status)

    def meeting_from_escalation(self, project_id: str, escalations: list[dict[str, Any]],
                                display_names: Optional[dict[str, str]] = None) -> Optional[dict[str, Any]]:
        """리뷰 에스컬레이션 → '필요 미팅' 카드 (참석 직군 + 핵심 쟁점 3줄)."""
        if not escalations:
            return None
        names = display_names or {}
        disciplines = sorted({AGENT_DISCIPLINE.get(e.get("agent_id", ""), "planner") for e in escalations} | {"lead"})
        issues: list[str] = []
        for e in escalations:
            for i in e.get("issues", []):
                desc = (i.get("description") or "").strip()
                if desc:
                    issues.append(f"[{names.get(e.get('agent_id', ''), e.get('agent_id', ''))}] {desc}")
        who = ", ".join(names.get(e.get("agent_id", ""), e.get("agent_id", "")) for e in escalations)
        agenda = "\n".join(f"- {x[:160]}" for x in issues[:3]) or "- 리뷰 2회 이상 반려: 기술 트레이드오프 판단 필요"
        return self.register_needed_meeting(project_id, f"리뷰 에스컬레이션 판단: {who}"[:120], disciplines, agenda,
                                            source="ai_detected")


_service: Optional[MeetingMilestoneService] = None


def get_service() -> MeetingMilestoneService:
    global _service
    if _service is None:
        _service = MeetingMilestoneService(load_settings())
    return _service


def set_service(service: Optional[MeetingMilestoneService]) -> None:
    global _service
    _service = service


def build_inprocess_service(settings: Settings, llm: Any = None) -> MeetingMilestoneService:
    return MeetingMilestoneService(settings)


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-meeting-milestone")

    @mcp.tool
    def register_needed_meeting(project_id: str, title: str, attendees: list[str], agenda: str,
                                source: str = "ai_detected") -> dict:
        """직군 간 스펙 충돌이나 Go/No-Go 판단이 필요할 때 대시보드에 '필요 미팅'을 등록한다.
        attendees: 참석 직군 (lead | planner | hw | fw | me). agenda: 핵심 쟁점 (줄바꿈으로 3줄 권장).
        같은 과제·같은 제목의 열린 미팅이 있으면 새로 만들지 않고 내용을 갱신한다."""
        return get_service().register_needed_meeting(project_id, title, attendees, agenda, source)

    @mcp.tool
    def upsert_micro_milestone(project_id: str, title: str, owner_discipline: str = "", due_date: str = "",
                               status: str = "open", milestone_id: str = "") -> dict:
        """작은 마일스톤(예: Eval-Kit 발주, 1차 온도 측정)을 등록하거나 상태를 바꾼다.
        due_date: 2026-12-15 / 12/15 / 12월 15일 / D-3. status: open | in_progress | done | dismissed.
        milestone_id 를 주면 그 항목을 수정한다."""
        return get_service().upsert_micro_milestone(project_id, title, owner_discipline, due_date, status, milestone_id)

    @mcp.tool
    def list_meetings_and_milestones(project_id: str = "", include_done: bool = False) -> dict:
        """필요 미팅 · 작은 마일스톤 목록 (project_id 를 비우면 전체). v0.62 Envelope:
        {"ok", "count", "items": [미팅+마일스톤], "meetings": [...], "milestones": [...], "filters", "message"}"""
        filters = {"project_id": project_id, "include_done": include_done}
        holder: dict = {}

        def run() -> list:
            holder.update(get_service().list_meetings_and_milestones(project_id, include_done))
            return holder["meetings"] + holder["milestones"]

        env = guarded_sync("MEETING_STORE_UNAVAILABLE", filters, run)
        env["meetings"] = holder.get("meetings", [])
        env["milestones"] = holder.get("milestones", [])
        return env

    @mcp.tool
    def set_item_status(item_id: str, status: str) -> dict:
        """미팅/마일스톤 상태 변경: open | in_progress | done | dismissed."""
        return get_service().set_item_status(item_id, status)

    return mcp


mcp = build_server()


if __name__ == "__main__":
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8007)
