"""Platform 4.67.0: 시험 결과 대조 주소 (LAB-01, ADR 068). 계산과 저장은 core/lab_compare.py 가 한다.

- 주소마다 과제 권한을 다시 확인한다. 측정 설계 · 측정은 과제 계획을 고칠 수 있는 사람이, 기준 승인은 승인 권한이 있는 사람이 한다.
- 시료의 보드 · 판본 · HEX 는 보드 기록 이력(ADR 065)이 있으면 그 값을 쓴다. 화면이 보낸 값은 시험자가 적은 값으로만 남긴다.
- 과제 기준(ADR 064)의 요구에 묶은 설계는, 그 요구가 승인 뒤 바뀌었으면 결과를 미판정(기준 변경)으로 둔다.
- 팀장 전용으로 남긴 결과는 팀장 전용 자료를 볼 수 있는 사람에게만 보인다.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable, Optional

from fastapi import File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .lab_compare import (PURPOSE_KO, QUANTITIES, REASONS, SHARES, VERDICT_KO, LabConflict, MAX_UPLOAD, _same, handoff, title_line)


def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], who: Callable[..., str], audit: Callable[..., None]) -> None:
    store = engine.lab

    def seen(request: Request, project_id: str, need: str = "") -> Any:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "시험 결과를 볼 권한이 없습니다.")
        if need and not ctx.can(need):
            raise HTTPException(403, "기준 승인은 승인 권한이 있는 사람이 합니다." if need == "approve_gates" else "측정 설계 · 측정을 할 권한이 없습니다.")
        return ctx

    def lead_ok(ctx: Any) -> bool:
        return bool(ctx.can("view_lead_only_artifacts"))

    def plan_or_404(project_id: str, plan_id: str) -> dict[str, Any]:
        p = store.plan(project_id, plan_id)
        if not p:
            raise HTTPException(404, "측정 설계를 찾을 수 없습니다.")
        return p

    async def write(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except KeyError as exc:
            raise HTTPException(404, "측정 설계나 파일을 찾을 수 없습니다.") from exc
        except LabConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    def changed(project_id: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "시험 결과 갱신"})

    # ------------------------------------------------------------ 과제 기준과의 연결
    def requirements(project_id: str) -> list[dict[str, Any]]:
        """지금 쓰는 승인 기준판의 요구 항목. 설계를 열 때 고를 수 있게 보인다(값은 사람이 숫자로 옮긴다)."""
        bs = getattr(engine, "baselines", None)
        out = []
        for b in (bs.currents(project_id) if bs else []):
            for k, it in bs.items(b["id"]).items():
                if it["kind"] == "requirement":
                    out.append({"baseline_id": b["id"], "board": b["board"], "board_rev": b["board_rev"], "seq": b["seq"], "key": k,
                                "title": it["title"], "print": it["print"], **{f: it["fields"].get(f, "") for f in ("value", "tolerance", "condition")}})
        return out

    def basis_for(project_id: str, body: dict[str, Any]) -> Optional[dict[str, Any]]:
        key, board = body.get("req_key", ""), body.get("board", "")
        hit = next((r for r in requirements(project_id) if r["key"] == key and (not board or _same(r["board"], board))), None) if key else None
        if not hit:
            return None
        return {"baseline_id": hit["baseline_id"], "req_print": hit["print"],
                "req_text": " · ".join(x for x in (hit["title"], hit["value"], hit["tolerance"], hit["condition"]) if x)}

    def stale(project_id: str, plan: dict[str, Any]) -> bool:
        body = plan["body"]
        if not body.get("req_print"):
            return False
        now = basis_for(project_id, body)
        return not now or now["req_print"] != body["req_print"]

    # ------------------------------------------------------------ 시료의 대상 대조 (펌웨어 → 시험)
    def target(project_id: str, plan: dict[str, Any], sample: dict[str, Any]) -> tuple[dict[str, Any], str, list[str]]:
        body, reasons = plan["body"], []
        s = {k: " ".join(str(sample.get(k) or "").split())[:80] for k in ("sample_id", "board", "board_rev", "build", "hex_sha256", "flash_job", "note")}
        s["hex_sha256"] = s["hex_sha256"].lower()[:64]
        s["source"] = "시험자 기재"
        if s["flash_job"]:
            fl = getattr(app.state, "fw_flash", None)
            job = fl.job(s["flash_job"], project_id) if fl else None
            if not job:
                raise HTTPException(404, "보드 기록 이력을 찾을 수 없습니다.")
            from .fw_flash import proofs

            hx = fl.hex_row(job["hex_id"], project_id) if job.get("hex_id") else None
            if (s["board"] and not _same(s["board"], job["board"])) or (s["board_rev"] and not _same(s["board_rev"], job["rev"])):
                reasons.append("WRITE_OTHER_BOARD")
            s.update(board=job["board"], board_rev=job["rev"], hex_sha256=(hx or {}).get("sha256", ""), source="보드 기록 이력",
                     verified=proofs(job)["verified"])
            if s["verified"] != "ok":
                reasons.append("WRITE_NOT_VERIFIED")
        same = all(not body.get(k) or _same(body[k], s[t]) for k, t in (("board", "board"), ("board_rev", "board_rev")))
        if body.get("hex_sha256") and body["hex_sha256"] != s["hex_sha256"]:
            same = False
        if stale(project_id, plan):
            reasons.append("CRITERIA_STALE")
        return s, "acceptance" if same else "comparison", reasons

    # ------------------------------------------------------------ 화면 자료
    def visible(ctx: Any, results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [r for r in results if r["share"] != "lead_only" or lead_ok(ctx)]

    def slim(r: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in r.items() if k != "wave"}

    def home(request: Request, ctx: Any, project_id: str) -> dict[str, Any]:
        plans = store.plans(project_id)
        out = []
        for p in plans:
            latest = visible(ctx, store.latest(project_id, p["id"]))
            out.append({**p, "stale": stale(project_id, p), "summary": title_line(p["body"]["title"], latest) if latest else "",
                        "latest": [slim(r) for r in latest], "history": len(visible(ctx, store.results(project_id, p["id"])))})
        return {"plans": out, "requirements": requirements(project_id), "quantities": QUANTITIES, "shares": SHARES,
                "verdicts": VERDICT_KO, "purposes": PURPOSE_KO, "reasons": {k: v[0] for k, v in REASONS.items()}, "max_upload": MAX_UPLOAD,
                "access": {"edit": ctx.can("edit_project_plans"), "approve": ctx.can("approve_gates"), "lead": lead_ok(ctx)}}

    @app.get("/api/projects/{project_id}/lab")
    async def lab_home(project_id: str, request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id)
        return await asyncio.to_thread(home, request, ctx, project_id)

    @app.post("/api/projects/{project_id}/lab/plans")
    async def lab_plan_open(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        plan = body.get("plan") or {}
        p = await write(lambda: store.save_plan(project_id, plan, who(request), from_id=str(body.get("from_id") or ""),
                                                reason=str(body.get("reason") or ""), basis=basis_for(project_id, plan)))
        audit(request, "측정 설계 열기", project_id, f"{p['test_no']} 판 {p['seq']:02d}")
        changed(project_id)
        return p

    @app.put("/api/projects/{project_id}/lab/plans/{plan_id}")
    async def lab_plan_edit(project_id: str, plan_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        plan = body.get("plan") or {}
        p = await write(lambda: store.save_plan(project_id, plan, who(request), plan_id=plan_id, basis=basis_for(project_id, plan)))
        changed(project_id)
        return p

    @app.delete("/api/projects/{project_id}/lab/plans/{plan_id}")
    async def lab_plan_drop(project_id: str, plan_id: str, request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        await write(lambda: store.drop(project_id, plan_id))
        changed(project_id)
        return {"dropped": plan_id}

    @app.post("/api/projects/{project_id}/lab/plans/{plan_id}/approve")
    async def lab_plan_approve(project_id: str, plan_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "approve_gates")
        p = await write(lambda: store.approve(project_id, plan_id, str(body.get("print") or ""), who(request), str(body.get("note") or "")))
        audit(request, "측정 기준 승인", project_id, f"{p['test_no']} 판 {p['seq']:02d}")
        changed(project_id)
        return p

    @app.post("/api/projects/{project_id}/lab/uploads")
    async def lab_upload(project_id: str, request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        data = await file.read(MAX_UPLOAD + 1)
        up = await write(lambda: store.upload(project_id, file.filename or "data.csv", data, who(request)))
        return {k: up[k] for k in ("sha256", "name", "bytes", "uploaded_by", "uploaded_at", "duplicate")}

    @app.post("/api/projects/{project_id}/lab/plans/{plan_id}/preview")
    async def lab_preview(project_id: str, plan_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        p = plan_or_404(project_id, plan_id)
        return await write(lambda: store.preview(project_id, p, str(body.get("upload") or "")))

    @app.post("/api/projects/{project_id}/lab/plans/{plan_id}/runs")
    async def lab_run(project_id: str, plan_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        p = plan_or_404(project_id, plan_id)
        sample, purpose, reasons = await asyncio.to_thread(target, project_id, p, dict(body.get("sample") or {}))
        r = await write(lambda: store.run(project_id, p, str(body.get("upload") or ""), str(body.get("layout") or ""), sample, who(request),
                                          share=str(body.get("share") or "team"), context_reasons=reasons, purpose=purpose))
        if not r.get("reused"):
            audit(request, "시험 결과 기록", project_id, f"{r['test_no']} {r['sample_id']} {r['verdict_label']}")
            changed(project_id)
        return r

    @app.get("/api/projects/{project_id}/lab/results/{result_id}")
    async def lab_result(project_id: str, result_id: str, request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id)
        r = await asyncio.to_thread(store.result, project_id, result_id)
        if not r or not visible(ctx, [r]):
            raise HTTPException(404, "시험 결과를 찾을 수 없습니다.")
        return r

    @app.get("/api/projects/{project_id}/lab/results/{result_id}/files/{which}")
    async def lab_result_file(project_id: str, result_id: str, which: str, request: Request) -> FileResponse:
        ctx = seen(request, project_id)
        r = await asyncio.to_thread(store.result, project_id, result_id)
        if not r or not visible(ctx, [r]):
            raise HTTPException(404, "시험 결과를 찾을 수 없습니다.")
        try:
            path = store.file_path(project_id, r, which)
        except KeyError as exc:
            raise HTTPException(404, "파일을 찾을 수 없습니다.") from exc
        name = path.name if which == "raw" else f"{r['test_no']}_{r['sample_id']}_{path.name}"
        return FileResponse(path, filename=name, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    @app.get("/api/projects/{project_id}/lab/handoff")
    async def lab_handoff(project_id: str, request: Request) -> dict[str, Any]:
        """시험 → 비서. 시료마다 마지막 결과만, 미판정 · 비교용은 완료 실적에서 뺀다."""
        ctx = seen(request, project_id)

        def build() -> dict[str, Any]:
            rows = [handoff(r) for p in store.plans(project_id) for r in visible(ctx, store.latest(project_id, p["id"]))]
            return {"items": rows, "done": sum(1 for r in rows if r["counts_toward_done"])}
        return await asyncio.to_thread(build)
