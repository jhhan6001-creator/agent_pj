"""Platform 4.86.0: 동시 수정과 영향 경고 (RD-AX 5.0 작업 단위 09, ADR 086).

헌장 · 기획 문단 · 기준판 작업안에서 두 사람이 연달아 고칠 때
- 다른 칸(문단 · 항목)은 합쳐지고, 같은 칸은 처음 값 · 현재 팀 값 · 내 입력 세 값으로 돌아오며, 먼저 저장된 값은 유지된다.
- 저장하지 못한 내 입력은 본인만 보는 개인 초안으로 서버에 남는다(팀장 · 다른 팀원은 볼 수 없다).
- 편집 시작 값이 없는 옛 요청은 다른 사람이 새 규칙으로 저장한 칸을 덮지 못한다.
- 영향 재검사는 판단이 읽은 칸과 바뀐 칸의 교집합만 다시 본다(S05 · S09 · S16).

자료는 모두 합성이다. 이름 · 좌표 · 단가는 시험용 값이다.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from core import edit_conflict as ec
from core.api_server import create_app
from core.baselines import BaselineEditConflict, BaselineStore
from core.plan_architect import PlanEditConflict, PlanStore, _Stale

from .conftest import make_engine

P, BOARD = "p17", "P17 제어 보드"
LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, LEE)}


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:400]}"
    return res.json()


# ================================================================ 순수 규칙
def test_same_value_ignores_number_and_space_notation():
    assert ec.same_value("3.0", "3") and ec.same_value(3, "3.00") and ec.same_value("1,200", 1200)
    assert ec.same_value(" 목표  문장 ", "목표 문장") and ec.same_value("", None)
    assert not ec.same_value("20.80", "21.20") and not ec.same_value("A", "B")
    assert ec.same_value({"온도": "41", "빈칸": ""}, {"온도": 41.0})


def test_merge_three_values():
    base = {"goal": "a", "owner": "kim", "due": "2027-02-01"}
    cur = {"goal": "a", "owner": "lee", "due": "2027-02-01"}  # B 가 담당을 바꿨다
    m = ec.merge(base, cur, {"goal": "b"})
    assert m.ok and m.apply == {"goal": "b"}  # 다른 칸은 합친다
    m = ec.merge(base, cur, {"owner": "lee"})
    assert m.ok and m.same == ["owner"] and not m.apply  # 같은 값이면 저장하지 않는다
    m = ec.merge(base, cur, {"owner": "park"}, labels={"owner": "담당자"}, meta={"owner": {"by": LEE, "at": "10:00:03"}})
    assert not m.ok and m.conflicts == [{"field": "owner", "label": "담당자", "base": "kim", "current": "lee", "mine": "park",
                                         "by": LEE, "at": "10:00:03"}]
    m = ec.merge(base, cur, {"goal": "b", "owner": "kim"})  # 화면이 고치지 않은 칸까지 보내도 남이 고친 값을 되돌리지 않는다
    assert m.ok and m.apply == {"goal": "b"} and m.unchanged == ["owner"]
    m = ec.merge({}, cur, {"goal": "z"})  # 편집 시작 값을 모르는 칸은 현재와 다르면 충돌
    assert not m.ok


def test_merge_rejects_fields_that_break_a_rule_only_together():
    rule = lambda r: "시작일이 종료일보다 늦습니다." if r["start"] > r["end"] else None  # noqa: E731
    base = {"start": "2027-01-10", "end": "2027-01-20"}
    cur = {"start": "2027-01-10", "end": "2027-01-12"}  # B 가 종료일을 당겼다
    m = ec.merge(base, cur, {"start": "2027-01-15"}, constraint=rule)
    assert not m.ok and m.conflicts[0]["rule"] and "시작일" in m.conflicts[0]["label"]
    # 내 입력만으로 규칙을 어기면 동시 수정 충돌이 아니다(입력 검사에 맡긴다)
    assert ec.merge(base, base, {"start": "2027-01-25"}, constraint=rule).ok


def test_numbers_are_never_averaged():
    m = ec.merge({"x": "20.00"}, {"x": "20.80"}, {"x": "21.20"})
    assert [(c["base"], c["current"], c["mine"]) for c in m.conflicts] == [("20.00", "20.80", "21.20")]


def test_legacy_request_cannot_overwrite_a_protected_field():
    stamps = {"budget": {"by": LEE, "at": "t"}, "weeks": {"by": KIM, "at": "t"}}
    cur = {"budget": 10, "weeks": 6, "goal": "a"}
    assert ec.legacy_blocked(cur, {"budget": 12, "weeks": 8, "goal": "b"}, stamps, KIM) == ["budget"]
    assert ec.legacy_blocked(cur, {"budget": 10}, stamps, KIM) == []  # 같은 값은 받는다


def test_detail_shape():
    d = ec.detail("edit_conflict", conflicts=[{"field": "x"}], version=42, draft={"id": "edr_1"})
    assert set(d) >= {"code", "message", "conflicts", "version", "draft"} and "내 초안" in d["message"]
    assert "지웠습니다" in ec.detail("target_gone")["message"] and "승인" in ec.detail("sealed")["message"]


# ================================================================ 영향 재검사 (context_ref)
def test_s09_position_change_rechecks_fit_but_price_change_does_not():
    fit = ec.context_ref("J2", 41, ["x_mm", "y_mm", "height_mm"], note="J2 측면 여유 판단")
    quote = ec.context_ref("J2", 41, ["unit_price"], note="시제품 견적")
    moved = ec.recheck([fit, quote], [{"target": "J2", "field": "x_mm", "kind": "attribute", "before": "12", "after": "13", "by": LEE}])
    assert [r["state"] for r in moved] == ["recheck", "keep"]
    assert moved[0]["evidence"] == [{"field": "x_mm", "kind": "attribute", "by": LEE, "before": "12", "after": "13"}]
    priced = ec.recheck([fit, quote], [{"target": "J2", "field": "unit_price", "kind": "attribute"}])
    assert [r["state"] for r in priced] == ["keep", "recheck"]  # 단가만 바뀌면 형상 판단은 그대로


def test_s16_only_the_sentence_that_assumed_the_load_is_flagged():
    # 온열 패드 10Wh × 80% ÷ 4W = 2시간. 부하가 5W 로 바뀌면 1.6시간 — 그 가정을 쓴 문장만 영향 후보
    runtime = ec.context_ref("heat_pad", 3, ["load_w", "capacity_wh", "efficiency"], note="사용 시간 2시간 문장")
    fw = ec.context_ref("heat_pad", 3, ["pwm_pin"], note="FW 출력 핀")
    mech = ec.context_ref("heat_pad", 3, ["outline_mm"], note="기구 외형")
    got = ec.recheck([runtime, fw, mech], [{"target": "heat_pad", "field": "load_w", "kind": "attribute", "before": "4", "after": "5"}])
    assert [r["state"] for r in got] == ["recheck", "keep", "keep"]
    assert 10 * 0.8 / 5 == pytest.approx(1.6)


def test_unknown_relation_display_change_and_removal():
    ref = ec.context_ref("J2", 41, ["x_mm"], read=["mpn"])
    assert ec.recheck([ref], [{"target": "J2", "field": "title", "kind": "display"}])[0]["state"] == "keep"
    got = ec.recheck([ref], [{"target": "J2", "field": "*", "kind": "unknown"}])[0]
    assert got["state"] == "confirm" and got["state_label"] == "현재판 확인 필요"
    assert ec.recheck([ref], [{"target": "J2", "field": "", "kind": "removed"}])[0]["state"] == "hidden"
    assert ec.recheck([ref], [{"target": "J3", "field": "x_mm", "kind": "attribute"}])[0]["state"] == "keep"  # 다른 대상


# ================================================================ 개인 초안 저장소
def test_drafts_are_per_owner_one_per_target_and_expire(tmp_path):
    d = ec.EditDrafts(tmp_path / "d.db")
    a = d.keep("acct_a", P, "plan_stage", "st_1", {"goal": "내 문장 1"})
    b = d.keep("acct_a", P, "plan_stage", "st_1", {"goal": "내 문장 2"})
    assert a["id"] == b["id"] and d.list("acct_a", P)[0]["mine"] == {"goal": "내 문장 2"}  # 같은 대상은 한 건
    assert d.list("acct_b", P) == [] and d.list("", P) == []
    assert not d.drop("acct_b", a["id"]) and d.list("acct_a")
    with pytest.raises(ValueError):
        d.keep("acct_a", P, "nope", "x", {"a": 1})
    with pytest.raises(ValueError):
        d.keep("acct_a", P, "charter", P, {"a": "x" * (ec.MINE_LIMIT + 1)})
    old = (datetime.now(timezone.utc) - timedelta(days=ec.DRAFT_DAYS + 1)).isoformat()
    import sqlite3
    with sqlite3.connect(tmp_path / "d.db") as conn:
        conn.execute("UPDATE edit_drafts SET updated_at=?", (old,))
    assert d.list("acct_a") == []  # 보관 기간이 지나면 보이지 않고, 다음 저장 때 지워진다
    d.keep("acct_a", P, "charter", P, {"a": 1})
    with sqlite3.connect(tmp_path / "d.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM edit_drafts").fetchone()[0] == 1


# ================================================================ 기획 문단 (저장소)
@pytest.fixture
def plans(tmp_path):
    s = PlanStore(tmp_path / "plan.db")
    s.create("p1", final_deliverable="[합성] 보드 2매", summary="[합성] 요약",
             stages=[{"title": "회로 설계", "goal": "[합성] 목표 1"}, {"title": "시제품", "goal": "[합성] 목표 2"},
                     {"title": "시험", "goal": "[합성] 목표 3"}])
    return s


def _st(store, i):
    return store.get("p1")["stages"][i]


def test_different_paragraphs_merge_even_after_the_plan_changed(plans):
    a, b = _st(plans, 0), _st(plans, 1)
    start = {k: a[k] for k in ("goal", "owner_email")}
    plans.update_stage("p1", b["stage_id"], {"goal": "[합성] B 가 고친 목표"}, base_values={"goal": b["goal"]})
    plans.move_stage("p1", b["stage_id"], "up")  # B 가 순서도 바꿨다
    plans.update_stage("p1", a["stage_id"], {"goal": "[합성] A 가 고친 목표"}, base_values=start)
    got = {s["title"]: s["goal"] for s in plans.get("p1")["stages"]}
    assert got == {"회로 설계": "[합성] A 가 고친 목표", "시제품": "[합성] B 가 고친 목표", "시험": "[합성] 목표 3"}


def test_same_paragraph_returns_three_values_and_keeps_the_first(plans):
    s = _st(plans, 0)
    plans.update_stage("p1", s["stage_id"], {"goal": "[합성] B 문장"}, base_values={"goal": s["goal"]})
    with pytest.raises(PlanEditConflict) as exc:
        plans.update_stage("p1", s["stage_id"], {"goal": "[합성] A 문장"}, base_values={"goal": s["goal"]})
    assert exc.value.code == "edit_conflict"
    assert [(c["base"], c["current"], c["mine"]) for c in exc.value.conflicts] == [("[합성] 목표 1", "[합성] B 문장", "[합성] A 문장")]
    assert _st(plans, 0)["goal"] == "[합성] B 문장" and exc.value.current["stages"]


def test_deleted_paragraph_is_not_revived(plans):
    s = _st(plans, 2)
    plans.delete_stage("p1", s["stage_id"])
    with pytest.raises(PlanEditConflict) as exc:
        plans.update_stage("p1", s["stage_id"], {"goal": "[합성] 늦은 편집"}, base_values={"goal": s["goal"]})
    assert exc.value.code == "target_gone" and len(plans.get("p1")["stages"]) == 2


def test_header_paragraphs_merge(plans):
    h = plans.get("p1")
    plans.update_header("p1", {"summary": "[합성] B 요약"}, base_values={"summary": h["summary"]})
    plans.update_header("p1", {"definition_of_done": "[합성] A 완료 기준"}, base_values={"definition_of_done": h["definition_of_done"]})
    h2 = plans.get("p1")
    assert h2["summary"] == "[합성] B 요약" and h2["definition_of_done"] == "[합성] A 완료 기준"


def test_save_time_version_condition(plans):
    h = plans.header("p1")
    plans.update_header("p1", {"summary": "[합성] 먼저"}, base_values={"summary": h["summary"]})
    with pytest.raises(_Stale):  # 읽은 판이 저장하는 순간에도 같아야 쓴다 — 같은 판에서 두 다음 판이 나오지 않는다
        plans._tx([("UPDATE project_plans SET summary = ? WHERE plan_id = ?", ("[합성] 늦음", h["plan_id"]))], guard=h)
    assert plans.get("p1")["summary"] == "[합성] 먼저"


def test_old_whole_plan_base_still_refuses_stale_screens(plans):
    p = plans.get("p1")
    plans.update_stage("p1", p["stages"][0]["stage_id"], {"goal": "[합성] 새"}, base=p["updated_at"])
    from core.plan_architect import PlanConflict
    with pytest.raises(PlanConflict):
        plans.update_stage("p1", p["stages"][1]["stage_id"], {"goal": "[합성] 옛 화면"}, base=p["updated_at"])


# ================================================================ 기준판 작업안 (저장소)
@pytest.fixture
def bstore(tmp_path):
    return BaselineStore(tmp_path / "b.db")


def _open(bstore):
    b = bstore.open(P, BOARD, "A판", KIM)
    bstore.put_item(P, b["id"], "J2", {"kind": "part", "title": "J2 커넥터", "fields": {"x_mm": "20.00", "y_mm": "4", "unit_price": "1200"}}, KIM)
    bstore.put_item(P, b["id"], "R03", {"kind": "requirement", "title": "LED 점등 시간", "fields": {"value": "3초"}}, KIM)
    bstore.put_item(P, b["id"], "케이스", {"kind": "mech", "title": "상판 케이스", "fields": {"dimension": "J2 개구 9.0 x 4.5 mm"}}, KIM)
    bstore.set_relations(P, b["id"], {"케이스": [{"kind": "part", "keys": ["J2"], "aspects": ["place", "size"]}], "J2": None, "R03": None}, KIM)
    return bstore.get(P, b["id"])


def _body(it, **fields):
    return {"kind": it["kind"], "title": it["title"], "fields": {**it["fields"], **fields}}


def test_edits_to_different_items_no_longer_refuse_each_other(bstore):
    b = _open(bstore)
    items = bstore.items(b["id"])
    j2, r03 = items["J2"], items["R03"]
    bstore.put_item(P, b["id"], "R03", _body(r03, value="4초"), LEE, base=r03)
    bstore.put_item(P, b["id"], "J2", _body(j2, x_mm="20.80"), KIM, base=j2)  # 작업안 판은 바뀌었지만 J2 는 그대로였다
    now = bstore.items(b["id"])
    assert now["R03"]["fields"]["value"] == "4초" and now["J2"]["fields"]["x_mm"] == "20.8"


def test_same_item_different_fields_merge_same_field_conflicts_with_linked_checks(bstore):
    b = _open(bstore)
    j2 = bstore.items(b["id"])["J2"]
    bstore.put_item(P, b["id"], "J2", _body(j2, unit_price="1300"), LEE, base=j2)  # B: 단가
    bstore.put_item(P, b["id"], "J2", _body(j2, y_mm="4.5"), KIM, base=j2)  # A: 다른 칸 → 합친다
    now = bstore.items(b["id"])["J2"]["fields"]
    assert now["unit_price"] == "1300" and now["y_mm"] == "4.5"
    bstore.put_item(P, b["id"], "J2", _body(j2, x_mm="20.80", y_mm="4.5", unit_price="1300"), LEE, base={**j2, "fields": now})
    with pytest.raises(BaselineEditConflict) as exc:  # A 는 20.00 을 보고 21.20 을 입력했다
        bstore.put_item(P, b["id"], "J2", _body(j2, x_mm="21.20"), KIM, base=j2)
    e = exc.value
    assert e.code == "edit_conflict"
    x = next(c for c in e.conflicts if c["field"] == "f.x_mm")
    assert (x["base"], x["current"], x["mine"], x["by"]) == ("20", "20.8", "21.2", LEE) and x["label"] == "X 좌표"
    assert [r["key"] for r in e.linked] == ["케이스"]  # 연결된 검사: 케이스 개구를 다시 확인
    assert bstore.items(b["id"])["J2"]["fields"]["x_mm"] == "20.8"


def test_item_removed_or_draft_approved_meanwhile(bstore):
    b = _open(bstore)
    r03 = bstore.items(b["id"])["R03"]
    bstore.remove_item(P, b["id"], "R03")
    with pytest.raises(BaselineEditConflict) as exc:
        bstore.put_item(P, b["id"], "R03", _body(r03, value="5초"), KIM, base=r03)
    assert exc.value.code == "target_gone" and "R03" not in bstore.items(b["id"])


# ================================================================ 주소 (헌장 · 기획 · 기준판 · 개인 초안)
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김연구", role="member", discipline="hw")
    engine.ops.upsert_user(LEE, display_name="이연구", role="lead", discipline="me")
    engine.bb.get_project(P, "합성 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def drafts(client, who, **params):
    return ok(client.get("/api/me/edit-drafts", headers=H[who], params=params))["items"]


def test_charter_conflict_keeps_my_input_as_a_private_draft(client):
    U = f"/api/projects/{P}/charter"
    base = client.engine.bb.get_project(P).charter.model_dump()
    ok(client.put(U, headers=H[LEE], json={"proto_budget_krw": 15_000_000, "base": base}))
    ok(client.put(U, headers=H[LEAD], json={"target_demo_weeks": 6, "base": base}))  # 다른 항목은 합친다
    same = ok(client.put(U, headers=H[LEAD], json={"proto_budget_krw": "15000000", "base": base}))
    assert same["changed"] == {} and same["same"] == ["proto_budget_krw"]  # 같은 값이면 추가 저장 없음
    r = client.put(U, headers=H[LEAD], json={"proto_budget_krw": 12_000_000, "regulatory_boundary": "[합성] 내 경계", "base": base})
    d = ok(r, 409)["detail"]
    assert d["code"] == "edit_conflict" and d["draft"]["kind"] == "charter"
    c = d["conflicts"][0]
    assert (c["field"], c["current"], c["mine"], c["by"]) == ("proto_budget_krw", 15_000_000, 12_000_000, LEE)
    charter = client.engine.bb.get_project(P).charter
    assert charter.proto_budget_krw == 15_000_000 and charter.regulatory_boundary != "[합성] 내 경계"  # 묶음 전체를 저장하지 않음
    mine = drafts(client, LEAD, project_id=P)
    assert len(mine) == 1 and mine[0]["mine"]["regulatory_boundary"] == "[합성] 내 경계"
    assert drafts(client, LEE, project_id=P) == [] and drafts(client, KIM, project_id=P) == []  # 다른 승인권자 · 팀원도 남의 초안은 못 본다
    assert client.delete(f"/api/me/edit-drafts/{mine[0]['id']}", headers=H[LEE]).status_code == 404
    # 세 값을 보고 내 값으로 다시 저장하면 반영되고, 그 대상의 초안은 정리된다
    ok(client.put(U, headers=H[LEAD], json={"proto_budget_krw": 12_000_000, "base": d["charter"]}))
    assert client.engine.bb.get_project(P).charter.proto_budget_krw == 12_000_000 and drafts(client, LEAD, project_id=P) == []


def test_charter_legacy_request_without_base(client):
    U = f"/api/projects/{P}/charter"
    base = client.engine.bb.get_project(P).charter.model_dump()
    ok(client.put(U, headers=H[LEE], json={"target_demo_weeks": 6, "base": base}))
    d = ok(client.put(U, headers=H[LEAD], json={"target_demo_weeks": 9}), 409)["detail"]
    assert d["code"] == "base_required" and d["conflicts"][0]["by"] == LEE and d["draft"]
    assert client.engine.bb.get_project(P).charter.target_demo_weeks == 6
    ok(client.put(U, headers=H[LEAD], json={"proto_budget_krw": 9_000_000}))  # 아무도 새 규칙으로 저장하지 않은 칸은 종전처럼
    ok(client.put(U, headers=H[LEE], json={"target_demo_weeks": 7}))  # 내가 마지막으로 저장한 칸도 종전처럼


def test_plan_api_merges_paragraphs_and_returns_three_values(client):
    client.engine.plans.store.create(P, final_deliverable="[합성] 보드", stages=[{"title": "회로", "goal": "[합성] g1"}, {"title": "기구", "goal": "[합성] g2"}])
    plan = ok(client.get(f"/api/projects/{P}/plan", headers=H[KIM]))["plan"]
    s0, s1 = plan["stages"]
    U = f"/api/projects/{P}/plan/stages"
    ok(client.put(f"{U}/{s1['stage_id']}", headers=H[LEE], json={"goal": "[합성] 이 목표", "base_values": {"goal": s1["goal"]}}))
    ok(client.put(f"{U}/{s0['stage_id']}", headers=H[KIM], json={"goal": "[합성] 김 목표", "base_values": {"goal": s0["goal"]}}))
    ok(client.put(f"{U}/{s0['stage_id']}", headers=H[LEE], json={"handoff_criteria": "[합성] 기준", "base_values": {"handoff_criteria": ""}}))
    d = ok(client.put(f"{U}/{s0['stage_id']}", headers=H[LEE], json={"goal": "[합성] 늦은 이 목표", "base_values": {"goal": s0["goal"]}}), 409)["detail"]
    assert d["code"] == "edit_conflict" and d["conflicts"][0]["by"] == KIM and d["conflicts"][0]["label"] == "목표"
    assert [(c["current"], c["mine"]) for c in d["conflicts"]] == [("[합성] 김 목표", "[합성] 늦은 이 목표")]
    assert drafts(client, LEE, project_id=P, kind="plan_stage")[0]["mine"] == {"goal": "[합성] 늦은 이 목표"}
    # 옛 화면(편집 시작 값 없음)은 남이 새 규칙으로 저장한 문단을 덮지 못한다
    d = ok(client.put(f"{U}/{s0['stage_id']}", headers=H[LEAD], json={"goal": "[합성] 팀장 옛 화면"}), 409)["detail"]
    assert d["code"] == "base_required"
    # 지워진 단계에 대한 늦은 편집은 되살리지 않고 초안으로 남긴다
    ok(client.delete(f"{U}/{s1['stage_id']}", headers=H[LEAD]))
    d = ok(client.put(f"{U}/{s1['stage_id']}", headers=H[KIM], json={"goal": "[합성] 늦음", "base_values": {"goal": s1["goal"]}}), 409)["detail"]
    assert d["code"] == "target_gone" and d["draft"]
    got = ok(client.get(f"/api/projects/{P}/plan", headers=H[KIM]))["plan"]["stages"]
    assert [(s["title"], s["goal"], s["handoff_criteria"]) for s in got] == [("회로", "[합성] 김 목표", "[합성] 기준")]


def test_baseline_api_three_values_linked_checks_and_sealed(client):
    U = f"/api/projects/{P}/baselines"
    card = ok(client.post(U, headers=H[KIM], json={"board": BOARD, "board_rev": "A판"}))
    bid = card["baseline"]["id"]
    put = lambda who, code=200, **body: ok(client.put(f"{U}/{bid}/items", headers=H[who], json=body), code)  # noqa: E731
    put(KIM, key="J2", new=True, kind="part", title="J2 커넥터", fields={"x_mm": "20.00"}, version=card["baseline"]["version"])
    start = {"kind": "part", "title": "J2 커넥터", "fields": {"x_mm": "20"}, "evidence": ""}
    put(LEE, key="J2", kind="part", title="J2 커넥터", fields={"x_mm": "20.80"}, base=start)
    d = put(KIM, 409, key="J2", kind="part", title="J2 커넥터", fields={"x_mm": "21.20"}, base=start)["detail"]
    x = next(c for c in d["conflicts"] if c["field"] == "f.x_mm")
    assert d["code"] == "edit_conflict" and (x["current"], x["mine"], x["by"]) == ("20.8", "21.2", LEE) and d["draft"]
    assert "linked" in d and isinstance(d["version"], int)
    assert drafts(client, KIM, project_id=P, kind="baseline_item")[0]["mine"]["fields"] == {"x_mm": "21.20"}
    card = ok(client.get(f"{U}/{bid}", headers=H[KIM]))
    ok(client.put(f"{U}/{bid}/relations", headers=H[KIM], json={"relations": {"J2": None}, "version": card["baseline"]["version"]}))
    card = ok(client.get(f"{U}/{bid}", headers=H[KIM]))
    ok(client.post(f"{U}/{bid}/approve", headers=H[LEAD], json={"fingerprint": card["fingerprint"], "version": card["baseline"]["version"]}))
    d = put(LEE, 409, key="J2", kind="part", title="J2 커넥터", fields={"x_mm": "22"}, base={**start, "fields": {"x_mm": "20.8"}})["detail"]
    assert d["code"] == "sealed" and "승인" in d["message"] and d["draft"]


def test_draft_api_keep_list_and_project_access(client):
    ok(client.post("/api/me/edit-drafts", headers=H[KIM], json={"project_id": P, "kind": "plan", "target_id": P, "mine": {"summary": "[합성] 보관"}}))
    assert drafts(client, KIM)[0]["mine"] == {"summary": "[합성] 보관"}
    assert client.post("/api/me/edit-drafts", headers=H[KIM], json={"project_id": P, "kind": "plan", "target_id": P, "mine": {}}).status_code == 400
