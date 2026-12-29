"""Engine 4.13.0 PR 4: 금요일 PPT 취합 — 제출본만, 누락 · 넘침 · 상충 · 재제출 표시, 원본 보존.

완료 조건(계획안 8절): 실제 등록 양식에 제출한 값만 들어가고 원본이 보존된다. 양식은 4.44 시험과 같은 합성 양식을 쓴다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from pptx import Presentation

from core.schemas import ProjectBlackboard
from core.weekly_deck import number_conflicts
from core.weekly_evidence import collect
from core.work_calendar import KST

from .conftest import make_engine
from .test_platform_4440_weekly_deck import make_template

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
FRI, NEXT_FRI = date(2027, 1, 8), date(2027, 1, 15)
FRI_10 = datetime(2027, 1, 8, 10, 0, tzinfo=KST)


def _text(path):
    return "\n".join(sh.text_frame.text for sh in Presentation(str(path)).slides[0].shapes if sh.has_text_frame)


@pytest.fixture
def engine(settings, tmp_path):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.save_project(ProjectBlackboard(project_id="pA", project_name="가상 과제 가"))
    a, b = eng.weekly_flow.add_items("가상 과제 가\n가상 과제 나 (예시상사)", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM, PARK], project_ids=["pA"])
    eng.weekly_flow.set_item(b["id"], owners=[KIM])
    tpl = make_template(tmp_path / "보고_20261228.pptx")
    eng.weekly_flow.register_template(tpl.read_bytes(), tpl.name, LEAD)
    eng.items = (a, b)
    return eng


def test_number_conflicts_keep_both_lines():
    assert number_conflicts({"k": "- 시제품 3대 측정", "p": "- 시제품 4대 측정\n- 도면 수정"}) == ["- 시제품 3대 측정 ↔ - 시제품 4대 측정"]
    assert number_conflicts({"k": "- 시제품 3대 측정", "p": "- 시제품 3대 측정"}) == []


def test_deck_takes_only_submitted_values_and_keeps_template(engine):
    a, b = engine.items
    tpl = engine.weekly.template()
    digest = hashlib.sha256(open(tpl["stored_path"], "rb").read()).hexdigest()
    engine.weekly.save_draft(FRI, KIM, b["id"], result="- 제출 전 초안 문장", plan="- 초안 계획")   # 초안은 취합 제외
    engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "- 시제품 3대 측정", "plan": "- 재측정"}},
                         refs={a["id"]: [{"id": "E1234567", "source": "activity"}]})
    engine.weekly.submit(FRI, PARK, {a["id"]: {"result": "- 시제품 4대 측정", "plan": "- 재측정"}})
    draft = engine.weekly_flow.make_draft(FRI, by=LEAD)
    body = _text(draft["stored_path"])
    assert "시제품 3대 측정" in body and "시제품 4대 측정" in body                 # 서로 다른 개인 기여는 둘 다
    assert "제출 전 초안 문장" not in body and "E1234567" not in body            # 초안 · 근거 ID 는 넣지 않는다
    assert body.count("재측정") == 1                                          # 같은 줄은 한 번
    warns = " ".join(draft["result"]["warnings"])
    assert "미제출: 김연구" in warns and "수치가 다른 줄" in warns
    assert draft["result"]["inputs"]["가상 과제 가"][0]["submitted_at"]
    assert hashlib.sha256(open(tpl["stored_path"], "rb").read()).hexdigest() == digest   # 원본 보존


def test_resubmission_after_draft_marks_it_stale(engine):
    a, b = engine.items
    for em in (KIM, PARK):
        engine.weekly.submit(FRI, em, {a["id"]: {"result": "- r", "plan": "- p"}})
    engine.weekly.submit(FRI, KIM, {b["id"]: {"result": "- r", "plan": "- p"}})
    engine.weekly_flow.make_draft(FRI, by=LEAD)
    assert engine.weekly_flow.draft_stale(FRI) == []
    engine.weekly._exec("UPDATE weekly_drafts SET created_at=(SELECT MAX(submitted_at) FROM weekly_entries)")
    engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "- 고친 실적", "plan": "- p"}})
    assert engine.weekly_flow.draft_stale(FRI) == ["김연구"]
    text, _ = engine.weekly_flow.status_message(FRI)
    assert "초안 이후 다시 제출: 김연구 · 초안 갱신 필요" in text
    lead = json.dumps(engine.weekly_flow.lead_section(FRI), ensure_ascii=False)
    assert "이후 다시 제출 1명, 갱신 필요" in lead


def test_friday_status_sends_deck_without_model_calls(engine):
    a, b = engine.items
    sent, files = [], []

    async def dm(uid, text, blocks):
        sent.append(uid)
        return {"ok": True, "channel": "D" + uid, "ts": "1.0"}

    async def upload(uid, path, name, note):
        files.append((uid, name, note))
        return {"ok": True}

    class Boom:
        def __getattr__(self, name):
            raise AssertionError("금요일 취합에서 모델 호출")

    engine.dm_sender, engine.file_sender, engine.notices.clock = dm, upload, (lambda: FRI_10)
    engine.connect_scheduled, real = Boom(), engine.llm
    engine.llm = Boom()
    try:
        engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "- r", "plan": "- p"}})
        out = asyncio.run(engine.weekly_flow.run_status(FRI_10))
    finally:
        engine.llm = real
    assert "초안 1판 DM 1건" in out and files[0][0] == "ULEAD" and "미제출: 김연구, 박설계" in files[0][2]


def test_after_lock_late_answer_is_discarded_and_new_work_carries_over(engine):
    a, _ = engine.items
    engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "- r", "plan": "- p"}})
    started = datetime.now(timezone.utc).isoformat()
    engine.weekly.lock(FRI, LEAD)
    assert engine.weekly.apply_generated(FRI, KIM, a["id"], result="- 늦은 AI", plan="- x", lines={}, question={},
                                         warnings=[], evidence_hash="h", source="ai", started_at=started) is None
    with pytest.raises(PermissionError):
        engine.weekly.save_draft(FRI, KIM, a["id"], result="- 확정 뒤 수정")
    assert engine.weekly_flow.draft_view(KIM, FRI)["state"] == "confirmed"
    stamp = engine.weekly.entries(FRI, email=KIM)[0]["submitted_at"]
    late = (datetime.fromisoformat(stamp) + timedelta(hours=1)).isoformat()
    engine.ops.log_activity(actor_email=KIM, action_type="approve", summary="확정 뒤 승인", project_id="pA",
                            source="dashboard", created_at=late)
    nxt = next(i for i in collect(engine, KIM, NEXT_FRI, datetime(2027, 1, 14, 13, tzinfo=KST))["items"]
               if i["item_id"] == a["id"])
    secs = {e["text"]: e["section"] for e in nxt["evidence"]}
    assert secs.get("확정 뒤 승인") in ("after_last_report", "this_week")        # 다음 보고로 이월


def test_old_personal_drafts_are_dropped_after_retention(engine):
    a, _ = engine.items
    engine.weekly.save_draft(FRI, KIM, a["id"], result="- r", plan="- p")
    engine.weekly.lock(FRI, LEAD)
    engine.weekly._exec("UPDATE weekly_locks SET locked_at='2027-01-08T10:00:00+00:00'")
    assert engine.weekly.drop_drafts_after("2027-01-01") == 0
    assert engine.weekly.drop_drafts_after("2027-02-10") == 1 and engine.weekly.personal_drafts(FRI, KIM) == {}
