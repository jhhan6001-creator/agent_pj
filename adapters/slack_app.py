"""Slack Bolt Socket Mode 어댑터 (명세서 5.7).

매핑: Slack Channel = ProjectSpace(project_id), Slack Thread = TaskThread(thread_id), User = Actor
- app_mention → IncomingEvent 로 변환해 엔진 실행
- 첨부 파일은 workspace/{project_id}/inputs/ 로 내려받아 경로 전달
- 실행 중 진행 메시지를 하나의 스레드 메시지에 누적 업데이트
- HumanGate 시 SummaryCard 요약 + 버튼 3종 (gate_approve / gate_revise / gate_view)
"""
from __future__ import annotations

import json
import logging
import re
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

import httpx

from core.blackboard import safe_name
from core.config import Settings
from core.engine import Engine, EngineResult, format_result
from core.schemas import Actor, IncomingEvent

log = logging.getLogger("rdax.slack")

_MENTION = re.compile(r"<@[A-Z0-9]+>")
_SECTION_LIMIT = 2900
_PROGRESS_LINES = 15


def clean_text(text: str) -> str:
    return _MENTION.sub("", text or "").strip()


PPTX_TITLE = "경영진 보고용 선행과제 기획안 초안"


def gate_blocks(result: EngineResult) -> list[dict[str, Any]]:
    """HumanGate 메시지용 Block Kit (요약 + 버튼 3종)."""
    approve_label = "✅ 승인 및 PPT 생성" if (result.gate or {}).get("kind") == "ppt_approval" else "✅ 승인 및 다음단계"
    value = json.dumps({"project_id": result.project_id, "thread_id": result.thread_id})
    text = format_result(result)
    if len(text) > _SECTION_LIMIT:
        text = text[:_SECTION_LIMIT] + "\n…(생략, 전체는 산출물 경로 확인)"
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": text}},
        {
            "type": "actions",
            "block_id": "human_gate",
            "elements": [
                {"type": "button", "action_id": "gate_approve", "style": "primary", "value": value,
                 "text": {"type": "plain_text", "text": approve_label, "emoji": True}},
                {"type": "button", "action_id": "gate_revise", "value": value,
                 "text": {"type": "plain_text", "text": "✏️ 조건 수정 / 피드백", "emoji": True}},
                {"type": "button", "action_id": "gate_view", "value": value,
                 "text": {"type": "plain_text", "text": "📄 전체 산출물 경로 확인", "emoji": True}},
            ],
        },
    ]


class _Progress:
    """하나의 스레드 메시지를 진행 로그로 계속 업데이트한다."""

    def __init__(self, client: Any, channel: str, thread_ts: str):
        self.client = client
        self.channel = channel
        self.thread_ts = thread_ts
        self.ts: Optional[str] = None
        self.lines: list[str] = []

    async def __call__(self, msg: str) -> None:
        self.lines.append(msg)
        text = "\n".join(self.lines[-_PROGRESS_LINES:])
        if self.ts is None:
            resp = await self.client.chat_postMessage(channel=self.channel, thread_ts=self.thread_ts, text=text)
            self.ts = resp["ts"]
        else:
            await self.client.chat_update(channel=self.channel, ts=self.ts, text=text)


class _Dedup:
    def __init__(self, size: int = 500):
        self._seen: OrderedDict[str, None] = OrderedDict()
        self.size = size

    def seen(self, key: str) -> bool:
        if key in self._seen:
            return True
        self._seen[key] = None
        if len(self._seen) > self.size:
            self._seen.popitem(last=False)
        return False


class SlackAdapter:
    def __init__(self, settings: Settings, engine: Optional[Engine] = None):
        if not settings.slack_bot_token or not settings.slack_app_token:
            raise RuntimeError("SLACK_BOT_TOKEN / SLACK_APP_TOKEN 이 .env 에 필요합니다.")
        from slack_bolt.async_app import AsyncApp

        self.settings = settings
        self.engine = engine or Engine(settings)
        self.app = AsyncApp(token=settings.slack_bot_token)
        self._dedup = _Dedup()
        self._register()

    # ------------------------------------------------------------ 첨부 파일
    async def download_files(self, project_id: str, files: list[dict[str, Any]]) -> list[str]:
        if not files:
            return []
        target = self.engine.bb.inputs_dir(project_id)
        paths: list[str] = []
        headers = {"Authorization": f"Bearer {self.settings.slack_bot_token}"}
        async with httpx.AsyncClient(follow_redirects=True, timeout=60) as http:
            for f in files:
                url = f.get("url_private_download") or f.get("url_private")
                if not url:
                    continue
                name = safe_name(f"{f.get('id', 'file')}_{f.get('name', 'attachment')}")
                try:
                    resp = await http.get(url, headers=headers)
                    resp.raise_for_status()
                    path = Path(target) / name
                    path.write_bytes(resp.content)
                    paths.append(str(path))
                except httpx.HTTPError:
                    log.warning("첨부 다운로드 실패: %s", f.get("name"), exc_info=True)
        return paths

    # ------------------------------------------------------------ 결과 게시
    async def post_result(self, client: Any, channel: str, thread_ts: str, result: EngineResult) -> None:
        if result.kind == "gate":
            await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                          text=result.message, blocks=gate_blocks(result))
        else:
            text = format_result(result)
            for i in range(0, len(text), 3500):  # Slack 메시지 길이 제한 대비 분할
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=text[i:i + 3500])
        await self.upload_files(client, channel, thread_ts, result.files)

    async def upload_files(self, client: Any, channel: str, thread_ts: str, files: list[str]) -> None:
        """생성된 .pptx 등을 스레드에 직접 업로드 (files:write 권한 필요)."""
        for path in files:
            p = Path(path)
            if not p.exists():
                continue
            try:
                await client.files_upload_v2(
                    channel=channel, thread_ts=thread_ts, file=str(p), filename=p.name,
                    title=PPTX_TITLE if p.suffix.lower() == ".pptx" else p.name,
                )
            except Exception as exc:  # noqa: BLE001
                log.exception("파일 업로드 실패: %s", p)
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                              text=f"❌ 파일 업로드 실패({exc}). 로컬 경로: {p}")

    # ------------------------------------------------------------ 핸들러
    def _register(self) -> None:
        app = self.app

        @app.event("app_mention")
        async def on_mention(event: dict[str, Any], client: Any) -> None:
            key = event.get("client_msg_id") or f"{event.get('channel')}:{event.get('ts')}"
            if self._dedup.seen(key):
                return
            channel = event["channel"]
            thread_ts = event.get("thread_ts") or event["ts"]
            user = event.get("user", "unknown")
            message = clean_text(event.get("text", ""))
            if not message and not event.get("files"):
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text="무엇을 도와드릴까요?")
                return
            try:
                await client.reactions_add(channel=channel, timestamp=event["ts"], name="eyes")
            except Exception:  # noqa: BLE001  반응 실패는 무시
                pass

            attachments = await self.download_files(channel, event.get("files", []))
            progress = _Progress(client, channel, thread_ts)
            if attachments:  # PDF/PPTX 는 프로젝트 지식창고에 자동 등록
                await self.engine.ingest_attachments(channel, attachments, progress)
                if not message:
                    return
            incoming = IncomingEvent(
                event_id=f"slack_{channel}_{event['ts']}",
                project_id=channel,
                thread_id=thread_ts,
                source="slack",
                actor=Actor(id=f"slack_{user}", name=user, role="lead"),
                message=message or "(첨부 파일 검토 요청)",
                attachments=attachments,
            )
            try:
                result = await self.engine.handle_event(incoming, progress)
            except Exception as exc:  # noqa: BLE001
                log.exception("엔진 실행 실패")
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"❌ 오류: {exc}")
                return
            await self.post_result(client, channel, thread_ts, result)

        async def _gate_action(action: str, ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            value = json.loads(body["actions"][0]["value"])
            project_id, thread_ts = value["project_id"], value["thread_id"]
            channel = body.get("channel", {}).get("id", project_id)
            user = body.get("user", {}).get("id", "")
            label = {"approve": "✅ 승인", "revise": "✏️ 수정 요청", "view": "📄 산출물 확인"}[action]

            if action != "view":  # 중복 클릭 방지: 버튼 제거
                msg = body.get("message", {})
                try:
                    await client.chat_update(channel=channel, ts=msg.get("ts"),
                                             text=f"{msg.get('text', '')}\n→ {label} (<@{user}>)", blocks=[])
                except Exception:  # noqa: BLE001
                    log.warning("게이트 메시지 업데이트 실패", exc_info=True)

            progress = _Progress(client, channel, thread_ts)
            result = await self.engine.resume(project_id, action, on_progress=progress)  # type: ignore[arg-type]
            if action == "revise" and result.kind == "info":
                result.message = "✏️ 수정 조건이나 피드백을 이 스레드에 봇을 멘션해서 입력해 주세요. (예: @RD-AX-Lead 예산을 1500만원으로 줄여줘)"
            await self.post_result(client, channel, thread_ts, result)

        @app.action("gate_approve")
        async def on_approve(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _gate_action("approve", ack, body, client)

        @app.action("gate_revise")
        async def on_revise(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _gate_action("revise", ack, body, client)

        @app.action("gate_view")
        async def on_view(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _gate_action("view", ack, body, client)

    async def start(self) -> None:
        from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler

        auth = await self.app.client.auth_test()
        log.info("Slack 연결: workspace=%s bot=%s", auth.get("team"), auth.get("user"))
        handler = AsyncSocketModeHandler(self.app, self.settings.slack_app_token)
        await handler.start_async()
