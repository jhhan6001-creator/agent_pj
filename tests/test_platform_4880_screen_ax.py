"""Platform 4.88.0 · Engine 4.27.0 · 화면별 AX · 선택 문단 · 범위 고정 · 선임 연구원(B) 읽기 전용 검토 (RD-AX 5.0 단위 10, ADR 090).

근거: 통합설계안 v1.2 7장 · 27장 · 28장 · 30.1–30.3, 통합개발기준 2.2 · 2.3 · 2.10 · 2.11 · 4장 10행(S01 S02 S04 S08 S10 S16 S17).
자료는 모두 합성이다(가상 과제 P17 · 칫솔 배터리 · 온열 패드 · J2 개구). 모델은 모의 LLM 이며 유료 호출이 없다.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import copilot_roles as roles
from core import copilot_surfaces as surfaces
from core import copilot_target as target
from core import senior_review as sr
from core.api_server import create_app
from core.copilot import PROJECT_TABS, TOOLS, Copilot, CopilotCtx

from .conftest import make_engine

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"
P, Q, S = "p17", "p23", "p_secret"
LEAD, KIM = "lead@example.com", "kim@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM)}
BATTERY = "현재 250mAh, 하루 2분씩 2회 사용, 구동 평균 200mA, 대기 평균 0.50mA, 목표 2주 사용"
S02 = {"capacity_mAh": 250, "proposal_capacity_mAh": 300, "active_mA": 200, "active_min_per_day": 4, "standby_mA": 0.5, "target_days": 14}
J2 = {"opening_w": 10.0, "insert_w": 8.0, "shift_needed": 1.2, "shift_done": 0.8, "tolerance": 0.3, "min_clear": 0.5}


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def sse(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.split("\n\n"):
        lines = block.strip().split("\n")
        if len(lines) >= 2:
            out.append((lines[0][len("event: "):], json.loads(lines[1][len("data: "):])))
    return out


# ====================================================================== ① 화면 정의 단일 목록 (2.3)
def test_one_list_matches_the_project_screen_and_the_copy_on_the_web():
    pw = read("pages/ProjectWorkspace.tsx")
    screen = re.findall(r'\{ id: "(\w+)", label: "([^"]+)"', pw)
    assert [s.id for s in surfaces.PROJECT_SURFACES] == [i for i, _ in screen] and len(screen) == 15  # 4.91.0 검토할 제안, 4.97.0 정밀 검사 추가
    assert [s.label for s in surfaces.PROJECT_SURFACES] == [label for _, label in screen]
    web = re.findall(r'\["(\w+)", "([^"]+)"\]', read("lib/copilotSurfaces.ts"))
    assert web == [(s.id, s.label) for s in surfaces.PROJECT_SURFACES]      # 화면 사본과 서버 원본이 같다
    assert PROJECT_TABS == surfaces.PROJECT_TAB_IDS                           # 코파일럿 이동 도구도 같은 목록
    assert all(f"{t}" in next(x for x in TOOLS if x["name"] == "navigate_to")["description"] for t in PROJECT_TABS)
    gc = read("components/GlobalCopilot.tsx")
    assert "const TAB_LABEL" not in gc and 'from "../lib/copilotSurfaces"' in gc
    for s in surfaces.PROJECT_SURFACES + surfaces.ROUTE_SURFACES:               # 7.2: 먼저 읽을 자료 · 실행 위치가 빈 화면이 없다
        assert s.reads and s.runs_at and s.actions, s.id


def _ctx(**kw) -> CopilotCtx:
    perms = set(kw.pop("perms", []))
    hidden = set(kw.pop("hidden", []))
    base = dict(email=KIM, role="member", can=lambda k: k in perms, visible=lambda pid: pid not in hidden,
                projects=[{"project_id": P, "project_name": "P17 칫솔"}, {"project_id": Q, "project_name": "P23 온열 패드"},
                          {"project_id": S, "project_name": "비밀 과제"}])
    base.update(kw)
    return CopilotCtx(**base)


def test_navigate_opens_all_thirteen_tabs_but_not_the_ones_you_cannot_open(settings):
    cp = Copilot(make_engine(settings))
    nav = lambda ctx, tab: asyncio.run(cp.run_tool(ctx, "navigate_to", {"route": "project", "project_id": P, "tab": tab, "reason": "x"}, {}))  # noqa: E731
    full = _ctx(perms={"view_artifacts"})
    for tab in PROJECT_TABS:                                                   # 예전에는 5개만 열렸다(개선안 1.1)
        assert nav(full, tab).events[0]["data"]["tab"] == tab
    assert nav(_ctx(), "design").events[0]["data"] == {"type": "navigate", "route": "project", "project_id": P, "tab": ""}
    assert nav(_ctx(), "plan").events[0]["data"]["tab"] == "plan"              # 권한이 필요 없는 탭은 그대로
    assert surfaces.open_tabs(lambda k: k == "view_artifacts", idea=True) == ("brief", "plan", "aio", "history")


def test_the_same_go_ahead_question_reads_different_evidence_on_each_screen():
    """S17: 「이대로 진행해도 돼?」 — 주간보고 · 설계함 · 펌웨어 빌드 · 구매 품의마다 근거와 단추가 다르다(개선안 6.1)."""
    checks = [surfaces.go_check("weekly"), surfaces.go_check("project", "design"), surfaces.go_check("project", "fw"),
              surfaces.go_check("project", "buy")]
    assert all(checks)
    assert len({c.button for c in checks}) == 4 and len({tuple(c.evidence) for c in checks}) == 4
    assert [c.button for c in checks] == ["이 두 줄만 비교", "변경안 두 개 비교", "보드판과 HEX 대조", "기존 전송 상태 확인"]
    assert surfaces.go_check("project", "history") is None


# ====================================================================== ② 역할 전환 (27.2, 2.10)
@pytest.mark.parametrize("msg, role, rule", [
    ("지난주에 어디서 멈췄지?", "A", 6),                  # S01 A 복원, 자동 조사 없음
    ("300mAh면 되겠지?", "B", 5),                          # S02
    ("올린 로그 두 개만 비교해 줘", "C", 4),              # S03
    ("오늘 일정 뭐 있어?", "A", 6),                        # S04 과제 화면에서도 일정은 A
    ("오늘 일정 괜찮아?", "A", 6),
    ("요약만 해줘", "A", 2),
    ("이 안의 반례 찾아줘", "B", 2),
    ("이대로 진행해도 돼?", "B", 3),                       # S17
    ("비교표 만들어 줘", "C", 4),
    ("이건 나중에 알아봐야겠네", "A", 6),                 # 메모는 실행 지시가 아니다
    ("애자일 뜻이 뭐야?", "A", 6),                          # S08
    ("왜 대기 전류가 높지?", "B", 5),
])
def test_roles_follow_the_priority_table(msg, role, rule):
    d = roles.decide(msg, route="project", tab="design")
    assert (d.role, d.rule) == (role, rule), d.reason
    assert d.reason and not re.search(r"\d\.\d{2,}|점수|score", d.reason)       # 이유는 근거 문장, 내부 점수 없음


def test_concept_questions_leave_personal_records_out_but_reports_keep_them():
    """S08: 보고서 작성은 개인 맥락을 쓰고, 「애자일 뜻」은 개인 기록을 찾지 않는다."""
    assert roles.decide("애자일 뜻이 뭐야?").personal is False
    assert roles.decide("이번 주 보고서 초안 만들어줘").personal is True


def test_manual_role_is_for_this_request_and_changed_source_goes_to_b_first():
    d = roles.decide("오늘 일정 알려줘", mode="C")
    assert (d.role, d.rule, d.manual) == ("C", 0, True)
    assert roles.decide("오늘 일정 알려줘").role == "A"                          # 다음 요청은 다시 자동
    assert roles.normalize_mode("zzz") == "auto"
    ch = roles.decide("이 문장 다듬어줘", target={"id": "purpose", "changed": True})
    assert (ch.role, ch.rule, ch.hold) == ("B", 1, True)
    assert roles.decide("요약만", stop="denied").hold and roles.decide("x", stop="mismatch").rule == 1
    web = read("components/GlobalCopilot.tsx")
    assert 'if (!keepMode) setAxMode("auto")' in web                           # 화면도 이번 요청 뒤 자동으로 돌아간다


# ====================================================================== ③ 선택 대상 · 고정 (2.2, 2.3, 7.1)
@pytest.fixture
def eng(settings):
    e = make_engine(settings)
    e.bb.get_project(P, "P17 칫솔")
    e.bb.get_project(Q, "P23 온열 패드")
    e.ax.save_brief(P, {"purpose": f"칫솔의 구동 시간을 늘린다. {BATTERY}", "open_questions": ["사용 일수인가, 연속 구동인가?"],
                        "necessity": "충전 주기 불만"})
    e.plans.store.create(P, final_deliverable="시제품", stages=[{"title": "대기 전류 측정", "goal": "장시간 평균 확인"}])
    return e


def test_selected_paragraph_is_read_again_from_the_source(eng):
    ctx = _ctx()
    view = {"route": "project", "project_id": P, "project_tab": "brief",
            "selection": {"kind": "brief", "id": "purpose", "text": "칫솔의 구동 시간을 늘린다.", "project_id": P, "tab": "brief"}}
    r = target.resolve(eng, ctx, view, "이 문단 검토해줘")
    t = r["target"]
    assert t["verified"] and t["label"] == "목적" and "200mA" in t["text"] and not t["changed"] and len(t["rev"]) == 10
    # 고른 뒤 원본이 바뀌면 표시하고 지금 원본으로 답한다
    changed = {**view, "selection": {**view["selection"], "text": "예전 목적 문장"}}
    assert target.resolve(eng, ctx, changed)["target"]["changed"]
    q = target.resolve(eng, ctx, {**view, "selection": {"kind": "brief", "id": "open_questions.0", "text": "사용 일수인가", "tab": "brief"}})
    assert q["target"]["label"] == "팀이 더 정할 것 1" and not q["target"]["changed"]
    gone = target.resolve(eng, ctx, {**view, "selection": {"kind": "brief", "id": "evidence.3", "text": "x", "tab": "brief"}})
    assert gone["target"]["gone"] and gone["target"]["changed"]
    stage = eng.plans.store.get(P)["stages"][0]
    st = target.resolve(eng, ctx, {"route": "project", "project_id": P, "project_tab": "plan",
                                   "selection": {"kind": "plan_stage", "id": stage["stage_id"], "text": "대기 전류 측정", "tab": "plan"}})
    assert st["target"]["verified"] and st["target"]["label"] == "1단계 대기 전류 측정" and "장시간 평균" in st["target"]["text"]


def test_selection_does_not_follow_to_another_tab_unless_pinned_and_hidden_ones_vanish(eng):
    sel = {"kind": "brief", "id": "purpose", "text": "칫솔", "project_id": P, "tab": "brief"}
    moved = target.resolve(eng, _ctx(), {"route": "project", "project_id": P, "project_tab": "plan", "selection": sel})
    assert moved["target"] == {}                                               # 탭을 옮기면 이전 행을 끌고 가지 않는다
    pinned = target.resolve(eng, _ctx(), {"route": "project", "project_id": P, "project_tab": "plan", "selection": sel, "pinned": True,
                                          "here": {"route": "project", "project_id": Q, "tab": "brief"}})
    assert pinned["target"]["label"] == "목적"
    assert pinned["scope_line"] == "현재 P23 온열 패드 화면 · 질문 대상 P17 칫솔"
    hidden = target.resolve(eng, _ctx(hidden={P}), {"route": "project", "project_id": P, "project_tab": "brief", "selection": sel})
    assert hidden["target"] == {} and hidden["project_id"] == ""                # 볼 수 없는 과제의 선택은 내용 없이 버린다
    design = target.resolve(eng, _ctx(), {"route": "project", "project_id": P, "project_tab": "design",
                                          "selection": {"kind": "text", "id": "screen", "text": "J2 개구", "tab": "design"}})
    assert design["target"] == {}                                               # 열람 권한 없는 탭의 선택도 버린다
    other = target.resolve(eng, _ctx(perms={"view_artifacts"}), {"route": "project", "project_id": P, "project_tab": "design",
                                                                 "selection": {"kind": "text", "id": "screen", "text": "J2 개구", "tab": "design"}})
    assert other["target"]["verified"] is False and other["target"]["note"] == "화면에서 고른 글(원본 미확인)"


def test_named_project_and_selection_disagree_so_ask_first(eng):
    view = {"route": "project", "project_id": P, "project_tab": "brief", "selection": {"kind": "brief", "id": "purpose", "text": "칫솔", "tab": "brief"}}
    r = target.resolve(eng, _ctx(), view, "P23 온열 패드 일정은 괜찮아?")
    assert r["stop"] == "mismatch" and len(r["ask"]["options"]) == 2 and "P23 온열 패드" in r["ask"]["question"]
    assert target.resolve(eng, _ctx(hidden={Q}), view, "P23 온열 패드 일정은 괜찮아?")["ask"] is None  # 볼 수 없는 과제 이름은 후보가 아니다


# ====================================================================== ④ 선임 연구원(B) 읽기 전용 검토 (28장, 2.11)
def test_s02_battery_review_gives_the_plan_numbers_and_one_question():
    r = sr.review({"kind": "battery", "inputs": S02, "ranges": {"standby_mA": [0.1, 0.5]}})
    c = r["calc"]
    assert (c["daily_active_mAh"], c["daily_standby_mAh"], c["days_current"], c["days_proposal"]) == (13.33, 11.97, 9.9, 11.9)
    assert c["boundary_standby_mA"] == 0.189 and c["needed_capacity_mAh"] == 354.2 and c["projection"]["days"] == 15.9
    assert r["opinion"].startswith("이 조건이면 300mAh로 바꿔도 계산상 약 11.9일입니다.") and "47%" in r["opinion"]
    assert r["verdict"] == "미달" and r["model_calls"] == 0 and r["read_only"]
    assert r["question"].startswith("대기 평균 전류가 주기적인 깨어남까지 포함한 장시간 평균인가요")
    assert {e["kind"] for e in r["evidence"]} >= {"calc", "user", "assumption"}        # 근거 종류를 구분한다
    assert r["min_check"]["step"] == "기존 자료"                                       # 기존 자료 → 계산 → 재분석 → 새 시험
    assert r["alternative"]["status"] == "가능성 후보 · 달성 미확인"
    assert r["life"]["status"] == "보류" and "구동 평균 전류 정정" in r["life"]["reopen_on"]
    lines = r["text"].split("\n")
    assert len(lines) == 3 and lines[1].startswith("근거:")                             # 의견 한 줄 → 결정적 근거 → 다음 확인 하나
    assert "%" not in lines[0].replace("47%", "")                                      # 근거 없는 확률을 내지 않는다
    assert len(sr.render(r, "이유까지").split("\n")) > 4


def test_question_is_the_variable_whose_range_ends_flip_the_conclusion():
    q = sr.pick_question("battery", S02, {"active_mA": [190, 210], "standby_mA": [0.1, 0.5]})
    assert q["variable"] == "standby_mA" and set(q["ends"].values()) == {"충족", "미달"}
    assert sr.pick_question("battery", S02, {"active_mA": [190, 210]}) is None        # 양 끝이 같은 결론이면 묻지 않는다
    both = sr.pick_question("battery", {**S02, "standby_mA": 0.3}, {"active_mA": [150, 260], "standby_mA": [0.1, 0.6]}, checkable=("active_mA",))
    assert both["variable"] == "active_mA"                                             # 지금 자료로 확인할 수 있는 것부터
    miss = sr.review({"kind": "battery", "inputs": {"capacity_mAh": 250, "active_mA": 200}})
    assert miss["verdict"] == "판정 보류" and miss["calc"] == {} and miss["question"]    # 범위를 모르면 채우지 않는다


def test_s05_self_correction_withdraws_the_first_opinion_when_the_current_is_corrected():
    first = sr.review({"kind": "battery", "inputs": S02, "ranges": {"standby_mA": [0.1, 0.5]}})
    r = sr.revise(first, {"active_mA": 280})
    assert r["status"] == "철회" and r["reviewed"] and r["withdrawn"][0].startswith("앞선 의견을 거둡니다")
    assert r["review"]["recommendation"] == "active_load" and "18.67mAh" in r["review"]["opinion"] and "17.86mAh" in r["review"]["opinion"]
    usable = sr.revise(first, {"usable_capacity_mAh": 200})
    assert any("15.9일" in w and "12.7일" in w for w in usable["withdrawn"])            # 28.3 표 4행: 이전 전망 적용 중단
    price = sr.revise(first, {"unit_price": 3.2})
    assert price["status"] == "유지" and not price["reviewed"]                         # 30.1 대조 ①: 단가만 바뀌면 재검토 없음
    # 28.3 결과 표 1 · 2행
    assert "15.4일" in sr.review({"kind": "battery", "inputs": {**S02, "standby_floor_mA": 0.12}})["opinion"]
    two = sr.review({"kind": "battery", "inputs": {**S02, "standby_floor_mA": 0.25}})
    assert two["recommendation"] == "capacity_and_standby" and "12.9일" in two["opinion"] and "15.5일" in two["opinion"]
    log = sr.review({"kind": "battery", "inputs": S02, "conditions": [{"board": "B03", "point": "배터리"}, {"board": "B03", "point": "레귤레이터"}]})
    assert log["verdict"] == "판정 보류" and log["conditions_differ"] == ["point"]       # 측정 위치가 다르면 원인을 확정하지 않는다


def test_s10_clearance_with_and_without_tolerance():
    r = sr.review({"kind": "clearance", "inputs": J2})
    c = r["calc"]
    assert (c["center_offset_mm"], c["nominal_mm"], c["worst_mm"], c["shortfall_mm"], c["aligned_worst_mm"]) == (0.4, 0.6, 0.3, 0.2, 0.7)
    assert r["verdict"] == "미달" and r["opinion"].startswith("지금 안은 X 방향 여유가 0.20mm 부족합니다.")
    assert r["buttons"] == ["현재와 정렬안 비교", "기구 담당자에게 검토 요청"]
    no_tol = sr.review({"kind": "clearance", "inputs": {k: v for k, v in J2.items() if k != "tolerance"}})
    assert no_tol["verdict"] == "판정 보류" and "0.60mm" in no_tol["opinion"] and "worst_mm" not in no_tol["calc"]
    assert no_tol["question"] == "이 축의 공차 합은 몇 mm인가요?"


def test_s16_runtime_change_marks_only_the_two_hour_sentence():
    first = sr.review({"kind": "runtime", "inputs": {"energy_Wh": 10, "efficiency": 80, "load_W": 4, "target_h": 2}})
    assert first["calc"]["hours"] == 2.0 and first["verdict"] == "충족"
    outs = [{"id": "fw_timer", "depends_on": ["timer_min"]}, {"id": "enclosure", "depends_on": ["size_mm"]},
            {"id": "claim_2h", "depends_on": ["energy_Wh", "efficiency", "load_W"]}]
    r = sr.revise(first, {"load_W": 5}, outputs=outs)
    assert r["review"]["calc"]["hours"] == 1.6 and r["affected"] == ["claim_2h"] and r["kept"] == ["fw_timer", "enclosure"]


def test_chat_text_is_parsed_only_from_what_the_user_wrote():
    r = sr.from_chat("300mAh면 되겠지?", BATTERY)
    assert r and r["inputs"]["capacity_mAh"] == 250 and r["inputs"]["proposal_capacity_mAh"] == 300 and r["calc"]["days_proposal"] == 11.9
    assert sr.from_chat("여유 충분해?", "개구 폭 10.00mm, 삽입 폭 8.00mm, 부품 중심 +1.20mm, 개구 중심 +0.80mm, 공차 합 0.30mm, 최소 여유 0.50mm")["verdict"] == "미달"
    assert sr.from_chat("10Wh 배터리 효율 80%에 부하 5W면 2시간 가?")["calc"]["hours"] == 1.6
    assert sr.from_chat("배터리 괜찮을까?") is None                                   # 수치가 없으면 계산기 질문이 아니다(모델에 B 지시문으로)


# ====================================================================== ⑤ 실제 경로: 코파일럿 대화 · 검토 주소
@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    e = make_engine(settings)
    e.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    e.ops.upsert_user(KIM, display_name="김시험", role="member", discipline="hw")
    e.bb.get_project(P, "P17 칫솔")
    e.bb.get_project(Q, "P23 온열 패드")
    e.bb.get_project(S, "비밀 과제")
    e.ops.set_project_private(S, True)
    e.ax.save_brief(P, {"purpose": f"칫솔의 구동 시간을 늘린다. {BATTERY}"})
    with TestClient(create_app(e)) as c:
        c.engine = e
        yield c


def _chat(client, msg, view, who=KIM):
    r = client.post("/api/copilot/chat", headers=H[who], json={"message": msg, "view_context": view})
    assert r.status_code == 200, r.text[:300]
    return sse(r.text)


def test_s02_in_chat_selected_paragraph_then_b_answers_without_a_model_call(client):
    evs = _chat(client, "300mAh면 되겠지?", {"route": "project", "project_id": P, "project_tab": "brief",
                                             "selection": {"kind": "brief", "id": "purpose", "text": "칫솔의 구동 시간을 늘린다.", "tab": "brief"}})
    kinds = [k for k, _ in evs]
    assert kinds[0] == "status" and kinds[1] == "role" and kinds[-1] == "done"
    role = evs[1][1]
    assert role["role"] == "B" and role["label"] == "선임 연구원" and role["target"]["label"] == "목적" and role["target"]["verified"]
    text = "".join(d["text"] for k, d in evs if k == "delta")
    assert "약 11.9일" in text and "장시간 평균" in text
    done = evs[-1][1]
    assert done["mode"] == "review" and done["tools"] == [] and done["review"]["model_calls"] == 0 and done["review"]["verdict"] == "미달"
    assert [f["label"] for f in done["followups"]] == ["소모량 근거", "기존 로그로 검토", "다른 사용 조건 입력"]
    obs = client.engine.observe.recent(project_id=P)[0]
    assert obs["tokens"]["model_calls"] == 0 and obs["status"] == "ok"                 # 실제로 모델을 부르지 않았다


def test_s04_schedule_question_during_work_is_a_and_keeps_the_pinned_target(client):
    evs = _chat(client, "오늘 일정 뭐 있어?", {"route": "project", "project_id": P, "project_tab": "brief", "pinned": True,
                                              "here": {"route": "project", "project_id": Q, "tab": "plan"}})
    role = next(d for k, d in evs if k == "role")
    assert role["role"] == "A" and role["scope_line"] == "현재 P23 온열 패드 화면 · 질문 대상 P17 칫솔" and role["pinned"]
    assert evs[-1][1]["ax"]["role"] == "A" and evs[-1][1]["mode"] != "review"           # 일반 답 경로(모델) 그대로


def test_mismatch_asks_first_and_hidden_project_selection_is_dropped(client):
    view = {"route": "project", "project_id": P, "project_tab": "brief", "selection": {"kind": "brief", "id": "purpose", "text": "칫솔", "tab": "brief"}}
    evs = _chat(client, "P23 온열 패드 쪽은 괜찮아?", view)
    assert [d["type"] for k, d in evs if k == "client_action"] == ["clarify"] and evs[-1][1]["mode"] == "target"
    hid = _chat(client, "이 문단 요약만 해줘", {**view, "project_id": S})
    role = next(d for k, d in hid if k == "role")
    assert role["target"] == {} and "비밀" not in json.dumps(hid, ensure_ascii=False)


def test_system_prompt_has_screen_role_and_b_contract_but_no_personal_blocks_for_concepts(client):
    cp: Copilot = client.app.state.copilot
    ctx = _ctx(perms={"view_artifacts"})
    view = {"route": "project", "project_id": P, "project_tab": "design"}
    b = cp._system(ctx, {**view, "_ax": cp.screen_ax(ctx, view, "이 구조 타당해?")})
    assert "<screen_ax>" in b and "<senior_review>" in b and "설계함" in b and "공차" in b
    a = cp._system(ctx, {**view, "_ax": cp.screen_ax(ctx, view, "애자일 뜻이 뭐야?")})
    assert "<recent_work>{" not in a and "<user_profile>{" not in a and "<senior_review>" not in a
    assert "<recent_work>{" in cp._system(ctx, view)                                    # 화면 판정이 없는 옛 경로는 그대로
    know = {"team_rules": "<team_rules>팀 규칙</team_rules>", "procedure": "", "my_memory": "<my_memory>내 기억</my_memory>"}
    concept = cp._system(ctx, {**view, "_ax": cp.screen_ax(ctx, view, "애자일 뜻이 뭐야?")}, know)
    assert "<team_rules>팀 규칙" in concept and "<my_memory>내 기억" not in concept     # 개념 질문은 가르친 개인 기억도 뺀다(S08)
    assert "<my_memory>내 기억" in cp._system(ctx, {**view, "_ax": cp.screen_ax(ctx, view, "이번 주 보고서 초안 만들어줘")}, know)


def test_review_address_is_read_only_and_follows_project_visibility(client):
    r = client.post("/api/copilot/review", headers=H[KIM], json={"kind": "battery", "inputs": S02, "project_id": P})
    assert r.status_code == 200 and r.json()["calc"]["days_proposal"] == 11.9 and r.json()["model_calls"] == 0
    rv = client.post("/api/copilot/review", headers=H[KIM], json={"prior": r.json(), "changes": {"active_mA": 280}})
    assert rv.status_code == 200 and rv.json()["status"] == "철회"
    assert client.post("/api/copilot/review", headers=H[KIM], json={"kind": "battery", "inputs": S02, "project_id": S}).status_code == 404
    assert client.post("/api/copilot/review", headers=H[KIM], json={"kind": "자유 질문"}).status_code == 400


# ====================================================================== ⑥ 화면
def test_web_sends_selection_pin_and_mode_and_keeps_no_research_text():
    gc = read("components/GlobalCopilot.tsx")
    assert "selection: picked ?" in gc and "pinned: pin?.scope === at" in gc and "role_mode: mode ===" in gc
    assert 'case "role":' in gc and "ReviewDetails" in gc and "data-copilot-pinned" in gc
    assert "현재 {scopeName(here)} 화면 · 질문 대상 {scopeName(pin.scope)}" in gc
    assert "에 쓰던 질문이 있습니다" in gc                                              # 입력 도중 이동하면 이전 범위에 남긴다
    sel = read("lib/axSelection.ts")
    assert "VIEW_CHANGE_EVENT" in sel and "reportSelection(null)" in sel               # 탭을 옮기면 지운다
    assert not re.search(r"(?:local|session)Storage", sel)                             # 고른 글을 저장하지 않는다
    assert "useSelectionCapture(projectId, sub)" in read("pages/ProjectWorkspace.tsx")
    ws = read("components/Workspace.tsx")
    for key in ("brief:purpose", "brief:necessity", "brief:open_questions.", "brief:evidence.", "brief:track_reason"):
        assert key in ws, key
    bar = read("components/CopilotAxBar.tsx")
    assert "AX · {ax.label}" in bar and "aria-pressed={pinned}" in bar and "이번 요청의 역할" in bar
