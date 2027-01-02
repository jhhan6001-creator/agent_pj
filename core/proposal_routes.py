"""Platform 4.91.0 · 검토할 제안 · 결과 회신 주소 (RD-AX 5.0 작업 단위 08, ADR 093). 규칙은 core/proposals.py 에 있다.

팀 쪽: /api/projects/{id}/proposals — 과제를 볼 수 있는 사람만. 제안자의 개인방 번호는 어느 응답에도 없다.
개인 쪽: /api/me/proposals · /api/me/rooms/{room}/proposals — 제안자 본인만(data_scope personal). 팀장도 남의 회신함을 보지 않는다.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from fastapi import Depends, HTTPException, Request

from . import data_scope as ds
from .proposals import ACTIONS, ProposalError, ProposalStore
from .request_numbers import fingerprint, pick


def install(app: Any, engine: Any, *, ctx_of: Callable[[Request], Any], identity: Callable[[Any], str],
            ensure_visible: Callable[[Request, str], Any], can_view: Callable[[Any], Callable[[str], bool]],
            display_name: Callable[[str], str], name_of: Callable[[Request], str], rate_limited: Callable[..., Any]) -> ProposalStore:
    store: ProposalStore = getattr(engine, "proposals", None) or ProposalStore(
        engine.settings.db_path, baselines=getattr(engine, "baselines", None), bottlenecks=getattr(engine, "bottlenecks", None))
    engine.proposals = store
    if not any(getattr(fn, "_slack_dm", False) for fn in store.listeners):
        # 5.0 단위 16: 검토할 제안 Slack DM — 접수되면 검토 권한자에게, 어디서 결정하든 같은 DM 을 결과로 고친다
        def to_slack(project_id: str, proposal_id: str, action: str, actor_name: str) -> None:
            fire = lambda: engine._slack_hook("proposal_changed", project_id, proposal_id, action, actor_name)  # noqa: E731
            try:
                asyncio.get_running_loop()
            except RuntimeError:  # 작업 스레드(asyncio.to_thread)에서 불렸다 → DM 고치기 · 보내기는 서버 루프에서
                loop = getattr(engine, "main_loop", None)
                if loop is not None and loop.is_running():
                    loop.call_soon_threadsafe(fire)
                    return
            fire()
        to_slack._slack_dm = True  # type: ignore[attr-defined]
        store.listeners.append(to_slack)
    if store.origin_of is None:
        # 원래 방 찾기는 전달 기록(단위 07, core/me_share.py)이 맡는다. 설치 순서와 무관하게 부를 때 찾는다
        def origin_of(owner: str, proposal_id: str) -> Any:
            share = getattr(engine, "me_share", None)
            return share.origin_of(owner, "project", proposal_id) if share is not None else None
        store.origin_of = origin_of

    def fail(exc: ProposalError) -> HTTPException:
        return HTTPException(exc.status, exc.detail() if exc.status in (409,) or exc.extra else str(exc))

    async def run(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except ProposalError as exc:
            raise fail(exc) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    def who(request: Request, project_id: str) -> tuple[Any, str, str]:
        ctx = ensure_visible(request, project_id)
        email = identity(ctx)
        acct = engine.ops.account_id(email) if email else ""
        if not acct:
            raise HTTPException(403, "로그인한 팀원만 제안을 다룰 수 있습니다.")
        return ctx, acct, name_of(request) or email

    def me(request: Request) -> tuple[Any, str]:
        ctx = ctx_of(request)
        email = identity(ctx)
        acct = engine.ops.account_id(email) if email else ""
        if not ds.decide(ds.subject_of(ctx, acct), ds.Resource("personal", owner=acct), "read").allowed:
            raise HTTPException(403, "로그인한 활성 계정만 볼 수 있습니다.")
        return ctx, acct

    def changed(project_id: str) -> None:
        try:
            engine.events.broadcast({"type": "project", "project_id": project_id, "message": "검토할 제안 갱신"})
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ 팀 쪽
    @app.get("/api/projects/{project_id}/proposals")
    async def proposal_list(project_id: str, request: Request, status: str = "open") -> dict[str, Any]:
        ctx, acct, _ = who(request, project_id)
        rows = await run(lambda: store.list(project_id, status=status, viewer=acct, can=ctx.can))
        return {"proposals": rows, "status": status,
                "can": {k: bool(ctx.can(k)) for k in ("edit_project_plans", "approve_gates")}}

    @app.get("/api/projects/{project_id}/proposals/{proposal_id}")
    async def proposal_one(project_id: str, proposal_id: str, request: Request) -> dict[str, Any]:
        ctx, acct, _ = who(request, project_id)
        return await run(lambda: store.get(project_id, proposal_id, viewer=acct, can=ctx.can))

    @app.post("/api/projects/{project_id}/proposals/placements")
    async def proposal_places(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        who(request, project_id)
        return await run(lambda: store.placements(project_id, str(body.get("text") or ""), board=str(body.get("board") or "")))

    @app.post("/api/projects/{project_id}/proposals", dependencies=[Depends(rate_limited)])
    async def proposal_new(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """과제에서 바로 쓰는 제안(개인방 없이). 개인방에서 오는 제안은 전달 기록(07)이 store.receive 를 부른다."""
        ctx, acct, name = who(request, project_id)
        rid = pick(request.headers, body)
        snap = {k: body.get(k) for k in ("title", "current", "proposed", "basis", "success", "changes", "text")}
        p = await run(lambda: store.receive(project_id, acct, name, snap, body.get("target") or None, request_id=rid,
                                            body_hash=fingerprint({**snap, "target": body.get("target")}) if rid else "",
                                            related=body.get("related") or []))
        changed(project_id)
        return await run(lambda: store.get(project_id, p["id"], viewer=acct, can=ctx.can))

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/actions", dependencies=[Depends(rate_limited)])
    async def proposal_act(project_id: str, proposal_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx, acct, name = who(request, project_id)
        action = str(body.get("action") or "")
        if action not in ACTIONS:
            raise HTTPException(400, "알 수 없는 행동입니다.")
        p = await run(lambda: store.act(project_id, proposal_id, action, actor=acct, actor_name=name, can=ctx.can,
                                        decision_no=body.get("decision_no"), reason=str(body.get("reason") or ""),
                                        recheck=str(body.get("recheck") or ""), parts=[str(x) for x in body.get("parts") or []],
                                        change_id=body.get("change_id"), value_mode=str(body.get("mode") or ""),
                                        checks=body.get("checks") or [], copy=body.get("copy") or None, into=str(body.get("into") or ""),
                                        project_name=display_name(project_id)))
        changed(project_id)
        return p

    @app.get("/api/projects/{project_id}/proposals/{proposal_id}/change-candidates")
    async def proposal_change_candidates(project_id: str, proposal_id: str, request: Request) -> dict[str, Any]:
        """반영에 붙일 변경 번호 후보: 채택 뒤 이 과제의 실제 변경(제안 기록 제외). 볼 권한이 없는 이력은 빼고 보인다."""
        ctx, _acct, _ = who(request, project_id)
        p = await run(lambda: store.get(project_id, proposal_id))
        since = (p.get("change") or {}).get("change_id") if p["status"] in ("applied", "verified") else p.get("adopted_mark")
        rows = await run(lambda: store.change_candidates(project_id, int(since or 0)))
        return {"changes": [r for r in rows if not r["need"] or ctx.can(r["need"])][:30]}

    # ------------------------------------------------------------ 개인 쪽(제안자 본인)
    @app.get("/api/me/proposals")
    async def me_proposal_returns(request: Request, unread: bool = False) -> dict[str, Any]:
        ctx, acct = me(request)
        vis = can_view(ctx)
        cards = await run(lambda: store.returns(acct, can_view=vis, unread_only=unread))
        return {"proposals": cards}

    @app.get("/api/me/rooms/{room_id}/proposals")
    async def me_room_proposals(room_id: str, request: Request) -> dict[str, Any]:
        ctx, acct = me(request)
        rooms = getattr(engine, "me_rooms", None)
        if rooms is not None:
            try:
                await asyncio.to_thread(rooms.room, acct, room_id)
            except Exception as exc:  # noqa: BLE001 — 남의 방 · 없는 방은 같은 문장
                raise HTTPException(404, "찾을 수 없거나 볼 수 없는 방입니다.") from exc
        vis = can_view(ctx)
        cards = await run(lambda: store.returns(acct, can_view=vis, room_id=room_id))
        return {"proposals": cards, "linked": getattr(engine, "me_share", None) is not None}

    @app.post("/api/me/proposals/{proposal_id}/read")
    async def me_proposal_read(proposal_id: str, request: Request) -> dict[str, Any]:
        _ctx, acct = me(request)
        n = await run(lambda: store.mark_read(acct, proposal_id))
        return {"ok": True, "read": n}

    return store
