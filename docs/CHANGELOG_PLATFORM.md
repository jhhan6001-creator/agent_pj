# RD-AX Platform 변경 이력

## 1.7.0 · 개인 AI 운영 안정화

Connect 요청 복구, 기기별 대기 건수, 연결 테스트와 Slack 기술 제안 재시도, 실시간 이벤트 유실 시 재조회, 백업 복원 점검을 추가했다. 기존 워커는 폴더 연결 전용이다. 배포 전 [오프라인 전환 절차](adr/012-connect-recovery.md)를 진행한다.

## 1.6.0 · 내 AI 연결 간소화

기기별 AX 사용 선택, 관리자 Claude 권한, Slack 기술 제안, 과제에서 ChatGPT·Claude 웹으로 이어가기를 추가했다. 기존 서버 구독과 API 키, 수동 MCP 설정은 고급 설정으로 옮겼다.

## 1.5.0 · Connect 배포와 EASYTEM 웹 UI 통합

- Claude Code [PR #27](https://github.com/jhhan6001-creator/agent_pj/pull/27)의 웹 변경(1.0.3 제안)을 포함한다. 로고·폰트·상태색·PWA 아이콘과 모바일 시작 화면을 적용했다. [에셋](../assets/brand/README.md) · [모션](UI_MOTION.md)
- 가입 대기, 계정 정지, AI 미연결, 검색 결과 없음, 오프라인 안내에 일러스트를 연결했다. 내 AI 연결에서 서버 주소와 일회용 코드를 각각 복사할 수 있다.

- 1.0.2 모션 계층을 유지하고 PR 25 상태 수신부와 Windows 보고를 통합했다. CONNECT_STATUS_ENABLED 기본 꺼짐. 서버가 버전과 SHA-256을 확인한 설치 EXE 또는 소스 ZIP을 제공한다. [관리자 설정](CONNECT.md)

## 1.4.0 · AI 연결 현황

관리자에게 팀원별 서버 구독, PC 상태와 버전, 최근 확인·성공 시각을 표시한다. 개인별 Codex와 Gemini CLI 구독 사용을 제한할 수 있다. [관리 범위](adr/009-provider-status.md)

## 1.3.0 · 가입 승인 시험

- 관리자 모드의 팀원 · 권한 설정에 승인제와 가입 대기열을 추가했다. 기존 설치는 기본 꺼짐이다. 회사 로그인과 팀원 매핑 확인 후 활성화한다.
- 승인제에서 미등록 계정과 Slack ID를 제한하고 정지 시 기기와 MCP 인증을 회수한다. [운영 절차](CONNECT.md) · [설계 결정](adr/008-account-approval.md)

## 1.2.0 · PC 질문

- 내 AI 연결에서 온라인 Connect 0.2.0에 Codex 질문 한 건을 요청하고 대기 중 취소, 결과 조회와 삭제를 지원한다. 단일 프로세스용 시험판이다.

## 1.1.0 · Connect 기기 관리

- 내 AI 연결에서 Windows 설치, 코드 발급·취소, 기기 목록과 원격 해제를 제공한다. [설치 안내](CONNECT.md)
- 개인 구독을 끄면 대시보드와 Slack에서 계속 사용 중이라고 표시하던 문제를 수정했다. API 대체 비용 안내도 갱신했다.

## 1.0.2 · 대시보드 모션 계층

- 공통 모션 토큰과 클래스, 숫자 카운트업 훅을 추가했다([모션 기준](UI_MOTION.md)). hairline 톤은 유지하고 `prefers-reduced-motion`이면 모두 끈다.
- 시각화: KPI 카운트업, 진행 세그먼트 순차 채움과 진행 칸 띠, 24시간 블록·7일 스파크 성장, 완료율 막대 직각화, 달력 일정 등장·호버·미해소 병목 사선 흐름·오늘 표시.
- 반응: 좌측 메뉴 활성 선 이동, 모바일 하단 탭 선 이동, 화면 전환 페이드, 모달 등장, 토스트 등장·퇴장·남은 시간 선·눌러서 닫기, 로딩 자리표시, 키보드 초점선.
- 이 빌드에는 아래 상태 수신 항목(Connect 0.4 준비, PR #25)의 코드도 함께 들어가지만 `CONNECT_STATUS_ENABLED` 기본 꺼짐이라 동작은 바뀌지 않는다.

## 1.5.0 통합 · Connect 0.4 준비 (Claude Code)

- 팀원 PC용 공급자 연결 상태 점검 `worker/provider_status.py`를 추가한다. Codex·Claude Code·Antigravity·Gemini CLI의 설치, 버전, 로그인 상태, 공식 요금제·한도를 모델 호출 없이 확인한다. 인증 파일은 읽지 않고 이메일·토큰은 결과에 넣지 않는다. 계약안은 [CONNECT_PROVIDER_STATUS.md](CONNECT_PROVIDER_STATUS.md)다.
- 워커 ZIP에 포함되지만 eztem-worker와는 아직 연결하지 않았다. `--report`로 서버 보고 본문(`rdax.provider-status/0`)을 출력한다.
- 서버 뼈대 `core/connect_status.py`를 추가한다. 보고 수신(`POST /api/connect/provider-status`, 개인 워커 토큰), 본인 조회(`GET /api/me/connect/providers`), 관리자 조회(`GET /api/admin/connect/providers`, 사용자·권한 관리 권한)를 제공한다. 프로토콜은 변환 계층에서 바꾸며([ADR 006](adr/006-connect-status-adapter.md)), `CONNECT_STATUS_ENABLED`가 꺼진 기본값에서는 모든 경로가 404이고 DB도 바뀌지 않는다. 0.5에서 등록 PC 보고를 관리자 콘솔에 연결했다.

## 1.0.1 · 분리 기준점

- 기존 Gemini 연결 실패 원인과 한국어 안내 표시를 포함한다.
- 버전 분리 도입으로 대시보드와 Slack에서 두 버전을 확인할 수 있다. 기존 상태 API의 version은 유지한다.
- Windows 실행 버전과 Gemini 실계정 확인은 대기 중이다.
