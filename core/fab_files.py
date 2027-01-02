"""Engine 4.35.0 · Platform 4.99.0 · 제조 파일 읽기: Gerber · Excellon 드릴 · 보드 적층 · STL · STEP 머리말과 형식별 한계 공개 (RD-AX 5.0 작업 단위 20, ADR 101).

통합설계안 v1.2 14.3 「Gerber · 드릴 · 보드 적층 및 이동 경로는 검증된 기준 자료로 검증할 수 있는 범위부터 추가한다」,
4장 입력 표의 「STEP · DXF · BOM · HEX: 원본 형식을 식별하고 승인된 전용 도구에 전달 가능한지 표시」, 18.1 「정밀 CAD: 실제 연동 규약과 시험용 대상이 확인된 범위만」,
ADR 045 의 「단위 없는 파일은 사람에게 확인, 지원하지 않는 개체의 수를 알린다」를 따른다.

- 파일은 읽고 돌려줄 뿐 저장하지 않는다. 형식은 확장자가 아니라 내용으로 가린다.
- 형식마다 읽는 명령만 해석하고, 나머지는 명령 이름과 개수로 「읽지 않은 것」에 남긴다. 그 명령이 결과에 영향을 줄 수 있으면 해당 값을 「확인 불가」로 둔다.
- 단위 · 좌표 형식이 파일에서 확정되지 않으면 추정하지 않고 묻는다(좌표를 쓰는 대조를 하지 않는다).
- 층 역할은 파일 속성(Gerber X2 TF.FileFunction, Excellon 주석의 TF.FileFunction)에서만 읽는다. 파일 이름으로 정하지 않는다.
- 대조: 드릴이 보드 외곽 안에 있는지, 구멍 가장자리와 외곽 사이 거리, 도금 구멍이 동박 층의 패드(플래시) 중심에 있는지, 적층 두께 합과 선언 두께,
  동박 층 수와 동박 Gerber · 드릴 층 범위. 모두 사람이 확인할 근거이며 제조 가능 판정(DFM)이 아니다.
- STL 은 외곽 · 체적 · 닫힘만 읽는다(단위 없음, 간섭 판정에 쓰지 않음, 14.3). STEP 은 머리말과 단위 · 개체 수만 읽고 형상은 계산하지 않는다.
모델을 부르지 않는다.
"""
from __future__ import annotations

import base64
import binascii
import math
import re
import struct
from collections import Counter
from typing import Any, Iterable, Mapping, Optional, Sequence

from .dxf2d import EPS_MM

RULE_VERSION = "fab-1"
TOOL = "RD-AX 제조 파일 읽기 fab-1 · Gerber RS-274X 일부 · Excellon 일부 · STL · STEP 머리말(외부 도구 없음)"
MAX_FILES = 10
MAX_BYTES = 4 * 1024 * 1024
PAD_EPS_MM = 0.01       # 드릴 중심과 패드 중심이 이 안이면 같은 자리로 본다
IN = 25.4

GERBER, EXCELLON, STL, STEP, DXF, UNKNOWN = "gerber", "excellon", "stl", "step", "dxf", "unknown"
KIND_KO = {GERBER: "Gerber(RS-274X)", EXCELLON: "Excellon 드릴", STL: "STL 메시", STEP: "STEP", DXF: "DXF", UNKNOWN: "알 수 없는 형식"}

# ================================================================ 형식별 한계(화면 · 문서 · 시험이 같은 표를 쓴다)
LIMITS: list[dict[str, Any]] = [
    {"kind": GERBER, "label": KIND_KO[GERBER],
     "reads": ["좌표 형식(FS, 선행 0 생략 · 절대 좌표)과 단위(MO)", "원 · 사각 · 장원 · 다각형 조리개(AD)", "선 그리기(D01) · 이동(D02) · 찍기(D03)",
               "원호(G02 · G03, G75 다사분면)", "영역(G36 · G37)", "극성(LP) 개수", "파일 속성 TF.FileFunction(층 역할)", "외곽 층의 닫힘 · 크기"],
     "not_read": ["조리개 매크로(AM) 모양 → 그 조리개로 찍은 범위는 확인 불가", "단계 반복(SR) → 범위 확인 불가", "블록 조리개(AB)",
                  "단일 사분면 원호(G74) → 범위 확인 불가", "증분 좌표 · 후행 0 생략(옛 형식) → 좌표 확인 불가", "지운 극성(LPC)으로 뺀 모양은 범위에서 빼지 않음",
                  "동박 간격 · 선폭 규칙(DRC) · 제조 가능 판정"],
     "checked_with": "합성 기준 자료 FAB-REF-1(4층 40 × 30 mm, 모서리 원호 R2 4개, 드릴 3종 12개, 패드 8개)의 손으로 푼 외곽 · 개수 · 범위와 0.001 mm 안에서 일치"},
    {"kind": EXCELLON, "label": KIND_KO[EXCELLON],
     "reads": ["단위(METRIC · INCH)와 0 생략(LZ · TZ) · 자릿수(METRIC,000.000 · ;FILE_FORMAT=3:3)", "공구 지름(TnCd)과 공구별 구멍 수",
               "구멍 좌표(소수점 있는 좌표는 형식 선언 없이도 읽음)", "슬롯(G85)의 두 끝점", "주석의 TF.FileFunction(도금 · 비도금, 층 범위)"],
     "not_read": ["라우팅(G00 · G01 · M15 · M16) → 외곽 가공 경로 확인 불가", "반복 명령(R) · 패턴(M25 · M01 · M02)", "소수점 없는 좌표인데 자릿수 선언이 없을 때 → 좌표 확인 불가",
                  "공구 이송 · 회전 속도", "구멍 도금 두께 · 공차"],
     "checked_with": "FAB-REF-1 드릴 파일 두 개(도금 METRIC 소수점 · 비도금 INCH TZ 2:4)의 공구별 개수와 좌표가 손으로 푼 값과 0.001 mm 안에서 일치"},
    {"kind": "stackup", "label": "보드 적층표(사람이 적는 표)",
     "reads": ["층 이름 · 종류(동박 · 코어 · 프리프레그 · 솔더마스크) · 두께와 출처", "선언 두께와 출처"],
     "not_read": ["유전율 · 임피던스 계산", "제조사 적층표와의 일치(제조사 확인 전)", "도금 · 압착 후 두께 변화"],
     "checked_with": "FAB-REF-1 적층 9줄 합 1.600 mm, 동박 4층이 동박 Gerber 4장 · 드릴 층 범위 1–4 와 일치"},
    {"kind": STL, "label": KIND_KO[STL],
     "reads": ["ASCII · 이진 STL", "삼각형 수 · 외곽 상자", "닫힘(모든 모서리를 두 면이 공유) · 방향 일관성", "닫혔을 때만 체적"],
     "not_read": ["단위(STL 에는 단위가 없음 → 사람이 확인)", "간섭 · 여유 판정(메시로 합격을 주지 않음, 14.3)", "색 · 재질"],
     "checked_with": "합성 정육면체 10 mm(ASCII · 이진)의 체적 1,000 mm³ · 삼각형 12개, 한 면을 뺀 열린 상자를 「열림」으로 가림"},
    {"kind": STEP, "label": KIND_KO[STEP],
     "reads": ["머리말(FILE_SCHEMA → AP203 · AP214 · AP242)", "길이 단위(SI_UNIT · CONVERSION_BASED_UNIT)", "솔리드 · 면 개체 수"],
     "not_read": ["형상 전체 → 계산 불가(승인된 CAD 해석 도구와 시험용 대상이 확인된 뒤 연결, 18.1)", "조립 구조 · 색 · PMI"],
     "checked_with": "합성 STEP 머리말 세 종(AP203 · AP214 · AP242)의 규격 · 단위 · 개체 수"},
    {"kind": DXF, "label": KIND_KO[DXF],
     "reads": ["이 화면에서는 읽지 않음 → 설계함의 평면 정합(ADR 045 · 075)에서 읽음"],
     "not_read": ["여기서 DXF 형상 대조"], "checked_with": "설계함 시험(ADR 045 · 075)"},
]


# ================================================================ 입력 정리 · 형식 가리기
def _text_of(f: Mapping[str, Any]) -> tuple[str, bytes]:
    """{"name", "text"} 또는 {"name", "base64"} → (이름, 바이트)."""
    name = " ".join(str(f.get("name") or "").split())[:120] or "이름 없는 파일"
    if f.get("base64") not in (None, ""):
        try:
            data = base64.b64decode(str(f["base64"]), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"{name}: base64 를 읽지 못했습니다.") from exc
    else:
        data = str(f.get("text") or "").encode("utf-8", "replace")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{name}: 파일은 {MAX_BYTES // (1024 * 1024)} MB 까지 읽습니다.")
    return name, data


def sniff(data: bytes) -> str:
    head = data[:4096].decode("latin-1", "replace")
    if head.lstrip().startswith("ISO-10303-21"):
        return STEP
    if len(data) >= 84:
        n = struct.unpack("<I", data[80:84])[0]
        if 84 + 50 * n == len(data) and not head.lstrip().lower().startswith("solid") or (84 + 50 * n == len(data) and "facet" not in head):
            return STL
    low = head.lower()
    if low.lstrip().startswith("solid") and "facet" in low:
        return STL
    if "%FS" in head or "%MO" in head or re.search(r"%TF\.", head):
        return GERBER
    if re.search(r"^\s*M48\s*$", head, re.M):
        return EXCELLON
    if re.search(r"^\s*0\s*\r?\n\s*SECTION", head, re.M):
        return DXF
    return UNKNOWN


def _r(x: Optional[float], n: int = 4) -> Optional[float]:
    return None if x is None else round(x + 0.0, n) + 0.0


class Box:
    def __init__(self) -> None:
        self.x0 = self.y0 = math.inf
        self.x1 = self.y1 = -math.inf

    def add(self, x: float, y: float, hx: float = 0.0, hy: float = 0.0) -> None:
        self.x0, self.y0 = min(self.x0, x - hx), min(self.y0, y - hy)
        self.x1, self.y1 = max(self.x1, x + hx), max(self.y1, y + hy)

    def out(self) -> Optional[dict[str, Any]]:
        if self.x0 is math.inf:
            return None
        return {"x": [_r(self.x0), _r(self.x1)], "y": [_r(self.y0), _r(self.y1)], "w_mm": _r(self.x1 - self.x0), "h_mm": _r(self.y1 - self.y0)}


def arc_box(box: Box, sx: float, sy: float, ex: float, ey: float, cx: float, cy: float, cw: bool, hx: float = 0.0, hy: float = 0.0) -> None:
    """원호(다사분면)의 외곽 상자: 두 끝점과 지나가는 축 방향 극점."""
    r = math.hypot(sx - cx, sy - cy)
    a0, a1 = math.atan2(sy - cy, sx - cx), math.atan2(ey - cy, ex - cx)
    if cw:
        a0, a1 = a1, a0
    if a1 <= a0 + 1e-12:
        a1 += 2 * math.pi
    box.add(sx, sy, hx, hy)
    box.add(ex, ey, hx, hy)
    k = math.ceil(a0 / (math.pi / 2))
    while k * math.pi / 2 < a1 - 1e-12:
        t = k * math.pi / 2
        box.add(cx + r * math.cos(t), cy + r * math.sin(t), hx, hy)
        k += 1


# ================================================================ Gerber RS-274X (일부)
def _file_function(attrs: Sequence[str]) -> dict[str, Any]:
    """TF.FileFunction,Copper,L1,Top → {"role": "copper", "layer": 1, "side": "top"}."""
    for a in attrs:
        if a.startswith(".FileFunction"):
            parts = [p.strip() for p in a.split(",")[1:]]
            if not parts:
                break
            role = parts[0].lower()
            out: dict[str, Any] = {"role": role, "raw": ",".join(parts)[:80]}
            if role == "copper" and len(parts) >= 2 and parts[1][:1].upper() == "L" and parts[1][1:].isdigit():
                out["layer"] = int(parts[1][1:])
                out["side"] = parts[2].lower() if len(parts) >= 3 else ""
            if role in ("plated", "nonplated") and len(parts) >= 3 and parts[1].isdigit() and parts[2].isdigit():
                out["span"] = [int(parts[1]), int(parts[2])]
            return out
    return {"role": "", "raw": ""}


def parse_gerber(text: str) -> dict[str, Any]:
    """RS-274X 의 읽는 명령만 해석한다. 좌표는 mm 로 돌린다."""
    unsupported: Counter[str] = Counter()
    asks: list[str] = []
    fs: Optional[tuple[str, int, int]] = None   # (zero 생략, 정수 자리, 소수 자리)
    unit = ""
    apertures: dict[int, dict[str, Any]] = {}
    attrs: list[str] = []
    polarity: Counter[str] = Counter()
    macros: set[str] = set()
    box = Box()
    flashes: list[dict[str, Any]] = []
    draws: list[dict[str, Any]] = []   # {"kind": "line" | "arc", "a": (x, y), "b": (x, y), "c": (x, y) | None, "cw": bool, "ap": n, "region": bool}
    regions = arcs = 0
    x = y = 0.0
    mode, ap, in_region, quadrant, ended = "G01", None, False, "", False
    unreliable: set[str] = set()

    # % ... % 확장 블록과 일반 블록(* 로 끝남)을 나눈다
    tokens: list[tuple[bool, str]] = []
    i, n = 0, len(text)
    while i < n:
        if text[i].isspace():
            i += 1
            continue
        if text[i] == "%":
            j = text.find("%", i + 1)
            if j < 0:
                asks.append("닫히지 않은 확장 명령(%)이 있습니다.")
                break
            for blk in text[i + 1:j].split("*"):
                if blk.strip():
                    tokens.append((True, "".join(blk.split())))
            i = j + 1
        else:
            j = text.find("*", i)
            if j < 0:
                if text[i:].strip():
                    unsupported["끝 표시(*) 없는 줄"] += 1
                break
            blk = "".join(text[i:j].split())
            if blk:
                tokens.append((False, blk))
            i = j + 1

    def coord(s: Optional[str]) -> Optional[float]:
        if s is None:
            return None
        if "." in s:
            v = float(s)
        else:
            if fs is None:
                return math.nan
            z, ni, nd = fs
            sign = -1.0 if s.startswith("-") else 1.0
            digits = s.lstrip("+-")
            if z == "T":
                digits = digits.ljust(ni + nd, "0")
            v = sign * int(digits or "0") / 10 ** nd
        return v * (IN if unit == "in" else 1.0)

    def half(a: Optional[int]) -> tuple[float, float]:
        d = apertures.get(a) if a is not None else None
        if not d or d["shape"] == "macro":
            return 0.0, 0.0
        if d["shape"] in ("C", "P"):
            return d["size"][0] / 2, d["size"][0] / 2
        return d["size"][0] / 2, d["size"][1] / 2 if len(d["size"]) > 1 else d["size"][0] / 2

    for ext, blk in tokens:
        if ext:
            if blk.startswith("FS"):
                m = re.fullmatch(r"FS([LTD]?)([AI])X(\d)(\d)Y(\d)(\d)", blk)
                if not m:
                    asks.append(f"좌표 형식 {blk[:20]} 를 읽지 못했습니다.")
                    continue
                if m.group(2) == "I":
                    unsupported["증분 좌표(FS I)"] += 1
                    unreliable.add("coords")
                z = m.group(1) or "L"
                if z == "T":
                    unsupported["후행 0 생략(FS T, 옛 형식)"] += 1
                fs = (z, int(m.group(3)), int(m.group(4)))
            elif blk in ("MOMM", "MOIN"):
                unit = "mm" if blk == "MOMM" else "in"
            elif blk.startswith("AD"):
                m = re.fullmatch(r"ADD(\d+)([A-Za-z_$][\w.$]*),?(.*)", blk)
                if not m:
                    unsupported["읽지 못한 조리개 정의"] += 1
                    continue
                num, shape, rest = int(m.group(1)), m.group(2), m.group(3)
                scale = IN if unit == "in" else 1.0
                if shape in ("C", "R", "O", "P"):
                    try:
                        vals = [float(v) * scale for v in rest.split("X") if v]
                    except ValueError:
                        unsupported["읽지 못한 조리개 정의"] += 1
                        continue
                    if shape == "P" and len(vals) >= 2:
                        vals[1] /= scale  # 꼭짓점 수는 단위를 곱하지 않는다
                    apertures[num] = {"shape": shape, "size": vals}
                else:
                    apertures[num] = {"shape": "macro", "name": shape, "size": []}
                    if shape not in macros:
                        unsupported[f"매크로 조리개 {shape}"] += 1
            elif blk.startswith("AM"):
                macros.add(blk[2:].split("*")[0][:30])
                unsupported["조리개 매크로 정의(AM)"] += 1
            elif blk.startswith("LP"):
                polarity[blk[2:3]] += 1
                if blk[2:3] == "C":
                    unsupported["지운 극성(LPC)"] += 1
            elif blk.startswith("SR"):
                if blk not in ("SR", "SRX1Y1I0J0", "SRX1Y1I0.0J0.0"):
                    unsupported["단계 반복(SR)"] += 1
                    unreliable.add("extent")
            elif blk.startswith("AB"):
                unsupported["블록 조리개(AB)"] += 1
                unreliable.add("extent")
            elif blk.startswith("TF"):
                attrs.append(blk[2:])
            elif blk.startswith(("TA", "TO", "TD", "IP", "IN", "LN", "G04")):
                continue
            else:
                unsupported[f"확장 명령 {blk[:2]}"] += 1
            continue
        # 일반 블록
        if blk.startswith("G04"):
            continue
        if blk in ("M02", "M00", "M01"):
            ended = True
            continue
        for g in re.findall(r"G0?(\d+)", blk):
            g = int(g)
            if g in (1, 2, 3):
                mode = f"G0{g}"
            elif g == 36:
                in_region, regions = True, regions + 1
            elif g == 37:
                in_region = False
            elif g == 74:
                quadrant = "single"
                unsupported["단일 사분면 원호(G74)"] += 1
            elif g == 75:
                quadrant = "multi"
            elif g in (54, 55, 70, 71, 90, 91):
                if g == 70:
                    unit = "in"
                elif g == 71:
                    unit = "mm"
                elif g == 91:
                    unsupported["증분 좌표(G91)"] += 1
                    unreliable.add("coords")
            else:
                unsupported[f"G{g:02d}"] += 1
        m = re.search(r"D0*(\d+)$", blk)
        dcode = int(m.group(1)) if m else None
        if dcode is not None and dcode >= 10:
            ap = dcode
            if ap not in apertures:
                asks.append(f"정의되지 않은 조리개 D{ap} 를 골랐습니다.")
            continue
        vals = dict(re.findall(r"([XYIJ])([+-]?[\d.]+)", blk))
        if not vals and dcode is None:
            continue
        nx = coord(vals.get("X"))
        ny = coord(vals.get("Y"))
        if (nx is not None and math.isnan(nx)) or (ny is not None and math.isnan(ny)):
            unreliable.add("coords")
            nx = ny = None
        nx = x if nx is None else nx
        ny = y if ny is None else ny
        op = dcode if dcode is not None else 1
        if op == 2:
            x, y = nx, ny
            continue
        hx, hy = (0.0, 0.0) if in_region else half(ap)
        if ap is not None and apertures.get(ap, {}).get("shape") == "macro" and not in_region:
            unreliable.add("extent")
        if op == 3:
            box.add(nx, ny, hx, hy)
            flashes.append({"x": nx, "y": ny, "ap": ap})
            x, y = nx, ny
            continue
        if op == 1:
            if mode in ("G02", "G03"):
                arcs += 1
                ci, cj = coord(vals.get("I")) or 0.0, coord(vals.get("J")) or 0.0
                if quadrant == "single":
                    unreliable.add("extent")
                    box.add(x, y, hx, hy)
                    box.add(nx, ny, hx, hy)
                    draws.append({"kind": "line", "a": (x, y), "b": (nx, ny), "c": None, "cw": False, "ap": ap, "region": in_region, "approx": True})
                else:
                    cx, cy = x + ci, y + cj
                    arc_box(box, x, y, nx, ny, cx, cy, mode == "G02", hx, hy)
                    draws.append({"kind": "arc", "a": (x, y), "b": (nx, ny), "c": (cx, cy), "cw": mode == "G02", "ap": ap, "region": in_region})
            else:
                box.add(x, y, hx, hy)
                box.add(nx, ny, hx, hy)
                draws.append({"kind": "line", "a": (x, y), "b": (nx, ny), "c": None, "cw": False, "ap": ap, "region": in_region})
            x, y = nx, ny
    if fs is None:
        asks.append("좌표 형식(FS)이 없어 소수점 없는 좌표를 읽지 못합니다. 만든 도구의 내보내기 설정을 확인해 주세요.")
    if not unit:
        asks.append("단위(MO)가 없습니다. mm 인지 인치인지 확인해 주세요.")
        unreliable.add("coords")
    if not ended:
        unsupported["끝 표시(M02) 없음"] += 1
    func = _file_function(attrs)
    return {"unit": unit, "format": list(fs) if fs else None, "function": func, "apertures": {f"D{k}": v for k, v in sorted(apertures.items())},
            "counts": {"flash": len(flashes), "draw": sum(1 for d in draws if not d["region"]), "arc": arcs, "region": regions,
                       "aperture": len(apertures), "polarity_dark": polarity.get("D", 0), "polarity_clear": polarity.get("C", 0)},
            "extent": None if "coords" in unreliable else box.out(), "extent_reliable": not unreliable,
            "unsupported": dict(unsupported), "asks": asks, "_flashes": flashes, "_draws": draws, "_unreliable": sorted(unreliable)}


# ================================================================ 외곽 닫힘 · 점 판정
def _chain(draws: Sequence[Mapping[str, Any]]) -> tuple[bool, list[list[Mapping[str, Any]]]]:
    """선 · 원호를 끝점끼리 이어 닫힌 고리로 묶는다. 모두 닫히면 True."""
    left = [d for d in draws if not d["region"]]
    loops: list[list[Mapping[str, Any]]] = []
    closed = True

    def near(p: Sequence[float], q: Sequence[float]) -> bool:
        return math.hypot(p[0] - q[0], p[1] - q[1]) <= EPS_MM
    while left:
        loop = [left.pop(0)]
        start, end = loop[0]["a"], loop[0]["b"]
        grew = True
        while grew and not near(start, end):
            grew = False
            for k, d in enumerate(left):
                if near(d["a"], end):
                    loop.append(d)
                    end = d["b"]
                elif near(d["b"], end):
                    rev = {**d, "a": d["b"], "b": d["a"], "cw": not d["cw"]}
                    loop.append(rev)
                    end = rev["b"]
                else:
                    continue
                left.pop(k)
                grew = True
                break
        if not near(start, end):
            closed = False
        loops.append(loop)
    return closed and bool(loops), loops


def _arc_points(d: Mapping[str, Any], step_deg: float = 0.5) -> list[tuple[float, float]]:
    (sx, sy), (ex, ey), (cx, cy) = d["a"], d["b"], d["c"]
    r = math.hypot(sx - cx, sy - cy)
    a0, a1 = math.atan2(sy - cy, sx - cx), math.atan2(ey - cy, ex - cx)
    if d["cw"]:
        while a1 >= a0 - 1e-12:
            a1 -= 2 * math.pi
    else:
        while a1 <= a0 + 1e-12:
            a1 += 2 * math.pi
    k = max(2, int(abs(a1 - a0) / math.radians(step_deg)) + 1)
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / k), cy + r * math.sin(a0 + (a1 - a0) * i / k)) for i in range(k)]


def _seg_dist(p: Sequence[float], a: Sequence[float], b: Sequence[float]) -> float:
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def _arc_dist(p: Sequence[float], d: Mapping[str, Any]) -> float:
    """점과 원호 사이 정확한 거리."""
    (sx, sy), (ex, ey), (cx, cy) = d["a"], d["b"], d["c"]
    r = math.hypot(sx - cx, sy - cy)
    a0, a1 = math.atan2(sy - cy, sx - cx), math.atan2(ey - cy, ex - cx)
    if d["cw"]:
        a0, a1 = a1, a0
    if a1 <= a0 + 1e-12:
        a1 += 2 * math.pi
    t = math.atan2(p[1] - cy, p[0] - cx)
    while t < a0:
        t += 2 * math.pi
    if t <= a1:
        return abs(math.hypot(p[0] - cx, p[1] - cy) - r)
    return min(math.hypot(p[0] - sx, p[1] - sy), math.hypot(p[0] - ex, p[1] - ey))


def _sagitta(d: Mapping[str, Any], step_deg: float = 0.5) -> float:
    r = math.hypot(d["a"][0] - d["c"][0], d["a"][1] - d["c"][1])
    return r * (1 - math.cos(math.radians(step_deg) / 2))


class Outline:
    """닫힌 외곽 고리 하나(가장 큰 것)로 점의 안 · 밖과 가장자리 거리를 잰다. 거리는 선 · 원호 그대로, 안 · 밖은 0.5도 잘라 본다.
    잘라 본 오차(활꼴 높이)보다 가장자리에 가까운 점은 안 · 밖을 「경계」로 둔다."""

    def __init__(self, loop: Sequence[Mapping[str, Any]]):
        self.loop = loop
        pts: list[tuple[float, float]] = []
        self.err = 0.0
        for d in loop:
            if d["kind"] == "arc":
                pts.extend(_arc_points(d))
                self.err = max(self.err, _sagitta(d))
            else:
                pts.append(tuple(d["a"]))  # type: ignore[arg-type]
        self.poly = pts

    def edge(self, p: Sequence[float]) -> float:
        return min(_arc_dist(p, d) if d["kind"] == "arc" else _seg_dist(p, d["a"], d["b"]) for d in self.loop)

    def inside(self, p: Sequence[float]) -> Optional[bool]:
        if self.edge(p) <= self.err + EPS_MM:
            return None
        c, n = False, len(self.poly)
        for i in range(n):
            (x1, y1), (x2, y2) = self.poly[i], self.poly[(i + 1) % n]
            if (y1 > p[1]) != (y2 > p[1]) and p[0] < x1 + (p[1] - y1) * (x2 - x1) / (y2 - y1):
                c = not c
        return c

    def area(self) -> float:
        n = len(self.poly)
        return abs(sum(self.poly[i][0] * self.poly[(i + 1) % n][1] - self.poly[(i + 1) % n][0] * self.poly[i][1] for i in range(n))) / 2


# ================================================================ Excellon (일부)
def parse_excellon(text: str) -> dict[str, Any]:
    unsupported: Counter[str] = Counter()
    asks: list[str] = []
    unit, zeros, fmt, attrs = "", "", None, []
    tools: dict[int, float] = {}
    holes: list[dict[str, Any]] = []
    slots: list[dict[str, Any]] = []
    cur: Optional[int] = None
    x = y = None
    header, ended = False, False
    coords_ok = True

    def coord(s: Optional[str], last: Optional[float]) -> Optional[float]:
        nonlocal coords_ok
        if s is None:
            return last
        scale = IN if unit == "in" else 1.0
        if "." in s:
            return float(s) * scale
        if not fmt or zeros not in ("LZ", "TZ"):
            coords_ok = False
            return None
        ni, nd = fmt
        sign = -1.0 if s.startswith("-") else 1.0
        digits = s.lstrip("+-")
        if zeros == "LZ":       # 앞 0 을 남기고 뒤 0 을 뺀 꼴 → 오른쪽을 채운다
            digits = digits.ljust(ni + nd, "0")
        return sign * int(digits or "0") / 10 ** nd * scale

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(";"):
            body = line[1:].strip()
            if body.startswith("TF."):
                attrs.append(body[2:])
            m = re.match(r"FILE_FORMAT\s*=\s*(\d+):(\d+)", body)
            if m:
                fmt = (int(m.group(1)), int(m.group(2)))
            continue
        if line == "M48":
            header = True
            continue
        if header and line in ("%", "M95"):
            header = False
            continue
        if line in ("M30", "M00"):
            ended = True
            continue
        m = re.match(r"(METRIC|INCH)\s*(?:,\s*(LZ|TZ))?\s*(?:,\s*(0+)\.(0+))?", line)
        if m:
            unit = "mm" if m.group(1) == "METRIC" else "in"
            zeros = m.group(2) or zeros
            if m.group(3):
                fmt = (len(m.group(3)), len(m.group(4)))
            continue
        if line in ("M71", "M72"):
            unit = "mm" if line == "M71" else "in"
            continue
        if line.startswith(("FMAT", "ICI", "VER", "G90", "G05", "ATC", "OM48")):
            if line.startswith("ICI,ON") or line == "ICI":
                unsupported["증분 좌표(ICI)"] += 1
                coords_ok = False
            continue
        m = re.fullmatch(r"T0*(\d+)((?:[CFSBHZ][+-]?[\d.]+)*)", line)
        if m:
            t = int(m.group(1))
            d = re.search(r"C([\d.]+)", m.group(2) or "")
            if d:
                tools[t] = float(d.group(1)) * (IN if unit == "in" else 1.0)
            elif not header:
                cur = t if t != 0 else None
                if t and t not in tools:
                    asks.append(f"지름이 정의되지 않은 공구 T{t} 를 골랐습니다.")
            continue
        if re.match(r"G0?[01](?!\d)|M1[56]", line):
            unsupported["라우팅(G00 · G01 · M15 · M16)"] += 1
            continue
        if line.startswith("R") and re.match(r"R\d+", line):
            unsupported["반복 명령(R)"] += 1
            continue
        if re.match(r"M(25|01|02|08|97|98)", line):
            unsupported[f"패턴 · 문자 명령 {line[:3]}"] += 1
            continue
        if "G85" in line:
            a, b = line.split("G85", 1)
            pa, pb = dict(re.findall(r"([XY])([+-]?[\d.]+)", a)), dict(re.findall(r"([XY])([+-]?[\d.]+)", b))
            x1, y1 = coord(pa.get("X"), x), coord(pa.get("Y"), y)
            x2, y2 = coord(pb.get("X"), x1), coord(pb.get("Y"), y1)
            slots.append({"tool": cur, "a": (x1, y1), "b": (x2, y2)})
            x, y = x2, y2
            continue
        m = re.fullmatch(r"(?:X([+-]?[\d.]+))?(?:Y([+-]?[\d.]+))?", line)
        if m and (m.group(1) or m.group(2)):
            x, y = coord(m.group(1), x), coord(m.group(2), y)
            holes.append({"tool": cur, "x": x, "y": y})
            continue
        unsupported[f"읽지 않은 줄 {line[:6]}"] += 1
    if not unit:
        asks.append("단위(METRIC · INCH)가 없습니다. 확인해 주세요.")
        coords_ok = False
    if not coords_ok:
        asks.append("소수점 없는 좌표인데 0 생략(LZ · TZ)과 자릿수 선언이 없어 좌표를 읽지 않았습니다. 내보내기 설정(예: METRIC,LZ,000.000)을 확인해 주세요.")
    if not ended:
        unsupported["끝 표시(M30) 없음"] += 1
    per = Counter(h["tool"] for h in holes)
    per_slot = Counter(s["tool"] for s in slots)
    table = [{"tool": f"T{t}", "diameter_mm": _r(tools.get(t)), "holes": per.get(t, 0), "slots": per_slot.get(t, 0)}
             for t in sorted(set(tools) | set(per) | set(per_slot), key=lambda v: (v is None, v or 0)) if t is not None]
    box = Box()
    if coords_ok:
        for h in holes:
            r = (tools.get(h["tool"]) or 0.0) / 2
            box.add(h["x"], h["y"], r, r)
        for s in slots:
            r = (tools.get(s["tool"]) or 0.0) / 2
            box.add(*s["a"], r, r)
            box.add(*s["b"], r, r)
    func = _file_function(attrs)
    return {"unit": unit, "zeros": zeros, "format": list(fmt) if fmt else None, "function": func, "tools": table,
            "counts": {"holes": len(holes), "slots": len(slots), "tools": len(tools)}, "coords_ok": coords_ok,
            "extent": box.out() if coords_ok else None, "unsupported": dict(unsupported), "asks": asks,
            "_holes": holes if coords_ok else [], "_slots": slots if coords_ok else [], "_tools": tools}


# ================================================================ STL
def parse_stl(data: bytes) -> dict[str, Any]:
    tris: list[tuple[tuple[float, float, float], ...]] = []
    asks: list[str] = []
    fmt = "binary"
    if len(data) >= 84 and 84 + 50 * struct.unpack("<I", data[80:84])[0] == len(data) and b"facet" not in data[:400]:
        n = struct.unpack("<I", data[80:84])[0]
        for k in range(n):
            v = struct.unpack("<12f", data[84 + 50 * k: 84 + 50 * k + 48])
            tris.append(((v[3], v[4], v[5]), (v[6], v[7], v[8]), (v[9], v[10], v[11])))
    else:
        fmt = "ascii"
        vs = [tuple(float(t) for t in m) for m in re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)]
        if len(vs) % 3:
            asks.append("꼭짓점 수가 3의 배수가 아닙니다. 파일이 잘렸을 수 있습니다.")
        tris = [tuple(vs[i:i + 3]) for i in range(0, len(vs) - len(vs) % 3, 3)]  # type: ignore[misc]
    if not tris:
        return {"format": fmt, "counts": {"triangles": 0}, "closed": False, "asks": asks + ["삼각형이 없습니다."], "unsupported": {}}
    key = lambda p: (round(p[0], 6), round(p[1], 6), round(p[2], 6))  # noqa: E731
    edges: Counter[tuple[Any, Any]] = Counter()
    und: Counter[frozenset[Any]] = Counter()
    vol = 0.0
    xs, ys, zs = [], [], []
    for a, b, c in tris:
        ka, kb, kc = key(a), key(b), key(c)
        for p, q in ((ka, kb), (kb, kc), (kc, ka)):
            edges[(p, q)] += 1
            und[frozenset((p, q))] += 1
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        for p in (a, b, c):
            xs.append(p[0]), ys.append(p[1]), zs.append(p[2])
    closed = all(v == 2 for v in und.values())
    oriented = closed and all(edges.get((q, p), 0) == 1 for (p, q) in edges)
    return {"format": fmt, "counts": {"triangles": len(tris), "open_edges": sum(1 for v in und.values() if v == 1),
                                      "over_shared_edges": sum(1 for v in und.values() if v > 2)},
            "closed": closed, "oriented": oriented, "volume": _r(abs(vol), 3) if oriented else None,
            "extent": {"x": [_r(min(xs)), _r(max(xs))], "y": [_r(min(ys)), _r(max(ys))], "z": [_r(min(zs)), _r(max(zs))]},
            "unit": "", "asks": asks + ["STL 에는 단위가 없습니다. 만든 도구의 단위(mm · 인치)를 확인해 주세요."], "unsupported": {}}


# ================================================================ STEP 머리말
def parse_step(text: str) -> dict[str, Any]:
    m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", text)
    schema = m.group(1) if m else ""
    up = schema.upper()
    ap = ("AP242" if "AP242" in up or "MANAGED_MODEL_BASED" in up else "AP214" if "AUTOMOTIVE_DESIGN" in up else
          "AP203" if "CONFIG_CONTROL_DESIGN" in up or "AP203" in up else "")
    unit = ""
    if re.search(r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.", text):
        unit = "mm"
    elif re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", text, re.I):
        unit = "in"
    elif re.search(r"SI_UNIT\s*\(\s*\$\s*,\s*\.METRE\.", text):
        unit = "m"
    ents = Counter(e.upper() for e in re.findall(r"#\d+\s*=\s*([A-Za-z_]+)\s*\(", text))
    asks = [] if unit else ["길이 단위를 찾지 못했습니다."]
    if not ap:
        asks.append("STEP 규격(AP203 · AP214 · AP242)을 머리말에서 찾지 못했습니다.")
    return {"schema": schema[:80], "ap": ap, "unit": unit,
            "counts": {"entities": sum(ents.values()), "solids": ents.get("MANIFOLD_SOLID_BREP", 0) + ents.get("BREP_WITH_VOIDS", 0),
                       "faces": ents.get("ADVANCED_FACE", 0)},
            "geometry": "계산 불가: 형상은 승인된 CAD 해석 도구와 시험용 대상이 확인된 뒤 연결합니다(18.1).", "asks": asks, "unsupported": {}}


# ================================================================ 적층표
LAYER_KINDS = {"copper": "동박", "core": "코어", "prepreg": "프리프레그", "mask": "솔더마스크", "silk": "실크", "finish": "표면 처리"}


def clean_stackup(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, Mapping) or not raw.get("layers"):
        return None
    rows = []
    for i, r in enumerate(list(raw.get("layers") or [])[:40]):
        if not isinstance(r, Mapping):
            raise ValueError(f"적층표 {i + 1}줄을 읽지 못했습니다.")
        kind = str(r.get("kind") or "").strip()
        if kind not in LAYER_KINDS:
            raise ValueError(f"적층표 {i + 1}줄의 종류는 " + " · ".join(LAYER_KINDS.values()) + " 중 하나여야 합니다.")
        try:
            t = float(r.get("thickness_mm"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"적층표 {i + 1}줄의 두께가 숫자가 아닙니다.") from exc
        if not math.isfinite(t) or t < 0:
            raise ValueError(f"적층표 {i + 1}줄의 두께는 0 이상이어야 합니다.")
        rows.append({"name": " ".join(str(r.get("name") or "").split())[:40] or f"{i + 1}층", "kind": kind, "thickness_mm": t})
    total = raw.get("declared_mm")
    try:
        total = float(total) if total not in (None, "") else None
    except (TypeError, ValueError) as exc:
        raise ValueError("선언 두께가 숫자가 아닙니다.") from exc
    return {"layers": rows, "declared_mm": total, "declared_source": " ".join(str(raw.get("declared_source") or "").split())[:200],
            "source": " ".join(str(raw.get("source") or "").split())[:200]}


def check_stackup(st: Mapping[str, Any]) -> dict[str, Any]:
    total = sum(r["thickness_mm"] for r in st["layers"])
    copper = sum(1 for r in st["layers"] if r["kind"] == "copper")
    out: dict[str, Any] = {"sum_mm": _r(total, 4), "copper_layers": copper, "rows": len(st["layers"]), "source": st["source"]}
    if st["declared_mm"] is None:
        out.update(status="undetermined", detail=f"적층 합 {total:.3f} mm. 선언 두께가 없어 견주지 않았습니다.")
    elif not st["declared_source"]:
        out.update(status="undetermined", detail=f"적층 합 {total:.3f} mm. 선언 두께 {st['declared_mm']:.3f} mm 의 출처가 없어 판정하지 않았습니다.")
    else:
        diff = total - st["declared_mm"]
        out.update(diff_mm=_r(diff, 4), status="match" if abs(diff) <= EPS_MM else "mismatch",
                   detail=(f"적층 합 {total:.3f} mm 가 선언 두께와 같습니다({st['declared_source']})." if abs(diff) <= EPS_MM else
                           f"적층 합 {total:.3f} mm 가 선언 두께 {st['declared_mm']:.3f} mm 와 {diff:+.3f} mm 다릅니다({st['declared_source']})."))
    if not st["source"]:
        out["detail"] += " 적층표의 출처가 없습니다."
    return out


# ================================================================ 묶어 읽기 · 대조
def _pub(rep: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in rep.items() if not k.startswith("_")}


def clean_rules(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, Mapping) else {}
    v = raw.get("min_edge_mm")
    try:
        edge = float(v) if v not in (None, "") else None
    except (TypeError, ValueError) as exc:
        raise ValueError("구멍 가장자리 기준은 숫자여야 합니다.") from exc
    if edge is not None and (not math.isfinite(edge) or edge < 0):
        raise ValueError("구멍 가장자리 기준은 0 이상이어야 합니다.")
    return {"min_edge_mm": edge, "min_edge_source": " ".join(str(raw.get("min_edge_source") or "").split())[:200]}


def read(files: Sequence[Mapping[str, Any]], *, stackup: Any = None, rules: Any = None) -> dict[str, Any]:
    """여러 파일을 읽고 묶어 대조한다. 저장하지 않는다."""
    if not isinstance(files, (list, tuple)) or not files:
        raise ValueError("읽을 파일을 하나 이상 골라 주세요.")
    if len(files) > MAX_FILES:
        raise ValueError(f"한 번에 {MAX_FILES}개까지 읽습니다.")
    rules_ = clean_rules(rules)
    st = clean_stackup(stackup)
    out_files, gerbers, drills = [], [], []
    for f in files:
        name, data = _text_of(f)
        kind = sniff(data)
        base = {"name": name, "kind": kind, "kind_label": KIND_KO[kind], "bytes": len(data)}
        if kind == GERBER:
            rep = parse_gerber(data.decode("latin-1"))
            gerbers.append((name, rep))
        elif kind == EXCELLON:
            rep = parse_excellon(data.decode("latin-1"))
            drills.append((name, rep))
        elif kind == STL:
            rep = parse_stl(data)
        elif kind == STEP:
            rep = parse_step(data.decode("latin-1"))
        elif kind == DXF:
            rep = {"asks": [], "unsupported": {}, "note": "DXF 는 설계함의 평면 정합에서 읽습니다(단위 확인 · 지원하지 않는 개체 수 포함)."}
        else:
            rep = {"asks": ["형식을 알아보지 못했습니다. Gerber · Excellon · STL · STEP 만 읽습니다."], "unsupported": {}}
        out_files.append({**base, **_pub(rep)})
    checks = cross_check(gerbers, drills, st, rules_)
    return {"files": out_files, "checks": checks, "stackup": check_stackup(st) if st else None, "limits": LIMITS,
            "report": {"tool": TOOL, "rule_version": RULE_VERSION, "eps_mm": EPS_MM, "pad_eps_mm": PAD_EPS_MM, "rules": rules_,
                       "unchecked": ["동박 간격 · 선폭 규칙(DRC)", "제조 가능 판정(DFM)", "임피던스", "실물 보드"]},
            "summary": summary(out_files, checks)}


def cross_check(gerbers: Sequence[tuple[str, Mapping[str, Any]]], drills: Sequence[tuple[str, Mapping[str, Any]]],
                st: Optional[Mapping[str, Any]], rules: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    def add(kind: str, status: str, detail: str, **extra: Any) -> None:
        rows.append({"check": kind, "status": status, "detail": detail, **extra})
    profiles = [(n, g) for n, g in gerbers if g["function"].get("role") == "profile"]
    outline: Optional[Outline] = None
    if gerbers and not profiles:
        add("외곽", "undetermined", "외곽 층(TF.FileFunction,Profile)이 없어 보드 외곽 대조를 하지 않았습니다. 파일 이름으로 정하지 않습니다.")
    for n, g in profiles[:1]:
        if "coords" in g["_unreliable"]:
            add("외곽", "undetermined", f"{n}: 좌표를 확정하지 못해 외곽을 읽지 않았습니다.")
            continue
        closed, loops = _chain(g["_draws"])
        if not closed:
            add("외곽", "open", f"{n}: 외곽 선이 닫히지 않았습니다(고리 {len(loops)}개 중 열린 고리가 있음).")
            continue
        outer = max((Outline(lp) for lp in loops), key=lambda o: o.area())
        outline = outer
        bx = Box()
        for d in outer.loop:
            if d["kind"] == "arc":
                arc_box(bx, *d["a"], *d["b"], *d["c"], d["cw"])
            else:
                bx.add(*d["a"])
                bx.add(*d["b"])
        b = bx.out() or {}
        add("외곽", "closed", f"{n}: 닫힌 외곽 {len(loops)}개, 가장 큰 외곽 {b.get('w_mm'):.3f} × {b.get('h_mm'):.3f} mm(선 중심 기준).",
            board=b, loops=len(loops), area_mm2=_r(outer.area(), 3))
    # 드릴 ↔ 외곽
    holes = [(n, h, d["_tools"]) for n, d in drills for h in d["_holes"]]
    for n, d in drills:
        if not d["coords_ok"]:
            add("드릴 좌표", "undetermined", f"{n}: 좌표를 읽지 않아 위치 대조를 하지 않았습니다.")
    if outline is not None and holes:
        out_, near, edge_min, edge_at = [], [], math.inf, None
        limit = rules["min_edge_mm"] if rules["min_edge_source"] else None
        for n, h, tools in holes:
            p = (h["x"], h["y"])
            r = (tools.get(h["tool"]) or 0.0) / 2
            ins = outline.inside(p)
            e = outline.edge(p) - r
            if ins is False:
                out_.append(f"{n} T{h['tool']} ({h['x']:.3f}, {h['y']:.3f})")
                continue
            if ins is None:
                near.append(f"{n} T{h['tool']} ({h['x']:.3f}, {h['y']:.3f})")
            if e < edge_min:
                edge_min, edge_at = e, f"{n} T{h['tool']} ({h['x']:.3f}, {h['y']:.3f})"
        if out_:
            add("드릴 위치", "outside", f"외곽 밖 구멍 {len(out_)}개: " + ", ".join(out_[:5]), items=out_[:20])
        else:
            add("드릴 위치", "inside", f"구멍 {len(holes)}개가 모두 외곽 안에 있습니다." + (f" 가장자리 근처 {len(near)}개는 안 · 밖을 보류했습니다." if near else ""))
        if edge_at is not None:
            detail = f"구멍 가장자리와 외곽 사이 최소 {edge_min:.3f} mm({edge_at})."
            if limit is None:
                add("구멍 가장자리", "undetermined", detail + (" 기준의 출처가 없어 견주지 않았습니다." if rules["min_edge_mm"] is not None else " 기준이 없어 견주지 않았습니다."),
                    min_edge_mm=_r(edge_min))
            elif edge_min < limit - EPS_MM:
                add("구멍 가장자리", "short", detail + f" 기준 {limit:.3f} mm({rules['min_edge_source']})보다 {limit - edge_min:.3f} mm 짧습니다.", min_edge_mm=_r(edge_min))
            else:
                add("구멍 가장자리", "ok", detail + f" 기준 {limit:.3f} mm({rules['min_edge_source']}) 이상입니다.", min_edge_mm=_r(edge_min))
    # 도금 구멍 ↔ 동박 패드
    coppers = [(n, g) for n, g in gerbers if g["function"].get("role") == "copper" and "coords" not in g["_unreliable"]]
    plated = [(n, h) for n, d in drills if d["function"].get("role") == "plated" for h in d["_holes"]]
    if plated and coppers:
        for n, g in coppers:
            pads = g["_flashes"]
            if not pads:
                add("도금 구멍 · 패드", "undetermined", f"{n}: 찍은 패드(플래시)가 없는 층이라(면 층일 수 있음) 패드 대조를 하지 않았습니다.", layer=n)
                continue
            miss = [h for _, h in plated if not any(math.hypot(h["x"] - f["x"], h["y"] - f["y"]) <= PAD_EPS_MM for f in pads)]
            if miss:
                m0 = miss[0]
                best = min((math.hypot(m0["x"] - f["x"], m0["y"] - f["y"]) for f in pads), default=None)
                add("도금 구멍 · 패드", "offset", f"{n}: 도금 구멍 {len(plated)}개 중 {len(miss)}개가 패드 중심에서 {PAD_EPS_MM} mm 밖입니다"
                    + (f"(첫 구멍 ({m0['x']:.3f}, {m0['y']:.3f}) 가장 가까운 패드까지 {best:.3f} mm)." if best is not None else "(패드 없음)."),
                    layer=n, missing=len(miss))
            else:
                add("도금 구멍 · 패드", "aligned", f"{n}: 도금 구멍 {len(plated)}개가 모두 패드 중심 {PAD_EPS_MM} mm 안에 있습니다.", layer=n)
    elif plated and gerbers:
        add("도금 구멍 · 패드", "undetermined", "동박 층(TF.FileFunction,Copper)을 찾지 못해 패드 대조를 하지 않았습니다.")
    # 층 수
    layer_nums = sorted({g["function"]["layer"] for _, g in gerbers if g["function"].get("layer")})
    spans = [d["function"]["span"] for _, d in drills if d["function"].get("span")]
    if st:
        cu = sum(1 for r in st["layers"] if r["kind"] == "copper")
        if layer_nums:
            ok = layer_nums == list(range(1, cu + 1))
            add("동박 층 수", "match" if ok else "mismatch", f"적층표 동박 {cu}층, 동박 Gerber 층 {', '.join(f'L{k}' for k in layer_nums)}."
                + ("" if ok else " 층 번호가 적층표와 맞지 않습니다."))
        for sp in spans:
            add("드릴 층 범위", "match" if sp[0] >= 1 and sp[1] <= cu else "mismatch",
                f"드릴 층 범위 {sp[0]}–{sp[1]}, 적층표 동박 {cu}층." + ("" if sp[0] >= 1 and sp[1] <= cu else " 범위가 적층을 넘습니다."))
    return rows


def summary(files: Sequence[Mapping[str, Any]], checks: Sequence[Mapping[str, Any]]) -> str:
    kinds = Counter(f["kind_label"] for f in files)
    asks = sum(len(f.get("asks") or []) for f in files)
    bad = sum(1 for c in checks if c["status"] in ("open", "outside", "short", "offset", "mismatch"))
    head = f"파일 {len(files)}개(" + " · ".join(f"{k} {v}" for k, v in kinds.items()) + ")"
    tail = f", 확인할 점 {asks}건" if asks else ""
    return head + tail + (f", 대조에서 볼 곳 {bad}건." if bad else ".") + " 읽은 명령만 해석했고 DRC · 제조 가능 판정은 하지 않았습니다."


def formats() -> dict[str, Any]:
    return {"tool": TOOL, "rule_version": RULE_VERSION, "limits": LIMITS}


def _iter_holes(rep: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:  # 시험에서 쓴다
    return rep.get("_holes") or []
