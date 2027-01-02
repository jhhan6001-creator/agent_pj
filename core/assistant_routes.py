"""Platform 4.71.0: 개인 비서 일정 주소 (PA-01, ADR 072). 계산과 저장은 core/assistant_schedule.py 가 한다.

- 개인 카드 · 숨김 · 기억은 본인 것만 읽고 바꾼다.
- 빈 시간은 활성 팀원만 본다. 다른 사람은 빈 시간과 「비어 있지 않음」만 돌려주고, 일정 제목 · 휴무 사유는 본인 것만 글로 보인다.
- 저장 직전에 빈 시간을 다시 본다. 그 사이 바뀌었으면 저장하지 않고(409) 같은 날의 다른 후보를 돌려준다.
- 장비 예약 · 외부 초대 발송(메일 · Slack)은 이번 범위 밖이다. 참석자는 AX 달력에서 일정을 본다.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from fastapi import HTTPException, Request

from .assistant_schedule import (KST, PARTS, SCOPES, ScheduleConflict, busy_from_sheet, clock, find_slots, focus_on, hm,
                                 load_holidays, person_day, read_when)


def install(app: Any, engine: Any, *, ctx_of: Callable[..., Any], identity: Callable[..., str], project_filter: Callable[..., Any],
            audit: Callable[..., None]) -> None:
    store = engine.assistant
    holidays = load_holidays()

    def me(request: Request) -> tuple[Any, str]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        em = identity(ctx)
        if not em:
            raise HTTPException(400, "사용자를 확인할 수 없습니다.")
        return ctx, em

    async def run(work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except KeyError as exc:
            raise HTTPException(404, "찾을 수 없습니다.") from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ScheduleConflict as exc:
            raise HTTPException(409, {"message": str(exc), "conflicts": exc.conflicts, "alternatives": exc.alternatives}) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ------------------------------------------------------------ 사람 · 하루
    def person(em: str, requester: str) -> dict[str, Any]:
        u = engine.ops.get_user(em)
        if em == requester:
            return {"email": em, "name": (u or {}).get("display_name") or "나", "me": True, "known": True, "discipline": (u or {}).get("discipline", "")}
        if not u or not u.get("is_active"):
            return {"email": em, "name": (u or {}).get("display_name") or em.split("@")[0], "me": False, "known": False, "discipline": ""}
        return {"email": em, "name": u.get("display_name") or em, "me": False, "known": True, "discipline": u.get("discipline", "")}

    def sheet_on(d: date) -> list[dict[str, Any]]:
        sheet = getattr(engine, "sheet", None)
        try:
            return sheet.on(d) if sheet is not None else []
        except Exception:  # noqa: BLE001 - 팀 일정표를 못 읽어도 AX 일정으로는 계산한다
            return []

    def busy(em: str, d: date, skip: set[str]) -> list[dict[str, Any]]:
        u = engine.ops.get_user(em)
        name = (u or {}).get("display_name") or ""
        return busy_from_sheet(sheet_on(d), name) + store.busy_of(em, d, skip=skip)

    def day_people(d: date, requester: str, emails: list[str]) -> list[dict[str, Any]]:
        out = []
        for em in [requester, *[e for e in emails if e != requester]]:
            p = person(em, requester)
            if p["known"]:
                prefs = store.prefs(em)
                day = person_day(d, prefs, busy(em, d, set()), holidays)
                p.update(free=day["free"], off=day["off"], focus=focus_on(prefs, d))
                if p["me"]:
                    p["busy"] = [{"start": clock(b["start"]), "end": clock(b["end"]), "why": b["why"]} for b in day["busy"]]
            else:
                p.update(free=[], off="", focus=[])
            out.append(p)
        return out

    def slots_for(d: date, requester: str, emails: list[str], window: tuple[int, int], duration: int, prep: int,
                  limit: int = 4) -> dict[str, Any]:
        prefs = store.prefs(requester)
        people = day_people(d, requester, emails)
        prefer = [(hm(a), hm(b)) for a, b in prefs.get("prefer") or []]
        res = find_slots(d, people, window=window, duration=duration, prep=prep, prefer=prefer,
                         personal=bool(prefs.get("personal", True)), limit=limit)
        res["people"] = [{k: p[k] for k in ("email", "name", "me", "known") if k in p} | ({"busy": p["busy"]} if p.get("busy") else {})
                         for p in people]
        return res

    def team(requester: str) -> list[dict[str, Any]]:
        return [{"email": u["email"].lower(), "name": u.get("display_name") or u["email"], "discipline": u.get("discipline", "")}
                for u in engine.ops.list_users() if u.get("is_active") and u["email"].lower() != requester]

    def resolve_roles(roles: list[str], requester: str) -> tuple[list[str], list[dict[str, Any]]]:
        picked, ask = [], []
        members = team(requester)
        for role in roles:
            hits = [m for m in members if m["discipline"].lower() == str(role).lower()]
            if len(hits) == 1:
                picked.append(hits[0]["email"])
            else:
                ask.append({"role": role, "options": hits, "why": "같은 역할이 여럿입니다. 한 사람을 골라 주세요." if hits else "이 역할의 팀원을 찾지 못했습니다."})
        return picked, ask

    # ------------------------------------------------------------ 개인 카드 · 숨김 · 기억
    @app.get("/api/me/assistant")
    async def assistant_home(request: Request) -> dict[str, Any]:
        _, em = me(request)

        def work() -> dict[str, Any]:
            return {"prefs": store.prefs(em), "hides": store.hides(em), "memory": store.memory(em), "offer": store.habit_offer(em),
                    "team": team(em), "parts": PARTS, "hide_modes": {"once": "이번만 닫기", "until": "내일 다시", "kind": "이 종류 숨기기"},
                    "scopes": SCOPES}
        return await run(work)

    @app.put("/api/me/assistant/prefs")
    async def assistant_prefs(body: dict[str, Any], request: Request) -> dict[str, Any]:
        _, em = me(request)
        return await run(lambda: store.set_prefs(em, body.get("prefs") or {}))

    @app.post("/api/me/assistant/hide")
    async def assistant_hide(body: dict[str, Any], request: Request) -> dict[str, Any]:
        _, em = me(request)
        return await run(lambda: store.hide(em, mode=str(body.get("mode") or ""), key=str(body.get("suggestion_key") or ""),
                                            stype=str(body.get("suggestion_type") or ""), evidence=str(body.get("evidence") or ""),
                                            until=str(body.get("until") or ""), label=str(body.get("label") or ""),
                                            via=str(body.get("via") or "web")))

    @app.delete("/api/me/assistant/hide/{hide_id}")
    async def assistant_unhide(hide_id: str, request: Request) -> dict[str, Any]:
        _, em = me(request)
        if not await run(lambda: store.release(em, hide_id)):
            raise HTTPException(404, "숨김을 찾을 수 없습니다.")
        return {"released": hide_id}

    @app.post("/api/me/assistant/offer")
    async def assistant_offer(body: dict[str, Any], request: Request) -> dict[str, Any]:
        _, em = me(request)
        return await run(lambda: store.answer_offer(em, str(body.get("key") or ""), bool(body.get("accept"))))

    @app.delete("/api/me/assistant/memory")
    async def assistant_forget(request: Request, kind: str = "", id: str = "") -> dict[str, Any]:  # noqa: A002
        _, em = me(request)
        if not kind:
            return {"deleted": await run(lambda: store.forget_user(em))}
        if not await run(lambda: store.forget(em, kind, id)):
            raise HTTPException(404, "지울 기억을 찾을 수 없습니다.")
        return {"deleted": {kind: id}, "memory": store.memory(em)}

    # ------------------------------------------------------------ 빈 시간
    @app.post("/api/me/schedule/read")
    async def schedule_read(body: dict[str, Any], request: Request) -> dict[str, Any]:
        me(request)
        today = datetime.now(KST).date()
        if body.get("today"):
            today = date.fromisoformat(str(body["today"]))  # 시험 · 재현용. 계산 기준일만 바꾼다
        return read_when(str(body.get("text") or ""), today)

    @app.post("/api/me/schedule/find")
    async def schedule_find(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx, em = me(request)
        pid = str(body.get("project_id") or "")
        if pid and not project_filter(ctx)(pid):
            raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")

        def work() -> dict[str, Any]:
            d = date.fromisoformat(str(body.get("date") or ""))
            emails = [str(x).strip().lower() for x in body.get("attendees") or [] if str(x).strip()]
            picked, ask = resolve_roles([str(r) for r in body.get("roles") or []], em)
            win = body.get("window") or list(PARTS.get(str(body.get("part") or ""), ("09:00", "18:00")))
            res = slots_for(d, em, sorted(set(emails + picked)), (hm(win[0]), hm(win[1])), int(body.get("duration_min") or 30),
                            int(body.get("prep_min") or 0))
            res["choose"] = ask
            res["rechecked_at"] = datetime.now(timezone.utc).isoformat()
            return res
        return await run(work)

    @app.post("/api/me/schedule/preview")
    async def schedule_preview(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """저장하기 전에 참석자 · 장소 · 과제 · 안건 · 알림 · 회차를 보인다. 아무것도 저장하지 않는다."""
        ctx, em = me(request)
        pid = str(body.get("project_id") or "")
        if pid and not project_filter(ctx)(pid):
            raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")

        def work() -> dict[str, Any]:
            ev = store.clean_event(body, em)
            days = [ev["date"] + timedelta(days=7 * i) for i in range(ev["count"])]
            names = {}
            try:
                names = engine.ax.names("channel") if pid else {}
            except Exception:  # noqa: BLE001
                names = {}
            return {"title": ev["title"], "owner": person(em, em), "attendees": [person(a, em) for a in ev["attendees"]],
                    "place": ev["place"], "agenda": ev["agenda"], "alarm_min": ev["alarm_min"], "project_id": pid,
                    "project_name": names.get(pid, "") if isinstance(names, dict) else "",
                    "dates": [{"date": d.isoformat(), "label": f"{d.month}월 {d.day}일", "skipped": d.isoformat() in ev["skip"]} for d in days],
                    "time": f"{clock(ev['s'])}~{clock(ev['e'])} 한국시간",
                    "sends": "AX 달력에만 저장합니다. 참석자에게 메일 · Slack 초대는 보내지 않습니다.",
                    "equipment": "장비 예약은 이번 기능에 없습니다."}
        return await run(work)

    @app.post("/api/me/schedule/events")
    async def schedule_create(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx, em = me(request)
        pid = str(body.get("project_id") or "")
        if pid and not project_filter(ctx)(pid):
            raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")
        for a in body.get("attendees") or []:
            p = person(str(a).strip().lower(), em)
            if not p["known"]:
                raise HTTPException(400, f"{p['name']}님의 일정을 확인할 수 없어 저장하지 않았습니다. 활성 팀원만 참석자로 넣을 수 있습니다.")

        def suggest(d: date) -> list[dict[str, Any]]:
            s, e = hm(body["start"]), hm(body["end"])
            win = (min(s, hm("09:00")), max(e, hm("18:00")))
            emails = [str(x).strip().lower() for x in body.get("attendees") or []]
            return slots_for(d, em, emails, win, e - s, int(body.get("prep_min") or 0), limit=3)["candidates"]

        out = await run(lambda: store.create(em, body, busy=busy, suggest=suggest))
        if out["created"]:
            first = out["events"][0]
            audit(request, "일정 저장", f"{first['id']} · {len(out['events'])}회")
            engine.events.broadcast({"type": "calendar", "message": "일정 저장"})
        return out

    @app.get("/api/me/schedule/events")
    async def schedule_list(request: Request, start: str = "", end: str = "", include_cancelled: bool = False) -> dict[str, Any]:
        _, em = me(request)
        return {"events": await run(lambda: store.events_between(start[:10], end[:10], email=em, include_cancelled=include_cancelled))}

    @app.post("/api/me/schedule/events/{event_id}/cancel")
    async def schedule_cancel(event_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        _, em = me(request)
        out = await run(lambda: store.cancel(em, event_id, str(body.get("scope") or "this")))
        if out["cancelled"]:
            audit(request, "일정 취소", f"{event_id} · {len(out['cancelled'])}회")
            engine.events.broadcast({"type": "calendar", "message": "일정 취소"})
        return out

    @app.post("/api/me/schedule/events/{event_id}/move")
    async def schedule_move(event_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        _, em = me(request)
        out = await run(lambda: store.move(em, event_id, body, str(body.get("scope") or "this"), busy))
        audit(request, "일정 변경", f"{event_id} · {len(out['moved'])}회")
        engine.events.broadcast({"type": "calendar", "message": "일정 변경"})
        return out

    # ------------------------------------------------------------ 달력 피드에 넣을 일정 (보는 사람이 주인 · 참석자인 것만)
    def calendar_rows(email: str, start: str, end: str, visible: Callable[[str], bool], names: dict[str, str]) -> list[dict[str, Any]]:
        out = []
        for e in store.events_between(start, end, email=email):
            if e["project_id"] and not visible(e["project_id"]):
                continue
            out.append({
                "id": f"pa:{e['id']}", "title": e["title"], "start": f"{e['date']}T{e['start']}:00+09:00",
                "end": f"{e['date']}T{e['end']}:00+09:00", "allDay": False, "editable": False,
                "classNames": ["ev-meeting", "ev-st-open", "ev-pa"],
                "extendedProps": {"kind": "meeting", "ref_id": e["id"], "project_id": e["project_id"],
                                  "project_name": names.get(e["project_id"], ""), "status": "open", "source": "assistant",
                                  "owner_email": e["owner"], "attendees": [person(a, email)["name"] for a in e["attendees"]], "attendee_emails": e["attendees"],
                                  "notes": e["agenda"], "place": e["place"], "series_id": e["series_id"], "seq": e["seq"],
                                  "exception": e["exception"], "time_label": e["label"], "mine": e["owner"] == email,
                                  "created_by": e["owner"], "created_at": e["created_at"]}})
        return out

    app.state.assistant_calendar_rows = calendar_rows
