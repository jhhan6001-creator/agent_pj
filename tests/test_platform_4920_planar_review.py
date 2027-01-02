"""Platform 4.92.0 · P17 비교와 평면 검토 한 건 연결 (RD-AX 5.0 작업 단위 13, ADR 094).

완료 조건(v1.2 16장 13행): 차이 행에서 검토 위치로 이동하고 변경 후 재검사.
자료는 모두 합성이다. P17 · 좌표 · 폭 · 공차 · 기준 · 사람 이름은 시험용 값이며 실제 제품 · 도면이 아니다.
수치는 v1.2 14.3 과 단위 23 고정 자료(core/ax_eval/fixture.py)의 J2 가상 조건을 따른다.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from core import copilot_target, senior_review
from core.api_server import create_app
from core.ax_eval.fixture import FIXTURE, reference
from core.ax_eval.runner import run_eval
from core.ax_eval.scenes import load_scenes
from core.ax_eval.subjects import ReviewCoreSubject
from core.planar_review import (FAIL, PASS, UNDET, aligned, changes_since, clean_rules, column, compare, context, judge, reapply,
                                reapply_eval, state_of, summary)

from .conftest import make_engine

P, BOARD = "p17", "P17 합성 보드"
LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, LEE)}
RULES = {"tolerance_mm": "0.30", "tolerance_source": "합성 공차표 T-1", "min_clear_mm": "0.50", "min_source": "합성 기준 C-1", "frame_ok": True}
J2 = {"x_mm": "20.00", "y_mm": "4", "size_x_mm": "8.00", "size_y_mm": "3", "unit_price": "1200", "mpn": "SYN-J2"}
H02 = {"x_mm": "20.00", "y_mm": "4", "size_x_mm": "10.00", "size_y_mm": "4.5"}


def _it(kind: str, fields: dict) -> dict:
    return {"kind": kind, "fields": fields, "title": kind, "source": {}, "print": str(sorted(fields.items()))}


def _items(j2_x: str = "21.20", h_x: str = "20.00", insert: str = "8.00") -> dict:
    return {"J2": _it("part", {**J2, "x_mm": j2_x, "size_x_mm": insert}), "H02": _it("mech", {**H02, "x_mm": h_x})}


R = clean_rules(RULES)


# ================================================================ 계산 (v1.2 14.3 · 개선안 6.4)
def test_numbers_follow_14_3_and_the_fixture():
    moved = column(_items(), "J2", "H02", "x", R)  # 개구를 그대로 두면 명목부터 겹친다
    assert moved["status"] == FAIL and moved["nominal_mm"] == pytest.approx(-0.20) and moved["overlap_mm"] == pytest.approx(0.20)
    peer = column(_items(h_x="20.80"), "J2", "H02", "x", R)  # 동료가 먼저 +0.80 옮김
    ref = reference()
    assert peer["residual_mm"] == pytest.approx(ref["j2_residual_mm"]) and peer["nominal_mm"] == pytest.approx(ref["j2_nominal_mm"])
    assert peer["worst_mm"] == pytest.approx(ref["j2_worst_mm"]) and peer["shortfall_mm"] == pytest.approx(ref["j2_short_mm"])
    fix = aligned(peer, R)  # 정렬안은 지금 개구 위치에서 센다: 다시 +1.20 을 더하지 않는다
    assert fix["move_mm"] == pytest.approx(0.40) and fix["to_mm"] == pytest.approx(21.20)
    assert fix["status"] == PASS and fix["worst_mm"] == pytest.approx(ref["j2_aligned_worst_mm"]) and fix["margin_mm"] == pytest.approx(0.20)
    done = column(_items(h_x="21.20"), "J2", "H02", "x", R)
    assert summary("x", done) == "X 방향 평면 여유 충족. 벽 두께·다른 방향·삽입 경로·실물 조립 미확인"
    assert summary("x", peer).startswith("X 방향 평면 여유 0.20 mm 부족.")


def test_no_tolerance_or_source_or_frame_stops_at_nominal():
    no_tol = column(_items(h_x="20.80"), "J2", "H02", "x", {**R, "tolerance_mm": None})  # S10 b
    assert no_tol["status"] == UNDET and no_tol["nominal_mm"] == pytest.approx(0.60) and "worst_mm" not in no_tol and "공차" in no_tol["detail"]
    no_src = judge(21.2, 8, 20.8, 10, {**R, "tolerance_source": ""})
    assert no_src["status"] == UNDET and "worst_mm" not in no_src
    assert judge(21.2, 8, 20.8, 10, {**R, "min_source": ""})["status"] == UNDET
    frame = judge(21.2, 8, 21.2, 10, {**R, "frame_ok": False})  # 좌표계 확인 전에는 맞아도 판정하지 않는다
    assert frame["status"] == UNDET and frame["nominal_mm"] == pytest.approx(1.0)
    boundary = judge(21.2, 8.40, 21.2, 10, R)  # P18: (10 − 8.40) ÷ 2 − 0.30 = 0.50 = 기준
    assert boundary["status"] == UNDET and "경계" in boundary["detail"]
    missing = column({"J2": _it("part", {"x_mm": "21.2"}), "H02": _it("mech", H02)}, "J2", "H02", "x", R)
    assert missing["status"] == UNDET and missing["missing"] == ["J2 X 폭"]
    with pytest.raises(ValueError):
        clean_rules({"tolerance_mm": "-0.1"})
    with pytest.raises(ValueError):
        clean_rules({"min_clear_mm": "inf"})


def test_only_read_fields_reopen_a_judgment():
    base = {"id": "b1", "version": 3, "board_rev": "B판"}
    ctx = context(base, _items(h_x="20.80"), "J2", "H02", "x")
    price = _items(h_x="20.80")
    price["J2"]["fields"]["unit_price"] = "900"  # S09 b: 단가만 바뀜
    st = state_of(ctx, price)
    assert st["state"] == "keep" and st["untouched"] == ["J2 unit_price"]
    y = _items(h_x="20.80")
    y["J2"]["fields"]["y_mm"] = "5"  # 다른 축은 X 판정의 근거가 아니다
    assert state_of(ctx, y)["state"] == "keep"
    moved = state_of(ctx, _items(h_x="21.20"))  # S09 a: 읽은 칸이 바뀜
    assert moved["state"] == "recheck" and moved["evidence"][0]["item"] == "H02" and moved["evidence"][0]["field"] == "x_mm"
    gone = _items(h_x="20.80")
    del gone["H02"]
    assert state_of(ctx, gone)["state"] == "hidden"
    swapped = _items(h_x="20.80")
    swapped["H02"]["source"] = {"type": "design_file", "id": "dsf_new", "sha256": "새 파일"}
    assert state_of(ctx, swapped)["state"] == "confirm"  # 새 도면 파일이 같은 형상인지 모른다
    assert any(c["kind"] == "attribute" for c in changes_since(ctx, _items(h_x="21.20")))


def test_past_decision_is_not_inherited():
    dec = {"id": "dc1", "option": "개구 폭 0.80 mm 확대", "state": "rejected", "reason": "X+ 쪽 벽 두께 0.6 mm 미만",
           "basis": {"board_rev": "H02-r2", "values": {"part_center": 21.2, "part_width": 8.0, "open_center": 21.2, "open_width": 10.0},
                     "rules": dict(R)}}
    same = reapply(dec, {})
    assert same["status"] == "same" and same["inherited"] is False
    p18 = reapply(dec, {"values": {"part_width": "8.40"}, "label": "P18"})  # S18: 다른 폭, 경계값
    assert p18["inherited"] is False and p18["status"] == "needs_recheck" and p18["result"]["status"] == UNDET
    assert p18["basis_rev"] == "H02-r2" and p18["reason"] == dec["reason"] and p18["differ"][0]["label"] == "부품 폭"
    wide = reapply(dec, {"values": {"open_width": 11}})
    assert wide["status"] == "recomputed" and wide["result"]["status"] == PASS and wide["inherited"] is False
    s18 = reapply_eval(FIXTURE["decisions"], FIXTURE["j2"], {"width": "P18"})
    assert s18["status"] == "needs_recheck" and s18["facts"] == ["rev:H02-r2", "reason:DEC-J2-080"]


# ================================================================ 주소 · 한 건 연결 (14.1 ③–⑥)
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김기구", role="member", discipline="me")
    engine.ops.upsert_user(LEE, display_name="이회로", role="member", discipline="hw")
    engine.bb.get_project(P, "합성 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


def setup_p17(client) -> tuple[dict, dict]:
    """승인 A판(J2 · H02 중심 일치, R8) → 작업안(J2 X +1.20). 관계는 기본 후보를 사람이 확인한 것으로 둔다."""
    bs = client.engine.baselines
    a = bs.open(P, BOARD, "A판", KIM)
    for key, kind, title, fields in (("J2", "part", "J2 커넥터", J2), ("H02", "mech", "하우징 개구 H02", H02),
                                     ("R8", "part", "R8 저항", {"unit_price": "10", "x_mm": "5", "y_mm": "5"})):
        bs.put_item(P, a["id"], key, {"kind": kind, "title": title, "fields": fields}, KIM)
    bs.set_relations(P, a["id"], {"J2": None, "H02": None, "R8": None}, KIM)
    a = bs.get(P, a["id"])
    bs.approve(P, a["id"], bs.review(a)["fingerprint"], LEAD, "lead")
    d = bs.open(P, "", "", KIM, from_id=a["id"], reason="J2 위치 이동")
    edit(bs, d, "J2", x_mm="21.20")
    return bs.get(P, a["id"]), bs.get(P, d["id"])


def edit(bs, b, key, **fields) -> None:
    it = bs.items(b["id"])[key]
    bs.put_item(P, b["id"], key, {"kind": it["kind"], "title": it["title"], "fields": {**it["fields"], **fields}}, LEE)


U = f"/api/projects/{P}/planar"


def test_diff_row_opens_review_location_and_recheck_after_peer_change(client):
    a, d = setup_p17(client)
    card = ok(client.get(f"/api/projects/{P}/baselines/{d['id']}", headers=H[KIM]))
    row = next(c for c in card["changes"] if c["key"] == "J2")  # 차이 행: J2 X 좌표 20 → 21.2
    assert row["rows"][0]["label"] == "X 좌표" and "place" in row["aspects"]
    view = ok(client.post(f"{U}/view", headers=H[KIM], json={"baseline_id": d["id"], "part": "J2", "rules": RULES}))
    assert view["axis"] == "x" and view["mech"] == "H02" and view["candidates"][0] == {**view["candidates"][0], "key": "H02", "related": True}
    sh = view["location"]["shapes"]  # 같은 보드 좌표: 이전 J2 는 개구 안, 지금 J2 는 +X 쪽으로 0.20 mm 걸친다
    assert sh["part_before"]["x1"] == pytest.approx(24.0) and sh["part_after"]["x1"] == pytest.approx(25.2) and sh["open_after"]["x1"] == pytest.approx(25.0)
    cmp_ = view["compare"]
    assert cmp_["before"]["status"] == PASS and cmp_["before"]["worst_mm"] == pytest.approx(0.70)
    assert cmp_["current"]["status"] == FAIL and cmp_["current"]["overlap_mm"] == pytest.approx(0.20)
    assert cmp_["aligned"]["move_mm"] == pytest.approx(1.20) and cmp_["aligned"]["status"] == PASS

    rv1 = ok(client.post(f"{U}/reviews", headers=H[KIM], json={"baseline_id": d["id"], "part": "J2", "mech": "H02", "axis": "x",
                                                                "rules": RULES, "request_id": "rq_planar_000001"}))
    again = ok(client.post(f"{U}/reviews", headers=H[KIM], json={"baseline_id": d["id"], "part": "J2", "mech": "H02", "axis": "x",
                                                                  "rules": RULES, "request_id": "rq_planar_000001"}))
    assert again["repeated"] and again["review"]["id"] == rv1["review"]["id"] and rv1["review"]["label"] == "RV-1"
    assert rv1["now"]["state"]["state"] == "keep" and rv1["now"]["same_version"]
    rid = rv1["review"]["id"]

    edit(client.engine.baselines, d, "R8", unit_price="12")  # 다른 부품 단가만: 이 검토는 그대로 유효
    edit(client.engine.baselines, d, "J2", unit_price="900")
    got = ok(client.get(f"{U}/reviews/{rid}", headers=H[KIM]))
    assert got["now"]["state"]["state"] == "keep" and got["now"]["state"]["untouched"] == ["J2 unit_price"] and not got["now"]["same_version"]

    edit(client.engine.baselines, d, "H02", x_mm="20.80")  # 동료가 중간에 개구를 옮김
    got = ok(client.get(f"{U}/reviews/{rid}", headers=H[KIM]))
    assert got["now"]["state"]["state"] == "recheck" and got["now"]["state"]["evidence"][0]["after"] == "20.8"
    assert got["review"]["snapshot"]["compare"]["current"]["status"] == FAIL  # 당시 보기는 그대로
    assert got["now"]["compare"]["current"]["shortfall_mm"] == pytest.approx(0.20)  # 최신과 비교
    listed = ok(client.get(f"{U}/reviews", headers=H[KIM], params={"board": BOARD, "key": "H02"}))["reviews"]
    assert [r["state"]["state"] for r in listed] == ["recheck"]

    rv2 = ok(client.post(f"{U}/reviews/{rid}/recheck", headers=H[KIM], json={"request_id": "rq_planar_000002"}))
    assert rv2["review"]["label"] == "RV-2" and rv2["review"]["supersedes"] == rid and rv2["previous"]["label"] == "RV-1"
    cur = rv2["review"]["snapshot"]["compare"]
    assert cur["current"]["worst_mm"] == pytest.approx(0.30) and cur["aligned"]["move_mm"] == pytest.approx(0.40)
    assert rv2["withdrawn"] and "이전 조건" in rv2["withdrawn"][0]  # 판정은 같아도 수치가 바뀌었음을 알린다
    assert client.post(f"{U}/reviews/{rid}/recheck", headers=H[KIM], json={}).status_code == 409  # 이미 재검사한 기록

    edit(client.engine.baselines, d, "H02", x_mm="21.20")  # 정렬안 반영(기준판 쓰기는 단위 08 의 몫, 여기서는 사람이 고친 것으로 둔다)
    rv3 = ok(client.post(f"{U}/reviews/{rv2['review']['id']}/recheck", headers=H[KIM], json={}))
    assert rv3["review"]["status"] == PASS and "판정(부적합)을 거둡니다" in rv3["withdrawn"][0]
    assert rv3["review"]["snapshot"]["compare"]["summary"] == "X 방향 평면 여유 충족. 벽 두께·다른 방향·삽입 경로·실물 조립 미확인"

    edit(client.engine.baselines, d, "H02", size_x_mm="")  # 폭을 지우면 계산하지 않는다
    assert ok(client.get(f"{U}/reviews/{rv3['review']['id']}", headers=H[KIM]))["now"]["compare"]["current"]["status"] == UNDET
    log = [r["verb"] for r in ok(client.get("/api/changes", headers=H[LEAD], params={"project_id": P}))["items"] if r["entity"] == "baseline"]
    assert log.count("기준 승인") == 1  # 평면 검토는 기준판을 고치지 않는다


def test_decision_record_and_reapply(client):
    _, d = setup_p17(client)
    edit(client.engine.baselines, d, "H02", x_mm="21.20")
    rv = ok(client.post(f"{U}/reviews", headers=H[KIM], json={"baseline_id": d["id"], "part": "J2", "mech": "H02", "axis": "x", "rules": RULES}))
    rid = rv["review"]["id"]
    bad = client.post(f"{U}/reviews/{rid}/decisions", headers=H[KIM], json={"option": "개구 폭 0.80 mm 확대", "state": "rejected"})
    assert bad.status_code == 400  # 기각에는 사유
    out = ok(client.post(f"{U}/reviews/{rid}/decisions", headers=H[KIM], json={
        "option": "개구 폭 0.80 mm 확대", "state": "rejected", "reason": "X+ 쪽 벽 두께 0.6 mm 미만(합성)", "reopen_on": ["벽 두께 변경"]}))
    dec = out["decision"]
    assert dec["label"] == "DEC-1" and dec["state_label"] == "기각" and dec["basis"]["board_rev"] == "A판" and dec["basis"]["review"] == "RV-1"
    assert dec["basis"]["values"]["open_center"] == pytest.approx(21.2)
    p18 = ok(client.post(f"{U}/decisions/{dec['id']}/reapply", headers=H[KIM], json={"values": {"part_width": 8.4}, "label": "P18"}))
    assert p18["inherited"] is False and p18["status"] == "needs_recheck" and p18["result"]["status"] == UNDET and p18["basis_rev"] == "A판"
    assert ok(client.get(f"{U}/reviews/{rid}", headers=H[KIM]))["decisions"][0]["id"] == dec["id"]


def test_rights_private_and_lead_only(client):
    _, d = setup_p17(client)
    body = {"baseline_id": d["id"], "part": "J2", "mech": "H02", "axis": "x", "rules": RULES}
    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": False}}))
    ok(client.post(f"{U}/view", headers=H[KIM], json=body))  # 보기는 된다
    assert client.post(f"{U}/reviews", headers=H[KIM], json=body).status_code == 403
    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": True}}))
    rid = ok(client.post(f"{U}/reviews", headers=H[KIM], json=body))["review"]["id"]
    ok(client.put(f"/api/admin/projects/{P}/private", headers=H[LEAD], json={"is_private": True}))
    for call in (client.post(f"{U}/view", headers=H[LEE], json=body), client.get(f"{U}/reviews/{rid}", headers=H[LEE]),
                 client.get(f"{U}/reviews", headers=H[LEE])):
        assert call.status_code == 403
    ok(client.put(f"/api/admin/projects/{P}/private", headers=H[LEAD], json={"is_private": False}))
    assert client.get(f"/api/projects/p18/planar/reviews/{rid}", headers=H[KIM]).status_code in (403, 404)

    from core.schemas import Actor, Artifact, SummaryCard
    bb = client.engine.bb
    path = bb.artifacts_dir(P) / "secret.md"
    bb.save_artifact(Artifact(artifact_id="art_secret", project_id=P, artifact_type="me", author=Actor(id="a", name="합성", role="me"),
                              author_model="t:t", summary=SummaryCard(headline="비공개 하우징", key_findings=[]), content_path=str(path),
                              status="verified"), "합성 본문")
    client.engine.ops.set_artifact_meta("art_secret", visibility="lead_only")
    bs = client.engine.baselines
    it = bs.items(d["id"])["H02"]
    bs.put_item(P, d["id"], "H02", {"kind": "mech", "title": it["title"], "fields": it["fields"]}, LEAD,
                source={"type": "artifact", "id": "art_secret", "label": "비공개", "line": "", "sha256": "x", "created_at": "", "created_by": LEAD})
    assert client.post(f"{U}/view", headers=H[KIM], json=body).status_code == 403
    assert ok(client.get(f"{U}/reviews", headers=H[KIM]))["reviews"] == [] and client.get(f"{U}/reviews/{rid}", headers=H[KIM]).status_code == 404
    assert len(ok(client.get(f"{U}/reviews", headers=H[LEAD]))["reviews"]) == 1
    assert client.engine.planar.target_text(P, rid) == {"gone": True} and client.engine.planar.target_text(P, rid, lead_ok=True)["label"]


# ================================================================ 코파일럿 · 평가 세트 (단위 10 · 23 연결)
class _Ctx:
    projects: list = []

    def __init__(self, lead: bool = False):
        self.lead = lead

    def visible(self, pid: str) -> bool:
        return pid == P

    def can(self, need: str) -> bool:
        return need != "view_lead_only_artifacts" or self.lead

    def project_name(self, pid: str) -> str:
        return pid


def test_copilot_rereads_selected_review_and_senior_review_uses_it(client):
    _, d = setup_p17(client)
    edit(client.engine.baselines, d, "H02", x_mm="20.80")
    rid = ok(client.post(f"{U}/reviews", headers=H[KIM], json={"baseline_id": d["id"], "part": "J2", "mech": "H02", "axis": "x",
                                                                "rules": RULES}))["review"]["id"]
    view = {"route": "project", "project_id": P, "project_tab": "base",
            "selection": {"kind": "planar", "id": rid, "tab": "base", "text": "RV-1", "label": "RV-1"}}
    res = copilot_target.resolve(client.engine, _Ctx(), view, "여유 충분해?")
    t = res["target"]
    assert t["verified"] and not t["changed"] and "개구 폭 10.00 mm" in t["text"] and "공차 합 0.30 mm" in t["text"]
    r = senior_review.from_chat("여유 충분해?", t["text"])  # S10 a: 고른 기록의 수치로 계산
    assert r["verdict"] == "미달" and r["calc"]["worst_mm"] == pytest.approx(0.30) and r["calc"]["shortfall_mm"] == pytest.approx(0.20)
    assert r["calc"]["move_mm"] == pytest.approx(0.40)
    edit(client.engine.baselines, d, "H02", x_mm="21.20")
    t2 = copilot_target.resolve(client.engine, _Ctx(), view, "여유 충분해?")["target"]
    assert "다시 확인" in t2["text"] and "개구 중심 21.20 mm" in t2["text"] and t2["rev"] != t["rev"]  # 작업안이 바뀌면 지금 값으로 다시 읽는다
    gone = {**view, "selection": {**view["selection"], "id": "plnone"}}
    assert copilot_target.resolve(client.engine, _Ctx(), gone, "여유?")["target"].get("gone")


def test_eval_set_s18_passes_with_decision_record():
    subj = ReviewCoreSubject(senior_review.review)
    scene = next(s for s in load_scenes()["scenes"] if s["id"] == "S18")
    cond = scene["conditions"][0]
    payload = subj.payload(scene, cond, FIXTURE)
    assert payload["decisions"]["DEC-J2-080"]["basis_rev"] == "H02-r2"
    out = senior_review.review(payload)
    assert out["decision"] == "needs_recheck" and set(out["facts"]) >= {"rev:H02-r2", "reason:DEC-J2-080"}
    assert not any(f.startswith("verdict:") for f in out["facts"]) and "물려주지 않" in out["opinion"]
    result = run_eval(subj, stages=["senior_review"], only=["S18"])
    assert [r["auto"] for r in result["runs"]] == ["pass"]
