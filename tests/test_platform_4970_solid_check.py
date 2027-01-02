"""Platform 4.97.0 · Engine 4.33.0 · 추가 과제 탭과 정밀 설계 검사 시범 (RD-AX 5.0 작업 단위 17, ADR 099).

완료 조건(v1.2 16장 17행): 등록한 솔리드 쌍의 간섭 · 접촉 · 미판정 대조.
자료는 모두 합성이다. 솔리드 이름 · 치수 · 배치 · 공차 · 기준 · 사람 이름은 시험용 값이며 실제 제품 · 도면이 아니다.
체적 · 거리의 기대값은 손으로 푼 식이고, 일부는 해석식과 독립인 격자 표본으로 한 번 더 대조한다.
"""
from __future__ import annotations

import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

from core import copilot_surfaces, copilot_target
from core.api_server import create_app
from core.solid_check import (CLEAR, CONTACT, FAR, INTERFERE, INVALID, OK, SHORT, UNDET, UNSUPPORTED, check_pair, clean_spec, fingerprint,
                              footprint, pairs_of, run, validate, zrange)
from core.planar_review import clean_rules

from .conftest import make_engine

P = "p17"
LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, LEE)}
FRAME = clean_rules({"frame_ok": True})
FULL = clean_rules({"frame_ok": True, "tolerance_mm": "0.30", "tolerance_source": "합성 공차표 T-1", "min_clear_mm": "0.50",
                    "min_source": "합성 기준 C-1"})


def S(i: str, **k) -> dict:
    return {"id": i, "label": i, "spec": clean_spec({"name": f"합성 {i}", "unit": "mm", **k})}


def box(i: str, sx=10, sy=10, h=5, **k) -> dict:
    return S(i, kind="box", size_x=sx, size_y=sy, height=h, **k)


def cyl(i: str, d=4, h=5, **k) -> dict:
    return S(i, kind="cylinder", diameter=d, height=h, **k)


# ================================================================ 등록 쌍 대조표 (완료 조건)
SEG = 5 * (4 * math.acos(0.5) - math.sqrt(3))  # 반지름 2 원에서 중심 거리 1 인 현으로 자른 활꼴 × 높이 5
CASES = [
    # (이름, a, b, 규칙, 판정, 기대 체적, 기대 최단거리, 기대 관통 깊이)
    ("상자 겹침", box("A"), box("B", x=8), FRAME, INTERFERE, 100.0, 0.0, 2.0),
    ("상자 · 원기둥 활꼴", box("A"), cyl("C", x=6), FRAME, INTERFERE, SEG, 0.0, 1.0),
    ("원기둥 전부 안", box("B", x=8), cyl("C", x=6), FRAME, INTERFERE, math.pi * 4 * 5, 0.0, 5.0),
    ("45도 마름모 반쪽", box("A"), S("D", kind="prism", points=[[-1, -1], [1, -1], [1, 1], [-1, 1]], height=3, x=5, rz_deg=45),
     FRAME, INTERFERE, 4 * 3 / 2 * 1.0, 0.0, math.sqrt(2)),
    ("위아래 면 접촉", box("A"), box("E", z=5), FRAME, CONTACT, 0.0, 0.0, 0.0),
    ("옆면 접촉", box("A"), box("F", x=10), FRAME, CONTACT, 0.0, 0.0, 0.0),
    ("꼭짓점 접촉", box("A"), box("G", x=10, y=10, z=5), FRAME, CONTACT, 0.0, 0.0, 0.0),
    ("대각선 틈 5", box("A"), box("H", x=13, z=9), FRAME, CLEAR, 0.0, 5.0, 0.0),
    ("원기둥 두 개 거리 5", cyl("C1", d=4), cyl("C2", d=6, x=10), FRAME, CLEAR, 0.0, 5.0, 0.0),
    ("여유 충족 0.70", box("A"), box("I", x=11.5), FULL, OK, 0.0, 1.5, 0.0),
    ("최소 거리 미달(명목)", box("A"), box("J", x=10.4), FULL, SHORT, 0.0, 0.4, 0.0),
    ("최소 거리 미달(공차)", box("A"), box("K", x=10.7), FULL, SHORT, 0.0, 0.7, 0.0),
    ("경계: 공차 끝이 기준과 같음", box("A"), box("L", x=10.8), FULL, UNDET, 0.0, 0.8, 0.0),
    ("공차 안 겹침", box("A"), box("M", x=9.8), FULL, UNDET, 10.0, 0.0, 0.2),
    ("공차 끝에서 닿을 수 있음", box("A"), box("N", x=10.2), FULL, UNDET, 0.0, 0.2, 0.0),
    ("좌표계 확인 전", box("A"), box("B", x=8), clean_rules({}), UNDET, 100.0, 0.0, 2.0),
]


@pytest.mark.parametrize("name,a,b,rules,status,vol,dist,depth", CASES, ids=[c[0] for c in CASES])
def test_registered_pairs_match_hand_results(name, a, b, rules, status, vol, dist, depth):
    r = check_pair(a, b, rules, narrow=False)
    assert r["status"] == status, r["detail"]
    assert r["volume_mm3"] == pytest.approx(vol, abs=1e-3) and r["distance_mm"] == pytest.approx(dist, abs=1e-3)
    assert r["depth_mm"] == pytest.approx(depth, abs=1e-3)
    back = check_pair(b, a, rules, narrow=False)  # 순서를 바꿔도 같다
    assert back["status"] == status and back["volume_mm3"] == pytest.approx(vol, abs=1e-3)


def test_verdict_words_and_limits():
    short = check_pair(box("A"), box("K", x=10.7), FULL, narrow=False)
    assert short["worst_mm"] == pytest.approx(0.40) and short["shortfall_mm"] == pytest.approx(0.10)
    good = check_pair(box("A"), box("I", x=11.5), FULL, narrow=False)
    assert good["margin_mm"] == pytest.approx(0.70) and "기준보다 0.70 mm" in good["detail"]
    frame = check_pair(box("A"), box("B", x=8), clean_rules({}), narrow=False)
    assert frame["reference"] == INTERFERE and "참고" in frame["detail"]
    no_tol = check_pair(box("A"), box("I", x=11.5), {**FULL, "tolerance_mm": None}, narrow=False)
    assert no_tol["status"] == UNDET and "명목" in no_tol["detail"] and "worst_mm" not in no_tol
    no_src = check_pair(box("A"), box("I", x=11.5), {**FULL, "min_source": ""}, narrow=False)
    assert no_src["status"] == CLEAR and "출처" in no_src["detail"]
    # 공차 출처가 없으면 공차로 판정을 보류하지 않는다: 명목 겹침은 그대로 간섭
    assert check_pair(box("A"), box("M", x=9.8), {**FULL, "tolerance_source": ""}, narrow=False)["status"] == INTERFERE
    touch = check_pair(box("A"), box("F", x=10), FULL, narrow=False)
    assert "옆면" in touch["detail"] and "기준 0.50 mm에는 못 미칩니다" in touch["detail"]


def test_shape_errors_and_unsupported_are_named():
    bad = {
        "높이 0": box("X", h=0), "음수 폭": box("X", sx=-1), "숫자 아님": box("X", sy="abc"),
        "오목": S("X", kind="prism", points=[[0, 0], [4, 0], [1, 1], [0, 4]], height=1),
        "별": S("X", kind="prism", points=[[0, 3], [1.76, -2.43], [-2.85, 0.93], [2.85, 0.93], [-1.76, -2.43]], height=1),
        "겹친 점": S("X", kind="prism", points=[[0, 0], [0, 0], [1, 0], [0, 1]], height=1),
        "꼭짓점 둘": S("X", kind="prism", points=[[0, 0], [1, 0]], height=1),
    }
    for name, s in bad.items():
        code, why = validate(s["spec"])
        assert code == INVALID and why, name
        r = check_pair(box("A"), s, FRAME)
        assert r["status"] == INVALID and r["failed"] == "X" and "volume_mm3" not in r, name
    na = {"STEP": S("X", kind="step", file="합성.step"), "X축 회전": box("X", rx_deg=90), "인치": box("X", unit="in"), "단위 없음": box("X", unit="")}
    for name, s in na.items():
        assert validate(s["spec"])[0] == UNSUPPORTED, name
        assert check_pair(box("A"), s, FRAME)["status"] == UNSUPPORTED, name
    assert "STEP" in validate(na["STEP"]["spec"])[1] and "X · Y축" in validate(na["X축 회전"]["spec"])[1]
    with pytest.raises(ValueError):
        clean_spec({"kind": "sphere", "name": "x"})
    with pytest.raises(ValueError):
        clean_spec({"kind": "box", "name": " "})


def test_fingerprint_ignores_name_and_source_only():
    a = clean_spec({"kind": "box", "name": "가", "unit": "mm", "size_x": 1, "size_y": 1, "height": 1, "source": "합성 1"})
    b = {**a, "name": "나", "source": "합성 2"}
    c = {**a, "x": 0.5}
    assert fingerprint(a) == fingerprint(b) != fingerprint(c)


def _inside(spec: dict, X, Y, Z):
    kind, g = footprint(spec)
    z0, z1 = zrange(spec)
    ok = (Z >= z0) & (Z <= z1)
    if kind == "circle":
        return ok & ((X - g[0]) ** 2 + (Y - g[1]) ** 2 <= g[2] ** 2)
    for i in range(len(g)):
        a, b = g[i], g[(i + 1) % len(g)]
        ok &= (b[0] - a[0]) * (Y - a[1]) - (b[1] - a[1]) * (X - a[0]) >= 0
    return ok


@pytest.mark.parametrize("a,b", [
    (box("A", rz_deg=17), cyl("C", d=7, x=4, y=2, z=1)),
    (S("P", kind="prism", points=[[0, 0], [6, 0], [7, 4], [2, 6]], height=4, rz_deg=-30), box("B", sx=5, sy=8, h=6, x=3, y=1, z=2)),
    (cyl("C1", d=6), cyl("C2", d=5, x=3.5, y=1, z=2)),
])
def test_volume_agrees_with_independent_grid(a, b):
    """해석식과 독립인 균일 격자 표본(이 시험에서만 씀). 제품 판정에는 쓰지 않는다."""
    r = check_pair(a, b, FRAME, narrow=False)
    n = 160
    xs, ys, zs = np.linspace(-8, 12, n), np.linspace(-8, 12, n), np.linspace(-1, 8, 60)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
    both = _inside(a["spec"], X, Y, Z) & _inside(b["spec"], X, Y, Z)
    cell = (xs[1] - xs[0]) * (ys[1] - ys[0]) * (zs[1] - zs[0])
    est = both.sum() * cell
    assert r["status"] == INTERFERE and r["volume_mm3"] == pytest.approx(est, rel=0.04)


def test_broad_phase_report_and_summary():
    solids = {s["id"]: s for s in (box("A"), box("B", x=8), box("Z", x=100), S("Q", kind="step", file="합성.step"), box("W", h=-1))}
    res = run(solids, pairs_of(list(solids)), FULL)
    assert len(res["rows"]) == 10
    far = [r for r in res["rows"] if r["status"] == FAR]
    assert far and all(r["aabb_gap_mm"] >= 0.5 + 0.3 + 1.0 for r in far) and "volume_mm3" not in far[0]
    assert res["rows"][0]["status"] == INVALID  # 사람이 볼 줄이 먼저
    rep = res["report"]
    assert rep["tool"].startswith("RD-AX 정적 겹침 계산") and "메시 미사용" in rep["tool"] and rep["eps_mm"] == 1e-3
    assert {e["label"] for e in rep["excluded"]} == {"Q", "W"} and len(rep["failed"]) == 7
    assert rep["rules"]["tolerance_source"] == "합성 공차표 T-1"
    assert res["summary"].endswith("정적 3D 겹침 · 최단거리만 계산. 삽입 경로 · 조립 순서 · 공구 공간 · 변형 · 실물 조립 미확인")
    assert "간섭 1" in res["summary"] and "후보 제외" in res["summary"]
    with pytest.raises(ValueError):
        pairs_of([], [["A", "A"]])


# ================================================================ 탭 · 코파일럿 목록 (추가 과제 탭)
def test_new_tab_is_in_the_single_list():
    s = copilot_surfaces.surface("project", "solid")
    assert s and s.label == "정밀 검사" and "solid_check" in s.selectable and s.perm == "view_artifacts" and not s.idea_ok
    assert copilot_surfaces.PROJECT_TAB_IDS.index("solid") == copilot_surfaces.PROJECT_TAB_IDS.index("design") + 1
    assert "삽입 경로" in copilot_surfaces.go_check("project", "solid").answer
    assert "solid" not in copilot_surfaces.open_tabs(lambda p: True, idea=True)
    assert "solid" not in copilot_surfaces.open_tabs(lambda p: p != "view_artifacts")


# ================================================================ 주소 · 기록 · 재검사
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


U = f"/api/projects/{P}"
BOARD = {"kind": "box", "name": "합성 보드", "unit": "mm", "size_x": 10, "size_y": 10, "height": 1.6, "source": "합성 시안 A"}
BOSS = {"kind": "cylinder", "name": "합성 보스", "unit": "mm", "diameter": 4, "height": 5, "x": 6, "z": -2, "source": "합성 시안 A"}
RULES = {"frame_ok": True, "tolerance_mm": "0.10", "tolerance_source": "합성 공차표 T-1", "min_clear_mm": "0.50", "min_source": "합성 기준 C-1"}


def test_register_check_record_and_recheck_after_peer_change(client):
    a = ok(client.post(f"{U}/solids", headers=H[KIM], json=BOARD))["solid"]
    b = ok(client.post(f"{U}/solids", headers=H[KIM], json=BOSS))["solid"]
    assert (a["label"], b["label"], a["version"], a["check"]["status"]) == ("S1", "S2", 1, "ready")
    pv = ok(client.post(f"{U}/solids/preview", headers=H[LEE], json={"solids": [a["id"], b["id"]], "rules": RULES}))
    row = pv["result"]["rows"][0]
    assert row["status"] == INTERFERE and row["volume_mm3"] == pytest.approx(SEG / 5 * 1.6, abs=1e-3) and len(pv["views"]) == 2
    assert ok(client.get(f"{U}/solids", headers=H[KIM]))["checks"] == []  # 미리보기는 저장하지 않는다

    rid = {"X-Request-Id": "req-solid-0001"}
    first = ok(client.post(f"{U}/solid-checks", headers={**H[KIM], **rid}, json={"solids": [a["id"], b["id"]], "rules": RULES}))
    again = ok(client.post(f"{U}/solid-checks", headers={**H[KIM], **rid}, json={"solids": [a["id"], b["id"]], "rules": RULES}))
    ck = first["check"]
    assert ck["label"] == "CK-1" and again["repeated"] and again["check"]["id"] == ck["id"]
    assert first["now"]["state"]["state"] == "valid" and ck["snapshot"]["solids"][a["id"]]["version"] == 1

    # 이름 · 출처만 바뀌면 그대로 유효
    a2 = ok(client.put(f"{U}/solids/{a['id']}", headers=H[LEE], json={"spec": {**BOARD, "name": "합성 보드 새 이름"}, "base_version": 1}))["solid"]
    assert a2["version"] == 2
    assert ok(client.get(f"{U}/solid-checks/{ck['id']}", headers=H[KIM]))["now"]["state"]["state"] == "valid"
    # 읽은 판이 낡았으면 덮지 않는다
    assert client.put(f"{U}/solids/{a['id']}", headers=H[KIM], json={"spec": BOARD, "base_version": 1}).status_code == 409
    # 동료가 보스를 옮김 → 다시 확인 → 재검사에서 앞 판정을 거둔다
    ok(client.put(f"{U}/solids/{b['id']}", headers=H[LEE], json={"spec": {**BOSS, "x": 8.0}, "base_version": 1}))
    now = ok(client.get(f"{U}/solid-checks/{ck['id']}", headers=H[KIM]))
    assert now["now"]["state"]["state"] == "recheck" and now["now"]["state"]["changed"][0]["label"] == "S2"
    assert now["now"]["result"]["rows"][0]["status"] == OK and now["check"]["snapshot"]["result"]["rows"][0]["status"] == INTERFERE
    re = ok(client.post(f"{U}/solid-checks/{ck['id']}/recheck", headers=H[KIM], json={}))
    assert re["check"]["label"] == "CK-2" and re["check"]["supersedes"] == ck["id"]
    assert re["withdrawn"] == ["CK-1의 S1 · S2 판정(간섭)을 거둡니다. 지금은 여유 충족입니다."]
    assert client.post(f"{U}/solid-checks/{ck['id']}/recheck", headers=H[KIM], json={}).status_code == 409
    lst = ok(client.get(f"{U}/solids", headers=H[KIM]))["checks"]
    assert [c["label"] for c in lst] == ["CK-2", "CK-1"] and lst[1]["state"]["state"] == "superseded"

    # 솔리드를 지우면 그 기록은 노출을 멈추고 재검사를 받지 않는다
    ok(client.delete(f"{U}/solids/{b['id']}", headers=H[KIM]))
    gone = ok(client.get(f"{U}/solid-checks/{re['check']['id']}", headers=H[KIM]))["now"]
    assert gone["state"]["state"] == "gone" and "result" not in gone
    assert client.post(f"{U}/solid-checks/{re['check']['id']}/recheck", headers=H[KIM], json={}).status_code == 400


def test_bad_requests_and_rights(client):
    a = ok(client.post(f"{U}/solids", headers=H[KIM], json=BOARD))["solid"]
    bad = ok(client.post(f"{U}/solids", headers=H[KIM], json={**BOARD, "height": -1}))["solid"]  # 틀린 값도 저장해 까닭을 보인다
    assert bad["check"] == {"status": "invalid", "why": "높이가 0 보다 커야 합니다."}
    assert client.post(f"{U}/solids", headers=H[KIM], json={"kind": "torus", "name": "x"}).status_code == 400
    assert client.post(f"{U}/solids/preview", headers=H[KIM], json={"solids": [a["id"]]}).status_code == 400
    assert client.post(f"{U}/solids/preview", headers=H[KIM], json={"solids": [a["id"], "sbnone"]}).status_code == 404
    assert client.post(f"{U}/solids/preview", headers=H[KIM], json={"solids": [a["id"], bad["id"]], "rules": {"tolerance_mm": "-1"}}).status_code == 400
    r = ok(client.post(f"{U}/solids/preview", headers=H[KIM], json={"solids": [a["id"], bad["id"]], "rules": RULES}))
    assert r["result"]["rows"][0]["status"] == INVALID and r["result"]["report"]["excluded"][0]["label"] == "S2"

    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": False}}))
    assert ok(client.get(f"{U}/solids", headers=H[KIM]))["access"] == {"edit": False}
    ok(client.post(f"{U}/solids/preview", headers=H[KIM], json={"solids": [a["id"], bad["id"]], "rules": RULES}))  # 보기는 된다
    for call in (client.post(f"{U}/solids", headers=H[KIM], json=BOARD),
                 client.post(f"{U}/solid-checks", headers=H[KIM], json={"solids": [a["id"], bad["id"]], "rules": RULES}),
                 client.delete(f"{U}/solids/{a['id']}", headers=H[KIM])):
        assert call.status_code == 403
    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": True}}))
    ok(client.put(f"/api/admin/projects/{P}/private", headers=H[LEAD], json={"is_private": True}))
    assert client.get(f"{U}/solids", headers=H[LEE]).status_code == 403


# ================================================================ 코파일럿이 고른 기록을 다시 읽는다
class _Ctx:
    projects: list = []

    def visible(self, pid: str) -> bool:
        return pid == P

    def can(self, need: str) -> bool:
        return True

    def project_name(self, pid: str) -> str:
        return pid


def test_copilot_rereads_selected_check_with_its_limits(client):
    a = ok(client.post(f"{U}/solids", headers=H[KIM], json=BOARD))["solid"]
    b = ok(client.post(f"{U}/solids", headers=H[KIM], json=BOSS))["solid"]
    ck = ok(client.post(f"{U}/solid-checks", headers=H[KIM], json={"solids": [a["id"], b["id"]], "rules": RULES}))["check"]
    view = {"route": "project", "project_id": P, "project_tab": "solid",
            "selection": {"kind": "solid_check", "id": ck["id"], "tab": "solid", "text": "CK-1", "label": "CK-1"}}
    t = copilot_target.resolve(client.engine, _Ctx(), view, "이거 걸려?")["target"]
    assert t["verified"] and "S1 · S2 간섭" in t["text"] and "실물 조립 미확인" in t["text"] and "합성 공차표 T-1" in t["text"]
    assert "그대로 유효" in t["text"]
    ok(client.put(f"{U}/solids/{b['id']}", headers=H[LEE], json={"spec": {**BOSS, "x": 8.0}, "base_version": 1}))
    t2 = copilot_target.resolve(client.engine, _Ctx(), view, "이거 걸려?")["target"]
    assert "다시 확인" in t2["text"] and t2["rev"] != t["rev"]
    gone = {**view, "selection": {**view["selection"], "id": "cknone"}}
    assert copilot_target.resolve(client.engine, _Ctx(), gone, "이거?")["target"].get("gone")
