# RD-AX — 뷰티디바이스 선행연구팀 AI/AX

[공동 개발 기준서](PROJECT_CONTEXT.md) · [개발 현황](docs/DEVELOPMENT_STATUS.md) · [구조도](docs/ARCHITECTURE.md) · [설계 결정](docs/adr/README.md)

[현재 버전](core/versions.toml) · [버전 관리 정책](docs/VERSION_POLICY.md) · [Platform 변경 이력](docs/CHANGELOG_PLATFORM.md) · [Engine 변경 이력](docs/CHANGELOG_ENGINE.md)

[Connect 설치 안내](docs/CONNECT.md) · [Connect 변경 이력](docs/CHANGELOG_CONNECT.md)

PC 점검은 [엔진 기능 확인](docs/v1_0_PC_확인_가이드.md)과 [Gemini 연결 확인](docs/v1_0_1_PC_확인_가이드.md)을 참고하세요.

팀장 1인의 미니 AX 환경에서 시작해, 팀원이 Slack 으로 합류해도 Core 수정 없이 확장할 수 있는
경량 멀티 에이전트 코어와 Slack Socket Mode 어댑터입니다. 구현 명세는 [`docs/ai_ax_core_v0_1.md`](docs/ai_ax_core_v0_1.md),
v0.2(멀티모달 RAG + PPT 빌더 MCP)는 [`docs/ai_ax_v0_2_mcp_rag_ppt.md`](docs/ai_ax_v0_2_mcp_rag_ppt.md) 에 있습니다.
v0.3(외부 리서치·계산/WBS 엑셀 MCP, 사내 KB 일괄 적재, Stage 2)은 [`docs/ai_ax_v0_3_mcp_stage_2.md`](docs/ai_ax_v0_3_mcp_stage_2.md) 입니다.
v0.4(웹 지휘통제실 + 팀장 전용 Antigravity HTTP MCP 연동)는 [`docs/ai_ax_v0_4_antigravity.md`](docs/ai_ax_v0_4_antigravity.md) 입니다.
v0.5(Cloudflare Tunnel + Access 외부 배포, 보안 강화, 24시간 감시·자동 복구)는 [`docs/ai_ax_v0_5_24.md`](docs/ai_ax_v0_5_24.md) 입니다.
v0.61(안정화·사용편의: Qdrant 단일 점유, SQLite WAL, PPT COM 락, LLM 재시도·비용 차단기, 작업 중단/재시도, doctor, 자동 백업)은 [`docs/ai_ax_v0_61.md`](docs/ai_ax_v0_61.md) 입니다.
과거 v0.61 PC 확인 순서는 [`docs/v0_61_PC_확인_가이드.md`](docs/v0_61_PC_확인_가이드.md), 이전 버전은 [`docs/v0_5_PC_확인_가이드.md`](docs/v0_5_PC_확인_가이드.md) (v0.4 는 [`docs/v0_4_PC_확인_가이드.md`](docs/v0_4_PC_확인_가이드.md), v0.3 은 [`docs/v0_3_PC_확인_가이드.md`](docs/v0_3_PC_확인_가이드.md), v0.2 는 [`docs/v0_2_PC_확인_가이드.md`](docs/v0_2_PC_확인_가이드.md)) 를 보세요.

## 구조

```text
run.py                  실행 진입점 (--mode cli | slack | all | api, --mock)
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
adapters/slack_app.py   Slack Bolt Socket Mode (멘션, 첨부 자동 학습, 버튼 3종, .pptx 업로드)
core/mcp_client.py      로컬 MCP 서버 호출 래퍼 (stdio 하위 프로세스 / inprocess)
mcp_servers/rag_server.py          3-Tier 멀티모달 RAG (PyMuPDF/PowerPoint PNG → Vision 파싱 → Qdrant Local)
mcp_servers/ppt_builder_server.py  템플릿 .pptx 생성 + 차트 + Visual QA 자가 수정
mcp_servers/ppt_render.py          7종 레이아웃 슬롯 규격과 렌더링 공통 코드
mcp_servers/web_search_server.py   (v0.3) Tavily 웹/특허 + PubMed 논문 검색
mcp_servers/compute_excel_server.py (v0.3) 안전 계산기 + WBS 간트차트 .xlsx 생성
core/safe_calc.py                  (v0.3) 제한된 Python 계산기 (math/statistics 만 허용, 3초 제한)
scripts/ingest_company_kb.py       (v0.3) 사내 공용/직군별 문서 일괄 RAG 적재 (SHA-256 중복 방지)
scripts/create_default_template.py 기본 마스터 템플릿 생성 → assets/master_template.pptx
core/telemetry.py                  (v0.4) execution_events / pipeline_runs / learned_rules 테이블, 모델별 단가 비용 계산
core/event_bus.py                  (v0.4) 실행 이벤트 버스 (SQLite 기록 + WebSocket 브로드캐스트)
core/api_server.py                 (v0.4) FastAPI 지휘통제실 (REST + /ws/events + dashboard/dist 서빙, Slack 양방향 알림)
mcp_servers/http_runner.py         (v0.4) MCP 서버 Streamable HTTP 모드 + X-Lead-Token 인증
mcp_servers/blackboard_server.py   (v0.4) 팀장 Antigravity 용 과제 현황/에스컬레이션 조회 + 경험 규칙 제안
scripts/start_mcp_servers.py       (v0.4) HTTP MCP 서버 5종 일괄 실행 (127.0.0.1:8001~8005) + Antigravity 설정 생성
dashboard/                         (v0.4) React + Vite + Tailwind + Recharts 웹 지휘통제실 (dist/ 빌드 포함, 디자인 기준은 dashboard/DESIGN.md)
.agents/mcp_config.example.json    (v0.4) 팀장 Antigravity App MCP 설정 예시
core/security.py                   (v0.5) Cloudflare Access 이메일/JWT 검증 미들웨어 + 사용자별 Rate Limiter
core/ppt_watch.py                  (v0.5) PowerPoint COM 렌더링 표시 파일 (멈춘 PowerPoint 정리용)
scripts/supervisor.py              (v0.5) MCP 게이트웨이 + 본체 24시간 감시·자동 재시작, 회전 로그
scripts/start_rd_ax_24h.bat        (v0.5) 작업 스케줄러가 부르는 시작 배치 (stop_rd_ax_24h.bat 로 정지)
scripts/register_task_scheduler.ps1 (v0.5) Windows 작업 스케줄러 RD-AX-Core-24H 자동 등록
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

# 4) (v0.3) PPT 이후 Stage 2(WBS 엑셀)와 영향도 분석까지 드라이런
python run.py --mode cli --mock --once "RF 홈뷰티 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 10주 안에 시연" --auto-approve --stage2 "예산 500만 원 이내로 줄이고 6주 내 시연" --tradeoff "배터리 1200mAh 로 축소"

# 5) (v0.3) 사내 공용/직군별 문서 일괄 적재 — 봇을 끄고 실행
python scripts/ingest_company_kb.py --dry-run
python scripts/ingest_company_kb.py

# 6) (v0.4) 웹 지휘통제실 + Slack 동시 실행 → http://localhost:8000
python run.py --mode all
#    키 없이 지휘통제실만 둘러보기
python run.py --mode api --mock

# 7) (v0.4) 팀장 Antigravity 용 HTTP MCP 서버 5종 (먼저 켜 두면 본체도 자동으로 HTTP 로 연결)
python scripts/start_mcp_servers.py
python scripts/start_mcp_servers.py --write-antigravity-config --global   # Antigravity 설정에 등록

# 8) (v0.5) 24시간 운영: MCP 게이트웨이 + 본체를 감시하며 죽으면 5초 뒤 자동 재시작
python scripts/supervisor.py               # (--mock 으로 키 없이 확인)
python scripts/supervisor.py --status      # 상태 + http://127.0.0.1:8000/health
python scripts/supervisor.py --stop        # 모두 정상 종료 (또는 scripts\stop_rd_ax_24h.bat)
#    로그온 시 자동 실행 등록 (Windows 작업 스케줄러, 72시간 제한 해제)
powershell -ExecutionPolicy Bypass -File scripts\register_task_scheduler.ps1 -StartNow

# 테스트
python -m pytest
```

## v0.91 (모바일 반응형 · 터치 인터랙션 · PWA)

PC·폰 확인: [docs/v0_91_PC_확인_가이드.md](docs/v0_91_PC_확인_가이드.md) · 스펙: `ax_v0_91_pwa.md` (v0.9 위에 반영)
- **768px 미만 = 모바일 전용 UI** (`hooks/useIsMobile.ts`, `layouts/MobileAppShell.tsx`): 48px 상단 헤더(☰ 과제 전환 시트 · 실시간 점) + 하단 4탭 바(현황·리서치·일정·더보기) + 빠른 입력 FAB(병목 보고 · 아이디어방 메모 · 마일스톤 추가). PC(≥768px)는 v0.85 규칙 유지, 태블릿은 사이드바 13rem · 인스펙터 420px · 표 열 축소.
- **바텀 시트** (`vaul`, MIT): `AdaptiveInspector` 가 PC 우측 480px 패널 ↔ 모바일 시트(55% / 92% 스냅) 자동 전환. 현황 인스펙터 · 달력 상세에 적용.
- **스와이프 퀵 액션** (`SwipeableRow.tsx`, 72px 임계 · 세로 스크롤 잠금): 승인 대기(→ 즉시 승인 / ← 보완 요청), 병목(→ 해소 / ← +3·+7일 · 지연 사유), 마일스톤(→ 완료 / ← 연기). 확정 전 5초 실행 취소 토스트(`UndoProvider`).
- **결과 PPT 터치 뷰어** (`MobileSlideViewer.tsx`, `react-zoom-pan-pinch` MIT): scroll-snap 캐러셀 · 핀치 줌 · 더블 탭 2배 · 전체 화면 · [이 슬라이드 보완 메모] → `POST /api/projects/{id}/slides/{n}/feedback` (Blackboard 이벤트 + Slack 스레드).
- **당겨서 새로고침 · 복귀 재동기화** (`PullToRefresh.tsx`, `useMobileReconnect.ts`): visibilitychange/online/pageshow 시 무음 재조회 + 세션 확인 (WebSocket 재연결은 기존 `useEventStream`).
- **Cloudflare Access 세션 만료 감지** (`lib/apiClient.ts`): 401 · HTML 응답 · 외부 리다이렉트 · 온라인 상태의 fetch 실패 → 상단 배너 [재인증하기].
- **PWA**: `public/manifest.json`(standalone · #F5F8FA), 아이콘 192/512/maskable/apple-touch, `viewport-fit=cover`, iOS 메타 태그, `manifest` 는 `crossorigin="use-credentials"`(Access 쿠키). `index.html` · `manifest.json` 은 `Cache-Control: no-cache`.
- **모바일 CSS 안전장치** (`index.css`): `100dvh`, `env(safe-area-inset-*)`, 입력창 16px(iOS 자동 확대 방지), 44px 터치 타겟, 탭 하이라이트 제거 + `#1C1C21` 눌림.
- 새 API: `POST /api/projects/{id}/notes` (아이디어방 메모), `POST /api/projects/{id}/slides/{n}/feedback`. DB 변경 없음.

## v0.9 (Slack 통합 운영 · 폴더 브릿지 · 개인 LLM 발화)

`#Easytem_AX`의 스레드를 아이디어방과 정식 과제로 추적합니다. 팀원은 개인 워커로 발화하거나 앞선 답변을 교차 검토하고, 드롭존에서 파일을 공유하거나 팀 파일을 로컬 미러로 받습니다.

[Slack Manifest 적용 및 팀원 PC 확인](docs/v0_9_PC_확인_가이드.md)

## v0.85 (개인 구독 워커 · 한글 가독성 · 일정·병목 달력)

PC 확인: [docs/v0_85_PC_확인_가이드.md](docs/v0_85_PC_확인_가이드.md) · 스펙: `ax_v0_85.md`
- **eztem-worker** (`worker/`, `core/worker_hub.py`): 팀원 PC 의 Claude Code / Codex / Gemini CLI 를 개인 구독으로 실행. 서버 `/ws/worker` WebSocket 에 개인 토큰으로 접속하고, 그 팀원이 시킨 텍스트·구조화 LLM 호출을 1순위로 처리 (2순위 개인 API 키, 3순위 팀 백업 키). 비용 0 으로 기록. 기본 주소 `wss://mcp.ziaco.dev/ws/worker` (`PUBLIC_WORKER_URL` 로 바꿈). 화면 `내 AI 연결` 에서 토큰 발급·ZIP 다운로드·명령 복사.
- **한글 가독성**: 13px 미만 글자 제거, 사이드바 `글자 크기 [기본 15px | 크게 17px]` (rem 기준), 페이지 제목 아래 한 줄 설명, 표 행 52px, R&D 용어(보완 필요 / 기술 검토 완료 / 팀장 승인 대기 / AI 분석 작업 현황 / 설계·검토 기준 / 표준 레퍼런스 과제 / 지식·기준 관리 / 결과 PPT).
- **리서치·근거 DB 하위 탭**: 문헌·자료 | 설계·검토 기준 | 표준 레퍼런스 과제. 팀원 열람·제안, 팀장 확정·수정·삭제 (`propose_rules`, `manage_rules`).
- **병목·지연** (`core/bottlenecks.py`, 표 `project_bottlenecks`): Slack `@봇 병목 보고: …` 자동 해석 + 확인 카드([병목 해소 처리] [팀장 개입 요청]), 현황 홈 KPI `병목·지연` → 우측 상세창(D+N 순), 과제 줄 인라인 태그.
- **일정·병목 달력** (FullCalendar MIT): 마일스톤·회의·병목 기간 레이어, 이벤트 클릭 → 상세창, 날짜 클릭 → 새 일정/병목, 마일스톤 드래그로 날짜 변경.
- **DB v10** (`core/db_v085_migration.py`): 시작 시 자동 + 백업. 수동 `python scripts/migrate_v085.py --check`.

## v0.8 (Pro-LLM · BYOK · 개인 구독 MCP · Anti-Slop v2 UI)

PC 확인: [docs/v0_8_PC_확인_가이드.md](docs/v0_8_PC_확인_가이드.md) · 스펙: `ax_v0_8_pro_llm.md`
- **아이디어방(IDEA) → 정식 과제(ACTIVE)**: 탐색방/INCUBATING 이름 변경(기존 데이터 자동 변환). 대시보드 `PromoteModal`(AI 초안 편집 + 코드 `EZT-YY-NN` + 트랙), Slack `@봇 정식과제 발의` / `@봇 요약`. 과제 코드 접두어 `PROJECT_CODE_PREFIX`(기본 EZT).
- **Track A · BYOK** (`core/crypto_vault.py`): 팀원별 개인 키(anthropic/openai/gemini/openrouter)를 Fernet 암호화 저장(`CREDENTIAL_MASTER_KEY`, 비우면 `data/secrets/credential_master.key`). 요청자(Slack ID ↔ 관리자 화면 사용자 이메일)의 키를 1순위로 쓰고 실패 시 팀 키로 이어감. `execution_events.billed_to` 기록, `TEAM_FALLBACK_DAILY_LIMIT_USD` 초과 시 개인 키 없는 요청 차단. 백그라운드 작업은 팀 키 + 저가 모델(`BACKGROUND_PROVIDER/MODEL`).
- **Track B · 개인 구독 MCP** (`core/mcp_gateway.py`): `:8000/mcp` (Streamable HTTP) + 팀원별 `X-User-Token`. 도구 `rd_list_projects · rd_get_project · rd_context_pack · rd_rag_search · rd_list_artifacts · rd_read_artifact · commit_external_work`. 웹 대체 버튼 [내 AI용 컨텍스트 복사] / [외부 작업 결과 붙여넣기 & 커밋]. 공개 주소 `PUBLIC_MCP_URL`.
- **Anti-Slop v2 UI**: 둥근 카드 제거, 1px hairline 그리드, 40px 행, 우측 480px Inspector(`?inspect=active_projects|idea_rooms|pending_actions|agent_runs|member:<id>`), SegmentedTrackBar · AgentTelemetryPanel(24h) · TeamPulseMatrix(7일). 새 화면 `내 모델 설정`.
- **DB v9** (`core/db_v08_migration.py`): 시작 시 자동 + 백업. 수동 `python scripts/migrate_v08.py --check | --new-key | --show-key`.
- `scripts/doctor.py`: BYOK 점검 + 외부 접속 점검(cloudflared 서비스, :8000/health, dashboard/dist, 공개 URL, /mcp 401).

## v0.7 (이지템 선행연구팀 AX · 실무 워크플로우 · Researcher 5-Subagent)

PC 확인: [docs/v0_7_PC_확인_가이드.md](docs/v0_7_PC_확인_가이드.md) · 스펙: `ax_v0_7_researcher_ui.md`
- **탐색방(INCUBATING) → 정식 과제(ACTIVE)**: 새 Slack 채널은 탐색방으로 시작. PDF/PPTX 업로드·대화 → `core/intake_brief.py` 가 프로젝트 개요서(필요성·배경·문헌 근거 / 핵심 기술·부품·계측장비 / WBS·개략 일정 / 추천 트랙) 생성·갱신.
  팀장이 Slack `[정식 과제 발의]` 모달 또는 대시보드에서 트랙을 골라 발의 → 과제 코드 `EZ-YYYY-NN` 발급 + 심층 리서치(`pb_deep_research`). `INCUBATION_MODE=false` 면 예전처럼 바로 정식 과제.
- **5개 트랙** (`core/tracks.py`): 회로·소자 검증형 / FW·알고리즘형 / 소재·기구형 / 통합 PoC형(기본) / 기술·특허 스터디형. 트랙에 따라 단계(스테퍼)와 참여 에이전트가 달라짐.
- **Researcher Lead + 서브에이전트** (`agents/researcher/`, `RESEARCHER_MODE=multi`): 문헌·특허/규제·배경/시장·부품/기술을 병렬 조사 후 `sub_verifier` 가 근거 등급 A/B/C 판정. 수집 출처에 없는 인용은 `[근거 부족 — 추가 조사 필요]`. 결과는 `research_evidences` (근거 매트릭스).
- **파이프라인 개선** (`core/pipeline_improver.py`, `PIPELINE_IMPROVER`): 리뷰 반려·사람 교정 → RESEARCH/PLANNING/ENGINEERING/SCHEDULE 제안 → 관리자 승인 시 `data/pipeline_tuning.json`(동의어·리서치 힌트·WBS 메모·일정 계수) 또는 규칙에 반영. 모범 과제(golden case)는 다음 개요서의 기준선.
- **DB v8** (`core/db_v07_migration.py`): 시작 시 자동 + 백업 `data/backups/blackboard_before_v0.7_*.db`. 수동: `python scripts/migrate_v07.py --check`.
- **대시보드 개편** (v0.63 규칙 포함 — v0.63 은 별도 구현되지 않고 여기 반영): 모노크롬 다크 토큰, 이모지·네온·과한 배지 제거, 원시 ID 대신 과제명/채널명, 좌측 사이드바(현황 홈 · 리서치·근거 DB · 파이프라인 개선 · 정식 과제/탐색방 목록), 과제 워크스페이스(트랙 스테퍼 · 개요서 · 근거표 · 결과 PPT). Slack 이름 캐시는 DB(`slack_names`)에 저장.
- 새 API: `/api/tracks`, `/api/projects/{id}/brief|promote|track|lifecycle|golden`, `/api/evidences`, `/api/admin/improvements|pipeline-tuning|golden-cases`.

## v0.62.1 (PC 확인 피드백 수정)

PC 확인: [docs/v0_621_PC_확인_가이드.md](docs/v0_621_PC_확인_가이드.md)
- PPT QA 미해결 항목 슬라이드별 노출 + `_qa_report.md`, 차트 y축 단위 가로 표기, Vision QA `label` 검사
- 첨부 PDF/PPTX 본문 발췌를 에이전트 입력에 포함, Planner 도 RAG 검색, 근거 범위 규칙(에이전트·리뷰어), 리뷰어에 타 산출물 요약 제공
- `core/consistency.py`: PPT 승인 전 예산 정합성(전략가 총액 vs HW·FW·ME 합계) 표시, PPT 예산 표기 지시
- PPT 요약 카드 `slide_count` = 실제 장수, PPT Builder 교차 모델 리뷰, 시작 시 시드 지식 자동 적재(`SEED_KNOWLEDGE_ON_START`)
- `PUBLIC_URL` (예: `https://rd-ax.ziaco.dev`): Slack 승인 메시지의 지휘통제실 바로가기 · 공유 링크 전체 주소.
  외부 접속 설정: [docs/ziaco_dev_Cloudflare_연결_가이드.md](docs/ziaco_dev_Cloudflare_연결_가이드.md)

## v0.62 기능 요약 (데이터 정합성 · 학습 루프)

명세: [docs/ai_ax_v0_62.md](docs/ai_ax_v0_62.md) · PC 확인: [docs/v0_62_PC_확인_가이드.md](docs/v0_62_PC_확인_가이드.md)

- **JSON Envelope** (`core/mcp_response.py`): 조회형 MCP 도구(`search_knowledge`, `list_documents`, `list_rag_documents`,
  `inspect_document_chunks`, `list_active_projects`, `list_learned_rules`, `get_project_escalations`, `list_detail_artifacts`,
  `list_meetings_and_milestones`, 웹·논문·특허 검색)는 항상 `{"ok","count","items","filters","message"}` 를 돌려준다.
  실패는 `ok=false` + `error_code`. 본체는 `MCPGateway.call_list()` 로 items 만 꺼낸다.
- **테스트 데이터 격리**: `projects` · `rag_catalog` · `execution_events` 에 `is_test`. 실제 Slack 채널 ID(`^[CGD][A-Z0-9]{8,}$`)가
  아니면서 test/mock/demo/sample 이 들어간 과제와 `rf-demo.*` 문서는 자동으로 테스트. 조회 기본값은 제외(`include_test=false`),
  대시보드 관리자 모드 `[테스트 항목 포함]` 토글. Qdrant 페이로드에도 `is_test`.
- **물리 분리**: `RD_AX_ENV=test` → `data/test_blackboard.db`, `data/qdrant_test`. `--mock` 실행은 자동으로 test.
- **마이그레이션** (`core/db_v62_migration.py`, `scripts/migrate_v062.py`, user_version 7): 백업 → 컬럼 추가 → 테스트 표시 ·
  `latest_*` 백필 · `pending→proposed`. 프로그램 시작 시 자동 적용, 스크립트는 확인 + Qdrant 표시용.
- **실행 추적**: `projects.latest_run_id / latest_intent / latest_run_status / latest_run_updated_at` 을 엔진 생명주기에서 원자적으로 갱신
  (`running → reviewing → waiting_approval | completed | failed | cancelled | interrupted`). 기동 시 좀비 런을 `interrupted` 로 복구.
- **학습 루프** (`core/rule_learning.py`): 리뷰어 major/critical 반려, Slack 스레드 교정, [✏️ 수정 요청] 피드백 → 경량 LLM 이
  재사용 규칙 1문장 + domain 추출 → 같은 domain 비슷한 규칙이면 `evidence_count += 1`, 아니면 `proposed`. 승인 규칙은
  `[팀 누적 경험 규칙]` 으로 에이전트(직군 domain + general)·리뷰어(작성 에이전트 기준)에 근거 많은 순 최대 12건 주입.
- **시드 지식** (`assets/seed_kb`, `scripts/seed_knowledge.py`): 사내 공용 *미용기기 vs 의료기기 경계*, 규제 직군 *표피 열안전·전기안전*
  (초안, 팀 검토 필요). rd_rag 서버를 통해 적재, SHA-256 로 중복 적재 방지.

## v0.61 기능 요약 (안정화 · 사용편의)

- **Qdrant 단일 점유**: RAG 정화 도구(`get_rag_category_stats`, `list_rag_documents`, `inspect_document_chunks`, `update_chunk_text`,
  `quarantine_or_delete_document`, `set_document_category`)를 `rd_rag`(8001)로 통합. 최종 포트 8001 rag · 8002 ppt · 8003 research ·
  8004 compute · 8005 blackboard · 8006 artifact_curator · 8007 meeting_milestone · 8008 lab_data.
  `--write-antigravity-config --global` 은 옛 `rd_rag_admin` 항목을 지운다.
- **SQLite** (`core/db_utils.py`): 모든 연결에 `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`,
  쓰기 메서드는 `@retry_locked`(locked 시 3회 지수 백오프), `db_transaction()` 컨텍스트 매니저.
- **PowerPoint COM 전역 락** (`core/ppt_lock.py`): 프로세스 간 파일 락(`data/locks/ppt_com.lock`) + 스레드 락으로 1건씩,
  `CoInitialize`/`CoUninitialize`·`Close`/`Quit` 보장.
- **파일명**: Slack 첨부는 `{uuid8}_{정제된 이름}` 으로 저장, 원본 이름은 `uploaded_files` 테이블. 24h 실행은 `PYTHONUTF8=1`.
- **LLM**: `tenacity` 재시도(3회, 2s→4s→8s+지터) + 호출당 타임아웃 `LLM_TIMEOUT_SECONDS`(기본 180초) 후 다른 제공사 대체.
- **일일 비용 차단기**: 오늘(PC 시각) 누적 비용이 `DAILY_COST_LIMIT_USD`(기본 20) 이상이면 새 실행·다음 DAG 단계를 막고
  팀장 Slack DM(`LEAD_SLACK_USER_IDS` 또는 팀원 표의 lead, 하루 1회).
- **작업 중단 / 이 단계부터 재시도**: `Engine.cancel(project_id)`(run 별 취소 토큰) · `Engine.retry_run(project_id, run_id)`
  (통과한 단계 재사용). Slack 진행 메시지 `[⏹ 작업 중단]`, 실패·중단 결과 `[🔄 이 단계부터 재시도]`,
  API `POST /api/projects/{id}/cancel`, `POST /api/projects/{id}/runs/{run_id}/retry`. 실패 원인은 한 줄 요약(예: "Gemini API 일시 지연").
- **`scripts/doctor.py`**: Python·패키지, .env 키, PowerPoint COM, 포트 8000/8001~8008, SQLite WAL·qdrant 쓰기, 비용 한도·백업 점검.
- **`scripts/backup.py`** + `scripts/register_backup_task.ps1`(`RD-AX-Daily-Backup`, 매일 03:00): `VACUUM INTO` 스냅샷 +
  qdrant_local(+내부 SQLite 안전 복사) + workspace + 권한표 → `BACKUP_DIR/rd-ax_YYYY-MM-DD/`, 14일 보관.
- **대시보드**: WebSocket 상태 배지, 이 PC 접속 시에만 보이는 개발용 팀장/팀원 뷰 전환, 빈 화면 안내 카드, 흐름도의 중단·재시도 버튼.

## v0.5 기능 요약

- **127.0.0.1 고정**: 지휘통제실(8000)과 MCP 서버(8001~8005)는 이 PC 안에서만 열림. `DASHBOARD_HOST=0.0.0.0` 같은 값은
  경고 후 무시(정말 필요하면 `ALLOW_EXTERNAL_BIND=1`). 외부 접속은 Cloudflare Named Tunnel(→ `127.0.0.1:8000`)로만.
- **Cloudflare Access 검증** (`core/security.py`, `REQUIRE_CF_ACCESS=true`): 터널로 들어온 HTTP·WebSocket 요청은
  `Cf-Access-Authenticated-User-Email` 이 있어야 통과(없으면 403). 이 PC 에서 직접 여는 `http://localhost:8000` 은 그대로 허용.
  `CF_ACCESS_TEAM_DOMAIN` + `CF_ACCESS_AUD` 를 넣으면 `Cf-Access-Jwt-Assertion` 서명까지 검증.
- **감사 로그**: 대시보드에서 승인/수정 요청/헌장 수정 시 Slack 에 `🖥️ {email}님이 지휘통제실에서 승인했습니다` 형태로 남고,
  지휘통제실 진행 로그에도 누가 무엇을 했는지 표시. 헤더에 로그인 이메일 표시.
- **요청 제한**: 지시·재실행·승인·수정 요청 POST 는 사용자(이메일, 없으면 IP)별 분당 10회(`RATE_LIMIT_PER_MIN`). 넘으면 429.
- **`GET /health`**: `{"status":"ok","uptime_sec":…,"slack_connected":…,"mcp_ports":[8001…8005],"mcp_ports_up":[…]}` (로그인 없이 열림).
- **대시보드 WebSocket**: 접속 주소에 따라 `ws://`/`wss://` 자동, 끊기면 3초부터 지수 백오프(최대 30초)로 재연결, 탭 복귀·네트워크 복구 시 즉시 재연결.
  Access 세션이 만료되면 "새로고침" 안내.
- **24시간 supervisor** (`scripts/supervisor.py`): 게이트웨이 → 3초(포트 준비까지) → 본체 순으로 켜고 10초마다 생존·헬스 점검.
  죽거나 헬스체크 3회 연속 실패하면 프로세스 트리 정리 후 5초 뒤 재시작(바로 죽기를 반복하면 최대 5분까지 대기 증가).
  supervisor 아래에서는 본체가 `MCP_TRANSPORT=http` 로 고정되어 Qdrant 잠금 충돌이 생기지 않음.
  PowerPoint COM 렌더링이 5분 넘게 멈추면 우리가 띄운 `POWERPNT.EXE` 만 정리(사용자가 연 PowerPoint 는 건드리지 않음),
  `응답 없음` 이 5분 이상 계속되는 POWERPNT.EXE 도 정리. 로그: `logs/supervisor.log`(10MB × 5 회전), `logs/core_engine.log`, `logs/mcp_gateway.log`.
- **작업 스케줄러** (`scripts/register_task_scheduler.ps1`): `RD-AX-Core-24H` — 로그온 시 실행, 실행 시간 제한 없음(PT0S),
  실패 시 1분 간격 3회 재시작, 배터리 조건 해제, 사용자 데스크톱 세션에서 실행(PowerPoint COM 정상).

## v0.4 기능 요약

- **실행 텔레메트리**: 노드 상태(`queued → running → reviewing → passed/rejected/escalated`), 토큰, 모델별 단가 기준 비용(USD)을
  `data/blackboard.db` 의 `execution_events` 에 기록. 실행 계획(DAG)은 `pipeline_runs` 에 저장. 모의 LLM 은 0달러로 기록.
- **웹 지휘통제실** (`http://localhost:8000`, 4개 탭)
  1. 전 과제 관제판: KPI 카드, 과제별 신호등(정상/리뷰 수정 중/팀장 판단 대기), 대시보드에서 직접 지시, 실시간 진행 로그
  2. 실시간 에이전트 흐름도: React Flow DAG (Router → Squad → Reviewer → Human Gate), WebSocket 으로 노드 펄스·색 변화,
     노드별 SummaryCard·리뷰 반려 사유·이 에이전트 재실행
  3. 스펙·산출물 스튜디오: PoC 헌장 수정(Slack 알림), 헌장 목표 vs 에이전트 추정치 비교(OK/WARNING/CONFLICT),
     Vision QA 슬라이드 PNG 뷰어 + 발표 노트, 산출물 마크다운 원문, `승인 및 Slack 전송`, PPTX/WBS XLSX 다운로드
  4. AX 두뇌 & 비용: 경험 규칙 승격함(승인 시 에이전트·리뷰어 시스템 프롬프트에 자동 주입), 3-Tier RAG 문서 목록/삭제, 일별·모델별·과제별 비용 차트
- **Slack 양방향**: 대시보드에서 승인하면 Slack 의 승인 버튼이 사라지고 스레드에 `🖥️ 팀장님이 지휘통제실에서 승인했습니다` 와
  이후 진행/결과가 올라감. Slack 에서 승인해도 대시보드에 실시간 반영.
- **HTTP MCP 게이트웨이**: 기존 MCP 서버 4종 + blackboard 를 `--http` 로 상주 실행. 모든 요청에 `X-Lead-Token` 필요(틀리면 401).
  `MCP_TRANSPORT=auto`(기본) 면 본체가 켜져 있는 HTTP 서버를 자동으로 쓰므로 Antigravity 와 Qdrant 를 동시에 써도 잠금 충돌이 없음.
- 대시보드 소스를 고쳤을 때만 Node.js 20+ 로 `cd dashboard && npm install && npm run build`. 평소에는 포함된 `dashboard/dist` 를 그대로 씀.

## v0.3 기능 요약

- **외부 리서치:** researcher 는 실행 전에 웹(Tavily)·PubMed·특허(Google Patents/Justia)를, strategist 는 웹 시장 검색을 자동으로 하고
  결과를 URL·PMID·특허번호와 함께 참고합니다. `TAVILY_API_KEY` 가 없으면 PubMed 만 씁니다(무료). 끄려면 `WEB_RESEARCH=0`.
- **계산 검증:** strategist, hw_eng, me_eng 가 BOM 합계·배터리 시간·예산 등을 계산식으로 남기면 Python 으로 다시 계산해
  보고서 끝에 `## 계산 검증 (Python)` 표를 붙이고, `est_proto_cost_krw` 는 검산값으로 바꿔 예산 검사에 씁니다.
- **Stage 2:** PPT 가 업로드되면 `🚀 경영진 승인 완료 → Stage 2 상세 개발계획(WBS) 수립` / `🔄 스펙/조건 변경 영향도 분석` 버튼이 붙습니다.
  Stage 2 는 입력창(모달)에 경영진 피드백을 받아 PoC 헌장(예산·주차)을 갱신하고, HW/ME/FW 상세 설계 → PMO WBS 를 만든 뒤
  설계서 `.md` 와 간트차트 `.xlsx`(WBS_간트차트 + 예산_및_KPI요약 시트)를 스레드에 올립니다. CLI 는 `/stage2 피드백`, `/tradeoff 변경내용`.
- **사내 KB 적재:** `workspace\_company_kb\` (공용) 와 `workspace\_domain_kb\{hw,fw,me,regulatory}\` (직군별) 에 PDF/PPTX/MD/TXT 를 넣고
  `python scripts/ingest_company_kb.py` 를 실행하면 모든 프로젝트에서 검색됩니다. 이미 넣은 파일은 `data\ingest_manifest.json` 의 해시로 건너뜁니다.
- **크레딧 부족 대응:** OpenAI 크레딧 부족(429 insufficient_quota)이나 키 오류(401/403)는 재시도 없이 바로 Claude/Gemini 로 대체하고,
  그 제공사를 30분간 건너뜁니다(`LLM_SKIP_FAILED_PROVIDER_MINUTES`). GPT 담당 역할(strategist, me_eng, 교차 리뷰)도 그대로 진행됩니다.

## v0.2 기능 요약

- **문서 학습:** Slack 에 PDF/PPTX 를 올리고 봇을 멘션하면 `workspace/{채널}/inputs/` 에 받은 뒤 프로젝트 지식창고에 자동 등록합니다.
  CLI 에서는 `/ingest "C:\경로\논문.pdf"` 또는 `python run.py --ingest 논문.pdf`. 회사 공용 자료는 `/ingest 경로 company hw` 처럼 tier/domain 을 지정합니다.
- **지식 주입:** researcher, strategist, hw_eng, fw_eng, me_eng 는 실행 전에 지식창고 상위 5개 청크를 자동으로 참고합니다. 다른 프로젝트 문서는 검색되지 않습니다.
- **PPT 생성:** PoC 제안 승인 버튼(`✅ 승인 및 PPT 생성`)을 누르면 ppt_builder 가 SlideDeckSpec 을 만들고, PPT MCP 가 `.pptx` 를 만든 뒤 Slack 스레드에 업로드합니다.
- **Visual QA:** Windows 에서는 PowerPoint 로 슬라이드를 PNG 로 내보내 Vision 모델이 넘침/겹침/여백을 검사하고 최대 2회 자동 수정합니다.
  PowerPoint 가 없으면 LibreOffice, 둘 다 없으면 글자 수 기반 넘침 추정만 합니다.
- **템플릿 교체:** 회사 템플릿을 `assets/master_template.pptx` 로 덮어쓰거나 `.env` 의 `PPT_TEMPLATE` 에 경로를 지정합니다. 슬롯 위치는 `mcp_servers/ppt_render.py` 의 `LAYOUTS`.
- **주의:** 지식창고(Qdrant Local)는 한 번에 한 프로그램만 열 수 있습니다. Slack 봇이 켜져 있을 때 다른 창에서 CLI 로 문서를 등록하면 오류가 납니다.

## 모델 기본값 (환경변수로 변경 가능)

| 제공사 | 기본값 | 환경변수 | 명세서 v0.1 값 |
| --- | --- | --- | --- |
| Claude | `claude-sonnet-5-5` | `CLAUDE_MODEL` | claude-sonnet-4-20250514 |
| Gemini | `gemini-3.1-pro-preview` | `GEMINI_MODEL` | gemini-2.5-pro |
| OpenAI | `gpt-5.5` | `OPENAI_MODEL` | gpt-4o |
| Vision (문서 파싱·슬라이드 검수) | `gemini-3.8-flash` | `VISION_MODEL` | gemini-2.5-flash (v0.2) |
| 임베딩 | `gemini-embedding-001` (768차원) | `EMBEDDING_MODEL`, `EMBEDDING_DIM` | gemini-embedding-001 (v0.2) |

- Gemini 기본값은 preview 모델입니다. 안정판이 필요하면 `GEMINI_MODEL` 로 바꾸세요.
- 리뷰어만 다른 모델을 쓰려면 `REVIEWER_CLAUDE_MODEL`, `REVIEWER_OPENAI_MODEL` 을 지정합니다.
- 최신 Claude/GPT 추론 모델은 temperature 를 받지 않아 Gemini 에만 전달합니다. Claude 는 `CLAUDE_EFFORT`(기본 medium)로 깊이를 조절합니다.
- Claude 가 안전 사유로 거절하면 서버측 대체 모델로 재시도합니다(`CLAUDE_FALLBACKS=default`, 끄려면 `off`).
- 키가 없는 제공사의 에이전트는 Claude → OpenAI → Gemini 순으로 자동 대체됩니다. 키 하나만 있어도 동작합니다.
- **과부하 대응:** 503 과부하·429 한도 초과·타임아웃 같은 일시 장애는 `LLM_MAX_RETRIES`(기본 3)회 재시도(2초부터 2배씩 대기)합니다.
  그래도 실패하면 키가 있는 다른 제공사(Claude → OpenAI → Gemini 순)로 같은 요청을 자동 대체합니다(`LLM_FALLBACK=0` 으로 끔).
  대체되면 진행 메시지에 `🔁 ... 로 대체 실행` 이 표시되고, 산출물에는 실제 작성 모델이 기록되어 교차 리뷰도 그 기준으로 고릅니다.
  크레딧 부족·키 오류는 재시도 없이 바로 대체합니다(v0.3). 잘못된 요청(400) 같은 오류는 대체하지 않고 그대로 알립니다. 임베딩은 재시도만 합니다.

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
