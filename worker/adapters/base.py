"""공통 CLI 실행기.

- 프롬프트는 stdin 으로 넘긴다 (Windows 명령줄 길이 한도 8~32K 자를 피하려고)
- 출력은 한 줄씩 읽어 on_event 로 스트리밍 → 대시보드 'AI 분석 작업 현황' 라이브 로그
- Windows 에서는 npm 으로 깐 CLI 가 claude.cmd / codex.cmd / gemini.cmd 라서 shutil.which 로 실제 경로를 찾는다
"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
from typing import Awaitable, Callable, Optional

EventFn = Optional[Callable[[str], Awaitable[None]]]


class AdapterError(RuntimeError):
    pass


class Adapter:
    engine = ""
    binary = ""
    label = ""

    def __init__(self, binary: Optional[str] = None, model: str = ""):
        self.binary_path = binary or shutil.which(self.binary) or ""
        self.model = model
        self.streaming = False
        self.inference_only = False

    @property
    def available(self) -> bool:
        return bool(self.binary_path)

    def build(self, prompt: str, system: str, model: str, workdir: str) -> tuple[list[str], str]:
        """(명령, stdin 텍스트)."""
        raise NotImplementedError

    def parse_line(self, line: str) -> tuple[Optional[str], Optional[str]]:
        """CLI 출력 한 줄 → (화면에 보일 진행 문구, 최종 결과 텍스트). 둘 다 없을 수 있다."""
        return (line.strip() or None), None

    def text_chunk(self, line: str) -> str:
        return ""

    def final_text(self, stdout_lines: list[str], workdir: str) -> str:
        return "\n".join(stdout_lines).strip()

    async def run(self, prompt: str, *, system: str = "", model: str = "", timeout_s: float = 300,
                  on_event: EventFn = None, workdir: str = "", on_chunk: EventFn = None, inference_only: bool = False) -> str:
        if not self.available:
            raise AdapterError(f"{self.binary} CLI 를 찾지 못했습니다. 설치 후 한 번 로그인하세요.")
        self.streaming = on_chunk is not None
        self.inference_only = inference_only
        cmd, stdin_text = self.build(prompt, system, model or self.model, workdir)
        env = {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0", "CI": "1"}
        env.pop("EZTEM_TOKEN", None)
        kwargs = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            cwd=workdir or None, env=env, **kwargs)
        lines: list[str] = []
        result: Optional[str] = None
        err_tail: list[str] = []

        async def feed() -> None:
            assert proc.stdin is not None
            proc.stdin.write(stdin_text.encode("utf-8"))
            await proc.stdin.drain()
            proc.stdin.close()

        async def read_out() -> None:
            nonlocal result
            assert proc.stdout is not None
            while True:
                raw = await proc.stdout.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                lines.append(line)
                if on_chunk is not None:
                    chunk = self.text_chunk(line)
                    if chunk:
                        await on_chunk(chunk)
                shown, final = self.parse_line(line)
                if final is not None:
                    result = final
                if shown and on_event is not None:
                    try:
                        await on_event(shown[:200])
                    except Exception:  # noqa: BLE001
                        pass

        async def read_err() -> None:
            assert proc.stderr is not None
            while True:
                raw = await proc.stderr.readline()
                if not raw:
                    break
                err_tail.append(raw.decode("utf-8", errors="replace").rstrip())
                del err_tail[:-20]

        try:
            await asyncio.wait_for(asyncio.gather(feed(), read_out(), read_err(), proc.wait()), timeout_s)
        except asyncio.TimeoutError as exc:
            proc.kill()
            raise AdapterError(f"{self.binary} 실행이 {int(timeout_s)}초 안에 끝나지 않았습니다.") from exc
        except asyncio.CancelledError:
            proc.kill()
            raise
        if proc.returncode not in (0, None):
            tail = " / ".join(x for x in err_tail[-5:] if x) or " / ".join(lines[-3:])
            raise AdapterError(f"{self.binary} 종료 코드 {proc.returncode}: {tail[:400]}")
        text = result if result is not None else self.final_text(lines, workdir)
        if not text.strip():
            raise AdapterError(f"{self.binary} 가 빈 결과를 돌려주었습니다. (로그인 만료? 터미널에서 '{self.binary}' 를 한 번 실행해 보세요)")
        return text.strip()


def merge_prompt(system: str, prompt: str) -> str:
    if not system.strip():
        return prompt
    return f"<system_instructions>\n{system.strip()}\n</system_instructions>\n\n{prompt}"


def get_adapter(engine: str, model: str = "") -> Adapter:
    from .claude_cli import ClaudeAdapter
    from .codex_cli import CodexAdapter
    from .gemini_cli import GeminiAdapter

    cls = {"claude": ClaudeAdapter, "codex": CodexAdapter, "gemini": GeminiAdapter}.get(engine)
    if cls is None:
        raise AdapterError(f"알 수 없는 엔진: {engine}")
    return cls(model=model)


def detect_engines() -> list[str]:
    return [e for e in ("claude", "codex", "gemini") if get_adapter(e).available]
