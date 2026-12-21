"""Platform 3.5.0 / Engine 3.5.0 / Connect 0.10.5 · 정식 과제 담당 · 협업 흐름 개선.

- 협조 요청 조율(받는 사람 조율 제안 → 요청자 동의/다시 제안)과 권한, 일정 등록, 알림 대상
- 개요서 수정 → 「과제 대화」 답(바뀐 항목) → 계획 흐름 다시 맞추기(확정 전 = AI 재정리, 확정 후 = 재검토 의견)
- 의견 읽음 표시 · 안 읽은 의견 · 계획 출처(트랙 기본 틀 · AI 초안) · 단계 담당 보존
- 입력물 AI 색인 상태 · 삭제 권한, 코파일럿 바로가기, 긴급업무 AX 추천 자동 표시
- 내 PC AI 시간 초과 오류 안내 · Connect 답 길이 · 메일 한글 폴더 이름
모든 자료는 합성 값이다.
"""
from __future__ import annotations

import asyncio
import email as _email
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.copilot import Copilot, CopilotCtx

from .conftest import make_engine

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard" / "src"
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
PARK = "park@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, PARK)}


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김민수", role="member", discipline="hw")
    engine.ops.upsert_user(PARK, display_name="박지은", role="member", discipline="me")
    engine.bb.get_project("p_tooth", "[합성] 음파 칫솔 시제품")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def read(rel: str) -> str:
    return (DASH / rel).read_text(encoding="utf-8")


# ------------------------------------------------------------------ 1. PM · 협조 요청 조율
def test_collab_negotiation_flow_permissions_and_calendar(client):
    eng = client.engine
    assert client.put("/api/projects/p_tooth/pm", json={"pm_email": KIM}, headers=H[LEAD]).status_code == 200
    # PM(김민수)이 박지은에게 협조 요청
    r = client.post("/api/projects/p_tooth/collab-requests", headers=H[KIM],
                    json={"assignee_email": PARK, "title": "브러시 헤드 방수 도면 검토", "due_date": "2026-12-22"})
    assert r.status_code == 200, r.text
    col = r.json()
    assert col["status"] == "pending" and col["waiting_on"].lower() == PARK

    # 받는 사람이 아닌 사람은 수락할 수 없다
    bad = client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[KIM], json={"action": "accept"})
    assert bad.status_code == 403
    # 받는 사람이 기한 조율 제안 → 요청자 차례
    r = client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[PARK],
                    json={"action": "propose", "proposed_due_date": "2026-12-26", "note": "시료 도착 뒤 가능"})
    assert r.status_code == 200 and r.json()["status"] == "discussing"
    assert r.json()["waiting_on"].lower() == KIM
    # 받는 사람은 자기 제안에 동의할 수 없다
    assert client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[PARK],
                       json={"action": "agree"}).status_code == 403
    # PM 이 동의 → 제안 기한으로 확정 · 받는 사람 일정 등록
    r = client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[KIM], json={"action": "agree"})
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "accepted" and done["due_date"] == "2026-12-26"
    ms = eng.ops.get_item(done["linked_milestone_id"]) if hasattr(eng.ops, "get_item") else None
    items = eng.ops.list_items(project_id="p_tooth") if ms is None else [ms]
    m = next(x for x in items if x["id"] == done["linked_milestone_id"])
    assert m["owner_email"] == PARK and m["due_date"] == "2026-12-26" and m["source"] == "collab"

    # 받은 사람의 내 업무 데스크에 「맡은 협업」으로 올라온다
    desk = client.get("/api/me/morning-desk", headers=H[PARK]).json()
    assert any(f["kind"] == "collab" and f["ref"].get("collab_id") == col["id"] for f in desk["focus"])
    # 완료 → 일정도 완료
    r = client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[PARK], json={"action": "done"})
    assert r.json()["status"] == "done"


def test_collab_counter_returns_turn_to_assignee_and_cancel_by_requester(client):
    r = client.post("/api/projects/p_tooth/collab-requests", headers=H[LEAD],
                    json={"assignee_email": KIM, "title": "모터 드라이버 전류 측정", "due_date": "2026-12-20"})
    col = r.json()
    client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[KIM],
                json={"action": "propose", "proposed_due_date": "2026-12-28"})
    r = client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[LEAD],
                    json={"action": "counter", "proposed_due_date": "2026-12-23", "note": "보고가 24일"})
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["due_date"] == "2026-12-23"
    assert r.json()["waiting_on"].lower() == KIM
    # 관계없는 팀원은 의견도 남길 수 없다
    assert client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[PARK],
                       json={"action": "comment", "note": "참고"}).status_code == 403
    r = client.post(f"/api/collab-requests/{col['id']}/respond", headers=H[LEAD], json={"action": "cancel"})
    assert r.json()["status"] == "cancelled"


# ------------------------------------------------------------------ 2. 개요서 수정 → 과제 대화 → 계획
def test_brief_revise_answers_in_dialog_with_changes_and_realigns_draft_plan(client):
    eng = client.engine
    eng.plans.store.create("p_tooth", deliverable_kind="tangible", final_deliverable="음파 칫솔 목업", origin="preset",
                           stages=[{"title": "기본 단계", "owner_email": KIM}])
    r = client.post("/api/projects/p_tooth/brief/revise", headers=H[LEAD],
                    json={"instruction": "배터리 30일 사용 목표를 넣어줘", "wait": True})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] is True
    assert out["changes"], "바뀐 항목이 비어 있으면 사용자가 무엇이 반영됐는지 알 수 없다"
    assert "지시 반영" in out["brief"].get("purpose", "")
    d = client.get("/api/projects/p_tooth/dialog", headers=H[LEAD]).json()
    roles = [(i["role"], i["kind"]) for i in d["items"]]
    assert ("user", "brief") in roles and ("ai", "brief") in roles
    ai = next(i for i in d["items"] if i["role"] == "ai" and i["kind"] == "brief")
    assert "바뀐 항목" in ai["text"]
    # 확정 전 계획은 AI 가 새 개요에 맞춰 다시 잡거나, AI 를 못 쓰면 그대로 두고 이유를 말한다
    assert out["plan_sync"]["mode"] in ("revised", "failed")
    if out["plan_sync"]["mode"] == "revised":
        assert eng.plans.store.header("p_tooth")["origin"] == "ai"


def test_brief_change_on_locked_plan_leaves_review_comment(client):
    eng = client.engine
    from core.plan_architect import AI_AUTHOR

    eng.plans.store.create("p_tooth", deliverable_kind="tangible", final_deliverable="음파 칫솔 목업",
                           stages=[{"title": "회로 설계", "owner_email": KIM}])
    base = eng.plans.store.header("p_tooth")["updated_at"]
    assert client.post("/api/projects/p_tooth/plan/lock", headers=H[LEAD], json={"base": base}).status_code == 200
    res = asyncio.run(eng.plans.realign_with_brief("p_tooth", email=LEAD, changed=["목적"]))
    assert res["mode"] == "proposed"
    plan = eng.plans.store.get("p_tooth")
    assert plan["status"] == "locked"
    assert any(c["author_email"] == AI_AUTHOR and "목적" in c["body"] for c in plan["comments"])


def test_brief_revise_rejects_while_busy(client):
    eng = client.engine
    from core.api_server import create_app as _  # noqa: F401  (경로 확인용)

    lock = eng._locks.setdefault("p_tooth", asyncio.Lock()) if hasattr(eng, "_locks") else None
    if lock is None:
        pytest.skip("엔진 잠금 구조가 다르다")

    async def hold() -> int:
        async with lock:
            return client.post("/api/projects/p_tooth/brief/revise", headers=H[LEAD],
                               json={"instruction": "다시"}).status_code

    assert asyncio.run(hold()) == 409


# ------------------------------------------------------------------ 3. 의견 읽음 · 출처 · 담당 보존
def test_comment_read_receipts_unread_ids_and_origin(client):
    eng = client.engine
    eng.plans.store.create("p_tooth", deliverable_kind="tangible", final_deliverable="목업", origin="preset",
                           stages=[{"title": "기구 설계", "owner_email": PARK}])
    r = client.post("/api/projects/p_tooth/plan/comments", headers=H[LEAD], json={"body": "열해석 먼저 합시다"})
    cid = r.json()["plan"]["comments"][0]["id"]
    assert client.get("/api/projects/p_tooth/plan", headers=H[LEAD]).json()["unread_ids"] == []  # 내 의견은 제외
    kim = client.get("/api/projects/p_tooth/plan", headers=H[KIM]).json()
    assert cid in kim["unread_ids"]
    assert kim["plan"]["origin"] == "preset" and kim["plan"]["origin_label"] == "트랙 기본 틀"
    assert client.post("/api/projects/p_tooth/plan/comments/read", headers=H[KIM], json={"ids": [cid]}).json()["marked"] == 1
    kim = client.get("/api/projects/p_tooth/plan", headers=H[KIM]).json()
    assert cid not in kim["unread_ids"]
    c = next(x for x in client.get("/api/projects/p_tooth/plan", headers=H[LEAD]).json()["plan"]["comments"] if x["id"] == cid)
    assert [x["email"] for x in c["read_by"]] == [KIM]
    assert "김민수" not in c["unread_names"]


def test_replace_stages_keeps_owner_when_ai_draft_omits_it(client):
    eng = client.engine
    eng.plans.store.create("p_tooth", deliverable_kind="tangible", final_deliverable="목업",
                           stages=[{"title": "회로 설계", "owner_email": KIM}, {"title": "기구 설계", "owner_email": PARK}])
    plan = eng.plans.store.replace_stages("p_tooth", [{"title": "회로 설계 · 시뮬레이션"}, {"title": "기구 설계 · 목업"}],
                                          origin="ai")
    assert [s["owner_email"] for s in plan["stages"]] == [KIM, PARK]
    assert plan["origin"] == "ai"


# ------------------------------------------------------------------ 4. 입력물
def test_project_input_ai_status_and_delete_permission(client):
    r = client.post("/api/projects/p_tooth/inputs", headers=H[KIM],
                    files={"file": ("motor_driver.csv", "t,i\n0,0.1\n".encode(), "text/csv")},
                    data={"category": "circuit", "memo": "[합성] 전류 측정"})
    assert r.status_code == 200, r.text
    inp = r.json()
    assert inp["ai_status"] == "text" and inp["ai_status_label"]
    assert inp["url_path"].startswith("/static/")
    # 올린 사람 · PM · 팀장이 아니면 지울 수 없다
    assert client.delete(f"/api/projects/p_tooth/inputs/{inp['id']}", headers=H[PARK]).status_code == 403
    assert client.delete(f"/api/projects/p_tooth/inputs/{inp['id']}", headers=H[KIM]).status_code == 200


# ------------------------------------------------------------------ 5. 코파일럿 바로가기 · 긴급업무 추천
def test_copilot_answer_links_project_stage_collab_and_urgent(client):
    eng = client.engine
    plan = eng.plans.store.create("p_tooth", deliverable_kind="tangible", final_deliverable="목업",
                                  stages=[{"title": "구동 회로 1차 시제작", "owner_email": KIM}])
    stage_id = plan["stages"][0]["stage_id"]
    col = client.post("/api/projects/p_tooth/collab-requests", headers=H[LEAD],
                      json={"assignee_email": KIM, "title": "방수 패킹 재질 비교"}).json()
    ut = eng.urgent.create(title="[합성] 금형 업체 견적 회신", due_date="2026-12-20", priority="urgent")
    ctx = CopilotCtx(email=KIM, role="member", projects=[{"project_id": "p_tooth", "project_name": "[합성] 음파 칫솔 시제품"}])
    cp = Copilot(eng)
    links = cp.answer_links(
        ctx, "남은 일 알려줘",
        "[합성] 음파 칫솔 시제품은 구동 회로 1차 시제작 단계입니다. 방수 패킹 재질 비교 협조 요청이 남았고, "
        "[합성] 금형 업체 견적 회신도 확인하세요.", [])
    hl = {(x["link"].get("route"), x["link"].get("highlight_id")) for x in links}
    assert ("project", f"plan-stage-{stage_id}") in hl
    assert ("project", f"collab-{col['id']}") in hl
    assert ("urgent", ut["id"]) in hl
    # 볼 수 없는 과제는 링크하지 않는다
    none = cp.answer_links(CopilotCtx(email=PARK, role="member", projects=[]), "음파 칫솔", "음파 칫솔 시제품", [])
    assert not any(x["link"].get("project_id") == "p_tooth" for x in none)


def test_urgent_list_carries_ax_recommendations(client):
    eng = client.engine
    eng.urgent.create(title="[합성] 시제품 발열 불량 원인 확인", description="충전 중 온도 상승", priority="urgent")
    items = client.get("/api/urgent-tasks", headers=H[LEAD]).json()["items"]
    recs = items[0]["ax_recs"]
    assert recs and recs[0]["badge"] == "원인 분석"
    assert all(r["prompt"] or r["kind"] != "copilot" for r in recs)


def test_copilot_routes_mail_settings_to_settings_page():
    from core.copilot import ROUTES, detect_intent

    assert "settings" in ROUTES and "office" in ROUTES
    hit = detect_intent("메일 서명 설정 화면 열어줘")
    assert hit and hit[1].get("route") == "settings"


# ------------------------------------------------------------------ 6. 내 PC AI 오류 · Connect · 메일
def test_personal_pc_timeout_gets_plain_guidance():
    from core.engine import friendly_error, is_personal_pc_error

    raw = "Planner: PC의 AI 프로그램이 제한 시간 안에 답을 보내지 않았습니다.; Strategist: PC에서 확인할 수 있는 답변을 받지 못했습니다."
    assert is_personal_pc_error(raw)
    msg = friendly_error(raw)
    assert "PC" in msg and msg != raw


def test_connect_limits_allow_long_ax_answers():
    from core import connect_jobs

    assert connect_jobs.AX_ANSWER_MAX >= 60000 and connect_jobs.AX_PROMPT_MAX >= 60000
    assert connect_jobs.AX_RUNNING_S >= 600
    assert "too_long" in connect_jobs.CHECK_ERRORS
    cs = (ROOT / "connect" / "windows" / "Connect.cs").read_text(encoding="utf-8")
    assert "600000" in cs and "too_long" in cs


def test_mail_korean_sent_folder_and_html_signature():
    from core.mail_client import html_to_text, imap_utf7_decode, message_plain_text, parse_imap_list_line

    assert imap_utf7_decode("&vPSwuNO4ycDVaA-") == "보낸편지함"
    assert parse_imap_list_line(b'(\\HasNoChildren) "." "&vPSwuNO4ycDVaA-"')[0] == "&vPSwuNO4ycDVaA-"
    raw = ("Content-Type: text/html; charset=utf-8\n\n"
           "<div>안녕하세요</div><div>홍길동 책임<br>Tel 010-0000-0000</div>").encode()
    text = message_plain_text(_email.message_from_bytes(raw))
    assert "홍길동 책임" in text and "<div>" not in text
    assert html_to_text("<p>a&nbsp;b</p>").strip() == "a b"


# ------------------------------------------------------------------ 7. 화면 연결
def test_dashboard_wiring():
    board = read("components/PlanReviewBoard.tsx")
    assert "<CollabCard" in board and "window.prompt" not in board
    assert "api.planMarkRead(" in board and "IntersectionObserver" in board
    # 4.14.0 T-20: 팀장 의견은 lead-tint 칸 + 「팀장」 칩, 의견 칸 왼쪽 띠(border-l-2)는 없다
    assert "bg-lead-tint" in board and "border-l-2" not in board and "amber-400/60" not in board
    assert 'border border-lead-line bg-lead-tint px-1.5 py-px text-meta text-lead">팀장</span>' in board
    assert "planAiReviseBg(" in board and "<AiPulseBanner" in board
    desk = read("components/MorningDesk.tsx")
    assert "<CollabCard" in desk and "window.prompt" not in desk
    card = read("components/CollabCard.tsx")
    assert 'data-hl={`collab-${c.id}`}' in card and "window.prompt" not in card
    ws = read("pages/ProjectWorkspace.tsx")
    assert "<ProjectDialogPanel" in ws and "unread_ids" in ws
    art = read("pages/ArtifactStudio.tsx")
    for bad in ("PoC", "Spec diff"):
        assert bad not in art, bad
    app = read("App.tsx")
    assert 'route.page === "settings"' in app and 'route.page === "office"' in app and "personal_notice" in app
    assert "MailPersonalSettings" not in read("pages/MyAiConnectionPage.tsx")
    assert "<MailPersonalSettings" in read("pages/MySettingsPage.tsx")
    assert 'location.hash = "settings"' in read("components/MailDraftModal.tsx")


def test_ax_support_recommends_by_stage_title():
    script = (
        "import { recommendAx } from './dashboard/src/lib/axSupport.ts';"
        "const a = recommendAx('회로 · 펌웨어 · 기구 통합 시험', '');"
        "const b = recommendAx('선행 자료 조사', '특허 · 논문');"
        "console.log(JSON.stringify([a, b]));"
    )
    try:
        out = subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "-e", script],
                             cwd=ROOT, capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        pytest.skip("node 없음")
    if out.returncode != 0 and "strip-types" in out.stderr:
        pytest.skip("node 22.6 미만")
    assert out.returncode == 0, out.stderr
    import json

    a, b = json.loads(out.stdout.strip().splitlines()[-1])
    assert "integrated" in a
    assert b[0] == "research"
