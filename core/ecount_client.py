"""Engine 4.22.0: 이카운트 Open API 연결 (통합 실행계획안 12장 2 · 6 · 7절, ERP-01, ADR 076).

구매 품의(core/erp_purchase.py)가 이카운트의 품목 · 창고별 재고 · 발주서를 읽고, 사람이 승인한 구매 전표만 「구매 입력」으로 등록한다.

- 공개 안내로 확인한 범위: 품목 조회, 재고현황 조회, 창고별 재고현황 조회, 발주서 조회, 구매 입력(https://www.ecount.com/kr/ecount/product/erp_open-api).
  품의 · 결재 API 는 공개 목록에 없다. 품의서는 초안으로 만들고 결재는 이카운트에서 한다.
- 주소 · 요청 칸 · 응답 칸은 로그인한 사람만 보는 매뉴얼에 있다. 아래 PATHS 와 칸 이름은 흔히 쓰는 V2 형식으로 넣어 둔 것이며 회사 매뉴얼로 확인해야 한다.
  서버 설정 ECOUNT_PATHS(JSON)로 주소를 바꿀 수 있다. 응답 칸은 여러 이름 후보를 차례로 찾는다.
- 기본은 테스트 서버(sboapi)다. 실서버는 ECOUNT_MODE=live 로만 연다. 등록(쓰기)은 ECOUNT_WRITE=1 일 때만 열린다.
- 인증키는 서버 환경 변수에서만 읽는다. 화면 · 로그 · 오류 글 · 저장소에 인증키와 세션 값을 남기지 않는다.
- 등록은 건마다 내부 작업 번호를 먼저 남긴다. 응답이 끊기면 「결과 미확인」으로 두고 자동으로 다시 보내지 않는다.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

import httpx

PATHS: dict[str, str] = {
    "zone": "/OAPI/V2/Zone",
    "login": "/OAPI/V2/OAPILogin",
    "products": "/OAPI/V2/InventoryBasic/GetBasicProductsList",
    "stock": "/OAPI/V2/InventoryBalance/GetListInventoryBalanceStatus",
    "stock_by_wh": "/OAPI/V2/InventoryBalance/GetListInventoryBalanceStatusByLocation",
    "orders": "/OAPI/V2/Purchases/GetPurchasesOrderList",
    "purchase": "/OAPI/V2/Purchases/SavePurchases",
}
MENU_KO = {"products": "품목 조회", "stock": "재고현황 조회", "stock_by_wh": "창고별 재고현황 조회", "orders": "발주서 조회", "purchase": "구매 입력"}
# 응답 칸 이름 후보(앞에서부터 찾는다)
F = {
    "code": ("PROD_CD", "ProdCd", "PRODUCT_CD"), "name": ("PROD_DES", "ProdDes", "PRODUCT_DES"), "spec": ("SIZE_DES", "SizeDes", "SPEC"),
    "unit": ("UNIT", "Unit"), "wh": ("WH_CD", "WhCd"), "wh_name": ("WH_DES", "WhDes"), "qty": ("BAL_QTY", "BalQty", "QTY"),
    "order_no": ("ORD_NO", "OrdNo", "SLIP_NO", "DOC_NO"), "order_date": ("ORD_DATE", "IO_DATE"), "due": ("TIME_DATE", "DUE_DATE", "DLV_DATE"),
    "order_qty": ("QTY", "ORD_QTY"), "rest_qty": ("REMAIN_QTY", "NOT_IN_QTY", "REST_QTY"), "cust": ("CUST", "CUST_CD"),
}
TIMEOUT = 20.0


class EcountError(Exception):
    """이카운트가 거절했거나 연결하지 못했다. 글에 인증키 · 세션 값은 넣지 않는다."""

    def __init__(self, text: str, *, code: str = "", unknown: bool = False):
        super().__init__(text)
        self.code = code
        self.unknown = unknown  # 보냈는지 모른다(응답 끊김). 다시 보내면 안 된다


@dataclass
class EcountConfig:
    com_code: str = ""
    user_id: str = ""
    api_key: str = field(default="", repr=False)
    zone: str = ""
    mode: str = "test"  # test | live
    write: bool = False
    lan: str = "ko-KR"
    paths: dict[str, str] = field(default_factory=lambda: dict(PATHS))
    base_url: str = ""  # 시험용: 정해지면 이 주소 하나로 모두 보낸다

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "EcountConfig":
        e = os.environ if env is None else env
        paths = dict(PATHS)
        try:
            extra = json.loads(e.get("ECOUNT_PATHS", "") or "{}")
            paths.update({k: str(v) for k, v in extra.items() if k in PATHS and str(v).startswith("/")})
        except (json.JSONDecodeError, AttributeError):
            pass
        return cls(com_code=e.get("ECOUNT_COM_CODE", "").strip(), user_id=e.get("ECOUNT_USER_ID", "").strip(),
                   api_key=e.get("ECOUNT_API_CERT_KEY", "").strip(), zone=e.get("ECOUNT_ZONE", "").strip().upper(),
                   mode="live" if e.get("ECOUNT_MODE", "").strip().lower() == "live" else "test",
                   write=e.get("ECOUNT_WRITE", "").strip().lower() in ("1", "true", "yes", "on"),
                   lan=e.get("ECOUNT_LAN", "ko-KR").strip() or "ko-KR", paths=paths, base_url=e.get("ECOUNT_BASE_URL", "").strip().rstrip("/"))

    @property
    def ready(self) -> bool:
        return bool(self.com_code and self.user_id and self.api_key)

    def missing(self) -> list[str]:
        return [n for n, v in (("ECOUNT_COM_CODE", self.com_code), ("ECOUNT_USER_ID", self.user_id), ("ECOUNT_API_CERT_KEY", self.api_key)) if not v]

    def public(self) -> dict[str, Any]:
        """화면에 보일 수 있는 것만. 인증키는 있는지만."""
        return {"configured": self.ready, "missing": self.missing(), "mode": self.mode, "mode_label": "실서버" if self.mode == "live" else "테스트 서버",
                "write": self.write, "zone": self.zone, "com_code": self.com_code, "user_id": self.user_id, "key_set": bool(self.api_key),
                "paths": self.paths}


def _pick(row: Mapping[str, Any], names: tuple[str, ...]) -> str:
    for n in names:
        if n in row and row[n] not in (None, ""):
            return str(row[n]).strip()
    return ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EcountClient:
    def __init__(self, config: EcountConfig, *, transport: Optional[httpx.BaseTransport] = None):
        self.cfg = config
        self._transport = transport
        self._lock = threading.Lock()
        self._session = ""
        self._session_at = 0.0
        self.last_ok = ""
        self.last_error = ""

    # ------------------------------------------------------------ 주소
    def _host(self, zone: str = "") -> str:
        if self.cfg.base_url:
            return self.cfg.base_url
        z = (zone or self.cfg.zone).lower()
        prefix = "sboapi" if self.cfg.mode == "test" else "oapi"
        return f"https://{prefix}{z}.ecount.com"

    def _post(self, url: str, body: Mapping[str, Any], *, write: bool = False) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=TIMEOUT, transport=self._transport) as c:
                r = c.post(url, json=body)
        except (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.ReadError) as exc:
            raise EcountError("이카운트 응답이 끊겼습니다." + (" 등록됐는지 알 수 없어 다시 보내지 않습니다." if write else ""), unknown=write) from exc
        except httpx.HTTPError as exc:
            raise EcountError("이카운트에 연결하지 못했습니다.") from exc
        if r.status_code >= 500 and write:
            raise EcountError(f"이카운트 서버 오류({r.status_code}). 등록됐는지 알 수 없어 다시 보내지 않습니다.", unknown=True)
        try:
            data = r.json()
        except ValueError as exc:
            raise EcountError(f"이카운트 응답을 읽지 못했습니다({r.status_code}).", unknown=write) from exc
        status = str(data.get("Status", r.status_code))
        if status != "200":
            err = data.get("Error") or {}
            msg = str(err.get("Message") or data.get("Message") or "이카운트가 요청을 거절했습니다.")
            raise EcountError(_scrub(msg, self.cfg), code=str(err.get("Code") or status))
        return data

    # ------------------------------------------------------------ 로그인
    def zone(self) -> str:
        if self.cfg.zone:
            return self.cfg.zone
        host = self.cfg.base_url or "https://oapi.ecount.com"
        data = self._post(host + self.cfg.paths["zone"], {"COM_CODE": self.cfg.com_code})
        z = str(((data.get("Data") or {}).get("ZONE")) or "").upper()
        if not re.fullmatch(r"[A-Z0-9]{1,3}", z):
            raise EcountError("이카운트 회사코드로 접속 지역(ZONE)을 찾지 못했습니다.")
        self.cfg.zone = z
        return z

    def login(self, *, force: bool = False) -> str:
        with self._lock:
            if self._session and not force and time.time() - self._session_at < 20 * 60:
                return self._session
            if not self.cfg.ready:
                raise EcountError("이카운트 연결 설정이 비어 있습니다: " + ", ".join(self.cfg.missing()))
            z = self.zone()
            data = self._post(self._host(z) + self.cfg.paths["login"], {"COM_CODE": self.cfg.com_code, "USER_ID": self.cfg.user_id,
                                                                         "API_CERT_KEY": self.cfg.api_key, "LAN_TYPE": self.cfg.lan, "ZONE": z})
            d = data.get("Data") or {}
            sid = str(((d.get("Datas") or {}).get("SESSION_ID")) or d.get("SESSION_ID") or "")
            if not sid:
                raise EcountError("이카운트 로그인 응답에 세션이 없습니다. 인증키와 사용자 ID 를 확인해 주세요.")
            self._session, self._session_at = sid, time.time()
            return sid

    def call(self, menu: str, body: Mapping[str, Any], *, write: bool = False) -> dict[str, Any]:
        if write and not self.cfg.write:
            raise EcountError("이카운트 등록이 꺼져 있습니다(ECOUNT_WRITE). 관리자가 켜야 합니다.")
        for attempt in (0, 1):
            sid = self.login(force=attempt == 1)
            url = f"{self._host()}{self.cfg.paths[menu]}?SESSION_ID={sid}"
            try:
                data = self._post(url, body, write=write)
                self.last_ok, self.last_error = _now(), ""
                return data
            except EcountError as exc:
                # 세션 만료만 한 번 다시 로그인한다. 쓰기에서 결과를 모르는 경우는 다시 보내지 않는다
                if attempt == 0 and not exc.unknown and re.search(r"session|세션|로그인", str(exc), re.I):
                    continue
                self.last_error = str(exc)
                raise
        raise EcountError("이카운트 요청에 실패했습니다.")

    # ------------------------------------------------------------ 조회
    @staticmethod
    def _rows(data: Mapping[str, Any]) -> list[dict[str, Any]]:
        d = data.get("Data") or {}
        rows = d.get("Result") if isinstance(d, dict) else d
        if isinstance(rows, dict):
            rows = rows.get("Datas") or rows.get("Result") or []
        return [r for r in (rows or []) if isinstance(r, dict)]

    def products(self, codes: Optional[list[str]] = None) -> list[dict[str, Any]]:
        body = {"PROD_CD": "∬".join(codes)} if codes else {}
        return [{"erp_code": _pick(r, F["code"]), "erp_name": _pick(r, F["name"]), "spec": _pick(r, F["spec"]), "unit": _pick(r, F["unit"])}
                for r in self._rows(self.call("products", body))]

    def stock_by_warehouse(self, codes: list[str], base_date: str) -> list[dict[str, Any]]:
        """창고별 재고. 이카운트 재고현황은 예약량을 주지 않으므로 reserved 는 비운다(가용이 아니라 실재고로 읽는다)."""
        rows = []
        for code in codes:
            data = self.call("stock_by_wh", {"BASE_DATE": base_date, "PROD_CD": code})
            for r in self._rows(data):
                rows.append({"erp_code": _pick(r, F["code"]) or code, "warehouse": _pick(r, F["wh"]), "warehouse_name": _pick(r, F["wh_name"]),
                             "on_hand": _pick(r, F["qty"]) or "0", "reserved": ""})
        return rows

    def open_orders(self, date_from: str, date_to: str) -> list[dict[str, Any]]:
        """발주서. 남은 수량 칸이 있으면 그것을, 없으면 주문 수량을 미입고로 본다. 이 건 배정과 확정 여부는 사람이 정한다."""
        data = self.call("orders", {"BASE_DATE_FROM": date_from, "BASE_DATE_TO": date_to})
        out = []
        for r in self._rows(data):
            rest = _pick(r, F["rest_qty"])
            out.append({"erp_code": _pick(r, F["code"]), "order_no": _pick(r, F["order_no"]), "qty": rest or _pick(r, F["order_qty"]),
                        "due": _iso(_pick(r, F["due"])), "vendor_code": _pick(r, F["cust"]), "state": "", "assigned": "", "source": "ecount"})
        return [o for o in out if o["erp_code"]]

    # ------------------------------------------------------------ 입력
    def save_purchase(self, lines: list[Mapping[str, Any]]) -> dict[str, Any]:
        """구매 입력. 응답의 성공 · 실패 건수와 전표 번호를 돌려준다."""
        data = self.call("purchase", {"PurchasesList": [{"BulkDatas": dict(ln)} for ln in lines]}, write=True)
        d = data.get("Data") or {}
        ok, fail = int(d.get("SuccessCnt") or 0), int(d.get("FailCnt") or 0)
        slips = d.get("SlipNos") or []
        details = [str(x.get("TotalError") or x.get("Errors") or "") for x in d.get("ResultDetails") or [] if isinstance(x, dict) and not x.get("IsSuccess", True)]
        if fail or not ok:
            raise EcountError("이카운트가 구매 입력을 받지 않았습니다. " + _scrub("; ".join(d for d in details if d)[:300], self.cfg), code="rejected")
        return {"success": ok, "slip_nos": [str(s) for s in slips], "at": _now()}


def _iso(text: str) -> str:
    s = re.sub(r"\D", "", text or "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 else ""


def _scrub(text: str, cfg: EcountConfig) -> str:
    """오류 글에 인증키 · 세션이 섞여 오면 지운다."""
    out = str(text or "")
    if cfg.api_key:
        out = out.replace(cfg.api_key, "***")
    return re.sub(r"(SESSION_ID=)[^&\s]+", r"\1***", out)


def purchase_lines(result: Mapping[str, Any], receipt: Mapping[str, Any], data: Mapping[str, Any], *, io_date: str, case_id: str) -> list[dict[str, Any]]:
    """검수한 수량으로 구매 입력 행을 만든다. 발주 수량이 아니라 입고 수량이다. 단가 · 수량은 ERP 단위로 바꾼다."""
    by_key = {ln["key"]: ln for ln in result["lines"]}
    out, ser = [], 0
    for r in receipt["rows"]:
        if not r["received"]:
            continue
        ln = by_key.get(r["key"])
        if not ln or not ln["erp"]["code"]:
            raise ValueError(f"{r['name']}의 ERP 품목코드가 연결되지 않았습니다.")
        per = float(ln["erp"]["per_unit"] or 1)
        qty = r["received"] / per
        if qty != int(qty):
            raise ValueError(f"{r['name']} 입고 수량 {r['received']}개가 ERP 단위로 나누어떨어지지 않습니다.")
        price = ln["unit_price"]
        if price is None:
            raise ValueError(f"{r['name']}의 단가가 없습니다.")
        ser += 1
        out.append({"IO_DATE": io_date.replace("-", ""), "UPLOAD_SER_NO": str(ser), "CUST": str(data.get("vendor_code") or ""),
                    "WH_CD": str(data.get("warehouse") or ""), "PROD_CD": ln["erp"]["code"], "QTY": str(int(qty)),
                    "PRICE": _fmt(float(price) * per), "SUPPLY_AMT": r["supply"] or "", "REMARKS": f"RD-AX {case_id[:8]}"})
    if not out:
        raise ValueError("입고 수량이 있는 행이 없습니다.")
    return out


def _fmt(x: float) -> str:
    return str(int(x)) if x == int(x) else f"{x:.4f}".rstrip("0")
