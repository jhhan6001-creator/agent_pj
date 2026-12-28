"""Platform 4.22.0: PCB 외곽 · 홀과 하우징 평면 도면의 정합 검사 (계획안 6장).

순서: 단위 확인 → 원본 검사(열린 윤곽 · 갈림점 · 읽지 못한 도형) → 기준 맞추기 → 홀 편차 · 외곽 간격 → 판정.
- 정렬은 회전 · 이동 · 앞뒤 반전만 쓴다. 확대 · 축소와 국소 변형은 하지 않는다.
- 대칭이라 앞뒤 · 방향이 둘 이상 같게 맞으면 고르지 않고 「방향 확인 필요」로 묻는다.
- 판정 기준(최소 간격 · 홀 편차 · 공차)이 없으면 값만 보이고 미판정으로 둔다. 기준값 근처(계산 허용오차 안)도 미판정.
- 거리는 원본 선분 · 호에서 계산한다. 화면용 다각형으로 합격을 정하지 않는다.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Any, Optional

from .dxf2d import EPS_MM, Circle, Drawing, Loop, Xform, prim_json, set_distance

PASS, FAIL, UNDET, NA = "pass", "fail", "undetermined", "na"
STATUS_KO = {PASS: "적합", FAIL: "부적합", UNDET: "미판정", NA: "해당 없음"}
RULE_VERSION = "board-fit-1"
ALIGN_CAPTURE_MM = 1.0  # 이 거리 안의 원을 같은 체결 위치로 본다(편차는 따로 보고)
ALIGN_EXACT_MM = 0.05  # 기준점으로 쓰는 일치 거리
DEFAULT_RESIDUAL_MAX_MM = 0.05
MAX_CANDIDATES = 4000  # 하우징에 원이 아주 많을 때 계산 시간을 묶는다


@dataclass
class Rules:
    min_edge_clearance_mm: Optional[float] = None
    hole_offset_max_mm: Optional[float] = None
    assembly_tol_mm: Optional[float] = None
    housing_tol_mm: Optional[float] = None
    align_residual_max_mm: float = DEFAULT_RESIDUAL_MAX_MM
    source: str = ""

    @classmethod
    def from_dict(cls, d: Optional[dict[str, Any]]) -> "Rules":
        d = d or {}

        def num(k: str) -> Optional[float]:
            v = d.get(k)
            if v in (None, ""):
                return None
            f = float(v)
            if not math.isfinite(f) or f < 0:
                raise ValueError(f"{k} 는 0 이상의 수여야 합니다.")
            return f
        res = num("align_residual_max_mm")
        return cls(num("min_edge_clearance_mm"), num("hole_offset_max_mm"), num("assembly_tol_mm"), num("housing_tol_mm"),
                   DEFAULT_RESIDUAL_MAX_MM if res is None else res, str(d.get("source") or "")[:200])

    def as_dict(self) -> dict[str, Any]:
        return {"min_edge_clearance_mm": self.min_edge_clearance_mm, "hole_offset_max_mm": self.hole_offset_max_mm,
                "assembly_tol_mm": self.assembly_tol_mm, "housing_tol_mm": self.housing_tol_mm,
                "align_residual_max_mm": self.align_residual_max_mm, "source": self.source}


def worst_case_gap(nominal: float, tolerances: list[float]) -> float:
    """독립적으로 불리한 방향이 모두 겹치는 단순 일축 조건의 최소 예상 간격."""
    return nominal - sum(abs(t) for t in tolerances)


@dataclass
class Features:
    outline: Optional[Loop]
    holes: list[Circle]
    loops: list[Loop]
    circles: list[Circle]
    notes: list[str] = field(default_factory=list)


def to_mm(dw: Drawing, mm_per_unit: float) -> Drawing:
    m = Xform(scale=mm_per_unit)
    out = Drawing(units_code=4, loops=[lp.transformed(m) for lp in dw.loops], circles=[c.transformed(m) for c in dw.circles],
                  open_chains=dw.open_chains, branch_points=[m.apply(p) for p in dw.branch_points], skipped=dw.skipped,
                  skipped_layers=dw.skipped_layers, layers=dw.layers, duplicates=dw.duplicates)
    for ch in out.open_chains:
        ch["gap_mm"] = round(ch["gap"] * mm_per_unit, 6)
        ch["start_mm"] = [round(v * mm_per_unit, 6) for v in ch["start"]]
        ch["end_mm"] = [round(v * mm_per_unit, 6) for v in ch["end"]]
    return out


def board_features(dw: Drawing) -> Features:
    """가장 넓은 닫힌 윤곽을 기판 외곽으로, 그 안의 원을 홀로 본다."""
    if not dw.loops:
        return Features(None, [], [], dw.circles, ["닫힌 외곽선이 없습니다."])
    outline = max(dw.loops, key=lambda lp: abs(lp.area()))
    holes = [c for c in dw.circles if outline.contains(c.c)]
    notes = []
    if len(holes) < len(dw.circles):
        notes.append(f"외곽 밖의 원 {len(dw.circles) - len(holes)}개는 홀로 보지 않았습니다.")
    return Features(outline, holes, [lp for lp in dw.loops if lp is not outline], dw.circles, notes)


# ---------------------------------------------------------------- 정렬
def _rigid_from_pairs(src: list[tuple[float, float]], dst: list[tuple[float, float]], mirror: bool) -> Xform:
    """최소제곱 강체 변환(2D Kabsch). mirror 면 x 를 먼저 뒤집는다."""
    s = [(-x, y) if mirror else (x, y) for x, y in src]
    n = len(s)
    sx, sy = sum(p[0] for p in s) / n, sum(p[1] for p in s) / n
    dx, dy = sum(p[0] for p in dst) / n, sum(p[1] for p in dst) / n
    a = b = 0.0
    for (x, y), (u, v) in zip(s, dst):
        x, y, u, v = x - sx, y - sy, u - dx, v - dy
        a += x * u + y * v
        b += x * v - y * u
    th = math.atan2(b, a)
    c, si = math.cos(th), math.sin(th)
    return Xform(th, dx - (c * sx - si * sy), dy - (si * sx + c * sy), mirror)


def _match(holes: list[Circle], targets: list[Circle], m: Xform) -> list[tuple[int, int, float]]:
    pairs = []
    for i, h in enumerate(holes):
        p = m.apply(h.c)
        for j, t in enumerate(targets):
            d = math.dist(p, t.c)
            if d <= ALIGN_CAPTURE_MM:
                pairs.append((d, i, j))
    pairs.sort()
    used_i: set[int] = set()
    used_j: set[int] = set()
    out = []
    for d, i, j in pairs:
        if i in used_i or j in used_j:
            continue
        used_i.add(i)
        used_j.add(j)
        out.append((i, j, d))
    return out


def _same(a: Xform, b: Xform) -> bool:
    dth = abs((a.theta - b.theta + math.pi) % (2 * math.pi) - math.pi)
    return a.mirror == b.mirror and dth < 1e-3 and math.hypot(a.tx - b.tx, a.ty - b.ty) < 0.01


def align(holes: list[Circle], targets: list[Circle]) -> dict[str, Any]:
    """{status: ok|ambiguous|none, best, candidates[]}. candidates 는 화면에서 고를 수 있게 변환값을 준다."""
    if len(holes) < 2 or len(targets) < 2:
        return {"status": "none", "reason": "기준으로 쓸 홀이 양쪽에 2개 이상 있어야 합니다.", "candidates": []}
    cands: list[tuple[Xform, str]] = [(Xform(), "identity")]
    # 가장 긴 기준선 두 개만 쓴다(길수록 회전이 안정적). 대칭 후보는 상대 쪽 순열로 모두 나온다
    base = sorted(itertools.combinations(range(len(holes)), 2), key=lambda ij: -math.dist(holes[ij[0]].c, holes[ij[1]].c))[:2]
    tpairs = [(k, l, math.dist(targets[k].c, targets[l].c)) for k, l in itertools.permutations(range(len(targets)), 2)]
    truncated = False
    for i, j in base:
        L = math.dist(holes[i].c, holes[j].c)
        for k, l, d in tpairs:
            if abs(d - L) > ALIGN_CAPTURE_MM:
                continue
            if len(cands) >= MAX_CANDIDATES:
                truncated = True
                break
            for mirror in (False, True):
                cands.append((_rigid_from_pairs([holes[i].c, holes[j].c], [targets[k].c, targets[l].c], mirror), "pair"))
    scored: list[dict[str, Any]] = []
    for m, how in cands:
        matches = _match(holes, targets, m)
        exact = [(i, j) for i, j, d in matches if d <= ALIGN_EXACT_MM]
        if len(exact) >= 2:
            m = _rigid_from_pairs([holes[i].c for i, _ in exact], [targets[j].c for _, j in exact], m.mirror)
            matches = _match(holes, targets, m)
            exact = [(i, j) for i, j, d in matches if d <= ALIGN_EXACT_MM]
        ref = [d for i, j, d in matches if (i, j) in exact]
        rms = math.sqrt(sum(d * d for d in ref) / len(ref)) if ref else math.inf
        if len(matches) < 2:
            continue
        if any(_same(m, s["xform"]) for s in scored):
            continue
        scored.append({"xform": m, "how": how, "matches": matches, "exact": len(exact), "rms": rms})
    if not scored:
        return {"status": "none", "reason": "두 도면의 홀 배치가 서로 맞는 위치를 찾지 못했습니다." + (
            " 하우징의 원이 너무 많아 후보 일부만 확인했습니다. 체결 위치만 남긴 레이어로 내보내 주세요." if truncated else ""), "candidates": []}
    scored.sort(key=lambda s: (-len(s["matches"]), -s["exact"], s["rms"]))
    top = scored[0]
    ties = [s for s in scored if len(s["matches"]) == len(top["matches"]) and s["exact"] == top["exact"] and s["rms"] - top["rms"] <= 0.01]
    ident = next((s for s in ties if s["how"] == "identity"), None)
    out_c = [{"index": n, **s["xform"].as_dict(), "matched": len(s["matches"]), "reference": s["exact"],
              "residual_mm": round(s["rms"], 6) if math.isfinite(s["rms"]) else None} for n, s in enumerate(ties)]
    if ident is not None:
        return {"status": "ok", "best": ident, "how": "identity", "candidates": out_c,
                "note": "두 도면의 좌표가 이미 일치해 그대로 겹쳤습니다."}
    if len(ties) > 1:
        return {"status": "ambiguous", "reason": "홀 배치가 대칭이라 앞뒤 또는 방향이 둘 이상 같게 맞습니다. 방향을 골라 주세요.",
                "candidates": out_c, "ties": ties}
    return {"status": "ok", "best": top, "how": "holes", "candidates": out_c}


def xform_from_choice(d: dict[str, Any]) -> Xform:
    return Xform(math.radians(float(d.get("rotation_deg") or 0)), float(d.get("tx_mm") or 0), float(d.get("ty_mm") or 0),
                 bool(d.get("mirror")))


# ---------------------------------------------------------------- 판정
def _mm(v: float) -> str:
    return f"{round(v, 3):g} mm"


def _judge_max(value: float, limit: Optional[float]) -> tuple[str, str]:
    if limit is None:
        return UNDET, "허용 편차 기준이 등록되지 않았습니다."
    if abs(value - limit) < EPS_MM:
        return UNDET, "기준값과 계산 허용오차 안에서 같아 판정을 보류합니다."
    return (FAIL, f"허용 {limit:g} mm를 {_mm(value - limit)} 넘습니다.") if value > limit else (PASS, f"여유 {_mm(limit - value)}")


def clearance_verdict(nominal: float, rules: Rules) -> dict[str, Any]:
    out: dict[str, Any] = {"nominal_mm": round(nominal, 4), "limit_mm": rules.min_edge_clearance_mm}
    if rules.min_edge_clearance_mm is None:
        return {**out, "status": UNDET, "detail": "최소 간격 기준이 등록되지 않았습니다."}
    lim = rules.min_edge_clearance_mm
    if nominal < lim - EPS_MM:
        return {**out, "status": FAIL, "shortfall_mm": round(lim - nominal, 4), "detail": f"명목 간격부터 {_mm(lim - nominal)} 부족합니다."}
    tols = [t for t in (rules.assembly_tol_mm, rules.housing_tol_mm) if t is not None]
    if len(tols) < 2:
        return {**out, "status": UNDET, "detail": "조립 · 하우징 공차가 모두 등록되어야 최악 조건을 판정합니다."}
    worst = worst_case_gap(nominal, tols)
    out["worst_mm"] = round(worst, 4)
    if abs(worst - lim) < EPS_MM:
        return {**out, "status": UNDET, "detail": "최악 간격이 기준과 계산 허용오차 안에서 같아 판정을 보류합니다."}
    if worst < lim:
        return {**out, "status": FAIL, "shortfall_mm": round(lim - worst, 4),
                "detail": f"명목은 기준을 넘지만 공차 끝에서 {_mm(lim - worst)} 부족합니다."}
    return {**out, "status": PASS, "margin_mm": round(worst - lim, 4), "detail": f"공차 끝에서도 {_mm(worst - lim)} 남습니다."}


def _pt(p: tuple[float, float]) -> list[float]:
    return [round(p[0], 4), round(p[1], 4)]


def check(pcb: Drawing, housing: Drawing, rules: Rules, chosen: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """두 도면은 mm 로 바꾼 뒤 넘긴다(to_mm). chosen 은 사람이 고른 정렬(xform dict)."""
    items: list[dict[str, Any]] = []

    def add(kind: str, title: str, status: str, detail: str, **extra: Any) -> None:
        items.append({"id": f"{kind}-{len(items) + 1}", "kind": kind, "title": title, "status": status, "detail": detail, **extra})

    for name, dw in (("PCB", pcb), ("하우징", housing)):
        for ch in dw.open_chains:
            add("source", f"{name} 열린 윤곽({ch['layer']})", UNDET, f"끝점 사이 {_mm(ch.get('gap_mm', ch['gap']))}. 임의로 잇지 않았습니다.",
                at=ch.get("start_mm"), side=name)
        if dw.branch_points:
            add("source", f"{name} 갈림점 {len(dw.branch_points)}곳", UNDET, "한 점에 선이 셋 이상 모여 윤곽을 정할 수 없습니다.",
                at=_pt(dw.branch_points[0]), side=name)
        for kind, n in dw.skipped.items():
            add("source", f"{name} 읽지 않은 도형 {kind} {n}개", UNDET,
                f"레이어 {', '.join(dw.skipped_layers.get(kind, [])) or '-'}. 이 도형은 검사에 들어가지 않았습니다.", side=name)
    bf = board_features(pcb)
    hb = housing
    geometry: dict[str, Any] = {"housing": {"loops": [[prim_json(p) for p in lp.prims] for lp in hb.loops],
                                            "circles": [{"c": _pt(c.c), "r": round(c.r, 4)} for c in hb.circles]}}
    if bf.outline is None:
        add("outline", "PCB 외곽", UNDET, "닫힌 외곽선이 없어 수납 검사를 하지 못했습니다.")
        return _finish(items, geometry, None, rules)
    if chosen:
        m = xform_from_choice(chosen)
        al = {"status": "ok", "how": "chosen", "candidates": [], "note": "사람이 고른 방향으로 맞췄습니다."}
        matches = _match(bf.holes, hb.circles, m)
        ref = [d for _, _, d in matches if d <= ALIGN_EXACT_MM]
        rms = math.sqrt(sum(d * d for d in ref) / len(ref)) if ref else math.inf
    else:
        al = align(bf.holes, hb.circles)
        if al["status"] != "ok":
            add("alignment", "기준 맞추기", UNDET, al["reason"])
            geometry["pcb"] = _pcb_geom(bf, Xform())
            return _finish(items, geometry, {k: v for k, v in al.items() if k != "ties"}, rules)
        m = al["best"]["xform"]
        matches = al["best"]["matches"]
        rms = al["best"]["rms"]
    alignment = {"status": "ok", "how": al.get("how"), "note": al.get("note", ""), **m.as_dict(),
                 "reference_holes": sum(1 for _, _, d in matches if d <= ALIGN_EXACT_MM),
                 "residual_mm": round(rms, 6) if math.isfinite(rms) else None, "candidates": al.get("candidates", [])}
    if not math.isfinite(rms) or rms > rules.align_residual_max_mm:
        add("alignment", "기준 맞추기", UNDET,
            f"정렬 잔차가 허용 {rules.align_residual_max_mm:g} mm를 넘거나 기준 홀이 부족합니다. 기준점을 다시 확인해 주세요.")
        alignment["status"] = "review"
    else:
        add("alignment", "기준 맞추기", PASS, f"기준 홀 {alignment['reference_holes']}개 · 잔차 {rms:.4f} mm"
            + (" · 앞뒤 반전" if m.mirror else ""))
    moved = [c.transformed(m) for c in bf.holes]
    outline = bf.outline.transformed(m)
    geometry["pcb"] = _pcb_geom(bf, m)
    matched = {i: (j, d) for i, j, d in matches}
    for i, h in enumerate(moved):
        title = f"PCB 홀 {i + 1} (Ø{2 * h.r:.2f})"
        if i not in matched:
            add("hole", title, UNDET, "하우징에서 대응하는 체결 위치를 찾지 못했습니다.", at=_pt(h.c))
            continue
        j, _ = matched[i]
        t = hb.circles[j]
        dx, dy = h.c[0] - t.c[0], h.c[1] - t.c[1]
        off = math.hypot(dx, dy)
        st, why = _judge_max(off, rules.hole_offset_max_mm)
        add("hole", title, st, why, at=_pt(h.c), to=_pt(t.c), value_mm=round(off, 4), dx_mm=round(dx, 4), dy_mm=round(dy, 4),
            limit_mm=rules.hole_offset_max_mm)
    bx0, by0, bx1, by1 = outline.bbox()
    inner = moved[0].c if moved else ((bx0 + bx1) / 2, (by0 + by1) / 2)  # 기판 안쪽의 한 점
    # 기판을 담는 윤곽: 기판 안쪽 점을 품고 기판 넓이의 절반 이상인 것 중 가장 작은 것(보스 · 홀은 제외)
    cav = [lp for lp in hb.loops if abs(lp.area()) >= 0.5 * abs(outline.area()) and lp.contains(inner)]
    if not cav:
        add("outline", "PCB 외곽 수납", UNDET, "PCB를 둘러싸는 하우징 윤곽을 찾지 못했습니다.")
    else:
        cavity = min(cav, key=lambda lp: abs(lp.area()))
        d, a, b = set_distance(outline.prims, cavity.prims)
        outside = any(not cavity.contains(p) for p in outline.sample(16))
        if d == 0 or outside:
            add("outline", "PCB 외곽 수납", FAIL, "PCB 외곽이 하우징 윤곽을 넘습니다(명목 상태 관통).", at=_pt(a), value_mm=0.0,
                limit_mm=rules.min_edge_clearance_mm, nominal_mm=0.0)
        else:
            v = clearance_verdict(d, rules)
            add("outline", "PCB 외곽 최소 간격", v.pop("status"), v.pop("detail"), at=_pt(a), to=_pt(b), value_mm=round(d, 4), **v)
    return _finish(items, geometry, alignment, rules)


def _pcb_geom(bf: Features, m: Xform) -> dict[str, Any]:
    return {"outline": [prim_json(p) for p in bf.outline.transformed(m).prims] if bf.outline else [],
            "loops": [[prim_json(p) for p in lp.transformed(m).prims] for lp in bf.loops],
            "holes": [{"c": _pt(c.transformed(m).c), "r": round(c.r, 4)} for c in bf.holes]}


def _finish(items: list[dict[str, Any]], geometry: dict[str, Any], alignment: Optional[dict[str, Any]], rules: Rules) -> dict[str, Any]:
    checks = [i for i in items if i["kind"] in ("hole", "outline")]
    count = {s: sum(1 for i in checks if i["status"] == s) for s in (PASS, FAIL, UNDET, NA)}
    blocked = any(i["status"] == UNDET for i in items if i["kind"] in ("alignment", "source"))
    verdict = FAIL if count[FAIL] else UNDET if (count[UNDET] or blocked or not checks) else PASS
    parts = [f"평면 {count[PASS]}/{len(checks)} 적합" if checks else "평면 검사 대상 미확인(분모 미확인)"]
    if count[FAIL]:
        parts.append(f"부적합 {count[FAIL]}건")
    if count[UNDET]:
        parts.append(f"미판정 {count[UNDET]}건")
    if blocked:
        parts.append("원본 · 정렬 확인 필요")
    parts.append("입체 검사 보류")
    for n, it in enumerate(items, 1):
        it["no"] = n
        it["status_label"] = STATUS_KO[it["status"]]
    return {"rule_version": RULE_VERSION, "verdict": verdict, "verdict_label": STATUS_KO[verdict], "summary": " · ".join(parts),
            "counts": {**count, "total": len(checks)}, "items": items, "alignment": alignment, "rules": rules.as_dict(), "geometry": geometry}
