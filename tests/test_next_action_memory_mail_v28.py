"""Engine 2.8.0 / Platform 1.19.0 · AI 다음 작업 제안 · 팀장 PC 업무 성향 메모리 · 이카운트 회사 메일 연동 테스트."""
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


def test_work_profiles_local_memory_and_admin_guard(tmp_path: Path):
    eng = _make_engine(tmp_path)
    eng.ops.upsert_user("lead@easytem.co.kr", slack_user_id="U01LEAD", display_name="한팀장", role="lead", discipline="lead")
    eng.ops.upsert_user("minsu@easytem.co.kr", slack_user_id="U02MINSU", display_name="김민수", role="member", discipline="hw")
    eng.ops.log_activity(slack_user_id="U02MINSU", action_type="message", summary="전력 토폴로지 공유", source="slack")
    eng.ops.log_activity(slack_user_id="U02MINSU", action_type="message", summary="방열 시뮬레이션", source="slack")

    profiles = eng.work_profiles.refresh_all_profiles()
    assert len(profiles) >= 2
    minsu_prof = next(p for p in profiles if p["email"] == "minsu@easytem.co.kr")
    assert minsu_prof["preferred_channel"] == "slack_first"

    # 로컬 마크다운 스냅샷 파일이 workspace/_profiles/에 생성된다
    md_files = list((tmp_path / "workspace" / "_profiles").glob("*.md"))
    assert any("minsu" in f.name for f in md_files)

    # 피드백 가중치 학습 + 무시 쿨다운
    fb_exec = eng.work_profiles.record_feedback(
        "minsu@easytem.co.kr",
        suggestion_key="urgent_mail:u1",
        suggestion_type="urgent_report_mail",
        outcome="executed",
    )
    w_exec = fb_exec["weight"]
    assert w_exec > 1.0
    fb_dism = eng.work_profiles.record_feedback(
        "minsu@easytem.co.kr",
        suggestion_key="urgent_mail:u2",
        suggestion_type="urgent_report_mail",
        outcome="dismissed",
    )
    w_dism = fb_dism["weight"]
    assert w_dism < w_exec
    assert eng.work_profiles.is_dismissed("minsu@easytem.co.kr", "urgent_mail:u2") is True

    # 팀장 코칭 메모 저장
    updated = eng.work_profiles.update_lead_notes("minsu@easytem.co.kr", "열해석 수치와 BOM 단가를 먼저 요약할 것")
    assert "열해석" in updated["lead_notes"]
    assert "열해석" in eng.work_profiles.guidance_hint_for("minsu@easytem.co.kr")

    # API 권한 격리: 팀원(X-Dev-Role: member)은 403, 팀장은 200
    client = TestClient(create_app(eng))
    r_forbidden = client.get("/api/admin/work-profiles", headers={"X-Dev-Role": "member"})
    assert r_forbidden.status_code == 403

    r_ok = client.get("/api/admin/work-profiles")
    assert r_ok.status_code == 200
    assert any(p["email"] == "minsu@easytem.co.kr" for p in r_ok.json()["items"])


def test_next_actions_triggers_and_dismiss_feedback(tmp_path: Path):
    eng = _make_engine(tmp_path)
    eng.ops.upsert_user("lead@easytem.co.kr", display_name="한팀장", role="lead", discipline="lead")
    # #긴급업무 1건 등록 (완료 항목 포함 → 취합/보고 메일 트리거)
    task = eng.urgent.create(
        title="선행연구팀 보고회 발표 자료",
        due_date="2026-12-18",
        priority="urgent",
        items=[{"title": "회로 요약", "assignee_name": "한팀장", "assignee_email": "lead@easytem.co.kr"}],
    )
    eng.urgent.toggle_item(task["id"], task["items"][0]["id"], status="done")

    client = TestClient(create_app(eng))
    res = client.get("/api/me/next-actions?limit=5&route=urgent")
    assert res.status_code == 200
    body = res.json()
    assert body["route"] == "urgent"
    assert body["greeting"]
    items = body["items"]
    assert len(items) >= 1
    first = items[0]
    assert first["key"]
    assert first["cta_label"]
    assert first["speech"]

    # 무시 피드백 전송 후 동일 제안이 숨겨지는지 검증
    fb = client.post(
        "/api/me/next-actions/feedback",
        json={
            "suggestion_key": first["key"],
            "suggestion_type": first["type"],
            "outcome": "dismissed",
            "project_id": first.get("project_id", ""),
        },
    )
    assert fb.status_code == 200
    res_after = client.get("/api/me/next-actions?limit=5")
    assert all(x["key"] != first["key"] for x in res_after.json()["items"])


def test_mail_ecount_encryption_draft_and_send_guard(tmp_path: Path):
    eng = _make_engine(tmp_path)
    eng.ops.upsert_user("lead@easytem.co.kr", display_name="한팀장", role="lead", discipline="lead")
    client = TestClient(create_app(eng))

    # 기본 설정 확인 (이카운트 서버 프리셋)
    r0 = client.get("/api/me/mail/account")
    assert r0.status_code == 200
    assert r0.json()["configured"] is False
    assert r0.json()["imap_host"] == "wmbox2.ecount.com"
    assert r0.json()["imap_port"] == 993
    assert r0.json()["smtp_host"] == "wsmtp.ecount.com"
    assert r0.json()["smtp_port"] == 465

    # 가짜 계정으로 verify=True(기본값) 저장 시도 → 실제 인증 실패로 400 차단
    r_bad = client.put(
        "/api/me/mail/account",
        json={"mail_email": "fake@easytem.co.kr", "password": "wrong", "imap_host": "127.0.0.1", "imap_port": 1},
    )
    assert r_bad.status_code == 400
    assert client.get("/api/me/mail/account").json()["configured"] is False

    # 계정 저장(오프라인 테스트용 verify=False) → Fernet 암호화 & 응답에 평문 비밀번호 미노출
    secret_pw = "SuperSecretEcountPass!2026"
    r1 = client.put(
        "/api/me/mail/account",
        json={"mail_email": "jhhan@easytem.co.kr", "password": secret_pw, "verify": False},
    )
    assert r1.status_code == 200
    assert r1.json()["configured"] is True
    assert r1.json()["verified"] is False
    assert secret_pw not in r1.text
    assert "password" not in r1.json()

    # 주소록 CSV 가져오기 + 검색
    r_imp = client.post(
        "/api/me/mail/contacts/import",
        json={"text": "김부장,kim@vendor.co.kr\n이과장,lee@easytem.co.kr\n"},
    )
    assert r_imp.status_code == 200
    assert r_imp.json()["imported"] == 2
    r_q = client.get("/api/me/mail/contacts?q=김부장")
    assert r_q.status_code == 200
    assert r_q.json()["items"][0]["contact_email"] == "kim@vendor.co.kr"

    # DB에 평문 저장되지 않았는지 직접 확인
    row = eng.mail._one("SELECT password_enc FROM user_mail_accounts WHERE mail_email=?", ("jhhan@easytem.co.kr",))
    assert row is not None
    assert secret_pw not in row["password_enc"]
    assert eng.mail.vault.decrypt(row["password_enc"]) == secret_pw

    # #긴급업무 + 첨부파일 기반 메일 초안 자동 생성
    task = eng.urgent.create(
        title="금요일 보고회 발표 취합",
        due_date="2026-12-18",
        priority="urgent",
        items=[{"title": "발표 장표", "assignee_name": "한팀장"}],
    )
    mock_pdf = eng.urgent.task_dir(task["id"]) / "report_summary.pdf"
    mock_pdf.write_bytes(b"%PDF-1.4 mock content")
    eng.urgent.add_file(
        task["id"],
        original_name="report_summary.pdf",
        stored_path=mock_pdf,
        source="slack",
        uploaded_by="lead@easytem.co.kr",
    )

    rd = client.post(
        "/api/me/mail/drafts/generate",
        json={
            "context_type": "urgent_task",
            "context_id": task["id"],
            "to_addrs": "ceo@easytem.co.kr",
            "instruction": "핵심 일정과 첨부파일을 간결하게 보고해줘",
        },
    )
    assert rd.status_code == 200
    draft = rd.json()
    assert draft["to_addrs"] == "ceo@easytem.co.kr"
    assert "금요일 보고회" in draft["subject"] or "보고" in draft["body_text"]
    assert any(a["name"] == "report_summary.pdf" for a in draft["attachments"])

    # Human-in-the-Loop 가드레일: confirm_send=False이면 절대 발송 불가(400)
    rs = client.post(f"/api/me/mail/drafts/{draft['id']}/send", json={"confirm_send": False})
    assert rs.status_code == 400
