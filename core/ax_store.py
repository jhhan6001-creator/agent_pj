"""v0.7 저장소: 과제 생명주기·트랙·개요서, 근거 매트릭스, 파이프라인 개선 제안, 모범 과제, Slack 이름 캐시.

같은 data/blackboard.db 를 쓴다 (테이블은 core/db_v07_migration.py · db_v08_migration.py 가 만든다).
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .blackboard import PROJECT
from .change_log import Entity, Field, Target, size_text, tracking
from .db_utils import connect as db_connect, retry_locked
from .db_v09_migration import migrate
from .tracks import DEFAULT_TRACK, normalize_track

LIFECYCLE_STAGES = ("IDEA", "ACTIVE", "ARCHIVED")
LEGACY_STAGES = {"INCUBATING": "IDEA"}  # v0.8: 탐색방(INCUBATING) → 아이디어방(IDEA)


def normalize_stage(stage: Optional[str]) -> str:
    s = (stage or "").strip().upper()
    return LEGACY_STAGES.get(s, s)
BUCKETS = ("RETRIEVAL", "RESEARCH", "PLANNING", "ENGINEERING")
GRADES = ("A", "B", "C")
SOURCE_TYPES = ("paper", "patent", "datasheet", "internal_rag", "web")

EVIDENCE_REVISION = Entity("evidence", "측정 자료 비교", "file", "evidence_revisions", (
    Field("status", "판단", "choice", {"pending": "확인 전", "correction": "정정 (새 값 사용)", "separate": "별도 측정 (둘 다 사용)"}),
    Field("prev_quant", "이전 값"), Field("new_quant", "새 값")), title="original_name", need="view_artifacts")
PROPOSAL = Entity("proposal", "엔진 개선 제안", "team", "improvement_proposals", (
    Field("symptom", "증상", "long"),
    Field("status", "상태", "choice", {"proposed": "검토 대기", "approved": "승인", "dismissed": "보류"}, first="proposed")),
    title="symptom", need="manage_rules")
GOLDEN_CASE = Entity("golden_case", "모범 과제", "team", "golden_cases", (
    Field("title", "제목"), Field("actual_duration_days", "실제 기간", read=lambda v: f"{v}일"),
    Field("key_lessons", "교훈", "long")), need="view_artifacts")
SHARED_FILE = Entity("shared_file", "공유 파일", "file", "slack_bridge_files", (Field("size", "크기", read=size_text),),
                     pk="file_id", title="name", made="올림")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AXStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        migrate(self.db_path)
        self.code_prefix = (os.getenv("PROJECT_CODE_PREFIX", "") or "EZT").strip().upper()
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        self._ensure_evidence_revision_schema()

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    def _one(self, sql: str, args: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    @retry_locked
    def _exec(self, sql: str, args: Any = (), change: Optional[Target] = None) -> int:
        """change: 변경 이력에 남길 행 (바꾸기 전 · 뒤 값을 같은 거래에 적는다)."""
        params = args if isinstance(args, dict) else tuple(args)
        with self._lock, self._conn, tracking(self._conn, change):
            return self._conn.execute(sql, params).rowcount

    @retry_locked
    def _many(self, sql: str, rows: list[Any]) -> None:
        with self._lock, self._conn:
            self._conn.executemany(sql, rows)

    # ================================================================ 과제 생명주기 · 트랙 · 개요서
    def project_meta(self, project_id: str) -> dict[str, Any]:
        row = self._one("SELECT lifecycle_stage, track_type, project_code, brief_json, main_channel_id, thread_ts, canvas_id FROM projects WHERE project_id = ?",
                        (project_id,))
        if not row:
            return {"lifecycle_stage": "", "track_type": DEFAULT_TRACK, "project_code": "", "brief": {}}
        try:
            brief = json.loads(row["brief_json"] or "{}")
        except ValueError:
            brief = {}
        return {"lifecycle_stage": normalize_stage(row["lifecycle_stage"]) or "ACTIVE", "track_type": normalize_track(row["track_type"]),
                "project_code": row["project_code"] or "", "brief": brief if isinstance(brief, dict) else {},
                **{k: row[k] for k in ("main_channel_id", "thread_ts", "canvas_id")}}

    def all_project_meta(self) -> dict[str, dict[str, Any]]:
        out = {}
        for r in self._rows("SELECT project_id, lifecycle_stage, track_type, project_code, brief_json, main_channel_id, thread_ts, canvas_id FROM projects"):
            try:
                brief = json.loads(r["brief_json"] or "{}")
            except ValueError:
                brief = {}
            out[r["project_id"]] = {"lifecycle_stage": normalize_stage(r["lifecycle_stage"]) or "ACTIVE",
                                    "track_type": normalize_track(r["track_type"]),
                                    "project_code": r["project_code"] or "",
                                    "has_brief": bool(brief), "brief_title": (brief or {}).get("title", ""),
                                    **{k: r[k] for k in ("main_channel_id", "thread_ts", "canvas_id")}}
        return out

    def set_canvas(self, project_id: str, canvas_id: str) -> None:
        self._exec("UPDATE projects SET canvas_id=? WHERE project_id=?", (canvas_id, project_id))

    def slack_message(self, channel: str, ts: str) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM slack_thread_messages WHERE channel=? AND ts=?", (channel, ts))

    def save_slack_message(self, channel: str, ts: str, thread_ts: str, user: str, text: str) -> bool:
        return bool(self._exec(
            "INSERT OR IGNORE INTO slack_thread_messages(channel, ts, thread_ts, user_id, text) VALUES (?, ?, ?, ?, ?)",
            (channel, ts, thread_ts, user, text[:12000]),
        ))

    def slack_messages(self, channel: str, thread_ts: str) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM slack_thread_messages WHERE channel=? AND thread_ts=? ORDER BY ts",
                          (channel, thread_ts))

    def claim_slack_reaction(self, channel: str, ts: str, reaction: str) -> bool:
        return bool(self._exec("INSERT OR IGNORE INTO slack_thread_reactions VALUES (?, ?, ?)", (channel, ts, reaction)))

    def release_slack_reaction(self, channel: str, ts: str, reaction: str) -> None:
        self._exec("DELETE FROM slack_thread_reactions WHERE channel=? AND ts=? AND reaction=?", (channel, ts, reaction))

    def bridge_file(self, file_id: str) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM slack_bridge_files WHERE file_id=?", (file_id,))

    def bridge_files(self, project_id: str = "") -> list[dict[str, Any]]:
        sql = ("SELECT f.*, p.main_channel_id FROM slack_bridge_files f "
               "JOIN projects p ON p.project_id=f.project_id")
        return self._rows(sql + (" WHERE f.project_id=?" if project_id else "") + " ORDER BY f.added_at, f.file_id",
                          (project_id,) if project_id else ())

    def save_bridge_file(self, file_id: str, project_id: str, path: Path, name: str, size: int) -> None:
        self._exec("INSERT OR IGNORE INTO slack_bridge_files VALUES (?, ?, ?, ?, ?, ?)",
                   (file_id, project_id, str(path), name, size, now_iso()), SHARED_FILE.at(file_id))

    def drop_upload(self, destination: str, digest: str, owner: str) -> dict[str, Any]:
        self._exec("INSERT OR IGNORE INTO slack_bridge_uploads(destination,digest,owner,created_at) VALUES (?,?,?,?)",
                   (destination, digest, owner, now_iso()))
        return self._one("SELECT * FROM slack_bridge_uploads WHERE destination=? AND digest=?", (destination, digest))

    def update_drop_upload(self, destination: str, digest: str, *, project_id: str, file_id: str,
                           summary_ts: str = "", indexed: bool = False) -> None:
        self._exec("UPDATE slack_bridge_uploads SET project_id=?, file_id=?, summary_ts=?, indexed=? "
                   "WHERE destination=? AND digest=?", (project_id, file_id, summary_ts, int(indexed), destination, digest))

    def is_drop_file(self, file_id: str) -> bool:
        return self._one("SELECT 1 FROM slack_bridge_uploads WHERE file_id=? LIMIT 1", (file_id,)) is not None

    def drop_count(self, email: str, since: str) -> int:
        row = self._one("SELECT COUNT(*) AS n FROM slack_bridge_uploads WHERE owner=? AND file_id<>'' AND created_at>=?",
                        (email, since))
        return int(row["n"])

    def lifecycle(self, project_id: str) -> str:
        return self.project_meta(project_id)["lifecycle_stage"]

    def set_lifecycle(self, project_id: str, stage: str) -> None:
        stage = normalize_stage(stage)
        if stage not in LIFECYCLE_STAGES:
            raise ValueError(f"lifecycle_stage 는 {LIFECYCLE_STAGES} 중 하나여야 합니다: {stage}")
        self._exec("UPDATE projects SET lifecycle_stage = ? WHERE project_id = ?", (stage, project_id),
                   PROJECT.at(project_id, verb="보관" if stage == "ARCHIVED" else ""))

    def set_track(self, project_id: str, track_type: str) -> str:
        track = normalize_track(track_type)
        self._exec("UPDATE projects SET track_type = ? WHERE project_id = ?", (track, project_id), PROJECT.at(project_id))
        return track

    def save_brief(self, project_id: str, brief: dict[str, Any], summary: str = "") -> None:
        """summary: 개요서를 이렇게 고치라고 사람이 적은 지시 (변경 이력에 함께 남긴다)."""
        self._exec("UPDATE projects SET brief_json = ? WHERE project_id = ?",
                   (json.dumps(brief, ensure_ascii=False), project_id), PROJECT.at(project_id, summary=summary))

    def next_project_code(self, year: Optional[int] = None) -> str:
        """v0.8: EZT-26-01 형식 (PROJECT_CODE_PREFIX, 기본 EZT). 같은 해 번호 중 가장 큰 번호 + 1.
        v0.7 에서 받은 EZ-2026-NN 코드는 그대로 두되, 같은 해 번호는 이어서 센다."""
        year = year or datetime.now().year
        prefix = f"{self.code_prefix}-{year % 100:02d}-"
        n = 0
        for r in self._rows("SELECT project_code FROM projects WHERE project_code != ''"):
            code = r["project_code"] or ""
            m = re.match(rf"{re.escape(prefix)}(\d+)$", code) or re.match(rf"EZ-{year}-(\d+)$", code)
            if m:
                n = max(n, int(m.group(1)))
        return f"{prefix}{n + 1:02d}"

    def promote(self, project_id: str, track_type: str, project_code: str = "") -> dict[str, Any]:
        """아이디어방 → 정식 과제. 이미 코드가 있으면 유지."""
        meta = self.project_meta(project_id)
        code = meta["project_code"] or project_code or self.next_project_code()
        track = normalize_track(track_type or meta["track_type"])
        self._exec("UPDATE projects SET lifecycle_stage = 'ACTIVE', track_type = ?, project_code = ? WHERE project_id = ?",
                   (track, code, project_id), PROJECT.at(project_id, verb="정식 과제 등록"))
        return {**self.project_meta(project_id), "project_id": project_id}

    # ================================================================ 근거 매트릭스
    def add_evidences(self, project_id: str, rows: list[dict[str, Any]], *, run_id: str = "",
                      artifact_id: str = "") -> list[dict[str, Any]]:
        out = []
        now = now_iso()
        for r in rows:
            grade = str(r.get("evidence_grade", "C")).upper()
            st = r.get("source_type", "web")
            out.append({
                "id": f"ev_{uuid.uuid4().hex[:12]}", "project_id": project_id,
                "rq_topic": str(r.get("rq_topic", ""))[:300], "claim_summary": str(r.get("claim_summary", ""))[:2000],
                "quantitative_data": str(r.get("quantitative_data", ""))[:500],
                "source_type": st if st in SOURCE_TYPES else "web", "source_ref": str(r.get("source_ref", ""))[:500],
                "evidence_grade": grade if grade in GRADES else "C",
                "verified_by_sub_verifier": 1 if r.get("verified_by_sub_verifier") else 0,
                "created_at": now, "run_id": run_id, "artifact_id": artifact_id,
                "sub_agent": str(r.get("sub_agent", "")), "source_title": str(r.get("source_title", ""))[:300],
                "verifier_note": str(r.get("verifier_note", ""))[:500]})
        if out:
            self._many(
                "INSERT INTO research_evidences(id, project_id, rq_topic, claim_summary, quantitative_data, source_type, "
                "source_ref, evidence_grade, verified_by_sub_verifier, created_at, run_id, artifact_id, sub_agent, "
                "source_title, verifier_note) VALUES (:id, :project_id, :rq_topic, :claim_summary, :quantitative_data, "
                ":source_type, :source_ref, :evidence_grade, :verified_by_sub_verifier, :created_at, :run_id, "
                ":artifact_id, :sub_agent, :source_title, :verifier_note)", out)
        return out

    def describe_input(self, project_id: str, source: str, meta: dict[str, Any]) -> None:
        values = [f"{k} {v['value']} · {v['cell']}" for k, v in meta["measurements"].items()]
        self._exec("UPDATE research_evidences SET quantitative_data=?, verifier_note=? "
                   "WHERE project_id=? AND source_ref=? AND sub_agent='team_input'",
                   (("; ".join(values) or meta["numbers"])[:500],
                    "미확정 · " + (meta["range"] or "원본 참조"), project_id, source))

    def list_evidences(self, *, project_id: str = "", grade: str = "", source_type: str = "", q: str = "",
                       verified_only: bool = False, project_ids: Optional[set[str]] = None,
                       limit: int = 500, dedupe: bool = True) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM research_evidences WHERE 1=1", []
        if project_id:
            sql += " AND project_id = ?"
            args.append(project_id)
        if grade:
            grades = [g for g in grade.upper().split(",") if g in GRADES]
            if grades:
                sql += f" AND evidence_grade IN ({','.join('?' * len(grades))})"
                args += grades
        if source_type:
            sql += " AND source_type = ?"
            args.append(source_type)
        if verified_only:
            sql += " AND verified_by_sub_verifier = 1"
        if q:
            sql += " AND (claim_summary LIKE ? OR rq_topic LIKE ? OR source_ref LIKE ? OR source_title LIKE ?)"
            args += [f"%{q}%"] * 4
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(max(1, min(limit, 5000)))
        rows = self._rows(sql, args)
        if project_ids is not None:
            rows = [r for r in rows if r["project_id"] in project_ids]
        if dedupe:
            # 같은 과제에서 리서치를 다시 돌리면 같은 주장·출처가 쌓인다 → 최신 1건만
            seen: set[tuple[str, str, str]] = set()
            uniq = []
            for r in rows:
                key = (r["project_id"], r["claim_summary"].strip(), r["source_ref"].strip())
                if key in seen:
                    continue
                seen.add(key)
                uniq.append(r)
            rows = uniq
        return rows

    # ================================================================ Platform 1.21: 근거 자료 식별 · 정정 · 인용
    def _ensure_evidence_revision_schema(self) -> None:
        """같은 이름의 자료를 내용·파일 ID로 구분하고, 정정/별도 측정 결정과 산출물 인용 연결을 기록한다."""
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS evidence_files (
                    evidence_id    TEXT PRIMARY KEY,
                    project_id     TEXT NOT NULL,
                    original_name  TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL DEFAULT '',
                    source_file_id TEXT NOT NULL DEFAULT '',
                    read_ranges    TEXT NOT NULL DEFAULT '',
                    created_at     TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evidence_files_name ON evidence_files(project_id, original_name);
                CREATE INDEX IF NOT EXISTS idx_evidence_files_sha ON evidence_files(project_id, content_sha256);
                CREATE TABLE IF NOT EXISTS evidence_revisions (
                    id               TEXT PRIMARY KEY,
                    project_id       TEXT NOT NULL,
                    prev_evidence_id TEXT NOT NULL,
                    new_evidence_id  TEXT NOT NULL,
                    original_name    TEXT NOT NULL DEFAULT '',
                    prev_quant       TEXT NOT NULL DEFAULT '',
                    new_quant        TEXT NOT NULL DEFAULT '',
                    status           TEXT NOT NULL DEFAULT 'pending',
                    decided_by       TEXT NOT NULL DEFAULT '',
                    decided_at       TEXT NOT NULL DEFAULT '',
                    created_at       TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evidence_revisions_project ON evidence_revisions(project_id, status);
                CREATE TABLE IF NOT EXISTS evidence_citations (
                    artifact_id TEXT NOT NULL,
                    evidence_id TEXT NOT NULL,
                    project_id  TEXT NOT NULL,
                    cited_at    TEXT NOT NULL,
                    PRIMARY KEY(artifact_id, evidence_id)
                );
                CREATE INDEX IF NOT EXISTS idx_evidence_citations_ev ON evidence_citations(evidence_id);
            """)

    def evidence_file_by_source_id(self, project_id: str, source_file_id: str) -> Optional[dict[str, Any]]:
        if not source_file_id:
            return None
        return self._one("SELECT * FROM evidence_files WHERE project_id=? AND source_file_id=? LIMIT 1",
                         (project_id, source_file_id))

    def evidence_file_by_sha(self, project_id: str, sha: str) -> Optional[dict[str, Any]]:
        if not sha:
            return None
        return self._one("SELECT * FROM evidence_files WHERE project_id=? AND content_sha256=? LIMIT 1", (project_id, sha))

    def latest_evidence_for_name(self, project_id: str, original_name: str) -> Optional[dict[str, Any]]:
        """같은 과제에서 같은 이름으로 들어온 가장 최근 근거. 1.21 이전 기록(slack://이름)도 찾는다."""
        row = self._one(
            "SELECT e.* FROM evidence_files f JOIN research_evidences e ON e.id=f.evidence_id "
            "WHERE f.project_id=? AND f.original_name=? ORDER BY f.created_at DESC LIMIT 1",
            (project_id, original_name))
        if row:
            return row
        return self._one("SELECT * FROM research_evidences WHERE project_id=? AND source_ref=? "
                         "ORDER BY created_at DESC LIMIT 1", (project_id, f"slack://{original_name}"))

    def record_evidence_file(self, evidence_id: str, project_id: str, *, original_name: str, sha: str,
                             source_file_id: str = "", read_ranges: str = "") -> None:
        self._exec("INSERT OR REPLACE INTO evidence_files(evidence_id, project_id, original_name, content_sha256, "
                   "source_file_id, read_ranges, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (evidence_id, project_id, original_name[:200], sha, source_file_id, read_ranges[:300], now_iso()))

    def add_evidence_revision(self, project_id: str, prev: dict[str, Any], new: dict[str, Any], *,
                              status: str = "pending", decided_by: str = "") -> dict[str, Any]:
        status = status if status in ("pending", "correction", "separate") else "pending"
        row = {"id": f"evr_{uuid.uuid4().hex[:10]}", "project_id": project_id, "prev_evidence_id": prev["id"],
               "new_evidence_id": new["id"], "original_name": (new.get("source_title") or "")[:200],
               "prev_quant": prev.get("quantitative_data", "") or "", "new_quant": new.get("quantitative_data", "") or "",
               "status": status, "decided_by": decided_by if status != "pending" else "",
               "decided_at": now_iso() if status != "pending" else "", "created_at": now_iso()}
        self._exec("INSERT INTO evidence_revisions(id, project_id, prev_evidence_id, new_evidence_id, original_name, "
                   "prev_quant, new_quant, status, decided_by, decided_at, created_at) VALUES (:id, :project_id, "
                   ":prev_evidence_id, :new_evidence_id, :original_name, :prev_quant, :new_quant, :status, "
                   ":decided_by, :decided_at, :created_at)", row, EVIDENCE_REVISION.at(row["id"]) if status != "pending" else None)
        return row

    def get_evidence_revision(self, revision_id: str) -> Optional[dict[str, Any]]:
        return self._one("SELECT * FROM evidence_revisions WHERE id=?", (revision_id,))

    def list_evidence_revisions(self, project_id: str = "", status: str = "") -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM evidence_revisions WHERE 1=1", []
        if project_id:
            sql += " AND project_id=?"
            args.append(project_id)
        if status:
            sql += " AND status=?"
            args.append(status)
        return self._rows(sql + " ORDER BY created_at DESC", args)

    def decide_evidence_revision(self, revision_id: str, decision: str, decided_by: str = "") -> Optional[dict[str, Any]]:
        """정정(correction)이면 이전 근거를 대체 표시하고, 별도 측정(separate)이면 두 근거를 모두 유효로 둔다.
        이전 근거와 과거 산출물은 지우지 않는다."""
        if decision not in ("correction", "separate"):
            raise ValueError("decision 은 correction 또는 separate 여야 합니다.")
        if not self.get_evidence_revision(revision_id):
            return None
        self._exec("UPDATE evidence_revisions SET status=?, decided_by=?, decided_at=? WHERE id=?",
                   (decision, decided_by[:120], now_iso(), revision_id), EVIDENCE_REVISION.at(revision_id, verb="판단"))
        return self.get_evidence_revision(revision_id)

    def evidence_revision_map(self, project_id: str = "") -> dict[str, dict[str, Any]]:
        """근거 ID → 정정 상태 (이전 근거는 superseded_by, 새 근거는 corrects 로 표시)."""
        out: dict[str, dict[str, Any]] = {}
        for r in self.list_evidence_revisions(project_id):
            if r["status"] == "correction":
                out.setdefault(r["prev_evidence_id"], {})["superseded_by"] = r["new_evidence_id"]
                out.setdefault(r["new_evidence_id"], {})["corrects"] = r["prev_evidence_id"]
            out.setdefault(r["new_evidence_id"], {}).setdefault("revision", r)
            out.setdefault(r["prev_evidence_id"], {}).setdefault("revision", r)
        return out

    def record_citations(self, project_id: str, artifact_id: str, evidence_ids: Iterable[str]) -> int:
        rows = [(artifact_id, eid, project_id, now_iso()) for eid in dict.fromkeys(evidence_ids) if eid]
        if rows:
            self._many("INSERT OR IGNORE INTO evidence_citations(artifact_id, evidence_id, project_id, cited_at) "
                       "VALUES (?, ?, ?, ?)", rows)
        return len(rows)

    def corrected_citations(self, since: str) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT r.*, c.artifact_id FROM evidence_revisions r JOIN evidence_citations c "
            "ON r.project_id=c.project_id AND r.prev_evidence_id=c.evidence_id "
            "WHERE r.status='correction' AND julianday(r.decided_at)>=julianday(?) "
            "AND julianday(c.cited_at)<=julianday(r.decided_at) ORDER BY r.decided_at DESC", (since,))

    def citations_for_artifact(self, artifact_id: str) -> list[str]:
        return [r["evidence_id"] for r in self._rows(
            "SELECT evidence_id FROM evidence_citations WHERE artifact_id=? ORDER BY cited_at", (artifact_id,))]

    def evidence_notices(self, project_id: str, artifact_id: str, created_at: str) -> list[dict[str, Any]]:
        """산출물 작성 이후의 자료 변화를 알린다.
        - 이 산출물이 인용한 근거가 정정으로 확정되면: 「측정값 변경 42°C → 39°C」
        - 인용 연결이 없는 새 Slack 자료는: 「작성 이후 새 자료」 (값 변경으로 단정하지 않는다)"""
        cited = set(self.citations_for_artifact(artifact_id))
        notices: list[dict[str, Any]] = []
        replaced: set[str] = set()
        for r in self.list_evidence_revisions(project_id, "correction"):
            if r["prev_evidence_id"] in cited:
                replaced.add(r["new_evidence_id"])
                notices.append({"kind": "value_changed", "revision_id": r["id"], "name": r["original_name"],
                                "before": r["prev_quant"], "after": r["new_quant"],
                                "text": f"측정값 변경 {r['prev_quant'] or '값 없음'} → {r['new_quant'] or '값 없음'}"
                                        f" ({r['original_name']})"})
        newer = [e for e in self._rows(
            "SELECT * FROM research_evidences WHERE project_id=? AND sub_agent='slack_shared' AND created_at > ? "
            "ORDER BY created_at", (project_id, created_at))
            if e["id"] not in cited and e["id"] not in replaced]
        if newer:
            notices.append({"kind": "new_after", "count": len(newer),
                            "names": [e.get("source_title") or e.get("source_ref") for e in newer][:8],
                            "text": f"작성 이후 새 자료 {len(newer)}건"})
        return notices

    def evidence_stats(self, days: int = 30) -> dict[str, Any]:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        rows = self._rows("SELECT evidence_grade, COUNT(*) AS n FROM research_evidences WHERE created_at >= ? "
                          "GROUP BY evidence_grade", (since,))
        by = {r["evidence_grade"]: r["n"] for r in rows}
        total = sum(by.values())
        return {"total": total, "A": by.get("A", 0), "B": by.get("B", 0), "C": by.get("C", 0),
                "ab_ratio": round((by.get("A", 0) + by.get("B", 0)) / total, 3) if total else None}

    # ================================================================ 파이프라인 개선 제안
    def add_proposal(self, *, bucket: str, symptom: str, action: dict[str, Any], project_id: str = "",
                     run_id: str = "", source: str = "") -> Optional[dict[str, Any]]:
        bucket = bucket.upper()
        if bucket not in BUCKETS or not symptom.strip():
            return None
        # 같은 증상이 대기 중이면 새로 만들지 않는다
        dup = self._one("SELECT id FROM improvement_proposals WHERE status = 'proposed' AND bucket = ? AND symptom = ?",
                        (bucket, symptom.strip()[:1000]))
        if dup:
            return None
        row = {"id": f"imp_{uuid.uuid4().hex[:10]}", "bucket": bucket, "project_id": project_id, "run_id": run_id,
               "symptom": symptom.strip()[:1000], "proposed_action_json": json.dumps(action, ensure_ascii=False),
               "status": "proposed", "created_at": now_iso(), "source": source, "decided_at": ""}
        self._exec("INSERT INTO improvement_proposals(id, bucket, project_id, run_id, symptom, proposed_action_json, "
                   "status, created_at, source, decided_at) VALUES (:id, :bucket, :project_id, :run_id, :symptom, "
                   ":proposed_action_json, :status, :created_at, :source, :decided_at)", row, PROPOSAL.at(row["id"]))
        return self._proposal_out(row)

    @staticmethod
    def _proposal_out(r: dict[str, Any]) -> dict[str, Any]:
        d = dict(r)
        try:
            d["proposed_action"] = json.loads(d.pop("proposed_action_json") or "{}")
        except ValueError:
            d["proposed_action"] = {}
        return d

    def get_proposal(self, pid: str) -> Optional[dict[str, Any]]:
        r = self._one("SELECT * FROM improvement_proposals WHERE id = ?", (pid,))
        return self._proposal_out(r) if r else None

    def list_proposals(self, *, status: str = "", bucket: str = "", limit: int = 300) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM improvement_proposals WHERE 1=1", []
        if status:
            sql += " AND status = ?"
            args.append(status)
        if bucket:
            sql += " AND bucket = ?"
            args.append(bucket.upper())
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        return [self._proposal_out(r) for r in self._rows(sql, args)]

    def set_proposal_status(self, pid: str, status: str, action: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
        if status not in ("proposed", "approved", "dismissed"):
            raise ValueError(status)
        if action is not None:
            self._exec("UPDATE improvement_proposals SET proposed_action_json = ? WHERE id = ?",
                       (json.dumps(action, ensure_ascii=False), pid))
        self._exec("UPDATE improvement_proposals SET status = ?, decided_at = ? WHERE id = ?", (status, now_iso(), pid),
                   PROPOSAL.at(pid))
        return self.get_proposal(pid)

    def proposal_counts(self) -> dict[str, int]:
        rows = self._rows("SELECT bucket, COUNT(*) AS n FROM improvement_proposals WHERE status = 'proposed' GROUP BY bucket")
        return {b: next((r["n"] for r in rows if r["bucket"] == b), 0) for b in BUCKETS}

    def approved_count(self, days: int = 30) -> int:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        r = self._one("SELECT COUNT(*) AS n FROM improvement_proposals WHERE status = 'approved' AND decided_at >= ?",
                      (since,))
        return int(r["n"]) if r else 0

    # ================================================================ 모범 과제 (Golden Case)
    @retry_locked
    def add_golden_case(self, *, project_id: str, track_type: str, title: str, brief: dict[str, Any],
                        duration_days: int, key_lessons: str) -> dict[str, Any]:
        row = {"id": f"gc_{uuid.uuid4().hex[:10]}", "project_id": project_id, "track_type": normalize_track(track_type),
               "title": title[:200], "brief_snapshot_json": json.dumps(brief, ensure_ascii=False),
               "actual_duration_days": max(0, int(duration_days)), "key_lessons": key_lessons[:4000],
               "created_at": now_iso()}
        with self._lock, self._conn, tracking(self._conn, GOLDEN_CASE.at(row["id"])):
            self._conn.execute("DELETE FROM golden_cases WHERE project_id = ?", (project_id,))  # 과제당 1건 (최신으로 교체)
            self._conn.execute(
                "INSERT INTO golden_cases(id, project_id, track_type, title, brief_snapshot_json, actual_duration_days, "
                "key_lessons, created_at) VALUES (:id, :project_id, :track_type, :title, :brief_snapshot_json, "
                ":actual_duration_days, :key_lessons, :created_at)", row)
        return self._golden_out(row)

    @staticmethod
    def _golden_out(r: dict[str, Any]) -> dict[str, Any]:
        d = dict(r)
        try:
            d["brief"] = json.loads(d.pop("brief_snapshot_json") or "{}")
        except ValueError:
            d["brief"] = {}
        return d

    def list_golden_cases(self, track_type: str = "") -> list[dict[str, Any]]:
        if track_type:
            rows = self._rows("SELECT * FROM golden_cases WHERE track_type = ? ORDER BY created_at DESC", (track_type,))
        else:
            rows = self._rows("SELECT * FROM golden_cases ORDER BY created_at DESC")
        return [self._golden_out(r) for r in rows]

    def delete_golden_case(self, gid: str) -> bool:
        return self._exec("DELETE FROM golden_cases WHERE id = ?", (gid,), GOLDEN_CASE.at(gid)) > 0

    def similar_golden_cases(self, text: str, track_type: str = "", k: int = 2) -> list[dict[str, Any]]:
        """같은 트랙 우선 + 제목/개요 단어 겹침이 큰 순서로 최대 k 건."""
        words = set(re.findall(r"[0-9A-Za-z가-힣]{2,}", (text or "").lower()))
        scored = []
        for g in self.list_golden_cases():
            blob = (g["title"] + " " + json.dumps(g["brief"], ensure_ascii=False)).lower()
            gw = set(re.findall(r"[0-9A-Za-z가-힣]{2,}", blob))
            score = len(words & gw) / (len(words) or 1) + (1.0 if track_type and g["track_type"] == track_type else 0)
            scored.append((score, g))
        scored.sort(key=lambda x: -x[0])
        return [g for s, g in scored[:k] if s > 0]

    # ================================================================ v0.63: Slack 이름 캐시
    def cache_name(self, slack_id: str, kind: str, name: str) -> None:
        if not slack_id or not name or name == slack_id:
            return
        self._exec("INSERT INTO slack_names(slack_id, kind, name, updated_at) VALUES (?, ?, ?, ?) "
                   "ON CONFLICT(slack_id) DO UPDATE SET name = excluded.name, kind = excluded.kind, "
                   "updated_at = excluded.updated_at", (slack_id, kind, name[:120], now_iso()))

    def cached_name(self, slack_id: str) -> str:
        r = self._one("SELECT name FROM slack_names WHERE slack_id = ?", (slack_id,))
        return r["name"] if r else ""

    def names(self, kind: str = "") -> dict[str, str]:
        rows = self._rows("SELECT slack_id, name FROM slack_names" + (" WHERE kind = ?" if kind else ""),
                          (kind,) if kind else ())
        return {r["slack_id"]: r["name"] for r in rows}
