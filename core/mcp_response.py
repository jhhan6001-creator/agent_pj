"""v0.62: 조회형 MCP 도구 공통 JSON Envelope (명세서 v0.62 2장).

파이썬 함수가 `return []` 를 돌려주면 FastMCP/클라이언트 계층에서 빈 텍스트 블록("")으로 직렬화되어
호출한 에이전트(팀장 Antigravity 등)가 '정상 0건'과 '통신 오류'를 구분하지 못한다.
그래서 모든 조회형 도구는 최상위가 항상 하나의 JSON 객체인 아래 형식으로 돌려준다.

    {"ok": true,  "count": 0, "items": [], "filters": {...}, "message": "No matching records found"}
    {"ok": false, "count": 0, "items": [], "filters": {...}, "error_code": "RAG_UNAVAILABLE", "message": "..."}

본체(core/mcp_client.py)는 unwrap_items() 로 items 만 꺼내 쓰고, ok=false 면 MCPError 로 바꾼다.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Optional

log = logging.getLogger("rdax.mcp")


def ok_list(
    items: list[Any],
    filters: Optional[dict[str, Any]] = None,
    message: Optional[str] = None,
) -> dict[str, Any]:
    items = list(items or [])
    return {
        "ok": True,
        "count": len(items),
        "items": items,
        "filters": filters or {},
        "message": message or ("No matching records found" if not items else "Success"),
    }


def err_response(error_code: str, message: str, filters: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    return {
        "ok": False,
        "count": 0,
        "items": [],
        "filters": filters or {},
        "error_code": error_code,
        "message": message,
    }


def is_envelope(value: Any) -> bool:
    return isinstance(value, dict) and "ok" in value and "items" in value and "count" in value


class EnvelopeError(RuntimeError):
    def __init__(self, error_code: str, message: str):
        super().__init__(f"[{error_code}] {message}")
        self.error_code = error_code


def unwrap_items(value: Any) -> list[Any]:
    """Envelope → items. ok=false 면 EnvelopeError. (Envelope 가 아닌 옛 서버 응답 list 도 그대로 받아 준다)"""
    if is_envelope(value):
        if not value.get("ok"):
            raise EnvelopeError(str(value.get("error_code") or "ERROR"), str(value.get("message") or ""))
        return list(value.get("items") or [])
    if value in (None, ""):
        return []
    if isinstance(value, list):
        return value
    return [value]


async def guarded(error_code: str, filters: dict[str, Any], fn: Callable[[], Awaitable[list[Any]]],
                  message: Optional[str] = None) -> dict[str, Any]:
    """조회 함수를 실행해 Envelope 로 감싼다. 예외는 ok=false Envelope 로 바꾼다 (빈 문자열·예외 텍스트 대신)."""
    try:
        items = await fn()
    except (ValueError, KeyError) as exc:
        return err_response("INVALID_ARGUMENT", str(exc), filters)
    except Exception as exc:  # noqa: BLE001
        log.warning("%s 조회 실패: %s", error_code, exc, exc_info=True)
        return err_response(error_code, f"{type(exc).__name__}: {exc}", filters)
    return ok_list(items, filters, message)


def guarded_sync(error_code: str, filters: dict[str, Any], fn: Callable[[], list[Any]]) -> dict[str, Any]:
    try:
        items = fn()
    except (ValueError, KeyError) as exc:
        return err_response("INVALID_ARGUMENT", str(exc), filters)
    except Exception as exc:  # noqa: BLE001
        log.warning("%s 조회 실패: %s", error_code, exc, exc_info=True)
        return err_response(error_code, f"{type(exc).__name__}: {exc}", filters)
    return ok_list(items, filters)
