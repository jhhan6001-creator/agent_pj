# RD-AX Platform 변경 이력

## 1.0.2 · 대시보드 모션 계층

- 공통 모션 토큰과 클래스, 숫자 카운트업 훅을 추가했다([모션 기준](UI_MOTION.md)). hairline 톤은 유지하고 `prefers-reduced-motion`이면 모두 끈다.
- 시각화: KPI 카운트업, 진행 세그먼트 순차 채움과 진행 칸 띠, 24시간 블록·7일 스파크 성장, 완료율 막대 직각화, 달력 일정 등장·호버·미해소 병목 사선 흐름·오늘 표시.
- 반응: 좌측 메뉴 활성 선 이동, 모바일 하단 탭 선 이동, 화면 전환 페이드, 모달 등장, 토스트 등장·퇴장·남은 시간 선·눌러서 닫기, 로딩 자리표시, 키보드 초점선.
- 관리자 콘솔과 LLM 비용 차트는 Codex 1.3.0 작업과 충돌을 피하려고 바꾸지 않았다. 번호 1.0.2는 Codex 작업본(1.3.0)보다 낮으므로 병합 순서에 따라 통합 담당이 재배정한다.
- 이 빌드에는 아래 미배정 항목(Connect 0.4 준비, PR #25)의 코드도 함께 들어가지만 `CONNECT_STATUS_ENABLED` 기본 꺼짐이라 동작은 바뀌지 않는다.

## 미배정 · Connect 0.5 Windows 설치 · 트레이 · 바로가기 (Antigravity)

- 별도 설치형 Windows 클라이언트용 독립 패키지 `connect/` 및 패키징 스크립트(`connect/packaging/`)를 추가했다([설계 명세](CONNECT_WINDOWS_INSTALL_TRAY.md)). 웹 구독 연결(`core/hosted_cli.py`, `MyAiConnectionPage.tsx`)은 수정하지 않았다.
- 16·20·24·32px 다중 해상도 4상태(+오류) 트레이 아이콘(`.ico`/`.svg`, `connect/icons.py`), Win32 시스템 트레이·우클릭 메뉴·일시 중지(1시간/오늘/다시 켤 때까지)·1분 1회 `다시 확인`·이메일/토큰 마스킹 진단 내보내기(`connect/tray.py`)를 구현했다.
- 사용자 권한(`HKCU`, UAC 불필요) 자동 시작 토글 및 바탕화면 `'RD-AX 대시보드.url'`·시작 메뉴 `'RD-AX Connect.lnk'` 바로가기(`connect/shortcuts.py`), 4단계 설치·기기 등록 코드(`K7Q-42M`) 마법사(`connect/installer.py`), PyInstaller + NSIS 설치 파일 스크립트(`connect/packaging/rdax_connect.nsi`)를 구성했다.
- 버전 번호는 통합 담당(Codex)이 Connect 본체(0.1~0.5) 통합 시 배정한다.

## 미배정 · Connect 0.4 준비 (Claude Code)

- 팀원 PC용 공급자 연결 상태 점검 `worker/provider_status.py`를 추가한다. Codex·Claude Code·Antigravity·Gemini CLI의 설치, 버전, 로그인 상태, 공식 요금제·한도를 모델 호출 없이 확인한다. 인증 파일은 읽지 않고 이메일·토큰은 결과에 넣지 않는다. 계약안은 [CONNECT_PROVIDER_STATUS.md](CONNECT_PROVIDER_STATUS.md)다.
- 워커 ZIP에 포함되지만 eztem-worker와는 아직 연결하지 않았다. `--report`로 서버 보고 본문(`rdax.provider-status/0`)을 출력한다.
- 서버 뼈대 `core/connect_status.py`를 추가한다. 보고 수신(`POST /api/connect/provider-status`, 개인 워커 토큰), 본인 조회(`GET /api/me/connect/providers`), 관리자 조회(`GET /api/admin/connect/providers`, 사용자·권한 관리 권한)를 제공한다. 프로토콜은 변환 계층에서 바꾸며([ADR 006](adr/006-connect-status-adapter.md) 제안), `CONNECT_STATUS_ENABLED`가 꺼진 기본값에서는 모든 경로가 404이고 DB도 바뀌지 않는다. 대시보드 화면은 관리자 콘솔(Codex 1.3.0)과 함께 붙인다.
- 버전 번호는 통합 담당(Codex)이 1.3.0 작업본과 합칠 때 정한다.

## 1.0.1 · 분리 기준점

- 기존 Gemini 연결 실패 원인과 한국어 안내 표시를 포함한다.
- 버전 분리 도입으로 대시보드와 Slack에서 두 버전을 확인할 수 있다. 기존 상태 API의 version은 유지한다.
- Windows 실행 버전과 Gemini 실계정 확인은 대기 중이다.
