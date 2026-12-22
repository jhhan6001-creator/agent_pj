"""Claude / Gemini / OpenAI 통합 비동기 래퍼 (명세서 5.1).

공통 인터페이스
    await client.generate_text(provider, model, system_prompt, user_prompt, temperature=0.3)
        -> (text, usage)
    await client.generate_structured(provider, model, system_prompt, user_prompt, response_schema)
        -> (pydantic_instance, usage)

usage 형식: {"provider", "model", "input_tokens", "output_tokens"}

참고
- 최신 Claude/GPT 추론 모델은 temperature 같은 샘플링 파라미터를 거부하므로
  temperature 는 Gemini 에만 전달한다.
- Claude 는 effort(CLAUDE_EFFORT)로 추론 깊이를 조절하고, 안전 거절 시
  서버측 대체 모델(fallbacks="default")을 사용한다 (CLAUDE_FALLBACKS=off 로 끌 수 있음).
- MockLLMClient 는 API 호출 없이 동일 인터페이스로 결정적 결과를 돌려준다 (드라이런/테스트용).
"""
from __future__ import annotations

import asyncio
import base64
import contextvars
import hashlib
import inspect
from .text_integrity import garbled_in
from .families import family, HINT, PERSONAL_ONLY
import json
import logging
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator, Iterator, Literal, Optional, Protocol, TypeVar

from pydantic import BaseModel

from .config import DEFAULT_FAST_MODELS, Provider, Settings

log = logging.getLogger("rdax.llm")

T = TypeVar("T", bound=BaseModel)

CLAUDE_FALLBACK_BETA = "server-side-fallback-2026-07-01"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
# OpenRouter 모델 이름 = "<회사>/<모델>" (팀원이 선호 모델을 비워 두면 역할별 기본 모델을 이 접두어로 보낸다)
OPENROUTER_PREFIX = {"claude": "anthropic", "openai": "openai", "gemini": "google"}


# =============================================================================
# v0.8 BYOK: 요청한 팀원 (Slack 멘션 · 대시보드 실행) → 그 팀원의 개인 API 키 우선
# =============================================================================
@dataclass(frozen=True)
class Requester:
    email: str = ""            # 팀원 이메일 (users 표 기준, 소문자)
    slack_user_id: str = ""
    system: bool = False       # 시스템 백그라운드 작업 (요약·분류·임베딩) → 항상 팀 공용 키 + 경량 모델


_REQUESTER: contextvars.ContextVar[Optional[Requester]] = contextvars.ContextVar("rdax_requester", default=None)


def current_requester() -> Optional[Requester]:
    return _REQUESTER.get()


def set_requester(email: str = "", slack_user_id: str = "", *, system: bool = False) -> contextvars.Token:
    """이 asyncio 작업(과 여기서 만드는 하위 작업)의 요청자를 정한다. 반환 토큰으로 reset 가능."""
    return _REQUESTER.set(Requester((email or "").strip().lower(), slack_user_id or "", system))


@contextmanager
def requester_scope(email: str = "", slack_user_id: str = "", *, system: bool = False) -> Iterator[None]:
    token = set_requester(email, slack_user_id, system=system)
    try:
        yield
    finally:
        _REQUESTER.reset(token)


@contextmanager
def system_scope() -> Iterator[None]:
    """시스템 백그라운드 작업: 팀원 개인 키를 쓰지 않는다 (팀 공용 키 · 최저가 모델)."""
    cur = current_requester()
    token = _REQUESTER.set(Requester(cur.email if cur else "", cur.slack_user_id if cur else "", True))
    try:
        yield
    finally:
        _REQUESTER.reset(token)


@contextmanager
def system_api_scope() -> Iterator[None]:
    """v1.0 2-Tier 모델 전략: 공학 전문 리뷰 · 최종 PPT · 예상도 이미지 생성 등
    고부가가치 최종 산출물 단계에서 개인 구독 CLI 를 건너뛰고 AX 시스템 공용 고성능 API 를 사용한다."""
    cur = current_requester()
    token = _REQUESTER.set(Requester(cur.email if cur else "", cur.slack_user_id if cur else "", True))
    try:
        yield
    finally:
        _REQUESTER.reset(token)


def personal_route(credentials: Any, provider: str, model: str,
                   team_models: Optional[dict[str, str]] = None) -> Optional[dict[str, Any]]:
    """요청자의 개인 키로 갈 경로. 같은 제공사 키 → 그 키, 없으면 OpenRouter 키 → OpenRouter, 없으면 None.
    v0.92: 개인 키 영역은 Claude 차단 — anthropic 키는 쓰지 않고, OpenRouter 로 가는 claude 요청은
    팀 기본 GPT 모델(openai/…)로 바꿔 보낸다. (팀 공용 키 3순위의 claude 는 그대로)"""
    req = current_requester()
    if credentials is None or req is None or req.system or not req.email:
        return None
    try:
        keys = credentials.active_keys(req.email)
    except Exception:  # noqa: BLE001
        log.warning("개인 키 조회 실패", exc_info=True)
        return None
    keys = [k for k in keys if k.get("provider") != "anthropic" and k.get("engine_provider") != "claude"]
    same = next((k for k in keys if k["engine_provider"] == provider), None)
    if same:
        return {"provider": provider, "model": same["preferred_model"] or model, "api_key": same["api_key"],
                "billed_to": req.email, "byok": same["provider"]}
    router = next((k for k in keys if k["engine_provider"] == "openrouter"), None)
    if router:
        preferred = router["preferred_model"] or ""
        if preferred.lower().startswith("anthropic/") or "claude" in preferred.lower():
            preferred = ""
        if provider == "claude" or "claude" in (model or "").lower():
            m = preferred or f"openai/{(team_models or {}).get('openai') or 'gpt-5'}"
        else:
            m = preferred or f"{OPENROUTER_PREFIX.get(provider, provider)}/{model}"
        return {"provider": "openrouter", "model": m, "api_key": router["api_key"], "billed_to": req.email,
                "byok": "openrouter"}
    return None
MAX_OUTPUT_TOKENS = 16000
# Engine 2.12.0: 즉답 경로 경량 모델 (팀 공용 키). 주 모델로는 넘어가지 않는다
# Engine 3.0.0: 3-Tier 의 Fast 티어 기본값과 같다 (실제 값은 settings.fast_model_for · FAST_*_MODEL)
QUICK_MODELS: dict[str, str] = dict(DEFAULT_FAST_MODELS)
STREAM_CHUNK_CHARS = 24
Tier = Literal["fast", "balanced", "deep"]


def text_chunks(text: str, size: int = STREAM_CHUNK_CHARS) -> list[str]:
    """비스트리밍 결과를 화면 타이핑용 조각으로 나눈다 (줄바꿈 경계 우선)."""
    out: list[str] = []
    buf = ""
    for ch in text or "":
        buf += ch
        if len(buf) >= size or ch == "\n":
            out.append(buf)
            buf = ""
    if buf:
        out.append(buf)
    return out


def normalize_messages(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    """[{role, content}] → user/assistant 교대 형태 (첫 줄은 user, 연속 같은 역할은 합친다)."""
    out: list[dict[str, str]] = []
    for m in messages or []:
        role = "assistant" if str(m.get("role") or "") in ("assistant", "model") else "user"
        content = str(m.get("content") or "").strip()
        if not content:
            continue
        if not out and role == "assistant":
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + content
        else:
            out.append({"role": role, "content": content})
    return out


def flatten_messages(messages: list[dict[str, str]]) -> str:
    """비스트리밍 경로(개인 구독 CLI 등)용 단일 프롬프트."""
    msgs = normalize_messages(messages)
    if len(msgs) == 1:
        return msgs[0]["content"]
    return "\n\n".join(f"[{'사용자' if m['role'] == 'user' else 'AI'}]\n{m['content']}" for m in msgs)


class LLMError(RuntimeError):
    pass


class LLMTimeout(LLMError):
    """v0.61: 호출당 타임아웃(LLM_TIMEOUT_SECONDS) 초과. 일시 장애로 보고 재시도한다."""


# 일시적 장애로 보고 재시도/대체할 HTTP 상태 (과부하 503, 한도 429, Anthropic 과부하 529 등)
TRANSIENT_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}
_TRANSIENT_WORDS = ("unavailable", "overloaded", "resource_exhausted", "rate limit", "temporarily",
                    "timeout", "timed out", "deadline", "try again", "high demand")


# 크레딧 부족·키 오류: 재시도해도 소용없으므로 바로 다른 제공사로 넘긴다
_QUOTA_AUTH_STATUS = {401, 402, 403}
_AUTH_WORDS = ("invalid api key", "invalid_api_key", "incorrect api key", "api key not valid", "api_key_invalid",
               "authentication_error", "permission_denied", "permission denied", "unauthorized")
# Gemini 는 분당 한도 초과(429)에도 "exceeded your current quota" 문구를 쓰므로 크레딧 문구는 Gemini 에 적용하지 않는다
_CREDIT_WORDS = ("insufficient_quota", "exceeded your current quota", "credit balance", "billing details",
                 "out of credits")


def is_quota_or_auth_error(exc: BaseException, provider: Optional[str] = None) -> bool:
    """크레딧 소진 또는 인증 실패 여부 (예: OpenAI 429 insufficient_quota, 401 키 오류)."""
    body = getattr(exc, "body", None)
    code = ""
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict):
            code = str(err.get("code") or err.get("type") or "").lower()
    if code in ("insufficient_quota", "invalid_api_key", "billing_hard_limit_reached", "authentication_error",
                "permission_error"):
        return True
    for attr in ("status_code", "code", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int) and value in _QUOTA_AUTH_STATUS:
            return True
    text = str(exc).lower()
    if any(w in text for w in _AUTH_WORDS):
        return True
    return provider != "gemini" and any(w in text for w in _CREDIT_WORDS)


def is_transient_error(exc: BaseException) -> bool:
    """과부하·일시 장애 여부. 키 오류(401/403)나 잘못된 요청(400/404)은 False."""
    for attr in ("status_code", "code", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value in TRANSIENT_STATUS
    name = type(exc).__name__.lower()
    if any(k in name for k in ("timeout", "connection", "servererror", "overloaded", "ratelimit")):
        return True
    text = str(exc).lower()
    return any(w in text for w in _TRANSIENT_WORDS) or bool(re.search(r"\b(429|50[0234]|529)\b", text))


class LLMClientProtocol(Protocol):
    async def generate_text(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str, temperature: float = 0.3
    ) -> tuple[str, dict[str, Any]]: ...

    async def generate_structured(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str, response_schema: type[T],
        avoid: Optional[str] = None,
    ) -> tuple[T, dict[str, Any]]: ...

    async def generate_image(
        self, prompt: str, *, model: Optional[str] = None
    ) -> tuple[bytes, str, dict[str, Any]]:
        """v1.0 모의 이미지 생성 (유효한 1x1 PNG 반환)."""
        img_model = model or "gemini-3-pro-image"
        self.calls.append({"kind": "image", "provider": "gemini", "model": img_model, "prompt": prompt[:200]})
        await asyncio.sleep(self.delay)
        # 유효한 최소 1x1 PNG 바이트
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        return png, "image/png", self._bill("gemini", img_model, _usage("gemini", img_model, len(prompt) // 4, 120))

    async def generate_vision(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str,
        images: list[bytes], response_schema: Optional[type[T]] = None,
    ) -> tuple[Any, dict[str, Any]]: ...


def _usage(provider: str, model: str, input_tokens: Optional[int], output_tokens: Optional[int]) -> dict[str, Any]:
    """Core PR 5: token_source ∈ {actual, estimated, unavailable}. 제공사가 사용량을 주면 actual,
    둘 다 None(사용량 정보 없음)이면 unavailable — 0 과 구분한다."""
    return {
        "provider": provider,
        "model": model,
        "input_tokens": int(input_tokens or 0),
        "output_tokens": int(output_tokens or 0),
        "token_source": "unavailable" if input_tokens is None and output_tokens is None else "actual",
    }


def with_estimated_tokens(usage: dict[str, Any], prompt_text: str, output_text: Any) -> dict[str, Any]:
    """제공사 사용량이 없는 경로(Connect · 구독 CLI · PC 워커)는 0 대신 로컬 토큰 추정치를 따로 기록한다.
    input_tokens/output_tokens(과금 집계)는 그대로 두고 estimated_* 와 token_source=estimated 로 분리 집계한다."""
    if int(usage.get("input_tokens") or 0) or int(usage.get("output_tokens") or 0):
        return {**usage, "token_source": usage.get("token_source") or "actual"}
    from .context_packer import TokenCounter

    counter = TokenCounter.shared()
    if isinstance(output_text, BaseModel):
        output_text = output_text.model_dump_json()
    return {**usage, "token_source": "estimated", "tokenizer": counter.method,
            "estimated_input_tokens": counter.count(prompt_text or ""),
            "estimated_output_tokens": counter.count(str(output_text or ""))}


def _extract_json(text: str) -> str:
    """응답 텍스트에서 JSON 본문만 추출 (```json 펜스 허용)."""
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        return fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


class LLMClient:
    """실제 3사 SDK 래퍼. SDK 클라이언트는 처음 사용할 때 생성한다."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._anthropic = None
        self._openai = None
        self._gemini = None
        # 크레딧 부족/키 오류가 난 제공사는 일정 시간 건너뛴다 (provider -> 다시 시도할 시각)
        self._dead_until: dict[str, float] = {}
        self._dead_reason: dict[str, str] = {}
        # v0.8 BYOK: 팀원 개인 키 보관소 (Engine 이 연결) + 개인 키별 SDK 클라이언트 캐시
        self.credentials: Any = None
        self._keyed: dict[tuple[str, str], Any] = {}
        # v0.85: 요청한 팀원 PC 의 eztem-worker (레거시 · 로컬 폴더 브릿지용). Engine 이 연결
        self.workers: Any = None
        # v0.92: 1순위 = 서버 호스팅 내 AI 구독 (팀원별 격리 codex / gemini CLI 프로필, 추가 API 비용 0원). Engine 이 연결
        self.hosted_cli: Any = None
        self.connect_run: Any = None
        # Engine 3.3.0: Fast 티어 서킷 브레이커 · 지연 기반 순서
        #   (제공사, 모델) -> 다시 앞순위로 올릴 시각 / 최근 성공 응답 지연(EMA, ms)
        self._fast_cooldown_until: dict[tuple[str, str], float] = {}
        self._fast_latency_ms: dict[tuple[str, str], float] = {}

    # ------------------------------------------------------------ SDK 클라이언트
    def _keyed_client(self, kind: str, api_key: str) -> Any:
        ref = (kind, hashlib.sha256(api_key.encode()).hexdigest()[:16])
        if ref not in self._keyed:
            if kind == "claude":
                import anthropic
                self._keyed[ref] = anthropic.AsyncAnthropic(api_key=api_key)
            elif kind == "openai":
                import openai
                self._keyed[ref] = openai.AsyncOpenAI(api_key=api_key)
            elif kind == "openrouter":
                import openai
                self._keyed[ref] = openai.AsyncOpenAI(api_key=api_key, base_url=OPENROUTER_BASE_URL)
            else:
                from google import genai
                self._keyed[ref] = genai.Client(api_key=api_key)
        return self._keyed[ref]

    def _claude(self, api_key: Optional[str] = None):
        if api_key:
            return self._keyed_client("claude", api_key)
        if self._anthropic is None:
            import anthropic
            self._anthropic = anthropic.AsyncAnthropic(api_key=self.settings.api_keys.get("claude") or None)
        return self._anthropic

    def _oai(self, api_key: Optional[str] = None):
        if api_key:
            return self._keyed_client("openai", api_key)
        if self._openai is None:
            import openai
            self._openai = openai.AsyncOpenAI(api_key=self.settings.api_keys.get("openai") or None)
        return self._openai

    def _gem(self, api_key: Optional[str] = None):
        if api_key:
            return self._keyed_client("gemini", api_key)
        if self._gemini is None:
            from google import genai
            self._gemini = genai.Client(api_key=self.settings.api_keys.get("gemini") or None)
        return self._gemini

    def _claude_extra(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"output_config": {"effort": self.settings.claude_effort}}
        if self.settings.claude_fallbacks.lower() not in ("", "off", "none", "0", "false"):
            kwargs["betas"] = [CLAUDE_FALLBACK_BETA]
            kwargs["fallbacks"] = self.settings.claude_fallbacks
        return kwargs

    @staticmethod
    def _check_claude_stop(response: Any) -> None:
        if getattr(response, "stop_reason", None) == "refusal":
            details = getattr(response, "stop_details", None)
            raise LLMError(f"Claude 가 요청을 거절했습니다: {getattr(details, 'category', None)}")
        if getattr(response, "stop_reason", None) == "max_tokens":
            log.warning("Claude 응답이 max_tokens 에서 잘렸습니다.")

    async def generate_image(
        self, prompt: str, *, model: Optional[str] = None
    ) -> tuple[bytes, str, dict[str, Any]]:
        """v1.0: Nano Banana Pro (gemini-3-pro-image) 로 제품/기구 컨셉 예상도 이미지 생성."""
        if not self.settings.has_key("gemini"):
            raise LLMError("컨셉 예상도 이미지 생성에는 GEMINI_API_KEY 가 필요합니다.")
        img_model = model or self.settings.image_model
        from google.genai import types

        def _call() -> Any:
            return self._gem().models.generate_content(
                model=img_model,
                contents=prompt,
                config=types.GenerateContentConfig(response_modalities=["IMAGE", "TEXT"]),
            )

        resp = await asyncio.wait_for(asyncio.to_thread(_call), timeout=self.settings.llm_timeout_s)
        for cand in getattr(resp, "candidates", None) or []:
            content = getattr(cand, "content", None)
            for part in getattr(content, "parts", None) or []:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    raw = inline.data
                    if isinstance(raw, str):
                        raw = base64.b64decode(raw)
                    mime = str(getattr(inline, "mime_type", "") or "image/png")
                    um = getattr(resp, "usage_metadata", None)
                    usage = _usage(
                        "gemini", img_model,
                        getattr(um, "prompt_token_count", 0) if um else 0,
                        getattr(um, "candidates_token_count", 0) if um else 0,
                    )
                    return bytes(raw), mime, {**usage, "billed_to": "team", "kind": "image"}
        raise LLMError(f"{img_model} 응답에서 이미지를 추출하지 못했습니다.")

    # ------------------------------------------------------------ 재시도 + 제공사 자동 대체
    def is_healthy(self, provider: str) -> bool:
        """크레딧 부족/키 오류로 잠시 제외된 제공사가 아니면 True."""
        until = self._dead_until.get(provider)
        if until is None:
            return True
        if time.monotonic() >= until:
            self._dead_until.pop(provider, None)
            self._dead_reason.pop(provider, None)
            return True
        return False

    def mark_dead(self, provider: str, exc: BaseException) -> None:
        seconds = max(0.0, self.settings.llm_dead_provider_s)
        if seconds <= 0:
            return
        if provider not in self._dead_until:
            log.warning("%s 를 크레딧 부족/키 오류로 %.0f분간 건너뜁니다: %s", provider, seconds / 60, _short(exc))
        self._dead_until[provider] = time.monotonic() + seconds
        self._dead_reason[provider] = _short(exc)

    def _fallback_chain(self, provider: Provider, model: str, avoid: Optional[str] = None) -> list[tuple[Provider, str]]:
        chain: list[tuple[Provider, str]] = [(provider, model)]
        if not self.settings.llm_fallback:
            return chain
        others = [p for p in ("claude", "openai", "gemini") if p != provider and self.settings.has_key(p)]  # type: ignore[arg-type]
        if avoid in others:  # 교차 리뷰 등: 피하고 싶은 제공사는 맨 뒤로
            others.remove(avoid)
            others.append(avoid)
        for p in others:
            chain.append((p, self.settings.models[p]))  # type: ignore[index]
        healthy = [c for c in chain if self.is_healthy(c[0])]
        # 잠시 제외된 제공사는 맨 뒤로 (전부 제외 상태면 원래 순서대로 시도)
        return healthy + [c for c in chain if c not in healthy]

    @staticmethod
    def _job_prompt(job: dict[str, Any]) -> str:
        schema = job.get("schema")
        prompt = job["user"]
        if schema is not None:
            import json as _json

            prompt += ("\n\n[출력 형식] 아래 JSON Schema 를 따르는 JSON 객체 하나만 출력하세요. 설명·코드펜스 없이 JSON 만.\n"
                       + _json.dumps(schema.model_json_schema(), ensure_ascii=False))
        return prompt

    @staticmethod
    def _reject_garbled(result: Any, job: dict[str, Any]) -> None:
        """Engine 4.10.0: 한글이 깨진 답을 계획 · 산출물로 저장하기 전에 막는다. 답 내용은 기록하지 않는다.
        요청 자체에 깨진 글이 있으면(복원 문의, 옛 기억) 답이 인용했을 수 있어 여기서는 통과시키고, 계획은 엔진이 다시 본다."""
        value = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
        if garbled_in(value) and not garbled_in(str(job.get("user") or "")):
            log.warning("AI 답변의 한글이 깨져 저장하지 않았습니다.")
            raise LLMError("AI 답변의 한글이 깨져 저장하지 않았습니다. 트레이의 RD-AX Connect를 최신으로 업데이트한 뒤 다시 실행하세요.")

    async def _via_worker(self, provider: str, job: dict[str, Any]) -> Optional[tuple[Any, dict[str, Any]]]:
        """선택한 Connect PC를 우선하며 실패하면 호출을 중단한다. 미선택 시 기존 정책을 따른다.

        1-A (v0.92 우선): 서버 호스팅 프로필(codex / gemini)이 연결돼 있으면 그걸로 실행
        1-B (보조): 호스팅 프로필이 없고 레거시 PC 워커(eztem-worker)가 온라인이면 PC 워커로 실행
        에이전트가 claude 를 요청해도 연결된 GPT/Gemini 구독으로 매핑한다 (Claude 구독은 쓰지 않음)."""
        req = current_requester()
        if req is None or req.system or not req.email:
            return None
        schema = job.get("schema")
        prefs = getattr(self.workers, "prefs", None)
        if self.connect_run is None and prefs and prefs.selected_pc(req.email):
            raise LLMError("개인 PC 사용은 대시보드와 함께 실행해야 합니다.")
        if self.connect_run is not None:
            # 1.17.0: 에이전트 작업만 사용자가 직접 누른 「팀 엔진으로 실행」으로 넘길 수 있다
            requested = HINT.get() or provider
            # Legacy injected workers predate the family keyword. Never retry a failed paid call.
            params = inspect.signature(self.connect_run).parameters
            extra = {"family": requested} if ("family" in params or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())) else {}
            reply = await self.connect_run(req.email, job["system"] + "\n\n" + self._job_prompt(job),
                                           team_ok=not PERSONAL_ONLY.get(), **extra)
            if reply is not None:
                text, source = reply
                try:
                    result = schema.model_validate_json(_extract_json(text)) if schema is not None else text
                except Exception as exc:  # noqa: BLE001  (3.5.0: 원인이 보이는 한 줄로)
                    log.warning("%s 님의 내 PC AI 답을 구조로 읽지 못했습니다: %s", req.email, _short(exc))
                    raise LLMError("내 PC AI 답변을 과제 형식으로 읽지 못했습니다. 다시 시도하면 대부분 해결됩니다.") from exc
                self._reject_garbled(result, job)
                return result, with_estimated_tokens(
                    {"provider": "connect", "model": source, "worker": source, "billed_to": req.email,
                     **({"fallback_from": requested} if family("connect:" + source) != requested else {}),
                     "input_tokens": 0, "output_tokens": 0},
                    job["system"] + "\n\n" + self._job_prompt(job), text)
        if PERSONAL_ONLY.get():
            raise LLMError("검토 가능한 내 PC 구독을 연결하세요. 팀 API로 전환하지 않았습니다.")
        hosted = self.hosted_cli
        if hosted is not None and hosted.available(req.email):
            from .hosted_cli import HostedAuthExpired

            try:
                text, usage = await hosted.run(req.email, system=job["system"], prompt=self._job_prompt(job),
                                               provider=provider, timeout_s=self.settings.hosted_cli_timeout_s)
                result: Any = schema.model_validate_json(_extract_json(text)) if schema is not None else text
                self._reject_garbled(result, job)
            except HostedAuthExpired as exc:
                log.warning("%s 님의 내 AI 구독 로그인이 만료되었습니다 → 개인 키/팀 공용 키로 대체합니다: %s",
                            req.email, _short(exc))
                return None
            except Exception as exc:  # noqa: BLE001
                log.warning("%s 님의 내 AI 구독(서버) 실행 실패 → 개인 키/팀 공용 키로 대체합니다: %s", req.email, _short(exc))
                if "시간" in str(exc) or "초 안에" in str(exc):
                    hosted.mark_dead(req.email, 60)
                return None
            return result, with_estimated_tokens({**usage, "billed_to": req.email},
                                                 job["system"] + "\n\n" + self._job_prompt(job), text)
        hub = self.workers
        if hub is None or not hub.available(req.email):
            return None
        try:
            text, usage = await hub.run(req.email, system=job["system"], prompt=self._job_prompt(job), provider=provider)
            result = schema.model_validate_json(_extract_json(text)) if schema is not None else text
            self._reject_garbled(result, job)
        except Exception as exc:  # noqa: BLE001
            log.warning("%s 님의 AI 워커 실행 실패 → 개인 키/팀 공용 키로 대체합니다: %s", req.email, _short(exc))
            if "연결" in str(exc) or "시간 초과" in str(exc):
                hub.mark_dead(req.email, 60)
            return None
        return result, with_estimated_tokens({**usage, "billed_to": req.email, "worker": usage.get("engine", "")},
                                             job["system"] + "\n\n" + self._job_prompt(job), text)

    async def _resilient(self, kind: str, provider: Provider, model: str, call: Any,
                         avoid: Optional[str] = None, worker_job: Optional[dict[str, Any]] = None
                         ) -> tuple[Any, dict[str, Any]]:
        """call(provider, model) 를 재시도하고, 계속 과부하면 키가 있는 다른 제공사로 넘긴다.
        크레딧 부족(429 insufficient_quota)·키 오류(401/403)는 재시도 없이 바로 넘긴다.
        v0.92: 1순위 내 AI 구독(서버 호스팅 → 레거시 PC 워커) → 2순위 개인 API 키(BYOK) → 3순위 팀 공용 키."""
        retries = max(0, self.settings.llm_max_retries)
        last_exc: Optional[BaseException] = None
        origin = f"{provider}:{model}"
        if worker_job is not None:
            done = await self._via_worker(provider, worker_job)
            if done is not None:
                return done
        if PERSONAL_ONLY.get():
            raise LLMError("개인 구독만 사용하도록 설정된 검토입니다.")
        # v0.8 BYOK 1순위: 요청한 팀원의 개인 키. 실패하면 팀 공용 키로 이어서 (작업이 멈추지 않게)
        route = personal_route(self.credentials, provider, model, self.settings.models)
        if route is not None:
            dead_key = f"byok:{route['billed_to']}:{route['byok']}"
            if self.is_healthy(dead_key):
                try:
                    result, usage = await self._retrying(
                        kind, route["provider"], route["model"],
                        lambda p, m: call(p, m, route["api_key"]), retries)
                    return result, {**usage, "billed_to": route["billed_to"], "byok": route["byok"]}
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if is_quota_or_auth_error(exc, route["provider"]):
                        self.mark_dead(dead_key, exc)
                    log.warning("%s 님의 개인 키(%s) 호출 실패 → 팀 공용 키로 대체합니다: %s",
                                route["billed_to"], route["byok"], _short(exc))
        chain = self._fallback_chain(provider, model, avoid)
        for idx, (p, m) in enumerate(chain):
            try:
                result, usage = await self._retrying(kind, p, m, lambda p_, m_: call(p_, m_, None), retries)
                usage = {**usage, "billed_to": "team"}
                if route is not None:
                    usage["byok_failed"] = route["byok"]
                if (p, m) != (provider, model):
                    usage = {**usage, "fallback_from": origin}
                    log.warning("%s 호출을 %s:%s 로 대체해 완료했습니다.", kind, p, m)
                return result, usage
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                nxt = chain[idx + 1][0] if idx + 1 < len(chain) else None
                if is_quota_or_auth_error(exc, p):
                    self.mark_dead(p, exc)
                    log.warning("%s:%s 크레딧 부족/키 오류(%s). %s", p, m, _short(exc),
                                f"{nxt} 로 바로 대체합니다." if nxt else "대체할 제공사가 없습니다.")
                    continue
                if not is_transient_error(exc):
                    if idx == 0 and route is None:
                        raise
                    log.warning("대체 제공사 %s 실패(일시 장애 아님): %s", p, exc)
                    continue
                log.warning("%s:%s 재시도 %d회 후에도 실패. %s", p, m, retries,
                            f"{nxt} 로 대체합니다." if nxt else "대체할 제공사가 없습니다.")
        raise LLMError(f"모든 제공사 호출 실패 (마지막 오류: {_short(last_exc)})") from last_exc

    async def _retrying(self, kind: str, p: Provider, m: str, call: Any, retries: int) -> tuple[Any, dict[str, Any]]:
        """v0.61: tenacity 로 한 제공사를 재시도한다 (기본 3회, 2s → 4s → 8s + 지터).
        호출 1회마다 LLM_TIMEOUT_SECONDS(기본 180초) 타임아웃. 타임아웃·429·503 같은 일시 장애만 재시도하고,
        크레딧 부족/키 오류나 일시 장애가 아닌 오류는 바로 올려 보낸다(다른 제공사 대체는 _resilient 가 판단)."""
        from tenacity import AsyncRetrying, retry_if_exception, stop_after_attempt, wait_exponential, wait_random

        timeout = self.settings.llm_timeout_s if self.settings.llm_timeout_s > 0 else None
        base = max(0.0, self.settings.llm_retry_base_s)

        def retryable(exc: BaseException) -> bool:
            return is_transient_error(exc) and not is_quota_or_auth_error(exc, p)

        def before_sleep(state: Any) -> None:
            exc = state.outcome.exception() if state.outcome else None
            wait = getattr(state.next_action, "sleep", 0.0) if state.next_action else 0.0
            log.warning("%s:%s 일시 장애(%s). %.1f초 후 재시도 %d/%d", p, m, _short(exc), wait,
                        state.attempt_number, retries)

        async def once() -> tuple[Any, dict[str, Any]]:
            try:
                return await asyncio.wait_for(call(p, m), timeout)
            except asyncio.TimeoutError as exc:
                raise LLMTimeout(f"{kind} 호출이 {timeout:.0f}초 안에 끝나지 않았습니다 (timeout)") from exc

        retrying = AsyncRetrying(
            stop=stop_after_attempt(retries + 1),
            wait=wait_exponential(multiplier=base, exp_base=2, max=60) + wait_random(0, 1 if base > 0 else 0),
            retry=retry_if_exception(retryable), reraise=True, before_sleep=before_sleep)
        result: Optional[tuple[Any, dict[str, Any]]] = None
        async for attempt in retrying:
            with attempt:
                result = await once()
        assert result is not None
        return result

    async def generate_text(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str, temperature: float = 0.3
    ) -> tuple[str, dict[str, Any]]:
        return await self._resilient(
            "text", provider, model,
            lambda p, m, k: self._text_once(p, m, system_prompt, user_prompt, temperature, **_key(k)),
            worker_job={"system": system_prompt, "user": user_prompt})

    async def generate_structured(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str, response_schema: type[T],
        avoid: Optional[str] = None,
    ) -> tuple[T, dict[str, Any]]:
        return await self._resilient(
            "structured", provider, model,
            lambda p, m, k: self._structured_once(p, m, system_prompt, user_prompt, response_schema, **_key(k)),
            avoid=avoid, worker_job={"system": system_prompt, "user": user_prompt, "schema": response_schema})

    # ------------------------------------------------------------ Engine 2.12.0: 팀 공용 키 즉답 (경량 모델)
    def quick_routes(self) -> list[tuple[Provider, str]]:
        """즉답 · Fast 티어용 (제공사, 경량 모델) 후보. 팀 공용 키가 있는 제공사만, 주 모델로 넘어가지 않는다.
        Engine 3.0.0: FAST_PROVIDER 우선순위와 FAST_*_MODEL 을 따른다 (빈 값이면 그 제공사는 쓰지 않는다)."""
        s = self.settings
        out: list[tuple[Provider, str]] = []
        bp, bm = s.background_provider, s.background_model
        if bp in QUICK_MODELS and bm and s.has_key(bp):  # type: ignore[arg-type]
            out.append((bp, bm))  # type: ignore[arg-type]
        for p in s.fast_order():
            m = s.fast_model_for(p)
            if m and s.has_key(p) and all(r[0] != p for r in out):
                out.append((p, m))
        healthy = [r for r in out if self.is_healthy(r[0])]
        return healthy

    # ------------------------------------------------------------ Engine 3.3.0: Fast 티어 서킷 브레이커
    FAST_LATENCY_ALPHA = 0.3

    @staticmethod
    def is_fast_trip_error(exc: BaseException) -> bool:
        """429 · 503 · 시간 초과 등 Fast 후보를 잠시 뒤로 내릴 오류."""
        return isinstance(exc, (asyncio.TimeoutError, TimeoutError)) or is_transient_error(exc)

    def fast_cooling(self, provider: str, model: str) -> bool:
        until = self._fast_cooldown_until.get((provider, model))
        if until is None:
            return False
        if time.monotonic() >= until:
            self._fast_cooldown_until.pop((provider, model), None)
            return False
        return True

    def mark_fast_failure(self, provider: str, model: str, exc: BaseException) -> None:
        """Fast 후보가 429 · 503 · 시간 초과로 실패하면 FAST_COOLDOWN_SECONDS 동안 후보 맨 뒤로 내린다."""
        if not self.is_fast_trip_error(exc):
            return
        seconds = max(0.0, self.settings.fast_cooldown_s)
        if seconds <= 0:
            return
        if not self.fast_cooling(provider, model):
            log.warning("Fast %s:%s 를 %.0f초간 후보 맨 뒤로 내립니다: %s", provider, model, seconds, _short(exc))
        self._fast_cooldown_until[(provider, model)] = time.monotonic() + seconds
        self._fast_latency_ms.pop((provider, model), None)

    def record_fast_latency(self, provider: str, model: str, elapsed_s: float) -> None:
        """성공한 Fast 호출의 지연(첫 조각 또는 전체 응답)을 EMA 로 기록한다."""
        ms = max(0.0, elapsed_s * 1000.0)
        key = (provider, model)
        prev = self._fast_latency_ms.get(key)
        a = self.FAST_LATENCY_ALPHA
        self._fast_latency_ms[key] = ms if prev is None else (a * ms + (1 - a) * prev)
        self._fast_cooldown_until.pop(key, None)

    def fast_candidates(self) -> list[tuple[Provider, str]]:
        """Fast 티어 실제 시도 순서.
        1) 정상 후보 중 최근 성공 지연(EMA)이 측정된 후보를 빠른 순으로, 2) 미측정 후보는 설정 순서대로,
        3) 쿨다운 중인 후보는 맨 뒤 (전부 쿨다운이면 설정 순서대로 모두 시도)."""
        routes = self.quick_routes()
        warm = [r for r in routes if not self.fast_cooling(*r)]
        cold = [r for r in routes if r not in warm]
        order = {r: i for i, r in enumerate(routes)}
        warm.sort(key=lambda r: (0, self._fast_latency_ms[r]) if r in self._fast_latency_ms else (1, order[r]))
        return warm + cold

    def fast_status(self) -> list[dict[str, Any]]:
        """진단용: Fast 후보별 쿨다운 · 지연(EMA)."""
        now = time.monotonic()
        out = []
        for p, m in self.fast_candidates():
            until = self._fast_cooldown_until.get((p, m))
            out.append({"provider": p, "model": m,
                        "cooldown_s": round(max(0.0, until - now), 1) if until else 0.0,
                        "latency_ms": round(self._fast_latency_ms[(p, m)]) if (p, m) in self._fast_latency_ms else None})
        return out

    async def _quick_once(self, provider: Provider, model: str, system: str, prompt: str,
                          max_tokens: int, temperature: float = 0.2) -> tuple[str, dict[str, Any]]:
        # Engine 3.3.0: 최신 Claude 경량 모델은 temperature 를 거부한다 (TypeError) → Gemini 에만 전달
        if provider == "claude":
            resp = await self._claude().messages.create(
                model=model, max_tokens=max_tokens, system=system,
                messages=[{"role": "user", "content": prompt}])
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            return text, _usage(provider, model, resp.usage.input_tokens, resp.usage.output_tokens)
        if provider == "openai":
            resp = await self._oai().responses.create(model=model, instructions=system, input=prompt,
                                                      max_output_tokens=max_tokens)
            u = resp.usage
            return resp.output_text, _usage(provider, model, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))
        if provider == "gemini":
            from google.genai import types
            resp = await self._gem().aio.models.generate_content(
                model=model, contents=prompt,
                config=types.GenerateContentConfig(system_instruction=system or None, temperature=temperature,
                                                   max_output_tokens=max_tokens))
            u = resp.usage_metadata
            return resp.text or "", _usage(provider, model, getattr(u, "prompt_token_count", 0),
                                           getattr(u, "candidates_token_count", 0))
        raise LLMError(f"즉답 경로가 지원하지 않는 provider: {provider}")

    async def _fast_call(self, prompt: str, *, system: str, max_tokens: int, temperature: float,
                         retries: int) -> tuple[str, dict[str, Any]]:
        if not self.quick_routes():
            raise LLMError("즉답에 쓸 팀 공용 키(Gemini 또는 Claude)가 없습니다.")
        timeout = self.settings.quick_timeout_s if self.settings.quick_timeout_s > 0 else None
        last: Optional[BaseException] = None
        with system_scope():
            for attempt in range(retries + 1):
                for p, m in self.fast_candidates():
                    if not self.is_healthy(p):
                        continue
                    started = time.monotonic()
                    try:
                        text, usage = await asyncio.wait_for(
                            self._quick_once(p, m, system, prompt, max_tokens,
                                             **({} if temperature == 0.2 else {"temperature": temperature})),
                            timeout)
                        self.record_fast_latency(p, m, time.monotonic() - started)
                        return text, {**usage, "billed_to": "team", "kind": "quick"}
                    except Exception as exc:  # noqa: BLE001
                        last = exc
                        if is_quota_or_auth_error(exc, p):
                            self.mark_dead(p, exc)
                        else:
                            self.mark_fast_failure(p, m, exc)
                        log.warning("Fast %s:%s 실패(%d회차) → 다음 경량 모델: %s", p, m, attempt + 1, _short(exc))
                if last is not None and not is_transient_error(last):
                    break
        raise LLMError(f"즉답 실패: {_short(last)}")

    async def quick_answer(self, prompt: str, *, system: str = "", max_tokens: int = 600) -> tuple[str, dict[str, Any]]:
        """팀 공용 키 + 경량 모델로 짧게 답한다. 재시도 없이 짧은 타임아웃, 실패하면 다음 경량 모델로만 넘긴다.
        개인 구독 · 개인 키 · 주 모델 대체를 쓰지 않으므로 지연이 짧고 비용은 팀 공용(billed_to=team)으로 잡힌다."""
        return await self._fast_call(prompt, system=system, max_tokens=max_tokens, temperature=0.2, retries=0)

    async def quick_text(self, prompt: str, *, system_prompt: str = "", max_tokens: int = 800,
                         temperature: float = 0.2, system: str = "") -> tuple[str, dict[str, Any]]:
        """Engine 3.0.0 Fast 티어 직통: 팀 공용 경량 모델, QUICK_TIMEOUT_SECONDS(3.3.0 기본 10초), 일시 장애 1회 재시도.
        (text, usage) 를 돌려준다. 개인 구독 · 주 모델로 넘어가지 않는다."""
        return await self._fast_call(prompt, system=system_prompt or system, max_tokens=max_tokens,
                                     temperature=temperature, retries=1)

    async def fast_structured(self, system_prompt: str, user_prompt: str, response_schema: type[T]
                              ) -> tuple[T, dict[str, Any]]:
        """Engine 3.0.0: Fast 티어 구조화 출력 (라우터 분류용). 팀 공용 경량 모델만, 짧은 타임아웃.
        실패하면 LLMError → 호출 측이 종전(개인 구독 우선) 경로로 넘긴다."""
        routes = self.fast_candidates()
        if not routes:
            raise LLMError("Fast 티어에 쓸 팀 공용 키가 없습니다.")
        timeout = self.settings.quick_timeout_s if self.settings.quick_timeout_s > 0 else None
        last: Optional[BaseException] = None
        with system_scope():
            for p, m in routes:
                started = time.monotonic()
                try:
                    parsed, usage = await asyncio.wait_for(
                        self._fast_structured_once(p, m, system_prompt, user_prompt, response_schema), timeout)
                    self.record_fast_latency(p, m, time.monotonic() - started)
                    return parsed, {**usage, "billed_to": "team", "kind": "fast", "tier": "fast"}
                except Exception as exc:  # noqa: BLE001
                    last = exc
                    if is_quota_or_auth_error(exc, p):
                        self.mark_dead(p, exc)
                    else:
                        self.mark_fast_failure(p, m, exc)
                    log.warning("Fast 구조화 %s:%s 실패 → 다음: %s", p, m, _short(exc))
        raise LLMError(f"Fast 구조화 실패: {_short(last)}")

    async def _fast_structured_once(self, provider: Provider, model: str, system_prompt: str, user_prompt: str,
                                    response_schema: type[T]) -> tuple[T, dict[str, Any]]:
        if provider == "claude":
            resp = await self._claude().messages.parse(
                model=model, max_tokens=2048, system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}], output_format=response_schema)
            self._check_claude_stop(resp)
            parsed = getattr(resp, "parsed_output", None)
            if parsed is None:
                text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
                parsed = response_schema.model_validate_json(_extract_json(text))
            return parsed, _usage(provider, model, resp.usage.input_tokens, resp.usage.output_tokens)
        return await self._structured_once(provider, model, system_prompt, user_prompt, response_schema)

    async def stream_text(self, *, tier: Tier = "fast", system_prompt: str = "",
                          messages: list[dict[str, Any]], tools: Optional[list[dict[str, Any]]] = None,
                          max_tokens: int = 2048) -> AsyncIterator[dict[str, Any]]:
        """Engine 3.0.0 SSE 스트리밍. {"type":"delta","text"} · {"type":"tool_call","name","arguments"} ·
        {"type":"done","usage"} 를 차례로 낸다.
        - fast: 팀 공용 경량 모델 SDK 스트리밍 (도구 호출 지원). 첫 조각 전 실패하면 다음 경량 모델로 넘긴다.
        - balanced / deep: 실제 작업 경로 (개인 구독 → 개인 키 → 팀 공용 키). 스트리밍이 없는 경로라 결과를 조각으로 나눠 보낸다."""
        msgs = normalize_messages(messages)
        if not msgs:
            raise LLMError("메시지가 비어 있습니다.")
        if tier != "fast":
            if tier == "balanced":
                provider, model = self.settings.resolve_background()
            else:
                provider = self.settings.resolve_provider("claude")
                model = self.settings.model_for(provider)
            text, usage = await self.generate_text(provider, model, system_prompt, flatten_messages(msgs))
            for part in text_chunks(text):
                yield {"type": "delta", "text": part}
            yield {"type": "done", "usage": {**usage, "tier": tier}}
            return
        routes = self.fast_candidates()
        if not routes:
            raise LLMError("Fast 티어에 쓸 팀 공용 키가 없습니다.")
        # Engine 3.3.0: 첫 조각(TTFT)은 FAST_FIRST_TOKEN_SECONDS(기본 6초) 안에 와야 한다
        ttft = self.settings.fast_first_token_s
        first_timeout = ttft if ttft > 0 else None
        last: Optional[BaseException] = None
        for p, m in routes:
            emitted = False
            started = time.monotonic()
            gen = self._stream_once(p, m, system_prompt, msgs, tools, max_tokens)
            try:
                while True:
                    try:
                        ev = await (asyncio.wait_for(gen.__anext__(), first_timeout) if not emitted
                                    else gen.__anext__())
                    except StopAsyncIteration:
                        break
                    if not emitted:
                        self.record_fast_latency(p, m, time.monotonic() - started)
                    if ev.get("type") == "done":
                        ev = {**ev, "usage": {**(ev.get("usage") or {}), "billed_to": "team", "kind": "fast",
                                               "tier": "fast"}}
                    emitted = True
                    yield ev
                return
            except Exception as exc:  # noqa: BLE001
                last = exc
                if is_quota_or_auth_error(exc, p):
                    self.mark_dead(p, exc)
                elif not emitted:
                    self.mark_fast_failure(p, m, exc)
                if emitted:
                    raise
                log.warning("Fast 스트리밍 %s:%s 실패 → 다음: %s", p, m, _short(exc))
            finally:
                await gen.aclose()
        raise LLMError(f"Fast 스트리밍 실패: {_short(last)}")

    async def _stream_once(self, provider: Provider, model: str, system_prompt: str, msgs: list[dict[str, str]],
                           tools: Optional[list[dict[str, Any]]], max_tokens: int) -> AsyncIterator[dict[str, Any]]:
        if provider == "claude":
            kwargs: dict[str, Any] = {"model": model, "max_tokens": max_tokens, "system": system_prompt,
                                      "messages": msgs}
            if tools:
                kwargs["tools"] = [{"name": t["name"], "description": t.get("description", ""),
                                    "input_schema": t.get("parameters") or {"type": "object", "properties": {}}}
                                   for t in tools]
            async with self._claude().messages.stream(**kwargs) as st:
                async for text in st.text_stream:
                    if text:
                        yield {"type": "delta", "text": text}
                final = await st.get_final_message()
            for blk in final.content:
                if getattr(blk, "type", "") == "tool_use":
                    yield {"type": "tool_call", "name": blk.name, "arguments": dict(blk.input or {})}
            yield {"type": "done", "usage": _usage(provider, model, final.usage.input_tokens, final.usage.output_tokens)}
            return
        if provider == "gemini":
            from google.genai import types
            contents = [types.Content(role="user" if m_["role"] == "user" else "model",
                                      parts=[types.Part(text=m_["content"])]) for m_ in msgs]
            cfg: dict[str, Any] = {"system_instruction": system_prompt or None, "temperature": 0.3,
                                   "max_output_tokens": max_tokens}
            if tools:
                cfg["tools"] = [types.Tool(function_declarations=[
                    types.FunctionDeclaration(name=t["name"], description=t.get("description", ""),
                                              parameters_json_schema=t.get("parameters") or {"type": "object"})
                    for t in tools])]
                cfg["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
            stream = await self._gem().aio.models.generate_content_stream(
                model=model, contents=contents, config=types.GenerateContentConfig(**cfg))
            in_tok = out_tok = 0
            async for chunk in stream:
                for cand in (chunk.candidates or [])[:1]:
                    for part in (getattr(cand.content, "parts", None) or []):
                        if getattr(part, "function_call", None) is not None:
                            fc = part.function_call
                            yield {"type": "tool_call", "name": fc.name, "arguments": dict(fc.args or {})}
                        elif getattr(part, "text", None) and not getattr(part, "thought", False):
                            yield {"type": "delta", "text": part.text}
                u = chunk.usage_metadata
                if u is not None:
                    in_tok = getattr(u, "prompt_token_count", 0) or in_tok
                    out_tok = getattr(u, "candidates_token_count", 0) or out_tok
            yield {"type": "done", "usage": _usage(provider, model, in_tok, out_tok)}
            return
        # openai 등: 도구 없이 한 번에 받아 조각으로 보낸다
        text, usage = await self._quick_once(provider, model, system_prompt, flatten_messages(msgs), max_tokens)
        for part in text_chunks(text):
            yield {"type": "delta", "text": part}
        yield {"type": "done", "usage": usage}

    async def generate_image(
        self, prompt: str, *, model: Optional[str] = None
    ) -> tuple[bytes, str, dict[str, Any]]:
        """v1.0 모의 이미지 생성 (유효한 1x1 PNG 반환)."""
        img_model = model or "gemini-3-pro-image"
        self.calls.append({"kind": "image", "provider": "gemini", "model": img_model, "prompt": prompt[:200]})
        await asyncio.sleep(self.delay)
        # 유효한 최소 1x1 PNG 바이트
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        return png, "image/png", self._bill("gemini", img_model, _usage("gemini", img_model, len(prompt) // 4, 120))

    async def generate_vision(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str,
        images: list[bytes], response_schema: Optional[type[T]] = None,
    ) -> tuple[Any, dict[str, Any]]:
        return await self._resilient(
            "vision", provider, model,
            lambda p, m, k: self._vision_once(p, m, system_prompt, user_prompt, images, response_schema, **_key(k)))

    # ------------------------------------------------------------ v0.8: OpenRouter (팀원 BYOK 전용)
    async def _openrouter_once(self, model: str, system_prompt: str, parts: list[dict[str, Any]],
                               response_schema: Any, api_key: str) -> tuple[Any, dict[str, Any]]:
        """OpenAI 호환 Chat Completions. 구조화 출력은 JSON 모드 + 스키마 안내 후 pydantic 검증."""
        if not api_key:
            raise LLMError("OpenRouter 는 팀원 개인 키로만 호출합니다.")
        client = self._keyed_client("openrouter", api_key)
        kwargs: dict[str, Any] = {"model": model, "max_tokens": MAX_OUTPUT_TOKENS,
                                  "messages": _openrouter_messages(system_prompt, parts, response_schema)}
        if response_schema is not None:
            kwargs["response_format"] = {"type": "json_object"}
        resp = await client.chat.completions.create(**kwargs)
        text = (resp.choices[0].message.content or "") if resp.choices else ""
        u = getattr(resp, "usage", None)
        usage = _usage("openrouter", model, getattr(u, "prompt_tokens", 0), getattr(u, "completion_tokens", 0))
        if response_schema is None:
            return text, usage
        return response_schema.model_validate_json(_extract_json(text)), usage

    # ------------------------------------------------------------ 텍스트
    async def _text_once(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str, temperature: float = 0.3,
        api_key: Optional[str] = None,
    ) -> tuple[str, dict[str, Any]]:
        if provider == "openrouter":
            return await self._openrouter_once(model, system_prompt, [{"type": "text", "text": user_prompt}], None,
                                               api_key or "")
        if provider == "claude":
            resp = await self._claude(api_key).beta.messages.create(
                model=model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                **self._claude_extra(),
            )
            self._check_claude_stop(resp)
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            return text, _usage(provider, model, resp.usage.input_tokens, resp.usage.output_tokens)

        if provider == "openai":
            resp = await self._oai(api_key).responses.create(
                model=model, instructions=system_prompt, input=user_prompt,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
            u = resp.usage
            return resp.output_text, _usage(provider, model, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))

        if provider == "gemini":
            from google.genai import types
            resp = await self._gem(api_key).aio.models.generate_content(
                model=model,
                contents=user_prompt,
                config=types.GenerateContentConfig(system_instruction=system_prompt, temperature=temperature),
            )
            u = resp.usage_metadata
            return resp.text or "", _usage(provider, model, getattr(u, "prompt_token_count", 0), getattr(u, "candidates_token_count", 0))

        raise LLMError(f"알 수 없는 provider: {provider}")

    # ------------------------------------------------------------ 구조화 출력
    async def _structured_once(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str, response_schema: type[T],
        api_key: Optional[str] = None,
    ) -> tuple[T, dict[str, Any]]:
        if provider == "openrouter":
            return await self._openrouter_once(model, system_prompt, [{"type": "text", "text": user_prompt}],
                                               response_schema, api_key or "")
        if provider == "claude":
            resp = await self._claude(api_key).beta.messages.parse(
                model=model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                output_format=response_schema,
                **self._claude_extra(),
            )
            self._check_claude_stop(resp)
            parsed = resp.parsed_output
            if parsed is None:
                text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
                parsed = response_schema.model_validate_json(_extract_json(text))
            return parsed, _usage(provider, model, resp.usage.input_tokens, resp.usage.output_tokens)

        if provider == "openai":
            resp = await self._oai(api_key).responses.parse(
                model=model, instructions=system_prompt, input=user_prompt,
                text_format=response_schema, max_output_tokens=MAX_OUTPUT_TOKENS,
            )
            parsed = resp.output_parsed
            if parsed is None:
                parsed = response_schema.model_validate_json(_extract_json(resp.output_text))
            u = resp.usage
            return parsed, _usage(provider, model, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))

        if provider == "gemini":
            from google.genai import types
            resp = await self._gem(api_key).aio.models.generate_content(
                model=model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                ),
            )
            parsed = resp.parsed if isinstance(resp.parsed, response_schema) else None
            if parsed is None:
                parsed = response_schema.model_validate_json(_extract_json(resp.text or ""))
            u = resp.usage_metadata
            return parsed, _usage(provider, model, getattr(u, "prompt_token_count", 0), getattr(u, "candidates_token_count", 0))

        raise LLMError(f"알 수 없는 provider: {provider}")



    # ------------------------------------------------------------ 멀티모달 (v0.2)
    async def _vision_once(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str,
        images: list[bytes], response_schema: Optional[type[T]] = None, api_key: Optional[str] = None,
    ) -> tuple[Any, dict[str, Any]]:
        """PNG 이미지 + 텍스트 → 텍스트(또는 response_schema 구조화 출력)."""
        if provider == "openrouter":
            parts = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(img).decode()}}
                     for img in images]
            parts.append({"type": "text", "text": user_prompt})
            return await self._openrouter_once(model, system_prompt, parts, response_schema, api_key or "")
        if provider == "gemini":
            from google.genai import types
            parts: list[Any] = [types.Part.from_bytes(data=img, mime_type="image/png") for img in images]
            parts.append(user_prompt)
            config: dict[str, Any] = {"system_instruction": system_prompt}
            if response_schema is not None:
                config.update(response_mime_type="application/json", response_schema=response_schema)
            resp = await self._gem(api_key).aio.models.generate_content(
                model=model, contents=parts, config=types.GenerateContentConfig(**config))
            u = resp.usage_metadata
            usage = _usage(provider, model, getattr(u, "prompt_token_count", 0), getattr(u, "candidates_token_count", 0))
            if response_schema is None:
                return resp.text or "", usage
            parsed = resp.parsed if isinstance(resp.parsed, response_schema) else None
            return parsed or response_schema.model_validate_json(_extract_json(resp.text or "")), usage

        if provider == "claude":
            content: list[dict[str, Any]] = [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(img).decode()}}
                for img in images
            ]
            content.append({"type": "text", "text": user_prompt})
            kwargs: dict[str, Any] = dict(model=model, max_tokens=MAX_OUTPUT_TOKENS, system=system_prompt,
                                          messages=[{"role": "user", "content": content}], **self._claude_extra())
            if response_schema is None:
                resp = await self._claude(api_key).beta.messages.create(**kwargs)
                self._check_claude_stop(resp)
                text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
                return text, _usage(provider, model, resp.usage.input_tokens, resp.usage.output_tokens)
            resp = await self._claude(api_key).beta.messages.parse(output_format=response_schema, **kwargs)
            self._check_claude_stop(resp)
            parsed = resp.parsed_output
            if parsed is None:
                text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
                parsed = response_schema.model_validate_json(_extract_json(text))
            return parsed, _usage(provider, model, resp.usage.input_tokens, resp.usage.output_tokens)

        if provider == "openai":
            content_o: list[dict[str, Any]] = [
                {"type": "input_image", "image_url": "data:image/png;base64," + base64.b64encode(img).decode()}
                for img in images
            ]
            content_o.append({"type": "input_text", "text": user_prompt})
            inp = [{"role": "user", "content": content_o}]
            if response_schema is None:
                resp = await self._oai(api_key).responses.create(model=model, instructions=system_prompt, input=inp,
                                                          max_output_tokens=MAX_OUTPUT_TOKENS)
                u = resp.usage
                return resp.output_text, _usage(provider, model, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))
            resp = await self._oai(api_key).responses.parse(model=model, instructions=system_prompt, input=inp,
                                                     text_format=response_schema, max_output_tokens=MAX_OUTPUT_TOKENS)
            parsed = resp.output_parsed or response_schema.model_validate_json(_extract_json(resp.output_text))
            u = resp.usage
            return parsed, _usage(provider, model, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))

        raise LLMError(f"알 수 없는 provider: {provider}")


def _key(api_key: Optional[str]) -> dict[str, Any]:
    """개인 키가 있을 때만 api_key 인자를 넘긴다 (팀 공용 키 경로는 예전 시그니처 그대로)."""
    return {"api_key": api_key} if api_key else {}


def _openrouter_messages(system_prompt: str, parts: list[dict[str, Any]], schema: Any) -> list[dict[str, Any]]:
    sys_text = system_prompt
    if schema is not None:
        sys_text += ("\n\n반드시 아래 JSON Schema 를 따르는 JSON 객체 하나만 출력하세요. 설명 문장 금지.\n"
                     + json.dumps(schema.model_json_schema(), ensure_ascii=False))
    return [{"role": "system", "content": sys_text}, {"role": "user", "content": parts}]


def _short(exc: Optional[BaseException]) -> str:
    return (f"{type(exc).__name__}: {exc}"[:200]) if exc else "-"


# =============================================================================
# 모의 LLM (API 키 없이 E2E 드라이런/테스트)
# =============================================================================

_AGENT_MARK = re.compile(r"\[AGENT:([a-z_]+)\]")

def _mock_calc(name: str, expression: str, unit: str, **variables: float):
    from .schemas import CalcRequestLLM, NamedNumber

    return CalcRequestLLM(name=name, expression=expression, unit=unit,
                          variables=[NamedNumber(name=k, value=v) for k, v in variables.items()])


_MOCK_CALCS: dict[str, list[Any]] = {}


def _init_mock_calcs() -> None:
    if _MOCK_CALCS:
        return
    _MOCK_CALCS.update({
        "hw_eng": [
            _mock_calc("est_proto_cost_krw", "(rf_amp + mcu_board + ntc + pcb) * qty * 1.1", "원",
                       rf_amp=250000, mcu_board=40000, ntc=5000, pcb=250000, qty=2),
            _mock_calc("rf_power_w", "v_rms ** 2 / r_load", "W", v_rms=20, r_load=50),
        ],
        "me_eng": [
            _mock_calc("est_proto_cost_krw", "sla_print * 2 + cnc_jig + heatsink", "원",
                       sla_print=200000, cnc_jig=350000, heatsink=50000),
        ],
        "strategist": [
            _mock_calc("est_proto_cost_krw", "hw + me + fw_tools + test", "원",
                       hw=1188000, me=800000, fw_tools=300000, test=500000),
            _mock_calc("battery_hours", "capacity_mah * 3.7 / 1000 / avg_power_w", "h", capacity_mah=2000, avg_power_w=4.5),
        ],
    })


_MOCK_AGENT_TEXT: dict[str, tuple[str, list[str], dict[str, str]]] = {
    "researcher": (
        "RF 고주파 진피 가열 기전은 콜라겐 리모델링 가설과 정합",
        ["진피 40~45℃ 유지 시 콜라겐 수축·신생 보고 다수 [추정]", "경쟁사 A: 1MHz 모노폴라, 접촉 온도 센서 2개",
         "선행특허 KR10-XXXX 회피 포인트: 전극 패턴 형상"],
        {"참고문헌_수": "6"},
    ),
    "strategist": (
        "미용기기 범위 내 PoC 가능, 시제품 예산 적정",
        ["홈뷰티 RF 시장 연 12% 성장 [추정]", "출력·온도 제한 시 일반 미용기기 범위 유지 가능",
         "레드팀: 화상 민원 시 사업 중단 리스크"],
        {"est_proto_cost_krw": "18000000"},
    ),
    "planner": (
        "PoC 기획서: '42℃ 5분 유지로 탄력 개선' 가설 검증",
        ["KPI1: 피부 표면 42±1℃ 5분 유지", "KPI2: 팬텀 진피층 ΔT ≥ 3℃", "Go/No-Go: KPI 2개 모두 충족 시 Go"],
        {"검증_주차": "8"},
    ),
    "hw_eng": (
        "Eval-Kit + 커스텀 RF 드라이버 보드 조합 권장",
        ["상용 RF 앰프 모듈 + 자체 매칭 회로", "계측 포인트: 전극 전압/전류, NTC 2ch",
         "Mouser/Digikey 기준 시제품 BOM 약 120만원"],
        {"est_proto_cost_krw": "1200000"},
    ),
    "fw_eng": (
        "ESP32 기반 실험용 파라미터 튜닝/로깅 펌웨어",
        ["BLE 로 출력·듀티 실시간 튜닝", "과열(45℃)·접촉 해제·Watchdog 3중 인터락", "100Hz 온도 로깅 CSV 저장"],
        {},
    ),
    "me_eng": (
        "SLA 3D 프린팅 핸드피스 목업 + 팬텀 실험 지그",
        ["피부 접촉부 SUS304 전극 + 실리콘 가이드", "임시 방열: 알루미늄 히트싱크", "팬텀 고정 지그로 압력 일정 유지"],
        {"est_proto_cost_krw": "800000"},
    ),
    "pmo_wbs": (
        "Benchtop PoC → Working Mockup → 검증 3단계 10주 WBS",
        ["W1-3 Benchtop PoC", "W4-7 Working Mockup", "W8-10 효능·안전성 검증 및 시연"],
        {"총_주차": "10"},
    ),
    "ppt_builder": (
        "경영진 보고용 8장 스토리보드",
        ["1. 배경과 기회", "2. 핵심 가설과 KPI", "3. 시제품 구성과 예산"],
        {"슬라이드_수": "8"},
    ),
}


class MockLLMClient:
    """결정적 모의 LLM. `reject_first` 회만큼 2차 리뷰에서 REJECT 를 반환한다."""

    def __init__(self, reject_first: int = 0, delay: float = 0.0):
        self.reject_first = reject_first
        self.delay = delay
        self.calls: list[dict[str, Any]] = []
        self._review_calls = 0
        self.credentials: Any = None  # v0.8 BYOK: 실제 호출은 없지만 누구 키로 과금될지는 기록한다

    def _bill(self, provider: str, model: str, usage: dict[str, Any]) -> dict[str, Any]:
        route = personal_route(self.credentials, provider, model)
        payer = route["billed_to"] if route else "team"
        if self.calls:
            self.calls[-1]["billed_to"] = payer
            if route:
                self.calls[-1]["byok"] = route["byok"]
        # 모의 사용량은 글자 수/4 근사라 실제 사용량이 아니다 (Core PR 5: token_source 구분)
        return {**usage, "token_source": "estimated", "billed_to": payer, **({"byok": route["byok"]} if route else {})}

    async def generate_text(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str, temperature: float = 0.3
    ) -> tuple[str, dict[str, Any]]:
        self.calls.append({"kind": "text", "provider": provider, "model": model})
        await asyncio.sleep(self.delay)
        return f"[MOCK {provider}] {user_prompt[:200]}", self._bill(provider, model, _usage(provider, model, len(user_prompt) // 4, 50))

    def quick_routes(self) -> list[tuple[str, str]]:
        return [("gemini", QUICK_MODELS["gemini"])]

    async def quick_answer(self, prompt: str, *, system: str = "", max_tokens: int = 600) -> tuple[str, dict[str, Any]]:
        """Engine 2.12.0 모의 즉답: 프롬프트의 [질문] 줄을 그대로 되돌려 결정적으로 답한다."""
        self.calls.append({"kind": "quick", "provider": "gemini", "model": QUICK_MODELS["gemini"]})
        await asyncio.sleep(self.delay)
        q = next((ln[4:].strip() for ln in prompt.splitlines() if ln.startswith("[질문]")), prompt[:80])
        usage = _usage("gemini", QUICK_MODELS["gemini"], len(prompt) // 4, 40)
        return f"[MOCK 즉답] {q}", {**usage, "billed_to": "team", "kind": "quick"}

    async def quick_text(self, prompt: str, *, system_prompt: str = "", max_tokens: int = 800,
                         temperature: float = 0.2, system: str = "") -> tuple[str, dict[str, Any]]:
        return await self.quick_answer(prompt, system=system_prompt or system, max_tokens=max_tokens)

    async def fast_structured(self, system_prompt: str, user_prompt: str, response_schema: type[T]
                              ) -> tuple[T, dict[str, Any]]:
        """Engine 3.0.0 모의 Fast 구조화: 결정적 응답은 generate_structured 와 같고, 팀 공용 경량 모델로 기록한다."""
        parsed, usage = await self.generate_structured("gemini", QUICK_MODELS["gemini"], system_prompt, user_prompt,
                                                       response_schema)
        if self.calls:
            self.calls[-1]["tier"] = "fast"
            self.calls[-1]["billed_to"] = "team"
        return parsed, {**usage, "billed_to": "team", "kind": "fast", "tier": "fast"}

    async def stream_text(self, *, tier: str = "fast", system_prompt: str = "",
                          messages: list[dict[str, Any]], tools: Optional[list[dict[str, Any]]] = None,
                          max_tokens: int = 2048) -> AsyncIterator[dict[str, Any]]:
        """Engine 3.0.0 모의 스트리밍. 도구가 있으면 마지막 사용자 문장에서 키워드로 도구를 고르고,
        도구 결과 뒤에는 결과 요약을 조각으로 흘린다 (결정적)."""
        from .copilot import detect_clarify, detect_intent  # 지연 import (순환 방지)

        msgs = normalize_messages(messages)
        self.calls.append({"kind": "stream", "provider": "gemini", "model": QUICK_MODELS["gemini"], "tier": tier,
                           "tools": len(tools or [])})
        await asyncio.sleep(self.delay)
        last = msgs[-1]["content"] if msgs else ""
        usage = {**_usage("gemini", QUICK_MODELS["gemini"], len(system_prompt + last) // 4, 60),
                 "billed_to": "team", "kind": "fast", "tier": tier}
        if tools and not last.startswith("[도구 결과]"):
            intent = detect_intent(last)
            names = {t["name"] for t in tools}
            clar = detect_clarify(last) if "ask_clarification" in names else None
            if clar is not None:  # Engine 3.3.0: 모호한 요청 → 역질문 도구
                yield {"type": "tool_call", "name": "ask_clarification",
                       "arguments": {"question": clar[0], "options": clar[1]}}
                yield {"type": "done", "usage": usage}
                return
            if intent is not None and intent[0] in names:
                yield {"type": "tool_call", "name": intent[0], "arguments": intent[1]}
                yield {"type": "done", "usage": usage}
                return
        if last.startswith("[도구 결과]"):
            body = last[len("[도구 결과]"):].strip().splitlines()
            answer = "[MOCK 코파일럿] " + (body[0] if body else "처리했습니다.")
        else:
            answer = f"[MOCK 코파일럿] {last[:120]}"
        for part in text_chunks(answer):
            yield {"type": "delta", "text": part}
        yield {"type": "done", "usage": usage}

    async def generate_structured(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str, response_schema: type[T],
        avoid: Optional[str] = None,
    ) -> tuple[T, dict[str, Any]]:
        from . import schemas as s

        self.calls.append({"kind": "structured", "provider": provider, "model": model, "schema": response_schema.__name__})
        await asyncio.sleep(self.delay)
        usage = self._bill(provider, model, _usage(provider, model, len(system_prompt + user_prompt) // 4, 300))

        if response_schema is s.RouterDecisionLLM:
            return self._route(user_prompt), usage  # type: ignore[return-value]
        if response_schema is s.AgentOutputLLM:
            m = _AGENT_MARK.search(system_prompt)
            return self._agent(m.group(1) if m else "researcher", user_prompt), usage  # type: ignore[return-value]
        if response_schema is s.PPTAgentOutputLLM:
            return self._ppt_agent(), usage  # type: ignore[return-value]
        if response_schema is s.PMOAgentOutputLLM:
            return self._pmo_agent(user_prompt), usage  # type: ignore[return-value]
        if response_schema is s.SearchQueriesLLM:
            return s.SearchQueriesLLM(market_query="홈뷰티 RF 리프팅 디바이스 경쟁 제품",  # type: ignore[return-value]
                                      pubmed_query="radiofrequency skin tightening collagen",
                                      patent_query="radiofrequency skin treatment device electrode temperature"), usage
        if response_schema is s.CharterUpdateLLM:
            return self._charter_from(self._current_message(user_prompt)), usage  # type: ignore[return-value]
        if response_schema is s.RuleCandidateLLM:
            m = re.search(r"<feedback>\s*(.+)", user_prompt)
            line = (m.group(1) if m else user_prompt).strip().splitlines()[0][:160] if user_prompt.strip() else ""
            return s.RuleCandidateLLM(reusable=bool(line), domain="general",  # type: ignore[return-value]
                                      rule_text=f"[MOCK 규칙] {line}" if line else ""), usage
        if response_schema in (s.CritiqueLLM, s.ResponsesLLM, s.RulingsLLM):
            return response_schema(), usage
        if response_schema is s.ReviewLLM:
            self._review_calls += 1
            if self._review_calls <= self.reject_first:
                return s.ReviewLLM(  # type: ignore[return-value]
                    decision="REJECT",
                    issues=[s.ReviewIssue(
                        severity="major", category="grounding",
                        description="[MOCK] 수치 근거 출처가 없음",
                        fix_instruction="각 수치에 출처 또는 [추정] 표기를 추가하라",
                    )],
                ), usage
            return s.ReviewLLM(decision="PASS", advisory_notes=["[MOCK] 양산 이관 시 EMC 검토 필요"]), usage  # type: ignore[return-value]
        from . import schemas_v07 as v7

        if response_schema is v7.ProjectBriefLLM:
            return self._brief(user_prompt), usage  # type: ignore[return-value]
        if response_schema is v7.ResearchPlanLLM:
            return v7.ResearchPlanLLM(  # type: ignore[return-value]
                questions=["[MOCK] 핵심 기전과 정량 파라미터는?", "[MOCK] 선행특허 회피 포인트는?",
                           "[MOCK] 핵심 부품·소재 사양은?"],
                pubmed_query="radiofrequency skin tightening collagen", literature_query="GaN FET oscillator efficiency",
                patent_query="radiofrequency skin treatment device electrode", regulatory_query="미용기기 의료기기 경계 RF",
                market_query="홈뷰티 RF 디바이스 경쟁 제품", part_query="GaN FET datasheet application note"), usage
        if response_schema is v7.SubAgentFindingsLLM:
            return self._findings(user_prompt), usage  # type: ignore[return-value]
        if response_schema is v7.ImprovementLLM:
            return self._improvement(user_prompt), usage  # type: ignore[return-value]
        from . import plan_architect as pa

        if response_schema is pa.PlanDraftLLM:
            return self._plan_draft(user_prompt), usage  # type: ignore[return-value]
        raise LLMError(f"MockLLMClient 가 모르는 스키마: {response_schema.__name__}")

    @staticmethod
    def _plan_draft(user_prompt: str):
        """Engine 3.1.0 모의 과제 계획: 유형 산출물이면 제작 · 측정, 무형이면 조사 · 분석 중심. 의견이 있으면 한 단계를 더한다."""
        from . import plan_architect as pa

        S = pa.PlanStageLLM
        tangible = "유형 산출물" in user_prompt
        if tangible:
            stages = [S(title="[MOCK] 요구 사양 정의", goal="목표 사양을 수치로 정한다.", stage_deliverable="요구 사양서",
                        handoff_criteria="사양 수치 팀 합의", owner_discipline="planner", duration_days=3),
                      S(title="[MOCK] 회로 설계 · 보드 제작", goal="1차 보드를 만든다.", stage_deliverable="1차 보드 · 회로도",
                        handoff_criteria="보드 전원 투입 성공", owner_discipline="hw", duration_days=10),
                      S(title="[MOCK] 측정 · 검증", goal="목표 사양 충족 여부를 측정한다.", stage_deliverable="측정 리포트",
                        handoff_criteria="핵심 사양 3종 측정 완료", owner_discipline="hw", duration_days=7)]
        else:
            stages = [S(title="[MOCK] 선행 조사", goal="문헌 · 특허를 모은다.", stage_deliverable="근거 매트릭스",
                        handoff_criteria="핵심 질문별 근거 2건 이상", owner_discipline="planner", duration_days=5),
                      S(title="[MOCK] 분석 · 정리", goal="근거를 분석해 결론을 낸다.", stage_deliverable="분석 메모",
                        handoff_criteria="결론 초안 팀 검토", owner_discipline="planner", duration_days=5),
                      S(title="[MOCK] 보고서 작성", goal="최종 보고서를 쓴다.", stage_deliverable="최종 보고서",
                        handoff_criteria="팀장 승인", owner_discipline="lead", duration_days=4)]
        if "<team_comments>" in user_prompt and "<team_comments></team_comments>" not in user_prompt:
            stages.insert(len(stages) - 1, S(title="[MOCK] 의견 반영 추가 검토", goal="팀 의견에서 나온 보완 항목을 확인한다.",
                                             stage_deliverable="보완 검토 메모", handoff_criteria="보완 항목 확인",
                                             owner_discipline="planner", duration_days=3))
        return pa.PlanDraftLLM(summary="[MOCK] 최종 산출물에서 거꾸로 짠 맞춤 단계 계획이다.",
                               definition_of_done="[MOCK] 최종 산출물 완성 · 팀장 승인", stages=stages)

    # ---------------------------------------------------------------- v0.7 mock
    @staticmethod
    def _brief(user_prompt: str):
        from . import schemas_v07 as v7

        text = user_prompt
        track = "integrated_poc"
        for keys, t in ((("GaN", "발진", "회로", "소자"), "circuit_device"),
                        (("펌웨어", "알고리즘", "피드백 제어"), "fw_algorithm"),
                        (("접착", "소재", "방열", "실리콘"), "material_me"),
                        (("특허", "타당성", "선행기술"), "tech_patent_study")):
            if any(k in text for k in keys):
                track = t
                break
        m = re.search(r"<title_hint>\s*(.+?)\s*</title_hint>", text, re.S)
        title = (m.group(1).strip() if m else "") or "[MOCK] 신규 선행과제"
        W = v7.WorkPackageLLM
        # 3.5.0: 개요서 수정 지시를 목적에 반영 (실시간 수정 · 바뀐 항목 표시 시험용)
        ins = re.search(r"<revision_instruction>.*?\n(.+?)\n</revision_instruction>", text, re.S)
        purpose = f"[MOCK] 지시 반영: {ins.group(1).strip()[:160]}" if ins else "[MOCK] 핵심 성능을 시제품으로 검증한다."
        return v7.ProjectBriefLLM(
            purpose=purpose,
            title=title[:80], necessity="[MOCK] 기존 방식의 효율·안전 한계를 넘기 위해 지금 검증이 필요하다.",
            background="[MOCK] 업로드 자료와 스레드 대화를 바탕으로 재구성한 배경이다.",
            evidence=[v7.BriefEvidenceLLM(point="[MOCK] 업로드 자료의 핵심 수치", source="첨부 p.1")],
            core_technologies=["[MOCK] 핵심 기술 A"], materials_parts=["[MOCK] 부품 A"], equipment=["오실로스코프"],
            work_packages=[W(name="문헌·특허 조사", discipline="기획", start_week=1, duration_weeks=1, deliverable="근거표"),
                           W(name="설계·시뮬레이션", discipline="HW", start_week=2, duration_weeks=2, deliverable="회로도"),
                           W(name="검증", discipline="공통", start_week=4, duration_weeks=2, deliverable="검증 리포트")],
            total_weeks=6, recommended_track=track, track_reason="[MOCK] 키워드 기반 추천",
            skippable=["기구(ME)"] if track == "circuit_device" else [], open_questions=["[MOCK] 목표 효율?"])

    @staticmethod
    def _findings(user_prompt: str):
        from . import schemas_v07 as v7

        claims = []
        for m in re.finditer(r"\[[A-Z][\w]*\] type=(\w+) ref=(\S+)[^\n]*\n\s*(.*)", user_prompt):
            st, ref, excerpt = m.group(1), m.group(2), m.group(3)
            nums = re.findall(r"\d+(?:\.\d+)?\s*(?:°C|℃|MHz|kHz|%|W)", excerpt)
            claims.append(v7.ClaimLLM(rq_topic="[MOCK] 핵심 기전", claim_summary=f"[MOCK] {excerpt[:80]}",
                                      quantitative_data=nums[0] if nums else "", source_type=st, source_ref=ref,
                                      source_excerpt=excerpt[:200]))
        claims.append(v7.ClaimLLM(rq_topic="[MOCK] 핵심 기전", claim_summary="[MOCK] 출처에 없는 주장 (검증 테스트용)",
                                  quantitative_data="99 %", source_type="web",
                                  source_ref="https://example.org/not-in-sources"))
        return v7.SubAgentFindingsLLM(claims=claims[:6], gaps=["[MOCK] 장기 안전성 자료 부족"])

    @staticmethod
    def _improvement(user_prompt: str):
        from . import schemas_v07 as v7

        m = re.search(r"<feedback>\s*(.+?)\s*</feedback>", user_prompt, re.S)
        fb = (m.group(1) if m else user_prompt).strip()
        bucket = "ENGINEERING"
        for keys, b in ((("검색", "RAG", "문서를 못", "구버전"), "RETRIEVAL"),
                        (("근거", "출처", "논문", "데이터시트"), "RESEARCH"),
                        (("일정", "기구 작업", "WBS", "작업분해", "불필요한"), "PLANNING")):
            if any(k in fb for k in keys):
                bucket = b
                break
        out = v7.ImprovementLLM(bucket=bucket, symptom=f"[MOCK] {fb.splitlines()[0][:120]}")
        if bucket == "RETRIEVAL":
            out.synonyms = [v7.SynonymLLM(term="GaN", expansions=["질화갈륨", "gallium nitride"])]
        elif bucket == "RESEARCH":
            out.research_query_hint = "[MOCK] 핵심 소자 공식 데이터시트를 반드시 1건 이상 인용"
        elif bucket == "PLANNING":
            out.wbs_note = "[MOCK] 회로·소자 트랙에는 기구 작업을 넣지 않는다"
            out.schedule_factor = 1.2
        else:
            out.rule_domain = "hw"
            out.rule_text = f"[MOCK 규칙] {fb.splitlines()[0][:100]}"
        return out

    async def generate_image(
        self, prompt: str, *, model: Optional[str] = None
    ) -> tuple[bytes, str, dict[str, Any]]:
        """v1.0 모의 이미지 생성 (유효한 1x1 PNG 반환)."""
        img_model = model or "gemini-3-pro-image"
        self.calls.append({"kind": "image", "provider": "gemini", "model": img_model, "prompt": prompt[:200]})
        await asyncio.sleep(self.delay)
        # 유효한 최소 1x1 PNG 바이트
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        return png, "image/png", self._bill("gemini", img_model, _usage("gemini", img_model, len(prompt) // 4, 120))

    async def generate_vision(
        self, provider: Provider, model: str, system_prompt: str, user_prompt: str,
        images: list[bytes], response_schema: Optional[type[T]] = None,
    ) -> tuple[Any, dict[str, Any]]:
        """모의 Vision: 프롬프트의 <page_text> 를 그대로 구조화 마크다운처럼 돌려주고, QA 는 항상 통과."""
        self.calls.append({"kind": "vision", "provider": provider, "model": model, "images": len(images),
                           "schema": response_schema.__name__ if response_schema else None})
        await asyncio.sleep(self.delay)
        usage = self._bill(provider, model, _usage(provider, model, 258 * len(images), 100))
        if response_schema is None:
            m = re.search(r"<page_text>\s*(.*?)\s*</page_text>", user_prompt, re.S)
            text = (m.group(1) if m else "").strip()
            return f"## [MOCK 멀티모달 파싱]\n\n{text or '(텍스트 없음)'}", usage
        fields = response_schema.model_fields
        data: dict[str, Any] = {}
        if "passed" in fields:
            data["passed"] = True
        if "issues" in fields:
            data["issues"] = []
        return response_schema.model_validate(data), usage

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _current_message(user_prompt: str) -> str:
        m = re.search(r"<request>\s*(.*?)\s*</request>", user_prompt, re.S)
        return m.group(1) if m else user_prompt

    @staticmethod
    def _charter_from(msg: str):
        from . import schemas as s

        updates = s.CharterUpdateLLM()
        budget = re.search(r"(\d[\d,]*)\s*만\s*원", msg)
        if budget:
            updates.proto_budget_krw = int(budget.group(1).replace(",", "")) * 10_000
        weeks = re.search(r"(\d+)\s*주", msg)
        if weeks:
            updates.target_demo_weeks = int(weeks.group(1))
        hyp = re.search(r"가설[은는:]?\s*['\"“]?([^'\"”.\n]+)", msg)
        if hyp:
            updates.core_hypothesis = hyp.group(1).strip()
        return updates

    def _pmo_agent(self, user_prompt: str):
        from . import schemas as s

        budget = 20_000_000
        weeks = 10
        m = re.search(r'"proto_budget_krw":\s*(\d+)', user_prompt)
        if m:
            budget = int(m.group(1))
        m = re.search(r'"target_demo_weeks":\s*(\d+)', user_prompt)
        if m:
            weeks = max(3, int(m.group(1)))
        b1, b2 = max(1, weeks * 3 // 10), max(2, weeks * 7 // 10)
        unit = budget // 20
        T = s.WBSTask
        tasks = [
            T(task_id="T1.1", phase="Benchtop_PoC", discipline="Planner", task_name="PoC 가설·KPI 측정 프로토콜 확정",
              deliverable="실험 계획서", start_week=1, duration_weeks=1, est_cost_krw=0),
            T(task_id="T1.2", phase="Benchtop_PoC", discipline="HW", task_name="RF 앰프 Eval-Kit 구성·파형 측정",
              deliverable="구동 파형 측정 데이터", start_week=1, duration_weeks=b1, est_cost_krw=unit * 4, dependency="T1.1"),
            T(task_id="T1.3", phase="Benchtop_PoC", discipline="FW", task_name="ESP32 출력 튜닝·온도 로깅 FW",
              deliverable="튜닝 FW v0.1", start_week=1, duration_weeks=b1, est_cost_krw=unit, dependency="T1.1"),
            T(task_id="T2.1", phase="Working_Mockup", discipline="ME", task_name="SLA 핸드피스 목업·팬텀 지그 제작",
              deliverable="목업 2세트", start_week=b1 + 1, duration_weeks=b2 - b1, est_cost_krw=unit * 5, dependency="T1.2"),
            T(task_id="T2.2", phase="Working_Mockup", discipline="HW", task_name="커스텀 RF 드라이버 PCB 제작",
              deliverable="PoC PCB 3장", start_week=b1 + 1, duration_weeks=b2 - b1, est_cost_krw=unit * 5, dependency="T1.2"),
            T(task_id="T2.3", phase="Working_Mockup", discipline="FW", task_name="3중 안전 인터락 구현",
              deliverable="인터락 FW v0.2", start_week=b1 + 1, duration_weeks=b2 - b1, est_cost_krw=unit, dependency="T1.3"),
            T(task_id="T3.1", phase="Validation_Demo", discipline="Common", task_name="팬텀 온도·안전성 검증",
              deliverable="KPI 판정 보고서", start_week=b2 + 1, duration_weeks=max(1, weeks - b2 - 1),
              est_cost_krw=unit * 2, dependency="T2.1"),
            T(task_id="T3.2", phase="Validation_Demo", discipline="Planner", task_name="경영진 작동 시연",
              deliverable="시연 영상·Go/No-Go", start_week=weeks, duration_weeks=1, est_cost_krw=0, dependency="T3.1"),
        ]
        wbs = s.PrototypeWBS(project_name="RF 홈뷰티 디바이스 PoC (MOCK)", total_weeks=weeks,
                             total_budget_krw=budget, tasks=tasks)
        total = sum(t.est_cost_krw for t in tasks)
        return s.PMOAgentOutputLLM(
            report_markdown=f"# [pmo_wbs] {weeks}주 3단계 프로토타입 WBS (MOCK)\n\n"
                            "> 이 문서는 MockLLMClient 가 생성한 드라이런용 WBS 입니다.\n\n"
                            "## 크리티컬 패스\nT1.1 → T1.2 → T2.1 → T3.1 → T3.2\n\n"
                            "## 리드타임\n- RF 앰프 모듈 2주, PCB 외주 1.5주, SLA 출력 3일 [추정]\n",
            summary=s.SummaryCardLLM(
                headline=f"{weeks}주 내 시연 가능한 3단계 WBS, 예산 {total:,}원",
                key_findings=[f"W1-{b1} Benchtop PoC", f"W{b1 + 1}-{b2} Working Mockup", f"W{b2 + 1}-{weeks} 검증·시연"],
                key_metrics=[s.NamedValue(name="총_주차", value=str(weeks)),
                             s.NamedValue(name="est_proto_cost_krw", value=str(total))],
                open_risks=["[MOCK] PCB 외주 리드타임 지연 가능"]),
            wbs=wbs,
        )

    def _route(self, user_prompt: str):
        from . import schemas as s

        msg = self._current_message(user_prompt)
        updates = self._charter_from(msg)
        charter = updates if updates.to_dict() else None

        if any(k in msg for k in ("애매한 아이디어", "명확화 필요", "질문 먼저")):
            return s.RouterDecisionLLM(
                tier="tier_clarify",
                intent_summary="[MOCK] 핵심 공학 전제 명확화 필요",
                clarification_questions=[
                    "목표 에너지원·출력(예: RF 1MHz 10W)과 1회 시술 시간은 어느 정도를 보시나요?",
                    "핸드헬드 배터리 구동(예: 1S/2S Li-ion)이 필수인가요, 유선 벤치탑부터 시작할까요?",
                    "최종 산출물은 HW/ME 구현 청사진인가요, 경영진 보고용 PPT까지 필요하신가요?",
                ],
                charter_updates=charter,
            )

        table = [
            (("PoC 제안", "제안서", "PoC 기획"), "pb_poc_proposal"),
            (("시제품 계획", "프로토 계획", "목업 계획", "WBS"), "pb_proto_plan"),
            (("트레이드오프", "스펙 변경", "사양 변경"), "pb_spec_tradeoff"),
            (("기술 조사", "딥다이브", "원리 조사"), "pb_tech_dive"),
        ]
        for keywords, pb in table:
            if any(k in msg for k in keywords):
                return s.RouterDecisionLLM(tier="tier2_playbook", playbook_id=pb,
                                           intent_summary=f"[MOCK] {pb} 실행", charter_updates=charter)
        if any(k in msg for k in ("펌웨어", "인터락", "MCU")):
            return s.RouterDecisionLLM(
                tier="tier1_targeted", intent_summary="[MOCK] 펌웨어 단발 검토", charter_updates=charter,
                targeted_tasks=[s.TargetedTaskLLM(agent_id="fw_eng", instruction=msg)],
            )
        if any(k in msg for k in ("회로", "BOM", "전원", "GaN", "증폭기", "토폴로지", "Class-E")):
            return s.RouterDecisionLLM(
                tier="tier1_targeted", intent_summary="[MOCK] HW 단발 검토", charter_updates=charter,
                targeted_tasks=[s.TargetedTaskLLM(agent_id="hw_eng", instruction=msg)],
            )
        return s.RouterDecisionLLM(
            tier="tier0_direct", intent_summary="[MOCK] 단순 질의", charter_updates=charter,
            direct_answer=f"[MOCK 답변] '{msg[:60]}' 에 대한 간단한 답변입니다.",
        )

    def _ppt_agent(self):
        from . import schemas as s

        deck = s.SlideDeckSpecLLM(
            deck_title="RF 홈뷰티 디바이스 선행과제 기획안",
            subtitle="Benchtop PoC → Working Mockup 검증 계획 (MOCK)",
            slides=[
                s.SlideItemLLM(slide_no=1, layout_type="cover", action_title="RF 홈뷰티 디바이스 선행과제 기획안",
                               subtitle="선행연구팀 · 경영진 보고 초안"),
                s.SlideItemLLM(slide_no=2, layout_type="exec_summary", action_title="10주 내 42℃ 유지 PoC로 탄력 개선 가설 검증",
                               bullets=["가설: 42℃ 5분 유지로 콜라겐 리모델링", "예산: 시제품 2,000만원 이내",
                                        "판정: KPI 2개 충족 시 Go", "다음 단계: 승인 시 Benchtop 착수"],
                               speaker_notes="Q. 의료기기 아닌가? A. 출력·온도 상한으로 미용기기 범위 유지"),
                s.SlideItemLLM(slide_no=3, layout_type="spec_comparison", action_title="경쟁사 대비 온도 제어 정밀도가 차별점",
                               table_data=s.TableData(headers=["항목", "자사안", "경쟁사 A", "경쟁사 B"],
                                                      rows=[["주파수", "1MHz", "1MHz", "0.5MHz"],
                                                            ["온도 센서", "NTC 2ch", "1ch", "없음"],
                                                            ["가격대", "미정", "39만원", "29만원"]]),
                               bullets=["온도 센서 2채널로 화상 리스크 최소화"]),
                s.SlideItemLLM(slide_no=4, layout_type="chart_insight", action_title="5분 유지 시 진피 온도 3℃ 상승 예상",
                               chart_spec=s.ChartSpecLLM(chart_type="line", title="시간별 피부 온도 (추정)",
                                                         labels=["0분", "1분", "2분", "3분", "4분", "5분"],
                                                         datasets=[s.ChartDatasetLLM(name="표피", values=[32, 38, 41, 42, 42, 42]),
                                                                   s.ChartDatasetLLM(name="진피", values=[34, 36, 37, 38, 39, 39])],
                                                         unit="℃"),
                               bullets=["표피 42℃ 도달까지 약 2분 [추정]", "진피 ΔT 3℃ 이상이 KPI2", "과열 45℃ 인터락 필수"]),
                s.SlideItemLLM(slide_no=5, layout_type="system_overview", action_title="상용 모듈 조합으로 4주 내 Benchtop 구성",
                               bullets=["HW: RF 앰프 모듈 + 매칭 회로", "FW: ESP32 BLE 튜닝·로깅", "ME: SLA 핸드피스 + 팬텀 지그"]),
                s.SlideItemLLM(slide_no=6, layout_type="roadmap_wbs", action_title="10주 3단계 로드맵",
                               bullets=["W1-3 Benchtop PoC", "W4-7 Working Mockup", "W8-9 효능·안전성 검증", "W10 시연"],
                               table_data=s.TableData(headers=["단계", "산출물", "판정"],
                                                      rows=[["Benchtop", "온도 로그", "42±1℃"], ["Mockup", "핸드피스", "조립 완료"],
                                                            ["검증", "팬텀 데이터", "ΔT≥3℃"]])),
                s.SlideItemLLM(slide_no=7, layout_type="risk_mitigation", action_title="화상 리스크는 3중 인터락으로 통제",
                               table_data=s.TableData(headers=["리스크", "영향", "대응"],
                                                      rows=[["피부 화상", "높음", "45℃ 차단 + 접촉 감지"],
                                                            ["의료기기 분류", "중간", "출력 상한·효능 표현 제한"],
                                                            ["부품 리드타임", "낮음", "대체 모듈 2종 확보"]])),
            ],
        )
        return s.PPTAgentOutputLLM(
            report_markdown="# [ppt_builder] 경영진 보고 스토리보드 (MOCK)\n\n"
                            + "\n".join(f"{sl.slide_no}. {sl.action_title}" for sl in deck.slides)
                            + "\n\n이 문서는 MockLLMClient 가 생성한 드라이런용 스토리보드입니다. "
                              "PoC 핵심 가설 검증 결과를 경영진이 빠르게 판단할 수 있도록 결론 먼저 구성했습니다.\n",
            summary=s.SummaryCardLLM(headline="경영진 보고용 7장 스토리보드", key_findings=[sl.action_title for sl in deck.slides[1:4]],
                                     key_metrics=[s.NamedValue(name="슬라이드_수", value="7")]),
            deck=deck,
        )

    def _agent(self, agent_id: str, user_prompt: str):
        from . import schemas as s

        _init_mock_calcs()
        headline, findings, metrics = _MOCK_AGENT_TEXT.get(agent_id, _MOCK_AGENT_TEXT["researcher"])
        fix = "\n\n## 반영한 수정 지시\n- 리뷰어 지적사항 반영 완료" if "<fix_instructions>" in user_prompt else ""
        report = (
            f"# [{agent_id}] {headline}\n\n"
            "> 이 문서는 MockLLMClient 가 생성한 드라이런용 보고서입니다.\n\n"
            "## 핵심 내용\n" + "\n".join(f"- {f}" for f in findings) +
            "\n\n## 상세\n프로토타입(PoC) 관점에서 핵심 가설 검증에 필요한 최소 구성만 다룬다. "
            "양산 금형/DFM/원가 최적화는 범위에서 제외한다." + fix + "\n"
        )
        studio_kwargs: dict[str, Any] = {}
        if agent_id == "hw_eng":
            part_match = re.search(r"\b(EPC\d{4}[A-Z]*|GS\d{5}[A-Z]*|LMG\d{4}[A-Z]*)\b", user_prompt, re.I)
            part_no = part_match.group(1).upper() if part_match else "EPC2051"
            is_gan = bool(re.search(r"gan|epc\d|gs\d|질화갈륨|class[\s\-]*e", user_prompt, re.I))
            topo = "gan_half_bridge" if is_gan else "sync_boost_power"
            studio_kwargs = {
                "schematic_spec": s.SchematicSpecLLM(
                    topology=topo,
                    title=f"{part_no} 기반 GaN Half-Bridge 1MHz RF 증폭 · ZVS 매칭 회로도",
                    replaced_baseline="기존 Si MOSFET Class-E 증폭기" if is_gan else "",
                    design_notes=[
                        f"{part_no} 적용으로 V_ds 피크 스트레스를 3.56·Vdd → 1.06·Vdd 로 저감",
                        "데드타임 12ns 구간 내 ZVS 영전압 스위칭 달성 및 NTC 42°C 폐루프 인터락 연동",
                    ],
                    nodes=[
                        s.SchematicNodeLLM(node_id="v_bus", label="2S Li-ion Boost 전원", part_number="TPS61088", kind="source",
                                           params=["7.4V → Vbus 24V", "Imax 2.5A"]),
                        s.SchematicNodeLLM(node_id="mcu", label="HRTIM 발진·PID 제어", part_number="STM32G474", kind="mcu",
                                           params=["fsw=1.0MHz", "DT=12ns"]),
                        s.SchematicNodeLLM(node_id="drv", label="GaN 하프브리지 드라이버", part_number="LMG1210", kind="driver",
                                           params=["Vdrv=5.0V", "켈빈 소스 구동"]),
                        s.SchematicNodeLLM(node_id="gan", label="GaN HEMT 파워단", part_number=f"{part_no} x2", kind="fet_gan",
                                           params=["100V / 15mΩ", "Coss=120pF"]),
                        s.SchematicNodeLLM(node_id="l_res", label="공진 인덕터 L_r", part_number="Coilcraft 3.8uH", kind="inductor",
                                           params=["Lr=3.8μH", "Q>85 @1MHz"]),
                        s.SchematicNodeLLM(node_id="c_mat", label="임피던스 매칭 C_s/C_p", part_number="C0G/NP0 250V", kind="capacitor",
                                           params=["Cs=6.8nF", "Cp=2.2nF"]),
                        s.SchematicNodeLLM(node_id="r_skin", label="바이폴라 전극 · 피부 부하", part_number="SUS316L + NTC", kind="resistor_load",
                                           params=["Rload=50~120Ω", "Pout=15W"]),
                        s.SchematicNodeLLM(node_id="fb", label="전류·온도 피드백 센서", part_number="INA240 + 10k NTC", kind="sensor",
                                           params=["ADC 2kHz", "42.0°C 제한"]),
                    ],
                    connections=[
                        s.SchematicEdgeLLM(from_id="v_bus", to_id="gan", signal_label="Vbus 24V"),
                        s.SchematicEdgeLLM(from_id="mcu", to_id="drv", signal_label="PWM 1MHz"),
                        s.SchematicEdgeLLM(from_id="drv", to_id="gan", signal_label="Vgs 5V (DT 12ns)"),
                        s.SchematicEdgeLLM(from_id="gan", to_id="l_res", signal_label="SW Node"),
                        s.SchematicEdgeLLM(from_id="l_res", to_id="c_mat", signal_label="I_rf"),
                        s.SchematicEdgeLLM(from_id="c_mat", to_id="r_skin", signal_label="RF 15W"),
                        s.SchematicEdgeLLM(from_id="r_skin", to_id="fb", signal_label="T_skin / Z", is_feedback=True),
                        s.SchematicEdgeLLM(from_id="fb", to_id="mcu", signal_label="PID Feedback", is_feedback=True),
                    ],
                    probe_points=[
                        s.SchematicProbeLLM(node_id="gan", channel="CH1 V_ds / CH2 V_gs", target_range="0~26V ZVS"),
                        s.SchematicProbeLLM(node_id="r_skin", channel="CH3 I_rf / NTC1", target_range="≤ 42.0°C"),
                    ],
                ),
                "simulation_spec": s.SimulationSpecLLM(
                    sim_kind="thermal_transient",
                    title="[MOCK] 전원단 1단 Foster 열 과도 응답",
                    max_temp_c=42.0,
                    parameters=[
                        s.SimulationParamLLM(key="p_w", label="소자 손실 P", unit="W", min_val=0.1, max_val=10.0, default_val=0.8, step=0.1),
                        s.SimulationParamLLM(key="rth_cw", label="열저항 R_th", unit="°C/W", min_val=1.0, max_val=40.0, default_val=12.0, step=0.5),
                        s.SimulationParamLLM(key="tau_s", label="열 시정수 τ", unit="s", min_val=5.0, max_val=600.0, default_val=60.0, step=5.0),
                        s.SimulationParamLLM(key="t_amb_c", label="주변 온도", unit="°C", min_val=0.0, max_val=45.0, default_val=25.0, step=1.0),
                        s.SimulationParamLLM(key="duration_s", label="관찰 시간", unit="s", min_val=10.0, max_val=3600.0, default_val=600.0, step=10.0),
                    ],
                ) if not is_gan else s.SimulationSpecLLM(
                    sim_kind="rf_power_amp",
                    title=f"{part_no} GaN Half-Bridge vs 기존 Class-E 증폭기 파형·손실·열 시뮬레이터",
                    proposed_label=f"제안 {part_no} GaN",
                    baseline_label="기존 Si Class-E",
                    target_efficiency_pct=88.0,
                    max_temp_c=42.0,
                    # 마스터 PR 1(H03): 시뮬레이션은 명시 파라미터로만 생성한다. [MOCK] 합성 예시 값이다.
                    parameters=[
                        s.SimulationParamLLM(key="f_mhz", label="스위칭 주파수 f_sw", unit="MHz", min_val=0.4, max_val=4.0, default_val=1.0, step=0.1),
                        s.SimulationParamLLM(key="vdd_v", label="버스 전압 V_bus", unit="V", min_val=12.0, max_val=36.0, default_val=24.0, step=1.0),
                        s.SimulationParamLLM(key="pout_w", label="RF 출력 전력 P_out", unit="W", min_val=4.0, max_val=30.0, default_val=15.0, step=0.5),
                        s.SimulationParamLLM(key="rload_ohm", label="부하 R_load", unit="Ω", min_val=25.0, max_val=150.0, default_val=50.0, step=5.0),
                        s.SimulationParamLLM(key="rds_mohm", label="GaN R_ds(on)", unit="mΩ", min_val=5.0, max_val=80.0, default_val=15.0, step=1.0),
                        s.SimulationParamLLM(key="coss_pf", label="출력 커패시턴스 C_oss", unit="pF", min_val=30.0, max_val=400.0, default_val=120.0, step=10.0),
                        s.SimulationParamLLM(key="deadtime_ns", label="데드타임 t_dead", unit="ns", min_val=4.0, max_val=40.0, default_val=12.0, step=1.0),
                        s.SimulationParamLLM(key="rth_cw", label="열저항 R_th(j-a)", unit="°C/W", min_val=4.0, max_val=25.0, default_val=9.0, step=0.5),
                        s.SimulationParamLLM(key="qg_nc", label="게이트 전하 Q_g", unit="nC", min_val=0.5, max_val=20.0, default_val=1.7, step=0.1),
                    ],
                ),
                "lab_setup_spec": s.LabSetupSpecLLM(
                    title=f"{part_no} GaN RF 증폭기 벤치탑 실험 셋팅 및 실측 자동판정 시트",
                    objective=f"{part_no} 기반 하프브리지 증폭기의 ZVS 파형, 전력 효율(≥88%), 5분 구동 시 팬텀 온도(≤42.5°C)를 실측 검증한다.",
                    equipment_setup=[
                        s.LabEquipmentItemLLM(channel_or_tool="OSC CH1 (고전압 차동 프로브)", measurement_point="TP1 Low-side FET V_ds", setting="10V/div, BW 200MHz"),
                        s.LabEquipmentItemLLM(channel_or_tool="DC Power Supply", measurement_point="V_bus 입력 단자", setting="24.0V / 전류 제한 1.5A"),
                    ],
                    measurements=[
                        s.LabMetricRowLLM(test_id="EXP-01", condition="Vbus=24V, fsw=1.0MHz, Rload=50Ω, Pout=15W", metric_name="시스템 전력 변환 효율", unit="%", min_limit=88.0),
                        s.LabMetricRowLLM(test_id="EXP-02", condition="Vbus=24V, fsw=1.0MHz, Rload=50Ω", metric_name="드레인 전압 피크 V_ds(pk)", unit="V", max_limit=32.0),
                        s.LabMetricRowLLM(test_id="EXP-05", condition="팬텀 5분 구동", metric_name="팬텀 표피 유지 온도", unit="°C", min_limit=40.0, max_limit=42.5),
                    ],
                ),
            }
        return s.AgentOutputLLM(
            report_markdown=report,
            summary=s.SummaryCardLLM(
                headline=headline,
                key_findings=findings,
                key_metrics=[s.NamedValue(name=k, value=v) for k, v in metrics.items()],
                open_risks=["[MOCK] 피부 화상 리스크 정량 검증 필요"],
            ),
            calculations=_MOCK_CALCS.get(agent_id, []),
            **studio_kwargs,
        )
