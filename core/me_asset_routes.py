"""Platform 4.85.0 · 개인방 자료 · 모델 경로 주소 (RD-AX 5.0 작업 단위 06, ADR 085).

/api/me/assets · /api/me/assets/table · /api/me/ai-routes · /api/me/rooms/preview. 모두 로그인한 본인의 불변 계정 번호로만 읽고 쓴다.
남의 자료는 404 한 문장. 자료 본문(읽은 글)은 화면으로 보내지 않는다 — 상태 · 읽은 범위 문장 · 표시본만 보낸다.

보내기 전 검사(prepare): 준비 안 된 자료 · 열지 못한 자료 · 그림을 받지 않는 경로 · 회사 정책 제한을 409 와 고를 수 있는 선택으로 돌려준다.
고르면(on_issue) 그 선택대로 빼거나 이름만 보낸다. 준비되면 보내기는 화면이 자료가 준비될 때까지 기다렸다 다시 보낸다.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import logging
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import HTTPException, Request
from fastapi.responses import Response

from . import me_ai_route as air
from .me_assets import MAX_BYTES, MAX_PASTE, USABLE, AssetError, AssetStore
from .me_rooms import RoomError, RoomStore

log = logging.getLogger(__name__)

ON_ISSUE = ("", "without", "name_only")
NOT_READY = ("checking", "reading")


def decode_data_url(data_url: str) -> bytes:
    head, _, payload = str(data_url or "").partition(",")
    if not head.startswith("data:") or ";base64" not in head:
        raise AssetError("파일을 읽을 수 없습니다. 다시 올려 주세요.", 400, "bad_payload")
    if len(payload) > MAX_BYTES * 4 // 3 + 16:
        raise AssetError("파일이 너무 큽니다(15MB 이하).", 413, "too_large")
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise AssetError("파일을 읽을 수 없습니다. 다시 올려 주세요.", 400, "bad_payload") from None


def install_assets(app: Any, engine: Any, *, store: RoomStore, assets: AssetStore, runner: Any, me: Callable[[Request], tuple[str, str]],
                   fail: Callable[[RoomError], HTTPException], rate_limited: Callable[..., Any]
                   ) -> tuple[Callable[[dict[str, Any]], tuple[list[str], str]], Callable[..., Any]]:
    from fastapi import Depends

    tasks: set[asyncio.Task[Any]] = set()

    def afail(exc: AssetError) -> HTTPException:
        return HTTPException(exc.status, exc.detail() if exc.status in (409, 422) else str(exc))

    def read_later(asset_id: str) -> None:
        """검사 중 → 읽는 중 → 결과를 서버가 이어서 한다. 화면은 자료 번호로 상태를 읽는다(방 전체를 막지 않음)."""
        t = asyncio.get_running_loop().create_task(asyncio.to_thread(assets.process, asset_id))
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    def room_ok(acct: str, room_id: str) -> None:
        if room_id:
            try:
                store.room(acct, room_id)
            except RoomError as exc:
                raise fail(exc) from exc

    def asset_args(body: dict[str, Any]) -> tuple[list[str], str]:
        ids = [str(x) for x in (body.get("asset_ids") or []) if isinstance(x, str) and x][:20]
        on = str(body.get("on_issue") or "")
        if on not in ON_ISSUE:
            raise HTTPException(400, "자료 처리 방식이 올바르지 않습니다.")
        return list(dict.fromkeys(ids)), on

    def routes(email: str) -> tuple[dict[str, Any], dict[str, Any]]:
        return runner.route_facts(email)

    def judge(acct: str, email: str, room_id: str, ids: list[str], on_issue: str, mode: str, consent: bool
              ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        """보낼 자료 · 뺀 자료 · 경로 판정. 고를 것이 남았으면 AssetError(409)."""
        rows = assets.rows(acct, ids)
        if len(rows) != len(ids):
            raise AssetError("자료를 찾지 못했습니다. 지웠거나 다른 계정의 자료입니다. 목록을 새로 고쳐 주세요.", 404, "not_found")
        for a in rows:
            if a["room_id"] and a["room_id"] != room_id:
                raise AssetError(f"다른 방의 자료입니다: {a['name']}", 409, "other_room")
        personal, team = routes(email)
        dec = air.decide(mode, personal, team, team_consent=consent)
        chosen, dropped = [], []
        waiting = [a for a in rows if a["status"] in NOT_READY]
        failed = [a for a in rows if a["status"] == "failed"]
        images = [a for a in rows if a["kind"] == "image" and a["status"] in USABLE]
        blocked = [a for a in rows if a["kind"] not in ("image", "engineering") and a["status"] in USABLE] \
            if dec["path"] == "personal" and not air.files_to_personal_allowed() else []
        if waiting and on_issue != "without":
            raise AssetError("아직 읽는 중인 자료가 있습니다. 준비되면 보내거나, 그 자료를 빼고 보낼 수 있습니다.", 409, "assets_not_ready",
                             {"asset_ids": [a["asset_id"] for a in waiting], "options": ["send_when_ready", "send_without"]})
        if failed and on_issue != "without":
            raise AssetError("열지 못한 자료가 있습니다. 그 파일만 다시 올리거나, 빼고 보낼 수 있습니다.", 409, "assets_failed",
                             {"asset_ids": [a["asset_id"] for a in failed], "options": ["retry", "send_without"]})
        if images and not dec.get("image_input") and on_issue not in ("without", "name_only"):
            opts = ["name_only", "send_without"] + (["use_team"] if team.get("available") and team.get("image_input") else [])
            raise AssetError("지금 고른 경로는 그림을 받지 않습니다. 그림은 파일 이름만 보내거나 빼고 보낼 수 있습니다.", 409, "image_unsupported",
                             {"asset_ids": [a["asset_id"] for a in images], "options": opts, "route_label": dec["label"]})
        if blocked and on_issue not in ("without", "name_only"):
            raise AssetError("회사 정책상 개인 모델에는 파일 내용을 보내지 않습니다. 이름만 보내거나 빼고 보낼 수 있습니다.", 409, "files_blocked",
                             {"asset_ids": [a["asset_id"] for a in blocked], "options": ["name_only", "send_without"]})
        img_ids = {a["asset_id"] for a in images} if not dec.get("image_input") else set()
        blk_ids = {a["asset_id"] for a in blocked}
        name_only = (img_ids | blk_ids) if on_issue == "name_only" else set()
        for a in rows:
            if a["status"] in NOT_READY or a["status"] == "failed":
                dropped.append(a)
                continue
            if on_issue == "without" and a["asset_id"] in (img_ids | blk_ids):
                dropped.append(a)
                continue
            out = assets.out(a)
            out["send"] = "name" if (a["asset_id"] in name_only or a["kind"] == "engineering") else "content"
            chosen.append(out)
        return chosen, [assets.out(a) for a in dropped], dec

    async def prepare(acct: str, email: str, room_id: str, ids: list[str], on_issue: str, mode: str, consent: bool) -> list[dict[str, Any]]:
        try:
            chosen, _dropped, _dec = await asyncio.to_thread(judge, acct, email, room_id, ids, on_issue, mode, consent)
        except AssetError as exc:
            raise afail(exc) from exc
        return chosen

    # ------------------------------------------------------------ 내 AI 경로
    @app.get("/api/me/ai-routes")
    async def me_ai_routes(request: Request) -> dict[str, Any]:
        """방에서 고를 수 있는 경로와 각 판정. 요청을 보내지 않는다. 비밀 · 계정 이름은 싣지 않는다."""
        _, email = me(request)
        personal, team = await asyncio.to_thread(routes, email)
        modes = []
        for m in air.MODES:
            if m == "team" and not team.get("enabled"):
                continue
            d = air.decide(m, personal, team, team_consent=True)
            modes.append({"id": m, "label": air.MODE_LABEL[m], "available": d["ok"], "reason": d["reason"],
                          "reason_label": air.STATE_LABEL.get(d["reason"], air.RECOVERY.get(d["reason"], {}).get("text", "")) if d["reason"] else "",
                          "image_input": bool(d.get("image_input"))})
        return {"personal": personal, "team": team, "modes": modes, "files_to_personal": air.files_to_personal_allowed(),
                "actions": air.ACTION_LABEL, "checked_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}

    # ------------------------------------------------------------ 자료
    @app.post("/api/me/assets", dependencies=[Depends(rate_limited)])
    async def me_asset_upload(body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        room_id = str(body.get("room_id") or "")
        room_ok(acct, room_id)
        try:
            raw = decode_data_url(str(body.get("data_url") or ""))
            a = await asyncio.to_thread(lambda: assets.create(acct, str(body.get("name") or ""), raw, room_id=room_id))
        except AssetError as exc:
            raise afail(exc) from exc
        read_later(a["asset_id"])
        return {"asset": a}

    @app.post("/api/me/assets/table", dependencies=[Depends(rate_limited)])
    async def me_asset_table(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """붙여 넣은 표 → 자료 하나(TSV/CSV). 표 모양을 유지하고 「3열 12행」처럼 읽은 범위를 남긴다."""
        acct, _ = me(request)
        room_id = str(body.get("room_id") or "")
        room_ok(acct, room_id)
        text = str(body.get("text") or "")
        if not text.strip():
            raise HTTPException(400, "붙여 넣은 표가 비어 있습니다.")
        if len(text) > MAX_PASTE:
            raise HTTPException(413, f"붙여 넣은 표가 너무 깁니다({MAX_PASTE:,}자 이하). 파일로 올려 주세요.")
        ext = "tsv" if "\t" in text.split("\n", 1)[0] else "csv"
        stamp = datetime.now().strftime("%H%M")
        try:
            a = await asyncio.to_thread(lambda: assets.create(acct, f"붙여넣은 표 {stamp}.{ext}", text.encode("utf-8"), room_id=room_id,
                                                              source="paste"))
        except AssetError as exc:
            raise afail(exc) from exc
        read_later(a["asset_id"])
        return {"asset": a}

    @app.get("/api/me/assets")
    async def me_asset_list(request: Request, room_id: str = "", unattached: bool = False) -> dict[str, Any]:
        acct, _ = me(request)
        room_ok(acct, room_id)
        return {"assets": await asyncio.to_thread(lambda: assets.list(acct, room_id, unattached=unattached))}

    @app.get("/api/me/assets/{asset_id}")
    async def me_asset_get(asset_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return {"asset": await asyncio.to_thread(assets.get, acct, asset_id)}
        except AssetError as exc:
            raise afail(exc) from exc

    @app.post("/api/me/assets/{asset_id}/retry", dependencies=[Depends(rate_limited)])
    async def me_asset_retry(asset_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """실패한 파일만 다시: 새 파일을 주면 같은 번호의 새 판으로 바꾸고, 없으면 같은 파일을 다시 읽는다."""
        acct, _ = me(request)
        try:
            if body.get("data_url"):
                raw = decode_data_url(str(body["data_url"]))
                a = await asyncio.to_thread(lambda: assets.replace(acct, asset_id, str(body.get("name") or ""), raw))
            else:
                a = await asyncio.to_thread(assets.get, acct, asset_id)
        except AssetError as exc:
            raise afail(exc) from exc
        read_later(asset_id)
        return {"asset": a}

    @app.delete("/api/me/assets/{asset_id}")
    async def me_asset_delete(asset_id: str, request: Request) -> dict[str, Any]:
        acct, _ = me(request)
        try:
            return await asyncio.to_thread(assets.delete, acct, asset_id)
        except AssetError as exc:
            raise afail(exc) from exc

    @app.get("/api/me/assets/{asset_id}/file")
    async def me_asset_file(asset_id: str, request: Request, display: bool = False) -> Response:
        """원본 열기(인용 위치 확인). 그림은 표시본(촬영 정보 없음)을 바로 보이고, 나머지는 내려받기로만 준다."""
        acct, _ = me(request)
        try:
            a = await asyncio.to_thread(assets.row, acct, asset_id)
        except AssetError as exc:
            raise afail(exc) from exc
        headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
        if display:
            p = assets.display_path_of(a)
            if not a["has_display"] or not p.is_file():
                raise HTTPException(404, "표시본이 없습니다.")
            return Response(await asyncio.to_thread(p.read_bytes), media_type="image/png", headers=headers)
        p = assets.path_of(a)
        if not p.is_file():
            raise HTTPException(404, "파일이 없습니다.")
        headers["Content-Disposition"] = f"attachment; filename=\"asset.{a['ext']}\"; filename*=UTF-8''" + _quote(a["name"])
        return Response(await asyncio.to_thread(p.read_bytes), media_type="application/octet-stream", headers=headers)

    # ------------------------------------------------------------ 보내기 전 미리보기 (4.4 모델 변경 시 전달 목록 확인)
    @app.post("/api/me/rooms/preview")
    async def me_room_preview(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """이 질문이 어디로 무엇을 보내는지: 경로 · 보낼 자료와 방식 · 뺄 자료 · 이전 대화 수. 요청은 보내지 않는다."""
        acct, email = me(request)
        room_id = str(body.get("room_id") or "")
        ids, on_issue = asset_args(body)
        mode, consent, turns, mems = "mine", False, 0, 0
        if room_id:
            try:
                data = await asyncio.to_thread(store.room, acct, room_id)
            except RoomError as exc:
                raise fail(exc) from exc
            mode, consent = data["room"]["model_route"], data["room"]["team_consent"]
            turns = sum(1 for t in data["turns"] if t["status"] == "done")
            mems = len(await asyncio.to_thread(store.memories_for, acct, data["room"]))
        mode = str(body.get("model_route") or mode)
        if body.get("team_consent") is not None:
            consent = bool(body.get("team_consent"))
        issue: dict[str, Any] = {}
        try:
            chosen, dropped, dec = await asyncio.to_thread(judge, acct, email, room_id, ids, on_issue, mode, consent)
        except AssetError as exc:
            if exc.status == 404:
                raise afail(exc) from exc
            issue = exc.detail()
            chosen, dropped, dec = [], [], air.decide(mode, *(await asyncio.to_thread(routes, email)), team_consent=consent)
        return {"route": {"mode": mode, "label": dec["label"], "ok": dec["ok"], "path": dec["path"], "reason": dec["reason"],
                          "image_input": bool(dec.get("image_input")),
                          "recovery": air.RECOVERY.get(dec["reason"], {}).get("text", "") if dec["reason"] else ""},
                "files": [{k: a[k] for k in ("asset_id", "name", "kind_label", "status_label", "summary", "send")} for a in chosen],
                "dropped": [{k: a[k] for k in ("asset_id", "name", "status_label")} for a in dropped],
                "issue": issue, "history_turns": min(turns, 8), "memories": mems, "shared_with_team": False}

    return asset_args, prepare


def _quote(name: str) -> str:
    from urllib.parse import quote

    return quote(name, safe="")
