"""Platform 4.97.0 · 정밀 검사 주소 (RD-AX 5.0 작업 단위 17, ADR 099). 계산과 규칙은 core/solid_check.py.

- 보기(등록 솔리드 · 검사 미리보기 · 기록 · 지금 상태)는 과제 산출물 보기 권한, 등록 · 고치기 · 지우기 · 기록 · 재검사는 과제 계획 고치기 권한.
- 고치기는 읽은 판(base_version)이 지금 판과 같을 때만 받는다. 다르면 409 로 돌려 남의 변경을 덮지 않는다.
- 기록 · 재검사는 같은 요청 번호로 한 번만 접수한다(ADR 079). 모델을 부르지 않는다.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from fastapi import HTTPException, Request

from . import request_numbers
from .solid_check import SolidService, SolidStore

KIND = "solid_check"


def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], who: Callable[[Request], str], audit: Callable[..., None],
            accept_once: Callable[..., dict[str, Any]]) -> SolidService:
    svc = SolidService(SolidStore(engine.settings.db_path))
    engine.solids = svc  # 코파일럿 선택 대상(kind=solid_check)이 다시 읽는다

    def seen(request: Request, project_id: str, need: str = "") -> Any:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "정밀 검사를 볼 권한이 없습니다.")
        if need and not ctx.can(need):
            raise HTTPException(403, "솔리드 등록과 검사 기록은 과제 계획을 고칠 수 있는 사람이 남깁니다.")
        return ctx

    def changed(project_id: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "정밀 검사 갱신"})

    async def run(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except KeyError as exc:
            raise HTTPException(404, "솔리드나 검사 기록을 찾을 수 없습니다.") from exc
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    def one(project_id: str, check_id: str) -> dict[str, Any]:
        rec = svc.store.check(project_id, check_id)
        if rec is None:
            raise HTTPException(404, "검사 기록을 찾을 수 없습니다.")
        return rec

    def brief(project_id: str, rec: dict[str, Any]) -> dict[str, Any]:
        return {**{k: rec[k] for k in ("id", "label", "summary", "supersedes", "superseded_by", "created_by", "created_at")},
                "state": svc.state(project_id, rec), "counts": rec["snapshot"]["result"]["counts"]}

    @app.get("/api/projects/{project_id}/solids")
    async def solids_list(project_id: str, request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id)
        return await run(lambda: {"solids": svc.store.bodies(project_id), "access": {"edit": bool(ctx.can("edit_project_plans"))},
                                  "checks": [brief(project_id, r) for r in svc.store.checks(project_id)[:50]]})

    @app.post("/api/projects/{project_id}/solids")
    async def solids_add(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        s = await run(lambda: svc.store.add(project_id, body, who(request)))
        audit(request, "정밀 검사 솔리드 등록", project_id, f"{s['label']} {s['spec']['name']}")
        changed(project_id)
        return {"solid": s}

    @app.put("/api/projects/{project_id}/solids/{solid_id}")
    async def solids_put(project_id: str, solid_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        spec = body.get("spec") if isinstance(body.get("spec"), dict) else body
        s = await run(lambda: svc.store.update(project_id, solid_id, spec, body.get("base_version"), who(request)))
        audit(request, "정밀 검사 솔리드 수정", project_id, f"{s['label']} {s['version']}판")
        changed(project_id)
        return {"solid": s}

    @app.delete("/api/projects/{project_id}/solids/{solid_id}")
    async def solids_delete(project_id: str, solid_id: str, request: Request) -> dict[str, Any]:
        seen(request, project_id, "edit_project_plans")
        await run(lambda: svc.store.remove(project_id, solid_id, who(request)))
        audit(request, "정밀 검사 솔리드 삭제", project_id, solid_id)
        changed(project_id)
        return {"ok": True}

    @app.post("/api/projects/{project_id}/solids/preview")
    async def solids_preview(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """검사 미리보기. 저장하지 않는다."""
        seen(request, project_id)
        ids = [str(x) for x in body.get("solids") or []]
        return await run(lambda: svc.preview(project_id, ids, body.get("rules"), body.get("pairs")))

    @app.post("/api/projects/{project_id}/solid-checks")
    async def solid_record(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """검사 기록(CK-n): 그때의 솔리드 판 · 지문 · 규칙 · 결과 · 보고서를 고정한다."""
        seen(request, project_id, "edit_project_plans")
        ids = [str(x) for x in body.get("solids") or []]
        rid = request_numbers.pick(request.headers, body)
        content = {k: body.get(k) for k in ("solids", "pairs", "rules", "note")}

        def work() -> dict[str, Any]:
            rec = svc.record(project_id, ids, body.get("rules"), who(request), explicit=body.get("pairs"), note=str(body.get("note") or ""))
            return {"check": rec, "now": svc.now(project_id, rec)}
        out = await run(lambda: accept_once(request, KIND, project_id, rid, content, work))
        audit(request, "정밀 검사 기록", project_id, f"{out['check']['label']} {out['check']['summary'][:80]}")
        changed(project_id)
        return out

    @app.get("/api/projects/{project_id}/solid-checks/{check_id}")
    async def solid_get(project_id: str, check_id: str, request: Request) -> dict[str, Any]:
        """당시 보기(기록)와 최신과 비교(지금 솔리드로 같은 조건 다시 계산, 저장하지 않음)."""
        seen(request, project_id)
        rec = one(project_id, check_id)
        return await run(lambda: {"check": rec, "now": svc.now(project_id, rec)})

    @app.post("/api/projects/{project_id}/solid-checks/{check_id}/recheck")
    async def solid_recheck(project_id: str, check_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """지금 솔리드로 재검사해 새 기록을 남긴다. 앞 기록은 지우지 않고 잇는다."""
        seen(request, project_id, "edit_project_plans")
        rec = one(project_id, check_id)
        rid = request_numbers.pick(request.headers, body)

        def work() -> dict[str, Any]:
            out = svc.recheck(project_id, rec, who(request), rules=body.get("rules") if isinstance(body.get("rules"), dict) else None)
            return {**out, "now": svc.now(project_id, out["check"])}
        out = await run(lambda: accept_once(request, KIND + "_recheck", project_id, rid, {"check": check_id, "rules": body.get("rules")}, work))
        audit(request, "정밀 검사 재검사", project_id, f"{rec['label']} → {out['check']['label']}")
        changed(project_id)
        return out

    return svc
