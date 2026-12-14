"""템플릿 기반 PPT 빌더 & Visual QA MCP 서버 (명세서 v0.2 5장).

    python mcp_servers/ppt_builder_server.py   # stdio MCP 서버로 실행 (보통 core/mcp_client.py 가 자동 실행)

1. SlideDeckSpec JSON → matplotlib 차트(300dpi) → python-pptx 로 템플릿 슬롯 주입 (+발표자 노트)
2. Visual QA: 슬라이드 PNG (Windows PowerPoint COM → LibreOffice) → Vision 모델이 넘침/겹침/여백 검수
   PNG 를 만들 수 없으면 0토큰 텍스트 넘침 휴리스틱만 사용
3. 문제 슬라이드는 폰트 1.5pt 축소 → 불릿 축약 순으로 최대 2회 자동 수정 후 재렌더링
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.blackboard import safe_name  # noqa: E402
from core.config import Settings, load_settings  # noqa: E402
from core.llm_clients import LLMClientProtocol  # noqa: E402
from core.schemas import SlideDeckSpec  # noqa: E402
from mcp_servers.ppt_render import export_slides_png, render_deck, shorten  # noqa: E402

log = logging.getLogger("rdax.ppt_server")

FONT_STEP = 1.5
QA_CONCURRENCY = 4

QA_PROMPT = """\
너는 경영진 보고용 슬라이드의 시각 품질 검수자다. 이미지는 16:9 슬라이드 한 장이다.
아래 4가지만 검사하라. 사소한 취향 문제는 무시한다.
1. overflow: 텍스트가 도형/표 칸/슬라이드 밖으로 넘치거나 잘림
2. overlap: 텍스트와 표/차트/도형이 겹침
3. whitespace: 한쪽이 거의 비어 있는 등 심각한 여백 불균형
4. label: 차트 축 이름·단위·범례가 세로로 쪼개지거나 글자가 깨져 읽기 어려움
description 에는 어느 위치(제목/표/차트/좌측 본문 등)의 무엇이 문제인지 한 문장으로 쓴다.
문제가 없으면 passed=true, issues=[] 로 답한다."""


class SlideQAIssue(BaseModel):
    type: Literal["overflow", "overlap", "whitespace", "label"]
    description: str


class SlideQALLM(BaseModel):
    passed: bool
    issues: list[SlideQAIssue] = Field(default_factory=list)


class PptBuilderService:
    def __init__(self, settings: Settings, llm: Optional[LLMClientProtocol] = None):
        self.settings = settings
        if llm is None:
            from core.engine import build_llm
            llm = build_llm(settings)
        self.llm = llm

    async def _vision_qa(self, pngs: dict[int, Path]) -> tuple[dict[int, list[str]], list[dict[str, Any]]]:
        """슬라이드 번호 → 문제 목록. Vision 을 쓸 수 없으면 빈 결과."""
        try:
            provider, model = self.settings.resolve_vision()
        except RuntimeError:
            return {}, []
        sem = asyncio.Semaphore(QA_CONCURRENCY)
        usages: list[dict[str, Any]] = []

        async def check(no: int, png: Path) -> tuple[int, list[str]]:
            async with sem:
                try:
                    res, usage = await self.llm.generate_vision(
                        provider, model, QA_PROMPT, f"{no}번 슬라이드를 검수하라.", [png.read_bytes()], SlideQALLM)
                    usages.append(usage)
                except Exception as exc:  # noqa: BLE001
                    log.warning("슬라이드 %d Vision QA 실패(통과 처리): %s", no, exc)
                    return no, []
            if res.passed and not res.issues:
                return no, []
            return no, [f"{i.type}: {i.description}" for i in res.issues] or ["vision: 품질 문제"]

        results = await asyncio.gather(*[check(no, p) for no, p in pngs.items()])
        return {no: issues for no, issues in results if issues}, usages

    async def build_presentation(self, deck_spec_json: str, project_id: str,
                                 output_filename: str = "exec_pitch_v1.pptx",
                                 enable_visual_qa: bool = True) -> dict[str, Any]:
        deck = SlideDeckSpec.model_validate_json(deck_spec_json) if isinstance(deck_spec_json, str) \
            else SlideDeckSpec.model_validate(deck_spec_json)
        if not deck.slides:
            raise ValueError("slides 가 비어 있습니다.")
        name = safe_name(Path(output_filename).name)
        if not name.lower().endswith(".pptx"):
            name += ".pptx"
        proj_dir = self.settings.workspace_dir / safe_name(project_id)
        out_path = proj_dir / "outputs" / name
        chart_dir = proj_dir / "charts"
        qa_dir = proj_dir / "qa" / Path(name).stem
        template = self.settings.template_path if self.settings.template_path.exists() else None
        if template is None:
            log.warning("템플릿이 없어 기본 빈 프레젠테이션을 사용합니다: %s", self.settings.template_path)

        font_deltas: dict[int, float] = {}
        fix_log: list[dict[str, Any]] = []
        usages: list[dict[str, Any]] = []
        render_method = "none"
        qa_passed = True
        problems: dict[int, list[str]] = {}
        do_qa = enable_visual_qa and self.settings.ppt_visual_qa
        max_fix = self.settings.ppt_qa_max_fix
        recheck: Optional[set[int]] = None  # None 이면 전체 검수

        allowed_roots = [proj_dir, self.settings.workspace_dir / GLOBAL_DIR] if (GLOBAL_DIR := "GLOBAL") else [proj_dir]
        for attempt in range(max_fix + 1):
            infos = await asyncio.to_thread(
                render_deck, deck, out_path, template, chart_dir, font_deltas, project_id, allowed_roots
            )
            # 1) 0토큰 휴리스틱
            problems = {i.slide_no: [f"overflow(추정): {', '.join(i.overflow)}"] for i in infos if i.overflow}
            # 2) 렌더 이미지 기반 Vision QA
            if do_qa:
                pngs, render_method = await asyncio.to_thread(export_slides_png, out_path, qa_dir / f"try{attempt}")
                if pngs:
                    numbered = {item.slide_no: png for item, png in zip(sorted(deck.slides, key=lambda s: s.slide_no), pngs)}
                    if recheck is not None:
                        numbered = {k: v for k, v in numbered.items() if k in recheck}
                    vision_issues, u = await self._vision_qa(numbered)
                    usages.extend(u)
                    for no, issues in vision_issues.items():
                        problems.setdefault(no, []).extend(issues)
            if not problems:
                qa_passed = True
                break
            qa_passed = False
            if attempt == max_fix:
                break
            # 3) 자동 수정: 1회차 폰트 축소, 2회차부터 불릿 축약 + 추가 축소
            for no, issues in problems.items():
                font_deltas[no] = font_deltas.get(no, 0.0) - FONT_STEP
                action = f"본문 폰트 {FONT_STEP}pt 축소 (누적 {font_deltas[no]}pt)"
                if attempt >= 1:
                    for item in deck.slides:
                        if item.slide_no == no:
                            item.bullets = [shorten(b, 30) for b in item.bullets]
                    action += " + 불릿 핵심어 축약"
                fix_log.append({"attempt": attempt + 1, "slide_no": no, "issues": issues, "action": action})
            recheck = set(problems)

        return {
            "pptx_path": str(out_path),
            "qa_passed": qa_passed,
            "qa_fix_log": fix_log,
            "remaining_issues": {str(k): v for k, v in problems.items()},
            "slide_count": len(deck.slides),
            "render_method": render_method if do_qa else "disabled",
            "qa_dir": str(qa_dir) if do_qa and qa_dir.exists() else "",
            "template": str(template) if template else "",
            "llm_tokens": sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in usages),
        }


# ======================================================================= MCP 서버
_service: Optional[PptBuilderService] = None


def get_service() -> PptBuilderService:
    global _service
    if _service is None:
        settings = load_settings()
        settings.ensure_dirs()
        _service = PptBuilderService(settings)
    return _service


def set_service(service: Optional[PptBuilderService]) -> None:
    global _service
    _service = service


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-ppt-builder")

    @mcp.tool
    async def build_presentation(deck_spec_json: str, project_id: str, output_filename: str = "exec_pitch_v1.pptx",
                                 enable_visual_qa: bool = True) -> dict:
        """SlideDeckSpec JSON 으로 템플릿 기반 .pptx 를 만들고 Visual QA(최대 2회 자동 수정)를 수행한다."""
        return await get_service().build_presentation(deck_spec_json, project_id, output_filename, enable_visual_qa)

    return mcp


mcp = build_server()


if __name__ == "__main__":
    # stdio (기본) 또는 --http --port 8002 (v0.4 HTTP 상주 모드)
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8002)
