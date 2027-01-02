"""에이전트 레지스트리 및 단일 에이전트 실행기 (명세서 5.5).

에이전트는 실행 시 [Markdown 상세 보고서] 와 [SummaryCard] 를 함께 생성한다.
보고서 원문은 workspace/{project}/artifacts/{artifact_id}.md 로 저장하고,
다른 에이전트/오케스트레이터에는 SummaryCard 만 넘긴다 (Pass-by-Reference).
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from core.fts_index import EVIDENCE_NOTICE, wrap_evidence
from core.versions import CURRENT
from core.blackboard import Blackboard, safe_name
from core.config import Provider, Settings
from core.context_packer import (
    ContextItem, ExecutionCache, PackResult, TokenCounter, acl_scope_for, cache_key, input_tree_hash, normalize_intent,
    pack_context, sha256_hex, split_paragraphs,
)
from core.families import AFFINITY, affinity
from core.llm_clients import LLMClientProtocol, current_requester
from core.safe_calc import safe_calculate
from core.schemas import (
    Actor, AgentOutputLLM, Artifact, ArtifactType, CalcRequestLLM, PMOAgentOutputLLM, PPTAgentOutputLLM,
    ProjectBlackboard, SearchQueriesLLM, SummaryCard,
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


def _document_text(path: Path, limit: Optional[int] = None) -> str:
    """PDF(PyMuPDF) / PPTX(python-pptx) 다중 섹션(앞·중간·뒤) 텍스트 발췌. 실패하면 빈 문자열."""
    limit = limit or _ATTACH_PREVIEW_CHARS
    suffix = path.suffix.lower()
    chunks: list[str] = []
    try:
        if suffix == ".pdf":
            import fitz  # PyMuPDF

            with fitz.open(str(path)) as doc:
                total = len(doc)
                if total <= 6:
                    indices = list(range(total))
                else:
                    # 앞부분(초록/도입) + 중간(실험/회로/표) + 뒷부분(결론) 고르게 샘플링
                    mid = total // 2
                    indices = sorted({0, 1, 2, max(0, mid - 1), mid, total - 2, total - 1})
                per_page = max(400, limit // max(len(indices), 1))
                for idx in indices:
                    t = doc[idx].get_text().strip()
                    if t:
                        chunks.append(f"[p.{idx + 1}/{total}] {t[:per_page]}")
                    if sum(len(c) for c in chunks) >= limit:
                        break
        elif suffix == ".pptx":
            from pptx import Presentation

            slides = list(Presentation(str(path)).slides)
            total = len(slides)
            for i, slide in enumerate(slides):
                t = " ".join(sh.text_frame.text for sh in slide.shapes if getattr(sh, "has_text_frame", False)).strip()
                if t:
                    chunks.append(f"[slide {i + 1}/{total}] {t}")
                if sum(len(c) for c in chunks) >= limit:
                    break
    except Exception:  # noqa: BLE001
        log.debug("첨부 본문 추출 실패: %s", path, exc_info=True)
        return ""
    return "\n".join(chunks)[:limit]

# 실행 전에 RAG 지식창고 검색 결과를 자동 주입하는 에이전트 (명세서 v0.2 6.2)
# v0.62.1: planner(PRD) 추가 — 리서치가 인용한 PDF 를 PRD 도 같은 근거로 볼 수 있게
RAG_AGENTS = {"researcher", "strategist", "planner", "hw_eng", "fw_eng", "me_eng"}
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}

KnowledgeFn = Callable[[str, str], Awaitable[list[dict[str, Any]]]]

# v0.3: 실행 전 외부 리서치(웹/논문/특허)를 주입하는 에이전트와 사용할 도구 (명세서 v0.3 7.2)
WEB_AGENTS: dict[str, tuple[str, ...]] = {
    "researcher": ("market", "pubmed", "patent"),
    "strategist": ("market",),
}
# v0.3 → v1.0: 출력의 calculations 를 Python 으로 검산하는 에이전트 (fw_eng 제어/타이머 계산 포함)
CALC_AGENTS = {"strategist", "hw_eng", "fw_eng", "me_eng"}
# v1.0: Nano Banana Pro 컨셉 예상도 생성 대상 에이전트
CONCEPT_IMAGE_AGENTS = {"me_eng", "hw_eng"}
_UPSTREAM_EXCERPT_CHARS = 2800
# Core PR 5: 지식창고 tier → 근거 권위 가중치 w_auth (회사 승인 자료 > 과제 자료 > 일반 도메인)
_TIER_AUTH: dict[str, float] = {"company": 1.0, "project": 0.9, "domain": 0.75}


def _clip_score(score: Any) -> float:
    try:
        v = float(score)
    except (TypeError, ValueError):
        return 0.5
    return max(0.05, min(1.0, v))


@dataclass
class _Block:
    name: str
    head: str
    tail: str
    seq: int
    items: list[ContextItem] = field(default_factory=list)


@dataclass
class PackedPrompt:
    prompt: str
    pack: PackResult
    context_parts: list[str]
    tail_parts: list[str]


def _assemble(blocks: list[_Block], pack: PackResult) -> list[str]:
    """선택된 조각을 블록 단위로 다시 묶는다. 배치: top(Stratum 0 핵심 제약) → middle(유용도 높은 블록 먼저)
    → end(충돌·금지 규칙, 지시 직전). 블록 안은 원래 읽는 순서를 지킨다."""
    chosen = {it.item_id for it in pack.selected}
    out: list[tuple[int, float, int, str]] = []
    rank = {"top": 0, "middle": 1, "end": 2}
    for b in blocks:
        picked = [it for it in b.items if it.item_id in chosen]
        if not picked:
            continue
        body: list[str] = []
        for it in picked:
            merged = pack.citations_for(it.item_id)
            body.append(it.text + (f"\n(동일 내용 근거 병합: {', '.join(merged)})" if merged else ""))
        dropped = set(pack.dropped)
        skipped = sum(1 for it in b.items if it.item_id in dropped)
        if skipped > 0:
            body.append(f"[토큰 예산으로 {skipped}개 단락 제외 — 제외된 내용은 근거로 단정하지 말 것]")
        text = "\n".join(x for x in ([b.head] if b.head else []) + body + ([b.tail] if b.tail else []))
        place = picked[0].placement
        out.append((rank[place], -max(it.utility for it in picked) if place == "middle" else 0.0, b.seq, text))
    out.sort(key=lambda t: (t[0], t[1], t[2]))
    return [t[3] for t in out]
_PRIORITY_SECTION_HINTS: dict[str, tuple[str, ...]] = {
    "hw_eng": ("계산", "파라미터", "부품", "토폴로지", "회로", "전력", "배터리", "evidence", "근거", "스펙", "비교"),
    "fw_eng": ("블록", "토폴로지", "회로", "계측", "센서", "파라미터", "인터락", "제어", "계산", "kpi"),
    "me_eng": ("전극", "열", "방열", "소재", "재질", "기구", "배터리", "블록", "파라미터", "스펙", "근거"),
    "planner": ("근거", "evidence", "특허", "규제", "경쟁", "파라미터", "kpi", "리스크"),
    "ppt_builder": ("청사진", "토폴로지", "계산", "evidence", "근거", "비교", "블록", "예상도", "소재", "리스크", "일정"),
}
COST_KEY = "est_proto_cost_krw"
_WEB_RESULTS = 4
_WEB_CHARS = 700

QUERY_PROMPT = """\
너는 뷰티디바이스 선행연구팀의 리서치 검색어 설계자다.
지시와 PoC 헌장을 읽고 외부 검색에 쓸 검색어 3개를 만든다.
- market_query: 시장 동향·경쟁 제품 스펙·리뷰를 찾는 웹 검색어 (한국어 또는 영어, 10단어 이내)
- pubmed_query: PubMed 영어 검색어. 기전·효능·안전성 키워드 3~6개 (예: radiofrequency skin tightening collagen)
- patent_query: 선행 특허 검색용 영어 검색어 (장치 구성 중심, 10단어 이내)"""

_TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".log"}
_ATTACH_PREVIEW_CHARS = 4000


def agent_actor(agent_id: str) -> Actor:
    spec = AGENT_SPECS[agent_id]
    return Actor(id=f"agent_{agent_id}", name=spec.display_name, role="ai_agent", is_human=False)


def summary_to_text(card: SummaryCard) -> str:
    return json.dumps(card.model_dump(), ensure_ascii=False)


def wbs_path_for(artifact: Artifact) -> Path:
    """pmo_wbs 산출물의 PrototypeWBS JSON 경로."""
    p = Path(artifact.content_path)
    return p.with_name(f"{p.stem}_wbs.json")


def _fmt_num(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.4g}" if abs(value) >= 1000 else f"{value:.4g}"


def _extract_technical_excerpt(content: str, target_agent_id: str, limit: int = _UPSTREAM_EXCERPT_CHARS) -> str:
    """v1.0 Targeted Context Pack: 상위 산출물 원문에서 하위 직군에 최우선인 기술 섹션(표·계산·토폴로지·근거)을 추출.
    300토큰 요약 카드만으로 수치가 증발하는 문제를 막는다."""
    text = (content or "").strip()
    if not text:
        return ""
    if len(text) <= limit:
        return text
    hints = _PRIORITY_SECTION_HINTS.get(target_agent_id, ("계산", "근거", "evidence", "스펙", "핵심"))
    sections = []
    cur_head, cur_lines = "", []
    for line in text.splitlines():
        if line.startswith("#"):
            if cur_lines:
                sections.append((cur_head, "\n".join(cur_lines).strip()))
            cur_head, cur_lines = line, [line]
        else:
            cur_lines.append(line)
    if cur_lines:
        sections.append((cur_head, "\n".join(cur_lines).strip()))
    scored: list[tuple[int, int, str]] = []
    for idx, (head, body) in enumerate(sections):
        low = (head + "\n" + body[:400]).lower()
        score = sum(2 for h in hints if h in low)
        if "|---" in body:  # Markdown 정량 표 가산점
            score += 3
        if idx == 0:
            score += 1
        scored.append((score, idx, body))
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked: list[tuple[int, str]] = []
    used = 0
    for _score, idx, body in scored:
        if used >= limit:
            break
        remain = limit - used
        chunk = body[:remain]
        picked.append((idx, chunk))
        used += len(chunk) + 2
    picked.sort(key=lambda x: x[0])
    return "\n\n".join(chunk for _, chunk in picked).strip()


def deck_path_for(artifact: Artifact) -> Path:
    """ppt_builder 산출물의 SlideDeckSpec JSON 경로."""
    p = Path(artifact.content_path)
    return p.with_name(f"{p.stem}_deck.json")


class AgentRunner:
    def __init__(self, settings: Settings, llm: LLMClientProtocol, blackboard: Blackboard,
                 knowledge: Optional[KnowledgeFn] = None, tools: Any = None):
        self.settings = settings
        self.llm = llm
        self.bb = blackboard
        self.knowledge = knowledge
        self.tools = tools  # MCPGateway (web / compute 도구). 없으면 웹 리서치 생략, 계산은 로컬 계산기
        # v0.4: 팀장이 승인한 learned_rules 를 시스템 프롬프트에 덧붙이는 함수 (agent_id -> 텍스트)
        self.rules_fn: Optional[Callable[[str], str]] = None
        self._web_cache: dict[tuple[str, str, str], dict[str, list[dict[str, Any]]]] = {}
        # v0.7: Lead Researcher + 5 Sub-Agents. meta_fn(project_id) → {track_type, brief, ...},
        # tuning_fn() → 파이프라인 개선 승인값, evidence_sink(project_id, rows, artifact_id) → research_evidences 저장
        self.meta_fn: Optional[Callable[[str], dict[str, Any]]] = None
        self.tuning_fn: Optional[Callable[[], dict[str, Any]]] = None
        self.evidence_sink: Optional[Callable[[str, list[dict[str, Any]], str], Any]] = None
        # Platform 1.21: shared_evidence_fn(project_id) → 팀 공유 근거, citation_sink(project_id, artifact_id, ids)
        self.shared_evidence_fn: Optional[Callable[[str], list[dict[str, Any]]]] = None
        self.citation_sink: Optional[Callable[[str, str, list[str]], Any]] = None
        # Engine 2.3: Slack 대화 기억(원본/.md) + 공학 온톨로지 그래프 주입 콜백
        self.memory_fn: Optional[Callable[[str, str], tuple[str, str]]] = None
        # Engine 3.1.0: 합의된 과제 계획 GPS (<current_plan_gps>) 를 프롬프트 맨 앞에 넣는 콜백
        self.plan_gps_fn: Optional[Callable[[str], str]] = None
        self.baseline_fn: Optional[Callable[[str], str]] = None  # Engine 4.14.0: 승인한 과제 기준판
        # Engine 2.4: 생성된 회로도 스펙을 공학 온톨로지 그래프에 자동 반영하는 콜백
        self.ontology_sink: Optional[Callable[[str, Any, str], None]] = None
        from .researcher import LeadResearcher

        self.lead = LeadResearcher(self)

    # ------------------------------------------------------------ v0.3 외부 리서치
    async def fetch_web(self, agent_id: str, project: ProjectBlackboard, instruction: str) -> dict[str, list[dict[str, Any]]]:
        kinds = WEB_AGENTS.get(agent_id)
        if not kinds or self.tools is None or not self.settings.web_research:
            return {}
        key = (project.project_id, agent_id, instruction)
        if key in self._web_cache:  # 반려 후 재작성 때는 같은 검색 결과 재사용
            return self._web_cache[key]
        try:
            provider = self.provider_for(agent_id)
            queries, _ = await self.llm.generate_structured(
                provider, self.settings.model_for(provider), QUERY_PROMPT,
                "<poc_charter>\n" + project.charter.model_dump_json() + "\n</poc_charter>\n"
                f"<project name=\"{project.project_name}\" />\n<instruction>\n{instruction}\n</instruction>",
                SearchQueriesLLM)
        except Exception as exc:  # noqa: BLE001
            log.warning("검색어 생성 실패(%s): %s", agent_id, exc)
            return {}
        calls = {
            "market": lambda: self.tools.search_web_market(queries.market_query, _WEB_RESULTS),
            "pubmed": lambda: self.tools.search_pubmed_papers(queries.pubmed_query, _WEB_RESULTS),
            "patent": lambda: self.tools.search_patents(queries.patent_query, _WEB_RESULTS),
        }

        async def one(kind: str) -> list[dict[str, Any]]:
            try:
                return list(await calls[kind]())
            except Exception as exc:  # noqa: BLE001  검색 실패가 에이전트 실행을 막지 않게
                log.warning("외부 검색 실패(%s/%s): %s", agent_id, kind, exc)
                return []

        results = await asyncio.gather(*[one(k) for k in kinds])
        web = {k: r for k, r in zip(kinds, results) if r}
        web["_queries"] = [{"market": queries.market_query, "pubmed": queries.pubmed_query,  # type: ignore[list-item]
                            "patent": queries.patent_query}]
        self._web_cache[key] = web
        return web

    @staticmethod
    def web_block(web: dict[str, list[dict[str, Any]]]) -> str:
        lines: list[str] = []
        for item in web.get("market", []):
            lines.append(f"- [웹] {item.get('title')} <{item.get('url')}>\n  {str(item.get('content', ''))[:_WEB_CHARS]}")
        for item in web.get("pubmed", []):
            draft = " · 심사 전 논문" if item.get("peer_reviewed") is False else ""
            lines.append(f"- [논문 PMID {item.get('pmid')}{draft}] {item.get('title')} ({item.get('journal')}, {item.get('year')}) "
                         f"<{item.get('url')}>\n  {str(item.get('abstract', ''))[:_WEB_CHARS]}")
        for item in web.get("patent", []):
            lines.append(f"- [특허 {item.get('patent_number') or '번호 미상'}] {item.get('title')} <{item.get('url')}>\n"
                         f"  {str(item.get('summary', ''))[:_WEB_CHARS]}")
        if not lines:
            return ""
        return ("<web_research>\n외부 검색 결과다. 인용할 때는 반드시 URL 또는 PMID/특허번호를 함께 적고, "
                "검색 결과에 없는 내용은 [추정] 으로 표기하라.\n" + "\n".join(lines) + "\n</web_research>")

    # ------------------------------------------------------------ v0.3 계산 검증
    async def _calc(self, calc: CalcRequestLLM) -> dict[str, Any]:
        variables = {v.name: v.value for v in calc.variables}
        if self.tools is not None:
            try:
                return dict(await self.tools.run_engineering_calc(calc.expression, variables))
            except Exception as exc:  # noqa: BLE001
                log.warning("계산 MCP 실패, 로컬 계산기로 대체: %s", exc)
        return await asyncio.to_thread(safe_calculate, calc.expression, variables)

    async def verify_calculations(self, calcs: list[CalcRequestLLM]) -> tuple[str, dict[str, Any]]:
        """계산식을 Python 으로 검산해 보고서용 Markdown 표와 덮어쓸 지표를 돌려준다."""
        if not calcs:
            return "", {}
        results = await asyncio.gather(*[self._calc(c) for c in calcs[:12]])
        rows = ["", "## 계산 검증 (Python)", "",
                "에이전트가 제시한 계산식을 제한된 Python 계산기로 다시 계산한 값이다. 본문 수치와 다르면 이 표가 우선한다.", "",
                "| 항목 | 계산식 | 결과 | 단위 |", "|---|---|---|---|"]
        metrics: dict[str, Any] = {}
        for c, r in zip(calcs, results):
            expr = " ".join(c.expression.split()).replace("|", "\\|")[:160]
            if r.get("ok"):
                value = r.get("result")
                if c.name == COST_KEY and isinstance(value, (int, float)):
                    value = int(round(value))
                metrics[c.name] = value
                shown = _fmt_num(value)
            else:
                shown = f"계산 오류: {r.get('error')}"
            rows.append(f"| {c.name} | `{expr}` | {shown} | {c.unit} |")
        return "\n".join(rows) + "\n", metrics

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
        web: Optional[dict[str, list[dict[str, Any]]]] = None,
        *,
        target_agent_id: str = "",
        previous_content: str = "",
    ) -> str:
        return self.build_packed_prompt(
            project, instruction, input_artifacts, fix_instructions, attachments, knowledge, web,
            target_agent_id=target_agent_id, previous_content=previous_content,
        ).prompt

    def build_packed_prompt(
        self,
        project: ProjectBlackboard,
        instruction: str,
        input_artifacts: list[Artifact],
        fix_instructions: Optional[list[str]] = None,
        attachments: Optional[list[str]] = None,
        knowledge: Optional[list[dict[str, Any]]] = None,
        web: Optional[dict[str, list[dict[str, Any]]]] = None,
        *,
        target_agent_id: str = "",
        previous_content: str = "",
    ) -> "PackedPrompt":
        """Core PR 5: 고정 글자 수 절단 대신 토큰 예산 2계층 패커로 근거를 고른다.

        Stratum 0(GPS · 헌장 · 입력 목록 · 그림 화이트리스트 · 충돌 관계)은 자르지 않는다.
        Stratum 1(이전 산출물 · 상위 발췌 · 지식창고 · 첨부 · 웹 · 기억)은 u/c 밀도 순으로 예산을 채운다."""
        counter = TokenCounter.shared()
        blocks: list[_Block] = []
        items: list[ContextItem] = []

        def block(name: str, head: str, tail: str) -> _Block:
            b = _Block(name, head, tail, len(blocks))
            blocks.append(b)
            return b

        def add(b: _Block, text: str, *, stratum: int, kind: str, w_auth: float = 1.0, dag_hop: int = 0,
                rel: float = 1.0, citation: str = "", chunk: bool = False) -> None:
            pieces = split_paragraphs(text, counter=counter) if chunk else [text]
            for n, piece in enumerate(pieces):
                if not piece.strip():
                    continue
                it = ContextItem(item_id=f"{b.name}#{len(b.items)}", text=piece, kind=kind, stratum=stratum,
                                 w_auth=w_auth, dag_hop=dag_hop, rel=rel, citation=citation or f"{b.name}#{n}",
                                 block=b.name, order=len(b.items))
                b.items.append(it)
                items.append(it)

        if self.plan_gps_fn is not None:
            try:
                gps = self.plan_gps_fn(project.project_id)
                if gps:
                    add(block("gps", "", ""), gps, stratum=0, kind="key_constraint")
            except Exception:  # noqa: BLE001
                log.debug("과제 계획 GPS 주입 실패(%s)", project.project_id, exc_info=True)
        if self.baseline_fn is not None:
            try:
                locked = self.baseline_fn(project.project_id)
                if locked:
                    add(block("baseline", "", ""), locked, stratum=0, kind="baseline_lock")
            except Exception:  # noqa: BLE001
                log.warning("과제 기준 주입 실패(%s)", project.project_id, exc_info=True)
        add(block("project", "", ""), f"<project name=\"{project.project_name}\" phase=\"{project.phase}\" />",
            stratum=0, kind="key_constraint")
        add(block("charter", "", ""), "<poc_charter>\n" + project.charter.model_dump_json(indent=1) + "\n</poc_charter>",
            stratum=0, kind="key_constraint")
        # 입력 산출물: 요약 카드 + v1.0 Targeted Context Pack (직군별 핵심 기술 원문 발췌)
        if input_artifacts:
            lines = [
                f"- {a.artifact_id} ({a.artifact_type}, {a.status}) 원문: {a.content_path}\n  요약: {summary_to_text(a.summary)}"
                for a in input_artifacts
            ]
            add(block("input_artifacts", "", ""), "<input_artifacts>\n" + "\n".join(lines) + "\n</input_artifacts>",
                stratum=0, kind="key_constraint")
            up = block("upstream", "<upstream_technical_context>\n"
                       "상위 산출물 원문에서 추출한 핵심 기술 근거·표·토폴로지다. 요약 카드만 보지 말고 아래 실제 수치를 반영하라.",
                       "</upstream_technical_context>")
            for a in input_artifacts:
                try:
                    raw = self.bb.read_content(a)
                except Exception:  # noqa: BLE001
                    raw = ""
                excerpt = _extract_technical_excerpt(raw, target_agent_id, limit=_UPSTREAM_EXCERPT_CHARS)
                if excerpt:
                    add(up, f"### [{a.artifact_id} · {a.artifact_type}]\n{excerpt}", stratum=1, kind="upstream_excerpt",
                        w_auth=1.0 if a.status in ("verified", "approved") else 0.7, dag_hop=1, rel=0.9,
                        citation=a.artifact_id)
        others = {
            t: c for t, c in self.bb.get_verified_summaries(project.project_id).items()
            if t not in {a.artifact_type for a in input_artifacts}
        }
        if others:
            ob = block("others", "<other_verified_summaries>", "</other_verified_summaries>")
            for t, c in others.items():
                add(ob, f"- {t}: {summary_to_text(c)}", stratum=1, kind="summary", w_auth=0.9, dag_hop=2, rel=0.6,
                    citation=f"summary:{t}")
        ont_xml = ""
        if self.memory_fn is not None:
            try:
                mem_xml, ont_xml = self.memory_fn(project.project_id, instruction)
                if mem_xml:
                    add(block("memory", "", ""), mem_xml, stratum=1, kind="memory", w_auth=0.8, dag_hop=1, rel=0.8)
            except Exception:  # noqa: BLE001
                log.debug("프로젝트 기억/온톨로지 주입 실패(%s)", project.project_id, exc_info=True)
        if previous_content.strip():
            pb = block("previous", "<previous_artifact>\n"
                       "이전 버전 산출물 원문이다. 수정 지시가 언급한 부분만 정밀하게 고치고, 문제 없는 기존 구현안과 근거는 유지하라.",
                       "</previous_artifact>")
            add(pb, previous_content.strip(), stratum=1, kind="previous_artifact", w_auth=1.0, dag_hop=0, rel=1.0,
                chunk=True, citation="previous_artifact")
        if attachments:
            ab = block("attachments", "<attachments>", "</attachments>")
            for p in attachments:
                add(ab, self._attachment_preview(p), stratum=1, kind="attachment", w_auth=0.9, dag_hop=0, rel=0.95,
                    citation=Path(p).name)
        if target_agent_id == "ppt_builder":
            visual_block = self._visual_assets_block(project.project_id, input_artifacts, attachments)
            if visual_block:  # Core PR 4 그림 화이트리스트 — 목록 밖 그림 사용 금지 근거라 자르지 않는다
                add(block("visual", "", ""), visual_block, stratum=0, kind="key_constraint")
        if knowledge:
            # 코어 PR 2 (K03): 근거 청크는 data_only 로 격리하고 문서 안 지시 · 태그를 이스케이프한다
            kb = block("knowledge", "<knowledge>\n지식창고에서 찾은 관련 자료다. 인용할 때는 [파일명 p.페이지] 로 출처를 밝혀라.\n"
                       + EVIDENCE_NOTICE, "</knowledge>")
            for k in knowledge:
                if k.get("tier") == "vault":
                    continue
                cite = f"[{k.get('source_file')} p.{k.get('page_no')}]"
                body = wrap_evidence(str(k.get("text", "")), source=str(k.get("source_file") or ""),
                                     page=k.get("page_no", ""),
                                     extra_attrs={"part_match": k.get("part_match_level") or "", "doc_id": k.get("doc_id", "")})
                add(kb, f"- {cite} ({k.get('tier')}, score {k.get('score')})\n{body}",
                    stratum=1, kind="knowledge", w_auth=_TIER_AUTH.get(str(k.get("tier") or "").lower(), 0.7),
                    dag_hop=1, rel=_clip_score(k.get("score")), citation=cite)
        if web:
            web_text = self.web_block(web)
            if web_text:
                add(block("web", "", ""), web_text, stratum=1, kind="web", w_auth=0.4, dag_hop=2, rel=0.7)
        if ont_xml:
            # 충돌 관계(CONFLICTS_WITH)가 있으면 Stratum 0 · 지시 직전 배치, 없으면 일반 근거
            conflict = "CONFLICTS_WITH" in ont_xml
            add(block("ontology", "", ""), ont_xml, stratum=0 if conflict else 1,
                kind="conflict" if conflict else "evidence", w_auth=0.9, dag_hop=1, rel=0.85)

        pack = pack_context(items, self.settings.context_budget_tokens, counter=counter)
        if pack.split_required:
            log.warning("Stratum 0 근거 %d토큰이 예산 %d토큰의 70%%를 넘음 → 과제 분할 권고 (%d묶음)",
                        pack.stratum0_tokens, pack.budget_tokens, len(pack.split_plan))
        parts = _assemble(blocks, pack)
        tail = [f"<instruction>\n{instruction}\n</instruction>"]
        if fix_instructions:
            tail.append("<fix_instructions>\n이전 버전이 리뷰에서 반려되었다. 아래 지시를 모두 반영해 다시 작성하라.\n"
                        + "\n".join(f"- {f}" for f in fix_instructions) + "\n</fix_instructions>")
        return PackedPrompt("\n\n".join(parts + tail), pack, parts, tail)

    # 코어 PR 4: 산출물 key_metrics 그림 → 그림 등록부 종류
    _METRIC_FIGURES = (("schematic_png_path", "schematic", "회로도/블록도"),
                       ("sim_plot_path", "simulation_plot", "시뮬레이션 비교 그래프"),
                       ("concept_image_path", "concept_image", "컨셉 예상도"))

    def _figure_registry(self) -> Any:
        if getattr(self, "_figreg", None) is None:
            try:
                from core.figure_registry import FigureRegistry

                self._figreg = FigureRegistry(self.settings.db_path)
            except Exception:  # noqa: BLE001
                log.warning("그림 등록부를 열 수 없습니다", exc_info=True)
                self._figreg = False
        return self._figreg or None

    def _register_artifact_figures(self, artifact: Artifact) -> list[str]:
        """산출물이 만든 그림(회로도 · 시뮬레이션 · 컨셉 예상도)을 등록한다. 같은 파일이면 기존 ID 를 돌려준다."""
        reg = self._figure_registry()
        if reg is None:
            return []
        ids: list[str] = []
        ws_root = self.settings.workspace_dir.resolve()
        for key, kind, label in self._METRIC_FIGURES:
            raw = artifact.summary.key_metrics.get(key)
            if not (isinstance(raw, str) and raw.strip()):
                continue
            path = Path(raw)
            try:
                if not (path.is_file() and path.resolve().is_relative_to(ws_root)):
                    continue
                res = reg.register(artifact.project_id, path, kind, artifact.artifact_id,
                                   caption=f"{artifact.artifact_type.upper()} {label}")
                ids.append(res["figure_id"])
            except Exception:  # noqa: BLE001
                log.warning("산출물 그림 등록 실패: %s", path, exc_info=True)
        return ids

    def _visual_assets_block(
        self, project_id: str, input_artifacts: list[Artifact], attachments: Optional[list[str]] = None
    ) -> str:
        """PPT Builder 가 넣을 수 있는 그림 목록. 코어 PR 4: 그림 등록부에 등록된 그림(figure_id)만 노출한다.
        미등록 폴더 스캔은 하지 않는다 — 출처 · 판본 · 해시가 확인된 그림만 슬라이드에 들어간다."""
        reg = self._figure_registry()
        if reg is None:
            return ""
        for art in input_artifacts:  # 이전 판 산출물도 등록 (멱등)
            self._register_artifact_figures(art)
        ws_root = self.settings.workspace_dir.resolve()
        for att in attachments or ():
            ap = Path(att)
            try:
                if ap.is_file() and ap.suffix.lower() in _IMAGE_SUFFIXES and ap.resolve().is_relative_to(ws_root):
                    reg.register(project_id, ap, "attachment_image", f"attachment:{ap.name}",
                                 caption=f"첨부 이미지 ({ap.name})")
            except Exception:  # noqa: BLE001
                log.warning("첨부 이미지 등록 실패: %s", ap, exc_info=True)
        from core.figure_registry import KIND_LABELS

        rows = reg.whitelist(project_id, limit=12, prefer_sources=[a.artifact_id for a in input_artifacts])
        if not rows:
            return ""
        lines = []
        for r in rows:
            meta = [f"figure_id: {r['figure_id']}", f"image_path: {r['file_path']}"]
            if r.get("test_id"):
                meta.append(f"측정 ID: {r['test_id']}")
            if (r.get("metrics") or {}).get("verdict"):
                meta.append(f"판정: {r['metrics']['verdict']}")
            label = KIND_LABELS.get(r["figure_kind"], r["figure_kind"])
            cap = f" — {r['caption']}" if r.get("caption") else ""
            lines.append(f"- [{label}{cap}] " + " · ".join(meta))
        return (
            "<available_visual_assets>\n"
            "슬라이드(`layout_type=\"visual_figure\"`)에 넣을 수 있는 등록 그림 목록이다. `figure_id` 를 그대로 적어라 "
            "(목록에 없는 그림 · 경로는 생성 단계에서 제거된다).\n"
            "측정 그래프가 있으면 수치는 그 그림의 측정값과 판정만 인용하라. 그림이 없는 결과 장은 '시험 계획 단계'로 둔다.\n"
            + "\n".join(lines)
            + "\n</available_visual_assets>"
        )

    @staticmethod
    def _attachment_preview(path_str: str) -> str:
        path = Path(path_str)
        if path.suffix.lower() in _IMAGE_SUFFIXES and path.exists():
            return f"- {path.name} (이미지 파일 첨부됨: `{path}`)"
        if path.suffix.lower() in _TEXT_SUFFIXES and path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")[:_ATTACH_PREVIEW_CHARS]
            return f"- {path.name}:\n{text}"
        # v0.62.1: PDF/PPTX 도 앞부분 본문을 직접 넣는다 (이전에는 경로만 있어 '본문 확인 불가'로 오판)
        text = _document_text(path) if path.exists() else ""
        if text:
            return (f"- {path.name} (본문 앞부분 {len(text):,}자 발췌. 전체는 지식창고에 등록되어 <knowledge> 로도 제공된다):\n"
                    f"{text}")
        return f"- {path.name} (경로: {path}, 본문 추출 불가 — 이 파일 내용을 근거로 단정하지 말 것)"

    def system_prompt(self, agent_id: str) -> str:
        base = agent_system_prompt(agent_id)
        if self.rules_fn is None:
            return base
        try:
            return base + self.rules_fn(agent_id)
        except Exception:  # noqa: BLE001  규칙 조회 실패가 실행을 막으면 안 됨
            return base

    async def _maybe_generate_concept_image(
        self, agent_id: str, project_id: str, artifact_id: str, prompt: str
    ) -> tuple[Optional[Path], Optional[dict[str, Any]]]:
        """v1.0: Nano Banana Pro (gemini-3-pro-image) 로 제품/기구 예상도 이미지 생성."""
        if agent_id not in CONCEPT_IMAGE_AGENTS or not (prompt or "").strip():
            return None, None
        if not self.settings.concept_image_enabled:
            return None, None
        if not self.settings.mock_llm and not self.settings.has_key("gemini"):
            return None, None
        gen_fn = getattr(self.llm, "generate_image", None)
        if gen_fn is None:
            return None, None
        from core.llm_clients import system_api_scope

        try:
            with system_api_scope():
                img_bytes, mime, img_usage = await gen_fn(prompt.strip(), model=self.settings.image_model)
        except Exception as exc:  # noqa: BLE001  이미지 생성 실패가 설계 본문을 막지 않게
            log.warning("컨셉 예상도 이미지 생성 실패(%s): %s", agent_id, exc)
            return None, None
        ext = ".jpg" if "jpeg" in (mime or "").lower() or "jpg" in (mime or "").lower() else ".png"
        out_path = self.bb.artifacts_dir(project_id) / f"{artifact_id}_concept{ext}"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(img_bytes)
        return out_path, img_usage

    # ------------------------------------------------------------ Core PR 5: 실행 캐시 (U01)
    def _exec_cache(self) -> Optional[ExecutionCache]:
        if not self.settings.execution_cache:
            return None
        cache = getattr(self, "_cache_obj", None)
        if cache is None:
            try:
                cache = ExecutionCache(self.settings.exec_cache_path)
            except Exception:  # noqa: BLE001  (캐시 장애가 실행을 막으면 안 됨)
                log.warning("실행 캐시를 열지 못해 캐시 없이 실행합니다.", exc_info=True)
                return None
            self._cache_obj = cache
        return cache

    def execution_cache_key(self, agent_id: str, provider: str, model: str, system_prompt: str,
                            packed: "PackedPrompt", schema: type, instruction: str,
                            attachments: Optional[list[str]] = None) -> tuple[str, str]:
        """key = SHA256(normalized_intent||input_tree_hash||generator_ver||model_id||prompt_ver||acl_scope)."""
        files: list[str] = []
        for a in attachments or []:
            path = Path(a)
            try:
                files.append(f"{path.name}:{sha256_hex(path.read_bytes().hex()) if path.is_file() else 'missing'}")
            except OSError:
                files.append(f"{path.name}:unreadable")
        req = current_requester()
        scope = acl_scope_for(req.email if req else "", system=bool(req and req.system))
        key = cache_key(
            normalized_intent=normalize_intent(instruction),
            # 지시 원문은 정규화 의도로만 반영 (공백·문장부호 차이는 같은 요청). 수정 지시는 입력으로 포함
            input_tree_hash=input_tree_hash([agent_id, *packed.context_parts, *packed.tail_parts[1:], *files]),
            generator_ver=f"{CURRENT.engine_version}+{CURRENT.build}",
            model_id=f"{provider}:{model}",
            prompt_ver=sha256_hex(system_prompt, schema.__name__),
            acl_scope=scope,
        )
        return key, scope

    async def _generate_cached(self, agent_id: str, provider: str, model: str, system_prompt: str,
                               packed: "PackedPrompt", schema: type, instruction: str,
                               attachments: Optional[list[str]] = None) -> tuple[Any, dict[str, Any]]:
        cache = self._exec_cache()
        key = scope = ""
        if cache is not None:
            key, scope = self.execution_cache_key(agent_id, provider, model, system_prompt, packed, schema,
                                                  instruction, attachments)
            try:
                hit = cache.get(key, scope)
            except Exception:  # noqa: BLE001
                log.warning("실행 캐시 조회 실패", exc_info=True)
                hit = None
            if hit is not None:
                try:
                    output = schema.model_validate_json(hit["output_json"])
                except Exception:  # noqa: BLE001  (스키마가 바뀐 옛 항목 → 다시 생성)
                    output = None
                if output is not None:
                    prev = hit.get("usage") or {}
                    log.info("실행 캐시 적중(%s, %d회째) → LLM 호출 생략", agent_id, hit["hits"])
                    return output, {"provider": prev.get("provider", provider), "model": prev.get("model", model),
                                    "input_tokens": 0, "output_tokens": 0, "token_source": "actual",
                                    "cache_hit": True, "cache_hits": hit["hits"], "billed_to": "team"}
        with affinity(AFFINITY.get(agent_id, provider)):
            output, usage = await self.llm.generate_structured(provider, model, system_prompt, packed.prompt, schema)
        if cache is not None and key:
            try:
                cache.put(key, scope, output.model_dump_json(), agent_id=agent_id, model_id=f"{provider}:{model}",
                          usage={k: v for k, v in usage.items() if k in ("provider", "model", "token_source")})
            except Exception:  # noqa: BLE001
                log.warning("실행 캐시 저장 실패", exc_info=True)
        return output, {**usage, "cache_hit": False}

    async def run(
        self,
        agent_id: str,
        project: ProjectBlackboard,
        instruction: str,
        input_artifacts: Optional[list[Artifact]] = None,
        fix_instructions: Optional[list[str]] = None,
        attachments: Optional[list[str]] = None,
        previous_content: str = "",
        patched_output=None,
        independent_family: str = "",
    ) -> tuple[Artifact, dict[str, Any]]:
        spec = AGENT_SPECS[agent_id]
        provider = independent_family or self.provider_for(agent_id)
        model = self.settings.model_for(provider)
        evidence_rows: list[dict[str, Any]] = []
        if patched_output:
            output, source = patched_output
            runtime, _, model_id = source.partition(":")
            usage = {"provider": runtime, "model": model_id, "input_tokens": 0, "output_tokens": 0,
                     "token_source": "actual", "patch_applied": True}
            knowledge, web = [], {}
        elif agent_id == "researcher" and self.settings.researcher_mode == "multi":
            # v0.7: Lead Researcher + 트랙별 서브에이전트 병렬 + sub_verifier 근거 등급
            knowledge, web = [], {}
            with affinity("gemini"):
                output, usage, evidence_rows = await self.lead.produce(
                    project, instruction, input_artifacts or [], fix_instructions, attachments, provider, model)
        else:
            knowledge, web = await asyncio.gather(
                self.fetch_knowledge(agent_id, instruction, project.project_id),
                self.fetch_web(agent_id, project, instruction))
            packed = self.build_packed_prompt(
                project, instruction, input_artifacts or [], fix_instructions,
                attachments, knowledge, web, target_agent_id=agent_id, previous_content=previous_content,
            )

            schema: type = AgentOutputLLM
            if agent_id == "ppt_builder":
                schema = PPTAgentOutputLLM
            elif agent_id == "pmo_wbs":
                schema = PMOAgentOutputLLM
            system_prompt = self.system_prompt(agent_id)
            if independent_family:
                # Independent second draft must never be an execution-cache hit.
                output, usage = await self.llm.generate_structured(provider, model, system_prompt, packed.prompt, schema)
            else:
                output, usage = await self._generate_cached(
                    agent_id, provider, model, system_prompt, packed, schema, instruction, attachments)
            usage = {**usage, "context_pack": packed.pack.summary()}
        report = output.report_markdown
        card = output.summary.to_card()
        if evidence_rows:  # v0.7: 근거 등급 분포를 요약 카드에도 남긴다
            for g in ("A", "B", "C"):
                card.key_metrics[f"evidence_{g}"] = usage.get(f"evidence_{g}", 0)
        calc_metrics: dict[str, Any] = {}
        if agent_id in CALC_AGENTS and isinstance(output, AgentOutputLLM) and output.calculations:
            section, calc_metrics = await self.verify_calculations(output.calculations)
            report = report.rstrip() + "\n" + section
            # 같은 이름의 지표와 시제품 비용은 검산값으로 덮어써 리뷰어 예산 검사에 쓰이게 한다
            for name, value in calc_metrics.items():
                if name == COST_KEY or name in card.key_metrics:
                    card.key_metrics[name] = value
        if isinstance(output, PMOAgentOutputLLM):
            report = report.rstrip() + "\n\n" + wbs_markdown(output.wbs)
        if isinstance(output, PPTAgentOutputLLM):
            # v0.62.1: 요약 카드의 슬라이드 수는 LLM 추정 대신 실제 SlideDeckSpec 장수로 고정
            n_slides = len(output.deck.slides)
            for k in [k for k in card.key_metrics if "슬라이드" in k or "slide" in k.lower() or k in ("장수", "페이지 수")]:
                card.key_metrics.pop(k)
            card.key_metrics["slide_count"] = n_slides
            report = report.rstrip() + f"\n\n> 실제 생성 슬라이드: {n_slides}장 (SlideDeckSpec 기준, 본문의 장수 표기와 다르면 이 값이 맞습니다)\n"

        version = self.bb.next_version(project.project_id, spec.artifact_type)
        artifact_id = self.bb.new_artifact_id(project.project_id, spec.artifact_type, version)
        content_path = self.bb.artifacts_dir(project.project_id) / f"{artifact_id}.md"
        from core.ecad import enabled as ecad_enabled
        circuit = getattr(output, "circuit_ir", None) if agent_id == "hw_eng" and ecad_enabled() else None
        if isinstance(output, AgentOutputLLM):
            # Keep the independent lab worksheet and simulator, never render two competing schematics.
            studio_output = output.model_copy(update={"schematic_spec": None}) if circuit else output
            studio_md, studio_files = await asyncio.to_thread(
                self._render_engineering_studio, project.project_id, artifact_id, agent_id, studio_output, card
            )
            if studio_md:
                report = report.rstrip() + "\n\n" + studio_md
            if studio_files:
                usage = {**usage, "studio_files": studio_files}
        concept_prompt = getattr(output, "visual_concept_prompt", "") if isinstance(output, AgentOutputLLM) else ""
        concept_path, img_usage = await self._maybe_generate_concept_image(
            agent_id, project.project_id, artifact_id, concept_prompt
        )
        if concept_path is not None:
            card.key_metrics["concept_image_path"] = str(concept_path)
            report = (
                report.rstrip()
                + f"\n\n## 컨셉 예상도 ({self.settings.image_model})\n\n"
                + f"![{spec.display_name} 컨셉 예상도]({concept_path.name})\n\n"
                + f"- 파일 경로: `{concept_path}`\n"
            )
            if img_usage:
                usage = {**usage, "concept_image": str(concept_path), "image_model": img_usage.get("model", "")}
        artifact = Artifact(
            release=CURRENT,
            artifact_id=artifact_id,
            project_id=project.project_id,
            artifact_type=spec.artifact_type,
            version=version,
            author=agent_actor(agent_id),
            assumptions=getattr(output, "assumptions", []),
            author_model=f"{usage.get('provider', provider)}:{usage.get('model', model)}",  # 대체 실행 시 실제 모델
            status="draft",
            summary=card,
            content_path=str(content_path),
        )
        if isinstance(output, PPTAgentOutputLLM):
            deck_path_for(artifact).parent.mkdir(parents=True, exist_ok=True)
            deck_path_for(artifact).write_text(output.deck.to_spec().model_dump_json(indent=1), encoding="utf-8")
        if isinstance(output, PMOAgentOutputLLM):
            wbs_path_for(artifact).parent.mkdir(parents=True, exist_ok=True)
            wbs_path_for(artifact).write_text(output.wbs.model_dump_json(indent=1), encoding="utf-8")
        artifact.verification["estimate"] = any(a.source == "estimate" for a in artifact.assumptions)
        if circuit is not None:
            from core.ecad.verify import add_ecad
            text, files = await asyncio.to_thread(add_ecad, artifact, circuit, self.settings)
            report += "\n\n" + text
            usage["studio_files"] = [*usage.get("studio_files", []), *files]
        if agent_id == "me_eng" and getattr(output, "mech_spec", None):
            from core.mech_cad import add_mcad
            import os
            if os.getenv("RDAX_MCAD", "on").lower() != "off":
                text, models = await asyncio.to_thread(add_mcad, artifact, output.mech_spec, self.settings,
                                                      input_artifacts or [], attachments or [])
                report += "\n\n" + text
                usage["studio_files"] = [*usage.get("studio_files", []), *models]
        if getattr(output, "simulation_spec", None):
            usage["simulation_spec"] = output.simulation_spec.model_dump(mode="json")
        if isinstance(output, PPTAgentOutputLLM):
            usage["figure_ids"] = [slide.figure_id for slide in output.deck.slides if slide.figure_id]
        from core.claims import record_claims
        allowed_docs = {k.get("doc_id") for k in knowledge if k.get("doc_id")}
        allowed_docs.update(usage.pop("claim_documents", []))
        await asyncio.to_thread(record_claims, self.settings.db_path, artifact, getattr(output, "claims", []), allowed_docs)
        self.bb.save_artifact(artifact, content=report)
        self._register_artifact_figures(artifact)  # 코어 PR 4: 회로도 · 시뮬레이션 · 컨셉 예상도 → 그림 등록부
        cited = usage.pop("cited_evidence_ids", None) if isinstance(usage, dict) else None
        if cited and self.citation_sink is not None:
            try:
                self.citation_sink(project.project_id, artifact.artifact_id, cited)
            except Exception:  # noqa: BLE001
                log.warning("근거 인용 연결 저장 실패", exc_info=True)
        if evidence_rows and self.evidence_sink is not None:
            try:
                self.evidence_sink(project.project_id, evidence_rows, artifact.artifact_id)
            except Exception:  # noqa: BLE001  근거 저장 실패가 실행을 막지 않게
                log.warning("근거 매트릭스 저장 실패", exc_info=True)
        if knowledge:
            usage = {**usage, "knowledge_hits": len(knowledge)}
        web_hits = sum(len(v) for k, v in web.items() if not k.startswith("_"))
        if web_hits:
            usage = {**usage, "web_hits": web_hits}
        if calc_metrics:
            usage = {**usage, "calc_verified": len(calc_metrics)}
        if self.settings.refine_loop == "on":
            artifact._draft = output
        return artifact, usage

    def _render_engineering_studio(
        self,
        project_id: str,
        artifact_id: str,
        agent_id: str,
        output: AgentOutputLLM,
        card: SummaryCard,
    ) -> tuple[str, list[str]]:
        """Engine 2.4.0: 회로도(SVG+PNG), 물리 시뮬레이션 그래프(PNG) + 웹 시뮬레이터(HTML), 실험셋팅 워크북(XLSX) 생성."""
        if not (output.schematic_spec or output.simulation_spec or output.lab_setup_spec):
            return "", []
        from core.engineering_studio import (
            build_lab_setup_xlsx,
            render_interactive_simulator_html,
            render_schematic_svg,
            render_simulation_plots_png,
        )

        proj_dir = self.settings.workspace_dir / safe_name(project_id)
        fig_dir = proj_dir / "figures"
        out_dir = proj_dir / "outputs"
        sections: list[str] = ["## 공학 시각화 · 시뮬레이션 · 실험 셋팅 패키지 (Engine 2.4)"]
        generated_files: list[str] = []

        from core.physics_models import domain_of_topology

        domain = domain_of_topology(output.schematic_spec.topology) if output.schematic_spec is not None else ""
        if output.schematic_spec is not None:
            try:
                svg_path = out_dir / f"{artifact_id}_schematic.svg"
                png_path = fig_dir / f"{artifact_id}_schematic.png"
                res = render_schematic_svg(output.schematic_spec, svg_path, png_path)
                card.key_metrics["schematic_svg_path"] = res["svg_path"]
                card.key_metrics["schematic_status"] = res["structure_status"]
                generated_files.append(res["svg_path"])
                sections.append(f"### 1. 벡터 회로도 · 블록도: {output.schematic_spec.title}")
                if res["structure_status"] != "complete":
                    sections.append("- 구조 상태: **" + {"partial": "부분 구조", "incomplete": "근거 부족"}[res["structure_status"]]
                                    + "**. 필요 입력: " + "; ".join(res["needs"]))
                if res.get("png_path"):
                    card.key_metrics["schematic_png_path"] = res["png_path"]
                    generated_files.append(res["png_path"])
                    sections.append(f"![{output.schematic_spec.title}]({Path(res['png_path']).name})")
                    sections.append(f"- 회로도 PNG (PPT/보고서 삽입용): `{res['png_path']}`")
                sections.append(f"- 벡터 회로도 SVG (무손실 확대용): `{res['svg_path']}`")
                for sh in res["sheets"][1:]:
                    generated_files.append(sh["svg_path"])
                    if sh["png_path"]:
                        generated_files.append(sh["png_path"])
                    sections.append(f"- 추가 시트 {sh['sheet']}: `{sh['svg_path']}`")
                if res["off_sheet_connectors"]:
                    sections.append(f"- 시트 경계 연결(Off-Sheet Connector) {len(res['off_sheet_connectors'])}건")
                if self.ontology_sink is not None:
                    try:
                        self.ontology_sink(project_id, output.schematic_spec, artifact_id)
                    except Exception:  # noqa: BLE001
                        log.debug("회로도 온톨로지 동기화 실패", exc_info=True)
            except Exception as exc:  # noqa: BLE001
                log.warning("회로도 SVG/PNG 생성 실패(%s): %s", agent_id, exc, exc_info=True)

        if output.simulation_spec is not None:
            try:
                plot_png = fig_dir / f"{artifact_id}_sim_plots.png"
                sim_html = out_dir / f"{artifact_id}_simulator.html"
                plot_res = render_simulation_plots_png(output.simulation_spec, plot_png, domain=domain)
                sections.append(f"### 2. 물리 시뮬레이션: {output.simulation_spec.title}")
                card.key_metrics["sim_status"] = plot_res["status"]
                if plot_res["status"] != "generated":
                    missing = ", ".join(plot_res.get("missing_inputs") or []) or "없음"
                    sections.append(
                        "- 시뮬레이션 미생성: 등록 물리 모델 조건을 충족하지 않는다. "
                        f"누락 입력: {missing}. 사유: {'; '.join(plot_res.get('reasons') or [])}"
                    )
                else:
                    card.key_metrics["sim_plot_path"] = plot_res["png_path"]
                    card.key_metrics["sim_model_id"] = plot_res["model_id"]
                    card.key_metrics["sim_figure_kind"] = plot_res["figure_kind"]
                    generated_files.append(plot_res["png_path"])
                    sections.append(f"![{output.simulation_spec.title}]({plot_png.name})")
                    sections.append(f"- 모델: `{plot_res['model_id']}` · 그림 종류: {plot_res['figure_kind']}")
                    kpi = plot_res.get("kpi", {})
                    if "eff_proposed_pct" in kpi:
                        card.key_metrics["sim_efficiency_pct"] = kpi["eff_proposed_pct"]
                        sections.append(
                            f"- 기준점 계산 요약: 제안 효율 **{kpi.get('eff_proposed_pct')}%** "
                            f"(비교군 {kpi.get('eff_baseline_pct')}%, 비교군 소자값은 모델 가정값), 총 소자 손실 **{kpi.get('loss_proposed_w')}W**, "
                            f"예상 접합부 온도 **{kpi.get('tj_proposed_c')}°C**, 드레인 피크 **{kpi.get('vds_peak_proposed_v')}V**"
                        )
                    if plot_res["model_id"] == "MODEL_RF_GAN_HB_V1":
                        render_interactive_simulator_html(output.simulation_spec, sim_html)
                        card.key_metrics["simulator_html_path"] = str(sim_html)
                        generated_files.append(str(sim_html))
                        sections.append(f"- 대화형 웹 시뮬레이터 (브라우저 슬라이더 조작): `{sim_html}`")
                    sections.append(f"- 비교 그래프 PNG: `{plot_png}`")
            except Exception as exc:  # noqa: BLE001
                log.warning("시뮬레이션 그래프/웹앱 생성 실패(%s): %s", agent_id, exc, exc_info=True)

        if output.lab_setup_spec is not None:
            try:
                lab_xlsx = out_dir / f"{artifact_id}_lab_setup.xlsx"
                lab_res = build_lab_setup_xlsx(output.lab_setup_spec, lab_xlsx)
                card.key_metrics["lab_setup_xlsx_path"] = lab_res["xlsx_path"]
                generated_files.append(lab_res["xlsx_path"])
                sections.append(f"### 3. 실측값 입력형 실험환경 셋팅 워크북: {output.lab_setup_spec.title}")
                sections.append(
                    f"- 실험 셋팅 및 자동 PASS/FAIL 판정 엑셀 ({lab_res['equipment_count']}개 장비 셋팅 · "
                    f"{lab_res['measurement_count']}개 측정 항목): `{lab_xlsx}`"
                )
                if not lab_res.get("limits_approved"):
                    sections.append("- 판정 기준 미승인: 실측 업로드 시 서버 판정은 INDETERMINATE 로 표기된다(승인 후 확정).")
            except Exception as exc:  # noqa: BLE001
                log.warning("실험환경 셋팅 엑셀 생성 실패(%s): %s", agent_id, exc, exc_info=True)

        return ("\n\n".join(sections) + "\n" if len(sections) > 1 else ""), generated_files


def wbs_markdown(wbs: Any) -> str:
    rows = ["## WBS 표", "", f"총 {wbs.total_weeks}주 · 계획 예산 {wbs.total_budget_krw:,}원", "",
            "| ID | 단계 | 직군 | 작업 | 산출물 | 시작 주 | 기간(주) | 비용(원) | 선행 |",
            "|---|---|---|---|---|---|---|---|---|"]
    for t in sorted(wbs.tasks, key=lambda t: (t.start_week, t.task_id)):
        rows.append(f"| {t.task_id} | {t.phase} | {t.discipline} | {t.task_name} | {t.deliverable} | "
                    f"{t.start_week} | {t.duration_weeks} | {t.est_cost_krw:,} | {t.dependency or '-'} |")
    total = sum(t.est_cost_krw for t in wbs.tasks)
    rows.append(f"\n작업 비용 합계: {total:,}원")
    return "\n".join(rows) + "\n"
