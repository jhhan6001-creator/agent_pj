"""Connect 독립 설치 파일·트레이·바로가기 및 AX Engine Stage 2(멀티모달 LLM-RAG & 시각 PPT) 종합 테스트."""
from __future__ import annotations

import json
import struct
from datetime import datetime
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from connect import CONNECT_VERSION
from connect.icons import (
    TRAY_SIZES,
    TRAY_STATES,
    build_ico,
    export_icon_pack,
    render_png,
    render_svg,
    resolve_tray_state,
    tray_tooltip,
)
from connect.installer import (
    InstallOptions,
    generate_pairing_code,
    registration_url,
    run_install,
    run_uninstall,
)
from connect.shortcuts import (
    CONNECT_SHORTCUT_NAME,
    DASHBOARD_SHORTCUT_NAME,
    autostart_command,
    get_autostart,
    open_dashboard,
    set_autostart,
    validate_dashboard_url,
    write_url_shortcut,
)
from connect.tray import (
    CMD_EXPORT_DIAG,
    CMD_OPEN_DASHBOARD,
    CMD_OPEN_STATUS,
    CMD_PAUSE_1H,
    CMD_PAUSE_UNTIL_RESUME,
    CMD_RECHECK_ACTIVE,
    CMD_RESUME,
    ConnectTrayController,
    breathe_opacity,
)
from core.api_server import create_app
from core.llm_clients import MockLLMClient
from core.schemas import IncomingEvent, SlideDeckSpec, SlideItem
from mcp_servers.ppt_render import _image_dimensions_px, _resolve_safe_image_path, render_deck
from mcp_servers.rag_server import RagService, chunk_text, extract_pdf_figures

from .conftest import make_engine


class FakeWinReg:
    """Windows 레지스트리를 건드리지 않고 HKCU Run 동작을 검증하는 인메모리 더블."""

    HKEY_CURRENT_USER = 1
    KEY_READ = 0x20019
    REG_SZ = 1

    def __init__(self) -> None:
        self.store: dict[tuple[int, str], dict[str, str]] = {}

    def CreateKey(self, root: int, path: str) -> tuple[int, str]:
        self.store.setdefault((root, path), {})
        return (root, path)

    def OpenKey(self, root: int, path: str, _res: int = 0, _acc: int = 0) -> tuple[int, str]:
        if (root, path) not in self.store:
            raise FileNotFoundError(path)
        return (root, path)

    def SetValueEx(self, key: tuple[int, str], name: str, _res: int, _typ: int, value: str) -> None:
        self.store[key][name] = value

    def QueryValueEx(self, key: tuple[int, str], name: str) -> tuple[str, int]:
        if name not in self.store.get(key, {}):
            raise FileNotFoundError(name)
        return self.store[key][name], self.REG_SZ

    def DeleteValue(self, key: tuple[int, str], name: str) -> None:
        if name not in self.store.get(key, {}):
            raise FileNotFoundError(name)
        del self.store[key][name]

    def CloseKey(self, _key: tuple[int, str]) -> None:
        return None


# =====================================================================
# 1. Connect 독립 패키지: 4상태 트레이 아이콘 · 메뉴 · 바로가기 · 4단계 설치기
# =====================================================================
def test_connect_icons_multi_size_ico_and_svg(tmp_path: Path):
    for st in TRAY_STATES:
        ico = build_ico(st)
        reserved, kind, count = struct.unpack("<HHH", ico[:6])
        assert (reserved, kind, count) == (0, 1, len(TRAY_SIZES))
        for sz in TRAY_SIZES:
            png = render_png(st, sz)
            assert png[:8] == b"\x89PNG\r\n\x1a\n"
            assert _image_dimensions_px_bytes(png) == (sz, sz)
            svg = render_svg(st, sz)
            assert f'width="{sz}"' in svg
            if st == "disconnected":
                assert "stroke-dasharray" in svg

    written = export_icon_pack(tmp_path / "icons")
    assert (tmp_path / "icons" / "rdax_connect_app.ico").is_file()
    assert len(written) == len(TRAY_STATES) * (1 + len(TRAY_SIZES)) + 1


def _image_dimensions_px_bytes(png: bytes) -> tuple[int, int]:
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


def test_connect_tray_state_resolution_and_breathe_motion():
    usable_codex = {"provider": "codex", "allowed": True, "installed": True, "auth": {"state": "signed_in"}, "limits": []}
    assert resolve_tray_state(providers=[usable_codex]) == "connected"
    assert resolve_tray_state(providers=[usable_codex], running_jobs=1) == "running"
    assert resolve_tray_state(providers=[usable_codex], pending_approvals=2) == "needs_action"
    assert resolve_tray_state(providers=[usable_codex], paused=True) == "disconnected"
    assert resolve_tray_state(providers=[usable_codex], server_online=False) == "disconnected"
    high_limit = {**usable_codex, "limits": [{"window_minutes": 300, "used_percent": 85}]}
    assert resolve_tray_state(providers=[high_limit]) == "needs_action"

    # 2.4초 주기 명도 호흡: 0초=1.0, 1.2초(반주기)=0.35, 애니메이션 꺼짐=항상 1.0
    assert breathe_opacity(0.0, animations_enabled=True) == 1.0
    assert breathe_opacity(1.2, animations_enabled=True) == 0.35
    assert breathe_opacity(1.2, animations_enabled=False) == 1.0
    assert "연결됨" in tray_tooltip("connected", device_name="개발PC-01", summary="방금 확인")


def test_connect_tray_menu_pause_cooldown_and_scrubbed_diagnostics(tmp_path: Path):
    opened_urls: list[str] = []
    opened_tabs: list[str] = []
    probe_calls: list[bool] = []

    def fake_probe(*, active: bool = False) -> list[dict[str, Any]]:
        probe_calls.append(active)
        return [{
            "provider": "codex",
            "allowed": True,
            "installed": True,
            "version": "0.177.0",
            "auth": {"state": "signed_in", "method": "subscription"},
            "plan": {"value": "plus", "source": "official"},
            "limits": [],
            "message": "계정 user@example.com bearer=secret_token_123456",
        }]

    ctrl = ConnectTrayController(
        dashboard_url="https://rd-ax.ziaco.dev",
        device_name="개발PC-01",
        user_label="김연구",
        install_dir=tmp_path / "app",
        data_dir=tmp_path / "data",
        probe_fn=fake_probe,
        browser_opener=lambda u: (opened_urls.append(u), True)[1],
        on_open_window=lambda tab: opened_tabs.append(tab),
    )

    # passive 점검 + active 1분 1회 쿨다운 확인
    ok1, _ = ctrl.refresh_providers(active=True, now_mono=100.0)
    ok2, msg2 = ctrl.refresh_providers(active=True, now_mono=120.0)
    ok3, _ = ctrl.refresh_providers(active=True, now_mono=165.0)
    assert ok1 is True and ok2 is False and "1분에 한 번" in msg2 and ok3 is True
    assert ctrl.tray_state == "connected"

    # 메뉴 및 액션 확인 (웹 구독 연결 경로 없이 기본 브라우저 대시보드 & 네이티브 상태 창 탭 호출)
    menu = ctrl.build_menu(autostart_on=True)
    labels = [m.label for m in menu]
    assert any("연결됨 · 김연구 · 개발PC-01" in lb for lb in labels)
    assert any("대시보드 열기" in lb for lb in labels)
    assert any(f"Connect {CONNECT_VERSION}" in lb for lb in labels)

    ctrl.handle_command(CMD_OPEN_DASHBOARD)
    ctrl.handle_command(CMD_OPEN_STATUS)
    assert opened_urls == ["https://rd-ax.ziaco.dev"]
    assert opened_tabs == ["status"]

    # 일시 중지 및 복귀
    ctrl.handle_command(CMD_PAUSE_1H)
    assert ctrl.is_paused() and ctrl.tray_state == "disconnected"
    ctrl.handle_command(CMD_PAUSE_UNTIL_RESUME)
    assert ctrl.is_paused()
    ctrl.handle_command(CMD_RESUME)
    assert not ctrl.is_paused() and ctrl.tray_state == "connected"

    # 진단 내보내기 시 이메일·토큰 마스킹 확인
    res = ctrl.handle_command(CMD_EXPORT_DIAG)
    diag_text = Path(res["path"]).read_text(encoding="utf-8")
    assert "user@example.com" not in diag_text
    assert "secret_token_123456" not in diag_text
    assert "[email]" in diag_text


def test_connect_installer_4step_shortcuts_autostart_and_uninstall(tmp_path: Path):
    fake_reg = FakeWinReg()
    install_dir = tmp_path / "Programs" / "RD-AX Connect"
    data_dir = tmp_path / "Local" / "RD-AX" / "Connect"
    desk_dir = tmp_path / "Desktop"
    smenu_dir = tmp_path / "StartMenu" / "RD-AX"
    opened: list[str] = []

    code = generate_pairing_code()
    assert len(code) == 7 and code[3] == "-"
    assert not any(ch in code for ch in "01OI")

    opts = InstallOptions(
        dashboard_url="https://rd-ax.ziaco.dev",
        install_dir=install_dir,
        data_dir=data_dir,
        device_name="선행연구-PC1",
        enable_autostart=True,
        create_desktop_shortcut=True,
        create_start_menu_shortcut=True,
        open_browser_for_pairing=True,
        pairing_code=code,
    )
    res = run_install(
        opts,
        probe_fn=lambda active=False: [{"provider": "codex", "installed": True, "auth": {"state": "signed_in"}}],
        reg_module=fake_reg,
        desktop_override=desk_dir,
        start_menu_override=smenu_dir,
        browser_opener=lambda u: (opened.append(u), True)[1],
    )
    assert res.pairing_code == code
    assert "/connect/register?" in res.pairing_url and f"code={code}" in res.pairing_url
    assert opened == [res.pairing_url]
    assert (install_dir / "icons" / "rdax_connect_app.ico").is_file()
    assert (data_dir / "connect_state.json").is_file()
    assert (desk_dir / f"{DASHBOARD_SHORTCUT_NAME}.url").is_file()
    assert "URL=https://rd-ax.ziaco.dev" in (desk_dir / f"{DASHBOARD_SHORTCUT_NAME}.url").read_text(encoding="utf-8")
    assert (smenu_dir / f"{CONNECT_SHORTCUT_NAME}.lnk").is_file()
    assert get_autostart(reg_module=fake_reg) == autostart_command(install_dir)

    with pytest.raises(ValueError):
        validate_dashboard_url("javascript:alert(1)")

    un = run_uninstall(
        install_dir, data_dir, purge_data=True,
        reg_module=fake_reg, desktop_override=desk_dir, start_menu_override=smenu_dir,
    )
    assert un["dir_removed"] is True and un["data_removed"] is True
    assert get_autostart(reg_module=fake_reg) is None
    assert not (desk_dir / f"{DASHBOARD_SHORTCUT_NAME}.url").exists()


# =====================================================================
# 2. AX Engine Stage 2: 표 보존 청킹 · PDF 도면 추출 · 하이브리드 LLM-RAG · 시각 PPT
# =====================================================================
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
    # 200x160 도면 이미지가 삽입된 테스트 PDF 생성
    fig_png = render_png("connected", 32)
    # 200x160 큰 래스터 이미지를 PyMuPDF Pixmap 으로 만들어 PDF 에 삽입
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
    # 임베딩은 API 키 없이 동작하는 mock 유지 (claude 만 가상 키를 두어 resolve_background 는 동작하고 임베딩은 mock 으로)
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
    settings.ppt_visual_qa = False  # COM PowerPoint 기동 없이 고속 검증
    engine = make_engine(settings)
    proj_dir = settings.workspace_dir / "p_vis"
    fig_dir = proj_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    img_path = fig_dir / "concept_render.png"
    img_path.write_bytes(render_png("connected", 32))
    assert _image_dimensions_px(img_path) == (32, 32)

    # workspace 밖의 경로는 차단되는지 검증
    outside = tmp_path / "secret.png"
    outside.write_bytes(render_png("connected", 16))
    assert _resolve_safe_image_path(str(outside), [proj_dir]) is None
    assert _resolve_safe_image_path(str(img_path), [proj_dir]) == img_path.resolve()

    deck = SlideDeckSpec(
        deck_title="플렉서블 RF 핸드헬드 PoC",
        subtitle="Stage 2 시각 보고서",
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

    prs = Presentation(str(out_pptx))
    assert len(prs.slides) == 2

    # <available_visual_assets> 가 ppt_builder 프롬프트에 자동 주입되는지 검증
    proj = engine.bb.get_project("p_vis", "시각 테스트 과제")
    prompt = engine.runner.build_user_prompt(proj, "PPT 작성", [], target_agent_id="ppt_builder")
    assert "<available_visual_assets>" in prompt and "concept_render.png" in prompt

    # slide_no + 추가 참조 파일 기반 정밀 PPT 수정 엔드포인트 검증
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
