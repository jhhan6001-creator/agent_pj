"""Platform 4.93.0: 펌웨어 근거 사슬 · 조건표 초안 · 검증 템플릿 주소 (RD-AX 5.0 작업 단위 18, ADR 095). 계산은 core/fw_chain.py.

- 사슬은 읽기만 한다. 주소마다 과제 권한을 다시 확인하고, 팀장 전용 시험 결과는 볼 수 있는 사람에게만 넣는다.
- 조건표 초안은 저장하지 않는다. 사람이 표에서 고친 뒤 기존 「펌웨어 만들기」로 저장한다.
- 템플릿 저장은 승인 권한이 있는 사람이, 전 과정이 확인된 사슬에서만 한다. 적용은 새 보드에만 하고, 핀 · 측정 설계는 확인 전 상태로 만든다.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from fastapi import HTTPException, Request

from . import fw_chain as C
from .lab_compare import LabConflict


def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], who: Callable[..., str], audit: Callable[..., None]) -> C.ChainReader:
    fw_store, make_store = app.state.fw_build, app.state.fw_make
    reader = C.ChainReader(fw_store, make_store, getattr(app.state, "fw_flash", None), getattr(engine, "lab", None))
    templates = C.TemplateStore(engine.settings.db_path)
    app.state.fw_chain, app.state.fw_templates = reader, templates
    engine.fw_chain = reader  # 코파일럿 선택 대상(HEX)의 서버 재조회가 쓴다

    def seen(request: Request, pid: str, need: str = "") -> Any:
        ctx = ensure_visible(request, pid)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "펌웨어 근거를 볼 권한이 없습니다.")
        if need and not ctx.can(need):
            raise HTTPException(403, "검증 템플릿 저장은 승인 권한이 있는 사람이 합니다." if need == "approve_gates"
                                else "이 과제에 보드 · 측정 설계를 만들 권한이 없습니다.")
        return ctx

    def lead(ctx: Any) -> bool:
        return bool(ctx.can("view_lead_only_artifacts"))

    def source_line(request: Request, t: dict[str, Any]) -> dict[str, Any]:
        src = t["source"]
        try:
            ensure_visible(request, src["project_id"])
            known = True
        except HTTPException:
            known = False
        return {"board": src.get("board", ""), "rev": src.get("rev", ""), "verified_at": src.get("verified_at", ""),
                "project_id": src["project_id"] if known else "", "hex_sha256": src.get("hex_sha256", "")[:16] if known else ""}

    def template_out(request: Request, t: dict[str, Any], mcu: str = "") -> dict[str, Any]:
        return {"id": t["id"], "name": t["name"], "mcu_part": t["mcu_part"], "made_by": t["made_by"], "made_at": t["made_at"],
                "summary": C.summary(t["body"]), "source": source_line(request, t), "applicable": C.applicable(t["body"], mcu),
                "steps": C.apply_steps(t["body"])}

    @app.get("/api/projects/{project_id}/fw/chain")
    async def fw_chain(project_id: str, request: Request, board: str = "") -> dict[str, Any]:
        ctx = seen(request, project_id)
        try:
            got = await asyncio.to_thread(reader.chains, project_id, board, lead=lead(ctx))
        except KeyError as exc:
            raise HTTPException(404, "펌웨어 빌드 화면에서 보드와 핀 연결표를 먼저 정해 주세요.") from exc
        got["can"] = {"save_template": ctx.can("approve_gates"), "apply_template": ctx.can("edit_project_plans")}
        got["templates"] = [template_out(request, t, got["mcu_part"]) for t in templates.all()]
        return got

    @app.post("/api/projects/{project_id}/fw/make/draft")
    async def fw_chain_draft(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """하고 싶은 동작 글 → 조건표 초안. 저장하지 않고 모델도 부르지 않는다."""
        seen(request, project_id)
        b = fw_store.board(project_id, str(body.get("board") or ""))
        if not b:
            raise HTTPException(404, "펌웨어 빌드 화면에서 보드와 핀 연결표를 먼저 정해 주세요.")
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "하고 싶은 동작을 한두 문장으로 적어 주세요.")
        return C.draft_spec(text, b["bindings"])

    @app.post("/api/projects/{project_id}/fw/templates")
    async def fw_template_save(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "approve_gates")
        board = str(body.get("board") or "")
        sha = str(body.get("sha256") or "").lower()
        try:  # 템플릿은 팀에 공유하므로 팀이 볼 수 있는 근거로만 판정한다(팀장 전용 시험은 세지 않는다)
            got = await asyncio.to_thread(reader.chains, project_id, board, lead=False)
        except KeyError as exc:
            raise HTTPException(404, "보드를 찾을 수 없습니다.") from exc
        chain = next((c for c in got["chains"] if c["sha256"] == sha), None)
        if not chain:
            raise HTTPException(404, "이 보드의 HEX 근거를 찾을 수 없습니다.")
        if not chain["verified"]:
            raise HTTPException(409, {"message": "전 과정이 기록으로 확인된 HEX 만 템플릿으로 남깁니다.", "headline": chain["headline"]})
        b = fw_store.board(project_id, board) or {}
        spec = make_store.spec(project_id, next(s for s in chain["stages"] if s["key"] == "spec")["ref"]["spec_id"]) or {}
        lab_stage = next(s for s in chain["stages"] if s["key"] == "lab")
        plans = C.tests_of(engine.lab.plans(project_id), lab_stage.get("tests") or [])
        tbody = C.template_body(chain, b, spec["spec"], plans)
        src = {"project_id": project_id, "board": board, "rev": chain["rev"], "hex_sha256": sha, "hex_id": chain["hex_id"],
               "make_id": chain["make_id"], "spec_seq": spec["seq"], "job_id": next(s for s in chain["stages"] if s["key"] == "write")["ref"]["job_id"],
               "results": [r["result_id"] for r in lab_stage["results"] if r["purpose"] == "acceptance"], "verified_at": C._now()}
        name = " ".join(str(body.get("name") or "").split())[:80] or f"{board} {chain['rev']} 검증 템플릿"
        t, new = await asyncio.to_thread(templates.save, name, tbody, src, who(request))
        if new:
            audit(request, "펌웨어 검증 템플릿 저장", project_id, f"{board} {chain['rev']} {name}")
            engine.changes.record(entity="fw_template", label="펌웨어 검증 템플릿", project_id=project_id, entity_id=t["id"], title=name,
                                  verb="저장", need="view_artifacts")
        return {"template": template_out(request, t, b.get("mcu_part", "")), "new": new}

    @app.post("/api/projects/{project_id}/fw/templates/{template_id}/apply")
    async def fw_template_apply(project_id: str, template_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        t = templates.get(template_id)
        if not t:
            raise HTTPException(404, "템플릿을 찾을 수 없습니다.")
        board = " ".join(str(body.get("board") or "").split())[:80]
        if not board:
            raise HTTPException(400, "새 보드 이름을 적어 주세요.")
        if fw_store.board(project_id, board):
            raise HTTPException(409, "이미 있는 보드입니다. 템플릿은 새 보드에만 적용합니다. 다른 이름을 적어 주세요.")
        tb = t["body"]
        me = who(request)
        try:
            b = await asyncio.to_thread(fw_store.set_board, project_id, board, tb["mcu_part"], C.fresh_bindings(tb), me)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        spec, _ = await asyncio.to_thread(make_store.save_spec, project_id, board, tb["spec"], me)
        made, skipped = [], []
        for test in tb.get("tests") or []:
            try:
                p = await asyncio.to_thread(engine.lab.save_plan, project_id, C.plan_for(test, board), me,
                                            reason=f"템플릿 「{t['name']}」에서 기준 구조만 가져옴")
                made.append({"id": p["id"], "test_no": p["test_no"], "status": p["status"]})
            except (LabConflict, ValueError) as exc:
                skipped.append({"test_no": test.get("test_no", ""), "why": str(exc)})
        audit(request, "펌웨어 검증 템플릿 적용", project_id, f"{t['name']} → {board}")
        engine.changes.record(entity="fw_template", label="펌웨어 검증 템플릿", project_id=project_id, entity_id=t["id"],
                              title=f"{t['name']} → {board}", verb="적용", need="view_artifacts")
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "펌웨어 보드 · 측정 설계 갱신"})
        return {"board": b["board"], "pins_unverified": len(b["bindings"]), "spec": {"id": spec["id"], "seq": spec["seq"]},
                "plans": made, "skipped": skipped, "steps": C.apply_steps(tb), "applicable": C.applicable(tb, b["mcu_part"])}

    return reader
