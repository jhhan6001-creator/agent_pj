"""부품·기술 서브에이전트: IC 데이터시트, App Note, 레퍼런스 회로, 소자·소재 물성 + 사내 RAG 과거 실험/실패 이력."""
from __future__ import annotations

import asyncio

from .common import MAX_RESULTS, Source, SubContext, extract_claims, no_query, outside_query, rag_sources, safe, web_sources

NAME = "sub_tech_part"
LABEL = "부품·기술"
ROLE = ("담당: 부품·기술. 핵심 IC·소자 데이터시트, 제조사 App Note, 레퍼런스 회로, 소재 물성표, "
        "사내 지식창고(internal_rag)의 과거 실험·실패 이력을 교차 조회해 설계에 바로 쓸 수치와 주의점을 뽑는다.")


async def gather_sources(ctx: SubContext) -> tuple[list[Source], list[str]]:
    q = outside_query(ctx.plan, "part_query")
    web_on = ctx.tools is not None and ctx.settings.web_research
    web_coro = (safe(ctx.tools.search_web_market(q + " datasheet application note", MAX_RESULTS), "part")
                if web_on and q else asyncio.sleep(0, result=[]))
    rag_coro = (safe(ctx.knowledge(f"{q} {ctx.instruction[:200]}".strip(), ctx.project.project_id), "rag")
                if ctx.knowledge is not None else asyncio.sleep(0, result=[]))
    web, rag = await asyncio.gather(web_coro, rag_coro)
    return (web_sources(web, "T", kind="part") + rag_sources(rag, "K"),
            [no_query("부품 · 데이터시트")] if web_on and not q else [])


async def run(ctx: SubContext) -> tuple[list, list[str], list[Source]]:
    sources, notices = await gather_sources(ctx)
    claims, gaps = await extract_claims(ctx, NAME, ROLE, sources)
    return claims, notices + gaps, sources
