"""FastAPI Control Plane (명세서 v0.4 4.3 + v0.5 보안/헬스체크).

- REST API  : /api/...  (과제 관제, 흐름도, 스펙 비교, 산출물, 승인, 헌장, RAG 문서, 경험 규칙, 비용)
- WebSocket : /ws/events (EventBus 실시간 스트리밍)
- 정적 파일 : /static/workspace/... (workspace/ 의 PPT PNG·pptx·xlsx), / (dashboard/dist React 빌드)

Slack 과 양방향: 대시보드에서 승인/헌장 수정 시 notifier(SlackAdapter)로 해당 채널 스레드에 알림을 보낸다.

v0.5: 127.0.0.1 바인딩 고정, Cloudflare Access 이메일 검증(core/security.py), 실행 계열 POST 분당 제한,
      GET /health (scripts/supervisor.py 감시용).
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hashlib
import hmac
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Protocol
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.requests import HTTPConnection
from pydantic import BaseModel, Field

from agents.registry import AGENT_SPECS, deck_path_for
from mcp_servers.artifact_curator_server import ArtifactCuratorService
from mcp_servers.blackboard_server import BlackboardService
from mcp_servers.meeting_milestone_server import MeetingMilestoneService
from core.rag_admin import RagAdminService

from . import change_log, data_scope, decision_once, edit_conflict
from . import request_numbers
from .project_status import can_view_rule, open_bottlenecks
from .versions import CURRENT, PLATFORM
from .blackboard import CHARTER_LABELS, safe_name
from .project_names import display_name, looks_like_id
from .connect_devices import install_connect_routes
from .action_policy import feature_mode as commitment_mode

# Platform 4.3.0: 제안 응답. 실행 · 무시(불필요)만 유형 가중치를 바꾸고, 나머지는 기록 · 노출 조정에만 쓴다
FEEDBACK_WEIGHTED = {"executed": "executed", "dismissed": "dismissed", "not_needed": "dismissed"}
FEEDBACK_NEUTRAL = frozenset({"opened", "failed", "cancelled", "later", "morning", "already_done", "not_mine"})
from .annual_plan import build_annual
from .morning_desk import build_morning_desk
from .ui_prefs import install_ui_prefs_routes
from .config import PROJECT_ROOT
from .db_utils import is_test_env
from .mcp_client import SERVERS, port_open, server_port
from .ops_store import LIBRARY_GROUPS, ROLE_LABELS, OpsStore, library_group
from .rbac import LOCKED as RBAC_LOCKED, PERMISSION_LABELS, RBAC, UserContext
from .fts_index import Viewer as SearchViewer
from .reference_vault import ReferenceVault, VaultError
from .security import (CloudflareAccessMiddleware, RateLimiter, audit_log, build_verifier, limiter_key,
                       request_user)
from .collab_requests import AmbiguousAssignee, CollabConflict
from .run_recovery import run_health, run_request
from .engine import CharterConflict, PptTargetMismatch, changed_slide_numbers, check_ppt_target, friendly_error, load_deck, Engine, EngineResult, format_result
from .mail_client import MailAttachmentError, MailInactiveRecipients, MailResultUnknown
from .gates import gate_question, gate_words
from .notify_outbox import public as outbox_public
from .personal_notices import KINDS as NOTICE_KINDS, public as notice_public
from .slack_blocks import render_notices
from . import slack_actions
from .slack_mapping import build_mapping_report
from .llm_clients import set_requester
from .bottlenecks import CATEGORY_LABELS as BN_CATEGORY_LABELS, _span_end as bn_span_end, inline_tag as bottleneck_inline_tag, parse_bottleneck_report
from .tracks import TRACKS, get_track
from .reviewer import _to_number
from .schemas import Actor, IncomingEvent, SlideDeckSpec

log = logging.getLogger("rdax.api")

DIST_DIR = PROJECT_ROOT / "dashboard" / "dist"
# Platform 1.24.0: Vite 가 붙이는 8자 내용 해시 (예: index-Bk3x_9aQ.js)
HASHED_ASSET = re.compile(r"-[A-Za-z0-9_-]{8}\.(?:js|css|woff2?|webp|png|jpe?g|svg)$")
NODE_LABELS = {"router": "Router", "reviewer": "Reviewer", "human_gate": "Human Gate"}
SQUAD = {"researcher": "A", "strategist": "A", "planner": "A",
         "hw_eng": "B", "fw_eng": "B", "me_eng": "B", "pmo_wbs": "C", "ppt_builder": "C"}


class Notifier(Protocol):
    """Slack 알림 인터페이스 (adapters.slack_app.SlackAdapter 가 구현)."""

    def can_notify(self, project_id: str, thread_id: str) -> bool: ...
    async def notify(self, project_id: str, thread_id: str, text: str) -> None: ...
    def progress_for(self, project_id: str, thread_id: str) -> Any: ...
    async def post_engine_result(self, project_id: str, thread_id: str, result: EngineResult) -> None: ...
    async def close_gate_message(self, project_id: str, gate: dict[str, Any], label: str) -> None: ...


VERSION = PLATFORM
WORKER_BRIDGE_PREFIX = "/api/worker/"
WORKER_PATH = "/ws/worker"  # v0.85: 팀원 PC 워커는 Cloudflare 로그인 대신 개인 토큰으로 인증 (Bearer)
MCP_PREFIX = "/mcp"  # v0.8: 팀원 MCP 는 Cloudflare Access 대신 개인 X-User-Token 으로 인증


async def slack_connected(notifier: Any) -> bool:
    """Slack Socket Mode 연결 상태 (notifier 에 is_connected 가 없으면 존재 여부로 판단)."""
    if notifier is None:
        return False
    fn = getattr(notifier, "is_connected", None)
    if fn is None:
        return True
    try:
        res = fn()
        if asyncio.iscoroutine(res):
            res = await asyncio.wait_for(res, 2)
        return bool(res)
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- 요청 본문
class CharterBody(BaseModel):
    core_hypothesis: Optional[str] = None
    success_kpis: Optional[dict[str, Any]] = None
    proto_budget_krw: Optional[int] = None
    target_demo_weeks: Optional[int] = None
    regulatory_boundary: Optional[str] = None
    # Platform 1.21: 편집을 시작할 때 읽은 값. 같은 항목을 다른 사람이 먼저 바꾸면 409(현재 값 / 내 입력).
    base: Optional[dict[str, Any]] = None


class BottleneckBody(BaseModel):
    project_id: Optional[str] = None
    title: Optional[str] = None
    category: Optional[str] = None
    counterparty: Optional[str] = None
    impact_summary: Optional[str] = None
    owner_email: Optional[str] = None
    expected_resolve_date: Optional[str] = None
    milestone_id: Optional[str] = None
    reported_at: Optional[str] = None
    status: Optional[str] = None
    resolution_note: Optional[str] = None


class ParseBody(BaseModel):
    text: str = ""


class RuleEditBody(BaseModel):
    domain: Optional[str] = None
    rule_text: Optional[str] = None


class WorkerPrefBody(BaseModel):
    preferred_engine: Optional[str] = None
    enabled: Optional[bool] = None


class AiAuthStartBody(BaseModel):
    engine: str


class AiAuthCodeBody(BaseModel):
    code: str


class PlanPreviewBody(BaseModel):
    message: str = Field(default="", max_length=8000)


class CommandBody(BaseModel):
    message: str
    project_name: Optional[str] = None
    request_id: Optional[str] = None  # Platform 4.79.0: 요청 번호(헤더 X-Request-Id 가 먼저, ADR 079)


class QuickAskBody(BaseModel):
    q: str
    project_id: Optional[str] = None


class FeedbackBody(BaseModel):
    feedback: str = ""
    run_id: str = ""  # 5.0 단위 16: 화면이 본 게이트 표식. 다르면 이미 처리된 결정으로 본다


class GateBody(BaseModel):
    run_id: str = ""


class MilestoneBody(BaseModel):
    item_type: str = "milestone"
    project_id: str = ""
    title: Optional[str] = None
    owner_discipline: Optional[str] = None
    attendees: Optional[list[str]] = None
    due_date: Optional[str] = None
    status: Optional[str] = None
    agenda_or_notes: Optional[str] = None
    owner_email: Optional[str] = None  # Platform 1.9.0 담당자


class OwnerBody(BaseModel):
    owner_email: str = ""


class ShareBody(BaseModel):
    artifact_ids: list[str]
    share_title: str = ""
    include_summary: bool = True
    expire_days: int = 7


class ArtifactMetaBody(BaseModel):
    sub_category: Optional[str] = None
    visibility: Optional[str] = None


class ChunkBody(BaseModel):
    corrected_text: str


class RagActionBody(BaseModel):
    action: str


class CategoryBody(BaseModel):
    category: str


class ApprovalBody(BaseModel):
    required: bool


class UserBody(BaseModel):
    slack_user_id: Optional[str] = None
    display_name: Optional[str] = None
    discipline: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None


class PrivateBody(BaseModel):
    is_private: bool


class PromoteBody(BaseModel):
    track_type: str = ""
    run_research: bool = True
    project_code: str = ""                       # v0.8: 발의 모달에서 고친 과제 코드 (비우면 자동 EZT-26-NN)
    brief_updates: dict[str, Any] = {}           # v0.8: 발의 모달에서 고친 개요서 항목 (title, necessity, ...)


BRIEF_EDITABLE = ("title", "necessity", "background", "core_technologies", "materials_parts", "equipment",
                  "total_weeks", "evidence", "work_packages", "track_reason")


def clean_brief_updates(updates: dict[str, Any]) -> dict[str, Any]:
    """발의 모달에서 고칠 수 있는 개요서 항목만 (문자열 길이 제한)."""
    out: dict[str, Any] = {}
    for k, v in (updates or {}).items():
        if k not in BRIEF_EDITABLE:
            continue
        if isinstance(v, str):
            out[k] = v.strip()[:4000]
        elif k == "total_weeks":
            try:
                out[k] = max(1, min(int(v), 260))
            except (TypeError, ValueError):
                continue
        elif isinstance(v, list):
            out[k] = v[:30]
    return out


class CredentialBody(BaseModel):
    provider: str
    api_key: str = ""
    preferred_model: Optional[str] = None
    is_active: Optional[bool] = None


class IdeaBody(BaseModel):
    name: str
    note: str = ""


class NoteBody(BaseModel):
    """v0.91 모바일 빠른 입력: 아이디어방 메모 · 결과 PPT 슬라이드 보완 메모."""
    text: str
    post_to_slack: bool = True


class SlideNoteBody(NoteBody):
    """Platform 1.22.0: 슬라이드 메모에 판본 · 대상 장 식별 정보를 함께 보낸다."""
    artifact_id: str = ""
    slide_title: str = ""


class RenameBody(BaseModel):
    """1.11.0 과제 이름 고치기."""
    name: str = Field(min_length=1, max_length=80)


class PhotoBody(BaseModel):
    """Platform 1.7.0 모바일 현장 사진: 브라우저에서 줄인 JPEG/PNG data URL + 설명."""
    name: str = "photo.jpg"
    data_url: str
    caption: str = ""
    post_to_slack: bool = True
    client_request_id: str = ""  # Platform 1.22.0: 전송 시도별 고유 번호(통신 재시도 중복 제거)


PHOTO_MAX_BYTES = 3 * 1024 * 1024
PHOTO_TYPES = {"data:image/jpeg;base64,": (b"\xff\xd8\xff", "jpg"), "data:image/png;base64,": (b"\x89PNG\r\n\x1a\n", "png")}


class TokenBody(BaseModel):
    label: str = ""


class ExternalCommitBody(BaseModel):
    stage: str = "research"
    title: str
    content_md: str
    post_to_slack: bool = True
    client: str = ""


class KickoffBody(BaseModel):
    """v3.1 새 과제 킥오프: 과제명 · 목적 + 최종 산출물 계약."""
    name: str
    purpose: str = ""
    deliverable_kind: str = "intangible"
    final_deliverable: str
    target_date: str = ""
    references: str = ""


class LifecycleBody(BaseModel):
    lifecycle_stage: str


class GoldenBody(BaseModel):
    key_lessons: str = ""


class RuleBody(BaseModel):
    domain: str = "general"
    rule_text: str
    source_project_id: str = ""


# ---------------------------------------------------------------- 스펙 비교
_COST = re.compile(r"(cost|비용|예산|budget|bom|krw|원가|금액)", re.I)
_WEEKS = re.compile(r"(week|주차|주$|_주|기간|일정|schedule|duration|개발기간)", re.I)
_NUM_UNIT = re.compile(r"^\s*([-+]?\d[\d,]*(?:\.\d+)?)\s*(억|천만|백만|만)?\s*(원|주|weeks?|w)?\s*$", re.I)


def parse_number(value: Any) -> Optional[float]:
    n = _to_number(value)
    if n is not None:
        return n
    if isinstance(value, str):
        m = _NUM_UNIT.match(value)
        if m:
            num = float(m.group(1).replace(",", ""))
            mult = {"억": 1e8, "천만": 1e7, "백만": 1e6, "만": 1e4}.get(m.group(2) or "", 1)
            return num * mult
    return None


def _norm(text: str) -> str:
    return re.sub(r"[\s_\-()/%]+", "", str(text)).lower()


def spec_diff(charter: Any, cards: dict[str, Any], authors: dict[str, str]) -> dict[str, Any]:
    """PoCCharter 목표치 vs 에이전트 SummaryCard.key_metrics 비교 (OK | WARNING | CONFLICT).
    ratio(추정 ÷ 목표)는 둘 다 수로 읽힐 때만 채운다. 화면은 이 값으로 모든 목표를 한 기준선에 맞춰 그린다."""
    rows: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []
    budget = charter.proto_budget_krw
    weeks = charter.target_demo_weeks
    kpis = {k: v for k, v in (charter.success_kpis or {}).items()}
    for art_type, card in cards.items():
        for name, value in (card.key_metrics or {}).items():
            num = parse_number(value)
            row = {"artifact_type": art_type, "agent": authors.get(art_type, art_type), "metric": name,
                   "estimate": value, "target": None, "target_label": "", "status": "OK", "note": "", "ratio": None}
            if budget and _COST.search(name) and num is not None and num >= 1000:
                row.update(target=budget, target_label="시제품 예산(원)", ratio=round(num / budget, 4))
                if num > budget * 1.3:
                    row.update(status="CONFLICT", note=f"예산 {num / budget * 100 - 100:.0f}% 초과")
                elif num > budget:
                    row.update(status="WARNING", note=f"예산 {num / budget * 100 - 100:.0f}% 초과 (허용 30% 이내)")
                rows.append(row)
                continue
            if weeks and _WEEKS.search(name) and num is not None and 0 < num < 520:
                row.update(target=weeks, target_label="시연 목표(주)", ratio=round(num / weeks, 4))
                if num > weeks * 1.25:
                    row.update(status="CONFLICT", note=f"{num - weeks:.0f}주 지연")
                elif num > weeks:
                    row.update(status="WARNING", note=f"{num - weeks:.0f}주 지연")
                rows.append(row)
                continue
            kpi_key = next((k for k in kpis if _norm(k) and (_norm(k) in _norm(name) or _norm(name) in _norm(k))), None)
            if kpi_key is not None:
                target = kpis[kpi_key]
                row.update(target=target, target_label=f"KPI: {kpi_key}")
                tnum = parse_number(target)
                if tnum is not None and num is not None:
                    if tnum > 0 and num >= 0:
                        row["ratio"] = round(num / tnum, 4)
                    if tnum and abs(num - tnum) / abs(tnum) > 0.2:
                        row.update(status="WARNING", note="목표와 20% 이상 차이 (방향 확인 필요)")
                elif str(target).strip() != str(value).strip():
                    row.update(status="WARNING", note="목표와 표현이 다름")
                rows.append(row)
                continue
            others.append(row)
    summary = {s: sum(1 for r in rows if r["status"] == s) for s in ("OK", "WARNING", "CONFLICT")}
    return {"charter": charter.model_dump(), "rows": rows, "other_metrics": others, "summary": summary}


# ---------------------------------------------------------------- 흐름도
def pipeline_graph(run: Optional[dict[str, Any]], events: list[dict[str, Any]]) -> dict[str, Any]:
    """TaskPlan DAG + 이벤트 → React Flow 노드/엣지 (위치 포함)."""
    if not run:
        return {"run": None, "nodes": [], "edges": [], "events": []}
    plan = {k: v for k, v in run["plan"].items() if k != "_request"}
    subtasks = plan.get("subtasks", [])
    ids = {t["task_id"] for t in subtasks}
    latest: dict[str, dict[str, Any]] = {}
    for ev in events:  # 시간순
        key = ev["task_id"] if ev["agent_id"] not in ("router", "reviewer", "human_gate") else ev["agent_id"]
        latest[key] = ev
    # 승인 후 이어서 실행(라우팅 없음)한 경우 Router 는 이미 끝난 단계로 표시
    if "router" not in latest and events:
        latest["router"] = {"status": "passed", "message": "이전 단계에서 계획됨 (승인 후 이어서 실행)"}
    # 리뷰어는 진행 중인 리뷰가 있으면 reviewing 으로 표시
    if any(latest.get(t["task_id"], {}).get("status") == "reviewing" for t in subtasks):
        latest["reviewer"] = {**latest.get("reviewer", {}), "status": "running"}

    depth: dict[str, int] = {}

    def d(tid: str, seen: frozenset = frozenset()) -> int:
        if tid in depth:
            return depth[tid]
        t = next(x for x in subtasks if x["task_id"] == tid)
        deps = [x for x in t.get("depends_on", []) if x in ids and x not in seen]
        depth[tid] = 1 + max((d(x, seen | {tid}) for x in deps), default=0)
        return depth[tid]

    for t in subtasks:
        d(t["task_id"])
    max_depth = max(depth.values(), default=0)
    col_w, row_h = 260, 120
    nodes: list[dict[str, Any]] = []
    by_col: dict[int, list[dict[str, Any]]] = {}
    for t in subtasks:
        by_col.setdefault(depth[t["task_id"]], []).append(t)
    tallest = max((len(v) for v in by_col.values()), default=1)

    def y_for(i: int, n: int) -> float:
        return (tallest - n) * row_h / 2 + i * row_h

    def node(nid: str, label: str, kind: str, x: float, y: float, extra: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        ev = latest.get(nid, {})
        return {"id": nid, "type": "agent", "position": {"x": x, "y": y},
                "data": {"label": label, "kind": kind, "status": ev.get("status", "idle"),
                         "message": ev.get("message", ""), "event": ev or None, **(extra or {})}}

    mid = y_for(0, 1)
    nodes.append(node("router", "Router", "router", 0, mid))
    for col, ts in sorted(by_col.items()):
        for i, t in enumerate(ts):
            spec = AGENT_SPECS.get(t["agent_id"])
            nodes.append(node(t["task_id"], spec.display_name if spec else t["agent_id"], "agent",
                              col * col_w, y_for(i, len(ts)),
                              {"agent_id": t["agent_id"], "task_id": t["task_id"], "squad": SQUAD.get(t["agent_id"], ""),
                               "instruction": t.get("instruction", ""), "require_llm_review": t.get("require_llm_review")}))
    nodes.append(node("reviewer", "Reviewer", "reviewer", (max_depth + 1) * col_w, mid))
    nodes.append(node("human_gate", "Human Gate", "gate", (max_depth + 2) * col_w, mid))

    edges: list[dict[str, Any]] = []
    has_child = set()
    for t in subtasks:
        deps = [x for x in t.get("depends_on", []) if x in ids]
        for dep in deps:
            edges.append({"id": f"{dep}->{t['task_id']}", "source": dep, "target": t["task_id"]})
            has_child.add(dep)
        if not deps:
            edges.append({"id": f"router->{t['task_id']}", "source": "router", "target": t["task_id"]})
    for t in subtasks:
        if t["task_id"] not in has_child:
            edges.append({"id": f"{t['task_id']}->reviewer", "source": t["task_id"], "target": "reviewer"})
    edges.append({"id": "reviewer->human_gate", "source": "reviewer", "target": "human_gate"})
    for e in edges:
        st = next((n["data"]["status"] for n in nodes if n["id"] == e["source"]), "idle")
        e["animated"] = st in ("running", "reviewing")
    return {"run": {k: v for k, v in run.items() if k != "plan"} | {"plan": plan}, "nodes": nodes, "edges": edges,
            "events": events}


# ---------------------------------------------------------------- v0.6 프로젝트 흐름 바
FLOW_STAGES: list[dict[str, Any]] = [
    {"key": "ideation", "label": "과제 발의", "types": [], "agents": []},
    {"key": "research", "label": "기술/사업 리서치", "types": ["research", "business", "prd"],
     "agents": ["researcher", "strategist", "planner"]},
    {"key": "review", "label": "HW/FW/ME 검토", "types": ["hw", "fw", "me"], "agents": ["hw_eng", "fw_eng", "me_eng"]},
    {"key": "test", "label": "테스트/검증", "types": ["wbs", "detail:test"], "agents": ["pmo_wbs"]},
    {"key": "exec_ppt", "label": "결과 PPT", "types": ["ppt"], "agents": ["ppt_builder"]},
]


def track_flow_stages(track_type: str) -> list[dict[str, Any]]:
    """v0.7: 트랙별 스테퍼 단계 (기구/목업 등 제외 단계는 아예 없다)."""
    from .tracks import get_track

    return [{"key": "ideation" if st.key == "brief" else st.key, "label": st.label, "types": list(st.types),
             "agents": list(st.agents)} for st in get_track(track_type).stages]


def flow_stages(project: Any, artifacts: list[Any], meta: dict[str, dict[str, str]], run: Optional[dict[str, Any]],
                events: list[dict[str, Any]], diff_summary: Optional[dict[str, int]] = None,
                stages: Optional[list[dict[str, Any]]] = None, has_brief: bool = False) -> dict[str, Any]:
    """5단계 가로 흐름: 단계별 상태(done | in_progress | conflict | waiting | todo) + 연결된 세부 산출물."""
    latest_by_agent: dict[str, str] = {}
    for ev in events:  # 시간순
        latest_by_agent[ev["agent_id"]] = ev["status"]
    planned = {t["agent_id"] for t in (run or {}).get("plan", {}).get("subtasks", [])} if run else set()
    gate = project.pending_human_gate or {}
    out = []
    for st in stages or FLOW_STAGES:
        items = []
        for a in artifacts:
            sub = meta.get(a.artifact_id, {}).get("sub_category", "")
            if a.artifact_type in st["types"] or (a.artifact_type == "detail" and "detail:test" in st["types"]
                                                  and library_group(sub) == "test"):
                items.append(a)
        done_items = [a for a in items if a.status in ("verified", "approved")]
        agent_states = [latest_by_agent[ag] for ag in st["agents"] if ag in latest_by_agent]
        if st["key"] == "ideation":
            started = bool(run) or bool(project.charter.core_hypothesis) or bool(artifacts) or has_brief
            status = "done" if started else "todo"
            if latest_by_agent.get("router") == "running":
                status = "in_progress"
            count = 1 if (project.charter.core_hypothesis or has_brief) else 0
        else:
            count = len(items)
            if any(s in ("escalated", "failed") for s in agent_states) or any(a.status == "rejected" for a in items[-3:]):
                status = "conflict"
            elif any(s in ("running", "reviewing", "queued", "rejected") for s in agent_states):
                status = "in_progress"
            elif done_items:
                status = "done"
            elif planned & set(st["agents"]):
                status = "in_progress"
            else:
                status = "todo"
            if st["key"] in ("review", "design") and diff_summary and diff_summary.get("CONFLICT"):
                status = "conflict"
            if st["key"] in ("exec_ppt", "result_ppt") and gate.get("kind") == "ppt_approval":
                status = "waiting"
            if gate.get("kind") == "escalation" and any(
                    e.get("agent_id") in st["agents"] for e in gate.get("escalations", [])):
                status = "conflict"
        out.append({"key": st["key"], "label": st["label"], "status": status, "artifact_count": count,
                    "artifacts": [{"artifact_id": a.artifact_id, "artifact_type": a.artifact_type, "version": a.version,
                                   "status": a.status, "title": a.summary.headline,
                                   "sub_category": meta.get(a.artifact_id, {}).get("sub_category", ""),
                                   "visibility": meta.get(a.artifact_id, {}).get("visibility", "team"),
                                   "created_at": a.created_at.isoformat()} for a in reversed(items)][:20]})
    current = next((i for i, x in enumerate(out) if x["status"] != "done"), len(out) - 1)
    return {"stages": out, "current_index": current, "gate_kind": gate.get("kind", "")}


WEB_ACTIVITY = {
    "승인": "approve", "수정 요청": "override", "지시": "command", "과제 핵심 목표 수정": "override",
    "에이전트 재실행": "override", "새 계획 실행": "command", "작업 중단": "override", "실패 단계부터 재시도": "override",
    "외부 작업 커밋": "file_upload", "병목 보고": "message", "병목 해소": "approve",
    "정식 과제 발의": "approve", "아이디어방 생성": "message", "아이디어방 메모": "message",
    "현장 사진 업로드": "file_upload", "슬라이드 보완 메모": "message", "개요서 갱신": "command",
    "PPT 부분 수정": "command", "긴급업무 등록": "urgent_task", "긴급업무 처리": "urgent_task",
    "마일스톤 등록": "milestone",
    "과제 킥오프": "message", "과제 계획 의견": "message", "과제 계획 확정": "approve", "과제 단계 바통": "approve",  # 3.2.0 이전 기록 호환
    "과제 단계 완료 전환": "approve",
}
_MOBILE_UA_RE = re.compile(r"Mobile|Android|iPhone|iPad", re.I)
COST_FIELDS = ("cost_usd", "input_tokens", "output_tokens")


def strip_costs(ev: dict[str, Any]) -> dict[str, Any]:
    if not any(k in ev for k in COST_FIELDS):
        return ev
    return {k: v for k, v in ev.items() if k not in COST_FIELDS}


# ---------------------------------------------------------------- 앱
def _static_url(engine: Engine, path: Path) -> Optional[str]:
    try:
        rel = path.resolve().relative_to(engine.settings.workspace_dir.resolve())
    except ValueError:
        return None
    return "/static/workspace/" + "/".join(quote(p) for p in rel.parts)


AGENT_GROUPS: list[tuple[str, str, tuple[str, ...]]] = [
    # (표시 이름, 키, 실행 이벤트 agent_id 접두어) — v0.8 에이전트 가동 텔레메트리 행
    ("Lead Researcher", "researcher", ("researcher", "lead_researcher", "sub_", "strategist")),
    ("HW / FW / ME", "engineering", ("hw_eng", "fw_eng", "me_eng", "hw", "fw", "me")),
    ("Reviewer", "reviewer", ("reviewer",)),
    ("PPT Builder", "ppt", ("ppt", "ppt_builder")),
    ("Router · PM", "router", ("router", "pmo", "planner", "human_gate")),
]


def group_agent(agent_id: str) -> str:
    a = (agent_id or "").lower()
    for _label, key, prefixes in AGENT_GROUPS:
        if any(a == p or a.startswith(p) for p in prefixes):
            return key
    return "other"


def agent_telemetry_rows(activity: dict[str, Any], running: dict[str, str]) -> list[dict[str, Any]]:
    """Telemetry.agent_activity → 그룹별 24칸 블록 + 상태(RUN/IDLE/ERR)."""
    hours = activity["hours"]
    groups: dict[str, dict[str, Any]] = {key: {"key": key, "label": label, "hours": [0] * hours, "errors": [0] * hours,
                                               "state": "IDLE", "last_at": "", "started_at": "", "last_message": "",
                                               "agents": []}
                                         for label, key, _ in AGENT_GROUPS}
    for a in activity["agents"]:
        g = groups.get(group_agent(a["agent_id"]))
        if g is None:
            continue
        g["agents"].append(a["agent_id"])
        g["hours"] = [x + y for x, y in zip(g["hours"], a["hours"])]
        g["errors"] = [x + y for x, y in zip(g["errors"], a["errors"])]
        if a["last_at"] > g["last_at"]:
            g.update(last_at=a["last_at"], last_message=a["last_message"])
            live = a["last_run_id"] and running.get(a["last_project_id"]) == a["last_run_id"]
            if a["last_status"] in ("running", "reviewing", "queued") and live:
                g.update(state="RUN", started_at=a["started_at"] or a["last_at"])
            elif a["last_status"] in ("failed", "escalated"):
                g["state"] = "ERR"
            else:
                g["state"] = "IDLE"
    return list(groups.values())


def create_app(engine: Engine, notifier: Optional[Notifier] = None) -> FastAPI:
    # ---- v0.8: 팀원용 원격 HTTP MCP (https://mcp.<도메인>/mcp → 127.0.0.1:8000/mcp)
    from .mcp_gateway import MCPTokenStore, build_mcp_asgi, build_member_mcp

    token_store = MCPTokenStore(engine.settings.db_path)
    member_mcp_holder: dict[str, Any] = {}
    mcp_asgi: Any = None
    try:
        member_mcp_holder["mcp"] = build_member_mcp(
            engine, can_see_project=lambda user, pid: member_mcp_holder["can_see"](user, pid),
            notify=lambda pid, text: member_mcp_holder["notify"](pid, text))
        hosts = [h for h in (re.sub(r"^https?://", "", u).split("/")[0]
                             for u in (engine.settings.public_mcp_url, engine.settings.public_url)) if h]
        mcp_asgi = build_mcp_asgi(member_mcp_holder["mcp"], hosts)
    except Exception:  # noqa: BLE001  fastmcp 버전 문제 등 → 대시보드는 그대로 뜨고 팀원 MCP 만 꺼진다
        log.warning("팀원 MCP 게이트웨이(/mcp)를 만들지 못했습니다.", exc_info=True)
        mcp_asgi = None
    mcp_lifespan = getattr(mcp_asgi, "lifespan", None) if mcp_asgi is not None else None
    hosted_mgr = getattr(engine, "hosted_cli", None)

    @asynccontextmanager
    async def lifespan(app_: FastAPI) -> Any:
        """v0.92: 인증 세션 정리 태스크 + 종료 시 남은 CLI 프로세스 정리 (팀원 MCP lifespan 은 그대로 감싼다)."""
        engine.main_loop = asyncio.get_running_loop()  # 5.0 단위 16: 작업 스레드에서 생긴 Slack 알림을 이 루프에서 보낸다
        sweeper = asyncio.create_task(hosted_mgr.sweeper()) if hosted_mgr is not None else None
        proactive = getattr(engine, "proactive_engine", None)
        if proactive is not None:
            # v4.2: L3 유휴 추론 워커. 개인 PC Connect 유휴 슬롯만 사용하며 팀 공용 API 는 호출하지 않는다.
            def _connect_proactive(*a: Any, **k: Any) -> Any:
                fn = getattr(engine.llm, "connect_proactive", None)
                return fn(*a, **k) if fn is not None else None
            try:
                await proactive.start(try_run_proactive=_connect_proactive, events=getattr(engine, "events", None))
            except Exception:  # noqa: BLE001
                log.warning("능동형 코파일럿 워커 시작 실패", exc_info=True)
        scheduler = getattr(engine, "scheduler", None)
        if scheduler is not None and scheduler.start():  # 4.40.0: 정시 발송 (설정 SCHEDULER_ENABLED)
            log.info("정시 발송 스케줄러 시작")
        installer = getattr(app_.state, "toolchain_installer", None)
        if installer is not None and not settings.is_test_env and not settings.mock_llm \
                and installer.manager.policy()["auto_provision_open_tools"]:
            # 4.28.0: 팀장이 자동 채우기를 켜 두었을 때만. KiCad 처럼 클릭이 필요한 도구는 빠진다.
            try:
                missing = await asyncio.to_thread(installer.missing, approved=False)
                installer.start(missing, approved=False)
            except Exception:  # noqa: BLE001
                log.warning("공학 툴체인 자동 채우기 시작 실패", exc_info=True)
        try:
            if mcp_lifespan is not None:
                async with mcp_lifespan(app_):
                    yield
            else:
                yield
        finally:
            if scheduler is not None:
                try:
                    await scheduler.stop()
                except Exception:  # noqa: BLE001
                    log.warning("정시 발송 스케줄러 정리 실패", exc_info=True)
            if proactive is not None:
                try:
                    await proactive.stop()
                except Exception:  # noqa: BLE001
                    log.warning("능동형 코파일럿 워커 정리 실패", exc_info=True)
            status_store.close()
            if sweeper is not None:
                sweeper.cancel()
            if hosted_mgr is not None:
                try:
                    await hosted_mgr.shutdown()
                except Exception:  # noqa: BLE001
                    log.warning("호스팅 CLI 정리 실패", exc_info=True)

    app = FastAPI(title="rd-ax-core Command Center", version=VERSION, lifespan=lifespan)
    app.state.mcp_tokens = token_store
    app.state.member_mcp = mcp_asgi is not None
    service = BlackboardService(engine.settings, bb=engine.bb, telemetry=engine.telemetry)
    tasks: set[asyncio.Task] = set()
    app.state.engine = engine
    app.state.notifier = notifier
    app.state.tasks = tasks
    app.state.started_at = time.time()
    settings = engine.settings
    # Platform 4.93.0 (5.0 단위 14, ADR 095): 멈춘 기능의 쓰기를 라우트 전에 돌려보낸다. 로그인 확인 안쪽에서 계정을 알고 판정한다
    from .rollout import Paused
    from .rollout_routes import RolloutGate, paused_response

    app.add_middleware(RolloutGate, store_of=lambda: getattr(engine, "rollout", None),
                       who=lambda scope: identity(ctx_of(Request(scope))))
    app.add_exception_handler(Paused, lambda _req, exc: paused_response(exc))
    app.add_middleware(CloudflareAccessMiddleware, required=settings.require_cf_access,
                       verifier=build_verifier(settings.cf_access_team_domain, settings.cf_access_aud),
                       public_prefixes=(("/share/",) if settings.public_share_links else ()) + (MCP_PREFIX, WORKER_PATH, WORKER_BRIDGE_PREFIX))
    limiter = RateLimiter(settings.rate_limit_per_min)
    app.state.limiter = limiter

    # ---- v0.6: 동적 RBAC + 운영 서비스 (MCP 서버와 같은 서비스 클래스를 이 프로세스에서 직접 사용)
    ops: OpsStore = getattr(engine, "ops", None) or OpsStore(settings.db_path)
    rbac = RBAC(settings, ops)
    app.state.rbac = rbac

    # Invalidate only after a successful write. Never publish request bodies, paths or credentials.
    class SettingsEvents:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http" or scope["method"] not in {"PUT", "POST", "PATCH", "DELETE"}:
                return await self.app(scope, receive, send)
            path = scope["path"]
            kind = ""
            shared = False
            if path.startswith("/api/me/connect/"):
                if path.endswith(("/approval", "/priority", "/models", "/route", "/team-engine", "/account")) or scope["method"] == "DELETE":
                    kind = "connect"
            elif path.startswith("/api/me/mail/"):
                if path.startswith(("/api/me/mail/contacts", "/api/me/mail/signature", "/api/me/mail/account")):
                    kind = "mail"
            elif path.startswith(("/api/me/memories/", "/api/me/room-memories")):
                kind = "memory"
            elif path.startswith(("/api/me/ui-prefs", "/api/me/avatar", "/api/me/notify-prefs",
                                  "/api/me/worker", "/api/me/llm", "/api/me/mcp/", "/api/me/ai-auth/",
                                  "/api/weekly/me/ai", "/api/copilot/directives")):
                kind = "ui" if path == "/api/me/ui-prefs" else "account"
            elif path.startswith(("/api/admin/", "/api/rules/")) and scope["method"] != "POST":
                kind, shared = "admin", True
            elif path.startswith("/api/projects/") and path.endswith(("/private", "/name", "/track", "/owner", "/pm", "/rules", "/lifecycle", "/charter")):
                kind, shared = "project", True
            if not kind:
                return await self.app(scope, receive, send)

            async def on_send(message):
                await send(message)
                if message["type"] == "http.response.start" and 200 <= message["status"] < 300:
                    try:
                        event = {"type": "settings_changed", "kind": kind}
                        if not shared:
                            owner = identity(ctx_of(Request(scope)))
                            if not owner:
                                return
                            event["owner"] = owner
                        elif kind == "project":
                            event["project_id"] = path.split("/")[3]
                        engine.events.broadcast(event)
                    except Exception:
                        log.warning("설정 변경 알림 실패", exc_info=True)

            await self.app(scope, receive, on_send)

    app.add_middleware(SettingsEvents)

    class PrivateApiResponses:
        """Platform 4.77.0 (ADR 078): 같은 PC 에서 계정을 바꿔도 앞 사람의 API 응답이 브라우저 캐시 · 뒤로 가기에서 보이지 않게 한다.
        /api/ 응답에 캐시 지시가 없으면 private, no-store 를 붙이고, 있으면 그대로 두되 Vary: Cookie 로 계정(로그인 쿠키)마다 나눈다."""

        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http" or not scope["path"].startswith("/api/"):
                return await self.app(scope, receive, send)

            async def on_send(message):
                if message["type"] == "http.response.start":
                    headers = list(message.get("headers") or [])
                    names = {k.lower() for k, _ in headers}
                    if b"cache-control" not in names:
                        headers.append((b"cache-control", b"private, no-store"))
                    vary = [(i, v) for i, (k, v) in enumerate(headers) if k.lower() == b"vary"]
                    if not vary:
                        headers.append((b"vary", b"Cookie"))
                    elif b"cookie" not in vary[0][1].lower():
                        i, v = vary[0]
                        headers[i] = (b"vary", v + b", Cookie")
                    message = {**message, "headers": headers}
                await send(message)

            await self.app(scope, receive, on_send)

    app.add_middleware(PrivateApiResponses)
    need = rbac.require
    curator = ArtifactCuratorService(settings, bb=engine.bb, ops=ops)
    meetings = MeetingMilestoneService(settings, ops=ops)

    async def _rag_call(tool: str, args: dict[str, Any]) -> Any:
        if engine.mcp is None:
            raise HTTPException(503, "MCP 가 꺼져 있습니다 (MCP_ENABLED=0).")
        return await engine.mcp.call("rag", tool, args)

    rag_admin = RagAdminService(settings, ops=ops, rag_call=_rag_call)

    def ctx_of(request: Request) -> UserContext:
        return rbac.context(request)

    def who_name(request: Request) -> str:
        """기록과 Slack 알림에 쓰는 이름. 등록 전 계정은 다른 사람으로 오해하지 않게 이메일을 그대로 쓴다."""
        ctx = ctx_of(request)
        if ctx.local:  # 서버 PC 에서 바로 연 화면은 LEAD_EMAILS 의 팀장으로 일한다
            return (ops.get_user(identity(ctx)) or {}).get("display_name") or "팀장"
        return (ctx.display_name if ctx.registered else ctx.email) or "이름 없음"

    async def bind_requester(request: HTTPConnection) -> None:
        """v0.8: 대시보드에서 시작한 실행은 그 팀원의 개인 키(BYOK)를 먼저 쓴다.
        async 의존성은 엔드포인트와 같은 작업에서 돌기 때문에 contextvar 가 이후 spawn 한 작업까지 전달된다."""
        path = request.url.path
        if request.scope["type"] != "http" or path.startswith(WORKER_BRIDGE_PREFIX):
            return
        if not path.startswith(("/api/", "/static/workspace/")) and not (path.startswith("/share/") and not settings.public_share_links):
            return
        ctx = ctx_of(request)
        resolved_id = identity(ctx) or (ctx.email or "")
        if resolved_id and getattr(engine, "monitor", None) is not None:
            try:
                engine.monitor.record_access(
                    email=resolved_id,
                    path=path,
                    user_agent=request.headers.get("user-agent", ""),
                    client_ip=getattr(request.state, "client_ip", ""),
                    local_direct=bool(getattr(request.state, "local_direct", False)),
                )
            except Exception:  # noqa: BLE001
                log.debug("접속 세션 기록 실패", exc_info=True)
        if not ctx.active and path not in {"/api/auth/me", "/api/auth/signup", "/api/health"}:
            raise HTTPException(403, "관리자 승인이 필요한 계정입니다.")
        set_requester(resolved_id, ctx.slack_user_id)
        # 4.29.0 변경 이력의 행위자. 낮은 권한 미리보기 중에도 실제 계정(팀장)으로 남긴다
        change_log.set_who(resolved_id, name="" if ctx.local else ctx.display_name, role="lead" if ctx.preview else ctx.role,
                           via=_web_source(request), slack_user_id=ctx.slack_user_id)

    app.router.dependencies.append(Depends(bind_requester))

    def project_filter(ctx: UserContext) -> Any:
        """이 사용자가 볼 수 있는 과제인지 판별하는 함수. 4.80.0: Slack 현황 조회와 같은 규칙(project_status.can_view_rule)."""
        return can_view_rule(ops, ctx)

    def ensure_visible(request: Request, project_id: str) -> UserContext:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
        if not project_filter(ctx)(project_id):
            raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")
        return ctx

    def lead_only_ids(project_id: Optional[str] = None) -> set[str]:
        return {aid for aid, m in ops.artifact_meta(project_id).items() if m["visibility"] == "lead_only"}

    def rate_limited(request: Request) -> None:
        """과제 실행·재실행·승인 계열 POST 분당 제한 (LLM 과금 폭탄 방지)."""
        ok, retry = limiter.check(limiter_key(request.state))
        if not ok:
            log.warning("요청 제한 초과: %s %s", limiter_key(request.state), request.url.path)
            raise HTTPException(429, f"요청이 너무 많습니다. {retry}초 후 다시 시도하세요. "
                                     f"(분당 {limiter.limit}회 제한)")

    def _web_source(request: HTTPConnection) -> str:
        ua = request.headers.get("user-agent", "")
        return "mobile" if _MOBILE_UA_RE.search(ua) else "dashboard"

    def audit(request: Request, action: str, project_id: str, detail: str = "") -> None:
        who = request_user(request.state) or "unknown"
        audit_log.info("%s | %s | %s | %s", who, action, project_id, detail)
        engine.events.broadcast({"type": "audit", "project_id": project_id, "user": who, "action": action,
                                 "message": f"{who_name(request)}: {action}" + (f" ({detail})" if detail else "")})
        kind = WEB_ACTIVITY.get(action)
        if kind:  # Engine 2.7: 대시보드/모바일 활동을 Slack 활동과 구분해 Team Pulse에 기록
            try:
                ctx = rbac.context(request)
                src = _web_source(request)
                ch_label = "모바일" if src == "mobile" else "웹 대시보드"
                row = ops.log_activity(
                    slack_user_id=ctx.slack_user_id,
                    actor_email=identity(ctx),
                    action_type=kind,
                    summary=f"{action}" + (f": {detail}" if detail else ""),
                    project_id=project_id,
                    channel_name=ch_label,
                    user_name=ctx.display_name or who,
                    discipline=ctx.discipline,
                    source=src,
                )
                engine.events.broadcast({
                    "type": "team_activity",
                    "project_id": project_id,
                    "message": f"[{ch_label}] {row['user_name']}: {row['summary'][:60]}",
                    "activity": row,
                })
            except Exception:  # noqa: BLE001
                log.debug("활동 기록 실패", exc_info=True)

    def spawn(coro: Any) -> None:
        t = asyncio.create_task(coro)
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    def slack_for(project_id: str, thread_id: str) -> Optional[Notifier]:
        n = app.state.notifier
        try:
            return n if n is not None and n.can_notify(project_id, thread_id) else None
        except Exception:  # noqa: BLE001
            return None

    async def deliver_notice(project_id: str, thread_id: str, text: str, *, kind: str, summary: str,
                             who: str = "", slack: Optional[Notifier] = None,
                             notice: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Platform 1.21: Slack 알림을 보내고 실제 결과(sent · failed · skipped)를 기록한다. 실패해도 저장은 유지된다."""
        if notice is None:
            notice = engine.outbox.create(project_id, thread_id, text, kind=kind, summary=summary, created_by=who)
        out = await engine.outbox.deliver(notice, slack.notify if slack is not None else None)
        if out["status"] == "failed":
            log.warning("Slack 알림 실패 (%s): %s", kind, out.get("last_error"))
            engine.events.broadcast({"type": "notify", "project_id": project_id, "status": "failed",
                                     "notice": outbox_public(out),
                                     "message": f"{summary} · Slack 전송 실패"})
        return outbox_public(out) or {}

    async def finish(project_id: str, thread_id: str, result: EngineResult, slack: Optional[Notifier]) -> None:
        if slack is None:  # Slack 전송 시에는 SlackAdapter.post_result 가 같은 이벤트를 보낸다
            engine.events.broadcast({"type": "result", "project_id": project_id, "kind": result.kind,
                                     "message": result.message, "text": format_result(result),
                                     "files": [Path(f).name for f in result.files], "run_id": result.run_id})
        else:
            try:
                await slack.post_engine_result(project_id, thread_id, result)
            except Exception:  # noqa: BLE001
                log.warning("Slack 결과 전송 실패", exc_info=True)

    def dialog_add(project_id: str, role: str, kind: str, text: str, *, email: str = "", name: str = "",
                   meta: Optional[dict[str, Any]] = None, reply_to: str = "") -> dict[str, Any]:
        """3.5.0: 「과제 대화」 기록 + 과제 화면 새로고침 알림. 기록 실패가 작업을 멈추지 않는다."""
        dialog = getattr(engine, "dialog", None)
        if dialog is None or not (text or "").strip():
            return {}
        try:
            item = dialog.add(project_id, role=role, kind=kind, text=text, author_email=email, author_name=name,
                              meta=meta, reply_to=reply_to)
        except Exception:  # noqa: BLE001
            log.warning("과제 대화 기록 실패 (%s)", project_id, exc_info=True)
            return {}
        engine.events.broadcast({"type": "dialog", "project_id": project_id, "role": role, "kind": kind})
        return item

    def dialog_result(project_id: str, result: Any, label: str) -> None:
        """엔진 결과(답 · 질문 · 승인 대기 · 실패)를 과제 대화에 남긴다."""
        from .project_dialog import result_kind

        kind = str(getattr(result, "kind", "") or "")
        text = str(getattr(result, "message", "") or "")
        files = [Path(f).name for f in (getattr(result, "files", None) or [])][:8]
        dialog_add(project_id, "ai", result_kind(kind), text or f"{label} 완료",
                   meta={"engine_kind": kind, "label": label, "files": files, "run_id": getattr(result, "run_id", "")})

    async def run_job(project_id: str, thread_id: str, label: str, fn: Any, job_id: str = "", told: Any = None) -> None:
        """told(result) 를 주면 과제 대화에 결과 전문 대신 그 함수가 고른 말을 남긴다 (실패는 그대로 남긴다)."""
        slack = slack_for(project_id, thread_id)
        progress = slack.progress_for(project_id, thread_id) if slack else None
        try:
            result = await fn(progress)
        except Exception as exc:  # noqa: BLE001
            log.exception("%s 실패", label)
            if job_id:
                engine.bgjobs.finish(job_id, ok=False, message=f"{label} 실패")
            engine.events.broadcast({"type": "result", "project_id": project_id, "kind": "error",
                                     "message": f"❌ {label} 실패: {exc}"})
            dialog_add(project_id, "ai", "error", f"❌ {label} 실패: {friendly_error(str(exc))}")
            return
        if job_id:  # Engine 3.2.0: 내 백그라운드 작업함 완료 표시
            kind = str(getattr(result, "kind", "") or "")
            outputs = [Path(f) for f in (getattr(result, "files", None) or []) if f]
            target = next((f for f in outputs if f.suffix.lower() in {".pptx", ".pdf", ".xlsx", ".md", ".csv"}), None)
            engine.bgjobs.finish(job_id, ok=kind != "error", result_url=(_static_url(engine, target) or "") if target else "",
                                 message=str(getattr(result, "message", "") or "")[:300],
                                 run_id=str(getattr(result, "run_id", "") or ""), result_kind=kind)
        if told is not None and getattr(result, "kind", "") != "error":
            told(result)
        else:
            dialog_result(project_id, result, label)
        await finish(project_id, thread_id, result, slack)

    def project_or_404(project_id: str) -> Any:
        with engine.bb._lock:
            row = engine.bb._conn.execute("SELECT 1 FROM projects WHERE project_id = ?", (project_id,)).fetchone()
        if not row:
            raise HTTPException(404, "과제를 찾을 수 없습니다.")
        return engine.bb.get_project(project_id)

    # ------------------------------------------------------------ 헬스체크 (v0.5, Watchdog 용)
    @app.get("/health")
    async def health_root() -> dict[str, Any]:
        ports = [server_port(settings, name) for name in SERVERS]
        up = await asyncio.to_thread(lambda: [p for p in ports if port_open(settings.mcp_host, p, 0.2)])
        return {"status": "ok", "version": VERSION, **CURRENT.model_dump(), "uptime_sec": int(time.time() - app.state.started_at),
                "slack_enabled": app.state.notifier is not None,
                "slack_connected": await slack_connected(app.state.notifier),
                "mcp_ports": ports, "mcp_ports_up": up,
                "running_jobs": len(tasks), "env": "test" if is_test_env() else "prod",
                "db": settings.db_path.name}

    @app.get("/api/me")
    async def me(request: Request) -> dict[str, Any]:
        email = request_user(request.state)
        return {"email": email, "local": email == "local", "cf_access_required": settings.require_cf_access}

    @app.get("/api/auth/me")
    async def auth_me(request: Request) -> dict[str, Any]:
        """v0.6: 로그인 사용자 역할 + 허용된 세부 권한. 대시보드가 탭/버튼/위젯을 자동으로 숨기는 데 쓴다."""
        ctx = ctx_of(request)
        state = "active" if ctx.active else (
            ops.access_state(ctx.email) if ctx.registered else "unregistered" if ctx.email else "login")
        me = identity(ctx)
        # 4.77.0 (ADR 078): 화면이 계정 전환을 알아채는 불투명 열쇠. 저장 번호를 그대로 내보내지 않고 해시 앞부분만 준다
        acct = ops.account_id(me or (ctx.email or "")) if (me or ctx.email) else ""
        account_key = hashlib.sha256(f"rdax-account:{acct}".encode()).hexdigest()[:24] if acct else ""
        return {**ctx.to_dict(), "account_status": state, "account_key": account_key, "data_policy": data_scope.public_policy(), "cf_access_required": settings.require_cf_access, "roles": rbac.store.roles(),
                "labels": PERMISSION_LABELS,
                # 4.29.0 계정 표시: 이 화면에서 한 일이 남는 이름과 계정. member=팀원 목록이나 LEAD_EMAILS 에 있는 계정
                "account": {"email": me, "name": who_name(request), "member": bool(me) and (me in settings.lead_emails or ops.get_user(me) is not None),
                            "avatar_sha": avatar_version(me) if ctx.active else ""}}

    # ------------------------------------------------------------ 관제
    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        mcp = engine.mcp
        return {"ok": True, "version": VERSION, **CURRENT.model_dump(), "mock": engine.settings.mock_llm,
                "slack": app.state.notifier is not None,
                "providers": engine.settings.available_providers(),
                "mcp_transport": mcp.transport if mcp else "off",
                "mcp_servers": dict(mcp.server_transport) if mcp else {},
                "ws_clients": engine.events.subscriber_count}

    def _with_test(include_test: Optional[bool]) -> bool:
        """v0.62: 기본은 테스트/목업 데이터 제외. RD_AX_ENV=test(--mock) 실행에서는 기본 포함."""
        return is_test_env() if include_test is None else bool(include_test)

    def canvas_url(meta: dict[str, Any]) -> str:
        team = getattr(app.state.notifier, "team_id", "")
        canvas = meta.get("canvas_id", "")
        if re.fullmatch(r"T[A-Z0-9]+", team) and re.fullmatch(r"F[A-Z0-9]+", canvas):
            return f"https://app.slack.com/docs/{team}/{canvas}"
        return ""

    @app.get("/api/projects")
    async def projects(request: Request, include_test: Optional[bool] = None) -> list[dict[str, Any]]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
        visible = project_filter(ctx)
        private = ops.private_projects()
        out = [p for p in service.list_active_projects(_with_test(include_test)) if visible(p["project_id"])]
        metas = engine.ax.all_project_meta()  # v0.7
        names = engine.ax.names("channel")  # v0.63: Slack 채널 이름 캐시
        open_bn = open_bottlenecks(engine)  # v0.85: 병목 인라인 태그. 4.80.0: 현황 조회 · Slack 과 같은 집계
        thumbs = project_thumbs()
        for p in out:
            bn = open_bn.get(p["project_id"], [])
            p["bottleneck_count"] = len(bn)
            p["bottleneck_tag"] = bottleneck_inline_tag(bn)
            p["bottleneck_alert"] = "red" if any(b["alert"] == "red" for b in bn) else ("amber" if bn else "")
            m = metas.get(p["project_id"], {})
            p.update(lifecycle_stage=m.get("lifecycle_stage", "ACTIVE"), track_type=m.get("track_type", "integrated_poc"),
                     project_code=m.get("project_code", ""), has_brief=m.get("has_brief", False),
                     track_name=get_track(m.get("track_type")).name,
                     channel_name=names.get(m.get("main_channel_id") or p["project_id"], ""),
                     main_channel_id=m.get("main_channel_id", ""), thread_ts=m.get("thread_ts", ""),
                     canvas_id=m.get("canvas_id", ""), canvas_url=canvas_url(m))
            # 1.11.0: Raw ID 대신 개요서 제목 · 저장된 이름 · 채널 이름 (ID 모양은 절대 이름으로 쓰지 않는다)
            p["project_name"] = display_name(p["project_id"], p["project_name"], {**m, "lifecycle_stage": p["lifecycle_stage"]}, names)
            p["busy"] = engine.is_busy(p["project_id"])
            p["active_run_id"] = engine.active_run(p["project_id"])  # v0.61: 중단 버튼 대상
            p["is_private"] = p["project_id"] in private
            p["thumb"] = thumbs.get(p["project_id"])
        return with_people(request, out)

    @app.get("/api/projects/{project_id}")
    async def project_detail(project_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        project = project_or_404(project_id)
        return {**project.model_dump(mode="json"), "busy": engine.is_busy(project_id),
                "active_run_id": engine.active_run(project_id),
                "runs": engine.telemetry.list_runs(project_id, 20)}

    @app.post("/api/projects/{project_id}/command", dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def command(project_id: str, body: CommandBody, request: Request) -> dict[str, Any]:
        """대시보드에서 직접 지시 (Slack 없이 테스트할 때). 결과는 WebSocket 으로 온다."""
        if not body.message.strip():
            raise HTTPException(400, "메시지가 비어 있습니다.")
        return start_web_command(request, project_id, body.message, body.project_name or "",
                                 request_id=request_numbers.pick(request.headers, body.model_dump()))

    # ---- Platform 4.79.0 (5.0 작업 단위 04, ADR 079): 공통 요청 번호로 한 번만 접수
    request_gate = request_numbers.RequestGate(ops)

    def delegation_gate(request: Request, draft: Any = None) -> None:
        """4.93.0 (ADR 095): 새 백그라운드 작업을 받기 전 운영 전환 스위치. 멈췄으면 Paused(423, 보낸 내용 돌려줌)."""
        engine.rollout.gate("new_delegation", identity(ctx_of(request)) or "", draft)

    def accept_once(request: Request, kind: str, scope: str, request_id: str, content: Any,
                    start: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        """같은 요청자 · 같은 종류 · 같은 대상 · 같은 번호는 처음 접수한 응답을 돌려준다(repeated=True).
        같은 번호에 다른 내용은 409 request_id_reused. 처리 중 실패하면 번호를 풀어 다시 보낼 수 있게 한다.
        번호가 없으면 종전처럼 매번 접수한다."""
        who = identity(ctx_of(request))
        claim = request_gate.claim(kind, who, scope, request_id, content)
        if claim is not None and not claim.fresh:
            if claim.state == "done" and claim.response:
                return {**claim.response, "repeated": True}
            if claim.state == "pending":  # 거의 동시에 온 두 번째: 작업이 이미 섰으면 그 작업을 돌려준다
                job = engine.bgjobs.for_request(who, request_id)
                if job is not None:
                    return {"status": "started", "job_id": job["job_id"], "thread_id": job.get("thread_id", ""),
                            "request_id": request_id, "repeated": True}
            raise HTTPException(409, request_numbers.conflict_detail(claim))
        try:
            out = start()
        except BaseException:
            request_gate.release(claim)
            raise
        if request_id:
            out = {**out, "request_id": request_id}
        request_gate.finish(claim, out)
        return {**out, "repeated": False}

    def start_web_command(request: Request, project_id: str, message: str, project_name: str = "",
                          label: str = "지시 실행", audit_kind: str = "지시", job_title: str = "",
                          job_kind: str = "", request_id: str = "", origin: str = "") -> dict[str, Any]:
        """대시보드 지시 공통 경로 (과제 지시 · Engine 3.0.0 코파일럿 작업 위임).
        4.79.0: request_id 가 있으면 새로 고침 · 연속 클릭 뒤에도 작업 한 건만 선다.
        4.80.0: origin = 일을 맡긴 자리(오른쪽 「내 작업」의 범위 카드가 보인다).
        4.93.0: 「새 AI 작업 맡기기」가 멈췄으면 기록 · 감사 · 대화 줄을 남기기 전에 돌려준다(ADR 095)."""
        delegation_gate(request, {"message": message})
        return accept_once(request, "job", project_id, request_id, {"message": message},
                           lambda: _start_web_command(request, project_id, message, project_name, label, audit_kind,
                                                      job_title, job_kind, request_id, origin))

    def _start_web_command(request: Request, project_id: str, message: str, project_name: str, label: str,
                           audit_kind: str, job_title: str, job_kind: str, request_id: str,
                           origin: str = "") -> dict[str, Any]:
        if engine.is_busy(project_id):
            raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
        thread_id = engine.ax.project_meta(project_id).get("thread_ts") or f"web_{int(time.time())}"
        project = engine.bb.get_project(project_id, project_name or project_id)
        gate = project.pending_human_gate or {}
        if gate.get("thread_id") and (gate.get("awaiting_feedback") or gate.get("kind") == "stage_input"):
            thread_id = gate["thread_id"]  # 입력 대기 중인 스레드로 이어서
        event = IncomingEvent(event_id=f"web_{project_id}_{time.time_ns()}", project_id=project_id,
                              thread_id=thread_id, source="web",
                              actor=engine.requester_actor(),
                              message=message)
        audit(request, audit_kind, project_id, message[:80])
        wctx = ctx_of(request)
        dialog_add(project_id, "user", "command", message, email=identity(wctx),
                   name=who_name(request),
                   meta={"answering": bool(gate.get("awaiting_feedback") or gate.get("kind") == "stage_input")})
        # 4.80.0: 아는 범위만 적는다(허용 자료 · 검사 기준 · 한도는 과제 기본 실행을 따르므로 빈 칸으로 둔다)
        scope = {"origin": origin or "과제 지시", "target": project.project_name or project_id,
                 "stop_when": "작업 중지 또는 과제 실행 중단"}
        job = engine.bgjobs.start(owner=identity(wctx), project_id=project_id,
                                  title=job_title or message[:60], kind=job_kind, thread_id=thread_id,
                                  source=_web_source(request), request_id=request_id, scope=scope)
        spawn(run_job(project_id, thread_id, label, lambda progress: engine.handle_event(event, progress),
                      job_id=job["job_id"]))
        return {"status": "started", "thread_id": thread_id, "job_id": job["job_id"]}

    design_pending: set[str] = set()

    @app.post("/api/projects/{project_id}/design", dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def start_design(project_id: str, body: CommandBody, request: Request):
        ctx = ensure_visible(request, project_id)
        if not ctx.can("approve_gates") or not ctx.can("view_artifacts"):
            raise HTTPException(403, "기술 확정은 산출물 열람과 승인 권한이 필요합니다.")
        project_or_404(project_id)
        technology = body.message.strip()
        if not 1 <= len(technology) <= 600:
            raise HTTPException(400, "확정 기술을 1~600자로 입력하세요.")
        delegation_gate(request, {"message": technology})
        rid = request_numbers.pick(request.headers, body.model_dump())
        return accept_once(request, "design", project_id, rid, {"technology": technology},
                           lambda: _start_design(request, ctx, project_id, technology, rid))

    def _start_design(request: Request, ctx: Any, project_id: str, technology: str, rid: str) -> dict[str, Any]:
        if engine.is_busy(project_id) or project_id in design_pending:
            raise HTTPException(409, "진행 중인 작업이 있습니다.")
        basis, reason = engine.design_basis(project_id)
        if not basis:
            raise HTTPException(409, reason)
        if ops.artifact_meta(project_id).get(basis.artifact_id, {}).get("visibility") == "lead_only":
            raise HTTPException(403, "팀 설계에는 팀에 공개된 연구 결과가 필요합니다.")
        tid = engine.ax.project_meta(project_id).get("thread_ts") or f"web_{time.time_ns()}"
        audit(request, "기술 확정 및 설계 시작", project_id, technology[:80])
        title = "회로·펌웨어 설계 및 검증 계획"
        job = engine.bgjobs.start(owner=identity(ctx), project_id=project_id, title=title, thread_id=tid, request_id=rid)
        dialog_add(project_id, "user", "command", f"기술 확정 · 설계 실행 — {technology}",
                   email=identity(ctx), name=who_name(request),
                   meta={"research_id": basis.artifact_id})
        design_pending.add(project_id)

        async def work():
            try:
                await run_job(project_id, tid, title, lambda progress: engine.design_from_research(
                    project_id, tid, technology, basis.artifact_id, progress), job_id=job["job_id"])
            finally:
                design_pending.discard(project_id)

        spawn(work())
        return {"job_id": job["job_id"]}

    @app.get("/api/projects/{project_id}/pipeline")
    async def pipeline(project_id: str, request: Request, run_id: Optional[str] = None) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        run = engine.telemetry.get_run(run_id) if run_id else engine.telemetry.latest_run(project_id)
        if run and run["project_id"] != project_id:
            raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
        events = engine.telemetry.list_events(project_id, run_id=run["run_id"], limit=500) if run else []
        if not ctx.can("view_api_costs"):
            events = [strip_costs(e) for e in events]
        graph = pipeline_graph(run, events)
        graph["runs"] = engine.telemetry.list_runs(project_id, 20)
        if run:
            graph["health"] = health_of(ctx, project_id, run, events)
        return graph

    def health_of(ctx: Any, project_id: str, run: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
        """Platform 4.20.0: 작업 GPS 와 흐름도가 같은 판정(재시도 가능 여부 · 원인 · 남은 결과)을 쓴다."""
        meta = ops.artifact_meta(project_id)
        lead = ctx.can("view_lead_only_artifacts")
        out = run_health(run, events, bb=engine.bb, friendly=friendly_error, busy=engine.is_busy(project_id),
                         hidden=lambda aid: not lead and meta.get(aid, {}).get("visibility") == "lead_only",
                         with_content=ctx.can("view_artifacts"))
        if out["can_preview"]:
            out["route"] = engine.execution_route()
        return out

    def run_or_404(project_id: str, run_id: str) -> dict[str, Any]:
        run = engine.telemetry.get_run(run_id)
        if not run or run["project_id"] != project_id:
            raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
        return run

    def refuse_damaged(run: dict[str, Any]) -> None:
        if engine.plan_block(run) is not None:
            raise HTTPException(409, "계획의 한글이 손상되어 이전 지시로 다시 실행할 수 없습니다. "
                                     "작업 GPS에서 「새 계획 미리보기」를 눌러 주세요.")

    @app.post("/api/projects/{project_id}/runs/{run_id}/plan-preview",
              dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def plan_preview(project_id: str, run_id: str, body: PlanPreviewBody, request: Request) -> dict[str, Any]:
        """손상된 계획 대신 입력 원문으로 계획만 새로 세운다. 직군 작업은 확인 뒤에 시작한다."""
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "입력 원문을 볼 권한이 필요합니다.")
        run = run_or_404(project_id, run_id)
        if engine.plan_block(run) is None:
            raise HTTPException(409, "이 실행은 계획이 정상입니다. 실패한 단계부터 다시 실행하세요.")
        if not (body.message.strip() or run_request(engine.bb, run)["text"]):
            raise HTTPException(400, "입력 원문이 남아 있지 않습니다. 요청을 다시 적어 주세요.")
        item, created = engine.previews.start(project_id, run_id)
        if created:
            if engine.is_busy(project_id):
                engine.previews.fail(item["preview_id"], "이 과제는 지금 실행 중입니다.")
                raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
            audit(request, "새 계획 미리보기", project_id, run_id)
            spawn(engine.preview_plan(project_id, run_id, item["preview_id"], body.message))
        return {"preview_id": item["preview_id"], "status": item["status"], "route": engine.execution_route()}

    @app.get("/api/projects/{project_id}/plan-previews/{preview_id}")
    async def plan_preview_view(project_id: str, preview_id: str, request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, "산출물 열람 권한이 필요합니다.")
        out = engine.previews.view(project_id, preview_id)
        if out is None:
            raise HTTPException(404, "새 계획 미리보기가 만료되었습니다. 다시 만들어 주세요.")
        return out

    @app.post("/api/projects/{project_id}/plan-previews/{preview_id}/run",
              dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def plan_preview_run(project_id: str, preview_id: str, request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        delegation_gate(request)
        rid = request_numbers.pick(request.headers)
        return accept_once(request, "plan_run", project_id, rid, {"preview_id": preview_id},
                           lambda: _plan_preview_run(request, ctx, project_id, preview_id, rid))

    def _plan_preview_run(request: Request, ctx: Any, project_id: str, preview_id: str, rid: str) -> dict[str, Any]:
        if engine.is_busy(project_id):
            raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
        view = engine.previews.view(project_id, preview_id)
        if view is None or view["status"] != "ready":
            raise HTTPException(409, "실행할 새 계획이 없습니다. 미리보기를 다시 만들어 주세요.")
        audit(request, "새 계획 실행", project_id, preview_id)
        run = engine.telemetry.get_run(view["run_id"]) or {}
        thread_id = run.get("thread_id", "")
        job = engine.bgjobs.start(owner=identity(ctx), project_id=project_id, title="새 계획으로 실행", thread_id=thread_id,
                                  request_id=rid)
        spawn(run_job(project_id, thread_id, "새 계획 실행",
                      lambda progress: engine.run_preview(project_id, preview_id, progress), job_id=job["job_id"]))
        return {"status": "started", "job_id": job["job_id"]}

    @app.post("/api/projects/{project_id}/runs/{run_id}/tasks/{task_id}/rerun",
              dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def rerun(project_id: str, run_id: str, task_id: str, request: Request) -> dict[str, Any]:
        if engine.is_busy(project_id):
            raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
        run = engine.telemetry.get_run(run_id)
        if not run or run["project_id"] != project_id:
            raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
        thread_id = run.get("thread_id", "")
        refuse_damaged(run)
        audit(request, "에이전트 재실행", project_id, task_id)
        spawn(run_job(project_id, thread_id, "에이전트 재실행",
                      lambda progress: engine.rerun_task(project_id, run_id, task_id, progress)))
        return {"status": "started"}

    # ---- v0.61: [⏹ 작업 중단] / [🔄 이 단계부터 재시도]
    @app.post("/api/projects/{project_id}/cancel", dependencies=[Depends(need("run_commands"))])
    async def cancel_run(project_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        res = engine.cancel(project_id)
        if not res["ok"]:
            raise HTTPException(409, res["message"])
        audit(request, "작업 중단", project_id, res.get("run_id", ""))
        # 4.79.0 (ADR 079 · v1.2 30.1 ④): 작업함도 곧바로 「중단」. 늦게 온 결과는 작업을 다시 완료로 바꾸지 않는다
        engine.bgjobs.stop_project(project_id)
        return res

    @app.post("/api/projects/{project_id}/runs/{run_id}/retry",
              dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def retry_run(project_id: str, run_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        if engine.is_busy(project_id):
            raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
        run = engine.telemetry.get_run(run_id)
        if not run or run["project_id"] != project_id:
            raise HTTPException(404, "실행 기록을 찾을 수 없습니다.")
        thread_id = run.get("thread_id", "")
        refuse_damaged(run)
        audit(request, "실패 단계부터 재시도", project_id, run_id)
        spawn(run_job(project_id, thread_id, "재시도", lambda progress: engine.retry_run(project_id, run_id, progress)))
        return {"status": "started"}

    @app.get("/api/projects/{project_id}/spec-diff")
    async def spec_diff_api(project_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        project = project_or_404(project_id)
        cards = engine.bb.get_verified_summaries(project_id)
        authors = {}
        for art_type, aid in project.latest_artifacts.items():
            art = engine.bb.get_artifact(aid)
            if art:
                authors[art_type] = art.author.name
        return spec_diff(project.charter, cards, authors)

    @app.get("/api/projects/{project_id}/ecad/{artifact_id}/{name}")
    async def ecad_download(project_id: str, artifact_id: str, name: str, request: Request):
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403)
        a = engine.bb.get_artifact(artifact_id)
        if not a or a.project_id != project_id or a.artifact_type != "hw":
            raise HTTPException(404)
        if not ctx.can("view_lead_only_artifacts") and artifact_id in lead_only_ids(project_id):
            raise HTTPException(403)
        if (Path(name).name != name or Path(artifact_id).name != artifact_id
                or name not in a.verification.get("ecad", {}).get("files", [])):
            raise HTTPException(404)
        root = engine.settings.workspace_dir.resolve() / safe_name(project_id) / "artifacts" / "ecad"
        path = root / artifact_id / name
        if (path.suffix not in {".svg", ".png", ".csv", ".xlsx", ".zip", ".kicad_sch", ".json"}
                or not path.is_file() or path.resolve() != path):
            raise HTTPException(404)
        inline = path.suffix in {".svg", ".png"}
        return FileResponse(path, filename=None if inline else f"{artifact_id}_{name}", headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"})

    @app.get("/api/projects/{project_id}/mcad/{artifact_id}/{name}")
    async def mcad_download(project_id: str, artifact_id: str, name: str, request: Request):
        from .mech_cad import OUTPUTS
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403)
        a = engine.bb.get_artifact(artifact_id)
        if not a or a.project_id != project_id or a.artifact_type != "me":
            raise HTTPException(404)
        if not ctx.can("view_lead_only_artifacts") and artifact_id in lead_only_ids(project_id):
            raise HTTPException(403)
        if name not in OUTPUTS or name not in a.verification.get("mcad", {}).get("files", []):
            raise HTTPException(404)
        path = engine.settings.workspace_dir.resolve() / safe_name(project_id) / "mcad" / artifact_id / name
        if not path.is_file() or path.resolve() != path:
            raise HTTPException(404)
        return FileResponse(path, filename=f"{artifact_id}_{name}", headers={"Cache-Control": "private, no-store",
                                                                            "X-Content-Type-Options": "nosniff"})

    @app.get("/api/projects/{project_id}/artifacts")
    async def artifacts(project_id: str, request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, f"권한이 없습니다: {PERMISSION_LABELS['view_artifacts']}")
        project = project_or_404(project_id)
        arts = engine.bb.list_artifacts(project_id)
        meta = ops.artifact_meta(project_id)
        if not ctx.can("view_lead_only_artifacts"):
            arts = [a for a in arts if meta.get(a.artifact_id, {}).get("visibility") != "lead_only"]
        latest_ids = set(project.latest_artifacts.values())
        makers = engine.changes.makers("artifact", project_id)
        items = []
        from .prl import readiness
        from .tool_roundtrip import file_id as pc_file_id
        for a in reversed(arts):
            items.append({**a.model_dump(mode="json"), "is_latest": a.artifact_id in latest_ids,
                          "made_by": makers.get(a.artifact_id),  # 4.29.0: 시킨 사람 (이력 이전 산출물은 None)
                          "prl": readiness(a.artifact_type, a.verification),
                          "refinement_enabled": settings.refine_loop == "on",
                          **meta.get(a.artifact_id, {"sub_category": "", "visibility": "team"}),
                          "file_url": _static_url(engine, Path(a.content_path)) if a.artifact_type == "detail" else None,
                          "content": engine.bb.read_content(a) if a.artifact_id in latest_ids else None,
                          # 1.21: 작성 이후 인용 근거 정정 · 새 자료 알림 (원문은 그대로 둔다)
                          "evidence_notices": engine.ax.evidence_notices(
                              project_id, a.artifact_id, a.created_at.astimezone(timezone.utc).isoformat())
                          if a.artifact_id in latest_ids else []})
        proj_dir = engine.settings.workspace_dir / safe_name(project_id)
        files = []
        out_dir = proj_dir / "outputs"
        if out_dir.exists():
            for f in sorted(out_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                if f.is_file():
                    files.append({"pc_file_id": pc_file_id(f) if file_access(identity(ctx),project_id) else None, "name": f.name, "kind": f.suffix.lower().lstrip("."), "size": f.stat().st_size,
                                  "url": _static_url(engine, f), "modified": f.stat().st_mtime})
        from .mech_cad import OUTPUTS
        for a in reversed(arts):
            if a.artifact_type == "hw":
                allowed = a.verification.get("ecad", {}).get("files", [])
                for name in ("board.zip", "board.kicad_sch"):
                    f = proj_dir / "artifacts" / "ecad" / a.artifact_id / name
                    if name not in allowed or not f.is_file() or f.resolve() != f.absolute():
                        continue
                    pc_id = pc_file_id(f) if name == "board.kicad_sch" and file_access(identity(ctx), project_id) else None
                    files.append({"pc_file_id": pc_id, "name": f"{a.artifact_id}_{name}", "kind": f.suffix[1:],
                                  "url": f"/api/projects/{quote(project_id, safe='')}/ecad/{quote(a.artifact_id, safe='')}/{name}",
                                  "size": f.stat().st_size, "modified": f.stat().st_mtime})
            cad = a.verification.get("mcad", {})
            for name in cad.get("files", []):
                if a.artifact_type != "me" or name not in OUTPUTS:
                    continue
                f = proj_dir / "mcad" / a.artifact_id / name
                if f.is_file() and f.resolve() == f.absolute():
                    pc_id = pc_file_id(f) if name == "assembly.step" and file_access(identity(ctx), project_id) else None
                    files.append({"pc_file_id": pc_id, "name": f"{a.artifact_id}_{name}", "kind": f.suffix[1:], "size": f.stat().st_size,
                                  "url": f"/api/projects/{quote(project_id, safe='')}/mcad/{quote(a.artifact_id, safe='')}/{name}",
                                  "modified": f.stat().st_mtime})
        # 최신 PPT 의 Vision QA 슬라이드 PNG + 발표 노트
        slides: list[dict[str, Any]] = []
        pptx = next((f for f in files if f["kind"] == "pptx"), None)
        if pptx:
            qa_dir = proj_dir / "qa" / Path(pptx["name"]).stem
            tries = sorted([d for d in qa_dir.glob("try*") if d.is_dir()],
                           key=lambda d: int(re.sub(r"\D", "", d.name) or 0)) if qa_dir.exists() else []
            pngs = sorted(tries[-1].glob("*.png")) if tries else []
            notes: dict[int, dict[str, Any]] = {}
            ppt_art = next((a for a in reversed(arts) if a.artifact_type == "ppt"), None)
            if ppt_art is not None and deck_path_for(ppt_art).exists():
                try:
                    deck = SlideDeckSpec.model_validate_json(deck_path_for(ppt_art).read_text(encoding="utf-8"))
                    for s in sorted(deck.slides, key=lambda s: s.slide_no):
                        notes[s.slide_no] = {"title": s.action_title, "notes": s.speaker_notes, "bullets": s.bullets}
                except Exception:  # noqa: BLE001
                    log.warning("슬라이드 스펙 읽기 실패", exc_info=True)
            ordered = sorted(notes)
            for i, png in enumerate(pngs):
                no = ordered[i] if i < len(ordered) else i + 1
                slides.append({"slide_no": no, "image_url": _static_url(engine, png), **notes.get(no, {})})
            if not pngs:
                slides = [{"slide_no": no, "image_url": None, **v} for no, v in sorted(notes.items())]
        # 1.22.0: 뷰어가 메모 · 부분 수정 요청에 판본을 실어 보내도록 기준 판본과 직전 대비 바뀐 장을 함께 준다
        ppt_arts = [a for a in arts if a.artifact_type == "ppt"]
        deck_ref = {"artifact_id": ppt_arts[-1].artifact_id, "version": ppt_arts[-1].version} if ppt_arts else None
        changed_slides = changed_slide_numbers(load_deck(ppt_arts[-2]), load_deck(ppt_arts[-1])) if len(ppt_arts) > 1 else []
        gate = project.pending_human_gate or {}
        return {"artifacts": items, "files": files, "slides": slides, "pptx": pptx,
                "deck_ref": deck_ref, "changed_slides": changed_slides,
                "xlsx": next((f for f in files if f["kind"] == "xlsx"), None),
                "gate": {"kind": gate.get("kind"), "thread_id": gate.get("thread_id"),
                         "awaiting_feedback": gate.get("awaiting_feedback", False),
                         "escalations": gate.get("escalations", [])} if gate else None}

    @app.get("/api/projects/{project_id}/artifacts/{artifact_id}")
    async def artifact_detail(project_id: str, artifact_id: str, request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, f"권한이 없습니다: {PERMISSION_LABELS['view_artifacts']}")
        art = engine.bb.get_artifact(artifact_id)
        if not art or art.project_id != project_id:
            raise HTTPException(404, "산출물을 찾을 수 없습니다.")
        meta = ops.artifact_meta(project_id).get(artifact_id, {"sub_category": "", "visibility": "team"})
        if meta["visibility"] == "lead_only" and not ctx.can("view_lead_only_artifacts"):
            raise HTTPException(403, "팀장 전용 산출물입니다.")
        created = art.created_at.astimezone(timezone.utc).isoformat()
        return {**art.model_dump(mode="json"), **meta, "content": engine.bb.read_content(art),
                "file_url": _static_url(engine, Path(art.content_path)) if art.artifact_type == "detail" else None,
                # Platform 1.21: 작성 이후 인용 근거의 정정 · 새 자료 (원문은 그대로 둔다)
                "evidence_notices": engine.ax.evidence_notices(project_id, artifact_id, created)}

    @app.get("/api/projects/{project_id}/artifacts/{artifact_id}/refinement")
    async def refinement_history(project_id: str, artifact_id: str, request: Request):
        from .refine_loop import history
        if settings.refine_loop != "on":
            raise HTTPException(404)
        await artifact_detail(project_id, artifact_id, request)  # same project, visibility, and permission checks
        hidden = set()
        if not ctx_of(request).can("view_lead_only_artifacts"):
            hidden = {aid for aid, meta in ops.artifact_meta(project_id).items() if meta.get("visibility") == "lead_only"}
        return history(engine.bb, engine.bb.get_artifact(artifact_id), request_user(request.state) or "local",
                       settings.refine_daily_rounds_per_member, hidden)

    # ------------------------------------------------------------ 승인 / 헌장 (Slack 양방향)
    def pending_gate(project_id: str, run_id: str = "") -> dict[str, Any]:
        project = project_or_404(project_id)
        gate = project.pending_human_gate
        if not gate or gate.get("kind") == "stage_input" or (run_id and decision_once.gate_token(gate) != run_id):
            # 5.0 단위 16: 다른 곳에서 먼저 처리했으면 누가 · 언제 · 어디서 했는지 알린다
            prior = decision_once.ledger(engine).last(decision_once.GATE, project_id)
            if prior is not None:
                raise HTTPException(409, decision_once.conflict_detail(prior))
            raise HTTPException(409, "대기 중인 승인 요청이 없습니다.")
        if engine.is_busy(project_id):
            raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
        return gate

    def claim_gate_or_409(request: Request, project_id: str, gate: dict[str, Any], verb: str) -> tuple[str, str]:
        """웹 · Slack DM · 과제 스레드가 같은 게이트를 동시에 눌러도 한 곳만 잡는다. (표식, 잡은 사람)"""
        actor = identity(ctx_of(request)) or "local"
        prior = decision_once.claim_gate(engine, project_id, gate, verb=verb, actor=actor, actor_name=who_name(request),
                                         via="web")
        if prior is not None:
            raise HTTPException(409, decision_once.conflict_detail(prior))
        return decision_once.gate_token(gate), actor

    @app.post("/api/projects/{project_id}/gate/approve",
              dependencies=[Depends(need("approve_gates")), Depends(rate_limited)])
    async def gate_approve(project_id: str, request: Request, body: Optional[GateBody] = None) -> dict[str, Any]:
        gate = pending_gate(project_id, (body.run_id if body else "") or "")
        token, actor = claim_gate_or_409(request, project_id, gate, "승인")
        thread_id = gate.get("thread_id", "")
        slack = slack_for(project_id, thread_id)
        who = who_name(request)
        audit(request, "승인", project_id, str(gate.get("kind", "")))

        notice = (engine.outbox.create(project_id, thread_id, f"🖥️ {who}님이 대시보드에서 승인했습니다",
                                       kind="gate_approve", summary="승인 알림", created_by=who)
                  if slack is not None else None)

        async def job(progress: Any) -> EngineResult:
            if slack is not None:
                try:
                    await slack.close_gate_message(project_id, gate, "🖥️ 대시보드에서 승인")
                except Exception:  # noqa: BLE001
                    log.warning("Slack 승인 카드 갱신 실패", exc_info=True)
                await deliver_notice(project_id, thread_id, "", kind="gate_approve", summary="승인 알림",
                                     slack=slack, notice=notice)
            try:
                return await engine.resume_after_gate(project_id, progress, expect_run_id=token)
            finally:
                decision_once.finish_gate(engine, project_id, token, actor)

        spawn(run_job(project_id, thread_id, "승인 후 실행", job))
        # 1.21: 응답 시점에는 아직 보내지 않았다 → slack_notified 는 거짓. 결과는 slack_delivery(알림 기록)와
        # notify 이벤트로 알리고, 실패 시 [알림만 재시도]로 같은 스레드에 다시 보낸다 (실행은 다시 하지 않는다).
        return {"status": "started", "gate_kind": gate.get("kind"), "slack_notified": False,
                "slack_delivery": outbox_public(notice) or {"status": "skipped"}}

    @app.post("/api/projects/{project_id}/gate/revise",
              dependencies=[Depends(need("approve_gates")), Depends(rate_limited)])
    async def gate_revise(project_id: str, body: FeedbackBody, request: Request) -> dict[str, Any]:
        gate = pending_gate(project_id, body.run_id)
        thread_id = gate.get("thread_id", "")
        if not body.feedback.strip():
            raise HTTPException(400, "수정 피드백을 입력해 주세요.")
        token, actor = claim_gate_or_409(request, project_id, gate, "수정 요청")
        slack = slack_for(project_id, thread_id)
        who = who_name(request)
        audit(request, "수정 요청", project_id, body.feedback[:80])

        notice = (engine.outbox.create(project_id, thread_id,
                                       f"🖥️ {who}님이 대시보드에서 수정을 요청했습니다.\n> {body.feedback}",
                                       kind="gate_revise", summary="수정 요청 알림", created_by=who)
                  if slack is not None else None)

        async def job(progress: Any) -> EngineResult:
            if slack is not None:
                try:
                    await slack.close_gate_message(project_id, gate, "🖥️ 대시보드에서 수정 요청")
                except Exception:  # noqa: BLE001
                    log.warning("Slack 승인 카드 갱신 실패", exc_info=True)
                await deliver_notice(project_id, thread_id, "", kind="gate_revise", summary="수정 요청 알림",
                                     slack=slack, notice=notice)
            try:
                return await engine.resume(project_id, "revise", body.feedback, progress, expect_run_id=token)
            finally:
                decision_once.finish_gate(engine, project_id, token, actor)

        spawn(run_job(project_id, thread_id, "수정 요청 실행", job))
        return {"status": "started", "slack_delivery": outbox_public(notice) or {"status": "skipped"}}

    @app.put("/api/projects/{project_id}/charter", dependencies=[Depends(need("approve_gates"))])
    async def put_charter(project_id: str, body: CharterBody, request: Request) -> dict[str, Any]:
        project = project_or_404(project_id)
        updates = body.model_dump(exclude_unset=True)
        base = updates.pop("base", None)
        if "success_kpis" in updates and updates["success_kpis"] is None:
            updates["success_kpis"] = {}
        # 4.86.0 (ADR 086): 칸별 저장자 · 시각. 편집 시작 값(base)이 없는 옛 요청은 다른 사람이 새 규칙으로 저장한 칸을 덮지 못한다
        me = edit_me(request)
        stamps = engine.drafts.stamps(project_id, "charter", project_id)
        if base is None:
            cur = project.charter.model_dump()
            blocked = edit_conflict.legacy_blocked(cur, updates, stamps, me)
            if blocked:
                draft = keep_draft(request, project_id, "charter", project_id, updates, label="과제 핵심 목표", reason="base_required")
                raise HTTPException(409, edit_conflict.detail(
                    "base_required", draft=draft, charter=cur,
                    conflicts=[{"field": k, "label": CHARTER_LABELS.get(k, k), "base": None, "current": cur.get(k), "mine": updates[k],
                                **stamps.get(k, {})} for k in blocked]))
        try:
            before, charter = await engine.update_charter_tracked(project_id, updates, base)
        except CharterConflict as exc:
            draft = keep_draft(request, project_id, "charter", project_id, updates, base=base, label="과제 핵심 목표", reason="edit_conflict")
            raise HTTPException(409, edit_conflict.detail(
                "edit_conflict", draft=draft, charter=exc.current,
                conflicts=[{**c, **stamps.get(c["field"], {})} for c in exc.conflicts])) from exc
        after = charter.model_dump()
        changed = {k: after[k] for k in after if after[k] != before.get(k)}
        engine.drafts.stamp(project_id, "charter", project_id, changed, me)
        engine.drafts.drop_target(edit_owner(request), project_id, "charter", project_id)
        gate = project.pending_human_gate or {}
        run = engine.telemetry.latest_run(project_id)
        thread_id = gate.get("thread_id") or (run["thread_id"] if run else "")
        slack = slack_for(project_id, thread_id) if changed else None
        if changed:
            audit(request, "과제 핵심 목표 수정", project_id, ", ".join(CHARTER_LABELS.get(k, k) for k in changed))
        delivery: Optional[dict[str, Any]] = None
        if slack is not None:
            shown = "\n".join(f"• {CHARTER_LABELS.get(k, k)}: {before.get(k) or '없음'} → {v or '비움'}" for k, v in changed.items())
            delivery = await deliver_notice(
                project_id, thread_id, f"🖥️ {who_name(request)}님이 대시보드에서 과제 핵심 목표를 수정했습니다.\n{shown}",
                kind="charter", summary="과제 핵심 목표 수정 알림", who=who_name(request), slack=slack)
        # 1.21: 저장 결과와 Slack 전달 결과를 따로 알린다 (전송 실패 시 slack_notified=false)
        return {"charter": after, "changed": changed, "saved": True,
                "same": [k for k in updates if k not in changed and k in after] if not changed else [],
                "slack_notified": bool(delivery and delivery["status"] == "sent"),
                "slack_delivery": delivery or {"status": "skipped"}}

    @app.get("/api/projects/{project_id}/notifications")
    async def project_notifications(project_id: str, request: Request, status: str = "") -> dict[str, Any]:
        ensure_visible(request, project_id)
        return {"items": [outbox_public(n) for n in engine.outbox.list(project_id, status=status)]}

    @app.post("/api/notifications/{notice_id}/retry",
              dependencies=[Depends(need("approve_gates")), Depends(rate_limited)])
    async def retry_notification(notice_id: str, request: Request) -> dict[str, Any]:
        """실패한 Slack 알림만 같은 스레드에 다시 보낸다. 과제 실행 · 승인은 다시 일으키지 않는다."""
        notice = engine.outbox.get(notice_id)
        if not notice:
            raise HTTPException(404, "알림 기록을 찾을 수 없습니다.")
        ensure_visible(request, notice["project_id"])
        if notice["status"] == "sent":
            return outbox_public(notice) or {}
        slack = slack_for(notice["project_id"], notice["thread_id"])
        out = await engine.outbox.deliver(notice, slack.notify if slack is not None else None)
        audit(request, "Slack 알림 재시도", notice["project_id"], f"{notice['summary']} · {out['status']}")
        return outbox_public(out) or {}

    # ------------------------------------------------------------ RAG 문서
    @app.get("/api/rag/documents", dependencies=[Depends(need("view_rag_map"))])
    async def rag_documents(include_test: Optional[bool] = None) -> list[dict[str, Any]]:
        if engine.mcp is None:
            raise HTTPException(503, "MCP 가 꺼져 있습니다 (MCP_ENABLED=0).")
        try:
            return await engine.mcp.list_documents(include_test=_with_test(include_test))
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"RAG 서버 조회 실패: {exc}") from exc

    @app.delete("/api/rag/documents/{source_file:path}", dependencies=[Depends(need("edit_delete_rag"))])
    async def rag_delete(source_file: str, tier: Optional[str] = None, project_id: Optional[str] = None) -> dict[str, Any]:
        if engine.mcp is None:
            raise HTTPException(503, "MCP 가 꺼져 있습니다 (MCP_ENABLED=0).")
        try:
            res = await engine.mcp.delete_document(source_file, tier, project_id)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"RAG 문서 삭제 실패: {exc}") from exc
        engine.events.broadcast({"type": "rag", "message": f"문서 삭제: {source_file}"})
        return res

    # ------------------------------------------------------------ 경험 규칙
    @app.get("/api/rules")
    async def rules(status: Optional[str] = None) -> list[dict[str, Any]]:
        return engine.telemetry.list_rules(status)

    @app.post("/api/rules", dependencies=[Depends(need("propose_rules"))])
    async def add_rule(body: RuleBody) -> dict[str, Any]:
        try:
            # v0.62: 비슷한 규칙이 있으면 새로 만들지 않고 근거 수(evidence_count) +1
            rule = engine.telemetry.propose_rule(body.domain, body.rule_text, body.source_project_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        engine.events.broadcast({"type": "rules", "message": "새 경험 규칙 제안"})
        return rule

    def _set_rule(rule_id: str, status: str) -> dict[str, Any]:
        rule = engine.telemetry.set_rule_status(rule_id, status)
        if rule is None:
            raise HTTPException(404, "규칙을 찾을 수 없습니다.")
        engine.events.broadcast({"type": "rules", "message": f"규칙 {status}"})
        return rule

    @app.post("/api/rules/{rule_id}/approve", dependencies=[Depends(need("manage_rules"))])
    async def approve_rule(rule_id: str) -> dict[str, Any]:
        return _set_rule(rule_id, "approved")

    @app.put("/api/rules/{rule_id}", dependencies=[Depends(need("manage_rules"))])
    async def edit_rule(rule_id: str, body: RuleEditBody) -> dict[str, Any]:
        """v0.85: 설계·검토 기준 수정 (팀장)."""
        try:
            rule = engine.telemetry.update_rule(rule_id, domain=body.domain, rule_text=body.rule_text)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if rule is None:
            raise HTTPException(404, "기준을 찾을 수 없습니다.")
        engine.events.broadcast({"type": "rules", "message": "설계·검토 기준 수정"})
        return rule

    @app.delete("/api/rules/{rule_id}", dependencies=[Depends(need("manage_rules"))])
    async def delete_rule(rule_id: str) -> dict[str, Any]:
        if not engine.telemetry.delete_rule(rule_id):
            raise HTTPException(404, "기준을 찾을 수 없습니다.")
        engine.events.broadcast({"type": "rules", "message": "설계·검토 기준 삭제"})
        return {"ok": True}

    @app.post("/api/rules/{rule_id}/reject", dependencies=[Depends(need("manage_rules"))])
    async def reject_rule(rule_id: str) -> dict[str, Any]:
        return _set_rule(rule_id, "archived")

    # ------------------------------------------------------------ 비용
    @app.get("/api/telemetry/costs", dependencies=[Depends(need("view_api_costs"))])
    async def costs(days: int = 30) -> dict[str, Any]:
        d = max(1, min(days, 365))
        out = engine.telemetry.cost_summary(d)
        try:
            out["by_payer"] = engine.telemetry.cost_by_payer(d)  # v0.8: 팀 키 / 팀원 개인 키
        except Exception:  # noqa: BLE001
            out["by_payer"] = []
        return out

    @app.get("/api/events")
    async def recent_events(request: Request, project_id: Optional[str] = None, limit: int = 100) -> list[dict[str, Any]]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        visible = project_filter(ctx)
        evs = [e for e in engine.telemetry.list_events(project_id, limit=max(1, min(limit, 1000)))
               if visible(e.get("project_id", ""))]
        return evs if ctx.can("view_api_costs") else [strip_costs(e) for e in evs]

    @app.get("/api/me/recent-results")
    async def recent_results(request: Request, limit: int = 20) -> dict[str, Any]:
        """Platform 1.24.0: 모바일 「최근 AI 결과」. 서버가 켜진 뒤 끝난 AI 결과를 볼 수 있는 과제만, 새것 먼저."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        items = engine.events.recent_results(max(1, min(limit, 50)), project_filter(ctx))
        # 4.79.0 (ADR 079): 같은 실행을 작업함과 같은 번호로 부른다 — 내가 건 작업의 결과면 job_id 를 붙인다
        runs = engine.bgjobs.by_run(identity(ctx))
        for it in items:
            if it.get("run_id") and it["run_id"] in runs:
                it["job_id"] = runs[it["run_id"]]
        return {"items": items, "kept_since_restart": True}

    # ================================================================ v0.6: 운영 홈 / 팀원 / 미팅 / 산출물 / 관리자
    @app.get("/api/projects/{project_id}/flow")
    async def project_flow(project_id: str, request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        project = project_or_404(project_id)
        arts = engine.bb.list_artifacts(project_id)
        meta = ops.artifact_meta(project_id)
        if not ctx.can("view_lead_only_artifacts"):
            arts = [a for a in arts if meta.get(a.artifact_id, {}).get("visibility") != "lead_only"]
        run = engine.telemetry.latest_run(project_id)
        events = engine.telemetry.list_events(project_id, run_id=run["run_id"], limit=500) if run else []
        diff = spec_diff(project.charter, engine.bb.get_verified_summaries(project_id), {})["summary"]
        pmeta = engine.ax.project_meta(project_id)
        out = flow_stages(project, arts, meta, run, events, diff, stages=track_flow_stages(pmeta["track_type"]),
                          has_brief=bool(pmeta.get("brief")))
        out.update(track_type=pmeta["track_type"], track_name=get_track(pmeta["track_type"]).name,
                   lifecycle_stage=pmeta["lifecycle_stage"], project_code=pmeta["project_code"])
        if not ctx.can("view_artifacts"):
            for st in out["stages"]:
                st["artifacts"] = []
        shown = display_name(project_id, project.project_name, {**pmeta, "brief_title": (pmeta.get("brief") or {}).get("title", "")},
                             engine.ax.names("channel"))
        if ctx.can("view_artifacts"):
            basis, reason = engine.design_basis(project_id)
            if basis and meta.get(basis.artifact_id, {}).get("visibility") == "lead_only":
                reason = "팀 설계에는 팀에 공개된 연구 결과가 필요합니다."
            out.update(design_ready=not reason, design_reason=reason)
            out["recent_done"] = [{"id": a.artifact_id, "title": a.summary.headline, "at": a.created_at.isoformat()}
                                  for a in reversed(arts) if a.status in ("verified", "approved")][:3]
        if run:
            if engine.active_run(project_id) == run["run_id"]:
                out["running_since"] = run["started_at"]
            out.update(last_run_status=run["status"], last_activity=run.get("finished_at") or "",
                       last_intent=run["intent"] if ctx.can("view_artifacts") else "",
                       health=health_of(ctx, project_id, run, events))
            if out["health"]["damaged"]:
                out["last_intent"] = ""  # 깨진 글은 제목으로 보여 주지 않는다
        out.update(project_id=project_id, project_name=shown, busy=engine.is_busy(project_id) or project_id in design_pending,
                   run_id=run["run_id"] if run else "", spec_conflicts=diff.get("CONFLICT", 0))
        return out

    @app.get("/api/team-pulse")
    async def team_pulse(request: Request, days: int = 7, source: str = "") -> dict[str, Any]:
        ctx = need("view_team_pulse")(request)
        visible = project_filter(ctx)
        hidden = {r["project_id"] for r in ops._rows("SELECT DISTINCT project_id FROM team_activity_logs")
                  if not visible(r["project_id"])}
        out = ops.team_pulse(days=max(1, min(days, 90)), hidden_projects=hidden, source=source.strip().lower())
        byok = engine.credentials.summary() if engine.credentials is not None else {}  # v0.8: 연결 상태만 (키 정보 없음)
        mcp_used = token_store.usage_summary()
        for m in out["members"]:
            email = (m.get("email") or "").lower()
            m["byok_providers"] = byok.get(email, [])
            m["mcp_connected"] = bool(mcp_used.get(email))
        return out

    @app.get("/api/milestones")
    async def milestones(request: Request, project_id: str = "", include_done: bool = False) -> dict[str, Any]:
        ctx = need("view_milestones_meetings")(request)
        if project_id:
            ensure_visible(request, project_id)
        visible = project_filter(ctx)
        data = meetings.list_meetings_and_milestones(project_id, include_done)
        for k in ("meetings", "milestones"):
            data[k] = [x for x in data[k] if visible(x["project_id"])]
        ms = data["milestones"]
        all_ms = [x for x in ops.list_items(project_id=project_id or None, item_type="milestone",
                                            statuses=("open", "in_progress", "done")) if visible(x["project_id"])]
        data["progress"] = {"done": sum(1 for x in all_ms if x["status"] == "done"), "total": len(all_ms)}
        data["can_manage"] = ctx.can("manage_milestones_meetings")
        data["open_counts"] = {"meetings": len(data["meetings"]), "milestones": len(ms)}
        return data

    def valid_owner(email: Optional[str]) -> Optional[str]:
        """담당자는 등록된 팀원 이메일만. None 은 바꾸지 않음, 빈 값은 담당자 비우기."""
        if email is None:
            return None
        email = email.strip().lower()
        if email and not ops.get_user(email):
            raise HTTPException(400, "담당자는 팀원 목록에 있는 이메일이어야 합니다.")
        return email

    @app.get("/api/team/people")
    async def team_people(request: Request) -> dict[str, Any]:
        """Platform 1.9.0: 담당자 고르기 · 이름 표시용 활성 팀원 목록(이메일 · 이름만)."""
        need("view_milestones_meetings")(request)
        return {"people": [{"email": u["email"].lower(), "name": u.get("display_name") or u["email"].split("@")[0]}
                           for u in ops.list_users() if u.get("is_active")]}

    @app.put("/api/projects/{project_id}/owner")
    async def put_project_owner(project_id: str, body: OwnerBody, request: Request) -> dict[str, Any]:
        """Platform 1.9.0: 과제 담당자 지정. 누가 언제 바꿨는지 함께 남긴다."""
        ctx = need("manage_milestones_meetings")(request)
        ensure_visible(request, project_id)
        project_or_404(project_id)
        row = ops.set_project_owner(project_id, valid_owner(body.owner_email) or "", identity(ctx))
        try:  # 3.5.0: 과제 담당자 = 과제 PM
            engine.collab.set_pm(project_id, row.get("owner_email", ""), assigned_by=identity(ctx))
        except Exception:  # noqa: BLE001
            log.debug("PM 동기화 실패 (%s)", project_id, exc_info=True)
        audit(request, "과제 담당자 지정", project_id, row.get("owner_email", ""))
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "담당자 변경"})
        return row

    @app.post("/api/milestones")
    async def create_milestone(body: MilestoneBody, request: Request) -> dict[str, Any]:
        ctx = need("manage_milestones_meetings")(request)
        if body.project_id:
            ensure_visible(request, body.project_id)
        try:
            item = ops.upsert_item(item_type=body.item_type, project_id=body.project_id, title=body.title or "",
                                   owner_discipline=body.owner_discipline, attendees=body.attendees,
                                   due_date=body.due_date, status=body.status, agenda_or_notes=body.agenda_or_notes,
                                   source="manual", actor=identity(ctx), owner_email=valid_owner(body.owner_email))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        engine.events.broadcast({"type": "milestones", "project_id": body.project_id, "message": f"등록: {item['title']}"})
        return item

    @app.patch("/api/milestones/{item_id}")
    async def update_milestone(item_id: str, body: MilestoneBody, request: Request) -> dict[str, Any]:
        ctx = need("manage_milestones_meetings")(request)
        cur = ops.get_item(item_id)
        if cur is None:
            raise HTTPException(404, "항목을 찾을 수 없습니다.")
        ensure_visible(request, cur["project_id"])
        try:
            item = ops.upsert_item(item_type=cur["item_type"], item_id=item_id, title=body.title or cur["title"],
                                   project_id=cur["project_id"], owner_discipline=body.owner_discipline,
                                   attendees=body.attendees, due_date=body.due_date, status=body.status,
                                   agenda_or_notes=body.agenda_or_notes, actor=identity(ctx),
                                   owner_email=valid_owner(body.owner_email))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        engine.events.broadcast({"type": "milestones", "project_id": cur["project_id"],
                                 "message": f"{item['title']} → {item['status']}"})
        return item

    @app.delete("/api/milestones/{item_id}")
    async def delete_milestone(item_id: str, request: Request) -> dict[str, Any]:
        need("manage_milestones_meetings")(request)
        cur = ops.get_item(item_id)
        if cur is None:
            raise HTTPException(404, "항목을 찾을 수 없습니다.")
        ensure_visible(request, cur["project_id"])
        ops.delete_item(item_id)
        engine.events.broadcast({"type": "milestones", "project_id": cur["project_id"], "message": "삭제"})
        return {"deleted": item_id}

    @app.get("/api/library")
    async def library(request: Request, project_id: str = "", group: str = "") -> dict[str, Any]:
        """세부 산출물 라이브러리: 과제별 · 분류별 (본문 제외, 목록만)."""
        ctx = need("view_artifacts")(request)
        visible = project_filter(ctx)
        pids = [project_id] if project_id else [p["project_id"] for p in service.list_active_projects()]
        names = project_names()
        makers = engine.changes.makers("artifact", project_id)
        items: list[dict[str, Any]] = []
        for pid in pids:
            if not visible(pid):
                continue
            meta = ops.artifact_meta(pid)
            for a in engine.bb.list_artifacts(pid):
                m = meta.get(a.artifact_id, {"sub_category": "", "visibility": "team"})
                if m["visibility"] == "lead_only" and not ctx.can("view_lead_only_artifacts"):
                    continue
                g = library_group(m["sub_category"])
                if group and group != "all" and g != group:
                    continue
                items.append({"artifact_id": a.artifact_id, "project_id": pid, "project_name": names.get(pid, pid),
                              "artifact_type": a.artifact_type, "version": a.version, "status": a.status,
                              "title": a.summary.headline, "key_metrics": a.summary.key_metrics,
                              "author": a.author.name, "made_by": makers.get(a.artifact_id), "created_at": a.created_at.isoformat(),
                              "sub_category": m["sub_category"], "visibility": m["visibility"], "group": g,
                              "file_name": Path(a.content_path).name,
                              "file_url": _static_url(engine, Path(a.content_path)) if a.artifact_type == "detail" else None})
        items.sort(key=lambda x: x["created_at"], reverse=True)
        counts: dict[str, int] = {}
        for it in items:
            counts[it["group"]] = counts.get(it["group"], 0) + 1
        return {"items": items, "groups": LIBRARY_GROUPS, "counts": counts,
                "can_share": ctx.can("create_partial_share"), "can_manage": ctx.can("manage_artifacts")}

    @app.patch("/api/artifacts/{artifact_id}/meta", dependencies=[Depends(need("manage_artifacts"))])
    async def artifact_meta(artifact_id: str, body: ArtifactMetaBody, request: Request) -> dict[str, Any]:
        art = engine.bb.get_artifact(artifact_id)
        if art is None:
            raise HTTPException(404, "산출물을 찾을 수 없습니다.")
        try:
            ops.set_artifact_meta(artifact_id, sub_category=body.sub_category, visibility=body.visibility)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "산출물 분류 변경", art.project_id, f"{artifact_id} {body.model_dump(exclude_none=True)}")
        return {"artifact_id": artifact_id, **ops.artifact_meta(art.project_id)[artifact_id]}

    @app.post("/api/artifacts/share", dependencies=[Depends(need("create_partial_share"))])
    async def create_share(body: ShareBody, request: Request) -> dict[str, Any]:
        try:
            res = await asyncio.to_thread(curator.create_partial_share_package, body.artifact_ids, body.share_title,
                                          body.include_summary, body.expire_days, request_user(request.state) or "")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "부분 공유 생성", "", f"{res['title']} ({len(res['artifact_ids'])}건)")
        return res

    @app.get("/api/artifacts/shares", dependencies=[Depends(need("create_partial_share"))])
    async def list_shares() -> list[dict[str, Any]]:
        return [{k: v for k, v in s.items() if k not in ("html_path", "md_path")} | {"url": f"/share/{s['token']}"}
                for s in ops.list_shares()]

    @app.delete("/api/artifacts/shares/{token}", dependencies=[Depends(need("create_partial_share"))])
    async def revoke_share(token: str, request: Request) -> dict[str, Any]:
        if not ops.revoke_share(token):
            raise HTTPException(404, "공유 링크를 찾을 수 없습니다.")
        audit(request, "공유 링크 회수", "", token[:6])
        return {"revoked": token}

    @app.get("/share/{token}", include_in_schema=False)
    async def open_share(token: str) -> Any:
        share = ops.get_share(token)
        if share is None:
            raise HTTPException(404, "공유 링크를 찾을 수 없습니다.")
        if share["revoked"] or share["expired"]:
            return HTMLResponse("<meta charset='utf-8'><h3>만료되었거나 회수된 공유 링크입니다.</h3>", status_code=410)
        path = Path(share["html_path"])
        if not path.is_file():
            raise HTTPException(404, "공유 파일이 없습니다.")
        return HTMLResponse(path.read_text(encoding="utf-8"), headers={"X-Robots-Tag": "noindex",
                                                                         "Cache-Control": "no-store"})

    # ---- 🔒 관리자 모드: RAG 정화
    @app.get("/api/admin/rag/stats", dependencies=[Depends(need("view_rag_map"))])
    async def rag_stats(sync: bool = True, include_test: Optional[bool] = None) -> dict[str, Any]:
        return await rag_admin.get_rag_category_stats(sync=sync and engine.mcp is not None,
                                                      include_test=_with_test(include_test))

    @app.get("/api/admin/rag/documents", dependencies=[Depends(need("view_rag_map"))])
    async def rag_catalog_docs(tier: str = "", category: str = "", status: str = "",
                               include_test: Optional[bool] = None) -> list[dict[str, Any]]:
        return rag_admin.list_rag_documents(tier, category, status, include_test=_with_test(include_test))

    @app.get("/api/admin/rag/documents/{doc_id}/chunks", dependencies=[Depends(need("view_rag_map"))])
    async def rag_chunks(doc_id: str) -> list[dict[str, Any]]:
        try:
            return await rag_admin.inspect_document_chunks(doc_id)
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"청크 조회 실패: {exc}") from exc

    @app.put("/api/admin/rag/documents/{doc_id}/chunks/{chunk_id}", dependencies=[Depends(need("edit_delete_rag"))])
    async def rag_update_chunk(doc_id: str, chunk_id: str, body: ChunkBody, request: Request) -> dict[str, Any]:
        try:
            res = await rag_admin.update_chunk_text(doc_id, chunk_id, body.corrected_text)
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, f"청크 수정 실패: {exc}") from exc
        audit(request, "RAG 청크 수정", "", f"{doc_id}/{chunk_id[:8]}")
        engine.events.broadcast({"type": "rag", "message": "RAG 청크 수정"})
        return res

    @app.post("/api/admin/rag/documents/{doc_id}/action", dependencies=[Depends(need("edit_delete_rag"))])
    async def rag_action(doc_id: str, body: RagActionBody, request: Request) -> dict[str, Any]:
        try:
            res = await rag_admin.quarantine_or_delete_document(doc_id, body.action)
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, f"처리 실패: {exc}") from exc
        label = {"quarantine": "자료 검색 제외(보류)", "restore": "자료 검색 다시 포함", "delete_permanent": "자료 영구 삭제"}
        audit(request, label.get(body.action, body.action), "", res.get("source_file", doc_id))
        engine.events.broadcast({"type": "rag", "message": f"{label.get(body.action, body.action)}: {res.get('source_file', '')}"})
        return res

    @app.put("/api/admin/rag/documents/{doc_id}/category", dependencies=[Depends(need("edit_delete_rag"))])
    async def rag_category(doc_id: str, body: CategoryBody) -> dict[str, Any]:
        try:
            return rag_admin.set_document_category(doc_id, body.category)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ---- 🔒 코어 PR 2: 팀장 전용 사내 기준 자료실 (role == lead AND manage_reference_vault 이중 확인)
    vault = ReferenceVault(settings.db_path, settings.workspace_dir)
    app.state.reference_vault = vault
    from .claim_routes import install_claim_routes
    claims_of = install_claim_routes(app, engine, vault, ensure_visible, ctx_of)
    from .revision_review import install as install_revision_review
    install_revision_review(
        app, engine, detail=artifact_detail, claims=claims_of, who=lambda r: request_user(r.state) or "local",
        hidden=lambda r, pid: set() if ctx_of(r).can("view_lead_only_artifacts") else lead_only_ids(pid),
        folder=lambda pid, aid: settings.workspace_dir.resolve() / safe_name(pid) / "artifacts" / "ecad" / aid)
    from .design_box import install as install_design_box  # 4.22.0: 설계함 · 평면 정합 · 공유 보기
    install_design_box(app, engine, ensure_visible=ensure_visible, who=lambda r: request_user(r.state) or "local", audit=audit)
    from .part_select import install as install_part_select  # 4.24.0: 회로 모듈 부품 추천
    install_part_select(app, engine, ensure_visible=ensure_visible, ctx_of=ctx_of, who=lambda r: request_user(r.state) or "local", audit=audit)

    def vault_admin(request: Request) -> UserContext:
        ctx = ctx_of(request)
        if not ReferenceVault.can_manage(ctx):
            raise HTTPException(403, "권한이 없습니다.")  # 팀원에게는 자료실 존재 여부를 드러내지 않는다
        return ctx

    def _vault_error(exc: VaultError) -> HTTPException:
        return HTTPException(404 if exc.code == "NOT_FOUND" else 400, {"code": exc.code, "message": str(exc)})

    @app.get("/api/admin/reference-vault")
    async def vault_list(request: Request) -> dict[str, Any]:
        ctx = vault_admin(request)
        return await asyncio.to_thread(vault.list, SearchViewer.from_ctx(ctx))

    @app.post("/api/admin/reference-vault/upload")
    async def vault_upload(request: Request, file: UploadFile = File(...), category: str = Form(...),
                           title: str = Form(""), notes: str = Form(""), vault_id: str = Form("")) -> dict[str, Any]:
        ctx = vault_admin(request)
        from .reference_vault import MAX_UPLOAD_BYTES

        data = await file.read(MAX_UPLOAD_BYTES + 1)
        try:
            item = await asyncio.to_thread(vault.upload, category=category, title=title or (file.filename or ""),
                                           filename=file.filename or "", data=data, uploaded_by=identity(ctx) or "lead",
                                           notes=notes, vault_id=vault_id or None)
        except VaultError as exc:
            raise _vault_error(exc) from exc
        audit(request, "사내 기준 자료실 업로드", "", f"{item['category']} · rev {item['current_rev']}")
        return item

    @app.get("/api/admin/reference-vault/{vault_id}")
    async def vault_get(vault_id: str, request: Request) -> dict[str, Any]:
        ctx = vault_admin(request)
        item = await asyncio.to_thread(vault.get, vault_id, SearchViewer.from_ctx(ctx))
        if item is None:
            raise HTTPException(404, "자료가 없습니다.")
        return item

    @app.get("/api/admin/reference-vault/{vault_id}/download")
    async def vault_download(vault_id: str, request: Request) -> FileResponse:
        ctx = vault_admin(request)
        path = vault.download_path(vault_id, SearchViewer.from_ctx(ctx))
        if path is None:
            raise HTTPException(404, "자료가 없습니다.")
        audit(request, "사내 기준 자료실 다운로드", "", vault_id)
        row = vault.get_row(vault_id) or {}
        return FileResponse(path, filename=row.get("original_filename") or path.name)

    @app.put("/api/admin/reference-vault/{vault_id}/visibility")
    async def vault_visibility(vault_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = vault_admin(request)
        ext = body.get("external_llm_allowed")
        try:
            item = await asyncio.to_thread(vault.set_visibility, vault_id, str(body.get("visibility") or ""),
                                           actor=identity(ctx) or "lead",
                                           external_llm_allowed=None if ext is None else bool(ext))
        except VaultError as exc:
            raise _vault_error(exc) from exc
        audit(request, "사내 기준 자료실 공개 범위 변경", "", f"{vault_id} → {item['visibility']}")
        return item

    @app.delete("/api/admin/reference-vault/{vault_id}")
    async def vault_revoke(vault_id: str, request: Request) -> dict[str, Any]:
        ctx = vault_admin(request)
        try:
            res = await asyncio.to_thread(vault.revoke, vault_id, actor=identity(ctx) or "lead")
        except VaultError as exc:
            raise _vault_error(exc) from exc
        audit(request, "사내 기준 자료실 철회", "", vault_id)
        return res

    @app.get("/api/reference-vault/shared")
    async def vault_shared(request: Request) -> dict[str, Any]:
        """팀장이 team_readonly 로 전환한 자료만 (팀원 읽기 전용). 원본 다운로드는 제공하지 않는다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        viewer = SearchViewer("lead" if ctx.role == "lead" else "member", False, False)
        listing = await asyncio.to_thread(vault.list, viewer)
        return {"items": [i for c in listing["categories"] for i in c["items"]]}

    @app.get("/api/reference-vault/search")
    async def vault_search(request: Request, q: str = "", limit: int = 10) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        hits = await asyncio.to_thread(vault.search, q, SearchViewer.from_ctx(ctx), limit=max(1, min(limit, 30)))
        return {"items": [{k: h.get(k) for k in ("source_id", "title", "body", "part_match_level", "warnings")}
                          for h in hits]}

    # ---- 🔒 코어 PR 3: 공학 툴체인 (팀장 전용: role == lead AND manage_users_permissions 이중 확인)
    from .toolchain_manager import ToolchainError, ToolchainInstaller, ToolchainManager

    toolchains = ToolchainManager(settings.data_dir / "toolchains")
    app.state.toolchains = toolchains
    toolchain_installer = app.state.toolchain_installer = ToolchainInstaller(toolchains)
    from .fw_build import install as install_fw_build  # 4.23.0: 펌웨어 검증 빌드 한 묶음
    firmware_store = install_fw_build(app, engine, ensure_visible=ensure_visible, who=lambda r: request_user(r.state) or "local", audit=audit,
                     manager=toolchains)

    from .baseline_routes import install as install_baselines  # Engine 4.14.0: 과제 기준판 · 변경 영향
    install_baselines(app, engine, ensure_visible=ensure_visible, who=lambda r: identity(ctx_of(r)) or "local", audit=audit,
                      hidden=lambda r, pid: set() if ctx_of(r).can("view_lead_only_artifacts") else lead_only_ids(pid),
                      design=app.state.design_box, firmware=firmware_store,
                      keep_draft=lambda r, pid, kind, tid, mine, drop=False, **kw: (
                          engine.drafts.drop_target(edit_owner(r), pid, kind, tid) if drop else keep_draft(r, pid, kind, tid, mine, **kw)))
    from .planar_routes import install as install_planar  # Platform 4.92.0: 차이 행 → 평면 검토 위치 → 재검사 (5.0 단위 13)
    install_planar(app, engine, ensure_visible=ensure_visible, who=lambda r: identity(ctx_of(r)) or "local", audit=audit,
                   hidden=lambda r, pid: set() if ctx_of(r).can("view_lead_only_artifacts") else lead_only_ids(pid), accept_once=accept_once,
                   lead_only=lead_only_ids)
    from .solid_routes import install as install_solids  # Platform 4.97.0: 등록 솔리드 쌍의 정적 겹침 · 접촉 · 최소 거리 (5.0 단위 17)
    install_solids(app, engine, ensure_visible=ensure_visible, who=lambda r: identity(ctx_of(r)) or "local", audit=audit, accept_once=accept_once)
    from .eng_ext_routes import install as install_eng_ext  # Platform 4.99.0: 조립 경로 · 제조 파일 · 시뮬레이션 범위 실행 (5.0 단위 20)
    install_eng_ext(app, engine, ensure_visible=ensure_visible, who=lambda r: identity(ctx_of(r)) or "local", audit=audit, accept_once=accept_once)

    def toolchain_admin(request: Request) -> UserContext:
        ctx = ctx_of(request)
        if not (ctx.active and ctx.role == "lead" and ctx.can("manage_users_permissions")):
            raise HTTPException(403, "권한이 없습니다.")
        return ctx

    def team_change(entity: str, label: str, title: str, changes: Optional[list[dict[str, Any]]] = None, *,
                    verb: str = "수정", summary: str = "", perm: str = "manage_users_permissions") -> None:
        """파일이나 다른 저장소에 있는 팀 설정을 바꾼 일 (표에 있는 설정은 저장소가 적는다).
        changes 가 빈 목록이면 실제로 바뀐 값이 없는 저장이므로 남기지 않는다. perm: 이 이력을 볼 수 있는 권한."""
        if changes is None or changes:
            engine.changes.record(area="team", entity=entity, label=label, title=title, action="update", verb=verb,
                                  summary=summary, changes=changes or (), need=perm)

    def _tool_error(exc: ToolchainError) -> HTTPException:
        return HTTPException(404 if exc.code == "UNKNOWN_TOOL" else 400, {"code": exc.code, "message": str(exc)})

    @app.get("/api/admin/toolchains")
    async def toolchain_status(request: Request, probe: bool = False) -> dict[str, Any]:
        toolchain_admin(request)
        tools = await asyncio.to_thread(toolchains.status_all, probe)
        return {"tools": tools, "policy": toolchains.policy(), "job": toolchain_installer.snapshot(),
                "flash_tools_denied": list(toolchains.manifest.get("flash_tools_denied") or [])}

    @app.post("/api/admin/toolchains/check")
    async def toolchain_check(request: Request) -> dict[str, Any]:
        """[점검] 합성 최소 소스로 오픈 ARM GCC 링크 · .hex 생성까지 확인한다(보드 플래시 없음)."""
        toolchain_admin(request)
        from .arm_gcc_builder import self_test
        from .iar_assembler import BuildError, new_run_id

        out = settings.data_dir / "toolchains" / "self_test" / new_run_id()
        try:
            res = await asyncio.to_thread(self_test, toolchains, out)
        except BuildError as exc:
            return {"status": "build_failed", "code": exc.code, "message": str(exc)}
        audit(request, "공학 툴체인 점검", "", str(res.get("status")))
        return res

    @app.put("/api/admin/toolchains/policy")
    async def toolchain_policy(body: dict[str, Any], request: Request) -> dict[str, Any]:
        toolchain_admin(request)
        before = toolchains.policy()["auto_provision_open_tools"]
        res = toolchains.set_policy(bool(body.get("auto_provision_open_tools")))
        audit(request, "공학 툴체인 자동 설치 정책 변경", "", str(res["auto_provision_open_tools"]))
        team_change("toolchain", "공학 툴체인", "", change_log.switched(
            "자동 채우기", before, res["auto_provision_open_tools"], ("끔", "켬")))
        return res

    @app.put("/api/admin/toolchains/{tool_id}/pin")
    async def toolchain_pin(tool_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        toolchain_admin(request)
        try:
            res = toolchains.pin(tool_id, str(body.get("url") or ""), str(body.get("sha256") or ""),
                                 str(body.get("archive") or ""), str(body.get("version") or ""))
        except ToolchainError as exc:
            raise _tool_error(exc) from exc
        audit(request, "공학 툴체인 배포 주소 고정", "", f"{tool_id} · {res['sha256'][:12]}")
        team_change("toolchain", "공학 툴체인", toolchains.name(tool_id), verb="배포 주소 고정",
                    summary=f"확인 값 {res['sha256'][:12]}")
        return res

    @app.post("/api/admin/toolchains/{tool_id}/install")
    async def toolchain_install(tool_id: str, request: Request) -> dict[str, Any]:
        """서버 PC 에 설치를 시작한다. 큰 파일이라 응답은 바로 돌려주고 진행은 GET 의 job 으로 본다."""
        toolchain_admin(request)
        try:
            await asyncio.to_thread(toolchains.check_installable, tool_id, approved=True)
        except ToolchainError as exc:
            raise _tool_error(exc) from exc
        res = toolchain_installer.start([tool_id], approved=True)
        if not res["started"]:
            raise HTTPException(409, {"code": "INSTALL_RUNNING", "message": "다른 설치가 진행 중입니다. 끝난 뒤 다시 누르세요."})
        audit(request, "공학 툴체인 설치", "", tool_id)
        team_change("toolchain", "공학 툴체인", toolchains.name(tool_id), verb="설치 시작")
        return res

    @app.post("/api/admin/toolchains/install-all")
    async def toolchain_install_all(request: Request) -> dict[str, Any]:
        """서버 PC 에 없는 무료 도구를 모두 차례로 설치한다. 팀원 PC 에는 아무것도 설치하지 않는다."""
        toolchain_admin(request)
        missing = await asyncio.to_thread(toolchain_installer.missing, approved=True)
        res = toolchain_installer.start(missing, approved=True)
        if res["started"]:
            audit(request, "공학 툴체인 모두 설치", "", ", ".join(missing))
            team_change("toolchain", "공학 툴체인", "", verb="서버에 모두 설치 시작",
                        summary=" · ".join(map(toolchain_installer.manager.name, missing)))
        return res

    # ---- 🔒 관리자 모드: 권한 · 팀원 매핑 · 과제 비공개
    @app.get("/api/admin/permissions", dependencies=[Depends(need("manage_users_permissions"))])
    async def get_permissions() -> dict[str, Any]:
        return {"roles": rbac.store.load(), "labels": PERMISSION_LABELS, "locked": sorted([list(x) for x in RBAC_LOCKED]),
                "saved_path": str(rbac.store.saved_path)}

    @app.put("/api/admin/permissions", dependencies=[Depends(need("manage_users_permissions"))])
    async def put_permissions(body: dict[str, dict[str, bool]], request: Request) -> dict[str, Any]:
        before = {r: dict(p) for r, p in rbac.store.load().items()}
        try:
            roles = rbac.store.update(body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "권한 설정 변경", "", ", ".join(f"{r}.{k}={v}" for r, d in body.items() for k, v in d.items())[:200])
        for role, perms in roles.items():
            old = before.get(role, {})
            team_change("permission", "권한", ROLE_LABELS.get(role, role), [
                c for k, on in perms.items() for c in change_log.switched(PERMISSION_LABELS[k], old.get(k), on, key=k)])
        engine.events.broadcast({"type": "permissions", "message": "권한 설정이 바뀌었습니다."})
        return {"roles": roles, "labels": PERMISSION_LABELS}

    @app.post("/api/auth/signup", dependencies=[Depends(rate_limited)])
    async def signup(request: Request):
        ctx = ctx_of(request)
        if not ctx.email or ctx.active or ctx.registered or not ops.approval_required():
            raise HTTPException(403, "가입 요청 대상이 아닙니다.")
        if not ops.request_access(ctx.email):
            raise HTTPException(409, "계정 상태를 다시 확인하세요.")
        return {"status": "pending"}

    @app.put("/api/admin/approval", dependencies=[Depends(need("manage_users_permissions"))])
    async def approval(body: ApprovalBody, request: Request):
        ctx = ctx_of(request)
        if not ctx.local and not ctx.registered and (ctx.email or "").lower() not in settings.lead_emails:
            raise HTTPException(403, "등록된 관리자가 변경할 수 있습니다.")
        if body.required and not settings.require_cf_access:
            raise HTTPException(409, "먼저 REQUIRE_CF_ACCESS=true로 회사 로그인을 적용하세요.")
        ops.set_approval(body.required)
        if body.required:
            for email in hub.online_emails():
                if not mcp_user(email)["active"]:
                    revoke_sessions(email)
        audit(request, "가입 승인제 변경", "", str(body.required))
        return {"required": ops.approval_required()}

    @app.post("/api/admin/users/{email}/approve", dependencies=[Depends(need("manage_users_permissions"))])
    async def approve_signup(email: str, request: Request):
        if not ops.approve_access(email):
            raise HTTPException(409, "승인 대기 중인 요청만 승인할 수 있습니다.")
        audit(request, "가입 승인", "", email)
        return {"status": "active"}

    @app.post("/api/admin/users/{email}/reject", dependencies=[Depends(need("manage_users_permissions"))])
    async def reject_signup(email: str, request: Request):
        if not ops.reject_access(email):
            raise HTTPException(409, "승인 대기 중인 요청만 거절할 수 있습니다.")
        audit(request, "가입 거절", "", email)
        return {"status": "rejected"}

    def revoke_sessions(email: str):
        token_store.revoke_all(email.lower())
        for conn in hub.connections(email):
            hub.unregister(conn)

    def protect_admin(request: Request, email: str):
        if email.strip().lower() in (*settings.lead_emails, identity(ctx_of(request)).lower()):
            raise HTTPException(409, "본인과 지정된 관리자 계정은 정지·삭제·역할 변경할 수 없습니다.")

    # ------------------------------------------------------------ Platform 4.40.0: Slack 리듬 공통 기반 (ADR 052)
    @app.get("/api/me/notify-prefs")
    async def my_notify_prefs(request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        user = ops.get_user(email) or {}
        return {"prefs": engine.notices.prefs(email), "slack_linked": bool(user.get("slack_user_id")),
                "policy": {"quiet_start": engine.notices.policy.quiet_start.strftime("%H:%M"),
                           "quiet_end": engine.notices.policy.quiet_end.strftime("%H:%M"),
                           "daily_cap": engine.notices.policy.daily_cap,
                           "bundle_minutes": engine.notices.policy.bundle_minutes},
                "recent": [notice_public(r) for r in engine.notices.recent(email, 20)]}

    @app.put("/api/me/notify-prefs")
    async def put_notify_prefs(body: dict[str, Any], request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        kind = str(body.get("kind") or "")
        if kind not in NOTICE_KINDS:
            raise HTTPException(400, "알 수 없는 알림 종류입니다.")
        try:
            prefs = engine.notices.set_pref(email, kind, bool(body.get("enabled")))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"prefs": prefs}

    @app.get("/api/admin/slack/mapping", dependencies=[Depends(need("manage_users_permissions"))])
    async def slack_mapping() -> dict[str, Any]:
        """시범 준비(W0): 활성 계정 중 Slack 미연결 · 워크스페이스에 없는 ID · AX 계정이 없는 Slack 멤버."""
        n = app.state.notifier
        fn = getattr(n, "mapping_report", None) if n is not None else None
        if fn is not None:
            return await fn()
        report = build_mapping_report(ops.list_users(), None)
        report["briefing_channel"] = {"configured": bool(settings.slack_briefing_channel_id), "ok": False,
                                      "reason": "Slack 이 연결되지 않아 채널을 확인하지 못함"}
        return report

    @app.get("/api/admin/scheduler", dependencies=[Depends(need("manage_users_permissions"))])
    async def scheduler_status() -> dict[str, Any]:
        sched = engine.scheduler
        since = datetime.now(timezone.utc) - timedelta(days=7)
        return {"enabled": sched.enabled, "running": sched._task is not None and not sched._task.done(),
                "jobs": sched.status(), "notices_7d": engine.notices.stats(since),
                "briefing_channel_id": settings.slack_briefing_channel_id, "sheet": engine.sheet.state()}

    @app.post("/api/admin/sheet-sync", dependencies=[Depends(need("manage_users_permissions"))])
    async def sheet_sync_now() -> dict[str, Any]:
        """4.41.0: 연구소 일정 시트를 지금 다시 읽는다 (읽기 전용 · 시트는 바꾸지 않음)."""
        res = await engine.sheet.sync(engine.briefing.team_names())
        return {**res, "sheet": engine.sheet.state()}

    @app.get("/api/admin/briefing/preview", dependencies=[Depends(need("manage_users_permissions"))])
    async def briefing_preview(request: Request, email: str = "", day: str = "") -> dict[str, Any]:
        """4.41.0: 아침 브리핑 미리 보기. 보내지 않고 채널 글과 한 사람의 DM 을 만든다."""
        try:
            target_day = date.fromisoformat(day) if day else datetime.now(timezone(timedelta(hours=9))).date()
        except ValueError as exc:
            raise HTTPException(400, "day 는 YYYY-MM-DD 입니다.") from exc
        who = (email or identity(need("manage_users_permissions")(request))).strip().lower()
        user = ops.get_user(who)
        if user is None:
            raise HTTPException(404, "등록된 팀원이 아닙니다.")
        text, blocks = engine.briefing.team_message(target_day)
        personal = engine.briefing.personal(user, target_day)
        return {"day": target_day.isoformat(), "team": {"text": text, "blocks": blocks},
                "personal": {"text": personal[0], "blocks": personal[1]} if personal else None,
                "absent": engine.briefing.absent(target_day), "sheet": engine.sheet.state()}

    @app.put("/api/admin/scheduler/{job_id}", dependencies=[Depends(need("manage_users_permissions"))])
    async def set_scheduler_job(job_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """기능별 켜기 · 끄기: 문제가 생기면 배포 없이 그 정시 작업만 멈춘다."""
        sched = engine.scheduler
        job = sched.get(job_id)
        if job is None:
            raise HTTPException(404, "없는 정시 작업입니다.")
        before = sched.is_enabled(job_id)
        try:
            after = sched.set_enabled(job_id, bool(body.get("enabled")),
                                      by=identity(need("manage_users_permissions")(request)))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "정시 작업 켜기 · 끄기", "", f"{job.label} · {'켬' if after else '끔'}")
        team_change("scheduler", "정시 발송", job.label, change_log.switched("사용", before, after, ("끔", "켬")))
        return {"jobs": sched.status()}

    # ---------------------------------------------------------------- 4.42.0 주간업무보고 (ADR 054)
    def _report_week(value: str = "") -> date:
        from .weekly_report import report_week

        try:
            d = date.fromisoformat(value) if value else datetime.now(timezone(timedelta(hours=9))).date()
        except ValueError as exc:
            raise HTTPException(400, "week 는 YYYY-MM-DD 입니다.") from exc
        return report_week(d)

    @app.get("/api/weekly/me")
    async def my_weekly(request: Request, week: str = "") -> dict[str, Any]:
        """내가 맡은 보고 과제, 이번 주 계획(지난 보고의 다음 주 계획), 이미 낸 값."""
        _ctx, email = me_or_403(request)
        wk = _report_week(week)
        store = engine.weekly
        saved = {e["item_id"]: e for e in store.entries(wk, email=email)}
        return {"week": wk.isoformat(), "locked": store.is_locked(wk), "due": engine.weekly_flow.deadline_text(wk),
                "items": [{"id": i["id"], "title": i["title"], "this_week_plan": store.last_plan(i["id"], email, wk),
                           "result": (saved.get(i["id"]) or {}).get("result", ""),
                           "plan": (saved.get(i["id"]) or {}).get("plan", ""),
                           "submitted_at": (saved.get(i["id"]) or {}).get("submitted_at", "")}
                          for i in store.items_for(email)]}

    @app.get("/api/weekly/me/draft")
    async def my_weekly_draft(request: Request, week: str = "") -> dict[str, Any]:
        """Engine 4.13.0: 제출 전 개인 초안. 사용자는 로그인 세션에서만 정한다(다른 사람 초안은 읽지 못한다)."""
        _ctx, email = me_or_403(request)
        wk = _report_week(week)
        return {**engine.weekly_flow.draft_view(email, wk, run=engine.weekly.run(wk, email)),
                "ai": engine.weekly_copilot.status(email, wk), "ai_settings": engine.weekly.ai_settings(email),
                "pilot": engine.weekly_links.mine(email, wk)}

    @app.post("/api/weekly/me/draft/generate")
    async def generate_weekly_draft(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """「내 AI로 작성」: 본인 PC 의 본인 구독으로만 쓴다. 바로 돌아오고 작업은 이어진다."""
        _ctx, email = me_or_403(request)
        wk = _report_week(str(body.get("week") or ""))
        if engine.weekly.is_locked(wk):
            raise HTTPException(409, "이번 주 보고는 이미 확정되었습니다.")
        if not engine.weekly.items_for(email):
            raise HTTPException(400, "맡은 보고 과제가 없습니다.")
        return {"ai": engine.weekly_copilot.start_manual(email, wk)}

    def _draft_call(body: dict[str, Any], request: Request) -> tuple[str, date, str]:
        _ctx, email = me_or_403(request)
        wk = _report_week(str(body.get("week") or ""))
        if engine.weekly.is_locked(wk):
            raise HTTPException(409, "이번 주 보고는 이미 확정되었습니다.")
        item_id = str(body.get("item_id") or "")
        if item_id not in {i["id"] for i in engine.weekly.items_for(email)}:
            raise HTTPException(400, "맡지 않은 보고 과제입니다.")
        return email, wk, item_id

    @app.post("/api/weekly/me/draft/answer")
    async def answer_weekly_question(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """확인 질문 선택지 하나를 고른다. 바뀌는 칸만 바꾸고 다른 과제 · 사람이 고친 문장은 그대로 둔다."""
        email, wk, item_id = _draft_call(body, request)
        try:
            engine.weekly_flow.answer_question(email, wk, item_id, str(body.get("choice") or ""), via="web")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return engine.weekly_flow.draft_view(email, wk, run=engine.weekly.run(wk, email))

    @app.post("/api/weekly/me/draft/revise")
    async def revise_weekly_draft(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """말로 한 칸 고치기 → 본인 AI 가 수정안을 만든다. 바로 반영하지 않고 변경 전후를 보인다."""
        email, wk, item_id = _draft_call(body, request)
        try:
            got = engine.weekly_copilot.start_revision(email, wk, item_id, str(body.get("field") or ""),
                                                       str(body.get("instruction") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"revision": got}

    @app.post("/api/weekly/me/draft/proposal")
    async def decide_weekly_proposal(body: dict[str, Any], request: Request) -> dict[str, Any]:
        email, wk, item_id = _draft_call(body, request)
        try:
            engine.weekly_copilot.decide_revision(email, wk, item_id, bool(body.get("accept")))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return engine.weekly_flow.draft_view(email, wk, run=engine.weekly.run(wk, email))

    # ---------------------------------------------------------------- Platform 4.94.0 · 5.0 단위 15 (ADR 096)
    @app.get("/api/weekly/me/check")
    async def check_weekly_item(request: Request, item_id: str = "", week: str = "") -> dict[str, Any]:
        """「이대로 진행해도 돼?」(S17 보고 행). 읽기만 한다. 바꿀 줄이 있으면 변경 전후를 함께 준다."""
        _ctx, email = me_or_403(request)
        wk = _report_week(week)
        try:
            return engine.weekly_links.check(email, wk, item_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/weekly/me/draft/split")
    async def split_weekly_draft(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """완료 기록이 없는 실적 줄만 다음 주 계획으로 옮긴다. 본인이 고른 줄만, 판본이 맞을 때만."""
        from .weekly_report import DraftConflict

        email, wk, item_id = _draft_call(body, request)
        lines = body.get("lines")
        if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
            raise HTTPException(400, "lines 는 옮길 실적 줄 목록입니다.")
        version = body.get("version")
        try:
            engine.weekly_links.split(email, wk, item_id, lines, int(version) if version is not None else None)
        except DraftConflict as exc:
            raise HTTPException(409, {"message": "다른 곳에서 먼저 고친 초안입니다. 다시 확인해 주세요.",
                                      "version": exc.current["version"]}) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return engine.weekly_flow.draft_view(email, wk, run=engine.weekly.run(wk, email))

    @app.get("/api/weekly/me/ai-settings")
    async def my_weekly_ai_settings(request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        return {"settings": engine.weekly.ai_settings(email), "priority": engine_ai_priority(email)}

    @app.put("/api/weekly/me/ai-settings")
    async def put_weekly_ai_settings(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """내 AI 연결 → 주간보고 자동 작성. 우선 모델은 기존 개인 설정(구독 순서)을 따른다."""
        _ctx, email = me_or_403(request)
        scope = body.get("scope")
        if scope is not None and not isinstance(scope, list):
            raise HTTPException(400, "scope 는 목록입니다.")
        try:
            got = engine.weekly.set_ai_settings(email, enabled=body.get("enabled"), scheduled=body.get("scheduled"),
                                                allow_switch=body.get("allow_switch"), scope=scope,
                                                weekly_cap=body.get("weekly_cap"), style=body.get("style"),
                                                auto_submit=body.get("auto_submit"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"settings": got, "priority": engine_ai_priority(email)}

    def engine_ai_priority(email: str) -> list[str]:
        from .ai_prefs import AiPrefs

        try:
            return AiPrefs(engine.settings.db_path).priority(email)
        except Exception:  # noqa: BLE001
            return []

    @app.patch("/api/weekly/me/draft")
    async def edit_weekly_draft(body: dict[str, Any], request: Request) -> dict[str, Any]:
        from .weekly_report import DraftConflict

        _ctx, email = me_or_403(request)
        wk = _report_week(str(body.get("week") or ""))
        item_id = str(body.get("item_id") or "")
        version = body.get("version")
        try:
            engine.weekly.save_draft(wk, email, item_id,
                                     result=str(body["result"]) if body.get("result") is not None else None,
                                     plan=str(body["plan"]) if body.get("plan") is not None else None,
                                     base_version=int(version) if version is not None else None, via="web")
        except DraftConflict as exc:
            raise HTTPException(409, {"message": str(exc), "version": exc.current["version"],
                                      "changed": exc.changed_lines()}) from exc
        except PermissionError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return engine.weekly_flow.draft_view(email, wk)

    @app.put("/api/weekly/me")
    async def submit_weekly(body: dict[str, Any], request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        wk = _report_week(str(body.get("week") or ""))
        if body.get("from_draft"):  # Engine 4.13.0: 확인한 개인 초안을 같은 제출 경로로
            from .weekly_report import DraftConflict

            versions = body.get("versions") or {}
            if not isinstance(versions, dict):
                raise HTTPException(400, "versions 는 {과제 id: 판본} 입니다.")
            try:
                entries = engine.weekly_flow.submit_drafts(email, wk, versions={str(k): int(v) for k, v in versions.items()},
                                                           via="web")
                await engine.weekly_flow.mark_submitted_everywhere(email, wk)  # Slack 요청 DM 도 「제출함」으로
            except DraftConflict as exc:
                raise HTTPException(409, {"message": str(exc), "version": exc.current["version"]}) from exc
            except PermissionError as exc:
                raise HTTPException(409, str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            return {"week": wk.isoformat(), "entries": entries}
        answers = body.get("answers")
        if not isinstance(answers, dict) or not answers:
            raise HTTPException(400, "answers 는 {과제 id: {result, plan}} 입니다.")
        clean = {str(k): {"result": str((v or {}).get("result") or ""), "plan": str((v or {}).get("plan") or "")}
                 for k, v in answers.items()}
        try:
            entries = engine.weekly.submit(wk, email, clean, via="web")
        except PermissionError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"week": wk.isoformat(), "entries": entries}

    # ---------------------------------------------------------------- 4.46.0 (ADR 057) @AX 프로세스 도우미 · 절차 문서
    def _proc_user(request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        row = ops.get_user(email)
        if row is None or not row.get("is_active"):
            if email in settings.lead_emails:
                return {"email": email, "role": "lead", "is_active": True, "display_name": email.split("@")[0]}
            raise HTTPException(403, "AX 에 등록된 팀원만 쓸 수 있습니다.")
        return row

    def _proc_out(p: dict[str, Any], *, full: bool = False) -> dict[str, Any]:
        keep = ("id", "title", "aliases", "owner_email", "version", "ready", "active", "updated_at")
        out = {k: p[k] for k in keep}
        if full:
            out.update(parsed=p["parsed"], body=p["body"])
        return out

    @app.get("/api/procedures")
    async def list_procedures(request: Request) -> dict[str, Any]:
        _proc_user(request)
        return {"procedures": [_proc_out(p) for p in engine.procedures.list()],
                "enabled": engine.procedure_helper.enabled}

    @app.get("/api/procedures/{procedure_id}")
    async def get_procedure(procedure_id: str, request: Request) -> dict[str, Any]:
        user = _proc_user(request)
        p = engine.procedures.get(procedure_id)
        if p is None or (not p["active"] and user.get("role") != "lead"):
            raise HTTPException(404, "없는 절차입니다.")
        return {"procedure": _proc_out(p, full=True), "template": engine.procedure_helper.template_for(p),
                "can_write": bool(engine.procedure_helper.can_write(user, p))}

    @app.post("/api/procedures/ask")
    async def ask_procedure(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """웹에서 묻기. Slack 과 같은 판정 · 기록(질문 기록, 미등록이면 팀장 등록 요청)을 지난다."""
        user = _proc_user(request)
        q = str(body.get("question") or "").strip()
        if not q:
            raise HTTPException(400, "질문이 없습니다.")
        if not engine.procedure_helper.enabled:
            raise HTTPException(409, "절차 도우미가 꺼져 있습니다.")
        out = await engine.procedure_helper.answer(q, user, place="web")
        ask = out.get("ask") or {}
        proc = engine.procedures.get(ask.get("procedure_id", "")) if ask.get("outcome") == "answered" else None
        return {"text": out["text"], "ask": ask or None, "procedure": _proc_out(proc, full=True) if proc else None}

    @app.post("/api/procedures/asks/{ask_id}/rate")
    async def rate_procedure_answer(ask_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        user = _proc_user(request)
        try:
            ask = engine.procedure_helper.rate(ask_id, str(body.get("rating") or ""), user, str(body.get("note") or ""))
        except KeyError as exc:
            raise HTTPException(404, "없는 질문입니다.") from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ask": ask}

    @app.put("/api/procedures/{procedure_id}/body")
    async def put_procedure_body(procedure_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """팀장 또는 작성 담당. 양식에 맞지 않으면 422 와 고칠 점."""
        user = _proc_user(request)
        try:
            p, errors = engine.procedure_helper.set_body(procedure_id, str(body.get("body") or ""), user)
        except KeyError as exc:
            raise HTTPException(404, "없는 절차입니다.") from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        if errors:
            raise HTTPException(422, {"errors": errors})
        return {"procedure": _proc_out(p, full=True)}

    @app.get("/api/admin/procedures", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_procedures() -> dict[str, Any]:
        return {"procedures": [_proc_out(p) for p in engine.procedures.list(include_inactive=True)],
                "stats": engine.procedures.stats(), "reviews": engine.procedures.open_reviews()}

    @app.post("/api/admin/procedures", dependencies=[Depends(need("manage_users_permissions"))])
    async def add_procedures(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """절차 이름을 한 줄에 하나씩 (번호 · 글머리표는 뺌, 있는 이름은 건너뜀)."""
        text = str(body.get("text") or "")
        if not text.strip():
            raise HTTPException(400, "절차 이름이 없습니다.")
        try:
            added = engine.procedure_helper.add_titles(text, identity(need("manage_users_permissions")(request)))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"added": [_proc_out(p) for p in added]}

    @app.put("/api/admin/procedures/{procedure_id}", dependencies=[Depends(need("manage_users_permissions"))])
    async def update_procedure(procedure_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        aliases = body.get("aliases")
        if aliases is not None and not isinstance(aliases, list):
            raise HTTPException(400, "aliases 는 문자열 목록입니다.")
        try:
            p = engine.procedure_helper.edit(
                procedure_id, by=identity(need("manage_users_permissions")(request)), title=body.get("title"),
                aliases=[str(a) for a in aliases] if aliases is not None else None,
                owner=str(body["owner_email"]) if body.get("owner_email") is not None else None,
                active=bool(body["active"]) if "active" in body else None)
        except KeyError as exc:
            raise HTTPException(404, "없는 절차입니다.") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"procedure": _proc_out(p)}

    @app.post("/api/admin/procedures/reviews/{ask_id}/close", dependencies=[Depends(need("manage_users_permissions"))])
    async def close_procedure_review(ask_id: str, request: Request) -> dict[str, Any]:
        try:
            ask = engine.procedure_helper.close_review(ask_id, identity(need("manage_users_permissions")(request)))
        except KeyError as exc:
            raise HTTPException(404, "없는 질문입니다.") from exc
        return {"ask": ask}

    @app.get("/api/admin/weekly/items", dependencies=[Depends(need("manage_users_permissions"))])
    async def weekly_items() -> dict[str, Any]:
        return {"items": engine.weekly.items(include_inactive=True)}

    @app.post("/api/admin/weekly/items", dependencies=[Depends(need("manage_users_permissions"))])
    async def add_weekly_items(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """과제 이름을 한 줄에 하나씩 붙여 넣는다 (들여 쓴 세부 줄 · 번호 · 글머리표는 뺌, 있는 이름은 건너뜀)."""
        text = str(body.get("text") or "")
        if not text.strip():
            raise HTTPException(400, "과제 이름이 없습니다.")
        try:
            added = engine.weekly_flow.add_items(text, identity(need("manage_users_permissions")(request)))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"added": added, "items": engine.weekly.items(include_inactive=True)}

    @app.put("/api/admin/weekly/items/{item_id}", dependencies=[Depends(need("manage_users_permissions"))])
    async def update_weekly_item(item_id: str, body: dict[str, Any]) -> dict[str, Any]:
        owners = body.get("owners")
        if owners is not None and not isinstance(owners, list):
            raise HTTPException(400, "owners 는 이메일 목록입니다.")
        links = body.get("project_ids")
        if links is not None and not isinstance(links, list):
            raise HTTPException(400, "project_ids 는 AX 과제 id 목록입니다.")
        try:
            item = engine.weekly_flow.set_item(
                item_id, title=body.get("title"), owners=[str(o) for o in owners] if owners is not None else None,
                active=bool(body["active"]) if "active" in body else None,
                sort_order=int(body["sort_order"]) if body.get("sort_order") is not None else None,
                project_ids=[str(x) for x in links] if links is not None else None)
            item["project_ids"] = engine.weekly.projects_of(item_id)
        except KeyError as exc:
            raise HTTPException(404, "없는 보고 과제입니다.") from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"item": item}

    @app.get("/api/admin/weekly/setup", dependencies=[Depends(need("manage_users_permissions"))])
    async def weekly_setup() -> dict[str, Any]:
        """Engine 4.13.0: 양식 · 과제 · 담당 · AX 과제 연결 점검. 이름이 비슷한 과제는 후보로만 보인다."""
        return engine.weekly_flow.setup_check()

    @app.get("/api/admin/weekly/status", dependencies=[Depends(need("manage_users_permissions"))])
    async def weekly_status(week: str = "") -> dict[str, Any]:
        """제출 현황과 들어온 값 (4.44.0 보고서 초안의 입력)."""
        wk = _report_week(week)
        return {**engine.weekly.status(wk), "due": engine.weekly_flow.deadline_text(wk),
                "draft_stale": engine.weekly_flow.draft_stale(wk),
                "items": engine.weekly.items(), "entries": engine.weekly.entries(wk)}

    @app.put("/api/admin/weekly/lock", dependencies=[Depends(need("manage_users_permissions"))])
    async def lock_weekly(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """주간보고 확정 · 확정 풀기. 확정된 주는 팀원이 고칠 수 없다."""
        wk = _report_week(str(body.get("week") or ""))
        before = engine.weekly.is_locked(wk)
        if body.get("locked", True):
            engine.weekly.lock(wk, identity(need("manage_users_permissions")(request)))
        else:
            engine.weekly.unlock(wk)
        after = engine.weekly.is_locked(wk)
        team_change("weekly_lock", "주간보고 확정", wk.isoformat(), change_log.switched("확정", before, after, ("열림", "확정")))
        return engine.weekly.status(wk)

    # ---------------------------------------------------------------- 4.44.0 주간보고 양식 · 초안 (ADR 055)
    def _template_public(tpl: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
        if tpl is None:
            return None
        return {k: tpl[k] for k in ("id", "filename", "sha256", "uploaded_by", "uploaded_at", "analysis")}

    @app.get("/api/admin/weekly/template", dependencies=[Depends(need("manage_users_permissions"))])
    async def weekly_template() -> dict[str, Any]:
        plan = engine.weekly_flow.template_import()
        return {"template": _template_public(engine.weekly.template()), "headings": plan["new"], "similar": plan["similar"]}

    @app.post("/api/admin/weekly/template", dependencies=[Depends(need("manage_users_permissions"))])
    async def upload_weekly_template(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        """쓰던 주간보고 .pptx 를 양식으로 둔다 (서버 data 폴더에만 저장)."""
        from .weekly_flow import MAX_TEMPLATE_BYTES

        data = await file.read(MAX_TEMPLATE_BYTES + 1)
        try:
            tpl = engine.weekly_flow.register_template(data, file.filename or "", identity(need("manage_users_permissions")(request)))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"template": _template_public(tpl), "headings": engine.weekly_flow.template_headings()}

    @app.post("/api/admin/weekly/items/from-template", dependencies=[Depends(need("manage_users_permissions"))])
    async def import_weekly_items(request: Request) -> dict[str, Any]:
        """양식의 과제 머리 줄(「기타」 제외)을 보고 과제로 넣는다. 이미 있는 이름은 건너뛴다."""
        similar = engine.weekly_flow.template_import()["similar"]   # 4.18.0: 비슷한 이름은 넣지 않고 후보로만
        try:
            added = engine.weekly_flow.import_template_items(identity(need("manage_users_permissions")(request)))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"added": added, "similar": similar, "items": engine.weekly.items(include_inactive=True)}

    @app.post("/api/admin/weekly/draft", dependencies=[Depends(need("manage_users_permissions"))])
    async def make_weekly_draft(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """지금까지 들어온 입력으로 초안을 새 판으로 만든다 (받는 것은 GET)."""
        wk = _report_week(str(body.get("week") or ""))
        try:
            draft = engine.weekly_flow.make_draft(wk, by=identity(need("manage_users_permissions")(request)))
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {k: draft[k] for k in ("week", "version", "filename", "created_at", "result")}

    # ---------------------------------------------------------------- Engine 4.18.0 · 금요일 취합 화면 · 양식 시험 출력 (ADR 071)
    @app.get("/api/admin/weekly/board", dependencies=[Depends(need("manage_users_permissions"))])
    async def weekly_board(week: str = "") -> dict[str, Any]:
        """팀장 웹 「주간보고 취합」: 준비 점검 · 양식 대조 · 제출 현황 · 제출본 취합 미리보기 · 초안 뒤 바뀐 줄. 개인 초안은 읽지 않는다."""
        from .weekly_collect import board

        wk = _report_week(week)
        return {**board(engine.weekly_flow, wk), "pilot": engine.weekly_links.team(wk)}  # 5.0 단위 15: 팀 합계만

    @app.post("/api/admin/weekly/template/trial", dependencies=[Depends(need("manage_users_permissions"))])
    async def weekly_template_trial(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """원본 양식 복사본에 과제 하나만 시험 줄로 넣는다. 팀 초안 판본으로 남기지 않는다."""
        from .weekly_collect import trial

        try:
            return trial(engine.weekly_flow, str(body.get("item_id") or ""), identity(need("manage_users_permissions")(request)))
        except KeyError as exc:
            raise HTTPException(404, "없는 보고 과제입니다.") from exc
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/admin/weekly/template/trial", dependencies=[Depends(need("manage_users_permissions"))])
    async def weekly_template_trial_file() -> FileResponse:
        from .weekly_collect import trial_file, trial_info

        path, info = trial_file(engine.weekly_flow), trial_info(engine.weekly_flow)
        if path is None or info is None:
            raise HTTPException(404, "시험 출력이 없습니다.")
        return FileResponse(str(path), filename=info.get("filename") or "시험출력.pptx",
                            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation")

    @app.get("/api/admin/weekly/draft", dependencies=[Depends(need("manage_users_permissions"))])
    async def weekly_draft_file(week: str = "") -> FileResponse:
        wk = _report_week(week)
        draft = engine.weekly.draft(wk)
        if draft is None or not Path(draft["stored_path"]).exists():
            raise HTTPException(404, "이 주의 초안이 없습니다.")
        return FileResponse(draft["stored_path"], filename=draft["filename"],
                            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation")

    @app.get("/api/admin/users", dependencies=[Depends(need("manage_users_permissions"))])
    async def list_users() -> dict[str, Any]:
        users = ops.list_users()
        for user in users:
            user["account_status"] = "active" if user["is_active"] else ops.access_state(user["email"])
        return {"users": users, "approval_required": ops.approval_required(), "roles": rbac.store.roles(),
                "lead_emails": list(settings.lead_emails), "default_role": settings.default_role}

    @app.put("/api/admin/users/{email}", dependencies=[Depends(need("manage_users_permissions"))])
    async def put_user(email: str, body: UserBody, request: Request) -> dict[str, Any]:
        email = email.strip().lower()
        if ops.access_state(email) == "pending":
            raise HTTPException(409, "가입 요청을 먼저 승인하거나 거절하세요.")
        if body.is_active is False or (body.role is not None and body.role != "lead"):
            protect_admin(request, email)
        if body.slack_user_id:
            linked = ops.get_user_by_slack(body.slack_user_id.strip())
            if linked and linked["email"] != email:
                raise HTTPException(409, "이미 등록된 Slack ID입니다.")
        if body.role is not None and body.role not in rbac.store.roles():
            raise HTTPException(400, f"역할은 {rbac.store.roles()} 중 하나여야 합니다.")
        try:
            user = ops.upsert_user(email, **body.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not user["is_active"]:
            revoke_sessions(email)
        audit(request, "팀원 매핑 저장", "", f"{email} ({user['role']}, active={user['is_active']})")
        return user

    @app.delete("/api/admin/users/{email}", dependencies=[Depends(need("manage_users_permissions"))])
    async def delete_user(email: str, request: Request) -> dict[str, Any]:
        protect_admin(request, email)
        if not ops.delete_user(email):
            raise HTTPException(404, "팀원을 찾을 수 없습니다.")
        revoke_sessions(email)
        audit(request, "팀원 매핑 삭제", "", email)
        return {"deleted": email}

    @app.put("/api/admin/projects/{project_id}/private", dependencies=[Depends(need("manage_users_permissions"))])
    async def put_private(project_id: str, body: PrivateBody, request: Request) -> dict[str, Any]:
        project_or_404(project_id)
        ops.set_project_private(project_id, body.is_private)
        audit(request, "과제 비공개 설정" if body.is_private else "과제 공개 설정", project_id)
        return {"project_id": project_id, "is_private": body.is_private}

    # ================================================================ v0.8: 요청자(BYOK) · 팀원 MCP · 드릴다운 · 내 모델 설정
    def identity(ctx: UserContext) -> str:
        """개인 키·토큰의 주인 이메일. 이 PC 직접 접속(local)이면 LEAD_EMAILS 첫 번째 (없으면 'local')."""
        if ctx.local or ctx.email in (None, "", "local"):
            return settings.lead_emails[0] if (ctx.local and settings.lead_emails) else ("local" if ctx.local else "")
        return (ctx.email or "").lower()

    # ================================================================ 4.86.0: 동시 수정 · 개인 초안 (5.0 단위 09, ADR 086)
    def edit_me(request: Request) -> str:
        return identity(ctx_of(request)) or ""

    def edit_owner(request: Request) -> str:
        """개인 초안의 주인: 불변 계정 번호(ADR 078). 메일을 바꿔도 초안이 따라간다."""
        me = edit_me(request)
        return ops.account_id(me) if me else ""

    def keep_draft(request: Request, project_id: str, kind: str, target_id: str, mine: dict[str, Any], *,
                   base: Optional[dict[str, Any]] = None, label: str = "", reason: str = "") -> Optional[dict[str, Any]]:
        """저장하지 못한 내 입력을 본인만 보는 초안으로 남긴다. 남기지 못해도 충돌 응답은 그대로 간다."""
        owner = edit_owner(request)
        if not owner or not mine:
            return None
        try:
            d = engine.drafts.keep(owner, project_id, kind, target_id, mine, base=base, label=label, reason=reason)
        except Exception:  # noqa: BLE001
            log.warning("개인 초안을 남기지 못했습니다 (%s %s)", kind, project_id, exc_info=True)
            return None
        return {"id": d["id"], "kind": d["kind"], "target_id": d["target_id"], "updated_at": d["updated_at"]}

    @app.get("/api/me/edit-drafts")
    async def my_edit_drafts(request: Request, project_id: str = "", kind: str = "", target_id: str = "") -> dict[str, Any]:
        """본인의 개인 초안만. 팀장 · 관리자도 남의 초안은 볼 수 없다(주소에 남의 번호를 넣는 길이 없다)."""
        if project_id:
            ensure_visible(request, project_id)
        owner = edit_owner(request)
        items = engine.drafts.list(owner, project_id, kind, target_id)
        if not project_id:  # 지금 볼 수 없는 과제의 초안은 목록에서 뺀다(권한 회수)
            ctx = ctx_of(request)
            see = project_filter(ctx)
            items = [d for d in items if ctx.active and see(d["project_id"])]
        return {"items": items}

    @app.post("/api/me/edit-drafts")
    async def keep_my_edit_draft(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """[내 초안에 보관]. 팀 기록을 바꾸지 않는다."""
        project_id = str(body.get("project_id") or "")
        ensure_visible(request, project_id)
        owner = edit_owner(request)
        if not owner:
            raise HTTPException(403, "로그인한 계정만 초안을 남길 수 있습니다.")
        mine = body.get("mine")
        if not isinstance(mine, dict) or not mine:
            raise HTTPException(400, "남길 입력이 없습니다.")
        try:
            return engine.drafts.keep(owner, project_id, str(body.get("kind") or ""), str(body.get("target_id") or ""), mine,
                                      base=body.get("base") if isinstance(body.get("base"), dict) else None,
                                      label=str(body.get("label") or ""), reason="kept")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/me/edit-drafts/{draft_id}")
    async def drop_my_edit_draft(draft_id: str, request: Request) -> dict[str, Any]:
        if not engine.drafts.drop(edit_owner(request), draft_id):
            raise HTTPException(404, "초안을 찾을 수 없습니다.")
        return {"dropped": draft_id}

    def mcp_user(email: str) -> Optional[dict[str, Any]]:
        u = ops.get_user(email)
        if u is not None:
            role = u["role"]
            active = bool(u["is_active"])
        else:
            role = "lead" if email.lower() in settings.lead_emails else settings.default_role
            active = email.lower() in settings.lead_emails or not ops.approval_required()
        return {"email": email.lower(), "role": role, "active": active,
                "permissions": rbac.store.for_role(role if active else "__none__"),
                "display_name": (u or {}).get("display_name") or email.split("@")[0],
                "slack_user_id": (u or {}).get("slack_user_id", "")}

    def mcp_can_see(user: dict[str, Any], project_id: str) -> bool:
        perms = user.get("permissions", {})
        if project_id in ops.private_projects() and not perms.get("view_private_projects"):
            return False
        if not perms.get("view_all_projects"):
            return project_id in ops.project_ids_for_slack_user(user.get("slack_user_id", ""))
        return True

    async def mcp_notify(project_id: str, text: str) -> None:
        n = app.state.notifier
        if n is not None and slack_for(project_id, "thread"):
            starter = getattr(n, "start_thread", None)
            if starter is not None:
                await starter(project_id, text)

    member_mcp_holder["can_see"] = mcp_can_see
    member_mcp_holder["notify"] = mcp_notify
    if mcp_asgi is not None:
        from .mcp_gateway import UserTokenMiddleware

        def _resolve(email: str) -> Optional[dict[str, Any]]:
            user = mcp_user(email)
            set_requester(email, user.get("slack_user_id", "") if user else "")
            change_log.set_who(email, name=user["display_name"], role=user["role"], via="mcp", slack_user_id=user["slack_user_id"])
            return user

        from .mcp_gateway import MCPDispatch

        app.add_middleware(MCPDispatch, mcp_app=UserTokenMiddleware(mcp_asgi, token_store, _resolve), prefix=MCP_PREFIX)

    def me_or_403(request: Request) -> tuple[UserContext, str]:
        ctx = need("use_personal_llm")(request)
        email = identity(ctx)
        if not email:
            raise HTTPException(403, "Cloudflare 로그인한 팀원만 개인 설정을 쓸 수 있습니다.")
        return ctx, email

    def connect_allowed(email: str) -> bool:
        # Deleted accounts must not silently inherit the default member role.
        if email not in settings.lead_emails and ops.get_user(email) is None:
            return False
        user = mcp_user(email)
        return bool(user and user["active"] and user["permissions"].get("use_personal_llm"))

    from . import connect_status
    status_store = connect_status.ConnectStatusStore(settings.db_path)
    app.state.connect_status = status_store

    def status_policy(email):
        return {name for name in connect_status.allowed_providers()
                if engine.workers.prefs.allowed(email, {"gemini_cli": "gemini", "antigravity": "agy"}.get(name, name))}

    def file_access(email, pid):
        user = mcp_user(email)
        return bool(user and user["active"] and mcp_can_see(user,pid) and user["permissions"].get("view_artifacts")
                    and (not lead_only_ids(pid) or user["permissions"].get("view_lead_only_artifacts")))

    identify_device = install_connect_routes(app, settings, me_or_403, connect_allowed, rate_limited, engine, need, audit,
                                             (file_access, project_or_404))

    def pc_reads(email: str, pid: str) -> bool:
        user = mcp_user(email)
        return bool(user and user["active"] and mcp_can_see(user, pid) and user["permissions"].get("view_artifacts"))

    from .connect_devices import OFFLINE_AFTER
    from .fw_flash import install as install_fw_flash  # 4.63.0: 승인한 HEX 를 연결된 PC 에서 보드에 기록
    install_fw_flash(app, engine, fw_store=app.state.fw_build, ensure_visible=ensure_visible, who=lambda r: request_user(r.state) or "local",
                     audit=audit, can_read=pc_reads, identify=identify_device, offline_after=OFFLINE_AFTER,
                     toolchains=toolchains)
    from .fw_make import install as install_fw_make  # Engine 4.20.0: 핀표 · 조건표로 펌웨어 만들기 (FW-03, ADR 073)
    install_fw_make(app, engine, fw_store=app.state.fw_build, ensure_visible=ensure_visible, who=lambda r: request_user(r.state) or "local",
                    audit=audit, manager=toolchains)
    from .lab_routes import install as install_lab  # Platform 4.67.0: 시험 결과 대조 (LAB-01, ADR 068)
    install_lab(app, engine, ensure_visible=ensure_visible, who=lambda r: identity(ctx_of(r)) or "local", audit=audit)
    from .fw_chain_routes import install as install_fw_chain  # Platform 4.98.0: 펌웨어 근거 사슬 · 조건표 초안 · 검증 템플릿 (5.0 단위 18, ADR 100)
    install_fw_chain(app, engine, ensure_visible=ensure_visible, who=lambda r: identity(ctx_of(r)) or "local", audit=audit)
    from .assistant_routes import install as install_assistant  # Platform 4.71.0: 개인 비서 일정 (PA-01, ADR 072)
    install_assistant(app, engine, ctx_of=ctx_of, identity=identity, project_filter=project_filter, audit=audit)
    from .copilot_memory_routes import install as install_copilot_memory  # Platform 4.85.0: 코파일럿에게 가르친 기억 (ADR 085)

    async def my_project_names(request: Request) -> dict[str, str]:
        visible = project_filter(ctx_of(request))
        return {p["project_id"]: str(p.get("project_name") or "") for p in await projects(request) if visible(p.get("project_id", ""))}

    install_copilot_memory(app, engine, ctx_of=ctx_of, identity=identity, names_of=my_project_names)
    from .erp_routes import install as install_erp  # Platform 4.75.0: 구매 품의 초안 · ERP 대응표 (ERP-01, ADR 076)
    install_erp(app, engine, ctx_of=ctx_of, ensure_visible=ensure_visible, who=lambda r: identity(ctx_of(r)) or "local", audit=audit)
    from .status_routes import install as install_status  # Platform 4.80.0: 공통 과제 현황 조회 (5.0 단위 02, ADR 080)
    install_status(app, engine, ctx_of=ctx_of, identity=identity, with_test=_with_test)
    from .me_room_routes import install as install_me_rooms  # Platform 4.83.0: 나의 워크스페이스 개인방 · 갈래 · 기억 (5.0 단위 05, ADR 083)
    install_me_rooms(app, engine, ctx_of=ctx_of, identity=identity, rate_limited=rate_limited)
    from .lead_routes import install as install_lead  # Platform 4.91.0: 팀장 전용 결정 · 지원 · 근거 화면 (5.0 단위 12, ADR 093)
    install_lead(app, engine, ctx_of=ctx_of, identity=identity, audit=audit)
    from .proposal_routes import install as install_proposals  # Platform 4.91.0: 검토할 제안 · 반영 · 결과 회신 (5.0 단위 08, ADR 093)
    install_proposals(app, engine, ctx_of=ctx_of, identity=identity, ensure_visible=ensure_visible, can_view=project_filter,
                      display_name=lambda pid: project_names().get(pid) or display_name(pid), name_of=who_name,
                      rate_limited=rate_limited)
    from .rollout_routes import install as install_rollout  # Platform 4.93.0: 운영 전환 · 사용자 복구 · 측정 (5.0 단위 14, ADR 095)
    install_rollout(app, engine, ctx_of=ctx_of, identity=identity, need=need, audit=audit, rate_limited=rate_limited)
    from .history_learning_routes import install as install_history  # Platform 4.100.0: 개인 이력 학습 · 추천 비교 (5.0 단위 24, ADR 101)
    install_history(app, engine, ctx_of=ctx_of, identity=identity, need=need, rate_limited=rate_limited)
    from .idea_room import install_idea_room
    install_idea_room(app, engine=engine, settings=settings, ensure_visible=ensure_visible, project_or_404=project_or_404,
                      identity=identity, rate_limited=rate_limited, audit=audit, spawn=spawn,
                      display_name=lambda pid: project_names().get(pid) or display_name(pid))
    from .me_share_routes import install as install_me_share  # Platform 4.90.0: 팀에 제안 · 공유 사본 · 중복 대조 (5.0 단위 07, ADR 092)
    install_me_share(app, engine, ctx_of=ctx_of, identity=identity, ensure_visible=ensure_visible, project_filter=project_filter,
                     project_names=lambda: project_names(), audit=audit, rate_limited=rate_limited)

    def ui_owner(request: Request) -> str:
        """1.7.0 개인 화면 설정의 주인: 활성 계정의 로그인 이메일."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
        email = identity(ctx)
        if not email:
            raise HTTPException(403, "로그인한 팀원만 개인 화면 설정을 저장할 수 있습니다.")
        return email

    install_ui_prefs_routes(app, settings.db_path, ui_owner)
    from .change_routes import install_change_routes  # 4.29.0: 변경 이력 · 지금 누가
    with_people = install_change_routes(app, engine, ensure_visible=ensure_visible, project_filter=project_filter,
                                        project_names=lambda: project_names(), identity=identity, lead_only_ids=lead_only_ids)
    from .project_thumbs import install as install_project_thumbs  # 4.29.0: 과제 썸네일
    project_thumbs = install_project_thumbs(app, engine, ensure_visible=ensure_visible, project_or_404=project_or_404,
                                            identity=identity, audit=audit, rate_limited=rate_limited)
    from .account_avatars import install as install_account_avatars
    avatar_version = install_account_avatars(app, settings.db_path.parent / "account_avatars", ctx_of=ctx_of, identity=identity)

    def mcp_url() -> str:
        if settings.public_mcp_url:
            u = settings.public_mcp_url
            return u if u.endswith("/mcp") else u + "/mcp"
        return f"http://127.0.0.1:{settings.dashboard_port}/mcp"

    def credentials() -> Any:
        if engine.credentials is None:
            raise HTTPException(503, "개인 키 보관소를 열지 못했습니다. python scripts/doctor.py 로 확인하세요.")
        return engine.credentials

    # ---- 내 모델 설정 (Track A: BYOK)
    @app.get("/api/me/llm")
    async def my_llm(request: Request) -> dict[str, Any]:
        from .crypto_vault import PERSONAL_BYOK_PROVIDERS, PROVIDER_LABELS

        ctx, email = me_or_403(request)
        store = engine.credentials
        today_personal = engine.telemetry.today_cost_usd(billed_to=email)
        return {"email": email, "display_name": ctx.display_name, "credentials": store.list_for(email) if store else [],
                "providers": [{"id": k, "label": PROVIDER_LABELS[k]} for k in PERSONAL_BYOK_PROVIDERS],
                "vault_ok": store is not None, "vault_source": getattr(getattr(store, "vault", None), "source", ""),
                "team_models": dict(settings.models), "today_personal_usd": today_personal,
                "team_fallback_limit_usd": settings.team_fallback_daily_limit_usd,
                "routing": "내 AI 구독(GPT/Gemini) → 내 개인 API 키(OpenAI/Gemini/OpenRouter) → 팀 공용 백업 키 순서로 씁니다."}

    @app.put("/api/me/llm")
    async def put_my_llm(body: CredentialBody, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        try:
            out = credentials().upsert(email, body.provider, body.api_key or None, preferred_model=body.preferred_model,
                                       is_active=body.is_active)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit_log.info("%s | 개인 API 키 저장 | %s", email, out["provider"])
        return out

    @app.delete("/api/me/llm/{provider}")
    async def delete_my_llm(provider: str, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        try:
            ok = credentials().delete(email, provider)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": ok}

    @app.post("/api/me/llm/{provider}/test", dependencies=[Depends(rate_limited)])
    async def test_my_llm(provider: str, request: Request) -> dict[str, Any]:
        """[연결 테스트] 등록한 개인 키로 짧은 호출 1회 (비용은 본인 키에 아주 조금)."""
        from .crypto_vault import normalize_provider
        from .llm_clients import LLMClient, _short, requester_scope

        _ctx, email = me_or_403(request)
        try:
            byok = normalize_provider(provider)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        store = credentials()
        key = next((k for k in store.active_keys(email) if k["provider"] == byok), None)
        if key is None:
            raise HTTPException(404, "등록된(활성) 키가 없습니다.")
        if settings.mock_llm:
            store.record_test(email, byok, True)
            return {"ok": True, "provider": byok, "model": "mock", "message": "모의 모드: 실제 호출 없이 통과 처리"}
        engine_p = key["engine_provider"]
        model = key["preferred_model"] or (
            "openai/gpt-5-mini" if engine_p == "openrouter" else settings.models.get(engine_p, ""))  # type: ignore[arg-type]
        client = LLMClient(settings)
        try:
            with requester_scope(email):
                text, usage = await asyncio.wait_for(client._text_once(  # noqa: SLF001
                    engine_p, model, "Reply with OK only.", "ping", api_key=key["api_key"]), 60)  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001
            store.record_test(email, byok, False, _short(exc))
            return {"ok": False, "provider": byok, "model": model, "message": f"연결 실패: {_short(exc)}"}
        store.record_test(email, byok, True)
        return {"ok": True, "provider": byok, "model": model, "message": f"연결 성공 ({(text or '').strip()[:20]})",
                "tokens": (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0)}

    # ---- 내 모델 설정 (Track B: 개인 MCP 토큰)
    @app.get("/api/me/mcp")
    async def my_mcp(request: Request) -> dict[str, Any]:
        from .mcp_gateway import mcp_snippets

        _ctx, email = me_or_403(request)
        return {"email": email, "enabled": app.state.member_mcp, "url": mcp_url(),
                "public": bool(settings.public_mcp_url), "tokens": token_store.list_for(email),
                "snippets": mcp_snippets(mcp_url()),
                "tools": ["rd_list_projects", "rd_get_project", "rd_context_pack", "rd_rag_search", "rd_list_artifacts",
                          "rd_read_artifact", "commit_external_work"]}

    @app.post("/api/me/mcp/tokens", dependencies=[Depends(rate_limited)])
    async def issue_token(body: TokenBody, request: Request) -> dict[str, Any]:
        from .mcp_gateway import mcp_snippets

        _ctx, email = me_or_403(request)
        try:
            tok = token_store.issue(email, body.label)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit_log.info("%s | 개인 MCP 토큰 발급 | %s", email, tok["token_id"])
        return {**tok, "snippets": mcp_snippets(mcp_url(), tok["token"]), "url": mcp_url()}

    @app.delete("/api/me/mcp/tokens/{token_id}")
    async def revoke_token(token_id: str, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        return {"ok": token_store.revoke(email, token_id)}

    # ---- 웹 구독 팀원 폴백: [내 AI용 컨텍스트 복사] / [외부 작업 결과 붙여넣기 & 커밋]
    @app.get("/api/projects/{project_id}/context-pack")
    async def context_pack(project_id: str, request: Request) -> dict[str, Any]:
        from .mcp_gateway import build_context_pack

        ctx = ensure_visible(request, project_id)
        project_or_404(project_id)
        return {"project_id": project_id, "markdown": build_context_pack(
            engine, project_id, include_lead_only=ctx.can("view_lead_only_artifacts"))}

    @app.post("/api/projects/{project_id}/external-commit",
              dependencies=[Depends(need("commit_external_work")), Depends(rate_limited)])
    async def external_commit(project_id: str, body: ExternalCommitBody, request: Request) -> dict[str, Any]:
        from .mcp_gateway import commit_external

        ctx = ensure_visible(request, project_id)
        project_or_404(project_id)
        try:
            res = commit_external(engine, project_id=project_id, stage=body.stage, title=body.title,
                                  content_md=body.content_md, author_email=identity(ctx) or "local",
                                  author_name=ctx.display_name, client=body.client or "web")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "외부 작업 커밋", project_id, body.title[:60])
        res["slack"] = False
        if body.post_to_slack:
            try:
                await mcp_notify(project_id, f"📥 *외부 작업 커밋* · {ctx.display_name or identity(ctx)} "
                                             f"({body.client or '개인 AI'})\n*{res['title']}* · {res['artifact_type']} v{res['version']}")
                res["slack"] = app.state.notifier is not None
            except Exception:  # noqa: BLE001
                log.warning("외부 작업 Slack 알림 실패", exc_info=True)
        return res

    # ---- 현황판 드릴다운 · 3대 시각화
    @app.get("/api/agents/telemetry")
    async def agents_telemetry(request: Request, hours: int = 24, include_test: Optional[bool] = None) -> dict[str, Any]:
        ctx_of(request)
        hours = max(6, min(hours, 72))
        act = engine.telemetry.agent_activity(hours, include_test=_with_test(include_test))
        running = {pid: a["run_id"] for pid, a in engine._active.items()}  # noqa: SLF001
        rows = agent_telemetry_rows(act, running)
        live = [{"project_id": pid, "run_id": a["run_id"], "started_at": a.get("started_at", ""),
                 "project_name": project_names().get(pid) or display_name(pid)}
                for pid, a in list(engine._active.items())]  # noqa: SLF001
        return {"hours": hours, "generated_at": act["generated_at"], "agents": rows, "running": live}

    @app.get("/api/overview/segments")
    async def overview_segments(request: Request, include_test: Optional[bool] = None) -> list[dict[str, Any]]:
        """정식 과제별 멀티-트랙 세그먼트 (SegmentedTrackBar)."""
        ctx = ctx_of(request)
        visible = project_filter(ctx)
        metas = engine.ax.all_project_meta()
        out = []
        for row in engine.bb.list_project_rows(_with_test(include_test)):
            pid = row["project"].project_id
            m = metas.get(pid, {})
            if not visible(pid) or m.get("lifecycle_stage", "ACTIVE") != "ACTIVE":
                continue
            project = row["project"]
            arts = engine.bb.list_artifacts(pid)
            meta = ops.artifact_meta(pid)
            run = engine.telemetry.latest_run(pid)
            events = engine.telemetry.list_events(pid, run_id=run["run_id"], limit=500) if run else []
            flow = flow_stages(project, arts, meta, run, events, None, stages=track_flow_stages(m.get("track_type", "")),
                               has_brief=bool(m.get("has_brief")))
            stage_agents = {st["key"]: set(st["agents"]) for st in track_flow_stages(m.get("track_type", ""))}
            segs = []
            for st in flow["stages"]:
                rej = [e for e in events if e["status"] in ("rejected", "escalated")
                       and e["agent_id"] in stage_agents.get(st["key"], set())]
                segs.append({"key": st["key"], "label": st["label"], "status": st["status"],
                             "artifact_count": st["artifact_count"], "rejections": len(rej),
                             "reject_reason": rej[-1]["message"][:160] if rej else ""})
            done = sum(1 for x in segs if x["status"] == "done")
            out.append({"project_id": pid, "segments": segs, "current_index": flow["current_index"],
                        "progress_pct": round(100 * done / len(segs)) if segs else 0,
                        "rejections": sum(x["rejections"] for x in segs)})
        return out

    @app.get("/api/pending-actions")
    async def pending_actions(request: Request, include_test: Optional[bool] = None) -> list[dict[str, Any]]:
        """판단/승인 대기 큐: 팀장 승인 게이트 + 리뷰어 반려(재작성 중/에스컬레이션)."""
        ctx = ctx_of(request)
        visible = project_filter(ctx)
        out = []
        shown = project_names()
        for p in service.list_active_projects(_with_test(include_test)):
            if not visible(p["project_id"]) or p["signal"] == "ok":
                continue
            kind = "gate" if p["signal"] == "gate_waiting" else "review"
            label = gate_words(p["gate_kind"])["what"] if kind == "gate" else "기술 검토 보완"  # 4.30.0: 화면과 같은 이름
            out.append({"project_id": p["project_id"], "project_name": shown.get(p["project_id"], p["project_name"]), "kind": kind, "label": label,
                        "gate_kind": p["gate_kind"], "issue": (p["issues"] or [""])[0][:200],
                        "updated_at": p["latest_run_updated_at"] or p["updated_at"],
                        "can_approve": kind == "gate" and ctx.can("approve_gates")
                        and p["gate_kind"] not in ("stage_input",)})
        return sorted(out, key=lambda x: (x["kind"] != "gate", x["updated_at"] or ""), reverse=False)

    @app.get("/api/team/members/{key}")
    async def member_detail(key: str, request: Request, days: int = 14) -> dict[str, Any]:
        """팀원 행 클릭: 참여 채널 · 최근 Slack 메시지/업로드 타임라인 · BYOK/MCP 연결 상태 (키 정보 없음)."""
        ctx = need("view_team_pulse")(request)
        visible = project_filter(ctx)
        pulse = ops.team_pulse(days=max(1, min(days, 90)))
        m = next((x for x in pulse["members"] if x["key"] == key), None)
        if m is None:
            raise HTTPException(404, "팀원을 찾을 수 없습니다.")
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        rows = ops.list_activity(since=since, limit=400)
        email = (m.get("email") or "").lower()
        mine = [r for r in rows if (m["slack_user_id"] and r["slack_user_id"] == m["slack_user_id"])
                or (email and (r.get("actor_email") or "").lower() == email)
                or (not m["slack_user_id"] and not email and r["user_name"] == m["name"])]
        timeline = [r if visible(r["project_id"]) else {**r, "summary": "(비공개 과제 활동)", "channel_name": "비공개 채널"}
                    for r in mine][:60]
        byok = engine.credentials.summary().get(email, []) if (engine.credentials is not None and email) else []
        return {**m, "timeline": timeline, "byok_providers": byok,
                "mcp_last_used": token_store.usage_summary().get(email, "") if email else ""}


    # ================================================================ v0.85: 병목·지연 · 일정 달력 · 표준 레퍼런스 · 개인 구독 워커
    bn_store = engine.bottlenecks

    def bn_visible(ctx: UserContext) -> Any:
        visible = project_filter(ctx)
        return lambda r: visible(r["project_id"])

    def project_names() -> dict[str, str]:
        names = engine.ax.names("channel")
        metas = engine.ax.all_project_meta()
        out = {}
        for p in service.list_active_projects(True):
            pid = p["project_id"]
            out[pid] = display_name(pid, p["project_name"], metas.get(pid, {}), names)
        return out

    def with_names(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        names = project_names()
        metas = engine.ax.all_project_meta()
        for r in rows:
            r["project_name"] = names.get(r["project_id"], r["project_id"] or "공통")
            r["project_code"] = metas.get(r["project_id"], {}).get("project_code", "")
        return rows

    @app.get("/api/bottlenecks")
    async def list_bottlenecks(request: Request, project_id: str = "", status: str = "open") -> dict[str, Any]:
        """status = open(진행 중+팀장 개입) | resolved | all. 지연 경과일(D+N) 큰 순."""
        ctx = need("view_milestones_meetings")(request)
        if project_id:
            ensure_visible(request, project_id)
        st = {"open": ("open", "escalated"), "resolved": ("resolved",), "all": None}.get(status, ("open", "escalated"))
        ok = bn_visible(ctx)
        rows = [r for r in bn_store.list(project_id=project_id, statuses=st) if ok(r)]
        open_rows = [r for r in bn_store.list(project_id=project_id, statuses=("open", "escalated")) if ok(r)]
        return {"items": with_names(rows), "summary": bn_store.summary(open_rows),
                "categories": [{"id": k, "label": v} for k, v in BN_CATEGORY_LABELS.items()],
                "can_report": ctx.can("report_bottlenecks"), "can_delete": ctx.can("manage_milestones_meetings")}

    @app.post("/api/bottlenecks/parse")
    async def parse_bottleneck(body: ParseBody, request: Request) -> dict[str, Any]:
        """자연어 한 줄 → 입력칸 자동 채우기 (저장하지 않음)."""
        need("report_bottlenecks")(request)
        return parse_bottleneck_report(body.text)

    def _bn_broadcast(row: dict[str, Any], message: str) -> None:
        engine.events.broadcast({"type": "bottleneck", "project_id": row.get("project_id", ""), "message": message,
                                 "bottleneck_id": row.get("id")})

    @app.post("/api/bottlenecks")
    async def create_bottleneck(body: BottleneckBody, request: Request) -> dict[str, Any]:
        ctx = need("report_bottlenecks")(request)
        if body.project_id:
            ensure_visible(request, body.project_id)
        try:
            row = bn_store.create(project_id=body.project_id or "", title=body.title or "",
                                  category=body.category or "cross_team", counterparty=body.counterparty or "",
                                  impact_summary=body.impact_summary or "",
                                  owner_email=body.owner_email or identity(ctx) or "",
                                  expected_resolve_date=body.expected_resolve_date or "", milestone_id=body.milestone_id,
                                  reported_by=ctx.display_name or identity(ctx) or "", source="dashboard",
                                  reported_at=body.reported_at or None,
                                  status=body.status if body.status in ("open", "escalated") else "open")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "병목 보고", row["project_id"], row["title"])
        _bn_broadcast(row, f"병목 보고: {row['title']}")
        await _bn_slack(row, "보고")
        slack_actions.notify_bottleneck(engine, with_names([row])[0], identity(ctx))  # 4.45.0 담당자 DM
        return with_names([row])[0]

    async def _bn_slack(row: dict[str, Any], verb: str) -> None:
        n = app.state.notifier
        pid = row.get("project_id") or ""
        if n is None or not pid or not slack_for(pid, "thread"):
            return
        starter = getattr(n, "start_thread", None)
        if starter is None:
            return
        exp = f" · 해소 예정 {row['expected_resolve_date']}" if row.get("expected_resolve_date") else ""
        text = (f"*병목·지연 {verb}* ({row['category_label']}) {row['title']}"
                + (f" — {row['counterparty']}" if row.get("counterparty") else "") + f" · {row['d_label']}{exp}")
        try:
            await starter(pid, text)
        except Exception:  # noqa: BLE001
            log.debug("병목 Slack 알림 실패", exc_info=True)

    def _bn_or_404(request: Request, bid: str) -> dict[str, Any]:
        cur = bn_store.get(bid)
        if cur is None:
            raise HTTPException(404, "병목 항목을 찾을 수 없습니다.")
        ensure_visible(request, cur["project_id"])
        return cur

    @app.patch("/api/bottlenecks/{bid}")
    async def update_bottleneck(bid: str, body: BottleneckBody, request: Request) -> dict[str, Any]:
        need("report_bottlenecks")(request)
        cur = _bn_or_404(request, bid)
        fields = body.model_dump(exclude={"reported_at"})
        try:
            if fields.get("status") == "resolved" and cur["status"] != "resolved":
                # 5.0 단위 16: 해소 전환은 한 번만. 다른 칸은 그대로 고친다
                fields.pop("status")
                note = fields.pop("resolution_note", None)
                done, fresh = bn_store.resolve_once(bid, note if note is not None else cur.get("resolution_note") or "")
                if not fresh and done is not None:
                    raise HTTPException(409, decision_once.bottleneck_already(engine, done))
                if done is not None:
                    decision_once.record_bottleneck(engine, done, actor=identity(ctx_of(request)),
                                                    actor_name=who_name(request), via="web")
                row = bn_store.update(bid, **fields)
            else:
                row = bn_store.update(bid, **fields)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        assert row is not None
        if body.status and body.status != cur["status"]:
            label = {"escalated": "팀장 개입 요청", "resolved": "병목 해소", "open": "병목 다시 열기"}[body.status]
            audit(request, label, row["project_id"], row["title"])
            if body.status == "escalated":
                await _bn_slack(row, "팀장 개입 요청")
        if row["status"] == "resolved" and cur["status"] != "resolved":
            slack_actions.bottleneck_resolved(engine, row, who_name(request))
        elif (row.get("owner_email") or "").lower() != (cur.get("owner_email") or "").lower():
            slack_actions.close_ref(engine, slack_actions.bottleneck_ref(row), "담당이 바뀜", who_name(request))
            slack_actions.notify_bottleneck(engine, with_names([row])[0], identity(ctx_of(request)))
        _bn_broadcast(row, f"병목 갱신: {row['title']} → {row['status_label']}")
        return with_names([row])[0]

    @app.post("/api/bottlenecks/{bid}/resolve")
    async def resolve_bottleneck(bid: str, body: FeedbackBody, request: Request) -> dict[str, Any]:
        need("report_bottlenecks")(request)
        _bn_or_404(request, bid)
        row, fresh = bn_store.resolve_once(bid, body.feedback)
        assert row is not None
        if not fresh:  # 5.0 단위 16: 다른 곳에서 먼저 해소했으면 다시 해소 · 알리지 않는다
            raise HTTPException(409, decision_once.bottleneck_already(engine, row))
        decision_once.record_bottleneck(engine, row, actor=identity(ctx_of(request)), actor_name=who_name(request), via="web")
        audit(request, "병목 해소", row["project_id"], row["title"])
        _bn_broadcast(row, f"병목 해소: {row['title']} ({row['d_label']})")
        slack_actions.bottleneck_resolved(engine, row, who_name(request))
        await _bn_slack(row, "해소")
        return with_names([row])[0]

    @app.delete("/api/bottlenecks/{bid}")
    async def delete_bottleneck(bid: str, request: Request) -> dict[str, Any]:
        need("manage_milestones_meetings")(request)
        cur = _bn_or_404(request, bid)
        bn_store.delete(bid)
        _bn_broadcast(cur, f"병목 삭제: {cur['title']}")
        return {"deleted": bid}

    @app.get("/api/calendar/events")
    async def calendar_events(request: Request, start: str = "", end: str = "", project_id: str = "",
                              layers: str = "milestone,meeting,bottleneck", include_done: bool = True) -> dict[str, Any]:
        """FullCalendar 통합 피드: 과제 마일스톤 + 필요 미팅·리뷰 + 병목·지연 구간 (reported_at ~ expected_resolve_date)."""
        ctx = need("view_milestones_meetings")(request)
        if project_id:
            ensure_visible(request, project_id)
        visible = project_filter(ctx)
        want = {x.strip() for x in layers.split(",") if x.strip()}
        s, e = start[:10], end[:10]
        names = project_names()
        owners = ops.project_owners()
        can_edit = ctx.can("manage_milestones_meetings")
        events: list[dict[str, Any]] = []
        statuses = ("open", "in_progress", "done") if include_done else ("open", "in_progress")
        items = ops.list_items(project_id=project_id or None, statuses=statuses, limit=2000)
        # 4.20.0: 협조 요청으로 합의한 일정은 확정 기한 자리에 그대로 두고, 제안 중인 기한은 글자로만 알린다
        collabs = engine.collab.by_milestone(it["id"] for it in items if it["source"] == "collab")
        for it in items:
            kind = it["item_type"]
            if kind not in want or not it["due_date"] or not visible(it["project_id"]):
                continue
            if (s and it["due_date"] < s) or (e and it["due_date"] >= e):
                continue
            pname = names.get(it["project_id"], "")
            col = collabs.get(it["id"])
            open_date = f" · {int(col['proposed_due_date'][8:])}일 제안 중" if col and col["proposed_due_date"] else ""
            events.append({
                "id": f"mm:{it['id']}", "title": it["title"] + open_date, "start": it["due_date"], "allDay": True,
                "classNames": [f"ev-{kind}", f"ev-st-{it['status']}"], "editable": can_edit and kind == "milestone",
                "extendedProps": {"kind": kind, "ref_id": it["id"], "project_id": it["project_id"], "project_name": pname,
                                  "status": it["status"], "owner_discipline": it["owner_discipline"],
                                  "notes": it["agenda_or_notes"], "attendees": it["attendees"], "source": it["source"],
                                  "owner_email": it.get("owner_email", ""), "created_by": it.get("created_by", ""),
                                  "created_at": it.get("created_at", ""), "updated_by": it.get("updated_by", ""),
                                  "updated_at": it.get("updated_at", ""), "notes_by": it.get("notes_by", ""),
                                  "notes_at": it.get("notes_at", ""),
                                  "collab": {k: col[k] for k in ("id", "status_label", "confirmed_due", "proposed_due_date",
                                                                 "turn_text", "assignee_email", "assignee_name", "version")} if col else None,
                                  "project_owner": owners.get(it["project_id"], {}).get("owner_email", "")}})
        bn_rows: list[dict[str, Any]] = []
        if "milestone" in want or "urgent" in want:
            for ut in engine.urgent.list(include_done=include_done, limit=100):
                if project_id or not ut.get("due_date"):
                    continue
                if (s and ut["due_date"] < s) or (e and ut["due_date"] >= e):
                    continue
                events.append({
                    "id": f"urg:{ut['id']}",
                    "title": f"[#긴급업무] {ut['title']} ({ut['done_count']}/{ut['total_count']})",
                    "start": ut["due_date"],
                    "allDay": True,
                    "editable": False,
                    "classNames": ["ev-milestone", "ev-st-done" if ut["status"] == "done" else "ev-urgent"],
                    "extendedProps": {
                        "kind": "milestone",
                        "ref_id": ut["id"],
                        "project_id": "",
                        "project_name": "#긴급업무",
                        "status": ut["status"],
                        "source": ut["source"],
                        "notes": ut["description"],
                    },
                })
        if "bottleneck" in want:
            ok = bn_visible(ctx)
            bn_rows = [r for r in bn_store.list(project_id=project_id, statuses=("open", "escalated"),
                                                since=s, until=e) if ok(r)]
            for r in bn_rows:
                last = bn_span_end(r)
                events.append({
                    "id": f"bn:{r['id']}", "title": f"{r['title']} {r['d_label']}", "start": r["reported_date"],
                    "end": (last + timedelta(days=1)).isoformat(), "allDay": True, "editable": False,
                    "classNames": ["ev-bottleneck", f"ev-bn-{r['status']}", f"ev-alert-{r['alert'] or 'none'}"],
                    "extendedProps": {"kind": "bottleneck", "ref_id": r["id"], "project_id": r["project_id"],
                                      "project_name": names.get(r["project_id"], ""), "status": r["status"],
                                      "status_label": r["status_label"], "category": r["category"],
                                      "category_label": r["category_label"], "counterparty": r["counterparty"],
                                      "impact_summary": r["impact_summary"], "d_label": r["d_label"],
                                      "expected_resolve_date": r["expected_resolve_date"], "overdue": r["overdue"],
                                      "alert": r["alert"], "owner_email": r["owner_email"],
                                      "reported_by": r.get("reported_by", ""), "created_at": r.get("reported_at", "")}})
        if "meeting" in want:  # 4.71.0 (ADR 072): 비서로 잡은 시각 있는 일정. 주인 · 참석자에게만 보인다
            me_email = identity(ctx)
            if me_email:
                events += [ev for ev in app.state.assistant_calendar_rows(me_email, s, e, visible, names)
                           if not project_id or ev["extendedProps"]["project_id"] == project_id]
        open_rows = [r for r in bn_store.list(project_id=project_id, statuses=("open", "escalated"))
                     if visible(r["project_id"])]
        who = {v for ev in events for k, v in ev["extendedProps"].items()
               if k in ("owner_email", "created_by", "updated_by", "notes_by", "reported_by", "project_owner") and v}
        return {"events": events, "summary": bn_store.summary(open_rows), "can_edit": can_edit,
                "can_report": ctx.can("report_bottlenecks"), "people": ops.people(who)}

    @app.get("/api/calendar/annual")
    async def calendar_annual(request: Request, year: int = 0, include_test: Optional[bool] = None) -> dict[str, Any]:
        """1.7.0 연간(간트) 보기: 과제별 시작~목표 종료 막대 + 마일스톤 + 병목·지연 구간."""
        ctx = need("view_milestones_meetings")(request)
        year = year or datetime.now().year
        if not 2000 <= year <= 2100:
            raise HTTPException(400, "연도를 확인하세요.")
        visible = project_filter(ctx)
        metas = engine.ax.all_project_meta()
        names = engine.ax.names("channel")
        projects: list[dict[str, Any]] = []
        for row in engine.bb.list_project_rows(_with_test(include_test)):
            proj = row["project"]
            pid = proj.project_id
            if not visible(pid):
                continue
            m = metas.get(pid, {})
            name = display_name(pid, proj.project_name, m, names)
            projects.append({"project_id": pid, "project_name": name, "project_code": m.get("project_code", ""),
                             "track_type": m.get("track_type", "integrated_poc"),
                             "track_name": get_track(m.get("track_type")).name,
                             "lifecycle_stage": m.get("lifecycle_stage", "ACTIVE"),
                             "target_demo_weeks": proj.charter.target_demo_weeks})
        items = ops.list_items(item_type="milestone", statuses=("open", "in_progress", "done"), limit=5000)
        ok = bn_visible(ctx)
        bns = [{**r, "span_end": bn_span_end(r).isoformat()}
               for r in bn_store.list(statuses=("open", "escalated", "resolved"), limit=5000) if ok(r)]
        out = build_annual(year, projects, engine.bb.first_activity_dates(), items, bns)
        owners = ops.project_owners()
        for r in out["rows"]:  # Platform 1.9.0: 과제 담당자 · 만든 사람 (이전 과제는 빈 값 = 미상)
            o = owners.get(r["project_id"], {})
            r.update({"owner_email": o.get("owner_email", ""), "created_by": o.get("created_by", ""),
                      "owner_set_by": o.get("owner_set_by", ""), "owner_set_at": o.get("owner_set_at", "")})
        out["people"] = ops.people(v for r in out["rows"] for v in (r["owner_email"], r["created_by"], r["owner_set_by"]))
        out["can_edit"] = ctx.can("manage_milestones_meetings")
        return out

    @app.get("/api/golden-cases")
    async def golden_cases_public(request: Request, track_type: str = "") -> dict[str, Any]:
        """v0.85: 표준 레퍼런스 과제 — 팀원 전원 열람 (지정/해제는 팀장)."""
        ctx = need("view_artifacts")(request)
        return {"items": engine.ax.list_golden_cases(track_type), "can_manage": ctx.can("manage_rules")}

    # ---- 개인 구독 워커 (eztem-worker)
    hub = engine.workers

    hosted = engine.hosted_cli
    ROUTING_V092 = ["1순위 내 AI 구독 (브라우저 연결 · GPT/Gemini, 추가 비용 0원)",
                    "2순위 내 개인 API 키 (OpenAI/Gemini/OpenRouter)", "3순위 팀 공용 백업 키"]

    def hosted_error(exc: Exception) -> HTTPException:
        if isinstance(exc, PermissionError):
            return HTTPException(403, str(exc))
        if isinstance(exc, KeyError):
            return HTTPException(404, "인증 세션을 찾을 수 없습니다. 다시 연결해 주세요.")
        return HTTPException(400, str(exc))

    def legacy_worker(email: str) -> dict[str, Any]:
        st = hub.status(email)
        return {"online": st["online"], "engines": st["engines"], "active_engine": st["active_engine"],
                "connections": st["connections"], "server_url": settings.worker_ws_url}

    @app.get("/api/me/ai-connection")
    async def my_ai_connection(request: Request) -> dict[str, Any]:
        """v0.92 「내 AI 연결」 — 서버 호스팅 GPT/Gemini 구독 상태 (Claude 없음)."""
        _ctx, email = me_or_403(request)
        pref = hub.prefs.get(email)
        hs = hosted.status(email)
        return {"email": email, "server_engines": hs["server_engines"], "profiles": hs["profiles"],
                "preferred_engine": pref.get("preferred_engine") or "", "enabled": bool(pref.get("enabled", 1)),
                "server_enabled": hosted.enabled, "active_engine": hs["active_engine"],
                "active_label": hs["active_label"], "expired": hs["expired"],
                "legacy_worker": legacy_worker(email), "routing": ROUTING_V092,
                "team_fallback_limit_usd": settings.team_fallback_daily_limit_usd}

    @app.post("/api/me/ai-auth/start", dependencies=[Depends(rate_limited)])
    async def ai_auth_start(body: AiAuthStartBody, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        try:
            out = await hosted.start_auth(email, body.engine)
        except (ValueError, PermissionError, KeyError) as exc:
            raise hosted_error(exc) from exc
        audit_log.info("%s | 내 AI 연결 시작 | %s", email, out["engine"])
        return out

    @app.get("/api/me/ai-auth/sessions/{session_id}")
    async def ai_auth_session(session_id: str, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        try:
            return hosted.session_for(email, session_id).public()
        except (ValueError, PermissionError, KeyError) as exc:
            raise hosted_error(exc) from exc

    @app.post("/api/me/ai-auth/sessions/{session_id}/submit-code", dependencies=[Depends(rate_limited)])
    async def ai_auth_submit(session_id: str, body: AiAuthCodeBody, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        try:
            return await hosted.submit_code(email, session_id, body.code)
        except (ValueError, PermissionError, KeyError) as exc:
            raise hosted_error(exc) from exc

    @app.delete("/api/me/ai-auth/sessions/{session_id}")
    async def ai_auth_cancel(session_id: str, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        try:
            return await hosted.cancel(email, session_id)
        except (ValueError, PermissionError, KeyError) as exc:
            raise hosted_error(exc) from exc

    @app.post("/api/me/ai-auth/{engine_id}/test", dependencies=[Depends(rate_limited)])
    async def ai_auth_test(engine_id: str, request: Request) -> dict[str, Any]:
        from .hosted_cli import check_engine

        _ctx, email = me_or_403(request)
        try:
            eng = check_engine(engine_id)
            if settings.mock_llm and eng in hosted.connected_engines(email):
                return {"ok": True, "engine": eng, "status": "connected", "message": "모의 모드: 실제 호출 없이 통과 처리"}
            return await hosted.test(email, eng)
        except (ValueError, PermissionError, KeyError) as exc:
            raise hosted_error(exc) from exc

    @app.delete("/api/me/ai-auth/{engine_id}")
    async def ai_auth_disconnect(engine_id: str, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        try:
            out = await hosted.disconnect(email, engine_id)
        except (ValueError, PermissionError, KeyError) as exc:
            raise hosted_error(exc) from exc
        audit_log.info("%s | 내 AI 연결 해제 | %s", email, out["engine"])
        return out

    @app.get("/api/me/worker")
    async def my_worker(request: Request) -> dict[str, Any]:
        from .worker_hub import ENGINE_LABELS

        _ctx, email = me_or_403(request)
        url = settings.worker_ws_url
        hs = hosted.status(email)
        return {"email": email, **hub.status(email), "server_url": url,
                "hosted": {"server_engines": hs["server_engines"], "profiles": hs["profiles"],
                           "active_engine": hs["active_engine"], "active_label": hs["active_label"],
                           "expired": hs["expired"]},
                "public": not url.startswith("ws://127.0.0.1"),
                "engines_all": [{"id": k, "label": v} for k, v in ENGINE_LABELS.items()],
                "command": f'python eztem_worker.py --server {url} --token <개인토큰>',
                "tokens": [t for t in token_store.list_for(email) if t["label"].startswith("eztem-worker")],
                "byok": [c["provider"] for c in (engine.credentials.list_for(email) if engine.credentials else [])
                         if c.get("is_active")],
                "team_fallback_limit_usd": settings.team_fallback_daily_limit_usd,
                "routing": ROUTING_V092}

    @app.put("/api/me/worker")
    async def put_my_worker(body: WorkerPrefBody, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        try:
            hub.prefs.put(email, preferred_engine=body.preferred_engine, enabled=body.enabled)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        hs = hosted.status(email)
        return {**hub.status(email), "hosted": {"active_engine": hs["active_engine"], "active_label": hs["active_label"],
                                                "profiles": hs["profiles"]}}

    @app.post("/api/me/worker/token", dependencies=[Depends(rate_limited)])
    async def issue_worker_token(body: TokenBody, request: Request) -> dict[str, Any]:
        _ctx, email = me_or_403(request)
        label = ("eztem-worker " + (body.label or "").strip()).strip()[:40]
        tok = token_store.issue(email, label)
        audit_log.info("%s | 워커 토큰 발급 | %s", email, tok["token_id"])
        url = settings.worker_ws_url
        return {**tok, "server_url": url, "command": f'python eztem_worker.py --server {url} --token {tok["token"]}'}

    @app.get("/api/me/worker/download")
    async def download_worker(request: Request) -> Any:
        """worker/ 폴더를 ZIP 으로 (팀원 PC 에 풀어서 실행)."""
        me_or_403(request)
        import io
        import zipfile

        from fastapi.responses import Response

        root = Path(__file__).resolve().parent.parent / "worker"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(root.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts and f.suffix not in (".pyc",) and f.name != ".env":
                    zf.write(f, Path("eztem-worker") / f.relative_to(root))
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="eztem-worker.zip"'})

    @app.get("/api/workers", dependencies=[Depends(need("view_team_pulse"))])
    async def workers_online() -> list[dict[str, Any]]:
        return hub.all_status()

    # Connect 공급자 연결 상태 (Platform 1.4 / Connect 0.4 대비 뼈대, CONNECT_STATUS_ENABLED 기본 꺼짐)
    def connect_device_identity(request: Request) -> str:
        bearer = request.headers.get("authorization", "")
        token = bearer[7:] if bearer.lower().startswith("bearer ") else ""
        email = token_store.verify(token) if token else None
        user = mcp_user(email) if email else None
        if not user or not user["active"] or not user["permissions"].get("use_personal_llm"):
            raise HTTPException(401, "유효한 개인 워커 토큰이 필요합니다.")
        return user["email"]

    connect_status.register_routes(
        app, store=status_store, me_or_403=me_or_403, policy=status_policy,
        device_identity=connect_device_identity, admin_dep=need("manage_users_permissions"), audit=audit_log)

    async def bridge_identity(request: Request) -> tuple[Any, dict]:
        notifier = app.state.notifier
        bridge = getattr(notifier, "bridge", None)
        if bridge is None or not bridge.channel:
            raise HTTPException(503, "Slack 폴더 브릿지를 사용할 수 없습니다.")
        bearer = request.headers.get("authorization", "")
        token = bearer[7:] if bearer.lower().startswith("bearer ") else ""
        email = token_store.verify(token) if token else None
        user = mcp_user(email) if email else None
        if not user or not user["active"] or not user["permissions"].get("use_personal_llm"):
            raise HTTPException(401, "유효한 개인 워커 토큰이 필요합니다.")
        if not await bridge.member(user["slack_user_id"]):
            raise HTTPException(403, "Slack 팀 채널 멤버십을 확인할 수 없습니다.")
        change_log.set_who(user["email"], role=user.get("role") or "", via="pc", slack_user_id=user["slack_user_id"])
        return bridge, user

    @app.post(f"{WORKER_BRIDGE_PREFIX}upload-dropzone")
    async def upload_dropzone(request: Request, destination: str, name: str, sha256: str) -> dict[str, Any]:
        bridge, user = await bridge_identity(request)
        if not re.fullmatch(r"[a-f0-9]{64}", sha256) or not name or name in {".", ".."} or len(name) > 255:
            raise HTTPException(400, "파일 이름과 SHA-256을 확인해 주세요.")
        if any(char in name for char in ('/', '\\', ':')) or any(ord(char) < 32 for char in name):
            raise HTTPException(400, "파일 이름에 경로를 사용할 수 없습니다.")
        body = bytearray()
        digest = hashlib.sha256()
        async for chunk in request.stream():
            if len(body) + len(chunk) > bridge.max_bytes:
                raise HTTPException(413, "브릿지 파일 크기 제한을 초과했습니다.")
            digest.update(chunk)
            body.extend(chunk)
        if not body or not hmac.compare_digest(digest.hexdigest(), sha256):
            raise HTTPException(400, "파일이 비어 있거나 SHA-256이 일치하지 않습니다.")
        try:
            return await bridge.upload(user=user["slack_user_id"], email=user["email"], destination=destination,
                                       digest=sha256, name=name, content=bytes(body))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            log.warning("드롭존 Slack 게시 실패", exc_info=True)
            raise HTTPException(502, "Slack 게시에 실패했습니다. 워커가 다시 시도합니다.") from exc

    @app.get(f"{WORKER_BRIDGE_PREFIX}download-mirror")
    async def download_mirror(request: Request, file_id: str = "") -> Any:
        bridge, _user = await bridge_identity(request)
        if not file_id:
            return {"files": bridge.catalog()}
        item = engine.ax.bridge_file(file_id)
        if (not item or item["project_id"] in ops.private_projects() or item["size"] > bridge.max_bytes
                or engine.ax.project_meta(item["project_id"]).get("main_channel_id") != bridge.channel):
            raise HTTPException(404, "동기화 파일을 찾을 수 없습니다.")
        path = Path(item["path"]).resolve()
        if not path.is_relative_to(settings.workspace_dir.resolve()) or not path.is_file():
            raise HTTPException(404, "동기화 파일을 찾을 수 없습니다.")
        return FileResponse(path, filename=item["name"], media_type="application/octet-stream",
                            headers={"Cache-Control": "no-store"})

    @app.websocket(WORKER_PATH)
    async def ws_worker(ws: WebSocket) -> None:
        """팀원 PC 워커 접속. Authorization: Bearer <개인토큰> (또는 X-User-Token). Cloudflare Access 는 통과(공개 경로)."""
        from .worker_hub import serve_worker_socket

        auth = ws.headers.get("authorization", "")
        token = ws.headers.get("x-user-token", "") or (auth[7:] if auth.lower().startswith("bearer ") else "")
        email = token_store.verify(token) if token else None
        user = mcp_user(email) if email else None
        if not user or not user.get("active", True) or not user["permissions"].get("use_personal_llm"):
            await ws.close(code=1008)
            return
        await ws.accept()
        await serve_worker_socket(ws, hub, email or "", server_version=VERSION)

    # ------------------------------------------------------------ WebSocket
    # ================================================================ v0.7: 트랙 · 아이디어방 · 정식 발의
    @app.get("/api/tracks")
    async def tracks() -> list[dict[str, Any]]:
        return [t.to_dict() for t in TRACKS.values()]

    @app.get("/api/projects/{project_id}/brief")
    async def project_brief(project_id: str, request: Request) -> dict[str, Any]:
        from .intake_brief import brief_markdown

        ensure_visible(request, project_id)
        project = project_or_404(project_id)
        meta = engine.ax.project_meta(project_id)
        t = get_track(meta["track_type"])
        shown = display_name(project_id, project.project_name, {**meta, "brief_title": (meta.get("brief") or {}).get("title", "")},
                             engine.ax.names("channel"))
        return {**meta, "canvas_url": canvas_url(meta), "project_id": project_id, "project_name": shown, "track": t.to_dict(),
                "markdown": brief_markdown(meta["brief"]) if meta["brief"] else "",
                "charter": project.charter.model_dump(), "busy": engine.is_busy(project_id)}

    @app.put("/api/projects/{project_id}/name", dependencies=[Depends(need("run_commands"))])
    async def rename_project(project_id: str, body: RenameBody, request: Request) -> dict[str, Any]:
        """1.11.0: 과제 이름을 사람이 읽는 한글 이름으로 고친다. 개요서 제목도 같이 바꿔 다음 갱신에서 되돌아가지 않게 한다."""
        ensure_visible(request, project_id)
        project_or_404(project_id)
        name = " ".join(body.name.split())[:80]
        if not name or looks_like_id(name):
            raise HTTPException(400, "알아볼 수 있는 과제 이름을 입력하세요.")
        project = engine.bb.get_project(project_id)
        project.project_name = name
        engine.bb.save_project(project)
        brief = engine.ax.project_meta(project_id).get("brief") or {}
        if brief:
            engine.ax.save_brief(project_id, {**brief, "title": name})
        audit(request, "과제 이름 변경", project_id, name)
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "과제 이름 변경"})
        return {"ok": True, "project_name": name}

    @app.post("/api/projects/{project_id}/brief/regenerate",
              dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def brief_regenerate(project_id: str, request: Request) -> dict[str, Any]:
        from .project_dialog import brief_changes, brief_reply

        project_or_404(project_id)
        if engine.is_busy(project_id):
            raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
        audit(request, "개요서 갱신", project_id)
        before = dict(engine.ax.project_meta(project_id).get("brief") or {})

        def told(result: Any) -> None:  # 전문은 개요서 자리에 이미 보인다. 대화에는 무엇이 바뀌었는지만 남긴다
            after = dict(engine.ax.project_meta(project_id).get("brief") or {})
            changes = brief_changes(before, after)
            dialog_add(project_id, "ai", "brief", brief_reply(after, changes, told=False, first=not before),
                       meta={"changes": changes, "engine_kind": result.kind, "mode": "" if before else "first"})

        spawn(run_job(project_id, f"web_{int(time.time())}", "개요서 갱신",
                      lambda progress: engine.update_brief(project_id, f"web_{int(time.time())}", on_progress=progress), told=told))
        return {"status": "started"}

    @app.post("/api/projects/{project_id}/promote", dependencies=[Depends(need("approve_gates")), Depends(rate_limited)])
    async def promote(project_id: str, body: PromoteBody, request: Request) -> dict[str, Any]:
        """아이디어방 → 정식 과제 발의 (트랙 확정 · 과제 코드 부여 · 심층리서치 착수)."""
        project_or_404(project_id)
        if body.track_type and body.track_type not in TRACKS:
            raise HTTPException(400, f"track_type 은 {', '.join(TRACKS)} 중 하나여야 합니다.")
        if engine.is_busy(project_id):
            raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
        if body.project_code and not re.fullmatch(r"[A-Z]{2,5}-\d{2,4}-\d{2,3}", body.project_code.strip()):
            raise HTTPException(400, "과제 코드는 EZT-26-01 형식이어야 합니다.")
        meta = engine.ax.project_meta(project_id)
        if meta["lifecycle_stage"] == "ACTIVE" and meta["project_code"]:
            raise HTTPException(409, f"이미 정식 과제입니다 ({meta['project_code']}).")
        who = who_name(request)
        audit(request, "정식 과제 발의", project_id, body.track_type)
        thread_id = f"web_{int(time.time())}"
        n = app.state.notifier
        starter = getattr(n, "start_thread", None) if n is not None else None
        if starter is not None and slack_for(project_id, "thread"):
            try:  # Slack 채널에 발의 알림을 올리고 그 스레드에서 이어서 진행
                thread_id = await starter(project_id, f"✅ {who}님이 대시보드에서 정식 과제를 발의했습니다.")
            except Exception:  # noqa: BLE001
                log.warning("Slack 발의 알림 실패", exc_info=True)
        spawn(run_job(project_id, thread_id, "정식 과제 발의",
                      lambda progress: engine.promote(project_id, body.track_type, thread_id,
                                                      run_research=body.run_research, on_progress=progress,
                                                      brief_updates=clean_brief_updates(body.brief_updates),
                                                      project_code=body.project_code)))
        return {"status": "started", "thread_id": thread_id}

    @app.post("/api/ideas", dependencies=[Depends(need("create_ideas")), Depends(rate_limited)])
    async def new_idea(body: IdeaBody, request: Request) -> dict[str, Any]:
        """[+ 새 아이디어방] 웹에서 아이디어방을 연다 (Slack 없이). 무거운 실행은 하지 않는다."""
        name = body.name.strip()[:80]
        if not name:
            raise HTTPException(400, "아이디어방 이름을 입력하세요.")
        pid = f"web_idea_{int(time.time() * 1000):x}"
        engine.bb.get_project(pid, name, stage="IDEA")
        if body.note.strip():
            engine.bb.log_event(IncomingEvent(event_id=f"web_{pid}_0", project_id=pid, thread_id="web_idea", source="web",
                                              actor=engine.requester_actor(), message=body.note.strip()[:4000]))
        audit(request, "아이디어방 생성", pid, name)
        engine.events.broadcast({"type": "project", "project_id": pid, "message": "아이디어방 생성"})
        return {"project_id": pid, "project_name": name, "lifecycle_stage": "IDEA"}

    # ================================================================ Platform 3.1.0: 합의형 과제 계획 · GPS (RD-AX 3.0 Phase 2)
    from fastapi.responses import StreamingResponse as PlanStream

    from .copilot import sse as plan_sse
    from .plan_architect import HEADER_LABELS as PLAN_HEADER_LABELS, KINDS as PLAN_KINDS, STAGE_LABELS as PLAN_STAGE_LABELS, _STRUCT_FIELDS as PLAN_STAGE_FIELDS
    from .plan_architect import PlanAIUnavailable, PlanConflict, PlanEditConflict, PlanError, PlanNotFound

    def plans_or_503() -> Any:
        p = getattr(engine, "plans", None)
        if p is None:
            raise HTTPException(503, "과제 계획 기능을 지금 쓸 수 없습니다.")
        return p

    def plan_ctx(request: Request, project_id: str, perm: str = "") -> UserContext:
        ctx = ensure_visible(request, project_id)
        project_or_404(project_id)
        if perm and not ctx.can(perm):
            raise HTTPException(403, "과제 계획을 고칠 권한이 없습니다." if perm == "edit_project_plans"
                                else "계획 확정은 승인 권한자만 할 수 있습니다.")
        return ctx

    def plan_call(fn: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except PlanConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except PlanNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        except PlanError as exc:
            raise HTTPException(400, str(exc)) from exc

    def plan_out(project_id: str, ctx: UserContext) -> dict[str, Any]:
        from .plan_architect import AI_AUTHOR

        p = plans_or_503()
        plan = p.get(project_id)
        me = identity(ctx)
        unread = [c["id"] for c in (plan or {}).get("comments", [])
                  if me and c["author_email"] not in (me, AI_AUTHOR) and not any(r["email"] == me for r in c.get("read_by", []))]
        return {"plan": plan, "gps": p.gps(project_id), "me": me, "unread_ids": unread,
                "ai_running": project_id in plan_ai_running,
                "can_edit": ctx.can("edit_project_plans"), "can_lock": ctx.can("approve_gates")}

    def plan_changed(request: Request, project_id: str, ctx: UserContext, message: str, *,
                     action: str = "", detail: str = "") -> dict[str, Any]:
        """변경 뒤 공통: 합의된 계획이면 일정 · 달력 동기화 → 실시간 알림 → 감사 기록 → 최신 계획 반환."""
        p = plans_or_503()
        try:
            p.sync_milestones(project_id, actor=identity(ctx))
        except Exception:  # noqa: BLE001
            log.warning("과제 계획 일정 동기화 실패 (%s)", project_id, exc_info=True)
        engine.events.broadcast({"type": "plan", "project_id": project_id, "message": message})
        if action:
            audit(request, action, project_id, detail or message)
        return plan_out(project_id, ctx)

    def _base(body: dict[str, Any]) -> Optional[str]:
        b = body.get("base")
        return str(b) if b else None

    @app.get("/api/projects/{project_id}/plan")
    async def get_plan(project_id: str, request: Request) -> dict[str, Any]:
        """과제 맞춤 계획 · GPS. 계획이 없으면 plan=null (기존 트랙 스테퍼 · 개요서 그대로)."""
        ctx = plan_ctx(request, project_id)
        return plan_out(project_id, ctx)

    @app.get("/api/projects/{project_id}/plan/revisions/{version}")
    async def get_plan_revision(project_id: str, version: int, request: Request) -> dict[str, Any]:
        plan_ctx(request, project_id)
        rev = plans_or_503().store.revision(project_id, version)
        if not rev:
            raise HTTPException(404, "그 판본의 확정 기록이 없습니다.")
        return rev

    @app.post("/api/projects/kickoff", dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def project_kickoff(body: KickoffBody, request: Request) -> dict[str, Any]:
        """[새 과제] 과제명 · 목적 + 최종 산출물 계약으로 과제(발의 단계)와 계획 머리를 만든다.
        단계 초안은 이어서 /plan/draft (스트리밍)가 채운다. 무거운 실행은 하지 않는다."""
        ctx = ctx_of(request)
        name = body.name.strip()[:80]
        final = body.final_deliverable.strip()
        if not name:
            raise HTTPException(400, "과제명을 입력하세요.")
        if not final:
            raise HTTPException(400, "최종 산출물을 구체적으로 적어 주세요.")
        if body.deliverable_kind not in PLAN_KINDS:
            raise HTTPException(400, "최종 산출물 구분은 유형 또는 무형이어야 합니다.")
        p = plans_or_503()
        pid = f"web_idea_{int(time.time() * 1000):x}"
        engine.bb.get_project(pid, name, stage="IDEA")
        note = "\n".join(x for x in (
            f"[과제 킥오프] 목적: {body.purpose.strip()}" if body.purpose.strip() else "[과제 킥오프]",
            f"최종 산출물({'유형' if body.deliverable_kind == 'tangible' else '무형'}): {final}",
            f"희망 완료일: {body.target_date.strip()}" if body.target_date.strip() else "",
            f"참고 자료: {body.references.strip()}" if body.references.strip() else "") if x)
        engine.bb.log_event(IncomingEvent(event_id=f"web_{pid}_0", project_id=pid, thread_id="web_idea", source="web",
                                          actor=engine.requester_actor(), message=note[:4000]))
        plan = plan_call(p.store.create, pid, deliverable_kind=body.deliverable_kind, final_deliverable=final)
        audit(request, "과제 킥오프", pid, f"{name} · {final[:60]}")
        engine.events.broadcast({"type": "project", "project_id": pid, "message": "새 과제 킥오프"})
        return {"project_id": pid, "project_name": name, "lifecycle_stage": "IDEA", "plan": p.decorate(plan)}

    @app.post("/api/projects/{project_id}/plan/draft", dependencies=[Depends(rate_limited)])
    async def plan_draft(project_id: str, body: dict[str, Any], request: Request) -> Any:
        """AI 맞춤 단계 초안 (SSE: status → stage × N → done). 실제 작업 경로라 요청자 개인 구독을 먼저 쓴다.
        AI 를 쓸 수 없으면 트랙 프리셋 초안. 이미 합의된 계획은 여기서 덮지 않는다 (AI 재정리 사용)."""
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        p = plans_or_503()
        h = p.store.header(project_id)
        if not h:
            raise HTTPException(404, "먼저 과제 계획을 만들어야 합니다.")
        if h["status"] == "locked" or h["version"] > 1:
            raise HTTPException(409, "이미 확정된 계획입니다. 의견을 남기고 「AI에게 의견 반영해 재정리」를 쓰세요.")
        base = h["updated_at"]
        email = identity(ctx)

        async def gen() -> Any:
            yield plan_sse("status", {"message": "최종 산출물에서 거꾸로 맞춤 단계를 짜는 중입니다."})
            try:
                task = asyncio.ensure_future(p.generate_draft_plan(
                    project_id, purpose=str(body.get("purpose") or "")[:2000],
                    references=str(body.get("references") or "")[:4000],
                    target_date=str(body.get("target_date") or "")[:10], email=email))
                waited = 0
                # 3.5.0: 내 PC AI 는 몇 분 걸릴 수 있다. 15초마다 상태를 보내 Cloudflare 유휴 차단을 막고 화면에 진행을 알린다.
                while True:
                    done, _ = await asyncio.wait({task}, timeout=15)
                    if done:
                        break
                    waited += 15
                    yield plan_sse("status", {"message": f"AI가 단계를 짜는 중입니다 ({waited}초 경과)."})
                draft = task.result()
                for i, st in enumerate(draft["stages"]):
                    yield plan_sse("stage", {"index": i, "total": len(draft["stages"]), "stage": st})
                    await asyncio.sleep(0.04)
                plan = p.store.replace_stages(project_id, draft["stages"], summary=draft["summary"],
                                              definition_of_done=draft["definition_of_done"], base=base,
                                              origin=draft.get("origin"))
                engine.events.broadcast({"type": "plan", "project_id": project_id, "message": "과제 계획 초안"})
                out = plan_out(project_id, ctx)
                yield plan_sse("done", {"mode": draft["mode"], "plan": out["plan"], "gps": out["gps"],
                                           "can_edit": out["can_edit"], "can_lock": out["can_lock"],
                                           "version": plan["version"]})
            except PlanConflict as exc:
                yield plan_sse("error", {"message": str(exc), "status": 409})
            except (PlanError, PlanNotFound) as exc:
                yield plan_sse("error", {"message": str(exc), "status": 400})
            except Exception as exc:  # noqa: BLE001
                log.warning("과제 계획 초안 실패 (%s)", project_id, exc_info=True)
                yield plan_sse("error", {"message": f"계획 초안을 만들지 못했습니다: {exc}", "status": 500})

        return PlanStream(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/projects/{project_id}/plan/convert")
    async def plan_convert(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """[맞춤 계획으로 전환] 기존 과제(트랙 5단계)를 맞춤 계획으로 옮긴다. 지금 트랙 진행 상태를 이어 받는다."""
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        p = plans_or_503()
        statuses: list[str] = []
        try:
            flow = await project_flow(project_id, request)
            statuses = [str(st.get("status") or "todo") for st in flow.get("stages", [])]
        except HTTPException:
            raise
        except Exception:  # noqa: BLE001
            log.debug("전환용 흐름 상태 계산 실패 (%s)", project_id, exc_info=True)
        plan_call(p.convert, project_id, stage_statuses=statuses,
                  deliverable_kind=str(body.get("deliverable_kind") or ""),
                  final_deliverable=str(body.get("final_deliverable") or ""))
        return plan_changed(request, project_id, ctx, "맞춤 계획으로 전환", action="과제 계획 의견", detail="맞춤 계획 전환")

    def plan_edit(request: Request, project_id: str, kind: str, target_id: str, body: dict[str, Any], keys: Iterable[str],
                  labels: dict[str, str], current: dict[str, Any], save: Callable[..., Any]) -> None:
        """4.86.0 (ADR 086): 기획 문단 저장 공통. base_values 가 오면 칸 단위 세 값 대조, 충돌이면 내 입력을 개인 초안으로 남긴다.
        편집 시작 값이 전혀 없는 옛 요청은 다른 사람이 새 규칙으로 저장한 칸을 덮지 못한다."""
        mine = {k: body[k] for k in keys if k in body}
        bv = body.get("base_values") if isinstance(body.get("base_values"), dict) else None
        me = edit_me(request)
        stamps = engine.drafts.stamps(project_id, kind, target_id)
        label = str(current.get("title") or labels.get("summary") or "과제 계획")[:60] if kind == "plan_stage" else "과제 계획"
        if bv is None and not _base(body):
            blocked = edit_conflict.legacy_blocked(current, mine, stamps, me)
            if blocked:
                draft = keep_draft(request, project_id, kind, target_id, mine, label=label, reason="base_required")
                raise HTTPException(409, edit_conflict.detail(
                    "base_required", draft=draft, plan=plans_or_503().get(project_id),
                    conflicts=[{"field": k, "label": labels.get(k, k), "base": None, "current": current.get(k), "mine": mine[k],
                                **stamps.get(k, {})} for k in blocked]))
        try:
            save(base=_base(body), base_values=bv)
        except PlanEditConflict as exc:
            draft = keep_draft(request, project_id, kind, target_id, mine, base=bv, label=label, reason=exc.code)
            raise HTTPException(409, edit_conflict.detail(
                exc.code, draft=draft, plan=exc.current or plans_or_503().get(project_id),
                conflicts=[{**c, **stamps.get(c["field"], {})} for c in exc.conflicts])) from exc
        except PlanConflict as exc:
            if bv is not None or _base(body):  # 옛 판 비교로 거절됐어도 입력은 남긴다
                keep_draft(request, project_id, kind, target_id, mine, base=bv, label=label, reason="edit_conflict")
            raise HTTPException(409, str(exc)) from exc
        except PlanNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        except PlanError as exc:
            raise HTTPException(400, str(exc)) from exc
        plan = plans_or_503().get(project_id) or {}
        after = plan if kind == "plan" else next((x for x in plan.get("stages", []) if x.get("stage_id") == target_id), {})
        engine.drafts.stamp(project_id, kind, target_id, [k for k in mine if not edit_conflict.same_value(after.get(k), current.get(k))], me)
        engine.drafts.drop_target(edit_owner(request), project_id, kind, target_id)

    @app.put("/api/projects/{project_id}/plan")
    async def plan_update_header(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        p = plans_or_503()
        cur = p.store.header(project_id) or {}
        fields = {k: body[k] for k in PLAN_HEADER_LABELS if k in body}
        plan_edit(request, project_id, "plan", project_id, body, PLAN_HEADER_LABELS, PLAN_HEADER_LABELS, cur,
                  lambda **kw: p.store.update_header(project_id, fields, **kw))
        return plan_changed(request, project_id, ctx, "과제 계획 수정")

    @app.post("/api/projects/{project_id}/plan/stages")
    async def plan_add_stage(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        after = body.get("after_seq")
        plan_call(plans_or_503().store.add_stage, project_id, body,
                  after_seq=int(after) if isinstance(after, (int, str)) and str(after).lstrip("-").isdigit() else None,
                  base=_base(body))
        return plan_changed(request, project_id, ctx, "과제 계획 단계 추가")

    @app.put("/api/projects/{project_id}/plan/stages/{stage_id}")
    async def plan_update_stage(project_id: str, stage_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        p = plans_or_503()
        try:
            cur = p.store.stage(project_id, stage_id)
        except PlanNotFound:
            cur = {}
        plan_edit(request, project_id, "plan_stage", stage_id, body, PLAN_STAGE_FIELDS, PLAN_STAGE_LABELS, cur,
                  lambda **kw: p.store.update_stage(project_id, stage_id, body, **kw))
        return plan_changed(request, project_id, ctx, "과제 계획 단계 수정")

    @app.delete("/api/projects/{project_id}/plan/stages/{stage_id}")
    async def plan_delete_stage(project_id: str, stage_id: str, request: Request, base: str = "") -> dict[str, Any]:
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        p = plans_or_503()
        _, milestone_id = plan_call(p.store.delete_stage, project_id, stage_id, base=base or None)
        p.dismiss_milestone(milestone_id, project_id, identity(ctx))
        return plan_changed(request, project_id, ctx, "과제 계획 단계 삭제")

    @app.post("/api/projects/{project_id}/plan/stages/{stage_id}/move")
    async def plan_move_stage(project_id: str, stage_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        plan_call(plans_or_503().store.move_stage, project_id, stage_id, str(body.get("direction") or ""), base=_base(body))
        return plan_changed(request, project_id, ctx, "과제 계획 단계 순서 변경")

    @app.post("/api/projects/{project_id}/plan/stages/{stage_id}/progress")
    async def plan_stage_progress(project_id: str, stage_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """단계 진행 상태 (할 일 · 진행 · 막힘 · 완료). 판본을 올리지 않는다."""
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        plan_call(plans_or_503().store.set_progress, project_id, stage_id, str(body.get("status") or ""))
        return plan_changed(request, project_id, ctx, "과제 단계 진행 상태 변경")

    @app.post("/api/projects/{project_id}/plan/handoff")
    async def plan_handoff(project_id: str, request: Request) -> dict[str, Any]:
        """현재 집중 단계를 완료하고 다음 단계로 전환한다 (경로 /plan/handoff 는 하위 호환 유지)."""
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        _, done, nxt = plan_call(plans_or_503().store.handoff, project_id)
        msg = f"{done['seq']}단계 「{done['title']}」 완료" + (f" → {nxt['seq']}단계 「{nxt['title']}」 시작" if nxt else " · 모든 단계 완료")
        return plan_changed(request, project_id, ctx, msg, action="과제 단계 완료 전환", detail=msg)

    @app.post("/api/projects/{project_id}/plan/comments")
    async def plan_add_comment(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        c = plan_call(plans_or_503().store.add_comment, project_id, body=str(body.get("body") or ""),
                      author_email=identity(ctx) or "local", author_name=ctx.display_name or "",
                      author_role=ctx.role or "member",
                      stage_id=str(body.get("stage_id") or ""),
                      parent_id=str(body.get("parent_id") or ""))
        engine.events.broadcast({"type": "plan", "project_id": project_id, "message": "과제 계획 의견"})
        audit(request, "과제 계획 의견", project_id, c["body"][:80])
        return plan_out(project_id, ctx)

    @app.post("/api/projects/{project_id}/plan/comments/read")
    async def plan_read_comments(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """3.5.0: 화면에 보인 의견을 읽음으로 (내 의견 · AI 기록 제외). 다른 사람 화면의 읽음 표시도 바뀐다."""
        ctx = plan_ctx(request, project_id)
        ids = [str(i) for i in (body.get("ids") or []) if i][:200]
        n = plan_call(plans_or_503().store.mark_read, project_id, ids, identity(ctx))
        if n:
            engine.events.broadcast({"type": "plan_read", "project_id": project_id})
        return {"marked": n}

    @app.post("/api/projects/{project_id}/plan/comments/{comment_id}/react")
    async def plan_react_comment(project_id: str, comment_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = plan_ctx(request, project_id)
        plan_call(
            plans_or_503().store.toggle_comment_reaction,
            project_id,
            comment_id,
            emoji=str(body.get("emoji") or "👀"),
            user_email=identity(ctx) or "local",
            user_name=ctx.display_name or "",
        )
        engine.events.broadcast({"type": "plan", "project_id": project_id, "message": "과제 계획 의견 반응"})
        return plan_out(project_id, ctx)

    @app.post("/api/projects/{project_id}/plan/comments/{comment_id}/resolve")
    async def plan_resolve_comment(project_id: str, comment_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        plan_call(plans_or_503().store.resolve_comment, project_id, comment_id, bool(body.get("resolved", True)))
        engine.events.broadcast({"type": "plan", "project_id": project_id, "message": "과제 계획 의견 정리"})
        return plan_out(project_id, ctx)

    plan_ai_running: dict[str, str] = {}  # 3.5.0: 과제별 진행 중 AI 계획 재정리 (요청자)

    @app.post("/api/projects/{project_id}/plan/ai-revise", dependencies=[Depends(rate_limited)])
    async def plan_ai_revise(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """[AI에게 의견 반영해 계획 재정리]. 코파일럿 update_project_plan 의 확인 버튼도 여기로 온다.
        3.5.0: background=true 면 곧바로 started 를 돌려주고(내 PC AI 는 몇 분 걸릴 수 있다) 끝나면 plan_ai 이벤트."""
        ctx = plan_ctx(request, project_id, "edit_project_plans")
        p = plans_or_503()
        if project_id in plan_ai_running:
            raise HTTPException(409, "AI가 이미 이 과제 계획을 다시 정리하고 있습니다. 잠시 뒤 결과를 확인하세요.")
        instruction = str(body.get("instruction") or "")
        email = identity(ctx)
        if not instruction.strip() and not any(not c["resolved"] for c in (p.store.get(project_id) or {}).get("comments", [])):
            if not p.store.header(project_id):
                raise HTTPException(404, "이 과제에는 아직 맞춤 계획이 없습니다.")
            raise HTTPException(400, "반영할 의견이 없습니다. 단계에 의견을 먼저 남기거나 지시를 적어 주세요.")
        if body.get("background"):
            delegation_gate(request, {"instruction": instruction})

        async def work() -> dict[str, Any]:
            plan_ai_running[project_id] = email
            engine.events.broadcast({"type": "plan_ai", "project_id": project_id, "state": "running"})
            ok = False
            try:
                res = await p.revise_with_comments(project_id, email=email, instruction=instruction)
                ok = True
                return res
            finally:
                plan_ai_running.pop(project_id, None)
                engine.events.broadcast({"type": "plan_ai", "project_id": project_id, "state": "done" if ok else "failed"})

        if body.get("background"):
            job = engine.bgjobs.start(owner=email, project_id=project_id, title="AI 계획 재정리", kind="plan",
                                      source=_web_source(request))

            async def bg() -> None:
                try:
                    res = await work()
                except Exception as exc:  # noqa: BLE001
                    msg = str(exc) if isinstance(exc, (PlanAIUnavailable, PlanError, PlanNotFound)) else friendly_error(str(exc))
                    engine.bgjobs.finish(job["job_id"], ok=False, message=msg[:300])
                    notify_person(email, project_id, f"⚠️ AI 계획 재정리 실패: {msg}", kind="plan_ai")
                    return
                plan_changed(request, project_id, ctx, f"AI가 의견 {res['resolved']}건을 반영해 계획 재정리",
                             action="과제 계획 의견", detail="AI 재정리")
                engine.bgjobs.finish(job["job_id"], ok=True, message=f"계획 v{res['version']} 재정리")

            spawn(bg())
            return {**plan_out(project_id, ctx), "status": "started", "job_id": job["job_id"]}
        try:
            res = await work()
        except PlanAIUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except PlanNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        except PlanError as exc:
            raise HTTPException(400, str(exc)) from exc
        out = plan_changed(request, project_id, ctx, f"AI가 의견 {res['resolved']}건을 반영해 계획 재정리",
                           action="과제 계획 의견", detail="AI 재정리")
        return {**out, "resolved": res["resolved"], "summary": f"계획 v{res['version']}에 의견 {res['resolved']}건을 반영했습니다."}

    @app.post("/api/projects/{project_id}/plan/lock")
    async def plan_lock(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """[프로세스 확정 (Lock vN)]. 승인 권한자만. 확정 스냅숏을 남기고 일정 · 달력과 동기화한다."""
        ctx = plan_ctx(request, project_id, "approve_gates")
        plan = plan_call(plans_or_503().store.lock, project_id, actor=identity(ctx) or "local", base=_base(body))
        return plan_changed(request, project_id, ctx, f"과제 계획 v{plan['version']} 확정", action="과제 계획 확정",
                            detail=f"v{plan['version']}")

    @app.get("/api/me/plan-stages")
    async def my_plan_stages(request: Request) -> dict[str, Any]:
        """내가 담당인 진행 · 막힘 단계 (합의된 계획만). Phase 3 「내 업무 데스크」 최우선 칸."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        p = getattr(engine, "plans", None)
        if p is None:
            return {"stages": []}
        visible = project_filter(ctx)
        rows = [r for r in p.active_stages_for(identity(ctx)) if visible(r["project_id"])]
        names: dict[str, str] = {}
        for r in rows:
            if r["project_id"] not in names:
                try:
                    names[r["project_id"]] = project_or_404(r["project_id"]).project_name
                except HTTPException:
                    names[r["project_id"]] = r["project_id"]
        return {"stages": [{**r, "project_name": names.get(r["project_id"], r["project_id"])} for r in rows]}

    # ================================================================ v0.91: 모바일 빠른 입력 (아이디어방 메모 · 슬라이드 보완 메모)
    def _web_note(request: Request, project_id: str, text: str, tag: str) -> tuple[UserContext, str]:
        ctx = ensure_visible(request, project_id)
        project_or_404(project_id)
        text = (text or "").strip()
        if not text:
            raise HTTPException(400, "메모 내용을 입력하세요.")
        text = text[:4000]
        who = ctx.display_name or identity(ctx) or "대시보드"
        engine.bb.log_event(IncomingEvent(
            event_id=f"web_{tag}_{int(time.time() * 1000):x}", project_id=project_id, thread_id=f"web_{tag}", source="web",
            actor=engine.requester_actor(), message=text))
        # Platform 1.22.0: 팀 활동은 호출부의 audit()가 실제 입력 출처(모바일/웹)로 1건만 기록한다.
        # (기존에는 여기서 출처 'slack' 메시지로 1건 더 남아 Slack 공유로 오인되었다)
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": text[:120]})
        return ctx, who

    async def _note_to_slack(project_id: str, text: str) -> bool:
        """진행 중인 승인 스레드(없으면 최근 실행 스레드)에 답글, 그것도 없으면 과제 채널에 새 글."""
        project = project_or_404(project_id)
        gate = project.pending_human_gate or {}
        run = engine.telemetry.latest_run(project_id)
        thread_id = (gate.get("thread_id") or engine.ax.project_meta(project_id).get("thread_ts")  # v0.9: #Easytem_AX 과제 스레드
                     or (run["thread_id"] if run else ""))
        try:
            slack = slack_for(project_id, thread_id) if thread_id else None
            if slack is not None:
                await slack.notify(project_id, thread_id, text)
                return True
            if app.state.notifier is not None and slack_for(project_id, "thread"):
                await mcp_notify(project_id, text)
                return True
        except Exception:  # noqa: BLE001
            log.warning("Slack 메모 알림 실패", exc_info=True)
        return False

    @app.post("/api/projects/{project_id}/notes", dependencies=[Depends(rate_limited)])
    async def project_note(project_id: str, body: NoteBody, request: Request) -> dict[str, Any]:
        """[+] 빠른 입력 → 아이디어방 메모. Blackboard 대화 기록(개요서 재생성 재료)에 남긴다."""
        ctx = ctx_of(request)
        if not (ctx.can("run_commands") or ctx.can("report_bottlenecks")):
            raise HTTPException(403, "메모를 남길 권한이 없습니다.")
        _, who = _web_note(request, project_id, body.text, "memo")
        audit(request, "아이디어방 메모", project_id, body.text[:60])
        engine.changes.record(area="talk", entity="memo", label="메모", project_id=project_id, verb="남김", summary=body.text)
        slack = await _note_to_slack(project_id, f"📝 {who} 모바일 메모\n> {body.text.strip()[:1500]}") if body.post_to_slack else False
        return {"ok": True, "slack": slack}

    @app.post("/api/projects/{project_id}/photos", dependencies=[Depends(rate_limited)])
    async def project_photo(project_id: str, body: PhotoBody, request: Request) -> dict[str, Any]:
        """1.7.0 모바일 [실험 사진·파형 찍어 올리기]: 과제 입력 자료에 저장하고 과제 스레드에 알린다.
        지식창고(RAG) 등록은 유료 이미지 분석이 필요해 자동으로 하지 않는다."""
        import base64
        from .blackboard import safe_upload_name

        ctx = ctx_of(request)
        if not (ctx.can("run_commands") or ctx.can("report_bottlenecks")):
            raise HTTPException(403, "사진을 올릴 권한이 없습니다.")
        prefix = next((k for k in PHOTO_TYPES if body.data_url.startswith(k)), "")
        if not prefix:
            raise HTTPException(400, "JPEG 또는 PNG 사진만 올릴 수 있습니다.")
        try:
            raw = base64.b64decode(body.data_url[len(prefix):], validate=True)
        except ValueError:
            raise HTTPException(400, "사진 파일을 읽을 수 없습니다.") from None
        sig, ext = PHOTO_TYPES[prefix]
        if not raw.startswith(sig):
            raise HTTPException(400, "사진 형식이 올바르지 않습니다.")
        if len(raw) > PHOTO_MAX_BYTES:
            raise HTTPException(413, "사진이 너무 큽니다(3MB 이하).")
        caption = (body.caption or "").strip()[:500]
        original = (body.name or f"photo.{ext}").rsplit(".", 1)[0][:60] + f".{ext}"
        ensure_visible(request, project_id)
        project_or_404(project_id)
        req_key = ""
        rid = (body.client_request_id or "").strip()[:80]
        if rid:
            req_key = ops.client_request_key("photo", identity(ctx), project_id, rid)
            prev = ops.claim_client_request(req_key, kind="photo", project_id=project_id, actor=identity(ctx))
            if prev is not None:
                if prev["status"] == "done":
                    return {**prev["response"], "duplicate": True}
                raise HTTPException(409, "같은 사진을 저장하는 중입니다. 잠시 후 다시 확인하세요.")
        try:
            stored = safe_upload_name(original)
            _, who = _web_note(request, project_id, f"[현장 사진] {caption or original} ({stored})", "photo")
            path = engine.bb.inputs_dir(project_id) / stored
            path.write_bytes(raw)
            try:
                ops.record_upload(stored_name=stored, original_name=original, project_id=project_id, source="dashboard",
                                  uploaded_by=identity(ctx))
            except Exception:  # noqa: BLE001
                log.debug("업로드 파일명 기록 실패", exc_info=True)
            audit(request, "현장 사진 업로드", project_id, original)
            engine.changes.record(area="file", entity="photo", label="현장 사진", project_id=project_id, entity_id=stored,
                                  title=original, verb="올림", summary=caption)
            slack = (await _note_to_slack(project_id, f"📷 {who} 현장 사진: {caption or original}\n(대시보드 과제 입력 자료: {stored})")
                     if body.post_to_slack else False)
        except BaseException:
            if req_key:
                ops.release_client_request(req_key)
            raise
        result = {"ok": True, "stored_name": stored, "bytes": len(raw), "url": _static_url(engine, path), "slack": slack}
        if req_key:
            ops.finish_client_request(req_key, result)
        return result

    @app.post("/api/projects/{project_id}/slides/{slide_no}/feedback", dependencies=[Depends(rate_limited)])
    async def slide_feedback(project_id: str, slide_no: int, body: SlideNoteBody, request: Request) -> dict[str, Any]:
        """결과 PPT 뷰어 [이 슬라이드 보완 메모]: 슬라이드 번호를 붙여 Blackboard + Slack 과제 스레드에 등록.
        1.22.0: 판본 · 장 제목을 함께 받아 현재 판본과 대조. 메모는 항상 원래 판본 기준으로 보존하고, 장이 옮겨졌으면 새 위치를 제안."""
        ctx = ctx_of(request)
        if not ctx.can("view_artifacts"):
            raise HTTPException(403, f"권한이 없습니다: {PERMISSION_LABELS['view_artifacts']}")
        if slide_no < 1 or slide_no > 500:
            raise HTTPException(400, "슬라이드 번호가 올바르지 않습니다.")
        cur_ppt = next((a for a in reversed(engine.bb.list_artifacts(project_id)) if a.artifact_type == "ppt"), None)
        base_id = (body.artifact_id or "").strip()[:80]
        title = (body.slide_title or "").strip()[:200]
        stale, suggested, missing = False, None, False
        if cur_ppt is not None and (base_id or title):
            try:
                check_ppt_target(cur_ppt, slide_no=slide_no, base_artifact_id=base_id, slide_title=title)
            except PptTargetMismatch as exc:
                stale, suggested, missing = True, exc.suggested_slide_no, exc.reason == "slide_missing"
        ident = f" · 판본 {base_id}" if base_id else ""
        ident += f" · {title}" if title else ""
        text = f"[슬라이드 {slide_no} 보완 메모{ident}] {(body.text or '').strip()}"
        _, who = _web_note(request, project_id, text if (body.text or "").strip() else "", f"slide{slide_no}")
        audit(request, "슬라이드 보완 메모", project_id, f"#{slide_no} {body.text[:50]}")
        engine.changes.record(area="talk", entity="slide_note", label="발표자료 보완 메모", project_id=project_id,
                              entity_id=base_id or (cur_ppt.artifact_id if cur_ppt else ""), verb="남김", summary=body.text,
                              title=f"{slide_no}번 슬라이드" + (f" · {title}" if title else ""), need="view_artifacts")
        slack = await _note_to_slack(project_id, f"🖼️ {who} · 결과 PPT *슬라이드 {slide_no}*{ident} 보완 메모\n> {body.text.strip()[:1500]}") \
            if body.post_to_slack else False
        return {"ok": True, "slide_no": slide_no, "slack": slack, "stale": stale, "suggested_slide_no": suggested,
                "target_missing": missing, "current_artifact_id": cur_ppt.artifact_id if cur_ppt else ""}

    @app.get("/api/projects/{project_id}/promote-draft")
    async def promote_draft(project_id: str, request: Request) -> dict[str, Any]:
        """v0.8 PromoteModal: 개요서 초안 + 추천 트랙 + 다음 과제 코드. 개요서가 없으면 has_brief=false."""
        ensure_visible(request, project_id)
        project = project_or_404(project_id)
        meta = engine.ax.project_meta(project_id)
        brief = meta["brief"] or {}
        return {"project_id": project_id, "project_name": project_names().get(project_id) or display_name(project_id, project.project_name),
                "has_brief": bool(brief),
                "brief": brief, "lifecycle_stage": meta["lifecycle_stage"],
                "suggested_code": meta["project_code"] or engine.ax.next_project_code(),
                "recommended_track": brief.get("recommended_track") or meta["track_type"],
                "tracks": [t.to_dict() for t in TRACKS.values()], "busy": engine.is_busy(project_id)}

    @app.post("/api/projects/{project_id}/promote-draft",
              dependencies=[Depends(need("approve_gates")), Depends(rate_limited)])
    async def promote_draft_generate(project_id: str, request: Request) -> dict[str, Any]:
        """아이디어방의 대화 · 첨부 PDF/PPT 를 분석해 발의 초안(개요서)을 지금 만든다 (30초~1분)."""
        project_or_404(project_id)
        if engine.is_busy(project_id):
            raise HTTPException(409, "이 과제는 지금 실행 중입니다.")
        audit(request, "발의 초안 생성", project_id)
        res = await engine.update_brief(project_id, f"web_{int(time.time())}")
        if res.kind == "error":
            raise HTTPException(502, res.message)
        return await promote_draft(project_id, request)

    @app.put("/api/projects/{project_id}/track", dependencies=[Depends(need("approve_gates"))])
    async def put_track(project_id: str, body: PromoteBody, request: Request) -> dict[str, Any]:
        project_or_404(project_id)
        if body.track_type not in TRACKS:
            raise HTTPException(400, f"track_type 은 {', '.join(TRACKS)} 중 하나여야 합니다.")
        audit(request, "트랙 변경", project_id, body.track_type)
        engine.ax.set_track(project_id, body.track_type)
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "트랙 변경"})
        return engine.ax.project_meta(project_id)

    @app.put("/api/projects/{project_id}/lifecycle", dependencies=[Depends(need("approve_gates"))])
    async def put_lifecycle(project_id: str, body: LifecycleBody, request: Request) -> dict[str, Any]:
        project_or_404(project_id)
        try:
            engine.ax.set_lifecycle(project_id, body.lifecycle_stage)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "생명주기 변경", project_id, body.lifecycle_stage)
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": body.lifecycle_stage})
        return engine.ax.project_meta(project_id)

    # ---- 리서치 · 근거 DB
    @app.get("/api/evidences", dependencies=[Depends(need("view_artifacts"))])
    async def evidences(request: Request, project_id: str = "", grade: str = "", source_type: str = "", q: str = "",
                        verified_only: bool = False, limit: int = 500) -> dict[str, Any]:
        ctx = ctx_of(request)
        visible = project_filter(ctx)
        if project_id:
            ensure_visible(request, project_id)
        rows = engine.ax.list_evidences(project_id=project_id, grade=grade, source_type=source_type, q=q,
                                        verified_only=verified_only, limit=limit)
        rows = [r for r in rows if visible(r["project_id"])]
        names = project_names()
        metas = engine.ax.all_project_meta()
        for r in rows:
            r["project_name"] = names.get(r["project_id"]) or display_name(r["project_id"], "", metas.get(r["project_id"], {}))
            r["project_code"] = metas.get(r["project_id"], {}).get("project_code", "")
        rev = engine.ax.evidence_revision_map(project_id)
        for r in rows:
            info = rev.get(r["id"], {})
            r["superseded_by"] = info.get("superseded_by", "")
            r["corrects"] = info.get("corrects", "")
            rv = info.get("revision")
            r["revision"] = ({"id": rv["id"], "status": rv["status"], "prev_quant": rv["prev_quant"],
                              "new_quant": rv["new_quant"], "is_new": rv["new_evidence_id"] == r["id"]} if rv else None)
        summary = {g: sum(1 for r in rows if r["evidence_grade"] == g) for g in ("A", "B", "C")}
        summary["unverified"] = sum(1 for r in rows if not r["verified_by_sub_verifier"])
        summary["revision_pending"] = sum(1 for r in rows if (r["revision"] or {}).get("status") == "pending"
                                          and (r["revision"] or {}).get("is_new"))
        return {"items": rows, "summary": summary, "total": len(rows)}

    @app.post("/api/evidences/revisions/{revision_id}", dependencies=[Depends(need("view_artifacts"))])
    async def decide_evidence_revision(revision_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """같은 이름의 새 자료: 이전 결과 정정(correction) / 별도 측정(separate). 이전 근거와 과거 산출물은 보존한다."""
        rv = engine.ax.get_evidence_revision(revision_id)
        if not rv:
            raise HTTPException(404, "자료 변경 기록을 찾을 수 없습니다.")
        ensure_visible(request, rv["project_id"])
        decision = str(body.get("decision") or "")
        try:
            out = engine.ax.decide_evidence_revision(revision_id, decision, who_name(request))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        audit(request, "자료 정정 확정" if decision == "correction" else "별도 측정 확정", rv["project_id"],
              f"{rv['original_name']} {rv['prev_quant']} → {rv['new_quant']}")
        engine.events.broadcast({"type": "rag", "kind": "evidence_revision", "project_id": rv["project_id"],
                                 "message": f"{rv['original_name']}: {'이전 결과 정정' if decision == 'correction' else '별도 측정'}"})
        return out or {}

    # ---- 파이프라인 개선 (팀장 전용)
    @app.get("/api/admin/improvements", dependencies=[Depends(need("manage_rules"))])
    async def improvements(status: str = "proposed", bucket: str = "") -> dict[str, Any]:
        return {"items": engine.ax.list_proposals(status=status, bucket=bucket),
                "counts": engine.ax.proposal_counts()}

    @app.post("/api/admin/improvements/{pid}/approve", dependencies=[Depends(need("manage_rules"))])
    async def approve_improvement(pid: str, request: Request, body: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        try:
            res = engine.improver.approve(pid, body or None)
        except KeyError as exc:
            raise HTTPException(404, "개선 제안을 찾을 수 없습니다.") from exc
        audit(request, "파이프라인 개선 승인", res["proposal"].get("project_id", ""), res["proposal"].get("bucket", ""))
        engine.events.broadcast({"type": "rules", "message": "파이프라인 개선 반영"})
        return res

    @app.post("/api/admin/improvements/{pid}/dismiss", dependencies=[Depends(need("manage_rules"))])
    async def dismiss_improvement(pid: str, request: Request) -> dict[str, Any]:
        res = engine.improver.dismiss(pid)
        if res is None:
            raise HTTPException(404, "개선 제안을 찾을 수 없습니다.")
        audit(request, "파이프라인 개선 무시", res.get("project_id", ""), res.get("bucket", ""))
        return res

    @app.get("/api/admin/improvements/kpis", dependencies=[Depends(need("manage_rules"))])
    async def improvement_kpis(days: int = 30) -> dict[str, Any]:
        return engine.improver.kpis(max(1, min(days, 365)))

    @app.get("/api/admin/pipeline-tuning", dependencies=[Depends(need("manage_rules"))])
    async def pipeline_tuning() -> dict[str, Any]:
        from .pipeline_improver import load_synonyms, load_tuning

        return {"tuning": load_tuning(settings), "synonyms": load_synonyms(settings)}

    # ---- Engine 2.5: 개인별 '오늘 할 일 / 일정 비서' & 실시간 의도 반영
    @app.get("/api/me/daily-briefing")
    async def my_daily_briefing(request: Request) -> dict[str, Any]:
        """로그인한 팀원의 오늘 마감·지연 일정, 열린 병목, 승인 대기 게이트를 우선순위별로 브리핑한다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        email = identity(ctx)
        return engine.daily.build_daily_briefing(email=email)

    # ---- Engine 3.2.0: 출근 첫 화면 「내 업무 데스크」 · 내 백그라운드 AI 작업함 (RD-AX 3.0 Phase 3)
    @app.get("/api/me/morning-desk")
    async def my_morning_desk(request: Request) -> dict[str, Any]:
        """오늘의 집중 TASK Top 5 · 명령 칩 · 내 과제 GPS · 내 작업함을 한 번에 돌려준다 (LLM 호출 없음)."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        email = identity(ctx)
        jobs = engine.bgjobs.for_owner(email, visible=project_filter(ctx), limit=8)
        return await asyncio.to_thread(build_morning_desk, engine, email=email, role=ctx.role, can=ctx.can,
                                       visible=project_filter(ctx), jobs=jobs)

    @app.get("/api/me/jobs")
    async def my_background_jobs(request: Request, limit: int = 20) -> dict[str, Any]:
        """내가 건 백그라운드 AI 작업 (진행 중 먼저, 그다음 최신순). 남의 작업은 보이지 않는다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        jobs = engine.bgjobs.for_owner(identity(ctx), visible=project_filter(ctx), limit=max(1, min(limit, 50)))
        return {"jobs": jobs, "running": sum(1 for j in jobs if j["status"] == "running")}

    @app.post("/api/me/jobs/{job_id}/seen")
    async def my_job_seen(job_id: str, request: Request) -> dict[str, Any]:
        """Platform 4.79.0 (ADR 079 · 26장 U05): 결과를 실제로 연 뒤에만 부른다. 본인 작업만, 끝난 작업만 확인 표시.
        승인 · 질문이 남은 결과는 열어도 「검토 필요」로 남는다. 남의 작업과 없는 작업은 같은 404 로 답한다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        job = engine.bgjobs.get(job_id)
        visible = project_filter(ctx)
        if job is None or (job.get("project_id") and not visible(job["project_id"])):
            raise HTTPException(404, "작업을 찾을 수 없습니다.")
        out = engine.bgjobs.mark_seen(job_id, identity(ctx))
        if out is None:
            raise HTTPException(404, "작업을 찾을 수 없습니다.")
        return {"job": out}

    @app.post("/api/me/jobs/{job_id}/stop", dependencies=[Depends(need("run_commands"))])
    async def my_job_stop(job_id: str, request: Request) -> dict[str, Any]:
        """Platform 4.80.0 (5.0 작업 단위 11, ADR 080): 오른쪽 「내 작업」의 「작업 중지」. 패널을 접거나 닫는 것으로는 멈추지 않는다.
        본인 작업 · 볼 수 있는 과제만. 과제 실행을 실제로 멈춘 뒤에만 작업을 「중단」으로 닫는다(멈추지 못했으면 409, 작업은 그대로).
        닫힌 작업에는 늦게 온 결과가 아무것도 바꾸지 않는다(v1.2 30.1 ④)."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        job = engine.bgjobs.get(job_id)
        visible = project_filter(ctx)
        if job is None or job.get("owner") != identity(ctx) or (job.get("project_id") and not visible(job["project_id"])):
            raise HTTPException(404, "작업을 찾을 수 없습니다.")
        if job["status"] != "running":
            return {"job": engine.bgjobs.stop(job_id, identity(ctx)), "stopped": False}
        pid = job.get("project_id") or ""
        res = engine.cancel(pid) if pid else {"ok": False, "message": "이 작업은 여기서 멈출 수 없습니다."}
        if not res.get("ok"):
            raise HTTPException(409, res.get("message") or "작업을 멈추지 못했습니다. 과제 화면에서 상태를 확인하세요.")
        audit(request, "작업 중단", pid, res.get("run_id", ""))
        engine.bgjobs.stop_project(pid)
        return {"job": engine.bgjobs.stop(job_id, identity(ctx)), "stopped": True}

    @app.post("/api/me/intent/capture", dependencies=[Depends(rate_limited)])
    async def capture_member_intent(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """자연어 메모·대화에서 할 일/미팅 의도를 즉시 추출해 내 일정으로 반영한다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        text = str(body.get("text") or body.get("message") or "").strip()
        project_id = str(body.get("project_id") or "").strip()
        if not text:
            raise HTTPException(400, "추출할 문장(text)을 입력하세요.")
        email = identity(ctx)
        items = await engine.daily.extract_and_apply_intent(project_id, text, email=email)
        return {"ok": True, "created_count": len(items), "items": items}

    # ---- Engine 2.5: 재귀 개선 폐루프 & AX Engine 품질 벤치마크 자동 채점
    @app.post("/api/admin/benchmark/run", dependencies=[Depends(need("manage_rules")), Depends(rate_limited)])
    async def run_benchmark_api(request: Request) -> dict[str, Any]:
        from .benchmark_harness import run_engine_benchmark

        res = await run_engine_benchmark(engine)
        audit(request, "엔진 벤치마크 실행", res["project_id"], f"{res['total_score']}/{res['max_score']}")
        team_change("benchmark", "엔진 벤치마크", "", verb="실행", summary=f"{res['total_score']} / {res['max_score']}점",
                    perm="manage_rules")
        return res

    @app.get("/api/admin/benchmark/history", dependencies=[Depends(need("manage_rules"))])
    async def benchmark_history_api(limit: int = 20) -> dict[str, Any]:
        from .benchmark_harness import list_benchmark_history

        items = list_benchmark_history(engine, limit=max(1, min(limit, 100)))
        return {"items": items, "count": len(items)}

    @app.post("/api/admin/recursive-improve", dependencies=[Depends(need("manage_rules")), Depends(rate_limited)])
    async def recursive_improve_api(request: Request, body: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        from .benchmark_harness import run_recursive_improvement_cycle

        opts = body or {}
        min_ev = int(opts.get("min_evidence", 2))
        run_bench = bool(opts.get("run_benchmark", True))
        res = await run_recursive_improvement_cycle(engine, min_evidence=min_ev, run_benchmark=run_bench)
        audit(request, "재귀 개선 사이클", "", f"규칙 {res['promoted_rules_count']}건 승격")
        return res

    # ---- Engine 2.6: 관리자 통합 관제 (계정·허가·실시간 접속자 / 로컬 DB·멀티모달·벤치마크 파이프라인 / 저활용 영역 자동 진단)
    @app.get("/api/admin/monitor/users", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_monitor_users() -> dict[str, Any]:
        """전체 팀원 허가 상태, 관리자 지정 현황, PC/모바일 실시간 접속자, Connect 기기 및 Slack 활동 통합 점검."""
        return engine.monitor.admin_users_overview()

    @app.post("/api/admin/users/{email}/designate-admin", dependencies=[Depends(need("manage_users_permissions"))])
    async def designate_admin(email: str, request: Request, body: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """특정 팀원을 관리자(role='lead')로 지정하거나 일반 팀원(role='member')으로 변경한다."""
        clean_email = email.strip().lower()
        make_admin = True if body is None else bool(body.get("is_admin", True))
        if not make_admin:
            protect_admin(request, clean_email)
        new_role = "lead" if make_admin else "member"
        user = ops.upsert_user(clean_email, role=new_role, is_active=True)
        audit(request, "관리자 권한 지정" if make_admin else "관리자 권한 해제", "", f"{clean_email} → {new_role}")
        engine.events.broadcast({"type": "permissions", "message": f"계정 권한 변경: {clean_email} ({new_role})"})
        return {"ok": True, "user": user}

    @app.get("/api/admin/monitor/overview", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_monitor_overview(days: int = 30) -> dict[str, Any]:
        """로컬 DB 용량·테이블 수, Qdrant 벡터 저장소, 멀티모달 자산 분포, 공용 API 토큰·비용, 벤치마크 추이, 파이프라인 건강도 통합 스냅샷."""
        return engine.monitor.system_overview(days=max(1, min(days, 365)))

    @app.get("/api/admin/monitor/api-usage", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_monitor_api_usage(days: int = 30) -> dict[str, Any]:
        """AX 시스템에 부여된 공용 API(billed_to='team') 토큰 사용량·비용·일일 예산 잔액·제공사/모델/에이전트/과제별 분석 및 개인 구독 분담률."""
        return engine.monitor.shared_api_usage_overview(days=max(1, min(days, 365)))

    @app.get("/api/admin/monitor/underutilized", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_monitor_underutilized(days: int = 30) -> dict[str, Any]:
        """시스템에서 가장 활용이 안 되거나 반려율이 높은 사각지대를 자동 진단하고 업데이트·패치 권고안을 반환한다."""
        return engine.monitor.analyze_underutilization(days=max(1, min(days, 365)))

    @app.get("/api/admin/golden-cases", dependencies=[Depends(need("manage_rules"))])
    async def golden_cases(track_type: str = "") -> list[dict[str, Any]]:
        return engine.ax.list_golden_cases(track_type)

    @app.post("/api/projects/{project_id}/golden", dependencies=[Depends(need("manage_rules"))])
    async def add_golden(project_id: str, body: GoldenBody, request: Request) -> dict[str, Any]:
        project_or_404(project_id)
        audit(request, "모범 과제 등록", project_id)
        return engine.register_golden_case(project_id, body.key_lessons)

    @app.delete("/api/admin/golden-cases/{gid}", dependencies=[Depends(need("manage_rules"))])
    async def delete_golden(gid: str) -> dict[str, Any]:
        if not engine.ax.delete_golden_case(gid):
            raise HTTPException(404, "모범 과제를 찾을 수 없습니다.")
        return {"ok": True}

    @app.post("/api/projects/{project_id}/ppt/revise",
              dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def revise_ppt_endpoint(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """v1.0~Stage2: 특정 슬라이드(slide_no) 및 추가 참조 파일(attachments) 반영 정밀 PPT 부분 수정."""
        ctx = ensure_visible(request, project_id)
        project_or_404(project_id)
        feedback = str(body.get("feedback") or body.get("text") or "").strip()
        if not feedback:
            raise HTTPException(400, "수정 지시(feedback)를 입력하세요.")
        raw_slide_no = body.get("slide_no")
        slide_no: Optional[int] = None
        if raw_slide_no is not None and str(raw_slide_no).strip() != "":
            try:
                slide_no = int(raw_slide_no)
            except (TypeError, ValueError) as exc:
                raise HTTPException(400, "slide_no 는 정수여야 합니다.") from exc
            if slide_no < 1 or slide_no > 200:
                raise HTTPException(400, "slide_no 범위가 올바르지 않습니다.")
        ws_root_resolved = engine.settings.workspace_dir.resolve()
        proj_ws_resolved = (ws_root_resolved / safe_name(project_id)).resolve()
        safe_attachments: list[str] = []
        missing: list[str] = []
        for raw_att in (body.get("attachments") or []):
            if not isinstance(raw_att, str) or not raw_att.strip():
                continue
            cand = Path(raw_att.strip())
            if not cand.is_absolute():
                cand = (proj_ws_resolved / cand).resolve()
            else:
                cand = cand.resolve()
            if cand.is_file() and cand.is_relative_to(proj_ws_resolved):
                safe_attachments.append(str(cand))
            else:
                missing.append(Path(raw_att.strip()).name)
        base_artifact_id = str(body.get("base_artifact_id") or "").strip()[:80]
        slide_title = str(body.get("slide_title") or "").strip()[:200]

        def keep_memo(reason: str) -> None:
            # 1.22.0: 중단된 요청도 메모로 보존 (요청 당시 판본 · 장 번호 · 제목 포함)
            tag = f"[보류된 PPT 수정 요청{f' #{slide_no}' if slide_no else ''}"
            tag += f" · 판본 {base_artifact_id}" if base_artifact_id else ""
            tag += f" · {slide_title}" if slide_title else ""
            _web_note(request, project_id, f"{tag}] {feedback} (사유: {reason})", f"pptkeep{slide_no or 0}")

        if missing:
            keep_memo("참조 자료 누락")
            raise HTTPException(409, {"message": f"참조 자료를 찾을 수 없어 수정하지 않았습니다: {', '.join(missing)[:300]}",
                                      "reason": "attachment_missing", "missing": missing, "memo_saved": True})
        engine.bind_requester(email=identity(ctx))
        try:
            res = await engine.revise_ppt_slide(
                project_id, "web_ppt_revise", feedback,
                attachments=safe_attachments or None, slide_no=slide_no,
                base_artifact_id=base_artifact_id, slide_title=slide_title,
            )
        except PptTargetMismatch as exc:
            keep_memo(exc.reason)
            raise HTTPException(409, {**exc.to_dict(), "memo_saved": True}) from None
        audit(request, "PPT 부분 수정", project_id, f"{f'#{slide_no} ' if slide_no else ''}{feedback[:80]}")
        changed = next((n for n in res.notes if n.startswith("바뀐 장: ")), "")
        return {"ok": res.kind == "completed", "kind": res.kind, "message": res.message,
                "slide_no": slide_no, "artifacts": [a.artifact_id for a in res.artifacts], "files": res.files,
                "changed_slides": [int(x) for x in re.findall(r"#(\d+)", changed)]}

    @app.websocket("/ws/events")
    async def ws_events(ws: WebSocket) -> None:
        ctx = rbac.resolve(ws.state, ws.headers)
        if not ctx.active:
            await ws.close(code=1008)
            return
        await ws.accept()
        q = engine.events.subscribe()
        show_costs = ctx.can("view_api_costs")
        try:
            await ws.send_json({"type": "hello", "message": "connected", "role": ctx.role})
            while True:
                ev = await q.get()
                ctx = rbac.resolve(ws.state, ws.headers)
                if not ctx.active:
                    await ws.close(code=1008)
                    return
                if ev.get("type") == "audit" and not ctx.can("manage_users_permissions"):
                    continue
                show_costs = ctx.can("view_api_costs")
                if ev.get("project_id") and not project_filter(ctx)(ev["project_id"]):
                    continue  # 비공개 과제 이벤트는 권한 없는 사용자에게 보내지 않는다
                if ev.get("owner") and ev["owner"] != identity(ctx):
                    continue  # 1.12.0: 내 PC AI 작업 단계는 본인 화면에만
                await ws.send_json(ev if show_costs else strip_costs(ev))
        except (WebSocketDisconnect, RuntimeError):
            pass
        except Exception:  # noqa: BLE001
            log.debug("WebSocket 종료", exc_info=True)
        finally:
            engine.events.unsubscribe(q)

    # ------------------------------------------------------------ Engine 2.7: Slack 팀원 동기화 & `#긴급업무` 경량 루틴 API
    @app.post("/api/admin/slack/sync-members", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_sync_slack_members(request: Request) -> dict[str, Any]:
        """Slack 초대 멤버를 지금 조회해 대시보드 접근 권한(users 표)에 즉시 동기화한다."""
        n = app.state.notifier
        sync_fn = getattr(n, "sync_workspace_members", None) if n is not None else None
        if sync_fn is None:
            return {"ok": False, "slack_connected": False, "added": 0, "updated": 0, "total_synced": 0,
                    "message": "Slack 어댑터가 연결되어 있지 않습니다 (API 단독 실행 또는 모의 모드)."}
        res = await sync_fn()
        audit(request, "팀원 매핑 저장", "", f"Slack 자동 동기화 +{res['added']} / 갱신 {res['updated']}")
        return {"ok": True, "slack_connected": True, **res}

    def _sync_urgent_slack(task: Optional[dict[str, Any]]) -> None:
        if not task:
            return
        n = app.state.notifier
        fn = getattr(n, "sync_urgent_task_to_slack", None) if n is not None else None
        if fn is not None:
            spawn(fn(task))

    @app.get("/api/urgent-tasks")
    async def list_urgent_tasks(request: Request, include_done: bool = False) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        items = engine.urgent.list(include_done=include_done, limit=80)
        # 3.5.0: 열린 긴급업무마다 AX 추천 작업을 미리 붙인다 (규칙 기반이라 모델 호출 · 비용 없음)
        for x in items:
            if x["status"] != "done":
                try:
                    x["ax_recs"] = engine.urgent.recommend_ax_actions(x["id"])
                except Exception:  # noqa: BLE001
                    x["ax_recs"] = []
        return {
            "items": items,
            "open_count": sum(1 for x in items if x["status"] != "done"),
            "can_manage": ctx.active,
            "channel_name": f"#{settings.slack_urgent_channel_name}",
        }

    @app.post("/api/urgent-tasks/parse")
    async def parse_urgent_task_api(body: dict[str, Any], request: Request) -> dict[str, Any]:
        from .urgent_tasks import parse_urgent_directive

        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        text = str(body.get("text") or body.get("raw_text") or "").strip()
        return parse_urgent_directive(text, users=ops.list_users())

    @app.post("/api/urgent-tasks")
    async def create_urgent_task_api(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        src = _web_source(request)
        req_email = identity(ctx)
        req_name = who_name(request)
        raw_text = str(body.get("raw_text") or "").strip()
        if raw_text and not body.get("title"):
            task = engine.urgent.create_from_text(
                raw_text, source=src, requester_email=req_email, requester_name=req_name,
            )
        else:
            title = str(body.get("title") or raw_text).strip()
            if not title:
                raise HTTPException(400, "업무 제목 또는 지시 문장을 입력해 주세요.")
            task = engine.urgent.create(
                title=title,
                description=str(body.get("description") or raw_text),
                priority=str(body.get("priority") or "urgent"),
                due_date=str(body.get("due_date") or ""),
                source=src,
                requester_email=req_email,
                requester_name=req_name,
                items=body.get("items") if isinstance(body.get("items"), list) else [],
            )
        audit(request, "긴급업무 등록", "", task["title"])
        _sync_urgent_slack(task)
        engine.events.broadcast({"type": "urgent_tasks", "task_id": task["id"], "message": f"#긴급업무 등록: {task['title']}"})
        return task

    @app.patch("/api/urgent-tasks/{task_id}")
    async def update_urgent_task_api(task_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        updated = engine.urgent.update(task_id, **body)
        if not updated:
            raise HTTPException(404, "긴급업무를 찾을 수 없습니다.")
        audit(request, "긴급업무 처리", "", f"{updated['title']} ({updated['status']})")
        _sync_urgent_slack(updated)
        engine.events.broadcast({"type": "urgent_tasks", "task_id": task_id, "message": f"#긴급업무 갱신: {updated['title']}"})
        return updated

    @app.post("/api/urgent-tasks/{task_id}/items")
    async def add_urgent_item_api(task_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        title = str(body.get("title") or "").strip()
        if not title:
            raise HTTPException(400, "세부 항목 내용을 입력해 주세요.")
        updated = engine.urgent.add_item(
            task_id,
            title=title,
            assignee_name=str(body.get("assignee_name") or ""),
            assignee_email=str(body.get("assignee_email") or ""),
        )
        if not updated:
            raise HTTPException(404, "긴급업무를 찾을 수 없습니다.")
        _sync_urgent_slack(updated)
        engine.events.broadcast({"type": "urgent_tasks", "task_id": task_id, "message": f"#긴급업무 항목 추가: {title}"})
        return updated

    @app.patch("/api/urgent-tasks/{task_id}/items/{item_id}")
    async def toggle_urgent_item_api(task_id: str, item_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        actor = who_name(request)
        updated = engine.urgent.toggle_item(task_id, item_id, actor=actor, status=body.get("status"))
        if not updated:
            raise HTTPException(404, "항목을 찾을 수 없습니다.")
        if updated.get("unchanged"):
            return updated
        audit(request, "긴급업무 처리", "", f"{updated['title']} ({updated['done_count']}/{updated['total_count']})")
        _sync_urgent_slack(updated)
        engine.events.broadcast({"type": "urgent_tasks", "task_id": task_id, "message": f"#긴급업무 진행률 {updated['progress_pct']}%"})
        return updated

    @app.delete("/api/urgent-tasks/{task_id}/items/{item_id}")
    async def delete_urgent_item_api(task_id: str, item_id: str, request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        updated = engine.urgent.delete_item(task_id, item_id)
        if not updated:
            raise HTTPException(404, "긴급업무를 찾을 수 없습니다.")
        _sync_urgent_slack(updated)
        engine.events.broadcast({"type": "urgent_tasks", "task_id": task_id, "message": "#긴급업무 항목 삭제"})
        return updated

    @app.post("/api/urgent-tasks/{task_id}/synthesize")
    async def synthesize_urgent_task_api(task_id: str, request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        task = engine.urgent.get(task_id)
        if not task:
            raise HTTPException(404, "긴급업무를 찾을 수 없습니다.")
        return synthesize_urgent(request, task)

    def synthesize_urgent(request: Request, task: dict[str, Any]) -> dict[str, Any]:
        task_id = task["id"]
        msgs: list[dict[str, Any]] = []
        if task.get("slack_channel_id") and task.get("slack_thread_ts"):
            for m in engine.ax.slack_messages(task["slack_channel_id"], task["slack_thread_ts"]):
                uid = str(m.get("user_id") or "")
                msgs.append({**m, "speaker": engine.ax.cached_name(uid) or uid or "팀원"})
        md = engine.urgent.build_synthesis_markdown(task_id, thread_messages=msgs)
        audit(request, "긴급업무 처리", "", f"취합 요약 생성: {task['title']}")
        return engine.urgent.get(task_id) or {**task, "summary_md": md}

    @app.get("/api/urgent-tasks/{task_id}/recommend")
    async def recommend_urgent_task_api(task_id: str, request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        task = engine.urgent.get(task_id)
        if not task:
            raise HTTPException(404, "긴급업무를 찾을 수 없습니다.")
        return {"task_id": task_id, "items": engine.urgent.recommend_ax_actions(task_id)}

    @app.delete("/api/urgent-tasks/{task_id}")
    async def delete_urgent_task_api(task_id: str, request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        if not engine.urgent.delete(task_id):
            raise HTTPException(404, "긴급업무를 찾을 수 없습니다.")
        engine.events.broadcast({"type": "urgent_tasks", "task_id": task_id, "message": "#긴급업무 삭제"})
        return {"deleted": task_id}

    # ------------------------------------------------------------ Engine 2.8: AI 다음 작업 제안 · 팀장 PC 업무 성향 메모리 · 이카운트 메일 연동
    @app.get("/api/me/next-actions")
    async def my_next_actions(request: Request, project_id: str = "", route: str = "home", limit: int = 4) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        if project_id and not project_filter(ctx)(project_id):
            project_id = ""
        return await engine.next_actions.suggest_conversational(
            email=identity(ctx),
            role=ctx.role,
            discipline=ctx.discipline,
            project_id=project_id,
            route=route,
            limit=limit,
            visible=project_filter(ctx),
        )

    @app.post("/api/me/quick-ask", dependencies=[Depends(rate_limited)])
    async def quick_ask(body: QuickAskBody, request: Request) -> dict[str, Any]:
        """Engine 2.12.0: 팀 공용 키 즉답. 조회·요약·위치 질문만 경량 모델이 현황 데이터로 바로 답하고,
        변경·발송·작성 요청이나 한도 초과·키 없음·실패 때는 route="command" 로 돌려 개인 구독 경로로 넘긴다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        pid = (body.project_id or "").strip()
        if pid:
            ensure_visible(request, pid)
        q = (body.q or "").strip()
        if not q:
            raise HTTPException(400, "질문이 비어 있습니다.")
        from .quick_ask import build_facts, classify

        if classify(q)[0] != "quick":  # 작업 요청은 현황을 모으지 않고 바로 넘긴다
            return {"route": "command", "reason": classify(q)[1]}
        visible = project_filter(ctx)
        plist = await projects(request)
        ms: list[dict[str, Any]] = []
        if ctx.can("view_milestones_meetings"):
            try:
                ms = [x for x in meetings.list_meetings_and_milestones(pid, False)["milestones"]
                      if visible(x["project_id"])]
            except Exception:  # noqa: BLE001
                log.debug("즉답 일정 수집 실패", exc_info=True)
        results = engine.events.recent_results(10, visible)
        facts = build_facts(plist, ms, results, project_id=pid)
        out = await engine.quick.answer(q, facts, email=identity(ctx))
        if not ctx.can("view_api_costs"):
            out.pop("cost_usd", None)
        return out

    # ------------------------------------------------------------ Engine 3.0.0: 전역 AI 코파일럿 (SSE)
    from .copilot import Copilot, CopilotCtx, sse as copilot_sse
    from fastapi.responses import StreamingResponse

    copilot = Copilot(engine)
    app.state.copilot = copilot

    async def copilot_ctx(request: Request, ctx: UserContext) -> CopilotCtx:
        visible = project_filter(ctx)
        try:
            plist = [p for p in await projects(request) if visible(p.get("project_id", ""))]
        except Exception:  # noqa: BLE001
            log.debug("코파일럿 과제 목록 수집 실패", exc_info=True)
            plist = []
        ms: list[dict[str, Any]] = []
        if ctx.can("view_milestones_meetings"):
            try:
                ms = [x for x in meetings.list_meetings_and_milestones("", False)["milestones"] if visible(x["project_id"])]
            except Exception:  # noqa: BLE001
                log.debug("코파일럿 일정 수집 실패", exc_info=True)

        async def _start(pid: str, message: str) -> dict[str, Any]:
            if not (ctx.can("run_commands") and visible(pid)):
                raise PermissionError("이 과제에 AI 작업을 지시할 권한이 없습니다.")
            try:
                return start_web_command(request, pid, message, label="코파일럿 작업", audit_kind="코파일럿 지시",
                                         origin="AX 코파일럿 대화")
            except HTTPException as exc:
                raise RuntimeError(str(exc.detail)) from exc
            except Paused as exc:  # 4.93.0: 새 작업 맡기기가 멈춘 동안에는 대화로 그 사실만 알린다
                raise RuntimeError(str(exc)) from exc

        async def _synth(task_id: str) -> dict[str, Any]:
            task = engine.urgent.get(task_id)
            if not task:
                raise RuntimeError("긴급업무를 찾을 수 없습니다.")
            return synthesize_urgent(request, task)

        return CopilotCtx(email=identity(ctx), role=ctx.role, display_name=ctx.display_name or "",
                          discipline=ctx.discipline or "", can=ctx.can, visible=visible, projects=plist,
                          start_command=_start, synthesize_urgent=_synth, milestones=ms)

    @app.post("/api/copilot/chat", dependencies=[Depends(rate_limited)])
    async def copilot_chat(body: dict[str, Any], request: Request) -> Any:
        """전역 코파일럿 대화 (SSE). 이벤트: status · delta · client_action · background_job · done.
        메일은 초안 모달만 열고, 기록 변경은 확인 버튼(confirm_action)으로 돌려준다 — 서버가 직접 보내거나 바꾸지 않는다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        message = str(body.get("message") or "").strip()
        if not message:
            raise HTTPException(400, "메시지가 비어 있습니다.")
        view = body.get("view_context") if isinstance(body.get("view_context"), dict) else {}
        pid = str(view.get("project_id") or "").strip()
        if pid and not project_filter(ctx)(pid):
            view = {**view, "project_id": ""}  # 볼 수 없는 과제 맥락은 버린다
        history = [h for h in (body.get("history") or []) if isinstance(h, dict)][-8:]
        cctx = await copilot_ctx(request, ctx)
        show_cost = ctx.can("view_api_costs")

        async def gen() -> Any:
            try:
                async for ev in copilot.chat(cctx, message, view=view, history=history,
                                             session_id=str(body.get("session_id") or "")):
                    data = ev.get("data") or {}
                    if not show_cost:
                        data = {k: v for k, v in data.items() if k not in ("cost_usd", "usage")}
                    yield copilot_sse(ev.get("event", "delta"), data)
            except Exception:  # noqa: BLE001
                log.warning("코파일럿 SSE 실패", exc_info=True)
                yield copilot_sse("error", {"message": "코파일럿 서버에서 처리 중 오류가 발생했습니다. 작업 상태를 확인한 뒤 다시 시도하세요."})
                yield copilot_sse("done", {"sources": [], "followups": [], "tools": [], "mode": "error"})

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ------------------------------------------------------------ Platform 4.88.0: 선임 연구원(B) 읽기 전용 검토 (5.0 단위 10, ADR 090)
    @app.post("/api/copilot/review", dependencies=[Depends(rate_limited)])
    async def copilot_review(body: dict[str, Any], request: Request) -> Any:
        """검증된 계산기(배터리 사용 일수 · 구동 시간 · 한 축 여유)로 B 검토 한 건을 돌려준다. 아무것도 쓰지 않고 모델도 부르지 않는다.
        prior 가 있으면 자기 정정(revise): 바뀐 값이 근거와 겹칠 때만 다시 계산하고, 의견이 바뀌면 거둔다. 단위 23 평가 세트가 같은 함수를 쓴다."""
        from .senior_review import CALCS, review as b_review, revise as b_revise

        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        pid = str(body.get("project_id") or "")
        if pid and not project_filter(ctx)(pid):
            raise HTTPException(404, "과제를 찾을 수 없습니다.")
        kind = str(body.get("kind") or (body.get("prior") or {}).get("kind") or "")
        if kind not in CALCS:
            raise HTTPException(400, "검증된 계산기가 없는 검토입니다. 코파일럿 대화로 물어 주세요.")
        keep = ("kind", "inputs", "ranges", "conditions", "checkable", "basis_rev", "depth", "decision", "axis", "standby_kind")
        case = {k: body[k] for k in keep if k in body}
        if isinstance(body.get("prior"), dict):
            outs = [o for o in (body.get("outputs") or []) if isinstance(o, dict)][:40]
            return b_revise(body["prior"], dict(body.get("changes") or {}), case=case, outputs=outs)
        return b_review(case)

    # ------------------------------------------------------------ Platform 4.68.0: AI 요청 관측 (AI-01, ADR 069)
    async def observe_compare(request: Request, project_id: str, message: str, label: str) -> str:
        """비교 실행: 코파일럿과 같은 경로로 한 번 답하고, 이 실행만 질문 · 답변 글을 남긴다. 관측 기록 ID 를 돌려준다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        cctx = await copilot_ctx(request, ctx)
        rid = ""
        async for ev in copilot.chat(cctx, message, view={"route": "project", "project_id": project_id},
                                     observe={"keep": True, "label": label}):
            if ev.get("event") == "done":
                rid = str((ev.get("data") or {}).get("observe_id") or "")
        return rid

    from .ai_observe_routes import install as install_observe

    install_observe(app, engine, ensure_visible=ensure_visible, who=lambda r: identity(ctx_of(r)) or "local", audit=audit,
                    run_compare=observe_compare, rate_limited=rate_limited)

    # ------------------------------------------------------------ Platform 4.2.0: 능동형 코파일럿 (L1 텔레메트리 · L2 4:3:2 랭커 · L3 개인 PC 유휴 추론)
    def proactive_user(ctx: UserContext) -> Any:
        """요청자 맥락(이메일 · 역할 · 볼 수 있는 과제)을 워커가 재사용하도록 기억해 둔다."""
        return engine.proactive_engine.remember_user(
            identity(ctx), role=ctx.role, discipline=ctx.discipline or "",
            display_name=ctx.display_name or "", visible=project_filter(ctx))

    @app.post("/api/copilot/telemetry", status_code=202)
    async def copilot_telemetry(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """화면 체류 · 클릭 메타데이터 배치(최대 20건). 프롬프트 · 파일 본문은 받지 않는다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        raw = body.get("events") if isinstance(body, dict) else None
        if not isinstance(raw, list):
            raise HTTPException(400, "events 배열이 필요합니다.")
        visible = project_filter(ctx)
        events = [e for e in raw[:20] if isinstance(e, dict)
                  and (not str(e.get("project_id") or "").strip() or visible(str(e.get("project_id")).strip()))]
        u = proactive_user(ctx)
        if u.email and events:
            await asyncio.to_thread(engine.proactive_store.record_events, u.email, events)
            engine.proactive_engine.enqueue(u.email, "telemetry")
        return {"ok": True}

    @app.get("/api/copilot/proactive")
    async def copilot_proactive(request: Request, route: str = "home", project_id: str = "", tab: str = "") -> dict[str, Any]:
        """화면 맥락 선제 제안: L2 4:3:2 결정론 랭킹 즉시 반환 + 유효 L3 캐시 병합. 팀 공용 LLM 호출 0회."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        if project_id and not project_filter(ctx)(project_id):
            project_id = ""
        u = proactive_user(ctx)
        if not engine.rollout.allowed("auto_intervention", u.email or ""):
            # 4.93.0 (ADR 095, 30.3 ②): 자동 개입만 멈춘다. 직접 질문 · 요청 시 근거 보기는 그대로
            return {"greeting": "", "route": route or "home", "project_id": project_id, "tab": tab, "items": [],
                    "llm_polished": False, "confidence": 0.0, "teaser_line": "", "inferred_intent": "", "secondary_note": "",
                    "active_directives_count": 0, "state_hash": "", "paused": "auto_intervention",
                    "copilot_enabled": bool(getattr(settings, "copilot_enabled", True))}
        out = engine.proactive_engine.proactive(u, route=route, project_id=project_id, tab=tab, limit=3)
        return {**out, "copilot_enabled": bool(getattr(settings, "copilot_enabled", True))}

    def directive_error(exc: ValueError) -> HTTPException:
        msg = str(exc)
        return HTTPException(409 if "까지" in msg else 400, msg)

    @app.get("/api/copilot/directives")
    async def list_copilot_directives(request: Request, all: bool = True) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        visible = project_filter(ctx)
        items = [d for d in engine.proactive_store.list_directives(identity(ctx), active_only=not all)
                 if not d["scope_project_id"] or visible(d["scope_project_id"])]
        return {"items": items, "active_count": sum(1 for d in items if d["active"])}

    @app.post("/api/copilot/directives")
    async def add_copilot_directive(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        pid = str(body.get("scope_project_id") or "").strip()
        if pid and not project_filter(ctx)(pid):
            raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")
        try:
            prio = int(body.get("priority") or 1)
        except (TypeError, ValueError):
            prio = 1
        u = proactive_user(ctx)
        try:
            d = engine.proactive_store.add_directive(u.email, str(body.get("raw_text") or ""),
                                                     scope_route=str(body.get("scope_route") or ""),
                                                     scope_project_id=pid, priority=prio)
        except ValueError as exc:
            raise directive_error(exc) from exc
        engine.proactive_engine.enqueue(u.email, "directive_added")
        return d

    @app.patch("/api/copilot/directives/{directive_id}")
    async def toggle_copilot_directive(directive_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        u = proactive_user(ctx)
        try:
            d = engine.proactive_store.toggle_directive(u.email, directive_id, bool(body.get("active")))
        except ValueError as exc:
            raise directive_error(exc) from exc
        if d is None:
            raise HTTPException(404, "지시사항을 찾을 수 없습니다.")
        engine.proactive_store.clear_cache(u.email)  # 4.5.0: 일시정지 · 재개 시 파생 캐시 정리
        if d["active"]:
            engine.proactive_engine.enqueue(u.email, "directive_added")
        return d

    @app.delete("/api/copilot/directives/{directive_id}")
    async def delete_copilot_directive(directive_id: str, request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        if not engine.proactive_store.delete_directive(identity(ctx), directive_id):
            raise HTTPException(404, "지시사항을 찾을 수 없습니다.")
        engine.proactive_store.clear_cache(identity(ctx))  # 4.5.0: 파생 캐시도 함께 지운다
        return {"deleted": directive_id}

    @app.delete("/api/me/copilot/memory")
    async def forget_copilot_memory(request: Request, keep_directives: bool = False) -> dict[str, Any]:
        """Platform 4.5.0: 개인 기억 삭제. 본인의 화면 행동 · 제안 결과 · 학습 가중치 · 추론 캐시 · (선택) 상시 지시.
        과제 원장 · 팀 공용 자료 · 다른 사용자의 기록은 지우지 않는다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        em = identity(ctx)
        if not em:
            raise HTTPException(400, "사용자를 확인할 수 없습니다.")
        out = await asyncio.to_thread(engine.proactive_store.forget_user, em, include_directives=not keep_directives)
        out["suggestion_events"] = await asyncio.to_thread(engine.commitments.store.forget_user, em)
        out.update(await asyncio.to_thread(engine.work_profiles.forget_learning, em))
        out["memories"] = await asyncio.to_thread(lambda: engine.copilot_memory.forget(engine.ops.account_id(em, create=False)))  # 4.85.0: 가르친 기억
        out.update(await asyncio.to_thread(engine.assistant.forget_user, em))  # 4.71.0: 개인 카드 · 습관 답 · 숨김 (저장한 일정은 남긴다)
        hl = getattr(engine, "history_learning", None)
        if hl is not None:  # 4.100.0 (단위 24): 지운 행동 기록으로 만든 추천 비교도 지운다
            out["history_comparisons"] = await asyncio.to_thread(hl.store.forget_ranking, engine.ops.account_id(em, create=False))
        return {"ok": True, "deleted": out}

    @app.post("/api/copilot/seen", dependencies=[Depends(rate_limited)])
    def seen_impression(body: dict[str, Any], request: Request):
        from .copilot_learning import outcome
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403)
        outcome(engine.proactive_store, identity(ctx), str(body.get("impression_id") or ""), "seen")
        return {"ok": True}

    @app.get("/api/admin/copilot/quality", dependencies=[Depends(need("manage_users_permissions"))])
    def copilot_quality():
        from .copilot_learning import quality
        return quality(engine.proactive_store)

    @app.post("/api/me/next-actions/feedback")
    async def my_next_action_feedback(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        key = str(body.get("suggestion_key") or "").strip()
        stype = str(body.get("suggestion_type") or "general").strip()
        outcome = str(body.get("outcome") or "dismissed").strip()
        if not key:
            raise HTTPException(400, "suggestion_key가 필요합니다.")
        if outcome not in FEEDBACK_WEIGHTED and outcome not in FEEDBACK_NEUTRAL:
            raise HTTPException(400, "지원하지 않는 응답입니다.")
        em = identity(ctx)
        pid = str(body.get("project_id") or "")
        if body.get("impression_id"):
            from .copilot_learning import outcome as record_outcome
            record_outcome(engine.proactive_store, em, str(body["impression_id"]), outcome, key)
        if key.startswith("cm:") and em:
            # Platform 4.3.0: 약속 카드 응답. 권한을 다시 확인하고 같은 회차 · 같은 제안일 때만 기록한다
            cid = str(body.get("commitment_id") or "")
            if not pid or not project_filter(ctx)(pid):
                raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")
            hit = await asyncio.to_thread(engine.commitments.find, pid, cid, em, display_name=ctx.display_name or "")
            if hit is not None and key.split(":")[1] == hit[1].action_key:
                f, d = hit
                ref_until = ""
                if outcome == "morning":
                    # 4.5.0: '오전에 모아줘' = 다음 오전 데스크까지 다시 띄우지 않음 (유용성은 감점하지 않는다)
                    from .personal_timing import next_morning
                    ref_until = next_morning(datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
                await asyncio.to_thread(engine.commitments.store.record_suggestion, em, d, outcome, result_ref=ref_until)
                if outcome == "already_done" and cid.startswith("hd_"):
                    # 4.4.0: 선행 조건 '이미 했음' = 해당 의존 건 완료 (다른 건 · 취향은 바꾸지 않는다)
                    ref = engine.commitments.handoffs.ref(pid, cid)
                    await asyncio.to_thread(engine.commitments.handoffs.record_event, pid, em, "dep_done", ref=ref)
                    engine.proactive_engine.enqueue(em, "task_completed")
                elif outcome == "already_done":
                    ref = engine.commitments.commitment_ref(pid, cid)
                    await asyncio.to_thread(engine.commitments.record_user_event, pid, em, "reported", commitment=ref)
                    engine.proactive_engine.enqueue(em, "task_completed")
        if outcome not in FEEDBACK_WEIGHTED:
            # 열기 · 실패 · 취소 · 나중에 · 이미 처리 · 내 일 아님: 가중치를 바꾸지 않는다 (노출 카운터만 정리)
            if em and outcome in ("later", "morning", "already_done", "not_mine"):
                engine.proactive_store.reset_on_feedback(em, key, "dismissed")
            return {"outcome": outcome, "weights_changed": False}
        outcome = FEEDBACK_WEIGHTED[outcome]
        out = engine.work_profiles.record_feedback(
            em,
            suggestion_key=key,
            suggestion_type=stype,
            outcome=outcome,
            project_id=str(body.get("project_id") or ""),
        )
        # Platform 4.2.0: 화면 상태 → 실행 유형 Markov 전이 학습 · 무응답 카운터 리셋 (메타데이터만)
        from_state = str(body.get("from_state") or "").strip()
        if em and from_state and outcome == "executed":
            engine.proactive_store.record_transition(em, from_state, stype)
        if em:
            engine.proactive_store.reset_on_feedback(em, key, "executed" if outcome == "executed" else "dismissed")
        return {**out, "outcome": outcome, "weights_changed": True}

    # ------------------------------------------------------------ Platform 4.3.0: 고객 약속 원장 · 실행 직전 재검사
    def _commitment_visible(ctx: UserContext, pid: str) -> None:
        if not pid or not project_filter(ctx)(pid):
            raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")

    @app.get("/api/projects/{project_id}/commitments")
    async def list_project_commitments(project_id: str, request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        _commitment_visible(ctx, project_id)
        items = await asyncio.to_thread(engine.commitments.list_public, project_id, identity(ctx),
                                        display_name=ctx.display_name or "")
        return {"items": items, "mode": commitment_mode()}

    @app.post("/api/projects/{project_id}/commitments/{commitment_id}/events")
    async def add_project_commitment_event(project_id: str, commitment_id: str, body: dict[str, Any],
                                           request: Request) -> dict[str, Any]:
        """사람이 남기는 사건 (취소 · 대외 금지 · 공유 승인 · 정정 · 보고 완료 등). 원장에만 쌓고 원문은 바꾸지 않는다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        _commitment_visible(ctx, project_id)
        is_dep = commitment_id.startswith("hd_")
        ref = (engine.commitments.handoffs.ref(project_id, commitment_id) if is_dep
               else engine.commitments.commitment_ref(project_id, commitment_id))
        if ref is None:
            raise HTTPException(404, "약속 · 선행 조건을 찾을 수 없습니다.")
        payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
        clean = {k: (v if isinstance(v, (bool, int)) else str(v)[:60]) for k, v in list(payload.items())[:5]}
        try:
            if is_dep:
                await asyncio.to_thread(engine.commitments.handoffs.record_event, project_id, identity(ctx),
                                        str(body.get("event_type") or ""), ref=ref, payload=clean)
            else:
                await asyncio.to_thread(engine.commitments.record_user_event, project_id, identity(ctx),
                                        str(body.get("event_type") or ""), commitment=ref,
                                        payload={k: str(v)[:60] for k, v in clean.items()})
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        audit(request, "고객 약속 사건 기록", project_id, str(body.get("event_type") or "")[:20])
        engine.proactive_engine.nudge_all("workspace_event")
        return {"ok": True}

    @app.post("/api/copilot/commitment-actions/check")
    async def check_commitment_action(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """카드 실행 직전 재검사: 권한(403) · 회차 · 상태 버전(409). 통과해도 아무것도 보내지 않는다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        pid = str(body.get("project_id") or "")
        code, _f, d, msg = await asyncio.to_thread(
            engine.commitments.check_action, pid, str(body.get("commitment_id") or ""), identity(ctx),
            visible=bool(pid) and project_filter(ctx)(pid), action_key=str(body.get("action_key") or ""),
            state_version=str(body.get("state_version") or ""), display_name=ctx.display_name or "")
        if code != 200:
            raise HTTPException(code, msg)
        return {"ok": True, "decision": d.to_dict() if d else None}

    @app.post("/api/copilot/commitment-actions/answer")
    async def answer_commitment_action(body: dict[str, Any], request: Request) -> dict[str, Any]:
        """확인 질문(ask) 응답: 네, 완료 · 별도 메일 필요 · 나중에. 4.4.0: 유효 재고 수량 · 충전 중 동작 정책."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        pid, cid, em = str(body.get("project_id") or ""), str(body.get("commitment_id") or ""), identity(ctx)
        code, _f, d, msg = await asyncio.to_thread(
            engine.commitments.check_action, pid, cid, em, visible=bool(pid) and project_filter(ctx)(pid),
            action_key=str(body.get("action_key") or ""), state_version=str(body.get("state_version") or ""),
            display_name=ctx.display_name or "", allow_modes=("ask",))
        if code != 200 or d is None:
            raise HTTPException(code if code != 200 else 409, msg or "확인할 질문이 없습니다.")
        option = str(body.get("option") or "")
        if option not in d.options:
            raise HTTPException(400, "지원하지 않는 선택지입니다.")
        if cid.startswith("hd_"):
            try:
                result = await asyncio.to_thread(engine.commitments.handoffs.answer, pid, em, _f, d, option,
                                                 body.get("value"))
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            if result == "later":
                await asyncio.to_thread(engine.commitments.store.record_suggestion, em, d, "later")
            engine.proactive_engine.enqueue(em, "task_completed")
            return {"ok": True, "option": option}
        ref = engine.commitments.commitment_ref(pid, cid)
        if option == "나중에":
            await asyncio.to_thread(engine.commitments.store.record_suggestion, em, d, "later")
        else:
            await asyncio.to_thread(engine.commitments.record_user_event, pid, em, "coverage_answer", commitment=ref,
                                    payload={"answer": "done" if option.startswith("네") else "mail"})
        engine.proactive_engine.enqueue(em, "task_completed")
        return {"ok": True, "option": option}

    @app.get("/api/me/commitments")
    async def my_commitments(request: Request) -> dict[str, Any]:
        """내 마감 화면용: 볼 수 있는 과제의 내 약속만 (공용 LLM 0회)."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        em, visible = identity(ctx), project_filter(ctx)
        names = engine.proactive_engine._visible_projects(proactive_user(ctx))
        out: list[dict[str, Any]] = []
        for pid in names:
            if visible(pid):
                items = await asyncio.to_thread(engine.commitments.list_public, pid, em, display_name=ctx.display_name or "")
                out += [{**it, "project_name": names[pid]} for it in items if it["owner_is_me"]]
        out.sort(key=lambda it: it.get("due_at") or "9999")
        return {"items": out[:50], "mode": commitment_mode()}

    @app.get("/api/admin/work-profiles", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_list_work_profiles() -> dict[str, Any]:
        # Platform 4.87.0 (5.0 C5): 팀장 · 관리자 화면에 개인별 제안 수락 성향을 보이지 않는다. 가중치는 본인 제안 순서에만 쓴다
        profiles = [engine.work_profiles.lead_view(p) for p in engine.work_profiles.list_profiles()]
        return {"items": profiles, "profiles_dir": str(engine.work_profiles.profiles_dir)}

    @app.post("/api/admin/work-profiles/refresh", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_refresh_work_profiles(request: Request) -> dict[str, Any]:
        items = [engine.work_profiles.lead_view(p) for p in engine.work_profiles.refresh_all_profiles()]
        audit(request, "업무 성향 메모리 갱신", "", f"{len(items)}명 로컬 .md 업데이트")
        return {"ok": True, "count": len(items), "items": items}

    @app.put("/api/admin/work-profiles/{email}/notes", dependencies=[Depends(need("manage_users_permissions"))])
    async def admin_update_work_profile_notes(email: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        notes = str(body.get("lead_notes") or "")
        prof = engine.work_profiles.update_lead_notes(email, notes)
        audit(request, "팀장 업무 지침 메모 저장", "", email)
        team_change("guidance", "업무 지침 메모", engine.changes.name_of(email))
        return engine.work_profiles.lead_view(prof)

    def _require_mail() -> Any:
        if getattr(engine, "mail", None) is None:
            raise HTTPException(503, "메일 서비스가 초기화되지 않았습니다.")
        return engine.mail

    from .mail_scope import MailScopeError
    from .mail_scope_routes import install as install_mail_scope  # Platform 4.96.0: 공유 사본 메일 · 공개 범위 확인 (5.0 단위 19, ADR 098)
    mail_scope_api = install_mail_scope(app, engine, ctx_of=ctx_of, identity=identity, project_filter=project_filter, rbac=rbac,
                                        require_mail=_require_mail)

    @app.get("/api/me/mail/account")
    async def get_my_mail_account(request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        return _require_mail().get_account_public(identity(ctx))

    @app.put("/api/me/mail/account")
    async def save_my_mail_account(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        try:
            verify = bool(body.get("verify", True))
            return await asyncio.to_thread(
                _require_mail().save_account,
                identity(ctx),
                mail_email=str(body.get("mail_email") or identity(ctx)),
                password=str(body.get("password") or ""),
                imap_host=str(body.get("imap_host") or ""),
                imap_port=body.get("imap_port"),
                smtp_host=str(body.get("smtp_host") or ""),
                smtp_port=body.get("smtp_port"),
                verify=verify,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/me/mail/contacts")
    async def list_my_mail_contacts(request: Request, q: str = "", limit: int = 40) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        return {"items": _require_mail().list_contacts(identity(ctx), query=q, limit=limit)}

    @app.get("/api/me/mail/recipients")
    async def search_mail_recipients(request: Request, q: str = "", limit: int = 5) -> dict[str, Any]:
        """4.20.0: 받는 사람 · 참조 추천 (등록 팀원 + 내 주소록). 외부 주소를 골라도 과제 열람 권한은 바뀌지 않는다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        return _require_mail().search_recipients(identity(ctx), q[:80], limit)

    @app.post("/api/me/mail/contacts/sync")
    async def sync_my_mail_contacts(request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        return await asyncio.to_thread(_require_mail().sync_contacts, identity(ctx))

    @app.post("/api/me/mail/contacts/import")
    async def import_my_mail_contacts(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        raw_text = str(body.get("text") or "")
        if not raw_text.strip():
            raise HTTPException(400, "가져올 CSV 또는 vCard(.vcf) 내용이 비어 있습니다.")
        return _require_mail().import_contacts_text(identity(ctx), raw_text)

    @app.post("/api/me/mail/contacts/import-file")
    async def import_my_mail_contacts_file(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        data = await file.read()
        if not data:
            raise HTTPException(400, "비어 있는 파일입니다.")
        return _require_mail().import_contacts_bytes(identity(ctx), data)

    @app.post("/api/me/mail/contacts/add")
    async def add_my_mail_contact(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        try:
            items = _require_mail().add_contact(
                identity(ctx),
                contact_email=str(body.get("contact_email") or ""),
                display_name=str(body.get("display_name") or ""),
            )
            return {"ok": True, "items": items}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/me/mail/contacts")
    async def delete_my_mail_contact(email: str, request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        return {"deleted": _require_mail().delete_contact(identity(ctx), email)}

    @app.put("/api/me/mail/signature")
    async def save_my_mail_signature(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        try:
            return _require_mail().save_signature(identity(ctx), str(body.get("signature_text") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/me/mail/signature/extract")
    async def extract_my_mail_signature(request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        try:
            return await asyncio.to_thread(_require_mail().extract_signature_from_sent, identity(ctx))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ------------------------------------------------------------ Engine 3.4.0: PM 지정 · @멘션 협업 요청 · 과제 입력물 · 개요서 실시간 수정
    def project_name(project_id: str) -> str:
        try:
            return engine.bb.get_project(project_id).project_name or project_id
        except Exception:  # noqa: BLE001
            return project_id

    def notify_person(email: str, project_id: str, text: str, *, kind: str, payload: Optional[dict[str, Any]] = None,
                      blocks: Optional[list[dict[str, Any]]] = None, ref: str = "") -> None:
        """3.5.0: 한 사람에게만 보내는 알림 — 그 사람 화면(실시간) + Slack DM(연결돼 있으면)."""
        em = (email or "").strip().lower()
        if not em:
            return
        engine.events.broadcast({"type": "personal_notice", "owner": em, "project_id": project_id, "kind": kind,
                                 "message": text, **(payload or {})})
        # 4.40.0: Slack DM 은 개인 알림 정책(수신 설정 · 조용한 시간 · 하루 상한 · 묶음)을 거친다 (ADR 052)
        user = ops.get_user(em)
        from .deep_links import project as project_url

        collab_id = str(((payload or {}).get("collab") or {}).get("id") or "") if kind == "collab" else ""
        link = project_url(settings, project_id, collab=collab_id)  # 4.52.0: 과제 · 협조 요청 단위 링크
        engine.notices.submit(em, kind, text, slack_user_id=(user or {}).get("slack_user_id") or "",
                              project_id=project_id, link=link, blocks=blocks, ref=ref)
        spawn(flush_notices())

    engine.collab_notifier = lambda item, action, actor: notify_collab(item, action, actor)  # 4.45.0: Slack DM 버튼 처리 뒤

    async def flush_notices() -> dict[str, int]:
        """지금 보낼 때가 된 알림을 바로 보낸다. 보류된 것은 정시 발송 스케줄러가 1분마다 다시 본다."""
        return await engine.notices.flush(engine.dm_sender, render_notices)

    def notify_collab(item: dict[str, Any], action: str, actor: str) -> None:
        """협조 요청이 바뀌면 차례가 된 사람에게 알린다 (본인이 한 일은 본인에게 알리지 않는다)."""
        who = item.get("assignee_name") or "받는 사람"
        by = item.get("requester_name") or "요청자"
        due = f" · 기한 {item['due_date']}" if item.get("due_date") else ""
        # 4.20.0: 일정이 실제로 등록된 것을 확인했을 때만 등록했다고 알린다
        placed = "일정과 할 일에 올렸습니다." if item.get("schedule_state") == "synced" else \
            "합의는 저장했고 일정 반영은 대기 중입니다."
        last = (item.get("responses") or [{}])[-1]
        note = f"\n“{last.get('note', '')[:120]}”" if last.get("note") else ""
        to_assignee = {"request": f"📌 {by}님이 협조를 요청했습니다: 「{item['title']}」{due}. 수락 · 조율 · 거절을 골라 주세요.",
                       "counter": f"🔁 {by}님이 기한을 다시 제안했습니다: 「{item['title']}」{due}.",
                       "agree": f"✅ {by}님이 조율안에 동의했습니다: 「{item['title']}」{due}. {placed}",
                       "scheduled": f"📅 합의한 협업이 일정과 할 일에 등록되었습니다: 「{item['title']}」{due}.",
                       "cancel": f"↩️ {by}님이 협조 요청을 취소했습니다: 「{item['title']}」."}
        prop = last.get("proposed_due_date") or ""
        to_requester = {"accept": f"✅ {who}님이 수락했습니다: 「{item['title']}」{due}. {placed}",
                        "scheduled": f"📅 합의한 협업이 일정과 할 일에 등록되었습니다: 「{item['title']}」{due}.",
                        "propose": f"🗓 {who}님이 조율을 제안했습니다: 「{item['title']}」" + (f" · 제안 기한 {prop}" if prop else "")
                                   + ". 동의하거나 다시 제안해 주세요.",
                        "decline": f"⛔ {who}님이 협조 요청을 거절했습니다: 「{item['title']}」.",
                        "done": f"🎉 「{item['title']}」 협조가 완료되었습니다."}
        payload = {"collab": {k: item.get(k) for k in ("id", "title", "status", "status_label", "due_date", "project_name",
                                                         "requester_name", "assignee_name", "waiting_on", "turn_text",
                                                         "schedule_state")}}
        targets: list[tuple[str, str]] = []
        if action in to_assignee:
            targets.append((item["assignee_email"], to_assignee[action]))
        if action in to_requester:
            targets.append((item["requester_email"], to_requester[action]))
            pm = (engine.collab.get_pm(item["project_id"]).get("pm_email") or "").lower()
            if pm and pm != (item["requester_email"] or "").lower():
                targets.append((pm, to_requester[action]))
        if action == "comment":
            for em in (item["assignee_email"], item["requester_email"]):
                targets.append((em, f"💬 「{item['title']}」 협조 요청에 새 의견이 있습니다."))
        # 4.45.0: 이전 DM 의 처리 버튼을 거두고, 이제 차례인 사람에게 버튼이 달린 DM 을 보낸다 (ADR 056)
        if action not in ("comment", "scheduled", "request"):
            slack_actions.collab_changed(engine, item, action, (ops.get_user(actor) or {}).get("display_name", "") if actor else "")
        assignee = (item.get("assignee_email") or "").lower()
        sent: set[str] = set()
        for em, text in targets:
            em = (em or "").lower()
            if em and em != (actor or "").lower() and em not in sent:
                sent.add(em)
                role = "assignee" if em == assignee else "requester"
                notify_person(em, item["project_id"], text + note, kind="collab", payload=payload,
                              blocks=slack_actions.collab_blocks(engine, {**item, "last_action": action}, role, text + note),
                              ref=slack_actions.collab_ref(item))
        # 과제 계획 탭을 보고 있는 다른 팀원 화면도 협조 요청 목록을 다시 불러오게 (본문 없이 상태만)
        engine.events.broadcast({"type": "collab", "project_id": item["project_id"], "collab_id": item.get("id"),
                                 "status": item.get("status")})

    @app.get("/api/projects/{project_id}/pm")
    async def get_project_pm_api(project_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        return engine.collab.get_pm(project_id)

    @app.put("/api/projects/{project_id}/pm")
    async def set_project_pm_api(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        current = (engine.collab.get_pm(project_id).get("pm_email") or "").lower()
        # 3.5.0: 팀장(승인 권한) 또는 지금 PM 만 PM 을 바꾼다 (담당은 본인이 책임지고 마무리하는 사람)
        if not (ctx.can("approve_gates") or (current and current == identity(ctx))):
            raise HTTPException(403, "PM은 팀장이나 지금 PM만 바꿀 수 있습니다.")
        new_pm = str(body.get("pm_email") or "").strip().lower()
        if new_pm and not any((u.get("email") or "").lower() == new_pm and u.get("is_active") for u in ops.list_users()):
            raise HTTPException(400, "등록된 활성 팀원만 PM으로 지정할 수 있습니다.")
        pm = engine.collab.set_pm(project_id, new_pm, assigned_by=identity(ctx))
        audit(request, "과제 PM 지정", project_id, pm["pm_name"] or pm["pm_email"] or "해제")
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "과제 PM 변경"})
        if new_pm and new_pm != identity(ctx):
            notify_person(new_pm, project_id, f"📌 「{project_name(project_id)}」 과제의 PM으로 지정되었습니다. 단계 담당과 협조 요청을 정리해 주세요.",
                          kind="pm", payload={"pm_email": new_pm})
        return pm

    @app.get("/api/projects/{project_id}/collab-requests")
    async def list_project_collabs_api(project_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        return {"items": engine.collab.list_collabs(project_id=project_id)}

    @app.get("/api/me/collab-requests")
    async def list_my_collabs_api(request: Request, include_closed: bool = False) -> dict[str, Any]:
        """3.5.0: 내가 받은 요청과 내가 보낸 요청(조율 답을 기다리는 것 포함)을 함께 돌려준다."""
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        visible = project_filter(ctx)
        items = [c for c in engine.collab.list_collabs(involving_email=identity(ctx), include_closed=include_closed)
                 if visible(c["project_id"])]
        return {"items": items}

    design_store = getattr(app.state, "design_box", None)
    if design_store is not None:  # 4.21.0: 협조 요청이 가리키는 판본에 새 판본이 올라왔는지
        engine.collab.revision_lookup = lambda pid, kind, board: design_store.latest(pid, kind, board)

    def collab_target(project_id: str, token: str) -> Optional[dict[str, Any]]:
        """설계함 공유 보기 → 협조 요청의 대상(두 판본 지문 · 자리). 다른 과제의 보기나 조합 없는 보기는 받지 않는다."""
        if not token:
            return None
        v = design_store.view(token) if design_store is not None else None
        if not v or v["project_id"] != project_id or not v["pair_id"]:
            raise HTTPException(400, "이 과제의 설계함 공유 보기만 협조 요청에 붙일 수 있습니다.")
        pair = design_store.get_pair(project_id, v["pair_id"])
        if not pair:
            raise HTTPException(400, "공유 보기의 조합을 찾을 수 없습니다.")
        out: dict[str, Any] = {"kind": "design_view", "view_token": token, "pair_id": pair["id"]}
        for key, fid in (("pcb", pair["pcb_id"]), ("mech", pair["mech_id"])):
            f = design_store.get_file(project_id, fid) or {}
            out[key] = {k: f.get(k, "") for k in ("id", "board", "revision", "sha256", "original_name", "uploaded_at")}
        item_id = str((v.get("state") or {}).get("item_id") or "")
        if item_id:
            try:
                res = design_store.result(project_id, pair["id"])
            except (KeyError, ValueError):
                res = {}
            hit = next((i for i in ((res or {}).get("items") or []) if i.get("id") == item_id), None)
            out["item_id"] = item_id
            out["item_label"] = (hit or {}).get("title", "")[:80]
        return out

    @app.post("/api/projects/{project_id}/collab-requests")
    async def create_project_collab_api(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        pm = (engine.collab.get_pm(project_id).get("pm_email") or "").lower()
        if not (ctx.can("approve_gates") or ctx.can("edit_project_plans") or (pm and pm == identity(ctx))):
            raise HTTPException(403, "협조 요청은 과제 PM · 팀장 · 계획 편집 권한이 있는 팀원만 보낼 수 있습니다.")
        target = collab_target(project_id, str(body.get("view_token") or ""))
        try:
            item = engine.collab.create_collab(
                project_id=project_id,
                requester_email=identity(ctx) or "local",
                requester_name=ctx.display_name or "",
                assignee_email=str(body.get("assignee_email") or ""),
                title=str(body.get("title") or ""),
                description=str(body.get("description") or ""),
                due_date=str(body.get("due_date") or ""),
                stage_id=str(body.get("stage_id") or ""),
                request_id=str(body.get("request_id") or ""),
                target=target,
            )
        except AmbiguousAssignee as exc:  # 4.21.0: 동명이인은 사람이 고른다
            raise HTTPException(409, {"message": str(exc), "code": "ambiguous_assignee", "candidates": exc.candidates}) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if item.get("repeated"):  # 응답을 못 받아 다시 보낸 같은 요청: 새로 만들지도, 다시 알리지도 않는다
            return item
        audit(request, "협조 요청 (@멘션)", project_id, f"@{item['assignee_name']} · {item['title']}")
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": f"협조 요청: {item['title']}"})
        notify_collab(item, "request", identity(ctx))
        return item

    @app.post("/api/collab-requests/{req_id}/respond")
    async def respond_collab_api(req_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        cur = engine.collab.get_collab(req_id)
        if not cur or not project_filter(ctx)(cur["project_id"]):
            raise HTTPException(404, "협조 요청을 찾을 수 없습니다.")
        try:
            item = engine.collab.respond_collab(
                req_id,
                actor_email=identity(ctx) or "local",
                actor_name=ctx.display_name or "",
                action=str(body.get("action") or ""),
                note=str(body.get("note") or ""),
                proposed_due_date=str(body.get("proposed_due_date") or ""),
                is_lead=ctx.can("approve_gates"),
                request_id=str(body.get("request_id") or ""),
                expected_version=body.get("expected_version") if isinstance(body.get("expected_version"), int) else None,
            )
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except CollabConflict as exc:  # 4.21.0: 먼저 확정된 상태와 늦게 온 조작을 함께 돌려 화면이 전후를 보이고 다시 고르게 한다
            raise HTTPException(409, {"message": str(exc), "code": "collab_conflict", "current": exc.current,
                                      "attempted": exc.attempted}) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if item["repeated"]:  # 같은 조작을 다시 받았다: 기록도 알림도 한 번만. 밀린 일정이 이번에 등록됐으면 그것만 알린다
            if cur["schedule_state"] == "pending" and item["schedule_state"] == "synced" and item["status"] == "accepted":
                notify_collab(item, "scheduled", "")
            return item
        audit(request, "협조 요청 응답", item["project_id"], f"{item['status_label']} · {item['title']}")
        engine.events.broadcast({"type": "project", "project_id": item["project_id"], "message": f"협조 요청 {item['status_label']}"})
        notify_collab(item, item.get("last_action", ""), identity(ctx))
        return item

    @app.post("/api/collab-requests/{req_id}/schedule")
    async def retry_collab_schedule_api(req_id: str, request: Request) -> dict[str, Any]:
        """4.20.0: 합의는 됐지만 일정에 못 올린 협조 요청의 일정만 다시 등록한다."""
        ctx = ctx_of(request)
        cur = engine.collab.get_collab(req_id)
        if not ctx.active or not cur or not project_filter(ctx)(cur["project_id"]):
            raise HTTPException(404, "협조 요청을 찾을 수 없습니다.")
        try:
            item = engine.collab.retry_schedule(req_id, actor_email=identity(ctx) or "local", is_lead=ctx.can("approve_gates"))
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        if item["schedule_state"] == "pending":
            raise HTTPException(503, "일정에 아직 올리지 못했습니다. 합의한 내용은 그대로 저장되어 있습니다. 잠시 뒤 다시 눌러 주세요.")
        if item["scheduled_now"]:
            audit(request, "협조 일정 다시 등록", item["project_id"], item["title"])
            if item["status"] == "accepted":
                notify_collab(item, "scheduled", identity(ctx))
        return item

    @app.get("/api/projects/{project_id}/inputs")
    async def list_project_inputs_api(project_id: str, request: Request) -> dict[str, Any]:
        ensure_visible(request, project_id)
        from .collab_requests import INPUT_CATEGORIES
        return {"items": engine.collab.list_inputs(project_id), "categories": INPUT_CATEGORIES}

    @app.post("/api/projects/{project_id}/inputs")
    async def upload_project_input_api(
        project_id: str,
        request: Request,
        file: UploadFile = File(...),
        category: str = Form("other"),
        memo: str = Form(""),
        analyze_images: bool = Form(False),
    ) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        data = await file.read(25 * 1024 * 1024 + 1)
        try:
            item = engine.collab.add_input(
                project_id=project_id,
                original_name=file.filename or "upload.bin",
                content=data,
                category=category,
                memo=memo,
                uploaded_by=identity(ctx) or "local",
                uploaded_by_name=ctx.display_name or "",
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        from .materials import extract
        try:
            meta = await extract(engine, item, allow_vision=analyze_images and ctx.can("run_commands"))
            engine.collab.save_material(project_id, item["id"], meta)
            item["material"] = meta
            engine.ax.describe_input(project_id, item["url_path"], meta)
        except Exception:
            log.warning("입력물 분석 실패 · 원본 보존", exc_info=True)
        audit(request, "과제 입력물 업로드", project_id, f"[{item['category_label']}] {item['original_name']}")
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "과제 입력물 추가"})
        if item.get("ai_status") == "indexing":  # 3.5.0: 리서치 · 설계 에이전트가 찾을 수 있게 지식창고에 등록
            spawn(index_project_input(project_id, item))
        return item

    async def index_project_input(project_id: str, item: dict[str, Any]) -> None:
        """올린 pdf · pptx · md · txt 를 과제 지식창고(RAG)에 넣는다. MCP 가 꺼져 있으면 개요서 · 계획만 글로 읽는다."""
        path = str(item.get("stored_path") or "")
        status = "failed"
        try:
            if engine.mcp is None:
                status = "text"
            else:
                with change_log.derived(change_log.INDEXED):
                    res = await engine.mcp.ingest_document(path, "project", project_id, "general")
                status = "failed" if (isinstance(res, dict) and res.get("error")) else "indexed"
        except Exception:  # noqa: BLE001
            log.warning("과제 입력물 지식창고 등록 실패 (%s)", item.get("original_name"), exc_info=True)
        engine.collab.set_input_ai_status(item["id"], status)
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "과제 입력물 AI 읽기"})

    @app.delete("/api/projects/{project_id}/inputs/{input_id}")
    async def delete_project_input_api(project_id: str, input_id: str, request: Request) -> dict[str, Any]:
        ctx = ensure_visible(request, project_id)
        item = engine.collab.get_input(project_id, input_id)
        if not item:
            raise HTTPException(404, "입력물을 찾을 수 없습니다.")
        if not engine.collab.can_delete_input(project_id, input_id, identity(ctx), is_lead=ctx.can("approve_gates")):
            raise HTTPException(403, "올린 사람 · 과제 PM · 팀장만 지울 수 있습니다.")
        if held := engine.baselines.holds(project_id, "input", input_id):
            raise HTTPException(409, f"승인한 과제 기준({held})이 쓰는 자료라 지울 수 없습니다.")
        engine.collab.delete_input(project_id, input_id)
        audit(request, "과제 입력물 삭제", project_id, item["original_name"])
        engine.events.broadcast({"type": "project", "project_id": project_id, "message": "과제 입력물 삭제"})
        return {"deleted": input_id}

    brief_running: dict[str, str] = {}  # 3.5.0: 과제별 진행 중 개요서 수정 (job_id)

    async def run_brief_revise(project_id: str, instruction: str, *, email: str, slack_id: str, sync_plan: bool,
                               reply_to: str, job_id: str) -> dict[str, Any]:
        """개요서 수정 지시 실행: 다시 쓰기 → 바뀐 항목 답 → (계획에 영향 있으면) 계획 흐름 다시 맞추기."""
        from .llm_clients import requester_scope
        from .project_dialog import PLAN_AFFECTING, brief_changes, brief_reply, plan_affected

        before = dict(engine.ax.project_meta(project_id).get("brief") or {})
        engine.events.broadcast({"type": "brief_revise", "project_id": project_id, "state": "running"})
        try:
            with requester_scope(email, slack_id):
                res = await engine.update_brief(project_id, thread_id="web_brief", message=instruction,
                                                instruction=instruction)
        except Exception as exc:  # noqa: BLE001
            log.exception("개요서 수정 실패 (%s)", project_id)
            res = EngineResult("error", f"❌ 개요서 수정 실패: {friendly_error(str(exc))}", project_id, "web_brief")
        after = dict(engine.ax.project_meta(project_id).get("brief") or {})
        ok = res.kind != "error"
        changes = brief_changes(before, after) if ok else []
        plan_sync: dict[str, Any] = {"mode": "none", "message": ""}
        reply = brief_reply(after, changes) if ok else res.message
        dialog_add(project_id, "ai", "brief" if ok else "error", reply,
                   meta={"changes": changes, "engine_kind": res.kind}, reply_to=reply_to)
        plans = getattr(engine, "plans", None)
        if ok and sync_plan and plans is not None and plan_affected(changes) and plans.store.header(project_id):
            engine.events.broadcast({"type": "brief_revise", "project_id": project_id, "state": "plan"})
            try:
                with requester_scope(email, slack_id):
                    plan_sync = await plans.realign_with_brief(
                        project_id, email=email, changed=[c["label"] for c in changes if c["key"] in PLAN_AFFECTING])
            except Exception as exc:  # noqa: BLE001
                log.warning("개요서 변경 → 계획 재정리 실패 (%s)", project_id, exc_info=True)
                plan_sync = {"mode": "failed", "message": f"계획은 그대로 두었습니다: {friendly_error(str(exc))}"}
            if plan_sync.get("mode") in ("revised", "proposed"):
                try:
                    plans.sync_milestones(project_id, actor=email)
                except Exception:  # noqa: BLE001
                    log.warning("계획 일정 동기화 실패 (%s)", project_id, exc_info=True)
                engine.events.broadcast({"type": "plan", "project_id": project_id, "message": "개요서 변경에 맞춰 계획 갱신"})
            if plan_sync.get("message"):
                dialog_add(project_id, "ai", "plan_sync", plan_sync["message"], meta={"mode": plan_sync.get("mode")})
        engine.bgjobs.finish(job_id, ok=ok, message=(reply or "")[:300])
        engine.events.broadcast({"type": "brief_revise", "project_id": project_id, "state": "done" if ok else "failed"})
        return {"ok": ok, "kind": res.kind, "reply": reply, "brief": after, "changes": changes, "plan_sync": plan_sync,
                "has_plan": bool(plans is not None and plans.store.header(project_id))}

    @app.post("/api/projects/{project_id}/brief/revise", dependencies=[Depends(need("run_commands")), Depends(rate_limited)])
    async def revise_project_brief_live(project_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """개요서 수정 지시 (3.5.0: 백그라운드 실행 + 「과제 대화」에 답).
        내 PC 개인 AI 는 몇 분 걸릴 수 있어(Cloudflare 응답 100초 제한) 곧바로 started 를 돌려주고,
        끝나면 dialog · brief_revise · project 이벤트로 화면이 바뀐다. wait=true 면 끝까지 기다려 결과를 돌려준다."""
        ctx = ensure_visible(request, project_id)
        project_or_404(project_id)
        instruction = str(body.get("instruction") or "").strip()[:3000]
        if not instruction:
            raise HTTPException(400, "개요서 수정 지시 내용을 입력해 주세요.")
        # 4.79.0: 기다리지 않는 지시만 요청 번호로 한 번 접수한다(기다리는 호출은 응답 자체가 결과)
        wait = bool(body.get("wait"))
        delegation_gate(request, {"instruction": instruction})
        rid = "" if wait else request_numbers.pick(request.headers, body)
        held: dict[str, Any] = {}

        def begin() -> dict[str, Any]:
            if engine.is_busy(project_id) or project_id in brief_running:
                raise HTTPException(409, "이 과제는 지금 AI가 작업 중입니다. 끝나면 다시 지시해 주세요.")
            email = identity(ctx)
            name = ctx.display_name or (email.split("@")[0] if email and "@" in email else "팀원")
            engine.bb.log_event(IncomingEvent(
                event_id=f"web_brief_{int(time.time() * 1000):x}", project_id=project_id, thread_id="web_brief",
                source="web", actor=Actor(id=f"web_{email or 'local'}", name=name,
                                          role="lead" if ctx.role == "lead" else "planner"),
                message=f"[개요서 수정 지시] {instruction}"))
            user_msg = dialog_add(project_id, "user", "brief", instruction, email=email, name=name)
            job = engine.bgjobs.start(owner=email, project_id=project_id, title=f"개요서 수정: {instruction[:40]}",
                                      kind="report", thread_id="web_brief", source=_web_source(request),
                                      request_id=rid)
            brief_running[project_id] = job["job_id"]
            audit(request, "개요서 수정 지시", project_id, instruction[:80])
            async def guarded() -> dict[str, Any]:
                try:
                    return await run_brief_revise(project_id, instruction, email=email, slack_id=ctx.slack_user_id,
                                                  sync_plan=body.get("sync_plan", True) is not False,
                                                  reply_to=user_msg.get("msg_id", ""), job_id=job["job_id"])
                except Exception:
                    log.exception("개요서 수정 작업 오류 (%s)", project_id)
                    engine.bgjobs.finish(job["job_id"], ok=False, message="개요서 수정 실패")
                    engine.events.broadcast({"type": "brief_revise", "project_id": project_id, "state": "failed"})
                    raise
                finally:
                    brief_running.pop(project_id, None)

            held["run"] = guarded
            if not wait:
                spawn(guarded())
            return {"status": "started", "job_id": job["job_id"], "msg_id": user_msg.get("msg_id", "")}

        out = accept_once(request, "brief", project_id, rid, {"instruction": instruction}, begin)
        if wait and "run" in held:
            return {"status": "done", "job_id": out["job_id"], **(await held["run"]())}
        return out

    @app.get("/api/projects/{project_id}/dialog")
    async def project_dialog_api(project_id: str, request: Request, limit: int = 40) -> dict[str, Any]:
        """3.5.0: 「과제 대화」 — 이 과제에 보낸 지시와 AI 답 · 질문 · 실패를 한 줄기로. AI 가 답을 기다리면 awaiting."""
        ensure_visible(request, project_id)
        project = project_or_404(project_id)
        gate = project.pending_human_gate or {}
        awaiting = None
        if gate_question(gate):  # 4.30.0: 무엇을 적으면 되는지까지 알린다(core/gates.py)
            awaiting = {"kind": "answer", "label": "AI 질문에 답하기", "hint": gate_question(gate), "gate_kind": gate.get("kind")}
        elif gate.get("kind"):
            w = gate_words(gate["kind"])
            awaiting = {"kind": "approve", "label": w["word"], "hint": f"{w['why']}. 결과를 보고 승인하거나 보완을 요청해 주세요.",
                        "gate_kind": gate.get("kind")}
        dialog = getattr(engine, "dialog", None)
        items = dialog.list(project_id, limit) if dialog is not None else []
        if awaiting is None and items and items[-1]["role"] == "ai" and items[-1]["kind"] == "question":
            awaiting = {"kind": "answer", "label": "AI 질문에 답하기",
                        "hint": "답을 적어 보내면 AI가 그 내용으로 이어서 진행합니다."}
        return {"items": items, "awaiting": awaiting, "busy": engine.is_busy(project_id),
                "brief_running": project_id in brief_running}

    @app.get("/api/projects/{project_id}/recent-dialog")
    async def recent_project_dialog_api(project_id: str, request: Request, limit: int = 12) -> dict[str, Any]:
        """개요 탭에서 과제 지시와 AI 응답을 다른 탭으로 이동하지 않고 바로 읽고 이어 대화하기 위한 최근 내역."""
        ensure_visible(request, project_id)
        import json as _json
        evs = engine.bb.recent_events(project_id, limit=max(1, min(limit, 30)))
        items = []
        for e in evs:
            try:
                actor = _json.loads(e.get("actor_json") or "{}")
            except ValueError:
                actor = {}
            items.append({
                "event_id": e.get("event_id", ""),
                "actor_name": actor.get("name") or "시스템",
                "is_ai": not bool(actor.get("is_human", True)),
                "message": e.get("message", ""),
                "created_at": e.get("created_at", ""),
            })
        # 최근 실행 결과 요약도 함께 반환
        runs = engine.telemetry.recent_runs(project_id=project_id, limit=5) if hasattr(engine.telemetry, "recent_runs") else []
        return {"events": items, "runs": runs}

    @app.delete("/api/me/mail/account")
    async def delete_my_mail_account(request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        return {"deleted": _require_mail().delete_account(identity(ctx))}

    @app.post("/api/me/mail/test")
    async def test_my_mail_account(request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        try:
            return await asyncio.to_thread(_require_mail().test_connection, identity(ctx))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/me/mail/drafts")
    async def list_my_mail_drafts(request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        return {"items": _require_mail().list_drafts(identity(ctx))}

    @app.post("/api/me/mail/drafts/generate")
    async def generate_my_mail_draft(body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        if str(body.get("context_type") or "") == "commitment":
            return await _generate_commitment_draft(ctx, body, request)
        if str(body.get("context_type") or "") == "share_snapshot":  # 4.96.0 (단위 19): 공유 사본 → 메일 초안
            d = await asyncio.to_thread(mail_scope_api.from_share, ctx, body)
            sc = d.get("scope") or {}
            audit(request, "공유 사본 메일 초안", sc.get("project_id", ""), f"{sc.get('source', '')} · 재사용 {bool(d.get('reused'))}")
            return d
        draft = _require_mail().generate_draft(
            identity(ctx),
            context_type=str(body.get("context_type") or "general"),
            context_id=str(body.get("context_id") or ""),
            instruction=str(body.get("instruction") or ""),
            to_addrs=str(body.get("to_addrs") or ""),
            cc_addrs=str(body.get("cc_addrs") or ""),
        )
        return draft

    async def _generate_commitment_draft(ctx: UserContext, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """약속 초안: 실행 직전 재검사 후 회차당 1건만. 기존 초안이 있으면 그것을 돌려준다 (발송 없음)."""
        pid = str(body.get("project_id") or "")
        cid = str(body.get("commitment_id") or str(body.get("context_id") or "").split("#")[0])
        em = identity(ctx)
        code, f, d, msg = await asyncio.to_thread(
            engine.commitments.check_action, pid, cid, em, visible=bool(pid) and project_filter(ctx)(pid),
            action_key=str(body.get("action_key") or ""), state_version=str(body.get("state_version") or ""),
            display_name=ctx.display_name or "", allow_modes=("suggest",))
        if code != 200 or f is None or d is None:
            raise HTTPException(code if code != 200 else 409, msg)
        if d.action not in engine.proactive_engine.MAIL_ACTIONS:
            raise HTTPException(409, "메일 초안이 필요한 제안이 아닙니다.")
        if d.action == "resume_draft" and not (f.draft or {}).get("id"):
            raise HTTPException(409, "메일 임시보관함의 기존 초안을 이어서 검토해 주십시오. 새 초안은 만들지 않았습니다.")
        try:
            pname = engine.bb.get_project(pid).project_name
        except Exception:  # noqa: BLE001
            pname = "과제"
        info = {"action": d.action, "counterparty": f.counterparty, "project_name": pname,
                "open_items": list(f.open_items), "questions": list(d.preview.get("questions") or []),
                "preview": {k: d.preview.get(k) for k in ("qty", "rev", "ask") if k in d.preview},
                "item": str(getattr(f, "item", "") or "")}
        try:
            draft = await asyncio.to_thread(
                _require_mail().generate_draft, em, context_type="commitment", context_id=f"{f.id}#{f.cycle}",
                to_addrs=str(body.get("to_addrs") or ""), cc_addrs=str(body.get("cc_addrs") or ""),
                commitment=info, regenerate=bool(body.get("regenerate")))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        await asyncio.to_thread(engine.commitments.store.record_suggestion, em, d, "draft_opened",
                                result_ref=str(draft.get("id") or ""))
        audit(request, "고객 약속 메일 초안", pid, f"{d.action} · 재사용 {bool(draft.get('reused'))}")
        return {**draft, "forbid": d.forbid, "preview": d.preview}

    @app.patch("/api/me/mail/drafts/{draft_id}")
    async def update_my_mail_draft(draft_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        try:
            updated = _require_mail().update_draft(draft_id, identity(ctx), **body)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not updated:
            raise HTTPException(404, "메일 초안을 찾을 수 없습니다.")
        return updated

    @app.post("/api/me/mail/drafts/{draft_id}/save-imap")
    async def save_my_mail_draft_imap(draft_id: str, request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        try:
            res = await asyncio.to_thread(_require_mail().save_draft_to_imap, draft_id, identity(ctx))
            audit(request, "메일 임시보관함 저장", "", res["subject"][:60])
            return res
        except MailAttachmentError as exc:
            raise HTTPException(409, {"message": str(exc), "blocked": exc.blocked, "sendable": exc.sendable}) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, f"IMAP 임시보관함 저장 실패: {exc}") from exc

    @app.post("/api/me/mail/drafts/{draft_id}/send", dependencies=[Depends(rate_limited)])
    async def send_my_mail_draft(draft_id: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        expected = body.get("expected_attachments")
        if expected is not None and not isinstance(expected, list):
            raise HTTPException(400, "expected_attachments 는 목록이어야 합니다.")
        try:
            res = await asyncio.to_thread(
                _require_mail().send_draft, draft_id, identity(ctx), confirm_send=bool(body.get("confirm_send")),
                expected_attachments=[str(x) for x in expected] if expected is not None else None,
                resend_unknown=body.get("resend_unknown") is True, confirm_inactive=body.get("confirm_inactive") is True,
                scope_check=mail_scope_api.checker(ctx), scope_ack=str(body.get("scope_ack") or ""),
            )
            audit(request, "메일 발송 확인" if res.get("confirmed_from_sent") else "메일 발송", "",
                  f"{res['to_addrs'][:40]} · {res['subject'][:40]} · 첨부 {len(res['attachments'])}건")
            return res
        except MailResultUnknown as exc:  # 4.21.0: 결과를 모르면 다시 보내지 않고 사람에게 확인받는다
            raise HTTPException(409, {"message": str(exc), "code": "send_unknown", "checked_sent": exc.checked_sent}) from exc
        except MailInactiveRecipients as exc:
            raise HTTPException(409, {"message": str(exc), "code": "inactive_recipients", "addresses": exc.addresses}) from exc
        except MailScopeError as exc:  # 4.96.0 (단위 19): 공개 범위 밖 받는 사람 · 철회한 사본은 확인표와 함께 멈춘다
            raise HTTPException(409, {"message": str(exc), "code": exc.code, "check": exc.check}) from exc
        except MailAttachmentError as exc:
            # 1.21: 확인 화면 첨부 = 실제 발송 첨부가 아니면 보내지 않는다
            raise HTTPException(409, {"message": str(exc), "blocked": exc.blocked, "sendable": exc.sendable}) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # ------------------------------------------------------------ 정적 파일
    ws_root = engine.settings.workspace_dir.resolve()

    @app.get("/static/workspace/{rel_path:path}")
    async def workspace_file(rel_path: str, request: Request) -> FileResponse:
        target = (ws_root / rel_path).resolve()
        try:
            rel = target.relative_to(ws_root)  # workspace 밖(../) 접근 차단
        except ValueError as exc:
            raise HTTPException(404) from exc
        suffix = target.suffix.lower()
        if not target.is_file() or suffix not in (".png", ".jpg", ".jpeg", ".svg", ".html", ".pptx", ".xlsx", ".md", ".json",
                                                  ".pdf", ".csv"):
            raise HTTPException(404)
        # v0.6: 비공개 과제 폴더 · 팀장 전용 산출물 · 공유 패키지 원본은 권한 확인
        ctx = ctx_of(request)
        top = rel.parts[0] if rel.parts else ""
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다.")
        if tuple(p.lower() for p in rel.parts[1:3]) == ("artifacts", "ecad"):
            raise HTTPException(404)
        if len(rel.parts) >= 2 and rel.parts[1] == "mcad":
            raise HTTPException(404)  # CAD files require artifact-level visibility checks
        if top == "_vault":  # 코어 PR 2: 사내 기준 자료실 원본은 정적 경로로 절대 내주지 않는다
            raise HTTPException(404)
        if top == "_shares" and not ctx.can("create_partial_share"):
            raise HTTPException(403, "공유 패키지는 /share 링크로 여세요.")
        if top and not top.startswith("_"):
            pid = next((p["project_id"] for p in service.list_active_projects() if safe_name(p["project_id"]) == top), top)
            if not project_filter(ctx)(pid):
                raise HTTPException(403, "이 과제를 볼 권한이 없습니다.")
            if not ctx.can("view_lead_only_artifacts"):
                hidden = lead_only_ids(pid)
                for aid in hidden:
                    a = engine.bb.get_artifact(aid)
                    if a and Path(a.content_path).resolve() == target:
                        raise HTTPException(403, "팀장 전용 산출물입니다.")
        attach = suffix in (".pptx", ".xlsx", ".md", ".csv")
        headers: dict[str, str] = {}
        if suffix == ".html":
            # Engine 2.4: 대화형 시뮬레이션 웹앱은 불투명 샌드박스 오리진에서 스크립트만 허용 (동일 오리진 쿠키/API 접근 차단)
            headers["Content-Security-Policy"] = (
                "sandbox allow-scripts allow-downloads; default-src 'none'; "
                "script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:;"
            )
            headers["X-Content-Type-Options"] = "nosniff"
        elif suffix == ".svg":
            headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; img-src data:;"
            headers["X-Content-Type-Options"] = "nosniff"
        return FileResponse(target, filename=target.name if attach else None, headers=headers or None)

    @app.exception_handler(HTTPException)
    async def http_error(_: Any, exc: HTTPException) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    dist = DIST_DIR

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str) -> Any:
        if full_path.startswith(("api/", "ws/", "static/", "share/", "mcp")) or full_path == "health":
            raise HTTPException(404)
        if dist.exists():
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(dist.resolve())):
                if candidate.name in ("index.html", "manifest.json"):  # v0.91 PWA: 업데이트 후 옛 화면이 남지 않도록
                    return FileResponse(candidate, headers={"Cache-Control": "no-cache"})
                if full_path.startswith("assets/") and HASHED_ASSET.search(candidate.name):
                    # Platform 1.24.0: 이름에 내용 해시가 붙은 번들은 바뀌면 이름도 바뀐다 → 휴대폰이 다시 받지 않게 오래 보관
                    return FileResponse(candidate, headers={"Cache-Control": "public, max-age=31536000, immutable"})
                return FileResponse(candidate)
            index = dist / "index.html"
            if index.exists():
                return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return HTMLResponse("<h2>rd-ax-core API 는 실행 중입니다.</h2><p>dashboard/dist 가 없습니다. "
                            "<code>cd dashboard && npm install && npm run build</code> 후 새로고침하세요.</p>"
                            "<p><a href='/docs'>API 문서</a></p>")

    return app


async def serve_api(engine: Engine, notifier: Optional[Notifier] = None, host: Optional[str] = None,
                    port: Optional[int] = None) -> None:
    """같은 asyncio 루프에서 uvicorn 서버를 실행 (run.py --mode all / api)."""
    import uvicorn

    app = create_app(engine, notifier)
    config = uvicorn.Config(app, host=host or engine.settings.dashboard_host, port=port or engine.settings.dashboard_port,
                            log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    log.info("AX 현황 대시보드: http://%s:%d", config.host, config.port)
    await server.serve()
