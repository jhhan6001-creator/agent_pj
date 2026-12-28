"""Platform 4.40.0: Slack 리듬 공통 기반 — 정시 발송 스케줄러 · 개인 DM 정책 · DM 블록 · 계정 매핑 점검 (ADR 052).

자료는 모두 합성이다. 시각은 KST 로 고정한 가짜 시계를 쓴다.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.personal_notices import KINDS, PersonalNotices, Policy
from core.scheduler import DAILY, Job, Scheduler, is_workday, next_workday_at, parse_hhmm
from core.slack_blocks import OPEN_LINK, action_value, done_blocks, notice_blocks, read_value, render_notices, summary
from core.slack_mapping import build_mapping_report, mapping_lines
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
TUE_10 = datetime(2026, 12, 29, 10, 0, tzinfo=KST)   # 화요일 근무일
XMAS = datetime(2026, 12, 25, 9, 5, tzinfo=KST)      # 공휴일(금)


def run(coro):
    return asyncio.run(coro)


# ================================================================ 1. 정시 발송 스케줄러
def _sched(tmp_path, **kw) -> tuple[Scheduler, list[str]]:
    calls: list[str] = []

    async def briefing(now):
        calls.append(now.isoformat())
        return "ok"

    sched = Scheduler(tmp_path / "s.db", **kw)
    sched.register(Job("briefing", "아침 브리핑", briefing, at=time(9, 0)))
    return sched, calls


def test_daily_job_runs_once_per_day_and_survives_restart(tmp_path):
    sched, calls = _sched(tmp_path)
    assert run(sched.tick(TUE_10.replace(hour=8, minute=59))) == []          # 아직 이름
    assert run(sched.tick(TUE_10.replace(hour=9, minute=0))) == ["briefing"]
    assert run(sched.tick(TUE_10.replace(hour=9, minute=1))) == []           # 같은 날 두 번 돌지 않음
    sched.close()
    again, calls2 = _sched(tmp_path)                                         # 서버 재시작
    assert run(again.tick(TUE_10.replace(hour=9, minute=30))) == []
    assert calls2 == [] and len(calls) == 1
    assert again.last_runs("briefing")[0]["status"] == "done"


def test_missed_run_catches_up_within_window_only(tmp_path):
    sched, calls = _sched(tmp_path)
    assert run(sched.tick(TUE_10.replace(hour=10, minute=30))) == ["briefing"]  # 09:00 을 놓쳤지만 120분 안
    late, _ = _sched(tmp_path / "late")
    assert run(late.tick(TUE_10.replace(hour=11, minute=30))) == []              # 늦으면 그날은 건너뜀


def test_weekend_and_holiday_are_skipped(tmp_path):
    sched, calls = _sched(tmp_path)
    assert not is_workday(XMAS.date())
    assert run(sched.tick(XMAS)) == []
    assert run(sched.tick(datetime(2027, 1, 2, 9, 0, tzinfo=KST))) == []      # 토요일
    assert calls == []


def test_disabled_job_skips_and_mandatory_cannot_be_disabled(tmp_path):
    sched, calls = _sched(tmp_path)

    async def noop(now):
        return None

    sched.register(Job("flush", "보류 알림 발송", noop, every_minutes=1, days=DAILY, skip_holidays=False, mandatory=True))
    sched.set_enabled("briefing", False, by=LEAD)
    assert run(sched.tick(TUE_10.replace(hour=9))) == ["flush"]
    with pytest.raises(ValueError):
        sched.set_enabled("flush", False)
    status = {j["job_id"]: j for j in sched.status()}
    assert status["briefing"]["enabled"] is False and status["flush"]["mandatory"] is True
    assert status["briefing"]["schedule"] == "평일 09:00"


def test_interval_job_runs_once_per_slot_and_failure_is_recorded(tmp_path):
    sched = Scheduler(tmp_path / "s.db")

    async def boom(now):
        raise RuntimeError("Slack 끊김")

    sched.register(Job("flush", "보류 알림 발송", boom, every_minutes=1, days=DAILY, skip_holidays=False))
    assert run(sched.tick(XMAS)) == ["flush"]                                   # 공휴일에도 돈다
    assert run(sched.tick(XMAS + timedelta(seconds=20))) == []                 # 같은 1분 칸
    assert run(sched.tick(XMAS + timedelta(minutes=1))) == ["flush"]
    assert sched.last_runs("flush")[-1]["status"] == "failed"
    assert "Slack 끊김" in sched.last_runs("flush")[-1]["detail"]


def test_time_helpers():
    assert parse_hhmm("9:30", "09:00") == time(9, 30)
    assert parse_hhmm("잘못", "09:00") == time(9, 0)
    fri_eve = datetime(2026, 12, 24, 20, 0, tzinfo=KST)                       # 목 저녁 → 금은 성탄절
    assert next_workday_at(fri_eve, time(8, 0)) == datetime(2026, 12, 28, 8, 0, tzinfo=KST)


def test_settings_default_keeps_scheduler_off_in_tests(settings):
    engine = make_engine(settings)
    assert engine.scheduler.enabled is False
    assert [j["job_id"] for j in engine.scheduler.status()][0] == "notice_flush"


# ================================================================ 2. 개인 DM 정책
class FakeSlack:
    def __init__(self, fail: int = 0):
        self.sent: list[tuple[str, str, list]] = []
        self.fail = fail

    async def __call__(self, uid, text, blocks):
        if self.fail:
            self.fail -= 1
            return {"ok": False, "error": "ratelimited"}
        self.sent.append((uid, text, blocks))
        return {"ok": True, "channel": "D" + uid, "ts": f"{len(self.sent)}.0"}


def _notices(tmp_path, **policy) -> PersonalNotices:
    return PersonalNotices(tmp_path / "n.db", Policy(**policy), clock=lambda: TUE_10)


def test_working_hours_notice_goes_now(tmp_path):
    pn, slack = _notices(tmp_path), FakeSlack()
    row = pn.submit(KIM, "collab", "📌 협조 요청: 「시험 지그 제작」", slack_user_id="UKIM", project_id="p1",
                    link="https://ax.example/#p/p1")
    assert row["status"] == "queued" and row["reason"] == ""
    assert run(pn.flush(slack, render_notices, TUE_10)) == {"sent": 1, "failed": 0, "merged": 0}
    uid, text, blocks = slack.sent[0]
    assert uid == "UKIM" and "시험 지그" in text
    assert blocks[-1]["elements"][-1]["url"] == "https://ax.example/#p/p1"
    assert pn.get(row["id"])["slack_ts"] == "1.0"


def test_quiet_hours_and_holiday_hold_until_next_workday_morning(tmp_path):
    pn = _notices(tmp_path)
    night = pn.submit(KIM, "collab", "밤 알림", slack_user_id="UKIM", now=TUE_10.replace(hour=21))
    assert night["reason"] == "조용한 시간"
    assert datetime.fromisoformat(night["deliver_after"]) == datetime(2026, 12, 30, 8, 0, tzinfo=KST)
    holiday = pn.submit(KIM, "collab", "성탄절 알림", slack_user_id="UKIM", now=XMAS)
    assert datetime.fromisoformat(holiday["deliver_after"]) == datetime(2026, 12, 28, 8, 0, tzinfo=KST)
    assert [[r["id"] for r in g] for g in pn.due(TUE_10.replace(hour=22))] == [[holiday["id"]]]


def test_same_project_and_kind_within_window_is_bundled(tmp_path):
    pn, slack = _notices(tmp_path), FakeSlack()
    pn.submit(KIM, "collab", "첫 요청", slack_user_id="UKIM", project_id="p1", now=TUE_10)
    run(pn.flush(slack, render_notices, TUE_10))
    second = pn.submit(KIM, "collab", "두 번째", slack_user_id="UKIM", project_id="p1",
                       now=TUE_10 + timedelta(minutes=5))
    third = pn.submit(KIM, "collab", "세 번째", slack_user_id="UKIM", project_id="p1",
                      now=TUE_10 + timedelta(minutes=10))
    other = pn.submit(KIM, "collab", "다른 과제", slack_user_id="UKIM", project_id="p2",
                      now=TUE_10 + timedelta(minutes=10))
    assert second["reason"] == third["reason"] == "묶음" and other["reason"] == ""
    run(pn.flush(slack, render_notices, TUE_10 + timedelta(minutes=11)))       # 다른 과제만 바로
    assert [t for _, t, _ in slack.sent] == ["첫 요청", "다른 과제"]
    counts = run(pn.flush(slack, render_notices, TUE_10 + timedelta(minutes=30)))
    assert counts == {"sent": 1, "failed": 0, "merged": 1}
    assert slack.sent[-1][1].startswith("알림 2건을 모았습니다.")
    assert pn.get(third["id"])["status"] == "merged" and pn.get(third["id"])["merged_into"] == second["id"]


def test_daily_cap_moves_overflow_to_next_morning(tmp_path):
    pn, slack = _notices(tmp_path, daily_cap=2, bundle_minutes=0), FakeSlack()
    for i in range(2):
        pn.submit(KIM, "collab", f"요청 {i}", slack_user_id="UKIM", project_id=f"p{i}")
        run(pn.flush(slack, render_notices, TUE_10))
    over = pn.submit(KIM, "collab", "요청 3", slack_user_id="UKIM", project_id="p9")
    assert over["reason"] == "하루 상한"
    assert datetime.fromisoformat(over["deliver_after"]) == datetime(2026, 12, 30, 9, 0, tzinfo=KST)
    sched = pn.submit(KIM, "briefing", "아침 브리핑", slack_user_id="UKIM")    # 정기 발송은 상한에서 뺀다
    assert sched["reason"] == ""


def test_prefs_mute_optional_kinds_but_not_mandatory(tmp_path):
    pn = _notices(tmp_path)
    pn.set_prefs(KIM, ["pm"])                                                  # 협조 요청 등은 끔
    assert pn.submit(KIM, "collab", "꺼 둔 알림", slack_user_id="UKIM")["status"] == "muted"
    assert pn.submit(KIM, "gate", "승인 대기", slack_user_id="UKIM")["status"] == "queued"
    with pytest.raises(ValueError):
        pn.set_pref(KIM, "gate", False)
    prefs = {p["kind"]: p for p in pn.prefs(KIM)}
    assert prefs["gate"]["enabled"] and prefs["weekly_ask"]["mandatory"] and not prefs["collab"]["enabled"]
    assert pn.submit(PARK, "collab", "Slack 없음")["reason"] == "Slack 미연결"


def test_failed_send_retries_then_stops(tmp_path):
    pn, slack = _notices(tmp_path), FakeSlack(fail=5)
    row = pn.submit(KIM, "pm", "PM 지정", slack_user_id="UKIM")
    now = TUE_10
    for _ in range(3):
        run(pn.flush(slack, render_notices, now))
        now += timedelta(minutes=11)
    final = pn.get(row["id"])
    assert final["status"] == "failed" and final["attempts"] == 3 and final["last_error"] == "ratelimited"
    assert run(pn.flush(None, render_notices, now)) == {"sent": 0, "failed": 0, "merged": 0}


# ================================================================ 3. DM 블록
def test_blocks_keep_summary_short_and_buttons_bounded():
    text = "\n".join(f"줄 {i}" for i in range(6))
    assert summary(text) == "줄 0\n줄 1\n줄 2\n… 외 3줄"
    v = action_value(kind="gate", project_id="p1", empty="")
    assert read_value(v) == {"kind": "gate", "project_id": "p1"} and read_value("깨짐") == {}
    from core.slack_blocks import button
    blocks = notice_blocks("승인 대기 <과제>", link="https://ax.example",
                           buttons=[button(f"b{i}", f"a{i}") for i in range(9)], context="기한 12/31")
    assert "&lt;과제&gt;" in blocks[0]["text"]["text"]
    assert len(blocks[1]["elements"]) == 5 and blocks[1]["elements"][-1]["action_id"] == OPEN_LINK
    done = done_blocks("승인 대기", "승인 완료", actor="한팀장", at="10:02")
    assert all(b["type"] != "actions" for b in done) and "승인 완료" in done[0]["text"]["text"]


def test_render_uses_stored_blocks_for_single_and_list_for_many():
    one = {"text": "a", "link": "", "blocks_json": json.dumps([{"type": "section"}])}
    assert render_notices([one]) == ("a", [{"type": "section"}])
    many = [{"text": f"알림 {i}", "link": "https://ax.example" if i == 3 else "", "blocks_json": ""} for i in range(12)]
    text, blocks = render_notices(many)
    assert text.startswith("알림 12건") and "… 외 2건" in blocks[0]["text"]["text"]
    assert blocks[1]["elements"][0]["url"] == "https://ax.example"


# ================================================================ 4. 계정 매핑 점검
def test_mapping_report_finds_missing_stale_unknown_and_guests():
    users = [
        {"email": LEAD, "display_name": "한팀장", "role": "lead", "slack_user_id": "ULEAD", "is_active": True},
        {"email": KIM, "display_name": "김연구", "role": "member", "slack_user_id": "", "is_active": True},
        {"email": PARK, "display_name": "박설계", "role": "member", "slack_user_id": "UGONE", "is_active": True},
        {"email": "old@example.com", "display_name": "퇴사", "role": "member", "slack_user_id": "", "is_active": False},
    ]
    members = [
        {"slack_user_id": "ULEAD", "display_name": "한팀장"},
        {"slack_user_id": "UNEW", "display_name": "신입"},
        {"slack_user_id": "UGUEST", "display_name": "외부 협력사", "is_restricted": True},
        {"slack_user_id": "UBOT", "display_name": "봇", "is_bot": True},
    ]
    r = build_mapping_report(users, members)
    assert r["counts"] == {"accounts": 3, "linked": 1, "missing": 1, "stale": 1, "unknown_members": 1, "guests": 1}
    assert not r["ready"]
    lines = mapping_lines(r)
    assert lines[0] == "연결 1/3명" and "김연구" in lines[1] and "박설계" in lines[2] and "신입" in lines[3]
    offline = build_mapping_report(users, None)
    assert offline["counts"]["stale"] == 0 and "읽지 못함" in mapping_lines(offline)[0]


# ================================================================ 5. 대시보드 API
def _headers(email: str) -> dict[str, str]:
    return {"Cf-Access-Authenticated-User-Email": email}


@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    engine.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    engine.ops.upsert_user(PARK, display_name="박설계", role="member")
    engine.notices.clock = lambda: TUE_10
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code: int = 200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


def test_my_notify_prefs_roundtrip(client):
    data = ok(client.get("/api/me/notify-prefs", headers=_headers(KIM)))
    assert data["slack_linked"] and {p["kind"] for p in data["prefs"]} == set(KINDS)
    assert data["policy"] == {"quiet_start": "19:00", "quiet_end": "08:00", "daily_cap": 8, "bundle_minutes": 30}
    prefs = ok(client.put("/api/me/notify-prefs", headers=_headers(KIM), json={"kind": "collab", "enabled": False}))
    assert not {p["kind"]: p for p in prefs["prefs"]}["collab"]["enabled"]
    ok(client.put("/api/me/notify-prefs", headers=_headers(KIM), json={"kind": "gate", "enabled": False}), 400)
    ok(client.put("/api/me/notify-prefs", headers=_headers(KIM), json={"kind": "없음", "enabled": False}), 400)


def test_admin_mapping_and_scheduler_toggle(client):
    ok(client.get("/api/admin/slack/mapping", headers=_headers(KIM)), 403)
    report = ok(client.get("/api/admin/slack/mapping", headers=_headers(LEAD)))
    assert report["counts"]["missing"] == 1 and report["missing"][0]["display_name"] == "박설계"
    assert report["briefing_channel"]["ok"] is False
    status = ok(client.get("/api/admin/scheduler", headers=_headers(LEAD)))
    assert status["enabled"] is False and status["jobs"][0]["job_id"] == "notice_flush"
    ok(client.put("/api/admin/scheduler/notice_flush", headers=_headers(LEAD), json={"enabled": False}), 400)
    ok(client.put("/api/admin/scheduler/없음", headers=_headers(LEAD), json={"enabled": False}), 404)


def test_scheduler_toggle_is_recorded_in_change_history(client):
    async def noop(now):
        return None

    client.engine.scheduler.register(Job("briefing", "아침 브리핑", noop, at=time(9, 0)))
    ok(client.put("/api/admin/scheduler/briefing", headers=_headers(LEAD), json={"enabled": False}))
    rows = ok(client.get("/api/changes", headers=_headers(LEAD), params={"limit": 50}))["items"]
    row = next(r for r in rows if r["entity"] == "scheduler")
    assert row["title"] == "아침 브리핑" and row["changes"][0]["before"] == "켬" and row["changes"][0]["after"] == "끔"


def test_pm_assignment_dm_goes_through_policy_queue(client):
    sent: list[tuple] = []

    async def fake_dm(uid, text, blocks):
        sent.append((uid, text, blocks))
        return {"ok": True, "channel": "DKIM", "ts": "1.0"}

    client.engine.dm_sender = fake_dm
    pid = ok(client.post("/api/ideas", headers=_headers(LEAD), json={"name": "주간 리듬 시험"}))["project_id"]
    ok(client.put(f"/api/projects/{pid}/pm", headers=_headers(LEAD), json={"pm_email": KIM}))
    for _ in range(50):
        if sent:
            break
        asyncio.run(asyncio.sleep(0.02))
    rows = client.engine.notices.recent(KIM, 5)
    assert rows[0]["kind"] == "pm" and rows[0]["project_id"] == pid
    assert rows[0]["status"] == "sent" and rows[0]["link"] == ""          # PUBLIC_URL 이 없으면 링크 단추도 없다
    assert sent[0][0] == "UKIM" and "PM으로 지정" in sent[0][1]
