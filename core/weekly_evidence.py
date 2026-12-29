"""Engine 4.13.0 · 주간보고 근거 묶음 (계획안 「코파일럿 엔진 1차 · 주간보고」 4절 ① 근거 수집).

AX 가 시각 · 권한 · 근거를 정하고, LLM 은 이 묶음만 보고 실적 · 계획 · 질문을 쓴다. 화면용 브리핑(최근 7일 10건)과
따로, 보고 기간의 근거를 직접 조회한다.

기간 (보고 식별자 = 그 주 금요일)
  이번 주 실적   그 주 월요일 00:00 KST ~ 지금
  추가 실적      지난 보고 접수 시각 ~ 이번 주 월요일. 지난주 일찍 낸 뒤 금요일에 한 일은 여기로 나눈다.
  다음 주 계획   다음 월요일 ~ 일요일에 기한이 있는 일. 기한이 지난 미완료 일은 이월 후보.
  최초 도입      지난 보고가 없으면 월요일 00:00 부터.

근거 (첫 판은 AX 안의 구조화된 기록만)
  activity   본인 활동 기록: 산출물 올림 · 승인 · 마일스톤 · 긴급업무 · 결정 (대화 · 멘션은 뺀다)
  stage      본인이 담당인 계획 단계의 상태 변경 · 기한
  schedule   연결 과제의 회의 · 마일스톤 기한 (팀 일정. 회의는 실적 근거가 되지 못한다)
  baseline   지난 보고의 「다음 주 계획」 = 이번 주 기준선

메일 · Slack 대화 · 회의록 본문 · 로컬 파일은 넣지 않는다. 본인 이름으로 남은 기록만 본인 근거로 쓰고(담당자 격리),
권한이 없는 과제는 건너뛴다. 지난 제출에 이미 넣은 근거 ID 는 다시 넣지 않는다.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Iterable, Optional

from .work_calendar import KST

MAX_EVIDENCE = 24          # 과제당. 넘치면 잘린 수를 남기고 자동 제출을 막는다
MAX_TEXT = 200
ACTIVITY_KIND = {          # team_activity_logs.action_type → 근거 종류
    "file_upload": "artifact", "approve": "approval", "milestone": "milestone",
    "urgent_task": "task", "override": "decision", "command": "work",
}
DONE_KINDS = {"artifact", "approval", "milestone", "task", "decision", "stage_done"}  # 「완료」 실적을 받칠 수 있는 근거
CONVERSATION = {"message", "mention"}


@dataclass
class Evidence:
    id: str
    source: str           # activity · stage · schedule · baseline
    kind: str
    section: str          # this_week · after_last_report · next_week · carry_over · baseline
    text: str
    project_id: str = ""
    ref: str = ""
    occurred_at: str = ""
    due_date: str = ""
    scope: str = "mine"   # mine · team (공동 과제의 팀 일정)
    can_back_done: bool = False

    def public(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ItemBundle:
    item_id: str
    title: str
    projects: list[dict[str, str]] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    truncated: int = 0
    hidden: int = 0         # 권한이 없어 뺀 과제 수
    notes: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {"item_id": self.item_id, "title": self.title, "projects": self.projects,
                "evidence": [e.public() for e in self.evidence], "truncated": self.truncated, "hidden": self.hidden,
                "notes": self.notes}


def evidence_id(source: str, ref: str, stamp: str) -> str:
    return "E" + hashlib.sha1(f"{source}|{ref}|{stamp}".encode()).hexdigest()[:7].upper()


def _clean(text: str) -> str:
    return " ".join((text or "").split())[:MAX_TEXT]


def _kst_start(d: date) -> datetime:
    return datetime.combine(d, time.min, KST)


def period(store: Any, email: str, week: date, now: datetime) -> dict[str, Any]:
    """보고 기간. 시각은 UTC ISO(활동 기록과 같은 형식), 날짜는 KST."""
    monday = week - timedelta(days=4)
    start = _kst_start(monday).astimezone(timezone.utc)
    last = store.last_submission(email, week)
    base = None
    if last and last.get("at"):
        try:
            base = datetime.fromisoformat(last["at"])
        except ValueError:
            base = None
    end = now.astimezone(timezone.utc)
    next_mon = monday + timedelta(days=7)
    return {"week": week.isoformat(), "monday": monday.isoformat(), "start": start.isoformat(),
            "after_last": base.isoformat() if base and base < start else "", "end": end.isoformat(),
            "next_start": next_mon.isoformat(), "next_end": (next_mon + timedelta(days=6)).isoformat(),
            "first": last is None, "last_week": (last or {}).get("week", "")}


def activity_rows(ops: Any, email: str, since: str, *, until: str = "", project_ids: Optional[set[str]] = None,
                  limit: int = 500, skip_conversation: bool = False) -> list[dict[str, Any]]:
    """본인 활동 기록(최신 순). 브리핑 「내 업무 기록」과 주간보고 근거가 같이 쓴다. 다른 사람 기록 · 빈 요약은 뺀다."""
    em = (email or "").strip().lower()
    if not em:
        return []
    rows = ops.list_activity(since=since, limit=limit, actor_email=em, project_ids=project_ids)
    out = []
    for row in rows:
        if (row.get("actor_email") or "").lower() != em or not _clean(row.get("summary") or ""):
            continue
        if until and (row.get("created_at") or "") > until:
            continue
        if project_ids is not None and row.get("project_id") not in project_ids:
            continue
        if skip_conversation and row.get("action_type") in CONVERSATION:
            continue
        out.append(row)
    return out


def _visible(engine: Any, user: Optional[dict[str, Any]], pid: str) -> bool:
    from .slack_actions import visible

    try:
        return bool(user) and visible(engine, user, pid)
    except Exception:  # noqa: BLE001
        return False


def _project_name(engine: Any, pid: str) -> str:
    from .slack_actions import project_name

    return project_name(engine, pid)


def collect(engine: Any, email: str, week: date, now: datetime) -> dict[str, Any]:
    """이 사람이 맡은 보고 과제마다 근거 묶음. 결과는 서버에만 두고, 모델에는 이 묶음만 보낸다."""
    store = engine.weekly
    em = (email or "").strip().lower()
    per = period(store, em, week, now)
    user = engine.ops.get_user(em)
    names = {em, ((user or {}).get("display_name") or "").strip()} - {""}
    used = store.submitted_evidence(em, week)
    plans = getattr(getattr(engine, "plans", None), "store", None)
    since = per["after_last"] or per["start"]
    items = []
    for item in store.items_for(em):
        bundle = ItemBundle(item["id"], item["title"])
        pids = []
        for pid in store.projects_of(item["id"]):
            if _visible(engine, user, pid):
                pids.append(pid)
                bundle.projects.append({"id": pid, "name": _project_name(engine, pid)})
            else:
                bundle.hidden += 1
        evs: list[Evidence] = []
        prev = store.last_plan(item["id"], em, week)
        if prev:
            evs.append(Evidence(evidence_id("baseline", item["id"], per["last_week"]), "baseline", "prev_plan",
                                "baseline", prev[:1000], ref=item["id"], occurred_at=per["last_week"]))
        if not pids:
            bundle.notes.append("연결된 AX 과제가 없어 지난 계획만 근거로 씁니다." if not bundle.hidden
                                else "연결된 과제를 볼 권한이 없습니다.")
        pset = set(pids)
        seen: set[tuple[str, str]] = set()
        for row in activity_rows(engine.ops, em, since, until=per["end"], project_ids=pset, skip_conversation=True):
            kind = ACTIVITY_KIND.get(row.get("action_type") or "")
            summary = _clean(row.get("summary") or "")
            key = (row.get("project_id") or "", summary)
            if not kind or key in seen:  # 같은 요약의 반복 저장은 최신 하나만
                continue
            seen.add(key)
            at = row.get("created_at") or ""
            section = "after_last_report" if per["after_last"] and at < per["start"] else "this_week"
            evs.append(Evidence(evidence_id("activity", str(row.get("id") or ""), at), "activity", kind, section, summary,
                                project_id=row.get("project_id") or "", ref=str(row.get("id") or ""), occurred_at=at,
                                can_back_done=kind in DONE_KINDS))
        if plans is not None and pset:
            for st in plans.stages_owned(em, pset):
                at, due, status = st.get("updated_at") or "", st.get("due_date") or "", st.get("status") or ""
                title = _clean(st["title"] + (f" → {st['stage_deliverable']}" if st.get("stage_deliverable") else ""))
                if status == "done" and since <= at <= per["end"]:
                    section = "after_last_report" if per["after_last"] and at < per["start"] else "this_week"
                    evs.append(Evidence(evidence_id("stage", st["stage_id"], "done"), "stage", "stage_done", section,
                                        "단계 완료: " + title, st["project_id"], st["stage_id"], at, due,
                                        can_back_done=True))
                elif status in ("active", "blocked") and since <= at <= per["end"]:
                    kind = "stage_blocked" if status == "blocked" else "stage_progress"
                    evs.append(Evidence(evidence_id("stage", st["stage_id"], status + at[:10]), "stage", kind, "this_week",
                                        ("막힌 단계: " if status == "blocked" else "진행 단계: ") + title,
                                        st["project_id"], st["stage_id"], at, due))
                if status != "done" and due:
                    if per["next_start"] <= due <= per["next_end"]:
                        evs.append(Evidence(evidence_id("stage", st["stage_id"], "due" + due), "stage", "due", "next_week",
                                            f"{due} 기한 단계: " + title, st["project_id"], st["stage_id"], due_date=due))
                    elif due < per["next_start"] and due >= per["monday"]:
                        evs.append(Evidence(evidence_id("stage", st["stage_id"], "carry" + due), "stage", "due",
                                            "carry_over", f"{due} 기한 미완료: " + title, st["project_id"], st["stage_id"],
                                            due_date=due))
        for pid in pids:
            for it in engine.ops.list_items(project_id=pid, statuses=("open", "in_progress"), limit=100):
                due = it.get("due_date") or ""
                if not due:
                    continue
                attendees = {str(a).strip().lower() for a in it.get("attendees") or []} | \
                            {str(a).strip() for a in it.get("attendees") or []}
                scope = "mine" if names & attendees else "team"
                kind = "meeting" if it.get("item_type") == "meeting" else "milestone_due"
                if per["next_start"] <= due[:10] <= per["next_end"]:
                    section = "next_week"
                elif per["monday"] <= due[:10] < per["next_start"] and kind == "meeting":
                    section = "this_week"   # 이번 주 회의는 참석 사실일 뿐 실적이 아니다
                else:
                    continue
                evs.append(Evidence(evidence_id("schedule", it["id"], due), "schedule", kind, section,
                                    _clean(f"{due[:10]} {it['title']}"), pid, it["id"], due_date=due[:10], scope=scope))
        evs = [e for e in evs if e.source == "baseline" or e.id not in used]
        order = {"baseline": 0, "this_week": 1, "after_last_report": 2, "carry_over": 3, "next_week": 4}
        evs.sort(key=lambda e: (order.get(e.section, 9), not e.can_back_done, e.occurred_at or e.due_date))
        if len(evs) > MAX_EVIDENCE:
            bundle.truncated = len(evs) - MAX_EVIDENCE
            bundle.notes.append(f"근거 {len(evs)}건 중 {MAX_EVIDENCE}건만 넣었습니다.")
            evs = evs[:MAX_EVIDENCE]
        if not [e for e in evs if e.source != "baseline"]:
            bundle.notes.append("이번 기간 기록 부족 (업무가 없었다는 뜻은 아님)")
        bundle.evidence = evs
        items.append(bundle)
    out = {"week": week.isoformat(), "email": em, "period": per, "items": [b.public() for b in items]}
    out["hash"] = bundle_hash(out)
    return out


def bundle_hash(bundle: dict[str, Any], *extra: Any) -> str:
    """근거 ID · 기간 · 양식 판본 · 설정이 같으면 같은 값 → 초안을 다시 쓰지 않는다."""
    key = {"week": bundle.get("week"), "items": [(i["item_id"], sorted(e["id"] for e in i["evidence"]), i["truncated"])
                                                for i in bundle.get("items", [])], "extra": list(extra)}
    return hashlib.sha256(json.dumps(key, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:24]


def evidence_index(bundle: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """과제 id → 근거 id → 근거. 검증과 제출 기록이 쓴다."""
    return {i["item_id"]: {e["id"]: e for e in i["evidence"]} for i in bundle.get("items", [])}


def new_since(bundle: dict[str, Any], old_ids: Iterable[str]) -> dict[str, list[dict[str, Any]]]:
    """제출 · 초안 뒤에 새로 생긴 근거만 (본인에게 차이만 보여 줄 때)."""
    old = set(old_ids)
    return {i["item_id"]: [e for e in i["evidence"] if e["id"] not in old and e["source"] != "baseline"]
            for i in bundle.get("items", [])}
