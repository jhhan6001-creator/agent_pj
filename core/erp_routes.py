"""Platform 4.75.0: 구매 품의 초안 주소 (ERP-01, ADR 076). 계산과 저장은 core/erp_purchase.py 가 한다.

- 회사 대응표(창고 · 품목 · 거래처 · 서식 · 비용)는 「ERP 대응표 관리」 권한이 있는 사람만 바꾼다. 보는 것은 과제 산출물을 볼 수 있는 사람이다.
- 구매 건은 과제마다 있다. 보기는 과제 산출물 보기 권한, 고치기 · 초안 저장 · ERP 번호 연결은 과제 계획을 고칠 수 있는 사람이 한다.
- 초안 저장은 화면이 본 계산 지문과 지금 계산 지문이 같을 때만 받는다. 그 사이 재고 · 단가가 바뀌었으면 409 로 다시 보게 한다.
- BOM 은 그 보드의 지금 승인 기준판(ADR 064)에서 읽는다. 구매 건을 연 뒤 기준판이 바뀌면 제목 칸을 보류한다.
- ERP 에는 연결하지 않는다(연결 등급 A). 내보내기는 사람이 ERP 화면에 옮겨 적을 미리보기다.
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Callable, Mapping, Optional
from urllib.parse import quote

from fastapi import File, HTTPException, Request, UploadFile
from fastapi.responses import Response

from .ecount_client import MENU_KO, EcountClient, EcountConfig, EcountError, purchase_lines
from .erp_purchase import (_now, CASE_TABLES, EDITABLE, GRADE, GRADES, MAP_KINDS, MAX_BYTES, TABLES, ErpConflict, ErpStore, ReadError, bom_from_baseline,
                           bom_from_rows, case_table, compute, drift, export_csv, export_markdown, export_rows, merge_quote, read_table,
                           receipt_check, receipt_keys, snapshot, validate_map)

MANAGE = "manage_erp_mapping"
REGISTER = "register_erp_entries"


def install(app: Any, engine: Any, *, ctx_of: Callable[[Request], Any], ensure_visible: Callable[..., Any], who: Callable[[Request], str],
            audit: Callable[..., None], ecount: Optional[EcountClient] = None) -> ErpStore:
    store: ErpStore = getattr(engine, "erp", None) or ErpStore(engine.settings.db_path)
    engine.erp = store
    app.state.ecount = ecount or EcountClient(EcountConfig.from_env())

    def cl() -> EcountClient:  # 시험에서 가짜 이카운트로 바꿀 수 있게 매번 app.state 에서 읽는다
        return app.state.ecount
    cache: dict[str, Any] = {"products": None, "at": 0.0}

    def seen(request: Request, project_id: str, need: str = "") -> Any:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "구매 품의를 볼 권한이 없습니다.")
        if need and not ctx.can(need):
            raise HTTPException(403, "구매 건을 고칠 권한이 없습니다.")
        return ctx

    def map_ctx(request: Request, manage: bool = False) -> Any:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
        if not ctx.can(MANAGE if manage else "view_artifacts"):
            raise HTTPException(403, "ERP 대응표를 바꿀 권한이 없습니다." if manage else "ERP 대응표를 볼 권한이 없습니다.")
        return ctx

    async def write(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except KeyError as exc:
            raise HTTPException(404, "구매 건을 찾을 수 없습니다.") from exc
        except ErpConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except (ReadError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc

    def changed(project_id: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "구매 품의 갱신"})

    # ------------------------------------------------------------ 회사 대응표
    def map_view(ctx: Any) -> dict[str, Any]:
        maps, meta = store.maps(), store.map_meta()
        return {"tables": [{"kind": k, "label": TABLES[k]["label"], **meta[k], "rows": maps[k][:500], "more": max(0, len(maps[k]) - 500)} for k in MAP_KINDS],
                "grade": GRADE, "grades": GRADES, "access": {"manage": bool(ctx.can(MANAGE))}}

    @app.get("/api/erp/map")
    async def erp_map(request: Request) -> dict[str, Any]:
        ctx = map_ctx(request)
        return await asyncio.to_thread(map_view, ctx)

    @app.post("/api/erp/map/{kind}")
    async def erp_map_put(kind: str, request: Request, expected_version: int = -1, apply: bool = False,
                          file: UploadFile = File(...)) -> dict[str, Any]:
        """올린 표를 읽어 보이고(apply=false), 확인하면 통째로 바꾼다(apply=true, 판 번호 필요)."""
        map_ctx(request, manage=True)
        if kind not in MAP_KINDS:
            raise HTTPException(404, "모르는 대응표입니다.")
        data = await file.read(MAX_BYTES + 1)
        parsed = await write(lambda: read_table(kind, data))
        rows = await write(lambda: validate_map(kind, parsed["rows"]))
        if not apply:
            return {"kind": kind, "rows": rows[:200], "count": len(rows), "ignored": parsed["ignored"], "sha256": parsed["sha256"]}
        meta = await write(lambda: store.put_map(kind, rows, expected_version=expected_version, by=who(request), sha256=parsed["sha256"],
                                                 file_name=file.filename or ""))
        audit(request, "ERP 대응표 변경", "", f"{TABLES[kind]['label']} {meta['rows']}줄 판 {meta['version']}")
        return meta

    # ------------------------------------------------------------ 구매 건 계산
    def boards(project_id: str) -> list[dict[str, Any]]:
        bs = getattr(engine, "baselines", None)
        return [{"board": b["board"], "board_rev": b["board_rev"], "seq": b["seq"], "baseline_id": b["id"], "print": b.get("fingerprint", "")}
                for b in (bs.currents(project_id) if bs else [])]

    def bom_of(case: Mapping[str, Any]) -> tuple[list[dict[str, Any]], bool, list[str]]:
        """(BOM 줄, 지금 승인 기준판과 같은지, 품번 없이 빠진 참조번호)."""
        data = case["data"]
        if data.get("bom_source") == "rows":
            return bom_from_rows(data.get("bom_rows") or []), True, []
        bs = getattr(engine, "baselines", None)
        if not bs or not case["baseline_id"]:
            return [], False, []
        lines = bom_from_baseline(bs.items(case["baseline_id"]))
        skipped = next((x["skipped_refs"] for x in lines if "skipped_refs" in x), [])
        now = next((b for b in boards(case["project_id"]) if b["board"] == case["board"]), None)
        current = bool(now and now["baseline_id"] == case["baseline_id"])
        return [x for x in lines if "key" in x], current, skipped

    def full(project_id: str, case: Mapping[str, Any]) -> dict[str, Any]:
        maps = store.maps()
        bom, current, skipped = bom_of(case)
        result = compute(case["data"], bom, maps, project_id=project_id, board=case["board"], board_rev=case["board_rev"], bom_current=current)
        data = case["data"]
        got = receipt_keys(data.get("receipt_lines") or {}, result)
        rc = receipt_check(result, {"lines": got, "invoice": data.get("receipt_invoice") or {}}, case["draft"])
        return {"case": case, "result": result, "drift": drift(case["draft"], result), "receipt": rc, "skipped_refs": skipped,
                "jobs": store.jobs(case["id"]), "ecount": {k: v for k, v in cl().cfg.public().items() if k in ("configured", "mode", "mode_label", "write")},
                "quote_elsewhere": {q["id"]: store.same_quote_elsewhere(project_id, case["id"], q["sha256"]) for q in data.get("quotes") or [] if q.get("sha256")}}

    def case_or_404(project_id: str, case_id: str) -> dict[str, Any]:
        c = store.case(project_id, case_id)
        if not c:
            raise HTTPException(404, "구매 건을 찾을 수 없습니다.")
        return c

    @app.get("/api/projects/{project_id}/purchase")
    async def purchase_home(project_id: str, request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id)

        def build() -> dict[str, Any]:
            cases = [{k: c[k] for k in ("id", "title", "board", "board_rev", "version", "draft_at", "external_no", "created_by", "created_at", "updated_at")}
                     | {"builds": c["data"].get("builds", 0)} for c in store.cases(project_id)]
            meta = store.map_meta()
            return {"cases": cases, "boards": boards(project_id), "grade": GRADE, "tables": {k: TABLES[k]["label"] for k in CASE_TABLES},
                    "maps": {k: {"label": TABLES[k]["label"], "rows": meta[k]["rows"], "version": meta[k]["version"]} for k in MAP_KINDS},
                    "access": {"edit": bool(ctx.can("edit_project_plans")), "manage": bool(ctx.can(MANAGE))}}
        return await asyncio.to_thread(build)

    @app.post("/api/projects/{project_id}/purchase")
    async def purchase_open(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        board = str(body.get("board") or "").strip()
        hit = next((b for b in boards(project_id) if b["board"] == board), None) if board else None
        if board and not hit:
            raise HTTPException(400, "그 보드에는 승인한 기준판이 없습니다. 승인 BOM 없이 열려면 보드를 비우고 BOM 표를 올려 주세요.")
        data = {k: body[k] for k in ("title", "purpose", "builds", "needed_by") if k in body}
        data["bom_source"] = "baseline" if hit else "rows"
        c = await write(lambda: store.create(project_id, by=who(request), board=board, board_rev=(hit or {}).get("board_rev", ""),
                                             baseline_id=(hit or {}).get("baseline_id", ""), baseline_print=(hit or {}).get("print", ""), data=data))
        audit(request, "구매 건 열기", project_id, c["title"] or c["id"][:8])
        changed(project_id)
        return await asyncio.to_thread(full, project_id, c)

    @app.get("/api/projects/{project_id}/purchase/{case_id}")
    async def purchase_case(project_id: str, case_id: str, request: Request) -> dict[str, Any]:
        seen(request, project_id)
        c = case_or_404(project_id, case_id)
        return await write(lambda: full(project_id, c))

    @app.patch("/api/projects/{project_id}/purchase/{case_id}")
    async def purchase_edit(project_id: str, case_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        changes = {k: v for k, v in (body.get("set") or {}).items() if k in EDITABLE}
        if not changes:
            raise HTTPException(400, "바꿀 칸이 없습니다.")
        c = await write(lambda: store.update(project_id, case_id, expected_version=int(body.get("expected_version", -1)), by=who(request), changes=changes))
        changed(project_id)
        return await write(lambda: full(project_id, c))

    def attach(project_id: str, case_id: str, kind: str, rows: list[dict[str, Any]], *, version: int, by: str, sha: str = "", name: str = "",
               as_of: str = "", header: Optional[Mapping[str, Any]] = None) -> tuple[dict[str, Any], str]:
        cur = store.case(project_id, case_id)
        if not cur:
            raise KeyError(case_id)
        part = case_table(kind, rows, file_sha=sha, file_name=name, as_of=as_of, header=header)
        note = ""
        if "quote" in part:
            quotes, note = merge_quote(cur["data"].get("quotes") or [], part.pop("quote"))
            part["quotes"] = quotes
            if len(quotes) == 1:
                part["quote_id"] = quotes[0]["id"]
        return store.update(project_id, case_id, expected_version=version, by=by, changes=part), note

    @app.post("/api/projects/{project_id}/purchase/{case_id}/tables/{kind}")
    async def purchase_table(project_id: str, case_id: str, kind: str, request: Request, expected_version: int = -1, as_of: str = "",
                             header: str = "", file: UploadFile = File(...)) -> dict[str, Any]:
        """재고 · 입고 예정 · 견적 · 직전 단가 · 입고 검수 · BOM 표 한 장. 견적 머리(거래처 · 합계 · 세액)는 header(JSON)로 받는다."""
        seen(request, project_id, "edit_project_plans")
        if kind not in CASE_TABLES:
            raise HTTPException(404, "모르는 표 종류입니다.")
        try:
            head = json.loads(header) if header else {}
        except json.JSONDecodeError as exc:
            raise HTTPException(400, "견적 머리 글을 읽지 못했습니다.") from exc
        data = await file.read(MAX_BYTES + 1)
        parsed = await write(lambda: read_table(kind, data))
        c, note = await write(lambda: attach(project_id, case_id, kind, parsed["rows"], version=expected_version, by=who(request), sha=parsed["sha256"],
                                             name=file.filename or "", as_of=as_of, header=head))
        changed(project_id)
        out = await write(lambda: full(project_id, c))
        return {**out, "note": note, "ignored": parsed["ignored"]}

    @app.post("/api/projects/{project_id}/purchase/{case_id}/rows/{kind}")
    async def purchase_rows(project_id: str, case_id: str, kind: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """화면에서 직접 적은 행(파일 없이). 견적 머리도 같이 받는다."""
        seen(request, project_id, "edit_project_plans")
        if kind not in CASE_TABLES:
            raise HTTPException(404, "모르는 표 종류입니다.")
        rows = [dict(r) for r in body.get("rows") or [] if isinstance(r, dict)]
        c, note = await write(lambda: attach(project_id, case_id, kind, rows, version=int(body.get("expected_version", -1)), by=who(request),
                                             as_of=str(body.get("as_of") or ""), header=body.get("header") or {}))
        changed(project_id)
        return {**(await write(lambda: full(project_id, c))), "note": note}

    @app.post("/api/projects/{project_id}/purchase/{case_id}/draft")
    async def purchase_draft(project_id: str, case_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """사람이 본 계산(print)과 지금 계산이 같을 때만 초안으로 남긴다."""
        seen(request, project_id, "edit_project_plans")
        c = case_or_404(project_id, case_id)
        now = await write(lambda: full(project_id, c))
        if str(body.get("print") or "") != now["result"]["print"]:
            raise HTTPException(409, "그 사이 재고 · 단가 · BOM 이 바뀌어 계산이 달라졌습니다. 바뀐 내용을 보고 다시 저장해 주세요.")
        saved = await write(lambda: store.save_draft(project_id, case_id, expected_version=int(body.get("expected_version", -1)), by=who(request),
                                                     snap=snapshot(now["result"])))
        audit(request, "구매 품의 초안 저장", project_id, saved["title"] or case_id[:8])
        changed(project_id)
        return await write(lambda: full(project_id, saved))

    @app.post("/api/projects/{project_id}/purchase/{case_id}/codes")
    async def purchase_codes(project_id: str, case_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """Engine 4.32.0 (5.0 단위 19): 사람이 본 코드 대조표(print)가 지금과 같고 모든 줄이 대응표와 맞을 때만 「코드 확인」을 남긴다."""
        seen(request, project_id, "edit_project_plans")
        c = case_or_404(project_id, case_id)
        now = await write(lambda: full(project_id, c))
        codes = now["result"]["codes"]
        if not codes["needed"]:
            raise HTTPException(409, "구매할 부품이 없어 확인할 코드가 없습니다.")
        if not codes["ok"]:
            raise HTTPException(409, {"message": f"대응표와 맞지 않는 코드 {codes['left']}줄을 먼저 고쳐 주세요.", "code": "codes_left", "rows": codes["rows"]})
        if str(body.get("print") or "") != codes["print"]:
            raise HTTPException(409, {"message": "그 사이 코드 · 견적 · 대응표가 바뀌었습니다. 바뀐 줄을 보고 다시 확인해 주세요.", "code": "codes_changed"})
        mark = {"print": codes["print"], "by": who(request), "at": _now()}
        saved = await write(lambda: store.update(project_id, case_id, expected_version=int(body.get("expected_version", -1)), by=who(request),
                                                 changes={"codes_ok": mark}))
        audit(request, "구매 코드 확인", project_id, saved["title"] or case_id[:8])
        changed(project_id)
        return await write(lambda: full(project_id, saved))

    @app.post("/api/projects/{project_id}/purchase/{case_id}/external")
    async def purchase_external(project_id: str, case_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """사람이 이카운트에서 등록한 뒤 받은 번호를 잇는다(사용자 입력)."""
        seen(request, project_id, "edit_project_plans")
        c = await write(lambda: store.set_external(project_id, case_id, expected_version=int(body.get("expected_version", -1)), by=who(request),
                                                   number=str(body.get("number") or "")))
        audit(request, "ERP 등록 번호 연결", project_id, f"{c['title'] or case_id[:8]} {c['external_no']}")
        changed(project_id)
        return await write(lambda: full(project_id, c))

    @app.get("/api/projects/{project_id}/purchase/{case_id}/export")
    async def purchase_export(project_id: str, case_id: str, request: Request, fmt: str = "csv") -> Response:
        seen(request, project_id)
        c = case_or_404(project_id, case_id)
        out = await write(lambda: full(project_id, c))
        result, stem = out["result"], f"purchase_{case_id[:8]}"
        if fmt == "csv":
            body, media, name = export_csv(export_rows(result, c["data"], store.maps(), case_id)), "text/csv; charset=utf-8", f"{stem}_erp.csv"
        elif fmt == "md":
            body, media, name = export_markdown(result, c), "text/markdown; charset=utf-8", f"{stem}.md"
        elif fmt == "json":
            body, media, name = json.dumps({"case": {k: c[k] for k in ("id", "title", "board", "board_rev", "external_no")}, "form": result["form"],
                                            "lines": result["lines"], "money": result["money"], "grade": GRADE}, ensure_ascii=False, indent=1), \
                "application/json", f"{stem}.json"
        else:
            raise HTTPException(400, "csv · md · json 가운데 하나를 고르세요.")
        return Response(body, media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
                                                         "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    # ------------------------------------------------------------ 이카운트 연결 (조회는 바로, 등록은 승인 뒤)
    async def ecount_call(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except EcountError as exc:
            raise HTTPException(409 if exc.unknown else 502, str(exc)) from exc

    def ecount_state(ctx: Any) -> dict[str, Any]:
        return {**cl().cfg.public(), "last_ok": cl().last_ok, "last_error": cl().last_error, "menus": MENU_KO,
                "access": {"manage": bool(ctx.can(MANAGE)), "register": bool(ctx.can(REGISTER))}}

    @app.get("/api/erp/ecount")
    async def ecount_status(request: Request) -> dict[str, Any]:
        return ecount_state(map_ctx(request))

    @app.post("/api/erp/ecount/check")
    async def ecount_check(request: Request) -> dict[str, Any]:
        """로그인만 해 본다(관리자). 인증키 · 세션은 돌려주지 않는다."""
        ctx = map_ctx(request, manage=True)
        await ecount_call(lambda: cl().login(force=True))
        audit(request, "이카운트 연결 확인", "", cl().cfg.mode)
        return ecount_state(ctx)

    def products() -> list[dict[str, Any]]:
        import time as _t
        if cache["products"] is None or _t.time() - cache["at"] > 600:
            cache["products"], cache["at"] = cl().products(), _t.time()
        return cache["products"]

    @app.get("/api/projects/{project_id}/purchase/{case_id}/ecount/items")
    async def ecount_items(project_id: str, case_id: str, request: Request) -> dict[str, Any]:
        """ERP 코드가 없는 줄마다 이카운트 품목에서 품번이 코드 · 품목명 · 규격에 든 것을 후보로 찾는다. 자동으로 잇지 않는다."""
        seen(request, project_id)
        c = case_or_404(project_id, case_id)
        out = await write(lambda: full(project_id, c))
        prods = await ecount_call(products)
        from .part_key import norm_mpn

        def hits(mpn: str) -> list[dict[str, Any]]:
            m = re.sub(r"[^0-9A-Z]", "", norm_mpn(mpn))
            return [p for p in prods if m and m in re.sub(r"[^0-9A-Z]", "", norm_mpn(" ".join((p["erp_code"], p["erp_name"], p["spec"]))))][:10]
        return {"lines": [{"key": ln["key"], "name": ln["name"], "mpn": ln["mpn"], "candidates": hits(ln["mpn"])}
                          for ln in out["result"]["lines"] if not ln["erp"]["code"]], "count": len(prods)}

    @app.post("/api/erp/map/item/link")
    async def erp_item_link(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """사람이 고른 이카운트 품목을 품목 대응표에 더한다(관리자). 이름 · 단위는 이카운트 값을 쓴다."""
        map_ctx(request, manage=True)
        links = [x for x in body.get("links") or [] if isinstance(x, dict) and x.get("erp_code") and (x.get("mpn") or x.get("part_key"))]
        if not links:
            raise HTTPException(400, "이을 품목이 없습니다.")
        prods = {p["erp_code"]: p for p in (cache["products"] or [])}
        rows = store.maps()["item"] + [{"part_key": str(x.get("part_key") or ""), "manufacturer": str(x.get("manufacturer") or ""), "mpn": str(x.get("mpn") or ""),
                                        "erp_code": str(x["erp_code"]), "erp_name": prods.get(x["erp_code"], {}).get("erp_name", ""),
                                        "unit": prods.get(x["erp_code"], {}).get("unit", ""), "per_unit": str(x.get("per_unit") or "1")} for x in links]
        meta = await write(lambda: store.put_map("item", rows, expected_version=int(body.get("expected_version", -1)), by=who(request), file_name="이카운트 품목 연결"))
        audit(request, "ERP 대응표 변경", "", f"품목 {len(links)}줄 이카운트 연결")
        return meta

    @app.post("/api/projects/{project_id}/purchase/{case_id}/ecount/sync")
    async def ecount_sync(project_id: str, case_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """이 건 품목의 창고별 재고와 발주서를 이카운트에서 읽어 넣는다. 예약량은 이카운트 재고현황에 없어 비운다.
        발주서는 이 건 배정 · 확정을 사람이 정하기 전까지 「불확실」로 센다."""
        seen(request, project_id, "edit_project_plans")
        c = case_or_404(project_id, case_id)
        now = await write(lambda: full(project_id, c))
        codes = sorted({ln["erp"]["code"] for ln in now["result"]["lines"] if ln["erp"]["code"]})
        if not codes:
            raise HTTPException(400, "ERP 품목코드가 연결된 줄이 없습니다. 먼저 품목을 이어 주세요.")
        from datetime import date as _d, datetime as _dt, timedelta as _td, timezone as _tz
        today = _d.today()
        stock = await ecount_call(lambda: cl().stock_by_warehouse(codes, today.strftime("%Y%m%d")))
        orders = await ecount_call(lambda: cl().open_orders((today - _td(days=180)).strftime("%Y%m%d"), today.strftime("%Y%m%d")))
        keep = {(r.get("order_no"), r.get("erp_code")): r for r in c["data"].get("incoming") or [] if r.get("source") == "ecount"}
        incoming = [r for r in c["data"].get("incoming") or [] if r.get("source") != "ecount"]
        for o in orders:
            if o["erp_code"] in codes:
                old = keep.get((o["order_no"], o["erp_code"]), {})
                incoming.append({**o, "state": old.get("state", ""), "assigned": old.get("assigned", "")})  # 사람이 정한 배정 · 확정은 유지
        as_of = _dt.now(_tz.utc).isoformat(timespec="seconds")
        changes = {"stock": {"rows": stock, "as_of": as_of, "source_available": False, "source": f"이카운트 {cl().cfg.public()['mode_label']}"},
                   "incoming": incoming}
        c2 = await write(lambda: store.update(project_id, case_id, expected_version=int(body.get("expected_version", -1)), by=who(request), changes=changes))
        changed(project_id)
        return {**(await write(lambda: full(project_id, c2))), "note": f"재고 {len(stock)}줄 · 발주 {sum(1 for o in orders if o['erp_code'] in codes)}줄을 읽었습니다."}

    def purchase_preview(project_id: str, c: Mapping[str, Any], io_date: str) -> dict[str, Any]:
        out = full(project_id, c)
        rc = out["receipt"]
        if not rc:
            raise ValueError("입고 · 검수 기록이 없습니다. 구매 입력은 검수한 수량으로 합니다.")
        inv = rc["invoice"]
        if not inv.get("doc_no"):
            raise ValueError("매입 증빙 번호가 없습니다. 견적서로 증빙을 대신하지 않습니다.")
        if not c["data"].get("vendor_code"):
            raise ValueError("거래처 코드를 적어 주세요.")
        if not c["data"].get("warehouse"):
            raise ValueError("입고 창고를 적어 주세요.")
        lines = purchase_lines(out["result"], rc, c["data"], io_date=io_date, case_id=c["id"])
        view = {"menu": MENU_KO["purchase"], "mode": cl().cfg.public()["mode_label"], "com_code": cl().cfg.com_code, "vendor": c["data"].get("vendor_code"),
                "warehouse": c["data"].get("warehouse"), "io_date": io_date, "lines": lines, "received_supply": rc["received_supply"],
                "invoice": inv, "diff": rc["diff"], "notes": rc["notes"], "attach": ["승인 BOM", "견적", f"매입 증빙 {inv.get('doc_no')}"]}
        from .design_ir import semantic_hash
        view["print"] = semantic_hash({"lines": lines, "invoice": inv, "mode": view["mode"], "com": view["com_code"]})[:24]
        view["codes"] = out["result"]["codes"]  # 5.0 단위 19: 보내기 전에 코드 확인 여부를 같이 보인다
        return view

    @app.get("/api/projects/{project_id}/purchase/{case_id}/ecount/purchase")
    async def ecount_purchase_preview(project_id: str, case_id: str, request: Request, io_date: str = "") -> dict[str, Any]:
        """보내기 전 화면: 회사 · 메뉴 · 서버 · 거래처 · 창고 · 행 · 합계 · 증빙 차이. 보내지 않는다."""
        ctx = seen(request, project_id)
        c = case_or_404(project_id, case_id)
        from datetime import date as _d
        view = await write(lambda: purchase_preview(project_id, c, io_date or _d.today().isoformat()))
        return {**view, "jobs": store.jobs(case_id), "write": cl().cfg.write, "can_register": bool(ctx.can(REGISTER))}

    @app.post("/api/projects/{project_id}/purchase/{case_id}/ecount/purchase")
    async def ecount_purchase(project_id: str, case_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """사람이 미리보기(print)를 보고 누른 건만 구매 입력으로 보낸다. 응답이 끊기면 결과 미확인으로 두고 다시 보내지 않는다."""
        ctx = seen(request, project_id)
        if not ctx.can(REGISTER):
            raise HTTPException(403, "이카운트 등록 권한이 없습니다.")
        c = case_or_404(project_id, case_id)
        if c["external_no"]:
            raise HTTPException(409, f"이미 ERP 번호 {c['external_no']}가 연결된 건입니다.")
        from datetime import date as _d
        view = await write(lambda: purchase_preview(project_id, c, str(body.get("io_date") or _d.today().isoformat())))
        if str(body.get("print") or "") != view["print"]:
            raise HTTPException(409, "보낼 내용이 미리보기와 달라졌습니다. 다시 확인해 주세요.")
        if view["codes"]["needed"] and not view["codes"]["confirmed"]:  # 5.0 단위 19: 구매 코드 확인 전에는 보내지 않는다
            raise HTTPException(409, {"message": "구매 코드(품목 · 거래처 · 창고 · 부서 · 비용)를 대응표와 대조해 「코드 확인」을 먼저 해 주세요.",
                                      "code": "codes_unconfirmed"})
        if not cl().cfg.write:
            raise HTTPException(409, "이카운트 등록이 꺼져 있습니다. 관리자가 서버 설정(ECOUNT_WRITE)을 켜야 합니다.")
        job = await write(lambda: store.job_begin(project_id, case_id, "purchase", request_print=view["print"], by=who(request), mode=cl().cfg.mode))
        try:
            res = await asyncio.to_thread(cl().save_purchase, view["lines"])
        except EcountError as exc:
            await asyncio.to_thread(store.job_end, job, "unknown" if exc.unknown else "failed", error=str(exc))
            audit(request, "이카운트 구매 입력 실패", project_id, f"{case_id[:8]} {'결과 미확인' if exc.unknown else '거절'}")
            raise HTTPException(409 if exc.unknown else 502, str(exc)) from exc
        await asyncio.to_thread(store.job_end, job, "done", slip_nos=res["slip_nos"])
        number = ",".join(res["slip_nos"]) or f"job-{job[:8]}"
        c2 = await write(lambda: store.set_external(project_id, case_id, expected_version=c["version"], by=who(request), number=number, source="ecount"))
        audit(request, "이카운트 구매 입력", project_id, f"{c2['title'] or case_id[:8]} 전표 {number} ({cl().cfg.mode})")
        changed(project_id)
        return {**(await write(lambda: full(project_id, c2))), "job": next(j for j in store.jobs(case_id) if j["id"] == job)}

    @app.post("/api/projects/{project_id}/purchase/{case_id}/ecount/jobs/{job_id}/resolve")
    async def ecount_job_resolve(project_id: str, case_id: str, job_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """결과를 모르는 등록을 사람이 이카운트 화면에서 보고 정리한다. 등록됐으면 전표 번호를 잇고, 아니면 다시 보낼 수 있게 닫는다."""
        ctx = seen(request, project_id)
        if not ctx.can(REGISTER):
            raise HTTPException(403, "이카운트 등록 권한이 없습니다.")
        c = case_or_404(project_id, case_id)
        registered = bool(body.get("registered"))
        j = await write(lambda: store.job_resolve(case_id, job_id, registered=registered, slip_no=str(body.get("slip_no") or ""), by=who(request),
                                                  note=str(body.get("note") or "")))
        if registered:
            await write(lambda: store.set_external(project_id, case_id, expected_version=c["version"], by=who(request), number=j["slip_nos"], source="ecount-checked"))
        audit(request, "이카운트 등록 결과 정리", project_id, f"{case_id[:8]} {'등록됨' if registered else '등록 안 됨'}")
        changed(project_id)
        return {**(await write(lambda: full(project_id, case_or_404(project_id, case_id)))), "job": j}

    return store
