"""Platform 4.42.0 · 주간업무보고 Slack 흐름 (ADR 054).

  목 15:00  weekly_ask     담당자마다 DM: 맡은 과제와 이번 주 계획(지난 보고의 「다음 주 계획」) + [작성하기]
  금 09:00  weekly_remind  아직 다 내지 않은 담당자에게 한 번 더 (그날 연차 · 출장이면 건너뜀)
  금 10:00  weekly_status  팀장 DM: 제출 N/M, 미제출자, 담당 미지정 과제

[작성하기] 창은 과제마다 「계획대로 완료」 체크, 실적, 다음 주 계획 칸을 둔다. 체크하고 실적을 비우면 이번 주 계획을
실적으로 쓴다. 제출하면 DM 의 [작성하기] 를 「제출함 · 수정하기」로 바꾼다. 블록 생성과 입력 해석은 이 모듈이,
Slack 호출은 adapters/slack_weekly.py 가 맡는다.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from typing import Any, Optional

from .morning_briefing import short_day
from .slack_blocks import escape, summary
from .weekly_report import report_week
from .work_calendar import KST

log = logging.getLogger("rdax.weekly")

OPEN = "ax_weekly_open"
SUBMIT_VIEW = "ax_weekly_submit"
OWNERS = "ax_weekly_owners"        # 팀장 App Home: 과제별 담당자 고르기 (block_id = wo_<과제 id>)
ITEM_MENU = "ax_weekly_item"       # 팀장 App Home: 이름 바꾸기 · 숨기기
ADD = "ax_weekly_add"              # 팀장 App Home: 과제 붙여 넣기 창 열기
ADD_VIEW = "ax_weekly_add_view"
RENAME_VIEW = "ax_weekly_rename_view"
MAX_MODAL_ITEMS = 12
CHANGE_NEED = "manage_users_permissions"


def _section(text: str, accessory: Optional[dict[str, Any]] = None, block_id: str = "") -> dict[str, Any]:
    b: dict[str, Any] = {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}
    if accessory:
        b["accessory"] = accessory
    if block_id:
        b["block_id"] = block_id
    return b


def _button(label: str, action_id: str, value: str, style: str = "") -> dict[str, Any]:
    b = {"type": "button", "text": {"type": "plain_text", "text": label}, "action_id": action_id, "value": value}
    if style:
        b["style"] = style
    return b


class WeeklyFlow:
    def __init__(self, engine: Any):
        self.engine = engine

    # ------------------------------------------------------------------ 과제 관리 (팀장 · 웹과 Slack 공통)
    def _record(self, title: str, changes: list[dict[str, Any]], verb: str) -> None:
        if changes:
            self.engine.changes.record(area="team", entity="report_item", label="주간보고 과제", title=title,
                                       action="update", verb=verb, changes=changes, need=CHANGE_NEED)

    def owner_names(self, emails: list[str]) -> str:
        users = {u["email"].lower(): u for u in self.engine.ops.list_users()}
        return ", ".join((users.get(e) or {}).get("display_name") or e for e in emails) or "미지정"

    def add_items(self, text: str, by: str) -> list[dict[str, Any]]:
        from .change_log import change
        from .weekly_report import parse_item_lines

        added = self.store.add_items(parse_item_lines(text), by=by)
        for it in added:
            self._record(it["title"], [change("과제", "", it["title"])], "등록")
        return added

    def set_item(self, item_id: str, *, title: Optional[str] = None, owners: Optional[list[str]] = None,
                 active: Optional[bool] = None, sort_order: Optional[int] = None) -> dict[str, Any]:
        """담당자는 AX 에 등록된 활성 계정만. 바뀐 값은 변경 이력(팀 설정)에 남는다."""
        from .change_log import change, switched

        before = self.store.get_item(item_id)
        if before is None:
            raise KeyError(item_id)
        if owners is not None:
            active_users = {u["email"].lower() for u in self.engine.ops.list_users() if u.get("is_active")}
            owners = list(dict.fromkeys(o.strip().lower() for o in owners if o and o.strip()))
            unknown = [o for o in owners if o not in active_users]
            if unknown:
                raise ValueError("AX 에 등록되지 않은 담당자: " + ", ".join(unknown))
        after = self.store.update_item(item_id, title=title, owners=owners, active=active, sort_order=sort_order)
        changes: list[dict[str, Any]] = []
        if before["title"] != after["title"]:
            changes.append(change("이름", before["title"], after["title"]))
        if before["owners"] != after["owners"]:
            changes.append(change("담당자", self.owner_names(before["owners"]), self.owner_names(after["owners"])))
        changes += switched("보고에 넣기", before["active"], after["active"], ("숨김", "넣음"))
        if before["sort_order"] != after["sort_order"]:
            changes.append(change("순서", str(before["sort_order"]), str(after["sort_order"])))
        self._record(after["title"], changes, "수정")
        return after

    @property
    def store(self) -> Any:
        return self.engine.weekly

    def deadline_text(self, week: date) -> str:
        due = getattr(self.engine.settings, "weekly_due_time", "09:00")
        return f"{short_day(week.isoformat())} {due}"

    # ------------------------------------------------------------------ 요청 DM
    def ask_message(self, email: str, week: date, *, reminder: bool = False) -> Optional[tuple[str, list[dict[str, Any]]]]:
        items = self.store.items_for(email)
        if not items:
            return None
        submitted = {e["item_id"] for e in self.store.entries(week, email=email)}
        head = ("아직 제출 전입니다 · " if reminder else "") + f"주간업무보고 입력 ({self.deadline_text(week)} 마감)"
        blocks: list[dict[str, Any]] = [_section(f"*{escape(head)}*\n맡은 과제마다 실적과 다음 주 계획을 적어 주세요. "
                                                 f"팀장은 과제별로 합쳐 보고서를 만듭니다.")]
        lines = []
        for it in items:
            plan = self.store.last_plan(it["id"], email, week)
            mark = " ✅" if it["id"] in submitted else ""
            body = f"이번 주 계획: {escape(summary(plan, 2))}" if plan else "이번 주 계획: (지난 보고 없음)"
            blocks.append(_section(f"*{escape(it['title'])}*{mark}\n{body}"))
            lines.append(it["title"])
        blocks.append({"type": "actions", "block_id": "weekly_actions",
                       "elements": [_button("작성하기", OPEN, week.isoformat(), "primary")]})
        return head + "\n" + "\n".join(f"• {t}" for t in lines), blocks

    def submitted_blocks(self, email: str, week: date, at: str) -> list[dict[str, Any]]:
        items = self.store.items_for(email)
        return [
            _section(f"✅ *주간업무보고 제출함* ({escape(at)})\n" + "\n".join(f"• {escape(i['title'])}" for i in items)),
            {"type": "actions", "block_id": "weekly_actions",
             "elements": [_button("수정하기", OPEN, week.isoformat())]},
        ]

    # ------------------------------------------------------------------ 작성 창
    def modal(self, email: str, week: date, *, channel: str = "", ts: str = "") -> dict[str, Any]:
        items = self.store.items_for(email)[:MAX_MODAL_ITEMS]
        saved = {e["item_id"]: e for e in self.store.entries(week, email=email)}
        blocks: list[dict[str, Any]] = [{"type": "context", "elements": [{"type": "mrkdwn", "text":
            f"{escape(self.deadline_text(week))} 마감 · 「계획대로 완료」를 고르고 실적을 비우면 이번 주 계획을 실적으로 씁니다."}]}]
        for it in items:
            iid = it["id"]
            plan = self.store.last_plan(iid, email, week)
            prev = saved.get(iid) or {}
            blocks.append({"type": "header", "text": {"type": "plain_text", "text": it["title"][:150]}})
            if plan:
                blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
                    f"이번 주 계획: {escape(summary(plan, 4))[:2900]}"}]})
                blocks.append({"type": "input", "block_id": f"asplan_{iid}", "optional": True,
                               "label": {"type": "plain_text", "text": "실적"},
                               "element": {"type": "checkboxes", "action_id": "v", "options": [
                                   {"text": {"type": "plain_text", "text": "계획대로 완료"}, "value": "yes"}]}})
            result: dict[str, Any] = {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 2000,
                                      "placeholder": {"type": "plain_text", "text": "- 이번 주에 한 일"}}
            if prev.get("result"):
                result["initial_value"] = prev["result"]
            nxt: dict[str, Any] = {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 2000,
                                   "placeholder": {"type": "plain_text", "text": "- 다음 주에 할 일"}}
            if prev.get("plan"):
                nxt["initial_value"] = prev["plan"]
            blocks.append({"type": "input", "block_id": f"result_{iid}", "optional": bool(plan),
                           "label": {"type": "plain_text", "text": "실적 (직접 적기)"}, "element": result})
            blocks.append({"type": "input", "block_id": f"plan_{iid}",
                           "label": {"type": "plain_text", "text": "다음 주 계획"}, "element": nxt})
        return {"type": "modal", "callback_id": SUBMIT_VIEW,
                "private_metadata": json.dumps({"week": week.isoformat(), "channel": channel, "ts": ts}),
                "title": {"type": "plain_text", "text": "주간업무보고"},
                "submit": {"type": "plain_text", "text": "제출"},
                "close": {"type": "plain_text", "text": "닫기"}, "blocks": blocks[:100]}

    def read_modal(self, email: str, week: date, values: dict[str, Any]) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
        """제출 창 값 → (answers, errors). errors 는 Slack 이 칸 아래에 보여 줄 block_id → 문구."""
        answers: dict[str, dict[str, str]] = {}
        errors: dict[str, str] = {}
        for it in self.store.items_for(email)[:MAX_MODAL_ITEMS]:
            iid = it["id"]
            result = ((values.get(f"result_{iid}") or {}).get("v") or {}).get("value") or ""
            plan = ((values.get(f"plan_{iid}") or {}).get("v") or {}).get("value") or ""
            as_plan = bool(((values.get(f"asplan_{iid}") or {}).get("v") or {}).get("selected_options"))
            if not result.strip() and as_plan:
                result = self.store.last_plan(iid, email, week)
            if not result.strip():
                errors[f"result_{iid}"] = "실적을 적거나 「계획대로 완료」를 골라 주세요."
            answers[iid] = {"result": result, "plan": plan}
        return answers, errors

    # ------------------------------------------------------------------ 정시 작업
    def _users_by_email(self) -> dict[str, dict[str, Any]]:
        return {u["email"].lower(): u for u in self.engine.ops.list_users() if u.get("is_active")}

    async def _send(self, email: str, user: dict[str, Any], kind: str, msg: tuple[str, list[dict[str, Any]]],
                    ref: str, now: datetime) -> None:
        self.engine.notices.submit(email, kind, msg[0], slack_user_id=user.get("slack_user_id") or "",
                                   blocks=msg[1], ref=ref, now=now)

    async def _flush(self, now: datetime) -> dict[str, int]:
        from .slack_blocks import render_notices

        return await self.engine.notices.flush(getattr(self.engine, "dm_sender", None), render_notices, now)

    def _remember_dm(self, week: date, ref: str) -> None:
        """방금 보낸 요청 DM 의 위치를 남긴다. 제출하면 이 메시지를 「제출함」으로 고친다."""
        for n in self.engine.notices.by_ref(ref):
            if n["status"] == "sent" and n["slack_ts"]:
                self.store.record_ask(week, n["email"], n["slack_channel"], n["slack_ts"])

    async def run_ask(self, now: datetime) -> str:
        today = now.astimezone(KST).date()
        week = report_week(today)
        if self.store.is_locked(week):
            return "확정됨"
        users = self._users_by_email()
        ref = f"weekly_ask:{week.isoformat()}"
        asked = 0
        for email in self.store.owners():
            user = users.get(email)
            msg = self.ask_message(email, week) if user else None
            if not msg:
                continue
            self.store.record_ask(week, email)
            await self._send(email, user, "weekly_ask", msg, ref, now)
            asked += 1
        await self._flush(now)
        self._remember_dm(week, ref)
        return f"입력 요청 {asked}명 · {week.isoformat()}"

    async def run_remind(self, now: datetime) -> str:
        """금요일 마감 시각: 다 내지 않은 담당자에게 한 번만. 그날 연차 · 출장이면 건너뛴다."""
        today = now.astimezone(KST).date()
        week = report_week(today)
        if self.store.is_locked(week):
            return "확정됨"
        users = self._users_by_email()
        away = set(self.engine.briefing.absent(today))
        ref = f"weekly_remind:{week.isoformat()}"
        sent = skipped = 0
        for p in self.store.status(week)["people"]:
            user = users.get(p["email"])
            if p["done"] or not user:
                continue
            if (user.get("display_name") or "") in away:
                skipped += 1
                continue
            ask = self.store.ask_of(week, p["email"])
            if ask and ask.get("reminded_at"):
                continue
            msg = self.ask_message(p["email"], week, reminder=True)
            if not msg:
                continue
            if not ask:
                self.store.record_ask(week, p["email"])
            await self._send(p["email"], user, "weekly_ask", msg, ref, now)
            self.store.mark_reminded(week, p["email"])
            sent += 1
        await self._flush(now)
        self._remember_dm(week, ref)
        return f"재알림 {sent}명" + (f" · 부재 {skipped}명 건너뜀" if skipped else "")

    # ------------------------------------------------------------------ App Home
    def home_section(self, user: dict[str, Any], today: date) -> list[dict[str, Any]]:
        """App Home: 맡은 과제가 있으면 [작성하기], 팀장이면 과제 · 담당자 관리."""
        week = report_week(today)
        email = (user.get("email") or "").lower()
        out: list[dict[str, Any]] = []
        mine = self.store.items_for(email)
        if mine:
            done = {e["item_id"] for e in self.store.entries(week, email=email)}
            state = "확정됨" if self.store.is_locked(week) else f"{len(done & {i['id'] for i in mine})}/{len(mine)} 제출"
            out += [{"type": "divider"},
                    _section(f"*내 주간업무보고* · {escape(self.deadline_text(week))} 마감 · {state}\n"
                             + "\n".join(f"• {escape(i['title'])}" + (" ✅" if i["id"] in done else "") for i in mine),
                             _button("작성하기", OPEN, week.isoformat(), "primary"))]
        if user.get("role") == "lead":
            out += self.lead_section(week)
        return out

    def lead_section(self, week: date) -> list[dict[str, Any]]:
        users = {u["email"].lower(): u for u in self.engine.ops.list_users()}
        items = self.store.items(include_inactive=True)
        st = self.store.status(week)
        head = (f"*주간업무보고 과제 · 담당자* (팀장)\n이번 주 제출 {st['submitted']}/{st['total']}명"
                + (f" · 담당 미지정 {len(st['unassigned'])}건" if st["unassigned"] else "")
                + "\n담당자를 고르면 목요일 입력 요청이 그 사람에게 갑니다. Slack 이 연결된 AX 계정만 고를 수 있습니다.")
        out: list[dict[str, Any]] = [{"type": "divider"}, _section(head, _button("과제 추가", ADD, "1"))]
        if not items:
            out.append(_section("아직 보고 과제가 없습니다. [과제 추가]에서 지난 보고의 과제 이름을 한 줄에 하나씩 붙여 넣어 주세요."))
            return out
        for it in items[:20]:
            slack_ids = [users[e]["slack_user_id"] for e in it["owners"] if users.get(e, {}).get("slack_user_id")]
            picker: dict[str, Any] = {"type": "multi_users_select", "action_id": OWNERS,
                                      "placeholder": {"type": "plain_text", "text": "담당자 고르기"}}
            if slack_ids:
                picker["initial_users"] = slack_ids
            menu = {"type": "overflow", "action_id": ITEM_MENU, "options": [
                {"text": {"type": "plain_text", "text": "이름 바꾸기"}, "value": f"rename|{it['id']}"},
                {"text": {"type": "plain_text", "text": "다시 넣기" if not it["active"] else "보고에서 빼기"},
                 "value": f"{'show' if not it['active'] else 'hide'}|{it['id']}"}]}
            title = escape(it["title"]) if it["active"] else f"~{escape(it['title'])}~ (빠짐)"
            no_slack = [e for e in it["owners"] if not users.get(e, {}).get("slack_user_id")]
            note = f"\nSlack 미연결 담당: {escape(self.owner_names(no_slack))}" if no_slack else ""
            out.append(_section(f"*{title}*{note}", menu))
            if it["active"]:
                out.append({"type": "actions", "block_id": f"wo_{it['id']}", "elements": [picker]})
        return out

    def add_modal(self) -> dict[str, Any]:
        return {"type": "modal", "callback_id": ADD_VIEW, "title": {"type": "plain_text", "text": "보고 과제 추가"},
                "submit": {"type": "plain_text", "text": "추가"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [
                    _section("지난 주간보고의 과제 이름을 한 줄에 하나씩 붙여 넣어 주세요. 들여 쓴 세부 줄과 번호 · 글머리표는 "
                             "빼고, 이미 있는 이름은 건너뜁니다."),
                    {"type": "input", "block_id": "titles", "label": {"type": "plain_text", "text": "과제 이름"},
                     "element": {"type": "plain_text_input", "action_id": "v", "multiline": True, "max_length": 3000}}]}

    def rename_modal(self, item: dict[str, Any]) -> dict[str, Any]:
        return {"type": "modal", "callback_id": RENAME_VIEW, "private_metadata": item["id"],
                "title": {"type": "plain_text", "text": "과제 이름 바꾸기"},
                "submit": {"type": "plain_text", "text": "저장"}, "close": {"type": "plain_text", "text": "취소"},
                "blocks": [{"type": "input", "block_id": "title", "label": {"type": "plain_text", "text": "과제 이름"},
                            "element": {"type": "plain_text_input", "action_id": "v", "max_length": 120,
                                        "initial_value": item["title"]}}]}

    def status_message(self, week: date) -> tuple[str, list[dict[str, Any]]]:
        st = self.store.status(week)
        users = self._users_by_email()
        name = lambda em: (users.get(em) or {}).get("display_name") or em.split("@")[0]  # noqa: E731
        missing = [name(p["email"]) for p in st["people"] if not p["done"]]
        head = f"{short_day(week.isoformat())} 주간업무보고 제출 {st['submitted']}/{st['total']}명"
        lines = [f"미제출: {', '.join(missing)}" if missing else "모든 담당자가 제출했습니다."]
        if st["unassigned"]:
            lines.append(f"담당 미지정 과제: {', '.join(st['unassigned'][:6])}")
        blocks = [_section(f"*{escape(head)}*\n" + "\n".join(escape(x) for x in lines))]
        url = getattr(self.engine.settings, "public_url", "")
        if url:
            from .slack_blocks import link_button
            blocks.append({"type": "actions", "elements": [link_button(url)]})
        return head + "\n" + "\n".join(lines), blocks

    async def run_status(self, now: datetime) -> str:
        today = now.astimezone(KST).date()
        week = report_week(today)
        if not self.store.owners():
            return "보고 과제 담당자 없음"
        msg = self.status_message(week)
        sent = 0
        for u in self.engine.ops.list_users():
            if u.get("role") == "lead" and u.get("is_active"):
                await self._send(u["email"].lower(), u, "weekly_status", msg, f"weekly_status:{week.isoformat()}", now)
                sent += 1
        await self._flush(now)
        return f"팀장 현황 {sent}건 · {msg[0]}"

