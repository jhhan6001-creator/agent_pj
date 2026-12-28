"""Platform 4.40.0 · Slack DM 블록 공통부.

「한 번에 끝낸다」 원칙: 알림 DM 은 요약 3줄 이내 + 처리 버튼(또는 AX 링크)을 붙인다.
처리된 알림은 done_blocks 로 고쳐 버튼을 없앤다. 이 모듈은 Slack 클라이언트를 모르고 블록 dict 만 만든다.
"""
from __future__ import annotations

import json
from typing import Any, Iterable, Optional

OPEN_LINK = "ax_open_link"   # URL 단추. Slack 이 누름 이벤트를 보내므로 어댑터가 ack 만 한다.
MAX_BUTTONS = 5
SUMMARY_LINES = 3


def escape(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def plain(text: str, limit: int = 75) -> dict[str, Any]:
    return {"type": "plain_text", "text": (text or " ")[:limit], "emoji": True}


def summary(text: str, lines: int = SUMMARY_LINES) -> str:
    rows = [r for r in (text or "").splitlines() if r.strip()]
    out = rows[:lines]
    if len(rows) > lines:
        out.append(f"… 외 {len(rows) - lines}줄")
    return "\n".join(out)


def button(label: str, action_id: str, value: str = "", *, style: str = "", url: str = "") -> dict[str, Any]:
    b: dict[str, Any] = {"type": "button", "text": plain(label, 30), "action_id": action_id}
    if value:
        b["value"] = value[:2000]
    if style in ("primary", "danger"):
        b["style"] = style
    if url:
        b["url"] = url
    return b


def link_button(url: str, label: str = "AX에서 보기") -> dict[str, Any]:
    return button(label, OPEN_LINK, url=url)


def action_value(**fields: Any) -> str:
    """버튼 value: 처리에 필요한 키만 JSON 으로. 권한은 누를 때 AX 가 다시 판정한다."""
    return json.dumps({k: v for k, v in fields.items() if v not in (None, "")}, ensure_ascii=False,
                      separators=(",", ":"))


def read_value(value: str) -> dict[str, Any]:
    try:
        data = json.loads(value or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def notice_blocks(text: str, *, link: str = "", buttons: Iterable[dict[str, Any]] = (),
                  context: str = "") -> list[dict[str, Any]]:
    """행동이 필요한 알림 한 건: 요약 + 처리 버튼 + (있으면) AX 링크."""
    blocks: list[dict[str, Any]] = [{"type": "section", "text": {"type": "mrkdwn", "text": escape(summary(text))}}]
    elements = list(buttons)[:MAX_BUTTONS - (1 if link else 0)]
    if link:
        elements.append(link_button(link))
    if elements:
        blocks.append({"type": "actions", "elements": elements})
    if context:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": escape(context)[:300]}]})
    return blocks


def done_blocks(text: str, outcome: str, *, actor: str = "", at: str = "") -> list[dict[str, Any]]:
    """처리된 알림: 원래 요약은 흐리게 두고 결과 한 줄, 버튼은 없앤다."""
    who = " · ".join(x for x in (actor, at) if x)
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"✅ *{escape(outcome)}*" + (f"  ({escape(who)})" if who else "")}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": escape(summary(text, 2))[:300]}]},
    ]


def render_notices(items: list[dict[str, Any]]) -> tuple[str, Optional[list[dict[str, Any]]]]:
    """대기열 묶음 → 한 메시지. 한 건이면 저장한 블록(없으면 요약 + 링크), 여러 건이면 목록 + 첫 링크."""
    if not items:
        return "", None
    first = items[0]
    if len(items) == 1:
        if first.get("blocks_json"):
            try:
                return first["text"], json.loads(first["blocks_json"])
            except ValueError:
                pass
        return first["text"], notice_blocks(first["text"], link=first.get("link", ""))
    lines = [f"• {escape(summary(i['text'], 1))}" for i in items[:10]]
    if len(items) > 10:
        lines.append(f"… 외 {len(items) - 10}건")
    head = f"알림 {len(items)}건을 모았습니다."
    text = head + "\n" + "\n".join(summary(i["text"], 1) for i in items[:10])
    blocks: list[dict[str, Any]] = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{head}*\n" + "\n".join(lines)}},
    ]
    link = next((i.get("link") for i in items if i.get("link")), "")
    if link:
        blocks.append({"type": "actions", "elements": [link_button(link)]})
    return text, blocks
