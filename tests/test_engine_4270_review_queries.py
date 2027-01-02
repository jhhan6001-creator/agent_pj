"""Engine 4.27.0 · 회로 · 기구 · 펌웨어 산출물 검토가 웹 검색에 보내는 글. 합성 자료만 쓴다."""
from __future__ import annotations

import pytest

from agents.registry import agent_actor
from core.blackboard import Blackboard
from core.llm_clients import MockLLMClient
from core.reviewer import Reviewer, review_search_query
from core.schemas import Artifact, PoCCharter, SummaryCard
from .conftest import make_engine

HEADLINE = "Moonbeam-X2 핸드피스 buck converter 효율 91.4% 달성"
FINDINGS = ["GaN half-bridge 구동, 홍길동 측정 42.7W (hong@example.com)", "보드 EZ-B210 rev3 에서 RF 출력 13.56MHz 안정"]
SAFE = "buck converter GaN half-bridge RF circuit design"


def test_only_general_words_are_kept():
    assert review_search_query("hw_eng", [HEADLINE, *FINDINGS], ["Moonbeam 핸드피스", "RF 과제 B210"]) == SAFE


def test_no_english_words_means_no_query():
    assert review_search_query("me_eng", ["방수 등급 확보와 벽두께 1.8mm 확정", "낙하 시험 3회 통과"], ["비공개 과제"]) == ""
    assert review_search_query("fw_eng", ["Moonbeam 42.7W"], ["Project Moonbeam"]) == ""
    assert review_search_query("me_eng", ["Silicone gasket 압축률 18%"], [""]) == "Silicone gasket mechanical design"


def _artifact(bb: Blackboard, agent: str, headline: str, findings: list[str]) -> Artifact:
    aid = bb.new_artifact_id("p_rev", "hw", 1)
    art = Artifact(artifact_id=aid, project_id="p_rev", artifact_type="hw", version=1, author=agent_actor(agent),
                   author_model="claude:mock", status="draft", summary=SummaryCard(headline=headline, key_findings=findings),
                   content_path=str(bb.artifacts_dir("p_rev") / f"{aid}.md"))
    bb.save_artifact(art, content="합성 회로 본문 " * 40)
    return art


@pytest.mark.parametrize("names_fail", [False, True])
async def test_review_sends_only_the_safe_query(settings, blackboard, names_fail):
    sent: list[str] = []

    async def search(q: str) -> list[dict]:
        sent.append(q)
        return []

    def names(_pid: str) -> list[str]:
        if names_fail:
            raise RuntimeError("synthetic")
        return ["Moonbeam", "B210"]

    reviewer = Reviewer(settings, MockLLMClient(), blackboard)
    reviewer.search_fn, reviewer.names_fn = search, names
    res, _ = await reviewer.review(_artifact(blackboard, "hw_eng", HEADLINE, FINDINGS), PoCCharter(), require_llm=True)
    assert res.decision in ("PASS", "REJECT")
    if names_fail:      # 뺄 이름을 모르면 보내지 않고 검토는 계속한다
        assert sent == []
        return
    assert len(sent) == 1
    for private in ("Moonbeam", "X2", "91.4", "42.7", "13.56", "B210", "hong", "홍길동", "핸드피스"):
        assert private not in sent[0]
    await reviewer.review(_artifact(blackboard, "hw_eng", "방열 구조 확정", ["온도 41도 이하"]), PoCCharter(), require_llm=True)
    assert len(sent) == 1


def test_engine_supplies_brief_title_and_code(settings):
    engine = make_engine(settings)
    engine.bb.get_project("p_rev", "이름")
    assert engine._project_names("p_rev") == ["", ""]
    with engine.bb._lock:
        engine.bb._conn.execute("UPDATE projects SET brief_json = ?, project_code = ? WHERE project_id = ?",
                                ('{"title": "Moonbeam 기기"}', "MB-01", "p_rev"))
        engine.bb._conn.commit()
    assert engine._project_names("p_rev") == ["Moonbeam 기기", "MB-01"]
