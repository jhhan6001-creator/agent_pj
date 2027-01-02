"""Platform 4.80.0 · 공통 과제 현황 조회 (5.0 설계안 작업 단위 02, ADR 080).

웹 화면 · 웹 AX(코파일럿) · Slack 이 같은 과제에 대해 같은 사실을 말하도록 현황을 한 곳에서 만든다(설계안 10장 3절).
채널은 이 결과를 표현만 바꿔 쓴다. 웹이 만든 화면 문자열을 다시 해석하지 않는다.

- 볼 수 있는가: 과제 권한 규칙(can_view_rule) → 01 의 data_scope.decide(등급 project). 볼 수 없으면 None(존재 여부를 드러내지 않음).
  모든 권한을 가진 봇 계정으로 전체를 받아 답변 단계에서 숨기지 않는다. Slack 도 그 사람의 계정 · 역할로 판정한다.
- 병목: 열린 것(open · escalated)만 집계한다. 해소된 것은 「최근 해소」로 따로 센다. 웹 과제 목록의 bottleneck_count 도 같은 집계를 쓴다.
- 진행: 합의된 계획의 단계 수 · 현재 단계 · 다음 단계. 신뢰할 산식이 없으므로 퍼센트는 만들지 않는다.
- 승인과 일정: 승인 대기(사람 승인 게이트), 열린 일정(마감 가까운 순). 팀장 전용 산출물은 권한이 없으면 빼고 센다.
- 출처와 신선도: 조회 시각(as_of), 마지막 관련 변경(번호 · 시각), 읽지 못한 영역(partial). 한 영역이 실패해도 나머지는 돌려준다.
- 모델을 부르지 않는다. 해석(원인 · 다음 주 계획)은 AX 가 이 사실 목록을 근거로 한다.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from . import data_scope

log = logging.getLogger("rdax.project_status")

KST = timezone(timedelta(hours=9))
SCOPES = ("visible", "mine")
SCOPE_LABELS = {"visible": "나에게 보이는 진행 과제", "mine": "내 담당 과제"}
OPEN_BN = ("open", "escalated")
TOP_N = 3
RESOLVED_WINDOW_DAYS = 7
LIFECYCLE_LABELS = {"IDEA": "아이디어", "ACTIVE": "정식 과제", "ARCHIVED": "보관"}
GATE_LABELS = {"stage_input": "조건 입력 대기", "": "승인 대기"}


# ---------------------------------------------------------------- 볼 수 있는 과제 (웹 · Slack 공통 규칙)
def can_view_rule(ops: Any, ctx: Any) -> Callable[[str], bool]:
    """이 사람이 볼 수 있는 과제인지. 웹 과제 목록(api_server.project_filter)과 Slack 이 같은 함수를 쓴다."""
    private = ops.private_projects() if not ctx.can("view_private_projects") else set()
    mine = None if ctx.can("view_all_projects") else ops.project_ids_for_slack_user(getattr(ctx, "slack_user_id", "") or "")

    def ok(project_id: str) -> bool:
        if not project_id:
            return True
        if project_id in private:
            return False
        return mine is None or project_id in mine
    return ok


@dataclass
class Viewer:
    """조회하는 사람. ctx 는 rbac.UserContext(웹 요청 또는 Slack 사용자의 메일로 만든 것)."""
    ctx: Any
    account: str
    can_view: Callable[[str], bool]
    email: str = ""
    via: str = "web"   # web · slack · ax
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def subject(self) -> data_scope.Subject:
        return data_scope.subject_of(self.ctx, self.account)

    def can(self, key: str) -> bool:
        return bool(self.ctx.can(key))

    def allowed(self, project_id: str) -> bool:
        d = data_scope.decide(self.subject, data_scope.Resource("project", project_id=project_id), "read",
                              can_view_project=self.can_view)
        return d.allowed


def viewer_of(engine: Any, ctx: Any, *, via: str = "web", email: Optional[str] = None) -> Viewer:
    """email: 요청자 식별값(api_server.identity). 서버 PC 직접 접속은 팀장 메일로 바뀐다. 없으면 ctx.email."""
    email = (email if email is not None else (getattr(ctx, "email", "") or "")).strip().lower()
    account = ""
    if getattr(ctx, "active", False) and email:
        try:
            account = engine.ops.account_id(email)
        except Exception:  # noqa: BLE001 - 번호를 못 얻으면 익명으로 보고 거절한다
            log.warning("계정 번호 조회 실패", exc_info=True)
    return Viewer(ctx=ctx, account=account, can_view=can_view_rule(engine.ops, ctx), email=email, via=via)


def viewer_for_email(engine: Any, email: str, *, via: str = "slack") -> Viewer:
    """Slack 등 요청 객체가 없는 입구. 웹과 같은 RBAC 해석(활성 여부 · 역할 · 권한)을 쓴다."""
    from types import SimpleNamespace

    from .rbac import RBAC
    rb = RBAC(engine.settings, engine.ops)
    ctx = rb.resolve(SimpleNamespace(user_email=(email or "").strip().lower() or None, local_direct=False), None)
    return viewer_of(engine, ctx, via=via)


# ---------------------------------------------------------------- 병목 집계 (목록 · 현황 공통)
def open_bottlenecks(engine: Any) -> dict[str, list[dict[str, Any]]]:
    """과제별 열린 병목(open · escalated). 해소 · 취소는 넣지 않는다. 웹 과제 목록 건수와 현황 조회가 같이 쓴다."""
    store = getattr(engine, "bottlenecks", None)
    return store.open_by_project() if store is not None else {}


def _bn_item(b: dict[str, Any]) -> dict[str, Any]:
    return {"id": b.get("id", ""), "title": b.get("title", ""), "status": b.get("status", ""),
            "status_label": b.get("status_label", ""), "d_label": b.get("d_label", ""), "alert": b.get("alert", ""),
            "overdue": bool(b.get("overdue")), "owner_email": b.get("owner_email", ""),
            "expected_resolve_date": b.get("expected_resolve_date", "")}


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- 한 과제
class _Partial:
    def __init__(self) -> None:
        self.failed: list[str] = []

    def run(self, area: str, fn: Callable[[], Any], default: Any) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - 한 영역이 실패해도 나머지 현황은 준다
            log.warning("현황 %s 조회 실패", area, exc_info=True)
            self.failed.append(area)
            return default


def collect(engine: Any, project_id: str, viewer: Viewer, *, now: Optional[datetime] = None,
            open_map: Optional[dict[str, list[dict[str, Any]]]] = None, brief: bool = False,
            project: Any = None) -> dict[str, Any]:
    """권한 판정이 끝난 과제의 공통 사실. 외부에서는 status_for 를 쓴다. brief=True 면 목록용(일정 · 산출물 생략).
    조회만 한다: 없는 과제를 만들지 않는다(bb.get_project 는 없으면 만들므로 먼저 project_exists 로 확인)."""
    now = now or _now()
    part = _Partial()
    if project is None:
        if not engine.bb.project_exists(project_id):
            return {}
        project = part.run("project", lambda: engine.bb.get_project(project_id), None)
    meta = part.run("meta", lambda: engine.ax.project_meta(project_id), {}) or {}
    name = _name(engine, project_id, project, meta)
    out: dict[str, Any] = {
        "project_id": project_id, "project_code": meta.get("project_code", ""), "project_name": name,
        "lifecycle_stage": meta.get("lifecycle_stage") or "ACTIVE",
        "lifecycle_label": LIFECYCLE_LABELS.get(meta.get("lifecycle_stage") or "ACTIVE", ""),
        "track_type": meta.get("track_type", ""), "phase": getattr(project, "phase", "") if project else "",
        "as_of": now.astimezone(KST).isoformat(timespec="seconds"),
    }

    # 진행(합의된 계획 단계). 퍼센트는 만들지 않는다
    def progress() -> dict[str, Any]:
        plans = getattr(engine, "plans", None)
        g = plans.gps(project_id) if plans is not None else None
        if not g:
            return {"has_plan": False}
        cur, nxt = g.get("current"), g.get("next")
        return {"has_plan": True, "agreed": bool(g.get("agreed")), "plan_version": g.get("version"),
                "total": g.get("total", 0), "done": g.get("done", 0), "all_done": bool(g.get("all_done")),
                "current": _stage(cur), "next": _stage(nxt), "final_deliverable": g.get("final_deliverable", "")}
    out["progress"] = part.run("progress", progress, {"has_plan": False})

    # 병목: 열린 것만. 해소는 따로
    def bottlenecks() -> dict[str, Any]:
        rows = (open_map if open_map is not None else open_bottlenecks(engine)).get(project_id, [])
        res: dict[str, Any] = {"open": len(rows), "escalated": sum(1 for r in rows if r.get("status") == "escalated"),
                               "overdue": sum(1 for r in rows if r.get("overdue")),
                               "alert": "red" if any(r.get("alert") == "red" for r in rows) else ("amber" if rows else ""),
                               "items": [_bn_item(r) for r in rows[:TOP_N]]}
        if not brief:
            since = (now - timedelta(days=RESOLVED_WINDOW_DAYS)).isoformat()
            done = engine.bottlenecks.list(project_id=project_id, statuses=("resolved",))
            res["resolved_recent"] = sum(1 for r in done if (r.get("resolved_at") or "") >= since)
        return res
    out["bottlenecks"] = part.run("bottlenecks", bottlenecks, {"open": 0, "escalated": 0, "overdue": 0, "alert": "", "items": []})

    # 승인 대기: 사람 승인 게이트
    def approvals() -> dict[str, Any]:
        gate = (getattr(project, "pending_human_gate", None) or {}) if project is not None else {}
        waiting = bool(gate)
        return {"waiting": 1 if waiting else 0, "kind": gate.get("kind", "") if waiting else "",
                "label": GATE_LABELS.get(gate.get("kind", ""), "승인 대기") if waiting else ""}
    out["approvals"] = part.run("approvals", approvals, {"waiting": 0, "kind": "", "label": ""})

    # 마지막 관련 변경(번호 · 시각)
    def last_change() -> dict[str, Any]:
        allowed = [k for k, v in (getattr(viewer.ctx, "permissions", {}) or {}).items() if v]
        rows, _ = engine.changes.list(project_id=project_id, limit=1, allowed=allowed)
        if not rows:
            return {}
        r = rows[0]
        return {"change_id": r.get("id"), "at": r.get("at", ""), "title": r.get("title", "")}
    out["last_change"] = part.run("last_change", last_change, {})

    if not brief:
        def schedule() -> list[dict[str, Any]]:
            items = engine.ops.list_items(project_id=project_id, item_type="milestone", statuses=("open", "in_progress"), limit=20)
            return [{"id": i.get("id", ""), "title": i.get("title", ""), "due_date": i.get("due_date", ""), "status": i.get("status", "")}
                    for i in items if i.get("due_date")][:TOP_N]
        out["next_schedule"] = part.run("schedule", schedule, [])

        def baselines() -> dict[str, Any]:
            store = getattr(engine, "baselines", None)
            if store is None:
                return {"current": [], "drafts": 0}
            cur = [{"board": b["board"], "board_rev": b.get("board_rev", ""), "seq": b.get("seq"), "approved_at": b.get("approved_at", "")}
                   for b in store.currents(project_id)]
            drafts = sum(1 for b in store.list(project_id) if b.get("status") == "draft")
            return {"current": cur, "drafts": drafts}
        out["baselines"] = part.run("baselines", baselines, {"current": [], "drafts": 0})

        def results() -> dict[str, Any]:
            arts = engine.bb.list_artifacts(project_id)
            if not viewer.can("view_lead_only_artifacts"):
                hidden = {aid for aid, m in engine.ops.artifact_meta(project_id).items() if m.get("visibility") == "lead_only"}
                arts = [a for a in arts if a.artifact_id not in hidden]
            arts.sort(key=lambda a: a.created_at)
            latest = arts[-1] if arts else None
            approved = next((a for a in reversed(arts) if a.status == "approved"), None)
            return {"latest": _art(latest), "latest_approved": _art(approved)}
        out["results"] = part.run("results", results, {"latest": None, "latest_approved": None})

    out["partial"] = part.failed
    out["actions"] = _actions(engine, project_id, viewer, out)
    return out


def _name(engine: Any, project_id: str, project: Any, meta: dict[str, Any]) -> str:
    try:
        from .project_names import display_name
        m = {**meta, "brief_title": (meta.get("brief") or {}).get("title", "")}
        return display_name(project_id, getattr(project, "project_name", "") or "", m, engine.ax.names("channel"))
    except Exception:  # noqa: BLE001
        return getattr(project, "project_name", "") or project_id


def _stage(s: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not s:
        return None
    return {"seq": s.get("seq"), "title": s.get("title", ""), "status": s.get("status", ""), "due_date": s.get("due_date", ""),
            "owner_name": s.get("owner_name", ""), "discipline_label": s.get("discipline_label", "")}


def _art(a: Any) -> Optional[dict[str, Any]]:
    if a is None:
        return None
    return {"artifact_id": a.artifact_id, "type": a.artifact_type, "version": a.version, "status": a.status,
            "headline": (a.summary.headline if getattr(a, "summary", None) else "")[:120],
            "created_at": a.created_at.isoformat() if hasattr(a.created_at, "isoformat") else str(a.created_at)}


def _actions(engine: Any, project_id: str, viewer: Viewer, st: dict[str, Any]) -> list[dict[str, Any]]:
    """허용된 행동만. 쓰기(병목 해소 · 승인)는 기존 권한 경로로 연결할 단서만 준다."""
    from . import deep_links
    acts: list[dict[str, Any]] = []
    url = deep_links.project(engine.settings, project_id)
    acts.append({"kind": "open", "label": "대시보드에서 열기", "url": url})
    if st.get("approvals", {}).get("waiting") and viewer.can("approve_gates"):
        acts.append({"kind": "approve", "label": "승인 검토", "url": url})
    if st.get("bottlenecks", {}).get("open") and viewer.can("run_commands"):
        acts.append({"kind": "bottleneck", "label": "병목 보기", "url": url})
    return acts


def status_for(engine: Any, project_id: str, viewer: Viewer, *, now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """한 과제 현황. 볼 수 없거나 없는 과제는 None(둘을 구분하지 않는다)."""
    if not project_id or not viewer.allowed(project_id):
        return None
    st = collect(engine, project_id, viewer, now=now)
    return st or None


# ---------------------------------------------------------------- 과제 목록 현황
def _mine(engine: Any, viewer: Viewer) -> set[str]:
    """내 담당: 과제 담당자(PM) · 계획 단계 담당 · 병목 담당 · 참여한 Slack 스레드."""
    email = viewer.email
    out: set[str] = set()
    if not email:
        return out
    try:
        out |= {pid for pid, o in engine.ops.project_owners().items() if (o.get("owner_email") or "").lower() == email}
    except Exception:  # noqa: BLE001
        log.debug("담당 과제 조회 실패", exc_info=True)
    plans = getattr(engine, "plans", None)
    if plans is not None:
        try:
            out |= set(plans.store.projects_with_owner(email))
        except Exception:  # noqa: BLE001
            log.debug("단계 담당 조회 실패", exc_info=True)
    for pid, rows in open_bottlenecks(engine).items():
        if any((r.get("owner_email") or "").lower() == email for r in rows):
            out.add(pid)
    sid = getattr(viewer.ctx, "slack_user_id", "") or ""
    if sid:
        out |= engine.ops.project_ids_for_slack_user(sid)
    return out


def _attention(st: dict[str, Any]) -> tuple[int, int, int, str]:
    bn = st["bottlenecks"]
    return (0 if bn.get("alert") == "red" else 1, -int(bn.get("open", 0)), -int(st["approvals"].get("waiting", 0)), st["project_name"])


def status_list(engine: Any, viewer: Viewer, *, scope: str = "visible", include_test: bool = False,
                include_archived: bool = False, now: Optional[datetime] = None) -> dict[str, Any]:
    """「지금 진행 중인 과제」. 범위 · 건수 · 주의할 순서. 새 과제 맥락을 만들지 않는다(읽기 전용)."""
    if scope not in SCOPES:
        raise ValueError(f"scope 는 {', '.join(SCOPES)} 중 하나입니다.")
    now = now or _now()
    rows = engine.bb.list_project_rows(include_test=include_test)
    pids = [r["project"].project_id for r in rows]
    if scope == "mine":
        mine = _mine(engine, viewer)
        pids = [p for p in pids if p in mine]
    open_map = open_bottlenecks(engine)
    items = []
    projects = {r["project"].project_id: r["project"] for r in rows}
    for pid in pids:
        if not viewer.allowed(pid):
            continue
        st = collect(engine, pid, viewer, now=now, open_map=open_map, brief=True, project=projects[pid])
        if not st or (not include_archived and st["lifecycle_stage"] == "ARCHIVED"):
            continue
        items.append(st)
    items.sort(key=_attention)
    return {"scope": scope, "scope_label": SCOPE_LABELS[scope], "as_of": now.astimezone(KST).isoformat(timespec="seconds"),
            "count": len(items), "open_bottlenecks": sum(s["bottlenecks"]["open"] for s in items),
            "awaiting_approval": sum(s["approvals"]["waiting"] for s in items),
            "filters": {"include_test": include_test, "include_archived": include_archived}, "items": items}


# ---------------------------------------------------------------- 채널별 표현 (같은 사실, 다른 모양)
def _kst_clock(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso).astimezone(KST)
    except ValueError:
        return ""
    return f"{d.month}/{d.day} {d:%H:%M} KST"


def _head(st: dict[str, Any]) -> str:
    code = st.get("project_code") or ""
    return f"{code} · {st['project_name']}" if code else st["project_name"]


def _progress_line(st: dict[str, Any]) -> str:
    p = st.get("progress") or {}
    if not p.get("has_plan"):
        return "계획 단계 미정"
    if p.get("all_done"):
        return f"계획 {p['total']}단계 모두 완료"
    cur = p.get("current") or {}
    line = f"{cur.get('seq')}/{p.get('total')}단계 · {cur.get('title', '')}"
    if cur.get("status") == "blocked":
        line += " · 막힘"
    if not p.get("agreed"):
        line += " (계획 협의 중)"
    return line


def _escape(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slack_text(st: dict[str, Any]) -> str:
    """Slack 본인 응답용 mrkdwn. 숫자는 현황 사실을 그대로 쓴다."""
    bn, ap = st["bottlenecks"], st["approvals"]
    chg = (st.get("last_change") or {}).get("change_id")
    lines = [f"*{_escape(_head(st))}*　{_kst_clock(st['as_of'])} 기준" + (f" · 변경 #{chg}" if chg else ""),
             _escape(_progress_line(st))]
    nxt_stage = ((st.get("progress") or {}).get("next") or {})
    if nxt_stage.get("title"):
        lines.append(f"다음 단계　{nxt_stage.get('seq')}단계 · {_escape(nxt_stage['title'])}")
    lines.append(f"미해결 병목 {bn['open']}건" + (f" (팀장 개입 {bn['escalated']}건)" if bn.get("escalated") else "")
                 + ("".join(f"\n• {_escape(b['title'])} · {b['d_label']}" for b in bn["items"])))
    if bn.get("resolved_recent"):
        lines.append(f"최근 {RESOLVED_WINDOW_DAYS}일 해소 {bn['resolved_recent']}건(현재 위험에서 제외)")
    if ap.get("waiting"):
        lines.append(f"{ap['label']} {ap['waiting']}건")
    nxt = (st.get("next_schedule") or [])[:1]
    if nxt:
        lines.append(f"다음 일정　{_escape(nxt[0]['title'])} · {nxt[0]['due_date']}")
    if st.get("partial"):
        lines.append("일부 영역을 읽지 못함: " + ", ".join(st["partial"]))
    url = next((a["url"] for a in st.get("actions", []) if a["kind"] == "open" and a.get("url")), "")
    if url:
        lines.append(f"<{url}|대시보드에서 열기>")
    return "\n".join(lines)


def slack_line(st: dict[str, Any]) -> str:
    """App Home · 목록 한 줄."""
    bn = st["bottlenecks"]
    tail = f"미해결 병목 {bn['open']}건" if bn["open"] else "미해결 병목 없음"
    if st["approvals"].get("waiting"):
        tail += f" · {st['approvals']['label']}"
    return f"{_escape(_head(st))} · {_escape(_progress_line(st))} · {tail}"


def slack_list_text(res: dict[str, Any], *, limit: int = TOP_N) -> str:
    head = f"*{res['scope_label']} {res['count']}건*　{_kst_clock(res['as_of'])} 기준 · 미해결 병목 {res['open_bottlenecks']}건"
    body = [f"• {slack_line(s)}" for s in res["items"][:limit]]
    if res["count"] > limit:
        body.append(f"외 {res['count'] - limit}건은 대시보드에서 확인")
    return "\n".join([head, *body]) if body else head + "\n해당 과제가 없습니다."


def ax_facts(st: dict[str, Any]) -> dict[str, Any]:
    """AX(코파일럿) 프롬프트용 사실 묶음. 해석은 모델이 하되 숫자는 여기서 온다."""
    bn = st["bottlenecks"]
    out: dict[str, Any] = {"as_of": st["as_of"], "change_id": (st.get("last_change") or {}).get("change_id") or "",
                           "progress": _progress_line(st), "open_bottleneck_count": bn["open"],
                           "open_bottlenecks": [f"{b['title']} ({b['d_label']})"[:80] for b in bn["items"]],
                           "awaiting_approval": st["approvals"]["waiting"]}
    if bn.get("resolved_recent"):
        out["resolved_recent"] = bn["resolved_recent"]
    if st.get("next_schedule"):
        out["next_schedule"] = [f"{i['title']} {i['due_date']}"[:80] for i in st["next_schedule"]]
    if st.get("partial"):
        out["unavailable"] = st["partial"]
    return out
