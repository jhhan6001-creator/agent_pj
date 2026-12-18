from datetime import timedelta
from types import SimpleNamespace

from core.morning_desk import _today
from .test_v3_phase3_morning_desk import client, KIM, KIM_H, LEE, LEE_H, LEAD_H, _locked_plan


def brief(client, headers=KIM_H):
    result = client.get("/api/me/morning-desk", headers=headers)
    assert result.is_success
    return result.json()["assistant_brief"]


def test_private_week_and_copilot_without_generation(client):
    e = client.engine
    for pid, who, text in [("p", KIM, "회로 측정"), ("p", LEE, "동료 업무"), ("s", KIM, "숨김 업무")]:
        e.bb.get_project(pid, pid)
        e.ops.log_activity(project_id=pid, actor_email=who, summary=text)
    e.ops.set_project_private("s", True)
    weekly = brief(client)["weekly"]
    assert "회로 측정" in weekly and "동료 업무" not in weekly and "숨김 업무" not in weekly
    count = len(e.llm.calls)
    res = client.post("/api/copilot/chat", headers=KIM_H, json={"message": "주간 브리핑"})
    assert "회로 측정" in res.text and len(e.llm.calls) == count


def test_dismissal_is_personal_and_does_not_complete(client):
    e = client.engine
    e.bb.get_project("p", "기구")
    e.ops.upsert_item(item_type="milestone", title="부품 수령", project_id="p",
                      due_date=(_today()+timedelta(days=1)).isoformat(), owner_email=KIM)
    item = brief(client)["items"][0]
    assert item["kind"] == "upcoming"
    assert client.post("/api/me/next-actions/feedback", headers=KIM_H, json={
        "suggestion_key": item["key"], "suggestion_type": "desk_upcoming", "outcome": "dismissed"}).is_success
    assert not brief(client)["items"]
    assert not e.work_profiles.is_dismissed(LEE, item["key"])
    assert e.daily.build_daily_briefing(email=KIM)["upcoming"]


def test_lead_risk_and_cited_document(client, monkeypatch):
    e = client.engine
    _locked_plan(e, "p", "회로")
    monkeypatch.setattr(e.plans.store, "team_risks", lambda _: [
        dict(stage_id="test", status="blocked", due_date="", title="시제품 지연", project_id="p")])
    assert "시제품 지연" in brief(client, LEAD_H)["draft"]
    assert "시제품 지연" not in brief(client, LEE_H)["draft"]
    old, new = e.ax.add_evidences("p", [{"quantitative_data": "45°C"}, {"quantitative_data": "42°C"}])
    e.ax.record_citations("p", "a", [old["id"]])
    monkeypatch.setattr(e.bb, "get_artifact", lambda aid: SimpleNamespace(project_id="p", summary=SimpleNamespace(headline="출력 보고서")))
    rev = e.ax.add_evidence_revision("p", old, new)
    assert "출력 보고서" not in brief(client)["draft"]
    e.ax.decide_evidence_revision(rev["id"], "correction")
    assert "45°C → 42°C" in brief(client)["draft"]
    monkeypatch.setattr(e.ops, "artifact_meta", lambda pid: {"a": {"visibility": "lead_only"}})
    assert "출력 보고서" not in brief(client)["draft"]


def test_real_risk_query_and_personal_order(client):
    e = client.engine
    _locked_plan(e, "t", "테스트")
    rows = e.plans.store.team_risks("2027-01-21")
    assert any(r["project_id"] == "t" and r["title"] == "방열 소재 비교 검토" for r in rows)
    for pid in ("a", "b"):
        e.bb.get_project(pid, pid)
        e.ops.upsert_item(item_type="milestone", title=pid, project_id=pid, due_date="2020-01-01", owner_email=KIM)
    e.work_profiles.remember(KIM, {"a", "b"}, {}, "b", "준비")
    assert brief(client)["items"][0]["project_id"] == "b"
