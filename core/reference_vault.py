"""코어 PR 2 · 팀장 전용 사내 기준 자료실 (Lead-Only Reference Vault).

구현 단계에서는 비어 있다. 팀장이 배포 후 직접 업로드하며, 업로드 자료는 무조건 `visibility='lead_only'`,
`external_llm_allowed=0` 으로 저장한다. 일반 팀원에게는 존재 여부도 노출하지 않는다.

- 격리 경로: `workspace/_vault/{category}/{vault_id}/{rev}/` (정적 파일 경로 · 과제 폴더 · 공유 패키지에서 접근 불가)
- 메타데이터 추출은 로컬 결정적 파서만 쓴다(LLM · 임베딩 · 외부 전송 0회).
  · iar_baseline(.zip): 경로 탈출(Zip-slip) 차단 후 .ewp/.eww XML 에서 디바이스 · 구성 · 매크로 · Include · 링커 · 훅 추출
  · circuit_collection(.pdf/.net/.asc/.xlsx/.csv): 페이지 목차 · 리비전 후보 · RefDes · 넷명
  · lab_template(.xlsx/.json): 시트명 · 헤더 좌표 · 단위 · 채널 사전 구조
  · ppt_template(.pptx): 슬라이드 크기 · 레이아웃 · 글꼴 · 색 · 그림 슬롯 비율
- 검색 색인: 추출 요약만 FTS5 에 `tier='vault'`, `lead_only`, `external_llm_allowed=0` 으로 넣는다. Qdrant(외부 임베딩
  가능 경로)에는 넣지 않는다.
"""
from __future__ import annotations

import io
import json
import re
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Optional

from .db_utils import connect as db_connect, retry_locked
from .fts_index import FtsIndex, Viewer, sha256_bytes

CATEGORIES: dict[str, dict[str, Any]] = {
    "iar_baseline": {"label": "IAR 기준 프로젝트 ZIP", "exts": (".zip",),
                     "guide": "GD32F310 IAR 9.2 기준 프로젝트(.ewp/.eww 포함)를 ZIP 으로 올리세요."},
    "circuit_collection": {"label": "사내 미용기술 회로 모음집", "exts": (".pdf", ".net", ".asc", ".xlsx", ".csv"),
                           "guide": "회로 모음집 PDF, 넷리스트(.net/.asc) 또는 부품표(.xlsx/.csv)를 올리세요."},
    "lab_template": {"label": "사내 실측 양식", "exts": (".xlsx", ".json"),
                     "guide": "실측 기록 양식(.xlsx) 또는 채널 사전(.json)을 올리세요."},
    "ppt_template": {"label": "사내 발표 템플릿", "exts": (".pptx",),
                     "guide": "사내 발표 템플릿(.pptx)을 올리세요. 글꼴 · 색 · 그림 슬롯 비율만 추출합니다."},
}
VAULT_VISIBILITIES = ("lead_only", "team_readonly")
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MAX_ZIP_ENTRIES = 5000
MAX_ZIP_UNCOMPRESSED = 1024 * 1024 * 1024
VAULT_TIER = "vault"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reference_vault_items (
    vault_id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    current_rev INTEGER NOT NULL DEFAULT 1,
    sha256 TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'lead_only',
    external_llm_allowed INTEGER NOT NULL DEFAULT 0,
    extraction_status TEXT NOT NULL DEFAULT 'pending',
    manifest_json TEXT NOT NULL DEFAULT '{}',
    uploaded_by TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reference_vault_revisions (
    vault_id TEXT NOT NULL,
    rev INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    manifest_json TEXT NOT NULL DEFAULT '{}',
    uploaded_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (vault_id, rev)
);
CREATE TABLE IF NOT EXISTS reference_vault_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vault_id TEXT NOT NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


class VaultError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_filename(name: str) -> str:
    base = PureWindowsPath(PurePosixPath(str(name or "")).name).name
    base = re.sub(r"[^0-9A-Za-z가-힣._\-]+", "_", base).strip("._") or "upload"
    return base[:120]


# ---------------------------------------------------------------- 로컬 추출기 (LLM 0회)
_REFDES_RE = re.compile(r"\b(?:R|C|L|D|Q|U|J|TP|SW|F|Y|K|T|FB|P|LED)\d{1,4}\b")
_REV_RE = re.compile(r"\b(?:REV|Rev|rev)[\s.:_-]*([A-Z0-9][A-Z0-9.]{0,5})\b")


def _zip_member_ok(name: str) -> bool:
    if not name or name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name):
        return False
    parts = re.split(r"[\\/]+", name)
    return ".." not in parts


def _xml_root(data: bytes) -> Any:
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, load_dtd=False)
    return etree.fromstring(data, parser=parser)


def _ewp_options(root: Any) -> dict[str, dict[str, list[str]]]:
    """configuration 이름 → option 이름 → state 값 목록."""
    out: dict[str, dict[str, list[str]]] = {}
    for cfg in root.iter("configuration"):
        name = (cfg.findtext("name") or "").strip() or "default"
        opts = out.setdefault(name, {})
        for opt in cfg.iter("option"):
            oname = (opt.findtext("name") or "").strip()
            states = [(s.text or "").strip() for s in opt.findall("state")]
            if oname:
                opts.setdefault(oname, []).extend(s for s in states if s)
    return out


def _is_toolkit_path(p: str) -> bool:
    low = p.lower()
    return "$toolkit_dir$" in low or "program files" in low or low.startswith(("c:\\", "c:/", "/opt/", "/usr/"))


def extract_iar_zip(data: bytes) -> dict[str, Any]:
    import hashlib

    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise VaultError("BAD_ZIP", "ZIP 파일을 열 수 없습니다.") from exc
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise VaultError("ZIP_TOO_MANY", f"ZIP 항목이 너무 많습니다({len(infos)}개).")
    bad = [i.filename for i in infos if not _zip_member_ok(i.filename)]
    if bad:
        raise VaultError("ZIP_SLIP", f"경로 탈출 위험 항목이 있어 거부했습니다: {bad[:3]}")
    if sum(i.file_size for i in infos) > MAX_ZIP_UNCOMPRESSED:
        raise VaultError("ZIP_TOO_LARGE", "압축 해제 크기가 허용치를 넘습니다.")
    files: list[dict[str, Any]] = []
    projects: list[dict[str, Any]] = []
    workspaces: list[str] = []
    for info in infos:
        if info.is_dir():
            continue
        body = zf.read(info)
        files.append({"path": info.filename, "sha256": hashlib.sha256(body).hexdigest(), "bytes": info.file_size})
        low = info.filename.lower()
        if low.endswith(".eww"):
            workspaces.append(info.filename)
        if not low.endswith(".ewp"):
            continue
        try:
            root = _xml_root(body)
        except Exception as exc:  # noqa: BLE001
            projects.append({"path": info.filename, "error": f"XML 파싱 실패: {type(exc).__name__}"})
            continue
        cfgs = _ewp_options(root)
        proj: dict[str, Any] = {"path": info.filename, "configurations": sorted(cfgs), "per_config": {}}
        for cname, opts in cfgs.items():
            device = next(iter(opts.get("OGChipSelectEditMenu") or opts.get("OGChipSelectMenu") or []), "")
            includes = opts.get("CCIncludePath2", [])
            hooks = {k: v for k, v in opts.items() if re.search(r"(Pre|Post)Build|BuildAction", k) and any(v)}
            proj["per_config"][cname] = {
                "device": device.split("\t")[0].strip(),
                "defines": opts.get("CCDefines", []),
                "include_paths": [p for p in includes if not _is_toolkit_path(p)],
                "toolkit_include_count": sum(1 for p in includes if _is_toolkit_path(p)),
                "linker_icf": next(iter(opts.get("IlinkIcfFile", [])), ""),
                "build_hooks": sorted(hooks),
            }
        devices = sorted({c["device"] for c in proj["per_config"].values() if c["device"]})
        proj["devices"] = devices
        projects.append(proj)
    names = [f["path"] for f in files]
    return {
        "kind": "iar_baseline", "file_count": len(files), "files": files[:2000],
        "projects": projects, "workspaces": workspaces,
        "startup_files": [n for n in names if re.search(r"(^|/)startup_[^/]*\.(s|S|asm)$", n)],
        "system_files": [n for n in names if re.search(r"(^|/)system_[^/]*\.c$", n)],
        "linker_files": [n for n in names if n.lower().endswith(".icf")],
        "status": "extracted" if projects and not any("error" in p for p in projects) else ("partial" if projects else "partial"),
        "notes": [] if projects else ["ZIP 안에 .ewp 프로젝트 파일이 없습니다."],
    }


def _circuit_from_text(text: str) -> dict[str, Any]:
    refdes = sorted(set(_REFDES_RE.findall(text or "")), key=lambda r: (re.sub(r"\d", "", r), int(re.sub(r"\D", "", r) or 0)))
    revs = sorted(set(_REV_RE.findall(text or "")))
    return {"refdes": refdes[:2000], "revision_candidates": revs[:20]}


def extract_circuit(filename: str, data: bytes) -> dict[str, Any]:
    ext = Path(filename).suffix.lower()
    out: dict[str, Any] = {"kind": "circuit_collection", "format": ext.lstrip("."), "nets": [], "pages": 0, "toc": []}
    if ext == ".pdf":
        try:
            import fitz  # PyMuPDF (로컬)

            doc = fitz.open(stream=data, filetype="pdf")
            out["pages"] = doc.page_count
            out["toc"] = [{"level": lv, "title": t, "page": p} for lv, t, p in doc.get_toc()][:200]
            text = "\n".join(doc[i].get_text() for i in range(min(doc.page_count, 400)))
            doc.close()
        except Exception as exc:  # noqa: BLE001
            return {**out, "status": "failed", "notes": [f"PDF 파싱 실패: {type(exc).__name__}"]}
        out.update(_circuit_from_text(text))
        out["status"] = "extracted" if out["refdes"] or out["toc"] else "partial"
        return out
    if ext == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        cells: list[str] = []
        for ws in wb.worksheets:
            for row in ws.iter_rows(max_row=5000, values_only=True):
                cells.extend(str(v) for v in row if v not in (None, ""))
        wb.close()
        text = "\n".join(cells)
    else:
        text = data.decode("utf-8", errors="replace")
    out.update(_circuit_from_text(text))
    nets: list[str] = []
    if ext == ".asc":
        nets = re.findall(r"^FLAG\s+-?\d+\s+-?\d+\s+(\S+)", text, flags=re.MULTILINE)
    elif ext == ".net":
        nets = re.findall(r"\(name\s+\"?([^\"\)\s]+)\"?\)", text) or [
            tok for line in text.splitlines() if line and line[0] in "RCLDQUXrcldqux"
            for tok in line.split()[1:3]]
    elif ext in (".csv", ".xlsx"):
        nets = re.findall(r"\b(?:NET|net)[_:\s-]*([A-Z][A-Z0-9_\-]{1,40})", text)
    out["nets"] = sorted({n for n in nets if n and n != "0"})[:2000]
    out["status"] = "extracted" if (out["refdes"] or out["nets"]) else "partial"
    return out


def unit_in_header(header: str) -> str:
    """'voltage (mV)' · 'T[°C]' → 'mV' · '°C'. 없으면 ''. (PR 1 core/units 와 독립적으로 동작하도록 자체 보유)"""
    m = re.search(r"[\[(]\s*([^\])]+?)\s*[\])]\s*$", str(header or ""))
    return m.group(1) if m else ""


def extract_lab_template(filename: str, data: bytes) -> dict[str, Any]:
    ext = Path(filename).suffix.lower()
    if ext == ".json":
        try:
            obj = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return {"kind": "lab_template", "status": "failed", "notes": [f"JSON 파싱 실패: {type(exc).__name__}"]}
        keys = sorted(obj)[:200] if isinstance(obj, dict) else []
        channels = obj.get("channels") if isinstance(obj, dict) else None
        return {"kind": "lab_template", "format": "json", "keys": keys,
                "channel_count": len(channels) if isinstance(channels, (list, dict)) else 0,
                "status": "extracted" if keys else "partial"}
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
    sheets: list[dict[str, Any]] = []
    for ws in wb.worksheets:
        headers: list[dict[str, Any]] = []
        for row in ws.iter_rows(min_row=1, max_row=30):
            vals = [(c.coordinate, c.value) for c in row if isinstance(c.value, str) and c.value.strip()]
            if len(vals) >= 2:
                headers = [{"cell": coord, "text": v.strip(), "unit": unit_in_header(v) or ""} for coord, v in vals]
                break
        sheets.append({"name": ws.title, "headers": headers[:80]})
    wb.close()
    return {"kind": "lab_template", "format": "xlsx", "sheets": sheets,
            "status": "extracted" if any(s["headers"] for s in sheets) else "partial"}


def extract_ppt_template(data: bytes) -> dict[str, Any]:
    from pptx import Presentation
    from pptx.util import Emu

    prs = Presentation(io.BytesIO(data))
    fonts: dict[str, int] = {}
    colors: dict[str, int] = {}
    slots: list[float] = []
    for layout in prs.slide_layouts:
        for ph in layout.placeholders:
            if ph.width and ph.height and "PICTURE" in str(ph.placeholder_format.type):
                slots.append(round(ph.width / ph.height, 3))
    for slide in prs.slides:
        for shape in slide.shapes:
            if getattr(shape, "shape_type", None) is not None and str(shape.shape_type).startswith("PICTURE") \
                    and shape.width and shape.height:
                slots.append(round(shape.width / shape.height, 3))
            if not getattr(shape, "has_text_frame", False):
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    if run.font.name:
                        fonts[run.font.name] = fonts.get(run.font.name, 0) + 1
                    try:
                        rgb = run.font.color.rgb if run.font.color and run.font.color.type is not None else None
                    except AttributeError:
                        rgb = None
                    if rgb is not None:
                        colors[str(rgb)] = colors.get(str(rgb), 0) + 1
    return {"kind": "ppt_template", "slide_width_mm": round(Emu(prs.slide_width).mm, 1),
            "slide_height_mm": round(Emu(prs.slide_height).mm, 1), "layout_count": len(prs.slide_layouts),
            "slide_count": len(prs.slides),
            "fonts": [f for f, _ in sorted(fonts.items(), key=lambda kv: -kv[1])][:12],
            "colors": [c for c, _ in sorted(colors.items(), key=lambda kv: -kv[1])][:12],
            "picture_slot_ratios": sorted(set(slots))[:20], "status": "extracted"}


def extract_manifest(category: str, filename: str, data: bytes) -> dict[str, Any]:
    if category == "iar_baseline":
        return extract_iar_zip(data)
    if category == "circuit_collection":
        return extract_circuit(filename, data)
    if category == "lab_template":
        return extract_lab_template(filename, data)
    if category == "ppt_template":
        return extract_ppt_template(data)
    raise VaultError("BAD_CATEGORY", f"category 는 {tuple(CATEGORIES)} 중 하나여야 합니다.")


def manifest_text(category: str, title: str, manifest: dict[str, Any]) -> str:
    """검색 색인용 요약 (원문 본문은 넣지 않는다)."""
    lines = [f"{CATEGORIES.get(category, {}).get('label', category)} · {title}"]
    if category == "iar_baseline":
        for p in manifest.get("projects", []):
            lines.append(f"프로젝트 {p.get('path')} 디바이스 {' '.join(p.get('devices', []))} 구성 {' '.join(p.get('configurations', []))}")
            for c in (p.get("per_config") or {}).values():
                lines.append("매크로 " + " ".join(c.get("defines", [])))
        lines.append("링커 " + " ".join(manifest.get("linker_files", [])))
    elif category == "circuit_collection":
        lines.append("부품 " + " ".join(manifest.get("refdes", [])[:400]))
        lines.append("넷 " + " ".join(manifest.get("nets", [])[:400]))
        lines.extend(t.get("title", "") for t in manifest.get("toc", [])[:100])
    elif category == "lab_template":
        for s in manifest.get("sheets", []):
            lines.append(f"시트 {s['name']} " + " ".join(h["text"] for h in s.get("headers", [])))
        lines.append(" ".join(manifest.get("keys", [])))
    elif category == "ppt_template":
        lines.append("글꼴 " + " ".join(manifest.get("fonts", [])))
    return "\n".join(x for x in lines if x.strip())


# ---------------------------------------------------------------- 저장소
class ReferenceVault:
    def __init__(self, db_path: Path | str, workspace_dir: Path | str):
        self.db_path = Path(db_path)
        self.root = Path(workspace_dir) / "_vault"
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)
        self.fts = FtsIndex(self.db_path)
        self.extractions = 0  # 시험용 계수: 로컬 추출 횟수

    def close(self) -> None:
        self.fts.close()
        self._conn.close()

    # ---------------------------------------------------------- 권한
    @staticmethod
    def can_manage(ctx: Any) -> bool:
        can = getattr(ctx, "can", None)
        return bool(getattr(ctx, "role", "") == "lead" and callable(can) and can("manage_reference_vault")
                    and getattr(ctx, "active", True))

    def _visible_to(self, row: dict[str, Any], viewer: Viewer) -> bool:
        if row["revoked"] or self.fts.gate.is_revoked(self._source_id(row["vault_id"])):
            return False
        if viewer.role == "lead" and viewer.vault_admin and not viewer.external_llm:
            return True
        return row["visibility"] == "team_readonly" and viewer.allows("team_readonly", bool(row["external_llm_allowed"]))

    @staticmethod
    def _source_id(vault_id: str) -> str:
        return f"vault_{vault_id}"

    def _audit(self, vault_id: str, action: str, actor: str, detail: str = "") -> None:
        with self._lock, self._conn:
            self._conn.execute("INSERT INTO reference_vault_audit(vault_id, action, actor, detail, created_at)"
                               " VALUES (?,?,?,?,?)", (vault_id, action, actor or "unknown", detail, _now()))

    def audit_log(self, vault_id: str) -> list[dict[str, Any]]:
        return [dict(r) for r in self._conn.execute(
            "SELECT action, actor, detail, created_at FROM reference_vault_audit WHERE vault_id=? ORDER BY id", (vault_id,))]

    # ---------------------------------------------------------- 업로드
    @retry_locked
    def upload(self, *, category: str, title: str, filename: str, data: bytes, uploaded_by: str,
               notes: str = "", vault_id: Optional[str] = None) -> dict[str, Any]:
        if category not in CATEGORIES:
            raise VaultError("BAD_CATEGORY", f"category 는 {tuple(CATEGORIES)} 중 하나여야 합니다.")
        ext = Path(filename or "").suffix.lower()
        if ext not in CATEGORIES[category]["exts"]:
            raise VaultError("BAD_EXTENSION", f"{CATEGORIES[category]['label']} 은 {CATEGORIES[category]['exts']} 만 받습니다.")
        if not data:
            raise VaultError("EMPTY", "빈 파일입니다.")
        if len(data) > MAX_UPLOAD_BYTES:
            raise VaultError("TOO_LARGE", "파일이 너무 큽니다(200MB 초과).")
        manifest = extract_manifest(category, filename, data)  # 거부 사유(Zip-slip 등)는 저장 전에 예외
        self.extractions += 1
        sha = sha256_bytes(data)
        now = _now()
        with self._lock:
            existing = self.get_row(vault_id) if vault_id else None
            if vault_id and existing is None:
                raise VaultError("NOT_FOUND", "자료가 없습니다.")
            vid = vault_id or f"v_{uuid.uuid4().hex[:12]}"
            rev = (existing["current_rev"] + 1) if existing else 1
            folder = self.root / category / vid / str(rev)
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / _safe_filename(filename)
            path.write_bytes(data)
            status = manifest.get("status", "extracted")
            with self._conn:
                if existing:
                    self._conn.execute(
                        "UPDATE reference_vault_items SET current_rev=?, sha256=?, stored_path=?, original_filename=?,"
                        " extraction_status=?, manifest_json=?, updated_at=? WHERE vault_id=?",
                        (rev, sha, str(path), filename, status, json.dumps(manifest, ensure_ascii=False), now, vid))
                else:
                    self._conn.execute(
                        "INSERT INTO reference_vault_items(vault_id, category, title, original_filename, current_rev,"
                        " sha256, stored_path, visibility, external_llm_allowed, extraction_status, manifest_json,"
                        " uploaded_by, notes, created_at, updated_at) VALUES (?,?,?,?,?,?,?,'lead_only',0,?,?,?,?,?,?)",
                        (vid, category, title or filename, filename, rev, sha, str(path), status,
                         json.dumps(manifest, ensure_ascii=False), uploaded_by, notes, now, now))
                self._conn.execute(
                    "INSERT INTO reference_vault_revisions(vault_id, rev, sha256, stored_path, manifest_json,"
                    " uploaded_by, created_at) VALUES (?,?,?,?,?,?,?)",
                    (vid, rev, sha, str(path), json.dumps(manifest, ensure_ascii=False), uploaded_by, now))
        row = self.get_row(vid) or {}
        self._index(row)
        self._audit(vid, "upload" if rev == 1 else "upload_revision", uploaded_by, f"rev {rev} · {filename}")
        return self._public(row, full=True)

    def _index(self, row: dict[str, Any]) -> None:
        """추출 요약만 FTS5 에 lead_only · 외부 전송 금지로 색인한다 (Qdrant 미사용)."""
        sid = self._source_id(row["vault_id"])
        if self.fts.get_source(sid) is None:
            with self.fts._lock, self.fts._conn:
                self.fts._conn.execute(
                    "INSERT INTO rag_sources(source_id, doc_id, title, original_filename, content_sha256, lifecycle,"
                    " visibility, external_llm_allowed, authority, tier, project_id, domain, created_at, updated_at)"
                    " VALUES (?,?,?,?,?,'stored',?,0,'internal_verified',?,'GLOBAL','',?,?)",
                    (sid, f"vault:{row['vault_id']}", row["title"], row["original_filename"], row["sha256"],
                     row["visibility"], VAULT_TIER, _now(), _now()))
        if row["original_filename"].lower().endswith(".pdf"):
            from .pdf_anchors import index_pdf
            with self.fts._lock, self.fts._conn:
                self.fts._conn.execute("UPDATE rag_sources SET content_sha256=? WHERE source_id=?", (row["sha256"], sid))
            index_pdf(self.fts, self.fts.get_source(sid), Path(row["stored_path"]))
        text = manifest_text(row["category"], row["title"], row["manifest"])
        self.fts.index_chunks(sid, [{"chunk_id": f"{sid}_r{row['current_rev']}", "title": row["title"], "body": text}])
        self.fts.set_visibility(sid, row["visibility"], external_llm_allowed=bool(row["external_llm_allowed"]))

    # ---------------------------------------------------------- 조회
    def get_row(self, vault_id: Optional[str]) -> Optional[dict[str, Any]]:
        if not vault_id:
            return None
        r = self._conn.execute("SELECT * FROM reference_vault_items WHERE vault_id=?", (vault_id,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["manifest"] = json.loads(d.pop("manifest_json") or "{}")
        d["revoked"] = bool(d["revoked"])
        d["external_llm_allowed"] = bool(d["external_llm_allowed"])
        return d

    @staticmethod
    def _public(row: dict[str, Any], *, full: bool = False) -> dict[str, Any]:
        keep = ("vault_id", "category", "title", "original_filename", "current_rev", "sha256", "visibility",
                "external_llm_allowed", "extraction_status", "uploaded_by", "notes", "revoked", "created_at", "updated_at")
        out = {k: row.get(k) for k in keep}
        out["category_label"] = CATEGORIES.get(row.get("category", ""), {}).get("label", "")
        if full:
            out["manifest"] = row.get("manifest", {})
        return out

    def list(self, viewer: Viewer) -> dict[str, Any]:
        rows = [self.get_row(r["vault_id"]) for r in self._conn.execute(
            "SELECT vault_id FROM reference_vault_items ORDER BY created_at DESC")]
        items = [self._public(r) for r in rows if r and self._visible_to(r, viewer)]
        cats = []
        for key, meta in CATEGORIES.items():
            mine = [i for i in items if i["category"] == key]
            cats.append({"category": key, "label": meta["label"], "accepts": list(meta["exts"]),
                         "guide": meta["guide"], "items": mine, "empty": not mine})
        return {"categories": cats, "total": len(items)}

    def get(self, vault_id: str, viewer: Viewer) -> Optional[dict[str, Any]]:
        row = self.get_row(vault_id)
        if row is None or not self._visible_to(row, viewer):
            return None
        out = self._public(row, full=True)
        if viewer.role == "lead" and viewer.vault_admin:
            out["revisions"] = [dict(r) for r in self._conn.execute(
                "SELECT rev, sha256, uploaded_by, created_at FROM reference_vault_revisions WHERE vault_id=? ORDER BY rev",
                (vault_id,))]
            out["audit"] = self.audit_log(vault_id)
        return out

    def download_path(self, vault_id: str, viewer: Viewer) -> Optional[Path]:
        """원본 다운로드는 팀장 전용 관리자만 (team_readonly 로 전환해도 원본은 내려주지 않는다)."""
        row = self.get_row(vault_id)
        if row is None or row["revoked"] or not (viewer.role == "lead" and viewer.vault_admin and not viewer.external_llm):
            return None
        p = Path(row["stored_path"])
        try:
            p.resolve().relative_to(self.root.resolve())
        except ValueError:
            return None
        return p if p.is_file() else None

    def search(self, query: str, viewer: Viewer, *, limit: int = 10) -> list[dict[str, Any]]:
        return self.fts.search(query, viewer=viewer, limit=limit, accept=lambda r: r["tier"] == VAULT_TIER)

    # ---------------------------------------------------------- 공개 범위 · 철회
    def set_visibility(self, vault_id: str, visibility: str, *, actor: str,
                       external_llm_allowed: Optional[bool] = None) -> dict[str, Any]:
        if visibility not in VAULT_VISIBILITIES:
            raise VaultError("BAD_VISIBILITY", f"visibility 는 {VAULT_VISIBILITIES} 중 하나여야 합니다.")
        row = self.get_row(vault_id)
        if row is None or row["revoked"]:
            raise VaultError("NOT_FOUND", "자료가 없습니다.")
        ext = row["external_llm_allowed"] if external_llm_allowed is None else bool(external_llm_allowed)
        with self._lock, self._conn:
            self._conn.execute("UPDATE reference_vault_items SET visibility=?, external_llm_allowed=?, updated_at=?"
                               " WHERE vault_id=?", (visibility, int(ext), _now(), vault_id))
        self.fts.set_visibility(self._source_id(vault_id), visibility, external_llm_allowed=ext)
        self._audit(vault_id, "visibility", actor, f"{row['visibility']}→{visibility} · 외부 AI {'허용' if ext else '차단'}")
        return self._public(self.get_row(vault_id) or {})

    def revoke(self, vault_id: str, *, actor: str) -> dict[str, Any]:
        row = self.get_row(vault_id)
        if row is None:
            raise VaultError("NOT_FOUND", "자료가 없습니다.")
        res = self.fts.revoke([self._source_id(vault_id)], purge=True)  # 게이트 먼저 → 즉시 차단
        with self._lock, self._conn:
            self._conn.execute("UPDATE reference_vault_items SET revoked=1, updated_at=? WHERE vault_id=?",
                               (_now(), vault_id))
        self._audit(vault_id, "revoke", actor, "철회 · 검색 색인 삭제")
        return {"vault_id": vault_id, "revoked": True, "gate_seconds": res["gate_seconds"]}
