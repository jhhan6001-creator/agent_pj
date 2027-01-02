"""Platform 4.85.0: 코파일럿에게 가르친 기억 주소 (ADR 085). 저장과 판정은 core/copilot_memory.py 가 한다.

본인 계정 번호의 기억만 읽고 바꾼다. 다른 사람의 번호를 받는 칸이 없고, 남의 기억 번호를 넣으면 없는 것과 같은 404 다.
새 기억은 대화에서만 생긴다(여기서는 만들지 않는다). 활동 · 변경 이력에는 글을 남기지 않는다.
"""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from fastapi import HTTPException, Request

from .copilot_memory import MAX_ACTIVE, MAX_TEXT, adopt_legacy, public
from .data_scope import NOT_FOUND


def install(app: Any, engine: Any, *, ctx_of: Callable[..., Any], identity: Callable[..., str],
            names_of: Callable[[Request], Awaitable[dict[str, str]]]) -> None:
    store = engine.copilot_memory

    def me(request: Request) -> tuple[str, str]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        em = identity(ctx)
        acct = engine.ops.account_id(em) if em else ""
        if not acct:
            raise HTTPException(400, "사용자를 확인할 수 없습니다.")
        return acct, em

    async def run(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except KeyError as exc:
            raise HTTPException(404, NOT_FOUND) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/me/memories")
    async def my_memories(request: Request) -> dict[str, Any]:
        acct, em = me(request)
        names = await names_of(request)
        await run(lambda: adopt_legacy(engine, em))
        return {"items": [public(r, names) for r in store.active(acct) + store.paused(acct)], "proposed": [public(r, names) for r in store.proposed(acct)],
                "projects": [{"id": k, "name": v or k} for k, v in names.items()], "max_items": MAX_ACTIVE, "max_text": MAX_TEXT}

    @app.patch("/api/me/memories/{memory_id}")
    async def edit_memory(memory_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """글이나 쓰는 범위를 고친다. scope_project_id 가 비면 모든 곳. active 는 켜기 · 끄기."""
        acct, _ = me(request)
        names = await names_of(request)
        text = str(body["text"]) if body.get("text") is not None else None
        scope = str(body["scope_project_id"] or "").strip() if "scope_project_id" in body else None
        if scope and scope not in names:
            raise HTTPException(404, NOT_FOUND)
        if "active" in body:
            return public(await run(lambda: store.turn(acct, memory_id, bool(body["active"]))), names)
        return public(await run(lambda: store.update(acct, memory_id, text=text, scope=scope)), names)

    @app.delete("/api/me/memories/{memory_id}")
    async def delete_memory(memory_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        await run(lambda: store.delete(acct, memory_id))
        return {"deleted": memory_id}

    @app.post("/api/me/memories/{memory_id}/accept")
    async def accept_memory(memory_id: str, request: Request) -> dict[str, Any]:
        """「다음에도 이렇게 할까요?」에 그렇게 하라고 답했다. 이때 처음 저장된다."""
        acct, _ = me(request)
        names = await names_of(request)
        out = await run(lambda: store.accept(acct, memory_id))
        return {"kind": "same" if out["same"] else "saved", "memory": public(out["memory"], names),
                **({"replaced": out["replaced"]["text"]} if out["replaced"] else {})}

    @app.post("/api/me/memories/{memory_id}/decline")
    async def decline_memory(memory_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        await run(lambda: store.decline(acct, memory_id))
        return {"declined": memory_id}

    @app.post("/api/me/memories/{memory_id}/undo")
    async def undo_memory(memory_id: str, request: Request) -> dict[str, Any]:
        """방금 기억한 것을 되돌린다. 앞의 기억을 바꾼 것이었으면 앞의 것이 돌아온다."""
        acct, _ = me(request)
        names = await names_of(request)
        back = await run(lambda: store.undo(acct, memory_id))
        return {"undone": memory_id, "restored": public(back, names) if back else None}
