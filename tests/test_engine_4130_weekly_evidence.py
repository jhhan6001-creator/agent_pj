"""Engine 4.13.0 PR 1: 주간보고 기간별 근거 조회와 개인 초안 분리.

완료 조건(계획안 8절): 가상 팀원 2명이 같은 과제를 맡아도 개인 자료가 섞이지 않고, 초안이 제출 수에 잡히지 않는다.
과제 · 사람 · 활동은 모두 지어낸 것이다.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.schemas import ProjectBlackboard
from core.weekly_evidence import bundle_hash, collect, evidence_index, period
from core.weekly_report import DraftConflict
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
LAST_FRI, FRI = date(2027, 1, 1), date(2027, 1, 8)
THU_13 = datetime(2027, 1, 7, 13, 0, tzinfo=KST)


def _utc(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=KST).astimezone(timezone.utc).isoformat()


@pytest.fixture
def engine(settings):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.save_project(ProjectBlackboard(project_id="pS", project_name="가상 센서 모듈 시제품"))
    eng.bb.save_project(ProjectBlackboard(project_id="pD", project_name="예시 구동 회로"))
    a, b = eng.weekly_flow.add_items("가상 센서 모듈\n예시 구동 회로 개선", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM, PARK], project_ids=["pS"], by=LEAD)
    eng.weekly_flow.set_item(b["id"], owners=[KIM])
    eng.items = (a, b)
    return eng


def _log(eng, email, action, summary, at, pid="pS"):
    return eng.ops.log_activity(actor_email=email, action_type=action, summary=summary, project_id=pid,
                                source="dashboard", created_at=at)


# ================================================================ 기간
def test_period_first_report_starts_monday_and_later_after_last_submission(engine):
    a, _ = engine.items
    per = period(engine.weekly, KIM, FRI, THU_13)
    assert per["first"] and per["monday"] == "2027-01-04" and per["after_last"] == ""
    assert (per["next_start"], per["next_end"]) == ("2027-01-11", "2027-01-17")
    engine.weekly.submit(LAST_FRI, KIM, {a["id"]: {"result": "- 1차 측정", "plan": "- 2차 측정"}})
    per = period(engine.weekly, KIM, FRI, THU_13)
    assert not per["first"] and per["after_last"] and per["last_week"] == "2027-01-01"


# ================================================================ 담당자 격리 · 근거 종류
def test_two_owners_of_one_item_do_not_mix(engine):
    a, _ = engine.items
    _log(engine, KIM, "file_upload", "시제품 3대 전류 측정표 올림", _utc(2027, 1, 5, 10))
    _log(engine, KIM, "file_upload", "시제품 3대 전류 측정표 올림", _utc(2027, 1, 5, 11))  # 반복 저장
    _log(engine, KIM, "message", "측정 언제 하죠?", _utc(2027, 1, 5, 12))               # 대화는 근거 아님
    _log(engine, PARK, "approve", "기구 도면 승인", _utc(2027, 1, 6, 9))
    _log(engine, KIM, "file_upload", "다른 과제 자료", _utc(2027, 1, 6, 9), pid="pD")    # 연결 안 된 과제
    kim = {i["item_id"]: i for i in collect(engine, KIM, FRI, THU_13)["items"]}
    park = {i["item_id"]: i for i in collect(engine, PARK, FRI, THU_13)["items"]}
    texts = [e["text"] for e in kim[a["id"]]["evidence"]]
    assert texts == ["시제품 3대 전류 측정표 올림"]
    assert kim[a["id"]]["evidence"][0]["can_back_done"] and kim[a["id"]]["evidence"][0]["section"] == "this_week"
    assert [e["text"] for e in park[a["id"]]["evidence"]] == ["기구 도면 승인"]
    assert engine.items[1]["id"] not in park
    assert "연결된 AX 과제가 없어" in kim[engine.items[1]["id"]]["notes"][0]


def test_private_project_is_hidden_from_owner_without_permission(engine):
    a, _ = engine.items
    engine.ops.set_project_private("pS", True)
    _log(engine, KIM, "file_upload", "비공개 자료", _utc(2027, 1, 5, 10))
    item = next(i for i in collect(engine, KIM, FRI, THU_13)["items"] if i["item_id"] == a["id"])
    assert item["hidden"] == 1 and item["evidence"] == [] and "권한이 없습니다" in item["notes"][0]


def test_schedule_and_meetings_never_back_done(engine):
    a, _ = engine.items
    engine.ops.upsert_item(item_type="meeting", title="센서 검토 회의", project_id="pS", due_date="2027-01-06",
                           attendees=["김연구"])
    engine.ops.upsert_item(item_type="milestone", title="2차 시제품 평가", project_id="pS", due_date="2027-01-13")
    ev = next(i for i in collect(engine, KIM, FRI, THU_13)["items"] if i["item_id"] == a["id"])["evidence"]
    by_kind = {e["kind"]: e for e in ev}
    assert by_kind["meeting"]["section"] == "this_week" and not by_kind["meeting"]["can_back_done"]
    assert by_kind["meeting"]["scope"] == "mine"
    assert by_kind["milestone_due"]["section"] == "next_week" and by_kind["milestone_due"]["scope"] == "team"


def test_friday_work_after_early_submission_is_separated_and_used_evidence_is_dropped(engine, monkeypatch):
    a, _ = engine.items
    # 제출 시각은 서버 시계다. 시나리오의 「목요일 일찍 제출」을 실제 날짜와 상관없이 재현하려고 그 시각으로 고정한다
    import core.weekly_report as wr
    monkeypatch.setattr(wr, "_now", lambda: _utc(2026, 12, 31, 13))
    first = _log(engine, KIM, "file_upload", "1차 측정표", _utc(2026, 12, 29, 10))
    engine.weekly.submit(LAST_FRI, KIM, {a["id"]: {"result": "- 1차 측정", "plan": "- 2차 측정"}},
                         refs={a["id"]: [{"id": collect(engine, KIM, LAST_FRI, datetime(2026, 12, 31, 13, tzinfo=KST))
                                          ["items"][0]["evidence"][-1]["id"], "source": "activity"}]})
    stamp = engine.weekly.entries(LAST_FRI, email=KIM)[0]["submitted_at"]
    assert first and stamp
    _log(engine, KIM, "approve", "금요일 추가 승인", _utc(2027, 1, 1, 16))   # 지난 보고 뒤 · 이번 주 월요일 전
    ev = next(i for i in collect(engine, KIM, FRI, THU_13)["items"] if i["item_id"] == a["id"])["evidence"]
    secs = {e["text"]: e["section"] for e in ev}
    assert secs.get("금요일 추가 승인") == "after_last_report"
    assert "1차 측정표" not in secs                                         # 지난 제출에 넣은 근거
    assert secs["- 2차 측정"] == "baseline"


def test_hash_is_stable_for_same_evidence(engine):
    _log(engine, KIM, "file_upload", "측정표", _utc(2027, 1, 5, 10))
    one, two = collect(engine, KIM, FRI, THU_13), collect(engine, KIM, FRI, datetime(2027, 1, 7, 14, tzinfo=KST))
    assert one["hash"] == two["hash"] and bundle_hash(one, "tpl1") != bundle_hash(one, "tpl2")
    assert set(evidence_index(one)) == {i["id"] for i in engine.items}


# ================================================================ 개인 초안
def test_drafts_are_private_and_not_counted(engine):
    a, b = engine.items
    engine.weekly.save_draft(FRI, KIM, a["id"], result="- 측정 완료", plan="- 재측정")
    engine.weekly.save_draft(FRI, KIM, b["id"], result="- 회로 검토", plan="- 수정")
    st = engine.weekly.status(FRI)
    assert st["submitted"] == 0 and engine.weekly.entries(FRI) == []
    assert engine.weekly.personal_drafts(FRI, PARK) == {}
    assert engine.weekly_flow.draft_view(KIM, FRI)["state"] == "ready"
    assert engine.weekly_flow.draft_view(PARK, FRI)["state"] == "preparing"
    with pytest.raises(ValueError):
        engine.weekly.save_draft(FRI, PARK, b["id"], result="x")             # 맡지 않은 과제


def test_version_conflict_shows_changed_lines(engine):
    a, _ = engine.items
    d = engine.weekly.save_draft(FRI, KIM, a["id"], result="- 측정 완료\n- 1대 초과", plan="- 재측정")
    engine.weekly.save_draft(FRI, KIM, a["id"], result="- 측정 완료\n- 1대 목표 초과 확인", base_version=d["version"])
    with pytest.raises(DraftConflict) as err:
        engine.weekly.save_draft(FRI, KIM, a["id"], result="- 측정 완료\n- 원인 확인", base_version=d["version"])
    changed = err.value.changed_lines()
    assert changed["result"] == {"only_saved": ["- 1대 목표 초과 확인"], "only_mine": ["- 원인 확인"]}


def test_ai_draft_keeps_user_edits_and_late_answers_are_discarded(engine):
    a, b = engine.items
    engine.weekly.save_draft(FRI, KIM, a["id"], result="- 내가 고친 실적")
    started = datetime.now(timezone.utc).isoformat()
    got = engine.weekly.apply_generated(FRI, KIM, a["id"], result="- AI 실적", plan="- AI 계획", lines={},
                                        question={}, warnings=[], evidence_hash="h", source="ai:claude",
                                        started_at=started)
    assert got["result"] == "- 내가 고친 실적" and got["plan"] == "- AI 계획"
    engine.weekly.submit(FRI, KIM, {b["id"]: {"result": "r", "plan": "p"}})
    assert engine.weekly.apply_generated(FRI, KIM, b["id"], result="x", plan="y", lines={}, question={}, warnings=[],
                                         evidence_hash="h", source="ai", started_at=started) is None
    engine.weekly.lock(FRI)
    assert engine.weekly.apply_generated(FRI, KIM, a["id"], result="x", plan="y", lines={}, question={}, warnings=[],
                                         evidence_hash="h", source="ai", started_at=started) is None


def test_submit_from_drafts_is_all_or_nothing_and_idempotent(engine):
    a, b = engine.items
    engine.weekly.save_draft(FRI, KIM, a["id"], result="- 측정", plan="- 재측정",
                             question={"field": "result", "text": "발주가 접수됐나요?", "choices": ["요청만 완료"]},
                             lines={"evidence": {"E1": {"id": "E1", "source": "activity", "ref": "7"}}})
    engine.weekly.save_draft(FRI, KIM, b["id"], result="- 검토", plan="")
    with pytest.raises(ValueError, match="확인 질문"):
        engine.weekly_flow.submit_drafts(KIM, FRI)
    q = engine.weekly.personal_draft(FRI, KIM, a["id"])["question"]
    engine.weekly.save_draft(FRI, KIM, a["id"], question={**q, "answer": "요청만 완료"})
    with pytest.raises(ValueError, match="모두 채워"):
        engine.weekly_flow.submit_drafts(KIM, FRI)
    assert engine.weekly.entries(FRI, email=KIM) == []                       # 일부만 저장되지 않음
    engine.weekly.save_draft(FRI, KIM, b["id"], plan="- 수정")
    first = engine.weekly_flow.submit_drafts(KIM, FRI)
    again = engine.weekly_flow.submit_drafts(KIM, FRI)
    assert [e["submitted_at"] for e in first] == [e["submitted_at"] for e in again]
    assert engine.weekly.submitted_evidence(KIM, date(2027, 1, 15)) == {"E1"}
    assert engine.weekly_flow.draft_view(KIM, FRI)["state"] == "submitted"
    stale = engine.weekly.personal_draft(FRI, KIM, a["id"])["version"] - 1
    with pytest.raises(DraftConflict):
        engine.weekly_flow.submit_drafts(KIM, FRI, versions={a["id"]: stale})


# ================================================================ 과제 연결 · 설정 점검
def test_project_links_and_setup_check(engine):
    a, b = engine.items
    with pytest.raises(ValueError, match="AX 에 없는"):
        engine.weekly_flow.set_item(a["id"], project_ids=["nope"])
    engine.weekly_flow.set_item(a["id"], project_ids=["pS", "pD"], by=LEAD)
    assert engine.weekly.projects_of(a["id"]) == ["pS", "pD"]
    engine.weekly_flow.set_item(a["id"], title="가상 센서 모듈 (이름 변경)")
    assert engine.weekly.projects_of(a["id"]) == ["pS", "pD"]                 # 이름이 바뀌어도 연결 유지
    rows = engine.changes._rows("SELECT * FROM change_log WHERE entity='report_item'")
    assert any("연결 과제" in r["changes_json"] for r in rows)
    setup = engine.weekly_flow.setup_check()
    keys = {i["key"] for i in setup["issues"]}
    assert not setup["ready"] and "template" in keys and f"link:{b['id']}" in keys
    cand = next(r for r in setup["items"] if r["id"] == b["id"])["candidates"]
    assert cand and cand[0]["project_id"] == "pD"                           # 이름이 비슷한 후보만


# ================================================================ 웹 API
def test_api_draft_routes(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    for em, name, role in ((LEAD, "한팀장", "lead"), (KIM, "김연구", "member"), (PARK, "박설계", "member")):
        eng.ops.upsert_user(em, display_name=name, role=role)
    (a,) = eng.weekly_flow.add_items("가상 센서 모듈", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM, PARK])
    hl, hk, hp = ({"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e}
                  for e in (LEAD, KIM, PARK))
    with TestClient(create_app(eng)) as c:
        wk = "2027-01-08"
        view = c.patch("/api/weekly/me/draft", headers=hk,
                       json={"week": wk, "item_id": a["id"], "result": "- 측정", "plan": "- 재측정"}).json()
        ver = view["items"][0]["draft"]["version"]
        assert view["state"] == "ready" and view["auto_submit"] is False
        assert c.get("/api/weekly/me/draft", headers=hp, params={"week": wk}).json()["items"][0]["draft"] is None
        c.patch("/api/weekly/me/draft", headers=hk, json={"week": wk, "item_id": a["id"], "result": "- 측정 완료",
                                                         "version": ver})
        clash = c.patch("/api/weekly/me/draft", headers=hk, json={"week": wk, "item_id": a["id"], "result": "- 다른 값",
                                                                 "version": ver})
        assert clash.status_code == 409 and "result" in clash.json()["detail"]["changed"]
        st = c.get("/api/admin/weekly/status", headers=hl, params={"week": wk}).json()
        assert st["submitted"] == 0 and st["entries"] == []                  # 팀장에게 초안이 보이지 않는다
        ok = c.put("/api/weekly/me", headers=hk, json={"week": wk, "from_draft": True})
        assert ok.status_code == 200 and ok.json()["entries"][0]["result"] == "- 측정 완료"
        assert c.get("/api/admin/weekly/setup", headers=hk).status_code == 403
        assert "issues" in c.get("/api/admin/weekly/setup", headers=hl).json()
