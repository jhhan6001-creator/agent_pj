"""Gemini CLI 어댑터: `gemini -p "<짧은 지시>"` + 본문은 stdin (stdin 내용이 프롬프트 뒤에 붙는다).

출력은 일반 텍스트(stdout). Google 계정(Gemini Code Assist / AI Pro) 로그인 상태여야 한다 (터미널에서 `gemini` 한 번 실행).
"""
from __future__ import annotations

from .base import Adapter, merge_prompt

INSTRUCTION = "아래 입력(stdin)의 지시를 그대로 수행하고 결과만 출력하세요. 파일을 만들거나 도구를 쓰지 마세요."


class GeminiAdapter(Adapter):
    engine = "gemini"
    binary = "gemini"
    label = "Gemini CLI"

    def build(self, prompt: str, system: str, model: str, workdir: str) -> tuple[list[str], str]:
        cmd = [self.binary_path, "-p", INSTRUCTION]
        if model:
            cmd += ["-m", model]
        return cmd, merge_prompt(system, prompt)
