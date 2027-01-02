# RD-AX Engine 변경 이력

## 4.36.0 · 개인 업무 이력: 사건 연결 · 수정 해석 · 행동 기반 기억 후보 · 이력 검색 · 추천 비교 전용 계산

RD-AX 5.0 작업 단위 24(v1.2 29장 · 30.3 ⑤, 통합개발기준 2.12 · 2.7 · 4.1). [ADR 102](adr/102-history-learning-pilot.md). 새 라이브러리 없음. 모델 호출 없음.

- `core/history_learning.py`: `interpret_edit`(서식 · 수치 · 업무 조건 · 담당 · 시점 · 미상, 부분별), `resolve_expression`(이번 지시 → 작업 · 방 → 업무 유형 → 공통 → 기본값),
  `HistoryStore`(동의 두 가지 · 사건 · 후보 4건 중 3건 · 한 번 묻기 · 30일 폐기 제안 · 사례 · 검색(BM25 + 글자 3조각 RRF, 종류별 1건) · 비교 · 철회 삭제 · 변경 번호),
  `compare_rows`(PRIOR 평균 능형 로지스틱, 앞 · 뒤 기간 로그 손실 · 첫 자리 적중, 계수는 저장하지 않음).
- `weekly_flow.submit_drafts`: 동의한 시범 참여자의 제출만 제안 → 수정 → 저장으로 잇는다(본문 저장 없음).

## 4.35.0 · 조립 경로(볼록 거리 · 직선 삽입) · 제조 파일 읽기와 형식별 한계 · 시뮬레이션 범위 실행 · 독립 수치 대조

RD-AX 5.0 작업 단위 20(v1.2 14.3 · 14.4 · 18.1). [ADR 101](adr/101-assembly-path-fab-files-sim-runs.md). 새 라이브러리 없음. 모델 호출 없음.

- `core/assembly_path.py`: `signed_gap`(최단거리 · −관통 깊이), `sweep`(64칸 표본 + 황금분할 80회 + 이분법 60회), 장애물 판정(출발 겹침 · 경로 간섭 · 미끄러짐 · 안착 · 공차 · 경로 최소 여유),
  조립 순서 · 공구 외곽 정적 확인 · 변형 단계 미검토, `AssemblyService`(AP-n, 지금 상태는 단위 17 규칙).
- `core/fab_files.py`: 내용으로 형식 가리기, Gerber RS-274X 일부 · Excellon 일부 · STL · STEP 머리말 해석, 외곽 고리 묶기 · 원호 외곽 상자 · 점과 원호 거리, 대조(외곽 · 드릴 위치 · 가장자리 · 패드 · 층 수 · 적층),
  형식별 한계 표 `LIMITS`.
- `core/sim_runs.py`: 닫힌 식 모델 범위 실행, 계산 실패 까닭, 경계값 이분법, RK4 독립 대조(상대 오차 허용 1e-6), ngspice 없으면 실행 불가, `SimService`(SIM-n · 재실행 지문 대조).
## 4.34.0 · 펌웨어 근거 사슬 · 자연어 조건표 초안 · 검증 템플릿

RD-AX 5.0 통합설계안 v1.2 작업 단위 18(14.4 · 24.5 · 19.3), 지능개선안 6.1 · 6.2. [ADR 100](adr/100-fw-evidence-chain-and-bench-templates.md). 새 라이브러리 없음. 모델 호출 없음.

- `core/fw_chain.py`: `ChainReader`(보드 핀표 · 만들기 · 보드 기록 · 시험 대조를 읽어 HEX 마다 여덟 단계), `headline`(처음 막힌 단계 한 줄), `replay_basis`,
  `draft_spec`(정해진 낱말로 조건표 초안, 읽은 칸 · 가정한 칸 · 질문 · 별도 구현 검토 · 기대 동작), `TemplateStore` · `template_body` · `fresh_bindings` · `applicable`.
- `core/copilot_target.py`: 선택 대상 `fw_hex` 를 서버가 다시 읽는다(없어진 HEX 는 gone). `core/copilot_surfaces.py`: 펌웨어 화면의 선택 가능 종류 `fw_hex`.
## 4.33.0 · 정적 3D 겹침 · 접촉 · 최단거리 계산(볼록 Z 기둥 해석식)과 검사 기록의 코파일럿 연결

RD-AX 5.0 작업 단위 17(v1.2 14.3 · 18.1, 통합개발기준 4장 17행 · 개선안 6.2). [ADR 099](adr/099-solid-check-pilot.md). 새 라이브러리 없음. 모델 호출 없음.

- `core/solid_check.py`: 형상 유효성(형상 오류 · 계산 불가와 까닭), 외곽 상자로 후보 좁히기, 교차 체적 = 넓이 × Z 겹침 · 최단거리 · 분리축 관통 깊이,
  판정 순서(좌표계 확인 → 간섭 · 접촉 · 떨어짐 → 공차 → 최소 거리 기준과 경계), 보고서(도구 · 허용오차 · 제외 형상 · 실패 쌍), 기록 · 재검사 · 판정 거두기.
- `core/copilot_target`: 정밀 검사 화면의 선택 종류 `solid_check`를 서버가 다시 읽는다. 한계 문장(정적 겹침만 · 실물 조립 미확인)을 늘 함께 넘긴다.

## 4.32.0 · 구매 코드 확인과 메일 공개 범위 판정

RD-AX 5.0 통합설계안 v1.2 작업 단위 19(15.2 · 15.3 · 22.5). [ADR 098](adr/098-mail-purchase-drafts-scope-and-codes.md). 가번호. 새 라이브러리 없음. 모델을 부르지 않는다.

- `erp_purchase.code_check`: 구매할 줄의 품목코드, 거래처코드(견적서 거래처 이름과 대조) · 입고 창고(사용 여부) · 부서 · 비용 코드를 회사 대응표와 한 줄씩 대조한다. 확인은 줄들의 지문에 묶인다.
- `core/mail_scope.py`: 받는 사람 종류 판정 · 확인 지문 · 막힘 규칙(비공개 과제 · 철회 사본), 한글 초성 일치, 공유 사본 → 메일 본문(사람이 적은 칸과 고른 문장만).
## 4.31.0 · 주간보고 근거의 기여 구분과 제출 전 점검 규칙

RD-AX 5.0 통합설계안 v1.2 작업 단위 15, 통합개발기준 4장 15행(개선안 6.3) · S07 · S17(보고 행). [ADR 096](adr/096-weekly-report-links.md). 새 라이브러리 없음. 번호는 병합 순서에 따라 다시 매긴다.

- `core/weekly_links.py`: 제안 사건 · 협조 요청 · 개인 비서 일정 근거(`proposal` · `collab` · `calendar`), 기여(`contribution`) 표,
  실적 줄 분류(backed · unbacked · progress · unmatched, 모델 0회), 완료 기록 없는 줄의 계획 문장(`as_plan`), 끝난 요청이 남은 줄 찾기, 시범 지표.
- `core/weekly_evidence.py`: `Evidence.contribution`, 지원 요청 후보 구역 `support`(실적 아님, 맨 뒤).
- `core/weekly_writer.py` 작성 지시: 「contribution 의 기여만 쓴다, 채택은 반영이 아니다」 · 「support 는 다음 주 계획의 『지원 요청: …』 한 줄로만」.
## 4.30.0 · 결정 기록으로 지난 결정을 다른 조건에 쓰기(S18)와 평면 검토 기록의 코파일럿 연결

RD-AX 5.0 작업 단위 13(v1.2 24.1, 통합개발기준 S18). [ADR 094](adr/094-p17-compare-planar-review.md). 새 라이브러리 없음. 모델 호출 없음.

- `core/senior_review.review_eval` 의 S18: 고정 자료의 결정 기록(근거판 · 사유)을 읽어 「다시 확인 필요」로 답하고 근거판 · 사유를 사실로 남긴다. 새 폭의 판정은 내지 않는다(당시 판정 승계 0).
- `core/ax_eval/subjects.ReviewCoreSubject.payload` 가 J2 대상에 고정 자료의 `decisions` 를 넣는다. `review_core` 평가에서 S18 이 통과한다.
- `core/copilot_target`: 과제 기준 화면의 선택 종류 `planar`(평면 검토 기록)를 서버가 다시 읽는다. 팀장 전용 자료가 연결된 기록은 볼 수 없는 사람에게 없는 것으로 답한다.

## 4.29.0 · 역할 자동 전환(A · B · C)과 선임 연구원(B) 읽기 전용 검토 핵심

RD-AX 5.0 통합설계안 v1.2 작업 단위 10(27 · 28장), 통합개발기준 2.2 · 2.3 · 2.10 · 2.11. [ADR 090](adr/090-screen-ax-and-senior-review.md). 새 라이브러리 없음.

- `core/copilot_roles.py`: 27.2 우선순위 표를 규칙으로(모델 0회). 수동 역할은 이번 요청만, 개념 질문은 개인 맥락 제외, 메모는 실행 지시로 바꾸지 않음.
- `core/copilot_target.py`: 대상 해석 순서(명시 과제 → 고른 문단 · 행 → 현재 과제), 개요서 문단 · 계획 단계 원본 재조회와 바뀜 표시, 고정 한 줄, 어긋나면 먼저 묻기.
- `core/copilot_surfaces.py`: 과제 13탭 · 화면의 단일 정의(먼저 읽을 자료 · 실행 위치 · 허용 행동 · 권한 · 「이대로 진행해도 돼?」 근거).
- `core/senior_review.py`: 여섯 요소 출력 계약, 질문 선택 규칙(범위 양 끝에서 결론이 갈리는 변수), 자기 정정(`revise`), 계산기 세 가지(배터리 사용 일수 · 구동 시간 · 한 축 개구 여유).
  계산기로 끝나는 B 질문은 모델 0회. 나머지 B 질문은 같은 계약을 지시문으로 붙인다.
- 코파일럿 대화: `role` 이벤트, `mode="review"` 답, 지시문의 `<screen_ax>`, 관측 기록의 「화면 · 대상 · 역할」.
- AX 평가 세트 연결: `review` 가 단위 23 의 `review_core` 입력을 받아 평가표 이름으로 답한다(`review_eval`). `ReviewCoreSubject` 는 버튼도 넘긴다.
  S02 · S05 · S09a · S10a · S10b · S17(J2) 통과, S18 은 결정 기록(단위 13) 전까지 보류.

## 4.28.0 · AX 평가 세트와 비교 기록

RD-AX 5.0 보조 단위 23(통합개발기준 4.1 · 2.8 · 2.9, 통합설계안 v1.2 30.1 · 30.2). [ADR 087](adr/087-ax-eval-set.md). 새 라이브러리 없음. 모델 호출 없음이 기본.

- 새 꾸러미 `core/ax_eval/`: 합성 P17 고정 자료와 기준 계산(`fixture`), 인수 장면 S01–S18 · 조건 30개 묶음 1.0.0(`scenes_p17_v1.json`), 기대 항목 판정(`judge`),
  피험자(모범 · 단계별 모의 · 보류만 · B 검토 핵심 연결 · 실제 모델 자리), 단계별 실행 · 사람 판정지 · 판정 붙이기(`runner`), 30.2 결과표(`report`).
- 비교 단계: 현재 기준 → 대상 · 도구 → 선임 검토 → 허용된 개인 이력(보고서 · 업무 복귀 장면만). 같은 모델 · 입력 지문 · 추천 정책 변수(교환 0.2 · 탐색 0)를 고정한다.
- 비용은 AI 관측(ADR 069)의 호출 행 · 토큰 셈 · 결과당 토큰을 그대로 쓰고, 분모는 사람이 맞음으로 판정한 결과 수다.
- 새 명령 `scripts/ax_eval.py`. 비용이 드는 피험자는 명시 허용 두 가지가 없으면, 또 CI 에서는 항상 거절한다.
## 4.27.0 · 공학 논문 · 미국 FDA 검색, 철회 논문 제외와 공휴일 · 부품 저장 오류 수정

공개 API 도입 검토의 첫 단계(키 없는 것만). [ADR 088](adr/088-keyless-public-sources.md). 새 라이브러리 없음. 4.24.0 · 4.25.0 은 병렬 작업의 번호 조정으로 쓰지 않았다.

- 새 모듈 `core/public_sources.py`: Crossref · Europe PMC · arXiv 논문 검색과 병합, openFDA 제품 분류 → 510(k) · 리콜 · 이상사례 신고 건수. 요청 간격, 한 번 재시도, 빠진 자료원 알림.
- MCP 도구 `search_papers` · `search_fda_devices`. 학술 · 문헌과 특허 · 규제 서브에이전트가 쓴다. 리서치 계획에 `fda_query`.
- 고침: 철회된 논문과 철회 공지가 A등급 근거로 들어오던 것을 뺀다(Slack 기술 제안과 리서처의 PubMed 검색에도 적용).
- 고침: Slack 에서 문헌 · 특허를 물을 때 스레드 대화를 그대로 PubMed · 특허 검색에 보내던 것을 짧은 영어 검색어로 바꿨다(`public_query`). 검색어를 못 만들면 검색하지 않고, 답변에 검색어나 이유를 적는다.
- 고침: 심층리서치 계획의 검색어가 비면 지시 앞 80자를 PubMed · 특허 · 웹 검색에 보내던 것을 없앴다. 계획의 다른 영어 검색어로 대신하고, 없으면 검색하지 않고 「추가 조사 필요」에 적는다.
- 고침: 회로 · 기구 · 펌웨어 산출물의 AI 검토가 제목과 핵심 내용 앞 160자를 웹 검색에 보내던 것을 영어 일반 낱말 8개와 분야 말로 바꿨다(`review_search_query`). 영어 낱말이 없으면 검색 없이 검토한다.
- 고침: 심사 전 논문 · 제목만 확인한 논문은 B등급까지.
- 고침: 공휴일 표에 노동절 · 제헌절과 2027년 대체공휴일(5월 3일 · 7월 19일)을 더했다. 근무일 계산 · 아침 브리핑 · 시간 찾기가 이 날을 쉰다.
- 고침: Mouser 부품 조회 결과를 저장하지 않고, 저장돼 있던 행을 지운다.

## 4.26.0 · 코파일럿에게 가르친 기억 · 승인된 팀 규칙과 회사 절차 전달

[ADR 085](adr/085-copilot-taught-memory.md). 새 라이브러리 없음.

- 새 모듈 `core/copilot_memory.py`: 가르친 말 알아듣기(`detect_teaching`), 쓰는 범위(`scope_of`), 저장하지 않는 것(`check_text`), 같은 지시 바꾸기(`same_place`), 저장소 `CopilotMemory`.
- `Copilot.chat`: 가르치기만 한 말은 모델 없이 답하고, `memory` 이벤트로 저장소에 적힌 것을 보낸다. 「뭐 기억하고 있어?」에는 목록으로 답한다. 비밀 값이 든 말은 모델로 보내지 않는다.
- `Copilot.knowledge`: 가르친 기억(1,500자), 승인된 팀 규칙, 물은 회사 절차 한 건을 지시문에 넣는다. `done.memories` 는 그 답에 실제로 넣은 기억 수다.
- `WorkProfileStore.remember(learn=)` · `take_preferences`: 다섯 낱말 답변 형식은 더 쌓지 않고 새 저장소로 한 번 옮긴다.
- `RoomStore(shared=)`: 「모든 곳」 기억을 `CopilotMemory` 에서 읽고 쓴다. 예전 `me_memories` 의 `all` 행은 번호 그대로 한 번 옮긴다. 비밀 값은 방 기억에도 저장하지 않는다.
- DB: `copilot_memories`, 계정 번호 은퇴 때 지우는 트리거.

## 4.23.0 · 팀 부품 대장 · 회로 사례 비교

전 분야 통합 상세실행계획안의 HW-01(04장 2 · 3 · 6절, 13장 3절). [ADR 077](adr/077-parts-ledger-and-circuit-cases.md). 새 라이브러리 없음.

- 새 모듈 `core/parts_ledger.py`: 열 이름 · 단위 대응(`map_columns`), 대장 읽기와 미리 보기 보고(`read`), 판 차이(`diff`), 사례 스냅숏 · 지문 · 비교(`snapshot`, `fingerprint`, `compare`),
  탈락 사례 대조(`check_expect`), 대장에 없는 품번(`unregistered`), 저장 `PartLedger`(판 · 사례 · 검토).
- `part_select.recommend`: 출처 없는 구동 IC 기준 전압은 쓰지 않고 감지 저항 계산을 보류한다. `screen`: 생산 상태 단종 제외, 근거에 개정판 · 표 번호 · 적용 조건 · 등급 · 생산 상태.
- DB: `part_ledger_versions`, `part_cases`(과제 · 사례 번호 유일), `part_case_reviews`.

## 4.22.0 · 구매 품의: ERP 대응표 · 부족량 · 품의 초안 · 부분 검수, 이카운트 연결

전 분야 통합 상세실행계획안의 ERP-01(12장 2 ~ 7절, 13장 3절). [ADR 076](adr/076-erp-purchase-ecount.md). 새 라이브러리 없음(httpx 사용).

- 새 모듈 `core/part_key.py`: 공통 품번 열쇠(제조사|품번|포장). HW-01 부품 대장과 같이 쓴다.
- 새 모듈 `core/erp_purchase.py`: CSV · XLSX 표 읽기(한글 열 이름 · CP949), 회사 대응표(창고 · 품목 · 거래처 · 서식 · 비용), 일대다 품목 후보,
  ERP 단위 환산, 가용 · 입고 예정 분류(확정 · 불확실 · 늦음 · 다른 건), 순부족 · 구매 제안 · 남는 양, 견적 합계 대조 · 견적 비교, 직전 단가 비교,
  품의 칸 · 본문 · 회사 서식 필수 칸 대조, 초안 지문과 바뀐 줄, 부분 검수 · 증빙 차이, 이카운트 입력용 CSV · 문서 내보내기.
- 새 모듈 `core/ecount_client.py`: 이카운트 Open API(ZONE · 로그인 · 세션 재로그인 1회), 품목 · 창고별 재고 · 발주서 조회, 구매 입력. 테스트 서버 기본, 등록은 설정으로만 켬, 오류 글의 인증키 · 세션 지우기.
- DB: 새 표 `erp_map_rows` · `erp_map_meta` · `erp_cases` · `erp_jobs`(보내는 중 · 완료 · 결과 미확인은 한 건 · 한 메뉴에 하나).

## 4.21.0 · 협업: 요청 조작 번호 · 동명이인 후보 · 판본에 묶인 대상 · 발송 결과 미확인

전 분야 통합 상세실행계획안의 COL-01(11장 2 ~ 5절, 07장 5절, 13장 3절). [ADR 074](adr/074-collab-recipients-view-and-send-result.md). 새 라이브러리 없음.

- `CollabAndInputsStore.create_collab(request_id, target)`: 요청자별 조작 번호로 한 건만 만들고(`repeated`), 대상 두 판본 · 자리를 그대로 저장한다. `_target_of` 가 같은 보드의 새 판본과 완료 범위를 계산한다.
- `AmbiguousAssignee`: 멘션이 두 사람 이상에 맞으면 후보(주소 · 직군)를 돌려준다. `CollabConflict.attempted`: 막힌 조작을 함께 돌려준다. 완료 응답에 「완료 범위」를 남긴다.
- `MailService.send_draft(resend_unknown, confirm_inactive)`: 초안마다 메시지 식별값, 단계별 오류 구분(보내지 못함 · 결과 미확인 · 접수 뒤 종료 오류는 보냄), 보낸편지함 대조(`_find_in_sent`),
  10분 넘게 멈춘 발송, 비활성 팀원 주소 확인(`MailInactiveRecipients`), 결과 미확인 약속 회차의 새 초안 막기.
- DB: `collab_requests.client_id` · `target_json`(유일 색인 `idx_collab_client`), `mail_drafts.message_id` · `send_started_at`.

## 4.20.0 · 핀표 · 조건표로 펌웨어 만들기 (기본 모듈 · 필수 시험 · HEX 재검사)

전 분야 통합 상세실행계획안의 FW-03(05장 4 · 6절, 13장 3절). [ADR 073](adr/073-fw-make-from-tables.md). 새 라이브러리 없음.

- 새 모듈 `core/fw_make.py`: 조건표 정리(고칠 칸 · 정할 칸 질문), 판 차이와 다시 볼 시험, 조건표가 쓰는 핀의 대조(디버그 핀 막기), 설정 표 생성과 조합.
- 기본 모듈 `core/fw_modules/`: `rdax_rules`(흔들림 거르기 · 누름 시간 · 출력 규칙, 순수 C99), `rdax_port_gd32f3x0`(GPIO · SysTick 레지스터), `rdax_main`.
- 필수 시험: 규칙마다 7가지. 기대값은 `expected_edges` 가 따로 계산하고 호스트에서 돌린 모듈의 출력 바뀜과 비교한다. 극성 · 다른 출력 불변 포함.
- HEX 검사: ELF 적재 구간과 주소마다 대조, Flash 범위 · 벡터 표 · 보존 영역(1 KB 지우기 단위) · 용량, 앞 결과와 다른 바이트 수.
- 판정: 실행 종료 · 필수 시험 · HEX 검사 · 기록 후보 · 실물 동작(미확인)을 따로 둔다. 기록 후보는 제조사 시작 파일과 보드 기록 등록이 있을 때만이다.
- DB: 새 표 `fw_specs` · `fw_makes`. `fw_boards` 핀 항목에 선택 칸 `pull`.

## 4.19.0 · 개인 비서 일정 (가용 시간 · 개인 카드 · 제안 숨김 · 저장 직전 재조회 · 취소)

전 분야 통합 상세실행계획안의 PA-01(09장 2 ~ 6절, 13장 3절) 가운데 일정 부분. [ADR 072](adr/072-assistant-schedule.md). 새 라이브러리 없음. 장비 예약은 범위 밖이다.

- 새 모듈 `core/assistant_schedule.py`: 요청 문장의 날짜 · 시간대 · 길이 읽기(두 주로 읽히면 묻기), 근무 시간 − 휴일 − 팀 일정표 − AX 일정으로 빈 시간, 겹친 구간마다 가장 이른 후보와 빠진 시간의 이유.
- 개인 카드(근무 시간 · 요일 · 먼저 볼 시간대 · 집중 시간 · 개인화)와 습관 제안(받아들인 뒤에만 저장), 기억 목록과 지우기.
- 제안 숨김 세 가지: 근거 지문이 같은 동안 · 지정 시각까지 · 해제할 때까지. `NextActions` · `ProactiveEngine` 후보와 약속 카드, 응답 직전에 거른다. 제안에 `evidence` 칸을 더한다.
- 일정 저장: 같은 잠금 안에서 다시 조회, 확인 번호 · 같은 내용 중복 방지, 매주 반복 12회까지, 이번만 · 이후 회차 · 전체 변경과 취소(예외 회차 보존, 취소 기록 유지).
- DB: 새 표 `pa_prefs` · `pa_hides` · `pa_offers` · `pa_events`. 종전 표 변경 없음.

## 4.18.0 · 주간보고 양식 대조 · 금요일 취합 화면 · 시험과 보드 기록 근거

전 분야 통합 상세실행계획안의 WR-01(10장, 13장 3 · 4절). [ADR 071](adr/071-weekly-collect-board.md). 새 라이브러리 없음.

- 등록 양식의 머리 줄과 보고 과제 이름을 맞춰 같음 · 이름이 조금 다름 · 양식에 없음 · 등록 안 된 머리 줄로 보인다(`core/weekly_collect.py`). 자동으로 잇지 않는다.
- [양식의 과제 가져오기]는 이미 있는 과제와 비슷한 이름을 새로 넣지 않고 후보로 돌려준다.
- 시험 출력: 원본 양식 복사본에 과제 하나만 고정 시험 줄로 넣고 칸별 글자 모양을 읽는다. 원본과 팀 초안 판본은 바뀌지 않는다.
- 금요일 취합 화면 자료: 제출본만 읽어 제출 수 · 미제출 · 수치가 다른 줄 · 칸별 줄 수와 넘치기 시작하는 과제를 보인다. 개인 초안 · 질문 · 근거 ID · AI 설정은 넣지 않는다.
- 초안마다 과제별 줄을 남겨, 초안 뒤 다시 낸 입력의 더한 줄 · 뺀 줄 수를 센다.
- 주간보고 근거에 시험 대조 결과(통과 · 실패만 완료 근거, 미판정 · 비교용 제외, 팀장 전용 결과 제외)와 보드 기록(기록 검증 통과 · 실패, 본인이 확인한 실물 동작)을 더한다.
- DB: 표 변경 없음.

## 4.17.0 · AI 요청 관측 (의도 · 근거 범위 · 호출 · 결과당 토큰)

전 분야 통합 상세실행계획안의 AI-01(03장 2 ~ 6절, 13장 3절). [ADR 069](adr/069-ai-request-observe.md). 새 라이브러리 없음.

- 코파일럿 대화와 과제 지시 한 건마다 기록 하나를 남긴다(`core/ai_observe.py`). 처리 경로는 바꾸지 않고, 기록이 실패해도 요청은 그대로 처리된다.
- 의도(조회 · 변경 · 생성 · 검증 · 전달 · 실물 실행, 여럿 가능)와 처리 경로(03장 4절 표의 7가지 · 일반 요청)를 결정적 규칙으로 나눈다. 규칙에 없으면 「분류 안 됨」이다.
- 모델에 보낸 근거를 공통 · 필수 · 관련 · 선택 묶음으로 나눠 블록 이름 · 토큰 수 · 뺀 이유를 남긴다. 라우터는 `build_parts` 로 블록을 만들고 프롬프트 글은 종전과 같다.
- 호출마다 단계 · 모델 · 토큰 출처(실제 · 추정 · 미제공 · 재사용) · 토큰을 남기고, 요청마다 첫 내용 시간 · 끝까지 시간 · 상태 · 오류 분류를 남긴다. 원문은 남기지 않는다(지문 · 길이만).
- 같은 입력끼리 묶어 실행을 나란히 보이고, 사람이 맞음 · 틀림을 고른 건수로 결과당 토큰을 낸다(맞음 0건이면 산출 불가). 경로 전환 전후 비교는 양쪽에 있는 입력만 넣는다.
- DB: 표 2개(`ai_requests` · `ai_calls`)를 더한다(처음 켤 때 자동). 기존 표는 바꾸지 않는다.

## 4.16.0 · 시험 결과 대조 (기준 · 단위 · 시간축)

전 분야 통합 상세실행계획안의 LAB-01(08장, 13장 4절). [ADR 068](adr/068-lab-result-compare.md). 새 라이브러리 없음.

- 측정 설계를 승인하면 고칠 수 없다(`core/lab_compare.py`). 바꾸려면 새 판을 열고, 승인 전 설계로 낸 결과는 「기준 미승인」 미판정이다.
- 과제 기준의 요구 항목에 설계를 묶는다. 설계 뒤 요구가 바뀌면 결과는 「기준 변경」 미판정이다.
- 계측 파일은 올린 바이트와 지문 그대로 보관하고, 결과마다 원본 사본 · 시간 환산 파생 파일 · 결과 표 · 결과 묶음을 남긴다. 결과는 고치거나 지우지 않는다.
- 시간 열 단위는 열 제목과 설계 지정값을 대조하고 짐작하지 않는다. 시각 역전 · 중복 · 표본 간격 부족 · 포화는 미판정이며 계산상 결과만 따로 보인다.
- 켜짐 · 꺼짐 에지가 빠지거나 끊긴 구간이 낀 반복은 그 반복만 미판정이다. 필수 실패가 하나라도 있으면 전체 실패다. 평균을 내지 않는다.
- 설계의 보드 · 판본 · HEX 와 다른 시료는 비교용이고 합격 실적에 넣지 않는다. 보드 기록 ID 가 있으면 판본 · HEX · 기록 검증을 기록 이력에서 읽는다.
- 시험 → 비서 기록(결과 ID · 관측값 · 단위 · 합격 상태 · 담당 · 다음 행동 · 공유 등급)을 만든다. 미판정 · 비교용은 완료 실적에서 뺀다.
- DB: 표 3개(`lab_plans` · `lab_uploads` · `lab_results`)를 더한다(처음 켤 때 자동). 기존 표는 바꾸지 않는다.

## 4.15.0 · 회로 · 부품 연결표

전 분야 통합 상세실행계획안의 HW-02(04장 H2 · H3, 13장 4절). [ADR 067](adr/067-board-link-table.md). 새 라이브러리 없음(openpyxl 은 이미 쓰던 것).

- 입력자료에 올린 부품표(CSV · XLSX), KiCad 네트리스트(.net), 좌표 파일(.pos · CSV)을 읽어 참조번호마다 한 줄로 합친다(`core/board_link.py`).
  KiCad 원본(.kicad_sch · .kicad_pcb), Altium · OrCAD · Eagle 원본, 회로도 PDF, 거버는 읽지 않고 까닭을 알린다.
- 읽은 부품과 MCU 핀의 신호를 과제 기준의 작업안에 한꺼번에 넣는다. 먼저 미리 보고, 본 내용 그대로일 때만 넣는다. 승인한 기준판은 바뀌지 않는다.
- 파일에 없는 칸은 손으로 넣은 값을 지킨다. 같은 칸이 파일마다 다르면 고르지 않고 「서로 다름」으로 비운다. 단위가 없는 길이와 원화가 아닌 단가는 넣지 않는다.
  비슷한 이름의 부품에서 정격 · 높이를 채우지 않는다.
- 부품 항목에 제조사 · 값 · 미실장 · 핀 연결(「1 GND · 2 LED_EN」)을, 기구 항목에 부품 높이 한도를 더했다. 핀 연결이 바뀌면 「핀 · 극성」 변경이다.
- 연결에서 관계 후보를 만든다. 신호는 그 네트에 붙은 부품만, 펌웨어는 신호와 MCU 를 본다. 사람이 확인해야 효력이 있다.
- 부품을 바꾸면 정격 · 풋프린트 · 핀 연결 · 높이를 같음 · 바뀜 · 자료 없음으로 보이고, 높이는 기구 항목의 한도와 견준다. 단가만 바꾸면 견적만 다시 확인한다.
- AI 실행 글에는 부품의 핀 연결을 넣지 않는다(신호 항목의 핀은 넣는다).
- DB: 표를 더하지 않는다. 기존 기준 항목은 그대로 읽힌다.

## 4.14.0 · 과제 기준판과 변경 영향

전 분야 통합 상세실행계획안의 BASE-01 · BASE-02. [ADR 064](adr/064-project-baselines.md). 새 라이브러리 없음.

- 과제 · 보드 · 보드 판본마다 기준판을 쌓는다(`core/baselines.py`). 승인한 기준판은 고칠 수 없고, 변경은 새 작업안에서 한다. A판과 B판의 항목 · 확인 · 검증은 섞이지 않는다.
- 바뀐 칸의 성격을 따라 다시 확인할 항목을 가린다. 커넥터 위치를 옮기면 케이스와 조립 도면, 단가를 바꾸면 견적이다. 관계를 확인하지 않은 항목은 미확인으로 남긴다.
- 파일이 올라옴 · 읽음 · 검증 · 승인을 따로 기록한다. 새 파일은 이전 승인을 물려받지 않는다.
- AI 실행 글의 맨 앞에 승인한 기준판의 값을 확정값으로 넣는다. 작업안 · 단가 · 견적 · 팀장 전용 항목은 넣지 않는다. 기준판이 없으면 실행 글은 전과 같다.
- 승인한 기준판이 쓰는 입력자료는 지울 수 없다.
- DB: 표 3개를 더한다(처음 켤 때 자동). 기존 표는 바꾸지 않는다.

## 4.13.0 · 주간보고 코파일럿 1차 (개인 구독 LLM 작성)

[계획안](PLAN_AX_COPILOT_WEEKLY_FIRST_2026-12-29.md) PR 1 ~ 4 를 한 판으로 묶는다. [ADR 059](adr/059-weekly-copilot-personal-draft.md).

- PR 1 · 기반: 보고 기간을 직접 정하고 본인 근거만 묶는다(`core/weekly_evidence.py`). 대화 · 단순 열람은 빼고, 회의 · 일정은 완료 실적의 근거가 되지 못한다.
  지난 제출에 넣은 근거는 다시 넣지 않는다. 제출 전 개인 초안을 따로 두어 본인만 보고 제출 수에 잡히지 않는다.
- PR 2 · 개인 AI: 목 13:00 예약 작성(`core/weekly_copilot.py`). 본인 PC · 본인 우선 구독 · 본인이 고른 모델로 한 번에 실적 · 계획 · 질문을 쓰고(`core/weekly_writer.py`),
  AX 가 근거 ID · 완료 표현 · 수치 · 날짜 · 중복 · 글자 수를 검증한다. 검증 실패 보완 1회, 주 3회 상한, 같은 근거면 다시 쓰지 않는다.
  팀 공용 키 · 다른 사람 구독 · 유료 API 로 넘어가지 않고, 다른 본인 구독 전환은 미리 허용했을 때만 한다.
- PR 3 · 목요일 제출: 확인 질문의 선택지가 그 과제의 「확인」 줄만 바꾼다(「모름」이면 확인된 범위만). 근거가 초안 · 요청 · 계획이면
  「완료」로 쓰지 못한다. 말로 한 칸 고치기는 본인 AI 가 수정안을 만들고 변경 전후를 보인다. 잡힌 일정에 영향이 있으면 알리되 달력은 바꾸지 않는다.
- PR 4 · 금요일 취합: 모델 호출 없이 제출본만 기존 PPT 로 취합한다. 같은 줄은 한 번, 담당끼리 수치만 다른 줄은 둘 다 남기고 알린다.
  미제출자 · 넘침 · 초안 이후 재제출(갱신 필요)을 표시하고, 원본 양식이 바뀌면 초안을 만들지 않는다. 확정 뒤 온 모델 응답은 버린다.

자동 제출은 1차 범위에서 끈다. 확인하지 않은 공급자는 검증 완료로 표시하지 않는다.

## 4.12.0 · 개인 PC 이미지 미리보기

- 팀 공용 API와 분리해 요청자의 등록 PC에 개인 Gemini 이미지 작업을 전달한다. 권한·기기·결과 크기를 검증하고 일회성 이미지를 대시보드 미리보기로 돌려준다.

## 4.11.0 · 이미지 참조 생성과 코파일럿 실패 안내

- 팀 Gemini 이미지 모델에 과제 개요와 스튜디오 예시를 전달해 정사각형 대표 이미지 초안을 만든다. 사용량을 팀 호출로 기록한다. [이미지 생성 설계](adr/051-project-image-preview.md)
- 코파일럿 비용 한도·공용 키·공급자 인증·일시 제한·시간 초과·빈 응답을 분류한다. 답변 중 끊긴 경우 받은 본문과 기존 작업 상태를 확인할 수 있다.

## 4.10.2 · 동시 검색 오류와 종료 지연 수정

- 여러 직군이 동시에 지식을 찾을 때 검색 연결 하나를 잠그지 않고 함께 써서 오류가 날 수 있었다. 읽을 때도 잠근다(`core/fts_index.py`).
- 지식창고 서버를 끌 때 색인 중이면 취소를 삼켜 꺼지지 않을 수 있었다(`mcp_servers/rag_server.py`).
- 실행과 산출물에 시킨 사람을 남긴다. AI가 만든 값과 사람이 정한 값을 나눠 적는다([ADR 049](adr/049-change-history-accounts-thumbnails.md)). 프롬프트 · 라우팅 · 모델 선택은 그대로다.

## 4.10.1 · 전용 환경의 SKiDL과 Windows 상태기계 검증

- KiCad 회로도 생성이 서버 환경이 아니라 전용 가상환경의 SKiDL을 쓸 수 있다.
- Windows용 GCC에 libubsan이 없어 상태기계 검증이 컴파일 오류로 끝나던 문제를 고쳤다. 같은 미정의 동작 검사를 라이브러리 없이 즉시 중단 방식으로 실행한다.

## 4.10.0 · 깨진 계획 차단과 새 계획 미리보기

- 받은 답과 저장된 계획의 한글 손상을 판정한다. 손상된 답은 저장하지 않고, 손상된 계획으로는 재시도하지 않는다.
- 직군 작업을 시작하지 않고 계획만 세우는 미리보기와, 확인한 계획으로 실행하는 경로를 추가했다. 이전에 통과한 결과를 새 계획의 완료로 넣지 않는다.
- 두 산출물 판본의 회로 부품 · 연결, 원문에 묶인 근거, 핵심 수치를 비교한다(`core/revision_review.py`). 도면 위치는 도면을 만든 자료에서 읽은 것만 쓴다.

## 4.9.0 · 계열 검토, 공학 산출물, 코파일럿 실무 평가

- 작성 모델 계열을 표준화하고 다른 계열에 검토를 요청한다. 공학 검증 결과와 다듬기 이력을 기록한다.
- 회로 넷리스트·시뮬레이션, 기구 STEP·STL·GLB, PDF 수치 인용을 검증에 활용한다. 검증 자료가 누락되면 실무 준비 수준에 표시한다.
- 여섯 합성 실무 과제와 오프라인 프롬프트 검토를 추가했다. 코파일럿은 기대 효용 기반 다음 행동과 개입 시점을 관찰 모드에서 계산한다.

## Core PR 5 · Claude Code · 2230652 기반 · claude/core-pr5-context-packer

[토큰 예산 맥락 패커 · 실행 캐시 · 2-Strike 차단](adr/031-core-pr5-context-packer.md). 고정 글자 수 절단을 토큰 예산 2계층 Water-Filling 으로 바꾸고, 동일 조건 재실행은 캐시로 응답하며, 같은 반려 사유 2회 반복 시 팀장 판단으로 넘긴다. 사용량에 `token_source` 를 기록한다. 판본 번호는 올리지 않는다(Engine 4.2.0 유지). 공용 API 호출 증가 없음. 병합과 배포는 미실시.

## 코어 PR 4 · Claude Code · 2230652 기반 · claude/core-pr4-figure-pptx

[그림 우선 PPTX · 결정적 감사 · 3-Way 부분 정정 · 대외본 정화](adr/030-core-pr4-figure-first-pptx.md). 등록 그림만 슬라이드에 넣고, OOXML 겹침 · TrueType 넘침 · 수치 근거를 0토큰으로 감사하며, 7단계 검수 상태로 오류 · 미실행을 통과로 처리하지 않는다. 수정 요청은 바뀐 장만 갱신하고 수동 편집 장은 보존 + 정정안 장을 덧붙인다. 측정값 정정 시 해당 그래프 장만 다시 그린다.

버전 표기 변경 없음. 공용 API 호출 증가 없음. 병합과 배포는 미실시.

## 코어 PR 3 · Claude Code · 2230652 기반 · claude/core-pr3-erc-toolchain-hex

[하이퍼그래프 ERC · 오픈 툴체인 관리자 · GD32F310 검증 · IAR/ARM GCC 이중 .hex](adr/029-core-pr3-erc-toolchain-hex.md). MCU 를 뺀 독립 차단 경로 증명과 최소 정점 절단, 다중 시트 회로도, 3단계 회로 모음집 파서, SHA256 고정 설치 관리자, GD32F310 핀 CSP, REQ-07 호스트 BMC · CEGAR, 핀 미확정 시 생산 .hex 차단, Codex 고정 FW 구현 경로를 추가했다.

버전 표기 변경 없음. 공용 API 호출 증가 없음. 병합과 배포는 미실시.

## 코어 PR 2 · Claude Code · 2230652 기반 · claude/core-pr2-ir-vault-rag

[공통 설계 IR · 팀장 전용 사내 기준 자료실 · FTS5 하이브리드 검색](adr/028-core-pr2-ir-vault-rag.md). Belnap 4가 속성 병합과 Early-Cutoff 전파, 무제한 홉 영향 경로를 추가했다. 지식창고는 독립 FTS5 색인 · 품번 정규화 · 권위 RRF · 즉시 철회 게이트 · 단일 라이터 · 근거 격리를 갖춘다. 팀장 전용 자료실은 초기 비움, 로컬 추출만 수행, 외부 AI 미전송이다.

버전 표기 변경 없음. 공용 API 호출 증가 없음. 병합과 배포는 미실시.

## 코어 PR 1 (버전 유지) · Claude Code · 2230652 기반 · claude/core-pr1-verdicts

[오류 차단 · 판정기](adr/027-core-pr1-verdicts.md). 회로도 기본값 · 합성 배선 제거와 무손실 계층 배치 · 시트 분할, 등록형 물리 모델 레지스트리, `_RDAX_META` 시험표 원본 복원, Kleene 판정 · SI 단위 · 엄격 채널 매핑 · TP-C 분리 · Min-Max envelope. 외부 호출 · 공용 API 비용 증가 없음. 병합과 배포는 미실시.

## 4.2.0 · Claude Code · ef3d1aa 기반 · claude/v420-engine-ranking-dag

[검색 융합 · 제안 랭커 감쇠 · 즉시 실행 DAG 스케줄링](adr/023-ranking-retrieval-dag-scheduling.md). 지식창고는 벡터 순위와 한국어 2-gram BM25 순위를 RRF로 합치고 문서당 2개를 먼저 채운다. 질의 확장은 1시간 캐시한다. 코파일럿 작업공간 검색은 출처별 BM25 순위를 가중 RRF로 합친다. 능동형 제안 반응률은 반감기 21일 감쇠 Beta + Bayes-UCB, Markov 전이는 반감기 30일, 노출 피로는 3회 0.55 이후 완만히 하한 0.35까지 낮춘다. 엔진은 선행 단계가 끝나는 즉시 후속 단계를 띄우며 `RDAX_ENGINE_SCHEDULER=layered` 로 예전 방식을 쓸 수 있다.

Platform 4.2.0 · Connect 0.10.5 유지(대시보드·Connect 변경 없음, Connect 재배포 불필요). 공용 API 호출 증가 없음. 전체 pytest 와 dashboard build 결과는 DEVELOPMENT_STATUS 에 적는다. 병합과 배포는 미실시.

## 4.1.0 · Codex · e41d04d 기반 · codex/ax-workflow

[심층리서치 후 기술 확정](adr/021-research-design.md)으로 팀 공개 연구와 확정 조건을 회로·충전 보호·MCU 설계, 펌웨어, 검증 계획에 전달한다. 진행 과제와 권한, 검토 대기 여부를 확인한다. 기존 공식 일정과 제작·시험 승인은 유지한다.

Connect 0.10.5 유지. npm ci와 build, 모의 IMAP·사용자 격리·설계 전환 등 집중 테스트 6건 통과. 다음 확인은 이카운트 실계정, 실제 PC 구독, 모바일 브라우저, 운영 과제이다. 병합과 배포는 미실시.

## 4.0.0 · Codex · 7917dea 기반

[개인 브리핑](adr/020-desk-brief.md)과 팀장 판단 대기, 일정 위험, 인용 문서 정정 알림, 일일·주간 초안 및 개인 피드백을 기존 데스크와 코파일럿에 연결했다. 3.2.0 데스크 호환 유지. npm ci와 build, 4.0 합성 테스트 4건 통과. 전체 회귀 검사는 PR에서 확인한다. 다음 확인은 실제 기기 화면과 팀 권한, 운영 반영이다.

## 3.7.0 · Codex · d7496dc 기반

과제별 자료 메타데이터, Slack과 웹의 단일 측정표 비교, 코파일럿 업로드와 브라우저 받아쓰기, 제안서의 의견 인용 표시. 이미지 모델은 코파일럿 공유 때 선택한다. 다중 행은 자동 차이 계산에서 제외한다. npm ci, build와 합성 자료 pytest로 검사하며 최종 결과는 PR에서 확인한다. 실제 모델, 브라우저 음성, Slack 및 Windows 환경은 별도 점검한다.

## 3.6.0 · Codex · e08f18c 기반

개인별 SQLite 기억과 이어하기, Slack 협조 요청 이동, 사진 대상·의견 보존·읽음·근거 오류 처리, 작업함 개선. npm ci와 build 성공. pytest 전체 결과는 PR 검사에서 확인한다. 실제 Slack DM, 모바일과 모델 연결은 별도 검증한다. 다음 단계는 자료 추출과 비교다.


## 3.5.0 · 개요서 → 과제 대화 → 계획 흐름 · 협조 요청 조율 · 내 PC AI 시간 초과

Platform 3.5.0, Connect 0.10.5와 함께 배포한다.

- **과제 대화 (`core/project_dialog.py`, 표 `project_dialog`)**: 과제에 보낸 지시와 AI 답 · 질문 · 실패를 한 줄기로 저장한다(`GET /api/projects/{id}/dialog`, AI가 답을 기다리면 `awaiting`).
- **개요서 수정 (`POST /api/projects/{id}/brief/revise`)**: 백그라운드 작업으로 바꿨다(곧바로 `started`, `wait=true`면 끝까지 기다림). 수정 지시는 `<revision_instruction>`으로 개요서 모델에 우선 전달(`core/intake_brief.py`). 끝나면 바뀐 항목을 답하고, 계획에 영향이 있는 항목(목적 · 산출물 · 기간 · 작업 묶음 등)이 바뀌면 `PlanArchitect.realign_with_brief`: 확정 전 계획은 AI가 단계를 다시 잡고, 확정된 계획은 그대로 둔 채 재검토 의견을 남긴다.
- **계획 (`core/plan_architect.py`)**: 초안 · 재정리 프롬프트에 개요서와 올린 입력자료 목록을 넣는다. 계획 출처(`origin`: preset · ai) 열 추가. AI 재정리가 사람이 정한 단계 담당자를 지우던 문제 수정(이름이 같거나 첫 낱말 · 직군이 같은 이전 단계의 담당을 잇는다). 의견 읽음 기록(표 `project_plan_comment_reads`, `POST …/plan/comments/read`). `ai-revise`의 `background:true`.
- **협조 요청 조율 (`core/collab_requests.py`)**: 행동을 accept · propose · decline · agree · counter · cancel · done · comment로 나누고 누가 어느 상태에서 할 수 있는지 서버가 판정한다. 동의 시 마지막 조율 기한으로 확정, 합의되면 받는 사람 일정 · 할 일 등록, 취소 · 거절이면 일정도 내린다. `waiting_on`(차례인 사람 이메일) · `waiting_role`. 바뀔 때마다 차례가 된 사람에게 화면 알림 + Slack DM(연결된 경우). 3.4.0에서 없는 함수 호출 · 잘못된 출처 값으로 수락이 실패하던 문제 수정.
- **입력자료**: PDF · PPTX · MD · TXT는 지식창고 색인을 시도하고 상태(`ai_status`)를 남긴다. 업로드 기록. 삭제는 올린 사람 · 과제 PM · 팀장만.
- **내 PC AI 오류 (`core/engine.py`, `core/llm_clients.py`, `core/connect_jobs.py`)**: 「제한 시간 안에 답을 보내지 않았습니다」 · 「확인할 수 있는 답변을 받지 못했습니다」를 원인과 다음 행동으로 바꿔 보여 준다. AX 작업 대기 900초, 질문 · 답 60,000자, 너무 긴 답은 `too_long`.
- **코파일럿 (`core/copilot.py`)**: 답이 끝나면 질문 · 답에 나온 과제 · 계획 단계 · 협조 요청 · 긴급업무를 찾아 바로가기를 붙인다(볼 수 있는 과제만). 화면 이동에 `office` · `settings`.
- **긴급업무 (`core/urgent_tasks.py`)**: 공학 문제(불량 · 발열 · 측정 · 회로 · 기구 등)는 HW · FW · ME 원인 분석, 마감이 있는데 항목 기한이 없으면 일정 역산을 추천하고, 목록 응답에 추천을 미리 붙인다(규칙 기반, 모델 호출 없음).
- **메일 (`core/mail_client.py`)**: 한글 IMAP 폴더 이름(수정 UTF-7, 예: 보낸편지함)을 풀어 찾고, HTML로만 보낸 메일에서도 서명을 찾는다. 폴더 이름은 늘 따옴표로 감싸 보낸다.

## 3.4.0 · PM 지정 · @멘션 협업 수락 루프 · 과제 입력물 · 개요 실시간 수정 · 의견 읽음/대댓글 · 메일 서명/주소록 · 긴급업무 AI 추천

Platform 3.4.0과 함께 배포한다. Connect 0.10.4 유지.

- **PM 지정 & `@멘션` 협업 요청 수락 루프 (`core/collab_requests.py`, `core/morning_desk.py`, `core/api_server.py`)**: 과제별 PM 지정(`GET/PUT /api/projects/{id}/pm`)과 `@멘션` 협업 요청(`POST /api/projects/{id}/collab-requests`)을 추가했다. 요청받은 팀원이 `POST /api/collab-requests/{id}/respond`에서 `accept`하면 자동으로 달력 마일스톤과 `내 업무 데스크` 집중 TASK에 등록되고, `discuss`/`decline`으로 의견·기한을 조율할 수 있다.
- **과제 입력물 통합 관리 (`core/collab_requests.py`, `core/api_server.py`)**: 회로도·기구물 사진·설계도·논문·시험 데이터를 분류·메모와 함께 업로드(`GET/POST/DELETE /api/projects/{id}/inputs`)하면 `workspace/{id}/inputs/` 저장과 동시에 과제 근거 매트릭스(`sub_agent='team_input'`)에 자동 등록된다.
- **계획 의견 읽음·확인·동의 이모지 반응 & 대댓글 & 팀장 구분 (`core/plan_architect.py`)**: `project_plan_comments`에 `parent_id` · `author_role` · `reactions_json` 컬럼을 추가하고 `POST /api/projects/{id}/plan/comments/{cid}/react`(`👀`/`✅`/`👍`)를 제공한다.
- **개요서 실시간 수정 & 인라인 대화 (`core/api_server.py`)**: `POST /api/projects/{id}/brief/revise`가 즉시 개요서를 갱신해 반환하고 맞춤 계획 재정리를 연계하며, `GET /api/projects/{id}/recent-dialog`로 최근 지시·응답을 제공한다.
- **코파일럿 과제/TASK 자동 딥링크 (`core/copilot.py`)**: 대화에 언급된 과제·긴급업무에 대해 클릭 바로가기 `sources`를 자동 부착한다.
- **긴급업무 AX 자동 추천 (`core/urgent_tasks.py`)**: `GET /api/urgent-tasks/{id}/recommend`로 업무 내용·체크리스트·첨부파일을 분석해 빠른 조사·분배안·1페이지 요약·메일 초안을 자동 추천한다.
- **회사 메일 서명 자동 추출 & 주소록 관리 (`core/mail_client.py`)**: `signature_text` 저장(`PUT /api/me/mail/signature`), 보낸편지함에서 기존 서명 자동 추출(`POST /api/me/mail/signature/extract`), CP949/EUC-KR/UTF-8 자동 감지 파일 가져오기(`POST /api/me/mail/contacts/import-file`), 연락처 직접 추가/삭제 및 AI 초안 하단 서명 자동 삽입을 지원한다.

## 3.3.0 · RD-AX 3.3: 코파일럿 지능 고도화 · Fast 티어 서킷 브레이커 · 「바통」 용어 정리

Platform 3.3.0과 함께 배포한다. Connect 0.10.4 유지(설치본 교체 없음). 근거: `RD_AX_V33_COPILOT_DESK_UPGRADE_PROMPT.md`. Engine 3.2.0(main `87e0da2`) 위에 쌓는다.

- **Fast 티어 서킷 브레이커 (`core/llm_clients.py` · `core/config.py`)**: 경량 모델이 429 · 503 · 시간 초과로 실패하면 그 (제공사, 모델)을 `FAST_COOLDOWN_SECONDS`(기본 300초) 동안 후보 맨 뒤로 내린다(`_fast_cooldown_until`, 키 오류 · 잘못된 요청은 내리지 않음). 성공한 호출의 지연(스트리밍은 첫 조각, 비스트리밍은 전체 응답)을 EMA(α 0.3)로 기록해 측정된 후보를 빠른 순으로 먼저 시도한다(`fast_candidates` · `fast_status`). `quick_text` · `fast_structured` · `stream_text` 모두 이 순서를 쓴다. 스트리밍 첫 조각 대기는 새 `FAST_FIRST_TOKEN_SECONDS`(기본 6초, 종전 20초). 사양과 다르게 한 점: 비스트리밍 전체 응답 대기(`QUICK_TIMEOUT_SECONDS`)는 6초가 아니라 10초로 줄였다 — 800토큰 전체 응답을 6초 안에 받기 어려워 정상 응답까지 차단되는 것을 막기 위함이다.
- **temperature 정리**: Fast 경로의 Claude 호출에서 `temperature`를 뺐다(최신 Claude 경량 모델이 거부). OpenAI 는 종전에도 넣지 않았다. Gemini 에만 전달한다.
- **코파일럿 개인 맥락 (`core/copilot.py`)**: 시스템 프롬프트에 `<user_profile>`(본인 `work_profiles.get_profile` 만 — 분야 · 선호 채널 · 업무 리듬 · 강점 · 병목 패턴 각 3개 · 자주 쓰는 작업 상위 3 · 팀장 지침 요약), `<recent_work>`(최근 7일 본인 활동 5 · 내 진행 단계 3 · 볼 수 있는 과제의 최근 산출물 3), `<project_context>`(현재 과제 GPS · 개요서 목적 · 필요성 · 최종 산출물 · 열린 병목 · 과제 기억 600자)를 넣는다. 합계 약 2,400자 상한, 사용자 · 과제별 60초 캐시. 다른 사람 프로필 · 목록은 읽지 않고, 볼 수 없는 과제 활동 · 산출물은 거른다.
- **역질문 도구 `ask_clarification` (9번째 도구)**: 대상 · 형식 · 수신자 · 기간 중 하나라도 모호하면 질문과 선택지 2~4개(`label` · `prompt`)를 SSE `client_action {type:"clarify"}`로 돌려주고 그 턴을 마친다. 규칙 폴백 · 모의 LLM 은 `detect_clarify`(「메일 써줘」 · 「보고서 작성해줘」 · 「일정 확인해줘」 · 「○○ 과제 정리해줘」 같은 40자 이하 요청)로 같은 이벤트를 낸다.
- **2단 지능 승격 (`choose_tier`)**: 화면 이동 · 조회 · 단순 검색은 Fast, 공학 상담 · 설계 · 전략 · 비교 · 원인 분석 같은 요청과 도구 결과 2건 이상을 종합할 때는 Balanced(배경 작업 경로, 첫 조각 45초)로 올린다. Balanced 가 첫 조각 전에 실패하면 Fast 로 돌아간다. `done` 이벤트에 `tier` 를 싣는다.
- **SYSTEM_PROMPT**: 「이지템 선행연구팀(HW · FW · ME · 기획)의 수석 R&D 비서」로 바꾸고, 개인 맥락을 읽고 결론부터 답하며 모호하면 역질문하는 규칙을 넣었다. 메일은 초안 모달까지만 연다는 규칙은 그대로다.
- **용어 정리**: 사용자에게 보이는 「바통」을 「오늘의 집중 TASK」 · 「단계 완료 · 다음 전환」 · 「완료 기준」 · 「내 담당 TASK」로 바꿨다(`core/morning_desk.py` · `core/plan_architect.py` GPS 문구 · `core/api_server.py` 활동 기록 · 독스트링). 데스크 카드의 다음 단계 문구는 「완료 시 → …」. API 경로 `/plan/handoff` · DB 컬럼 `handoff_criteria` · 3.2.0 이전 활동 기록 매핑(「과제 단계 바통」)은 호환을 위해 유지한다.
- **테스트**: 새 `tests/test_v33_copilot_desk.py`. 기존 `test_v3_phase1_copilot_speed.py`(도구 8개 고정 → 8개 포함), `test_v3_phase2_plan_gps.py` · `test_v3_phase3_morning_desk.py`(새 문구 · 3.2.0 고정 → 3.2.0 이상 · 동기 단정)를 조정했다.

## 3.2.0 · RD-AX 3.0 Phase 3: 출근 첫 화면 「내 업무 데스크」 · 내 백그라운드 AI 작업함 · Connect 대기 개선

Platform 3.2.0과 함께 배포한다. Connect 0.10.4 유지(설치본 교체 없음). 근거: `RD_AX_V3_REDESIGN_PROMPT.md` Phase 3. Engine 3.1.0(PR #68) 위에 쌓는다.

- **새 `core/morning_desk.py` · `GET /api/me/morning-desk`**: LLM 없이 DB 집계만으로 네 구역을 한 번에 돌려준다(응답에 `elapsed_ms`). ① 오늘의 집중 바통 Top 5 — 합의된 계획의 내 진행 · 막힘 단계, `#긴급업무` 내 몫, 내 지연 · 오늘 마감 일정(계획이 만든 `[과제 계획]` 마일스톤은 단계 카드와 겹치므로 뺌), 승인 대기 게이트(`approve_gates`일 때), 내 병목(`view_milestones_meetings`일 때)을 게이트 → 긴급 → 지연 → 막힘 → 내 단계 → 오늘 마감 → 병목 순으로. 단계 카드에는 「끝내면 → 다음 단계 · 담당」(마지막 단계면 최종 산출물 완성)과 바통 조건을, 모든 카드에 문맥별 AI 버튼(조사 · 보고서 초안 · 메일 초안, 담당 단계면 「완료 & 바통 넘기기」)을 붙인다. ② 코파일럿 원탭 칩 4개. ③ 내가 참여 중인 과제 GPS 카드(과제 담당 · 계획 단계 담당 · Slack 활동 과제, 최대 6) — 최종 산출물 · 단계별 상태 · 내 단계 · 현재 위치. ④ 내 백그라운드 작업. 모든 항목은 요청자의 과제 가시성(`project_filter`)과 권한을 먼저 거른다. AI 버튼은 코파일럿에 문장만 넘기므로 실행은 코파일럿 도구의 권한 검사 · 확인 버튼(메일은 초안 모달까지)을 그대로 거친다.
- **새 `core/background_jobs.py` · `GET /api/me/jobs`**: 과제 지시 · 코파일럿 작업 위임(`start_web_command`)마다 요청자별 작업을 기록하고(`run_job`이 끝나면 완료 · 실패), 상태가 바뀔 때 `owner`가 붙은 `bg_job` 이벤트를 보낸다(기존 `ws_events` 의 owner 거르기로 본인 화면에만). 서버 메모리에 최근 200건, 본문 없이 제목 · 과제 · 종류 · 상태 · 시각만. 코파일럿 `background_job` 이벤트도 같은 작업 id 를 쓴다. `PlanStore.projects_with_owner` 추가.
- **Connect 대기 개선 (`core/connect_jobs.py`)**: AX 작업을 기다리던 고정 폴링(기기 대기 2초 · 작업 상태 0.3초)을 상태가 바뀌면 바로 깨우는 신호(`Signal`, 기기별 작업 표 변경 · PC 응답 시 발신)로 바꿨다. 시간 초과 값은 안전망으로 남는다. 새 선택형 롱폴 `POST /api/worker/connect/jobs/wait?timeout=1~25` 는 이 PC에 작업이 생기는 즉시 `{ready:true}`를 돌려준다. 사양과 다르게 한 점: Connect 클라이언트(0.10.4)는 바꾸지 않았다 — 판본을 올리면 서버 PC에 새 설치본을 둘 때까지 AX 작업이 막히므로, 클라이언트 롱폴 사용 · CLI 상주(Warm Process)는 다음 Connect 판본 몫으로 남긴다. 지금 PC가 새 작업을 받아 가는 간격(15초 주기)은 그대로다.

## 3.1.0 · RD-AX 3.0 Phase 2: 합의형 과제 계획 (Living Project Blueprint) · GPS

Platform 3.1.0과 함께 배포한다. Connect 0.10.4 유지. 근거: `RD_AX_V3_REDESIGN_PROMPT.md` Phase 2. Engine 3.0.0(Phase 1, PR #67) 위에 쌓는다.

- **새 `core/plan_architect.py`**: 표 `project_plans`(과제당 1개, 산출물 유형 tangible · intangible, 최종 산출물, 완료 정의, 상태 draft · reviewing · locked, 판본) · `project_plan_stages`(순서 · 목표 · 단계 산출물 · 바통 조건 · 담당 분야 · 담당자 · 기한 · 진행 상태 todo · active · blocked · done · 연결 마일스톤) · `project_plan_comments`(단계별 · 전체 의견) · `project_plan_revisions`(확정 판본 스냅숏). `linked_milestone_id`는 마일스톤 id 가 문자열이라 TEXT 로 둔다. 모든 쓰기는 한 트랜잭션이고, 화면이 보낸 `base`(updated_at)가 낡았으면 409 와 현재 계획을 돌려준다.
- **AI 초안 · 재정리**: `generate_draft_plan`(목적 · 최종 산출물 · 참고 자료 · 과제 개요서 · 기존 일정 맥락 → 구조화 출력 `PlanDraftLLM` 3~7단계, 목표일이 있으면 기간 비율로 기한 배분, 개인 구독 우선 · 실패 시 트랙 기본 단계로 대체) · `revise_with_comments`(열린 의견 + 지시를 반영해 단계를 다시 짠다, 같은 이름 단계는 기한 · 진행 상태 유지, 반영한 의견은 「반영됨」, AI 알림 의견 1건). 비용은 `plan_architect` 실행 이벤트로 남는다.
- **확정 · 개정**: `lock`(팀장 · `approve_gates`, 최종 산출물과 단계가 있어야 함, 진행 중 단계가 없으면 첫 미완료 단계를 진행 중으로, 스냅숏 저장). 확정 뒤 구조 변경(단계 추가 · 삭제 · 순서 · 이름 · 담당 · 기한)은 v(N+1) 「개정 협의」로 연다. 진행 표시와 바통 넘기기는 판본을 올리지 않는다. 확정됐거나 v2 이상이면 「합의된 계획」으로 보아 아래 연결이 켜진다.
- **단일 진실 원천 연결**: 확정 · 개정 · 진행 때마다 단계마다 마일스톤(`N단계 · 이름`, 메모 머리 `[과제 계획]`)을 만들거나 고치고, 기한 없는 단계 · 삭제된 단계의 마일스톤은 「취소」로 돌린다(기록 보존). 라우터 · 에이전트 실행 · 교차 모델 리뷰 프롬프트 맨 앞에 `<current_plan_gps>`(최종 산출물 · 현재 단계 · 담당 · 바통 조건 · 다음 단계)를 넣는다(초안 단계 계획은 넣지 않는다). `active_stages_for`는 내 담당 진행 중 단계를 돌려준다(Phase 3 아침 데스크용).
- **기존 과제 전환**: `convert`가 트랙 기본 단계와 지금 과제 흐름 상태(완료 · 진행 · 대기 · 충돌)를 이어 받아 초안 계획을 만든다. 계획이 없는 과제는 종전 트랙 · 개요서 그대로다.
- **권한**: 새 `edit_project_plans`(팀장 · 팀원 기본 허용) — 계획 편집 · 의견 · 진행 표시 · AI 재정리. 확정은 `approve_gates`. 모든 경로가 과제 가시성(`ensure_visible`)을 먼저 본다. 코파일럿 `update_project_plan` 도구는 계획 탭으로 이동 + 「확인 후 AI 재정리」 버튼만 돌려준다(누르기 전에는 바뀌지 않음).
- **API**: `GET /api/projects/{id}/plan` · `GET …/plan/revisions/{v}` · `POST /api/projects/kickoff` · `POST …/plan/draft`(SSE: status → stage × N → done) · `POST …/plan/convert` · `PUT …/plan` · `POST …/plan/stages` · `PUT|DELETE …/plan/stages/{sid}` · `POST …/stages/{sid}/move` · `POST …/stages/{sid}/progress` · `POST …/plan/handoff` · `POST …/plan/comments` · `POST …/comments/{cid}/resolve` · `POST …/plan/ai-revise` · `POST …/plan/lock` · `GET /api/me/plan-stages`.
- **모의 LLM**: `PlanDraftLLM` 스키마를 알아 유형 · 무형 산출물별 3단계 초안을 주고, 의견이 있으면 「의견 반영 추가 검토」 단계를 넣는다.

## 3.0.0 · RD-AX 3.0 Phase 1: 전역 AI 코파일럿 · 속도 개편 (3-Tier 모델 · Fast 라우터 · Hot path 비동기 · Review-on-Gate)

Platform 3.0.0과 함께 배포한다. Connect 0.10.4 유지. 근거: `RD_AX_V3_REDESIGN_PROMPT.md` Phase 1, 팀장 결정(12/16~17) 「단순 질의 · 맥락은 팀 공용 API, 실제 작업은 개인 구독 모델」 · 「경량 모델 기본값은 저장소 값(gemini-3.8-flash · claude-haiku-5-5)」. 주 버전을 올린 이유: 라우터 과금 주체가 바뀌고(개인 구독 → 팀 공용 Fast), 요청 처리 순서(기억 갱신 비동기화)와 플로팅 비서 API 계약이 바뀐다.

- **3-Tier 모델 (`core/config.py`)**: `fast`(팀 공용 경량 모델 직통) · `balanced`(배경 작업 경로) · `deep`(주 모델, 개인 구독 우선). 새 설정 `FAST_GEMINI_MODEL` · `FAST_CLAUDE_MODEL` · `FAST_OPENAI_MODEL`(기본 `gemini-3.8-flash` · `claude-haiku-5-5` · 빈 값=안 씀) · `FAST_PROVIDER`(맨 앞 순서) · `ROUTER_TIER`(기본 fast) · `HOT_PATH_ASYNC`(기본 true) · `REVIEW_ON_GATE`(기본 true) · `COPILOT_ENABLED`(기본 true). 즉답 경로(`quick_routes`)도 이 순서를 쓴다.
- **LLM 계층 (`core/llm_clients.py`)**: `quick_text`(재시도 1회) · `fast_structured`(구조화 출력, Claude 는 `messages.parse`) · `stream_text`(SSE용 스트리밍, Claude `messages.stream` · Gemini `generate_content_stream`, 도구 호출 지원, 첫 조각 전 실패면 다음 경량 모델). balanced · deep 은 기존 개인 구독 체인 결과를 조각으로 흘린다. 모두 `billed_to=team, tier=fast` 사용량을 남긴다. `MockLLMClient`도 같은 메서드를 둔다(키워드 규칙으로 도구 호출).
- **Fast 라우터 (`core/router.py`)**: 의도 분류를 팀 공용 Fast 티어로 먼저 하고, 즉답 한도 초과(`QuickAsk.budget_reason`) · 키 없음 · 실패 · 타임아웃이면 종전 경로(개인 구독 → 개인 키 → 팀 공용 주 모델)로 넘긴다. 라우터 비용은 실행 이벤트(router)에 팀 공용으로 남는다. Phase 2 를 위한 `plan_gps_fn` 연결점을 두었다(지금은 비어 있음).
- **Hot path 비동기 (`core/engine.py` `_context_sidecar`)**: 첨부 Vision 기억 · 과제 기억 갱신 · 일정/할 일 의도 반영을 본 요청과 떼어 백그라운드로 돌린다(과제별 잠금으로 직렬화, 실패해도 본 요청에 영향 없음). `HOT_PATH_ASYNC=false`면 종전처럼 기다린다.
- **Review-on-Gate (`Engine.apply_review_on_gate`)**: 단일 에이전트 단발 작업(tier1_targeted, 하위 작업 1건)은 교차 모델 LLM 리뷰를 생략한다. Playbook · 다중 에이전트 · PPT · WBS · 사람 승인 게이트는 그대로 리뷰하고, 0토큰 규칙 검증은 항상 돈다.
- **전역 코파일럿 (새 `core/copilot.py`, `POST /api/copilot/chat` SSE · `GET /api/copilot/proactive`)**: 이벤트 `status` · `delta` · `client_action`(navigate · open_mail_draft · confirm_action · offer_command) · `background_job` · `done`(출처 · 후속 버튼 2~3개). 도구 8개 `navigate_to` · `search_workspace` · `draft_email` · `run_quick_research` · `generate_report_or_ppt` · `update_project_plan` · `manage_urgent_task` · `manage_bottleneck`. 모든 도구가 요청자 권한(과제 가시성 · `run_commands` · `view_milestones_meetings` · `report_bottlenecks` · `view_artifacts` · 팀장 전용 화면)을 따른다. 볼 수 없는 과제 맥락은 모델에 넘기지 않는다. 메일은 초안 모달만 열고(발송 없음), 긴급업무 등록 · 완료와 병목 보고 · 해소는 확인 버튼으로 돌려줘 사용자가 누를 때 기존 REST 엔드포인트가 실행된다. 심층 조사 · 보고서 · 계획 수정은 기존 과제 지시 경로(개인 구독 우선)로 넘기고 `background_job`으로 알린다. 즉답 한도 초과 · 키 없음 · 실패면 키워드 규칙으로 도구를 고른다. 비용은 즉답 한도(agent_id `quick_ask`, 메시지 「코파일럿」)에 함께 잡고, 비용 열람 권한이 없으면 응답에서 비용을 뺀다. 선제 제안은 기존 다음 작업 제안 엔진(180초 캐시)을 그대로 쓴다.
- **API 정리 (`core/api_server.py`)**: 과제 지시 본문을 `start_web_command`로, 긴급업무 취합을 `synthesize_urgent`로 분리해 코파일럿과 같은 경로를 쓴다(동작 변화 없음). `QuickAsk.record_usage(label=)` 추가.

## 2.12.0 · 팀 공용 키 즉답 경로 (조회 · 요약 · 위치 질문)

Platform 1.25.0과 함께 배포한다. Connect 0.10.4 유지. 근거: 팀장 결정(12/16) 「단순 질의 · 맥락 파악은 팀 공용 API, 맥락을 바탕으로 한 작업은 개인 구독 모델」, 2차 설정은 권고안 그대로(공용 경로 일일 5 USD · 활성 계정 전원 · 즉답은 조회 · 요약 · 위치 질문만).

- **경량 모델 즉답 (`core/llm_clients.py` `quick_routes` · `quick_answer` · `quick_text`)**: 서버 PC 의 팀 공용 키(`.env` · OS 환경변수)로 경량 모델만 부른다. 순서는 `BACKGROUND_PROVIDER`/`BACKGROUND_MODEL`(지정 시) → `gemini-3.8-flash` → `claude-haiku-5-5`. 개인 구독 · 개인 키 · 주 모델 대체(`_fallback_chain`)를 쓰지 않고, 재시도 없이 `QUICK_TIMEOUT_SECONDS`(기본 20초) 안에 끝나지 않으면 다음 경량 모델로만 넘긴다. 키가 없으면 즉답을 쓰지 않는다. `MockLLMClient`에도 같은 메서드를 두었다.
- **즉답 서비스 (새 `core/quick_ask.py`, `Engine.quick`)**: 규칙 분류로 조회 · 요약 · 위치 · 상태 질문만 즉답하고, 작성 · 변경 · 발송 · 실행 · 분석 요청과 200자 초과 · 애매한 문장은 `route="command"`로 돌려 기존 개인 구독 경로로 넘긴다. 근거는 요청자가 볼 수 있는 과제의 현황(단계 · 신호 · 최근 실행 · 병목), 볼 권한이 있을 때의 미완료 일정, 최근 AI 결과뿐이며 모델에는 「현황에 없는 것은 지어내지 않는다」를 지시한다.
- **일일 한도 (`QUICK_DAILY_LIMIT_USD`, 기본 5, 0 = 끔)**: 즉답 비용을 `execution_events`(agent_id `quick_ask`, billed_to `team`, project_id 없음)에 남기고 `Telemetry.today_cost_usd(agent_id=...)`로 따로 집계한다. 즉답 한도, 전체 `DAILY_COST_LIMIT_USD`, `TEAM_FALLBACK_DAILY_LIMIT_USD` 가운데 하나라도 넘으면 즉답하지 않고 개인 구독 경로로 넘긴다. 집계에 실패해도 즉답하지 않는다.
- **새 API `POST /api/me/quick-ask` (`core/api_server.py`)**: 활성 계정 전원. `{q, project_id?}`를 받아 `{route:"answer", answer, provider, model, elapsed_ms, cost_usd}` 또는 `{route:"command", reason}`. 볼 수 없는 과제를 지정하면 403, 비용 열람 권한이 없으면 `cost_usd`를 뺀다. 과제 실행과 같은 분당 요청 제한을 적용한다.
- **비서 말투 다듬기 연결 (`core/next_actions.py`)**: 정의되지 않은 `quick_text`를 찾느라 늘 기본 문구로 떨어지던 플로팅 비서 인사 다듬기가 즉답 한도 안에서 경량 모델을 쓰고 비용을 남긴다.

## 2.11.0 · 업무 시나리오 재검토 2차 묶음 (첨부 읽음 기록 · 전송 시도 중복 제거 · 목표 상태 완료 · PPT 대상 대조)

Platform 1.22.0과 함께 배포한다. Connect 0.10.4 유지.

- **아이디어방 첨부 읽음 기록 (`core/idea_room.py`)**: 의견 정리 때 파일별 `read`(글자 추출 성공 여부)를 남긴다. 정리 전 의견의 자료와 글자를 못 뽑은 문서는 초안 프롬프트에 「(내용 미확인·반영 금지)」로만 전달하고, 반영했다고 쓰지 말라는 지시를 더했다. 초안에 `excluded_files`를 기록하고, `GET /api/projects/{pid}/idea`에 `attachments`(notes · files · unread)와 초안별 `analyzed_after`를 준다. 다른 팀원의 개인 구독으로 정리하지 않는 기존 규칙은 그대로다.
- **전송 시도 중복 제거 (`core/ops_store.py` `client_requests`, `POST /api/projects/{pid}/photos`)**: `client_request_id`가 같으면(같은 사용자 · 같은 과제) 파일 · 활동 · Slack 알림을 다시 만들지 않고 첫 응답을 `duplicate=true`로 돌려준다. 처리 중 실패하면 선점을 풀어 다시 보낼 수 있고, 2분 넘게 멈춘 선점은 회수한다.
- **활동 출처 유지 (`core/api_server.py` `_web_note`)**: 모바일 메모 · 사진 · 슬라이드 메모가 팀 활동에 출처 'slack' 메시지로 한 건 더 남던 기록을 없앴다. 활동은 실제 입력 출처(모바일 · 웹)로 한 건만 남는다.
- **긴급업무 목표 상태 완료 (`core/urgent_tasks.py`, `adapters/slack_app.py`, `PATCH /api/urgent-tasks/{tid}/items/{iid}`)**: Slack 버튼 값에 목표 상태(`status`)를 싣고, 이미 그 상태면 아무것도 바꾸지 않는다(`unchanged=true`, Slack 카드 · 활동 · 감사 기록 생략). 이전 카드의 버튼은 문구(완료 · 취소)로 목표 상태를 판정한다. 취합 요약에 작성 시각을 넣고 `summary_at` · `summary_stale`(작성 이후 항목 상태 · 첨부 변경)을 준다.
- **PPT 부분 수정 대상 대조 (`core/engine.py` `check_ppt_target` · `PptTargetMismatch`, `POST /api/projects/{pid}/ppt/revise`)**: AI 호출 전에 PPT 유무, 실제 장 수, 요청 판본(`base_artifact_id`) · 장 제목(`slide_title`)을 대조해 다르면 409(reason: no_ppt · slide_missing · slide_moved · version_changed, `suggested_slide_no`)로 멈춘다. 찾지 못한 참조 파일이 있으면 조용히 빼지 않고 409(`attachment_missing`)로 멈춘다. 멈춘 요청은 판본 · 장 정보와 함께 메모로 보존한다. 수정이 끝나면 `changed_slides`를 준다.
- **슬라이드 메모 판본 대조 (`POST /api/projects/{pid}/slides/{n}/feedback`, `/api/projects/{pid}/artifacts`)**: 메모에 `artifact_id` · `slide_title`을 받아 원래 판본 기준으로 기록하고 `stale` · `suggested_slide_no`를 돌려준다. 산출물 묶음에 `deck_ref`와 직전 판본 대비 `changed_slides`를 준다.

## 2.10.0 · 업무 시나리오 재검토 1차 묶음 (자료 식별 · 인용 연결 · 헌장 충돌 판정 · 알림 기록 · 첨부 대조)

Platform 1.21.0과 함께 배포한다. Connect 0.10.4 유지.

- **Slack 자료 식별과 재전송 판별 (`core/slack_ingest.py`, `core/ax_store.py`, `core/ops_store.py`, `adapters/slack_bridge.py`)**: 파일마다 내용 지문(SHA-256)과 Slack 파일 ID를 `evidence_files`에 기록한다. 같은 파일 ID 또는 같은 내용이면 새 근거를 만들지 않고(`skipped`), 같은 이름 · 다른 내용이면 두 근거를 모두 남긴 뒤 `evidence_revisions`(pending · correction · separate)로 연결한다. `source_ref`에 지문 앞 12자리를 붙여 이름 충돌로 서로 가리지 않게 했다.
- **엑셀 수치와 읽은 범위 (`xlsx_excerpt`)**: `.xlsx`의 셀 값을 읽어(값과 단위가 다른 칸이면 합쳐서) 정량 값을 파일 내용에서 먼저 뽑고, 근거 메모에 「읽은 범위: 시트!A1:C12」 또는 「엑셀 값을 읽지 못함」을 남긴다. PDF · PPTX · DOCX도 본문 일부를 읽는다.
- **정정 결정 API와 인용 연결 (`POST /api/evidences/revisions/{id}`, `/api/evidences`, `/api/projects/{pid}/artifacts`)**: 근거 목록에 `superseded_by` · `corrects` · `revision`을, 요약에 `revision_pending`을 붙인다. 리서치 보고서는 팀 공유 자료(정정으로 대체된 값 제외)를 `<team_shared_data>`로 참고하고, 참고한 근거를 `evidence_citations`에 산출물과 연결한다(`agents/researcher/lead.py`, `agents/registry.py`). 산출물에는 `evidence_notices`(value_changed · new_after)를 계산해 준다.
- **헌장 동시 편집 판정 (`core/engine.py` `update_charter_tracked`, `PUT /api/projects/{pid}/charter`)**: 요청에 `base`(편집 시작 시점 값)가 있으면, 같은 항목이 그사이 다른 값으로 바뀌었고 내 값과도 다를 때만 409(`conflicts`: base · current · mine, `charter`)를 돌려준다. 서로 다른 항목의 수정은 모두 유지된다. `base`가 없으면 이전처럼 저장한다.
- **Slack 알림 기록과 재시도 (`core/notify_outbox.py`, `GET /api/projects/{pid}/notifications`, `POST /api/notifications/{id}/retry`)**: 헌장 · 승인 · 수정 요청 알림을 `notify_outbox`에 남기고 실제 결과(queued · sent · failed · skipped)를 기록한다. 헌장 응답의 `slack_notified`는 실제 전송 성공일 때만 참이고 `slack_delivery`를 함께 준다. 승인 응답은 전송 전이므로 `slack_notified=false`, `slack_delivery.status=queued`. 실패하면 `notify` 이벤트를 보낸다. 재시도는 같은 스레드에 알림 문구만 다시 보낸다.
- **메일 첨부 대조 (`core/mail_client.py`, `/api/me/mail/drafts/*`)**: 초안에 `attachment_summary`(collected · selected · sendable · blocked)와 첨부별 `sendable` · `reason`을 붙인다. 15MB 초과 · 없는 파일을 조용히 빼던 동작을 없애고 발송 · 임시보관함 저장을 409로 막는다. `PATCH`의 `attachment_ids`로 같은 `#긴급업무`에서 취합된 자료 안에서만 제외 · 교체하며 본문의 「세부 자료(N건)」 한 줄만 고친다. 발송 요청의 `expected_attachments`(확인 화면 목록)가 실제 목록과 다르면 보내지 않는다.

## 2.9.0 · 전역 플로팅 AI 비서(LLM 자연어 제안) · 이카운트 실연동 검증 · 주소록 동기화

Platform 1.20.0과 함께 배포한다. Connect 0.10.4 유지.

- **메뉴별 맥락 추측 & LLM 자연어 제안 (`core/next_actions.py`, `core/api_server.py`)**: `GET /api/me/next-actions?route=...`가 현재 메뉴·과제 맥락에 따라 후보를 가중치 정렬하고, 공용 경량 LLM(180초 캐시 · 실패 시 즉시 자연어 폴백)으로 비서가 직접 말하는 듯한 `greeting`과 `speech`를 반환한다. 메일이 필요한 제안에만 `needs_mail=true`를 부여한다.
- **이카운트 실제 IMAP/SMTP 로그인 검증 & 주소록 동기화 (`core/mail_client.py`, `core/api_server.py`)**:
  - `PUT /api/me/mail/account`가 기본값 `verify=true`로 실제 이카운트 IMAP(`993 SSL`)·SMTP(`465 SSL` / `587 STARTTLS` 자동 폴백) 로그인을 통과해야만 저장·`verified=true`로 인정한다(가짜 자격증명 저장 차단).
  - `mail_contacts` 테이블과 `GET /api/me/mail/contacts`, `POST /api/me/mail/contacts/sync`(IMAP 보낸편지함·받은편지함 최근 송수신 헤더 + 팀원 DB 자동 수집), `POST /api/me/mail/contacts/import`(CSV/vCard `.vcf` 가져오기)를 추가했다.

## 2.8.0 · AI 다음 작업 제안 엔진 · 팀장 PC 개인 업무 성향 메모리 · 이카운트 회사 메일 연동

Platform 1.19.0과 함께 배포한다. Connect 0.10.4 유지.

- **AI 다음 작업 제안 엔진 (`core/next_actions.py`, `core/api_server.py`)**:
  - DB 실사실 트리거(`#긴급업무` 취합/보고 메일, 지연·장기 병목 팔로업 메일, 승인 대기 게이트, `ACTIVE` 과제 Slack 공유 근거 동기화)에 직군·역할·개인 업무 성향 가중치 및 `[실행]`/`[무시]` 피드백 쿨다운을 결합해 상위 1~4건의 구체적 다음 작업을 추천한다(`GET /api/me/next-actions`, `POST /api/me/next-actions/feedback`).
- **팀장 PC 로컬 전용 개인 업무 성향 메모리 (`core/work_profiles.py`, `core/api_server.py`)**:
  - 팀장(`manage_users_permissions`) 전용으로 팀원별 객관적 업무 패턴(선호 채널 · 작업 리듬 · 강점 · 반복 병목 패턴 · 제안 가중치 · 팀장 코칭 메모 `lead_notes`)만 `data/blackboard.db`(`member_work_profiles`, `suggestion_feedback`)와 로컬 `workspace/_profiles/{email}.md`에 누적한다. 개인 성격 평가는 기록하지 않으며, 관리자 외 접근은 `403`으로 차단한다(`GET /api/admin/work-profiles`, `POST /api/admin/work-profiles/refresh`, `PUT /api/admin/work-profiles/{email}/notes`).
- **이카운트 회사 웹메일(IMAP/SMTP) 연동 & Human-in-the-Loop 발송 (`core/mail_client.py`, `core/config.py`, `core/api_server.py`)**:
  - 기본 서버를 이카운트 IMAP(`wmbox2.ecount.com:993` SSL) / SMTP(`wsmtp.ecount.com:465` SSL · `587` TLS)로 설정하고, 사용자 비밀번호는 기존 Fernet `Vault`로 암호화 저장해 응답·로그에 절대 평문 노출하지 않는다.
  - `#긴급업무` · 병목 · 과제 컨텍스트 또는 자유 지시문으로 첨부파일 포함 메일 초안을 자동 생성하고, 이카운트 `임시보관함(Drafts)` 저장(`POST /api/me/mail/drafts/{id}/save-imap`) 및 사용자 명시적 확인(`confirm_send=True`) 후 SMTP 발송(`POST /api/me/mail/drafts/{id}/send`)을 지원한다.

## 2.7.0 · Slack ↔ AX 3단계 원활한 동기화 (초대 팀원 자동 권한 · `#긴급업무` 루틴 · 정식 과제 자료 자동 흡수)

Platform 1.18.0과 함께 배포한다. Connect 0.10.3 유지.

- **Stage 1 · Slack 초대 팀원 대시보드 자동 권한 & 활동 출처 구분 (`core/ops_store.py`, `adapters/slack_app.py`, `core/api_server.py`)**:
  - 서버 기동 시 및 `member_joined_channel` / `team_join` 이벤트 수신 시 Slack 팀 채널 멤버의 이메일·Slack ID·표시 이름을 `users` 표에 자동 동기화(`auth_origin='slack_synced'`, 승인 대기 자동 활성화, 관리자 수동 비활성화 존중)하며 `POST /api/admin/slack/sync-members` 수동 동기화 API를 제공한다.
  - `team_activity_logs`에 `source`(`slack` · `dashboard` · `mobile` · `ai_engine`)와 `actor_email` 컬럼을 추가하고, 대시보드/모바일 주요 액션(`audit`)도 출처별로 기록해 `GET /api/team-pulse?source=...`에서 Slack 활동과 대시보드 활동을 명확히 구분한다.
- **Stage 2 · `#긴급업무` 경량 분배·취합 루틴 (`core/urgent_tasks.py`, `adapters/slack_app.py`, `core/daily_assistant.py`, `core/api_server.py`)**:
  - 전용 `#긴급업무` 채널(또는 `@봇 긴급업무:` / 대시보드 `[긴급업무 등록]`)에서 자연어 1줄 지시로 마감일과 담당자별 체크리스트를 자동 파싱·분배하고, Slack Block Kit 체크리스트 카드와 대시보드 진행률을 양방향 실시간 동기화한다.
  - `#긴급업무` 스레드에 올린 파일·사진을 `workspace/_urgent/{task_id}/`에 자동 취합하며, 1클릭 취합 요약(`POST /api/urgent-tasks/{id}/synthesize`), 달력(`/api/calendar/events`), 오늘 할 일 브리핑(`/api/me/daily-briefing` `P0_URGENT`)에 통합한다.
- **Stage 3 · 대형/정식 과제(`ACTIVE` · `IDEA`) Slack 공유 자료 → 근거 DB 자동 흡수 (`core/slack_ingest.py`, `adapters/slack_app.py`, `adapters/slack_bridge.py`)**:
  - 정식 과제 채널에서 봇 멘션 없이 공유된 논문 PDF · 데이터시트 · 파형 이미지 · PPT · 외부 기술 URL을 백그라운드로 수집해 Qdrant RAG · `ProjectMemory` · `research_evidences`(`sub_agent='slack_shared'`)에 중복 없이 자동 반영하고, 조용한 `📥` 리액션과 실시간 대시보드 알림을 보낸다.

## 2.6.1 · 내 PC AI 단계에 과제 연결

Platform 1.12.0과 함께 배포한다. 산출물 내용 · 프롬프트는 바뀌지 않았다.

- 개요서 갱신 · 정식 발의 · 아이디어방 정리 · 제안서 작성이 현재 과제를 표시해(`set_current_project`), 내 PC AI 단계 알림이 해당 과제 화면에 붙는다.

## 2.6.0 · 관리자 계정·접속 관제 · 로컬 DB/멀티모달 모니터링 · 공용 API 비용 관제 · 저활용 자동 진단

- **계정 허가제 강화 · 관리자 동적 지정 · PC/스마트폰 접속 세션 영구 추적 (`core/system_monitor.py`, `docs/ADMIN_ACCESS_AND_MONITORING.md`)**:
  - `user_access_sessions` SQLite 테이블로 한 번 허가(`active`)받은 팀원의 PC(`desktop`), 스마트폰(`mobile`), 태블릿(`tablet`) 접속 기기·마지막 접속 시각·누적 방문 수를 영구 기록하고 최근 10분 이내 실시간 온라인 인원(`online_now`) 및 Connect PC 연결 상태를 통합 집계한다(`GET /api/admin/monitor/users`).
  - 관리자 지정 3대 경로(`.env` `LEAD_EMAILS`, `POST /api/admin/users/{email}/designate-admin`, 호스트 `127.0.0.1` 직접 접속)를 제공하고 지정 관리자의 실수 강등·삭제를 방지한다.
- **내 컴퓨터 로컬 DB · 멀티모달 자산 · 벤치마크 통합 파이프라인 관제 (`GET /api/admin/monitor/overview`)**:
  - `blackboard.db` 바이트 용량 및 12개 핵심 테이블 레코드 수, `qdrant_local` 벡터 DB 용량·청크·검색 히트 수, `workspace/` 멀티모달 데이터 분포(`PDF`, `PPTX`, `PNG/JPG`, `회로도 SVG`, `웹 시뮬레이터 HTML`, `실험 셋팅 XLSX`, `Slack 기억 MD`, `공학 온톨로지 엔티티/관계`)와 벤치마크 점수 추이·에이전트 통과/반려 통계를 한 번에 점검한다.
- **AX 공용 API(`billed_to='team'`) 토큰 사용량 · 비용 · 일일 예산 소진율 정밀 관제 (`GET /api/admin/monitor/api-usage`)**:
  - 오늘 및 기간별 공용 API 입력·출력 토큰과 비용(USD), 일일 한도(`DAILY_COST_LIMIT_USD`) 대비 소진율·잔여 예산·차단 여부, 제공사(`claude`/`openai`/`gemini`)·모델·에이전트·과제별 비용 분해, 그리고 팀원 개인 구독으로 분산된 **토큰 분담률(`token_offload_ratio_pct`)**과 일별 시계열을 API 키 원문 노출 없이 제공한다.
- **시스템 저활용 영역 자동 진단 & 업데이트/패치 권고 (`GET /api/admin/monitor/underutilized`)**:
  - 미활용 에이전트, 그래픽 스튜디오(회로도/시뮬레이터/엑셀) 활용률, 검색 히트 0건인 죽은 RAG 문서 비율, 리뷰 고반려 단계, 승인 대기·미접속 팀원, 공용 API 일일 한도 80% 초과 경보 및 낮은 개인 구독 분담률을 자동 분석해 우선순위(`HIGH`/`MEDIUM`)별 구체적 패치·조치 권고안을 반환한다.

## 2.5.1 · 아이디어방 정리 인계 · 근거 등급 표기 · 개요서 진행 단계

Platform 1.11.0과 함께 배포한다.

- `ProjectMemory.build_context_block`이 `memory/idea_room.md`(아이디어방 최신 제안서 · 팀원 자유의견 정리, 2,500자)를 `<project_memory>`에 넣는다. 정식 발의 뒤 라우터 · 리서치 · 전문 에이전트 · 리뷰어가 아이디어방에서 구체화한 내용을 이어 받는다.
- 근거 등급 표기를 「Grade A」 대신 「A등급」으로 통일했다(리서치 리포트 근거 목록, 리서치 지시문, 지식·기준 관리 분류 설명).
- 개요서 갱신 진행 메시지를 단계별로 나눴다(자료 읽기 → 개인 PC AI 또는 AI 작성 → 저장). 개인 PC를 지정한 팀원에게는 PC 승인 안내를 보낸다.

## 2.5.0 · 재귀 개선 폐루프 · 벤치마크 자동 채점 · 실시간 의도 반영 & 개인 일정 비서

- **실시간 팀원 의도 반영 & 개인별 '오늘 할 일 / 일정 비서' (`core/daily_assistant.py`)**:
  - Slack 대화 및 대시보드 입력에서 한국어 자연어 날짜(`오늘`, `내일`, `모레`, `금요일`, `다음주 수요일`, `12/20`, `D-3`)와 액션·미팅 의도를 실시간 추출해 `milestones_and_meetings`에 담당자(`owner_email`)·마감일과 함께 자동 등록한다(`adapters/slack_app.py`, `core/engine.py`, `POST /api/me/intent/capture`).
  - 로그인한 팀원 기준으로 지연(`P0_OVERDUE`), 오늘 마감(`P1_TODAY`), 승인/판단 대기 게이트(`P1_GATE`), 담당·참여 과제 병목(`P2_BOTTLENECK`), 이번 주 예정 일정(`P3_UPCOMING`)을 우선순위 정렬해 JSON 및 한국어 브리핑 Markdown으로 제공한다(`GET /api/me/daily-briefing`).
- **재귀 개선 폐루프 & `ENGINE_BENCHMARK.md` 자동 채점 하네스 (`core/benchmark_harness.py`)**:
  - `docs/ENGINE_BENCHMARK.md`의 3단계 공학 평가 시나리오(누락 조건 역질문 → 10Wh/4W/80% 2.0h 설계·검산·시각화 → 5W 1.6h 변경)를 자동 실행하고 7개 항목 100점 만점으로 채점해 `workspace/_benchmarks/benchmark_*.json`에 누적 기록한다(`POST /api/admin/benchmark/run`, `GET /api/admin/benchmark/history`).
  - 반복 근거가 누적된 경험 규칙(`evidence_count >= 2`) 자동 승격 + RETRIEVAL 동의어 제안 자동 반영 + 개선 후 벤치마크 점수 검증까지 원클릭 폐루프 사이클로 실행한다(`POST /api/admin/recursive-improve`).

## 2.4.0 · 벡터 회로도·블록도 · 대화형 웹 시뮬레이터 · 실측값 입력형 실험 셋팅

- **벡터 회로도 · 시스템 블록도 자동 생성 (`core/engineering_studio.py`, `core/schemas.py`)**: 소자 제안·토폴로지 변경(예: 기존 Si Class-E 증폭기 → EPC2051 기반 GaN Half-Bridge) 시 `SchematicSpecLLM`으로부터 IEEE/IEC 전기 심볼·품번·정격·신호 배선·오실로스코프 프로브 포인트(`CH1 V_ds`, `CH2 V_gs`, `CH3 I_rf`, `NTC T_skin`)가 표기된 무손실 `.svg`와 PyMuPDF 기반 고해상도 `.png`를 자동 생성한다.
- **물리 기반 4분할 비교 그래프 & 오프라인 대화형 HTML5 웹 시뮬레이터**: `SimulationSpecLLM`을 바탕으로 ① 드레인 스위칭 파형 $V_{ds}(t)$ 및 피크 스트레스, ② 출력 전력($P_{out}$)별 변환 효율 곡선, ③ 소자 손실 분해(전도 / 스위칭·$C_{oss}$ / 게이트·데드타임), ④ 5분 연속 구동 시 소자 $T_j$ 및 피부 온도 응답을 4분할 `.png`로 생성하고, 브라우저 슬라이더로 주파수·전원·부하·`R_ds(on)`·`C_oss`·데드타임·열저항을 실시간 조절하며 CSV로 내보낼 수 있는 독립형 `.html` 시뮬레이터를 함께 생성한다.
- **실측값만 입력하면 자동 판정되는 실험환경 셋팅 워크북 (`.xlsx`)**: `LabSetupSpecLLM`으로 `1_실험환경_셋팅`(장비·프로브 연결표, 안전 인터락 차단 기준)과 `2_측정값_입력_자동판정`(연노랑 실측 입력 셀, `=AVERAGE`, `=STDEV.P`, `=IF(AND(...),"PASS","FAIL")` 조건부 서식 및 자동 막대 차트) 2개 시트 엑셀을 생성한다.
- **온톨로지 · PPT 시각 자산 · CSP 샌드박스 서빙 연동 (`agents/registry.py`, `core/engine.py`, `core/api_server.py`)**: 생성된 회로도의 토폴로지·부품·`REPLACES`/`REQUIRES`/`DRIVES` 관계를 `EngineeringGraphStore`에 자동 동기화하고, 회로도·시뮬레이션 `.png`를 `ppt_builder`의 `<available_visual_assets>`에 자동 포함하며, `/static/workspace/*.html`·`*.svg`를 엄격한 `Content-Security-Policy: sandbox allow-scripts` 헤더로 안전하게 서빙한다.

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
