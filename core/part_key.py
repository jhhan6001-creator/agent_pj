"""Engine 4.22.0: 부품을 가리키는 공통 품번 열쇠 (통합 실행계획안 12장 3절 · 13장 ERP-01, ADR 076).

구매 대응표(core/erp_purchase.py)와 팀 부품 대장(HW-01)이 같은 부품을 같은 글자로 가리키게 하는 약속이다.
열쇠는 「제조사|완전한 품번」이고, 포장이 적혀 있으면 「|포장」을 덧붙인다.

- 품번은 글자를 고치지 않는다. 전각 · 반각과 대소문자, 앞뒤와 가운데 공백만 맞춘다. 하이픈 · 점 · 슬래시는 품번의 일부로 남긴다.
- 제조사는 대소문자 · 문장부호와 흔한 법인 꼬리말(Inc, Co., Ltd …)만 지운다. 다른 이름(약칭 · 인수 전 이름)을 같은 회사로 추정하지 않는다.
- 포장은 릴 · 컷 테이프 · 트레이 · 튜브 · 벌크 다섯 가지로 맞추고, 그 밖의 글자는 그대로 둔다.
- 제조사를 모르면 「?」로 둔다. 같은 품번의 다른 제조사 행과 이어 붙이지 않고, 대조할 때 후보로만 보인다.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Mapping

UNKNOWN = "?"
SEP = "|"
_SUFFIX = re.compile(r"(INCORPORATED|INC|CORPORATION|CORP|COMPANY|CO|LIMITED|LTD|LLC|GMBH|AG|SA|BV|PLC|KK|주식회사|유한회사)$")
PACKAGES = {
    "REEL": ("reel", "tr", "tapereel", "tapeandreel", "tapenreel", "tnr", "릴", "테이프릴"),
    "CUT": ("ct", "cuttape", "cut", "컷테이프", "커트테이프"),
    "TRAY": ("tray", "트레이"),
    "TUBE": ("tube", "튜브"),
    "BULK": ("bulk", "bag", "벌크", "봉지"),
}
_PACK = {a: k for k, names in PACKAGES.items() for a in names}


def _nfkc(text: Any) -> str:
    return unicodedata.normalize("NFKC", str(text or "")).strip()


def norm_mpn(text: Any) -> str:
    """「 lm358 dr 」 → 「LM358DR」. 문장부호는 지우지 않는다(「LM358-DR」과 「LM358DR」은 다른 품번일 수 있다)."""
    return re.sub(r"\s+", "", _nfkc(text)).upper()


def norm_maker(text: Any) -> str:
    """「Texas Instruments, Inc.」 → 「TEXASINSTRUMENTS」. 비면 「?」."""
    s = re.sub(r"[^0-9A-Z가-힣]+", "", _nfkc(text).upper())
    prev = None
    while s and s != prev:
        prev, s = s, _SUFFIX.sub("", s)
    return s or UNKNOWN


def norm_package(text: Any) -> str:
    raw = _nfkc(text)
    if not raw:
        return ""
    return _PACK.get(re.sub(r"[^0-9a-z가-힣]+", "", raw.lower()), re.sub(r"\s+", "", raw).upper())


def part_key(manufacturer: Any, mpn: Any, package: Any = "") -> str:
    """제조사 · 품번 · 포장 → 열쇠. 품번이 비면 빈 글(열쇠를 만들지 않는다)."""
    m = norm_mpn(mpn)
    if not m:
        return ""
    pack = norm_package(package)
    return SEP.join([norm_maker(manufacturer), m, *([pack] if pack else [])])


def split_key(key: str) -> dict[str, str]:
    parts = (key or "").split(SEP)
    return {"maker": parts[0] if parts else "", "mpn": parts[1] if len(parts) > 1 else "", "package": parts[2] if len(parts) > 2 else ""}


def key_of(row: Mapping[str, Any]) -> str:
    """행에 열쇠가 있으면 그대로, 없으면 제조사 · 품번 · 포장 칸으로 만든다."""
    if row.get("part_key"):
        k = str(row["part_key"])
        p = split_key(k)
        return part_key(p["maker"] if p["maker"] != UNKNOWN else "", p["mpn"], p["package"])
    return part_key(row.get("manufacturer", ""), row.get("mpn", ""), row.get("package", ""))


def same_part(a: str, b: str) -> str:
    """두 열쇠의 관계: 「same」(같음) · 「package」(포장만 없거나 다름) · 「maker?」(한쪽 제조사 모름) · 「」(다른 부품)."""
    pa, pb = split_key(a), split_key(b)
    if not pa["mpn"] or pa["mpn"] != pb["mpn"]:
        return ""
    if pa["maker"] != pb["maker"]:
        return "maker?" if UNKNOWN in (pa["maker"], pb["maker"]) else ""
    return "same" if pa["package"] == pb["package"] else "package"
