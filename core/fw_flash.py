"""Platform 4.63.0: 승인한 HEX 를 연결된 보드에 기록하고 결과를 과제로 돌려받는다 (ADR 065).

서버는 보드를 만지지 않는다. 기록은 보드가 꽂힌 PC 의 Connect 가 하고, 서버는 다음만 맡는다.
- HEX 를 다시 읽어 검사하고(파일), 팀장이 승인한 판만 내준다(허용).
- 기록 허가는 작업마다 한 번이다. 같은 시도 번호로 다시 물으면 같은 답을, 다른 번호면 거절한다.
- 결과를 모르면 「결과 확인 필요」로 두고 그 PC 와 그 보드의 새 기록을 막는다. 스스로 다시 기록하지 않는다.
- 파일 검사 · 기록 허용 · 기록 검증 · 실물 동작은 서로 대신하지 않는 네 값이다.
기록 기능은 처음에 꺼져 있고, 꺼도 이력 · HEX 내려받기 · 이미 시작한 기록의 결과 접수는 이어진다.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field as Arg

from . import flash_engine
from .change_log import Entity, Field
from .db_utils import connect, db_transaction, retry_locked

MAX_HEX_BYTES = 1024 * 1024
FLASH_ORIGIN = 0x08000000
RAM_ORIGIN = 0x20000000
GRANT_S = 120          # 허가를 받은 PC 가 이 안에 시작하지 않으면 기록하지 않는다
WAIT_S = 24 * 3600     # PC 가 받아 가지 않은 요청은 하루 뒤 닫는다
SILENT_S = 10 * 60     # 기록 중인데 이만큼 소식이 없으면 결과를 모르는 것으로 본다
MIN_CONNECT = (0, 16, 0)
# 기록기가 식별값을 아는 부품만. 형번을 늘리려면 Connect 의 BoardPart 에도 식별값을 함께 넣는다.
PARTS = {"GD32F310C8T6": {"flash": 64 * 1024, "ram": 8 * 1024, "page": 1024}}

WAITING, WRITING = "waiting", "writing"
OPEN = (WAITING, WRITING, "unknown")
UNRESOLVED = (WRITING, "unknown")
STATES = {"waiting": "PC 확인 대기", "writing": "기록 중", "verified": "기록 검증 통과", "verify_failed": "검증 실패",
          "not_written": "기록하지 않음", "unknown": "결과 확인 필요", "closed": "결과 미확인으로 닫음"}
REASONS = {
    "cancelled": "요청을 취소했습니다.", "declined": "PC에서 거절했습니다.", "expired": "PC가 받아 가지 않아 요청이 끝났습니다.",
    "identity": "연결된 칩이 등록한 MCU와 다릅니다.", "label": "PC에서 적은 기판 판본이 등록한 판본과 다릅니다.",
    "unit": "전에 다른 보드나 다른 판본으로 기록한 기판입니다.",
    "read_failed": "보드를 읽지 못했습니다. GD-Link 연결과 전원을 확인해 주세요.", "changed": "읽은 뒤 보드 내용이 바뀌어 기록하지 않았습니다.",
    "file": "PC가 받은 파일이 승인한 HEX와 달라 기록하지 않았습니다.", "same": "보드 내용이 이미 이 HEX와 같아 기록하지 않았습니다.",
    "refused": "서버가 기록을 허가하지 않았습니다.", "timeout": "허가 시간이 지나 기록하지 않았습니다.",
    "tool": "기록 엔진을 실행하지 못했습니다.", "backup": "원본 백업을 저장하지 못해 기록하지 않았습니다.",
    "protected": "보존 영역을 건드리는 HEX라 기록하지 않았습니다.", "other": "기록 전에 멈췄습니다.",
}

DDL = """
CREATE TABLE IF NOT EXISTS fw_flash_config(
    id INTEGER PRIMARY KEY CHECK (id = 1), enabled INTEGER NOT NULL DEFAULT 0, set_by TEXT NOT NULL DEFAULT '', set_at TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS fw_flash_boards(
    project_id TEXT NOT NULL, board TEXT NOT NULL, rev TEXT NOT NULL, keep_json TEXT NOT NULL DEFAULT '[]',
    set_by TEXT NOT NULL, set_at TEXT NOT NULL, PRIMARY KEY (project_id, board));
CREATE TABLE IF NOT EXISTS fw_flash_pcs(
    device TEXT PRIMARY KEY, email TEXT NOT NULL, hostname TEXT NOT NULL, set_by TEXT NOT NULL, set_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fw_hex(
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL, rev TEXT NOT NULL, mcu_part TEXT NOT NULL, name TEXT NOT NULL,
    sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, info_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft', note TEXT NOT NULL DEFAULT '',
    uploaded_by TEXT NOT NULL, uploaded_at TEXT NOT NULL, decided_by TEXT NOT NULL DEFAULT '', decided_at TEXT NOT NULL DEFAULT '',
    data BLOB NOT NULL, UNIQUE (project_id, board, rev, sha256));
CREATE TABLE IF NOT EXISTS fw_flash_units(
    uid TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL, rev TEXT NOT NULL, job TEXT NOT NULL, bound_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fw_flash_jobs(
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, board TEXT NOT NULL, rev TEXT NOT NULL, basis TEXT NOT NULL DEFAULT '', mcu_part TEXT NOT NULL, kind TEXT NOT NULL,
    hex_id TEXT NOT NULL DEFAULT '', base_job TEXT NOT NULL DEFAULT '', device TEXT NOT NULL, email TEXT NOT NULL, hostname TEXT NOT NULL,
    state TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', requested_by TEXT NOT NULL, requested_at TEXT NOT NULL, created REAL NOT NULL,
    attempt TEXT NOT NULL DEFAULT '', uid TEXT NOT NULL DEFAULT '', began REAL NOT NULL DEFAULT 0, write_json TEXT NOT NULL DEFAULT '{}',
    finished_at TEXT NOT NULL DEFAULT '', behavior TEXT NOT NULL DEFAULT '', behavior_note TEXT NOT NULL DEFAULT '',
    behavior_by TEXT NOT NULL DEFAULT '', behavior_at TEXT NOT NULL DEFAULT '', closed_by TEXT NOT NULL DEFAULT '', closed_note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS idx_fw_flash_jobs ON fw_flash_jobs(project_id, created);
CREATE INDEX IF NOT EXISTS idx_fw_flash_device ON fw_flash_jobs(device, state);
"""

SHA = r"^[0-9a-f]{64}$"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _row(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


def same_label(a: str, b: str) -> bool:
    """「Rev 1.0」 과 「REV1.0」 은 같은 표기로 본다. 숫자나 글자가 다르면 다른 판본이다."""
    def norm(v: str) -> str:
        return re.sub(r"[\s_\-]+", "", v).upper()
    return bool(norm(a)) and norm(a) == norm(b)


def basis_of(engine: Any, pid: str, board: str) -> Optional[dict[str, Any]]:
    """이 보드에 승인된 과제 기준(ADR 064)의 판본들. 과제 기준이 없는 설치나 보드면 None 이고, 그때는 등록한 판본만 본다."""
    store = getattr(engine, "baselines", None)
    if store is None:
        return None
    done = [b for b in store.list(pid) if b["status"] == "approved" and same_label(b["board"], board)]
    if not done:
        return None
    now = next((b["board_rev"] for b in store.currents(pid) if same_label(b["board"], board)), done[0]["board_rev"])
    seqs: dict[str, int] = {}
    for b in done:
        seqs[b["board_rev"]] = max(seqs.get(b["board_rev"], 0), int(b["seq"]))
    return {"rev": now, "seqs": seqs}


def basis_name(basis: Optional[dict[str, Any]], rev: str) -> str:
    hit = next(((r, n) for r, n in (basis or {}).get("seqs", {}).items() if same_label(r, rev)), None)
    return f"{hit[0]} 기준판 {hit[1]:02d}" if hit else ""


def off_basis(basis: Optional[dict[str, Any]], rev: str) -> str:
    """승인된 과제 기준이 있는데 그 안에 없는 판본이면 막는 말."""
    if basis and not basis_name(basis, rev):
        return f"{rev}은(는) 승인한 과제 기준에 없는 판본입니다. 기준에 있는 판본: {', '.join(basis['seqs'])}"
    return ""


# ---------------------------------------------------------------- HEX 검사
def parse_hex(data: bytes) -> dict[int, int]:
    """Intel HEX → {주소: 바이트}. 길이 · 체크섬 · 끝 레코드 · 겹친 주소가 하나라도 어긋나면 받지 않는다."""
    if len(data) > MAX_HEX_BYTES:
        raise ValueError("HEX 파일이 너무 큽니다 (1MB 이하).")
    try:
        lines = data.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("HEX 파일이 아닙니다.") from exc
    out: dict[int, int] = {}
    base, ended = 0, False
    for n, text in enumerate(lines, 1):
        text = text.strip()
        if not text:
            continue
        if ended:
            raise ValueError(f"{n}번째 줄: 끝 표시 뒤에 내용이 더 있습니다.")
        if not re.fullmatch(r":(?:[0-9A-Fa-f]{2}){5,}", text):
            raise ValueError(f"{n}번째 줄: HEX 형식이 아닙니다.")
        rec = bytes.fromhex(text[1:])
        if len(rec) != rec[0] + 5:
            raise ValueError(f"{n}번째 줄: 길이가 맞지 않습니다.")
        if sum(rec) & 0xFF:
            raise ValueError(f"{n}번째 줄: 체크섬이 맞지 않습니다. 파일이 손상됐을 수 있습니다.")
        offset, kind, body = int.from_bytes(rec[1:3], "big"), rec[3], rec[4:-1]
        if kind == 0:
            for i, b in enumerate(body):
                at = base + ((offset + i) & 0xFFFF)
                if at in out:
                    raise ValueError(f"{n}번째 줄: 같은 주소(0x{at:08X})가 두 번 나옵니다.")
                out[at] = b
        elif kind == 1 and not body:
            ended = True
        elif kind in (2, 4) and len(body) == 2:
            base = int.from_bytes(body, "big") << (4 if kind == 2 else 16)
        elif kind not in (3, 5) or len(body) != 4:
            raise ValueError(f"{n}번째 줄: 알 수 없는 레코드입니다.")
    if not ended:
        raise ValueError("끝 표시가 없습니다. 파일이 잘렸을 수 있습니다.")
    if not out:
        raise ValueError("기록할 내용이 없는 HEX입니다.")
    return out


def clean_keep(raw: Any, part: str) -> list[dict[str, Any]]:
    """보존 영역: 설정 · 보정값처럼 HEX 가 지우면 안 되는 주소 범위 (끝 주소 포함)."""
    if not isinstance(raw, list) or len(raw) > 16:
        raise ValueError("보존 영역 형식이 올바르지 않습니다.")
    out = []
    end = FLASH_ORIGIN + PARTS[part]["flash"]
    for r in raw:
        try:
            lo, hi = (int(str(r[k]).strip(), 16) for k in ("start", "end"))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("보존 영역은 0x0800F000처럼 16진 주소로 적어 주세요.") from exc
        if not FLASH_ORIGIN <= lo <= hi < end:
            raise ValueError(f"보존 영역이 Flash 범위(0x{FLASH_ORIGIN:08X} ~ 0x{end - 1:08X}) 밖입니다.")
        out.append({"start": f"0x{lo:08X}", "end": f"0x{hi:08X}", "label": str(r.get("label") or "").strip()[:40]})
    return sorted(out, key=lambda r: r["start"])


def pages_of(addresses: Iterable[int], page: int) -> list[int]:
    return sorted({(a - FLASH_ORIGIN) // page for a in addresses})


def keep_pages(keep: list[dict[str, Any]], page: int) -> set[int]:
    return {p for r in keep for p in range((int(r["start"], 16) - FLASH_ORIGIN) // page, (int(r["end"], 16) - FLASH_ORIGIN) // page + 1)}


def inspect_hex(data: bytes, part: str, keep: list[dict[str, Any]]) -> dict[str, Any]:
    """이 보드에 기록해도 되는 파일인지. 어긋나면 ValueError."""
    spec = PARTS[part]
    image = parse_hex(data)
    lo, hi = min(image), max(image)
    if lo < FLASH_ORIGIN or hi >= FLASH_ORIGIN + spec["flash"]:
        raise ValueError(f"{part}의 Flash 범위 밖 주소가 들어 있습니다 (0x{lo:08X} ~ 0x{hi:08X}).")
    if any(FLASH_ORIGIN + i not in image for i in range(8)):
        raise ValueError("시작 주소(벡터 표)가 없는 HEX입니다. 부트로더와 따로 나눈 파일이면 기록할 수 없습니다.")
    sp, pc = (int.from_bytes(bytes(image[FLASH_ORIGIN + i + k] for k in range(4)), "little") for i in (0, 4))
    if not RAM_ORIGIN < sp <= RAM_ORIGIN + spec["ram"] or sp & 7 or not pc & 1 or pc & ~1 not in image:
        raise ValueError(f"시작 값이 {part}의 메모리와 맞지 않습니다. 다른 MCU용 파일일 수 있습니다.")
    pages = pages_of(image, spec["page"])
    clash = sorted(set(pages) & keep_pages(keep, spec["page"]))
    if clash:
        raise ValueError(f"보존 영역을 지우게 되는 HEX입니다 (0x{FLASH_ORIGIN + clash[0] * spec['page']:08X}부터).")
    return {"start": f"0x{lo:08X}", "end": f"0x{hi:08X}", "used": len(image), "pages": len(pages), "page": spec["page"]}


# ---------------------------------------------------------------- 변경 이력
def _keep_text(v: Any) -> str:
    return "\n".join(f"{r['start']} ~ {r['end']} {r['label']}".strip() for r in v or [])


BOARD = Entity("fw_flash_board", "보드 기록 등록", "file", "fw_flash_boards", (
    Field("rev", "기판 판본"), Field("keep", "보존 영역", "long", read=_keep_text)), title="board", need="view_artifacts")
HEX = Entity("fw_hex", "기록용 HEX", "file", "fw_hex", (
    Field("rev", "기판 판본"), Field("status", "승인", "choice", {"draft": "승인 전", "approved": "승인함", "withdrawn": "승인 거둠"}, first="draft"),
    Field("note", "확인한 내용", "long")), title="name", need="view_artifacts", made="올림")
JOB = Entity("fw_flash_job", "보드 기록", "file", "fw_flash_jobs", (
    Field("state", "상태", "choice", STATES, first="waiting"), Field("hostname", "기록 PC"),
    Field("behavior", "실물 동작", "choice", {"": "미확인", "confirmed": "확인함", "failed": "다르게 동작"}),
    Field("behavior_note", "동작 확인 내용", "long"), Field("closed_note", "닫은 이유", "long")),
    title=lambda r: f"{r['board']} {r['rev']}", need="view_artifacts", made="요청")


class Refused(Exception):
    """기록할 수 없는 이유. 화면과 PC 에 그대로 보인다."""


class FlashStore:
    def __init__(self, db: Path):
        self._db = db
        with closing(connect(db)) as conn, conn:
            conn.executescript(DDL)
            conn.execute("INSERT OR IGNORE INTO fw_flash_config(id) VALUES (1)")

    # 읽기
    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(connect(self._db)) as conn:
            conn.row_factory = _row
            return conn.execute(sql, args).fetchall()

    def _one(self, sql: str, args: tuple[Any, ...] = ()) -> Optional[dict[str, Any]]:
        return next(iter(self._all(sql, args)), None)

    def config(self) -> dict[str, Any]:
        r = self._one("SELECT enabled, set_by, set_at FROM fw_flash_config WHERE id=1") or {}
        return {**r, "enabled": bool(r.get("enabled"))}

    def board(self, pid: str, board: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM fw_flash_boards WHERE project_id=? AND board=?", (pid, board))
        return {**r, "keep": json.loads(r["keep_json"])} if r else None

    def hexes(self, pid: str) -> list[dict[str, Any]]:
        rows = self._all("SELECT id, board, rev, mcu_part, name, sha256, bytes, info_json, status, note, uploaded_by, uploaded_at, decided_by, "
                         "decided_at FROM fw_hex WHERE project_id=? ORDER BY uploaded_at DESC, rowid DESC", (pid,))
        return [{**{k: v for k, v in r.items() if k != "info_json"}, "info": json.loads(r["info_json"])} for r in rows]

    def hex_row(self, hid: str, pid: str = "") -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM fw_hex WHERE id=? AND (?='' OR project_id=?)", (hid, pid, pid))

    def job(self, jid: str, pid: str = "") -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM fw_flash_jobs WHERE id=? AND (?='' OR project_id=?)", (jid, pid, pid))

    def jobs(self, pid: str, limit: int = 30) -> list[dict[str, Any]]:
        return self._all("SELECT * FROM fw_flash_jobs WHERE project_id=? ORDER BY created DESC, rowid DESC LIMIT ?", (pid, limit))

    def jobs_by(self, email: str, since: str, until: str, project_ids: Iterable[str]) -> list[dict[str, Any]]:
        """Engine 4.18.0 주간보고 근거: 본인이 요청한 기록이 끝난 일과 본인이 확인한 실물 동작(기간 · 과제 한정)."""
        pids = sorted(set(project_ids))
        if not email or not pids:
            return []
        marks = ",".join("?" * len(pids))
        em = email.strip().lower()
        rows = self._all(f"SELECT * FROM fw_flash_jobs WHERE project_id IN ({marks}) AND ((lower(requested_by)=? AND finished_at>=? AND finished_at<=?) "
                         "OR (lower(behavior_by)=? AND behavior_at>=? AND behavior_at<=?)) ORDER BY created, rowid",
                         (*pids, em, since, until, em, since, until))
        hexes = {r["id"]: r for r in self._all(f"SELECT id, name FROM fw_hex WHERE project_id IN ({marks})", tuple(pids))}
        return [{**r, "hex_name": (hexes.get(r["hex_id"]) or {}).get("name", "")} for r in rows]

    def pcs(self) -> dict[str, dict[str, Any]]:
        return {r["device"]: r for r in self._all("SELECT * FROM fw_flash_pcs")}

    def ready_for(self, device: str) -> bool:
        return bool(self._one("SELECT 1 AS x FROM fw_flash_config c, fw_flash_pcs p, fw_flash_jobs j WHERE c.enabled=1 AND p.device=? "
                              "AND j.device=p.device AND j.state='waiting'", (device,)))

    # 쓰기
    def _tx(self) -> Any:
        conn = connect(self._db)
        conn.row_factory = _row
        return closing(conn)

    @retry_locked
    def switch(self, on: bool, who: str) -> dict[str, Any]:
        with self._tx() as conn, db_transaction(conn):
            conn.execute("UPDATE fw_flash_config SET enabled=?, set_by=?, set_at=? WHERE id=1", (int(on), who, _now()))
        return self.config()

    @retry_locked
    def allow_pc(self, device: str, on: bool, who: str) -> dict[str, Any]:
        with self._tx() as conn, db_transaction(conn):
            d = conn.execute("SELECT id, email, hostname FROM connect_devices WHERE id=?", (device,)).fetchone()
            if not d:
                raise KeyError(device)
            if on:
                conn.execute("INSERT OR REPLACE INTO fw_flash_pcs VALUES (?,?,?,?,?)", (device, d["email"], d["hostname"], who, _now()))
            else:
                conn.execute("DELETE FROM fw_flash_pcs WHERE device=?", (device,))
        return d

    @retry_locked
    def set_board(self, pid: str, board: str, rev: str, keep: list[dict[str, Any]], who: str) -> dict[str, Any]:
        cur = self.board(pid, board)
        with self._tx() as conn, db_transaction(conn):
            conn.execute("INSERT OR REPLACE INTO fw_flash_boards VALUES (?,?,?,?,?,?)",
                         (pid, board, rev, json.dumps(keep, ensure_ascii=False), who, _now()))
            BOARD.write(conn, f"{pid}/{board}", cur, {"project_id": pid, "board": board, "rev": rev, "keep": keep})
        return self.board(pid, board) or {}

    @retry_locked
    def add_hex(self, pid: str, board: dict[str, Any], part: str, name: str, data: bytes, who: str) -> dict[str, Any]:
        info = inspect_hex(data, part, board["keep"])
        sha, hid = _sha(data), "fwh_" + uuid.uuid4().hex[:16]
        with self._tx() as conn, db_transaction(conn):
            old = conn.execute("SELECT id FROM fw_hex WHERE project_id=? AND board=? AND rev=? AND sha256=?",
                               (pid, board["board"], board["rev"], sha)).fetchone()
            if old:
                return {"id": old["id"], "duplicate": True}
            conn.execute("INSERT INTO fw_hex(id, project_id, board, rev, mcu_part, name, sha256, bytes, info_json, uploaded_by, uploaded_at, data) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (hid, pid, board["board"], board["rev"], part, name[:120], sha, len(data),
                                                              json.dumps(info), who, _now(), data))
            HEX.write(conn, hid, None, HEX.row(conn, hid))
        return {"id": hid, "duplicate": False}

    @retry_locked
    def decide_hex(self, pid: str, hid: str, approve: bool, note: str, who: str) -> None:
        with self._tx() as conn, db_transaction(conn):
            before = HEX.row(conn, hid)
            if not before or before["project_id"] != pid:
                raise KeyError(hid)
            conn.execute("UPDATE fw_hex SET status=?, note=?, decided_by=?, decided_at=? WHERE id=?",
                         ("approved" if approve else "withdrawn", note[:500], who, _now(), hid))
            HEX.write(conn, hid, before, HEX.row(conn, hid))

    @staticmethod
    def _sweep(conn: Any) -> None:
        """받아 가지 않은 요청은 닫고, 기록 중에 소식이 끊긴 작업은 「결과 확인 필요」로 바꾼다. 어느 쪽도 다시 보내지 않는다."""
        now = time.time()
        conn.execute("UPDATE fw_flash_jobs SET state='not_written', reason='expired', finished_at=? WHERE state='waiting' AND created<?",
                     (_now(), now - WAIT_S))
        conn.execute("UPDATE fw_flash_jobs SET state='unknown' WHERE state='writing' AND began<?", (now - SILENT_S,))

    @retry_locked
    def sweep(self) -> None:
        with self._tx() as conn, db_transaction(conn):
            self._sweep(conn)

    @retry_locked
    def request(self, pid: str, *, device: dict[str, Any], who: str, hex_id: str = "", base_job: str = "",
                basis: Optional[dict[str, Any]] = None) -> tuple[dict[str, Any], bool]:
        """기록 요청 하나. 같은 PC 에 같은 요청이 열려 있으면 그것을 돌려준다(새로 만들었는지 함께)."""
        with self._tx() as conn, db_transaction(conn):
            self._sweep(conn)
            if not conn.execute("SELECT enabled FROM fw_flash_config WHERE id=1").fetchone()["enabled"]:
                raise Refused("보드 기록 기능이 꺼져 있습니다. HEX를 내려받아 기존 방식으로 기록할 수 있습니다.")
            if not conn.execute("SELECT 1 FROM fw_flash_pcs WHERE device=? AND email=?", (device["id"], device["email"])).fetchone():
                raise Refused("기록을 허용하지 않은 PC입니다.")
            busy = conn.execute(f"SELECT * FROM fw_flash_jobs WHERE device=? AND state IN {OPEN}", (device["id"],)).fetchone()
            if busy:
                if busy["state"] in UNRESOLVED:
                    raise Refused("이 PC의 앞선 기록 결과를 먼저 확인해 주세요. 결과를 모르는 동안에는 새로 기록하지 않습니다.")
                if (busy["project_id"], busy["hex_id"], busy["base_job"]) == (pid, hex_id, base_job):
                    return busy, False
                raise Refused("이 PC에 먼저 보낸 요청이 있습니다. 그 요청을 끝내거나 취소해 주세요.")
            if base_job:
                old = conn.execute("SELECT * FROM fw_flash_jobs WHERE id=? AND project_id=?", (base_job, pid)).fetchone()
                if not old or old["state"] not in ("verified", "verify_failed") or not json.loads(old["write_json"]).get("backup_sha256"):
                    raise Refused("되돌릴 백업이 있는 기록이 아닙니다.")
                if old["device"] != device["id"]:
                    raise Refused("백업은 기록했던 PC에만 있습니다. 그 PC로 요청해 주세요.")
                src = old
            else:
                src = conn.execute("SELECT * FROM fw_hex WHERE id=? AND project_id=?", (hex_id, pid)).fetchone()
                if not src or src["status"] != "approved":
                    raise Refused("승인한 HEX만 기록할 수 있습니다.")
                reg = conn.execute("SELECT rev FROM fw_flash_boards WHERE project_id=? AND board=?", (pid, src["board"])).fetchone()
                if not reg or reg["rev"] != src["rev"]:
                    raise Refused("HEX를 승인한 뒤 기판 판본이 바뀌었습니다. 지금 판본으로 다시 승인해 주세요.")
                if text := off_basis(basis, src["rev"]):
                    raise Refused(text)
            jid = uuid.uuid4().hex
            conn.execute("INSERT INTO fw_flash_jobs(id, project_id, board, rev, mcu_part, kind, hex_id, base_job, device, email, hostname, state, "
                         "uid, requested_by, requested_at, created, basis) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (jid, pid, src["board"], src["rev"], src["mcu_part"], "restore" if base_job else "write", hex_id, base_job,
                          device["id"], device["email"], device["hostname"], WAITING, src["uid"] if base_job else "", who, _now(), time.time(), basis_name(basis, src["rev"])))
            JOB.write(conn, jid, None, JOB.row(conn, jid))
            return JOB.row(conn, jid) or {}, True

    def _set(self, conn: Any, jid: str, **values: Any) -> dict[str, Any]:
        before = JOB.row(conn, jid)
        conn.execute(f"UPDATE fw_flash_jobs SET {', '.join(k + '=?' for k in values)} WHERE id=?", (*values.values(), jid))
        after = JOB.row(conn, jid) or {}
        JOB.write(conn, jid, before, after)
        return after

    @retry_locked
    def stop(self, jid: str, reason: str) -> dict[str, Any]:
        """기록 전에 멈춘다. 이미 허가가 나간 작업은 여기서 닫지 못한다."""
        with self._tx() as conn, db_transaction(conn):
            j = JOB.row(conn, jid)
            if not j:
                raise KeyError(jid)
            if j["state"] == "not_written":
                return j
            if j["state"] != WAITING:
                raise Refused("이미 기록을 시작한 작업은 취소할 수 없습니다.")
            return self._set(conn, jid, state="not_written", reason=reason if reason in REASONS else "other", finished_at=_now())

    @retry_locked
    def begin(self, jid: str, ask: "Begin", device: str, basis: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """한 번뿐인 기록 허가. 답이 사라져 같은 번호로 다시 물으면 같은 답을 준다. 거절하면 이유를 남기고 닫는다. basis 는 지금의 과제 기준이다."""
        with self._tx() as conn, db_transaction(conn):
            j = JOB.row(conn, jid)
            if not j or j["device"] != device:
                raise KeyError(jid)
            if j["state"] == WRITING and j["attempt"] == ask.attempt:
                return j
            if j["state"] != WAITING:
                raise Refused("이 요청은 이미 처리됐습니다. 다시 기록하지 않습니다.")
            why, text = self._block(conn, j, ask, basis)
            if why:
                self._set(conn, jid, state="not_written", reason=why, finished_at=_now(), uid=ask.uid)
            else:
                conn.execute("INSERT OR IGNORE INTO fw_flash_units VALUES (?,?,?,?,?,?)", (ask.uid, j["project_id"], j["board"], j["rev"], jid, _now()))
                return self._set(conn, jid, state=WRITING, attempt=ask.attempt, uid=ask.uid, began=time.time(), write_json=ask.model_dump_json())
        raise Refused(text)

    def _block(self, conn: Any, j: dict[str, Any], ask: "Begin", basis: Optional[dict[str, Any]] = None) -> tuple[str, str]:
        if not conn.execute("SELECT enabled FROM fw_flash_config WHERE id=1").fetchone()["enabled"]:
            return "refused", "보드 기록 기능이 꺼졌습니다."
        if not conn.execute("SELECT 1 FROM fw_flash_pcs WHERE device=?", (j["device"],)).fetchone():
            return "refused", "이 PC의 기록 허용이 해제됐습니다."
        if not same_label(ask.label, j["rev"]):
            return "label", f"등록한 기판 판본은 {j['rev']}입니다. 적은 판본과 다릅니다."
        reg = conn.execute("SELECT rev, keep_json FROM fw_flash_boards WHERE project_id=? AND board=?", (j["project_id"], j["board"])).fetchone()
        if not reg or reg["rev"] != j["rev"]:
            return "refused", "요청한 뒤 기판 판본이 바뀌었습니다."
        unit = conn.execute("SELECT * FROM fw_flash_units WHERE uid=?", (ask.uid,)).fetchone()
        if unit and unit["project_id"] == j["project_id"] and (unit["board"] != j["board"] or not same_label(unit["rev"], j["rev"])):
            return "unit", f"이 기판은 전에 {unit['board']} {unit['rev']}(으)로 기록했습니다. 팀장이 확인한 뒤 다시 요청해 주세요."
        if conn.execute(f"SELECT 1 FROM fw_flash_jobs WHERE uid=? AND id<>? AND state IN {UNRESOLVED}", (ask.uid, j["id"])).fetchone():
            return "refused", "이 보드의 앞선 기록 결과를 먼저 확인해 주세요."
        spec = PARTS[j["mcu_part"]]
        if any(p >= spec["flash"] // spec["page"] for p in ask.pages):
            return "protected", "Flash 범위 밖을 기록하려고 합니다."
        if j["kind"] == "restore":
            old = conn.execute("SELECT uid, write_json FROM fw_flash_jobs WHERE id=?", (j["base_job"],)).fetchone()
            if not old or old["uid"] != ask.uid or json.loads(old["write_json"]).get("backup_sha256") != ask.desired_sha256:
                return "identity", "백업을 만든 보드가 아니거나 백업 파일이 다릅니다."
            return "", ""
        if text := off_basis(basis, j["rev"]):  # 요청은 하루까지 기다린다. 그사이 다른 판본만 승인됐으면 쓰지 않는다
            return "refused", text
        h = conn.execute("SELECT * FROM fw_hex WHERE id=?", (j["hex_id"],)).fetchone()
        if not h or h["status"] != "approved":
            return "refused", "HEX 승인이 거둬졌습니다."
        if h["sha256"] != ask.hex_sha256:
            return "file", "승인한 HEX와 다른 파일입니다."
        if set(ask.pages) - set(pages_of(parse_hex(h["data"]), spec["page"])) or set(ask.pages) & keep_pages(json.loads(reg["keep_json"]), spec["page"]):
            return "protected", "HEX 밖이나 보존 영역까지 지우게 됩니다."
        return "", ""

    @retry_locked
    def finish(self, jid: str, got: "Result", email: str) -> dict[str, Any]:
        """PC 가 보낸 결과. 같은 결과가 여러 번 와도 한 번만 바뀐다. 읽은 값이 목표와 같을 때만 검증 통과다."""
        with self._tx() as conn, db_transaction(conn):
            j = JOB.row(conn, jid)
            if not j or j["email"] != email or not j["attempt"] or j["attempt"] != got.attempt:
                raise KeyError(jid)
            if j["state"] not in UNRESOLVED:
                return j
            want = json.loads(j["write_json"])
            state = got.outcome
            if state == "verified" and got.readback_sha256 != want["desired_sha256"]:
                state = "verify_failed" if got.readback_sha256 else "unknown"
            if state == "unknown":
                return self._set(conn, jid, state="unknown") if j["state"] != "unknown" else j
            want["result"] = {**got.model_dump(exclude={"attempt"}), "at": _now()}
            return self._set(conn, jid, state=state, reason=got.reason if state == "not_written" and got.reason in REASONS else "",
                             finished_at=_now(), write_json=json.dumps(want, ensure_ascii=False))

    @retry_locked
    def confirm(self, jid: str, pid: str, ok: bool, note: str, who: str) -> dict[str, Any]:
        with self._tx() as conn, db_transaction(conn):
            j = JOB.row(conn, jid)
            if not j or j["project_id"] != pid:
                raise KeyError(jid)
            if j["state"] != "verified":
                raise Refused("기록 검증을 통과한 보드만 동작을 확인할 수 있습니다.")
            return self._set(conn, jid, behavior="confirmed" if ok else "failed", behavior_note=note[:1000], behavior_by=who, behavior_at=_now())

    @retry_locked
    def forget_unit(self, jid: str, pid: str) -> None:
        """기판을 잘못 묶었을 때 팀장이 푼다. 다음 기록에서 그때의 판본으로 다시 묶인다."""
        with self._tx() as conn, db_transaction(conn):
            j = JOB.row(conn, jid)
            if not j or j["project_id"] != pid or j["reason"] != "unit":
                raise KeyError(jid)
            conn.execute("DELETE FROM fw_flash_units WHERE uid=? AND project_id=?", (j["uid"], pid))

    @retry_locked
    def close(self, jid: str, pid: str, note: str, who: str) -> dict[str, Any]:
        """보드를 다시 읽을 수 없을 때만. 성공이나 실패로 바꾸지 않는다."""
        with self._tx() as conn, db_transaction(conn):
            self._sweep(conn)
            j = JOB.row(conn, jid)
            if not j or j["project_id"] != pid:
                raise KeyError(jid)
            if j["state"] != "unknown":
                raise Refused("결과를 모르는 기록만 닫을 수 있습니다.")
            return self._set(conn, jid, state="closed", closed_by=who, closed_note=note[:500], finished_at=_now())


# ---------------------------------------------------------------- PC 와 주고받는 값
class Begin(BaseModel):
    attempt: str = Arg(pattern=r"^[0-9a-f]{32}$")
    label: str = Arg(min_length=1, max_length=40)
    uid: str = Arg(pattern=r"^[0-9A-F]{24}$")
    hex_sha256: str = Arg(default="", pattern=r"^([0-9a-f]{64})?$")
    before_sha256: str = Arg(pattern=SHA)
    desired_sha256: str = Arg(pattern=SHA)
    backup_sha256: str = Arg(pattern=SHA)
    pages: list[int] = Arg(min_length=1, max_length=256)
    engine_sha256: str = Arg(pattern=SHA)
    connect: str = Arg(default="", max_length=32)


class Result(BaseModel):
    attempt: str = Arg(pattern=r"^[0-9a-f]{32}$")
    outcome: str = Arg(pattern=r"^(verified|verify_failed|not_written|unknown)$")
    source: str = Arg(default="write", pattern=r"^(write|readback)$")
    reason: str = Arg(default="", max_length=20)
    readback_sha256: str = Arg(default="", pattern=r"^([0-9a-f]{64})?$")


class Stop(BaseModel):
    reason: str = Arg(default="declined", max_length=20)


def proofs(job: dict[str, Any]) -> dict[str, str]:
    """서로 대신하지 않는 네 값. 앞의 값이 맞다고 뒤의 값을 채우지 않는다."""
    s = job["state"]
    return {"file": "ok", "allowed": "ok" if job["attempt"] else "stopped" if s == "not_written" else "waiting",
            "verified": {"verified": "ok", "verify_failed": "failed", "unknown": "unknown", "closed": "unknown", "writing": "running"}.get(s, "none"),
            "behavior": {"confirmed": "ok", "failed": "failed"}.get(job["behavior"], "none")}


def _job_out(j: dict[str, Any], hexes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    w = json.loads(j["write_json"])
    h = hexes.get(j["hex_id"]) or {}
    return {**{k: j[k] for k in ("id", "board", "rev", "mcu_part", "kind", "hex_id", "base_job", "device", "hostname", "state", "requested_by",
                                 "requested_at", "finished_at", "basis", "behavior", "behavior_note", "behavior_by", "behavior_at", "closed_by", "closed_note")},
            "state_label": STATES[j["state"]], "reason": REASONS.get(j["reason"], ""), "unit_locked": j["reason"] == "unit", "proofs": proofs(j), "uid_tail": j["uid"][-8:],
            "hex_name": h.get("name", ""), "hex_sha256": h.get("sha256", ""), "pages": len(w.get("pages") or []),
            "backup_sha256": w.get("backup_sha256", ""), "readback_sha256": (w.get("result") or {}).get("readback_sha256", ""),
            "checked_by": (w.get("result") or {}).get("source", "")}


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split(".")) if re.fullmatch(r"\d+\.\d+\.\d+", text or "") else (0,)


# ---------------------------------------------------------------- API
def install(app: Any, engine: Any, *, fw_store: Any, ensure_visible: Callable[..., Any], who: Callable[..., str], audit: Callable[..., None],
            can_read: Callable[[str, str], bool], identify: Callable[..., Any], offline_after: int, toolchains: Any) -> FlashStore:
    db = engine.settings.db_path
    store = FlashStore(db)
    app.state.fw_flash = store
    base = "/api/projects/{project_id}/fw/flash"
    pc = "/api/worker/connect/flash"

    def view(request: Request, pid: str) -> Any:
        ctx = ensure_visible(request, pid)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "보드 기록을 볼 권한이 없습니다.")
        return ctx

    def lead(request: Request, pid: str) -> Any:
        ctx = view(request, pid)
        if not ctx.can("approve_gates"):
            raise HTTPException(403, "보드 등록과 HEX 승인은 팀장이 합니다.")
        return ctx

    def admin(request: Request) -> None:
        ctx = ensure_visible(request, "")
        if not ctx.can("manage_users_permissions"):
            raise HTTPException(403, "기록 기능과 기록 PC는 관리자가 정합니다.")

    def changed(pid: str) -> None:
        engine.events.broadcast({"type": "project", "project_id": pid, "message": "보드 기록 갱신"})

    def attempt(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except KeyError as exc:
            raise HTTPException(404, "기록을 찾을 수 없습니다.") from exc
        except Refused as exc:
            raise HTTPException(409, str(exc)) from exc

    def devices() -> list[dict[str, Any]]:
        with closing(connect(db)) as conn:
            conn.row_factory = _row
            return conn.execute("SELECT id, email, hostname, version, seen FROM connect_devices WHERE expires>? ORDER BY seen DESC",
                                (int(time.time()),)).fetchall()

    @app.get(base)
    def flash_home(project_id: str, request: Request) -> dict[str, Any]:
        ctx = view(request, project_id)
        store.sweep()
        allowed, manage = store.pcs(), ctx.can("manage_users_permissions")
        hexes = store.hexes(project_id)
        now = time.time()
        pcs = [{"id": d["id"], "hostname": d["hostname"], "owner": d["email"], "online": now - d["seen"] < offline_after,
                "allowed": d["id"] in allowed, "ready": _version(d["version"]) >= MIN_CONNECT}
               for d in devices() if d["id"] in allowed or manage]
        return {**store.config(), "engine": flash_engine.ready(toolchains), "can": {"approve": ctx.can("approve_gates"), "manage": manage}, "supported": sorted(PARTS),
                "boards": [{**b, "basis": (basis_of(engine, project_id, b["board"]) or {}).get("rev", "")}
                           for b in (store.board(project_id, x["board"]) for x in fw_store.boards(project_id)) if b],
                "hexes": hexes, "jobs": [_job_out(j, {h["id"]: h for h in hexes}) for j in store.jobs(project_id)], "pcs": pcs}

    @app.put("/api/admin/fw-flash")
    def flash_switch(body: dict[str, Any], request: Request) -> dict[str, Any]:
        admin(request)
        out = store.switch(bool(body.get("enabled")), who(request))
        audit(request, "보드 기록 기능 " + ("켬" if out["enabled"] else "끔"), "", "")
        engine.changes.record(area="team", entity="fw_flash", label="보드 기록 기능", title="보드 기록 기능", action="update",
                              verb="켬" if out["enabled"] else "끔")
        return out

    @app.put("/api/admin/fw-flash/pcs/{device_id}")
    def flash_pc(device_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        admin(request)
        on = bool(body.get("allowed"))
        d = attempt(lambda: store.allow_pc(device_id, on, who(request)))
        audit(request, "보드 기록 PC " + ("허용" if on else "해제"), "", d["hostname"])
        engine.changes.record(area="team", entity="fw_flash_pc", label="보드 기록 PC", title=d["hostname"], action="update",
                              verb="허용" if on else "해제")
        return {"ok": True}

    @app.put(base + "/boards")
    def flash_board(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        lead(request, project_id)
        b = fw_store.board(project_id, str(body.get("board") or ""))
        if not b:
            raise HTTPException(404, "펌웨어 빌드 화면에서 보드와 MCU를 먼저 등록해 주세요.")
        if b["mcu_part"] not in PARTS:
            raise HTTPException(400, f"{b['mcu_part']}은 아직 기록을 지원하지 않습니다. 지원 형번: {', '.join(sorted(PARTS))}")
        rev = str(body.get("rev") or "").strip()[:40]
        if not same_label(rev, rev):
            raise HTTPException(400, "기판에 적힌 판본을 그대로 적어 주세요. 기록할 때 PC에서 같은 표기를 확인합니다.")
        if text := off_basis(basis_of(engine, project_id, b["board"]), rev):
            raise HTTPException(409, text)
        try:
            out = store.set_board(project_id, b["board"], rev, clean_keep(body.get("keep") or [], b["mcu_part"]), who(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "보드 기록 등록", project_id, f"{out['board']} {out['rev']}")
        changed(project_id)
        return out

    @app.post(base + "/hex")
    async def flash_hex(project_id: str, request: Request, file: UploadFile = File(...), board: str = Form("")) -> dict[str, Any]:
        view(request, project_id)
        reg, b = store.board(project_id, board), fw_store.board(project_id, board)
        if not reg or not b or b["mcu_part"] not in PARTS:
            raise HTTPException(400, "기판 판본을 먼저 등록해 주세요.")
        data = await file.read(MAX_HEX_BYTES + 1)
        name = Path((file.filename or "firmware.hex").replace("\\", "/")).name
        try:
            out = store.add_hex(project_id, reg, b["mcu_part"], name, data, who(request))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not out["duplicate"]:
            audit(request, "기록용 HEX 올림", project_id, f"{board} {name}")
            changed(project_id)
        return out

    @app.post(base + "/hex/{hex_id}/decision")
    def flash_hex_decide(project_id: str, hex_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        lead(request, project_id)
        ok = bool(body.get("approve"))
        attempt(lambda: store.decide_hex(project_id, hex_id, ok, str(body.get("note") or "").strip(), who(request)))
        audit(request, "기록용 HEX " + ("승인" if ok else "승인 거둠"), project_id, hex_id)
        changed(project_id)
        return {"ok": True}

    @app.get(base + "/hex/{hex_id}/file")
    def flash_hex_file(project_id: str, hex_id: str, request: Request) -> Response:
        view(request, project_id)
        h = store.hex_row(hex_id, project_id)
        if not h:
            raise HTTPException(404, "HEX를 찾을 수 없습니다.")
        from urllib.parse import quote
        return Response(h["data"], media_type="application/octet-stream",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(h['name'])}", "X-Content-Type-Options": "nosniff"})

    @app.post(base + "/jobs")
    def flash_request(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        view(request, project_id)
        d = next((d for d in devices() if d["id"] == str(body.get("device_id") or "")), None)
        if not d:
            raise HTTPException(404, "등록된 PC를 찾을 수 없습니다.")
        if _version(d["version"]) < MIN_CONNECT:
            raise HTTPException(409, "이 PC의 Connect를 먼저 업데이트해 주세요 (0.16.0 이상).")
        if not can_read(d["email"], project_id):
            raise HTTPException(403, "이 PC의 사용자는 이 과제를 볼 수 없습니다.")
        hex_id, back = str(body.get("hex_id") or ""), str(body.get("restore_of") or "")
        src = store.job(back, project_id) if back else store.hex_row(hex_id, project_id)
        basis = basis_of(engine, project_id, src["board"]) if src else None
        job, new = attempt(lambda: store.request(project_id, device=d, who=who(request), hex_id=hex_id, base_job=back, basis=basis))
        if new:
            audit(request, "보드 기록 요청", project_id, f"{job['board']} {job['rev']} · {job['hostname']}")
            changed(project_id)
        return {"id": job["id"], "reused": not new}

    @app.post(base + "/jobs/{job_id}/cancel")
    def flash_cancel(project_id: str, job_id: str, request: Request) -> dict[str, Any]:
        view(request, project_id)
        if not store.job(job_id, project_id):
            raise HTTPException(404, "기록을 찾을 수 없습니다.")
        attempt(lambda: store.stop(job_id, "cancelled"))
        changed(project_id)
        return {"ok": True}

    @app.post(base + "/jobs/{job_id}/behavior")
    def flash_behavior(project_id: str, job_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        view(request, project_id)
        note = str(body.get("note") or "").strip()
        if not note:
            raise HTTPException(400, "무엇을 눌러 어떻게 동작했는지 한 줄로 적어 주세요.")
        attempt(lambda: store.confirm(job_id, project_id, bool(body.get("ok")), note, who(request)))
        audit(request, "보드 동작 확인", project_id, job_id)
        changed(project_id)
        return {"ok": True}

    @app.post(base + "/jobs/{job_id}/close")
    def flash_close(project_id: str, job_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        lead(request, project_id)
        note = str(body.get("note") or "").strip()
        if not note:
            raise HTTPException(400, "보드를 다시 읽을 수 없는 이유를 적어 주세요.")
        attempt(lambda: store.close(job_id, project_id, note, who(request)))
        audit(request, "보드 기록 미확인으로 닫음", project_id, job_id)
        changed(project_id)
        return {"ok": True}

    @app.post(base + "/jobs/{job_id}/release")
    def flash_release(project_id: str, job_id: str, request: Request) -> dict[str, Any]:
        lead(request, project_id)
        attempt(lambda: store.forget_unit(job_id, project_id))
        audit(request, "기판 판본 연결 해제", project_id, job_id)
        engine.changes.record(entity="fw_flash_job", label="보드 기록", project_id=project_id, entity_id=job_id, title="기판과 판본의 연결",
                              action="update", verb="해제", need="view_artifacts")
        return {"ok": True}

    # ---- PC (기기 토큰)
    def device(request: Request) -> dict[str, Any]:
        with closing(connect(db)) as conn:
            r = identify(conn, request)
            return {"id": r["id"], "email": r["email"]}

    def own(jid: str, d: dict[str, Any]) -> dict[str, Any]:
        j = store.job(jid)
        if not j or j["device"] != d["id"]:
            raise HTTPException(404, "이 PC의 작업이 아닙니다.")
        if not can_read(d["email"], j["project_id"]):
            raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")
        return j

    @app.post(pc + "/engine")
    def flash_engine_file(request: Request) -> Response:
        """서버에 설치한 기록 엔진. 기록을 허용한 PC 에만 내준다."""
        d = device(request)
        if not store.config()["enabled"] or d["id"] not in store.pcs():
            raise HTTPException(403, "이 PC의 보드 기록이 허용되지 않았습니다. 관리자에게 허용을 요청해 주세요.")
        try:
            data = flash_engine.package(toolchains)
        except flash_engine.EngineMissing as exc:
            raise HTTPException(409, str(exc)) from exc
        return Response(data, media_type="application/octet-stream", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.post(pc + "/pending")
    def flash_pending(request: Request, response: Response) -> dict[str, Any]:
        d = device(request)
        response.headers["Cache-Control"] = "no-store"
        store.sweep()
        if not store.config()["enabled"] or d["id"] not in store.pcs():
            return {}
        j = store._one("SELECT * FROM fw_flash_jobs WHERE device=? AND state='waiting' ORDER BY created LIMIT 1", (d["id"],))
        if not j or not can_read(d["email"], j["project_id"]):
            return {}
        h = store.hex_row(j["hex_id"]) or {}
        reg = store.board(j["project_id"], j["board"]) or {"keep": []}
        return {"job": j["id"], "kind": j["kind"], "project": engine.bb.get_project(j["project_id"]).project_name, "board": j["board"], "rev": j["rev"],
                "part": j["mcu_part"], "requested_by": j["requested_by"], "name": h.get("name", ""), "sha256": h.get("sha256", ""),
                "note": h.get("note", ""), "base_job": j["base_job"], "uid": j["uid"],
                "keep": [{"start": int(r["start"], 16), "end": int(r["end"], 16)} for r in reg["keep"]]}

    @app.post(pc + "/{job_id}/file")
    def flash_file(job_id: str, request: Request) -> Response:
        j = own(job_id, device(request))
        h = store.hex_row(j["hex_id"])
        if j["state"] != WAITING or not h or h["status"] != "approved" or not store.config()["enabled"]:
            raise HTTPException(410, "지금은 받을 수 없는 요청입니다.")
        return Response(h["data"], media_type="application/octet-stream", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.post(pc + "/{job_id}/begin")
    def flash_begin(job_id: str, ask: Begin, request: Request) -> dict[str, Any]:
        d = device(request)
        j = own(job_id, d)
        try:
            attempt(lambda: store.begin(job_id, ask, d["id"], basis_of(engine, j["project_id"], j["board"])))
        finally:
            changed(j["project_id"])
        return {"ok": True, "expires_in": GRANT_S}

    @app.post(pc + "/{job_id}/stop")
    def flash_stop(job_id: str, body: Stop, request: Request) -> dict[str, Any]:
        j = own(job_id, device(request))
        attempt(lambda: store.stop(job_id, body.reason))
        changed(j["project_id"])
        return {"ok": True}

    @app.post(pc + "/{job_id}/result")
    def flash_result(job_id: str, got: Result, request: Request) -> dict[str, Any]:
        """기능을 끄거나 PC 허용을 해제한 뒤에도 이미 시작한 기록의 결과는 받는다."""
        d = device(request)
        j = attempt(lambda: store.finish(job_id, got, d["email"]))
        changed(j["project_id"])
        return {"ok": True, "state": j["state"]}

    return store
