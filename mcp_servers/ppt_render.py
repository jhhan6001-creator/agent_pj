"""PPT 렌더링 공통 모듈 (템플릿 생성기 + PPT 빌더 MCP 서버 공용).

- 7종 레이아웃의 슬롯 위치/크기 규격(LAYOUTS)을 한 곳에서 정의한다.
- python-pptx 로 텍스트/표/차트 이미지/발표자 노트를 슬롯에 주입한다.
- matplotlib 로 300dpi 한글 차트를 만든다 (Windows: 맑은 고딕).
- 슬라이드 PNG 변환: Windows PowerPoint COM → LibreOffice → 없음 순으로 시도.
- 텍스트 넘침은 0토큰 휴리스틱으로 먼저 잡고, Vision QA 는 PNG 가 있을 때만.
"""
from __future__ import annotations

import copy
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from core.ppt_watch import mark_was_running, render_marker
from core.schemas import ChartSpec, SlideDeckSpec, SlideItem, TableData

log = logging.getLogger("rdax.ppt")

# ----------------------------------------------------------------- 디자인 토큰
FONT = "Malgun Gothic"
NAVY = RGBColor(0x1B, 0x2A, 0x4A)
SLATE = RGBColor(0x47, 0x55, 0x69)
SLATE_LIGHT = RGBColor(0x94, 0xA3, 0xB8)
BG_LIGHT = RGBColor(0xF1, 0xF5, 0xF9)
ROW_ALT = RGBColor(0xE2, 0xE8, 0xF0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ACCENT = RGBColor(0x0E, 0x74, 0x90)
TEXT = RGBColor(0x1E, 0x29, 0x3B)
CHART_COLORS = ["#1B2A4A", "#0E7490", "#64748B", "#94A3B8", "#F59E0B", "#334155"]

SLIDE_W_IN = 13.333
SLIDE_H_IN = 7.5

MAX_BULLETS = 4
BULLET_CHARS = 45


@dataclass(frozen=True)
class Box:
    left: float
    top: float
    width: float
    height: float

    def emu(self) -> tuple[Emu, Emu, Emu, Emu]:
        return Inches(self.left), Inches(self.top), Inches(self.width), Inches(self.height)


# 공통 슬롯
TITLE = Box(0.6, 0.35, 12.1, 0.85)
SUBTITLE = Box(0.6, 1.2, 12.1, 0.43)  # 코어 PR 4: 제목 슬롯(~1.20)과 겹치지 않게
FOOTER = Box(0.6, 7.02, 12.1, 0.32)

# 레이아웃별 슬롯 규격 (inch)
LAYOUTS: dict[str, dict[str, Any]] = {
    "cover": {
        "band": Box(0, 0, SLIDE_W_IN, SLIDE_H_IN),
        "title": Box(0.9, 2.3, 11.5, 1.5),
        "subtitle": Box(0.9, 3.9, 11.5, 0.8),
        "meta": Box(0.9, 5.4, 11.5, 0.5),
    },
    "exec_summary": {
        "cards": [Box(0.6, 1.85, 3.85, 4.3), Box(4.725, 1.85, 3.85, 4.3), Box(8.85, 1.85, 3.85, 4.3)],
        "takeaway": Box(0.6, 6.3, 12.1, 0.6),
    },
    "spec_comparison": {"table": Box(0.6, 1.85, 12.1, 4.4), "note": Box(0.6, 6.35, 12.1, 0.6)},
    "chart_insight": {"chart": Box(0.6, 1.85, 7.4, 5.0), "insights": Box(8.25, 1.85, 4.45, 5.0)},
    "system_overview": {
        "columns": [Box(0.6, 1.85, 3.85, 4.9), Box(4.725, 1.85, 3.85, 4.9), Box(8.85, 1.85, 3.85, 4.9)],
        "headers": ["HW", "FW", "ME"],
    },
    "roadmap_wbs": {
        "timeline_top": 1.95, "timeline_h": 1.25, "timeline_left": 0.6, "timeline_w": 12.1,
        "table": Box(0.6, 3.6, 12.1, 3.2),
    },
    "risk_mitigation": {"table": Box(0.6, 1.85, 12.1, 4.5), "note": Box(0.6, 6.4, 12.1, 0.55)},
    "visual_figure": {
        "figure": Box(0.6, 1.85, 7.2, 4.55),
        "caption": Box(0.6, 6.45, 7.2, 0.45),
        "insights": Box(8.05, 1.85, 4.65, 5.0),
    },
}


# ----------------------------------------------------------------- 폰트/텍스트 유틸
def _set_font(run: Any, size: float, bold: bool = False, color: RGBColor = TEXT, name: str = FONT) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = name
    # 한글(동아시아) 글꼴은 a:ea 로 따로 지정해야 적용된다
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", name)


def char_em(ch: str) -> float:
    """대략적인 글자 폭(em). 한글/CJK 1.0, 영문/숫자 0.55, 공백 0.3."""
    if ch.isspace():
        return 0.3
    code = ord(ch)
    if 0x1100 <= code <= 0x11FF or 0x3000 <= code <= 0x9FFF or 0xAC00 <= code <= 0xD7AF or 0xFF00 <= code <= 0xFFEF:
        return 1.0
    return 0.58


def text_height_in(paragraphs: list[str], width_in: float, size_pt: float, line_spacing: float = 1.25,
                   para_gap_pt: float = 4.0, pad_in: float = 0.2) -> float:
    """주어진 폭에서 문단들이 차지하는 높이(inch) 추정."""
    usable = max(width_in - pad_in, 0.3) * 72  # pt
    total_pt = 0.0
    for para in paragraphs:
        width_pt = sum(char_em(c) for c in para) * size_pt
        lines = max(1, math.ceil(width_pt / usable))
        total_pt += lines * size_pt * line_spacing + para_gap_pt
    return total_pt / 72 + pad_in


def fit_font_size(paragraphs: list[str], box: Box, base: float, minimum: float) -> tuple[float, bool]:
    """박스에 들어가는 가장 큰 글자 크기. (크기, 들어감 여부)"""
    size = base
    while size >= minimum:
        if text_height_in(paragraphs, box.width, size) <= box.height:
            return size, True
        size -= 0.5
    return minimum, text_height_in(paragraphs, box.width, minimum) <= box.height


def shorten(text: str, limit: int = BULLET_CHARS) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for sep in (",", "·", " - ", " "):
        idx = cut.rfind(sep)
        if idx >= limit * 0.6:
            cut = cut[:idx]
            break
    return cut.rstrip(" ,·-") + "…"


# ----------------------------------------------------------------- 차트
_FONT_READY = False


def setup_matplotlib_korean() -> str:
    """matplotlib 한글 폰트 설정. Windows 는 맑은 고딕, 그 외에는 설치된 CJK 폰트."""
    global _FONT_READY
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import font_manager, rcParams

    chosen = FONT
    if not _FONT_READY:
        installed = {f.name for f in font_manager.fontManager.ttflist}
        for cand in (FONT, "맑은 고딕", "AppleGothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR",
                     "WenQuanYi Zen Hei", "Unifont"):
            if cand in installed:
                chosen = cand
                break
        rcParams["font.family"] = chosen
        rcParams["axes.unicode_minus"] = False
        _FONT_READY = True
    return rcParams["font.family"][0] if isinstance(rcParams["font.family"], list) else rcParams["font.family"]


def render_chart(spec: ChartSpec, out_path: Path, size_in: tuple[float, float] = (7.4, 5.0)) -> Path:
    setup_matplotlib_korean()
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=size_in, dpi=300)
    try:
        labels = spec.labels
        datasets = spec.datasets or []
        if spec.chart_type == "pie":
            values = [float(v) for v in (datasets[0].get("values", []) if datasets else [])]
            ax.pie(values, labels=labels[:len(values)], autopct="%1.0f%%", startangle=90,
                   colors=CHART_COLORS[:len(values)], textprops={"fontsize": 10})
            ax.axis("equal")
        else:
            n = max(len(datasets), 1)
            idx = list(range(len(labels)))
            width = 0.8 / n
            for i, ds in enumerate(datasets):
                vals = [float(v) for v in ds.get("values", [])][:len(labels)]
                color = CHART_COLORS[i % len(CHART_COLORS)]
                name = str(ds.get("name", f"series{i + 1}"))
                if spec.chart_type == "line":
                    ax.plot(labels[:len(vals)], vals, marker="o", linewidth=2.2, color=color, label=name)
                elif spec.chart_type == "horizontal_bar":
                    ax.barh([j + i * width for j in idx[:len(vals)]], vals, height=width, color=color, label=name)
                else:
                    ax.bar([j + i * width for j in idx[:len(vals)]], vals, width=width, color=color, label=name)
            if spec.chart_type == "bar":
                ax.set_xticks([j + width * (n - 1) / 2 for j in idx], labels)
            elif spec.chart_type == "horizontal_bar":
                ax.set_yticks([j + width * (n - 1) / 2 for j in idx], labels)
            unit = " ".join(str(spec.unit or "").split())[:24]  # v0.62.1: 줄바꿈 제거 · 길이 제한
            if unit and spec.chart_type == "horizontal_bar":
                ax.set_xlabel(unit, fontsize=10)
            elif unit:
                # 세로(90°) 회전하면 한글 단위가 세로로 쪼개져 보이므로, y축 위쪽에 가로로 표기한다
                ax.set_ylabel(unit, rotation=0, ha="left", va="bottom", fontsize=10, color="#555555")
                ax.yaxis.set_label_coords(-0.02, 1.01)
            ax.spines[["top", "right"]].set_visible(False)
            ax.grid(axis="x" if spec.chart_type == "horizontal_bar" else "y", alpha=0.3)
            if len(datasets) > 1:
                ax.legend(frameon=False)
        ax.set_title(spec.title, fontsize=13, fontweight="bold", color="#1B2A4A", loc="left",
                     pad=22 if (spec.unit and spec.chart_type not in ("pie", "horizontal_bar")) else 6)
        fig.tight_layout()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=300, facecolor="white")
    finally:
        plt.close(fig)
    return out_path


# ----------------------------------------------------------------- 템플릿/슬라이드 조작
def blank_layout(prs: Any) -> Any:
    """템플릿에서 빈 레이아웃을 찾는다 (이름 또는 placeholder 가 가장 적은 것)."""
    for layout in prs.slide_layouts:
        if layout.name.lower() in ("blank", "빈 화면", "빈화면"):
            return layout
    return min(prs.slide_layouts, key=lambda l: len(l.placeholders))


def remove_all_slides(prs: Any) -> None:
    sld_id_lst = prs.slides._sldIdLst
    for sld_id in list(sld_id_lst):
        prs.part.drop_rel(sld_id.rId)
        sld_id_lst.remove(sld_id)


def new_presentation(template: Optional[Path]) -> Any:
    if template and Path(template).exists():
        prs = Presentation(str(template))
        remove_all_slides(prs)
        return prs
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W_IN)
    prs.slide_height = Inches(SLIDE_H_IN)
    return prs


def _textbox(slide: Any, box: Box, paragraphs: list[str], size: float, *, bold: bool = False,
             color: RGBColor = TEXT, align: Any = PP_ALIGN.LEFT, anchor: Any = MSO_ANCHOR.TOP,
             bullet: bool = False, name: str = "") -> Any:
    tb = slide.shapes.add_textbox(*box.emu())
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right"):
        setattr(tf, side, Inches(0.1))
    for i, text in enumerate(paragraphs or [""]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(4)
        run = p.add_run()
        run.text = (f"• {text}" if bullet else text)
        _set_font(run, size, bold, color)
    return tb


def _rect(slide: Any, box: Box, fill: RGBColor, line: Optional[RGBColor] = None, shape: Any = MSO_SHAPE.RECTANGLE) -> Any:
    s = slide.shapes.add_shape(shape, *box.emu())
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
    s.shadow.inherit = False
    return s


def _table(slide: Any, box: Box, data: TableData, base_size: float) -> tuple[Any, bool]:
    headers = data.headers or [""]
    rows = [r + [""] * (len(headers) - len(r)) for r in data.rows][:12]
    n_rows, n_cols = len(rows) + 1, len(headers)
    row_h = box.height / n_rows
    # 표 글자 크기: 행 높이와 가장 긴 셀 기준으로 맞춤
    col_w = box.width / n_cols
    size = base_size
    longest = max([len(c) for r in rows for c in r] + [len(h) for h in headers] + [1])
    while size > 9:
        cell = Box(0, 0, col_w, row_h)
        if text_height_in(["가" * longest], cell.width, size, pad_in=0.15) <= max(row_h, 0.35) * 1.05:
            break
        size -= 0.5
    fits = size > 9 or text_height_in(["가" * longest], col_w, 9, pad_in=0.15) <= max(row_h, 0.35) * 1.05
    gt = slide.shapes.add_table(n_rows, n_cols, *box.emu())
    gt.name = "data_table"
    table = gt.table
    tbl_pr = table._tbl.tblPr
    style = tbl_pr.find(qn("a:tableStyleId"))
    if style is not None:  # 기본 스타일 제거 후 직접 색칠
        tbl_pr.remove(style)
    for c in range(n_cols):
        table.columns[c].width = Inches(col_w)
    for r in range(n_rows):
        table.rows[r].height = Inches(row_h)
        for c in range(n_cols):
            cell = table.cell(r, c)
            text = headers[c] if r == 0 else rows[r - 1][c]
            cell.text = ""
            run = cell.text_frame.paragraphs[0].add_run()
            run.text = str(text)
            cell.text_frame.word_wrap = True
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if r == 0:
                cell.fill.fore_color.rgb = NAVY
                _set_font(run, size, True, WHITE)
            else:
                cell.fill.fore_color.rgb = ROW_ALT if r % 2 == 0 else WHITE
                _set_font(run, size, False, TEXT)
    return gt, fits


@dataclass
class SlideRenderInfo:
    slide_no: int
    layout_type: str
    overflow: list[str] = field(default_factory=list)  # 휴리스틱으로 감지한 넘침 슬롯
    image_file: str = ""   # 코어 PR 4: 실제로 삽입한 등록 그림 파일
    chart_png: str = ""    # 코어 PR 4: 덱 스펙(chart_spec)으로 그린 차트 PNG


def _header(slide: Any, item: SlideItem, font_delta: float, info: SlideRenderInfo, deck_title: str, page: int) -> None:
    size, ok = fit_font_size([item.action_title], TITLE, 26 + font_delta, 18)
    if not ok:
        info.overflow.append("title")
    _textbox(slide, TITLE, [item.action_title], size, bold=True, color=NAVY, anchor=MSO_ANCHOR.MIDDLE, name="action_title")
    if item.subtitle:
        _textbox(slide, SUBTITLE, [item.subtitle], 14 + font_delta, color=SLATE, name="subtitle")
    line = slide.shapes.add_connector(1, Inches(0.6), Inches(1.68), Inches(12.7), Inches(1.68))
    line.line.color.rgb = SLATE_LIGHT
    _textbox(slide, FOOTER, [f"{deck_title}  |  {page}"], 9, color=SLATE_LIGHT, align=PP_ALIGN.RIGHT, name="footer")


def _bullets_box(slide: Any, box: Box, bullets: list[str], base: float, font_delta: float, info: SlideRenderInfo,
                 slot: str, color: RGBColor = TEXT) -> None:
    if not bullets:
        return
    size, ok = fit_font_size([f"• {b}" for b in bullets], box, base + font_delta, 11)
    if not ok:
        info.overflow.append(slot)
    _textbox(slide, box, bullets, size, color=color, bullet=True, name=slot)


def _resolve_safe_image_path(raw_path: str, allowed_roots: list[Path]) -> Optional[Path]:
    """슬라이드에 삽입할 이미지 경로를 검증한다. 허용된 작업 폴더(`workspace_dir` 등) 내부의 `.png/.jpg/.jpeg`만 허용."""
    clean = (raw_path or "").strip()
    if not clean:
        return None
    cand = Path(clean)
    if not cand.is_absolute():
        for root in allowed_roots:
            probe = (root / cand).resolve()
            if probe.is_file():
                cand = probe
                break
    try:
        resolved = cand.resolve()
    except OSError:
        return None
    if not resolved.is_file() or resolved.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        return None
    if allowed_roots and not any(resolved.is_relative_to(r.resolve()) for r in allowed_roots if r.exists()):
        return None
    return resolved


def _image_dimensions_px(img_path: Path) -> Optional[tuple[int, int]]:
    """PNG / JPEG 헤더에서 픽셀 가로·세로 크기를 읽는다 (외부 이미지 패키지 불필요)."""
    try:
        data = img_path.read_bytes()[:65536]
    except OSError:
        return None
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w = int.from_bytes(data[16:20], "big")
        h = int.from_bytes(data[20:24], "big")
        return (w, h) if w > 0 and h > 0 else None
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h = int.from_bytes(data[i + 5:i + 7], "big")
                w = int.from_bytes(data[i + 7:i + 9], "big")
                return (w, h) if w > 0 and h > 0 else None
            if marker in (0xD8, 0xD9):
                i += 2
                continue
            seg_len = int.from_bytes(data[i + 2:i + 4], "big")
            if seg_len < 2:
                break
            i += 2 + seg_len
    return None


def _add_fitted_picture(slide: Any, img_path: Path, box: Box) -> Any:
    """이미지의 원본 가로·세로 비율을 유지한 채 `box` 중앙에 맞춰 삽입한다."""
    dims = _image_dimensions_px(img_path)
    if not dims:
        return slide.shapes.add_picture(str(img_path), *box.emu())
    img_w, img_h = dims
    aspect = img_w / max(img_h, 1)
    box_aspect = box.width / max(box.height, 0.1)
    if aspect >= box_aspect:
        draw_w = box.width
        draw_h = draw_w / aspect
    else:
        draw_h = box.height
        draw_w = draw_h * aspect
    left = box.left + (box.width - draw_w) / 2.0
    top = box.top + (box.height - draw_h) / 2.0
    return slide.shapes.add_picture(str(img_path), Inches(left), Inches(top), Inches(draw_w), Inches(draw_h))
def _split_label(text: str) -> tuple[str, str]:
    for sep in (":", "："):
        if sep in text:
            head, body = text.split(sep, 1)
            if 0 < len(head) <= 12:
                return head.strip(), body.strip()
    return "", text


def render_slide(prs: Any, item: SlideItem, deck: SlideDeckSpec, chart_dir: Path, page: int,
                 font_delta: float = 0.0, project_label: str = "",
                 allowed_image_roots: Optional[list[Path]] = None) -> SlideRenderInfo:
    slide = prs.slides.add_slide(blank_layout(prs))
    info = SlideRenderInfo(item.slide_no, item.layout_type)
    geo = LAYOUTS[item.layout_type]
    bullets = [b for b in item.bullets if b.strip()][:MAX_BULLETS]

    if item.layout_type == "cover":
        _rect(slide, geo["band"], NAVY)
        _rect(slide, Box(0.9, 2.05, 1.2, 0.08), ACCENT)
        title = item.action_title or deck.deck_title
        size, ok = fit_font_size([title], geo["title"], 36 + font_delta, 24)
        if not ok:
            info.overflow.append("title")
        _textbox(slide, geo["title"], [title], size, bold=True, color=WHITE, anchor=MSO_ANCHOR.BOTTOM, name="action_title")
        _textbox(slide, geo["subtitle"], [item.subtitle or deck.subtitle], 18 + font_delta, color=SLATE_LIGHT, name="subtitle")
        meta = bullets[0] if bullets else (project_label or "뷰티디바이스 선행연구팀")
        _textbox(slide, geo["meta"], [meta], 12, color=SLATE_LIGHT, name="meta")
    else:
        _header(slide, item, font_delta, info, deck.deck_title, page)

    if item.layout_type in ("exec_summary", "system_overview"):
        boxes = geo["cards"] if item.layout_type == "exec_summary" else geo["columns"]
        defaults = geo.get("headers", ["핵심 1", "핵심 2", "핵심 3"])
        items = bullets[:3] if item.layout_type == "exec_summary" else bullets
        for i, box in enumerate(boxes):
            text = items[i] if i < len(items) else ""
            head, body = _split_label(text)
            head = head or defaults[i]
            _rect(slide, box, BG_LIGHT)
            _rect(slide, Box(box.left, box.top, box.width, 0.08), ACCENT if i == 0 else NAVY)
            _textbox(slide, Box(box.left + 0.15, box.top + 0.25, box.width - 0.3, 0.6), [head], 18 + font_delta,
                     bold=True, color=NAVY, name=f"card{i + 1}_head")
            body_box = Box(box.left + 0.15, box.top + 0.95, box.width - 0.3, box.height - 1.1)
            size, ok = fit_font_size([body], body_box, 16 + font_delta, 11)
            if not ok:
                info.overflow.append(f"card{i + 1}")
            _textbox(slide, body_box, [body], size, color=TEXT, name=f"card{i + 1}_body")
        if item.layout_type == "exec_summary" and len(bullets) > 3:
            tk = geo["takeaway"]
            _rect(slide, tk, NAVY)
            size, ok = fit_font_size([bullets[3]], tk, 15 + font_delta, 11)
            if not ok:
                info.overflow.append("takeaway")
            _textbox(slide, tk, [bullets[3]], size, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE, name="takeaway")

    elif item.layout_type in ("spec_comparison", "risk_mitigation"):
        if item.table_data:
            _, ok = _table(slide, geo["table"], item.table_data, 14 + font_delta)
            if not ok:
                info.overflow.append("table")
        _bullets_box(slide, geo["note"], bullets[:2], 13, font_delta, info, "note", color=SLATE)

    elif item.layout_type == "chart_insight":
        cb = geo["chart"]
        if item.chart_spec:
            png = render_chart(item.chart_spec, chart_dir / f"chart_s{item.slide_no:02d}.png", (cb.width, cb.height))
            slide.shapes.add_picture(str(png), *cb.emu())
            info.chart_png = str(png)
        elif item.table_data:
            _, ok = _table(slide, cb, item.table_data, 13 + font_delta)
            if not ok:
                info.overflow.append("table")
        ib = geo["insights"]
        _rect(slide, ib, BG_LIGHT)
        _textbox(slide, Box(ib.left + 0.15, ib.top + 0.15, ib.width - 0.3, 0.5), ["핵심 인사이트"], 16,
                 bold=True, color=NAVY, name="insight_head")
        _bullets_box(slide, Box(ib.left + 0.15, ib.top + 0.75, ib.width - 0.3, ib.height - 0.9), bullets, 15,
                     font_delta, info, "insights")

    elif item.layout_type == "roadmap_wbs":
        steps = bullets or ["Benchtop PoC", "Working Mockup", "효능·안전성 검증"]
        n = len(steps)
        gap = 0.15
        w = (geo["timeline_w"] - gap * (n - 1)) / n
        for i, step in enumerate(steps):
            box = Box(geo["timeline_left"] + i * (w + gap), geo["timeline_top"], w, geo["timeline_h"])
            shp = _rect(slide, box, NAVY if i < n - 1 else ACCENT, shape=MSO_SHAPE.CHEVRON if i else MSO_SHAPE.PENTAGON)
            tf = shp.text_frame
            tf.word_wrap = True
            size, ok = fit_font_size([step], Box(0, 0, w - 0.6, box.height), 15 + font_delta, 10)
            if not ok:
                info.overflow.append(f"step{i + 1}")
            run = tf.paragraphs[0].add_run()
            run.text = step
            tf.paragraphs[0].alignment = PP_ALIGN.CENTER
            _set_font(run, size, True, WHITE)
        if item.table_data:
            _, ok = _table(slide, geo["table"], item.table_data, 13 + font_delta)
            if not ok:
                info.overflow.append("table")

    elif item.layout_type == "visual_figure":
        fb = geo["figure"]
        roots = allowed_image_roots if allowed_image_roots is not None else [chart_dir.parent]
        img_file = _resolve_safe_image_path(item.image_path, roots)
        _rect(slide, fb, BG_LIGHT, line=SLATE_LIGHT)
        if img_file is not None:
            padded = Box(fb.left + 0.12, fb.top + 0.12, fb.width - 0.24, fb.height - 0.24)
            _add_fitted_picture(slide, img_file, padded)
            info.image_file = str(img_file)
        elif item.chart_spec:
            png = render_chart(item.chart_spec, chart_dir / f"chart_s{item.slide_no:02d}.png", (fb.width, fb.height))
            slide.shapes.add_picture(str(png), *fb.emu())
            info.chart_png = str(png)
        else:
            # 코어 PR 4: 결과 그림이 없으면 가짜 그림 대신 시험 계획 단계로 표시한다
            _textbox(slide, fb, ["결과 그림 없음 · 시험 계획 단계"], 14, color=SLATE,
                     align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, name="figure_placeholder")
        cap = (item.image_caption or (img_file.name if img_file else "")).strip()
        if cap:
            _textbox(slide, geo["caption"], [cap], 10.5, color=SLATE, name="image_caption")
        ib = geo["insights"]
        _rect(slide, ib, BG_LIGHT)
        _textbox(slide, Box(ib.left + 0.15, ib.top + 0.15, ib.width - 0.3, 0.5), ["설계 · 시각 분석"], 16,
                 bold=True, color=NAVY, name="insight_head")
        _bullets_box(slide, Box(ib.left + 0.15, ib.top + 0.75, ib.width - 0.3, ib.height - 0.9), bullets, 15,
                     font_delta, info, "insights")

    if item.speaker_notes:
        slide.notes_slide.notes_text_frame.text = item.speaker_notes
    return info


def render_deck(deck: SlideDeckSpec, out_path: Path, template: Optional[Path], chart_dir: Path,
                font_deltas: Optional[dict[int, float]] = None, project_label: str = "",
                allowed_image_roots: Optional[list[Path]] = None) -> list[SlideRenderInfo]:
    font_deltas = font_deltas or {}
    prs = new_presentation(template)
    roots = allowed_image_roots if allowed_image_roots is not None else [chart_dir.parent, out_path.parent.parent]
    infos = []
    for page, item in enumerate(sorted(deck.slides, key=lambda s: s.slide_no), start=1):
        infos.append(render_slide(prs, item, deck, chart_dir, page, font_deltas.get(item.slide_no, 0.0),
                                  project_label, allowed_image_roots=roots))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return infos


# ----------------------------------------------------------------- 슬라이드 → PNG
def _find_soffice() -> Optional[str]:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
            cand = Path(base) / "LibreOffice" / "program" / "soffice.exe"
            if base and cand.exists():
                return str(cand)
    return None


def export_with_powerpoint(pptx_path: Path, out_dir: Path, width: int = 1280, height: int = 720) -> list[Path]:
    """Windows MS PowerPoint COM 으로 슬라이드를 PNG 로 내보낸다. 실패 시 예외."""
    import pythoncom  # type: ignore[import-not-found]
    import win32com.client  # type: ignore[import-not-found]

    from core.ppt_lock import ppt_com_lock

    out_dir.mkdir(parents=True, exist_ok=True)
    # v0.61: PPT QA(ppt 서버)와 .pptx RAG 파싱(rag 서버)이 동시에 COM 을 쓰지 않도록 전역 락으로 1건씩 처리
    with ppt_com_lock():
        with render_marker() as marker:  # v0.5: 5분 넘게 멈추면 supervisor 가 우리가 띄운 PowerPoint 만 정리
            return _export_with_powerpoint(pythoncom, win32com.client, pptx_path, out_dir, width, height, marker)


def _export_with_powerpoint(pythoncom: Any, client: Any, pptx_path: Path, out_dir: Path, width: int, height: int,
                            marker: dict[str, Any]) -> list[Path]:
    from core.ppt_lock import com_session

    with com_session(pythoncom):  # CoInitialize → finally CoUninitialize 보장
        return _export_inner(client, pptx_path, out_dir, width, height, marker)


def _export_inner(client: Any, pptx_path: Path, out_dir: Path, width: int, height: int,
                  marker: dict[str, Any]) -> list[Path]:
    app = None
    pres = None
    was_running = False
    try:
        app = client.Dispatch("PowerPoint.Application")
        try:  # 사용자가 이미 PowerPoint 를 쓰고 있으면 종료하지 않는다
            was_running = app.Presentations.Count > 0
        except Exception:  # noqa: BLE001
            was_running = False
        mark_was_running(marker, was_running)
        pres = app.Presentations.Open(str(Path(pptx_path).resolve()), True, False, False)  # ReadOnly, Untitled, WithWindow
        paths = []
        for i in range(1, pres.Slides.Count + 1):
            png = (out_dir / f"slide_{i:02d}.png").resolve()
            pres.Slides(i).Export(str(png), "PNG", width, height)
            paths.append(png)
        return paths
    finally:
        try:
            if pres is not None:
                pres.Close()
        finally:
            if app is not None and not was_running:
                app.Quit()


def export_with_libreoffice(file_path: Path, out_dir: Path, width: int = 1280) -> list[Path]:
    soffice = _find_soffice()
    if not soffice:
        raise RuntimeError("LibreOffice 가 없습니다.")
    import pymupdf as fitz

    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp) / "profile"
        cmd = [soffice, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--convert-to", "pdf",
               "--outdir", tmp, str(file_path)]
        subprocess.run(cmd, check=True, capture_output=True, timeout=180)
        pdf = Path(tmp) / (Path(file_path).stem + ".pdf")
        if not pdf.exists():
            raise RuntimeError("LibreOffice PDF 변환 실패")
        paths = []
        with fitz.open(str(pdf)) as doc:
            for i, page in enumerate(doc, start=1):
                zoom = width / page.rect.width
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                png = out_dir / f"slide_{i:02d}.png"
                pix.save(str(png))
                paths.append(png)
        return paths


def powerpoint_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import win32com.client  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return False
    return True


def export_slides_png(pptx_path: Path, out_dir: Path) -> tuple[list[Path], str]:
    """슬라이드 PNG 변환. (경로 목록, 사용한 방법) — 방법: powerpoint | libreoffice | none"""
    if powerpoint_available():
        try:
            return export_with_powerpoint(pptx_path, out_dir), "powerpoint"
        except Exception as exc:  # noqa: BLE001
            log.warning("PowerPoint COM 변환 실패, 다른 방법을 시도합니다: %s", exc)
    if _find_soffice():
        try:
            return export_with_libreoffice(pptx_path, out_dir), "libreoffice"
        except Exception as exc:  # noqa: BLE001
            log.warning("LibreOffice 변환 실패: %s", exc)
    return [], "none"


def sample_deck() -> SlideDeckSpec:
    """템플릿 생성기/테스트용 7종 레이아웃 샘플."""
    from core.llm_clients import MockLLMClient

    return MockLLMClient()._ppt_agent().deck.to_spec()
