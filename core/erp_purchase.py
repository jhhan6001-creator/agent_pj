"""Engine 4.22.0: 회사 양식과 ERP 코드 · 재고 · 단위 대응, 부족량과 구매 품의 초안 (통합 실행계획안 12장 · 13장 ERP-01, ADR 076).

승인 BOM · 창고 재고 · 입고 예정 · 견적을 대조해 부족한 부품만 구매 품의 초안으로 만든다. ERP 에는 연결하지 않는다(연결 등급 A).

- 연결 등급은 A(파일과 양식 초안)다. ERP 에 등록 · 상신하지 않는다. 사람이 ERP 에서 등록한 뒤 번호를 적으면 「사용자 입력」으로 남는다.
- 대응표는 회사에 하나다(창고 · 품목 · 거래처 · 서식 · 비용). 표는 통째로 다시 올려 바꾸고, 판 번호로 동시 수정을 막는다.
- 품목은 공통 품번 열쇠(core/part_key.py, 제조사|품번|포장)로 ERP 코드를 찾는다. 후보가 여럿이면(일대다) 사람이 고를 때까지 보류한다.
- 계산 규칙은 계획안 12장 4절 그대로다.
  총소요 = 대당 수량 × 제작 대수 + 사람이 넣은 여유 수량.
  가용 = 실재고 − 다른 건 예약. 원본이 이미 가용량이면 예약을 다시 빼지 않는다. 대응표에서 쓰지 않는 창고는 빼고 까닭을 남긴다.
  순부족 = 총소요 − 가용 − 필요일까지 이 건에 배정이 확정된 미입고. 음수면 0.
  구매 제안 = 순부족이 0이면 0, 아니면 max(순부족, 최소주문)을 주문 배수로 올림.
- 입고가 불확실하면(미확정 · 날짜 모름) 「제때 들어오는 경우 / 지연되는 경우」 두 조건을 따로 보인다. 기본 계산은 지연되는 경우다.
- 금액은 견적 원본의 단가와 제안 수량으로 낸다. 세액은 견적서 기재값을 그대로 쓰고 계산하지 않는다.
  견적서의 행 합계 · 공급가 · 세액 · 합계가 서로 맞지 않거나 통화가 섞이면 금액 칸을 보류한다.
- 여러 견적은 묶음 · 개당 단가, 세금 · 배송 포함, 통화, 최소주문, 납기가 모두 같을 때만 가격순으로 줄 세운다.
- 초안을 저장하면 그때의 수량 · 금액 지문을 남긴다. 그 뒤 재고 · 단가 · BOM 이 바뀌면 바뀐 전후를 보이고 다시 확인을 받는다.
- 부분 검수는 발주 수량 · 입고 수량 · 미입고를 나누고, 입고분 공급가와 매입 증빙 공급가의 차이를 보인다. 견적서로 증빙을 대신하지 않는다.
- ERP 번호가 붙은 건은 수량 · 금액을 고치지 않는다(정정은 회사 절차로, 새 건을 연다). 검수 기록만 더한다.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import uuid
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from .db_utils import connect, retry_locked
from .design_ir import semantic_hash
from .part_key import key_of, part_key, same_part, split_key

GRADE = {"code": "A", "label": "파일과 양식 초안", "text": "ERP 에 직접 등록하지 않습니다. 이카운트에서 등록한 뒤 번호를 적어 연결합니다."}
GRADES = {"A": "파일과 양식 초안", "B": "권한 있는 읽기", "C": "지원 메뉴의 승인 후 입력", "D": "처리 번호와 상태까지 왕복 확인"}
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
ZERO = Decimal(0)


class ErpConflict(Exception):
    """그 사이 다른 사람이 바꿨거나, 이미 ERP 번호가 붙어 고칠 수 없다."""


class ReadError(ValueError):
    """표를 읽지 못했다. 까닭을 사람이 읽는 말로 담는다."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ================================================================ 표 읽기
# 칸 → 열 이름 후보. 소문자로 바꾸고 글자와 숫자만 남겨 비교한다
ALIASES: dict[str, tuple[str, ...]] = {
    "part_key": ("partkey", "품번열쇠", "부품열쇠"),
    "mpn": ("mpn", "partnumber", "mfrpartnumber", "manufacturerpartnumber", "mfrpn", "품번", "제조사품번", "제조품번", "모델명"),
    "manufacturer": ("manufacturer", "mfr", "maker", "제조사", "메이커"),
    "package": ("package", "packaging", "포장", "포장단위"),
    "erp_code": ("erpcode", "itemcode", "품목코드", "품목cd", "코드"),
    "erp_name": ("erpname", "itemname", "품목명"),
    "unit": ("unit", "uom", "단위", "기본단위"),
    "per_unit": ("perunit", "환산수량", "입수", "입수량", "단위당개수", "환산"),
    "warehouse": ("warehouse", "whcode", "창고", "창고코드"),
    "warehouse_name": ("warehousename", "창고명"),
    "site": ("site", "사업장"),
    "usable": ("usable", "사용", "사용여부", "가용창고", "구매반영"),
    "on_hand": ("onhand", "stock", "실재고", "재고", "재고수량", "현재고"),
    "reserved": ("reserved", "allocated", "예약", "예약수량", "할당", "할당수량"),
    "available": ("available", "가용", "가용재고", "가용수량"),
    "as_of": ("asof", "조회시각", "조회일시", "기준일시"),
    "qty": ("qty", "quantity", "수량", "주문수량", "발주수량", "견적수량"),
    "due": ("due", "duedate", "eta", "입고예정일", "납기일", "입고일"),
    "state": ("state", "status", "상태", "확정여부"),
    "assigned": ("assigned", "배정", "배정건", "이건배정", "배정여부"),
    "order_no": ("orderno", "po", "ponumber", "발주번호", "주문번호"),
    "unit_price": ("unitprice", "price", "단가"),
    "basis": ("basis", "단가기준", "가격기준"),
    "pack_size": ("packsize", "묶음수량", "묶음개수"),
    "moq": ("moq", "minorder", "최소주문", "최소주문수량"),
    "multiple": ("multiple", "orderstep", "주문배수", "배수"),
    "lead_days": ("leaddays", "leadtime", "납기", "납기일수"),
    "currency": ("currency", "통화"),
    "vendor": ("vendor", "supplier", "거래처", "공급사", "업체"),
    "vendor_code": ("vendorcode", "거래처코드", "업체코드"),
    "quote_date": ("quotedate", "견적일", "견적일자", "date", "일자"),
    "per_board": ("perboard", "대당수량", "대당", "소요수량"),
    "refs": ("refs", "ref", "reference", "참조번호"),
    "name": ("name", "이름", "명칭", "부품명"),
    "received": ("received", "입고수량", "검수수량", "합격수량"),
    "terms": ("terms", "paymentterms", "결제조건"),
    "valid_until": ("validuntil", "유효기간", "유효일"),
    "form_id": ("formid", "서식", "서식코드", "양식"),
    "form_version": ("formversion", "판본", "서식판본"),
    "field": ("field", "칸", "항목"),
    "required": ("required", "필수", "필수여부"),
    "project": ("project", "rdaxproject", "과제", "과제id"),
    "dept_code": ("deptcode", "부서코드", "부서"),
    "cost_code": ("costcode", "비용코드", "비용귀속", "과제코드"),
}
_ALIAS = {re.sub(r"[^0-9a-z가-힣]+", "", a.lower()): f for f, names in ALIASES.items() for a in names}

# 표 종류: 이름, 꼭 있어야 하는 칸(하나라도 있으면 되는 묶음), 회사 대응표인지
TABLES: dict[str, dict[str, Any]] = {
    "warehouse": {"label": "창고", "need": (("warehouse",),), "map": True},
    "item": {"label": "품목", "need": (("mpn", "part_key"), ("erp_code",)), "map": True},
    "vendor": {"label": "거래처", "need": (("vendor_code",), ("vendor",)), "map": True},
    "form": {"label": "서식", "need": (("form_id",), ("field",)), "map": True},
    "cost": {"label": "부서 · 비용", "need": (("project",), ("dept_code", "cost_code")), "map": True},
    "stock": {"label": "창고별 재고", "need": (("erp_code",), ("on_hand", "available"))},
    "incoming": {"label": "입고 예정(기존 발주)", "need": (("erp_code", "mpn", "part_key"), ("qty",))},
    "quote": {"label": "견적 행", "need": (("mpn", "part_key"), ("unit_price",))},
    "prev": {"label": "직전 단가", "need": (("mpn", "part_key"), ("unit_price",))},
    "receipt": {"label": "입고 · 검수", "need": (("mpn", "part_key", "erp_code"), ("received",))},
    "bom": {"label": "BOM(승인 BOM 이 없을 때)", "need": (("mpn", "part_key"), ("per_board",))},
}
MAP_KINDS = tuple(k for k, t in TABLES.items() if t.get("map"))
CASE_TABLES = tuple(k for k, t in TABLES.items() if not t.get("map"))


def _field_of(raw: str) -> str:
    return _ALIAS.get(re.sub(r"[^0-9a-z가-힣]+", "", re.sub(r"\(.*?\)", "", raw or "").lower()), "")


def _cells(data: bytes) -> list[list[str]]:
    if data[:2] == b"PK":
        try:
            from openpyxl import load_workbook
            ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
            return [["" if v is None else str(v).strip() for v in row] for row in ws.iter_rows(values_only=True)][:MAX_ROWS + 20]
        except Exception as exc:  # noqa: BLE001 — 깨진 엑셀은 읽지 못한 파일로 돌려준다
            raise ReadError("엑셀 파일을 열지 못했습니다.") from exc
    for enc in ("utf-8-sig", "cp949"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ReadError("글자 인코딩을 알 수 없습니다. UTF-8 이나 CP949 로 저장해 주세요.")
    try:
        dialect = csv.Sniffer().sniff("\n".join(text.splitlines()[:20]), delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)][:MAX_ROWS + 20]


def read_table(kind: str, data: bytes) -> dict[str, Any]:
    """CSV · XLSX 한 장 → 행 목록. 아는 열이 둘 이상인 앞 15줄 안의 첫 줄을 머리로 본다. 모르는 열은 버리고 이름만 알린다."""
    if kind not in TABLES:
        raise ReadError("모르는 표 종류입니다.")
    if len(data) > MAX_BYTES:
        raise ReadError("파일이 5 MB 를 넘습니다.")
    rows = _cells(data)
    for i, row in enumerate(rows[:15]):
        cols = {}
        for j, cell in enumerate(row):
            f = _field_of(cell)
            if f and f not in cols:
                cols[f] = j
        if len(cols) >= 2:
            break
    else:
        raise ReadError(f"{TABLES[kind]['label']} 표의 열 이름을 찾지 못했습니다.")
    missing = [" 또는 ".join(_KO.get(f, f) for f in group) for group in TABLES[kind]["need"] if not any(f in cols for f in group)]
    if missing:
        raise ReadError(f"{TABLES[kind]['label']} 표에 꼭 있어야 할 열이 없습니다: {', '.join(missing)}")
    ignored = [c for j, c in enumerate(rows[i]) if c and j not in cols.values()]
    out = []
    for r in rows[i + 1:]:
        if not any(c for c in r):
            continue
        out.append({f: (r[j] if j < len(r) else "") for f, j in cols.items()})
    if len(out) > MAX_ROWS:
        raise ReadError(f"행이 {MAX_ROWS:,}개를 넘습니다.")
    return {"kind": kind, "rows": out, "columns": sorted(cols), "ignored": ignored, "sha256": hashlib.sha256(data).hexdigest()}


_KO = {"part_key": "품번 열쇠", "mpn": "품번", "erp_code": "품목코드", "warehouse": "창고", "vendor_code": "거래처코드", "vendor": "거래처",
       "form_id": "서식", "field": "칸", "project": "과제", "dept_code": "부서코드", "cost_code": "비용코드", "on_hand": "실재고",
       "available": "가용", "qty": "수량", "unit_price": "단가", "received": "입고수량", "per_board": "대당 수량"}


# ================================================================ 값 다루기
def dec(text: Any, *, what: str = "값") -> Optional[Decimal]:
    """「1,200원」 · 「1200」 → Decimal. 비면 None. 숫자가 아니면 ValueError."""
    if text is None:
        return None
    if isinstance(text, (int, Decimal)):
        return Decimal(text)
    if isinstance(text, float):
        return Decimal(str(text))
    s = re.sub(r"[,\s]|원$|KRW$|개$|EA$|ea$", "", str(text).strip())
    if not s:
        return None
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise ValueError(f"{what} 「{text}」를 숫자로 읽지 못했습니다.") from exc
    if not d.is_finite():
        raise ValueError(f"{what} 「{text}」를 숫자로 읽지 못했습니다.")
    return d


def count(text: Any, *, what: str = "수량", default: Optional[int] = None) -> Optional[int]:
    """개수. 소수나 음수는 받지 않는다."""
    d = dec(text, what=what)
    if d is None:
        return default
    if d != d.to_integral_value() or d < 0:
        raise ValueError(f"{what} 「{text}」는 0 이상의 정수여야 합니다.")
    return int(d)


def yes(text: Any) -> Optional[bool]:
    s = re.sub(r"\s+", "", str(text or "")).lower()
    if s in ("y", "yes", "o", "true", "1", "예", "사용", "확정", "가용", "필수", "배정", "포함"):
        return True
    if s in ("n", "no", "x", "false", "0", "아니오", "미사용", "미확정", "제외", "선택", "미배정", "별도"):
        return False
    return None


def day(text: Any) -> Optional[date]:
    s = str(text or "").strip()[:10].replace(".", "-").replace("/", "-")
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def won(d: Optional[Decimal], cur: str = "KRW") -> str:
    if d is None:
        return "미상"
    q = d.quantize(Decimal(1)) if d == d.to_integral_value() else d.normalize()
    text = f"{q:,}" if q == q.to_integral_value() else f"{q:,f}"
    return f"{text}원" if cur in ("", "KRW") else f"{text} {cur}"


def _num(d: Optional[Decimal]) -> Optional[str]:
    if d is None:
        return None
    return format(d.normalize(), "f") if d else "0"


def ceil_to(x: int, step: int) -> int:
    return -(-x // step) * step if step > 0 else x


# ================================================================ 대응표 찾기
def item_candidates(key: str, items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """열쇠에 맞는 ERP 품목 행. 같은 열쇠 → 「같음」, 포장만 다름 · 한쪽 제조사 모름 → 「후보」."""
    out = []
    for r in items:
        rel = same_part(key, key_of(r))
        if rel:
            out.append({**r, "match": rel})
    out.sort(key=lambda r: (r["match"] != "same", str(r.get("erp_code", ""))))
    return out


def pick_item(key: str, items: Iterable[Mapping[str, Any]], chosen: str = "") -> tuple[Optional[dict[str, Any]], list[dict[str, Any]], str]:
    """(고른 품목, 후보, 보류 까닭). 같은 열쇠의 행이 하나뿐일 때만 저절로 고른다."""
    cands = item_candidates(key, items)
    if chosen:
        hit = next((c for c in cands if c.get("erp_code") == chosen), None)
        if hit:
            return hit, cands, ""
        return None, cands, "고른 ERP 품목코드가 대응표에 없습니다."
    same = [c for c in cands if c["match"] == "same"]
    if len(same) == 1 and len(cands) == 1:
        return same[0], cands, ""
    if not cands:
        return None, cands, "ERP 품목코드가 연결되지 않았습니다."
    return None, cands, f"ERP 품목 후보가 {len(cands)}개입니다. 하나를 골라 주세요."


def per_erp_unit(item: Optional[Mapping[str, Any]]) -> Decimal:
    """ERP 기본 단위 1개에 든 부품 수. 적히지 않았으면 1."""
    d = dec((item or {}).get("per_unit"), what="환산 수량")
    return d if d and d > 0 else Decimal(1)


# ================================================================ BOM
def bom_from_baseline(items: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """승인 기준판의 부품 항목(참조번호마다 한 줄) → 품번 열쇠마다 한 줄. 미실장과 품번 없는 부품은 뺀다."""
    lines: dict[str, dict[str, Any]] = {}
    skipped = []
    for k, it in items.items():
        if it.get("kind") != "part":
            continue
        f = it.get("fields") or {}
        if yes(f.get("dnp")):
            continue
        key = part_key(f.get("manufacturer", ""), f.get("mpn", ""), f.get("package", ""))
        if not key:
            skipped.append(k)
            continue
        ln = lines.setdefault(key, {"key": key, "per_board": 0, "refs": [], "mpn": f.get("mpn", ""), "manufacturer": f.get("manufacturer", ""),
                                    "name": f.get("value") or it.get("title") or f.get("mpn", "")})
        ln["per_board"] += 1
        ln["refs"].append(k)
    return [*lines.values(), *([{"skipped_refs": skipped}] if skipped else [])]


def bom_from_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    lines: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = key_of(r)
        if not key:
            continue
        n = count(r.get("per_board"), what="대당 수량", default=0) or 0
        ln = lines.setdefault(key, {"key": key, "per_board": 0, "refs": [], "mpn": r.get("mpn") or split_key(key)["mpn"],
                                    "manufacturer": r.get("manufacturer", ""), "name": r.get("name") or r.get("mpn") or split_key(key)["mpn"]})
        ln["per_board"] += n
        ln["refs"] += [x for x in re.split(r"[,\s]+", str(r.get("refs") or "")) if x]
    return list(lines.values())


# ================================================================ 재고 · 입고
def stock_for(code: str, per: Decimal, stock: Mapping[str, Any], warehouses: list[Mapping[str, Any]]) -> dict[str, Any]:
    """한 품목의 가용 수량(개). 창고 대응표에서 쓰지 않는 창고와 대응표에 없는 창고는 빼고 까닭을 남긴다."""
    usable = {str(w.get("warehouse", "")): yes(w.get("usable")) is not False for w in warehouses}
    src_available = bool(stock.get("source_available"))
    rows, total, notes = [], ZERO, []
    for r in stock.get("rows") or []:
        if str(r.get("erp_code", "")) != code:
            continue
        wh = str(r.get("warehouse", ""))
        on, res, av = dec(r.get("on_hand"), what="실재고"), dec(r.get("reserved"), what="예약"), dec(r.get("available"), what="가용")
        if av is not None or src_available:
            erp_qty, how = (av if av is not None else (on or ZERO)), "원본 가용량(예약을 다시 빼지 않음)"
        else:
            erp_qty, how = (on or ZERO) - (res or ZERO), "실재고 − 예약"
        pieces = erp_qty * per
        use, why = True, ""
        if warehouses and wh not in usable:
            use, why = False, "창고 대응표에 없는 창고"
        elif warehouses and not usable[wh]:
            use, why = False, "구매 계산에 쓰지 않는 창고"
        if use and pieces < 0:
            why = "가용이 음수라 0으로 봄"
            pieces = ZERO
        rows.append({"warehouse": wh, "on_hand": _num(on), "reserved": _num(res), "available": _num(av), "how": how, "pieces": _num(pieces), "used": use, "why": why})
        if use:
            total += pieces
    if not warehouses and rows:
        notes.append("창고 대응표가 없어 모든 창고를 셉니다.")
    if total != total.to_integral_value():
        notes.append("가용을 개수로 바꾸니 소수가 나와 내림했습니다.")
    return {"pieces": int(total), "rows": rows, "notes": notes, "as_of": stock.get("as_of", "")}


def incoming_for(code: str, key: str, rows: Iterable[Mapping[str, Any]], per: Decimal, needed_by: Optional[date]) -> dict[str, Any]:
    """미입고 발주를 넷으로 나눈다: 확정(이 건 배정 · 필요일 안) · 불확실(미확정 · 날짜 모름) · 늦음 · 다른 건(배정 안 됨 → 중복 발주 확인)."""
    out = {"certain": 0, "uncertain": 0, "late": 0, "other": 0, "rows": []}
    for r in rows:
        if not ((code and str(r.get("erp_code", "")) == code) or (not r.get("erp_code") and key_of(r) and same_part(key, key_of(r)) == "same")):
            continue
        q = dec(r.get("qty"), what="입고 예정 수량") or ZERO
        pieces = int(q * (per if r.get("erp_code") else 1))
        due, confirmed, assigned = day(r.get("due")), yes(r.get("state")), yes(r.get("assigned"))
        if assigned is False:
            cls = "other"
        elif confirmed is False or due is None or needed_by is None:
            cls = "uncertain"
        elif due > needed_by:
            cls = "late"
        elif confirmed and assigned:
            cls = "certain"
        else:
            cls = "uncertain"
        out[cls] += pieces
        out["rows"].append({"order_no": r.get("order_no", ""), "qty": pieces, "due": due.isoformat() if due else "", "class": cls})
    return out


# ================================================================ 견적
def quote_price(line: Mapping[str, Any]) -> tuple[Optional[Decimal], str]:
    """견적 행의 개당 단가와 단가 기준. 묶음 단가는 묶음 수량으로 나눈다(묶음 수량이 없으면 못 냄)."""
    p = dec(line.get("unit_price"), what="단가")
    basis = "pack" if re.sub(r"\s+", "", str(line.get("basis") or "")).lower() in ("pack", "묶음", "묶음단가", "reel", "릴") else "each"
    if p is None:
        return None, basis
    if basis == "pack":
        size = dec(line.get("pack_size"), what="묶음 수량")
        return (p / size if size else None), basis
    return p, basis


def check_quote(q: Mapping[str, Any]) -> dict[str, Any]:
    """견적서 안의 합계가 서로 맞는지. 행 합계 = 공급가, 공급가 + 세액 + 배송 = 합계, 통화 하나."""
    problems, lines_sum = [], ZERO
    curs = {str(ln.get("currency") or q.get("currency") or "KRW").upper() for ln in q.get("lines") or []} or {str(q.get("currency") or "KRW").upper()}
    if len(curs) > 1:
        problems.append("견적 행의 통화가 섞여 있습니다.")
    for ln in q.get("lines") or []:
        p, _b = quote_price(ln)
        n = count(ln.get("qty"), what="견적 수량")
        if p is not None and n is not None:
            lines_sum += p * n
    supply, tax, ship, total = (dec(q.get(k), what=k) for k in ("supply_total", "tax", "shipping", "total"))
    if supply is not None and lines_sum and lines_sum != supply:
        problems.append(f"행 합계 {won(lines_sum)}, 견적서 공급가 {won(supply)}로 서로 다릅니다.")
    if tax is None and not q.get("tax_included"):
        problems.append("세액이 적혀 있지 않습니다.")
    if total is not None and supply is not None and tax is not None and supply + tax + (ship or ZERO) != total:
        problems.append(f"공급가 + 세액 + 배송료 {won(supply + tax + (ship or ZERO))}, 견적서 합계 {won(total)}로 서로 다릅니다.")
    return {"problems": problems, "lines_sum": _num(lines_sum), "currency": next(iter(curs)) if len(curs) == 1 else ""}


def _conditions(q: Mapping[str, Any]) -> dict[str, Any]:
    lines = q.get("lines") or []
    return {"currency": str(q.get("currency") or "KRW").upper(), "basis": sorted({quote_price(ln)[1] for ln in lines}),
            "tax_included": bool(q.get("tax_included")), "shipping_included": bool(q.get("shipping_included")),
            "moq": {key_of(ln): str(ln.get("moq") or "") for ln in lines}, "lead_days": {key_of(ln): str(ln.get("lead_days") or "") for ln in lines}}


_COND_KO = {"currency": "결제 통화", "basis": "묶음 · 개당 단가", "tax_included": "세금 포함 여부", "shipping_included": "배송 포함 여부",
            "moq": "최소 주문", "lead_days": "납기"}


def compare_quotes(quotes: list[Mapping[str, Any]]) -> dict[str, Any]:
    """조건이 모두 같을 때만 합계순. 다르면 올린 순서 그대로 두고 다른 조건을 적는다."""
    if len(quotes) < 2:
        return {"sorted": False, "order": [q["id"] for q in quotes], "differs": []}
    conds = [_conditions(q) for q in quotes]
    differs = [_COND_KO[k] for k in _COND_KO if any(c[k] != conds[0][k] for c in conds[1:])]
    if differs:
        return {"sorted": False, "order": [q["id"] for q in quotes], "differs": differs}
    totals = [(dec(q.get("total")) if q.get("total") not in (None, "") else None, i) for i, q in enumerate(quotes)]
    if any(t is None for t, _i in totals):
        return {"sorted": False, "order": [q["id"] for q in quotes], "differs": ["합계가 없는 견적"]}
    return {"sorted": True, "order": [quotes[i]["id"] for _t, i in sorted(totals)], "differs": []}


# ================================================================ 계산
def compute(data: Mapping[str, Any], bom: list[Mapping[str, Any]], maps: Mapping[str, list[Mapping[str, Any]]], *,
            project_id: str = "", board: str = "", board_rev: str = "", bom_current: bool = True) -> dict[str, Any]:
    """한 구매 건을 끝까지 계산한다. 같은 입력이면 같은 결과(지문)를 낸다."""
    builds = count(data.get("builds"), what="제작 대수", default=0) or 0
    needed = day(data.get("needed_by"))
    margins = data.get("margins") or {}
    choose = data.get("choose") or {}
    quotes = list(data.get("quotes") or [])
    q = next((x for x in quotes if x["id"] == data.get("quote_id")), quotes[0] if len(quotes) == 1 else None)
    qlines = {key_of(ln): ln for ln in (q or {}).get("lines") or []}
    qcheck = check_quote(q) if q else {"problems": [], "currency": ""}
    cur = qcheck.get("currency") or "KRW"
    prev = {key_of(r): r for r in data.get("prev") or []}
    stock = data.get("stock") or {}
    warehouses = list(maps.get("warehouse") or [])
    lines, alt_needed = [], False
    for b in bom:
        if "key" not in b:
            continue
        key = b["key"]
        item, cands, item_hold = pick_item(key, maps.get("item") or [], str(choose.get(key, "")))
        per = per_erp_unit(item)
        code = str(item.get("erp_code", "")) if item else ""
        margin = count(margins.get(key), what="여유 수량", default=0) or 0
        gross = b["per_board"] * builds + margin
        av = stock_for(code, per, stock, warehouses) if code else {"pieces": 0, "rows": [], "notes": [], "as_of": stock.get("as_of", "")}
        inc = incoming_for(code, key, data.get("incoming") or [], per, needed)
        net = max(0, gross - av["pieces"] - inc["certain"])
        ql = qlines.get(key)
        if not ql:  # 견적 행에 포장이 없거나 제조사를 모를 때
            ql = next((v for k, v in qlines.items() if same_part(key, k) in ("same", "package", "maker?")), None)
        moq = count((ql or {}).get("moq"), what="최소주문", default=1) or 1
        step = count((ql or {}).get("multiple"), what="주문 배수", default=1) or 1
        suggest = 0 if net == 0 else ceil_to(max(net, moq), step)
        alt = None
        if inc["uncertain"]:
            alt_needed = True
            net_on_time = max(0, gross - av["pieces"] - inc["certain"] - inc["uncertain"])
            alt = {"net": net_on_time, "suggest": 0 if net_on_time == 0 else ceil_to(max(net_on_time, moq), step)}
        price, basis = quote_price(ql) if ql else (None, "each")
        supply = price * suggest if price is not None else None
        holds = []
        if item_hold:
            holds.append(item_hold)
        if suggest and price is None:
            holds.append("견적 단가가 없습니다." if not ql else "묶음 단가의 묶음 수량이 없습니다.")
        erp_qty = Decimal(suggest) / per
        if erp_qty != erp_qty.to_integral_value():
            holds.append(f"구매 수량 {suggest}개가 ERP 단위 {item.get('unit') or '개'}({per}개 묶음)로 나누어떨어지지 않습니다.")
        qq = count((ql or {}).get("qty"), what="견적 수량") if ql else None
        if ql and qq is not None and suggest and qq != suggest:
            holds.append(f"견적 수량 {qq}개와 구매 제안 {suggest}개가 다릅니다. 금액은 제안 수량으로 계산했습니다.")
        if inc["other"]:
            holds.append(f"다른 건에 배정된 미입고 {inc['other']}개가 있습니다. 중복 발주가 아닌지 확인해 주세요.")
        if inc["late"]:
            holds.append(f"필요일보다 늦게 들어올 발주 {inc['late']}개는 빼고 계산했습니다.")
        pv = prev.get(key)
        diff, prev_note = None, ""
        if pv and price is not None:
            pp, pb = quote_price(pv)
            same_cond = (str(pv.get("currency") or "KRW").upper() == cur and pb == basis and str(pv.get("moq") or "") == str((ql or {}).get("moq") or ""))
            if pp is not None and same_cond:
                diff = (price - pp) * suggest
            else:
                prev_note = "직전 단가와 조건(통화 · 단가 기준 · 최소주문)이 달라 비교하지 않았습니다."
        lines.append({
            "key": key, "name": (data.get("names") or {}).get(key) or b.get("name") or b.get("mpn"), "mpn": b.get("mpn", ""),
            "manufacturer": b.get("manufacturer", ""), "refs": b.get("refs", []), "per_board": b["per_board"], "builds": builds,
            "margin": margin, "gross": gross, "available": av["pieces"], "stock": av, "reserved_note": "", "incoming": inc,
            "net": net, "moq": moq, "multiple": step, "suggest": suggest, "leftover": suggest - net if suggest else 0,
            "alt": alt, "erp": {"code": code, "name": (item or {}).get("erp_name", ""), "unit": (item or {}).get("unit", ""), "per_unit": _num(per),
                                "qty": _num(erp_qty), "candidates": [{"erp_code": c.get("erp_code", ""), "erp_name": c.get("erp_name", ""),
                                                                      "unit": c.get("unit", ""), "match": c["match"]} for c in cands]},
            "unit_price": _num(price), "basis": basis, "supply": _num(supply),
            "leftover_amount": _num(price * (suggest - net)) if price is not None and suggest else "0",
            "prev_price": _num(quote_price(pv)[0]) if pv else None, "prev_diff": _num(diff), "prev_note": prev_note,
            "lead_days": (ql or {}).get("lead_days", ""), "holds": holds,
        })
    buy = [ln for ln in lines if ln["suggest"]]
    supply_sum = sum((dec(ln["supply"]) or ZERO for ln in buy), ZERO) if all(ln["supply"] is not None for ln in buy) else None
    same_as_quote = bool(q) and all(count(qlines.get(ln["key"], {}).get("qty") or 0) == ln["suggest"] for ln in buy) \
        and len(buy) == len([k for k in qlines])
    tax, ship = (dec((q or {}).get("tax"), what="세액"), dec((q or {}).get("shipping"), what="배송료") or ZERO)
    total = supply_sum + (tax or ZERO) + ship if (supply_sum is not None and same_as_quote and tax is not None) else None
    money = {"currency": cur, "supply": _num(supply_sum), "tax": _num(tax) if same_as_quote else None, "shipping": _num(ship) if same_as_quote else None,
             "total": _num(total), "quote_total": (q or {}).get("total"), "same_as_quote": same_as_quote,
             "leftover": _num(sum((dec(ln["leftover_amount"]) or ZERO for ln in lines), ZERO)),
             "prev_diff": _num(sum((dec(ln["prev_diff"]) or ZERO for ln in lines if ln["prev_diff"] is not None), ZERO))
             if any(ln["prev_diff"] is not None for ln in lines) else None}
    result = {"project_id": project_id, "board": board, "board_rev": board_rev, "builds": builds, "needed_by": needed.isoformat() if needed else "",
              "lines": lines, "money": money, "quote": {"id": (q or {}).get("id", ""), **qcheck} if q else None,
              "quote_compare": compare_quotes(quotes), "two_cases": alt_needed, "bom_current": bom_current,
              "stock_as_of": stock.get("as_of", ""), "grade": GRADE}
    result["form"] = form_draft(data, result, maps, project_id=project_id)
    result["print"] = snapshot_print(result)
    result["codes"] = code_check(data, result, maps, project_id=project_id)
    return result


# ================================================================ 구매 코드 확인 (Engine 4.32.0 · 5.0 단위 19, ADR 098)
CODE_LABEL = {"ok": "대응표와 맞음", "pick": "골라야 함", "missing": "없음", "mismatch": "맞지 않음"}


def _norm(text: Any) -> str:
    return re.sub(r"\(주\)|주식회사|㈜|[\s()·.,-]+", "", str(text or "")).lower()


def code_check(data: Mapping[str, Any], result: Mapping[str, Any], maps: Mapping[str, list[Mapping[str, Any]]], *,
               project_id: str = "") -> dict[str, Any]:
    """품의 · 이카운트 양식에 옮길 코드(품목 · 거래처 · 창고 · 부서 · 비용)를 회사 대응표와 한 줄씩 대조한다.

    저절로 고르는 것은 품목(같은 열쇠 한 행)뿐이고, 거래처 · 창고는 사람이 고른 값을 대응표에서 찾기만 한다.
    견적서의 거래처 이름과 고른 거래처코드의 이름이 다르면 「맞지 않음」이다. 모든 줄이 맞아야 사람이 「코드 확인」을 할 수 있고,
    확인은 지금 줄들의 지문에 묶인다(코드 · 견적 · 대응표가 바뀌면 다시 확인)."""
    buy = [ln for ln in result["lines"] if ln["suggest"]]
    rows: list[dict[str, Any]] = []

    def add(kind: str, label: str, value: str, status: str, note: str = "", key: str = "") -> None:
        rows.append({"kind": kind, "key": key, "label": label, "value": value, "status": status, "status_label": CODE_LABEL[status], "note": note})

    for ln in buy:
        code, hold = ln["erp"]["code"], next((h for h in ln["holds"] if "ERP 품목" in h), "")
        status = "ok" if code and not hold else ("pick" if ln["erp"]["candidates"] else "missing")
        add("item", f"품목 · {ln['name']}", code, status, "" if status == "ok" else hold or "ERP 품목코드가 연결되지 않았습니다.", ln["key"])
    if buy:
        vendors = list(maps.get("vendor") or [])
        vcode = str(data.get("vendor_code") or "").strip()
        qv = str(next((x.get("vendor") for x in data.get("quotes") or [] if x.get("id") == (result.get("quote") or {}).get("id")), "") or "")
        hit = next((v for v in vendors if str(v.get("vendor_code", "")) == vcode), None) if vcode else None
        if not vcode:
            guess = [v for v in vendors if qv and _norm(v.get("vendor")) == _norm(qv)]
            add("vendor", "거래처", "", "pick" if len(guess) == 1 else "missing",
                f"견적 거래처 {qv}에 맞는 코드 {guess[0].get('vendor_code')}를 골라 주세요." if len(guess) == 1 else "거래처코드를 고르지 않았습니다.")
        elif hit is None:
            add("vendor", "거래처", vcode, "mismatch", "거래처 대응표에 없는 코드입니다.")
        elif qv and _norm(hit.get("vendor")) != _norm(qv):
            add("vendor", "거래처", vcode, "mismatch", f"견적서의 거래처 {qv}와 대응표의 {hit.get('vendor') or '이름 없음'}이 다릅니다.")
        else:
            add("vendor", "거래처", vcode, "ok", str(hit.get("vendor") or ""))
        whs = {str(w.get("warehouse", "")): w for w in maps.get("warehouse") or []}
        wh = str(data.get("warehouse") or "").strip()
        if not wh:
            add("warehouse", "입고 창고", "", "missing", "입고 창고를 고르지 않았습니다.")
        elif wh not in whs:
            add("warehouse", "입고 창고", wh, "mismatch", "창고 대응표에 없는 코드입니다.")
        elif yes(whs[wh].get("usable")) is False:
            add("warehouse", "입고 창고", wh, "mismatch", "쓰지 않는 창고로 적힌 코드입니다.")
        else:
            add("warehouse", "입고 창고", wh, "ok")
        cost = next((r for r in maps.get("cost") or [] if str(r.get("project", "")) == project_id), None)
        for k, lab in (("dept_code", "부서"), ("cost_code", "비용 귀속")):
            v = str((cost or {}).get(k, "") or "")
            add("cost", lab, v, "ok" if v else "missing", "" if v else "이 과제의 코드가 부서 · 비용 대응표에 없습니다.", k)
    pr = semantic_hash({"rows": [[r["kind"], r["key"], r["value"], r["status"]] for r in rows]})[:24]
    ok = all(r["status"] == "ok" for r in rows)
    conf = data.get("codes_ok") or {}
    confirmed = bool(rows) and ok and conf.get("print") == pr
    stale = bool(conf.get("print")) and conf.get("print") != pr
    return {"rows": rows, "print": pr, "ok": ok, "needed": bool(rows), "confirmed": confirmed, "stale": stale,
            "confirmed_by": conf.get("by", "") if confirmed else "", "confirmed_at": conf.get("at", "") if confirmed else "",
            "left": sum(1 for r in rows if r["status"] != "ok")}


def snapshot_print(result: Mapping[str, Any]) -> str:
    """초안을 저장한 때와 견줄 지문: 줄마다 제안 수량 · 금액 · ERP 코드, 그리고 합계."""
    return semantic_hash({"lines": [[ln["key"], ln["suggest"], ln["supply"], ln["erp"]["code"]] for ln in result["lines"]],
                          "total": result["money"]["total"], "supply": result["money"]["supply"]})[:24]


def snapshot(result: Mapping[str, Any]) -> dict[str, Any]:
    return {"print": result["print"], "lines": {ln["key"]: {"name": ln["name"], "suggest": ln["suggest"], "supply": ln["supply"],
                                                            "unit_price": ln["unit_price"], "erp_code": ln["erp"]["code"]} for ln in result["lines"]},
            "money": {k: result["money"][k] for k in ("supply", "tax", "total")}}


def drift(saved: Optional[Mapping[str, Any]], result: Mapping[str, Any]) -> list[dict[str, Any]]:
    """저장한 초안 뒤에 바뀐 줄(수량 · 단가 · 금액 · 코드)."""
    if not saved or saved.get("print") == result["print"]:
        return []
    out = []
    now = snapshot(result)
    for key in dict.fromkeys([*saved["lines"], *now["lines"]]):
        a, b = saved["lines"].get(key), now["lines"].get(key)
        if a == b:
            continue
        out.append({"key": key, "name": (b or a or {}).get("name", key), "before": a, "after": b})
    if saved.get("money") != now["money"]:
        out.append({"key": "", "name": "합계", "before": saved.get("money"), "after": now["money"]})
    return out


# ================================================================ 품의 초안
FORM_FIELDS = (("title", "제목"), ("purpose", "목적"), ("dept", "요청 부서 · 비용"), ("basis", "산출 근거"), ("amount", "금액"),
               ("due", "납기"), ("attach", "첨부 · 결재선"))


def form_draft(data: Mapping[str, Any], result: Mapping[str, Any], maps: Mapping[str, list[Mapping[str, Any]]], *, project_id: str = "") -> dict[str, Any]:
    """회사 양식의 칸마다 채울 글과 보류 까닭. 모델을 부르지 않는다. 수량 · 금액 · 코드는 계산 결과에서만 가져온다."""
    buy = [ln for ln in result["lines"] if ln["suggest"]]
    names = ", ".join(f"{ln['name']} {ln['suggest']}개" for ln in buy)
    board = " ".join(x for x in (result["board"], f"{result['board_rev']}판" if result["board_rev"] else "") if x)
    target = f"{board} 시험기 {result['builds']}대분" if board else f"시험기 {result['builds']}대분"
    what = "·".join(dict.fromkeys(ln["name"] for ln in buy)) or "부품"
    m = result["money"]
    cur = m["currency"]
    f: dict[str, dict[str, Any]] = {}

    def put(key: str, value: str, holds: list[str]) -> None:
        f[key] = {"label": dict(FORM_FIELDS)[key], "value": value, "holds": [h for h in holds if h]}

    put("title", str(data.get("title") or f"{target} {what} 구매 요청"),
        ["대상 판본이 지금 쓰는 승인 BOM 과 다릅니다." if not result["bom_current"] else "",
         "승인 BOM 이 아니라 직접 올린 BOM 입니다." if data.get("bom_source") == "rows" else ""])
    purpose = str(data.get("purpose") or "").strip()
    put("purpose", purpose, ["" if purpose else "구매 목적(관련 시험 · 사용 목적)을 적어 주세요."])
    cost = next((r for r in maps.get("cost") or [] if str(r.get("project", "")) == project_id), None)
    put("dept", " · ".join(x for x in (str((cost or {}).get("dept_code", "")), str((cost or {}).get("cost_code", ""))) if x),
        ["" if cost else "이 과제의 부서 · 비용 코드가 대응표에 없습니다."])
    basis_holds = sorted({h for ln in result["lines"] for h in ln["holds"] if "ERP" in h or "중복" in h or "나누어" in h or "후보" in h})
    put("basis", (names + ", 재고와 입고 예정 반영" if buy else "부족한 부품이 없습니다.")
        + (f". 최소 주문 때문에 {', '.join(f'{ln['name']} {ln['leftover']}개' for ln in buy if ln['leftover'])}가 남습니다" if any(ln["leftover"] for ln in buy) else ""),
        basis_holds)
    qc = result.get("quote") or {}
    amount_holds = list(qc.get("problems") or [])
    if not result.get("quote"):
        amount_holds.append("견적이 없습니다.")
    elif not m["same_as_quote"]:
        amount_holds.append("구매 제안 수량이 견적 수량과 달라 견적서 합계를 쓸 수 없습니다. 제안 수량으로 다시 견적을 받아 주세요.")
    if any(ln["suggest"] and ln["unit_price"] is None for ln in result["lines"]):
        amount_holds.append("단가가 없는 행이 있습니다.")
    amount = (f"공급가 {won(dec(m['supply']), cur)}, 기재 세액 {won(dec(m['tax']), cur)}, 합계 {won(dec(m['total']), cur)}" if m["total"] is not None
              else (f"공급가 {won(dec(m['supply']), cur)}(세액 · 합계 미확정)" if m["supply"] is not None else ""))
    put("amount", amount, amount_holds)
    due_holds = []
    needed = day(result["needed_by"])
    if not needed:
        due_holds.append("필요일(조립 일정에서 준비 시간을 뺀 날)을 적어 주세요.")
    qdate = day(next((x.get("date") for x in data.get("quotes") or [] if x["id"] == (qc or {}).get("id")), "")) if qc else None
    late = []
    for ln in buy:
        lead = count(ln.get("lead_days"), what="납기", default=None) if str(ln.get("lead_days") or "").strip() else None
        if needed and lead is not None and (qdate or date.today()) + timedelta(days=lead) > needed:
            late.append(ln["name"])
    if late:
        due_holds.append(f"견적 납기가 필요일보다 늦습니다: {', '.join(late)}. 대안 거래처나 일정 조정을 검토해 주세요.")
    put("due", needed.isoformat() if needed else "", due_holds)
    approval = str(data.get("approval_line") or "").strip()
    attach = ["승인 BOM" if data.get("bom_source") != "rows" else "BOM(직접 올림)", *(["견적"] if qc else []), *(["직전 단가 비교표"] if data.get("prev") else [])]
    put("attach", " · ".join(attach) + (f" / 결재선 {approval}" if approval else ""), ["" if approval else "결재선을 적어 주세요(회사 기본 결재선 후보 확인)."])
    # 회사 서식의 필수 칸 대조
    form_id = str(data.get("form_id") or "")
    form_rows = [r for r in maps.get("form") or [] if str(r.get("form_id", "")) == form_id] if form_id else []
    ours = {label.replace(" ", ""): key for key, label in FORM_FIELDS} | {"요청부서": "dept", "비용": "dept", "첨부": "attach", "결재선": "attach", "산출근거": "basis"}
    missing = [str(r.get("field", "")) for r in form_rows if yes(r.get("required")) is not False
               and re.sub(r"[\s·]+", "", str(r.get("field", ""))) not in ours]
    form_holds = [f"회사 서식의 필수 칸을 채우지 못했습니다: {', '.join(missing)}"] if missing else []
    if not form_id:
        form_holds.append("회사 서식을 고르지 않았습니다.")
    elif not form_rows:
        form_holds.append("고른 서식이 서식 대응표에 없습니다.")
    version = next((str(r.get("form_version", "")) for r in form_rows if r.get("form_version")), "")
    body = body_text(result, purpose)
    ready = not form_holds and all(not v["holds"] for v in f.values()) and all(not ln["holds"] for ln in buy)
    return {"fields": [{"key": k, **f[k]} for k, _l in FORM_FIELDS], "body": body, "form_id": form_id, "form_version": version,
            "form_holds": form_holds, "ready": ready}


def body_text(result: Mapping[str, Any], purpose: str) -> str:
    """품의 본문. 계획안 12장 5절의 문안 틀에 계산값만 넣는다."""
    buy = [ln for ln in result["lines"] if ln["suggest"]]
    if not buy:
        return "재고와 입고 예정분으로 필요한 수량이 모두 확보되어 구매할 부품이 없습니다."
    m, cur = result["money"], result["money"]["currency"]
    board = " ".join(x for x in (result["board"], f"{result['board_rev']}판" if result["board_rev"] else "") if x)
    items = "와 ".join(f"{ln['name']} {ln['suggest']}개" for ln in buy) if len(buy) == 2 else ", ".join(f"{ln['name']} {ln['suggest']}개" for ln in buy)
    s = [f"{board + ' ' if board else ''}시험기 {result['builds']}대" + (f"의 {purpose}" if purpose else " 제작") + f"을 위해 {items} 구매를 요청드립니다.",
         "기존 재고와 배정된 입고 예정분을 반영했습니다."]
    left = [ln for ln in buy if ln["leftover"]]
    if left:
        s.append(", ".join(f"{ln['name']}은 최소 주문 단위로 인해 {ln['leftover']}개" for ln in left) + "가 남습니다.")
    if m["total"] is not None:
        s.append(f"총 견적액은 {won(dec(m['total']), cur)}")
    elif m["supply"] is not None:
        s.append(f"공급가는 {won(dec(m['supply']), cur)}(세액 미확정)")
    if m["prev_diff"] is not None and len(s) > 2 and (m["total"] is not None or m["supply"] is not None):
        d = dec(m["prev_diff"]) or ZERO
        s[-1] += ("이며 이전 단가 기준과 공급가가 같습니다." if d == 0 else
                  f"이며 이전 단가 기준 대비 공급가가 {won(abs(d), cur)} {'증가' if d > 0 else '감소'}했습니다.")
    elif m["total"] is not None or m["supply"] is not None:
        s[-1] += "입니다."
    if result.get("two_cases"):
        s.append("입고 예정 일부가 확정되지 않아 지연되는 경우를 기준으로 산출했습니다.")
    return " ".join(s)


# ================================================================ 부분 검수 · 증빙 대조
def receipt_check(result: Mapping[str, Any], receipt: Mapping[str, Any], saved: Optional[Mapping[str, Any]] = None) -> Optional[dict[str, Any]]:
    """발주(저장한 초안 수량) · 입고 · 미입고와, 입고분 공급가 ↔ 매입 증빙 공급가의 차이."""
    got = receipt.get("lines") or {}
    inv = receipt.get("invoice") or {}
    if not got and not inv:
        return None
    base = (saved or {}).get("lines") or {ln["key"]: {"name": ln["name"], "suggest": ln["suggest"], "unit_price": ln["unit_price"]} for ln in result["lines"]}
    rows, recv_sum, notes = [], ZERO, []
    for key, b in base.items():
        if not b.get("suggest"):
            continue
        r = count(got.get(key), what="입고 수량", default=0) or 0
        price = dec(b.get("unit_price"))
        amt = price * r if price is not None else None
        if amt is not None:
            recv_sum += amt
        rows.append({"key": key, "name": b.get("name", key), "ordered": b["suggest"], "received": r, "outstanding": max(0, b["suggest"] - r),
                     "over": max(0, r - b["suggest"]), "supply": _num(amt)})
    for key in got:
        if key not in base:
            notes.append(f"발주에 없는 품목의 입고가 있습니다: {key}")
    if any(x["over"] for x in rows):
        notes.append("발주보다 많이 들어온 품목이 있습니다.")
    inv_supply = dec(inv.get("supply"), what="증빙 공급가")
    diff = inv_supply - recv_sum if inv_supply is not None else None
    if not inv.get("doc_no"):
        notes.append("매입 증빙 번호가 없습니다. 견적서로 증빙을 대신하지 않습니다.")
    if diff:
        notes.append(f"입고분 공급가 {won(recv_sum)}, 증빙 공급가 {won(inv_supply)}로 {won(abs(diff))} 차이가 있습니다. 까닭을 확인해 주세요.")
    return {"rows": rows, "received_supply": _num(recv_sum), "invoice_supply": _num(inv_supply), "diff": _num(diff),
            "invoice": {k: inv.get(k, "") for k in ("vendor", "doc_no", "date", "supply", "tax", "total")}, "notes": notes,
            "complete": all(not x["outstanding"] for x in rows)}


# ================================================================ 내보내기
def export_rows(result: Mapping[str, Any], data: Mapping[str, Any], maps: Mapping[str, list[Mapping[str, Any]]], case_id: str) -> list[list[str]]:
    """이카운트 구매 입력 미리보기(CSV). ERP 단위 수량 · 단가. 사람이 ERP 화면에서 옮겨 적는다."""
    vendor = str(data.get("vendor_code") or "")
    cost = next((r for r in maps.get("cost") or [] if str(r.get("project", "")) == result["project_id"]), {}) or {}
    wh = str(data.get("warehouse") or "")
    head = ["품목코드", "품목명", "수량", "단위", "단가", "공급가액", "창고", "거래처코드", "부서코드", "비용코드", "필요일", "적요"]
    out = [head]
    for ln in result["lines"]:
        if not ln["suggest"]:
            continue
        per = dec(ln["erp"]["per_unit"]) or Decimal(1)
        up = dec(ln["unit_price"])
        out.append([ln["erp"]["code"], ln["erp"]["name"] or ln["name"], ln["erp"]["qty"] or "", ln["erp"]["unit"] or "EA",
                    _num(up * per) if up is not None else "", ln["supply"] or "", wh, vendor, str(cost.get("dept_code", "")),
                    str(cost.get("cost_code", "")), result["needed_by"], f"RD-AX {case_id[:8]} {ln['name']}"])
    return out


def export_csv(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(rows)
    return "\ufeff" + buf.getvalue()


def export_markdown(result: Mapping[str, Any], case: Mapping[str, Any]) -> str:
    form = result["form"]
    lines = [f"# {next(f['value'] for f in form['fields'] if f['key'] == 'title')}", "",
             f"연결 등급 {GRADE['code']} · {GRADE['label']}. {GRADE['text']}", "", "| 칸 | 내용 | 보류 |", "|---|---|---|"]
    for f in form["fields"]:
        lines.append(f"| {f['label']} | {f['value'] or '—'} | {' / '.join(f['holds']) or ''} |")
    lines += ["", "## 본문", "", form["body"], "", "## 수량 대조", "",
              "| 품목 | ERP 코드 | 총소요 | 가용 | 확정 입고 | 순부족 | 구매 제안 | 남는 양 | 단가 | 공급가액 |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for ln in result["lines"]:
        lines.append(f"| {ln['name']} | {ln['erp']['code'] or '코드 없음'} | {ln['gross']} | {ln['available']} | {ln['incoming']['certain']} | {ln['net']} | "
                     f"{ln['suggest']} | {ln['leftover']} | {won(dec(ln['unit_price'])) if ln['unit_price'] else '—'} | {won(dec(ln['supply'])) if ln['supply'] else '—'} |")
    if case.get("external_no"):
        lines += ["", f"ERP 등록 번호 {case['external_no']} (사용자 입력)"]
    return "\n".join(lines) + "\n"


# ================================================================ 저장
_DDL = (
    """CREATE TABLE IF NOT EXISTS erp_map_rows (kind TEXT NOT NULL, seq INTEGER NOT NULL, data_json TEXT NOT NULL,
        PRIMARY KEY (kind, seq))""",
    """CREATE TABLE IF NOT EXISTS erp_map_meta (kind TEXT PRIMARY KEY, version INTEGER NOT NULL, sha256 TEXT NOT NULL DEFAULT '',
        file_name TEXT NOT NULL DEFAULT '', rows INTEGER NOT NULL DEFAULT 0, set_by TEXT NOT NULL, set_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS erp_cases (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL DEFAULT '',
        board_rev TEXT NOT NULL DEFAULT '', baseline_id TEXT NOT NULL DEFAULT '', baseline_print TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, data_json TEXT NOT NULL DEFAULT '{}',
        draft_json TEXT NOT NULL DEFAULT '', draft_by TEXT NOT NULL DEFAULT '', draft_at TEXT NOT NULL DEFAULT '',
        external_no TEXT NOT NULL DEFAULT '', external_by TEXT NOT NULL DEFAULT '', external_at TEXT NOT NULL DEFAULT '',
        external_source TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_by TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_erp_cases_project ON erp_cases(project_id, created_at)",
    # 이카운트 등록 작업. 보내기 전에 남기고, 한 건 · 한 메뉴에 보내는 중 · 완료 · 결과 미확인이 하나를 넘지 않게 막는다
    """CREATE TABLE IF NOT EXISTS erp_jobs (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, case_id TEXT NOT NULL, menu TEXT NOT NULL,
        request_print TEXT NOT NULL, state TEXT NOT NULL, slip_nos TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT '',
        by_email TEXT NOT NULL, at TEXT NOT NULL, resolved_by TEXT NOT NULL DEFAULT '', resolved_at TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '')""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_erp_jobs_live ON erp_jobs(case_id, menu) WHERE state IN ('sending', 'done', 'unknown')",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_erp_cases_external ON erp_cases(external_no) WHERE external_no <> ''",
)
# 구매 건에서 고칠 수 있는 칸. ERP 번호가 붙은 뒤에는 LOCKED 칸을 고치지 않는다
EDITABLE = ("title", "purpose", "builds", "needed_by", "margins", "choose", "names", "quote_id", "form_id", "approval_line", "vendor_code",
            "warehouse", "receipt_invoice")
LOCKED = ("builds", "needed_by", "margins", "choose", "quote_id", "vendor_code", "warehouse", "stock", "incoming", "quotes", "prev", "bom_rows")


def _rowdict(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


class ErpStore:
    def __init__(self, db_path: Path):
        self._db = db_path
        with closing(connect(db_path)) as conn, conn:
            for stmt in _DDL:
                conn.execute(stmt)

    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _rowdict
            return conn.execute(sql, args).fetchall()

    # ------------------------------------------------------------ 회사 대응표
    def maps(self) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = {k: [] for k in MAP_KINDS}
        for r in self._all("SELECT kind, data_json FROM erp_map_rows ORDER BY kind, seq"):
            out.setdefault(r["kind"], []).append(json.loads(r["data_json"]))
        return out

    def map_meta(self) -> dict[str, dict[str, Any]]:
        got = {r["kind"]: r for r in self._all("SELECT * FROM erp_map_meta")}
        return {k: got.get(k) or {"kind": k, "version": 0, "rows": 0, "sha256": "", "file_name": "", "set_by": "", "set_at": ""} for k in MAP_KINDS}

    @retry_locked
    def put_map(self, kind: str, rows: list[Mapping[str, Any]], *, expected_version: int, by: str, sha256: str = "", file_name: str = "") -> dict[str, Any]:
        """회사 대응표 한 종류를 통째로 바꾼다. 판 번호가 다르면 다른 사람이 먼저 바꾼 것이다."""
        if kind not in MAP_KINDS:
            raise ValueError("모르는 대응표입니다.")
        clean = validate_map(kind, rows)
        with closing(connect(self._db)) as conn, conn:
            cur = conn.execute("SELECT version FROM erp_map_meta WHERE kind=?", (kind,)).fetchone()
            now_v = int(cur[0]) if cur else 0
            if now_v != int(expected_version):
                raise ErpConflict(f"{TABLES[kind]['label']} 대응표를 그 사이 다른 사람이 바꿨습니다. 다시 불러 확인해 주세요.")
            conn.execute("DELETE FROM erp_map_rows WHERE kind=?", (kind,))
            conn.executemany("INSERT INTO erp_map_rows (kind, seq, data_json) VALUES (?,?,?)",
                             [(kind, i, json.dumps(r, ensure_ascii=False)) for i, r in enumerate(clean)])
            conn.execute("INSERT INTO erp_map_meta (kind, version, sha256, file_name, rows, set_by, set_at) VALUES (?,?,?,?,?,?,?) "
                         "ON CONFLICT(kind) DO UPDATE SET version=excluded.version, sha256=excluded.sha256, file_name=excluded.file_name, "
                         "rows=excluded.rows, set_by=excluded.set_by, set_at=excluded.set_at",
                         (kind, now_v + 1, sha256, file_name[:200], len(clean), by, _now()))
        return self.map_meta()[kind]

    # ------------------------------------------------------------ 구매 건
    @staticmethod
    def _out(r: Mapping[str, Any]) -> dict[str, Any]:
        return {**{k: r[k] for k in ("id", "project_id", "board", "board_rev", "baseline_id", "baseline_print", "title", "version", "draft_by",
                                     "draft_at", "external_no", "external_by", "external_at", "external_source", "created_by", "created_at", "updated_by", "updated_at")},
                "data": json.loads(r["data_json"] or "{}"), "draft": json.loads(r["draft_json"]) if r["draft_json"] else None}

    def cases(self, project_id: str) -> list[dict[str, Any]]:
        return [self._out(r) for r in self._all("SELECT * FROM erp_cases WHERE project_id=? ORDER BY created_at DESC, rowid DESC", (project_id,))]

    def case(self, project_id: str, case_id: str) -> Optional[dict[str, Any]]:
        rows = self._all("SELECT * FROM erp_cases WHERE project_id=? AND id=?", (project_id, case_id))
        return self._out(rows[0]) if rows else None

    @retry_locked
    def create(self, project_id: str, *, by: str, board: str = "", board_rev: str = "", baseline_id: str = "", baseline_print: str = "",
               data: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
        cid, now = uuid.uuid4().hex, _now()
        body = dict(data or {})
        with closing(connect(self._db)) as conn, conn:
            conn.execute("INSERT INTO erp_cases (id, project_id, board, board_rev, baseline_id, baseline_print, title, data_json, created_by, created_at, "
                         "updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (cid, project_id, board, board_rev, baseline_id, baseline_print, str(body.get("title") or "")[:200],
                          json.dumps(body, ensure_ascii=False), by, now, by, now))
        return self.case(project_id, cid)  # type: ignore[return-value]

    @retry_locked
    def update(self, project_id: str, case_id: str, *, expected_version: int, by: str, changes: Mapping[str, Any]) -> dict[str, Any]:
        cur = self.case(project_id, case_id)
        if not cur:
            raise KeyError(case_id)
        if cur["version"] != int(expected_version):
            raise ErpConflict("이 구매 건을 그 사이 다른 사람이 바꿨습니다. 다시 불러 확인해 주세요.")
        if cur["external_no"] and any(k in LOCKED for k in changes):
            raise ErpConflict("ERP 번호가 붙은 건은 수량 · 금액을 고치지 않습니다. 회사 정정 절차를 따르고 새 구매 건을 열어 주세요.")
        data = {**cur["data"], **changes}
        with closing(connect(self._db)) as conn, conn:
            n = conn.execute("UPDATE erp_cases SET data_json=?, title=?, version=version+1, updated_by=?, updated_at=? WHERE id=? AND version=?",
                             (json.dumps(data, ensure_ascii=False), str(data.get("title") or "")[:200], by, _now(), case_id, cur["version"])).rowcount
        if not n:
            raise ErpConflict("이 구매 건을 그 사이 다른 사람이 바꿨습니다. 다시 불러 확인해 주세요.")
        return self.case(project_id, case_id)  # type: ignore[return-value]

    @retry_locked
    def save_draft(self, project_id: str, case_id: str, *, expected_version: int, by: str, snap: Mapping[str, Any]) -> dict[str, Any]:
        cur = self.case(project_id, case_id)
        if not cur:
            raise KeyError(case_id)
        if cur["external_no"]:
            raise ErpConflict("ERP 번호가 붙은 건의 초안은 다시 저장하지 않습니다.")
        with closing(connect(self._db)) as conn, conn:
            n = conn.execute("UPDATE erp_cases SET draft_json=?, draft_by=?, draft_at=?, version=version+1, updated_by=?, updated_at=? WHERE id=? AND version=?",
                             (json.dumps(snap, ensure_ascii=False), by, _now(), by, _now(), case_id, int(expected_version))).rowcount
        if not n:
            raise ErpConflict("이 구매 건을 그 사이 다른 사람이 바꿨습니다. 다시 불러 확인해 주세요.")
        return self.case(project_id, case_id)  # type: ignore[return-value]

    @retry_locked
    def set_external(self, project_id: str, case_id: str, *, expected_version: int, by: str, number: str, source: str = "user") -> dict[str, Any]:
        """사람이 ERP 에서 등록한 번호를 적는다. 같은 번호가 다른 건에 있으면 막는다(중복 등록 의심)."""
        number = re.sub(r"\s+", " ", str(number or "")).strip()[:60]
        if not number:
            raise ValueError("ERP 등록 번호를 적어 주세요.")
        cur = self.case(project_id, case_id)
        if not cur:
            raise KeyError(case_id)
        if not cur["draft"]:
            raise ErpConflict("초안을 저장한 뒤에 ERP 번호를 연결할 수 있습니다.")
        if cur["external_no"]:
            raise ErpConflict(f"이미 ERP 번호 {cur['external_no']}가 연결돼 있습니다. 정정은 회사 절차로 새 건을 여세요.")
        other = self._all("SELECT id, project_id FROM erp_cases WHERE external_no=?", (number,))
        if other:
            raise ErpConflict("같은 ERP 번호가 다른 구매 건에 이미 연결돼 있습니다. 중복 등록이 아닌지 확인해 주세요.")
        with closing(connect(self._db)) as conn, conn:
            n = conn.execute("UPDATE erp_cases SET external_no=?, external_by=?, external_at=?, external_source=?, version=version+1, updated_by=?, "
                             "updated_at=? WHERE id=? AND version=?", (number, by, _now(), source, by, _now(), case_id, int(expected_version))).rowcount
        if not n:
            raise ErpConflict("이 구매 건을 그 사이 다른 사람이 바꿨습니다. 다시 불러 확인해 주세요.")
        return self.case(project_id, case_id)  # type: ignore[return-value]

    # ------------------------------------------------------------ 이카운트 등록 작업
    def jobs(self, case_id: str) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM erp_jobs WHERE case_id=? ORDER BY at DESC", (case_id,))

    @retry_locked
    def job_begin(self, project_id: str, case_id: str, menu: str, *, request_print: str, by: str, mode: str) -> str:
        """보내기 전에 작업을 남긴다. 같은 건 · 같은 메뉴에 보내는 중 · 완료 · 결과 미확인 작업이 있으면 막는다."""
        live = [j for j in self.jobs(case_id) if j["menu"] == menu and j["state"] in ("sending", "done", "unknown")]
        if live:
            j = live[0]
            raise ErpConflict({"sending": "이미 보내는 중입니다.", "done": f"이미 등록했습니다(전표 {j['slip_nos'] or '번호 미상'}).",
                               "unknown": "앞선 등록의 결과를 아직 모릅니다. 이카운트에서 확인한 뒤 결과를 적어 주세요. 그 전에는 다시 보내지 않습니다."}[j["state"]])
        jid = uuid.uuid4().hex
        try:
            with closing(connect(self._db)) as conn, conn:
                conn.execute("INSERT INTO erp_jobs (id, project_id, case_id, menu, request_print, state, mode, by_email, at) VALUES (?,?,?,?,?,?,?,?,?)",
                             (jid, project_id, case_id, menu, request_print, "sending", mode, by, _now()))
        except Exception as exc:  # noqa: BLE001 — 동시에 두 번 누르면 색인이 막는다
            if "UNIQUE" in str(exc):
                raise ErpConflict("이미 보내는 중입니다.") from exc
            raise
        return jid

    @retry_locked
    def job_end(self, job_id: str, state: str, *, slip_nos: Iterable[str] = (), error: str = "") -> None:
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE erp_jobs SET state=?, slip_nos=?, error=? WHERE id=?", (state, ",".join(slip_nos), error[:500], job_id))

    @retry_locked
    def job_resolve(self, case_id: str, job_id: str, *, registered: bool, slip_no: str, by: str, note: str = "") -> dict[str, Any]:
        """결과 미확인 작업을 사람이 이카운트에서 보고 정리한다. 등록됐으면 전표 번호를, 아니면 실패로 닫아 다시 보낼 수 있게 한다."""
        j = next((x for x in self.jobs(case_id) if x["id"] == job_id), None)
        if not j:
            raise KeyError(job_id)
        if j["state"] != "unknown":
            raise ErpConflict("결과 미확인 작업만 정리할 수 있습니다.")
        if registered and not slip_no.strip():
            raise ValueError("이카운트에서 확인한 전표 번호를 적어 주세요.")
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE erp_jobs SET state=?, slip_nos=?, resolved_by=?, resolved_at=?, note=? WHERE id=?",
                         ("done" if registered else "failed", slip_no.strip()[:60], by, _now(), note[:300], job_id))
        return next(x for x in self.jobs(case_id) if x["id"] == job_id)

    def same_quote_elsewhere(self, project_id: str, case_id: str, sha256: str) -> list[str]:
        out = []
        for c in self.cases(project_id):
            if c["id"] != case_id and any(q.get("sha256") == sha256 for q in c["data"].get("quotes") or []):
                out.append(c["title"] or c["id"][:8])
        return out


# ================================================================ 표 → 구매 건 자료
def validate_map(kind: str, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """회사 대응표 행을 정리한다. 품목은 열쇠를 붙이고, 환산 수량은 양수인지 본다. 같은 열쇠 · 같은 코드가 두 번이면 막는다."""
    out, seen = [], set()
    for i, r in enumerate(rows, 1):
        r = {k: str(v).strip() for k, v in r.items() if v is not None}
        if kind == "item":
            k = key_of(r)
            if not k or not r.get("erp_code"):
                raise ValueError(f"품목 대응표 {i}번째 줄에 품번이나 품목코드가 없습니다.")
            per = dec(r.get("per_unit"), what="환산 수량")
            if per is not None and per <= 0:
                raise ValueError(f"품목 대응표 {i}번째 줄의 환산 수량은 0보다 커야 합니다.")
            if (k, r["erp_code"]) in seen:
                raise ValueError(f"품목 대응표에 같은 품번 · 품목코드가 두 번 있습니다({split_key(k)['mpn']} · {r['erp_code']}).")
            seen.add((k, r["erp_code"]))
            r["part_key"] = k
        elif kind == "warehouse" and not r.get("warehouse"):
            raise ValueError(f"창고 대응표 {i}번째 줄에 창고 코드가 없습니다.")
        out.append(r)
    return out


def case_table(kind: str, rows: list[Mapping[str, Any]], *, file_sha: str = "", file_name: str = "", as_of: str = "",
               header: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """구매 건에 붙일 표 → 구매 건 자료의 바뀔 칸. 숫자는 여기서 한 번 읽어 잘못된 값을 먼저 알린다."""
    if kind == "stock":
        for r in rows:
            dec(r.get("on_hand"), what="실재고"), dec(r.get("reserved"), what="예약"), dec(r.get("available"), what="가용")
        when = as_of or next((str(r.get("as_of")) for r in rows if r.get("as_of")), "")
        if not when:
            raise ValueError("재고 조회 시각을 적어 주세요. 시각 없는 재고로는 계산하지 않습니다.")
        return {"stock": {"rows": rows, "as_of": when, "source_available": bool((header or {}).get("source_available")), "sha256": file_sha, "file_name": file_name}}
    if kind == "incoming":
        for r in rows:
            dec(r.get("qty"), what="입고 예정 수량")
        return {"incoming": rows}
    if kind == "quote":
        h = dict(header or {})
        for r in rows:
            quote_price(r), count(r.get("qty"), what="견적 수량")
        qid = (file_sha or hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest())[:16]
        return {"quote": {"id": qid, "sha256": file_sha, "file_name": file_name, "lines": rows,
                          **{k: str(h.get(k, "") or "") for k in ("vendor", "vendor_code", "quote_no", "rev", "date", "currency", "supply_total", "tax",
                                                                  "shipping", "total")},
                          "tax_included": bool(h.get("tax_included")), "shipping_included": bool(h.get("shipping_included"))}}
    if kind == "prev":
        return {"prev": rows}
    if kind == "bom":
        return {"bom_rows": rows, "bom_source": "rows"}
    if kind == "receipt":
        got: dict[str, int] = {}
        for r in rows:
            k = key_of(r) or str(r.get("erp_code", ""))
            got[k] = got.get(k, 0) + (count(r.get("received"), what="입고 수량", default=0) or 0)
        return {"receipt_lines": got}
    raise ValueError("모르는 표 종류입니다.")


def receipt_keys(got: Mapping[str, int], result: Mapping[str, Any]) -> dict[str, int]:
    """입고표가 ERP 품목코드로 왔으면 품번 열쇠로 바꾼다."""
    by_code = {ln["erp"]["code"]: ln["key"] for ln in result["lines"] if ln["erp"]["code"]}
    out: dict[str, int] = {}
    for k, v in got.items():
        kk = by_code.get(k, k)
        out[kk] = out.get(kk, 0) + v
    return out


def merge_quote(quotes: list[Mapping[str, Any]], q: Mapping[str, Any]) -> tuple[list[dict[str, Any]], str]:
    """같은 파일 지문이거나 같은 거래처 · 견적번호 · 개정판이면 새로 쌓지 않고 바꾼다. 같은 금액만으로는 묶지 않는다."""
    out, note = [dict(x) for x in quotes], ""
    for i, x in enumerate(out):
        same_file = q.get("sha256") and x.get("sha256") == q.get("sha256")
        same_no = q.get("quote_no") and x.get("quote_no") == q.get("quote_no") and x.get("vendor") == q.get("vendor") and x.get("rev", "") == q.get("rev", "")
        if same_file or same_no:
            out[i] = {**dict(q), "id": x["id"]}
            note = "같은 견적 파일입니다. 새로 쌓지 않았습니다." if same_file else "같은 거래처 · 견적번호 · 개정판이라 기존 견적을 바꿨습니다."
            return out, note
    out.append(dict(q))
    return out, note
