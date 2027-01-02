"""Engine 4.33.0 · Platform 4.97.0 · 정밀 설계 검사 시범: 등록한 솔리드 쌍의 정적 3D 겹침 · 접촉 · 최소 거리 (RD-AX 5.0 작업 단위 17, ADR 099).

통합설계안 v1.2 14.3(정합 · 간섭 검토)의 「정적 3D 겹침」 「최소 거리」 두 줄과 「후속 정밀 검사」 순서
(형상 유효성 검사 → 후보 쌍 좁히기 → 교차 체적과 최단거리 별도 계산 → 위치 확대 → 보고서),
18.1 결정표의 「정밀 CAD: 실제 연동 규약과 시험용 대상이 확인된 범위만」, 코파일럿 지능개선안 6.2 기구 · PCB 행
(평면 결과를 회전 형상 · Z축 · 실물 조립까지 넓히지 않는다)을 따른다.

계산 범위(시범):
- 솔리드는 사람이 등록한 볼록 Z 기둥만 계산한다: 직육면체(box), Z축 원기둥(cylinder), 볼록 다각형 기둥(prism).
  배치는 이동(x · y · z)과 Z축 회전만. X · Y축 회전, STEP 파일 참조, mm 가 아닌 단위는 「계산 불가」로 남기고 이유를 보인다.
- 곡면을 잘게 나눈 메시로 어림하지 않는다(14.3 「화면용 메시만으로 정밀한 간섭 합격을 판정하지 않는다」).
  원 · 다각형의 교차 넓이와 거리는 해석식으로 구한다.
- 두 Z 기둥 A = P×[a0,a1], B = Q×[b0,b1] 에서
  교차 체적 = 넓이(P∩Q) × Z 겹침, 최단거리 = √(평면 거리² + Z 틈²), 관통 깊이 = min(Z 겹침, 평면 관통 깊이).
  관통 깊이는 두 물체를 떼어 놓는 데 필요한 최소 이동량이다(분리축 정리, 볼록 도형에서 정확).
- 경계 규칙은 평면 계산(ADR 075 · 094)과 같은 EPS_MM 이다.

판정 순서: 형상 오류 → 계산 불가 → 좌표계 확인 → 간섭 / 접촉 / 떨어짐 → 공차 → 최소 거리 기준과 경계.
공차 · 최소 거리는 출처가 있어야 쓴다(단위 13 의 clean_rules 와 같은 칸). 결과는 늘 「정적 겹침만. 삽입 경로 · 조립 순서 · 변형 · 실물 조립 미확인」을 붙인다.
모델을 부르지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import math
import secrets
from contextlib import closing
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

from .db_utils import connect
from .dxf2d import EPS_MM
from .planar_review import clean_rules

RULE_VERSION = "solid-1"
TOOL = "RD-AX 정적 겹침 계산 solid-1 · 볼록 Z 기둥 해석식(메시 미사용)"
KINDS = {"box": "직육면체", "cylinder": "원기둥", "prism": "다각형 기둥", "step": "STEP 파일"}
UNCHECKED = ("삽입 경로", "조립 순서 · 공구 공간", "변형", "실물 조립")
MAX_SOLIDS = 30          # 한 번에 고를 수 있는 솔리드(쌍 435개)
MAX_POINTS = 64
MAX_TEXT = 200
FAR_MARGIN_MM = 1.0      # 후보 쌍 좁히기: 외곽 상자 틈이 (기준 + 공차 + 이 값) 이상이면 정밀 계산을 생략한다

# 판정 이름 — 화면과 코파일럿이 같은 낱말을 쓴다
INTERFERE, CONTACT, CLEAR, OK, SHORT, UNDET, INVALID, UNSUPPORTED, FAR = (
    "interfere", "contact", "clear", "ok", "short", "undetermined", "invalid", "unsupported", "far")
STATUS_KO = {INTERFERE: "간섭", CONTACT: "접촉", CLEAR: "떨어짐", OK: "여유 충족", SHORT: "최소 거리 미달", UNDET: "미판정",
             INVALID: "형상 오류", UNSUPPORTED: "계산 불가", FAR: "후보 제외"}
# 사람이 봐야 하는 줄이 먼저 온다
ORDER = {INVALID: 0, INTERFERE: 1, SHORT: 2, CONTACT: 3, UNDET: 4, UNSUPPORTED: 5, CLEAR: 6, OK: 7, FAR: 8}

STATES = {"valid": "그대로 유효", "recheck": "다시 확인", "gone": "솔리드가 지워짐", "superseded": "재검사됨"}


# ================================================================ 입력 정리 · 형상 유효성
def _f(v: Any) -> Optional[float]:
    if v in (None, ""):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return math.nan
    return x


def _text(v: Any, n: int = MAX_TEXT) -> str:
    return " ".join(str(v or "").split())[:n]


def clean_spec(raw: Mapping[str, Any]) -> dict[str, Any]:
    """등록 칸을 정리한다. 값이 이상해도 거절하지 않고 그대로 남겨 검사 단계에서 「형상 오류」로 보인다(무엇이 틀렸는지 남기기 위해).
    종류 · 이름처럼 저장 자체가 안 되는 칸만 거절한다."""
    kind = str(raw.get("kind") or "").strip()
    if kind not in KINDS:
        raise ValueError("솔리드 종류는 직육면체 · 원기둥 · 다각형 기둥 · STEP 파일 중 하나여야 합니다.")
    name = _text(raw.get("name"), 60)
    if not name:
        raise ValueError("솔리드 이름이 필요합니다.")
    out: dict[str, Any] = {"kind": kind, "name": name, "unit": _text(raw.get("unit"), 8), "source": _text(raw.get("source")),
                           "ref": _text(raw.get("ref"), 60)}
    for k in ("x", "y", "z", "rz_deg", "rx_deg", "ry_deg"):
        v = _f(raw.get(k))
        out[k] = 0.0 if v is None else v
    if kind == "box":
        out.update(size_x=_f(raw.get("size_x")), size_y=_f(raw.get("size_y")), height=_f(raw.get("height")))
    elif kind == "cylinder":
        out.update(diameter=_f(raw.get("diameter")), height=_f(raw.get("height")))
    elif kind == "prism":
        pts = raw.get("points")
        if isinstance(pts, str):
            try:
                pts = json.loads(pts)
            except ValueError:
                pts = []
        clean: list[list[float]] = []
        for p in (pts or [])[:MAX_POINTS + 1]:
            if isinstance(p, Sequence) and len(p) == 2:
                clean.append([_f(p[0]) if _f(p[0]) is not None else math.nan, _f(p[1]) if _f(p[1]) is not None else math.nan])
            else:
                clean.append([math.nan, math.nan])
        out.update(points=clean, height=_f(raw.get("height")))
    else:
        out.update(file=_text(raw.get("file"), 120))
    return out


def fingerprint(spec: Mapping[str, Any]) -> str:
    """형상 · 배치 · 단위만 지문에 넣는다. 이름 · 출처 · 메모가 바뀌어도 검사 결과는 그대로 유효하다(S09 와 같은 생각)."""
    keep = {k: v for k, v in spec.items() if k not in ("name", "source", "ref")}
    blob = json.dumps(keep, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


def _cross(o: Sequence[float], a: Sequence[float], b: Sequence[float]) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _area(pts: Sequence[Sequence[float]]) -> float:
    return sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts))) / 2


def validate(spec: Mapping[str, Any]) -> tuple[str, str]:
    """("", "") 이면 계산할 수 있다. 아니면 (INVALID | UNSUPPORTED, 까닭)."""
    nums = [spec.get(k) for k in ("x", "y", "z", "rz_deg", "rx_deg", "ry_deg")]
    if any(v is not None and not math.isfinite(v) for v in nums):
        return INVALID, "배치 값에 숫자가 아닌 칸이 있습니다."
    if spec["kind"] == "step":
        return UNSUPPORTED, "STEP 파일은 아직 읽지 않습니다. 승인된 CAD 해석 도구와 시험용 대상이 확인된 뒤 연결합니다(18.1)."
    if (spec.get("unit") or "") != "mm":
        return UNSUPPORTED, "단위가 mm 로 확인되지 않았습니다. 단위를 확인해 주세요." if not spec.get("unit") else \
            f"단위 {spec['unit']} 는 이 시범에서 계산하지 않습니다. mm 로 옮겨 등록해 주세요."
    if abs(spec.get("rx_deg") or 0) > 1e-9 or abs(spec.get("ry_deg") or 0) > 1e-9:
        return UNSUPPORTED, "X · Y축 회전이 있는 배치는 이 시범에서 계산하지 않습니다(Z축 회전만)."
    h = spec.get("height")
    if h is None or not math.isfinite(h) or h <= EPS_MM:
        return INVALID, "높이가 0 보다 커야 합니다."
    kind = spec["kind"]
    if kind == "box":
        for k, name in (("size_x", "X 폭"), ("size_y", "Y 폭")):
            v = spec.get(k)
            if v is None or not math.isfinite(v) or v <= EPS_MM:
                return INVALID, f"{name}이 0 보다 커야 합니다."
    elif kind == "cylinder":
        d = spec.get("diameter")
        if d is None or not math.isfinite(d) or d <= EPS_MM:
            return INVALID, "지름이 0 보다 커야 합니다."
    elif kind == "prism":
        pts = spec.get("points") or []
        if len(pts) < 3:
            return INVALID, "다각형 꼭짓점이 세 개 이상 필요합니다."
        if len(pts) > MAX_POINTS:
            return INVALID, f"다각형 꼭짓점은 {MAX_POINTS}개까지입니다."
        if any(not (math.isfinite(p[0]) and math.isfinite(p[1])) for p in pts):
            return INVALID, "꼭짓점 좌표에 숫자가 아닌 값이 있습니다."
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            if math.hypot(b[0] - a[0], b[1] - a[1]) <= EPS_MM:
                return INVALID, f"꼭짓점 {i + 1}과 {(i + 1) % n + 1}이 겹칩니다."
        area = _area(pts)
        if abs(area) <= EPS_MM * EPS_MM:
            return INVALID, "다각형 넓이가 0 입니다(닫히지 않은 형상)."
        sign = 1 if area > 0 else -1
        for i in range(n):
            c = _cross(pts[i], pts[(i + 1) % n], pts[(i + 2) % n]) * sign
            if c < -1e-9:
                return INVALID, "오목하거나 꼬인 다각형입니다. 볼록 다각형으로 나눠 등록해 주세요."
        # 한 바퀴를 넘게 도는 별 모양(모든 회전이 같은 방향이어도 꼬인 경우)을 거른다
        turn = 0.0
        for i in range(n):
            a, b, c = pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
            turn += math.atan2(_cross(a, b, c), (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]))
        if abs(abs(turn) - 2 * math.pi) > 1e-6:
            return INVALID, "꼬인 다각형입니다(한 바퀴를 넘게 돕니다)."
    return "", ""


# ================================================================ 평면 도형 (모델 없음)
# 도형: ("poly", [[x, y], ...] 반시계) 또는 ("circle", (cx, cy, r))
def footprint(spec: Mapping[str, Any]) -> tuple[str, Any]:
    x, y = spec["x"], spec["y"]
    if spec["kind"] == "cylinder":
        return "circle", (x, y, spec["diameter"] / 2)
    if spec["kind"] == "box":
        hx, hy = spec["size_x"] / 2, spec["size_y"] / 2
        local = [[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy]]
    else:
        local = [list(p) for p in spec["points"]]
        if _area(local) < 0:
            local.reverse()
    t = math.radians(spec.get("rz_deg") or 0.0)
    c, s = math.cos(t), math.sin(t)
    return "poly", [[x + c * px - s * py, y + s * px + c * py] for px, py in local]


def zrange(spec: Mapping[str, Any]) -> tuple[float, float]:
    return spec["z"], spec["z"] + spec["height"]


def bbox2(shape: tuple[str, Any]) -> tuple[float, float, float, float]:
    kind, g = shape
    if kind == "circle":
        cx, cy, r = g
        return cx - r, cy - r, cx + r, cy + r
    xs, ys = [p[0] for p in g], [p[1] for p in g]
    return min(xs), min(ys), max(xs), max(ys)


def _clip(subject: list[list[float]], clipper: list[list[float]]) -> list[list[float]]:
    """볼록 다각형 교집합(Sutherland–Hodgman). 둘 다 반시계."""
    out = subject
    n = len(clipper)
    for i in range(n):
        a, b = clipper[i], clipper[(i + 1) % n]
        inp, out = out, []
        if not inp:
            break
        for j in range(len(inp)):
            p, q = inp[j], inp[(j + 1) % len(inp)]
            pin, qin = _cross(a, b, p) >= -1e-12, _cross(a, b, q) >= -1e-12
            if pin:
                out.append(p)
            if pin != qin:
                dp, dq = _cross(a, b, p), _cross(a, b, q)
                t = dp / (dp - dq)
                out.append([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])])
    return out


def _tri_circle(a: Sequence[float], b: Sequence[float], r: float) -> float:
    """원점 중심 반지름 r 인 원과 삼각형(원점, a, b)의 교차 넓이(부호 있음)."""
    def sector(u: Sequence[float], v: Sequence[float]) -> float:
        return r * r / 2 * math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])
    dx, dy = b[0] - a[0], b[1] - a[1]
    A = dx * dx + dy * dy
    if A <= 1e-24:
        return 0.0
    ra, rb = math.hypot(*a), math.hypot(*b)
    if ra <= r and rb <= r:
        return (a[0] * b[1] - a[1] * b[0]) / 2
    B = 2 * (a[0] * dx + a[1] * dy)
    C = a[0] * a[0] + a[1] * a[1] - r * r
    disc = B * B - 4 * A * C
    if disc <= 0:
        return sector(a, b)
    sq = math.sqrt(disc)
    t1, t2 = (-B - sq) / (2 * A), (-B + sq) / (2 * A)
    if t2 <= 0 or t1 >= 1:
        return sector(a, b)
    t1, t2 = max(t1, 0.0), min(t2, 1.0)
    p1 = (a[0] + t1 * dx, a[1] + t1 * dy)
    p2 = (a[0] + t2 * dx, a[1] + t2 * dy)
    return sector(a, p1) + (p1[0] * p2[1] - p1[1] * p2[0]) / 2 + sector(p2, b)


def _circle_poly_area(cx: float, cy: float, r: float, pts: list[list[float]]) -> float:
    n = len(pts)
    return abs(sum(_tri_circle((pts[i][0] - cx, pts[i][1] - cy), (pts[(i + 1) % n][0] - cx, pts[(i + 1) % n][1] - cy), r)
                   for i in range(n)))


def _circle_circle_area(c1: tuple[float, float, float], c2: tuple[float, float, float]) -> float:
    (x1, y1, r1), (x2, y2, r2) = c1, c2
    d = math.hypot(x2 - x1, y2 - y1)
    if d >= r1 + r2:
        return 0.0
    if d <= abs(r1 - r2):
        return math.pi * min(r1, r2) ** 2
    a1 = r1 * r1 * math.acos(max(-1.0, min(1.0, (d * d + r1 * r1 - r2 * r2) / (2 * d * r1))))
    a2 = r2 * r2 * math.acos(max(-1.0, min(1.0, (d * d + r2 * r2 - r1 * r1) / (2 * d * r2))))
    k = (-d + r1 + r2) * (d + r1 - r2) * (d - r1 + r2) * (d + r1 + r2)
    return a1 + a2 - 0.5 * math.sqrt(max(0.0, k))


def overlap_area(a: tuple[str, Any], b: tuple[str, Any]) -> float:
    if a[0] == "poly" and b[0] == "poly":
        got = _clip(a[1], b[1])
        return abs(_area(got)) if len(got) >= 3 else 0.0
    if a[0] == "circle" and b[0] == "circle":
        return _circle_circle_area(a[1], b[1])
    circ, poly = (a, b) if a[0] == "circle" else (b, a)
    return _circle_poly_area(*circ[1], poly[1])


def _pt_seg(p: Sequence[float], a: Sequence[float], b: Sequence[float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = dx * dx + dy * dy
    t = 0.0 if L <= 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _inside(p: Sequence[float], pts: list[list[float]]) -> bool:
    n = len(pts)
    return all(_cross(pts[i], pts[(i + 1) % n], p) >= -1e-12 for i in range(n))


def _seg_seg(a: Sequence[float], b: Sequence[float], c: Sequence[float], d: Sequence[float]) -> float:
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    if d1 * d2 < 0 and d3 * d4 < 0:  # 제대로 엇갈림. 끝점이 닿는 경우는 아래 거리가 0 이 된다
        return 0.0
    return min(_pt_seg(a, c, d), _pt_seg(b, c, d), _pt_seg(c, a, b), _pt_seg(d, a, b))


def _poly_dist(p: list[list[float]], q: list[list[float]]) -> float:
    if _inside(p[0], q) or _inside(q[0], p):
        return 0.0
    best = math.inf
    for i in range(len(p)):
        for j in range(len(q)):
            best = min(best, _seg_seg(p[i], p[(i + 1) % len(p)], q[j], q[(j + 1) % len(q)]))
    return best


def _pt_poly(c: Sequence[float], pts: list[list[float]]) -> float:
    if _inside(c, pts):
        return 0.0
    return min(_pt_seg(c, pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts)))


def plane_distance(a: tuple[str, Any], b: tuple[str, Any]) -> float:
    """두 평면 도형 사이 최단거리(겹치거나 닿으면 0)."""
    if a[0] == "poly" and b[0] == "poly":
        return _poly_dist(a[1], b[1])
    if a[0] == "circle" and b[0] == "circle":
        (x1, y1, r1), (x2, y2, r2) = a[1], b[1]
        return max(0.0, math.hypot(x2 - x1, y2 - y1) - r1 - r2)
    circ, poly = (a, b) if a[0] == "circle" else (b, a)
    cx, cy, r = circ[1]
    return max(0.0, _pt_poly((cx, cy), poly[1]) - r)


def _axes(shape: tuple[str, Any], other: tuple[str, Any]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    if shape[0] == "poly":
        pts = shape[1]
        for i in range(len(pts)):
            ex, ey = pts[(i + 1) % len(pts)][0] - pts[i][0], pts[(i + 1) % len(pts)][1] - pts[i][1]
            L = math.hypot(ex, ey)
            if L > 0:
                out.append((ey / L, -ex / L))
    else:  # 원: 중심에서 상대 다각형의 가장 가까운 꼭짓점으로, 상대가 원이면 두 중심을 잇는 방향
        cx, cy, _ = shape[1]
        if other[0] == "circle":
            ox, oy, _ = other[1]
            dx, dy = ox - cx, oy - cy
        else:
            v = min(other[1], key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
            dx, dy = v[0] - cx, v[1] - cy
        L = math.hypot(dx, dy)
        out.append((dx / L, dy / L) if L > 0 else (1.0, 0.0))
    return out


def _proj(shape: tuple[str, Any], n: tuple[float, float]) -> tuple[float, float]:
    if shape[0] == "circle":
        cx, cy, r = shape[1]
        c = cx * n[0] + cy * n[1]
        return c - r, c + r
    vals = [p[0] * n[0] + p[1] * n[1] for p in shape[1]]
    return min(vals), max(vals)


def plane_depth(a: tuple[str, Any], b: tuple[str, Any]) -> float:
    """평면 관통 깊이: 떼어 놓는 데 필요한 최소 이동량(분리축 정리). 떨어져 있으면 0."""
    best = math.inf
    for n in _axes(a, b) + _axes(b, a):
        a0, a1 = _proj(a, n)
        b0, b1 = _proj(b, n)
        ov = min(a1 - b0, b1 - a0)
        if ov <= 0:
            return 0.0
        best = min(best, ov)
    return 0.0 if best is math.inf else best


# ================================================================ 한 쌍 계산과 판정
def _r(x: Optional[float], n: int = 4) -> Optional[float]:
    return None if x is None else round(x + 0.0, n) + 0.0


def mm(x: Optional[float]) -> str:
    return "" if x is None else f"{x:.2f} mm"


def geometry(a: Mapping[str, Any], b: Mapping[str, Any]) -> dict[str, Any]:
    """교차 체적 · 최단거리 · 관통 깊이를 따로 구한다(14.3 ③). 두 솔리드 모두 validate 를 통과했어야 한다."""
    fa, fb = footprint(a), footprint(b)
    (a0, a1), (b0, b1) = zrange(a), zrange(b)
    zov = min(a1, b1) - max(a0, b0)
    area = overlap_area(fa, fb)
    d_xy = plane_distance(fa, fb)
    d_z = max(0.0, -zov)
    depth2 = plane_depth(fa, fb)
    vol = area * max(0.0, zov)
    depth = min(max(zov, 0.0), depth2) if zov > 0 and depth2 > 0 else 0.0
    dist = math.hypot(d_xy, d_z)
    # 위치 확대: 겹침(또는 가장 가까운 곳)이 있는 상자 범위
    ba, bb = bbox2(fa), bbox2(fb)
    if fa[0] == "poly" and fb[0] == "poly" and area > 0:
        got = _clip(fa[1], fb[1])
        box_xy = bbox2(("poly", got))
    else:
        box_xy = (max(ba[0], bb[0]), max(ba[1], bb[1]), min(ba[2], bb[2]), min(ba[3], bb[3]))
    where = {"x": [_r(min(box_xy[0], box_xy[2])), _r(max(box_xy[0], box_xy[2]))],
             "y": [_r(min(box_xy[1], box_xy[3])), _r(max(box_xy[1], box_xy[3]))],
             "z": [_r(min(max(a0, b0), min(a1, b1))), _r(max(max(a0, b0), min(a1, b1)))],
             "exact": fa[0] == "poly" and fb[0] == "poly" and area > 0}
    return {"volume_mm3": _r(vol), "overlap_area_mm2": _r(area), "z_overlap_mm": _r(zov), "plane_mm": _r(d_xy), "z_gap_mm": _r(d_z),
            "distance_mm": _r(dist), "depth_mm": _r(depth), "where": where}


def aabb_gap(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    """외곽 상자 사이 거리 — 실제 거리의 아래쪽 한계. 후보 쌍 좁히기에 쓴다."""
    ba, bb = bbox2(footprint(a)), bbox2(footprint(b))
    (a0, a1), (b0, b1) = zrange(a), zrange(b)
    gx = max(0.0, bb[0] - ba[2], ba[0] - bb[2])
    gy = max(0.0, bb[1] - ba[3], ba[1] - bb[3])
    gz = max(0.0, b0 - a1, a0 - b1)
    return math.sqrt(gx * gx + gy * gy + gz * gz)


def _contact_kind(g: Mapping[str, Any]) -> str:
    zov = g["z_overlap_mm"] or 0.0
    if abs(zov) <= EPS_MM and (g["overlap_area_mm2"] or 0) > EPS_MM:
        return "위아래 면이 맞닿습니다"
    if zov > EPS_MM:
        return "옆면이 맞닿습니다"
    return "모서리나 점에서 맞닿습니다"


def judge(g: Mapping[str, Any], rules: Mapping[str, Any]) -> dict[str, Any]:
    """정적 겹침 판정. 순서: 좌표계 확인 → 간섭 · 접촉 · 떨어짐 → 공차 → 최소 거리 기준과 경계."""
    tol = rules.get("tolerance_mm") if rules.get("tolerance_source") else None
    limit = rules.get("min_clear_mm") if rules.get("min_source") else None
    dist, depth, vol = g["distance_mm"] or 0.0, g["depth_mm"] or 0.0, g["volume_mm3"] or 0.0

    def done(status: str, detail: str, **extra: Any) -> dict[str, Any]:
        return {"status": status, "status_label": STATUS_KO[status], "detail": detail, **extra}
    if depth > EPS_MM and vol > 0:
        kind, detail = INTERFERE, f"겹침 체적 {vol:.3f} mm³, 떼어 놓으려면 {mm(depth)} 이상 움직여야 합니다."
    elif dist <= EPS_MM:
        kind, detail = CONTACT, _contact_kind(g) + "."
    else:
        kind, detail = CLEAR, f"최단거리 {mm(dist)}(수평 {mm(g['plane_mm'])} · 수직 {mm(g['z_gap_mm'])})."
    if not rules.get("frame_ok"):
        return done(UNDET, "두 솔리드가 같은 조립 좌표계 · 기준면에 있는지 확인하기 전이라 판정하지 않았습니다. "
                           f"수치는 참고입니다: {STATUS_KO[kind]}, {detail}", reference=kind)
    if kind == INTERFERE:
        if tol is not None and depth <= tol + EPS_MM:
            return done(UNDET, f"명목상 {mm(depth)} 겹치지만 공차 합 {mm(tol)} 안이라 판정을 보류합니다. {detail}", reference=kind)
        return done(INTERFERE, detail)
    if kind == CONTACT:
        extra = f" 공차 합 {mm(tol)}에 따라 겹치거나 떨어질 수 있습니다." if tol is not None else ""
        if limit is not None and limit > EPS_MM:
            extra += f" 최소 거리 기준 {mm(limit)}에는 못 미칩니다."
        return done(CONTACT, detail + extra)
    # 떨어짐
    if tol is not None and dist - tol <= EPS_MM:
        return done(UNDET, f"명목 {mm(dist)} 떨어졌지만 공차 합 {mm(tol)} 끝에서 닿거나 겹칠 수 있어 판정을 보류합니다.", reference=kind)
    if rules.get("min_clear_mm") is not None and not rules.get("min_source"):
        return done(CLEAR, detail + " 최소 거리 기준의 출처가 없어 기준과 견주지 않았습니다.")
    if limit is None:
        return done(CLEAR, detail + " 최소 거리 기준이 없어 떨어져 있는지만 확인했습니다.")
    if dist < limit - EPS_MM:
        return done(SHORT, f"명목 최단거리 {mm(dist)}부터 기준 {mm(limit)}보다 {mm(limit - dist)} 짧습니다.", shortfall_mm=_r(limit - dist))
    if rules.get("tolerance_mm") is None:
        return done(UNDET, f"공차 합이 없어 명목 최단거리 {mm(dist)}까지만 계산했습니다. 공차를 확인해 주세요.", reference=CLEAR)
    if tol is None:
        return done(UNDET, f"공차 합의 출처가 없어 명목 최단거리 {mm(dist)}까지만 판정에 씁니다.", reference=CLEAR)
    worst = dist - tol
    if abs(worst - limit) < EPS_MM:
        return done(UNDET, "공차 끝의 최단거리가 기준과 계산 허용오차 안에서 같아 판정을 보류합니다(경계).", worst_mm=_r(worst), reference=CLEAR)
    if worst < limit:
        return done(SHORT, f"공차를 반영하면 최단거리가 기준보다 {mm(limit - worst)} 짧습니다.", worst_mm=_r(worst), shortfall_mm=_r(limit - worst))
    return done(OK, f"공차 끝에서도 최단거리가 기준보다 {mm(worst - limit)} 깁니다.", worst_mm=_r(worst), margin_mm=_r(worst - limit))


def check_pair(a: Mapping[str, Any], b: Mapping[str, Any], rules: Mapping[str, Any], *, narrow: bool = True) -> dict[str, Any]:
    """한 쌍: 형상 유효성 → (후보 좁히기) → 계산 → 판정. a · b 는 {"id", "label", "spec"} 꼴."""
    base = {"a": a["id"], "b": b["id"], "pair": f"{a['label']} · {b['label']}"}
    for s in (a, b):
        code, why = validate(s["spec"])
        if code == INVALID:
            return {**base, "status": INVALID, "status_label": STATUS_KO[INVALID], "detail": f"{s['label']} {s['spec'].get('name', '')}: {why}",
                    "failed": s["id"]}
    for s in (a, b):
        code, why = validate(s["spec"])
        if code == UNSUPPORTED:
            return {**base, "status": UNSUPPORTED, "status_label": STATUS_KO[UNSUPPORTED], "detail": f"{s['label']} {s['spec'].get('name', '')}: {why}",
                    "failed": s["id"]}
    if narrow:
        gap = aabb_gap(a["spec"], b["spec"])
        far = (rules.get("min_clear_mm") or 0.0) + (rules.get("tolerance_mm") or 0.0) + FAR_MARGIN_MM
        if gap >= far:
            return {**base, "status": FAR, "status_label": STATUS_KO[FAR], "aabb_gap_mm": _r(gap),
                    "detail": f"외곽 상자끼리 {mm(gap)} 이상 떨어져 정밀 계산을 생략했습니다."}
    g = geometry(a["spec"], b["spec"])
    return {**base, **g, **judge(g, rules)}


# ================================================================ 한 번의 검사(여러 쌍)와 보고서
def pairs_of(ids: Sequence[str], explicit: Optional[Iterable[Sequence[str]]] = None) -> list[tuple[str, str]]:
    if explicit:
        seen: set[tuple[str, str]] = set()
        out = []
        for p in explicit:
            if len(p) != 2 or p[0] == p[1]:
                raise ValueError("쌍은 서로 다른 솔리드 두 개여야 합니다.")
            key = tuple(sorted((str(p[0]), str(p[1]))))
            if key not in seen:
                seen.add(key)  # type: ignore[arg-type]
                out.append((str(p[0]), str(p[1])))
        return out
    return list(combinations(list(dict.fromkeys(ids)), 2))


def summary(rows: Sequence[Mapping[str, Any]]) -> str:
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    parts = [f"{STATUS_KO[k]} {counts[k]}" for k in sorted(counts, key=lambda k: ORDER[k])]
    head = f"쌍 {len(rows)}개: " + " · ".join(parts) + "." if rows else "검사한 쌍이 없습니다."
    return head + " 정적 3D 겹침 · 최단거리만 계산. " + " · ".join(UNCHECKED) + " 미확인"


def run(solids: Mapping[str, Mapping[str, Any]], pairs: Sequence[tuple[str, str]], rules: Mapping[str, Any]) -> dict[str, Any]:
    """solids: id → {"id", "label", "spec", "print"}. 보고서에는 계산 도구 · 허용오차 · 제외 형상 · 실패 쌍을 남긴다(14.3)."""
    rows = []
    for a, b in pairs:
        if a not in solids or b not in solids:
            raise KeyError(a if a not in solids else b)
        rows.append(check_pair(solids[a], solids[b], rules))
    rows.sort(key=lambda r: (ORDER[r["status"]], r["pair"]))
    excluded = []
    for sid in dict.fromkeys(x for p in pairs for x in p):
        code, why = validate(solids[sid]["spec"])
        if code:
            excluded.append({"id": sid, "label": solids[sid]["label"], "name": solids[sid]["spec"].get("name", ""),
                             "status": code, "status_label": STATUS_KO[code], "why": why})
    failed = [{"pair": r["pair"], "status_label": r["status_label"], "why": r["detail"]} for r in rows if r["status"] in (INVALID, UNSUPPORTED)]
    report = {"tool": TOOL, "rule_version": RULE_VERSION, "eps_mm": EPS_MM, "far_margin_mm": FAR_MARGIN_MM,
              "excluded": excluded, "failed": failed, "unchecked": list(UNCHECKED),
              "rules": {k: rules.get(k) for k in ("frame_ok", "tolerance_mm", "tolerance_source", "min_clear_mm", "min_source")}}
    return {"rows": rows, "summary": summary(rows), "report": report,
            "counts": {k: sum(1 for r in rows if r["status"] == k) for k in STATUS_KO}}


def _view(solid: Mapping[str, Any]) -> dict[str, Any]:
    """그림용(위에서 본 모양 · 옆에서 본 Z 범위). 계산할 수 없는 솔리드는 빈 값."""
    if validate(solid["spec"])[0]:
        return {"id": solid["id"], "label": solid["label"], "shape": None}
    shape = footprint(solid["spec"])
    z0, z1 = zrange(solid["spec"])
    g = [[_r(p[0]), _r(p[1])] for p in shape[1]] if shape[0] == "poly" else [_r(v) for v in shape[1]]
    return {"id": solid["id"], "label": solid["label"], "shape": [shape[0], g], "z": [_r(z0), _r(z1)]}


def compare_runs(before: Mapping[str, Any], after: Mapping[str, Any], label: str) -> list[str]:
    """재검사에서 앞 판정을 분명히 거둔다(단위 13 · S05 와 같은 모양)."""
    was = {(r["a"], r["b"]): r for r in before.get("rows") or []}
    out = []
    for r in after.get("rows") or []:
        p = was.get((r["a"], r["b"])) or was.get((r["b"], r["a"]))
        if not p:
            continue
        if p["status"] != r["status"]:
            out.append(f"{label}의 {r['pair']} 판정({p['status_label']})을 거둡니다. 지금은 {r['status_label']}입니다.")
        elif any(p.get(k) != r.get(k) for k in ("volume_mm3", "distance_mm", "depth_mm")):
            out.append(f"{label}의 {r['pair']} 수치는 이전 조건입니다. 판정은 같지만 값이 바뀌었습니다.")
    return out


# ================================================================ 저장
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: row[i] for i, d in enumerate(cur.description)}


DDL = (
    """CREATE TABLE IF NOT EXISTS solid_bodies (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, no INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1,
        spec_json TEXT NOT NULL, print TEXT NOT NULL, deleted INTEGER NOT NULL DEFAULT 0,
        created_by TEXT NOT NULL, updated_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        UNIQUE (project_id, no))""",
    """CREATE TABLE IF NOT EXISTS solid_checks (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, no INTEGER NOT NULL, rules_json TEXT NOT NULL, snapshot_json TEXT NOT NULL,
        summary TEXT NOT NULL, supersedes TEXT NOT NULL DEFAULT '', superseded_by TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (project_id, no))""",
)


class SolidStore:
    def __init__(self, db_path: Path):
        self._db = db_path
        with closing(connect(db_path)) as conn, conn:
            for sql in DDL:
                conn.execute(sql)

    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _row
            return conn.execute(sql, args).fetchall()

    @staticmethod
    def _body(r: Mapping[str, Any]) -> dict[str, Any]:
        spec = json.loads(r["spec_json"])
        code, why = validate(spec)
        return {"id": r["id"], "no": r["no"], "label": f"S{r['no']}", "version": r["version"], "spec": spec, "print": r["print"],
                "deleted": bool(r["deleted"]), "check": {"status": code or "ready", "why": why},
                "updated_by": r["updated_by"], "updated_at": r["updated_at"]}

    def bodies(self, project_id: str, *, deleted: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM solid_bodies WHERE project_id=?" + ("" if deleted else " AND deleted=0") + " ORDER BY no"
        return [self._body(r) for r in self._all(sql, (project_id,))]

    def body(self, project_id: str, solid_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM solid_bodies WHERE project_id=? AND id=?", (project_id, solid_id))
        return self._body(rows[0]) if rows else None

    def add(self, project_id: str, raw: Mapping[str, Any], who: str) -> dict[str, Any]:
        spec = clean_spec(raw)
        sid, at = "sb" + secrets.token_hex(6), _now()
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            n = conn.execute("SELECT COUNT(*) FROM solid_bodies WHERE project_id=? AND deleted=0", (project_id,)).fetchone()[0]
            if n >= 200:
                raise ValueError("과제 하나에 솔리드는 200개까지 등록합니다.")
            no = conn.execute("SELECT COALESCE(MAX(no), 0) + 1 FROM solid_bodies WHERE project_id=?", (project_id,)).fetchone()[0]
            conn.execute("INSERT INTO solid_bodies (id, project_id, no, version, spec_json, print, created_by, updated_by, created_at, updated_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?)", (sid, project_id, no, 1, json.dumps(spec, ensure_ascii=False), fingerprint(spec), who, who, at, at))
        return self.body(project_id, sid) or {}

    def update(self, project_id: str, solid_id: str, raw: Mapping[str, Any], base_version: Any, who: str) -> dict[str, Any]:
        spec = clean_spec(raw)
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT version, deleted FROM solid_bodies WHERE project_id=? AND id=?", (project_id, solid_id)).fetchone()
            if not row or row[1]:
                raise KeyError(solid_id)
            try:
                base = int(base_version)
            except (TypeError, ValueError) as exc:
                raise ValueError("고치기 전에 읽은 판(base_version)이 필요합니다.") from exc
            if row[0] != base:
                raise LookupError(f"다른 사람이 먼저 고쳤습니다(지금 {row[0]}판). 새로 읽고 다시 고쳐 주세요.")
            conn.execute("UPDATE solid_bodies SET spec_json=?, print=?, version=version+1, updated_by=?, updated_at=? WHERE project_id=? AND id=?",
                         (json.dumps(spec, ensure_ascii=False), fingerprint(spec), who, _now(), project_id, solid_id))
        return self.body(project_id, solid_id) or {}

    def remove(self, project_id: str, solid_id: str, who: str) -> None:
        with closing(connect(self._db)) as conn, conn:
            cur = conn.execute("UPDATE solid_bodies SET deleted=1, updated_by=?, updated_at=? WHERE project_id=? AND id=? AND deleted=0",
                               (who, _now(), project_id, solid_id))
            if cur.rowcount != 1:
                raise KeyError(solid_id)

    # ------------------------------------------------------------ 검사 기록
    @staticmethod
    def _check(r: Mapping[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "no": r["no"], "label": f"CK-{r['no']}", "rules": json.loads(r["rules_json"]),
                "snapshot": json.loads(r["snapshot_json"]), "summary": r["summary"], "supersedes": r["supersedes"],
                "superseded_by": r["superseded_by"], "note": r["note"], "created_by": r["created_by"], "created_at": r["created_at"]}

    def checks(self, project_id: str) -> list[dict[str, Any]]:
        return [self._check(r) for r in self._all("SELECT * FROM solid_checks WHERE project_id=? ORDER BY no DESC", (project_id,))]

    def check(self, project_id: str, check_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM solid_checks WHERE project_id=? AND id=?", (project_id, check_id))
        return self._check(rows[0]) if rows else None

    def record(self, project_id: str, rules: Mapping[str, Any], snapshot: Mapping[str, Any], who: str, *, supersedes: str = "",
               note: str = "") -> dict[str, Any]:
        cid = "ck" + secrets.token_hex(6)
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            no = conn.execute("SELECT COALESCE(MAX(no), 0) + 1 FROM solid_checks WHERE project_id=?", (project_id,)).fetchone()[0]
            if supersedes:
                cur = conn.execute("UPDATE solid_checks SET superseded_by=? WHERE project_id=? AND id=? AND superseded_by=''",
                                   (cid, project_id, supersedes))
                if cur.rowcount != 1:
                    raise LookupError("이미 다른 사람이 이 기록을 재검사했습니다. 가장 새 기록에서 다시 해 주세요.")
            conn.execute("INSERT INTO solid_checks (id, project_id, no, rules_json, snapshot_json, summary, supersedes, note, created_by, created_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (cid, project_id, no, json.dumps(rules, ensure_ascii=False), json.dumps(snapshot, ensure_ascii=False),
                          snapshot["result"]["summary"], supersedes, _text(note, 300), who, _now()))
        return self.check(project_id, cid) or {}


class SolidService:
    """등록 솔리드 · 검사 미리보기 · 기록 · 지금 상태 · 재검사. 주소는 core/solid_routes.py."""

    def __init__(self, store: SolidStore):
        self.store = store

    def _pick(self, project_id: str, ids: Sequence[str], explicit: Any = None) -> tuple[dict[str, dict[str, Any]], list[tuple[str, str]]]:
        pairs = pairs_of([str(i) for i in ids], explicit if isinstance(explicit, list) and explicit else None)
        want = list(dict.fromkeys(x for p in pairs for x in p))
        if len(want) > MAX_SOLIDS:
            raise ValueError(f"한 번에 솔리드 {MAX_SOLIDS}개까지 검사합니다.")
        if not pairs:
            raise ValueError("솔리드를 두 개 이상 골라 주세요.")
        have = {b["id"]: b for b in self.store.bodies(project_id)}
        missing = [x for x in want if x not in have]
        if missing:
            raise KeyError(missing[0])
        return {k: have[k] for k in want}, pairs

    def preview(self, project_id: str, ids: Sequence[str], rules: Any, explicit: Any = None) -> dict[str, Any]:
        solids, pairs = self._pick(project_id, ids, explicit)
        r = clean_rules(rules if isinstance(rules, Mapping) else {})
        return {"rules": r, "result": run(solids, pairs, r), "views": [_view(s) for s in solids.values()]}

    def record(self, project_id: str, ids: Sequence[str], rules: Any, who: str, *, explicit: Any = None, supersedes: str = "",
               note: str = "") -> dict[str, Any]:
        solids, pairs = self._pick(project_id, ids, explicit)
        r = clean_rules(rules if isinstance(rules, Mapping) else {})
        snap = {"rule_version": RULE_VERSION, "pairs": [list(p) for p in pairs],
                "solids": {k: {"label": v["label"], "version": v["version"], "print": v["print"], "spec": v["spec"]} for k, v in solids.items()},
                "result": run(solids, pairs, r), "views": [_view(s) for s in solids.values()]}
        return self.store.record(project_id, r, snap, who, supersedes=supersedes, note=note)

    def state(self, project_id: str, rec: Mapping[str, Any]) -> dict[str, Any]:
        """기록이 읽은 솔리드의 지문만 견준다. 이름 · 출처만 바뀌면 그대로 유효하다."""
        if rec.get("superseded_by"):
            return {"state": "superseded", "label": STATES["superseded"], "changed": [], "gone": []}
        now_ = {b["id"]: b for b in self.store.bodies(project_id, deleted=True)}
        changed, gone = [], []
        for sid, s in rec["snapshot"]["solids"].items():
            cur = now_.get(sid)
            if cur is None or cur["deleted"]:
                gone.append(s["label"])
            elif cur["print"] != s["print"]:
                changed.append({"label": s["label"], "was": s["version"], "now": cur["version"], "by": cur["updated_by"], "at": cur["updated_at"]})
        if gone:
            return {"state": "gone", "label": STATES["gone"], "changed": changed, "gone": gone}
        if changed:
            return {"state": "recheck", "label": STATES["recheck"], "changed": changed, "gone": []}
        return {"state": "valid", "label": STATES["valid"], "changed": [], "gone": []}

    def now(self, project_id: str, rec: Mapping[str, Any]) -> dict[str, Any]:
        """당시 보기는 기록 그대로, 최신과 비교는 지금 솔리드로 같은 조건을 다시 계산한다(저장하지 않음)."""
        st = self.state(project_id, rec)
        out: dict[str, Any] = {"state": st}
        if st["state"] in ("recheck", "valid", "superseded") and not st["gone"]:
            try:
                out["result"] = self.preview(project_id, [], rec["rules"], rec["snapshot"]["pairs"])["result"]
            except (KeyError, ValueError):
                pass
        return out

    def recheck(self, project_id: str, rec: Mapping[str, Any], who: str, *, rules: Any = None) -> dict[str, Any]:
        if rec.get("superseded_by"):
            raise LookupError("이미 재검사한 기록입니다. 가장 새 기록에서 다시 해 주세요.")
        st = self.state(project_id, rec)
        if st["state"] == "gone":
            raise ValueError("검사한 솔리드가 지워졌습니다. 남은 솔리드를 골라 새로 검사해 주세요.")
        new_rules = {**rec["rules"], **clean_rules(rules)} if isinstance(rules, Mapping) else rec["rules"]
        new = self.record(project_id, [], new_rules, who, explicit=rec["snapshot"]["pairs"], supersedes=rec["id"])
        return {"check": new, "previous": {"id": rec["id"], "label": rec["label"]}, "why": st,
                "withdrawn": compare_runs(rec["snapshot"]["result"], new["snapshot"]["result"], rec["label"])}

    # ------------------------------------------------------------ 코파일럿이 다시 읽는 글
    def target_text(self, project_id: str, check_id: str) -> Optional[dict[str, Any]]:
        """코파일럿 선택 대상(kind=solid_check). 정적 겹침만 계산했다는 한계를 늘 함께 넘긴다(개선안 6.2)."""
        rec = self.store.check(project_id, check_id)
        if rec is None:
            return {"gone": True}
        st = self.state(project_id, rec)
        rows = rec["snapshot"]["result"]["rows"]
        lines = [f"{r['pair']} {r['status_label']}: {r['detail']}" for r in rows if r["status"] != FAR][:8]
        r = rec["rules"]
        srcs = [x for x in (r.get("tolerance_source"), r.get("min_source")) if x]
        text = " / ".join([f"{rec['label']} 정밀 검사({rec['created_at'][:10]}) {rec['summary']}", *lines,
                           *(["기준 출처 " + " · ".join(srcs)] if srcs else []), f"상태 {st['label']}"])
        prints = ",".join(f"{k}:{v['print']}" for k, v in sorted(rec["snapshot"]["solids"].items()))
        return {"label": f"{rec['label']} 정밀 검사", "text": text[:900], "rev": f"{rec['id']}:{st['state']}:{rev_of(prints)}",
                "screen_text": rec["label"]}


def rev_of(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:10]
