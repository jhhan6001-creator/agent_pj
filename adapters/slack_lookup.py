"""Platform 4.82.0 · Slack 조회 분기 (5.0 설계안 작업 단위 03, ADR 082).

멘션 · Assistant DM 의 현황 질문을 새 아이디어방 · 과제 · 연구 의뢰보다 먼저 가른다.
- 답은 02 의 공통 현황(status_for · status_list)과 그 Slack 표현(slack_text · slack_list_text)을 그대로 쓴다. 모델 0회.
- 채널에서는 물은 사람에게만 보이는 응답(ephemeral)으로 답한다. 채널 전체에 과제 현황을 게시하지 않는다(설계안 10.5 · 18.1).
  DM 은 본인만 있는 대화이므로 그 대화에 답한다.
- 계정은 Slack 사용자에 연결된 AX 계정으로 판정한다. 표시 이름으로 연결하지 않는다. 연결이 없으면 연결 안내만 한다.
- 이름이 여러 과제에 맞으면 볼 수 있는 후보의 이름 · 코드와 고르기 단추를 본인에게만 보인다.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Optional

from core import project_lookup as pl
from core import project_status as ps
from core import slack_followup as fu

LOG = logging.getLogger("rdax.slack.lookup")
PICK = "project_lookup_pick"
NO_ACCOUNT = "대시보드 사용자 설정에서 Slack 계정을 연결한 뒤 다시 물어 주세요. 연결 전에는 과제 현황을 보여 드리지 않습니다."
INACTIVE = "비활성화된 계정입니다. 팀장에게 문의하세요."
EXPIRED = "고르기 시간이 지났습니다. 다시 물어 주세요."
PAUSED = "Slack 에서 과제 현황을 바로 답하는 기능을 잠시 멈췄습니다. 대시보드의 과제 화면에서 같은 현황을 볼 수 있습니다. 이 질문으로 새 방은 만들지 않았습니다."
PICK_TTL = 15 * 60


def _none_text(intent: pl.Intent) -> str:
    what = " ".join(intent.codes + intent.terms)[:60]
    head = f"‘{what}’에 맞는 과제를 찾지 못했습니다." if what else "어느 과제를 묻는지 알 수 없습니다."
    return (f"{head} 과제 코드(예: EZT-26-03)나 대시보드의 과제 이름으로 다시 물어 주세요.\n"
            "새 아이디어로 올리려면 질문 대신 내용을 적어 주세요. 조회 질문으로는 새 방을 만들지 않습니다.")


class SlackLookup:
    def __init__(self, adapter: Any):
        self.adapter = adapter
        self.engine = adapter.engine
        self.recent = pl.Recent()
        self._picks: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------ 분기
    def wants(self, text: str) -> Optional[Any]:
        """5.0 단위 16: 후속 질문(달라진 것 · 내가 결정할 것 · 막힌 것 해소)을 먼저 본다. 아니면 03 의 조회 분기."""
        return fu.classify(text) or pl.classify(text)

    def _key(self, user: str, channel: str) -> tuple[str, str, str]:
        return (getattr(self.adapter, "team_id", "") or "", user, channel)

    async def handle(self, client: Any, *, channel: str, thread_ts: str, user: str, text: str, place: str,
                     thread_pid: str = "", intent: Optional[pl.Intent] = None) -> bool:
        """조회로 답했으면 True. 약한 표현인데 과제를 못 찾았으면 False(기존 경로로 넘긴다)."""
        intent = intent or self.wants(text)
        if intent is None:
            return False
        strong = isinstance(intent, fu.FollowUp) or intent.strong
        row = self.engine.ops.get_user_by_slack(user)
        if row is None:
            if not strong:
                return False
            await self._say(client, channel, thread_ts, user, place, NO_ACCOUNT)
            return True
        if not row.get("is_active"):
            if not strong:
                return False
            await self._say(client, channel, thread_ts, user, place, INACTIVE)
            return True
        rollout = getattr(self.engine, "rollout", None)
        if rollout is not None and not rollout.allowed("slack_lookup", row["email"]):
            # 4.93.0 (ADR 095, 16.4 표): Slack 현황 답변만 멈춘다. 새 방은 만들지 않고 웹 현황으로 안내한다
            if not intent.strong:
                return False
            LOG.info("Slack 조회 분기 place=%s paused", place)
            await self._say(client, channel, thread_ts, user, place, PAUSED)
            return True
        viewer = ps.viewer_for_email(self.engine, row["email"], via="slack")
        key = self._key(user, channel)
        if isinstance(intent, fu.FollowUp):
            await self._follow(client, channel, thread_ts, user, place, viewer, row, intent, thread_pid)
            return True
        if intent.kind == "list":
            res = ps.status_list(self.engine, viewer, scope=intent.scope)
            self.recent.put(key, scope=intent.scope)
            LOG.info("Slack 조회 분기 place=%s kind=list scope=%s count=%d", place, intent.scope, res["count"])
            await self._say(client, channel, thread_ts, user, place, ps.slack_list_text(res))
            return True
        recent_pid, _ = self.recent.get(key)
        found = pl.resolve(self.engine, viewer, intent, thread_pid=thread_pid, recent_pid=recent_pid)
        LOG.info("Slack 조회 분기 place=%s kind=project via=%s status=%s candidates=%d",
                 place, found.via or "-", found.status, found.total)
        if found.status == "none":
            if not intent.strong:
                return False
            await self._say(client, channel, thread_ts, user, place, _none_text(intent))
            return True
        if found.status == "one":
            return await self._answer(client, channel, thread_ts, user, place, viewer, found.project_ids[0])
        if not intent.strong and found.status == "confirm":
            return await self._answer(client, channel, thread_ts, user, place, viewer, found.project_ids[0])
        await self._offer(client, channel, thread_ts, user, place, viewer, found)
        return True

    async def _answer(self, client: Any, channel: str, thread_ts: str, user: str, place: str, viewer: Any,
                      project_id: str) -> bool:
        st = ps.status_for(self.engine, project_id, viewer)
        if st is None:  # 그사이 권한이 바뀐 경우. 있는지 드러내지 않는다
            await self._say(client, channel, thread_ts, user, place, "볼 수 있는 과제를 찾지 못했습니다.")
            return True
        self.recent.put(self._key(user, channel), project_id=project_id)
        await self._say(client, channel, thread_ts, user, place, ps.slack_text(st))
        return True

    async def _offer(self, client: Any, channel: str, thread_ts: str, user: str, place: str, viewer: Any,
                     found: pl.Resolution) -> None:
        token = uuid.uuid4().hex[:16]
        now = time.monotonic()
        self._picks = {k: v for k, v in self._picks.items() if v["expires"] > now}
        if len(self._picks) >= 500:
            self._picks.pop(next(iter(self._picks)))
        self._picks[token] = {"user": user, "channel": channel, "thread_ts": thread_ts, "place": place,
                              "pids": list(found.project_ids), "expires": now + PICK_TTL}
        rows = []
        for pid in found.project_ids:
            st = ps.collect(self.engine, pid, viewer, brief=True)
            if st:
                rows.append((pid, st))
        if found.status == "confirm":
            head = "질문한 과제 이름과 이 스레드의 과제가 다릅니다. 어느 과제의 현황을 볼까요?"
        else:
            head = f"맞는 과제가 {found.total}건입니다. 고르면 현황을 보여 드립니다."
            if found.total > len(rows):
                head += f" (앞 {len(rows)}건만 표시, 더 구체적으로 물어 주세요)"
        blocks: list[dict[str, Any]] = [{"type": "section", "text": {"type": "mrkdwn", "text": head}}]
        for i, (pid, st) in enumerate(rows):
            label = (f"{st['project_code']} · " if st.get("project_code") else "") + st["project_name"]
            blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "• " + ps.slack_line(st)},
                           "accessory": {"type": "button", "action_id": f"{PICK}_{i}",
                                         "text": {"type": "plain_text", "text": "보기"},
                                         "value": f"{token}|{pid}", "accessibility_label": label[:75]}})
        fallback = head + "\n" + "\n".join("• " + ps.slack_line(st) for _, st in rows)
        await self._say(client, channel, thread_ts, user, place, fallback, blocks)

    # ------------------------------------------------------------ 후속 질문 (5.0 단위 16)
    async def _follow(self, client: Any, channel: str, thread_ts: str, user: str, place: str, viewer: Any,
                      row: dict[str, Any], f: fu.FollowUp, thread_pid: str) -> None:
        """상태를 바꾸지 않는다. 단추는 웹과 같은 처리 경로로 이어지고, 누를 때 권한 · 결정 번호를 다시 본다."""
        LOG.info("Slack 후속 질문 place=%s kind=%s", place, f.kind)
        if f.kind == "decisions":
            text, blocks = self._decisions(viewer, row)
            await self._say(client, channel, thread_ts, user, place, text, blocks)
            return
        key = self._key(user, channel)
        recent_pid, _ = self.recent.get(key)
        found = pl.resolve(self.engine, viewer, f.intent(), thread_pid=thread_pid, recent_pid=recent_pid)
        if found.status in ("many", "confirm"):
            await self._offer(client, channel, thread_ts, user, place, viewer, found)
            return
        if found.status != "one":
            await self._say(client, channel, thread_ts, user, place, _none_text(f.intent()))
            return
        pid = found.project_ids[0]
        self.recent.put(key, project_id=pid)
        st = ps.collect(self.engine, pid, viewer, brief=True)
        if st is None:
            await self._say(client, channel, thread_ts, user, place, "볼 수 있는 과제를 찾지 못했습니다.")
            return
        name = (f"{st['project_code']} · " if st.get("project_code") else "") + st["project_name"]
        from core.slack_actions import project_link

        link = project_link(self.engine, pid)
        if f.kind == "changes":
            res = fu.changes_since(self.engine, pid, viewer, fu.since_of(f.window))
            await self._say(client, channel, thread_ts, user, place, fu.changes_text(name, res, f.window_label, link))
            return
        text, blocks = self._resolve_offer(pid, name, row, link)
        await self._say(client, channel, thread_ts, user, place, text, blocks)

    def _resolve_offer(self, pid: str, name: str, row: dict[str, Any], link: str) -> tuple[str, list[dict[str, Any]]]:
        """「막힌 것 해소해 줘」: 열린 병목 · 상태 · 담당을 보이고, 해소할 수 있는 사람에게만 [해소 처리](사유를 적는 창)를 단다.
        열린 병목이 없으면 최근 해소 결과만 돌려준다."""
        from core.decision_once import bottleneck_resolved_by, who_did
        from core.slack_actions import BOTTLENECK, can
        from core.slack_blocks import action_value, button

        store = self.engine.bottlenecks
        rows = store.list(project_id=pid)
        open_rows = [r for r in rows if r["status"] != "resolved"]
        blocks: list[dict[str, Any]] = []
        if not open_rows:
            done = sorted((r for r in rows if r["status"] == "resolved"), key=lambda r: r.get("resolved_at") or "", reverse=True)[:3]
            lines = [f"*{fu._esc(name)}*　열린 병목이 없습니다."]
            for r in done:
                by = who_did(bottleneck_resolved_by(self.engine, r))
                lines.append(f"• 해소됨 · {fu._esc(r['title'])}" + (f" — {by}" if by else f" · {fu._clock(r.get('resolved_at', ''))}"))
            return "\n".join(lines), []
        lead = can(self.engine, row, "approve_gates")
        me = (row.get("email") or "").lower()
        head = f"*{fu._esc(name)}*　열린 병목 {len(open_rows)}건. 해소는 사유를 적어야 처리됩니다."
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": head}})
        lines = [head]
        for r in open_rows[:5]:
            owner = (r.get("owner_email") or "").lower()
            owner_name = (self.engine.ops.get_user(owner) or {}).get("display_name") or owner or "담당 미정"
            line = f"• {fu._esc(r['title'])} · {r.get('status_label', '')} · {r.get('d_label', '')} · 담당 {fu._esc(owner_name)}"
            lines.append(line)
            sec: dict[str, Any] = {"type": "section", "text": {"type": "mrkdwn", "text": line}}
            if owner == me or lead:
                sec["accessory"] = button("해소 처리", BOTTLENECK, action_value(id=r["id"]))
            blocks.append(sec)
        if len(open_rows) > 5:
            lines.append(f"외 {len(open_rows) - 5}건")
        if not any("accessory" in b for b in blocks):
            lines.append("해소 처리는 병목 담당자나 팀장이 합니다.")
            blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "해소 처리는 병목 담당자나 팀장이 합니다."}]})
        if link:
            blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"<{link}|대시보드에서 열기>"}]})
        return "\n".join(lines), blocks

    def _decisions(self, viewer: Any, row: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
        """「내가 처리할 거 있어?」: 지금 이 사람이 결정할 수 있는 것만, 웹과 같은 처리 단추로. 볼 수 없는 과제는 건수에도 넣지 않는다."""
        from core import slack_actions as sa

        eng = self.engine
        blocks: list[dict[str, Any]] = []
        lines: list[str] = []
        count = 0

        def add(text: str, elements: list[dict[str, Any]]) -> None:
            nonlocal count
            count += 1
            if count > 8:
                return
            lines.append("• " + text.split("\n", 1)[0])
            blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": sa.escape(sa.summary(text, 2))}})
            if elements:
                blocks.append({"type": "actions", "elements": elements})

        rows = eng.bb.list_project_rows(include_test=False)
        for r in rows:
            project = r["project"]
            pid = project.project_id
            if not viewer.allowed(pid):
                continue
            gate = project.pending_human_gate
            if gate and gate.get("kind") != "stage_input" and sa.can(eng, row, "approve_gates"):
                blocks_g = sa.gate_blocks(eng, pid, gate)
                els = next((b["elements"] for b in blocks_g if b.get("type") == "actions"), [])
                add(sa.gate_text(eng, pid, gate), els)
            store = getattr(eng, "proposals", None)
            if store is not None:
                try:
                    props = store.list(pid, status="open")
                except Exception:  # noqa: BLE001
                    props = []
                for p in props:
                    els = sa.proposal_buttons(eng, p, row)
                    if els:
                        add(sa.proposal_text(eng, p), els)
        me = (row.get("email") or "").lower()
        for item in eng.collab.list_collabs(involving_email=me):
            if not viewer.allowed(item.get("project_id") or ""):
                continue
            role = "assignee" if (item.get("assignee_email") or "").lower() == me else "requester"
            els = sa.collab_buttons(item, role)
            if els:
                add(f"🤝 협조 요청 「{item.get('title', '')}」 · {item.get('status_label', '')}", els)
        for b in eng.bottlenecks.list(statuses=("open", "escalated")):
            if (b.get("owner_email") or "").lower() == me and viewer.allowed(b.get("project_id") or ""):
                add(sa.bottleneck_text(b).replace("병목 담당으로 지정되었습니다", "맡은 병목"),
                    [sa.button("해소 처리", sa.BOTTLENECK, sa.action_value(id=b["id"]), style="primary")])
        if not count:
            return "지금 내가 결정할 일은 없습니다. (승인 대기 · 검토할 제안 · 협조 요청 · 맡은 병목 기준)", []
        head = f"*지금 내가 결정할 일 {count}건*" + (" (앞 8건만 표시)" if count > 8 else "") + "\n같은 일을 웹에서 먼저 처리하면 여기 단추는 지금 상태만 알립니다."
        return head + "\n" + "\n".join(lines), [{"type": "section", "text": {"type": "mrkdwn", "text": head}}, *blocks]

    # ------------------------------------------------------------ 고르기 단추
    async def on_pick(self, ack: Any, body: dict[str, Any], client: Any) -> None:
        await ack()
        user = (body.get("user") or {}).get("id", "")
        value = ((body.get("actions") or [{}])[0].get("value") or "")
        token, _, pid = value.partition("|")
        item = self._picks.get(token)
        if not item or item["expires"] <= time.monotonic():
            channel = (body.get("channel") or {}).get("id", "")
            if channel:
                await self._say(client, channel, "", user, "dm" if channel.startswith("D") else "channel", EXPIRED)
            return
        if item["user"] != user or pid not in item["pids"]:
            return  # 본인이 받은 후보만 고를 수 있다
        row = self.engine.ops.get_user_by_slack(user)
        if not row or not row.get("is_active"):
            return
        viewer = ps.viewer_for_email(self.engine, row["email"], via="slack")
        await self._answer(client, item["channel"], item["thread_ts"], user, item["place"], viewer, pid)

    # ------------------------------------------------------------ 전달
    async def _say(self, client: Any, channel: str, thread_ts: str, user: str, place: str, text: str,
                   blocks: Optional[list[dict[str, Any]]] = None) -> None:
        kw: dict[str, Any] = {"channel": channel, "text": text[:3000]}
        if thread_ts:
            kw["thread_ts"] = thread_ts
        if blocks:
            kw["blocks"] = blocks
        if place == "dm" or channel.startswith("D"):
            await client.chat_postMessage(**kw, unfurl_links=False, unfurl_media=False)
            return
        await client.chat_postEphemeral(user=user, **kw)
