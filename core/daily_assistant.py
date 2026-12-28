"""Engine 2.5.0 실시간 팀원 의도 반영 & 개인별 '오늘 할 일 / 일정 비서' 엔진.

1. 자연어 의도 실시간 추출 (`extract_and_apply_intent`):
   - Slack 메시지에서 "내일까지 EPC2051 발주해야 해", "금요일에 기구팀이랑 방열 미팅 잡자",
     "다음주 수요일까지 1차 팬텀 온도 측정 완료" 같은 자연어 의도를 즉시 인식해
     `milestones_and_meetings` (담당자 `owner_email` + 마감일 `due_date`)에 자동 반영한다.
   - `mock_llm=True` 또는 LLM 미응답 시에도 한국어 날짜·액션·미팅 패턴 기반 결정적(deterministic) 추출기가 동작한다.
2. 개인별 '오늘 당신이 해야 할 일 / 일정 비서' (`build_daily_briefing`):
   - 로그인한 팀원(`email` / `slack_user_id` / `discipline`) 기준으로:
     ① 지연(Overdue) 및 오늘(D-day) 마감 마일스톤·미팅
     ② 이번 주(D-1 ~ D-7) 예정 일정
     ③ 본인이 담당하거나 관련 과제에 걸린 열린 병목·지연(`bottlenecks`)
     ④ 본인이 검토·승인해야 할 대기 게이트(`pending_human_gate`) 및 최근 리뷰 반려
   - 우선순위 점수(지연 > 오늘 마감 > 에스컬레이션/게이트 > 병목 > 이번 주 예정)로 정렬해
     대시보드 JSON(`/api/me/daily-briefing`) 및 Slack App Home / DM 용 한국어 브리핑 Markdown을 생성한다.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from .change_log import by_ai
from .ops_store import normalize_due_date

log = logging.getLogger("rdax.daily_assistant")

KST = timezone(timedelta(hours=9))

IntentKind = Literal["milestone", "meeting", "none"]


class ExtractedActionItemLLM(BaseModel):
    item_type: Literal["milestone", "meeting"] = "milestone"
    title: str = Field(description="할 일 또는 미팅 제목 (30자 이내, 구체적 동사/산출물 포함)")
    due_date_expr: str = Field(default="", description="언급된 마감일/날짜 원문 (예: '오늘', '내일', '이번주 금요일', '12/18', '2026-12-20', 'D-3')")
    owner_hint: str = Field(default="", description="담당 직군(hw/fw/me/planner) 또는 이름 힌트 (없으면 빈 값)")
    notes: str = Field(default="", description="맥락/안건 1줄")


class SlackIntentExtractionLLM(BaseModel):
    has_action: bool = False
    items: list[ExtractedActionItemLLM] = Field(default_factory=list)


INTENT_PROMPT = """\
너는 R&D 선행연구팀의 실시간 일정·업무 비서다.
팀원이 Slack에 남긴 자연어 대화에서 '구체적으로 해야 할 일(milestone)'이나 '잡아야 할 미팅(meeting)' 의도를 추출한다.
- 단순 감탄, 질문, 이미 완료된 과거 보고("어제 측정 끝냈습니다")는 has_action=false 로 둔다.
- "~까지 ~해야 해", "~발주하자", "~측정 진행", "~미팅 잡자", "내일 ~확인"처럼 앞으로 수행할 액션만 뽑는다.
- due_date_expr 에는 원문에 나온 날짜 표현('오늘', '내일', '금요일', '12/18', 'D-2' 등)을 그대로 적는다."""

_WEEKDAY_KO = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}

_ACTION_CUE = re.compile(
    r"(까지|해야\s*(?:해|함|합니다|겠)|할\s*예정|진행하|발주|측정하|검증하|준비하|수정하|작성하|공유하|"
    r"미팅|회의|리뷰\s*잡|논의하|확인\s*부탁|부탁드|체크해|마감|납기|TODO|할\s*일)",
    re.I,
)
_DONE_ONLY_CUE = re.compile(r"(완료했|끝냈|끝났|마쳤|해소했|보냈습니다|올렸습니다)\s*[.!~]*$")
_MEETING_CUE = re.compile(r"(미팅|회의|싱크|sync|리뷰\s*미팅|논의\s*시간|면담|킥오프)", re.I)
_DATE_EXPR_RE = re.compile(
    r"(\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}[-./]\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일|[dD]\s*-\s*\d{1,3}|"
    r"오늘|내일|모레|이번\s*주\s*[월화수목금토일]요일?|다음\s*주\s*[월화수목금토일]요일?|[월화수목금토일]요일|이번\s*주|다음\s*주)",
    re.I,
)


def resolve_korean_due_date(expr: str, today: Optional[date] = None) -> str:
    """한국어 자연어 날짜 표현('모레', '금요일', '다음주 수요일', '내일', '12/18', 'D-3') → 'YYYY-MM-DD'."""
    today = today or datetime.now(KST).date()
    raw = (expr or "").strip()
    if not raw:
        return ""
    norm = normalize_due_date(raw, today=today)
    if norm:
        return norm
    compact = re.sub(r"\s+", "", raw)
    if compact == "모레":
        return (today + timedelta(days=2)).isoformat()
    if compact == "다음주":
        days_ahead = (4 - today.weekday()) % 7 + 7
        return (today + timedelta(days=days_ahead)).isoformat()
    m = re.match(r"^(이번주|다음주)?([월화수목금토일])요일?$", compact)
    if m:
        prefix, wch = m.group(1) or "", m.group(2)
        target_wd = _WEEKDAY_KO[wch]
        diff = (target_wd - today.weekday()) % 7
        if prefix == "다음주":
            diff += 7 if diff > 0 else 7
        elif prefix == "" and diff == 0:
            diff = 0
        return (today + timedelta(days=diff)).isoformat()
    return ""


def heuristic_extract_intents(text: str, *, today: Optional[date] = None) -> list[ExtractedActionItemLLM]:
    """LLM 호출 없이도 자연어 문장에서 할 일/미팅과 날짜를 즉시 추출하는 규칙 기반 파서."""
    cleaned = re.sub(r"<@[A-Z0-9]+>", "", text or "").strip()
    if len(cleaned) < 5:
        return []
    if _DONE_ONLY_CUE.search(cleaned) and not re.search(r"(내일|까지|다음|예정|해야)", cleaned):
        return []
    if not _ACTION_CUE.search(cleaned):
        return []

    items: list[ExtractedActionItemLLM] = []
    # 줄 단위로 나누어 각 액션 문장을 추출
    for raw_line in cleaned.splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\[ ?\]|☐|TODO\s*[:：]|할\s*일\s*[:：])\s*", "", raw_line, flags=re.I).strip()
        if len(line) < 4 or not _ACTION_CUE.search(line):
            continue
        if _DONE_ONLY_CUE.search(line) and not re.search(r"(내일|까지|다음|예정|해야)", line):
            continue
        item_type: Literal["milestone", "meeting"] = "meeting" if _MEETING_CUE.search(line) else "milestone"
        dm = _DATE_EXPR_RE.search(line)
        due_expr = dm.group(1).strip() if dm else ""
        # 날짜 표현과 어미를 정리해 깔끔한 제목 생성
        title = line
        if dm:
            title = (title[:dm.start()] + " " + title[dm.end():]).strip()
        title = re.sub(r"^\s*(?:까지|에|으로|은|는)\s*", "", title)
        title = re.sub(r"\s*(?:해야\s*(?:해|함|합니다|겠어요|겠음)|할\s*예정입니다?|합시다|하자|잡자|부탁드립니다|부탁해|요)\s*[.!~]*$", "", title)
        title = re.sub(r"\s+", " ", title).strip(" -~,()·:")
        if len(title) < 3:
            title = re.sub(r"\s+", " ", line).strip()[:60]
        owner_hint = ""
        for disc, kw in (("hw", r"회로|HW|PCB|GaN|전원|오실로"), ("fw", r"펌웨어|FW|MCU|PWM|제어|알고리즘"),
                         ("me", r"기구|ME|방열|실리콘|목업|지그|FPCB")):
            if re.search(kw, line, re.I):
                owner_hint = disc
                break
        items.append(ExtractedActionItemLLM(
            item_type=item_type,
            title=title[:80],
            due_date_expr=due_expr,
            owner_hint=owner_hint,
            notes=line[:180],
        ))
    return items[:4]


class DailyAssistant:
    """실시간 의도 반영 + 개인별 '오늘 할 일 / 일정 비서' 엔진."""

    def __init__(self, engine: Any):
        self.engine = engine

    async def extract_and_apply_intent(
        self,
        project_id: str,
        text: str,
        *,
        slack_user_id: str = "",
        email: str = "",
        today: Optional[date] = None,
        use_llm: bool = False,
    ) -> list[dict[str, Any]]:
        """팀원 발화에서 실시간 일정/할 일 의도를 추출해 `milestones_and_meetings`에 즉시 반영한다."""
        today = today or datetime.now(KST).date()
        user_row = (
            self.engine.ops.get_user_by_slack(slack_user_id)
            if slack_user_id
            else (self.engine.ops.get_user(email) if email else None)
        )
        owner_email = (email or (user_row or {}).get("email") or "").strip().lower()
        default_disc = (user_row or {}).get("discipline", "")
        if default_disc == "lead":
            default_disc = ""

        extracted = heuristic_extract_intents(text, today=today)
        if use_llm and not extracted and not self.engine.settings.mock_llm and _ACTION_CUE.search(text or ""):
            try:
                provider = self.engine.settings.resolve_provider("openai")
                model = self.engine.settings.model_for(provider)
                out, _u = await self.engine.llm.generate_structured(
                    provider, model, INTENT_PROMPT, f"<message>\n{text[:1500]}\n</message>", SlackIntentExtractionLLM
                )
                if out.has_action and out.items:
                    extracted = out.items[:4]
            except Exception as exc:  # noqa: BLE001
                log.debug("LLM 의도 추출 실패(규칙 폴백 유지): %s", exc)

        saved: list[dict[str, Any]] = []
        for it in extracted:
            due = resolve_korean_due_date(it.due_date_expr, today=today)
            disc = it.owner_hint if it.owner_hint in ("hw", "fw", "me", "planner") else default_disc
            with by_ai():  # 사람의 말에서 자동으로 뽑아 적은 일정
                row = self.engine.ops.upsert_item(
                    item_type=it.item_type,
                    project_id=project_id,
                    title=it.title,
                    due_date=due,
                    owner_discipline=disc or None,
                    attendees=[slack_user_id] if slack_user_id else ([owner_email] if owner_email else None),
                    agenda_or_notes=it.notes,
                    source="slack_extracted",
                    actor=owner_email,
                    owner_email=owner_email or None,
                )
            saved.append(row)
        if saved:
            self.engine.events.broadcast({
                "type": "milestones",
                "project_id": project_id,
                "message": f"실시간 의도 반영: 일정/할 일 {len(saved)}건 등록",
            })
        return saved

    def _d_label(self, due_str: str, today: date) -> tuple[str, Optional[int]]:
        if not due_str:
            return "일정 미정", None
        try:
            d = date.fromisoformat(due_str[:10])
        except ValueError:
            return "일정 미정", None
        delta = (d - today).days
        if delta == 0:
            return "오늘(D-day)", 0
        if delta > 0:
            return f"D-{delta}", delta
        return f"지연 D+{-delta}", delta

    def build_daily_briefing(
        self,
        *,
        email: str = "",
        slack_user_id: str = "",
        today: Optional[date] = None,
    ) -> dict[str, Any]:
        """팀원 개인별 '오늘 당신이 해야 할 일 & 일정 비서' 구조화 데이터 + 한국어 브리핑 Markdown 생성."""
        today = today or datetime.now(KST).date()
        ops = self.engine.ops
        user = (ops.get_user(email) if email else None) or (ops.get_user_by_slack(slack_user_id) if slack_user_id else None)
        resolved_email = ((user or {}).get("email") or email or "").strip().lower()
        resolved_slack = (user or {}).get("slack_user_id") or slack_user_id or ""
        display_name = (user or {}).get("display_name") or (resolved_email.split("@")[0] if resolved_email else "팀원")
        discipline = (user or {}).get("discipline", "")
        role = (user or {}).get("role", "member")
        is_lead = role == "lead"

        hidden = ops.private_projects() if not is_lead else set()
        my_projects = ops.project_ids_for_slack_user(resolved_slack) if resolved_slack else set()
        owners = ops.project_owners()
        for pid, o in owners.items():
            if resolved_email and o.get("owner_email") == resolved_email:
                my_projects.add(pid)

        # 과제 이름 맵
        proj_names: dict[str, str] = {}
        for row in self.engine.bb.list_project_rows(True):
            p = row["project"]
            proj_names[p.project_id] = p.project_name

        def belongs_to_me(item: dict[str, Any]) -> bool:
            if item.get("project_id") in hidden:
                return False
            if resolved_email and (item.get("owner_email") or "").lower() == resolved_email:
                return True
            atts = item.get("attendees") or []
            if (resolved_email and resolved_email in atts) or (resolved_slack and resolved_slack in atts):
                return True
            if discipline and discipline != "lead" and item.get("owner_discipline") == discipline:
                if not my_projects or item.get("project_id") in my_projects:
                    return True
            if is_lead and not item.get("owner_email") and not item.get("owner_discipline"):
                return True
            return False

        overdue: list[dict[str, Any]] = []
        due_today: list[dict[str, Any]] = []
        upcoming: list[dict[str, Any]] = []
        unscheduled: list[dict[str, Any]] = []

        for it in ops.list_items(statuses=("open", "in_progress"), limit=300):
            if not belongs_to_me(it):
                continue
            d_label, delta = self._d_label(it.get("due_date", ""), today)
            entry = {
                "id": it["id"],
                "item_type": it["item_type"],
                "title": it["title"],
                "project_id": it["project_id"],
                "project_name": proj_names.get(it["project_id"], it["project_id"] or "공통"),
                "due_date": it.get("due_date", ""),
                "d_label": d_label,
                "delta_days": delta,
                "status": it["status"],
                "owner_discipline": it.get("owner_discipline", ""),
                "notes": it.get("agenda_or_notes", ""),
                "source": it.get("source", ""),
            }
            if delta is None:
                unscheduled.append(entry)
            elif delta < 0:
                overdue.append(entry)
            elif delta == 0:
                due_today.append(entry)
            elif delta <= 7:
                upcoming.append(entry)

        # 본인 담당 또는 참여 과제의 열린 병목
        bottlenecks: list[dict[str, Any]] = []
        for bn in self.engine.bottlenecks.list(statuses=("open", "escalated"), limit=200):
            if bn["project_id"] in hidden:
                continue
            mine_bn = (
                (resolved_email and (bn.get("owner_email") or "").lower() == resolved_email)
                or (bn["project_id"] in my_projects)
                or (is_lead and bn.get("status") == "escalated")
            )
            if mine_bn:
                bottlenecks.append({
                    "id": bn["id"],
                    "title": bn["title"],
                    "project_id": bn["project_id"],
                    "project_name": proj_names.get(bn["project_id"], bn["project_id"]),
                    "d_label": bn.get("d_label", "D+0"),
                    "status": bn["status"],
                    "alert": bn.get("alert", ""),
                    "expected_resolve_date": bn.get("expected_resolve_date", ""),
                })

        # 승인·판단 대기 게이트 (팀장 또는 담당자)
        pending_gates: list[dict[str, Any]] = []
        for row in self.engine.bb.list_project_rows(False):
            p = row["project"]
            if p.project_id in hidden or not p.pending_human_gate:
                continue
            if is_lead or p.project_id in my_projects:
                g = p.pending_human_gate
                pending_gates.append({
                    "project_id": p.project_id,
                    "project_name": p.project_name,
                    "gate_kind": g.get("kind", "approval"),
                })

        # 오늘의 최우선 액션 Top 5 조합 (+ Engine 2.7: #긴급업무 항목 최우선 반영)
        urgent_items: list[dict[str, Any]] = []
        urgent_store = getattr(self.engine, "urgent", None)
        if urgent_store is not None:
            for ut in urgent_store.list(include_done=False, limit=30):
                my_subs = [
                    it for it in (ut.get("items") or [])
                    if it.get("status") != "done" and (
                        (resolved_email and (it.get("assignee_email") or "").lower() == resolved_email)
                        or (resolved_slack and it.get("assignee_slack_id") == resolved_slack)
                        or (is_lead and not it.get("assignee_email") and not it.get("assignee_slack_id"))
                    )
                ]
                if my_subs:
                    for sub in my_subs:
                        urgent_items.append({
                            "task_id": ut["id"],
                            "title": f"{ut['title']} · {sub['title']}",
                            "d_label": ut.get("d_label") or "긴급",
                            "due_date": ut.get("due_date", ""),
                        })
                elif is_lead or (resolved_email and ut.get("requester_email") == resolved_email):
                    urgent_items.append({
                        "task_id": ut["id"],
                        "title": f"{ut['title']} ({ut['done_count']}/{ut['total_count']})",
                        "d_label": ut.get("d_label") or "긴급",
                        "due_date": ut.get("due_date", ""),
                    })

        priority_actions: list[dict[str, Any]] = []
        for u in urgent_items[:4]:
            priority_actions.append({"priority": "P0_URGENT", "label": f"[#긴급업무 {u['d_label']}] {u['title']}", "project": "#긴급업무", "ref_id": u["task_id"]})
        for x in overdue:
            priority_actions.append({"priority": "P0_OVERDUE", "label": f"[{x['d_label']}] {x['title']}", "project": x["project_name"], "ref_id": x["id"]})
        for x in due_today:
            priority_actions.append({"priority": "P1_TODAY", "label": f"[오늘 마감] {x['title']}", "project": x["project_name"], "ref_id": x["id"]})
        for g in pending_gates:
            priority_actions.append({"priority": "P1_GATE", "label": f"[승인/판단 대기] {g['project_name']} ({g['gate_kind']})", "project": g["project_name"], "ref_id": g["project_id"]})
        for b in bottlenecks[:3]:
            priority_actions.append({"priority": "P2_BOTTLENECK", "label": f"[병목 {b['d_label']}] {b['title']}", "project": b["project_name"], "ref_id": b["id"]})
        for x in upcoming[:3]:
            priority_actions.append({"priority": "P3_UPCOMING", "label": f"[{x['d_label']}] {x['title']}", "project": x["project_name"], "ref_id": x["id"]})

        # 한국어 브리핑 Markdown
        lines = [
            f"### 📅 {today.isoformat()} · {display_name}님의 오늘 할 일 & 일정 비서",
            f"- 지연 **{len(overdue)}건** · 오늘 마감 **{len(due_today)}건** · 이번 주 예정 **{len(upcoming)}건** · 열린 병목 **{len(bottlenecks)}건** · 승인 대기 **{len(pending_gates)}건**",
        ]
        if priority_actions:
            lines.append("\n**🔥 오늘 최우선 처리 항목**")
            for idx, act in enumerate(priority_actions[:6], 1):
                lines.append(f"{idx}. {act['label']} _({act['project']})_")
        else:
            lines.append("\n✅ 오늘 급하게 처리할 마감 일정이나 열린 병목이 없습니다.")

        return {
            "date": today.isoformat(),
            "user": {"email": resolved_email, "name": display_name, "discipline": discipline, "role": role},
            "counts": {
                "urgent_tasks": len(urgent_items),
                "overdue": len(overdue),
                "due_today": len(due_today),
                "upcoming_7d": len(upcoming),
                "unscheduled": len(unscheduled),
                "bottlenecks": len(bottlenecks),
                "pending_gates": len(pending_gates),
            },
            "urgent_tasks": urgent_items,
            "priority_actions": priority_actions[:8],
            "overdue": overdue,
            "due_today": due_today,
            "upcoming": upcoming,
            "unscheduled": unscheduled[:10],
            "bottlenecks": bottlenecks,
            "pending_gates": pending_gates,
            "briefing_markdown": "\n".join(lines),
        }
