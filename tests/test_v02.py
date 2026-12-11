"""v0.2 테스트: 템플릿, PPT 빌더(+QA 수정 루프), 멀티모달 RAG, MCP 연동 (API 키 불필요)."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from pptx import Presentation

from adapters.slack_app import SlackAdapter, gate_blocks
from core.config import Settings
from core.llm_clients import MockLLMClient
from core.mcp_client import MCPGateway
from core.schemas import Actor, IncomingEvent, SlideDeckSpec, SlideItem, TableData
from mcp_servers.ppt_builder_server import PptBuilderService
from mcp_servers.ppt_render import render_deck, sample_deck
from mcp_servers.rag_server import RagService, chunk_text, pptx_text_pages
from scripts.create_default_template import create_template
from tests.conftest import make_engine

HAS_SOFFICE = shutil.which("soffice") is not None


def make_pdf(path: Path, texts: list[str]) -> Path:
    doc = pymupdf.open()
    for t in texts:
        page = doc.new_page()
        page.insert_text((72, 72), t, fontname="korea", fontsize=12)
    doc.save(str(path))
    return path


def _event(message: str, project: str = "C01") -> IncomingEvent:
    return IncomingEvent(event_id=f"e_{abs(hash(message))}", project_id=project, thread_id="t1", source="cli",
                         actor=Actor(id="lead_01", name="팀장", role="lead"), message=message)


@pytest.fixture
def template(tmp_path: Path) -> Path:
    return create_template(tmp_path / "master_template.pptx")


# ------------------------------------------------------------------ 템플릿 / 렌더
def test_template_has_seven_layout_examples(template: Path):
    prs = Presentation(str(template))
    assert len(prs.slides) == 7
    assert round(prs.slide_width / 914400, 2) == 13.33


def test_render_deck_replaces_template_slides_and_adds_notes(tmp_path: Path, template: Path):
    out = tmp_path / "deck.pptx"
    infos = render_deck(sample_deck(), out, template, tmp_path / "charts")
    prs = Presentation(str(out))
    assert len(prs.slides) == 7 and not any(i.overflow for i in infos)
    notes = prs.slides[1].notes_slide.notes_text_frame.text
    assert "의료기기" in notes
    assert (tmp_path / "charts" / "chart_s04.png").exists()


def test_heuristic_overflow_detected(tmp_path: Path):
    long = "아주 긴 문장 " * 150
    deck = SlideDeckSpec(deck_title="t", subtitle="s", slides=[
        SlideItem(slide_no=1, layout_type="exec_summary", action_title="요약", bullets=[long, long, long]),
    ])
    infos = render_deck(deck, tmp_path / "o.pptx", None, tmp_path)
    assert infos[0].overflow


class _QAFailOnce(MockLLMClient):
    """첫 번째 Vision QA 에서 2번 슬라이드를 넘침으로 판정."""

    def __init__(self):
        super().__init__()
        self.qa_calls = 0

    async def generate_vision(self, provider, model, system_prompt, user_prompt, images, response_schema=None):
        if response_schema is not None:
            self.qa_calls += 1
            if user_prompt.startswith("2번") and self.qa_calls <= 7:
                return response_schema.model_validate(
                    {"passed": False, "issues": [{"type": "overflow", "description": "카드 텍스트 넘침"}]}), {}
        return await super().generate_vision(provider, model, system_prompt, user_prompt, images, response_schema)


@pytest.mark.skipif(not HAS_SOFFICE, reason="슬라이드 PNG 변환용 LibreOffice 필요")
async def test_ppt_visual_qa_self_correction(settings: Settings, template: Path):
    settings.template_path = template
    llm = _QAFailOnce()
    svc = PptBuilderService(settings, llm)
    res = await svc.build_presentation(sample_deck().model_dump_json(), "C01", "qa_test.pptx")
    assert res["render_method"] == "libreoffice"
    assert res["qa_passed"] is True
    assert res["qa_fix_log"] and res["qa_fix_log"][0]["slide_no"] == 2
    assert "1.5pt" in res["qa_fix_log"][0]["action"]
    assert Path(res["pptx_path"]).exists()


async def test_ppt_build_without_qa(settings: Settings, template: Path):
    settings.template_path = template
    res = await PptBuilderService(settings, MockLLMClient()).build_presentation(
        sample_deck().model_dump_json(), "C01", "plain", enable_visual_qa=False)
    assert res["pptx_path"].endswith("plain.pptx") and res["render_method"] == "disabled"
    assert res["slide_count"] == 7


# ------------------------------------------------------------------ RAG
def test_chunk_text_splits_long_markdown():
    chunks = chunk_text("## a\n" + "가" * 4000)
    assert len(chunks) >= 3 and all(len(c) <= 1800 for c in chunks)


def test_pptx_text_fallback_extracts_tables(template: Path):
    pages = pptx_text_pages(template)
    assert len(pages) == 7
    assert "| 항목 | 자사안 |" in pages[2].text


async def test_rag_ingest_and_project_isolation(settings: Settings, tmp_path: Path):
    svc = RagService(settings, MockLLMClient())
    try:
        pdf = make_pdf(tmp_path / "cooling.pdf", ["쿨링 플레이트 15도 유지 실험 결과", "표피 온도 42도 화상 한계"])
        res = await svc.ingest_document(str(pdf), "project", "C01", "hw")
        assert res["pages"] == 2 and res["chunks"] == 2 and res["multimodal_pages"] == 2
        assert Path(settings.workspace_dir / "C01" / "parsed_pages" / "cooling_p1.png").exists()

        hits = await svc.search_knowledge("쿨링 플레이트 온도", "C01")
        assert hits and hits[0]["source_file"] == "cooling.pdf" and hits[0]["image_path"]
        assert await svc.search_knowledge("쿨링 플레이트 온도", "C99") == []  # 다른 프로젝트 차단
        assert await svc.search_knowledge("쿨링", "C01", domain="fw") == []

        # 회사 공용 문서는 모든 프로젝트에서 검색
        await svc.ingest_document(str(make_pdf(tmp_path / "policy.pdf", ["사내 안전 규정 접촉 온도 상한"])),
                                  "company", "C01")
        other = await svc.search_knowledge("안전 규정", "C99")
        assert other and other[0]["tier"] == "company"

        # 재등록 시 중복 없이 교체
        await svc.ingest_document(str(pdf), "project", "C01", "hw")
        assert len(await svc.search_knowledge("온도", "C01", tiers=["project"], top_k=20)) == 2

        with pytest.raises(ValueError):
            await svc.ingest_document(str(pdf), "project", "GLOBAL")
    finally:
        svc.close()


# ------------------------------------------------------------------ 엔진 / MCP 연동
async def test_engine_injects_knowledge_and_builds_pptx(settings: Settings, tmp_path: Path, template: Path):
    settings.template_path = template
    settings.ppt_visual_qa = False
    engine = make_engine(settings)
    pdf = make_pdf(tmp_path / "paper.pdf", ["RF 고주파 기전 콜라겐 리모델링 논문"])
    res = await engine.ingest_attachments("C01", [str(pdf), str(tmp_path / "memo.txt")])
    assert len(res) == 1 and res[0]["pages"] == 1

    result = await engine.handle_event(_event("RF 고주파 PoC 제안 부탁해"))
    assert result.kind == "gate"
    assert any(u.get("knowledge_hits") for u in result.usage)  # 리서처 등에 지식 주입됨

    final = await engine.resume("C01", "approve")
    assert final.kind == "completed" and len(final.files) == 1
    assert final.files[0].endswith(".pptx") and Path(final.files[0]).exists()
    assert any("PPT 생성 완료" in n for n in final.notes)
    await engine.close()


async def test_mcp_disabled_keeps_storyboard(settings: Settings):
    settings.mcp_enabled = False
    engine = make_engine(settings)
    await engine.handle_event(_event("RF PoC 제안"))
    final = await engine.resume("C01", "approve")
    assert final.kind == "completed" and final.files == []
    assert "스토리보드만" in final.notes[0]


async def test_mcp_stdio_transport_smoke(settings: Settings, tmp_path: Path, template: Path):
    """실제 하위 프로세스(stdio) MCP 서버로 검색/PPT 도구 호출."""
    settings.template_path = template
    gw = MCPGateway(settings, "stdio")
    try:
        assert await gw.search_knowledge("아무거나", "C01") == []
        res = await gw.build_presentation(sample_deck().model_dump_json(), "C01", "stdio.pptx", False)
        assert Path(res["pptx_path"]).exists()
    finally:
        await gw.close()


# ------------------------------------------------------------------ Slack
class _FakeClient:
    def __init__(self):
        self.uploads: list[dict[str, Any]] = []
        self.posts: list[dict[str, Any]] = []

    async def files_upload_v2(self, **kw):
        self.uploads.append(kw)

    async def chat_postMessage(self, **kw):
        self.posts.append(kw)
        return {"ts": "1.1"}


async def test_slack_gate_label_and_pptx_upload(settings: Settings, tmp_path: Path):
    settings.slack_bot_token, settings.slack_app_token = "xoxb-test", "xapp-test"
    settings.mcp_enabled = False
    adapter = SlackAdapter(settings, engine=make_engine(settings))
    gate = await adapter.engine.handle_event(_event("RF PoC 제안"))
    assert gate_blocks(gate)[1]["elements"][0]["text"]["text"] == "✅ 승인 및 PPT 생성"

    pptx = tmp_path / "x.pptx"
    pptx.write_bytes(b"pptx")
    gate.kind, gate.files = "completed", [str(pptx)]
    client = _FakeClient()
    await adapter.post_result(client, "C01", "t1", gate)
    assert client.uploads[0]["title"] == "결과 PPT (선행과제 기획안 초안)"
    assert client.uploads[0]["thread_ts"] == "t1"
