"""Platform 4.41.0 · 09:00 아침 브리핑 (ADR 053).

팀원이 AX 에 들어오지 않아도 하루 할 일을 알게 한다.
  - 전용 채널: 오늘 연구소 일정(시트 미팅 · 행사 + AX 미팅), 부재(연차 · 반차 · 출장), 이번 주 마감
               (AX 마일스톤 + 선행연구팀 일정표), 월요일에는 최근 7일 회의 결정 사항.
  - 개인 DM:   내 시트 일정, 기한이 지났거나 오늘 마감인 내 AX 일정(완료 · 기한 미루기), 내 승인 대기.
               연차 · 출장인 날과 볼 것이 없는 날은 보내지 않는다. 개인 알림 정책(kind=briefing)을 거친다.
비공개 과제는 채널에 올리지 않고, DM 에서도 그 과제를 볼 수 있는 사람에게만 나온다(daily_assistant 의 판정을 따른다).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any, Optional

from . import deep_links
from .scheduler import is_workday
from .slack_blocks import escape, link_button
from .work_calendar import KST

log = logging.getLogger("rdax.briefing")

DAYS = "월화수목금토일"
ITEM_MENU = "ax_brief_item"     # 개인 DM 일정 줄의 「완료 처리 · 기한 미루기」 메뉴
LATER_VIEW = "ax_brief_later"   # 기한 미루기 창
MAX_ROWS = 8
MAX_ITEM_MENUS = 5


def day_label(d: date) -> str:
    return f"{d.month}월 {d.day}일({DAYS[d.weekday()]})"


def short_day(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{d.month}/{d.day}({DAYS[d.weekday()]})"


def week_end(d: date) -> date:
    return d + timedelta(days=4 - d.weekday()) if d.weekday() <= 4 else d


def section(text: str, *, block_id: str = "", accessory: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    b: dict[str, Any] = {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}
    if block_id:
        b["block_id"] = block_id[:255]
    if accessory:
        b["accessory"] = accessory
    return b


def item_menu(item_id: str) -> dict[str, Any]:
    return {"type": "overflow", "action_id": ITEM_MENU, "options": [
        {"text": {"type": "plain_text", "text": "완료 처리"}, "value": f"done|{item_id}"[:150]},
        {"text": {"type": "plain_text", "text": "기한 미루기"}, "value": f"later|{item_id}"[:150]},
    ]}


def bullets(lines: list[str], more: int = 0) -> str:
    out = "\n".join(f"• {x}" for x in lines)
    return out + (f"\n… 외 {more}건" if more > 0 else "")


class MorningBriefing:
    def __init__(self, engine: Any):
        self.engine = engine

    # ------------------------------------------------------------------ 재료
    def _names(self) -> dict[str, str]:
        out = {}
        for row in self.engine.bb.list_project_rows(True):
            p = row["project"]
            out[p.project_id] = p.project_name
        return out

    def team_names(self) -> list[str]:
        return [u.get("display_name") or "" for u in self.engine.ops.list_users()
                if u.get("is_active") and u.get("display_name")]

    def ax_items(self, today: date, until: date, item_type: str) -> list[dict[str, Any]]:
        hidden = self.engine.ops.private_projects()
        out = []
        for it in self.engine.ops.list_items(item_type=item_type, statuses=("open", "in_progress"), limit=300):
            if it.get("project_id") in hidden or not it.get("due_date"):
                continue
            if today.isoformat() <= it["due_date"][:10] <= until.isoformat():
                out.append(it)
        return sorted(out, key=lambda i: i["due_date"])

    def absent(self, today: date) -> dict[str, str]:
        """오늘 연차 · 출장인 사람 → 사유 한 줄."""
        out: dict[str, str] = {}
        for e in self.engine.sheet.on(today, ("leave", "trip")):
            for n in e["names"]:
                out.setdefault(n, e["title"])
        return out

    # ------------------------------------------------------------------ 채널
    def team_message(self, today: date) -> tuple[str, list[dict[str, Any]]]:
        sheet, names = self.engine.sheet, self._names()
        head = f"{day_label(today)} 오늘의 연구소 일정"
        blocks: list[dict[str, Any]] = [{"type": "header", "text": {"type": "plain_text", "text": head}}]
        todays = [f"{e['at_time']} {escape(e['title'])}" if e["at_time"] else escape(e["title"])
                  for e in sheet.on(today, ("meeting", "event"))]
        todays += [f"[{escape(names.get(i['project_id'], '공통'))}] {escape(i['title'])}"
                   for i in self.ax_items(today, today, "meeting")]
        blocks.append(section("*오늘 일정*\n" + (bullets(todays[:MAX_ROWS], len(todays) - MAX_ROWS)
                                                 if todays else "등록된 미팅 · 행사가 없습니다.")))
        away = [escape(e["title"]) for e in sheet.on(today, ("leave", "trip"))]
        if away:
            blocks.append(section("*부재*\n" + bullets(away[:MAX_ROWS], len(away) - MAX_ROWS)))
        end = week_end(today)
        dues = [f"{short_day(i['due_date'])} [{escape(names.get(i['project_id'], '공통'))}] {escape(i['title'])}"
                for i in self.ax_items(today, end, "milestone")]
        dues += [f"{short_day(p['entry_date'])} {escape(p['project'])} · {escape(p['title'])}"
                 for p in sheet.plan_due(today, end)]
        if dues:
            blocks.append(section("*이번 주 마감*\n" + bullets(dues[:MAX_ROWS], len(dues) - MAX_ROWS)))
        if today.weekday() == 0:
            dec = sheet.decisions_since(today - timedelta(days=7))
            if dec:
                lines = [f"{short_day(d['entry_date'])} {escape(d['project'])}: {escape(d['title'])}" for d in dec[:5]]
                blocks.append(section("*최근 회의 결정 사항*\n" + bullets(lines, len(dec) - 5)))
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": self.source_line()}]})
        text = head + "\n" + "\n".join(todays[:MAX_ROWS] or ["등록된 미팅 · 행사가 없습니다."])
        return text, blocks

    def source_line(self) -> str:
        st = self.engine.sheet.state()
        if not st["configured"]:
            return "AX 일정 기준 · 연구소 일정 시트는 아직 연결되지 않았습니다."
        if st["last_error"]:
            return f"AX 일정 기준 · 연구소 일정 시트를 읽지 못해 마지막 성공본을 썼습니다 ({escape(st['last_error'][:80])})."
        return "연구소 일정 시트와 AX 일정을 함께 봅니다."

    # ------------------------------------------------------------------ 개인
    def personal(self, user: dict[str, Any], today: date) -> Optional[tuple[str, list[dict[str, Any]]]]:
        name = user.get("display_name") or ""
        if name and name in self.absent(today):
            return None
        mine_sheet = [e for e in self.engine.sheet.on(today, ("meeting", "event")) if name and name in e["names"]]
        brief = self.engine.daily.build_daily_briefing(email=user["email"], today=today)
        items = brief["overdue"] + brief["due_today"]
        gates = brief["pending_gates"]
        if not mine_sheet and not items and not gates and not brief["urgent_tasks"]:
            return None
        head = f"{day_label(today)} {name or '내'} 일정"
        blocks: list[dict[str, Any]] = [{"type": "header", "text": {"type": "plain_text", "text": head[:150]}}]
        lines: list[str] = []
        if mine_sheet:
            sheet_lines = [f"{e['at_time']} {escape(e['title'])}".strip() for e in mine_sheet]
            blocks.append(section("*오늘 미팅*\n" + bullets(sheet_lines)))
            lines += sheet_lines
        cfg = self.engine.settings
        if items:
            blocks.append(section("*처리할 일정*"))
            for it in items[:MAX_ITEM_MENUS]:
                head_word = f"{'기한 지남' if (it['delta_days'] or 0) < 0 else '오늘 마감'} · [{escape(it['project_name'])}] "
                label = head_word + escape(it["title"])
                url = deep_links.calendar(cfg, str(it["id"]), str(it.get("due_date") or ""))  # 4.51.0: 그 일정의 시트로
                menu = item_menu(it["id"]) if it["item_type"] == "milestone" else None
                blocks.append(section(head_word + deep_links.mrkdwn(url, escape(it["title"])), block_id=f"bi_{it['id']}",
                                      accessory=menu))
                lines.append(label)
            if len(items) > MAX_ITEM_MENUS:
                blocks.append(section(f"… 외 {len(items) - MAX_ITEM_MENUS}건은 AX에서 확인해 주세요."))
        if brief["urgent_tasks"]:
            u = [f"[#긴급업무] {escape(x['title'])}" for x in brief["urgent_tasks"][:3]]
            linked = [f"[#긴급업무] " + deep_links.mrkdwn(deep_links.urgent(cfg, str(x.get("task_id") or x.get("id") or "")),
                                                     escape(x["title"])) for x in brief["urgent_tasks"][:3]]
            blocks.append(section("*긴급업무*\n" + bullets(linked)))
            lines += u
        if gates:
            g = [f"{escape(x['project_name'])} 승인 대기" for x in gates[:3]]
            linked = [deep_links.mrkdwn(deep_links.project(cfg, str(x.get("project_id") or "")), escape(x["project_name"]))
                      + " 승인 대기" for x in gates[:3]]
            blocks.append(section("*내 승인 대기*\n" + bullets(linked, len(gates) - 3)))
            lines += g
        url = getattr(self.engine.settings, "public_url", "")
        if url:
            blocks.append({"type": "actions", "elements": [link_button(url)]})
        return head + "\n" + "\n".join(lines[:10]), blocks

    def lead_note(self) -> str:
        st = self.engine.sheet.state()
        if not st["configured"]:
            return "연구소 일정 시트가 연결되지 않아 AX 일정만으로 브리핑했습니다."
        if st["last_error"]:
            return f"오늘 일정 시트를 읽지 못했습니다: {st['last_error'][:120]}"
        return ""

    # ------------------------------------------------------------------ 실행
    async def run(self, now: datetime) -> str:
        today = now.astimezone(KST).date()
        if not is_workday(today):
            return "휴일"
        eng = self.engine
        st = eng.sheet.state()
        synced_today = bool(st["last_ok"]) and datetime.fromisoformat(st["last_ok"]).astimezone(KST).date() == today
        if eng.sheet.configured and not synced_today:
            await eng.sheet.sync(self.team_names())  # 앞선 시트 동기화를 놓쳤으면 한 번 더
        posted = "채널 미설정"
        channel = eng.settings.slack_briefing_channel_id
        post = getattr(eng, "channel_poster", None)
        if channel and post is not None:
            text, blocks = self.team_message(today)
            res = await post(channel, text, blocks)
            posted = "채널 게시" if res.get("ok") else f"채널 실패 {res.get('error', '')[:60]}"
        sent = 0
        for user in eng.ops.list_users():
            if not user.get("is_active") or not user.get("slack_user_id"):
                continue
            try:
                msg = self.personal(user, today)
            except Exception:  # noqa: BLE001  한 사람의 오류가 다른 사람의 브리핑을 막지 않는다
                log.warning("개인 브리핑 생성 실패: %s", user.get("email"), exc_info=True)
                continue
            note = self.lead_note() if user.get("role") == "lead" else ""
            if msg is None and not note:
                continue
            text, blocks = msg or (f"{day_label(today)} 브리핑 안내", [])
            if note:
                blocks = blocks + [{"type": "context", "elements": [{"type": "mrkdwn", "text": escape(note)}]}]
                text += "\n" + note
            eng.notices.submit(user["email"], "briefing", text, slack_user_id=user["slack_user_id"], blocks=blocks,
                               ref=f"briefing:{today.isoformat()}", now=now)
            sent += 1
        counts = await eng.notices.flush(getattr(eng, "dm_sender", None), _render, now)
        return f"{posted} · 개인 {sent}건 · 발송 {counts['sent']}"


def _render(items: list[dict[str, Any]]) -> tuple[str, Optional[list[dict[str, Any]]]]:
    from .slack_blocks import render_notices

    return render_notices(items)
