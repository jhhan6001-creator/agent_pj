"""Platform 4.42.0 · 주간업무보고 Slack 입력 (ADR 054).

  · DM / App Home [작성하기] → 과제별 실적 · 다음 주 계획 창 → 제출하면 요청 DM 을 「제출함」으로 고친다.
  · 팀장 App Home: 과제 붙여 넣기, 과제별 담당자 고르기, 이름 바꾸기 · 보고에서 빼기.

과제 · 담당자를 바꾼 일은 웹과 같은 경로(WeeklyFlow.set_item)로 변경 이력에 남는다.
"""
from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any, Optional

from core.change_log import acting
from core.scheduler import now_kst
from core.weekly_flow import (ADD, ADD_VIEW, DRAFT, IMPORT, ITEM_MENU, MAX_TEMPLATE_BYTES, OPEN, OWNERS, RENAME_VIEW,
                              SUBMIT_VIEW, TEMPLATE, TEMPLATE_VIEW)
from core.weekly_report import report_week

LOG = logging.getLogger("rdax.slack.weekly")


def _week(value: str) -> date:
    try:
        return report_week(date.fromisoformat(value))
    except (TypeError, ValueError):
        return report_week(now_kst().date())


class SlackWeekly:
    def __init__(self, adapter: Any):
        self.adapter = adapter
        self.engine = adapter.engine

    @property
    def flow(self) -> Any:
        return self.engine.weekly_flow

    def _user(self, slack_user: str) -> Optional[dict[str, Any]]:
        row = self.engine.ops.get_user_by_slack(slack_user)
        return row if row and row.get("is_active") else None

    def _lead(self, slack_user: str) -> Optional[dict[str, Any]]:
        row = self._user(slack_user)
        return row if row and row.get("role") == "lead" else None

    async def _home(self, client: Any, slack_user: str) -> None:
        try:
            await self.adapter.assistant.home(client, slack_user)
        except Exception:  # noqa: BLE001
            LOG.warning("App Home 갱신 실패", exc_info=True)

    def register(self) -> None:
        app = self.adapter.app

        @app.action(OPEN)
        async def open_form(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._user(user)
            week = _week((body["actions"][0] or {}).get("value", ""))
            channel = (body.get("channel") or {}).get("id") or (body.get("container") or {}).get("channel_id", "")
            ts = (body.get("message") or {}).get("ts") or (body.get("container") or {}).get("message_ts", "")
            if row is None or not self.engine.weekly.items_for(row["email"]):
                await self._notice(client, user, channel, "맡은 보고 과제가 없습니다. 팀장에게 담당 지정을 요청해 주세요.")
                return
            if self.engine.weekly.is_locked(week):
                await self._notice(client, user, channel, "이번 주 보고는 이미 확정되었습니다. 팀장에게 수정을 요청해 주세요.")
                return
            await client.views_open(trigger_id=body["trigger_id"],
                                    view=self.flow.modal(row["email"], week, channel=channel, ts=ts))

        @app.view(SUBMIT_VIEW)
        async def submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._user(user)
            meta = json.loads(body["view"].get("private_metadata") or "{}")
            week = _week(meta.get("week", ""))
            if row is None:
                await ack(response_action="errors", errors={"_": "AX 계정을 찾지 못했습니다."})
                return
            values = body["view"]["state"]["values"]
            first = next((k.removeprefix("plan_") for k in values if k.startswith("plan_")), "")
            try:  # Engine 4.13.0: 창의 값을 개인 초안에 두고 웹과 같은 제출 경로(submit_drafts)로 낸다
                errors = self.flow.save_modal(row["email"], week, values, via="slack")
                if errors:
                    await ack(response_action="errors", errors=errors)
                    return
                self.flow.submit_drafts(row["email"], week, via="slack")
            except (PermissionError, ValueError) as exc:
                await ack(response_action="errors", errors={f"plan_{first}": str(exc)[:150]})
                return
            await ack()
            at = now_kst().strftime("%m/%d %H:%M")
            blocks = self.flow.submitted_blocks(row["email"], week, at)
            ask = self.engine.weekly.ask_of(week, row["email"]) or {}
            targets = {(ask.get("slack_channel", ""), ask.get("slack_ts", "")), (meta.get("channel", ""), meta.get("ts", ""))}
            for channel, ts in targets:
                if channel.startswith("D") and ts:  # 요청 DM 만 고친다 (App Home 에서 연 경우는 채널 · ts 가 없다)
                    await self.adapter.update_message(channel, ts, "주간업무보고 제출함", blocks)
            await self._home(client, user)

        @app.action(ADD)
        async def open_add(ack: Any, body: dict, client: Any) -> None:
            await ack()
            if self._lead(body["user"]["id"]):
                await client.views_open(trigger_id=body["trigger_id"], view=self.flow.add_modal())

        @app.view(ADD_VIEW)
        async def add(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._lead(user)
            if row is None:
                await ack(response_action="errors", errors={"titles": "팀장만 과제를 추가할 수 있습니다."})
                return
            text = ((body["view"]["state"]["values"].get("titles") or {}).get("v") or {}).get("value") or ""
            try:
                with acting(row["email"], via="slack", slack_user_id=user):
                    added = self.flow.add_items(text, row["email"])
            except ValueError as exc:
                await ack(response_action="errors", errors={"titles": str(exc)})
                return
            if not added:
                await ack(response_action="errors", errors={"titles": "새로 추가할 과제가 없습니다 (이미 있는 이름이거나 빈 줄)."})
                return
            await ack()
            await self._home(client, user)

        @app.action(OWNERS)
        async def owners(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._lead(user)
            action = body["actions"][0]
            item_id = (action.get("block_id") or "").removeprefix("wo_")
            if row is None or not item_id:
                return
            emails, skipped = [], 0
            for sid in action.get("selected_users") or []:
                person = self._user(sid)
                if person:
                    emails.append(person["email"])
                else:
                    skipped += 1
            item = self.engine.weekly.get_item(item_id)
            if item is None:
                return
            # Slack 에 없는(미연결) 담당자는 고르는 칸에 보이지 않으므로 그대로 둔다
            users = {u["email"].lower(): u for u in self.engine.ops.list_users()}
            keep = [e for e in item["owners"] if not users.get(e, {}).get("slack_user_id")]
            try:
                with acting(row["email"], via="slack", slack_user_id=user):
                    self.flow.set_item(item_id, owners=keep + emails)
            except (KeyError, ValueError):
                LOG.warning("담당자 저장 실패: %s", item_id, exc_info=True)
            if skipped:
                await self._dm(user, f"AX 계정이 없는 Slack 사용자 {skipped}명은 담당자로 넣지 않았습니다. "
                                     "팀원 등록 후 다시 골라 주세요.")
            await self._home(client, user)

        @app.action(ITEM_MENU)
        async def item_menu(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._lead(user)
            kind, _, item_id = ((body["actions"][0].get("selected_option") or {}).get("value") or "").partition("|")
            item = self.engine.weekly.get_item(item_id)
            if row is None or item is None:
                return
            if kind == "rename":
                await client.views_open(trigger_id=body["trigger_id"], view=self.flow.rename_modal(item))
                return
            if kind in ("hide", "show"):
                with acting(row["email"], via="slack", slack_user_id=user):
                    self.flow.set_item(item_id, active=kind == "show")
                await self._home(client, user)

        @app.view(RENAME_VIEW)
        async def rename(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._lead(user)
            title = ((body["view"]["state"]["values"].get("title") or {}).get("v") or {}).get("value") or ""
            if row is None:
                await ack(response_action="errors", errors={"title": "팀장만 바꿀 수 있습니다."})
                return
            try:
                with acting(row["email"], via="slack", slack_user_id=user):
                    self.flow.set_item(body["view"].get("private_metadata", ""), title=title)
            except (KeyError, ValueError) as exc:
                await ack(response_action="errors", errors={"title": str(exc) or "저장하지 못했습니다."})
                return
            await ack()
            await self._home(client, user)

        # ---------------------------------------------------------------- 4.44.0 양식 · 초안 (계획안 4.43 단계)
        @app.action(TEMPLATE)
        async def open_template(ack: Any, body: dict, client: Any) -> None:
            await ack()
            if self._lead(body["user"]["id"]):
                await client.views_open(trigger_id=body["trigger_id"], view=self.flow.template_modal())

        @app.view(TEMPLATE_VIEW)
        async def template(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._lead(user)
            files = ((body["view"]["state"]["values"].get("file") or {}).get("v") or {}).get("files") or []
            if row is None or not files:
                await ack(response_action="errors", errors={"file": "팀장만 .pptx 양식을 올릴 수 있습니다."})
                return
            await ack()  # 내려받기 · 분석은 3초를 넘을 수 있어 창을 먼저 닫고 결과는 DM 으로 알린다
            try:
                name, data = await self.adapter.fetch_file(files[0], MAX_TEMPLATE_BYTES)
                with acting(row["email"], via="slack", slack_user_id=user):
                    tpl = self.flow.register_template(data, name, row["email"])
            except Exception as exc:  # noqa: BLE001
                LOG.warning("양식 등록 실패", exc_info=True)
                await self._dm(user, f"주간보고 양식을 등록하지 못했습니다: {exc}")
                return
            a = tpl["analysis"]
            heads = self.flow.template_headings()
            msg = f"주간보고 양식을 등록했습니다: {tpl['filename']}"
            if a.get("mode") == "textbox":
                msg += "\n「실 적」 · 「계 획」 글상자를 찾았습니다."
            if heads:
                msg += f"\n양식에 있는 과제 {len(heads)}개(기타 제외)를 App Home 의 [양식의 과제 가져오기]로 보고 과제에 넣을 수 있습니다."
            if a.get("warnings"):
                msg += "\n" + "\n".join(a["warnings"])
            await self._dm(user, msg)
            await self._home(client, user)

        @app.action(IMPORT)
        async def import_items(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._lead(user)
            if row is None:
                return
            try:
                with acting(row["email"], via="slack", slack_user_id=user):
                    self.flow.import_template_items(row["email"])
            except ValueError as exc:
                await self._dm(user, str(exc))
            await self._home(client, user)

        @app.action(DRAFT)
        async def draft(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._lead(user)
            if row is None:
                return
            week = _week((body["actions"][0] or {}).get("value", ""))
            with acting(row["email"], via="slack", slack_user_id=user):
                out = await self.flow.send_draft(week, [row], by=row["email"])
            if not out or out.startswith("초안 실패"):
                await self._dm(user, out.replace("초안 실패 ", "초안을 만들지 못했습니다: ") if out else
                               "양식과 보고 과제가 있어야 초안을 만들 수 있습니다.")
            await self._home(client, user)

    async def _notice(self, client: Any, user: str, channel: str, text: str) -> None:
        if channel:
            try:
                await client.chat_postEphemeral(channel=channel, user=user, text=text)
                return
            except Exception:  # noqa: BLE001
                pass
        await self._dm(user, text)

    async def _dm(self, user: str, text: str) -> None:
        try:
            await self.adapter.dm_blocks(user, text, None)
        except Exception:  # noqa: BLE001
            LOG.warning("DM 실패", exc_info=True)
