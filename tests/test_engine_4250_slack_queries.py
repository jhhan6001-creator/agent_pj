"""Engine 4.25.0 (ADR 082): Slack 기술 제안의 문헌 · 특허 검색이 대화 글을 밖으로 보내지 않는다. 대화는 모두 합성 자료다."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from adapters import slack_spark
from adapters.slack_spark import SlackSpark
from core.public_sources import public_query
from core.schemas import SearchQueriesLLM

THREAD = [{"user_id": "U0AAAA1111", "text": "합성고객 A사 시제품 Moonbeam 표면온도 42.7도, 승인 전이라 비공개"},
          {"user_id": "U0BBBB2222", "text": "RF 콜라겐 문헌 더 찾자 kim@example.com https://example.com/x"}]


class Tools:
    def __init__(self, fail: str = ""):
        self.sent: list[tuple[str, str]] = []
        self.fail = fail

    async def _one(self, kind: str, query: str) -> list[dict]:
        self.sent.append((kind, query))
        if self.fail == kind:
            raise RuntimeError("응답 없음")
        return [{"title": f"{kind} 결과"}]

    async def search_pubmed_papers(self, query, n):
        return await self._one("pubmed", query)

    async def search_patents(self, query, n):
        return await self._one("patent", query)


class LLM:
    def __init__(self, pubmed="", patent="", error=None, delay=0.0):
        self.plan = SearchQueriesLLM(market_query="", pubmed_query=pubmed, patent_query=patent)
        self.error, self.delay, self.calls = error, delay, 0

    async def fast_structured(self, system, user, schema):
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.plan, {"provider": "gemini", "model": "x"}


def spark(llm, tools, *, rows=THREAD, budget=""):
    used: list[dict] = []
    seen: list[str] = []

    async def knowledge(query, project_id):
        seen.append(query)
        return [{"title": "사내 자료"}]

    engine = SimpleNamespace(
        llm=llm, mcp=tools, _search_knowledge=knowledge, telemetry=SimpleNamespace(rules_prompt=lambda _: ""),
        quick=SimpleNamespace(budget_reason=lambda: budget, record_usage=lambda u, **kw: used.append(kw)),
        ax=SimpleNamespace(slack_messages=lambda c, t: rows, similar_golden_cases=lambda q, k: []),
        ops=SimpleNamespace(private_projects=lambda: set(), list_users=lambda: [
            {"display_name": "Chulsoo Kim", "email": "chulsoo.kim@example.com"}]))
    s = SlackSpark(SimpleNamespace(engine=engine))
    s.used, s.seen = used, seen
    return s


def test_public_query_keeps_general_words_only():
    assert public_query("RF skin collagen 42.7°C 13.56 MHz 1064nm kim@example.com https://a.b/c <@U0AAAA1111> U0AAAA1111 콜라겐") == \
        "RF skin collagen"
    assert public_query("DERMATOLOGY COLLAGEN 3D electrode Easytem Chulsoo", ["Chulsoo"]) == "DERMATOLOGY COLLAGEN 3D electrode"
    assert public_query("표면온도가 42.7도였다") == ""
    assert len(public_query(" ".join(f"word{chr(97 + i)}" for i in range(20))).split()) == 8


async def test_only_short_queries_leave():
    tools = Tools()
    s = spark(LLM("radiofrequency skin collagen 42.7 Chulsoo", "radiofrequency electrode temperature feedback"), tools)
    text = await s.context("C1:1.0", "", research=True, email="a@example.com")
    assert sorted(tools.sent) == [("patent", "radiofrequency electrode temperature feedback"), ("pubmed", "radiofrequency skin collagen")]
    assert "pubmed 결과" in text and "patent 결과" in text and "사내 자료" in text
    assert "PubMed 「radiofrequency skin collagen」 1건" in text
    assert "비공개" in s.seen[0]                      # 사내 지식창고 조회는 종전대로 대화 글을 쓴다
    assert s.used and s.used[0]["email"] == "a@example.com"


@pytest.mark.parametrize("llm, budget, why", [
    (LLM(error=RuntimeError("x")), "", "검색어를 만들지 못해"),
    (LLM("표면온도 42.7도 합성고객", ""), "", "기술 주제를 고르지 못해"),
    (LLM("radiofrequency skin", "electrode"), "quick_limit", "하루 한도 또는 키"),
])
async def test_no_query_means_no_search(llm, budget, why):
    tools = Tools()
    text = await spark(llm, tools, budget=budget).context("C1:1.0", "", research=True)
    assert tools.sent == [] and why in text and "사내 자료" in text
    assert llm.calls == (0 if budget else 1)


async def test_slow_query_and_one_source_down(monkeypatch):
    monkeypatch.setattr(slack_spark, "QUERY_TIMEOUT_S", 0.01)
    tools = Tools()
    text = await spark(LLM("radiofrequency skin", "electrode", delay=1), tools).context("C1:1.0", "", research=True)
    assert tools.sent == [] and "검색어를 만들지 못해" in text
    text = await spark(LLM("radiofrequency skin", "electrode"), Tools(fail="pubmed")).context("C1:1.0", "", research=True)
    assert "PubMed 「radiofrequency skin」 응답 없음" in text and "patent 결과" in text


async def test_late_search_keeps_finished_results(monkeypatch):
    monkeypatch.setattr(slack_spark, "CONTEXT_TIMEOUT_S", 0.05)
    text = await spark(LLM("radiofrequency skin", "electrode", delay=1), Tools()).context("C1:1.0", "", research=True)
    assert "사내 자료" in text and "마치지 못했다" in text


async def test_without_research_or_thread_nothing_leaves():
    tools, llm = Tools(), LLM("radiofrequency skin", "electrode")
    assert "external_search" not in await spark(llm, tools).context("C1:1.0", "질문")
    text = await spark(llm, tools, rows=[]).context("", "", research=True)
    assert "비교할 팀 스레드가 없어" in text and tools.sent == [] and llm.calls == 0
