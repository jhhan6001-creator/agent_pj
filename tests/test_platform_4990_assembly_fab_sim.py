"""Platform 4.99.0 · Engine 4.35.0 · 조립 경로 · 제조 파일 · 시뮬레이션 확장 (RD-AX 5.0 작업 단위 20, ADR 101).

완료 조건(v1.2 16장 20행): 기준 데이터와 비교해 지원 형식별 한계 공개.
자료는 모두 합성이다. 솔리드 · 보드(FAB-REF-1) · 적층 · 모델 입력 · 기준 · 사람 이름은 시험용 값이며 실제 제품 · 도면 · 회로가 아니다.
기대값은 손으로 푼 식이고, 조립 경로는 정적 계산을 촘촘히 찍은 표본과, 시뮬레이션은 닫힌 식과 독립인 수치 적분과 한 번 더 대조한다.
"""
from __future__ import annotations

import base64
import math
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import fab_files as F
from core import sim_runs as SR
from core.api_server import create_app
from core.assembly_path import NOT_REVIEWED, SEATED, clean_steps, direction_of, moved, run, sweep
from core.planar_review import clean_rules
from core.solid_check import CLEAR, CONTACT, INTERFERE, OK, SHORT, UNDET, UNSUPPORTED, clean_spec, geometry

from .conftest import make_engine

FRAME = clean_rules({"frame_ok": True})
FULL = clean_rules({"frame_ok": True, "tolerance_mm": "0.10", "tolerance_source": "합성 공차표 T-2", "min_clear_mm": "0.30",
                    "min_source": "합성 기준 C-2"})


def S(i: str, **k) -> dict:
    return {"id": i, "label": i, "spec": clean_spec({"name": f"합성 {i}", "unit": "mm", **k})}


def box(i, sx, sy, h, **k):
    return S(i, kind="box", size_x=sx, size_y=sy, height=h, **k)


# 합성 조립: 바닥판 위 두 벽(안쪽 간격 10 mm), 그 사이로 폭 9 mm 블록을 위에서 넣는다
BASE = box("B", 30, 20, 2, z=-2)
WL, WR = box("WL", 2, 20, 10, x=-6), box("WR", 2, 20, 10, x=6)   # 안쪽 면 x = −5, +5, 높이 0–10
SOL = {s["id"]: s for s in (BASE, WL, WR,
                            box("K", 9, 10, 4),                  # 양쪽 0.5 mm
                            box("K2", 9, 10, 4, x=0.8),          # 오른쪽으로 0.8 mm 어긋남 → 끝에서 0.3 mm 겹침
                            box("K3", 10, 10, 4),                # 틈 0 → 벽에 맞닿은 채 미끄러짐
                            box("K4", 9.7, 10, 4),               # 양쪽 0.15 mm → 공차 0.10 안쪽 0.05 · 기준 0.30 미달
                            box("K5", 9.9, 10, 4),               # 양쪽 0.05 mm → 공차 끝에서 닿을 수 있음
                            box("LID", 14, 20, 1, z=10),         # 벽 위 뚜껑
                            box("TL", 1, 1, 6, x=-4.9, z=4),     # 공구 외곽: 벽 WL(−7..−5)과 0.1 mm 겹침
                            box("TG", 1, 1, 6, x=0, z=4),        # 공구 외곽: 여유 있음
                            S("CY", kind="cylinder", diameter=4, height=3, x=20, y=0, z=0),
                            S("ST", kind="step", file="합성.step"))}


def one(steps, fixed=("B", "WL", "WR"), rules=FULL):
    return run(SOL, clean_steps(steps), list(fixed), rules)["steps"]


def obs(step, label):
    return next(o for o in step["obstacles"] if o["label"] == label)


# ================================================================ 조립 경로: 손으로 푼 대조표
def test_vertical_insert_between_walls_hand_values():
    st = one([{"solid": "K", "direction": "-z", "travel_mm": 20}])[0]
    assert st["status"] == OK
    for w in ("WL", "WR"):
        o = obs(st, w)
        assert o["status"] == OK and o["min_mm"] == pytest.approx(0.5, abs=1e-4) and o["worst_mm"] == pytest.approx(0.4, abs=1e-4)
    b = obs(st, "B")
    assert b["status"] == SEATED and b["end_mm"] == pytest.approx(0.0, abs=1e-4)


def test_offset_block_hits_wall_top_at_hand_position():
    # 블록 바닥(z = 20 − u) 이 벽 위(z = 10)에 닿는 u = 10. 가장 깊은 겹침 = 0.8 − 0.5 = 0.3 mm
    st = one([{"solid": "K2", "direction": "-z", "travel_mm": 20}])[0]
    o = obs(st, "WR")
    assert st["status"] == INTERFERE and o["status"] == INTERFERE
    assert o["first_contact_mm"] == pytest.approx(10.0, abs=2e-3) and o["depth_mm"] == pytest.approx(0.3, abs=1e-4)
    assert "10.00 mm 민 곳(끝까지 10.00 mm)" in o["detail"] and "끝 위치에서도 겹칩니다" in o["detail"]
    assert obs(st, "WL")["min_mm"] == pytest.approx(1.3, abs=1e-4)


def test_slide_tolerance_boundary_frame_and_start_cases():
    slide = one([{"solid": "K3", "direction": "-z", "travel_mm": 20}])[0]
    o = obs(slide, "WR")
    assert o["status"] == CONTACT and o["first_contact_mm"] == pytest.approx(10.0, abs=2e-3) and "미끄러짐" in o["detail"]
    short = one([{"solid": "K4", "direction": "-z", "travel_mm": 20}])[0]
    assert short["status"] == SHORT and obs(short, "WL")["shortfall_mm"] == pytest.approx(0.15, abs=1e-4)
    near = one([{"solid": "K5", "direction": "-z", "travel_mm": 20}])[0]
    assert near["status"] == UNDET and "공차 합 0.10 mm 끝에서" in obs(near, "WL")["detail"]
    nofr = one([{"solid": "K", "direction": "-z", "travel_mm": 20}], rules=clean_rules({}))[0]
    assert nofr["status"] == UNDET and obs(nofr, "WL")["reference"] == CLEAR
    start = one([{"solid": "K2", "direction": "-z", "travel_mm": 2}])[0]  # 2 mm 만 물리면 출발부터 벽 안
    assert obs(start, "WR")["status"] == INTERFERE and obs(start, "WR")["where"] == "start"


def test_horizontal_insert_and_any_direction():
    # 벽 사이 통로로 옆(−y → +y)에서 민다. 블록은 z 0–4, 벽과 0.5 mm. 바닥판은 맞닿은 채 미끄러진다(안착 면이 아님)
    st = one([{"solid": "K", "direction": "+y", "travel_mm": 30}])[0]
    assert obs(st, "WL")["min_mm"] == pytest.approx(0.5, abs=1e-4) and obs(st, "B")["status"] == CONTACT
    assert direction_of([0, 0, -2])[0] == (0.0, 0.0, -1.0) and direction_of("위")[0] is None
    diag = one([{"solid": "K", "direction": [1, 0, -1], "travel_mm": 14.142135623730951}])[0]
    assert obs(diag, "WL")["status"] in (INTERFERE, UNDET)  # 대각선으로 들어오면 왼쪽 벽을 스친다


def test_order_tool_space_deform_and_missing_input():
    # 뚜껑을 먼저 놓으면 블록이 못 들어간다. 순서를 바꾸면 들어간다.
    lid_first = one([{"solid": "LID", "direction": "-z", "travel_mm": 5}, {"solid": "K", "direction": "-z", "travel_mm": 20}])
    assert lid_first[0]["status"] == OK and obs(lid_first[0], "WL")["status"] == SEATED
    assert lid_first[1]["status"] == INTERFERE and obs(lid_first[1], "LID")["first_contact_mm"] == pytest.approx(9.0, abs=2e-3)  # 24 − 4 − 11
    block_first = one([{"solid": "K", "direction": "-z", "travel_mm": 20}, {"solid": "LID", "direction": "-z", "travel_mm": 5}])
    assert block_first[0]["status"] == OK and "LID" not in {o["label"] for o in block_first[0]["obstacles"]}
    tight = one([{"solid": "K", "direction": "-z", "travel_mm": 20, "tool": "TL"}])[0]
    assert tight["status"] == INTERFERE and tight["tool"]["status"] == INTERFERE and tight["detail"].startswith("공구 공간")
    roomy = one([{"solid": "K", "direction": "-z", "travel_mm": 20, "tool": "TG"}])[0]
    assert roomy["tool"]["status"] != INTERFERE and "공구 접근 경로는 미확인" in roomy["tool"]["detail"]
    snap = one([{"solid": "K2", "direction": "-z", "travel_mm": 20, "deform": True}])[0]
    assert snap["status"] == NOT_REVIEWED and "수치 참고: 간섭" in snap["detail"]
    assert one([{"solid": "K", "travel_mm": 20}])[0]["status"] == NOT_REVIEWED  # 입력이 없으면 미검토(14.3)
    assert one([{"solid": "K", "direction": "-z"}])[0]["status"] == NOT_REVIEWED
    assert one([{"solid": "K", "direction": "-z", "travel_mm": 20, "rotate_deg": 90}])[0]["status"] == UNSUPPORTED
    assert one([{"solid": "ST", "direction": "-z", "travel_mm": 20}])[0]["status"] == UNSUPPORTED
    with pytest.raises(ValueError):
        clean_steps([{"solid": "K"}, {"solid": "K"}])
    res = run(SOL, clean_steps([{"solid": "K", "direction": "-z", "travel_mm": 20}]), ["B", "WL", "WR"], FULL)
    assert res["summary"].endswith("회전하며 넣기 · 변형(스냅핏 · 압입) · 공구 접근 경로 · 힘 · 마찰 · 실물 조립 미확인")


def _signed(a, b):
    g = geometry(a, b)
    return -g["depth_mm"] if (g["volume_mm3"] or 0) > 0 else g["distance_mm"]


@pytest.mark.parametrize("mover,obstacle,d,L", [
    ("K2", "WR", (0.0, 0.0, -1.0), 20.0),
    ("K", "WL", (1 / math.sqrt(2), 0.0, -1 / math.sqrt(2)), 14.142135623730951),
    ("CY", "WR", (-1.0, 0.0, 0.0), 14.0),     # 원기둥을 옆에서 벽으로 민다
])
def test_path_agrees_with_dense_static_samples(mover, obstacle, d, L):
    """경로 계산을 단위 17 의 정적 계산으로 2,000 칸 찍은 표본과 대조한다(표본은 해석식과 독립인 걸음)."""
    a, b = SOL[mover]["spec"], SOL[obstacle]["spec"]
    s = sweep(a, b, d, L)
    n = 2000
    gs = [(L * i / n, _signed(moved(a, [d[0] * (L * i / n - L), d[1] * (L * i / n - L), d[2] * (L * i / n - L)]), b)) for i in range(n + 1)]
    assert s["min_mm"] == pytest.approx(min(g for _, g in gs), abs=2e-3)
    hit = next((u for u, g in gs if g <= 1e-3), None)
    if hit is None:
        assert s["first_contact_mm"] is None
    else:
        assert s["first_contact_mm"] == pytest.approx(hit, abs=L / n + 2e-3)


# ================================================================ 제조 파일: 합성 기준 자료 FAB-REF-1
REF = Path(__file__).parent / "fixtures" / "fab_ref1"
STACK = {"layers": [{"name": n, "kind": k, "thickness_mm": t} for n, k, t in [
    ("윗면 마스크", "mask", .02), ("L1", "copper", .035), ("PP1", "prepreg", .21), ("L2", "copper", .035), ("코어", "core", 1.0),
    ("L3", "copper", .035), ("PP2", "prepreg", .21), ("L4", "copper", .035), ("아랫면 마스크", "mask", .02)]],
    "declared_mm": 1.6, "declared_source": "합성 적층 S-1", "source": "합성 적층표"}


def ref_files():
    return [{"name": p.name, "text": p.read_text(encoding="utf-8")} for p in sorted(REF.iterdir())]


def test_fab_ref1_matches_hand_values():
    r = F.read(ref_files(), stackup=STACK, rules={"min_edge_mm": "1.2", "min_edge_source": "합성 기준 E-1"})
    by = {f["name"]: f for f in r["files"]}
    prof = by["ref1-profile.gbr"]
    assert prof["function"]["role"] == "profile" and prof["counts"] == {**prof["counts"], "draw": 8, "arc": 4, "flash": 0}
    assert prof["extent"]["x"] == [-0.05, 40.05] and prof["extent"]["y"] == [-0.05, 30.05]  # 선폭 0.1 mm 의 절반씩
    l1 = by["ref1-L1.gbr"]
    assert l1["function"] == {"role": "copper", "raw": "Copper,L1,Top", "layer": 1, "side": "top"} and l1["counts"]["flash"] == 9
    assert l1["extent"]["x"] == [9.2, 39.3] and l1["extent"]["y"] == [4.5, 20.8]
    assert by["ref1-L2.gbr"]["counts"]["region"] == 1 and by["ref1-L2.gbr"]["extent"]["w_mm"] == 38.0
    pth, npth = by["ref1-PTH.drl"], by["ref1-NPTH.drl"]
    assert [(t["tool"], t["diameter_mm"], t["holes"]) for t in pth["tools"]] == [("T1", 0.8, 6), ("T2", 1.0, 2)]
    assert npth["tools"] == [{"tool": "T1", "diameter_mm": 3.175, "holes": 4, "slots": 0}]
    assert npth["extent"]["x"] == [pytest.approx(5.08 - 1.5875), pytest.approx(35.56 + 1.5875)]  # INCH TZ 2:4 → 0.2 · 1.4 in
    assert all(not f["unsupported"] and not f["asks"] for f in r["files"])
    c = {(x["check"], x.get("layer")): x for x in r["checks"]}
    board = c[("외곽", None)]
    assert board["status"] == "closed" and board["board"]["w_mm"] == 40.0 and board["board"]["h_mm"] == 30.0
    assert board["area_mm2"] == pytest.approx(1200 - 4 * (4 - math.pi), abs=0.01)  # 모서리 R2 네 개
    assert c[("드릴 위치", None)]["status"] == "inside"
    edge = c[("구멍 가장자리", None)]
    assert edge["status"] == "short" and edge["min_edge_mm"] == pytest.approx(1.0) and "0.200 mm 짧습니다" in edge["detail"]
    assert c[("도금 구멍 · 패드", "ref1-L1.gbr")]["status"] == "aligned"
    l4 = c[("도금 구멍 · 패드", "ref1-L4.gbr")]
    assert l4["status"] == "offset" and l4["missing"] == 1 and "0.050 mm" in l4["detail"]   # 합성으로 0.05 mm 어긋낸 패드
    assert c[("도금 구멍 · 패드", "ref1-L2.gbr")]["status"] == "undetermined"
    assert c[("동박 층 수", None)]["status"] == "match"
    assert r["stackup"]["status"] == "match" and r["stackup"]["sum_mm"] == pytest.approx(1.6)


def test_fab_asks_instead_of_guessing():
    g = "%FSLAX36Y36*%\nD10*\nX1000000Y1000000D03*\nM02*\n"          # 단위 없음
    r = F.read([{"name": "a.gbr", "text": g}])
    assert r["files"][0]["extent"] is None and any("단위(MO)" in a for a in r["files"][0]["asks"])
    d = "M48\nMETRIC\nT1C0.800\n%\nT1\nX010000Y020000\nM30\n"           # 소수점 없는 좌표 · 0 생략 선언 없음
    e = F.read([{"name": "b.drl", "text": d}])["files"][0]
    assert e["coords_ok"] is False and e["extent"] is None and e["counts"]["holes"] == 1
    lz = F.read([{"name": "c.drl", "text": "M48\nMETRIC,LZ,000.000\nT1C0.800\n%\nT1\nX01Y02\nM30\n"}])["files"][0]
    assert lz["extent"]["x"] == [pytest.approx(10 - 0.4), pytest.approx(10 + 0.4)]   # LZ(앞 0 유지 · 뒤 0 생략): X01 → 010000 → 10.000 mm
    macro = "%FSLAX36Y36*%\n%MOMM*%\n%AMTHERM*1,1,1.5,0,0*%\n%ADD20THERM*%\n%SRX2Y1I5J0*%\nD20*\nX0Y0D03*\nG74*\nM02*\n"
    m = F.read([{"name": "m.gbr", "text": macro}])["files"][0]
    assert m["extent_reliable"] is False and {"조리개 매크로 정의(AM)", "단계 반복(SR)", "단일 사분면 원호(G74)"} <= set(m["unsupported"])
    no_role = F.read([{"name": "outline-edge.gbr", "text": "%FSLAX36Y36*%\n%MOMM*%\n%ADD10C,0.1*%\nD10*\nX0Y0D02*\nX1000000Y0D01*\nM02*\n"}])
    assert no_role["checks"][0]["detail"].startswith("외곽 층(TF.FileFunction,Profile)이 없어")  # 파일 이름으로 정하지 않는다
    with pytest.raises(ValueError):
        F.read([])
    with pytest.raises(ValueError):
        F.read([{"name": "x", "text": "a"}], stackup={"layers": [{"kind": "metal", "thickness_mm": 1}]})


def _cube_tris(s=10.0, drop=0):
    v = [(0, 0, 0), (s, 0, 0), (s, s, 0), (0, s, 0), (0, 0, s), (s, 0, s), (s, s, s), (0, s, s)]
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return [tuple(v[i] for i in t) for t in f[drop:]]


def test_stl_step_and_sniffing():
    asc = "solid 합성\n" + "".join("facet normal 0 0 0\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in t) + "endloop\nendfacet\n"
                                   for t in _cube_tris()) + "endsolid\n"
    a = F.read([{"name": "cube.stl", "text": asc}])["files"][0]
    assert (a["kind"], a["counts"]["triangles"], a["closed"], a["oriented"], a["volume"]) == ("stl", 12, True, True, 1000.0)
    assert any("단위가 없습니다" in x for x in a["asks"])
    tris = _cube_tris()
    blob = b"\0" * 80 + struct.pack("<I", len(tris)) + b"".join(struct.pack("<12fH", 0, 0, 0, *[c for p in t for c in p], 0) for t in tris)
    b = F.read([{"name": "cube-bin.stl", "base64": base64.b64encode(blob).decode()}])["files"][0]
    assert (b["format"], b["volume"], b["extent"]["z"]) == ("binary", 1000.0, [0.0, 10.0])
    opened = F.parse_stl(("solid o\n" + "".join("facet normal 0 0 0\nouter loop\n" + "".join(f"vertex {x} {y} {z}\n" for x, y, z in t)
                                                 + "endloop\nendfacet\n" for t in _cube_tris(drop=2)) + "endsolid\n").encode())
    assert opened["closed"] is False and opened["volume"] is None and opened["counts"]["open_edges"] == 4
    for schema, ap, unit in (("CONFIG_CONTROL_DESIGN", "AP203", "#5=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.));"),
                             ("AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }", "AP214", "#5=(CONVERSION_BASED_UNIT('INCH',#6)LENGTH_UNIT()NAMED_UNIT(#7));"),
                             ("AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF", "AP242", "")):
        txt = (f"ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('{schema}'));\nENDSEC;\nDATA;\n{unit}\n#10=MANIFOLD_SOLID_BREP('',#11);\n"
               "#12=ADVANCED_FACE('',(#13),#14,.T.);\nENDSEC;\nEND-ISO-10303-21;\n")
        s = F.read([{"name": "part.step", "text": txt}])["files"][0]
        assert s["ap"] == ap and s["counts"]["solids"] == 1 and s["counts"]["faces"] == 1 and s["geometry"].startswith("계산 불가")
        assert s["unit"] == {"AP203": "mm", "AP214": "in", "AP242": ""}[ap]
    assert F.sniff(b"0\nSECTION\n2\nHEADER\n") == "dxf" and F.sniff(b"hello") == "unknown"


def test_limits_table_is_published_for_each_format():
    kinds = [x["kind"] for x in F.LIMITS]
    assert kinds == ["gerber", "excellon", "stackup", "stl", "step", "dxf"]
    for x in F.LIMITS:
        assert x["reads"] and x["not_read"] and x["checked_with"]
    assert any("간섭" in t for t in next(x for x in F.LIMITS if x["kind"] == "stl")["not_read"])


# ================================================================ 시뮬레이션 범위 실행
FOSTER = {"model_id": "MODEL_THERMAL_FOSTER_V1", "inputs": {"p_w": 2, "rth_cw": 10, "tau_s": 30, "t_amb_c": 25},
          "sweep": {"key": "duration_s", "start": 0, "stop": 120, "steps": 13}, "criterion": {"op": "<=", "limit": 40, "source": "합성 기준 TH-1"}}
RC = {"model_id": "MODEL_RC_DEBOUNCE_V1", "inputs": {"r_ohm": 10000, "c_nf": 100, "v_supply_v": 3.3},
      "sweep": {"key": "vih_v", "start": 1.0, "stop": 3.5, "steps": 6}, "criterion": {"op": "<=", "limit": 0.001, "source": "합성 기준 D-1"}}


def test_sim_boundary_failures_and_independent_reference():
    f = SR.run(SR.clean(FOSTER))
    assert f["bounds"][0]["x"] == pytest.approx(30 * math.log(4), abs=1e-6)       # 25 + 20(1 − e^(−t/30)) = 40
    assert f["reference"]["ok"] is True and f["reference"]["max_rel_err"] < 1e-9
    assert [r["status"] for r in f["rows"][:5]] == ["pass"] * 5 and f["rows"][5]["status"] == "fail"
    r = SR.run(SR.clean(RC))
    assert r["bounds"][0]["x"] == pytest.approx(3.3 * (1 - math.exp(-1)), abs=1e-6)  # RC = 1 ms → t = 1 ms 인 문턱
    assert r["failures"] == 1 and r["rows"][-1]["status"] == "failed" and "공급 전압 이상" in r["rows"][-1]["why"]
    assert r["reference"]["ok"] is True
    nosrc = SR.run(SR.clean({**FOSTER, "criterion": {"op": "<=", "limit": 40}}))
    assert not nosrc["criterion_used"] and all(x["status"] == "computed" for x in nosrc["rows"]) and "출처가 없어" in nosrc["summary"]
    miss = SR.run(SR.clean({"model_id": "MODEL_RC_DEBOUNCE_V1", "inputs": {"r_ohm": 1}}))
    assert miss["status"] == "missing_inputs" and miss["missing"] == ["c_nf", "v_supply_v", "vih_v"]
    cut = SR.run(SR.clean({"model_id": "MODEL_LOAD_CUTOFF_V1", "inputs": {"debounce_s": 0.01, "fw_tick_s": 0.001, "driver_off_s": 0.0002}}))
    assert cut["rows"][0]["y"] == pytest.approx(0.0112) and cut["reference"]["ok"] is None
    assert SR.run(SR.clean({"model_id": "MODEL_RF_GAN_HB_V1", "inputs": {}}))["status"] == "unsupported"
    with pytest.raises(ValueError):
        SR.clean({**FOSTER, "sweep": {"key": "없는칸", "start": 0, "stop": 1}})


def test_sim_ngspice_is_not_faked(monkeypatch):
    monkeypatch.setattr(SR.shutil, "which", lambda name: None)
    out = SR.run(SR.clean({"model_id": "MODEL_NGSPICE_TRAN_V1", "inputs": {}}))
    assert out["status"] == "tool_required" and out["rows"] == []
    row = next(m for m in SR.limits() if m["model_id"] == "MODEL_NGSPICE_TRAN_V1")
    assert row["sweep"] is False and row["tool_present"] is False and "실행 불가" in row["limit"]


# ================================================================ 주소
P = "p20"
LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, LEE)}
U = f"/api/projects/{P}"


@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김기구", role="member", discipline="me")
    engine.ops.upsert_user(LEE, display_name="이회로", role="member", discipline="hw")
    engine.bb.get_project(P, "합성 과제")
    with TestClient(create_app(engine)) as c:
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


def add(c, **k):
    return ok(c.post(f"{U}/solids", headers=H[KIM], json={"unit": "mm", "source": "합성 시안", **k}))["solid"]


def test_api_assembly_record_state_and_rights(client):
    wall = add(client, kind="box", name="합성 벽", size_x=2, size_y=20, height=10, x=6)
    blk = add(client, kind="box", name="합성 블록", size_x=9, size_y=10, height=4, x=0.8)
    steps = [{"solid": blk["id"], "direction": "-z", "travel_mm": 20}]
    rules = {"frame_ok": True, "tolerance_mm": "0.1", "tolerance_source": "합성 T", "min_clear_mm": "0.3", "min_source": "합성 C"}
    pv = ok(client.post(f"{U}/assembly-paths/preview", headers=H[LEE], json={"steps": steps, "fixed": [wall["id"]], "rules": rules}))
    assert pv["result"]["steps"][0]["status"] == INTERFERE
    assert ok(client.get(f"{U}/assembly-paths", headers=H[KIM]))["paths"] == []          # 미리보기는 저장하지 않는다
    rid = {"X-Request-Id": "req-path-0001"}
    body = {"steps": steps, "fixed": [wall["id"]], "rules": rules}
    first = ok(client.post(f"{U}/assembly-paths", headers={**H[KIM], **rid}, json=body))
    again = ok(client.post(f"{U}/assembly-paths", headers={**H[KIM], **rid}, json=body))
    ap = first["path"]
    assert ap["label"] == "AP-1" and again["repeated"] and again["path"]["id"] == ap["id"] and first["now"]["state"]["state"] == "valid"
    ok(client.put(f"{U}/solids/{blk['id']}", headers=H[LEE], json={"spec": {"kind": "box", "name": "합성 블록", "unit": "mm", "size_x": 9,
                                                                           "size_y": 10, "height": 4, "x": 0}, "base_version": 1}))
    now = ok(client.get(f"{U}/assembly-paths/{ap['id']}", headers=H[KIM]))
    assert now["now"]["state"]["state"] == "recheck" and now["now"]["result"]["steps"][0]["status"] == OK
    assert now["path"]["snapshot"]["result"]["steps"][0]["status"] == INTERFERE          # 당시 기록은 그대로
    ok(client.delete(f"{U}/solids/{wall['id']}", headers=H[KIM]))
    assert ok(client.get(f"{U}/assembly-paths/{ap['id']}", headers=H[KIM]))["now"]["state"]["state"] == "gone"
    assert client.post(f"{U}/assembly-paths/preview", headers=H[KIM], json={"steps": [{"solid": "sbnone"}]}).status_code == 404
    assert client.post(f"{U}/assembly-paths/preview", headers=H[KIM], json={"steps": []}).status_code == 400
    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": False}}))
    assert client.post(f"{U}/assembly-paths", headers=H[KIM], json=body).status_code == 403
    assert client.post(f"{U}/sim-runs", headers=H[KIM], json=FOSTER).status_code == 403
    ok(client.post(f"{U}/assembly-paths/preview", headers=H[KIM], json={"steps": [{"solid": blk["id"], "direction": "-z", "travel_mm": 20}]}))
    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": True}}))
    ok(client.put(f"/api/admin/projects/{P}/private", headers=H[LEAD], json={"is_private": True}))
    assert client.get(f"{U}/assembly-paths", headers=H[LEE]).status_code == 403
    assert client.post(f"{U}/fab/read", headers=H[LEE], json={"files": ref_files()}).status_code == 403


def test_api_fab_read_is_not_stored_and_limits_are_public_in_project(client):
    lim = ok(client.get(f"{U}/fab/formats", headers=H[LEE]))
    assert [x["kind"] for x in lim["limits"]][:2] == ["gerber", "excellon"]
    r = ok(client.post(f"{U}/fab/read", headers=H[LEE], json={"files": ref_files(), "stackup": STACK}))
    assert len(r["files"]) == 7 and r["stackup"]["status"] == "match" and "DRC" in r["summary"]
    assert all("_flashes" not in f and "_holes" not in f for f in r["files"])                # 내부 좌표 목록은 내보내지 않는다
    assert client.post(f"{U}/fab/read", headers=H[LEE], json={"files": []}).status_code == 400


def test_api_sim_record_and_rerun_reproduces(client):
    models = ok(client.get(f"{U}/sim-runs", headers=H[KIM]))["models"]
    assert {m["model_id"] for m in models if m["sweep"]} == {"MODEL_THERMAL_FOSTER_V1", "MODEL_RC_DEBOUNCE_V1", "MODEL_LOAD_CUTOFF_V1"}
    pv = ok(client.post(f"{U}/sim-runs/preview", headers=H[LEE], json=RC))
    assert pv["result"]["failures"] == 1 and ok(client.get(f"{U}/sim-runs", headers=H[KIM]))["runs"] == []
    rid = {"X-Request-Id": "req-sim-0001"}
    first = ok(client.post(f"{U}/sim-runs", headers={**H[KIM], **rid}, json=FOSTER))
    again = ok(client.post(f"{U}/sim-runs", headers={**H[KIM], **rid}, json=FOSTER))
    run1 = first["run"]
    assert run1["label"] == "SIM-1" and again["repeated"] and run1["result"]["bounds"][0]["x"] == pytest.approx(30 * math.log(4), abs=1e-6)
    re = ok(client.post(f"{U}/sim-runs/{run1['id']}/rerun", headers=H[LEE], json={}))
    assert re["run"]["label"] == "SIM-2" and re["same"] and re["run"]["rerun_of"] == run1["id"] and re["diff"] == []
    assert client.post(f"{U}/sim-runs", headers=H[KIM], json={"model_id": "MODEL_RC_DEBOUNCE_V1", "inputs": {}}).status_code == 400
    assert client.get(f"{U}/sim-runs/simnone", headers=H[KIM]).status_code == 404
