"""학술·문헌 서브에이전트: 물리·생물 기전, 정량 파라미터(주파수·출력·온도·효능), 한계점."""
from __future__ import annotations

import asyncio

from .common import MAX_RESULTS, Source, SubContext, extract_claims, pubmed_sources, safe, web_sources

NAME = "sub_literature"
LABEL = "학술·문헌"
ROLE = ("담당: 학술·문헌 (PubMed, IEEE, arXiv, Google Scholar). 물리·생물 기전, 정량 파라미터(주파수·출력·온도·효능), "
        "연구의 한계점을 뽑는다.")


async def gather_sources(ctx: SubContext) -> list[Source]:
    if ctx.tools is None or not ctx.settings.web_research:
        return []
    q_pub = ctx.plan.pubmed_query or ctx.instruction[:80]
    q_lit = ctx.plan.literature_query
    pub, lit = await asyncio.gather(
        safe(ctx.tools.search_pubmed_papers(q_pub, MAX_RESULTS), "pubmed"),
        safe(ctx.tools.search_web_market(q_lit + " IEEE OR arXiv OR journal", MAX_RESULTS), "literature-web")
        if q_lit else asyncio.sleep(0, result=[]))
    return pubmed_sources(pub, "L") + web_sources(lit, f"L{len(pub)}_", kind="literature")


async def run(ctx: SubContext) -> tuple[list, list[str], list[Source]]:
    sources = await gather_sources(ctx)
    claims, gaps = await extract_claims(ctx, NAME, ROLE, sources)
    return claims, gaps, sources
