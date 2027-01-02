"""Engine 3.2.0 · 출근 첫 화면 「내 업무 데스크」 (RD-AX 3.0 Phase 3).

`GET /api/me/morning-desk` 한 번으로 네 구역을 돌려준다. LLM 을 부르지 않고 DB 집계만 한다(목표 150ms 이하).
  1. focus    오늘의 집중 TASK Top 5 — 내 진행 단계 · #긴급업무 내 몫 · 지연 · 오늘 마감 · 내 병목 · (팀장) 승인 대기 게이트.
              카드마다 「완료 시 누구 · 어느 단계로 전환되는지」와 맥락별 원클릭 AI 버튼(조사 · 보고서 · 메일 · 단계 완료).
  2. commands 코파일럿 직결 명령 바의 원탭 칩.
  3. projects 내가 참여 중인 과제 GPS 카드 (최종 산출물 · 단계 진행 바 · 내 단계 표시).
  4. jobs     내 백그라운드 AI 작업함.
모든 항목은 호출자의 과제 가시성(visible)과 권한(can)을 먼저 거른다. AI 버튼은 코파일럿에 문장을 넘길 뿐이라,
실제 실행은 코파일럿 도구의 권한 검사와 확인 버튼을 그대로 거친다(메일은 초안 모달까지만).
"""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

from .gates import gate_words
from .plan_architect import DISCIPLINE_LABELS, MILESTONE_MARK, current_stage, plan_is_agreed

FOCUS_LIMIT = 5
PROJECT_LIMIT = 6

# 같은 순위 안에서는 기한이 이른 것 먼저
_RANK = {"gate": 0, "collab_ask": 1, "urgent": 1, "overdue": 2, "stage_blocked": 3, "stage": 4, "collab": 4,
         "due_today": 5, "bottleneck": 6}

COMMAND_CHIPS = [
    {"id": "today", "label": "오늘 할 일 정리", "prompt": "오늘 내가 할 일과 마감 · 병목을 우선순위대로 정리해줘"},
    {"id": "weekly", "label": "주간 보고서 초안", "prompt": "이번 주 내 과제 진행을 주간 보고서 초안으로 정리해줘"},
    {"id": "bn_mail", "label": "지연 병목 확인 메일", "prompt": "지연 중인 내 병목 상대에게 진행 확인 메일 초안을 써줘"},
    {"id": "research", "label": "최신 기술 빠른 조사", "prompt": "빠른 조사: "},
]

_REPORT_WORDS = ("보고서", "문서", "정리", "보고", "제안서", "기획서", "사양서", "명세", "발표", "PPT")
_RESEARCH_WORDS = ("조사", "검토", "분석", "선정", "비교", "탐색", "리서치", "문헌", "특허")
_MAIL_WORDS = ("협력사", "외부", "업체", "고객", "메일", "발주", "견적", "회신", "구매", "의뢰")


def _weekly_done(engine: Any, email: str) -> bool:
    """이번 주 보고를 이미 냈거나 확정됐으면 「주간 보고서 초안」 제안을 닫는다(5.0 단위 15, S07: 접수 후 제안 종료)."""
    flow = getattr(engine, "weekly_flow", None)
    if flow is None or not email:
        return False
    try:
        from .weekly_report import report_week

        return flow.person_state(email, report_week(_today())) in ("submitted", "confirmed")
    except Exception:  # noqa: BLE001
        return False


def _commands(engine: Any, email: str, can: Callable[[str], bool]) -> list[dict[str, str]]:
    chips = COMMAND_CHIPS if can("run_commands") else [c for c in COMMAND_CHIPS if c["id"] == "today"]
    return [c for c in chips if not (c["id"] == "weekly" and _weekly_done(engine, email))]


def _has(text: str, words: tuple[str, ...]) -> bool:
    t = text or ""
    return any(w in t for w in words)


def ai_actions(text: str, *, project_name: str = "", default: str = "research") -> list[dict[str, str]]:
    """카드 문맥으로 원클릭 AI 버튼을 고른다(최대 2개). prompt 는 코파일럿에 그대로 넘긴다."""
    subject = f"'{project_name}' 과제의 " if project_name else ""
    picks: list[str] = []
    if _has(text, _MAIL_WORDS):
        picks.append("mail")
    if _has(text, _REPORT_WORDS):
        picks.append("report")
    if _has(text, _RESEARCH_WORDS):
        picks.append("research")
    if not picks:
        picks.append(default)
    out = []
    for k in picks[:2]:
        if k == "mail":
            out.append({"kind": "mail", "label": "메일 초안", "prompt": f"{subject}'{text}' 관련 진행 확인 메일 초안을 써줘"})
        elif k == "report":
            out.append({"kind": "report", "label": "보고서 초안", "prompt": f"{subject}'{text}' 보고서 초안을 작성해줘"})
        else:
            out.append({"kind": "research", "label": "AI 조사", "prompt": f"빠른 조사: {subject}{text}"})
    return out


def _who(stage: dict[str, Any], names: dict[str, str]) -> str:
    name = names.get((stage.get("owner_email") or "").lower(), "") if stage.get("owner_email") else ""
    disc = DISCIPLINE_LABELS.get(stage.get("owner_discipline") or "", "")
    if name and disc:
        return f"{name}({disc})"
    return name or disc or "담당 미정"


def build_morning_desk(engine: Any, *, email: str, role: str, can: Callable[[str], bool],
                       visible: Callable[[str], bool], jobs: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    email = (email or "").strip().lower()
    is_lead = role == "lead"
    ops = engine.ops
    plans = getattr(engine, "plans", None)
    store = plans.store if plans is not None else None

    briefing = engine.daily.build_daily_briefing(email=email)
    names_by_pid: dict[str, str] = {}
    for row in engine.bb.list_project_rows(True):
        p = row["project"]
        names_by_pid[p.project_id] = p.project_name

    def pname(pid: str) -> str:
        return names_by_pid.get(pid, pid or "공통")

    people = {u["email"].lower(): (u.get("display_name") or u["email"].split("@")[0])
              for u in ops.list_users() if u.get("email")}

    focus: list[dict[str, Any]] = []
    plan_cache: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}

    def plan_of(pid: str) -> Optional[tuple[dict[str, Any], list[dict[str, Any]]]]:
        if store is None:
            return None
        if pid not in plan_cache:
            h = store.header(pid)
            if not h:
                return None
            plan_cache[pid] = (h, store.stages(h["plan_id"]))
        return plan_cache[pid]

    # ---- 1. 내 진행 · 막힘 단계 (합의된 계획)
    if store is not None and email:
        for st in store.active_stages_for(email):
            pid = st["project_id"]
            if not visible(pid):
                continue
            got = plan_of(pid)
            if not got:
                continue
            h, stages = got
            nxt = next((s for s in stages if s["seq"] > st["seq"] and s["status"] != "done"), None)
            if nxt:
                handoff = {"text": f"완료 시 → {nxt['seq']}단계 · {nxt['title']} · {_who(nxt, people)}",
                           "to_stage": nxt["title"], "to_name": _who(nxt, people), "final": False}
            else:
                handoff = {"text": f"완료 시 → 최종 산출물 완성: {h['final_deliverable'] or '최종 산출물'}",
                           "to_stage": "", "to_name": "", "final": True}
            ctx_text = " ".join([st["title"], st["stage_deliverable"], st["goal"]])
            actions = ai_actions(ctx_text, project_name=pname(pid))
            if can("edit_project_plans") and st["status"] == "active":
                actions.append({"kind": "handoff", "label": "단계 완료 · 다음 전환", "prompt": ""})
            kind = "stage_blocked" if st["status"] == "blocked" else "stage"
            focus.append({
                "id": f"stage:{st['stage_id']}", "kind": kind, "title": f"{st['seq']}단계 · {st['title']}",
                "project_id": pid, "project_name": pname(pid), "due_date": st["due_date"],
                "d_label": engine.daily._d_label(st["due_date"], _today())[0] if st["due_date"] else "기한 미정",
                "why": "막힘 — 풀 방법이 필요합니다" if kind == "stage_blocked" else
                       (f"완료 기준: {st['handoff_criteria']}" if st["handoff_criteria"] else "내 담당 TASK"),
                "handoff": handoff, "actions": actions,
                "ref": {"stage_id": st["stage_id"], "plan_version": h["version"]},
            })

    # ---- 2. #긴급업무 내 몫
    for u in briefing.get("urgent_tasks", []):
        title = u["title"]
        focus.append({"id": f"urgent:{u['task_id']}:{len(focus)}", "kind": "urgent", "title": title, "project_id": "",
                      "project_name": "#긴급업무", "due_date": u.get("due_date", ""), "d_label": u.get("d_label", "긴급"),
                      "why": "#긴급업무 내 담당", "handoff": None,
                      "actions": ai_actions(title, default="report") + [{"kind": "open", "label": "긴급업무 열기", "prompt": ""}],
                      "ref": {"task_id": u["task_id"]}})

    # ---- 3. 지연 · 오늘 마감 (계획 단계 마일스톤은 위 단계 카드와 겹치므로 뺀다)
    for key, kind in (("overdue", "overdue"), ("due_today", "due_today")):
        for it in briefing.get(key, []):
            if it.get("project_id") and not visible(it["project_id"]):
                continue
            if str(it.get("notes") or "").startswith(MILESTONE_MARK):
                continue
            focus.append({"id": f"item:{it['id']}", "kind": kind, "title": it["title"], "project_id": it["project_id"],
                          "project_name": it["project_name"], "due_date": it["due_date"], "d_label": it["d_label"],
                          "why": "기한이 지났습니다" if kind == "overdue" else "오늘 마감",
                          "handoff": None,
                          "actions": ai_actions(it["title"], project_name=it["project_name"], default="report"),
                          "ref": {"item_id": it["id"], "item_type": it["item_type"]}})

    # ---- 4. 승인 대기 게이트 (승인 권한이 있을 때만)
    if can("approve_gates"):
        for g in briefing.get("pending_gates", []):
            if not visible(g["project_id"]):
                continue
            w = gate_words(g["gate_kind"])  # 4.30.0: 무엇을 · 왜 · 그다음을 적는다(승인과 답을 가른다)
            focus.append({"id": f"gate:{g['project_id']}", "kind": "gate",
                          "title": f"{g['project_name']} · {w['what']} {w['word']}",
                          "project_id": g["project_id"], "project_name": g["project_name"], "due_date": "",
                          "d_label": w["word"], "why": w["why"],
                          "handoff": {"text": f"{w['lead']} → {w['then']}", "to_stage": "", "to_name": "",
                                      "final": False},
                          "actions": [{"kind": "open", "label": w["act"], "prompt": ""}],
                          "ref": {"gate_kind": g["gate_kind"]}})

    # ---- 4-b. 3.5.0 협조 요청: 내 차례인 요청(수락 · 조율 답) + 내가 맡기로 한 협업(진행 중)
    collab_store = getattr(engine, "collab", None)
    collab_items: list[dict[str, Any]] = []
    if collab_store is not None and email:
        try:
            collab_items = [c for c in collab_store.list_collabs(involving_email=email, include_closed=False, limit=30)
                            if visible(c["project_id"])]
        except Exception:  # noqa: BLE001
            collab_items = []
    collab_ids_in_milestones: set[str] = set()
    for c in collab_items:
        mine_assignee = (c["assignee_email"] or "").lower() == email
        mine_requester = (c["requester_email"] or "").lower() == email
        confirmed = c.get("confirmed_due") or ""  # 4.20.0: 제안 중인 기한을 확정 기한처럼 보이지 않는다
        shown = confirmed or c["due_date"]
        due_label = engine.daily._d_label(shown, _today())[0] if shown else "기한 미정"
        if c.get("linked_milestone_id") and (mine_assignee or c["waiting_on"].lower() == email):
            collab_ids_in_milestones.add(c["linked_milestone_id"])
        if (c["status"] == "pending" and mine_assignee) or (c["status"] == "discussing" and mine_requester):
            ask = "수락 · 조율 · 거절을 골라 주세요" if mine_assignee else f"{c['assignee_name']}님의 조율 제안에 답해 주세요"
            focus.append({"id": f"collab:{c['id']}", "kind": "collab_ask", "title": f"[협조 요청] {c['title']}",
                          "project_id": c["project_id"], "project_name": c["project_name"], "due_date": shown,
                          "d_label": due_label, "why": ask + (f" ({c['turn_text']})" if confirmed else ""), "handoff": None,
                          "actions": [{"kind": "open", "label": "협조 요청 보기", "prompt": ""}],
                          "ref": {"collab_id": c["id"], "waiting_on": c["waiting_on"]}})
        elif mine_assignee and (c["status"] == "accepted" or confirmed):
            # 합의한 일은 기한을 다시 조율하는 동안에도 할 일에 남는다
            why = f"{c['requester_name']}님 요청 · 수락한 협업" if c["status"] == "accepted" else c["turn_text"]
            if c.get("schedule_state") == "pending":
                why += " · 일정 반영 대기"
            focus.append({"id": f"collab:{c['id']}", "kind": "collab", "title": f"[협업] {c['title']}",
                          "project_id": c["project_id"], "project_name": c["project_name"], "due_date": shown,
                          "d_label": due_label, "why": why, "handoff": None,
                          "actions": ai_actions(c["title"], project_name=c["project_name"], default="report")
                          + [{"kind": "open", "label": "협조 요청 보기", "prompt": ""}],
                          "ref": {"collab_id": c["id"], "item_id": c.get("linked_milestone_id", "")}})
    if collab_ids_in_milestones:  # 같은 협업이 「지연 · 오늘 마감」 일정 카드로 두 번 나오지 않게
        focus = [f for f in focus if not (f["kind"] in ("overdue", "due_today")
                                           and f.get("ref", {}).get("item_id") in collab_ids_in_milestones)]

    # ---- 5. 내 담당 병목 (일정 보기 권한)
    if can("view_milestones_meetings"):
        for b in briefing.get("bottlenecks", []):
            if b.get("project_id") and not visible(b["project_id"]):
                continue
            why = ("팀장 개입이 필요합니다" if b["status"] == "escalated" else
                   "해소 예정일이 지났습니다" if b.get("alert") == "red" else "열린 병목")
            focus.append({"id": f"bn:{b['id']}", "kind": "bottleneck", "title": b["title"], "project_id": b["project_id"],
                          "project_name": b["project_name"], "due_date": b.get("expected_resolve_date", ""),
                          "d_label": f"병목 {b['d_label']}", "why": why,
                          "handoff": None,
                          "actions": [{"kind": "mail", "label": "메일 초안",
                                       "prompt": f"병목 '{b['title']}' 상대에게 진행 확인 메일 초안을 써줘"}],
                          "ref": {"bottleneck_id": b["id"], "alert": b.get("alert", "")}})

    def sort_key(c: dict[str, Any]) -> tuple[int, int, str]:
        return (_RANK.get(c["kind"], 9), 0 if c["due_date"] else 1, c["due_date"] or "9999")

    focus.sort(key=sort_key)
    total_focus = len(focus)

    # ---- 3구역: 내가 참여 중인 과제 GPS 카드
    mine: list[str] = []
    seen: set[str] = set()

    def add(pid: str) -> None:
        if pid and pid not in seen and visible(pid) and pid in names_by_pid:
            seen.add(pid)
            mine.append(pid)

    for c in focus:
        if c["kind"] in ("stage", "stage_blocked"):
            add(c["project_id"])
    if store is not None:
        for pid in sorted(store.projects_with_owner(email)):
            add(pid)
    for pid, o in ops.project_owners().items():
        if email and (o.get("owner_email") or "").lower() == email:
            add(pid)
    user = ops.get_user(email) if email else None
    if user and user.get("slack_user_id"):
        for pid in sorted(ops.project_ids_for_slack_user(user["slack_user_id"])):
            add(pid)

    projects: list[dict[str, Any]] = []
    for pid in mine[:PROJECT_LIMIT]:
        meta = engine.ax.project_meta(pid)
        card: dict[str, Any] = {"project_id": pid, "project_name": pname(pid),
                                "lifecycle_stage": meta.get("lifecycle_stage", "ACTIVE"), "has_plan": False,
                                "track_type": meta.get("track_type") or ""}  # 4.17.0: GPS 카드 트랙 3D 아이콘
        got = plan_of(pid)
        if got:
            h, stages = got
            cur = current_stage(stages)
            card.update(has_plan=True, agreed=plan_is_agreed(h), version=h["version"],
                        final_deliverable=h["final_deliverable"], deliverable_kind=h["deliverable_kind"],
                        total=len(stages), done=sum(1 for s in stages if s["status"] == "done"),
                        position=cur["seq"] if cur else len(stages),
                        current_stage_id=cur["stage_id"] if cur else "",
                        stages=[{"stage_id": s["stage_id"], "seq": s["seq"], "title": s["title"], "status": s["status"],
                                 "mine": (s["owner_email"] or "").lower() == email,
                                 "is_current": bool(cur and cur["stage_id"] == s["stage_id"])} for s in stages])
        projects.append(card)

    my_jobs = list(jobs or [])
    # 내 차례인 협조 요청 (받은 요청 수락 대기 · 보낸 요청 조율 답 대기)
    my_collabs = [c for c in collab_items
                  if (c["status"] == "pending" and (c["assignee_email"] or "").lower() == email)
                  or (c["status"] == "discussing" and (c["requester_email"] or "").lower() == email)][:10]
    from .briefing import priorities
    brief = priorities(engine, email, can, visible, names_by_pid, focus, briefing.get("upcoming", []),
                       mine, briefing.get("date") or _today().isoformat())
    return {
        "assistant_brief": brief,
        "date": briefing.get("date", ""),
        "user": briefing.get("user", {}),
        "focus": focus[:FOCUS_LIMIT],
        "focus_total": total_focus,
        "collab_requests": my_collabs,
        # 4.20.0: 내가 답할 차례는 아니지만 상대 답을 기다리는 협조 요청 (데스크에서 「상대 답변 대기」로 묶는다)
        "collab_waiting": [c for c in collab_items if c["waiting_role"] and c not in my_collabs][:10],
        "commands": _commands(engine, email, can),
        "projects": projects,
        "projects_total": len(mine),
        "jobs": my_jobs,
        "jobs_running": sum(1 for j in my_jobs if j.get("status") == "running"),
        "counts": briefing.get("counts", {}),
        "is_lead": is_lead,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def _today():
    from datetime import datetime

    from .daily_assistant import KST

    return datetime.now(KST).date()
