import pytest

from core.families import family
from core.llm_clients import LLMClient, MockLLMClient, requester_scope
from core.refine_loop import Refinement, history, patched, reserve
from core.reviewer import Reviewer
from core.schemas import (Actor, Artifact, SubTask, SummaryCard, PoCCharter, CritiqueLLM, ResponsesLLM,
                          RulingsLLM, PatchOp, AgentOutputLLM)
from core.verifiers import VerifyContext, VerifyResult, Finding
from core.verifiers.rules import missing


@pytest.fixture
def art(blackboard):
    artifact = Artifact(artifact_id="a", project_id="p", artifact_type="hw",
                        author=Actor(id="agent_hw_eng", name="김작성", role="hw"),
                        author_model="connect:codex", content_path=str(blackboard.workspace_dir / "a.md"),
                        summary=SummaryCard(headline="회로", key_findings=["정전류"], key_metrics={"mA": 10}))
    return blackboard.save_artifact(artifact, "가나다" * 100)


@pytest.fixture
def loop(settings, blackboard):
    settings.refine_loop = "on"
    task = SubTask(task_id="t1", agent_id="hw_eng", instruction="LED 설계")
    return Refinement(Reviewer(settings, MockLLMClient(), blackboard), task, "run1")


def test_roles(art, loop):
    assert art.author_runtime == "connect" and art.author_provider == "openai"
    assert family("hosted:gemini") == "gemini" and family("hosted:codex") == "openai"
    assert loop.reviewer.reviewer_provider("connect:codex", "fw_eng") == "claude"
    assert loop.reviewer.reviewer_provider("connect:claude", "hw_eng") == "openai"
    assert loop.reviewer.reviewer_provider("connect:agy", "researcher") == "claude"
    assert "파장" in missing("LED 광 조사")


async def test_worker_family(settings):
    llm = LLMClient(settings)

    async def worker(email, prompt, *, family, team_ok):
        assert family == "gemini" and team_ok
        return "text", "codex"

    llm.connect_run = worker
    with requester_scope("me@test"):
        _, u = await llm.generate_text("gemini", "m", "system", "q")
    assert u["fallback_from"] == "gemini"


async def test_personal_only(art, loop):
    loop.settings.review_route = "personal"
    class Run:
        def available_families(self, _):
            return {"openai"}
    loop.reviewer.llm.connect_run = Run()
    with requester_scope("a@example.com"):
        await loop.reviewer.review(art, PoCCharter(), require_llm=True)
    assert art.same_family_review


async def test_blocker_no_critic_and_two_strike(art, loop):
    loop.bb.save_artifact(art, "short")
    for idx, expected in enumerate(["REJECT", "ESCALATE"]):
        _, _, review, extra = await loop.review(art, PoCCharter(), [], {}, idx)
        assert review.decision == expected and not extra
    assert loop.stop == "two_strike"
    assert history(loop.bb, art, "local", 30)["used"] == 2
    assert not reserve(loop.bb, "local", 2)


@pytest.mark.parametrize("reason", ["no_progress", "budget", "max_rounds"])
async def test_limits(art, loop, reason, monkeypatch):
    if reason == "budget":
        loop.settings.refine_budget_s = 0
    if reason == "max_rounds":
        loop.settings.refine_max_rounds = 1
    for idx in range(2):
        f = Finding("mock", str(idx), "blocker", "R", f"값 {idx}")
        monkeypatch.setattr("core.refine_loop.run_all", lambda ctx: [VerifyResult("mock", "fail", [f])])
        await loop.review(art, PoCCharter(), [], {}, idx)
        if loop.stop:
            break
    assert loop.stop == reason


@pytest.mark.parametrize("category,ref,expected", [
    ("grounding", "", "converged"), ("grounding", "mA", "converged"),
    ("safety_physics", "mA", "needs_human"),
])
async def test_evidence_and_judgment(art, loop, category, ref, expected):
    judges = []

    async def generated(provider, model, system, prompt, schema, **kwargs):
        u = {"provider": provider, "model": model}
        if schema == CritiqueLLM:
            return schema(issues=[dict(issue_id="fake", severity="critical", category=category,
                                       target="current", claim="김작성 Claude 오류", fix="수정",
                                       evidence={"kind": "ir" if ref else "none", "ref": ref})]), u
        if schema == ResponsesLLM:
            return schema(responses=[dict(issue_id="I1", action="rebut", rebuttal="전류 검산 완료")]), u
        assert schema == RulingsLLM
        assert "김작성" not in prompt and "claude" not in prompt.lower()
        judges.append(provider)
        return schema(rulings=[dict(issue_id="I1", ruling="dismiss", reason="일치")]), u

    loop.reviewer.llm.generate_structured = generated
    await loop.review(art, PoCCharter(), [], {}, 0)
    assert loop.stop == expected
    assert loop.issues[0].severity == ("critical" if ref else "minor")
    assert judges == (["gemini"] if category == "grounding" and ref else [])
    assert art.verification["estimate"]


def test_typed_patch():
    output = AgentOutputLLM(report_markdown="old", summary={"headline": "h", "key_findings": ["a"]})
    updated = patched(output, [PatchOp(op="replace", path="/summary/key_findings/0", value="b")])
    assert updated.summary.key_findings == ["b"] and output.summary.key_findings == ["a"]
    with pytest.raises(ValueError):
        patched(output, [PatchOp(op="replace", path="/verification", value="pass")])


async def test_shadow(art, loop):
    loop.shadow = True
    _, _, _, extra = await loop.review(art, PoCCharter(), [], {}, 0)
    assert not extra and not art.assumptions
    assert history(loop.bb, art, "local", 30)["used"] == 0


async def test_engine_on(settings):
    from core.engine import Engine
    settings.refine_loop = "on"
    engine = Engine(settings, llm=MockLLMClient())
    result = await engine._run_task("p", SubTask(task_id="t", agent_id="planner", instruction="초안"),
                                    {}, [], None)
    assert result.status == "ok", result.error
    assert history(engine.bb, result.artifact, "local", 30)["rounds"][0]["stop_reason"] == "converged"


async def test_independent_drafts(settings):
    from core.engine import Engine
    settings.refine_loop = "on"
    settings.refine_dual_draft = "high_risk"
    engine = Engine(settings, llm=MockLLMClient())
    result = await engine._run_task("p", SubTask(task_id="t", agent_id="planner", instruction="꼼꼼히 초안"),
                                    {}, [], None)
    assert result.status == "ok", result.error
    artifacts = engine.bb.list_artifacts("p")
    assert len(artifacts) == 2
    assert artifacts[0].author_provider != artifacts[1].author_provider
    assert {a.status for a in artifacts} == {"verified", "rejected"}


async def test_engine_off_has_no_observations(settings):
    from core.engine import Engine
    settings.refine_loop = "off"
    engine = Engine(settings, llm=MockLLMClient())
    result = await engine._run_task("p", SubTask(task_id="t", agent_id="planner", instruction="초안"),
                                    {}, [], None)
    assert result.status == "ok", result.error
    assert history(engine.bb, result.artifact, "local", 30)["rounds"] == []
