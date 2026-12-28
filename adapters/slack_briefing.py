"""Platform 4.41.0 · 아침 브리핑 DM 의 「완료 처리 · 기한 미루기」 (ADR 053).

메뉴를 누른 사람이 그 일정의 담당(owner_email · 참석자)이거나 팀장일 때만 AX 일정을 바꾼다.
바꾼 결과는 AX 변경 이력에 Slack 출처로 남고(미들웨어의 set_who), DM 의 해당 줄은 결과로 고쳐 메뉴를 없앤다.
"""
from __future__ import annotations

import json
import logging
from datetime import time
from typing import Any, Optional

from core.morning_briefing import ITEM_MENU, LATER_VIEW, short_day
from core.scheduler import next_workday_at, now_kst
from core.slack_blocks import escape

LOG = logging.getLogger("rdax.slack.briefing")


def can_change(user_row: Optional[dict[str, Any]], slack_user: str, item: Optional[dict[str, Any]]) -> bool:
    if not user_row or not user_row.get("is_active") or not item:
        return False
    if user_row.get("role") == "lead":
        return True
    email = (user_row.get("email") or "").lower()
    atts = item.get("attendees") or []
    return (item.get("owner_email") or "").lower() == email or email in atts or slack_user in atts


def mark_line(blocks: list[dict[str, Any]], item_id: str, note: str) -> list[dict[str, Any]]:
    """해당 일정 줄에 결과를 붙이고 메뉴를 없앤다. 다른 줄은 그대로 둔다."""
    out = []
    for b in blocks:
        if b.get("block_id") == f"bi_{item_id}":
            b = {k: v for k, v in b.items() if k != "accessory"}
            text = (b.get("text") or {}).get("text", "")
            b["text"] = {"type": "mrkdwn", "text": f"~{text}~  {note}" if note.startswith("✅") else f"{text}  {note}"}
        out.append(b)
    return out


class SlackBriefing:
    def __init__(self, adapter: Any):
        self.adapter = adapter
        self.engine = adapter.engine

    def register(self) -> None:
        app = self.adapter.app

        @app.action(ITEM_MENU)
        async def on_item(ack: Any, body: dict, client: Any) -> None:
            await ack()
            action = body["actions"][0]
            kind, _, item_id = ((action.get("selected_option") or {}).get("value") or "").partition("|")
            user = body["user"]["id"]
            row = self.engine.ops.get_user_by_slack(user)
            item = self.engine.ops.get_item(item_id)
            channel = (body.get("channel") or {}).get("id") or (body.get("container") or {}).get("channel_id", "")
            ts = (body.get("message") or {}).get("ts") or (body.get("container") or {}).get("message_ts", "")
            if not can_change(row, user, item):
                await client.chat_postEphemeral(channel=channel, user=user,
                                                text="이 일정의 담당자나 팀장만 바꿀 수 있습니다.")
                return
            if kind == "done":
                self.engine.ops.upsert_item(item_id=item_id, item_type=item["item_type"], title=item["title"],
                                            status="done", actor=row["email"])
                self.engine.events.broadcast({"type": "milestones", "project_id": item["project_id"],
                                              "message": "일정 완료 (Slack 브리핑)"})
                await self._mark(client, channel, ts, body, item_id, "✅ 완료 처리함")
                return
            if kind == "later":
                default = next_workday_at(now_kst(), time(9, 0), include_today=False).date()
                await client.views_open(trigger_id=body["trigger_id"], view={
                    "type": "modal", "callback_id": LATER_VIEW,
                    "private_metadata": json.dumps({"id": item_id, "channel": channel, "ts": ts}),
                    "title": {"type": "plain_text", "text": "기한 미루기"},
                    "submit": {"type": "plain_text", "text": "저장"},
                    "close": {"type": "plain_text", "text": "취소"},
                    "blocks": [
                        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{escape(item['title'])}*\n"
                                                                              f"지금 기한: {item.get('due_date') or '없음'}"}},
                        {"type": "input", "block_id": "due", "label": {"type": "plain_text", "text": "새 기한"},
                         "element": {"type": "datepicker", "action_id": "date", "initial_date": default.isoformat()}},
                    ],
                })

        @app.view(LATER_VIEW)
        async def on_later(ack: Any, body: dict, client: Any, view: dict) -> None:
            meta = json.loads(view.get("private_metadata") or "{}")
            picked = (((view.get("state") or {}).get("values") or {}).get("due") or {}).get("date", {}).get("selected_date")
            if not picked or picked < now_kst().date().isoformat():
                await ack(response_action="errors", errors={"due": "오늘 이후 날짜를 골라 주세요."})
                return
            await ack()
            user = body["user"]["id"]
            row = self.engine.ops.get_user_by_slack(user)
            item = self.engine.ops.get_item(meta.get("id", ""))
            if not can_change(row, user, item):
                return
            self.engine.ops.upsert_item(item_id=item["id"], item_type=item["item_type"], title=item["title"],
                                        due_date=picked, actor=row["email"])
            self.engine.events.broadcast({"type": "milestones", "project_id": item["project_id"],
                                          "message": "일정 기한 변경 (Slack 브리핑)"})
            await self._mark(client, meta.get("channel", ""), meta.get("ts", ""), None, item["id"],
                             f"→ {short_day(picked)}로 미룸")

    async def _mark(self, client: Any, channel: str, ts: str, body: Optional[dict], item_id: str, note: str) -> None:
        if not channel or not ts:
            return
        try:
            if body is not None and (body.get("message") or {}).get("blocks"):
                msg = body["message"]
            else:
                res = await client.conversations_history(channel=channel, latest=ts, inclusive=True, limit=1)
                msg = (res.get("messages") or [{}])[0]
            await client.chat_update(channel=channel, ts=ts, text=msg.get("text", "") or "아침 브리핑",
                                     blocks=mark_line(msg.get("blocks") or [], item_id, note))
        except Exception:  # noqa: BLE001  일정은 이미 바뀌었고, 메시지 갱신만 실패
            LOG.warning("브리핑 메시지 갱신 실패", exc_info=True)
