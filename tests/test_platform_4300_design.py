"""Platform 4.30.0 (ADR 050): 서버와 화면이 같은 일을 같은 말로 적는다. 화면의 순수 함수는 node 로 직접 돌리고, 자료는 모두 합성이다."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from core import gates
from core.api_server import create_app
from core.blackboard import ProjectBlackboard
from core.daily_assistant import KST
from core.next_actions import bottleneck_reason, day_word, default_greeting, default_speech, due_phrase, urgent_progress
from core.project_dialog import brief_reply
from core.schemas import Actor, Artifact, SummaryCard
from core.urgent_tasks import d_label_for

from .conftest import make_engine
from .screen_code import needs_node, read, run_screen

LEAD, KIM = "lead@example.com", "kim@example.com"
NB = "\u00a0"  # 줄이 바뀌지 않는 칸


def _headers(email: str) -> dict[str, str]:
    return {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": email}


@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한지호", role="lead", discipline="lead", slack_user_id="ULEAD")
    engine.ops.upsert_user(KIM, display_name="김연구", role="member", discipline="hw", slack_user_id="UKIM")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


# ================================================================ 1. 서버 답과 화면이 서로 맞는다
def test_required_fields_are_really_in_the_answers(client):
    """화면은 꼭 있어야 할 칸이 빠진 답을 실패로 넘긴다(api/client.ts 의 load). 그 칸을 서버가 늘 보내는지 진짜 서버로 확인한다."""
    head = _headers(LEAD)
    client.engine.settings.refine_loop = "on"  # 다듬은 이력은 켜져 있을 때만 답한다
    pid = client.post("/api/ideas", headers=head, json={"name": "두피 진단기"}).json()["project_id"]
    client.engine.bb.save_artifact(Artifact(
        artifact_id="art_syn", project_id=pid, artifact_type="hw", status="verified", content_path="x.md",
        author=Actor(id="hw_eng", name="HW Eng", role="ai_agent", is_human=False), author_model="mock:m",
        summary=SummaryCard(headline="합성 회로", key_findings=["합성"])))
    base = client.post(f"/api/projects/{pid}/baselines", headers=head, json={"board": "합성 보드", "board_rev": "A판"}).json()["baseline"]["id"]
    # 펌웨어 만들기는 보드를 먼저 정해야 답한다
    client.put(f"/api/projects/{pid}/fw/boards", headers=head, json={"board": "합성 보드", "mcu_part": "GD32F310C8T6", "bindings": []}).raise_for_status()
    member = client.engine.ops.team_pulse()["members"][0]["key"]
    calls = re.findall(r'\bload<.*?>\(\s*(`[^`]*`|"[^"]*")((?:,\s*"\w+")*)', read("api/client.ts"))
    assert len(calls) >= 55
    skipped = []
    for url, need in calls:
        path = re.sub(r"\$\{testQ\(\)\}", "include_test=true", url.strip('`"')).replace("${enc(projectId)}", pid)
        path = path.replace("${enc(project)}", pid).replace("${enc(artifact)}", "art_syn").replace("${enc(artifactId)}", "art_syn")
        path = path.replace("/members/${enc(key)}", f"/members/{member}").replace("${year}", "2026")
        path = path.replace("/baselines/${enc(id)}", f"/baselines/{base}")
        path = path.replace("?${p}", "").replace("?${p.toString()}", "").replace("${days}", "7").replace("${hours}", "24").replace("${limit}", "20")
        path = re.sub(r"\$\{(sync|includeDone|probe [^}]*)\}", "false", path)
        path = path.replace("?board=${enc(board)}", "?board=%ED%95%A9%EC%84%B1%20%EB%B3%B4%EB%93%9C")
        path = re.sub(r"=\$\{[^}]*\}", "=", path)  # 거르기 값은 비운다
        if "${" in path:
            skipped.append(path)
            continue
        res = client.get(path.replace("status=&", "").replace("status=", "status=open") if "bottlenecks" in path else path, headers=head)
        assert res.status_code == 200, f"{path} {res.status_code} {res.text[:200]}"
        answer, keys = res.json(), re.findall(r"\w+", need)
        if keys:
            missing = [k for k in keys if answer.get(k) is None]
            assert not missing, f"{path}: {missing}"
        else:
            assert isinstance(answer, list), path
    # 문서 조각 · 설계함 한 쌍 · 도면 레이어 역할 · 확정한 계획 판본: 자료를 만들어야 부를 수 있다(각 기능 시험이 본다)
    assert len(skipped) == 4, skipped


@pytest.fixture
def world(client):
    """사람을 기다리는 과제 셋 · 지난 일정 · 오늘 마감 · 병목 둘 · 기한이 지난 긴급업무를 진짜 서버에 넣는다."""
    e, head, today = client.engine, _headers(LEAD), datetime.now(KST).date()
    day = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
    for pid, name, kind in (("pA", "온열 패드", "ppt_approval"), ("pB", "두피 진단기", "stage_input"), ("pC", "초음파 헤드", "escalation")):
        e.bb.save_project(ProjectBlackboard(project_id=pid, project_name=name))
        e.ops.set_project_owner(pid, LEAD, LEAD)
        e._set_gate(pid, {"kind": kind, "stage": "start_stage2", "thread_id": "t"})
    post = lambda url, **body: client.post(url, headers=head, json=body)  # noqa: E731
    for title, n in (("부품 발주", -2), ("시험 의뢰", 0), ("조립 확인", 2)):
        assert post("/api/milestones", project_id="pA", title=title, due_date=day(n), owner_email=LEAD).status_code == 200
    for title, n in (("지그 지연", -1), ("업체 회신", 9)):
        assert post("/api/bottlenecks", project_id="pA", title=title, owner_email=LEAD, expected_resolve_date=day(n),
                    reported_at=day(-5)).status_code == 200
    assert post("/api/urgent-tasks", title="고객사 자료 취합", due_date=day(-1),
                items=[{"title": "성적서", "assignee_email": LEAD}]).status_code == 200
    return lambda path: client.get(path, headers=head).json()


# 화면에 나오면 안 되는 서버 이름표: 「D+2」 「D-Day」 「오늘(D-day)」 「지연 D+2」 와 게이트 종류
RAW = re.compile(r"D\+\d|D-day|ppt_approval|stage_input|escalation|undefined|None", re.I)


# ================================================================ 2. 사람을 기다리는 자리(게이트)
@needs_node
def test_gate_words_are_the_same_on_server_and_screen():
    kinds = [*gates.GATES, "새로운 종류", ""]
    ours = [gates.gate_words(k) for k in kinds]
    screen = run_screen({"lib/gate.ts": "gateAct, gateLead, gateTab, gateText, gateWhat, gateWord"}, f"""{json.dumps(kinds)}.map((k) => (
        {{ what: gateWhat(k), word: gateWord(k), lead: gateLead(k), act: gateAct(k, true), tab: gateTab(k), text: gateText(k) }}))""")
    for mine, theirs in zip(ours, screen):
        assert {k: mine[k] for k in ("what", "word", "lead", "act", "tab")} == {k: theirs[k] for k in ("what", "word", "lead", "act", "tab")}
        assert theirs["text"] == gates.gate_offer("과제", "")["reason"] if mine["what"] == "다음 단계" else theirs["text"].startswith(mine["why"])
    # 승인이 아니라 답을 기다리는 자리는 하나뿐이고, 물은 말이 있다
    assert [k for k, w in zip(kinds, ours) if w["word"] == "답변 대기"] == ["stage_input"]
    assert gates.gate_question({"kind": "stage_input", "stage": "start_stage2"}).startswith("경영진 피드백")
    assert gates.gate_question({"kind": "ppt_approval"}) == ""


@needs_node
def test_desk_briefing_and_offers_never_show_raw_server_labels(world):
    """진짜 서버가 보낸 답을 화면 함수에 그대로 넣는다. 이름표를 새로 적는 곳이 생기면 여기서 걸린다."""
    desk, brief = world("/api/me/morning-desk"), world("/api/me/daily-briefing")
    pending, held = world("/api/pending-actions"), world("/api/bottlenecks?status=open")["items"]
    offers = world("/api/me/next-actions")["items"] + world("/api/copilot/proactive")["items"]
    out = run_screen({
        "lib/deskKinds.ts": "DESK_KIND, briefText, deskState, deskTitle, deskWhy, offerText, offerWord",
        "lib/briefing.ts": "briefLine", "lib/homeSignals.ts": "attentionItems",
    }, f"""((desk, brief, pending, held, offers) => ({{
        kinds: [...desk.focus, ...desk.assistant_brief.items].filter((c) => !DESK_KIND[c.kind]).map((c) => c.kind),
        focus: desk.focus.map((c) => [c.kind, deskTitle(c.title), deskState(c.kind, c.d_label, c.ref.alert, c.ref.gate_kind), deskWhy(c.why)]),
        brief: desk.assistant_brief.items.map((b) => [deskTitle(b.title), deskState(b.kind, "", b.alert, b.gate_kind).label, briefText(b.kind, b.reason)]),
        today: brief.priority_actions.map((a) => briefLine(a, brief.bottlenecks)),
        attention: attentionItems(pending, held, [], true),
        offers: offers.map((o) => [o.badge, ...offerText(o), ...offerWord(o.badge, o.reason)]),
    }}))(...{json.dumps([desk, brief, pending, held, offers], ensure_ascii=False)})""")
    assert out["kinds"] == []  # 서버가 보내는 종류마다 화면의 이름이 있다
    shown = json.dumps(out, ensure_ascii=False)
    assert not RAW.search(shown), RAW.search(shown)
    focus = {t.replace(NB, " "): (s["label"], s["tone"], s["day"], w) for _, t, s, w in out["focus"]}
    assert focus["두피 진단기 · 다음 단계 조건"][:2] == ("답변 대기", "danger")
    assert focus["온열 패드 · 제안 내용"][:2] == ("승인 대기", "danger")
    assert focus["고객사 자료 취합 · 성적서"] == ("긴급업무", "danger", "1일 지남", "")
    today = {b["title"]: b for b in out["today"]}
    assert (today["부품 발주"]["label"], today["부품 발주"]["day"]) == ("2일 지남", "")  # 지난 날이 곧 상태라 한 번만 적는다
    assert today["시험 의뢰"]["label"] == "오늘 마감"
    # 병목은 해소 예정일이 지났을 때만 빨강 ■, 그 밖에는 호박 ▲
    held_rows = {a["reason"].split(" · ")[0]: (a["severity"], a["shape"]) for a in out["attention"] if a["key"].startswith("bn:")}
    assert held_rows == {"지그 지연": ("danger", "stop"), "업체 회신": ("warn", "warn")}
    assert today["지그 지연"]["tone"] == "danger" and today["지그 지연"]["day"] == "5일째"
    # 제안 줄: 상태 이름표는 화면과 맞닿았다는 「지금 작업」 에 가리지 않고, 제목 끝에 되풀이되지도 않는다
    gate_offers = [o for o in out["offers"] if "초음파 헤드" in o[1]]
    assert gate_offers and all(o[0] == "승인 대기" and o[1] == "'초음파 헤드' 지적이 남은 산출물" and o[3:] == ["danger", "stop"] for o in gate_offers)
    assert [o[0] for o in out["offers"] if "중간 취합" in o[1]][-1] == "기한 지남"


def test_standup_draft_reads_like_a_report(world):
    """그대로 옮겨 적는 업무 초안: 과제 이름은 한 번, 지난 날은 화면과 같은 말."""
    lines = world("/api/me/morning-desk")["assistant_brief"]["draft"].split("\n")[1:]
    assert not RAW.search("\n".join(lines)) and "—" not in "".join(lines)
    assert {"- [온열 패드] 부품 발주 (2일 지남)", "- [온열 패드] 시험 의뢰 (오늘 마감)", "- [긴급업무] 고객사 자료 취합 · 성적서 (1일 지남)",
            "- [온열 패드] 지그 지연 (병목 5일째): 해소 예정일이 지났습니다", "- [온열 패드] 제안 내용 승인 대기: 기술 검토가 끝났습니다"} <= set(lines)


# ================================================================ 3. 날과 기한
@needs_node
def test_every_server_day_label_becomes_one_wording(client):
    today = date(2026, 12, 21)
    days = [(today + timedelta(days=n)).isoformat() for n in (-12, -1, 0, 1, 30)]
    labels = [f(d, today)[0] for f in (client.engine.daily._d_label, d_label_for) for d in days]
    want = ["12일 지남", "1일 지남", "오늘 마감", "D-1", "D-30"] * 2
    assert run_screen({"lib/dates.ts": "dayWord"}, f"{json.dumps(labels)}.map((l) => dayWord(l))") == want
    assert [day_word(x) for x in labels] == want  # 서버가 스스로 적는 글(업무 초안)도 같은 말이다
    held = ["병목 D+0", "병목 D+5"]
    assert [day_word(x) for x in held] == ["병목 오늘 생김", "병목 5일째"]
    assert run_screen({"lib/deskKinds.ts": "deskState"}, f"{json.dumps(held)}.map((l) => deskState('bottleneck', l).day)") == ["오늘 생김", "5일째"]
    # 지난 날만 빨강이다. 오늘은 지난 날이 아니다
    late = run_screen({"lib/deskKinds.ts": "overdueLabel"}, f"{json.dumps(labels + ['D+0', '기한 미정', ''])}.map(overdueLabel)")
    assert late == [True, True, False, False, False] * 2 + [False, False, False]


def test_offer_sentences():
    assert [due_phrase(n) for n in (-2, 0, 3)] == ["기한이 2일 지났습니다.", "오늘이 마감입니다.", "마감까지 3일 남았습니다."]
    assert urgent_progress({"delta_days": 0, "total_count": 2, "done_count": 1}) == "오늘이 마감입니다. 담당 항목 2개 가운데 1개가 끝났습니다."
    assert urgent_progress({"delta_days": -1, "total_count": 0}) == "기한이 1일 지났습니다."
    assert bottleneck_reason({"days_open": 5, "overdue": True}) == "5일째 풀리지 않았습니다. 해소 예정일이 지났습니다."
    assert default_greeting("한지호", True, 0) == "한지호님, 지금 권할 일은 없습니다."
    mail = {"title": "업체에 확인 메일 쓰기", "reason": "5일째 풀리지 않았습니다.", "action_kind": "open_mail_draft"}
    assert default_speech(mail, "한지호님") == "한지호님, 5일째 풀리지 않았습니다. 메일 초안을 만들까요?"


# ================================================================ 4. 엔진이 보낸 글을 화면 글로
@needs_node
def test_engine_messages_are_translated():
    msgs = ["🛑 [승인 대기] 제안 내용 기술 검토가 끝났습니다. 결과 PPT를 만들지 승인해 주세요.",
            f"⚠️ [승인 대기] HW Eng 산출물: {gates.GATES['escalation']['why']}. 이대로 다음 단계를 진행할지 정해 주세요.",
            "🔧 [HW Eng] 전류 1.2 A 기준으로 계산 중...", "📝 *프로젝트 개요서 갱신*"]
    out = run_screen({"lib/aiActivity.ts": "stepText, resultLine, resultText"},
                     f"({json.dumps(msgs, ensure_ascii=False)}).map((m) => [stepText(m), resultLine({{ message: m }}), resultText(m)])")
    assert out[0] == ["제안 내용 기술 검토가 끝났습니다. 결과 PPT를 만들지 승인해 주세요."] * 3
    assert out[1][1].startswith("회로 산출물: ") and "HW Eng" not in out[1][0]
    assert out[2][0] == f"전류 1.2{NB}A 기준으로 계산 중"
    assert out[3][1:] == ["프로젝트 개요서 갱신"] * 2
    # 결과 전문은 줄을 지키고 셈 기호(*)는 건드리지 않는다
    assert run_screen({"lib/text.ts": "unslack"}, r"unslack('*요약*\n_기울임_\n열량 = a * b * c, *굵게* 끝')") == "요약\n기울임\n열량 = a * b * c, 굵게 끝"


@needs_node
def test_raw_program_errors_are_kept_apart():
    out = run_screen({"lib/aiActivity.ts": "failText"}, """[
        "모든 제공사 호출 실패 (마지막 오류: RateLimitError: HTTP 429 (retry))", "Connection refused", "❌ [HW Eng] 자료를 읽지 못했습니다", ""].map((m) => failText(m))""")
    assert out == [["모든 제공사 호출 실패", "RateLimitError: HTTP 429 (retry)"], ["", "Connection refused"], ["자료를 읽지 못했습니다", ""], ["", ""]]


@needs_node
def test_brief_answer_splits_into_rows():
    """개요서를 고친 서버의 답(brief_reply)을 화면이 항목 표로 나눈다."""
    after = {"goal": "은사 칫솔 시제품 3대", "total_weeks": 9, "open_questions": ["예산은 얼마입니까?", "시연 날짜는 언제입니까?"]}
    changes = [{"key": "goal", "label": "최종 산출물"}, {"key": "total_weeks", "label": "기간"}]
    fixed, first = brief_reply(after, changes), brief_reply(after, changes, told=False, first=True)
    out = run_screen({"lib/dialogText.ts": "splitBriefAnswer, sentence"},
                     f"[...{json.dumps([fixed, first, '그대로 둘 글'], ensure_ascii=False)}.map((t) => splitBriefAnswer(t, {json.dumps(changes, ensure_ascii=False)})), sentence('이유'), sentence('끝났습니다.')]")
    assert out[0]["rows"] == [{"label": "최종 산출물", "value": "은사 칫솔 시제품 3대"}, {"label": "기간", "value": "9주"}]
    assert out[0]["asks"] == after["open_questions"] and out[0]["more"] == []
    assert out[1]["rows"] == [] and out[1]["lead"] == "개요서를 처음 썼습니다. 고칠 점이 있으면 적어 주세요."
    assert out[2] is None and out[3:] == ["이유.", "끝났습니다."]


@needs_node
def test_numbers_and_units_stay_on_one_line():
    texts = ["표면 41 °C를 넘지 않는다", "두께 2 mm 이상 · 무게 150 g", "10분 · A 등급 3건", "2 Mbps 연결", "3 A4 용지"]
    assert run_screen({"lib/text.ts": "knit"}, f"({json.dumps(texts, ensure_ascii=False)}).map(knit)") == [
        f"표면 41{NB}°C를 넘지 않는다", f"두께 2{NB}mm 이상{NB}· 무게 150{NB}g", f"10분{NB}· A 등급 3건", "2 Mbps 연결", "3 A4 용지"]
