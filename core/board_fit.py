"""Platform 4.22.0: PCB 외곽 · 홀과 하우징 평면 도면의 정합 검사 (계획안 6장).
4.74.0 (FIT-01, ADR 075): 레이어 역할(board_roles)을 얹어 외곽 · 체결 · 수납 내벽을 고르고, 개구 여유 · 금지 구역을 잰다.
  모든 지적에 판본이 같으면 늘 같은 열쇠(key)와 두 원본 좌표(source)를 붙여 다른 사람이 같은 자리 · 같은 값을 다시 얻게 한다.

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
from typing import Any, Callable, Optional

from . import board_roles
from .board_roles import Layered
from .dxf2d import EPS_MM, Circle, Drawing, Loop, Seg, Xform, prim_json, set_distance

PASS, FAIL, UNDET, NA = "pass", "fail", "undetermined", "na"
STATUS_KO = {PASS: "적합", FAIL: "부적합", UNDET: "미판정", NA: "해당 없음"}
RULE_VERSION = "board-fit-2"  # 4.74.0: 역할 · 개구 · 금지 구역 · 고정 열쇠
CHECK_KINDS = ("hole", "outline", "opening", "keepout")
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
    opening_min_margin_mm: Optional[float] = None  # 4.74.0: 개구와 삽입 부품 사이 좁은 쪽 최소 여유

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
                   DEFAULT_RESIDUAL_MAX_MM if res is None else res, str(d.get("source") or "")[:200], num("opening_min_margin_mm"))

    def as_dict(self) -> dict[str, Any]:
        return {"min_edge_clearance_mm": self.min_edge_clearance_mm, "hole_offset_max_mm": self.hole_offset_max_mm,
                "assembly_tol_mm": self.assembly_tol_mm, "housing_tol_mm": self.housing_tol_mm,
                "align_residual_max_mm": self.align_residual_max_mm, "source": self.source,
                "opening_min_margin_mm": self.opening_min_margin_mm}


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
    connectors: list[Loop] = field(default_factory=list)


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


def board_features(dw: Drawing, lay: Optional[Layered] = None) -> Features:
    """가장 넓은 닫힌 윤곽을 기판 외곽으로, 그 안의 원을 홀로 본다. 역할을 정했으면 그 레이어에서만 고른다."""
    lay = lay or board_roles.apply(dw, None, "pcb")
    connectors = lay.pick_loops("connector")
    cands = lay.pick_loops("outline") if lay.has("outline") else lay.kept_loops("connector")
    pool = lay.pick_circles("mount") if lay.has("mount") else lay.kept_circles("connector")
    if not cands:
        return Features(None, [], [], pool, ["닫힌 외곽선이 없습니다."], connectors)
    outline = max(cands, key=lambda lp: abs(lp.area()))
    holes = [c for c in pool if outline.contains(c.c)]
    notes = []
    if len(holes) < len(pool):
        notes.append(f"외곽 밖의 원 {len(pool) - len(holes)}개는 홀로 보지 않았습니다.")
    return Features(outline, holes, [lp for lp in lay.kept_loops("connector") if lp is not outline], pool, notes, connectors)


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


def align(holes: list[Circle], targets: list[Circle], prefer: Optional[Callable[[Xform], int]] = None) -> dict[str, Any]:
    """{status: ok|ambiguous|none, best, candidates[]}. candidates 는 화면에서 고를 수 있게 변환값을 준다.
    prefer 는 대칭이라 여러 방향이 같게 맞을 때 비대칭 특징(삽입 부품 ↔ 개구)이 맞는 수를 센다. 하나만 가장 많이 맞으면 그것을 쓴다."""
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
    fits = [prefer(s["xform"]) for s in ties] if prefer and len(ties) > 1 else []
    out_c = [{"index": n, **s["xform"].as_dict(), "matched": len(s["matches"]), "reference": s["exact"],
              "residual_mm": round(s["rms"], 6) if math.isfinite(s["rms"]) else None, **({"feature_fit": fits[n]} if fits else {})}
             for n, s in enumerate(ties)]
    if ident is not None:
        return {"status": "ok", "best": ident, "how": "identity", "candidates": out_c,
                "note": "두 도면의 좌표가 이미 일치해 그대로 겹쳤습니다."}
    if fits and max(fits) > 0 and fits.count(max(fits)) == 1:
        return {"status": "ok", "best": ties[fits.index(max(fits))], "how": "holes+feature", "candidates": out_c,
                "note": "홀 배치가 대칭이라 삽입 부품과 개구가 맞는 방향으로 정했습니다."}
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


def gap_verdict(nominal: float, limit: Optional[float], rules: Rules, missing: str) -> dict[str, Any]:
    """넓을수록 좋은 간격 · 여유의 판정. 명목값 → 조립 · 하우징 공차를 뺀 최악 조건 순으로 본다."""
    out: dict[str, Any] = {"nominal_mm": round(nominal, 4), "limit_mm": limit}
    if limit is None:
        return {**out, "status": UNDET, "detail": missing}
    if nominal < limit - EPS_MM:
        return {**out, "status": FAIL, "shortfall_mm": round(limit - nominal, 4), "detail": f"명목 간격부터 {_mm(limit - nominal)} 부족합니다."}
    tols = [t for t in (rules.assembly_tol_mm, rules.housing_tol_mm) if t is not None]
    if len(tols) < 2:
        return {**out, "status": UNDET, "detail": "조립 · 하우징 공차가 모두 등록되어야 최악 조건을 판정합니다."}
    worst = worst_case_gap(nominal, tols)
    out["worst_mm"] = round(worst, 4)
    if abs(worst - limit) < EPS_MM:
        return {**out, "status": UNDET, "detail": "최악 간격이 기준과 계산 허용오차 안에서 같아 판정을 보류합니다."}
    if worst < limit:
        return {**out, "status": FAIL, "shortfall_mm": round(limit - worst, 4),
                "detail": f"명목은 기준을 넘지만 공차 끝에서 {_mm(limit - worst)} 부족합니다."}
    return {**out, "status": PASS, "margin_mm": round(worst - limit, 4), "detail": f"공차 끝에서도 {_mm(worst - limit)} 남습니다."}


def clearance_verdict(nominal: float, rules: Rules) -> dict[str, Any]:
    return gap_verdict(nominal, rules.min_edge_clearance_mm, rules, "최소 간격 기준이 등록되지 않았습니다.")


def _pt(p: tuple[float, float]) -> list[float]:
    return [round(p[0], 4) + 0.0, round(p[1], 4) + 0.0]


def _k(p: tuple[float, float]) -> str:
    """고정 열쇠용 좌표 글자. -0 과 0 을 같게 쓴다."""
    return f"{round(p[0], 3) + 0.0:.3f},{round(p[1], 3) + 0.0:.3f}"


def inverse(m: Xform, p: tuple[float, float]) -> tuple[float, float]:
    """정렬로 옮긴 점을 PCB 원본 좌표(mm)로 되돌린다."""
    x, y = p[0] - m.tx, p[1] - m.ty
    c, s = math.cos(m.theta), math.sin(m.theta)
    x, y = c * x + s * y, -s * x + c * y
    return (-x if m.mirror else x, y)


def rect_of(lp: Loop) -> Optional[tuple[float, float, float, float]]:
    """축에 나란한 직사각형이면 (x0, y0, x1, y1). 회전했거나 곡선이 있으면 None(형상 검사 대상)."""
    if len(lp.prims) != 4 or not all(isinstance(p, Seg) for p in lp.prims):
        return None
    for p in lp.prims:
        if abs(p.a[0] - p.b[0]) > EPS_MM and abs(p.a[1] - p.b[1]) > EPS_MM:
            return None
    return lp.bbox()


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _feature_score(connectors: list[Loop], openings: list[Loop]) -> Callable[[Xform], int]:
    """대칭 해를 가르는 비대칭 특징: 그 방향으로 놓았을 때 개구와 겹치는 삽입 부품 수."""
    boxes = [lp.bbox() for lp in openings]

    def score(m: Xform) -> int:
        return sum(1 for c in connectors if any(_overlap(c.transformed(m).bbox(), b) > 0 for b in boxes))
    return score


def opening_check(part: Loop, opening: Loop, rules: Rules) -> dict[str, Any]:
    """계획안 07장 4절의 일축 계산: 개구 폭 방향으로 좁은 쪽 여유 = (개구 폭 − 부품 폭) ÷ 2 − |중심 편차|."""
    pr, orr = rect_of(part), rect_of(opening)
    if not pr or not orr:
        return {"status": UNDET, "detail": "축에 나란한 직사각형이 아니라 일축 계산을 하지 않았습니다. 회전 · 곡선 단면은 형상 검사로 확인합니다."}
    ow, oh = orr[2] - orr[0], orr[3] - orr[1]
    if abs(ow - oh) <= EPS_MM:
        return {"status": UNDET, "detail": "개구의 가로 · 세로가 같아 폭 방향을 정할 수 없습니다. 개구를 벽 방향이 드러나게 그려 주세요."}
    a = 0 if ow > oh else 1
    b = 1 - a
    o0, o1, c0, c1 = orr[a], orr[a + 2], pr[a], pr[a + 2]
    wo, wc = o1 - o0, c1 - c0
    off = (c0 + c1) / 2 - (o0 + o1) / 2
    side = 1.0 if off >= 0 else -1.0
    nominal = (wo - wc) / 2 - abs(off)
    across = min(max((pr[b] + pr[b + 2]) / 2, orr[b]), orr[b + 2])
    edge_c = (c0 + c1) / 2 + side * wc / 2
    edge_o = (o0 + o1) / 2 + side * wo / 2
    at = (edge_c, across) if a == 0 else (across, edge_c)
    to = (edge_o, across) if a == 0 else (across, edge_o)
    base = {"axis": "xy"[a], "opening_width_mm": round(wo, 4), "part_width_mm": round(wc, 4), "offset_mm": round(off, 4),
            "value_mm": round(nominal, 4), "at": _pt(at), "to": _pt(to)}
    if nominal < -EPS_MM:
        return {**base, "status": FAIL, "nominal_mm": round(nominal, 4), "limit_mm": rules.opening_min_margin_mm,
                "detail": f"명목 상태에서 개구 가장자리와 {_mm(-nominal)} 겹칩니다."}
    v = gap_verdict(nominal, rules.opening_min_margin_mm, rules, "개구 최소 여유 기준이 등록되지 않았습니다.")
    return {**base, **v}


def check(pcb: Drawing, housing: Drawing, rules: Rules, chosen: Optional[dict[str, Any]] = None,
          roles: Optional[dict[str, dict[str, str]]] = None) -> dict[str, Any]:
    """두 도면은 mm 로 바꾼 뒤 넘긴다(to_mm). chosen 은 사람이 고른 정렬(xform dict). roles 는 사람이 정한 레이어 역할."""
    items: list[dict[str, Any]] = []
    roles = roles or {}
    lay_p = board_roles.apply(pcb, roles.get("pcb"), "pcb")
    lay_m = board_roles.apply(housing, roles.get("mech"), "mech")

    def add(kind: str, title: str, status: str, detail: str, key: str, **extra: Any) -> None:
        items.append({"id": f"{kind}-{len(items) + 1}", "key": key, "kind": kind, "title": title, "status": status, "detail": detail, **extra})

    for name, side, dw in (("PCB", "pcb", pcb), ("하우징", "mech", housing)):
        for ch in dw.open_chains:
            add("source", f"{name} 열린 윤곽({ch['layer']})", UNDET, f"끝점 사이 {_mm(ch.get('gap_mm', ch['gap']))}. 임의로 잇지 않았습니다.",
                f"source:{side}:open:{ch['layer']}:{_k(tuple(ch.get('start_mm') or ch['start']))}", at=ch.get("start_mm"), side=name,
                source={f"{side}_mm": ch.get("start_mm")})
        if dw.branch_points:
            add("source", f"{name} 갈림점 {len(dw.branch_points)}곳", UNDET, "한 점에 선이 셋 이상 모여 윤곽을 정할 수 없습니다.",
                f"source:{side}:branch:{_k(dw.branch_points[0])}", at=_pt(dw.branch_points[0]), side=name,
                source={f"{side}_mm": _pt(dw.branch_points[0])})
        for kind, n in dw.skipped.items():
            add("source", f"{name} 읽지 않은 도형 {kind} {n}개", UNDET,
                f"레이어 {', '.join(dw.skipped_layers.get(kind, [])) or '-'}. 이 도형은 검사에 들어가지 않았습니다.",
                f"source:{side}:skipped:{kind}", side=name)
    for pr in lay_p.problems + lay_m.problems:
        add("source", f"{pr['side']} 역할 확인({pr['layer']})", UNDET, pr["detail"], f"roles:{pr['side']}:{pr['layer']}", side=pr["side"])
    bf = board_features(pcb, lay_p)
    targets = lay_m.pick_circles("mount") if lay_m.has("mount") else lay_m.kept_circles("opening", "keepout")
    openings = lay_m.pick_loops("opening")
    keepouts = lay_m.pick_loops("keepout")
    geometry: dict[str, Any] = {"housing": {"loops": [[prim_json(p) for p in lp.prims] for lp in lay_m.kept_loops()],
                                            "circles": [{"c": _pt(c.c), "r": round(c.r, 4)} for c in lay_m.kept_circles()]}}
    if bf.outline is None:
        add("outline", "PCB 외곽", UNDET, "닫힌 외곽선이 없어 수납 검사를 하지 못했습니다.", "outline")
        return _finish(items, geometry, None, rules)
    if chosen:
        m = xform_from_choice(chosen)
        al = {"status": "ok", "how": "chosen", "candidates": [], "note": "사람이 고른 방향으로 맞췄습니다."}
        matches = _match(bf.holes, targets, m)
        ref = [d for _, _, d in matches if d <= ALIGN_EXACT_MM]
        rms = math.sqrt(sum(d * d for d in ref) / len(ref)) if ref else math.inf
    else:
        prefer = _feature_score(bf.connectors, openings) if bf.connectors and openings else None
        al = align(bf.holes, targets, prefer)
        if al["status"] != "ok":
            add("alignment", "기준 맞추기", UNDET, al["reason"], "alignment")
            geometry["pcb"] = _pcb_geom(bf, Xform())
            return _finish(items, geometry, {k: v for k, v in al.items() if k != "ties"}, rules)
        m = al["best"]["xform"]
        matches = al["best"]["matches"]
        rms = al["best"]["rms"]
    refs = [{"pcb_hole": i + 1, "key": f"hole:{_k(bf.holes[i].c)}", "pcb_mm": _pt(bf.holes[i].c), "mech_mm": _pt(targets[j].c),
             "error_mm": round(d, 4)} for i, j, d in sorted(matches) if d <= ALIGN_EXACT_MM]
    alignment = {"status": "ok", "how": al.get("how"), "note": al.get("note", ""), **m.as_dict(),
                 "reference_holes": len(refs), "reference": refs, "max_error_mm": max((r["error_mm"] for r in refs), default=None),
                 "residual_mm": round(rms, 6) if math.isfinite(rms) else None, "candidates": al.get("candidates", [])}
    if not math.isfinite(rms) or rms > rules.align_residual_max_mm:
        add("alignment", "기준 맞추기", UNDET,
            f"정렬 잔차가 허용 {rules.align_residual_max_mm:g} mm를 넘거나 기준 홀이 부족합니다. 기준점을 다시 확인해 주세요.", "alignment")
        alignment["status"] = "review"
    else:
        add("alignment", "기준 맞추기", PASS, f"기준 홀 {alignment['reference_holes']}개 · 잔차 {rms:.4f} mm"
            + (" · 앞뒤 반전" if m.mirror else ""), "alignment")
    moved = [c.transformed(m) for c in bf.holes]
    outline = bf.outline.transformed(m)
    geometry["pcb"] = _pcb_geom(bf, m)
    matched = {i: (j, d) for i, j, d in matches}
    for i, h in enumerate(moved):
        title = f"PCB 홀 {i + 1} (Ø{2 * h.r:.2f})"
        key = f"hole:{_k(bf.holes[i].c)}"
        if i not in matched:
            add("hole", title, UNDET, "하우징에서 대응하는 체결 위치를 찾지 못했습니다.", key, at=_pt(h.c))
            continue
        j, _ = matched[i]
        t = targets[j]
        dx, dy = h.c[0] - t.c[0], h.c[1] - t.c[1]
        off = math.hypot(dx, dy)
        st, why = _judge_max(off, rules.hole_offset_max_mm)
        add("hole", title, st, why, key, at=_pt(h.c), to=_pt(t.c), value_mm=round(off, 4), dx_mm=round(dx, 4), dy_mm=round(dy, 4),
            limit_mm=rules.hole_offset_max_mm)
    bx0, by0, bx1, by1 = outline.bbox()
    inner = moved[0].c if moved else ((bx0 + bx1) / 2, (by0 + by1) / 2)  # 기판 안쪽의 한 점
    # 기판을 담는 윤곽: 기판 안쪽 점을 품고 기판 넓이의 절반 이상인 것 중 가장 작은 것(보스 · 홀은 제외)
    walls = lay_m.pick_loops("cavity") if lay_m.has("cavity") else lay_m.kept_loops("opening", "keepout")
    cav = [lp for lp in walls if abs(lp.area()) >= 0.5 * abs(outline.area()) and lp.contains(inner)]
    if not cav:
        add("outline", "PCB 외곽 수납", UNDET, "PCB를 둘러싸는 하우징 윤곽을 찾지 못했습니다.", "outline")
    else:
        cavity = min(cav, key=lambda lp: abs(lp.area()))
        d, a, b = set_distance(outline.prims, cavity.prims)
        outside = any(not cavity.contains(p) for p in outline.sample(16))
        if d == 0 or outside:
            add("outline", "PCB 외곽 수납", FAIL, "PCB 외곽이 하우징 윤곽을 넘습니다(명목 상태 관통).", "outline", at=_pt(a), value_mm=0.0,
                limit_mm=rules.min_edge_clearance_mm, nominal_mm=0.0)
        else:
            v = clearance_verdict(d, rules)
            add("outline", "PCB 외곽 최소 간격", v.pop("status"), v.pop("detail"), "outline", at=_pt(a), to=_pt(b), value_mm=round(d, 4), **v)
    parts = [c.transformed(m) for c in bf.connectors]
    count: dict[str, int] = {}
    for src, part in zip(bf.connectors, parts):
        count[part.layer] = count.get(part.layer, 0) + 1
    seen: dict[str, int] = {}
    for src, part in zip(bf.connectors, parts):
        seen[part.layer] = seen.get(part.layer, 0) + 1
        name = part.layer + (f" {seen[part.layer]}" if count[part.layer] > 1 else "")
        key = f"opening:{part.layer}:{_k(_center(src))}"
        pb = part.bbox()
        hits = sorted(((_overlap(pb, o.bbox()), n) for n, o in enumerate(openings)), reverse=True)
        if not openings:
            add("opening", f"{name} 개구 여유", UNDET, "하우징 도면에 개구 역할의 레이어가 정해지지 않아 재지 못했습니다.", key,
                at=_pt(_center(part)))
            continue
        if not hits or hits[0][0] <= 0:
            add("opening", f"{name} 개구 여유", UNDET, "이 부품과 겹치는 개구가 없습니다. 부품 외형이나 개구 레이어를 확인해 주세요.", key,
                at=_pt(_center(part)))
            continue
        r = opening_check(part, openings[hits[0][1]], rules)
        st, why = r.pop("status"), r.pop("detail")
        add("opening", f"{name} 개구 여유", st, why, key, **({"at": _pt(_center(part))} | r))
    if keepouts:
        pcb_parts = [outline, *parts]
        prims = [p for lp in pcb_parts for p in lp.prims]
        for n, ko in enumerate(keepouts, 1):
            key = f"keepout:{ko.layer}:{_k(_center(ko))}"
            title = f"금지 구역 {ko.layer}" + (f" {n}" if len(keepouts) > 1 else "")
            d, a, b = set_distance(prims, ko.prims)
            inside = any(ko.contains(p) for lp in pcb_parts for p in lp.sample(16)) or any(
                lp.contains(p) for lp in pcb_parts for p in ko.sample(16))
            if d <= EPS_MM or inside:
                add("keepout", title, FAIL, "명목 상태에서 금지 구역과 겹칩니다.", key, at=_pt(a), to=_pt(b), value_mm=0.0, nominal_mm=0.0,
                    limit_mm=rules.min_edge_clearance_mm)
            else:
                v = clearance_verdict(d, rules)
                add("keepout", title, v.pop("status"), v.pop("detail"), key, at=_pt(a), to=_pt(b), value_mm=round(d, 4), **v)
    for it in items:  # 두 원본 좌표: 하우징 좌표는 겹친 좌표 그대로, PCB 좌표는 정렬을 되돌린 값
        if it["kind"] in CHECK_KINDS and it.get("at"):
            it["source"] = {"pcb_mm": _pt(inverse(m, tuple(it["at"]))), "mech_mm": _pt(tuple(it.get("to") or it["at"]))}
    return _finish(items, geometry, alignment, rules)


def _center(lp: Loop) -> tuple[float, float]:
    x0, y0, x1, y1 = lp.bbox()
    return ((x0 + x1) / 2, (y0 + y1) / 2)


def _pcb_geom(bf: Features, m: Xform) -> dict[str, Any]:
    return {"outline": [prim_json(p) for p in bf.outline.transformed(m).prims] if bf.outline else [],
            "loops": [[prim_json(p) for p in lp.transformed(m).prims] for lp in bf.loops],
            "holes": [{"c": _pt(c.transformed(m).c), "r": round(c.r, 4)} for c in bf.holes]}


def _finish(items: list[dict[str, Any]], geometry: dict[str, Any], alignment: Optional[dict[str, Any]], rules: Rules) -> dict[str, Any]:
    checks = [i for i in items if i["kind"] in CHECK_KINDS]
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
