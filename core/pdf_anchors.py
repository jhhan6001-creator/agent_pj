"""Deterministic PDF evidence. Coordinates are unrotated PyMuPDF points, top-left origin."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from .units import parse_quantity

log = logging.getLogger(__name__)
NUM = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
QTY = re.compile(rf"(?<![\w.])({NUM})\s*(mW/cm²|J/cm²|[kM]?Hz|[mµμu]?A|m?V|k?Ω|m?W|°C|℃|nm|[mµμu]?s|%|dB)(?![A-Za-z0-9/])")


def enabled():
    return os.getenv("RDAX_CLAIMS", "on").lower() not in {"off", "0", "false"}


@dataclass(frozen=True)
class DatasheetParam:
    param: str
    symbol: str
    condition: str
    column: str
    value: str
    unit: str


def _anchor(sha, doc_id, page, bbox, text, kind, **kw):
    box = [round(float(v), 2) for v in bbox]
    key = json.dumps([sha, page, box, text], ensure_ascii=False)
    aid = hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()[:16]
    return dict(doc_id=doc_id, page=page, anchor_id=aid, bbox=box, text=text, kind=kind, **kw)


def _cell_anchors(pg, sha, doc_id):
    names = {"parameter": "param", "param": "param", "항목": "param", "매개변수": "param",
             "symbol": "symbol", "기호": "symbol", "conditions": "condition", "condition": "condition",
             "testconditions": "condition", "조건": "condition", "unit": "unit", "units": "unit", "단위": "unit",
             "minimum": "min", "min": "min", "최소": "min", "typical": "typ", "typ": "typ", "대표": "typ",
             "maximum": "max", "max": "max", "최대": "max"}
    finder = pg.find_tables()
    for table in finder.tables:
        cells = [[" ".join((c or "").split()) for c in r] for r in table.extract()]
        if not cells:
            continue
        keys = [names.get(h.casefold().replace(" ", "").strip("."), "") for h in cells[0]]
        for i, row in enumerate(cells):
            fields = dict(zip(keys, row))
            for j, (bbox, text) in enumerate(zip(table.rows[i].cells, row)):
                if not bbox or not text:
                    continue
                extra = {"row_header": row[0], "column_header": cells[0][j]}
                if i and keys[j] in {"min", "typ", "max"} and re.fullmatch(NUM, text):
                    param = DatasheetParam(fields.get("param") or row[0], fields.get("symbol", ""),
                                           fields.get("condition", ""), keys[j], text, fields.get("unit", ""))
                    extra.update(asdict(param))
                yield _anchor(sha, doc_id, pg.number + 1, bbox, text, "cell", **extra)


def extract_anchors(data: bytes, doc_id: str) -> list[dict]:
    import pymupdf as pdf
    sha = hashlib.sha256(data).hexdigest()
    result = []
    with pdf.open(stream=data, filetype="pdf") as doc:
        for pg in doc:
            lines = defaultdict(list)
            for word in pg.get_text("words"):
                lines[word[5:7]].append(word)
            if not lines:
                result.append(_anchor(sha, doc_id, pg.number + 1, pg.rect, "", "needs_ocr"))
                continue
            for words in lines.values():
                text, spans = "", []
                for word in words:
                    start = len(text)
                    text += word[4] + " "
                    spans.append((start, len(text) - 1, word[:4]))
                text = text.rstrip()
                bbox = pdf.Rect()
                for _, _, coords in spans:
                    bbox |= pdf.Rect(coords)
                line = _anchor(sha, doc_id, pg.number + 1, bbox, text, "line")
                result.append(line)
                for m in QTY.finditer(text):
                    box = pdf.Rect()
                    for start, end, coords in spans:
                        if start < m.end() and end > m.start():
                            box |= pdf.Rect(coords)
                    val, unit = m.groups()
                    q = parse_quantity(f"{val} {unit}")
                    if q:
                        result.append(_anchor(sha, doc_id, pg.number + 1, box, m[0], "quantity", value=val,
                                              unit=unit, normalized=str(q.value), context=text,
                                              line_id=line["anchor_id"]))
            try:
                result.extend(_cell_anchors(pg, sha, doc_id))
            except Exception:
                log.warning("표 앵커 추출 생략 p.%d", pg.number + 1, exc_info=True)
    return result


def index_pdf(fts, src, path: Path) -> None:
    if not enabled() or path.suffix.lower() != ".pdf":
        return
    try:
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != src["content_sha256"]:
            return
        anchors = extract_anchors(data, src["doc_id"])
        fts.replace_pdf_anchors(src, path.resolve(), anchors)
    except Exception:
        log.warning("PDF 앵커 색인 실패", exc_info=True)
