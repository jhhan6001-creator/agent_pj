"""Gemini CLI 어댑터: `gemini -p "<짧은 지시>"` + 본문은 stdin (stdin 내용이 프롬프트 뒤에 붙는다).

출력은 일반 텍스트(stdout). Google 계정(Gemini Code Assist / AI Pro) 로그인 상태여야 한다 (터미널에서 `gemini` 한 번 실행).
"""
from __future__ import annotations

import json
from pathlib import Path

from .base import Adapter, merge_prompt

INSTRUCTION = "아래 입력(stdin)의 지시를 그대로 수행하고 결과만 출력하세요. 파일을 만들거나 도구를 쓰지 마세요."


class GeminiAdapter(Adapter):
    engine = "gemini"
    binary = "gemini"
    label = "Gemini CLI"

    def build(self, prompt: str, system: str, model: str, workdir: str) -> tuple[list[str], str]:
        cmd = [self.binary_path, "-p", INSTRUCTION]
        if self.inference_only:
            config_dir = Path(workdir) / ".gemini"
            config_dir.mkdir()
            (config_dir / "settings.json").write_text(json.dumps({"tools": {"core": []}}), encoding="utf-8")
            cmd += ["--extensions", "none", "--allowed-mcp-server-names", "__eztem_no_mcp__", "--approval-mode", "default"]
        if self.streaming or self.inference_only:
            cmd += ["--output-format", "stream-json"]
        if model:
            cmd += ["-m", model]
        return cmd, merge_prompt(system, prompt)


    def text_chunk(self, line: str) -> str:
        try:
            event = json.loads(line)
        except ValueError:
            return ""
        if event.get("type") == "message" and event.get("role") == "assistant":
            return str(event.get("content") or "")
        return ""

    def final_text(self, stdout_lines: list[str], workdir: str) -> str:
        if self.streaming or self.inference_only:
            return "".join(self.text_chunk(line) for line in stdout_lines)
        return super().final_text(stdout_lines, workdir)
