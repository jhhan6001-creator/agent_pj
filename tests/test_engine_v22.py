"""AX Engine 2.2.0 (Stage 2 멀티모달 LLM-RAG 및 시각 도면 PPT) 종합 테스트."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from pptx import Presentation

from core.api_server import create_app
from core.llm_clients import MockLLMClient
from core.schemas import IncomingEvent, SlideDeckSpec, SlideItem
from core.versions import ENGINE
from mcp_servers.ppt_render import _image_dimensions_px, _resolve_safe_image_path, render_deck
from mcp_servers.rag_server import RagService, chunk_text, extract_pdf_figures

from .conftest import make_engine


def _make_png(width: int = 32, height: int = 32) -> bytes:
    """외부 라이브러리 없이 유효한 RGBA PNG 바이트를 생성한다."""
    raw = b"".join(b"\x00" + b"\x1b\x2a\x4a\xff" * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def test_engine_version_is_at_least_2_2_0():
    assert tuple(int(x) for x in ENGINE.split(".")[:3]) >= (2, 2, 0)


def test_stage2_chunk_text_preserves_markdown_tables_and_adds_overlap():
    intro = "서론 문단입니다. " * 90
    table = (
        "| 항목 | 주파수 | 출력 | 효율 |\n"
        "|---|---|---|---|\n"
        + "\n".join(f"| 조건{i} | 1.0 MHz | {10 + i} W | {82 + i}% |" for i in range(12))
    )
    outro = "결론 문단입니다. " * 90
    md = f"{intro}\n\n{table}\n\n{outro}"

    chunks = chunk_text(md, size=900, overlap=120)
    assert len(chunks) >= 3
    table_chunks = [c for c in chunks if "| 항목 | 주파수 |" in c]
    assert len(table_chunks) == 1
    assert "| 조건11 | 1.0 MHz | 21 W | 93% |" in table_chunks[0]


async def test_stage2_pdf_figure_extraction_and_llm_hybrid_rag(settings, tmp_path: Path):
    pdf_path = tmp_path / "rf_circuit_study.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 70), "1.0 MHz Class-E GaN RF Power Amplifier Topology & Thermal Impedance Data")
    big_pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 220, 160), False)
    big_pix.clear_with(200)
    page.insert_image(pymupdf.Rect(50, 120, 270, 280), pixmap=big_pix)
    doc.save(str(pdf_path))
    doc.close()

    figs = extract_pdf_figures(pdf_path, tmp_path / "figs", "rf_study")
    assert 1 in figs and len(figs[1]) == 1 and figs[1][0].is_file()

    expanded_calls: list[str] = []

    class ExpandLLM(MockLLMClient):
        async def generate_text(self, provider, model, system_prompt, user_prompt):
            expanded_calls.append(user_prompt)
            return "Class-E GaN RF amplifier 1.0 MHz impedance matching", {"input_tokens": 10, "output_tokens": 8}

    settings.mock_llm = False
    settings.rag_llm_assist = True
    settings.api_keys = {"claude": "test", "openai": "", "gemini": ""}
    rag = RagService(settings, llm=ExpandLLM())
    try:
        ing = await rag.ingest_document(str(pdf_path), tier="project", project_id="p_stage2", domain="hw", is_test=True)
        assert ing["extracted_figures"] == 1
        assert ing["figure_paths"] and Path(ing["figure_paths"][0]).is_file()

        hits = await rag.search_knowledge("고주파 증폭 회로", project_id="p_stage2", include_test=True)
        assert expanded_calls == ["고주파 증폭 회로"]
        assert hits and hits[0]["figure_paths"]
        assert "vector_score" in hits[0]
    finally:
        rag.close()


async def test_stage2_visual_figure_slide_and_targeted_slide_revision(settings, tmp_path: Path):
    settings.ppt_visual_qa = False
    engine = make_engine(settings)
    proj_dir = settings.workspace_dir / "p_vis"
    fig_dir = proj_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    img_path = fig_dir / "concept_render.png"
    img_path.write_bytes(_make_png(32, 32))
    assert _image_dimensions_px(img_path) == (32, 32)

    outside = tmp_path / "secret.png"
    outside.write_bytes(_make_png(16, 16))
    assert _resolve_safe_image_path(str(outside), [proj_dir]) is None
    assert _resolve_safe_image_path(str(img_path), [proj_dir]) == img_path.resolve()

    deck = SlideDeckSpec(
        deck_title="플렉서블 RF 핸드헬드 PoC",
        subtitle="Engine 2.2.0 시각 보고서",
        slides=[
            SlideItem(slide_no=1, layout_type="cover", action_title="플렉서블 RF 핸드헬드 PoC", subtitle="선행연구팀"),
            SlideItem(
                slide_no=2,
                layout_type="visual_figure",
                action_title="FPCB + LSR 일체형 전극 단면 및 컨셉 예상도",
                image_path=str(img_path),
                image_caption="그림 1. FPCB 중립축 배치 및 LSR 오버몰딩 단면 예상도",
                bullets=["곡률 반경 15mm 이하 밀착 유지", "열전도 실리콘 패드로 핫스팟 억제"],
            ),
        ],
    )
    out_pptx = proj_dir / "outputs" / "visual_test.pptx"
    infos = render_deck(deck, out_pptx, None, proj_dir / "charts", allowed_image_roots=[proj_dir])
    assert out_pptx.is_file()
    assert len(infos) == 2 and infos[1].layout_type == "visual_figure" and not infos[1].overflow
    assert len(Presentation(str(out_pptx)).slides) == 2

    # 코어 PR 4: 그림 등록부에 등록된 그림만 노출한다 (폴더에 놓였을 뿐인 미등록 파일은 제외)
    from core.figure_registry import FigureRegistry

    (fig_dir / "stray_unregistered.png").write_bytes(_make_png(8, 8))
    fig = FigureRegistry(settings.db_path).register("p_vis", img_path, "document_figure", "concept_study.pdf",
                                                     test_id="concept_render")
    proj = engine.bb.get_project("p_vis", "시각 테스트 과제")
    prompt = engine.runner.build_user_prompt(proj, "PPT 작성", [], target_agent_id="ppt_builder")
    assert "<available_visual_assets>" in prompt and "concept_render.png" in prompt
    assert fig["figure_id"] in prompt and "stray_unregistered.png" not in prompt

    ref_note = proj_dir / "extra_spec.md"
    ref_note.write_text("추가 시험 데이터: 1.0 MHz 에서 효율 88% 실측", encoding="utf-8")
    await engine.handle_event(IncomingEvent(
        event_id="ev_vis_1", project_id="p_vis", thread_id="t_vis", source="cli",
        actor={"id": "lead_1", "name": "팀장", "role": "lead"}, message="RF PoC 제안서 작성해줘",
    ))
    await engine.resume("p_vis", "approve")
    with TestClient(create_app(engine)) as client:
        r = client.post("/api/projects/p_vis/ppt/revise", json={
            "slide_no": 2,
            "feedback": "2번 슬라이드에 실측 효율 88%와 도면을 반영해줘",
            "attachments": ["extra_spec.md"],
        })
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True and body["slide_no"] == 2
