"""rd-ax-core 실행 진입점.

    python run.py --mode cli                       # 대화형 CLI (실제 LLM)
    python run.py --mode cli --mock                # API 키 없이 모의 LLM
    python run.py --mode cli --mock --once "..." --auto-approve   # 비대화형 E2E 드라이런
    python run.py --mode cli --mock --once "..." --auto-approve --stage2 "예산 500만 원, 6주 내 시연"
                                                   # PPT 후 Stage 2(WBS 엑셀)까지 드라이런 (v0.3)
    python run.py --mode cli --ingest 논문.pdf        # 문서를 프로젝트 지식창고에 등록
    python run.py --mode slack                     # Slack Socket Mode
    python run.py --mode all                       # v0.4: Slack + 웹 지휘통제실(http://localhost:8000) 동시 실행
    python run.py --mode api --mock                # v0.4: Slack 없이 지휘통제실만 (모의 LLM 데모)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from core.config import load_settings


def _setup_console() -> None:
    # Windows 콘솔(cp949)에서 한글/이모지 출력이 깨지지 않도록 UTF-8 로 전환
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="뷰티디바이스 선행연구팀 AI/AX Core v0.5")
    p.add_argument("--mode", choices=["cli", "slack", "all", "api"], default="cli",
                   help="cli | slack | all (Slack + 지휘통제실) | api (지휘통제실만)")
    p.add_argument("--port", type=int, default=None, help="지휘통제실 포트 (기본 DASHBOARD_PORT=8000)")
    p.add_argument("--mock", action="store_true", help="API 호출 없이 모의 LLM 사용")
    p.add_argument("--project", default="cli_demo", help="CLI 프로젝트 ID (Slack 은 채널 ID 사용)")
    p.add_argument("--once", metavar="MESSAGE", help="CLI: 요청 1건만 실행하고 종료")
    p.add_argument("--auto-approve", action="store_true", help="--once 와 함께: HumanGate 자동 승인")
    p.add_argument("--stage2", metavar="FEEDBACK", default=None,
                   help="--once 뒤에 Stage 2(상세 설계 + WBS 엑셀)를 이어서 실행 ('없음' 가능)")
    p.add_argument("--tradeoff", metavar="CHANGE", default=None,
                   help="--once 뒤에 사양 변경 영향도 분석을 이어서 실행")
    p.add_argument("--ingest", action="append", default=[], metavar="FILE",
                   help="CLI: 실행 전에 PDF/PPTX 를 프로젝트 지식창고에 등록 (여러 번 사용 가능)")
    p.add_argument("--env", default=None, help=".env 파일 경로 (기본: 프로젝트 루트의 .env)")
    return p.parse_args(argv)


async def main_async(args: argparse.Namespace) -> int:
    settings = load_settings(args.env, mock=True if args.mock else None)
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # 진행 로그는 화면에 따로 찍으므로 CLI 에서는 엔진 INFO 로그를 줄인다
    if args.mode == "cli":
        logging.getLogger("rdax.engine").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)

    if not settings.mock_llm and not settings.available_providers():
        print("LLM API 키가 없습니다. .env 를 채우거나 --mock 으로 실행하세요.", file=sys.stderr)
        return 2

    if args.mode == "cli":
        from adapters.cli_app import CliApp

        app = CliApp(settings, project=args.project)
        try:
            for path in args.ingest:
                await app.ingest(f'"{path}"')
            if args.once:
                result = await app.run_once(args.once, auto_approve=args.auto_approve)
                if result.kind != "error" and args.stage2 is not None:
                    result = await app.handle_line(f"/stage2 {args.stage2}") or result
                    app._show(result)
                if result.kind != "error" and args.tradeoff:
                    result = await app.handle_line(f"/tradeoff {args.tradeoff}") or result
                    app._show(result)
                return 1 if result.kind == "error" else 0
            if args.ingest:
                return 0
            await app.run()
            return 0
        finally:
            await app.engine.close()

    if args.mode == "slack":
        from adapters.slack_app import SlackAdapter

        adapter = SlackAdapter(settings)
        try:
            await adapter.start()
        finally:
            await adapter.engine.close()
        return 0

    # v0.4: --mode all / api → FastAPI 지휘통제실 + (all 이면) Slack 을 같은 이벤트 루프에서 동시 실행
    from core.api_server import serve_api
    from core.engine import Engine

    engine = Engine(settings)
    adapter = None
    if args.mode == "all":
        if settings.slack_bot_token and settings.slack_app_token:
            from adapters.slack_app import SlackAdapter

            adapter = SlackAdapter(settings, engine=engine)
        else:
            print("⚠️  SLACK_BOT_TOKEN / SLACK_APP_TOKEN 이 없어 Slack 없이 지휘통제실만 실행합니다.", file=sys.stderr)
    host = settings.dashboard_host
    port = args.port or settings.dashboard_port
    from core.mcp_client import port_open

    if port_open("127.0.0.1" if host == "0.0.0.0" else host, port):
        print(f"❌ 포트 {port} 를 이미 다른 프로그램이 쓰고 있습니다. 이미 실행 중인 창을 닫거나 --port 8010 처럼 바꿔 주세요.",
              file=sys.stderr)
        await engine.close()
        return 2
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    print(f"🖥️  지휘통제실: http://{shown}:{port}" + ("  (+ Slack 연결)" if adapter else ""))
    engine._spawn(engine.ensure_seed_knowledge())  # v0.62.1: 공통 시드 지식이 없으면 자동 적재
    try:
        jobs = [serve_api(engine, adapter, host=host, port=port)]
        if adapter is not None:
            jobs.append(adapter.start())
        await asyncio.gather(*jobs)
    finally:
        await engine.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    _setup_console()
    args = parse_args(argv)
    try:
        return asyncio.run(main_async(args))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
