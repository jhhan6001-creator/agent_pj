"""Platform 4.92.0 · 평면 검토 주소 (RD-AX 5.0 작업 단위 13, ADR 094). 계산과 규칙은 core/planar_review.py.

- 보기(검토 위치 · 세 칸 · 기록 목록 · 지난 결정 다시 쓰기)는 과제 산출물 보기 권한, 기록 · 재검사 · 결정은 과제 계획 고치기 권한.
- 팀장 전용 자료가 연결된 기준 항목은 볼 수 있는 사람만 검토한다. 못 보는 사람의 목록에서는 그 기록을 뺀다(있다는 사실도 알리지 않는다).
- 기록 · 재검사는 같은 요청 번호로 한 번만 접수한다(ADR 079). 기준판에는 쓰지 않는다.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from fastapi import HTTPException, Request

from . import request_numbers
from .planar_review import PlanarService, PlanarStore, reapply

KIND = "planar_review"


def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], who: Callable[[Request], str], audit: Callable[..., None],
            hidden: Callable[[Request, str], set[str]], accept_once: Callable[..., dict[str, Any]],
            lead_only: Callable[[str], set[str]] | None = None) -> PlanarService:
    svc = PlanarService(engine.baselines, PlanarStore(engine.settings.db_path), lead_only)
    engine.planar = svc  # 코파일럿 선택 대상(kind=planar)이 다시 읽는다

    def seen(request: Request, project_id: str, need: str = "") -> Any:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "과제 기준을 볼 권한이 없습니다.")
        if need and not ctx.can(need):
            raise HTTPException(403, "평면 검토 기록은 과제 계획을 고칠 수 있는 사람이 남깁니다.")
        return ctx

    def secret_keys(request: Request, project_id: str, baseline_id: str) -> set[str]:
        hide = hidden(request, project_id)
        if not hide:
            return set()
        items = engine.baselines.items(baseline_id)
        return {k for k, it in items.items() if (it.get("source") or {}).get("type") == "artifact" and it["source"].get("id") in hide}

    def guard(request: Request, project_id: str, baseline_id: str, keys: list[str]) -> None:
        if set(keys) & secret_keys(request, project_id, baseline_id):
            raise HTTPException(403, "팀장만 볼 수 있는 항목이 있어 검토할 수 없습니다.")

    def visible_rec(request: Request, project_id: str, rec: dict[str, Any]) -> bool:
        return not ({rec["part_key"], rec["mech_key"]} & secret_keys(request, project_id, rec["baseline_id"]))

    def changed(project_id: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "평면 검토 갱신"})

    async def run(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except KeyError as exc:
            raise HTTPException(404, "기준판이나 항목을 찾을 수 없습니다.") from exc
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    def one(project_id: str, review_id: str) -> dict[str, Any]:
        rec = svc.store.get(project_id, review_id)
        if rec is None:
            raise HTTPException(404, "평면 검토 기록을 찾을 수 없습니다.")
        return rec

    def full(project_id: str, rec: dict[str, Any]) -> dict[str, Any]:
        return {"review": rec, "now": svc.now(project_id, rec), "decisions": svc.store.decisions(project_id, [rec["id"]])}

    @app.post("/api/projects/{project_id}/planar/view")
    async def planar_view(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """차이 행 → 검토 위치. 저장하지 않는다. 같은 부품의 기록과 지금 상태도 함께 준다."""
        seen(request, project_id)
        bid, part = str(body.get("baseline_id") or ""), str(body.get("part") or "")
        mech, axis = str(body.get("mech") or ""), str(body.get("axis") or "")
        guard(request, project_id, bid, [part, mech]) if bid else None

        def build() -> dict[str, Any]:
            out = svc.view(project_id, bid, part, mech, axis, body.get("rules") if isinstance(body.get("rules"), dict) else None)
            secret = secret_keys(request, project_id, bid)
            out["candidates"] = [c for c in out["candidates"] if c["key"] not in secret]
            recs = [r for r in svc.store.list(project_id, out["baseline"]["board"], part) if visible_rec(request, project_id, r)]
            out["reviews"] = [{**{k: r[k] for k in ("id", "label", "mech_key", "axis", "status", "board_rev", "created_by", "created_at",
                                                     "superseded_by")}, "state": svc.now(project_id, r)["state"]} for r in recs[:20]]
            return out
        return await run(build)

    @app.post("/api/projects/{project_id}/planar/reviews")
    async def planar_record(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """검토 기록(RV) 하나: 그때의 판 · 칸 값 · 기준과 세 칸을 고정한다."""
        seen(request, project_id, "edit_project_plans")
        bid, part, mech, axis = (str(body.get(k) or "") for k in ("baseline_id", "part", "mech", "axis"))
        guard(request, project_id, bid, [part, mech])
        rid = request_numbers.pick(request.headers, body)
        content = {k: body.get(k) for k in ("baseline_id", "part", "mech", "axis", "rules", "note")}

        def work() -> dict[str, Any]:
            rec = svc.record(project_id, bid, part, mech, axis, body.get("rules") or {}, who(request), note=str(body.get("note") or ""))
            return full(project_id, rec)
        out = await run(lambda: accept_once(request, KIND, project_id, rid, content, work))
        audit(request, "평면 검토 기록", project_id, f"{out['review']['label']} {part}·{mech} {axis}")
        changed(project_id)
        return out

    @app.get("/api/projects/{project_id}/planar/reviews")
    async def planar_list(project_id: str, request: Request, board: str = "", key: str = "") -> dict[str, Any]:
        seen(request, project_id)

        def build() -> dict[str, Any]:
            recs = [r for r in svc.store.list(project_id, board, key) if visible_rec(request, project_id, r)]
            return {"reviews": [{**{k: r[k] for k in ("id", "label", "board", "board_rev", "part_key", "mech_key", "axis", "status",
                                                        "supersedes", "superseded_by", "created_by", "created_at")},
                                 "summary": r["snapshot"]["compare"].get("summary", ""), "state": svc.now(project_id, r)["state"]}
                                for r in recs[:100]]}
        return await run(build)

    @app.get("/api/projects/{project_id}/planar/reviews/{review_id}")
    async def planar_get(project_id: str, review_id: str, request: Request) -> dict[str, Any]:
        """당시 보기(기록)와 최신과 비교(지금 판에서 같은 조건으로 다시 계산, 저장하지 않음)."""
        seen(request, project_id)
        rec = one(project_id, review_id)
        if not visible_rec(request, project_id, rec):
            raise HTTPException(404, "평면 검토 기록을 찾을 수 없습니다.")
        return await run(lambda: full(project_id, rec))

    @app.post("/api/projects/{project_id}/planar/reviews/{review_id}/recheck")
    async def planar_recheck(project_id: str, review_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """최신 작업안(없으면 지금 쓰는 승인판)에서 재검사해 새 기록을 남긴다. 앞선 기록은 지우지 않는다."""
        seen(request, project_id, "edit_project_plans")
        rec = one(project_id, review_id)
        if not visible_rec(request, project_id, rec):
            raise HTTPException(404, "평면 검토 기록을 찾을 수 없습니다.")
        rid = request_numbers.pick(request.headers, body)

        def work() -> dict[str, Any]:
            out = svc.recheck(project_id, rec, who(request), rules=body.get("rules") if isinstance(body.get("rules"), dict) else None)
            return {**out, **full(project_id, out["review"])}
        out = await run(lambda: accept_once(request, KIND + "_recheck", project_id, rid, {"review": review_id, "rules": body.get("rules")}, work))
        audit(request, "평면 검토 재검사", project_id, f"{rec['label']} → {out['review']['label']}")
        changed(project_id)
        return out

    @app.post("/api/projects/{project_id}/planar/reviews/{review_id}/decisions")
    async def planar_decide(project_id: str, review_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """결정 기록(24.1): 안 · 채택/기각/보류 · 사유 · 다시 볼 조건. 근거판과 그때 값을 함께 남긴다."""
        seen(request, project_id, "edit_project_plans")
        rec = one(project_id, review_id)
        if not visible_rec(request, project_id, rec):
            raise HTTPException(404, "평면 검토 기록을 찾을 수 없습니다.")
        d = await run(lambda: svc.store.decide(project_id, rec, body, who(request)))
        audit(request, "평면 검토 결정", project_id, f"{rec['label']} {d['label']} {d['state']}")
        changed(project_id)
        return {"decision": d, "decisions": svc.store.decisions(project_id, [rec["id"]])}

    @app.post("/api/projects/{project_id}/planar/decisions/{decision_id}/reapply")
    async def planar_reapply(project_id: str, decision_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """지난 결정을 다른 조건에 쓰기 전 확인(S18). 저장하지 않는다. 당시 판정을 물려주지 않는다."""
        seen(request, project_id)
        d = svc.store.decision(project_id, decision_id)
        if d is None:
            raise HTTPException(404, "결정 기록을 찾을 수 없습니다.")
        rec = svc.store.get(project_id, d["review_id"])
        if rec is None or not visible_rec(request, project_id, rec):
            raise HTTPException(404, "결정 기록을 찾을 수 없습니다.")
        return await run(lambda: reapply(d, {"values": body.get("values") or {}, "rules": body.get("rules") or {}, "label": body.get("label") or ""}))

    return svc
