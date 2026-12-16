"""Engine 2.7.0 / Platform 1.18.0 · Slack ↔ AX 3단계 원활한 동기화 통합 테스트.

- Stage 1: Slack 초대 팀원 대시보드 자동 권한 부여 + Slack vs 대시보드/모바일 활동 출처 구분
- Stage 2: `#긴급업무` 자연어 파싱 · 분배 · 체크리스트 양방향 동기화 · 취합 요약 · Daily Briefing 연동
- Stage 3: 대형/정식 과제(`ACTIVE`) Slack 공유 파일·이미지·기술 URL → 근거 DB(`research_evidences`) 자동 흡수
"""
from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from core.api_server import create_app
from core.config import Settings
from core.engine import Engine
from core.slack_ingest import (
    extract_quantitative_snippets,
    extract_technical_urls,
    infer_evidence_source_type,
)
from core.urgent_tasks import parse_urgent_directive, urgent_task_blocks


def _make_engine(tmp_path: Path) -> Engine:
    settings = Settings(
        mock_llm=True,
        mcp_enabled=False,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        lead_emails=("lead@easytem.co.kr",),
    )
    return Engine(settings)


def test_stage1_slack_member_auto_auth_and_source_activity(tmp_path: Path):
    eng = _make_engine(tmp_path)
    ops = eng.ops
    ops.set_approval(True)

    # 가입 승인 대기 중이던 팀원이 Slack 멤버 목록에 있으면 자동 활성화된다
    ops.request_access("minsu@easytem.co.kr")
    # 관리자가 수동 정지한 계정은 동기화가 덮어쓰지 않는다
    ops.upsert_user("suspended@easytem.co.kr", display_name="퇴사자", is_active=False)

    res = ops.sync_slack_members(
        [
            {"slack_user_id": "U01LEAD", "email": "lead@easytem.co.kr", "display_name": "한팀장"},
            {"slack_user_id": "U02MINSU", "email": "minsu@easytem.co.kr", "display_name": "김민수"},
            {"slack_user_id": "U03JIYOUNG", "email": "jiyoung@easytem.co.kr", "display_name": "이지영"},
            {"slack_user_id": "U04SUSP", "email": "suspended@easytem.co.kr", "display_name": "퇴사자"},
            {"slack_user_id": "UBOT", "email": "bot@easytem.co.kr", "display_name": "봇", "is_bot": True},
        ],
        lead_emails=("lead@easytem.co.kr",),
    )
    assert res["added"] == 2  # lead, jiyoung
    assert res["updated"] == 1  # minsu (pending → active)
    assert ops.get_user("lead@easytem.co.kr")["role"] == "lead"
    assert ops.get_user("minsu@easytem.co.kr")["is_active"] is True
    assert ops.get_user("jiyoung@easytem.co.kr")["auth_origin"] == "slack_synced"
    assert ops.get_user("suspended@easytem.co.kr")["is_active"] is False
    assert ops.get_user("bot@easytem.co.kr") is None

    # Slack 활동 vs 대시보드/모바일 활동 출처 구분
    ops.log_activity(slack_user_id="U02MINSU", action_type="message", summary="슬랙 논의", channel_name="#Easytem_AX", source="slack")
    ops.log_activity(actor_email="minsu@easytem.co.kr", action_type="command", summary="웹에서 지시", source="dashboard")
    ops.log_activity(actor_email="jiyoung@easytem.co.kr", action_type="urgent_task", summary="모바일 체크", source="mobile")

    pulse_all = ops.team_pulse(days=7)
    assert pulse_all["source_counts"]["slack"] == 1
    assert pulse_all["source_counts"]["dashboard"] == 2
    minsu = next(m for m in pulse_all["members"] if m["email"] == "minsu@easytem.co.kr")
    assert minsu["slack_count"] == 1
    assert minsu["dashboard_count"] == 1

    pulse_slack = ops.team_pulse(days=7, source="slack")
    assert len(pulse_slack["timeline"]) == 1
    assert pulse_slack["timeline"][0]["source"] == "slack"

    pulse_dash = ops.team_pulse(days=7, source="dashboard")
    assert len(pulse_dash["timeline"]) == 2
    assert {r["source"] for r in pulse_dash["timeline"]} == {"dashboard", "mobile"}


def test_stage2_urgent_task_parse_api_and_briefing(tmp_path: Path):
    eng = _make_engine(tmp_path)
    eng.ops.upsert_user("minsu@easytem.co.kr", slack_user_id="U02MINSU", display_name="민수")
    eng.ops.upsert_user("jiyoung@easytem.co.kr", slack_user_id="U03JIYOUNG", display_name="지영")

    parsed = parse_urgent_directive(
        "대표님 긴급지시: 2026-12-18까지 선행연구팀 보고회 발표 준비 — @민수 시장자료 정리, @지영 시제품 사진 촬영",
        users=eng.ops.list_users(),
        today=date(2026, 12, 15),
    )
    assert parsed["priority"] == "urgent"
    assert parsed["due_date"] == "2026-12-18"
    assert "선행연구팀 보고회 발표 준비" in parsed["title"]
    assert len(parsed["items"]) == 2
    assert parsed["items"][0]["assignee_email"] == "minsu@easytem.co.kr"
    assert parsed["items"][1]["assignee_slack_id"] == "U03JIYOUNG"

    app = create_app(eng)
    client = TestClient(app)

    # REST API로 자연어 1줄 등록 → 체크리스트 토글 → 취합 요약
    resp = client.post(
        "/api/urgent-tasks",
        json={"raw_text": "2026-12-18까지 보고회 발표 준비 — @민수 시장자료, @지영 시제품 사진"},
    )
    assert resp.status_code == 200
    task = resp.json()
    assert task["total_count"] == 2
    assert task["progress_pct"] == 0

    # Slack Block Kit 카드 생성 검증
    blocks = urgent_task_blocks(task, "https://rd-ax.example.com")
    assert any("#긴급업무" in str(b) for b in blocks)

    # 1번 항목 완료 토글 → 50%
    toggled = client.patch(f"/api/urgent-tasks/{task['id']}/items/{task['items'][0]['id']}", json={}).json()
    assert toggled["done_count"] == 1
    assert toggled["progress_pct"] == 50

    # 개인 오늘 할 일 브리핑(P0_URGENT)에 지영의 미완료 긴급업무가 자동 반영된다
    briefing = eng.daily.build_daily_briefing(email="jiyoung@easytem.co.kr")
    assert briefing["counts"]["urgent_tasks"] >= 1
    assert any(a["priority"] == "P0_URGENT" for a in briefing["priority_actions"])

    # 취합 요약 생성
    synth = client.post(f"/api/urgent-tasks/{task['id']}/synthesize").json()
    assert "#긴급업무 취합 요약" in synth["summary_md"]
    assert "50%" in synth["summary_md"]


def test_stage3_active_project_slack_auto_evidence_ingest(tmp_path: Path):
    eng = _make_engine(tmp_path)
    pid = "C01RFDEV"
    eng.bb.get_project(pid, "핸드헬드 RF 디바이스")
    eng.ax.set_lifecycle(pid, "ACTIVE")

    # 1. URL & 수치 추출 단위 검증
    msg = "EPC2051 GaN FET 데이터시트 공유합니다. 2 MHz 동작 시 출력 35 W, 피부온도 42 °C 유지 https://pubmed.ncbi.nlm.nih.gov/12345678/"
    urls = extract_technical_urls(msg)
    assert urls == ["https://pubmed.ncbi.nlm.nih.gov/12345678/"]
    assert infer_evidence_source_type(urls[0], msg)[0] == "paper"
    quant = extract_quantitative_snippets(msg)
    assert "2 MHz" in quant and "35 W" in quant

    # 2. 정식 과제(ACTIVE)에 파일 + URL 자동 흡수 → research_evidences 등록 + 중복 방지
    sample_file = eng.bb.inputs_dir(pid) / "EPC2051_datasheet.txt"
    sample_file.write_text("EPC2051 100V GaN FET Rds(on) 25 mOhm, 2 MHz switching 35 W", encoding="utf-8")

    res1 = asyncio.run(
        eng.slack_ingest.ingest_files_and_urls(
            pid,
            file_paths=[sample_file],
            original_names={sample_file.name: "EPC2051_datasheet.txt"},
            message_text=msg,
            speaker="김민수",
        )
    )
    assert res1["evidences_added"] == 2  # 파일 1건 + PubMed URL 1건
    evs = eng.ax.list_evidences(project_id=pid)
    assert len(evs) == 2
    assert all(e["sub_agent"] == "slack_shared" for e in evs)

    # 동일 파일·URL 재공유 시 중복 등록되지 않는다
    res2 = asyncio.run(
        eng.slack_ingest.ingest_files_and_urls(
            pid,
            file_paths=[sample_file],
            original_names={sample_file.name: "EPC2051_datasheet.txt"},
            message_text=msg,
            speaker="김민수",
        )
    )
    assert res2["evidences_added"] == 0
