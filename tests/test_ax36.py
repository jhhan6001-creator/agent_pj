from .conftest import make_engine
from .test_v33_copilot_desk import _ctx, KIM, LEE
from core.copilot import Copilot


def test_resume_is_private_and_revocable(settings):
    engine = make_engine(settings)
    save = engine.work_profiles.remember
    save(KIM, {"a"}, {}, "a", "앞으로 표로 작성")
    assert save(LEE, {"a"}, {})["focus"] == []
    state = save(KIM, {"a"}, {}, message="이번만 상세히")
    assert state["preferences"] == {"format": "표로"}
    assert state["focus"][0]["project_id"] == "a"
    assert save(KIM, set(), {})["focus"] == []
    save(KIM, set(), {}, message="내 업무 기억 초기화")
    assert not save(KIM, set(), {})["preferences"]


def test_live_activity_and_revocation(settings):
    engine = make_engine(settings)
    cp = Copilot(engine)
    cp.personal_context(_ctx(), {})
    engine.ops.log_activity(actor_email=KIM, project_id="p_a", summary="측정")
    assert cp.personal_context(_ctx(), {})["recent_work"]["activities"][0]["summary"] == "측정"
    assert not cp.personal_context(_ctx(visible=lambda _: False), {})["recent_work"].get("activities")


def test_ask_before_resuming_two_projects(settings):
    import asyncio
    engine = make_engine(settings)
    for pid in ("a", "b"):
        engine.work_profiles.remember(KIM, {"a", "b"}, {}, pid, "질문")
    ctx = _ctx(projects=[{"project_id": pid, "project_name": pid} for pid in ("a", "b")])

    async def events():
        return [e async for e in Copilot(engine).chat(ctx, "어제 하던 거 마저 하자")]

    choices = next(e["data"]["options"] for e in asyncio.run(events()) if e["event"] == "client_action")
    assert len(choices) == 2


def test_job_result_link_is_local():
    from core.background_jobs import BackgroundJobs
    jobs = BackgroundJobs()
    for link in ("/static/workspace/a/out.pptx", "https://example.org/"):
        jid = jobs.start(owner=KIM, project_id="a", title="PPT")["job_id"]
        done = jobs.finish(jid, ok=True, result_url=link)
        assert ("result_url" in done) == link.startswith("/static/workspace/")
