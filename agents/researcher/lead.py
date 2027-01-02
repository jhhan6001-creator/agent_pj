"""Lead Researcher (명세서 v0.7 3.1).

1. 과제 개요서 + track_type 을 보고 핵심 리서치 질문(RQ 3~5개)과 서브에이전트별 검색어를 만든다.
2. 트랙에 필요한 서브에이전트만 asyncio.gather 로 병렬 실행한다.
3. sub_verifier 로 출처 실존·수치 일치를 점검하고 Grade A/B/C 를 붙인다.
4. 검증된 근거만으로 「필요성·배경·문헌근거 리포트」를 쓰고 Evidence Matrix 를 붙인다.

반려 후 재작성 때는 1~3 결과를 재사용하고 4만 다시 한다 (비용 절약).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from core.schemas import AgentOutputLLM
from core.schemas_v07 import ResearchPlanLLM
from core.tracks import get_track

from . import sub_literature, sub_market_need, sub_patent_reg, sub_tech_part, sub_verifier
from .common import Source, SubContext

log = logging.getLogger("rdax.researcher")

SUB_AGENTS = {m.NAME: m for m in (sub_literature, sub_patent_reg, sub_market_need, sub_tech_part)}

PLAN_PROMPT = """\
너는 뷰티디바이스 선행연구팀의 Lead Researcher 다. 과제 개요서와 지시를 읽고
과제의 필요성 · 배경 · 문헌적 근거를 확보하기 위한 핵심 리서치 질문(RQ) 3~5개와 서브에이전트별 검색어를 만든다.
- RQ 는 '무엇을 확인하면 과제의 필요성과 실현 가능성이 입증되는가' 관점으로, 정량 파라미터를 묻는 질문을 1개 이상 포함한다.
- 검색어는 짧게. PubMed/논문/FDA/특허/데이터시트 검색어는 영어로.
- 검색어는 외부 서비스로 나간다. 과제 이름 · 회사와 고객 이름 · 내부 코드 · 미공개 수치를 넣지 않는다."""

SYNTH_ADDENDUM = """

[Lead Researcher 종합 규칙 — v0.7]
- <evidence_matrix> 의 검증된 근거(E번호)만 근거로 쓴다. 문장마다 (E3) 처럼 근거 번호를 단다.
- 보고서 구성: 1) 과제 필요성(Why Now) 2) 배경·기존 기술 한계 3) RQ 별 문헌 근거 요약(정량 값 포함)
  4) 특허·규제 경계 5) 부품·기술 시사점 6) 근거 공백과 추가 조사 계획.
- C등급 근거만으로 결론을 내리지 않는다. 근거가 없는 내용은 [추정] 또는 [근거 없음] 으로 표시한다.
- Evidence Matrix 표는 시스템이 보고서 끝에 자동으로 붙이므로 본문에 다시 그리지 않는다."""


def merge_usage(usages: list[dict[str, Any]], main: dict[str, Any]) -> dict[str, Any]:
    out = dict(main)
    out["input_tokens"] = sum(int(u.get("input_tokens", 0) or 0) for u in usages)
    out["output_tokens"] = sum(int(u.get("output_tokens", 0) or 0) for u in usages)
    out["llm_calls"] = len(usages)
    fb = next((u.get("fallback_from") for u in usages if u.get("fallback_from")), None)
    if fb:
        out["fallback_from"] = fb
    return out


class LeadResearcher:
    def __init__(self, runner: Any):
        self.runner = runner  # agents.registry.AgentRunner
        self._cache: dict[tuple[str, str], dict[str, Any]] = {}

    @property
    def settings(self) -> Any:
        return self.runner.settings

    def _meta(self, project_id: str) -> dict[str, Any]:
        fn = getattr(self.runner, "meta_fn", None)
        if fn is None:
            return {"track_type": "integrated_poc", "brief": {}}
        try:
            return fn(project_id) or {}
        except Exception:  # noqa: BLE001
            return {"track_type": "integrated_poc", "brief": {}}

    def _hints(self, track_type: str) -> list[str]:
        fn = getattr(self.runner, "tuning_fn", None)
        if fn is None:
            return []
        try:
            t = fn() or {}
        except Exception:  # noqa: BLE001
            return []
        hints = t.get("research_hints") or {}
        return list(hints.get(track_type, [])) + list(hints.get("*", []))

    async def collect(self, project: Any, instruction: str, provider: str, model: str) -> dict[str, Any]:
        """RQ 계획 → 서브에이전트 병렬 실행 → 검증. 결과는 (과제, 지시) 단위로 캐시."""
        key = (project.project_id, instruction)
        if key in self._cache:
            return self._cache[key]
        meta = self._meta(project.project_id)
        track = get_track(meta.get("track_type"))
        brief = meta.get("brief") or {}
        brief_text = ""
        if brief:
            from core.intake_brief import brief_markdown

            brief_text = brief_markdown(brief)
        hints = self._hints(track.track_type)
        plan_user = (f"<project name=\"{project.project_name}\" track=\"{track.track_type}\" track_name=\"{track.name}\" />\n"
                     "<poc_charter>\n" + project.charter.model_dump_json() + "\n</poc_charter>\n"
                     + (f"<brief>\n{brief_text[:4000]}\n</brief>\n" if brief_text else "")
                     + ("<required_queries>\n팀장이 승인한 필수 검색 기준이다. 검색어와 RQ 에 반영하라.\n"
                        + "\n".join(f"- {h}" for h in hints) + "\n</required_queries>\n" if hints else "")
                     + f"<instruction>\n{instruction}\n</instruction>")
        llm = self.runner.llm
        plan, u_plan = await llm.generate_structured(provider, model, PLAN_PROMPT, plan_user, ResearchPlanLLM)
        plan.questions = [q for q in plan.questions if q.strip()][:5] or [instruction[:120]]
        ctx_usage: list[dict[str, Any]] = [u_plan]
        names = [n for n in track.sub_agents if n in SUB_AGENTS]

        async def one(name: str) -> tuple[str, list, list[str], list[Source]]:
            ctx = SubContext(self.settings, llm, provider, model, self.runner.tools, self.runner.knowledge, project,
                             plan, track.track_type, instruction, brief_text)
            try:
                claims, gaps, sources = await SUB_AGENTS[name].run(ctx)
            except Exception as exc:  # noqa: BLE001  서브에이전트 하나가 실패해도 나머지로 진행
                log.warning("서브에이전트 %s 실패: %s", name, exc)
                claims, gaps, sources = [], [f"{name}: 실행 실패 ({exc})"], []
            ctx_usage.extend(ctx.usage)
            return name, claims, gaps, sources

        results = await asyncio.gather(*[one(n) for n in names])
        pool: list[Source] = []
        claims: list[tuple[str, Any]] = []
        gaps: list[str] = []
        per_agent: dict[str, dict[str, int]] = {}
        for name, cl, gp, src in results:
            pool += src
            claims += [(name, c) for c in cl]
            gaps += gp
            per_agent[name] = {"sources": len(src), "claims": len(cl)}
        rows = sub_verifier.verify(claims, pool)
        data = {"plan": plan, "rows": rows, "gaps": gaps, "usage": ctx_usage, "sub_agents": names,
                "per_agent": per_agent, "track": track.track_type}
        self._cache[key] = data
        return data

    @staticmethod
    def matrix_block(rows: list[dict[str, Any]], questions: list[str]) -> str:
        ok = [r for r in rows if r.get("verified_by_sub_verifier")]
        order = {"A": 0, "B": 1, "C": 2}
        ok.sort(key=lambda r: (order.get(r["evidence_grade"], 3), r["rq_topic"]))
        lines = [f"- E{i} [{r['evidence_grade']}등급] ({r['source_type']}: {r['source_ref']}) RQ: {r['rq_topic']} — "
                 f"{r['claim_summary']}" + (f" | 정량: {r['quantitative_data']}" if r['quantitative_data'] else "")
                 for i, r in enumerate(ok, 1)]
        return ("<research_questions>\n" + "\n".join(f"- {q}" for q in questions) + "\n</research_questions>\n\n"
                "<evidence_matrix>\n" + ("\n".join(lines) or "(검증을 통과한 근거 없음 — 근거 공백을 솔직히 적어라)")
                + "\n</evidence_matrix>")

    def shared_rows(self, project_id: str) -> list[dict[str, Any]]:
        fn = getattr(self.runner, "shared_evidence_fn", None)
        if fn is None:
            return []
        try:
            return list(fn(project_id) or [])[:20]
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def shared_block(rows: list[dict[str, Any]]) -> str:
        lines = [f"- S{i} ({r.get('source_title') or r.get('source_ref')}) {r.get('claim_summary', '')[:200]}"
                 + (f" | 정량: {r['quantitative_data']}" if r.get("quantitative_data") else "")
                 for i, r in enumerate(rows, 1)]
        return ("<team_shared_data>\n팀원이 공유한 측정·자료다. 미검증이므로 인용하면 (S2) 처럼 번호를 달고 [팀 공유] 로 표시하라.\n"
                + "\n".join(lines) + "\n</team_shared_data>")

    async def produce(self, project: Any, instruction: str, input_artifacts: list[Any],
                      fix_instructions: Optional[list[str]], attachments: Optional[list[str]],
                      provider: str, model: str) -> tuple[AgentOutputLLM, dict[str, Any], list[dict[str, Any]]]:
        fresh = (project.project_id, instruction) not in self._cache
        data = await self.collect(project, instruction, provider, model)
        from core.pdf_anchors import enabled
        knowledge = (await self.runner.fetch_knowledge("researcher", instruction, project.project_id)) if enabled() else []
        base = self.runner.build_user_prompt(project, instruction, input_artifacts, fix_instructions, attachments,
                                             knowledge=knowledge)
        user = base + "\n\n" + self.matrix_block(data["rows"], data["plan"].questions)
        shared = self.shared_rows(project.project_id)
        if shared:
            user += "\n\n" + self.shared_block(shared)
        system = self.runner.system_prompt("researcher") + SYNTH_ADDENDUM
        output, u = await self.runner.llm.generate_structured(provider, model, system, user, AgentOutputLLM)
        output.report_markdown = (output.report_markdown.rstrip() + "\n"
                                  + sub_verifier.matrix_markdown(data["rows"], data["gaps"]))
        ok = [r for r in data["rows"] if r.get("verified_by_sub_verifier")]
        card_metrics = {"evidence_A": sum(1 for r in ok if r["evidence_grade"] == "A"),
                        "evidence_B": sum(1 for r in ok if r["evidence_grade"] == "B"),
                        "evidence_C": sum(1 for r in ok if r["evidence_grade"] == "C")}
        usage = merge_usage((data["usage"] if fresh else []) + [u], u)
        usage["claim_documents"] = [k["doc_id"] for k in knowledge if k.get("doc_id")]
        usage.update(sub_agents=data["sub_agents"], evidence_verified=len(ok),
                     evidence_flagged=len(data["rows"]) - len(ok), **card_metrics)
        if shared:  # Platform 1.21: 이 보고서가 참고한 팀 공유 자료 → 인용 연결 (정정 시 이 보고서에만 알림)
            usage["cited_evidence_ids"] = [r["id"] for r in shared]
        return output, usage, data["rows"]
