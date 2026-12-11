"""Claude Code 구독 CLI 어댑터: `claude -p --output-format stream-json --verbose` (프롬프트는 stdin).

stream-json 한 줄 = JSON 이벤트. assistant 메시지의 text 를 진행 문구로, 마지막 {"type":"result"} 의 result 를 최종 답으로 쓴다.
도구 사용은 허용하지 않는다 (추론 전용). Claude Pro/Max 로그인 상태여야 한다 (터미널에서 `claude` 한 번 실행해 로그인).
"""
from __future__ import annotations

import json
from typing import Optional

from .base import Adapter, merge_prompt


class ClaudeAdapter(Adapter):
    engine = "claude"
    binary = "claude"
    label = "Claude Code"

    def build(self, prompt: str, system: str, model: str, workdir: str) -> tuple[list[str], str]:
        cmd = [self.binary_path, "-p", "--output-format", "stream-json", "--verbose",
               "--tools", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']
        if self.inference_only:
            cmd += ["--no-session-persistence"]
        if self.streaming:
            cmd += ["--include-partial-messages"]
        if model:
            cmd += ["--model", model]
        return cmd, merge_prompt(system, prompt)

    def text_chunk(self, line: str) -> str:
        try:
            event = json.loads(line)
        except ValueError:
            return ""
        delta = (event.get("event") or {}).get("delta") or {}
        return str(delta.get("text") or "") if delta.get("type") == "text_delta" else ""

    def parse_line(self, line: str) -> tuple[Optional[str], Optional[str]]:
        line = line.strip()
        if not line.startswith("{"):
            return (line or None), None
        try:
            ev = json.loads(line)
        except ValueError:
            return None, None
        kind = ev.get("type")
        if kind == "result":
            if ev.get("is_error") or ev.get("subtype") not in (None, "success"):
                return f"오류: {ev.get('result') or ev.get('subtype')}", None
            return "응답 완료", str(ev.get("result") or "")
        if kind == "assistant":
            parts = (ev.get("message") or {}).get("content") or []
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text")
            if text.strip():
                return text.strip().splitlines()[-1], None
        if kind == "system" and ev.get("subtype") == "init":
            return f"Claude 세션 시작 ({ev.get('model', '')})", None
        return None, None


    def final_text(self, stdout_lines: list[str], workdir: str) -> str:
        if self.inference_only:
            return "".join(self.text_chunk(line) for line in stdout_lines)
        return super().final_text(stdout_lines, workdir)
