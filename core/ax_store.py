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
    def _exec(self, sql: str, args: Any = ()) -> int:
        params = args if isinstance(args, dict) else tuple(args)
        with self._lock, self._conn:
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
                   (file_id, project_id, str(path), name, size, now_iso()))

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
        self._exec("UPDATE projects SET lifecycle_stage = ? WHERE project_id = ?", (stage, project_id))

    def set_track(self, project_id: str, track_type: str) -> str:
        track = normalize_track(track_type)
        self._exec("UPDATE projects SET track_type = ? WHERE project_id = ?", (track, project_id))
        return track

    def save_brief(self, project_id: str, brief: dict[str, Any]) -> None:
        self._exec("UPDATE projects SET brief_json = ? WHERE project_id = ?",
                   (json.dumps(brief, ensure_ascii=False), project_id))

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
                   (track, code, project_id))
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
                   ":proposed_action_json, :status, :created_at, :source, :decided_at)", row)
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
        self._exec("UPDATE improvement_proposals SET status = ?, decided_at = ? WHERE id = ?", (status, now_iso(), pid))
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
    def add_golden_case(self, *, project_id: str, track_type: str, title: str, brief: dict[str, Any],
                        duration_days: int, key_lessons: str) -> dict[str, Any]:
        row = {"id": f"gc_{uuid.uuid4().hex[:10]}", "project_id": project_id, "track_type": normalize_track(track_type),
               "title": title[:200], "brief_snapshot_json": json.dumps(brief, ensure_ascii=False),
               "actual_duration_days": max(0, int(duration_days)), "key_lessons": key_lessons[:4000],
               "created_at": now_iso()}
        self._exec("DELETE FROM golden_cases WHERE project_id = ?", (project_id,))  # 과제당 1건 (최신으로 교체)
        self._exec("INSERT INTO golden_cases(id, project_id, track_type, title, brief_snapshot_json, actual_duration_days, "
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
        return self._exec("DELETE FROM golden_cases WHERE id = ?", (gid,)) > 0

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
