"""Platform 4.99.0 · 조립 경로 · 제조 파일 · 시뮬레이션 범위 실행 주소 (RD-AX 5.0 작업 단위 20, ADR 101).

계산은 core/assembly_path.py · core/fab_files.py · core/sim_runs.py. 모델을 부르지 않는다.
- 보기 · 미리보기 · 제조 파일 읽기는 과제 산출물 보기 권한, 기록(AP-n · SIM-n) · 재실행은 과제 계획 고치기 권한.
- 제조 파일은 읽고 돌려줄 뿐 저장하지 않는다(파일 이름 · 개수만 감사 기록에 남김).
- 기록 · 재실행은 같은 요청 번호로 한 번만 접수한다(ADR 079).
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from fastapi import HTTPException, Request

from . import fab_files, request_numbers, sim_runs
from .assembly_path import AssemblyService


def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], who: Callable[[Request], str], audit: Callable[..., None],
            accept_once: Callable[..., dict[str, Any]]) -> tuple[AssemblyService, sim_runs.SimService]:
    paths = AssemblyService(engine.settings.db_path, engine.solids)
    sims = sim_runs.SimService(engine.settings.db_path)
    engine.assembly_paths, engine.sim_runs = paths, sims

    def seen(request: Request, project_id: str, need: str = "") -> Any:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "정밀 검사를 볼 권한이 없습니다.")
        if need and not ctx.can(need):
            raise HTTPException(403, "조립 경로 · 시뮬레이션 기록은 과제 계획을 고칠 수 있는 사람이 남깁니다.")
        return ctx

    def changed(project_id: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "정밀 검사 갱신"})

    async def run(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except KeyError as exc:
            raise HTTPException(404, "솔리드나 기록을 찾을 수 없습니다.") from exc
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ------------------------------------------------------------ 조립 경로
    def path_brief(project_id: str, rec: dict[str, Any]) -> dict[str, Any]:
        return {**{k: rec[k] for k in ("id", "label", "summary", "created_by", "created_at")}, "state": paths.solids.state(project_id, rec),
                "counts": rec["snapshot"]["result"]["counts"]}

    @app.get("/api/projects/{project_id}/assembly-paths")
    async def assembly_list(project_id: str, request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id)
        return await run(lambda: {"paths": [path_brief(project_id, r) for r in paths.list(project_id)],
                                  "access": {"edit": bool(ctx.can("edit_project_plans"))}})

    @app.post("/api/projects/{project_id}/assembly-paths/preview")
    async def assembly_preview(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """조립 경로 미리보기. 저장하지 않는다."""
        seen(request, project_id)
        return await run(lambda: paths.preview(project_id, body.get("steps"), body.get("fixed"), body.get("rules")))

    @app.post("/api/projects/{project_id}/assembly-paths")
    async def assembly_record(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """조립 경로 기록(AP-n): 그때의 솔리드 판 · 지문 · 단계 · 규칙 · 결과를 고정한다."""
        seen(request, project_id, "edit_project_plans")
        rid = request_numbers.pick(request.headers, body)
        content = {k: body.get(k) for k in ("steps", "fixed", "rules", "note")}

        def work() -> dict[str, Any]:
            rec = paths.record(project_id, body.get("steps"), body.get("fixed"), body.get("rules"), who(request), str(body.get("note") or ""))
            return {"path": rec, "now": paths.now(project_id, rec)}
        out = await run(lambda: accept_once(request, "assembly_path", project_id, rid, content, work))
        audit(request, "조립 경로 기록", project_id, f"{out['path']['label']} {out['path']['summary'][:80]}")
        changed(project_id)
        return out

    @app.get("/api/projects/{project_id}/assembly-paths/{path_id}")
    async def assembly_get(project_id: str, path_id: str, request: Request) -> dict[str, Any]:
        seen(request, project_id)
        rec = paths.get(project_id, path_id)
        if rec is None:
            raise HTTPException(404, "조립 경로 기록을 찾을 수 없습니다.")
        return await run(lambda: {"path": rec, "now": paths.now(project_id, rec)})

    # ------------------------------------------------------------ 제조 파일(저장 안 함)
    @app.get("/api/projects/{project_id}/fab/formats")
    async def fab_formats(project_id: str, request: Request) -> dict[str, Any]:
        seen(request, project_id)
        return fab_files.formats()

    @app.post("/api/projects/{project_id}/fab/read")
    async def fab_read(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """제조 파일을 읽고 묶어 대조한다. 파일은 저장하지 않는다."""
        seen(request, project_id)
        files = body.get("files") if isinstance(body.get("files"), list) else []
        out = await run(lambda: fab_files.read(files, stackup=body.get("stackup"), rules=body.get("rules")))
        audit(request, "제조 파일 읽기(저장 안 함)", project_id, f"{len(out['files'])}개 " + ", ".join(f["name"] for f in out["files"])[:120])
        return out

    # ------------------------------------------------------------ 시뮬레이션 범위 실행
    @app.get("/api/projects/{project_id}/sim-runs")
    async def sim_list(project_id: str, request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id)
        return await run(lambda: {"runs": sims.list(project_id), "models": sim_runs.limits(), "access": {"edit": bool(ctx.can("edit_project_plans"))}})

    @app.post("/api/projects/{project_id}/sim-runs/preview")
    async def sim_preview(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id)
        return await run(lambda: sims.preview(body))

    @app.post("/api/projects/{project_id}/sim-runs")
    async def sim_record(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """시뮬레이션 기록(SIM-n): 조건 · 표 · 경계값 · 대조 결과 · 결과 지문을 고정한다."""
        seen(request, project_id, "edit_project_plans")
        rid = request_numbers.pick(request.headers, body)
        content = {k: body.get(k) for k in ("model_id", "inputs", "sweep", "criterion", "note")}
        out = await run(lambda: accept_once(request, "sim_run", project_id, rid, content, lambda: {"run": sims.record(project_id, body, who(request))}))
        audit(request, "시뮬레이션 기록", project_id, f"{out['run']['label']} {out['run']['summary'][:80]}")
        changed(project_id)
        return out

    @app.get("/api/projects/{project_id}/sim-runs/{sim_id}")
    async def sim_get(project_id: str, sim_id: str, request: Request) -> dict[str, Any]:
        seen(request, project_id)
        rec = sims.get(project_id, sim_id)
        if rec is None:
            raise HTTPException(404, "시뮬레이션 기록을 찾을 수 없습니다.")
        return {"run": rec}

    @app.post("/api/projects/{project_id}/sim-runs/{sim_id}/rerun")
    async def sim_rerun(project_id: str, sim_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """같은 조건으로 다시 계산해 새 기록(SIM-n)으로 남기고 결과 지문을 견준다."""
        seen(request, project_id, "edit_project_plans")
        rec = sims.get(project_id, sim_id)
        if rec is None:
            raise HTTPException(404, "시뮬레이션 기록을 찾을 수 없습니다.")
        rid = request_numbers.pick(request.headers, body)
        out = await run(lambda: accept_once(request, "sim_rerun", project_id, rid, {"run": sim_id}, lambda: sims.rerun(project_id, rec, who(request))))
        audit(request, "시뮬레이션 재실행", project_id, f"{rec['label']} → {out['run']['label']} {'같음' if out['same'] else '다름'}")
        changed(project_id)
        return out

    return paths, sims
