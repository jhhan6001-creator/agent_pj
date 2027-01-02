"""Engine 4.14.0: 과제 기준판 주소 (ADR 064). 4.15.0: 회로 자료 읽기(연결표, ADR 067).

- 주소마다 과제 권한을 다시 확인한다. 열어 둔 화면이나 받은 기준판 번호만으로는 열리지 않는다.
- 작업안은 과제 계획을 고칠 수 있는 사람이, 승인은 승인 권한이 있는 사람이 한다. 두 권한을 따로 본다.
- 파일의 지문은 화면이 보낸 값이 아니라 서버가 원본에서 읽은 값을 쓴다.
- 팀장 전용 산출물을 연결한 항목은 권한이 없는 사람에게 이름과 값을 가린다.
"""
from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import HTTPException, Request

from . import board_link
from .baselines import (ASPECTS, KINDS, MAX_ITEMS, SEALED, SOURCES, BaselineConflict, BaselineEditConflict, change_text, deps_text, field_specs, item_key, step_name,
                        suggest)

ARTIFACT_KIND = {"hw": "board", "me": "mech", "fw": "firmware", "prd": "requirement"}
ARTIFACT_KO = {"research": "리서치", "business": "사업성", "prd": "요구사항", "hw": "회로 설계", "fw": "펌웨어 설계", "me": "기구 설계",
               "wbs": "일정 · 예산", "ppt": "제안서", "detail": "세부 문서"}
INPUT_KIND = {"circuit": "board", "mechanical": "mech", "drawing": "doc", "test_data": "test", "paper": "record", "other": "record"}
MASK = "팀장 전용 항목"
LOOSE_LIMIT = 60
LINK_FILES = 6  # 한 번에 읽는 입력자료 수


def _file_sha(path: Any) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def _masked(value: Any, words: set[str]) -> Any:
    if isinstance(value, str):
        return MASK if value in words else value
    if isinstance(value, list):
        return [_masked(v, words) for v in value]
    if isinstance(value, dict):
        return {k: _masked(v, words) for k, v in value.items()}
    return value


def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], who: Callable[..., str], audit: Callable[..., None],
            hidden: Callable[[Request, str], set[str]], design: Any, firmware: Any,
            keep_draft: Optional[Callable[..., Optional[dict[str, Any]]]] = None) -> None:
    store = engine.baselines

    def seen(request: Request, project_id: str, need: str = "") -> Any:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "과제 기준을 볼 권한이 없습니다.")
        if need and not ctx.can(need):
            raise HTTPException(403, "기준 승인은 승인 권한이 있는 사람이 합니다." if need == "approve_gates" else "작업안을 고칠 권한이 없습니다.")
        return ctx

    def one(project_id: str, baseline_id: str) -> dict[str, Any]:
        b = store.get(project_id, baseline_id)
        if not b:
            raise HTTPException(404, "기준판을 찾을 수 없습니다.")
        return b

    def changed(project_id: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "과제 기준 갱신"})

    async def write(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except KeyError as exc:
            raise HTTPException(404, "기준판이나 항목을 찾을 수 없습니다.") from exc
        except BaselineConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ------------------------------------------------------------ 연결할 수 있는 파일
    def files(project_id: str, hide: set[str]) -> list[dict[str, Any]]:
        """새것이 먼저. line 은 같은 자리를 이어 온 파일끼리 묶는 이름이다(새 파일이 왔는지 견준다)."""
        out = [{"type": "design_file", "id": f["id"], "label": f"{f['revision']} · {f['original_name']}", "sha256": f["sha256"],
                "kind": "board" if f["kind"] == "pcb" else "mech", "line": f"{f['kind']}:{f['board']}", "board": f["board"],
                "created_at": f["uploaded_at"], "created_by": f["uploaded_by"]} for f in design.list_files(project_id)]
        out += [{"type": "fw_source", "id": s["id"], "label": f"{s['revision']} · {s['original_name'] or '펌웨어 소스'}", "sha256": s["tree_sha"],
                 "kind": "firmware", "line": f"fw:{s['board']}", "board": s["board"], "created_at": s["uploaded_at"], "created_by": s["uploaded_by"]}
                for s in firmware.sources(project_id)]
        out += [{"type": "input", "id": i["id"], "label": i["original_name"], "sha256": "", "kind": INPUT_KIND.get(i["category"], "record"),
                 "line": f"input:{i['original_name']}", "board": "", "created_at": i["created_at"], "created_by": i["uploaded_by"]}
                for i in engine.collab.list_inputs(project_id)]
        out += [{"type": "artifact", "id": a.artifact_id, "label": f"{ARTIFACT_KO.get(a.artifact_type, a.artifact_type)} v{a.version}", "sha256": "",
                 "kind": ARTIFACT_KIND.get(a.artifact_type, "doc"), "line": "" if a.artifact_type == "detail" else f"art:{a.artifact_type}",
                 "board": "", "created_at": a.created_at.isoformat(), "created_by": "", "approved": a.status == "approved"}
                for a in engine.bb.list_artifacts(project_id) if a.artifact_id not in hide and a.status != "rejected"]
        return sorted(out, key=lambda f: f["created_at"], reverse=True)

    def source_of(request: Request, project_id: str, raw: Any) -> Optional[dict[str, Any]]:
        """화면이 고른 파일을 서버가 다시 읽어 지문을 붙인다."""
        if not raw:
            return None
        kind, sid = str(raw.get("type") or ""), str(raw.get("id") or "")
        f = next((x for x in files(project_id, hidden(request, project_id)) if (x["type"], x["id"]) == (kind, sid)), None)
        if not f:
            raise HTTPException(404, "연결할 파일을 찾을 수 없습니다.")
        sha = f["sha256"]
        if kind == "input":
            sha = _file_sha((engine.collab.get_input(project_id, sid) or {}).get("stored_path"))
        elif kind == "artifact":
            sha = _file_sha(getattr(engine.bb.get_artifact(sid), "content_path", ""))
        if not sha:
            raise HTTPException(409, "원본 파일을 읽지 못해 연결하지 않았습니다. 파일을 다시 올려 주세요.")
        return {**{k: f[k] for k in ("type", "id", "label", "line", "created_at", "created_by")}, "sha256": sha,
                **({"secret": True} if is_secret(project_id, kind, sid) else {})}

    def is_secret(project_id: str, kind: str, sid: str) -> bool:
        return kind == "artifact" and engine.ops.artifact_meta(project_id).get(sid, {}).get("visibility") == "lead_only"

    def guard(request: Request, project_id: str, b: dict[str, Any], keys: Any) -> None:
        """가려진 항목은 볼 수 있는 사람만 고친다."""
        hide = hidden(request, project_id)
        items = store.items(b["id"]) if hide else {}
        if any(items[k]["source"].get("type") == "artifact" and items[k]["source"].get("id") in hide for k in keys if k in items):
            raise HTTPException(403, "팀장 전용 자료가 연결된 항목은 팀장이 고칩니다.")

    # ------------------------------------------------------------ 화면 자료
    def brief(b: dict[str, Any]) -> dict[str, Any]:
        return {**{k: b[k] for k in ("id", "board", "board_rev", "seq", "status", "work_id", "parent_id", "reason", "version", "created_by",
                                     "created_at", "approved_by", "approved_at", "approve_note")}, "name": step_name(b)}

    def card(request: Request, ctx: Any, project_id: str, b: dict[str, Any]) -> dict[str, Any]:
        r = store.review(b)
        hide = hidden(request, project_id)
        every = files(project_id, hide)
        have = {(f["type"], f["id"]) for f in every}
        newest: dict[str, dict[str, Any]] = {}
        for f in every:
            if f["line"]:
                newest.setdefault(f["line"], f)
        def secret(it: dict[str, Any]) -> bool:
            return it["source"].get("type") == "artifact" and it["source"].get("id") in hide
        words = {w for side in (r["before"], r["items"]) for k, it in side.items() if secret(it) for w in (k, it["title"])}
        titles = {k: it["title"] for k, it in r["items"].items()}
        props = board_link.relations(r["items"], suggest)  # 연결에서 만든 관계 후보. 확인해야 효력이 있다
        rows = []
        for k, it in r["items"].items():
            if secret(it):
                rows.append({"key": k, "kind": it["kind"], "title": it["title"], "hidden": True, "values": [], "fields": {}, "source": None,
                             "evidence": "", "deps": [], "deps_text": "", "deps_ok": bool(it["deps_by"]), "print": "", "newer": None,
                             "set_by": it["set_by"], "set_at": it["set_at"], "verified": {"state": it["verified"]["state"]}})
                continue
            src, line = it["source"], newest.get(it["source"].get("line", ""))
            rows.append({
                "key": k, "kind": it["kind"], "title": it["title"], "hidden": False, "fields": it["fields"], "evidence": it["evidence"], "print": it["print"],
                "values": [{"label": label, "value": it["fields"][f], "unit": unit} for f, (label, unit, _a, _n) in field_specs(it["kind"]).items()
                           if f in it["fields"]],
                "source": {**{x: src[x] for x in ("type", "id", "label", "created_at", "created_by")}, "type_label": SOURCES[src["type"]],
                           "missing": (src["type"], src["id"]) not in have} if src else None,
                # 같은 자리에 더 새 파일이 왔다. 이전 승인은 이 파일에 이어지지 않는다
                "newer": {x: line[x] for x in ("type", "id", "label", "created_at", "created_by")}
                if line and line["id"] != src["id"] and line["created_at"] > src["created_at"] else None,
                "deps": it["deps"], "deps_ok": bool(it["deps_by"]), "deps_by": it["deps_by"],
                "deps_text": deps_text(it["deps"] if it["deps_by"] else props[k], titles),
                "proposal": None if it["deps_by"] else props[k], "from_link": not it["deps_by"] and props[k] != suggest(it["kind"]),
                "set_by": it["set_by"], "set_at": it["set_at"], "verified": it["verified"]})
        changes = [{**{x: c[x] for x in ("key", "title", "kind", "change", "rows", "aspects")}, "text": change_text(c),
                    "check": board_link.part_check(r["before"][c["key"]], r["items"][c["key"]], r["items"])
                    if c["change"] == "changed" and c["kind"] == "part" else None} for c in r["changes"]]
        for c in changes:
            if c["key"] in words:
                c.update(rows=[], text="내용은 팀장만 볼 수 있습니다", check=None)
        latest = max((x for x in store.list(project_id) if x["status"] == "approved" and x["board"] == b["board"]
                      and r["parent"] and x["board_rev"] == r["parent"]["board_rev"]), key=lambda x: x["seq"], default=None)
        return {"baseline": brief(b), "parent": brief(r["parent"]) if r["parent"] else None, "fingerprint": r["fingerprint"],
                "parent_newer": brief(latest) if b["status"] == "draft" and latest and latest["id"] != b["parent_id"] else None,
                "readers": r["readers"], "access": {
                    "edit": ctx.can("edit_project_plans"), "approve": ctx.can("approve_gates"),
                    "private": project_id in engine.ops.private_projects()},
                **_masked({"items": rows, "changes": changes, "impact": r["impact"]}, words)}

    async def show(request: Request, ctx: Any, project_id: str, baseline_id: str) -> dict[str, Any]:
        return await asyncio.to_thread(card, request, ctx, project_id, one(project_id, baseline_id))

    @app.get("/api/projects/{project_id}/baselines")
    async def baseline_home(project_id: str, request: Request) -> dict[str, Any]:
        """보드 · 판본별 기준판 목록과, 아직 어느 기준에도 연결하지 않은 파일(이전 자료 · 판본 미상)."""
        seen(request, project_id)

        def build() -> dict[str, Any]:
            every, used = store.list(project_id), store.used_sources(project_id)
            loose = [f for f in files(project_id, hidden(request, project_id)) if (f["type"], f["id"]) not in used]
            now = [b["id"] for b in store.currents(project_id)]
            draft = next((b["id"] for b in every if b["status"] == "draft"), "")
            return {"baselines": [brief(b) for b in every], "current": now, "default_id": draft or (now[0] if now else ""),
                    "loose": [{**{k: f[k] for k in ("type", "id", "label", "kind", "board", "created_at", "created_by")}, "type_label": SOURCES[f["type"]]}
                              for f in loose[:LOOSE_LIMIT]], "loose_total": len(loose),
                    "kinds": {k: {"label": v["label"], "fields": [{"key": f[0], "label": f[1], "unit": f[2], "number": f[4]} for f in v["fields"]],
                                  "aspects": [a for a in ASPECTS if a in {f[3] for f in v["fields"]} | set(v["file"])]} for k, v in KINDS.items()},
                    "aspects": ASPECTS}
        return await asyncio.to_thread(build)

    @app.get("/api/projects/{project_id}/baselines/{baseline_id}")
    async def baseline_card(project_id: str, baseline_id: str, request: Request) -> dict[str, Any]:
        return await show(request, seen(request, project_id), project_id, baseline_id)

    @app.post("/api/projects/{project_id}/baselines")
    async def baseline_open(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id, "edit_project_plans")
        if not engine.bb.project_exists(project_id):
            raise HTTPException(404, "과제를 찾을 수 없습니다.")
        b = await write(lambda: store.open(project_id, str(body.get("board") or ""), str(body.get("board_rev") or ""), who(request),
                                           from_id=str(body.get("from_id") or ""), reason=str(body.get("reason") or "")))
        audit(request, "과제 기준 작업안 열기", project_id, f"{b['board']} {b['board_rev']} {step_name(b)}")
        changed(project_id)
        return await show(request, ctx, project_id, b["id"])

    @app.delete("/api/projects/{project_id}/baselines/{baseline_id}")
    async def baseline_drop(project_id: str, baseline_id: str, request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id, "edit_project_plans")
        b = one(project_id, baseline_id)
        if b["created_by"] != who(request) and not ctx.can("approve_gates"):
            raise HTTPException(403, "작업안은 연 사람이나 승인 권한이 있는 사람이 취소합니다.")
        await write(lambda: store.drop(project_id, baseline_id))
        changed(project_id)
        return {"dropped": baseline_id}

    @app.put("/api/projects/{project_id}/baselines/{baseline_id}/items")
    async def baseline_item_put(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id, "edit_project_plans")
        b, key = one(project_id, baseline_id), str(body.get("key") or "")
        guard(request, project_id, b, [key])
        old = store.items(baseline_id).get(key) if key and not body.get("new") else None
        raw = body.get("source")
        # 연결을 그대로 두고 값만 고칠 때는 연결했을 때의 지문을 지킨다
        same = bool(old and raw and (raw.get("type"), raw.get("id")) == (old["source"].get("type"), old["source"].get("id")))
        src = old["source"] if same else await asyncio.to_thread(source_of, request, project_id, raw)
        base = body.get("base") if isinstance(body.get("base"), dict) else None
        try:
            await write(lambda: store.put_item(project_id, baseline_id, key, body, who(request), version=body.get("version"), source=src,
                                               secret=bool(src and src.get("secret")), base=base))
        except HTTPException as exc:
            # 4.86.0 (ADR 086): 세 값 대조에서 막히면 내 입력을 개인 초안으로 남기고 세 값 · 연결된 검사를 돌려준다
            if exc.status_code != 409 or base is None:
                raise
            mine = {k: body.get(k) for k in ("key", "kind", "title", "fields", "evidence") if k in body}
            draft = keep_draft(request, project_id, "baseline_item", f"{baseline_id}:{key}", mine, base=base,
                               label=str(body.get("title") or key)) if keep_draft else None
            cause = exc.__cause__
            from .edit_conflict import detail
            if isinstance(cause, BaselineEditConflict):
                raise HTTPException(409, detail(cause.code, conflicts=cause.conflicts, version=cause.version, draft=draft,
                                                linked=cause.linked)) from cause
            raise HTTPException(409, detail("sealed" if str(exc.detail) == SEALED else "edit_conflict", draft=draft,
                                            message="" if str(exc.detail) == SEALED else str(exc.detail))) from cause
        if keep_draft is not None and base is not None:
            keep_draft(request, project_id, "baseline_item", f"{baseline_id}:{key}", {}, drop=True)
        changed(project_id)
        return await show(request, ctx, project_id, baseline_id)

    @app.post("/api/projects/{project_id}/baselines/{baseline_id}/items/remove")
    async def baseline_item_remove(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id, "edit_project_plans")
        key = str(body.get("key") or "")
        guard(request, project_id, one(project_id, baseline_id), [key])
        await write(lambda: store.remove_item(project_id, baseline_id, key, version=body.get("version")))
        changed(project_id)
        return await show(request, ctx, project_id, baseline_id)

    @app.put("/api/projects/{project_id}/baselines/{baseline_id}/relations")
    async def baseline_relations(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """relations: {항목: 관계 목록 | null(제안 그대로)}."""
        ctx = seen(request, project_id, "edit_project_plans")
        rel = body.get("relations")
        if not isinstance(rel, dict):
            raise HTTPException(400, "관계 형식이 올바르지 않습니다.")
        guard(request, project_id, one(project_id, baseline_id), rel)
        await write(lambda: store.set_relations(project_id, baseline_id, rel, who(request), version=body.get("version")))
        changed(project_id)
        return await show(request, ctx, project_id, baseline_id)

    @app.post("/api/projects/{project_id}/baselines/{baseline_id}/recheck")
    async def baseline_recheck(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id, "edit_project_plans")
        key = str(body.get("key") or "")
        guard(request, project_id, one(project_id, baseline_id), [key])
        await write(lambda: store.recheck(project_id, baseline_id, key, str(body.get("token") or ""), str(body.get("note") or ""), who(request)))
        changed(project_id)
        return await show(request, ctx, project_id, baseline_id)

    @app.post("/api/projects/{project_id}/baselines/{baseline_id}/verify")
    async def baseline_verify(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id, "edit_project_plans")
        key = str(body.get("key") or "")
        guard(request, project_id, one(project_id, baseline_id), [key])
        await write(lambda: store.verify(project_id, baseline_id, key, str(body.get("print") or ""), str(body.get("note") or ""), who(request)))
        changed(project_id)
        return await show(request, ctx, project_id, baseline_id)

    @app.put("/api/projects/{project_id}/baselines/{baseline_id}/read")
    async def baseline_read(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """내 읽음 표시. 검증 · 승인에는 영향을 주지 않는다."""
        ctx = seen(request, project_id)
        b = one(project_id, baseline_id)
        await write(lambda: store.read(b, str(body.get("fingerprint") or ""), who(request)))
        return await show(request, ctx, project_id, baseline_id)

    # ------------------------------------------------------------ 회로 자료 읽기 (연결표, ADR 067)
    def link_plan(project_id: str, b: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        """입력자료에 올린 부품표 · 네트리스트 · 좌표 파일을 읽어 이 작업안에 넣을 내용을 만든다. 아무것도 저장하지 않는다."""
        ids = [str(x) for x in (body.get("inputs") or []) if x][:LINK_FILES]
        if not ids:
            raise HTTPException(400, "읽을 파일을 골라 주세요.")
        unit = str(body.get("unit") or "")
        read, files = [], []
        for iid in dict.fromkeys(ids):
            inp = engine.collab.get_input(project_id, iid)
            if not inp:
                raise HTTPException(404, "고른 입력자료를 찾을 수 없습니다.")
            entry = {"id": iid, "name": inp["original_name"], "format": "", "format_label": "", "error": "", "columns": {}, "unit_missing": False}
            try:
                data = Path(inp["stored_path"]).read_bytes()
                got = board_link.read_file(inp["original_name"], data, unit)
                got["name"] = inp["original_name"]
                read.append(got)
                entry.update(format=got["format"], format_label=board_link.FORMAT_KO[got["format"]], columns=got.get("columns") or {},
                             unit_missing=bool(got.get("unit_missing")), unit_chosen=got.get("unit_chosen", ""), tool=got.get("tool", ""),
                             sha256=hashlib.sha256(data).hexdigest()[:12])
            except OSError:
                entry["error"] = "원본 파일을 읽지 못했습니다. 다시 올려 주세요."
            except (board_link.ReadError, ValueError) as exc:
                entry["error"] = str(exc) or "이 파일은 읽지 못했습니다."
            files.append(entry)
        if not read:
            return {"files": files, "ready": False, "reads": board_link.READS, "not_read": board_link.NOT_READ}
        table = board_link.merge(read)
        cands = board_link.mcu_candidates(table)
        want = str(body.get("mcu") if body.get("mcu") is not None else "")
        mcu = "" if want == "-" else want if want in table["pins"] else (cands[0]["ref"] if cands and not want else "")
        items = store.items(b["id"])
        pl = board_link.plan(table, items, mcu=mcu, files=read, key_of=item_key, max_items=MAX_ITEMS)
        parts = table["parts"]
        return {"files": files, "ready": True, "reads": board_link.READS, "not_read": board_link.NOT_READ,
                "formats": table["formats"], "counts": {"parts": len(parts), "nets": len({n for pm in table["pins"].values() for n, _f in pm.values()}),
                                                        "signals": pl["signals"],
                                                        "no_height": sum(1 for v in parts.values() if not v.get("height_mm")),
                                                        "dnp": sum(1 for v in parts.values() if v.get("dnp"))},
                "mcu": {"ref": mcu, "candidates": cands, "refs": board_link.pin_counts(table)[:24], "chosen_by": "person" if want else "list" if cands and cands[0].get("known") else "pins" if mcu else ""},
                "unit_needed": any(f["unit_missing"] for f in files), "unit": unit, "clash": table["clash"], "problems": table["problems"],
                "plan": {k: pl[k] for k in ("add", "change", "remove", "same", "skipped", "power_nets", "total", "too_many", "print")}}

    @app.post("/api/projects/{project_id}/baselines/{baseline_id}/link/preview")
    async def baseline_link_preview(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        b = one(project_id, baseline_id)
        if b["status"] != "draft":
            raise HTTPException(409, SEALED)
        return await asyncio.to_thread(link_plan, project_id, b, body)

    @app.post("/api/projects/{project_id}/baselines/{baseline_id}/link/apply")
    async def baseline_link_apply(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """미리보기에서 본 내용 그대로일 때만 작업안에 넣는다. 그 사이 파일이나 작업안이 바뀌면 409."""
        ctx = seen(request, project_id, "edit_project_plans")
        b = one(project_id, baseline_id)
        if b["status"] != "draft":
            raise HTTPException(409, SEALED)
        got = await asyncio.to_thread(link_plan, project_id, b, body)
        pl = got.get("plan")
        if not pl or pl["print"] != str(body.get("print") or ""):
            raise HTTPException(409, "읽은 내용이나 작업안이 그 사이 달라졌습니다. 다시 미리 본 뒤 반영해 주세요.")
        if pl["too_many"]:
            raise HTTPException(400, f"기준 항목은 {MAX_ITEMS}개까지 넣을 수 있습니다. 지금 읽은 대로면 {pl['total']}개가 됩니다.")
        guard(request, project_id, b, [x["key"] for x in pl["add"] + pl["change"] + pl["remove"]])
        n = {k: len(pl[k]) for k in ("add", "change", "remove")}
        summary = " · ".join(x for x in (f"추가 {n['add']}" if n["add"] else "", f"변경 {n['change']}" if n["change"] else "",
                                         f"제외 {n['remove']}" if n["remove"] else "", ", ".join(f["name"] for f in got["files"] if f["format"])) if x)
        await write(lambda: store.put_many(project_id, baseline_id, pl["add"] + pl["change"], [x["key"] for x in pl["remove"]], who(request),
                                           version=body.get("version"), summary=summary))
        audit(request, "회로 자료 읽기", project_id, f"{b['board']} {b['board_rev']} {step_name(b)} · {summary}")
        changed(project_id)
        return await show(request, ctx, project_id, baseline_id)

    @app.post("/api/projects/{project_id}/baselines/{baseline_id}/approve")
    async def baseline_approve(project_id: str, baseline_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id, "approve_gates")
        one(project_id, baseline_id)
        b = await write(lambda: store.approve(project_id, baseline_id, str(body.get("fingerprint") or ""), who(request), ctx.role,
                                              note=str(body.get("note") or ""), version=body.get("version")))
        audit(request, "과제 기준 승인", project_id, f"{b['board']} {b['board_rev']} {step_name(b)}")
        changed(project_id)
        return await show(request, ctx, project_id, baseline_id)
