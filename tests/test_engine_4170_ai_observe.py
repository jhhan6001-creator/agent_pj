"""Engine 4.17.0: AI 요청 관측 — 의도 · 근거 범위 · 호출 · 결과당 토큰 (통합 실행계획안 03장 · 13장 AI-01, ADR 069).

자료는 모두 합성이다. 「P17 제어 보드」 · 「LED1 3초」는 계획안의 가상 과제이고, 모델은 모의 LLM 이다(유료 호출 없음).
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from core import ai_observe as ao
from core.ai_observe import ObserveStore, Scope
from core.api_server import create_app
from core.schemas import Actor, IncomingEvent

from .conftest import make_engine

P, Q = "p17", "q99"
LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, LEE)}


# ---------------------------------------------------------------------- ① 의도와 처리 경로 (03장 2절 · 4절)
@pytest.mark.parametrize("msg, kinds, route", [
    ("케이스 고치고 목요일에 공유해", ["change", "deliver"], "design"),        # 2절 ②의 예: 수정안 · 공유를 나눔
    ("이거 좀 더 길게 켜고, 보고에도 넣어 줘.", ["change"], "general"),          # 3절 예: 값이 없으므로 예산 없는 일반 요청
    ("지금 버전 알려줘", ["lookup"], "stored_lookup"),
    ("오늘 일정 알려줘", ["lookup"], "stored_lookup"),
    ("마감일을 다음 주로 미뤄 줘", ["change"], "structured_change"),
    ("PA9 핀 기능이 뭐야?", ["lookup"], "single_question"),
    ("이번 주 주간보고 초안 만들어줘", ["create"], "summary_report"),
    ("LED 점등 타이머를 5초로 바꿔", ["change"], "firmware"),
    ("보드에 펌웨어 기록해 줘", ["physical"], "firmware"),
    ("견적 비교해서 품의 써줘", ["create"], "purchase"),
    ("안녕", [], "general"),                                                      # 아무 규칙에도 없으면 분류 안 됨
])
def test_intents_and_routes_follow_the_plan_examples(msg, kinds, route):
    c = ao.classify(msg)
    assert c["kinds"] == kinds and c["route"] == route
    assert c["kind_labels"] == [ao.INTENTS[k] for k in kinds]


def test_budgets_are_the_plan_table_and_general_has_none():
    assert ao.budget_of("stored_lookup") == {"calls": 0, "extra": 0, "lo": 0, "hi": 0}
    assert ao.budget_of("firmware") == {"calls": 1, "extra": 1, "lo": 4000, "hi": 8000}
    assert ao.budget_of("general")["calls"] is None and ao.budget_of("없는 경로")["hi"] is None


def test_the_same_input_has_one_fingerprint_per_project():
    a = ao.fingerprint("이거 좀 더 길게  켜고,\n보고에도 넣어 줘.", P)
    assert a == ao.fingerprint("이거 좀 더 길게 켜고, 보고에도 넣어 줘.", P)
    assert a != ao.fingerprint("이거 좀 더 길게 켜고, 보고에도 넣어 줘.", Q)  # 다른 과제의 같은 문장은 다른 입력
    assert a != ao.fingerprint("이거 좀 더 짧게 켜고, 보고에도 넣어 줘.", P)


# ---------------------------------------------------------------------- ② 근거 범위 (03장 3절)
def test_scope_keeps_buckets_and_reasons_but_no_text():
    sc = Scope().add("common", "지시문", "너는 비서다").add("required", "요청", "LED1 을 5초로")
    sc.add("related", "주변 부품", "R12 10k", kept=True).add("optional", "이전 대화", kept=False, reason="old_history", count=3)
    sc.add("related", "DB 사실", "가" * 50, reason="cut")
    s = sc.summary()
    assert set(s["buckets"]) == {"common", "required", "related", "optional"}
    assert s["buckets"]["optional"]["tokens"] == 0 and s["buckets"]["related"]["parts"] == ["주변 부품", "DB 사실"]
    assert [(d["label"], d["count"], d["reason_label"]) for d in s["dropped"]] == [("이전 대화", 3, "오래된 대화"), ("DB 사실", 1, "글자 상한으로 일부만 보냄")]
    assert s["kept_tokens"] == sum(b["tokens"] for b in s["buckets"].values()) > 0
    assert "LED1" not in json.dumps(s, ensure_ascii=False)  # 원문은 남지 않는다
    with pytest.raises(ValueError):
        Scope().add("기타", "x")
    with pytest.raises(ValueError):
        Scope().add("common", "x", reason="몰라서")


# ---------------------------------------------------------------------- ③ 호출 · 토큰 · 결과당 토큰 (03장 6절)
def run(tokens: int, verdict: str, *, src: str = "actual", calls: int = 1, fp: str = "f1", at: str = "2026-12-29T00:00:00+00:00") -> dict:
    cs = [{"token_source": src, "input_tokens": tokens // calls, "output_tokens": 0, "outcome": "ok"} for _ in range(calls)]
    return {"verdict": verdict, "calls": cs, "tokens": ao.tokens_of(cs), "input_fp": fp, "created_at": at}


def test_per_result_tokens_match_the_plan_example():
    base = [run(10_000, "pass")] * 8 + [run(10_000, "fail")] * 2      # 100,000 토큰으로 8건 통과
    better = [run(7_000, "pass")] * 8 + [run(7_000, "fail")] * 2      # 70,000 토큰으로 8건 통과
    worse = [run(7_000, "pass")] * 6 + [run(7_000, "fail")] * 4       # 70,000 토큰으로 6건 통과
    assert ao.per_result(base)["per_result"] == 12_500 and ao.per_result(better)["per_result"] == 8_750
    good = ao.compare(base, better)
    assert good["saving"] == 0.3 and good["decision"] == "목표 달성"
    held = ao.compare(base, worse)
    assert round(held["cand"]["per_result"]) == 11_667 and held["decision"] == "보류"  # 줄었어도 맞음 비율이 내려감
    none = ao.per_result([run(5_000, "fail")])
    assert none["per_result"] is None and none["label"] == "산출 불가" and ao.compare(base, [run(5, "fail")])["decision"] == "산출 불가"


def test_unjudged_runs_stay_out_and_sources_are_not_mixed():
    rows = [run(1_000, "pass"), run(9_999, ""), run(400, "pass", src="estimated"), run(0, "fail", src="unavailable", calls=2)]
    s = ao.per_result(rows)
    assert (s["judged"], s["passed"], s["unjudged"]) == (3, 2, 1)
    assert (s["actual"], s["estimated"], s["unavailable_calls"], s["model_calls"]) == (1_000, 400, 2, 4)
    assert s["missing_rate"] == 0.5 and s["per_result"] == 700
    hit = ao.tokens_of([{"token_source": "cache_hit", "input_tokens": 0, "output_tokens": 0}])
    assert hit["model_calls"] == 0 and hit["cache_hits"] == 1  # 재사용은 모델 호출로 세지 않는다


def test_usage_rows_keep_source_and_estimates_apart():
    est = ao.call_row({"provider": "claude", "model": "m", "token_source": "estimated", "input_tokens": 0, "output_tokens": 0,
                       "estimated_input_tokens": 120, "estimated_output_tokens": 30}, 1)
    assert (est["token_source"], est["input_tokens"], est["output_tokens"]) == ("estimated", 120, 30)
    gone = ao.call_row({"provider": "gemini", "token_source": "unavailable"}, 2)
    assert gone["token_source"] == "unavailable" and gone["input_tokens"] == 0
    fb = ao.call_row({"provider": "claude", "input_tokens": 5, "output_tokens": 5, "fallback_from": "gemini"}, 3)
    assert fb["outcome"] == "fallback" and fb["token_source"] == "actual"


def test_times_show_each_value_and_median_and_p95_only_after_enough_runs():
    small = ao.times([900, 1200, None, 3000])
    assert small == {"n": 3, "values": [900, 1200, 3000], "median": 1200, "p95": None}
    big = ao.times(range(100, 2100, 100))
    assert big["n"] == ao.P95_MIN and big["p95"] == 1905


def test_over_budget_flags_calls_and_evidence():
    r = {"budget": ao.budget_of("stored_lookup"), "tokens": {"model_calls": 1}, "scope": {"kept_tokens": 10}}
    assert ao.over_budget(r) == ["calls"]  # 저장값 조회인데 모델을 불렀다
    r = {"budget": ao.budget_of("single_question"), "tokens": {"model_calls": 2}, "scope": {"kept_tokens": 3500}}
    assert ao.over_budget(r) == ["calls", "evidence"]
    assert ao.over_budget({"budget": ao.budget_of("general"), "tokens": {"model_calls": 9}, "scope": {"kept_tokens": 99_999}}) == []


# ---------------------------------------------------------------------- ④ 저장 (원문 없음 · 비교 실행만 글)
def test_store_keeps_no_text_unless_it_is_a_compare_run(settings):
    settings.ensure_dirs()
    st = ObserveStore(settings.db_path)
    plain = st.begin(surface="copilot", message="LED1 점등 시간 알려줘", actor=KIM, project_id=P)
    plain.scope(Scope().add("required", "요청", "LED1 점등 시간 알려줘"))
    plain.first()
    plain.text("3초입니다")
    plain.add_calls([{"provider": "gemini", "model": "g", "input_tokens": 300, "output_tokens": 40, "token_source": "actual"}])
    plain.finish("ok", mode="llm")
    keep = st.begin(surface="compare", message="LED1 점등 시간 알려줘", actor=KIM, project_id=P, keep=True, case_label="R03 질문")
    keep.text("3초입니다")
    keep.finish("ok")
    a, b = st.get(plain.id), st.get(keep.id)
    assert a["input_text"] == a["answer_text"] == "" and a["input_chars"] == len("LED1 점등 시간 알려줘")
    assert a["tokens"]["actual"] == 340 and a["first_ms"] is not None and a["total_ms"] >= a["first_ms"]
    assert a["kind_labels"] == ["조회"] and a["status_label"] == "답변" and a["input_fp"] == b["input_fp"]
    assert b["input_text"] == "LED1 점등 시간 알려줘" and b["answer_text"] == "3초입니다" and b["case_label"] == "R03 질문"
    with pytest.raises(ValueError):
        st.judge(a["id"], "아마도", by=KIM)
    assert st.judge(b["id"], "pass", by=KIM, note="값 맞음")["verdict_label"] == "맞음"
    assert st.judge(b["id"], "", by=KIM)["verdict"] == ""  # 판정 취소
    with pytest.raises(ValueError):
        st.begin(surface="slack", message="x")
    st.close()


# ---------------------------------------------------------------------- ⑤ 실제 경로: 코파일럿 · 비교 실행 · 과제 지시
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김시험", role="member", discipline="hw")
    engine.ops.upsert_user(LEE, display_name="이시험", role="member", discipline="fw")
    engine.bb.get_project(P, "합성 과제")
    engine.bb.get_project(Q, "다른 합성 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json() if code == 200 else res


def test_copilot_requests_are_observed_without_text(client):
    r = client.post("/api/copilot/chat", headers=H[KIM], json={"message": "P17 과제 다음 마감 언제야?", "view_context": {"project_id": P},
                                                                "history": [{"role": "user", "content": f"이전 {i}"} for i in range(10)]})
    assert r.status_code == 200 and "observe_id" in r.text
    rid = next(json.loads(ln[6:])["observe_id"] for ln in r.text.splitlines() if ln.startswith("data: ") and "observe_id" in ln)
    row = client.engine.observe.get(rid)
    assert row["surface"] == "copilot" and row["project_id"] == P and row["actor"] == KIM
    assert row["input_text"] == row["answer_text"] == ""                       # 일반 요청은 글을 남기지 않는다
    assert row["tokens"]["model_calls"] >= 1 and row["tokens"]["actual"] > 0 and row["first_ms"] is not None
    b = row["scope"]["buckets"]
    assert b["common"]["parts"][:2] == ["지시문", "현재 화면"] and b["required"]["parts"] == ["요청"] and "DB 사실" in b["related"]["parts"]
    assert "이전 대화 8개" in b["optional"]["parts"] and b["optional"]["tokens"] > 0  # 서버가 마지막 8개만 넘긴다
    assert row["model_path"] and row["status"] == "ok"


def test_copilot_without_a_project_is_observed_but_not_shown_in_any_project(client):
    client.post("/api/copilot/chat", headers=H[KIM], json={"message": "오늘 일정 알려줘"})
    rows = client.engine.observe.recent(project_id="")
    assert rows and rows[0]["route"] == "stored_lookup"
    assert ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[KIM]))["recent"] == []


def test_compare_runs_keep_question_and_answer_side_by_side(client):
    msg = "이거 좀 더 길게 켜고, 보고에도 넣어 줘."
    first = ok(client.post(f"/api/projects/{P}/ai-observe/runs", headers=H[KIM], json={"message": msg, "label": "R03 길게"}))
    second = ok(client.post(f"/api/projects/{P}/ai-observe/runs", headers=H[KIM], json={"message": msg + "  "}))
    assert first["surface"] == "compare" and first["input_text"] == msg and first["answer_text"]
    home = ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[KIM]))
    case = next(c for c in home["cases"] if c["fp"] == first["input_fp"])
    assert case["n"] == 2 and case["label"] == "R03 길게" and [r["attempt"] for r in case["runs"]] == [2, 1]  # 첫 실행과 반복 구분
    assert case["total_ms"]["n"] == 2 and case["total_ms"]["p95"] is None and case["total_ms"]["median"] is not None
    assert case["kind_labels"] == ["변경"] and second["id"] in {r["id"] for r in case["runs"]}
    # 팀원(토큰 권한 없음)은 호출 수 · 시간만 본다. 토큰 수 · 근거 토큰은 보내지 않는다
    run = case["runs"][0]
    assert set(run["tokens"]) == {"model_calls", "cache_hits", "failed_calls"} and "input_tokens" not in run["calls"][0]
    assert "kept_tokens" not in run["scope"] and "tokens" not in run["scope"]["buckets"]["required"]
    assert set(home["summary"]) <= {"judged", "passed", "unjudged", "pass_rate", "model_calls", "cache_hits", "calls_per_result"}
    assert home["access"] == {"tokens": False, "judge": True, "run": True}
    assert "cost_usd" not in json.dumps(home)
    lead = ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[LEAD]))
    lcase = next(c for c in lead["cases"] if c["fp"] == first["input_fp"])
    assert lcase["runs"][0]["tokens"]["actual"] > 0 and lead["access"]["tokens"] and "cost_usd" not in json.dumps(lead)


def test_judging_needs_a_compare_run_in_the_same_project_and_plan_rights(client):
    got = ok(client.post(f"/api/projects/{P}/ai-observe/runs", headers=H[KIM], json={"message": "PA9 핀 기능이 뭐야?"}))
    assert got["route"] == "single_question"
    ok(client.post(f"/api/projects/{Q}/ai-observe/{got['id']}/verdict", headers=H[KIM], json={"verdict": "pass"}), 404)
    ok(client.post(f"/api/projects/{P}/ai-observe/{got['id']}/verdict", headers=H[KIM], json={"verdict": "maybe"}), 400)
    done = ok(client.post(f"/api/projects/{P}/ai-observe/{got['id']}/verdict", headers=H[KIM], json={"verdict": "pass", "note": "핀 맞음"}))
    assert done["verdict"] == "pass" and done["verdict_by"] == KIM
    client.post("/api/copilot/chat", headers=H[KIM], json={"message": "다음 마감 언제야?", "view_context": {"project_id": P}})
    plain = client.engine.observe.recent(project_id=P, actor=KIM)[0]
    ok(client.post(f"/api/projects/{P}/ai-observe/{plain['id']}/verdict", headers=H[KIM], json={"verdict": "pass"}), 400)
    home = ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[LEAD]))
    assert home["summary"]["passed"] == 1 and home["summary"]["per_result"] > 0
    ok(client.post(f"/api/projects/{P}/ai-observe/runs", headers=H[KIM], json={"message": ""}), 400)


def test_other_peoples_plain_requests_hide_who_asked(client):
    client.post("/api/copilot/chat", headers=H[LEE], json={"message": "다음 마감 언제야?", "view_context": {"project_id": P}})
    mine = ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[LEE]))["recent"][0]
    seen = ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[KIM]))["recent"][0]
    assert mine["actor"] == LEE and seen["actor"] == "" and seen["id"] == mine["id"]
    assert ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[LEAD]))["recent"][0]["actor"] == LEE


def test_compare_before_and_after_a_change_uses_only_inputs_on_both_sides(client):
    st = client.engine.observe
    for msg, n_pass in (("A 질문", 1), ("B 질문", 1)):
        r = ok(client.post(f"/api/projects/{P}/ai-observe/runs", headers=H[KIM], json={"message": msg}))
        st.judge(r["id"], "pass" if n_pass else "fail", by=KIM)
    old = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")
    with st._lock, st._db() as conn:  # A 질문의 기준 실행을 하루 전으로 옮긴다(경로 전환 전)
        conn.execute("UPDATE ai_requests SET created_at = ? WHERE input_text = 'A 질문'", (old,))
    r = ok(client.post(f"/api/projects/{P}/ai-observe/runs", headers=H[KIM], json={"message": "A 질문"}))
    st.judge(r["id"], "pass", by=KIM)
    split = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
    ok(client.get(f"/api/projects/{P}/ai-observe/compare", headers=H[KIM], params={"split": split}), 403)  # 토큰 권한 필요
    got = ok(client.get(f"/api/projects/{P}/ai-observe/compare", headers=H[LEAD], params={"split": split}))
    assert got["inputs"] == 1 and got["base"]["passed"] == 1 and got["cand"]["passed"] == 1  # B 는 한쪽에만 있어 빠짐
    assert got["decision"] in ("목표 달성", "목표 미달") and got["saving"] is not None
    ok(client.get(f"/api/projects/{P}/ai-observe/compare", headers=H[LEAD], params={"split": "어제"}), 400)


def test_project_rights_are_checked_on_every_address(client):
    from core.rbac import PermissionStore

    PermissionStore(client.engine.settings.permissions_path).update({"member": {"view_artifacts": False}})
    ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[KIM]), 403)
    ok(client.post(f"/api/projects/{P}/ai-observe/runs", headers=H[KIM], json={"message": "다음 마감 언제야?"}), 403)
    assert ok(client.get(f"/api/projects/{P}/ai-observe", headers=H[LEAD]))["access"]["tokens"]


async def test_project_commands_are_observed_with_router_scope(settings):
    eng = make_engine(settings)
    eng.bb.get_project(P, "합성 과제")
    res = await eng.handle_event(IncomingEvent(event_id="e_obs", project_id=P, thread_id="cli_t1", source="cli",
                                               actor=Actor(id="u1", name="팀장", role="lead"), message="PA9 핀 기능이 뭐야?"))
    row = eng.observe.recent(project_id=P)[0]
    assert row["surface"] == "command" and row["mode"] == res.kind and row["route"] == "single_question"
    assert row["tokens"]["model_calls"] == len([u for u in res.usage if u]) >= 1
    b = row["scope"]["buckets"]
    assert b["required"]["parts"] == ["요청"] and "PoC 헌장" in b["common"]["parts"]
    assert row["input_text"] == row["answer_text"] == "" and "e_obs" not in eng.router.scopes
    await eng.close()


def test_router_prompt_is_unchanged_by_the_scope_record(settings):
    eng = make_engine(settings)
    project = eng.bb.get_project(P, "합성 과제")
    ev = IncomingEvent(event_id="e_same", project_id=P, thread_id="t", source="cli", actor=Actor(id="u", name="팀장", role="lead"),
                       message="LED1 을 5초로", attachments=["a.csv"])
    prompt = eng.router.build_prompt(project, ev)
    assert prompt == "\n\n".join(t for _b, _l, t, _x in eng.router.build_parts(project, ev))
    assert prompt.endswith("<request>\nLED1 을 5초로\n</request>") and "<attachments>\n- a.csv\n</attachments>" in prompt
    assert eng.router.scopes["e_same"]["buckets"]["required"]["parts"] == ["첨부 1건", "요청"]
    asyncio.run(eng.close())
