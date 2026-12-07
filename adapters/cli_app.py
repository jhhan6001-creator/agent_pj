"""로컬 터미널 테스트용 CLI 어댑터.

명령
  /approve           HumanGate 승인 (다음 단계 진행)
  /revise <피드백>    조건 수정 / 피드백
  /view              전체 산출물 경로
  /charter           현재 PoC 헌장
  /quit              종료
그 외 입력은 팀장 요청으로 엔진에 전달된다.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from core.config import Settings
from core.engine import Engine, EngineResult, format_result
from core.schemas import Actor, IncomingEvent

HELP = ("명령: /approve · /revise <피드백> · /view · /charter · /ingest <파일경로> [tier] [domain] · /quit\n"
        "      (그 외 입력은 요청으로 처리. tier: project|company|domain, domain: general|hw|fw|me|regulatory)")


class CliApp:
    def __init__(self, settings: Settings, engine: Optional[Engine] = None, project: str = "cli_demo",
                 console: Optional[Console] = None):
        self.settings = settings
        self.engine = engine or Engine(settings)
        self.project_id = project
        self.thread_id = "cli_main"
        self.console = console or Console()
        self.actor = Actor(id="lead_01", name="팀장", role="lead")

    async def _progress(self, msg: str) -> None:
        self.console.print(f"[dim]{msg}[/dim]")

    def _show(self, result: EngineResult) -> None:
        style = {"gate": "yellow", "error": "red", "completed": "green"}.get(result.kind, "cyan")
        self.console.print(Panel(Text(format_result(result)), title=result.kind, border_style=style))
        if result.kind == "gate":
            self.console.print("[yellow]→ /approve 로 승인, /revise <피드백> 으로 수정 요청, /view 로 산출물 확인[/yellow]")

    async def send(self, message: str) -> EngineResult:
        event = IncomingEvent(
            event_id=f"cli_{uuid.uuid4().hex[:12]}", project_id=self.project_id, thread_id=self.thread_id,
            source="cli", actor=self.actor, message=message,
        )
        return await self.engine.handle_event(event, self._progress, project_name=self.project_id)

    async def handle_line(self, line: str) -> Optional[EngineResult]:
        line = line.strip()
        if not line:
            return None
        if line in ("/help", "/?"):
            self.console.print(HELP)
            return None
        if line == "/charter":
            project = self.engine.bb.get_project(self.project_id)
            self.console.print_json(json.dumps(project.charter.model_dump(), ensure_ascii=False))
            return None
        if line == "/approve":
            return await self.engine.resume(self.project_id, "approve", on_progress=self._progress)
        if line.startswith("/revise"):
            return await self.engine.resume(self.project_id, "revise", line[len("/revise"):].strip() or None,
                                            on_progress=self._progress)
        if line.startswith("/ingest"):
            await self.ingest(line[len("/ingest"):].strip())
            return None
        if line == "/view":
            return await self.engine.resume(self.project_id, "view")
        return await self.send(line)

    async def ingest(self, arg: str, tier: str = "project", domain: str = "general") -> list[dict]:
        """`/ingest "C:\\경로\\논문.pdf" company hw` — 따옴표로 감싼 경로(공백 포함) 지원."""
        import shlex

        try:
            parts = shlex.split(arg, posix=False)
        except ValueError:
            parts = [arg]
        if not parts:
            self.console.print("[red]사용법: /ingest <파일경로> [tier] [domain][/red]")
            return []
        path = parts[0].strip('"\'')
        if len(parts) > 1:
            tier = parts[1]
        if len(parts) > 2:
            domain = parts[2]
        results = await self.engine.ingest_attachments(self.project_id, [path], self._progress, tier=tier, domain=domain)
        if not results:
            self.console.print("[yellow]PDF/PPTX 파일만 등록할 수 있습니다.[/yellow]")
        for r in results:
            if "error" not in r:
                self.console.print(f"[green]등록: {r['source_file']} · {r['pages']}페이지 · 청크 {r['chunks']}개 · "
                                   f"{r['tier']}/{r['domain']} · 방식 {r['method']} · 임베딩 {r['embedding']}[/green]")
        return results

    async def run_once(self, message: str, auto_approve: bool = False) -> EngineResult:
        """비대화형 1회 실행 (드라이런). auto_approve 면 PPT 승인 게이트까지 자동 진행."""
        result = await self.send(message)
        self._show(result)
        if auto_approve:
            for _ in range(3):
                if result.kind != "gate":
                    break
                self.console.print("[yellow]→ (auto) /approve[/yellow]")
                result = await self.engine.resume(self.project_id, "approve", on_progress=self._progress)
                self._show(result)
        return result

    async def run(self) -> None:
        mode = "MOCK LLM" if self.settings.mock_llm else "실제 LLM"
        self.console.print(Panel(f"rd-ax-core CLI · 프로젝트: {self.project_id} · {mode}\n{HELP}", border_style="blue"))
        while True:
            try:
                line = await asyncio.to_thread(input, "\n팀장> ")
            except (EOFError, KeyboardInterrupt):
                break
            if line.strip() in ("/quit", "/exit", "/q"):
                break
            try:
                result = await self.handle_line(line)
            except Exception as exc:  # noqa: BLE001
                self.console.print(f"[red]오류: {exc}[/red]")
                continue
            if result is not None:
                self._show(result)
        await self.engine.close()
        self.console.print("종료합니다.")
