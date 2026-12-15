"""AX Engine 2.6.0 통합 테스트:
1. 계정 관리 · 허가제 승인 · 관리자 지정(`POST /api/admin/users/{email}/designate-admin`) 및 PC/스마트폰 기기별 접속 세션 영구 추적(`GET /api/admin/monitor/users`)
2. 로컬 DB(`blackboard.db`, `qdrant_local`) · 멀티모달 데이터(PDF/이미지/회로도 SVG/시뮬레이터 HTML/실험 XLSX) · 온톨로지 · 벤치마크 통합 관제(`GET /api/admin/monitor/overview`)
3. AX 공용 API(`billed_to='team'`) 토큰 사용량 · 비용 · 일일 예산 잔액 · 제공사/에이전트별 분해 및 개인 구독 분담률 모니터링(`GET /api/admin/monitor/api-usage`)
4. 저활용 영역 자동 분석 및 우선순위별 업데이트/패치 권고 생성(`GET /api/admin/monitor/underutilized`)
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.config import Settings
from core.engine import Engine
from core.schemas import Actor, IncomingEvent
from core.versions import CURRENT, ENGINE


def _test_settings(tmp_path: Path, **overrides) -> Settings:
    base = dict(
        mock_llm=True,
        mcp_enabled=False,
        web_research=False,
        ppt_visual_qa=False,
        concept_image_enabled=False,
        incubation_mode=False,
        daily_cost_limit_usd=20.0,
        lead_emails=("boss@easytem.co.kr",),
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
    )
    base.update(overrides)
    s = Settings(**base)
    s.ensure_dirs()
    return s


def test_engine_version_at_least_2_6_0() -> None:
    assert tuple(int(x) for x in ENGINE.split(".")[:3]) >= (2, 6, 0)
    assert tuple(int(x) for x in CURRENT.engine_version.split(".")[:3]) >= (2, 6, 0)


@pytest.mark.asyncio
async def test_admin_access_control_device_tracking_and_approval_flow(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path, require_cf_access=True)
    engine = Engine(settings)
    try:
        engine.ops.upsert_user("boss@easytem.co.kr", display_name="한팀장", discipline="lead", role="lead", is_active=True)
        engine.ops.set_approval(True)
        app = create_app(engine)

        with TestClient(app) as client:
            # 1) 허가받지 않은 외부 사용자가 공유 링크로 접근 시 403 차단
            unauth_headers = {
                "Cf-Ray": "ray123",
                "Cf-Access-Authenticated-User-Email": "stranger@easytem.co.kr",
                "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile",
            }
            r_blocked = client.get("/api/projects", headers=unauth_headers)
            assert r_blocked.status_code == 403

            # 2) 가입 승인 요청(pending) 등록
            r_signup = client.post("/api/auth/signup", headers=unauth_headers)
            assert r_signup.status_code == 200
            assert r_signup.json()["status"] == "pending"

            # 3) 관리자가 접속 현황 점검 시 pending 승인 대기 인원이 보임
            admin_headers = {
                "Cf-Ray": "ray124",
                "Cf-Access-Authenticated-User-Email": "boss@easytem.co.kr",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/132.0",
            }
            r_mon1 = client.get("/api/admin/monitor/users", headers=admin_headers)
            assert r_mon1.status_code == 200
            mon1 = r_mon1.json()
            assert mon1["summary"]["pending_approvals"] == 1
            assert len(mon1["access_policy"]["how_to_designate_admin"]) >= 3

            # 4) 관리자가 1회 승인하면 스마트폰과 PC 양쪽에서 재설정 없이 계속 접속 가능 & 두 기기 모두 기록됨
            r_app = client.post("/api/admin/users/stranger@easytem.co.kr/approve", headers=admin_headers)
            assert r_app.status_code == 200

            # 스마트폰 접속 성공
            r_mob = client.get("/api/projects", headers=unauth_headers)
            assert r_mob.status_code == 200
            # 같은 팀원이 데스크톱 PC로도 접속 성공
            pc_headers = {
                "Cf-Ray": "ray125",
                "Cf-Access-Authenticated-User-Email": "stranger@easytem.co.kr",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Edge/132.0",
            }
            r_pc = client.get("/api/projects", headers=pc_headers)
            assert r_pc.status_code == 200

            # 5) 부관리자 지정 API 검증
            r_desig = client.post(
                "/api/admin/users/stranger@easytem.co.kr/designate-admin",
                json={"is_admin": True},
                headers=admin_headers,
            )
            assert r_desig.status_code == 200
            assert r_desig.json()["user"]["role"] == "lead"

            # 6) 관리자 관제 화면에서 실시간 온라인 인원 및 등록 기기(mobile + desktop) 확인
            r_mon2 = client.get("/api/admin/monitor/users", headers=admin_headers)
            mon2 = r_mon2.json()
            assert mon2["summary"]["online_now"] >= 2
            stranger_row = next(u for u in mon2["users"] if u["email"] == "stranger@easytem.co.kr")
            assert stranger_row["online_now"] is True
            assert stranger_row["is_designated_admin"] is True
            assert {"mobile", "desktop"}.issubset(set(stranger_row["registered_devices"]))
    finally:
        await engine.close()


@pytest.mark.asyncio
async def test_pipeline_storage_shared_api_cost_and_underutilization_analytics(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)
    engine = Engine(settings)
    try:
        # 1) HW 회로·시뮬레이터·실험시트 생성 실행 1회 수행 (산출물 & 온톨로지 적재)
        ev = IncomingEvent(
            event_id="ev_mon_26",
            project_id="proj_mon_26",
            thread_id="th_mon_1",
            source="web",
            actor=Actor(id="lead_01", name="한팀장", role="lead"),
            message="EPC2051 GaN 증폭기 회로도와 시뮬레이션, 실험 셋팅을 작성해줘.",
        )
        res = await engine.handle_event(ev, project_name="관제 점검 과제")
        assert res.kind == "completed"

        # 2) 공용 API(billed_to='team') vs 팀원 개인 구독(billed_to='member@easytem.co.kr') 토큰·비용 이벤트 기록
        await engine.events.publish({
            "run_id": res.run_id or "run_shared_1",
            "project_id": "proj_mon_26",
            "agent_id": "reviewer",
            "task_id": "t1",
            "status": "passed",
            "message": "수석 공학 리뷰",
            "provider": "claude",
            "model": "claude-sonnet-4-6",
            "input_tokens": 12000,
            "output_tokens": 3000,
            "cost_usd": 17.0,  # 일일 한도 $20 의 85% → 예산 경보 유도
            "billed_to": "team",
        })
        await engine.events.publish({
            "run_id": res.run_id or "run_shared_1",
            "project_id": "proj_mon_26",
            "agent_id": "hw_eng",
            "task_id": "t1",
            "status": "passed",
            "message": "개인 구독 탐색",
            "provider": "openai",
            "model": "gpt-5.4",
            "input_tokens": 5000,
            "output_tokens": 2000,
            "cost_usd": 0.0,
            "billed_to": "hw.kim@easytem.co.kr",
        })

        app = create_app(engine)
        with TestClient(app) as client:
            # 3) 통합 파이프라인·DB·멀티모달 관제 API 확인
            r_ov = client.get("/api/admin/monitor/overview")
            assert r_ov.status_code == 200
            ov = r_ov.json()
            assert ov["storage"]["sqlite_bytes"] > 0
            assert ov["storage"]["table_counts"]["artifacts"] >= 1
            mm = ov["multimodal_assets"]["counts"]
            assert mm["schematics_svg"] >= 1
            assert mm["simulators_html"] >= 1
            assert mm["excel_workbooks"] >= 1
            assert mm["raster_images"] >= 2  # 회로도 PNG + 시뮬레이션 4분할 그래프 PNG
            assert ov["knowledge_pipeline"]["ontology_entities"] >= 3

            # 4) 공용 API 토큰·비용 정밀 모니터링 API 확인
            r_api = client.get("/api/admin/monitor/api-usage")
            assert r_api.status_code == 200
            usage = r_api.json()
            assert usage["budget_guard"]["daily_cost_limit_usd"] == 20.0
            assert usage["budget_guard"]["today_shared_cost_usd"] >= 17.0
            assert usage["budget_guard"]["daily_budget_used_pct"] >= 85.0
            assert usage["period_shared"]["total_tokens"] >= 15000
            assert usage["period_personal_offload"]["total_tokens"] >= 7000
            assert usage["period_personal_offload"]["token_offload_ratio_pct"] > 0.0
            assert any(p["provider"] == "claude" for p in usage["by_provider"])
            assert any(a["agent_id"] == "reviewer" for a in usage["by_agent"])

            # 5) 저활용 영역 및 예산 경보 자동 진단 API 확인
            r_under = client.get("/api/admin/monitor/underutilized")
            assert r_under.status_code == 200
            under = r_under.json()
            rec_ids = {rec["id"] for rec in under["recommendations"]}
            # 미사용 에이전트, 빈 RAG 지식창고, 공용 API 85% 소진 경보가 자동 감지되어야 함
            assert "underused_agents" in rec_ids
            assert "empty_rag_knowledge" in rec_ids
            assert "shared_api_budget_warning" in rec_ids
    finally:
        await engine.close()
