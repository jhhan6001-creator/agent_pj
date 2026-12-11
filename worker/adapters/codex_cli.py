"""Codex(ChatGPT 구독) CLI 어댑터: `codex exec --skip-git-repo-check --sandbox read-only -o <파일> -` (프롬프트는 stdin).

마지막 답변은 -o(--output-last-message) 파일에서 읽는다. stdout 은 진행 로그로만 쓴다.
ChatGPT Plus/Pro 로그인 상태여야 한다 (터미널에서 `codex login`).
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .base import Adapter, merge_prompt


class CodexAdapter(Adapter):
    engine = "codex"
    binary = "codex"
    label = "Codex"

    def build(self, prompt: str, system: str, model: str, workdir: str) -> tuple[list[str], str]:
        fd, path = tempfile.mkstemp(prefix="eztem_codex_", suffix=".txt")
        os.close(fd)
        self._out = path
        cmd = [self.binary_path, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "-o", path]
        if model:
            cmd += ["-m", model]
        cmd.append("-")
        return cmd, merge_prompt(system, prompt)

    def final_text(self, stdout_lines: list[str], workdir: str) -> str:
        path = getattr(self, "_out", "")
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace") if path else ""
        except OSError:
            text = ""
        finally:
            try:
                if path:
                    os.remove(path)
            except OSError:
                pass
        return text.strip() or super().final_text(stdout_lines, workdir)
