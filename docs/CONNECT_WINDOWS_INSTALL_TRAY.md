# RD-AX Connect — 독립 설치 파일 · 시스템 트레이 · 바로가기 명세

[공동 개발 기준서](../PROJECT_CONTEXT.md) · [Connect 화면 안](CONNECT_UX_PROPOSAL.md) · [공급자 연결 상태 계약안](CONNECT_PROVIDER_STATUS.md) · [개발 현황](DEVELOPMENT_STATUS.md)

- 작성: Antigravity, 2026-12-14 KST.
- 범위: 공동 기준서의 병렬 작업 분담 중 **Antigravity 담당("Windows 설치 · 트레이 · 바로가기 UX 설계")** 및 `docs/CONNECT_UX_PROPOSAL.md` 6장·`docs/CONNECT_PROVIDER_STATUS.md` 7장 Antigravity 합의 항목 확정 및 독립 `connect/` 패키지 구현.

---

## 1. 아키텍처 경계 원칙

1. **별도 설치 파일(`RD-AX-Connect-Setup.exe`) 기반 독립 PC 프로그램**:
   - 웹 대시보드는 가입 · 회사 로그인 · 관리자 승인 · 권한 판정 · Connect 설치 파일 배포의 출발점이다.
   - **웹에서 AI 구독을 직접 연결하지 않는다.** 개인 AI 인증(`Codex`, 향후 `Antigravity`·`Claude` 등)은 모두 팀원 PC의 Connect가 로컬에서 공식 CLI 상태만 점검하여 관리한다.
   - 기존 서버 호스팅 웹 연결(`core/hosted_cli.py`, `MyAiConnectionPage.tsx`) 및 레거시 `worker/`와 섞이지 않도록 저장소 루트의 독립 패키지 **`connect/`** 및 패키징 스크립트 **`connect/packaging/`** 에 분리했다.
2. **Codex Connect 본체(0.1~0.4)와의 결합 지점**:
   - 트레이 좌클릭 및 메뉴(`연결 상태 보기…` / `실행 승인 요청` / `Connect 설정 창 열기…`)는 `ConnectTrayController(on_open_window=...)` 콜백으로 Codex의 ③ 상태 창(`400×560`, 탭: `연결 상태 · 승인 · 기록 · 설정`)을 호출한다.
   - 설치 4/4 단계의 `[브라우저에서 등록]`은 대시보드의 기기 등록 경로(`/connect/register?code=K7Q-42M&device=...`)를 기본 브라우저로 연다.

---

## 2. 합의 확정 사항 (`CONNECT_UX_PROPOSAL.md` 6장 & `CONNECT_PROVIDER_STATUS.md` 7장)

| 항목 | 확정 내용 | 구현 파일 |
|---|---|---|
| **트레이 글리프 크기별 제작 (16·20·24·32px)** | 대시보드 hairline 모노크롬 글리프(`#E4E4E7`) + 우하단 다크 링(`#1C1C1F`) + 상태색 4종(`#10B981`, `#3B82F6`, `#F59E0B`, `#EF4444`) 및 끊김 점선 글리프(`#71717A`). 16·20·24·32px 4개 해상도를 단일 Windows `.ico`(PNG-in-ICO)와 `.svg`로 동시 생성 | [connect/icons.py](../connect/icons.py) |
| **바로가기 이름 및 자동 시작** | 바탕화면 바로가기: **`RD-AX 대시보드.url`** (기본 브라우저로 웹 대시보드 열기)<br>시작 메뉴(`%APPDATA%\Microsoft\Windows\Start Menu\Programs\RD-AX`): **`RD-AX Connect.lnk`**, **`RD-AX 대시보드.url`**<br>설치 경로: `%LOCALAPPDATA%\Programs\RD-AX Connect` (관리자 UAC 불필요)<br>자동 시작: `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (`RD-AX Connect`, `--background`, 사용자 선택형) | [connect/shortcuts.py](../connect/shortcuts.py) |
| **설치기 4단계 구성 및 기기 등록(⑥) 연결** | 단일 설치 파일(`RD-AX-Connect-Setup-<버전>.exe`, NSIS Unicode + PyInstaller + Authenticode `signtool.exe` 서명) + 4단계 등록 마법사(`1/4` 대시보드 주소·PC 표시명 확인 → `2/4` 파일·아이콘 설치 → `3/4` PC AI 도구 무호출 점검 → `4/4` `K7Q-42M` 짧은 코드 10분 유효, 자동 실행·바탕화면 바로가기 체크, `[브라우저에서 등록]`) | [connect/installer.py](../connect/installer.py), [connect/packaging/rdax_connect.nsi](../connect/packaging/rdax_connect.nsi), [connect/packaging/rdax_connect.spec](../connect/packaging/rdax_connect.spec), [connect/packaging/build_installer.ps1](../connect/packaging/build_installer.ps1) |
| **"다시 확인" 버튼 및 오류 안내 배치** | 상태 창 공급자 행 우측 끝에 높이 `28px` 보조 버튼(`[다시 확인]`)으로 고정 배치하고, 클릭 시 `ACTIVE_COOLDOWN_S = 60`초(1분 1회) 제한을 적용한다. 오류/안내 문구는 공급자 이름·배지 아래 둘째 줄(`12px`, `--tx2`)에 `worker/provider_status.py`의 `MESSAGES` 원문을 그대로 표시해 대시보드·Slack·Connect 문구를 통일한다 | [connect/tray.py](../connect/tray.py) |

---

## 3. 트레이 상태 합산 · 모션 · 개인정보 규칙

1. **상태 우선순위** (`resolve_tray_state`):
   - 서버 연결 끊김 · 사용자 일시 중지(`1시간` / `오늘` / `다시 켤 때까지`) · 계정 정지 → **`disconnected` (끊김, 점선 글리프)**
   - 실행 중인 작업(`running_jobs > 0`) → **`running` (작업 중, `#3B82F6` 2.4초 명도 호흡 `1.0 → 0.35 → 1.0`, 깜빡임 금지)**
   - 실행 승인 대기 · 로그인 필요/만료 · 사용 한도 80% 이상 → **`needs_action` (확인 필요, `#F59E0B`)**
   - 사용 가능 공급자 없이 지원 불가 계정/오류만 존재 → **`error` (오류, `#EF4444`)**
   - 허용·설치·로그인된 공급자 1개 이상 → **`connected` (연결됨, `#10B981`)**
2. **애니메이션 억제 (`SPI_GETCLIENTAREAANIMATION`)**:
   - Windows 설정의 "애니메이션 효과"가 꺼져 있으면 `windows_animations_enabled()`가 `False`를 반환하여 호흡 프레임 전환을 즉시 멈추고 고정 불투명도(`1.0`)로 그린다.
3. **개인정보 및 시크릿 비노출**:
   - `도움말과 진단 기록 내보내기`는 `provider_status.scrub()`을 거쳐 이메일·토큰을 제거한 진단 JSON만 저장하며, 인증 파일(`auth.json`, `.credentials.json`, `oauth_creds.json`, OS 키링)은 절대 열람하지 않는다.

---

## 4. 빌드 및 실행 방법

```powershell
# 1) 16·20·24·32px 트레이 아이콘(.ico/.svg) 생성 확인
powershell -ExecutionPolicy Bypass -File connect\packaging\build_installer.ps1 -IconsOnly

# 2) 독립 실행 파일(PyInstaller) + 단일 설치 파일(NSIS) + 코드 서명(SIGNTOOL_ARGS 설정 시) 빌드
powershell -ExecutionPolicy Bypass -File connect\packaging\build_installer.ps1 -DashboardUrl "https://rd-ax.ziaco.dev" -Version "0.5.0"

# 3) 개발 환경에서 4단계 설치/제거 및 트레이 테스트
.\.venv\Scripts\python.exe -m connect.installer --headless --json --dashboard "https://rd-ax.ziaco.dev"
.\.venv\Scripts\python.exe -m connect.tray --export-diag
```
