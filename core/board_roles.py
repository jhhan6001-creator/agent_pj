"""Platform 4.74.0: 도면 레이어 역할 지정 (FIT-01, ADR 075, 계획안 07장 2 · 3절).

DXF 레이어마다 「무엇을 그린 선인가」를 정한다. 사람이 정한 역할만 확정으로 보고, 나머지는 추정으로 둔다.
- 추정은 형상(가장 넓은 닫힌 윤곽 · 외곽 안의 원)과 레이어 이름을 함께 본다. 둘이 다르면 「확인 필요」로 표시한다.
- 외곽 · 체결 · 수납 내벽은 추정 그대로 검사에 쓴다(ADR 045 의 기존 판정과 같다).
- 삽입 부품 외형 · 개구 · 금지 구역은 이름만으로 추정하므로 사람이 정하기 전에는 검사에 쓰지 않는다. 틀린 개구로 적합을 내지 않기 위해서다.
- 정한 역할이 형상과 맞지 않으면(외곽 레이어에 닫힌 윤곽이 없음 등) 판정을 보류하고 그 레이어를 알린다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .dxf2d import Circle, Drawing, Loop

ROLE_VERSION = "layer-roles-1"
PCB_ROLES = {"outline": "기판 외곽", "mount": "체결 홀", "connector": "삽입 부품 외형", "ignore": "검사 제외"}
MECH_ROLES = {"cavity": "수납 내벽", "mount": "체결 보스 · 홀", "opening": "개구", "keepout": "금지 구역", "ignore": "검사 제외"}
ROLES = {"pcb": PCB_ROLES, "mech": MECH_ROLES}
# 이름만으로 정한 추정은 검사에 쓰지 않는 역할
NAME_ONLY = {"connector", "opening", "keepout"}

_HINTS: list[tuple[str, re.Pattern[str]]] = [
    ("keepout", re.compile(r"keep.?out|restrict|금지", re.I)),
    ("opening", re.compile(r"open|cut.?out|window|개구|구멍창", re.I)),
    ("connector", re.compile(r"conn|^j\d+|[_\-\s]j\d+|usb|plug|jack|커넥터|단자", re.I)),
    ("cavity", re.compile(r"cavity|inner|pocket|내벽|수납", re.I)),
    ("mount", re.compile(r"hole|mount|drill|boss|screw|홀|체결|보스|나사", re.I)),
    ("outline", re.compile(r"edge|outline|board|dimension|profile|외곽|기판", re.I)),
]


def name_hint(layer: str, kind: str) -> str:
    for role, pat in _HINTS:
        if role in ROLES[kind] and pat.search(layer or ""):
            return role
    return ""


@dataclass
class Layered:
    """역할을 얹은 도면 요소. 원본 순서를 지킨다(홀 번호가 종전과 같게). roles 는 확정된 레이어 → 역할."""
    loops: list[Loop] = field(default_factory=list)
    circles: list[Circle] = field(default_factory=list)
    roles: dict[str, str] = field(default_factory=dict)
    problems: list[dict[str, Any]] = field(default_factory=list)

    def has(self, role: str) -> bool:
        return role in self.roles.values()

    def layers_of(self, role: str) -> set[str]:
        return {ly for ly, r in self.roles.items() if r == role}

    def pick_loops(self, role: str) -> list[Loop]:
        want = self.layers_of(role)
        return [lp for lp in self.loops if lp.layer in want]

    def pick_circles(self, role: str) -> list[Circle]:
        want = self.layers_of(role)
        return [c for c in self.circles if c.layer in want]

    def kept_loops(self, *skip: str) -> list[Loop]:
        drop = {ly for ly, r in self.roles.items() if r in ("ignore", *skip)}
        return [lp for lp in self.loops if lp.layer not in drop]

    def kept_circles(self, *skip: str) -> list[Circle]:
        drop = {ly for ly, r in self.roles.items() if r in ("ignore", *skip)}
        return [c for c in self.circles if c.layer not in drop]


def _by_layer(dw: Drawing) -> tuple[dict[str, list[Loop]], dict[str, list[Circle]]]:
    loops: dict[str, list[Loop]] = {}
    circles: dict[str, list[Circle]] = {}
    for lp in dw.loops:
        loops.setdefault(lp.layer, []).append(lp)
    for c in dw.circles:
        circles.setdefault(c.layer, []).append(c)
    return loops, circles


def layer_names(dw: Drawing) -> list[str]:
    loops, circles = _by_layer(dw)
    seen = list(dict.fromkeys([*dw.layers, *loops, *circles]))
    return [ly for ly in seen if ly in loops or ly in circles]


def propose(dw: Drawing, kind: str) -> list[dict[str, Any]]:
    """레이어별 추정 역할. basis 는 geometry(형상) · name(이름) · none. conflict 는 형상과 이름이 다를 때."""
    if kind not in ROLES:
        raise ValueError("파일 종류는 pcb 또는 mech 입니다.")
    loops, circles = _by_layer(dw)
    outline_layer = ""
    if kind == "pcb" and dw.loops:
        outline = max(dw.loops, key=lambda lp: abs(lp.area()))
        outline_layer = outline.layer
    out = []
    for ly in layer_names(dw):
        nl, nc = len(loops.get(ly, [])), len(circles.get(ly, []))
        hint = name_hint(ly, kind)
        geo = ""
        if kind == "pcb":
            if ly == outline_layer:
                geo = "outline"
            elif nc and not nl:
                geo = "mount"
        else:
            if nc and not nl:
                geo = "mount"
            elif nl and not nc and hint not in NAME_ONLY:
                geo = "cavity"
        role, basis = (geo, "geometry") if geo else ((hint, "name") if hint else ("ignore" if kind == "pcb" and nl else "", "none"))
        conflict = bool(geo and hint and geo != hint and not (geo == "cavity" and hint == "outline"))
        note = ""
        if conflict:
            note = f"이름은 {ROLES[kind][hint]}, 형상은 {ROLES[kind][geo]}로 보입니다. 어느 쪽인지 정해 주세요."
        elif basis == "name" and role in NAME_ONLY:
            note = "이름으로만 추정했습니다. 정하기 전에는 검사에 쓰지 않습니다."
        elif basis == "none":
            note = "역할을 추정하지 못했습니다." if not role else "기판 외곽이 아닌 윤곽이라 검사에서 뺐습니다."
        out.append({"layer": ly, "loops": nl, "circles": nc, "proposed": role, "basis": basis, "hint": hint,
                    "conflict": conflict, "note": note})
    return out


def clean(mapping: Any, kind: str, layers: list[str]) -> dict[str, str]:
    """사람이 보낸 역할 표를 검사한다. 빈 역할은 「정하지 않음」으로 빠진다."""
    if mapping is None:
        return {}
    if not isinstance(mapping, dict):
        raise ValueError("역할은 레이어 이름 → 역할 표로 보내 주세요.")
    allowed = ROLES[kind]
    out: dict[str, str] = {}
    for ly, role in mapping.items():
        ly, role = str(ly), str(role or "")
        if not role:
            continue
        if ly not in layers:
            raise ValueError(f"도면에 없는 레이어입니다: {ly[:60]}")
        if role not in allowed:
            raise ValueError(f"{kind_label(kind)} 도면에 쓸 수 없는 역할입니다: {role[:30]}")
        out[ly] = role
    if kind == "pcb" and sum(1 for r in out.values() if r == "outline") > 1:
        raise ValueError("기판 외곽 레이어는 하나만 정할 수 있습니다.")
    return dict(sorted(out.items()))


def kind_label(kind: str) -> str:
    return "PCB" if kind == "pcb" else "하우징"


def apply(dw: Drawing, confirmed: Optional[dict[str, str]], kind: str) -> Layered:
    """확정한 역할을 도면에 얹는다. 역할이 형상과 맞지 않으면 problems 에 남긴다(판정 보류)."""
    loops, circles = _by_layer(dw)
    roles = dict(confirmed or {})
    lay = Layered(list(dw.loops), list(dw.circles), roles)
    name = kind_label(kind)
    for ly, role in roles.items():
        nl, nc = len(loops.get(ly, [])), len(circles.get(ly, []))
        need_loop = role in ("outline", "connector", "cavity", "opening", "keepout")
        if ly not in loops and ly not in circles:
            lay.problems.append({"side": name, "layer": ly, "role": role, "detail": f"{name} 도면에 「{ly}」 레이어의 도형이 없습니다."})
        elif need_loop and not nl:
            lay.problems.append({"side": name, "layer": ly, "role": role,
                                 "detail": f"「{ly}」을 {ROLES[kind][role]}로 정했지만 닫힌 윤곽이 없습니다. 끊긴 곳을 고치거나 역할을 다시 정해 주세요."})
        elif role == "mount" and not nc:
            lay.problems.append({"side": name, "layer": ly, "role": role,
                                 "detail": f"「{ly}」을 체결 위치로 정했지만 원이 없습니다."})
    return lay


def role_summary(confirmed: dict[str, str], kind: str) -> str:
    if not confirmed:
        return "추정"
    return ", ".join(f"{ly}={ROLES[kind].get(r, r)}" for ly, r in confirmed.items())
