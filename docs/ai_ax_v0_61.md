# 뷰티디바이스 선행연구팀 AI/AX 시스템 — v0.61 안정화 및 사용편의성 명세서

> **대상 도구:** Claude Code (`v0.1` \~ `v0.6` 전체 구현 시 반드시 함께 적용하는 안정화·품질 보증 레이어)
> **목적:** 신규 기능 확장을 멈추고, `v0.1 ~ v0.6` 전체 통합 시 Windows 24시간 운영 환경에서 실제로 발생하는 **동시성 충돌·프로세스 멈춤·비용 폭주·한글 인코딩 에러**를 원천 차단하고, 팀장님과 팀원이 쾌적하게 쓸 수 있는 **사용 편의성(UX)**을 완성한다.

---

## 1. v0.1 ~ v0.6 전체 기능 통합 요약 (현재 기준선)

| 버전 | 핵심 역할 | 주요 구성 요소 |
| :--- | :--- | :--- |
| **v0.1** | Core 엔진 & Slack 뼈대 | Pydantic 5대 규격, SQLite Blackboard, 3-Tier 라우터, 2단계 교차 리뷰어, 프로토타입 중심 8개 에이전트, Slack Socket Mode |
| **v0.2** | 지식(RAG) & 문서(PPT) | Qdrant Local + Gemini 멀티모달 PDF/PPT RAG, 템플릿 기반 `.pptx` + Matplotlib 차트 + PowerPoint COM Vision QA |
| **v0.3** | 실전 도구 & Stage 2 | Tavily/PubMed 리서치, Python 계산기 & WBS `.xlsx` 간트차트, 사내 RAG 일괄 적재, Stage 2(`pb_proto_plan`) 연동 |
| **v0.4** | 지휘통제실 & Antigravity | Event Bus + FastAPI(REST/WS) + React(React Flow) 대시보드, 로컬 HTTP MCP 전환 + 팀장 전용 Antigravity 연동 |
| **v0.5** | 외부 배포 & 24시간 구동 | Cloudflare Named Tunnel + Access(이메일 OTP), WSS 동적 전환, `supervisor.py` Watchdog + 작업 스케줄러 |
| **v0.6** | 운영 대시보드 & RBAC | 직관적 흐름 바, Slack 팀원 활동(Team Pulse), 미팅/마일스톤, 세부 산출물 부분 공유, RAG 정화, 동적 RBAC(`permissions.json`) |
| **v0.61** | **안정화 & 사용편의성** | **잠금(Lock) 충돌 제거, API 재시도/비용 차단기, 작업 중단/재시도 UX, 자가 진단(`doctor.py`), 자동 백업** |

---

## 2. 치명적 에러 사전 차단 (5대 기술 안정화 명세)

`v0.1 ~ v0.6`을 그대로 합치면 Windows 로컬 환경에서 반드시 터지는 5가지 구조적 에러를 아래와 같이 해결합니다.

### 2.1 [치명적] Qdrant Local 파일 잠금(File Lock) 충돌 제거
* **발생 원인:** v0.2의 `rag_server.py`(포트 8001)와 v0.6의 `rag_admin_server.py`(포트 8007)가 서로 다른 프로세스에서 동시에 `data/qdrant_local/` 폴더를 열면 Qdrant Local 특성상 즉시 `Storage folder is already accessed` 에러로 종료됩니다.
* **해결책:**
  * `rag_admin_server.py`를 별도 프로세스로 띄우지 않고, **`rag_server.py`(포트 8001) 내부에 RAG 정화 도구(`get_rag_category_stats`, `inspect_document_chunks`, `update_chunk_text`, `quarantine_or_delete_document`)를 통합**합니다.
  * `data/qdrant_local/`은 오직 `rag_server.py` 단일 프로세스만 점유하므로 파일 잠금 에러가 0%가 됩니다.

### 2.2 [치명적] SQLite 동시 쓰기(`database is locked`) 방지
* **발생 원인:** FastAPI, Slack Bot, 여러 HTTP MCP 서버가 동시에 `data/blackboard.db`에 쓰기(활동 로그, 이벤트, 산출물)를 시도하면 SQLite 기본 잠금 모드로 인해 에러가 발생합니다.
* **해결책 (`core/db_utils.py` 공용 커넥션 헬퍼 도입):**
  * 모든 SQLite 연결 생성 시 아래 PRAGMA를 강제 적용합니다.
    ```python
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    ```
  * 쓰기 작업은 컨텍스트 매니저(`with db_transaction():`)로 감싸고 `OperationalError("locked")` 발생 시 최대 3회 지수 백오프 재시도합니다.

### 2.3 [치명적] MS PowerPoint COM(`pywin32`) 동시 실행 충돌 방지
* **발생 원인:** 2개 프로젝트에서 동시에 PPT Vision QA 또는 `.pptx` RAG 파싱을 요청하면 Windows `POWERPNT.EXE` COM 객체가 충돌하거나 백그라운드에 좀비 프로세스로 멈춥니다.
* **해결책 (`core/ppt_lock.py`):**
  * PowerPoint COM을 사용하는 모든 구간에 **전역 파일 락(또는 `asyncio.Lock` + `fcntl/msvcrt` 락)**을 걸어 한 번에 1건씩 순차 처리(Queue)합니다.
  * 스레드 진입 시 반드시 `pythoncom.CoInitialize()`, `finally:` 블록에서 프레젠테이션 `Close()`, `Quit()`, `pythoncom.CoUninitialize()`를 보장합니다.

### 2.4 [중요] Windows 한글 파일명 · 인코딩(`cp949`) 깨짐 방지
* **발생 원인:** Slack에서 한글·특수문자·공백이 섞인 PDF/PPT를 올리거나 Windows 기본 콘솔 인코딩(`cp949`)으로 로그/파일을 읽고 쓸 때 `UnicodeDecodeError` 또는 경로 오류가 발생합니다.
* **해결책:**
  * `start_rd_ax_24h.bat` 및 `supervisor.py` 실행 환경변수에 `PYTHONUTF8=1`을 강제 설정합니다.
  * 모든 파일 입출력에 `encoding="utf-8"`을 명시합니다.
  * Slack 첨부파일 저장 시 원본 파일명은 DB 메타데이터에만 보관하고, 실제 디스크 저장 경로는 `{uuid8}_{safe_filename}` 형태로 특수문자를 정제(Sanitize)합니다.

### 2.5 [중요] LLM API 타임아웃 · 429 에러 · 비용 폭주 차단
* **발생 원인:** Claude/Gemini/GPT API의 일시적 429(Rate Limit)나 네트워크 지연으로 전체 DAG 파이프라인이 중간에 끊기거나, 잘못된 루프로 API 비용이 급증할 수 있습니다.
* **해결책:**
  * `core/llm_clients.py`에 `tenacity` 기반 자동 재시도(최대 3회, 2s→4s→8s 대기) 및 호출당 타임아웃(기본 90초)을 적용합니다.
  * **일일 비용 차단기(Circuit Breaker):** `.env`에 `DAILY_COST_LIMIT_USD=20.0` 설정. `telemetry.py`의 당일 누적 비용이 한도를 초과하면 신규 에이전트 실행을 자동 차단하고, 팀장님 Slack DM으로 경고 알림을 발송합니다.

---

## 3. 사용 편의성(UX) & 운영 편의 기능 4종

실무에서 팀장님과 팀원이 매일 쓰면서 "답답하지 않고 믿고 쓸 수 있게" 만드는 편의 기능입니다.

### 3.1 작업 중단(`[⏹ 중단]`) 및 부분 재시도(`[🔄 재시도]`) UX
* **문제:** 에이전트 파이프라인이 의도와 다른 방향으로 돌고 있을 때 멈출 방법이 없거나, 중간에 1개 에이전트가 에러 나면 처음부터 다시 돌려야 합니다.
* **개선:**
  * `core/engine.py`에 `run_id`별 `asyncio.Event` 취소 토큰(`cancel_flags`)을 관리합니다.
  * Slack 진행 메시지 및 대시보드 `LivePipeline` 화면에 **`[⏹ 작업 중단]`** 버튼을 추가해 클릭 시 현재 실행 중인 DAG를 즉시 안전 종료합니다.
  * 특정 에이전트 실패 시 침묵하지 않고, Slack 스레드와 대시보드에 **친절한 원인 요약**(예: *"Gemini API 일시 지연으로 리서치 단계 실패"*)과 함께 **`[🔄 이 단계부터 재시도]`** 버튼을 띄웁니다.

### 3.2 원클릭 환경 자가 진단기 (`scripts/doctor.py`)
* **목적:** 처음 세팅하거나 PC 재부팅 후 뭔가 안 될 때 5초 만에 원인을 찾아주는 진단 스크립트.
* **점검 항목:**
  1. Python 3.11+ 및 필수 패키지 설치 여부
  2. `.env` 필수 키 존재 여부 (Anthropic, Gemini, OpenAI, Slack Bot/App Token, Lead Token)
  3. MS PowerPoint COM(`pywin32`) 정상 기동 및 종료 테스트
  4. 포트 충돌 점검 (`8000` FastAPI, `8001~8008` HTTP MCP)
  5. SQLite WAL 모드 및 `data/qdrant_local/` 쓰기 권한 점검
* **실행:** `python scripts/doctor.py` → 항목별 `✅ OK` / `❌ FAIL (해결 방법 안내)` 출력.

### 3.3 일일 자동 백업 스크립트 (`scripts/backup.py`)
* **목적:** 단일 Windows PC 장애 시 몇 달 치 R&D 지식(`blackboard.db`, `qdrant_local`, `workspace`, `config/permissions.json`)이 유실되는 사고 방지.
* **동작:**
  * 매일 새벽 3시(Windows 작업 스케줄러 등록) 실행.
  * SQLite는 파일 단순 복사가 아닌 **`VACUUM INTO`** 명령으로 잠금 충돌 없이 안전하게 스냅샷 생성.
  * 지정된 백업 경로(`.env`의 `BACKUP_DIR`, 예: 사내 NAS 또는 OneDrive/Google Drive 동기화 폴더)에 날짜별 폴더로 저장하고 최근 14일 치만 유지(오래된 백업 자동 정리).

### 3.4 대시보드 사용 편의 디테일 (`dashboard/src/`)
* **연결 상태 배지:** 상단 바에 `🟢 실시간 연결됨` / `🟡 재연결 중...` WebSocket 상태 배지 상시 표시.
* **초기 빈 화면(Empty State) 가이드:** 프로젝트나 RAG 문서가 아직 없을 때 빈 표 대신 *"Slack 채널에 `@AI팀장`을 초대해 첫 과제를 시작해 보세요"* 안내 카드 표시.
* **로컬 테스트용 역할 전환기:** `127.0.0.1` 로컬 개발 모드일 때만 상단에 `[개발용: 팀장(lead) / 팀원(member) 뷰 전환]` 드롭다운을 노출해 팀장님이 팀원 화면을 즉시 확인 가능(외부 Cloudflare 접속 시 자동 숨김).

---

## 4. 통합 포트 정리 (v0.61 최종 기준)

`rag_admin`을 `rag_server`로 통합하여 불필요한 프로세스와 Qdrant 잠금 충돌을 제거한 최종 포트 배치입니다. (모두 `127.0.0.1` 내부 전용)

| 포트 | 서비스명 | 역할 |
| :--- | :--- | :--- |
| `8000` | `api_server` (+ Slack Bot) | FastAPI 지휘통제실 + WebSocket + React 정적 서빙 (유일한 Cloudflare Tunnel 연결 대상) |
| `8001` | `rag_server` *(통합)* | 3-Tier 멀티모달 RAG 검색/적재 + **RAG 카테고리 맵·청크 수정·격리·삭제** |
| `8002` | `ppt_builder_server` | 템플릿 기반 `.pptx` 생성 + Matplotlib 차트 + PowerPoint COM Vision QA (전역 락 적용) |
| `8003` | `web_search_server` | Tavily 웹/특허 + PubMed 논문 검색 |
| `8004` | `compute_excel_server` | Python 안전 수치 계산 + WBS `.xlsx` 간트차트 생성 |
| `8005` | `blackboard_server` | 팀장 Antigravity용 과제 현황 조회 및 경험 규칙(`learned_rules`) 제안 |
| `8006` | `artifact_curator_server` | 세부 산출물 분류 및 부분 공유 스냅샷 생성 |
| `8007` | `meeting_milestone_server` | 필요 미팅 자동 감지 및 작은 마일스톤 관리 |
| `8008` | `lab_data_server` | 계측 CSV/사진 → 표준 테스트 리포트 자동 생성 |

---

## 5. Claude Code 구현 지시 체크리스트

Claude Code에게 본 문서를 읽힌 뒤 아래 순서대로 안정화 패치를 적용하도록 지시하세요.

* [ ] **Step 1:** `core/db_utils.py` (SQLite WAL 모드 + 5초 `busy_timeout` + 쓰기 재시도) 작성 및 모든 DB 접근 코드에 적용
* [ ] **Step 2:** `rag_admin` 도구를 `mcp_servers/rag_server.py`(포트 8001)로 통합하여 `qdrant_local` 단일 프로세스 점유 보장 및 `scripts/start_mcp_servers.py` 포트(8001\~8008) 정리
* [ ] **Step 3:** `core/ppt_lock.py` (PowerPoint COM 전역 락 + `CoInitialize`/`CoUninitialize` 보장) 적용 및 `PYTHONUTF8=1`/파일명 정제 유틸 추가
* [ ] **Step 4:** `core/llm_clients.py`에 `tenacity` 재시도·타임아웃 적용, `core/telemetry.py`에 일일 비용 차단기(`DAILY_COST_LIMIT_USD`) 추가
* [ ] **Step 5:** `core/engine.py`, `adapters/slack_app.py`, `dashboard/src/`에 `[⏹ 작업 중단]`, `[🔄 재시도]`, WebSocket 상태 배지, 로컬 역할 전환기 추가
* [ ] **Step 6:** `scripts/doctor.py` (원클릭 환경 자가 진단기) 및 `scripts/backup.py` (SQLite `VACUUM INTO` 자동 백업) 작성 후 `python scripts/doctor.py` 전체 통과 확인