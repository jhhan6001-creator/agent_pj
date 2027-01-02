"""Platform 4.100.0 · 개인 이력 학습 주소 (RD-AX 5.0 작업 단위 24, ADR 102).

/api/me/history-learning… — 본인 것만 읽고 쓴다. 계정은 로그인에서 정하고 주소 · 본문의 계정값은 받지 않는다.
새로 켜기 · 모으기 · 사례 남기기 · 비교는 운영 스위치 history_learning(기본: 시범 명단만)이 허락한 사람만 한다.
끄기 · 지우기 · 보기는 스위치와 상관없이 언제나 된다(철회는 막지 않는다).
/api/admin/history-learning 은 건수만 보인다. 누가 켰는지 · 개인별 수락 성향은 보내지 않는다(충돌 C5).
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable

from fastapi import Depends, HTTPException, Request

from . import data_scope as ds
from .history_learning import CASE_KINDS, CLASS_LABEL, CONSENTS, OUTPUT_KINDS, HistoryLearning, Refused, interpret_edit, summarize

PILOT_ONLY = "개인 이력 학습은 시범 참여자에게만 열려 있습니다. 팀장이 시범 명단에 넣은 뒤 본인이 켜야 시작합니다."


def install(app: Any, engine: Any, *, ctx_of: Callable[[Request], Any], identity: Callable[[Any], str],
            need: Callable[[str], Any], rate_limited: Any) -> HistoryLearning:
    svc: HistoryLearning = getattr(engine, "history_learning", None) or HistoryLearning(engine)
    engine.history_learning = svc
    store = svc.store
    rooms = getattr(engine, "me_rooms", None)
    if rooms is not None and store.purge_account not in rooms.purge_hooks:
        rooms.purge_hooks.append(store.purge_account)  # 계정 정리 때 이력 학습 기록도 지운다
    admin = [Depends(need("manage_users_permissions"))]

    def me(request: Request) -> tuple[str, str]:
        ctx = ctx_of(request)
        email = identity(ctx)
        acct = engine.ops.account_id(email) if email else ""
        if not ds.decide(ds.subject_of(ctx, acct), ds.Resource("personal", owner=acct), "read").allowed:
            raise HTTPException(403, "로그인한 활성 계정만 쓸 수 있습니다.")
        return acct, email

    async def run(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except Refused as exc:
            raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)} if exc.status in (409, 422) else str(exc)) from exc

    def opened(email: str) -> None:
        if not svc.allowed(email):
            raise HTTPException(403, PILOT_ONLY)

    def changed(email: str) -> None:
        engine.events.broadcast({"type": "settings_changed", "kind": "history_learning", "owner": email})

    def status(acct: str, email: str) -> dict[str, Any]:
        cons = store.consent(acct)
        return {"available": svc.allowed(email), "why": "" if svc.allowed(email) else PILOT_ONLY, "consent": cons,
                "candidates": store.candidates(acct), "cases": store.cases(acct), "comparisons": store.comparisons(acct),
                "rev": store.rev(acct), "case_kinds": CASE_KINDS, "work_kinds": OUTPUT_KINDS, "class_labels": CLASS_LABEL,
                "actual_ranking_changed": False}

    @app.get("/api/me/history-learning")
    async def my_history(request: Request) -> dict[str, Any]:
        acct, email = me(request)
        return await run(lambda: status(acct, email))

    @app.put("/api/me/history-learning/consent")
    async def set_consent(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """켜기는 시범 참여자만. 끄기는 누구나 언제나 — 끄면 그 동의로 모은 것을 바로 지운다."""
        acct, email = me(request)
        kind, on = str(body.get("kind") or ""), body.get("on")
        if kind not in CONSENTS or not isinstance(on, bool):
            raise HTTPException(400, "kind 는 behavior · ranking, on 은 true · false 입니다.")
        if on:
            opened(email)
        out = await run(lambda: store.set_consent(acct, kind, on))
        changed(email)
        return {**out, **status(acct, email)}

    @app.post("/api/me/history-learning/events", dependencies=[Depends(rate_limited)])
    async def record_event(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """사건 한 건(질문 · 제안 · 부분 채택 · 수정 · 저장 · 검증 · 정정 · 연결 장애). 수정의 before · after 는 해석 뒤 버린다."""
        acct, email = me(request)
        if not svc.allowed(email):
            return {"recorded": False, "why": "pilot_only"}
        keys = ("work_id", "stage", "output_kind", "target_ref", "revision", "final_ref", "week", "reason")
        args = {k: str(body.get(k) or "") for k in keys}
        return await run(lambda: store.record(acct, autosave=bool(body.get("autosave")), retry=bool(body.get("retry")),
                                              before=body.get("before"), after=body.get("after"), **args))

    @app.get("/api/me/history-learning/ask")
    async def next_ask(request: Request) -> dict[str, Any]:
        """작업을 마친 화면이 한 번 부른다. 물을 것이 없으면 ask 가 비어 있다."""
        acct, email = me(request)
        if not svc.allowed(email):
            return {"ask": None}
        return {"ask": await run(lambda: store.next_ask(acct))}

    @app.post("/api/me/history-learning/candidates/{cand_id}")
    async def answer(cand_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, email = me(request)
        opened(email)
        got = await run(lambda: store.answer(acct, cand_id, str(body.get("answer") or ""), teach=svc.teach))
        changed(email)
        if got["memory_id"]:
            engine.events.broadcast({"type": "settings_changed", "kind": "memory", "owner": email})
        return {"candidate": got}

    @app.post("/api/me/history-learning/cases")
    async def add_case(body: dict[str, Any], request: Request) -> dict[str, Any]:
        acct, email = me(request)
        opened(email)
        keys = ("kind", "text", "work_kind", "target_ref", "revision", "conditions", "source_ref")
        got = await run(lambda: store.add_case(acct, verified=bool(body.get("verified")), **{k: str(body.get(k) or "") for k in keys}))
        changed(email)
        return {"case": got}

    @app.delete("/api/me/history-learning/cases/{case_id}")
    async def delete_case(case_id: str, request: Request) -> dict[str, Any]:
        acct, email = me(request)
        out = await run(lambda: store.delete_case(acct, case_id))
        changed(email)
        return out

    @app.get("/api/me/history-learning/recall")
    async def recall(request: Request, q: str = "", work_kind: str = "", target: str = "", revision: str = "", exact: str = "",
                     exclude: str = "") -> dict[str, Any]:
        """다음 요청에 참고할 내 이력 미리 보기(「무엇을 참고했나」). exclude 는 이번만 뺄 사례 번호(쉼표)."""
        acct, _email = me(request)
        return await run(lambda: store.recall(acct, q[:400], work_kind=work_kind, target_ref=target, revision=revision,
                                              exact_ref=exact, exclude_ids=[x for x in exclude.split(",") if x][:20]))

    @app.post("/api/me/history-learning/interpret")
    async def interpret(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """저장하지 않는 해석 미리 보기: 두 글의 차이를 서식 · 수치 · 조건 · 담당 · 시점 · 미상으로 나눈다."""
        me(request)
        before, after = str(body.get("before") or "")[:8000], str(body.get("after") or "")[:8000]
        parts = interpret_edit(before, after)
        return {"parts": parts, "summary": summarize(parts)}

    @app.post("/api/me/history-learning/compare", dependencies=[Depends(rate_limited)])
    async def compare(request: Request) -> dict[str, Any]:
        """내 추천 순서 비교를 한 번 돈다. 결과는 비교 기록에만 남고 실제 순위는 바뀌지 않는다."""
        from .copilot_policy_v2 import PRIOR
        from .rollout_metrics import policy_fixed

        acct, email = me(request)
        opened(email)
        got = await run(lambda: store.compare(acct, email, engine.proactive_store, prior=[float(v) for v in PRIOR],
                                              policy_vars=policy_fixed()))
        changed(email)
        return {"comparison": got}

    @app.delete("/api/me/history-learning")
    async def forget(request: Request) -> dict[str, Any]:
        acct, email = me(request)
        out = await run(lambda: store.forget_all(acct))
        changed(email)
        return {**out, **status(acct, email)}

    @app.get("/api/admin/history-learning", dependencies=admin)
    async def team_counts() -> dict[str, Any]:
        return await run(store.team_counts)

    return svc
