"""Platform 4.93.0 · 운영 전환 · 사용자 복구 · 측정 주소 (RD-AX 5.0 작업 단위 14, ADR 095).

본인
- GET  /api/me/rollout            : 나에게 멈춘 기능 · 화면 세대(5.0 / 이전). 다른 사람의 명단 · 사유는 보내지 않는다.
- PUT  /api/me/rollout/ui         : {classic: bool} 이전 화면으로 · 5.0 화면으로. 표시 선택일 뿐 자료는 옮기지 않는다.
- GET  /api/me/recovery           : 이전 과제 · 보존된 5.0 대화 · 남은 초안 · 작업의 건수(복구 안내 카드).
- POST /api/me/rooms/keep         : 이전 화면의 임시 대화를 본인이 고를 때 개인방 하나로 보관(개인방 쓰기 스위치를 따른다).

관리(manage_users_permissions)
- GET  /api/admin/rollout                 : 스위치 · 시범 명단 · 중지 징후 표 · 최근 변경
- PUT  /api/admin/rollout/switches/{key}  : {state: on|pilot|off, reason}
- PUT  /api/admin/rollout/pilot           : {emails: [...]}
- POST /api/admin/rollout/signals         : {signal, note} 중지 징후 보고 → 해당 경로만 끈다
- GET  /api/admin/rollout/metrics?days=14 : 17.1 · 17.2 지표, 추천 비교 고정값, 23 평가 기록 연결
- GET  /api/admin/rollout/audit           : 과제마다 지금 읽는 길로 열리는지(이전 과제 열람 점검)
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Optional

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from . import rollout_audit, rollout_metrics
from .me_rooms import RoomError
from .request_numbers import fingerprint, pick
from .rollout import DRAFT_MAX_BYTES, SIGNALS, SWITCHES, Paused, RolloutStore


def paused_response(exc: Paused) -> JSONResponse:
    return JSONResponse(exc.body(), status_code=423)


class RolloutGate:
    """멈춘 기능의 쓰기 요청을 라우트에 닿기 전에 돌려보낸다. 보낸 JSON 본문은 그 사람에게 그대로 돌려준다(저장 안 함).
    로그인 확인(Cloudflare Access) 안쪽에 두어 계정을 알고 판정한다. 읽기 · 예외 경로 · 연결 없는 주소는 그대로 통과한다."""

    def __init__(self, app: Any, store_of: Callable[[], Optional[RolloutStore]], who: Callable[[dict], str]):
        self.app = app
        self.store_of = store_of
        self.who = who

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH", "DELETE"):
            return await self.app(scope, receive, send)
        store = self.store_of()
        if store is None or store.match(scope["method"], scope["path"]) is None:
            return await self.app(scope, receive, send)
        try:
            email = self.who(scope) or ""
        except Exception:  # noqa: BLE001 — 계정을 모르면 pilot 에서는 막히고 on 에서는 통과한다
            email = ""
        key = store.blocked(scope["method"], scope["path"], email)
        if key is None:
            return await self.app(scope, receive, send)
        store.count_blocked(key)
        draft = await self._draft(scope, receive)
        response = paused_response(Paused(key, draft))
        await response(scope, receive, send)

    @staticmethod
    async def _draft(scope: dict, receive: Any) -> Any:
        """보낸 내용을 그대로 돌려줄 수 있으면 돌려준다. JSON 만, 크기 한도 안에서만. 파일 업로드는 돌려주지 않는다."""
        ctype = dict(scope.get("headers") or []).get(b"content-type", b"").decode("latin-1").lower()
        body, more = b"", True
        while more:
            msg = await receive()
            if msg["type"] != "http.request":
                break
            body += msg.get("body", b"")
            more = msg.get("more_body", False)
            if len(body) > DRAFT_MAX_BYTES:
                return None
        if "application/json" not in ctype or not body:
            return None
        try:
            return json.loads(body)
        except ValueError:
            return None


def install(app: Any, engine: Any, *, ctx_of: Callable[[Request], Any], identity: Callable[[Any], str],
            need: Callable[[str], Any], audit: Callable[..., None], rate_limited: Any) -> None:
    store: RolloutStore = engine.rollout
    admin = [Depends(need("manage_users_permissions"))]

    def me(request: Request) -> str:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
        email = identity(ctx)
        if not email:
            raise HTTPException(403, "로그인한 팀원만 쓸 수 있습니다.")
        return email

    # ------------------------------------------------------------ 본인
    @app.get("/api/me/rollout")
    async def my_rollout(request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
        return store.for_user(identity(ctx) or "")

    @app.put("/api/me/rollout/ui")
    async def set_my_ui(body: dict[str, Any], request: Request) -> dict[str, Any]:
        email = me(request)
        if not isinstance(body.get("classic"), bool):
            raise HTTPException(400, "classic 은 true 또는 false 로 보내 주세요.")
        out = await asyncio.to_thread(store.set_ui_choice, email, body["classic"])
        engine.events.broadcast({"type": "settings_changed", "kind": "ui", "owner": email})
        return out

    @app.get("/api/me/recovery")
    async def my_recovery(request: Request) -> dict[str, Any]:
        """복구 안내: 이전 과제를 열 수 있는지, 5.0 에서 만든 대화 · 초안 · 작업이 남아 있는지 건수만."""
        email = me(request)
        ctx = ctx_of(request)
        from .project_status import status_list, viewer_of

        viewer = viewer_of(engine, ctx, via="web", email=email)
        st = await asyncio.to_thread(status_list, engine, viewer, scope="visible", include_test=False, include_archived=True)
        rooms = getattr(app.state, "me_rooms", None)
        room_n = trash_n = 0
        if rooms is not None and viewer.account:
            room_n = len(await asyncio.to_thread(rooms.store.list_rooms, viewer.account))
            trash_n = len(await asyncio.to_thread(rooms.store.list_rooms, viewer.account, view="trash"))
        drafts = getattr(engine, "drafts", None)
        draft_n = 0
        if drafts is not None and viewer.account:
            try:
                draft_n = len(await asyncio.to_thread(drafts.list, viewer.account))
            except Exception:  # noqa: BLE001
                draft_n = 0
        jobs = engine.bgjobs.for_owner(email, visible=viewer.allowed)
        return {"projects": st.get("count", 0), "rooms": room_n, "rooms_in_trash": trash_n, "edit_drafts": draft_n,
                "jobs": {"running": sum(1 for j in jobs if j["status"] == "running"),
                         "unseen_results": sum(1 for j in jobs if j["status"] == "done" and not j.get("seen_at"))},
                **store.for_user(email)}

    @app.post("/api/me/rooms/keep", dependencies=[Depends(rate_limited)])
    async def keep_conversation(body: dict[str, Any], request: Request) -> dict[str, Any]:
        email = me(request)
        runner = getattr(app.state, "me_rooms", None)
        if runner is None:
            raise HTTPException(503, "나의 워크스페이스가 준비되지 않았습니다.")
        acct = engine.ops.account_id(email)
        turns = body.get("turns")
        if not isinstance(turns, list):
            raise HTTPException(400, "turns 는 목록으로 보내 주세요.")
        rid = pick(request.headers, body)
        try:
            return await asyncio.to_thread(runner.store.keep_conversation, acct, turns, title=str(body.get("title") or ""),
                                           request_id=rid, body_hash=fingerprint({"turns": turns}) if rid else "")
        except RoomError as exc:
            raise HTTPException(exc.status, exc.detail()) from None

    # ------------------------------------------------------------ 관리
    @app.get("/api/admin/rollout", dependencies=admin)
    async def rollout_overview() -> dict[str, Any]:
        return await asyncio.to_thread(store.overview)

    @app.put("/api/admin/rollout/switches/{key}", dependencies=admin)
    async def rollout_set(key: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        if key not in SWITCHES:
            raise HTTPException(404, "없는 기능입니다.")
        by = identity(ctx_of(request)) or "local"
        try:
            out = await asyncio.to_thread(store.set_state, key, str(body.get("state") or ""), by=by, reason=str(body.get("reason") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        audit(request, "운영 전환 스위치", "", f"{key}={out['state']}")
        engine.events.broadcast({"type": "settings_changed", "kind": "rollout"})
        return out

    @app.put("/api/admin/rollout/pilot", dependencies=admin)
    async def rollout_pilot(body: dict[str, Any], request: Request) -> dict[str, Any]:
        emails = body.get("emails")
        if not isinstance(emails, list):
            raise HTTPException(400, "emails 는 목록으로 보내 주세요.")
        try:
            out = await asyncio.to_thread(store.set_pilot, [str(e) for e in emails], by=identity(ctx_of(request)) or "local")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        audit(request, "운영 전환 시범 명단", "", f"{len(out)}명")
        engine.events.broadcast({"type": "settings_changed", "kind": "rollout"})
        return {"pilot": out}

    @app.post("/api/admin/rollout/signals", dependencies=admin)
    async def rollout_signal(body: dict[str, Any], request: Request) -> dict[str, Any]:
        signal = str(body.get("signal") or "")
        if signal not in SIGNALS:
            raise HTTPException(400, "알 수 없는 중지 징후입니다.")
        out = await asyncio.to_thread(store.report_signal, signal, by=identity(ctx_of(request)) or "local",
                                      note=str(body.get("note") or ""))
        audit(request, "운영 전환 중지 징후", "", f"{signal}: {', '.join(out['turned_off']) or '이미 꺼짐'}")
        engine.events.broadcast({"type": "settings_changed", "kind": "rollout"})
        return out

    @app.get("/api/admin/rollout/metrics", dependencies=admin)
    async def rollout_metrics_view(days: int = rollout_metrics.DAYS_DEFAULT) -> dict[str, Any]:
        return await asyncio.to_thread(rollout_metrics.measure, engine, days=days)

    @app.get("/api/admin/rollout/audit", dependencies=admin)
    async def rollout_audit_view() -> dict[str, Any]:
        snap = await asyncio.to_thread(rollout_audit.safe_snapshot, engine)
        not_open = [{"project_id": p["project_id"], "error": p["error"]} for p in snap["projects"]
                    if not p["opens"] or p["status_opens"] is False]
        return {"at": snap.get("at", ""), "summary": snap["summary"], "counts": snap["counts"], "not_open": not_open,
                "error": snap.get("error", "")}
