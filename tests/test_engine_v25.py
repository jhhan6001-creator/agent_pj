"""AX Engine 2.5.0 통합 테스트:
1. 자연어 의도 실시간 추출 (`extract_and_apply_intent`) — 한국어 날짜('내일', '금요일', '12/20')·미팅·할 일 자동 등록
2. 개인별 '오늘 할 일 / 일정 비서' (`build_daily_briefing` & `GET /api/me/daily-briefing`, `POST /api/me/intent/capture`)
3. `docs/ENGINE_BENCHMARK.md` 3단계 100점 자동 채점 하네스 (`run_engine_benchmark`)
4. 재귀 개선 폐루프 (`run_recursive_improvement_cycle`) — 반복 근거 규칙 자동 승격 + RETRIEVAL 제안 반영 + 벤치마크 검증
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.benchmark_harness import (
    list_benchmark_history,
    run_engine_benchmark,
    run_recursive_improvement_cycle,
)
from core.config import Settings
from core.daily_assistant import resolve_korean_due_date
from core.engine import Engine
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


def test_engine_version_at_least_2_5_0() -> None:
    assert tuple(int(x) for x in ENGINE.split(".")[:3]) >= (2, 5, 0)
    assert tuple(int(x) for x in CURRENT.engine_version.split(".")[:3]) >= (2, 5, 0)


def test_korean_due_date_resolution() -> None:
    base = date(2026, 12, 14)  # 월요일
    assert resolve_korean_due_date("오늘", today=base) == "2026-12-14"
    assert resolve_korean_due_date("내일", today=base) == "2026-12-15"
    assert resolve_korean_due_date("모레", today=base) == "2026-12-16"
    assert resolve_korean_due_date("금요일", today=base) == "2026-12-18"
    assert resolve_korean_due_date("다음주 수요일", today=base) == "2026-12-23"


@pytest.mark.asyncio
async def test_realtime_intent_extraction_and_personal_daily_briefing(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)
    engine = Engine(settings)
    try:
        today = date(2026, 12, 14)
        engine.ops.upsert_user(
            "hw.kim@easytem.co.kr",
            slack_user_id="U_HW_01",
            display_name="김회로",
            discipline="hw",
            role="member",
            is_active=True,
        )
        # 1) Slack 자연어 대화에서 할 일과 미팅 의도 실시간 추출
        saved = await engine.daily.extract_and_apply_intent(
            "proj_rf_25",
            "오늘까지 EPC2051 샘플 발주해야 해\n금요일에 기구팀이랑 방열 미팅 잡자",
            slack_user_id="U_HW_01",
            today=today,
        )
        assert len(saved) == 2
        types = {s["item_type"] for s in saved}
        assert types == {"milestone", "meeting"}
        assert any(s["due_date"] == "2026-12-14" for s in saved)
        assert any(s["due_date"] == "2026-12-18" for s in saved)

        # 지연 항목 1건 추가
        engine.ops.upsert_item(
            item_type="milestone",
            project_id="proj_rf_25",
            title="Class-E 기존 파형 기준 측정",
            due_date=(today - timedelta(days=2)).isoformat(),
            owner_email="hw.kim@easytem.co.kr",
            owner_discipline="hw",
        )

        # 2) 개인별 '오늘 할 일 / 일정 비서' 브리핑 확인
        briefing = engine.daily.build_daily_briefing(email="hw.kim@easytem.co.kr", today=today)
        assert briefing["user"]["name"] == "김회로"
        assert briefing["counts"]["overdue"] == 1
        assert briefing["counts"]["due_today"] == 1
        assert briefing["counts"]["upcoming_7d"] == 1
        assert briefing["priority_actions"][0]["priority"] == "P0_OVERDUE"
        assert "김회로님의 오늘 할 일" in briefing["briefing_markdown"]

        # 3) FastAPI 엔드포인트 연동 검증 (/api/me/daily-briefing, /api/me/intent/capture)
        app = create_app(engine)
        with TestClient(app) as client:
            r_cap = client.post(
                "/api/me/intent/capture",
                json={"project_id": "proj_rf_25", "text": "내일까지 오실로스코프 프로브 보정 확인 부탁"},
            )
            assert r_cap.status_code == 200
            assert r_cap.json()["created_count"] == 1

            r_brief = client.get("/api/me/daily-briefing")
            assert r_brief.status_code == 200
            body = r_brief.json()
            assert "priority_actions" in body
            assert "briefing_markdown" in body
    finally:
        await engine.close()


@pytest.mark.asyncio
async def test_engine_benchmark_and_recursive_improvement_cycle(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)
    engine = Engine(settings)
    try:
        # 1) 동일 경험 규칙 2회 누적(evidence_count=2) + RETRIEVAL 동의어 제안 등록
        r1 = engine.telemetry.propose_rule("hw", "GaN 하프브리지 설계 시 데드타임 15ns 이하와 켈빈 소스 배선을 명시한다", "proj_a")
        r2 = engine.telemetry.propose_rule("hw", "GaN 하프브리지 설계 시 데드타임 15ns 이하와 켈빈 소스 배선을 명시한다", "proj_b")
        assert r2["evidence_count"] >= 2
        engine.ax.add_proposal(
            bucket="RETRIEVAL",
            symptom="GaN 동의어 검색 누락",
            action={"track_type": "*", "synonyms": {"EPC2051": ["eGaN FET", "100V GaN"]}},
            project_id="proj_a",
        )

        # 2) 재귀 개선 사이클 실행 → 규칙 자동 승격 + RETRIEVAL 제안 자동 반영 + 벤치마크 자동 채점
        cycle = await run_recursive_improvement_cycle(engine, min_evidence=2, run_benchmark=True)
        assert cycle["promoted_rules_count"] >= 1
        assert cycle["applied_proposals_count"] >= 1
        bench = cycle["benchmark"]
        assert bench is not None
        assert bench["max_score"] == 100
        assert bench["total_score"] >= 90
        assert bench["scores"]["missing_conditions"] == 15
        assert bench["scores"]["calc_and_units"] == 20
        assert bench["scores"]["deliverable_quality"] == 10
        assert Path(bench["report_path"]).is_file()

        # 3) 벤치마크 이력 조회 및 API 검증
        hist = list_benchmark_history(engine)
        assert len(hist) >= 1
        app = create_app(engine)
        with TestClient(app) as client:
            r_hist = client.get("/api/admin/benchmark/history")
            assert r_hist.status_code == 200
            assert r_hist.json()["count"] >= 1
    finally:
        await engine.close()
