"""Platform 4.83.0 · 나의 워크스페이스 주소 (RD-AX 5.0 작업 단위 05, ADR 083).

/api/me/rooms · /api/me/rooms/{id}/turns · /api/me/room-memories. 모든 주소는 로그인한 본인의 불변 계정 번호로만 읽고 쓴다.
주소나 본문에 적힌 계정값은 받지 않는다(13.1 「소유자는 로그인에서 확정」). 남의 방은 404 한 문장으로 돌려준다.

답은 서버가 만든다. 화면과 연결이 끊겨도 생성은 이어지고, 다른 기기는 같은 답 자리의 진행 상태에 붙는다(다시 돌리지 않음).
과제 · 일정 · 도구를 넣지 않는다(18.1 과제 자동 참조 꺼짐). 4.89.0(단위 06, ADR 091): 방마다 경로를 고른다 — 내 연결(기본, 개인 구독)
· 특정 내 모델 · 팀 경로(동의 후 팀 Fast · 그림은 팀 비전). 개인 경로가 실패해도 팀 경로로 저절로 넘기지 않는다.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Optional

from fastapi import HTTPException, Request
from fastapi.responses import PlainTextResponse

from . import data_scope as ds
from . import me_ai_route as air
from .me_assets import AssetStore, pack_files
from .me_rooms import RoomError, RoomStore, build_prompt, detect_memory
from .request_numbers import fingerprint, pick

log = logging.getLogger(__name__)

RECOVERY = {
    "copilot_off": "AX 답변이 꺼져 있습니다. 관리자가 켜면 [다시 답하기]로 받을 수 있습니다.",
    "budget": "오늘 쓸 수 있는 AI 사용량을 넘었습니다. 질문은 남아 있으니 나중에 [다시 답하기]를 눌러 주세요.",
    "model_timeout": "AI 답변이 늦어 멈췄습니다. 질문은 남아 있습니다. [다시 답하기]를 눌러 주세요.",
    "model_auth": "AI 연결의 로그인이나 한도를 확인해야 합니다. 질문은 남아 있습니다.",
    "model_busy": "AI가 잠시 바쁩니다. 질문은 남아 있으니 조금 뒤 [다시 답하기]를 눌러 주세요.",
    "model_error": "AI 답변을 받지 못했습니다. 질문은 남아 있습니다. [다시 답하기]를 눌러 주세요.",
    "no_model": "이 서버에 답변에 쓸 AI 연결이 없습니다. 저장한 대화 열기 · 검색 · 편집은 그대로 쓸 수 있습니다.",
    "model_empty": "AI가 빈 답을 보냈습니다. [다시 답하기]를 눌러 주세요.",
}


STAGE_LABEL = {"assets": "자료 확인 중", "connecting": "내 모델 연결 중", "team": "팀 경로 연결 중", "writing": "답변 작성 중",
               "saving": "결과 저장 중"}
PROVIDER_FAMILY = {"codex": "openai", "claude": "claude", "agy": "gemini", "gpt": "openai", "gemini": "gemini", "openai": "openai"}
PERSONAL_TIMEOUT_S = 600


class RouteUnavailable(Exception):
    """개인 경로를 지금 쓸 수 없다. reason 은 me_ai_route.RECOVERY 의 키."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def personal_prompt(system: str, msgs: list[dict[str, str]]) -> str:
    """내 PC 연결은 글 한 덩어리를 받는다: 지시 · 이전 대화 · 이번 질문(자료 포함) 순서. 공급자 세션 번호는 넘기지 않는다(4.4)."""
    parts = [system, ""]
    if len(msgs) > 1:
        parts.append("[이전 대화]")
        for m in msgs[:-1]:
            parts.append(("사용자: " if m["role"] == "user" else "AX: ") + m["content"])
        parts.append("")
    parts += ["[이번 질문]", msgs[-1]["content"]]
    return "\n".join(parts)


def failure_reason(exc: BaseException) -> str:
    """개인 경로 실패를 사용자가 고를 수 있는 사유로 나눈다(11.4 · 11.6). 원문 오류는 화면에 싣지 않는다."""
    msg = str(exc)
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) or "시간" in msg:
        return "model_timeout"
    if "깨져" in msg:
        return "garbled"
    if "한도" in msg:
        return "limited"
    if "로그인" in msg or "인증" in msg:
        return "login"
    if "업데이트" in msg:
        return "update"
    if "해제" in msg:
        return "reconnect"
    if "PC" in msg or "기기" in msg or "Connect" in msg:
        return "pc_offline"
    return "model_error"


class RoomRunner:
    """답 생성기. 답 자리 번호마다 한 번만 돈다. 받은 글은 메모리에 모았다가 끝에 한 번 적는다(중간 상태는 조회로 읽는다).
    단위 06: 방의 경로(내 연결 · 특정 내 모델 · 팀 경로)를 판정하고, 붙인 자료를 읽은 범위와 함께 보내며, 실패하면 고를 수 있는 복구를 남긴다."""

    def __init__(self, store: RoomStore, engine: Any, copilot: Callable[[], Any], assets: Optional[AssetStore] = None):
        self.store = store
        self.engine = engine
        self.copilot = copilot
        self.assets = assets
        self.partial: dict[str, str] = {}
        self.stage: dict[str, str] = {}
        self.tasks: dict[str, asyncio.Task[Any]] = {}
        self.personal_call: Optional[Callable[..., Any]] = None  # 시험에서 바꿔 끼운다: (email, prompt, family) -> (text, provider)

    def start(self, owner: str, email: str, room_id: str, turn_id: str) -> None:
        if turn_id in self.tasks and not self.tasks[turn_id].done():
            return  # 같은 답 자리는 한 번만 돈다(다른 기기 · 새로 고침)
        self.partial[turn_id] = ""
        self.stage[turn_id] = "assets"
        task = asyncio.get_running_loop().create_task(self._run(owner, email, room_id, turn_id))
        self.tasks[turn_id] = task

        def _done(_t: Any, k: str = turn_id) -> None:
            self.tasks.pop(k, None)
            self.stage.pop(k, None)

        task.add_done_callback(_done)

    def stop(self, turn_id: str) -> str:
        task = self.tasks.get(turn_id)
        if task is not None and not task.done():
            task.cancel()
        return self.partial.get(turn_id, "")

    def _reason(self, exc: BaseException) -> str:
        try:
            from .llm_clients import LLMTimeout, is_quota_or_auth_error, is_transient_error
        except ImportError:  # pragma: no cover
            return "model_error"
        if isinstance(exc, (TimeoutError, LLMTimeout)):
            return "model_timeout"
        if is_quota_or_auth_error(exc):
            return "model_auth"
        if is_transient_error(exc):
            return "model_busy"
        return "model_error"

    # ------------------------------------------------------------ 경로 판정
    def team_budget(self) -> str:
        cp = self.copilot()
        return cp._budget() if cp is not None else "copilot_off"

    def team_vision(self) -> bool:
        llm = getattr(self.engine, "llm", None)
        settings = getattr(self.engine, "settings", None)
        if llm is None or not hasattr(llm, "generate_vision") or settings is None:
            return False
        try:
            provider, _ = settings.resolve_vision()
            return bool(getattr(settings, "mock_llm", False) or settings.has_key(provider))
        except Exception:  # noqa: BLE001
            return False

    def route_facts(self, email: str) -> tuple[dict[str, Any], dict[str, Any]]:
        fn = getattr(self.engine, "connect_route_status", None)
        status = None
        if fn is not None:
            try:
                status = fn(email)
            except Exception:  # noqa: BLE001
                log.warning("내 AI 경로 상태 확인 실패", exc_info=True)
                status = None
        return air.personal_state(status), air.team_state(self.team_budget(), vision=self.team_vision())

    async def _personal(self, email: str, prompt: str, family: str) -> tuple[str, str]:
        if self.personal_call is not None:
            return await self.personal_call(email, prompt, family)
        run = getattr(getattr(self.engine, "llm", None), "connect_run", None)
        if run is None:
            raise RouteUnavailable("no_connect")
        # team_ok=False: 개인 경로가 실패해도 팀 경로로 넘기지 않는다. family 는 고른 내 모델을 먼저 쓰라는 힌트다(ADR 011 순서).
        reply = await asyncio.wait_for(run(email, prompt, team_ok=False, family=family or None), PERSONAL_TIMEOUT_S)
        if reply is None:
            raise RouteUnavailable("no_pc")
        return str(reply[0] or ""), str(reply[1] or "")

    def _pack(self, owner: str, ctx: dict[str, Any], *, image_input: bool, files_allowed: bool
              ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[Any]]:
        ids = ctx.get("asset_ids") or []
        if not ids or self.assets is None:
            return [], [], []
        rows = {a["asset_id"]: a for a in self.assets.rows(owner, ids)}
        return pack_files(rows, ctx.get("asset_meta") or {}, ids, ctx.get("current_asset_ids") or [], image_input=image_input,
                          files_allowed=files_allowed, display_path=self.assets.display_path_of)

    async def _run(self, owner: str, email: str, room_id: str, turn_id: str) -> None:
        started = time.monotonic()
        text = ""
        usages: list[dict[str, Any]] = []
        try:
            ctx = await asyncio.to_thread(self.store.context_for, owner, room_id, turn_id)
        except RoomError:
            self.partial.pop(turn_id, None)
            return
        rollout = getattr(self.engine, "rollout", None)
        if rollout is not None and not rollout.allowed("personalization", email):
            ctx["memories"] = []  # 4.93.0 (ADR 095): 개인화가 멈춘 동안 기억 없이 답한다. 기억 자체는 지우지 않는다
        used = [m["memory_id"] for m in ctx["memories"]]
        room = ctx["room"]
        personal, team = await asyncio.to_thread(self.route_facts, email)
        dec = air.decide(room.get("model_route") or "mine", personal, team, team_consent=bool(room.get("team_consent")))
        files_allowed = dec["path"] == "team" or air.files_to_personal_allowed()
        files, refs, images = await asyncio.to_thread(self._pack, owner, ctx, image_input=bool(dec.get("image_input")),
                                                      files_allowed=files_allowed)
        route_used: dict[str, Any] = {"mode": room.get("model_route") or "mine", "path": dec["path"], "label": dec["label"],
                                      "family": dec.get("family") or ""}
        meta: dict[str, Any] = {"route_used": route_used}
        if refs:
            meta["refs"] = refs
        reason = "" if dec["ok"] else dec["reason"]
        cp = self.copilot()
        if not reason:
            system, msgs = build_prompt(ctx, files)
            try:
                if dec["path"] == "personal":
                    self.stage[turn_id] = "connecting"
                    fam = dec.get("family") or ""
                    answer, source = await self._personal(email, personal_prompt(system, msgs), fam)
                    self.stage[turn_id] = "saving"
                    from .text_integrity import garbled_in
                    if garbled_in(answer) and not garbled_in(personal_prompt(system, msgs)):
                        raise RouteUnavailable("garbled")
                    text = answer
                    got = PROVIDER_FAMILY.get(source.split(":")[0].split("-")[0].lower(), "")
                    route_used.update(provider=air.FAMILY_LABEL.get(got, source or "내 모델"), pc_path=True)
                    if fam and got and got != fam:
                        route_used["note"] = f"고른 {air.FAMILY_LABEL.get(fam, fam)} 대신 {air.FAMILY_LABEL.get(got, got)}로 답했습니다(내 연결 안에서만 바꿈)."
                else:
                    self.stage[turn_id] = "team"
                    llm = getattr(self.engine, "llm", None)
                    if images and hasattr(llm, "generate_vision"):
                        from .llm_clients import system_scope
                        provider, model = self.engine.settings.resolve_vision()
                        blobs = [pth.read_bytes() for pth in images]
                        with system_scope():  # 팀 경로: 팀 공용 키만(개인 키를 쓰지 않는다)
                            self.stage[turn_id] = "writing"
                            answer, usage = await llm.generate_vision(provider, model, system, personal_prompt("", msgs).strip(), blobs)
                        text = str(answer or "")
                        usages.append(usage or {})
                    elif llm is not None and hasattr(llm, "stream_text"):
                        async for ev in llm.stream_text(tier="fast", system_prompt=system, messages=msgs, tools=None, max_tokens=900):
                            if ev.get("type") == "delta" and ev.get("text"):
                                self.stage[turn_id] = "writing"
                                text += ev["text"]
                                self.partial[turn_id] = text
                            elif ev.get("type") == "done":
                                usages.append(ev.get("usage") or {})
                    else:
                        reason = "no_model"
                    route_used["provider"] = "팀 AX"
            except asyncio.CancelledError:
                self.partial.pop(turn_id, None)
                raise
            except RouteUnavailable as exc:
                reason = exc.reason
            except Exception as exc:  # noqa: BLE001 — 실패해도 질문과 받은 글은 남긴다
                log.warning("개인방 답변 실패 (%s)", type(exc).__name__)
                reason = failure_reason(exc) if dec["path"] == "personal" else self._reason(exc)
            if dec["path"] == "team" and cp is not None:
                try:
                    cp._record(usages, email, started)
                except Exception:  # noqa: BLE001
                    log.debug("개인방 사용량 기록 실패", exc_info=True)
            if not reason and not text.strip():
                reason = "model_empty"
        self.stage[turn_id] = "saving"
        if reason and not text.strip():
            status, content = "error", ""
        elif reason:
            status, content = "done", text + "\n\n(답이 도중에 끊겼습니다. 받은 내용까지 남겼습니다.)"
        else:
            status, content = "done", text
        if reason:
            if reason in air.RECOVERY:
                meta.update(air.recovery(reason, others=[f for f in personal.get("ready_families", []) if f != dec.get("family")]
                                         if dec["path"] == "personal" else personal.get("ready_families", []),
                                         team_available=bool(team.get("available"))))
            else:
                meta["recovery"] = RECOVERY.get(reason, RECOVERY["model_error"])
                meta["recovery_actions"] = ["retry"]
        try:
            await asyncio.to_thread(self.store.finish, owner, room_id, turn_id, content=content, status=status, reason=reason,
                                    memory_ids=used if status == "done" else [], memory_rev=ctx["memory_rev"], meta=meta)
        finally:
            self.partial.pop(turn_id, None)


def install(app: Any, engine: Any, *, ctx_of: Callable[[Request], Any], identity: Callable[[Any], str],
            rate_limited: Callable[..., Any]) -> RoomStore:
    from fastapi import Depends

    store: RoomStore = getattr(engine, "me_rooms", None) or RoomStore(engine.settings.db_path, shared=getattr(engine, "copilot_memory", None))
    engine.me_rooms = store
    try:
        n = store.interrupt_all()  # 서버가 다시 켜졌다: 돌던 답은 「중단됨」
        if n:
            log.info("개인방 답 %d건을 중단됨으로 표시", n)
    except Exception:  # noqa: BLE001
        log.warning("개인방 중단 표시 실패", exc_info=True)
    assets: AssetStore = getattr(engine, "me_assets", None) or AssetStore(engine.settings.db_path)
    engine.me_assets = assets
    if assets.purge_room not in store.purge_hooks:
        store.purge_hooks.append(assets.purge_room)  # 방 영구 삭제 · 계정 정리 → 그 방(계정)의 자료 파일도 지운다
    runner = RoomRunner(store, engine, lambda: getattr(app.state, "copilot", None), assets)
    app.state.me_rooms = runner

    def me(request: Request) -> tuple[str, str]:
        """(계정 번호, 이메일). 비활성 · 로그인 없음은 거절. 판정은 data_scope 한 곳."""
        ctx = ctx_of(request)
        email = identity(ctx)
        acct = engine.ops.account_id(email) if email else ""
        subject = ds.subject_of(ctx, acct)
        if not ds.decide(subject, ds.Resource("personal", owner=acct), "read").allowed:
            raise HTTPException(403, "로그인한 활성 계정만 나의 워크스페이스를 쓸 수 있습니다.")
        return acct, email

    def fail(exc: RoomError) -> HTTPException:
        return HTTPException(exc.status, exc.detail() if exc.status in (409, 422) else str(exc))

    def rid_of(request: Request, body: dict[str, Any]) -> str:
        return pick(request.headers, body)

    def with_partial(turn: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
        if turn and turn.get("status") == "pending":
            st = runner.stage.get(turn["turn_id"], "")
            turn = {**turn, "content": runner.partial.get(turn["turn_id"], turn.get("content") or ""),
                    "stage": st, "stage_label": STAGE_LABEL.get(st, "")}  # 11.6: 실제 단계만 보인다
        return turn

    def out_room(data: dict[str, Any]) -> dict[str, Any]:
        data["turns"] = [with_partial(t) for t in data.get("turns", [])]
        return data

    def launch(acct: str, email: str, room_id: str, res: dict[str, Any]) -> dict[str, Any]:
        a = res.get("assistant")
        if a and a.get("status") == "pending":
            runner.start(acct, email, room_id, a["turn_id"])
        res["assistant"] = with_partial(a)
        return res

    def memory_from(acct: str, room_id: str, text: str, res: dict[str, Any]) -> None:
        """대화 속 「기억해 …」 · 「앞으로는 …」 지시는 바로 켜고, 답 자리에 되돌리기를 붙인다(29.2)."""
        hit = detect_memory(text)
        a = res.get("assistant")
        if not hit or not a or res.get("repeated"):
            return
        try:
            m = store.add_memory(acct, hit["text"], scope=hit["scope"], room_id=room_id, source_turn_id=(res.get("user") or {}).get("turn_id", ""))
            note = ({"memory_notice": f"이미 기억하고 있습니다 ({m['scope_label']}): {m['text']}"} if m.get("same") else
                    {"memory_created": {"memory_id": m["memory_id"], "text": m["text"], "scope_label": m["scope_label"], "replaced": m.get("replaced", "")}})
        except RoomError as exc:
            note = {"memory_notice": str(exc)}
        store.annotate(a["turn_id"], **note)
        a.update(note)

    # ------------------------------------------------------------ 방
    @app.get("/api/me/rooms")
    async def me_room_list(request: Request, view: str = "active", q: str = "", since: str = "", until: str = "",
                         limit: int = 50) -> dict[str, Any]:
        acct, _ = me(request)
        if view not in ("active", "archived", "trash", "all"):
            raise HTTPException(400, "목록 종류가 올바르지 않습니다.")
        rooms = await asyncio.to_thread(store.list_rooms, acct, view=view, q=q, since=since, until=until, limit=limit)
        return {"rooms": rooms, "view": view, "q": q}

    @app.post("/api/me/rooms", dependencies=[Depends(rate_limited)])
    async def me_room_start(body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, email = me(request)
        text, kind = str(body.get("text") or ""), str(body.get("kind") or "general")
        route = str(body.get("model_route") or "mine")
        ids, on_issue = asset_args(body)
        rid = rid_of(request, body)
        chosen = await prepare(acct, email, "", ids, on_issue, route, False) if ids else []
        try:
            res = await asyncio.to_thread(lambda: store.start_room(
                acct, text, kind=kind, request_id=rid, assets=chosen, model_route=route,
                body_hash=fingerprint({"text": text, "kind": kind, "assets": ids, "on": on_issue}) if rid else ""))
            if chosen and not res.get("repeated"):
                await asyncio.to_thread(assets.bind, acct, [a["asset_id"] for a in chosen], res["room"]["room_id"])
            if res["room"]["kind"] != "temp":
                memory_from(acct, res["room"]["room_id"], text, res)
        except RoomError as exc:
            raise fail(exc) from exc
        return launch(acct, email, res["room"]["room_id"], res)

    @app.get("/api/me/rooms/resume")
    async def me_room_resume(request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        data = await asyncio.to_thread(store.resume, acct)
        return out_room(data) if data.get("room") else data

    @app.get("/api/me/rooms/{room_id}")
    async def me_room_get(room_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return out_room(await asyncio.to_thread(store.room, acct, room_id, opened=True))
        except RoomError as exc:
            raise fail(exc) from exc

    @app.patch("/api/me/rooms/{room_id}")
    async def me_room_patch(room_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        args = {k: body[k] for k in ("title", "memory_mode", "kind", "model_route") if k in body}
        args.update({k: bool(body[k]) for k in ("pinned", "archived", "team_consent") if k in body})
        try:
            return {"room": await asyncio.to_thread(lambda: store.update_room(acct, room_id, **args))}
        except RoomError as exc:
            raise fail(exc) from exc

    @app.delete("/api/me/rooms/{room_id}")
    async def me_room_delete(room_id: str, request: Request, purge: bool = False) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            data = await asyncio.to_thread(store.room, acct, room_id) if not purge else None
        except RoomError:
            data = None
        try:
            out = await asyncio.to_thread(store.delete_room, acct, room_id, purge=purge)
        except RoomError as exc:
            raise fail(exc) from exc
        for t in (data or {}).get("turns", []):  # 도는 답도 멈춘다(삭제 우선)
            if t.get("status") == "pending":
                runner.stop(t["turn_id"])
        return out

    @app.post("/api/me/rooms/{room_id}/restore")
    async def me_room_restore(room_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return {"room": await asyncio.to_thread(store.restore_room, acct, room_id)}
        except RoomError as exc:
            raise fail(exc) from exc

    @app.put("/api/me/rooms/{room_id}/draft")
    async def me_room_draft(room_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return await asyncio.to_thread(store.set_draft, acct, room_id, str(body.get("text") or ""), str(body.get("parent_id") or ""))
        except RoomError as exc:
            raise fail(exc) from exc

    @app.post("/api/me/rooms/{room_id}/read")
    async def me_room_read(room_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            await asyncio.to_thread(store.mark_read, acct, room_id, str(body.get("turn_id") or ""))
        except RoomError as exc:
            raise fail(exc) from exc
        return {"ok": True}

    @app.get("/api/me/rooms/{room_id}/export")
    async def me_room_export(room_id: str, request: Request) -> PlainTextResponse:
        acct, _ = me(request)
        try:
            md = await asyncio.to_thread(store.export, acct, room_id)
        except RoomError as exc:
            raise fail(exc) from exc
        return PlainTextResponse(md, media_type="text/markdown; charset=utf-8",
                                 headers={"Content-Disposition": 'attachment; filename="room.md"', "Cache-Control": "private, no-store"})

    # ------------------------------------------------------------ 발화 · 갈래
    @app.post("/api/me/rooms/{room_id}/turns", dependencies=[Depends(rate_limited)])
    async def me_room_send(room_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, email = me(request)
        text, parent = str(body.get("text") or ""), str(body.get("parent_id") or "")
        ids, on_issue = asset_args(body)
        rid = rid_of(request, body)
        chosen: list[dict[str, Any]] = []
        if ids:
            try:
                room = (await asyncio.to_thread(store.room, acct, room_id))["room"]
            except RoomError as exc:
                raise fail(exc) from exc
            chosen = await prepare(acct, email, room_id, ids, on_issue, room["model_route"], room["team_consent"])
        try:
            res = await asyncio.to_thread(lambda: store.send(
                acct, room_id, text, parent_id=parent, request_id=rid, assets=chosen,
                body_hash=fingerprint({"text": text, "parent_id": parent, "assets": ids, "on": on_issue}) if rid else ""))
            if chosen and not res.get("repeated"):
                await asyncio.to_thread(assets.bind, acct, [a["asset_id"] for a in chosen], room_id)
            if res["room"]["kind"] != "temp":
                memory_from(acct, room_id, text, res)
        except RoomError as exc:
            raise fail(exc) from exc
        return launch(acct, email, room_id, res)

    @app.get("/api/me/rooms/{room_id}/turns/{turn_id}")
    async def me_room_turn(room_id: str, turn_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return {"turn": with_partial(await asyncio.to_thread(store.turn, acct, room_id, turn_id))}
        except RoomError as exc:
            raise fail(exc) from exc

    @app.post("/api/me/rooms/{room_id}/turns/{turn_id}/regenerate", dependencies=[Depends(rate_limited)])
    async def me_room_regenerate(room_id: str, turn_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, email = me(request)
        ex = [str(x) for x in (body.get("exclude_memory_ids") or []) if isinstance(x, str)][:50]
        exa = [str(x) for x in (body.get("exclude_asset_ids") or []) if isinstance(x, str)][:50]  # 단위 06: 이 자료 빼고 다시
        rid = rid_of(request, body)
        try:
            res = await asyncio.to_thread(lambda: store.regenerate(acct, room_id, turn_id, exclude_memory_ids=ex, exclude_asset_ids=exa,
                                                                   request_id=rid,
                                                                   body_hash=fingerprint({"turn": turn_id, "ex": sorted(ex), "exa": sorted(exa)})
                                                                   if rid else ""))
        except RoomError as exc:
            raise fail(exc) from exc
        return launch(acct, email, room_id, res)

    @app.post("/api/me/rooms/{room_id}/turns/{turn_id}/edit", dependencies=[Depends(rate_limited)])
    async def me_room_edit(room_id: str, turn_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, email = me(request)
        text = str(body.get("text") or "")
        rid = rid_of(request, body)
        try:
            res = await asyncio.to_thread(lambda: store.edit(acct, room_id, turn_id, text, request_id=rid,
                                                             body_hash=fingerprint({"turn": turn_id, "text": text}) if rid else ""))
        except RoomError as exc:
            raise fail(exc) from exc
        return launch(acct, email, room_id, res)

    @app.post("/api/me/rooms/{room_id}/turns/{turn_id}/select")
    async def me_room_select(room_id: str, turn_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return out_room(await asyncio.to_thread(store.select, acct, room_id, turn_id))
        except RoomError as exc:
            raise fail(exc) from exc

    @app.post("/api/me/rooms/{room_id}/turns/{turn_id}/fork")
    async def me_room_fork(room_id: str, turn_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return out_room(await asyncio.to_thread(store.fork, acct, room_id, turn_id))
        except RoomError as exc:
            raise fail(exc) from exc

    @app.post("/api/me/rooms/{room_id}/turns/{turn_id}/stop")
    async def me_room_stop(room_id: str, turn_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            partial = runner.partial.get(turn_id, "")
            stopped = await asyncio.to_thread(store.stop, acct, room_id, turn_id, partial)
        except RoomError as exc:
            raise fail(exc) from exc
        runner.stop(turn_id)
        return {"stopped": stopped}

    # ------------------------------------------------------------ 자료 · 모델 경로 (단위 06)
    from .me_asset_routes import install_assets

    asset_args, prepare = install_assets(app, engine, store=store, assets=assets, runner=runner, me=me, fail=fail,
                                         rate_limited=rate_limited)

    # ------------------------------------------------------------ 기억
    @app.get("/api/me/rooms/{room_id}/memories")
    async def me_room_memories(room_id: str, request: Request) -> dict[str, Any]:
        return await me_room_memory_list(request, room_id)

    # 방 화면이 쓰는 주소. 「모든 곳」 기억은 내 설정 › 내 기억(/api/me/memories)과 같은 저장소를 읽고 쓴다 (ADR 085)
    @app.get("/api/me/room-memories")
    async def me_room_memory_list(request: Request, room_id: str = "") -> dict[str, Any]:
        acct, _ = me(request)
        try:
            items = await asyncio.to_thread(store.list_memories, acct, room_id)
        except RoomError as exc:
            raise fail(exc) from exc
        return {"memories": items, "memory_rev": store.memory_rev(acct)}

    @app.post("/api/me/room-memories")
    async def me_room_memory_add(body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            m = await asyncio.to_thread(lambda: store.add_memory(acct, str(body.get("text") or ""), scope=str(body.get("scope") or "room"),
                                                                 room_id=str(body.get("room_id") or ""),
                                                                 source_turn_id=str(body.get("source_turn_id") or "")))
        except RoomError as exc:
            raise fail(exc) from exc
        return {"memory": m, "memory_rev": store.memory_rev(acct)}

    @app.patch("/api/me/room-memories/{memory_id}")
    async def me_room_memory_patch(memory_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        args: dict[str, Any] = {k: str(body[k]) for k in ("text", "scope", "room_id") if k in body}
        if "active" in body:
            args["active"] = bool(body["active"])
        try:
            m = await asyncio.to_thread(lambda: store.update_memory(acct, memory_id, **args))
        except RoomError as exc:
            raise fail(exc) from exc
        return {"memory": m, "memory_rev": store.memory_rev(acct)}

    @app.delete("/api/me/room-memories/{memory_id}")
    async def me_room_memory_forget(memory_id: str, request: Request, undo: bool = False) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return await asyncio.to_thread(lambda: store.forget_memory(acct, memory_id, undo=undo))
        except RoomError as exc:
            raise fail(exc) from exc

    @app.delete("/api/me/room-memories")
    async def me_room_memory_forget_all(request: Request, room_id: str = "") -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return await asyncio.to_thread(store.forget_all_memories, acct, room_id)
        except RoomError as exc:
            raise fail(exc) from exc

    return store
