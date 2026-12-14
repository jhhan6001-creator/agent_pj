"""Platform 1.11.0 · 화면에 보일 과제 이름 한 곳에서 정하기.

과제 ID(Slack 채널 ID `C0ABC…`, 스레드 ID `C0ABC…:1734…`, `web_…`)가 이름 자리에 그대로 보이지 않게 한다.
순서: 개요서 제목 → 저장된 이름(ID 모양이 아니면) → Slack 채널 이름 → 「제목 미정 아이디어」/「제목 미정 과제」.
"""
from __future__ import annotations

import re
from typing import Any, Mapping

_ID_LIKE = re.compile(
    r"^(?:[CDGU][A-Z0-9]{6,}(?::\d+(?:\.\d+)?)?"   # Slack 채널 · 스레드
    r"|web_\d+|idea_[0-9a-z_]+|test_[0-9a-z_]+"     # 웹 · 테스트에서 만든 ID
    r"|[0-9a-f]{8,}(?:-[0-9a-f]{4,})*"              # 해시 · UUID
    r"|\d{6,}(?:\.\d+)?)$"
)


def looks_like_id(text: str) -> bool:
    return bool(_ID_LIKE.match((text or "").strip()))


def display_name(project_id: str, raw: str = "", meta: Mapping[str, Any] | None = None,
                 channels: Mapping[str, str] | None = None) -> str:
    meta = meta or {}
    channels = channels or {}
    title = str(meta.get("brief_title") or "").strip()
    if title and not looks_like_id(title):
        return title[:80]
    raw = (raw or "").strip()
    if raw and raw != project_id and not looks_like_id(raw):
        return raw[:80]
    channel_id = meta.get("main_channel_id") or project_id.split(":", 1)[0]
    channel = (channels.get(project_id) or channels.get(channel_id) or "").strip().lstrip("#")
    idea = meta.get("lifecycle_stage") == "IDEA" or ":" in project_id
    if channel and not looks_like_id(channel):
        return f"#{channel} 아이디어" if ":" in project_id else f"#{channel}"
    return "제목 미정 아이디어" if idea else "제목 미정 과제"
