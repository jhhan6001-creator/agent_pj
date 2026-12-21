"""Platform 4.5.0 · 3단계: 개인별 개입 시점 · 유용성 추정 · 기억 삭제 · 부록 A 전체 회귀.

선호는 사용자가 직접 남긴 상시 지시(📌)에서만 읽는다. 합성 문장만 쓰며 실제 발송 · 배정은 하지 않는다.
"""
from __future__ import annotations

import json
import re
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import action_policy as ap
from core import personal_timing as pt
from core.api_server import create_app
from core.proactive_engine import KST, UserCtx
from core.schemas import ProjectBlackboard

from .conftest import make_engine
from .test_v092 import KIM, KIM_H, LEE
from .test_v43_commitment_copilot import _ax28_api

ROOT = Path(__file__).resolve().parent.parent
SCEN = {x["id"]: x for x in json.loads((ROOT / "tests" / "fixtures" / "v43_scenarios.json").read_text(encoding="utf-8"))}
BASE = datetime(2026, 12, 16, 14, 0, tzinfo=KST)        # 수요일 14시 (부록 A 기준)
WED_AM = datetime(2026, 12, 16, 10, 30, tzinfo=KST)     # AX08
AX22_NOW = datetime(2026, 12, 16, 16, 0, tzinfo=KST)    # AX22: "지금은 16시"
MORNING_TEXT = "급하지 않은 보고는 오전에 모아줘"


def seed(engine) -> None:
    for email, name in ((KIM, "김연구"), (LEE, "이연구")):
        engine.ops.upsert_user(email, display_name=name, role="member")
    for pid, name in (("pA", "P 충전 보드"), ("pB", "합성 과제 B")):
        engine.bb.save_project(ProjectBlackboard(project_id=pid, project_name=name))


@pytest.fixture
def engine(settings, monkeypatch):
    monkeypatch.delenv(pt.FLAG_ENV, raising=False)
    e = make_engine(settings)
    seed(e)
    e.commitments.pc_online_fn = lambda _em: True
    return e


@pytest.fixture
def api(settings, monkeypatch):
    settings.require_cf_access = True
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "on")
    monkeypatch.delenv(pt.FLAG_ENV, raising=False)
    e = make_engine(settings)
    seed(e)
    e.commitments.pc_online_fn = lambda _em: True
    with TestClient(create_app(e)) as c:
        yield c, e


def at_of(sid: str) -> datetime:
    return {"AX08": WED_AM, "AX22": AX22_NOW}.get(sid, BASE)


def load_case(e, sid: str, pid: str = "pA", *, at: datetime | None = None, author: str = KIM) -> None:
    at = at or at_of(sid)
    sc = SCEN[sid]
    e.commitments.ingest_text(pid, sc["base"], source_id=f"{sid}-{pid}-base", author_email=author,
                              occurred=at - timedelta(hours=2))
    e.commitments.ingest_text(pid, sc["change"], source_id=f"{sid}-{pid}-change", author_email=author,
                              occurred=at - timedelta(minutes=30))


def quoted_pref(sid: str) -> str:
    """시나리오의 「내가 '…'라고 지정했다」 = 사용자가 📌 에 직접 남긴 지시."""
    m = re.search(r"[‘'](.+?)[’']", SCEN[sid]["change"])
    assert m, sid
    return m.group(1)


def add_pref(e, text: str, user: str = KIM, pid: str = "") -> dict:
    return e.proactive_store.add_directive(user, text, scope_project_id=pid)


def decide_all(e, pid: str = "pA", *, now: datetime = BASE, user: str = KIM, name: str = "김연구"):
    return e.commitments.decisions_for(user, [pid], display_name=name, now=now)


def decide_one(e, pid: str = "pA", **kw):
    out = decide_all(e, pid, **kw)
    assert len(out) == 1, [(type(f).__name__, d.action) for f, d in out]
    return out[0]


# ------------------------------------------------------------------ 1. 버전 · 선호 분류
def test_versions_450():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    # 4.12.1(밝은 테마 PR-1)부터 정확한 번호는 test_light_pr*.py 가 본다. 여기서는 하한과 세 파일 일치만 확인한다
    assert tuple(map(int, v["platform"].split("."))) >= (4, 12, 0) and tuple(map(int, v["engine"].split("."))) >= (4, 2, 0) and tuple(map(int, v["connect"].split("."))) >= (0, 10, 5)
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == v["platform"]
    assert json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))["version"] == v["platform"]
    assert ap.POLICY_VERSION.startswith("4.5.0")


def test_classify_and_scope():
    assert pt.classify(quoted_pref("AX20")) == "immediate"
    assert pt.classify(quoted_pref("AX21")) == "morning_batch"
    assert pt.classify("방수 칫솔 기구 건 우선 알려줘") is None  # 4.2 관심 지시는 시점 선호가 아니다
    p = pt.prefs_from_directives([{"id": "d1", "raw_text": quoted_pref("AX20"), "active": True}])[0]
    assert p.counterparty == "C사" and "report" in p.purposes
    assert pt.prefs_from_directives([{"id": "d2", "raw_text": MORNING_TEXT, "active": False}]) == []  # 일시정지
    # 다음 오전 데스크: 수요일 14시 → 목요일 9시, 금요일 15시 → 월요일 9시, 이른 아침 6시 → 같은 날 9시
    assert pt.next_morning(BASE) == datetime(2026, 12, 17, 9, 0, tzinfo=KST)
    assert pt.next_morning(datetime(2026, 12, 18, 15, 0, tzinfo=KST)).weekday() == 0
    assert pt.next_morning(datetime(2026, 12, 16, 6, 0, tzinfo=KST)) == datetime(2026, 12, 16, 9, 0, tzinfo=KST)


# ------------------------------------------------------------------ 2. AX20~22
def test_ax20_immediate_preference(engine):
    load_case(engine, "AX20")
    f, d = decide_one(engine)
    assert (d.mode, d.action) == ("suggest", "draft_progress") and "personal" not in d.personal or not d.personal.get("applied")
    pref = add_pref(engine, quoted_pref("AX20"))
    f, d = decide_one(engine)
    assert (d.mode, d.action) == ("suggest", "draft_progress")
    assert d.personal["applied"][0]["id"] == pref["id"] and d.personal["applied"][0]["effect"] == "applied"
    assert "auto_send" in d.forbid and d.preview["attachments"] == 0
    # 기한 26시간 전: 기본 정책은 기다리지만 '미리 준비' 선호가 있으면 지금 제안한다
    early = BASE - timedelta(hours=3)
    _f, d_early = decide_one(engine, now=early)
    assert d_early.mode == "suggest"
    engine.proactive_store.toggle_directive(KIM, pref["id"], False)
    _f, d_off = decide_one(engine, now=early)
    assert d_off.mode == "wait" and d_off.reason_code == "not_yet"


def test_ax21_morning_batch_queue(engine):
    load_case(engine, "AX21")
    _f, d0 = decide_one(engine)
    assert d0.mode == "suggest"  # 선호가 없으면 4.3 그대로
    add_pref(engine, quoted_pref("AX21"))
    f, d = decide_one(engine)
    assert (d.mode, d.action, d.reason_code) == ("wait", "queue_morning", "queue_morning")
    assert d.preview["queued_until"] == datetime(2026, 12, 17, 9, 0, tzinfo=KST).isoformat()
    assert d.preview["queued_action"] == "draft_progress"
    assert {"immediate_popup", "cancel_task"} <= set(d.forbid) and "morning_window" in d.next_check
    assert d.personal["applied"][0]["effect"] == "queued_morning"
    # 업무 자체는 취소되지 않는다: 다음 날 오전에는 다시 제안한다
    _f, d_am = decide_one(engine, now=datetime(2026, 12, 17, 9, 10, tzinfo=KST))
    assert (d_am.mode, d_am.action) == ("suggest", "draft_progress")
    # 실행 직전 재검사도 같은 판단을 쓴다 (대기 중에는 실행하지 않음)
    code, *_ = engine.commitments.check_action("pA", f.id, KIM, visible=True, action_key=d.action_key,
                                               state_version=d.state_version, now=BASE)
    assert code == 409


def test_ax22_deadline_overrides_morning(engine):
    load_case(engine, "AX22")
    add_pref(engine, MORNING_TEXT)
    f, d = decide_one(engine, now=AX22_NOW)
    assert f.due_changed and f.due_at.startswith("2026-12-16T17:00")
    assert (d.mode, d.action) == ("suggest", "draft_progress")
    assert "17시" in d.why_now and "변경" in d.why_now and "due_change" in d.preview
    assert d.personal["applied"][0]["effect"] == "overridden_by_deadline"
    assert "defer_to_next_day" in d.forbid and "기한" in d.preview["timing"]


def test_other_purpose_is_not_affected(engine):
    """보고 선호는 조달 판단을 미루지 않는다 (범위가 맞는 선호만 적용)."""
    load_case(engine, "AX11")
    add_pref(engine, MORNING_TEXT)
    _f, d = decide_one(engine)
    assert (d.mode, d.action) == ("suggest", "draft_sample_inquiry") and not d.personal.get("applied")


# ------------------------------------------------------------------ 3. 개인 간 격리 · 유용성
def test_personal_isolation(engine):
    load_case(engine, "AX21", "pA", author=KIM)
    load_case(engine, "AX21", "pB", author=LEE)
    add_pref(engine, MORNING_TEXT, user=KIM)
    _f, dk = decide_one(engine, "pA", user=KIM)
    _f, dl = decide_one(engine, "pB", user=LEE, name="이연구")
    assert dk.action == "queue_morning" and dl.action == "draft_progress" and not dl.personal.get("applied")
    assert engine.commitments.timing_prefs(LEE) == []
    # 김연구의 실행 결과는 이연구의 유용성 추정에 섞이지 않는다
    engine.commitments.store.record_suggestion(KIM, dk, "executed")
    _f, dl2 = decide_one(engine, "pB", user=LEE, name="이연구")
    assert dl2.personal["usefulness"] == pytest.approx(pt.PRIOR_MEAN)


def test_usefulness_hierarchical_smoothing():
    now = datetime(2026, 12, 16, 5, 0, tzinfo=timezone.utc)
    ev = [{"decision_id": "a:1", "event_type": "executed", "purpose": "report", "audience": "external",
           "at": now.isoformat()}]
    u = pt.usefulness(ev, purpose="report", audience="external", now=now)
    assert u["user"] == pytest.approx(4 / 6, abs=1e-3)                       # (3+1)/(5+1)
    assert u["purpose"] == pytest.approx((4 / 6 * 5 + 1) / 6, abs=1e-3)
    # 같은 결정은 한 번만 센다 · '나중에' · 실패 · 무응답은 표본이 아니다
    dup = ev + [dict(ev[0]), {"decision_id": "b:1", "event_type": "later", "at": now.isoformat()},
                {"decision_id": "c:1", "event_type": "failed", "at": now.isoformat()},
                {"decision_id": "d:1", "event_type": "decided", "at": now.isoformat()}]
    assert pt.usefulness(dup, now=now)["user"] == pytest.approx(4 / 6, abs=1e-3)
    # 반감기 45일: 45일 전 성공은 0.5건
    old = [{**ev[0], "at": (now - timedelta(days=45)).isoformat()}]
    assert pt.usefulness(old, now=now)["user"] == pytest.approx(3.5 / 5.5, abs=1e-3)
    # 무시는 실패 표본
    neg = [{**ev[0], "event_type": "not_needed"}]
    assert pt.usefulness(neg, now=now)["user"] == pytest.approx(3 / 6, abs=1e-3)
    assert pt.usefulness([], now=now)["value"] == pytest.approx(0.6)


def test_flag_off_restores_default(engine, monkeypatch):
    load_case(engine, "AX21")
    add_pref(engine, MORNING_TEXT)
    monkeypatch.setenv(pt.FLAG_ENV, "off")
    _f, d = decide_one(engine)
    assert (d.mode, d.action) == ("suggest", "draft_progress") and d.personal == {}


# ------------------------------------------------------------------ 4. 화면 · API · 기억 삭제
def test_card_shows_applied_preference(engine, monkeypatch):
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "on")
    load_case(engine, "AX20")
    pref = add_pref(engine, quoted_pref("AX20"))
    u = UserCtx(KIM, display_name="김연구", visible=lambda p: p == "pA")
    ev = engine.proactive_engine.evaluate(u, route="project", project_id="pA", tab="plan", limit=3, now=BASE)
    cm = [c for c in ev["ranked"] if c.get("commitment")]
    assert cm and cm[0]["commitment"]["personal"]["applied"][0]["id"] == pref["id"]
    assert cm[0]["directive_matched"] is True and "미리" in cm[0]["directive_text"]
    # 오전 모음 대기는 화면 후보가 되지 않는다
    load_case(engine, "AX21", "pB")
    add_pref(engine, MORNING_TEXT, pid="pB")
    u2 = UserCtx(KIM, display_name="김연구", visible=lambda p: p == "pB")
    ev2 = engine.proactive_engine.evaluate(u2, route="project", project_id="pB", tab="plan", limit=3, now=BASE)
    assert not [c for c in ev2["ranked"] if c.get("commitment")]
    src = (ROOT / "dashboard" / "src" / "components" / "GlobalCopilot.tsx").read_text(encoding="utf-8")
    assert "data-copilot-why" in src and 'settle(item, "morning")' in src and "forgetCopilotMemory" in src


def test_morning_feedback_snoozes_until_morning(api):
    c, e = api
    now = datetime.now(KST)
    f, d = _ax28_api(e, at=now)
    key = f"cm:{d.action_key}:{d.action}"
    r = c.post("/api/me/next-actions/feedback", headers=KIM_H,
               json={"suggestion_key": key, "suggestion_type": "commit_draft_answer", "outcome": "morning",
                     "project_id": "pA", "commitment_id": f.id})
    assert r.status_code == 200 and r.json()["weights_changed"] is False
    assert e.commitments.store.snoozed(KIM, d.action_key, d.state_version)
    row = [x for x in e.commitments.store.suggestion_events(KIM) if x["event_type"] == "morning"][0]
    assert row["result_ref"] > datetime.now(timezone.utc).isoformat() and row["purpose"] == "request"
    # '오전에' 는 유용성 표본이 아니다
    assert pt.usefulness(e.commitments.store.suggestion_events(KIM))["n_user"] == 0


def test_api_forget_memory(api):
    c, e = api
    now = datetime.now(KST)
    f, d = _ax28_api(e, at=now)
    e.proactive_store.add_directive(KIM, MORNING_TEXT)
    e.proactive_store.add_directive(LEE, MORNING_TEXT)
    e.commitments.store.record_suggestion(KIM, d, "executed")
    e.commitments.store.record_suggestion(LEE, d, "executed")
    e.work_profiles.record_feedback(KIM, suggestion_key="s1", suggestion_type="spec_review", outcome="executed")
    n_events = len(e.commitments.store.events("pA"))
    r = c.delete("/api/me/copilot/memory", headers=KIM_H)
    assert r.status_code == 200, r.text
    body = r.json()["deleted"]
    assert body["directives"] == 1 and body["suggestion_events"] >= 1 and body["feedback"] == 1
    assert e.proactive_store.list_directives(KIM, active_only=False) == []
    assert e.commitments.store.suggestion_events(KIM) == []
    assert (e.work_profiles.get_profile(KIM) or {}).get("action_weights", {}) == {}
    # 다른 사용자 · 과제 원장은 남는다
    assert len(e.proactive_store.list_directives(LEE)) == 1 and e.commitments.store.suggestion_events(LEE)
    assert len(e.commitments.store.events("pA")) == n_events
    # 지시만 남기는 선택
    e.proactive_store.add_directive(KIM, MORNING_TEXT)
    assert c.delete("/api/me/copilot/memory?keep_directives=true", headers=KIM_H).status_code == 200
    assert len(e.proactive_store.list_directives(KIM)) == 1


def test_directive_change_clears_cache(engine):
    pref = add_pref(engine, MORNING_TEXT)
    engine.proactive_store._exec("INSERT INTO proactive_inference_cache(email, state_hash, ranked_json, created_at, expires_at)"
                                 " VALUES (?, 'h1', '[]', 0, 9e18)", (KIM,))
    assert engine.proactive_store.clear_cache(KIM) == 1
    assert engine.proactive_store.delete_directive(KIM, pref["id"])


# ------------------------------------------------------------------ 5. 부록 A 전체 회귀 (AX01~28, 같은 경로)
PREFS = {"AX20": lambda: quoted_pref("AX20"), "AX21": lambda: quoted_pref("AX21"), "AX22": lambda: MORNING_TEXT}
ALL_CASES = tuple(f"AX{i:02d}" for i in range(1, 29))


@pytest.mark.parametrize("sid", ALL_CASES)
def test_appendix_a_full_regression(engine, sid):
    now = at_of(sid)
    load_case(engine, sid)
    if sid in PREFS:
        add_pref(engine, PREFS[sid]())
    if sid == "AX24":
        engine.commitments.pc_online_fn = lambda _em: False
    if sid == "AX23":
        facts = engine.commitments.facts_for_project("pA", KIM, display_name="김연구", visible=False, now=now)
        assert len(facts) == 1
        d = engine.commitments.decide_commitment(facts[0], KIM, now)
    else:
        _f, d = decide_one(engine, now=now)
    want = SCEN[sid]["expect"]
    assert d.mode == want["mode"], (sid, d.mode, d.action, d.reason_code)
    if want["action"] != "none":
        assert d.action == want["action"], (sid, d.action, d.reason_code)
    assert set(ap.ALWAYS_FORBID) <= set(d.forbid)
    assert d.policy_version == ap.POLICY_VERSION
