"""v0.5 보안 계층 (명세서 v0.5 3.2).

1. CloudflareAccessMiddleware (순수 ASGI, HTTP + WebSocket 모두 검사)
   - Cloudflare Tunnel 로 들어온 요청은 cloudflared 가 `Cf-Ray` / `Cf-Connecting-Ip` 헤더를 붙인다.
     (cloudflared 도 127.0.0.1 에서 접속하므로 IP 만으로는 외부/내부를 구분할 수 없다)
   - REQUIRE_CF_ACCESS=true 이면, 터널(또는 다른 PC)에서 온 요청은 Cloudflare Access 가 넣어 주는
     `Cf-Access-Authenticated-User-Email` 헤더가 있어야 통과한다. 이 PC 에서 직접(127.0.0.1) 접속하면 우회 허용.
   - CF_ACCESS_TEAM_DOMAIN + CF_ACCESS_AUD 까지 넣으면 `Cf-Access-Jwt-Assertion` JWT 서명도 검증한다(권장).
   - 확인된 이메일은 scope["state"]["user_email"] 에 기록 → 승인 시 Slack 감사 로그에 사용.
2. RateLimiter: 사용자(이메일 또는 IP)별 분당 요청 수 제한 (LLM 과금 폭탄 방지).
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections import deque
from typing import Any, Callable, Optional

log = logging.getLogger("rdax.security")
audit_log = logging.getLogger("rdax.audit")

EMAIL_HEADER = "cf-access-authenticated-user-email"
JWT_HEADER = "cf-access-jwt-assertion"
TUNNEL_HEADERS = ("cf-ray", "cf-connecting-ip", "cf-visitor")
LOOPBACK = ("127.0.0.1", "::1", "localhost", "testclient")
PUBLIC_PATHS = ("/health",)
LOCAL_USER = "local"


def _headers(scope: dict[str, Any]) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}


def client_host(scope: dict[str, Any]) -> str:
    client = scope.get("client")
    return client[0] if client else ""


def via_tunnel(headers: dict[str, str]) -> bool:
    return any(h in headers for h in TUNNEL_HEADERS)


def is_local_direct(scope: dict[str, Any], headers: Optional[dict[str, str]] = None) -> bool:
    """이 PC 에서 브라우저/스크립트로 직접 접속한 요청인지 (터널 경유 아님)."""
    headers = headers if headers is not None else _headers(scope)
    return client_host(scope) in LOOPBACK and not via_tunnel(headers)


class AccessJWTVerifier:
    """Cloudflare Access JWT 서명 검증 (https://<team>/cdn-cgi/access/certs 공개키)."""

    def __init__(self, team_domain: str, aud: str) -> None:
        self.team_domain = team_domain
        self.aud = aud
        self._client: Any = None
        self._lock = threading.Lock()

    def _jwks(self) -> Any:
        with self._lock:
            if self._client is None:
                from jwt import PyJWKClient  # PyJWT[crypto]

                self._client = PyJWKClient(f"https://{self.team_domain}/cdn-cgi/access/certs", cache_keys=True)
            return self._client

    def verify_sync(self, token: str) -> Optional[str]:
        import jwt

        try:
            key = self._jwks().get_signing_key_from_jwt(token).key
            claims = jwt.decode(token, key, algorithms=["RS256"], audience=self.aud,
                                issuer=f"https://{self.team_domain}")
        except Exception as exc:  # noqa: BLE001
            log.warning("Cloudflare Access JWT 검증 실패: %s", exc)
            return None
        return str(claims.get("email") or claims.get("common_name") or "") or None

    async def verify(self, token: str) -> Optional[str]:
        return await asyncio.to_thread(self.verify_sync, token)


class CloudflareAccessMiddleware:
    def __init__(self, app: Any, *, required: bool, verifier: Optional[AccessJWTVerifier] = None,
                 public_prefixes: tuple[str, ...] = ()) -> None:
        self.app = app
        self.required = required
        self.verifier = verifier
        self.public_prefixes = public_prefixes  # v0.6: PUBLIC_SHARE_LINKS=true 이면 ("/share/",)
        self._warned = False

    def _public(self, path: str) -> bool:
        return path in PUBLIC_PATHS or any(path.startswith(p) for p in self.public_prefixes)

    async def _identify(self, scope: dict[str, Any], headers: dict[str, str]) -> tuple[bool, Optional[str], str]:
        """(허용 여부, 이메일, 거부 사유)."""
        path = scope.get("path", "")
        local = is_local_direct(scope, headers)
        email = headers.get(EMAIL_HEADER, "").strip() or None
        if self.verifier is not None and (headers.get(JWT_HEADER) or not local):
            token = headers.get(JWT_HEADER, "")
            verified = await self.verifier.verify(token) if token else None
            if verified is None and not local and not self._public(path):
                return False, None, "Cloudflare Access 인증 토큰이 없거나 올바르지 않습니다."
            email = verified or (None if not local else email)
        if self._public(path):
            return True, email or (LOCAL_USER if local else None), ""
        if local:
            return True, email or LOCAL_USER, ""
        if self.required and not email:
            return False, None, "Cloudflare Access 로그인이 필요합니다. (허용된 이메일로 로그인하세요)"
        if not self.required and via_tunnel(headers) and not self._warned:
            self._warned = True
            log.warning("터널로 외부 요청이 들어왔지만 REQUIRE_CF_ACCESS 가 꺼져 있습니다. .env 에 REQUIRE_CF_ACCESS=true 를 권장합니다.")
        return True, email, ""

    async def __call__(self, scope: dict[str, Any], receive: Callable, send: Callable) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = _headers(scope)
        ok, email, reason = await self._identify(scope, headers)
        if not ok:
            log.warning("접근 거부 %s %s (ip=%s)", scope["type"], scope.get("path"),
                        headers.get("cf-connecting-ip") or client_host(scope))
            if scope["type"] == "websocket":
                await receive()  # websocket.connect
                await send({"type": "websocket.close", "code": 1008, "reason": "access denied"})
                return
            body = json.dumps({"detail": reason}, ensure_ascii=False).encode("utf-8")
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"application/json; charset=utf-8"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        scope.setdefault("state", {})
        scope["state"]["user_email"] = email
        scope["state"]["client_ip"] = headers.get("cf-connecting-ip") or client_host(scope)
        scope["state"]["local_direct"] = is_local_direct(scope, headers)  # v0.6 RBAC: LOCAL_DEV_ROLE 적용 여부
        await self.app(scope, receive, send)


class RateLimiter:
    """슬라이딩 윈도 방식의 경량 요청 제한기 (프로세스 메모리, 재시작 시 초기화)."""

    def __init__(self, limit: int, window_s: float = 60.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.limit = limit
        self.window_s = window_s
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        """(허용 여부, 다시 시도까지 남은 초)."""
        if self.limit <= 0:
            return True, 0
        now = self.clock()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) >= self.limit:
                return False, max(1, int(self.window_s - (now - q[0])) + 1)
            q.append(now)
            if len(self._hits) > 5000:  # 오래된 키 정리
                for k in [k for k, v in self._hits.items() if not v]:
                    del self._hits[k]
            return True, 0


def request_user(state: Any) -> Optional[str]:
    """미들웨어가 기록한 사용자 이메일 (이 PC 직접 접속이면 'local')."""
    return getattr(state, "user_email", None)


def user_label(state: Any) -> str:
    """Slack 감사 로그용 표시 이름."""
    email = request_user(state)
    return f"{email}님이" if email and email != LOCAL_USER else "팀장님이"


def limiter_key(state: Any) -> str:
    email = request_user(state)
    if email and email != LOCAL_USER:
        return f"user:{email}"
    return f"ip:{getattr(state, 'client_ip', '') or 'local'}"


def build_verifier(team_domain: str, aud: str) -> Optional[AccessJWTVerifier]:
    if team_domain and aud:
        return AccessJWTVerifier(team_domain, aud)
    if team_domain or aud:
        log.warning("CF_ACCESS_TEAM_DOMAIN 과 CF_ACCESS_AUD 를 둘 다 넣어야 JWT 서명 검증을 합니다. (지금은 이메일 헤더만 확인)")
    return None
