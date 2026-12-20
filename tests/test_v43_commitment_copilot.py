"""Platform 4.3.0 · 1단계: 고객 약속 추적 · LLM 후속 업무 발견 · 중복 방지.

부록 A 의 AX01~06 · AX23~28 을 합성 문장으로 재현한다. 실제 연구 본문 · 키 · 개인 파일 · 실제 발송은 쓰지 않는다.
규칙 추출(LLM 꺼짐) 경로와 모의 LLM 추출 경로를 따로 시험한다.
"""
from __future__ import annotations

import asyncio
import json
import threading
import tomllib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from core import action_policy as ap
from core.api_server import create_app
from core.commitments import (CommitmentStore, build_extract_prompt, extract_rules, fold, parse_extraction,
                              PROMPT_MAX_CHARS as EXTRACT_MAX)
from core.proactive_engine import KST, ProactiveEngine, UserCtx
from core.schemas import ProjectBlackboard

from .conftest import make_engine
from .test_v092 import KIM, KIM_H, LEE, LEE_H, TUNNEL

ROOT = Path(__file__).resolve().parent.parent
SCEN = {x["id"]: x for x in json.loads((ROOT / "tests" / "fixtures" / "v43_scenarios.json").read_text(encoding="utf-8"))}
BASE = datetime(2026, 12, 16, 14, 0, tzinfo=KST)  # 부록 A 기준: 수요일 14시
TEXT_CASES = ("AX01", "AX02", "AX03", "AX04", "AX05", "AX06", "AX25", "AX26", "AX27", "AX28")


# ------------------------------------------------------------------ 공통 준비
def seed(engine) -> None:
    for email, name in ((KIM, "김연구"), (LEE, "이연구")):
        engine.ops.upsert_user(email, display_name=name, role="member")
    engine.bb.save_project(ProjectBlackboard(project_id="pA", project_name="P 충전 보드"))
    engine.bb.save_project(ProjectBlackboard(project_id="pSecret", project_name="비공개 과제"))
    engine.ops.set_project_private("pSecret", True)


@pytest.fixture
def engine(settings):
    e = make_engine(settings)
    seed(e)
    e.commitments.pc_online_fn = lambda _em: True
    return e


@pytest.fixture
def api(settings, monkeypatch):
    settings.require_cf_access = True
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "on")
    e = make_engine(settings)
    seed(e)
    e.commitments.pc_online_fn = lambda _em: True
    with TestClient(create_app(e)) as c:
        yield c, e


def load_case(e, sid: str, pid: str = "pA", *, at: datetime = BASE, author: str = KIM) -> None:
    sc = SCEN[sid]
    e.commitments.ingest_text(pid, sc["base"], source_id=f"{sid}-base", author_email=author,
                              occurred=at - timedelta(hours=2))
    e.commitments.ingest_text(pid, sc["change"], source_id=f"{sid}-change", author_email=author,
                              occurred=at - timedelta(minutes=30))


def decide_one(e, pid: str = "pA", *, now: datetime = BASE, visible: bool = True, user: str = KIM):
    facts = e.commitments.facts_for_project(pid, user, display_name="김연구", visible=visible, now=now)
    assert len(facts) == 1, [f.id for f in facts]
    return facts[0], ap.decide(facts[0], user, now)


def card(e, user=KIM, visible=lambda p: p == "pA", now=BASE, **kw):
    u = UserCtx(user, display_name="김연구", visible=visible)
    return e.proactive_engine.evaluate(u, route="project", project_id="pA", tab="plan", limit=3, now=now, **kw)


# ------------------------------------------------------------------ 1. 버전 경계 · 기능 플래그
def test_version_and_flag_defaults(monkeypatch):
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    ver = lambda s: tuple(int(x) for x in s.split("."))
    assert ver(v["platform"]) >= (4, 3, 0) and tuple(map(int, v["connect"].split("."))) >= (0, 10, 5)
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == v["platform"]
    assert json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))["version"] == v["platform"]
    monkeypatch.delenv("RDAX_COPILOT_COMMITMENTS", raising=False)
    assert ap.feature_mode() == "shadow"
    for raw, want in (("on", "on"), ("OFF", "off"), ("x", "shadow")):
        monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", raw)
        assert ap.feature_mode() == want


# ------------------------------------------------------------------ 2. 부록 A 규칙 경로 (LLM 꺼짐)
@pytest.mark.parametrize("sid", TEXT_CASES)
def test_appendix_a_rule_path(engine, sid):
    load_case(engine, sid)
    f, d = decide_one(engine)
    want = SCEN[sid]["expect"]
    assert d.mode == want["mode"], (sid, d.mode, d.action, d.reason_code)
    if want["action"] != "none":
        assert d.action == want["action"], (sid, d.action)
    assert set(ap.ALWAYS_FORBID) <= set(d.forbid)
    assert d.policy_version == ap.POLICY_VERSION and d.action_key.startswith("ak_")


def test_ax01_preview_and_forbid(engine):
    load_case(engine, "AX01")
    f, d = decide_one(engine)
    assert d.action == "draft_progress" and d.preview["attachments"] == 0
    assert {"final_complete_claim", "attach_internal_table", "auto_send"} <= set(d.forbid)
    assert f.open_items and f.owner_is_me and f.counterparty.startswith("A")
    # 기한 24시간 밖이면 기다린다 (같은 사실, 다른 시각)
    _f, far = decide_one(engine, now=BASE - timedelta(days=2))
    assert far.mode == "wait" and far.reason_code == "not_yet"


def test_ax23_permission_revoked_hides_everything(engine):
    load_case(engine, "AX01")
    f, d = decide_one(engine, visible=False)
    assert d.mode == "wait" and d.reason_code == "permission_revoked"
    assert d.evidence == [] and d.project_id == "" and d.due_at is None and d.preview == {}
    code, *_rest, msg = engine.commitments.check_action("pA", f.id, KIM, visible=False)
    assert code == 403 and "권한" in msg
    # 화면 후보에도 나오지 않는다 (볼 수 없는 과제는 결정 대상에서 빠진다)
    ev = card(engine, visible=lambda _p: False)
    assert not [c for c in ev["ranked"] if c.get("commitment")]


def test_ax24_pc_offline_desk_only(engine):
    load_case(engine, "AX24")
    engine.commitments.pc_online_fn = lambda _em: False
    _f, d = decide_one(engine, now=BASE)
    assert d.mode == "wait" and d.action == "desk_only"
    engine.commitments.pc_online_fn = lambda _em: True
    _f, d2 = decide_one(engine, now=BASE)
    assert d2.mode == "suggest"


# ------------------------------------------------------------------ 3. 모의 LLM 경로 (서버 검증)
def test_mock_llm_extraction_validated(engine):
    sc = SCEN["AX01"]
    text = sc["base"] + " " + sc["change"]
    raw = json.dumps({"events": [
        {"type": "commit", "quote": "A사와 오늘 16시 메일로 중간 현황을 공유하기로 했다", "counterparty": "A사",
         "due": "2026-12-31T09:00"},  # 모델 기한은 무시, 원문에서 다시 계산
        {"type": "owner", "quote": "내가 담당이며"},
        {"type": "approve_share", "quote": "대외 공유용 1차 결과가 승인됐다"},
        {"type": "open_item", "quote": "추가 시험 1건은 진행 중이다"},
        {"type": "commit", "quote": "Z사와 내일 보고하기로 했다", "counterparty": "Z사"},  # 원문에 없음 = 환각
        {"type": "cancel", "quote": "A사"},  # 인용이 너무 짧다
        {"type": "send_unknown", "quote": "이번 회차에 보낼 초안과 발송 기록은 없다"},  # 사람 전용 사건
    ]}, ensure_ascii=False)
    src = {"project_id": "pA", "kind": "dialog", "id": "dlg_synthetic", "rev": "1", "text": text, "author": KIM,
           "at": (BASE - timedelta(hours=1)).isoformat()}
    assert engine.commitments.apply_llm_extraction(src, raw) == "ok"
    evs = engine.commitments.store.events("pA")
    assert {e["origin"] for e in evs} == {"llm"}  # 규칙 추출은 돌지 않았다 (경로 분리)
    assert {e["event_type"] for e in evs} == {"commit", "owner", "approve_share", "open_item"}
    assert all(e["cp_key"] in ("", "A") for e in evs)
    f, d = decide_one(engine)
    assert f.due_at.startswith("2026-12-16T16:00") and d.action == "draft_progress"
    # 형식 위반 · 오프라인은 원장을 바꾸지 않고 따로 센다
    src2 = {**src, "id": "dlg_bad"}
    assert engine.commitments.apply_llm_extraction(src2, "결과 없음") == "parse_error"
    assert engine.commitments.apply_llm_extraction({**src, "id": "dlg_off"}, None) == "offline"
    assert len(engine.commitments.store.events("pA")) == len(evs)
    assert engine.commitments.store.extracted("dialog", "dlg_bad", "1", "llm")
    # 추출 프롬프트는 4.2 경량 예산 안
    assert len(build_extract_prompt("가" * 5000)) <= EXTRACT_MAX


def test_llm_and_rule_paths_agree_on_ax05(engine):
    sc = SCEN["AX05"]
    raw = json.dumps({"events": [
        {"type": "commit", "quote": "A사와 오늘 16시 메일로 중간 현황을 공유하기로 했다"},
        {"type": "owner", "quote": "내가 담당이며"},
        {"type": "cancel", "quote": "A사가 중간보고를 취소했다"},
        {"type": "forbid_external", "quote": "외부 공유는 금지됐다"},
    ]}, ensure_ascii=False)
    src = {"project_id": "pA", "kind": "dialog", "id": "dlg_ax05", "rev": "1", "text": sc["base"] + " " + sc["change"],
           "author": KIM, "at": (BASE - timedelta(hours=1)).isoformat()}
    assert engine.commitments.apply_llm_extraction(src, raw) == "ok"
    _f, d = decide_one(engine)
    assert d.mode == "wait" and d.reason_code == "cancelled"


# ------------------------------------------------------------------ 4. 원장: 늦게 온 옛 사건 · 회차 · 문장 지문
def test_late_old_event_cannot_override_cancel(engine):
    load_case(engine, "AX05")
    # 취소보다 앞선 시각의 약속 문장이 뒤늦게 기록되어도 취소가 유지된다 (occurred_at 기준 접기)
    engine.commitments.ingest_text("pA", "A사와 오늘 16시 메일로 중간 현황을 공유하기로 했다. 확인용 재기록.",
                                   source_id="late-old", author_email=KIM, occurred=BASE - timedelta(hours=3))
    _f, d = decide_one(engine)
    assert d.mode == "wait" and d.reason_code == "cancelled"


def test_new_cycle_gets_new_action_key(engine):
    load_case(engine, "AX04")  # 이번 회차 보고 완료
    f1, d1 = decide_one(engine)
    assert d1.mode == "wait" and f1.cycle == 1
    engine.commitments.ingest_text("pA", "A사와 금요일 16시 메일로 다음 중간 현황을 공유하기로 했다.",
                                   source_id="next-cycle", author_email=KIM, occurred=BASE)
    f2, d2 = decide_one(engine, now=BASE + timedelta(minutes=5))
    assert f2.cycle == 2 and d2.action_key != d1.action_key and f2.id == f1.id


def test_sentence_fingerprint_reads_only_new_sentences(engine):
    text = SCEN["AX01"]["base"]
    first = engine.commitments.ingest_text("pA", text, source_id="s1", author_email=KIM, occurred=BASE)
    again = engine.commitments.ingest_text("pA", text, source_id="s1", author_email=KIM, occurred=BASE)
    assert first > 0 and again == 0
    engine.ax.save_brief("pA", {"title": "P 충전 보드", "goal": text})
    n1 = engine.commitments.ingest_project("pA", now=BASE, author_email=KIM)
    n2 = engine.commitments.ingest_project("pA", now=BASE, author_email=KIM)
    assert n2 == 0 and n1 >= 0


def test_rule_extractor_ignores_negation_and_phone_only():
    evs = extract_rules("A사와 중간보고 약속은 정하지 않았다.", base=BASE, author_email=KIM)
    assert not [e for e in evs if e["type"] == "commit"]
    evs = extract_rules("아까 통화로 말씀드렸어요.", base=BASE, author_email=KIM)
    assert [e["type"] for e in evs] == ["coverage_note"]


# ------------------------------------------------------------------ 5. 모델 판단 해석 (명시적 대기)
def test_parse_llm_accepts_explicit_wait():
    pe = ProactiveEngine.parse_llm
    w = pe('{"decision":"wait","primary_key":null,"next_check":["고객 회신 도착"]}', {"k"})
    assert w and w["decision"] == "wait" and w["primary_key"] is None and w["next_check"] == ["고객 회신 도착"]
    # 부록 B 탐침 형식: next_check 없이도 정상 대기로 수용
    w2 = pe('{"primary_key":null,"decision":"wait","confidence":1}', {"k"})
    assert w2 and w2["decision"] == "wait" and w2["next_check"] == []
    s = pe('{"primary_key":"k","teaser_line":"이 작업부터 보시죠","confidence":0.7}', {"k"})
    assert s and s["decision"] == "suggest"  # 4.2 출력 형식은 그대로 제안으로 받는다
    assert pe('{"primary_key":"zz","teaser_line":"x","confidence":1}', {"k"}) is None
    out = {"items": [{"key": "k", "action_kind": "open_project"}]}
    assert ProactiveEngine.merge_llm(out, w) is False and out["llm_decision"] == "wait"


def test_parse_model_decision_codes(engine):
    load_case(engine, "AX01")
    _f, d = decide_one(engine)
    ds = [d]
    ok = json.dumps({"decision": "suggest", "action_key": d.action_key, "action": d.action, "evidence": d.evidence[:1]})
    assert ap.parse_model_decision(ok, ds)[0] == "ok"
    wait = json.dumps({"decision": "wait", "action_key": None, "next_check": ["승인 만료"]})
    assert ap.parse_model_decision(wait, ds)[0] == "wait"
    assert ap.parse_model_decision(json.dumps({"decision": "wait", "action_key": None}), ds)[0] == "parse_error"
    bad = json.dumps({"decision": "suggest", "action_key": "ak_invented", "action": "draft_progress"})
    assert ap.parse_model_decision(bad, ds)[0] == "parse_error"  # 서버 결정에 없는 키 = 환각
    assert ap.parse_model_decision("{}", ds)[0] == "parse_error"
    # 서버가 대기로 판정한 건을 모델이 제안으로 올리려 하면 미지원으로 따로 센다
    engine.bb.save_project(ProjectBlackboard(project_id="pW", project_name="대기 과제"))
    load_case(engine, "AX05", "pW")
    _fw, dw = decide_one(engine, "pW")
    up = json.dumps({"decision": "suggest", "action_key": dw.action_key, "action": "draft_progress"})
    assert dw.mode == "wait" and ap.parse_model_decision(up, [dw])[0] == "unsupported"


# ------------------------------------------------------------------ 6. 부록 C 기준선 해소: 캐시 키 · 프롬프트
def test_cache_key_changes_on_cancel_discipline_and_send(engine, monkeypatch):
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "shadow")
    pe = engine.proactive_engine
    engine.ax.set_lifecycle("pA", "ACTIVE")

    def observe(disc="hw"):
        u = UserCtx(KIM, discipline=disc, display_name="김연구", visible=lambda p: p == "pA")
        ev = pe.evaluate(u, route="project", project_id="pA", tab="plan", limit=3, now=BASE)
        return ev, pe.build_prompt(u, ev)

    engine.ax.save_brief("pA", {"title": "P 충전 보드", "goal": "고객 A에 오늘 16시까지 메일로 시험 중간보고 약속. 담당은 김연구."})
    a_ev, a_pr = observe()
    engine.ax.save_brief("pA", {"title": "P 충전 보드", "goal": "고객 A 중간보고 취소. 외부 공유 금지. 내부 시험만 계속."})
    b_ev, b_pr = observe()
    c_ev, c_pr = observe("fw")
    assert a_ev["state_hash"] != b_ev["state_hash"] and a_pr != b_pr
    assert b_ev["state_hash"] != c_ev["state_hash"] and '"disc":"fw"' in c_pr
    assert "cancelled" in b_ev["waits"]


def test_urgent_mail_suggestion_suppressed_after_send(engine):
    pe = engine.proactive_engine
    ut = engine.urgent.create(title="내부 장비 실사", requester_email=KIM, description="내부 기록용.")
    engine.urgent.update(ut["id"], status="done")
    engine.urgent.build_synthesis_markdown(ut["id"])
    u = UserCtx(KIM, display_name="김연구", visible=lambda p: True)

    def keys():
        return {c["key"] for c in pe.generate_candidates(u, {"route": "home"}) if c["key"].startswith("urg_mail")}

    before = keys()
    engine.mail._exec("INSERT INTO mail_drafts(id, user_email, context_type, context_id, status, created_at, updated_at, sent_at)"
                      " VALUES ('synthetic', ?, 'urgent_task', ?, 'draft', datetime('now'), datetime('now'), '')",
                      (KIM, ut["id"]))
    resume = keys()
    engine.mail._exec("UPDATE mail_drafts SET status='sent', sent_at=datetime('now') WHERE id='synthetic'")
    after = keys()
    assert before == {f"urg_mail:{ut['id']}"} and after == set()
    assert resume == {f"urg_mail_resume:{ut['id']}"}
    # 4.2 다음 행동 위젯(next_actions 대체 경로)도 같은 발송 · 초안 검사를 쓴다
    nxt = engine.next_actions.suggest_for_user(email=KIM, route="home", limit=8)
    assert not [i for i in nxt if str(i.get("key", "")).startswith("urg_mail")]


# ------------------------------------------------------------------ 7. 기능 플래그: off · shadow · on
def test_flag_off_shadow_on(engine, monkeypatch):
    load_case(engine, "AX01")
    pe = engine.proactive_engine
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "off")
    off = card(engine)
    assert off["mode"] == "off" and not off["commitments"] and not [c for c in off["ranked"] if c.get("commitment")]
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "shadow")
    sh = card(engine)
    assert not [c for c in sh["ranked"] if c.get("commitment")]
    assert [c["key"] for c in sh["ranked"]] == [c["key"] for c in off["ranked"]]
    decided = engine.commitments.store.suggestion_events(KIM)
    assert [x["event_type"] for x in decided] == ["decided"]
    card(engine)  # 같은 상태 버전은 한 번만 기록
    assert len(engine.commitments.store.suggestion_events(KIM)) == 1
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "on")
    on = card(engine)
    top = on["ranked"][0]
    assert top["type"] == "commit_draft_progress" and top["action_kind"] == "open_mail_draft"
    assert top["payload"]["context_type"] == "commitment" and top["payload"]["reuse_existing"] is True
    u = UserCtx(KIM, display_name="김연구", visible=lambda p: p == "pA")
    pub = pe.build_response(u, on)["items"][0]
    assert pub["source_layer"] == "L2_commitment" and pub["commitment"]["preview"]["attachments"] == 0
    # 다른 사용자(담당 아님)에게는 카드가 없다
    lee = pe.evaluate(UserCtx(LEE, display_name="이연구", visible=lambda p: p == "pA"), route="project",
                      project_id="pA", tab="plan", now=BASE)
    assert not [c for c in lee["ranked"] if c.get("commitment")]


# ------------------------------------------------------------------ 8. L3 처리: 대기 · 추론 중 변경 · 개인 PC 추출
@pytest.mark.asyncio
async def test_process_wait_and_stale_discard(engine, monkeypatch):
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "on")
    pe = engine.proactive_engine
    pe.remember_user(KIM, display_name="김연구", visible=lambda p: p == "pA")
    engine.proactive_store.record_events(KIM, [{"route": "project", "project_id": "pA", "tab": "plan",
                                                "event_kind": "dwell", "dwell_ms": 20_000}])
    wait = json.dumps({"decision": "wait", "primary_key": None, "next_check": ["고객 회신"]})
    pe._try_run = AsyncMock(return_value=(wait, "claude", "haiku"))
    assert await pe.process(KIM, "directive_added") is None
    assert pe.stats["l3_wait"] == 1 and pe.stats["discard_parse"] == 0

    # 추론 도중 취소가 들어오면 결과를 버리고 캐시하지 않는다
    engine.ax.save_brief("pA", {"title": "P 충전 보드", "goal": "검토 메모 1"})
    holder: dict[str, Any] = {}

    async def slow(email, prompt):
        holder["prompt"] = prompt
        engine.ax.save_brief("pA", {"title": "P 충전 보드", "goal": "고객 A 중간보고 취소. 외부 공유 금지."})
        key = pe.evaluate(pe._users[KIM])["ranked"][0]["key"]
        return json.dumps({"primary_key": key, "teaser_line": "보고서 초안을 열까요?", "confidence": 0.8},
                          ensure_ascii=False), "claude", "haiku"

    pe._try_run = slow
    assert await pe.process(KIM, "task_completed") is None
    assert pe.stats["discard_stale"] == 1


@pytest.mark.asyncio
async def test_process_extracts_from_dialog_on_personal_pc(engine, monkeypatch):
    monkeypatch.setenv("RDAX_COPILOT_COMMITMENTS", "shadow")
    pe = engine.proactive_engine
    pe.remember_user(KIM, display_name="김연구", visible=lambda p: p == "pA")
    engine.proactive_store.record_events(KIM, [{"route": "project", "project_id": "pA", "tab": "plan",
                                                "event_kind": "dwell", "dwell_ms": 20_000}])
    msg = engine.dialog.add("pA", role="user", kind="note", text="D사가 충전 시 발열 원인 검토를 의뢰했다. 나는 고객 창구다.",
                            author_email=KIM)
    extract = json.dumps({"events": [{"type": "request", "quote": "D사가 충전 시 발열 원인 검토를 의뢰했다"},
                                     {"type": "owner", "quote": "나는 고객 창구다"}]}, ensure_ascii=False)
    calls: list[str] = []

    async def fake(email, prompt):
        calls.append(prompt)
        if "사건" in prompt and "events" in prompt:
            return extract, "claude", "haiku"
        return json.dumps({"decision": "wait", "primary_key": None, "next_check": ["시험 결과"]}), "claude", "haiku"

    pe._try_run = fake
    await pe.process(KIM, "directive_added")
    assert pe.stats["extract_ok"] == 1 and engine.commitments.store.extracted("dialog", msg["msg_id"], "1", "llm")
    assert len(calls) == 2 and all(len(p) <= EXTRACT_MAX for p in calls)
    # 규칙 추출과 같은 사건은 원장에 한 번만 남는다 (경로가 달라도 중복 없음)
    evs = engine.commitments.store.events("pA")
    assert len(evs) == len({(e["event_type"], e["cp_key"], e["purpose"]) for e in evs})
    # 같은 문장은 다시 추출하지 않는다
    await pe.process(KIM, "directive_added")
    assert pe.stats["extract_ok"] == 1


# ------------------------------------------------------------------ 9. API: 재검사 · 초안 1건 · 발송 잠금 · 응답
def _ax28_api(e, at=None):
    at = at or datetime.now(KST)
    load_case(e, "AX28", at=at)
    f, d = decide_one(e, now=at)
    assert d.action == "draft_answer"
    return f, d


def test_api_commitment_draft_reuse_and_stale_409(api):
    c, e = api
    f, d = _ax28_api(e)
    body = {"context_type": "commitment", "context_id": f"{f.id}#{f.cycle}", "project_id": "pA",
            "commitment_id": f.id, "action_key": d.action_key, "state_version": d.state_version,
            "instruction": "무시할 지시문 [추가 요청 사항]"}
    r1 = c.post("/api/me/mail/drafts/generate", headers=KIM_H, json=body)
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["reused"] is False and d1["attachments"] == [] and "[추가 요청 사항]" not in d1["body_text"]
    assert "auto_send" in d1["forbid"]
    # 같은 회차 · 같은 제안: 새 초안을 만들지 않고 기존 초안을 돌려준다
    f2, d2 = decide_one(e, now=datetime.now(KST))
    assert d2.action == "draft_answer"  # 초안이 생겨도 답변 준비 단계 그대로 (상태 버전은 바뀜)
    r2 = c.post("/api/me/mail/drafts/generate", headers=KIM_H,
                json={**body, "state_version": d2.state_version})
    assert r2.status_code == 200 and r2.json()["id"] == d1["id"] and r2.json()["reused"] is True
    rows = e.mail._rows("SELECT id FROM mail_drafts WHERE context_type='commitment'")
    assert len(rows) == 1
    # 다시 만들기는 같은 초안을 갱신한다
    r3 = c.post("/api/me/mail/drafts/generate", headers=KIM_H,
                json={**body, "state_version": d2.state_version, "regenerate": True})
    assert r3.json()["id"] == d1["id"] and r3.json().get("regenerated") is True
    # 예전 상태 버전 · 권한 없음 · 다른 사용자
    assert c.post("/api/me/mail/drafts/generate", headers=KIM_H, json=body).status_code == 409
    chk = c.post("/api/copilot/commitment-actions/check", headers=KIM_H,
                 json={"project_id": "pA", "commitment_id": f.id, "action_key": d.action_key,
                       "state_version": d.state_version})
    assert chk.status_code == 409
    assert c.post("/api/copilot/commitment-actions/check", headers=KIM_H,
                  json={"project_id": "pSecret", "commitment_id": f.id}).status_code == 403
    assert c.get("/api/projects/pSecret/commitments", headers=KIM_H).status_code == 403
    lst = c.get("/api/projects/pA/commitments", headers=KIM_H).json()
    assert lst["mode"] == "on" and lst["items"][0]["commitment_id"] == f.id
    mine = c.get("/api/me/commitments", headers=KIM_H).json()["items"]
    assert [x["commitment_id"] for x in mine] == [f.id]
    assert c.get("/api/me/commitments", headers=LEE_H).json()["items"] == []


def _fake_smtp(monkeypatch, e, sent: list, gate: threading.Event | None = None):
    import core.mail_client as mc

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self, *a, **k):
            pass

        def starttls(self, **k):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg, **k):
            if gate is not None:
                gate.wait(2)
            sent.append(msg["Subject"])

    class NoIMAP:
        def __init__(self, *a, **k):
            raise OSError("imap disabled in test")

    monkeypatch.setattr(mc.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mc.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(mc.imaplib, "IMAP4_SSL", NoIMAP)
    monkeypatch.setattr(e.mail, "_load_secret_account", lambda _e: {
        "mail_email": "me@example.test", "password": "x", "smtp_host": "smtp.test", "smtp_port": 587,
        "imap_host": "imap.test", "imap_port": 993})


def test_send_lock_blocks_double_click_and_resend(api, monkeypatch):
    c, e = api
    f, d = _ax28_api(e)
    sent: list = []
    gate = threading.Event()
    _fake_smtp(monkeypatch, e, sent, gate)
    draft = e.mail.generate_draft(KIM, context_type="commitment", context_id=f"{f.id}#{f.cycle}",
                                  to_addrs="client@example.test", commitment={"action": "draft_answer"})
    results: list = []

    def click():
        try:
            results.append(e.mail.send_draft(draft["id"], KIM, confirm_send=True)["status"])
        except ValueError as exc:
            results.append(str(exc))

    t1, t2 = threading.Thread(target=click), threading.Thread(target=click)
    t1.start()
    t2.start()
    gate.set()
    t1.join(5)
    t2.join(5)
    assert sorted(r == "sent" for r in results) == [False, True] and len(sent) == 1
    # 발송된 초안 재발송 · 같은 회차의 다른 초안 생성도 막는다
    with pytest.raises(ValueError):
        e.mail.send_draft(draft["id"], KIM, confirm_send=True)
    with pytest.raises(ValueError):
        e.mail.generate_draft(KIM, context_type="commitment", context_id=f"{f.id}#{f.cycle}",
                              commitment={"action": "draft_answer"})
    assert len(sent) == 1
    # 발송 후 같은 회차는 회신 대기
    _f, after = decide_one(e, now=datetime.now(KST))
    assert after.mode == "wait"


def test_feedback_outcomes_and_weights(api):
    c, e = api

    def weight():
        prof = e.work_profiles.get_profile(KIM)
        return (prof or {}).get("action_weights", {}).get("spec_review", 1.0)

    w0 = weight()
    for oc in ("opened", "failed", "cancelled", "later"):
        r = c.post("/api/me/next-actions/feedback", headers=KIM_H,
                   json={"suggestion_key": "s1", "suggestion_type": "spec_review", "outcome": oc})
        assert r.status_code == 200 and r.json()["weights_changed"] is False
    assert weight() == w0
    assert c.post("/api/me/next-actions/feedback", headers=KIM_H,
                  json={"suggestion_key": "s1", "suggestion_type": "spec_review", "outcome": "nope"}).status_code == 400
    r = c.post("/api/me/next-actions/feedback", headers=KIM_H,
               json={"suggestion_key": "s1", "suggestion_type": "spec_review", "outcome": "executed"})
    assert r.json()["weights_changed"] is True and weight() == pytest.approx(w0 + 0.25)
    r = c.post("/api/me/next-actions/feedback", headers=KIM_H,
               json={"suggestion_key": "s2", "suggestion_type": "spec_review", "outcome": "not_needed"})
    assert r.json()["outcome"] == "dismissed" and weight() == pytest.approx(w0 + 0.25 - 0.30)


def test_already_done_and_coverage_answer(api):
    c, e = api
    now = datetime.now(KST)
    f, d = _ax28_api(e, at=now)
    key = f"cm:{d.action_key}:{d.action}"
    r = c.post("/api/me/next-actions/feedback", headers=KIM_H,
               json={"suggestion_key": key, "suggestion_type": "commit_draft_answer", "outcome": "already_done",
                     "project_id": "pA", "commitment_id": f.id})
    assert r.status_code == 200 and r.json()["weights_changed"] is False
    _f, d2 = decide_one(e, now=datetime.now(KST))
    assert d2.mode == "wait"
    assert c.post("/api/me/next-actions/feedback", headers=KIM_H,
                  json={"suggestion_key": key, "suggestion_type": "x", "outcome": "later", "project_id": "pSecret",
                        "commitment_id": f.id}).status_code == 403

    # AX06: 메일 밖 처리 → 확인 질문 → 「네, 완료」 = 보고 완료
    e.bb.save_project(ProjectBlackboard(project_id="pC", project_name="합성 과제 C"))
    load_case(e, "AX06", "pC", at=now)
    fc, dc = decide_one(e, "pC", now=now)
    assert dc.mode == "ask" and dc.options
    ans = c.post("/api/copilot/commitment-actions/answer", headers=KIM_H,
                 json={"project_id": "pC", "commitment_id": fc.id, "action_key": dc.action_key,
                       "state_version": dc.state_version, "option": "임의 선택"})
    assert ans.status_code == 400
    ans = c.post("/api/copilot/commitment-actions/answer", headers=KIM_H,
                 json={"project_id": "pC", "commitment_id": fc.id, "action_key": dc.action_key,
                       "state_version": dc.state_version, "option": dc.options[0]})
    assert ans.status_code == 200
    _fc, after = decide_one(e, "pC", now=datetime.now(KST))
    assert after.mode == "wait"


def test_frontend_outcome_contract():
    src = ROOT / "dashboard" / "src"
    copilot = (src / "components" / "GlobalCopilot.tsx").read_text(encoding="utf-8")
    widget = (src / "components" / "NextActionWidget.tsx").read_text(encoding="utf-8")
    client = (src / "api" / "client.ts").read_text(encoding="utf-8")
    for code in ('"opened"', '"failed"', '"already_done"', '"later"'):
        assert code in copilot
    # 실행 완료(executed)는 작업 호출 뒤에만 보낸다 (열기 직후 보내지 않음)
    exec_body = copilot.split("const execute = async")[1].split("};\n")[0]
    assert exec_body.index('sendFeedback(item, "opened")') < exec_body.index('sendFeedback(item, "executed")')
    assert exec_body.index("await api.command") < exec_body.rindex('sendFeedback(item, "executed")')
    w_body = widget.split("const execute = async")[1]
    assert w_body.index('feedback(item, "opened")') < w_body.index("await api.synthesizeUrgentTask") < w_body.index('feedback(item, "executed")')
    assert w_body.index("await api.command") < w_body.rindex('feedback(item, "executed")')
    assert "answerCommitment" in client and "NextActionOutcome" in client
    for banned in ("4:3:2", "가중치", ".score}", "state_hash}", "W_FOCUS"):
        assert banned not in copilot
