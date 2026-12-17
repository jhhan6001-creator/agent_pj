"""Engine 3.4.0 / Platform 3.4.0 · PM 지정 · @멘션 협업 요청 · 의견 읽음/대댓글 · 과제 입력물 · 개요 실시간 수정 · 긴급업무 AI 추천 · 메일 서명/주소록 통합 테스트."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from core.api_server import create_app
from core.config import Settings
from core.engine import Engine


def _make_engine(tmp_path: Path) -> Engine:
    settings = Settings(
        mock_llm=True,
        mcp_enabled=False,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        lead_emails=("lead@easytem.co.kr",),
    )
    return Engine(settings)


def test_pm_collab_mention_accept_syncs_morning_desk_and_calendar(tmp_path: Path):
    eng = _make_engine(tmp_path)
    eng.ops.upsert_user("lead@easytem.co.kr", display_name="한팀장", role="lead", discipline="lead")
    eng.ops.upsert_user("minsu@easytem.co.kr", display_name="김민수", role="member", discipline="hw")
    eng.bb.get_project("p_tooth", "은사를 활용한 전동성 칫솔 제작")
    client = TestClient(create_app(eng))

    # 1. PM 지정
    r_pm = client.put("/api/projects/p_tooth/pm", json={"pm_email": "minsu@easytem.co.kr"})
    assert r_pm.status_code == 200
    assert r_pm.json()["pm_name"] == "김민수"

    # 2. @멘션 협업 요청 생성 (본인에게 요청해 데스크 연동 검증)
    r_col = client.post(
        "/api/projects/p_tooth/collab-requests",
        json={"title": "@한팀장 은사 브러시 항균 기준 검토 요청", "description": "IEC 기준 확인 부탁", "due_date": "2026-12-24"},
    )
    assert r_col.status_code == 200
    col = r_col.json()
    assert col["assignee_email"] == "lead@easytem.co.kr"
    assert col["status"] == "pending"

    # 3. 내 업무 데스크에 협업 요청 카드 노출
    desk = client.get("/api/me/morning-desk").json()
    assert any(x["id"] == col["id"] for x in desk.get("collab_requests", []))

    # 4. 의견 조율 → 최종 수락 시 달력 마일스톤 자동 등록
    r_disc = client.post(f"/api/collab-requests/{col['id']}/respond", json={"action": "discuss", "note": "하루만 더 주세요", "proposed_due_date": "2026-12-25"})
    assert r_disc.status_code == 200
    assert r_disc.json()["status"] == "discussing"

    r_acc = client.post(f"/api/collab-requests/{col['id']}/respond", json={"action": "accept", "note": "진행하겠습니다"})
    assert r_acc.status_code == 200
    acc = r_acc.json()
    assert acc["status"] == "accepted"
    assert acc["linked_milestone_id"] != ""


def test_plan_comment_replies_lead_role_and_emoji_reactions(tmp_path: Path):
    eng = _make_engine(tmp_path)
    eng.ops.upsert_user("lead@easytem.co.kr", display_name="한팀장", role="lead", discipline="lead")
    eng.bb.get_project("p_tooth", "은사를 활용한 전동성 칫솔 제작")
    eng.plans.store.create("p_tooth", deliverable_kind="tangible", final_deliverable="전동칫솔 목업")
    client = TestClient(create_app(eng))

    # 팀장 원본 의견 등록 → author_role='lead'
    r1 = client.post("/api/projects/p_tooth/plan/comments", json={"body": "열해석 단계를 먼저 넣읍시다"})
    assert r1.status_code == 200
    c1 = r1.json()["plan"]["comments"][0]
    assert c1["author_role"] == "lead"

    # 대댓글 등록
    r2 = client.post("/api/projects/p_tooth/plan/comments", json={"body": "네, 2단계 앞에 넣겠습니다", "parent_id": c1["id"]})
    assert r2.status_code == 200
    comments = r2.json()["plan"]["comments"]
    assert any(c["parent_id"] == c1["id"] for c in comments)

    # 읽음(👀) 이모지 반응 토글 (추가 → 제거)
    r3 = client.post(f"/api/projects/p_tooth/plan/comments/{c1['id']}/react", json={"emoji": "👀"})
    assert r3.status_code == 200
    c1_rx = next(c for c in r3.json()["plan"]["comments"] if c["id"] == c1["id"])
    assert len(c1_rx["reactions"]["👀"]) == 1

    r4 = client.post(f"/api/projects/p_tooth/plan/comments/{c1['id']}/react", json={"emoji": "👀"})
    c1_rx2 = next(c for c in r4.json()["plan"]["comments"] if c["id"] == c1["id"])
    assert "👀" not in c1_rx2["reactions"]


def test_project_inputs_live_brief_urgent_recs_and_mail_signature(tmp_path: Path):
    eng = _make_engine(tmp_path)
    eng.ops.upsert_user("lead@easytem.co.kr", display_name="한팀장", role="lead", discipline="lead")
    eng.bb.get_project("p_tooth", "은사를 활용한 전동성 칫솔 제작")
    client = TestClient(create_app(eng))

    # 1. 과제 입력물 업로드 (회로도) → 저장 + 근거 매트릭스 자동 연동
    r_up = client.post(
        "/api/projects/p_tooth/inputs",
        files={"file": ("motor_driver_v1.pdf", b"%PDF-1.4 schematic", "application/pdf")},
        data={"category": "circuit", "memo": "음파 모터 드라이버 1차 회로도"},
    )
    assert r_up.status_code == 200
    inp = r_up.json()
    assert inp["category_label"] == "회로도 · BOM"
    evs = eng.ax.list_evidences(project_id="p_tooth")
    assert any(e["sub_agent"] == "team_input" and "motor_driver_v1.pdf" in e["source_title"] for e in evs)

    # 2. 개요서 실시간 수정 + 최근 대화 조회
    # 3.5.0: 개요서 수정은 백그라운드 작업이 됐다 (내 PC AI 는 몇 분 걸릴 수 있음) → 시험은 wait=true 로 끝까지 기다린다
    r_br = client.post("/api/projects/p_tooth/brief/revise", json={"instruction": "배터리 구동 30일 목표 반영해줘", "wait": True})
    assert r_br.status_code == 200
    assert r_br.json()["ok"] is True
    assert r_br.json()["brief"]
    r_dlg = client.get("/api/projects/p_tooth/recent-dialog")
    assert r_dlg.status_code == 200
    assert len(r_dlg.json()["events"]) >= 1

    # 3. 긴급업무 AX 자동 추천
    ut = eng.urgent.create(title="대표님 보고용 은사 칫솔 특허 조사 및 요약", due_date="2026-12-20", priority="urgent")
    r_rec = client.get(f"/api/urgent-tasks/{ut['id']}/recommend")
    assert r_rec.status_code == 200
    recs = r_rec.json()["items"]
    assert len(recs) >= 2
    assert any(x["kind"] == "mail" for x in recs)

    # 4. 메일 서명 저장 → 초안 본문에 서명 자동 삽입 + CP949 CSV 주소록 가져오기
    client.put("/api/me/mail/account", json={"mail_email": "jhhan@easytem.co.kr", "password": "pw", "verify": False})
    r_sig = client.put("/api/me/mail/signature", json={"signature_text": "한지호 팀장 | (주)이지템 선행연구팀"})
    assert r_sig.status_code == 200
    assert "이지템" in r_sig.json()["signature_text"]

    draft = client.post("/api/me/mail/drafts/generate", json={"context_type": "general", "instruction": "테스트 보고"}).json()
    assert "한지호 팀장 | (주)이지템 선행연구팀" in draft["body_text"]

    cp949_csv = "박대리,park@vendor.co.kr\n".encode("cp949")
    r_imp = client.post("/api/me/mail/contacts/import-file", files={"file": ("ecount_addr.csv", cp949_csv, "text/csv")})
    assert r_imp.status_code == 200
    assert r_imp.json()["imported"] == 1
    assert any(c["display_name"] == "박대리" for c in r_imp.json()["items"])
