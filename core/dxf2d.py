"""Platform 4.22.0: 2D 도면(DXF ASCII) 읽기 — 설계함 · 평면 정합 검사용.

외부 라이브러리 없이 ENTITIES 구역의 LINE · ARC · CIRCLE · LWPOLYLINE · POLYLINE 만 읽는다.
- 단위는 $INSUNITS 에서만 정한다. 없거나 0(단위 없음)이면 「단위 미확인」으로 두고 추측하지 않는다.
- 끊긴 윤곽은 이어 붙이지 않는다. 끝점이 정확히(계산 허용오차 안) 만나는 것만 한 윤곽으로 본다.
- 블록 참조(INSERT) · 타원 · 스플라인 등 읽지 않은 도형은 개수와 레이어를 남긴다(검사에서 빠졌음을 알리기 위해).
판정은 이 모듈이 하지 않는다. 좌표 · 원 · 닫힌 윤곽을 원본 곡선(선분 · 호) 그대로 넘긴다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

EPS_MM = 1e-3  # 계산 허용오차(mm). 이보다 가까운 끝점은 같은 점으로 본다
INSUNITS_MM = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 8: 25.4e-6, 9: 0.0254, 10: 914.4}
INSUNITS_NAME = {0: "단위 없음", 1: "inch", 2: "feet", 4: "mm", 5: "cm", 6: "m", 8: "microinch", 9: "mil", 10: "yard"}
TAU = 2 * math.pi


class DxfError(ValueError):
    pass


# ---------------------------------------------------------------- 기본 도형
@dataclass(frozen=True)
class Seg:
    a: tuple[float, float]
    b: tuple[float, float]

    @property
    def ends(self) -> tuple[tuple[float, float], tuple[float, float]]:
        return self.a, self.b

    def reversed(self) -> "Seg":
        return Seg(self.b, self.a)

    def length(self) -> float:
        return math.dist(self.a, self.b)


@dataclass(frozen=True)
class Arc:
    """중심 c, 반지름 r, 시작각 s(라디안), 회전량 sweep(+ 반시계, - 시계). 원은 sweep=±2π."""
    c: tuple[float, float]
    r: float
    s: float
    sweep: float

    def point(self, t: float) -> tuple[float, float]:
        ang = self.s + self.sweep * t
        return (self.c[0] + self.r * math.cos(ang), self.c[1] + self.r * math.sin(ang))

    @property
    def ends(self) -> tuple[tuple[float, float], tuple[float, float]]:
        return self.point(0.0), self.point(1.0)

    def reversed(self) -> "Arc":
        return Arc(self.c, self.r, self.s + self.sweep, -self.sweep)

    def full(self) -> bool:
        return abs(abs(self.sweep) - TAU) < 1e-9

    def contains_angle(self, ang: float) -> bool:
        if self.full():
            return True
        lo, sw = (self.s, self.sweep) if self.sweep >= 0 else (self.s + self.sweep, -self.sweep)
        d = (ang - lo) % TAU
        return d <= sw + 1e-12

    def length(self) -> float:
        return abs(self.sweep) * self.r


Prim = Any  # Seg | Arc


def transform_prim(p: Prim, m: "Xform") -> Prim:
    if isinstance(p, Seg):
        return Seg(m.apply(p.a), m.apply(p.b))
    c = m.apply(p.c)
    s = m.angle(p.s)
    sweep = -p.sweep if m.mirror else p.sweep
    return Arc(c, p.r * m.scale, s, sweep)


@dataclass(frozen=True)
class Xform:
    """점 → (mirror 면 x 반전) → 회전 θ → 이동 (tx, ty). scale 은 단위 환산에만 쓴다(정렬에서 확대·축소 금지)."""
    theta: float = 0.0
    tx: float = 0.0
    ty: float = 0.0
    mirror: bool = False
    scale: float = 1.0

    def apply(self, p: tuple[float, float]) -> tuple[float, float]:
        x, y = p[0] * self.scale, p[1] * self.scale
        if self.mirror:
            x = -x
        ct, st = math.cos(self.theta), math.sin(self.theta)
        return (ct * x - st * y + self.tx, st * x + ct * y + self.ty)

    def angle(self, a: float) -> float:
        if self.mirror:
            a = math.pi - a
        return a + self.theta

    def as_dict(self) -> dict[str, Any]:
        return {"rotation_deg": round(math.degrees(self.theta) % 360, 6), "tx_mm": round(self.tx, 6), "ty_mm": round(self.ty, 6),
                "mirror": self.mirror, "scale": self.scale}


# ---------------------------------------------------------------- 그룹 코드 읽기
def _pairs(text: str) -> list[tuple[int, str]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(lines) % 2:
        lines = lines[:-1] if not lines[-1].strip() else lines + [""]
    out: list[tuple[int, str]] = []
    for i in range(0, len(lines) - 1, 2):
        code = lines[i].strip()
        if not code:
            continue
        try:
            out.append((int(code), lines[i + 1].strip()))
        except ValueError as exc:
            raise DxfError(f"DXF 형식이 아닙니다({i + 1}번째 줄의 그룹 코드를 읽지 못함).") from exc
    return out


def _sections(pairs: list[tuple[int, str]]) -> dict[str, list[tuple[int, str]]]:
    out: dict[str, list[tuple[int, str]]] = {}
    i = 0
    while i < len(pairs):
        if pairs[i] == (0, "SECTION") and i + 1 < len(pairs) and pairs[i + 1][0] == 2:
            name = pairs[i + 1][1].upper()
            j = i + 2
            while j < len(pairs) and pairs[j] != (0, "ENDSEC"):
                j += 1
            out[name] = pairs[i + 2:j]
            i = j
        i += 1
    return out


def _entities(body: list[tuple[int, str]]) -> list[tuple[str, list[tuple[int, str]]]]:
    out: list[tuple[str, list[tuple[int, str]]]] = []
    for code, val in body:
        if code == 0:
            out.append((val.upper(), []))
        elif out:
            out[-1][1].append((code, val))
    return out


def _f(groups: list[tuple[int, str]], code: int, default: Optional[float] = None) -> Optional[float]:
    for c, v in groups:
        if c == code:
            try:
                return float(v)
            except ValueError as exc:
                raise DxfError(f"숫자가 아닌 값({code}: {v[:20]})") from exc
    return default


def _s(groups: list[tuple[int, str]], code: int, default: str = "") -> str:
    for c, v in groups:
        if c == code:
            return v
    return default


def _bulge_arc(p0: tuple[float, float], p1: tuple[float, float], bulge: float) -> Prim:
    if abs(bulge) < 1e-12:
        return Seg(p0, p1)
    theta = 4 * math.atan(bulge)  # 부호 있는 중심각(+ 반시계)
    chord = math.dist(p0, p1)
    if chord < 1e-12:
        return Seg(p0, p1)
    r = chord / (2 * abs(math.sin(theta / 2)))
    mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
    ux, uy = (p1[0] - p0[0]) / chord, (p1[1] - p0[1]) / chord
    k = (chord / 2) * (1 - bulge * bulge) / (2 * bulge)  # 현 중점에서 왼쪽 법선 방향으로 중심까지
    cx, cy = mx - uy * k, my + ux * k
    s = math.atan2(p0[1] - cy, p0[0] - cx)
    return Arc((cx, cy), r, s, theta)


# ---------------------------------------------------------------- 결과
@dataclass
class Loop:
    prims: list[Prim]
    layer: str
    source: str  # polyline | chain | circle

    def area(self) -> float:
        """부호 있는 넓이(반시계 +). 호는 현과 활꼴 넓이를 더한다."""
        total = 0.0
        for p in self.prims:
            a, b = p.ends
            total += (a[0] * b[1] - b[0] * a[1]) / 2
            if isinstance(p, Arc):
                th = p.sweep
                total += p.r * p.r * (th - math.sin(th)) / 2
        return total

    def sample(self, per_arc: int = 48) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        for p in self.prims:
            if isinstance(p, Seg):
                pts.append(p.a)
            else:
                n = max(4, int(per_arc * abs(p.sweep) / TAU) + 1)
                pts.extend(p.point(i / n) for i in range(n))
        return pts

    def bbox(self) -> tuple[float, float, float, float]:
        pts = self.sample(96)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def contains(self, pt: tuple[float, float]) -> bool:
        """위치 관계(안 · 밖) 분류용. 수치 판정에는 쓰지 않는다."""
        poly = self.sample(256)
        x, y = pt
        inside = False
        for i in range(len(poly)):
            (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % len(poly)]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                inside = not inside
        return inside

    def transformed(self, m: Xform) -> "Loop":
        return Loop([transform_prim(p, m) for p in self.prims], self.layer, self.source)


@dataclass
class Circle:
    c: tuple[float, float]
    r: float
    layer: str

    def transformed(self, m: Xform) -> "Circle":
        return Circle(m.apply(self.c), self.r * m.scale, self.layer)


@dataclass
class Drawing:
    units_code: Optional[int]
    loops: list[Loop] = field(default_factory=list)
    circles: list[Circle] = field(default_factory=list)
    open_chains: list[dict[str, Any]] = field(default_factory=list)
    branch_points: list[tuple[float, float]] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    skipped_layers: dict[str, list[str]] = field(default_factory=dict)
    layers: list[str] = field(default_factory=list)
    duplicates: int = 0

    @property
    def mm_per_unit(self) -> Optional[float]:
        return INSUNITS_MM.get(self.units_code or 0)

    @property
    def units_label(self) -> str:
        return INSUNITS_NAME.get(self.units_code if self.units_code is not None else 0, f"코드 {self.units_code}")


# ---------------------------------------------------------------- 읽기
def parse(text: str) -> Drawing:
    if text.startswith("AutoCAD Binary DXF"):
        raise DxfError("이진 DXF 는 아직 읽지 못합니다. ASCII DXF 로 다시 저장해 올려 주세요.")
    pairs = _pairs(text)
    sec = _sections(pairs)
    if "ENTITIES" not in sec:
        raise DxfError("DXF 의 ENTITIES 구역을 찾지 못했습니다.")
    units: Optional[int] = None
    head = sec.get("HEADER", [])
    for i, (c, v) in enumerate(head):
        if c == 9 and v.upper() == "$INSUNITS" and i + 1 < len(head):
            try:
                units = int(float(head[i + 1][1]))
            except ValueError:
                units = None
    dw = Drawing(units_code=units)
    loose: list[tuple[Prim, str]] = []
    layers: set[str] = set()
    ents = _entities(sec["ENTITIES"])
    i = 0

    def skip(kind: str, layer: str) -> None:
        dw.skipped[kind] = dw.skipped.get(kind, 0) + 1
        dw.skipped_layers.setdefault(kind, [])
        if layer not in dw.skipped_layers[kind]:
            dw.skipped_layers[kind].append(layer)

    while i < len(ents):
        kind, g = ents[i]
        layer = _s(g, 8, "0")
        flip = (_f(g, 230, 1.0) or 1.0) < 0  # 돌출 방향이 -Z 면 x 가 거울상
        fx = (lambda p: (-p[0], p[1])) if flip else (lambda p: p)
        if kind in ("LINE", "ARC", "CIRCLE", "LWPOLYLINE", "POLYLINE"):
            layers.add(layer)
        if kind == "LINE":
            a = (_f(g, 10, 0.0), _f(g, 20, 0.0))
            b = (_f(g, 11, 0.0), _f(g, 21, 0.0))
            if math.dist(a, b) > 0:
                loose.append((Seg(fx(a), fx(b)), layer))
        elif kind in ("ARC", "CIRCLE"):
            c = fx((_f(g, 10, 0.0), _f(g, 20, 0.0)))
            r = _f(g, 40, 0.0) or 0.0
            if r <= 0:
                skip(kind + "(반지름 0)", layer)
            elif kind == "CIRCLE":
                dw.circles.append(Circle(c, r, layer))
            else:
                s, e = math.radians(_f(g, 50, 0.0)), math.radians(_f(g, 51, 0.0))
                if flip:
                    s, e = math.pi - e, math.pi - s
                sweep = (e - s) % TAU or TAU
                loose.append((Arc(c, r, s, sweep), layer))
        elif kind == "LWPOLYLINE":
            pts: list[list[float]] = []
            for code, val in g:
                if code == 10:
                    pts.append([float(val), 0.0, 0.0])
                elif code == 20 and pts:
                    pts[-1][1] = float(val)
                elif code == 42 and pts:
                    pts[-1][2] = float(val)
            closed = int(_f(g, 70, 0.0) or 0) & 1
            _poly(dw, loose, [(fx((p[0], p[1])), -p[2] if flip else p[2]) for p in pts], bool(closed), layer)
        elif kind == "POLYLINE":
            flags = int(_f(g, 70, 0.0) or 0)
            verts: list[tuple[tuple[float, float], float]] = []
            j = i + 1
            while j < len(ents) and ents[j][0] == "VERTEX":
                vg = ents[j][1]
                verts.append((fx((_f(vg, 10, 0.0), _f(vg, 20, 0.0))), (-1 if flip else 1) * (_f(vg, 42, 0.0) or 0.0)))
                j += 1
            if j < len(ents) and ents[j][0] == "SEQEND":
                j += 1
            if flags & (8 | 16 | 64):  # 3D 다각선 · 면
                skip("POLYLINE(3D)", layer)
            else:
                _poly(dw, loose, verts, bool(flags & 1), layer)
            i = j
            continue
        elif kind in ("VERTEX", "SEQEND"):
            pass
        elif kind in ("TEXT", "MTEXT", "DIMENSION", "POINT", "HATCH", "LEADER", "MULTILEADER", "VIEWPORT"):
            pass  # 주석 · 치수는 형상이 아니다
        else:
            skip(kind, layer)
        i += 1
    _chain(dw, loose)
    dw.layers = sorted(layers)
    _dedupe(dw)
    return dw


def _poly(dw: Drawing, loose: list[tuple[Prim, str]], verts: list[tuple[tuple[float, float], float]], closed: bool, layer: str) -> None:
    if len(verts) < 2:
        return
    prims: list[Prim] = []
    n = len(verts)
    for k in range(n if closed else n - 1):
        (p0, bulge), (p1, _) = verts[k], verts[(k + 1) % n]
        if math.dist(p0, p1) > 0:
            prims.append(_bulge_arc(p0, p1, bulge))
    if not prims:
        return
    if closed:
        dw.loops.append(Loop(prims, layer, "polyline"))
    else:
        loose.extend((p, layer) for p in prims)


def _key(p: tuple[float, float], tol: float) -> tuple[int, int]:
    return (round(p[0] / tol), round(p[1] / tol))


def _chain(dw: Drawing, loose: list[tuple[Prim, str]]) -> None:
    """끝점이 정확히 만나는 선 · 호만 잇는다. 한 점에 셋 이상 모이면 갈림점으로 남기고 그 갈래는 열린 윤곽으로 둔다."""
    tol = 1e-6
    if not loose:
        return
    # 같은 점 판단: 허용오차 격자의 이웃 칸까지 본다
    nodes: list[tuple[float, float]] = []
    grid: dict[tuple[int, int], list[int]] = {}

    def node_of(p: tuple[float, float]) -> int:
        k = _key(p, 1e-4)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for idx in grid.get((k[0] + dx, k[1] + dy), []):
                    if math.dist(nodes[idx], p) <= tol + 1e-9 * (abs(p[0]) + abs(p[1])):
                        return idx
        nodes.append(p)
        grid.setdefault(k, []).append(len(nodes) - 1)
        return len(nodes) - 1

    edges = []  # (u, v, prim, layer)
    adj: dict[int, list[int]] = {}
    for prim, layer in loose:
        a, b = prim.ends
        u, v = node_of(a), node_of(b)
        edges.append((u, v, prim, layer))
        adj.setdefault(u, []).append(len(edges) - 1)
        adj.setdefault(v, []).append(len(edges) - 1)
    branch = {n for n, es in adj.items() if len(es) > 2}
    dw.branch_points = [nodes[n] for n in sorted(branch)]
    used = [False] * len(edges)
    # 1) 끝이 열린 갈래(차수 1 또는 갈림점에서 시작) → 열린 윤곽
    starts = [n for n, es in adj.items() if len(es) != 2]
    for s in starts:
        for e0 in adj[s]:
            if used[e0]:
                continue
            path, cur, e = [], s, e0
            while True:
                used[e] = True
                u, v, prim, layer = edges[e]
                prim = prim if u == cur else prim.reversed()
                nxt = v if u == cur else u
                path.append((prim, layer))
                cur = nxt
                if len(adj[cur]) != 2:
                    break
                e = next((x for x in adj[cur] if not used[x]), -1)
                if e < 0:
                    break
            a = path[0][0].ends[0]
            b = path[-1][0].ends[1]
            dw.open_chains.append({"layer": path[0][1], "start": [round(a[0], 6), round(a[1], 6)], "end": [round(b[0], 6), round(b[1], 6)],
                                   "gap": round(math.dist(a, b), 6), "pieces": len(path),
                                   "prims": [p for p, _ in path]})
    # 2) 나머지는 모두 차수 2 → 닫힌 고리
    for e0 in range(len(edges)):
        if used[e0]:
            continue
        u0 = edges[e0][0]
        path, cur, e = [], u0, e0
        while not used[e]:
            used[e] = True
            u, v, prim, layer = edges[e]
            prim = prim if u == cur else prim.reversed()
            cur = v if u == cur else u
            path.append((prim, layer))
            e = next((x for x in adj[cur] if not used[x]), e)
        dw.loops.append(Loop([p for p, _ in path], path[0][1], "chain"))


def _dedupe(dw: Drawing) -> None:
    """같은 윤곽이 겹쳐 그려진 경우(넓이 · 외곽 상자가 같음) 하나만 남기고 수를 센다."""
    seen: list[tuple[float, tuple[float, ...]]] = []
    keep: list[Loop] = []
    for lp in dw.loops:
        sig = (round(abs(lp.area()), 4), tuple(round(v, 4) for v in lp.bbox()))
        if sig in seen:
            dw.duplicates += 1
            continue
        seen.append(sig)
        keep.append(lp)
    dw.loops = keep
    cs: list[Circle] = []
    for c in dw.circles:
        if any(math.dist(c.c, o.c) < 1e-6 and abs(c.r - o.r) < 1e-6 for o in cs):
            dw.duplicates += 1
            continue
        cs.append(c)
    dw.circles = cs


# ---------------------------------------------------------------- 거리 (원본 곡선 그대로)
def _proj_seg(p: tuple[float, float], s: Seg) -> tuple[float, float]:
    (ax, ay), (bx, by) = s.a, s.b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
    return (ax + t * dx, ay + t * dy)


def _near_on_arc(p: tuple[float, float], a: Arc) -> tuple[float, float]:
    ang = math.atan2(p[1] - a.c[1], p[0] - a.c[0])
    if (p[0], p[1]) != a.c and a.contains_angle(ang):
        return (a.c[0] + a.r * math.cos(ang), a.c[1] + a.r * math.sin(ang))
    e0, e1 = a.ends
    return e0 if math.dist(p, e0) <= math.dist(p, e1) else e1


def _near(p: tuple[float, float], q: Prim) -> tuple[float, float]:
    return _proj_seg(p, q) if isinstance(q, Seg) else _near_on_arc(p, q)


def _seg_hits(s: Seg, t: Seg) -> Optional[tuple[float, float]]:
    (x1, y1), (x2, y2), (x3, y3), (x4, y4) = s.a, s.b, t.a, t.b
    d = (x2 - x1) * (y4 - y3) - (y2 - y1) * (x4 - x3)
    if abs(d) < 1e-15:
        return None
    u = ((x3 - x1) * (y4 - y3) - (y3 - y1) * (x4 - x3)) / d
    v = ((x3 - x1) * (y2 - y1) - (y3 - y1) * (x2 - x1)) / d
    if -1e-12 <= u <= 1 + 1e-12 and -1e-12 <= v <= 1 + 1e-12:
        return (x1 + u * (x2 - x1), y1 + u * (y2 - y1))
    return None


def _circle_line_hits(a: Arc, s: Seg) -> list[tuple[float, float]]:
    (x1, y1), (x2, y2) = s.a, s.b
    dx, dy = x2 - x1, y2 - y1
    fx, fy = x1 - a.c[0], y1 - a.c[1]
    A = dx * dx + dy * dy
    B = 2 * (fx * dx + fy * dy)
    C = fx * fx + fy * fy - a.r * a.r
    disc = B * B - 4 * A * C
    if A == 0 or disc < 0:
        return []
    out = []
    for sgn in (-1, 1):
        t = (-B + sgn * math.sqrt(disc)) / (2 * A)
        if -1e-12 <= t <= 1 + 1e-12:
            p = (x1 + t * dx, y1 + t * dy)
            if a.contains_angle(math.atan2(p[1] - a.c[1], p[0] - a.c[0])):
                out.append(p)
    return out


def _circle_circle_hits(a: Arc, b: Arc) -> list[tuple[float, float]]:
    d = math.dist(a.c, b.c)
    if d == 0 or d > a.r + b.r or d < abs(a.r - b.r):
        return []
    x = (d * d + a.r * a.r - b.r * b.r) / (2 * d)
    h = math.sqrt(max(0.0, a.r * a.r - x * x))
    ux, uy = (b.c[0] - a.c[0]) / d, (b.c[1] - a.c[1]) / d
    mx, my = a.c[0] + x * ux, a.c[1] + x * uy
    out = []
    for sgn in (-1, 1):
        p = (mx - sgn * h * uy, my + sgn * h * ux)
        if a.contains_angle(math.atan2(p[1] - a.c[1], p[0] - a.c[0])) and b.contains_angle(math.atan2(p[1] - b.c[1], p[0] - b.c[0])):
            out.append(p)
    return out


def prim_distance(p: Prim, q: Prim) -> tuple[float, tuple[float, float], tuple[float, float]]:
    """(최단거리, p 위 점, q 위 점). 교차하면 0 과 교점."""
    hit: Optional[tuple[float, float]] = None
    if isinstance(p, Seg) and isinstance(q, Seg):
        hit = _seg_hits(p, q)
    elif isinstance(p, Arc) and isinstance(q, Seg):
        hs = _circle_line_hits(p, q)
        hit = hs[0] if hs else None
    elif isinstance(p, Seg) and isinstance(q, Arc):
        hs = _circle_line_hits(q, p)
        hit = hs[0] if hs else None
    else:
        hs = _circle_circle_hits(p, q)
        hit = hs[0] if hs else None
    if hit is not None:
        return 0.0, hit, hit
    cands: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for e in p.ends:
        cands.append((e, _near(e, q)))
    for e in q.ends:
        cands.append((_near(e, p), e))
    if isinstance(p, Arc) or isinstance(q, Arc):
        if isinstance(p, Arc) and isinstance(q, Arc):
            d = math.dist(p.c, q.c)
            if d > 0:
                u = ((q.c[0] - p.c[0]) / d, (q.c[1] - p.c[1]) / d)
                for s1 in (1, -1):
                    for s2 in (1, -1):
                        a1 = (p.c[0] + s1 * p.r * u[0], p.c[1] + s1 * p.r * u[1])
                        a2 = (q.c[0] + s2 * q.r * u[0], q.c[1] + s2 * q.r * u[1])
                        if p.contains_angle(math.atan2(a1[1] - p.c[1], a1[0] - p.c[0])) and \
                                q.contains_angle(math.atan2(a2[1] - q.c[1], a2[0] - q.c[0])):
                            cands.append((a1, a2))
        else:
            arc, seg = (p, q) if isinstance(p, Arc) else (q, p)
            foot = _proj_seg(arc.c, seg)
            on_arc = _near_on_arc(foot, arc)
            pair = (on_arc, foot) if arc is p else (foot, on_arc)
            cands.append(pair)
    best = min(cands, key=lambda ab: math.dist(*ab))
    return math.dist(*best), best[0], best[1]


def set_distance(ps: Iterable[Prim], qs: Iterable[Prim]) -> tuple[float, tuple[float, float], tuple[float, float]]:
    best = (math.inf, (0.0, 0.0), (0.0, 0.0))
    qs = list(qs)
    for p in ps:
        for q in qs:
            r = prim_distance(p, q)
            if r[0] < best[0]:
                best = r
                if r[0] == 0:
                    return best
    return best


# ---------------------------------------------------------------- 화면용 묶음
def prim_json(p: Prim) -> dict[str, Any]:
    if isinstance(p, Seg):
        return {"t": "l", "a": [round(p.a[0], 5), round(p.a[1], 5)], "b": [round(p.b[0], 5), round(p.b[1], 5)]}
    a, b = p.ends
    return {"t": "a", "c": [round(p.c[0], 5), round(p.c[1], 5)], "r": round(p.r, 5), "a": [round(a[0], 5), round(a[1], 5)],
            "b": [round(b[0], 5), round(b[1], 5)], "sweep": round(math.degrees(p.sweep), 5)}
