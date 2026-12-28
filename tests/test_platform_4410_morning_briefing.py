"""Platform 4.41.0: 연구소 일정 시트 읽기 전용 동기화 + 09:00 아침 브리핑 (ADR 053).

시트 값은 실제 「이지템 연구소」 시트와 같은 모양으로 만든 합성 자료다. 사람 이름 · 업체명은 모두 지어낸 것이다.
"""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient

from adapters.slack_briefing import can_change, mark_line
from core.api_server import create_app
from core.morning_briefing import ITEM_MENU, MorningBriefing, day_label, short_day, week_end
from core.sheet_sync import (MEETING_SHEET, PLAN_SHEET, SCHEDULE_SHEET, GoogleSheetsReader, SheetError, SheetSchedule,
                             classify_line, parse_meetings, parse_plan, parse_schedule, to_date)
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
TUE = date(2026, 12, 29)
TUE_9 = datetime(2026, 12, 29, 9, 0, tzinfo=KST)

SCHEDULE = [
    ["", "월", "화", "수", "목", "금", "토", "일"],
    [1.0, "2026. 12. 28\n14:00 신규 플랫폼 홈페이지 리뷰\n\n가나다 연차",
     "2026. 12. 29\n10:30 지그 검토 회의 (김연구, 한팀장)\n15:00 협력사 미팅(수원)\n시제품 입고 (~12/31)\n\n박설계 오후 반차\n해외 출장 (최여행)",
     "2026. 12. 30\n\n김연구 연차", datetime(2026, 12, 31), "2027. 1. 1\n신정", datetime(2027, 1, 2), datetime(2027, 1, 3)],
]
PLAN = [
    ["선행연구팀 프로젝트 일정표"],
    ["프로젝트명", "업무항목", "세부항목", "시작일", "종료일", "완료확인", "현재상태", "비고(NOTE)"],
    ["", "", "", "", "", "", "", "", 46000],
    ["초음파 헤드\n(시험)", "하드웨어", "보드 제작", 46370, 46387, False, "진행", ""],   # 2026-12-31
    ["", "", "보드 디버깅", 46380, 46388, True, "✅ 진행완료", ""],                       # 완료
    ["", "소프트웨어", "펌웨어", "2026. 12. 1", "2026. 12. 15", False, "🚨 지연", "1월로 변경"],
]
MEETINGS = [
    [20261228, "주간 회의"], ["", "검사 지그 제작 필요\n시험 계획서 양식 정리"],
    [20261201, "월간 회의"], ["", "예전 결정"],
]


# ================================================================ 1. 시트 읽기
def test_to_date_accepts_every_shape_the_sheet_returns():
    assert to_date("2026. 12. 28\n일정") == date(2026, 12, 28)
    assert to_date(46384) == date(2026, 12, 28)              # 일련번호
    assert to_date(20261221) == to_date("20261221.0") == date(2026, 12, 21)
    assert to_date(datetime(2026, 12, 28, 0, 0)) == date(2026, 12, 28)
    assert to_date(True) is None and to_date("메모") is None and to_date(None) is None


def test_classify_lines_like_the_team_writes_them():
    known = ["김연구", "한팀장"]
    assert classify_line("10:30 지그 검토 회의 (김연구, 한팀장)", known) == (
        "meeting", "10:30", "지그 검토 회의 (김연구, 한팀장)", ["김연구", "한팀장"])
    assert classify_line("15:00 협력사 미팅(수원)", known)[3] == []           # 장소는 사람이 아니다
    assert classify_line("가나다 라마바 연차", known) == ("leave", "", "가나다 라마바 연차", ["가나다", "라마바"])
    assert classify_line("박설계 오후 반차", known)[:1] == ("leave",) and classify_line("박설계 오후 반차")[3] == ["박설계"]
    assert classify_line("김연구 연차(건강검진)", known)[3] == ["김연구"]
    assert classify_line("해외 출장 (최여행)", known)[0::3] == ("trip", ["최여행"])
    assert classify_line("신정", known)[0] == "event"


def test_parse_three_sheets():
    entries = parse_schedule(SCHEDULE, ["김연구", "한팀장"])
    tue = [e for e in entries if e.entry_date == "2026-12-29"]
    assert [(e.kind, e.at_time) for e in tue] == [("meeting", "10:30"), ("meeting", "15:00"), ("event", ""),
                                                  ("leave", ""), ("trip", "")]
    assert all(e.entry_date != "2026-12-31" for e in entries)                  # 날짜만 있는 칸
    plan = parse_plan(PLAN)
    assert [(p.project, p.title, p.entry_date, p.done) for p in plan] == [
        ("초음파 헤드 (시험)", "하드웨어 · 보드 제작", "2026-12-31", False),
        ("초음파 헤드 (시험)", "하드웨어 · 보드 디버깅", "2027-01-01", True),
        ("초음파 헤드 (시험)", "소프트웨어 · 펌웨어", "2026-12-15", False)]
    dec = parse_meetings(MEETINGS)
    assert [(d.entry_date, d.project, d.title) for d in dec[:2]] == [
        ("2026-12-28", "주간 회의", "검사 지그 제작 필요"), ("2026-12-28", "주간 회의", "시험 계획서 양식 정리")]


class FakeReader:
    def __init__(self, fail: bool = False):
        self.fail = fail

    async def read(self):
        if self.fail:
            raise SheetError("시트 읽기 권한이 없습니다.")
        return {SCHEDULE_SHEET: SCHEDULE, PLAN_SHEET: PLAN, MEETING_SHEET: MEETINGS}


def test_sync_skips_without_settings_and_keeps_last_good_snapshot(tmp_path):
    off = SheetSchedule(tmp_path / "a.db")
    res = asyncio.run(off.sync())
    assert res == {"ok": False, "skipped": True, "reason": "일정 시트 미설정"} and not off.state()["configured"]
    store = SheetSchedule(tmp_path / "b.db", reader=FakeReader())
    ok = asyncio.run(store.sync(["김연구", "한팀장"]))
    assert ok["ok"] and ok["counts"]["meeting"] == 3 and ok["counts"]["plan"] == 3
    store.reader = FakeReader(fail=True)
    bad = asyncio.run(store.sync())
    assert not bad["ok"] and "권한" in store.state()["last_error"]
    assert len(store.on(TUE)) == 5                                             # 이전 성공본 유지
    assert [p["title"] for p in store.plan_due(TUE, week_end(TUE))] == ["하드웨어 · 보드 제작"]
    assert [p["title"] for p in store.plan_late(TUE)] == ["소프트웨어 · 펌웨어"]
    assert len(store.decisions_since(date(2026, 12, 22))) == 2


def test_service_account_token_and_batch_get(tmp_path, monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    import jwt

    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    key = tmp_path / "sa.json"
    key.write_text(json.dumps({"client_email": "ax-reader@example.iam.gserviceaccount.com", "private_key": pem}))
    seen: dict = {}

    class Res:
        def __init__(self, code, body):
            self.status_code, self._body = code, body

        def json(self):
            return self._body

    class FakeClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, data):
            seen["claims"] = jwt.decode(data["assertion"], options={"verify_signature": False})
            return Res(200, {"access_token": "tok", "expires_in": 3600})

        async def get(self, url, params, headers):
            seen["url"], seen["params"], seen["auth"] = url, params, headers["Authorization"]
            return Res(200, {"valueRanges": [{"range": "'일정'!A1:I600", "values": [["x"]]}]})

    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    out = asyncio.run(GoogleSheetsReader(key, "SHEET123").read())
    assert out == {"일정": [["x"]]}
    assert seen["claims"]["scope"].endswith("spreadsheets.readonly") and seen["auth"] == "Bearer tok"
    assert "SHEET123" in seen["url"] and ("valueRenderOption", "UNFORMATTED_VALUE") in seen["params"]
    with pytest.raises(SheetError):
        asyncio.run(GoogleSheetsReader(tmp_path / "없음.json", "S").read())


# ================================================================ 2. 브리핑 내용
@pytest.fixture
def engine(settings):
    settings.lead_emails = (LEAD,)
    settings.slack_briefing_channel_id = "CBRIEF"
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.sheet.reader = FakeReader()
    asyncio.run(eng.sheet.sync(eng.briefing.team_names()))
    return eng


def _milestone(eng, title, due, owner, project_id="p_open"):
    return eng.ops.upsert_item(item_type="milestone", title=title, project_id=project_id, due_date=due,
                               owner_email=owner)


def test_team_message_lists_today_absence_and_this_week(engine):
    _milestone(engine, "시험 지그 납품", "2026-12-31", KIM)
    _milestone(engine, "비공개 특허 출원", "2026-12-30", LEAD, project_id="p_secret")
    engine.ops.set_project_private("p_secret", True)
    text, blocks = engine.briefing.team_message(TUE)
    body = json.dumps(blocks, ensure_ascii=False)
    assert blocks[0]["text"]["text"] == "12월 29일(화) 오늘의 연구소 일정"
    assert "10:30 지그 검토 회의" in body and "시제품 입고" in body
    assert "박설계 오후 반차" in body and "해외 출장 (최여행)" in body
    assert "12/31(목) [공통] 시험 지그 납품" in body and "하드웨어 · 보드 제작" in body
    assert "비공개 특허" not in body
    assert "최근 회의" not in body                                             # 월요일에만
    monday = json.dumps(engine.briefing.team_message(date(2026, 12, 28))[1], ensure_ascii=False)
    assert "검사 지그 제작 필요" in monday


def test_personal_dm_has_menus_and_skips_absent_or_empty(engine):
    item = _milestone(engine, "보고서 초안", "2026-12-28", KIM)
    msg = engine.briefing.personal(engine.ops.get_user(KIM), TUE)
    assert msg is not None
    text, blocks = msg
    assert "10:30 지그 검토 회의" in text
    menus = [b for b in blocks if b.get("accessory", {}).get("action_id") == ITEM_MENU]
    assert menus[0]["block_id"] == f"bi_{item['id']}" and "기한 지남" in menus[0]["text"]["text"]
    assert engine.briefing.personal(engine.ops.get_user(KIM), date(2026, 12, 30)) is None   # 연차
    assert engine.briefing.personal(engine.ops.get_user(PARK), TUE) is None                  # 볼 것 없음


def test_run_posts_channel_and_sends_dms_once(engine):
    posted, dms = [], []

    async def post(channel, text, blocks):
        posted.append((channel, blocks))
        return {"ok": True, "ts": "1.0"}

    async def dm(uid, text, blocks):
        dms.append(uid)
        return {"ok": True, "channel": "D" + uid, "ts": "2.0"}

    engine.channel_poster, engine.dm_sender = post, dm
    engine.notices.clock = lambda: TUE_9
    _milestone(engine, "보고서 초안", "2026-12-29", KIM)
    out = asyncio.run(engine.briefing.run(TUE_9))
    assert posted[0][0] == "CBRIEF" and sorted(dms) == ["UKIM", "ULEAD"]         # 박설계는 반차라 건너뜀
    assert out.startswith("채널 게시 · 개인 2건")
    assert asyncio.run(engine.briefing.run(datetime(2027, 1, 1, 9, 0, tzinfo=KST))) == "휴일"


def test_lead_gets_sheet_warning_when_sheet_is_not_connected(engine):
    engine.sheet.reader = None
    dms = []

    async def dm(uid, text, blocks):
        dms.append((uid, text))
        return {"ok": True, "channel": "D", "ts": "1"}

    engine.dm_sender = dm
    engine.notices.clock = lambda: TUE_9
    asyncio.run(engine.briefing.run(TUE_9))
    lead = [t for u, t in dms if u == "ULEAD"]
    assert lead and "연결되지 않아" in lead[0]
    assert "아직 연결되지 않았습니다" in engine.briefing.source_line()


def test_jobs_are_registered_before_briefing(engine):
    jobs = {j["job_id"]: j for j in engine.scheduler.status()}
    assert jobs["sheet_sync"]["schedule"] == "평일 08:40" and jobs["morning_briefing"]["schedule"] == "평일 09:00"


def test_labels():
    assert day_label(TUE) == "12월 29일(화)" and short_day("2027-01-04") == "1/4(월)"
    assert week_end(TUE) == date(2027, 1, 1)


# ================================================================ 3. Slack 메뉴
def test_only_owner_attendee_or_lead_can_change():
    item = {"owner_email": KIM, "attendees": ["UPARK"]}
    assert can_change({"email": KIM, "is_active": True}, "UKIM", item)
    assert can_change({"email": PARK, "is_active": True}, "UPARK", item)
    assert can_change({"email": LEAD, "is_active": True, "role": "lead"}, "ULEAD", item)
    assert not can_change({"email": "x@example.com", "is_active": True}, "UX", item)
    assert not can_change({"email": KIM, "is_active": False}, "UKIM", item)


def test_mark_line_strikes_only_that_row_and_drops_menu():
    blocks = [{"type": "section", "block_id": "bi_a", "text": {"type": "mrkdwn", "text": "보고서"}, "accessory": {}},
              {"type": "section", "block_id": "bi_b", "text": {"type": "mrkdwn", "text": "지그"}, "accessory": {}}]
    out = mark_line(blocks, "a", "✅ 완료 처리함")
    assert out[0]["text"]["text"] == "~보고서~  ✅ 완료 처리함" and "accessory" not in out[0]
    assert out[1] == blocks[1]
    assert mark_line(blocks, "b", "→ 1/4(월)로 미룸")[1]["text"]["text"] == "지그  → 1/4(월)로 미룸"


# ================================================================ 4. 관리자 API
def test_preview_and_manual_sync(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.sheet.reader = FakeReader()
    h = {"Cf-Access-Authenticated-User-Email": LEAD}
    with TestClient(create_app(eng)) as c:
        res = c.post("/api/admin/sheet-sync", headers=h).json()
        assert res["ok"] and res["sheet"]["last_error"] == ""
        pv = c.get("/api/admin/briefing/preview", headers=h, params={"email": KIM, "day": "2026-12-29"}).json()
        assert pv["team"]["blocks"][0]["text"]["text"].startswith("12월 29일(화)")
        assert "지그 검토 회의" in pv["personal"]["text"] and pv["absent"]["박설계"] == "박설계 오후 반차"
        assert c.get("/api/admin/briefing/preview", headers=h, params={"day": "어제"}).status_code == 400
        assert c.get("/api/admin/briefing/preview", headers={"Cf-Access-Authenticated-User-Email": KIM}).status_code == 403
        st = c.get("/api/admin/scheduler", headers=h).json()
        assert st["sheet"]["configured"] and st["sheet"]["counts"]["leave"] >= 2
