"""Engine 3.2.0 · 내 백그라운드 AI 작업함 (RD-AX 3.0 Phase 3).

코파일럿 · 내 업무 데스크 · 과제 지시가 건 무거운 작업(심층 조사 · 보고서 · PPT · 계획 수정)을 요청자별로 보관한다.
본문은 담지 않고 제목 · 과제 · 상태 · 시각만 담는다.
화면 알림은 owner 가 붙은 `bg_job` 이벤트라 요청자 본인 화면에만 간다(ws_events 의 owner 거르기).

Platform 4.79.0 (5.0 작업 단위 04, ADR 079): 작업-결과 연결표(job_ref).
- db_path 를 주면 SQLite `job_refs` 표에 같이 적는다. 서버를 다시 켜도 작업함이 남는다(최근 max_jobs 건).
  다시 켤 때 진행 중이던 작업은 실행기가 사라졌으므로 「서버 재시작으로 멈춤」(failed · interrupted)으로 바꾼다.
- 요청 번호(request_id) · 원래 실행 번호(run_id) · 결과 종류 · 결과 위치를 함께 둔다. 원본 상태는 원래 실행기가 관리한다.
- 확인 상태(check_state)는 서버가 정한다: 결과를 실제로 연 때만 seen_at 을 적고, 승인 · 질문이 남은 결과는
  열어도 「검토 필요」로 남긴다(26장 U05).

Platform 4.80.0 (5.0 작업 단위 11, ADR 080): 오른쪽 「내 작업」 패널이 읽는 위임 범위와 중지 · 기준 변경.
- scope: 맡긴 일의 범위(원래 방 · 대상 · 대상판 · 허용 자료와 공급자 · 산출물 · 검사 기준 · 시간과 호출 한도 · 중지 조건).
  자율 작업(role C)은 범위가 다 채워져야 선다(v1.2 27.4). 다른 작업은 아는 칸만 적고 빈 칸은 빈 칸으로 보인다.
- supplement: 선임 검토가 근거 누락을 찾으면 같은 범위에서 한 번만 더 확인한다(두 번째는 거절).
- invalidate_steps: 입력 판이 바뀌면 영향받은 단계만 무효로 적는다. 결과는 지우지 않고 「기준 변경」으로 반영을 보류한다.
- stop: 본인 작업 하나를 중단으로 닫는다. 닫힌 작업에는 늦게 온 결과가 아무것도 바꾸지 않는다.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

MAX_JOBS = 200
STATUSES = ("running", "done", "failed")
KINDS = ("command", "research", "report", "ppt", "plan", "urgent", "other")
REVIEW_KINDS = ("gate", "clarify")  # 승인 대기 · 되묻기: 결과를 열어도 사람이 할 일이 남는다
STOP_KINDS = ("cancelled", "blocked")  # 중단 · 막힘: 접수됐어도 성공으로 적지 않는다(v1.2 30.2)
STOPPED_MESSAGE = "작업을 중단했습니다. 중단 뒤 늦게 도착한 결과는 반영하지 않습니다."
INTERRUPTED_MESSAGE = "서버가 다시 시작되어 작업이 멈췄습니다. 필요하면 다시 지시해 주세요."
_COLS = ("job_id", "owner", "project_id", "title", "kind", "status", "thread_id", "source", "message", "started_at",
         "finished_at", "result_url", "request_id", "run_id", "result_kind", "needs_review", "seen_at", "interrupted",
         "updated_at", "scope_json", "supplement_used", "stale_json")
# 4.80.0 (v1.2 27.4 · 통합개발기준 2.10): 맡긴 일의 범위. 요청자는 작업 주인(owner)이다
SCOPE_FIELDS = ("origin", "target", "target_rev", "allowed", "output", "check", "limits", "stop_when")
SCOPE_ROLES = ("A", "B", "C")
_JSON_COLS = {"scope_json": "scope", "stale_json": "stale_steps"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clean_scope(raw: Optional[dict[str, Any]]) -> dict[str, Any]:
    """알려진 칸만, 글자는 앞뒤 공백을 지우고 200자까지. 목록은 글자 목록으로. 빈 칸은 뺀다."""
    out: dict[str, Any] = {}
    if not isinstance(raw, dict):
        return out
    role = str(raw.get("role") or "").strip().upper()
    if role in SCOPE_ROLES:
        out["role"] = role
    for k in SCOPE_FIELDS:
        v = raw.get(k)
        if isinstance(v, (list, tuple)):
            items = [str(x).strip()[:120] for x in v if str(x).strip()][:12]
            if items:
                out[k] = items
        elif v is not None and str(v).strip():
            out[k] = str(v).strip()[:200]
    return out


def scope_missing(scope: dict[str, Any]) -> list[str]:
    return [k for k in SCOPE_FIELDS if k not in scope]


def check_state(job: dict[str, Any]) -> str:
    """running · failed · basis_changed · needs_review · seen · to_check — 화면의 오른쪽 글자 하나가 이것을 따른다.
    basis_changed(4.80.0): 끝난 결과의 입력 판이 바뀌어 일부 단계가 무효다. 결과는 남기고 반영을 보류한다."""
    if job.get("status") == "running":
        return "running"
    if job.get("status") == "failed":
        return "failed"
    if job.get("stale_steps"):
        return "basis_changed"
    if job.get("needs_review"):
        return "needs_review"
    return "seen" if job.get("seen_at") else "to_check"


def guess_kind(text: str) -> str:
    t = text or ""
    if "PPT" in t.upper() or "슬라이드" in t or "발표자료" in t:
        return "ppt"
    if "보고서" in t or "초안" in t or "정리" in t:
        return "report"
    if "조사" in t or "리서치" in t or "검토" in t or "분석" in t:
        return "research"
    if "계획" in t:
        return "plan"
    return "command"


class BackgroundJobs:
    def __init__(self, notify: Optional[Callable[[dict[str, Any]], None]] = None, max_jobs: int = MAX_JOBS,
                 db_path: Optional[Path] = None):
        self._lock = threading.RLock()
        self._jobs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self._max = max_jobs
        self.notify = notify
        # 4.91.0 (ADR 091): 새 작업을 받기 전 운영 전환 스위치. 멈췄으면 rollout.Paused 를 던지고 아무것도 적지 않는다
        self.gate: Optional[Callable[[str], None]] = None
        self._conn: Optional[sqlite3.Connection] = None
        if db_path is not None:
            from .db_utils import connect as db_connect

            self._conn = db_connect(Path(db_path))
            self._open()

    # ------------------------------------------------------------ 보관 (4.79.0)
    def _open(self) -> None:
        assert self._conn is not None
        with self._lock, self._conn:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS job_refs (job_id TEXT PRIMARY KEY, owner TEXT NOT NULL, "
                "project_id TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'command', "
                "status TEXT NOT NULL DEFAULT 'running', thread_id TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'web', "
                "message TEXT NOT NULL DEFAULT '', started_at TEXT NOT NULL, finished_at TEXT NOT NULL DEFAULT '', "
                "result_url TEXT NOT NULL DEFAULT '', request_id TEXT NOT NULL DEFAULT '', run_id TEXT NOT NULL DEFAULT '', "
                "result_kind TEXT NOT NULL DEFAULT '', needs_review INTEGER NOT NULL DEFAULT 0, "
                "seen_at TEXT NOT NULL DEFAULT '', interrupted INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL DEFAULT '')")
            have = {r[1] for r in self._conn.execute("PRAGMA table_info(job_refs)").fetchall()}
            for col, ddl in (("scope_json", "TEXT NOT NULL DEFAULT '{}'"), ("supplement_used", "INTEGER NOT NULL DEFAULT 0"),
                             ("stale_json", "TEXT NOT NULL DEFAULT '[]'")):
                if col not in have:  # 4.79.0 보관소를 그대로 읽는다
                    self._conn.execute(f"ALTER TABLE job_refs ADD COLUMN {col} {ddl}")
            self._conn.execute("CREATE INDEX IF NOT EXISTS job_refs_owner ON job_refs(owner, started_at)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS job_refs_request ON job_refs(owner, request_id)")
            now = _now()
            # 지난 실행에서 진행 중이던 작업: 실행기는 사라졌다. 성공으로 꾸미지 않고 멈춤으로 남긴다
            self._conn.execute(
                "UPDATE job_refs SET status='failed', interrupted=1, message=?, finished_at=?, updated_at=? "
                "WHERE status='running'", (INTERRUPTED_MESSAGE, now, now))
            rows = self._conn.execute(
                "SELECT * FROM job_refs ORDER BY started_at DESC, rowid DESC LIMIT ?", (self._max,)).fetchall()
        for r in reversed(rows):
            job = dict(r)
            job["needs_review"] = bool(job["needs_review"])
            job["interrupted"] = bool(job["interrupted"])
            job["supplement_used"] = bool(job.get("supplement_used"))
            for col, key in _JSON_COLS.items():
                try:
                    job[key] = json.loads(job.pop(col) or ("{}" if key == "scope" else "[]"))
                except (TypeError, ValueError):
                    job[key] = {} if key == "scope" else []
            if not job["result_url"]:
                job.pop("result_url")
            self._jobs[job["job_id"]] = job

    def _save(self, job: dict[str, Any], dropped: list[str] = ()) -> None:  # type: ignore[assignment]
        if self._conn is None:
            return
        vals = [job.get(c, "") for c in _COLS]
        vals[_COLS.index("needs_review")] = 1 if job.get("needs_review") else 0
        vals[_COLS.index("interrupted")] = 1 if job.get("interrupted") else 0
        vals[_COLS.index("supplement_used")] = 1 if job.get("supplement_used") else 0
        for col, key in _JSON_COLS.items():
            vals[_COLS.index(col)] = json.dumps(job.get(key) or ({} if key == "scope" else []), ensure_ascii=False)
        try:
            with self._lock, self._conn:
                self._conn.execute(
                    f"INSERT OR REPLACE INTO job_refs({', '.join(_COLS)}) VALUES ({', '.join('?' * len(_COLS))})", vals)
                for jid in dropped:
                    self._conn.execute("DELETE FROM job_refs WHERE job_id=?", (jid,))
        except sqlite3.Error:  # 보관 실패가 작업을 멈추지 않는다 (화면 목록은 메모리로 유지)
            import logging

            logging.getLogger("rdax.bgjobs").warning("작업함 보관 실패 (%s)", job.get("job_id"), exc_info=True)

    def _emit(self, job: dict[str, Any]) -> None:
        if self.notify is None or not job.get("owner"):
            return
        try:
            self.notify({"type": "bg_job", "owner": job["owner"], "project_id": job["project_id"],
                         "job": self._public(job)})
        except Exception:  # noqa: BLE001 — 알림 실패가 작업을 멈추지 않는다
            pass

    @staticmethod
    def _public(job: dict[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in job.items() if k != "owner"}
        out["check_state"] = check_state(job)
        out["scope"] = dict(job.get("scope") or {})
        out["scope_missing"] = scope_missing(out["scope"])
        out["stale_steps"] = list(job.get("stale_steps") or [])
        out["supplement_used"] = bool(job.get("supplement_used"))
        return out

    def start(self, *, owner: str, project_id: str, title: str, kind: str = "", thread_id: str = "",
              source: str = "web", request_id: str = "", run_id: str = "",
              scope: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """scope(4.80.0): 맡긴 일의 범위. role C(자율 작업)는 SCOPE_FIELDS 가 다 있어야 선다 — 없으면 ValueError."""
        if self.gate is not None:
            self.gate((owner or "").strip().lower())
        sc = clean_scope(scope)
        if sc.get("role") == "C" and scope_missing(sc):
            raise ValueError("맡길 범위가 비었습니다: " + ", ".join(scope_missing(sc)))
        now = _now()
        job = {"job_id": f"bg_{secrets.token_hex(6)}", "owner": (owner or "").strip().lower(),
               "project_id": project_id or "", "title": (title or "AI 작업").strip()[:120],
               "kind": kind if kind in KINDS else guess_kind(title), "status": "running", "thread_id": thread_id,
               "source": source, "message": "", "started_at": now, "finished_at": "",
               "request_id": (request_id or "")[:80], "run_id": run_id or "", "result_kind": "",
               "needs_review": False, "seen_at": "", "interrupted": False, "updated_at": now,
               "scope": sc, "supplement_used": False, "stale_steps": []}
        dropped: list[str] = []
        with self._lock:
            self._jobs[job["job_id"]] = job
            while len(self._jobs) > self._max:
                dropped.append(self._jobs.popitem(last=False)[0])
            self._save(job, dropped)
        self._emit(job)
        return self._public(job)

    def finish(self, job_id: str, *, ok: bool, message: str = "", result_url: str = "", run_id: str = "",
               result_kind: str = "") -> Optional[dict[str, Any]]:
        """run_id · result_kind: 4.79.0 원래 실행 번호와 결과 종류(gate · clarify 면 「검토 필요」)."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job["status"] != "running":
                return self._public(job) if job else None
            if ok and result_url.startswith("/static/workspace/"):
                job["result_url"] = result_url
            now = _now()
            ok = ok and result_kind not in STOP_KINDS
            job.update(status="done" if ok else "failed", message=(message or "").strip()[:300], finished_at=now,
                       updated_at=now, result_kind=(result_kind or "")[:20],
                       needs_review=bool(ok and result_kind in REVIEW_KINDS))
            if run_id:
                job["run_id"] = run_id
            self._save(job)
            out = dict(job)
        self._emit(out)
        return self._public(out)

    def stop_project(self, project_id: str, message: str = STOPPED_MESSAGE) -> list[dict[str, Any]]:
        """v1.2 30.1 ④: 과제 실행을 중단하면 그 과제의 진행 중 작업을 곧바로 「중단」으로 닫는다.
        닫힌 작업에는 finish 가 아무것도 바꾸지 않으므로, 중단 뒤 늦게 도착한 결과가 완료 · 검토 필요로 바뀌지 않는다."""
        if not project_id:
            return []
        now = _now()
        stopped: list[dict[str, Any]] = []
        with self._lock:
            for job in self._jobs.values():
                if job["project_id"] == project_id and job["status"] == "running":
                    job.update(status="failed", result_kind="cancelled", message=message[:300], finished_at=now,
                               updated_at=now, needs_review=False)
                    self._save(job)
                    stopped.append(dict(job))
        for job in stopped:
            self._emit(job)
        return [self._public(j) for j in stopped]

    def stop(self, job_id: str, owner: str, message: str = STOPPED_MESSAGE) -> Optional[dict[str, Any]]:
        """4.80.0: 본인 작업 하나를 중단으로 닫는다. 남의 작업 · 없는 작업은 None. 이미 끝난 작업은 그대로 돌려준다.
        실제 실행기를 멈추는 일은 부른 쪽이 먼저 한다(api_server 는 과제 실행을 멈춘 뒤에만 부른다)."""
        o = (owner or "").strip().lower()
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or not o or job["owner"] != o:
                return None
            if job["status"] != "running":
                return self._public(job)
            now = _now()
            job.update(status="failed", result_kind="cancelled", message=message[:300], finished_at=now,
                       updated_at=now, needs_review=False)
            self._save(job)
            out = dict(job)
        self._emit(out)
        return self._public(out)

    def supplement(self, job_id: str) -> bool:
        """v1.2 27.4: 선임 검토(B)가 근거 누락을 찾으면 같은 범위에서 한 번만 더 확인한다. 도는 작업의 첫 요청만 True."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job["status"] != "running" or job.get("supplement_used"):
                return False
            job.update(supplement_used=True, updated_at=_now())
            self._save(job)
            out = dict(job)
        self._emit(out)
        return True

    def invalidate_steps(self, job_id: str, steps: list[str], reason: str = "") -> Optional[dict[str, Any]]:
        """v1.2 27.4: 입력 판이 바뀌면 영향받은 단계만 무효로 적는다. 결과 · 다른 단계는 그대로 둔다.
        끝난 결과는 「기준 변경」(basis_changed)이 되어 반영을 보류하고, 중단 · 실패한 작업은 바꾸지 않는다."""
        names = [str(x).strip()[:80] for x in (steps or []) if str(x).strip()]
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or not names or job["status"] == "failed":
                return self._public(job) if job else None
            stale = list(job.get("stale_steps") or [])
            for n in names:
                if n not in stale:
                    stale.append(n)
            job.update(stale_steps=stale[:20], updated_at=_now())
            if reason:
                job["message"] = reason.strip()[:300]
            self._save(job)
            out = dict(job)
        self._emit(out)
        return self._public(out)

    def mark_seen(self, job_id: str, owner: str) -> Optional[dict[str, Any]]:
        """결과를 실제로 연 본인만. 진행 중인 작업은 바꾸지 않는다. 남의 작업 · 없는 작업은 None (구별하지 않는다)."""
        o = (owner or "").strip().lower()
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or not o or job["owner"] != o:
                return None
            if job["status"] != "running" and not job.get("seen_at"):
                now = _now()
                job.update(seen_at=now, updated_at=now)
                self._save(job)
                changed = True
            else:
                changed = False
            out = dict(job)
        if changed:
            self._emit(out)  # 다른 기기의 작업함도 같은 확인 상태로
        return self._public(out)

    def for_request(self, owner: str, request_id: str) -> Optional[dict[str, Any]]:
        """같은 요청자의 같은 요청 번호로 만든 작업 (접수 기록이 지워진 뒤에도 재연결)."""
        o, rid = (owner or "").strip().lower(), (request_id or "").strip()
        if not o or not rid:
            return None
        with self._lock:
            for job in reversed(self._jobs.values()):
                if job["owner"] == o and job.get("request_id") == rid:
                    return self._public(job)
        return None

    def by_run(self, owner: str) -> dict[str, str]:
        """실행 번호 → 작업 번호 (본인 것만). 최근 결과 목록을 작업에 잇는다."""
        o = (owner or "").strip().lower()
        with self._lock:
            return {j["run_id"]: j["job_id"] for j in self._jobs.values() if j["owner"] == o and j.get("run_id")}

    def get(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def for_owner(self, owner: str, *, visible: Optional[Callable[[str], bool]] = None,
                  limit: int = 20) -> list[dict[str, Any]]:
        """요청자 본인 작업만, 진행 중 먼저 · 새것 먼저. 볼 수 없게 된 과제의 작업은 뺀다."""
        o = (owner or "").strip().lower()
        if not o:
            return []
        with self._lock:
            rows = [dict(j) for j in self._jobs.values() if j["owner"] == o]
        if visible is not None:
            rows = [r for r in rows if not r["project_id"] or visible(r["project_id"])]
        rows.sort(key=lambda r: r["started_at"], reverse=True)
        rows.sort(key=lambda r: 0 if r["status"] == "running" else 1)
        return [self._public(r) for r in rows[:max(1, limit)]]

    def close(self) -> None:
        """보관소 연결을 닫는다. 메모리 목록은 그대로 둔다(닫힌 뒤 기록은 메모리에만)."""
        with self._lock:
            conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    def running_count(self, owner: str) -> int:
        o = (owner or "").strip().lower()
        with self._lock:
            return sum(1 for j in self._jobs.values() if j["owner"] == o and j["status"] == "running")
