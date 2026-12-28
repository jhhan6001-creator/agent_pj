"""Platform 4.22.0: 설계함 — PCB · 기구 파일을 올리고 같은 화면에서 겹쳐 보며 위치를 공유한다 (계획안 5 · 6장, ADR 045).

- 파일은 내용으로 종류를 정한다(이름 확장자만 믿지 않음). DXF 는 평면 검사, STEP 은 원본 보관 · 머리 정보, 그 밖은 거절.
- 같은 과제에 같은 내용(sha256)이 다시 오면 새로 만들지 않고 기존 판본을 돌려준다.
- 같은 보드 이름 · 종류의 이전 파일을 상위 판본으로 잇고, 상대 종류(PCB ↔ 하우징)의 최신 판본과 자동으로 짝을 짓는다.
- 검사 결과는 (두 파일 지문, 단위, 기준, 정렬 선택, 규칙 판) 이 같을 때만 다시 쓴다.
- 공유 보기 열쇠는 보기 상태만 담는다. 열 때마다 그 과제를 볼 권한을 다시 확인한다(열쇠만으로 열리지 않음).
- 의견은 요청 번호로 한 번만 저장하고, 동시에 단 의견은 모두 남긴다. 다른 판본으로 옮기지 않는다.
- 「검토 확인」은 사람이 본 두 판본 지문에 묶는다. 판본이 바뀐 조합에는 이전 확인을 쓰지 않는다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import secrets
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from . import board_fit, change_log
from .blackboard import safe_name
from .change_log import Entity, Field, size_text, tracking
from .db_utils import connect, retry_locked
from .dxf2d import INSUNITS_MM, INSUNITS_NAME, DxfError, parse

MAX_BYTES = 25 * 1024 * 1024
KINDS = {"pcb": "PCB", "mech": "하우징 · 기구"}
UNITS = {"mm": 4, "inch": 1, "cm": 5}
FORMATS = {"dxf": "DXF 평면 도면", "step": "STEP 3D 모델"}

DDL = [
    """CREATE TABLE IF NOT EXISTS design_files (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL, board TEXT NOT NULL, revision TEXT NOT NULL,
        original_name TEXT NOT NULL, stored_name TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, format TEXT NOT NULL,
        units_code INTEGER, units_source TEXT NOT NULL DEFAULT '', units_set_by TEXT NOT NULL DEFAULT '',
        summary_json TEXT NOT NULL, parent_id TEXT NOT NULL DEFAULT '', uploaded_by TEXT NOT NULL, uploaded_at TEXT NOT NULL,
        UNIQUE (project_id, sha256))""",
    """CREATE TABLE IF NOT EXISTS design_pairs (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, pcb_id TEXT NOT NULL, mech_id TEXT NOT NULL,
        alignment_json TEXT NOT NULL DEFAULT '', alignment_by TEXT NOT NULL DEFAULT '', result_key TEXT NOT NULL DEFAULT '',
        result_json TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (pcb_id, mech_id))""",
    """CREATE TABLE IF NOT EXISTS design_rules (
        project_id TEXT NOT NULL, board TEXT NOT NULL, rules_json TEXT NOT NULL, set_by TEXT NOT NULL, set_at TEXT NOT NULL,
        PRIMARY KEY (project_id, board))""",
    """CREATE TABLE IF NOT EXISTS design_comments (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, pair_id TEXT NOT NULL, item_id TEXT NOT NULL DEFAULT '',
        x REAL, y REAL, body TEXT NOT NULL, author TEXT NOT NULL, author_name TEXT NOT NULL DEFAULT '', pcb_sha TEXT NOT NULL,
        mech_sha TEXT NOT NULL, request_id TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (pair_id, request_id))""",
    """CREATE TABLE IF NOT EXISTS design_views (
        token TEXT PRIMARY KEY, project_id TEXT NOT NULL, pair_id TEXT NOT NULL DEFAULT '', file_id TEXT NOT NULL DEFAULT '',
        state_json TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS design_reviews (
        pair_id TEXT NOT NULL, reviewer TEXT NOT NULL, pcb_sha TEXT NOT NULL, mech_sha TEXT NOT NULL, verdict TEXT NOT NULL,
        reviewed_at TEXT NOT NULL, PRIMARY KEY (pair_id, reviewer, pcb_sha, mech_sha))""",
    "CREATE INDEX IF NOT EXISTS idx_design_files_project ON design_files(project_id, kind, board)",
    "CREATE INDEX IF NOT EXISTS idx_design_comments_pair ON design_comments(pair_id)",
]


FILE = Entity("design_file", "설계 파일", "file", "design_files", (
    Field("kind", "구분", "choice", KINDS), Field("board", "보드"), Field("revision", "판본"),
    Field("units_code", "단위", read=lambda v: INSUNITS_NAME.get(v, "") if v is not None else ""),
    Field("size", "크기", read=size_text)), title=lambda r: f"{r['revision']} · {r['original_name']}", made="올림")
RULES = Entity("design_rule", "정합 검사 기준", "file", "design_rules", (
    Field("min_edge_clearance_mm", "외곽 최소 간격(mm)"), Field("hole_offset_max_mm", "홀 허용 편차(mm)"),
    Field("assembly_tol_mm", "조립 위치 공차(mm)"), Field("housing_tol_mm", "하우징 공차(mm)"),
    Field("align_residual_max_mm", "정렬 잔차 한계(mm)"), Field("source", "출처")), title="board")
COMMENT = Entity("design_comment", "설계 의견", "talk", "design_comments", (Field("body", "의견", "long"),), title="", made="남김")


class _Pair(Entity):
    """PCB · 하우징 조합. 이름은 두 파일의 판본으로 보인다."""

    def row(self, conn: Any, key: Any) -> Optional[dict[str, Any]]:
        row = super().row(conn, key)
        if row is None:
            return None
        a, b = (FILE.row(conn, row[k]) or {} for k in ("pcb_id", "mech_id"))
        return {**row, "title": f"{a.get('revision', '')} ↔ {b.get('revision', '')} · {a.get('board', '')}"}


def _alignment_text(raw: Any) -> str:
    c = json.loads(raw) if raw else None
    return f"회전 {c['rotation_deg']}° · 이동 {c['tx_mm']}, {c['ty_mm']} mm" + (" · 뒤집음" if c.get("mirror") else "") if c else "자동"


PAIR = _Pair("design_pair", "PCB · 하우징 조합", "file", "design_pairs", (Field("alignment_json", "정렬", read=_alignment_text),))
VERDICTS = {"checked": "확인", "needs_change": "수정 필요"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sniff(data: bytes) -> str:
    head = data[:4096].lstrip(b"\xef\xbb\xbf").lstrip()
    if head.startswith(b"ISO-10303-21"):
        return "step"
    if head.startswith(b"AutoCAD Binary DXF"):
        return "dxf"
    text = head.decode("latin-1")
    if re.match(r"0\s*\r?\n\s*SECTION\s*\r?\n", text) or re.match(r"999\s*\r?\n", text):
        return "dxf"
    return ""


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp949", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", "replace")


def step_summary(text: str) -> dict[str, Any]:
    """STEP 머리 · 단위 · 솔리드 수만 읽는다. 형상 계산(간섭)은 형상 커널이 있는 실행기에서 한다."""
    name = re.search(r"FILE_NAME\s*\(\s*'([^']*)'", text)
    schema = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']*)'", text)
    system = re.search(r"FILE_NAME\s*\((?:[^;]*?,){5}\s*'([^']*)'", text, re.S)
    units = "mm" if re.search(r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.", text) else (
        "inch" if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", text, re.I) else (
            "m" if re.search(r"SI_UNIT\s*\(\s*\$\s*,\s*\.METRE\.", text) else ""))
    products = re.findall(r"PRODUCT\s*\(\s*'([^']*)'", text)
    return {"format": "step", "file_name": name[1] if name else "", "schema": schema[1] if schema else "",
            "originating_system": system[1] if system else "", "units": units,
            "solids": len(re.findall(r"MANIFOLD_SOLID_BREP\s*\(", text)) + len(re.findall(r"BREP_WITH_VOIDS\s*\(", text)),
            "products": products[:20], "product_count": len(products),
            "check": "3D 간섭 검사는 형상 계산 실행기가 연결되면 진행합니다. 지금은 원본 보관과 공유만 합니다."}


def dxf_summary(text: str, units_override: Optional[int] = None) -> dict[str, Any]:
    dw = parse(text)
    code = units_override if units_override is not None else dw.units_code
    mm = INSUNITS_MM.get(code or 0)
    raw_box = None
    pts = [p for lp in dw.loops for p in lp.sample(24)] + [c.c for c in dw.circles]
    if pts:
        raw_box = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
    out: dict[str, Any] = {
        "format": "dxf", "units_code": code, "units": INSUNITS_NAME.get(code or 0, f"코드 {code}"), "units_known": mm is not None,
        "header_units": INSUNITS_NAME.get(dw.units_code or 0, "없음") if dw.units_code is not None else "없음",
        "layers": dw.layers, "closed_loops": len(dw.loops), "circles": len(dw.circles), "open_chains": len(dw.open_chains),
        "branch_points": len(dw.branch_points), "skipped": dw.skipped, "duplicates": dw.duplicates,
        "extent": [round(v, 6) for v in raw_box] if raw_box else None,
    }
    if raw_box:
        w, h = raw_box[2] - raw_box[0], raw_box[3] - raw_box[1]
        out["size_mm"] = [round(w * mm, 3), round(h * mm, 3)] if mm else None
        # 단위가 없을 때 사람이 고를 수 있도록 두 해석을 나란히 보인다(추측해서 적용하지 않는다)
        out["size_if"] = {"mm": [round(w, 3), round(h, 3)], "inch": [round(w * 25.4, 3), round(h * 25.4, 3)]}
    return out


class DesignStore:
    def __init__(self, db_path: Path, workspace: Path):
        self._db = db_path
        self._ws = workspace
        with closing(connect(db_path)) as conn, conn:
            for stmt in DDL:
                conn.execute(stmt)

    # ------------------------------------------------------------ 파일
    def folder(self, project_id: str, file_id: str) -> Path:
        return self._ws.resolve() / safe_name(project_id) / "design_box" / safe_name(file_id)

    def _row(self, conn: Any, sql: str, args: tuple[Any, ...]) -> Optional[dict[str, Any]]:
        conn.row_factory = _dict_row
        return conn.execute(sql, args).fetchone()

    def get_file(self, project_id: str, file_id: str) -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            r = self._row(conn, "SELECT * FROM design_files WHERE project_id=? AND id=?", (project_id, file_id))
        return _file_out(r) if r else None

    def list_files(self, project_id: str) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _dict_row
            rows = conn.execute("SELECT * FROM design_files WHERE project_id=? ORDER BY uploaded_at DESC, rowid DESC", (project_id,)).fetchall()
        return [_file_out(r) for r in rows]

    def latest(self, project_id: str, kind: str, board: str, exclude: str = "") -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            r = self._row(conn, "SELECT * FROM design_files WHERE project_id=? AND kind=? AND board=? AND id<>? "
                                "ORDER BY uploaded_at DESC, rowid DESC LIMIT 1", (project_id, kind, board, exclude))
        return _file_out(r) if r else None

    @retry_locked
    def add_file(self, project_id: str, kind: str, board: str, revision: str, name: str, data: bytes, who: str) -> dict[str, Any]:
        if kind not in KINDS:
            raise ValueError("파일 종류는 PCB 또는 하우징 · 기구 중 하나여야 합니다.")
        if not data:
            raise ValueError("빈 파일입니다.")
        if len(data) > MAX_BYTES:
            raise ValueError("파일이 너무 큽니다 (25MB 이하).")
        fmt = sniff(data)
        if not fmt:
            raise ValueError("DXF 또는 STEP 파일만 올릴 수 있습니다. 파일 내용에서 형식을 확인하지 못했습니다. "
                             "Gerber · KiCad · 원본 CAD 는 외곽 DXF 나 STEP 으로 내보내 올려 주세요.")
        board = (board or "").strip()[:80] or "기본 보드"
        revision = (revision or "").strip()[:40]
        sha = hashlib.sha256(data).hexdigest()
        with closing(connect(self._db)) as conn:
            dup = self._row(conn, "SELECT * FROM design_files WHERE project_id=? AND sha256=?", (project_id, sha))
        if dup:
            return {**_file_out(dup), "duplicate": True}
        text = _decode(data)
        try:
            summary = dxf_summary(text) if fmt == "dxf" else step_summary(text)
        except DxfError as exc:
            raise ValueError(str(exc)) from exc
        fid = "dsf_" + uuid.uuid4().hex[:16]
        stored = safe_name(Path(name or "design").name) or "design"
        folder = self.folder(project_id, fid)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / stored).write_bytes(data)
        parent = self.latest(project_id, kind, board)
        count = 1 + sum(1 for f in self.list_files(project_id) if f["kind"] == kind and f["board"] == board)
        revision = revision or f"{'B' if kind == 'pcb' else 'H'}{count:02d}"
        units = summary.get("units_code") if fmt == "dxf" else None
        with closing(connect(self._db)) as conn, conn, tracking(conn, FILE.at(fid)):
            conn.execute("INSERT INTO design_files (id, project_id, kind, board, revision, original_name, stored_name, sha256, size, format, "
                         "units_code, units_source, summary_json, parent_id, uploaded_by, uploaded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (fid, project_id, kind, board, revision, (name or stored)[:200], stored, sha, len(data), fmt,
                          units if summary.get("units_known") else None, "header" if summary.get("units_known") else "",
                          json.dumps(summary, ensure_ascii=False), parent["id"] if parent else "", who, _now()))
        return {**(self.get_file(project_id, fid) or {}), "duplicate": False}

    def read_text(self, f: dict[str, Any]) -> str:
        return _decode((self.folder(f["project_id"], f["id"]) / f["stored_name"]).read_bytes())

    def raw_path(self, f: dict[str, Any]) -> Path:
        return self.folder(f["project_id"], f["id"]) / f["stored_name"]

    @retry_locked
    def set_units(self, project_id: str, file_id: str, units: str, who: str) -> dict[str, Any]:
        f = self.get_file(project_id, file_id)
        if not f:
            raise KeyError(file_id)
        if f["format"] != "dxf":
            raise ValueError("단위 지정은 DXF 에만 씁니다.")
        if units not in UNITS:
            raise ValueError("단위는 mm, inch, cm 중 하나입니다.")
        if f["summary"].get("header_units") not in ("없음", "단위 없음"):
            raise ValueError("파일 머리에 단위가 적혀 있어 바꿀 수 없습니다. 단위가 틀렸다면 원본에서 다시 내보내 주세요.")
        summary = dxf_summary(self.read_text(f), UNITS[units])
        with closing(connect(self._db)) as conn, conn, tracking(conn, FILE.at(file_id, verb="단위 지정")):
            conn.execute("UPDATE design_files SET units_code=?, units_source='person', units_set_by=?, summary_json=? WHERE id=?",
                         (UNITS[units], who, json.dumps(summary, ensure_ascii=False), file_id))
        return self.get_file(project_id, file_id) or {}

    # ------------------------------------------------------------ 기준
    def rules(self, project_id: str, board: str) -> dict[str, Any]:
        with closing(connect(self._db)) as conn:
            r = self._row(conn, "SELECT * FROM design_rules WHERE project_id=? AND board=?", (project_id, board))
        if not r:
            return {"board": board, "rules": board_fit.Rules().as_dict(), "set_by": "", "set_at": ""}
        return {"board": board, "rules": json.loads(r["rules_json"]), "set_by": r["set_by"], "set_at": r["set_at"]}

    @retry_locked
    def set_rules(self, project_id: str, board: str, body: dict[str, Any], who: str) -> dict[str, Any]:
        rules = board_fit.Rules.from_dict(body)
        base = {"project_id": project_id, "board": board}
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            RULES.write(conn, f"{project_id}/{board}", {**base, **self.rules(project_id, board)["rules"]}, {**base, **rules.as_dict()})
            conn.execute("INSERT INTO design_rules VALUES (?,?,?,?,?) ON CONFLICT(project_id, board) DO UPDATE SET "
                         "rules_json=excluded.rules_json, set_by=excluded.set_by, set_at=excluded.set_at",
                         (project_id, board, json.dumps(rules.as_dict(), ensure_ascii=False), who, _now()))
        return self.rules(project_id, board)

    # ------------------------------------------------------------ 짝
    def pairs(self, project_id: str) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _dict_row
            rows = conn.execute("SELECT * FROM design_pairs WHERE project_id=? ORDER BY created_at DESC, rowid DESC", (project_id,)).fetchall()
        return [_pair_out(r) for r in rows]

    def get_pair(self, project_id: str, pair_id: str) -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            r = self._row(conn, "SELECT * FROM design_pairs WHERE project_id=? AND id=?", (project_id, pair_id))
        return _pair_out(r) if r else None

    @retry_locked
    def pair(self, project_id: str, pcb_id: str, mech_id: str, who: str) -> dict[str, Any]:
        pcb, mech = self.get_file(project_id, pcb_id), self.get_file(project_id, mech_id)
        if not pcb or not mech or pcb["kind"] != "pcb" or mech["kind"] != "mech":
            raise ValueError("PCB 파일 하나와 하우징 · 기구 파일 하나를 골라 주세요.")
        new_id = "dsp_" + uuid.uuid4().hex[:16]
        with closing(connect(self._db)) as conn, conn, change_log.derived("같은 보드의 파일끼리 자동으로 묶음"), \
                tracking(conn, PAIR.at(new_id)):
            conn.execute("INSERT OR IGNORE INTO design_pairs (id, project_id, pcb_id, mech_id, created_by, created_at) VALUES (?,?,?,?,?,?)",
                         (new_id, project_id, pcb_id, mech_id, who, _now()))
            r = self._row(conn, "SELECT * FROM design_pairs WHERE pcb_id=? AND mech_id=?", (pcb_id, mech_id))
        return _pair_out(r)

    @retry_locked
    def set_alignment(self, project_id: str, pair_id: str, choice: Optional[dict[str, Any]], who: str) -> dict[str, Any]:
        if choice is not None:
            board_fit.xform_from_choice(choice)  # 숫자 확인
            choice = {k: choice.get(k) for k in ("rotation_deg", "tx_mm", "ty_mm", "mirror")}
        with closing(connect(self._db)) as conn, conn, tracking(conn, PAIR.at(pair_id, verb="정렬 변경")):
            n = conn.execute("UPDATE design_pairs SET alignment_json=?, alignment_by=? WHERE project_id=? AND id=?",
                             (json.dumps(choice) if choice else "", who if choice else "", project_id, pair_id)).rowcount
        if not n:
            raise KeyError(pair_id)
        return self.get_pair(project_id, pair_id) or {}

    def result(self, project_id: str, pair_id: str) -> dict[str, Any]:
        """검사 결과. 입력 · 기준 · 정렬 선택 · 규칙 판이 같으면 저장된 결과를 다시 쓴다."""
        p = self.get_pair(project_id, pair_id)
        if not p:
            raise KeyError(pair_id)
        pcb, mech = self.get_file(project_id, p["pcb_id"]), self.get_file(project_id, p["mech_id"])
        if not pcb or not mech:
            raise KeyError(pair_id)
        rules = self.rules(project_id, pcb["board"])
        key = hashlib.sha256(json.dumps([pcb["sha256"], mech["sha256"], pcb["units_code"], mech["units_code"], rules["rules"],
                                         p["alignment"], board_fit.RULE_VERSION], sort_keys=True).encode()).hexdigest()
        if p["result_key"] == key and p["result"]:
            return {**p["result"], "reused": True}
        res = self._run(pcb, mech, rules, p["alignment"])
        res["inputs"] = {"pcb": {k: pcb[k] for k in ("id", "revision", "sha256", "units", "original_name")},
                         "mech": {k: mech[k] for k in ("id", "revision", "sha256", "units", "original_name")},
                         "rules_set_by": rules["set_by"], "alignment_by": p["alignment_by"]}
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE design_pairs SET result_key=?, result_json=? WHERE id=?", (key, json.dumps(res, ensure_ascii=False), pair_id))
        return {**res, "reused": False}

    def _run(self, pcb: dict[str, Any], mech: dict[str, Any], rules: dict[str, Any], choice: Optional[dict[str, Any]]) -> dict[str, Any]:
        rr = board_fit.Rules.from_dict(rules["rules"])
        blocked = []
        for f, name in ((pcb, "PCB"), (mech, "하우징")):
            if f["format"] != "dxf":
                blocked.append(f"{name} 파일이 {FORMATS.get(f['format'], f['format'])}이라 평면 검사를 하지 않았습니다. 외곽 DXF 를 함께 올려 주세요.")
            elif f["units_code"] is None:
                blocked.append(f"{name} 도면의 단위가 파일에 없습니다. mm · inch 중 하나를 골라 주세요.")
        if blocked:
            items = [{"id": f"units-{n}", "no": n, "kind": "source", "title": "원본 확인", "status": board_fit.UNDET,
                      "status_label": board_fit.STATUS_KO[board_fit.UNDET], "detail": b} for n, b in enumerate(blocked, 1)]
            return {"rule_version": board_fit.RULE_VERSION, "verdict": board_fit.UNDET, "verdict_label": "미판정",
                    "summary": "평면 검사 대상 미확인(분모 미확인) · 원본 확인 필요 · 입체 검사 보류", "counts": {"total": 0},
                    "items": items, "alignment": None, "rules": rr.as_dict(), "geometry": {}}
        pd = board_fit.to_mm(parse(self.read_text(pcb)), INSUNITS_MM[pcb["units_code"]])
        md = board_fit.to_mm(parse(self.read_text(mech)), INSUNITS_MM[mech["units_code"]])
        return board_fit.check(pd, md, rr, choice)

    def revision_diff(self, project_id: str, file_id: str) -> Optional[dict[str, Any]]:
        """이전 판본 대비 홀 이동량 · 외곽 크기 변화(같은 보드 좌표 기준). 두 판본 모두 단위가 있어야 한다."""
        f = self.get_file(project_id, file_id)
        if not f or not f["parent_id"]:
            return None
        prev = self.get_file(project_id, f["parent_id"])
        if not prev or f["format"] != "dxf" or prev["format"] != "dxf" or f["units_code"] is None or prev["units_code"] is None:
            return {"base": prev and prev["revision"], "comparable": False, "moves": []}
        a = board_fit.board_features(board_fit.to_mm(parse(self.read_text(prev)), INSUNITS_MM[prev["units_code"]]))
        b = board_fit.board_features(board_fit.to_mm(parse(self.read_text(f)), INSUNITS_MM[f["units_code"]]))
        moves = []
        left = list(range(len(a.holes)))
        for n, h in enumerate(b.holes):
            cand = [(math.dist(h.c, a.holes[i].c), i) for i in left if abs(a.holes[i].r - h.r) < 1e-3]
            if not cand or min(cand)[0] > 5.0:
                moves.append({"hole": n + 1, "change": "added", "at": [round(h.c[0], 4), round(h.c[1], 4)]})
                continue
            d, i = min(cand)
            left.remove(i)
            if d > 1e-3:
                moves.append({"hole": n + 1, "change": "moved", "dx_mm": round(h.c[0] - a.holes[i].c[0], 4),
                              "dy_mm": round(h.c[1] - a.holes[i].c[1], 4), "distance_mm": round(d, 4),
                              "at": [round(h.c[0], 4), round(h.c[1], 4)]})
        for i in left:
            moves.append({"hole": None, "change": "removed", "at": [round(a.holes[i].c[0], 4), round(a.holes[i].c[1], 4)]})
        size = lambda ft: [round(v, 4) for v in ft.outline.bbox()] if ft.outline else None  # noqa: E731
        return {"base": prev["revision"], "base_id": prev["id"], "comparable": True, "moves": moves,
                "outline_before": size(a), "outline_after": size(b)}

    # ------------------------------------------------------------ 의견 · 공유 · 확인
    def comments(self, pair_id: str) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _dict_row
            return conn.execute("SELECT id, item_id, x, y, body, author, author_name, pcb_sha, mech_sha, created_at FROM design_comments "
                                "WHERE pair_id=? ORDER BY created_at, rowid", (pair_id,)).fetchall()

    @retry_locked
    def add_comment(self, project_id: str, pair: dict[str, Any], body: dict[str, Any], who: str, name: str) -> dict[str, Any]:
        text = str(body.get("body") or "").strip()
        if not text:
            raise ValueError("의견을 입력해 주세요.")
        req = str(body.get("request_id") or "")[:64] or uuid.uuid4().hex
        x, y = body.get("x"), body.get("y")
        x = float(x) if isinstance(x, (int, float)) and math.isfinite(x) else None
        y = float(y) if isinstance(y, (int, float)) and math.isfinite(y) else None
        shas = self._shas(project_id, pair)
        new_id = "dsc_" + uuid.uuid4().hex[:16]
        with closing(connect(self._db)) as conn, conn, tracking(conn, COMMENT.at(new_id)):  # 같은 요청을 다시 보내면 새 줄이 없다
            conn.execute("INSERT OR IGNORE INTO design_comments VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (new_id, project_id, pair["id"], str(body.get("item_id") or "")[:40], x, y,
                          text[:2000], who, name[:80], shas[0], shas[1], req, _now()))
        return {"comments": self.comments(pair["id"])}

    def _shas(self, project_id: str, pair: dict[str, Any]) -> tuple[str, str]:
        pcb, mech = self.get_file(project_id, pair["pcb_id"]), self.get_file(project_id, pair["mech_id"])
        return (pcb or {}).get("sha256", ""), (mech or {}).get("sha256", "")

    @retry_locked
    def make_view(self, project_id: str, pair_id: str, file_id: str, state: dict[str, Any], who: str) -> str:
        keep = {k: state.get(k) for k in ("center", "zoom", "layers", "item_id", "show") if k in state}
        if len(json.dumps(keep)) > 4000:
            raise ValueError("보기 상태가 너무 큽니다.")
        token = secrets.token_urlsafe(16)
        with closing(connect(self._db)) as conn, conn:
            conn.execute("INSERT INTO design_views VALUES (?,?,?,?,?,?,?)",
                         (token, project_id, pair_id, file_id, json.dumps(keep, ensure_ascii=False), who, _now()))
        return token

    def view(self, token: str) -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            r = self._row(conn, "SELECT * FROM design_views WHERE token=?", (token,))
        if not r:
            return None
        return {"project_id": r["project_id"], "pair_id": r["pair_id"], "file_id": r["file_id"], "state": json.loads(r["state_json"]),
                "created_by": r["created_by"], "created_at": r["created_at"]}

    def reviews(self, pair_id: str) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _dict_row
            return conn.execute("SELECT reviewer, pcb_sha, mech_sha, verdict, reviewed_at FROM design_reviews WHERE pair_id=? ORDER BY reviewed_at",
                                (pair_id,)).fetchall()

    @retry_locked
    def review(self, project_id: str, pair: dict[str, Any], pcb_sha: str, mech_sha: str, who: str, verdict: str) -> list[dict[str, Any]]:
        if (pcb_sha, mech_sha) != self._shas(project_id, pair):
            raise LookupError("검토한 판본과 지금 조합의 판본이 다릅니다.")
        with closing(connect(self._db)) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO design_reviews VALUES (?,?,?,?,?,?)", (pair["id"], who, pcb_sha, mech_sha, verdict, _now()))
            PAIR.note(conn, pair["id"], f"검토: {VERDICTS.get(verdict, verdict)}", action="review")
        return self.reviews(pair["id"])


def _dict_row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


def _file_out(r: dict[str, Any]) -> dict[str, Any]:
    s = json.loads(r["summary_json"] or "{}")
    return {**{k: v for k, v in r.items() if k != "summary_json"}, "summary": s, "kind_label": KINDS.get(r["kind"], r["kind"]),
            "format_label": FORMATS.get(r["format"], r["format"]),
            "units": INSUNITS_NAME.get(r["units_code"], "") if r["units_code"] is not None else ""}


def _pair_out(r: dict[str, Any]) -> dict[str, Any]:
    return {"id": r["id"], "project_id": r["project_id"], "pcb_id": r["pcb_id"], "mech_id": r["mech_id"],
            "alignment": json.loads(r["alignment_json"]) if r["alignment_json"] else None, "alignment_by": r["alignment_by"],
            "result_key": r["result_key"], "result": json.loads(r["result_json"]) if r["result_json"] else None,
            "created_by": r["created_by"], "created_at": r["created_at"]}


def _brief(p: dict[str, Any]) -> dict[str, Any]:
    res = p.get("result") or {}
    return {k: p[k] for k in ("id", "pcb_id", "mech_id", "created_at")} | {
        "verdict": res.get("verdict", ""), "verdict_label": res.get("verdict_label", ""), "summary": res.get("summary", "")}


def install(app: Any, engine: Any, *, ensure_visible: Callable[[Request, str], Any], who: Callable[[Request], str],
            audit: Callable[..., None]) -> DesignStore:
    store = DesignStore(engine.settings.db_path, engine.settings.workspace_dir)
    app.state.design_box = store

    def changed(project_id: str, message: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": message})

    def name_of(ctx: Any) -> str:
        return getattr(ctx, "display_name", "") or ""

    def pair_or_404(project_id: str, pair_id: str) -> dict[str, Any]:
        p = store.get_pair(project_id, pair_id)
        if not p:
            raise HTTPException(404, "검토 조합을 찾을 수 없습니다.")
        return p

    def pair_detail(project_id: str, pair_id: str) -> dict[str, Any]:
        p = pair_or_404(project_id, pair_id)
        res = store.result(project_id, pair_id)
        return {"pair": _brief({**p, "result": res}), "result": res, "comments": store.comments(pair_id), "reviews": store.reviews(pair_id),
                "pcb_diff": store.revision_diff(project_id, p["pcb_id"]), "mech_diff": store.revision_diff(project_id, p["mech_id"])}

    @app.get("/api/projects/{project_id}/design-box")
    async def design_box(project_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        files = store.list_files(project_id)
        boards = sorted({f["board"] for f in files})
        return {"files": files, "pairs": [_brief(p) for p in store.pairs(project_id)], "kinds": KINDS,
                "rules": {b: store.rules(project_id, b) for b in boards}}

    @app.post("/api/projects/{project_id}/design-box/files")
    async def design_upload(project_id: str, request: Request, file: UploadFile = File(...), kind: str = Form(...),
                            board: str = Form(""), revision: str = Form("")) -> dict[str, Any]:
        ensure_visible(request, project_id)
        data = await file.read(MAX_BYTES + 1)
        try:
            f = await asyncio.to_thread(store.add_file, project_id, kind, board, revision, file.filename or "design", data, who(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        out: dict[str, Any] = {"file": f, "pair": None}
        other = store.latest(project_id, "mech" if f["kind"] == "pcb" else "pcb", f["board"])
        if other:  # 같은 보드의 상대 파일 최신 판본과 자동으로 짝을 짓고 검사한다
            p = store.pair(project_id, f["id"] if f["kind"] == "pcb" else other["id"], other["id"] if f["kind"] == "pcb" else f["id"], who(request))
            out["pair"] = await asyncio.to_thread(pair_detail, project_id, p["id"])
        if not f.get("duplicate"):
            audit(request, "설계함 파일 등록", project_id, f"[{f['kind_label']}] {f['board']} {f['revision']} {f['original_name']}")
            changed(project_id, "설계함 갱신")
        return out

    @app.get("/api/projects/{project_id}/design-box/files/{file_id}/raw")
    async def design_raw(project_id: str, file_id: str, request: Request) -> FileResponse:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):  # 원본 내려받기는 미리보기와 따로 확인한다
            raise HTTPException(403, "원본을 내려받을 권한이 없습니다.")
        f = store.get_file(project_id, file_id)
        if not f or not store.raw_path(f).is_file():
            raise HTTPException(404, "파일을 찾을 수 없습니다.")
        audit(request, "설계함 원본 내려받기", project_id, f"{f['revision']} {f['original_name']}")
        return FileResponse(store.raw_path(f), filename=f["original_name"], media_type="application/octet-stream")

    @app.put("/api/projects/{project_id}/design-box/files/{file_id}/units")
    async def design_units(project_id: str, file_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        try:
            f = store.set_units(project_id, file_id, str(body.get("units") or ""), who(request))
        except KeyError as exc:
            raise HTTPException(404, "파일을 찾을 수 없습니다.") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "설계함 단위 지정", project_id, f"{f['revision']} → {f['units']}")
        changed(project_id, "설계함 갱신")
        return {"file": f}

    @app.put("/api/projects/{project_id}/design-box/rules")
    async def design_rules(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not (ctx.can("manage_rules") or ctx.can("approve_gates")):
            raise HTTPException(403, "정합 검사 기준은 팀장 · 기준 관리자가 정합니다.")
        board = str(body.get("board") or "").strip()[:80] or "기본 보드"
        try:
            r = store.set_rules(project_id, board, body, who(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "설계함 검사 기준 변경", project_id, f"{board}: {json.dumps(r['rules'], ensure_ascii=False)}")
        changed(project_id, "설계함 갱신")
        return r

    @app.post("/api/projects/{project_id}/design-box/pairs")
    async def design_pair(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        try:
            p = store.pair(project_id, str(body.get("pcb_id") or ""), str(body.get("mech_id") or ""), who(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return await asyncio.to_thread(pair_detail, project_id, p["id"])

    @app.get("/api/projects/{project_id}/design-box/pairs/{pair_id}")
    async def design_pair_get(project_id: str, pair_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        return await asyncio.to_thread(pair_detail, project_id, pair_id)

    @app.put("/api/projects/{project_id}/design-box/pairs/{pair_id}/alignment")
    async def design_align(project_id: str, pair_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        choice = body.get("choice")
        if choice is not None and not isinstance(choice, dict):
            raise HTTPException(400, "정렬 선택 형식이 올바르지 않습니다.")
        try:
            store.set_alignment(project_id, pair_id, choice, who(request))
        except KeyError as exc:
            raise HTTPException(404, "검토 조합을 찾을 수 없습니다.") from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, "정렬 값은 숫자여야 합니다.") from exc
        audit(request, "설계함 정렬 선택" if choice else "설계함 정렬 자동으로 되돌림", project_id, pair_id)
        changed(project_id, "설계함 갱신")
        return await asyncio.to_thread(pair_detail, project_id, pair_id)

    @app.post("/api/projects/{project_id}/design-box/pairs/{pair_id}/comments")
    async def design_comment(project_id: str, pair_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        p = pair_or_404(project_id, pair_id)
        try:
            out = store.add_comment(project_id, p, body, who(request), name_of(ctx))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        changed(project_id, "설계함 의견")
        return out

    @app.post("/api/projects/{project_id}/design-box/pairs/{pair_id}/review")
    async def design_review(project_id: str, pair_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """검토 확인: 사람이 본 두 판본 지문을 함께 보내야 한다. 산출물 승인과는 별개다."""
        ensure_visible(request, project_id)
        p = pair_or_404(project_id, pair_id)
        verdict = str(body.get("verdict") or "checked")
        if verdict not in ("checked", "needs_change"):
            raise HTTPException(400, "검토 결과는 확인 또는 수정 필요입니다.")
        try:
            out = store.review(project_id, p, str(body.get("pcb_sha") or ""), str(body.get("mech_sha") or ""), who(request), verdict)
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc
        audit(request, "설계함 검토 확인", project_id, f"{pair_id} {verdict}")
        changed(project_id, "설계함 갱신")
        return {"reviews": out}

    @app.post("/api/projects/{project_id}/design-box/views")
    async def design_view_make(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        pair_id, file_id = str(body.get("pair_id") or ""), str(body.get("file_id") or "")
        if pair_id:
            pair_or_404(project_id, pair_id)
        elif not file_id or not store.get_file(project_id, file_id):
            raise HTTPException(400, "공유할 조합이나 파일을 골라 주세요.")
        state = body.get("state") if isinstance(body.get("state"), dict) else {}
        try:
            token = store.make_view(project_id, pair_id, file_id, state, who(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"token": token, "path": f"#p/{project_id}?design={token}"}

    @app.get("/api/design-box/views/{token}")
    async def design_view_get(token: str, request: Request) -> dict[str, Any]:
        v = store.view(token)
        if not v:
            raise HTTPException(404, "공유 보기를 찾을 수 없습니다.")
        ensure_visible(request, v["project_id"])  # 열쇠가 있어도 과제를 볼 권한이 있어야 연다
        return v

    return store
