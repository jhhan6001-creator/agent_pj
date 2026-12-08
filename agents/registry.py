"""에이전트 레지스트리 및 단일 에이전트 실행기 (명세서 5.5).

에이전트는 실행 시 [Markdown 상세 보고서] 와 [SummaryCard] 를 함께 생성한다.
보고서 원문은 workspace/{project}/artifacts/{artifact_id}.md 로 저장하고,
다른 에이전트/오케스트레이터에는 SummaryCard 만 넘긴다 (Pass-by-Reference).
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from core.blackboard import Blackboard
from core.config import Provider, Settings
from core.llm_clients import LLMClientProtocol
from core.schemas import (
    Actor, AgentOutputLLM, Artifact, ArtifactType, PPTAgentOutputLLM, ProjectBlackboard, SummaryCard,
)

from .prompts import agent_system_prompt


@dataclass(frozen=True)
class AgentSpec:
    agent_id: str
    display_name: str
    provider: Provider
    artifact_type: ArtifactType


AGENT_SPECS: dict[str, AgentSpec] = {
    "researcher": AgentSpec("researcher", "Researcher", "gemini", "research"),
    "strategist": AgentSpec("strategist", "Strategist", "openai", "business"),
    "planner": AgentSpec("planner", "Planner", "claude", "prd"),
    "hw_eng": AgentSpec("hw_eng", "HW Eng", "claude", "hw"),
    "fw_eng": AgentSpec("fw_eng", "FW Eng", "claude", "fw"),
    "me_eng": AgentSpec("me_eng", "ME Eng", "openai", "me"),
    "pmo_wbs": AgentSpec("pmo_wbs", "PMO", "claude", "wbs"),
    "ppt_builder": AgentSpec("ppt_builder", "PPT Builder", "claude", "ppt"),
}

log = logging.getLogger("rdax.agents")

# 실행 전에 RAG 지식창고 검색 결과를 자동 주입하는 에이전트 (명세서 v0.2 6.2)
RAG_AGENTS = {"researcher", "strategist", "hw_eng", "fw_eng", "me_eng"}
_KNOWLEDGE_CHARS = 900

KnowledgeFn = Callable[[str, str], Awaitable[list[dict[str, Any]]]]

_TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".log"}
_ATTACH_PREVIEW_CHARS = 4000


def agent_actor(agent_id: str) -> Actor:
    spec = AGENT_SPECS[agent_id]
    return Actor(id=f"agent_{agent_id}", name=spec.display_name, role="ai_agent", is_human=False)


def summary_to_text(card: SummaryCard) -> str:
    return json.dumps(card.model_dump(), ensure_ascii=False)


def deck_path_for(artifact: Artifact) -> Path:
    """ppt_builder 산출물의 SlideDeckSpec JSON 경로."""
    p = Path(artifact.content_path)
    return p.with_name(f"{p.stem}_deck.json")


class AgentRunner:
    def __init__(self, settings: Settings, llm: LLMClientProtocol, blackboard: Blackboard,
                 knowledge: Optional[KnowledgeFn] = None):
        self.settings = settings
        self.llm = llm
        self.bb = blackboard
        self.knowledge = knowledge

    async def fetch_knowledge(self, agent_id: str, instruction: str, project_id: str) -> list[dict[str, Any]]:
        if agent_id not in RAG_AGENTS or self.knowledge is None:
            return []
        try:
            return await self.knowledge(instruction, project_id)
        except Exception as exc:  # noqa: BLE001  지식창고 장애가 에이전트 실행을 막지 않게
            log.warning("지식창고 검색 실패(%s): %s", agent_id, exc)
            return []

    def provider_for(self, agent_id: str) -> Provider:
        preferred = self.settings.agent_provider_overrides.get(agent_id, AGENT_SPECS[agent_id].provider)
        return self.settings.resolve_provider(preferred)

    def build_user_prompt(
        self,
        project: ProjectBlackboard,
        instruction: str,
        input_artifacts: list[Artifact],
        fix_instructions: Optional[list[str]] = None,
        attachments: Optional[list[str]] = None,
        knowledge: Optional[list[dict[str, Any]]] = None,
    ) -> str:
        parts = [
            f"<project name=\"{project.project_name}\" phase=\"{project.phase}\" />",
            "<poc_charter>\n" + project.charter.model_dump_json(indent=1) + "\n</poc_charter>",
        ]
        # 입력 산출물: 요약 카드 + 원문 경로만 전달 (Pass-by-Reference)
        if input_artifacts:
            lines = [
                f"- {a.artifact_id} ({a.artifact_type}, {a.status}) 원문: {a.content_path}\n  요약: {summary_to_text(a.summary)}"
                for a in input_artifacts
            ]
            parts.append("<input_artifacts>\n" + "\n".join(lines) + "\n</input_artifacts>")
        others = {
            t: c for t, c in self.bb.get_verified_summaries(project.project_id).items()
            if t not in {a.artifact_type for a in input_artifacts}
        }
        if others:
            parts.append("<other_verified_summaries>\n" + "\n".join(
                f"- {t}: {summary_to_text(c)}" for t, c in others.items()
            ) + "\n</other_verified_summaries>")
        if attachments:
            parts.append("<attachments>\n" + "\n".join(self._attachment_preview(p) for p in attachments) + "\n</attachments>")
        if knowledge:
            parts.append("<knowledge>\n지식창고에서 찾은 관련 자료다. 인용할 때는 [파일명 p.페이지] 로 출처를 밝혀라.\n" + "\n".join(
                f"- [{k.get('source_file')} p.{k.get('page_no')}] ({k.get('tier')}, score {k.get('score')})\n"
                f"{str(k.get('text', ''))[:_KNOWLEDGE_CHARS]}"
                for k in knowledge
            ) + "\n</knowledge>")
        parts.append(f"<instruction>\n{instruction}\n</instruction>")
        if fix_instructions:
            parts.append("<fix_instructions>\n이전 버전이 리뷰에서 반려되었다. 아래 지시를 모두 반영해 다시 작성하라.\n"
                         + "\n".join(f"- {f}" for f in fix_instructions) + "\n</fix_instructions>")
        return "\n\n".join(parts)

    @staticmethod
    def _attachment_preview(path_str: str) -> str:
        path = Path(path_str)
        if path.suffix.lower() in _TEXT_SUFFIXES and path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")[:_ATTACH_PREVIEW_CHARS]
            return f"- {path.name}:\n{text}"
        return f"- {path.name} (경로: {path})"

    async def run(
        self,
        agent_id: str,
        project: ProjectBlackboard,
        instruction: str,
        input_artifacts: Optional[list[Artifact]] = None,
        fix_instructions: Optional[list[str]] = None,
        attachments: Optional[list[str]] = None,
    ) -> tuple[Artifact, dict[str, Any]]:
        spec = AGENT_SPECS[agent_id]
        provider = self.provider_for(agent_id)
        model = self.settings.model_for(provider)
        knowledge = await self.fetch_knowledge(agent_id, instruction, project.project_id)
        user_prompt = self.build_user_prompt(project, instruction, input_artifacts or [], fix_instructions,
                                             attachments, knowledge)

        schema = PPTAgentOutputLLM if agent_id == "ppt_builder" else AgentOutputLLM
        output, usage = await self.llm.generate_structured(
            provider, model, agent_system_prompt(agent_id), user_prompt, schema
        )

        version = self.bb.next_version(project.project_id, spec.artifact_type)
        artifact_id = self.bb.new_artifact_id(project.project_id, spec.artifact_type, version)
        content_path = self.bb.artifacts_dir(project.project_id) / f"{artifact_id}.md"
        artifact = Artifact(
            artifact_id=artifact_id,
            project_id=project.project_id,
            artifact_type=spec.artifact_type,
            version=version,
            author=agent_actor(agent_id),
            author_model=f"{usage.get('provider', provider)}:{usage.get('model', model)}",  # 대체 실행 시 실제 모델
            status="draft",
            summary=output.summary.to_card(),
            content_path=str(content_path),
        )
        if isinstance(output, PPTAgentOutputLLM):
            deck_path_for(artifact).parent.mkdir(parents=True, exist_ok=True)
            deck_path_for(artifact).write_text(output.deck.to_spec().model_dump_json(indent=1), encoding="utf-8")
        self.bb.save_artifact(artifact, content=output.report_markdown)
        if knowledge:
            usage = {**usage, "knowledge_hits": len(knowledge)}
        return artifact, usage
