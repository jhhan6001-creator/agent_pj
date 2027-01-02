# RD-AX 설계 결정 기록

2026-12-13에 기존 구조와 이번 합의를 정리했다. 001·003·004는 기존 구현을 바탕으로 작성했으며 대안은 현재 비교할 수 있는 선택지다. 결정을 바꿀 때는 새 번호를 부여하고 이전 문서에 대체 문서 링크를 남긴다.

| 결정 | 상태 |
|---|---|
| [001 단일 저장소와 배포](001-single-repository.md) | 채택 |
| [002 Platform과 Engine 버전 분리](002-platform-engine-versioning.md) | 채택 |
| [003 단계별 모델 선택](003-two-tier-model-routing.md) | 채택 |
| [004 개인 AI 연결](004-hosted-personal-ai.md) | 채택 |
| [005 코딩 에이전트 공동 개발](005-multi-agent-development.md) | 채택 |
| [006 Connect 상태 수신의 변환 계층 분리](006-connect-status-adapter.md) | 채택 |
| [007 Connect Codex 질문과 승인](007-connect-codex.md) | 시험 적용 |
| [008 중앙 가입 승인](008-account-approval.md) | 시험 적용 |
| [009 개인 구독 권한과 PC 상태 공유](009-provider-status.md) | 시험 적용 |
| [010 Connect 기기 등록과 실행 권한 분리](010-connect.md) | 채택 |
| [011 사용자 승인 기반 개인 구독 실행](011-connect-personal.md) | 시험 적용 |
| [012 모바일 PC 연결 보호와 개인 화면 설정](012-mobile-connect-and-ui-prefs.md) | 시험 적용 |
| [014 Connect 자체 업데이트와 응답 확인](014-connect-self-update-and-check.md) | 시험 적용 |
| [015 Claude 구독 한 번 클릭 연결과 계정 표시](015-claude-subscription-connect.md) | 시험 적용 |
| [016 내 PC 먼저 연결하고 GPT · Claude를 같은 방식으로 연결](016-pc-first-subscription-connect.md) | 시험 적용 |
| [017 내 기기 연결(멀티 디바이스): 자동 배정 · 대기열 · 팀 엔진 수동 실행](017-multi-device-connect.md) | 시험 적용 |
| [018 과제 대화 · 개요서 변경에 따른 계획 재정렬 · 협조 요청 조율](018-project-dialog-and-collab-negotiation.md) | 시험 적용 |
| [022 능동형 코파일럿 3계층 (화면 맥락 · 결정론 순위 · 개인 PC 판단)](022-proactive-copilot.md) | 시험 적용 |
| [023 검색 융합 · 제안 랭커 감쇠 · 즉시 실행 DAG 스케줄링](023-ranking-retrieval-dag-scheduling.md) | 시험 적용 |
| [024 고객 약속 추적 · 후속 업무 판단 · 중복 방지](024-commitment-copilot.md) | 시험 적용 (기본 shadow) |
| [025 업무 관계 그래프: 협업 · 구매 · HW/FW 선행 조건 판단](025-handoff-dependencies.md) | 시험 적용 (기본 shadow) |
| [026 개인별 개입 시점 · 유용성 추정 · 개인 기억 삭제](026-personal-timing.md) | 시험 적용 (기본 켬, 약속 카드는 shadow) |
| [027 코어 PR 1 오류 차단 · 판정기](027-core-pr1-verdicts.md) | 시험 적용 (기본 켬, 예시는 demo_mode 한정) |
| [028 공통 설계 IR · 팀장 전용 사내 기준 자료실 · FTS5 하이브리드 검색](028-core-pr2-ir-vault-rag.md) | 시험 적용 |
| [029 하이퍼그래프 ERC · 오픈 툴체인 관리자 · GD32F310 검증 · IAR/ARM GCC 이중 .hex](029-core-pr3-erc-toolchain-hex.md) | 시험 적용 |
| [030 그림 우선 PPTX · 결정적 감사 · 3-Way 부분 정정 · 대외본 정화](030-core-pr4-figure-first-pptx.md) | 시험 적용 |
| [031 토큰 예산 맥락 패커 · 실행 캐시 · 2-Strike 차단](031-core-pr5-context-packer.md) | 시험 적용 (기본 on) |
| [032 개인 구독 드라이버와 설치 승인](032-connect-providers.md) | 시험 적용 · Gemini 기본 차단 |
| [033 계열 기반 라우팅과 교차 검토](033-family-routing.md) | 시험 적용 |
| [034 검증기 우선 다듬기](034-refinement.md) | 시험 적용 · 기본 shadow |

새 기록에는 결정, 배경, 대안, 영향과 재검토 조건을 포함한다. [공동 개발 기준서](../../PROJECT_CONTEXT.md)
| [037 기구 모델 검증과 보기](037-mcad.md) | 시험 적용 |
| [038 PC 수정본과 원본 판본 관리](038-pc-file-revisions.md) | 시험 적용 · 기본 off |
| [039 실무 준비 수준과 반복 평가](039-practical-readiness.md) | 시험 적용 |
| [040 코파일럿 기대 효용과 추천 기록](040-expected-utility-copilot.md) | 시험 적용 · 기본 shadow |
| [041 밝은 테마(Optical Bench) · 의미 토큰과 단계 전환](041-light-theme-optical-bench.md) | 시험 적용 · 기본 어두운 판(PR-7에서 전환) |
| [042 Tactile Optical Bench 에셋 · 질감 · 9-Slice · 3D 아이콘](042-tactile-optical-bench-assets.md) | 적용 |
| [043 업무 흐름을 끊지 않는 화면 · 채우기와 보내기 구분 · 과제별 대화](043-uninterrupted-work-flow.md) | 시험 적용 |
| [044 읽기 전용 판본 비교 · 협조 응답의 동시 저장 · 깨진 실행의 복구](044-readonly-revision-review-and-collab-integrity.md) | 시험 적용 |
| [045 설계함 · PCB와 하우징 평면 정합 · 공유 보기](045-design-box-planar-fit.md) | 시험 적용 |
| [046 펌웨어 검증 빌드 한 묶음](046-fw-verify-build-bundle.md) | 시험 적용 |
| [047 회로 모듈 부품 추천 · LED 정전류 구동](047-led-driver-part-recommendation.md) | 시험 적용 |
| [048 공학 툴체인은 서버 PC 한 곳에 버튼 한 번으로](048-server-toolchain-one-button.md) | 시험 적용 |
| [049 변경 이력 · 내 계정과 접속 중인 사람 · 과제 썸네일](049-change-history-accounts-thumbnails.md) | 시험 적용 |
| [050 광점 하나 · 디자인 스킬 5종을 AX에 맞춰 반영](050-one-light-point.md) | 시험 적용 |
| [051 과제 대표 이미지의 생성과 적용](051-project-image-preview.md) | 시험 적용 |
| [052 Slack 리듬의 공통 기반: 정시 발송 스케줄러 · 개인 DM 정책 · 처리 버튼](052-slack-rhythm-scheduler-notices.md) | 시험 적용 |
| [053 연구소 일정 시트 읽기 전용 동기화와 09:00 아침 브리핑](053-lab-sheet-sync-morning-briefing.md) | 시험 적용 |
| [054 주간업무보고 과제 · 담당 지정과 Slack 입력 요청](054-weekly-report-items-slack-input.md) | 시험 적용 |
| [055 주간업무보고 양식 등록과 PPT 초안](055-weekly-report-ppt-draft.md) | 시험 적용 |
| [056 AX 알림 · 승인을 Slack DM 에서 처리](056-slack-dm-actions.md) | 시험 적용 |
| [057 @AX 프로세스 도우미와 회사 절차 문서](057-process-helper-procedures.md) | 시험 적용 |
| [058 드물게 보는 순간의 움직임 (ADR 050 보완)](058-rare-moment-motion.md) | 시험 적용 |
| [059 주간보고 코파일럿: 기간별 근거와 개인 초안 분리](059-weekly-copilot-personal-draft.md) | 시험 적용 |
| [060 라이브 오피스 캐릭터: 미리 그린 동작 띠와 색 영역 그림](060-office-character-sprites.md) | 시험 적용 |
| [061 AI 동작 이펙트: 상태에 묶인 큰 그림 하나](061-ai-motion-effects.md) | 시험 적용 |
| [062 살아 있는 라이브 오피스: 사람마다 다른 진행표와 길 찾기](062-living-office.md) | 시험 적용 |
| [063 라이브 오피스의 방: 캐릭터와 같은 빛으로 만든 그림과 구역 점등](063-office-room-art.md) | 시험 적용 |
| [064 과제 기준판: 보드 판본마다 따로 쌓고, 바뀐 칸의 성격으로 영향을 가린다](064-project-baselines.md) | 시험 적용 |
| [065 보드 기록: 승인한 HEX 를 보드가 꽂힌 PC 의 Connect 가 GD-Link 로 쓴다 (ADR 046 · 048 보완)](065-local-board-write.md) | 시험 적용 |
| [066 보드 기록 엔진은 서버에 설치하고 PC 가 받아 쓴다 (ADR 048 · 065 의 일부 대체)](066-engine-from-server.md) | 시험 적용 |
| [067 회로 · 부품 연결표: 내보낸 파일을 읽어 작업안에 넣고, 연결로 관계 후보를 만든다 (ADR 064 보완)](067-board-link-table.md) | 시험 적용 |
| [068 시험 결과 대조: 승인한 측정 설계로 계측 원본을 판정하고, 비교용과 합격 판정용을 나눈다 (ADR 064 · 065 보완)](068-lab-result-compare.md) | 시험 적용 |
| [069 AI 요청 관측: 요청마다 의도 · 근거 범위 · 호출 · 토큰 · 시간을 남기고, 사람이 판정한 건수로 결과당 토큰을 낸다](069-ai-request-observe.md) | 시험 적용 |
| [070 너비별 가독성 계약: 첫 화면 「일정」 판의 축약 달력은 판의 폭으로 모양을 정하고, 코파일럿 단추는 너비 구간을 따른다 (ADR 050 보완)](070-width-contract-home-calendar.md) | 시험 적용 |
| [071 주간보고 취합 화면: 양식 대조 · 시험 출력 · 제출본만 모으기 · 시험과 보드 기록 근거 (ADR 054 · 055 · 059 보완)](071-weekly-collect-board.md) | 시험 적용 |
| [072 개인 비서 일정: 가용 시간 · 개인 카드 · 제안 숨김 세 가지 · 저장 직전 재조회와 취소 (장비 예약 제외, ADR 053 · 070 보완)](072-assistant-schedule.md) | 시험 적용 |
| [073 펌웨어 만들기: 핀표 · 조건표를 검증된 기본 모듈의 설정 표로 바꾸고, 기대값을 따로 계산한 필수 시험과 HEX 재검사를 거친다 (ADR 046 · 065 보완)](073-fw-make-from-tables.md) | 시험 적용 |
| [074 협업: 동명이인 수신자 · 설계 시점을 붙인 보완 요청 · 수락과 일정 반영 구분 · 결과를 모르는 발송 (ADR 044 · 045 보완)](074-collab-recipients-view-and-send-result.md) | 시험 적용 |
| [075 도면 역할 지정 · 비대칭 특징 정렬 · 개구와 금지 구역 · 지적 고정과 재현 확인 (ADR 045 보완)](075-fit-layer-roles-and-pins.md) | 시험 적용 |
| [076 구매 품의: ERP 대응표 · 부족량 · 품의 초안, 이카운트 조회 연동과 승인 후 구매 입력 (ADR 064 · 067 보완)](076-erp-purchase-ecount.md) | 시험 적용 |
| [077 팀 부품 대장과 회로 사례: 출처 · 판 번호가 있는 대장, 올리기 전 미리 보기, 사례(H02) 등록 · 다시 돌리기 · 검토 (ADR 047 보완)](077-parts-ledger-and-circuit-cases.md) | 시험 적용 |
| [078 계정 · 역할 · 개인 / 팀 / 팀장 자료 경계: 한 곳의 판정, 불변 계정 번호, 같은 PC 계정 전환 정리 (ADR 011 · 049 보완)](078-account-data-boundary.md) | 시험 적용 |
| [079 공통 요청 번호와 작업-결과 연결표: 새로 고침 · 연속 클릭에도 접수 한 건, 재시작 뒤에도 남는 작업함 (ADR 074 · 076 보완)](079-request-numbers-and-job-refs.md) | 시험 적용 |
| [080 공통 과제 현황 조회: 웹 · Slack · AX 가 같은 사실을 읽는다 (ADR 078 보완)](080-project-status-one-query.md) | 시험 적용 |
| [081 오른쪽 「내 작업」 패널과 축소 오피스: 어느 화면에서든 이어지는 작업 목록, 작업 중지와 범위 카드 (ADR 079 보완)](081-task-panel-and-mini-office.md) | 시험 적용 |
| [082 Slack 조회 분기와 과제 이름 찾기: 현황 질문은 새 방을 만들지 않는다 (ADR 080 보완)](082-slack-lookup-branch.md) | 시험 적용 |
| [083 나의 워크스페이스: 개인방 · 갈래 · 명시 기억 · 찾기 · 지우기 (ADR 078 · 079 보완)](083-personal-rooms-branches-memory.md) | 시험 적용 |
| [084 웹 화면 반응성: 화면 파일 미리 받기 · 칸 오류 · 필요한 자료만 다시 읽기 · 휴대폰 단추 (ADR 050 · 070 보완)](084-web-responsiveness.md) | 시험 적용 |
| [085 코파일럿에게 가르친 기억: 말한 것만 저장하고, 고쳐 준 말은 묻고, 본인이 보고 지운다 (ADR 057 · 078 보완)](085-copilot-taught-memory.md) | 시험 적용 |
| [086 동시 수정과 영향 경고: 칸 단위 세 값 대조, 저장 시점 판 조건, 개인 초안 보존, 의존 칸 교집합 재검사 (ADR 064 · 074 · 078 · 079 보완)](086-concurrent-edits-and-impact.md) | 시험 적용 |
| [087 AX 평가 세트와 비교 기록: 합성 과제 하나에서 단계별로 요소를 더해 30.2 평가표를 같은 조건으로 남긴다 (ADR 069 보완)](087-ax-eval-set.md) | 시험 적용 |
| [088 공개 자료 검색: 키 없는 논문 · 미국 FDA 자료원, 철회 논문 제외와 심사 전 논문의 등급 상한](088-keyless-public-sources.md) | 시험 적용 |
| [089 팀장 전용 결정 · 지원 · 근거 화면: 개인방 없이 병목 원인과 지원 행동을 검토한다 (ADR 078 · 080 보완)](089-lead-desk-decision-support-evidence.md) | 시험 적용 |
| [090 화면별 AX · 선택 문단 · 범위 고정, 역할 자동 전환과 선임 연구원(B) 읽기 전용 검토 (ADR 070 · 080 보완)](090-screen-ax-and-senior-review.md) | 시험 적용 |
| [091 개인방 그림 · PDF · 표 입력과 모델 경로 선택: 읽은 범위와 실패 복구가 보인다 (ADR 011 · 078 · 083 보완)](091-personal-assets-and-model-route.md) | 시험 적용 |
| [092 팀에 제안: 공유 사본 · 아이디어방 · 간단한 중복 대조 (ADR 078 · 079 · 083 · 091 보완)](092-share-snapshot-idea-room.md) | 시험 적용 |
| [093 기존 과제의 반영 위치 · 승인 · 결과 회신: 실제 변경 번호가 있어야 반영이고, 결과는 원래 방으로 돌아간다 (ADR 064 · 078 · 079 · 083 · 092 보완)](093-proposals-apply-and-return.md) | 시험 적용 |
| [094 P17 비교와 평면 검토 한 건 연결: 차이 행 → 검토 위치 → 기록 → 변경 후 재검사, 결정은 근거판에 묶는다 (ADR 064 · 075 · 086 · 090 보완)](094-p17-compare-planar-review.md) | 시험 적용 |
| [095 운영 전환 · 사용자 복구 · 측정: 기능별 세 상태 스위치, 중지 징후는 그 경로만, 이전 화면과 5.0 자료 보존 (ADR 079 · 081 · 083 · 087 보완)](095-rollout-recovery-and-measurement.md) | 시험 적용 |
| [096 주간보고 ↔ 제안 · 협조 요청 · 일정의 결과 연결: 기여를 나눠 적고, 완료 기록 없는 줄만 계획으로 옮긴다 (ADR 059 · 071 · 072 · 074 · 089 보완)](096-weekly-report-links.md) | 시험 적용 |
| [097 한 결정은 한 번만: 웹 · Slack DM · 과제 스레드의 승인 동기화, Slack 검토안과 후속 질문 (ADR 056 · 079 · 082 · 093 보완)](097-slack-followup-and-decision-once.md) | 시험 적용 |
| [098 주소록 추천 · 공유 사본 메일 초안 · 받는 사람과 첨부 공개 범위 확인 · 구매 코드 확인 (ADR 074 · 076 · 092 보완)](098-mail-purchase-drafts-scope-and-codes.md) | 시험 적용 |
| [099 추가 과제 탭과 정밀 설계 검사 시범: 등록한 볼록 Z 기둥 쌍의 정적 겹침 · 접촉 · 최단거리를 해석식으로 판정한다 (ADR 075 · 090 · 094 보완)](099-solid-check-pilot.md) | 시험 적용 |
| [100 펌웨어 근거 사슬과 검증 템플릿: HEX 마다 조건표부터 시험 대조까지 기록을 다시 읽어 잇고, 확인된 보드만 구조를 다음 보드로 옮긴다 (ADR 065 · 068 · 073 보완)](100-fw-evidence-chain-and-bench-templates.md) | 시험 적용 |
| [101 조립 경로 · 제조 파일 · 시뮬레이션 확장: 직선 삽입 경로의 볼록 거리 계산, 읽는 명령만 해석한 제조 파일과 형식별 한계 공개, 등록 모델의 범위 실행 · 독립 수치 대조 · 재실행 기록 (ADR 045 · 099 · 100 보완)](101-assembly-path-fab-files-sim-runs.md) | 시험 적용 |
| [102 개인 업무 이력 학습과 추천 비교: 시범 명단 + 본인 동의 뒤에만 모으고, 새 순위는 비교 기록에만 남긴다 (ADR 083 · 085 · 087 · 095 · 096 보완)](102-history-learning-pilot.md) | 시험 적용 |
