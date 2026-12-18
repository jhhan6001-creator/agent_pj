"""Engine 3.2.0 · 내 백그라운드 AI 작업함 (RD-AX 3.0 Phase 3).

코파일럿 · 내 업무 데스크 · 과제 지시가 건 무거운 작업(심층 조사 · 보고서 · PPT · 계획 수정)을 요청자별로 보관한다.
서버 메모리에만 둔다(최근 200건, 재시작 시 비움). 본문은 담지 않고 제목 · 과제 · 상태 · 시각만 담는다.
화면 알림은 owner 가 붙은 `bg_job` 이벤트라 요청자 본인 화면에만 간다(ws_events 의 owner 거르기).
"""
from __future__ import annotations

import secrets
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Callable, Optional

MAX_JOBS = 200
STATUSES = ("running", "done", "failed")
KINDS = ("command", "research", "report", "ppt", "plan", "urgent", "other")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
    def __init__(self, notify: Optional[Callable[[dict[str, Any]], None]] = None, max_jobs: int = MAX_JOBS):
        self._lock = threading.Lock()
        self._jobs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self._max = max_jobs
        self.notify = notify

    def _emit(self, job: dict[str, Any]) -> None:
        if self.notify is None or not job.get("owner"):
            return
        try:
            self.notify({"type": "bg_job", "owner": job["owner"], "project_id": job["project_id"],
                         "job": {k: v for k, v in job.items() if k != "owner"}})
        except Exception:  # noqa: BLE001 — 알림 실패가 작업을 멈추지 않는다
            pass

    def start(self, *, owner: str, project_id: str, title: str, kind: str = "", thread_id: str = "",
              source: str = "web") -> dict[str, Any]:
        job = {"job_id": f"bg_{secrets.token_hex(6)}", "owner": (owner or "").strip().lower(),
               "project_id": project_id or "", "title": (title or "AI 작업").strip()[:120],
               "kind": kind if kind in KINDS else guess_kind(title), "status": "running", "thread_id": thread_id,
               "source": source, "message": "", "started_at": _now(), "finished_at": ""}
        with self._lock:
            self._jobs[job["job_id"]] = job
            while len(self._jobs) > self._max:
                self._jobs.popitem(last=False)
        self._emit(job)
        return dict(job)

    def finish(self, job_id: str, *, ok: bool, message: str = "", result_url: str = "") -> Optional[dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job["status"] != "running":
                return dict(job) if job else None
            if ok and result_url.startswith("/static/workspace/"):
                job["result_url"] = result_url
            job.update(status="done" if ok else "failed", message=(message or "").strip()[:300], finished_at=_now())
            out = dict(job)
        self._emit(out)
        return out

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
        return [{k: v for k, v in r.items() if k != "owner"} for r in rows[:max(1, limit)]]

    def running_count(self, owner: str) -> int:
        o = (owner or "").strip().lower()
        with self._lock:
            return sum(1 for j in self._jobs.values() if j["owner"] == o and j["status"] == "running")
