"""Gemini 503 과부하 등 일시 장애 → 재시도 → 다른 제공사 자동 대체."""
from __future__ import annotations

import anthropic
import pytest
class HttpError(Exception):
    def __init__(self, code, body):
        self.status_code = code
        super().__init__(str(body))

from core.config import Settings
from core.llm_clients import LLMClient, LLMError, is_transient_error
from core.schemas import AgentOutputLLM, NamedValue, SummaryCardLLM


def _overloaded() -> Exception:
    return HttpError(503, {"error": {"code": 503, "message": "The model is overloaded.",
                                                     "status": "UNAVAILABLE"}})


def _output() -> AgentOutputLLM:
    return AgentOutputLLM(report_markdown="# r\n" + "내용 " * 60,
                          summary=SummaryCardLLM(headline="h", key_findings=["a"], key_metrics=[NamedValue(name="x", value="1")]))


class _ScriptedClient(LLMClient):
    """제공사별로 실패 횟수를 정해 두는 가짜 클라이언트 (네트워크 없음)."""

    def __init__(self, settings: Settings, failures: dict[str, Exception | int]):
        super().__init__(settings)
        self.failures = dict(failures)
        self.calls: list[str] = []

    async def _structured_once(self, provider, model, system_prompt, user_prompt, response_schema):
        self.calls.append(provider)
        rule = self.failures.get(provider)
        if isinstance(rule, int) and rule > 0:
            self.failures[provider] = rule - 1
            raise _overloaded()
        if isinstance(rule, Exception):
            raise rule
        if rule == "always":
            raise _overloaded()
        return _output(), {"provider": provider, "model": model, "input_tokens": 1, "output_tokens": 1}

    async def _vision_once(self, provider, model, system_prompt, user_prompt, images, response_schema=None):
        self.calls.append(provider)
        if provider == "gemini":
            raise _overloaded()
        return "ok", {"provider": provider, "model": model, "input_tokens": 1, "output_tokens": 1}


def _settings(**keys: str) -> Settings:
    return Settings(api_keys={"claude": "", "gemini": "", "openai": "", **keys}, llm_retry_base_s=0.0, llm_max_retries=2)


def test_transient_detection():
    assert is_transient_error(_overloaded())
    assert is_transient_error(HttpError(429, {"error": {"code": 429, "message": "quota"}}))
    assert not is_transient_error(HttpError(400, {"error": {"code": 400, "message": "bad"}}))
    import httpx2
    resp = httpx2.Response(529, request=httpx2.Request("POST", "https://api.anthropic.com"))
    assert is_transient_error(anthropic.InternalServerError("overloaded", response=resp, body=None))
    assert is_transient_error(TimeoutError("timed out"))
    assert not is_transient_error(ValueError("schema mismatch"))


async def test_retry_then_success_same_provider():
    c = _ScriptedClient(_settings(gemini="k", claude="k"), {"gemini": 1})
    out, usage = await c.generate_structured("gemini", "gemini-x", "s", "u", AgentOutputLLM)
    assert c.calls == ["gemini", "gemini"] and usage["provider"] == "gemini" and "fallback_from" not in usage


async def test_fallback_to_claude_after_retries():
    c = _ScriptedClient(_settings(gemini="k", claude="k", openai="k"), {"gemini": "always"})
    out, usage = await c.generate_structured("gemini", "gemini-x", "s", "u", AgentOutputLLM)
    assert c.calls == ["gemini"] * 3 + ["claude"]
    assert usage["provider"] == "claude" and usage["model"] == "claude-sonnet-5-5"
    assert usage["fallback_from"] == "gemini:gemini-x"


async def test_fallback_skips_providers_without_key():
    c = _ScriptedClient(_settings(gemini="k", openai="k"), {"gemini": "always"})
    _, usage = await c.generate_structured("gemini", "gemini-x", "s", "u", AgentOutputLLM)
    assert usage["provider"] == "openai" and "claude" not in c.calls


async def test_vision_falls_back_too():
    c = _ScriptedClient(_settings(gemini="k", claude="k"), {})
    text, usage = await c.generate_vision("gemini", "gemini-3.8-flash", "s", "u", [b"png"])
    assert text == "ok" and usage["provider"] == "claude"


async def test_non_transient_error_is_not_masked():
    c = _ScriptedClient(_settings(gemini="k", claude="k"),
                        {"gemini": HttpError(400, {"error": {"code": 400, "message": "bad"}})})
    with pytest.raises(HttpError):
        await c.generate_structured("gemini", "gemini-x", "s", "u", AgentOutputLLM)
    assert c.calls == ["gemini"]


async def test_fallback_disabled_or_no_other_key_raises():
    s = _settings(gemini="k", claude="k")
    s.llm_fallback = False
    c = _ScriptedClient(s, {"gemini": "always"})
    with pytest.raises(LLMError):
        await c.generate_structured("gemini", "gemini-x", "s", "u", AgentOutputLLM)
    assert c.calls == ["gemini"] * 3

    c2 = _ScriptedClient(_settings(gemini="k"), {"gemini": "always"})
    with pytest.raises(LLMError):
        await c2.generate_structured("gemini", "gemini-x", "s", "u", AgentOutputLLM)


async def test_engine_records_actual_author_model(settings: Settings):
    """대체 실행된 산출물은 실제 모델이 작성자로 기록되고 교차 리뷰도 그 기준으로 선택된다."""
    from core.engine import Engine
    from core.llm_clients import MockLLMClient

    class _FallbackMock(MockLLMClient):
        async def generate_structured(self, provider, model, system_prompt, user_prompt, response_schema):
            out, usage = await super().generate_structured(provider, model, system_prompt, user_prompt, response_schema)
            if provider == "openai":
                usage = {**usage, "provider": "claude", "model": "claude-sonnet-5-5", "fallback_from": f"openai:{model}"}
            return out, usage

    progress: list[str] = []

    async def on_progress(msg: str) -> None:
        progress.append(msg)

    from core.schemas import Actor, IncomingEvent
    engine = Engine(settings, llm=_FallbackMock())
    await engine.handle_event(IncomingEvent(event_id="e1", project_id="p1", thread_id="t", source="cli",
                                            actor=Actor(id="l", name="팀장", role="lead"),
                                            message="RF 기전 기술 조사 해줘"), on_progress)
    research = [a for a in engine.bb.list_artifacts("p1") if a.artifact_type == "research"][0]
    assert research.author_model == "claude:claude-sonnet-5-5"
    assert any("대체 실행" in m for m in progress)
    await engine.close()


async def test_embedding_retries_on_overload(settings: Settings):
    from mcp_servers.rag_server import Embedder

    settings.llm_retry_base_s = 0.0
    emb = Embedder(settings)
    calls = {"n": 0}
    original = emb._embed_batch

    async def flaky(texts, query):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _overloaded()
        return await original(texts, query)

    emb._embed_batch = flaky  # type: ignore[method-assign]
    vecs = await emb.embed(["쿨링 플레이트"])
    assert len(vecs) == 1 and calls["n"] == 2
