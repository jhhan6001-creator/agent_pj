"""Core PR 3: 3단계 사내 회로 모음집 파서.

- Tier 0 (신뢰도 1.0, LLM 0토큰): 동반 ASCII 넷리스트(KiCad .net S-식 · IPC-D-356) · BOM(.csv/.xlsx) 결정적 파싱.
- Tier 1 (신뢰도 0.75~0.90, LLM 0토큰): PyMuPDF 벡터 선분 + 좌표 텍스트. 교차점 반경 2.5pt 안의 채워진 원(접속점)이
  있을 때만 접속으로 보고, 없으면 단순 교차선으로 분리한다. RefDes · 넷 라벨은 가장 가까운 선분 끝점에 붙인다.
  결과는 epistemic_state="extracted" 로 두며 사람이 확인하기 전에는 핀 바인딩에 쓰지 않는다.
- Tier 2 (래스터 · 스캔): 벡터 선분이 없으면 관심 영역 300 DPI 국소 크롭 요청만 만들고 needs_evidence 를 붙인다
  (판독 결과는 unconfirmed 후보이며 확인 전 핀 바인딩 금지). 이 모듈은 Vision 호출을 하지 않는다.
"""
from __future__ import annotations

import csv
import io
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

REFDES_RE = re.compile(r"^(R|C|L|U|Q|D|J|TP|FB|SW)\d+[A-Z]?$")
NET_LABEL_RE = re.compile(r"^(SIG-[A-Z0-9-]+|[A-Z][A-Z0-9_]{2,}(?:_[A-Z0-9]+)*)$")
JUNCTION_R = 2.5
SNAP = 1.0


# ---------------------------------------------------------------------- Tier 0
def parse_kicad_net(text: str) -> dict:
    nets = []
    for m in re.finditer(r'\(net\s+\(code\s+"?(\d+)"?\)\s+\(name\s+"([^"]*)"\)(.*?)\)\s*(?=\(net\s|\)\s*\)\s*$|$)', text, re.S):
        nodes = re.findall(r'\(node\s+\(ref\s+"?([^")\s]+)"?\)\s+\(pin\s+"?([^")\s]+)"?\)', m.group(3))
        nets.append({"net_id": m.group(2).lstrip("/") or f"N{m.group(1)}", "pins": [[r, p] for r, p in nodes],
                     "epistemic_state": "verified", "source_locator": "netlist:kicad", "confidence": 1.0})
    comps = [{"refdes": r, "part_number": v or None, "epistemic_state": "verified", "source_locator": "netlist:kicad"}
             for r, v in re.findall(r'\(comp\s+\(ref\s+"?([^")\s]+)"?\)\s+\(value\s+"?([^")]*)"?\)', text)]
    return {"tier": 0, "format": "kicad_net", "nets": nets, "components": comps}


def parse_ipc356(text: str) -> dict:
    by_net: dict[str, list[list[str]]] = defaultdict(list)
    for line in text.splitlines():
        if not line.startswith("317"):
            continue
        m = re.match(r"^317(\S+)\s+(\S+)\s+-(\S+)", line)
        if not m or m.group(2).upper() == "VIA":
            continue
        net, ref, pin = m.group(1), m.group(2), m.group(3)
        if [ref, pin] not in by_net[net]:
            by_net[net].append([ref, pin])
    nets = [{"net_id": n, "pins": p, "epistemic_state": "verified", "source_locator": "netlist:ipc-d-356",
             "confidence": 1.0} for n, p in by_net.items()]
    return {"tier": 0, "format": "ipc_d_356", "nets": nets, "components": []}


BOM_REF = ("refdes", "reference", "designator", "ref")
BOM_PART = ("part_number", "mpn", "part", "manufacturer part number", "value")


def parse_bom_rows(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        low = {str(k).strip().lower(): (str(v).strip() if v is not None else "") for k, v in row.items()}
        ref = next((low[k] for k in BOM_REF if low.get(k)), "")
        part = next((low[k] for k in BOM_PART if low.get(k)), "")
        for r in re.split(r"[,\s]+", ref):
            if REFDES_RE.match(r):
                out.append({"refdes": r, "part_number": part or None, "epistemic_state": "verified" if part else "unknown",
                            "source_locator": "bom"})
    return out


def parse_bom(path: Path) -> list[dict]:
    path = Path(path)
    if path.suffix.lower() == ".csv":
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        return parse_bom_rows(list(csv.DictReader(io.StringIO(text))))
    from openpyxl import load_workbook

    ws = load_workbook(path, read_only=True, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    head = [str(h or "") for h in rows[0]]
    return parse_bom_rows([dict(zip(head, r)) for r in rows[1:]])


def tier0(paths: list[Path]) -> dict:
    nets, comps, sources = [], [], []
    for p in paths:
        p = Path(p)
        suf = p.suffix.lower()
        if suf == ".net":
            r = parse_kicad_net(p.read_text(encoding="utf-8", errors="replace"))
        elif suf in (".ipc", ".356", ".d356"):
            r = parse_ipc356(p.read_text(encoding="utf-8", errors="replace"))
        elif suf in (".csv", ".xlsx"):
            comps += parse_bom(p)
            sources.append(p.name)
            continue
        else:
            continue
        nets += r["nets"]
        comps += r["components"]
        sources.append(p.name)
    return {"tier": 0, "confidence": 1.0, "nets": nets, "components": comps, "sources": sources}


# ---------------------------------------------------------------------- Tier 1 (벡터 PDF)
def _segments(drawings: list[dict]) -> tuple[list[tuple], list[tuple]]:
    segs, dots = [], []
    for d in drawings:
        items = d.get("items") or []
        if d.get("fill") is not None and items and all(it[0] == "c" for it in items):
            rect = d.get("rect")
            if rect is not None and max(rect.width, rect.height) <= 2 * JUNCTION_R + 1:
                dots.append(((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2))
            continue
        for it in items:
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.x - b.x) < 0.5 or abs(a.y - b.y) < 0.5:
                    segs.append((a.x, a.y, b.x, b.y))
            elif it[0] == "re" and d.get("fill") is not None:
                r = it[1]
                if max(r.width, r.height) <= 2 * JUNCTION_R + 1:
                    dots.append(((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))
    return segs, dots


def _cross(h, v) -> tuple[float, float] | None:
    hx0, hx1, hy = min(h[0], h[2]), max(h[0], h[2]), h[1]
    vy0, vy1, vx = min(v[1], v[3]), max(v[1], v[3]), v[0]
    if hx0 - SNAP <= vx <= hx1 + SNAP and vy0 - SNAP <= hy <= vy1 + SNAP:
        return vx, hy
    return None


def _nets_from_segments(segs: list[tuple], dots: list[tuple]) -> tuple[list[set[int]], list[dict]]:
    """끝점이 맞닿은 선분은 같은 넷. 중간 교차는 접속점(채워진 원)이 있을 때만 접속."""
    parent = list(range(len(segs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        parent[find(a)] = find(b)

    ends = defaultdict(list)
    for i, s in enumerate(segs):
        for pt in ((s[0], s[1]), (s[2], s[3])):
            ends[(round(pt[0] / SNAP), round(pt[1] / SNAP))].append(i)
    for ids in ends.values():
        for j in ids[1:]:
            union(ids[0], j)
    crossings = []
    hs = [i for i, s in enumerate(segs) if abs(s[1] - s[3]) < 0.5]
    vs = [i for i, s in enumerate(segs) if abs(s[0] - s[2]) < 0.5 and i not in hs]
    for h in hs:
        for v in vs:
            pt = _cross(segs[h], segs[v])
            if pt is None:
                continue
            at_end = any(math.dist(pt, e) <= SNAP for e in ((segs[h][0], segs[h][1]), (segs[h][2], segs[h][3]),
                                                             (segs[v][0], segs[v][1]), (segs[v][2], segs[v][3])))
            if at_end:
                continue
            dot = any(math.dist(pt, d) <= JUNCTION_R for d in dots)
            crossings.append({"x": round(pt[0], 1), "y": round(pt[1], 1), "junction": dot})
            if dot:
                union(h, v)
    groups = defaultdict(set)
    for i in range(len(segs)):
        groups[find(i)].add(i)
    return list(groups.values()), crossings


def tier1_page(page) -> dict:
    drawings = page.get_drawings()
    segs, dots = _segments(drawings)
    if not segs:
        return {"tier": 1, "vector": False}
    groups, crossings = _nets_from_segments(segs, dots)
    texts = []
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                t = span.get("text", "").strip()
                if t:
                    x0, y0, x1, y1 = span["bbox"]
                    texts.append({"text": t, "bbox": (x0, y0, x1, y1)})

    def nearest_group(bbox):
        x0, y0, x1, y1 = bbox
        best, bd = None, 1e9
        for gi, g in enumerate(groups):
            for i in g:
                s = segs[i]
                for px, py in ((s[0], s[1]), (s[2], s[3])):
                    d = math.hypot(max(x0 - px, 0, px - x1), max(y0 - py, 0, py - y1))
                    if d < bd:
                        best, bd = gi, d
        return best, bd

    refdes, labels = [], defaultdict(list)
    for t in texts:
        if REFDES_RE.match(t["text"]):
            gi, d = nearest_group(t["bbox"])
            refdes.append({"refdes": t["text"], "net_group": gi, "distance_pt": round(d, 1)})
        elif NET_LABEL_RE.match(t["text"]):
            gi, d = nearest_group(t["bbox"])
            if gi is not None and d <= 20:
                labels[gi].append(t["text"])
    nets = []
    for gi, g in enumerate(groups):
        confidence = 0.9 if labels.get(gi) else 0.75
        nets.append({"net_id": (labels.get(gi) or [f"P{page.number + 1}_N{gi + 1}"])[0], "segments": len(g),
                     "refdes": sorted({r["refdes"] for r in refdes if r["net_group"] == gi}),
                     "confidence": confidence, "epistemic_state": "extracted",
                     "source_locator": f"page:{page.number + 1}"})
    return {"tier": 1, "vector": True, "nets": nets, "crossings": crossings, "refdes": refdes,
            "junction_dots": len(dots)}


def tier2_requests(page, regions: list[tuple[float, float, float, float]] | None = None) -> list[dict]:
    """래스터 · 스캔 페이지: 판독 요청(국소 크롭)만 만든다. 확인 전 핀 바인딩 금지."""
    rect = page.rect
    regions = regions or [(rect.x0, rect.y0, rect.x1, rect.y1)]
    return [{"page": page.number + 1, "bbox": [round(v, 1) for v in r], "dpi": 300, "needs_evidence": True,
             "epistemic_state": "unconfirmed", "pin_binding_allowed": False} for r in regions]


def parse_pdf(path: Path) -> dict:
    import pymupdf

    out: dict[str, Any] = {"pages": [], "tier2_requests": []}
    with pymupdf.open(str(path)) as doc:
        for page in doc:
            r = tier1_page(page)
            if r.get("vector"):
                out["pages"].append({"page": page.number + 1, **r})
            else:
                out["tier2_requests"] += tier2_requests(page)
    return out
