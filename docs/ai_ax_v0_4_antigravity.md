# 뷰티디바이스 선행연구팀 AI/AX 시스템 — v0.4 구현 명세서 (Web Command Center & Lead-Only Antigravity 연동)

> **대상 도구:** Claude Code (v0.1 ~ v0.3이 구축된 `rd-ax-core/` 프로젝트 루트에 두고 이어서 구현 지시)
> **선행 조건:** `v0.1(Core + Slack)`, `v0.2(RAG + PPT MCP)`, `v0.3(Research/Compute MCP + Stage 2)` 구현 완료
> **개발 환경:** Windows 10/11, Python 3.11+, Node.js 20+ (React 빌드용, Docker 불필요)
> **핵심 목표:**
>
> 1. `rd-ax-core`에 **실행 이벤트 버스(Event Bus) + FastAPI Control Plane(REST/WebSocket)**을 추가하여 Slack과 실시간 양방향 동기화
> 2. **React + Vite + Tailwind + React Flow** 기반의 **웹 지휘통제실(Command Center)** 4대 화면 구축 및 `http://localhost:8000` 단일 포트 서빙
> 3. 공용 MCP 서버를 **로컬 Streamable HTTP 단일 상주 방식(`127.0.0.1`) + `X-Lead-Token` 인증**으로 전환하여 **팀장님 전용 Antigravity App**과 파일 잠금(File Lock) 없이 안전하게 동시 연동

---

## 1. v0.4 3-Cockpit 통합 아키텍처

```text
  [1. 현장 작전실: Slack]        [2. 지휘통제실: Web UI]          [3. 팀장 개인 실험실]
  • 과제 지시 / 파일 첨부         • http://localhost:8000          Antigravity App (Lead Only)
  • 스레드 논의 / 팀원 협업       • React + React Flow + Recharts  • 브라우저 탐색 / 정기 자동화
         │ (Socket Mode)                 │ (REST + WebSocket)             │ (HTTP + X-Lead-Token)
         └───────────────┬───────────────┘                                │
                         ▼                                                ▼
  ┌────────────────────────────────────────────────────────────────────────────────┐
  │ [rd-ax-core 단일 Python 프로세스 (`run.py --mode all`)]                         │
  │  • FastAPI Server (REST API + WebSocket + `dashboard/dist` 정적 서빙)          │
  │  • Slack Bolt AsyncSocketModeHandler (동일 asyncio 이벤트 루프에서 동시 실행)   │
  │  • Event Bus & Telemetry (SQLite `execution_events` + `learned_rules` 기록)    │
  └──────────────────────┬─────────────────────────────────────────────────────────┘
                         ▼ (동시 HTTP 접속 — File Lock 방지)
  ┌────────────────────────────────────────────────────────────────────────────────┐
  │ [로컬 HTTP MCP 게이트웨이 (`scripts/start_mcp_servers.py`)]                     │
  │  • 8001: rag_mcp | 8002: ppt_mcp | 8003: research_mcp                          │
  │  • 8004: compute_mcp | 8005: blackboard_mcp (신규: 과제 상태/지식 승격)         │
  └──────────────────────┬─────────────────────────────────────────────────────────┘
                         ▼
  [단일 저장소 (SSOT)]  SQLite (`data/blackboard.db`) | Qdrant Local | `workspace/`
```

---

## 2. 추가 디렉터리 및 파일 구조

기존 `rd-ax-core/` 프로젝트에 아래 파일과 폴더를 추가합니다.

```text
rd-ax-core/
├── core/
│   ├── event_bus.py             # In-Memory Async Event Bus (WebSocket 실시간 브로드캐스트)
│   ├── telemetry.py             # SQLite `execution_events` & `learned_rules` 기록/조회
│   └── api_server.py            # FastAPI Control Plane (REST API + WS + React 정적 서빙)
├── mcp_servers/
│   └── blackboard_server.py     # 팀장 Antigravity용 과제 현황 조회 및 지식/규칙 승격 MCP
├── scripts/
│   └── start_mcp_servers.py     # 5개 HTTP MCP 서버 일괄 실행기 (127.0.0.1:8001~8005)
└── dashboard/                   # React + Vite + Tailwind + React Flow 프론트엔드
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.js
    └── src/
        ├── App.tsx              # 4대 탭 네비게이션 및 전역 WebSocket 상태 관리
        ├── api/client.ts        # REST & WebSocket 클라이언트
        └── pages/
            ├── MissionOverview.tsx   # 탭 1: 전 과제 관제판 (신호등/진행률/대기 승인)
            ├── LivePipeline.tsx      # 탭 2: React Flow 실시간 에이전트 DAG & 리뷰 로그
            ├── ArtifactStudio.tsx    # 탭 3: Spec Diff 표 + PPT PNG 뷰어 + 승인 버튼
            └── BrainAndCost.tsx      # 탭 4: 3-Tier RAG 관리 + 경험규칙 승격 + 비용 차트
```

---

## 3. 추가 의존성 및 환경변수

### 3.1 Python (`pyproject.toml` / `requirements.txt` 추가)
```text
fastapi>=0.115.0
uvicorn[standard]>=0.32.0
websockets>=13.0
```

### 3.2 Frontend (`dashboard/package.json` 핵심 패키지)
```text
react, react-dom, typescript, vite, tailwindcss
@xyflow/react       # React Flow (실시간 에이전트 파이프라인 DAG 시각화)
recharts            # 토큰/비용 및 KPI 차트
lucide-react        # 아이콘
react-markdown      # 마크다운 산출물 렌더링
```

### 3.3 `.env` 추가 항목
```env
LEAD_MCP_TOKEN=rd-ax-lead-secret-change-me   # 팀장 Antigravity 전용 인증 헤더 토큰
DASHBOARD_PORT=8000
MCP_HOST=127.0.0.1
```

---

## 4. 백엔드 고도화 명세 (`core/`)

### 4.1 실행 텔레메트리 및 학습 규칙 DB (`core/telemetry.py`)
기존 `data/blackboard.db`에 2개 테이블을 추가합니다.
1. **`execution_events` 테이블:**
   * 컬럼: `id`, `run_id`, `project_id`, `agent_id`, `status` (`queued|running|reviewing|rejected|passed|escalated`), `input_tokens`, `output_tokens`, `cost_usd`, `message`, `created_at`
   * `core/llm_clients.py`의 토큰 사용량 반환값을 받아 모델별 단가표 기준으로 `cost_usd` 자동 계산.
2. **`learned_rules` 테이블 (팀 AX 자가 진화용):**
   * 컬럼: `rule_id`, `domain` (`general|hw|fw|me|regulatory`), `rule_text`, `source_project_id`, `status` (`pending|approved|archived`), `created_at`
   * 팀장님이 대시보드에서 `approved` 처리한 규칙은 `agents/registry.py` 및 `core/reviewer.py` 실행 시 시스템 프롬프트에 자동 주입.

### 4.2 실시간 이벤트 버스 (`core/event_bus.py`)
* `EventBus` 싱글톤 클래스:
  * `async publish(event: dict)`: SQLite `execution_events`에 저장 후 연결된 모든 WebSocket 클라이언트(`/ws/events`)에 JSON 브로드캐스트.
  * `core/engine.py`의 각 노드 시작/완료/리뷰 반려/승인 대기 시점에 `event_bus.publish(...)` 호출 추가.

### 4.3 FastAPI Control Plane (`core/api_server.py`)
* **주요 REST API 엔드포인트:**
  * `GET /api/projects`: 전체 선행과제 목록, 현재 단계, 신호등 상태(`ok|review_rejected|gate_waiting`), 최신 요약 반환.
  * `GET /api/projects/{project_id}/pipeline`: 현재 실행 중인 `TaskPlan` DAG 노드·엣지 구조 및 최근 `execution_events` 타임라인 반환.
  * `GET /api/projects/{project_id}/spec-diff`: `PoCCharter` 목표치 vs 각 에이전트 `SummaryCard.key_metrics` 비교 결과(`OK|WARNING|CONFLICT`) 반환.
  * `GET /api/projects/{project_id}/artifacts`: 산출물 목록, 마크다운 원문, **PPT 슬라이드 PNG 이미지 URL 목록**(`/static/workspace/{project_id}/...`) 반환.
  * `POST /api/projects/{project_id}/gate/approve`: 대시보드에서 승인 시 `engine.resume_after_gate()` 실행 및 **해당 Slack 채널 스레드에 `"🖥️ 팀장님이 지휘통제실에서 승인했습니다"` 자동 알림 전송**.
  * `PUT /api/projects/{project_id}/charter`: 대시보드에서 `PoCCharter` 직접 수정 및 Slack 알림.
  * `GET /api/rag/documents` & `DELETE /api/rag/documents/{source_file}`: 3-Tier RAG 적재 문서 조회/삭제.
  * `GET /api/rules` & `POST /api/rules/{rule_id}/approve`: `learned_rules` 승격 관리.
  * `GET /api/telemetry/costs`: 일별·모델별·과제별 토큰 및 비용 집계.
* **WebSocket:** `WS /ws/events` (실시간 에이전트 상태 스트리밍).
* **정적 파일 서빙:** `dashboard/dist` 빌드 결과물을 `/` 경로에 마운트하고, `workspace/` 이미지(PPT PNG)를 `/static/workspace`로 안전하게 서빙.
* **단일 프로세스 통합 (`run.py`):** `--mode all` 실행 시 `uvicorn.Server`와 `AsyncSocketModeHandler`를 `asyncio.gather`로 동시 실행.

---

## 5. 공용 HTTP MCP 게이트웨이 & 팀장 전용 Antigravity 연동

### 5.1 File Lock 방지용 HTTP MCP 전환
* 기존 `rag_server.py`, `ppt_builder_server.py`, `web_search_server.py`, `compute_excel_server.py`를 FastMCP의 **Streamable HTTP 모드**(`mcp.run(transport="streamable-http", host="127.0.0.1", port=...)`)로 실행할 수 있도록 수정.
* 모든 HTTP MCP 서버에 `X-Lead-Token` 헤더 검증 미들웨어 적용 (`rd-ax-core` 내부 호출 및 팀장님 Antigravity App에서만 접근 허용).
* `scripts/start_mcp_servers.py` 실행 시 5개 서버(8001~8005)를 한 번에 백그라운드 기동.

### 5.2 신규 `mcp_servers/blackboard_server.py` (포트 8005)
팀장님이 개인 Antigravity App에서 현재 돌아가는 과제들을 직접 조회하고, 개인 실험 결과를 공용 지식으로 승격할 수 있게 하는 MCP 도구:
* `list_active_projects() -> list[dict]`: 현재 진행 중인 모든 선행과제 현황 및 이슈 요약.
* `get_project_escalations(project_id: str) -> list[dict]`: 리뷰어에서 반려되거나 에스컬레이션된 기술 트레이드오프 목록 조회.
* `propose_learned_rule(domain: str, rule_text: str, source_project_id: str) -> dict`: 개인 실험에서 얻은 교훈을 `learned_rules` 승격 대기함에 등록.

### 5.3 팀장 전용 Antigravity App 설정 (`.agents/mcp_config.json` 템플릿)
```json
{
  "mcpServers": {
    "rd_rag": {
      "url": "http://127.0.0.1:8001/mcp",
      "headers": { "X-Lead-Token": "rd-ax-lead-secret-change-me" }
    },
    "rd_ppt": {
      "url": "http://127.0.0.1:8002/mcp",
      "headers": { "X-Lead-Token": "rd-ax-lead-secret-change-me" }
    },
    "rd_research": {
      "url": "http://127.0.0.1:8003/mcp",
      "headers": { "X-Lead-Token": "rd-ax-lead-secret-change-me" }
    },
    "rd_compute": {
      "url": "http://127.0.0.1:8004/mcp",
      "headers": { "X-Lead-Token": "rd-ax-lead-secret-change-me" }
    },
    "rd_blackboard": {
      "url": "http://127.0.0.1:8005/mcp",
      "headers": { "X-Lead-Token": "rd-ax-lead-secret-change-me" }
    }
  }
}
```

---

## 6. React 지휘통제실 4대 화면 상세 명세 (`dashboard/src/pages/`)

다크/슬레이트 기반의 모던 엔지니어링 관제실 테마(Tailwind CSS)로 구현합니다.

1. **탭 1: 전 과제 관제판 (`MissionOverview.tsx`)**
   * 상단 KPI 요약 카드: 진행 중 과제 수, 승인 대기(Human Gate) 수, 오늘 누적 API 비용($).
   * 과제 카드 그리드: 프로젝트명, 현재 Phase(`발의/PPT/상세설계`), **신호등 배지**(초록: 정상, 주황: 리뷰 수정 중, 빨강: 팀장 승인/판단 대기), 클릭 시 탭 2로 이동.
2. **탭 2: 실시간 에이전트 흐름도 (`LivePipeline.tsx`)**
   * **React Flow** 캔버스: `Router → Squad A/B/C → Reviewer → Human Gate` 노드 배치.
   * WebSocket 이벤트 수신 시 현재 실행 중인 노드에 펄스(Pulse) 애니메이션, 완료 노드는 초록, 반려 노드는 주황/빨강으로 실시간 하이라이트.
   * 우측 사이드 패널: 선택된 노드의 입출력 `SummaryCard`, 리뷰어 반려 사유(`ReviewIssue`), `[🔄 이 에이전트 재실행]` 버튼.
3. **탭 3: 스펙·산출물 스튜디오 (`ArtifactStudio.tsx`)**
   * **Spec Diff 매트릭스:** `PoCCharter`(목표 예산·주차·KPI)와 에이전트 추정치를 나란히 비교하고 초과/충돌 항목에 빨간색 `CONFLICT` 배지 표시.
   * **PPT 슬라이드 뷰어:** v0.2 Vision QA에서 생성된 슬라이드 PNG를 갤러리/캐러셀 형태로 즉시 미리보기 + 발표 노트(Q&A) 표시.
   * 하단 액션 바: `[✅ 승인 및 Slack 전송]`, `[📥 PPTX 다운로드]`, `[📥 WBS XLSX 다운로드]`.
4. **탭 4: AX 두뇌 & 비용 관제 (`BrainAndCost.tsx`)**
   * **경험 규칙(`learned_rules`) 승격함:** 대기 중인 규칙 목록 + `[✅ 팀 영구 규칙으로 승격]` / `[❌ 거절]` 버튼.
   * **3-Tier RAG 문서 테이블:** Tier별(Company/Project/Domain) 인덱싱된 PDF/PPT 목록 및 삭제 기능.
   * **비용 차트 (Recharts):** Claude / Gemini / OpenAI 모델별·일별 토큰 및 달러 비용 막대/꺾은선 그래프.

---

## 7. Claude Code 구현 지시 체크리스트

Claude Code에게 본 문서를 읽힌 뒤 아래 순서대로 구현 및 검증을 진행하도록 지시하세요.

* [ ] **Step 1:** `core/telemetry.py` (SQLite 테이블 2종 추가) 및 `core/event_bus.py` 구현 후 `core/engine.py`, `core/llm_clients.py`에 이벤트 발행 연동
* [ ] **Step 2:** 기존 MCP 서버 4종을 Streamable HTTP + `X-Lead-Token` 인증 지원으로 업데이트하고 `mcp_servers/blackboard_server.py` 및 `scripts/start_mcp_servers.py` 구현
* [ ] **Step 3:** `core/api_server.py` (FastAPI REST + WebSocket + Slack 양방향 알림 연동) 및 `run.py --mode all` 통합 실행기 구현
* [ ] **Step 4:** `dashboard/` React(Vite + Tailwind + React Flow + Recharts) 프로젝트 초기화 및 4대 화면(`MissionOverview`, `LivePipeline`, `ArtifactStudio`, `BrainAndCost`) 구현 후 `npm run build`
* [ ] **Step 5:** `scripts/start_mcp_servers.py`와 `python run.py --mode all` 실행 → `http://localhost:8000` 접속해 Slack 명령어 입력 시 React Flow 노드가 실시간으로 움직이고 대시보드 승인이 Slack으로 회신되는지 E2E 검증
* [ ] **Step 6:** 팀장님 PC의 Antigravity App에 `.agents/mcp_config.json` 등록 후 `rd_rag` 및 `rd_blackboard` 도구 호출 동작 확인