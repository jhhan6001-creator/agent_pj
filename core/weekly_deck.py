"""Platform 4.44.0 · 주간업무보고 PPT 초안 (ADR 055).

팀장이 쓰던 주간보고 .pptx 를 양식으로 한 번 올리면, 그 파일에서 실적 · 계획 자리를 찾아
금요일에 들어온 입력으로 채운 초안을 만든다. 양식 파일은 서버 PC 의 data 폴더에만 두고 저장소에 넣지 않는다.

글상자 방식 (선행연구팀 양식, 먼저 찾는다)
  「실 적」 · 「계 획」 이름표 아래에 있는 글상자를 각각 실적 · 다음 주 계획 칸으로 본다.
  글상자 안은 과제 머리 줄(굵은 글씨 · 글머리 기호)과 「  - 」 세부 줄이 번갈아 나온다.
  초안은 두 글상자를 보고 과제 순서대로 다시 쓰며, 머리 줄과 세부 줄의 모양(글꼴 · 크기 · 굵기 · 줄 간격 ·
  글머리 기호)은 양식의 첫 머리 줄과 첫 세부 줄을 그대로 본뜬다. 양식에 있던 지난주 글은 남기지 않는다.

표 방식 (글상자가 없을 때)
  머리 줄(표의 첫 두 줄 중 하나)에서 열의 뜻을 낱말로 정한다.
    과제 열   과제 · 항목 · 구분 · 업무 · 프로젝트
    실적 열   실적 · 금주 · 이번 주 · 진행 내용 · 결과
    계획 열   계획 · 차주 · 다음 주 · 익주 · 예정
  「계획」 열이 둘이면(예: 금주 계획 · 차주 계획) 앞의 것을 이번 주 계획, 뒤의 것을 다음 주 계획으로 본다.
  「계획」 열이 하나이고 「차주 · 다음 · 익주」가 없으면서 실적 열보다 앞에 있으면 이번 주 계획으로 본다.

채우기
  과제 열의 글이 보고 과제 이름과 같거나 서로 포함하면 그 줄을 채운다. 표에 없는 과제는 마지막 줄을 복제해 붙인다.
  칸의 첫 글자 모양(글꼴 · 크기 · 색)을 지키고 줄마다 문단을 만든다. 담당이 여럿이면 줄을 합치고 같은 줄은 한 번만 쓴다.
  양식 어디든 {{보고일}} · {{주차}} · {{기간}} 을 쓰면 그 주 값으로 바꾼다.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable, Optional

from pptx import Presentation

ITEM_WORDS = ("과제", "항목", "구분", "업무", "프로젝트")
RESULT_WORDS = ("실적", "금주", "이번 주", "이번주", "진행 내용", "진행내용", "결과")
NEXT_WORDS = ("차주", "다음 주", "다음주", "익주")
PLAN_WORDS = ("계획", "예정")
MAX_HEADER_ROWS = 2


def _norm(text: str) -> str:
    return re.sub(r"[\s·\-_/()\[\]【】]+", "", (text or "")).lower()


def _cell_text(cell: Any) -> str:
    return (cell.text_frame.text if cell.text_frame is not None else "").strip()


@dataclass
class TableMap:
    slide: int                      # 1부터
    shape_id: int
    header_row: int                 # 0부터
    item_col: int
    result_col: Optional[int] = None
    plan_col: Optional[int] = None  # 다음 주 계획
    this_plan_col: Optional[int] = None
    rows: list[tuple[int, str]] = field(default_factory=list)   # (행 번호, 과제 칸 글)

    def public(self) -> dict[str, Any]:
        return {"slide": self.slide, "header_row": self.header_row + 1,
                "columns": {k: v + 1 for k, v in (("item", self.item_col), ("result", self.result_col),
                                                  ("plan", self.plan_col), ("this_week_plan", self.this_plan_col))
                            if v is not None},
                "rows": [t for _, t in self.rows]}


def classify_header(cells: list[str]) -> Optional[dict[str, Optional[int]]]:
    """머리 줄 → 열 역할. 과제 열과 (실적 또는 계획) 열이 있어야 보고 표로 본다."""
    item = result = None
    plans: list[tuple[int, bool]] = []   # (열, 다음 주라고 적혔나)
    for i, raw in enumerate(cells):
        t = raw.replace("\n", " ")
        if item is None and any(w in t for w in ITEM_WORDS) and not any(w in t for w in PLAN_WORDS + RESULT_WORDS):
            item = i
        elif any(w in t for w in PLAN_WORDS) or any(w in t for w in NEXT_WORDS):
            plans.append((i, any(w in t for w in NEXT_WORDS)))
        elif result is None and any(w in t for w in RESULT_WORDS):
            result = i
    if item is None and cells and (result is not None or plans):
        first = min([result] if result is not None else [] + [p for p, _ in plans])
        item = 0 if first > 0 else None
    if item is None or (result is None and not plans):
        return None
    plan = this_plan = None
    nexts = [p for p, nxt in plans if nxt]
    if nexts:
        plan = nexts[0]
        others = [p for p, nxt in plans if not nxt]
        this_plan = others[0] if others else None
    elif len(plans) >= 2:
        this_plan, plan = plans[0][0], plans[1][0]
    elif plans:
        p = plans[0][0]
        if result is not None and p < result:
            this_plan = p
        else:
            plan = p
    return {"item": item, "result": result, "plan": plan, "this_plan": this_plan}


def find_tables(prs: Any) -> list[TableMap]:
    found: list[TableMap] = []
    for s_no, slide in enumerate(prs.slides, 1):
        for shape in slide.shapes:
            if not getattr(shape, "has_table", False):
                continue
            table = shape.table
            for h in range(min(MAX_HEADER_ROWS, len(table.rows))):
                roles = classify_header([_cell_text(c) for c in table.rows[h].cells])
                if roles is None:
                    continue
                tm = TableMap(slide=s_no, shape_id=shape.shape_id, header_row=h, item_col=roles["item"],  # type: ignore[arg-type]
                              result_col=roles["result"], plan_col=roles["plan"], this_plan_col=roles["this_plan"])
                for r in range(h + 1, len(table.rows)):
                    tm.rows.append((r, _cell_text(table.rows[r].cells[tm.item_col])))
                found.append(tm)
                break
    return found


def placeholders(prs: Any) -> list[str]:
    out: set[str] = set()
    for frame in _text_frames(prs):
        out.update(re.findall(r"\{\{[^{}]{1,20}\}\}", frame.text))
    return sorted(out)


def _text_frames(prs: Any) -> Iterable[Any]:
    for slide in prs.slides:
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                yield shape.text_frame
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    for cell in row.cells:
                        yield cell.text_frame


# ---------------------------------------------------------------- 글상자 방식
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
LABELS = {"실적": "result", "계획": "plan"}
DETAIL = re.compile(r"^\s*[-·•※]\s*")


@dataclass
class BoxMap:
    slide: int
    result_id: Optional[int]
    plan_id: Optional[int]
    headings: dict[str, list[str]] = field(default_factory=dict)   # 칸 → 머리 줄 글

    def public(self) -> dict[str, Any]:
        return {"slide": self.slide, "result": self.result_id is not None, "plan": self.plan_id is not None,
                "headings": self.headings}


def _is_heading(p: Any) -> bool:
    text = p.text
    if not text.strip() or DETAIL.match(text) or text.startswith((" ", "\t")):
        return False
    return p._p.find(f"{A}pPr/{A}buChar") is not None or any(r.font.bold for r in p.runs)


def find_boxes(prs: Any) -> Optional[BoxMap]:
    """「실 적」 · 「계 획」 이름표 바로 아래의 글상자. 두 칸 중 하나라도 있으면 글상자 방식."""
    for s_no, slide in enumerate(prs.slides, 1):
        shapes = [sh for sh in slide.shapes if getattr(sh, "has_text_frame", False) and sh.has_text_frame]
        found: dict[str, Any] = {}
        for label in shapes:
            role = LABELS.get(_norm(label.text_frame.text))
            if role is None or role in found:
                continue
            bottom = label.top + label.height
            below = [sh for sh in shapes if sh is not label and sh.top >= bottom - label.height // 2
                     and sh.left < label.left + label.width and sh.left + sh.width > label.left
                     and len(sh.text_frame.paragraphs) > 1]
            if below:
                found[role] = min(below, key=lambda sh: sh.top - bottom)
        if found:
            bm = BoxMap(slide=s_no, result_id=found["result"].shape_id if "result" in found else None,
                        plan_id=found["plan"].shape_id if "plan" in found else None)
            for role, sh in found.items():
                bm.headings[role] = [p.text.strip() for p in sh.text_frame.paragraphs if _is_heading(p)]
            return bm
    return None


def _protos(frame: Any) -> tuple[Any, Any]:
    """양식 글상자의 첫 머리 줄 · 첫 세부 줄 (없으면 첫 문단)."""
    paras = frame.paragraphs
    head = next((p for p in paras if _is_heading(p)), paras[0])
    detail = next((p for p in paras if DETAIL.match(p.text)), paras[-1])
    return head._p, detail._p


def _para(proto: Any, text: str) -> Any:
    p = copy.deepcopy(proto)
    runs = p.findall(f"{A}r")
    for extra in runs[1:] + p.findall(f"{A}br") + p.findall(f"{A}fld"):
        p.remove(extra)
    if runs:
        runs[0].find(f"{A}t").text = text
    else:
        from pptx.oxml import parse_xml

        r = parse_xml(f'<a:r xmlns:a="{A[1:-1]}"><a:t></a:t></a:r>')
        r.find(f"{A}t").text = text
        end = p.find(f"{A}endParaRPr")
        (end.addprevious(r) if end is not None else p.append(r))
    return p


def detail_text(line: str) -> str:
    """입력 한 줄 → 양식의 세부 줄 모양. 두 칸 이상 들여 쓴 줄은 한 단계 더 들인다."""
    indent = len(line) - len(line.lstrip(" \t"))
    body = DETAIL.sub("", line).strip()
    return ("    - " if indent >= 2 else "  - ") + body


def fill_box(frame: Any, items: list[dict[str, Any]], key: str, empty: str = "(입력 없음)") -> int:
    head, detail = _protos(frame)
    body = head.getparent()
    for p in list(body.findall(f"{A}p")):
        body.remove(p)
    count = 0
    for it in items:
        body.append(_para(head, it["title"]))
        lines = it.get(key) or []
        for line in lines or [empty]:
            body.append(_para(detail, detail_text(line) if lines else "  - " + empty))
        count += 1 + max(1, len(lines))
    return count


def _style(p: Any) -> dict[str, Any]:
    """문단 첫 글자 모양 (글꼴 · 크기 pt · 굵기 · 글머리 기호 여부). 정해지지 않은 값은 비운다."""
    run = next(iter(p.runs), None)
    font = run.font if run is not None else None
    size = font.size.pt if font is not None and font.size is not None else None
    return {"font": (font.name or "") if font is not None else "", "size_pt": size,
            "bold": bool(font.bold) if font is not None and font.bold is not None else False,
            "bullet": p._p.find(f"{A}pPr/{A}buChar") is not None, "text": p.text[:60]}


def box_styles(path: Path) -> dict[str, Any]:
    """Engine 4.18.0 시험 출력 점검: 칸마다 첫 머리 줄 · 첫 세부 줄의 모양과 줄 수. 표 방식이면 빈 값."""
    prs = Presentation(str(path))
    boxes = find_boxes(prs)
    if boxes is None:
        return {}
    slide = prs.slides[boxes.slide - 1]
    by_id = {sh.shape_id: sh for sh in slide.shapes}
    out: dict[str, Any] = {}
    for role, sid in (("result", boxes.result_id), ("plan", boxes.plan_id)):
        if sid is None:
            continue
        paras = by_id[sid].text_frame.paragraphs
        head = next((p for p in paras if _is_heading(p)), None)
        detail = next((p for p in paras if DETAIL.match(p.text)), None)
        out[role] = {"heading": _style(head) if head is not None else None,
                     "detail": _style(detail) if detail is not None else None, "lines": len(paras)}
    return out

def analyze(path: Path) -> dict[str, Any]:
    """양식 점검: 찾은 실적 · 계획 자리, 자리 표시, 주의할 점. 파일을 바꾸지 않는다."""
    prs = Presentation(str(path))
    boxes = find_boxes(prs)
    tables = [] if boxes else find_tables(prs)
    warnings: list[str] = []
    if boxes:
        if boxes.result_id is None:
            warnings.append("「실 적」 글상자를 찾지 못했습니다.")
        if boxes.plan_id is None:
            warnings.append("「계 획」 글상자를 찾지 못했습니다.")
    elif not tables:
        warnings.append("「실 적」 · 「계 획」 이름표 아래 글상자나 「과제 · 계획 · 실적」 표를 찾지 못했습니다.")
    for t in tables:
        if t.result_col is None:
            warnings.append(f"{t.slide}쪽 표에 실적 열이 없습니다.")
        if t.plan_col is None:
            warnings.append(f"{t.slide}쪽 표에 다음 주 계획 열이 없습니다.")
    return {"slides": len(prs.slides), "mode": "textbox" if boxes else ("table" if tables else ""),
            "boxes": boxes.public() if boxes else None, "tables": [t.public() for t in tables],
            "placeholders": placeholders(prs), "warnings": warnings}


# ---------------------------------------------------------------- 채우기
def week_values(week: date) -> dict[str, str]:
    monday = week - timedelta(days=week.weekday())
    nth = (week.day - 1) // 7 + 1
    return {"{{보고일}}": f"{week.year}.{week.month:02d}.{week.day:02d}",
            "{{주차}}": f"{week.month}월 {nth}주차",
            "{{기간}}": f"{monday.month}/{monday.day}~{week.month}/{week.day}"}


def merge_texts(texts: Iterable[str]) -> list[str]:
    """여러 담당의 글 → 줄 목록. 빈 줄 · 같은 줄은 한 번만."""
    out: list[str] = []
    seen: set[str] = set()
    for t in texts:
        for line in (t or "").splitlines():
            line = line.rstrip()
            key = _norm(line)
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(line)
    return out


def number_conflicts(texts_by_person: dict[str, str]) -> list[str]:
    """Engine 4.13.0: 같은 과제에서 담당끼리 숫자만 다른 줄(예: 「시제품 3대 측정」 · 「시제품 4대 측정」).
    합치지 않고 두 줄 모두 남긴 채 알린다. 서로 다른 개인 기여는 그대로 구분한다."""
    seen: dict[str, tuple[str, str]] = {}
    out: list[str] = []
    for person, text in texts_by_person.items():
        for line in (text or "").splitlines():
            if not re.search(r"\d", line):
                continue
            skeleton = re.sub(r"\d+(?:[.,]\d+)?", "#", _norm(line))
            prev = seen.get(skeleton)
            if prev and prev[0] != person and _norm(prev[1]) != _norm(line):
                out.append(f"{prev[1].strip()} ↔ {line.strip()}")
            seen.setdefault(skeleton, (person, line))
    return out


def set_cell_lines(cell: Any, lines: list[str]) -> None:
    """칸의 첫 문단 · 첫 글자 모양을 본떠 줄마다 문단을 만든다."""
    tf = cell.text_frame
    paras = tf.paragraphs
    first_p = paras[0]._p
    first_r = first_p.find("{http://schemas.openxmlformats.org/drawingml/2006/main}r")
    proto_p = copy.deepcopy(first_p)
    for r in proto_p.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}r") + \
            proto_p.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}br") + \
            proto_p.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}fld"):
        proto_p.remove(r)
    proto_r = copy.deepcopy(first_r) if first_r is not None else None
    body = first_p.getparent()
    for p in list(body.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}p")):
        body.remove(p)
    for line in lines or [""]:
        p = copy.deepcopy(proto_p)
        end = p.find("{http://schemas.openxmlformats.org/drawingml/2006/main}endParaRPr")
        if proto_r is not None:
            r = copy.deepcopy(proto_r)
            r.find("{http://schemas.openxmlformats.org/drawingml/2006/main}t").text = line
        else:
            from pptx.oxml import parse_xml
            r = parse_xml('<a:r xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:t></a:t></a:r>')
            r.find("{http://schemas.openxmlformats.org/drawingml/2006/main}t").text = line
        if end is not None:
            end.addprevious(r)
        else:
            p.append(r)
        body.append(p)


def _append_row(table: Any, like_row: int) -> int:
    tr = copy.deepcopy(table._tbl.tr_lst[like_row])
    table._tbl.append(tr)
    return len(table._tbl.tr_lst) - 1


def _match(row_text: str, title: str) -> bool:
    a, b = _norm(row_text), _norm(title)
    return bool(a) and bool(b) and (a == b or a in b or b in a)


def build(template: Path, out: Path, week: date, items: list[dict[str, Any]]) -> dict[str, Any]:
    """items: [{"title", "result_lines", "plan_lines", "this_plan_lines"}] (보고 순서). 초안을 out 에 쓴다."""
    prs = Presentation(str(template))
    boxes = find_boxes(prs)
    if boxes is not None:
        return _build_boxes(prs, boxes, out, week, items)
    tables = find_tables(prs)
    if not tables:
        raise ValueError("양식에서 실적 · 계획 자리를 찾지 못했습니다.")
    tm = tables[0]
    slide = prs.slides[tm.slide - 1]
    table = next(s for s in slide.shapes if s.shape_id == tm.shape_id).table
    used: set[int] = set()
    filled, added = [], []
    for it in items:
        row = next((r for r, text in tm.rows if r not in used and _match(text, it["title"])), None)
        if row is None:
            like = tm.rows[-1][0] if tm.rows else tm.header_row
            row = _append_row(table, like)
            set_cell_lines(table.cell(row, tm.item_col), [it["title"]])
            added.append(it["title"])
        used.add(row)
        for col, key in ((tm.result_col, "result_lines"), (tm.plan_col, "plan_lines"), (tm.this_plan_col, "this_plan_lines")):
            if col is not None:
                set_cell_lines(table.cell(row, col), it.get(key) or [])
        filled.append(it["title"])
    untouched = [text for r, text in tm.rows if r not in used and text]
    _replace_placeholders(prs, week)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    warnings = []
    if added:
        warnings.append("양식 표에 없던 과제를 줄을 늘려 넣었습니다: " + ", ".join(added))
    if untouched:
        warnings.append("이번 보고 과제와 맞지 않아 그대로 둔 줄: " + ", ".join(untouched))
    if len(tables) > 1:
        warnings.append(f"보고 표가 {len(tables)}개라 {tm.slide}쪽 표만 채웠습니다.")
    return {"filled": filled, "added": added, "untouched": untouched, "warnings": warnings, "slide": tm.slide}


def _replace_placeholders(prs: Any, week: date) -> None:
    values = week_values(week)
    for frame in _text_frames(prs):
        for p in frame.paragraphs:
            for r in p.runs:
                for k, v in values.items():
                    if k in r.text:
                        r.text = r.text.replace(k, v)


MAX_LINES = 32   # 양식 1쪽 글상자에 무리 없이 들어가는 줄 수 (12/28 보고 실적 칸 28줄)


def _build_boxes(prs: Any, boxes: BoxMap, out: Path, week: date, items: list[dict[str, Any]]) -> dict[str, Any]:
    slide = prs.slides[boxes.slide - 1]
    by_id = {sh.shape_id: sh for sh in slide.shapes}
    lines: dict[str, int] = {}
    for role, sid, key in (("result", boxes.result_id, "result_lines"), ("plan", boxes.plan_id, "plan_lines")):
        if sid is not None:
            lines[role] = fill_box(by_id[sid].text_frame, items, key)
    _replace_placeholders(prs, week)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    warnings = []
    missing = [it["title"] for it in items if not it.get("result_lines") and not it.get("plan_lines")]
    if missing:
        warnings.append("입력이 없어 「(입력 없음)」으로 둔 과제: " + ", ".join(missing))
    long = [("실적" if r == "result" else "계획") for r, n in lines.items() if n > MAX_LINES]
    if long:
        warnings.append(f"{' · '.join(long)} 칸이 {MAX_LINES}줄을 넘어 쪽 아래로 넘칠 수 있습니다. 줄을 줄여 주세요.")
    return {"mode": "textbox", "filled": [it["title"] for it in items], "added": [], "untouched": [],
            "lines": lines, "warnings": warnings, "slide": boxes.slide}
