"""Platform 4.89.0 · 개인방 자료: 그림 · PDF · 표 입력과 읽은 범위 · 실패 복구 (RD-AX 5.0 작업 단위 06, ADR 091).

설계 기준: 통합설계안 v1.2 4.2(자료) · 4.3(멀티모달 입력과 실패 경험) · 12장(개인 자료 저장 · 삭제) · 13.1(`asset`),
AX 코파일럿 · AI 엔진 통합개발기준 2.4(처리 비용) · 단위 06 행.

- 개인방 자료는 올린 사람만 읽는다. 소유자는 불변 계정 번호(ADR 078)이고 판정은 data_scope.decide(personal) 한 곳이다.
  팀 과제 업로드(inputs) · 설계함과 저장 위치를 나눈다. 개인 업로드가 팀 설계함 등록을 일으키지 않는다.
- 상태: 검사 중(checking) → 읽는 중(reading) → 사용 가능(ready) / 일부 읽음(partial) / 열 수 없음(failed) / 이름만 보관(kept).
  한 파일이 실패해도 방 전체를 막지 않는다. 실패한 파일만 다시 올린다(같은 자료 번호).
- 읽은 범위를 숫자로 남긴다: 「3열 12행을 읽었습니다」 · 「18쪽 중 16쪽을 읽었습니다. 7·8쪽은 글자가 없는 쪽입니다」.
  빈 칸을 0으로 채우지 않는다. 숨김 시트 · 외부 참조 · 매크로는 읽지 않는다. 파일 이름만 읽고 내용을 안다고 말하지 않게
  답을 만들 때 이 범위를 함께 넘긴다.
- 그림은 원본과 표시본(긴 변 1600px, 촬영 정보 제거)을 나눈다. 그림을 받는 경로가 없으면 그 사실을 알리고 고르게 한다.
- STEP · DXF · HEX 같은 공학 원본은 형식만 확인하고 이름만 보관한다(개인용 격리 처리기가 준비되기 전, 4.3).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import uuid
import zipfile
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional
from xml.etree import ElementTree

from . import data_scope as ds
from .db_utils import connect, retry_locked

MAX_BYTES = 15 * 1024 * 1024          # 아이디어방과 같은 한도
MAX_TEXT = 20000                      # 한 자료에서 보관할 글자 수(모델에는 질문 예산만큼만 보낸다)
MAX_PDF_PAGES = 60
MAX_SHEETS = 5
MAX_ROWS = 200
MAX_COLS = 30
MAX_SLIDES = 80
DISPLAY_EDGE = 1600
UNATTACHED_HOURS = 24                 # 방에 붙지 않은 자료 정리
PER_ROOM = 30                         # 방 하나에 둘 자료 수
MAX_PASTE = 60000

TEXT_EXT = {"txt", "md"}
TABLE_EXT = {"csv", "tsv", "xlsx", "xlsm"}
IMAGE_EXT = {"png", "jpg", "jpeg", "webp"}
PDF_EXT = {"pdf"}
OFFICE_EXT = {"docx", "pptx"}
ENGINEERING_EXT = {"step", "stp", "dxf", "hex", "igs", "iges", "stl"}
LEGACY_EXT = {"hwp", "hwpx", "doc", "xls", "ppt"}  # 받아 두되 글자를 읽지 못한다고 알린다

SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "png": (b"\x89PNG",), "jpg": (b"\xff\xd8",), "jpeg": (b"\xff\xd8",), "webp": (b"RIFF",), "pdf": (b"%PDF",),
    "docx": (b"PK",), "pptx": (b"PK",), "xlsx": (b"PK",), "xlsm": (b"PK",), "hwpx": (b"PK",),
    "doc": (b"\xd0\xcf\x11\xe0",), "xls": (b"\xd0\xcf\x11\xe0",), "ppt": (b"\xd0\xcf\x11\xe0",), "hwp": (b"\xd0\xcf\x11\xe0",),
    "hex": (b":",),
}

STATUSES = ("checking", "reading", "ready", "partial", "failed", "kept")
STATUS_LABEL = {"checking": "검사 중", "reading": "읽는 중", "ready": "사용 가능", "partial": "일부 읽음",
                "failed": "열 수 없음", "kept": "이름만 보관"}
USABLE = ("ready", "partial")         # 내용을 보낼 수 있는 상태
KIND_LABEL = {"text": "글", "table": "표", "image": "그림", "pdf": "PDF", "office": "문서", "engineering": "공학 원본", "legacy": "옛 형식"}

NOT_FOUND = "찾을 수 없거나 볼 수 없는 자료입니다."


class AssetError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "", extra: Optional[dict[str, Any]] = None):
        super().__init__(message)
        self.status, self.code, self.extra = status, code, extra or {}

    def detail(self) -> dict[str, Any]:
        return {"message": str(self), "code": self.code, **self.extra}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def ext_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def kind_of(ext: str) -> str:
    if ext in TEXT_EXT:
        return "text"
    if ext in TABLE_EXT:
        return "table"
    if ext in IMAGE_EXT:
        return "image"
    if ext in PDF_EXT:
        return "pdf"
    if ext in OFFICE_EXT:
        return "office"
    if ext in ENGINEERING_EXT:
        return "engineering"
    if ext in LEGACY_EXT:
        return "legacy"
    return ""


def clean_name(name: str) -> str:
    n = (name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    n = re.sub(r"[\x00-\x1f<>:\"|?*]", "_", n)[:120]
    return n


def check_upload(name: str, raw: bytes) -> tuple[str, str, str]:
    """이름 · 크기 · 확장자와 내용 일치를 검사한다. (이름, 확장자, 종류). 실패하면 AssetError."""
    name = clean_name(name)
    ext = ext_of(name)
    kind = kind_of(ext)
    if not name or not kind:
        raise AssetError(f"올릴 수 없는 형식입니다: {name or '이름 없음'} (그림 · PDF · 표 · 글 · 워드 · 파워포인트 · 공학 원본)", 400, "bad_type")
    if not raw:
        raise AssetError(f"파일이 비어 있습니다: {name}", 400, "empty")
    if len(raw) > MAX_BYTES:
        raise AssetError(f"파일이 너무 큽니다(15MB 이하): {name}", 413, "too_large")
    sigs = SIGNATURES.get(ext)
    if sigs and not raw.startswith(sigs):
        raise AssetError(f"파일 내용이 확장자와 맞지 않습니다: {name}", 400, "mismatch")
    return name, ext, kind


# ---------------------------------------------------------------- 형식별 읽기 (순수 함수)
@dataclass
class ReadResult:
    status: str                      # ready | partial | failed | kept
    summary: str                     # 사용자에게 그대로 보일 한두 문장
    text: str = ""                   # 모델에 넘길 글(인용 위치 표시 포함)
    range: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    display: Optional[bytes] = None  # 그림 표시본(PNG)


def _pages_label(nums: list[int]) -> str:
    """[7, 8, 9, 12] → "7–9·12쪽". 길면 앞 여섯 묶음만."""
    if not nums:
        return ""
    groups: list[list[int]] = []
    for n in sorted(nums):
        if groups and n == groups[-1][-1] + 1:
            groups[-1].append(n)
        else:
            groups.append([n])
    parts = [f"{g[0]}" if len(g) == 1 else (f"{g[0]}·{g[1]}" if len(g) == 2 else f"{g[0]}–{g[-1]}") for g in groups[:6]]
    return "·".join(parts) + ("…" if len(groups) > 6 else "") + "쪽"


def _cell(v: Any) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    return re.sub(r"\s+", " ", s)[:80]


def _table_text(rows: list[list[str]], label: str = "") -> str:
    lines = [f"[{label}]"] if label else []
    for i, r in enumerate(rows, 1):
        lines.append(f"{i}: " + " | ".join(c if c != "" else "(빈칸)" for c in r))
    return "\n".join(lines)


def read_delimited(data: str, *, delimiter: str = "") -> ReadResult:
    """CSV · TSV · 붙여 넣은 표. 빈 칸은 빈 칸으로 둔다(0으로 채우지 않는다)."""
    body = data.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not body.strip():
        return ReadResult("failed", "표에서 읽을 값이 없습니다. 내용이 있는 표를 다시 올려 주세요.")
    if not delimiter:
        first = body.split("\n", 1)[0]
        delimiter = "\t" if first.count("\t") >= max(1, first.count(",")) else ","
    raw_rows = [r for r in csv.reader(io.StringIO(body), delimiter=delimiter)]
    rows = [r for r in raw_rows if any(c.strip() for c in r)]
    if not rows:
        return ReadResult("failed", "표에서 읽을 값이 없습니다. 내용이 있는 표를 다시 올려 주세요.")
    cols = max(len(r) for r in rows)
    cut_rows = len(rows) > MAX_ROWS
    cut_cols = cols > MAX_COLS
    kept = [[_cell(c) for c in r[:MAX_COLS]] + [""] * (min(cols, MAX_COLS) - min(len(r), MAX_COLS)) for r in rows[:MAX_ROWS]]
    blanks = sum(1 for r in kept for c in r if c == "")
    shown_cols = min(cols, MAX_COLS)
    summary = f"{shown_cols}열 {len(kept)}행을 읽었습니다."
    if blanks:
        summary += f" 빈 칸 {blanks}개는 빈 칸으로 두었습니다."
    status = "ready"
    if cut_rows or cut_cols:
        status = "partial"
        summary = (f"{cols}열 {len(rows)}행 중 앞 {shown_cols}열 {len(kept)}행만 읽었습니다."
                   + (f" 빈 칸 {blanks}개는 빈 칸으로 두었습니다." if blanks else ""))
    return ReadResult(status, summary, _table_text(kept)[:MAX_TEXT],
                      {"rows": len(rows), "cols": cols, "rows_read": len(kept), "cols_read": shown_cols, "blank_cells": blanks})


def read_text_file(raw: bytes) -> ReadResult:
    text = raw.decode("utf-8-sig", errors="replace")
    if not text.strip():
        return ReadResult("failed", "글이 비어 있습니다.")
    if len(text) > MAX_TEXT:
        return ReadResult("partial", f"글 {len(text):,}자 중 앞 {MAX_TEXT:,}자만 읽었습니다.", text[:MAX_TEXT],
                          {"chars": len(text), "chars_read": MAX_TEXT})
    return ReadResult("ready", f"글 {len(text):,}자를 읽었습니다.", text, {"chars": len(text), "chars_read": len(text)})


def read_xlsx(path: Path) -> ReadResult:
    """보이는 시트의 값만 읽는다. 매크로 실행 없음 · 외부 참조 안 따라감 · 숨김 시트 제외. 수식은 저장된 결과값만 쓴다."""
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    try:
        book = load_workbook(path, read_only=False, data_only=True, keep_links=False, keep_vba=False)
    except Exception:  # noqa: BLE001
        return ReadResult("failed", "엑셀 파일을 열지 못했습니다. 암호가 걸렸거나 손상된 파일일 수 있습니다. 값만 CSV로 저장해 다시 올려 주세요.")
    try:
        visible = [ws for ws in book.worksheets if ws.sheet_state == "visible"]
        hidden = [ws.title for ws in book.worksheets if ws.sheet_state != "visible"]
        sheets, parts, notes = [], [], []
        cut = False
        blanks_total = 0
        for ws in visible[:MAX_SHEETS]:
            rows: list[list[str]] = []
            last_row = last_col = 0
            for r_idx, row in enumerate(ws.iter_rows(values_only=True), 1):
                if r_idx > MAX_ROWS:
                    cut = True
                    break
                cells = [_cell(v) for v in row[:MAX_COLS]]
                if len(row) > MAX_COLS and any(v not in (None, "") for v in row[MAX_COLS:]):
                    cut = True
                if any(cells):
                    last_row = r_idx
                    last_col = max(last_col, max(i for i, c in enumerate(cells, 1) if c))
                rows.append(cells)
            rows = [r[:last_col] for r in rows[:last_row]]
            if not last_row:
                continue
            blanks = sum(1 for r in rows for c in r if c == "")
            blanks_total += blanks
            rng = f"{ws.title}!A1:{get_column_letter(last_col)}{last_row}"
            sheets.append({"name": ws.title, "range": rng, "rows": last_row, "cols": last_col, "blank_cells": blanks})
            parts.append(_table_text(rows, f"시트 {ws.title} · {rng}"))
        if len(visible) > MAX_SHEETS:
            cut = True
            notes.append(f"시트 {len(visible)}개 중 앞 {MAX_SHEETS}개만 읽었습니다.")
        if hidden:
            notes.append(f"숨김 시트 {len(hidden)}개는 읽지 않았습니다.")
        if path.suffix.lower() == ".xlsm":
            notes.append("매크로는 실행하지 않고 저장된 값만 읽었습니다.")
    finally:
        book.close()
    if not sheets:
        return ReadResult("failed", "보이는 시트에 값이 없습니다. 숨김 시트만 있거나 빈 파일일 수 있습니다.", notes=notes)
    head = " · ".join(f"{s['name']} {s['cols']}열 {s['rows']}행" for s in sheets)
    summary = f"시트 {len(sheets)}개({head})를 읽었습니다."
    if blanks_total:
        summary += f" 빈 칸 {blanks_total}개는 빈 칸으로 두었습니다."
    if notes:
        summary += " " + " ".join(notes)
    return ReadResult("partial" if cut else "ready", summary, "\n".join(parts)[:MAX_TEXT],
                      {"sheets": sheets, "hidden_sheets": len(hidden)}, notes)


def read_pdf(path: Path) -> ReadResult:
    """쪽마다 글자를 읽는다. 글자가 없는 쪽(그림 · 도면 · 스캔)은 번호로 알린다. [p.N] 으로 인용 위치를 남긴다."""
    try:
        import fitz  # PyMuPDF
    except ImportError:  # pragma: no cover
        return ReadResult("failed", "이 서버에 PDF 읽기 도구가 없습니다. 관리자에게 알려 주세요.")
    try:
        doc = fitz.open(str(path))
    except Exception:  # noqa: BLE001
        return ReadResult("failed", "PDF를 열지 못했습니다. 손상된 파일일 수 있습니다. 다시 저장해 올려 주세요.")
    with doc:
        if getattr(doc, "needs_pass", False) or getattr(doc, "is_encrypted", False):
            return ReadResult("failed", "암호가 걸린 PDF입니다. 암호를 푼 사본을 올려 주세요.")
        total = len(doc)
        read, blank, chunks = [], [], []
        size = 0
        limit_pages = min(total, MAX_PDF_PAGES)
        stopped_at = 0
        for i in range(limit_pages):
            try:
                t = doc[i].get_text().strip()
            except Exception:  # noqa: BLE001
                t = ""
            if not t:
                blank.append(i + 1)
                continue
            if size >= MAX_TEXT:
                stopped_at = i + 1
                break
            read.append(i + 1)
            piece = f"[p.{i + 1}] " + re.sub(r"[ \t]+", " ", t)
            chunks.append(piece)
            size += len(piece)
    if not read:
        return ReadResult("failed", f"{total}쪽 모두 글자가 없습니다(스캔 · 그림 PDF). 글자가 있는 PDF나 그림으로 올려 주세요.",
                          range={"pages": total, "pages_read": [], "pages_blank": blank})
    summary = f"{total}쪽 중 {len(read)}쪽을 읽었습니다."
    if blank:
        summary += f" {_pages_label(blank)}은 글자가 없는 쪽(그림 · 도면)입니다."
    partial = bool(blank) or limit_pages < total or bool(stopped_at)
    if stopped_at or limit_pages < total:
        last = read[-1]
        summary += f" 분량이 많아 {last}쪽까지만 읽었습니다."
    return ReadResult("partial" if partial else "ready", summary, "\n".join(chunks)[:MAX_TEXT],
                      {"pages": total, "pages_read": read, "pages_blank": blank})


def read_docx(path: Path) -> ReadResult:
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path) as z:
            root = ElementTree.fromstring(z.read("word/document.xml"))
            has_media = any(n.startswith("word/media/") for n in z.namelist())
    except Exception:  # noqa: BLE001
        return ReadResult("failed", "워드 파일을 열지 못했습니다. 다시 저장하거나 PDF로 올려 주세요.")
    paras, tables = [], 0
    for el in root.iter():
        if el.tag == f"{ns}tbl":
            tables += 1
        if el.tag == f"{ns}p":
            t = "".join(x.text or "" for x in el.iter(f"{ns}t")).strip()
            if t:
                paras.append(t)
    text = "\n".join(paras)
    if not text.strip():
        return ReadResult("failed", "워드 파일에서 글자를 찾지 못했습니다. 그림만 있는 문서일 수 있습니다.")
    notes = []
    if has_media:
        notes.append("그림 · 수식 · 배치는 읽지 않았습니다. 확인이 필요하면 원본을 열어 보세요.")
    summary = f"문단 {len(paras)}개" + (f"(표 {tables}개 포함)" if tables else "") + "의 글자를 읽었습니다."
    cut = len(text) > MAX_TEXT
    if cut:
        summary += f" 분량이 많아 앞 {MAX_TEXT:,}자만 읽었습니다."
    if notes:
        summary += " " + notes[0]
    return ReadResult("partial" if (cut or has_media) else "ready", summary, text[:MAX_TEXT],
                      {"paragraphs": len(paras), "tables": tables, "has_media": has_media}, notes)


def read_pptx(path: Path) -> ReadResult:
    try:
        from pptx import Presentation

        slides = list(Presentation(str(path)).slides)
    except Exception:  # noqa: BLE001
        return ReadResult("failed", "파워포인트 파일을 열지 못했습니다. 다시 저장하거나 PDF로 올려 주세요.")
    total = len(slides)
    read, empty, chunks = [], [], []
    for i, slide in enumerate(slides[:MAX_SLIDES], 1):
        t = " ".join(sh.text_frame.text for sh in slide.shapes if getattr(sh, "has_text_frame", False)).strip()
        if t:
            read.append(i)
            chunks.append(f"[slide {i}] " + re.sub(r"\s+", " ", t))
        else:
            empty.append(i)
    if not read:
        return ReadResult("failed", f"슬라이드 {total}장에서 글자를 찾지 못했습니다. 그림만 있는 발표 자료일 수 있습니다.")
    summary = f"슬라이드 {total}장 중 {len(read)}장에서 글자를 읽었습니다."
    if empty:
        summary += f" {len(empty)}장은 글자가 없습니다."
    summary += " 그림 · 도형 배치는 읽지 않았습니다."
    text = "\n".join(chunks)
    cut = total > MAX_SLIDES or len(text) > MAX_TEXT
    return ReadResult("partial" if (cut or empty) else "ready", summary, text[:MAX_TEXT],
                      {"slides": total, "slides_read": read, "slides_empty": empty})


def read_image(raw: bytes) -> ReadResult:
    """크기만 확인하고 표시본을 만든다. 그림 속 글자는 여기서 읽지 않는다(그림을 받는 경로가 읽는다)."""
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            w, h = im.size
            disp = ImageOps.exif_transpose(im)
            if disp.mode not in ("RGB", "RGBA", "L"):
                disp = disp.convert("RGBA" if "A" in disp.getbands() else "RGB")
            disp.thumbnail((DISPLAY_EDGE, DISPLAY_EDGE))
            out = io.BytesIO()
            disp.save(out, format="PNG", optimize=True)  # 촬영 정보(EXIF · 위치)는 표시본에 남기지 않는다
    except Exception:  # noqa: BLE001
        return ReadResult("failed", "그림을 열지 못했습니다. PNG나 JPG로 다시 저장해 올려 주세요.")
    return ReadResult("ready", f"그림 {w}×{h}을 받았습니다. 축척이 없는 그림에서 실제 치수는 확정하지 않습니다.", "",
                      {"width": w, "height": h}, display=out.getvalue())


def read_asset(path: Path, ext: str) -> ReadResult:
    kind = kind_of(ext)
    if kind == "text":
        return read_text_file(path.read_bytes())
    if ext in ("csv", "tsv"):
        raw = path.read_bytes()
        try:
            data = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            data = raw.decode("cp949", errors="replace")
        return read_delimited(data, delimiter="\t" if ext == "tsv" else "")
    if ext in ("xlsx", "xlsm"):
        return read_xlsx(path)
    if kind == "pdf":
        return read_pdf(path)
    if ext == "docx":
        return read_docx(path)
    if ext == "pptx":
        return read_pptx(path)
    if kind == "image":
        return read_image(path.read_bytes())
    if kind == "engineering":
        return ReadResult("kept", f"{ext.upper()} 형식을 확인했습니다. 개인방에서는 파일 이름만 보관합니다. 내용 검토는 과제의 설계함에서 전용 도구로 합니다.",
                          range={"format": ext.upper()})
    if kind == "legacy":
        return ReadResult("failed", f"{ext.upper()} 형식은 글자를 읽지 못합니다. PDF나 최신 형식(docx · xlsx · pptx)으로 저장해 다시 올려 주세요.")
    return ReadResult("failed", "이 형식은 읽지 못합니다.")


# ---------------------------------------------------------------- 저장소
_DDL = (
    """CREATE TABLE IF NOT EXISTS me_assets(
        asset_id TEXT PRIMARY KEY, owner TEXT NOT NULL, room_id TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, ext TEXT NOT NULL,
        kind TEXT NOT NULL, size INTEGER NOT NULL DEFAULT 0, sha256 TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'checking',
        summary TEXT NOT NULL DEFAULT '', range_json TEXT NOT NULL DEFAULT '{}', notes_json TEXT NOT NULL DEFAULT '[]',
        text TEXT NOT NULL DEFAULT '', has_display INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1,
        source TEXT NOT NULL DEFAULT 'upload', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS me_assets_owner ON me_assets(owner, room_id, created_at)",
)


def _mine(account: str, owner: str) -> bool:
    return ds.decide(ds.Subject(account, "member"), ds.Resource("personal", owner=owner)).allowed


def _rowdict(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


def _owner_dir(owner: str) -> str:
    """파일 경로에 계정 번호를 그대로 쓰지 않는다(경로 문자 안전 · 추정 방지)."""
    return hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]


class AssetStore:
    def __init__(self, db_path: Path, root: Optional[Path] = None, *, clock: Callable[[], str] = now_iso):
        self._db = db_path
        self._root = root or (Path(db_path).parent / "me_assets")
        self._now = clock
        with closing(connect(db_path)) as conn, conn:
            for stmt in _DDL:
                conn.execute(stmt)

    # ------------------------------------------------------------ 내부
    def _conn(self) -> Any:
        conn = connect(self._db)
        conn.row_factory = _rowdict
        return conn

    def _one(self, sql: str, args: tuple[Any, ...] = ()) -> Optional[dict[str, Any]]:
        with closing(self._conn()) as conn:
            return conn.execute(sql, args).fetchone()

    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(self._conn()) as conn:
            return conn.execute(sql, args).fetchall()

    def _dir(self, owner: str) -> Path:
        return self._root / _owner_dir(owner)

    def path_of(self, a: dict[str, Any]) -> Path:
        return self._dir(a["owner"]) / f"{a['asset_id']}.{a['ext']}"

    def display_path_of(self, a: dict[str, Any]) -> Path:
        return self._dir(a["owner"]) / f"{a['asset_id']}.display.png"

    def _row(self, owner: str, asset_id: str) -> dict[str, Any]:
        a = self._one("SELECT * FROM me_assets WHERE asset_id=?", (asset_id,)) if owner and asset_id else None
        if a is None or not _mine(owner, a["owner"]):
            raise AssetError(NOT_FOUND, 404, "not_found")  # 남의 자료는 있는지조차 드러내지 않는다
        return a

    @staticmethod
    def out(a: dict[str, Any]) -> dict[str, Any]:
        """화면에 보낼 자료 정보. 본문(text)은 싣지 않는다."""
        return {"asset_id": a["asset_id"], "room_id": a["room_id"], "name": a["name"], "ext": a["ext"], "kind": a["kind"],
                "kind_label": KIND_LABEL.get(a["kind"], a["kind"]), "size": a["size"], "status": a["status"],
                "status_label": STATUS_LABEL.get(a["status"], a["status"]), "summary": a["summary"],
                "range": json.loads(a["range_json"] or "{}"), "notes": json.loads(a["notes_json"] or "[]"),
                "has_display": bool(a["has_display"]), "revision": a["revision"], "source": a["source"],
                "sha256_short": (a["sha256"] or "")[:12], "created_at": a["created_at"], "updated_at": a["updated_at"]}

    # ------------------------------------------------------------ 올리기 · 읽기
    @retry_locked
    def create(self, owner: str, name: str, raw: bytes, *, room_id: str = "", source: str = "upload") -> dict[str, Any]:
        """검사를 통과한 파일을 저장하고 「검사 중」으로 둔다. 내용 읽기는 process() 가 한다."""
        if not owner:
            raise AssetError(NOT_FOUND, 404, "not_found")
        name, ext, kind = check_upload(name, raw)
        if room_id:
            n = self._one("SELECT count(*) AS n FROM me_assets WHERE owner=? AND room_id=?", (owner, room_id))
            if n and n["n"] >= PER_ROOM:
                raise AssetError(f"한 방에는 자료를 {PER_ROOM}개까지 둘 수 있습니다. 쓰지 않는 자료를 지운 뒤 올려 주세요.", 409, "room_full")
        aid = f"a_{uuid.uuid4().hex[:12]}"
        now = self._now()
        d = self._dir(owner)
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{aid}.{ext}").write_bytes(raw)
        with closing(self._conn()) as conn, conn:
            conn.execute("INSERT INTO me_assets(asset_id, owner, room_id, name, ext, kind, size, sha256, status, source, created_at, updated_at) "
                         "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                         (aid, owner, room_id, name, ext, kind, len(raw), hashlib.sha256(raw).hexdigest(), "checking", source, now, now))
        return self.out(self._row(owner, aid))

    @retry_locked
    def replace(self, owner: str, asset_id: str, name: str, raw: bytes) -> dict[str, Any]:
        """실패한 파일만 다시 올린다: 같은 자료 번호, 판 +1. 이미 보낸 질문의 기록은 바뀌지 않는다(판으로 구분)."""
        a = self._row(owner, asset_id)
        name, ext, kind = check_upload(name or a["name"], raw)
        old = self.path_of(a)
        old.unlink(missing_ok=True)
        self.display_path_of(a).unlink(missing_ok=True)
        now = self._now()
        (self._dir(owner) / f"{asset_id}.{ext}").write_bytes(raw)
        with closing(self._conn()) as conn, conn:
            conn.execute("UPDATE me_assets SET name=?, ext=?, kind=?, size=?, sha256=?, status='checking', summary='', range_json='{}', "
                         "notes_json='[]', text='', has_display=0, revision=revision+1, updated_at=? WHERE asset_id=?",
                         (name, ext, kind, len(raw), hashlib.sha256(raw).hexdigest(), now, asset_id))
        return self.out(self._row(owner, asset_id))

    @retry_locked
    def _set(self, asset_id: str, **cols: Any) -> None:
        sets = ", ".join(f"{k}=?" for k in cols)
        with closing(self._conn()) as conn, conn:
            conn.execute(f"UPDATE me_assets SET {sets}, updated_at=? WHERE asset_id=?", (*cols.values(), self._now(), asset_id))

    def process(self, asset_id: str) -> Optional[dict[str, Any]]:
        """검사 중 → 읽는 중 → 결과. 그사이 지워졌으면 아무것도 쓰지 않는다. 읽기 도중 예외는 「열 수 없음」."""
        a = self._one("SELECT * FROM me_assets WHERE asset_id=?", (asset_id,))
        if a is None:
            return None
        rev = a["revision"]
        self._set(asset_id, status="reading")
        try:
            res = read_asset(self.path_of(a), a["ext"])
        except Exception:  # noqa: BLE001 — 한 파일의 실패가 방을 막지 않는다
            res = ReadResult("failed", "파일을 읽는 중 문제가 생겼습니다. 다시 올려 주세요.")
        cur = self._one("SELECT * FROM me_assets WHERE asset_id=?", (asset_id,))
        if cur is None or cur["revision"] != rev:
            return None  # 지웠거나 그사이 새 판을 올렸다
        if res.display is not None:
            self.display_path_of(a).write_bytes(res.display)
        self._set(asset_id, status=res.status, summary=res.summary[:600], range_json=json.dumps(res.range, ensure_ascii=False),
                  notes_json=json.dumps(res.notes, ensure_ascii=False), text=res.text[:MAX_TEXT], has_display=1 if res.display else 0)
        return self.out(self._one("SELECT * FROM me_assets WHERE asset_id=?", (asset_id,)))

    # ------------------------------------------------------------ 읽기 · 목록
    def get(self, owner: str, asset_id: str) -> dict[str, Any]:
        return self.out(self._row(owner, asset_id))

    def row(self, owner: str, asset_id: str) -> dict[str, Any]:
        """본문 포함 원래 행(답을 만들 때만)."""
        return self._row(owner, asset_id)

    def rows(self, owner: str, asset_ids: Iterable[str]) -> list[dict[str, Any]]:
        """요청한 순서대로, 내 것만. 없거나 남의 것은 빠진다."""
        out = []
        for aid in dict.fromkeys(str(x) for x in asset_ids if x):
            try:
                out.append(self._row(owner, aid))
            except AssetError:
                continue
        return out

    def list(self, owner: str, room_id: str = "", *, unattached: bool = False) -> list[dict[str, Any]]:
        if not owner:
            return []
        self.sweep(owner)
        if unattached:
            rows = self._all("SELECT * FROM me_assets WHERE owner=? AND room_id='' ORDER BY created_at", (owner,))
        elif room_id:
            rows = self._all("SELECT * FROM me_assets WHERE owner=? AND room_id=? ORDER BY created_at", (owner, room_id))
        else:
            rows = self._all("SELECT * FROM me_assets WHERE owner=? ORDER BY created_at DESC LIMIT 200", (owner,))
        return [self.out(a) for a in rows]

    @retry_locked
    def bind(self, owner: str, asset_ids: Iterable[str], room_id: str) -> None:
        """방이 정해지면(첫 메시지 · 보내기) 아직 방이 없던 자료를 그 방에 붙인다. 다른 방 자료는 옮기지 않는다."""
        ids = [str(x) for x in asset_ids if x]
        if not ids:
            return
        with closing(self._conn()) as conn, conn:
            conn.execute(f"UPDATE me_assets SET room_id=?, updated_at=? WHERE owner=? AND room_id='' AND asset_id IN ({','.join('?' * len(ids))})",
                         (room_id, self._now(), owner, *ids))

    # ------------------------------------------------------------ 지우기
    def _unlink(self, a: dict[str, Any]) -> None:
        self.path_of(a).unlink(missing_ok=True)
        self.display_path_of(a).unlink(missing_ok=True)

    @retry_locked
    def delete(self, owner: str, asset_id: str) -> dict[str, Any]:
        """자료 치우기: 파일과 읽은 글을 지운다. 이미 보낸 답에는 「지운 자료」로 남는다(본문 없이 이름만)."""
        a = self._row(owner, asset_id)
        self._unlink(a)
        with closing(self._conn()) as conn, conn:
            conn.execute("DELETE FROM me_assets WHERE asset_id=?", (asset_id,))
        return {"deleted": asset_id}

    @retry_locked
    def purge_room(self, owner: str, room_id: str = "") -> int:
        """방 영구 삭제 · 계정 정리와 함께 지운다. room_id 가 비면 그 계정의 자료 전부."""
        if room_id:
            rows = self._all("SELECT * FROM me_assets WHERE owner=? AND room_id=?", (owner, room_id))
        else:
            rows = self._all("SELECT * FROM me_assets WHERE owner=?", (owner,))
        for a in rows:
            self._unlink(a)
        with closing(self._conn()) as conn, conn:
            for a in rows:
                conn.execute("DELETE FROM me_assets WHERE asset_id=?", (a["asset_id"],))
        if not room_id:
            shutil.rmtree(self._dir(owner), ignore_errors=True)
        return len(rows)

    @retry_locked
    def sweep(self, owner: str = "") -> int:
        """방에 붙지 않은 채 하루가 지난 자료를 지운다(보내지 않은 첨부)."""
        before = (datetime.now(timezone.utc) - timedelta(hours=UNATTACHED_HOURS)).isoformat()
        where, args = "room_id='' AND created_at<?", [before]
        if owner:
            where += " AND owner=?"
            args.append(owner)
        rows = self._all(f"SELECT * FROM me_assets WHERE {where}", tuple(args))
        for a in rows:
            self._unlink(a)
        if rows:
            with closing(self._conn()) as conn, conn:
                for a in rows:
                    conn.execute("DELETE FROM me_assets WHERE asset_id=?", (a["asset_id"],))
        return len(rows)


# ---------------------------------------------------------------- 답 만들 때 보낼 자료 묶기
FILE_BUDGET = 6000     # 11.3 단일 기능 질문의 근거 예산(약 1,000–3,000 토큰)에 맞춘 글자 수. 이번 질문 자료가 먼저 쓴다
EARLIER_CAP = 1500     # 앞 질문에 붙였던 자료는 한 개에 이만큼까지
MAX_IMAGES = 3
SENT_LABEL = {"all": "전부", "part": "일부", "name": "이름만", "image": "그림", "none": "보내지 않음"}


def pack_files(rows: dict[str, dict[str, Any]], meta: dict[str, dict[str, Any]], asset_ids: list[str], current_ids: list[str], *,
               image_input: bool, files_allowed: bool, display_path: Callable[[dict[str, Any]], Path]
               ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[Path]]:
    """(모델에 넣을 자료, 답에 남길 참조 기록, 함께 보낼 그림 표시본 경로).
    rows: 지금 남아 있는 자료 행(본문 포함), meta: 질문에 붙일 때 남긴 기록(지운 자료의 이름을 알려고). 순서는 asset_ids 그대로."""
    files: list[dict[str, Any]] = []
    refs: list[dict[str, Any]] = []
    images: list[Path] = []
    left = FILE_BUDGET
    cur = set(current_ids)
    for aid in asset_ids:
        m = meta.get(aid) or {}
        a = rows.get(aid)
        if a is None:
            refs.append({"asset_id": aid, "name": m.get("name", ""), "kind": m.get("kind", ""), "status": "deleted", "summary": "",
                         "sent": "none", "note": "지운 자료라 보내지 않았습니다."})
            continue
        ref = {"asset_id": aid, "name": a["name"], "kind": a["kind"], "status": a["status"], "summary": a["summary"],
               "revision": a["revision"], "sent": "none", "sent_chars": 0, "total_chars": len(a["text"] or ""), "note": ""}
        if m.get("revision") and m.get("revision") != a["revision"]:
            ref["note"] = f"질문 뒤 다시 올린 판({a['revision']}판)을 썼습니다."
        entry = {"name": a["name"], "kind_label": KIND_LABEL.get(a["kind"], a["kind"]), "summary": a["summary"], "text": "", "sent_label": ""}
        choice = m.get("send") or "content"
        if a["kind"] == "image":
            if image_input and choice != "name" and a["has_display"] and len(images) < MAX_IMAGES:
                images.append(display_path(a))
                entry.update(text="(그림을 함께 보냄)", sent_label=SENT_LABEL["image"])
                ref["sent"] = "image"
            else:
                entry.update(sent_label=SENT_LABEL["name"], summary="그림 · 이 경로로는 그림을 보내지 않아 파일 이름만 전달")
                ref.update(sent="name", note=ref["note"] or "그림을 받지 않는 경로라 파일 이름만 보냈습니다.")
        elif a["status"] not in USABLE or choice == "name":
            if a["status"] in ("checking", "reading", "failed"):
                ref["note"] = ref["note"] or "준비되지 않았거나 열지 못한 자료라 보내지 않았습니다."
                refs.append(ref)
                continue
            entry.update(sent_label=SENT_LABEL["name"])
            ref.update(sent="name")
        elif not files_allowed:
            entry.update(sent_label=SENT_LABEL["name"], summary="회사 정책으로 내용은 보내지 않음")
            ref.update(sent="name", note="회사 정책상 개인 모델에 파일 내용을 보내지 않아 이름만 보냈습니다.")
        else:
            cap = left if aid in cur else min(EARLIER_CAP, left)
            text = a["text"] or ""
            if cap < 200 or not text:
                entry.update(sent_label=SENT_LABEL["name"])
                ref.update(sent="name", note=ref["note"] or "질문 하나에 보낼 분량을 넘어 이름만 보냈습니다.")
            else:
                part = len(text) > cap
                entry.update(text=text[:cap], sent_label=SENT_LABEL["part" if part else "all"] + (f"(앞 {cap:,}자)" if part else ""))
                ref.update(sent="part" if part else "all", sent_chars=min(len(text), cap))
                if part:
                    ref["note"] = ref["note"] or f"분량이 많아 읽은 글 중 앞 {cap:,}자만 보냈습니다."
                left -= min(len(text), cap)
        files.append(entry)
        refs.append(ref)
    return files, refs, images
