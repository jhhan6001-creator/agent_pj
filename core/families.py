"""Family routing for mixed API and CLI histories. Never rewrite stored runtime labels."""
from contextlib import contextmanager
from contextvars import ContextVar

AFFINITY = {"researcher": "gemini", "strategist": "openai", "planner": "claude",
            "pmo_wbs": "claude", "hw_eng": "claude", "fw_eng": "openai",
            "me_eng": "openai", "ppt_builder": "claude"}
HINT = ContextVar("family_hint", default="")
PERSONAL_ONLY = ContextVar("personal_only", default=False)


def family(author_model: str) -> str:
    runtime, _, model = author_model.lower().partition(":")
    source = model.partition(":")[0].split("-")[0] if runtime in {"hosted", "connect"} else runtime
    return {"codex": "openai", "gpt": "openai", "agy": "gemini"}.get(source, source or runtime)


@contextmanager
def affinity(preferred, *, personal_only=False):
    hint = HINT.set(preferred)
    strict = PERSONAL_ONLY.set(personal_only)
    try:
        yield
    finally:
        HINT.reset(hint)
        PERSONAL_ONLY.reset(strict)
