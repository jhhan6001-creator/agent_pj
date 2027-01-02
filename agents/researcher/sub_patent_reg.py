"""특허·규제 서브에이전트: 선행특허 청구항 핵심·회피 포인트, 미용기기 vs 의료기기 경계 리스크."""
from __future__ import annotations

import asyncio

from .common import MAX_RESULTS, Source, SubContext, extract_claims, fda_sources, merge_sources, no_query, outside_query, patent_sources, safe, safe_found, web_sources

NAME = "sub_patent_reg"
LABEL = "특허·규제"
ROLE = ("담당: 특허·규제 (KIPRIS/Google Patents, 식약처/FDA 공개 자료). 선행특허 청구항의 핵심과 회피 설계 포인트, "
        "미용기기 vs 의료기기 경계 리스크를 뽑는다. FDA 이상사례는 신고 건수로만 쓰고 발생률 · 제품 비교로 바꿔 말하지 않는다. "
        "FDA 분류는 미국 기준이므로 국내(식약처) 분류로 옮겨 말하지 않는다.")


async def gather_sources(ctx: SubContext) -> tuple[list[Source], list[str]]:
    if ctx.tools is None or not ctx.settings.web_research:
        return [], []
    q_pat = outside_query(ctx.plan, "patent_query")
    pat, reg, (fda, notices) = await asyncio.gather(
        safe(ctx.tools.search_patents(q_pat, MAX_RESULTS), "patent") if q_pat else asyncio.sleep(0, result=[]),
        safe(ctx.tools.search_web_market(ctx.plan.regulatory_query + " 식약처 OR FDA", 3), "regulatory")
        if ctx.plan.regulatory_query else asyncio.sleep(0, result=[]),
        safe_found(ctx.tools.search_fda_devices(ctx.plan.fda_query, 8), "미국 FDA 공개 자료")
        if ctx.plan.fda_query.strip() else asyncio.sleep(0, result=([], [])))
    return merge_sources(patent_sources(pat, "P"), web_sources(reg, "R", kind="regulatory"), fda_sources(fda, "F")), \
        notices + ([] if q_pat else [no_query("선행 특허")])


async def run(ctx: SubContext) -> tuple[list, list[str], list[Source]]:
    sources, notices = await gather_sources(ctx)
    claims, gaps = await extract_claims(ctx, NAME, ROLE, sources)
    return claims, notices + gaps, sources
