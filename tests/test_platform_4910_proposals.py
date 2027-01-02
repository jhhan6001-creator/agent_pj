"""Platform 4.91.0: 기존 과제의 반영 위치 · 승인 · 결과 회신 (RD-AX 5.0 작업 단위 08, ADR 093).

자료는 모두 합성이다. P17 · 보드 이름 · 좌표 · 사람 이름은 시험용 값이다.
완료 기준(v1.2 16장 08행): 인용 가능한 변경 이력이 원래 방으로 회신된다.
"""
from __future__ import annotations

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from core import change_log
from core.api_server import create_app
from core.baselines import BaselineStore
from core.db_utils import connect
from core.engineering_graph import EngineeringGraphStore
from core.proposals import ProposalError, ProposalStore, signal_of

from .conftest import make_engine

P, P2, BOARD, BOARD2 = "p17", "p18", "P17 제어 보드", "P17 표시 보드"
A, B, C = "acct_a", "acct_b", "acct_c"
ALL = lambda need: True  # noqa: E731
MEMBER = lambda need: need == "edit_project_plans"  # noqa: E731


def _fill(bs: BaselineStore, pid: str, board: str, items: dict) -> dict:
    b = bs.open(pid, board, "B판", "kim@example.com")
    for key, (kind, title, fields) in items.items():
        bs.put_item(pid, b["id"], key, {"kind": kind, "title": title, "fields": fields}, "kim@example.com")
    return bs.get(pid, b["id"])


@pytest.fixture
def env(tmp_path):
    db = tmp_path / "p.db"
    bs = BaselineStore(db, EngineeringGraphStore(db))
    b = _fill(bs, P, BOARD, {"J2": ("part", "J2 커넥터", {"x_mm": "20.00", "y_mm": "4.0", "unit_price": "1200"}),
                             "H02": ("mech", "케이스 개구 H02", {"dimension": "9.0 x 4.5 mm"})})
    origins: dict = {}
    st = ProposalStore(db, baselines=bs, origin_of=lambda owner, number: origins.get((owner, number)))
    return {"db": db, "bs": bs, "b": b, "st": st, "origins": origins}


def j2_snapshot(after: str = "21.20", field: str = "x_mm") -> dict:
    return {"id": "snap_1", "title": "J2와 케이스 개구 중심을 다시 맞추기", "current": "J2 중심이 기존 개구에서 +1.20 mm 벗어남",
            "proposed": "개구 중심을 같은 방향으로 1.20 mm 옮긴 안을 비교", "basis": "표시한 영역 1장(가상)",
            "changes": [{"field": field, "after": after, "before": "999"}]}  # 화면이 보낸 이전 값은 믿지 않는다


def receive_j2(env, owner=A, **kw) -> dict:
    b = env["b"]
    return env["st"].receive(P, owner, "김연구", kw.pop("snap", j2_snapshot()),
                             {"kind": "baseline_item", "baseline_id": b["id"], "item_key": "J2"}, **kw)


def step(env, p, action, who=B, can=ALL, **kw) -> dict:
    cur = env["st"].get(P, p["id"])
    return env["st"].act(P, p["id"], action, actor=who, actor_name="이검토", can=can, decision_no=cur["decision_no"],
                         project_name="P17 합성 과제", **kw)


def returns(env, owner=A, visible=True, **kw):
    return env["st"].returns(owner, can_view=lambda pid: visible, **kw)


# ================================================================ 접수 · 중복
def test_same_request_gives_first_result_and_different_body_is_refused(env):
    p1 = receive_j2(env, request_id="rq_prp_000001", body_hash="h1")
    p2 = receive_j2(env, request_id="rq_prp_000001", body_hash="h1")
    assert p2["repeated"] and p2["id"] == p1["id"] and p1["number"] == "PRP-1"
    with pytest.raises(ProposalError) as e:
        receive_j2(env, request_id="rq_prp_000001", body_hash="h2")
    assert e.value.status == 409 and e.value.code == "request_id_reused"
    assert len(env["st"].list(P)) == 1
    # 이전 값은 서버가 기준판에서 다시 읽는다
    assert p1["changes"] == [{"field": "x_mm", "label": "X 좌표", "unit": "mm", "before": "20", "after": "21.2"}]
    assert p1["base"]["version"] == env["b"]["version"] and p1["status"] == "received"
    assert "proposer" not in p1 and all("account" not in c for c in p1["contributors"])  # 계정 번호는 내보내지 않는다


# ================================================================ 반영 위치 후보(5.3)
def test_placements_pick_exact_item_in_one_version_and_show_checkable_reasons(env):
    got = env["st"].placements(P, "J2가 1.2mm 옮겨짐")
    assert got["auto"] == 0 and got["ask"] == ""
    first = got["candidates"][0]
    assert first["target"]["item_key"] == "J2" and first["target"]["state"] == "draft"
    assert any("참조명 J2 일치" in w for w in first["why"]) and any("x_mm=20" in w for w in first["why"])
    assert not any("%" in w for c in got["candidates"] for w in c["why"])  # 검증되지 않은 확률 수치를 쓰지 않는다
    assert first["not"] == "승인판 편집이나 합격 선언"


def test_same_reference_on_two_boards_asks_board_first(env):
    _fill(env["bs"], P, BOARD2, {"J2": ("part", "J2 표시 커넥터", {"x_mm": "5"})})
    got = env["st"].placements(P, "J2 위치가 바뀜")
    assert got["ask"] == "board" and got["auto"] is None and len(got["candidates"]) == 2
    one = env["st"].placements(P, "J2 위치가 바뀜", board=BOARD2)
    assert one["auto"] == 0 and one["candidates"][0]["target"]["board"] == BOARD2


def test_sentence_only_match_does_not_auto_select_and_nothing_goes_to_inbox(env):
    got = env["st"].placements(P, "기존 가설이 너무 넓음")
    assert got["auto"] is None and got["candidates"][0]["target"]["kind"] == "overview"
    nothing = env["st"].placements(P, "회의실 의자가 불편함")
    assert nothing["auto"] is None and nothing["candidates"][0]["target"]["kind"] == "inbox"
    many = env["st"].placements(P, "J2 시험 일정 하루 더, 센서 대체품, 견적 비용")
    assert len(many["candidates"]) == 3  # 최대 3개


def test_other_project_items_are_not_searched(env):
    _fill(env["bs"], P2, "다른 과제 보드", {"U7": ("part", "U7", {"x_mm": "1"})})
    got = env["st"].placements(P, "U7 교체")
    assert all(c["target"].get("item_key") != "U7" for c in got["candidates"])


# ================================================================ 한 건 완주: 접수 → 검토 → 채택 → 반영(변경 번호) → 검증
def test_full_path_returns_citeable_change_to_original_room(env):
    p = receive_j2(env)
    env["origins"][(A, p["id"])] = {"room_id": "room_r8", "turn_id": "turn_m12"}
    p = step(env, p, "take", can=MEMBER)
    with pytest.raises(ProposalError) as e:  # 팀원은 채택하지 못한다
        step(env, p, "adopt", can=MEMBER)
    assert e.value.status == 403
    p = step(env, p, "adopt", reason="측면 여유 확인 뒤 반영")
    assert p["status"] == "adopted" and p["change"] == {}
    v0 = env["bs"].get(P, env["b"]["id"])["version"]
    p = step(env, p, "apply", value_mode="write", can=MEMBER)
    cid = p["change"]["change_id"]
    assert p["status"] == "applied" and cid > 0
    assert env["bs"].items(env["b"]["id"])["J2"]["fields"]["x_mm"] == "21.2"
    assert env["bs"].items(env["b"]["id"])["J2"]["fields"]["unit_price"] == "1200"  # 다른 칸은 그대로
    assert env["bs"].get(P, env["b"]["id"])["version"] == v0 + 1
    with closing(connect(env["db"])) as conn:
        row = conn.execute("SELECT entity, verb FROM change_log WHERE id=?", (cid,)).fetchone()
    assert tuple(row) == ("baseline", "기준 항목 수정")  # 실제 값이 바뀐 기준판 변경이다
    p = step(env, p, "verify", checks=[{"label": "J2 측면 여유", "result": "0.62 mm ≥ 0.50 mm 통과(가상)"}])
    assert p["status"] == "verified" and p["checks"][0]["by"] == "이검토"
    # 원래 방(room_r8)으로 회신: 접수 · 결정 · 생성 · 사용 · 검증
    cards = returns(env, room_id="room_r8")
    assert len(cards) == 1
    stages = [r["stage"] for r in cards[0]["returns"]]
    assert stages == ["received", "decision", "created", "used", "verified"]
    used = cards[0]["returns"][3]
    assert f"변경 #{cid}" in used["cite"] and f"v{v0}→v{v0 + 1}" in used["cite"] and "X 좌표 20→21.2mm" in used["cite"]
    assert used["cite"].startswith("P17 합성 과제 · PRP-1 · 반영") and "이검토" in used["cite"]
    assert "검증은 아직" in used["text"] and "채택되었습니다. 아직 반영 · 검증 전" in cards[0]["returns"][2]["text"]
    assert returns(env, room_id="room_other") == []  # 다른 방에는 섞이지 않는다
    assert returns(env, owner=C) == []  # 다른 사람의 회신함은 비어 있다


def test_apply_rechecks_value_just_before_writing_and_keeps_both(env):
    p = step(env, step(env, receive_j2(env), "take"), "adopt")
    it = env["bs"].items(env["b"]["id"])["J2"]
    b2 = env["bs"].get(P, env["b"]["id"])
    env["bs"].put_item(P, b2["id"], "J2", {"kind": "part", "title": it["title"], "fields": {**it["fields"], "x_mm": "20.80"}}, "lee@example.com")
    with pytest.raises(ProposalError) as e:
        step(env, p, "apply", value_mode="write")
    d = e.value.detail()
    assert e.value.status == 409 and d["code"] == "edit_conflict"
    assert d["conflicts"][0] | {} == {**d["conflicts"][0], "base": "20", "current": "20.8", "mine": "21.2"}
    assert env["bs"].items(env["b"]["id"])["J2"]["fields"]["x_mm"] == "20.8"  # 먼저 저장된 값 유지
    again = env["st"].get(P, p["id"])
    assert again["status"] == "adopted" and again["proposed_text"] and again["decision_no"] == p["decision_no"]  # 제안도 그대로


def test_unrelated_field_change_does_not_block_apply(env):
    p = step(env, step(env, receive_j2(env), "take"), "adopt")
    it = env["bs"].items(env["b"]["id"])["J2"]
    env["bs"].put_item(P, env["b"]["id"], "J2", {"kind": "part", "title": it["title"], "fields": {**it["fields"], "unit_price": "1300"}}, "lee@example.com")
    p = step(env, p, "apply", value_mode="write")
    f = env["bs"].items(env["b"]["id"])["J2"]["fields"]
    assert p["status"] == "applied" and f["x_mm"] == "21.2" and f["unit_price"] == "1300"


def test_approved_baseline_is_never_written(env):
    p = step(env, step(env, receive_j2(env), "take"), "adopt")
    b = env["bs"].get(P, env["b"]["id"])
    env["bs"].set_relations(P, b["id"], {k: None for k in env["bs"].items(b["id"])}, "kim@example.com")
    b = env["bs"].get(P, b["id"])
    env["bs"].approve(P, b["id"], env["bs"].review(b)["fingerprint"], "lead@example.com", "lead")
    with pytest.raises(ProposalError) as e:
        step(env, p, "apply", value_mode="write")
    assert e.value.code == "target_sealed" and env["st"].get(P, p["id"])["status"] == "adopted"


def test_already_same_value_needs_the_change_number(env):
    p = step(env, step(env, receive_j2(env), "take"), "adopt")
    it = env["bs"].items(env["b"]["id"])["J2"]
    out = env["bs"].put_item(P, env["b"]["id"], "J2", {"kind": "part", "title": it["title"], "fields": {**it["fields"], "x_mm": "21.2"}}, "lee@example.com")
    with pytest.raises(ProposalError) as e:
        step(env, p, "apply", value_mode="write")
    assert e.value.code == "already_same"
    p = step(env, p, "apply", change_id=out["change_id"])
    assert p["status"] == "applied" and p["change"]["mode"] == "link"


# ================================================================ 원래 도구에서 고친 변경 번호 붙이기
def test_link_needs_a_real_change_after_adoption_in_this_project(env):
    before = env["bs"].put_item(P, env["b"]["id"], "H02", {"kind": "mech", "title": "케이스 개구 H02", "fields": {"dimension": "9.2 x 4.5 mm"}},
                                "kim@example.com")["change_id"]
    p = env["st"].receive(P, A, "김연구", {"title": "일정 하루 더", "proposed": "조립 시험을 하루 늘림"}, {"kind": "plan", "label": "과제 계획"})
    p = step(env, step(env, p, "take"), "adopt")
    for bad, code in ((None, "change_required"), (before, "change_too_old"), (999999, "change_not_found")):
        with pytest.raises(ProposalError) as e:
            step(env, p, "apply", change_id=bad)
        assert e.value.code == code
    with pytest.raises(ProposalError) as e:
        step(env, p, "apply", value_mode="write")
    assert e.value.code == "no_writer"  # 전용 수정 기능이 없는 대상
    with closing(connect(env["db"])) as conn, conn:
        own = conn.execute("SELECT MAX(id) FROM change_log WHERE entity='proposal'").fetchone()[0]
        other = change_log.write(conn, entity="plan", project_id=P2, title="다른 과제 일정", action="update")
    for bad, code in ((own, "change_not_real"), (other, "change_not_found")):
        with pytest.raises(ProposalError) as e:
            step(env, p, "apply", change_id=bad)
        assert e.value.code == code
    with closing(connect(env["db"])) as conn, conn:
        real = change_log.write(conn, entity="plan", project_id=P, title="조립 시험 일정 +1일", action="update", verb="계획 수정")
    assert real in [c["change_id"] for c in env["st"].change_candidates(P, env["st"].get(P, p["id"])["adopted_mark"])]
    p = step(env, p, "apply", change_id=real)
    assert p["status"] == "applied" and p["change"]["change_id"] == real
    q = step(env, step(env, env["st"].receive(P, B, "박연구", {"title": "같은 근거", "proposed": "x"}), "take"), "adopt", who=C)
    with pytest.raises(ProposalError) as e:
        step(env, q, "apply", change_id=real)
    assert e.value.status == 409 and e.value.code == "change_used"
    assert real not in [c["change_id"] for c in env["st"].change_candidates(P, 0)]


# ================================================================ 늦은 단추 · 보완 · 보류 · 반려 · 철회
def test_late_second_click_gets_who_when_and_current_state(env):
    p = step(env, receive_j2(env), "take")
    n = env["st"].get(P, p["id"])["decision_no"]
    env["st"].act(P, p["id"], "adopt", actor=B, actor_name="이검토", can=ALL, decision_no=n)
    with pytest.raises(ProposalError) as e:
        env["st"].act(P, p["id"], "reject", actor=C, actor_name="박팀장", can=ALL, decision_no=n, reason="늦게 누름")
    d = e.value.detail()
    assert e.value.status == 409 and d["code"] == "stale_decision" and d["status"] == "adopted" and d["by"] == "이검토"
    with pytest.raises(ProposalError) as e:
        env["st"].act(P, p["id"], "adopt", actor=B, actor_name="이검토", can=ALL, decision_no=None)
    assert e.value.code == "decision_required"


def test_needs_info_keeps_previous_copies_and_only_proposer_resubmits(env):
    p = step(env, receive_j2(env), "take")
    with pytest.raises(ProposalError):
        step(env, p, "ask")  # 질문 없이 보완 요청은 안 된다
    p = step(env, p, "ask", reason="측면 여유 0.50 mm 기준의 근거 도면이 필요합니다")
    with pytest.raises(ProposalError) as e:
        step(env, p, "resubmit", who=B, copy={"proposed": "남이 고침"})
    assert e.value.status == 403
    p = step(env, p, "resubmit", who=A, copy={"proposed": "개구 중심을 1.20 mm 옮긴 안(도면 첨부, 가상)", "basis": "도면 1장"})
    assert p["status"] == "reviewing" and [c["n"] for c in p["copies"]] == [1, 2] and p["copies"][0]["text"].startswith("개구 중심을 같은")
    assert p["copies"][1]["answers"].startswith("측면 여유") and p["question"] == ""
    r = returns(env)[0]["returns"]
    assert [x["status"] for x in r] == ["received", "reviewing", "needs_info", "reviewing"]
    assert "보완 요청: 측면 여유" in r[2]["text"]


def test_hold_and_reject_need_reasons_and_return_them(env):
    p = step(env, receive_j2(env), "take")
    with pytest.raises(ProposalError) as e:
        step(env, p, "hold", reason="시료 입고 뒤")
    assert e.value.code == "recheck_required"
    p = step(env, p, "hold", reason="이번엔 말고 금요일에 다시", recheck="시료 입고 후 금요일")
    assert p["status"] == "held" and p["recheck"] == "시료 입고 후 금요일"
    assert p["events"][-1]["signal"] == "timing"  # 시점 조정이지 영구 제외가 아니다
    p = step(env, p, "reopen")
    with pytest.raises(ProposalError) as e:
        step(env, p, "reject")
    assert e.value.code == "reason_required"
    p = step(env, p, "reject", reason="B판에서는 개구를 옮길 수 없음(가상)")
    last = returns(env)[0]["returns"][-1]
    assert last["status"] == "rejected" and "B판에서는 개구를" in last["text"] and "사유" in last["cite"]


def test_withdraw_is_proposer_only_and_not_echoed_back(env):
    p = receive_j2(env)
    with pytest.raises(ProposalError):
        step(env, p, "withdraw", who=B)
    p = step(env, p, "withdraw", who=A)
    assert p["status"] == "withdrawn"
    assert [x["status"] for x in returns(env)[0]["returns"]] == ["received"]


# ================================================================ 일부 채택 · 합치기 · 정정
def test_partial_adoption_applies_only_adopted_fields_and_is_a_partial_signal(env):
    snap = j2_snapshot()
    snap["changes"].append({"field": "y_mm", "after": "4.5"})
    p = step(env, receive_j2(env, snap=snap), "take")
    p = step(env, p, "adopt", parts=["x_mm"])
    assert p["adopted"] == ["x_mm"] and p["events"][-1]["signal"] == "partial_use"
    assert "변경 1/2칸" in returns(env)[0]["returns"][-1]["text"]
    step(env, p, "apply", value_mode="write")
    f = env["bs"].items(env["b"]["id"])["J2"]["fields"]
    assert f["x_mm"] == "21.2" and f["y_mm"] == "4"


def test_merge_keeps_original_contributor_and_sends_later_results(env):
    main = step(env, receive_j2(env), "take")
    dup = env["st"].receive(P, C, "박연구", {"title": "J2 개구 정렬(중복)", "proposed": "개구를 옮기자"},
                            {"kind": "baseline_item", "baseline_id": env["b"]["id"], "item_key": "J2"})
    dup = step(env, dup, "merge", into=main["number"])
    assert dup["status"] == "merged" and dup["merged_into"] == "PRP-1"
    main = env["st"].get(P, main["id"])
    assert [c["name"] for c in main["contributors"]] == ["김연구", "박연구"]
    step(env, main, "adopt")
    assert next(c for c in returns(env, owner=C) if c["number"] == "PRP-1")["returns"][-1]["status"] == "adopted"  # 합친 뒤의 결과도 원래 기여자에게


def test_correction_after_apply_is_its_own_stage(env):
    p = step(env, step(env, receive_j2(env), "take"), "adopt")
    p = step(env, p, "apply", value_mode="write")
    it = env["bs"].items(env["b"]["id"])["J2"]
    fix = env["bs"].put_item(P, env["b"]["id"], "J2", {"kind": "part", "title": it["title"], "fields": {**it["fields"], "x_mm": "21.10"}},
                             "lee@example.com")["change_id"]
    p = step(env, p, "correct", change_id=fix, reason="실측 뒤 0.10 mm 조정(가상)")
    assert p["status"] == "applied" and p["change"]["change_id"] == fix and p["events"][-1]["signal"] == "recheck_needed"
    last = returns(env)[0]["returns"][-1]
    assert last["stage"] == "corrected" and "정정" in last["cite"] and f"변경 #{fix}" in last["cite"]


# ================================================================ 회신 범위 · 학습 신호
def test_lost_project_access_hides_details_but_keeps_conclusion(env):
    p = step(env, step(env, receive_j2(env), "take"), "adopt")
    step(env, p, "apply", value_mode="write")
    card = returns(env, visible=False)[0]
    assert card["title"] == "" and card["project_id"] == "" and card["visible"] is False
    assert all(r["cite"] == "" and "변경 #" not in r["text"] for r in card["returns"])
    assert card["returns"][-1]["text"] == "반영"
    assert env["st"].mark_read(A, p["id"]) == 4 and returns(env, unread_only=True) == []


def test_learning_signals_keep_no_body_and_attempt_is_not_completion(env):
    p = step(env, step(env, receive_j2(env), "take"), "adopt")
    step(env, p, "apply", value_mode="write")
    s = env["st"].signals(P)
    assert s["counts"] == {"attempt": 1, "direction_agreed": 1, "valid_in_version": 1}
    assert s["meaning"]["attempt"]["not"] == "완료 판정" and s["meaning"]["valid_in_version"]["not"] == "조건이 달라도 재사용"
    flat = str(s["events"])
    assert "개구" not in flat and "J2" not in flat  # 본문 · 대상 문장은 남기지 않는다
    assert s["completion"] == {"decided": 1, "returned": 1}
    assert signal_of("hold", reason="다음 주에")["signal"] == "timing" and signal_of("take")["signal"] == ""


def test_change_log_shows_proposal_decisions(env):
    p = step(env, receive_j2(env), "take")
    with closing(connect(env["db"])) as conn:
        rows = conn.execute("SELECT verb, title FROM change_log WHERE entity='proposal' ORDER BY id").fetchall()
    assert [r[0] for r in rows] == ["제안 접수", "검토 맡기"] and rows[0][1].startswith("PRP-1 ")
    assert p["events"][0]["action_label"] == "접수"


# ================================================================ 주소
LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, LEE)}


@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김연구", role="member", discipline="hw")
    engine.ops.upsert_user(LEE, display_name="이연구", role="member", discipline="me")
    engine.bb.get_project(P, "P17 합성 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


def test_api_flow_team_sees_no_personal_room_and_proposer_gets_returns(client):
    e = client.engine
    b = _fill(e.baselines, P, BOARD, {"J2": ("part", "J2 커넥터", {"x_mm": "20.00"})})
    U = f"/api/projects/{P}/proposals"
    places = ok(client.post(f"{U}/placements", headers=H[KIM], json={"text": "J2가 1.2mm 옮겨짐"}))
    tgt = places["candidates"][places["auto"]]["target"]
    body = {"title": "J2 개구 정렬", "proposed": "개구 중심 +1.20 mm", "target": tgt, "changes": [{"field": "x_mm", "after": "21.20"}]}
    p = ok(client.post(U, headers={**H[KIM], "X-Request-Id": "rq_prp_api_0001"}, json=body))
    again = ok(client.post(U, headers={**H[KIM], "X-Request-Id": "rq_prp_api_0001"}, json=body))
    assert again["id"] == p["id"] and p["mine"] is True
    assert client.post(U, headers={**H[KIM], "X-Request-Id": "rq_prp_api_0001"}, json={**body, "title": "다름"}).status_code == 409
    listed = ok(client.get(U, headers=H[LEE]))
    assert [x["number"] for x in listed["proposals"]] == ["PRP-1"] and listed["proposals"][0]["mine"] is False
    text = str(listed)
    assert "room" not in text and "acct_" not in text  # 팀 화면에는 개인방 번호 · 계정 번호가 없다
    assert {a["action"] for a in listed["proposals"][0]["actions"]} == {"take", "hold", "merge"}  # 팀원: 채택 · 반려 없음
    A_ = f"{U}/{p['id']}/actions"
    p = ok(client.post(A_, headers=H[LEE], json={"action": "take", "decision_no": p["decision_no"]}))
    assert client.post(A_, headers=H[LEE], json={"action": "adopt", "decision_no": p["decision_no"]}).status_code == 403
    late = client.post(A_, headers=H[LEE], json={"action": "take", "decision_no": 1})
    assert late.status_code == 409 and late.json()["detail"]["code"] == "stale_decision"
    p = ok(client.post(A_, headers=H[LEAD], json={"action": "adopt", "decision_no": p["decision_no"]}))
    p = ok(client.post(A_, headers=H[LEE], json={"action": "apply", "mode": "write", "decision_no": p["decision_no"]}))
    assert p["status"] == "applied" and e.baselines.items(b["id"])["J2"]["fields"]["x_mm"] == "21.2"
    cid = p["change"]["change_id"]
    # 변경 이력 화면에서도 같은 번호가 보인다
    log = ok(client.get("/api/changes", headers=H[LEAD], params={"project_id": P}))["items"]
    assert any(r["id"] == cid and r["entity"] == "baseline" for r in log) and any(r["entity"] == "proposal" for r in log)
    mine = ok(client.get("/api/me/proposals", headers=H[KIM]))["proposals"]
    assert mine[0]["number"] == "PRP-1" and f"변경 #{cid}" in mine[0]["returns"][-1]["cite"]
    assert ok(client.get("/api/me/proposals", headers=H[LEE]))["proposals"] == []  # 검토자에게는 제안자 회신함이 없다
    assert ok(client.post(f"/api/me/proposals/{p['id']}/read", headers=H[KIM]))["read"] >= 1
    assert client.get("/api/me/rooms/room_nobody/proposals", headers=H[KIM]).status_code == 404


def test_api_private_project_and_other_project_are_closed(client):
    ok(client.put(f"/api/admin/projects/{P}/private", headers=H[LEAD], json={"is_private": True}))
    assert client.get(f"/api/projects/{P}/proposals", headers=H[KIM]).status_code == 403
    assert client.post(f"/api/projects/{P}/proposals/placements", headers=H[KIM], json={"text": "J2"}).status_code == 403


def test_receive_in_caller_transaction_commits_or_rolls_back_together(env):
    """단위 07 의 보내기가 공유 사본 · 전달 기록과 한 거래로 제안을 접수한다. 실패하면 제안도 남지 않는다."""
    with closing(connect(env["db"])) as conn:
        conn.execute("BEGIN IMMEDIATE")
        before = conn.row_factory
        p = env["st"].receive_in(conn, P, A, "김연구", {"title": "한 거래", "proposed": "함께 확정"}, None)
        assert p["number"] == "PRP-1" and conn.row_factory is before  # 부르는 쪽 연결 설정은 그대로
        conn.rollback()
    assert env["st"].list(P, status="") == [] and returns(env) == []
    with closing(connect(env["db"])) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        env["st"].receive_in(conn, P, A, "김연구", {"title": "한 거래", "proposed": "함께 확정"}, None)
    assert [x["number"] for x in env["st"].list(P, status="")] == ["PRP-1"]
