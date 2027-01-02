"""학술·문헌 서브에이전트: 물리·생물 기전, 정량 파라미터(주파수·출력·온도·효능), 한계점."""
from __future__ import annotations

import asyncio

from .common import MAX_RESULTS, Source, SubContext, extract_claims, merge_sources, no_query, outside_query, pubmed_sources, safe, safe_found, web_sources

NAME = "sub_literature"
LABEL = "학술·문헌"
ROLE = ("담당: 학술·문헌 (PubMed, Crossref, Europe PMC, arXiv, 학술 웹). 물리·생물 기전, 정량 파라미터(주파수·출력·온도·효능), "
        "연구의 한계점을 뽑는다. 초록이 없는 자료는 제목이 말하는 것까지만 쓰고, 심사 전 논문은 그렇다고 적는다.")


async def gather_sources(ctx: SubContext) -> tuple[list[Source], list[str]]:
    if ctx.tools is None or not ctx.settings.web_research:
        return [], []
    q_pub, q_lit = outside_query(ctx.plan, "pubmed_query"), ctx.plan.literature_query.strip()
    q_papers = outside_query(ctx.plan, "literature_query")
    if not (q_pub or q_papers):
        return [], [no_query("논문")]
    pub, (papers, notices), lit = await asyncio.gather(
        safe(ctx.tools.search_pubmed_papers(q_pub, MAX_RESULTS), "pubmed") if q_pub else asyncio.sleep(0, result=[]),
        safe_found(ctx.tools.search_papers(q_papers, MAX_RESULTS + 1), "공학 논문(Crossref · Europe PMC · arXiv)")
        if q_papers else asyncio.sleep(0, result=([], [])),
        safe(ctx.tools.search_web_market(q_lit + " IEEE OR arXiv OR journal", MAX_RESULTS), "literature-web")
        if q_lit else asyncio.sleep(0, result=[]))
    return merge_sources(pubmed_sources(pub, "L"), pubmed_sources(papers, "LP"),
                         web_sources(lit, f"L{len(pub)}_", kind="literature")), notices


async def run(ctx: SubContext) -> tuple[list, list[str], list[Source]]:
    sources, notices = await gather_sources(ctx)
    claims, gaps = await extract_claims(ctx, NAME, ROLE, sources)
    return claims, notices + gaps, sources
