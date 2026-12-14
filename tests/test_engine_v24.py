"""AX Engine 2.4.0 통합 테스트:
1. 벡터 회로도·블록도(.svg) + PyMuPDF 래스터(.png) 생성 및 소자·프로브 표기 검증
2. 물리 시뮬레이션 4분할 그래프(.png) + 오프라인 대화형 HTML5 웹 시뮬레이터(.html) 생성 검증
3. 실측값만 입력하면 평균·표준편차·PASS/FAIL 수식이 자동 계산되는 실험 셋팅 워크북(.xlsx) 검증
4. Class-E → EPC2051 GaN 교체 요청 시 엔드투엔드 파이프라인(회로도·시뮬레이터·실험시트 생성 + 온톨로지 REPLACES 자동 동기화 + PPT 시각 자산 주입 + CSP 샌드박스 정적 서빙) 검증
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from core.api_server import create_app
from core.config import Settings
from core.engine import Engine
from core.schemas import Actor, IncomingEvent
from core.versions import CURRENT, ENGINE


def _test_settings(tmp_path: Path) -> Settings:
    s = Settings(
        mock_llm=True,
        mcp_enabled=False,
        web_research=False,
        ppt_visual_qa=False,
        concept_image_enabled=False,
        incubation_mode=False,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
    )
    s.ensure_dirs()
    return s


def _ver_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split(".")[:3])


def test_engine_version_at_least_2_4_0() -> None:
    assert _ver_tuple(ENGINE) >= (2, 4, 0)
    assert _ver_tuple(CURRENT.engine_version) >= (2, 4, 0)


@pytest.mark.asyncio
async def test_gan_replacement_end_to_end_studio_and_ontology(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)
    engine = Engine(settings)
    try:
        ev = IncomingEvent(
            event_id="ev_gan_swap_1",
            project_id="proj_gan_24",
            thread_id="th_gan_1",
            source="slack",
            actor=Actor(id="lead_01", name="팀장", role="lead"),
            message="기존 Class-E 기반 RF 증폭기를 EPC2051 소자 기반 GaN 증폭기로 바꾸자. 적절한 토폴로지 회로도와 시뮬레이션, 실험 셋팅까지 뽑아줘.",
        )
        res = await engine.handle_event(ev, project_name="GaN RF 증폭기 전환 PoC")
        assert res.kind == "completed"
        assert len(res.artifacts) == 1
        hw_art = res.artifacts[0]
        metrics = hw_art.summary.key_metrics

        # 1) SVG + PNG 회로도 생성 확인
        svg_path = Path(metrics["schematic_svg_path"])
        png_path = Path(metrics["schematic_png_path"])
        assert svg_path.is_file() and svg_path.stat().st_size > 1000
        svg_text = svg_path.read_text(encoding="utf-8")
        assert "EPC2051" in svg_text
        assert "CH1 V_ds" in svg_text
        assert png_path.is_file() and png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

        # 2) 4분할 물리 시뮬레이션 그래프 PNG + 대화형 웹 시뮬레이터 HTML 확인
        sim_png = Path(metrics["sim_plot_path"])
        sim_html = Path(metrics["simulator_html_path"])
        assert sim_png.is_file() and sim_png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
        assert sim_html.is_file()
        html_text = sim_html.read_text(encoding="utf-8")
        assert "calcPhysics" in html_text
        assert "EPC2051" in html_text
        assert "cvWave" in html_text and "cvLoss" in html_text
        assert float(metrics["sim_efficiency_pct"]) > 85.0

        # 3) 실측값 입력형 실험 셋팅 워크북(.xlsx) 및 수식 검증
        lab_xlsx = Path(metrics["lab_setup_xlsx_path"])
        assert lab_xlsx.is_file()
        wb = load_workbook(str(lab_xlsx), data_only=False)
        assert "1_실험환경_셋팅" in wb.sheetnames
        assert "2_측정값_입력_자동판정" in wb.sheetnames
        ws2 = wb["2_측정값_입력_자동판정"]
        # J7=평균 수식, K7=PASS/FAIL 자동판정 수식, L7=표준편차 수식
        assert "AVERAGE(G7:I7)" in str(ws2["J7"].value)
        assert '"PASS"' in str(ws2["K7"].value) and '"FAIL"' in str(ws2["K7"].value)
        assert "STDEV.P(G7:I7)" in str(ws2["L7"].value)

        # 4) EngineResult.files 에 생성 파일들이 포함되어 Slack/대시보드에 즉시 노출되는지 확인
        returned_names = {Path(f).name for f in res.files}
        assert svg_path.name in returned_names
        assert sim_html.name in returned_names
        assert lab_xlsx.name in returned_names

        # 5) 공학 온톨로지 그래프에 REPLACES / REQUIRES / DRIVES 관계가 자동 동기화되었는지 확인
        rels = engine.graph.list_relations("proj_gan_24")
        rel_types = {r["rel_type"] for r in rels}
        assert "REPLACES" in rel_types
        assert "REQUIRES" in rel_types
        assert "DRIVES" in rel_types
        impact = engine.graph.impact_subgraph("proj_gan_24", "EPC2051 Class-E 교체 영향")
        assert len(impact["entities"]) >= 3

        # 6) PPT Builder 호출 시 <available_visual_assets> 에 회로도 PNG 와 시뮬레이션 그래프 PNG 가 자동 주입되는지 확인
        visual_block = engine.runner._visual_assets_block("proj_gan_24", [hw_art])
        assert png_path.name in visual_block
        assert sim_png.name in visual_block
    finally:
        await engine.close()


@pytest.mark.asyncio
async def test_static_workspace_serves_simulator_html_and_svg_with_csp_sandbox(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)
    engine = Engine(settings)
    try:
        ev = IncomingEvent(
            event_id="ev_sim_serve",
            project_id="proj_web_24",
            thread_id="th_web_1",
            source="web",
            actor=Actor(id="lead_01", name="팀장", role="lead"),
            message="EPC2051 GaN 증폭기 회로도 및 시뮬레이션 작성",
        )
        res = await engine.handle_event(ev, project_name="웹 시뮬레이터 서빙 검증")
        assert res.kind == "completed"
        metrics = res.artifacts[0].summary.key_metrics

        app = create_app(engine)
        with TestClient(app) as client:
            # 대시보드 산출물 목록 API 에 html, svg, xlsx 가 노출되는지 확인
            art_resp = client.get("/api/projects/proj_web_24/artifacts")
            assert art_resp.status_code == 200
            files = art_resp.json()["files"]
            kinds = {f["kind"] for f in files}
            assert {"html", "svg", "xlsx"}.issubset(kinds)

            html_url = next(f["url"] for f in files if f["kind"] == "html")
            svg_url = next(f["url"] for f in files if f["kind"] == "svg")

            r_html = client.get(html_url)
            assert r_html.status_code == 200
            csp_html = r_html.headers.get("content-security-policy", "")
            assert "sandbox allow-scripts" in csp_html
            assert "default-src 'none'" in csp_html
            assert Path(metrics["simulator_html_path"]).name in html_url

            r_svg = client.get(svg_url)
            assert r_svg.status_code == 200
            csp_svg = r_svg.headers.get("content-security-policy", "")
            assert "default-src 'none'" in csp_svg
            assert "<svg" in r_svg.text
    finally:
        await engine.close()
