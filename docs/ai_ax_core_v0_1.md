# 뷰티디바이스 선행연구팀 AI/AX 시스템 — Core v0.1 구현 명세서

> **대상 도구:** Claude Code (본 문서를 프로젝트 루트에 두고 구현 지시용 스펙으로 사용)  
> **개발 환경:** Windows 10/11, Python 3.11+ (Docker 불필요, Zero-Setup 로컬 실행)  
> **핵심 목표:** 팀장 1인의 미니 AX 환경으로 시작하되, 추후 팀원(회로·펌웨어·기구·기획)이 Slack으로 합류해도 Core 수정 없이 확장 가능한 **경량·저토큰 멀티 에이전트 코어 + Slack Socket Mode 어댑터** 구축

---

## 1. 핵심 설계 원칙 (Architecture Principles)

1. **프로토타입 & 기술 검증(PoC) 중심**
   * 양산(금형, DFM, EVT/DVT/PVT, 양산 원가 최적화) 관점을 배제한다.
   * 모든 에이전트는 **핵심 기술 가설 증명(Benchtop PoC), 신속 제작(Eval-Kit, 3D 프린팅, CNC), 효능·안전성 검증, 작동 시연(Working Mockup)**에 집중한다.
2. **채널 독립형 구조 (Slack 확장성 내장)**
   * 입출력 채널(Slack/CLI)과 Core Engine을 완벽히 분리한다.
   * 모든 외부 입력은 표준 `IncomingEvent`로 변환되며, `Slack Channel = ProjectSpace`, `Slack Thread = TaskThread`, `User/Bot = Actor`로 1:1 매핑한다.
3. **경량·저토큰 오케스트레이션 (`3-Tier Router + Pass-by-Reference`)**
   * **3-Tier 라우팅:** 단순 질의(`Tier 0`), 단발 전문업무(`Tier 1`), 대형 복합과제(`Tier 2: 표준 Playbook`)로 분류하여 불필요한 에이전트 호출을 차단한다.
   * **Pass-by-Reference:** 에이전트는 전체 보고서를 로컬 파일(`workspace/`)에 저장하고, 오케스트레이터에는 300~500토큰 이내의 `SummaryCard`만 반환하여 컨텍스트 폭발을 막는다.
4. **2단계 적응형 독립 리뷰어 (Adaptive Cross-Model Reviewer)**
   * **1차(0토큰):** Python 코드로 스키마 누락, 예산/KPI 제약 위반 여부를 즉시 검증한다.
   * **2차(교차 모델):** 중요 마일스톤에서만 작성 모델과 다른 LLM(Claude/Gemini 작성 → GPT 리뷰, GPT 작성 → Claude 리뷰)이 감사한다. 최대 2회 반려 후 자동 `ESCALATE`(팀장 판단 요청).

---

## 2. 디렉터리 구조

```text
rd-ax-core/
├── .env.example                 # API 키 및 Slack 토큰 템플릿
├── pyproject.toml               # 의존성 및 프로젝트 설정 (또는 requirements.txt)
├── run.py                       # 실행 진입점 (--mode slack | --mode cli)
├── core/
│   ├── __init__.py
│   ├── config.py                # 환경변수 로드 및 모델 매핑 설정
│   ├── schemas.py               # 5대 핵심 Pydantic 데이터 규격
│   ├── blackboard.py            # SQLite 기반 프로젝트 상태 및 Artifact 파일 관리
│   ├── llm_clients.py           # Claude / Gemini / OpenAI 통합 비동기 래퍼
│   ├── router.py                # Claude 3-Tier 라우터 + 4대 표준 Playbook
│   ├── reviewer.py              # 1차 Python 규칙 검증 + 2차 교차 모델 리뷰어
│   └── engine.py                # DAG 실행기 (병렬/직렬 실행 + 리뷰 루프 + HumanGate)
├── agents/
│   ├── __init__.py
│   ├── prompts.py               # 프로토타입 중심 8개 전문 에이전트 시스템 프롬프트
│   └── registry.py              # 에이전트 레지스트리 및 단일 에이전트 실행기
├── adapters/
│   ├── __init__.py
│   ├── slack_app.py             # Slack Bolt Socket Mode 어댑터 (메시지/파일/버튼)
│   └── cli_app.py               # 로컬 터미널 테스트용 CLI 어댑터
├── data/                        # (자동 생성) SQLite DB 저장 폴더
└── workspace/                   # (자동 생성) 프로젝트별 산출물(.md/.json/.pptx) 및 첨부파일
```

---

## 3. 기술 스택 및 의존성

Windows 환경에서 별도 컴파일이나 Docker 없이 `pip install`만으로 즉시 구동되도록 구성한다.

* **Python:** 3.11+
* **필수 패키지:**
  * `pydantic>=2.7.0` (데이터 스키마 및 Structured Output)
  * `python-dotenv>=1.0.0` (환경변수 관리)
  * `slack-bolt>=1.20.0` (Slack Socket Mode 및 Block Kit 인터랙션)
  * `anthropic>=0.40.0` (Claude API — Orchestrator, Planner, HW, FW, PMO, PPT)
  * `google-genai>=1.0.0` (Gemini API — Researcher, 멀티모달 파싱)
  * `openai>=1.50.0` (OpenAI API — Strategist, ME, Cross-Model Reviewer)
  * `rich>=13.7.0` (CLI 테스트 및 로그 가독성)
  * `httpx>=0.27.0` (Slack 첨부파일 비동기 다운로드)

---

## 4. Core 데이터 규격 (`core/schemas.py`)

모든 모듈은 아래 Pydantic 모델을 표준 계약(Contract)으로 사용한다.

```python
from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class Actor(BaseModel):
    id: str  # 예: "lead_01", "slack_U12345", "agent_hw_eng"
    name: str
    role: Literal["lead", "planner", "hw", "fw", "me", "ai_agent"]
    is_human: bool = True


class IncomingEvent(BaseModel):
    event_id: str
    project_id: str  # Slack channel_id와 1:1 매핑
    thread_id: str   # Slack thread_ts와 1:1 매핑
    source: Literal["cli", "slack"]
    actor: Actor
    message: str
    attachments: list[str] = Field(default_factory=list)  # 로컬 다운로드된 파일 경로
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class PoCCharter(BaseModel):
    """선행연구 프로토타입 과제 헌장 (모든 에이전트가 공통 참조하는 100토큰 기준표)"""
    core_hypothesis: str = ""                 # 증명할 핵심 기술 가설
    success_kpis: dict[str, Any] = Field(default_factory=dict)  # Go/No-Go 정량 기준
    proto_budget_krw: Optional[int] = None    # 시제품 제작 예산 한도
    target_demo_weeks: Optional[int] = None   # 목표 워킹목업 시연 주차
    regulatory_boundary: str = "일반 미용기기 범위 유지"  # 의료/미용기기 경계선


class SubTask(BaseModel):
    task_id: str
    agent_id: Literal[
        "researcher", "strategist", "planner",
        "hw_eng", "fw_eng", "me_eng",
        "pmo_wbs", "ppt_builder"
    ]
    instruction: str
    input_artifact_ids: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)  # 비어있으면 병렬 실행
    require_llm_review: bool = False  # True일 때만 2차 교차 모델 리뷰어 호출


class TaskPlan(BaseModel):
    tier: Literal["tier0_direct", "tier1_targeted", "tier2_playbook"]
    playbook_id: Optional[Literal[
        "pb_poc_proposal", "pb_proto_plan", "pb_tech_dive", "pb_spec_tradeoff"
    ]] = None
    intent_summary: str
    direct_answer: Optional[str] = None  # tier0_direct일 때 바로 반환할 답변
    charter_updates: Optional[dict[str, Any]] = None  # 대화에서 추출된 PoCCharter 업데이트
    subtasks: list[SubTask] = Field(default_factory=list)


class SummaryCard(BaseModel):
    """Pass-by-Reference용 경량 요약 카드 (~300토큰 제한)"""
    headline: str
    key_findings: list[str] = Field(max_length=5)
    key_metrics: dict[str, Any] = Field(default_factory=dict)
    open_risks: list[str] = Field(default_factory=list)


class Artifact(BaseModel):
    artifact_id: str  # 예: "art_research_v1"
    project_id: str
    artifact_type: Literal["research", "business", "prd", "hw", "fw", "me", "wbs", "ppt"]
    version: int = 1
    author: Actor
    author_model: str
    status: Literal["draft", "verified", "approved", "rejected"] = "draft"
    summary: SummaryCard
    content_path: str  # workspace/{project_id}/artifacts/{artifact_id}.md
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ReviewIssue(BaseModel):
    severity: Literal["critical", "major", "minor"]
    category: Literal["grounding", "hypothesis_fit", "safety_physics", "over_engineering", "schema"]
    description: str
    fix_instruction: str


class ReviewResult(BaseModel):
    target_artifact_id: str
    reviewer_model: str
    decision: Literal["PASS", "REJECT", "ESCALATE"]
    issues: list[ReviewIssue] = Field(default_factory=list)
    advisory_notes: list[str] = Field(default_factory=list)  # 향후 양산 이관 시 참고 메모(반려 사유 아님)
    retry_count: int = 0


class ProjectBlackboard(BaseModel):
    project_id: str
    project_name: str
    phase: Literal["ideation", "poc_proposal", "proto_plan", "execution"] = "ideation"
    charter: PoCCharter = Field(default_factory=PoCCharter)
    latest_artifacts: dict[str, str] = Field(default_factory=dict)  # {artifact_type: artifact_id}
    pending_human_gate: Optional[dict[str, Any]] = None
```

---

## 5. 핵심 모듈별 구현 명세

### 5.1 `core/llm_clients.py` (통합 모델 래퍼)
* 3사 SDK(`anthropic`, `google-genai`, `openai`)를 단일 인터페이스로 추상화한다.
* 주요 메서드:
  * `async generate_text(provider, model, system_prompt, user_prompt, temperature=0.3) -> tuple[str, dict]` (응답 텍스트 + 토큰 사용량)
  * `async generate_structured(provider, model, system_prompt, user_prompt, response_schema: type[BaseModel]) -> tuple[BaseModel, dict]`
* 기본 모델 매핑 (`core/config.py`에서 환경변수로 오버라이드 가능):
  * `claude`: `claude-sonnet-4-20250514` (또는 최신 Sonnet)
  * `gemini`: `gemini-2.5-pro` (또는 `gemini-2.5-flash`)
  * `openai`: `gpt-4o` (또는 `o3-mini` / `gpt-4.1`)

### 5.2 `core/blackboard.py` (SQLite 상태 & 파일 저장소)
* DB 경로: `data/blackboard.db` (표준 `sqlite3` 사용)
* 테이블 3개:
  1. `projects(project_id PK, data_json, updated_at)`
  2. `artifacts(artifact_id PK, project_id, artifact_type, version, status, data_json, created_at)`
  3. `events_log(event_id PK, project_id, thread_id, actor_json, message, created_at)`
* **상태 격리 원칙:**
  * `get_verified_summaries(project_id)`는 `status IN ('verified', 'approved')`인 최신 산출물의 `SummaryCard`만 반환한다. (`draft`, `rejected`는 타 에이전트에 노출 금지)
  * 원문 상세 내용은 `workspace/{project_id}/artifacts/{artifact_id}.md`에 UTF-8로 저장한다.

### 5.3 `core/router.py` (3-Tier 라우터 & 4대 Playbook)
* Claude Structured Output으로 `TaskPlan`을 생성한다.
* 입력 컨텍스트: `ProjectBlackboard.charter` + `verified_summaries` + 현재 `IncomingEvent.message`.
* **4대 표준 Playbook (`tier2_playbook` 시 자동 로드):**
  1. `pb_poc_proposal`: `researcher` + `strategist`(병렬) → `planner` → `[LLM Review]` → `hw_eng` + `fw_eng` + `me_eng`(병렬: 개략 타당성/예산) → `[LLM Review]` → `HumanGate(PPT 생성 승인)`
  2. `pb_proto_plan`: `hw_eng` + `me_eng`(병렬: Benchtop/목업 상세) → `fw_eng` → `[LLM Review]` → `pmo_wbs`
  3. `pb_tech_dive`: `researcher` → `hw_eng` (필요 시) → `[LLM Review]`
  4. `pb_spec_tradeoff`: `hw_eng` + `fw_eng` + `me_eng` + `strategist`(병렬 영향도 분석) → `[LLM Review]`

### 5.4 `core/reviewer.py` (2단계 적응형 리뷰어)
* **1단계 (0토큰 Python 검증):**
  * `SummaryCard.headline` 비어있음, `key_findings` 0개, 원문 길이 100자 미만 시 즉시 `REJECT`.
  * `charter.proto_budget_krw`가 설정되어 있는데 `key_metrics`의 예상 시제품 비용이 예산을 30% 이상 초과하면 `major` 이슈 자동 추가.
* **2단계 (교차 모델 LLM 검증 — `require_llm_review=True`일 때만 실행):**
  * 작성자 모델이 `claude` 또는 `gemini`이면 **OpenAI(GPT)**가 리뷰.
  * 작성자 모델이 `openai`이면 **Claude**가 리뷰.
  * 4대 감사 기준: ① 근거 정합성, ② 가설-실험 정합성, ③ 물리/피부 안전성(화상·전기·발열), ④ Over-engineering(양산용 불필요 스펙) 차단.
  * `retry_count >= 2`이면 자동으로 `decision="ESCALATE"`로 전환하여 팀장님(Slack)에게 판단을 요청한다.

### 5.5 `agents/registry.py` & `agents/prompts.py` (8개 전문 에이전트)
각 에이전트는 실행 시 `[Markdown 상세 보고서]`와 `[SummaryCard JSON]`을 함께 생성한다.

| ID | 모델 | 프로토타입 중심 시스템 프롬프트 핵심 지침 |
| :--- | :--- | :--- |
| `researcher` | Gemini | 피부과학 기전 논문, 경쟁사 스펙, 선행특허 회피 포인트 분석. 추정치는 반드시 `[추정]` 표기. |
| `strategist` | OpenAI | 시장 기회, 시제품 개발 예산 추정, 식약처/FDA **의료기기 vs 미용기기 경계선** 판별, 레드팀(실패 요인 공격). |
| `planner` | Claude | **PoC 기획서**: 검증할 핵심 가설, 정량 KPI, Go/No-Go 판정 기준 정의. 양산 마케팅 요소 배제. |
| `hw_eng` | Claude | Eval-Kit/상용 모듈 조합 vs 커스텀 PoC PCB 비교, 구동부/전원부 블록도, 계측 포인트, Mouser/Digikey 기준 시제품 BOM. |
| `fw_eng` | Claude | STM32/ESP32 등 신속 개발 MCU 기반 제어, **실험용 파라미터 실시간 튜닝/로깅**, 필수 안전 인터락(과열/접촉/Watchdog). |
| `me_eng` | OpenAI | 3D 프린팅(SLA/SLS)·CNC 가공용 목업 구조, 피부 접촉부 소재/임시 방열, 팬텀/인비트로 **실험용 지그(Jig)** 설계. |
| `pmo_wbs` | Claude | `Benchtop PoC → Working Mockup → 효능/안전성 검증 및 시연` 단계별 WBS, 부품 리드타임 및 테스트 프로토콜. |
| `ppt_builder` | Claude | v0.1에서는 경영진 보고용 **구조화된 슬라이드 스토리보드(JSON + Markdown)** 생성 (추후 `python-pptx` MCP 연동 지점). |

### 5.6 `core/engine.py` (DAG 실행기)
* `TaskPlan.subtasks`의 `depends_on`을 해석하여 독립된 태스크는 `asyncio.gather`로 **병렬 실행**한다.
* 각 태스크 완료 시 진행 콜백(`on_progress(status_msg)`)을 호출하여 Slack 스레드에 실시간 상태를 보고한다.
* 리뷰어 `REJECT` 시 `fix_instruction`을 프롬프트에 주입해 해당 에이전트를 재실행한다(최대 2회).
* `ESCALATE` 또는 `pb_poc_proposal`의 최종 단계 도달 시 `ProjectBlackboard.pending_human_gate`를 설정하고 실행을 일시 중지한다.

### 5.7 `adapters/slack_app.py` (Slack Socket Mode 어댑터)
* `slack_bolt.async_app.AsyncApp` + `AsyncSocketModeHandler` 사용.
* **이벤트 처리:**
  * `@app.event("app_mention")`: 봇 호출 시 채널 ID를 `project_id`, 스레드 `ts`를 `thread_id`로 매핑해 `IncomingEvent` 생성.
  * 첨부 파일이 있으면 `workspace/{project_id}/inputs/`에 다운로드 후 경로 전달.
  * 실행 중에는 스레드에 `"🔄 [Router] 요청 분석 중..."` → `"⚡ [Researcher + Strategist] 병렬 실행 중..."` 식으로 진행 메시지를 업데이트한다.
* **Block Kit 인터랙티브 버튼 (Human Gate):**
  * 검토 완료 또는 에스컬레이션 시 스레드에 `SummaryCard` 요약과 함께 버튼 3종 출력:
    * `[✅ 승인 및 다음단계]` (`action_id="gate_approve"`)
    * `[✏️ 조건 수정 / 피드백]` (`action_id="gate_revise"`)
    * `[📄 전체 산출물 경로 확인]` (`action_id="gate_view"`)

---

## 6. Slack App 세팅 가이드 (Windows 로컬 실행용, 5분 완성)

1. [api.slack.com/apps](https://api.slack.com/apps) 접속 → **Create New App** → **From scratch** 선택 (이름 예: `RD-AX-Lead`, 테스트용 개인 워크스페이스 선택).
2. **Socket Mode 활성화:**
   * 좌측 메뉴 **Socket Mode** → Enable Socket Mode 켜기.
   * App-Level Token 생성 (이름: `socket-token`, Scope: `connections:write`) → 발급된 `xapp-...` 토큰 복사.
3. **권한(OAuth & Permissions) 설정:**
   * **Bot Token Scopes**에 아래 권한 추가:
     * `app_mentions:read`
     * `channels:history`, `groups:history` (비공개 채널 프로젝트용)
     * `chat:write`
     * `files:read`, `files:write`
     * `reactions:write`
   * 상단 **Install to Workspace** 클릭 → 발급된 `xoxb-...` Bot Token 복사.
4. **이벤트 구독(Event Subscriptions) 설정:**
   * Enable Events 켜기 → **Subscribe to bot events**에 `app_mention` 추가 → Save Changes.
5. **인터랙션(Interactivity & Shortcuts) 설정:**
   * Interactivity 켜기 (Socket Mode 사용 시 Request URL 입력 불필요) → Save Changes.
6. **`.env` 파일 작성:**
   ```env
   SLACK_BOT_TOKEN=xoxb-your-bot-token
   SLACK_APP_TOKEN=xapp-your-app-token
   ANTHROPIC_API_KEY=sk-ant-...
   GEMINI_API_KEY=AIza...
   OPENAI_API_KEY=sk-...
   ```
7. Slack에 `#poc-test` 채널을 만들고 `/invite @RD-AX-Lead`로 봇을 초대한 뒤 `python run.py --mode slack` 실행.

---

## 7. Claude Code 구현 지시 체크리스트

Claude Code에게 본 문서를 읽힌 뒤 아래 순서대로 구현 및 검증을 진행하도록 지시하세요.

- [ ] **Step 1:** 프로젝트 디렉터리 구조, `pyproject.toml`, `.env.example`, `core/config.py`, `core/schemas.py` 생성
- [ ] **Step 2:** `core/blackboard.py` (SQLite + 로컬 파일 저장) 및 `core/llm_clients.py` (3사 LLM 통합 비동기 래퍼) 구현
- [ ] **Step 3:** `agents/prompts.py` (8개 프로토타입 중심 에이전트 프롬프트), `agents/registry.py`, `core/router.py`, `core/reviewer.py` 구현
- [ ] **Step 4:** `core/engine.py` (병렬/직렬 DAG 실행 + 리뷰 루프 + HumanGate) 구현
- [ ] **Step 5:** `adapters/cli_app.py` 및 `adapters/slack_app.py` (Socket Mode + Block Kit 버튼), `run.py` 구현
- [ ] **Step 6:** `python run.py --mode cli`로 가상 뷰티디바이스 주제 1건 E2E 드라이런 테스트 후, `python run.py --mode slack` 연결 검증