"""Platform 4.23.0: 펌웨어 검증 빌드 한 묶음 (계획안 3장, ADR 046).

「이 판본 빌드」 한 번으로 기준 고정 → 인터페이스 대조 → 변경안 → PC 시험 → 대상 빌드 → 묶음 생성을 차례로 실행한다.
- 같은 소스 · 보드 설정 · 도구 상태로 다시 누르면 새로 빌드하지 않고 같은 실행 기록을 돌려준다(진행 중이면 그 실행).
- 핀표에 충돌이 있으면 대상 빌드를 막고, 미확인 핀이 남아 있으면 배포용 빌드를 만들지 않는다.
- 대상 컴파일러가 없거나 빌드가 실패하면 그 실행에는 실행 파일이 없다. 과거 실행의 HEX 를 붙이지 않는다.
- 변경안(Codex 응답)은 기준 해시가 맞을 때만 새 소스 판본으로 만든다. 원본 판본은 그대로 둔다.
- PC 시험은 팀장이 보드별로 허용한 경우에만 tests/test_*.c 를 컴파일 · 실행한다(업로드한 코드를 서버에서 실행하므로).
- 실보드 시험 · 플래시 기록 · 양산 배포는 범위 밖이며 항상 「미확인」으로 둔다.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Optional

from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .blackboard import safe_name
from .change_log import Entity, Field, tracking
from .db_utils import connect, retry_locked
from .fw_implement import ResponseRejected
from .fw_verifier import load_catalog, part_info, pin_csp

MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 200 * 1024 * 1024
MAX_FILES = 4000
MAX_RATIO = 200  # 압축률이 이보다 크면 압축 폭탄으로 본다
TEST_TIMEOUT_S = 20.0
STALE_RUN_S = 30 * 60
STEP_LABELS = (("baseline", "기준 고정"), ("interface", "인터페이스 대조"), ("change", "변경안"),
               ("pc_test", "PC 시험"), ("target", "대상 빌드"), ("bundle", "묶음 생성"))
FUNCTIONS = ("gpio_in", "gpio_out", "exti", "timer_ch", "adc", "uart", "spi", "i2c", "pwm")

DDL = [
    """CREATE TABLE IF NOT EXISTS fw_boards (
        project_id TEXT NOT NULL, board TEXT NOT NULL, mcu_part TEXT NOT NULL, bindings_json TEXT NOT NULL,
        pc_tests_allowed INTEGER NOT NULL DEFAULT 0, pc_tests_by TEXT NOT NULL DEFAULT '', set_by TEXT NOT NULL, set_at TEXT NOT NULL,
        PRIMARY KEY (project_id, board))""",
    """CREATE TABLE IF NOT EXISTS fw_sources (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL, revision TEXT NOT NULL, tree_sha TEXT NOT NULL,
        files_json TEXT NOT NULL, origin TEXT NOT NULL, parent_id TEXT NOT NULL DEFAULT '', change_json TEXT NOT NULL DEFAULT '',
        original_name TEXT NOT NULL DEFAULT '', uploaded_by TEXT NOT NULL, uploaded_at TEXT NOT NULL,
        UNIQUE (project_id, board, tree_sha))""",
    """CREATE TABLE IF NOT EXISTS fw_runs (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL, source_id TEXT NOT NULL, run_key TEXT NOT NULL,
        status TEXT NOT NULL, steps_json TEXT NOT NULL, result_json TEXT NOT NULL DEFAULT '', started_by TEXT NOT NULL,
        started_at TEXT NOT NULL, finished_at TEXT NOT NULL DEFAULT '', UNIQUE (project_id, run_key))""",
    "CREATE INDEX IF NOT EXISTS idx_fw_runs_project ON fw_runs(project_id, board, started_at)",
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _age_s(iso: str) -> float:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds()
    except ValueError:
        return 0.0


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dict_row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


# ---------------------------------------------------------------- 압축 풀기 (한도 · 경로 검사)
def _safe_rel(name: str) -> Optional[PurePosixPath]:
    norm = name.replace("\\", "/")
    p = PurePosixPath(norm)
    if norm.startswith("/") or (len(norm) > 1 and norm[1] == ":") or any(part == ".." for part in p.parts) or "\x00" in norm:
        raise ValueError(f"압축 안에 허용되지 않는 경로가 있습니다: {name[:80]}")
    return p if p.parts else None


def unpack_source(data: bytes, dest: Path) -> list[dict[str, Any]]:
    """zip 만 받는다. 한 폴더로 감싼 묶음이면 그 안을 프로젝트 뿌리로 본다. 반환: [{path, sha256, bytes}]."""
    if len(data) > MAX_ZIP_BYTES:
        raise ValueError("압축 파일이 너무 큽니다 (50MB 이하).")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("zip 파일이 아닙니다. 프로젝트 폴더를 zip으로 묶어 올려 주세요.") from exc
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise ValueError(f"파일이 너무 많습니다 ({MAX_FILES}개 이하).")
        total = sum(i.file_size for i in infos)
        if total > MAX_UNPACKED_BYTES or (data and total / max(len(data), 1) > MAX_RATIO and total > 10 * 1024 * 1024):
            raise ValueError("압축을 풀면 너무 커집니다. 빌드 산출물 폴더를 빼고 다시 묶어 주세요.")
        rels = []
        for i in infos:
            if ((i.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError(f"심볼릭 링크는 받지 않습니다: {i.filename[:80]}")
            rel = _safe_rel(i.filename)
            if rel and not any(part.startswith("__MACOSX") for part in rel.parts):
                rels.append((i, rel))
        tops = {r.parts[0] for _, r in rels}
        strip = len(tops) == 1 and all(len(r.parts) > 1 for _, r in rels) and not any(r.parts[0] == "User" for _, r in rels)
        dest.mkdir(parents=True, exist_ok=True)
        root = dest.resolve()
        out = []
        for i, rel in rels:
            parts = rel.parts[1:] if strip else rel.parts
            target = (root / Path(*parts)).resolve()
            if root not in target.parents:
                raise ValueError(f"압축 해제 경로가 프로젝트 밖입니다: {i.filename[:80]}")
            target.parent.mkdir(parents=True, exist_ok=True)
            blob = zf.read(i)
            target.write_bytes(blob)
            out.append({"path": "/".join(parts), "sha256": _sha(blob), "bytes": len(blob)})
    out.sort(key=lambda f: f["path"])
    return out


def tree_sha(files: list[dict[str, Any]]) -> str:
    return _sha("\n".join(f"{f['path']}\t{f['sha256']}" for f in sorted(files, key=lambda f: f["path"])).encode())


def scan_tree(root: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            b = p.read_bytes()
            out.append({"path": p.relative_to(root).as_posix(), "sha256": _sha(b), "bytes": len(b)})
    return out


# ---------------------------------------------------------------- 보드 설정
def clean_bindings(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) > 256:
        raise ValueError("핀 연결표 형식이 올바르지 않습니다.")
    out = []
    for b in raw:
        if not isinstance(b, dict):
            raise ValueError("핀 연결표 형식이 올바르지 않습니다.")
        sig = str(b.get("signal_id") or "").strip()[:60]
        if not sig:
            continue
        fn = str(b.get("function") or "gpio_in")
        if fn not in FUNCTIONS:
            raise ValueError(f"{sig}: 기능은 {', '.join(FUNCTIONS)} 중 하나입니다.")
        v = b.get("voltage_v")
        level = str(b.get("active_level") or "")
        pull = str(b.get("pull") or "")
        extra = {"pull": pull} if pull in ("up", "down", "none") and fn in ("gpio_in", "exti") else {}  # 4.72.0: 입력 내부 저항(선택)
        out.append({**extra, "signal_id": sig, "pin": str(b.get("pin") or "").strip().upper()[:6], "function": fn,
                    "resource": str(b.get("resource") or "").strip().upper()[:20],
                    "active_level": level if level in ("high", "low") else "",
                    "voltage_v": float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None,
                    "epistemic_state": "verified" if b.get("epistemic_state") == "verified" else "unverified"})
    return out


def interface_check(mcu_part: str, bindings: list[dict[str, Any]]) -> dict[str, Any]:
    """핀 CSP + 극성 확인. violations 가 있으면 막고, unknown 이 있으면 배포용 빌드를 만들지 않는다."""
    csp = pin_csp(bindings, mcu_part)
    unknown = list(csp["unknown"])
    for b in bindings:
        if b["function"] in ("gpio_in", "gpio_out", "exti") and not b["active_level"]:
            unknown.append({"code": "POLARITY_UNSET", "signal_id": b["signal_id"], "detail": "활성 레벨(극성)이 정해지지 않았습니다."})
    if not bindings:
        unknown.append({"code": "NO_BINDINGS", "detail": "보드 핀 연결표가 비어 있습니다."})
    return {**csp, "unknown": unknown, "ok": not csp["violations"] and not unknown,
            "status": "violation" if csp["violations"] else ("unknown" if unknown else "ok")}


# ---------------------------------------------------------------- 저장소
def _binding_text(b: dict[str, Any]) -> str:
    level = {"high": "High 활성", "low": "Low 활성"}.get(b["active_level"], "극성 미정")
    volt = f"{b['voltage_v']:g}V" if b["voltage_v"] is not None else "전압 미정"
    return " · ".join(x for x in (b["signal_id"], b["pin"] or "핀 미정", b["function"], b["resource"], level, volt,
                                  "확정" if b["epistemic_state"] == "verified" else "미확정") if x)


BOARD = Entity("fw_board", "펌웨어 보드 설정", "file", "fw_boards", (
    Field("mcu_part", "MCU"), Field("bindings", "핀 연결", "long", read=lambda v: "\n".join(map(_binding_text, v or []))),
    Field("pc_tests_allowed", "PC 시험 실행", "choice", {False: "막음", True: "허용"})), title="board", need="view_artifacts")
SOURCE = Entity("fw_source", "펌웨어 소스", "file", "fw_sources", (
    Field("board", "보드"), Field("origin", "들어온 길", "choice", {"upload": "파일 올림", "change": "변경안 적용"}),
    Field("change_json", "코드 변경", "long", read=lambda v: json.loads(v).get("patch", "") if v else "")),
    title=lambda r: f"{r['revision']} · {r['original_name']}", need="view_artifacts", made="올림")


class FwStore:
    def __init__(self, db_path: Path, workspace: Path):
        self._db = db_path
        self._ws = workspace
        with closing(connect(db_path)) as conn, conn:
            for stmt in DDL:
                conn.execute(stmt)

    def base(self, project_id: str) -> Path:
        return self._ws.resolve() / safe_name(project_id) / "fw_box"

    def source_dir(self, project_id: str, sid: str) -> Path:
        return self.base(project_id) / "sources" / safe_name(sid) / "src"

    def run_dir(self, project_id: str, rid: str) -> Path:
        return self.base(project_id) / "runs" / safe_name(rid)

    def _one(self, sql: str, args: tuple[Any, ...]) -> Optional[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _dict_row
            return conn.execute(sql, args).fetchone()

    def _all(self, sql: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _dict_row
            return conn.execute(sql, args).fetchall()

    # 보드
    def board(self, project_id: str, board: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM fw_boards WHERE project_id=? AND board=?", (project_id, board))
        return _board_out(r) if r else None

    def boards(self, project_id: str) -> list[dict[str, Any]]:
        return [_board_out(r) for r in self._all("SELECT * FROM fw_boards WHERE project_id=? ORDER BY board", (project_id,))]

    @retry_locked
    def set_board(self, project_id: str, board: str, mcu_part: str, bindings: Any, who: str,
                  pc_tests: Optional[bool] = None) -> dict[str, Any]:
        board = board.strip()[:80] or "기본 보드"
        if not part_info(mcu_part):
            raise ValueError(f"카탈로그에 없는 MCU 형번입니다: {mcu_part}")
        rows = clean_bindings(bindings)
        cur = self.board(project_id, board)
        allowed = cur["pc_tests_allowed"] if cur else False
        by = cur["pc_tests_by"] if cur else ""
        if pc_tests is not None and pc_tests != allowed:
            allowed, by = pc_tests, who if pc_tests else ""
        mcu = part_info(mcu_part)["part"]
        with closing(connect(self._db)) as conn, conn:
            conn.execute("INSERT INTO fw_boards VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(project_id, board) DO UPDATE SET "
                         "mcu_part=excluded.mcu_part, bindings_json=excluded.bindings_json, pc_tests_allowed=excluded.pc_tests_allowed, "
                         "pc_tests_by=excluded.pc_tests_by, set_by=excluded.set_by, set_at=excluded.set_at",
                         (project_id, board, mcu, json.dumps(rows, ensure_ascii=False), int(allowed), by, who, _now()))
            BOARD.write(conn, f"{project_id}/{board}", {**cur, "project_id": project_id} if cur else None,
                        {"project_id": project_id, "board": board, "mcu_part": mcu, "bindings": rows, "pc_tests_allowed": allowed})
        return self.board(project_id, board) or {}

    # 소스
    def source(self, project_id: str, sid: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM fw_sources WHERE project_id=? AND id=?", (project_id, sid))
        return _source_out(r) if r else None

    def sources(self, project_id: str) -> list[dict[str, Any]]:
        return [_source_out(r) for r in self._all("SELECT * FROM fw_sources WHERE project_id=? ORDER BY uploaded_at DESC, rowid DESC",
                                                  (project_id,))]

    def _add_source(self, project_id: str, board: str, revision: str, files: list[dict[str, Any]], tmp: Path, origin: str,
                    parent: str, change: Optional[dict[str, Any]], name: str, who: str) -> dict[str, Any]:
        sha = tree_sha(files)
        dup = self._one("SELECT * FROM fw_sources WHERE project_id=? AND board=? AND tree_sha=?", (project_id, board, sha))
        if dup:
            shutil.rmtree(tmp.parent, ignore_errors=True)
            return {**_source_out(dup), "duplicate": True}
        sid = "fws_" + uuid.uuid4().hex[:16]
        dest = self.source_dir(project_id, sid)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp), str(dest))
        shutil.rmtree(tmp.parent, ignore_errors=True)
        n = 1 + len(self._all("SELECT id FROM fw_sources WHERE project_id=? AND board=?", (project_id, board)))
        with closing(connect(self._db)) as conn, conn, tracking(conn, SOURCE.at(sid)):
            conn.execute("INSERT INTO fw_sources VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (sid, project_id, board, (revision or f"F{n:02d}")[:40], sha, json.dumps(files, ensure_ascii=False), origin, parent,
                          json.dumps(change, ensure_ascii=False) if change else "", name[:200], who, _now()))
        return {**(self.source(project_id, sid) or {}), "duplicate": False}

    @retry_locked
    def add_upload(self, project_id: str, board: str, revision: str, name: str, data: bytes, who: str) -> dict[str, Any]:
        board = board.strip()[:80] or "기본 보드"
        tmp = Path(tempfile.mkdtemp(prefix="rdax_fwsrc_")) / "src"
        try:
            files = unpack_source(data, tmp)
        except Exception:
            shutil.rmtree(tmp.parent, ignore_errors=True)
            raise
        if not any(f["path"].startswith("User/") and f["path"].endswith(".c") for f in files):
            shutil.rmtree(tmp.parent, ignore_errors=True)
            raise ValueError("User 폴더의 C 소스를 찾지 못했습니다. GD32 프로젝트 폴더(User/ 포함)를 zip으로 올려 주세요.")
        return self._add_source(project_id, board, revision.strip(), files, tmp, "upload", "", None, name, who)

    @retry_locked
    def add_change(self, project_id: str, sid: str, raw: str, who: str) -> dict[str, Any]:
        """Codex 변경 응답(계약 키 6개)을 복제본에 적용해 새 판본을 만든다. 기준이 다르면 BASE_MISMATCH."""
        from .fw_implement import apply_response, parse_response

        src = self.source(project_id, sid)
        if not src:
            raise KeyError(sid)
        resp = parse_response(raw)
        tmp = Path(tempfile.mkdtemp(prefix="rdax_fwchg_")) / "src"
        shutil.copytree(self.source_dir(project_id, sid), tmp)
        try:
            before = (tmp / resp["path"]).read_text(encoding="utf-8") if (tmp / resp["path"]).is_file() else ""
            applied = apply_response(tmp, resp)
            after = (tmp / resp["path"]).read_text(encoding="utf-8")
        except Exception:
            shutil.rmtree(tmp.parent, ignore_errors=True)
            raise
        import difflib

        patch = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"a/{resp['path']}", f"b/{resp['path']}"))
        change = {**applied, "tests": resp["tests"], "assumptions": resp["assumptions"], "patch": patch[:200_000]}
        return self._add_source(project_id, src["board"], "", scan_tree(tmp), tmp, "change", sid, change, src["original_name"], who)

    # 실행
    def run(self, project_id: str, rid: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM fw_runs WHERE project_id=? AND id=?", (project_id, rid))
        return _run_out(r) if r else None

    def runs(self, project_id: str, limit: int = 20) -> list[dict[str, Any]]:
        return [_run_out(r) for r in self._all("SELECT * FROM fw_runs WHERE project_id=? ORDER BY started_at DESC, rowid DESC LIMIT ?",
                                               (project_id, limit))]

    def last_built(self, project_id: str, board: str, exclude: str) -> Optional[dict[str, Any]]:
        for r in self._all("SELECT * FROM fw_runs WHERE project_id=? AND board=? AND id<>? AND status='done' ORDER BY started_at DESC",
                           (project_id, board, exclude)):
            out = _run_out(r)
            if (out["result"] or {}).get("target", {}).get("status") == "built":
                return out
        return None

    @retry_locked
    def start(self, project_id: str, sid: str, key: str, who: str) -> tuple[dict[str, Any], bool]:
        """같은 열쇠의 실행이 있으면 그것을 돌려준다(새로 만들었는지 함께)."""
        src = self.source(project_id, sid)
        if not src:
            raise KeyError(sid)
        old = self._one("SELECT * FROM fw_runs WHERE project_id=? AND run_key=?", (project_id, key))
        if old and old["status"] == "running" and _age_s(old["started_at"]) > STALE_RUN_S:
            self.forget(project_id, old["id"])  # 서버가 다시 시작돼 끝나지 못한 실행
            self.save_steps(old["id"], json.loads(old["steps_json"]), "incomplete", {"error": "서버가 다시 시작되어 실행이 끝나지 못했습니다."})
        rid = "fwr_" + uuid.uuid4().hex[:16]
        steps = [{"key": k, "label": label, "status": "pending", "detail": ""} for k, label in STEP_LABELS]
        with closing(connect(self._db)) as conn, conn:
            n = conn.execute("INSERT OR IGNORE INTO fw_runs (id, project_id, board, source_id, run_key, status, steps_json, started_by, started_at) "
                             "VALUES (?,?,?,?,?,?,?,?,?)", (rid, project_id, src["board"], sid, key, "running",
                                                            json.dumps(steps, ensure_ascii=False), who, _now())).rowcount
        if n:
            return self.run(project_id, rid) or {}, True
        r = self._one("SELECT * FROM fw_runs WHERE project_id=? AND run_key=?", (project_id, key))
        return _run_out(r), False

    @retry_locked
    def save_steps(self, rid: str, steps: list[dict[str, Any]], status: str = "running", result: Optional[dict[str, Any]] = None) -> None:
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE fw_runs SET steps_json=?, status=?, result_json=?, finished_at=? WHERE id=?",
                         (json.dumps(steps, ensure_ascii=False), status, json.dumps(result, ensure_ascii=False) if result else "",
                          _now() if status != "running" else "", rid))

    @retry_locked
    def forget(self, project_id: str, rid: str) -> None:
        """도구가 없거나 서버가 끊겨 끝나지 못한 실행은 열쇠를 풀어 다시 누를 수 있게 한다(기록은 남김)."""
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE fw_runs SET run_key = run_key || ':' || id WHERE project_id=? AND id=?", (project_id, rid))


def _board_out(r: dict[str, Any]) -> dict[str, Any]:
    return {"board": r["board"], "mcu_part": r["mcu_part"], "bindings": json.loads(r["bindings_json"]),
            "pc_tests_allowed": bool(r["pc_tests_allowed"]), "pc_tests_by": r["pc_tests_by"], "set_by": r["set_by"], "set_at": r["set_at"]}


def _source_out(r: dict[str, Any]) -> dict[str, Any]:
    files = json.loads(r["files_json"])
    change = json.loads(r["change_json"]) if r["change_json"] else None
    return {**{k: r[k] for k in ("id", "project_id", "board", "revision", "tree_sha", "origin", "parent_id", "original_name",
                                 "uploaded_by", "uploaded_at")},
            "file_count": len(files), "c_files": sum(1 for f in files if f["path"].endswith(".c")),
            "has_tests": any(re.match(r"tests/test_[^/]+\.c$", f["path"]) for f in files),
            "has_ewp": any(f["path"].lower().endswith(".ewp") for f in files),
            "change": {k: v for k, v in change.items() if k != "patch"} if change else None}


def _run_out(r: dict[str, Any]) -> dict[str, Any]:
    return {**{k: r[k] for k in ("id", "project_id", "board", "source_id", "status", "started_by", "started_at", "finished_at")},
            "steps": json.loads(r["steps_json"]), "result": json.loads(r["result_json"]) if r["result_json"] else None}


# ---------------------------------------------------------------- 실행
def run_key(source: dict[str, Any], board: dict[str, Any], tools: dict[str, Any]) -> str:
    cfg = {"mcu_part": board["mcu_part"], "bindings": board["bindings"], "pc_tests_allowed": board["pc_tests_allowed"]}
    return _sha(json.dumps([source["tree_sha"], cfg, tools, "fw-build-1"], sort_keys=True, ensure_ascii=False).encode())


def tool_state(manager: Any) -> dict[str, Any]:
    out = {}
    for tid in ("arm_none_eabi_gcc", "mingw_gcc"):
        r = manager.require(tid)
        out[tid] = {"status": r["status"], "paths": r.get("paths") or {}}
    return out


def _limits() -> Optional[Callable[[], None]]:
    if sys.platform == "win32":
        return None

    def apply() -> None:
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (int(TEST_TIMEOUT_S), int(TEST_TIMEOUT_S)))
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
        os.setsid()
    return apply


def run_pc_tests(src: Path, gcc: str, work: Path) -> dict[str, Any]:
    """tests/test_*.c 를 각각 실행 파일로 만들어 돌린다. 반환 코드 0 이 통과. 실패를 숨기려 기준을 바꾸지 않는다."""
    tests = sorted((src / "tests").glob("test_*.c")) if (src / "tests").is_dir() else []
    results = []
    env = {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "LANG": "C"}
    for t in tests:
        exe = work / (t.stem + (".exe" if sys.platform == "win32" else ""))
        flags = ["-std=c99", "-Wall", "-O1", "-DRDAX_HOST_TEST", "-I", str(src / "User"), "-I", str(src / "tests")]
        comp = subprocess.run([gcc, *flags, str(t), "-o", str(exe)], capture_output=True, text=True, timeout=60, cwd=str(work))
        if comp.returncode != 0:
            results.append({"name": t.name, "status": "compile_error", "output": (comp.stderr or "")[-1500:]})
            continue
        try:
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=TEST_TIMEOUT_S, cwd=str(work), env=env,
                                 preexec_fn=_limits())
            results.append({"name": t.name, "status": "passed" if run.returncode == 0 else "failed", "exit_code": run.returncode,
                            "output": ((run.stdout or "") + (run.stderr or ""))[-1500:]})
        except subprocess.TimeoutExpired:
            results.append({"name": t.name, "status": "timeout", "output": f"{TEST_TIMEOUT_S:g}초 안에 끝나지 않았습니다."})
    return {"tests": results, "passed": sum(1 for r in results if r["status"] == "passed"), "total": len(results)}


def execute(store: FwStore, manager: Any, project_id: str, rid: str) -> dict[str, Any]:
    """실행 하나를 끝까지 진행한다. 단계마다 기록을 저장해 화면이 실제 진행을 보이게 한다."""
    run = store.run(project_id, rid) or {}
    src = store.source(project_id, run["source_id"]) or {}
    board = store.board(project_id, src.get("board", "")) or {}
    steps = run["steps"]
    S = {s["key"]: s for s in steps}
    result: dict[str, Any] = {"pc": {"status": "not_run"}, "target": {"status": "not_run"}, "bench": {"status": "unverified"}}
    out_dir = store.run_dir(project_id, rid)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_base = Path(tempfile.mkdtemp(prefix="rdax_fwrun_"))

    def mark(key: str, status: str, detail: str, **data: Any) -> None:
        S[key].update({"status": status, "detail": detail, **({"data": data} if data else {})})
        store.save_steps(rid, steps)

    try:
        tools = tool_state(manager)
        srcdir = store.source_dir(project_id, src["id"])
        mark("baseline", "ok", f"소스 {src['revision']} · 파일 {src['file_count']}개 · 보드 {board.get('mcu_part', '-')}",
             tree_sha=src["tree_sha"], mcu_part=board.get("mcu_part"),
             tools={k: v["status"] for k, v in tools.items()})
        iface = interface_check(board.get("mcu_part", ""), board.get("bindings", []))
        result["interface"] = iface
        if iface["violations"]:
            mark("interface", "blocked", f"핀 충돌 {len(iface['violations'])}건. 해당 핀을 고친 뒤 다시 실행해 주세요.",
                 violations=iface["violations"], warnings=iface["warnings"])
        elif iface["unknown"]:
            mark("interface", "warn", f"미확인 항목 {len(iface['unknown'])}건. 배포용 빌드는 만들지 않습니다.",
                 unknown=iface["unknown"], warnings=iface["warnings"])
        else:
            mark("interface", "ok", f"핀 {len(board.get('bindings', []))}개 대조 완료", warnings=iface["warnings"])
        ch = src.get("change")
        mark("change", "ok" if ch else "skipped", (f"{ch['path']} 변경 {ch['hunks']}곳 · 요구사항 {', '.join(ch['requirement_ids']) or '-'}"
                                                   if ch else "올린 소스를 그대로 빌드합니다."))
        # PC 시험
        if not src.get("has_tests"):
            mark("pc_test", "skipped", "tests/test_*.c가 없어 PC 시험을 하지 않았습니다.")
            result["pc"] = {"status": "no_tests"}
        elif not board.get("pc_tests_allowed"):
            mark("pc_test", "skipped", "PC 시험 실행이 허용되지 않았습니다. 팀장이 보드 설정에서 허용하면 실행합니다.")
            result["pc"] = {"status": "not_allowed"}
        elif tools["mingw_gcc"]["status"] != "ok":
            mark("pc_test", "waiting", "PC 시험용 컴파일러(호스트 GCC)가 설치되지 않았습니다.")
            result["pc"] = {"status": "tool_required"}
        else:
            pc = run_pc_tests(srcdir, tools["mingw_gcc"]["paths"]["gcc"], work_base)
            ok = pc["passed"] == pc["total"]
            result["pc"] = {"status": "passed" if ok else "failed", **pc}
            mark("pc_test", "ok" if ok else "failed", f"{pc['passed']}/{pc['total']} 통과", tests=pc["tests"])
        # 대상 빌드
        target: dict[str, Any]
        if iface["violations"]:
            target = {"status": "blocked", "reason": "핀 충돌"}
            mark("target", "blocked", "인터페이스 대조에서 막혀 빌드하지 않았습니다.")
        elif result["pc"]["status"] == "failed":
            target = {"status": "blocked", "reason": "PC 시험 실패"}
            mark("target", "blocked", "PC 시험이 실패해 대상 빌드를 하지 않았습니다.")
        elif iface["unknown"]:
            target = {"status": "blocked_unconfirmed_pin", "reason": "미확인 핀"}
            mark("target", "blocked", "미확인 핀 · 극성이 있어 배포용 빌드를 만들지 않았습니다.")
        else:
            from .arm_gcc_builder import build_gcc

            base = store.last_built(project_id, src["board"], rid)
            bl = (base or {}).get("result", {}).get("target", {}).get("memory") if base else None
            target = build_gcc(srcdir, manager=manager, mcu_part=board["mcu_part"], pin_states={}, out_dir=out_dir / "target",
                               baseline=bl, run_id=rid, pins_verified=True, work_base=work_base)
            if target.get("status") == "built":
                target["baseline_run"] = base["id"] if base else ""
                mem = target.get("memory") or {}
                mark("target", "ok", f"{target['verification_badge']} · Flash {target.get('flash_bytes')} B · RAM {target.get('ram_bytes')} B",
                     flash_delta=target.get("flash_delta_bytes"), ram_delta=target.get("ram_delta_bytes"), warnings=mem.get("warnings"))
            elif target.get("status") == "tool_required":
                mark("target", "waiting", "대상 컴파일러(Arm GCC)가 설치되지 않았습니다. 설치 후 다시 실행하면 이 단계부터 진행합니다.")
            else:
                mark("target", "failed", f"빌드 실패({target.get('code', '')}). 기록을 확인해 주세요.")
        result["target"] = {k: v for k, v in target.items() if k not in ("artifacts",)}
        files = (target.get("artifacts") or {}) if target.get("status") == "built" else {}
        result["target"]["files"] = {k: {"name": Path(v["path"]).name, "sha256": v["sha256"], "bytes": v["bytes"]} for k, v in files.items()}
        # 묶음
        bundle = make_bundle(out_dir, src, board, steps, result, result["target"]["files"], store, project_id)
        result["bundle"] = bundle
        mark("bundle", "ok", f"검토 묶음 {bundle['name']} ({len(bundle['entries'])}개 파일)")
        final = "done" if target.get("status") in ("built", "blocked", "blocked_unconfirmed_pin") or result["pc"]["status"] == "failed" else "incomplete"
        store.save_steps(rid, steps, final, result)
        if final == "incomplete":  # 도구 설치 · 빌드 오류 수정 뒤 같은 소스로 다시 누를 수 있게 한다
            store.forget(project_id, rid)
        return store.run(project_id, rid) or {}
    except Exception as exc:  # noqa: BLE001 — 실패 단계를 남기고 끝낸다
        for s in steps:
            if s["status"] == "pending":
                s["status"] = "failed"
                s["detail"] = f"내부 오류: {type(exc).__name__}"
                break
        store.save_steps(rid, steps, "incomplete", {**result, "error": str(exc)[:500]})
        store.forget(project_id, rid)
        return store.run(project_id, rid) or {}
    finally:
        shutil.rmtree(work_base, ignore_errors=True)


def make_bundle(out_dir: Path, src: dict[str, Any], board: dict[str, Any], steps: list[dict[str, Any]], result: dict[str, Any],
                files: dict[str, dict[str, Any]], store: FwStore, project_id: str) -> dict[str, Any]:
    """검토 묶음 zip. 실행 파일은 이번 실행에서 빌드에 성공했을 때만 넣는다."""
    name = f"fw-review-{src['revision']}-{out_dir.name}.zip"
    entries: dict[str, bytes] = {}
    manifest = {"source": {k: src[k] for k in ("id", "revision", "tree_sha", "origin", "parent_id")},
                "board": {k: board.get(k) for k in ("board", "mcu_part", "pc_tests_allowed")}, "steps": steps,
                "pc": result.get("pc"), "target": {k: v for k, v in (result.get("target") or {}).items() if k != "log_tail"},
                "bench": "실보드 시험 미확인", "generated_at": _now()}
    entries["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
    rows = ["signal_id,pin,function,resource,active_level,state"] + [
        ",".join(str(b.get(k) or "") for k in ("signal_id", "pin", "function", "resource", "active_level", "epistemic_state"))
        for b in board.get("bindings", [])]
    entries["pinmap.csv"] = ("\n".join(rows) + "\n").encode("utf-8-sig")
    t = result.get("target") or {}
    if t.get("log_tail"):
        entries["build.log"] = t["log_tail"].encode()
    mem = t.get("memory") or {}
    if mem.get("parsed"):
        entries["memory.csv"] = (f"item,bytes,delta\nflash,{t.get('flash_bytes')},{t.get('flash_delta_bytes') or ''}\n"
                                 f"ram,{t.get('ram_bytes')},{t.get('ram_delta_bytes') or ''}\n").encode()
    for test in (result.get("pc") or {}).get("tests") or []:
        entries[f"tests/{test['name']}.txt"] = f"{test['status']}\n{test.get('output', '')}".encode()
    ch = None
    if src.get("origin") == "change":
        raw = store._one("SELECT change_json FROM fw_sources WHERE id=?", (src["id"],))
        ch = json.loads(raw["change_json"]) if raw and raw["change_json"] else None
    if ch and ch.get("patch"):
        entries["change.patch"] = ch["patch"].encode()
    for kind, meta in files.items():
        p = out_dir / "target" / out_dir.name / meta["name"]
        if p.is_file():
            entries[f"target/{meta['name']}"] = p.read_bytes()
    with zipfile.ZipFile(out_dir / name, "w", zipfile.ZIP_DEFLATED) as zf:
        for k, v in entries.items():
            zf.writestr(k, v)
    return {"name": name, "entries": sorted(entries)}


# ---------------------------------------------------------------- API
def install(app: Any, engine: Any, *, ensure_visible: Callable[..., Any], who: Callable[..., str], audit: Callable[..., None],
            manager: Any) -> FwStore:
    store = FwStore(engine.settings.db_path, engine.settings.workspace_dir)
    app.state.fw_build = store
    tasks: set[Any] = set()

    def need_view(request: Request, project_id: str) -> Any:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "펌웨어 빌드를 볼 권한이 없습니다.")
        return ctx

    def changed(project_id: str, message: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": message})

    @app.get("/api/projects/{project_id}/fw")
    async def fw_home(project_id: str, request: Request) -> dict[str, Any]:
        need_view(request, project_id)
        tools = await asyncio.to_thread(tool_state, manager)
        parts = load_catalog().get("parts") or {}
        return {"boards": store.boards(project_id), "sources": store.sources(project_id), "runs": store.runs(project_id),
                "parts": sorted(parts), "functions": list(FUNCTIONS),
                "part_memory": {k: {"flash_kb": v.get("flash_kb"), "ram_kb": v.get("ram_kb")} for k, v in parts.items()},
                "tools": {k: v["status"] for k, v in tools.items()}}

    @app.put("/api/projects/{project_id}/fw/boards")
    async def fw_board(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = need_view(request, project_id)
        pc = body.get("pc_tests_allowed")
        if pc is not None and not (ctx.can("approve_gates") or ctx.can("manage_rules")):
            cur = store.board(project_id, str(body.get("board") or "").strip()[:80] or "기본 보드")
            if bool(pc) != bool(cur and cur["pc_tests_allowed"]):
                raise HTTPException(403, "PC 시험 실행 허용은 팀장이 정합니다.")
        try:
            b = store.set_board(project_id, str(body.get("board") or ""), str(body.get("mcu_part") or ""), body.get("bindings") or [],
                                who(request), None if pc is None else bool(pc))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "펌웨어 보드 설정", project_id, f"{b['board']} {b['mcu_part']} 핀 {len(b['bindings'])}개 · PC 시험 {'허용' if b['pc_tests_allowed'] else '불허'}")
        changed(project_id, "펌웨어 빌드 갱신")
        return b

    @app.post("/api/projects/{project_id}/fw/sources")
    async def fw_upload(project_id: str, request: Request, file: UploadFile = File(...), board: str = Form(""),
                        revision: str = Form("")) -> dict[str, Any]:
        need_view(request, project_id)
        data = await file.read(MAX_ZIP_BYTES + 1)
        try:
            s = await asyncio.to_thread(store.add_upload, project_id, board, revision, file.filename or "firmware.zip", data, who(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not s.get("duplicate"):
            audit(request, "펌웨어 소스 등록", project_id, f"{s['board']} {s['revision']} 파일 {s['file_count']}개")
            changed(project_id, "펌웨어 빌드 갱신")
        return s

    @app.post("/api/projects/{project_id}/fw/sources/{source_id}/change")
    async def fw_change(project_id: str, source_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        need_view(request, project_id)
        raw = body.get("response")
        raw = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
        try:
            s = await asyncio.to_thread(store.add_change, project_id, source_id, raw, who(request))
        except KeyError as exc:
            raise HTTPException(404, "소스 판본을 찾을 수 없습니다.") from exc
        except ResponseRejected as exc:
            code = 409 if exc.code == "BASE_MISMATCH" else 400
            raise HTTPException(code, {"code": exc.code, "message": str(exc), "path": exc.retry_path}) from exc
        audit(request, "펌웨어 변경안 적용", project_id, f"{s['revision']} ← {source_id}")
        changed(project_id, "펌웨어 빌드 갱신")
        return s

    @app.post("/api/projects/{project_id}/fw/runs")
    async def fw_run(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        need_view(request, project_id)
        sid = str(body.get("source_id") or "")
        src = store.source(project_id, sid)
        if not src:
            raise HTTPException(404, "소스 판본을 찾을 수 없습니다.")
        board = store.board(project_id, src["board"])
        if not board:
            raise HTTPException(400, f"「{src['board']}」 보드의 MCU와 핀 연결표를 먼저 정해 주세요.")
        tools = await asyncio.to_thread(tool_state, manager)
        key = run_key(src, board, {k: v["status"] for k, v in tools.items()})
        run, new = store.start(project_id, sid, key, who(request))
        if new:
            audit(request, "펌웨어 검증 빌드 실행", project_id, f"{src['board']} {src['revision']}")
            engine.changes.record(entity="fw_run", label="펌웨어 검증 빌드", project_id=project_id, entity_id=run["id"],
                                  title=f"{src['board']} {src['revision']}", verb="실행", need="view_artifacts")
            async def go() -> None:
                await asyncio.to_thread(execute, store, manager, project_id, run["id"])
                changed(project_id, "펌웨어 빌드 완료")
            t = asyncio.get_running_loop().create_task(go())
            tasks.add(t)
            t.add_done_callback(tasks.discard)
        return {"run": run, "reused": not new}

    @app.get("/api/projects/{project_id}/fw/runs/{run_id}")
    async def fw_run_get(project_id: str, run_id: str, request: Request) -> dict[str, Any]:
        need_view(request, project_id)
        r = store.run(project_id, run_id)
        if not r:
            raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
        return r

    @app.get("/api/projects/{project_id}/fw/runs/{run_id}/bundle")
    async def fw_bundle(project_id: str, run_id: str, request: Request) -> FileResponse:
        need_view(request, project_id)
        r = store.run(project_id, run_id)
        name = ((r or {}).get("result") or {}).get("bundle", {}).get("name", "")
        path = store.run_dir(project_id, run_id) / name if name else None
        if not path or not path.is_file():
            raise HTTPException(404, "검토 묶음이 아직 없습니다.")
        audit(request, "펌웨어 검토 묶음 내려받기", project_id, name)
        return FileResponse(path, filename=name, media_type="application/zip")

    return store
