"""Platform 4.28.0 · 변경 이력과 「지금 누가」 를 읽는 주소 (ADR 048).

기록은 저장소와 엔진이 남긴다(core/change_log.py). 여기서는 보는 사람의 권한에 맞게 걸러 보여 주기만 하고,
고치거나 지우는 주소는 두지 않는다.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from fastapi import HTTPException, Request

from .change_log import AREAS, VIAS

LIST_LIMIT = 40
# 이력 기능 전에는 한 줄 활동 요약만 남아 있다. Slack 대화 한 줄 한 줄은 이력이 아니므로 뺀다
OLD_ACTIONS = ("approve", "override", "command", "file_upload", "urgent_task", "milestone")


def install_change_routes(app: Any, engine: Any, *, ensure_visible: Callable, project_filter: Callable,
                          project_names: Callable[[], dict[str, str]], identity: Callable,
                          lead_only_ids: Callable) -> Callable[[Request, list[dict[str, Any]]], list[dict[str, Any]]]:
    log, ops = engine.changes, engine.ops

    def reader(request: Request, project_id: str = "") -> tuple[Any, list[str], Callable[[dict[str, Any]], bool]]:
        """(보는 사람, 가진 권한, 이 줄을 볼 수 있는지)."""
        ctx = ensure_visible(request, project_id)
        ok = project_filter(ctx)
        hidden = set() if ctx.can("view_lead_only_artifacts") else lead_only_ids(project_id or None)
        return (ctx, [key for key, on in ctx.permissions.items() if on],
                lambda r: ok(r["project_id"]) and not (r["entity"] == "artifact" and r["entity_id"] in hidden))

    def person(email: str, users: dict[str, dict[str, Any]]) -> dict[str, Any]:
        u = users.get(email) or {}
        return {"email": email, "name": u.get("display_name") or log.name_of(email),
                "role": u.get("role") or ("lead" if email in engine.settings.lead_emails else ""),
                "discipline": u.get("discipline") or ""}

    def team() -> dict[str, dict[str, Any]]:
        return {u["email"].lower(): u for u in ops.list_users()}

    def with_people(request: Request, projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """과제 목록에 담당 · 만든 사람 · 마지막 수정 · 지금 AI 에게 일을 시킨 사람을 붙인다. 기록이 없으면 None (추정하지 않는다)."""
        _ctx, allowed, visible = reader(request)
        users, made, last = team(), ops.project_owners(), log.last_by("project_id", allowed=allowed)
        owners = engine.collab.pm_emails()
        for p in projects:
            pid = p["project_id"]
            o, change = made.get(pid) or {}, last.get(pid)
            if change and not visible(change):  # 팀장 전용 산출물이 마지막이면 볼 수 있는 그 앞 줄
                change = next(iter(log.list(project_id=pid, limit=1, allowed=allowed, visible=visible)[0]), None)
            p.update(owner=person(owners[pid], users) if owners.get(pid) else None,
                     created_by=person(o["created_by"], users) if o.get("created_by") else None,
                     created_at=o.get("created_at", ""), last_change=change, busy_by=engine.busy_by(pid))
        return projects

    @app.get("/api/changes")
    async def list_changes(request: Request, project_id: str = "", entity: str = "", entity_id: str = "", actor: str = "",
                           area: str = "", before: int = 0, limit: int = LIST_LIMIT, auto: bool = False) -> dict[str, Any]:
        """변경 이력 (최신순). 과제 하나 · 항목 하나 · 팀 전체. actor: 이메일 또는 "ai"."""
        ctx, allowed, visible = reader(request, project_id)
        if not project_id and not (entity and entity_id) and not ctx.can("view_team_pulse"):
            raise HTTPException(403, "팀 전체 이력을 볼 권한이 없습니다.")
        rows, more = log.list(project_id=project_id, entity=entity, entity_id=entity_id, actor=actor, area=area,
                              before_id=before, limit=limit, allowed=allowed, auto=auto, visible=visible)
        names = project_names()
        out: dict[str, Any] = {"items": [{**r, "project_name": names.get(r["project_id"], "")} for r in rows], "next": more}
        if not before:
            users = team()
            out.update(people=[person(e, users) for e in log.people(project_id=project_id, allowed=allowed)],
                       areas=AREAS, vias=VIAS, started_at=log.started_at())
        return out

    @app.get("/api/changes/{change_id:int}")
    async def one_change(change_id: int, request: Request) -> dict[str, Any]:
        """한 줄의 전문 (목록에서는 긴 값을 잘라 보낸다)."""
        row = log.get(change_id)
        if row is None:
            raise HTTPException(404, "이력을 찾을 수 없습니다.")
        _ctx, allowed, visible = reader(request, row["project_id"])
        if (row["need"] and row["need"] not in allowed) or not visible(row):
            raise HTTPException(403, "이 이력을 볼 권한이 없습니다.")
        return {**row, "project_name": project_names().get(row["project_id"], "")}

    @app.get("/api/projects/{project_id}/changes/earlier")
    async def earlier(project_id: str, request: Request, limit: int = 100) -> dict[str, Any]:
        """이력 기능 이전에 남아 있던 활동 요약 (누가 · 언제 · 무슨 일). 바뀐 값은 남아 있지 않아 비워 둔다."""
        ensure_visible(request, project_id)
        start = log.started_at()
        rows = [r for r in ops.list_activity(project_ids={project_id}, limit=500)
                if r["project_id"] == project_id and r["action_type"] in OLD_ACTIONS and (not start or r["created_at"] < start)]
        return {"items": [{"id": r["id"], "at": r["created_at"], "name": r["user_name"], "email": r["actor_email"],
                           "text": r["summary"], "via": r["source"] or "slack"} for r in rows[:max(1, min(limit, 200))]]}

    @app.get("/api/team/now")
    async def team_now(request: Request, viewing: Optional[str] = None) -> dict[str, Any]:
        """지금 대시보드를 켜 둔 사람 · 보고 있는 과제 · AI 에게 시킨 작업 · 마지막으로 바꾼 것.
        viewing: 이 화면이 보고 있는 과제 (과제 밖이면 빈 값). 기기 · IP 는 관리자 관제에만 있다."""
        ctx, allowed, visible = reader(request)
        me = identity(ctx)
        if me and viewing is not None:
            engine.monitor.set_viewing(me, viewing[:160])
        present, users, names = engine.monitor.present(), team(), project_names()
        ok = project_filter(ctx)
        shown = {pid: name for pid, name in names.items() if ok(pid)}
        tasks = {b["email"]: {"project_id": pid, "project_name": shown[pid], "title": b["title"], "since": b["since"]}
                 for pid in shown if (b := engine.busy_by(pid)) and b["email"]}
        last = {e: r for e, r in log.last_by("actor_email", allowed=allowed).items() if visible(r)}
        everyone = ctx.can("view_team_pulse")
        emails = {e for e, u in users.items() if u["is_active"]} | set(present) if everyone else {me} - {""}
        people = []
        for email in emails:
            here = present.get(email) or {}
            pid = here.get("project_id", "")
            people.append({**person(email, users), "registered": email in users or email in engine.settings.lead_emails,
                           "me": email == me, "online": bool(here), "last_at": here.get("last_at", ""),
                           "project_id": pid if pid in shown else "", "project_name": shown.get(pid, ""),
                           "task": tasks.get(email), "last_change": last.get(email)})
        people.sort(key=lambda p: (not p["me"], not p["online"], p["role"] != "lead", p["name"]))
        return {"people": people, "everyone": everyone}

    return with_people
