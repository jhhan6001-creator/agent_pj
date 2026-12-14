# RD-AX Engine 변경 이력

## 2.3.0 · Slack 통합 기억(원본+`.md`) · 공학 온톨로지 · 팀원 개인 구독 컨텍스트 증류

- **공학 온톨로지 그래프 (`core/engineering_graph.py`)**: 프로젝트별 부품·토폴로지·파라미터·소재·제약·결정 엔티티와 의존 관계(`DRIVES`/`REQUIRES`/`CONSTRAINS`/`REPLACES`/`IMPACTS`/`CONFLICTS_WITH`)를 SQLite에 저장하고, 소자·토폴로지 변경 시 최대 2-hop 연쇄 영향 서브그래프(`impact_subgraph`)와 `workspace/{pid}/memory/ontology.md`를 생성한다.
- **Slack 통합 기억 및 `.md` 축약기 (`core/project_memory.py`)**: Slack 대화 원본(`slack_raw.md`)과 증류 요약(`context_digest.md`), 멀티모달 첨부 요약(`multimodal_digest.md`)을 관리하고, `CONTEXT_MODE=auto|raw|digest`에 따라 원본 또는 축약 `.md`를 `Router`, 모든 정식 에이전트(`hw_eng`/`fw_eng`/`me_eng`/`researcher`/`planner`/`ppt_builder`), `Reviewer`에 자동 주입한다.
- **팀원 개인 구독 토큰 우선 소비**: Slack 대화 컨텍스트 증류(`ProjectMemory.refresh_context`)와 `adapters/slack_spark.py`의 `team_summary()`가 `system_scope()`를 강제하지 않고 요청한 팀원의 `requester_scope`(Connect PC 개인 구독)를 그대로 사용해 개인 구독 토큰으로 컨텍스트를 파악한다.
- **Slack 전 채널·멀티모달 수집 보강 (`adapters/slack_app.py`, `adapters/slack_bridge.py`)**: 일반 프로젝트 채널 대화도 `slack_thread_messages` + `slack_raw.md`에 무손실 보관하고, `#Easytem_AX` 메인 채널 첨부 및 이미지(`.png`/`.jpg`)도 멀티모달 요약 후 엔진 추론에 바로 전달한다.

## 2.2.0 · Stage 2 멀티모달 LLM-RAG 및 시각 도면 PPT

- RAG 적재 시 Markdown 표가 청크 경계에서 잘리지 않도록 원자 블록으로 보존하고 문맥 오버랩(`CHUNK_OVERLAP = 180`)을 추가했다.
- PDF 적재 시 내장 도면·그래프 래스터 이미지(120px 이상)를 `<workspace>/<project>/figures/`로 자동 추출하고 청크 페이로드(`figure_paths`)에 연결한다.
- RAG 검색(`search_knowledge`)에 경량 LLM 공학 동의어/약어 질의 확장(`RAG_LLM_ASSIST`, 모의 모드·실패 시 원문 폴백)과 벡터 코사인(80%) + 핵심 용어 어휘 일치(20%) 하이브리드 재정렬을 도입했다.
- 에이전트 지식 주입 한도(`_KNOWLEDGE_CHARS = 1800`) 확대 및 긴 PDF 다중 구간(앞·중간·뒤) 발췌를 적용하고, `ppt_builder`에 `<available_visual_assets>`(생성 예상도·문서 추출 도면·첨부 이미지)를 자동 전달한다.
- `SlideDeckSpec`에 `visual_figure` 레이아웃과 `image_path` / `image_caption` 필드를 추가해 작업 공간 내 검증된 이미지를 원본 비율 유지 상태로 슬라이드에 삽입하며, `POST /api/projects/{id}/ppt/revise`에서 `slide_no` 및 추가 참조 파일(`attachments`) 지정 정밀 부분 수정을 지원한다.

## 2.1.0 · 선택한 PC의 개인 구독 라우팅

사용자 텍스트·구조화 요청을 선택한 PC에서 순차 처리한다. GPT 한도가 확인되면 Claude 웹에서 이어갈 수 있다. [결정과 제한](adr/011-connect-personal.md). 공학 프롬프트와 검토 기준은 유지한다.

## 2.0.0 · 분리 기준점

- 기존 통합 v1.0.1의 엔진을 기준으로 지정했다. 모델과 추론 로직은 그대로 유지한다.
- 공학 역질문, 구현안 제안, 정량 정보 전달, 공학 리뷰, 모델 분배, 예상도 생성과 부분 수정을 포함한다.
- 새 프로젝트와 산출물에 등록 당시 버전을 기록한다. 실모델 기준 점수는 아직 측정하지 않았다.
