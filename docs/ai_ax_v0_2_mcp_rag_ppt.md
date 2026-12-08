# 뷰티디바이스 선행연구팀 AI/AX 시스템 — v0.2 구현 명세서 (Multimodal RAG & PPT Builder MCP)

> **대상 도구:** Claude Code (Core v0.1이 구축된 프로젝트 루트에 두고 이어서 구현 지시)
> **선행 조건:** `rd_ax_core_v0.1_spec.md` 기반 Core v0.1 구축 완료
> **개발 환경:** Windows 10/11, Python 3.11+, MS PowerPoint 설치 환경 (Docker 불필요)
> **핵심 목표:**
> 1. 사내/프로젝트 PDF·PPT의 표·그래프·도면까지 이해하는 **3-Tier 멀티모달 RAG MCP 서버** 구축
> 2. 자사 템플릿 기반 `.pptx` 생성 + 차트 렌더링 + Vision AI 자가 검수까지 수행하는 **PPT 빌더 MCP 서버** 구축
> 3. Core v0.1 및 Slack 어댑터와 연동하여 **첨부파일 자동 학습 → 경영진 보고용 `.pptx` Slack 스레드 자동 업로드** 완성

---

## 1. v0.2 아키텍처 확장 구조

Core v0.1의 Layer 4(MCP Tool Gateway)에 2개의 표준 FastMCP 서버를 추가하고, `core/mcp_client.py`를 통해 에이전트와 연결합니다.

```text
[Core v0.1 Engine & Slack Adapter]
   ├── Slack에 PDF/PPT 업로드 ──▶ [RAG MCP] 자동 멀티모달 인덱싱 (Tier 2: Project KB)
   ├── 에이전트(Researcher/HW/ME 등) ──▶ [RAG MCP] 3-Tier 메타데이터 필터 검색
   └── PPT Builder 에이전트 ──▶ [PPT MCP] 템플릿 주입 → 차트 생성 → Windows PPT PNG화 → Vision QA
                                     └── 최종 .pptx 파일 Slack 스레드에 자동 업로드
```

---

## 2. 추가 디렉터리 및 파일 구조

기존 `rd-ax-core/` 프로젝트에 아래 파일들을 추가합니다.

```text
rd-ax-core/
├── mcp_servers/
│   ├── __init__.py
│   ├── rag_server.py            # 3-Tier 멀티모달 RAG MCP 서버 (Qdrant Local + Gemini 파싱)
│   └── ppt_builder_server.py    # 템플릿 기반 .pptx 생성 + 차트 + Visual QA MCP 서버
├── core/
│   └── mcp_client.py            # 로컬 stdio MCP 서버 호출 및 도구 바인딩 래퍼
├── scripts/
│   └── create_default_template.py # 초기 테스트용 기본 경영진 보고 마스터 템플릿(.pptx) 생성기
├── assets/
│   └── master_template.pptx     # (자동 생성 후 추후 회사 실제 템플릿으로 교체)
└── data/
    └── qdrant_local/            # (자동 생성) Docker 없는 로컬 Qdrant 벡터 DB 저장소
```

---

## 3. 추가 의존성 (`pyproject.toml` / `requirements.txt`)

```text
fastmcp>=0.4.0              # 표준 MCP 서버 구축
qdrant-client>=1.12.0       # Docker 없는 Qdrant Local Mode 지원
pymupdf>=1.24.0             # PDF 페이지 → 고해상도 PNG 변환 (fitz)
python-pptx>=1.0.2          # 템플릿 기반 .pptx 조작
matplotlib>=3.9.0           # 고해상도(300dpi) 데이터 차트 생성
Pillow>=10.4.0              # 이미지 리사이징 및 전처리
pywin32>=308                # Windows MS PowerPoint COM 제어 (슬라이드 → PNG 변환)
```

---

## 4. 모듈 1: 3-Tier 멀티모달 RAG MCP 서버 (`mcp_servers/rag_server.py`)

뷰티디바이스 선행연구 자료(PDF, PPTX)는 표, 출력 파형 그래프, 회로/기구 도면이 핵심이므로 단순 텍스트 추출을 금지하고 **페이지 이미지 기반 멀티모달 파싱**을 적용합니다.

### 4.1 데이터 수집 파이프라인 (Multimodal Ingestion)
1. **이미지 변환:**
   * `.pdf`: `PyMuPDF(fitz)`로 각 페이지를 150 DPI PNG로 렌더링.
   * `.pptx`: Windows MS PowerPoint COM(`pywin32`)으로 각 슬라이드를 PNG로 내보내기 (PowerPoint 미설치 시 `python-pptx` 텍스트/표 추출 폴백).
2. **멀티모달 구조화 (Gemini):**
   * 각 페이지 PNG를 `gemini-2.5-flash`에 전달하여 아래 항목을 포함한 구조화 마크다운으로 변환:
     * 본문 핵심 내용
     * 표(Table)의 모든 수치와 항목 (Markdown Table 유지)
     * 그래프/도면/블록도의 물리적 의미 및 핵심 수치 설명
3. **임베딩 및 저장 (Qdrant Local):**
   * 저장 경로: `data/qdrant_local/` (Collection명: `rd_ax_knowledge`)
   * 임베딩 모델: `gemini-embedding-001` (또는 OpenAI `text-embedding-3-small`)
   * **필수 메타데이터 (격리 및 권한 제어용):**
     ```python
     {
         "tier": "company" | "project" | "domain",
         "project_id": "C01234567" | "GLOBAL",  # company/domain은 "GLOBAL"
         "domain": "general" | "hw" | "fw" | "me" | "regulatory",
         "source_file": "rf_cooling_paper.pdf",
         "page_no": 3,
         "image_path": "workspace/{project_id}/parsed_pages/rf_cooling_paper_p3.png",
         "approval_status": "approved" | "verified"
     }
     ```

### 4.2 노출할 MCP 도구 (FastMCP Tools)
* `ingest_document(file_path: str, tier: str, project_id: str, domain: str = "general") -> dict`
  * 문서를 멀티모달 파싱하여 Qdrant에 인덱싱하고 처리된 페이지 수와 요약 반환.
* `search_knowledge(query: str, project_id: str, tiers: list[str] = ["company", "project", "domain"], domain: Optional[str] = None, top_k: int = 5) -> list[dict]`
  * **보안 격리 규칙:** `tier == "project"` 검색 시 반드시 `metadata.project_id == project_id` 필터를 강제하여 타 프로젝트 기밀 유출을 원천 차단.
  * 반환값: `[ {text, source_file, page_no, score, image_path} ]`

---

## 5. 모듈 2: 템플릿 기반 PPT 빌더 & Visual QA MCP 서버 (`mcp_servers/ppt_builder_server.py`)

### 5.1 표준 입력 스키마 (`SlideDeckSpec`)
`core/schemas.py`에 아래 스키마를 추가합니다. `ppt_builder` 에이전트는 디자인 좌표 대신 이 JSON만 생성합니다.

```python
class ChartSpec(BaseModel):
    chart_type: Literal["bar", "line", "pie", "horizontal_bar"]
    title: str
    labels: list[str]
    datasets: list[dict[str, Any]]  # [{"name": "자사안", "values": [10, 20, 30]}]
    unit: str = ""

class TableData(BaseModel):
    headers: list[str]
    rows: list[list[str]]

class SlideItem(BaseModel):
    slide_no: int
    layout_type: Literal[
        "cover",             # 0: 표지 (제목, 부제, 날짜/작성자)
        "exec_summary",      # 1: 핵심 요약 (Action Title + 3단 핵심 카드)
        "spec_comparison",   # 2: 경쟁사/기술 스펙 비교표
        "chart_insight",     # 3: 좌측 데이터 차트(PNG) + 우측 핵심 인사이트
        "system_overview",   # 4: 프로토타입 구성 (HW/FW/ME 3단 요약)
        "roadmap_wbs",       # 5: Benchtop → Working Mockup → 검증 마일스톤
        "risk_mitigation"    # 6: 레드팀 리스크 & 대응방안 표
    ]
    action_title: str        # 결론형 제목 (30자 이내 권장)
    subtitle: str = ""
    bullets: list[str] = Field(default_factory=list)  # 최대 4개, 각 45자 이내
    table_data: Optional[TableData] = None
    chart_spec: Optional[ChartSpec] = None
    speaker_notes: str = ""  # 경영진 예상 질문(Q&A) 및 발표 스크립트

class SlideDeckSpec(BaseModel):
    deck_title: str
    subtitle: str
    slides: list[SlideItem]
```

### 5.2 기본 마스터 템플릿 생성기 (`scripts/create_default_template.py`)
* 사용자가 회사 실제 템플릿을 넣기 전 바로 테스트할 수 있도록, 깔끔한 기업 보고서 스타일(16:9 와이드스크린, 네이비/슬레이트 컬러 팔레트, **맑은 고딕(`Malgun Gothic`)** 폰트)의 `assets/master_template.pptx`를 생성하는 스크립트.
* 7종 레이아웃(`cover` ~ `risk_mitigation`)에 대해 명확한 위치/크기 규격을 정의하여 `ppt_builder_server.py`가 정확히 슬롯에 주입할 수 있게 함.

### 5.3 PPT 렌더링 & Windows Visual QA 루프
1. **차트 생성 (`matplotlib`):**
   * Windows 한글 깨짐 방지를 위해 `plt.rcParams['font.family'] = 'Malgun Gothic'` 및 `axes.unicode_minus = False` 강제 설정.
   * 300 DPI 투명/흰색 배경 PNG로 `workspace/{project_id}/charts/`에 저장.
2. **템플릿 슬롯 주입 (`python-pptx`):**
   * `assets/master_template.pptx`를 로드하여 `layout_type`별로 텍스트, 표(헤더 네이비 강조, 행 교차 음영), 차트 이미지, 발표자 노트(`slide.notes_slide`)를 정확히 삽입.
3. **Windows 네이티브 Visual QA 루프 (핵심 품질 보증):**
   * 생성된 `.pptx`를 `win32com.client.Dispatch("PowerPoint.Application")`으로 열어 모든 슬라이드를 PNG로 Export (`Export(png_path, "PNG", 1280, 720)`). *(COM 객체는 `try...finally`로 반드시 `Quit()` 및 `pythoncom.CoUninitialize()` 처리)*
   * 각 슬라이드 PNG를 **Gemini Vision (`gemini-2.5-flash`)**에 전달하여 검수:
     * 검수 항목: ① 텍스트가 도형/슬라이드 밖으로 넘침(Overflow), ② 표/차트와 텍스트 겹침(Overlap), ③ 심각한 여백 불균형.
   * **자동 수정(Self-Correction, 최대 2회):**
     * 문제가 발견된 슬라이드 번호에 대해 본문 폰트 크기를 1.5pt 축소하거나, `bullets` 문자열을 핵심 키워드 위주로 축약한 뒤 해당 슬라이드만 재렌더링.

### 5.4 노출할 MCP 도구 (FastMCP Tools)
* `build_presentation(deck_spec_json: str, project_id: str, output_filename: str = "exec_pitch_v1.pptx", enable_visual_qa: bool = True) -> dict`
  * 반환값: `{"pptx_path": "...", "qa_passed": True, "qa_fix_log": [...], "slide_count": 7}`

---

## 6. Core v0.1 및 Slack 어댑터 연동 지점

1. **Slack 첨부파일 자동 RAG 인덱싱 (`adapters/slack_app.py`):**
   * 사용자가 Slack 채널에 `.pdf` 또는 `.pptx` 파일을 올리고 봇을 멘션하면, 파일을 `workspace/{project_id}/inputs/`에 다운로드한 직후 `rag_server.ingest_document(..., tier="project", project_id=project_id)`를 자동 호출.
   * 완료 시 스레드에 `"📚 첨부 문서 12페이지 멀티모달 분석 및 프로젝트 지식창고 등록 완료"` 메시지 출력.
2. **에이전트 RAG 컨텍스트 자동 주입 (`agents/registry.py`):**
   * `researcher`, `strategist`, `hw_eng`, `fw_eng`, `me_eng` 실행 전, `rag_server.search_knowledge(query=instruction, project_id=project_id)`를 호출해 상위 5개 관련 청크를 프롬프트에 자동 주입.
3. **PPT 생성 및 Slack 파일 업로드 (`core/engine.py`, `adapters/slack_app.py`):**
   * `pb_poc_proposal`의 Human Gate에서 팀장님이 `[✅ 승인 및 PPT 생성]` 버튼을 클릭하면:
     1. `ppt_builder` 에이전트가 Blackboard의 모든 `verified` 산출물을 바탕으로 `SlideDeckSpec` JSON 생성.
     2. `ppt_builder_server.build_presentation()` 호출하여 `.pptx` 생성 + Visual QA 수행.
     3. `client.files_upload_v2(channel=project_id, thread_ts=thread_id, file=pptx_path, title="경영진 보고용 선행과제 기획안 초안")`로 **Slack 스레드에 완성된 `.pptx` 파일 직접 업로드**.

---

## 7. Claude Code 구현 지시 체크리스트

Claude Code에게 본 문서를 읽힌 뒤 아래 순서대로 구현 및 테스트를 진행하도록 지시하세요.

- [ ] **Step 1:** `pyproject.toml`에 v0.2 의존성 추가 및 `core/schemas.py`에 `SlideDeckSpec` 관련 스키마 추가
- [ ] **Step 2:** `scripts/create_default_template.py` 작성 및 실행하여 `assets/master_template.pptx` 생성 확인
- [ ] **Step 3:** `mcp_servers/rag_server.py` (PyMuPDF/PowerPoint PNG 변환 + Gemini 멀티모달 파싱 + Qdrant Local 3-Tier 검색) 구현 및 샘플 PDF 1건 단위 테스트
- [ ] **Step 4:** `mcp_servers/ppt_builder_server.py` (Matplotlib 한글 차트 + python-pptx 템플릿 주입 + Windows PowerPoint COM PNG 변환 + Gemini Vision QA 루프) 구현 및 샘플 JSON으로 `.pptx` 생성 단위 테스트
- [ ] **Step 5:** `core/mcp_client.py` 구현 후 `agents/registry.py`, `core/engine.py`, `adapters/slack_app.py`에 RAG 자동 인덱싱/검색 및 `.pptx` Slack 자동 업로드 연동
- [ ] **Step 6:** Slack 테스트 채널에 샘플 논문 PDF 업로드 → 봇 멘션 → 리서치/사업성/엔지니어링/리뷰어 통과 → `[✅ 승인 및 PPT 생성]` 클릭 → 최종 `.pptx` 파일 수신까지 E2E 검증