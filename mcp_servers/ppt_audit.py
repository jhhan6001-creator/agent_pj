"""코어 PR 4 · Vision 호출 전 0토큰 결정적 PPTX 감사.

1. OOXML AABB 겹침 행렬: 내용 도형(글자 · 그림 · 표 · 차트) 쌍의 EMU 바운딩 박스 교차 면적 > 0 검출, 슬라이드 밖 이탈 검출.
2. TrueType 실측 넘침: PIL `ImageFont.truetype` 로 실제 글꼴 폭을 재서 줄바꿈 높이를 계산한다.
   한글 글꼴(맑은 고딕 · 나눔고딕 · Noto CJK)을 찾지 못하면 글자 폭 추정식으로 계산하고 `method="heuristic"` 으로 밝힌다.
3. 수치 · 판정 근거 감사: 슬라이드의 (수치, 단위)와 PASS/합격 표현을 그 장에 묶인 측정 그림의 측정값과 대조한다.
4. 렌더 PNG 빈 장 검출: 그레이스케일 표준편차 ≤ 5 이면 빈 장.

모두 LLM 을 부르지 않는다.
"""
from __future__ import annotations

import glob
import math
import os
import re
import sys
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Optional

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

EMU_PER_PT = 12700
DEFAULT_LR_MARGIN = 91440   # 0.1 inch (python-pptx · PowerPoint 기본)
DEFAULT_TB_MARGIN = 45720   # 0.05 inch
LINE_FACTOR = 1.2
OVERFLOW_SLACK = 1.02
BLANK_STD = 5.0


# ================================================================ 1. 도형 바운딩 박스
def _shape_kind(shape: Any) -> str:
    """content(글자 · 그림 · 표 · 차트) 또는 decor(글자 없는 도형 · 선)."""
    st = shape.shape_type
    if st == MSO_SHAPE_TYPE.PICTURE:
        return "picture"
    if getattr(shape, "has_table", False) and shape.has_table:
        return "table"
    if getattr(shape, "has_chart", False) and shape.has_chart:
        return "chart"
    if st in (MSO_SHAPE_TYPE.EMBEDDED_OLE_OBJECT, MSO_SHAPE_TYPE.LINKED_OLE_OBJECT):
        return "ole"
    if getattr(shape, "has_text_frame", False) and shape.has_text_frame and shape.text_frame.text.strip():
        return "text"
    return "decor"


def slide_boxes(slide: Any) -> list[dict[str, Any]]:
    out = []
    for shp in slide.shapes:
        if shp.left is None or shp.top is None or shp.width is None or shp.height is None:
            continue
        out.append({"name": shp.name, "kind": _shape_kind(shp), "l": int(shp.left), "t": int(shp.top),
                    "w": int(shp.width), "h": int(shp.height)})
    return out


def intersect_area(a: dict[str, Any], b: dict[str, Any]) -> int:
    dx = min(a["l"] + a["w"], b["l"] + b["w"]) - max(a["l"], b["l"])
    dy = min(a["t"] + a["h"], b["t"] + b["h"]) - max(a["t"], b["t"])
    return dx * dy if dx > 0 and dy > 0 else 0


def geometry_issues(slide: Any, slide_w: int, slide_h: int) -> list[str]:
    boxes = slide_boxes(slide)
    issues: list[str] = []
    content = [b for b in boxes if b["kind"] != "decor"]
    for i, a in enumerate(content):
        for b in content[i + 1:]:
            area = intersect_area(a, b)
            if area > 0:
                issues.append(f"overlap: {a['name']} ↔ {b['name']} ({area / (914400 ** 2):.4f} in²)")
    for b in content:
        if b["l"] < 0 or b["t"] < 0 or b["l"] + b["w"] > slide_w or b["t"] + b["h"] > slide_h:
            issues.append(f"off_slide: {b['name']}")
    return issues


# ================================================================ 2. TrueType 실측 넘침
_FONT_CANDIDATES = (
    "C:/Windows/Fonts/malgun.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/Library/Fonts/AppleGothic.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
)
_FONT_GLOBS = ("**/malgun*.ttf", "**/NanumGothic*.ttf", "**/NotoSansCJK*.tt[cf]", "**/NotoSansKR*.[ot]tf")


@lru_cache(maxsize=1)
def find_cjk_font() -> Optional[str]:
    env = os.environ.get("RDAX_PPT_FONT", "").strip()
    if env and Path(env).is_file():
        return env
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        cand = Path(windir) / "Fonts" / "malgun.ttf"
        if cand.is_file():
            return str(cand)
    for c in _FONT_CANDIDATES:
        if Path(c).is_file():
            return c
    for root in ("/usr/share/fonts", str(Path.home() / ".fonts"), str(Path.home() / ".local/share/fonts")):
        for pat in _FONT_GLOBS:
            hits = sorted(glob.glob(str(Path(root) / pat), recursive=True))
            if hits:
                return hits[0]
    return None


class TextMeter:
    """pt 단위 글자 폭 측정기. TrueType 글꼴이 있으면 실측, 없으면 em 추정식."""

    def __init__(self, font_path: Optional[str] = None):
        self.font_path = font_path if font_path is not None else find_cjk_font()
        self.method = f"truetype:{Path(self.font_path).name}" if self.font_path else "heuristic"
        self._fonts: dict[int, Any] = {}

    def _font(self, size_pt: float) -> Any:
        from PIL import ImageFont

        key = int(round(size_pt * 10))
        if key not in self._fonts:
            self._fonts[key] = ImageFont.truetype(self.font_path, size=max(key, 1))
        return self._fonts[key]

    def width_pt(self, text: str, size_pt: float) -> float:
        if not text:
            return 0.0
        if self.font_path:
            return float(self._font(size_pt).getlength(text)) / 10.0
        from mcp_servers.ppt_render import char_em

        return sum(char_em(c) for c in text) * size_pt

    def lines(self, text: str, size_pt: float, width_pt: float) -> int:
        """글자 단위 탐욕 줄바꿈으로 필요한 줄 수."""
        if width_pt <= 0:
            return 10 ** 6
        n, cur = 1, ""
        for ch in text:
            trial = cur + ch
            if cur and self.width_pt(trial, size_pt) > width_pt:
                n += 1
                cur = ch.lstrip()
            else:
                cur = trial
        return n


def _margin(v: Any, default: int) -> int:
    return int(v) if v is not None else default


def _para_size(para: Any, default: float) -> float:
    for run in para.runs:
        if run.font.size is not None:
            return run.font.size.pt
    if para.font.size is not None:
        return para.font.size.pt
    return default


def _frame_height_pt(tf: Any, width_pt: float, meter: TextMeter, default_size: float = 18.0) -> float:
    total = 0.0
    for para in tf.paragraphs:
        size = _para_size(para, default_size)
        text = "".join(r.text for r in para.runs) or para.text
        n = meter.lines(text, size, width_pt) if text else 1
        after = para.space_after.pt if para.space_after is not None else 0.0
        total += n * size * LINE_FACTOR + after
    return total


def text_overflow_issues(slide: Any, meter: TextMeter) -> list[str]:
    issues: list[str] = []
    for shp in slide.shapes:
        if shp.width is None or shp.height is None:
            continue
        if getattr(shp, "has_table", False) and shp.has_table:
            tbl = shp.table
            need = 0.0
            for r_idx, row in enumerate(tbl.rows):
                row_need = row.height / EMU_PER_PT
                for c_idx, cell in enumerate(row.cells):
                    col_w = tbl.columns[c_idx].width
                    w = (col_w - _margin(cell.margin_left, DEFAULT_LR_MARGIN)
                         - _margin(cell.margin_right, DEFAULT_LR_MARGIN)) / EMU_PER_PT
                    h = _frame_height_pt(cell.text_frame, w, meter) + (
                        _margin(cell.margin_top, DEFAULT_TB_MARGIN) + _margin(cell.margin_bottom, DEFAULT_TB_MARGIN)
                    ) / EMU_PER_PT
                    row_need = max(row_need, h)
                need += row_need
            if need > shp.height / EMU_PER_PT * OVERFLOW_SLACK:
                issues.append(f"overflow: {shp.name} 표 높이 {need:.0f}pt > {shp.height / EMU_PER_PT:.0f}pt")
            continue
        if not (getattr(shp, "has_text_frame", False) and shp.has_text_frame) or not shp.text_frame.text.strip():
            continue
        tf = shp.text_frame
        w = (shp.width - _margin(tf.margin_left, DEFAULT_LR_MARGIN) - _margin(tf.margin_right, DEFAULT_LR_MARGIN)) / EMU_PER_PT
        h = (shp.height - _margin(tf.margin_top, DEFAULT_TB_MARGIN) - _margin(tf.margin_bottom, DEFAULT_TB_MARGIN)) / EMU_PER_PT
        need = _frame_height_pt(tf, w, meter)
        if need > h * OVERFLOW_SLACK:
            issues.append(f"overflow: {shp.name} 글자 높이 {need:.0f}pt > {h:.0f}pt")
    return issues


# ================================================================ 3. 수치 · 판정 근거 감사
_PREFIX = {"n": Decimal("1e-9"), "u": Decimal("1e-6"), "µ": Decimal("1e-6"), "μ": Decimal("1e-6"),
           "m": Decimal("1e-3"), "": Decimal(1), "k": Decimal("1e3"), "M": Decimal("1e6"), "G": Decimal("1e9")}
_BASE = {"V": "V", "A": "A", "W": "W", "Hz": "Hz", "s": "s", "Ω": "Ohm", "ohm": "Ohm", "Ohm": "Ohm",
         "°C": "degC", "℃": "degC", "degC": "degC", "%": "%", "dBm": "dBm"}
_NUM_UNIT = re.compile(
    r"(?<![\w.])([-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-+]?\d+(?:\.\d+)?)\s*"
    r"(dBm|°C|℃|degC|%|(?:[nuµμmkMG])?(?:Hz|V|A|W|s|Ω|Ohm|ohm))(?![A-Za-z가-힣])")
_UNIT_TOKEN = re.compile(r"^(dBm|°C|℃|degC|%)$|^([nuµμmkMG]?)(Hz|V|A|W|s|Ω|Ohm|ohm)$")
_FAIL_WORDS = re.compile(r"\bFAIL\b|불합격")
_PASS_WORDS = re.compile(r"\bPASS\b|합격")


def parse_unit(unit: str) -> tuple[str, Decimal]:
    """단위 문자열 → (기본 차원, 배율). 모르면 ("", 1)."""
    u = (unit or "").strip()
    m = _UNIT_TOKEN.match(u)
    if not m:
        return "", Decimal(1)
    if m.group(1):
        return _BASE[m.group(1)], Decimal(1)
    return _BASE[m.group(3)], _PREFIX[m.group(2)]


def extract_quantities(text: str) -> list[tuple[Decimal, str, Decimal, int]]:
    """(SI 기본값, 차원, 원값, 소수 자릿수) 목록."""
    out = []
    for m in _NUM_UNIT.finditer(text):
        raw = m.group(1).replace(",", "")
        try:
            val = Decimal(raw)
        except InvalidOperation:
            continue
        dim, factor = parse_unit(m.group(2))
        if not dim:
            continue
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        out.append((val * factor, dim, val, decimals))
    return out


def bound_values(metrics_list: Iterable[dict[str, Any]]) -> tuple[dict[str, list[Decimal]], list[Decimal], list[str]]:
    """측정 그림 metrics → (차원별 허용값(SI 기본), 단위 없는 원값, 판정 목록)."""
    by_dim: dict[str, list[Decimal]] = {}
    raw: list[Decimal] = []
    verdicts: list[str] = []
    for metrics in metrics_list:
        if not metrics:
            continue
        if metrics.get("verdict"):
            verdicts.append(str(metrics["verdict"]))
        for item in metrics.get("values") or []:
            dim, factor = parse_unit(str(item.get("unit") or ""))
            nums = [v for v in (item.get("stats") or {}).values() if isinstance(v, (int, float)) and math.isfinite(v)]
            nums += [v for v in item.get("limits") or [] if isinstance(v, (int, float)) and math.isfinite(v)]
            for v in nums:
                d = Decimal(str(v))
                if dim:
                    by_dim.setdefault(dim, []).append(d * factor)
                else:
                    raw.append(d)
            rip = (item.get("stats") or {}).get("ripple_pct")
            if isinstance(rip, (int, float)) and math.isfinite(rip):
                by_dim.setdefault("%", []).append(Decimal(str(rip)))
    return by_dim, raw, verdicts


def _matches(value: Decimal, decimals: int, factor_base: Decimal, candidates: Iterable[Decimal]) -> bool:
    half_ulp = Decimal(5) * (Decimal(10) ** -(decimals + 1)) * factor_base  # 표시 자릿수 반올림 허용
    for c in candidates:
        tol = max(abs(c) * Decimal("0.005"), half_ulp)
        if abs(value - c) <= tol:
            return True
    return False


def grounding_issues(slide_text: str, metrics_list: list[dict[str, Any]]) -> list[str]:
    """한 장의 글자와 그 장에 묶인 측정값을 대조한다. 측정값이 없는 장은 PASS/합격 표기만 본다."""
    issues: list[str] = []
    by_dim, raw, verdicts = bound_values(metrics_list)
    text_wo_fail = _FAIL_WORDS.sub(" ", slide_text)
    claims_pass = bool(_PASS_WORDS.search(text_wo_fail))
    claims_fail = bool(_FAIL_WORDS.search(slide_text))
    if claims_pass:
        if not verdicts:
            issues.append("unbound_pass_claim: 측정 근거 없이 PASS/합격 표기")
        elif any(v != "PASS" for v in verdicts):
            issues.append(f"verdict_mismatch: 슬라이드는 PASS/합격, 측정 판정은 {', '.join(sorted(set(verdicts)))}")
    if claims_fail and verdicts and all(v == "PASS" for v in verdicts):
        issues.append("verdict_mismatch: 슬라이드는 FAIL/불합격, 측정 판정은 PASS")
    if not by_dim and not raw:
        return issues
    for base_val, dim, orig, decimals in extract_quantities(slide_text):
        cands = by_dim.get(dim, [])
        if not cands and not raw:
            continue
        factor = (base_val / orig) if orig != 0 else Decimal(1)
        if _matches(base_val, decimals, factor, cands) or _matches(orig, decimals, Decimal(1), raw):
            continue
        issues.append(f"number_mismatch: 슬라이드 {orig}{'' if dim == '%' else ' '}{dim} 는 묶인 측정값과 일치하지 않음")
    return issues


def slide_text(slide: Any, *, skip_names: Iterable[str] = ("footer",)) -> str:
    skip = set(skip_names)
    parts: list[str] = []
    for shp in slide.shapes:
        if shp.name in skip:
            continue
        if getattr(shp, "has_table", False) and shp.has_table:
            for row in shp.table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        elif getattr(shp, "has_text_frame", False) and shp.has_text_frame:
            parts.append(shp.text_frame.text)
    return "\n".join(parts)


# ================================================================ 4. 렌더 PNG 빈 장
def blank_pngs(pngs: list[Path]) -> list[int]:
    """표준편차 ≤ 5 인 PNG 의 0 기준 인덱스."""
    from PIL import Image, ImageStat

    blanks = []
    for i, p in enumerate(pngs):
        try:
            with Image.open(p) as im:
                std = ImageStat.Stat(im.convert("L")).stddev[0]
        except OSError:
            blanks.append(i)
            continue
        if std <= BLANK_STD:
            blanks.append(i)
    return blanks


# ================================================================ 묶음 실행
def audit_pptx(pptx_path: Path, slide_metrics: Optional[dict[int, list[dict[str, Any]]]] = None,
               meter: Optional[TextMeter] = None) -> dict[str, Any]:
    """pptx 를 열어 1~3번 감사를 수행한다. slide_metrics: {1 기준 위치: [metrics...]}.
    반환: {geometry:{pos:[..]}, overflow:{pos:[..]}, grounding:{pos:[..]}, text_metric, slides}"""
    prs = Presentation(str(pptx_path))
    meter = meter or TextMeter()
    sw, sh = int(prs.slide_width), int(prs.slide_height)
    geo: dict[int, list[str]] = {}
    ovf: dict[int, list[str]] = {}
    grd: dict[int, list[str]] = {}
    checked = 0
    for pos, slide in enumerate(prs.slides, start=1):
        g = geometry_issues(slide, sw, sh)
        if g:
            geo[pos] = g
        o = text_overflow_issues(slide, meter)
        if o:
            ovf[pos] = o
        metrics = (slide_metrics or {}).get(pos, [])
        if metrics:
            checked += 1
        gi = grounding_issues(slide_text(slide), metrics)
        if gi:
            grd[pos] = gi
    return {"geometry": geo, "overflow": ovf, "grounding": grd, "text_metric": meter.method,
            "slides": len(prs.slides), "grounded_slides": checked}


__all__ = ["audit_pptx", "blank_pngs", "geometry_issues", "grounding_issues", "text_overflow_issues", "TextMeter",
           "find_cjk_font", "extract_quantities", "parse_unit", "slide_text"]
