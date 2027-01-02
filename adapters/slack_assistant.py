"""Slack Assistant, 반응 트리거와 개인 App Home."""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from slack_bolt.async_app import AsyncAssistant

from core.change_log import by_ai
from core.worker_hub import ENGINES, ENGINE_SHORT, WorkerError
from .slack_spark import LOCAL_REF, THREAD_LINK, SlackStream, escape, team_summary

LOG = logging.getLogger("rdax.slack.assistant")
PROMPTS = [
    {"title": "스레드 요약", "message": "이 스레드 최근 논의 핵심 요약해줘"},
    {"title": "내 PC 자료 비교", "message": "01_개인작업의 어떤 파일을 지정하면 될지 알려줘"},
    {"title": "문헌·특허 조사", "message": "이 주제 관련 학술 문헌·특허 근거 찾아줘"},
    {"title": "팀 발화 준비", "message": "#Easytem_AX에 공유할 발화 카드를 준비해줘"},
    {"title": "회사 절차 묻기", "message": "절차: 등록된 절차 목록 알려줘"},  # 4.46.0
]
REACTIONS = {"bulb", "pushpin", "rotating_light", "memo"}
NOTIFY_PREFS = "ax_notify_prefs"        # 4.40.0 App Home 알림 수신 설정
MAPPING_REFRESH = "ax_mapping_refresh"  # 4.40.0 App Home 팀원 Slack 연결 점검 (팀장)


@dataclass
class Draft:
    user: str
    text: str
    model: str
    expires: float
    posting: bool = False
    posted: bool = False


def section(text: str, accessory: dict | None = None) -> dict:
    block = {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}
    if accessory:
        block["accessory"] = accessory
    return block


def button(label: str, action: str, value: str) -> dict:
    return {"type": "button", "text": {"type": "plain_text", "text": label},
            "action_id": action, "value": value}


class SlackAssistant:
    def __init__(self, adapter: Any):
        self.adapter = adapter
        self.engine = adapter.engine
        self.bridge = adapter.bridge
        self.spark = adapter.spark
        self.drafts: dict[str, Draft] = {}

    def register(self) -> None:
        app = self.adapter.app
        assistant = AsyncAssistant()

        @assistant.thread_started
        async def thread_started(say: Any, set_suggested_prompts: Any, save_thread_context: Any,
                                 event: dict) -> None:
            await say("팀 스레드 또는 개인 파일을 지정해 아이디어를 검토할 수 있습니다.")
            if (event["assistant_thread"].get("context") or {}).get("channel_id"):
                await save_thread_context()
            await set_suggested_prompts(prompts=PROMPTS)

        @assistant.thread_context_changed
        async def context_changed(event: dict, save_thread_context: Any, set_suggested_prompts: Any) -> None:
            if (event["assistant_thread"].get("context") or {}).get("channel_id"):
                await save_thread_context()
            await set_suggested_prompts(prompts=PROMPTS)

        @assistant.user_message
        async def assistant_message(event: dict, client: Any, get_thread_context: Any) -> None:
            user = event["user"]
            channel = event["channel"]
            thread_ts = event.get("thread_ts") or event["ts"]
            text = (event.get("text") or "").strip()
            project_id = ""
            context = await get_thread_context() or {}
            link = THREAD_LINK.search(text)
            if not await self.bridge.member(user):
                context = {}
                link = None
            if link and link[1] == self.bridge.channel:
                row = await self.adapter.get_thread_message(client, link[1], f"{link[2]}.{link[3]}")
                if row:
                    project_id = f"{link[1]}:{row['thread_ts']}"
            elif context.get("channel_id") == self.bridge.channel:
                original = context.get("thread_ts") or context.get("message_ts")
                row = await self.adapter.get_thread_message(client, self.bridge.channel, original) if original else None
                if row:
                    project_id = f"{self.bridge.channel}:{row['thread_ts']}"
            # 4.82.0 (ADR 082, 5.0 단위 03): 링크 없이 과제명 · 코드로 물은 현황 질문은 공통 현황으로 답한다(모델 0회)
            lookup = getattr(self.adapter, "lookup", None)
            procs = getattr(self.adapter, "procedures", None)
            if (lookup is not None and not LOCAL_REF.fullmatch(text) and not text.startswith("내자료참고")
                    and not (procs is not None and procs.wants(text))):
                intent = lookup.wants(text)
                if intent is not None and await lookup.handle(client, channel=channel, thread_ts=thread_ts, user=user,
                                                              text=text, place="dm", thread_pid=project_id, intent=intent):
                    return
            procedures = getattr(self.adapter, "procedures", None)
            if procedures is not None and not link and procedures.wants(text):
                await procedures.handle(client, channel, thread_ts, user, text, place="dm")  # 4.46.0 절차 질문
                return
            private_ref = LOCAL_REF.fullmatch(text)
            if not private_ref and ("01_개인작업" in text or text.startswith("내자료참고")):
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                              text='파일을 지정해 주세요. 예시: 내자료참고 "폴더/파일.pdf" 팀 스레드와 비교해줘')
                return
            if (link and not project_id) or (not project_id and "스레드" in text and not private_ref):
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                              text="비교할 #Easytem_AX 스레드 메시지 링크를 붙여 주세요.")
                return
            await self.workbench(
                client, channel, thread_ts, user, project_id,
                (private_ref[3] or "팀 자료와 비교해 아이디어를 검토해줘") if private_ref else text,
                private_file=(private_ref[1] or private_ref[2]) if private_ref else "",
                research=not private_ref and ("문헌" in text or "특허" in text),
            )

        app.use(assistant)

        @app.action("v09_share_draft")
        async def share(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            item = self.drafts.get(body["actions"][0]["value"])
            channel = body["channel"]["id"]
            message = body.get("message") or {}
            thread_ts = message.get("thread_ts") or message.get("ts")
            if not item or item.user != user or item.expires <= time.monotonic():
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text="공유할 초안이 만료되었습니다.")
                return
            if item.posted or item.posting:
                return
            item.posting = True
            try:
                if not await self.bridge.member(user):
                    await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                                  text="#Easytem_AX 채널 멤버십을 확인해 주세요.")
                    return
                name = await self.adapter._user_name(client, user)
                text = f"{item.text}\n\n— {name} · {ENGINE_SHORT.get(item.model, item.model)} 구독"
                main = self.bridge.channel
                response = await client.chat_postMessage(channel=main, text=escape(text[:3500]), unfurl_links=False)
                ts = response["ts"]
                item.posted = True
                pid = self.adapter.track_thread(main, ts, item.text)
                await self.adapter.record_activity(client, user, main, "message", "개인 발화 카드 공유", project_id=pid)
                await self.spark.record_card(main, ts, ts, user, item.model, name, text)
                blocks = self.spark.promotion_blocks(pid, ts)
                if blocks:
                    await client.chat_postMessage(channel=main, thread_ts=ts, text="정식 과제로 발의할 수 있습니다.",
                                                  blocks=blocks)
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text="팀 채널에 발화 카드를 공유했습니다.")
            finally:
                item.posting = False

        @app.event("app_home_opened")
        async def open_home(event: dict, client: Any) -> None:
            if event.get("tab") == "home":
                await self.home(client, event["user"])

        @app.action("v09_default_model")
        async def set_model(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self.engine.ops.get_user_by_slack(user)
            value = (body["actions"][0].get("selected_option") or {}).get("value")
            if row and row["is_active"] and (value in ENGINES or value == "auto"):
                self.engine.workers.prefs.put(row["email"], preferred_engine="" if value == "auto" else value)
            await self.home(client, user)

        @app.action(NOTIFY_PREFS)
        async def set_notify_prefs(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self.engine.ops.get_user_by_slack(user)
            if not row or not row["is_active"]:
                return
            chosen = [o.get("value", "") for o in body["actions"][0].get("selected_options") or []]
            self.engine.notices.set_prefs(row["email"], chosen)
            await self.home(client, user)

        @app.action(MAPPING_REFRESH)
        async def refresh_mapping(ack: Any, body: dict, client: Any) -> None:
            await ack()
            await self.home(client, body["user"]["id"])

        @app.action(re.compile(r"^v09_(done|resolve)$"))
        async def complete(ack: Any, body: dict, client: Any) -> None:
            await ack()
            user = body["user"]["id"]
            row = self.engine.ops.get_user_by_slack(user)
            if not row or not row["is_active"]:
                return
            action = body["actions"][0]
            item_id = action["value"]
            if action["action_id"] == "v09_done":
                item = self.engine.ops.get_item(item_id)
                if item and self.owns_milestone(row, user, item):
                    self.engine.ops.upsert_item(item_id=item_id, item_type="milestone", title=item["title"], status="done")
                    self.engine.events.broadcast({"type": "milestones", "project_id": item["project_id"], "message": "일정 완료"})
            else:
                item = self.engine.bottlenecks.get(item_id)
                if (item and item["owner_email"] == row["email"]
                        and item["project_id"] not in self.engine.ops.private_projects()):
                    self.engine.bottlenecks.resolve(item_id, "Slack App Home에서 해소")
                    self.engine.events.broadcast({"type": "bottleneck", "project_id": item["project_id"], "message": "병목 해소"})
                    from core.slack_actions import bottleneck_resolved

                    bottleneck_resolved(self.engine, item, row.get("display_name") or "")  # 4.45.0 담당 DM 도 정리
            await self.home(client, user)

    async def private_mention(self, client: Any, user: str, pid: str, file: str, message: str | None) -> None:
        response = await client.conversations_open(users=[user])
        channel = response["channel"]["id"]
        root = await client.chat_postMessage(channel=channel, text="지정한 개인 자료를 검토합니다.")
        await self.workbench(client, channel, root["ts"], user, pid, message or "팀 자료와 비교 검토해줘", private_file=file)

    async def workbench(self, client: Any, channel: str, thread_ts: str, user: str, project_id: str,
                        instruction: str, *, private_file: str = "", research: bool = False) -> None:
        async def status(value: str) -> None:
            try:
                await client.assistant_threads_setStatus(channel_id=channel, thread_ts=thread_ts, status=value)
            except Exception:
                LOG.debug("Assistant 상태 업데이트 실패", exc_info=True)

        await status("개인 워커를 연결하고 팀 자료를 찾는 중")
        stream = SlackStream(client, channel, thread_ts, user)
        try:
            text, model = await self.spark.generate(
                user=user, project_id=project_id, instruction=instruction[:4000], private_file=private_file,
                private=True, research=research, stream=stream if not private_file else None,
                after_context=lambda: status("답변 작성 중"),
            )
            text = text[:3000]
            now = time.monotonic()
            self.drafts = {k: v for k, v in self.drafts.items() if v.expires > now}
            if len(self.drafts) >= 500:
                self.drafts.pop(next(iter(self.drafts)))
            key = uuid.uuid4().hex
            self.drafts[key] = Draft(user, text, model, now + 1800)
            if self.bridge.channel:
                blocks = [{"type": "actions", "elements": [button("#Easytem_AX에 발화 카드 공유", "v09_share_draft", key)]}]
            else:
                blocks = None
            await stream.finish(text, blocks)
        except WorkerError as exc:
            await stream.finish(f"개인 검토를 완료하지 못했습니다. {exc}")
        finally:
            await status("")

    def owns_milestone(self, row: dict, user: str, item: dict) -> bool:
        if item["item_type"] != "milestone" or item["project_id"] in self.engine.ops.private_projects():
            return False
        return (user in item["attendees"] or row["email"] in item["attendees"] or
                (bool(row["discipline"]) and item["owner_discipline"] == row["discipline"]
                 and item["project_id"] in self.engine.ops.project_ids_for_slack_user(user)))

    async def home(self, client: Any, user: str) -> None:
        row = self.engine.ops.get_user_by_slack(user)
        if not row or not row["is_active"]:
            await client.views_publish(user_id=user, view={"type": "home", "blocks": [
                section("대시보드 사용자 설정에서 Slack 계정을 연결해 주세요."),
            ]})
            return
        email = row["email"]
        hub = self.engine.workers
        worker = hub.status(email)
        conns = hub.connections(email)
        roots = [escape(conn.bridge_root) for conn in conns if conn.bridge_root]
        hosted = getattr(self.engine, "hosted_cli", None)
        hs = hosted.status(email) if hosted is not None else {"profiles": [], "active_label": ""}
        subs = " · ".join(f"{p['short']} {'연결됨' if p['status'] == 'connected' else ('만료됨' if p['status'] == 'expired' else '미연결')}"
                          for p in hs["profiles"])
        if hub.prefs is not None and not hub.prefs.get(email).get("enabled", 1):
            status = "○ 내 AI 구독 사용 꺼짐"
        elif hs.get("active_label"):
            status = f"● 서버 구독 사용 가능 · {hs['active_label']}"
        else:
            status = "○ 서버 구독 사용 불가 (대시보드 [내 AI 연결] 확인)"
        if subs:
            status += f"\n{subs}"
        if worker["online"]:
            status += f"\n고급 PC 워커: ● 연결됨 · {worker['active_label'] or '모델 미등록'}"
        if roots:
            status += f" · {roots[0]}"
        options = [{"text": {"type": "plain_text", "text": "자동"}, "value": "auto"}] + [
            {"text": {"type": "plain_text", "text": ENGINE_SHORT[model]}, "value": model} for model in ENGINES]
        selector = {"type": "static_select", "action_id": "v09_default_model",
                    "placeholder": {"type": "plain_text", "text": "기본 구독 변경"}, "options": options}
        preferred = next((option for option in options if option["value"] == (worker["preferred_engine"] or "auto")), None)
        if preferred:
            selector["initial_option"] = preferred
        today = datetime.now(timezone(timedelta(hours=9))).replace(hour=0, minute=0, second=0, microsecond=0)
        drop_count = self.engine.ax.drop_count(email, today.astimezone(timezone.utc).isoformat())
        is_member = await self.bridge.member(user)
        mirrored_ids = {file_id for conn in conns for file_id in conn.mirrored_ids}
        files = [f for f in self.bridge.catalog() if f["file_id"] in mirrored_ids][-3:] if is_member else []
        blocks = [
            section(f"*내 AI 구독 (GPT · Gemini)*\n{status}", selector),
            section(f"*내 폴더 브릿지*\n오늘 공유 {drop_count}건 · 최근 미러: "
                    + (", ".join(escape(f["name"]) for f in files) or "없음")),
            section("*참여 중인 아이디어 및 정식 과제*"),
        ]
        mine = self.engine.ops.project_ids_for_slack_user(user) - self.engine.ops.private_projects()
        items = []
        try:  # 4.80.0 (ADR 080): 병목 건수는 웹 과제 목록 · 현황 조회와 같은 공통 집계
            from core.project_status import open_bottlenecks, viewer_for_email
            home_viewer, open_map = viewer_for_email(self.engine, email), open_bottlenecks(self.engine)
        except Exception:  # noqa: BLE001
            LOG.warning("App Home 현황 조회 준비 실패", exc_info=True)
            home_viewer, open_map = None, {}
        for pid in sorted(mine, reverse=True):
            meta = self.engine.ax.project_meta(pid)
            if not is_member or not meta or meta.get("main_channel_id") != self.bridge.channel or not meta.get("thread_ts"):
                continue
            project = self.engine.bb.get_project(pid)
            ts = meta["thread_ts"].replace(".", "")
            link = f"https://app.slack.com/archives/{self.bridge.channel}/p{ts}"
            state = {"IDEA": "아이디어", "ACTIVE": "정식 과제", "ARCHIVED": "보관"}.get(meta["lifecycle_stage"], "")
            tail = ""
            if home_viewer is not None and home_viewer.allowed(pid):
                n = len(open_map.get(pid, []))
                tail = f" · 미해결 병목 {n}건" if n else " · 미해결 병목 없음"
            items.append(f"• <{link}|{escape(project.project_name)}> · {state} {meta['project_code']}{tail}")
        blocks.append(section("\n".join(items[:10]) or "참여 중인 #Easytem_AX 스레드가 없습니다."))
        blocks.append(section("*내 담당 일정 및 열린 병목*"))
        for item in [i for i in self.engine.ops.list_items(item_type="milestone", statuses=("open", "in_progress"))
                     if self.owns_milestone(row, user, i)][:6]:
            try:
                delta = (datetime.fromisoformat(item["due_date"]).date() - today.date()).days
                due = "D-day" if delta == 0 else (f"D-{delta}" if delta > 0 else f"D+{-delta}")
            except ValueError:
                due = "일정 미정"
            blocks.append(section(f"{escape(item['title'])} · {due}", button("완료 처리", "v09_done", item["id"])))
        for item in [i for i in self.engine.bottlenecks.list(statuses=("open", "escalated")) if
                     i["owner_email"] == email and i["project_id"] not in self.engine.ops.private_projects()][:6]:
            blocks.append(section(f"{escape(item['title'])} · {item['d_label']}",
                                  button("병목 해소", "v09_resolve", item["id"])))
        weekly = getattr(self.engine, "weekly_flow", None)
        if weekly is not None:  # 4.42.0: 내 주간업무보고 · (팀장) 보고 과제와 담당자
            try:
                blocks.extend(weekly.home_section(row, today.date()))
            except Exception:  # noqa: BLE001
                LOG.warning("주간보고 App Home 구성 실패", exc_info=True)
        helper = getattr(self.engine, "procedure_helper", None)
        if helper is not None:  # 4.46.0: 내가 맡은 절차 문서 · (팀장) 절차와 작성 담당, 등록 요청 · 검토
            try:
                blocks.extend(helper.home_section(row))
            except Exception:  # noqa: BLE001
                LOG.warning("절차 문서 App Home 구성 실패", exc_info=True)
        blocks.extend(self.notify_section(email))
        if row.get("role") == "lead":
            blocks.extend(await self.mapping_section())
        await client.views_publish(user_id=user, view={"type": "home", "blocks": blocks[:100]})

    def notify_section(self, email: str) -> list[dict]:
        """4.40.0: 알림 종류별 수신 설정. 끌 수 없는 종류는 글로만 보인다."""
        prefs = self.engine.notices.prefs(email)
        fixed = ", ".join(p["label"] for p in prefs if p["mandatory"])
        options = [{"text": {"type": "plain_text", "text": p["label"]}, "value": p["kind"]}
                   for p in prefs if not p["mandatory"]]
        box: dict = {"type": "checkboxes", "action_id": NOTIFY_PREFS, "options": options}
        on = [o for o, p in zip(options, [p for p in prefs if not p["mandatory"]]) if p["enabled"]]
        if on:
            box["initial_options"] = on
        policy = self.engine.notices.policy
        return [
            {"type": "divider"},
            section("*Slack 알림 받기*\n"
                    f"늘 받음: {fixed}. 평일 {policy.quiet_start.strftime('%H:%M')}~{policy.quiet_end.strftime('%H:%M')}"
                    f"과 주말 · 공휴일에는 보내지 않고 다음 근무일 {policy.quiet_end.strftime('%H:%M')}에 보냅니다."),
            {"type": "actions", "elements": [box]},
        ]

    async def mapping_section(self) -> list[dict]:
        """4.40.0: 팀장 전용 · 팀원 Slack 연결 점검 (브리핑 · 주간보고 입력 요청을 받을 수 있는지)."""
        from core.slack_mapping import mapping_lines

        try:
            report = await self.adapter.mapping_report()
        except Exception:  # noqa: BLE001
            LOG.warning("Slack 연결 점검 실패", exc_info=True)
            return [section("*팀원 Slack 연결 점검*\n점검하지 못했습니다. 잠시 뒤 다시 열어 주세요.")]
        ch = report["briefing_channel"]
        channel = (f"브리핑 채널 #{escape(ch.get('name', ''))} 준비됨" if ch["ok"]
                   else f"브리핑 채널: {escape(ch.get('reason', '확인 필요'))}")
        lines = "\n".join(escape(x) for x in mapping_lines(report))
        return [
            {"type": "divider"},
            section(f"*팀원 Slack 연결 점검*\n{lines}\n{channel}", button("다시 점검", MAPPING_REFRESH, "1")),
        ]

    async def reaction(self, client: Any, event: dict) -> None:
        item = event.get("item") or {}
        channel, ts = item.get("channel", ""), item.get("ts", "")
        reaction = event.get("reaction", "")
        if (not channel or channel != self.bridge.channel or item.get("type") != "message"
                or reaction not in REACTIONS or event.get("user") == self.adapter.bot_user_id):
            return
        store = self.engine.ax
        row = await self.adapter.get_thread_message(client, channel, ts)
        if not row:
            return
        thread_ts = row["thread_ts"]
        pid = f"{channel}:{thread_ts}"
        if pid in self.engine.ops.private_projects() or not store.claim_slack_reaction(channel, ts, reaction):
            return
        user = event["user"]
        if reaction == "rotating_light":
            reported = await self.adapter.report_bottleneck(client, channel, thread_ts, user, row["text"], project_id=pid)
            if reported is None:
                store.release_slack_reaction(channel, ts, reaction)
            return
        try:
            if reaction == "pushpin":
                text = await team_summary(self.engine, "기술적 결론·수치가 있으면 검토 기준 후보를 한 문장으로 정리한다. "
                                          "근거가 없으면 '근거 부족'만 출력한다.", row["text"])
                if text and text != "근거 부족":
                    with by_ai():
                        self.engine.telemetry.propose_rule("general", text, pid, source_run_id=f"slack:{ts}")
                    self.engine.events.broadcast({"type": "rule", "project_id": pid, "message": "검토 기준 승인 대기"})
                return
            transcript = await self.spark.transcript(pid)
            if reaction == "bulb":
                text = await team_summary(self.engine, "핵심 아이디어, 근거, 위험, 최소 실험안으로 요약한다.", transcript)
                blocks = [section(escape(text))]
                blocks.extend(self.spark.promotion_blocks(pid, thread_ts) or [])
                response = await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=escape(text[:2700]),
                                                         blocks=blocks, unfurl_links=False)
                await self.spark.record_card(channel, thread_ts, response["ts"], user, "", "RD-AX-Lead", text)
                return
            key = (pid, "canvas")
            async with self.bridge._locks.setdefault(key, asyncio.Lock()):
                canvas_id = store.project_meta(pid).get("canvas_id")
                if not canvas_id:
                    text = await team_summary(self.engine, "Canvas에 넣을 논의 요약, 결정 사항, 할 일을 Markdown으로 정리한다.", transcript)
                    title = self.engine.bb.get_project(pid).project_name
                    canvas = await client.canvases_create(title=title, document_content={"type": "markdown", "markdown": text})
                    canvas_id = canvas["canvas_id"]
                    store.set_canvas(pid, canvas_id)
                await client.canvases_access_set(canvas_id=canvas_id, channel_ids=[channel], access_level="write")
                url = f"https://app.slack.com/docs/{event.get('user_team') or self.adapter.team_id}/{canvas_id}"
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"<{url}|논의 Canvas 열기>")
                self.engine.events.broadcast({"type": "project", "project_id": pid, "message": "Slack Canvas 생성"})
        except Exception:
            store.release_slack_reaction(channel, ts, reaction)
            LOG.warning("Slack 반응 처리 실패 (%s, %s)", pid, reaction, exc_info=True)
