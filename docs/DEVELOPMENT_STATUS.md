# RD-AX 개발 현황과 인수인계

[공동 개발 기준서](../PROJECT_CONTEXT.md) · [버전 원본](../core/versions.toml) · [분리 전 점검 기록](STATUS_2026-12-13.md)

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

## 다음 확인 순서

- [ ] 도구별 새 세션에서 공통 기준서와 현황을 읽었는지 확인한다. 자동 로딩이 안 되면 두 문서를 직접 지정한다.
- [ ] 배포 후 Windows 서버의 /health 빌드와 production 커밋을 대조한다. 대시보드와 Slack 봇 멘션 ‘버전’ 결과도 비교한다.
- [ ] 개인용 Antigravity와 기업용 Gemini CLI를 구분하고 구독 비활성화 표시 및 유료 대체 경로를 확인한다.
- [ ] [연구 과제와 부분 수정](v1_0_PC_확인_가이드.md)을 실사용 시 확인한다. 사용자 결정으로 [정량 벤치마크](ENGINE_BENCHMARK.md)는 추후로 보류한다.

## 갱신 양식

날짜·작업자 / 브랜치·기준 SHA / 변경 영역·버전 / 완료 내용 / 검사 명령·환경·결과 / 실사용 및 배포 단계 / 남은 작업과 주의사항. 완료한 장기 이력은 변경 기록으로 옮기고 열린 항목은 유지한다.
