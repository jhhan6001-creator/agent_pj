"""Core PR 3: 이분 핀-넷 하이퍼그래프 IR(topology.json v2) + 결정적 Matrix ERC + 최소 절단 독립 차단 증명 + Sugiyama 다중 시트.

- 하나의 topology v2 에서 net_signals.csv · pinmap.csv · probes.csv · bom_review.xlsx · topology.svg 를 함께 만든다(단일 진실 원천).
- ERC 5종: 다중 드라이버 경합, 떠 있는 입력, 전압 도메인 교차, HW/FW/시험 극성 불일치, MCU 를 뺀 독립 HW 차단 경로 부재.
- 독립 차단 증명은 구조적 필요조건이다: MCU 를 제거한 그래프에서 차단 신호 → 구동 허용 신호 경로가 없으면 단일 고장 안전 미충족으로
  차단한다. 경로가 있다는 사실만으로 극성 · 타이밍까지 보증하지는 않는다(실기 확인 필요).
- 레이아웃: 위상 계층(Kahn) + 2-pass 무게중심 교차 최소화. 노드 12개 초과 시 블록별 시트 분할 + 시트 경계 넷에 양방향
  Off-Sheet Connector 를 만들고 원본 연결을 하나도 잃지 않는다. unknown 연결은 점선 + '? 미확인' 으로만 그린다.
- 외부 그래프 라이브러리 없이 구현한다(신규 의존성 없음).
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from xml.sax.saxutils import escape

DRIVER_TYPES = {"OUT", "PWR_OUT"}
SOFT_DRIVER_TYPES = {"BIDIR", "OC", "PASSIVE", "TRISTATE"}
SHEET_MAX_NODES = 12
GROUND_DOMAINS = {"GND", "AGND", "PGND", "0V"}


@dataclass
class Topology:
    components: dict[str, dict]
    pins: list[dict]
    nets: dict[str, dict]
    requirements: dict = field(default_factory=dict)
    fw_board_cfg: dict = field(default_factory=dict)
    tests: list[dict] = field(default_factory=list)

    modules: list[dict] = field(default_factory=list)
    sim_cases: list[dict] = field(default_factory=list)
    needs: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "Topology":
        if data.get("schema") == "rdax.topology/3":
            from .ecad.model import CircuitIRLLM
            data = CircuitIRLLM.model_validate(data).canonical()
            for section, field in (("components", "refdes"), ("nets", "net_id"), ("modules", "id"), ("sim_cases", "id")):
                keys = [row[field].casefold() for row in data[section]]
                if len(set(keys)) != len(keys):
                    raise ValueError(f"{section} 중복 ID")
        comps = {c["refdes"]: dict(c) for c in data.get("components", [])}
        pins = [dict(p) for p in data.get("pins", [])]
        for c in comps.values():
            if c.get("mpn"):
                c["part_number"] = c["mpn"]
        for p in pins:
            if p.get("name"):
                p["pin_name"] = p["name"]
        nets = {n["net_id"]: dict(n) for n in data.get("nets", [])}
        for n in nets.values():
            n["pins"] = [tuple(x) if isinstance(x, (list, tuple)) else tuple(str(x).split(".", 1)) for x in n.get("pins", [])]
        return cls(comps, pins, nets, dict(data.get("requirements") or {}), dict(data.get("fw_board_cfg") or {}),
                   list(data.get("tests") or []), list(data.get("modules") or []),
                   list(data.get("sim_cases") or []), list(data.get("needs") or []))

    def pin(self, comp: str, pin_no: str) -> dict:
        for p in self.pins:
            if p.get("comp_id") == comp and str(p.get("pin_no")) == str(pin_no):
                return p
        return {"comp_id": comp, "pin_no": pin_no, "elec_type": "UNKNOWN"}

    def net_by_signal(self, signal_id: str) -> Optional[dict]:
        return next((n for n in self.nets.values() if n.get("signal_id") == signal_id), None)


def _finding(code: str, severity: str, net_id: str = "", detail: str = "", **kw) -> dict:
    return {"code": code, "severity": severity, "net_id": net_id, "detail": detail, **kw}


# ---------------------------------------------------------------------- 최소 정점 절단 (노드 분할 최대 유량)
def _min_vertex_cut(adj: dict[str, set[str]], src_nodes: set[str], dst_nodes: set[str],
                    cuttable: set[str]) -> Optional[list[str]]:
    """src → dst 를 끊는 최소 정점 집합(cuttable 안에서). 끊을 수 없으면 None."""
    INF = 10 ** 6
    cap: dict[tuple[str, str], int] = defaultdict(int)
    graph: dict[str, set[str]] = defaultdict(set)

    def add(u, v, c):
        cap[(u, v)] += c
        graph[u].add(v)
        graph[v].add(u)

    nodes = set(adj) | {v for vs in adj.values() for v in vs}
    for v in nodes:
        add(f"{v}#in", f"{v}#out", 1 if v in cuttable and v not in src_nodes and v not in dst_nodes else INF)
    for u, vs in adj.items():
        for v in vs:
            add(f"{u}#out", f"{v}#in", INF)
    S, T = "__S__", "__T__"
    for s in src_nodes:
        add(S, f"{s}#in", INF)
    for t in dst_nodes:
        add(f"{t}#out", T, INF)
    flow = 0
    while True:
        parent = {S: None}
        q = deque([S])
        while q and T not in parent:
            u = q.popleft()
            for v in graph[u]:
                if v not in parent and cap[(u, v)] > 0:
                    parent[v] = u
                    q.append(v)
        if T not in parent:
            break
        aug, v = INF, T
        while parent[v] is not None:
            aug = min(aug, cap[(parent[v], v)])
            v = parent[v]
        v = T
        while parent[v] is not None:
            cap[(parent[v], v)] -= aug
            cap[(v, parent[v])] += aug
            v = parent[v]
        flow += aug
        if flow >= INF:
            return None
    reach = set()
    q = deque([S])
    reach.add(S)
    while q:
        u = q.popleft()
        for v in graph[u]:
            if v not in reach and cap[(u, v)] > 0:
                reach.add(v)
                q.append(v)
    return sorted(v for v in nodes if f"{v}#in" in reach and f"{v}#out" not in reach)


def _signal_adj(topo: Topology) -> dict[str, set[str]]:
    """부품 · 넷 이분 그래프의 방향 간선(드라이버 → 넷 → 입력, 수동 · 양방향 소자는 양방향)."""
    adj: dict[str, set[str]] = defaultdict(set)
    for net_id, net in topo.nets.items():
        if net.get("class") in ("power", "ground"):
            continue  # Shared rails cannot prove an independent cutoff path.
        nn = f"net:{net_id}"
        adj.setdefault(nn, set())
        for comp, pin_no in net["pins"]:
            et = (topo.pin(comp, pin_no).get("elec_type") or "UNKNOWN").upper()
            cn = f"comp:{comp}"
            if et in DRIVER_TYPES:
                adj[cn].add(nn)
            elif et == "IN":
                adj[nn].add(cn)
            else:
                adj[cn].add(nn)
                adj[nn].add(cn)
    return adj


def _reachable(adj: dict[str, set[str]], src: str, removed: set[str]) -> set[str]:
    seen = {src}
    q = deque([src])
    while q:
        u = q.popleft()
        for v in adj.get(u, ()):
            if v not in seen and v not in removed:
                seen.add(v)
                q.append(v)
    return seen


def independent_cutoff_proof(topo: Topology, src_signal: str, dst_signal: str, mcu_refdes: list[str]) -> dict:
    adj = _signal_adj(topo)
    src, dst = topo.net_by_signal(src_signal), topo.net_by_signal(dst_signal)
    if not src or not dst:
        return {"status": "unknown", "detail": "차단 신호 또는 구동 허용 신호의 넷이 토폴로지에 없습니다."}
    s, t = f"net:{src['net_id']}", f"net:{dst['net_id']}"
    mcu_nodes = {f"comp:{m}" for m in mcu_refdes}
    with_mcu = t in _reachable(adj, s, set())
    without_mcu = t in _reachable(adj, s, mcu_nodes)
    cut = _min_vertex_cut(adj, {s}, {t}, {n for n in adj if n.startswith("comp:")}) if with_mcu else []
    return {"status": "independent" if without_mcu else ("mcu_only" if with_mcu else "no_path"),
            "path_with_mcu": with_mcu, "path_without_mcu": without_mcu,
            "min_vertex_cut": [c.split(":", 1)[1] for c in (cut or [])],
            "single_point": bool(cut) and len(cut) == 1 and cut[0] in mcu_nodes,
            "note": "구조적 필요조건 검사이며 극성 · 타이밍은 실기 확인이 필요합니다."}


# ---------------------------------------------------------------------- ERC
def run_erc(topo: Topology) -> dict:
    findings: list[dict] = []
    for net_id, net in topo.nets.items():
        pins = [topo.pin(c, p) for c, p in net["pins"]]
        types = [(p.get("elec_type") or "UNKNOWN").upper() for p in pins]
        drivers = [p for p, t in zip(pins, types) if t in DRIVER_TYPES]
        if len(drivers) >= 2:
            findings.append(_finding("ERC_ERROR_CONTENTION", "error", net_id,
                                     "출력 핀 2개 이상이 한 넷을 구동합니다.",
                                     pins=[f"{p['comp_id']}.{p['pin_no']}" for p in drivers]))
        has_in = "IN" in types
        soft = any(t in SOFT_DRIVER_TYPES for t in types)
        if has_in and not drivers and not soft and not net.get("pull"):
            findings.append(_finding("ERC_WARN_FLOATING_INPUT", "warning", net_id, "입력 핀에 드라이버 · 풀업/다운이 없습니다."))
        domains = {str(p.get("voltage_domain")).upper() for p in pins if p.get("voltage_domain")}
        domains -= GROUND_DOMAINS
        if len(domains) >= 2:
            tolerant = any(p.get("five_v_tolerant") or (topo.components.get(p["comp_id"], {}).get("block") == "level_shifter")
                           for p in pins)
            if not tolerant and not net.get("level_shift_ok"):
                findings.append(_finding("ERC_ERROR_LEVEL_MISMATCH", "error", net_id,
                                         "서로 다른 전압 도메인이 레벨 시프터 · 5V 내성 예외 없이 연결됩니다.",
                                         domains=sorted(domains)))
        if net.get("epistemic_state", "unknown") != "verified":
            findings.append(_finding("ERC_INFO_UNVERIFIED_NET", "info", net_id, "미확인 넷(점선 표기)"))
    # 극성: HW asserted_level ↔ FW active_level ↔ 시험 trigger_edge
    edge_for = {"high": "rising", "low": "falling"}
    for sig, cfg in (topo.fw_board_cfg or {}).items():
        net = topo.net_by_signal(sig)
        hw = (net or {}).get("asserted_level")
        fw = (cfg or {}).get("active_level")
        test_edges = {t.get("trigger_edge") for t in topo.tests if t.get("signal_id") == sig and t.get("trigger_edge")}
        if hw in (None, "unknown") or fw in (None, "unknown"):
            findings.append(_finding("ERC_UNKNOWN_POLARITY", "info", (net or {}).get("net_id", ""),
                                     f"{sig} 극성 미확정(HW={hw}, FW={fw})."))
            continue
        if hw != fw:
            findings.append(_finding("ERC_ERROR_POLARITY", "error", net["net_id"], f"{sig}: HW={hw} ≠ FW={fw}"))
        bad = [e for e in test_edges if e not in (edge_for.get(hw), "both")]
        if bad:
            findings.append(_finding("ERC_ERROR_POLARITY", "error", net["net_id"],
                                     f"{sig}: 시험 트리거 {bad} 가 HW 극성({hw})과 맞지 않습니다."))
    proof = None
    req = topo.requirements or {}
    if req.get("independent_hw_cutoff"):
        mcus = [r for r, c in topo.components.items() if (c.get("block") or "").lower() == "mcu"]
        proof = independent_cutoff_proof(topo, req.get("cutoff_source", "SIG-CHG-PRESENT"),
                                         req.get("cutoff_target", "SIG-DRV-EN"), mcus)
        if proof["status"] == "mcu_only":
            findings.append(_finding("ERC_ERROR_NO_INDEPENDENT_CUTOFF", "error", "",
                                     "MCU 를 빼면 차단 경로가 없습니다(단일 고장 안전 미충족).",
                                     min_vertex_cut=proof["min_vertex_cut"]))
        elif proof["status"] in ("no_path", "unknown"):
            findings.append(_finding("ERC_ERROR_NO_INDEPENDENT_CUTOFF", "error", "",
                                     "차단 신호에서 구동 허용 신호로 가는 경로가 없습니다." if proof["status"] == "no_path"
                                     else proof["detail"]))
    errors = [f for f in findings if f["severity"] == "error"]
    return {"status": "error" if errors else "ok", "errors": len(errors),
            "warnings": sum(1 for f in findings if f["severity"] == "warning"),
            "findings": findings, "cutoff_proof": proof}


# ---------------------------------------------------------------------- Sugiyama 레이아웃 · 다중 시트
def component_edges(topo: Topology) -> list[dict]:
    """넷을 부품 간 연결로 펼친다(드라이버 → 수신, 드라이버 없으면 첫 핀 기준). 원본 넷 id 를 유지한다."""
    edges = []
    for net_id, net in topo.nets.items():
        comps = []
        for c, p in net["pins"]:
            if c not in comps:
                comps.append(c)
        if len(comps) < 2:
            continue
        drv = [c for c, p in net["pins"] if (topo.pin(c, p).get("elec_type") or "").upper() in DRIVER_TYPES]
        root = drv[0] if drv else comps[0]
        for c in comps:
            if c != root:
                edges.append({"from": root, "to": c, "net_id": net_id,
                              "dashed": net.get("epistemic_state", "unknown") != "verified"})
    return edges


def _layers(nodes: list[str], edges: list[tuple[str, str]]) -> dict[str, int]:
    indeg = {n: 0 for n in nodes}
    out = defaultdict(list)
    for u, v in edges:
        if u in indeg and v in indeg and u != v:
            out[u].append(v)
            indeg[v] += 1
    layer = {n: 0 for n in nodes}
    q = deque(sorted(n for n in nodes if indeg[n] == 0))
    seen = set()
    while q:
        u = q.popleft()
        seen.add(u)
        for v in out[u]:
            layer[v] = max(layer[v], layer[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    for n in nodes:  # 순환 잔여 노드는 그대로 0층 이후 배치
        if n not in seen:
            layer[n] = max(layer[n], 0)
    return layer


def _barycenter(layers: dict[str, int], edges: list[tuple[str, str]]) -> dict[str, tuple[int, int]]:
    by_layer = defaultdict(list)
    for n, l in layers.items():
        by_layer[l].append(n)
    order = {l: sorted(ns) for l, ns in by_layer.items()}
    nbr = defaultdict(set)
    for u, v in edges:
        nbr[u].add(v)
        nbr[v].add(u)
    for _ in range(2):
        for l in sorted(order)[1:]:
            prev = {n: i for i, n in enumerate(order.get(l - 1, []))}
            order[l].sort(key=lambda n: (sum(prev[m] for m in nbr[n] if m in prev) / max(1, sum(1 for m in nbr[n] if m in prev))
                                         if any(m in prev for m in nbr[n]) else 1e9, n))
        for l in sorted(order, reverse=True)[1:]:
            nxt = {n: i for i, n in enumerate(order.get(l + 1, []))}
            order[l].sort(key=lambda n: (sum(nxt[m] for m in nbr[n] if m in nxt) / max(1, sum(1 for m in nbr[n] if m in nxt))
                                         if any(m in nxt for m in nbr[n]) else 1e9, n))
    return {n: (l, i) for l, ns in order.items() for i, n in enumerate(ns)}


def layout_sheets(topo: Topology, max_nodes: int = SHEET_MAX_NODES) -> dict:
    nodes = list(topo.components.keys())
    edges = component_edges(topo)
    if len(nodes) <= max_nodes:
        groups = [nodes]
    else:
        by_block = defaultdict(list)
        for r in nodes:
            by_block[topo.components[r].get("block") or "misc"].append(r)
        groups, cur = [], []
        for blk in sorted(by_block):
            members = by_block[blk]
            for i in range(0, len(members), max_nodes):
                chunk = members[i:i + max_nodes]
                if cur and len(cur) + len(chunk) > max_nodes:
                    groups.append(cur)
                    cur = []
                cur.extend(chunk)
        if cur:
            groups.append(cur)
    sheet_of = {n: i for i, g in enumerate(groups) for n in g}
    sheets = []
    connectors = []
    for i, g in enumerate(groups):
        local = [(e["from"], e["to"]) for e in edges if sheet_of[e["from"]] == i and sheet_of[e["to"]] == i]
        pos = _barycenter(_layers(g, local), local)
        sheets.append({"sheet": i + 1, "nodes": g, "positions": pos,
                       "edges": [e for e in edges if sheet_of[e["from"]] == i and sheet_of[e["to"]] == i]})
    for e in edges:
        a, b = sheet_of[e["from"]], sheet_of[e["to"]]
        if a != b:
            connectors.append({"net_id": e["net_id"], "from_sheet": a + 1, "to_sheet": b + 1,
                               "from": e["from"], "to": e["to"], "direction": "bidirectional", "dashed": e["dashed"]})
    kept = sum(len(s["edges"]) for s in sheets) + len(connectors)
    return {"sheets": sheets, "off_sheet_connectors": connectors, "edges_total": len(edges), "edges_kept": kept,
            "nodes_total": len(nodes)}


def render_svg(sheet: dict, topo: Topology, connectors: list[dict]) -> str:
    W, H, DX, DY = 160, 60, 220, 110
    pos = sheet["positions"]
    cols = max([p[0] for p in pos.values()] + [0]) + 1
    rows = max([p[1] for p in pos.values()] + [0]) + 1
    width, height = cols * DX + 80, rows * DY + 120
    xy = {n: (40 + l * DX, 40 + i * DY) for n, (l, i) in pos.items()}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" font-family="sans-serif" font-size="12">']
    for e in sheet["edges"]:
        (x1, y1), (x2, y2) = xy[e["from"]], xy[e["to"]]
        sx, sy, tx, ty = x1 + W, y1 + H / 2, x2, y2 + H / 2
        mx = (sx + tx) / 2
        dash = ' stroke-dasharray="5,4"' if e["dashed"] else ""
        out.append(f'<path d="M{sx},{sy} H{mx} V{ty} H{tx}" fill="none" stroke="#333"{dash}/>')
        if e["dashed"]:
            out.append(f'<text x="{mx + 4}" y="{(sy + ty) / 2 - 4}" fill="#b45309">? 미확인 {escape(e["net_id"])}</text>')
    for n, (x, y) in xy.items():
        c = topo.components.get(n, {})
        out.append(f'<rect x="{x}" y="{y}" width="{W}" height="{H}" rx="6" fill="#fff" stroke="#111"/>')
        out.append(f'<text x="{x + 8}" y="{y + 22}" font-weight="bold">{escape(n)}</text>')
        out.append(f'<text x="{x + 8}" y="{y + 42}">{escape(str(c.get("part_number") or "?"))}</text>')
    yy = height - 60
    for c in connectors:
        if c["from_sheet"] == sheet["sheet"] or c["to_sheet"] == sheet["sheet"]:
            other = c["to_sheet"] if c["from_sheet"] == sheet["sheet"] else c["from_sheet"]
            out.append(f'<text x="40" y="{yy}">◇ {escape(c["net_id"])} ↔ 시트 {other}</text>')
            yy += 16
    out.append("</svg>")
    return "\n".join(out)


# ---------------------------------------------------------------------- 단일 원천 산출물
def _sheet_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _csv(rows: list[dict], cols: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: _sheet_cell(v) for k, v in r.items()})
    return buf.getvalue()


def export_all(topo: Topology, out_dir: Path) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    nets = [{"net_id": n["net_id"], "signal_id": n.get("signal_id", ""), "nominal_v": n.get("nominal_v", ""),
             "asserted_level": n.get("asserted_level", "unknown"), "epistemic_state": n.get("epistemic_state", "unknown"),
             "pins": " ".join(f"{c}.{p}" for c, p in n["pins"])} for n in topo.nets.values()]
    pin_net = {(c, str(p)): nid for nid, n in topo.nets.items() for c, p in n["pins"]}
    pinmap = [{**p, "net_id": pin_net.get((p.get("comp_id"), str(p.get("pin_no"))), "")} for p in topo.pins]
    probes = [{"probe_tp": n.get("probe_tp"), "net_id": n["net_id"], "signal_id": n.get("signal_id", ""),
               "nominal_v": n.get("nominal_v", "")} for n in topo.nets.values() if n.get("probe_tp")]
    files = {
        "net_signals.csv": _csv(nets, ["net_id", "signal_id", "nominal_v", "asserted_level", "epistemic_state", "pins"]),
        "pinmap.csv": _csv(pinmap, ["comp_id", "pin_no", "pin_name", "elec_type", "voltage_domain", "active_level", "net_id"]),
        "probes.csv": _csv(probes, ["probe_tp", "net_id", "signal_id", "nominal_v"]),
    }
    for name, text in files.items():
        (out_dir / name).write_text(text, encoding="utf-8")
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "BOM 검토"
    ws.append(["RefDes", "Block", "Part Number", "Epistemic", "Source"])
    for r, c in sorted(topo.components.items()):
        ws.append([_sheet_cell(v) for v in (r, c.get("block", ""), c.get("part_number") or "",
                                           c.get("epistemic_state", "unknown"), c.get("source_locator", ""))])
    wb.save(out_dir / "bom_review.xlsx")
    layout = layout_sheets(topo)
    svgs = []
    for s in layout["sheets"]:
        name = "topology.svg" if len(layout["sheets"]) == 1 else f"topology_sheet{s['sheet']}.svg"
        (out_dir / name).write_text(render_svg(s, topo, layout["off_sheet_connectors"]), encoding="utf-8")
        svgs.append(name)
    return {"files": sorted(list(files) + ["bom_review.xlsx"] + svgs), "layout": {k: v for k, v in layout.items() if k != "sheets"},
            "sheets": len(layout["sheets"])}
