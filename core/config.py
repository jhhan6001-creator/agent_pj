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
from typing import Literal, Optional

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

# Engine 3.0.0: 3-Tier 모델 체계의 Fast 티어 (팀 공용 API 키 직통 · 라우팅 · 코파일럿 · 즉답).
# 명세서의 gemini-2.5-flash 등은 저장소 기준 최신 경량 모델로 맞춘다. openai 는 FAST_OPENAI_MODEL 을 넣었을 때만 쓴다.
DEFAULT_FAST_MODELS: dict[Provider, str] = {
    "gemini": "gemini-3.8-flash",
    "claude": "claude-haiku-5-5",
    "openai": "",
}
MODEL_TIERS: tuple[str, ...] = ("fast", "balanced", "deep")

# 멀티모달 파싱 / Visual QA 용 Vision 모델 (명세서 v0.2 의 gemini-2.5-flash 대체)
DEFAULT_VISION_MODEL = "gemini-3.8-flash"
# v1.0: Nano Banana Pro (제품/기구 컨셉 예상도 · 내부 단면 시각화 생성)
DEFAULT_IMAGE_MODEL = "gemini-3-pro-image"
DEFAULT_EMBEDDING_MODELS: dict[str, str] = {
    "gemini": "gemini-embedding-001",
    "openai": "text-embedding-3-small",
    "mock": "mock-hash-embedding",
}

# 명세서 v0.4 기본 토큰. 반드시 .env 의 LEAD_MCP_TOKEN 으로 바꿔 쓰세요.
DEFAULT_LEAD_TOKEN = "rd-ax-lead-secret-change-me"

_KEY_ENV: dict[Provider, str] = {
    "claude": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
}

log = logging.getLogger("rdax.config")


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name, "")
    return value.strip() if value and value.strip() else default


LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def _loopback_host(name: str) -> str:
    """v0.5: 서버 바인딩은 127.0.0.1 고정. 외부는 Cloudflare Tunnel 로만 들어온다.
    정말 사내망에 직접 열어야 하면 ALLOW_EXTERNAL_BIND=1 (권장하지 않음)."""
    value = _env(name, "127.0.0.1")
    if value in LOOPBACK_HOSTS or _env_bool("ALLOW_EXTERNAL_BIND"):
        return value
    log.warning("%s=%s 는 무시하고 127.0.0.1 로 고정합니다. (외부 접속은 Cloudflare Tunnel 사용. "
                "정말 필요하면 ALLOW_EXTERNAL_BIND=1)", name, value)
    return "127.0.0.1"


def _env_bool(name: str, default: bool = False) -> bool:
    value = _env(name)
    if not value:
        return default
    return value.lower() in ("1", "true", "yes", "on", "y")


@dataclass
class Settings:
    slack_bot_token: str = ""
    slack_app_token: str = ""
    slack_main_channel_id: str = ""
    slack_urgent_channel_id: str = ""
    slack_urgent_channel_name: str = "긴급업무"
    slack_auto_sync_members: bool = True
    slack_bridge_max_mb: int = 50
    # ---- Platform 4.40.0: 브리핑·보고 전용 채널, 정시 발송 스케줄러, 개인 DM 알림 정책 (ADR 052) ----
    slack_briefing_channel_id: str = ""       # 아침 브리핑 · 주간보고 공지 전용 채널 (#Easytem_AX 와 분리)
    scheduler_enabled: bool = False           # 정시 발송 스케줄러 (load_settings 는 기본 켬, 시험용 Settings() 는 끔)
    briefing_time: str = "09:00"              # 아침 브리핑 (4.41)
    weekly_prepare_time: str = "13:00"        # 목요일 개인 AI 주간보고 초안 작성 (Engine 4.13.0)
    weekly_ask_time: str = "15:00"            # 목요일 주간보고 입력 요청 (4.42)
    weekly_draft_keep_days: int = 30          # 개인 주간보고 초안 보관(팀 확정 뒤). 조직 정책이 우선 (Engine 4.13.0)
    weekly_target_time: str = "17:00"         # 목요일 개인 목표 제출 시각 · 미제출 1회 안내 (Engine 4.13.0)
    weekly_due_time: str = "09:00"            # 금요일 주간보고 마감 · 미제출 재알림 (4.42)
    weekly_status_time: str = "10:00"         # 금요일 팀장에게 제출 현황 (4.42)
    procedure_helper_enabled: bool = True     # @AX 프로세스 도우미 (4.46): false 면 절차 질문을 받지 않음
    notify_quiet_start: str = "19:00"         # 개인 DM 조용한 시간 시작 (평일)
    notify_quiet_end: str = "08:00"           # 조용한 시간 끝 = 보류 알림 발송 시각
    notify_daily_cap: int = 8                 # 정기 발송을 뺀 개인 DM 하루 상한 (0 = 끔)
    notify_bundle_minutes: int = 30           # 같은 사람 · 과제 · 종류 알림을 묶는 시간
    # ---- Platform 4.41.0: 연구소 일정 시트 읽기 전용 동기화 (ADR 053) ----
    google_service_account_file: str = ""     # 읽기 전용 서비스 계정 키(JSON) 경로. 서버 PC 에만 둔다
    lab_schedule_sheet_id: str = ""           # Google Sheet 「이지템 연구소」 ID
    sheet_sync_lead_minutes: int = 20         # 브리핑 몇 분 전에 시트를 읽을지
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
    # LLM 일시 장애(503 과부하 등) 재시도 횟수와 대기 기본값(초, 2배씩 증가), 다른 제공사 자동 대체
    llm_max_retries: int = 3
    llm_retry_base_s: float = 2.0
    llm_fallback: bool = True
    llm_dead_provider_s: float = 1800.0       # 크레딧 부족/키 오류 제공사를 건너뛰는 시간(초)
    # ---- v0.61: 호출당 타임아웃 / 일일 비용 차단기 ----
    llm_timeout_s: float = 180.0              # LLM 호출 1회 최대 대기(초). 넘으면 일시 장애로 보고 재시도
    daily_cost_limit_usd: float = 20.0        # 오늘(이 PC 시각 기준) 누적 API 비용 한도. 넘으면 새 실행 차단 (0 = 끔)
    lead_slack_user_ids: tuple[str, ...] = () # 비용 경고 DM 받을 팀장 Slack ID (비우면 users 표의 lead)
    backup_dir: Optional[Path] = None         # 일일 백업 폴더 (기본: 프로젝트 폴더/backups)
    backup_keep_days: int = 14
    seed_on_start: bool = True                # v0.62.1: 시작 시 공통 시드 지식이 없으면 자동 적재 (SEED_KNOWLEDGE_ON_START)
    # ---- v0.2: 멀티모달 RAG / PPT / MCP ----
    vision_provider: Provider = "gemini"
    vision_model: str = DEFAULT_VISION_MODEL
    embedding_provider: str = "gemini"        # gemini | openai | mock
    embedding_model: str = DEFAULT_EMBEDDING_MODELS["gemini"]
    embedding_dim: int = 768
    qdrant_path: Optional[Path] = None        # 기본: data_dir / qdrant_local
    rag_collection: str = "rd_ax_knowledge"
    rag_top_k: int = 5
    pdf_dpi: int = 150
    template_path: Path = PROJECT_ROOT / "assets" / "master_template.pptx"
    mcp_enabled: bool = True
    web_research: bool = True                 # v0.3: researcher/strategist 실행 전 외부 검색
    researcher_mode: str = "multi"            # v0.7: multi = Lead + 5 Sub-Agents (RESEARCHER_MODE=single 이면 예전 단일 리서처)
    incubation_mode: bool = False             # v0.7: 새 Slack 채널 과제는 아이디어방(IDEA)으로 시작 (INCUBATION_MODE, .env 기본 켬)
    pipeline_improver: bool = True            # v0.7: 반려·교정 → 4대 버킷 개선 제안 자동 등록 (PIPELINE_IMPROVER)
    mcp_transport: str = "auto"               # auto | http | stdio | inprocess (v0.4: auto = HTTP 서버가 켜져 있으면 HTTP)
    ppt_visual_qa: bool = True
    ppt_qa_max_fix: int = 2
    # ---- Core PR 5: 토큰 예산 패커 · 실행 캐시 · 2-Strike ----
    context_budget_tokens: int = 20000        # 에이전트 사용자 프롬프트 근거 예산(토큰). Stratum 0 는 넘어도 자르지 않음
    execution_cache: bool = True              # 같은 근거·조건 재요청 → LLM 재호출 없이 이전 결과 재사용 (EXECUTION_CACHE)
    two_strike_breaker: bool = True           # 같은 반려·실패 시그니처 연속 2회 → 자동 재시도 중단, 담당자 판단 요청
    # ---- v0.4: 웹 지휘통제실 / HTTP MCP 게이트웨이 ----
    lead_mcp_token: str = DEFAULT_LEAD_TOKEN    # X-Lead-Token 헤더 값 (팀장 Antigravity + 본체 내부 호출)
    mcp_host: str = "127.0.0.1"
    mcp_base_port: int = 8001                 # rag 8001 … blackboard 8005, curator 8006, meeting 8007, lab 8008 (v0.61)
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 8000
    # ---- v0.5: 외부 배포(Cloudflare Tunnel + Access) / 보안 ----
    require_cf_access: bool = False           # true 면 터널로 들어온 요청에 Cloudflare Access 로그인 이메일 필수
    cf_access_team_domain: str = ""           # 예: myteam.cloudflareaccess.com (+ AUD 를 넣으면 JWT 서명까지 검증)
    cf_access_aud: str = ""                   # Access 애플리케이션의 Application Audience (AUD) Tag
    rate_limit_per_min: int = 10              # 과제 실행·재실행·승인 POST 의 사용자별 분당 최대 요청 수 (0 = 끔)
    # ---- v0.6: 동적 RBAC / 부분 공유 ----
    local_dev_role: str = "lead"              # 이 PC 에서 직접(127.0.0.1) 접속할 때의 역할
    default_role: str = "member"              # users 표에 없는 Cloudflare 로그인 이메일의 역할
    org_email_domains: tuple[str, ...] = ()   # 회사 메일 도메인. 비우면 등록 팀원만 내부로 보고 「외부」 표시는 하지 않는다
    lead_emails: tuple[str, ...] = ()         # users 표에 없어도 팀장으로 볼 이메일 (처음 설정용)
    permissions_file: Optional[Path] = None   # 관리자 화면에서 저장하는 권한표 (기본: data/permissions.json)
    public_share_links: bool = False          # true 면 /share/<토큰> 링크를 Cloudflare 로그인 없이 열람 허용
    # ---- v0.8: 팀원별 개인 LLM (BYOK) / 팀원 MCP ----
    team_fallback_daily_limit_usd: float = 0.0  # 개인 키 없는 팀원이 쓰는 팀 공용 키 일일 한도 (0 = 끔, DAILY_COST_LIMIT_USD 는 별도)
    background_provider: str = ""             # 시스템 백그라운드 작업(요약·분류) 경량 모델 (기본: Vision 모델)
    background_model: str = ""
    quick_daily_limit_usd: float = 5.0        # Engine 2.12.0: 팀 공용 키 즉답 경로 일일 한도 (0 = 즉답 끔, DAILY_COST_LIMIT_USD 안에서 적용)
    quick_timeout_s: float = 10.0             # 즉답(비스트리밍) 1회 최대 대기(초). Engine 3.3.0: 20 → 10
    # ---- Engine 3.3.0: Fast 티어 서킷 브레이커 · 첫 토큰 타임아웃 ----
    fast_first_token_s: float = 6.0           # 스트리밍 첫 조각(TTFT) 최대 대기(초). 넘으면 다음 경량 모델로 전환
    fast_cooldown_s: float = 300.0            # 429 · 503 · 시간 초과가 난 (제공사, 모델)을 후보 맨 뒤로 내리는 시간(초)
    # ---- Engine 3.0.0: 3-Tier (fast / balanced / deep) ----
    fast_models: dict[Provider, str] = field(default_factory=lambda: dict(DEFAULT_FAST_MODELS))
    fast_provider: str = ""                   # Fast 티어 우선 제공사 (비우면 gemini → claude 순)
    router_tier: str = "fast"                 # 라우터 분류 티어. fast = 팀 공용 경량 모델 직통, balanced = 종전 경로
    hot_path_async: bool = True               # 기억 갱신 · 의도 추출 · 첨부 Vision 요약을 라우팅과 분리해 백그라운드 처리
    review_on_gate: bool = True               # 단일 에이전트 단발 작업은 교차 리뷰 생략, Playbook · 최종 게이트만 교차 리뷰
    copilot_enabled: bool = True              # 전역 코파일럿 (/api/copilot/chat)
    public_mcp_url: str = ""                  # 팀원 MCP 외부 주소 (예: https://mcp.ziaco.dev/mcp)
    public_url: str = ""                      # v0.62.1: 외부 접속 주소 (예: https://rd-ax.ziaco.dev). Slack 링크·공유 링크에 사용
    # ---- v0.85: 개인 구독 워커 (eztem-worker) ----
    worker_enabled: bool = True               # false 면 워커 연결은 받되 1순위 라우팅을 하지 않음
    worker_timeout_s: float = 300.0           # 워커 작업 1건 최대 대기 (CLI 추론은 API 보다 느릴 수 있음)
    public_worker_url: str = ""               # 워커 접속 주소 (비우면 PUBLIC_MCP_URL 호스트의 wss://<host>/ws/worker)
    # ---- v0.92: 서버 호스팅 「내 AI 연결」 (팀원 PC 무설치, 서버의 codex / gemini CLI 를 팀원별 격리 프로필로 실행) ----
    hosted_cli_enabled: bool = True           # false 면 브라우저 연결 · 1순위 서버 구독 실행을 끈다
    hosted_cli_max_per_user: int = 2          # 팀원 1명 동시 CLI 실행 상한
    hosted_cli_max_total: int = 6             # 서버 전체 동시 CLI 실행 상한
    hosted_cli_timeout_s: float = 300.0       # CLI 추론 1건 최대 시간
    hosted_codex_bin: str = ""                # 비우면 PATH 에서 codex 를 찾는다 (예: C:\Users\me\AppData\Roaming\npm\codex.cmd)
    hosted_gemini_bin: str = ""               # 비우면 PATH 에서 gemini 를 찾는다
    hosted_gemini_cloud_project: str = ""     # Workspace 계정 등 GCP 프로젝트가 필요한 Google 계정용 (GOOGLE_CLOUD_PROJECT 로 전달)
    # ---- v1.0: Core Engine 정교화 (2-Tier 모델 티어링 · 공학 전문 리뷰 · 컨셉 예상도) ----
    image_model: str = DEFAULT_IMAGE_MODEL    # Nano Banana Pro (gemini-3-pro-image)
    concept_image_enabled: bool = True        # ME/HW 구현 청사진에 예상도 이미지 자동 생성
    review_enforce_budget: bool = False       # v1.0: 예산 30% 초과는 참고 메모로만, 공학 구현 가능성에 집중
    review_route: str = "auto"
    refine_loop: str = "shadow"
    refine_max_rounds: int = 3
    refine_budget_s: float = 1800.0
    refine_budget_tokens: int = 200000
    refine_daily_rounds_per_member: int = 30
    refine_shadow_sample: float = 0.0
    refine_dual_draft: str = "off"
    system_api_for_final: bool = True         # v1.0: 공학 전문 리뷰 · 최종 PPT · 예상도는 AX 고성능 API 사용
    rag_llm_assist: bool = True               # Stage 2: RAG 검색 시 LLM 의도 확장 + 하이브리드 어휘/벡터 재정렬
    rag_extract_figures: bool = True          # Stage 2: PDF 내장 도면·그래프 이미지를 추출해 PPT 시각 자산으로 활용
    context_mode: str = "auto"                # Engine 2.3: auto | raw | digest (Slack 대화 원본 vs .md 축약 주입 모드)
    context_raw_threshold_chars: int = 6000   # auto 모드에서 이 길이를 넘으면 팀원 개인 구독으로 context_digest.md 생성
    # ---- Engine 2.8: 회사 메일 연동 (이카운트 IMAP/SMTP 기본값) ----
    mail_imap_host: str = "wmbox2.ecount.com"
    mail_imap_port: int = 993
    mail_smtp_host: str = "wsmtp.ecount.com"
    mail_smtp_port: int = 465

    @property
    def worker_ws_url(self) -> str:
        """팀원 PC 워커가 접속할 주소. Cloudflare Access 가 없는 mcp.<도메인> 호스트를 기본으로 쓴다
        (워커는 브라우저 로그인 화면을 통과할 수 없으므로 개인 토큰으로만 인증)."""
        if self.public_worker_url:
            return self.public_worker_url
        import re as _re

        for u in (self.public_mcp_url, self.public_url):
            host = _re.sub(r"^https?://", "", u or "").split("/")[0]
            if host:
                return f"wss://{host}/ws/worker"
        return f"ws://127.0.0.1:{self.dashboard_port}/ws/worker"

    def __post_init__(self) -> None:
        from .db_utils import qdrant_dir_name

        if self.qdrant_path is None:
            # v0.62: RD_AX_ENV=test 면 data/qdrant_test (운영 지식창고와 물리 분리)
            self.qdrant_path = self.data_dir / qdrant_dir_name()

    @property
    def is_test_env(self) -> bool:
        from .db_utils import is_test_env

        return is_test_env()

    @property
    def exec_cache_path(self) -> Path:
        # 시험 실행(RD_AX_ENV=test)이 운영 캐시를 오염시키지 않게 이름을 나눈다
        return self.data_dir / ("exec_cache_test.db" if self.is_test_env else "exec_cache.db")

    @property
    def db_path(self) -> Path:
        # v0.62: RD_AX_ENV=test 면 data/test_blackboard.db (pytest·목업 실행이 운영 DB 를 오염시키지 않게)
        from .db_utils import blackboard_db_name

        return self.data_dir / blackboard_db_name()

    @property
    def permissions_path(self) -> Path:
        return self.permissions_file or self.data_dir / "permissions.json"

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

    def fast_model_for(self, provider: Provider) -> str:
        """Engine 3.0.0: Fast 티어 경량 모델 (FAST_*_MODEL). 비어 있으면 그 제공사는 Fast 티어에 쓰지 않는다."""
        return (self.fast_models.get(provider) or "").strip()

    def fast_order(self) -> list[Provider]:
        """Fast 티어 제공사 우선순위 (FAST_PROVIDER 가 있으면 맨 앞)."""
        order: list[Provider] = ["gemini", "claude", "openai"]
        if self.fast_provider in PROVIDERS:
            order.remove(self.fast_provider)  # type: ignore[arg-type]
            order.insert(0, self.fast_provider)  # type: ignore[arg-type]
        return order

    def resolve_vision(self) -> tuple[Provider, str]:
        """Vision 제공사/모델. 선호 제공사 키가 없으면 다른 제공사의 기본 모델로 대체."""
        provider = self.resolve_provider(self.vision_provider)
        if provider == self.vision_provider:
            return provider, self.vision_model
        return provider, self.models[provider]

    def resolve_embedding(self) -> tuple[str, str]:
        """임베딩 제공사/모델. 모의 모드 또는 키가 없으면 mock 해시 임베딩."""
        if self.mock_llm:
            return "mock", DEFAULT_EMBEDDING_MODELS["mock"]
        preferred = self.embedding_provider
        if preferred in ("gemini", "openai") and self.has_key(preferred):  # type: ignore[arg-type]
            return preferred, self.embedding_model or DEFAULT_EMBEDDING_MODELS[preferred]
        for p in ("gemini", "openai"):
            if self.has_key(p):  # type: ignore[arg-type]
                log.warning("%s 임베딩 키가 없어 %s 로 대체합니다.", preferred, p)
                return p, DEFAULT_EMBEDDING_MODELS[p]
        log.warning("임베딩 API 키(Gemini/OpenAI)가 없어 mock 해시 임베딩을 사용합니다. 검색 품질이 낮습니다.")
        return "mock", DEFAULT_EMBEDDING_MODELS["mock"]

    def resolve_background(self) -> tuple[Provider, str]:
        """v0.8: 시스템 백그라운드 작업용 최저가 모델 (BACKGROUND_PROVIDER/BACKGROUND_MODEL, 기본 Vision Flash 모델)."""
        if self.background_provider in PROVIDERS and self.background_model:
            p = self.resolve_provider(self.background_provider)  # type: ignore[arg-type]
            return p, (self.background_model if p == self.background_provider else self.models[p])
        return self.resolve_vision()

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)


def load_settings(env_file: str | Path | None = None, *, mock: bool | None = None) -> Settings:
    """`.env` 를 읽어 Settings 를 만든다. (UTF-8, BOM 허용)"""
    env_path = Path(env_file) if env_file else PROJECT_ROOT / ".env"
    if env_path.exists():
        # Windows 메모장이 붙이는 BOM 을 허용하기 위해 utf-8-sig 사용
        load_dotenv(env_path, encoding="utf-8-sig", override=False)
    # v0.62: --mock(모의 LLM) 실행은 RD_AX_ENV 를 따로 정하지 않았으면 test 환경으로 (운영 DB/Qdrant 보호)
    if (mock if mock is not None else _env_bool("LLM_MOCK")):
        os.environ.setdefault("RD_AX_ENV", "test")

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

    embedding_provider = _env("EMBEDDING_PROVIDER", "gemini").lower()
    vision_provider = _env("VISION_PROVIDER", "gemini").lower()
    if vision_provider not in PROVIDERS:
        vision_provider = "gemini"

    settings = Settings(
        slack_bot_token=_env("SLACK_BOT_TOKEN"),
        slack_app_token=_env("SLACK_APP_TOKEN"),
        slack_main_channel_id=_env("SLACK_MAIN_CHANNEL_ID").strip(),
        slack_urgent_channel_id=_env("SLACK_URGENT_CHANNEL_ID").strip(),
        slack_urgent_channel_name=_env("SLACK_URGENT_CHANNEL_NAME", "긴급업무").strip().lstrip("#") or "긴급업무",
        slack_auto_sync_members=_env_bool("SLACK_AUTO_SYNC_MEMBERS", True),
        slack_bridge_max_mb=max(1, int(_env("SLACK_BRIDGE_MAX_MB", "50"))),
        slack_briefing_channel_id=_env("SLACK_BRIEFING_CHANNEL_ID").strip(),
        scheduler_enabled=_env_bool("SCHEDULER_ENABLED", True),
        briefing_time=_env("BRIEFING_TIME", "09:00").strip() or "09:00",
        weekly_prepare_time=_env("WEEKLY_PREPARE_TIME", "13:00").strip() or "13:00",
        weekly_ask_time=_env("WEEKLY_ASK_TIME", "15:00").strip() or "15:00",
        weekly_target_time=_env("WEEKLY_TARGET_TIME", "17:00").strip() or "17:00",
        weekly_due_time=_env("WEEKLY_DUE_TIME", "09:00").strip() or "09:00",
        weekly_status_time=_env("WEEKLY_STATUS_TIME", "10:00").strip() or "10:00",
        procedure_helper_enabled=_env_bool("PROCEDURE_HELPER_ENABLED", True),
        notify_quiet_start=_env("NOTIFY_QUIET_START", "19:00").strip() or "19:00",
        notify_quiet_end=_env("NOTIFY_QUIET_END", "08:00").strip() or "08:00",
        notify_daily_cap=max(0, int(_env("NOTIFY_DAILY_CAP", "8") or 8)),
        notify_bundle_minutes=max(0, int(_env("NOTIFY_BUNDLE_MINUTES", "30") or 30)),
        google_service_account_file=_env("GOOGLE_SERVICE_ACCOUNT_FILE").strip(),
        lab_schedule_sheet_id=_env("LAB_SCHEDULE_SHEET_ID").strip(),
        sheet_sync_lead_minutes=max(1, int(_env("SHEET_SYNC_LEAD_MINUTES", "20") or 20)),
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
        llm_max_retries=int(_env("LLM_MAX_RETRIES", "3")),
        llm_retry_base_s=float(_env("LLM_RETRY_BASE_SECONDS", "2")),
        llm_fallback=_env_bool("LLM_FALLBACK", True),
        llm_dead_provider_s=float(_env("LLM_SKIP_FAILED_PROVIDER_MINUTES", "30")) * 60,
        llm_timeout_s=float(_env("LLM_TIMEOUT_SECONDS", "180")),
        daily_cost_limit_usd=float(_env("DAILY_COST_LIMIT_USD", "20")),
        lead_slack_user_ids=tuple(u.strip() for u in _env("LEAD_SLACK_USER_IDS").replace(";", ",").split(",") if u.strip()),
        backup_dir=Path(_env("BACKUP_DIR")) if _env("BACKUP_DIR") else None,
        backup_keep_days=int(_env("BACKUP_KEEP_DAYS", "14")),
        seed_on_start=_env_bool("SEED_KNOWLEDGE_ON_START", True),
        vision_provider=vision_provider,  # type: ignore[arg-type]
        vision_model=_env("VISION_MODEL", DEFAULT_VISION_MODEL),
        embedding_provider=embedding_provider,
        embedding_model=_env("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODELS.get(embedding_provider, "")),
        embedding_dim=int(_env("EMBEDDING_DIM", "768")),
        qdrant_path=Path(_env("QDRANT_PATH")) if _env("QDRANT_PATH") else None,
        rag_collection=_env("RAG_COLLECTION", "rd_ax_knowledge"),
        rag_top_k=int(_env("RAG_TOP_K", "5")),
        pdf_dpi=int(_env("PDF_DPI", "150")),
        template_path=Path(_env("PPT_TEMPLATE")) if _env("PPT_TEMPLATE") else PROJECT_ROOT / "assets" / "master_template.pptx",
        mcp_enabled=_env_bool("MCP_ENABLED", True),
        web_research=_env_bool("WEB_RESEARCH", True),
        researcher_mode="single" if _env("RESEARCHER_MODE", "multi").lower() == "single" else "multi",
        incubation_mode=_env_bool("INCUBATION_MODE", True),
        pipeline_improver=_env_bool("PIPELINE_IMPROVER", True),
        mcp_transport=_env("MCP_TRANSPORT", "auto").lower(),
        ppt_visual_qa=_env_bool("PPT_VISUAL_QA", True),
        context_budget_tokens=max(2000, int(_env("CONTEXT_BUDGET_TOKENS", "20000") or 20000)),
        execution_cache=_env_bool("EXECUTION_CACHE", True),
        two_strike_breaker=_env_bool("TWO_STRIKE_BREAKER", True),
        lead_mcp_token=_env("LEAD_MCP_TOKEN", DEFAULT_LEAD_TOKEN),
        mcp_host=_loopback_host("MCP_HOST"),
        mcp_base_port=int(_env("MCP_BASE_PORT", "8001")),
        dashboard_host=_loopback_host("DASHBOARD_HOST"),
        dashboard_port=int(_env("DASHBOARD_PORT", "8000")),
        require_cf_access=_env_bool("REQUIRE_CF_ACCESS"),
        cf_access_team_domain=_env("CF_ACCESS_TEAM_DOMAIN").removeprefix("https://").rstrip("/"),
        cf_access_aud=_env("CF_ACCESS_AUD"),
        rate_limit_per_min=int(_env("RATE_LIMIT_PER_MIN", "10")),
        local_dev_role=_env("LOCAL_DEV_ROLE", "lead").lower(),
        default_role=_env("DEFAULT_ROLE", "member").lower(),
        org_email_domains=tuple(d.strip().lower().lstrip("@") for d in
                                _env("ORG_EMAIL_DOMAINS").replace(";", ",").split(",") if d.strip()),
        lead_emails=tuple(e.strip().lower() for e in _env("LEAD_EMAILS").replace(";", ",").split(",") if e.strip()),
        permissions_file=Path(_env("PERMISSIONS_FILE")) if _env("PERMISSIONS_FILE") else None,
        public_share_links=_env_bool("PUBLIC_SHARE_LINKS"),
        public_url=_env("PUBLIC_URL", "").strip().rstrip("/"),
        team_fallback_daily_limit_usd=float(_env("TEAM_FALLBACK_DAILY_LIMIT_USD", "0")),
        background_provider=_env("BACKGROUND_PROVIDER", "").lower(),
        background_model=_env("BACKGROUND_MODEL", ""),
        quick_daily_limit_usd=float(_env("QUICK_DAILY_LIMIT_USD", "5")),
        quick_timeout_s=float(_env("QUICK_TIMEOUT_SECONDS", "10")),
        fast_first_token_s=float(_env("FAST_FIRST_TOKEN_SECONDS", "6")),
        fast_cooldown_s=float(_env("FAST_COOLDOWN_SECONDS", "300")),
        fast_models={
            "gemini": _env("FAST_GEMINI_MODEL", DEFAULT_FAST_MODELS["gemini"]),
            "claude": _env("FAST_CLAUDE_MODEL", DEFAULT_FAST_MODELS["claude"]),
            "openai": _env("FAST_OPENAI_MODEL", DEFAULT_FAST_MODELS["openai"]),
        },
        fast_provider=_env("FAST_PROVIDER", "").strip().lower(),
        router_tier=(_env("ROUTER_TIER", "fast").strip().lower() or "fast"),
        hot_path_async=_env_bool("HOT_PATH_ASYNC", True),
        review_on_gate=_env_bool("REVIEW_ON_GATE", True),
        copilot_enabled=_env_bool("COPILOT_ENABLED", True),
        public_mcp_url=_env("PUBLIC_MCP_URL", "").strip().rstrip("/"),
        worker_enabled=_env_bool("WORKER_ENABLED", True),
        worker_timeout_s=float(_env("WORKER_TIMEOUT_SECONDS", "300")),
        public_worker_url=_env("PUBLIC_WORKER_URL", "").strip().rstrip("/"),
        hosted_cli_enabled=_env_bool("HOSTED_CLI_ENABLED", True),
        hosted_cli_max_per_user=max(1, int(_env("HOSTED_CLI_MAX_PER_USER", "2") or 2)),
        hosted_cli_max_total=max(1, int(_env("HOSTED_CLI_MAX_TOTAL", "6") or 6)),
        hosted_cli_timeout_s=float(_env("HOSTED_CLI_TIMEOUT_SECONDS", "300") or 300),
        hosted_codex_bin=_env("HOSTED_CODEX_BIN", "").strip().strip('"'),
        hosted_gemini_bin=_env("HOSTED_GEMINI_BIN", "").strip().strip('"'),
        hosted_gemini_cloud_project=_env("HOSTED_GEMINI_CLOUD_PROJECT", "").strip().strip('"'),
        image_model=_env("IMAGE_MODEL", DEFAULT_IMAGE_MODEL),
        concept_image_enabled=_env_bool("CONCEPT_IMAGE_ENABLED", True),
        review_enforce_budget=_env_bool("REVIEW_ENFORCE_BUDGET", False),
        review_route=_env("REVIEW_ROUTE", "auto").lower(),
        refine_loop=_env("RDAX_REFINE_LOOP", "shadow").lower(),
        refine_max_rounds=max(1, int(_env("REFINE_MAX_ROUNDS", "3"))),
        refine_budget_s=max(0, float(_env("REFINE_BUDGET_S", "1800"))),
        refine_budget_tokens=max(0, int(_env("REFINE_BUDGET_TOKENS", "200000"))),
        refine_daily_rounds_per_member=max(0, int(_env("REFINE_DAILY_ROUNDS_PER_MEMBER", "30"))),
        refine_shadow_sample=min(1., max(0., float(_env("REFINE_SHADOW_SAMPLE", "0")))),
        refine_dual_draft=_env("REFINE_DUAL_DRAFT", "off"),
        system_api_for_final=_env_bool("SYSTEM_API_FOR_FINAL", True),
        rag_llm_assist=_env_bool("RAG_LLM_ASSIST", True),
        rag_extract_figures=_env_bool("RAG_EXTRACT_FIGURES", True),
        context_mode=_env("CONTEXT_MODE", "auto").lower(),
        context_raw_threshold_chars=max(1000, int(_env("CONTEXT_RAW_THRESHOLD_CHARS", "6000") or 6000)),
        mail_imap_host=_env("MAIL_IMAP_HOST", "wmbox2.ecount.com"),
        mail_imap_port=int(_env("MAIL_IMAP_PORT", "993") or 993),
        mail_smtp_host=_env("MAIL_SMTP_HOST", "wsmtp.ecount.com"),
        mail_smtp_port=int(_env("MAIL_SMTP_PORT", "465") or 465),
    )
    return settings
