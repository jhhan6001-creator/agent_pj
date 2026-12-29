"""Platform 4.68.0: 과제 도구 탭 「AI 관측」 (AI-01, ADR 069). 셈은 서버가 하고 화면은 읽는 말로만 바꾼다. 자료는 합성이다."""
from __future__ import annotations

import json

from .screen_code import DASH, needs_node, read, run_screen

FIX = json.loads((DASH / "scripts/shots/fixtures/scenarios/ai-observe.json").read_text(encoding="utf-8"))
LEAD = FIX["routes"][0]["body"]
MEMBER = FIX["member"]
CASE = next(c for c in LEAD["cases"] if c["n"] == 2)
LIB = "lib/aiObserve.ts"


def ui(names: str, expr: str):
    return run_screen({LIB: names}, expr)


def test_the_fixture_is_the_real_server_answer_for_one_input_run_twice():
    assert CASE["label"] == "LED 점등 시간 질문" and [r["attempt"] for r in CASE["runs"]] == [2, 1]
    assert {r["verdict"] for r in CASE["runs"]} == {"pass", "fail"} and CASE["per_result"]["passed"] == 1
    assert CASE["per_result"]["per_result"] == CASE["per_result"]["total"]  # 맞음 1건이므로 결과당 = 두 실행의 합
    assert all(r["answer_text"] for r in CASE["runs"]) and all(r["actor"].endswith("@example.com") for r in LEAD["recent"])
    plain = next(r for r in LEAD["recent"] if r["surface"] == "copilot")
    assert plain["input_text"] == plain["answer_text"] == ""  # 일반 요청은 글이 없다
    assert "total" not in MEMBER["summary"] and not MEMBER["access"]["tokens"] and "cost_usd" not in json.dumps(FIX)


@needs_node
def test_times_tokens_and_per_result_words():
    got = ui("msText, timesText, tokenText, perResultText", f"""(() => [msText(850), msText(1234), msText(65000), msText(null),
      timesText({{ n: 3, values: [900, 1200, 3000], median: 1200, p95: null }}), timesText({{ n: 0, values: [], median: null, p95: null }}),
      tokenText({{ model_calls: 2, cache_hits: 1, failed_calls: 0, actual: 1240, estimated: 300, unavailable_calls: 1 }}),
      tokenText({{ model_calls: 0, cache_hits: 0, failed_calls: 0 }}),
      perResultText({json.dumps(CASE["per_result"])}), perResultText({json.dumps(MEMBER["summary"])}),
      perResultText({{ judged: 1, passed: 0, unjudged: 0, pass_rate: 0, model_calls: 1, cache_hits: 0, calls_per_result: null, per_result: null, missing_rate: 0 }})])()""")
    sp = [g.replace("\u00a0", " ") if isinstance(g, str) else g for g in got]
    assert sp[:4] == ["850 ms", "1.2초", "1분 5초", ""]
    assert sp[4] == "중앙값 1.2초 · 개별 900 ms, 1.2초, 3초" and sp[5] == "기록 없음"
    assert sp[6] == "모델 2회 · 실제 1,240 · 추정 300 토큰 · 사용량 미제공 1회 · 재사용 1회" and sp[7] == "모델 호출 없음"
    assert sp[8].startswith("판정 2건 중 맞음 1건 · 결과당 ") and sp[8].endswith(" 토큰")
    assert sp[9] == "판정 2건 중 맞음 1건 · 판정 전 1건 · 결과당 모델 2회"  # 토큰 권한이 없으면 호출 수만
    assert sp[10] == "판정 1건 중 맞음 0건 · 결과당 토큰 산출 불가"


@needs_node
def test_scope_kind_and_budget_words():
    run = CASE["runs"][0]
    got = ui("scopeText, kindText, overText, statusState, caseTitle, attemptText", f"""(() => {{ const r = {json.dumps(run)};
      return [scopeText(r.scope), kindText(r), kindText({{ kind_labels: [], route_label: '일반 요청' }}),
        overText({{ over: ['calls'], budget: {{ calls: 0, extra: 0, hi: 0 }} }}), overText({{ over: ['calls', 'evidence'], budget: {{ calls: 1, extra: 1, hi: 8000 }} }}),
        overText({{ over: [], budget: {{ calls: null, extra: null }} }}),
        statusState({{ status: 'failed', status_label: '실패', error_label: '응답 시간 초과' }}), statusState({{ status: 'ok', status_label: '답변', error_label: '' }}),
        caseTitle({{ label: '', input_text: '가'.repeat(50) }}), attemptText(1), attemptText(3),
        scopeText({{ buckets: {{}}, dropped: [] }}),
        scopeText({{ buckets: {{ required: {{ label: '필수', parts: ['요청'] }} }}, dropped: [{{ bucket: 'optional', label: '이전 대화', count: 2, reason: 'old_history', reason_label: '오래된 대화' }}] }})]; }})()""")
    assert got[0].startswith("공통 2 (") and "필수 1" in got[0] and "관련" in got[0]
    assert got[1] == "변경 · 일반 요청" and got[2] == "분류 안 됨 · 일반 요청"
    assert got[3] == "저장값 조회인데 모델을 부름"
    assert got[4].replace("\u00a0", " ") == "기본 호출 1회 + 보정 1회 초과 · 근거 목표 8,000 토큰 초과" and got[5] == ""
    assert got[6]["text"] == "실패 · 응답 시간 초과" and got[6]["tone"] == "danger" and got[7].get("shape") is None
    assert got[8].endswith("…") and len(got[8]) == 40 and got[9] == "첫 실행" and got[10] == "3번째"
    assert got[11] == "모델에 보낸 근거 없음" and got[12] == "필수 1 · 뺀 것 이전 대화 2건(오래된 대화)"


def test_the_panel_keeps_text_only_for_compare_runs_and_never_shows_money():
    panel = read("components/AiObservePanel.tsx")
    assert "runAiCompare" in panel and "judgeAiRun" in panel and "aio-answer" in panel
    assert "이 과제를 볼 수 있는 사람에게 보입니다" in panel and "글을 남기지 않습니다" in panel
    assert "cost" not in panel.lower() and "USD" not in panel and "원)" not in panel  # 토큰을 현금으로 바꾸지 않는다
    assert panel.count("btn-primary") <= 2
    ws = read("pages/ProjectWorkspace.tsx")
    assert '{ id: "aio", label: "AI 관측"' in ws and "<AiObservePanel" in ws
    css = read("styles/ai-observe.css")
    assert "border-left" not in css and "border-inline-start" not in css  # 강조 글 앞의 색 막대를 쓰지 않는다
    assert "ws-ai-observe" in (DASH / "scripts/shots/screens.mjs").read_text(encoding="utf-8")
    client = read("api/client.ts")
    assert "aiObserve:" in client and "cost_usd" not in client.split("export type AiTimes")[1].split("async function req")[0]
