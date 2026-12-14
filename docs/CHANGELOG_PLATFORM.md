# RD-AX Platform 변경 이력

## 1.7.1 · 개인 구독 모델·추론 강도 선택

- 내 AI 연결에 OpenAI·Claude SVG 상태, 허용 모델 선택, Low·Medium·High 추론 강도 설정을 추가했다. 설정은 `worker_prefs`에 저장되고 `/api/me/ai-connection` 조회 및 `/api/me/connect/route` 수정으로 이어진다.
- Connect 작업과 PC 페이로드에 모델·강도를 전달한다. 실제 실행 이력과 에이전트 로그는 저장된 provider/model 이벤트가 있을 때만 같은 로고를 표시한다.
- Claude 웹은 사용자가 직접 모델·강도를 선택하고 질문을 보내는 승인 흐름을 유지한다. 화면 설정은 해당 선택을 요청 안내와 작업 기록에 전달한다.
- 첨부 UI/UX 명세는 1.7.0/0.7.0을 기준으로 적었지만, 실제 병합 기준은 Platform 1.6.1/Connect 0.6.0이었다. 이번 릴리스에서 Platform 1.7.1, Connect 0.7.0으로 올렸다.

## 1.6.1 · 대시보드 가독성

- 글자: 본문 14→15px, 보조 13→14px, 구역 제목 17px 굵게, 표 머리글 13px. 글자 크기 "크게"(17px)도 같은 비율로 커진다. 모바일 15px 고정 글자는 16px.
- 잘림: 말줄임(…)이 된 글자는 마우스를 올리거나 초점을 주면 전체 문장이 보인다(전역). 현황 홈에서 병목 태그가 과제명을 밀어내던 문제는 태그를 아래 줄로 내려 고쳤다.
- 상태: 색만이 아니라 모양으로 구분한다(● 정상 · ◆ 실행 중 · ▲ 주의 · ■ 승인 대기·오류 · ○ 대기·아이디어방). AI 분석 작업은 한글 이름과 "대기·실행 중·오류"로 표시하고, 24시간 동안 쉰 행은 빈 칸 대신 옅은 선 하나로 줄였다.
- 숫자 열 오른쪽 정렬과 고정폭 숫자, 긴 글 한 줄 70자·줄 간격 1.7, 표 행 마우스 올림 배경, 모바일 표의 카드형 표시, 아이콘 버튼 이름(aria-label).
- 가독성 에셋 팩: 과제 트랙 5종·직군 4종 아이콘, 첫 사용 안내 카드(현황 홈·모바일, 다시 보지 않기/다시 보기), 가입 승인 대기·로그인 화면 일러스트와 배경, Connect 설치 안내·승인 대기·병목 빈 화면 일러스트. [에셋](../assets/brand/README.md)
- 관리자 콘솔 비용 차트(R10)는 이번에 바꾸지 않았다.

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
