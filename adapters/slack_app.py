"""Slack Bolt Socket Mode 어댑터 (명세서 5.7).

매핑: Slack Channel = ProjectSpace(project_id), Slack Thread = TaskThread(thread_id), User = Actor
- app_mention → IncomingEvent 로 변환해 엔진 실행
- 첨부 파일은 workspace/{project_id}/inputs/ 로 내려받아 경로 전달
- 실행 중 진행 메시지를 하나의 스레드 메시지에 누적 업데이트
- HumanGate 시 SummaryCard 요약 + 버튼 3종 (gate_approve / gate_revise / gate_view)
- v0.3: PPT 완료 후 다음 단계 버튼 (start_stage2 / start_tradeoff) → 모달 입력 → Stage 2 WBS 엑셀 / 영향도 보고서
        모달을 열 수 없으면 스레드 입력 대기로 대체
"""
from __future__ import annotations

import json
import logging
import re
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

import httpx
from slack_sdk.errors import SlackApiError

from core import deep_links
from core.versions import CURRENT
from core.blackboard import safe_upload_name
from core import decision_once
from core.change_log import acting, by_ai, derived, set_who
from core.config import Settings
from core.engine import PROMOTE, STAGE2, STAGE_LABELS, TRADEOFF, Engine, EngineResult, format_result
from core.schemas import Actor, IncomingEvent

from .slack_bridge import TS, SlackBridge
from .slack_spark import LOCAL_REF, SPARK, THREAD_LINK, SlackSpark
from core.slack_ingest import extract_technical_urls
from core.urgent_tasks import urgent_task_blocks
from core.slack_blocks import OPEN_LINK

log = logging.getLogger("rdax.slack")

_MENTION = re.compile(r"<@[A-Z0-9]+>")
_SECTION_LIMIT = 2900
_PROGRESS_LINES = 15


PROMOTE_WORDS = re.compile(r"정식\s*(?:과제|프로젝트)\s*(?:등록|발의)")
SUMMARY_WORDS = re.compile(r"^\s*(요약|정리|summary)(\s|$|해|좀)", re.I)
# v0.85: `@봇 병목 보고: 기구개발팀 도면 전달 지연으로 …`
BOTTLENECK_WORDS = re.compile(r"^\s*(?:병목|지연|블로커|blocker)\s*(?:·\s*지연\s*)?(?:보고|등록)?\s*[:：]", re.I)
# Engine 2.7: `@봇 긴급업무: 이번주 금요일까지 …` 또는 `#긴급업무` 전용 채널 메시지
URGENT_WORDS = re.compile(r"^\s*(?:긴급업무|긴급지시|대표님\s*긴급지시)\s*[:：\-]\s*(.+)", re.I | re.S)
INGESTABLE_SUFFIXES = (".pdf", ".pptx", ".png", ".jpg", ".jpeg", ".csv", ".md", ".txt", ".xlsx", ".docx")


def bottleneck_blocks(row: dict[str, Any], public_url: str = "") -> list[dict[str, Any]]:
    """병목·지연 등록 확인 카드 (+ 팀장 개입 요청 / 해소 처리 버튼)."""
    exp = row.get("expected_resolve_date") or "미정"
    fields = [
        {"type": "mrkdwn", "text": f"*분류*\n{row.get('category_label', '')}"},
        {"type": "mrkdwn", "text": f"*관련 부서·업체*\n{row.get('counterparty') or '-'}"},
        {"type": "mrkdwn", "text": f"*해소 예정일*\n{exp}"},
        {"type": "mrkdwn", "text": f"*지연 경과*\n{row.get('d_label', 'D+0')} · {row.get('status_label', '')}"},
    ]
    blocks: list[dict[str, Any]] = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*병목·지연 등록됨* — {row.get('title', '')}"}},
        {"type": "section", "fields": fields},
    ]
    if row.get("impact_summary"):
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"영향: {row['impact_summary'][:280]}"}]})
    if row.get("status") != "resolved":
        elements = [
            {"type": "button", "action_id": "bottleneck_resolve", "text": {"type": "plain_text", "text": "병목 해소 처리"},
             "style": "primary", "value": row["id"]},
        ]
        if row.get("status") != "escalated":
            elements.append({"type": "button", "action_id": "bottleneck_escalate",
                             "text": {"type": "plain_text", "text": "팀장 개입 요청"}, "value": row["id"]})
        link = deep_links.calendar(public_url, str(row.get("id") or ""), str(row.get("reported_date") or ""))
        if link:  # 4.52.0: 달력 첫 화면이 아니라 그 병목의 일정 시트로
            elements.append({"type": "button", "action_id": "bottleneck_view", "text": {"type": "plain_text", "text": "달력에서 보기"},
                             "url": link})
        blocks.append({"type": "actions", "elements": elements})
    else:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"해소됨 · {row.get('resolution_note') or ''}"}]})
    return blocks


def clean_text(text: str) -> str:
    return _MENTION.sub("", text or "").strip()


PPTX_TITLE = "결과 PPT (선행과제 기획안 초안)"


def gate_blocks(result: EngineResult, public_url: str = "") -> list[dict[str, Any]]:
    """HumanGate 메시지용 Block Kit (요약 + 버튼 3종)."""
    approve_label = "✅ 승인 및 PPT 생성" if (result.gate or {}).get("kind") == "ppt_approval" else "✅ 승인 및 다음단계"
    value = json.dumps({"project_id": result.project_id, "thread_id": result.thread_id,
                        "g": decision_once.gate_token(result.gate)})  # 5.0 단위 16: 어느 게이트의 단추인지
    text = format_result(result)
    if len(text) > _SECTION_LIMIT:
        text = text[:_SECTION_LIMIT] + "\n…(생략, 전체는 산출물 경로 확인)"
    blocks: list[dict[str, Any]] = [{"type": "section", "text": {"type": "mrkdwn", "text": text}}]
    link = deep_links.project(public_url, result.project_id) or deep_links.home(public_url)
    if link:  # v0.62.1 바로가기 · 4.52.0: 첫 화면이 아니라 그 과제 화면으로 (Cloudflare Access 로그인 후 열림)
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
                       f"🖥️ <{link}|AX 과제 화면에서 산출물·슬라이드 미리보기>"}]})
    return blocks + [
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


FILE_TITLES = {".pptx": PPTX_TITLE, ".xlsx": "프로토타입 WBS 간트차트", ".md": "상세 보고서"}
MODAL_CALLBACK = {STAGE2: "stage2_modal", TRADEOFF: "tradeoff_modal"}


def stage_blocks(result: EngineResult) -> list[dict[str, Any]]:
    """다음 단계 버튼 (Stage 2 / 트레이드오프)."""
    value = json.dumps({"project_id": result.project_id, "thread_id": result.thread_id})
    elements = []
    for action in result.next_actions:
        if action not in STAGE_LABELS:
            continue
        btn: dict[str, Any] = {"type": "button", "action_id": action, "value": value,
                               "text": {"type": "plain_text", "text": STAGE_LABELS[action], "emoji": True}}
        if action in (STAGE2, PROMOTE):
            btn["style"] = "primary"
        elements.append(btn)
    if not elements:
        return []
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": "*다음 단계를 선택하세요.*"}},
        {"type": "actions", "block_id": "next_stage", "elements": elements},
    ]


def stage_modal(stage: str, meta: dict[str, Any]) -> dict[str, Any]:
    """Stage 2 피드백 / 사양 변경 조건 입력 모달."""
    if stage == TRADEOFF:
        title, label, hint, optional = ("영향도 분석", "변경할 사양/조건",
                                        "예: 배터리를 2000mAh → 1200mAh 로 줄이고 무게 150g 이하", False)
        block_id = "change"
    else:
        title, label, hint, optional = ("Stage 2 시작", "경영진 피드백 (예산·일정·조건)",
                                        "예: 예산 500만 원 이내로 줄이고 6주 내 시연", True)
        block_id = "feedback"
    return {
        "type": "modal",
        "callback_id": MODAL_CALLBACK[stage],
        "private_metadata": json.dumps(meta),
        "title": {"type": "plain_text", "text": title},
        "submit": {"type": "plain_text", "text": "실행"},
        "close": {"type": "plain_text", "text": "취소"},
        "blocks": [{
            "type": "input", "block_id": block_id, "optional": optional,
            "label": {"type": "plain_text", "text": label},
            "element": {"type": "plain_text_input", "action_id": "value", "multiline": True,
                        "placeholder": {"type": "plain_text", "text": hint}},
        }],
    }


PROMOTE_CALLBACK = "promote_modal"


def promote_modal(meta: dict[str, Any], recommended: str = "") -> dict[str, Any]:
    """v0.7: 정식 과제 발의 모달 — 트랙 확정."""
    from core.tracks import TRACKS, get_track

    options = [{"text": {"type": "plain_text", "text": t.name[:75]}, "value": t.track_type,
                "description": {"type": "plain_text", "text": f"예: {t.example}"[:75]}} for t in TRACKS.values()]
    rec = get_track(recommended)
    initial = next(o for o in options if o["value"] == rec.track_type)
    return {
        "type": "modal", "callback_id": PROMOTE_CALLBACK, "private_metadata": json.dumps(meta),
        "title": {"type": "plain_text", "text": "정식 과제 발의"},
        "submit": {"type": "plain_text", "text": "발의"}, "close": {"type": "plain_text", "text": "취소"},
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text":
                "개요서의 추천 트랙을 확인하고 발의하세요. 발의하면 과제 코드가 붙고, 트랙에 맞는 단계만 실행되며 "
                "심층리서치(Lead + 서브에이전트, 근거 등급)가 바로 시작됩니다."}},
            {"type": "input", "block_id": "track", "label": {"type": "plain_text", "text": "과제 트랙"},
             "element": {"type": "static_select", "action_id": "value", "options": options,
                         "initial_option": initial}},
        ],
    }


def modal_select(view: dict[str, Any], block_id: str) -> str:
    try:
        return ((view["state"]["values"][block_id]["value"].get("selected_option") or {}).get("value") or "").strip()
    except (KeyError, TypeError, AttributeError):
        return ""


def modal_value(view: dict[str, Any], block_id: str) -> str:
    try:
        return (view["state"]["values"][block_id]["value"].get("value") or "").strip()
    except (KeyError, TypeError, AttributeError):
        return ""


def progress_blocks(text: str, project_id: str, thread_ts: str, running: bool = True) -> list[dict[str, Any]]:
    """v0.61: 진행 로그 + [⏹ 작업 중단] 버튼."""
    blocks: list[dict[str, Any]] = [{"type": "section", "text": {"type": "mrkdwn", "text": text[:_SECTION_LIMIT] or "…"}}]
    if running:
        value = json.dumps({"project_id": project_id, "thread_id": thread_ts})
        blocks.append({"type": "actions", "block_id": "run_control", "elements": [
            {"type": "button", "action_id": "run_cancel", "style": "danger", "value": value,
             "text": {"type": "plain_text", "text": "⏹ 작업 중단", "emoji": True},
             "confirm": {"title": {"type": "plain_text", "text": "작업 중단"},
                         "text": {"type": "mrkdwn", "text": "실행 중인 에이전트를 멈출까요? 이미 끝난 단계 결과는 남습니다."},
                         "confirm": {"type": "plain_text", "text": "중단"},
                         "deny": {"type": "plain_text", "text": "계속 진행"}}},
        ]})
    return blocks


def retry_blocks(result: EngineResult) -> list[dict[str, Any]]:
    """v0.61: 실패·중단·비용 차단 결과에 [🔄 이 단계부터 재시도] 버튼."""
    if result.kind not in ("error", "cancelled", "blocked") or not result.run_id:
        return []
    value = json.dumps({"project_id": result.project_id, "thread_id": result.thread_id, "run_id": result.run_id})
    label = "🔄 이 단계부터 재시도" if result.kind == "error" else "🔄 남은 단계 이어서 실행"
    return [{"type": "actions", "block_id": "run_retry", "elements": [
        {"type": "button", "action_id": "run_retry", "style": "primary", "value": value,
         "text": {"type": "plain_text", "text": label, "emoji": True}}]}]


class _Progress:
    """하나의 스레드 메시지를 진행 로그로 계속 업데이트한다. v0.61: [⏹ 작업 중단] 버튼 포함."""

    def __init__(self, client: Any, channel: str, thread_ts: str, registry: Optional[dict[tuple[str, str], Any]] = None):
        self.client = client
        self.channel = channel
        self.thread_ts = thread_ts
        self.ts: Optional[str] = None
        self.lines: list[str] = []
        self.closed = False
        self._registry = registry

    def _text(self) -> str:
        return "\n".join(self.lines[-_PROGRESS_LINES:])

    async def __call__(self, msg: str) -> None:
        self.lines.append(msg)
        text = self._text()
        blocks = progress_blocks(text, self.channel, self.thread_ts, running=not self.closed)
        if self.ts is None:
            resp = await self.client.chat_postMessage(channel=self.channel, thread_ts=self.thread_ts, text=text,
                                                      blocks=blocks)
            self.ts = resp["ts"]
            if self._registry is not None:
                self._registry[(self.channel, self.thread_ts)] = self
        else:
            await self.client.chat_update(channel=self.channel, ts=self.ts, text=text, blocks=blocks)

    async def close(self) -> None:
        """실행이 끝나면 중단 버튼을 지운다."""
        if self.closed:
            return
        self.closed = True
        if self._registry is not None and self._registry.get((self.channel, self.thread_ts)) is self:
            self._registry.pop((self.channel, self.thread_ts), None)
        if self.ts is None:
            return
        try:
            text = self._text()
            await self.client.chat_update(channel=self.channel, ts=self.ts, text=text,
                                          blocks=progress_blocks(text, self.channel, self.thread_ts, running=False))
        except Exception:  # noqa: BLE001
            log.debug("진행 메시지 정리 실패", exc_info=True)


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
        @self.app.middleware
        async def check_account(context, next):
            from slack_bolt.response import BoltResponse

            user_id = context.get("user_id")
            if not self.engine.ops.slack_allowed(user_id or ""):
                return BoltResponse(status=200, body="")
            set_who(via="slack", slack_user_id=user_id or "")  # 4.29.0 변경 이력의 행위자 (버튼 · 글 · 이모지를 누른 사람)
            return await next()

        self._dedup = _Dedup()
        # v0.6: Team Pulse (팀원 활동 수집)
        self.bot_user_id = ""
        self.team_id = ""
        self._user_names: dict[str, str] = {}
        self._channel_names: dict[str, str] = {}
        self._urgent_channel_id: str = settings.slack_urgent_channel_id
        self._progress_msgs: dict[tuple[str, str], _Progress] = {}  # v0.61: 중단 버튼이 달린 진행 메시지
        self.engine.alert_fn = self.alert_leads  # v0.61: 일일 비용 차단기 → 팀장 DM
        self.engine.dm_sender = self.dm_blocks   # 4.40.0: 개인 DM 정책 대기열이 이 함수로 보낸다
        self.engine.channel_poster = self.post_channel  # 4.41.0: 아침 브리핑 전용 채널 게시
        self.engine.file_sender = self.dm_file  # 4.44.0: 주간보고 초안 파일을 팀장 DM 에
        self.engine.message_updater = self.update_message  # 4.45.0: 처리된 DM 을 결과로 고친다
        self.bridge = SlackBridge(self)
        self.spark = SlackSpark(self)
        self._register()
        from .slack_assistant import SlackAssistant
        self.assistant = SlackAssistant(self)
        self.assistant.register()
        from .slack_briefing import SlackBriefing
        self.briefing = SlackBriefing(self)  # 4.41.0: 브리핑 DM 의 완료 처리 · 기한 미루기
        self.briefing.register()
        from .slack_weekly import SlackWeekly
        self.weekly = SlackWeekly(self)  # 4.42.0: 주간업무보고 입력 · 과제 담당 지정
        self.weekly.register()
        from .slack_actions import SlackActions
        self.actions = SlackActions(self)  # 4.45.0: 승인 · 협조 요청 · 병목 DM 처리 버튼
        self.actions.register()
        from .slack_procedures import SlackProcedures
        self.procedures = SlackProcedures(self)  # 4.46.0: @AX 프로세스 도우미 (절차 질의 · 절차 문서 관리)
        self.procedures.register()

    def _progress(self, client: Any, channel: str, thread_ts: str) -> "_Progress":
        return _Progress(client, channel, thread_ts, self._progress_msgs)

    async def _close_progress(self, channel: str, thread_ts: str) -> None:
        prog = self._progress_msgs.get((channel, thread_ts))
        if prog is not None:
            await prog.close()

    # ------------------------------------------------------------ v0.61: 팀장 DM (비용 차단기 경고)
    def lead_user_ids(self) -> list[str]:
        if self.engine.ops.approval_required():
            return [u["slack_user_id"] for u in self.engine.ops.list_users()
                    if u["role"] == "lead" and u["is_active"] and u["slack_user_id"]]
        ids = list(self.settings.lead_slack_user_ids)
        try:
            ids += [u["slack_user_id"] for u in self.engine.ops.list_users()
                    if u.get("role") == "lead" and u.get("is_active") and u.get("slack_user_id")]
        except Exception:  # noqa: BLE001
            pass
        return list(dict.fromkeys(ids))

    async def dm_user(self, slack_user_id: str, text: str) -> bool:
        """3.5.0: 협조 요청 같은 개인 알림을 그 팀원에게 봇 DM 으로 보낸다 (chat:write). 실패해도 웹 알림은 남는다."""
        if not slack_user_id:
            return False
        try:
            await self.app.client.chat_postMessage(channel=slack_user_id, text=text)
            return True
        except Exception:  # noqa: BLE001
            log.warning("팀원 DM 실패: %s", slack_user_id, exc_info=True)
            return False

    async def dm_blocks(self, slack_user_id: str, text: str, blocks: Optional[list[dict[str, Any]]] = None
                        ) -> dict[str, Any]:
        """4.40.0: 블록(버튼)이 붙은 DM. 보낸 채널 · ts 를 돌려줘 처리 결과로 메시지를 고칠 수 있게 한다."""
        if not slack_user_id:
            return {"ok": False, "error": "Slack 미연결"}
        try:
            resp = await self.app.client.chat_postMessage(channel=slack_user_id, text=text[:3000], blocks=blocks,
                                                          unfurl_links=False, unfurl_media=False)
            return {"ok": True, "channel": resp.get("channel", ""), "ts": resp.get("ts", "")}
        except Exception as exc:  # noqa: BLE001
            log.warning("팀원 DM 실패: %s", slack_user_id, exc_info=True)
            return {"ok": False, "error": str(exc)[:300] or exc.__class__.__name__}

    async def post_channel(self, channel: str, text: str, blocks: Optional[list[dict[str, Any]]] = None
                           ) -> dict[str, Any]:
        """4.41.0: 브리핑 전용 채널 게시. 외부와 공유된 채널이나 봇이 없는 채널에는 올리지 않는다."""
        status = await self.channel_status(channel)
        if not status["ok"]:
            return {"ok": False, "error": status.get("reason", "채널 확인 필요")}
        try:
            resp = await self.app.client.chat_postMessage(channel=channel, text=text[:3000], blocks=blocks,
                                                          unfurl_links=False, unfurl_media=False)
            return {"ok": True, "channel": resp.get("channel", channel), "ts": resp.get("ts", "")}
        except Exception as exc:  # noqa: BLE001
            log.warning("브리핑 채널 게시 실패: %s", channel, exc_info=True)
            return {"ok": False, "error": str(exc)[:300] or exc.__class__.__name__}

    async def dm_file(self, slack_user_id: str, path: Path, filename: str, note: str = "") -> dict[str, Any]:
        """4.44.0: 개인 DM 에 파일 하나를 올린다 (files:write)."""
        try:
            opened = await self.app.client.conversations_open(users=slack_user_id)
            channel = opened["channel"]["id"]
            await self.app.client.files_upload_v2(channel=channel, file=str(path), filename=filename, title=filename,
                                                  initial_comment=note[:3000] if note else None)
            return {"ok": True, "channel": channel}
        except Exception as exc:  # noqa: BLE001
            log.warning("DM 파일 업로드 실패: %s", filename, exc_info=True)
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}

    async def fetch_file(self, file: dict[str, Any], max_bytes: int) -> tuple[str, bytes]:
        """4.44.0: Slack 창(file_input)으로 받은 파일 한 개를 내려받는다 (files:read)."""
        info = file
        if not (file.get("url_private_download") or file.get("url_private")):
            info = (await self.app.client.files_info(file=file["id"]))["file"]
        if int(info.get("size") or 0) > max_bytes:
            raise ValueError("파일이 너무 큽니다.")
        url = info.get("url_private_download") or info.get("url_private")
        headers = {"Authorization": f"Bearer {self.settings.slack_bot_token}"}
        async with httpx.AsyncClient(follow_redirects=True, timeout=60) as http:
            resp = await http.get(url, headers=headers)
            resp.raise_for_status()
        if len(resp.content) > max_bytes:
            raise ValueError("파일이 너무 큽니다.")
        return info.get("name") or "양식.pptx", resp.content

    async def update_message(self, channel: str, ts: str, text: str,
                             blocks: Optional[list[dict[str, Any]]] = None) -> bool:
        """4.40.0: 처리된 알림을 「처리 완료」로 고치고 버튼을 없앤다 (웹에서 처리해도 같은 메시지를 고친다)."""
        if not channel or not ts:
            return False
        try:
            await self.app.client.chat_update(channel=channel, ts=ts, text=text[:3000], blocks=blocks)
            return True
        except Exception:  # noqa: BLE001
            log.warning("Slack 메시지 갱신 실패: %s %s", channel, ts, exc_info=True)
            return False

    async def workspace_members(self) -> Optional[list[dict[str, Any]]]:
        """4.40.0 매핑 점검용 멤버 목록. 읽지 못하면 None."""
        out: list[dict[str, Any]] = []
        cursor = None
        try:
            while True:
                resp = await self.app.client.users_list(limit=200, cursor=cursor)
                for u in resp.get("members") or []:
                    prof = u.get("profile") or {}
                    out.append({"slack_user_id": u.get("id") or "",
                                "display_name": prof.get("display_name") or prof.get("real_name") or u.get("name") or "",
                                "email": prof.get("email") or "",
                                "is_bot": bool(u.get("is_bot") or u.get("id") == "USLACKBOT"),
                                "deleted": bool(u.get("deleted")),
                                "is_restricted": bool(u.get("is_restricted") or u.get("is_ultra_restricted")
                                                      or u.get("is_stranger"))})
                cursor = (resp.get("response_metadata") or {}).get("next_cursor")
                if not cursor:
                    return out
        except Exception:  # noqa: BLE001
            log.warning("Slack 멤버 목록 조회 실패", exc_info=True)
            return None

    async def channel_status(self, channel_id: str) -> dict[str, Any]:
        """4.40.0: 브리핑 전용 채널이 있는지, 봇이 들어가 있는지, 외부인(Slack Connect)이 있는 채널인지."""
        if not channel_id:
            return {"configured": False, "ok": False, "reason": "SLACK_BRIEFING_CHANNEL_ID 미설정"}
        try:
            info = (await self.app.client.conversations_info(channel=channel_id)).get("channel") or {}
        except Exception as exc:  # noqa: BLE001
            return {"configured": True, "ok": False, "reason": f"채널을 읽지 못함: {str(exc)[:120]}"}
        shared = bool(info.get("is_ext_shared") or info.get("is_shared") or info.get("is_org_shared"))
        member = bool(info.get("is_member"))
        reason = "" if member and not shared else ("외부와 공유된 채널에는 발송하지 않음" if shared else "봇이 채널에 없음 (/invite 필요)")
        return {"configured": True, "ok": member and not shared, "name": info.get("name", ""), "is_member": member,
                "shared": shared, "reason": reason}

    async def mapping_report(self) -> dict[str, Any]:
        from core.slack_mapping import build_mapping_report

        report = build_mapping_report(self.engine.ops.list_users(), await self.workspace_members())
        report["briefing_channel"] = await self.channel_status(self.settings.slack_briefing_channel_id)
        return report

    async def alert_leads(self, project_id: str, thread_id: str, text: str) -> None:
        client = self.app.client
        sent = False
        for uid in self.lead_user_ids():
            try:
                await client.chat_postMessage(channel=uid, text=text)  # 봇 DM (chat:write)
                sent = True
            except Exception:  # noqa: BLE001
                log.warning("팀장 DM 실패: %s", uid, exc_info=True)
        if not sent and self.can_notify(project_id, thread_id or "x"):
            try:  # 팀장 Slack ID 를 모르면 요청이 들어온 채널 스레드에 남긴다
                await self.notify(project_id, thread_id, text)
            except Exception:  # noqa: BLE001
                log.warning("비용 경고 채널 전송 실패", exc_info=True)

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
                original = f.get("name") or "attachment"
                name = safe_upload_name(original)  # v0.61: {uuid8}_{정제된 이름}, 원본 이름은 DB 에만
                try:
                    resp = await http.get(url, headers=headers)
                    resp.raise_for_status()
                    path = Path(target) / name
                    path.write_bytes(resp.content)
                    paths.append(str(path))
                    try:
                        self.engine.ops.record_upload(stored_name=name, original_name=original, project_id=project_id,
                                                      source_file_id=f.get("id", ""), uploaded_by=f.get("user", ""))
                    except Exception:  # noqa: BLE001
                        log.debug("업로드 파일명 기록 실패", exc_info=True)
                except httpx.HTTPError:
                    log.warning("첨부 다운로드 실패: %s", f.get("name"), exc_info=True)
        return paths

    # ------------------------------------------------------------ 결과 게시
    async def post_result(self, client: Any, channel: str, thread_ts: str, result: EngineResult) -> None:
        await self._close_progress(channel, thread_ts)
        self.engine.events.broadcast({"type": "result", "project_id": result.project_id, "kind": result.kind,
                                      "message": result.message, "files": [Path(f).name for f in result.files],
                                      "run_id": result.run_id})
        if result.kind == "gate":
            resp = await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                                 text=result.message,
                                                 blocks=gate_blocks(result, self.settings.public_url))
            try:  # v0.4: 대시보드에서 승인하면 이 메시지의 버튼을 지우기 위해 기록
                self.engine.set_gate_meta(result.project_id, slack_ts=resp["ts"], slack_channel=channel)
            except Exception:  # noqa: BLE001
                pass
        else:
            text = format_result(result)
            for i in range(0, len(text), 3500):  # Slack 메시지 길이 제한 대비 분할
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=text[i:i + 3500])
            retry = retry_blocks(result)  # v0.61: 실패·중단 → [🔄 이 단계부터 재시도]
            if retry:
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                              text="실패한 단계부터 다시 실행할 수 있습니다.", blocks=retry)
        await self.upload_files(client, channel, thread_ts, result.files)
        blocks = stage_blocks(result)
        if blocks:
            await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text="다음 단계를 선택하세요.",
                                          blocks=blocks)

    async def upload_files(self, client: Any, channel: str, thread_ts: str, files: list[str]) -> None:
        """생성된 .pptx 등을 스레드에 직접 업로드 (files:write 권한 필요)."""
        for path in files:
            p = Path(path)
            if not p.exists():
                continue
            try:
                response = await client.files_upload_v2(
                    channel=channel, thread_ts=thread_ts, file=str(p), filename=p.name,
                    title="PPT Visual QA 보고서" if p.stem.endswith("_qa_report") else FILE_TITLES.get(p.suffix.lower(), p.name),
                )
                if channel == self.bridge.channel and self.engine.bb.project_exists(f"{channel}:{thread_ts}"):
                    with derived("산출물을 Slack 에 올린 사본"):
                        for file in response.get("files") or ([response["file"]] if response.get("file") else []):
                            self.engine._spawn(self.bridge.accept_slack_file(client, f"{channel}:{thread_ts}", file))
            except Exception as exc:  # noqa: BLE001
                log.exception("파일 업로드 실패: %s", p)
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                              text=f"❌ 파일 업로드 실패({exc}). 로컬 경로: {p}")

    # ------------------------------------------------------------ v0.4: 지휘통제실 → Slack 알림
    _SLACK_CHANNEL = re.compile(r"^[CGD][A-Z0-9]{6,}$")

    def track_thread(self, channel: str, thread_ts: str, title: str = "") -> str:
        pid = f"{channel}:{thread_ts}"
        existed = self.engine.bb.project_exists(pid)
        pid = self.engine.bb.get_slack_thread(channel, thread_ts, clean_text(title).split("\n", 1)[0])
        if not existed:
            self.engine.events.broadcast({"type": "project", "project_id": pid, "message": "Slack 아이디어방 생성"})
        return pid

    def slack_target(self, project_id: str, thread_id: str) -> tuple[str, str]:
        meta = self.engine.ax.project_meta(project_id) if ":" in project_id else {}
        return meta.get("main_channel_id") or project_id, meta.get("thread_ts") or thread_id

    def can_notify(self, project_id: str, thread_id: str) -> bool:
        """Slack 채널에서 시작된 과제만 알린다."""
        channel, ts = self.slack_target(project_id, thread_id)
        return bool(self._SLACK_CHANNEL.fullmatch(channel)) and not (ts or "").startswith(("cli", "web"))

    async def notify(self, project_id: str, thread_id: str, text: str) -> None:
        channel, ts = self.slack_target(project_id, thread_id)
        await self.app.client.chat_postMessage(channel=channel, thread_ts=ts or None, text=text)

    def progress_for(self, project_id: str, thread_id: str) -> "_Progress":
        channel, ts = self.slack_target(project_id, thread_id)
        return self._progress(self.app.client, channel, ts)

    async def post_engine_result(self, project_id: str, thread_id: str, result: EngineResult) -> None:
        channel, ts = self.slack_target(project_id, thread_id)
        await self.post_result(self.app.client, channel, ts, result)

    async def close_gate_message(self, project_id: str, gate: dict[str, Any], label: str) -> None:
        ts = gate.get("slack_ts")
        if not ts:
            return
        await self.app.client.chat_update(channel=gate.get("slack_channel") or self.slack_target(project_id, "")[0], ts=ts,
                                          text=f"→ {label}", blocks=[])

    # ------------------------------------------------------------ v0.6: 팀원 활동 수집 (Team Pulse)
    async def _user_name(self, client: Any, user_id: str) -> str:
        """Slack 표시 이름 (users:read 권한이 없으면 ID 그대로). 팀원 매핑 표에 있으면 그 이름이 우선."""
        if not user_id:
            return ""
        if user_id not in self._user_names:  # v0.63: DB 캐시 → 없으면 Slack API
            cached = self._cached_name(user_id)
            if cached:
                self._user_names[user_id] = cached
                return cached
        if user_id not in self._user_names:
            name = user_id
            try:
                info = await client.users_info(user=user_id)
                prof = (info.get("user") or {}).get("profile") or {}
                name = prof.get("display_name") or prof.get("real_name") or (info.get("user") or {}).get("name") or user_id
            except Exception:  # noqa: BLE001
                pass
            self._user_names[user_id] = name
            self._cache_name(user_id, "user", name)
        return self._user_names[user_id]

    def _cached_name(self, slack_id: str) -> str:
        try:
            return self.engine.ax.cached_name(slack_id)
        except Exception:  # noqa: BLE001
            return ""

    def _cache_name(self, slack_id: str, kind: str, name: str) -> None:
        try:
            self.engine.ax.cache_name(slack_id, kind, name)
        except Exception:  # noqa: BLE001
            log.debug("이름 캐시 저장 실패", exc_info=True)

    async def _channel_name(self, client: Any, channel: str) -> str:
        if not channel:
            return ""
        if channel not in self._channel_names:
            cached = self._cached_name(channel)
            if cached:
                self._channel_names[channel] = cached
                return cached
            name = channel
            try:
                info = await client.conversations_info(channel=channel)
                n = (info.get("channel") or {}).get("name")
                if n:
                    name = f"#{n}"
            except Exception:  # noqa: BLE001
                pass
            self._channel_names[channel] = name
            self._cache_name(channel, "channel", name)
            if name.lstrip("#") == self.settings.slack_urgent_channel_name and not self._urgent_channel_id:
                self._urgent_channel_id = channel
        return self._channel_names[channel]

    async def is_urgent_channel(self, client: Any, channel: str) -> bool:
        """`#긴급업무` 전용 채널인지 판별한다 (SLACK_URGENT_CHANNEL_ID 또는 채널명 일치)."""
        if not channel or channel.startswith("D"):
            return False
        if self.settings.slack_urgent_channel_id and channel == self.settings.slack_urgent_channel_id:
            self._urgent_channel_id = channel
            return True
        ch_name = (await self._channel_name(client, channel)).lstrip("#").strip()
        if ch_name and ch_name == self.settings.slack_urgent_channel_name:
            self._urgent_channel_id = channel
            return True
        return False

    async def sync_workspace_members(self, client: Optional[Any] = None) -> dict[str, int]:
        """Stage 1: Slack 초대 팀원을 조회해 대시보드 접근 권한(users 표)을 자동 부여·동기화한다."""
        client = client or self.app.client
        member_ids: set[str] = set()
        target_channels = [c for c in (self.settings.slack_main_channel_id, self._urgent_channel_id) if c]
        for ch in target_channels:
            cursor = None
            try:
                while True:
                    resp = await client.conversations_members(channel=ch, limit=200, cursor=cursor)
                    member_ids.update(resp.get("members") or [])
                    cursor = (resp.get("response_metadata") or {}).get("next_cursor")
                    if not cursor:
                        break
            except Exception:  # noqa: BLE001
                log.debug("채널 멤버 조회 생략 (%s)", ch, exc_info=True)

        profiles: list[dict[str, Any]] = []
        if member_ids:
            for uid in member_ids:
                try:
                    info = await client.users_info(user=uid)
                    u = info.get("user") or {}
                    prof = u.get("profile") or {}
                    disp = prof.get("display_name") or prof.get("real_name") or u.get("name") or uid
                    if disp and not u.get("is_bot"):
                        self._user_names[uid] = disp
                        self._cache_name(uid, "user", disp)
                    profiles.append({
                        "slack_user_id": uid,
                        "email": prof.get("email") or "",
                        "display_name": disp,
                        "is_bot": bool(u.get("is_bot") or uid == "USLACKBOT"),
                        "deleted": bool(u.get("deleted")),
                    })
                except Exception:  # noqa: BLE001
                    log.debug("Slack 사용자 프로필 조회 실패 (%s)", uid, exc_info=True)
        else:
            cursor = None
            try:
                while True:
                    resp = await client.users_list(limit=200, cursor=cursor)
                    for u in resp.get("members") or []:
                        uid = u.get("id") or ""
                        prof = u.get("profile") or {}
                        disp = prof.get("display_name") or prof.get("real_name") or u.get("name") or uid
                        if uid and disp and not u.get("is_bot"):
                            self._user_names[uid] = disp
                            self._cache_name(uid, "user", disp)
                        profiles.append({
                            "slack_user_id": uid,
                            "email": prof.get("email") or "",
                            "display_name": disp,
                            "is_bot": bool(u.get("is_bot") or uid == "USLACKBOT"),
                            "deleted": bool(u.get("deleted")),
                        })
                    cursor = (resp.get("response_metadata") or {}).get("next_cursor")
                    if not cursor:
                        break
            except Exception:  # noqa: BLE001
                log.debug("Slack 워크스페이스 멤버 조회 실패", exc_info=True)

        result = self.engine.ops.sync_slack_members(profiles, lead_emails=self.settings.lead_emails)
        if result["total_synced"] > 0:
            self.engine.events.broadcast({
                "type": "permissions",
                "message": f"Slack 팀원 {result['total_synced']}명 대시보드 권한 동기화 완료",
                "sync": result,
            })
        return result

    async def _download_urgent_files(self, task_id: str, files: list[dict[str, Any]], uploader_name: str) -> None:
        if not files:
            return
        target = self.engine.urgent.task_dir(task_id)
        headers = {"Authorization": f"Bearer {self.settings.slack_bot_token}"}
        async with httpx.AsyncClient(follow_redirects=True, timeout=60) as http:
            for f in files:
                url = f.get("url_private_download") or f.get("url_private")
                if not url:
                    continue
                orig = f.get("name") or "attachment"
                stored = safe_upload_name(orig)
                try:
                    resp = await http.get(url, headers=headers)
                    resp.raise_for_status()
                    dest = target / stored
                    dest.write_bytes(resp.content)
                    self.engine.urgent.add_file(
                        task_id,
                        original_name=orig,
                        stored_path=dest,
                        source="slack",
                        uploaded_by=uploader_name,
                    )
                except Exception:  # noqa: BLE001
                    log.warning("#긴급업무 첨부 파일 저장 실패 (%s)", orig, exc_info=True)

    async def create_urgent_from_slack(
        self, client: Any, channel: str, thread_ts: str, user: str, raw_text: str, files: Optional[list[dict[str, Any]]] = None
    ) -> dict[str, Any]:
        """Slack 메시지 1건으로 #긴급업무 카드 + 담당자 체크리스트를 생성하고 스레드에 게시한다."""
        uname = await self._user_name(client, user)
        email = self.engine.email_for_slack(user)
        slack_names = dict(self._user_names)
        for uid in re.findall(r"<@([A-Z0-9]+)>", raw_text or ""):
            slack_names[uid] = await self._user_name(client, uid)
        task = self.engine.urgent.create_from_text(
            raw_text,
            source="slack",
            requester_email=email,
            requester_name=uname,
            slack_channel_id=channel,
            slack_thread_ts=thread_ts,
            slack_names=slack_names,
        )
        if files:
            await self._download_urgent_files(task["id"], files, uname)
            task = self.engine.urgent.get(task["id"]) or task
        resp = await client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text=f"🚨 #긴급업무 등록됨: {task['title']}",
            blocks=urgent_task_blocks(task, self.settings.public_url),
        )
        self.engine.urgent.set_slack_binding(task["id"], channel_id=channel, thread_ts=thread_ts, card_ts=resp.get("ts", ""))
        updated = self.engine.urgent.get(task["id"]) or task
        await self.record_activity(client, user, channel, "urgent_task", f"#긴급업무: {updated['title']}", project_id="")
        self.engine.events.broadcast({"type": "urgent_tasks", "task_id": updated["id"], "message": f"#긴급업무 등록: {updated['title']}"})
        return updated

    async def sync_urgent_task_to_slack(self, task: dict[str, Any]) -> None:
        """대시보드/모바일에서 #긴급업무가 생성·변경되었을 때 Slack `#긴급업무` 채널 카드와 양방향 동기화한다."""
        client = self.app.client
        ch = task.get("slack_channel_id") or self._urgent_channel_id
        if not ch:
            return
        blocks = urgent_task_blocks(task, self.settings.public_url)
        try:
            if task.get("slack_channel_id") and task.get("slack_card_ts"):
                await client.chat_update(
                    channel=task["slack_channel_id"],
                    ts=task["slack_card_ts"],
                    text=f"🚨 #긴급업무: {task['title']}",
                    blocks=blocks,
                )
            elif not task.get("slack_thread_ts"):
                root = await client.chat_postMessage(
                    channel=ch,
                    text=f"🚨 *#긴급업무* — *{task['title']}* (대시보드 등록)",
                    blocks=blocks,
                )
                ts = root.get("ts", "")
                if ts:
                    self.engine.urgent.set_slack_binding(task["id"], channel_id=ch, thread_ts=ts, card_ts=ts)
        except Exception:  # noqa: BLE001
            log.debug("Slack #긴급업무 카드 동기화 생략 (%s)", task.get("id"), exc_info=True)

    async def start_thread(self, project_id: str, text: str) -> str:
        """v0.7: 대시보드에서 시작한 작업(정식 발의 등)을 위한 채널 새 스레드. 반환: thread ts."""
        channel, ts = self.slack_target(project_id, "")
        resp = await self.app.client.chat_postMessage(channel=channel, thread_ts=ts or None, text=text)
        return ts or resp["ts"]

    def is_lead(self, user: str) -> bool:
        """팀장 Slack ID 를 아무도 등록하지 않았으면 누구나 (1인 운영), 등록했으면 팀장만."""
        leads = self.lead_user_ids()
        return user in leads or (not leads and not self.engine.ops.approval_required())

    async def incubation_brief(self, client: Any, channel: str, thread_ts: str, attachments: list[str],
                               message: str = "", progress: Any = None, project_id: str = "") -> bool:
        """v0.7: 아이디어방 채널이면 개요서를 갱신해 스레드에 올린다. 아이디어방이 아니면 False."""
        try:
            stage = self.engine.ax.lifecycle(project_id or channel)
        except Exception:  # noqa: BLE001
            return False
        if stage != "IDEA":
            return False
        progress = progress or self._progress(client, channel, thread_ts)
        result = await self.engine.update_brief(project_id or channel, thread_ts, attachments, message, progress)
        await self.post_result(client, channel, thread_ts, result)
        return True

    def _gate_claim(self, project_id: str, value: dict[str, Any], user: str,
                    verb: str) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]], str]:
        """5.0 단위 16: 과제 스레드의 승인 · 수정 요청 단추. (계정, 게이트, 안 될 때 까닭).
        연결된 AX 계정 · 승인 권한 · 과제 열람을 누를 때 판정하고, 단추가 가리킨 게이트와 지금 게이트가 같을 때만 한 번 잡는다."""
        from core.slack_actions import can, visible

        row = self.engine.ops.get_user_by_slack(user) if user else None
        if row is None or not row.get("is_active"):
            return None, None, "AX 계정이 연결된 팀원만 처리할 수 있습니다. 대시보드 사용자 설정에서 Slack 계정을 연결해 주세요."
        if not can(self.engine, row, "approve_gates") or not visible(self.engine, row, project_id):
            return row, None, "승인 권한이 있는 팀원만 처리할 수 있습니다."
        gate = self.engine.bb.get_project(project_id).pending_human_gate
        want = str(value.get("g") or "")
        if not gate or gate.get("kind") == "stage_input" or (want and decision_once.gate_token(gate) != want):
            return row, None, decision_once.gate_gone_text(self.engine, project_id)
        if self.engine.is_busy(project_id):
            return row, None, "이 과제는 지금 실행 중입니다. 끝난 뒤 다시 눌러 주세요."
        prior = decision_once.claim_gate(self.engine, project_id, gate, verb=verb, actor=row["email"],
                                         actor_name=row.get("display_name") or "", via="slack_thread")
        if prior is not None:
            return row, None, decision_once.already_text(prior)
        return row, gate, ""

    async def _ephemeral(self, client: Any, channel: str, thread_ts: str, user: str, text: str) -> None:
        try:
            kw: dict[str, Any] = {"channel": channel, "user": user, "text": text[:3000]}
            if thread_ts:
                kw["thread_ts"] = thread_ts
            await client.chat_postEphemeral(**kw)
        except Exception:  # noqa: BLE001
            log.warning("본인 안내 실패", exc_info=True)

    def _bind(self, user: str) -> None:
        """v0.8: 이 Slack 이벤트를 처리하는 동안 LLM 호출은 그 팀원의 개인 API 키를 먼저 쓴다."""
        if self.engine is None or not user or user == "unknown":
            return
        try:
            self.engine.bind_requester(slack_user_id=user)
        except Exception:  # noqa: BLE001
            log.debug("요청자 식별 실패", exc_info=True)

    async def record_activity(self, client: Any, user: str, channel: str, action: str, summary: str = "",
                              *, project_id: str = "") -> None:
        """team_activity_logs 에 기록하고 대시보드로 실시간 전송. 실패해도 본 흐름에는 영향 없음."""
        try:
            row = self.engine.ops.log_activity(
                slack_user_id=user, action_type=action, summary=clean_text(summary), project_id=project_id or channel,
                channel_name=await self._channel_name(client, channel), user_name=await self._user_name(client, user))
            self.engine.events.broadcast({"type": "team_activity", "project_id": project_id or channel,
                                          "message": f"{row['user_name']}: {row['summary'][:60]}", "activity": row})
        except Exception:  # noqa: BLE001
            log.debug("팀원 활동 기록 실패", exc_info=True)

    def extract_milestones(self, channel: str, user: str, text: str) -> list[dict[str, Any]]:
        """'TODO: …', '[ ] …', '할 일: …' 줄 + Engine 2.5 자연어 일정·미팅 의도 실시간 추출 → 마일스톤/미팅 자동 등록."""
        from core.daily_assistant import heuristic_extract_intents, resolve_korean_due_date
        from core.ops_store import extract_micro_milestones

        out = []
        try:
            cleaned = clean_text(text)
            items = extract_micro_milestones(cleaned)
            mapped = self.engine.ops.get_user_by_slack(user)
            owner = mapped["discipline"] if mapped and mapped["discipline"] != "lead" else ""
            owner_email = mapped["email"] if mapped else ""
            seen_titles: set[str] = set()
            for it in items:
                seen_titles.add(it["title"])
                out.append(self.engine.ops.upsert_item(
                    item_type="milestone", project_id=channel, title=it["title"],
                    due_date=it["due_date"], owner_discipline=owner or None,
                    attendees=[user] if user else None, source="slack_extracted",
                    actor=owner_email, owner_email=owner_email or None,
                ))
            for intent in heuristic_extract_intents(cleaned):
                if intent.title in seen_titles:
                    continue
                seen_titles.add(intent.title)
                due = resolve_korean_due_date(intent.due_date_expr)
                disc = intent.owner_hint if intent.owner_hint in ("hw", "fw", "me", "planner") else owner
                with by_ai():  # 대화에서 자동으로 뽑은 일정 (위의 「TODO:」 줄은 사람이 직접 적은 것)
                    out.append(self.engine.ops.upsert_item(
                        item_type=intent.item_type, project_id=channel, title=intent.title,
                        due_date=due, owner_discipline=disc or None,
                        attendees=[user] if user else None, agenda_or_notes=intent.notes,
                        source="slack_extracted", actor=owner_email, owner_email=owner_email or None,
                    ))
            if out:
                self.engine.events.broadcast({"type": "milestones", "project_id": channel,
                                              "message": f"Slack 에서 일정/할 일 {len(out)}건 실시간 반영"})
        except Exception:  # noqa: BLE001
            log.debug("마일스톤 추출 실패", exc_info=True)
        return out

    async def report_bottleneck(self, client: Any, channel: str, thread_ts: str, user: str, message: str,
                                *, project_id: str = "") -> Optional[dict[str, Any]]:
        try:
            email = self.engine.email_for_slack(user)
            row = await self.engine.report_bottleneck_from_text(
                project_id or channel, message, reporter=await self._user_name(client, user), owner_email=email, source="slack")
        except Exception as exc:  # noqa: BLE001
            log.exception("병목 보고 등록 실패")
            await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"병목 보고를 등록하지 못했습니다: {exc}")
            return None
        await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"병목·지연 등록됨: {row['title']}",
                                      blocks=bottleneck_blocks(row, self.settings.public_url))
        return row

    def observe(self, event: dict, project_id: str, client: Any) -> None:
        """채널 이벤트만 조용히 저장하고 파일 인덱싱은 백그라운드로 보낸다."""
        channel, thread_ts = project_id.split(":", 1)
        text = clean_text(event.get("text", ""))
        ts = event["ts"]
        user = event.get("user", "")
        if not self.engine.ax.save_slack_message(channel, ts, thread_ts, user, text):
            return
        self.engine.bb.log_event(IncomingEvent(
            event_id=f"slack_{channel}_{ts}", project_id=project_id, thread_id=thread_ts,
            source="slack", actor=Actor(id=f"slack_{user}", name=user, role="lead"), message=text,
        ))
        for file in event.get("files") or []:
            self.engine._spawn(self.bridge.accept_slack_file(client, project_id, file))

    async def get_thread_message(self, client: Any, channel: str, ts: str) -> Optional[dict]:
        if channel != self.bridge.channel or not TS.fullmatch(ts):
            return None
        cached = self.engine.ax.slack_message(channel, ts)
        if cached:
            return cached
        try:
            response = await client.reactions_get(channel=channel, timestamp=ts)
        except SlackApiError:
            return None
        event = response.get("message") or {}
        if event.get("ts") != ts:
            return None
        text = clean_text(event.get("text", ""))
        if text.startswith("내자료참고"):
            return None
        pid = self.track_thread(channel, event.get("thread_ts") or ts, text)
        self.observe({**event, "channel": channel}, pid, client)
        return self.engine.ax.slack_message(channel, ts)

    @staticmethod
    def _reserved(message: str) -> bool:
        """4.82.0: 이미 정해진 명령(발화 · 발의 · 요약 · 병목 보고 · 긴급업무)은 조회 분기에 넣지 않는다."""
        return bool(SPARK.match(message) or PROMOTE_WORDS.search(message) or SUMMARY_WORDS.match(message)
                    or BOTTLENECK_WORDS.match(message) or URGENT_WORDS.match(message))

    # ------------------------------------------------------------ 핸들러
    def _register(self) -> None:
        app = self.app
        from .slack_lookup import PICK, SlackLookup
        self.lookup = SlackLookup(self)  # 4.82.0: 현황 질문 조회 분기

        @app.action(re.compile(rf"^{PICK}_\d+$"))
        async def on_lookup_pick(ack: Any, body: dict[str, Any], client: Any) -> None:
            await self.lookup.on_pick(ack, body, client)

        @app.event("app_mention")
        async def on_mention(event: dict[str, Any], client: Any, body: dict[str, Any]) -> None:
            key = event.get("client_msg_id") or f"{event.get('channel')}:{event.get('ts')}"
            if self._dedup.seen(key):
                return
            channel = event["channel"]
            thread_ts = event.get("thread_ts") or event["ts"]
            user = event.get("user", "unknown")
            self._bind(user)  # v0.8: 멘션한 팀원의 개인 키(BYOK) 우선
            message = clean_text(event.get("text", ""))
            if message.strip().lower() in {"버전", "버젼", "version"}:
                info = f"Platform v{CURRENT.platform_version} · AX Engine v{CURRENT.engine_version}"
                if CURRENT.build:
                    info += f" · Build {CURRENT.build[:8]}"
                await client.chat_postEphemeral(channel=channel, user=user, thread_ts=thread_ts, text=info)
                return
            # 4.46.0 (ADR 057): 절차 질문은 등록된 절차 문서로만 답한다. 과제 스레드를 만들지 않고, 과제 자료를 인용하지 않는다
            if not event.get("files") and not message.startswith("내자료참고") and self.procedures.wants(message):
                await self.procedures.handle(client, channel, thread_ts, user, message, place="channel")
                return
            main = channel == self.bridge.channel
            # 4.82.0 (ADR 082, 5.0 단위 03): 현황 질문은 아이디어방 · 과제 · 연구 의뢰를 만들기 전에 가른다.
            # 공통 현황으로 본인에게만 답하고, 새 스레드 과제 · 채널 과제를 만들지 않는다
            if not event.get("files") and not message.startswith("내자료참고") and not self._reserved(message):
                intent = self.lookup.wants(message)
                if intent is not None:
                    if main:
                        tp = f"{channel}:{event['thread_ts']}" if event.get("thread_ts") else ""
                    else:
                        tp = channel
                    if tp and not self.engine.bb.project_exists(tp):
                        tp = ""
                    if await self.lookup.handle(client, channel=channel, thread_ts=thread_ts, user=user, text=message,
                                                place="channel", thread_pid=tp, intent=intent):
                        return
            title = "개인 자료 비교" if message.startswith("내자료참고") else message
            pid = self.track_thread(channel, thread_ts, title) if main else channel
            if main and message.startswith("내자료참고"):
                match = LOCAL_REF.fullmatch(message)
                if not match:
                    await client.chat_postEphemeral(channel=channel, user=user, thread_ts=thread_ts,
                                                    text='사용법: @RD-AX-Lead 내자료참고 "폴더/파일.pdf" 검토 요청')
                    return
                await self.assistant.private_mention(client, user, pid, match[1] or match[2], match[3])
                return
            if main:
                self.observe(event, pid, client)
            await self.record_activity(client, user, channel, "mention", message or "(첨부 파일)", project_id=pid)
            if main and SPARK.match(message):
                await self.spark.public(client, channel=channel, thread_ts=thread_ts, user=user,
                                        team=event.get("user_team") or body.get("team_id") or self.team_id, instruction=message)
                return
            if main and PROMOTE_WORDS.fullmatch(message):
                if not self.lead_user_ids() or not self.is_lead(user):
                    await client.chat_postEphemeral(channel=channel, user=user, thread_ts=thread_ts,
                                                    text="정식 프로젝트 등록에는 등록된 팀장 계정이 필요합니다.")
                    return
                track = self.engine.ax.project_meta(pid).get("brief", {}).get("recommended_track", "")
                await _do_promote(client, pid, channel, thread_ts, user, track)
                return
            if event.get("files"):
                names = ", ".join(f.get("name", "") for f in event.get("files", [])[:3])
                await self.record_activity(client, user, channel, "file_upload", f"파일 업로드: {names}", project_id=pid)
            self.extract_milestones(pid, user, event.get("text", ""))
            if not message and not event.get("files"):
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text="무엇을 도와드릴까요?")
                return
            try:
                await client.reactions_add(channel=channel, timestamp=event["ts"], name="eyes")
            except Exception:  # noqa: BLE001  반응 실패는 무시
                pass

            attachments = await self.download_files(pid, event.get("files", []))
            progress = self._progress(client, channel, thread_ts)
            # v0.7: 새 채널이면 과제를 만들고(아이디어방) 채널 이름을 캐시
            self.engine.bb.get_project(pid)
            if attachments:  # PDF/PPTX 는 프로젝트 지식창고에 자동 등록
                await self.engine.ingest_attachments(pid, attachments, progress)
                if not message:
                    # v0.7: 아이디어방이면 올린 자료로 개요서를 재구성
                    if await self.incubation_brief(client, channel, thread_ts, attachments, "", progress, project_id=pid):
                        return
                    await progress.close()
                    return
            # v0.85: `@봇 병목 보고: …` → 병목·지연 등록 + 확인 카드 (무거운 DAG 없이)
            if message and BOTTLENECK_WORDS.match(message):
                await progress.close()
                await self.report_bottleneck(client, channel, thread_ts, user, message, project_id=pid)
                return
            # Engine 2.7: `@봇 긴급업무: …` 또는 `#긴급업무` 채널 멘션 → 경량 긴급업무 분배 카드 생성 (무거운 DAG 없이)
            if (message and URGENT_WORDS.match(message)) or await self.is_urgent_channel(client, channel):
                await progress.close()
                raw_directive = _MENTION.sub("", event.get("text", "")).strip()
                await self.create_urgent_from_slack(client, channel, thread_ts, user, raw_directive, event.get("files"))
                return
            # v0.8: 아이디어방 가벼운 명령 — `@봇 요약` / `@봇 정식과제 발의` (무거운 DAG 없이)
            if self.engine.ax.lifecycle(pid) == "IDEA" and message:
                if not main and PROMOTE_WORDS.search(message):
                    await self.incubation_brief(client, channel, thread_ts, attachments, message, progress, project_id=pid)
                    return
                if SUMMARY_WORDS.match(message):
                    result = await self.engine.summarize_idea_room(pid, thread_ts)
                    await self.post_result(client, channel, thread_ts, result)
                    return
            if main and not message:
                return
            incoming = IncomingEvent(
                event_id=f"slack_{channel}_{event['ts']}",
                project_id=pid,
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
                await progress.close()
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"❌ 오류: {exc}")
                return
            await self.post_result(client, channel, thread_ts, result)

        async def _gate_action(action: str, ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            value = json.loads(body["actions"][0]["value"])
            project_id, thread_ts = value["project_id"], value["thread_id"]
            channel = body.get("channel", {}).get("id", project_id)
            user = body.get("user", {}).get("id", "")
            msg = body.get("message", {})
            token = ""
            row: Optional[dict[str, Any]] = None
            if action != "view":
                # 5.0 단위 16: 과제 스레드 단추도 웹 · DM 과 같은 권한 · 같은 결정 기록을 지난다. 권한은 누를 때 판정하고,
                # 이미 다른 곳에서 처리한 게이트면 누가 · 언제 했는지 본인에게만 알린다.
                row, gate, why = self._gate_claim(project_id, value, user, "승인" if action == "approve" else "수정 요청")
                if gate is None:
                    await self._ephemeral(client, channel, thread_ts, user, why)
                    return
                token = decision_once.gate_token(gate)
            self._bind(user)  # v0.8: 버튼 누른 팀원의 개인 키(BYOK) 우선
            label = {"approve": "✅ 승인", "revise": "✏️ 수정 요청", "view": "📄 산출물 확인"}[action]
            if action != "view":
                await self.record_activity(client, user, channel, "approve" if action == "approve" else "override",
                                           "게이트 승인" if action == "approve" else "게이트 수정 요청", project_id=project_id)

            if action != "view":  # 중복 클릭 방지: 버튼 제거
                try:
                    await client.chat_update(channel=channel, ts=msg.get("ts"),
                                             text=f"{msg.get('text', '')}\n→ {label} (<@{user}>)", blocks=[])
                except Exception:  # noqa: BLE001
                    log.warning("게이트 메시지 업데이트 실패", exc_info=True)

            progress = self._progress(client, channel, thread_ts)
            try:
                if row is not None:
                    with acting(row["email"], name=row.get("display_name") or "", role=row.get("role") or "",
                                via="slack", slack_user_id=user):
                        result = await self.engine.resume(project_id, action, on_progress=progress,  # type: ignore[arg-type]
                                                          expect_run_id=token)
                else:
                    result = await self.engine.resume(project_id, action, on_progress=progress)  # type: ignore[arg-type]
            finally:
                if row is not None:
                    decision_once.finish_gate(self.engine, project_id, token, row["email"])
            pending = self.engine.bb.get_project(project_id).pending_human_gate
            if action == "revise" and result.kind == "info" and pending and pending.get("awaiting_feedback"):
                result.message = "✏️ 수정 조건이나 피드백을 이 스레드에 봇을 멘션해서 입력해 주세요. (예: @RD-AX-Lead 예산을 1500만원으로 줄여줘)"
            await self.post_result(client, channel, thread_ts, result)

        async def _stage_action(stage: str, ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            value = json.loads(body["actions"][0]["value"])
            project_id, thread_ts = value["project_id"], value["thread_id"]
            channel = body.get("channel", {}).get("id", project_id)
            meta = {"project_id": project_id, "thread_id": thread_ts, "channel": channel, "stage": stage}
            trigger = body.get("trigger_id")
            if trigger:
                try:
                    await client.views_open(trigger_id=trigger, view=stage_modal(stage, meta))
                    return
                except Exception:  # noqa: BLE001  모달 실패 시 스레드 입력으로 대체
                    log.warning("모달 열기 실패, 스레드 입력으로 대체", exc_info=True)
            result = self.engine.request_stage_input(project_id, thread_ts, stage)
            result.message += "\n(봇을 멘션해서 입력해 주세요. 예: @RD-AX-Lead 예산 500만 원, 6주 내 시연)"
            await self.post_result(client, channel, thread_ts, result)

        async def _stage_submit(stage: str, ack: Any, body: dict[str, Any], client: Any) -> None:
            view = body.get("view", {})
            block_id = "change" if stage == TRADEOFF else "feedback"
            text = modal_value(view, block_id)
            if stage == TRADEOFF and not text:
                await ack(response_action="errors", errors={block_id: "변경할 사양이나 조건을 입력해 주세요."})
                return
            await ack()
            meta = json.loads(view.get("private_metadata") or "{}")
            project_id, thread_ts = meta.get("project_id", ""), meta.get("thread_id", "")
            channel = meta.get("channel", project_id)
            user = body.get("user", {}).get("id", "")
            self._bind(user)  # v0.8: 버튼 누른 팀원의 개인 키(BYOK) 우선
            echo = f"🚀 Stage 2 시작 (<@{user}>)" if stage == STAGE2 else f"🔄 영향도 분석 요청 (<@{user}>)"
            await self.record_activity(client, user, channel, "approve" if stage == STAGE2 else "override",
                                       ("Stage 2 시작" if stage == STAGE2 else "사양 변경 영향도 요청") + (f": {text}" if text else ""))
            await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                          text=echo + (f"\n> {text}" if text else ""))
            progress = self._progress(client, channel, thread_ts)
            try:
                if stage == STAGE2:
                    result = await self.engine.start_stage2(project_id, thread_ts, text, progress)
                else:
                    result = await self.engine.start_tradeoff(project_id, thread_ts, text, progress)
            except Exception as exc:  # noqa: BLE001
                log.exception("%s 실행 실패", stage)
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"❌ 오류: {exc}")
                return
            await self.post_result(client, channel, thread_ts, result)

        @app.action(STAGE2)
        async def on_stage2(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _stage_action(STAGE2, ack, body, client)

        @app.action(TRADEOFF)
        async def on_tradeoff(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _stage_action(TRADEOFF, ack, body, client)

        @app.view(MODAL_CALLBACK[STAGE2])
        async def on_stage2_submit(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _stage_submit(STAGE2, ack, body, client)

        @app.view(MODAL_CALLBACK[TRADEOFF])
        async def on_tradeoff_submit(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _stage_submit(TRADEOFF, ack, body, client)

        # ---- v0.7: [✅ 정식 과제 발의]
        async def _promote_action(ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            value = json.loads(body["actions"][0]["value"])
            project_id, thread_ts = value["project_id"], value["thread_id"]
            channel = body.get("channel", {}).get("id", project_id)
            user = body.get("user", {}).get("id", "")
            self._bind(user)  # v0.8: 버튼 누른 팀원의 개인 키(BYOK) 우선
            if not self.is_lead(user) or (":" in project_id and not self.lead_user_ids()):
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts,
                                              text=f"ℹ️ <@{user}> 정식 과제 발의는 팀장만 할 수 있습니다.")
                return
            meta = {"project_id": project_id, "thread_id": thread_ts, "channel": channel}
            rec = self.engine.ax.project_meta(project_id).get("brief", {}).get("recommended_track", "")
            trigger = body.get("trigger_id")
            if trigger:
                try:
                    await client.views_open(trigger_id=trigger, view=promote_modal(meta, rec))
                    return
                except Exception:  # noqa: BLE001
                    log.warning("발의 모달 열기 실패, 추천 트랙으로 바로 발의", exc_info=True)
            await _do_promote(client, project_id, channel, thread_ts, user, rec)

        async def _do_promote(client: Any, project_id: str, channel: str, thread_ts: str, user: str, track: str) -> None:
            if ":" in project_id:
                if not self.lead_user_ids() or not self.is_lead(user):
                    return
                if self.engine.ax.lifecycle(project_id) != "IDEA":
                    await client.chat_postEphemeral(channel=channel, user=user, thread_ts=thread_ts,
                                                    text="이미 정식 과제로 발의된 스레드입니다.")
                    return
            await self.record_activity(client, user, channel, "approve", "정식 과제 발의", project_id=project_id)
            progress = self._progress(client, channel, thread_ts)
            try:
                result = await self.engine.promote(project_id, track, thread_ts, on_progress=progress)
            except Exception as exc:  # noqa: BLE001
                log.exception("정식 발의 실패")
                await progress.close()
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts, text=f"❌ 오류: {exc}")
                return
            await self.post_result(client, channel, thread_ts, result)

        async def _promote_submit(ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            view = body.get("view", {})
            meta = json.loads(view.get("private_metadata") or "{}")
            user = body.get("user", {}).get("id", "")
            self._bind(user)  # v0.8: 버튼 누른 팀원의 개인 키(BYOK) 우선
            await _do_promote(client, meta.get("project_id", ""), meta.get("channel", meta.get("project_id", "")),
                              meta.get("thread_id", ""), user, modal_select(view, "track"))

        @app.action(PROMOTE)
        async def on_promote(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _promote_action(ack, body, client)

        @app.view(PROMOTE_CALLBACK)
        async def on_promote_submit(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _promote_submit(ack, body, client)

        self._promote_action = _promote_action  # 테스트용
        self._promote_submit = _promote_submit

        @app.event("message")
        async def on_message(event: dict[str, Any], client: Any) -> None:
            """v0.6: 채널 일반 메시지 → 팀원 활동 (Slack 앱에 message.channels 이벤트를 구독한 경우에만 들어옴)."""
            if event.get("bot_id") or event.get("subtype") not in (None, "file_share", "thread_broadcast"):
                return
            user, channel = event.get("user", ""), event.get("channel", "")
            text = event.get("text", "") or ""
            if not user or not channel or channel.startswith("D") or (self.bot_user_id and f"<@{self.bot_user_id}>" in text):
                return  # 봇 멘션은 app_mention 에서 이미 기록
            key = f"msg:{channel}:{event.get('ts')}"
            if self._dedup.seen(key):
                return
            # Engine 2.7 Stage 2: `#긴급업무` 전용 채널 메시지 (루트 = 새 긴급업무 생성, 스레드 답글/파일 = 취합함 자동 누적)
            if await self.is_urgent_channel(client, channel) and event.get("ts"):
                thread_ts = event.get("thread_ts")
                if not thread_ts or thread_ts == event["ts"]:
                    if text.strip() or event.get("files"):
                        await self.create_urgent_from_slack(client, channel, event["ts"], user, text, event.get("files"))
                else:
                    existing_ut = self.engine.urgent.get_by_thread(channel, thread_ts)
                    uname = await self._user_name(client, user)
                    self.engine.ax.save_slack_message(channel, event["ts"], thread_ts, user, text)
                    if existing_ut:
                        if event.get("files"):
                            await self._download_urgent_files(existing_ut["id"], event.get("files") or [], uname)
                            refreshed = self.engine.urgent.get(existing_ut["id"])
                            if refreshed:
                                await self.sync_urgent_task_to_slack(refreshed)
                            try:
                                await client.reactions_add(channel=channel, timestamp=event["ts"], name="inbox_tray")
                            except Exception:  # noqa: BLE001
                                pass
                        await self.record_activity(client, user, channel, "urgent_task", text or "긴급업무 자료 첨부")
                        self.engine.events.broadcast({"type": "urgent_tasks", "task_id": existing_ut["id"], "message": f"#긴급업무 스레드 업데이트: {uname}"})
                return
            if channel == self.bridge.channel and event.get("ts"):
                if text.startswith("내자료참고"):
                    return
                thread_ts = event.get("thread_ts") or event["ts"]
                project = self.track_thread(channel, thread_ts, text)
                self.observe(event, project, client)
                await self.record_activity(client, user, channel, "message", text, project_id=project)
                self.extract_milestones(project, user, text)
                if extract_technical_urls(text):
                    uname = await self._user_name(client, user)
                    await self.engine.slack_ingest.ingest_files_and_urls(project, message_text=text, speaker=uname)
                return
            if event.get("files"):
                names = ", ".join(f.get("name", "") for f in event.get("files", [])[:3])
                await self.record_activity(client, user, channel, "file_upload", f"파일 업로드: {names}")
            if text.strip():
                # Engine 2.3: 일반 프로젝트 채널 대화도 slack_thread_messages + memory/slack_raw.md 에 무손실 보관
                try:
                    tts = event.get("thread_ts") or event.get("ts") or ""
                    if event.get("ts"):
                        self.engine.ax.save_slack_message(channel, event["ts"], tts, user, text)
                    speaker = self.engine.ax.cached_name(user) or user
                    self.engine.memory.append_slack_raw(channel, speaker=speaker, text=text)
                except Exception:  # noqa: BLE001
                    log.debug("일반 채널 대화 기억 기록 실패", exc_info=True)
                await self.record_activity(client, user, channel, "message", text)
                self.extract_milestones(channel, user, text)
            # Engine 2.7 Stage 3: 모든 과제 채널(IDEA + ACTIVE 정식 과제)의 공유 파일·이미지·기술 URL을 근거 DB & RAG에 자동 흡수
            shared_files = [
                f for f in (event.get("files") or [])
                if str(f.get("name", "")).lower().endswith(INGESTABLE_SUFFIXES)
            ]
            tech_urls = extract_technical_urls(text)
            if shared_files or tech_urls:
                self.engine.bb.get_project(channel)  # 새 채널이면 과제 공간 보장
                thread_ts = event.get("thread_ts") or event.get("ts", "")
                uname = await self._user_name(client, user)
                downloaded = await self.download_files(channel, shared_files) if shared_files else []
                orig_map = {Path(p).name: self.engine.ops.original_name(Path(p).name) for p in downloaded}
                ingest_res = await self.engine.slack_ingest.ingest_files_and_urls(
                    channel,
                    file_paths=[Path(p) for p in downloaded],
                    original_names=orig_map,
                    message_text=text,
                    speaker=uname,
                )
                if ingest_res.get("evidences_added") and event.get("ts"):
                    try:
                        await client.reactions_add(channel=channel, timestamp=event["ts"], name="inbox_tray")
                    except Exception:  # noqa: BLE001
                        pass
                # v0.7 호환: 아이디어방(IDEA)에 PDF/PPTX를 올린 경우 개요서 자동 재구성 유지
                docs = [p for p in downloaded if p.lower().endswith((".pdf", ".pptx"))]
                if docs and self.engine.ax.lifecycle(channel) == "IDEA":
                    progress = self._progress(client, channel, thread_ts)
                    await self.engine.ingest_attachments(channel, docs, progress)
                    await self.incubation_brief(client, channel, thread_ts, docs, text, progress)

        @app.command("/spark")
        async def spark_command(ack: Any, command: dict[str, Any], client: Any) -> None:
            text = command.get("text", "")
            link = THREAD_LINK.search(text)
            channel = command.get("channel_id", "")
            if not link or channel != self.bridge.channel or link[1] != channel:
                await ack("사용법: /spark <#Easytem_AX 스레드 메시지 링크> [추가 지시]. 스레드 안에서는 @RD-AX-Lead 발화를 사용할 수 있습니다.")
                return
            ts = f"{link[2]}.{link[3]}"
            await ack()
            row = await self.get_thread_message(client, channel, ts)
            if not row:
                await client.chat_postEphemeral(channel=channel, user=command["user_id"],
                                                text="스레드를 찾을 수 없습니다. 해당 스레드에서 봇을 멘션해 주세요.")
                return
            await self.spark.public(client, channel=channel, thread_ts=row["thread_ts"], user=command["user_id"],
                                    team=command.get("team_id") or self.team_id, instruction=text[link.end():].strip(" >") or "발화")

        @app.event("reaction_added")
        async def reaction_added(event: dict[str, Any], client: Any) -> None:
            await self.assistant.reaction(client, event)

        @app.event("file_shared")
        async def file_shared(event: dict[str, Any], client: Any) -> None:
            if self.bridge.channel:
                await self.bridge.file_shared(client, event)

        self._on_message = on_message  # 테스트용
        self._stage_action = _stage_action  # 테스트용
        self._stage_submit = _stage_submit

        # ---- v0.61: [⏹ 작업 중단] / [🔄 이 단계부터 재시도]
        async def _run_cancel(ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            value = json.loads(body["actions"][0]["value"])
            project_id, thread_ts = value["project_id"], value.get("thread_id", "")
            channel = body.get("channel", {}).get("id", project_id)
            user = body.get("user", {}).get("id", "")
            self._bind(user)  # v0.8: 버튼 누른 팀원의 개인 키(BYOK) 우선
            res = self.engine.cancel(project_id)
            text = f"⏹ <@{user}> 님이 작업 중단을 요청했습니다." if res["ok"] else f"ℹ️ {res['message']}"
            await client.chat_postMessage(channel=channel, thread_ts=thread_ts or None, text=text)
            if res["ok"]:
                await self.record_activity(client, user, channel, "override", "작업 중단")

        async def _run_retry(ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            value = json.loads(body["actions"][0]["value"])
            project_id, thread_ts, run_id = value["project_id"], value.get("thread_id", ""), value.get("run_id", "")
            channel = body.get("channel", {}).get("id", project_id)
            user = body.get("user", {}).get("id", "")
            self._bind(user)  # v0.8: 버튼 누른 팀원의 개인 키(BYOK) 우선
            msg = body.get("message", {})
            if self.engine.is_busy(project_id):
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts or None,
                                              text="ℹ️ 이 과제는 지금 다른 작업을 실행 중입니다. 끝난 뒤 다시 눌러 주세요.")
                return
            try:  # 중복 클릭 방지
                await client.chat_update(channel=channel, ts=msg.get("ts"), text=f"→ 🔄 재시도 (<@{user}>)", blocks=[])
            except Exception:  # noqa: BLE001
                pass
            await self.record_activity(client, user, channel, "override", "실패 단계부터 재시도")
            progress = self._progress(client, channel, thread_ts)
            try:
                result = await self.engine.retry_run(project_id, run_id, progress)
            except Exception as exc:  # noqa: BLE001
                log.exception("재시도 실패")
                await progress.close()
                await client.chat_postMessage(channel=channel, thread_ts=thread_ts or None, text=f"❌ 오류: {exc}")
                return
            await self.post_result(client, channel, thread_ts, result)

        @app.action("run_cancel")
        async def on_run_cancel(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _run_cancel(ack, body, client)

        @app.action("run_retry")
        async def on_run_retry(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _run_retry(ack, body, client)

        self._run_cancel = _run_cancel  # 테스트용
        self._run_retry = _run_retry

        async def _bottleneck_action(kind: str, ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            action = (body.get("actions") or [{}])[0]
            bid = action.get("value", "")
            user = (body.get("user") or {}).get("id", "")
            channel = (body.get("channel") or {}).get("id", "")
            msg = body.get("message") or {}
            store = self.engine.bottlenecks
            if kind == "resolve":
                # 5.0 단위 16: 연결된 계정 · 권한을 누를 때 판정하고, 해소는 한 번만. 늦게 누르면 먼저 한 사람을 본인에게만 알린다
                from core import slack_actions as sa

                who = self.engine.ops.get_user_by_slack(user) if user else None
                cur = store.get(bid)
                if cur is None:
                    return
                thread = msg.get("thread_ts") or msg.get("ts") or ""
                if who is None or not who.get("is_active") or not sa.can(self.engine, who, "report_bottlenecks") \
                        or not sa.visible(self.engine, who, cur.get("project_id") or ""):
                    await self._ephemeral(client, channel, thread, user,
                                          "병목을 해소 처리할 권한이 있는 AX 계정이 필요합니다. 대시보드 사용자 설정에서 Slack 계정을 연결해 주세요.")
                    return
                with acting(who["email"], name=who.get("display_name") or "", role=who.get("role") or "", via="slack",
                            slack_user_id=user):
                    row, fresh = store.resolve_once(bid, f"Slack 에서 해소 처리 ({who.get('display_name') or await self._user_name(client, user)})")
                if row is not None and not fresh:
                    await self._ephemeral(client, channel, thread, user,
                                          decision_once.bottleneck_already(self.engine, row)["message"])
                elif row is not None:
                    decision_once.record_bottleneck(self.engine, row, actor=who["email"],
                                                    actor_name=who.get("display_name") or "", via="slack_thread")
                    sa.bottleneck_resolved(self.engine, row, who.get("display_name") or "")
            else:
                row = store.update(bid, status="escalated")
                lead_ids = self.lead_user_ids()
                if row is not None and lead_ids:
                    mention = " ".join(f"<@{u}>" for u in lead_ids)
                    try:
                        await client.chat_postMessage(channel=channel, thread_ts=msg.get("thread_ts") or msg.get("ts"),
                                                      text=f"{mention} 팀장 확인이 필요한 병목입니다: {row['title']} ({row['d_label']})")
                    except Exception:  # noqa: BLE001
                        pass
            if row is None:
                return
            self.engine.events.broadcast({"type": "bottleneck", "project_id": row["project_id"],
                                          "message": f"병목 {row['status_label']}: {row['title']}", "bottleneck_id": bid})
            try:
                await client.chat_update(channel=channel, ts=msg.get("ts"), text=f"병목·지연: {row['title']}",
                                         blocks=bottleneck_blocks(row, self.settings.public_url))
            except Exception:  # noqa: BLE001
                log.debug("병목 카드 갱신 실패", exc_info=True)

        self._bottleneck_action = _bottleneck_action  # 테스트용

        @app.action("bottleneck_resolve")
        async def on_bn_resolve(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _bottleneck_action("resolve", ack, body, client)

        @app.action("bottleneck_escalate")
        async def on_bn_escalate(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _bottleneck_action("escalate", ack, body, client)

        @app.action("bottleneck_view")
        async def on_bn_view(ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()

        @app.action("gate_approve")
        async def on_approve(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _gate_action("approve", ack, body, client)

        @app.action("gate_revise")
        async def on_revise(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _gate_action("revise", ack, body, client)

        @app.action("gate_view")
        async def on_view(ack: Any, body: dict[str, Any], client: Any) -> None:
            await _gate_action("view", ack, body, client)

        # ---- Engine 2.7 Stage 1: Slack 채널/워크스페이스 합류 시 대시보드 권한 실시간 부여
        @app.event("member_joined_channel")
        async def on_member_joined(event: dict[str, Any], client: Any) -> None:
            if self.settings.slack_auto_sync_members:
                await self.sync_workspace_members(client)

        @app.event("team_join")
        async def on_team_join(event: dict[str, Any], client: Any) -> None:
            if self.settings.slack_auto_sync_members:
                await self.sync_workspace_members(client)

        # ---- Engine 2.7 Stage 2: `#긴급업무` Slack 인터랙티브 체크리스트 버튼
        @app.action(re.compile(r"^urgent_toggle_\d+$"))
        async def on_urgent_toggle(ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            act = (body.get("actions") or [{}])[0]
            try:
                payload = json.loads(act.get("value") or "{}")
            except ValueError:
                return
            tid, iid = payload.get("task_id", ""), payload.get("item_id", "")
            user = (body.get("user") or {}).get("id", "")
            channel = (body.get("channel") or {}).get("id", "")
            uname = await self._user_name(client, user)
            # 목표 상태 지정: 버튼에 실린 status 우선, 구버전 카드는 버튼 문구(완료/취소)로 판정
            desired = payload.get("status")
            if desired not in ("open", "done"):
                label = str(((act.get("text") or {}).get("text")) or "")
                desired = "open" if "취소" in label else "done"
            updated = self.engine.urgent.toggle_item(tid, iid, actor=uname, status=desired)
            if not updated or updated.get("unchanged"):
                return
            await self.sync_urgent_task_to_slack(updated)
            await self.record_activity(client, user, channel, "urgent_task", f"#긴급업무 항목 상태 변경: {updated['title']}")
            self.engine.events.broadcast({"type": "urgent_tasks", "task_id": tid, "message": f"#긴급업무 진행률 {updated['progress_pct']}%"})

        @app.action("urgent_complete_all")
        async def on_urgent_complete_all(ack: Any, body: dict[str, Any], client: Any) -> None:
            await ack()
            tid = ((body.get("actions") or [{}])[0]).get("value", "")
            user = (body.get("user") or {}).get("id", "")
            channel = (body.get("channel") or {}).get("id", "")
            updated = self.engine.urgent.update(tid, status="done", complete_all_items=True)
            if not updated:
                return
            await self.sync_urgent_task_to_slack(updated)
            await self.record_activity(client, user, channel, "urgent_task", f"#긴급업무 완료: {updated['title']}")
            self.engine.events.broadcast({"type": "urgent_tasks", "task_id": tid, "message": f"#긴급업무 완료: {updated['title']}"})

        @app.action("urgent_open_dashboard")
        async def on_urgent_open_dashboard(ack: Any) -> None:
            await ack()

        @app.action(OPEN_LINK)
        async def on_open_link(ack: Any) -> None:
            await ack()  # 4.40.0: DM 의 「AX에서 보기」 URL 단추 (브라우저가 열고, 서버는 받기만 한다)

    async def is_connected(self) -> bool:
        """v0.5 /health 용: Socket Mode WebSocket 연결 상태."""
        handler = getattr(self, "handler", None)
        client = getattr(handler, "client", None) if handler is not None else None
        if client is None:
            return False
        try:
            return bool(await client.is_connected())
        except Exception:  # noqa: BLE001
            return False

    async def start(self) -> None:
        from slack_bolt.adapter.socket_mode.async_handler import AsyncSocketModeHandler

        auth = await self.app.client.auth_test()
        self.bot_user_id = auth.get("user_id", "") or ""
        self.team_id = auth.get("team_id", "") or ""
        log.info("Slack 연결: workspace=%s bot=%s", auth.get("team"), auth.get("user"))
        if self.settings.slack_auto_sync_members:
            try:
                sync_res = await self.sync_workspace_members(self.app.client)
                log.info("Slack 팀원 대시보드 권한 초기 동기화 완료: %s", sync_res)
            except Exception:  # noqa: BLE001
                log.warning("Slack 팀원 초기 동기화 실패", exc_info=True)
        self.handler = AsyncSocketModeHandler(self.app, self.settings.slack_app_token)
        if self.engine.scheduler.start():  # 4.40.0: --mode slack 에서도 정시 발송이 돈다 (all 모드는 이미 시작됨)
            log.info("정시 발송 스케줄러를 Slack 어댑터에서 시작했습니다.")
        await self.handler.start_async()
