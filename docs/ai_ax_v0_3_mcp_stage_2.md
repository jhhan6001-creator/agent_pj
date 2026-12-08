# 뷰티디바이스 선행연구팀 AI/AX 시스템 — v0.3 구현 명세서 (실전 MCP 도구 확장 & Stage 2 완성)

> **대상 도구:** Claude Code (v0.1, v0.2가 구축된 `rd-ax-core/` 프로젝트 루트에 두고 이어서 구현 지시)
> **선행 조건:** `rd_ax_core_v0.1_spec.md` 및 `rd_ax_v0.2_mcp_rag_ppt_spec.md` 구현 완료
> **개발 환경:** Windows 10/11, Python 3.11+ (Docker 불필요, Slack Socket Mode 유지)
> **핵심 목표:**
>
> 1. 최신 시장·경쟁사·피부과학 논문(PubMed)·특허를 실시간 검색하는 **외부 리서치 MCP 서버** 구축
> 2. 시제품 예산(BOM)·전력/배터리 버짓 계산 및 **프로토타입 WBS 엑셀(`.xlsx`)**을 자동 생성하는 **계산·엑셀 MCP 서버** 구축
> 3. 사내 과거 PPT/PDF 및 직군별 데이터시트(Tier 1/3)를 중복 없이 일괄 학습시키는 **RAG 배치 적재 CLI** 구축
> 4. 경영진 보고(Stage 1) 승인 후 **프로토타입 상세 개발 계획(Stage 2: `pb_proto_plan`)**과 **변경 영향도 분석(`pb_spec_tradeoff`)**의 Slack 상태 전이 완성

---

## 1. v0.3 아키텍처 확장 구조

```text
[Core Engine & Slack Adapter (v0.1 + v0.2)]
   │
   ├── [Researcher / Strategist] ──▶ web_search_server.py (웹/경쟁사 + PubMed 논문 + 특허 검색)
   ├── [HW / ME / Strategist / Reviewer] ──▶ compute_excel_server.py (Python 정밀 계산 / 검산)
   ├── [PMO_WBS 에이전트] ──▶ compute_excel_server.py (프로토타입 WBS .xlsx 간트차트 생성 → Slack 업로드)
   └── [팀장님 로컬 배치] ──▶ scripts/ingest_company_kb.py (Tier 1 사내자산 / Tier 3 직군자료 일괄 인덱싱)
```

---

## 2. 추가 디렉터리 및 파일 구조

기존 `rd-ax-core/` 프로젝트에 아래 파일과 폴더를 추가합니다.

```text
rd-ax-core/
├── mcp_servers/
│   ├── web_search_server.py     # 웹/경쟁사(Tavily) + PubMed 논문 + 특허 검색 MCP 서버
│   └── compute_excel_server.py  # 안전한 Python 수치 계산 + 프로토타입 WBS 엑셀(.xlsx) 생성 MCP 서버
├── scripts/
│   └── ingest_company_kb.py     # Tier 1(사내 공용) & Tier 3(직군별) 문서 일괄 RAG 적재 CLI
├── workspace/
│   ├── _company_kb/             # [Tier 1] 과거 선행연구 PPT/PDF, 사내 규제 가이드 보관 폴더
│   └── _domain_kb/              # [Tier 3] 직군별 레퍼런스 폴더
│       ├── hw/                  # 주요 IC/MCU/RF 드라이버 데이터시트
│       ├── fw/                  # 안전 인터락 표준, BLE/제어 레퍼런스
│       ├── me/                  # 소재 물성, 방열/방수 가이드
│       └── regulatory/          # 식약처/FDA 미용·의료기기 가이드라인
└── data/
    └── ingest_manifest.json     # (자동 생성) 파일 SHA-256 해시 기록 (중복 인덱싱 방지)
```

---

## 3. 추가 의존성 및 환경변수

### 3.1 `pyproject.toml` / `requirements.txt` 추가
```text
tavily-python>=0.5.0        # AI 에이전트 최적화 웹/특허 검색 (무료 티어 지원)
openpyxl>=3.1.5             # 프로토타입 WBS 엑셀(.xlsx) 및 간트 차트 스타일링
```

### 3.2 `.env` 추가 항목
```env
TAVILY_API_KEY=tvly-...     # Tavily API 키 (미설정 시 PubMed 단독 또는 모의 폴백 처리)
```

---

## 4. 모듈 1: 외부 리서치 MCP 서버 (`mcp_servers/web_search_server.py`)

`researcher`(Gemini)와 `strategist`(GPT)가 환각 없이 최신 근거와 출처 URL을 확보하도록 3가지 도구를 제공합니다.

### 노출할 MCP 도구 (FastMCP Tools)
1. `search_web_market(query: str, max_results: int = 5) -> list[dict]`
   * `TavilyClient`를 사용해 최신 뷰티디바이스 시장 동향, 경쟁사 제품 스펙, 리뷰 검색.
   * 반환값: `[ {"title", "url", "content", "score"} ]`
2. `search_pubmed_papers(query: str, max_results: int = 5) -> list[dict]`
   * 미국 국립의학도서관 **PubMed E-utilities 무료 API**(`esearch.fcgi` + `efetch.fcgi` / `esummary.fcgi`)를 `httpx`로 직접 호출 (별도 API 키 불필요).
   * 피부과학 기전(RF, HIFU, LED, EMS, Cryo 등), 임상 유효성, 열 손상 안전성 논문 초록(Abstract)과 PMID/URL 반환.
3. `search_patents(query: str, max_results: int = 5) -> list[dict]`
   * `TavilyClient`에 `include_domains=["patents.google.com", "patents.justia.com"]` 필터를 적용해 선행 특허 제목, 특허번호, 요약, URL 추출.

---

## 5. 모듈 2: 엔지니어링 계산 & WBS 엑셀 MCP 서버 (`mcp_servers/compute_excel_server.py`)

### 5.1 안전한 수치 계산 도구 (환각 방지)
* `run_engineering_calc(expression_or_script: str, variables: dict[str, float]) -> dict`
  * LLM이 암산으로 틀리기 쉬운 **시제품 BOM 합산, 배터리 사용시간(mAh/Wh), 소비전력(W), 방열 면적/무게 합산, 예산 초과율**을 Python으로 정확히 계산.
  * 보안: `os`, `sys`, `subprocess`, `open` 등 위험 모듈을 차단하고 `math`, `statistics`만 허용하는 제한된 네임스페이스에서 실행(타임아웃 3초).

### 5.2 프로토타입 WBS 스키마 (`core/schemas.py` 추가)
```python
class WBSTask(BaseModel):
    task_id: str                                # 예: "T1.1"
    phase: Literal["Benchtop_PoC", "Working_Mockup", "Validation_Demo"]
    discipline: Literal["Planner", "HW", "FW", "ME", "Common"]
    task_name: str
    deliverable: str                            # 산출물 (예: "Eval-Kit 구동 파형 측정 데이터")
    start_week: int                             # 시작 주차 (1부터 시작)
    duration_weeks: int                         # 소요 기간 (주)
    est_cost_krw: int = 0                       # 예상 시제품 제작/부품/외주 비용
    dependency: str = ""                        # 선행 Task ID

class PrototypeWBS(BaseModel):
    project_name: str
    total_weeks: int
    total_budget_krw: int
    tasks: list[WBSTask]
```

### 5.3 프로토타입 WBS 엑셀 생성 도구
* `generate_wbs_excel(wbs_json: str, project_id: str, output_filename: str = "proto_wbs_v1.xlsx") -> dict`
  * `openpyxl`을 사용하여 2개 시트로 구성된 깔끔한 `.xlsx` 파일 생성:
    1. **`WBS_간트차트` 시트:**
       * 컬럼: `ID | 단계(Phase) | 담당직군 | 작업명 | 핵심 산출물 | 예상비용(원) | 선행작업 | W1 | W2 | ... | W{N}`
       * `start_week` ~ `start_week + duration_weeks - 1` 구간 셀에 직군별 지정 파스텔 컬러(HW: 파랑, FW: 초록, ME: 주황, Planner: 보라)를 채워 **시각적 간트 차트** 자동 렌더링.
       * 최하단에 `=SUM(...)` 엑셀 수식으로 총 시제품 예산 자동 합산.
    2. **`예산_및_KPI요약` 시트:**
       * 직군별 예산 합계표 및 `PoCCharter`의 Go/No-Go 정량 KPI 체크리스트 정리.
  * 저장 경로: `workspace/{project_id}/outputs/{output_filename}`

---

## 6. 모듈 3: 사내 공용 RAG 일괄 적재 CLI (`scripts/ingest_company_kb.py`)

팀장님 PC에 모여 있는 과거 선행연구 PPT/PDF와 직군별 데이터시트를 한 번에 Qdrant Local에 적재하는 배치 도구입니다.

### 주요 기능
1. **폴더 자동 스캔 및 메타데이터 매핑:**
   * `workspace/_company_kb/` 내 `.pdf`, `.pptx` → `tier="company", project_id="GLOBAL", domain="general"`
   * `workspace/_domain_kb/{hw|fw|me|regulatory}/` 내 파일 → `tier="domain", project_id="GLOBAL", domain="{폴더명}"`
2. **SHA-256 해시 기반 중복 방지 (`data/ingest_manifest.json`):**
   * 파일 경로와 SHA-256 해시를 기록해 두고, 이미 인덱싱된 동일 파일은 건너뛰어 Gemini 파싱 API 비용 절감.
   * `--force` 옵션 시 전체 재인덱싱, `--dry-run` 옵션 시 대상 파일 목록만 출력.
3. **실행 예시:**
   ```bash
   python scripts/ingest_company_kb.py --dry-run
   python scripts/ingest_company_kb.py
   ```

---

## 7. 모듈 4: Stage 2 (`pb_proto_plan`) & `pb_spec_tradeoff` Slack 연동

### 7.1 경영진 승인 → Stage 2 상태 전이 (`adapters/slack_app.py`, `core/engine.py`)
1. Stage 1(`pb_poc_proposal`) 완료 후 `.pptx`가 업로드되면, Slack 스레드에 다음 단계 전환 버튼 추가:
   * `[🚀 경영진 승인 완료 → Stage 2 상세 개발계획(WBS) 수립]` (`action_id="start_stage2"`)
   * `[🔄 스펙/조건 변경 영향도 분석]` (`action_id="start_tradeoff"`)
2. `[🚀 Stage 2 시작]` 클릭 시 Slack Modal(또는 스레드 입력 대기)을 통해 **경영진 피드백**(예: *"예산 500만 원 이내로 줄이고 6주 내 시연"*)을 입력받아 `ProjectBlackboard.charter`를 업데이트하고 `phase = "proto_plan"`으로 전이.
3. `pb_proto_plan` 실행 완료 시:
   * `hw_eng` + `me_eng` + `fw_eng`의 상세 프로토타입 설계서(`.md`)와 `pmo_wbs`가 생성한 **WBS 엑셀(`.xlsx`)**을 Slack 스레드에 자동 업로드(`files_upload_v2`).

### 7.2 에이전트 도구 바인딩 (`agents/registry.py`)
* `researcher`: `web_search_server` (`search_web_market`, `search_pubmed_papers`, `search_patents`) + `rag_server`
* `strategist`, `hw_eng`, `me_eng`, `reviewer`: `compute_excel_server` (`run_engineering_calc`) + `rag_server`
* `pmo_wbs`: `compute_excel_server` (`generate_wbs_excel`) + `rag_server`

---

## 8. Claude Code 구현 지시 체크리스트

Claude Code에게 본 문서를 읽힌 뒤 아래 순서대로 구현 및 검증을 진행하도록 지시하세요.

* [ ] **Step 1:** `pyproject.toml`에 `tavily-python`, `openpyxl` 추가 및 `core/schemas.py`에 `WBSTask`, `PrototypeWBS` 스키마 추가
* [ ] **Step 2:** `mcp_servers/web_search_server.py` (Tavily 웹/특허 + PubMed 무료 API) 구현 및 단위 테스트
* [ ] **Step 3:** `mcp_servers/compute_excel_server.py` (안전 계산기 + `openpyxl` 간트차트 WBS `.xlsx` 생성기) 구현 및 샘플 JSON으로 엑셀 생성 확인
* [ ] **Step 4:** `scripts/ingest_company_kb.py` (SHA-256 중복 방지 포함 Tier 1/3 일괄 적재 CLI) 구현 및 `--dry-run` 테스트
* [ ] **Step 5:** `core/mcp_client.py` 및 `agents/registry.py`에 신규 MCP 도구 2종 바인딩
* [ ] **Step 6:** `adapters/slack_app.py`와 `core/engine.py`에 Stage 1 승인 → `PoCCharter` 업데이트 → Stage 2(`pb_proto_plan`) 실행 → `.xlsx` Slack 업로드 E2E 연동 테스트