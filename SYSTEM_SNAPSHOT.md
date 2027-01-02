# RD-AX 시스템 스냅샷

2026-12-14 KST · 구현 기준 `4220a6a` · 외부 아키텍처 검토용

RD-AX는 Slack 스레드와 웹 과제를 하나의 연구 기록으로 묶고, 근거 수집부터 설계·검토·PPT·개발 일정까지 관리한다. **단일 Python 애플리케이션이 상태 전이를 주도한다.** SQLite와 파일이 원본이며 Qdrant는 검색을 담당한다. 현재 실행 대기열과 실시간 전달은 단일 프로세스에 의존한다.

아래는 추적 소스, 임시 SQLite에 초기화한 스키마, FastAPI 등록 경로, 테스트 기록을 대조한 결과다. 설정값은 코드 기본값이다. 운영 계정, 데이터 내용, 실제 비용과 서버 상태는 포함하지 않았다.

## 1. 버전과 변경 이력

[버전 원본](core/versions.toml) 기준 **Platform 1.6.0 · AX Engine 2.1.0 · Connect 0.6.0**. 세 버전은 같은 저장소에서 관리한다. 산출물의 수정 번호와 생성 당시 릴리스는 별개다. 운영 버전은 배포 후 `/health`의 build와 버전, 등록 PC의 버전으로 확인한다.

| 구간 | 사용 흐름과 구조의 변화 |
|---|---|
| v0.91 → v0.92 | 모바일·터치·PWA 기반에 서버 측 사용자별 CLI 프로필과 브라우저 인증을 추가했다. 기존 PC 워커는 폴더 연동에 남았다. |
| v1.0 → v1.0.1 | 모호한 조건 역질문, HW·ME·FW 구현안, 수치·단위 전파, 공학 리뷰, 예상도와 부분 수정, 탐색·최종 모델 분리, Gemini 오류 진단을 추가했다. |
| 버전 분리 → Platform 1.5 / Connect 0.5.1 | Engine 2.0을 기준점으로 분리했다. Windows 등록·승인형 GPT 시험, 가입 승인·정지, 공급자 권한·상태, 트레이·설치·업데이트 안내, 회사 주소 기본값과 EASYTEM UI를 도입했다. |
| 현재 | 선택한 PC에서 AX 텍스트 요청을 순차 처리한다. GPT 한도 감지 후 Claude 웹으로 이어가기, Slack 기술 제안, 과제 요약 복사와 결과 등록, 내 AI 연결 간소화를 반영했다. |

[이전 버전 점검](docs/STATUS_2026-12-13.md) · [Platform](docs/CHANGELOG_PLATFORM.md) · [Engine](docs/CHANGELOG_ENGINE.md) · [Connect](docs/CHANGELOG_CONNECT.md)

## 2. 디렉터리 구조

Git 추적 디렉터리 기준으로 깊이 3까지 표시했다. 중괄호는 같은 깊이의 폴더다. 빌드·캐시·의존성·실행 데이터는 생략하고 배포용 초기 지식은 표시했다.

```text
./  run.py · pyproject.toml · requirements.txt · PROJECT_CONTEXT.md
├── .agents/rules                       코딩 도구 공통 규칙
├── .github/workflows                   검증과 릴리스
├── adapters                            CLI, Slack, 파일 연동
├── agents/researcher                   전문 에이전트 및 조사 하위 모듈
├── assets
│   ├── brand/{connect,source}
│   └── seed_kb/{_company_kb,_domain_kb}
├── config                              권한, 검색 동의어, Slack manifest
├── connect/windows                     C# 클라이언트와 설치 스크립트
├── core                                엔진, API, 저장소, 인증, 모델 호출
├── dashboard
│   ├── public/{brand,splash}
│   └── src/{api,components,context,hooks,layouts,lib,pages,styles}
├── docs/{adr,mockups}
├── mcp_servers                         내부 도구 서버
├── scripts/brand                        운영·마이그레이션·브랜드 생성
├── tests
└── worker/adapters                     eztem-worker와 공급자 어댑터
```

## 3. 백엔드 처리 흐름

1. [run.py](run.py)의 all 모드는 웹과 Slack에 같은 Engine을 주입한다. API·Slack 어댑터가 사용자와 과제를 식별하고 권한을 검사한다.
2. **Orchestrator**는 [Engine](core/engine.py)이다. `handle_event`가 과제별 잠금을 잡고 Blackboard에서 헌장·이력·산출물·대기 중 결정을 읽는다. 아이디어를 정식 과제로 승격할 때 회로, FW 알고리즘, 소재·기구, 통합 PoC, 기술·특허 조사 중 트랙을 정한다.
3. [Router](core/router.py)는 요청과 과제 상태로 구조화된 결정을 만들고 PoC 제안, 시제품 계획, 기술 심화, 심층 조사, 사양 절충 등의 플레이북을 `TaskPlan`으로 변환한다. 조건이 불충분하면 역질문한다.
4. **Specialists**는 [등록부](agents/registry.py)의 researcher, strategist, planner, hw_eng, fw_eng, me_eng, pmo_wbs, ppt_builder 8종이다. Engine은 선행 작업이 끝난 태스크를 병렬 실행한다. AgentRunner가 필요한 지식·웹 자료·계산 결과와 상위 산출물을 결합한다. 개인 PC 호출만 기기별로 직렬화한다.
5. **Researcher**의 [Lead](agents/researcher/lead.py)가 트랙별로 문헌, 특허·규제, 시장·수요, 기술·부품 조사를 선택해 병렬 수행한다. sub_verifier가 출처·수치 일치와 A/B/C 등급을 정리한다. 검증 여부와 미충족 근거를 함께 남긴다.
6. [Reviewer](core/reviewer.py)는 헌장·예산 등 규칙과 필요 시 모델 리뷰를 조합한다. PASS는 다음 단계로, REJECT는 수정 지시와 재시도(기본 최대 2회)로, ESCALATE는 사람의 판단으로 이어진다. 승인·수정 후 재개할 수 있다. 결과 PPT 승인 뒤 Stage 2 WBS를 진행할 수 있다.
7. Blackboard에 버전별 산출물을 저장하고 Telemetry와 EventBus가 실행 이력과 진행 상황을 전달한다. 모델 선택과 과금 경계는 [LLMClient](core/llm_clients.py)와 7·9절을 참조한다.

## 4. DB와 파일 저장소

SQLite는 기본 `data/blackboard.db`이며 시험 환경은 `test_blackboard.db`로 분리한다. WAL과 busy timeout을 사용한다. 아래는 주요 컬럼 발췌다. 프로젝트 본문과 계획·산출물의 상세 스키마는 JSON에 들어간다.

| 테이블 | 주요 컬럼과 연결 |
|---|---|
| projects, project_flags | project_id, data_json, lifecycle_stage, track_type, brief_json, main_channel_id, thread_ts, latest_run_id와 별도 is_private |
| artifacts, events_log | artifact_id, project_id, artifact_type, version, status, visibility, data_json / event_id, thread_id, actor_json, message |
| pipeline_runs, execution_events | run_id, project_id, plan_json, status / task_id, agent_id, provider, model, input_tokens, output_tokens, cost_usd, billed_to |
| research_evidences, rag_catalog | claim_summary, quantitative_data, source_ref, evidence_grade, verified_by_sub_verifier, run_id, artifact_id / doc_id, tier, category, project_id, domain, source_file, status, chunk_count |
| learned_rules, improvement_proposals, golden_cases | rule_id, domain, rule_text, evidence_count / symptom, proposed_action_json, status / track_type, brief_snapshot_json, key_lessons |
| users, account_policy, signup_requests, team_activity_logs | email, slack_user_id, role, is_active / required / email, status / project_id, action_type, summary |
| milestones_and_meetings, project_bottlenecks | id, project_id, item_type, due_date, status / milestone_id, category, owner_email, expected_resolve_date, resolved_at |
| uploaded_files, share_links | stored_name, original_name, project_id / token, artifact_ids, expires_at, revoked |
| slack_thread_messages, slack_thread_reactions, slack_bridge_files, slack_bridge_uploads | channel, ts, thread_ts, user_id, text / reaction / file_id, project_id, path / destination, digest, indexed |
| user_llm_credentials, user_mcp_tokens, user_cli_profiles, worker_prefs | user_email, provider, encrypted_api_key / token_hash, revoked_at / engine, profile_hash, status / preferred_engine, enabled |
| connect_pairs, connect_devices, connect_route, subscription_blocks | email, code_hash, expires / id, email, token_hash, version, seen, expires / email, device / email, engine |
| device_success, connect_provider_status | device, last_success / 사용자·기기·공급자 복합 키, status_json, device_json, checked_at, received_at, last_success_at. 상태 보고는 선택 기능이다. |

- [Qdrant](mcp_servers/rag_server.py)는 기본 로컬 저장소를 쓴다. Gemini는 `rd_ax_knowledge`, 다른 임베딩 공급자는 `<기본명>_<provider>`를 쓴다. 기본 768차원, cosine 거리다. 모델·차원 변경 시 기존 컬렉션 호환성과 재색인을 확인한다.
- 포인트 ID는 tier·과제·도메인·파일명·페이지·청크 번호의 UUIDv5다. payload는 `tier(company/project/domain), project_id, domain, source_file, page_no, chunk_no, image_path, approval_status, is_test, text`다. SQLite 카탈로그와 벡터는 별도 갱신되므로 동기화 도구가 있다.
- `workspace/`에는 첨부·파싱 페이지와 Markdown, PPTX, XLSX, 이미지 등 결과 파일을 둔다. Connect의 대기 질문·답변은 메모리에서 만료된다. 승인 후 AX가 만든 산출물과 실행 기록은 별도로 남는다.

## 5. MCP 경계

[내부 클라이언트](core/mcp_client.py)는 기본 auto에서 루프백 HTTP 서버가 열려 있으면 HTTP, 아니면 stdio를 사용한다. inprocess 모드도 지원한다. 아래는 등록된 8개 서버, 33개 도구 중 대표 기능이다. 포트는 HTTP 기본값이다.

| 서버 | 대표 도구와 기능 |
|---|---|
| rag · 8001 | ingest_document, search_knowledge, inspect_document_chunks, update_chunk_text, sync_rag_catalog 등 13개. 색인·검색·교정·격리 |
| ppt · 8002 | build_presentation으로 발표 자료 생성 |
| web · 8003 | search_web_market, search_pubmed_papers, search_papers, search_fda_devices, search_patents로 시장·논문·미국 FDA·특허 검색 |
| compute · 8004 | run_engineering_calc, generate_wbs_excel로 계산 검증과 일정표 생성 |
| blackboard · 8005 | list_active_projects, get_project_escalations, list_learned_rules, propose_learned_rule |
| curator · 8006 | classify_and_register_artifact, list_detail_artifacts, create_partial_share_package |
| meeting · 8007 | register_needed_meeting, upsert_micro_milestone, list_meetings_and_milestones, set_item_status |
| lab · 8008 | generate_test_report_from_csv로 실험 CSV 분석·보고서 생성 |

[외부 앱용 게이트웨이](core/mcp_gateway.py)는 `/mcp`에서 개인 X-User-Token과 사용자·과제 권한을 검사한다. 읽기 도구는 rd_list_projects, rd_get_project, rd_context_pack, rd_rag_search, rd_list_artifacts, rd_read_artifact다. 쓰기 도구 commit_external_work는 별도 권한이 필요하다. 외부 앱이 AX 자료를 사용하는 방향이며 구독 모델 실행 권한과 분리된다.

## 6. FastAPI와 실시간 이벤트

[API 서버](core/api_server.py)와 분리된 Connect 라우트의 대표 경로다. 아래 P는 `/api/projects/{project_id}`를 뜻한다.

| 영역 | 경로 |
|---|---|
| 상태·인증 | GET /health, /api/health, /api/auth/me · POST /api/auth/signup |
| 과제 | GET /api/projects, P/brief, P/pipeline, P/flow, P/spec-diff · PUT P/charter · POST P/command, P/promote, P/cancel, P/runs/{run_id}/retry |
| 검토·결과 | POST P/gate/approve, P/gate/revise, P/ppt/revise, P/external-commit · GET P/artifacts, P/context-pack, /api/library, /api/evidences |
| 운영 | /api/events, /api/telemetry/costs, /api/calendar/events, /api/bottlenecks, /api/team-pulse, /api/admin/{users,permissions,providers,improvements}, /api/admin/rag/documents |
| 개인 연결 | /api/me/{llm,mcp,worker,ai-connection,connect} · POST /api/me/connect/pair · PUT /api/me/connect/route · POST /api/me/connect/devices/{device_id}/jobs |
| 기기 | POST /api/worker/connect/{claim,ping,report,jobs,disconnect} 및 jobs/{job_id} · 기존 워커 파일용 /api/worker/{upload-dropzone,download-mirror} |

- `/ws/events`는 hello 이후 execution, progress, result, project, milestones, bottleneck, team_activity, rule, rules, rag, permissions, audit, cost_limit, worker, hosted_cli 등을 전송한다. 계정·과제 접근과 비용 표시 권한을 적용한다. [EventBus](core/event_bus.py)는 execution을 DB에 기록한다. 구독자별 큐가 500건을 넘으면 오래된 항목부터 버리므로 재연결 시 REST 상태를 다시 조회한다.
- `/ws/worker`는 기존 워커의 등록·작업·스트림·결과 채널이다. Windows Connect는 별도 HTTPS 요청으로 동작한다.

## 7. Slack과 개인 모델

- [SlackAdapter](adapters/slack_app.py)는 Bolt Socket Mode로 RD-AX-Lead의 멘션, 메시지, 반응, 파일, /spark와 버튼 동작을 처리한다. #Easytem_AX는 설정상 주 채널이며 실제 매칭은 SLACK_MAIN_CHANNEL_ID와 사용자 Slack ID를 쓴다. 스레드가 아이디어·과제와 연결된다. 승격, 승인·수정, 재시도·취소, 병목 처리와 결과 공유가 가능하다.
- **Connect 0.6**은 본인이 등록한 PC 한 대를 선택한다. 사용자 텍스트·구조화 호출과 [Slack 기술 제안](adapters/slack_spark.py)은 GPT부터 시도한다. 한도 실패 신호가 확인되면 새 요청 ID로 Claude 웹을 제안한다. 이후 5분은 해당 PC에서 GPT 재시도를 미룬다. GPT가 관리자 정책으로 차단된 경우 허용된 Claude부터 시작한다. 실행과 공유는 별도 승인이다.
- **기존 eztem-worker**는 [Python 워커](worker/eztem_worker.py)와 [폴더 브리지](worker/folder_bridge.py)를 쓴다. Codex·Gemini 워커 실행, 지정한 개인 자료 참조, 드롭존 업로드와 팀 파일 미러를 지원한다. 로컬 파일 참조에는 이 워커가 필요하다. Connect 설치만으로 폴더가 동기화되지는 않는다.
- **PC 미선택** 시 기존 서버 격리 프로필, 온라인 워커, 개인 API 키, 공용 키 경로가 설정과 호출 종류에 따라 적용된다. 서버 호스팅 CLI는 Codex·Gemini만 허용한다. 선택 PC의 실패·거절·오프라인은 해당 호출을 중단한다. 시스템 전용 호출은 9절을 따른다.

## 8. 이지템 선행연구팀 AX 현황 대시보드

[React·TypeScript·Vite](dashboard/src)는 역할과 과제 단계에 따라 화면을 표시한다.

- 데스크톱은 현황 홈, 일정·병목 달력, 리서치·근거 DB, 지식·기준 관리, 내 AI 연결을 중심으로 구성한다. 관리자 콘솔에서 가입·권한·기기 상태를 다룬다.
- 과제 안에는 개요·근거, 스펙·산출물·결과 PPT, 세부 산출물, AI 분석 흐름도가 있다. 과제에서 ChatGPT·Claude로 이어가기는 요약 복사와 새 탭 열기까지 수행한다. 외부 전송과 결과 등록은 사용자가 결정한다.
- LivePipeline과 React Flow, FullCalendar, Recharts, TeamPulseMatrix, AgentTelemetryPanel, CostPanel, RagCategoryMap이 흐름·일정·활동·비용·지식 현황을 표시한다.
- 767px 이하에서는 현황·리서치·일정·더보기 하단 탐색과 빠른 등록, 바텀시트, 스와이프, 당겨서 새로고침, 슬라이드 뷰어를 사용한다. PWA manifest와 아이콘·시작 화면이 있다. 오프라인 실행과 재동기화는 보장하지 않는다.

## 9. 배포·운영과 보호 장치

- [GitHub Actions](.github/workflows/rdax-ci-deploy.yml)는 pytest, npm ci·build, 커밋된 dist 일치를 검사한다. main 검증 성공 후 production을 갱신한다. [Windows 배포기](scripts/deploy_production.py)는 로컬 변경을 검사하고 DB 백업, fast-forward, 의존성 설치·마이그레이션, 작업 재시작과 상태 확인을 수행한다. 운영 PC에 예약 작업이 설정돼 있어야 한다.
- 기본 웹은 루프백 8000이다. 외부 공개는 Cloudflare Tunnel과 Access를 전제로 한다. 운영에서는 JWT 발급자·대상 검증, 원본 직접 접근 차단과 별도 토큰 경로 분리가 필요하다. 서버는 역할, 계정 활성 상태, 비공개 과제 접근을 검사한다. 개인 API 키는 암호화하고 MCP·기기 토큰은 해시로 확인한다.
- [백업](scripts/backup.py)은 SQLite 스냅샷, 로컬 Qdrant, workspace, 권한·색인 설정을 대상으로 한다. 기본 보관 14일이며 .env는 기본 제외다. 암호화 키 복구와 실제 복원 훈련은 별도 확인이 필요하다.
- 일일 API 비용 제한 기본값은 20 USD다. 팀원별 공용 키 한도는 기본 0으로 비활성이다. **개인 PC를 선택해도** SYSTEM_API_FOR_FINAL 기본 설정에서 전문 모델 리뷰·최종 PPT는 시스템 API를 사용한다. 예상도와 백그라운드 처리도 별도 경로다. 구독 한도와 API 과금 집계를 혼동하지 않아야 한다.
- Connect 등록 코드는 5분 일회용이며 기기 등록은 최대 90일이다. Windows용 EXE는 서버에 해당 버전과 해시가 설정돼야 제공된다. 없으면 소스 ZIP을 제공한다. SHA-256 일치는 코드 서명을 대체하지 않는다.

## 10. 검증 경계와 다음 과제

[인수인계 기록](docs/DEVELOPMENT_STATUS.md) 기준 로컬 pytest 276개 통과, 경고 3개, 웹 빌드와 Mono C# 모의 통합 확인. 사용자는 이전 버전 PC 연결 성공과 Gemini 연결 실패를 보고했다. 신규 버전 실구독 성공 여부와 모델 품질은 미측정이다.

| 우선 | 관찰 또는 제한 | 다음 검증·개선 |
|---|---|---|
| P0 | Gemini 인증 실패 원인 미확정. Claude는 사용자 직접 전송·답변 붙여넣기 방식이다. 정확한 잔여 토큰 조회는 없다. | Windows와 회사 로그인으로 승인·거절·권한 회수, 실제 GPT 한도 이벤트, Claude 복귀, Gemini 계정 유형과 오류를 분리 검증한다. |
| P0 | 운영 PC의 실행 버전과 GitHub 게시 상태는 다를 수 있다. 현재 시험 EXE는 미서명이다. | build·버전, 설치 경로, 서명·업데이트, 백업 복원과 배포 실패 시 복구를 확인한다. |
| P1 | [Connect 작업](core/connect_jobs.py)은 메모리에만 존재한다. 단계당 5분, AX 입력 32,000자, 응답 8,000자 제한이 있다. 서버 재시작 시 대기 작업이 사라진다. | 장문·구조화 응답과 동시 실행을 시험한다. 다중 프로세스 전환 전 중복 실행 방지와 큐 복구를 설계한다. |
| P1 | MCP 자동 등록·웹 OAuth 위임은 설계 단계다. | [자동화 제안](docs/CONNECT_MCP_PLAN.md)에 따라 읽기 권한부터 도입하고 앱 해제·계정 정지 후 재접근 차단을 검증한다. |
| P2 | 차트 범례, fitz 폐기 예정 API, 비동기 하위 프로세스 정리 경고가 남았다. Slack 관련 단독 재시험에서는 정리 경고가 재현되지 않았다. | 반복 실행으로 원인을 추적하고 [엔진 벤치마크](docs/ENGINE_BENCHMARK.md)를 별도로 실시한다. |
