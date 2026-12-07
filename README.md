# rd-ax-core — 뷰티디바이스 선행연구팀 AI/AX Core v0.1

팀장 1인의 미니 AX 환경에서 시작해, 팀원이 Slack 으로 합류해도 Core 수정 없이 확장할 수 있는
경량 멀티 에이전트 코어와 Slack Socket Mode 어댑터입니다. 구현 명세는 [`docs/ai_ax_core_v0_1.md`](docs/ai_ax_core_v0_1.md) 에 있습니다.

## 구조

```text
run.py                  실행 진입점 (--mode cli | slack, --mock)
core/config.py          .env 로드, 모델 매핑, 키 없는 제공사 자동 대체
core/schemas.py         5대 핵심 Pydantic 규격 + LLM Structured Output 스키마
core/blackboard.py      SQLite(data/blackboard.db) + workspace/{project}/artifacts/*.md
core/llm_clients.py     Claude / Gemini / OpenAI 통합 비동기 래퍼 + MockLLMClient
core/router.py          3-Tier 라우터 + 4대 Playbook
core/reviewer.py        1차 Python 규칙 검증 + 2차 교차 모델 리뷰
core/engine.py          DAG 실행기 (병렬/직렬, 리뷰 루프, HumanGate)
agents/prompts.py       8개 에이전트 + 라우터 + 리뷰어 프롬프트
agents/registry.py      에이전트 레지스트리 / 단일 에이전트 실행기
adapters/cli_app.py     터미널 CLI
adapters/slack_app.py   Slack Bolt Socket Mode (멘션, 첨부, 버튼 3종)
tests/                  단위·E2E 테스트 (모의 LLM, 키 불필요)
```

## Windows 설치 (Python 3.11+)

```powershell
cd C:\path\to\agent_pj
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # 메모장으로 열어 키/토큰 입력
```

## 실행

```powershell
# 1) API 키 없이 드라이런 (모의 LLM)
python run.py --mode cli --mock --once "RF 홈뷰티 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 10주 안에 시연" --auto-approve

# 2) 대화형 CLI (실제 LLM)  — /approve, /revise <피드백>, /view, /charter, /quit
python run.py --mode cli --project rf_device

# 3) Slack (Socket Mode) — 명세서 6장 순서로 앱 생성 후
python run.py --mode slack

# 테스트
python -m pytest
```

## 모델 기본값 (환경변수로 변경 가능)

| 제공사 | 기본값 | 환경변수 | 명세서 v0.1 값 |
| --- | --- | --- | --- |
| Claude | `claude-sonnet-5-5` | `CLAUDE_MODEL` | claude-sonnet-4-20250514 |
| Gemini | `gemini-3.1-pro-preview` | `GEMINI_MODEL` | gemini-2.5-pro |
| OpenAI | `gpt-5.5` | `OPENAI_MODEL` | gpt-4o |

- Gemini 기본값은 preview 모델입니다. 안정판이 필요하면 `GEMINI_MODEL` 로 바꾸세요.
- 리뷰어만 다른 모델을 쓰려면 `REVIEWER_CLAUDE_MODEL`, `REVIEWER_OPENAI_MODEL` 을 지정합니다.
- 최신 Claude/GPT 추론 모델은 temperature 를 받지 않아 Gemini 에만 전달합니다. Claude 는 `CLAUDE_EFFORT`(기본 medium)로 깊이를 조절합니다.
- Claude 가 안전 사유로 거절하면 서버측 대체 모델로 재시도합니다(`CLAUDE_FALLBACKS=default`, 끄려면 `off`).
- 키가 없는 제공사의 에이전트는 Claude → OpenAI → Gemini 순으로 자동 대체됩니다. 키 하나만 있어도 동작합니다.

## 동작 요약

1. 요청 → `IncomingEvent` (Slack 채널 = project_id, 스레드 = thread_id)
2. 라우터가 `tier0_direct` / `tier1_targeted` / `tier2_playbook` 판정, 대화에서 PoC 헌장(가설·KPI·예산·주차) 추출
3. 엔진이 의존성 없는 태스크를 병렬 실행. 에이전트는 원문을 `.md` 로 저장하고 SummaryCard 만 반환
4. 리뷰: 1차 규칙 검증(빈 요약, 100자 미만, 예산 30% 초과) → 지정 단계만 교차 모델 리뷰
   반려 시 수정 지시를 넣어 최대 2회 재작성, 그래도 반려면 ESCALATE
5. ESCALATE 또는 PoC 제안 완료 시 HumanGate: 승인 / 수정 / 산출물 경로 (Slack 버튼 3종)
6. 다른 에이전트에는 verified/approved 산출물 요약만 노출 (draft/rejected 격리)

## Slack 수정 요청 흐름

`✏️ 조건 수정 / 피드백` 버튼을 누른 뒤, 같은 스레드에서 봇을 멘션해 피드백을 입력하면 그 메시지가 수정 지시로 반영됩니다.
