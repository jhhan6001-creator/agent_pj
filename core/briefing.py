"""Daily, read-only preparation of the user's decision queue and stand-up draft."""
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256

from .daily_assistant import KST
from .gates import gate_words
from .next_actions import day_word
from .plan_architect import MILESTONE_MARK

_STATE = {"stage_blocked": "막힘", "collab_ask": "협조 요청", "collab": "맡은 협업"}
_SAID = {"기한이 지났습니다", "오늘 마감", "내 담당 TASK", "#긴급업무 내 담당", "열린 병목"}  # 곁에 적은 날과 이름이 이미 말한 까닭


def draft_line(card, day="", why=""):
    """업무 초안 한 줄: 「- [과제] 할 일 (2일 지남): 까닭」. 그대로 옮겨 적을 글이라 과제 이름은 한 번만, 날은 화면과 같은 말로 적는다."""
    name = card["project_name"] or ("긴급업무" if card["kind"] == "urgent" else "공통")
    title = re.sub(r"^\[(협조 요청|협업)\]\s*", "", card["title"]).removeprefix(name + " · ")
    side = ", ".join(t for t in (_STATE.get(card["kind"], ""), day_word(day)) if t)
    why = "" if why in _SAID else re.sub(r"^막힘 — ", "", why)
    return f"- [{name}] {title}" + (f" ({side})" if side else "") + (f": {why}" if why else "")


def priorities(engine, email, can, visible, names, focus, upcoming, mine, today):
    day = date.fromisoformat(today)
    store = engine.work_profiles
    weights, hidden, recent = store.briefing_preferences(email, today)
    cards = []
    projects = set(mine)

    def add(kind, pid, title, reason, level, ref, tab="brief", highlight="", due="", alert="", gate="", say=("", "")):
        if pid and (not visible(pid) or pid not in names):
            return
        key = "desk:" + today + ":" + sha256(f"{pid}|{kind}|{ref}|{due}|{title}".encode()).hexdigest()[:24]
        if key in hidden:
            return
        score = (level, kind not in ("gate", "stage_blocked"), due or "9999", -weights.get("desk_" + kind, 1), pid not in recent, title)
        card = dict(key=key, kind=kind, project_id=pid, project_name=names.get(pid, ""), title=title, reason=reason,
                    tab=tab, highlight=highlight, level=level, alert=alert, gate_kind=gate)
        cards.append((score, card, draft_line(card, *say)))

    for c in focus:
        pid, k, due = c["project_id"], c["kind"], c["due_date"]
        if pid:
            projects.add(pid)
        level = 0 if k in ("gate", "urgent", "stage_blocked", "overdue") or (due and due < today) else 1
        if level and k not in ("collab_ask", "bottleneck") and due != today:
            level = 2 if due and due <= (day + timedelta(days=2)).isoformat() else 3
        ref = c["ref"]
        anchor = ("collab-" + ref["collab_id"] if ref.get("collab_id") else
                  "plan-stage-" + ref["stage_id"] if ref.get("stage_id") else "")
        reason = c["why"]
        if due:
            reason = c["d_label"] + " · " + reason
        add(k, pid, c["title"], reason, level, ref.get("task_id") or c["id"],
            "plan" if anchor else gate_words(ref.get("gate_kind", ""))["tab"] if k == "gate" else "brief", anchor, due,
            ref.get("alert", ""), ref.get("gate_kind", ""),
            (c["d_label"] if due or k == "bottleneck" else "", c["why"]))

    if can("view_milestones_meetings"):
        linked = {c["ref"].get("item_id") for c in focus}
        for item in upcoming:
            if item["id"] in linked or item["delta_days"] > 2 or (item.get("notes") or "").startswith(MILESTONE_MARK):
                continue
            add("upcoming", item["project_id"], item["title"],
                item["d_label"] + " · 마감 전 준비 상황을 확인하세요", 2, item["id"], due=item["due_date"],
                say=(item["d_label"], "마감 전 준비 상황을 확인하세요"))

    if can("approve_gates") and getattr(engine, "plans", None):
        covered = {c["ref"].get("stage_id") for c in focus}
        for row in engine.plans.store.team_risks((day + timedelta(days=2)).isoformat()):
            if row["stage_id"] in covered or row["project_id"] not in names or not visible(row["project_id"]):
                continue
            due = row["due_date"]
            blocked = row["status"] == "blocked"
            why = "팀 지원 필요 · 단계 막힘" if blocked else f"{due} 마감 · 다음 단계 일정 확인"
            add("risk", row["project_id"], row["title"], why, 0 if blocked or due <= today else 2,
                row["stage_id"], "plan", "plan-stage-" + row["stage_id"], due,
                say=(engine.daily._d_label(due, day)[0], "막힌 단계라 팀 지원이 필요합니다" if blocked else "다음 단계 일정을 확인하세요"))

    if can("view_artifacts"):
        since = datetime.combine(day - timedelta(days=14), datetime.min.time(), KST).isoformat()
        seen = set()
        for row in engine.ax.corrected_citations(since):
            pid, aid = row["project_id"], row["artifact_id"]
            if pid not in names or not visible(pid) or (pid not in projects and not can("approve_gates")):
                continue
            if aid in seen or not can("view_lead_only_artifacts") and engine.ops.artifact_meta(pid).get(aid, {}).get("visibility") == "lead_only":
                continue
            art = engine.bb.get_artifact(aid)
            if not art or art.project_id != pid:
                continue
            seen.add(aid)
            title = art.summary.headline if art.summary else aid
            fixed = f"{row['original_name']} 정정 · {row['prev_quant'] or '이전 값'} → {row['new_quant'] or '새 값'}"
            add("revision", pid, "문서 갱신 검토 · " + title, fixed, 1, aid + row["id"], "files", "artifact-" + aid,
                say=("", fixed))

    cards.sort(key=lambda x: x[0])
    ordered = [card for _, card, _ in cards]
    selected = ordered[:3]
    lines = [f"{today} 업무 브리핑", *(line for _, _, line in cards[:8])]
    if not selected:
        lines.append("현재 표시할 우선 업무가 없습니다.")
    since = datetime.combine(day - timedelta(days=6), datetime.min.time(), KST)
    activity = engine.ops.list_activity(since=since.astimezone(timezone.utc).isoformat(), limit=500, actor_email=email,
                                        project_ids={p for p in names if visible(p)})
    weekly = [f"{since.date()} ~ {today} · 내 업무 기록"]
    included = set()
    for row in activity:
        pid = row["project_id"]
        if not email or (row.get("actor_email") or "").lower() != email or pid not in names or not visible(pid):
            continue
        summary = " ".join((row.get("summary") or "").split())[:120]
        if not summary or (pid, summary) in included:
            continue
        included.add((pid, summary))
        weekly.append(f"- [{names[pid]}] {summary}")
        if len(included) == 10:
            break
    if not included:
        weekly.append("최근 7일간 표시할 과제 활동이 없습니다.")
    weekly.extend(["", "다음 업무", *lines[1:4]])
    return {"items": selected, "total": len(ordered), "draft": "\n".join(lines), "weekly": "\n".join(weekly)}
