# 뷰티디바이스 선행연구팀 AI/AX 시스템 — v0.62 구현 명세서 (런타임 점검 패치 & 학습·추적 루프 실배선)

> **대상 도구:** Claude Code (`v0.1` ~ `v0.61`이 구축된 `rd-ax-core/` 프로젝트 루트에 두고 이어서 구현 지시)
> **선행 조건:** `v0.1` ~ `v0.61` 구현 완료 및 실과제(`C0CPYTC12TV` 등) 동작 확인 상태
> **핵심 목표:**
>
> 1. 조회형 MCP 도구의 빈 문자열(`""`) 반환을 **명시적 JSON Envelope**로 통일하여 에이전트의 0건/오류 오판 원천 차단
>
> 2. `is_test` 플래그 및 `RD_AX_ENV=test` 물리 분리를 도입하여 **테스트/목업 데이터(`v03_test`, `pc_mock`, `rf-demo.*`)와 실과제(`C0CPYTC12TV`) 완전 격리**
>
> 3. `latest_intent`, `latest_run_id`, `latest_run_status` 실행 추적 필드를 오케스트레이터 생명주기에 원자적으로 배선하고 좀비 런 자동 복구
>
> 4. 리뷰 반려·Slack 피드백 시 `learned_rules` 자동 제안 훅을 연결하고, `company`/`domain` 상위 Tier 초기 지식 시딩 파이프라인 완성

---

## 1. 추가 및 수정 파일 구조

```
rd-ax-core/
├── core/
│   ├── mcp_response.py          # [신규] 조회형 MCP 공통 JSON Envelope 헬퍼 (ok/count/items/error)
│   ├── blackboard.py            # [수정] is_test 필터, latest_* 원자적 갱신, 좀비 런 복구, 중복 규칙 누적
│   ├── engine.py                # [수정] 런 생명주기(try/except/finally) 추적 배선 + Post-Review 규칙 제안 훅
│   └── reviewer.py              # [수정] major/critical 반려 시 일반화 규칙 후보 추출 및 approved 규칙 주입
├── mcp_servers/
│   ├── rag_server.py            # [수정] search_knowledge JSON Envelope 적용 + include_test 필터
│   └── blackboard_server.py     # [수정] list_learned_rules, list_active_projects JSON Envelope + include_test 적용
├── adapters/
│   └── slack_app.py             # [수정] 인간 피드백(Human Override) 감지 시 learned_rules 자동 제안 훅 연결
├── scripts/
│   ├── migrate_v062.py          # [신규] DB 마이그레이션(is_test, latest_*) + 기존 테스트/이력 백필 스크립트
│   └── seed_knowledge.py        # [신규] 상위 Tier(company/domain) 공통 규제·안전 기준 시드 문서 적재기
└── workspace/
    ├── _company_kb/
    │   └── seed_k_fda_beauty_boundary.md     # [신규] 식약처 미용기기 vs 의료기기 경계선 시드 가이드
    └── _domain_kb/
        └── regulatory/
            └── seed_skin_thermal_safety.md   # [신규] 뷰티디바이스 표피 열안전·전기안전 공통 기준
```

---

## 2. 패치 1: 빈 응답 포맷 명시화 (`core/mcp_response.py`)

### 2.1 FastMCP 빈 리스트 직렬화 함정 방지
* 파이썬 함수에서 단순히 `return []`를 반환하면 FastMCP/클라이언트 계층에서 빈 텍스트 블록(`""`)으로 직렬화되어 호출 에이전트가 **정상 0건**과 **통신 오류**를 구분하지 못합니다.
* 모든 조회형 MCP 도구는 최상위가 반드시 **단일 JSON Object(Envelope)**인 딕셔너리를 반환하도록 통일합니다.

### 2.2 공통 응답 규격 (`core/mcp_response.py`)
```python
from typing import Any, Optional

def ok_list(
    items: list[Any],
    filters: Optional[dict[str, Any]] = None,
    message: Optional[str] = None,
) -> dict[str, Any]:
    return {
        "ok": True,
        "count": len(items),
        "items": items,
        "filters": filters or {},
        "message": message or ("No matching records found" if not items else "Success"),
    }

def err_response(error_code: str, message: str, filters: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    return {
        "ok": False,
        "count": 0,
        "items": [],
        "filters": filters or {},
        "error_code": error_code,
        "message": message,
    }
```

### 2.3 적용 대상 MCP 도구
* `rd_rag.search_knowledge(...)` → `ok_list(results, filters={"project_id": ..., "tiers": ..., "include_test": ...})`
* `rd_blackboard.list_learned_rules(...)` → `ok_list(rules, filters={"domain": ..., "status": ...})`
* `rd_blackboard.list_active_projects(...)` → `ok_list(projects, filters={"include_test": ...})`
* 기타 `get_project_escalations`, `list_milestones`, `list_artifacts` 등 모든 목록 조회 도구 일괄 적용.

---

## 3. 패치 2: 테스트/목업 데이터 격리 (`is_test` + 물리 환경 분리)

### 3.1 DB 스키마 마이그레이션 (`scripts/migrate_v062.py`)
`data/blackboard.db`에 아래 컬럼을 안전하게 추가합니다(이미 존재하면 스킵).

1. `projects` 테이블:
   * `is_test INTEGER NOT NULL DEFAULT 0`
   * `latest_run_id TEXT DEFAULT ''`
   * `latest_intent TEXT DEFAULT ''`
   * `latest_run_status TEXT DEFAULT ''`
   * `latest_run_updated_at TEXT DEFAULT ''`
2. `rag_catalog` 테이블:
   * `is_test INTEGER NOT NULL DEFAULT 0`
3. `execution_events` 테이블:
   * `is_test INTEGER NOT NULL DEFAULT 0`
4. `learned_rules` 테이블:
   * `evidence_count INTEGER NOT NULL DEFAULT 1`
   * `source_run_id TEXT DEFAULT ''`

### 3.2 자동 판별 및 기본 차단 규칙
* **자동 `is_test=1` 판별 함수 (`core/blackboard.py`):**
  * 환경변수 `RD_AX_ENV == "test"` 이거나,
  * `project_id`가 실제 Slack 채널 ID 정규식(`^[CGD][A-Z0-9]{8,}$`)에 매칭되지 않으면서 `test`, `mock`, `demo`, `sample` 키워드를 포함하는 경우 자동으로 `is_test = 1` 설정.
* **조회 기본값 격리:**
  * `list_active_projects(include_test: bool = False)`
  * `search_knowledge(..., include_test: bool = False)` (Qdrant 페이로드에도 `is_test: bool` 기록 및 필터링)
  * FastAPI `/api/projects`, `/api/admin/rag/*` 모두 기본 `include_test=false`로 조회하고, 대시보드 관리자 화면에 `[테스트 항목 포함]` 토글 제공.
* **물리 테스트 DB 분리 (`core/db_utils.py`, `mcp_servers/rag_server.py`):**
  * `RD_AX_ENV=test` 실행 시 SQLite 경로는 `data/test_blackboard.db`, Qdrant 경로는 `data/qdrant_test/`로 자동 분기하여 향후 `pytest`나 목업 실행이 운영 DB를 오염시키지 않도록 원천 차단.

### 3.3 기존 데이터 일괄 백필 (`scripts/migrate_v062.py`)
* `projects`에서 `project_id`가 `v03_test`, `pc_mock` 등 테스트 패턴에 해당하는 레코드를 `is_test = 1`로 업데이트(삭제하지 않고 보존).
* `rag_catalog` 및 Qdrant 페이로드에서 `source_file`이 `rf-demo.*`인 레코드를 `is_test = 1`로 마킹.

---

## 4. 패치 3: 실행 추적 필드 실배선 & 좀비 런 복구

### 4.1 표준 상태 Enum 및 원자적 갱신 (`core/blackboard.py`, `core/engine.py`)
* **표준 `latest_run_status` 값:**
  * `queued` | `running` | `reviewing` | `waiting_approval` | `completed` | `failed` | `cancelled` | `interrupted`
* **오케스트레이터 생명주기 배선 (`core/engine.py`):**
  1. 실행 진입 직후 `run_id` 생성 → `update_project_latest_run(project_id, run_id, intent[:120], "running")` 호출.
  2. 리뷰어 단계 진입 시 `"reviewing"`, Human Gate 대기 시 `"waiting_approval"` 갱신.
  3. `try ... except asyncio.CancelledError ... except Exception ... finally` 블록으로 감싸 정상 완료(`completed`), 취소(`cancelled`), 예외 발생(`failed`) 어느 경로로 빠져나가든 상태와 `latest_run_updated_at`(ISO-8601 UTC/KST)이 반드시 기록되도록 보장.

### 4.2 좀비 런 자동 복구 (Stale Run Recovery)
* `core/api_server.py` 및 `core/engine.py` 기동 시(Startup Hook) `projects` 테이블에서 `latest_run_status IN ('queued', 'running', 'reviewing')` 상태로 남아 있는 이전 프로세스의 미완료 런을 일괄 `interrupted`로 전환.

### 4.3 기존 실과제 이력 백필 (`scripts/migrate_v062.py`)
* `execution_events`에 기록이 남아 있는 기존 실과제(`C0CPYTC12TV` 등)에 대해 가장 최근 `run_id`의 상태와 시각을 조회해 `projects.latest_*` 필드를 1회 복구.

---

## 5. 패치 4: 학습 루프(`learned_rules`) 자동 환류 & 상위 Tier 지식 시딩

### 5.1 자동 규칙 제안 훅 (`core/engine.py`, `core/reviewer.py`, `adapters/slack_app.py`)
1. **트리거 조건 2가지:**
   * **리뷰어 반려:** `reviewer`가 `severity in ("major", "critical")` 이슈로 반려할 때.
   * **인간 교정(Human Override):** Slack 스레드에서 팀장/팀원이 AI 산출물에 대해 명시적 수정·지적 피드백을 남길 때.
2. **규칙 추출 및 중복 누적 (`propose_learned_rule`):**
   * 경량 LLM 호출(Gemini Flash 등)로 해당 피드백에서 **타 과제에도 재사용 가능한 일반화 규칙 1문장**과 `domain`을 추출.
   * `learned_rules` 테이블에 동일 `domain` 내 유사 규칙(문자열 정규화 또는 간단 유사도 체크)이 이미 존재하면 신규 삽입 대신 `evidence_count += 1`로 누적.
   * 신규 규칙은 `status="proposed"`로 등록되어 팀장 관리자 대시보드(`AdminConsole`)의 승격 대기함에 자동 노출.
3. **승인 규칙 프롬프트 자동 주입:**
   * `agents/registry.py` 및 `core/reviewer.py` 실행 시 `list_learned_rules(domain=agent_domain, status="approved")` + `domain="general"` 규칙을 `evidence_count DESC` 순으로 최대 12건 조회해 시스템 프롬프트의 `[팀 누적 경험 규칙]` 섹션에 자동 주입.

### 5.2 상위 Tier(`company` / `domain`) 초기 시드 적재 (`scripts/seed_knowledge.py`)
* 현재 `project` tier의 데모 4건만 존재하는 상태를 해소하기 위해, 뷰티디바이스 선행연구 공통 시드 문서 2종을 기본 생성·적재합니다.
  1. `workspace/_company_kb/seed_k_fda_beauty_boundary.md` → `tier="company", project_id="GLOBAL", domain="general", is_test=0`
     * 내용: 일반 미용기기 vs 의료기기 경계 기준(출력, 침습성, 효능 표방 금지 키워드, 프로토타입 기획 시 필수 체크포인트).
  2. `workspace/_domain_kb/regulatory/seed_skin_thermal_safety.md` → `tier="domain", project_id="GLOBAL", domain="regulatory", is_test=0`
     * 내용: 표피 접촉 온도 안전 한계(예: 42~43°C 연속 접촉 주의), NTC 온도 센서 이중화·FW 열 인터락 요구사항, 배터리/전기안전 기본 기준.
* `python scripts/seed_knowledge.py` 실행 시 `rag_server`를 통해 멀티청크로 임베딩하고 `rag_catalog`에 동기화(이미 적재된 파일은 SHA-256 해시로 스킵).

---

## 6. Claude Code 구현 지시 및 검증 체크리스트 (DoD)

Claude Code에게 본 문서를 읽힌 뒤 아래 순서대로 구현 및 E2E 검증을 진행하도록 지시하세요.

* [ ] **Step 1:** `core/mcp_response.py` 작성 및 `rag_server.py`, `blackboard_server.py` 등 모든 조회형 MCP 도구에 JSON Envelope(`ok`, `count`, `items`, `filters`, `message`) 적용
* [ ] **Step 2:** `scripts/migrate_v062.py` 작성 및 실행 → `is_test`, `latest_*`, `evidence_count` 컬럼 추가 및 `v03_test`/`pc_mock`/`rf-demo.*` 테스트 마킹 + `C0CPYTC12TV` 최신 런 백필 확인
* [ ] **Step 3:** `core/db_utils.py`, `core/blackboard.py`, `mcp_servers/rag_server.py`에 `include_test=False` 기본 필터 및 `RD_AX_ENV=test` 물리 DB 분리 적용
* [ ] **Step 4:** `core/engine.py`에 `latest_intent`, `latest_run_id`, `latest_run_status` 생명주기 원자적 갱신 및 프로세스 시작 시 좀비 런(`interrupted`) 복구 로직 배선
* [ ] **Step 5:** `core/reviewer.py`, `adapters/slack_app.py`에 `learned_rules` 자동 제안 훅(중복 누적 포함) 및 `approved` 규칙 프롬프트 자동 주입 연결
* [ ] **Step 6:** `scripts/seed_knowledge.py` 작성 및 실행하여 `company`/`domain` 상위 Tier 시드 문서 적재
* [ ] **Step 7 (최종 DoD 검증):**
  1. 매칭 0건 조건으로 `rd_rag.search_knowledge` 및 `rd_blackboard.list_learned_rules` 호출 → 빈 문자열이 아닌 `{"ok": true, "count": 0, "items": []}` JSON 반환 확인
  2. `rd_blackboard.list_active_projects()` 기본 호출 → `v03_test`, `pc_mock` 제외되고 `C0CPYTC12TV`만 조회되며, `latest_run_id`·`latest_intent`·`latest_run_status`가 채워져 있는지 확인
  3. 리뷰 반려 또는 Slack 피드백 1회 시뮬레이션 → `list_learned_rules(status="proposed")`에 규칙 1건 이상 자동 생성 확인
  4. `C0CPYTC12TV` 컨텍스트로 `rd_rag.search_knowledge("표피 온도 안전 기준")` 호출 → `tier="domain"` 시드 문서가 정상 검색되는지 확인