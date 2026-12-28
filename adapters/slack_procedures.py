"""Platform 4.46.0 · @AX 프로세스 도우미 Slack 연결 (ADR 057, 계획안 4.45 단계).

  · DM 또는 채널 멘션의 절차 질문 → 등록 문서로 답 + [도움됨] [부정확함] [과제에 할 일로 추가]
  · 작성 담당: [양식 받기] [본문 등록] (DM · App Home)
  · 팀장 App Home: 절차 붙여 넣기, 작성 담당 고르기, 이름 · 별칭, 답변에서 빼기, 등록 요청 · 검토 닫기

판정 · 블록은 core/procedure_helper.py, 저장은 core/procedures.py. 바뀐 일은 Slack 출처로 변경 이력에 남는다.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from core.change_log import acting
from core.procedure_helper import (ADD, ADD_VIEW, BODY, BODY_VIEW, CHECKLIST, CHECKLIST_VIEW, EDIT_VIEW, MENU, OWNER,
                                   RATE, RATE_VIEW, REVIEW_DONE, TEMPLATE)
from core.slack_blocks import read_value

LOG = logging.getLogger("rdax.slack.procedures")
NO_ACCOUNT = "AX 계정이 연결된 팀원만 절차 도우미를 쓸 수 있습니다. 팀장에게 계정 연결을 요청해 주세요."


def _where(body: dict[str, Any]) -> tuple[str, str]:
    channel = (body.get("channel") or {}).get("id") or (body.get("container") or {}).get("channel_id", "")
    ts = (body.get("message") or {}).get("ts") or (body.get("container") or {}).get("message_ts", "")
    return channel, ts


def _value(view: dict[str, Any], block: str) -> str:
    return ((view.get("state", {}).get("values", {}).get(block) or {}).get("v") or {}).get("value") or ""


class SlackProcedures:
    def __init__(self, adapter: Any):
        self.adapter = adapter
        self.engine = adapter.engine

    @property
    def helper(self) -> Any:
        return self.engine.procedure_helper

    def _user(self, slack_user: str) -> Optional[dict[str, Any]]:
        row = self.engine.ops.get_user_by_slack(slack_user)
        return row if row and row.get("is_active") else None

    def _lead(self, slack_user: str) -> Optional[dict[str, Any]]:
        row = self._user(slack_user)
        return row if row and row.get("role") == "lead" else None

    # ------------------------------------------------------------------ 질문 → 답
    def wants(self, text: str) -> bool:
        return self.helper.wants(text)

    async def handle(self, client: Any, channel: str, thread_ts: str, user: str, text: str, *, place: str) -> None:
        """질문에 답한다. 채널이면 그 스레드에, DM 이면 그 대화에. AX 계정이 없으면 답하지 않는다."""
        row = self._user(user)
        if row is None:
            await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=NO_ACCOUNT)
            return
        out = await self.helper.answer(text, row, slack_user=user, place=place)
        await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=out["text"][:3000],
                                      blocks=out["blocks"], unfurl_links=False, unfurl_media=False)

    async def _home(self, client: Any, slack_user: str) -> None:
        try:
            await self.adapter.assistant.home(client, slack_user)
        except Exception:  # noqa: BLE001
            LOG.warning("App Home 갱신 실패", exc_info=True)

    async def _say(self, client: Any, user: str, channel: str, text: str) -> None:
        if channel and not channel.startswith("D"):
            try:
                await client.chat_postEphemeral(channel=channel, user=user, text=text)
                return
            except Exception:  # noqa: BLE001
                pass
        try:
            await self.adapter.dm_blocks(user, text, None)
        except Exception:  # noqa: BLE001
            LOG.warning("DM 실패", exc_info=True)

    async def rate(self, client: Any, user: str, aid: str, rating: str, channel: str, ts: str,
                   blocks: list[dict[str, Any]], note: str = "") -> str:
        row = self._user(user)
        if row is None:
            return NO_ACCOUNT
        try:
            ask = self.helper.rate(aid, rating, row, note)
        except PermissionError as exc:
            return str(exc)
        except (KeyError, ValueError):
            return "평가를 저장하지 못했습니다."
        if channel and ts and blocks:
            try:
                await client.chat_update(channel=channel, ts=ts, text="절차 답변", blocks=self.helper.rated_blocks(blocks, ask))
            except Exception:  # noqa: BLE001
                LOG.warning("답변 메시지 고치기 실패", exc_info=True)
        return ""

    # ------------------------------------------------------------------ 등록
    def register(self) -> None:
        app = self.adapter.app

        @app.action(RATE)
        async def on_rate(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            value = read_value(body["actions"][0].get("value", ""))
            channel, ts = _where(body)
            if value.get("r") == "inaccurate":
                meta = json.dumps({"a": value.get("a", ""), "c": channel, "t": ts})
                await client.views_open(trigger_id=body["trigger_id"], view=self.helper.rate_modal(meta))
                return
            err = await self.rate(client, user, value.get("a", ""), "helpful", channel, ts,
                                  (body.get("message") or {}).get("blocks") or [])
            if err:
                await self._say(client, user, channel, err)

        @app.view(RATE_VIEW)
        async def on_rate_submit(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            meta = read_value(body["view"].get("private_metadata", ""))
            blocks: list[dict[str, Any]] = []
            if meta.get("c") and meta.get("t"):
                try:
                    resp = await client.conversations_history(channel=meta["c"], latest=meta["t"], inclusive=True, limit=1)
                    msgs = resp.get("messages") or []
                    blocks = (msgs[0].get("blocks") or []) if msgs else []
                except Exception:  # noqa: BLE001
                    LOG.debug("답변 메시지 읽기 실패", exc_info=True)
            err = await self.rate(client, user, meta.get("a", ""), "inaccurate", meta.get("c", ""), meta.get("t", ""),
                                  blocks, _value(body["view"], "note"))
            if err:
                await self._say(client, user, meta.get("c", ""), err)
            elif not blocks:
                await self._say(client, user, meta.get("c", ""), "부정확 의견을 팀장 검토로 넘겼습니다.")

        @app.action(CHECKLIST)
        async def on_checklist(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._user(user)
            channel, _ = _where(body)
            if row is None:
                await self._say(client, user, channel, NO_ACCOUNT)
                return
            projects = self.helper.checklist_projects(row)
            if not projects:
                await self._say(client, user, channel, "할 일을 넣을 수 있는 과제가 없습니다. 과제 담당자이거나 일정 관리 권한이 있어야 합니다.")
                return
            meta = json.dumps({"a": read_value(body["actions"][0].get("value", "")).get("a", ""), "c": channel})
            await client.views_open(trigger_id=body["trigger_id"], view=self.helper.checklist_modal(projects, meta))

        @app.view(CHECKLIST_VIEW)
        async def on_checklist_submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._user(user)
            meta = read_value(body["view"].get("private_metadata", ""))
            pid = ((body["view"]["state"]["values"].get("project") or {}).get("v") or {}).get("selected_option", {}).get("value", "")
            if row is None:
                await ack(response_action="errors", errors={"project": NO_ACCOUNT})
                return
            try:
                with acting(row["email"], via="slack", slack_user_id=user):
                    item = self.helper.add_checklist(meta.get("a", ""), pid, row)
            except PermissionError as exc:
                await ack(response_action="errors", errors={"project": str(exc)})
                return
            except (KeyError, ValueError):
                await ack(response_action="errors", errors={"project": "이 답변으로는 할 일을 만들 수 없습니다."})
                return
            await ack()
            await self._say(client, user, meta.get("c", ""), f"과제 일정에 할 일 「{item['title']}」을 추가했습니다.")

        @app.action(TEMPLATE)
        async def on_template(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._user(user)
            proc = self.engine.procedures.get(read_value(body["actions"][0].get("value", "")).get("p", ""))
            if row is None or proc is None or not self.helper.can_write(row, proc):
                await self._say(client, user, "", "팀장 또는 이 절차의 작성 담당만 양식을 받을 수 있습니다.")
                return
            text = self.helper.template_for(proc)
            await self.adapter.dm_blocks(user, f"「{proc['title']}」 절차 양식", [
                {"type": "section", "text": {"type": "mrkdwn", "text": f"*「{proc['title']}」 절차 양식*\n"
                                             "아래를 복사해 채운 뒤 [본문 등록]에 붙여 넣어 주세요."}},
                {"type": "section", "text": {"type": "mrkdwn", "text": "```" + text[:2800] + "```"}}])

        @app.action(BODY)
        async def on_body(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._user(user)
            proc = self.engine.procedures.get(read_value(body["actions"][0].get("value", "")).get("p", ""))
            if row is None or proc is None or not self.helper.can_write(row, proc):
                await self._say(client, user, "", "팀장 또는 이 절차의 작성 담당만 본문을 등록할 수 있습니다.")
                return
            await client.views_open(trigger_id=body["trigger_id"], view=self.helper.body_modal(proc))

        @app.view(BODY_VIEW)
        async def on_body_submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._user(user)
            pid = body["view"].get("private_metadata", "")
            if row is None:
                await ack(response_action="errors", errors={"body": NO_ACCOUNT})
                return
            try:
                with acting(row["email"], via="slack", slack_user_id=user):
                    proc, errors = self.helper.set_body(pid, _value(body["view"], "body"), row)
            except PermissionError as exc:
                await ack(response_action="errors", errors={"body": str(exc)})
                return
            except KeyError:
                await ack(response_action="errors", errors={"body": "절차를 찾지 못했습니다."})
                return
            if errors:
                await ack(response_action="errors", errors={"body": " ".join(errors)[:300]})
                return
            await ack()
            await self._say(client, user, "", f"「{proc['title']}」 절차 본문 {proc['version']}판을 등록했습니다. "
                                              "이제 @AX 가 이 문서로 답합니다.")
            await self._home(client, user)

        @app.action(ADD)
        async def on_add(ack: Any, body: dict, client: Any) -> None:
            await ack()
            if self._lead(body["user"]["id"]):
                await client.views_open(trigger_id=body["trigger_id"], view=self.helper.add_modal())

        @app.view(ADD_VIEW)
        async def on_add_submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._lead(user)
            if row is None:
                await ack(response_action="errors", errors={"titles": "팀장만 절차를 추가할 수 있습니다."})
                return
            try:
                with acting(row["email"], via="slack", slack_user_id=user):
                    added = self.helper.add_titles(_value(body["view"], "titles"), row["email"])
            except ValueError as exc:
                await ack(response_action="errors", errors={"titles": str(exc)})
                return
            if not added:
                await ack(response_action="errors", errors={"titles": "새로 추가할 절차가 없습니다 (이미 있는 이름이거나 빈 줄)."})
                return
            await ack()
            await self._home(client, user)

        @app.action(OWNER)
        async def on_owner(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._lead(user)
            action = body["actions"][0]
            pid = (action.get("block_id") or "").removeprefix("po_")
            if row is None or not pid:
                return
            person = self._user(action.get("selected_user") or "")
            if person is None:
                await self._say(client, user, "", "AX 계정이 없는 Slack 사용자는 작성 담당으로 정할 수 없습니다.")
            else:
                try:
                    with acting(row["email"], via="slack", slack_user_id=user):
                        self.helper.edit(pid, owner=person["email"], by=row["email"])
                except (KeyError, ValueError):
                    LOG.warning("작성 담당 저장 실패: %s", pid, exc_info=True)
            await self._home(client, user)

        @app.action(MENU)
        async def on_menu(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._lead(user)
            kind, _, pid = ((body["actions"][0].get("selected_option") or {}).get("value") or "").partition("|")
            proc = self.engine.procedures.get(pid)
            if row is None or proc is None:
                return
            if kind == "edit":
                await client.views_open(trigger_id=body["trigger_id"], view=self.helper.edit_modal(proc))
            elif kind == "body":
                await client.views_open(trigger_id=body["trigger_id"], view=self.helper.body_modal(proc))
            elif kind in ("hide", "show"):
                with acting(row["email"], via="slack", slack_user_id=user):
                    self.helper.edit(pid, active=kind == "show", by=row["email"])
                await self._home(client, user)

        @app.view(EDIT_VIEW)
        async def on_edit_submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._lead(user)
            if row is None:
                await ack(response_action="errors", errors={"title": "팀장만 고칠 수 있습니다."})
                return
            aliases = [a for a in _value(body["view"], "aliases").replace("，", ",").split(",")]
            try:
                with acting(row["email"], via="slack", slack_user_id=user):
                    self.helper.edit(body["view"].get("private_metadata", ""), title=_value(body["view"], "title"),
                                     aliases=aliases, by=row["email"])
            except (KeyError, ValueError) as exc:
                await ack(response_action="errors", errors={"title": str(exc) or "저장하지 못했습니다."})
                return
            await ack()
            await self._home(client, user)

        @app.action(REVIEW_DONE)
        async def on_review_done(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._lead(user)
            if row is None:
                return
            try:
                self.helper.close_review(read_value(body["actions"][0].get("value", "")).get("a", ""), row["email"])
            except KeyError:
                pass
            await self._home(client, user)
