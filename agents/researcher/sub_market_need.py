"""배경·시장 서브에이전트: 과제 필요성(Why Now), 기존 기술 페인포인트, 경쟁사 공개 스펙, 미충족 수요."""
from __future__ import annotations

from .common import MAX_RESULTS, Source, SubContext, extract_claims, safe, web_sources

NAME = "sub_market_need"
LABEL = "배경·시장"
ROLE = ("담당: 배경·시장. 과제 필요성(Why Now), 기존 기술의 페인포인트, 경쟁사 공개 스펙 벤치마크, "
        "임상/사용자 미충족 수요를 뽑는다.")


async def gather_sources(ctx: SubContext) -> list[Source]:
    if ctx.tools is None or not ctx.settings.web_research:
        return []
    items = await safe(ctx.tools.search_web_market(ctx.plan.market_query or ctx.instruction[:80], MAX_RESULTS), "market")
    return web_sources(items, "M")


async def run(ctx: SubContext) -> tuple[list, list[str], list[Source]]:
    sources = await gather_sources(ctx)
    claims, gaps = await extract_claims(ctx, NAME, ROLE, sources)
    return claims, gaps, sources
