# ADR 028 · 공통 설계 IR · 팀장 전용 사내 기준 자료실 · FTS5 하이브리드 검색 (코어 PR 2)

상태: 시험 적용 (병합 전)

## 결정

1. **공통 설계 IR** (`core/design_ir.py`)
   - 속성은 Belnap 4가 상태(`unknown` · `unconfirmed` · `verified` · `conflict`)로 병합한다.
   - 후보값(`unconfirmed`)은 검증값을 덮어쓰지 못하고 충돌 후보로만 남는다.
   - 서로 다른 두 검증값은 `conflict` 가 되며 두 후보를 모두 보존한다.
   - `conflict` 는 새 입력으로 저절로 풀리지 않는다. 결정자(`decided_by`)를 기록한 해소로만 풀린다.
   - 하드 의존 속성이 `unknown`·`conflict` 인 작업은 `blocked`, `unconfirmed` 만 있으면 `provisional` 로 분리한다.
   - 노드 해시는 의미 해시(정규 JSON)와 Merkle 트리 해시로 나눈다.
   - 변경 전파는 Salsa 방식 Early-Cutoff 를 따른다. 재계산 결과의 의미 해시가 같으면 그 아래로 전파하지 않는다.
   - 재계산 함수가 없으면 보수적으로 `stale` 로 표시한다. 순환 의존 간선은 거부하며, `CONFLICTS_WITH` 는 의존이 아니므로 DAG 계산에서 제외한다.
   - 기존 `engineering_graph.impact_subgraph`(2홉)는 그대로 두고, 무제한 홉 방향성 영향 경로 `directed_impact` 를 추가했다.
2. **팀장 전용 사내 기준 자료실** (`core/reference_vault.py`)
   - 범주는 4개다: IAR 기준 ZIP, 회로 모음, 실험 템플릿, PPT 템플릿. 초기 상태는 비어 있다.
   - 접근 조건: `role == lead` 이면서 새 권한 `manage_reference_vault` 를 가져야 한다. 이 권한은 팀장 잠금(`LOCKED`) 항목이다.
   - 원본 저장 위치: `workspace/_vault/{category}/{vault_id}/{rev}/`. 정적 경로 `/static/workspace/_vault/...` 는 누구에게나 404 다.
   - 추출은 전부 로컬 파서(lxml · PyMuPDF · openpyxl · python-pptx)로 한다. 외부 LLM 과 임베딩 호출은 0회다.
   - ZIP 경로 탈출(Zip-slip)과 XML 외부 엔티티는 거부한다.
   - 추출 요약만 FTS5 에 `lead_only` · 외부 전송 금지 · 권위 `internal_verified` 로 색인하며 Qdrant 에는 넣지 않는다.
   - `team_readonly` 로 전환해도 외부 전송 금지는 유지된다. 따라서 에이전트(외부 LLM 경로) 검색에는 계속 0건이다. 원본 다운로드도 계속 팀장 전용이다.
   - 업로드 · 공개 범위 변경 · 철회는 감사 기록에 남는다.
3. **독립 FTS5 색인과 권위 RRF** (`core/fts_index.py`, `mcp_servers/rag_server.py`)
   - 표 `rag_chunks_fts`: bm25 가중치는 제목 1.5 · 식별자 3.0 · 본문 1.0 이다. 품번은 정확(`GD32F310C8T6`)과 계열(`GD32F310`, `GD32F3X0`)로 정규화한다.
   - 결과마다 `part_match_level`(exact · family_only · none)을 붙이고, 계열만 일치하면 `PART_VARIANT_MISMATCH` 경고를 단다.
   - 융합 점수: `w_auth · Σ w_path / (60 + rank)`.
     - 경로 가중치: dense 1.0 · fts5 1.2 · exact_id 1.5.
     - 권위 가중치: 보드 승인 1.50 · 정확 품번 데이터시트 1.35 · 사내 검증 1.15 · 외부 1.00 · 미검토 0.70.
   - 신규 적재 기본 권위는 `unreviewed` 다. 모든 문서가 같은 0.70 이므로 기존 순위는 바뀌지 않는다.
   - 수명주기: `stored → extracted → indexed → tech_reviewed → team_reusable → external_ok`.
     - 기존 문서는 `legacy_unreviewed` 로 표시한다.
     - 0청크 문서는 `extracted` 에 머물고 `ZERO_CHUNKS` 경고를 단다.
     - 검토 단계는 건너뛸 수 없다.
   - 같은 내용의 재공유는 하나로 합친다. 이름이 같고 내용이 다른 파일은 별도 source 로 보존하고 `SAME_NAME_DIFFERENT_CONTENT` 경고를 단다.
   - 철회: 프로세스 안 철회 게이트(frozenset 교체)에 먼저 넣은 뒤 DB 에 기록한다. 검색 결과는 반환 직전에 게이트와 최신 DB 상태로 다시 거른다.
   - Qdrant 쓰기(적재 · 삭제 · 시험 표시 · 청크 수정)는 단일 라이터 큐로 직렬화한다.
4. **인젝션 격리**
   - 에이전트 프롬프트의 지식 청크는 `<evidence_data trust="data_only">` 로 감싼다.
   - 문서 안 태그는 HTML 이스케이프한다. 제로폭 문자는 지우고, 지시 문구는 `INJECTION_SUSPECT` 로 표시한다.
   - `tier == vault` 청크는 프롬프트에 넣지 않는다.

## 배경

- 마스터 프롬프트 PR 2 범위(K01~K03, V01~V03, 5홉 Early-Cutoff)를 구현했다.
- 보드 판정(PR 1)과 IAR 빌드(PR 3)가 같은 설계 사실을 공유하려면 다음 두 가지가 필요하다.
  - 값의 확신 상태를 구분하는 IR.
  - 팀 기준 자료를 외부로 보내지 않고 다룰 금고.

## 대안

- 벡터 경로만 유지하는 안은 기각했다. 품번 · 레퍼런스 지정자 같은 식별자 질의에서 정확 일치를 보장하지 못하기 때문이다.
- 자료실을 Qdrant 에 함께 넣는 안은 기각했다. 임베딩 외부 호출이 생기고, 에이전트 경로와 물리적으로 분리되지 않는다.
- 권위 가중치를 기존 문서에 일괄 부여하는 안은 보류했다. 검토 근거 없이 순위가 바뀌기 때문이다. 수명주기 승격 시 부여한다.

## 영향

- DB 표가 추가된다.
  - `design_nodes` · `design_edges` · `design_attributes`
  - `rag_sources` · `rag_chunk_meta` · `rag_chunks_fts`
  - `reference_vault_items` · `reference_vault_revisions` · `reference_vault_audit`
  - 기존 표는 변경하지 않는다.
- `search_knowledge` 결과에 `part_match_level` · `warnings` · `authority` · `paths` 가 추가된다. 기존 `score` · `vector_score` · `lexical_score` · `rrf_score` 는 유지한다.
- 공용 API 비용 증가는 없다. FTS5 · 파서 · 해시 계산은 모두 로컬에서 수행한다.
- 버전 표기는 바꾸지 않았다.

## 한계와 재검토 조건

- 철회 1ms 보장은 같은 프로세스 안 게이트 기준이다.
  - 다른 프로세스(별도 MCP 프로세스)는 DB 커밋 후 다음 조회부터 차단된다.
  - 다중 프로세스 배포로 바꿀 때는 공유 게이트(예: SQLite 변경 번호 감시)를 재검토한다.
- 기존 Qdrant 문서는 다시 적재하기 전까지 FTS5 색인이 없다. 그때까지 벡터 경로와 기존 2-gram BM25 로 검색된다.
- IAR `.ewp` 추출은 9.x 형식의 공개 구조(옵션 이름)에 기댄다. 실제 기준 프로젝트로 디바이스 · 매크로 · ICF 추출을 확인해야 한다.
- 회로 PDF 의 레퍼런스 지정자 추출은 텍스트 PDF 에 한한다. 스캔 PDF 는 `partial` 로 남는다.
