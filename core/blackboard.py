"""SQLite 기반 프로젝트 상태 및 Artifact 파일 저장소 (명세서 5.2).

- DB: data/blackboard.db (표준 sqlite3)
- 원문: workspace/{project_id}/artifacts/{artifact_id}.md (UTF-8)
- 상태 격리: get_verified_summaries() 는 verified/approved 산출물의 SummaryCard 만 반환
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from . import change_log
from .change_log import Entity, Field, tracking
from .versions import CURRENT
from .db_utils import connect as db_connect, retry_locked
from .project_dialog import BRIEF_FIELDS, brief_text
from .project_names import display_name
from .schemas import Artifact, IncomingEvent, PoCCharter, ProjectBlackboard, SummaryCard
from .tracks import DEFAULT_TRACK, TRACKS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS refinement_usage (
    member TEXT NOT NULL, day TEXT NOT NULL, used INTEGER NOT NULL,
    PRIMARY KEY(member, day)
);
CREATE TABLE IF NOT EXISTS refinement_rounds (
   round_id TEXT PRIMARY KEY,
   project_id TEXT NOT NULL, run_id TEXT NOT NULL, task_id TEXT NOT NULL,
   artifact_id TEXT NOT NULL, round_no INTEGER NOT NULL,
   author_family TEXT NOT NULL, critic_families TEXT NOT NULL DEFAULT '[]',
   judge_family TEXT NOT NULL DEFAULT '',
   verifier_json TEXT NOT NULL DEFAULT '[]',
   issues_json TEXT NOT NULL DEFAULT '[]',
   responses_json TEXT NOT NULL DEFAULT '[]',
   rulings_json TEXT NOT NULL DEFAULT '[]',
   tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0,
   duration_s REAL DEFAULT 0, stop_reason TEXT NOT NULL DEFAULT '',
   created_at TEXT NOT NULL
 );
 CREATE INDEX IF NOT EXISTS idx_refine_artifact ON refinement_rounds(project_id, artifact_id, round_no);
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


# ---------------------------------------------------------------- v0.62: 테스트/목업 데이터 자동 판별 (명세서 3.2)
SLACK_CHANNEL_ID = re.compile(r"^[CGD][A-Z0-9]{8,}$")
TEST_KEYWORDS = re.compile(r"test|mock|demo|sample", re.IGNORECASE)
TEST_SOURCE_PREFIXES = ("rf-demo.",)
# 표준 latest_run_status 값
RUN_STATUSES = ("queued", "running", "reviewing", "waiting_approval", "completed", "failed", "cancelled", "interrupted")
STALE_RUN_STATUSES = ("queued", "running", "reviewing")


def is_test_project(project_id: str, *, use_env: bool = True) -> bool:
    """RD_AX_ENV=test 이거나, 실제 Slack 채널 ID 가 아니면서 test/mock/demo/sample 이 들어간 과제 ID 면 True."""
    from .db_utils import is_test_env

    if use_env and is_test_env():
        return True
    pid = (project_id or "").strip()
    if not pid or SLACK_CHANNEL_ID.match(pid):
        return False
    return bool(TEST_KEYWORDS.search(pid))


def is_test_source(source_file: str, project_id: str = "") -> bool:
    """RAG 문서: rf-demo.* 데모 파일이거나 테스트 과제 문서면 True. (환경변수는 보지 않는다)"""
    name = (source_file or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
    if name.startswith(TEST_SOURCE_PREFIXES):
        return True
    return bool(project_id) and is_test_project(project_id, use_env=False)


# ---------------------------------------------------------------- Platform 4.29.0: 변경 이력에 남길 항목 (core/change_log.py)
_KPIS = "charter.success_kpis"


def _flat_project(row: dict[str, Any]) -> dict[str, Any]:
    """projects 한 줄의 JSON 두 칸(과제 헌장 · 개요서)을 항목별 값으로 펼친다. 이름은 화면에 보이는 이름."""
    data, brief = json.loads(row["data_json"] or "{}"), json.loads(row["brief_json"] or "{}") or {}
    out = {**row, "name": display_name(row["project_id"], data.get("project_name") or "", {
        "brief_title": brief.get("title") or "", "lifecycle_stage": row["lifecycle_stage"],
        "main_channel_id": row["main_channel_id"]})}
    out.update({f"charter.{k}": v for k, v in (data.get("charter") or {}).items()})
    out[_KPIS] = "\n".join(f"- {k}: {v}" for k, v in (out.get(_KPIS) or {}).items())
    out.update({f"brief.{k}": brief_text(k, brief.get(k)) for k, _ in BRIEF_FIELDS})
    return out


PROJECT = Entity("project", "과제 정보", "info", "projects", (
    Field("name", "과제 이름"), Field("project_code", "과제 코드"),
    Field("lifecycle_stage", "단계", "choice", {"IDEA": "아이디어방", "INCUBATING": "아이디어방", "ACTIVE": "정식 과제",
                                               "ARCHIVED": "보관"}, first="IDEA"),
    Field("track_type", "트랙", "choice", {k: t.name for k, t in TRACKS.items()}, first=DEFAULT_TRACK),
    Field("charter.core_hypothesis", "핵심 가설", "long"), Field(_KPIS, "성공 KPI", "long"),
    Field("charter.proto_budget_krw", "시제품 예산", read=lambda v: f"{int(v):,}원" if v else ""),
    Field("charter.target_demo_weeks", "시연 목표", read=lambda v: f"{v}주" if v else ""),
    Field("charter.regulatory_boundary", "규제 경계", first=PoCCharter().regulatory_boundary),
    *(Field(f"brief.{k}", f"개요 · {label}", "long") for k, label in BRIEF_FIELDS if k != "title")),
    pk="project_id", title="", view=_flat_project)
CHARTER_LABELS = {f.key.partition(".")[2]: f.label for f in PROJECT.fields if f.key.startswith("charter.")}

ARTIFACT_TYPE_LABELS = {"research": "리서치", "business": "사업성", "prd": "기획 (PRD)", "hw": "회로", "fw": "펌웨어",
                        "me": "기구", "wbs": "일정 (WBS)", "ppt": "PPT", "detail": "세부 자료"}


def artifact_label(kind: str, version: int, headline: str = "") -> str:
    """「회로 v2 · 요약 제목」"""
    return f"{ARTIFACT_TYPE_LABELS.get(kind, kind)} v{version}" + (f" · {headline[:120]}" if headline else "")


def _artifact_title(row: Mapping[str, Any]) -> str:
    summary = json.loads(row["data_json"] or "{}").get("summary") or {}
    return artifact_label(row["artifact_type"], row["version"], summary.get("headline") or "")


ARTIFACT = Entity("artifact", "산출물", "file", "artifacts", (
    Field("status", "상태", "choice", {"draft": "초안", "verified": "검증됨", "approved": "승인됨", "rejected": "반려"}, first="draft"),
    Field("sub_category", "분류"),
    Field("visibility", "공개 범위", "choice", {"team": "팀 전체", "lead_only": "팀장 전용", "shared_link": "공유 링크"}, first="team")),
    pk="artifact_id", title=_artifact_title, need="view_artifacts")


class Blackboard:
    def __init__(self, db_path: Path, workspace_dir: Path):
        self.db_path = Path(db_path)
        self.workspace_dir = Path(workspace_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.incubate_new_slack = False  # v0.7: Engine 이 INCUBATION_MODE 설정으로 켠다
        self._conn = db_connect(self.db_path)  # v0.61: WAL + synchronous=NORMAL + busy_timeout=5000
        with self._conn:
            self._conn.executescript(_SCHEMA)
            # Platform 1.9.0: 과제를 만든 사람 · 담당자 (이전 과제는 미상으로 둔다 — 추정하지 않음)
            self._conn.execute("CREATE TABLE IF NOT EXISTS project_owners(project_id TEXT PRIMARY KEY, "
                               "created_by TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT '', "
                               "owner_email TEXT NOT NULL DEFAULT '', owner_set_by TEXT NOT NULL DEFAULT '', "
                               "owner_set_at TEXT NOT NULL DEFAULT '')")
        # v0.6 → … → v0.9 → v0.92: 신규 테이블/컬럼 (최초 1회 백업 후, 이미 적용됐으면 건너뜀)
        from .db_v092_migration import migrate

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
    def get_project(self, project_id: str, project_name: Optional[str] = None, stage: str = "") -> ProjectBlackboard:
        """프로젝트를 읽는다. 없으면 생성. stage: 새로 만들 때의 단계 (IDEA = 아이디어방)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT data_json FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
        if row:
            return ProjectBlackboard.model_validate_json(row["data_json"])
        project = ProjectBlackboard(release=CURRENT, project_id=project_id, project_name=project_name or project_id)
        self.save_project(project, stage=stage)
        return project

    @retry_locked
    def get_slack_thread(self, channel: str, thread_ts: str, title: str) -> str:
        project_id = f"{channel}:{thread_ts}"
        project = ProjectBlackboard(release=CURRENT, project_id=project_id, project_name=title.strip()[:80] or "Slack 아이디어")
        with self._lock, self._conn, tracking(self._conn, PROJECT.at(project_id)):
            new = self._conn.execute(
                "INSERT OR IGNORE INTO projects(project_id, data_json, updated_at, is_test, lifecycle_stage, "
                "main_channel_id, thread_ts) VALUES (?, ?, ?, ?, 'IDEA', ?, ?)",
                (project_id, project.model_dump_json(), _now_iso(), int(is_test_project(project_id)), channel, thread_ts),
            ).rowcount
            if new:
                self._record_creator(project_id)
        return project_id

    def _record_creator(self, project_id: str) -> None:
        """새 과제 행이 생길 때 요청자(웹 로그인 · Slack 매핑 이메일)를 만든 사람으로 남긴다. 요청자를 모르면 비워 둔다."""
        who, _agent = change_log.resolve_who(self._conn)
        self._conn.execute("INSERT OR IGNORE INTO project_owners(project_id, created_by, created_at) VALUES (?,?,?)",
                           (project_id, who.email, _now_iso()))

    def project_exists(self, project_id: str) -> bool:
        """v0.8: 조회만 (get_project 와 달리 없으면 만들지 않는다)."""
        with self._lock:
            return self._conn.execute("SELECT 1 FROM projects WHERE project_id = ?", (project_id,)).fetchone() is not None

    @retry_locked
    def save_project(self, project: ProjectBlackboard, stage: str = "") -> None:
        # v0.62: 처음 만들 때 is_test 자동 판별 (이후 저장에서는 그대로 둔다)
        # v0.7: 처음 만들 때 lifecycle_stage 결정 (Slack 새 채널 → IDEA 아이디어방, 그 외 ACTIVE)
        stage = stage or self.initial_stage(project.project_id)
        with self._lock, self._conn, tracking(self._conn, PROJECT.at(project.project_id)):
            new = self._conn.execute("SELECT 1 FROM projects WHERE project_id = ?", (project.project_id,)).fetchone() is None
            self._conn.execute(
                "INSERT INTO projects(project_id, data_json, updated_at, is_test, lifecycle_stage) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(project_id) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at",
                (project.project_id, project.model_dump_json(), _now_iso(), int(is_test_project(project.project_id)),
                 stage),
            )
            if new:
                self._record_creator(project.project_id)

    def initial_stage(self, project_id: str) -> str:
        """v0.7: 새 과제의 생명주기. incubate_new_slack=True 이고 실제 Slack 채널 ID 면 아이디어방(IDEA)."""
        if self.incubate_new_slack and SLACK_CHANNEL_ID.match(project_id or ""):
            return "IDEA"
        return "ACTIVE"

    def project_is_test(self, project_id: str) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT is_test FROM projects WHERE project_id = ?", (project_id,)).fetchone()
        return bool(row["is_test"]) if row else is_test_project(project_id)

    def list_project_rows(self, include_test: bool = False) -> list[dict[str, Any]]:
        """v0.62: 과제 목록 (기본은 테스트 과제 제외). data_json 은 파싱해서 project 로 넣는다."""
        sql = ("SELECT project_id, data_json, updated_at, is_test, latest_run_id, latest_intent, latest_run_status, "
               "latest_run_updated_at FROM projects")
        if not include_test:
            sql += " WHERE is_test = 0"
        sql += " ORDER BY updated_at DESC"
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["project"] = ProjectBlackboard.model_validate_json(d.pop("data_json"))
            d["is_test"] = bool(d["is_test"])
            for k in ("latest_run_id", "latest_intent", "latest_run_status", "latest_run_updated_at"):
                d[k] = d[k] or ""
            out.append(d)
        return out

    def first_activity_dates(self) -> dict[str, str]:
        """Platform 1.7.0 연간 간트: 과제별 첫 기록 날짜(대화·산출물 중 가장 이른 것, YYYY-MM-DD)."""
        sql = ("SELECT project_id, MIN(d) AS d FROM ("
               "SELECT project_id, MIN(created_at) AS d FROM events_log GROUP BY project_id UNION ALL "
               "SELECT project_id, MIN(created_at) AS d FROM artifacts GROUP BY project_id) GROUP BY project_id")
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
        return {r["project_id"]: str(r["d"])[:10] for r in rows if r["d"]}

    # ---------------------------------------------------------------- v0.62: 실행 추적 (latest_*)
    @retry_locked
    def update_project_latest_run(self, project_id: str, run_id: str, intent: Optional[str], status: str) -> None:
        """한 UPDATE 문으로 latest_run_id · latest_intent · latest_run_status · latest_run_updated_at 를 원자적으로 갱신.
        intent 가 None 이면 기존 값을 유지한다 (상태만 바꿀 때)."""
        if status not in RUN_STATUSES:
            raise ValueError(f"latest_run_status 는 {RUN_STATUSES} 중 하나여야 합니다: {status}")
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE projects SET latest_run_id = ?, latest_intent = COALESCE(?, latest_intent), "
                "latest_run_status = ?, latest_run_updated_at = ? WHERE project_id = ?",
                (run_id, None if intent is None else intent[:120], status, _now_iso(), project_id))
            if cur.rowcount == 0:  # 과제 행이 아직 없으면 만든다
                project = ProjectBlackboard(release=CURRENT, project_id=project_id, project_name=project_id)
                with tracking(self._conn, PROJECT.at(project_id)):
                    self._conn.execute(
                        "INSERT OR IGNORE INTO projects(project_id, data_json, updated_at, is_test, latest_run_id, "
                        "latest_intent, latest_run_status, latest_run_updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (project_id, project.model_dump_json(), _now_iso(), int(is_test_project(project_id)), run_id,
                         (intent or "")[:120], status, _now_iso()))

    def get_latest_run(self, project_id: str) -> dict[str, str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT latest_run_id, latest_intent, latest_run_status, latest_run_updated_at FROM projects "
                "WHERE project_id = ?", (project_id,)).fetchone()
        return {k: (row[k] or "") for k in row.keys()} if row else {}

    @retry_locked
    def recover_stale_runs(self) -> list[str]:
        """좀비 런 복구: 이전 프로세스가 queued/running/reviewing 상태로 남긴 실행을 interrupted 로 바꾼다."""
        marks = ",".join("?" * len(STALE_RUN_STATUSES))
        now = _now_iso()
        with self._lock, self._conn:
            rows = self._conn.execute(
                f"SELECT project_id, latest_run_id FROM projects WHERE latest_run_status IN ({marks})",
                STALE_RUN_STATUSES).fetchall()
            self._conn.execute(
                f"UPDATE projects SET latest_run_status = 'interrupted', latest_run_updated_at = ? "
                f"WHERE latest_run_status IN ({marks})", (now, *STALE_RUN_STATUSES))
            run_ids = [r["latest_run_id"] for r in rows if r["latest_run_id"]]
            if run_ids:
                self._conn.executemany(
                    "UPDATE pipeline_runs SET status = 'interrupted', finished_at = COALESCE(finished_at, ?) "
                    "WHERE run_id = ? AND status = 'running'", [(now, rid) for rid in run_ids])
        return [r["project_id"] for r in rows]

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
    def save_artifact(self, artifact: Artifact, content: Optional[str] = None, *, verb: str = "") -> Artifact:
        """Artifact 메타데이터 저장. content 가 있으면 원문 .md 도 UTF-8 로 기록. verb: 변경 이력에 적을 말."""
        if content is not None:
            path = Path(artifact.content_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        # 새 산출물은 만든 에이전트 이름으로, 상태 변경은 부른 쪽이 정한 대로(사람의 승인 · AI 검토) 이력에 남긴다
        made_by_ai = not artifact.author.is_human and self.get_artifact(artifact.artifact_id) is None
        agent = artifact.author.name if artifact.author.id.startswith("agent_") else "AI"  # Slack 카드는 요청한 사람 이름이 들어 있다
        with (change_log.by_ai(agent) if made_by_ai else nullcontext(), self._lock, self._conn,
              tracking(self._conn, ARTIFACT.at(artifact.artifact_id, verb=verb))):
            self._conn.execute(
                "INSERT INTO artifacts(artifact_id, project_id, artifact_type, version, status, data_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(artifact_id) DO UPDATE SET status=excluded.status, data_json=excluded.data_json",
                (artifact.artifact_id, artifact.project_id, artifact.artifact_type, artifact.version,
                 artifact.status, artifact.model_dump_json(), artifact.created_at.isoformat()),
            )
        return artifact

    def set_artifact_status(self, artifact_id: str, status: str, *, verb: str = "") -> Optional[Artifact]:
        artifact = self.get_artifact(artifact_id)
        if artifact is None:
            return None
        artifact.status = status  # type: ignore[assignment]
        self.save_artifact(artifact, verb=verb)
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
