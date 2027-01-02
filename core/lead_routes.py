"""Platform 4.87.0: 팀장 전용 결정 · 지원 · 근거 주소 (5.0 단위 12, ADR 089). 계산과 저장은 core/lead_desk.py 가 한다.

팀장 주소(/api/lead/*) 는 매 요청마다 lead_desk.lead_allowed 로 다시 판정한다: 활성 계정 + 실제 역할 팀장 + 「팀 운영 화면」 권한.
관리자 권한만으로는 열리지 않고, 팀장 미리보기 중에도 열리지 않는다.
당사자 주소(/api/me/lead-*) 는 로그인한 본인만: 나에게 연결된 근거 보기 · 정정 요청 · 받은 지원에 답하기.

- GET  /api/lead/briefing?week=               아침 요약: 내 결정 → 공통 원인 → 마감 위험 → 자료 불충분, 상단 건수와 집계 기초
- GET  /api/lead/members?week=                팀원별 보기(맡은 결과 · 확인된 결과 · 외부 의존 · 기여 근거 · 지원 약속). 점수 없음
- GET  /api/lead/members/{email}/evidence     한 사람의 근거(개인방 없이) · 정정 이력
- GET · POST /api/lead/notes, DELETE /api/lead/notes/{id}   1:1 질문 · 상담 메모(작성한 팀장만)
- GET · POST /api/lead/support, POST /api/lead/support/{id} 지원 약속 남기기 · 닫기(요청 번호로 한 번만 접수)
- GET  /api/lead/corrections, POST /api/lead/corrections/{id}   정정 요청 판단(사유 필수)
- GET  /api/me/lead-evidence, POST /api/me/lead-evidence/corrections, POST /api/me/lead-support/{id}
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from fastapi import HTTPException, Request

from . import data_scope, request_numbers
from .lead_desk import (LeadDeskError, LeadDeskStore, briefing, can_decide_correction, find_evidence, lead_allowed,
                        member_cards, member_evidence, my_evidence, note_decision)
from .project_status import viewer_of

LEAD_ONLY = "팀장 전용 화면입니다. 팀 운영 화면 권한이 있는 팀장 계정으로 열어 주세요."


def _week(value: str) -> date:
    from .weekly_report import report_week
    try:
        d = date.fromisoformat(value) if value else datetime.now(timezone(timedelta(hours=9))).date()
    except ValueError as exc:
        raise HTTPException(400, "week 는 YYYY-MM-DD 입니다.") from exc
    return report_week(d)


def install(app: Any, engine: Any, *, ctx_of: Callable[[Request], Any], identity: Callable[[Any], str],
            audit: Callable[..., None]) -> LeadDeskStore:
    store: LeadDeskStore = getattr(engine, "lead_desk", None) or LeadDeskStore(engine.settings.db_path)
    engine.lead_desk = store
    gate = request_numbers.RequestGate(engine.ops)

    def viewer(request: Request) -> Any:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
        return viewer_of(engine, ctx, via="web", email=identity(ctx) or "")

    def lead(request: Request) -> Any:
        v = viewer(request)
        if not lead_allowed(v.ctx) or not v.account:
            raise HTTPException(403, LEAD_ONLY)
        return v

    def me(request: Request) -> Any:
        v = viewer(request)
        if not v.email or not v.account:
            raise HTTPException(403, "로그인한 팀원만 볼 수 있습니다.")
        return v

    async def run(fn: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(fn)
        except LeadDeskError as exc:
            raise HTTPException(400, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, data_scope.NOT_FOUND) from exc

    def once(request: Request, body: dict[str, Any], kind: str, who: str, content: Any, work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        """요청 번호(ADR 079): 새로 고침 · 연속 클릭에도 한 건."""
        rid = request_numbers.pick(request.headers, body)
        claim = gate.claim(kind, who, "lead", rid, content)
        if claim is not None and not claim.fresh:
            if claim.state == "done" and claim.response:
                return {**claim.response, "repeated": True}
            raise HTTPException(409, request_numbers.conflict_detail(claim))
        try:
            out = work()
        except BaseException:
            gate.release(claim)
            raise
        out = {**out, "request_id": rid} if rid else out
        gate.finish(claim, out)
        return out

    # ---------------------------------------------------------------- 팀장
    @app.get("/api/lead/briefing")
    async def lead_briefing(request: Request, week: str = "") -> dict[str, Any]:
        v = lead(request)
        return await run(lambda: briefing(engine, v, _week(week), store=store))

    @app.get("/api/lead/members")
    async def lead_members(request: Request, week: str = "") -> dict[str, Any]:
        v = lead(request)
        return await run(lambda: member_cards(engine, v, _week(week), store=store))

    @app.get("/api/lead/members/{email}/evidence")
    async def lead_member_evidence(email: str, request: Request, week: str = "") -> dict[str, Any]:
        v = lead(request)
        out = await run(lambda: member_evidence(engine, v, _week(week), email, store=store))
        if out is None:
            raise HTTPException(404, data_scope.NOT_FOUND)
        return out

    @app.get("/api/lead/notes")
    async def lead_notes(request: Request, member_email: str = "") -> dict[str, Any]:
        v = lead(request)
        rows = [n for n in store.notes(v.account, member_email) if note_decision(v, n).allowed]
        return {"items": [{k: n[k] for k in ("id", "member_email", "body", "created_at")} for n in rows]}

    @app.post("/api/lead/notes")
    async def add_lead_note(body: dict[str, Any], request: Request) -> dict[str, Any]:
        v = lead(request)
        n = await run(lambda: once(request, body, "lead_note", v.email, {"m": body.get("member_email"), "b": body.get("body")},
                                   lambda: store.add_note(v.account, str(body.get("member_email") or ""), str(body.get("body") or ""))))
        return {k: n[k] for k in ("id", "member_email", "body", "created_at") if k in n} | {k: n[k] for k in ("repeated", "request_id") if k in n}

    @app.delete("/api/lead/notes/{nid}")
    async def delete_lead_note(nid: str, request: Request) -> dict[str, Any]:
        v = lead(request)
        n = store.note(nid)
        if n is None or not note_decision(v, n).allowed:
            raise HTTPException(404, data_scope.NOT_FOUND)
        store.delete_note(nid)
        return {"ok": True}

    @app.get("/api/lead/support")
    async def lead_support(request: Request, open_only: bool = True) -> dict[str, Any]:
        v = lead(request)
        rows = store.supports(lead_account=v.account, open_only=open_only)
        return {"items": [r for r in rows if not r["project_id"] or v.allowed(r["project_id"])]}

    @app.post("/api/lead/support")
    async def add_lead_support(body: dict[str, Any], request: Request) -> dict[str, Any]:
        v = lead(request)
        to = str(body.get("to_email") or "").strip().lower()
        u = engine.ops.get_user(to) if to else None
        if u is None or not u.get("is_active"):
            raise HTTPException(400, "받는 사람은 활성 팀원이어야 합니다.")
        pid = str(body.get("project_id") or "")
        if pid and not v.allowed(pid):
            raise HTTPException(404, data_scope.NOT_FOUND)
        ev = body.get("evidence") if isinstance(body.get("evidence"), list) else []
        fields = dict(lead_account=v.account, lead_email=v.email, to_email=to, member_email=str(body.get("member_email") or to),
                      project_id=pid, kind=str(body.get("kind") or "support"), what=str(body.get("what") or ""), evidence=ev,
                      due_date=str(body.get("due_date") or ""))
        out = await run(lambda: once(request, body, "lead_support", v.email, {k: fields[k] for k in ("to_email", "kind", "what", "due_date", "project_id")},
                                     lambda: store.add_support(**fields)))
        if not out.get("repeated"):
            audit(request, "팀장 지원 약속", pid, f"{out.get('kind_label', '')} → {to}")
        return out

    @app.post("/api/lead/support/{sid}")
    async def close_lead_support(sid: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        v = lead(request)
        return await run(lambda: store.close_support(sid, v.account, str(body.get("status") or ""), str(body.get("note") or "")))

    @app.get("/api/lead/corrections")
    async def lead_corrections(request: Request, status: str = "requested") -> dict[str, Any]:
        v = lead(request)
        rows = store.corrections(status=status if status in ("requested", "accepted", "rejected") else "")
        return {"items": [c for c in rows if can_decide_correction(v, c)]}

    @app.post("/api/lead/corrections/{cid}")
    async def decide_lead_correction(cid: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        v = lead(request)
        c = store.correction(cid)
        if c is None or not can_decide_correction(v, c):
            raise HTTPException(404, data_scope.NOT_FOUND)
        out = await run(lambda: store.decide_correction(cid, v.email, str(body.get("decision") or ""), str(body.get("reason") or "")))
        audit(request, "근거 정정 판단", (c.get("snapshot") or {}).get("project_id", ""), f"{out['status_label']} · {c['member_email']}")
        return out

    # ---------------------------------------------------------------- 당사자
    @app.get("/api/me/lead-evidence")
    async def my_lead_evidence(request: Request, week: str = "") -> dict[str, Any]:
        v = me(request)
        return await run(lambda: my_evidence(engine, v, _week(week), store=store))

    @app.post("/api/me/lead-evidence/corrections")
    async def request_my_correction(body: dict[str, Any], request: Request) -> dict[str, Any]:
        v = me(request)
        key = str(body.get("evidence_key") or "")
        ev = await run(lambda: find_evidence(engine, v, _week(""), key))
        if ev is None:
            raise HTTPException(404, data_scope.NOT_FOUND)
        return await run(lambda: once(request, body, "lead_correction", v.email, {"k": key, "r": body.get("reason")},
                                      lambda: store.request_correction(v.email, v.account, ev, str(body.get("reason") or ""))))

    @app.post("/api/me/lead-support/{sid}")
    async def answer_my_support(sid: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        v = me(request)
        out = await run(lambda: store.answer_support(sid, v.email, str(body.get("answer") or ""), str(body.get("due_date") or "")))
        return {k: out[k] for k in ("id", "kind", "kind_label", "what", "evidence", "due_date", "status", "status_label", "answer_due")}

    return store
