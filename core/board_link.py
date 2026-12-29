"""Engine 4.15.0: 회로 · 부품 연결표 (통합 실행계획안 04장 5 · 6절 H2 · H3, 13장 4절, HW-02, ADR 067).

부품표 · 네트리스트 · 부품 좌표 파일을 읽어 참조번호(R3, J2)마다 한 줄로 합치고, 과제 기준판(ADR 064)의 작업안에 넣을 항목을 만든다.

- 읽기만 한다. 승인한 기준판과 이미 쓰는 부품표는 바꾸지 않고, 사람이 미리보기를 보고 「작업안에 반영」을 눌러야 작업안에 들어간다.
- 파일에 없는 값은 채우지 않는다. 비슷한 이름의 부품에서 정격 · 높이를 옮겨 오지 않고, 단위가 적히지 않은 길이는 사람이 단위를 고르기 전까지 쓰지 않는다.
- 같은 칸이 파일마다 다르면(부품표와 네트리스트의 풋프린트 등) 어느 쪽도 고르지 않고 「서로 다름」으로 보인다.
- 연결(어느 부품의 몇 번 핀이 어느 네트에 붙는지)에서 「무엇이 바뀌면 다시 확인할지」의 후보를 만든다. 후보는 사람이 확인해야 효력이 있다.
"""
from __future__ import annotations

import csv
import io
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from .design_ir import semantic_hash

FORMAT_KO = {"bom": "부품표", "netlist": "네트리스트", "placement": "부품 좌표"}
READS = ("부품표: 열 이름이 있는 CSV · XLSX(KiCad · Altium · 엔진이 만든 board_bom.csv 포함). "
         "네트리스트: KiCad 네트리스트(.net, KiCad 5~8), 네트 · 참조번호 · 핀 열이 있는 CSV. "
         "부품 좌표: KiCad 좌표 파일(.pos 글자 · CSV), 참조번호 · X · Y 열이 있는 CSV(Altium Pick and Place 포함).")
NOT_READ = ("KiCad 회로도 · 기판 원본(.kicad_sch · .kicad_pcb), Altium · OrCAD · Eagle 원본, 회로도 PDF, 거버 · ODB++ · IPC-356, "
            "3D 모델. 이 파일들은 입력자료로 보관만 되고 연결표에는 쓰이지 않는다.")
MAX_BYTES = 25 * 1024 * 1024
MARK = "회로 자료 읽기"  # 이 표시로 시작하는 근거를 가진 항목만 다음 읽기에서 빼거나 고친다
POWER = re.compile(r"^(/)?([AD]?GND\w*|VSS\w*|VDD\w*|VCC\w*|VBAT\w*|VBUS\w*|VIN\w*|[+-]\d[\w.]*|PGND\w*|EARTH\w*)$", re.I)
UNCONNECTED = re.compile(r"^(unconnected|no_connect|nc$)", re.I)
INCH_MM = Decimal("25.4")

# 열 이름 → 칸. 소문자로 바꾸고 글자와 숫자만 남겨 비교한다(「Mfr. Part #」 → 「mfrpart」)
ALIASES: dict[str, tuple[str, ...]] = {
    "ref": ("ref", "refs", "reference", "references", "refdes", "designator", "designators", "partreference", "참조", "참조번호", "부품기호"),
    "value": ("value", "val", "comment", "값"),
    "footprint": ("footprint", "package", "pcbfootprint", "footprintname", "풋프린트", "패키지"),
    "mpn": ("mpn", "manufacturerpartnumber", "mfrpartnumber", "mfrpart", "mfrpn", "manufacturerpart", "partnumber", "품번", "제조사품번", "제조품번"),
    "manufacturer": ("manufacturer", "mfr", "mfg", "manufacturername", "제조사"),
    "qty": ("qty", "quantity", "수량"),
    "dnp": ("dnp", "dnf", "nostuff", "donotpopulate", "미실장"),
    "rating": ("rating", "ratings", "정격"),
    "height_mm": ("height", "heightmm", "componentheight", "높이"),
    "unit_price": ("unitprice", "price", "단가"),
    "supplier": ("supplier", "vendor", "distributor", "공급처", "공급사", "거래처"),
    "x_mm": ("posx", "x", "midx", "centerx", "centrex", "locationx", "refx", "중심x", "x좌표"),
    "y_mm": ("posy", "y", "midy", "centery", "centrey", "locationy", "refy", "중심y", "y좌표"),
    "rotation_deg": ("rot", "rotation", "angle", "회전"),
    "side": ("side", "layer", "tb", "면", "부품면"),
    "net": ("net", "netname", "signal", "네트", "신호"),
    "pin": ("pin", "pinnumber", "pinno", "pad", "핀", "핀번호"),
    "pin_name": ("pinname", "pinfunction", "핀이름", "핀기능"),
}
LENGTHS = ("x_mm", "y_mm", "height_mm")
PART_FIELDS = ("mpn", "manufacturer", "value", "rating", "footprint", "x_mm", "y_mm", "rotation_deg", "side", "height_mm",
               "unit_price", "supplier", "dnp", "nets")


class ReadError(ValueError):
    """이 파일은 연결표에 쓰지 못한다. 까닭을 사람이 읽는 말로 담는다."""


def _norm(text: Any) -> str:
    return re.sub(r"[^0-9a-z가-힣]+", "", str(text or "").lower())


_ALIAS = {_norm(a): f for f, names in ALIASES.items() for a in names}


def _header_unit(raw: str) -> str:
    """열 이름에 붙은 단위: 「Center-X(mm)」 → mm, 「Height (mil)」 → mil."""
    m = re.search(r"\(\s*(mm|mil|mils|in|inch|inches)\s*\)", raw or "", re.I)
    return {"mils": "mil", "in": "inch", "inches": "inch"}.get(m.group(1).lower(), m.group(1).lower()) if m else ""


def _field_of(raw: str) -> str:
    base = re.sub(r"\(.*?\)", "", raw or "")
    return _ALIAS.get(_norm(base), "")


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ReadError("글자 인코딩을 읽지 못했습니다. UTF-8 이나 CP949 로 저장해 주세요.")


def ref_list(text: str) -> list[str]:
    """「R1, R2」 「R1-R4」 「C1 C2」 → 참조번호 목록. 범위는 같은 머리글자일 때만 푼다."""
    out: list[str] = []
    for tok in re.split(r"[,;\s]+", (text or "").strip()):
        m = re.fullmatch(r"([A-Za-z_]+)(\d+)[-~]\1?(\d+)", tok)
        if m and 0 < int(m.group(3)) - int(m.group(2)) < 200:
            out += [f"{m.group(1)}{n}" for n in range(int(m.group(2)), int(m.group(3)) + 1)]
        elif tok:
            out.append(tok)
    return out


def length_mm(text: str, unit: str) -> tuple[Optional[str], str]:
    """(mm 값, 단위 출처). 값에 붙은 단위가 먼저이고, 없으면 열 · 파일의 단위. 단위를 모르면 (None, '')."""
    t = (text or "").strip().replace(",", "")
    if not t:
        return None, ""
    m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*(mm|mil|mils|in|inch|\")?", t, re.I)
    if not m:
        raise ValueError(t)
    u = {"mils": "mil", "in": "inch", '"': "inch"}.get((m.group(2) or "").lower(), (m.group(2) or "").lower()) or unit
    if not u:
        return None, ""
    d = Decimal(m.group(1)) * {"mm": Decimal(1), "mil": INCH_MM / 1000, "inch": INCH_MM}[u]
    return _num(d.quantize(Decimal("0.0001"))), u


def _num(d: Decimal) -> str:
    return format(d.normalize(), "f") if d else "0"


def price_won(text: str) -> Optional[str]:
    """원화 단가만 받는다. 「$0.12」 「USD」처럼 다른 돈이면 None(넣지 않음)."""
    t = (text or "").strip()
    if not t:
        return ""
    if re.search(r"[$€¥£]|usd|eur|jpy|cny|rmb", t, re.I):
        return None
    t = re.sub(r"[₩원\s,]|krw", "", t, flags=re.I)
    try:
        return _num(Decimal(t))
    except InvalidOperation:
        return None


def side_ko(text: str) -> str:
    t = _norm(text)
    if t in ("top", "t", "front", "fcu", "toplayer", "윗면", "상면", "앞면"):
        return "윗면"
    if t in ("bottom", "bot", "b", "back", "bcu", "bottomlayer", "아랫면", "하면", "뒷면"):
        return "아랫면"
    return ""


def _truthy(text: str) -> bool:
    return _norm(text) in ("yes", "y", "1", "true", "dnp", "dnf", "x", "o", "nostuff", "미실장", "예")


def _short_footprint(fp: str) -> str:
    """「Resistor_SMD:R_0603_1608Metric」 → 「R_0603_1608Metric」 (좌표 파일의 Package 와 견주려고)."""
    return (fp or "").split(":")[-1].strip()


# ================================================================ 표 읽기 (CSV · XLSX)
def _rows(name: str, data: bytes) -> list[list[str]]:
    if data[:2] == b"PK":
        try:
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            ws = wb.worksheets[0]
            return [["" if v is None else str(v).strip() for v in row] for row in ws.iter_rows(values_only=True)][:20000]
        except Exception as exc:  # noqa: BLE001 — 깨진 엑셀은 읽지 못한 파일로 돌려준다
            raise ReadError("엑셀 파일을 열지 못했습니다.") from exc
    text = decode(data)
    lines = text.splitlines()
    sample = "\n".join(lines[:30])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)][:20000]


def _header(rows: list[list[str]]) -> tuple[int, dict[str, int], dict[str, str]]:
    """앞 15줄에서 아는 열 이름이 둘 이상인 첫 줄. (줄 번호, 칸 → 열 위치, 칸 → 원래 열 이름)."""
    for i, row in enumerate(rows[:15]):
        cols: dict[str, int] = {}
        raw: dict[str, str] = {}
        for j, cell in enumerate(row):
            f = _field_of(cell)
            if f and f not in cols:
                cols[f], raw[f] = j, cell
        if "ref" in cols and len(cols) >= 2:
            return i, cols, raw
    raise ReadError("참조번호 열(Reference · Designator · Ref)을 찾지 못했습니다.")


def sniff(name: str, data: bytes) -> str:
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    if head.startswith(b"(export"):
        return "netlist"
    text = head.decode("utf-8", "replace")
    if "### Footprint positions" in text or re.search(r"^## Unit\s*=", text, re.M):
        return "placement"
    if head.startswith((b"(kicad_sch", b"(kicad_pcb")):
        raise ReadError("KiCad 원본 파일은 아직 읽지 않습니다. KiCad 에서 네트리스트(.net)와 좌표 파일(.pos)을 내보내 올려 주세요.")
    if head.startswith(b"%PDF"):
        raise ReadError("PDF 회로도는 연결표에 쓰지 못합니다. 부품표 · 네트리스트를 올려 주세요.")
    rows = _rows(name, data)
    _i, cols, _raw = _header(rows)
    if "x_mm" in cols and "y_mm" in cols:
        return "placement"
    if "net" in cols and "pin" in cols:
        return "netlist"
    return "bom"


# ================================================================ 부품표
def read_bom(name: str, data: bytes, fallback: str = "") -> dict[str, Any]:
    rows = _rows(name, data)
    at, cols, raw = _header(rows)
    units = {f: _header_unit(raw[f]) for f in LENGTHS if f in cols}
    parts: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    no_unit = 0
    chosen = False
    other_money = 0
    for n, row in enumerate(rows[at + 1:], start=at + 2):
        cell = {f: (row[j] if j < len(row) else "").strip() for f, j in cols.items()}
        refs = ref_list(cell.get("ref", ""))
        if not refs:
            continue
        vals: dict[str, str] = {}
        for f in ("value", "footprint", "mpn", "manufacturer", "rating", "supplier"):
            if cell.get(f):
                vals[f] = " ".join(cell[f].split())
        if "dnp" in cols:
            vals["dnp"] = "미실장" if _truthy(cell.get("dnp", "")) else ""
        if "height_mm" in cols:
            try:
                mm, used = length_mm(cell.get("height_mm", ""), units["height_mm"] or fallback)
                chosen |= used == fallback and not units["height_mm"] and bool(mm)
            except ValueError:
                problems.append(f"{n}행 높이 「{cell['height_mm']}」을 숫자로 읽지 못했습니다.")
                mm = None
            if mm is None and cell.get("height_mm"):
                no_unit += 1
            if mm is not None:
                vals["height_mm"] = mm
        if "unit_price" in cols:
            won = price_won(cell.get("unit_price", ""))
            if won is None:
                other_money += 1
            elif won:
                vals["unit_price"] = won
        if "qty" in cols and cell.get("qty") and not vals.get("dnp"):
            try:
                if Decimal(cell["qty"]) != len(refs):
                    problems.append(f"{n}행 수량 {cell['qty']}과 참조번호 {len(refs)}개가 다릅니다.")
            except InvalidOperation:
                pass
        for r in refs:
            if r in parts:
                problems.append(f"참조번호 {r}가 여러 행에 있습니다. {n}행은 쓰지 않았습니다.")
                continue
            parts[r] = {**vals, "_row": str(n)}
    if no_unit:
        problems.append(f"높이 {no_unit}개에 단위가 없어 넣지 않았습니다. 열 이름에 「(mm)」을 붙이거나 단위를 골라 주세요.")
    if other_money:
        problems.append(f"원화가 아닌 단가 {other_money}개는 넣지 않았습니다.")
    covered = {f for f in ("value", "footprint", "mpn", "manufacturer", "rating", "supplier", "dnp", "height_mm", "unit_price") if f in cols}
    return {"format": "bom", "parts": parts, "covered": sorted(covered), "columns": {f: raw[f] for f in cols}, "problems": problems,
            "unit_missing": bool(no_unit), "unit_chosen": fallback if chosen else "", "units": units}


# ================================================================ 네트리스트
def _sexpr(text: str) -> list[Any]:
    """KiCad S-식을 중첩 목록으로. 따옴표 안의 괄호와 \\" 를 지킨다."""
    tokens = re.finditer(r'\(|\)|"((?:[^"\\]|\\.)*)"|[^\s()"]+', text)
    stack: list[list[Any]] = [[]]
    for t in tokens:
        s = t.group(0)
        if s == "(":
            stack.append([])
        elif s == ")":
            if len(stack) == 1:
                raise ReadError("네트리스트의 괄호가 맞지 않습니다.")
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(t.group(1).replace('\\"', '"').replace("\\\\", "\\") if s.startswith('"') else s)
    if len(stack) != 1 or not stack[0]:
        raise ReadError("네트리스트의 괄호가 맞지 않습니다.")
    return stack[0][0]


def _kids(node: list[Any], tag: str) -> list[list[Any]]:
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == tag]


def _val(node: list[Any], tag: str) -> str:
    k = _kids(node, tag)
    return str(k[0][1]) if k and len(k[0]) > 1 and isinstance(k[0][1], str) else ""


def read_netlist(name: str, data: bytes) -> dict[str, Any]:
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    if not head.startswith(b"(export"):
        return _netlist_csv(name, data)
    tree = _sexpr(decode(data))
    parts: dict[str, dict[str, str]] = {}
    pins: dict[str, dict[str, tuple[str, str]]] = {}
    problems: list[str] = []
    for comps in _kids(tree, "components"):
        for c in _kids(comps, "comp"):
            ref = _val(c, "ref")
            if not ref:
                continue
            vals = {k: v for k, v in (("value", _val(c, "value")), ("footprint", _val(c, "footprint"))) if v and v != "~"}
            props: list[tuple[str, str]] = []
            for fields in _kids(c, "fields"):  # KiCad 6
                props += [(_val(f, "name"), str(f[-1])) for f in _kids(fields, "field") if isinstance(f[-1], str)]
            props += [(_val(p, "name"), _val(p, "value")) for p in _kids(c, "property")]  # KiCad 7 · 8
            for pname, pval in props:
                f = _field_of(pname)
                if f in ("mpn", "manufacturer", "rating", "supplier") and pval and pval != "~":
                    vals.setdefault(f, " ".join(pval.split()))
                elif f == "dnp" and pval:
                    vals["dnp"] = "미실장" if _truthy(pval) or pval == "" else ""
            if _kids(c, "property") and any(_val(p, "name").lower() in ("dnp", "exclude_from_board") for p in _kids(c, "property")):
                vals["dnp"] = "미실장"
            parts[ref] = vals
    for nets in _kids(tree, "nets"):
        for net in _kids(nets, "net"):
            nname = _val(net, "name") or f"net-{_val(net, 'code')}"
            for node in _kids(net, "node"):
                ref, pin = _val(node, "ref"), _val(node, "pin")
                if ref and pin:
                    pins.setdefault(ref, {})[pin] = (nname, _val(node, "pinfunction"))
    if not parts and not pins:
        raise ReadError("네트리스트에서 부품과 네트를 찾지 못했습니다.")
    covered = sorted({f for v in parts.values() for f in v})
    return {"format": "netlist", "parts": parts, "pins": pins, "covered": covered, "columns": {}, "problems": problems, "tool": "KiCad"}


def _netlist_csv(name: str, data: bytes) -> dict[str, Any]:
    rows = _rows(name, data)
    at, cols, raw = _header(rows)
    if "net" not in cols or "pin" not in cols:
        raise ReadError("네트 · 참조번호 · 핀 열을 모두 찾지 못했습니다.")
    pins: dict[str, dict[str, tuple[str, str]]] = {}
    for row in rows[at + 1:]:
        cell = {f: (row[j] if j < len(row) else "").strip() for f, j in cols.items()}
        if cell.get("ref") and cell.get("pin") and cell.get("net"):
            pins.setdefault(cell["ref"], {})[cell["pin"]] = (cell["net"], cell.get("pin_name", ""))
    if not pins:
        raise ReadError("네트 연결을 한 줄도 읽지 못했습니다.")
    return {"format": "netlist", "parts": {r: {} for r in pins}, "pins": pins, "covered": [], "columns": {f: raw[f] for f in cols},
            "problems": [], "tool": "CSV"}


# ================================================================ 부품 좌표
def read_placement(name: str, data: bytes, fallback: str = "") -> dict[str, Any]:
    text = decode(data)
    if "### Footprint positions" in text or re.search(r"^## Unit\s*=", text, re.M):
        return _kicad_pos(text, fallback)
    rows = _rows(name, data)
    at, cols, raw = _header(rows)
    if "x_mm" not in cols or "y_mm" not in cols:
        raise ReadError("X · Y 좌표 열을 찾지 못했습니다.")
    unit = _header_unit(raw["x_mm"]) or _header_unit(raw["y_mm"])
    # Altium 은 머리말에 「Units used in this file: mm」 같은 줄을 둔다
    m = re.search(r"units?\s*(?:used)?[^\n:=]*[:=]\s*(mm|mil|mils|inch|inches)\b", "\n".join(",".join(r) for r in rows[:at]), re.I)
    if m and not unit:
        unit = {"mils": "mil", "inches": "inch"}.get(m.group(1).lower(), m.group(1).lower())
    return _place_rows(rows[at + 1:], cols, unit, raw, fallback)


def _kicad_pos(text: str, fallback: str = "") -> dict[str, Any]:
    m = re.search(r"^##\s*Unit\s*=\s*(mm|inches|inch)", text, re.M | re.I)
    unit = "mm" if m and m.group(1).lower() == "mm" else "inch" if m else ""
    hdr = next((ln for ln in text.splitlines() if re.match(r"^#\s*Ref\b", ln)), "# Ref Val Package PosX PosY Rot Side")
    names = hdr.lstrip("#").split()
    cols = {f: j for j, n in enumerate(names) if (f := _field_of(n))}
    cols.setdefault("ref", 0)
    rows = [ln.split() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    return _place_rows(rows, cols, unit, {f: names[j] for f, j in cols.items() if j < len(names)}, fallback)


def _place_rows(rows: Iterable[list[str]], cols: Mapping[str, int], unit: str, raw: Mapping[str, str], fallback: str = "") -> dict[str, Any]:
    parts: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    no_unit = 0
    chosen = False
    for row in rows:
        cell = {f: (row[j] if j < len(row) else "").strip().strip('"') for f, j in cols.items()}
        ref = cell.get("ref", "")
        if not ref:
            continue
        vals: dict[str, str] = {}
        for f in ("x_mm", "y_mm"):
            try:
                mm, used = length_mm(cell.get(f, ""), unit or fallback)
                chosen |= bool(mm) and not unit and used == fallback
            except ValueError:
                problems.append(f"{ref} 좌표 「{cell.get(f)}」을 숫자로 읽지 못했습니다.")
                continue
            if mm is None:
                no_unit += 1
            else:
                vals[f] = mm
        if cell.get("rotation_deg"):
            try:
                vals["rotation_deg"] = _num(Decimal(cell["rotation_deg"].replace(",", "")))
            except InvalidOperation:
                problems.append(f"{ref} 회전 「{cell['rotation_deg']}」을 숫자로 읽지 못했습니다.")
        if cell.get("side"):
            vals["side"] = side_ko(cell["side"]) or cell["side"][:20]
        if cell.get("footprint"):
            vals["_package"] = cell["footprint"]
        if ref in parts:
            problems.append(f"참조번호 {ref}의 좌표가 두 번 있습니다. 처음 줄만 썼습니다.")
            continue
        parts[ref] = vals
    if no_unit:
        problems.append("좌표에 단위가 없어 넣지 않았습니다. 단위를 골라 주세요.")
    covered = sorted({"x_mm", "y_mm"} | ({"rotation_deg"} if "rotation_deg" in cols else set()) | ({"side"} if "side" in cols else set()))
    return {"format": "placement", "parts": parts, "covered": covered, "columns": dict(raw), "problems": problems,
            "unit_missing": bool(no_unit), "unit_chosen": fallback if chosen else "", "units": {"x_mm": unit or "", "y_mm": unit or ""}}


def read_file(name: str, data: bytes, unit: str = "") -> dict[str, Any]:
    """파일 하나. unit: 단위가 적히지 않은 길이에 사람이 고른 단위(mm · inch). 없으면 그런 값은 쓰지 않는다."""
    if not data:
        raise ReadError("빈 파일입니다.")
    if len(data) > MAX_BYTES:
        raise ReadError("25MB 를 넘는 파일은 읽지 않습니다.")
    kind = sniff(name, data)
    unit = unit if unit in ("mm", "inch") else ""
    if kind == "netlist":
        return read_netlist(name, data)
    return (read_bom if kind == "bom" else read_placement)(name, data, unit)


# ================================================================ 합치기
def merge(files: list[dict[str, Any]]) -> dict[str, Any]:
    """파일 여러 개를 참조번호로 합친다. 같은 칸이 파일마다 다르면 그 칸은 비우고 「서로 다름」에 적는다."""
    parts: dict[str, dict[str, str]] = {}
    origin: dict[str, dict[str, str]] = {}
    pins: dict[str, dict[str, tuple[str, str]]] = {}
    clash: list[str] = []
    covered: set[str] = set()
    problems: list[str] = []
    order = {"bom": 0, "netlist": 1, "placement": 2}
    for f in sorted(files, key=lambda x: order[x["format"]]):
        covered |= set(f["covered"])
        problems += [f"{f['name']}: {p}" for p in f["problems"]]
        for ref, vals in f["parts"].items():
            have, src = parts.setdefault(ref, {}), origin.setdefault(ref, {})
            for k, v in vals.items():
                if k.startswith("_"):
                    continue
                if k in have and have[k] and v and have[k] != v and k != "dnp":
                    if not (k == "footprint" and _short_footprint(have[k]) == _short_footprint(v)):
                        clash.append(f"{ref} {FIELD_KO.get(k, k)}: {src[k]} 「{have[k]}」, {f['name']} 「{v}」")
                        have[k] = ""
                    continue
                if v or k not in have:
                    have[k], src[k] = v, f["name"]
            pkg = vals.get("_package")
            if pkg and have.get("footprint") and _short_footprint(have["footprint"]) != _short_footprint(pkg):
                clash.append(f"{ref} 풋프린트: {src.get('footprint', '')} 「{have['footprint']}」, {f['name']} 「{pkg}」")
                have["footprint"] = ""
        for ref, pmap in (f.get("pins") or {}).items():
            pins.setdefault(ref, {}).update(pmap)
    if any(f["format"] == "netlist" for f in files):
        covered.add("nets")
        for ref in parts:
            parts[ref]["nets"] = nets_text(pins.get(ref, {}))
    has = {f["format"] for f in files}
    refs = {fmt: {r for f in files if f["format"] == fmt for r in f["parts"]} for fmt in has}
    if "bom" in has and "netlist" in has:
        if (gone := sorted(refs["bom"] - refs["netlist"], key=_natural)):
            problems.append(f"부품표에는 있고 네트리스트에 없는 부품 {len(gone)}개: {', '.join(gone[:8])}")
        if (gone := sorted(refs["netlist"] - refs["bom"], key=_natural)):
            problems.append(f"네트리스트에는 있고 부품표에 없는 부품 {len(gone)}개: {', '.join(gone[:8])}")
    if "placement" in has and (has & {"bom", "netlist"}):
        known = set().union(*(refs[x] for x in has & {"bom", "netlist"}))
        if (gone := sorted(refs["placement"] - known, key=_natural)):
            problems.append(f"좌표 파일에만 있는 부품 {len(gone)}개: {', '.join(gone[:8])}")
    return {"parts": dict(sorted(parts.items(), key=lambda x: _natural(x[0]))), "pins": pins, "covered": sorted(covered),
            "clash": clash, "problems": problems, "formats": sorted(has, key=order.get)}


FIELD_KO = {"mpn": "품번", "manufacturer": "제조사", "value": "값", "rating": "정격", "footprint": "풋프린트", "x_mm": "X 좌표",
            "y_mm": "Y 좌표", "rotation_deg": "회전", "side": "부품면", "height_mm": "높이", "unit_price": "단가", "supplier": "공급처",
            "dnp": "미실장", "nets": "핀 연결"}


def _natural(text: str) -> tuple[Any, ...]:
    return tuple(int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text or ""))


def net_label(name: str) -> str:
    """KiCad 의 「/LED_EN」 같은 계층 표시를 덜어 낸 이름. 연결하지 않은 핀은 「미연결」."""
    if UNCONNECTED.match(name or ""):
        return "미연결"
    return (name or "").lstrip("/") or name


def nets_text(pmap: Mapping[str, tuple[str, str]]) -> str:
    """「1 GND · 2 LED_EN」. 핀 순서나 연결이 바뀌면 글이 달라져 「핀 · 극성」 변경으로 잡힌다."""
    return " · ".join(f"{p} {net_label(n)}" for p, (n, _f) in sorted(pmap.items(), key=lambda x: _natural(x[0])))


def parse_nets(text: str) -> dict[str, str]:
    out = {}
    for part in (text or "").split(" · "):
        pin, _, net = part.strip().partition(" ")
        if pin and net:
            out[pin] = net
    return out


def is_power(net: str) -> bool:
    return bool(POWER.match(net_label(net)))


# ================================================================ MCU 와 신호
def mcu_catalog_parts() -> set[str]:
    out: set[str] = set()
    for p in Path(__file__).with_name("mcu_catalog").glob("*.json"):
        try:
            out |= {k.upper() for k in (json.loads(p.read_text(encoding="utf-8")).get("parts") or {})}
        except (OSError, ValueError):
            continue
    return out


def mcu_candidates(table: Mapping[str, Any]) -> list[dict[str, Any]]:
    """MCU 후보. 사내 MCU 목록에 있는 품번은 「품번이 MCU 목록에 있음」, 나머지는 연결된 핀 수로 줄 세운 후보다."""
    known = mcu_catalog_parts()
    out = []
    for ref, pm in table["pins"].items():
        used = [p for p, (n, _f) in pm.items() if not UNCONNECTED.match(n)]
        mpn = table["parts"].get(ref, {}).get("mpn", "")
        if len(used) >= 8 or mpn.upper() in known:
            out.append({"ref": ref, "mpn": mpn, "pins": len(used), "known": mpn.upper() in known})
    return sorted(out, key=lambda c: (not c["known"], -c["pins"], _natural(c["ref"])))


def pin_counts(table: Mapping[str, Any]) -> list[dict[str, Any]]:
    """MCU 를 고를 때 보이는 부품: 연결된 핀이 많은 것부터."""
    rows = [{"ref": r, "mpn": table["parts"].get(r, {}).get("mpn", ""), "pins": sum(1 for n, _f in pm.values() if not UNCONNECTED.match(n))}
            for r, pm in table["pins"].items()]
    return sorted((x for x in rows if x["pins"] >= 2), key=lambda x: (-x["pins"], _natural(x["ref"])))


def signals(table: Mapping[str, Any], mcu: str) -> tuple[list[dict[str, Any]], int]:
    """MCU 핀에 붙은 신호 네트. 이름이 전원 · 접지 꼴이면 뺀다. (신호, 뺀 전원 네트 수)."""
    out, power = [], set()
    for pin, (net, func) in sorted(table["pins"].get(mcu, {}).items(), key=lambda x: _natural(x[0])):
        if UNCONNECTED.match(net):
            continue
        if is_power(net):
            power.add(net)
            continue
        label = net_label(net)
        named = not re.match(r"^Net-\(", label)
        others = sorted({f"{r}.{p}" for r, pm in table["pins"].items() if r != mcu for p, (n, _f) in pm.items() if n == net}, key=_natural)
        out.append({"net": net, "title": label if named else f"{mcu} {pin}번 핀 네트", "key_text": label if named else f"{mcu}-{pin}",
                    "pin": f"{mcu} {pin}번" + (f" · {func}" if func else ""), "others": others})
    return out, len(power)


# ================================================================ 작업안에 넣을 내용
def plan(table: Mapping[str, Any], items: Mapping[str, Mapping[str, Any]], *, mcu: str, files: list[dict[str, Any]],
         key_of: Any, max_items: int) -> dict[str, Any]:
    """읽은 표 → 작업안 변경 계획. items: 지금 작업안의 항목(baselines.items). key_of: 기준 항목 번호를 만드는 함수.

    - 파일이 가진 칸만 고친다. 파일에 없는 칸(손으로 넣은 높이 등)은 그대로 둔다.
    - 전에 이 기능으로 넣은 부품 · 신호가 새 파일에 없으면 뺀다. 손으로 넣은 항목은 빼지 않는다.
    - 같은 번호에 다른 종류의 항목이 있으면 넣지 않고 알린다.
    """
    names = " · ".join(f["name"] for f in files)
    evidence = f"{MARK}: {names}"[:300]
    want: list[dict[str, Any]] = []
    skipped: list[str] = []
    covered = set(table["covered"])
    for ref, vals in table["parts"].items():
        key = key_of(ref)
        title = f"{ref} {vals['value']}" if vals.get("value") and vals["value"] != ref else ref
        want.append({"key": key, "kind": "part", "title": title[:80], "read": {k: v for k, v in vals.items() if k in PART_FIELDS}})
    sig, power = signals(table, mcu) if mcu else ([], 0)
    for s in sig:
        want.append({"key": key_of(s["key_text"]), "kind": "signal", "title": s["title"][:80], "read": {"pin": s["pin"]}})
    out = {"add": [], "change": [], "remove": [], "same": 0}
    seen: set[str] = set()
    for w in want:
        key = w["key"]
        if not key or key in seen:
            skipped.append(f"{w['title']}: 번호가 겹쳐 넣지 않았습니다.")
            continue
        seen.add(key)
        old = items.get(key)
        if old and old["kind"] != w["kind"]:
            skipped.append(f"{w['title']}: 같은 번호의 다른 종류 항목이 있어 넣지 않았습니다.")
            continue
        cover = covered if w["kind"] == "part" else {"pin"}
        fields = {k: v for k, v in (old["fields"] if old else {}).items() if k not in cover}
        fields.update({k: v for k, v in w["read"].items() if v and k in cover})
        if not fields:
            skipped.append(f"{w['title']}: 읽은 값이 없어 넣지 않았습니다.")
            continue
        row = {"key": key, "kind": w["kind"], "title": old["title"] if old else w["title"], "fields": fields,
               "evidence": evidence if not old or old["evidence"].startswith(MARK) or not old["evidence"] else old["evidence"]}
        if not old:
            out["add"].append({**row, "rows": [{"label": FIELD_KO.get(k, "핀"), "before": "", "after": v} for k, v in fields.items()]})
        elif old["fields"] != fields:
            rows = [{"label": FIELD_KO.get(k, "핀"), "before": old["fields"].get(k, ""), "after": fields.get(k, "")}
                    for k in dict.fromkeys([*old["fields"], *fields]) if old["fields"].get(k, "") != fields.get(k, "")]
            out["change"].append({**row, "rows": rows})
        else:
            out["same"] += 1
    kinds = {"part"} if table["parts"] else set()
    kinds |= {"signal"} if mcu else set()
    for key, it in items.items():
        if key not in seen and it["kind"] in kinds and it["evidence"].startswith(MARK):
            out["remove"].append({"key": key, "kind": it["kind"], "title": it["title"]})
    total = len(items) + len(out["add"]) - len(out["remove"])
    out.update(skipped=skipped, power_nets=power, signals=len(sig), total=total, too_many=total > max_items, evidence=evidence)
    out["print"] = semantic_hash({k: out[k] for k in ("add", "change", "remove")})[:24]
    return out


# ================================================================ 관계 후보와 부품 교체 검토
def relations(items: Mapping[str, Mapping[str, Any]], suggest: Any) -> dict[str, list[dict[str, Any]]]:
    """연결에서 만든 관계 후보. 신호는 그 네트에 붙은 부품만, 펌웨어는 신호와 MCU 를 본다. 나머지 종류는 규칙 후보 그대로.
    사람이 확인하기 전에는 효력이 없다(ADR 064)."""
    nets_of = {k: set(parse_nets(it["fields"].get("nets", "")).values()) for k, it in items.items() if it["kind"] == "part"}
    sig = {k: it for k, it in items.items() if it["kind"] == "signal"}
    mcus = {it["fields"].get("pin", "").split(" ")[0] for it in sig.values() if it["evidence"].startswith(MARK)}
    mcus = {m for m in mcus if m in items and items[m]["kind"] == "part"}
    out: dict[str, list[dict[str, Any]]] = {}
    for k, it in items.items():
        deps = suggest(it["kind"])
        if it["kind"] == "signal" and it["evidence"].startswith(MARK) and nets_of:
            on = sorted((p for p, nets in nets_of.items() if it["title"] in nets), key=_natural)
            if on:  # 붙은 부품을 찾지 못하면 규칙 후보(부품 전체)를 그대로 둔다
                deps = [d for d in deps if d["kind"] != "part"] + [{"kind": "part", "keys": on, "aspects": ["part", "signal"]}]
        elif it["kind"] == "firmware" and mcus:
            deps = [d for d in deps if d["kind"] != "part"] + [{"kind": "part", "keys": sorted(mcus, key=_natural), "aspects": ["part", "signal"]}]
        out[k] = deps
    return out


def height_limits(items: Mapping[str, Mapping[str, Any]]) -> list[tuple[str, Decimal]]:
    out = []
    for it in items.values():
        v = it["fields"].get("max_height_mm") if it["kind"] == "mech" else None
        if v:
            try:
                out.append((it["title"], Decimal(v)))
            except InvalidOperation:
                continue
    return out


def part_check(old: Mapping[str, Any], new: Mapping[str, Any], items: Mapping[str, Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """부품을 바꿨을 때 계획안 01장 3절의 대체 검토 칸을 한 줄씩: 같음 · 바뀜 · 자료 없음.
    자료가 없는 칸은 「같음」으로 치지 않는다. 그대로 대체할 수 있다고 말하지 않고, 다른 점과 빈 자료만 보인다."""
    a, b = old.get("fields") or {}, new.get("fields") or {}
    if old.get("kind") != "part" or new.get("kind") != "part":
        return None
    watch = ("mpn", "rating", "footprint", "nets", "height_mm")
    if all(a.get(k, "") == b.get(k, "") for k in watch):
        return None
    rows = []
    for k, label in (("mpn", "품번"), ("rating", "정격"), ("footprint", "풋프린트"), ("nets", "핀 연결"), ("height_mm", "높이"), ("unit_price", "단가")):
        x, y = a.get(k, ""), b.get(k, "")
        state = "missing" if not y else "same" if x == y else "changed"
        if k == "unit_price" and state != "changed":
            continue
        row: dict[str, Any] = {"field": k, "label": label, "state": state, "before": x, "after": y}
        if k == "nets" and state == "changed":
            pa, pb = parse_nets(x), parse_nets(y)
            moved = [f"{p}번 {pa.get(p, '없음')} → {pb.get(p, '없음')}" for p in sorted(set(pa) | set(pb), key=_natural) if pa.get(p) != pb.get(p)]
            row.update(before="", after=", ".join(moved[:4]) + (f" 외 {len(moved) - 4}개" if len(moved) > 4 else ""),
                       nets=sorted({pa.get(p) or "" for p in set(pa) | set(pb) if pa.get(p) != pb.get(p)} |
                                   {pb.get(p) or "" for p in set(pa) | set(pb) if pa.get(p) != pb.get(p)} - {"", "미연결"}))
        rows.append(row)
    limits = height_limits(items)
    fit: dict[str, Any] = {"state": "none", "text": "기구 항목에 부품 높이 한도가 없어 비교하지 않았습니다."}
    if limits:
        if not b.get("height_mm"):
            fit = {"state": "missing", "text": "새 부품의 높이 자료가 없어 한도와 비교하지 못했습니다."}
        else:
            h = Decimal(b["height_mm"])
            title, lim = min(limits, key=lambda x: x[1])
            over = h - lim
            fit = ({"state": "over", "text": f"{title}의 높이 한도 {_num(lim)} mm 를 {_num(over)} mm 넘습니다.", "over_mm": _num(over)} if over > 0 else
                   {"state": "ok", "text": f"{title}의 높이 한도 {_num(lim)} mm 안입니다. 여유 {_num(-over)} mm.", "over_mm": _num(over)})
    differ = sum(r["state"] == "changed" for r in rows if r["field"] != "mpn")
    missing = sum(r["state"] == "missing" for r in rows)
    return {"rows": rows, "height": fit, "differ": differ, "missing": missing}
