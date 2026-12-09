"""SQLite 기반 프로젝트 상태 및 Artifact 파일 저장소 (명세서 5.2).

- DB: data/blackboard.db (표준 sqlite3)
- 원문: workspace/{project_id}/artifacts/{artifact_id}.md (UTF-8)
- 상태 격리: get_verified_summaries() 는 verified/approved 산출물의 SummaryCard 만 반환
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .db_utils import connect as db_connect, retry_locked
from .schemas import Artifact, IncomingEvent, ProjectBlackboard, SummaryCard

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY,
    data_json  TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id   TEXT PRIMARY KEY,
    project_id    TEXT NOT NULL,
    artifact_type TEXT NOT NULL,
    version       INTEGER NOT NULL,
    status        TEXT NOT NULL,
    data_json     TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_artifacts_project ON artifacts(project_id, artifact_type, version);
CREATE TABLE IF NOT EXISTS events_log (
    event_id   TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    thread_id  TEXT NOT NULL,
    actor_json TEXT NOT NULL,
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

TEXT_SUFFIXES = (".md", ".txt", ".csv", ".json", "")

# Windows 파일명 금지 문자 + 제어문자
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_name(value: str) -> str:
    """Windows 에서도 쓸 수 있는 폴더/파일명으로 변환."""
    cleaned = _UNSAFE.sub("_", value).strip(" .")
    return cleaned[:80] or "default"


# v0.61: 업로드 파일 저장명 — 한글·영문·숫자·-_. 만 남기고 나머지(공백·특수문자)는 _ 로
_UPLOAD_UNSAFE = re.compile(r"[^\w\-.]+", re.UNICODE)


def safe_upload_name(original: str, max_len: int = 80) -> str:
    """Slack 첨부 저장 경로용 이름: {uuid8}_{정제된 파일명}. 원본 이름은 DB(uploaded_files)에만 보관한다."""
    import unicodedata
    import uuid

    name = unicodedata.normalize("NFC", (original or "").replace("\\", "/").rsplit("/", 1)[-1])
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    stem = _UPLOAD_UNSAFE.sub("_", stem).strip("._") or "file"
    ext = _UPLOAD_UNSAFE.sub("", ext)[:10].lower()
    stem = stem[: max(8, max_len - len(ext) - 10)]
    return f"{uuid.uuid4().hex[:8]}_{stem}" + (f".{ext}" if ext else "")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Blackboard:
    def __init__(self, db_path: Path, workspace_dir: Path):
        self.db_path = Path(db_path)
        self.workspace_dir = Path(workspace_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)  # v0.61: WAL + synchronous=NORMAL + busy_timeout=5000
        with self._conn:
            self._conn.executescript(_SCHEMA)
        # v0.6: 신규 테이블 + artifacts.sub_category/visibility (최초 1회 백업 후, 이미 적용됐으면 건너뜀)
        from .db_v6_migration import migrate

        migrate(self.db_path)

    def close(self) -> None:
        self._conn.close()

    # ---------------------------------------------------------------- 경로
    def project_dir(self, project_id: str) -> Path:
        path = self.workspace_dir / safe_name(project_id)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def inputs_dir(self, project_id: str) -> Path:
        path = self.project_dir(project_id) / "inputs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def artifacts_dir(self, project_id: str) -> Path:
        path = self.project_dir(project_id) / "artifacts"
        path.mkdir(parents=True, exist_ok=True)
        return path

    # ---------------------------------------------------------------- 프로젝트
    def get_project(self, project_id: str, project_name: Optional[str] = None) -> ProjectBlackboard:
        """프로젝트를 읽는다. 없으면 생성."""
        with self._lock:
            row = self._conn.execute(
                "SELECT data_json FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
        if row:
            return ProjectBlackboard.model_validate_json(row["data_json"])
        project = ProjectBlackboard(project_id=project_id, project_name=project_name or project_id)
        self.save_project(project)
        return project

    @retry_locked
    def save_project(self, project: ProjectBlackboard) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO projects(project_id, data_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(project_id) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at",
                (project.project_id, project.model_dump_json(), _now_iso()),
            )

    def apply_charter_updates(self, project: ProjectBlackboard, updates: Optional[dict[str, Any]]) -> ProjectBlackboard:
        if not updates:
            return project
        charter = project.charter.model_dump()
        for key, value in updates.items():
            if key not in charter or value in (None, "", {}, []):
                continue
            if key == "success_kpis" and isinstance(value, dict):
                charter["success_kpis"] = {**charter["success_kpis"], **value}
            else:
                charter[key] = value
        project.charter = project.charter.model_validate(charter)
        self.save_project(project)
        return project

    # ---------------------------------------------------------------- 이벤트
    @retry_locked
    def log_event(self, event: IncomingEvent) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO events_log(event_id, project_id, thread_id, actor_json, message, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (event.event_id, event.project_id, event.thread_id, event.actor.model_dump_json(),
                 event.message, event.timestamp.isoformat()),
            )

    def recent_events(self, project_id: str, thread_id: Optional[str] = None, limit: int = 6) -> list[dict[str, Any]]:
        sql = "SELECT * FROM events_log WHERE project_id = ?"
        args: list[Any] = [project_id]
        if thread_id:
            sql += " AND thread_id = ?"
            args.append(thread_id)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, args).fetchall()
        return [dict(r) for r in reversed(rows)]

    # ---------------------------------------------------------------- 산출물
    def next_version(self, project_id: str, artifact_type: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT MAX(version) AS v FROM artifacts WHERE project_id = ? AND artifact_type = ?",
                (project_id, artifact_type),
            ).fetchone()
        return (row["v"] or 0) + 1

    def new_artifact_id(self, project_id: str, artifact_type: str, version: int) -> str:
        return f"art_{safe_name(project_id)}_{artifact_type}_v{version}"

    @retry_locked
    def save_artifact(self, artifact: Artifact, content: Optional[str] = None) -> Artifact:
        """Artifact 메타데이터 저장. content 가 있으면 원문 .md 도 UTF-8 로 기록."""
        if content is not None:
            path = Path(artifact.content_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO artifacts(artifact_id, project_id, artifact_type, version, status, data_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(artifact_id) DO UPDATE SET status=excluded.status, data_json=excluded.data_json",
                (artifact.artifact_id, artifact.project_id, artifact.artifact_type, artifact.version,
                 artifact.status, artifact.model_dump_json(), artifact.created_at.isoformat()),
            )
        return artifact

    def set_artifact_status(self, artifact_id: str, status: str) -> Optional[Artifact]:
        artifact = self.get_artifact(artifact_id)
        if artifact is None:
            return None
        artifact.status = status  # type: ignore[assignment]
        self.save_artifact(artifact)
        if status in ("verified", "approved"):
            project = self.get_project(artifact.project_id)
            project.latest_artifacts[artifact.artifact_type] = artifact.artifact_id
            self.save_project(project)
        return artifact

    def get_artifact(self, artifact_id: str) -> Optional[Artifact]:
        with self._lock:
            row = self._conn.execute(
                "SELECT data_json FROM artifacts WHERE artifact_id = ?", (artifact_id,)
            ).fetchone()
        return Artifact.model_validate_json(row["data_json"]) if row else None

    def read_content(self, artifact: Artifact) -> str:
        path = Path(artifact.content_path)
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            return ""  # v0.6: 큐레이터가 등록한 PNG/PDF/XLSX 같은 바이너리 산출물
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return path.read_text(encoding="utf-8", errors="replace")

    def list_artifacts(self, project_id: str) -> list[Artifact]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT data_json FROM artifacts WHERE project_id = ? ORDER BY created_at", (project_id,)
            ).fetchall()
        return [Artifact.model_validate_json(r["data_json"]) for r in rows]

    def get_verified_summaries(self, project_id: str) -> dict[str, SummaryCard]:
        """verified/approved 인 산출물 중 타입별 최신 버전의 SummaryCard 만 반환.

        draft / rejected 는 다른 에이전트에 노출하지 않는다.
        """
        with self._lock:
            rows = self._conn.execute(
                "SELECT artifact_type, data_json FROM artifacts "
                "WHERE project_id = ? AND status IN ('verified', 'approved') AND artifact_type != 'detail' "
                "ORDER BY version ASC",
                (project_id,),
            ).fetchall()
        latest: dict[str, SummaryCard] = {}
        for row in rows:  # 버전 오름차순이므로 마지막 값이 최신
            latest[row["artifact_type"]] = Artifact.model_validate_json(row["data_json"]).summary
        return latest

    def get_verified_artifacts(self, project_id: str, artifact_ids: list[str]) -> list[Artifact]:
        out = []
        for aid in artifact_ids:
            art = self.get_artifact(aid)
            if art and art.project_id == project_id and art.status in ("verified", "approved"):
                out.append(art)
        return out
