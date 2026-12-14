"""Server-owned choices for personal Connect model and effort settings."""

AVAILABLE_MODELS = {
    "gpt": [
        {"id": "gpt-5.6", "label": "GPT-5.6"},
        {"id": "gpt-5.5", "label": "GPT-5.5"},
    ],
    "claude": [
        {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5"},
        {"id": "claude-opus-5-5", "label": "Claude Opus 5.5"},
    ],
}
DEFAULTS = {
    "gpt_model": "gpt-5.5",
    "gpt_effort": "medium",
    "claude_model": "claude-sonnet-5-5",
    "claude_effort": "medium",
}
EFFORTS = ("low", "medium", "high")


def allowed_model(provider: str, model: str) -> bool:
    key = "gpt" if provider in ("gpt", "codex") else "claude"
    return any(entry["id"] == model for entry in AVAILABLE_MODELS[key])
