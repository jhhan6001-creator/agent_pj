"""Platform 4.68.0: AI 요청 관측 주소 (AI-01, ADR 069). 기록과 셈은 core/ai_observe.py 가 한다.

- 과제를 볼 수 있는 사람만 그 과제의 기록을 본다. 토큰 수는 「API 비용 · 토큰 보기」 권한이 있을 때만 보인다. 비용(USD)은 보내지 않는다.
- 질문 · 답변 글은 「비교 실행」으로 남긴 실행에만 있다. 다른 사람의 일반 요청은 건수 · 시간만 보이고 누가 했는지는 숨긴다(본인 · 팀장 제외).
- 비교 실행은 코파일럿과 같은 경로(팀 공용 즉답)로 한 번 답한다. 맞음 · 틀림 판정은 과제 계획을 고칠 수 있는 사람이 한다.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from fastapi import Depends, HTTPException, Request

from .ai_observe import (BUCKETS, DROP_REASONS, ERRORS, INTENTS, P95_MIN, ROUTES, STATUS_KO, TARGET_SAVING, VERDICTS,
                         by_route, cases, compare, per_result, public, public_summary)

RunFn = Callable[[Request, str, str, str], Awaitable[str]]


def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], who: Callable[..., str],
            audit: Callable[..., None], run_compare: RunFn, rate_limited: Callable[..., Any]) -> None:
    store = engine.observe

    def seen(request: Request, project_id: str, need: str = "") -> Any:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "AI 관측 기록을 볼 권한이 없습니다.")
        if need and not ctx.can(need):
            raise HTTPException(403, "판정은 과제 계획을 고칠 수 있는 사람이 합니다.")
        return ctx

    def shape(ctx: Any, me: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        tokens = bool(ctx.can("view_api_costs"))
        out = []
        for r in rows:
            x = public(r, tokens=tokens)
            if not (r["surface"] == "compare" or r["actor"] == me or tokens):
                x["actor"] = ""
            out.append(x)
        return out

    def since(days: int) -> str:
        return (datetime.now(timezone.utc) - timedelta(days=max(1, min(int(days), 90)))).isoformat(timespec="seconds")

    @app.get("/api/projects/{project_id}/ai-observe")
    async def ai_observe_home(project_id: str, request: Request, days: int = 30) -> dict[str, Any]:
        ctx = seen(request, project_id)
        me, tokens = who(request), bool(ctx.can("view_api_costs"))
        rows = await asyncio.to_thread(store.recent, project_id=project_id, since=since(days), limit=500)
        groups = cases(rows, only_kept=True)
        for g in groups:
            g["runs"] = shape(ctx, me, g["runs"])
            g["per_result"] = public_summary(g["per_result"], tokens=tokens)
        routes = by_route(rows)
        for r in routes:
            r["per_result"] = public_summary(r["per_result"], tokens=tokens)
            if not tokens:
                r.pop("evidence_median", None)
                r["budget"] = {k: r["budget"][k] for k in ("calls", "extra")}
        return {"days": days, "cases": groups, "recent": shape(ctx, me, rows[:40]), "routes": routes,
                "summary": public_summary(per_result([r for r in rows if r["surface"] == "compare"]), tokens=tokens),
                "access": {"tokens": tokens, "judge": bool(ctx.can("edit_project_plans")), "run": True},
                "words": {"intents": INTENTS, "routes": {k: v["label"] for k, v in ROUTES.items()}, "buckets": BUCKETS,
                          "drops": DROP_REASONS, "status": STATUS_KO, "verdicts": VERDICTS, "errors": ERRORS},
                "p95_min": P95_MIN, "target_saving": TARGET_SAVING}

    @app.post("/api/projects/{project_id}/ai-observe/runs", dependencies=[Depends(rate_limited)])
    async def ai_observe_run(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id)
        message = str(body.get("message") or "").strip()
        if not message:
            raise HTTPException(400, "같은 입력으로 비교할 질문을 적어 주세요.")
        if len(message) > 2000:
            raise HTTPException(400, "질문은 2,000자 이내로 적어 주세요.")
        rid = await run_compare(request, project_id, message, str(body.get("label") or "").strip()[:40])
        row = store.get(rid) if rid else None
        if not row:
            raise HTTPException(500, "비교 실행 기록을 남기지 못했습니다. 다시 시도하세요.")
        audit(request, "AI 관측 비교 실행", project_id, row["route_label"])
        return shape(ctx, who(request), [row])[0]

    @app.post("/api/projects/{project_id}/ai-observe/{rid}/verdict")
    async def ai_observe_verdict(project_id: str, rid: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = seen(request, project_id, "edit_project_plans")
        row = store.get(rid)
        if not row or row["project_id"] != project_id:
            raise HTTPException(404, "관측 기록을 찾을 수 없습니다.")
        if not row["answer_text"]:
            raise HTTPException(400, "답변 글을 남긴 비교 실행만 판정할 수 있습니다.")
        try:
            got = await asyncio.to_thread(store.judge, rid, str(body.get("verdict") or ""), by=who(request),
                                          note=str(body.get("note") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "AI 관측 판정", project_id, got.get("verdict_label") or "판정 취소")
        return shape(ctx, who(request), [got])[0]

    @app.get("/api/projects/{project_id}/ai-observe/compare")
    async def ai_observe_compare(project_id: str, request: Request, split: str, days: int = 90) -> dict[str, Any]:
        """경로를 바꾸기 전(split 이전)과 뒤의 비교 실행. 같은 입력이 양쪽에 다 있는 것만 넣는다(06절: 같은 입력 · 조건 고정)."""
        ctx = seen(request, project_id)
        if not ctx.can("view_api_costs"):
            raise HTTPException(403, "결과당 토큰 비교는 「API 비용 · 토큰 보기」 권한이 있어야 볼 수 있습니다.")
        try:
            cut = datetime.fromisoformat(split.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(400, "기준 시각 형식이 아닙니다.") from exc
        cut_s = (cut if cut.tzinfo else cut.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
        rows = [r for r in await asyncio.to_thread(store.recent, project_id=project_id, since=since(days), limit=1000)
                if r["surface"] == "compare"]
        before = [r for r in rows if r["created_at"] < cut_s]
        after = [r for r in rows if r["created_at"] >= cut_s]
        both = {r["input_fp"] for r in before} & {r["input_fp"] for r in after}
        out = compare([r for r in before if r["input_fp"] in both], [r for r in after if r["input_fp"] in both])
        return {**out, "inputs": len(both), "split": cut_s}
