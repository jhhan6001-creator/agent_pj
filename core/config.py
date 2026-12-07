"""환경변수 로드 및 모델 매핑 설정.

- 모든 경로는 pathlib 기반이라 Windows/macOS/Linux 모두 동작한다.
- 모델 ID는 환경변수로 덮어쓸 수 있다 (CLAUDE_MODEL, GEMINI_MODEL, OPENAI_MODEL).
- API 키가 없는 제공사는 사용 가능한 다른 제공사로 자동 대체한다.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

Provider = Literal["claude", "gemini", "openai"]
PROVIDERS: tuple[Provider, ...] = ("claude", "gemini", "openai")

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 2026-12 기준 최신 모델. 명세서(v0.1)의 claude-sonnet-4 / gemini-2.5-pro / gpt-4o 를 대체.
DEFAULT_MODELS: dict[Provider, str] = {
    "claude": "claude-sonnet-5-5",
    "gemini": "gemini-3.1-pro-preview",
    "openai": "gpt-5.5",
}

_KEY_ENV: dict[Provider, str] = {
    "claude": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
}

log = logging.getLogger("rdax.config")


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name, "")
    return value.strip() if value and value.strip() else default


def _env_bool(name: str, default: bool = False) -> bool:
    value = _env(name)
    if not value:
        return default
    return value.lower() in ("1", "true", "yes", "on", "y")


@dataclass
class Settings:
    slack_bot_token: str = ""
    slack_app_token: str = ""
    api_keys: dict[Provider, str] = field(default_factory=dict)
    models: dict[Provider, str] = field(default_factory=lambda: dict(DEFAULT_MODELS))
    reviewer_models: dict[Provider, str] = field(default_factory=dict)
    claude_effort: str = "medium"
    claude_fallbacks: str = "default"
    agent_provider_overrides: dict[str, Provider] = field(default_factory=dict)
    mock_llm: bool = False
    data_dir: Path = PROJECT_ROOT / "data"
    workspace_dir: Path = PROJECT_ROOT / "workspace"
    log_level: str = "INFO"
    max_review_retries: int = 2

    @property
    def db_path(self) -> Path:
        return self.data_dir / "blackboard.db"

    def has_key(self, provider: Provider) -> bool:
        return bool(self.api_keys.get(provider))

    def available_providers(self) -> list[Provider]:
        if self.mock_llm:
            return list(PROVIDERS)
        return [p for p in PROVIDERS if self.has_key(p)]

    def resolve_provider(self, preferred: Provider) -> Provider:
        """선호 제공사의 키가 없으면 사용 가능한 제공사로 대체한다."""
        available = self.available_providers()
        if preferred in available:
            return preferred
        for p in ("claude", "openai", "gemini"):
            if p in available:
                log.warning("%s API 키가 없어 %s 로 대체합니다.", preferred, p)
                return p  # type: ignore[return-value]
        raise RuntimeError(
            "사용 가능한 LLM API 키가 없습니다. .env 에 키를 넣거나 --mock 으로 실행하세요."
        )

    def model_for(self, provider: Provider, *, reviewer: bool = False) -> str:
        if reviewer and self.reviewer_models.get(provider):
            return self.reviewer_models[provider]
        return self.models[provider]

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)


def load_settings(env_file: str | Path | None = None, *, mock: bool | None = None) -> Settings:
    """`.env` 를 읽어 Settings 를 만든다. (UTF-8, BOM 허용)"""
    env_path = Path(env_file) if env_file else PROJECT_ROOT / ".env"
    if env_path.exists():
        # Windows 메모장이 붙이는 BOM 을 허용하기 위해 utf-8-sig 사용
        load_dotenv(env_path, encoding="utf-8-sig", override=False)

    models: dict[Provider, str] = {
        "claude": _env("CLAUDE_MODEL", DEFAULT_MODELS["claude"]),
        "gemini": _env("GEMINI_MODEL", DEFAULT_MODELS["gemini"]),
        "openai": _env("OPENAI_MODEL", DEFAULT_MODELS["openai"]),
    }
    reviewer_models: dict[Provider, str] = {}
    for p in PROVIDERS:
        v = _env(f"REVIEWER_{p.upper()}_MODEL")
        if v:
            reviewer_models[p] = v

    overrides: dict[str, Provider] = {}
    for key, value in os.environ.items():
        if key.startswith("AGENT_PROVIDER_") and value.strip():
            v = value.strip().lower()
            if v in PROVIDERS:
                overrides[key[len("AGENT_PROVIDER_"):].lower()] = v  # type: ignore[assignment]

    data_dir = Path(_env("DATA_DIR")) if _env("DATA_DIR") else PROJECT_ROOT / "data"
    workspace_dir = Path(_env("WORKSPACE_DIR")) if _env("WORKSPACE_DIR") else PROJECT_ROOT / "workspace"

    settings = Settings(
        slack_bot_token=_env("SLACK_BOT_TOKEN"),
        slack_app_token=_env("SLACK_APP_TOKEN"),
        api_keys={p: _env(_KEY_ENV[p]) for p in PROVIDERS},
        models=models,
        reviewer_models=reviewer_models,
        claude_effort=_env("CLAUDE_EFFORT", "medium"),
        claude_fallbacks=_env("CLAUDE_FALLBACKS", "default"),
        agent_provider_overrides=overrides,
        mock_llm=_env_bool("LLM_MOCK") if mock is None else mock,
        data_dir=data_dir,
        workspace_dir=workspace_dir,
        log_level=_env("LOG_LEVEL", "INFO"),
    )
    return settings
