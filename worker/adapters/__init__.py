"""eztem-worker Provider Adapters — 팀원 PC 에 로그인된 구독 CLI(codex / gemini — v0.92 부터 Claude 제외)를 호출한다."""
from __future__ import annotations

from .base import Adapter, AdapterError, detect_engines, get_adapter

__all__ = ["Adapter", "AdapterError", "detect_engines", "get_adapter"]
