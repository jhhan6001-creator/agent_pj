"""Platform 1.21.0 · 업무 시나리오 재검토안 1차 묶음 완료 조건 검사.

- 화요일: 같은 이름 · 다른 내용 자료 보존, 재전송 중복 방지, 엑셀 수치 · 읽은 범위, 정정/별도 측정, 인용 기준 알림
- 목요일 오전: 헌장 동시 편집 (서로 다른 항목 모두 유지 · 같은 항목 409)
- 목요일 오후: Slack 전달 결과 분리, 실패 알림만 재시도 (실행 재개 없음)
- 금요일 오후: 메일 첨부 미리보기 = 발송 목록 = 본문 건수, 15MB 초과 발송 차단, 제외 시 수신자 · 본문 유지
실제 Slack · 메일 서버에는 접속하지 않는다 (FakeSlack · SMTP 대역).
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.config import Settings
from core.engine import CharterConflict, Engine
from core.mail_client import MAX_ATTACH_BYTES, MailAttachmentError, rewrite_attach_line
from core.slack_ingest import classify_revision, xlsx_excerpt


def _engine(tmp_path: Path) -> Engine:
    return Engine(Settings(mock_llm=True, mcp_enabled=False, data_dir=tmp_path / "data",
                           workspace_dir=tmp_path / "workspace", lead_emails=("lead@easytem.co.kr",)))


def _ingest(eng: Engine, pid: str, path: Path, msg: str = "", file_id: str = "") -> dict[str, Any]:
    return asyncio.run(eng.slack_ingest.ingest_files_and_urls(
        pid, file_paths=[path], original_names={path.name: "온도측정.xlsx" if path.suffix == ".xlsx" else path.name},
        message_text=msg, speaker="김민수", file_ids={path.name: file_id} if file_id else None))


def _xlsx(path: Path, temp: float) -> Path:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "측정"
    ws.append(["항목", "값", "단위"])
    ws.append(["전극 최고 온도", temp, "°C"])
    ws.append(["출력", 35, "W"])
    wb.save(path)
    return path


# ------------------------------------------------------------------ 화요일: 같은 이름 자료
def test_same_name_different_content_kept_and_resend_skipped(tmp_path: Path):
    eng = _engine(tmp_path)
    pid = "C01TUE"
    eng.bb.get_project(pid, "RF 디바이스")
    d1, d2 = tmp_path / "a", tmp_path / "b"
    d1.mkdir(), d2.mkdir()
    f1 = _xlsx(d1 / "temp.xlsx", 42)
    f2 = _xlsx(d2 / "temp.xlsx", 39)

    r1 = _ingest(eng, pid, f1, "온도 측정 결과 공유", file_id="F001")
    assert r1["evidences_added"] == 1
    ev1 = r1["items"][0]
    assert "42" in ev1["quantitative_data"]  # 엑셀 셀 값에서 수치 추출
    assert "읽은 범위: 측정!A1:C3" in ev1["verifier_note"]

    # 같은 Slack 파일 ID 재전송 → 새 근거 없음
    again = _ingest(eng, pid, f1, "다시 올립니다", file_id="F001")
    assert again["evidences_added"] == 0 and again["skipped"][0]["reason"] == "same_file"
    # 다른 파일 ID라도 내용이 같으면 새 근거 없음
    copy = tmp_path / "c"
    copy.mkdir()
    (copy / "temp.xlsx").write_bytes(f1.read_bytes())
    same = _ingest(eng, pid, copy / "temp.xlsx", "", file_id="F009")
    assert same["evidences_added"] == 0 and same["skipped"][0]["reason"] == "same_content"

    # 같은 이름 · 다른 내용 → 두 자료 모두 보존, 결정 대기
    r2 = _ingest(eng, pid, f2, "온도 측정 결과 공유", file_id="F002")
    assert r2["evidences_added"] == 1
    assert r2["revisions"][0]["status"] == "pending"
    evs = eng.ax.list_evidences(project_id=pid)
    assert {e["id"] for e in evs} == {ev1["id"], r2["items"][0]["id"]}
    assert "39" in r2["items"][0]["quantitative_data"]


def test_classify_revision_cues():
    assert classify_revision("어제 값 잘못 들어가서 정정본 올립니다") == "correction"
    assert classify_revision("2차 측정 결과 추가 공유") == "separate"
    assert classify_revision("온도 측정 결과") == "pending"


def test_xlsx_excerpt_reports_range(tmp_path: Path):
    text, ranges = xlsx_excerpt(_xlsx(tmp_path / "t.xlsx", 41.5))
    assert "41.5" in text and ranges == "측정!A1:C3"


def test_correction_notice_only_on_citing_artifact(tmp_path: Path):
    eng = _engine(tmp_path)
    pid = "C01TUE2"
    eng.bb.get_project(pid, "RF 디바이스")
    d1, d2 = tmp_path / "a", tmp_path / "b"
    d1.mkdir(), d2.mkdir()
    ev_old = _ingest(eng, pid, _xlsx(d1 / "temp.xlsx", 42), "온도 측정 결과", "F1")["items"][0]

    created = "2000-01-01T00:00:00+00:00"
    eng.ax.record_citations(pid, "art_cites", [ev_old["id"]])
    r2 = _ingest(eng, pid, _xlsx(d2 / "temp.xlsx", 39), "온도 측정 결과", "F2")
    rev = r2["revisions"][0]

    # 결정 전: 인용 산출물에도 값 변경으로 단정하지 않는다
    kinds = [n["kind"] for n in eng.ax.evidence_notices(pid, "art_cites", created)]
    assert "value_changed" not in kinds

    with pytest.raises(ValueError):
        eng.ax.decide_evidence_revision(rev["id"], "wrong", decided_by="한팀장")
    eng.ax.decide_evidence_revision(rev["id"], "correction", decided_by="한팀장")
    cited = eng.ax.evidence_notices(pid, "art_cites", created)
    changed = [n for n in cited if n["kind"] == "value_changed"]
    assert len(changed) == 1 and "42" in changed[0]["text"] and "39" in changed[0]["text"]
    assert not [n for n in cited if n["kind"] == "new_after"]  # 정정본은 새 자료로 중복 표시하지 않는다

    # 인용하지 않은 산출물: 값 변경이 아니라 「작성 이후 새 자료」
    other = eng.ax.evidence_notices(pid, "art_plain", created)
    assert [n["kind"] for n in other] == ["new_after"]
    assert other[0]["text"].startswith("작성 이후 새 자료")

    # 정정으로 대체된 이전 값은 리서치 참고 목록에서 빠진다
    shared_ids = {e["id"] for e in eng._shared_evidences(pid)}
    assert ev_old["id"] not in shared_ids and r2["items"][0]["id"] in shared_ids


def test_separate_measurement_keeps_both_and_api_decision(tmp_path: Path):
    eng = _engine(tmp_path)
    pid = "C01TUE3"
    eng.bb.get_project(pid, "RF 디바이스")
    d1, d2 = tmp_path / "a", tmp_path / "b"
    d1.mkdir(), d2.mkdir()
    _ingest(eng, pid, _xlsx(d1 / "temp.xlsx", 42), "온도 측정 결과", "F1")
    r2 = _ingest(eng, pid, _xlsx(d2 / "temp.xlsx", 39), "온도 측정 결과", "F2")
    with TestClient(create_app(eng)) as client:
        listed = client.get(f"/api/evidences?project_id={pid}").json()
        assert listed["summary"]["revision_pending"] == 1
        r = client.post(f"/api/evidences/revisions/{r2['revisions'][0]['id']}", json={"decision": "separate"})
        assert r.status_code == 200 and r.json()["status"] == "separate"
        assert client.post(f"/api/evidences/revisions/{r2['revisions'][0]['id']}",
                           json={"decision": "nope"}).status_code in (400, 422)
        items = client.get(f"/api/evidences?project_id={pid}").json()["items"]
    assert len(items) == 2 and not any(i.get("superseded_by") for i in items)
    assert len(eng._shared_evidences(pid)) == 2


# ------------------------------------------------------------------ 목요일 오전: 헌장 동시 편집
def test_charter_concurrent_edits_keep_both_fields(tmp_path: Path):
    eng = _engine(tmp_path)
    pid = "C01THU"
    eng.bb.get_project(pid, "RF 디바이스")
    with TestClient(create_app(eng)) as client:
        base = eng.bb.get_project(pid).charter.model_dump()
        # 팀장: 예산, 연구원: 기간 — 같은 시점의 화면에서 각자 저장
        a = client.put(f"/api/projects/{pid}/charter", json={"proto_budget_krw": 15_000_000, "base": base})
        b = client.put(f"/api/projects/{pid}/charter", json={"target_demo_weeks": 6, "base": base})
        assert a.status_code == 200 and b.status_code == 200
        charter = eng.bb.get_project(pid).charter
        assert charter.proto_budget_krw == 15_000_000 and charter.target_demo_weeks == 6

        # 같은 항목을 오래된 화면에서 다른 값으로 저장 → 409, 현재 값 · 내 입력 함께 반환
        c = client.put(f"/api/projects/{pid}/charter", json={"proto_budget_krw": 12_000_000, "base": base})
        assert c.status_code == 409
        detail = c.json()["detail"]
        # 4.86.0 (ADR 086): 공통 충돌 응답. 세 값에 항목 이름 · 현재 값을 저장한 사람 · 시각이 붙는다
        got = detail["conflicts"]
        assert [{k: c[k] for k in ("field", "base", "current", "mine")} for c in got] == [
            {"field": "proto_budget_krw", "base": base["proto_budget_krw"], "current": 15_000_000, "mine": 12_000_000}]
        assert detail["code"] == "edit_conflict" and got[0]["label"] == "시제품 예산" and got[0]["by"]
        assert eng.bb.get_project(pid).charter.proto_budget_krw == 15_000_000

        # base 없이 보내면 이전과 같이 덮어쓴다 (기존 호출 호환)
        assert client.put(f"/api/projects/{pid}/charter", json={"proto_budget_krw": 12_000_000}).status_code == 200


def test_engine_charter_conflict_same_value_is_not_conflict(tmp_path: Path):
    eng = _engine(tmp_path)
    pid = "C01THU2"
    eng.bb.get_project(pid, "RF")
    base = eng.bb.get_project(pid).charter.model_dump()
    asyncio.run(eng.update_charter(pid, {"target_demo_weeks": 6}, base))
    # 같은 값으로 수렴한 경우는 충돌이 아니다
    asyncio.run(eng.update_charter(pid, {"target_demo_weeks": 6}, base))
    with pytest.raises(CharterConflict):
        asyncio.run(eng.update_charter(pid, {"target_demo_weeks": 8}, base))


# ------------------------------------------------------------------ 목요일 오후: Slack 전달 결과
class FlakySlack:
    def __init__(self) -> None:
        self.fail = True
        self.sent: list[tuple[str, str, str]] = []

    def can_notify(self, project_id: str, thread_id: str) -> bool:
        return True

    async def notify(self, project_id: str, thread_id: str, text: str) -> None:
        if self.fail:
            raise RuntimeError("channel_not_found")
        self.sent.append((project_id, thread_id, text))

    def progress_for(self, project_id: str, thread_id: str) -> Any:
        return None

    async def post_engine_result(self, project_id: str, thread_id: str, result: Any) -> None:
        pass

    async def close_gate_message(self, project_id: str, gate: dict, label: str) -> None:
        pass


def test_charter_saved_even_if_slack_fails_and_retry_sends_notice_only(tmp_path: Path):
    eng = _engine(tmp_path)
    pid = "C01THU3"
    eng.bb.get_project(pid, "RF")
    slack = FlakySlack()
    with TestClient(create_app(eng, slack)) as client:
        r = client.put(f"/api/projects/{pid}/charter", json={"target_demo_weeks": 6})
        body = r.json()
        assert r.status_code == 200 and body["saved"] is True
        assert body["slack_notified"] is False and body["slack_delivery"]["status"] == "failed"
        assert "channel_not_found" in body["slack_delivery"]["last_error"]
        assert eng.bb.get_project(pid).charter.target_demo_weeks == 6

        failed = client.get(f"/api/projects/{pid}/notifications?status=failed").json()["items"]
        assert [n["id"] for n in failed] == [body["slack_delivery"]["id"]]

        runs_before = eng.telemetry.latest_run(pid)
        slack.fail = False
        rr = client.post(f"/api/notifications/{failed[0]['id']}/retry")
        assert rr.status_code == 200 and rr.json()["status"] == "sent" and rr.json()["attempts"] == 2
        assert len(slack.sent) == 1 and "과제 핵심 목표를 수정" in slack.sent[0][2]  # 3.5.0: 「PoC 헌장」 → 쉬운 말
        assert eng.telemetry.latest_run(pid) == runs_before  # 과제 실행은 다시 일으키지 않는다
        # 이미 보낸 알림은 다시 보내지 않는다
        client.post(f"/api/notifications/{failed[0]['id']}/retry")
        assert len(slack.sent) == 1
        assert client.post("/api/notifications/nt_none/retry").status_code == 404


# ------------------------------------------------------------------ 금요일 오후: 메일 첨부 대조
def _mail_setup(tmp_path: Path, monkeypatch, n_files: int = 7, big_index: int = 5):
    eng = _engine(tmp_path)
    task = eng.urgent.create(title="금요일 보고 취합", due_date="2026-12-18", priority="urgent",
                             items=[{"title": "자료", "assignee_name": "한팀장"}])
    for i in range(n_files):
        f = eng.urgent.task_dir(task["id"]) / f"file{i}.pdf"
        if i == big_index:
            with f.open("wb") as fh:  # 15MB 초과 (희소 파일)
                fh.seek(MAX_ATTACH_BYTES + 1024)
                fh.write(b"\0")
        else:
            f.write_bytes(b"%PDF-1.4 mock")
        eng.urgent.add_file(task["id"], original_name=f.name, stored_path=f, source="slack", uploaded_by="lead@easytem.co.kr")

    sent: list[Any] = []

    class FakeSMTP:
        def __init__(self, *a: Any, **k: Any) -> None:
            pass

        def __enter__(self) -> "FakeSMTP":
            return self

        def __exit__(self, *a: Any) -> None:
            pass

        def ehlo(self) -> None:
            pass

        def starttls(self, **k: Any) -> None:
            pass

        def login(self, *a: Any) -> None:
            pass

        def send_message(self, msg: Any, **k: Any) -> None:
            sent.append(msg)

    import core.mail_client as mc

    monkeypatch.setattr(mc.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mc.smtplib, "SMTP_SSL", FakeSMTP)

    class NoIMAP:
        def __init__(self, *a: Any, **k: Any) -> None:
            raise OSError("imap disabled in test")

    monkeypatch.setattr(mc.imaplib, "IMAP4_SSL", NoIMAP)
    monkeypatch.setattr(eng.mail, "_load_secret_account", lambda _e: {
        "mail_email": "me@easytem.co.kr", "password": "x", "smtp_host": "smtp.test", "smtp_port": 587,
        "imap_host": "imap.test", "imap_port": 993})
    return eng, task, sent


def test_mail_attachment_preview_equals_send_and_big_file_blocks(tmp_path: Path, monkeypatch):
    eng, task, sent = _mail_setup(tmp_path, monkeypatch)
    with TestClient(create_app(eng)) as client:
        d = client.post("/api/me/mail/drafts/generate", json={
            "context_type": "urgent_task", "context_id": task["id"], "to_addrs": "ceo@easytem.co.kr",
            "cc_addrs": "cto@easytem.co.kr"}).json()
        summ = d["attachment_summary"]
        assert (summ["collected"], summ["selected"]) == (7, 5)
        assert "세부 자료(5건)" in d["body_text"]
        big = [a for a in d["attachments"] if not a["sendable"]]
        assert len(big) == 1 and big[0]["reason"] == "too_large" and summ["sendable"] == 4

        # 15MB 초과 첨부가 남아 있으면 조용히 빼지 않고 발송을 막는다
        r = client.post(f"/api/me/mail/drafts/{d['id']}/send", json={"confirm_send": True})
        assert r.status_code == 409 and r.json()["detail"]["blocked"][0]["name"] == big[0]["name"]
        assert sent == []

        # 제외: 본문 건수 한 줄만 바뀌고 수신자 · 제목 · 다른 본문은 유지
        keep = [a["file_id"] for a in d["attachments"] if a["sendable"]]
        u = client.patch(f"/api/me/mail/drafts/{d['id']}", json={"attachment_ids": keep}).json()
        assert u["to_addrs"] == "ceo@easytem.co.kr" and u["cc_addrs"] == "cto@easytem.co.kr"
        assert u["subject"] == d["subject"]
        assert u["body_text"] == d["body_text"].replace("세부 자료(5건)", "세부 자료(4건)")
        assert u["attachment_summary"]["sendable"] == 4 and not u["attachment_summary"]["blocked"]

        # 교체: 취합된 자료 중 다른 파일을 추가 (임의 경로는 불가)
        extra = [c["file_id"] for c in u["collected_files"] if c["sendable"] and c["file_id"] not in keep][0]
        u2 = client.patch(f"/api/me/mail/drafts/{d['id']}", json={"attachment_ids": keep + [extra]}).json()
        assert "세부 자료(5건)" in u2["body_text"] and len(u2["attachments"]) == 5
        assert client.patch(f"/api/me/mail/drafts/{d['id']}",
                            json={"attachment_ids": ["/etc/passwd"]}).status_code == 400

        names = [a["name"] for a in u2["attachments"]]
        # 확인 화면 목록과 다르면 보내지 않는다
        bad = client.post(f"/api/me/mail/drafts/{d['id']}/send",
                          json={"confirm_send": True, "expected_attachments": names[:-1]})
        assert bad.status_code == 409 and sent == []

        ok = client.post(f"/api/me/mail/drafts/{d['id']}/send",
                         json={"confirm_send": True, "expected_attachments": names})
        assert ok.status_code == 200 and ok.json()["status"] == "sent"
    assert len(sent) == 1
    att_names = sorted(p.get_filename() for p in sent[0].iter_attachments())
    assert att_names == sorted(names)
    assert "세부 자료(5건)" in sent[0].get_body().get_content()


def test_rewrite_attach_line_and_mime_guard(tmp_path: Path):
    body = "안녕하세요\n\n세부 자료(5건)를 함께 첨부드립니다.\n\n감사합니다."
    assert "세부 자료(3건)" in rewrite_attach_line(body, 3)
    assert "세부 자료" not in rewrite_attach_line(body, 0)
    assert rewrite_attach_line("본문만", 2) == "본문만"
    from core.mail_client import _build_mime

    with pytest.raises(MailAttachmentError):
        _build_mime(from_addr="a@b.c", to_addrs=["x@y.z"], cc_addrs=[], subject="s", body_text="b",
                    attachments=[tmp_path / "missing.pdf"])


def test_research_report_records_cited_shared_evidence(tmp_path: Path):
    """리서치 보고서가 팀 공유 자료를 참고하면, 산출물 ↔ 근거 인용 연결이 남는다 (값 변경 알림의 기준)."""
    from core.schemas import Actor, IncomingEvent

    eng = _engine(tmp_path)
    pid = "C01RES"
    eng.bb.get_project(pid, "RF 디바이스")
    d = tmp_path / "a"
    d.mkdir()
    ev = _ingest(eng, pid, _xlsx(d / "temp.xlsx", 42), "온도 측정 결과", "F1")["items"][0]
    res = asyncio.run(eng.handle_event(IncomingEvent(
        event_id="e_res", project_id=pid, thread_id="cli_t1", source="cli",
        actor=Actor(id="u1", name="팀장", role="lead"),
        message="홈뷰티 RF 리프팅 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 8주")))
    assert res.kind == "gate"
    rows = eng.ax._rows("SELECT artifact_id, evidence_id FROM evidence_citations WHERE project_id=?", (pid,))
    assert ev["id"] in {r["evidence_id"] for r in rows}
