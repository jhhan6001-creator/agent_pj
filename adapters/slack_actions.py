"""Platform 4.45.0 · Slack DM 처리 버튼 (ADR 056).

승인 대기 · 협조 요청 · 병목 담당 DM 의 버튼을 받아 웹과 같은 저장 경로로 처리한다. 권한은 누를 때 다시 판정하고,
처리 결과는 변경 이력에 Slack 출처로 남는다(acting via="slack"). DM 을 「처리 결과 · 처리자 · 시각」으로 고치는 일은
저장 경로 쪽 훅(engine._slack_hook · notify_collab · 병목 API)이 맡으므로 웹에서 처리해도 같은 모양이 된다.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from core.change_log import acting
from core.collab_requests import CollabConflict
from core.decision_once import (already_text, bottleneck_already, claim_gate, finish_gate, gate_gone_text, gate_token,
                                 record_bottleneck)
from core.slack_actions import (BOTTLENECK, BOTTLENECK_VIEW, COLLAB, COLLAB_VIEW, GATE_APPROVE, GATE_REVISE,
                                GATE_REVISE_VIEW, PROPOSAL, PROPOSAL_NEEDS_TEXT, PROPOSAL_SLACK_ACTIONS, PROPOSAL_VIEW,
                                bottleneck_modal, bottleneck_resolved, can, collab_changed, collab_modal,
                                gate_revise_modal, notify_proposal, project_name, proposal_modal, visible)
from core.slack_blocks import read_value

LOG = logging.getLogger("rdax.slack.actions")


def _when(iso: str) -> str:
    from core.decision_once import when

    return when(iso)


def _version(value: Any) -> Optional[int]:
    """옛 단추에는 상태 번호가 없다(None = 대조하지 않음)."""
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _where(body: dict[str, Any]) -> tuple[str, str]:
    channel = (body.get("channel") or {}).get("id") or (body.get("container") or {}).get("channel_id", "")
    ts = (body.get("message") or {}).get("ts") or (body.get("container") or {}).get("message_ts", "")
    return channel, ts


class SlackActions:
    def __init__(self, adapter: Any):
        self.adapter = adapter
        self.engine = adapter.engine

    def _user(self, slack_user: str) -> Optional[dict[str, Any]]:
        row = self.engine.ops.get_user_by_slack(slack_user)
        return row if row and row.get("is_active") else None

    async def _say(self, user: str, text: str) -> None:
        try:
            await self.adapter.dm_blocks(user, text, None)
        except Exception:  # noqa: BLE001
            LOG.warning("DM 실패", exc_info=True)

    # ------------------------------------------------------------------ 승인 대기
    def _gate_check(self, row: Optional[dict[str, Any]], value: dict[str, Any]) -> tuple[Optional[dict[str, Any]], str]:
        pid = value.get("p", "")
        if row is None or not can(self.engine, row, "approve_gates") or not visible(self.engine, row, pid):
            return None, "승인 권한이 있는 팀원만 처리할 수 있습니다."
        try:
            gate = self.engine.bb.get_project(pid).pending_human_gate
        except Exception:  # noqa: BLE001
            gate = None
        # 5.0 단위 16: 단추가 가리킨 게이트(g, 옛 단추는 실행 번호 r)와 지금 게이트가 다르면 이전 결정을 새 게이트에 적용하지 않는다
        want = str(value.get("g") or "")
        same = bool(gate) and (gate_token(gate) == want if want else str(gate.get("run_id") or "") == str(value.get("r") or ""))
        if not same:
            return None, gate_gone_text(self.engine, pid)
        if self.engine.is_busy(pid):
            return None, "이 과제는 지금 실행 중입니다. 끝난 뒤 다시 눌러 주세요."
        return gate, ""

    async def _resume(self, client: Any, user: str, row: dict[str, Any], value: dict[str, Any], gate: dict[str, Any],
                      action: str, feedback: Optional[str] = None) -> str:
        """한 게이트의 결정은 웹 · 과제 스레드 · DM 중 한 곳에서 한 번만 된다. 늦게 누르면 누가 먼저 했는지 문장을 돌려준다."""
        pid, tid = value["p"], value.get("t") or gate.get("thread_id", "")
        verb = "승인" if action == "approve" else "수정 요청"
        prior = claim_gate(self.engine, pid, gate, verb=verb, actor=row["email"], actor_name=row.get("display_name") or "",
                           via="slack_dm")
        if prior is not None:
            return already_text(prior)
        token = gate_token(gate)
        self.adapter._bind(user)
        label = "✅ Slack DM 에서 승인" if action == "approve" else "✏️ Slack DM 에서 수정 요청"
        try:
            with acting(row["email"], name=row.get("display_name") or "", role=row.get("role") or "", via="slack",
                        slack_user_id=user):
                if self.adapter.can_notify(pid, tid):
                    channel, ts = self.adapter.slack_target(pid, tid)
                    try:
                        await self.adapter.close_gate_message(pid, gate, f"{label} (<@{user}>)")
                    except Exception:  # noqa: BLE001
                        LOG.warning("과제 스레드 승인 카드 갱신 실패", exc_info=True)
                    progress = self.adapter._progress(client, channel, ts)
                    result = await self.engine.resume(pid, action, feedback, on_progress=progress,  # type: ignore[arg-type]
                                                      expect_run_id=token)
                    await self.adapter.post_result(client, channel, ts, result)
                else:
                    result = await self.engine.resume(pid, action, feedback, expect_run_id=token)  # type: ignore[arg-type]
                    self.engine.events.broadcast({"type": "project", "project_id": pid, "message": f"{label}: {result.kind}"})
        finally:
            finish_gate(self.engine, pid, token, row["email"])
        return ""

    # ------------------------------------------------------------------ 등록
    def register(self) -> None:
        app = self.adapter.app

        @app.action(GATE_APPROVE)
        async def gate_approve(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self._user(user)
            value = read_value(body["actions"][0].get("value", ""))
            gate, why = self._gate_check(row, value)
            if gate is None:
                await self._say(user, why)
                return
            why = await self._resume(client, user, row, value, gate, "approve")  # type: ignore[arg-type]
            if why:
                await self._say(user, why)

        @app.action(GATE_REVISE)
        async def gate_revise(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            value = read_value(body["actions"][0].get("value", ""))
            gate, why = self._gate_check(self._user(user), value)
            if gate is None:
                await self._say(user, why)
                return
            await client.views_open(trigger_id=body["trigger_id"], view=gate_revise_modal(json.dumps(value)))

        @app.view(GATE_REVISE_VIEW)
        async def gate_revise_submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            row = self._user(user)
            value = read_value(body["view"].get("private_metadata", ""))
            feedback = ((body["view"]["state"]["values"].get("feedback") or {}).get("v") or {}).get("value") or ""
            if not feedback.strip():
                await ack(response_action="errors", errors={"feedback": "수정할 내용을 적어 주세요."})
                return
            gate, why = self._gate_check(row, value)
            if gate is None:
                await ack(response_action="errors", errors={"feedback": why})
                return
            await ack()
            why = await self._resume(client, user, row, value, gate, "revise", feedback)  # type: ignore[arg-type]
            if why:
                await self._say(user, why)

        @app.action(COLLAB)
        async def collab(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            value = read_value(body["actions"][0].get("value", ""))
            item = self.engine.collab.get_collab(value.get("id", ""))
            act = value.get("act", "")
            if item is None:
                await self._say(user, "협조 요청을 찾지 못했습니다.")
                return
            if act in ("propose", "counter", "decline"):
                channel, ts = _where(body)
                meta = json.dumps({"id": item["id"], "act": act, "v": value.get("v", item.get("version")), "c": channel, "ts": ts})
                await client.views_open(trigger_id=body["trigger_id"], view=collab_modal(item, act, meta))
                return
            meta_v = value.get("v")
            err = await self._respond(user, item, act, request_id=f"slack:{body['actions'][0].get('action_ts', '')}",
                                      expected_version=meta_v)
            if err:
                await self._say(user, err)

        @app.view(COLLAB_VIEW)
        async def collab_submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            meta = read_value(body["view"].get("private_metadata", ""))
            values = body["view"]["state"]["values"]
            note = ((values.get("note") or {}).get("v") or {}).get("value") or ""
            due = ((values.get("due") or {}).get("v") or {}).get("selected_date") or ""
            item = self.engine.collab.get_collab(meta.get("id", ""))
            if item is None:
                await ack(response_action="errors", errors={"note": "협조 요청을 찾지 못했습니다."})
                return
            err = await self._respond(user, item, meta.get("act", ""), note=note, due=due,
                                      request_id=f"slack:{body['view'].get('id', '')}", expected_version=meta.get("v"))
            if err:
                await ack(response_action="errors", errors={"note": err})
                return
            await ack()

        @app.action(BOTTLENECK)
        async def bottleneck(ack: Any, body: dict, client: Any) -> None:
            await ack()
            value = read_value(body["actions"][0].get("value", ""))
            row = self.engine.bottlenecks.get(value.get("id", ""))
            if row is None or row.get("status") == "resolved":
                await self._say(body["user"]["id"], "이미 해소되었거나 지워진 병목입니다.")
                return
            await client.views_open(trigger_id=body["trigger_id"],
                                    view=bottleneck_modal(row, json.dumps({"id": row["id"]})))

        @app.view(BOTTLENECK_VIEW)
        async def bottleneck_submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            who = self._user(user)
            bid = read_value(body["view"].get("private_metadata", "")).get("id", "")
            row = self.engine.bottlenecks.get(bid)
            note = ((body["view"]["state"]["values"].get("note") or {}).get("v") or {}).get("value") or ""
            err = self.resolve_bottleneck(who, row, note)
            if err:
                await ack(response_action="errors", errors={"note": err})
                return
            await ack()

        @app.action(PROPOSAL)
        async def proposal(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            value = read_value(body["actions"][0].get("value", ""))
            act = value.get("a", "")
            if act in PROPOSAL_NEEDS_TEXT:
                store = getattr(self.engine, "proposals", None)
                try:
                    p = store.get(value.get("p", ""), value.get("id", "")) if store is not None else None
                except Exception:  # noqa: BLE001
                    p = None
                if p is None:
                    await self._say(user, "찾을 수 없거나 볼 수 없는 제안입니다.")
                    return
                await client.views_open(trigger_id=body["trigger_id"], view=proposal_modal(p, act, json.dumps(value)))
                return
            err = self.decide_proposal(user, value)
            if err:
                await self._say(user, err)

        @app.view(PROPOSAL_VIEW)
        async def proposal_submit(ack: Any, body: dict, client: Any) -> None:
            user = body["user"]["id"]
            value = read_value(body["view"].get("private_metadata", ""))
            values = body["view"]["state"]["values"]
            reason = ((values.get("reason") or {}).get("v") or {}).get("value") or ""
            recheck = ((values.get("recheck") or {}).get("v") or {}).get("value") or ""
            err = self.decide_proposal(user, value, reason=reason, recheck=recheck)
            if err:
                await ack(response_action="errors", errors={"reason": err})
                return
            await ack()

    # ------------------------------------------------------------------ 처리 (시험에서 직접 부른다)
    def decide_proposal(self, user: str, value: dict[str, Any], *, reason: str = "", recheck: str = "") -> str:
        """5.0 단위 16: 검토할 제안의 Slack 결정. 웹과 같은 저장 경로 · 같은 결정 번호를 지나 한 번만 된다.
        늦게 누른 단추는 바꾸지 않고 누가 언제 무엇을 했는지와 지금 상태를 돌려준다. 성공하면 빈 문자열."""
        from core.proposals import ProposalError

        store = getattr(self.engine, "proposals", None)
        act, pid, prop = value.get("a", ""), value.get("p", ""), value.get("id", "")
        if store is None or act not in PROPOSAL_SLACK_ACTIONS:
            return "이 결정은 AX 과제 화면의 「검토할 제안」에서 해 주세요."
        row = self._user(user)
        if row is None or not visible(self.engine, row, pid):
            return "찾을 수 없거나 볼 수 없는 제안입니다."
        acct = self.engine.ops.account_id(row["email"])
        name = row.get("display_name") or row["email"]
        try:
            with acting(row["email"], name=name, role=row.get("role") or "", via="slack", slack_user_id=user):
                out = store.act(pid, prop, act, actor=acct, actor_name=name, can=lambda k: can(self.engine, row, k),
                                decision_no=value.get("n"), reason=reason, recheck=recheck,
                                project_name=project_name(self.engine, pid))
        except ProposalError as exc:
            if exc.code == "stale_decision":
                x = exc.extra
                who = f" {x.get('by')}님이 {_when(x.get('at', ''))} {x.get('last_action', '')}했습니다." if x.get("by") else ""
                return f"이미 처리된 제안입니다.{who} 지금 상태: {x.get('status_label', '')}."
            return str(exc)
        if act == "take":  # 맡은 사람에게만 결정 단추(채택 · 보완 요청 · 보류 · 반려)
            notify_proposal(self.engine, pid, out["id"], only=row)
        self.engine.events.broadcast({"type": "project", "project_id": pid, "message": "검토할 제안 갱신 (Slack)"})
        return ""


    async def _respond(self, user: str, item: dict[str, Any], act: str, *, note: str = "", due: str = "",
                       request_id: str = "", expected_version: Any = None) -> str:
        """협조 요청 응답. 오류 문구를 돌려주고, 성공하면 빈 문자열."""
        row = self._user(user)
        if row is None:
            return "AX 계정을 찾지 못했습니다."
        try:
            with acting(row["email"], name=row.get("display_name") or "", role=row.get("role") or "", via="slack",
                        slack_user_id=user):
                out = self.engine.collab.respond_collab(
                    item["id"], actor_email=row["email"], actor_name=row.get("display_name") or "", action=act,
                    note=note, proposed_due_date=due, is_lead=can(self.engine, row, "approve_gates"),
                    request_id=request_id, expected_version=_version(expected_version))
        except (LookupError, PermissionError, ValueError, CollabConflict) as exc:
            return str(exc) or "처리하지 못했습니다."
        if out.get("repeated"):
            return ""
        notifier = getattr(self.engine, "collab_notifier", None)
        if notifier is not None:
            notifier(out, out.get("last_action", act), row["email"])
        else:
            collab_changed(self.engine, out, out.get("last_action", act), row.get("display_name") or "")
        self.engine.events.broadcast({"type": "project", "project_id": out["project_id"],
                                      "message": f"협조 요청 {out.get('status_label', '')} (Slack)"})
        return ""

    def resolve_bottleneck(self, who: Optional[dict[str, Any]], row: Optional[dict[str, Any]], note: str) -> str:
        if who is None or row is None:
            return "병목 항목이나 AX 계정을 찾지 못했습니다."
        if row.get("status") == "resolved":
            return bottleneck_already(self.engine, row)["message"]
        if (row.get("owner_email") or "").lower() != who["email"].lower() and not can(self.engine, who, "approve_gates"):
            return "병목 담당자나 팀장만 해소 처리할 수 있습니다."
        if not visible(self.engine, who, row.get("project_id") or ""):
            return "병목 항목이나 AX 계정을 찾지 못했습니다."
        with acting(who["email"], name=who.get("display_name") or "", role=who.get("role") or "", via="slack",
                    slack_user_id=who.get("slack_user_id") or ""):
            done, fresh = self.engine.bottlenecks.resolve_once(row["id"], note.strip() or "Slack DM 에서 해소")
        if not fresh:  # 5.0 단위 16: 그사이 웹 · 과제 스레드에서 먼저 해소
            return bottleneck_already(self.engine, done or row)["message"]
        record_bottleneck(self.engine, done or row, actor=who["email"], actor_name=who.get("display_name") or "",
                          via="slack_dm")
        self.engine.events.broadcast({"type": "bottleneck", "project_id": row.get("project_id", ""), "message": "병목 해소"})
        bottleneck_resolved(self.engine, done or row, who.get("display_name") or "")
        return ""
