"""Engine 4.19.0 · Platform 4.71.0: 개인 비서 일정 (PA-01, ADR 072). 장비 예약은 범위 밖. 자료는 모두 합성이다."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from core import assistant_schedule as pa
from core.api_server import create_app
from core.assistant_schedule import KST, ScheduleConflict

from .conftest import make_engine

ME, HW, MECH, HW2, OUT = "me@example.test", "hw@example.test", "mech@example.test", "hw2@example.test", "nobody@example.test"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (ME, HW, MECH, HW2)}
THU = date(2027, 1, 7)


# ================================================================ 요청 문장
def test_next_thursday_is_asked_once_when_two_weeks_fit():
    r = pa.read_when("다음 목요일 오후, 회로랑 기구 담당이 같이 B판 조립을 30분 보자.", date(2026, 12, 29))
    assert r["date"] == "" and [c["date"] for c in r["choices"]] == ["2026-12-31", "2027-01-07"]
    assert "2026년 12월 31일 (목) 또는 2027년 1월 7일 (목)" in r["ask"]
    assert r["part"] == "오후" and r["window"] == ["13:00", "18:00"] and r["duration_min"] == 30


@pytest.mark.parametrize("text,today,want", [
    ("다음 주 목요일 1시간", date(2026, 12, 29), "2027-01-07"),
    ("이번 주 목요일", date(2026, 12, 29), "2026-12-31"),
    ("다음 목요일", date(2026, 12, 31), "2027-01-07"),      # 목요일 당일: 다음 주 하나뿐
    ("다음 목요일", date(2027, 1, 1), "2027-01-07"),        # 이번 주 목요일이 지났다
    ("목요일 오전", date(2026, 12, 29), "2026-12-31"),
    ("1월 7일 오후 90분", date(2026, 12, 29), "2027-01-07"),
    ("내일 오후", date(2026, 12, 29), "2026-12-30"),
])
def test_dates_read_without_guessing(text, today, want):
    r = pa.read_when(text, today)
    assert r["date"] == want and not r["choices"]
    assert r["label"].endswith("한국시간")


def test_nothing_read_stays_empty():
    r = pa.read_when("조립 검토하자", date(2026, 12, 29))
    assert r["date"] == "" and r["choices"] == [] and r["duration_min"] == 0 and r["window"] == []


# ================================================================ 공통 후보 (09장 4절 표, 시험대 제외)
def people(**over):
    rows = [dict(email=ME, name="요청자", known=True, free=[(810, 960)], focus=[]),
            dict(email=HW, name="회로 담당", known=True, free=[(780, 870), (900, 960)], focus=[]),
            dict(email=MECH, name="기구 담당", known=True, free=[(840, 990)], focus=[])]
    return rows


def test_plan_example_candidates_and_reasons():
    res = pa.find_slots(THU, people(), window=(780, 1080), duration=30)
    assert [(c["start"], c["end"]) for c in res["candidates"]] == [("14:00", "14:30"), ("15:00", "15:30")]
    assert res["candidates"][0]["label"] == "2027년 1월 7일 (목) 14:00~14:30 한국시간"
    assert res["candidates"][0]["why"] == "3명 모두 비어 있음"
    gaps = {(g["start"], g["end"]): g["who"] for g in res["gaps"]}
    assert gaps[("13:00", "13:30")] == ["요청자", "기구 담당"] and gaps[("13:30", "14:00")] == ["기구 담당"]
    assert gaps[("14:30", "15:00")] == ["회로 담당"]


def test_prep_time_drops_the_first_candidate():
    res = pa.find_slots(THU, people(), window=(780, 1080), duration=30, prep=10)
    assert [c["start"] for c in res["candidates"]] == ["15:10"]
    assert res["short"][0]["start"] == "14:00" and "준비 10분" in res["short"][0]["why"]


def test_unknown_person_is_marked_not_guessed():
    rows = people() + [dict(email=OUT, name="외부인", known=False, free=[], focus=[])]
    res = pa.find_slots(THU, rows, window=(780, 1080), duration=30)
    assert res["unknown"] == ["외부인"] and all("확인 전: 외부인" in c["why"] for c in res["candidates"])


def test_personal_order_prefer_then_focus_then_time():
    rows = people()
    rows[0]["focus"] = [(840, 870)]
    on = pa.find_slots(THU, rows, window=(780, 1080), duration=30, prefer=[(900, 960)])
    assert [c["start"] for c in on["candidates"]] == ["15:00", "14:00"] and on["candidates"][1]["focus"] == ["요청자"]
    off = pa.find_slots(THU, rows, window=(780, 1080), duration=30, prefer=[(900, 960)], personal=False)
    assert [c["start"] for c in off["candidates"]] == ["14:00", "15:00"]


def test_duration_and_prep_are_checked():
    for kw, word in (({"duration": 0}, "회의 길이"), ({"duration": 30, "prep": 500}, "준비 시간")):
        with pytest.raises(ValueError, match=word):
            pa.find_slots(THU, people(), window=(780, 1080), **kw)


def test_sheet_leave_half_day_trip_and_meeting():
    rows = [{"kind": "leave", "title": "회로 담당 오전 반차", "raw": "", "names": ["회로 담당"]},
            {"kind": "meeting", "at_time": "15:00", "title": "15시 업체 미팅", "raw": "", "names": ["회로 담당"]},
            {"kind": "trip", "title": "기구 담당 출장", "raw": "", "names": ["기구 담당"]}]
    b = pa.busy_from_sheet(rows, "회로 담당")
    assert [(x["start"], x["end"]) for x in b] == [(0, 780), (900, 960)] and "60분으로 봄" in b[1]["why"]
    day = pa.person_day(THU, pa.DEFAULT_PREFS, b, set())
    assert day["free"] == [(780, 900), (960, 1080)]
    assert pa.person_day(THU, pa.DEFAULT_PREFS, pa.busy_from_sheet(rows, "기구 담당"), set())["free"] == []
    assert pa.person_day(date(2027, 1, 1), pa.DEFAULT_PREFS, [], {"2027-01-01"})["off"] == "휴일"
    assert pa.person_day(date(2027, 1, 9), pa.DEFAULT_PREFS, [], set())["off"] == "근무일 아님"


# ================================================================ 저장소
@pytest.fixture
def store(tmp_path):
    s = pa.AssistantStore(tmp_path / "pa.db")
    yield s
    s.close()


def test_hide_three_ways(store):
    now = datetime(2027, 1, 4, 1, 0, tzinfo=timezone.utc)  # 월 10:00 KST
    store.hide(ME, mode="once", key="k1", stype="spec_review", evidence="e1", label="사양 검토", now=now)
    assert store.hidden(ME, "k1", "spec_review", "e1", now=now)
    assert not store.hidden(ME, "k1", "spec_review", "e2", now=now)      # 근거가 바뀌면 다시 보인다
    assert not store.hidden(HW, "k1", "spec_review", "e1", now=now)      # 다른 사람에게는 영향 없음
    h = store.hide(ME, mode="until", key="k2", stype="mail", now=now)
    assert h["until"] == datetime(2027, 1, 5, 9, 0, tzinfo=KST).astimezone(timezone.utc).isoformat()
    assert store.hidden(ME, "k2", "mail", "x", now=now)
    assert not store.hidden(ME, "k2", "mail", "x", now=now + timedelta(days=1, hours=1))
    k = store.hide(ME, mode="kind", stype="bottleneck", via="slack", now=now)
    assert store.hidden(ME, "any-key", "bottleneck", "", now=now + timedelta(days=400))
    assert {x["mode"] for x in store.hides(ME, now=now)} == {"once", "until", "kind"}
    assert store.release(ME, k["id"]) and not store.hidden(ME, "any-key", "bottleneck", "", now=now)
    assert not store.release(HW, h["id"])                                  # 남의 숨김은 풀 수 없다


def test_hide_input_is_checked(store):
    for kw, word in (({"mode": "x", "key": "k"}, "숨김 방식"), ({"mode": "once", "key": "k"}, "근거 지문"),
                     ({"mode": "kind"}, "종류"), ({"mode": "until", "key": "k", "until": "2000-01-01T00:00:00+09:00"}, "지금보다 뒤")):
        with pytest.raises(ValueError, match=word):
            store.hide(ME, **kw)


def test_prefs_validation_and_reset(store):
    p = store.set_prefs(ME, {"work": [["08:30", "12:00"], ["13:00", "17:30"]], "focus": [[-1, "09:00", "10:00"]], "personal": False})
    assert p["work"][0] == ["08:30", "12:00"] and p["personal"] is False and set(p["_saved"]) == {"work", "focus", "personal"}
    for bad, word in (({"work": []}, "근무 시간"), ({"prefer": [["15:00", "14:00"]]}, "시작이 끝보다"), ({"nope": 1}, "없는 칸"),
                      ({"workdays": [7]}, "요일"), ({"work": [["25:00", "26:00"]]}, "HH:MM")):
        with pytest.raises(ValueError, match=word):
            store.set_prefs(ME, bad)
    assert store.reset_pref(ME, "personal")["personal"] is True


def make(store, n, start="14:00", end="14:30", who=ME, **over):
    out = []
    for i in range(n):
        body = {"title": f"합성 회의 {i}", "date": (THU + timedelta(days=i)).isoformat(), "start": start, "end": end, **over}
        out.append(store.create(who, body, busy=lambda *a: []))
    return out


def test_habit_is_offered_only_then_saved_on_accept(store):
    make(store, 3)
    assert store.habit_offer(ME) is None                                   # 3건은 아직 적다
    store.create(ME, {"title": "합성 회의 x", "date": "2027-01-20", "start": "14:10", "end": "14:40"}, busy=lambda *a: [])
    offer = store.habit_offer(ME)
    assert offer and offer["span"] == ["14:00", "16:00"] and "먼저 볼까요" in offer["text"]
    assert store.prefs(ME)["prefer"] == []                                 # 제안만 했고 저장하지 않았다
    store.answer_offer(ME, offer["key"], False)
    assert store.habit_offer(ME) is None and store.prefs(ME)["prefer"] == []  # 거절한 제안은 되풀이하지 않는다
    store.forget(ME, "offer", offer["key"])
    again = store.habit_offer(ME)
    assert again and store.answer_offer(ME, again["key"], True)["prefs"]["prefer"] == [["14:00", "16:00"]]
    mem = {m["kind"] for m in store.memory(ME)}
    assert mem == {"pref", "offer"} and all(m["used_for"] and m["expires"] for m in store.memory(ME))


def test_duplicate_save_is_refused_by_confirm_key_and_content(store):
    body = {"title": "B판 조립 검토", "date": THU.isoformat(), "start": "14:00", "end": "14:30", "attendees": [HW, MECH], "idem_key": "c-1"}
    first = store.create(ME, body, busy=lambda *a: [])
    again = store.create(ME, body, busy=lambda *a: [])
    assert first["created"] and not again["created"] and again["events"][0]["id"] == first["events"][0]["id"]
    same = store.create(ME, {**body, "idem_key": "c-2"}, busy=lambda *a: [])
    assert not same["created"] and "이미 있습니다" in same["duplicate"]
    assert len(store.events_between("2027-01-01", "2027-02-01")) == 1


def test_recheck_before_save_blocks_a_slot_taken_in_between(store):
    taken = store.create(HW, {"title": "다른 사람이 먼저 잡음", "date": THU.isoformat(), "start": "14:00", "end": "15:00"}, busy=lambda *a: [])
    busy = lambda em, d, skip: store.busy_of(em, d, skip=skip)  # noqa: E731
    with pytest.raises(ScheduleConflict) as err:
        store.create(ME, {"title": "B판 조립 검토", "date": THU.isoformat(), "start": "14:00", "end": "14:30", "attendees": [HW]},
                     busy=busy, suggest=lambda d: [{"start": "15:00", "end": "15:30"}])
    assert err.value.conflicts == [{"date": THU.isoformat(), "email": HW, "why": "비어 있지 않음"}]  # 남의 일정 제목은 보이지 않는다
    assert err.value.alternatives == [{"start": "15:00", "end": "15:30"}]
    assert [e["id"] for e in store.events_between("2027-01-01", "2027-02-01")] == [taken["events"][0]["id"]]


def test_cancel_by_original_id_keeps_the_record(store):
    ev = make(store, 1)[0]["events"][0]
    with pytest.raises(PermissionError):
        store.cancel(HW, ev["id"])
    out = store.cancel(ME, ev["id"])
    assert out["cancelled"][0]["status"] == "cancelled" and store.events_between("2027-01-01", "2027-02-01") == []
    assert store.events_between("2027-01-01", "2027-02-01", include_cancelled=True)[0]["id"] == ev["id"]
    assert store.cancel(ME, ev["id"])["already"]


def test_repeat_scopes_keep_exceptions(store):
    r = store.create(ME, {"title": "주간 합성 점검", "date": THU.isoformat(), "start": "10:00", "end": "10:30", "repeat": {"count": 5},
                          "skip_dates": ["2027-01-21"]}, busy=lambda *a: [])
    ids = [e["id"] for e in r["events"]]
    assert len(ids) == 4 and r["skipped"] == ["2027-01-21"] and len({e["series_id"] for e in r["events"]}) == 1
    free = lambda *a: []  # noqa: E731
    store.move(ME, ids[2], {"start": "11:00", "end": "11:30"}, "this", free)          # 3회차만 바꿈 → 예외
    moved = store.move(ME, ids[1], {"start": "16:00", "end": "16:30"}, "following", free)
    assert [e["start"] for e in moved["moved"]] == ["16:00", "16:00"] and moved["kept_exceptions"][0]["id"] == ids[2]
    assert store.event(ids[2])["start"] == "11:00" and store.event(ids[0])["start"] == "10:00"
    with pytest.raises(ValueError, match="이번 회차만"):
        store.move(ME, ids[0], {"date": "2027-01-08", "start": "10:00", "end": "10:30"}, "all", free)
    out = store.cancel(ME, ids[0], "all")
    assert {e["id"] for e in out["cancelled"]} == {ids[0], ids[1], ids[3]} and out["kept_exceptions"][0]["id"] == ids[2]
    assert store.event(ids[2])["status"] == "confirmed"
    store.cancel(ME, ids[2], "this")
    assert store.events_between("2027-01-01", "2027-03-01") == []


def test_move_rechecks(store):
    ev = make(store, 1)[0]["events"][0]
    with pytest.raises(ScheduleConflict):
        store.move(ME, ev["id"], {"start": "15:00", "end": "15:30"}, "this",
                   lambda em, d, skip: [{"start": 900, "end": 960, "why": "x"}])
    assert store.event(ev["id"])["start"] == "14:00"


def test_forget_user_keeps_saved_events(store):
    make(store, 1)
    store.set_prefs(ME, {"personal": False})
    store.hide(ME, mode="kind", stype="x")
    store.forget_user(ME)
    assert store.prefs(ME)["_saved"] == [] and store.hides(ME) == [] and len(store.events_between("2027-01-01", "2027-02-01")) == 1


# ================================================================ 서버: 빈 시간 · 권한 · 달력 · 숨김 연결
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (ME,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(ME, display_name="요청자", role="lead", discipline="lead")
    engine.ops.upsert_user(HW, display_name="회로 담당", role="member", discipline="hw")
    engine.ops.upsert_user(MECH, display_name="기구 담당", role="member", discipline="me")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


def sheet(engine, rows):
    from core.sheet_sync import SheetEntry
    engine.sheet.replace([SheetEntry("일정", r[0], THU.isoformat(), r[1], at_time=r[2], names=r[3]) for r in rows])


def test_find_uses_team_sheet_and_hides_other_people_titles(client):
    sheet(client.engine, [("meeting", "13:00 고객사 비공개 협의", "13:00", ["회로 담당"]), ("meeting", "11:00 내 정기 회의", "11:00", ["요청자"])])
    res = ok(client.post("/api/me/schedule/find", headers=H[ME], json={"date": THU.isoformat(), "part": "오후", "duration_min": 30,
                                                                       "attendees": [HW, MECH]}))
    assert [c["start"] for c in res["candidates"]] == ["14:00"] and res["unknown"] == []
    dumped = str(res)
    assert "고객사 비공개 협의" not in dumped                               # 남의 일정 제목은 오지 않는다
    mine = next(p for p in res["people"] if p["me"])
    assert mine["busy"][0]["why"].startswith("회의(팀 일정표")
    assert all("busy" not in p for p in res["people"] if not p["me"])


def test_find_asks_when_a_role_has_two_people(client):
    client.engine.ops.upsert_user(HW2, display_name="회로 담당2", role="member", discipline="hw")
    res = ok(client.post("/api/me/schedule/find", headers=H[ME], json={"date": THU.isoformat(), "part": "오후", "roles": ["hw", "me"]}))
    assert [a["role"] for a in res["choose"]] == ["hw"] and len(res["choose"][0]["options"]) == 2
    assert [p["email"] for p in res["people"]] == [ME, MECH]


def test_save_recheck_calendar_and_cancel(client):
    body = {"title": "B판 조립 검토", "date": THU.isoformat(), "start": "14:00", "end": "14:30", "attendees": [HW, MECH],
            "agenda": "합성 안건", "idem_key": "k1"}
    pv = ok(client.post("/api/me/schedule/preview", headers=H[ME], json=body))
    assert pv["time"] == "14:00~14:30 한국시간" and "보내지 않습니다" in pv["sends"] and "장비 예약" in pv["equipment"]
    assert client.engine.assistant.events_between("2027-01-01", "2027-02-01") == []   # 미리보기는 저장하지 않는다
    made = ok(client.post("/api/me/schedule/events", headers=H[ME], json=body))
    again = ok(client.post("/api/me/schedule/events", headers=H[ME], json=body))
    assert made["created"] and not again["created"]
    # 그 사이 팀 일정표에 회로 담당의 회의가 생기면 같은 시각에 또 잡지 못한다
    sheet(client.engine, [("meeting", "15:00 다른 회의", "15:00", ["회로 담당"])])
    res = client.post("/api/me/schedule/events", headers=H[ME], json={**body, "title": "두 번째", "start": "15:00", "end": "15:30", "idem_key": "k2"})
    assert res.status_code == 409 and res.json()["detail"]["conflicts"][0]["email"] == HW
    q = f"/api/calendar/events?start=2027-01-01&end=2027-02-01&layers=meeting"
    for who, seen in ((ME, True), (HW, True)):
        evs = [e for e in ok(client.get(q, headers=H[who]))["events"] if e["extendedProps"].get("source") == "assistant"]
        assert bool(evs) is seen and evs[0]["start"] == "2027-01-07T14:00:00+09:00" and evs[0]["extendedProps"]["mine"] is (who == ME)
    eid = made["events"][0]["id"]
    assert client.post(f"/api/me/schedule/events/{eid}/cancel", headers=H[HW], json={}).status_code == 403
    assert ok(client.post(f"/api/me/schedule/events/{eid}/cancel", headers=H[ME], json={"scope": "this"}))["cancelled"]
    assert not [e for e in ok(client.get(q, headers=H[HW]))["events"] if e["extendedProps"].get("source") == "assistant"]


def test_unknown_attendee_is_not_saved(client):
    res = client.post("/api/me/schedule/events", headers=H[ME], json={"title": "x", "date": THU.isoformat(), "start": "14:00", "end": "14:30",
                                                                      "attendees": [OUT]})
    assert res.status_code == 400 and "확인할 수 없어" in res.json()["detail"]


def test_hide_applies_to_next_actions_everywhere(client):
    today = datetime.now(KST).date().isoformat()
    client.engine.urgent.create(title="합성 긴급", due_date=today, requester_email=ME)
    items = ok(client.get("/api/me/next-actions", headers=H[ME]))["items"]
    it = next(x for x in items if x["key"].startswith("urg_due:"))
    assert it["evidence"] == pa.evidence_of(it["title"], it["reason"])
    h = ok(client.post("/api/me/assistant/hide", headers=H[ME], json={"mode": "once", "suggestion_key": it["key"], "suggestion_type": it["type"],
                                                                    "evidence": it["evidence"], "via": "slack", "label": it["title"]}))
    assert it["key"] not in [x["key"] for x in ok(client.get("/api/me/next-actions", headers=H[ME]))["items"]]
    # 웹에서 닫은 것 · Slack 에서 닫은 것 모두 같은 서버 기록이라 어디서 받아도 같다
    assert client.engine.assistant.hidden(ME, it["key"], it["type"], it["evidence"])
    ok(client.delete(f"/api/me/assistant/hide/{h['id']}", headers=H[ME]))
    assert it["key"] in [x["key"] for x in ok(client.get("/api/me/next-actions", headers=H[ME]))["items"]]
    ok(client.post("/api/me/assistant/hide", headers=H[ME], json={"mode": "kind", "suggestion_type": it["type"]}))
    assert not [x for x in ok(client.get("/api/me/next-actions", headers=H[ME]))["items"] if x["type"] == it["type"]]


def test_assistant_home_and_memory(client):
    ok(client.put("/api/me/assistant/prefs", headers=H[ME], json={"prefs": {"prefer": [["15:00", "16:00"]]}}))
    h = ok(client.post("/api/me/assistant/hide", headers=H[ME], json={"mode": "kind", "suggestion_type": "mail_draft", "label": "메일 초안 제안"}))
    home = ok(client.get("/api/me/assistant", headers=H[ME]))
    assert home["prefs"]["prefer"] == [["15:00", "16:00"]] and home["hides"][0]["expires"] == "해제할 때까지 숨깁니다"
    assert {m["kind"] for m in home["memory"]} == {"pref", "hide"} and {t["email"] for t in home["team"]} == {HW, MECH}
    assert ok(client.get("/api/me/assistant", headers=H[HW]))["hides"] == []   # 본인 것만
    ok(client.delete(f"/api/me/assistant/memory?kind=hide&id={h['id']}", headers=H[ME]))
    assert ok(client.get("/api/me/assistant", headers=H[ME]))["hides"] == []
    # 개인 기억 삭제는 비서 카드도 지우지만 저장한 일정은 남긴다
    ok(client.post("/api/me/schedule/events", headers=H[ME], json={"title": "남는 일정", "date": THU.isoformat(), "start": "10:00", "end": "10:30"}))
    ok(client.delete("/api/me/copilot/memory", headers=H[ME]))
    assert ok(client.get("/api/me/assistant", headers=H[ME]))["prefs"]["prefer"] == []
    assert len(client.engine.assistant.events_between("2027-01-01", "2027-02-01")) == 1


def test_preferred_time_orders_candidates_and_off_switch(client):
    ok(client.put("/api/me/assistant/prefs", headers=H[ME], json={"prefs": {"prefer": [["15:00", "17:00"]]}}))
    body = {"date": THU.isoformat(), "part": "오후", "duration_min": 30, "attendees": [HW]}
    sheet(client.engine, [("meeting", "14:00 x", "14:00", ["회로 담당"])])
    on = ok(client.post("/api/me/schedule/find", headers=H[ME], json=body))["candidates"]
    assert on[0]["start"] == "15:00" and on[0]["preferred"] and on[1]["start"] == "13:00"
    ok(client.put("/api/me/assistant/prefs", headers=H[ME], json={"prefs": {"personal": False}}))
    off = ok(client.post("/api/me/schedule/find", headers=H[ME], json=body))["candidates"]
    assert [c["start"] for c in off] == ["13:00", "15:00"]
