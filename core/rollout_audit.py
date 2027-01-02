"""Platform 4.93.0 · 전환 전후 대조와 이전 과제 열람 점검 (RD-AX 5.0 작업 단위 14, ADR 095).

통합설계안 v1.2 16.3(기존 자료를 잃지 않는 전환) · 16.4 ①(원래 프로젝트 수 · 최근 승인판 · 열린 승인 · Slack 대상 대응 대조) · ⑥(5.0 자료 보존).

- snapshot(): 과제마다 「지금 읽는 길로 열리는가」와 건수(산출물 · 승인 · 열린 승인 · Slack 연결)를 적는다. 본문 · 제목 · 대화 글은 담지 않는다.
  과제 한 건이 옛 형식이라 읽히지 않으면 그 과제만 「열리지 않음」으로 적고 나머지는 계속 본다(목록 전체가 막히지 않게).
- compare(): 전환 전 · 후 두 기록을 비교한다. 사라진 과제, 새로 열리지 않게 된 과제, 줄어든 건수(과제 · 산출물 · 승인 · 개인방 · 작업 · 초안)를 낸다.
  늘어난 것은 정상이다(새 자료). 어느 것도 고치지 않는다.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from .db_utils import connect

# 건수를 대조할 표. 5.0 에서 생긴 개인 자료도 전환 · 복귀로 줄어들면 안 된다
TABLES = ("projects", "artifacts", "events_log", "me_rooms", "me_turns", "me_memories", "job_refs", "edit_drafts",
          "copilot_memories", "baselines", "baseline_items")
AUDIT_VERSION = 1


def _has(conn: Any, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _audit_viewer(engine: Any) -> Any:
    """현황 조회가 실제로 열리는지 보려는 점검용 조회자. 모든 과제를 볼 수 있지만 쓰기 권한은 없다(읽는 함수만 부른다)."""
    from .project_status import Viewer

    ctx = SimpleNamespace(active=True, role="lead", email="", permissions={}, can=lambda _k: True)
    return Viewer(ctx=ctx, account="rollout_audit", can_view=lambda _pid: True, email="", via="web")


def _project_check(engine: Any, conn: Any, row: Any, viewer: Any) -> dict[str, Any]:
    from .schemas import ProjectBlackboard

    pid = row["project_id"]
    out: dict[str, Any] = {"project_id": pid, "is_test": bool(row["is_test"]) if "is_test" in row.keys() else False,
                           "updated_at": row["updated_at"], "opens": False, "status_opens": None, "error": ""}
    try:
        project = ProjectBlackboard.model_validate_json(row["data_json"])
        out["opens"] = True
        gate = project.pending_human_gate or {}
        out["gate_open"] = bool(gate)
    except Exception as exc:  # noqa: BLE001 — 한 과제가 옛 형식이어도 나머지는 본다
        out["error"] = type(exc).__name__
        return out
    a = conn.execute("SELECT COUNT(*) AS n, SUM(status='approved') AS ap, MAX(version) AS v FROM artifacts WHERE project_id=?",
                     (pid,)).fetchone()
    out.update(artifacts=int(a["n"] or 0), approved=int(a["ap"] or 0), latest_version=int(a["v"] or 0))
    try:
        meta = engine.ax.project_meta(pid)
        out["slack_linked"] = bool(meta.get("thread_ts") or meta.get("main_channel_id"))
    except Exception:  # noqa: BLE001
        out["slack_linked"] = None
    try:
        from .project_status import status_for

        out["status_opens"] = status_for(engine, pid, viewer) is not None
    except Exception as exc:  # noqa: BLE001
        out["status_opens"] = False
        out["error"] = f"status:{type(exc).__name__}"
    return out


def snapshot(engine: Any) -> dict[str, Any]:
    with closing(connect(engine.settings.db_path)) as conn:
        counts = {t: int(conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"]) for t in TABLES if _has(conn, t)}
        projects: list[dict[str, Any]] = []
        if _has(conn, "projects"):
            viewer = _audit_viewer(engine)
            for row in conn.execute("SELECT * FROM projects ORDER BY project_id").fetchall():
                projects.append(_project_check(engine, conn, row, viewer))
    opens = sum(1 for p in projects if p["opens"] and p["status_opens"] is not False)
    return {"audit_version": AUDIT_VERSION, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": counts, "projects": projects,
            "summary": {"projects": len(projects), "open": opens, "not_open": len(projects) - opens,
                        "gates_open": sum(1 for p in projects if p.get("gate_open")),
                        "approved": sum(p.get("approved", 0) for p in projects),
                        "slack_linked": sum(1 for p in projects if p.get("slack_linked"))}}


def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    b = {p["project_id"]: p for p in before.get("projects", [])}
    a = {p["project_id"]: p for p in after.get("projects", [])}
    gone = sorted(set(b) - set(a))
    broke = sorted(pid for pid in set(b) & set(a)
                   if (b[pid]["opens"] and not a[pid]["opens"]) or (b[pid].get("status_opens") and a[pid].get("status_opens") is False))
    fewer = []
    for pid in sorted(set(b) & set(a)):
        for k in ("artifacts", "approved"):
            if a[pid].get(k, 0) < b[pid].get(k, 0):
                fewer.append({"project_id": pid, "field": k, "before": b[pid][k], "after": a[pid].get(k, 0)})
        if b[pid].get("slack_linked") and a[pid].get("slack_linked") is False:
            fewer.append({"project_id": pid, "field": "slack_linked", "before": True, "after": False})
    drops = [{"table": t, "before": n, "after": after.get("counts", {}).get(t, 0)}
             for t, n in before.get("counts", {}).items() if after.get("counts", {}).get(t, 0) < n]
    return {"ok": not (gone or broke or fewer or drops), "gone": gone, "not_open_now": broke, "fewer": fewer, "count_drops": drops,
            "before": before.get("summary", {}), "after": after.get("summary", {})}


def safe_snapshot(engine: Any) -> dict[str, Any]:
    try:
        return snapshot(engine)
    except sqlite3.Error as exc:
        return {"audit_version": AUDIT_VERSION, "error": type(exc).__name__, "counts": {}, "projects": [], "summary": {}}
