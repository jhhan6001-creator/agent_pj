"""Platform 4.90.0 · 팀에 제안: 공유 사본 주소 (RD-AX 5.0 작업 단위 07, ADR 092).

- `POST /api/me/handoffs/preview`        고른 문장 · 표시한 그림 영역 · 받는 아이디어방 → 받는 화면 그대로, 확인 번호, 강조 문구, 비슷한 의견
- `GET  /api/me/handoffs/previews/{id}/files/{n}`   받을 그림 사본(본인만, 보내기 전)
- `POST /api/me/handoffs/{preview_id}/submit`      확인 번호로 한 번 접수 → 사본 번호(S-n) · 의견 번호
- `GET  /api/me/handoffs`                          내 전달 기록(방별). 목적지 권한을 잃으면 팀 상세를 숨긴다
- `POST /api/me/handoffs/{handoff_id}/withdraw`    내 사본 철회(팀 기록은 철회 표시로 남는다)
- `GET  /api/projects/{pid}/shares/{sid}`          팀 쪽 사본 보기(과제 권한). 개인방 · 발화 번호는 싣지 않는다

개인 쪽 판정은 data_scope(personal) 한 곳, 팀 쪽은 과제 열람 규칙(team_submitted)이다. 주소나 본문의 계정값은 받지 않는다.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from fastapi import HTTPException, Request
from fastapi.responses import Response

from . import data_scope as ds
from .me_assets import USABLE, AssetError
from .me_rooms import RoomError
from .me_share import (DEST_KINDS, FIELDS, LEARN, MAX_IMAGES, MAX_TITLE, Draft, ShareError, ShareStore, clean_fields, crop_image, duplicates,
                       scan, split_sentences, squash, verify_quotes)

log = logging.getLogger(__name__)


def install(app: Any, engine: Any, *, ctx_of: Callable[[Request], Any], identity: Callable[[Any], str],
            ensure_visible: Callable[[Request, str], Any], project_filter: Callable[[Any], Callable[[str], bool]],
            project_names: Callable[[], dict[str, str]], audit: Callable[..., None], rate_limited: Callable[..., Any]) -> ShareStore:
    from fastapi import Depends

    store: ShareStore = getattr(engine, "me_share", None) or ShareStore(engine.settings.db_path)
    engine.me_share = store
    if store.proposals is None:
        store.proposals = getattr(engine, "proposals", None)  # 단위 08: 과제 목적지는 제안 저장소로 접수한다(ADR 093)
    rollout = getattr(engine, "rollout", None)
    if store.project_gate is None and rollout is not None:  # 4.93.0 (단위 14, ADR 095): 과제 목적지는 「과제 반영 제안」 스위치를 따른다
        store.project_gate = lambda email: rollout.gate("proposals", email)
    rooms = getattr(engine, "me_rooms", None)
    if rooms is not None and store.purge_room not in rooms.purge_hooks:
        rooms.purge_hooks.append(store.purge_room)  # 방 영구 삭제 · 계정 정리 → 본인 전달 기록 · 준비 중 사본만 지운다

    def me(request: Request) -> tuple[str, str, Any]:
        ctx = ctx_of(request)
        email = identity(ctx)
        acct = engine.ops.account_id(email) if email else ""
        if not ds.decide(ds.subject_of(ctx, acct), ds.Resource("personal", owner=acct), "share").allowed:
            raise HTTPException(403, "로그인한 활성 계정만 팀에 제안할 수 있습니다.")
        return acct, email, ctx

    def can_view_of(ctx: Any, acct: str) -> Callable[[str], bool]:
        rule = project_filter(ctx)
        subject = ds.subject_of(ctx, acct)
        return lambda pid: bool(pid) and ds.decide(subject, ds.Resource("team_submitted", project_id=pid), "read",
                                                   can_view_project=rule).allowed

    def is_private(pid: str) -> bool:
        try:
            return pid in engine.ops.private_projects()
        except Exception:  # noqa: BLE001
            return False

    def name_of(pid: str) -> str:
        try:
            return project_names().get(pid) or pid
        except Exception:  # noqa: BLE001
            return pid

    def sfail(exc: Exception) -> HTTPException:
        status = getattr(exc, "status", 400)
        detail = exc.detail() if hasattr(exc, "detail") and status in (409, 422) else str(exc)
        return HTTPException(status, detail)

    def build(acct: str, ctx: Any, body: dict[str, Any]) -> Draft:
        """선택 자료 → 확정할 사본. 발화 · 그림은 본인 방의 것만, 받는 곳은 지금 볼 수 있는 아이디어방만."""
        room_id, turn_id = str(body.get("room_id") or ""), str(body.get("turn_id") or "")
        pid = str(body.get("project_id") or "")
        dest = str(body.get("dest_kind") or "idea")
        proposals = getattr(engine, "proposals", None)
        if dest not in DEST_KINDS or (dest == "project" and proposals is None):
            raise ShareError("지금은 아이디어방으로만 보낼 수 있습니다.", 400, "dest_unsupported")
        rooms_store = engine.me_rooms
        try:
            turn = rooms_store.turn(acct, room_id, turn_id)
            room = rooms_store.room(acct, room_id)
        except RoomError as exc:
            raise ShareError(str(exc), exc.status, exc.code) from exc
        if room["room"]["kind"] == "temp":
            raise ShareError("임시 대화는 팀에 보낼 수 없습니다. 일반 방으로 옮긴 뒤 보내 주세요.", 409, "temp_room")
        if turn["status"] != "done":
            raise ShareError("끝난 답변에서만 고를 수 있습니다.", 409, "turn_not_done")
        if not pid or not can_view_of(ctx, acct)(pid):
            raise ShareError("받을 곳을 찾을 수 없거나 볼 권한이 없습니다." if dest == "project" else "받을 아이디어방을 찾을 수 없거나 볼 권한이 없습니다.",
                             404, "dest_not_found")
        stage = store.idea_stage(pid)
        if dest == "idea" and stage not in ("IDEA", "INCUBATING"):
            raise ShareError("정식 과제로 넘어간 곳입니다. 진행 중인 아이디어방을 고르세요.", 409, "not_idea_room")
        if dest == "project" and stage in ("IDEA", "INCUBATING"):
            raise ShareError("아직 아이디어방입니다. 아이디어방으로 보내 주세요.", 409, "not_project")
        target: dict[str, Any] = {}
        changes: list[dict[str, Any]] = []
        if dest == "project":
            from .proposals import ProposalError

            try:  # 반영 위치와 바꿀 값은 서버가 지금 기준판에서 다시 읽는다(화면이 보낸 이전 값은 믿지 않는다)
                target = proposals._clean_target(pid, body.get("target") or {"kind": "inbox", "label": "검토할 제안(위치 미정)"})
                changes = proposals._clean_changes(body.get("changes") or [], target)
            except ProposalError as exc:
                raise ShareError(str(exc), exc.status, exc.code) from exc
        quotes = verify_quotes(turn["content"], body.get("quotes") or [])
        fields = clean_fields(body.get("fields"), FIELDS)
        learn = clean_fields(body.get("learn"), LEARN, 300)
        title = squash(body.get("title") or "")[:MAX_TITLE] or (quotes[0][:MAX_TITLE] if quotes else "")
        mode = "attach" if str(body.get("mode") or "new") == "attach" and dest == "idea" else "new"
        parent = None
        if mode == "attach":
            try:
                parent = int(body.get("note_id") or 0)
            except (TypeError, ValueError):
                parent = 0
            n = store.idea_note(pid, parent) if parent else None
            if n is None or n.get("withdrawn_at"):
                raise ShareError("붙일 의견을 찾지 못했습니다. 목록을 새로 고쳐 주세요.", 404, "target_not_found")
        images_in = list(body.get("images") or [])
        if len(images_in) > MAX_IMAGES:
            raise ShareError(f"그림은 {MAX_IMAGES}장까지 보낼 수 있습니다.", 400, "too_many_images")
        if not (quotes or any(fields.values()) or images_in):
            raise ShareError("보낼 문장이나 그림 영역을 하나 이상 고르세요.", 400, "empty")
        if not title:
            raise ShareError("제목을 적어 주세요.", 400, "no_title")
        assets = engine.me_assets
        crops, sizes = [], []
        for item in images_in:
            aid = str((item or {}).get("asset_id") or "")
            try:
                a = assets.row(acct, aid)
            except AssetError as exc:
                raise ShareError(str(exc), exc.status, exc.code) from exc
            if a["room_id"] != room_id or a["kind"] != "image" or a["status"] not in USABLE or not a["has_display"]:
                raise ShareError(f"이 방의 그림만 보낼 수 있습니다: {a['name']}", 409, "image_not_usable")
            raw = assets.display_path_of(a).read_bytes()
            png, w, h = crop_image(raw, item.get("rect") or {"x": 0, "y": 0, "w": 1, "h": 1}, item.get("masks") or [])
            crops.append(png)
            sizes.append((w, h))
        path_turns = room.get("turns") or []
        chosen_ids = {str((i or {}).get("asset_id")) for i in images_in}
        room_assets = assets.list(acct, room_id)
        excluded = {
            "other_turns": max(0, len(path_turns) - 1),
            "unselected_sentences": max(0, len(split_sentences(turn["content"])) - len(quotes)),
            "memories": len(turn.get("memory_ids") or []),
            "original_images": len(chosen_ids),
            "other_files": len([x for x in room_assets if x["asset_id"] not in chosen_ids]),
        }
        private = is_private(pid)
        audience = {"private": private,
                    "label": "이 비공개 과제에 참여한 팀원" if private else "이 과제를 볼 수 있는 팀원"}
        return Draft(owner=acct, room_id=room_id, turn_id=turn_id, project_id=pid, project_name=name_of(pid), mode=mode,
                     parent_note_id=parent, title=title, fields=fields, quotes=quotes, learn=learn,
                     team_learning=bool(body.get("team_learning")), allow_contacts=bool(body.get("allow_contacts")),
                     audience=audience, images=crops, image_sizes=sizes, excluded=excluded, dest_kind=dest, target=target, changes=changes)

    def preview_sync(acct: str, ctx: Any, body: dict[str, Any]) -> dict[str, Any]:
        d = build(acct, ctx, body)
        rule = can_view_of(ctx, acct)
        others = {}
        for pid, nm in (project_names() or {}).items():
            if pid != d.project_id and nm and nm != d.project_name and rule(pid):
                others[nm] = nm
        parts = {"title": d.title, **{f"fields.{k}": v for k, v in d.fields.items()},
                 **{f"quotes.{i}": q for i, q in enumerate(d.quotes)}, **{f"learn.{k}": v for k, v in d.learn.items()}}
        flags = scan(parts, other_projects=others, learn_keys=[f"learn.{k}" for k, _ in LEARN])
        text = " ".join([d.title, *d.fields.values(), *d.quotes])
        if d.dest_kind == "project":  # 단위 08: 같은 과제의 열린 제안과 견주고, 반영 위치 후보(최대 3)를 같이 보인다
            props = engine.proposals
            opened = [{"id": x["number"], "body": f"{x['title']}\n{x['proposed_text']}", "author_name": x["proposer_name"],
                       "created_at": x["created_at"]} for x in props.list(d.project_id, status="open")]
            out = store.save_preview(d, flags, duplicates(text, opened))
            out["placements"] = props.placements(d.project_id, text)
            return out
        dups = duplicates(text, store.idea_notes(d.project_id))
        return store.save_preview(d, flags, dups)

    # ------------------------------------------------------------ 미리보기 · 보내기
    @app.post("/api/me/handoffs/preview", dependencies=[Depends(rate_limited)])
    async def me_handoff_preview(body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, _, ctx = me(request)
        try:
            out = await asyncio.to_thread(preview_sync, acct, ctx, body)
        except ShareError as exc:
            raise sfail(exc) from exc
        for f in out["recipient_view"]["files"]:
            f["url"] = f"/api/me/handoffs/previews/{out['preview_id']}/files/{f['n']}"
        return out

    @app.get("/api/me/handoffs/previews/{preview_id}/files/{n}")
    async def me_handoff_preview_file(preview_id: str, n: int, request: Request) -> Response:
        acct, _, _ = me(request)
        try:
            raw = await asyncio.to_thread(store.preview_file, acct, preview_id, n)
        except ShareError as exc:
            raise sfail(exc) from exc
        return Response(raw, media_type="image/png", headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @app.post("/api/me/handoffs/{preview_id}/submit", dependencies=[Depends(rate_limited)])
    async def me_handoff_submit(preview_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, email, ctx = me(request)
        from .blackboard import safe_upload_name

        name = getattr(ctx, "display_name", "") or (email.split("@")[0] if email else "")
        try:
            res = await asyncio.to_thread(lambda: store.submit(
                acct, preview_id, str(body.get("confirm") or ""), author_email=email, author_name=name,
                can_view=can_view_of(ctx, acct), is_private=is_private, inputs_dir=engine.bb.inputs_dir, safe_name=safe_upload_name))
        except ShareError as exc:
            raise sfail(exc) from exc
        if not res.get("repeated"):
            audit(request, "팀에 제안(공유 사본)", res["project_id"], res["snapshot_label"])
            try:
                if res.get("dest_kind") == "project":
                    engine.events.broadcast({"type": "project", "project_id": res["project_id"], "message": "검토할 제안 갱신"})
                else:
                    engine.events.broadcast({"type": "idea", "project_id": res["project_id"], "message": "공유 사본 접수"})
            except Exception:  # noqa: BLE001
                log.debug("아이디어방 알림 실패", exc_info=True)
        return res

    # ------------------------------------------------------------ 되돌아오기 · 철회
    @app.get("/api/me/handoffs")
    async def me_handoff_list(request: Request, room_id: str = "") -> dict[str, Any]:
        acct, _, ctx = me(request)
        if room_id:
            try:
                await asyncio.to_thread(engine.me_rooms.room, acct, room_id)
            except RoomError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
        items = await asyncio.to_thread(lambda: store.handoffs(acct, room_id, can_view=can_view_of(ctx, acct), project_name=name_of))
        return {"handoffs": items, "count": len(items)}

    @app.post("/api/me/handoffs/{handoff_id}/withdraw")
    async def me_handoff_withdraw(handoff_id: str, request: Request) -> dict[str, Any]:
        acct, _, ctx = me(request)
        try:
            res = await asyncio.to_thread(lambda: store.withdraw(acct, handoff_id, can_view=can_view_of(ctx, acct)))
        except ShareError as exc:
            raise sfail(exc) from exc
        if not res.get("repeated"):
            audit(request, "공유 사본 철회", res.get("project_id", ""), res["snapshot_label"])
            try:
                engine.events.broadcast({"type": "idea", "project_id": res.get("project_id", ""), "message": "공유 사본 철회"})
            except Exception:  # noqa: BLE001
                log.debug("아이디어방 알림 실패", exc_info=True)
        return res

    # ------------------------------------------------------------ 팀 쪽
    @app.get("/api/projects/{project_id}/shares/{snapshot_id}")
    async def project_share(project_id: str, snapshot_id: int, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        s = await asyncio.to_thread(store.snapshot, project_id, snapshot_id)
        if s is None:
            raise HTTPException(404, "사본을 찾을 수 없습니다.")
        for f in s["files"]:
            f["url"] = f"/api/projects/{project_id}/idea/files/{f['stored']}"
        return s

    return store
