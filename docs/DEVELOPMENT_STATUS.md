# RD-AX 개발 현황과 인수인계

## Platform 4.100.0 · Engine 4.36.0 · 개인 이력 학습(시범) · 추천 비교 전용 계산 · Claude Code · 379f2f3(#188) 위 · claude/platform-24-history-learning

RD-AX 5.0 통합설계안 v1.2 29장 · 30.3 ⑤, 통합개발기준 2.12 · 2.7 · 4.1 단위 24 행(P1, 선행 05 · 11 · 14 · 시범 참여자 동의). [ADR 102](adr/102-history-learning-pilot.md).
main(879cf07)에서 만들고 18(#186) · 20(#188) 병합 뒤 main(379f2f3, 4.99.0 · Engine 4.35.0 · ADR 101) 위로 옮겨 다음 번호를 썼다.
새 모듈 `core/history_learning.py`(수정 해석 · 표현 충돌 순서 · 저장소 · 후보 · 검색 · 비교), `core/history_learning_routes.py`(주소). 화면: `components/HistoryLearningSettings.tsx`,
`components/HistoryAsk.tsx`, `api/historyLearning.ts`. 공유 파일은 작게 바꿨다: `rollout.py`(스위치 하나 · 기본 상태 칸 · 시범으로만 연 기능은 「멈춤」에서 뺌 · 징후 연결),
`engine.py`(생성 한 줄), `api_server.py`(설치 한 곳 · 행동 기록 삭제에 비교 기록 삭제), `weekly_flow.py`(제출 뒤 기록 한 곳), `copilot_memory.py`(origin `behavior`),
`MySettingsPage.tsx`(칸 하나), `WeeklyDraftCard.tsx`(제출 뒤 한 번 묻기), `test_platform_4930_rollout.py`(기본 상태 확인을 스위치별 기본값으로).

**동작 변경:** 없음(병합만으로는). 새 스위치 `history_learning`의 기본은 「시범 명단만」이고 본인 동의가 둘 다 꺼져 있다. 명단 밖 사람의 「멈춘 기능」 안내에는 나오지 않는다.

자동: `tests/test_platform_41000_history_learning.py` 21건(수정 해석: 업무 조건 · 수치 · 시점 · 담당 · 미상 · 섞인 줄 · 본문 미반환, 서식 표지: 끝맺음 · 목록 기호 · 단위 열 · 소제목 · 줄 순서,
표현 충돌 순서, 동의 없으면 0건, 최종본 4건 중 3건 · 한 번만 묻기 · 같은 후보 재생성 없음, 자동 저장 · 재시도 · 같은 주 갈래 제외, 업무 조건 정정은 후보 안 됨,
다음에도(기억 문장) · 나중에(7일) · 이미 고른 후보 409, 30일 폐기 제안, 철회 삭제 · 다시 켠 뒤 재사용 0, 검색: 종류별 1건 · 검증 먼저 · 사본 제거 · 다른 업무 · 정확 번호 · 관련 없음 비움 ·
공식 근거 무제한 · 시간 분할 · 이번만 제외 · 남의 사례 없음, 수치 든 사례 거절, 비교: 동의 필요 · 동의 전 · 남의 기록 제외 · 이득 판정 · 계수 표 그대로 · 철회 삭제 · 표본 부족 · 나빠짐,
주소: 기본 시범만 · 명단 밖 켜기 403 · 쓰기 423 · 「멈춤」 안내 없음 · 끄기 · 지우기는 언제나, 명단 안 켜기 · 기록(본문 없음) · 사례 · 남의 것 404 · 관리 건수만 · 철회,
「다음에도」 → 코파일럿 기억(origin behavior) · 전부 지워도 명시 기억 유지, 징후로 꺼짐, 행동 기록 삭제 → 비교 삭제, 주간보고 제출: 동의 전 0건 · 동의 뒤 제안 → 수정 → 저장),
고친 `test_platform_4930_rollout.py` · `test_platform_4290_changes.py`(새 저장 주소를 본인 설정 묶음에), `npx tsc --noEmit`, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`.
전체 pytest 결과는 PR 본문과 CI 를 따른다(`watchdog` 이 필요한 파일은 이 작업의 설치 허락 범위 밖이라 로컬에서는 가짜 모듈(커밋 안 함)로 돌렸다).

미검증: 실제 시범 참여자의 동의 · 사용(명단 · 동의 모두 비어 있음), 실제 노출 기록으로 한 비교(합성 기록만), 실제 브라우저의 설정 칸 · 주간보고 물음 표시(이 환경에 브라우저 확인 없음), 운영 서버.
범위 밖: 비교에서 「이득」이 나온 뒤 실제 순위 적용(별도 결정), 이력 사례를 코파일럿 · 개인방 답에 자동으로 넣는 일(지금은 `/recall` 미리 보기 · 평가 단계만), 임베딩 검색,
주간보고 밖의 결과물(메일 · 기획서)에서 사건 잇기, 기존 `copilot_learning.train`의 팀 계수 시작값(비교 모형은 쓰지 않으나 기존 학습은 그대로 — 실제 순위는 기본 shadow 라 영향 없음).
다음 행동: 배포 뒤 팀장이 시범 명단에 본인을 넣고, 내 설정 › 이력으로 배우기에서 첫 동의를 켠다. 주간보고를 몇 주 낸 뒤 물음이 한 번만 뜨는지, 끄면 기록이 지워지는지 본다.

## Platform 4.99.0 · Engine 4.35.0 · 조립 경로 · 제조 파일 · 시뮬레이션 확장 · Claude Code · 0fc59ac(#186) 위 · claude/platform-20-assembly-fab-sim

RD-AX 5.0 통합설계안 v1.2 작업 단위 20(P2, 14.3 조립 경로 줄 · Gerber · 드릴 · 적층 문장, 14.4 시뮬레이션 줄, 4장 입력 표 STEP 줄, 18.1 정밀 CAD). [ADR 101](adr/101-assembly-path-fab-files-sim-runs.md).
17(#183) · 18(#186) 병합 뒤 main(0fc59ac, 4.98.0 · Engine 4.34.0 · ADR 100) 위로 옮겨 다음 번호를 썼다.
새 모듈 `core/assembly_path.py`(직선 삽입 경로 · 순서 · 공구 외곽 · AP-n), `core/fab_files.py`(Gerber · Excellon · 적층 · STL · STEP 머리말 · 대조 · 형식별 한계, 저장 안 함),
`core/sim_runs.py`(닫힌 식 범위 실행 · 경계값 · RK4 독립 대조 · SIM-n 재실행), `core/eng_ext_routes.py`(주소). 화면: `components/eng/*`(정밀 검사 탭 안 고르개), `api/engExt.ts`.
공유 파일은 작게 바꿨다: `api_server.py`(설치 한 곳), `api/solids.ts`(요청 함수 내보내기), `SolidCheckPanel.tsx`(고르개 · 판정 기준 칸을 `eng/SolidRules.tsx` 로 분리), `styles/solid.css`,
`test_platform_4290_changes.py`(주소 분류).

자동: `tests/test_platform_4990_assembly_fab_sim.py`(조립: 벽 사이 0.50 mm · 어긋난 블록 10 mm 민 곳에서 0.30 mm 간섭 · 미끄러짐 · 기준 미달 · 공차 보류 · 좌표계 전 · 출발 겹침 · 옆 삽입 · 대각선,
뚜껑 순서 바꾸기 · 공구 공간 부족/여유 · 변형 미검토 · 입력 없음 미검토 · 회전 · STEP 계산 불가, 정적 계산 2,000칸 표본 대조 3건,
제조 파일: 합성 FAB-REF-1 의 외곽 40 × 30 · 넓이 1200 − 4(4 − π) · 범위 · 공구별 개수 · INCH TZ 2:4 · 가장자리 1.000 mm 기준 미달 · L4 패드 0.05 mm 어긋남 · 면 층 보류 · 층 수 · 적층 합,
단위 없음 · 형식 선언 없음은 묻기 · LZ 자릿수 · 매크로 · 단계 반복 · G74 · 이름으로 층 정하지 않음, STL ASCII · 이진 · 열린 상자, STEP 세 규격, 형식별 한계 표,
시뮬레이션: 경계값 30·ln 4 s · 3.3(1 − e⁻¹) V, 계산 실패 까닭, 출처 없는 기준, 빠진 입력, ngspice 없으면 실행 불가, 주소: 미리보기 저장 안 함 · 기록 한 번만 · 다시 확인 · 지워짐 · 권한 · 비공개 과제 ·
제조 파일 내부 좌표 비공개 · 재실행 지문 같음), `npx tsc --noEmit`, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`.
전체 pytest 결과는 PR 본문과 CI 를 따른다(`watchdog` 은 이 작업의 설치 허락 범위 밖이라 로컬에서는 가짜 모듈(커밋 안 함)로 모아 돌렸다).

미검증: 실제 보드 Gerber · 드릴(합성 FAB-REF-1 만), 실제 기구 형상, 실제 브라우저의 고르개 · 표 · 파일 고르기 · 휴대폰 폭(이 작업 환경에 브라우저 확인 없음), 운영 서버.
범위 밖: STEP 형상 계산 · CAD 커널, 조리개 매크로 · 단계 반복 · 라우팅 해석, DRC · DFM · 임피던스, 회전 삽입 · 변형 · 공구 접근 경로, 두 입력 동시 시뮬레이션 · ngspice 범위 실행, 제조 파일 저장 · 판본 연결.
다음 행동: 배포 뒤 합성 과제의 정밀 검사 탭에서 벽 두 개와 블록을 등록해 「조립 경로」 미리보기의 처음 닿는 곳을 보고, 만든 도구에서 내보낸 합성 보드 Gerber 한 벌을 「제조 파일」로 읽어 읽지 않은 명령 목록을 본다.

## Platform 4.98.0 · Engine 4.34.0 · 펌웨어 근거 사슬 · 자연어 조건표 초안 · 검증 템플릿 · Claude Code · 879cf07(#183) 위 · claude/platform-18-fw-evidence-chain

RD-AX 5.0 통합설계안 v1.2 작업 단위 18(14.4 · 24.5 · 19.3, 지능개선안 6.1 · 6.2, 통합개발기준 4장 18행 · S17 HEX 행). [ADR 100](adr/100-fw-evidence-chain-and-bench-templates.md).
번호는 main(#183, 4.97.0 · Engine 4.33.0 · ADR 099) 다음이다. P1 병합 순서(15 → 16 → 19 → 17 → 18)에서 마지막이라 병합할 때 Platform · Engine · ADR 번호를 다시 맞추고 dist 를 다시 빌드한다.
완료 조건은 「보드 또는 기구 한 종류」라 보드(펌웨어)를 골랐다. 기구 템플릿은 하지 않았다(ADR 100 재검토 조건).
새 모듈 `core/fw_chain.py`(근거 사슬 · 한 줄 판정 · 재현 근거 · 자연어 초안 · 템플릿 저장소), `core/fw_chain_routes.py`(주소). 고친 곳: `core/copilot_target.py`(`fw_hex` 재조회), `core/copilot_surfaces.py`(펌웨어 선택 종류),
`core/api_server.py`(설치 두 줄). 화면: `components/fw/FwChain.tsx`(시험 근거), `lib/fwChain.ts`, `components/fw/FwMake.tsx`(하고 싶은 동작 칸), `FwBuildPanel.tsx` 한 줄, `api/client.ts`, `styles/fw-make.css`.

자동: `tests/test_platform_4980_fw_chain.py` 19건 — 합성 시험판 하나로 전 과정 재현(글 → 초안 → 조건표 → 호스트 gcc 필수 시험 → 대상 빌드(대역) → HEX 검사 → 기록 후보 → 승인 전 S17 문장 · 코파일럿 재조회 →
팀장 승인 → 모의 Connect 기록 검증 → 실물 동작 → 다른 판본 시료 · 팀장 전용 결과 제외 → 합격 판정용 통과로 전 과정 확인 → 템플릿 저장(권한 · 판본/HEX/시료 없음 · 출처 분리 · 중복) →
새 보드 적용(핀 대조 전 · 기존 보드 409 · 같은 시험 번호 건너뜀 · 핀 대조 전 만들기 멈춤)), 다른 과제 적용의 작업안 · 볼 수 없는 출처 비움, 새 조건표와 다시 볼 시험, 올린 HEX 의 빈 근거 · 템플릿 거절,
권한, 자연어 초안(계획안 예시 · 14.4 시나리오 · 후보 둘이면 질문 · 별도 구현 검토 6종 · 문장별 분리), 한 줄 판정 · 시험 건수 순수 함수, 화면 낱말 · 패널 정적 검사.
기존 `tests/test_platform_4290_changes.py`(템플릿 저장 · 적용은 기록, 초안은 미리 보기로 분류) 갱신. `npx tsc --noEmit`, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 보드(OpenOCD · GD-Link 기록 시험이 아직 없음, ADR 065), 실제 Arm GCC 대상 빌드(이 환경과 CI 에 없어 `build_gcc` 만 대역), 실제 계측 파일, 실제 브라우저 화면(이 환경에 브라우저 없음), 운영 서버.
범위 밖: 기구 템플릿 · 기구 시험 사슬, 자연어 초안의 모델 보조, 기판(칩 고유 번호)별 사슬 나누기, 외부 C# 기록기 결과 연결(단위 21).
다음 행동: 실물 보드 한 대 기록 시험이 끝나면 그 보드에서 「시험 근거」가 여덟 단계 모두 확인으로 바뀌는지 보고, 팀장 계정으로 검증 템플릿을 남긴 뒤 새 보드 이름으로 적용해 핀 대조 전 · 작업안이 생기는지 본다.
## Platform 4.97.0 · Engine 4.33.0 · 추가 과제 탭과 정밀 설계 검사 시범 · Claude Code · c7b40f2(#184) 위 · claude/platform-17-solid-check

RD-AX 5.0 통합설계안 v1.2 작업 단위 17(14.3 정적 3D 겹침 · 최소 거리, 18.1 정밀 CAD 범위), 통합개발기준 4장 17행(개선안 6.2 기구 · PCB). [ADR 099](adr/099-solid-check-pilot.md).
13 · 14 · 15 · 16 · 19 병합 뒤 main(c7b40f2, 4.96.0 · Engine 4.32.0 · ADR 098) 위로 옮기고 다음 번호를 썼다. 18 이 뒤에 병합한다.
새 모듈 `core/solid_check.py`(유효성 · 후보 좁히기 · 체적 · 거리 · 깊이 · 판정 · 보고서 · 저장 · 재검사), `core/solid_routes.py`(주소). 화면: `components/SolidCheckPanel.tsx`, `api/solids.ts`, `styles/solid.css`.
공유 파일은 작게 바꿨다: `api_server.py`(설치 한 곳), `copilot_surfaces.py`(탭 한 줄), `copilot_target.py`(선택 종류 하나), `lib/copilotSurfaces.ts`, `ProjectWorkspace.tsx`(탭 · 패널), `main.tsx`, `test_platform_4880_screen_ax.py`(탭 수 15).

자동: `tests/test_platform_4970_solid_check.py`(등록 쌍 대조표 16건: 상자 겹침 100 mm³ · 원기둥 활꼴 · 원기둥 전부 안 · 45도 마름모 반쪽 · 위아래 · 옆면 · 꼭짓점 접촉 · 대각선 틈 5 ·
원기둥 거리 5 · 여유 충족 0.70 · 명목 · 공차 미달 · 경계 · 공차 안 겹침 · 공차 끝 접촉 가능 · 좌표계 확인 전, 순서 바꿔도 같음, 형상 오류 7종 · 계산 불가 4종, 지문,
해석식과 독립 격자 표본의 체적 대조 3건, 후보 제외 · 보고서 · 요약 문장, 단일 목록의 새 탭, 주소: 등록 · 미리보기(저장 안 함) · 기록 한 번만 · 이름만 바뀌면 유효 ·
낡은 판 409 · 동료 변경 → 다시 확인 → 재검사에서 판정 거둠 · 두 번 재검사 409 · 삭제 → 지워짐 · 재검사 400, 권한 · 비공개 과제, 코파일럿 재조회 · 한계 문장 · 사라진 기록),
`test_platform_4880_screen_ax.py` · `test_platform_4930_planar_review.py`, `npx tsc --noEmit`, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`.
전체 pytest 결과는 PR 본문과 CI 를 따른다(`watchdog` 이 필요한 파일은 이 작업의 설치 허락 범위 밖이라 로컬에서 빼고 돌렸다).

미검증: 실제 기구 · 보드 형상(합성 솔리드만 씀), 실제 브라우저의 그림 · 표 · 휴대폰 폭(이 작업 환경에 브라우저 확인 없음), 운영 서버.
범위 밖: STEP 파일 해석(승인된 CAD 도구 · 시험 대상 확인 전, 18.1), X · Y축 회전 · 오목 형상 · 곡면, 조립 경로 · 단면 저장, 기준 항목 · 설계함에서 솔리드 후보 제안.
다음 행동: 배포 뒤 합성 과제에서 직육면체 두 개와 원기둥 하나를 등록해 「미리보기」의 판정 · 그림을 보고, 한 솔리드를 옮긴 뒤 기록이 「다시 확인」으로 바뀌는지 본다.

## Platform 4.96.0 · Engine 4.32.0 · 주소록 추천 · 공유 사본 메일 초안 · 공개 범위 확인 · 구매 코드 확인 · Claude Code · main 6724cbd(#187) 위 · claude/platform-19-mail-purchase-drafts

RD-AX 5.0 통합설계안 v1.2 작업 단위 19(15.2 · 15.3 · 7.2 메일 행 · 22.5 · 10.5, 통합개발기준 4장 19 행 · S17 품의 행). [ADR 098](adr/098-mail-purchase-drafts-scope-and-codes.md).
07 · 08 · 13 · 14 · 15 · 16 병합본(main 6724cbd, Platform 4.95.0 · Engine 4.31.0 · ADR 097) 위로 옮겨 다음 번호(4.96.0 · 4.32.0 · ADR 098)를 매겼다. 다음은 17(#183)이다.
새 모듈 `core/mail_scope.py`(받는 사람 판정 · 확인 지문 · 막힘 · 초성 · 사본 메일 본문, 순수 함수), `core/mail_scope_routes.py`(사본 → 메일 초안 · 확인표 주소).
고친 곳: `mail_client.py`(`scope_json` 열 · 사본 초안 · 첨부 범위 표시 유지 · 발송 직전 범위 대조 · 주소록 초성 · 동명이인 · 역할), `api_server.py`(설치 · 생성 가지 · 발송 인자 · 409 한 곳),
`erp_purchase.py`(`code_check`), `erp_routes.py`(코드 확인 주소 · 이카운트 입력 전 코드 확인). 화면: `MailDraftModal.tsx` · `RecipientInput.tsx` · `PurchasePanel.tsx` · `MyRoomsPage.tsx` · `api/client.ts` · `lib/purchase.ts`.

자동: `tests/test_platform_4960_mail_purchase_drafts.py`(초성 · 한 글자 초성 제외, 범위 판정 다섯 종류 · 지문이 받는 사람 · 첨부 변경에 바뀜, 비공개 과제 · 철회 사본은 확인으로 못 풂,
구매 코드 줄별 대조 · 거래처 이름 후보만 · 다른 거래처 · 쓰지 않는 창고 · 확인 뒤 창고 변경 시 낡음 · 1:N 품목은 골라야 함 · 살 것이 없으면 확인 없음,
API: 사본 → 메일 초안의 본문 · 첨부(가린 그림 한 장) · 개인방 번호 없음 · 이어 쓰기 · 남의 초안 확인표 404, 범위 밖 받는 사람 409 → 바뀐 확인 거절 → 새 확인으로 발송(가짜 SMTP),
범위 안이면 그대로 발송 · 첨부 빼고 다시 넣기, 비공개 전환 · 작성자 권한 상실 · 철회 사본 차단, 볼 수 없는 사본으로 초안 만들기 404, 주소록 초성 · 동명이인 2명 · 팀장 역할,
코드 확인: 남은 줄 409 · 바뀐 지문 409 · 확인 · 창고 변경 시 낡음), 고친 `test_engine_4220_erp_purchase.py`(거래처 대응표 · 코드 확인 전 이카운트 입력 409),
`test_platform_4290_changes.py`(코드 확인 주소를 구매 묶음에 추가), `npx tsc --noEmit`, `npm run build`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 회사 메일 서버로의 발송(가짜 SMTP 만), 실제 주소록(IMAP 동기화)의 초성 검색, 실제 브라우저의 메일 창 · 구매 코드 카드 표시(이 환경에 브라우저 확인 없음),
실제 회사 ERP 대응표 · 이카운트 거래처 이름 표기(법인 꼬리말 외의 표기 차이), 운영 서버. 이카운트 쓰기는 꺼진 그대로다.
범위 밖: 과제 산출물 · 설계함 자료를 메일 첨부로 고르기(공개 범위 기록 없음), 발송 뒤 과제에 「발송 결과 · 다음 확인일」 잇기(15.2 마지막 문장), 품의서를 결재자에게 메일로 보내기(상신은 이카운트).
다음 행동: 배포 뒤 내 방에서 팀에 보낸 사본의 「메일 초안」을 눌러 본문 · 그림 한 장을 확인하고, 받는 사람에 외부 주소를 넣어 범위 밖 확인 창이 뜨는지 본다(보내지 않아도 확인표는 보인다).
구매 건에서 거래처 · 창고를 고른 뒤 「구매 코드 확인」 카드가 모두 「대응표와 맞음」인지 본다.
## Platform 4.95.0 · Slack 후속 질문 · 검토안 · 기존 승인 동기화 · Claude Code · 1412018(#185) 위 · claude/platform-16-slack-sync

RD-AX 5.0 통합설계안 v1.2 작업 단위 16(P1, 6.3 · 10.4 · 10.5 · 22.3), 통합개발기준 4장 16행 · S12 · C3. [ADR 097](adr/097-slack-followup-and-decision-once.md).
08(#179) 브랜치 위에서 만들고, 15(#185, 4.94.0 · ADR 096) 병합 뒤 main 으로 옮겼다. 화면 변경이 없어 dist 는 그대로다.
새 모듈 `core/decision_once.py`(결정 기록 · 문장 · 게이트 · 병목 도우미), `core/slack_followup.py`(후속 질문 분류 · 변경 이력 읽기 · 문장).
고친 곳: `engine.resume(expect_run_id=)` · `_set_gate`(표식 · 실행 번호), `api_server`(게이트 승인 · 수정 요청 잡기, 병목 해소 · PATCH 의 한 번 해소, `main_loop`),
`bottlenecks.resolve_once`, `personal_notices.cancel_ref` · 종류 `proposal`, `slack_actions`(단추 표식 · 상태 번호, 제안 DM), `proposals.listeners` · `proposer_of`, `proposal_routes`(알림 연결),
`adapters/slack_actions.py`(게이트 잡기 · 병목 · 협조 대조 · 제안 결정), `adapters/slack_app.py`(과제 스레드 승인 · 병목 단추 판정), `adapters/slack_lookup.py`(후속 질문).

**동작 변경:** 과제 스레드의 승인 · 수정 요청 · 병목 해소 단추는 연결된 AX 계정과 권한이 있어야 쓴다. 이미 해소된 병목의 다시 해소와 끝난 게이트의 다시 승인은 409(`already_decided`)다.

자동: `tests/test_platform_4950_slack_sync.py` 32건(결정 기록 한 번 · 놓기 · 멈춘 기록 이어받기, 게이트 표식과 DM 단추, 웹 → DM · DM → 웹 · 동시 잡기 · 연속 클릭,
바뀐 게이트에 옛 단추 적용 안 함(DM · 웹 run_id), 잠금 안 재대조, 차단 시 놓기, 과제 스레드 계정 · 권한 · 연속 클릭, 병목 웹 · DM 한 번 해소와 변경 이력 1건,
조용한 시간 대기 DM 취소, 협조 요청 늦은 단추, 제안 DM 대상(제안자 제외) · 검토 맡기 뒤 결정 단추 · 늦은 단추 · 웹 채택 뒤 DM 고침 · 결정 기록 중복 없음,
Slack 반영 거절 · 보완 요청 제안자 알림 본문 없음 · 비공개 과제 제안 결정 거절, 후속 질문 분류 13종 · 변경 이력 답 · 과제 생성 없음 · 해소 단추 담당 · 팀장만 · 해소 없음 ·
내가 결정할 일 권한별 · 볼 수 없는 과제 숨김), 고친 `test_platform_4450_slack_actions.py`(협조 요청 단추의 상태 번호).
`watchdog` 은 설치 허락 범위 밖이라 로컬에서는 가짜 모듈(커밋 안 함)로 모아 돌렸다. 전체 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 Slack 워크스페이스(모든 Slack 호출은 가짜), 실제 두 사람이 웹 · Slack 에서 동시에 누른 경우의 운영 서버 동작, 임시 메시지(ephemeral) 단추의 실제 전달,
실제 브라우저 화면(화면 코드는 바꾸지 않았다). 범위 밖: 승인된 채널의 제한 공개(18.1, 허용 채널 · 공개용 축약 미정), 웹 화면이 게이트 번호를 보내는 일, 과제 별칭 표.
다음 행동: 배포 뒤 합성 과제로 승인 대기를 하나 만들고 DM [승인]과 웹 [승인]을 잇달아 눌러 한 번만 실행되는지, 늦은 쪽에 「이미 처리된 결정」이 보이는지 본다.
Slack 에 「내가 처리할 거 있어?」「막힌 것 해소해 줘」를 물어 본인에게만 답이 오는지 본다.

## Platform 4.87.0 · 기존 과제의 반영 위치 · 승인 · 결과 회신 · Claude Code · 492340a(#172) 위 · claude/platform-08-proposals
## Platform 4.94.0 · Engine 4.31.0 · 주간보고 · 캘린더 · 협조 요청의 결과 연결 · Claude Code · 56d42b2(#181) 위 · claude/platform-15-weekly-links

RD-AX 5.0 통합설계안 v1.2 작업 단위 15(15.1 · 15.2 · 18.1), 통합개발기준 4장 15행(개선안 6.3) · S07 · S17(보고 행) · C1. [ADR 096](adr/096-weekly-report-links.md).
P1 첫 단위다. main 56d42b2(#181, Platform 4.93.0 · Engine 4.30.0 · ADR 095)를 합쳐 다음 번호 Platform 4.94.0 · Engine 4.31.0 · ADR 096 을 썼다.
08(#179)이 main 에 들어와 제안 시험은 실제 `ProposalStore` 표로 돈다.
새 모듈 `core/weekly_links.py`(제안 · 협조 · 일정 근거, 줄 분류, 점검 · 옮기기, 시범 지표). 고친 곳: `weekly_evidence.py`(`contribution` · `support`), `weekly_writer.py`(지시 두 줄),
`weekly_flow.py`(초안 화면의 지원 요청 · 처음 본 시각, 제출 때 지표), `engine.py`(한 줄), `api_server.py`(주소 둘 · 응답 칸 둘), `morning_desk.py`(칩), `copilot_surfaces.py`(주석),
화면 `components/WeeklyDraftCard.tsx`, `api/client.ts`.

자동: `tests/test_platform_4940_weekly_links.py`(협조 요청: 요청 보냄 · 상대 완료 분리 · 지원 요청 후보 · 다음 주 기한 · 연결 안 된 과제 제외, 일정: 연결 과제의 다음 주 확정만 · 취소 제외,
제안: 제안 · 결정 · 검토 기여 · 채택은 반영 전 · 변경 번호 없는 반영은 완료 아님, 작성 검증: 남이 한 일의 「완료」는 확인으로, S17: 근거로 답하는 문장 · 점검은 바꾸지 않음 ·
고른 줄만 옮김 · 다른 과제 그대로 · 옛 판본 거절 · 진행 중 줄 · 기록 못 찾은 줄, S07: 제출 뒤 옮기기 없음 · 칩 닫힘, 끝난 요청이 남은 줄 알림(자동 삭제 없음),
시범 지표: 다시 쓴 줄 · 과장 줄 · 팀 합계에 이름 없음, 완료 조건: 등록 양식 → 목요일 웹 점검 · 옮기기 · 제출 → 금요일 취합에 제출본만),
기존 주간보고 시험 8묶음, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다
(`watchdog` 이 필요한 시험 파일은 이 작업의 설치 허락 범위 밖이라 로컬에서 모으지 못했다).

미검증: 실제 등록 양식 · 실제 팀원 계정으로 한 주를 완주한 기록(개선안 6.3 의 시범), 실제 모델이 `contribution` 지시를 지키는지, 08 병합 뒤 실제 제안 표에서 사건 이름 일치,
실제 브라우저 화면(PC · 휴대폰, 이 환경에 브라우저 확인 없음), Slack 창의 점검(웹만 붙였다), 운영 서버.
범위 밖: Slack 모달의 「이대로 진행해도 돼?」, 양식의 지원 요청 칸, 메일 발송 결과 연결(단위 19), 개인 이력 학습(단위 24).
다음 행동: 배포 뒤 목요일에 가상 과제 하나로 초안 카드의 「이대로 진행해도 돼?」를 눌러 답 · 변경 전후가 보이는지, 옮긴 뒤 제출하고 금요일 취합에 그 문장만 들어가는지, 취합 화면의 시범 합계를 본다.
## Platform 4.93.0 · 운영 전환 · 사용자 복구 · 측정 · Claude Code · 879cf07(#183) 위 · claude/platform-14-rollout

RD-AX 5.0 통합설계안 v1.2 작업 단위 14(16.3 · 16.4 · 17.1 · 17.2 · 30.3, 통합개발기준 4장 14 행 · 2.9 · 2.13 · C4 · C5). [ADR 095](adr/095-rollout-recovery-and-measurement.md).
07 · 08 · 13 이 먼저 병합되어 그 위로 옮겼다(Platform 4.93.0 · Engine 4.30.0 유지 · ADR 095). 13 의 평면 검토 기록 · 재검사 · 결정은 「평면 검토 기록」 스위치로 묶었다(평면 보기는 읽기라 그대로).
새 모듈 `core/rollout.py`(스위치 · 징후 · 화면 세대) · `core/rollout_routes.py`(관문 · 주소) · `core/rollout_metrics.py` · `core/rollout_audit.py`,
화면 `components/RolloutNotice.tsx`(안내 띠 · 화면 세대 고르기) · `components/RolloutAdmin.tsx` · `lib/rollout.ts` · `api/rollout.ts`.
06 · 07 · 08 · 10 · 12 의 쓰기 주소는 정규식으로 미리 묶어 그 파일을 건드리지 않았다. 병합 뒤 주소가 바뀌었으면 `SWITCHES` 의 정규식만 맞춘다.

자동: `tests/test_platform_4930_rollout.py`(기본 on · 이유 필수 · 쓰기만 막고 읽기 · 예외 길 통과 · 시범 명단 · 환경 변수 우선 · 징후는 그 경로만 ·
화면 세대 선택과 강제 · 작업 관문이 아무것도 안 적음 · 관리 주소 권한 · 새 대화 보존(멈춤 → 423 과 보낸 내용 · 읽기 유지 · 다시 켜면 그대로) ·
시범 명단 밖 차단 · 이전 화면 복귀와 자료 그대로 · 임시 대화 보관과 같은 번호 한 방 · 새 작업 맡기기 멈춤이 대화 줄 전에 돌려줌 · 자동 개입만 멈춤 ·
개인화 멈춤(S13) · 징후 주소 · 측정에 글 · 사람 없음과 작은 표본 · 결과당 토큰 산출 불가 · 평가 기록 연결 · 이전 과제 열람 점검과 전후 대조 · Slack 조회 멈춤 한 줄),
`test_platform_4290_changes`(새 저장 주소 분류). `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
이 작업 환경에는 watchdog 이 없어 Slack 시험(test_v09 를 쓰는 묶음)은 CI 에서만 돈다.

미검증: 실제 브라우저로 안내 띠 · 이전 화면 · [개인방에 보관] · 관리 화면을 본 적 없다(이 환경에 Chromium 이 없다). 실제 Slack, 운영 서버, 실제 운영 DB 의 이전 과제 점검,
여러 프로세스가 같은 DB 를 볼 때 스위치 캐시(3초). 06 · 07 · 08 · 10 · 12 병합 후의 실제 주소 대조.
범위 밖: 징후 자동 탐지, 돌려받은 draft 를 각 화면 입력칸에 다시 채우기, 「연결 전」 지표(07 · 08 · 02/03 · 12 · 15 기록과 잇기), 실무 관찰(2.9 ⑤), 운영 배포.
다음 행동: 배포 뒤 관리 화면에서 「개인방 쓰기」를 시범 명단만으로 바꿔 명단 밖 계정이 읽기만 되는지 보고, 다시 모두 사용으로 돌린다. 「과제 열람 점검」을 한 번 돌려 열리지 않는 과제가 없는지 본다.

## Platform 4.92.0 · Engine 4.30.0 · P17 비교와 평면 검토 한 건 연결 · Claude Code · f88919c(#179) 위 · claude/platform-13-p17-planar

RD-AX 5.0 통합설계안 v1.2 작업 단위 13(14.1 ④–⑥ · 14.2 · 14.3 · 24.1, 통합개발기준 4장 13행 S05 · S09 · S10 · S18). [ADR 094](adr/094-p17-compare-planar-review.md).
단위 10(#177) 브랜치 위에서 만들고 06 · 07 · 08 병합 뒤 main(f88919c) 으로 옮겼다. 다음은 14(#181)다.
번호는 main(4.91.0 · Engine 4.29.0 · ADR 093) 다음인 Platform 4.92.0 · Engine 4.30.0 · ADR 094 다.
새 모듈 `core/planar_review.py`(계산 · 기록 · 재검사 · 결정 · 코파일럿 글) · `core/planar_routes.py`(주소 `/api/projects/{id}/planar/...`), 화면 `components/baseline/PlanarReview.tsx` · `api/planar.ts` · `styles/planar.css`.
바꾼 공유 파일: `core/baselines.py`(선택 칸 여섯), `core/api_server.py`, `core/copilot_target.py` · `core/copilot_surfaces.py`(선택 종류 `planar`), `core/senior_review.py`(S18), `core/ax_eval/subjects.py`,
`components/BaselinePanel.tsx`, `pages/ProjectWorkspace.tsx`(`?planar=`), `main.tsx`.

자동: `tests/test_platform_4920_planar_review.py` 9건(14.3 수치와 고정 자료 일치 · 정렬안 +0.40 · 공차/출처/좌표 확인 없으면 명목까지 · 경계 미판정 · 읽은 칸만 재검사(단가 · 다른 축 유지, 파일 교체 확인 필요, 삭제 노출 중지) ·
지난 결정 승계 0 · 차이 행 → 검토 위치 → 기록 → 동료 수정 → 다시 확인 → 재검사 2회와 거둠 문구 · 같은 요청 번호 한 번 · 결정 기록과 다른 폭 재계산 · 권한 · 비공개 과제 · 팀장 전용 가림 ·
코파일럿 선택 재조회와 선임 검토 계산 · 평가 세트 S18 통과), 기존 `test_engine_4280_ax_eval` · `test_platform_4880_screen_ax`.
`npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다(watchdog 이 필요한 시험은 이 환경에서 모으지 못해 CI 에 맡김).

미검증: 실제 브라우저 화면(이 환경에 Chromium 이 없다), 실제 보드 · 하우징 자료의 좌표 · 폭, 두 사람이 동시에 재검사하는 흐름(한 번만 잇는 조건은 단위 시험만), 운영 서버.
범위 밖: 정렬안을 기준판에 반영(단위 08 의 제안으로), 설계함 DXF 에서 중심 · 폭 자동 제안, 회전 · 곡선 개구 · Z · 벽 두께(단위 17), Slack · 주간보고 상태 문구(14.1 ⑧).
다음 행동: 배포 뒤 합성 과제에서 승인판 → 작업안(J2 X +1.20)을 만들어 「평면 검토」 → 기록 → H02 중심을 고친 뒤 행에 「다시 확인」이 뜨는지, 재검사에서 정렬안이 +0.40 인지 본다.
## Platform 4.91.0 · 기존 과제의 반영 위치 · 승인 · 결과 회신 · Claude Code · ce11fbb(#180) 위 · claude/platform-08-proposals

RD-AX 5.0 통합설계안 v1.2 작업 단위 08(5.1 · 5.3 · 5.5 · 13.1 · 13.2 · 13.4 · 17장, 통합개발기준 2.2 9단계 · 2.7 · S06). [ADR 093](adr/093-proposals-apply-and-return.md).
새 모듈 `core/proposals.py`(제안 · 반영 위치 · 상태 전환 · 반영 직전 재확인 · 변경 번호 · 회신함 · 학습 신호), `core/proposal_routes.py`(주소),
화면 `components/ProposalPanel.tsx`(과제 「검토할 제안」 탭) · `components/RoomProposals.tsx`(개인방 「보낸 제안의 결과」) · `api/proposals.ts` · `lib/proposals.ts` · `styles/proposals.css`.
공유 파일은 작게 바꿨다: `core/baselines.py`(`put_item` 이 변경 번호를 돌려줌), `core/api_server.py`(설치 세 줄), `ProjectWorkspace.tsx`(탭 한 줄), `MyRoomsPage.tsx`(카드 한 줄), `main.tsx`(스타일 한 줄).

07(#180) 위에 얹었다: `core/me_share.py` 의 `DEST_KINDS` 에 project, `_commit_project`(공유 사본 · `ProposalStore.receive_in` · 전달 기록 한 거래), `origin_of`, 보낸 사본 목록의 PRP 상태, 과제 제안 철회.
`core/me_share_routes.py` build() 의 과제 분기(반영 위치 · 바꿀 칸은 서버가 다시 읽음, 미리보기에 반영 위치 후보 · 비슷한 열린 제안), `ShareSheet.tsx` 받는 곳 「진행 과제」.

자동: `tests/test_platform_4910_proposals.py` 24건(거래 안 접수 포함) · `tests/test_platform_4910_share_to_project.py` 3건(개인방 → 과제 제안 → 반영 → 검증 → 원래 방 인용 문장, 방에서 철회, 받는 곳 단계 · 대상 확인),(같은 요청 번호 · 다른 내용 거절 · 이전 값은 서버가 읽음 · 반영 위치 정확 일치 · 두 보드면 보드부터 · 문장만 비슷하면 고르지 않음 · 최대 3 ·
다른 과제 제외 · 한 건 완주와 원래 방 회신(접수 · 결정 · 생성 · 사용 · 검증, 인용 문장에 변경 번호 · 판 · 바뀐 값) · 반영 직전 재확인과 세 값 · 다른 칸 변경은 통과 · 승인판 쓰기 없음 ·
이미 같은 값 · 변경 번호 붙이기의 여섯 거절과 재사용 거절 · 늦은 단추 · 보완 사본 보존 · 보류 · 반려 사유 · 철회 · 일부 채택 · 합치기와 기여자 회신 · 정정 · 권한 잃은 제안자 · 학습 신호 본문 없음 ·
변경 이력 · 주소 흐름(팀 화면에 방 · 계정 번호 없음, 팀원 채택 403, 검토자에게 회신함 없음) · 비공개 과제), 기존 `tests/test_engine_4140_baselines.py`,
`npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 브라우저 화면(이 작업 환경에 Chromium 이 없다), 두 사람이 같은 제안을 동시에 누르는 화면, 실제 팀원 문장에서의 반영 위치 적중, 운영 서버.
범위 밖: 기존 제안에 근거 추가(과제 목적지의 「붙이기」), 의미 유사도 보조(5.3 ⑤), 기획 본문 · 주간보고 문단의 바로 반영(지금은 변경 번호 붙이기), Slack 에서의 제안 결정(16).
다음 행동: 배포 뒤 합성 과제(진행 단계)에서 개인방 답 한 건을 「팀에 제안 → 진행 과제」로 보내고, 접수 → 채택 → 반영 → 검증까지 눌러
개인방에 인용 문장이 오는지 본다.

## Platform 4.90.0 · 팀에 제안: 공유 사본 · 아이디어방 · 간단한 중복 대조 · Claude Code · 06(#178, 1b7eaeb) + main(e5e3cb0, #177) 위 · claude/platform-07-share-snapshot

RD-AX 5.0 통합설계안 v1.2 작업 단위 07(5.1 · 5.2 · 5.3 · 5.5 · 12.1 · 13.1 · 13.2, 통합개발기준 4장 07 행). [ADR 092](adr/092-share-snapshot-idea-room.md).
가번호: 병합 순서 #177(10) · #178(06, Platform 4.89.0 · ADR 091) 다음 번호다. 06 이 먼저 병합돼야 하고, 순서가 바뀌거나 겹치면 뒤에 병합하는 쪽이 다시 맞춘다.
새 모듈 `core/me_share.py`(문장 대조 · 그림 영역 사본 · 보내기 전 검사 · 중복 대조 · 저장소), `core/me_share_routes.py`(주소), `core/api_server.py` 설치 한 줄.
표: `share_snapshots`(팀 사본, 개인방 번호 없음) · `me_handoffs`(본인 전달 기록) · `me_handoff_previews`, 아이디어방 `idea_notes` 에 `snapshot_id` · `parent_note_id` · `withdrawn_at` 열.
화면: `components/ShareSheet.tsx`, `lib/share.ts`, `api/rooms.ts`(`meShare`), `MyRoomsPage.tsx`(답 아래 「팀에 제안」 · 사본 번호 · 철회 · 삭제 확인 건수), `IdeaRoomPanel.tsx`(S-n 표시 · 붙임 · 철회), `rooms.css`, `api/client.ts`(IdeaNote 열 3개).
단위 08 이 이어 쓸 자리는 ADR 092 「08 이 이어 쓸 자리」.

자동: `tests/test_platform_4900_share_snapshot.py`(발화에 없는 문장 거절 · 문장 나누기 · 비밀값 · 사적 링크 · 다른 과제 이름 · 연락처 · 네 줄의 수치 · 성향 ·
중복 후보는 같이 쓴 낱말 · 그림 영역만 남고 가린 곳 칠함 · API: 표시한 영역 · 고른 문장만 동료 아이디어방에 도달, 고르지 않은 문장 · 기억 · 개인방 번호 없음, 확인 번호 · 한 번 접수 ·
남의 방 · 남의 사본 404 · 강조 문구 막기와 연락처 허용 · 새 미리보기가 이전 확인을 만료 · 비슷한 의견에 붙이기 · 철회와 방 삭제 뒤 팀 사본 유지 · 정식 과제로는 안 보냄),
고친 `test_platform_4290_changes.py`(보내기 · 철회는 의견 이력, 미리보기는 본인만). `npm run build`, `lint:design`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 브라우저에서 그림 영역 끌기 · 가릴 곳 칠하기(이 환경에 Chromium 없음), 휴대폰 아래 시트의 끌기, 실제 계정 두 명 사이의 도달, 운영 서버.
하지 않은 것: 새 아이디어방 개설(권한 있는 사람의 새 아이디어), 원본 그림 선택 전송, 모델로 다섯 칸 초안 쓰기, 정식 과제 검토 요청(08).
다음 행동: 06 병합 뒤 이 PR 을 다시 맞추고, 배포 뒤 두 계정으로 개인방 답 한 건을 「팀에 제안」 → 동료 계정의 아이디어방에서 표시한 영역 · 고른 문장만 보이는지 본다.

## Platform 4.89.0 · 개인방 그림 · PDF · 표 입력과 모델 경로 선택 · Claude Code · e5e3cb0(#177) 위 · claude/platform-06-personal-attachments

RD-AX 5.0 통합설계안 v1.2 작업 단위 06(4.2 · 4.3 · 4.4 · 11.3 · 11.4 · 11.6, 통합개발기준 2.4 · 4장 06 행). [ADR 091](adr/091-personal-assets-and-model-route.md).
번호는 main(#177, 4.88.0 · ADR 090) 다음 번호다. 같은 차수(10 · 12 · 23)나 열린 PR 과 번호가 겹치면 뒤에 병합하는 쪽이 다시 맞춘다.
새 모듈 `core/me_assets.py`(저장 · 형식별 읽기 · 읽은 범위 · 보낼 자료 묶기), `core/me_ai_route.py`(경로 판정 · 복구 문장, 순수 함수), `core/me_asset_routes.py`(주소 · 보내기 전 선택),
`connect_jobs.route_status`(PC · 모델별 허용 · 로그인 · 한도 사실 조회, 요청 없음). 고친 곳: `me_rooms.py`(방 경로 · 팀 동의 열, 질문 자료 · 답 참조 기록, 자료 빼고 다시, 삭제 연동),
`me_room_routes.py`(답 생성기의 경로 선택 · 단계 · 복구). 화면: `components/RoomAttach.tsx`, `lib/assets.ts`, `api/rooms.ts`, `MyRoomsPage.tsx`, `rooms.css`, `App.tsx` 한 줄(내 AI 연결로 이동).

**동작 변경:** 개인방 기본 경로가 팀 Fast 에서 내 연결로 바뀌었다(4.4). 연결이 없으면 답 대신 복구 안내가 보인다. 05 시험은 가짜 내 연결(`tests/personal_route.py`)을 쓰도록 고쳤다.

자동: `tests/test_platform_4890_personal_assets.py`(표 「3열 12행」 · 빈 칸 보존 · PDF 읽은 쪽 · 글자 없는 쪽 · XLSX 숨김 시트 제외 · 그림 표시본 · 공학 원본 이름만 · 옛 형식 실패 ·
형식 · 크기 · 내용 검사 · 본인 자료만 · 실패 파일 새 판 · 방 영구 삭제와 계정 정리 때 파일 삭제 · 11.4 상태표(연결 없음 · PC 미지정 · 해제 · 업데이트 · PC 대기 · 로그인 · 한도 · 사용량 확인 불가) ·
팀 경로 동의 · 고른 모델 없음 · 자료 예산과 이름만 · 지운 자료 · API: 붙여 넣은 표로 질문 → 개인 모델에 읽은 범위 전달 · 이 자료 빼고 다시 · 남의 자료 붙이기 거절 · 그림 409 와 이름만 ·
읽는 중 · 열 수 없음 409 와 빼고 보내기 · 다시 올리기 · PC 꺼짐 즉시 안내(대기 없음, 팀 경로로 안 넘김) · 고른 모델 대신 답한 모델 표시 · 한도 · 빈 답 · 팀 경로 동의와 그림(모의 비전) ·
경로 조회 · 미리보기 · 회사 정책 차단 · 팀 경로 숨김 · 화면 판단 · 브라우저 저장 없음), 고친 `test_platform_4830_personal_rooms.py` · `test_platform_4290_changes.py`,
`npm run build`, `lint:design --strict`, `lint:impeccable`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 허용 계정(개인 GPT · Claude · Gemini 구독)과 실제 PC Connect 로 받은 답, 실제 사용량 보고 표시, 실제 브라우저의 끌어 놓기 · 붙여 넣기(이 환경에 Chromium 없음),
운영 서버에서 큰 PDF · 엑셀 읽기 시간, 팀 경로의 실제 비전 모델 답. 그림을 내 PC 의 AI 로 직접 보내는 것은 Connect(C#) 작업이 필요해 하지 않았다.
다음 행동: 배포 뒤 PC 에서 RD-AX Connect 를 켠 계정으로 개인방에 가상 표 · PDF 한 개를 붙여 질문하고 「참조한 자료」의 읽은 범위 · 「답한 경로」를 본다.
Connect 를 끈 채 다시 보내 「PC 대기」 안내와 [다시 답하기]가 보이는지, 그림을 붙였을 때 세 가지 선택이 나오는지 본다.
## Platform 4.88.0 · Engine 4.29.0 · 화면별 AX · 선택 문단 · 범위 고정 · 선임 연구원(B) 읽기 전용 검토 · Claude Code · e3fe756(#176) 위 · claude/platform-10-screen-ax

RD-AX 5.0 통합설계안 v1.2 작업 단위 10(+ 차수 조정안으로 옮긴 B 읽기 전용 검토 핵심), 통합개발기준 2.2 · 2.3 · 2.10 · 2.11 · 4장 10행. [ADR 090](adr/090-screen-ax-and-senior-review.md).
3차(06 · 10 · 12 · 23) 병렬이다. 05(#174) · 웹 반응성(#171) · 코파일럿 기억(#169) · 공개 자료 검색(#168) · 09(#172) · 23(#175) · 12(#176)이 먼저 병합되어 그 위로 옮겼다. 12(#176)가 4.87.0 · ADR 089 를 쓰므로 Platform 4.88.0 · Engine 4.29.0 · ADR 090 으로 미리 매겼다. #169 의 지시문 기억 중 개인 기억은 개념 질문(S08)에서 뺀다. 늦게 병합하는 쪽이 다시 매기고 dist 를 다시 빌드한다.
새 모듈 `core/copilot_surfaces.py`(탭 13 · 화면 단일 목록), `core/copilot_target.py`(대상 해석 · 재조회 · 고정), `core/copilot_roles.py`(27.2 규칙), `core/senior_review.py`(B 출력 계약 · 질문 선택 · 자기 정정 · 계산기 3종),
`POST /api/copilot/review`(읽기 전용, 단위 23 평가용). 화면: `lib/copilotSurfaces.ts` · `lib/axSelection.ts` · `components/CopilotAxBar.tsx`, 코파일럿 머리의 역할 · 대상 · 고정 · 역할 선택 줄, 검토 펼침.
공유 파일은 작게 바꿨다: `core/copilot.py`, `core/api_server.py`(주소 하나), `GlobalCopilot.tsx`, `api/client.ts`, `ProjectWorkspace.tsx`(한 줄), `Workspace.tsx`(개요서 문단 표시), `hooks/useConversations.ts`, `styles/instruments.css`.

자동: `tests/test_platform_4880_screen_ax.py`(단일 목록과 화면 탭 · 화면 사본 일치 · 13탭 이동과 권한 · S17 화면별 근거 · 역할 표 12문장 · S08 개인 맥락 제외 · 수동 역할 한 번 ·
개요서 문단 · 계획 단계 재조회와 바뀜 · 사라짐 · 탭 이동 시 선택 버림과 고정 시 유지 · 고정 한 줄 · 볼 수 없는 과제 · 탭의 선택 버림 · 명시 과제와 선택이 어긋나면 먼저 묻기 ·
S02 수치(13.33 · 11.97 · 9.9 · 11.9 · 0.189 · 354.2)와 질문 하나 · 질문 선택 규칙 · S05 철회와 28.3 결과 표 · 30.1 대조 ① 단가만 바뀌면 재검토 없음 · 측정 위치가 다르면 보류 ·
S10 공차 있음 · 없음 · S16 영향 문장만 · 대화 글 수치 읽기 · 대화에서 선택 문단 → B 답과 모델 0회(관측 기록) · S04 고정 중 일정 질문은 A · 지시문의 화면 · 역할 · B 계약 · 검토 주소 권한),
기존 `tests/test_platform_4290_changes.py`(검토 주소를 「읽거나 미리 보기만 함」으로 분류) 갱신, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`.
전체 pytest 결과는 PR 본문과 CI 를 따른다(`watchdog` 이 필요한 파일은 이 작업의 설치 허락 범위 밖이라 로컬에서 빼고 돌렸다).

미검증: 실제 모델 응답(계산기 밖 B 질문에서 출력 계약을 지키는지), 실제 브라우저에서 글 끌어 고르기 · 누르기 선택 · 고정 · 역할 줄 표시(이 작업 환경에 브라우저 확인 없음), 운영 서버.
범위 밖: 설계함 J2 · 시험 대조 · 펌웨어 빌드 선택 대상의 서버 재조회(단위 13 · 18), 주간보고 화면 연결(단위 15), 자율 연구원(C) 실행기(단위 11 의 범위 카드 위), 평가 기록(단위 23), 선제 제안 순위 변경(단위 14 · 24).
다음 행동: 배포 뒤 과제 개요서의 목적 문단을 눌러 「현재 선택」이 뜨는지, 「300mAh면 되겠지?」처럼 물어 선임 연구원 답과 「근거 · 다음 확인」이 보이는지, 고정 뒤 다른 과제로 옮겨 한 줄 표시가 나오는지 본다.

## Platform 4.87.0 · 팀장 전용 결정 · 지원 · 근거 화면 · Claude Code · 8c6de6d(#175) 위 · claude/5.0-12-lead-desk

RD-AX 5.0 통합설계안 v1.2 작업 단위 12(9장 · 12.1 · 18.1 「지원 · 근거 확인과 본인 정정, 직원 자동 점수 없음」), 통합개발기준 C5. [ADR 089](adr/089-lead-desk-decision-support-evidence.md).
3차 병렬(06 · 10 · 12 · 23). 번호는 main(#175, Platform 4.86.0 · Engine 4.28.0 · ADR 087, ADR 088 은 #168) 다음이다. 뒤에 병합하는 쪽이 번호를 다시 맞추고 dist 를 다시 빌드한다.
새 모듈 `core/lead_desk.py`(여는 조건 · 요약 · 팀원 근거 · 지원 약속 · 1:1 메모 · 정정 저장), `core/lead_routes.py`(주소), 화면 `pages/LeadDeskPage.tsx` · `components/MyLeadEvidenceCard.tsx` · `api/lead.ts`.
공유 파일은 작게 바꿨다: `api_server.py`(설치 두 줄 · 업무 성향 응답 세 곳), `rbac.py`(권한 한 줄), `work_profiles.py`(`lead_view` · .md 가중치 줄 제거), `plan_architect.py`(읽기 함수 하나),
`api/client.ts`(`req` 내보내기 · 권한 이름), `AppShell.tsx` · `App.tsx` · `MorePage.tsx` · `MySettingsPage.tsx` 한두 줄, `AdminConsole.tsx`(「제안 반응」 줄 삭제), 변경 이력 시험 목록 두 묶음.

자동: `tests/test_platform_4870_lead_desk.py`(여는 조건: 관리자 권한만 · 권한 없는 팀장 · 미리보기 · 비활성 거절 · 역할 회수 즉시 403, 요약 섹션 순서 · 볼 수 없는 과제 미포함 · 공통 원인 묶음 ·
막힌 단계 · 자료 불충분 · 주간보고 N/M, 팀원 카드에 점수 · 순위 · 활동 문장 · 수락 성향 없음과 이름 순 · 숨은 기여 · 자료 부족 표시, 정정 요청 한 건 · 사유 없는 판단 거절 · 반영 뒤 요약 제외와 근거판 보존,
지원 약속 한 건 · 미응답 유지 · 받는 사람에게 팀장 정보 없음 · 조율 제안 → 내 결정 → 새 기한, 1:1 메모 작성자만, C5 관리 콘솔 응답의 가중치 제거),
기존 `tests/test_platform_4290_changes.py`, `npx tsc --noEmit`, `npm run build`. 이 작업 환경에는 worker 의존성(watchdog 등)이 없어 그 모듈을 읽는 시험 22개 파일은 모으지 못했다. 전체 결과는 CI 를 따른다.

미검증: 실제 팀 자료(실제 과제 · 병목 · 협조 요청)에서 섹션과 건수가 맞는지, 실제 브라우저 화면(PC · 휴대폰), 운영 서버.
범위 밖: 팀장 AX 대화(「이번 주 내가 결정할 일을 영향 순으로」, 단위 10 이후), 세 안 비교(일정 유지 · 검토자 분산 · 범위 조정), 협조 요청 자동 발송, 후임 인계, 여러 팀 소속.
다음 행동: 배포 뒤 팀장 계정으로 「팀 운영」을 열어 실제 과제의 먼저 풀 일과 건수를 보고, 팀원 계정 내 설정에서 근거 하나를 정정 요청해 팀장 판단이 다음 요약에 반영되는지 본다.
## Engine 4.28.0 · AX 평가 세트와 비교 기록 · Claude Code · 492340a(#172) 위 · claude/engine-23-ax-eval

RD-AX 5.0 보조 단위 23(통합개발기준 4.1 · 2.8 · 2.9, 통합설계안 v1.2 17.2 · 26.3 · 30.1 · 30.2). [ADR 087](adr/087-ax-eval-set.md). 3차(06 · 10 · 12 · 23) 병렬이며 엔진 전용이다.
번호는 main(Platform 4.85.0 · Engine 4.27.0) 다음 Engine 4.28.0, ADR 은 비어 있는 087 을 썼다. 먼저 병합되는 PR 이 있으면 다시 매긴다.
새 꾸러미 `core/ax_eval/`(고정 자료 · 장면 묶음 1.0.0 · 판정 · 피험자 · 실행 · 결과표), 새 명령 `scripts/ax_eval.py`. 공유 파일은 `pyproject.toml` 꾸러미 목록 한 줄과 문서뿐이다. 화면 · dist 변경 없음.

자동: `tests/test_engine_4280_ax_eval.py` 20건(S01–S18 · 쌍 조건 · 장면 수치와 고정 자료 계산 일치 · 공차 없으면 공차 수치 없음 · 모르는 기대 항목 거절 ·
모범 응답 전 단계 통과 · 단계별 모의 응답에서 요소마다 바뀐 장면 · 보류만 하면 결론 수정 불통과 · 잘못된 경고 · 접수≠완료 · 노출 · 중지 뒤 반영 ·
기억 끔에도 공식 수치 같음 · 입력 지문 · 정책 변수 고정과 환경 변수 경고 · 다른 모델 거절 · 유료 피험자 두 허용 · CI 거절 · 사람 판정 없으면 결과당 토큰 산출 불가 ·
자동 실패는 사람 맞음으로 뒤집히지 않음 · 판정지 단계 가림 · B 검토 핵심 스텁 연결 · 계약 필드 누락 실패 · 명령 출력).

미검증: 실제 모델 응답(모의 응답만), 작업 단위 10 의 실제 B 검토 핵심(미병합, 스텁으로만 연결 확인), 사람 판정 실행, 운영 서버.
범위 밖: 실무 관찰(2.9 ⑤, 동의한 시범 사용자), 운영 관측과의 연결(단위 14), 추천 순위 비교 계산(단위 24).
다음 행동: 10 병합 뒤 `python scripts/ax_eval.py --subject review_core --stages senior_review --out …` 로 B 장면을 돌리고, 필드 이름이 다르면 `ReviewCoreSubject` 연결부만 맞춘다.
## Platform 4.86.0 · 동시 수정과 영향 경고 · Claude Code · 01b9728(#168) 위 · claude/platform-09-edit-conflict

RD-AX 5.0 통합설계안 v1.2 작업 단위 09(+ 통합개발기준 09 행의 의존 칸 교집합 재검사). [ADR 086](adr/086-concurrent-edits-and-impact.md).
새 모듈 `core/edit_conflict.py`(세 값 대조 `merge` · 409 본문 `detail` · 옛 요청 허용 범위 `legacy_blocked` · 개인 초안 `EditDrafts` · 칸별 저장자 · `context_ref` / `recheck`),
헌장 대조의 공통화(`engine.update_charter_tracked`), 계획 헤더 · 단계의 문단 단위 대조와 저장 시점 판 조건(`PlanStore.update_header/update_stage` 의 `base_values` · `_tx(guard=)`),
기준판 항목의 칸 단위 대조(`BaselineStore.put_item(base=)` · `BaselineEditConflict.linked`), 주소 `/api/me/edit-drafts`,
화면 `components/EditClash.tsx`(세 값 · 내 초안 불러오기), `ArtifactStudio` 목표 양식 · `PlanReviewBoard` 단계 · 헤더 · `baseline/ItemDialog`.

자동: `tests/test_platform_4860_edit_conflict.py`(숫자 · 빈칸 표기 · 세 값 · 고치지 않은 칸 보존 · 합치면 어긋나는 규칙 · 평균 금지 · 옛 요청 범위 · 응답 모양 · S09 위치/단가 · S16 부하 변경 ·
관계 미확인 · 표시만 · 삭제 · 초안 주인별 한 건 · 보관 기간 · 다른 문단 병합과 단계 이동 · 같은 문단 세 값 · 지운 단계 복원 안 함 · 헤더 병합 · 저장 시점 판 조건 · 옛 판 비교 유지 ·
다른 항목 병합 · 같은 항목 다른 칸 병합 · 같은 칸 세 값과 연결된 검사 · 항목 삭제 · 헌장 초안과 남의 초안 비공개 · 헌장 옛 요청 · 계획 주소 · 기준판 주소와 승인 뒤 · 초안 주소),
기존 `test_platform_1210`(응답 모양 변경 반영), `test_v3_phase2_plan_gps`, `test_engine_4140_baselines`, `test_platform_4640_baseline_card`, `test_platform_4290_changes`(초안 주소 분류),
`npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 두 사람이 두 브라우저로 같은 문단을 동시에 저장하는 흐름(이 작업 환경에 Chromium 이 없다), 운영 서버, 여러 프로세스가 같은 DB 에 동시에 쓰는 경우의 판 조건(단위 시험은 한 프로세스).
범위 밖: 주간보고 · 일정 · 부품 목록 편집기의 같은 규칙 적용, 입력 1초 뒤 자동 개인 초안(6.5), 편집 중 표시(15초 갱신 · 45초 만료), AI 작업 결과에 `context_ref` 를 붙여 작업 패널에 「이전 조건」 표시(단위 11 · 13).
다음 행동: 배포 뒤 두 계정으로 같은 과제 계획을 열어 A 는 1단계 목표, B 는 2단계 담당을 저장해 둘 다 남는지, 이어서 같은 목표를 다르게 저장해 세 값 · 내 초안 불러오기가 보이는지 본다.
## Engine 4.27.0 · 공학 논문 · 미국 FDA 검색과 오류 4건 수정 · Claude Code · 4fdd24f(#169) 위 · claude/project-thread-lwpieh

공개 API 도입 검토(2027-01-02 사용자 결정 「오류 수정 + 키 없는 API」). [ADR 088](adr/088-keyless-public-sources.md)(같은 번호를 쓰는 병렬 작업이 여럿이라 비워 둔 번호). Platform 4.85.0 · Connect 0.16.0 유지, 화면 · 표 변경 없음.
새 모듈 `core/public_sources.py`, 바꾼 곳 `mcp_servers/web_search_server.py` · `core/mcp_client.py` · `agents/researcher/*` · `core/parts_lookup.py` · `config/holidays_kr.yaml` · `adapters/slack_spark.py`.
Slack 의 문헌 · 특허 검색이 대화 글을 그대로 내보내던 것도 같은 날 사용자 요청으로 고쳤다(짧은 영어 검색어만, 못 만들면 검색 안 함). 시험 `tests/test_engine_4270_slack_queries.py`, 실제 Slack 과 실제 모델은 미검증.
심층리서치도 계획의 검색어가 비면 지시 앞 80자를 내보내던 것을 없앴다(`agents/researcher/common.py` 의 `outside_query`, 사용자 결정).
회로 · 기구 · 펌웨어 산출물 검토가 제목과 핵심 내용 앞 160자를 웹 검색에 보내던 것도 영어 일반 낱말만 나가게 바꿨다(`core/reviewer.py` 의 `review_search_query`, 사용자 결정). 시험 `tests/test_engine_4270_review_queries.py`.
Engine 4.24.0 · 4.25.0 은 병렬 작업의 번호 조정으로 쓰지 않았다.

자동: `tests/test_engine_4270_public_sources.py`(합치기 · 철회 제외 · 심사 전 표시 · 나가는 검색어 · 한 곳 장애 · 전부 장애 · 재시도 · PubMed 철회와 DOI · 등급 상한 · FDA 흐름과 장애 ·
MCP 연결 · 서브에이전트 · 공휴일 누락 검사 · Mouser 미저장), 합성 응답만 쓴다. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
실제 확인: 개발 환경에서 이 코드로 PubMed · Crossref · Europe PMC · arXiv 에 일반 검색어를 보내 결과 · 철회 제외(DOI 10.1111/srt.13484 와 그 공지)를 보았다.

미검증: openFDA 실제 응답(개발 환경에서 막힘, 공개된 필드 정의와 합성 응답으로만 시험), 실제 모델이 만드는 검색어의 품질, 실제 과제 보고서, Mouser 키를 쓰는 서버의 조회, 운영 서버.
범위 밖: 키가 필요한 API(식약처 · KIPRISPlus · 특일 정보 · Digi-Key 대장 연결), 이미 만든 보고서의 등급 재계산,
주말만 세는 영업일 계산(`core/action_policy.py` · `core/handoffs.py` · `core/personal_timing.py`).
다음 행동: 배포 뒤 과제 하나에서 심층리서치를 돌려 Evidence Matrix 에 doi.org · fda.gov 출처가 붙는지, 「추가 조사 필요」에 FDA 안내가 나오는지 본다. MCP 서버를 따로 켜 둔 PC 는 다시 켜야 새 도구가 보인다.

## Engine 4.26.0 · Platform 4.85.0 · 코파일럿에게 가르친 기억 · Claude Code · b0fb101(#166) 위 · claude/project-thread-b3l4w3

2027-01-02 사용자 결정 「1단계 기억 카드부터」. [ADR 085](adr/085-copilot-taught-memory.md).
새 모듈 `core/copilot_memory.py`(알아듣기 · 저장하지 않는 것 · 저장소) · `core/copilot_memory_routes.py`, `core/copilot.py`(`_teach` · `knowledge`), 화면 `components/MemoryCard.tsx` · `components/MemorySettings.tsx` · `lib/memory.ts` · `styles/memory.css`.
나의 워크스페이스(#174)의 「내 방 전체」 기억을 이 저장소로 합쳤다(`core/me_rooms.py` 의 `shared`, 「모든 곳」). 방 기억은 그대로 `me_memories` 에 있다.

자동: `tests/test_engine_4260_copilot_memory.py`(가르친 여덟 마디가 새 대화 지시문에 모두 있음 · 지운 것은 없음 · 고쳐 준 말은 눌러야 저장 · 거절 · 7일 · 예사 부탁과 붙여 넣은 메일은 배우지 않음 ·
비밀 값과 설계값 거절 · 바꾸기와 되돌리기 · 한도 · 과제 범위와 권한 · 승인된 규칙만 · 절차 있음과 없음 · 예전 설정 옮기기 · 팀장도 남의 기억 404 · 계정 은퇴 · 방과 코파일럿이 같은 기억을 쓰고 지움 · 예전 방 기억 옮기기 · 끄기와 켜기), 모델은 가짜다.
`npm run build`, `lint:design --strict`, `lint:impeccable -- --strict`. 실제 Chromium 으로 합성 자료의 기억 카드 두 가지와 「내 기억」을 1440px · 390px 에서 보았다(`npm run shots -- --only memory,copilot-memory,copilot-memory-ask`).
전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 모델이 기억을 얼마나 따르는지, 실제 팀원의 말투에서 알아듣는 비율, 실제 팀 규칙 · 절차 문서, 실제 휴대폰, 운영 서버.
범위 밖: 대화 원문 저장과 되짚기(2단계), 업무 방법 문서(3단계), Slack @AX 와 과제 에이전트에서 기억 쓰기.
다음 행동: 배포 뒤 코파일럿에 「앞으로 결론부터 말해줘」라고 하고 새로 고친 다음 질문해 답이 결론부터 나오는지 본다. 내 설정 「내 기억」에서 지운 뒤 다시 물어 본다.

## Platform 4.84.0 · 웹 화면 반응성 · Claude Code · 12f9737(#174) 위 · claude/project-thread-j8e4f5

[ADR 084](adr/084-web-responsiveness.md). 대시보드만 바꿨다. 새 파일 `lib/pageFiles.ts`(미리 받기) · `hooks/usePoll.ts`(정기 조회) · `components/CardBoundary.tsx`(칸 오류).
바꾼 곳 `App.tsx`(알림에 따른 다시 읽기), `lib/mobileToday.ts`(`refreshScope` · `listMark`), `pages/StatusHome.tsx`(팀 자료는 팀 화면에서만), `MorningDesk` · `ProjectWorkspace` · `PartsAdvisor`(칸 감싸기), 정기 조회 여덟 곳, 단추 크기 CSS.
열려 있는 #169 · #172 는 번호(4.81.0, ADR 081)가 이미 쓰여 다시 매겨야 한다. 버전 파일 · 이력 · `dashboard/dist` 가 겹치므로 나중에 병합하는 쪽이 main 을 받아 다시 빌드한다.

새 화면을 만들 때: 정기 조회는 `usePoll`, 과제 탭과 첫 화면의 칸은 `CardBoundary` 로 감싼다. 첫 화면에 필요 없는 페이지는 `lib/pageFiles.ts` 의 `lazy` 로 만들고 `App.tsx` 의 `FILES` 에 넣는다.

자동: `tests/test_platform_4840_responsiveness.py`, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
합성 자료와 실제 Chromium 으로 첫 진입 시간 전후 3회, 1분 요청 수 전후, 숨긴 탭 28초 동안 요청 0건과 돌아온 뒤 한 번 읽기, 망가진 답을 넣었을 때 그 칸만 안내로 바뀌는 것, 휴대폰 390px 아홉 화면에서 실제로 눌리는 크기를 확인했다.

미검증: 회사 PC 와 실제 휴대폰의 체감, 실제 운영 자료와 통신, 운영 서버.
범위 밖: 보던 값을 먼저 보여 주는 저장, 알림별로 바뀐 자료만 받기.
다음 행동: 배포 뒤 회사 PC 에서 새로 고친 다음 일정 · 긴급 · 과제를 처음 눌러 보고, AI 실행 중 팀 현황의 시작 · 끝 표시가 바로 바뀌는지 본다.

## Platform 4.83.0 · 나의 워크스페이스 개인방 · 갈래 · 명시 기억 · 찾기 · 지우기 · Claude Code · 6571187(#173) 위 · claude/platform-05-personal-rooms

RD-AX 5.0 통합설계안 v1.2 작업 단위 05(+ U01 · U02 · U03 개인방 부분, 통합개발기준 2.5 · 2.12 명시 기억 · 삭제 전파). [ADR 083](adr/083-personal-rooms-branches-memory.md).
번호는 main(#173, 4.82.0) 다음 번호다. 열린 #169 와 번호가 겹치면 뒤에 병합하는 쪽이 번호를 다시 맞춘다.
새 모듈 `core/me_rooms.py`(방 · 발화 나무 · 기억 · 찾기 · 휴지통 · 정리, 판정은 `data_scope.decide`), `core/me_room_routes.py`(주소 · 서버 쪽 답 생성기),
화면 `pages/MyRoomsPage.tsx` · `lib/rooms.ts` · `api/rooms.ts` · `styles/rooms.css`. 공유 파일은 `api_server.py` 설치 두 줄, `AppShell.tsx` 경로 · 메뉴 한 줄, `App.tsx` · `MorePage.tsx` 한 줄씩,
`main.tsx` 스타일 한 줄, 변경 이력 시험 목록 한 묶음.

자동: `tests/test_platform_4830_personal_rooms.py`(첫 메시지로 방 하나 · 같은 요청 번호 · 다른 내용 거절 · 남의 방 404 · 답 도는 중 busy · 두 창 stale_parent ·
질문 고치기와 다시 답하기 갈래 · 고른 갈래만 맥락 · 나누기 · 삭제 우선 · 휴지통 복구 · 영구 삭제 · 휴지통 14일과 임시 24시간 정리 · 찾기(제목 · 본문 · 기간, 임시 · 남의 방 제외) ·
초안과 다른 기기 재개 · 고정 · 보관 · 내보내기 · 재시작 중단 · 명시 기억 알아듣기 · 수치 거절 · 기억 범위와 방 모드 · 임시 대화 기억 없음 · 생성 중 기억 끔(S13) ·
이 기억 없이 다시 · 잊기 전파 · 방 삭제와 방 기억 · 모의 LLM 으로 도구 없는 답(S08) · 다른 계정(S14) · 메일을 새로 받은 사람 · 모델 없을 때 질문 보존 · 화면 판단 · 브라우저 저장 없음),
기존 `tests/test_platform_4290_changes.py`, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 브라우저 두 대(PC · 휴대폰)에서 같은 계정으로 이어 가기 · 두 창 동시 전송(이 작업 환경에 Chromium 이 없다), 실제 모델의 답과 기억 반영, 운영 서버 재시작 뒤 중단 표시.
범위 밖: 개인방 첨부 · 개인 구독 경로(06), 공유 사본 · 팀에 제안 · 결과로 저장(07), 과제 참조 연결(4.5), 행동 기반 기억 후보 · 추천 학습(24), 오른쪽 작업 패널(11).
겹침: #169 가 같은 계정의 「가르친 기억」과 `/api/me/memories` 를 만든다. 05 의 주소는 `/api/me/room-memories` 로 나눴고, 뒤에 병합하는 쪽이 「내 방 전체」 기억을 그쪽으로 합친다. → 4.85.0 에서 합쳤다(ADR 085).
다음 행동: 배포 뒤 PC 에서 「애자일 뜻이 뭐야?」로 방을 만들고 「기억해: 표에는 단위 열을 넣어」를 보낸 다음, 휴대폰에서 같은 계정으로 「나의 워크스페이스」를 열어
같은 방 · 같은 갈래 · 쓰던 글이 보이는지, 다른 계정으로 로그인하면 목록이 비는지 본다.

## Platform 4.82.0 · Slack 조회 분기와 과제 이름 찾기 · Claude Code · 636dd0a(#170) 위 · claude/slack-lookup-03-main

RD-AX 5.0 통합설계안 v1.2 작업 단위 03, 통합개발기준 단위 03 행 · S12 반영. [ADR 082](adr/082-slack-lookup-branch.md). 2차(03 · 05 · 09 · 11) 병렬이다. 번호는 main(4.81.0 · ADR 081) 다음을 잡았다.
새 모듈 `core/project_lookup.py`(규칙 분류 · 볼 수 있는 과제 안의 코드 · 이름 해석 · 직전 대상), `adapters/slack_lookup.py`(본인 응답 · 후보 단추).
공유 파일은 작게 바꿨다: `adapters/slack_app.py`(멘션 분기 · 명령 판정 · 단추 등록), `adapters/slack_assistant.py`(DM 분기). 화면 소스 변경 없음.

자동: `tests/test_platform_4820_slack_lookup.py`(조회 · 비조회 분류표 · 코드 찾기 · 링크 없는 과제명 질문에 새 방 없음과 엔진 미호출 · 채널 게시 없음과 본인 응답 ·
공통 현황과 같은 미해결 건수 · 목록과 내 담당 · 동명 후보와 비공개 제외 · 남의 후보 고르기 거절 · 고른 과제로 이어 묻기 · 팀장만 비공개 후보 · 없음과 볼 수 없음의 같은 문장 ·
스레드 후속 질문 · 이름과 스레드가 다를 때 확인 · 연결 없는 Slack 사용자 · 아이디어 멘션은 기존처럼 방 생성 · DM 응답 · 직전 대상의 사용자 · 위치 분리). 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 Slack 워크스페이스에서의 본인 전용 응답 · 단추 표시, 실제 팀원 질문 문장에서의 분류 적중, 운영 서버.
범위 밖: 승인된 채널의 제한 공개 설정, 과제 별칭, 「지난주보다 달라진 건」 변경 비교, Slack 에서의 병목 해소 · 승인 동기화(단위 16), 멘션 없는 일반 글의 분기.
다음 행동: 배포 뒤 주 채널에서 링크 없이 과제명으로 물어 새 스레드 과제가 생기지 않는지, 같은 계정으로 대시보드와 미해결 건수가 같은지 본다.

## Platform 4.81.0 · 오른쪽 「내 작업」 패널과 축소 오피스 · Claude Code · fe8f0dc(#167) 위 · claude/platform-11-task-panel

RD-AX 5.0 통합설계안 v1.2 작업 단위 11(+ U04 · U05 나머지, 27.4 C 위임 범위의 보관 · 중지 · 1회 보완 · 영향 단계 무효화). [ADR 081](adr/081-task-panel-and-mini-office.md).
2차 병렬(03 · 05 · 09 · 11). 02(#167)가 4.80.0 · ADR 080 으로 먼저 병합되어 그 위로 옮기고 dist 를 다시 빌드했다.
서버: `BackgroundJobs` 의 `scope` · `stop` · `supplement` · `invalidate_steps` · `basis_changed`, `job_refs` 세 열(이전 보관소는 시작 때 열 추가), `POST /api/me/jobs/{id}/stop`,
지시 · 코파일럿 위임의 범위(자리 · 대상 · 멈추는 조건), `ui-prefs.panel_office_open`.
화면: `lib/myWork.ts`(묶음 · 말 · 범위 줄 · 다시 읽기) · `lib/liveExecs.ts` · `components/MyWorkPanel.tsx` · `components/MiniOffice.tsx`, 코파일럿 머리 갈래와 접힌 단추,
App 의 작업함 다시 읽기(계정 · 재연결 · 휴대폰 복귀) · 계정 전환 때 비우기, PC 홈 작업함 한 줄(brief), 데스크 작업은 합치기(mergeBgJobs).

자동: `tests/test_platform_task_panel_11.py` 12건(범위 정리 · C 는 빈 칸이면 거절 · 재시작 뒤 범위 · 4.79.0 보관소 열 추가 · 본인만 중지 · 중지 뒤 늦은 결과 무시 · 보완 한 번 ·
기준 변경은 적은 단계만, 결과 유지 · 중단 작업은 그대로 · 권한 회수 과제 숨김 · 중지 주소: 남 · 못 멈춤 409 · 멈춘 뒤 중단 · 늦은 결과 · 없는 작업 · 코파일럿 위임의 자리 ·
축소 오피스 처음 접힘 · 화면 묶음 · 말 · 범위 카드 · 움직이는 에이전트 고르기 · 접힌 줄 · 연결 확인), `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`.
전체 pytest 는 `watchdog`(worker/requirements.txt, 이 작업에서 설치 허락 범위 밖)이 필요한 20개 파일을 빼고 돌렸다. 결과는 PR 본문에 적는다.

미검증: 실제 브라우저의 고정 · 서랍 · 카드 · 휴대폰 시트에서 갈래 전환과 초점 이동, 작업 중지 단추로 실제 엔진 실행이 멈추는지(가상 엔진만 확인), 축소 오피스 얼굴 그림의 실제 표시, 운영 서버.
범위 밖: 자율 작업(C) 실행기와 실제 판 변경 감지 연결(작업 단위 10), 반복 예정 작업 묶음(15), 「내일 다시」 기준 통일(U04 의 휴대폰 미루기), 왼쪽 메뉴 · AppShell 변경.
다음 행동: 배포 뒤 과제에 지시를 보내고 다른 화면으로 옮겨 오른쪽 「내 작업」에 진행 중 한 줄이 남는지, 패널을 닫았다 열어도 같은지, 「작업 중지」를 두 번 눌러 실행 이력에 중단이 남는지 본다.

## Platform 4.80.0 · 공통 과제 현황 조회 · Claude Code · b0fb101(#166) 위 · claude/platform-project-status

RD-AX 5.0 통합설계안 v1.2(주 개발 기준, 단위 02 관련 장은 v1.1 과 같음) 작업 단위 02, 코파일럿 지능 개선안 v1.1 의 「Slack · 모바일 현황」 행 반영. [ADR 080](adr/080-project-status-one-query.md). 단위 04(요청 번호 · 결과 재연결)와 병렬이며 번호는 단위 04(#166) 병합 뒤 다시 매겼다.
새 모듈 `core/project_status.py`(볼 수 있는 과제 규칙 · 열린 병목 집계 · 한 과제 현황 · 목록 현황 · Slack / AX 표현), `core/status_routes.py`(주소 2개).
공유 파일은 작게 바꿨다: `core/api_server.py`(`project_filter` 본문 → `can_view_rule`, 목록 병목 집계, 설치 한 줄), `core/copilot.py`(과제 맥락의 병목),
`adapters/slack_assistant.py`(App Home 과제 줄의 미해결 병목 건수). 화면 소스 변경 없음.

자동: `tests/test_platform_4780_project_status.py`(열린 병목만 · 해소는 따로 · 승인 대기 · 퍼센트 없음 · 변경 번호 · 비공개와 없는 과제 같은 거절 · 조회가 과제를 만들지 않음 · 익명 · 비활성 ·
계획 단계 · 팀장 전용 산출물 제외 · 한 영역 장애 뒤 나머지 · 목록 범위(visible · mine)와 주의 순서 · 웹 목록 · 현황 주소 · 목록 주소 · Slack 글 · AX 사실의 같은 건수와 해소 뒤 함께 줄어듦 ·
주소의 404 · 로그인 없음 · 잘못된 범위 · 오래전 해소 · Slack App Home 같은 건수). 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 Slack 워크스페이스의 App Home 표시, 운영 서버 · 실제 과제 자료에서의 응답 시간, 실제 브라우저 화면(화면 소스는 바꾸지 않았다).
범위 밖: Slack 에서 링크 없이 과제명 · 코드로 찾기와 조회 · 생성 분기(단위 03), 웹 화면의 현황 카드 · 범위 바꾸기 단추(단위 10 · 11), 팀장 브리핑(단위 12).
다음 행동: 배포 뒤 한 과제의 병목 하나를 해소하고 대시보드 과제 목록 · Slack App Home 의 미해결 건수가 함께 줄어드는지 본다.

## Platform 4.79.0 · 공통 요청 번호 · 작업-결과 연결표 · Claude Code · 517f327(#165) 위 · claude/platform-04-request-numbers

RD-AX 5.0 통합설계안 v1.2(2027-01-02 주 개발 기준으로 바뀜, 작업 단위표는 v1.1 과 같음) 작업 단위 04(+ U04 · U05 일부 · 30.1 대조 조건 ④). [ADR 079](adr/079-request-numbers-and-job-refs.md). 02(공통 과제 현황)와 병렬 작업이라 번호는 가번호이며 뒤에 병합하는 쪽이 다시 매긴다(#165 가 4.78.0 을 먼저 써서 4.79.0).
새 모듈 `core/request_numbers.py`(번호 형식 · 위치 · 내용 지문 · 한 번 접수), `BackgroundJobs` 의 SQLite 보관(`job_refs` · 재시작 때 멈춤 표시 · 확인 상태 · 실행 번호 잇기),
`OpsStore.client_requests.body_hash`, `api_server` 의 `accept_once`(지시 · 설계 시작 · 새 계획 실행 · 개요서 수정) · `POST /api/me/jobs/{id}/seen` · 최근 결과의 `job_id`,
화면 `lib/requestNumber.ts` · `api/client.ts` 의 `startOnce` · `lib/jobsSeen.ts`(서버 판정) · 작업함 「검토 필요」 · 「멈춤」 · 모바일 최근 결과 열기 = 확인.

자동: `tests/test_platform_4790_request_numbers.py`(번호 형식 · 헤더 우선 · 지문 · 같은 번호 한 번 · 다른 내용 거절 · 다른 사람 · 다른 과제 · 실패 뒤 다시 접수 ·
재시작 뒤 작업함 · 멈춤 · 요청 번호로 다시 찾기 · 실행 번호 잇기 · 확인은 본인 · 끝난 작업만 · 검토 필요 유지 · 도는 중 다시 눌러도 처음 작업 · 본문 번호 ·
번호 없는 옛 요청은 매번 접수 · 동시에 두 번 = 한 건 · 최근 결과의 작업 번호는 본인 것만 · 설계 시작 · 새 계획 실행 · 개요서 수정 · 화면 번호 고르기 · 화면 확인 상태 ·
중단하면 곧바로 「중단」, 늦게 온 결과는 바꾸지 않음 · 엔진의 중단 응답은 성공 아님),
기존 `tests/test_platform_4290_changes.py`(확인 표시는 「본인 읽음 표시」로 분류) · `tests/test_platform_4300_rules.py`(탭 저장 허용 목록) 갱신, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`.
전체 pytest 는 열린 파일 수 한도 때문에 네 묶음으로 나눠 모두 통과(1,696 통과 · 19 건너뜀).
함께 고친 기존 결함: `core/hosted_cli.py` 의 PTY 가 종료 때 같은 파일 번호를 두 번 닫아, 그사이 그 번호를 받은 SQLite 연결이 닫히고 「disk I/O error」가 났다
(작업함 보관 연결이 하나 늘자 `tests/test_v092.py` 에서 드러남). 한 번만 닫도록 바꿨다.

미검증: 실제 브라우저에서 새로 고친 뒤 같은 지시를 다시 보내는 흐름 · 파일 결과 HEAD 확인(이 작업 환경에 Chromium 이 없다), 운영 서버 PC 에서 실제 재시작 뒤 작업함 복원, 실제 Slack.
범위 밖: Slack · 휴대폰 음성 메모 · 코파일럿 버튼 입구의 요청 번호(작업 단위 11 · 16), 「내일 다시」 기준 통일(U04 나머지), 재시작으로 멈춘 작업 다시 시키기 단추, 작업함 보관 기간 정책.
다음 행동: 배포 뒤 한 과제에 지시를 보내고 곧바로 새로 고쳐 같은 지시를 다시 보내 작업함에 한 줄만 있는지, 서버를 다시 켠 뒤 작업함이 남고 도는 중이던 줄이 「멈춤」인지 본다.

## Platform 4.78.0 · 광학 실험대 3D 에셋 18종 · 빈 화면 전수 연결 · FW 타이밍 도해 · Connect 밝은 배너 · Antigravity (Gemini) · 0cac75a(#164) 위 · feat/platform-4780-studio-assets

Blender 5.3.1 Cycles(OptiX GPU) 스튜디오 리그로 4.63~4.76 신규 공학·구매·연결 영역의 시각 에셋 공백을 일괄 해소하고 전 화면 연결을 마쳤다(ADR 050 · 061 · 063 준수, 모든 투명 WebP 1px 테두리 알파=0).
- `rdax-beauty-med-v1` (`v3.0.0`, 34종): 스팟 6종(`cad_housing_fit`, `clinical_prism_research` 3D 투명 교체 + `fw_gdlink_probe`, `lab_scope_fixture`, `part_reel_ledger`, `bom_erp_procurement`), 과제 프리셋 4종 추가(`oral_sonic_brush`, `microneedle_injector`, `plasma_ozone_tip`, `wearable_neck_mask` — 총 10종), 빈 화면 2종 추가(`empty_lab`, `empty_bom` — 총 14종, `art` 없던 `<Empty>` 17곳 전수 배정), 안내 도해 2종(`guide_pc_connect`, `guide_gdlink_safety`).
- `ai-fx-v1` (39종): `result_{lab,bom,flash,image}.webp` 4종 추가 및 `fxClips.ts` / `bgJobs.ts` 매핑 확장.
- `FwTimingPreview.tsx` (`FwMake` 조건표 흔들림 인정 · 누름 시간 · 출력 유지 파형 실시간 도해), `weekly_sample_template.pptx` (주간보고 취합 기본 샘플 양식 다운로드 연결), `assets/brand/connect/installer-{side-164x314,header-150x57}.{png,bmp}` 밝은 테마 갱신, `rdax-tactile-assets-v1` 미사용 레거시 WebP 9개 정리.

자동: `test_platform_4310_beauty_med_optical.py`, `test_platform_4590_ai_fx.py`, `test_platform_4610_office_room.py`, `test_light_pr3_foundation.py`, `test_platform_4440_weekly_deck.py`, `test_platform_4770_account_scope.py`, `npm run build`, `lint:design --strict`, `lint:impeccable -- --strict`.

## 구버전 PR 점검 · Codex · 8d49a54 기준

PR #13의 병목 필터는 현행 API에 있다. 진단기는 운영 HTML에서 루트가 약 6KB 뒤에 있어 읽기 범위를 조정했다. PR #61에서 동일 버전의 다른 빌드를 배포 성공으로 오인하지 않도록 커밋 대조를 가져왔다. 기존 운영 배포 정책과 설치된 런처 설정은 그대로다. PR #87·#90의 계획·시안은 현재 트리와 일치한다. #32·#34의 구형 구독 클라이언트는 가져오지 않았다. 진단과 배포 판정 시험 2건을 추가했다.

## Platform 4.77.0 · 계정 · 역할 · 개인 / 팀 / 팀장 자료 경계 · Claude Code · 7726dc8(#163) 위 · claude/platform-4770-account-scope

RD-AX 5.0 통합설계안 v1.1 작업 단위 01(+ U01 일부). [ADR 078](adr/078-account-data-boundary.md). 5.0 단위별 현행 대조는 이 작업 전에 따로 정리했다(01 은 「일부 있음」으로 판정).
새 모듈 `core/data_scope.py`(자료 등급 · 행동 판정 · 목록 거르기 · 18.1 기본값), `OpsStore.account_id · retire_account · move_account_email`(표 `account_ids`),
`api_server` 의 `PrivateApiResponses`(`/api/` 캐시 금지 · `Vary: Cookie`) · `/api/auth/me` 의 `account_key` · `data_policy`,
화면 `lib/accountScope.ts`(전환 판정 · 지울 열쇠 · 다시 열기), `AuthContext`(다시 여는 동안 대기 화면), `OnboardingCard`(계정별 닫음 표시).

자동: `tests/test_platform_4770_account_scope.py`(본인만 · 팀장도 불가 · 거절 문구 · 소유자 없음 · 비활성 · 작성 팀장만 · 역할 회수 · 과제 권한 · 판정기 없으면 거절 · 운영은 본문 없이 ·
목록의 제목 · 건수 · 기본값 확정 전 · 번호 안정 · 메일 변경에 번호 유지 · 삭제 뒤 같은 메일에 새 번호 · 다시 열어도 같음 · 불투명 열쇠 · 로그인 전 열쇠 없음 · 캐시 금지 헤더 ·
남의 작업 미노출 · 전환 판정 8가지 · 지울 열쇠 · 같은 PC 전환 뒤 앞 사람 흔적 없음과 새 사람 안내 · 로그아웃 정리와 반복 없음), `npm run build`, `lint:design --strict`, `lint:impeccable -- --strict`.
전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 브라우저에서 Cloudflare Access 로그아웃 → 다른 계정 로그인 흐름(이 작업 환경에 Chromium 이 없다), 회사 PC 의 공용 브라우저 프로필, 실제 Slack, 운영 서버.
범위 밖: 개인방 · 방 단위 기억(작업 단위 05), 팀장 지원 화면(12), 기존 표의 이메일 소유 열을 번호로 옮기기, 조직 이동 · 정지 때 기기 실행 회수 범위 확대.
확정 필요: 18.1 기본값(개인방 본인만 · 과제 자동 참조 꺼짐 · 팀장의 개인 자료 접근 없음). 확정 전에는 `data_policy.confirmed=false`.
다음 행동: 배포 뒤 한 PC 에서 팀원 A 로 작업함을 열고 「내일 다시」를 한 줄 누른 다음 로그아웃 → 팀원 B 로 로그인해 A 의 작업 제목 · 미룬 줄이 보이지 않는지, 빠른 시작이 보이는지 본다.

## Engine 4.23.0 · Platform 4.76.0 · 팀 부품 대장 · 회로 사례 H02 · Claude Code · 8c74707(#161) 위 · claude/hw-01-parts-ledger

전 분야 통합 상세실행계획안의 HW-01. [ADR 077](adr/077-parts-ledger-and-circuit-cases.md). 품번 비교는 ERP-01 의 공통 열쇠(`core/part_key.norm_mpn`)를 쓴다.
새 모듈 `core/parts_ledger.py`(열 이름 · 단위 대응 · 미리 보기 보고 · 판 · 사례 스냅숏 · 지문 · 비교 · 탈락 사례 대조 · 검토), `core/part_select.py`(출처 없는 기준 전압 보류 · 생산 상태 단종 제외 · 근거 칸),
화면 `components/parts/{LedgerPreview,PartCases}.tsx` · `styles/parts-ledger.css`, `PartsAdvisor`(미리 보기 → 판 올리기 · 판 번호 띠 · 회로 사례), 조건의 「제어 여유」 칸.

자동: `tests/test_engine_4230_parts_ledger.py`(열 · 단위 대응과 모르는 단위 · 중복 품번 · 규격 충돌 · 단종 · 확인일 없음 · 출처 없음 · 자료 필요 · 비슷한 품번으로 채우지 않음 ·
H02 조건표(강압 · 1 Ω · 0.01 W · 정격 0.02 W 이상 · 주파수 없으면 인덕터 미결) · 탈락 사례 대조 · 대장에 없음 · 출처 없는 기준 전압 보류 · 입력값 · 같은 입력 같은 지문 ·
가격만 바뀌면 후보 그대로 · 정격이 바뀌면 달라진 줄 · 미리 보기 미저장 · 판 쌓기 · 사례 등록 · 중복 번호 · 다시 돌리기 · 검토 권한 · 지문 · 다름의 사유 · 비공개 과제),
기존 `tests/test_platform_4240_part_select.py`, `tests/test_platform_4290_changes.py`(등록 · 검토는 변경 이력, 미리 보기 · 다시 돌리기는 읽기로 분류), `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`.
전체 pytest 는 이 작업 환경에서 한 번에 돌리면 열린 파일 수 한도로 뒤쪽 시험이 무너져 네 묶음으로 나눠 돌렸다. 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 팀 부품 대장(출처가 있는 CSV)과 H02 모듈 데이터시트 근거로 등록한 사례, 검토자의 실제 사유 대조, 실제 브라우저 화면(이 작업 환경에 Chromium 이 없다), cp949 로 저장한 실제 엑셀 CSV, 운영 서버.
범위 밖: 대장 행과 구매 대응표(ADR 076) 행을 화면에서 잇기, 승압 · 승강압 계산, 사례를 승인 BOM 으로 채택하는 흐름, 이전 판을 골라 다시 돌리기.
다음 행동: 회로 담당이 출처(문서 · 개정판 · 쪽 · 표)를 적은 팀 부품 대장 CSV 를 [미리 보기]로 확인해 올리고, H02 조건과 탈락 사례를 등록한다. 다른 사람이 [검토]로 사유를 대조한다.

## Engine 4.22.0 · Platform 4.75.0 · 구매 품의 · ERP 대응표 · 이카운트 연결 · Claude Code · 3416bf6(#162) 위 · claude/engine-4230-erp-purchase

전 분야 통합 상세실행계획안의 ERP-01(2027-01-02 사용자 요청으로 이카운트 연동 포함). [ADR 076](adr/076-erp-purchase-ecount.md). 번호는 병렬 작업의 가번호(FIT-01 4.74.0 · HW-01 4.76.0)이며 병합 순서에 따라 다시 매긴다.
새 모듈 `core/part_key.py`(공통 품번 열쇠, HW-01 과 공유), `core/erp_purchase.py`, `core/ecount_client.py`, `core/erp_routes.py`, 권한 2개(`rbac.py`), 화면 `components/PurchasePanel.tsx` · `lib/purchase.ts` · `styles/purchase.css`(과제 「구매 품의」 탭).

자동: `tests/test_engine_4220_erp_purchase.py`(품번 열쇠 · 12장 4절 A · B 예시 10 · 4개 · 28,600원 · 남는 6,000원 · +1,000원 · 본문 · 가용량 원본의 예약 이중 차감 없음 · 불확실 · 늦음 · 다른 건 입고 ·
일대다 품목 · ERP 단위 환산 · 견적 합계 불일치 · 세액 없음 · 제안 수량 ≠ 견적 수량 · 견적 정렬 조건 · 부분 검수 22,500 ↔ 26,000 차이 3,500 · 초안 뒤 바뀐 줄 · 한글 · CP949 표 ·
대응표 판 번호 · ERP 번호 중복 · 번호 뒤 잠금 · 결과 미확인 재전송 막기 · 견적 파일 · 번호 병합 · 가짜 이카운트 서버로 테스트 서버 기본 · 세션 재로그인 · 인증키 미노출 · 등록 꺼짐 · 응답 끊김 ·
서버 주소 전체 흐름 · 품목 후보는 자동으로 잇지 않음), `tests/test_platform_4750_purchase.py`, `npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 이카운트(테스트 · 실서버) 연결 — 주소 · 요청 칸 · 응답 칸은 로그인 매뉴얼로 확인하지 못해 흔히 쓰는 V2 형식으로 넣고 `ECOUNT_PATHS` 로 바꿀 수 있게 했다. 실제 회사 양식 · 창고 · 품목 코드 · 구매 전표,
세금 분류 · 반올림, 실제 브라우저 화면(이 작업 환경에 Chromium 이 없다), 운영 서버.
범위 밖: 품의 · 전자결재 상신(공개 API 없음, 기안은 이카운트 전자결재에서), 발주서 입력(공개 API 는 조회만), 회계 매입 · 지출결의, 취소 · 정정 절차(ERP-02), HW-01 부품 대장.
다음 행동: 서버 PC `.env` 에 이카운트 회사코드 · API 사용자 ID · 테스트 인증키를 넣고 관리 권한으로 [연결 확인] → 가린 품목 · 창고 샘플로 대응표를 올리고 한 구매 건에서 [이카운트에서 재고 · 발주 읽기]를 확인한다.
구매 입력은 테스트 서버에서 한 건만 보내 전표 번호 회신을 본 뒤 `ECOUNT_MODE=live` 를 검토한다.
## Platform 4.74.0 · 도면 역할 지정 · 개구 여유 · 지적 고정과 재현 확인 · Claude Code · 48dbc2e(#160) 위 · claude/platform-4740-fit-roles

전 분야 통합 상세실행계획안의 FIT-01. [ADR 075](adr/075-fit-layer-roles-and-pins.md). 새 모듈 `core/board_roles.py`(레이어 역할 추정 · 검사 · 적용),
`core/board_fit.py`(역할 반영 · 비대칭 특징 정렬 · 개구 일축 계산 · 금지 구역 · 고정 열쇠 · 두 원본 좌표, 규칙 판 `board-fit-2`),
`core/design_box.py`(표 3개 · 역할 주소 2개 · 고정 · 재현 확인 주소 2개 · 결과 열쇠에 역할 포함), 화면 `components/design/{LayerRoles,PinList}.tsx`, `FitList` 원본 좌표 줄.
병렬 작업(COL-01 · ERP-01 · HW-01)과 겹치지 않게 공유 파일은 버전 · 이력 · ADR 색인 · `client.ts` 설계함 구역 · 변경 이력 시험 목록 한 줄만 바꿨다.

자동: `tests/test_platform_4740_fit_roles.py`(형상 우선 추정 · 이름과 형상 충돌 · 잘못된 역할 표 · 미지정이면 종전 판정 · 패널 틀 · 형상과 맞지 않는 역할 보류 ·
계획안 07장 4절 −0.2 → 1.0 mm · 기준 없는 개구 · 회전 단면 미판정 · 개구 역할 없음 · 금지 구역 겹침과 간격 · 대칭 홀을 J2로 가르기 · 기준 홀 오차 ·
돌려 그린 PCB 의 고정 열쇠와 두 원본 좌표 · 주소로 역할 지정 · 두 사람 재현 · 기준 변경 뒤 같은 조건 재현 · 규칙 판 변경 · 공유 보기 열쇠 · 화면 연결), 기존 설계함 시험,
`npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 PCB 외곽 · 하우징 DXF(레이어 이름 추정 규칙, 개구를 그리는 방식), 팀이 승인한 개구 여유 · 공차 기준, 실제 브라우저 화면(이 작업 환경에 Chromium 이 없다), 운영 서버.
범위 밖: 회전 · 곡선 개구와 Z 방향 · 삽입 경로(FIT-02), 단면 그림, Gerber · KiCad 직접 읽기.
다음 행동: 배포 뒤 실제 도면 1쌍을 올려 레이어 역할을 정하고, 한 사람이 지적을 고정한 뒤 다른 담당자가 [재현 확인]으로 같은 자리 · 같은 값을 얻는지 본다.

## Engine 4.21.0 · Platform 4.73.0 · 협업 요청 · 동명이인 수신자 · 결과를 모르는 메일 · Claude Code · 2678c7b(#159) 위 · claude/engine-4210-collab

전 분야 통합 상세실행계획안의 COL-01. [ADR 074](adr/074-collab-recipients-view-and-send-result.md). 바꾼 곳 `core/collab_requests.py`(조작 번호 · 동명이인 후보 · 대상 판본 · 완료 범위 · 늦은 조작),
`core/mail_client.py`(메시지 식별값 · 결과 미확인 · 보낸편지함 대조 · 멈춘 발송 · 비활성 주소), `core/api_server.py`(주소 · 409 detail · 설계함 보기 → 대상), 화면 `components/CollabCard.tsx` ·
`components/design/FixAsk.tsx`(새) · `components/DesignBox.tsx` · `components/PlanReviewBoard.tsx` · `components/MailDraftModal.tsx` · `components/RecipientInput.tsx` · `styles/instruments.css`.

자동: `tests/test_engine_4210_collab.py`(동명이인 후보와 미생성 · 같은 번호 재전송 한 건 · 같은 번호 동시 6건 한 건 · 동시 의견 보존과 늦은 조작의 전후 · 달력 장애 뒤 합의 유지와 재시도 중복 없음 ·
공유 보기로 만든 요청의 두 판본 지문 · 다른 과제 보기 거절 · 새 판본 표시와 완료 범위 · 공유 보기 권한 재확인 · 이전 행 · 메일 끊김 뒤 보낸편지함 대조 · 찾지 못하면 사람 확인과 같은 식별값 ·
접수 뒤 종료 오류는 보냄 · 로그인 실패와 거절은 보내지 못함 · 멈춘 발송 · 비활성 팀원 주소), `tests/test_platform_4730_collab.py`, 기존 협업 · 메일 · 설계함 시험,
`npm run build`, `lint:design --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다. 기존 시험 한 줄(409 detail 이 글 → `message`)을 새 형식에 맞췄다.

미검증: 실제 회사 메일 서버(이카운트)에서 본문 전송 중 끊김, 보낸편지함 `HEADER Message-ID` 검색 지원 여부, 서버가 보낸편지함에 사본을 자동으로 남기는지, 실제 브라우저 화면(이 작업 환경에 Chromium 이 없다),
Slack 버튼에서 막힌 조작의 안내 글, 운영 서버.
범위 밖: 숨은 참조(Bcc) 칸, 담당자 휴직 · 이동의 미결 요청 재배정, 외부 발송 직전 권한 철회, 해결 뒤 남은 회의의 취소 확인(11장 3 · 5절), 실발송 시험 사서함(11장 5절 인수).
다음 행동: 배포 뒤 승인된 시험 사서함 한 곳으로 메일을 보내 보낸편지함 대조가 되는지 본다. 설계함에서 가상 보드로 [담당자에게 보완 요청]을 보내고, 새 하우징 판본을 올린 뒤 카드의 「새 판본 있음」과 완료 범위를 본다.

## Engine 4.20.0 · Platform 4.72.0 · 핀표 · 조건표로 펌웨어 만들기 · Claude Code · 08529c0(#158) 위 · claude/engine-4200-fw-make

전 분야 통합 상세실행계획안의 FW-03. [ADR 073](adr/073-fw-make-from-tables.md). 새 모듈 `core/fw_make.py`(조건표 정리 · 판 차이 · 핀 대조 · 조합 · 필수 시험 · HEX 재검사 · 주소),
기본 모듈 `core/fw_modules/`(rules · port gd32f3x0 · main), `fw_build.clean_bindings` 의 선택 칸 `pull`, 화면 `components/fw/FwMake.tsx` · `styles/fw-make.css`(과제 「펌웨어」 탭).

자동: `tests/test_engine_4200_fw_make.py`(질문 · 고칠 칸 · 메모는 열쇠 밖 · 판 차이와 다시 볼 시험 · 계획안 시간축 · 쓰는 핀만 대조 · 디버그 핀 · 설정 표만 생성 · 보드 묶음 판별 ·
네 가지 조건표의 필수 시험 · 모듈을 고장 낸 네 경우 실패 · ELF 대조 · 보존 영역 · 벡터 · 기록 후보 이유 · 판 번호 · 참고 결과 · 재사용 · 내려받기 · 보드 묶음과 등록으로 기록 후보 ·
보존 영역 변경 뒤 막기 · 대조 안 한 핀 · 컴파일러 없음). 대상 빌드 시험은 arm-none-eabi-gcc 가 있을 때만 돈다(이 작업 환경은 Ubuntu 패키지 13.2.1 로 돌렸고, CI 에는 없어 건너뛴다).
`npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 보드에 기록한 동작(버튼 · LED 시간), 실제 제조사 시작 파일(`startup_gd32f3x0.s`) · system 파일과의 빌드(합성 시작 파일로만 확인), 기본 포트 모듈의 레지스터 주소와
내부 8 MHz 시간 기준, IAR 빌드, 실제 브라우저 화면(이 작업 환경에 Chromium 이 없다), 운영 서버.
범위 밖: 자연어 사양을 조건표로 정리하기(03장 AI 경로), 센서 · 통신 · PWM 모듈, 한 입력의 짧게 · 길게 누름 나누기, 회로 연결표(ADR 067)에서 핀표 자동 채우기.
다음 행동: 보드 담당이 시작 파일 · system 파일만 든 보드 묶음을 올리고, 가상 예시(R03)로 만든 HEX 를 예비 시험판에 기록해 켜짐 1,030 ms · 꺼짐 4,030 ms 를 계측과 대조한다.

## Engine 4.19.0 · Platform 4.71.0 · 개인 비서 일정(장비 예약 제외) · Claude Code · a89b18f(#157) 위 · claude/engine-4190-assistant-schedule

전 분야 통합 상세실행계획안의 PA-01 가운데 일정 부분(2027-01-02 결정으로 장비 예약 제외). [ADR 072](adr/072-assistant-schedule.md).
새 모듈 `core/assistant_schedule.py`(요청 문장 읽기 · 사람별 빈 시간 · 공통 후보와 빠진 시간 · 개인 카드 · 습관 제안 · 제안 숨김 · 일정 저장 · 변경 · 취소),
`core/assistant_routes.py`(주소 · 권한 · 팀 일정표 대조 · 달력 피드), 거르기 연결 `core/next_actions.py` · `core/proactive_engine.py`, 개인 기억 삭제(`/api/me/copilot/memory`)에 비서 카드 포함,
화면 `components/assistant/{FindTimeDialog,AssistantCardDialog,HideMenu,PaEventPanel}.tsx` · `styles/assistant.css`, 달력 화면 · 다음 작업 제안 · 코파일럿 제안의 닫기 단추.

자동: `tests/test_engine_4190_assistant_schedule.py`(다음 목요일 두 주 묻기 · 날짜 읽기 · 못 읽은 값 비우기 · 09장 4절 표 후보 14:00 · 15:00 · 준비 10분 · 확인 전 · 선호와 집중 시간 순서 · 개인화 끄기 ·
반차 · 출장 · 시트 회의 60분 · 휴일 · 숨김 세 가지와 해제 · 남의 숨김 · 입력 검사 · 습관 제안 · 거절 뒤 되풀이 없음 · 확인 번호와 같은 내용 중복 방지 · 저장 직전 재조회 409 ·
남의 제목 미노출 · 원래 번호로 취소와 기록 유지 · 반복 범위 · 예외 회차 보존 · 옮기기 재조회 · 개인 기억 삭제 뒤 일정 유지 · 달력에 주인 · 참석자만 · 직군 둘이면 고르기 ·
다음 작업 제안 거르기 · 이 종류 숨기기), `tests/test_platform_4710_assistant.py`, `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.

미검증: 실제 브라우저 화면(이 작업 환경에 Chromium 이 없다), 실제 팀 일정표 줄(반차 · 회의 글자)로 막힌 시간, Slack 에서 받은 제안이 실제로 걸러지는 모습(서버 거르기 시험만 했다), 휴대폰 시트, 운영 서버.
범위 밖: 장비 예약 · 임시 확보 · 해제(09장 4절 5 · 6), 메일 · Slack 초대 발송과 재시도, 비공개 판본의 공개 요약 확인, 노출 빈도 · 집중 모드 묶음, 주별 제안 지표(09장 6절), 화면 그림 자료(shots).
다음 행동: 배포 뒤 달력 화면 「시간 찾기」에서 팀원 둘과 30분 후보를 찾고, 한 사람이 그 시각에 다른 일정을 잡은 뒤 저장해 다른 후보가 나오는지 본다. 제안 하나를 [내일 다시]로 닫고 Slack 에서도 다시 오지 않는지 본다.

## Engine 4.18.0 · Platform 4.70.0 · 주간보고 양식 대조 · 금요일 취합 화면 · Claude Code · ba7d216(#155) 위 · claude/engine-4180-weekly-collect

전 분야 통합 상세실행계획안의 WR-01. [ADR 071](adr/071-weekly-collect-board.md). 새 모듈 `core/weekly_collect.py`(양식 대조 · 가져오기 후보 · 칸 줄 수와 넘침 · 초안 뒤 바뀐 줄 · 시험 출력 · 취합 화면 자료),
`core/weekly_evidence.py` 의 시험 대조 · 보드 기록 근거, `core/weekly_flow.py` 의 `setup_check` 대조 · `template_import` · 초안 줄 기록, `core/weekly_deck.py` 의 `box_styles`,
`LabStore.results_by` · `FlashStore.jobs_by`, 주소 3개, 화면 `components/WeeklyCollectPanel.tsx` · `styles/weekly-collect.css`(관리 콘솔 「주간보고 취합」).

자동: `tests/test_engine_4180_weekly_collect.py`(같음 · 비슷함 · 없음 · 등록 안 됨 · 한 머리 줄 한 과제 · 가져오기 후보 · 설정 점검 · 시험 출력의 원본 보존과 판본 미생성 ·
제출본만 · 개인 초안 · 근거 ID · AI 문체 미노출 · 넘침 과제 · 초안 뒤 바뀐 줄 · 시험 통과 · 실패 · 미판정 · 비교용 · 팀장 전용 · 다른 사람 결과 · 같은 시료 재측정 ·
작성기 완료 낮춤 · 보드 기록 검증 · 실물 동작 · 기록 대기 제외 · 팀장 전용 주소), `tests/test_platform_4700_weekly_collect.py`, 기존 주간보고 · 시험 대조 · 보드 기록 시험,
`npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
화면 자료 `scripts/shots/fixtures/scenarios/admin.json` 의 `/api/admin/weekly/board` 는 실제 서버 코드의 답(합성 팀원 3명)이고 `npm run shots -- --only admin-weekly` 로 볼 수 있다.

미검증: 실제 브라우저 화면(이 작업 환경에 Chromium 이 없다), 실제 등록 양식으로 시험 출력 · 초안을 PowerPoint 에서 연 모양과 줄 넘침, 실제 팀원 제출, 운영 서버.
범위 밖: 시범 참여자에게만 여는 설정과 실제 전송 끈 시험 모드(10장 1절 5), 목 · 금 휴무 주의 예외 일정(10장 2절), 넘친 줄의 축약안 · 이어지는 쪽(10장 5절 6), 공동 담당 과제의 사람별 AX 과제 범위.
사람이 할 일: 서버 PC 관리 콘솔 「주간보고 취합」에서 등록 양식 이름 · 올린 때가 최근 보고와 같은지 보고, 과제 하나로 [시험 출력] 해 PowerPoint 에서 자리를 확인한다.
「양식에 없음」 · 「이름이 조금 다름」 과제를 정리하고 AX 과제를 잇는다. 다음 행동: 시범 2주(계획안 10장 6절).

## Platform 4.69.0 · 첫 화면 일정 판 · 축약 달력 · 너비별 코파일럿 단추 · Claude Code · a8b57a7(#154) 위 · claude/platform-4690-home-calendar

전 분야 통합 상세실행계획안의 UX-01. [ADR 070](adr/070-width-contract-home-calendar.md). 새 화면 `components/HomeSchedule.tsx`(일정 판 · 축약 달력 · 고른 날 목록),
계산 `lib/compactCal.ts`(판 폭 → 모양 · 날짜 칸 · 번호로 세기 · 시작 · 계속 · 키 이동 · 읽는 말), `lib/fabLift.ts` · `hooks/useFabLift.ts`(단추가 가린 본문 단추 위로 비키기),
`lib/widthTier.ts`(네 구간), `styles/home-cal.css`. 바꾼 곳: `MorningDesk` · `DeskNow`(오른쪽 열 맨 위), `GlobalCopilot`(768~1,279px 서랍 · 비키기), `optical-motion.css`(56 · 60px · 넓은 화면 자리),
`design-tokens.css` · `index.css` · `AppShell` · `StatusHome`(본문 최대 폭 `--page-max`, 1,920px 이상 1,680px), `ScheduleCalendarPage`(`#calendar?date=` 만으로 날짜 옮기기).

자동: `tests/test_platform_4690_home_calendar.py`(판 폭 문턱 · 다음 달까지의 칸 · 번호로 세기 · 같은 번호 두 번 · 시작 · 계속 · 끝날 제외 · 긴 한글 · 긴 영문 · 읽는 말 · 키 이동 · 달 끝 날짜 · 언제 글 ·
단추 비키기 · 너비 구간 · 연결 자리 · CSS 규칙), 관련 화면 시험 28개 파일 350건, `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
jsdom(저장소 밖 임시 설치)으로 실제 부품을 그려 판 폭 700 · 300 · 195px 의 세 모양, Tab 으로 들어오는 칸 하나, → · Enter · Esc · PageDown, 다시 그린 뒤 고른 날 유지를 확인했다.
화면 자료 `scripts/shots/fixtures/scenarios/home-calendar.json`(합성)은 `npm run shots -- --only desk-calendar,today-calendar` 로 볼 수 있다.

미검증: 실제 브라우저 화면(이 작업 환경에 Chromium 이 없어 그림을 뽑지 못했다) — 320 · 390 · 1,280 · 2,560px 와 200 · 400% 확대의 겹침, 단추가 비키는 모습(jsdom 에 elementsFromPoint 가 없다),
768~1,279px 서랍의 열고 닫힘, 화면 낭독기, 실제 일정 자료, 운영 서버.
범위 밖: 휴대폰 달력 화면의 날짜 고르기를 새 축약 달력으로 바꾸기, 일정의 장소 칸(자료에 없다), 실물 연결 그림(UX-02).
다음 행동: 배포 뒤 첫 화면에서 판을 좁힌 창(약 400px)과 브라우저 200% 확대로 한 주 목록이 되는지, 키보드만으로 날짜 → 목록 → AI에게 묻기 → 닫기 → 같은 날로 돌아오는지 본다.

## Engine 4.17.0 · Platform 4.68.0 · AI 요청 관측 · Claude Code · 7e55b81(#153) 위 · claude/engine-4170-ai-observe

전 분야 통합 상세실행계획안의 AI-01. [ADR 069](adr/069-ai-request-observe.md). 새 모듈 `core/ai_observe.py`(의도 · 처리 경로 분류 · 근거 범위 · 호출 · 토큰 · 시간 기록 · 결과당 토큰 · 같은 입력 묶기 · 전후 비교),
`core/ai_observe_routes.py`(주소 · 권한 · 비교 실행 · 판정), 입구 두 곳(`Copilot.chat`, `Engine.handle_event` → `_handle_event`), 라우터 블록 목록 `Router.build_parts`(프롬프트 글은 종전과 같음),
화면 `components/AiObservePanel.tsx` · `lib/aiObserve.ts` · `styles/ai-observe.css`.

자동: `tests/test_engine_4170_ai_observe.py`(계획안 예문의 의도 · 경로 · 예산 · 같은 입력 지문 · 근거 묶음과 뺀 이유 · 원문 미저장 · 결과당 토큰 12,500 → 8,750 과 보류 · 산출 불가 ·
판정 전 제외 · 출처 분리와 누락률 · 재사용 · 개별 시간과 중앙값 · 20건 전 95 백분위 없음 · 예산 초과 · 코파일럿 기록 · 비교 실행과 반복 구분 · 토큰 권한 · 판정 권한과 과제 대조 ·
다른 사람 요청 숨김 · 전후 비교 · 과제 지시 기록과 라우터 근거 · 라우터 프롬프트 불변), `tests/test_platform_4680_ai_observe.py`, `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`.
모델은 모의 LLM 이다(유료 호출 없음). 전체 pytest 결과는 PR 본문과 CI 를 따른다.
화면 자료 `scripts/shots/fixtures/scenarios/ai-observe.json` 은 실제 서버의 답(합성 자료, 모의 모델 답변)이고 `npm run shots -- --only ws-ai-observe` 로 볼 수 있다.

미검증: 실제 브라우저 화면(이 작업 환경에 Chromium 이 없어 그림을 뽑지 못했다), 실제 모델(팀 공용 · 개인 구독)의 토큰 · 시간, 개인 구독 경로에서 사용량 미제공 비율, 운영 서버.
범위 밖: 개인 연결 가용성 · 예약 동의(AI-02), 고정 사례 24건 등록, 처리 경로를 실제로 바꾸는 일(관측만 함), 기록 보관 기간과 정리.
다음 행동: 배포 뒤 과제 하나에서 같은 질문을 두세 번 「비교 실행」하고 답변을 맞음 · 틀림으로 판정해 처리 시간 · 호출 수가 나란히 보이는지 본다.


## Engine 4.16.0 · Platform 4.67.0 · 시험 결과 대조 · Claude Code · 9104042(#152) 위 · claude/engine-4160-lab-compare

전 분야 통합 상세실행계획안의 LAB-01. [ADR 068](adr/068-lab-result-compare.md). 새 모듈 `core/lab_compare.py`(측정 설계 동결 · 열 확인 · 시간축 검사 · 반복 판정 · 원본 · 파생 · 결과 파일 · 비서 기록),
`core/lab_routes.py`(주소 · 권한 · 과제 기준 요구 대조 · 보드 기록 이력 대조), 화면 `components/LabPanel.tsx` · `components/lab/{PlanDialog,RunDialog}.tsx` · `lib/lab.ts` · `styles/lab.css`.

자동: `tests/test_engine_4160_lab_compare.py`(시료 3개 통과 · 실패 · 미판정과 평균 없음 · s · ms · us 같은 판정 · 시간 단위 짐작 금지 · 표본 간격 · 역전 · 중복 · 끊긴 반복과 실패 우선 ·
기록 전부터 켜진 신호 · 포화 · 문턱 단위 · 구간 값 · 기준 미승인 · 승인본 잠금과 새 판 · 열 구성 확인과 재계산 없음 · 원본 바이트 보존 · 비서 기록 · 입력 검사 ·
과제 기준 요구 변경 · 비교용 시료 · 보드 기록 이력 · 권한과 팀장 전용), `tests/test_platform_4670_lab.py`, `npm run build`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
화면 자료 `scripts/shots/fixtures/scenarios/lab.json` 은 실제 서버의 답(합성 파형)이고 `npm run shots -- --only ws-lab` 로 볼 수 있다.

미검증: 실제 브라우저 화면(이 작업 환경에 Chromium 이 없어 그림을 뽑지 못했다), 실제 오실로스코프 · 로거의 내보내기 파일, 실제 시료와 보드 기록, 운영 서버.
범위 밖: 비서(PA-01) 카드로 보내기, 측정 불확도 · 보호 밴드, 광학 점등 측정, 여러 트리거 정렬, 오실로스코프 바이너리 형식.
다음 행동: 배포 뒤 실제 계측 CSV 한 개로 열 해석을 확인하고, 시료 3개(통과 · 실패 · 미판정)를 넣어 08장 5절과 같은 표가 나오는지 본다.

## Engine 4.15.0 · Platform 4.66.0 · 회로 · 부품 연결표 · Claude Code · 0eb80f9(#151) 위 · claude/engine-4150-board-link

전 분야 통합 상세실행계획안의 HW-02. [ADR 067](adr/067-board-link-table.md). 새 모듈 `core/board_link.py`(읽기 · 합치기 · 작업안 계획 · 관계 후보 · 부품 교체 검토),
`core/baselines.py` 의 `put_many` 와 칸 다섯 개, `core/baseline_routes.py` 의 `link/preview` · `link/apply`, 화면 `components/baseline/LinkDialog.tsx` 와 「바뀐 것」의 교체 검토 칸.
main 의 #151(Platform 4.65.0 · Connect 0.16.0 · ADR 066)과 #150(4.61.1)을 받아 다시 빌드했다.

자동: `tests/test_engine_4150_board_link.py`(형식별 읽기 · 단위 · 묶음 참조번호 · 서로 다른 값 · MCU 신호 · 손으로 넣은 값 보존 · 빼기 · 300개 한도 · 관계 후보 ·
커넥터 교체의 풋프린트 · 높이 · 핀 영향 · 단가만 바꿀 때 견적만 · 저항 하나는 그 신호만 · 미리보기는 쓰지 않음 · 낡은 미리보기 거절 · 권한 · AI 실행 글),
`tests/test_platform_4660_board_link.py`, `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
화면 자료 `scripts/shots/fixtures/scenarios/baseline-link.json` 은 실제 서버의 답(합성 자료)이고 `npm run shots -- --only ws-baseline-link,ws-baseline-read` 로 볼 수 있다.

미검증: 실제 브라우저 화면(이 작업 환경에 Chromium 이 없어 그림을 뽑지 못했다), 팀의 실제 KiCad · Altium 내보내기 파일, 실제 과제 자료, 운영 서버. 범위 밖: KiCad 원본 · Altium 원본 읽기,
팀 부품표 등록과 정확한 품번으로 정격 · 높이 제안(HW-01), 3D 모델 높이, 초기 상태 · 제어 방식 판정.
다음 행동: 배포 뒤 실제 보드 하나의 부품표 · 네트리스트 · 좌표 파일로 A판을 읽어 넣고, 부품 하나를 바꾼 B판과 단가만 바꾼 작업안을 비교한다.

## Platform 4.65.0 · Connect 0.16.0 · 기록 엔진을 서버 도구로 · Claude Code · 53f52cb(#150) 위 · claude/platform-4640-board-engine

팀장 요청으로 OpenOCD 를 「공학 툴체인」에 넣고, 기록할 PC 가 서버에서 받게 했다. [ADR 066](adr/066-engine-from-server.md). 새 모듈 `core/flash_engine.py`(묶기 · 확인), Connect 의 `BoardEngine`(대조 · 풀기).
판을 올릴 때는 매니페스트의 `version` · `artifacts` · `bundle_sha256` 과 `Connect.cs` 의 `BoardEngine` 두 값을 함께 바꾼다. 시험이 둘을 대조한다.

자동: `tests/test_platform_4650_flash_engine.py`, `tests/test_platform_4630_fw_flash.py`, `connect/windows/BoardTests.cs`. 실제 Windows 배포본을 받아 지문을 대조하고, 서버가 묶은 것을 Mono 에서 풀었다. 같은 판의 Linux 배포본으로 기록 스크립트의 문법과 멈추는 순서를 확인했다(보드 명령은 대역).

미검증: 운영 서버의 실제 설치, Windows PC 에서 받기와 `openocd.exe` 실행, 실제 GD-Link 와 보드. 다음 행동: 배포 뒤 「공학 툴체인」에서 OpenOCD 를 설치하고, 부하를 분리한 보드 한 대로 시험한다.

## Platform 4.64.1 · 라이브 오피스 조명 단추 · Claude Code · 7756051(#148) 위 · claude/platform-4611-office-light-switch

[ADR 063](adr/063-office-room-art.md) 의 「낮과 밤」을 고쳤다. 개인 화면 설정에 `office_lights_off` 를 더하고, 오피스 장면 안에서만 색이 바뀐다(`OfficeNight` · `.office-stage[data-night]`).

자동: `tests/test_platform_4641_office_switch.py`, `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 전체 pytest 는 CI 를 따른다.
실제 부품을 jsdom 으로 돌려 단추를 눌러 끄고 켜는 동안의 장면을 뽑아 보았다(두 방이 한 번씩만 받아진다).

미검증: 실제 브라우저의 1440px · 390px 화면, 휴대폰의 단추 자리, Safari. 다음 행동: 배포 전 실제 화면에서 끄고 켜 본다.

## Engine 4.14.0 · Platform 4.64.0 · 과제 기준판과 변경 영향 · Claude Code · 29e8108(#149) 위 · claude/engine-4140-project-baselines

전 분야 통합 상세실행계획안의 첫 단위 BASE-01 · BASE-02. [ADR 064](adr/064-project-baselines.md). 새 모듈 `core/baselines.py`(저장 · 영향 판정), `core/baseline_routes.py`(주소 · 권한),
화면 `components/BaselinePanel.tsx` · `components/baseline/*` · `lib/baseline.ts` · `styles/baseline.css`.

자동: `tests/test_engine_4140_baselines.py`(판본 섞임 없음 · 위치와 단가의 영향 차이 · 미확인 · 승인본 잠금 · 권한 · 가림 · AI 실행 글), `tests/test_platform_4640_baseline_card.py`, `npm run build`, `design-lint --strict`, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
실제 서버와 Chromium 으로 첫 기준 만들기 → 팀장 승인 → B판 작업안 → 위치 변경 → 다시 확인 → 값을 또 바꾸면 확인이 풀림 → A판 값 그대로를 합성 자료로 확인했고, 1440px · 960px · 390px 화면을 보았다.

미검증: 운영 서버 PC 의 실제 DB, 실제 과제 자료, 실제 휴대폰, 실제 모델이 기준값을 따르는지. 보드 기록(ADR 065)과의 연결은 두 기능을 실제 저장소로 함께 돌려 확인했다. 기록용 HEX 는 아직 기준 항목에 파일로 고를 수 없다(펌웨어 소스와 입력자료만). 범위 밖: 회로 · 부품표에서 핀과 좌표를 자동으로 읽기(HW-02), 과제에서 빠진 사람의 확인 책임 넘기기(COL).
다음 행동: 배포 뒤 과제 하나에서 A판 기준을 만들고 부품 좌표 하나를 바꿔 본다.

## Platform 4.63.0 · Connect 0.15.0 · 보드 기록 · Claude Code · a84d57e(#147) 위 · claude/platform-4630-board-write

전 분야 통합 상세실행계획안의 FW-01 · FW-02(이미 있는 HEX 만). [ADR 065](adr/065-local-board-write.md). 새 모듈 `core/fw_flash.py`, 화면 `components/fw/FwFlash.tsx`, Connect 의 `BoardWriter` · `OpenOcdPort` · `BoardJournal`.
4.62.0 · ADR 064 는 #148 이 쓴다. 두 PR 은 버전 파일 · 변경 이력 · `dashboard/dist` 가 겹치므로 나중에 합치는 쪽이 main 을 받아 다시 빌드한다. 과제 기준(#148)이 먼저 들어가지 않아도 동작하며, 들어가면 승인한 판본만 기록한다.

자동: `tests/test_platform_4630_fw_flash.py`(서버 규칙, 서버와 PC 의 주고받는 말), `connect/windows/BoardTests.cs`(가짜 OpenOCD 로 정상 · 잘못된 대상 · 전원 끊김 · 답 유실 · 중복 · 되돌리기). 두 번째는 CI 의 Windows 에서도 돈다.

미검증: 실제 보드 · GD-Link · Windows PC 의 기록, 실제 트레이 창, 실제 브라우저의 1440px · 390px 화면. 다음 행동: 부하를 분리한 보드 한 대로 읽기 → 백업 → 기록 → 비교 → 되돌리기를 확인한다. 그전에는 관리자 스위치를 켜지 않는다.

## Platform 4.61.0 · 라이브 오피스 방 · 다시 그린 그림 18장 · Claude Code · 3b6bb74(#146) 위 · claude/platform-4610-office-room

[ADR 063](adr/063-office-room-art.md). 방 그림 10장을 오피스 장면에 연결하고(새 `components/office/{OfficeRoom,SvgRoom}`), 과제 썸네일 6장과 빈 화면 그림 12장을 다시 만들어 바꿨다. 대시보드만 바꿨다.
방 그림의 가구를 옮기면 `office/floor.ts` 의 `BLOCKS` 도 같이 고친다. 선으로 그린 방은 그림을 못 받을 때만 나온다.

자동: `tests/test_platform_4610_office_room.py`, `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 전체 pytest 는 CI 를 따른다.
실제 부품을 jsdom 과 가상 시계로 돌려 쉬는 장면과 실행 장면을 낮 · 밤으로 뽑아 보았다.

미검증: 실제 브라우저의 1440px · 390px 화면, 실제 휴대폰에서의 받는 시간, Safari. 다음 행동: 배포 전 실제 화면으로 낮 · 밤 장면과 구역 점등을 본다.

## Platform 4.60.1 · Codex · ac7c6c2 기준 · 로컬 수정

Connect의 AX 요청에서 Gemini 기본 반복 승인을 해제하고 기존 명시적 제한과 PC 동의를 유지했다. 구독 연결 화면, 설정 저장 알림과 개인·관리·과제 설정 재조회, 브라우저 표시 설정 동기화를 수정했다. Connect 실행 파일은 그대로다.

임시 시험 경로에 watchdog을 추가해 test_platform_460 및 test_connect 19건 통과. Gemini 기본값·기존 제한·해제와 본인 대상 이벤트 생성 확인. dashboard npm ci 및 빌드 성공. 전체 회귀, 실제 로그인·진행 중 승인창, 두 PC 동시 반영, 운영 배포는 미확인이다. 다음은 본인 계정의 두 화면에서 설정 변경 후 새 리서치 작업과 저장 중 편집 보존을 확인한다.

## Platform 4.60.0 · 살아 있는 라이브 오피스 · Claude Code · cb8dd7b(#144) 위 · claude/platform-4600-office-alive

[ADR 062](adr/062-living-office.md). 쉬는 동안 · 일하는 동안의 움직임과 길 찾기를 넣었다. 대시보드만 바꿨다(새 `components/office/{crew,floor,walk,useCrew}`, `useAct` 는 없앴다).
언제 무엇을 할지는 `crew.ts` 한 곳이 정하고, 빈도 · 한꺼번에 움직이는 사람 수는 그 파일 위쪽의 표와 상수로 조절한다.

자동: `tests/test_platform_4600_office_alive.py`(가짜 시계로 몇 분의 장면을 돌려 길 · 속도 · 겹침 · 순간 이동 · 완료 한 번 · 멈춤을 본다), `tests/test_platform_4580_office_characters.py`, `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 전체 pytest 는 CI 를 따른다.
실제 부품을 jsdom 과 가상 시계로 돌려 쉬는 장면 30초와 실행 장면 42초를 그림으로 뽑아 보았고, 이펙트와 캐릭터 자리의 어긋남이 0 인 것(순번을 기다리며 옆자리로 걷는 경우 포함)을 확인했다

미검증: 실제 브라우저의 1440px · 390px 화면, 실제 휴대폰의 끊김과 배터리, Safari 의 띠 재생과 걸음. 다음 행동: 배포 전 실제 화면으로 쉬는 장면 1분과 과제 실행 한 번을 본다.

## Platform 4.59.0 · AI 동작 이펙트 · Claude Code · 2eac8d1(#143) 위 · claude/platform-4590-ai-fx

[ADR 061](adr/061-ai-motion-effects.md). Blender 로 만든 이펙트 35장을 실행 카드, 초안 진행 줄, 코파일럿, 작업함 · 최근 결과, 승인 대기, 라이브 오피스에 연결했다. 대시보드만 바꿨다
(새 `components/fx/{fxClips,FxArt,ResultArt}` · `components/CopilotLens.tsx` · `components/office/{OfficeFx,fxRules}` · `hooks/useLinger.ts` · `styles/ai-fx.css`).
오피스 층은 별도 부품이고 `LiveOffice.tsx` 에는 두 줄만 넣었다. 캐릭터의 이동 · 대기 움직임은 다른 작업이 이어서 바꾼다.

자동: `tests/test_platform_4590_ai_fx.py`, `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict`. 전체 pytest 결과는 PR 본문과 CI 를 따른다.
실제 부품을 jsdom 에서 돌려 접수 → 대기 → 실행 → 완료 → 사라짐, 내 AI 단계, 승인 뒤 문 열림, 렌즈의 찾기 → 답 → 멈춤, 작업함 도착, 오피스의 시작 · 통과 · 넘겨주기 · 오류 · 대기,
새로 연 화면에서 한 번 동작이 나오지 않음, 움직임 줄이기에서 띠를 받지 않음, 그림을 못 받으면 예전 표시로 돌아감을 확인했다.

미검증: 실제 브라우저의 1440px · 390px 화면, 실제 휴대폰에서의 끊김, Safari 의 띠 재생, 실제 AI 실행과의 연결. 다음 행동: 배포 전 화면에서 과제 지시 하나를 실행해 접수부터 완료까지 본다.


## Platform 4.58.0 · 라이브 오피스 캐릭터 10명 · Claude Code · 130d77a(#142) 위 · claude/platform-4580-office-characters

[ADR 060](adr/060-office-character-sprites.md). Blender 로 만든 캐릭터 10명(그림 270장)을 오피스 장면, 캐릭터 꾸미기, AI 분석 흐름도에 연결했다. 대시보드만 바꿨다
(새 `components/office/{sprites,Sprite,useAct}` · `lib/recolor.ts` · `styles/office-sprite.css`). 도형 캐릭터 · 테마 · 소품 · 그림 올리기와 `office-characters-v1` 은 팀장 결정으로 없앴다. 4.57.0 을 두 작업이 함께 쓴 이력을 정리하고 #142 를 제목으로 나눴다.

자동: `tests/test_platform_4580_office_characters.py`, 전체 pytest(파일 순서를 섞어 세 묶음으로 동시에 돌린 결과 1,346건 통과 · 3건 실패, 실패한 3건은 파일별로 돌리면 통과. 본 순서의 결과는 CI 를 따른다), `npm run build`, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과.
실제 부품을 jsdom 에서 돌려 걷기 → 작업 → 완료 · 오류 한 번 → 멈춤, 쉬는 동작, 색 고르기, 예전에 소품 · 그림을 고른 설정도 새 캐릭터로 보이고 저장값이 남는 것, 움직임 줄이기에서 띠를 받지 않음,
그림을 못 읽으면 두 번 요청한 뒤 그림자만 남는 것, 흐름도 얼굴과 팀장 승인 표를 확인하고 장면을 그림으로 뽑아 10명을 보았다.

미검증: 실제 브라우저의 1440px · 390px 화면, 실제 휴대폰에서의 끊김, Safari 의 띠 재생. 다음 행동: 배포 전 `npm run shots -- --only office` 또는 실제 화면으로 장면 · 꾸미기 창 · 흐름도를 본다.

다음 묶음(그림 미제작): AI 동작 효과 · 오피스 방 배경 · 결과물 그림. Blender 원본과 제작 사양서는 저장소 밖에서 관리한다.

## Platform 4.57.0 · 라이브 오피스 캐릭터 · Codex · 64fdd05에서 시작 · faaf734에 통합

[라이브 오피스 검토안](PLAN_LIVE_OFFICE_BLENDER_2026-12-29.md)의 첫 단계. 캐릭터 3종과 WebP 9장을 적용했다. 합성 화면 PC 1440px·모바일 390px에서 표시 및 업로드 후 새로고침을 확인했다. 계정별 저장·격리 관련 8건과 최종 대시보드 빌드, 디자인 검사 통과. 전체 Windows 실행은 1281건 통과, 18건 건너뜀, 13건 실패였다. 이 중 오피스 문장 글자 크기 검사 1건은 수정 후 통과했고, 디자인 검사 2건은 UTF-8로 재실행해 통과했다. 다른 영역의 Windows 전체 시험 결과는 별도 확인이 필요하다. 운영 및 실제 팀원 기기는 미검증이다. 상용 모델 라이브러리는 후속 단계다.

## 라이브 오피스 Blender 캐릭터 검토 · Codex · 64fdd05에서 시작 · faaf734에 통합

[Blender UI/UX 검토안](PLAN_LIVE_OFFICE_BLENDER_2026-12-29.md)에 전신 캐릭터, 개인 이미지와 승인된 모델, 모바일 상태 목록을 제안했다. 운영 버전과 소스, 1440px·390px 합성 화면을 확인했다. 첫 제작은 회로·기구·기술 검토 캐릭터 3종이다. 실제 캐릭터 가독성과 개인 설정 저장은 구현 후 확인한다.

## Engine 4.13.0 · Platform 4.57.0 · 주간보고 코파일럿 1차 · Claude Code · 64fdd05(#137) 위 · claude/engine-4130-weekly-pr1-evidence

[계획안](PLAN_AX_COPILOT_WEEKLY_FIRST_2026-12-29.md) 8절 PR 1(기반). [ADR 059](adr/059-weekly-copilot-personal-draft.md). 새 모듈 `core/weekly_evidence.py`,
`core/weekly_report.py` 에 과제 연결 · 개인 초안 · 제출 근거 표, `core/weekly_flow.py` 에 설정 점검 · 초안 화면 자료 · 초안 제출.

자동: `tests/test_engine_4130_weekly_evidence.py` 12건(가상 팀원 2명 · 합성 과제). 기존 주간보고 시험 19건 그대로 통과. 전체 pytest 는 PR 본문과 CI 를 따른다.

미검증 · 사람이 할 일(계획안 2절 시작 조건): 서버 PC 관리자 화면에서 실제 운영 양식의 파일명 · 등록일 · 실적 / 계획 영역을 대조하고,
보고 과제마다 담당자와 AX 과제를 한 번 연결한다(`GET /api/admin/weekly/setup` 이 빠진 곳과 후보를 보여 준다). 사무실 PC 기본 DB 사전 조회에서 양식 · 활성 과제가 0건이었으므로
등록 이력과 실행 프로세스의 저장소가 같은지 먼저 확인한다.

PR 2(개인 AI) · claude/engine-4130-weekly-pr2-personal-ai: `core/weekly_writer.py` · `core/weekly_copilot.py`, Connect 슬롯 `try_run_scheduled`, 정시 작업 `weekly_prepare`.
자동: `tests/test_engine_4130_weekly_ai.py` 9건(가짜 작성기 · 합성 PC, 공용 LLM 호출 시 실패하는 대역). 미검증: 실제 개인 구독 한 계정으로
초안 → 수정 → 제출까지(계획안 8절). 확인하지 않은 공급자는 검증 완료로 표시하지 않는다. 

PR 3(목요일 제출) · claude/engine-4130-weekly-pr3-thursday: Slack 초안 확인 창 · 질문 선택지, 웹 「주간보고 초안」 카드, 정시 작업 `weekly_nudge`(목 17:00).
자동: `tests/test_engine_4130_weekly_thursday.py` 9건, `npm run build` · `design-lint --strict` 0건 · `lint:impeccable -- --strict` 통과. 미검증: 실제 Slack 에서 라디오 선택지 창,
휴대폰 폭의 카드 배치, 실제 개인 구독으로 수정안.

PR 4(금요일 취합) · claude/engine-4130-weekly-pr4-friday: 제출본만 취합 · 상충 수치 · 미제출 · 재제출 갱신 필요 · 원본 보존 · 개인 초안 30일 보관.
자동: `tests/test_engine_4130_weekly_friday.py` 6건. 미검증: 실제 등록 양식으로 PowerPoint 에서 연 줄 넘침.

사람이 할 일 · 출시 판단(계획안 8절): 실제 개인 구독 한 계정으로 초안 → 수정 → 제출 → 등록 양식 미리보기를 한 번 확인한다(실제 팀 전송은 분리).
자원한 팀원 2 ~ 3명으로 2주 시범(첫 주는 본인에게만 초안, 다음 주 본인 확인 제출). 오발송 · 타인 자료 노출 · 근거 없는 완료 기록이 나오면
자동 작성(`weekly_ai_settings.enabled`)을 끄고 기존 직접 입력과 팀 취합을 유지한다.

## Platform 4.56.0 · Blender 실험대 에셋 · Codex · 62b675b 기반

과제 프리셋 6종, 빈 상태 12종, 계정 화면 2종, 기구 뷰어 HDR 1종을 연결했다. Blender 원본은 저장소 밖에서 관리한다. Engine과 Connect는 유지했다.

로컬 빌드와 에셋 관련 pytest 4건 통과. 합성 승인 대기 계정으로 1440px와 390px 화면을 비교하고 Blender에서 내보낸 예제 GLB로 PMREM 생성 및 바닥 그림자를 확인했다. 실제 사용자 기기와 운영 환경은 미확인이다. 다음 단계는 배포 전 기존 기구 과제의 단면 보기와 모바일 실기기 확인이다.

## Platform 4.55.0 · 모바일 2단계 · Claude Code · claude/platform-4550-mobile-stage2

「RD-AX 모바일 UI/UX 검토」 2단계 6 ~ 10번: AI 비서를 하단 메뉴 가운데로, 과제 탭 칩과 본문 밀기, 달력 밀기, 과제 줄 길게 누르기 빠른 메뉴, 완료 보상. 대시보드만 바꿨다(새 `hooks/useSwipeTabs.ts` · `lib/projectQuick.ts` · `styles/reward.css`). 새 라이브러리 없음.

자동: `tests/test_platform_4550_mobile_stage2.py` 4건, 전체 pytest, `npm run build`, `design-lint --strict` 0건. 결과는 PR 본문과 CI를 따른다.

미검증: 실제 iPhone · Android 에서 길게 누르기와 스크롤의 구분, 본문 밀기와 iOS 뒤로가기 몸짓의 충돌, Android 진동 세기. 다음 행동: 배포 뒤 휴대폰에서 과제 줄을 길게 눌러 빠른 메뉴를 열고, 과제 화면 본문을 좌우로 밀어 탭이 바뀌는지 확인한다.

## Platform 4.54.0 · 레이아웃 3단계 · Claude Code · 4.53.0(#134) 위 · claude/platform-4530-layout-stage3

근거: 「RD-AX 레이아웃·가독성·디테일 검토」 3단계. 상태 표시 안내(`components/StatusLegend.tsx`), 지식·기준 관리 탐색 한 겹(대기함이 왼쪽 목록의 첫 구역), 문장 13px → 14px(13곳, DESIGN.md 기준). 서버 · DB 변경 없음.

자동: `tests/test_platform_4530_layout_stage3.py` 3건, 관리 화면 구조 시험 1건 갱신, 전체 pytest 1,286건 통과, 디자인 검사 통과, 조작 검사 실패 5건(main 과 같은 5건). 실제 Chromium 에서 표시 안내 창 · 팀 현황 머리 · 지식·기준 관리 화면을 확인했다.

미검증: 실제 Windows 화면, 팀원이 표시 안내를 찾는지. 다음 행동: 배포 뒤 사이드바 「정식 과제」 옆 ⓘ 를 눌러 다섯 표시의 뜻을 보고, 지식·기준 관리에서 대기함과 관제를 왼쪽 목록으로 오가 본다.

## Platform 4.53.0 · 레이아웃 2단계 · Claude Code · 4198c98(#130) 위 · claude/platform-4520-layout-stage2

근거: 「RD-AX 레이아웃·가독성·디테일 검토」 2단계. 작업실 탭 주 5 + 도구 4, 분할 창 아이콘 사이드바, 사이드바 하단 한 줄, 빈 개요서 한 줄, 휴대폰 병목 배지, 데스크 오른쪽 열 따라오기. 서버 · DB 변경 없음.

자동: `tests/test_platform_4520_layout_stage2.py` 4건, 전체 pytest 통과, 디자인 검사 통과, 조작 검사 실패 5건(main 과 같은 5건). 실제 Chromium 960 · 1440px 에서 아이콘 사이드바 · 이름표 · 도구 묶음 · 오른쪽 열 따라오기를 확인했다.

미검증: 실제 Windows 분할 창, 화면 낭독기에서 아이콘 사이드바 이름 읽기, 팀원 사용감. 다음 행동: 배포 뒤 960px 창에서 사이드바 아이콘에 마우스를 올려 이름표를 보고, 과제 하나에서 「도구」 묶음 탭을 눌러 본다.
## Platform 4.52.0 · Slack 알림 링크를 과제 · 항목 단위로 · Claude Code · 5094917(#133) 위 · claude/platform-4470-slack-deeplinks

모바일 UI/UX 검토 1단계 3번. 새 모듈 `core/deep_links.py`, 화면은 `layouts/AppShell.tsx`(주소 뒤 값 허용) · `pages/ScheduleCalendarPage.tsx`(`?item=&date=`) · `components/UrgentTaskPanel.tsx`(`?task=`)만 고쳤다. 모바일 검토의 나머지 1단계(햅틱 · 스와이프 등)는 다른 작업에서 같은 화면 파일을 고칠 수 있으니 병합 순서를 맞춘다.

자동: `tests/test_platform_4520_slack_deeplinks.py` 4건, `tests/test_v0621.py` 링크 기대값 갱신. 대시보드 빌드 · 디자인 검사 통과.

미검증: Slack 앱 안 브라우저에서 링크를 열 때 Cloudflare Access 로그인 뒤 주소 뒤 값이 유지되는지, 휴대폰에서 달력 시트가 바로 열리는지. 다음 행동: 배포 뒤 병목 하나를 등록해 [달력에서 보기]를 휴대폰 Slack에서 눌러 본다.

## Platform 4.51.0 · 현황 홈 마우스 반응 · 살아 있는 AX 코파일럿 · Claude Code · b7db936(#132) 위 · claude/platform-4510-home-motion

[ADR 058](adr/058-rare-moment-motion.md) 보완 2. 새 파일 `styles/motion-hover.css` · `styles/copilot-alive.css` · `lib/scramble.ts` · `lib/copilotLife.ts` · `components/Scramble.tsx`. 서버 · DB 변경 없음, 새 라이브러리 없음. 효과 3종(Rectangle out · Wobble bottom · Text scramble)은 원본 코드가 가입해야 보여 설명을 기준으로 직접 만들었다.

자동: `tests/test_platform_4510_home_motion.py` 6건, 배지 색 시험 1건 갱신. 전체 pytest 통과. 자정 넘어 실패하던 날짜 시험 2건은 `core/bottlenecks.py`가 서버 시간대 날짜를 써서 생긴 문제라 서울 날짜로 고쳤고, 같은 가정을 하던 `test_v085.py` · `test_v09.py`의 오늘도 서울 날짜로 맞췄다(TZ=UTC · Asia/Seoul 양쪽 통과), 디자인 검사 2종 통과, 캡처 110장 가로 넘침 0, 조작 검사 실패 5건(main 과 같은 5건). 실제 Chromium 에서 바탕 채움 · 아이콘 흔들림 · 글자 뒤섞임 · 판 손전등 · 줄 펼침 · 그림 기울기, 코파일럿 인사 · 깜빡임 · 두리번거림 · 깡충 · 움츠림을 확인했다. 현황 홈 두 열 제목 위치 차이 7px → 1px.

미검증: 실제 Windows Edge · Chrome 의 체감, 새 답 도착 때의 깡충(시험에서는 속성을 직접 붙여 확인), 팀원의 사용감. 다음 행동: 배포 뒤 현황 홈에서 단추 · 메뉴 위에 마우스를 올려 보고, 코파일럿에 질문을 보내 끄덕임과 답 도착 때 깡충을 확인한다.

## Platform 4.50.0 · 디자인 · 애니메이션 다듬기 · Claude Code · cb29cdb(#131) 위 · claude/platform-4500-motion-polish

[ADR 058](adr/058-rare-moment-motion.md) · [Platform 이력](CHANGELOG_PLATFORM.md) 4.50.0. 대시보드만 바꿨다. 새 파일 `lib/reveal.ts` · `components/Reveal.tsx`, 움직임 규칙은 `motion-response.css` 4구역, 곡선은 `design-tokens.css` `--ease-spring`. 새 라이브러리 없음(사용자가 설치를 승인했으나 필요하지 않았다).

자동: `tests/test_platform_4500_motion_polish.py` 5건, 전체 pytest 1,273건 통과 · 16건 건너뜀, `npm run build`, `design-lint --strict` 0건. 합성 자료와 Chromium 131로 캡처 157장 가로 넘침 0, 4.49.0 캡처와 픽셀 차이 0(배치 그대로), 조작 검사 실패 5건은 수정 전 main 과 같은 5건. 데스크 줄 지연(두 번째 묶음 120ms) · 0.9초 뒤 해제, 코파일럿 조리개 이동(최대 3px) · 복귀, 비용 그래프의 clip-path 해제를 브라우저에서 확인했다.

미검증: 실제 휴대폰에서 튕기기 감도(650px/s), 실제 운영 자료에서 숫자가 바뀌는 빈도, Safari 의 `@starting-style`(17.5 이상) 표시, 할 일 완료 표시(합성 자료로 마지막 할 일을 끝내는 흐름은 돌리지 않음). 다음 행동: 배포 뒤 PC에서 데스크를 처음 열어 차례 등장을, 휴대폰에서 줄을 짧게 튕겨 처리를 확인한다.

## Platform 4.49.0 · 레이아웃 · 가독성 1단계 · Claude Code · 696be16(#129) 위 · claude/platform-4490-layout-readability

[Platform 이력](CHANGELOG_PLATFORM.md) 4.49.0. 대시보드만 바꿨다(코파일럿 단추 접기, `.measure` 설명 문단 폭, 손가락 화면 44px 규칙 `instruments.css` 32구역). 4.48.0 은 #130(Slack 알림 링크)이 쓰고 있어 4.49.0 으로 올렸다. 두 PR 은 대시보드 파일이 겹치지 않으며 버전 파일만 겹친다.

자동: `tests/test_platform_4490_layout_readability.py` 3건, 전체 pytest 1,268건 통과 · 16건 건너뜀, `npm run build` 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 합성 자료와 Chromium 131로 캡처 157장 가로 넘침 0, 조작 검사 실패 5건은 수정 전 main(696be16)에서도 같은 5건이다. 내려 읽을 때 코파일럿 단추 폭 142 → 56px, 휴대폰 44px 미만 조작부 232 → 92개를 측정했다.

미검증: 실제 휴대폰 · 태블릿(손가락 화면 판정과 버튼이 커진 줄의 배치), Windows 브라우저, 운영 배포. 다음 행동: 배포 뒤 PC에서 긴 화면을 내려 코파일럿 단추가 둥글게 접히는지, 휴대폰에서 과제 계획의 단계 버튼 · AI 칩을 눌러 본다.

## Platform 4.47.0 · 휴대폰 손맛 1단계 · Claude Code · 03e4cbd(#128) 위 · claude/mobile-stage1-haptics-swipe

모바일 UI/UX 검토 1단계 중 네 건: 진동 공통 모듈과 끄기 설정, 내 업무 데스크 · 긴급업무 줄 밀기, 당겨서 새로고침 확대, 홈 화면 설치 카드. 새 파일 `lib/haptics.ts` · `lib/deskSnooze.ts` · `lib/install.ts`. 서버 · DB 변경 없음. Slack 알림 링크 통일은 4.4 Slack 작업에서 맡는다.

자동: 전체 pytest 통과, `tests/test_platform_4470_mobile_touch.py` 7건, `npm run build`, `design-lint --strict` 0건, 390×844 모바일 캡처 51장(가로 넘침 0). 합성 화면에서 데스크 두 번째 줄을 왼쪽으로 밀어 「내일 다시」 · 5초 실행 취소 · 진동 순서(tick → confirm)를, 일정 화면에서 당겨서 새로고침 표시를 확인했다.

미검증: 실제 Android 기기의 진동 세기, iPhone Safari · 홈 화면 앱에서 밀기와 당기기, Android Chrome이 설치 제안(beforeinstallprompt)을 보내는지(서비스 워커가 없어 보내지 않으면 카드는 메뉴 안내로 남는다). 다음 행동: 배포 뒤 팀원 휴대폰 한 대씩(Android · iPhone)으로 데스크 줄 밀기 · 긴급업무 내 할 일 끝내기 · 진동 끄기를 확인한다.

## Platform 4.46.0 · @AX 프로세스 도우미와 회사 절차 문서 · Claude Code · 7802e09(#126) 위 · claude/platform-4460-process-helper

[ADR 057](adr/057-process-helper-procedures.md). 4.4 계획안의 「4.45 프로세스 도우미」 단계. 새 모듈 `core/procedures.py` · `core/procedure_helper.py` · `adapters/slack_procedures.py`, 새 표 `procedures` · `procedure_asks`. 멘션(`adapters/slack_app.py`)과 Assistant DM(`adapters/slack_assistant.py`) 앞단에서 절차 질문만 가로챈다.

자동: `tests/test_platform_4460_process_helper.py` 11건(합성 절차 · 가짜 Slack). 전체 pytest는 PR 본문과 CI를 따른다.

미검증: 실제 Slack 에서 멘션 · DM 판정, 평가 창, 작성 담당 DM, 3,000자 근처 본문 등록. 다음 행동: 배포 뒤 팀장이 App Home [절차 추가]에 우선 10건을 붙여 넣고 작성 담당을 고른다. 본문이 올라온 절차부터 DM 으로 물어 보고, 「등록된 절차 없음」 질문이 팀장 목록에 쌓이는지 확인한다.

## Platform 4.45.1 · 내 업무 데스크 할 일 상자 제거 및 제목줄 분광선 위치 교정 · Antigravity · 7802e09(#126) 위 · fix/desk-title-clean-4451

`DeskNow`와 `ProjectWorkspace`의 가로 `flex-wrap` 머리줄 내부에 있던 `.light-beam-rule`을 머리줄 바깥 아래로 분리하고 `1px` 전체 폭 구분선(청록 → `--c-line`)으로 정돈해 제목 옆 허공에 선이 뜨던 현상을 해결했다. 또한 `.trail .stop[data-lead] > .trail-row`에 덧씌워졌던 분홍 테두리 상자와 이중 색 광점 고리, `.hotspot-row`의 상시 배경색을 제거해 4.30.0 흰 실험대 여백을 복원했다. 서버 · DB 변경 없음.

자동: `design-lint --strict` 0건, `lint:impeccable -- --strict` 0건, `npm run build`, 브라우저 캡처 및 관련 pytest 통과.

## Platform 4.45.0 · AX 알림 · 승인을 Slack DM 에서 처리 · Claude Code · f2c4beb(#125) 위 · claude/platform-4450-slack-actions

[ADR 056](adr/056-slack-dm-actions.md). 4.4 계획안의 「4.44 알림 · 승인 이관」 단계. 새 모듈 `core/slack_actions.py` · `adapters/slack_actions.py`. 표 변경 없음. 게이트 열림(`engine._set_gate`) · 결정(`engine.resume`)에 Slack 훅을, `notify_person` 에 블록 · ref 를 더했다.

자동: `tests/test_platform_4450_slack_actions.py` 7건(가짜 Slack · 고정 시계 · 합성 과제). 전체 pytest는 PR 본문과 CI를 따른다.

미검증: 실제 Slack에서 DM 버튼 · 기한 조율 창 · 승인 뒤 과제 스레드 결과 게시, 승인 권한자가 여럿일 때 동시 누름. 다음 행동: 배포 뒤 합성 과제로 승인 대기를 만들어 팀장 DM에서 [승인]을 눌러 보고, 협조 요청 하나를 Slack으로 수락해 본다.

## Platform 4.44.1 · 일정 및 공통 화면 가독성 · Codex · 793c410 기반

- 모바일 월간의 날짜 선택과 건수를 한 칸에 모았다. 키보드로 날짜를 선택할 수 있고, 같은 달에서 다른 날을 보다가도 「오늘」로 돌아올 수 있다.
- 좁은 PC 월간·주간은 제목과 상태 위주로 표시한다. 일정 목록과 더 보기, 상세에서 전체 내용을 읽을 수 있다. 연간·기간 요약의 긴 글자 줄바꿈과 시간표 일정의 겹침을 정리했다.
- 기간·과제 전환 때 이전 응답이 새 화면을 덮는 경우를 막고, 기간 첫날에 시작하고 끝나는 시각 일정의 목록·건수를 바로잡았다.
- Chrome에서 합성 일정으로 320px 모바일 월간과 960px PC 월간·주간·목록·연간을 확인했다. 큰 글자에서 붐비는 주의 높이는 868px에서 273px로 줄었다. 모바일 날짜 선택·오늘 복귀, PC 더 보기·상세, 같은 시간의 두 일정 배치를 확인했다. 관련 시험 5건과 대시보드 빌드를 통과했다. 운영 확인은 배포 뒤 진행한다.

### 공통 화면 점검 · Codex · b4fc821 기반

- Chrome 합성 데이터와 큰 글자에서 320px 모바일·960px 분할 창을 우선 확인했고, 1920px에서도 주요 배치를 대조했다. 범위는 현황 홈·과제 목록과 작업실·긴급 업무·리서치·변경 이력·AI 연결·개인 설정·관리 화면·코파일럿이다.
- 좁은 작업실에서 화면을 한 번에 고르게 하고 과제 진행 요약은 개요에 배치했다. 조치가 필요한 AI 작업은 다른 과제 화면에서도 열린다. 산출물 분류와 변경 이력의 사람 필터도 좁을 때 전체 선택지를 펼쳐 볼 수 있다.
- 현황 홈은 우선순위가 높은 항목을 모두 보이고 나머지를 더 보기로 접었다. 제목·이유·동작 칸을 카드의 실제 폭에 맞췄다. 긴 상태 글자와 모바일 하단 고정 영역 간격을 정리했다.
- 변경 후 320px에서 산출물 분류·이력 필터·하단 메뉴 높이, 960px에서 우선순위 항목 유지·펼치기, 1920px에서 작업실 탭을 확인했다. 대시보드 빌드와 디자인 검사 통과. 실제 기기 및 운영 적용은 다음 배포에서 확인한다.

## Platform 4.44.0 · 주간업무보고 양식 등록과 PPT 초안 · Claude Code · 449f559(#123) 위 · claude/platform-4430-weekly-deck

[ADR 055](adr/055-weekly-report-ppt-draft.md). 새 모듈 `core/weekly_deck.py`, 새 표 `weekly_templates` · `weekly_drafts`. `weekly_status`(금 10:00)가 양식이 있으면 초안을 만들어 팀장 DM에 파일로 올린다.

팀장이 보낸 12/28 원본 양식(1쪽, 「실 적」 · 「계 획」 글상자 2개)으로 자리 찾기 · 채우기 · 과제 가져오기(8개, 기타 제외)를 작업 환경에서 확인하고, LibreOffice로 그림을 만들어 원본과 모양을 비교했다. 원본 파일과 그 결과는 저장소에 넣지 않았고, 시험은 같은 모양으로 만든 합성 양식만 쓴다.

자동: `tests/test_platform_4430_weekly_deck.py` 8건, 저장 주소 검사에 새 주소 3개를 분류했다. 전체 pytest는 PR 본문과 CI를 따른다.

미검증: 실제 Slack 파일 입력 창 · DM 파일 업로드, PowerPoint에서 연 초안의 줄 넘침. 다음 행동: 배포 뒤 App Home에서 양식을 올리고 [양식의 과제 가져오기] → 담당자 지정 → [초안 받기]로 빈 초안 모양을 확인한다.

## Platform 4.43.0 · Engine 4.12.0 · Connect 0.14.0 · 개인 Gemini 대표 이미지 · Codex · 1e4350f 기반

- 팀 Gemini 이미지 API는 운영 키의 무료 티어 한도 0으로 요청이 거절됐다. 본인 PC의 등록 Antigravity 계정으로 합성 LED 광학 모듈을 실제 생성했다. Connect의 이미지 전용 실행기에서도 생성된 합성 이미지를 확인했다. Google이 이미지 사용 한도를 반환하면 대시보드에서 안내한다.
- 내 Gemini 버튼은 로그인된 본인 PC의 승인 설정을 따른다. 임시 작업 폴더에서 지정한 Nano Banana 도구와 예시만 쓰고 생성 결과를 미리보기로 전달한다. 적용은 기존 썸네일 저장을 사용한다. [설계 기록](adr/051-project-image-preview.md)
- Connect 소스 업데이트가 적용된 본인 기기에서 운영 화면을 열어 합성 과제의 생성·미리보기·저장을 대조한다. 다른 팀원의 실제 기기 및 로그인은 별도 확인 범위다.

## Platform 4.42.0 · 주간업무보고 과제 · 담당 지정과 Slack 입력 요청 · Claude Code · 4.41.0(#121) 위 · claude/platform-4420-weekly-input

[ADR 054](adr/054-weekly-report-items-slack-input.md). 새 모듈 `core/weekly_report.py` · `core/weekly_flow.py` · `adapters/slack_weekly.py`, 새 표 `report_items` · `weekly_entries` · `weekly_locks` · `weekly_asks`. 정시 작업 `weekly_ask`(목 15:00) · `weekly_remind`(금 09:00) · `weekly_status`(금 10:00)을 등록했다. #121을 포함하므로 #121 다음에 병합한다.

초기 보고 과제 8개는 저장소가 공개이고 고객사 이름이 들어 있어 코드 · 시험 · 문서에 넣지 않았다. 배포 뒤 팀장이 App Home [과제 추가]에 붙여 넣는다. 대시보드 화면은 만들지 않았다(Slack App Home과 API로 관리 · 입력이 끝남).

자동: `tests/test_platform_4420_weekly_input.py` 11건(지어낸 과제 · 고정 시계 · 가짜 Slack), 저장 주소 검사에 새 주소 4개를 분류했다. 전체 pytest는 PR 본문과 CI를 따른다.

미검증: 실제 Slack의 사용자 고르기 · 입력 창 · 제출 뒤 DM 고치기, App Home 블록 수(과제가 많을 때 100개 상한). 다음 행동: 배포 뒤 팀장 App Home에서 과제 8개를 붙여 넣고 담당자를 고른다. 목요일 전에 `GET /api/admin/weekly/status`로 담당 미지정이 없는지 본다. 이어서 4.43(보고서 초안 · PPT 양식)은 양식 결정 뒤 진행한다.

## Platform 4.41.0 · 09:00 아침 브리핑과 연구소 일정 시트 연동 · Claude Code · 4.40.0(#120) 위 · claude/platform-4410-morning-briefing

[ADR 053](adr/053-lab-sheet-sync-morning-briefing.md). 새 모듈 `core/sheet_sync.py` · `core/morning_briefing.py` · `adapters/slack_briefing.py`, 새 표 `sheet_entries` · `sheet_sync_state`. 정시 작업 `sheet_sync`(08:40) · `morning_briefing`(09:00)을 4.40 스케줄러에 등록했다. #120을 포함하므로 #120 다음에 병합한다.

시트 파서는 실제 「이지템 연구소」 시트 구조(12월 시트 내용)로 분류를 확인한 뒤, 시험에는 같은 모양의 합성 자료만 넣었다. 확인 중 「해외 출장」이 휴가 낱말로 잘못 분류되는 경우를 찾아 출장을 먼저 보도록 고쳤다.

자동: `tests/test_platform_4410_morning_briefing.py` 14건(합성 시트 · 고정 시계 · 가짜 Google 응답), 전체 pytest는 PR 본문과 CI를 따른다.

미검증: 실제 서비스 계정으로 시트 읽기(팀장 설정 대기), 실제 Slack의 overflow 메뉴 · 기한 미루기 창, 전용 채널 게시. 다음 행동: 서비스 계정 키와 시트 ID를 넣고 `POST /api/admin/sheet-sync` → `GET /api/admin/briefing/preview`로 오늘 브리핑을 확인한 뒤 스케줄러를 켠다. 이어서 4.42(보고 과제 8개 · 담당자 지정 · 목요일 입력 요청)를 진행한다.

## Platform 4.40.0 · Slack 리듬 공통 기반 · Claude Code · 7320a25(#119) 위 · claude/platform-4400-slack-rhythm

팀장이 확정한 [Platform 4.4 계획안](https://claude.ai/artifact/UteY2ciNbZdKiLhBCkF9xB)의 첫 단계(4.40, 계획안 PR1~PR3를 한 PR로 묶음). [ADR 052](adr/052-slack-rhythm-scheduler-notices.md). 새 모듈 `core/scheduler.py` · `core/personal_notices.py` · `core/slack_blocks.py` · `core/slack_mapping.py`, 새 표 `scheduled_runs` · `scheduler_jobs` · `personal_notices` · `notify_prefs`. `notify_person`의 Slack DM 경로가 정책 대기열로 바뀌었다. Engine 4.11.0 · Connect 0.13.0 유지, 대시보드 화면 변경 없음(버전 숫자만).

확정 결정(12/28): 버전은 4.40.0부터, 브리핑 · 보고 전용 채널 신설, 아침 브리핑 09:00, 일정 시트는 읽기 전용 서비스 계정으로 자동 동기화(4.41), 초기 보고 과제 8개(기타 제외) · 담당자는 팀장 지정(4.42). 남은 결정: 주간보고 PPT 양식(4.43 전), Slack 플랜, 프로세스 도우미 절차 문서 10건(4.45 전).

자동: `tests/test_platform_4400_slack_rhythm.py` 20건(합성 자료 · 고정 시계), 전체 pytest는 PR 본문과 CI 결과를 따른다. 저장 주소 검사(`test_platform_4290_changes.py`)에 새 주소 2개를 분류했다.

미검증: 실제 Slack 워크스페이스에서 App Home 체크박스 · 「다시 점검」, 실제 DM 블록 표시, 운영 PC에서 스케줄러가 Socket Mode와 함께 도는지, 휴일 표의 2027년 이후 갱신. 다음 행동: 배포 뒤 팀장 App Home에서 「팀원 Slack 연결 점검」을 열어 미연결 팀원을 확인하고, 전용 채널을 만들어 봇을 초대한 뒤 `SLACK_BRIEFING_CHANNEL_ID`를 넣는다. 이어서 4.41(일정 시트 동기화 · 아침 브리핑)을 진행한다.

## Platform 4.32.0 · Engine 4.11.0 · 대표 이미지와 코파일럿 개선 · Codex · cf8260b 기반

- 과제 썸네일에서 과제 개요와 스튜디오 예시를 팀 Nano Banana에 보내 미리보기를 만든다. 「이 그림으로 저장」에서 기존 승인 권한과 판본 이력을 적용한다. 내 계정의 사진은 본인만 읽고 변경할 수 있다. [ADR 051](adr/051-project-image-preview.md)
- 현황 홈의 머리줄을 본문 폭에 맞추고 장식선을 제거했다. 조작 가능한 패널의 제목 밑줄을 마우스와 키보드에 반응시킨다. 코파일럿 버튼 확대, 넓은 화면 이름 표시, 읽지 않은 답변과 제안에 반응하는 테두리를 적용했다.
- 공용 즉답의 키·비용 한도·인증·공급자 오류·시간 초과·빈 응답을 안내한다. 끊긴 응답은 받은 본문을 보존하고 작업 확인 후 재시도할 수 있다.

검증: 관련 Python 시험 94건 통과. Windows 전체 시험 중 일부는 로컬 도구 환경에서 실패해 GitHub CI와 대조한다. 합성 데이터와 실제 Chromium에서 2560px 현황 홈, 1440px 과제 이미지 미리보기와 저장, 390px 프로필 저장·삭제, 움직임 감소, 코파일럿 빈 응답과 복구 경로를 확인했다. 대시보드 빌드와 디자인 검사 2종 통과.

미검증: 팀 Gemini 키로 실제 이미지 생성, 예시 구도의 일관성, 운영 계정과 운영 서버 반영. 다음 확인은 운영 승인 뒤 대표 과제 한 건을 열어 새 그림의 작은 목록 미리보기와 코파일럿 공용 모델 응답을 확인하는 것이다.

## Platform 4.31.0 · 뷰티·의료기기 선행연구 에셋과 제목줄 분광 모션 · 주목 강조 · Antigravity · 32dd56f(#117) 위 · feat/beauty-med-optical-4310

4.30.0 「광점 하나」의 흰 실험대 톤앤매너를 유지한 채, 나노바나나로 제작한 뷰티·의료기기 선행연구 전용 스튜디오 WebP 에셋 9종(`dashboard/public/assets/rdax-beauty-med-v1/`, 113.0 kB)과 `lib/beautyMedAssets.ts`를 추가했다. 로그인 화면(`AccountGate`)에 기기 실험대 배경·사파이어 굴절광(`.auth-caustic-beam`)·도메인 쇼케이스(`.gate-showcase`)를 적용했고, 모든 페이지·현황 홈·과제 머리·데스크·구역 제목 아래에 상태 연동 분광 그라데이션 레일(`.light-beam-rule`, `.sec-h::after`)을 넣었다. 주목 광점 비콘 후광과 `.hotspot-row` 상태 색 강조, `ThumbDialog` 스튜디오 프리셋 6종 원클릭 선택, `ProjectThumb` 도메인 키워드 기본 매칭, 설계함·리서치 빈 화면 스튜디오 스팟 카드를 연결했다. 서버 · DB · Engine 4.10.2 · Connect 0.13.0 변경 없음.

자동: `tests/test_platform_4310_beauty_med_optical.py` 및 4.30.0 디자인·규칙·브랜드·뷰 스위트, `npm run build`(dist LF 정규화), `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과 확인. 다음 행동: 배포 뒤 로그인 화면의 굴절광 무대, 제목줄 분광 레일, 과제 썸네일 창의 스튜디오 프리셋 6종 선택을 실제 브라우저에서 확인한다.

## Platform 4.30.1 · 승인 대기 화면에서도 다른 계정으로 로그인 · Claude Code · 1c46b03(#116) 위 · claude/gate-account-switch

4.30.0 운영 확인 중 팀장이 다른 메일로 들어와 「관리자 승인을 기다리고 있습니다」에서 멈췄고, 이 화면에는 계정 칸이 없어 로그아웃할 길이 없었다. `AccountGate` 아래 줄에 「다른 계정으로 로그인」을 두고, 로그아웃 주소와 조건(`cf_access_required && !local`)을 `lib/accessLogout.ts`로 모아 `AccountCard` · `useAccount`와 함께 쓴다. 서버 변경 없음.

자동: 아래 PR의 CI 결과를 따른다(전체 pytest, `npm run build`, 디자인 검사 2종). 미검증: 실제 Cloudflare Access 로그아웃 뒤 다른 계정으로 다시 들어오기, 휴대폰 폭에서의 줄바꿈. 다음 행동: 배포 뒤 다른 메일로 들어가 승인 대기 화면에서 「다른 계정으로 로그인」을 눌러 팀장 계정으로 돌아오는지 확인한다.

## Platform 4.30.0 · 광점 하나: 디자인 스킬 5종을 화면 전체에 반영 · Claude Code · cd94d8a(#114) 위 · claude/project-thread-s13gvx

팀장이 첨부한 스킬 5종(웹아티팩트 · 로고 · 낫띵 · 모션 · 디자인 최적화)을 우리 기준에 맞춰 화면 전체에 반영했다. [ADR 050](adr/050-one-light-point.md) · [디자인 기준서](../dashboard/DESIGN.md) · [움직임 기준](UI_MOTION.md). 대시보드가 대부분이고, 서버는 문구 · 상태 이름 · 응답에 더한 칸만 바꿨다(새 모듈 `core/gates.py`). DB · 주소 · 권한 · 승인 절차 변경 없음. Engine 4.10.2 · Connect 0.13.0 유지. #114를 포함하므로 #114 다음에 병합한다.

새 화면을 만들 때: 모양은 `styles/instruments.css`(번호 붙은 31구역), 누르고 답하는 움직임은 `styles/motion-response.css`에 있다. 아이콘은 `components/icons/AxIcons.tsx`, 창은 `SheetDialog`, 휴대폰 시트는 `MobileBottomSheet`, 불러오기와 실패는 `LoadState`, 되묻기는 `lib/ask.ts`, 1초마다 도는 시계는 `hooks/useSecond.ts`, 훑어 읽는 눈금은 `hooks/useProbe.ts`를 쓴다. 누른 단추가 잠기거나 사라질 때의 키보드 초점은 `lib/keepFocus.ts`가 돌려주므로 화면마다 따로 맞추지 않는다. 글자 크기 8단계 · 모서리 8값을 벗어나거나 같은 일을 하는 부품이 둘이 되면 `tests/test_platform_4300_*.py`가 막는다. 앱 아이콘과 표시는 `scripts/brand/build_brand_assets.mjs`로 다시 만든다.

자동: 전체 pytest 1,175건 통과 · 16건 건너뜀(새 시험 53건), `npm run build`(tsc 포함) 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 합성 자료와 실제 Chromium으로 조작 검사 38묶음 326건 통과, PC 화면의 단추를 키보드로 1,408번 눌러 선택 위치를 잃는 곳 0건(화면을 새로 여는 단추 2개 제외), PC 59개 · 휴대폰 51개 화면에서 axe 위반 0건(4.26.0은 335 · 101건), 글자 대비 미달 0건, 가로 넘침 0. 폭 320 ~ 1440px, 큰 글자, 고대비, 움직임 · 투명도 줄이기 화면도 보았다. 첫 번들은 1,102 → 759 kB로 줄고 스타일은 241 → 401 kB로 늘었다.

미검증: 운영 자료와 실제 계정, 실제 휴대폰(iOS Safari · Android Chrome)과 Windows Edge · Chrome, 화면 낭독기, 홈 화면에 추가한 앱 아이콘과 시작 화면, Slack의 링크 미리보기, 팀원의 실제 사용감. 알려진 점: Playwright로 배율 2 이상에서 찍으면 유리(하단 메뉴)의 아래쪽 글자가 흐려지지 않은 채 나온다. 실제 배율로 띄운 창에서는 정상이다. 다음 행동: 배포 뒤 PC와 휴대폰에서 첫 화면 → 과제 → 「목표 · 입력자료 · 산출물」 탭의 승인 → 뒤로를 한 번씩 확인하고, 불편한 화면은 [디자인 기준서](../dashboard/DESIGN.md)의 규칙과 함께 고친다.

## Platform 4.29.0 · Engine 4.10.2 · 변경 이력 · 내 계정과 접속 중인 사람 · 과제 썸네일 · Claude Code · 9f6d9a8(#115) 병합 · claude/project-thread-d0y3ec

팀장 요청 3건(과제 썸네일 직접 올리기, 누가 했는지와 수정 이력 남기기, 내 계정이 잘 보이게). [ADR 049](adr/049-change-history-accounts-thumbnails.md). 4.28.0(#113)의 「서버에 모두 설치」도 누른 사람과 도구 이름이 이력에 남는다(`core/toolchain_manifest.json`의 `name`). 새 모듈 `core/change_log.py` · `core/change_routes.py` · `core/project_thumbs.py` · `core/text_diff.py`, 새 표 `change_log` · `project_thumbs`, `pipeline_runs`에 시킨 사람 열 2개. 저장소마다 고치기 전 · 뒤 값을 같은 거래에서 적고, 행위자는 대시보드 · Slack · MCP 입구에서 한 번만 정한다. 화면은 `AccountCard` · `ChangeHistory` · `HistoryPage` · `People` · `ProjectThumb` · `ThumbDialog` · `ProjectGallery`. Connect 0.13.0 유지.

새 저장 주소를 만들면 `tests/test_platform_4290_changes.py`의 `RECORDED` 또는 `NOT_RECORDED`에 넣어야 시험이 통과한다. 사람 이름은 `People.tsx`, 과제 그림은 `ProjectThumb.tsx`만 쓴다.

자동: (#113 병합 뒤) 전체 pytest 1,122건 통과 · 16건 건너뜀(새 시험 39건), (#115 병합 뒤) 화면 · 문서 · 버전을 읽는 시험 688건 통과 · 2건 건너뜀, `npm run build`(tsc 포함) 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 화면 조작 검사 188건 통과 · 2건 실패(「press」 「chat」, 바꾸기 전 화면에서도 같다), axe 위반 174건으로 기존과 같다. 합성 자료를 넣은 시험 서버와 실제 Chromium으로 그림 올리기 → 다른 사람 화면에 같은 그림 → 이전 그림으로 되돌리기, 이력 거르기, 계정 창, 미등록 안내를 PC 1440 · 1366px, 큰 글자, 휴대폰 390px에서 확인했다.

미검증: 운영 자료와 실제 계정, 실제 Cloudflare Access 로그아웃 뒤 다른 계정으로 들어오기, 실제 Slack 사용자의 버튼 · 글이 이름으로 남는지, 따로 도는 MCP 서버가 있는 Windows 서버 PC, 휴대폰 카메라와 HEIC 사진, 두 사람의 실제 동시 사용, 화면 낭독기. 다음 행동: 배포 뒤 과제 하나에 그림을 올려 다른 팀원 화면에서 확인하고, Slack에서 병목 하나를 올려 「변경 이력」에 이름이 남는지 본다. 팀장이 평소와 다른 이메일로 들어오면 「미등록」이 뜨는지도 확인한다.

## Platform 4.28.1 · 브랜드와 AI 비서 입력 정리 · Codex · 6d51c91 기반 · codex/mobile-brand-copilot

왼쪽 사이드바의 「선행연구팀 AX」에서 은색 배경, 테두리와 그림자를 제거했다. PC·모바일 코파일럿과 모바일 AI 지시 시트에서 받아쓰기를 제거하고 시트의 전송 버튼을 전체 폭으로 배치했다.

검증: `npm ci`, `npm run build`, 디자인 검사 2종, 관련 pytest 29건 통과. 모바일 컴포저의 기존 받아쓰기 테스트는 새 동작에 맞췄다. 합성 자료로 Chromium 320·390·430px 모바일과 1440px 데스크톱을 밝은·어두운 테마에서 확인했다. 홈과 모바일 하단 탭의 가로 넘침, 로고와 상단 버튼의 겹침, 받아쓰기 표시, 텍스트 입력과 모의 전송을 확인했다.

계정 사진은 기존 로그인 식별자와 연결해 추가할 수 있다. 팀 현황에 표시하려면 해당 화면의 조회 권한을 따르는 별도의 사용자 프로필 사진이 필요하다. 미검증: 실제 iPhone Safari·Android Chrome과 운영 화면. 배포 뒤 실제 기기에서 키보드를 띄우고 시트 하단의 전송 버튼을 확인한다.

## Platform 4.28.0 · Engine 4.10.1 · 공학 툴체인을 서버 PC에 한 번에 설치 · Claude Code · 7a6965f 기반 · claude/project-thread-nayzrk

[ADR 048](adr/048-server-toolchain-one-button.md). `core/toolchain_manager.py`(`ToolchainInstaller`), `core/toolchain_manifest.json`, 새 `core/toolchain_locks/`, `core/api_server.py`, `ToolchainPanel.tsx`, `core/ecad/compile_kicad.py`(SKiDL 전용 환경), `core/fw_verifier.py`(Windows GCC의 libubsan 부재). DB · Connect 변경 없음.

자동: 전체 pytest 1,083건 통과 · 16건 건너뜀(새 시험 13건), `npm run build` 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 합성 자료와 실제 Chromium으로 설치 전 · 설치 중 화면(1440px)을 확인했다.

실제 도구(Linux 작업 환경): 고정한 주소에서 파일을 받아 해시를 대조했다. Windows용 GCC 2종 · ngspice는 Wine에서 실행했고, KiCad 10.0.9는 Wine에서 조용히 설치된 뒤 예상 경로에서 실행됐다. CadQuery · SKiDL은 잠금 파일로 Linux에 설치했다. 같은 판본의 Linux용 Arm GCC와 CadQuery로 기존 실빌드 · 기구 시험이 통과했고, 합성 회로의 SKiDL → KiCad 회로도 → 넷리스트 왕복이 일치했다(예제의 ERC 지적 3건은 남음).

미검증: 실제 Windows 서버에서의 설치(백신 · 경로 길이 · 디스크), Windows에서 CadQuery · SKiDL 설치, IAR 감지, 휴대폰 화면. 다음 행동: 배포 뒤 관리자 「공학 툴체인」에서 「서버에 모두 설치」를 누르고, 끝나면 같은 화면의 「점검」으로 펌웨어 빌드를 확인한다.

## Platform 4.27.0 · Connect 0.13.0 · 코딩 프로그램 한 번에 설치 · Claude Code · 16b8421 기반 · claude/project-thread-q5sts6

「내 AI 연결」에서 버튼 한 번, PC 승인 한 번으로 없는 공식 프로그램을 모두 설치하고 로그인까지 잇는다. `core/connect_jobs.py`(`install-all`, `Job.batch`), `connect/windows/Connect.cs`(`InstallBatch`, 설치 실패 표시 해제), `MyAiConnectionPage.tsx`. 4.25.0(#110) · 4.26.0(#111)을 병합한 위에 올렸다. Engine 4.10.0 유지.

자동: (#110 · #111 병합 뒤 다시 실행) 전체 pytest 1,074건 통과 · 12건 건너뜀(새 시험 6건), `npm run build`(tsc 포함) 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. Connect.cs는 Mono C# 5로 컴파일하고 묶음 검증을 실행했다. 합성 자료와 실제 Chromium으로 설치 대기 → 일부 실패 → 로그인 → 취소 후 다음 구독 이동을 확인했다(1440px · 390px 가로 넘침 0). PC 쪽 응답은 모의다.

미검증: 실제 Windows에서 설치 창 → 공식 설치 → 서명 확인 → 로그인 전 과정(팀장 PC에는 설치 기록 `install.log`가 없어 자동 설치가 한 번도 실행되지 않은 상태다), 공식 설치 파일의 실제 서명자 이름, 백신 · 방화벽 반응. 다음 행동: 배포 뒤 Connect가 0.13.0으로 올라간 것을 확인하고, 프로그램이 없는 팀원 PC 한 대에서 「한 번에 설치하고 연결」을 눌러 본다.

## Platform 4.26.0 · 달력 일정과 회사 로고 잘 보이게 · Claude Code · e88401c 병합 · claude/project-thread-9gxrtb

팀장 요청(긴 과제명이 잘려 달력을 읽기 어려움, 왼쪽 위 회사 로고가 흐림). `ScheduleCalendarPage` · `AnnualGanttView` · `AppShell` · `MobileAppShell` · 로그인 화면과 달력 CSS만 바꿨다. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 4.26.0. 서버 API · DB · Engine · Connect 유지.

자동(4.25.0 병합 뒤 다시 실행): 전체 pytest 1,065건 통과 · 15건 건너뜀(새 시험 4건), `npm run build` 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 긴 제목 · 과제명을 담은 합성 자료(`fixtures/scenarios/calendar-busy.json`)와 실제 Chromium으로 PC 1440 · 1920 · 1024px, 큰 글자, 390px 캡처(가로 넘침 0, 월간 칸의 잘린 글자 0)와 날짜 선택 · 더보기 · 기간 끌기 · 마일스톤 끌기 · 상세 날짜 변경 조작을 확인했다. axe 위반은 같은 달력 화면 묶음에서 57 → 43건(늘어난 화면 없음). `shots:interactions`의 「press」 「chat」 실패 2건은 바꾸기 전 dist에서도 같다. 「back」 「model」은 첫 실행에서 실패했고 다시 실행하니 통과했다.

미검증: 운영 자료의 실제 과제명 · 일정 수, 실제 휴대폰, 화면 낭독기. 다음 행동: 배포 뒤 월간 달력에서 긴 과제명과 일정이 많은 날의 높이를 확인한다.

## Platform 4.25.0 · 팀원도 새 아이디어방 만들기 · Claude Code · 16b8421 기반 · claude/project-thread-crtdu3

새 권한 `create_ideas`(팀장 · 팀원 기본 허용)로 `POST /api/ideas`와 만들기 버튼을 `run_commands`에서 분리했다. 새 방의 첫 메모는 실제 작성자와 역할로 남는다. 휴대폰 과제 탭에 「새 아이디어방」 버튼을 더했다. DB · Engine · Connect 변경 없음.

자동: 전체 pytest 1,061건 통과 · 15건 건너뜀(새 시험 5건: 팀원 생성과 작성자, 과제 지시 · 새 과제 · 발의는 계속 403, 권한표에서 끄기, 새 항목이 없는 기존 `data/permissions.json` 읽기, 화면 연결), `npm run build` 통과 · dist 갱신. 모의 서버를 팀원 역할로 띄워 Chromium 1440px · iPhone 13에서 방 만들기를 확인했다(가로 넘침 0).

미검증: 운영 서버의 실제 권한표와 팀원 계정. 알려진 점: 첫 메모는 대화 기록에만 남고 방의 「과제 자유의견」 목록에는 보이지 않는다(기존 동작). 다음 행동: 배포 뒤 팀원 계정으로 방 하나를 만들어 본다.

## Platform 4.24.0 · 회로 모듈 부품 추천 · Claude Code · 3d34240 기반 · claude/parts-recommend

[개발 자동화 계획안](PLAN_AX_ENGINEERING_AUTOMATION_2026-12-22.md) 4장 · [ADR 047](adr/047-led-driver-part-recommendation.md). 새 모듈 `core/part_select.py`, 화면 `components/PartsAdvisor.tsx`(회로 탭 아래), 새 표 `part_library`. 계획안 첫 출시 범위 세 갈래(설계함 #107 · 펌웨어 검증 빌드 #108 · 부품 추천)가 이 PR 로 모두 들어간다.

자동: 전체 pytest 1,056건 통과 · 15건 건너뜀, 새 시험 7건(합성 부품표). A05(가장 싼 인덕터가 포화 전류 1.2 A < 요구 1.38 A 로 제외, 높이 2.3 mm > 2.0 mm 제외), A06(승인 0건 · 후보 없음일 때 품번을 지어내지 않고 빈자리 · 미승인 표시), 계획안 4.3 예시의 손실 차 +30 mW 재현. `npm run build` 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 기존과 같은 결과.

미검증: 실제 승인 부품표와 데이터시트(저장소 승인표는 머리만 있음), 승압 · 승강압 인덕터 계산(미구현), 공급처 실시간 조회, 실제 브라우저 화면. 다음 행동: 대표 보드 한 종의 승인 BOM · 데이터시트로 부품표 CSV 와 정답표를 만들어 권장 결과를 대조한다.

## Platform 4.23.0 · 펌웨어 검증 빌드 한 묶음 · Claude Code · c4ccbb3 기반 · claude/fw-verify-build

[개발 자동화 계획안](PLAN_AX_ENGINEERING_AUTOMATION_2026-12-22.md) 3장 · [ADR 046](adr/046-fw-verify-build-bundle.md). 새 모듈 `core/fw_build.py`, 화면 `components/FwBuildPanel.tsx`(과제 화면 「펌웨어 빌드」 탭), 새 표 3개. `build_gcc` 에 보드 전체 핀 확정 잠금(`pins_verified`)과 작업 폴더 지정(`work_base`)을 더했다(기존 호출 동작 유지). Engine · Connect 는 그대로다.

자동: 전체 pytest 1,049건 통과 · 15건 건너뜀, 새 시험 10건. 대상 컴파일러는 가짜 도구로 대신해 순서 · 잠금 · 묶음을 확인했고(A01 같은 기록 반환, A02 타이머 · 핀 충돌 차단, A03 컴파일러 없음 시 실행 파일 없음 · 설치 후 재실행, A04 기준 해시 불일치 거절 · 원본 보존), PC 시험은 실제 호스트 gcc 로 컴파일 · 실행했다. `npm run build` 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 기존과 같은 결과.

미검증: 실제 Arm GCC 링크(작업 환경에 없음), 실제 GD32F310 프로젝트 소스와 벤더 startup, IAR 9.2 경로(이 화면에 미연결), Windows 운영 PC 에서 PC 시험 실행 한도(POSIX 한도만 적용, Windows 는 시간 제한만), 실제 브라우저 화면, Codex 호출 연결(응답 적용만 구현). 다음 행동: 팀장이 대표 보드 한 종의 핀표와 소스 zip 으로 「이 판본 빌드」를 실행해 수동 빌드 결과와 대조한다. 이어서 회로 모듈 부품 추천(계획안 4장)을 진행한다.

## Platform 4.22.0 · 설계함과 PCB · 하우징 평면 정합 · Claude Code · 189e33c 기반 · claude/design-box-planar-fit

[개발 자동화 계획안](PLAN_AX_ENGINEERING_AUTOMATION_2026-12-22.md) 10.1의 2~3주차 범위(설계함 · 판본 고정 링크 · 위치 의견 · 평면 외곽과 홀 검사) · [ADR 045](adr/045-design-box-planar-fit.md). 계획안 작성 기준(4c32c17 · 4.18.0) 이후 main 이 4.21.0 으로 올라가 있어 189e33c 에서 시작했다. 새 모듈 `core/dxf2d.py` · `core/board_fit.py` · `core/design_box.py`, 화면 `components/DesignBox.tsx`(과제 화면 「설계함」 탭), 새 표 6개. Engine · Connect 는 그대로다.

자동: 전체 pytest 1,039건 통과 · 15건 건너뜀(기준 커밋 1,012건 통과 · 15건 건너뜀), 새 시험 27건(합성 DXF · STEP). 인수 시험 대응: A08(inch 머리 단위 · 반전 보드 · 대칭 홀 방향 질문 · 열린 윤곽 미판정), A12(0.40 − 0.15 − 0.10 = 0.15 → 0.05 mm 부족, 명목 관통 구분), A13(동시 의견 보존 · 재전송 중복 없음 · 이전 판본 확인으로 새 조합 확인 차단), A14(공유 열쇠를 열 때 과제 권한 재확인 · 원본 내려받기 별도 권한). `npm run build`(tsc 포함) 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 기준 커밋과 같은 결과.

미검증: 실제 브라우저 화면(작업 환경에 Chromium 없음, 캡처 · axe 미실행), 실제 CAD(SolidWorks · Altium · KiCad)가 내보낸 DXF 와 STEP, 블록 참조를 쓰는 도면, 실제 두 계정의 동시 사용, 운영 서버. 3D 간섭 · 단면 · 높이 검사, Gerber · 드릴 · KiCad PCB 직접 읽기, 펌웨어 검증 빌드 한 묶음(3장), 회로 모듈 부품 추천(4장)은 다음 단계다. 다음 행동: 팀장이 「설계함」 탭을 확인하고 병합을 결정한 뒤, 대표 보드의 외곽 DXF 한 쌍과 J2 위치 변경본으로 수동 결과와 대조한다.

## Platform 4.20.0 · Engine 4.10.0 · Connect 0.12.3 · 변경점 검토와 협업 상태 · Claude Code · 30564f9 기반 · claude/project-thread-10pw3e

[계획안](PLAN_AX_UI_BENCHMARK_2026-12-22.md) 5장 「다음 적용 순서」 1~4단계 · [ADR 044](adr/044-readonly-revision-review-and-collab-integrity.md). 단계마다 커밋을 나눴다. 새 모듈은 `core/text_integrity.py` · `core/run_recovery.py` · `core/revision_review.py`, 새 표는 `collab_responses` · `revision_reads`다. 계획안이 가리키는 시안 2종과 코어 엔진 수정안은 저장소에 없어 첨부 문서만 보고 구현했다.

자동: 전체 pytest 1,015건 통과 · 12건 건너뜀, `npm run build`(tsc 포함) 통과 · dist 갱신, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 합성 자료와 실제 Chromium으로 조작 검사 20묶음(`npm run shots:interactions`) 통과, 새 창 2종(변경점 검토 · 메일) axe 위반 0건, 1440px · 390px 캡처. Connect.cs는 Mono로 컴파일하고 CP949 환경의 가짜 CLI로 한글 왕복을 확인했다(이전 코드는 깨짐). 도면 좌표는 KiCad 7.0.11이 내보낸 SVG에서 부품 위치와 일치함을 확인했다.

미검증: 실제 Windows PC의 Connect 업데이트와 Claude 한글 응답(보고된 `empty_response`의 원인이 문자표인지는 확정하지 못함), 실제 KiCad 8 이상 산출물의 도면 표시, 실제 이카운트 주소록과 발송, 실제 Slack 알림, 실제 두 계정의 동시 조율, 운영 자료, 실제 휴대폰과 화면 낭독기. 남은 범위: 비교 화면의 범위 조정 · 승인 연결 · 「이 변경만 질문하기」(코어 엔진 수정안 P0 뒤), 별도 「결과 확인 요청」. 다음 행동: 팀장이 화면을 보고 병합을 결정하고, 배포 뒤 PC 트레이에서 Connect를 0.12.3으로 올린 다음 실패했던 과제에서 「새 계획 미리보기」를 실행한다.

## Platform 4.19.0 · 업무 흐름을 끊지 않는 화면 · Claude Code · 4c32c17 기반 · claude/project-thread-6crgue

[계획안](PLAN_AX_UI_UX_INTERACTIONS_2026-12-21.md) 9장 0~5단계 · [ADR 043](adr/043-uninterrupted-work-flow.md). 대시보드와 화면 검사 도구만 바꿨다. 서버 API · DB · Engine 4.9.0 · Connect 0.12.2 유지. 단계마다 커밋을 나눴다: 비교 기준, 코파일럿 가림과 초점, 첫 화면의 지금 할 일, 메뉴 이동과 복귀, 대화 흐름, 3D 보기 단추.

자동: `npm run build`(tsc 포함) 통과 · dist 갱신, 전체 pytest 964건 통과 · 13건 건너뜀, `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과. 합성 자료와 실제 Chromium으로 PC 30장 · 모바일 26장 캡처(가로 넘침 0), 조작 검사 15묶음(`npm run shots:interactions`) 통과, axe 위반 139 → 121건(새로 늘어난 화면 없음).

미검증: 운영 자료와 실제 계정, 실제 휴대폰(iOS Safari 키보드 · 뒤로가기 몸짓), Windows 화면 낭독기, 실제 모델 응답의 끊김과 재시도, 계획안 8장의 60Hz PC 프레임 측정, 10장 사용성 시험(팀원). 남은 범위: 계획안 4.4 중 서버 자료가 필요한 항목(긴급업무 중복 후보, 메일 발송 이력 확인, 권한 변경 전후 비교). 다음 행동: 팀장이 전후 화면을 보고 병합을 결정하고, 배포 뒤 첫 화면 → 과제 → 뒤로, 코파일럿 대화 중 과제 이동을 PC와 휴대폰에서 한 번씩 확인.

## 개발 도구 자동화 계획 · Codex · 작성 4c32c17 · 병합 기준 30564f9 · 2026-12-22

[개발 자동화 계획안](PLAN_AX_ENGINEERING_AUTOMATION_2026-12-22.md)에 펌웨어 원클릭 빌드, 회로 모듈과 부품 선정, STEP·DXF 공동 검토, PCB 아트웍 정합성, 해석·실측 비교, 8주 시범안과 인수 시험 18건을 정리했다. 문서만 변경했다. 제품 코드·버전·운영 환경은 그대로다.

기존 관련 시험 71건 중 55건 통과, 4건 실패, 12건 건너뜀. PC 상태 검증 3건의 컴파일 오류와 Windows 파일 URI 관련 XML 시험 1건을 확인했다. 별도 실행에서 GCC의 `-lubsan` 누락을 재현했다. Arm GCC·KiCad·ngspice·CAD 환경 의존 시험은 미실행이다. 새 계획안의 로컬 링크·목차·표, 도구별 진입점과 공백을 검사했다.

첫 작업은 대표 보드의 승인 원본과 J2 위치 변경본을 확보해 정합성 검사 기준을 만들고, 전용 실행기에서 누락된 검사를 다시 확인하는 것이다. 신규 기능 구현, 실기·실측, 운영 장비와 전체 시험·배포는 미검증이다.

## Platform 4.17.0 · Tactile 에셋 통합 · Claude Code · 87056b8 기반 · claude/tactile-assets-v1

[ADR 042](adr/042-tactile-optical-bench-assets.md). 묶음 `rdax-tactile-assets-v1` WebP 28종 + manifest.json을 `dashboard/public/assets/`에 두고 `styles/tactile.css`(질감 · 9-Slice · 폴백 · 움직임), `lib/tactileAssets.ts`, `fx/TactileIcon.tsx`를 추가했다. 3D 아이콘은 흐름도 에이전트 단계 · AI 작업함 · 코파일럿 작업 카드 · 빈 화면 6종 · 참여 과제 GPS · 과제 작업실 머리 · 정식 프로젝트 등록 트랙 카드, 로그인 오른쪽 40%에 밝은 판 그림. 서버는 데스크 과제 카드에 `track_type`만 더했다.

자동: `npm ci` · `npm run build`(tsc 포함) 통과, dist 갱신. `design-lint --strict` 0건, `lint:impeccable -- --strict` 통과(권고 30건, 기준 커밋과 같음). 정적 소스 시험 89건 통과(밝은 판 PR 시험 · fastapi 없이 도는 platform 시험, pytest 대역 실행). manifest 대조: 28종 경로 · 크기 · 용량 일치. 대비 계산: 주 단추 그림 위 흰 글자 평균 5.02 · 글자 영역 최저 4.92, 질감 위 `fg-subtle` 최저 4.61(우물).

미검증: 전체 `python -m pytest -q`(작업 환경에 fastapi 등 미설치, CI에서 확인), 실제 브라우저 캡처(1440×900 · 390×844 · 큰 글자 17px · 200%)와 9-Slice 모서리 · 가로 넘침 · relative 전환에 따른 위치 변화, Safari · Firefox의 `border-image` 렌더링(Chromium 없음). 지시서의 `.btn-secondary`는 저장소에 없어 보조 단추 `.btn-ghost`에, `.seg-wrap`(12px 진행 칸)은 9-Slice 높이가 맞지 않아 분할 선택 트랙 `.seg-bar`에 적용했다. 새 과제 킥오프 모달에는 트랙 선택이 없어 정식 프로젝트 등록(PromoteModal)에 적용했다. 다음 행동: Chromium 있는 PC에서 `npm --prefix dashboard run shots` 캡처 비교.

## Platform 4.16.3 · Connect 0.12.2 · Codex

GPT 계정 한도와 Claude 실행 응답의 사용률을 개인 연결 화면에 표시한다. Claude는 해당 PC에서 로그인한 계정의 최근 실행에서 제공된 값만 사용한다. 재시작 후 또는 정보가 없는 경우 미확인으로 표시한다. 실제 구독 계정과 서명된 Connect 배포는 별도 확인이 필요하다.

Windows C# 컴파일·합성 테스트, 대시보드 빌드, 관련 Python 테스트 14건 통과. 전체 검사 945건 통과·15건 건너뜀·11건 실패 중 1건은 변경된 호출 서명 검사에 맞춰 갱신하고 재검사했다. 나머지 10건은 기준 커밋에서도 같은 환경에서 실패했다.

## Claude·Gemini 모델 목록 · Platform 4.16.2 · Connect 0.12.1

기준 커밋은 PR #98의 `953e72b`다. Gemini 서버 미활성화와 계정별 차단을 구분한다. 운영 관리자 약관 검토 후 `RDAX_AGY_TERMS_CONFIRMED=1`을 설정해야 개인 구독 경로를 열 수 있다. 그 뒤에는 별도로 차단하지 않은 등록 팀원이 사용할 수 있다.

Claude Code의 공식 SDK 초기화 응답과 Antigravity ACP의 모델 선택 목록을 사용한다. Claude Code 2.1.353이 프롬프트 없이 모델 ID와 추론 수준을 반환하는 것을 확인했다. 모델과 추론 옵션은 로그인, 수동 새로고침, Connect 유휴 시 15분 주기에 갱신한다. Windows의 실제 Claude 구독·Gemini 로그인과 요금제에 따른 모델 사용 권한 확인은 남아 있다.

## 밝은 테마 재설계 · Claude Code · 22e1e07(PR #90) 기반 연쇄 PR

[계획안](PLAN_LIGHT_REDESIGN_2026-12-20.md) · [ADR 041](adr/041-light-theme-optical-bench.md). 팀장 결정 6건은 권장안(A)으로 진행. 미검증 공통: 캡처 비교 · axe · 화면 검사(작업 환경에 Chromium 없음), impeccable 스킬 명령(document 등).

- PR-1 · 4.12.1 · `claude/light-pr1-tokens`: `--c-*` 두 테마 블록, `data-theme` 스크립트, `lib/theme.ts`, DESIGN.md · PRODUCT.md, design-lint · impeccable 래퍼 · 캡처 리그. 어두운 판 CSS 계산값 차이 없음. 기준선 design-lint 3,195건, impeccable 78건.
- PR-2 · 4.12.2 · `claude/light-pr2-codemod`: 코드모드로 93개 파일 2,555곳 변환, 12.4 수동 목록 반영, 어두운 상태 글자 최종값. design-lint 737건(L01 45 · L02 31), impeccable 77건. 대응표가 가까운 값끼리 묶은 클래스 137쌍의 어두운 값이 조금 달라짐(캡처 비교로 0.5 % 확인 필요).
- PR-3 · 4.12.3 · `claude/light-pr3-foundation`: `styles/light.css`, 공통 클래스 변수 고리, 달력 · 로그인 · 시작 화면, JS 색 상수, M-11, 팀장 전용 테마 스위치. 어두운 판 CSS 차이는 M-11 · 켜고 끄기 · 등급 B 칩뿐.
- PR-4 · 4.13.0 · `claude/light-pr4-light-motion`: M-01 ~ M-15, 빛 장치 · 유리 · 층 이름, 장식 정리. L06 ~ L15 0.
- PR-5 · 4.14.0 · `claude/light-pr5-screens1`: 데스크 · 팀 현황 · 과제 작업실 · 코파일럿 · 모바일, 진행 막대 9.18.
- PR-6 · 4.15.0: 화면 2차(달력 · 긴급 · 리서치 · 관리 등).
- PR-7 · 4.16.0: 밝은 화면 전환, 검사 차단.
- PR-8 · 4.16.1: 어두운 판 정리.

## 화이트 톤 UI/UX 재설계 계획안 · Claude Code · 6c88626 기반(b0bf345 대조) · claude/project-thread-xtk686

[계획안](PLAN_LIGHT_REDESIGN_2026-12-20.md)과 보조 파일([토큰 원본안](design/light/theme-tokens.css) · [DESIGN.md 초안](design/light/DESIGN.draft.md) · [PRODUCT.md 초안](design/light/PRODUCT.draft.md) · [컴포넌트 CSS](design/light/components.reference.css) · [변환표](design/light/codemod-map.json) · [움직임 계획](design/light/MOTION_PLANS.md)), [정적 시안 5종](mockups/light_redesign/README.md). 문서만 추가했고 제품 코드 · 버전은 바꾸지 않았다. 방향은 어두운 네온에서 흰 「Optical Bench」로, 빛 · 유리 · 움직임은 일하는 곳에만 남긴다. 역할: 방향 taste-skill, 움직임 emilkowalski/skills, 검수 pbakaus/impeccable.

자동: 계획안 · 보조 문서의 상대 링크와 목차 앵커 검사(깨진 것 0), 토큰 파일 두 테마의 `--c-*` 이름 집합 일치(69개), 대비 값은 WCAG 상대 휘도 계산, 차트 팔레트는 dataviz 검증기. 시안은 Playwright로 1440 · 390px 렌더(가로 넘침 0, 콘솔 오류 0). 미검증: impeccable CLI 실제 실행(파일 · 화면 검사), 실제 Windows 브라우저 · 휴대폰 화면, 팀원 체감. `파일:줄` 위치는 6c88626 기준이며 #88 이후 바뀐 파일은 계획안 머리말에 적었다. 다음 행동: 팀장이 16장 결정 항목 6개를 정하면 PR-1(토큰 · 테마 스크립트 · 검사 도구, 화면 변화 없음)부터 시작.

## PR #87 구현 브랜치 · Platform 4.12.0 · Engine 4.9.0 · Connect 0.12.0

기준은 PR #86 병합 커밋 `6c886260`이다. 첨부 원본은 작업 환경에서 열 수 없어 같은 제목과 날짜의 GitHub PR #87 계획서를 사용했다. Gemini 로고는 대화의 이미지를 참고해 SVG로 재구성했다. 이 브랜치의 구현은 운영에 병합 또는 배포하지 않았다.

| 계획 | 검토 상태 |
|---|---|
| 1–2 | Gemini ACP, 개인 설정, 공급자 계열 라우팅. Windows 실계정 로그인, 설치 정책과 약관 확인 필요. 공급자별 동시 작업 슬롯은 미구현. |
| 3 | 다듬기 반복과 검증기, 판정 이력. 기본 관찰 모드. 모의 응답·패치 회귀 시험 포함. |
| 4–6 | KiCad·SPICE 검증, PDF 인용 뷰어, CadQuery 형상 생성과 3D 뷰어. 도구나 승인 기준이 없으면 미실행으로 처리. 기존 PDF는 재색인 필요. |
| 7 | 본인 기기 전송, 업로드 권한 재검사, 원본 충돌과 별도 수정본, 검증 후보. Windows 실제 프로그램 연동·KiCad ZIP 묶음·수정 FW의 자동 타깃 빌드 미완료. |
| 8 | PRL, 6개 합성 과제, 프롬프트 변경안과 예산 검사. 실제 모델을 사용하는 GEPA와 IAR·실측 검증 미완료. |
| 9–10 | 추천과 결과 저장, 품질 화면, 관찰 순위, 학습·오프라인 평가 도구. 운영 표본·지원 집합·끼워 넣기 비교 결과 수집 필요. |

`RDAX_TOOL_ROUNDTRIP=off`와 코파일럿 `shadow`를 유지했다. Gemini 개인 구독을 사용하려면 관리자 약관 확인과 팀원별 허용을 해야 한다. 과제에 팀장 전용 산출물이 섞여 있으면 권한 없는 구성원에게 PC 전송을 제공하지 않는다.

통합 검증은 전체 pytest 905개 통과, 5개 건너뜀, 경고 3건이다. 병행 시험이 수집을 마친 뒤 변경한 코파일럿 순위는 관련 127개 테스트로 별도 재검증했다. KiCad·SKiDL·ngspice와 PC 왕복 묶음은 53개 통과, ARM GCC 미설치로 1개 건너뜀이다. 대시보드 프로덕션 빌드와 Mono·Roslyn C# 5 컴파일을 확인했다. Roslyn 검사에서 JSON 역직렬화 필드의 CS0649만 제외했다. GitHub `main`·`production`은 기준 커밋을 가리키며 운영 `/health` 확인은 접근 제한으로 403이었다.

## Core PR 5 · Claude Code · 2230652 기반 · claude/core-pr5-context-packer

[토큰 예산 맥락 패커 · 실행 캐시 · 2-Strike 차단](adr/031-core-pr5-context-packer.md). 새 `core/context_packer.py`, `agents/registry.py` 프롬프트 조립 교체, `core/engine.py` 2-Strike, `core/llm_clients.py`·`core/telemetry.py` 토큰 출처, `core/benchmark_harness.py` Core 벤치마크. 설정 `CONTEXT_BUDGET_TOKENS`(기본 20000), `EXECUTION_CACHE`, `TWO_STRIKE_BREAKER`. 판본 유지.

자동: `tests/test_core_pr5_context_packer.py` 22건(U01, 벤치마크 6건 포함), 전체 pytest 672건 통과(3.2.0 데스크 시험 포함). 대시보드 변경 없음(build 불필요). 벤치마크(휴리스틱 tokenizer): 안전 위반률 77.78 % → 0 %, F1 중앙값 0.571 → 0.929, Wilcoxon p = 1.5e-05. 미검증: 실제 tokenizer 계수, 실제 과제의 캐시 적중률, 과제 분할안 실제 분기. 알려진 한계: 온톨로지를 갱신하는 에이전트(hw_eng 등)는 실행마다 입력이 바뀌어 캐시가 적중하지 않는다. `project_memory` 3,500자 상한은 남아 있다. 다음 행동: 운영 기록에서 `token_source`·`cache_hit` 분포 확인.

## 코어 PR 4 · 2230652 기반 · claude/core-pr4-figure-pptx

[그림 등록부 · 결정적 감사 · 7단계 검수 · 3-Way 부분 정정 · 대외본 정화](adr/030-core-pr4-figure-first-pptx.md). MCP 도구 `update_presentation_slides` · `refresh_presentation_figures` 추가. 자동: 신규 13건, 전체 pytest 663건(3.2.0 데스크 시험 포함). 프론트엔드 변경 없음(build 생략). 미검증: 팀장 PC 맑은 고딕 실측, PowerPoint 실렌더. 다음 행동: 실제 덱 1건으로 부분 정정 · 대외본 확인.

## 코어 PR 3 · 2230652 기반 · claude/core-pr3-erc-toolchain-hex

[ERC · 툴체인 · GD32F310 검증 · 이중 .hex](adr/029-core-pr3-erc-toolchain-hex.md). 관리자 「공학 툴체인」 추가. 자동: 신규 27건, 전체 pytest 677건(3.2.0 데스크 시험 포함), build 통과. 미검증: IAR 실빌드, 실기. 다음 행동: 팀장 PC 에서 IAR 감지 · 점검.

## 코어 PR 2 · Claude Code · 2230652 기반 · claude/core-pr2-ir-vault-rag

[공통 설계 IR · 팀장 전용 자료실 · FTS5 검색](adr/028-core-pr2-ir-vault-rag.md). 새 `core/design_ir.py` · `core/fts_index.py` · `core/reference_vault.py`, 권한 `manage_reference_vault`(팀장 잠금), 관리자 화면 「사내 기준 자료실 (🔒 팀장 전용)」. 버전 표기 변경 없음.

자동: `tests/test_core_pr2_ir_vault_rag.py` 20건(K01~K03 · V01~V03 · 5홉 Early-Cutoff, 합성 자료), 전체 pytest 670건(3.2.0 데스크 시험 포함), dashboard build 통과. 미검증: 실제 IAR 기준 프로젝트 · 회로 PDF 추출, 다중 프로세스 철회 지연. 다음 행동: 실제 자료 1건씩 업로드해 추출 결과 확인.

## 코어 PR 1 · Claude Code · 2230652 기반 · claude/core-pr1-verdicts

[오류 차단 · 판정기](adr/027-core-pr1-verdicts.md). 회로도 기본 부품 · 합성 배선 · 기본 RF 파라미터 제거(`demo_mode` 격리), Sugiyama 배치 · 12노드 초과 시트 분할, 등록 물리 모델만 그림 생성, `_RDAX_META` 원본 셀 복원, Kleene 판정 · SI 단위 · 엄격 채널 · TP-C 분리. 버전 변경 없음.

자동: `tests/test_core_pr1_verdicts.py` 27건, 전체 pytest 677건. 미검증: 실보드 파형, ngspice 실행, 실제 시험표 재업로드.

## 4.5.0 · claude/v44-handoffs(7c9f770) 기반

[개인별 개입 시점](adr/026-personal-timing.md), 새 `core/personal_timing.py`, 플래그 `RDAX_COPILOT_PERSONAL`(기본 켬). 시험 41건(AX20~22·AX01~28 회귀)·전체 723건·build 통과. 미검증: 공휴일, 실사용 표본.

## 4.4.0 · 2230652 기반

[업무 관계 그래프](adr/025-handoff-dependencies.md), 새 `core/handoffs.py`, 새 표 없음. 시험 32건(AX07~19)·전체 682건·build 통과. 미검증: 공휴일, 모델 추출.

## 4.3.0 · 8f087df 기반

[고객 약속 추적](adr/024-commitment-copilot.md). 플래그 `RDAX_COPILOT_COMMITMENTS`(기본 `shadow`), 표 4개 추가. 시험 32건·전체 650건 통과. 미검증: 모델 추출 품질, 실제 SMTP 잠금.

## Engine 4.2.0 · Claude Code · ef3d1aa 기반 · claude/v420-engine-ranking-dag

[검색 융합 · 제안 랭커 감쇠 · 즉시 실행 DAG](adr/023-ranking-retrieval-dag-scheduling.md). 지식창고는 벡터 순위와 한국어 2-gram BM25 순위를 RRF로 합치고 문서당 2개를 먼저 채운다(결과 수 불변), 질의 확장은 1시간 캐시. 작업공간 검색은 출처별 BM25 가중 RRF. 제안 반응률은 반감기 21일 감쇠 Beta + Bayes-UCB, 전이는 반감기 30일, 피로는 3회 0.55 후 ×0.85(하한 0.35). 엔진은 선행 단계 완료 즉시 후속 단계를 띄운다(`RDAX_ENGINE_SCHEDULER=layered` 로 예전 방식).

자동: 새 `tests/test_engine_420_ranking_dag.py` 17건, 전체 pytest 통과, dashboard `npm ci` · `npm run build`(dist 변경 없음, LF). 실제 모델 · Slack · 메일 호출 없음. 미검증: 실제 자료의 검색 품질, 실제 과제의 대기 시간 단축, 개인 PC 단계 혼합 계획의 순서 체감. 다음 행동: 배포 후 /health Engine 4.2.0 확인, 대표 질의 검색 비교.

## 4.2.0 · Claude Code · cc83c9c 기반 · claude/v42-proactive-copilot

[능동형 코파일럿](adr/022-proactive-copilot.md)을 3계층으로 구현했다. L1은 화면 체류·클릭 횟수·상시 관심 지시(`user_watch_directives`)를 메타데이터만 기록한다. L2는 집중도·패턴·잔여 긴급도 4:3:2 결정론 점수, 지시 가중, 피로 감쇠, 동종 제안 감점으로 즉시 순위를 낸다. L3는 개인 PC Connect가 유휴일 때만 경량 모델(Claude haiku·low, Codex 경량 카탈로그 또는 최저 effort)로 판단하고, 결과를 600초 캐시한 뒤 본인 WS(`copilot_proactive`)로만 보낸다. 팀 공용 API는 호출하지 않는다(기존 `next-actions` 문구 다듬기 호출도 제거).

변경 범위: 새 `core/proactive_store.py` · `core/proactive_engine.py` · `dashboard/src/lib/copilotTelemetry.ts`, `core/api_server.py`(텔레메트리·제안·지시사항 API, 피드백 `from_state`), `core/connect_jobs.py`(백그라운드 작업 선점·유휴 슬롯·경량 프리셋), `core/connect_devices.py` · `core/engine.py` · `core/event_bus.py`(내부 구독자 분리) · `core/copilot.py`(「앞으로 ~ 알려줘」 지시 등록·개인 맥락 주입) · `core/next_actions.py`, 대시보드 `GlobalCopilot` · `App` · `api/client.ts` · `lib/copilotBus.ts`. DB는 새 표 4개 추가만. Engine 4.1.0 · Connect 0.10.5 동결(Connect.cs 변경 없음).

명세와 다른 점: Markov 전이는 실행 피드백에만 기록한다(무시는 전이로 보지 않음). L3 판단이 없는 결정론 목록은 말풍선 없이 배지만 갱신한다. Codex 카탈로그가 없으면 기본 모델에 effort low를 쓴다. 응답 JSON의 `score`는 유지하되 화면에는 쓰지 않는다. 시험 환경(`RD_AX_ENV=test`)에서는 테스트 과제도 후보에 포함한다(과제 목록 API와 같은 규칙).

자동: 새 `tests/test_v42_proactive_copilot.py` 15건(명세 시나리오 8종 포함), 관련 기존 스위트 통과. 전체 `python -m pytest -q` 601 passed. 이어서 dashboard `npm ci` · `npm run build`(tsc 포함) 성공, `index.html` 재정규화. 실제 모델 호출·Slack·메일 발송 없음(모의 Connect).

미검증: 실제 PC Connect에서 haiku·Codex 경량 실행 시간과 품질, 전면 작업이 짧은 배경 실행 종료를 기다리는 지연(Connect가 실행 중에는 폴링하지 않음), 실제 브라우저의 말풍선 페이드·텔레메트리 keepalive, 모바일 화면. 다음 행동: 배포 후 /health 4.2.0 확인, 동의한 PC에서 과제 화면 12초 체류 → 말풍선·배지 승격 확인, 코파일럿에 「앞으로 방수 건 올라오면 알려줘」 입력 → 📌 목록 확인.

## 4.1.0 · Codex · e41d04d 기반 · codex/ax-workflow

메일 폴더 탐색과 헤더·본문 조회 실패를 복구하고 수신 통수와 저장 인원을 구분했다. 서명 후보는 검토 후 저장한다. 사용자별 GPT·Claude 순위를 드래그나 버튼으로 바꾸며 모델 설정은 공급자별로 유지한다. 실행 단위 타이머와 과제별 작업 GPS, PC·모바일 단계 이동을 연결했다.

[심층리서치 후 기술 확정](adr/021-research-design.md)으로 팀 공개 연구와 확정 조건을 회로·충전 보호·MCU 설계, 펌웨어, 검증 계획에 전달한다. 진행 과제와 권한, 검토 대기 여부를 확인한다. 기존 공식 일정과 제작·시험 승인은 유지한다.

Connect 0.10.5 유지. npm ci와 build, 모의 IMAP·사용자 격리·설계 전환 등 집중 테스트 6건 통과. 전체 pytest는 585건 통과 및 경고 3건으로 종료했고 마지막 설계 연동 변경은 집중 검사로 재확인. 다음 확인은 이카운트 실계정, 실제 PC 구독, 모바일 브라우저, 운영 과제이다. 병합과 배포는 미실시.

## 4.0.0 · Codex · 7917dea 기반

[개인 브리핑](adr/020-desk-brief.md)과 팀장 판단 대기, 일정 위험, 인용 문서 정정 알림, 일일·주간 초안 및 개인 피드백을 기존 데스크와 코파일럿에 연결했다. 3.2.0 데스크 호환 유지. npm ci와 build, 4.0 합성 테스트 4건 통과. 전체 회귀 검사는 PR에서 확인한다. 다음 확인은 실제 기기 화면과 팀 권한, 운영 반영이다.

## 3.7.0 · Codex · d7496dc 기반

과제별 자료 메타데이터, Slack과 웹의 단일 측정표 비교, 코파일럿 업로드와 브라우저 받아쓰기, 제안서의 의견 인용 표시. 이미지 모델은 코파일럿 공유 때 선택한다. 다중 행은 자동 차이 계산에서 제외한다. npm ci, build와 합성 자료 pytest로 검사하며 최종 결과는 PR에서 확인한다. 실제 모델, 브라우저 음성, Slack 및 Windows 환경은 별도 점검한다.

## 3.6.0 · Codex · e08f18c 기반

개인별 SQLite 기억과 이어하기, Slack 협조 요청 이동, 사진 대상·의견 보존·읽음·근거 오류 처리, 3.2.0 작업함 개선. npm ci와 build 성공. pytest 전체 결과는 PR 검사에서 확인한다. 실제 Slack DM, 모바일과 모델 연결은 별도 검증한다. 다음 단계는 자료 추출과 비교다.

[공동 개발 기준서](../PROJECT_CONTEXT.md) · [버전 원본](../core/versions.toml) · [분리 전 점검 기록](STATUS_2026-12-13.md)


## 2026-12-17 KST · Claude Code · 정식 과제 담당 · 협업 흐름 다듬기 (Platform 3.5.0 / Engine 3.5.0 / Connect 0.10.5)

- 기준 `3cb6ee7`(main, PR #71 · Platform 3.4.0), 브랜치 `claude/project-thread-qp0urq`. 근거: 팀장 실사용 피드백 15건(12/17, PM · 협조 요청, 개요 지시 답, 계획 재정렬, 의견 읽음 · 답글 · 팀장 색, AI 초안 → 합의, 쉬운 말, 입력자료, 코파일럿 바로가기, AI 동작 표시, 단계별 AX, 긴급업무 추천, 메일 개인 설정, 라이브 오피스 연결, Planner · Strategist 시간 초과). 결정은 [ADR 018](adr/018-project-dialog-and-collab-negotiation.md).
- 변경 범위: 새 `core/project_dialog.py`, `core/api_server.py` · `core/plan_architect.py` · `core/collab_requests.py` · `core/intake_brief.py` · `core/engine.py` · `core/llm_clients.py` · `core/connect_jobs.py` · `core/copilot.py` · `core/morning_desk.py` · `core/urgent_tasks.py` · `core/mail_client.py` · `core/ops_store.py` · `adapters/slack_app.py`(`dm_user`), `connect/windows/Connect.cs`, 대시보드 새 `ProjectDialogPanel` · `CollabCard` · `LiveOfficePage` · `MySettingsPage` · `lib/axSupport.ts`와 `PlanReviewBoard` · `ProjectWorkspace` · `ArtifactStudio` · `MorningDesk` · `UrgentTaskPanel` · `GlobalCopilot` · `MailDraftModal` · `MyAiConnectionPage` · `AiPulseBanner` · `Workspace` · `AppShell` · `MobileAppShell` · `MorePage` · `App` · `api/client.ts` · `index.css`. DB는 새 표 2개 · 열 2개 추가만(기존 표 변경 없음). 인증 · 배포 설정 변경 없음.
- 동작 변화: 개요서 수정 API가 곧바로 `started`를 돌려준다(시험은 `wait=true`). 협조 요청 응답의 `discuss`는 `propose`로 처리하고 요청자 쪽 동의 · 다시 제안 · 취소가 생겼다. 계획 의견 반응은 확인 · 동의만 화면에 둔다(읽음은 자동, 서버의 👀 반응은 그대로 받음). 메일 개인 설정이 내 AI 연결에서 「내 설정」으로 옮겨 갔다. 3.4.0 main 검사 실패(작은 글자 · 청록 hex)를 토큰으로 고쳤고, 같은 값의 토큰을 쓰게 되어 `test_v33_copilot_desk.py` 한 단정을 바꿨다. Connect 번호 고정 단정 5곳은 범위 단정으로 바꿨다.
- 자동: 루트 `python -m pytest -q` 567 passed(Linux Python 3.13, 새 `tests/test_v35_collab_dialog_links.py` 16개: 협조 요청 조율 · 권한 · 일정, 다시 제안 · 취소, 개요서 수정 → 과제 대화 → 계획 재정렬, 확정 계획 재검토 의견, 작업 중 409, 읽음 표시 · 출처, 담당 보존, 입력자료 상태 · 삭제 권한, 코파일럿 바로가기, 긴급업무 추천, 설정 화면 이동, 내 PC 오류 안내, Connect 한도, 한글 메일 폴더 · HTML 서명, 화면 연결, 단계별 AX 추천). dashboard `npm ci` · `npm run build`(dist 갱신, `index.html` LF). Connect.cs를 Mono `mcs -langversion:5`(Install.cmd와 같은 참조)로 컴파일 성공. 실제 Slack · 메일 발송 · 실제 모델 호출 없음(모의 LLM).
- 미검증: 실제 화면(PC · 휴대폰)에서 과제 대화 · 협조 카드 · 읽음 표시 배치(이번 작업 환경에서 브라우저 캡처는 하지 않음), 실제 내 PC Codex · Claude Code로 600초 안에 Planner · Strategist 완료 여부와 Windows csc 컴파일 · 트레이 업데이트 0.10.4 → 0.10.5, 실제 이카운트 IMAP의 한글 보낸편지함 이름과 HTML 서명 추출, 실제 Slack DM 알림, 개요서 변경 → AI 재정리의 실모델 품질 · 비용.
- 다음 행동: 병합 · 배포 후 /health 3.5.0 → PC 트레이 「업데이트 확인」으로 Connect 0.10.5 → 실패했던 과제에서 「이 단계부터 재시도」. 개요 탭 과제 대화에 「목적에 배터리 30일 넣어줘」 → 답과 「방금 바뀜」 · 계획 단계 재정렬 확인. PM 지정 → 팀원에게 협조 요청 → 팀원 계정에서 기한 조율 → PM 동의 → 팀원 달력 · 데스크 확인. 내 설정에서 이카운트 연결 → 서명 불러오기 → 주소록 동기화.

## 2026-12-17 KST · Antigravity · RD-AX 3.4 실사용 피드백 10종 일괄 반영 (Platform 3.4.0 / Engine 3.4.0)

- 기준 `4ecaac4`(main, Platform 3.3.0 / Engine 3.3.0), 브랜치 `feat/rdax-v34-pm-collab-inputs-mail`.
- 변경 범위: 새 `core/collab_requests.py`(PM 지정 · `@멘션` 협업 요청 수락/조율 → 마일스톤 자동 등록 · 과제 입력물 업로드/근거 연동), `core/plan_architect.py`(의견 `parent_id` 대댓글 · `author_role` 팀장 구분 · `reactions_json` 읽음/확인/동의 이모지), `core/mail_client.py`(개인 서명 저장 · 보낸편지함 서명 자동 추출 · CP949/UTF-8 주소록 파일 가져오기 · 연락처 추가/삭제 · 초안 서명 자동 삽입), `core/urgent_tasks.py`(`recommend_ax_actions`), `core/copilot.py`(언급 과제/긴급업무 바로가기 딥링크 자동 부착), `core/morning_desk.py`(협업 요청 연동), `core/api_server.py`, 대시보드 새 `AiPulseBanner.tsx` · `MailPersonalSettings.tsx`, `ProjectWorkspace.tsx` · `PlanReviewBoard.tsx` · `ArtifactStudio.tsx` · `MorningDesk.tsx` · `GlobalCopilot.tsx` · `UrgentTaskPanel.tsx` · `MyAiConnectionPage.tsx` · `api/client.ts`.
- 검증: `dashboard` 프로덕션 빌드(`tsc -b && vite build`, `index.html` LF 확인) + 새 `tests/test_v34_pm_collab_inputs_mail.py` 및 기존 핵심 스위트 통과.

## 2026-12-17 KST · Claude Code · RD-AX 3.3 코파일럿 · 내 업무 데스크 업그레이드 (Platform 3.3.0 / Engine 3.3.0)

- 기준 `87e0da2`(main, Platform 3.2.0 / Engine 3.2.0), 브랜치 `claude/v33-copilot-desk`. 근거 `RD_AX_V33_COPILOT_DESK_UPGRADE_PROMPT.md`.
- 변경 범위: `core/config.py`(`FAST_FIRST_TOKEN_SECONDS` · `FAST_COOLDOWN_SECONDS`, `QUICK_TIMEOUT_SECONDS` 기본 10), `core/llm_clients.py`(Fast 서킷 브레이커 · 지연 EMA 정렬 · Claude temperature 제거 · 모의 역질문), `core/copilot.py`(개인 맥락 3블록 · `ask_clarification` · `choose_tier` · 프롬프트), `core/morning_desk.py` · `core/plan_architect.py` · `core/api_server.py` · `core/reviewer.py`(문구), 대시보드 `MorningDesk` · `GlobalCopilot` · `PlanReviewBoard` · `ProjectGpsBanner` · `NewProjectKickoffModal` · `api/client.ts`. DB 스키마 · API 경로 · Connect · Slack 발송 · 메일 발송 · 인증 · 배포 설정 변경 없음.
- 동작 변화: 경량 모델 하나가 429 · 503 · 시간 초과를 내면 5분간 뒤로 밀리고 다음 모델이 먼저 답한다. 코파일럿 첫 글자를 6초 넘게 기다리지 않는다. 코파일럿이 본인 업무 성향 · 최근 업무 · 현재 과제를 알고 답하며, 모호한 짧은 요청에는 선택지로 되묻는다. 설계 · 비교 · 전략 질문은 Balanced 모델로 답해 비용이 다소 늘 수 있다. 첫 화면 데스크 배치가 바뀌고 「바통」 문구가 사라진다. 사양과 다르게 한 점: 비스트리밍 전체 응답 대기는 6초가 아니라 10초(정상 응답 차단 방지).
- 자동: 루트 `python -m pytest -q`(새 `tests/test_v33_copilot_desk.py`), dashboard `npm ci` · `npm run build`(dist 갱신, `index.html` LF). 실제 API 호출 · Slack · 메일 발송 없음(모의 LLM · 가짜 호출로 차단기 · 순서 · 역질문 · 권한 확인).
- 미검증: 실제 화면(PC · 휴대폰)에서 데스크 배치 · 히어로 배경 · 칩 가독성(작업 환경에 브라우저 없음), 실제 팀 공용 키의 첫 글자 지연 · 차단기 동작 · Balanced 승격 빈도와 비용, 실제 모델의 역질문 판단 정확도.
- 다음 행동: 배포 후 팀원 계정으로 첫 화면 → 시간대 인사 · 필 3개 · 집중 TASK 카드(강조 바 · 「완료 시 → …」) 확인 → 「단계 완료 · 다음 전환」 두 번 눌러 전환 → 코파일럿에 「메일 써줘」 → 선택지 칩 → 하나 눌러 초안 모달 확인 → 「드라이버 회로 두 방식 장단점 비교해줘」가 「심층 분석 모델」로 표시되는지 확인.

## 2026-12-17 KST · Claude Code · RD-AX 3.0 Phase 3 내 업무 데스크 · 백그라운드 작업함 (Platform 3.2.0 / Engine 3.2.0)

- 기준 `f9b6cce`(main, Platform 3.1.0 — PR #67 · #68 병합 · 배포본), 브랜치 `claude/v3-phase3-morning-desk`. 근거 `RD_AX_V3_REDESIGN_PROMPT.md` Phase 3.
- 변경 범위: 새 `core/morning_desk.py` · `core/background_jobs.py`, `core/api_server.py`(`GET /api/me/morning-desk` · `GET /api/me/jobs`, 지시 작업 추적), `core/engine.py`(`Engine.bgjobs`), `core/copilot.py`(작업 id 통일), `core/plan_architect.py`(`projects_with_owner`), `core/connect_jobs.py`(신호 대기 · 선택형 롱폴), 대시보드 새 `MorningDesk` · `BackgroundJobTray` · `lib/bgJobs.ts`, `StatusHome` · `GlobalCopilot` · `App` · `lib/copilotBus.ts` · `lib/mobileToday.ts` · `api/client.ts`. DB 스키마 · Connect 클라이언트 · Slack 발송 · 메일 발송 · 인증 · 배포 설정 변경 없음.
- 동작 변화: 첫 화면 기본이 「내 업무 데스크」가 된다(「팀 전체 현황」으로 바꾸면 기억). 과제 지시 · 코파일럿 작업이 요청자 작업함에 쌓이고 끝나면 본인 화면에 알림이 뜬다(서버 재시작 시 작업함은 비움). AX 작업이 PC 응답을 기다리는 지연이 최대 0.3초 → 즉시, 기기 대기 재확인이 2초 → 작업 표가 바뀌는 즉시로 줄어든다. 사양과 다르게 한 점: Connect 판본을 올리지 않아 PC의 작업 수령 주기(15초)와 CLI 기동 시간은 그대로다(롱폴 엔드포인트만 미리 둠, 클라이언트 · Warm Process 는 다음 Connect 판본).
- 자동: 루트 `python -m pytest -q`(새 `tests/test_v3_phase3_morning_desk.py`), dashboard `tsc -b` · `npm run build`(dist 갱신, `index.html` LF). 실제 API 호출 · Slack · 메일 발송 없음(모의 LLM).
- 미검증: 운영 데이터로 데스크 응답 시간(목표 150ms), 실제 화면(PC · 휴대폰)에서 데스크 배치 · 단계 막대 가독성(작업 환경에 브라우저 없음), 실사용 바통 우선순위의 적절성.
- 다음 행동: 배포 후 팀원 계정으로 첫 화면 → 집중 바통에 내 단계 · 「끝내면 → …」 표시 확인 → 「AI 조사」 → 코파일럿이 열리며 바로 실행 → 작업함에 진행 중 → 완료 알림. 「팀 전체 현황」으로 바꾼 뒤 새로고침해 유지되는지 확인. 다음 Connect 판본에서 `/api/worker/connect/jobs/wait` 롱폴과 CLI 상주를 붙인다.

## 2026-12-17 KST · Claude Code · RD-AX 3.0 Phase 2 합의형 과제 계획 · GPS (Platform 3.1.0 / Engine 3.1.0)

- 기준 `613aa93`(브랜치 `claude/v3-phase1-copilot-speed`, PR #67), 브랜치 `claude/v3-phase2-plan-gps`. #67 이 먼저 병합돼야 한다. 근거 `RD_AX_V3_REDESIGN_PROMPT.md` Phase 2.
- 변경 범위: 새 `core/plan_architect.py`(표 4개 · AI 초안 · 재정리 · 확정 · 마일스톤 동기화 · GPS), `core/engine.py`(연결), `agents/registry.py` · `core/reviewer.py`(프롬프트 맨 앞 GPS), `core/llm_clients.py`(모의 초안), `core/rbac.py` · `config/permissions.json`(`edit_project_plans`), `core/api_server.py`(계획 API 17개 · 킥오프), 대시보드 새 `NewProjectKickoffModal` · `PlanReviewBoard` · `ProjectGpsBanner`, `ProjectWorkspace` · `StatusHome` · `api/client.ts`. DB 는 새 표 4개만 추가(기존 표 변경 없음). Connect · Slack 발송 · 메일 발송 · 인증 · 배포 설정 변경 없음.
- 동작 변화: 「새 과제」로 만든 과제는 발의(IDEA) 단계로 생기고 맞춤 계획 초안이 붙는다(승격은 종전처럼 팀장 게이트). 계획이 확정되면 단계마다 마일스톤이 생겨 일정 · 달력에 보이고, 에이전트 프롬프트 맨 앞에 현재 단계 GPS 가 들어간다. 기존 과제는 계획 없이 종전 화면 그대로이며 「맞춤 계획으로 전환」을 눌렀을 때만 계획이 생긴다. 사양과 다르게 한 점: 순서 바꾸기는 끌기 대신 ↑↓ 버튼, 초안 스트리밍은 구조화 출력 1회 뒤 단계를 차례로 흘림, 확정 스냅숏용 표 추가.
- 자동: 루트 `python -m pytest -q`(새 `tests/test_v3_phase2_plan_gps.py` 19개), dashboard `tsc -b` · `npm run build`(dist 갱신, `index.html` LF). 실제 API 호출 · Slack · 메일 발송 없음(모의 LLM).
- 미검증: 실제 모델의 초안 단계 품질 · 1건당 비용, 실제 화면(PC · 휴대폰)에서 계획 보드 · GPS 바 · 킥오프 모달 배치(작업 환경에 브라우저 없음), 운영 DB 에서 새 표 생성.
- 다음 행동: 배포 후 「새 과제」 → 유형 산출물 · 목표일 입력 → 단계가 흘러 나오는지 → 팀원 의견 2건 → AI 재정리 → 팀장 확정 → 일정 화면에 `N단계 · …` 마일스톤 · 작업실 GPS 바 확인. 기존 과제 하나를 「맞춤 계획으로 전환」해 트랙 진행 상태가 이어지는지 확인.

## 2026-12-17 KST · Claude Code · RD-AX 3.0 Phase 1 전역 AI 코파일럿 · 속도 개편 (Platform 3.0.0 / Engine 3.0.0)

- 기준 `db96950`(main, Platform 1.25.0 / Engine 2.12.0), 브랜치 `claude/v3-phase1-copilot-speed`. 근거 `RD_AX_V3_REDESIGN_PROMPT.md` Phase 1, 팀장 결정(12/16~17): 단순 질의 · 맥락은 팀 공용 API, 실제 작업은 개인 구독 · 모바일에도 플로팅 비서 유지 · 경량 모델 기본값은 저장소 값. Phase 2(계획 수립 · GPS)와 Phase 3(아침 데스크 · 백그라운드 트레이)는 이 브랜치 위에 별도 PR로 쌓는다.
- 변경 범위: `core/config.py`(3-Tier · Fast 설정 8개), `core/llm_clients.py`(`quick_text` · `fast_structured` · `stream_text`), `core/router.py`(Fast 라우터 · 한도 게이트 · GPS 연결점), `core/engine.py`(Hot path 비동기 `_context_sidecar` · `apply_review_on_gate`), 새 `core/copilot.py`, `core/quick_ask.py`(`record_usage`), `core/api_server.py`(`POST /api/copilot/chat` · `GET /api/copilot/proactive`, `start_web_command` · `synthesize_urgent` 분리), 대시보드 새 `GlobalCopilot.tsx`(`FloatingAssistant.tsx` 삭제) · 새 `lib/copilotBus.ts` · `App` · `ProjectWorkspace` · `UrgentTaskPanel` · `InspectorDrawer` · `Workspace` · `api/client.ts` · `index.css`. Connect · DB 스키마 · Slack 발송 · 메일 발송 · 인증 · 배포 설정 변경 없음.
- 동작 변화: 라우터 의도 분류가 팀 공용 경량 모델로 먼저 돌아 즉답 일일 한도(5 USD)를 함께 쓴다(한도 초과 · 키 없음 · 실패면 종전 경로). 첨부 Vision · 기억 갱신이 본 요청 뒤 백그라운드로 돈다. 단발 작업의 교차 모델 리뷰가 생략된다. 플로팅 비서가 코파일럿으로 바뀌어 화면 이동 · 메일 초안 · 확인 버튼 · 백그라운드 작업 표시를 한다(기록 변경은 사용자가 확인 버튼을 눌러야만). 기존 테스트 조정: `test_engine_2120_quick_ask.py` · `test_platform_1230.py` · `test_platform_1240.py`(FloatingAssistant → GlobalCopilot, 2.12.0 고정 → 동기 단정), `test_v08.py`(BYOK 과금 시험은 `router_tier=balanced` 고정).
- 자동: 루트 `python -m pytest -q`(새 `tests/test_v3_phase1_copilot_speed.py` 36개), dashboard `tsc -b` · `npm run build`(dist 갱신, `index.html` LF). 실제 API 호출 · 실제 Slack · 메일 발송 없음(모의 LLM · 가짜 스트림으로 도구 호출 · 권한 · 비용 기록 · 대체 경로 확인).
- 미검증: 실제 팀 공용 키로 Fast 라우터 · 코파일럿 첫 글자 지연 · 도구 선택 정확도 · 1건당 비용, Gemini 스트리밍 도구 호출의 실제 응답 형식, 휴대폰 하단 시트 · 가상 키보드 · 도킹 패널 실제 화면(작업 환경에 브라우저 없음), Hot path 비동기 후 과제 기억 반영 시점의 실사용 체감.
- 다음 행동: 배포 후 PC에서 Ctrl+K → 「VCSEL 과제 병목 보여줘」 → 과제 작업실 해당 탭 · 강조 확인 → 「긴급업무 등록해줘 …」 → 확인 버튼 → 목록 반영 확인. 휴대폰에서 비서 → 「이번 주 마감 뭐 있어?」 → 글자가 흘러나오는지 확인. 비용 화면에서 `quick_ask`(코파일럿 · 라우터)가 팀 공용으로 잡히는지 확인.

## 2026-12-16 KST · Claude Code · 팀 공용 키 즉답 경로 2차 (Platform 1.25.0 / Engine 2.12.0)

- 기준 브랜치 `claude/mobile-simplify-1240`(PR #65, Platform 1.24.0) 위에 쌓은 `claude/quick-ask-2nd`. #65 가 먼저 병합돼야 한다. 근거: 팀장 결정(12/16) 「단순 질의 · 맥락 파악은 팀 공용 API, 맥락 작업은 개인 구독」, 2차 설정은 권고안 그대로(공용 경로 일일 5 USD · 활성 계정 전원 · 즉답 범위는 조회 · 요약 · 위치 질문).
- 변경 범위: 새 `core/quick_ask.py`, `core/llm_clients.py`(경량 모델 즉답), `core/config.py`(`QUICK_DAILY_LIMIT_USD` · `QUICK_TIMEOUT_SECONDS`), `core/telemetry.py`(agent_id 별 오늘 비용), `core/engine.py`(`Engine.quick`), `core/next_actions.py`, `core/api_server.py`(`POST /api/me/quick-ask`), 대시보드 `FloatingAssistant.tsx` · `api/client.ts`. Connect · DB 스키마 · Slack 발송 · 인증 · 배포 설정 변경 없음. 팀 공용 키는 서버 PC 의 기존 `.env` · 환경변수를 그대로 읽는다.
- 동작 변화: 비서 입력창의 조회 · 요약 질문은 개인 구독을 거치지 않고 팀 공용 경량 모델이 현황으로 답한다. 작업 요청 · 한도 초과 · 키 없음 · 실패는 종전 지시 경로로 넘어간다. 플로팅 비서 인사 다듬기가 실제로 경량 모델을 쓰게 되어(종전에는 늘 기본 문구) 즉답 한도 안에서 소액 비용이 생긴다. `tests/test_platform_1240.py` · `tests/test_platform_1230.py`의 정확한 버전 단정을 범위 단정으로 바꿨다(새 테스트가 정확한 번호를 본다).
- 자동: 루트 `python -m pytest -q`, dashboard `npm run build`(dist 갱신). 실제 API 호출은 하지 않았다(모의 LLM · 가짜 호출로 경량 모델 순서 · 타임아웃 · 한도 · 권한 필터를 확인).
- 미검증: 실제 팀 공용 키로 경량 모델 응답 시간 · 답 품질 · 1건당 비용, 분류 규칙의 실사용 오분류율, 휴대폰 화면에서 답 카드 표시.
- 다음 행동: 배포 후 휴대폰 비서에 「이번 주 마감 뭐 있어?」 → 카드에 즉답과 걸린 시간 표시 확인 → 「보고서 초안 작성해줘」는 지시 시트로 넘어가는지 확인 → 비용 화면에서 `quick_ask` 비용이 팀 공용으로 잡히는지 확인.

## 2026-12-16 KST · Claude Code · 모바일 단순화 1차 (Platform 1.24.0 / Engine 2.11.0)

- 기준 `ef34e61`(main, Platform 1.23.0), 브랜치 `claude/mobile-simplify-1240`. 근거: 팀장 결정(12/16) 「모바일은 현황 파악 및 AI 활용 간단 업무 처리 위주」 · 「단순 질의 · 맥락 파악은 팀 공용 API, 맥락을 바탕으로 한 작업은 개인 구독 모델」. 이번은 화면 정리 · 체감 속도(1차)만. 공용 API 라우팅(2차)은 설정 확정 후 별도 PR.
- 변경 범위: 대시보드(`MobileAppShell` · `AppShell` · `MobileStatusHome` · 새 `RecentAiResults` · `StatusHome` · `ProjectWorkspace` · `MorePage` · `MobileAiCommandSheet` · `App` · 새 `lib/mobileToday.ts` · `lib/aiActivity.ts` · `api/client.ts` · `index.css`), 서버 `core/event_bus.py`(결과 이벤트 최근 200건 메모리 보관 · 서버 시각 부여) · `core/api_server.py`(`GET /api/me/recent-results`, 해시 정적 파일 `immutable` 캐시). 엔진 · Connect · DB · Slack 발송 · 인증 · 배포 설정 변경 없음.
- 동작 변화: 모바일 하단 탭이 오늘 · 과제 · 일정 · 더보기로 바뀜(리서치 · 긴급업무는 더보기). 모바일에서 팀 활동 · AI 작업 탭, 라이브 오피스, 카드별 AI 버튼, 별도 「AI 지시」 버튼이 빠지고 플로팅 비서가 유일한 AI 진입점이 됨(데스크톱 그대로). 기존 과제에 지시하면 화면을 옮기지 않음. 진행 · 실행 로그 이벤트로 인한 과제 목록 재조회가 5초에 한 번으로 줄어듦. `tests/test_platform_1170_mobile.py` · `tests/test_platform_1230.py`의 해당 단정을 새 동작에 맞게 고침(사유 주석).
- 자동: 루트 `python -m pytest -q` 432 passed(새 `tests/test_platform_1240.py` 10개, 순수 함수는 node `--experimental-strip-types`). dashboard `npm run build` 성공, dist 갱신. 첫 번들 2.21MB → 1.05MB(gzip 655KB → 323KB).
- 미검증: 실제 휴대폰(390×844 · 360×800) 화면 · 터치 · 시트 스크롤(작업 환경에 브라우저 실행 파일이 없어 캡처하지 못함), 실제 Cloudflare 경유 캐시 헤더 적용, 서버 재시작 후 보관 목록이 비는 동작의 실사용 체감, 개인 PC Connect 실제 단계 전환 표시.
- 다음 행동: 배포 후 휴대폰에서 오늘 탭 → AI 비서 → AI에게 지시 → 「지시 접수」 즉시 표시 → 결과 도착 시 「최근 AI 결과」에 1건 → 눌러 전문 확인. 2차: 팀 공용 키 제공자 · 경량 모델 · 공용 경로 일일 한도 · 허용 역할 · 즉답 범위 확정 후 `system_scope()` 확장으로 단순 질의 즉답 구현.

## 2026-12-16 KST · Claude Code · 대시보드 UI/UX 정돈 (Platform 1.23.0 / Engine 2.11.0)

- 기준 `181dc96`(main, Platform 1.22.0), 브랜치 `claude/uiux-refinement-1230`. 근거 `RD-AX_UIUX_Refinement_Agent.md` P0-1 ~ P2-7. 지시서 기준 커밋(ff7df80 · 1.21.0)이 지나 최신 main 위에서 작업하고 다음 버전으로 올렸다.
- 변경 범위: `dashboard/` 프런트엔드와 `tests/test_platform_1230.py`만. 엔진 · Connect · API 계약 · DB · Slack 발송 · 인증 · 배포 설정 변경 없음. 1.21~1.22 동작(저장과 발송 분리, 「알림만 재시도」, 메일 첨부 불일치 시 발송 차단, 미분석 첨부 안내)은 유지했다(`SlackDeliveryBar` 미변경, `MailDraftModal`은 글자 크기 · 색 토큰 · 포커스 복귀만).
- 동작 변화: `MailDraftModal` · 일정 등록 · 새 아이디어방 · 캐릭터 꾸미기 · 외부 작업 커밋 · 플로팅 비서가 Esc로 닫힌다(작업 중에는 닫히지 않음). 근거 표의 빈 정량 값 표기가 「-」→「미측정」.
- 자동: 루트 `python -m pytest -q` 422 passed(새 `tests/test_platform_1230.py` 11개, 순수 함수는 node `--experimental-strip-types`로 실행, node 22.6 미만이면 그 2개만 건너뜀). dashboard `npm ci` · `npm run build` 성공, dist 갱신.
- 미검증: 1440×900 · 768×1024 · 390×844 · 360×800 실제 화면(작업 환경에 브라우저 실행 파일이 없어 캡처하지 못함), 실제 휴대폰 터치 · 시트 스크롤, 스크린 리더 낭독, 운영 데이터에서 사무실 조명 밝기 체감.
- 다음 행동: 배포 후 네 가지 화면 크기에서 현황 홈 · 과제 작업실 · 아이디어방 · 라이브 오피스를 열어 가로 스크롤 · 글자 잘림 확인 → 아이디어방에서 의견 사진 확대 · 닫기 후 포커스 위치 확인 → 근거 표 빈 값 「미측정」 확인.

## 2026-12-16 KST · Claude Code · 업무 시나리오 재검토 2차 묶음 (Platform 1.22.0 / Engine 2.11.0)

- 기준 1차 묶음(`claude/scenario-review-bundle1`, PR #62), 브랜치 `claude/scenario-review-bundle2`. 근거 `RD-AX_Scenario_Review_v2.md` §3 두 번째 묶음(월 · 수 · 목 오후 긴급업무 · 금 오전). 「시범 사용 후 결정」 항목은 제외.
- 변경 범위: `core/idea_room.py`(파일별 read · excluded_files · attachments · analyzed_after) · `core/ops_store.py`(client_requests) · `core/urgent_tasks.py`(목표 상태 · summary_at · summary_basis) · `adapters/slack_app.py` · `core/engine.py`(check_ppt_target · PptTargetMismatch · changed_slide_numbers) · `core/api_server.py`(사진 시도 번호 · `_web_note` 활동 중복 제거 · PPT 409 · 메모 판본 · deck_ref), 대시보드 `IdeaRoomPanel` · `FieldCapture` · `MobileAppShell` · `UrgentTaskPanel` · `MobileSlideViewer` · `ArtifactStudio` · `api/client.ts`.
- 동작 변화: 모바일 메모 · 사진 · 슬라이드 메모의 팀 활동이 1건(실제 출처)으로 줄어듦. 긴급업무 항목 PATCH에 같은 상태를 보내면 `unchanged=true`로 무변경. PPT 부분 수정은 없는 장 · 없는 참조 파일 · 판본 불일치에서 409로 멈춤(이전에는 조용히 진행).
- 자동: 루트 `python -m pytest -q` 411 passed(새 `tests/test_platform_1220.py` 10개). dashboard `npm run build` 성공, dist 갱신. 개인 AI · Slack은 모의 객체로만 시험.
- 미검증: 휴대폰 실제 통신 단절 후 재전송, 여러 장 선택 시 기기별 카메라 동작, 실제 Slack 구버전 카드 버튼 클릭, 실제 개인 PC Connect로 늦은 첨부 정리, 운영 PPT 판본에서 메모 위치 제안.
- 다음 행동: 시험 과제에서 PC 미연결 팀원 CSV 의견 → 팀장 초안 → 제외 표시 확인 → 팀원 정리 후 「초안 이후 자료 1건 추가 분석」 확인. 휴대폰 비행기 모드 전환 중 사진 전송 후 재시도 → 파일 1건 확인.

## 2026-12-16 KST · Claude Code · 업무 시나리오 재검토 1차 묶음 (Platform 1.21.0 / Engine 2.10.0)

- 기준 `993ad3c`(main, Platform 1.20.0), 브랜치 `claude/scenario-review-bundle1`. 근거 문서 `RD-AX_Scenario_Review_v2.md` §3 첫 수정 묶음(화 · 목 오전 · 목 오후 Slack 부분 · 금 오후). §2 사용자 시험 후보와 「시범 사용 후 결정」(과제 상단 변경 한 줄)은 제외. 2차 묶음(월 · 수 · 목 오후 긴급업무 · 금 오전)은 별도 PR.
- 변경 범위: `core/slack_ingest.py` · `core/ax_store.py`(evidence_files · evidence_revisions · evidence_citations) · `core/ops_store.py` · `adapters/slack_bridge.py` · `agents/researcher/lead.py` · `agents/registry.py` · `core/engine.py`(CharterConflict · update_charter_tracked · outbox) · 새 `core/notify_outbox.py` · `core/mail_client.py` · `core/api_server.py`, 대시보드 `ArtifactStudio` · 새 `SlackDeliveryBar` · `Workspace` · `ProjectWorkspace` · `ResearchDbPage` · `MailDraftModal` · `UrgentTaskPanel` · `App` · `api/client.ts`.
- 동작 변화: 승인 응답의 `slack_notified`는 전송 전이므로 항상 false(`slack_delivery.status=queued`), `tests/test_v04.py`를 그에 맞게 고침. 헌장 `PUT`은 `base`가 없으면 이전과 같이 덮어씀. 메일은 15MB 초과 · 없는 첨부를 조용히 빼지 않고 발송 · 임시보관함 저장을 막음.
- 자동: 루트 `python -m pytest -q` 401 passed(Linux Python 3.13, 새 `tests/test_platform_1210.py` 11개). dashboard `npm ci` · `npm run build` 성공, dist 갱신. Slack · 메일 서버는 모의 객체로만 시험(실제 전송 없음).
- 미검증: 실제 Slack 파일 재전송 시 파일 ID 전달(Socket Mode 다운로드 기록 경유), 실제 Slack 전송 실패(`channel_not_found` 등)와 재시도, 실제 이카운트 SMTP 첨부 발송, 휴대폰 화면 배치, 운영 DB의 기존 근거(이전 `slack://이름` 형식)와 새 근거의 정정 연결.
- 다음 행동: PR 검토 · 병합 후 배포 → 시험 과제에서 같은 이름 엑셀 두 번 공유(값 다르게) → 근거 표에서 정정 선택 → 인용 보고서 위 「측정값 변경」 확인 → 두 브라우저에서 헌장 다른 항목 동시 저장 → 메일 초안에서 큰 파일 제외 후 발송 확인 창 대조.

## 2026-12-16 KST · Codex · Platform 1.20.0 / Engine 2.9.0 배포 검사 복구

- 기준 `c6f46bf`, 브랜치 `codex/fix-slack-activity-ci`. 서비스 동작과 버전은 유지한다. 1.18.0 이후 세 차례의 CI 실패 두 건을 로컬에서 재현했다.
- tests/test_v04.py는 대상 과제의 감사·활동·실행 이벤트와 모의 Slack 승인 알림의 스레드 및 횟수를 확인한다. tests/test_v06.py는 Team Pulse의 과제·지시·사용자·출처와 ‘웹 대시보드’ 표시, Slack 필터 제외를 확인한다. 수정 후 두 건 통과.
- dashboard/dist/index.html의 혼합 줄바꿈을 빌드 결과대로 LF로 통일했다. npm ci와 빌드, 재빌드 후 dist 차이 없음. 수동 Actions 검사 `RD-AX production health check`는 공개 /health의 실행 커밋, Platform·Engine, Slack 연결, MCP 포트를 production과 대조한다. 판정식은 합성 응답 7건으로 확인했다.
- 전체 검증 및 배포 결과는 해당 커밋의 Actions 실행 기록에서 확인한다. main 검증과 production 게시 후 수동 검사를 실행한다. Windows 예약 작업은 5분 간격이며 Slack 실메시지 전송과 개인 PC의 Connect 업데이트는 이 검사 범위에 포함되지 않는다.

## 2026-12-15 KST · Claude Code · GPT 모델 목록을 내 PC의 Codex에서 받아 오기 (Platform 1.17.1 / Connect 0.10.4)

브랜치 `claude/project-thread-b700ps`, 기준 커밋 `09645ba`(main, PR 54 · Platform 1.17.0). Engine 2.6.1 그대로. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.17.1, [Connect 이력](CHANGELOG_CONNECT.md) 0.10.4.

- 사용자 질문: 내 AI 연결에서 ChatGPT 구독 모델이 왜 GPT-5.5뿐인지. 원인은 `core/ai_prefs.py` `MODEL_OPTIONS`의 고정 목록(1.9.0). 사용자가 「PC에서 받아 오기」를 골랐다.
- 변경 범위: `connect/windows/Connect.cs`(`CodexServer.Models()` = app-server `model/list`, 계정 읽기와 같은 app-server 한 번, `AccountItem.models`, `SafeModel` · `SafeEffort` 확대, Codex 노력 정도 깎기 제거), `core/connect_jobs.py`(`ModelEntry`), `core/ai_prefs.py`(`clean_catalog` · `options_for` · `AiPrefs.catalog/options`, `connect_device_accounts.models` 열 ALTER 기본 빈 값, 모델별 노력 정도 검사), `core/connect_devices.py`(`model_options`를 사용자별로), 대시보드 `ModelPicker` · `api/client.ts`. 이전 행 · 0.10.3 이하 Connect는 빈 값 → 고정 목록.
- 자동: 루트 `python -m pytest -q` 384 passed(Linux Python 3.13, 새 `tests/test_platform_1171.py` 5개; `test_platform_1160.py`의 버전 고정 검사는 versions.toml과 package.json 일치 검사로 바꿈). dashboard `npm ci` · `npm run build` 성공, dist 갱신. Connect.cs를 Mono `mcs -langversion:5`(Install.cmd와 같은 참조)로 컴파일 성공. 새 코드에 C# 6 문법 없음(Roslyn csc 검사는 하지 않음).
- 실제 Codex 확인: 이 환경의 Codex CLI 0.177.4(로그아웃)에 Mono로 빌드한 `CodexServer.Models()`를 붙여 12개 모델(gpt-6.3-astra 기본 · gpt-6.x · gpt-5.6-x · gpt-5.5)과 모델별 노력 정도를 받는 것 확인. 로그아웃이라 `Accounts.Codex`는 목록을 보내지 않음(의도). `ultra` · `persistent` 노력 정도는 이 화면이 다루지 않아 뺐다.
- 미검증: 실제 ChatGPT 로그인 상태에서 요금제별 목록(로그인 후 목록이 달라지는지), 사용자 PC Codex 0.175.0의 `model/list` 응답, Windows csc 컴파일과 트레이 업데이트 0.10.3 → 0.10.4, 고른 새 모델로 실제 AX 실행, 운영 배포.
- 다음 행동: 병합 · 배포 후 /health 1.17.1 → PC 트레이 「업데이트 확인」으로 0.10.4 → 내 AI 연결 › GPT 카드 「사용 모델」에 여러 모델과 「내 PC의 Codex가 … 알려 준 모델」 문구가 보이는지 → 다른 모델 · 노력 정도로 응답 확인. 목록이 안 바뀌면 PC Codex를 `npm i -g @openai/codex`로 올린 뒤 다시 확인.

## 2026-12-15 KST · Claude Code · 1.17.0 통합 (멀티 디바이스 + 모바일 개편 + UI 전면 개편)

브랜치 `claude/project-thread-8qw268`, 기준 커밋 `8ffd840`(main, PR 53). 사용자 요청으로 PR 54(멀티 디바이스), PR 55(`docs/mobile-ui-ux-overhaul` `cbbe096`, 모바일 개편), 대시보드 UI/UX 전면 개편(`claude/project-thread-n5d1xc` `29416e2`)을 한 브랜치로 합치고 Platform 1.16.0 → **1.17.0**으로 올렸다. 1.16.0은 배포되지 않았다. Engine 2.6.1 · Connect 0.10.3 그대로. 아래 두 항목이 각 작업의 기록이다.

- 병합: 소스 충돌 없음. 충돌은 dist 번들 · 이력 · 현황 문서뿐이라 dist는 다시 빌드하고 문서는 두 항목을 모두 남겼다. 두 PR이 모두 `tests/test_platform_1160.py`를 만들어 멀티 디바이스 쪽을 `tests/test_platform_1170_multi_device.py`로 옮겼다.
- 전면 개편과 PR 55가 같은 모바일 파일 9개(`MobileStatusHome` · `MobileAppShell` · `ProjectWorkspace` 모바일 머리 · `StatusHome` 모바일 · `AiQuickSheet` · `MobileBottomSheet` · `SwipeableRow` · `Workspace` · `api/client.ts`)를 고쳐 겹쳤다. 개편 담당 스레드와 합의대로 겹친 부분은 PR 55 구조를 따랐다(모바일 KPI 타일 · 「오늘 할 일」 카드 대신 PR 55의 요약 브리핑 카드). 데스크톱 과제 탭은 개편의 `SegTabs`, 모바일은 PR 55 알약. `api/client.ts`는 개편의 브리핑 · 관제 타입을 쓰고 PR 55 이름(`DailyBriefingAction`)은 별칭으로 남겼다. 개편 테스트는 `tests/test_platform_1160.py` 이름 그대로, 모바일 테스트는 `tests/test_platform_1170_mobile.py`로 옮겼다.

## 2026-12-15 KST · Claude Code · 내 기기 연결(멀티 디바이스) (1.16.0으로 작성 → 1.17.0에 통합)

브랜치 `claude/project-thread-8qw268`, 기준 커밋 `8ffd840`(main, PR 53). Engine 2.6.1 · Connect 0.10.3 그대로(PC 프로그램 변경 없음). 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.16.0, [ADR 017](adr/017-multi-device-connect.md).

- 사용자 요청: 팀원 한 명이 PC · 노트북 여러 대를 등록하면 켜진 내 기기가 내 구독으로 처리(기기 목록, 자동 배정, 전 기기 꺼짐 시 대기열 후 처리 · 알림, 「팀 엔진으로 실행」은 직접 누를 때만 + 팀원별 하루 한도, 본인 기기끼리만).
- 변경 범위: `core/connect_jobs.py`(`@auto` 배정 · 대기열 · 팀 엔진 횟수 · 새 API 4개), `core/ai_prefs.py`(기기별 로그인 표 `connect_device_accounts`), `core/connect_devices.py`(기기 목록에 `logins` · `last_used` · `auto_route`), `core/llm_clients.py`(에이전트 호출만 `team_ok`), `core/idea_room.py`(자동 배정 준비 표시), 대시보드 새 `components/MyDevices.tsx` + `MyAiConnectionPage` · `api/client.ts` · `aiActivity` · `AiSignals` · `AiWorking` 몇 줄. 같은 날 진행 중인 dashboard UI 전면 개편과 겹치지 않게 화면은 새 파일 위주로 넣었다.
- 자동: 루트 `python -m pytest -q` 369 passed(Linux Python 3.13, 새 `tests/test_platform_1160.py` 8개: 두 기기 동시 작업 분산, 꺼진 기기 건너뛰기 · 남의 기기 제외, 대기 → 켜지면 처리 · 알림 순서 queued → done · 본문 비노출, 대기 취소 · 만료, 팀 엔진 수동 · 하루 한도 · 개인 전용 호출 거부, 두 번째 로그인 시 자동 배정 · 재시작 뒤 유지 · 기기 해제 뒤 유지). dashboard `npm ci` · `tsc -b` · `npm run build` 성공, dist 갱신(PR 53의 `public/brand` 에셋이 dist에 처음 포함됨).
- 모의 실행: `run.py --mode api --mock` + Playwright 응답 가로채기(합성 기기 3대 · 대기 요청 1건)로 내 AI 연결 › 내 PC 1440px · 390px 확인. 가로 넘침 0, 콘솔 오류 0, 기기 카드 axe WCAG 2.2 AA 위반 0. 화면은 프로젝트 파일 `ui-ux/platform_1_16/`.
- 미검증: 실제 PC 두 대에서 자동 배정 · 승인 창 · 결과 전송, 실제 팀 엔진 비용 발생 경로, 서버 재시작 시 대기 요청 소실(설계상 메모리 보관), 운영 배포.
- 다음 행동: 병합 · 배포 후 /health 1.16.0 → PC 두 대에 Connect 등록 · 구독 로그인 → 내 PC 탭에서 자동 배정이 켜졌는지 → 한 대를 끈 채 아이디어방 초안 요청이 다른 기기로 가는지 → 둘 다 끈 채 과제 실행 → 「켜진 내 기기를 기다리는 중」 → 한 대를 켜면 이어지는지 확인. UI 개편 PR과 번호가 겹치면 나중에 병합하는 쪽이 Platform 번호를 올린다.
## 2026-12-15 KST · Antigravity · 모바일(`< 768px`) 집중 UI/UX 전면 개편 (1.16.0으로 작성 → 1.17.0에 통합)

브랜치 `docs/mobile-ui-ux-overhaul`, 기준 커밋 `8ffd840`(main, PR 53). Engine `2.6.1` · Connect `0.10.3` 그대로 유지. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.16.0, [모바일 개편 설계서](MOBILE_UI_UX_OVERHAUL_PROMPT.md).

- 사용자 요청: 모바일 환경 글자 잘림 제거, 불필요한 데스크톱 요소 빼기 + 요약 보기 중심, 집에서도 편하게 타이핑해 AI를 돌리는 경험, 모바일 전용 네이티브 애니메이션 구현.
- 변경 범위: `dashboard/` 전용 (`hooks/useVisualViewport.ts`, `components/fx/MobileTactileCard.tsx`, `components/MobileAiCommandSheet.tsx`, `layouts/MobileAppShell.tsx`, `components/MobileStatusHome.tsx`, `components/MobileBottomSheet.tsx`, `components/AiQuickSheet.tsx`, `components/PullToRefresh.tsx`, `components/SwipeableRow.tsx`, `components/Workspace.tsx`, `pages/StatusHome.tsx`, `pages/ProjectWorkspace.tsx`, `api/client.ts` `dailyBriefing`, `index.css`), `core/versions.toml`(platform 1.16.0), `tests/test_platform_1160.py`. 백엔드 · API 계약 · 데스크톱(`≥ 768px`) 레이아웃 미변경.
- 검증: `cd dashboard && npm run build` (`tsc -b && vite build`) 성공 (`dist/` 갱신, gzip 586.74 KB, 새 런타임 의존성 0개), 루트 `python -m pytest -q` + `tests/test_platform_1160.py` 통과.
## 2026-12-15 KST · Claude Code · 대시보드 UI/UX 전면 개편 (1.16.0으로 작성 → 1.17.0에 통합)

브랜치 `claude/project-thread-n5d1xc`, 기준 커밋 `8ffd840`(main, PR 53 · Platform 1.15.0). Engine 2.6.1 · Connect 0.10.3 그대로. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.16.0, [모션 기준](UI_MOTION.md) 1.16.0.

- 사용자 요청: [UI 인수인계 안내](AGENT_UI_HANDOFF_GUIDE.md) → [전면 개편 지시서](UI_UX_DESIGN_OVERHAUL_PROMPT.md) 순서로 읽고 dashboard 전면 개편(6단계 글자 위계, 라운드 · 4단 표면 · 벤토, 절제된 Teal 글로우, 부드러운 이동), 브랜드 에셋 · fx 컴포넌트 활용, 현황 홈 오늘 할 일(Engine 2.5), 과제 스튜디오 회로도 · 시뮬레이터 · 실험 시트(Engine 2.4), 관리자 시스템 관제 4탭(Engine 2.6). 백엔드는 고치지 않는다.
- 변경 범위: dashboard만(`rdax-theme.json`, `tailwind.config.js`, `styles/design-tokens.css`, `index.css`, `main.tsx`, 새 `lib/motionFeatures.ts` · `components/SegTabs.tsx` · `DailyBriefingCard.tsx` · `EngineeringStudio.tsx` · `AdminMonitor.tsx`, `AppShell` · `ui.tsx` · `StatusHome` · `MobileStatusHome` · `AttentionList` · `OnboardingCard` · `ArtifactStudio` · `AdminConsole` · `PipelineImprovePage` · `ScheduleCalendarPage` · `ProjectWorkspace` · `Workspace` · `LivePipeline` · `fx/SpotlightCard` · `api/client.ts` 타입과 호출 추가) + 버전 파일. `core/` · `agents/` · `connect/`는 `core/versions.toml` 번호 외 변경 없음. 새 의존성 `motion` 15.
- 자동: 루트 `python -m pytest -q` 367 passed(Linux Python 3.13, 기준선 361 + 새 `tests/test_platform_1160.py` 6개). dashboard `npm ci` · `tsc -b` · `npm run build` 성공, dist 갱신.
- 모의 실행: `run.py --mode api --mock` + Playwright 응답 가로채기(합성 과제 4 · 아이디어방 2 · 브리핑 · 관제 4종 응답, 모의 엔진으로 만든 실제 회로도 svg · 시뮬레이터 html · 실험 xlsx)로 1440px · 390px 확인. 가로 넘침 0, 콘솔 오류 0. 시뮬레이터는 서버와 같은 CSP 샌드박스에서 실행됨. axe WCAG 2.2 AA: 현황 · 과제 · 공학 스튜디오 · 관제 4탭 · 달력 · 내 AI 연결에서 라이브 오피스 캐릭터 겹침 target-size(기존) 1건만. 탭 방향키 순환, 모션 감소 최종 상태 확인. 화면은 프로젝트 파일 `ui-ux/platform_1_16/`.
- 미검증: 실제 서버 데이터(관제 집계 · 브리핑 실데이터량), 실제 Windows 브라우저 · 폰 · 화면 낭독기, 실제 Engine 2.4 실모델 산출물의 다양한 회로도 크기, 운영 배포.
- 다음 행동: 병합 · 배포 후 /health 1.16.0 → 관리자 계정으로 지식·기준 관리 → 시스템 관제 4탭이 실제 값으로 차는지, 현황 홈 「오늘 할 일」에 자연어로 일정 한 줄 등록 → 달력 반영, 회로도가 있는 과제의 스펙 탭에서 시뮬레이터 실행 확인.

## 2026-12-15 KST · Claude Code · 모션 구현 규약과 대표 인터랙션 (Platform 1.15.0)

브랜치 `claude/project-thread-0e5lhk`(PR 51 병합 뒤 main에서 다시 시작), 기준 커밋 `210185e`(main, Platform 1.14.0). Engine 2.6.1 · Connect 0.10.3 그대로. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.15.0, [모션 기준](UI_MOTION.md) 1.15.0, [화면 점검 기록](UI_REVIEW_1_15.md).

- 사용자 요청: 작업 지시서 v2(RD-AX_UI_UX_Motion_Prompt_v2.md)를 최상위 지시서로 애니메이션 · 인터랙션 · 데이터 시각화 · 한글 가독성 개선, 기능 · 비즈니스 로직 유지, 실제 브라우저 검증.
- 변경 범위: dashboard만(`styles/design-tokens.css`, `index.css`, `lib/motion.ts` `usePresence`, `components/motion.tsx` `Disclosure`, `AdaptiveInspector`, `StatusBreakdown`, `StatusHome`, `IdeaRoomPanel`, `LivePipeline`, `AgentTelemetryPanel` · `TeamPulseMatrix` · `LiveOffice` 글꼴 · 낭독 설정). 서버 · API 계약 · 권한 · 구독 라우팅 · 동의 처리 미변경. 새 라이브러리 없음(GSAP 검토 후 미채택).
- 자동: 루트 `python -m pytest -q` 361 passed(Linux Python 3.13, 새 `tests/test_platform_1150.py` 5개; 1.12.0 테스트가 모션 감소 블록을 마지막 것으로 읽어 새 규칙을 기존 블록 안으로 옮김). dashboard `tsc -b` · `npm run build` 성공, dist 갱신. js 1,924,464 → 1,930,838 B.
- 모의 실행: `run.py --mode api --mock` + Playwright 응답 · 웹소켓 가로채기(합성 데이터)로 대표 인터랙션 3가지, 빠른 5회 반복, 3회 재방문(리스너 · 소켓 누적 없음), 실시간 갱신 CLS 0, 일반 · 모션 감소 최종 상태 동일, 1440 · 1024 · 390 · 320 · 200% · 큰 글자 가로 넘침 0, axe 기존 1건만. 화면 · 녹화(30초 mp4)는 프로젝트 파일 `ui-ux/platform_1_15/`.
- 미검증: 실제 팀 데이터량 · Windows 브라우저 · 폰 · 화면 낭독기, DevTools 성능 패널 프레임 기록, 실제 Connect PC로 초안 완성 알림, 운영 배포.
- 다음 행동: 병합 · 배포 후 /health 1.15.0 → 아이디어방에서 의견을 읽는 중 다른 사람이 초안을 완성할 때 「vN 초안 보기」가 뜨는지, 흐름도 실패 단계에서 Esc 초점 복귀를 팀원 한 명과 확인.

## 2026-12-15 KST · Claude Code · 대시보드 전체 UI/UX 개선 (Platform 1.14.0)

브랜치 `claude/project-thread-0e5lhk`, 기준 커밋 `09a0194`(main, PR 50 · Platform 1.13.1). Engine 2.6.1 · Connect 0.10.3 그대로. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.14.0, [모션 기준](UI_MOTION.md) 1.14.0.

- 사용자 요청: 첨부 지시서(RD-AX_UI_UX_Agent_Prompt.md) 기준 전체 UI/UX 개선, 참조 스킬 [jakubkrehel/skills](https://github.com/jakubkrehel/skills) `f8457b0`(better-interface · layout · typography · colors · ui · motion · writing · accessibility, SKILL.md와 참조 문서 열람)을 코드에 적용, 기능 · 비즈니스 로직 유지.
- 변경 범위: dashboard만(`tailwind.config.js`, `rdax-theme.json` 표면 그림자, `styles/design-tokens.css`, `index.css`, 새 `lib/homeSignals.ts` · `components/AttentionList.tsx` · `components/StatusBreakdown.tsx`, `StatusHome` · `IdeaRoomPanel` · `LivePipeline` · `MyAiConnectionPage` · `motion.tsx` · `lib/motion.ts`, `api/client.ts`의 `fmtTime` KST 고정, 컴포넌트 hex → 토큰 이름 일괄 치환). 서버 · API 계약 · 권한 · 구독 라우팅 · 동의 처리 미변경.
- 자동: 루트 `python -m pytest -q` 356 passed(Linux Python 3.13, 새 `tests/test_platform_1140.py` 6개). dashboard `npm ci` · `tsc -b` · `npm run build` 성공, dist 갱신. 번들 js 1,902,602 → 1,924,464 B(gzip 567 → 573 KB), css 147,695 → 149,721 B. 새 라이브러리 없음(Recharts는 이미 포함).
- 모의 실행: `run.py --mode api --mock` + Playwright 응답 가로채기(합성 과제 5 · 아이디어방 2 · 의견 3(+2 실시간) · 초안 v1/v2 · 흐름도 6단계 · Connect PC 1대)로 1440×900 · 1024×768 · 390×844 · 320px, 720px(200% 확대 상당), 큰 글자, 모션 감소 확인. 페이지 가로 넘침 0, 콘솔 오류 0(모의 서버 404 제외). axe WCAG 2.2 AA: 라이브 오피스 캐릭터 단추 겹침(target-size, 기존) 1건만 남음. 키보드: 상태 필터 Enter로 표 5 → 1행 → 다시 Enter 5행, 초점 2px Teal 확인. 새 의견 2개 도착 시 「새 의견 2개 보기」 → #10으로 이동 · 초점(데스크톱 · 모바일 탭). 화면은 프로젝트 파일 `ui-ux/platform_1_14/`(before_* · after_*).
- 미검증: 실제 팀 데이터량 · 실제 Windows Edge/Chrome · 실제 폰, 실제 화면 낭독기, DevTools 성능 기록(갱신 중 재렌더 · 레이아웃 이동)은 하지 않았다. 실제 Connect 작업 실패 시 `failure` 문구(서버 job 필드)는 합성 값으로만 확인. 운영 배포 전.
- 다음 행동: 병합 · 배포 후 /health 1.14.0 → 현황 홈 첫 구역이 실제 승인 · 병목과 맞는지, 아이디어방에서 의견 추가 → 초안 → 수정 요청 → 재열람, 흐름도 실패 단계 선택을 팀원 한 명과 확인.

## Codex · 기준 7193c98 · Platform 1.13.1 / Connect 0.10.3

구독 로그인 성공 또는 개인 PC 사용 선택으로 AX 자동 실행과 전송을 켠다. 이전 등록은 기존 설정을 사용하며 내 AI 연결에서 변경할 수 있다. 직접 질문과 수동 응답 확인은 별도 승인한다. 실제 팀원 PC 검증은 남아 있다.

## 2026-12-15 · Codex · Platform 1.13.0 / Connect 0.10.2

기준 1a0f1fb. 자유의견 시간순 기록, 초안 수정 대화, 개인 AI 대기 처리 및 등록별 동의, 사용자 표기, 서울 시계와 공통 테마. GitHub Actions에서 Chrome 390px·1440px 의견 목록과 수정 요청 기초 동작을 모의 검증했다. 실제 팀원 계정과 Windows 구독 응답은 확인이 필요하다.
Linear 공개 페이지(1440px)에서 관찰한 짙은 표면 #08090a, 선 #23252a 및 흰색 8%, 안쪽 상단 4% 반사, 4·6·8·12px 반경과 제목 자간을 dashboard/rdax-theme.json에 반영했다. 대시보드 본문은 한국어 가독성을 위해 Pretendard를 사용한다.

## 2026-12-14 KST · Claude Code · AX 코어 엔진과 내 AI 동작 표시 (Platform 1.12.0 / Engine 2.6.1)

브랜치 `claude/project-thread-v4a5yw`, 기준 커밋 `fc9e266`(main, PR 46), 이후 main `f5f222e`(PR 48, Engine 2.6.0)을 합쳐 Engine 번호를 2.6.1로 다시 매겼다. Connect 0.10.1 그대로. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.12.0, [Engine 이력](CHANGELOG_ENGINE.md) 2.6.1, [모션 기준](UI_MOTION.md) 1.12.0.

- 사용자 요청: AI가 동작 중임을, 특히 「우리 코어 엔진」과 「사용자 LLM」을 명시적이고 직관적으로 구분하는 표현. 내용 품질은 유지.
- 변경 범위: `core/connect_jobs.py`(`personal_ai` 단계 알림, 본문 제외), `core/connect_devices.py`(알림 연결), `core/worker_hub.py`(`current_project`), `core/api_server.py`(`owner` 이벤트는 본인에게만), `core/engine.py` · `core/idea_room.py`(현재 과제 표시), 대시보드 새 `lib/aiActivity.ts` · `components/AiSignals.tsx`, `AiWorking` · `IdeaRoomPanel` · `AppShell` · `MobileAppShell` · `StatusHome` · `MobileStatusHome` · `App.tsx` · `index.css`.
- 자동: 루트 `python -m pytest -q` 342 passed, PR 48을 합친 뒤 345 passed(Linux Python 3.13; 새 `tests/test_platform_1120.py` 4개: 단계 순서 approval → running → done, 거절 시 failed, 프롬프트 · 답변 비노출, 소스 연결). dashboard `tsc -b` · `npm run build` 성공, dist 갱신.
- 모의 실행: `run.py --mode api --mock` + Playwright로 과제 목록 · 아이디어방 응답과 실시간 이벤트(엔진 실행 · 내 AI 승인 대기 · 실행 중)를 끼워 1440px · iPhone 13 확인. 사이드바 「지금 일하는 AI」 두 줄, 진행 카드의 주체 줄 · 호박색 승인 대기, 모바일 헤더 표시. 콘솔 오류 0(Connect 403 제외), 모바일 가로 넘침 0. 화면은 프로젝트 파일 `ui-ux/platform_1_12/`.
- 미검증: 실제 Connect PC 작업에서 단계 알림 시점(승인 창 → 실행 → 완료), 여러 탭 · 여러 PC, 실제 Windows 브라우저의 SVG 애니메이션 체감, 운영 배포.
- 다음 행동: 배포 후 /health 1.12.0 · 2.6.1 → 아이디어방에서 의견 올리기 → 사이드바와 카드가 「PC 승인 대기」(호박색) → 승인 후 「작성 중」(보라) → 완료로 바뀌는지 확인.

## 2026-12-14 KST · Antigravity · AX Engine 2.6.0 (관리자 계정·접속 관제 · 로컬 DB/멀티모달 모니터링 · 공용 API 토큰·비용 관제 · 저활용 자동 진단)

브랜치 `feat/engine-2.6-admin-monitor-analytics`, 기준 커밋 `fc9e266`(main, Platform 1.11.0 / Engine 2.5.1 / Connect 0.10.1). Platform `1.11.0` · Connect `0.10.1`은 그대로 유지하고 코어 엔진만 `2.5.1` → **`2.6.0`**으로 올렸다. 내용은 [Engine 이력](CHANGELOG_ENGINE.md) 2.6.0 및 [관리자 관제 가이드](ADMIN_ACCESS_AND_MONITORING.md).

- 변경 범위: `core/system_monitor.py`(SQLite `user_access_sessions` 기반 PC·모바일 기기별 접속 세션 영구 추적 및 실시간 온라인 집계, 로컬 DB·Qdrant·멀티모달 자산·벤치마크 통합 관제, `billed_to='team'` 공용 API 토큰·비용·일일 한도 소진율 및 개인 구독 분담률 정밀 집계, 저활용 영역 자동 진단 및 패치 권고), `core/engine.py`·`core/api_server.py`(인증 요청 자동 접속 기록 + `GET /api/admin/monitor/users`, `POST /api/admin/users/{email}/designate-admin`, `GET /api/admin/monitor/overview`, `GET /api/admin/monitor/api-usage`, `GET /api/admin/monitor/underutilized`), `docs/ADMIN_ACCESS_AND_MONITORING.md`.
- 자동: `tests/test_engine_v26.py` + `tests/test_engine_v25.py` + `tests/test_engine_v24.py` + `tests/test_engine_v23.py` + `tests/test_engine_v22.py` + `tests/test_platform_1110.py` 통과(Windows 11, Python 3.12), `git diff --check` 통과. 대시보드·Connect 파일 미변경, 외부 pip 패키지 추가 없음.
- 미검증: 대시보드 관리자 콘솔 프론트엔드 화면에 새 관제 엔드포인트 4종(`/api/admin/monitor/*`) 차트·카드 위젯 연결(Platform 영역).

## 2026-12-14 KST · Claude Code · 아이디어방 자유의견 · 내 AI 제안서 · AI 진행 표시 · 과제 이름 · 달력 끌기 (Platform 1.11.0 / Engine 2.5.1)

브랜치 `claude/project-thread-v4a5yw`, 기준 커밋 `5c7bbf3`(main, PR 43), 이후 main `7c94d50`(PR 45 Engine 2.5.0 · Connect 0.10.1)을 합쳤다. Connect 0.10.1 그대로. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.11.0, [Engine 이력](CHANGELOG_ENGINE.md) 2.5.1.

- 사용자 요청 9건: ① 캐릭터 꾸미기 창 뒤 캐릭터 겹침 ② 「일정 및 달력」 ③ 주간 · 연간 끌기 ④ 회색 설명 줄이기 ⑤ Grade → 등급 ⑥ 코드 대신 한글 과제 이름 ⑦⑨ 아이디어방을 개인 AI 제안서 · 멀티모달 자유의견으로 ⑧ AI 진행 표시.
- 변경 범위: 새 `core/idea_room.py`(표 `idea_notes` · `idea_drafts`, 업로드 검사 · 글자 추출, 개인 AI 정리 · 제안서, `memory/idea_room.md`), 새 `core/project_names.py`, `core/api_server.py`(이름 정하기 통일, 이름 고치기 API, 아이디어방 설치), `core/project_memory.py`(idea_room.md 주입), `core/engine.py`(개요서 진행 단계), `agents/researcher/*`(등급 표기), 대시보드 `IdeaRoomPanel` · `AiWorking` · `ProjectWorkspace` · `ExternalWorkBar` · 달력 · 연간 간트 · `useMonthSpanDrag` · `CharacterCustomizer` · 설명 글.
- 개인 AI만: 의견 정리 · 제안서는 `engine.llm.connect_run`(본인이 지정한 Connect PC)만 부른다. PC가 없으면 저장만 하고 AI를 부르지 않는다(테스트로 확인). 남의 의견은 내 AI로 다시 정리할 수 없다.
- 자동: 루트 `python -m pytest -q` 338 passed(Linux Python 3.13; 새 `tests/test_platform_1110.py` 8개). dashboard `npm ci` · `tsc -b` · `npm run build` 성공, dist 갱신.
- 모의 실행: `run.py --mode api --mock` + 합성 아이디어방(의견 3 · 그림 1 · CSV 1 · 제안서 v1)으로 Chromium 1440px · iPhone 13 확인. 아이디어방 화면, 정리 중 표시, 주간 끌기(12/15~12/18 4일), 연간 끌기 → 기간 요약, 캐릭터 꾸미기 창이 사무실 위에 뜨는 것. 모바일 가로 넘침 0(390), 콘솔 오류는 로컬 모의 계정의 Connect 403뿐. 화면은 프로젝트 파일 `ui-ux/platform_1_11/`.
- 미검증: 실제 Connect PC로 의견 정리 · 제안서 작성(PC 승인 창 포함), 실제 PDF · PPT 자료의 정리 품질, 정식 발의 뒤 에이전트가 idea_room.md를 반영하는지 실모델 확인, 운영 배포. 그림은 현재 PC AI에 넘기지 못한다(Connect가 글만 주고받음) → 다음 Connect 버전에서 그림 파일 전달(`codex -i`, Claude 파일 읽기)이 필요하다.
- 다음 행동: 배포 후 /health 1.11.0 · 2.5.1 → 아이디어방에서 의견 + PDF 올리기 → PC 승인 → 정리 확인 → 「내 AI로 초안 쓰기」 → 정식 발의.

## 2026-12-14 KST · Antigravity · AX Engine 2.5.0 (재귀 개선 폐루프 · 벤치마크 자동 채점 · 실시간 의도 반영 & 개인 일정 비서)

브랜치 `feat/engine-2.5-recursive-secretary`, 기준 커밋 `4d77b2d`(main, Platform 1.10.0 / Connect 0.10.1). Platform `1.10.0` · Connect `0.10.1`은 그대로 유지하고 코어 엔진만 `2.4.0` → **`2.5.0`**으로 올렸다. 내용은 [Engine 이력](CHANGELOG_ENGINE.md) 2.5.0.

- 변경 범위: `core/daily_assistant.py`(한국어 자연어 날짜·할 일·미팅 의도 실시간 추출 + 개인별 '오늘 할 일 / 일정 비서' 우선순위 브리핑), `core/benchmark_harness.py`(`ENGINE_BENCHMARK.md` 3단계 100점 자동 채점기 + 반복 근거 규칙 자동 승격 & RETRIEVAL 제안 자동 반영 재귀 개선 폐루프), `core/engine.py`·`adapters/slack_app.py`(Slack/Web 자연어 의도 실시간 DB 반영 연동), `core/api_server.py`(`GET /api/me/daily-briefing`, `POST /api/me/intent/capture`, `POST /api/admin/benchmark/run`, `GET /api/admin/benchmark/history`, `POST /api/admin/recursive-improve`).
- 자동: `tests/test_engine_v25.py` + `tests/test_engine_v24.py` + `tests/test_engine_v23.py` + `tests/test_engine_v22.py` + `tests/test_platform_1100.py` 통과(Windows 11, Python 3.12), `git diff --check` 통과. 대시보드·Connect 파일 미변경, 외부 pip 패키지 추가 없음.
- 미검증: 실 LLM API 모드에서의 `POST /api/admin/benchmark/run` 정량 점수 실측 및 대시보드 UI 위젯에서 `/api/me/daily-briefing` 카드 표시 연결.

## 2026-12-14 KST · Codex · Connect 0.10.1 자동 설치와 Windows 화면

운영 기준 `5c7bbf3`와 PR 43의 GPT·Claude 로그인 및 자동 응답 확인 흐름을 보존하며 PR 37의 변경을 옮겼다. 새 버전 자동 설치, 아이콘, 상태 표시, 파일 검증, 시작 실패 시 복원을 Connect에 적용했다. 공유 버전 파일의 Connect 값만 올렸다. 운영 0.10.0에 한 번 설치할 수 있도록 같은 수정을 0.10.0으로 빌드한 적용판도 제공한다. [Connect 사용법](CONNECT.md)

수동 AI 요청 확인과 이전 관리자 상태 공유 조작을 제거했다. 등록 해제는 기기별 연결 정보와 응답 기록을 정리한다. GPT 응답 확인에 Codex 로그인과 동일한 홈 설정을 사용하고 기본 모델 및 추론으로 진단한다. 엔진·모델 허용 목록은 수정하지 않았다. 실제 사용자 실패 당시의 코드나 로그는 확보하지 못했다.

## 2026-12-14 KST · Claude Code · 내 PC 먼저 → GPT · Claude 같은 방식 연결 · 업데이트 확인 결과 표시 (Platform 1.10.0 / Connect 0.10.0)

브랜치 `claude/connect-flow-pc-first`, 기준 커밋 `d60e0d2`(main, PR 42 · Platform 1.9.1 / Connect 0.9.1). Engine 2.4.0 그대로. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.10.0, [Connect 이력](CHANGELOG_CONNECT.md) 0.10.0, [ADR 016](adr/016-pc-first-subscription-connect.md).

- 사용자 요청 5건: ① 업데이트 확인 무반응 ② 내 PC 연결 → 구독 연결 흐름 ③ GPT도 PC 연결 전 잠금 · Claude와 같은 방식 ④ GPT 계정 · 요금제 표시(응답 확인 실패 보고) ⑤ 응답 확인 자동화.
- 변경 범위: `connect/windows/Connect.cs`(SelfUpdate 창 · 알림 표시와 결과 유지, `CodexServer` app-server JSON-RPC 클라이언트, GPT 기기 코드 로그인, `account/read` 계정 · 요금제, 자동 응답 확인, npm Codex 경로), `core/connect_jobs.py`(usercode · wait 단계, 공급자별 로그인 주소 검사, 로그인 성공 → 자동 응답 확인 · 사용 PC 지정, route 잠금 중복 수정), `core/connect_devices.py`(ping `auto`), `core/ai_prefs.py`(planType 밑줄 → 하이픈), `dashboard/src/pages/MyAiConnectionPage.tsx`(①② 단계, `ProviderCard` · `LoginSteps` 통합, 서버 GPT 로그인은 고급 설정으로).
- 자동: 루트 `python -m pytest -q` 324 passed(Linux Python 3.13; 기준선 317 + 새 `tests/test_platform_1100.py` 7개, 동작이 바뀐 기존 검사 2개 갱신). Mono `mcs -langversion:5`로 Connect.cs 컴파일 성공(경고 0), C# 5 소스 검사 통과. Roslyn csc는 nuget.org 접속이 막혀 실행하지 못했다. `CodexServer`는 Mono에서 실제 Codex 0.177.4(로그아웃 상태 `account/read` → account null)와 가짜 app-server(로그인 · 요금제 · 기기 코드 · 완료 알림)로 확인. dashboard `tsc -b` · `npm run build` 성공, dist 갱신. `git diff --check` 통과.
- 미검증: Windows 기본 csc 컴파일과 트레이 업데이트, Windows에서 `codex app-server` 기기 코드 발급 · 로그인 완료 · 로그인 상태 `account/read` 응답(이 환경은 auth.openai.com · chatgpt.com 접속 불가), 실제 자동 응답 확인, 화면 모의 캡처, 운영 배포. 1.9.x의 서버 GPT 「응답 확인」 실패 원인은 서버 로그가 없어 확인하지 못했다.
- 다음 행동: 병합 · 배포 → PC 트레이 「업데이트 확인」으로 0.10.0(창 · 알림에 결과 표시 확인) → 구독 연결 탭 ① 연결됨 확인 → 「GPT 연결」 → 코드 입력 → 계정 · 요금제와 응답 확인 자동 완료 확인 → 「Claude 연결」 같은 확인.

## 2026-12-14 KST · Antigravity · AX Engine 2.4.0 (벡터 회로도 · 대화형 웹 시뮬레이터 · 실측 입력형 실험 셋팅)

브랜치 `feat/engine-2.4-graphical-sim-lab`, 기준 커밋 `bbe3e4a`(main, PR 40 병합). Platform `1.9.0` · Connect `0.9.0`은 그대로 유지하고 코어 엔진만 `2.3.0` → **`2.4.0`**으로 올렸다. 내용은 [Engine 이력](CHANGELOG_ENGINE.md) 2.4.0.

- 변경 범위: `core/schemas.py`(`SchematicSpecLLM`·`SimulationSpecLLM`·`LabSetupSpecLLM` 추가), `core/engineering_studio.py`(벡터 회로도·블록도 `.svg` + PyMuPDF `.png`, 물리 기반 4분할 비교 그래프 `.png` + 오프라인 HTML5 웹 시뮬레이터 `.html`, 실시간 수식·조건부 서식 실험 셋팅 워크북 `.xlsx`), `agents/prompts.py`·`agents/registry.py`·`core/engine.py`·`core/llm_clients.py`(회로도→공학 온톨로지 `REPLACES`/`REQUIRES`/`DRIVES` 자동 동기화, PPT `<available_visual_assets>` 연동, `EngineResult.files` 자동 첨부), `core/api_server.py`(`.html`·`.svg` 정적 서빙 및 `Content-Security-Policy: sandbox allow-scripts` 격리).
- 자동: `tests/test_engine_v24.py` + `tests/test_engine_v23.py` + `tests/test_engine_v22.py` + `tests/test_platform_190.py` + `tests/test_platform_180.py` 통과(Windows 11, Python 3.12), `git diff --check` 통과. 대시보드·Connect 파일 미변경, 외부 pip 패키지 추가 없음.
- 미검증: 실 LLM API 호출로 다양한 특수 토폴로지(펠티어 H-Bridge, 초음파 피에조 매칭 등)의 도면·시뮬레이터 체감 품질 점검 및 운영 배포 후 `/health`의 `engine_version = "2.4.0"` 확인.

## 2026-12-14 KST · Claude Code · Connect 업데이트 실패 수정 · Claude 코드 붙여넣기 로그인 (Platform 1.9.1 / Connect 0.9.1)

브랜치 `claude/project-thread-k55334`, 기준 커밋 `5c4cef1`(main, PR 41 · Engine 2.4.0). 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.9.1, [Connect 이력](CHANGELOG_CONNECT.md) 0.9.1, [ADR 015](adr/015-claude-subscription-connect.md) 1.9.1 절.

- 사용자 보고: PC에서 트레이 「업데이트 확인」 후 업데이트 실패. 원인: 0.8.0부터 Connect.cs의 `catch` 안 `await`(C# 6 문법)를 Windows 기본 csc(C# 5)가 거부(CS1985)한다. Mono `mcs -langversion:5`는 이를 검사하지 않아 1.8.0 · 1.9.0 검증에서 놓쳤다. NuGet Microsoft.Net.Compilers 3.11.0의 Roslyn `csc /langversion:5`(Mono 실행)로 수정 전 5곳 오류 재현 → 수정 후 0. 사용자 PC 로그는 이 환경에서 볼 수 없어 추정이 아닌 재현 기준이다(0.7.0 이하 PC라면 「업데이트 확인」은 원래 버전 확인만 한다).
- 자동: 루트 `python -m pytest -q` 317 passed(Linux Python 3.13), 새 `tests/test_platform_191.py` 3개(소스 C# 5 검사, 코드 붙여넣기 흐름 · 코드 비노출 · 한 번만 전달, 로그인 취소). main `5c4cef1`의 CI verify가 PR 41(Engine 2.4) 이후 빨간색이었다: 테스트 2개가 새 산출물(회로도 업로드 · 실험 셋팅 xlsx)을 몰라 실패 → `tests/test_v061.py` 가짜 Slack 클라이언트에 `files_upload_v2` 추가, `tests/test_v03.py`는 WBS 파일을 이름으로 고르게 고쳤다(검사 내용은 그대로). dashboard `tsc -b` · `npm run build` 성공, dist 갱신. 모의 화면(Claude 코드 입력 단계) 1440px · iPhone 13, 콘솔 오류 0, 가로 넘침 0. 화면은 프로젝트 파일 `ui-ux/platform_1_9_1/`. 이 환경의 Claude Code 2.1.346으로 `BROWSER=true claude auth login --claudeai`가 claude.ai 주소를 출력하고 표준 입력의 코드를 기다리는 것 확인(로그인 완료는 안 함).
- 미검증: 실제 Windows csc 컴파일과 트레이 업데이트, Windows Claude Code의 같은 출력 · 입력 동작(BROWSER 무시 시 PC 브라우저가 함께 열릴 수 있음), 실제 코드 입력 후 로그인 완료, 운영 배포.
- 다음 행동: 병합 · 배포 후 사용자 PC는 설치 파일로 한 번 재설치(트레이에서 종료 → 내 PC 탭 설치 파일 → Install.cmd) → 「Claude 연결」 → 코드 붙여넣기 → 연결 완료 확인. 이후 업데이트는 트레이로.

## 2026-12-14 KST · Claude Code · Claude 한 번 클릭 연결 · GPT/Claude 두 카드 · 모델과 노력 정도 · 달력 담당자와 작성자 (Platform 1.9.0 / Connect 0.9.0)

브랜치 `claude/project-thread-k55334`, 기준 커밋 `0d575b9`(main, PR 38), 이후 main `bc2b998`(PR 39, Engine 2.3.0)을 합쳤다. Engine 번호는 PR 39 그대로. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.9.0, [Connect 이력](CHANGELOG_CONNECT.md) 0.9.0, [ADR 015](adr/015-claude-subscription-connect.md). T3 Code(`8d445f54`)의 Claude 인증 흐름과 Anthropic Claude Code 약관 문서를 다시 읽고, 서버 로그인 없이 PC의 공식 CLI로 연결하는 방식으로 정했다.

- DB: 새 표 `ai_model_prefs`, `connect_accounts`, `project_owners`(CREATE IF NOT EXISTS, 사용자 삭제 트리거), `milestones_and_meetings`에 열 6개 추가(ALTER, 기본 빈 값). 이전 행의 작성자 · 담당자는 비워 두고 「기록 없음」으로 표시한다. 되돌릴 때 새 열 · 표는 무시돼도 이전 코드가 그대로 읽는다.
- 자동: 루트 `python -m pytest -q` 307 passed, PR 39를 합친 뒤 311 passed(경고 2, Linux Python 3.13, 새 `tests/test_platform_190.py` 6개). dashboard `tsc -b` · `npm run build` 성공(큰 번들 경고), dist 갱신. Connect.cs를 Mono `mcs -langversion:5`로 컴파일 성공(Windows csc · 실행은 아님).
- 모의 실행: `run.py --mode api --mock`에 합성 응답(Connect 0.9 기기 1대, Claude 계정 · 요금제, GPT 서버 로그인, 달력 일정 4 · 팀원 3)을 Playwright로 끼워 1440px(배율 2) · iPhone 13 확인. 연결 완료 · 미연결 · PC 로그인 대기 · PC 없음 네 상태, 내 PC 탭, 달력 칸 담당자 이름, 상세 창 담당자 고르기 · 메모 작성자 · 등록/수정 기록. 콘솔 오류 0, 모바일 가로 넘침 0(390). 화면은 프로젝트 파일 `ui-ux/platform_1_9/`.
- 미검증: 실제 Windows에서 Connect 0.8 → 0.9 트레이 업데이트, 로그인 콘솔(`claude auth login --claudeai`)과 브라우저 완료 후 상태 보고, 실제 로그인 계정의 `auth status --json` 이메일 · 요금제 필드 이름, Claude Code 인쇄 모드의 `--effort` · 모델 별칭 동작과 사용량, Codex `-m` · `model_reasoning_effort` 실계정 동작, 실제 폰, 운영 배포. `sloplint --render`는 이 환경에 없다.
- 결정: 서버 Claude 로그인은 약관상 만들지 않는다. Claude 카드의 「연결 해제」는 PC 사용 지정만 끄고 PC 로그인은 남긴다. 서버 GPT와 PC Claude가 함께 연결되면 AX 작업은 PC로 간다(PC에 GPT도 로그인돼 있으면 GPT 먼저). 달력 칸 이름은 일정 담당자, 없으면 과제 담당자다.
- 다음 행동: 병합 · 자동 배포 후 /health 1.9.0 → 사용자 PC Connect 트레이 「업데이트 확인」으로 0.9.0 → 대시보드 「Claude 연결」 한 번 → 계정 · 요금제가 보이는지와 「응답 확인」 → GPT 카드에서 모델 · 노력 정도 바꾼 뒤 응답 확인. 계정 필드가 비면 PC에서 `claude auth status --json` 출력 키 이름을 알려 주면 맞춘다.

## 2026-12-14 KST · Antigravity · AX Engine 2.3.0 (Slack 통합 기억 · 공학 온톨로지 · 팀원 개인 구독 컨텍스트 증류)

브랜치 `feat/engine-2.3-memory-ontology`, 기준 커밋 `0d575b9`(main, PR 38 병합). Platform `1.8.1` · Connect `0.8.0`은 그대로 유지하고 코어 엔진만 `2.2.0` → **`2.3.0`**으로 올렸다. 내용은 [Engine 이력](CHANGELOG_ENGINE.md) 2.3.0.

- 변경 범위: `core/engineering_graph.py`(SQLite 공학 엔티티·관계 그래프 및 2-hop 연쇄 영향 탐색 `impact_subgraph` + `ontology.md`), `core/project_memory.py`(Slack 원본 `slack_raw.md` + 팀원 개인 구독 기반 축약 `context_digest.md` + 멀티모달 요약 `multimodal_digest.md`, `CONTEXT_MODE=auto|raw|digest`), `core/router.py`·`agents/registry.py`·`core/reviewer.py`·`core/engine.py`(전 단계 `<project_memory>`·`<engineering_ontology>` 주입), `adapters/slack_app.py`·`adapters/slack_bridge.py`·`adapters/slack_spark.py`(전 채널 대화 수집, 메인 채널 첨부 및 이미지 멀티모달 요약, `team_summary()` 팀원 개인 구독 우선 소비).
- 자동: `tests/test_engine_v23.py` 4개 + `tests/test_engine_v22.py` 4개 통과(Windows 11, Python 3.12), `git diff --check` 통과. 대시보드·Connect 파일 미변경.
- 미검증: 실 Slack 워크스페이스에서 Connect PC 개인 구독으로 장문 스레드 증류 실측 및 운영 서버 배포 후 `/health`의 `engine_version = "2.3.0"` 확인.

## 2026-12-14 KST · Claude Code · 내 AI 구독 연결 · 로고 · 라이브 오피스 · 달력 여러 달 끌기 (Platform 1.8.1)

브랜치 `claude/project-thread-k55334`, 기준 커밋 `edeb9c8`(main, PR 35). 대시보드만 바꿨다. Connect 0.8.0 유지, Engine은 main의 2.2.0(PR 36)을 합쳤다, 서버 API · DB 변경 없음. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.8.1.

- 자동: 루트 `python -m pytest -q` 297 passed(경고 2, Linux Python 3.13). dashboard `tsc -b`·`npm run build` 성공(큰 번들 경고), dist 갱신.
- 모의 실행: `run.py --mode api --mock`에 합성 실행 이벤트 8개 · Connect 기기 1대 · GPT 응답 확인 1건을 끼워 Chromium 1440px(배율 2)·iPhone 13 확인. 오피스 3초 측정 60fps, 말풍선 겹침 없음. 달력 12/14에서 끌어 오른쪽 아래에 머물자 12월 → 2월로 넘어가 12/14~2/15(64일) 요약표가 열림. 모바일 가로 넘침 0(390), 콘솔 오류 0(로컬 모의 계정 Connect 403 제외).
- 미검증: 실제 Windows Edge·Chrome에서 오피스 체감 속도와 컨테이너 단위(cqw) 렌더링, 실제 트랙패드 끌기, 실제 폰, 실구독 연결 흐름, 운영 배포. `sloplint --render`는 이 환경에 없다.
- 결정: 로고는 사용자가 준 이미지를 모양 · 색 변경 없이 벡터로 옮겨 연결 대상 표시에만 쓴다. Claude 작업의 PC 직접 실행(Connect 쪽 변경)은 이번 범위에서 뺐다. Claude 연결 상태 배지는 응답 확인 성공 전까지 「응답 확인 필요」로 둔다.
- 다음 행동: 병합 · 자동 배포 후 /health 1.8.1 확인 → 내 AI 연결 맨 위 카드에서 GPT 서버 로그인 또는 PC 응답 확인, Claude 응답 확인을 한 번씩 실행.

## 2026-12-14 KST · Antigravity · AX Engine 2.2.0 (Stage 2 멀티모달 LLM-RAG 및 시각 도면 PPT)

브랜치 `feat/engine-2.2-stage2-multimodal-rag-ppt`, 기준 커밋 `edeb9c8`(main, PR 35 병합). Platform `1.8.0` · Connect `0.8.0`은 그대로 유지하고 코어 엔진만 `2.1.0` → **`2.2.0`**으로 올렸다. 내용은 [Engine 이력](CHANGELOG_ENGINE.md) 2.2.0.

- 변경 범위: `mcp_servers/rag_server.py`(Markdown 표 보존 + 180자 오버랩 청킹, PDF 내장 도면·그래프 이미지 자동 추출 `figures/`, 경량 LLM 질의 확장 `RAG_LLM_ASSIST` + 벡터/어휘 하이브리드 재정렬), `core/schemas.py`·`mcp_servers/ppt_render.py`·`mcp_servers/ppt_builder_server.py`(`visual_figure` 레이아웃, 작업 공간 검증 비율 유지 이미지 삽입), `agents/registry.py`·`agents/prompts.py`(`_KNOWLEDGE_CHARS=1800`, 긴 PDF 다중 구간 발췌, `<available_visual_assets>` 주입), `core/engine.py`·`core/api_server.py`(`POST /api/projects/{id}/ppt/revise`의 `slide_no`·`attachments` 지원).
- 자동: 새 테스트 `tests/test_engine_v22.py` 4개 포함 `python -m pytest -q` 통과 (Windows 11, Python 3.12), `git diff --check` 통과. 대시보드·Connect 파일 미변경.
- 미검증: 실 LLM API 키 기반 `ENGINE_BENCHMARK.md` 정량 점수 측정, 운영 서버 배포 후 `/health`의 `engine_version = "2.2.0"` 확인.

## 2026-12-14 KST · Claude Code · 버전 점검 · Connect 자동 업데이트 · 응답 확인 (Platform 1.8.0 / Connect 0.8.0)

브랜치 `claude/project-thread-k55334`, 기준 커밋 `3901f37`(main = production). 사용자가 이 작업을 최신 기준으로 하고 당분간 Codex 작업을 멈춘다고 해서 Connect와 내 AI 연결 화면(Codex 영역)을 고쳤다. Engine 2.1.0 유지. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.8.0, [Connect 이력](CHANGELOG_CONNECT.md) 0.8.0, [ADR 014](adr/014-connect-self-update-and-check.md).

- 운영 대조(2026-12-14 14:05 KST, 사용자 PC 내장 브라우저·읽기 전용): `mcp.ziaco.dev/health` build `3901f37` = main·production, Platform 1.7.1, Engine 2.1.0, Slack 연결, MCP 8001~8008 정상. 서버가 안내하는 Connect는 0.6.0인데 사용자 PC(desktop-hh)의 `%LOCALAPPDATA%\RD-AX Connect\RD-AX Connect.exe`는 0.7.0(열린 PR 34 시험판, Gemini 제외판)이다. 0.7.0이 서버 0.6.0보다 높아 개인 구독 작업이 "최신 Connect" 검사에서 막힐 수 있었다. 0.7.0 이하에는 자동 업데이트가 없어 0.8.0 배포 후 한 번은 설치 파일로 직접 업데이트해야 한다. rd-ax.ziaco.dev는 Access 로그인 화면이라 대시보드·등록 PC 목록은 보지 않았다.
- 열린 PR: 32(Codex, 1.7.1 모델·Effort, 충돌 상태), 34(Codex 초안, 1.7.2·Engine 2.1.1·Connect 0.7.0, Qdrant 재색인 선행 필요), 13(오래된 v0.85). 이 작업과 Connect.cs·MyAiConnectionPage·versions.toml이 겹친다. 나중에 병합하는 쪽이 번호를 1.8.x / 0.8.x 위로 다시 매긴다. PR 34의 Connect `Split` 호환 수정만 옮겼다.
- 자동: 루트 `python -m pytest -q` 297 passed(경고 2, Linux Python 3.13, 새 `tests/test_platform_180.py` 6개 포함, `tests/test_v092.py` MCP 안내 목록에 claude_code 추가). Connect.cs를 Mono `mcs -langversion:5`로 컴파일 성공(Windows csc·실행은 아님). dashboard `npm ci`·`tsc -b`·`npm run build` 성공(큰 번들 경고), dist 갱신.
- 모의 실행: `run.py --mode api --mock` + 합성 응답(Connect 기기 2대·응답 확인 1건, 달력 이벤트 6·과제 3)을 Playwright로 끼워 1440px·iPhone 13 확인. 달력 드래그 → 기간 요약, 한 번 클릭 → 기존 등록 창 유지, 고급 설정 MCP 3단계(Claude Code 연결 생성)와 키 탭, 콘솔 오류 0, 모바일 가로 넘침 0(390).
- 미검증: 실제 Windows에서 트레이 업데이트(컴파일·교체·재시작·되돌리기), 백신·AppLocker 반응, Claude Code `-p` 인쇄 모드의 Windows 동작과 haiku 사용 가능 여부, 실구독 GPT·Claude 응답 확인, 운영 배포. `sloplint --render`는 이 환경에 없다.
- 다음 행동: 병합·자동 배포 후 /health가 1.8.0인지 확인 → 사용자 PC Connect를 0.8.0 설치 파일로 한 번 업데이트 → 트레이 「업데이트 확인」이 "최신 버전" 응답하는지, 대시보드 「AI 응답 확인」 GPT·Claude 각각 실행. Codex는 PR 32·34를 이 위로 다시 올릴 때 번호와 ADR 013/014를 맞춘다.



브랜치 `claude/project-thread-258qkk`, 기준 커밋 `e0cfedb`(main, PR 30 병합). 사용자가 PR 30 때 "Codex 1.3.0 병합 이후 후속 PR"로 승인한 R10이다. 바꾼 파일은 `dashboard/src/components/CostPanel.tsx` 하나(관리자 콘솔 안, Codex 영역)와 버전·이력 문서뿐이다. 처음 1.6.1 → 1.6.2로 제안했다가 main `bac4ccc`(PR 33, Platform 1.7.0)를 합치며 1.7.1로 다시 매겼다.

- 자동: `tsc -b`, `npm run build` 성공·dist 갱신, 루트 `python -m pytest -q` 276 passed(경고 2, Linux Python 3.13), PR 33을 합친 뒤 291 passed, `git diff --check` 통과(생성 번들의 공백 줄 제외). 팔레트는 dataviz 검증 스크립트로 `--mode dark --surface #141417 --pairs all` 통과.
- 모의 실행: 합성 비용 응답(14일, 제공사 3개)을 끼워 1440px 캡처, 툴팁 확인, 콘솔 오류 0.
- 미검증: 실제 비용 기록이 쌓인 운영 화면.

## 2026-12-14 KST · Claude Code · 라이브 오피스 · 모바일 현장 기능 · 연간 간트 (Platform 1.7.0)

브랜치 `claude/project-thread-9096ba`, 기준 커밋 `e0cfedb`(main, PR 30). 사용자 명세 「Platform 1.7.2」를 구현했다. 명세 기준인 Platform 1.7.1·Connect 0.7.0은 main에 없어 1.6.1 → 1.7.0으로 매겼다(Engine 2.1.0·Connect 0.6.0 유지). 열린 PR 31(비용 차트, 1.6.2 제안)과 같은 파일은 고치지 않았다. 먼저 병합되는 쪽 기준으로 번호를 다시 맞춘다. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.7.0, 결정은 [ADR 012](adr/012-mobile-connect-and-ui-prefs.md).

- 자동: 루트 `python -m pytest -q` 291 passed(경고 2, Linux Python 3.13, 새 `tests/test_platform_170.py` 15개 포함). 세션 만료 문구가 바뀌어 `tests/test_v091.py`의 문구 확인 1줄을 새 문구로 고쳤다. dashboard `npm ci`·`npm run build` 성공(큰 번들 경고), `tsc -b` 통과, dist 갱신.
- 모의 실행: `run.py --mode api --mock`에 합성 과제 5·마일스톤 8·병목 2·실행 이벤트 10을 넣고 Chromium 1440px와 iPhone 13 에뮬레이션으로 라이브 오피스, 캐릭터 꾸미기 저장, 연간 간트(분기 이동 포함), 판단함, 퀵 시트, 빠른 입력을 확인했다. 콘솔 오류 0(로컬 모의 계정의 Connect 403 제외), 모바일 가로 넘침 0(scrollWidth 390 = 화면 폭). 겹친 구역 이름·말풍선과 시각 표기는 화면을 보고 고쳤다.
- 손댄 Codex 영역: `MyAiConnectionPage.tsx`의 Connect 패널에 모바일 잠금과 오류 시 목록 유지만 추가했다. PC 화면 흐름, Connect 서버 API, 관리자 콘솔, CostPanel은 그대로다.
- 미검증: 실제 폰(iOS Safari 뒤로가기 몸짓, 카메라 캡처, 음성 인식 권한, 진동), PWA 백그라운드 복귀, 실제 Cloudflare Access 만료, 실사용 이벤트량에서의 오피스 성능, 실제 Windows 화면. `sloplint --render`는 이 환경에 없어 실행하지 못했다.
- 범위 밖으로 남긴 것: 명세 2.4·3.1의 GPT·Claude 모델·Effort 개인 설정과 그 컨트롤(1.7.1 기능이 main에 없음), 사진의 지식창고 자동 등록(유료 비전 호출), 음성 메모의 AI 구조화(규칙 기반으로 대체).
- 다음 행동: 폰 실사용 확인, Codex가 모델·Effort 설정 API를 올리면 퀵 시트에 연결, 음성 인식 외부 처리 허용 여부 결정.

## 2026-12-14 KST · Claude Code · 대시보드 가독성 (Platform 1.6.1)

브랜치 `claude/project-thread-258qkk`, 기준 커밋 `b980c96`(main, PR 28), 이후 main `6bd2e4b`(PR 29)를 합침. PR 27은 Codex가 PR 28에 선별 반영해 같은 브랜치를 최신 main에서 다시 시작했다. 처음 1.5.0 → 1.5.1로 올렸다가 PR 29(Platform 1.6.0, Engine 2.1.0, Connect 0.6.0)를 합치며 Platform 1.6.1로 다시 매겼다. Engine·Connect 번호는 PR 29 그대로. 사용자 승인 범위: 가독성 점검 R1~R9·R11·R12, `RD-AX_Readability_Asset_Pack` 적용, 합성 데이터 화면 녹화. 내용은 [Platform 이력](CHANGELOG_PLATFORM.md) 1.6.1.

- 자동: 루트 `python -m pytest -q` 273 passed(경고 2, Linux Python 3.13), PR 29 합친 뒤 276 passed, dashboard `npm ci`·`npm run build` 성공·dist 갱신, `tsc -b` 통과, `git diff --check` 통과.
- 모의 실행: `--mock` 합성 과제 4·병목 3·마일스톤 3으로 Chromium 1440·1280·390px 확인, 콘솔 오류 0(로컬 모의 서버의 Connect 403 제외). 가입 승인 대기·Connect 미등록 화면은 응답을 바꿔 끼워 확인. 기능 사용법 영상 4편(아이디어방 만들기, 병목 보고, 정식 과제 발의, 내 PC 연결 코드 발급)은 저장소 밖 프로젝트 파일에 두었다. 내 PC 연결 영상의 서버 응답은 합성 값이다.
- 손댄 Codex 영역: `context/AuthContext.tsx` 가입 화면(배경·일러스트·폼 위치), `MyAiConnectionPage.tsx` Connect 설치 안내 일러스트 1곳. 관리자 콘솔·비용 차트·ProviderAdmin은 그대로다.
- 미검증: 실제 Windows 100%·125% 배율에서 아이콘 선명도(1배율 16px은 회로·펌웨어·기구·기획 아이콘이 뭉개져 18·16px 이상만 사용), 실제 폰, 운영 데이터량에서 글자 상향 후 표 줄바꿈, 화면 낭독기 실사용.
- PR 29 병합 충돌: `MyAiConnectionPage.tsx`는 PR 29의 설치 안내 접기·PC 추가 흐름을 그대로 두고 등록 PC가 없을 때만 일러스트를 붙였다. 버전 파일·이력·현황은 양쪽 내용을 모두 남겼다.
- 남은 일: R10 비용 차트 톤(Codex 다음 통합 후).

## 2026-12-14 KST · Codex · 아키텍처 동기화

[시스템 스냅샷](../SYSTEM_SNAPSHOT.md)은 4220a6a 구현 기준이다. 임시 DB에 초기화한 표·FastAPI 경로와 Git 추적 디렉터리, MCP 등록 8개 서버·31개 내부 도구, 외부 앱 7개 도구를 소스와 대조했다. 문서 링크와 10개 절을 확인했다. 버전 변경은 없다. 운영 Windows 실행 여부와 실구독 검증은 GitHub 게시와 별도로 확인한다.

## 2026-12-14 KST · Codex · Connect 0.6 개인 구독 시험판

main b980c96 기준 codex/connect-v0.6. 기존 PC 연결 성공과 Gemini 연결 실패는 사용자 확인이다. Gemini의 실패 원인은 미확인이다. Platform 1.6.0, Engine 2.1.0, Connect 0.6.0. [실행 정책](adr/011-connect-personal.md)과 [MCP 제안](CONNECT_MCP_PLAN.md)을 확인한다.

- 대시보드와 Slack 기술 제안에서 선택한 PC로 텍스트 작업을 보낸다. GPT 한도 감지 후 Claude 웹으로 이어가며 사용자가 직접 입력하고 결과를 공유한다. Claude 구독 자동 호출과 MCP 자동 등록은 구현하지 않았다.
- npm ci, npm run build, 버전·배포 번들·문서 링크 검사 통과. 전체 pytest 276개 통과, 경고 3개(차트 범례, fitz, 서브프로세스 정리). 해당 Slack 테스트와 Connect Slack 테스트를 정리 경고 오류 처리로 재실행해 2개 통과했다.
- Mono C# 5 빌드 및 합성 CLI·로컬 서버로 등록, 재사용 차단, 상태 공유, GPT 응답, 한도 판정과 Claude 요청 전환, 해제 확인. 미서명 시험 EXE의 해시와 ZIP 확인. 공식 공급자 조건은 저장소 검토 기록 기준이며 이번 환경에서는 원문 접근이 차단됐다.
- 로컬 변경만 완료했다. 다음 검증은 서버와 클라이언트를 함께 업데이트한 시험 환경에서 실제 Windows 설치와 알림, 회사 계정 권한, 대시보드·Slack 및 실구독 한도 신호와 Claude 웹 결과 반환이다. 코드 서명, 운영 배포와 정량 벤치마크는 별도다.

## 2026-12-14 KST · Codex · 웹 UI 최종 통합

main 05fc75b와 Connect 통합본 9c5700a 기준. Claude Code PR #27의 07e23bd에서 웹 UI, 브랜드 에셋, 생성기와 관련 문서를 선별 반영했다. PPT 마스터 교체는 별도 검토 대상으로 남겼다. Platform 1.5.0, Connect 0.5.1, Engine 2.0.0 유지. 신규 설치 기본 서버 주소와 등록 전 코드 발급 화면 바로가기를 추가했다. 가입·기기 연결·검색 안내를 보완했다. 인증서 구매는 보류 상태다.

- npm ci와 빌드 후 배포 번들에 새 아이콘과 폰트, 연결 코드 발급 및 주소 복사 안내가 포함됐음을 확인했다. 전체 pytest와 빌드 재현 결과는 통합 PR의 verify에서 확인한다.
- 운영 반영 후 /health의 build, 회사 로그인 후 /#models의 주소·코드 발급, 폰 홈 화면과 Windows 등록을 확인한다. Cloudflare에서 아이콘과 시작 화면 리소스 접근도 확인한다. 기존 가입 승인과 상태 공유 기본 설정은 유지한다.

## 2026-12-14 KST · Codex · Connect 0.5 통합

로컬 097e6a8에 main 05fc75b를 통합했다. codex/platform-1.5-connect-0.5에서 Platform 1.5.0, Connect 0.5.0, Engine 2.0.0 유지. PR 25 변환 계층과 PR 26 모션을 보존했다. ADR 006은 상태 수신 설계로 채택하고 로컬 기기 권한 기록은 010으로 옮겼다. [관리자 설치·업데이트](CONNECT.md)와 [상태 공유 결정 7장](CONNECT_PROVIDER_STATUS.md)을 확인한다.

- Windows 현재 사용자 설치 EXE, 트레이, 자동 시작 선택, 대시보드 열기, 버전 알림, 관리자 서명 스크립트 및 해시 고정 다운로드를 추가했다. 상태 보고 기본 꺼짐 유지. 관리자에게 요금제 값과 한도는 보내지 않는다. 기존 호스팅의 본인용 계정 힌트는 유지한다.
- Linux에서 npm ci, npm run build 성공(대형 청크 경고), pytest 273개 통과(경고 3건). Mono 컴파일, 임시 서버에서 설치 파일 일치·0.4 업데이트·대시보드 주소·기본 꺼짐 확인. 상태 공유를 켜고 모의 CLI 인증 보고, 한글 질문·답변 및 해제 확인. 링크 및 git diff --check -M10% origin/main 통과. 기본 이름 변경 감지에서는 생성 JS에 포함된 외부 CSS 문자열 공백 5줄이 새 파일로 표시된다.
- 실 Windows 로그인·트레이·설치·업데이트·DPAPI·서명, 실제 공급자·Slack·브라우저 조작은 미검증이다. 시험판은 미서명이다. 다음은 Windows 일반 사용자 계정에서 서명된 빌드를 시험하는 것이다. 운영 반영 전이다.

## 2026-12-14 KST · Codex · AI 연결 현황

4afb187에서 codex/connect-v0.4 분기. Platform 1.4.0, Connect 0.4.0, Engine 2.0.0 유지. [관리자와 팀원 사용법](CONNECT.md) · [구독 권한 범위](adr/009-provider-status.md). Claude Code PR #23과 #25의 검토를 참고했다.

- npm ci 및 빌드 성공, 큰 번들 경고. 첫 전체 검사에서 빌드 중 dist 누락, 두 번째는 기존 인증 테스트의 SQLite I/O 오류 1회 발생. 단독 재검사 통과, 새 임시 경로에서 전체 pytest 259개 통과, 경고 3건. I/O 오류 원인은 미확정이다.
- Mono와 임시 서버, 모의 CLI로 Codex와 Claude 인증 보고 및 계정 힌트 비노출, 한글 질문, 해제 확인. Windows 실설치, 실제 구독, 브라우저 조작과 운영 배포는 미검증이다. 실제 계정 확인 전 시험판으로 취급한다.

## 2026-12-14 KST · Codex · 가입 승인 시험

- [공통 계획 PR #24](https://github.com/jhhan6001-creator/agent_pj/pull/24)는 PROJECT_CONTEXT.md만 변경했다. main과 production의 a681c30을 확인했다. 브랜치 동기화와 운영 서버 재시작은 별도다.
- 제품 코드는 de3ddce에서 분기한 로컬 codex/connect-v0.3에 a681c30을 병합했다. Platform 1.3.0, Connect 0.3.0, Engine 2.0.0 유지. [가입 승인과 접근 회수](adr/008-account-approval.md), [관리자 적용 절차](CONNECT.md). 기존 팀원 보호를 위해 승인제 기본값은 꺼짐이다.
- 최초 전체 검사에서 가입 화면 모바일 높이 규칙 위반을 발견해 수정했다. 최종 pytest 256개 통과, 경고 3건. npm ci와 빌드 통과, 큰 번들 경고. 임시 DB에서 동시 승인·거절 단일 반영, 모의 Slack Bolt 미들웨어로 미등록 및 정지 차단 확인. Mono 컴파일 후 모의 CLI 한글 질문·응답과 기기 해제 확인.
- 다음은 격리된 회사 로그인 환경에서 승인 전후 화면과 직접 API, Slack 매핑, Windows 재등록 및 실제 구독을 확인한다. 승인 UI의 실제 브라우저 조작과 서명, 운영 적용은 미실시다. 공급자별 구독 현황은 다음 단계다.

## 2026-12-14 KST · Codex · Connect 0.2.0

88a46b6에서 codex/connect-v0.2 분기. Platform 1.2.0, Engine 2.0.0 유지. [Windows 시험 절차](CONNECT.md)와 [승인 정책](adr/007-connect-codex.md) 참고.

- Linux에서 전체 pytest 253개 통과, 경고 3건. npm ci 및 npm run build 성공, 큰 번들 경고. Mono 컴파일 후 임시 서버와 모의 CLI로 기기 등록, 한글 질문 조회, 시작, 답변 반환, 해제 확인. 사용자·기기 격리와 취소, 중복 실행 차단은 API 테스트로 확인.
- 실제 Windows 설치와 승인 창, 대시보드 새 질문 폼의 브라우저 조작, HTTPS, 실계정 호출, 배포는 미검증. 다음은 Windows에서 합성 질문으로 실행·거절·공유 보류를 확인한다. Gemini·Claude는 공급자 검토 대기. Slack과 엔진 자동 실행은 범위 밖이다.

## 2026-12-14 KST · Codex · Connect 0.1.0

기준은 main 085d4e9, 작업 브랜치는 codex/connect-v0.1이다. Platform 1.1.0과 [Connect 0.1.0](CONNECT.md)을 함께 시험한다. Engine 2.0.0 유지. 기기 등록·상태·해제만 지원한다. 기존 구독 비활성화 표시 오류도 수정했다. 공급자별 실계정 검토는 별도 작업이다.

- 로컬 Linux에서 python -m pytest -q 252개 통과, 경고 3건(범례, fitz, 이벤트 루프). npm ci 및 npm run build 통과, 큰 번들 경고.
- Chrome의 임시 계정으로 설치 링크와 코드 발급·취소를 확인했다. 테스트 DB에서 동시 재사용 거절, 계정별 격리·비활성화, 만료, 해제, 웹과 모의 Slack 설정 동기화를 검증했다.
- Mono에서 Windows GUI용 PE를 컴파일했고 동일한 DeviceApi를 임시 HTTP 서버에 연결해 등록, 재사용 차단, 상태 전송, 해제와 해제 후 거부를 검증했다.
- Windows 설치·DPAPI·재시작, 외부 HTTPS 및 실제 Slack은 미확인이다. 로컬 작업이며 운영 반영 전이다.

## 2026-12-14 KST · Claude Code (PR 25·26 병합)

사용자 요청으로 PR 25(Connect 0.4 준비, PR 23 포함)를 main에 병합(`b54191c`)하고 PR 23은 닫았다. 이어 PR 26(대시보드 모션, Platform 1.0.2) 브랜치에 최신 main을 합쳤다. 충돌은 [Platform 이력](CHANGELOG_PLATFORM.md) 한 곳이며 1.0.2 항목과 미배정 Connect 항목을 모두 남기고, 1.0.2 빌드에 PR 25 코드가 기본 꺼짐으로 포함된다고 적었다. 동작 변경 없음.

- 검사: 합친 리비전에서 루트 `python -m pytest -q` 260 passed(경고 2, Linux 컨테이너 Python 3.13), dashboard `npm ci`·`npm run build` 성공, dist 변경 없음, `git diff --check` 통과.
- 배포: main 병합 후 자동 배포 대상이다. 운영 `/health`의 build가 병합 커밋과 같은지는 배포 후 확인한다(이 기록 시점 미확인).
- Codex 1.3.0 / Connect 0.3.0 작업본은 이 시점에도 GitHub에 없다. Codex는 이 main 위로 다시 올린 뒤 versions.toml 번호(현재 1.0.2)를 통합 담당으로 정한다.

## 2026-12-14 KST · Claude Code

브랜치 `claude/project-thread-z6ek93`, 기준 커밋 `a681c30`(main, PR 24 병합). PR 23 커밋 `4a20b9c`를 포함한다. 공동 기준서의 분담 중 Claude Code 몫인 "공급자 공식 지원과 T3 Code 재사용 검토"를 정리하고, 그 결과를 Connect 0.4 공급자 연결 상태 계약안, PC 점검 초안, 서버 수신 뼈대로 구체화했다. main의 Platform 1.0.1 / Engine 2.0.0 번호는 그대로 두고, Platform 변경은 [Platform 이력](CHANGELOG_PLATFORM.md)에 '미배정'으로 적었다(버전 통합은 Codex 담당). 사용자가 알린 Codex 작업본 Platform 1.3.0 / Connect 0.3.0은 이 시점 GitHub에 없어 대조하지 못했다.

| 범위 | 완료한 작업 | 검증 근거와 한계 |
|---|---|---|
| 공급자 공식 지원 (PR 23 내용 포함) | Codex·Antigravity·Claude Code·Gemini CLI의 Windows 설치·로그인 상태 확인 방법과 개인 구독 연동 약관 범위 | 공식 문서 열람만. 팀 Windows PC 실행, 실계정 로그인, 유료 호출은 미검증 |
| T3 Code 재사용 검토 ([조사 5장](CONNECT_PROVIDERS.md)) | MIT 라이선스·상표 조건, 구조 비교, 재사용 방식 3안 비교. 권장은 포크 대신 설계 참고와 짧은 이식 | t3code `a57c2c9c` 문서·코드 일부 열람. 빌드·설치·실행은 하지 않음 |
| 공급자 연결 상태 계약안 ([CONNECT_PROVIDER_STATUS.md](CONNECT_PROVIDER_STATUS.md)) | 기준서 항목별 필드, 상태 값, 공급자별 passive/active 판정 명령, 오류 코드·안내 문구, 점검 주기, 개인정보 노출 범위, 합의 항목 | 합의용 초안. Codex 1.3.0 작업본과 미대조. Codex·Claude 판정 방식은 Windows에서 실측 확인 |
| PC 공급자 상태 점검 초안 ([worker/provider_status.py](../worker/provider_status.py)) | 계약안의 PC 쪽 구현. 네 공급자의 설치·버전·로그인·공식 요금제·한도를 모델 호출 없이 판정, 인증 파일 미열람, 이메일·토큰 제외. `python provider_status.py [--json]`. 워커·서버·대시보드와는 미연결. [Platform 이력](CHANGELOG_PLATFORM.md)에 미배정 항목으로 기록, 버전 번호는 통합 담당이 정함 | 가짜 CLI 테스트 `tests/test_provider_status.py` 7개 통과. 컨테이너의 실제 `claude auth status`(로그인 안 됨: `loggedIn` false, `authMethod` none, 종료 코드 1)와 판정 일치. 2026-12-14 01:10 KST 사용자 PC 실측(Windows 11 Pro 26H2, Python 3.12.10, 사용자 승인 후 원격 세션, 읽기 전용): codex 0.175.0 로그인·요금제(free, official)·한도(30일 창 하나) 판독, claude 2.1.341 로그인됨, agy 1.5.29·gemini 0.73.0 설치·인증 unknown, 4개 3.0초. 실측 피드백으로 Gemini를 `unsupported_account`로 단정하지 않게 바꾸고, unknown 안내 문구 추가, `resets_at`을 ISO로 통일. Claude 값은 Claude 앱 세션 안에서 잰 것이라 일반 터미널과 다를 수 있음 |
| 서버 수신 뼈대 ([core/connect_status.py](../core/connect_status.py), [ADR 006 제안](adr/006-connect-status-adapter.md)) | 사용자 결정(웹 쪽을 Connect에 맞출 틀만 먼저)에 따라 변환 계층 → 정규화·정책 → 저장 → 본인·관리자 조회 API. `CONNECT_STATUS_ENABLED` 기본 꺼짐(경로 404, DB 무변경), 허용 공급자 기본 `codex`. 기존 코드는 `core/api_server.py`에 등록 16줄만 추가. 대시보드 화면은 만들지 않음 | `tests/test_connect_status.py` 5개 통과(플래그 꺼짐 404·DB 무변경, 토큰 인증, 서버 정책 우선, 이메일·토큰 제거, 관리자 노출 제한, 미지원 형식 400, 새 어댑터 등록, PC 보고 본문과 서버 변환 일치). 운영 서버에서는 켜지 않았음 |
| 운영 /health 대조 | `https://mcp.ziaco.dev/health` 읽기: build `a681c30` = main·production, platform 1.0.1, engine 2.0.0, Slack 연결, MCP 8001~8008 정상 | 사용자 PC 내장 브라우저로 확인(2026-12-14 00:56 KST). rd-ax.ziaco.dev는 Cloudflare Access 로그인 필요로 미확인. 대시보드·Slack ‘버전’ 비교는 미실시 |

검사: 루트 `python -m pytest -q` 260 passed(Linux 컨테이너, Python 3.13. 운영 대상 Windows·3.11은 미확인), `git diff --check` 통과, 변경 문서의 상대 링크 확인.

다음 행동: Codex(통합 담당)는 Connect 프로토콜이 정해지면 `core/connect_status.py`에 `register_adapter`로 변환 함수만 추가하고(확장 지점은 CONNECT_PROVIDER_STATUS.md 8장), ADR 006 채택 여부와 표의 정식 마이그레이션 편입, 관리자 콘솔 화면 연결, CONNECT_PROVIDER_STATUS.md 7장 합의 항목을 1.3.0 작업본 기준으로 정한다. 특히 `core/hosted_cli.py`의 `account_hint`가 공급자 인증 파일을 직접 읽는 부분은 공식 상태 인터페이스로 바꾸는 것을 제안한다. Codex는 워커 연결과 서버 전송 경로를 정할 때 이 모듈을 쓰거나 바꿀 수 있다.

## 2026-12-13 KST · Codex

PR #22 병합 후 main과 production은 085d4e9로 일치했다. 로컬 work의 91a61d6과 동일한 Git 트리다. [CI](https://github.com/jhhan6001-creator/agent_pj/actions/runs/49122729417)에서 pytest, npm ci 및 빌드, 번들 대조와 production 게시가 성공했다.

### Engine 2.0.0 재검증

- Linux Python 3.12.14에서 `python -m pytest -q` 실행. 248개 통과, 100.95초. 범례 누락과 fitz 폐기 예정 경고 2건.
- [벤치마크](ENGINE_BENCHMARK.md) 원문 두 입력은 MockLLMClient에서 모두 direct로 처리되어 역질문과 산출물이 없었다. 모의 라우터는 특정 문구를 검사하므로 실모델 성능 판정에서 제외한다.
- 독립된 모의 실행에서 첫 입력에 ‘질문 먼저’, 두 번째에 ‘온열 패드 PoC 제안’을 추가했다. 역질문 3개와 산출물 6종을 확인했다. 5 W로 변경해 HW만 수정하자 HW v2가 생성되고 다른 5종의 최신 버전과 본문 해시는 유지됐다.
- safe_calculate에 식을 직접 전달한 결과 4 W에서 2시간, 5 W에서 1.6시간이었다. 실제 모델의 식 도출과 수치 일관성은 미검증이다. 이 환경에 모델 API 키가 없어 실모델 점수와 비용은 미측정이다.

| 범위 | 완료한 작업 | 검증 근거와 한계 |
|---|---|---|
| Platform 1.0.1 / Engine 2.0.0 | 버전 원본, 상태 API, 대시보드와 Slack 조회, 새 프로젝트·산출물 등록 정보, 패키지 버전 동기화 | 이전 작업에서 전체 pytest 247개 통과, 경고 3건. 이후 과거 데이터 호환성 테스트를 추가하고 관련 10개 통과. 중복 포함. 기존 의존성으로 대시보드 빌드 성공 |
| 공동 개발 문서 | 공통 기준서, 도구별 진입점, 구조도, ADR 001~005 | 버전 유지. 문서 15개에서 상대 참조 92건과 진입점 4개 확인, git diff --check 통과. 도구별 실제 세션 자동 로딩은 미확인 |

### 대시보드·Slack 개인 AI 검증

[검증 기록과 T3 Code 검토](PERSONAL_AI_QA.md) · 기존 관련 테스트 71개와 웹 빌드는 통과했다. 추가 교차 검사에서 구독을 꺼도 양쪽에 사용 중으로 표시되는 오류를 재현했다. T3 Code v0.1.16 로컬 조회만 확인했다. 실계정 연동과 제품 반영은 미실시다.

## 2026-12-13 KST · Claude Code (UI/UX)

브랜치 `claude/project-thread-258qkk`, 기준 커밋 `a681c30`. Platform 1.0.1 → 1.0.2, Engine 2.0.0 유지.

| 범위 | 완료한 작업 | 검증 근거와 한계 |
|---|---|---|
| 대시보드 모션 계층 | [모션 기준](UI_MOTION.md)의 토큰·클래스·훅, 홈·달력·모바일 시각화와 토스트·모달·메뉴 반응 | 자동: 전체 pytest 248개 통과(경고 2), `npm ci` 후 `npm run build` 성공, dist 갱신, `git diff --check` 통과. 모의 데이터(`--mock`, 합성 과제 3·병목 2·마일스톤 4)로 Chromium 1440px·390px 캡처, 콘솔 오류 0, reduced-motion에서 즉시 최종 상태 확인. 미검증: 실제 Windows Edge/Chrome, 실제 폰, 운영 데이터량에서의 체감 성능 |
| Connect 화면 안 | [Connect 화면 안](CONNECT_UX_PROPOSAL.md), [시안 HTML](mockups/connect_ux.html) | 제안 문서. 구현 없음. PR 25 계약안(미병합)에 맞춤 |

- 손대지 않은 곳: 관리자 콘솔(AdminConsole, CostPanel, RagCategoryMap), 내 AI 연결 화면. Codex 1.3.0 병합 시 index.css 끝부분과 App.tsx 토스트 영역이 겹칠 수 있다.
- 버전 번호: 1.0.2는 Codex 작업본 1.3.0보다 낮다. 먼저 병합되는 쪽 기준으로 통합 담당이 재배정한다.
- 다음 행동: 에셋(로고, 앱 아이콘, 웹폰트 사용 여부) 수령 후 반영, LLM 비용 차트 톤 맞춤(Codex 병합 후), Connect 상태 창 구현 방식 합의.

## 다음 확인 순서

- [ ] 도구별 새 세션에서 공통 기준서와 현황을 읽었는지 확인한다. 자동 로딩이 안 되면 두 문서를 직접 지정한다.
- [ ] 배포 후 Windows 서버의 /health 빌드와 production 커밋을 대조한다. 대시보드와 Slack 봇 멘션 ‘버전’ 결과도 비교한다.
- [ ] 개인용 Antigravity와 기업용 Gemini CLI를 구분하고 구독 비활성화 표시 및 유료 대체 경로를 확인한다.
- [ ] [연구 과제와 부분 수정](v1_0_PC_확인_가이드.md)을 실사용 시 확인한다. 사용자 결정으로 [정량 벤치마크](ENGINE_BENCHMARK.md)는 추후로 보류한다.

## 갱신 양식

날짜·작업자 / 브랜치·기준 SHA / 변경 영역·버전 / 완료 내용 / 검사 명령·환경·결과 / 실사용 및 배포 단계 / 남은 작업과 주의사항. 완료한 장기 이력은 변경 기록으로 옮기고 열린 항목은 유지한다.
