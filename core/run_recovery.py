"""Engine 4.10.0 · 멈춘 실행을 다시 이어 가기 위한 판정과 새 계획 미리보기.

- 작업 GPS 가 보여 줄 사실(실패한 직군 · 원인 · 남은 결과 · 다음 행동)은 서버가 만든다. 화면은 글자 모양으로 추정하지 않는다.
- 계획의 한글이 깨졌으면 저장된 계획으로는 다시 실행할 수 없다. 입력 원문으로 계획을 새로 세우고 사람이 확인한 뒤 실행한다.
- 이전 실행에서 통과한 결과는 지우지 않지만 「검토 대상(원문 대조 필요)」이며, 새 계획의 완료 단계로 자동으로 넣지 않는다.
"""
from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Callable, Optional

from agents.registry import AGENT_SPECS

from .text_integrity import garbled_in, plan_damage

FAILED = ("failed", "escalated")
RETRYABLE = ("error", "cancelled", "blocked", "interrupted", "failed")
PREVIEW_TTL_S = 60 * 60


def damage_message() -> str:
    return ("⛔ 저장된 계획의 한글이 깨져 이 계획으로는 다시 실행할 수 없습니다. AI를 호출하지 않았습니다.\n"
            "대시보드 과제 화면의 작업 GPS에서 입력 원문을 확인하고 「새 계획 미리보기」를 누르세요.")


def stored_plan(run: dict[str, Any]) -> tuple[dict[str, Any], list[str], str]:
    """실행 기록의 계획 · 첨부 · 입력 원문. 원문은 4.10.0 이전 기록에 없다."""
    raw = dict(run.get("plan") or {})
    attachments = [a for a in raw.pop("_attachments", []) or [] if isinstance(a, str)]
    return raw, attachments, str(raw.pop("_request", "") or "")


def run_request(bb: Any, run: dict[str, Any]) -> dict[str, str]:
    """이 실행을 시작한 요청. 이전 기록은 같은 스레드에서 실행 직전에 남은 사람의 말을 찾고, 그렇게 찾았다고 알린다."""
    text = stored_plan(run)[2]
    if text:
        return {"text": text, "source": "recorded"}
    thread = run.get("thread_id") or ""
    if not thread:
        return {"text": "", "source": ""}
    rows = [r for r in bb.recent_events(run["project_id"], thread, limit=50) if r["created_at"] <= run["started_at"]]
    return {"text": rows[-1]["message"], "source": "thread"} if rows else {"text": "", "source": ""}


def failure_kind(error: str) -> str:
    """빈 답 · 형식 오류 · 한글 깨짐 · 시간 초과를 나눈다. 구독 만료나 한도로 단정하지 않는다."""
    e = (error or "").lower()
    if "한글이 깨" in e:
        return "garbled"
    if "답변을 받지 못" in e:
        return "empty"
    if "형식" in e and "읽지 못" in e:
        return "format"
    if "시간" in e and ("초과" in e or "안에" in e) or "timeout" in e or "timed out" in e:
        return "timeout"
    return "other"


def _label(agent_id: str) -> str:
    spec = AGENT_SPECS.get(agent_id)
    return spec.display_name if spec else {"router": "요청 분석", "reviewer": "검토"}.get(agent_id, agent_id)


def run_health(run: dict[str, Any], events: list[dict[str, Any]], *, bb: Any, friendly: Callable[[str], str],
               busy: bool = False, hidden: Callable[[str], bool] = lambda _aid: False,
               with_content: bool = True) -> dict[str, Any]:
    raw, _attachments, request = stored_plan(run)
    damage = plan_damage(raw, request)
    damaged = bool(raw.get("_unreadable")) or (damage["damaged"] and not damage["request_damaged"])
    latest: dict[str, dict[str, Any]] = {}
    passed: dict[str, dict[str, Any]] = {}
    for ev in events:  # 시간순
        key = ev.get("task_id") or ev["agent_id"]
        if ev["agent_id"] in ("reviewer", "human_gate"):
            continue
        latest[key] = ev
        if ev["status"] == "passed" and (ev.get("data") or {}).get("artifact_id"):
            passed[key] = ev
    failed = [{"task_id": ev.get("task_id") or "", "agent_id": ev["agent_id"], "label": _label(ev["agent_id"]),
               "kind": failure_kind(ev.get("message") or ""), "reason": friendly(ev.get("message") or "")}
              for ev in latest.values() if ev["status"] in FAILED]
    preserved = []
    for key, ev in passed.items():
        aid = ev["data"]["artifact_id"]
        art = bb.get_artifact(aid)
        if art is None or art.status not in ("verified", "approved") or hidden(aid):
            continue
        # 계획이 깨졌으면 그 지시를 받은 결과의 근거를 확인할 수 없다. 결과 글 자체가 깨졌는지도 따로 본다.
        check = damaged or garbled_in(art.summary.model_dump(mode="json"))
        preserved.append({"task_id": key, "label": _label(ev["agent_id"]), "artifact_id": aid,
                          "title": art.summary.headline if with_content else "", "status": art.status,
                          "needs_check": check})
    stopped = run["status"] in RETRYABLE
    out: dict[str, Any] = {
        "run_id": run["run_id"], "status": run["status"], "damaged": damaged, "failed": failed, "preserved": preserved,
        "can_retry": stopped and not damaged and not busy, "can_preview": damaged and not busy,
        "retry_blocked": "계획의 한글이 손상되어 이전 지시로 재시도할 수 없습니다." if damaged else "",
    }
    if with_content and damaged:
        out["request"] = run_request(bb, run)
    return out


class PlanPreviews:
    """새 계획 미리보기 보관함 (메모리). 서버가 다시 켜지면 사라지며, 그때는 다시 만든다."""

    def __init__(self, notify: Optional[Callable[[dict[str, Any]], None]] = None) -> None:
        self._items: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._notify = notify

    def start(self, project_id: str, run_id: str) -> tuple[dict[str, Any], bool]:
        """같은 실행의 미리보기를 이미 만드는 중이면 그것을 돌려준다 (두 번 눌러도 모델 호출은 한 번)."""
        with self._lock:
            now = time.time()
            self._items = {k: v for k, v in self._items.items() if now - v["at"] < PREVIEW_TTL_S}
            for v in self._items.values():
                if v["project_id"] == project_id and v["run_id"] == run_id and v["status"] == "running":
                    return dict(v), False
            item = {"preview_id": uuid.uuid4().hex, "project_id": project_id, "run_id": run_id, "status": "running",
                    "message": "", "at": now}
            self._items[item["preview_id"]] = item
            return dict(item), True

    def _finish(self, preview_id: str, **values: Any) -> None:
        with self._lock:
            item = self._items.get(preview_id)
            if item is None:
                return
            item.update(values, at=time.time())
            project_id = item["project_id"]
        if self._notify:
            self._notify({"type": "plan_preview", "project_id": project_id, "preview_id": preview_id,
                          "status": values["status"]})

    def ready(self, preview_id: str, plan: Any, event: Any, usage: dict[str, Any]) -> None:
        self._finish(preview_id, status="ready", plan=plan, event=event, usage=usage)

    def fail(self, preview_id: str, message: str) -> None:
        self._finish(preview_id, status="failed", message=message)

    def view(self, project_id: str, preview_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            item = self._items.get(preview_id)
            if item is None or item["project_id"] != project_id:
                return None
            item = dict(item)
        out = {k: item[k] for k in ("preview_id", "run_id", "status", "message")}
        plan = item.get("plan")
        if plan is not None:
            names = {t.task_id: _label(t.agent_id) for t in plan.subtasks}
            out.update(summary=plan.intent_summary, request=item["event"].message,
                       answer=plan.direct_answer or "\n".join(plan.clarification_questions) if not plan.subtasks else "",
                       steps=[{"task_id": t.task_id, "label": names[t.task_id], "instruction": t.instruction,
                               "after": [names[d] for d in t.depends_on if d in names]} for t in plan.subtasks])
        return out

    def take(self, project_id: str, preview_id: str) -> Optional[tuple[Any, Any, dict[str, Any]]]:
        """실행은 한 번만. 두 번 누른 요청은 두 번째에 None."""
        with self._lock:
            item = self._items.get(preview_id)
            if item is None or item["project_id"] != project_id or item["status"] != "ready":
                return None
            del self._items[preview_id]
        return item["plan"], item["event"], item["usage"]
