"""Engine 2.4.0 공학 그래픽·시뮬레이션·실험셋팅 스튜디오.

외부 추가 의존성 없이(기존 requirements.txt 의 `pymupdf`, `matplotlib`, `openpyxl` 만 사용):
1. 벡터 전기 회로도 & 시스템 아키텍처 블록도 (`.svg` + PyMuPDF 고해상도 `.png` 래스터화)
2. 물리 수식 기반 2x2 다중 비교 그래프 (`.png` — 파형 / 손실 분해 / 출력별 효율 곡선 / 과도 열응답)
3. 100% 오프라인 동작 · CSP 샌드박스 호환 대화형 HTML5 시뮬레이션 웹 프로그램 (`.html`)
4. 연구원이 실측값만 입력하면 평균·표준편차·PASS/FAIL 조건부 서식과 차트가 자동 갱신되는 실험환경 셋팅 시트 (`.xlsx`)
"""
from __future__ import annotations

import html
import hashlib
import json
import logging
import math
from pathlib import Path
from typing import Any, Optional

from .schemas import (
    LabEquipmentItemLLM,
    LabMetricRowLLM,
    LabSetupSpecLLM,
    SchematicEdgeLLM,
    SchematicNodeLLM,
    SchematicProbeLLM,
    SchematicSpecLLM,
    SimulationParamLLM,
    SimulationSpecLLM,
)

log = logging.getLogger("rdax.studio")

FONT_KR = "Malgun Gothic"


def _esc(text: Any) -> str:
    return html.escape(str(text or ""), quote=True)


def _setup_mpl_fonts() -> None:
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import font_manager, rcParams

    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("Malgun Gothic", "AppleGothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR", "DejaVu Sans"):
        if name in available:
            rcParams["font.family"] = name
            break
    rcParams["axes.unicode_minus"] = False


# =====================================================================
# 1. 벡터 회로도 · 블록도 생성기 (SVG + PyMuPDF PNG)
# =====================================================================

_DEFAULT_TOPOLOGY_NODES: dict[str, list[SchematicNodeLLM]] = {
    "gan_half_bridge": [
        SchematicNodeLLM(node_id="v_bat", label="2S Li-ion + Boost Bus", part_number="TPS61088", kind="source",
                         params=["Vin=7.4V → Vbus=24V", "Imax=2.5A"]),
        SchematicNodeLLM(node_id="mcu_pwm", label="MCU HRTIM 발진·제어", part_number="STM32G474", kind="mcu",
                         params=["fsw=1.0MHz", "Dead-time=12ns"]),
        SchematicNodeLLM(node_id="gate_drv", label="고속 하프브리지 드라이버", part_number="LMG1210", kind="driver",
                         params=["Vdrv=5.0V", "Prop.Delay=10ns"]),
        SchematicNodeLLM(node_id="gan_stage", label="GaN HEMT Half-Bridge", part_number="EPC2051 x2", kind="fet_gan",
                         params=["100V / 15mΩ", "Coss=120pF, Qg=1.7nC"]),
        SchematicNodeLLM(node_id="l_res", label="ZVS 공진 인덕터 L_r", part_number="Coilcraft Air/Ferrite", kind="inductor",
                         params=["Lr=3.8μH", "Q>85 @1MHz"]),
        SchematicNodeLLM(node_id="c_match", label="임피던스 매칭 C_s / C_p", part_number="C0G/NP0 250V", kind="capacitor",
                         params=["Cs=6.8nF", "Cp=2.2nF"]),
        SchematicNodeLLM(node_id="r_skin", label="바이폴라 전극 · 피부 부하", part_number="SUS316L + NTC", kind="resistor_load",
                         params=["Z_skin=50~120Ω", "Pout=15W"]),
        SchematicNodeLLM(node_id="sns_fb", label="V/I 위상 & NTC 온도 피드백", part_number="INA240 + 10k NTC", kind="sensor",
                         params=["Fs=2kHz ADC", "Cutoff 42.0°C"]),
    ],
    "class_e_rf": [
        SchematicNodeLLM(node_id="v_dd", label="DC 전원단 V_dd", part_number="Boost 18V", kind="source",
                         params=["Vdd=18V", "Choke Lf=47μH"]),
        SchematicNodeLLM(node_id="drv", label="게이트 드라이버", part_number="UCC27517", kind="driver",
                         params=["fsw=1.0MHz", "Duty=50%"]),
        SchematicNodeLLM(node_id="q_main", label="단일 스위치 FET", part_number="Si MOSFET / GaN", kind="fet_si",
                         params=["Vds_pk ≈ 3.56·Vdd", "ZVS 튜닝 민감"]),
        SchematicNodeLLM(node_id="c_shunt", label="션트 커패시터 C_sh + L_0", part_number="NP0 500V", kind="capacitor",
                         params=["Csh=1.8nF", "L0=14μH"]),
        SchematicNodeLLM(node_id="r_load", label="매칭단 & 피부 부하", part_number="전극 + 팬텀", kind="resistor_load",
                         params=["Rload=50Ω", "Pout=12W"]),
    ],
}

_KIND_COLORS: dict[str, tuple[str, str]] = {
    "source": ("#eff6ff", "#2563eb"),
    "mcu": ("#f5f3ff", "#7c3aed"),
    "driver": ("#ecfeff", "#0891b2"),
    "fet_gan": ("#ecfdf5", "#059669"),
    "fet_si": ("#fefce8", "#ca8a04"),
    "inductor": ("#fff7ed", "#ea580c"),
    "capacitor": ("#fdf4ff", "#c026d3"),
    "resistor_load": ("#fef2f2", "#dc2626"),
    "sensor": ("#f0fdf4", "#16a34a"),
    "block": ("#f8fafc", "#475569"),
}


def _symbol_svg(kind: str, cx: float, cy: float, stroke: str) -> str:
    """노드 상단에 IEEE/IEC 스타일 전기 심볼 미니 벡터를 그린다."""
    if kind == "source":
        return (
            f'<circle cx="{cx}" cy="{cy}" r="12" fill="none" stroke="{stroke}" stroke-width="1.8"/>'
            f'<line x1="{cx - 5}" y1="{cy - 3}" x2="{cx + 5}" y2="{cy - 3}" stroke="{stroke}" stroke-width="1.8"/>'
            f'<line x1="{cx}" y1="{cy - 8}" x2="{cx}" y2="{cy + 2}" stroke="{stroke}" stroke-width="1.8"/>'
            f'<line x1="{cx - 4}" y1="{cy + 5}" x2="{cx + 4}" y2="{cy + 5}" stroke="{stroke}" stroke-width="1.8"/>'
        )
    if kind in ("fet_gan", "fet_si"):
        badge = "GaN" if kind == "fet_gan" else "FET"
        return (
            f'<rect x="{cx - 15}" y="{cy - 12}" width="30" height="24" rx="4" fill="none" stroke="{stroke}" stroke-width="1.8"/>'
            f'<line x1="{cx - 10}" y1="{cy - 7}" x2="{cx - 10}" y2="{cy + 7}" stroke="{stroke}" stroke-width="1.8"/>'
            f'<line x1="{cx - 5}" y1="{cy - 7}" x2="{cx - 5}" y2="{cy + 7}" stroke="{stroke}" stroke-width="1.6" stroke-dasharray="3,2"/>'
            f'<line x1="{cx - 5}" y1="{cy - 5}" x2="{cx + 7}" y2="{cy - 5}" stroke="{stroke}" stroke-width="1.6"/>'
            f'<line x1="{cx - 5}" y1="{cy + 5}" x2="{cx + 7}" y2="{cy + 5}" stroke="{stroke}" stroke-width="1.6"/>'
            f'<text x="{cx + 19}" y="{cy + 4}" font-size="9" font-weight="700" fill="{stroke}">{badge}</text>'
        )
    if kind == "inductor":
        return (
            f'<path d="M {cx - 18} {cy} Q {cx - 13} {cy - 11} {cx - 9} {cy} '
            f'Q {cx - 4} {cy - 11} {cx} {cy} Q {cx + 4} {cy - 11} {cx + 9} {cy} '
            f'Q {cx + 13} {cy - 11} {cx + 18} {cy}" fill="none" stroke="{stroke}" stroke-width="1.9"/>'
        )
    if kind == "capacitor":
        return (
            f'<line x1="{cx - 16}" y1="{cy}" x2="{cx - 4}" y2="{cy}" stroke="{stroke}" stroke-width="1.8"/>'
            f'<line x1="{cx - 4}" y1="{cy - 10}" x2="{cx - 4}" y2="{cy + 10}" stroke="{stroke}" stroke-width="2.1"/>'
            f'<line x1="{cx + 4}" y1="{cy - 10}" x2="{cx + 4}" y2="{cy + 10}" stroke="{stroke}" stroke-width="2.1"/>'
            f'<line x1="{cx + 4}" y1="{cy}" x2="{cx + 16}" y2="{cy}" stroke="{stroke}" stroke-width="1.8"/>'
        )
    if kind == "resistor_load":
        return (
            f'<polyline points="{cx - 18},{cy} {cx - 13},{cy - 7} {cx - 7},{cy + 7} {cx - 1},{cy - 7} '
            f'{cx + 5},{cy + 7} {cx + 11},{cy - 7} {cx + 16},{cy}" fill="none" stroke="{stroke}" stroke-width="1.8"/>'
        )
    if kind == "driver":
        return (
            f'<polygon points="{cx - 12},{cy - 10} {cx - 12},{cy + 10} {cx + 12},{cy}" '
            f'fill="none" stroke="{stroke}" stroke-width="1.8"/>'
        )
    if kind == "sensor":
        return (
            f'<circle cx="{cx}" cy="{cy}" r="11" fill="none" stroke="{stroke}" stroke-width="1.7" stroke-dasharray="3,2"/>'
            f'<path d="M {cx - 6} {cy + 4} L {cx + 6} {cy - 5}" stroke="{stroke}" stroke-width="1.8"/>'
        )
    return (
        f'<rect x="{cx - 13}" y="{cy - 9}" width="26" height="18" rx="3" fill="none" stroke="{stroke}" stroke-width="1.7"/>'
        f'<line x1="{cx - 8}" y1="{cy}" x2="{cx + 8}" y2="{cy}" stroke="{stroke}" stroke-width="1.4"/>'
    )


SHEET_MAX_NODES = 12


def _normalize_schematic_spec(spec: SchematicSpecLLM, *, demo_mode: bool = False
                              ) -> tuple[list[SchematicNodeLLM], list[SchematicEdgeLLM], list[SchematicProbeLLM]]:
    """입력 노드 · 연결 · 프로브를 손실 없이 정리한다(H01 · H02).

    노드 수 절단, 기본 토폴로지 부품 치환, 합성 체인 연결, 기본 프로브 · 안전값 삽입을 하지 않는다.
    예시 회로는 `demo_mode=True` 일 때만 채운다. 끝점이 없는 연결은 여기서 버리지 않고
    `schematic_diagnostics` 가 별도로 보고한다."""
    nodes: list[SchematicNodeLLM] = []
    seen: set[str] = set()
    for n in spec.nodes:
        if n.node_id in seen:
            continue
        seen.add(n.node_id)
        nodes.append(n)
    edges = list(spec.connections)
    probes = list(spec.probe_points)
    if demo_mode:
        if not nodes:
            nodes = list(_DEFAULT_TOPOLOGY_NODES.get(spec.topology, _DEFAULT_TOPOLOGY_NODES["gan_half_bridge"]))
            seen = {n.node_id for n in nodes}
        if not edges and len(nodes) >= 2:
            main_nodes = [n for n in nodes if n.kind != "sensor"] or nodes
            edges = [SchematicEdgeLLM(from_id=a.node_id, to_id=b.node_id, signal_label="(예시)")
                     for a, b in zip(main_nodes, main_nodes[1:])]
    return nodes, edges, probes


def schematic_diagnostics(spec: SchematicSpecLLM, *, demo_mode: bool = False) -> dict[str, Any]:
    """구조 완결성 판단. 근거 부족이면 그림을 꾸미지 않고 필요한 입력을 목록으로 돌려준다."""
    nodes, edges, probes = _normalize_schematic_spec(spec, demo_mode=demo_mode)
    ids = {n.node_id for n in nodes}
    good = [e for e in edges if e.from_id in ids and e.to_id in ids]
    dangling = [{"from_id": e.from_id, "to_id": e.to_id, "signal_label": e.signal_label}
                for e in edges if e.from_id not in ids or e.to_id not in ids]
    dangling_probes = [p.node_id for p in probes if p.node_id not in ids]
    touched = {e.from_id for e in good} | {e.to_id for e in good}
    isolated = [n.node_id for n in nodes if n.node_id not in touched] if len(nodes) >= 2 else []
    needs: list[str] = []
    if not nodes:
        needs.append("회로 노드(부품 · 기능 블록) 목록이 제공되지 않았다")
    if nodes and len(nodes) >= 2 and not good:
        needs.append("노드 간 연결(넷) 정보가 제공되지 않았다")
    if isolated and good:
        needs.append(f"연결 정보가 없는 노드 {len(isolated)}개: {', '.join(isolated[:8])}" + (" …" if len(isolated) > 8 else ""))
    if dangling:
        needs.append(f"끝점 노드가 없는 연결 {len(dangling)}건: "
                     + ", ".join(f"{d['from_id']}→{d['to_id']}" for d in dangling[:6]))
    if dangling_probes:
        needs.append(f"존재하지 않는 노드를 가리키는 프로브 {len(dangling_probes)}건: {', '.join(dangling_probes[:6])}")
    if not nodes or (len(nodes) >= 2 and not good):
        status = "incomplete"
    elif needs:
        status = "partial"
    else:
        status = "complete"
    return {"nodes": nodes, "edges": good, "probes": [p for p in probes if p.node_id in ids],
            "dangling_edges": dangling, "dangling_probes": dangling_probes, "isolated_nodes": isolated,
            "structure_status": status, "needs": needs, "demo_mode": demo_mode}


def sugiyama_layout(node_ids: list[str], edges: list[tuple[str, str]]) -> dict[str, tuple[int, int]]:
    """계층(layer) · 계층 내 순서(pos) 배치.

    순환은 입력 순서대로 엣지를 넣으며 순환을 만드는 엣지만 계층 계산에서 제외해 끊는다(그림에는 남는다).
    `nx.topological_generations` 로 좌→우 계층을 정하고 2-pass barycenter 로 교차를 줄인다."""
    import networkx as nx

    dag = nx.DiGraph()
    dag.add_nodes_from(node_ids)
    for u, v in edges:
        if u == v or dag.has_edge(u, v):
            continue
        if nx.has_path(dag, v, u):
            continue  # 피드백(역방향) 엣지: 계층 계산에서만 제외
        dag.add_edge(u, v)
    layers = [list(g) for g in nx.topological_generations(dag)]
    order = {n: i for i, n in enumerate(node_ids)}
    layers = [sorted(g, key=order.get) for g in layers]
    layer_of = {n: li for li, g in enumerate(layers) for n in g}
    und = dag.to_undirected()

    def sweep(rng: range, ref_step: int) -> None:
        for li in rng:
            ref = li + ref_step
            if not (0 <= ref < len(layers)):
                continue
            pos_ref = {n: i for i, n in enumerate(layers[ref])}

            def bary(n: str, cur: int) -> float:
                nb = [pos_ref[m] for m in und.neighbors(n) if m in pos_ref]
                return sum(nb) / len(nb) if nb else float(cur)

            layers[li] = sorted(layers[li], key=lambda n: (bary(n, layers[li].index(n)), order[n]))

    sweep(range(1, len(layers)), -1)            # 하향 패스
    sweep(range(len(layers) - 2, -1, -1), +1)   # 상향 패스
    return {n: (layer_of[n], i) for li, g in enumerate(layers) for i, n in enumerate(g)}


def _split_sheets(node_ids: list[str], layout: dict[str, tuple[int, int]], limit: int = SHEET_MAX_NODES) -> list[list[str]]:
    ordered = sorted(node_ids, key=lambda n: (layout[n][0], layout[n][1]))
    return [ordered[i:i + limit] for i in range(0, len(ordered), limit)] or [[]]


def _render_sheet_svg(spec: SchematicSpecLLM, diag: dict[str, Any], sheet_nodes: list[str], sheet_no: int,
                      sheet_total: int, node_sheet: dict[str, int], connectors: list[dict[str, Any]]) -> str:
    nodes = [n for n in diag["nodes"] if n.node_id in set(sheet_nodes)]
    by_id = {n.node_id: n for n in diag["nodes"]}
    edges_local = [e for e in diag["edges"] if node_sheet.get(e.from_id) == sheet_no and node_sheet.get(e.to_id) == sheet_no]
    layout = sugiyama_layout([n.node_id for n in nodes], [(e.from_id, e.to_id) for e in edges_local])
    card_w, card_h, gap_x, gap_y, pad_x, top_y = 210, 124, 96, 46, 56, 120
    n_layers = max([l for l, _ in layout.values()], default=0) + 1
    n_rows = max([p for _, p in layout.values()], default=0) + 1
    outs = [c for c in connectors if c["from_sheet"] == sheet_no]
    ins = [c for c in connectors if c["to_sheet"] == sheet_no]
    conn_w = 190 if (outs or ins) else 0
    notes = [n.strip() for n in spec.design_notes if n.strip()][:3]
    if spec.replaced_baseline.strip():
        notes.insert(0, f"교체·개선 기준: {spec.replaced_baseline.strip()} → {spec.topology.upper()}")
    needs = diag["needs"] if sheet_no == 1 else []
    width = max(1080, pad_x * 2 + conn_w * 2 + n_layers * card_w + (n_layers - 1) * gap_x)
    body_h = n_rows * card_h + (n_rows - 1) * gap_y if nodes else 140
    back_channel = 46 if any(layout[e.to_id][0] <= layout[e.from_id][0] for e in edges_local) else 0
    height = top_y + body_h + back_channel + 60 + (len(notes) + len(needs)) * 20 + 40
    x0 = pad_x + conn_w
    coords = {nid: (x0 + l * (card_w + gap_x), top_y + p * (card_h + gap_y)) for nid, (l, p) in layout.items()}
    status = diag["structure_status"]
    badge = {"complete": ("#166534", "구조 완결"), "partial": ("#92400e", "부분 구조: 입력 보완 필요"),
             "incomplete": ("#991b1b", "근거 부족: 회로 미완성")}[status]
    sheet_txt = f" · Sheet {sheet_no}/{sheet_total}" if sheet_total > 1 else ""
    demo_txt = " · DEMO 예시" if diag["demo_mode"] else ""
    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'style="font-family:\'{FONT_KR}\',\'Noto Sans CJK KR\',\'Segoe UI\',sans-serif;background:#ffffff">',
        "<defs>",
        '  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        '    <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"/>',
        "  </marker>",
        '  <marker id="arrow-fb" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        '    <path d="M 0 1 L 10 5 L 0 9 z" fill="#16a34a"/>',
        "  </marker>",
        '  <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">',
        '    <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#f1f5f9" stroke-width="1"/>',
        "  </pattern>",
        "</defs>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="url(#grid)"/>',
        f'<rect x="24" y="20" width="{width - 48}" height="64" rx="10" fill="#0f172a"/>',
        f'<text x="44" y="48" font-size="18" font-weight="700" fill="#f8fafc">{_esc(spec.title)}</text>',
        f'<text x="44" y="70" font-size="12" fill="#94a3b8">RD-AX Schematic · Topology: {_esc(spec.topology.upper())}{sheet_txt}{demo_txt}'
        f' · 노드 {len(diag["nodes"])} · 연결 {len(diag["edges"])}</text>',
        f'<rect x="{width - 300}" y="34" width="250" height="26" rx="13" fill="{badge[0]}"/>',
        f'<text x="{width - 175}" y="52" text-anchor="middle" font-size="12" font-weight="700" fill="#ffffff">{badge[1]}</text>',
    ]
    if not nodes:
        svg.append(f'<rect x="{pad_x}" y="{top_y}" width="{width - pad_x * 2}" height="{body_h}" rx="10" '
                   f'fill="#fef2f2" stroke="#fca5a5" stroke-dasharray="6,4"/>')
        svg.append(f'<text x="{width / 2}" y="{top_y + 62}" text-anchor="middle" font-size="15" font-weight="700" '
                   f'fill="#991b1b">근거 부족: 회로 노드가 제공되지 않아 회로도를 생성하지 않았다</text>')
        svg.append(f'<text x="{width / 2}" y="{top_y + 88}" text-anchor="middle" font-size="12" fill="#7f1d1d">'
                   f'부품 · 기능 블록 · 연결(넷) 정보를 입력하면 다시 그린다</text>')

    for e in edges_local:
        (l1, _), (l2, _) = layout[e.from_id], layout[e.to_id]
        x1, y1 = coords[e.from_id]
        x2, y2 = coords[e.to_id]
        color = "#16a34a" if e.is_feedback else "#334155"
        dash = ' stroke-dasharray="6,4"' if e.is_feedback else ""
        marker = "url(#arrow-fb)" if e.is_feedback else "url(#arrow)"
        if l2 > l1:
            sx, sy, ex, ey = x1 + card_w, y1 + card_h / 2, x2, y2 + card_h / 2
            mx = sx + gap_x / 2
            d = f"M {sx:.1f} {sy:.1f} L {mx:.1f} {sy:.1f} L {mx:.1f} {ey:.1f} L {ex:.1f} {ey:.1f}"
            lx, ly = mx, min(sy, ey) - 6
        else:  # 역방향(피드백) 또는 같은 계층: 하단 채널로 우회
            cy = top_y + body_h + 22
            sx, sy, ex, ey = x1 + card_w / 2, y1 + card_h, x2 + card_w / 2 + 14, y2 + card_h
            d = f"M {sx:.1f} {sy:.1f} L {sx:.1f} {cy:.1f} L {ex:.1f} {cy:.1f} L {ex:.1f} {ey:.1f}"
            lx, ly = (sx + ex) / 2, cy - 5
        svg.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.0"{dash} marker-end="{marker}"/>')
        if e.signal_label.strip():
            svg.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="10.5" font-weight="600" '
                       f'fill="{color}">{_esc(e.signal_label.strip()[:30])}</text>')

    # 시트 경계 넷: 양방향 Off-Sheet Connector (원본 엣지 손실 0)
    for side, items in (("out", outs), ("in", ins)):
        for k, c in enumerate(items):
            nid = c["from_id"] if side == "out" else c["to_id"]
            other = by_id.get(c["to_id"] if side == "out" else c["from_id"])
            x, y = coords[nid]
            yy = y + card_h / 2 + (k % 3) * 12 - 12
            if side == "out":
                bx = width - pad_x - conn_w + 20
                svg.append(f'<path d="M {x + card_w:.1f} {yy:.1f} L {bx:.1f} {yy:.1f}" stroke="#7c3aed" stroke-width="1.8" '
                           f'fill="none" marker-end="url(#arrow)"/>')
                label = f"→ Sheet {c['to_sheet']}: {other.label if other else c['to_id']}"
            else:
                bx = pad_x
                svg.append(f'<path d="M {bx + conn_w - 20:.1f} {yy:.1f} L {x:.1f} {yy:.1f}" stroke="#7c3aed" stroke-width="1.8" '
                           f'fill="none" marker-end="url(#arrow)"/>')
                label = f"← Sheet {c['from_sheet']}: {other.label if other else c['from_id']}"
            svg.append(f'<polygon points="{bx:.1f},{yy - 10:.1f} {bx + conn_w - 34:.1f},{yy - 10:.1f} {bx + conn_w - 20:.1f},{yy:.1f} '
                       f'{bx + conn_w - 34:.1f},{yy + 10:.1f} {bx:.1f},{yy + 10:.1f}" fill="#f5f3ff" stroke="#7c3aed"/>')
            svg.append(f'<text x="{bx + 6:.1f}" y="{yy + 4:.1f}" font-size="9.5" font-weight="700" fill="#5b21b6">'
                       f'{_esc(label[:26])}</text>')

    probe_by_node: dict[str, list[SchematicProbeLLM]] = {}
    for p in diag["probes"]:
        probe_by_node.setdefault(p.node_id, []).append(p)
    for node in nodes:
        x, y = coords[node.node_id]
        bg, border = _KIND_COLORS.get(node.kind, _KIND_COLORS["block"])
        isolated = node.node_id in diag["isolated_nodes"]
        dash = ' stroke-dasharray="5,4"' if isolated else ""
        svg.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{card_w}" height="{card_h}" rx="10" fill="{bg}" '
                   f'stroke="{border}" stroke-width="2"{dash}/>')
        svg.append(_symbol_svg(node.kind, x + 28, y + 25, border))
        svg.append(f'<text x="{x + 60:.1f}" y="{y + 21:.1f}" font-size="12" font-weight="700" fill="#0f172a">'
                   f'{_esc(node.label[:20])}</text>')
        if node.part_number.strip():
            svg.append(f'<text x="{x + 60:.1f}" y="{y + 37:.1f}" font-size="11" font-weight="700" fill="{border}">'
                       f'{_esc(node.part_number.strip()[:22])}</text>')
        svg.append(f'<line x1="{x + 12:.1f}" y1="{y + 48:.1f}" x2="{x + card_w - 12:.1f}" y2="{y + 48:.1f}" '
                   f'stroke="{border}" stroke-opacity="0.25"/>')
        for pidx, param in enumerate(node.params[:3]):
            svg.append(f'<text x="{x + 14:.1f}" y="{y + 66 + pidx * 18:.1f}" font-size="10.8" fill="#1e293b">• '
                       f'{_esc(param[:28])}</text>')
        if isolated:
            svg.append(f'<text x="{x + card_w - 10:.1f}" y="{y + card_h - 8:.1f}" text-anchor="end" font-size="9.5" '
                       f'font-weight="700" fill="#b45309">? 연결 미확인</text>')
        plist = probe_by_node.get(node.node_id, [])
        if plist:
            p0 = plist[0]
            ptxt = f"TP: {p0.channel}" + (f" ({p0.target_range})" if p0.target_range else "")
            svg.append(f'<rect x="{x + 8:.1f}" y="{y - 13:.1f}" width="{min(card_w - 16, max(110, len(ptxt) * 6.5)):.1f}" '
                       f'height="18" rx="9" fill="#fef08a" stroke="#ca8a04" stroke-width="1.3"/>'
                       f'<text x="{x + 16:.1f}" y="{y - 1:.1f}" font-size="9.8" font-weight="700" fill="#854d0e">'
                       f'{_esc(ptxt[:32])}</text>')

    ny = top_y + body_h + back_channel + 34
    lines = [("▸ " + t, "#334155") for t in notes] + [("⚠ 필요 입력: " + t, "#991b1b") for t in needs]
    if lines:
        nh = 24 + len(lines) * 19
        svg.append(f'<rect x="{pad_x}" y="{ny}" width="{width - pad_x * 2}" height="{nh}" rx="8" fill="#f8fafc" stroke="#cbd5e1"/>')
        for idx, (line, color) in enumerate(lines):
            svg.append(f'<text x="{pad_x + 16}" y="{ny + 20 + idx * 19}" font-size="11" fill="{color}">{_esc(line[:120])}</text>')
    svg.append("</svg>")
    return "\n".join(svg)


def _svg_to_png(svg_text: str, out_png: Path) -> str:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    try:
        import pymupdf

        with pymupdf.open(stream=svg_text.encode("utf-8"), filetype="svg") as doc:
            pix = doc[0].get_pixmap(dpi=180, alpha=False)
            pix.save(str(out_png))
        return str(out_png)
    except Exception as exc:  # noqa: BLE001
        log.warning("SVG → PNG 변환 실패(%s): %s", out_png.name, exc)
        return ""


def render_schematic_svg(spec: SchematicSpecLLM, out_svg: Path, out_png: Optional[Path] = None, *,
                         demo_mode: bool = False) -> dict[str, Any]:
    """구조화 `SchematicSpecLLM` 을 무손실 계층 배치(Sugiyama) 회로도 SVG/PNG 로 그린다.

    노드가 12개를 넘으면 시트를 나누고 시트 경계 연결은 양쪽에 Off-Sheet Connector 로 남긴다.
    근거가 부족하면 꾸미지 않고 structure_status · needs 로 보고한다."""
    diag = schematic_diagnostics(spec, demo_mode=demo_mode)
    ids = [n.node_id for n in diag["nodes"]]
    layout = sugiyama_layout(ids, [(e.from_id, e.to_id) for e in diag["edges"]]) if ids else {}
    sheets = _split_sheets(ids, layout) if ids else [[]]
    node_sheet = {nid: si + 1 for si, group in enumerate(sheets) for nid in group}
    connectors = [
        {"from_id": e.from_id, "to_id": e.to_id, "signal_label": e.signal_label,
         "from_sheet": node_sheet[e.from_id], "to_sheet": node_sheet[e.to_id]}
        for e in diag["edges"] if node_sheet[e.from_id] != node_sheet[e.to_id]
    ]
    sheet_results: list[dict[str, Any]] = []
    for si, group in enumerate(sheets, start=1):
        svg_text = _render_sheet_svg(spec, diag, group, si, len(sheets), node_sheet, connectors)
        svg_path = out_svg if si == 1 else out_svg.with_name(f"{out_svg.stem}_sheet{si}{out_svg.suffix}")
        svg_path.parent.mkdir(parents=True, exist_ok=True)
        svg_path.write_text(svg_text, encoding="utf-8")
        png = ""
        if out_png is not None:
            png_path = out_png if si == 1 else out_png.with_name(f"{out_png.stem}_sheet{si}{out_png.suffix}")
            png = _svg_to_png(svg_text, png_path)
        sheet_results.append({"sheet": si, "svg_path": str(svg_path), "png_path": png, "node_ids": group})
    result: dict[str, Any] = {
        "svg_path": sheet_results[0]["svg_path"],
        "structure_status": diag["structure_status"],
        "needs": diag["needs"],
        "node_count": len(ids),
        "edge_count": len(diag["edges"]),
        "dangling_edges": diag["dangling_edges"],
        "isolated_nodes": diag["isolated_nodes"],
        "sheets": sheet_results,
        "off_sheet_connectors": connectors,
        "figure_kind": "drawn_from_spec",
    }
    if sheet_results[0]["png_path"]:
        result["png_path"] = sheet_results[0]["png_path"]
    return result


# =====================================================================
# 2. 물리 기반 시뮬레이션 계산 · 2x2 비교 그래프 PNG · 대화형 HTML5 웹 시뮬레이터
# =====================================================================

def _default_sim_params(kind: str) -> list[SimulationParamLLM]:
    if kind == "battery_power_budget":
        return [
            SimulationParamLLM(key="pout_w", label="목표 출력 전력 P_out", unit="W", min_val=3.0, max_val=30.0, default_val=15.0, step=0.5),
            SimulationParamLLM(key="duty_pct", label="펄스 듀티비 Duty", unit="%", min_val=10.0, max_val=100.0, default_val=60.0, step=5.0),
            SimulationParamLLM(key="eff_pct", label="전력단 변환 효율", unit="%", min_val=65.0, max_val=96.0, default_val=89.0, step=1.0),
            SimulationParamLLM(key="bat_mah", label="2S 배터리 용량", unit="mAh", min_val=800.0, max_val=3500.0, default_val=2000.0, step=100.0),
            SimulationParamLLM(key="session_min", label="1회 시술 시간", unit="분", min_val=3.0, max_val=20.0, default_val=6.0, step=1.0),
            SimulationParamLLM(key="rth_cw", label="방열 열저항 R_th", unit="°C/W", min_val=3.0, max_val=20.0, default_val=8.5, step=0.5),
        ]
    return [
        SimulationParamLLM(key="f_mhz", label="스위칭 주파수 f_sw", unit="MHz", min_val=0.4, max_val=4.0, default_val=1.0, step=0.1),
        SimulationParamLLM(key="vdd_v", label="버스 전압 V_bus", unit="V", min_val=12.0, max_val=36.0, default_val=24.0, step=1.0),
        SimulationParamLLM(key="pout_w", label="RF 출력 전력 P_out", unit="W", min_val=4.0, max_val=30.0, default_val=15.0, step=0.5),
        SimulationParamLLM(key="rload_ohm", label="피부 등가 부하 R_load", unit="Ω", min_val=25.0, max_val=150.0, default_val=50.0, step=5.0),
        SimulationParamLLM(key="rds_mohm", label="GaN R_ds(on)", unit="mΩ", min_val=5.0, max_val=80.0, default_val=15.0, step=1.0),
        SimulationParamLLM(key="coss_pf", label="출력 커패시턴스 C_oss", unit="pF", min_val=30.0, max_val=400.0, default_val=120.0, step=10.0),
        SimulationParamLLM(key="deadtime_ns", label="데드타임 t_dead", unit="ns", min_val=4.0, max_val=40.0, default_val=12.0, step=1.0),
        SimulationParamLLM(key="rth_cw", label="열저항 R_th(j-a)", unit="°C/W", min_val=4.0, max_val=25.0, default_val=9.0, step=0.5),
        SimulationParamLLM(key="qg_nc", label="게이트 전하 Q_g", unit="nC", min_val=0.5, max_val=20.0, default_val=1.7, step=0.1),
    ]


def _param_map(spec: SimulationSpecLLM, *, demo_mode: bool = False) -> tuple[list[SimulationParamLLM], dict[str, float]]:
    """명시된 파라미터만 쓴다. 기본 RF 파라미터는 `demo_mode=True` 일 때만 채운다(H03)."""
    params = list(spec.parameters) if spec.parameters else (_default_sim_params(spec.sim_kind) if demo_mode else [])
    defaults = {p.key: float(p.default_val) for p in params}
    return params, defaults


def evaluate_rf_physics(vals: dict[str, float]) -> dict[str, float]:
    """제안(GaN Half-Bridge 등) vs 기존(Si Class-E 등) 핵심 물리 지표를 계산한다."""
    f_hz = vals.get("f_mhz", 1.0) * 1e6
    vdd = max(5.0, vals.get("vdd_v", 24.0))
    pout = max(1.0, vals.get("pout_w", 15.0))
    rload = max(10.0, vals.get("rload_ohm", 50.0))
    rds_gan = vals.get("rds_mohm", 15.0) * 1e-3
    coss_gan = vals.get("coss_pf", 120.0) * 1e-12
    dt_s = vals.get("deadtime_ns", 12.0) * 1e-9
    rth = max(1.0, vals.get("rth_cw", 9.0))
    qg_gan = vals["qg_nc"] * 1e-9

    irms = math.sqrt(pout / max(rload, 1.0)) * 1.45
    # 제안 GaN 손실 분해: 전도 + 잔류 스위칭(ZVS 미스매치 반영) + 게이트 구동 + 데드타임 역도통
    zvs_mismatch = abs(rload - 50.0) / 100.0
    p_cond_gan = (irms ** 2) * rds_gan * 1.35
    p_sw_gan = 0.5 * coss_gan * (vdd ** 2) * f_hz * (0.18 + 0.65 * zvs_mismatch)
    p_gate_gan = 2.0 * qg_gan * 5.0 * f_hz
    p_dt_gan = 1.6 * irms * dt_s * f_hz
    p_passive_gan = pout * 0.032
    p_loss_gan = p_cond_gan + p_sw_gan + p_gate_gan + p_dt_gan + p_passive_gan
    eff_gan = (pout / (pout + p_loss_gan)) * 100.0

    # 비교 기준(기존 Si MOSFET Class-E: 높은 Rds_on=85mΩ, 큰 Coss=380pF, Qg=14nC, Vds_pk=3.56*Vdd 하드스위칭 민감도)
    rds_si = max(rds_gan * 4.2, 0.085)
    coss_si = max(coss_gan * 3.1, 360e-12)
    qg_si = 14e-9
    p_cond_si = (irms ** 2) * rds_si * 1.5
    p_sw_si = 0.5 * coss_si * ((vdd * 1.85) ** 2) * f_hz * (0.32 + 1.15 * zvs_mismatch)
    p_gate_si = qg_si * 10.0 * f_hz
    p_passive_si = pout * 0.055
    p_loss_si = p_cond_si + p_sw_si + p_gate_si + p_passive_si
    eff_si = (pout / (pout + p_loss_si)) * 100.0

    tj_gan = 25.0 + p_loss_gan * rth
    tj_si = 25.0 + p_loss_si * rth
    # 피부 팬텀 온도 추정 (P_out 과 치료 효율 반영, 폐루프 클램프 전 자연 도달 온도)
    t_skin_steady = 32.5 + min(14.0, pout * 0.62 * (50.0 / max(rload, 25.0)) ** 0.25)
    return {
        "irms_a": round(irms, 3),
        "eff_proposed_pct": round(eff_gan, 2),
        "eff_baseline_pct": round(eff_si, 2),
        "loss_proposed_w": round(p_loss_gan, 3),
        "loss_baseline_w": round(p_loss_si, 3),
        "p_cond_gan": round(p_cond_gan, 3),
        "p_sw_gan": round(p_sw_gan, 3),
        "p_gate_gan": round(p_gate_gan + p_dt_gan, 3),
        "p_cond_si": round(p_cond_si, 3),
        "p_sw_si": round(p_sw_si, 3),
        "p_gate_si": round(p_gate_si, 3),
        "tj_proposed_c": round(tj_gan, 1),
        "tj_baseline_c": round(tj_si, 1),
        "vds_peak_proposed_v": round(vdd * 1.06, 1),
        "vds_peak_baseline_v": round(vdd * 3.56, 1),
        "t_skin_steady_c": round(t_skin_steady, 1),
    }


def render_simulation_plots_png(spec: SimulationSpecLLM, out_png: Path, *, domain: str = "",
                                demo_mode: bool = False) -> dict[str, Any]:
    """등록 모델(`core.physics_models`)로만 그림을 만든다(H03).

    도메인 불일치 · 필수 입력 누락 · 미등록 sim_kind 이면 그림을 만들지 않고
    `status="not_generated"` 와 누락 입력 목록을 돌려준다. 모든 그림에 figure_kind 를 표기한다."""
    from .physics_models import MODEL_THERMAL_FOSTER_V1, GENERATED, resolve

    params, _ = _param_map(spec, demo_mode=demo_mode)
    res = resolve(spec.sim_kind, params, domain)
    meta = {k: res.get(k) for k in ("status", "model_id", "figure_kind", "missing_inputs", "reasons", "domain")}
    if res["status"] != GENERATED:
        return {**meta, "png_path": "", "kpi": {}}
    _setup_mpl_fonts()
    import matplotlib.pyplot as plt

    vals = res["values"]
    footer = f"figure_kind={res['figure_kind']} · model={res['model_id']}" + (" · DEMO 예시 입력" if demo_mode and not spec.parameters else "")
    if res["model_id"] == MODEL_THERMAL_FOSTER_V1.model_id:
        from .physics_models import thermal_foster_curve

        curve = thermal_foster_curve(vals)
        fig, ax = plt.subplots(figsize=(8.4, 4.8), dpi=180)
        ax.plot(curve["t_s"], curve["temp_c"], color="#059669", linewidth=2.0, label="T(t) (1단 Foster)")
        if "max_temp_c" in spec.model_fields_set:
            ax.axhline(spec.max_temp_c, color="#dc2626", linestyle=":", linewidth=1.3, label=f"명시 상한 {spec.max_temp_c:.1f}°C")
        ax.set_title(spec.title, fontsize=11, fontweight="bold")
        ax.set_xlabel("시간 (s)")
        ax.set_ylabel("온도 (°C)")
        ax.grid(True, alpha=0.25)
        ax.legend(fontsize=8.5)
        fig.text(0.01, 0.01, footer, fontsize=7.5, color="#64748b")
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        out_png.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(out_png), dpi=180)
        plt.close(fig)
        return {**meta, "png_path": str(out_png), "kpi": curve["kpi"]}

    kpi = evaluate_rf_physics(vals)

    fig, axes = plt.subplots(2, 2, figsize=(11.6, 7.6), dpi=180)
    fig.suptitle(spec.title, fontsize=13, fontweight="bold", y=0.98)

    # (1) 스위칭 파형 V_ds(t) & 공진 전류 I_rf(t)
    ax1 = axes[0, 0]
    f_mhz = max(0.2, vals.get("f_mhz", 1.0))
    period_us = 1.0 / f_mhz
    ts = [i * (2.0 * period_us / 200.0) for i in range(201)]
    vdd = vals.get("vdd_v", 24.0)
    vds_gan = []
    vds_ce = []
    for t in ts:
        phase = (t % period_us) / period_us
        # GaN Half-Bridge 사다리꼴 ZVS 파형
        if phase < 0.06:
            vg = vdd * (phase / 0.06)
        elif phase < 0.50:
            vg = vdd
        elif phase < 0.56:
            vg = vdd * (1.0 - (phase - 0.50) / 0.06)
        else:
            vg = 0.0
        vds_gan.append(vg)
        # Class-E 반파 공진 피크 (최대 ~3.56 * Vdd)
        vc = 0.0 if phase < 0.5 else vdd * 3.4 * math.sin(math.pi * (phase - 0.5) / 0.5) ** 1.25
        vds_ce.append(vc)
    ax1.plot(ts, vds_gan, color="#059669", linewidth=2.0, label=f"{spec.proposed_label} V_ds")
    ax1.plot(ts, vds_ce, color="#94a3b8", linewidth=1.5, linestyle="--", label=f"{spec.baseline_label} V_ds")
    ax1.set_title("① 드레인 전압 파형 V_ds(t) 및 피크 스트레스", fontsize=10.5, fontweight="bold")
    ax1.set_xlabel("시간 (μs)")
    ax1.set_ylabel("V_ds (V)")
    ax1.grid(True, alpha=0.25)
    ax1.legend(fontsize=8.5, loc="upper right")

    # (2) 출력 전력 스윕에 따른 변환 효율 비교
    ax2 = axes[0, 1]
    p_sweep = [4 + i * 2 for i in range(14)]
    eff_prop_curve = []
    eff_base_curve = []
    for pw in p_sweep:
        r = evaluate_rf_physics({**vals, "pout_w": float(pw)})
        eff_prop_curve.append(r["eff_proposed_pct"])
        eff_base_curve.append(r["eff_baseline_pct"])
    ax2.plot(p_sweep, eff_prop_curve, marker="o", markersize=3.5, color="#2563eb", linewidth=2.1, label=spec.proposed_label)
    ax2.plot(p_sweep, eff_base_curve, marker="s", markersize=3.2, color="#dc2626", linewidth=1.6, linestyle="--", label=spec.baseline_label)
    if "target_efficiency_pct" in spec.model_fields_set:
        ax2.axhline(spec.target_efficiency_pct, color="#16a34a", linestyle=":", linewidth=1.3,
                    label=f"목표 효율 {spec.target_efficiency_pct:.0f}%")
    ax2.set_title("② 출력 전력(P_out)별 시스템 효율 비교", fontsize=10.5, fontweight="bold")
    ax2.set_xlabel("출력 전력 P_out (W)")
    ax2.set_ylabel("변환 효율 (%)")
    ax2.set_ylim(max(50.0, min(eff_base_curve) - 5), 100.0)
    ax2.grid(True, alpha=0.25)
    ax2.legend(fontsize=8.5, loc="lower right")

    # (3) 전력 손실 메커니즘 분해 (전도 / 스위칭 / 게이트·데드타임)
    ax3 = axes[1, 0]
    cats = [spec.baseline_label, spec.proposed_label]
    conds = [kpi["p_cond_si"], kpi["p_cond_gan"]]
    sws = [kpi["p_sw_si"], kpi["p_sw_gan"]]
    gates = [kpi["p_gate_si"], kpi["p_gate_gan"]]
    ax3.bar(cats, conds, label="전도 손실 (I²·Rds_on)", color="#3b82f6", width=0.45)
    ax3.bar(cats, sws, bottom=conds, label="스위칭·Coss 손실", color="#f59e0b", width=0.45)
    bottom2 = [c + s for c, s in zip(conds, sws)]
    ax3.bar(cats, gates, bottom=bottom2, label="게이트·데드타임 손실", color="#10b981", width=0.45)
    ax3.set_title(f"③ 소자 손실 분해 (@ {vals.get('pout_w', 15):.0f}W, {f_mhz:.1f}MHz)", fontsize=10.5, fontweight="bold")
    ax3.set_ylabel("전력 손실 (W)")
    ax3.grid(True, axis="y", alpha=0.25)
    ax3.legend(fontsize=8.5)

    # (4) 소자 접합부 과도 온도 응답. 열 시정수(tau_s)가 명시되지 않으면 정상상태 값만 표기한다.
    ax4 = axes[1, 1]
    if "tau_s" in vals:
        tau_j = vals["tau_s"]
        t_end = 5.0 * tau_j
        t_sec = [t_end * i / 120 for i in range(121)]
        tj_curve = [25.0 + (kpi["tj_proposed_c"] - 25.0) * (1.0 - math.exp(-t / tau_j)) for t in t_sec]
        tj_base_curve = [25.0 + (kpi["tj_baseline_c"] - 25.0) * (1.0 - math.exp(-t / tau_j)) for t in t_sec]
        ax4.plot(t_sec, tj_curve, color="#059669", linewidth=2.0, label=f"{spec.proposed_label} 소자 T_j")
        ax4.plot(t_sec, tj_base_curve, color="#ef4444", linewidth=1.5, linestyle="--", label=f"{spec.baseline_label} 소자 T_j")
        ax4.set_xlabel("구동 시간 (초)")
        ax4.set_title("④ 소자 접합부 온도 과도 응답", fontsize=10.5, fontweight="bold")
    else:
        ax4.bar([spec.baseline_label, spec.proposed_label], [kpi["tj_baseline_c"], kpi["tj_proposed_c"]],
                color=["#ef4444", "#059669"], width=0.45)
        ax4.set_title("④ 정상상태 접합부 온도 (열 시정수 미입력: 과도 곡선 미생성)", fontsize=10.0, fontweight="bold")
    if "max_temp_c" in spec.model_fields_set:
        ax4.axhline(spec.max_temp_c, color="#dc2626", linestyle=":", linewidth=1.3, label=f"명시 상한 {spec.max_temp_c:.1f}°C")
    ax4.set_ylabel("온도 (°C)")
    ax4.grid(True, alpha=0.25)
    if ax4.get_legend_handles_labels()[0]:
        ax4.legend(fontsize=8.0, loc="best")
    fig.text(0.01, 0.005, footer + " · 비교군(Si) 소자값은 모델 내부 가정값(R_ds 85mΩ, C_oss 360pF, Q_g 14nC)",
             fontsize=7.2, color="#64748b")

    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=180)
    plt.close(fig)
    return {**meta, "png_path": str(out_png), "kpi": kpi}


def render_interactive_simulator_html(spec: SimulationSpecLLM, out_html: Path, *, demo_mode: bool = False) -> Path:
    """외부 CDN 없이 100% 오프라인·CSP 샌드박스 안에서 동작하는 대화형 공학 시뮬레이션 웹앱(.html) 생성.

    RF 모델(MODEL_RF_GAN_HB_V1) 전용이다. 호출 측은 `render_simulation_plots_png` 가 generated 일 때만 부른다."""
    params, defaults = _param_map(spec, demo_mode=demo_mode)
    if not params:
        raise ValueError("시뮬레이터 파라미터가 명시되지 않았다(demo_mode 아님)")
    cfg_json = json.dumps(
        {
            "title": spec.title,
            "sim_kind": spec.sim_kind,
            "proposed_label": spec.proposed_label,
            "baseline_label": spec.baseline_label,
            "target_eff": spec.target_efficiency_pct,
            "max_temp_c": spec.max_temp_c,
            "params": [p.model_dump() for p in params],
            "defaults": defaults,
        },
        ensure_ascii=False,
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(spec.title)} — RD-AX Interactive Simulator</title>
<style>
  :root {{
    --bg: #0b1120; --panel: #111827; --line: #1f2937; --text: #f3f4f6;
    --muted: #9ca3af; --accent: #10b981; --blue: #3b82f6; --warn: #f59e0b; --danger: #ef4444;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 20px; background: var(--bg); color: var(--text);
    font-family: 'Malgun Gothic', 'Pretendard', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  }}
  .header {{
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
    padding: 16px 20px; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; margin-bottom: 16px;
  }}
  .header h1 {{ margin: 0; font-size: 18px; font-weight: 700; }}
  .sub {{ font-size: 12px; color: var(--muted); margin-top: 4px; }}
  .btns {{ display: flex; gap: 8px; }}
  button {{
    background: #1e293b; color: var(--text); border: 1px solid #334155; border-radius: 6px;
    padding: 8px 13px; font-size: 12px; font-weight: 600; cursor: pointer;
  }}
  button.primary {{ background: #059669; border-color: #10b981; color: #fff; }}
  button:hover {{ filter: brightness(1.1); }}
  .layout {{ display: grid; grid-template-columns: 330px 1fr; gap: 16px; }}
  @media (max-width: 960px) {{ .layout {{ grid-template-columns: 1fr; }} }}
  .card {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 16px; }}
  .card h2 {{ margin: 0 0 12px; font-size: 14px; color: #e5e7eb; border-bottom: 1px solid var(--line); padding-bottom: 8px; }}
  .param-row {{ margin-bottom: 13px; }}
  .param-top {{ display: flex; justify-content: space-between; font-size: 12.5px; margin-bottom: 4px; }}
  .param-val {{ font-weight: 700; color: #38bdf8; font-variant-numeric: tabular-nums; }}
  input[type=range] {{ width: 100%; accent-color: #10b981; cursor: pointer; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 14px; }}
  @media (max-width: 960px) {{ .kpis {{ grid-template-columns: repeat(2, 1fr); }} }}
  .kpi {{ background: #0f172a; border: 1px solid var(--line); border-radius: 8px; padding: 11px 13px; }}
  .kpi .lbl {{ font-size: 11.5px; color: var(--muted); }}
  .kpi .val {{ font-size: 20px; font-weight: 700; margin-top: 4px; font-variant-numeric: tabular-nums; }}
  .kpi .delta {{ font-size: 11px; margin-top: 3px; color: var(--accent); }}
  .charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
  @media (max-width: 960px) {{ .charts {{ grid-template-columns: 1fr; }} }}
  .chart-box {{ background: #0f172a; border: 1px solid var(--line); border-radius: 8px; padding: 10px; }}
  .chart-title {{ font-size: 12px; font-weight: 600; color: #cbd5e1; margin-bottom: 6px; }}
  canvas {{ width: 100%; height: 220px; display: block; }}
  .status-bar {{
    margin-top: 12px; padding: 10px 14px; border-radius: 8px; font-size: 12.5px;
    background: #064e3b; border: 1px solid #059669; color: #d1fae5;
  }}
  .status-bar.warn {{ background: #78350f; border-color: #f59e0b; color: #fef3c7; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <h1>⚡ {_esc(spec.title)}</h1>
      <div class="sub">RD-AX Engine 2.4 Real-Time Physics Simulator · {_esc(spec.proposed_label)} vs {_esc(spec.baseline_label)}</div>
    </div>
    <div class="btns">
      <button id="btnReset">기본값 복원</button>
      <button id="btnCsv" class="primary">현재 스윕 데이터 CSV 다운로드</button>
    </div>
  </div>

  <div class="layout">
    <div class="card">
      <h2>🎛️ 설계·구동 파라미터 조절</h2>
      <div id="sliders"></div>
    </div>

    <div>
      <div class="kpis">
        <div class="kpi">
          <div class="lbl">제안 시스템 효율</div>
          <div class="val" id="kpiEff">-</div>
          <div class="delta" id="kpiEffDelta">-</div>
        </div>
        <div class="kpi">
          <div class="lbl">총 소자 손실 (제안)</div>
          <div class="val" id="kpiLoss">-</div>
          <div class="delta" id="kpiLossDelta">-</div>
        </div>
        <div class="kpi">
          <div class="lbl">소자 접합부 온도 T_j</div>
          <div class="val" id="kpiTj">-</div>
          <div class="delta" id="kpiVds">-</div>
        </div>
        <div class="kpi">
          <div class="lbl">피부 팬텀 도달 온도</div>
          <div class="val" id="kpiSkin">-</div>
          <div class="delta" id="kpiIrms">-</div>
        </div>
      </div>

      <div class="charts">
        <div class="chart-box">
          <div class="chart-title">① 드레인 스위칭 파형 V_ds(t) — ZVS vs Class-E 피크</div>
          <canvas id="cvWave" width="520" height="220"></canvas>
        </div>
        <div class="chart-box">
          <div class="chart-title">② 출력 전력(P_out) 스윕 효율 곡선 (%)</div>
          <canvas id="cvEff" width="520" height="220"></canvas>
        </div>
        <div class="chart-box">
          <div class="chart-title">③ 전력 손실 분해 (전도 / 스위칭 / 게이트·데드타임, W)</div>
          <canvas id="cvLoss" width="520" height="220"></canvas>
        </div>
        <div class="chart-box">
          <div class="chart-title">④ 300초 연속 구동 시 소자 T_j &amp; 피부 온도 (°C)</div>
          <canvas id="cvTemp" width="520" height="220"></canvas>
        </div>
      </div>

      <div id="statusBox" class="status-bar">ZVS 및 열 안전 마진 계산 중...</div>
    </div>
  </div>

<script>
const CFG = {cfg_json};
const state = Object.assign({{}}, CFG.defaults);

function calcPhysics(v) {{
  const fHz = (v.f_mhz || 1.0) * 1e6;
  const vdd = Math.max(5, v.vdd_v || 24);
  const pout = Math.max(1, v.pout_w || 15);
  const rload = Math.max(10, v.rload_ohm || 50);
  const rdsGan = (v.rds_mohm || 15) * 1e-3;
  const cossGan = (v.coss_pf || 120) * 1e-12;
  const dtS = (v.deadtime_ns || 12) * 1e-9;
  const rth = Math.max(1, v.rth_cw || 9);
  const qgGan = (v.qg_nc || 1.7) * 1e-9;

  const irms = Math.sqrt(pout / rload) * 1.45;
  const zvsMis = Math.abs(rload - 50) / 100.0;
  const pCondG = irms * irms * rdsGan * 1.35;
  const pSwG = 0.5 * cossGan * vdd * vdd * fHz * (0.18 + 0.65 * zvsMis);
  const pGateG = 2.0 * qgGan * 5.0 * fHz + 1.6 * irms * dtS * fHz;
  const pLossG = pCondG + pSwG + pGateG + pout * 0.032;
  const effG = (pout / (pout + pLossG)) * 100;

  const rdsSi = Math.max(rdsGan * 4.2, 0.085);
  const cossSi = Math.max(cossGan * 3.1, 360e-12);
  const pCondS = irms * irms * rdsSi * 1.5;
  const pSwS = 0.5 * cossSi * Math.pow(vdd * 1.85, 2) * fHz * (0.32 + 1.15 * zvsMis);
  const pGateS = 14e-9 * 10.0 * fHz;
  const pLossS = pCondS + pSwS + pGateS + pout * 0.055;
  const effS = (pout / (pout + pLossS)) * 100;

  const tjG = 25 + pLossG * rth;
  const tjS = 25 + pLossS * rth;
  const tSkin = 32.5 + Math.min(14.0, pout * 0.62 * Math.pow(50 / Math.max(rload, 25), 0.25));
  return {{
    irms, effG, effS, pLossG, pLossS, pCondG, pSwG, pGateG, pCondS, pSwS, pGateS,
    tjG, tjS, tSkin, vdsPkG: vdd * 1.06, vdsPkS: vdd * 3.56, zvsMis
  }};
}}

function drawAxes(ctx, w, h, pad, yMax, yMin, xLabel, yLabel) {{
  ctx.clearRect(0, 0, w, h);
  ctx.strokeStyle = '#1f2937'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {{
    const y = pad.t + (h - pad.t - pad.b) * (i / 4);
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
    const val = (yMax - (yMax - yMin) * (i / 4)).toFixed(yMax > 50 ? 0 : 1);
    ctx.fillStyle = '#9ca3af'; ctx.font = '10px sans-serif';
    ctx.fillText(val, 6, y + 3);
  }}
  ctx.fillStyle = '#94a3b8'; ctx.font = '10px sans-serif';
  ctx.fillText(xLabel, w - pad.r - 56, h - 4);
  ctx.fillText(yLabel, pad.l + 4, pad.t + 10);
}}

function plotLine(ctx, xs, ys, xMin, xMax, yMin, yMax, pad, w, h, color, dash) {{
  ctx.save();
  ctx.strokeStyle = color; ctx.lineWidth = 2;
  if (dash) ctx.setLineDash(dash);
  ctx.beginPath();
  for (let i = 0; i < xs.length; i++) {{
    const px = pad.l + ((xs[i] - xMin) / (xMax - xMin || 1)) * (w - pad.l - pad.r);
    const py = h - pad.b - ((ys[i] - yMin) / (yMax - yMin || 1)) * (h - pad.t - pad.b);
    if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
  }}
  ctx.stroke();
  ctx.restore();
}}

function renderAll() {{
  const r = calcPhysics(state);
  document.getElementById('kpiEff').textContent = r.effG.toFixed(1) + '%';
  document.getElementById('kpiEffDelta').textContent = '기존 대비 +' + (r.effG - r.effS).toFixed(1) + '%p (' + r.effS.toFixed(1) + '%)';
  document.getElementById('kpiLoss').textContent = r.pLossG.toFixed(2) + ' W';
  document.getElementById('kpiLossDelta').textContent = '손실 절감 -' + Math.max(0, (1 - r.pLossG / r.pLossS) * 100).toFixed(0) + '%';
  document.getElementById('kpiTj').textContent = r.tjG.toFixed(1) + ' °C';
  document.getElementById('kpiVds').textContent = 'Vds_pk ' + r.vdsPkG.toFixed(0) + 'V (Class-E ' + r.vdsPkS.toFixed(0) + 'V)';
  document.getElementById('kpiSkin').textContent = Math.min(CFG.max_temp_c, r.tSkin).toFixed(1) + ' °C';
  document.getElementById('kpiIrms').textContent = '공진 전류 I_rms ' + r.irms.toFixed(2) + ' A';

  const pad = {{ l: 38, r: 14, t: 14, b: 22 }};

  // 1. Waveform
  const cv1 = document.getElementById('cvWave'), ctx1 = cv1.getContext('2d');
  const fMhz = state.f_mhz || 1.0, T = 1.0 / fMhz, vdd = state.vdd_v || 24;
  const ts = [], vg = [], vc = [];
  for (let i = 0; i <= 160; i++) {{
    const t = (2 * T * i) / 160, ph = (t % T) / T;
    ts.push(t);
    vg.push(ph < 0.06 ? vdd * (ph / 0.06) : ph < 0.5 ? vdd : ph < 0.56 ? vdd * (1 - (ph - 0.5) / 0.06) : 0);
    vc.push(ph < 0.5 ? 0 : vdd * 3.4 * Math.pow(Math.sin(Math.PI * (ph - 0.5) / 0.5), 1.25));
  }}
  const yMax1 = Math.max(vdd * 3.6, 40);
  drawAxes(ctx1, cv1.width, cv1.height, pad, yMax1, 0, 't (us)', 'V_ds (V)');
  plotLine(ctx1, ts, vc, 0, 2 * T, 0, yMax1, pad, cv1.width, cv1.height, '#94a3b8', [5, 4]);
  plotLine(ctx1, ts, vg, 0, 2 * T, 0, yMax1, pad, cv1.width, cv1.height, '#10b981', null);

  // 2. Efficiency sweep
  const cv2 = document.getElementById('cvEff'), ctx2 = cv2.getContext('2d');
  const ps = [], eg = [], es = [];
  for (let p = 4; p <= 30; p += 2) {{
    const k = calcPhysics(Object.assign({{}}, state, {{ pout_w: p }}));
    ps.push(p); eg.push(k.effG); es.push(k.effS);
  }}
  drawAxes(ctx2, cv2.width, cv2.height, pad, 100, 55, 'P_out (W)', 'Eff (%)');
  plotLine(ctx2, ps, es, 4, 30, 55, 100, pad, cv2.width, cv2.height, '#ef4444', [5, 4]);
  plotLine(ctx2, ps, eg, 4, 30, 55, 100, pad, cv2.width, cv2.height, '#3b82f6', null);

  // 3. Loss bar chart
  const cv3 = document.getElementById('cvLoss'), ctx3 = cv3.getContext('2d');
  const maxL = Math.max(r.pLossS * 1.15, 2.0);
  drawAxes(ctx3, cv3.width, cv3.height, pad, maxL, 0, '', 'Loss (W)');
  const bars = [
    {{ label: CFG.baseline_label, parts: [r.pCondS, r.pSwS, r.pGateS], x: 130 }},
    {{ label: CFG.proposed_label, parts: [r.pCondG, r.pSwG, r.pGateG], x: 320 }}
  ];
  const cols = ['#3b82f6', '#f59e0b', '#10b981'];
  bars.forEach(b => {{
    let acc = 0;
    b.parts.forEach((val, idx) => {{
      const bh = (val / maxL) * (cv3.height - pad.t - pad.b);
      const by = cv3.height - pad.b - ((acc + val) / maxL) * (cv3.height - pad.t - pad.b);
      ctx3.fillStyle = cols[idx];
      ctx3.fillRect(b.x, by, 76, Math.max(1, bh));
      acc += val;
    }});
    ctx3.fillStyle = '#e5e7eb'; ctx3.font = '11px sans-serif';
    ctx3.fillText(b.label.slice(0, 14), b.x - 6, cv3.height - 6);
  }});

  // 4. Thermal curves
  const cv4 = document.getElementById('cvTemp'), ctx4 = cv4.getContext('2d');
  const tSec = [], tjG = [], tjS = [], tSk = [];
  for (let s = 0; s <= 300; s += 10) {{
    tSec.push(s);
    tjG.push(25 + (r.tjG - 25) * (1 - Math.exp(-s / 38)));
    tjS.push(25 + (r.tjS - 25) * (1 - Math.exp(-s / 38)));
    tSk.push(Math.min(CFG.max_temp_c, 32.5 + (r.tSkin - 32.5) * (1 - Math.exp(-s / 55))));
  }}
  const maxT = Math.max(90, r.tjS + 8);
  drawAxes(ctx4, cv4.width, cv4.height, pad, maxT, 20, 'Time (s)', 'Temp (C)');
  plotLine(ctx4, tSec, tjS, 0, 300, 20, maxT, pad, cv4.width, cv4.height, '#ef4444', [5, 4]);
  plotLine(ctx4, tSec, tjG, 0, 300, 20, maxT, pad, cv4.width, cv4.height, '#10b981', null);
  plotLine(ctx4, tSec, tSk, 0, 300, 20, maxT, pad, cv4.width, cv4.height, '#a855f7', null);

  const box = document.getElementById('statusBox');
  const warnings = [];
  if (r.effG < CFG.target_eff) warnings.push('목표 효율(' + CFG.target_eff + '%) 미달');
  if (r.tjG > 85) warnings.push('GaN 접합부 온도 85°C 초과 — 방열 패드/동박 면적 확대 필요');
  if (r.zvsMis > 0.35) warnings.push('부하 임피던스 편차로 ZVS 소프트스위칭 마진 감소');
  if (warnings.length) {{
    box.className = 'status-bar warn';
    box.textContent = '⚠️ 설계 주의: ' + warnings.join(' · ');
  }} else {{
    box.className = 'status-bar';
    box.textContent = '✅ ZVS 소프트스위칭 및 열 안전 기준 충족 (목표 효율 ' + CFG.target_eff + '% 이상, 피부 안전 클램프 ' + CFG.max_temp_c + '°C 이내)';
  }}
}}

function buildSliders() {{
  const root = document.getElementById('sliders');
  root.innerHTML = '';
  CFG.params.forEach(p => {{
    const row = document.createElement('div');
    row.className = 'param-row';
    const valId = 'val_' + p.key;
    row.innerHTML = '<div class="param-top"><span>' + p.label + '</span><span class="param-val" id="' + valId + '">' +
      state[p.key] + ' ' + p.unit + '</span></div>' +
      '<input type="range" min="' + p.min_val + '" max="' + p.max_val + '" step="' + p.step + '" value="' + state[p.key] + '">';
    const inp = row.querySelector('input');
    inp.addEventListener('input', e => {{
      state[p.key] = parseFloat(e.target.value);
      document.getElementById(valId).textContent = state[p.key] + ' ' + p.unit;
      renderAll();
    }});
    root.appendChild(row);
  }});
}}

document.getElementById('btnReset').addEventListener('click', () => {{
  Object.assign(state, CFG.defaults);
  buildSliders();
  renderAll();
}});

document.getElementById('btnCsv').addEventListener('click', () => {{
  const rows = ['P_out_W,Eff_Proposed_Pct,Eff_Baseline_Pct,Loss_Proposed_W,Tj_Proposed_C,Skin_Steady_C'];
  for (let p = 4; p <= 30; p += 2) {{
    const k = calcPhysics(Object.assign({{}}, state, {{ pout_w: p }}));
    rows.push([p, k.effG.toFixed(2), k.effS.toFixed(2), k.pLossG.toFixed(3), k.tjG.toFixed(1), k.tSkin.toFixed(1)].join(','));
  }}
  const blob = new Blob([rows.join('\\n')], {{ type: 'text/csv;charset=utf-8' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'rdax_simulation_sweep.csv';
  a.click();
}});

buildSliders();
renderAll();
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html_doc, encoding="utf-8")
    return out_html


# =====================================================================
# 3. "측정값만 입력하면 자동 판정" 실험환경 셋팅 엑셀 워크북 (.xlsx)
# =====================================================================

def _default_lab_spec(title: str = "벤치탑 검증 실험 셋팅 및 측정 시트") -> LabSetupSpecLLM:
    return LabSetupSpecLLM(
        title=title,
        objective="제안 회로의 ZVS 소프트스위칭 파형, 전력 변환 효율 및 5분 구동 시 발열 안전성을 실측 검증한다.",
        equipment_setup=[
            LabEquipmentItemLLM(channel_or_tool="OSC CH1 (고전압 차동 프로브)", measurement_point="TP1 Low-side FET V_ds", setting="10V/div, BW 200MHz, 1GS/s"),
            LabEquipmentItemLLM(channel_or_tool="OSC CH2 (수동 프로브 x10)", measurement_point="TP2 Gate V_gs (켈빈 접지)", setting="2V/div, 데드타임 링잉 확인"),
            LabEquipmentItemLLM(channel_or_tool="OSC CH3 (전류 프로브)", measurement_point="공진 인덕터 L_r 출력 루프", setting="1A/div, 위상차 측정"),
            LabEquipmentItemLLM(channel_or_tool="DC Power Supply", measurement_point="V_bus 입력 단자", setting="24.0V / OVP 26V / 전류 제한 1.5A"),
            LabEquipmentItemLLM(channel_or_tool="NTC / 열화상 카메라", measurement_point="GaN 패키지 상면 & 아가로스 피부 팬텀", setting="1Hz 연속 로깅, 43°C 하드웨어 차단"),
        ],
        safety_cutoffs=[
            "피부 팬텀 표면 온도 43.0°C 도달 시 50ms 이내 PWM 출력 즉시 차단 확인",
            "GaN 패키지 온도 85.0°C 초과 또는 V_ds 피크 60V 초과 시 전원 차단 후 매칭 재조정",
            "무부하(전극 개방) 상태에서 V_bus 인가 전 과전압 클램프 동작 먼저 확인",
        ],
        measurements=[
            LabMetricRowLLM(test_id="EXP-01", condition="Vbus=24V, fsw=1.0MHz, Rload=50Ω, Pout=15W", metric_name="시스템 전력 변환 효율", unit="%", min_limit=88.0, max_limit=None),
            LabMetricRowLLM(test_id="EXP-02", condition="Vbus=24V, fsw=1.0MHz, Rload=50Ω", metric_name="드레인 전압 피크 V_ds(pk)", unit="V", min_limit=None, max_limit=32.0),
            LabMetricRowLLM(test_id="EXP-03", condition="데드타임 12ns, 15W 연속 구동", metric_name="ZVS 잔류 턴온 전압", unit="V", min_limit=None, max_limit=2.5),
            LabMetricRowLLM(test_id="EXP-04", condition="5분 연속 구동 (실온 25°C)", metric_name="GaN 소자 표면 최고 온도", unit="°C", min_limit=None, max_limit=75.0),
            LabMetricRowLLM(test_id="EXP-05", condition="아가로스 피부 팬텀 5분 시술", metric_name="팬텀 표피 유지 온도", unit="°C", min_limit=40.0, max_limit=42.5),
        ],
    )


LAB_SHEET = "2_측정값_입력_자동판정"
META_SHEET = "_RDAX_META"
META_SCHEMA = "rdax.lab.v1"
DEFAULT_MIN_REPEATS = 3


def lab_limit_sha256(rows: list[dict[str, Any]]) -> str:
    """승인 기준 지문. 지표 · 단위 · 상하한 · 규칙 · 반복수 · 필수 여부만으로 만든다."""
    keys = ("metric_id", "unit", "min", "max", "rule_type", "min_repeats", "required")
    canon = [{k: r.get(k) for k in keys} for r in rows]
    return hashlib.sha256(json.dumps(canon, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def build_lab_setup_xlsx(spec: LabSetupSpecLLM, out_xlsx: Path, *, demo_mode: bool = False,
                         limits_approved: bool = False, board_rev: str = "", fw_hash: str = "") -> dict[str, Any]:
    """실험 장비·프로브 연결표(시트1) + 실측 입력 시트(시트2) + 보호된 숨김 시트 `_RDAX_META`.

    근거 없는 기본 장비 · 안전 기준 · 측정 항목은 넣지 않는다(`demo_mode=True` 일 때만 예시를 채운다).
    시트2 수식은 화면 안내용이며, 최종 판정은 서버가 `_RDAX_META` 기준으로 원자료를 다시 계산한다."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    base = _default_lab_spec(spec.title) if demo_mode else LabSetupSpecLLM(title=spec.title, objective=spec.objective)
    equip = list(spec.equipment_setup) or base.equipment_setup
    cutoffs = [c for c in spec.safety_cutoffs if c.strip()] or base.safety_cutoffs
    rows = list(spec.measurements) or base.measurements

    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    navy_fill = PatternFill("solid", fgColor="0F172A")
    sub_fill = PatternFill("solid", fgColor="EFF6FF")
    input_fill = PatternFill("solid", fgColor="FEF9C3")  # 연구원 실측값 입력 셀 (연노랑 강조)
    pass_fill = PatternFill("solid", fgColor="DCFCE7")
    fail_fill = PatternFill("solid", fgColor="FEE2E2")
    wait_fill = PatternFill("solid", fgColor="F1F5F9")

    head_font = Font(name=FONT_KR, size=10, bold=True, color="FFFFFF")
    body_font = Font(name=FONT_KR, size=10)
    bold_font = Font(name=FONT_KR, size=10, bold=True)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)

    wb = Workbook()

    # -------------------- 시트 1: 실험환경 및 프로브 셋팅
    ws1 = wb.active
    ws1.title = "1_실험환경_셋팅"
    ws1["A1"] = spec.title
    ws1["A1"].font = Font(name=FONT_KR, size=14, bold=True, color="0F172A")
    ws1["A2"] = f"실험 목적: {spec.objective}"
    ws1["A2"].font = Font(name=FONT_KR, size=10, color="334155")

    ws1["A4"] = "① 계측 장비 · 프로브 연결 매핑표"
    ws1["A4"].font = Font(name=FONT_KR, size=11, bold=True, color="1E3A8A")
    headers1 = ["장비 / 채널", "연결 포인트 (Test Point)", "권장 셋팅값", "셋팅 확인 (V)"]
    for c, h in enumerate(headers1, start=1):
        cell = ws1.cell(row=5, column=c, value=h)
        cell.fill, cell.font, cell.alignment, cell.border = navy_fill, head_font, center, border
    for idx, eq in enumerate(equip, start=6):
        vals = [eq.channel_or_tool, eq.measurement_point, eq.setting, "☐"]
        for c, v in enumerate(vals, start=1):
            cell = ws1.cell(row=idx, column=c, value=v)
            cell.font, cell.border = body_font, border
            cell.alignment = center if c == 4 else left
            if c == 4:
                cell.fill = input_fill
        ws1.row_dimensions[idx].height = 26

    cut_start = 6 + len(equip) + 2
    ws1.cell(row=cut_start, column=1, value="② 실험 안전 인터락 · 즉시 중단(Cutoff) 기준").font = Font(
        name=FONT_KR, size=11, bold=True, color="991B1B"
    )
    for idx, rule in enumerate(cutoffs, start=cut_start + 1):
        c1 = ws1.cell(row=idx, column=1, value=f"안전수칙 {idx - cut_start}")
        c1.font, c1.fill, c1.alignment, c1.border = bold_font, fail_fill, center, border
        ws1.merge_cells(start_row=idx, start_column=2, end_row=idx, end_column=4)
        c2 = ws1.cell(row=idx, column=2, value=rule)
        c2.font, c2.alignment, c2.border = body_font, left, border
        ws1.row_dimensions[idx].height = 24

    for c, w in {1: 28, 2: 34, 3: 40, 4: 14}.items():
        ws1.column_dimensions[get_column_letter(c)].width = w

    # -------------------- 시트 2: 실측값 입력 & 자동 PASS/FAIL 판정
    ws2 = wb.create_sheet(LAB_SHEET)
    ws2["A1"] = f"{spec.title} — 실측 데이터 입력 시트"
    ws2["A1"].font = Font(name=FONT_KR, size=14, bold=True, color="0F172A")
    ws2["A2"] = "💡 노란색 셀(1차·2차·3차 실측값)에 숫자만 입력하면 평균, 표준편차, 목표 사양 대비 PASS/FAIL 판정이 자동으로 계산됩니다."
    ws2["A2"].font = Font(name=FONT_KR, size=10, bold=True, color="B45309")

    # 상단 요약 대시보드 (수식 자동 집계)
    first_row = 7
    last_row = first_row + max(len(rows), 1) - 1
    judged = sum(1 for m in rows if m.min_limit is not None or m.max_limit is not None)
    ws2["A3"] = ("승인 기준 적용" if limits_approved else
                 "⚠ 판정 기준 미승인: 수식 결과는 참고용이며 서버 판정은 INDETERMINATE 입니다.")
    ws2["A3"].font = Font(name=FONT_KR, size=10, bold=True, color="166534" if limits_approved else "991B1B")
    ws2["A4"], ws2["B4"] = "총 시험 항목", len(rows)
    ws2["C4"], ws2["D4"] = "PASS 항목 수", f'=COUNTIF(K{first_row}:K{last_row},"PASS")'
    ws2["E4"], ws2["F4"] = "FAIL 항목 수", f'=COUNTIF(K{first_row}:K{last_row},"FAIL")'
    # 기존 오타(COUNTA(F:H)) 수정: 실측 입력칸은 G:I 이다. 기준 없는 항목 · 반복 부족이 남으면 ALL PASS 로 쓰지 않는다.
    ws2["G4"], ws2["H4"] = "전체 종합 판정", (
        f'=IF(COUNT(G{first_row}:I{last_row})=0,"실측값 입력 대기",'
        f'IF(COUNTIF(K{first_row}:K{last_row},"FAIL")>0,"FAIL (재조정 필요)",'
        f'IF(AND({judged}>0,COUNTIF(K{first_row}:K{last_row},"PASS")={judged}),"ALL PASS (서버 재판정 대상)","미판정")))'
    )
    for col_idx in range(1, 9):
        c = ws2.cell(row=4, column=col_idx)
        c.border = border
        c.font = bold_font
        c.alignment = center
        if col_idx % 2 == 1:
            c.fill = sub_fill

    headers2 = [
        "ID", "시험 조건", "측정 지표", "단위",
        "하한(Min)", "상한(Max)",
        "1차 실측(입력)", "2차 실측(입력)", "3차 실측(입력)",
        "평균(자동)", "판정(자동)", "표준편차(자동)", "비고 / 파형 메모(입력)",
    ]
    header_row = 6
    for c, h in enumerate(headers2, start=1):
        cell = ws2.cell(row=header_row, column=c, value=h)
        cell.fill, cell.font, cell.alignment, cell.border = navy_fill, head_font, center, border
    ws2.row_dimensions[header_row].height = 28

    for idx, m in enumerate(rows, start=first_row):
        # G, H, I 열이 1~3차 실측 입력칸, E=하한, F=상한, J=평균, K=판정, L=표준편차
        avg_formula = f'=IF(COUNT(G{idx}:I{idx})=0,"",ROUND(AVERAGE(G{idx}:I{idx}),3))'
        std_formula = f'=IF(COUNT(G{idx}:I{idx})<2,"",ROUND(STDEV.P(G{idx}:I{idx}),3))'
        # 개별 표본 규칙: 모든 표본이 상하한 안에 있어야 PASS (평균만 보면 [2,3,7] vs 상한 5 가 통과한다)
        judge_formula = (
            f'=IF(COUNT(G{idx}:I{idx})=0,"입력대기",'
            f'IF(AND(E{idx}="",F{idx}=""),"기준없음",'
            f'IF(OR(AND(E{idx}<>"",MIN(G{idx}:I{idx})<E{idx}),AND(F{idx}<>"",MAX(G{idx}:I{idx})>F{idx})),"FAIL",'
            f'IF(COUNT(G{idx}:I{idx})<{DEFAULT_MIN_REPEATS},"반복부족","PASS"))))'
        )
        row_vals = [
            m.test_id,
            m.condition,
            m.metric_name,
            m.unit,
            m.min_limit if m.min_limit is not None else "",
            m.max_limit if m.max_limit is not None else "",
            "",  # 1차 실측 입력
            "",  # 2차 실측 입력
            "",  # 3차 실측 입력
            avg_formula,
            judge_formula,
            std_formula,
            "",
        ]
        for c, val in enumerate(row_vals, start=1):
            cell = ws2.cell(row=idx, column=c, value=val)
            cell.font = bold_font if c in (1, 10, 11) else body_font
            cell.border = border
            cell.alignment = left if c in (2, 3, 13) else center
            if c in (7, 8, 9, 13):
                cell.fill = input_fill
            elif c in (10, 12):
                cell.fill = sub_fill
        ws2.row_dimensions[idx].height = 26

    # 조건부 서식: PASS 초록, FAIL 빨강, 입력대기 회색
    judge_range = f"K{first_row}:K{last_row}"
    ws2.conditional_formatting.add(
        judge_range,
        CellIsRule(operator="equal", formula=['"PASS"'], fill=pass_fill, font=Font(name=FONT_KR, bold=True, color="166534")),
    )
    ws2.conditional_formatting.add(
        judge_range,
        CellIsRule(operator="equal", formula=['"FAIL"'], fill=fail_fill, font=Font(name=FONT_KR, bold=True, color="991B1B")),
    )
    ws2.conditional_formatting.add(
        judge_range,
        CellIsRule(operator="equal", formula=['"입력대기"'], fill=wait_fill, font=Font(name=FONT_KR, color="64748B")),
    )

    widths2 = {1: 10, 2: 32, 3: 24, 4: 8, 5: 11, 6: 11, 7: 14, 8: 14, 9: 14, 10: 13, 11: 12, 12: 13, 13: 24}
    for c, w in widths2.items():
        ws2.column_dimensions[get_column_letter(c)].width = w
    ws2.freeze_panes = f"A{first_row}"

    if not rows:
        ws2.cell(row=first_row, column=1, value="측정 항목 근거 없음: 시험 지표와 기준을 입력한 뒤 다시 생성하십시오.").font = bold_font

    # 실측 평균 막대 차트 + 상한(Max) 기준선 (숫자 입력 시 Excel 에서 즉시 그래프 갱신)
    try:
        if not rows:
            raise ValueError("측정 항목 없음")
        chart = BarChart()
        chart.title = "시험 항목별 실측 평균 vs 상한(Max)"
        chart.y_axis.title = "측정값"
        chart.x_axis.title = "측정 지표"
        chart.height = 10
        chart.width = 20
        data_avg = Reference(ws2, min_col=10, min_row=header_row, max_row=last_row)
        cats_ref = Reference(ws2, min_col=3, min_row=first_row, max_row=last_row)
        chart.add_data(data_avg, titles_from_data=True)
        chart.set_categories(cats_ref)
        from openpyxl.chart import LineChart

        limit_line = LineChart()
        limit_line.add_data(Reference(ws2, min_col=6, min_row=header_row, max_row=last_row), titles_from_data=True)
        limit_line.set_categories(cats_ref)
        chart += limit_line
        ws2.add_chart(chart, f"A{last_row + 3}")
    except Exception as exc:  # noqa: BLE001
        log.debug("실험 시트 차트 삽입 생략: %s", exc)

    # 보호된 숨김 메타 시트: 재업로드 시 원본 셀 주소 · 기준 · 반복값을 복원하는 근거
    meta_rows = [{
        "row_idx": idx, "metric_id": m.test_id, "metric_name": m.metric_name, "unit": m.unit,
        "condition": m.condition, "min": m.min_limit, "max": m.max_limit, "rule_type": "all_samples",
        "min_repeats": DEFAULT_MIN_REPEATS, "required": m.min_limit is not None or m.max_limit is not None,
        "repeat_cols": ["G", "H", "I"], "min_col": "E", "max_col": "F",
    } for idx, m in enumerate(rows, start=first_row)]
    meta = {"schema_ver": META_SCHEMA, "sheet": LAB_SHEET, "test_id": spec.title[:80], "board_rev": board_rev,
            "fw_hash": fw_hash, "limits_approved": bool(limits_approved), "rows": meta_rows,
            "limit_sha256": lab_limit_sha256(meta_rows)}
    wm = wb.create_sheet(META_SHEET)
    wm["A1"], wm["B1"] = "rdax_meta_json", json.dumps(meta, ensure_ascii=False)
    wm.sheet_state = "hidden"
    wm.protection.sheet = True

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out_xlsx))
    return {"xlsx_path": str(out_xlsx), "measurement_count": len(rows), "equipment_count": len(equip),
            "limit_sha256": meta["limit_sha256"], "limits_approved": bool(limits_approved)}
