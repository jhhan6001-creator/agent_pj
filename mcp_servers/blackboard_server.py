"""Blackboard MCP 서버 (명세서 v0.4 5.2, HTTP 포트 8005).

팀장님 개인 Antigravity App 에서 지금 돌아가는 선행과제를 조회하고, 개인 실험에서 얻은 교훈을
팀 경험 규칙(learned_rules) 승격 대기함에 올리는 도구.

- list_active_projects(include_test) : 진행 중 과제 현황 + 이슈 요약 (기본: 테스트 과제 제외)
- get_project_escalations(id)        : 리뷰 반려/에스컬레이션된 기술 트레이드오프 목록
- propose_learned_rule(...)          : 경험 규칙 승격 대기함(proposed)에 등록 (비슷한 규칙이면 근거 수 +1)
- list_learned_rules(status, domain) : 규칙 목록 조회

v0.62: 목록 도구는 모두 JSON Envelope {"ok","count","items","filters","message"} 로 돌려준다.

SQLite(data/blackboard.db) 를 직접 읽고 쓴다. (WAL 모드라 본체와 동시에 써도 안전)
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.blackboard import Blackboard  # noqa: E402
from core.db_utils import is_test_env  # noqa: E402
from core.mcp_response import guarded_sync  # noqa: E402
from core.config import Settings, load_settings  # noqa: E402
from core.telemetry import RULE_DOMAINS, Telemetry  # noqa: E402

PHASE_LABELS = {"ideation": "발의", "poc_proposal": "PoC 제안/PPT", "proto_plan": "상세설계(Stage 2)",
                "execution": "실행"}


def project_signal(project: Any, run: Optional[dict[str, Any]], events: list[dict[str, Any]]) -> str:
    """신호등: ok(정상) | review_rejected(리뷰 수정 중) | gate_waiting(팀장 승인/판단 대기)."""
    gate = project.pending_human_gate
    if gate and gate.get("kind") != "stage_input":
        return "gate_waiting"
    if run and run.get("status") in ("running", "error"):
        if run.get("status") == "error" or any(e["status"] in ("rejected", "failed") for e in events):
            return "review_rejected"
    return "ok"


class BlackboardService:
    def __init__(self, settings: Settings, bb: Optional[Blackboard] = None, telemetry: Optional[Telemetry] = None):
        self.settings = settings
        settings.ensure_dirs()
        self.bb = bb or Blackboard(settings.db_path, settings.workspace_dir)
        self.telemetry = telemetry or Telemetry(settings.db_path)

    def list_active_projects(self, include_test: Optional[bool] = None) -> list[dict[str, Any]]:
        """include_test: None 이면 RD_AX_ENV=test 일 때만 테스트 과제 포함."""
        if include_test is None:
            include_test = is_test_env()
        out = []
        for row in self.bb.list_project_rows(include_test=include_test):
            project, updated = row["project"], row["updated_at"]
            run = self.telemetry.latest_run(project.project_id)
            events = self.telemetry.list_events(project.project_id, run_id=run["run_id"], limit=300) if run else []
            rejected = [e for e in events if e["status"] in ("rejected", "escalated") and e["agent_id"] != "reviewer"]
            gate = project.pending_human_gate or {}
            issues = []
            for esc in gate.get("escalations", []):
                issues += [i.get("description", "") for i in esc.get("issues", [])[:2]]
            issues += [e["message"] for e in rejected[-3:]]
            out.append({
                "project_id": project.project_id,
                "release": project.release.model_dump() if project.release else None,
                "project_name": project.project_name,
                "phase": project.phase,
                "phase_label": PHASE_LABELS.get(project.phase, project.phase),
                "signal": project_signal(project, run, events),
                "gate_kind": gate.get("kind", ""),
                "charter": project.charter.model_dump(),
                # v0.62: 오케스트레이터가 원자적으로 기록한 projects.latest_* 컬럼 (없으면 실행 기록으로 보충)
                "latest_intent": row["latest_intent"] or (run["intent"] if run else ""),
                "latest_run_id": row["latest_run_id"] or (run["run_id"] if run else ""),
                "latest_run_status": row["latest_run_status"] or (run["status"] if run else ""),
                "latest_run_updated_at": row["latest_run_updated_at"],
                "is_test": row["is_test"],
                "thread_id": gate.get("thread_id") or (run["thread_id"] if run else ""),
                "issues": [i for i in issues if i][:5],
                "updated_at": updated,
            })
        return out

    def get_project_escalations(self, project_id: str) -> list[dict[str, Any]]:
        project = self.bb.get_project(project_id)
        out: list[dict[str, Any]] = []
        gate = project.pending_human_gate or {}
        for esc in gate.get("escalations", []):
            out.append({"source": "pending_gate", "agent_id": esc.get("agent_id"), "task_id": esc.get("task_id"),
                        "artifact_id": esc.get("artifact_id"), "issues": esc.get("issues", []), "status": "escalated"})
        for ev in self.telemetry.list_events(project_id, limit=500):
            if ev["agent_id"] == "reviewer" and ev["status"] in ("rejected", "escalated"):
                out.append({"source": "review_log", "run_id": ev["run_id"], "task_id": ev["task_id"],
                            "artifact_id": ev["data"].get("artifact_id", ""), "status": ev["status"],
                            "reviewer_model": ev["data"].get("reviewer_model", ""),
                            "issues": ev["data"].get("issues", []), "created_at": ev["created_at"]})
        return out

    def propose_learned_rule(self, domain: str, rule_text: str, source_project_id: str = "",
                             source_run_id: str = "") -> dict[str, Any]:
        if domain not in RULE_DOMAINS:
            domain = "general"
        return self.telemetry.propose_rule(domain, rule_text, source_project_id, source_run_id)

    def list_learned_rules(self, status: Optional[str] = None, domain: Optional[str] = None) -> list[dict[str, Any]]:
        return self.telemetry.list_rules(status or None, domain or None)


_service: Optional[BlackboardService] = None


def get_service() -> BlackboardService:
    global _service
    if _service is None:
        _service = BlackboardService(load_settings())
    return _service


def set_service(service: Optional[BlackboardService]) -> None:
    global _service
    _service = service


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-blackboard")

    @mcp.tool
    def list_active_projects(include_test: bool = False) -> dict:
        """현재 진행 중인 모든 선행과제의 단계, 신호등(ok/gate_waiting), PoC 헌장, 최근 이슈 요약,
        latest_run_id / latest_intent / latest_run_status. include_test=false(기본)면 테스트·목업 과제는 제외.
        반환: {"ok", "count", "items": [...], "filters", "message"}"""
        return guarded_sync("BLACKBOARD_UNAVAILABLE", {"include_test": include_test},
                            lambda: get_service().list_active_projects(include_test or is_test_env()))

    @mcp.tool
    def get_project_escalations(project_id: str) -> dict:
        """리뷰어에서 반려되거나 팀장 판단으로 에스컬레이션된 기술 트레이드오프 목록 (Envelope)."""
        return guarded_sync("BLACKBOARD_UNAVAILABLE", {"project_id": project_id},
                            lambda: get_service().get_project_escalations(project_id))

    @mcp.tool
    def propose_learned_rule(domain: str, rule_text: str, source_project_id: str = "") -> dict:
        """개인 실험에서 얻은 교훈을 팀 경험 규칙 승격 대기함(proposed)에 등록한다. 비슷한 규칙이 이미 있으면
        새로 만들지 않고 근거 수(evidence_count)를 1 올린다. domain: general | hw | fw | me | regulatory.
        대시보드에서 팀장이 승인하면 에이전트 프롬프트의 [팀 누적 경험 규칙]에 주입된다."""
        return get_service().propose_learned_rule(domain, rule_text, source_project_id)

    @mcp.tool
    def list_learned_rules(status: str = "", domain: str = "") -> dict:
        """팀 경험 규칙 목록 (Envelope, 근거 많은 순). status: proposed | approved | archived (pending 은 proposed 와 같음,
        비우면 전체), domain: general | hw | fw | me | regulatory (비우면 전체)."""
        return guarded_sync("BLACKBOARD_UNAVAILABLE", {"status": status, "domain": domain},
                            lambda: get_service().list_learned_rules(status or None, domain or None))

    return mcp


mcp = build_server()


if __name__ == "__main__":
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8005)
