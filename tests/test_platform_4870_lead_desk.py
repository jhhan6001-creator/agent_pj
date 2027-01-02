"""Platform 4.87.0: 팀장 전용 결정 · 지원 · 근거 화면 (5.0 설계안 작업 단위 12, ADR 089). 과제 · 사람 · 병목은 모두 합성이다.

인수 조건(16장 단위 12): 개인방 접근 없이 병목 원인과 지원 행동을 검토한다.
18.1: 지원 · 근거 확인과 본인 정정, 직원 자동 점수 없음. 통합개발기준 C5: 팀장 화면에 개인별 제안 수락 성향 비노출.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

from core import lead_desk as ld
from core import project_status as ps
from core.api_server import create_app
from core.weekly_report import report_week

from .conftest import make_engine
from .test_v092 import KIM, KIM_H, LEE, LEE_H

A_PID, B_PID, C_PID = "synth-p17", "synth-p18", "synth-p19"
PARK = "park@example.com"
PARK_H = {**KIM_H, "Cf-Access-Authenticated-User-Email": PARK}
CHOI = "choi@example.com"   # 두 번째 팀장
CHOI_H = {**KIM_H, "Cf-Access-Authenticated-User-Email": CHOI}
TODAY = date.today()
WEEK = report_week(TODAY)
SECRET = "[합성] 개인방 비밀 메모 문장"


def seed(engine) -> dict:
    engine.ops.upsert_user(KIM, display_name="가상 기구", role="member", discipline="me")
    engine.ops.upsert_user(PARK, display_name="가상 회로", role="member", discipline="hw")
    engine.ops.upsert_user(LEE, display_name="가상 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(CHOI, display_name="가상 팀장2", role="lead", discipline="lead")
    a = engine.bb.get_project(A_PID, "[합성] 저전력 기기 과제")
    a.pending_human_gate = {"kind": "final", "thread_id": "t1"}
    engine.bb.save_project(a)
    engine.bb.get_project(B_PID, "[합성] 광원 모듈 과제")
    engine.bb.get_project(C_PID, "[합성] 제한 과제")
    bn = engine.bottlenecks
    x = bn.create(project_id=A_PID, title="[합성] 시료 입고 대기", counterparty="[합성] 협력사", owner_email=KIM)
    y = bn.create(project_id=B_PID, title="[합성] 금형 회신 대기", counterparty="[합성]  협력사", owner_email=PARK)
    z = bn.create(project_id=A_PID, title="[합성] 승인 필요 병목", owner_email=KIM)
    bn.update(z["id"], status="escalated")
    bn.create(project_id=C_PID, title="[합성] 제한 과제 병목", counterparty="[합성] 협력사", owner_email=KIM)
    store = engine.plans.store
    store.create(A_PID, deliverable_kind="tangible", final_deliverable="[합성] 시제품",
                 stages=[{"title": "[합성] 개구 변경 검토", "owner_discipline": "me", "owner_email": KIM,
                          "due_date": (TODAY + timedelta(days=1)).isoformat()},
                         {"title": "[합성] 조립 시험", "owner_discipline": "hw", "owner_email": PARK,
                          "due_date": (TODAY + timedelta(days=1)).isoformat()},
                         {"title": "[합성] 담당 없는 단계", "owner_discipline": "hw"}])
    store.lock(A_PID, actor=LEE)
    plan = store.get(A_PID)
    stages = {s["title"]: s for s in plan["stages"]}
    store.set_progress(A_PID, stages["[합성] 개구 변경 검토"]["stage_id"], "blocked")
    c = engine.collab.create_collab(project_id=B_PID, requester_email=PARK, assignee_email=KIM, title="[합성] 열해석 검토")
    engine.collab.respond_collab(c["id"], actor_email=KIM, action="accept")
    engine.collab.respond_collab(c["id"], actor_email=KIM, action="done")
    # 팀장 화면이 읽으면 안 되는 자료: 활동 기록 문장 · 제안 수락 성향
    engine.ops.log_activity(slack_user_id="", action_type="message", summary=SECRET, source="slack")
    engine.work_profiles.record_feedback(KIM, suggestion_key="k1", suggestion_type="spec_review", outcome="executed")
    flow = engine.weekly_flow.store
    it = flow.add_items(["[합성] 보고 과제"])[0]
    flow.update_item(it["id"], owners=[KIM, PARK])
    flow.submit(WEEK, KIM, {it["id"]: {"result": "[합성] 실적", "plan": "[합성] 계획"}})
    return {"escalated": z, "stages": stages, "collab": c}


def lead_viewer(engine, email=LEE, hide: str = C_PID):
    v = ps.viewer_for_email(engine, email, via="web")
    inner = v.can_view
    return ps.Viewer(ctx=v.ctx, account=v.account, can_view=lambda pid: pid != hide and inner(pid), email=email)


def test_gate_needs_real_lead_role_and_team_operations_permission():
    ok = SimpleNamespace(active=True, role="lead", preview=False, can=lambda k: k == ld.LEAD_PERMISSION)
    assert ld.lead_allowed(ok)
    admin_only = SimpleNamespace(active=True, role="member", preview=False, can=lambda k: True)  # 관리자 권한 전부여도 팀장이 아니면 닫힘
    assert not ld.lead_allowed(admin_only)
    no_perm = SimpleNamespace(active=True, role="lead", preview=False, can=lambda k: k == "manage_users_permissions")
    assert not ld.lead_allowed(no_perm)
    preview = SimpleNamespace(active=True, role="lead", preview=True, can=lambda k: True)
    assert not ld.lead_allowed(preview)
    assert not ld.lead_allowed(SimpleNamespace(active=False, role="lead", preview=False, can=lambda k: True))


def test_briefing_orders_sections_and_never_counts_a_project_the_lead_cannot_see(settings):
    engine = make_engine(settings)
    s = seed(engine)
    out = ld.briefing(engine, lead_viewer(engine), WEEK)
    sections = [i["section"] for i in out["items"]]
    assert sections == sorted(sections, key=ld.SECTION_ORDER.index)  # 내 결정 → 공통 원인 → 마감 위험 → 자료 불충분
    keys = {i["key"] for i in out["items"]}
    assert f"gate:{A_PID}" in keys and f"bn:{s['escalated']['id']}" in keys
    assert out["counts"]["decisions"]["value"] == 2
    shared = [i for i in out["items"] if i["section"] == "shared"]
    assert len(shared) == 1 and out["counts"]["shared"]["value"] == 1  # 띄어쓰기가 다른 같은 상대도 한 묶음
    assert {e["project_id"] for e in shared[0]["evidence"]} == {A_PID, B_PID}  # 제한 과제 병목은 묶음에도 없다
    blocked = next(i for i in out["items"] if i["key"] == f"stage:{s['stages']['[합성] 개구 변경 검토']['stage_id']}")
    assert blocked["section"] == "deadline" and "막혔" in blocked["why"] and blocked["draft"]["assignee_email"] == KIM
    assert any(i["key"] == f"thin:{A_PID}" and "담당 미지정 단계 1" in i["why"] for i in out["items"])
    dump = json.dumps(out, ensure_ascii=False)
    assert "제한 과제" not in dump and C_PID not in dump  # 건수 · 이유 · 제목 어디에도 남지 않는다
    assert out["counts"]["weekly"]["value"] == 1 and out["counts"]["weekly"]["total"] == 2
    assert out["counts"]["conflicts"]["basis"] and out["as_of"].endswith("+09:00") and out["partial"] == []


def test_member_cards_have_no_scores_personal_activity_or_acceptance_tendency(settings):
    engine = make_engine(settings)
    seed(engine)
    out = ld.member_cards(engine, lead_viewer(engine), WEEK)
    dump = json.dumps(out, ensure_ascii=False)
    for banned in (SECRET, "action_weights", "spec_review", "score", "rank", "timeline", "token", "제한 과제"):
        assert banned not in dump
    names = [m["name"] for m in out["members"]]
    assert names == sorted(names) and "가상 팀장" not in names  # 이름 순 · 보는 팀장 본인 제외 · 순위 없음
    kim = next(m for m in out["members"] if m["email"] == KIM)
    assert [e["label"] for e in kim["contribution"]] == ["가상 회로님 협조 요청 완료 · [합성] 열해석 검토"]  # 숨은 기여
    assert any(e["kind"] == "bottleneck" for e in kim["external"])
    assert kim["weekly"] == {"owner": True, "done": True, "submitted": 1, "items": 1}
    assert kim["questions"] and not kim["thin"]
    choi = next(m for m in out["members"] if m["email"] == CHOI)
    assert choi["thin"] and choi["thin_label"] == "확인할 자료 부족"


def test_http_gate_and_c5_admin_profiles_drop_acceptance_weights(settings):
    engine = make_engine(settings)
    seed(engine)
    engine.work_profiles.refresh_all_profiles()
    with TestClient(create_app(engine)) as c:
        assert c.get("/api/lead/briefing", headers=KIM_H).status_code == 403  # 팀원
        r = c.get("/api/lead/briefing", headers=LEE_H)
        assert r.status_code == 200 and r.json()["counts"]["decisions"]["value"] >= 1
        assert c.get("/api/lead/members", headers=LEE_H).status_code == 200
        assert c.get(f"/api/lead/members/{KIM}/evidence", headers=LEE_H).json()["excluded_sources"]
        assert c.get("/api/lead/members/none@example.com/evidence", headers=LEE_H).status_code == 404
        prof = c.get("/api/admin/work-profiles", headers=LEE_H).json()["items"]
        assert prof and all("action_weights" not in p and "제안 선호 가중치" not in p["profile_md"] for p in prof)
        engine.ops.upsert_user(LEE, role="member")  # 역할 회수: 다음 요청부터 바로 닫힌다
        assert c.get("/api/lead/briefing", headers=LEE_H).status_code == 403


def test_correction_by_member_then_lead_decides_with_reason_and_next_summary_drops_it(settings):
    engine = make_engine(settings)
    s = seed(engine)
    key = f"collab:{s['collab']['id']}"
    with TestClient(create_app(engine)) as c:
        mine = c.get("/api/me/lead-evidence", headers=KIM_H).json()
        assert any(e["key"] == key for e in mine["evidence"]) and "개인방" in mine["note"]
        h = {**KIM_H, "X-Request-Id": "rq_lead_corr_0001"}
        first = c.post("/api/me/lead-evidence/corrections", json={"evidence_key": key, "reason": "[합성] 공동 작업이었음"}, headers=h).json()
        again = c.post("/api/me/lead-evidence/corrections", json={"evidence_key": key, "reason": "[합성] 공동 작업이었음"}, headers=h).json()
        assert again["id"] == first["id"] and again.get("repeated")  # 새로 고침 · 연속 클릭에도 한 건
        assert c.post("/api/me/lead-evidence/corrections", json={"evidence_key": "stage:none", "reason": "x"}, headers=KIM_H).status_code == 404
        assert c.post("/api/me/lead-evidence/corrections", json={"evidence_key": key, "reason": "다시"}, headers=KIM_H).status_code == 400
        brief = c.get("/api/lead/briefing", headers=LEE_H).json()
        assert any(i["key"] == f"correction:{first['id']}" and i["section"] == "decision" for i in brief["items"])
        assert c.post(f"/api/lead/corrections/{first['id']}", json={"decision": "accepted", "reason": ""}, headers=LEE_H).status_code == 400
        done = c.post(f"/api/lead/corrections/{first['id']}", json={"decision": "accepted", "reason": "[합성] 참여자 확인"}, headers=LEE_H).json()
        assert done["status"] == "accepted" and done["snapshot"]["key"] == key  # 요청 때 근거판은 남는다
        kim = next(m for m in c.get("/api/lead/members", headers=LEE_H).json()["members"] if m["email"] == KIM)
        assert kim["contribution"] == [] and kim["corrected"] == 1
        assert c.post(f"/api/lead/corrections/{first['id']}", json={"decision": "rejected", "reason": "x"}, headers=LEE_H).status_code == 400
        mine = c.get("/api/me/lead-evidence", headers=KIM_H).json()
        assert next(e for e in mine["evidence"] if e["key"] == key)["excluded"] and mine["corrections"][0]["decision_reason"] == "[합성] 참여자 확인"


def test_support_promise_once_no_silent_consent_and_recipient_sees_only_request(settings):
    engine = make_engine(settings)
    seed(engine)
    due = (TODAY + timedelta(days=3)).isoformat()
    body = {"to_email": KIM, "project_id": A_PID, "kind": "schedule", "what": "[합성] 시험 장비 예약 지원", "due_date": due,
            "evidence": [{"key": "bn:x", "label": "[합성] 시료 입고 대기"}]}
    with TestClient(create_app(engine)) as c:
        h = {**LEE_H, "X-Request-Id": "rq_lead_support_01"}
        a = c.post("/api/lead/support", json=body, headers=h).json()
        b = c.post("/api/lead/support", json=body, headers=h).json()
        assert a["id"] == b["id"] and b.get("repeated") and len(c.get("/api/lead/support", headers=LEE_H).json()["items"]) == 1
        assert c.post("/api/lead/support", json={**body, "to_email": "ghost@example.com"}, headers=LEE_H).status_code == 400
        assert a["status"] == "open" and a["status_label"] == "답 기다림"  # 미응답은 동의가 아니다
        assert c.post("/api/lead/support", json=body, headers=KIM_H).status_code == 403
        mine = c.get("/api/me/lead-evidence", headers=KIM_H).json()["support"]
        assert mine and set(mine[0]) >= {"what", "evidence", "due_date"} and "lead_email" not in mine[0] and "lead_account" not in mine[0]
        assert c.post(f"/api/me/lead-support/{a['id']}", json={"answer": "adjusted"}, headers=KIM_H).status_code == 400
        new_due = (TODAY + timedelta(days=5)).isoformat()
        assert c.post(f"/api/me/lead-support/{a['id']}", json={"answer": "adjusted", "due_date": new_due}, headers=PARK_H).status_code == 404
        assert c.post(f"/api/me/lead-support/{a['id']}", json={"answer": "adjusted", "due_date": new_due}, headers=KIM_H).json()["status"] == "adjusted"
        brief = c.get("/api/lead/briefing", headers=LEE_H).json()
        assert any(i["key"] == f"support:{a['id']}" for i in brief["items"])
        assert c.post(f"/api/lead/support/{a['id']}", json={"status": "done"}, headers=CHOI_H).status_code == 404  # 다른 팀장의 약속은 못 닫는다
        agreed = c.post(f"/api/lead/support/{a['id']}", json={"status": "agree_adjusted"}, headers=LEE_H).json()
        assert agreed["status"] == "accepted" and agreed["due_date"] == new_due


def test_one_on_one_notes_are_author_only(settings):
    engine = make_engine(settings)
    seed(engine)
    with TestClient(create_app(engine)) as c:
        n = c.post("/api/lead/notes", json={"member_email": KIM, "body": "[합성] 실패 사례 같이 보기"}, headers=LEE_H).json()
        assert [x["id"] for x in c.get("/api/lead/notes", headers=LEE_H).json()["items"]] == [n["id"]]
        assert c.get("/api/lead/notes", headers=CHOI_H).json()["items"] == []  # 다른 팀장에게도 보이지 않는다
        assert c.delete(f"/api/lead/notes/{n['id']}", headers=CHOI_H).status_code == 404
        assert c.get("/api/lead/notes", headers=KIM_H).status_code == 403
        assert "[합성] 실패 사례" not in json.dumps(c.get("/api/me/lead-evidence", headers=KIM_H).json(), ensure_ascii=False)
        assert c.delete(f"/api/lead/notes/{n['id']}", headers=LEE_H).json()["ok"]
