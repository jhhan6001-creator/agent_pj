# 뷰티디바이스 선행연구팀 AI/AX 시스템 — v0.5 구현 명세서 (외부 배포 · 보안 · 24시간 무중단 구동)

> **대상 도구:** Claude Code (v0.1 ~ v0.4가 구축된 `rd-ax-core/` 프로젝트 루트에 두고 이어서 구현 지시)
> **선행 조건:** `v0.1` ~ `v0.4` 구현 완료 (FastAPI + React 지휘통제실 + HTTP MCP 5종)
> **운영 환경:** 사내 Windows 10/11 PC 24시간 상시 가동 (MS PowerPoint COM 원본 렌더링 유지)
> **핵심 목표:**
>
> 1. **Cloudflare Named Tunnel + Access(이메일 OTP)**로 사내 방화벽/공유기 설정 없이 안전한 HTTPS 외부 접속 구축
> 2. 외부 HTTPS/WSS 환경에 맞춰 React WebSocket 동적 전환 및 FastAPI/MCP 보안 격리 강화
> 3. PowerPoint COM(`pywin32`) 호환을 위해 **사용자 세션 기반 Watchdog 자동 복구기 + Windows 작업 스케줄러**로 24시간 무중단 환경 완성

---

## 1. v0.5 외부 배포 및 24시간 운영 아키텍처

```text
[외부 사용자 / 팀원 / 스마트폰]
       │  HTTPS / WSS (https://rd-ax.yourdomain.com)
       ▼
[Cloudflare Edge + Cloudflare Access (허용 이메일 OTP 로그인 벽)]
       │  ▲ (100% 아웃바운드 암호화 터널 / 사내 인바운드 포트 개방 0개)
=======│==│================================================================
[회사 Windows PC — 24시간 상시 구동 (퇴근 시 Win + L 화면 잠금 유지)]
  ├─ [Windows 서비스] cloudflared
  │        │  (127.0.0.1:8000 으로만 트래픽 전달)
  │        ▼
  ├─ [작업 스케줄러: 로그온 시 실행] scripts/supervisor.py (24시간 감시·자동복구)
  │    ├──▶ rd-ax-core (`run.py --mode all`) — FastAPI(127.0.0.1:8000) + Slack Bot
  │    └──▶ MCP 게이트웨이 (`start_mcp_servers.py`) — 127.0.0.1:8001~8005 (외부 차단)
  │
  └─ [MS PowerPoint COM] 사용자 데스크톱 세션에서 정상 동작 (원본 100% PNG 변환)
===========================================================================
```

---

## 2. 추가 및 수정 파일 구조

기존 `rd-ax-core/` 프로젝트에 아래 파일들을 추가·수정합니다.

```text
rd-ax-core/
├── core/
│   ├── api_server.py                 # [수정] /health 엔드포인트, Rate Limit, 127.0.0.1 고정
│   └── security.py                   # [신규] Cloudflare Access 헤더 검증 및 IP 기반 Rate Limiter
├── dashboard/src/api/
│   └── client.ts                     # [수정] HTTPS 환경에서 ws:// → wss:// 자동 전환
├── scripts/
│   ├── supervisor.py                 # [신규] MCP + Core 프로세스 감시, 헬스체크, 5초 자동 재시작
│   ├── start_rd_ax_24h.bat           # [신규] 작업 스케줄러 호출용 진입 배치 파일
│   └── register_task_scheduler.ps1   # [신규] Windows 작업 스케줄러 자동 등록 PowerShell 스크립트
└── logs/                             # (자동 생성) 일별 회전(Rotating) 실행 및 장애 복구 로그
```

---

## 3. 코드 수정 명세 (외부 HTTPS/WSS 및 보안 강화)

### 3.1 프론트엔드 WebSocket 동적 전환 (`dashboard/src/api/client.ts`)
* 기존 하드코딩된 `ws://localhost:8000/ws/events`를 제거하고, 현재 접속 프로토콜(`http:` / `https:`)과 호스트를 자동 감지하도록 수정합니다.
  ```typescript
  const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  export const WS_BASE_URL = `${wsProtocol}//${window.location.host}`;
  export const API_BASE_URL = ""; // 동일 출처(Same-Origin) 상대 경로 사용
  ```
* 연결이 끊어졌을 때(터널 재연결 또는 서버 재시작 시) 3초 간격으로 자동 재연결(Exponential Backoff)하는 로직을 추가합니다.
* 수정 후 `npm run build`를 실행해 `dashboard/dist`를 갱신합니다.

### 3.2 백엔드 보안 격리 및 헬스체크 (`core/security.py`, `core/api_server.py`)
1. **네트워크 바인딩 엄격 제한:**
   * `uvicorn` 실행 호스트를 반드시 `127.0.0.1` (포트 `8000`)로 고정합니다. (`cloudflared`가 같은 PC 내부에서 `127.0.0.1:8000`으로 연결하므로 `0.0.0.0` 개방 불필요)
   * 5개 MCP 서버(`8001~8005`)도 모두 `127.0.0.1` 고정 + `X-Lead-Token` 검증을 유지합니다.
2. **Cloudflare Access 사용자 식별 미들웨어 (`core/security.py`):**
   * `.env`에 `REQUIRE_CF_ACCESS=true` 설정 시, 모든 `/api/*` 요청에 Cloudflare가 주입하는 `Cf-Access-Authenticated-User-Email` 헤더 존재 여부를 검사합니다. (로컬 `127.0.0.1` 직접 테스트 시에는 우회 허용)
   * 인증된 이메일을 요청 컨텍스트에 기록하여, 대시보드에서 `[✅ 승인]` 시 Slack 알림에 `"🖥️ {email}님이 지휘통제실에서 승인했습니다"` 형태로 감사 로그를 남깁니다.
3. **경량 API Rate Limiting:**
   * 실수나 비정상 요청으로 인한 LLM API 과금 폭탄을 막기 위해, 과제 실행/재실행 엔드포인트(`POST /api/projects/*/gate/*` 등)에 분당 요청 제한(예: 10 req/min)을 적용합니다.
4. **헬스체크 엔드포인트 (`GET /health`):**
   * `{"status": "ok", "uptime_sec": ..., "slack_connected": true, "mcp_ports": [8001, 8002, 8003, 8004, 8005]}` 반환 (Watchdog 감시용).

---

## 4. 24시간 자동 복구 Watchdog & 작업 스케줄러 명세 (2안: PowerPoint COM 유지)

> **핵심 이유:** MS PowerPoint COM(`pywin32`)은 Windows 서비스(Session 0)에서 멈추므로, **사용자 로그인 세션에서 동작하는 작업 스케줄러 + Python Supervisor**로 24시간 무중단 복구를 구현합니다.

### 4.1 24시간 감시 및 자동 복구기 (`scripts/supervisor.py`)
* **관리 대상 프로세스 2종:**
  1. `mcp_gateway`: `python scripts/start_mcp_servers.py`
  2. `core_engine`: `python run.py --mode all`
* **핵심 동작 규칙:**
  1. 시작 시 `mcp_gateway`를 먼저 기동하고 3초 대기 후 `core_engine`을 기동한다.
  2. 10초 주기로 두 프로세스의 생존 여부(`poll()`)와 `http://127.0.0.1:8000/health` 응답(타임아웃 5초)을 점검한다.
  3. 프로세스가 종료되었거나 헬스체크가 3회 연속 실패하면 해당 프로세스를 종료 후 **5초 뒤 자동 재시작**한다.
  4. **PowerPoint 좀비 프로세스 정리:** PPT 렌더링 중 예외로 백그라운드에 남은 `POWERPNT.EXE`가 5분 이상 응답 없을 경우에만 정리하는 안전장치를 포함한다.
  5. 모든 기동·재시작·에러 내역은 `logs/supervisor.log`에 `RotatingFileHandler` (최대 10MB, 백업 5개)로 기록한다.

### 4.2 Windows 작업 스케줄러 자동 등록 (`scripts/register_task_scheduler.ps1`)
* 관리자 권한 PowerShell에서 1회 실행하면 아래 조건으로 Windows 작업 스케줄러(`RD-AX-Core-24H`)를 자동 등록하는 스크립트:
  * **트리거:** 현재 사용자 로그온 시 (`AtLogOn`)
  * **동작:** `scripts/start_rd_ax_24h.bat` 실행 (작업 디렉터리 = 프로젝트 루트)
  * **설정:**
    * `ExecutionTimeLimit`: 무제한 (`PT0S` — 기본값인 72시간 후 강제 종료 해제 필수!)
    * `RestartCount`: 3회, `RestartInterval`: 1분
    * `DisallowStartIfOnBatteries`: `$false`, `StopIfGoingOnBatteries`: `$false`

---

## 5. Cloudflare Named Tunnel + Access 세팅 가이드 (A안, 10분 완성)

> `cloudflared` 자체는 PowerPoint를 쓰지 않으므로 **Windows 서비스로 설치**하여 재부팅 시에도 자동 실행되게 합니다.

### 5.1 `cloudflared` 설치 및 Named Tunnel 연결
1. PowerShell에서 설치:
   ```powershell
   winget install --id Cloudflare.cloudflared
   ```
2. Cloudflare Zero Trust 대시보드([one.dash.cloudflare.com](https://one.dash.cloudflare.com)) 접속 (무료 플랜, 보유 도메인 연결 완료 상태):
   * **Networks → Tunnels → Create a tunnel** → **Cloudflared** 선택 → 이름 입력(예: `rd-ax-office-pc`).
   * 화면에 표시되는 Windows 설치 명령어(`cloudflared.exe service install <토큰>`)를 **관리자 권한 PowerShell**에서 실행.
3. **Public Hostname 매핑:**
   * Subdomain: `rd-ax` / Domain: `yourdomain.com`
   * Service Type: `HTTP` / URL: `127.0.0.1:8000`
   * Save tunnel 클릭.

### 5.2 Cloudflare Access (이메일 OTP 로그인 벽) 설정
1. Zero Trust 대시보드 → **Access → Applications → Add an application → Self-hosted** 선택.
2. Application name: `RD-AX Command Center`, Application domain: `rd-ax.yourdomain.com`.
3. **Policy 추가:**
   * Policy name: `RD Team Allowed` / Action: `Allow`
   * Include → `Emails` 선택 후 접속을 허용할 팀장님·팀원 이메일 주소 입력.
   * Authentication → **One-time PIN** 활성화 → 저장.

### 5.3 회사 Windows PC 24시간 운영 필수 체크
1. **절전 모드 해제:** `제어판 → 전원 옵션 → 전원 관리 옵션 설정 편집` → **디스플레이 끄기: 10분**, **컴퓨터를 절전 모드로 설정: 안 함**.
2. **퇴근 시 잠금:** 로그아웃하지 않고 **`Win + L`(화면 잠금)** 상태로 유지 (PowerPoint COM 및 작업 스케줄러 세션 유지).
3. **포트 격리 최종 확인:** PowerShell에서 `netstat -ano | findstr 800` 실행 시 `8000~8005` 모두 `127.0.0.1`로만 열려 있는지 확인.

---

## 6. Claude Code 구현 지시 체크리스트

Claude Code에게 본 문서를 읽힌 뒤 아래 순서대로 구현 및 검증을 진행하도록 지시하세요.

* [ ] **Step 1:** `dashboard/src/api/client.ts`의 WebSocket URL을 `ws://` / `wss://` 자동 전환 + 자동 재연결 로직으로 수정하고 `npm run build` 실행
* [ ] **Step 2:** `core/security.py` (Cloudflare Access 헤더 검증 + Rate Limiter) 구현 및 `core/api_server.py`에 `/health` 엔드포인트와 `127.0.0.1` 바인딩 고정 적용
* [ ] **Step 3:** `scripts/supervisor.py` (MCP + Core 24시간 감시·자동 재시작 + 로테이션 로그) 및 `scripts/start_rd_ax_24h.bat` 구현
* [ ] **Step 4:** `scripts/register_task_scheduler.ps1` 작성 (72시간 제한 해제 포함)
* [ ] **Step 5:** `scripts/supervisor.py` 로컬 실행 후 `http://127.0.0.1:8000/health` 응답 확인 및 프로세스 강제 종료 시 5초 내 자동 복구 테스트
* [ ] **Step 6:** Cloudflare Named Tunnel + Access 연결 후 스마트폰(모바일 데이터)에서 `https://rd-ax.yourdomain.com` 이메일 OTP 로그인 → 지휘통제실 WebSocket 실시간 동작 확인