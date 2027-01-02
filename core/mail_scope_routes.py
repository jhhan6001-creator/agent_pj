"""Platform 4.96.0 · 공유 사본 → 메일 초안, 발송 전 공개 범위 확인 주소 (RD-AX 5.0 작업 단위 19, ADR 098).

- `POST /api/me/mail/drafts/generate` 의 `context_type="share_snapshot"` 가지(`from_share`): 사본을 볼 수 있는 사람만, 철회되지 않은 사본으로만 만든다.
- `GET /api/me/mail/drafts/{id}/check`: 받는 사람 · 참조 · 첨부를 지금 기준으로 판정한 확인표(`mail_scope.evaluate`). 발송과 같은 함수다.
- 발송 주소는 `checker(ctx)` 를 `MailService.send_draft(scope_check=...)` 로 넘긴다. 받는 사람의 과제 열람은 그 사람의 역할 · 과제 참여로 다시 판정한다
  (보내는 사람의 권한으로 넓히지 않는다, v1.2 10.5).
"""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Any, Callable

from fastapi import HTTPException, Request

from .mail_scope import Reader, evaluate, snapshot_mail
from .project_status import can_view_rule

log = logging.getLogger(__name__)


def install(app: Any, engine: Any, *, ctx_of: Callable[[Request], Any], identity: Callable[[Any], str],
            project_filter: Callable[[Any], Callable[[str], bool]], rbac: Any, require_mail: Callable[[], Any]) -> Any:
    ops = engine.ops

    def member(addr: str) -> Any:
        u = ops.get_user(addr)
        return None if u is None else {"name": u.get("display_name") or "", "active": bool(u.get("is_active", True))}

    def can_view(addr: str, pid: str) -> bool:
        try:
            c = rbac.resolve(SimpleNamespace(user_email=addr, local_direct=False), None)
        except Exception:  # noqa: BLE001 — 판정하지 못하면 볼 수 없는 것으로 본다
            log.debug("받는 사람 권한 판정 실패", exc_info=True)
            return False
        return bool(c.active) and bool(can_view_rule(ops, c)(pid))

    def reader(ctx: Any) -> Reader:
        mine = project_filter(ctx)

        def source_state(scope: dict[str, Any]) -> str:
            if scope.get("kind") != "share_snapshot":
                return "ok"
            pid = str(scope.get("project_id") or "")
            if not mine(pid):
                return "no_access"
            store = getattr(engine, "me_share", None)
            s = store.snapshot(pid, int(scope.get("snapshot_id") or 0)) if store is not None else None
            if s is None:
                return "gone"
            return "withdrawn" if s.get("withdrawn_at") else "ok"

        return Reader(member=member, can_view=can_view, org_domains=tuple(engine.settings.org_email_domains), source_state=source_state)

    def checker(ctx: Any) -> Callable[[dict[str, Any]], dict[str, Any]]:
        rd = reader(ctx)
        return lambda draft: evaluate(draft, rd)

    def project_name(pid: str) -> str:
        try:
            return engine.bb.get_project(pid).project_name
        except Exception:  # noqa: BLE001
            return pid

    def from_share(ctx: Any, body: dict[str, Any]) -> dict[str, Any]:
        """사본 한 건 → 메일 초안. context_id 는 「과제 번호:사본 번호」(또는 project_id · snapshot_id 따로)."""
        raw = str(body.get("context_id") or "")
        pid, _, sid = raw.rpartition(":") if ":" in raw else (str(body.get("project_id") or ""), "", str(body.get("snapshot_id") or ""))
        pid = pid or str(body.get("project_id") or "")
        try:
            snap_id = int(sid)
        except ValueError as exc:
            raise HTTPException(400, "사본 번호가 없습니다.") from exc
        if not pid or not project_filter(ctx)(pid):
            raise HTTPException(404, "찾을 수 없거나 볼 수 없는 자료입니다.")
        store = getattr(engine, "me_share", None)
        s = store.snapshot(pid, snap_id) if store is not None else None
        if s is None:
            raise HTTPException(404, "찾을 수 없거나 볼 수 없는 자료입니다.")
        if s.get("withdrawn_at"):
            raise HTTPException(409, {"message": f"{s['snapshot_label']} 은 철회한 사본이라 메일로 보낼 수 없습니다.", "code": "source_withdrawn"})
        name = project_name(pid)
        sender = getattr(ctx, "display_name", "") or "선행연구팀"
        subject, text = snapshot_mail(s, project_name=name, sender_name=sender)
        folder = engine.bb.inputs_dir(pid)
        files = [{"name": f.get("name") or f["stored"], "path": str(folder / f["stored"]), "file_id": f"{s['snapshot_label']}#{i}"}
                 for i, f in enumerate(s.get("files") or [], 1) if f.get("stored")]
        private = pid in ops.private_projects()
        scope = {"kind": "share_snapshot", "project_id": pid, "snapshot_id": snap_id, "source": s["snapshot_label"], "private": private,
                 "label": "이 비공개 과제에 참여한 팀원 한정" if private else "이 과제를 볼 수 있는 팀원 한정"}
        return require_mail().snapshot_draft(identity(ctx), context_id=f"{pid}:{snap_id}", subject=subject, body_text=text, files=files,
                                             scope=scope, to_addrs=str(body.get("to_addrs") or ""), cc_addrs=str(body.get("cc_addrs") or ""))

    @app.get("/api/me/mail/drafts/{draft_id}/check")
    async def mail_draft_check(draft_id: str, request: Request) -> dict[str, Any]:
        """발송 전 확인표. 보내지 않는다. 받는 사람 · 첨부 · 공개 범위 중 하나라도 바뀌면 지문이 바뀐다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        d = await asyncio.to_thread(require_mail().get_draft, draft_id, identity(ctx))
        if not d:
            raise HTTPException(404, "메일 초안을 찾을 수 없습니다.")
        return await asyncio.to_thread(checker(ctx), d)

    return SimpleNamespace(checker=checker, from_share=from_share, reader=reader)
