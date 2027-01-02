# RD-AX 구조와 변경 경로

[공통 기준서](../PROJECT_CONTEXT.md) · [설계 결정](adr/README.md)

## 요청부터 산출물까지

1. [실행 진입점](../run.py)이 실행 모드에 따라 어댑터를 시작한다. 웹은 [대시보드 클라이언트](../dashboard/src/api/client.ts)에서 [API 서버](../core/api_server.py)로, Slack은 [이벤트 처리기](../adapters/slack_app.py)로 들어온다. 버전 조회 같은 단순 요청은 이 단계에서 끝난다.
2. 연구 요청은 [엔진](../core/engine.py)이 [라우터](../core/router.py)의 판단에 따라 역질문하거나 작업을 분배한다. [에이전트](../agents/registry.py)는 [프롬프트](../agents/prompts.py), [모델 클라이언트](../core/llm_clients.py), [MCP 도구](../mcp_servers/)를 사용한다.
3. [리뷰어](../core/reviewer.py)와 엔진이 검토·수정·승인을 조율한다. [블랙보드](../core/blackboard.py)가 [데이터 모델](../core/schemas.py)에 따라 SQLite 메타데이터와 작업 공간의 파일을 관리한다. 상태와 결과는 각 어댑터에서 제공한다.

## 변경 영향 확인

| 변경 | 함께 확인할 경계 |
|---|---|
| 개인 구독 실행 | [작업 관리](../core/connect_jobs.py), [호출](../core/llm_clients.py), [Slack](../adapters/slack_spark.py), [ADR 011](adr/011-connect-personal.md) |
| PC 기기 등록 | [Windows 앱](../connect/windows/Connect.cs), [관리·기기 API](../core/connect_devices.py), [권한 범위](adr/010-connect.md) |
| 보드 기록 | [규칙과 주소](../core/fw_flash.py), [기록 엔진 내주기](../core/flash_engine.py), [PC 기록기](../connect/windows/Connect.cs)(`BoardWriter`), [모의 보드 시험](../connect/windows/BoardTests.cs), [화면](../dashboard/src/components/fw/FwFlash.tsx). 형번을 더하면 `PARTS` 와 `BoardPart` 를 함께 고친다. [ADR 065](adr/065-local-board-write.md), [ADR 066](adr/066-engine-from-server.md) |
| PC Codex 질문 | [요청 처리](../core/connect_jobs.py), [실행과 결과 승인](adr/007-connect-codex.md) |
| 가입과 정지 | [승인 정책](adr/008-account-approval.md), [저장소](../core/ops_store.py), [관리자 화면](../dashboard/src/pages/AdminConsole.tsx) |
| AI 연결 현황 | [관리 API](../core/provider_admin.py), [관리 화면](../dashboard/src/pages/ProviderAdmin.tsx), [보고 범위](adr/009-provider-status.md) |
| 계정·개인 AI | [접근 제어](../core/rbac.py), [보안](../core/security.py), [서버 CLI](../core/hosted_cli.py), [워커 연결](../core/worker_hub.py) |
| 버전과 산출물 | [버전 로더](../core/versions.py), 프로젝트 및 산출물 생성 경로, 외부 등록, 과거 데이터 읽기 |
| Connect 공급자 상태 | [변환 계층과 수신 API](../core/connect_status.py), [PC 점검](../worker/provider_status.py), [계약안](CONNECT_PROVIDER_STATUS.md), [ADR 006](adr/006-connect-status-adapter.md). 기능 플래그 `CONNECT_STATUS_ENABLED` 기본 꺼짐 |
| 라이브 오피스 · 개인 화면 설정 | [설정 API](../core/ui_prefs.py), [오피스 화면](../dashboard/src/components/LiveOffice.tsx), 실행 이벤트 `/ws/events`, [ADR 012](adr/012-mobile-connect-and-ui-prefs.md) |
| 연간 간트 | [데이터](../core/annual_plan.py), [화면](../dashboard/src/components/AnnualGanttView.tsx), 마일스톤·병목 저장소 |
| 모바일 PC 연결 보호 | [표시 상태](../dashboard/src/lib/connectView.ts), [퀵 시트](../dashboard/src/components/AiQuickSheet.tsx), 내 AI 연결 화면 |
| 변경 이력 | [기록](../core/change_log.py)(저장소가 같은 거래에서 적는다), [조회](../core/change_routes.py), [화면](../dashboard/src/components/ChangeHistory.tsx). 저장 주소를 더하면 [시험](../tests/test_platform_4290_changes.py)의 목록에 적는다. [ADR 049](adr/049-change-history-accounts-thumbnails.md) |
| 과제 기준 · 변경 영향 | [저장과 판정](../core/baselines.py)(항목 종류 · 칸의 성격 · 관계 후보 표), [주소와 권한](../core/baseline_routes.py), [화면](../dashboard/src/components/BaselinePanel.tsx), AI 실행에 넣는 글(`Engine.baseline_text`). 회로 자료 읽기(연결표)는 [읽기와 합치기](../core/board_link.py) · [창](../dashboard/src/components/baseline/LinkDialog.tsx), [ADR 067](adr/067-board-link-table.md). 파일을 두는 저장소를 더하면 `baseline_routes.py` 의 파일 목록에 잇는다. [ADR 064](adr/064-project-baselines.md) |
| 시험 결과 대조 | [측정 설계 · 판정 · 저장](../core/lab_compare.py)(판정 대수는 [lab_judge](../core/lab_judge.py), 계측 CSV 읽기 · 에지는 [lab_data_server](../mcp_servers/lab_data_server.py)), [주소와 권한](../core/lab_routes.py), [화면](../dashboard/src/components/LabPanel.tsx) · [화면 낱말](../dashboard/src/lib/lab.ts). 과제 기준의 요구와 보드 기록 이력을 읽는다. [ADR 068](adr/068-lab-result-compare.md) |
| 펌웨어 시험 근거 | [근거 사슬 · 조건표 초안 · 검증 템플릿](../core/fw_chain.py), [주소와 권한](../core/fw_chain_routes.py), [화면](../dashboard/src/components/fw/FwChain.tsx) · [화면 낱말](../dashboard/src/lib/fwChain.ts). 펌웨어 만들기 · 보드 기록 · 시험 대조를 읽기만 한다. [ADR 100](adr/100-fw-evidence-chain-and-bench-templates.md) |
| 조립 경로 · 제조 파일 · 시뮬레이션 | [조립 경로](../core/assembly_path.py) · [제조 파일 읽기와 형식별 한계](../core/fab_files.py) · [시뮬레이션 범위 실행](../core/sim_runs.py), [주소와 권한](../core/eng_ext_routes.py), 화면은 정밀 검사 탭 안 [조립 경로](../dashboard/src/components/eng/AssemblyPathSection.tsx) · [제조 파일](../dashboard/src/components/eng/FabFilesSection.tsx) · [시뮬레이션](../dashboard/src/components/eng/SimRunsSection.tsx). 제조 파일은 저장하지 않는다. [ADR 101](adr/101-assembly-path-fab-files-sim-runs.md) |
| AI 요청 관측 | [분류 · 근거 범위 · 호출 · 결과당 토큰](../core/ai_observe.py), [주소와 권한](../core/ai_observe_routes.py), [화면](../dashboard/src/components/AiObservePanel.tsx) · [화면 낱말](../dashboard/src/lib/aiObserve.ts). 입구는 `Copilot.chat` 과 `Engine.handle_event`, 라우터 근거는 `Router.build_parts`. [ADR 069](adr/069-ai-request-observe.md) |
| 개인 비서 일정 | [가용 시간 · 개인 카드 · 숨김 · 일정 저장](../core/assistant_schedule.py), [주소와 권한](../core/assistant_routes.py), [시간 찾기](../dashboard/src/components/assistant/FindTimeDialog.tsx) · [비서 설정](../dashboard/src/components/assistant/AssistantCardDialog.tsx) · [제안 닫기](../dashboard/src/components/assistant/HideMenu.tsx). 팀 일정표(`SheetSchedule.on`)를 읽고, 제안 거르기는 `NextActions` · `ProactiveEngine` 에서 한다. 장비 예약은 없다. [ADR 072](adr/072-assistant-schedule.md) |
| 내 계정 · 접속 중인 사람 | [계정 칸](../dashboard/src/components/AccountCard.tsx), [사람 표시](../dashboard/src/components/People.tsx), [접속 상태](../core/system_monitor.py) |
| 과제 썸네일 | [저장과 권한](../core/project_thumbs.py), [표시](../dashboard/src/components/ProjectThumb.tsx), [올리기](../dashboard/src/components/ThumbDialog.tsx) |
| 화면 모양 · 말 · 움직임 | [디자인 기준서](../dashboard/DESIGN.md), [값의 원본](../dashboard/src/styles/design-tokens.css), [부품 모양](../dashboard/src/styles/instruments.css), [움직임 기준](UI_MOTION.md), [ADR 050](adr/050-one-light-point.md). 기준에서 벗어나면 [시험](../tests/test_platform_4300_rules.py)이 막는다 |
| 승인 · 답변을 기다리는 말 | [서버](../core/gates.py)와 [화면](../dashboard/src/lib/gate.ts)이 같은 표를 쓴다. 한쪽만 바꾸면 시험이 막는다 |
| 배포 | [CI 워크플로](../.github/workflows/rdax-ci-deploy.yml), dashboard/dist, Windows 서버 실행 리비전 |

main의 검증된 최신 커밋을 워크플로가 production에 게시한다. Windows 호스트의 실제 반영 여부는 실행 중인 서비스의 버전·빌드와 시작 로그로 확인한다.
