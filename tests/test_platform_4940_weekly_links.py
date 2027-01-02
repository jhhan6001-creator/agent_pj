"""Platform 4.94.0 · Engine 4.30.0 · RD-AX 5.0 작업 단위 15: 주간보고 · 캘린더 · 협조 요청의 결과 연결 (ADR 096).

완료 조건(통합설계안 v1.2 16.1 15행): 등록 양식으로 목요일 제출, 금요일 취합.
통합개발기준 4장 15행: 공식 근거 우선 · 기여 구분 · 그 줄만 갱신 · 접수 후 제안 종료, S07 · S17(보고 행),
지표: 제출까지 시간 · 다시 쓴 사실 수 · 과장 문장 수. 과제 · 사람 · 기록은 모두 지어낸 것이다.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from core import collab_requests
from core.api_server import create_app
from core.schemas import ProjectBlackboard
from core.weekly_evidence import collect
from core.weekly_links import as_plan, classify
from core.weekly_writer import verify
from core.work_calendar import KST

from .conftest import make_engine
from .test_platform_4440_weekly_deck import make_template

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
FRI = date(2027, 1, 8)
THU_13 = datetime(2027, 1, 7, 13, 0, tzinfo=KST)
THU_16 = datetime(2027, 1, 7, 16, 0, tzinfo=KST)


def _utc(m, d, h):
    return datetime(2027, m, d, h, tzinfo=KST).astimezone(timezone.utc).isoformat()


@pytest.fixture
def engine(settings, tmp_path, monkeypatch):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.save_project(ProjectBlackboard(project_id="pA", project_name="가상 조립 과제"))
    eng.bb.save_project(ProjectBlackboard(project_id="pZ", project_name="연결 안 된 과제"))
    a, b = eng.weekly_flow.add_items("가상 조립 과제\n가상 기타 과제", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM], project_ids=["pA"])
    eng.weekly_flow.set_item(b["id"], owners=[KIM])
    tpl = make_template(tmp_path / "보고_20261228.pptx")
    eng.weekly_flow.register_template(tpl.read_bytes(), tpl.name, LEAD)
    eng.ops.log_activity(actor_email=KIM, action_type="file_upload", summary="J2 개구 평면 검토표 올림",
                         project_id="pA", source="dashboard", created_at=_utc(1, 5, 10))
    clock = {"now": _utc(1, 6, 9)}
    monkeypatch.setattr(collab_requests, "now_iso", lambda: clock["now"])
    eng.clock = clock
    eng.weekly_links.clock = lambda: THU_16
    eng.items = (a, b)
    return eng


def _collabs(eng):
    """받은 요청 완료(수행) · 보낸 요청 상대 완료(요청) · 보낸 열린 요청(지원 요청) · 받은 수락 요청의 다음 주 기한."""
    c = eng.collab
    got = c.create_collab(project_id="pA", requester_email=PARK, requester_name="박설계", assignee_email=KIM,
                          title="하우징 시료 치수 측정", due_date="2027-01-06")
    c.respond_collab(got["id"], actor_email=KIM, action="accept")
    c.respond_collab(got["id"], actor_email=KIM, action="done", note="측정표 첨부")
    sent = c.create_collab(project_id="pA", requester_email=KIM, requester_name="김연구", assignee_email=PARK,
                           title="기구 도면 개구 수정", due_date="2027-01-06")
    c.respond_collab(sent["id"], actor_email=PARK, action="accept")
    c.respond_collab(sent["id"], actor_email=PARK, action="done")
    open_ = c.create_collab(project_id="pA", requester_email=KIM, requester_name="김연구", assignee_email=PARK,
                            title="시료 입고일 회신", due_date="2027-01-13")
    later = c.create_collab(project_id="pA", requester_email=PARK, requester_name="박설계", assignee_email=KIM,
                            title="조립 시험 시간 확보", due_date="2027-01-12")
    c.respond_collab(later["id"], actor_email=KIM, action="accept")
    other = c.create_collab(project_id="pZ", requester_email=KIM, assignee_email=PARK, title="다른 과제 요청")
    return {"got": got, "sent": sent, "open": open_, "later": later, "other": other}


def _proposals(eng):
    """단위 08 의 제안 표. 08 이 병합돼 있으면 그 표를 쓰고, 아니면 읽는 데 필요한 칸만 만든다."""
    try:
        from core.proposals import ProposalStore

        ProposalStore(eng.settings.db_path)
    except ImportError:
        with closing(sqlite3.connect(str(eng.settings.db_path))) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY, project_id TEXT, seq INTEGER, title TEXT, "
                         "status TEXT, proposer TEXT, contributors_json TEXT DEFAULT '[]', created_at TEXT, updated_at TEXT)")
            conn.execute("CREATE TABLE IF NOT EXISTS proposal_events(id INTEGER PRIMARY KEY AUTOINCREMENT, proposal_id TEXT, "
                         "project_id TEXT, at TEXT, actor TEXT DEFAULT '', actor_name TEXT DEFAULT '', action TEXT, "
                         "to_status TEXT DEFAULT '', change_id INTEGER DEFAULT 0)")
    kim, park = eng.ops.account_id(KIM), eng.ops.account_id(PARK)
    with closing(sqlite3.connect(str(eng.settings.db_path))) as conn, conn:
        for pid_, seq, title, proposer in (("P1", 3, "개구 중심 정렬안", kim), ("P2", 4, "나사 보스 보강", park)):
            conn.execute("INSERT INTO proposals(id, project_id, seq, title, status, proposer, contributors_json, created_at, updated_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", (pid_, "pA", seq, title, "applied", proposer,
                                                        json.dumps([{"account": proposer}]), _utc(1, 4, 9), _utc(1, 6, 9)))
        rows = [("P1", _utc(1, 4, 10), kim, "김연구", "received", 0), ("P1", _utc(1, 5, 11), park, "박설계", "adopt", 0),
                ("P1", _utc(1, 6, 11), park, "박설계", "apply", 41),
                ("P2", _utc(1, 5, 9), kim, "김연구", "take", 0), ("P2", _utc(1, 5, 15), kim, "김연구", "adopt", 0),
                ("P2", _utc(1, 6, 15), kim, "김연구", "apply", 0)]
        for p, at, actor, name, action, change in rows:
            conn.execute("INSERT INTO proposal_events(proposal_id, project_id, at, actor, actor_name, action, change_id) "
                         "VALUES (?,?,?,?,?,?,?)", (p, "pA", at, actor, name, action, change))


def _item(eng, a, now=THU_13):
    return next(i for i in collect(eng, KIM, FRI, now)["items"] if i["item_id"] == a["id"])


# ------------------------------------------------------------------ 근거 세 갈래
def test_collab_separates_request_sent_from_other_done(engine):
    a, _ = engine.items
    _collabs(engine)
    evs = {e["kind"]: e for e in _item(engine, a)["evidence"] if e["source"] == "collab"}
    assert evs["collab_done"]["can_back_done"] and evs["collab_done"]["contribution"] == "수행"
    assert "하우징 시료 치수 측정" in evs["collab_done"]["text"]
    other = evs["collab_done_by_other"]
    assert not other["can_back_done"] and other["contribution"] == "요청" and "처리: 박설계" in other["text"]
    sup = evs["support_open"]
    assert sup["section"] == "support" and "시료 입고일 회신" in sup["text"] and not sup["can_back_done"]
    due = evs["collab_due"]
    assert due["section"] == "next_week" and due["due_date"] == "2027-01-12"
    assert not any("다른 과제 요청" in e["text"] for e in _item(engine, a)["evidence"])   # 연결 안 된 과제는 넣지 않는다


def test_calendar_next_week_only_linked_confirmed(engine):
    a, _ = engine.items
    pa = engine.assistant
    no_busy = lambda *_: []   # noqa: E731
    pa.create(KIM, {"title": "기구팀 조립성 검토", "date": "2027-01-13", "start": "10:00", "end": "10:30",
                    "attendees": [PARK], "project_id": "pA"}, busy=no_busy)
    pa.create(PARK, {"title": "다른 과제 회의", "date": "2027-01-13", "start": "14:00", "end": "14:30",
                     "attendees": [KIM], "project_id": "pZ"}, busy=no_busy)
    gone = pa.create(KIM, {"title": "취소한 회의", "date": "2027-01-14", "start": "09:00", "end": "09:30", "project_id": "pA"},
                     busy=no_busy)
    pa.cancel(KIM, gone["events"][0]["id"])
    cal = [e for e in _item(engine, a)["evidence"] if e["source"] == "calendar"]
    assert [e["text"] for e in cal] == ["2027-01-13 10:00 기구팀 조립성 검토"]
    assert cal[0]["section"] == "next_week" and not cal[0]["can_back_done"]       # 회의는 실적이 되지 못한다


def test_proposal_events_keep_contribution(engine):
    a, _ = engine.items
    _proposals(engine)
    evs = [e for e in _item(engine, a)["evidence"] if e["source"] == "proposal"]
    by = {e["text"]: e for e in evs}
    mine_applied = next(e for e in evs if e["kind"] == "proposal_mine_applied")
    assert mine_applied["contribution"] == "제안" and mine_applied["can_back_done"] and "변경 #41" in mine_applied["text"]
    adopted = next(e for e in evs if e["kind"] == "proposal_mine")
    assert "채택(반영 전)" in adopted["text"] and not adopted["can_back_done"]
    sent = next(e for e in evs if e["kind"] == "proposal_sent")
    assert "접수(검토 전)" in sent["text"] and not sent["can_back_done"]
    decided = next(e for e in evs if e["kind"] == "decision")
    assert decided["contribution"] == "결정" and "채택 결정(반영 전)" in decided["text"]
    applied = next(e for e in evs if e["kind"] == "proposal_apply")
    assert not applied["can_back_done"]                  # 변경 번호가 없는 반영은 완료 근거가 아니다
    assert any(e["kind"] == "proposal_review" and e["contribution"] == "검토" for e in by.values())


def test_writer_lowers_done_claim_on_others_work(engine):
    a, _ = engine.items
    _collabs(engine)
    bundle = collect(engine, KIM, FRI, THU_13)
    item = next(i for i in bundle["items"] if i["item_id"] == a["id"])
    ids = {e["kind"]: e["id"] for e in item["evidence"]}
    answer = {"items": [{"item_id": a["id"],
                         "results": [{"text": "기구 도면 개구 수정 완료", "state": "done", "evidence_ids": [ids["collab_done_by_other"]]},
                                     {"text": "하우징 시료 치수 측정 완료", "state": "done", "evidence_ids": [ids["collab_done"]]}],
                         "plans": [{"text": "지원 요청: 시료 입고일 회신", "kind": "proposed", "evidence_ids": [ids["support_open"]]}],
                         "question": None}]}
    got = verify(answer, {"items": [item]})["items"][a["id"]]
    states = {r["text"]: r["state"] for r in got["lines"]["results"]}
    assert states == {"기구 도면 개구 수정 완료": "check", "하우징 시료 치수 측정 완료": "done"}


# ------------------------------------------------------------------ 제출 전 점검 · 그 줄만 옮기기 (S17 보고 행)
def _draft(eng, a):
    item = _item(eng, a)
    art = next(e["id"] for e in item["evidence"] if e["kind"] == "artifact")
    lines = {"results": [{"text": "J2 개구 평면 검토 완료", "state": "done", "evidence_ids": [art]},
                         {"text": "조립 시험 완료", "state": "check", "evidence_ids": []}],
             "plans": [{"text": "벽 두께 확인", "kind": "proposed", "evidence_ids": []}],
             "evidence": {art: {"id": art, "source": "activity"}}}
    eng.weekly.apply_generated(FRI, KIM, a["id"], result="- J2 개구 평면 검토 완료\n- 조립 시험 완료", plan="- 벽 두께 확인",
                               lines=lines, question={}, warnings=[], evidence_hash="h", source="ai:claude")


def test_go_check_answers_with_evidence_and_splits_only_those_lines(engine):
    a, b = engine.items
    _draft(engine, a)
    engine.weekly.save_draft(FRI, KIM, b["id"], result="- 기타 실적", plan="- 기타 계획")
    got = engine.weekly_links.check(KIM, FRI, a["id"], now=THU_16)
    assert got["state"] == "needs_split"
    assert got["answer"] == ("「J2 개구 평면 검토 완료」는 기록으로 확인되고, 「조립 시험 완료」는 아직 완료 기록이 없습니다. "
                             "실적과 다음 주 계획으로 나눠 드릴까요?")
    assert got["evidence"] == ["본인 기여", "시료 · 시험 기록", "제출 상태"]
    pv = got["preview"]
    assert pv["lines"] == ["- 조립 시험 완료"] and pv["result_after"] == "- J2 개구 평면 검토 완료"
    assert pv["plan_after"] == "- 벽 두께 확인\n- 조립 시험 결과 확인 예정" and pv["button"] == "이 두 줄만 비교"
    assert engine.weekly.personal_draft(FRI, KIM, a["id"])["result"].count("\n") == 1   # 점검은 아무것도 바꾸지 않는다
    with pytest.raises(ValueError):
        engine.weekly_links.split(KIM, FRI, a["id"], ["- J2 개구 평면 검토 완료"], pv["version"], now=THU_16)
    saved = engine.weekly_links.split(KIM, FRI, a["id"], pv["lines"], pv["version"], now=THU_16)
    assert saved["result"] == "- J2 개구 평면 검토 완료" and saved["plan"].endswith("- 조립 시험 결과 확인 예정")
    assert engine.weekly.personal_draft(FRI, KIM, b["id"])["result"] == "- 기타 실적"        # 다른 과제는 그대로
    again = engine.weekly_links.check(KIM, FRI, a["id"], now=THU_16)
    assert again["state"] == "ok" and again["preview"] is None


def test_split_refuses_stale_version(engine):
    from core.weekly_report import DraftConflict

    a, _ = engine.items
    _draft(engine, a)
    pv = engine.weekly_links.check(KIM, FRI, a["id"], now=THU_16)["preview"]
    engine.weekly.save_draft(FRI, KIM, a["id"], plan="- 벽 두께 확인\n- 다른 기기에서 고친 줄")
    with pytest.raises(DraftConflict):
        engine.weekly_links.split(KIM, FRI, a["id"], pv["lines"], pv["version"], now=THU_16)


def test_progress_line_is_not_a_done_claim():
    rows = classify("- 조립 시험 준비 중\n- 시료 측정 완료", {}, [])
    assert [r["state"] for r in rows] == ["progress", "unbacked"]
    assert classify("- 회로 정리", {}, [])[0]["state"] == "unmatched"      # 완료라 쓰지 않았으면 과장으로 세지 않는다
    assert as_plan("- 도면 수정 완료") == "- 도면 수정 결과 확인 예정"


def test_submitted_item_gets_no_new_split_and_no_chip(engine):
    from core.morning_desk import _commands

    a, b = engine.items
    _draft(engine, a)
    engine.weekly.save_draft(FRI, KIM, b["id"], result="- 기타 실적", plan="- 기타 계획")
    import core.morning_desk as md

    md_today = md._today
    md._today = lambda: date(2027, 1, 7)
    try:
        assert any(c["id"] == "weekly" for c in _commands(engine, KIM, lambda _k: True))
        engine.weekly_flow.submit_drafts(KIM, FRI)
        got = engine.weekly_links.check(KIM, FRI, a["id"], now=THU_16)
        assert got["state"] == "submitted" and "이미 제출했습니다" in got["answer"] and not got.get("preview")
        assert not any(c["id"] == "weekly" for c in _commands(engine, KIM, lambda _k: True))   # S07: 제출 뒤 제안 닫기
    finally:
        md._today = md_today


def test_support_candidates_and_stale_request_in_draft_view(engine):
    a, _ = engine.items
    _collabs(engine)
    engine.weekly.save_draft(FRI, KIM, a["id"], result="- 측정표 정리", plan="- 기구 도면 개구 수정 회신 확인")
    row = next(r for r in engine.weekly_flow.draft_view(KIM, FRI, now=THU_16)["items"] if r["id"] == a["id"])
    assert [s["title"] for s in row["support"]] == ["시료 입고일 회신"]
    assert [s["title"] for s in row["stale_support"]] == ["기구 도면 개구 수정"]
    assert "초안에서 뺄지 확인해 주세요" in row["stale_support"][0]["text"]
    assert engine.weekly.personal_draft(FRI, KIM, a["id"])["plan"] == "- 기구 도면 개구 수정 회신 확인"   # 자동으로 지우지 않는다


# ------------------------------------------------------------------ 시범 지표 · 팀장 취합 · 완료 조건
def test_pilot_metrics_counts_only(engine):
    a, b = engine.items
    _draft(engine, a)
    engine.weekly.save_draft(FRI, KIM, b["id"], result="- 기타 실적", plan="- 기타 계획")
    engine.weekly_flow.draft_view(KIM, FRI, now=THU_13)           # 처음 본 시각
    engine.weekly.save_draft(FRI, KIM, a["id"], plan="- 벽 두께 실측")  # AI 가 쓴 계획 줄을 다시 씀
    engine.weekly_flow.submit_drafts(KIM, FRI)
    mine = engine.weekly_links.mine(KIM, FRI)
    assert mine["items"] == 2 and mine["ai_lines"] == 3 and mine["rewritten"] == 1
    assert mine["overclaims"] == 1                                # 「조립 시험 완료」를 그대로 냈다
    team = engine.weekly_links.team(FRI)
    assert team["people"] == 1 and team["rewritten"] == 1
    assert KIM not in json.dumps(team) and "김연구" not in json.dumps(team)   # 팀 합계만
    first = engine.weekly_links._rows("SELECT submitted_at, seconds FROM weekly_pilot_metrics WHERE email=?", (KIM,))
    engine.weekly_links.clock = lambda: datetime(2027, 1, 7, 18, 0, tzinfo=KST)
    engine.weekly_flow.submit_drafts(KIM, FRI)                  # 같은 값을 다시 눌러도 지표는 그대로
    assert engine.weekly_links._rows("SELECT submitted_at, seconds FROM weekly_pilot_metrics WHERE email=?", (KIM,)) == first


def test_thursday_submit_friday_collect_with_registered_template(settings, tmp_path, monkeypatch):
    """완료 조건: 등록 양식으로 목요일 제출(웹 점검 · 옮기기 · 제출), 금요일 취합에는 제출본만."""
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    for em, nm, role in ((LEAD, "한팀장", "lead"), (KIM, "김연구", "member")):
        eng.ops.upsert_user(em, display_name=nm, role=role, slack_user_id="U" + nm)
    eng.bb.save_project(ProjectBlackboard(project_id="pA", project_name="가상 조립 과제"))
    (a,) = eng.weekly_flow.add_items("가상 조립 과제", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM], project_ids=["pA"])
    tpl = make_template(tmp_path / "보고_20261228.pptx")
    eng.weekly_flow.register_template(tpl.read_bytes(), tpl.name, LEAD)
    eng.ops.log_activity(actor_email=KIM, action_type="file_upload", summary="J2 개구 평면 검토표 올림",
                         project_id="pA", source="dashboard", created_at=_utc(1, 5, 10))
    monkeypatch.setattr(collab_requests, "now_iso", lambda: _utc(1, 6, 9))
    eng.weekly_links.clock = lambda: THU_16
    eng.collab.create_collab(project_id="pA", requester_email=KIM, assignee_email=LEAD, title="시료 입고일 회신")
    _draft(eng, a)
    kim = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": KIM}
    lead = {**kim, "Cf-Access-Authenticated-User-Email": LEAD}
    wk = FRI.isoformat()
    with TestClient(create_app(eng)) as c:
        view = c.get(f"/api/weekly/me/draft?week={wk}", headers=kim).json()
        assert view["items"][0]["support"][0]["title"] == "시료 입고일 회신" and view["pilot"]["items"] == 0
        chk = c.get(f"/api/weekly/me/check?week={wk}&item_id={a['id']}", headers=kim).json()
        assert chk["state"] == "needs_split"
        assert c.get(f"/api/weekly/me/check?week={wk}&item_id={a['id']}", headers=lead).status_code == 400   # 남의 과제
        pv = chk["preview"]
        bad = c.post("/api/weekly/me/draft/split", headers=kim,
                     json={"week": wk, "item_id": a["id"], "lines": pv["lines"], "version": pv["version"] - 1})
        assert bad.status_code == 409
        ok = c.post("/api/weekly/me/draft/split", headers=kim,
                    json={"week": wk, "item_id": a["id"], "lines": pv["lines"], "version": pv["version"]}).json()
        d = ok["items"][0]["draft"]
        assert d["result"] == "- J2 개구 평면 검토 완료"
        assert c.put("/api/weekly/me", headers=kim,
                     json={"week": wk, "from_draft": True, "versions": {a["id"]: d["version"]}}).status_code == 200
        board = c.get(f"/api/admin/weekly/board?week={wk}", headers=lead).json()
        assert board["pilot"]["people"] == 1 and board["pilot"]["overclaims"] == 0 and board["pilot"]["moved"] == 1
        assert KIM not in json.dumps(board["pilot"])
    draft = eng.weekly_flow.make_draft(FRI, by=LEAD)
    body = "\n".join(sh.text_frame.text for sh in Presentation(str(draft["stored_path"])).slides[0].shapes if sh.has_text_frame)
    assert "J2 개구 평면 검토 완료" in body and "조립 시험 결과 확인 예정" in body
    assert "조립 시험 완료" not in body and "시료 입고일 회신" not in body      # 제출하지 않은 지원 요청 후보는 취합에 없다
