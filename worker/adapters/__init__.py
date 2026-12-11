"""eztem-worker Provider Adapters — 팀원 PC 에 로그인된 구독 CLI(claude / codex / gemini)를 호출한다."""
from __future__ import annotations

from .base import Adapter, AdapterError, detect_engines, get_adapter

__all__ = ["Adapter", "AdapterError", "detect_engines", "get_adapter"]
