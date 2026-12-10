"""특허·규제 서브에이전트: 선행특허 청구항 핵심·회피 포인트, 미용기기 vs 의료기기 경계 리스크."""
from __future__ import annotations

import asyncio

from .common import MAX_RESULTS, Source, SubContext, extract_claims, patent_sources, safe, web_sources

NAME = "sub_patent_reg"
LABEL = "특허·규제"
ROLE = ("담당: 특허·규제 (KIPRIS/Google Patents, 식약처/FDA). 선행특허 청구항의 핵심과 회피 설계 포인트, "
        "미용기기 vs 의료기기 경계 리스크를 뽑는다.")


async def gather_sources(ctx: SubContext) -> list[Source]:
    if ctx.tools is None or not ctx.settings.web_research:
        return []
    pat, reg = await asyncio.gather(
        safe(ctx.tools.search_patents(ctx.plan.patent_query or ctx.instruction[:80], MAX_RESULTS), "patent"),
        safe(ctx.tools.search_web_market(ctx.plan.regulatory_query + " 식약처 OR FDA", 3), "regulatory")
        if ctx.plan.regulatory_query else asyncio.sleep(0, result=[]))
    return patent_sources(pat, "P") + web_sources(reg, "R", kind="regulatory")


async def run(ctx: SubContext) -> tuple[list, list[str], list[Source]]:
    sources = await gather_sources(ctx)
    claims, gaps = await extract_claims(ctx, NAME, ROLE, sources)
    return claims, gaps, sources
