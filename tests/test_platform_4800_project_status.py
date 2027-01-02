"""Platform 4.80.0: 공통 과제 현황 조회 (5.0 설계안 작업 단위 02, ADR 080). 과제 · 사람 · 병목은 모두 합성이다.

인수 조건: 웹과 Slack 에서 같은 과제의 미해결 건수가 일치한다(설계안 16장 단위 02).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from core import project_status as ps
from core.api_server import create_app

from .conftest import make_engine
from .test_v09 import BOB, CHANNEL, setup_adapter
from .test_v092 import KIM, KIM_H, LEE, LEE_H, TUNNEL

A_PID, B_PID = "synth-p17", "synth-p18"


def seed(engine, private_b: bool = True) -> dict:
    """가상 과제 2개. A: 열린 병목 2(하나는 팀장 개입) + 해소 1 + 승인 대기, B: 비공개 과제의 열린 병목 1."""
    engine.ops.upsert_user(KIM, display_name="가상 팀원", role="member")
    engine.ops.upsert_user(LEE, display_name="가상 팀장", role="lead")
    a = engine.bb.get_project(A_PID, "[합성] 저전력 기기 과제")
    a.pending_human_gate = {"kind": "final", "thread_id": "t1"}
    engine.bb.save_project(a)
    engine.bb.get_project(B_PID, "[합성] 비공개 과제")
    if private_b:
        engine.ops.set_project_private(B_PID, True)
    bn = engine.bottlenecks
    x = bn.create(project_id=A_PID, title="[합성] 시료 입고 대기", owner_email=KIM)
    y = bn.create(project_id=A_PID, title="[합성] 협력사 회신 대기")
    bn.update(y["id"], status="escalated")
    z = bn.create(project_id=A_PID, title="[합성] 지그 수리")
    bn.resolve(z["id"], "수리 완료")
    bn.create(project_id=B_PID, title="[합성] 비공개 병목")
    return {"open": x, "escalated": y, "resolved": z}


def test_one_status_gives_open_only_and_resolved_apart(settings):
    engine = make_engine(settings)
    seed(engine)
    v = ps.viewer_for_email(engine, KIM, via="web")
    st = ps.status_for(engine, A_PID, v)
    bn = st["bottlenecks"]
    assert bn["open"] == 2 and bn["escalated"] == 1 and bn["resolved_recent"] == 1  # 해소는 현재 위험에서 빼고 따로 센다
    assert {b["title"] for b in bn["items"]} == {"[합성] 시료 입고 대기", "[합성] 협력사 회신 대기"}
    assert st["approvals"]["waiting"] == 1 and st["progress"] == {"has_plan": False}
    assert st["as_of"].endswith("+09:00") and st["partial"] == []
    assert "percent" not in str(st["progress"])  # 신뢰할 산식 없이 퍼센트를 만들지 않는다
    assert st["last_change"].get("change_id")  # 마지막 관련 변경 번호


def test_private_or_missing_project_is_the_same_none_and_nothing_is_created(settings):
    engine = make_engine(settings)
    seed(engine)
    member, lead = ps.viewer_for_email(engine, KIM), ps.viewer_for_email(engine, LEE)
    assert ps.status_for(engine, B_PID, member) is None
    assert ps.status_for(engine, B_PID, lead)["bottlenecks"]["open"] == 1  # 비공개 과제 권한이 있는 팀장만
    assert ps.status_for(engine, "synth-none", member) is None
    assert not engine.bb.project_exists("synth-none")  # 조회가 새 과제를 만들지 않는다
    assert ps.status_for(engine, A_PID, ps.viewer_for_email(engine, "")) is None  # 익명
    engine.ops.upsert_user(KIM, is_active=False)
    assert ps.status_for(engine, A_PID, ps.viewer_for_email(engine, KIM)) is None  # 비활성 계정


def test_plan_progress_is_steps_not_percent(settings):
    engine = make_engine(settings)
    seed(engine)
    store = engine.plans.store
    store.create(A_PID, deliverable_kind="tangible", final_deliverable="[합성] 시제품 2대",
                 stages=[{"title": "사양 정의", "owner_discipline": "planner"}, {"title": "회로 제작", "owner_discipline": "hw"},
                         {"title": "측정", "owner_discipline": "hw"}])
    store.lock(A_PID, actor=LEE)
    st = ps.status_for(engine, A_PID, ps.viewer_for_email(engine, KIM))
    p = st["progress"]
    assert p["has_plan"] and p["agreed"] and p["total"] == 3 and p["done"] == 0
    assert p["current"]["title"] == "사양 정의" and p["next"]["title"] == "회로 제작"
    text = ps.slack_text(st)  # 코파일럿 개선안 v1.1: 단계 · 열린 병목 · 다음 행동 · 같은 시각의 변경 번호
    assert "1/3단계 · 사양 정의" in text and "다음 단계　2단계 · 회로 제작" in text
    assert f"변경 #{st['last_change']['change_id']}" in text and ps.ax_facts(st)["change_id"] == st["last_change"]["change_id"]


def test_lead_only_results_are_left_out_for_members(settings):
    from core.schemas import Actor, Artifact, SummaryCard

    engine = make_engine(settings)
    seed(engine)
    for n, vis in ((1, "team"), (2, "lead_only")):
        art = Artifact(artifact_id=f"art-{n}", project_id=A_PID, artifact_type="hw", version=n,
                       author=Actor(id="a", name="합성", role="hw"), author_model="t:t",
                       content_path=str(engine.bb.artifacts_dir(A_PID) / f"art-{n}.md"),
                       summary=SummaryCard(headline=f"[합성] 산출물 {n}", key_findings=[]),
                       created_at=datetime(2027, 1, 1, n, tzinfo=timezone.utc))
        engine.bb.save_artifact(art, "[합성] 본문")
        engine.ops.set_artifact_meta(art.artifact_id, visibility=vis)
    member = ps.status_for(engine, A_PID, ps.viewer_for_email(engine, KIM))["results"]
    lead = ps.status_for(engine, A_PID, ps.viewer_for_email(engine, LEE))["results"]
    assert member["latest"]["artifact_id"] == "art-1" and lead["latest"]["artifact_id"] == "art-2"


def test_one_broken_area_still_returns_the_rest(settings, monkeypatch):
    engine = make_engine(settings)
    seed(engine)

    def boom(*_a, **_k):
        raise RuntimeError("가상 장애")
    monkeypatch.setattr(engine.ops, "list_items", boom)
    st = ps.status_for(engine, A_PID, ps.viewer_for_email(engine, KIM))
    assert st["partial"] == ["schedule"] and st["bottlenecks"]["open"] == 2
    assert "일부 영역을 읽지 못함: schedule" in ps.slack_text(st)


def test_list_scope_visible_and_mine_with_attention_order(settings):
    engine = make_engine(settings)
    seed(engine, private_b=False)
    engine.bottlenecks.create(project_id=B_PID, title="[합성] B 두번째")
    v = ps.viewer_for_email(engine, KIM)
    res = ps.status_list(engine, v, scope="visible")
    assert res["count"] == 2 and res["open_bottlenecks"] == 4 and res["awaiting_approval"] == 1
    assert res["items"][0]["project_id"] == A_PID  # 팀장 개입(빨강)이 먼저
    mine = ps.status_list(engine, v, scope="mine")
    assert [s["project_id"] for s in mine["items"]] == [A_PID]  # 내가 담당한 병목이 있는 과제만
    assert mine["scope_label"] == "내 담당 과제"
    text = ps.slack_list_text(res)
    assert "나에게 보이는 진행 과제 2건" in text and "미해결 병목 4건" in text


def test_web_list_status_api_slack_and_ax_agree_on_open_count(settings):
    """인수 조건: 같은 과제의 미해결 건수가 웹 목록 · 현황 주소 · Slack 글 · AX 사실에서 같다."""
    settings.require_cf_access = True
    engine = make_engine(settings)
    seed(engine)
    with TestClient(create_app(engine)) as c:
        web = next(p for p in c.get("/api/projects", headers=KIM_H).json() if p["project_id"] == A_PID)
        r = c.get(f"/api/projects/{A_PID}/status", headers=KIM_H)
        assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
        api = r.json()
        listed = c.get("/api/project-status", headers=KIM_H).json()
        slack = ps.slack_text(ps.status_for(engine, A_PID, ps.viewer_for_email(engine, KIM, via="slack")))
        from core.copilot import Copilot, CopilotCtx
        visible = lambda pid: pid != B_PID  # noqa: E731 - 웹이 코파일럿에 넘기는 과제 판정과 같은 결과
        ax = Copilot(engine)._project_context(CopilotCtx(email=KIM, role="member", visible=visible), A_PID)
        n = web["bottleneck_count"]
        assert n == 2 and api["bottlenecks"]["open"] == n
        assert next(s for s in listed["items"] if s["project_id"] == A_PID)["bottlenecks"]["open"] == n
        assert f"미해결 병목 {n}건" in slack
        assert ax["status"]["open_bottleneck_count"] == n and len(ax["open_bottlenecks"]) == n
        assert ax["status"]["awaiting_approval"] == 1
        # 해소하면 모두 함께 줄어든다
        engine.bottlenecks.resolve(seed_ids(engine)[0], "가상 해소")
        assert c.get(f"/api/projects/{A_PID}/status", headers=KIM_H).json()["bottlenecks"]["open"] == 1
        assert next(p for p in c.get("/api/projects", headers=KIM_H).json() if p["project_id"] == A_PID)["bottleneck_count"] == 1


def seed_ids(engine) -> list[str]:
    return [b["id"] for b in engine.bottlenecks.list(project_id=A_PID, statuses=ps.OPEN_BN)]


def test_status_route_hides_private_and_missing_alike(settings):
    settings.require_cf_access = True
    engine = make_engine(settings)
    seed(engine)
    with TestClient(create_app(engine)) as c:
        hidden, missing = c.get(f"/api/projects/{B_PID}/status", headers=KIM_H), c.get("/api/projects/synth-none/status", headers=KIM_H)
        assert hidden.status_code == missing.status_code == 404 and hidden.json() == missing.json()
        assert c.get(f"/api/projects/{B_PID}/status", headers=LEE_H).status_code == 200
        assert c.get(f"/api/projects/{A_PID}/status", headers=TUNNEL).status_code == 403  # 로그인 없음
        assert c.get("/api/project-status?scope=team", headers=KIM_H).status_code == 400
        assert not engine.bb.project_exists("synth-none")


def test_resolved_long_ago_is_not_recent(settings):
    engine = make_engine(settings)
    seed(engine)
    later = datetime.now(timezone.utc) + timedelta(days=ps.RESOLVED_WINDOW_DAYS + 1)
    st = ps.status_for(engine, A_PID, ps.viewer_for_email(engine, KIM), now=later)
    assert st["bottlenecks"]["resolved_recent"] == 0 and st["bottlenecks"]["open"] == 2


def test_slack_app_home_uses_the_same_count(settings):
    engine, adapter, slack = setup_adapter(settings)
    pid = engine.bb.get_slack_thread(CHANNEL, "1796976100.000100", "[합성] 스레드 과제")
    engine.ops.log_activity(slack_user_id=BOB, project_id=pid, summary="가상 참여")
    engine.bottlenecks.create(project_id=pid, title="[합성] 스레드 병목 1")
    engine.bottlenecks.create(project_id=pid, title="[합성] 스레드 병목 2")
    done = engine.bottlenecks.create(project_id=pid, title="[합성] 해소된 병목")
    engine.bottlenecks.resolve(done["id"])
    asyncio.run(adapter.assistant.home(slack, BOB))
    blocks = slack.views_publish.await_args.kwargs["view"]["blocks"]
    text = "\n".join(b.get("text", {}).get("text", "") for b in blocks if b.get("type") == "section")
    bob = ps.viewer_for_email(engine, "bob@example.test", via="slack")
    n = ps.status_for(engine, pid, bob)["bottlenecks"]["open"]
    assert n == 2
    line = next(x for x in text.splitlines() if "[합성] 스레드 과제" in x)
    assert line.endswith(f"미해결 병목 {n}건")  # 해소된 병목은 세지 않는다
