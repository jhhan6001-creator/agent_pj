"""MCP 서버 공통 실행기 (v0.4 5.1).

    python mcp_servers/rag_server.py                    # stdio (기존 방식, 본체가 하위 프로세스로 실행)
    python mcp_servers/rag_server.py --http --port 8001 # Streamable HTTP 상주 서버 (127.0.0.1)

HTTP 모드에서는 모든 요청에 `X-Lead-Token` 헤더가 LEAD_MCP_TOKEN 과 같아야 한다.
rd-ax-core 본체와 팀장님 Antigravity App 만 이 토큰을 안다. 기본 바인딩은 127.0.0.1 이라 같은 PC 에서만 접속된다.
"""
from __future__ import annotations

import argparse
import hmac
import json
import logging
import sys
from typing import Any, Awaitable, Callable

log = logging.getLogger("rdax.mcp.http")

ASGIApp = Callable[[dict, Callable[[], Awaitable[dict]], Callable[[dict], Awaitable[None]]], Awaitable[None]]


class LeadTokenMiddleware:
    """순수 ASGI 미들웨어: HTTP 요청의 X-Lead-Token 을 검사한다. (lifespan 등 다른 scope 는 그대로 통과)"""

    def __init__(self, app: ASGIApp, token: str):
        self.app = app
        self.token = token.encode("utf-8")

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        given = headers.get(b"x-lead-token", b"")
        if not self.token or not hmac.compare_digest(given, self.token):
            body = json.dumps({"error": "unauthorized", "detail": "X-Lead-Token 헤더가 없거나 틀렸습니다."},
                              ensure_ascii=False).encode("utf-8")
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json; charset=utf-8"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


def track_requester(mcp: Any) -> None:
    """Platform 4.29.0: 본체가 부른 도구는 요청한 사람 이름으로, 외부 AI 도구가 직접 부르면 「외부 AI 도구」 로 변경 이력을 남긴다."""
    from fastmcp.server.middleware import Middleware

    from core import change_log

    change_log.set_process_via("mcp")

    class Requester(Middleware):
        async def on_call_tool(self, context: Any, call_next: Any) -> Any:
            request = getattr(context.fastmcp_context, "request_context", None)
            meta = getattr(request, "meta", None)
            who = meta.get(change_log.META_KEY) if isinstance(meta, dict) else getattr(meta, change_log.META_KEY, None)
            with change_log.incoming(who):
                return await call_next(context)

    mcp.add_middleware(Requester())


def build_http_app(mcp: Any, token: str) -> Any:
    """FastMCP 서버 → `/mcp` 경로의 Streamable HTTP ASGI 앱 + 토큰 검사."""
    app = mcp.http_app(path="/mcp")
    wrapped = LeadTokenMiddleware(app, token)
    # uvicorn 은 lifespan 을 ASGI 로 전달하므로 래퍼만 넘기면 된다
    return wrapped


def _setup_stderr() -> None:
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def serve(mcp: Any, default_port: int) -> None:
    """서버 모듈의 `if __name__ == "__main__":` 에서 호출. 인자에 따라 stdio / HTTP 로 실행."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", action="store_true", help="Streamable HTTP 모드로 상주 실행")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args, _ = parser.parse_known_args()
    _setup_stderr()
    track_requester(mcp)
    if not args.http:
        mcp.run(show_banner=False)
        return

    import uvicorn

    from core.config import DEFAULT_LEAD_TOKEN, load_settings

    settings = load_settings()
    host = args.host or settings.mcp_host
    port = args.port or default_port
    if settings.lead_mcp_token == DEFAULT_LEAD_TOKEN:
        log.warning("LEAD_MCP_TOKEN 이 기본값입니다. .env 에서 바꿔 주세요.")
    log.info("MCP HTTP 서버 시작: http://%s:%d/mcp", host, port)
    uvicorn.run(build_http_app(mcp, settings.lead_mcp_token), host=host, port=port, log_level="warning")
