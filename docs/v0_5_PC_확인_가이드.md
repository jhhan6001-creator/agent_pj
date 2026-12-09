# v0.5 PC 확인 가이드 (ZIP 기준)

v0.5 에서 새로 생긴 것:
- **24시간 자동 복구기(supervisor)**: MCP 서버와 본체를 함께 켜고 10초마다 살펴봅니다. 죽거나 응답이 없으면 **5초 뒤 자동으로 다시 켭니다.**
- **Windows 작업 스케줄러 자동 등록**: PC 에 로그인하면 알아서 켜집니다. (72시간 뒤 강제 종료되는 기본 설정도 해제)
- **Cloudflare Tunnel + Access**: 회사 방화벽·공유기 설정 없이 스마트폰·팀원 PC 에서 `https://rd-ax.내도메인.com` 으로 접속.
  허용한 이메일로 받은 일회용 PIN 을 넣어야만 들어올 수 있습니다.
- **보안 강화**: 지휘통제실(8000)과 MCP 서버(8001~8005)는 이 PC 안(127.0.0.1)에서만 열립니다.
  지시·승인은 1분에 10번까지만 받습니다(실수로 API 요금이 폭주하는 것 방지).
- 외부에서 **승인하면 Slack 에 `🖥️ 이메일님이 지휘통제실에서 승인했습니다`** 로 누가 승인했는지 남습니다.
- 대시보드가 끊겨도 3초 → 최대 30초 간격으로 **자동 재연결**합니다. 외부(https)에서는 자동으로 보안 연결(wss)을 씁니다.

> 대시보드 화면은 미리 만들어 둔 파일(`dashboard\dist`)이 들어 있어서 **Node.js / npm 설치가 필요 없습니다.**

---

## 1. 새 버전 받기

1. 실행 중인 봇·MCP 서버 창에서 모두 **Ctrl + C** 를 눌러 끕니다.
2. GitHub 저장소 페이지 → **Code → Download ZIP** 으로 받아 **새 폴더**에 풉니다.
   (PR 이 아직 합쳐지기 전이면, PR 페이지 위쪽의 브랜치 이름 `claude/project-thread-bjoh56` 을 눌러 그 화면에서 Code → Download ZIP.
   이 브랜치에는 v0.4 내용도 함께 들어 있습니다)
3. 24시간 돌릴 폴더이니 **위치를 정해 두고 옮기지 마세요.** (예: `C:\Users\user\Desktop\Dev\6.AI\2_Agent\rd-ax-v05`)
   작업 스케줄러에 폴더 경로가 저장되기 때문에, 나중에 옮기면 6단계를 다시 해야 합니다.
4. 지금 쓰는 폴더에서 아래 3가지를 새 폴더로 **복사**합니다. (빠뜨리면 키·과제·지식창고가 사라진 것처럼 보입니다)
   - `.env` 파일
   - `data` 폴더
   - `workspace` 폴더

## 2. 설치와 자동 테스트

새 폴더에서 PowerShell 을 열고 한 줄씩 실행합니다.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest
```

마지막 줄이 `96 passed` (또는 `95 passed, 1 skipped`) 이면 정상입니다.

## 3. .env 에 추가할 줄

`.env` 를 메모장으로 열어 맨 아래에 붙여 넣습니다.

```
# v0.5: 외부(터널) 접속은 Cloudflare Access 로그인한 사람만 허용
REQUIRE_CF_ACCESS=true
# 아래 두 줄은 7-5 단계에서 채웁니다 (비워 둬도 동작은 함)
CF_ACCESS_TEAM_DOMAIN=
CF_ACCESS_AUD=
# 지시·승인 요청 1분 최대 횟수
RATE_LIMIT_PER_MIN=10
```

- 기존 `.env` 에 `DASHBOARD_HOST=0.0.0.0` 이 있으면 지워도 되고 그냥 둬도 됩니다. (v0.5 부터는 무시되고 127.0.0.1 로 고정)
- `MCP_TRANSPORT` 줄은 `auto` 로 두세요. (supervisor 가 알아서 맞춥니다)

## 4. 키 없이 자동 복구 확인 (모의 실행)

```powershell
python scripts/supervisor.py --mock
```

1. 화면에 `▶ mcp_gateway 시작`, 3초쯤 뒤 `▶ core_engine 시작` 이 나옵니다. **30초 정도** 기다립니다.
2. 크롬에서 **http://localhost:8000/health** 를 엽니다. `"status":"ok"` 와 `"mcp_ports_up":[8001,8002,8003,8004,8005]` 가 보이면 정상.
   **http://localhost:8000** 도 열어서 지휘통제실이 v0.5 로 보이는지 확인합니다.
3. **자동 복구 시험**: PowerShell 창을 **하나 더** 열고 (같은 폴더, `.\.venv\Scripts\Activate.ps1` 먼저)
   ```powershell
   python scripts/supervisor.py --status
   ```
   `core_engine  PID 1234` 처럼 나온 번호로 본체를 강제로 죽입니다.
   ```powershell
   taskkill /PID 1234 /F
   ```
   첫 번째 창에 `⚠️ core_engine 종료됨 → 5초 뒤 재시작` → `🔄 core_engine 재시작 (1번째)` 가 나오면 성공입니다.
   15초쯤 뒤 `--status` 를 다시 치면 `재시작 1회` 로 보이고, /health 도 다시 열립니다.
4. 첫 번째 창에서 **Ctrl + C** 로 끕니다. (`=== supervisor 종료 ===` 가 나오면 MCP 서버까지 모두 꺼진 것)

> 이제부터는 `run.py` 와 `start_mcp_servers.py` 를 **따로 켜지 마세요.** supervisor 가 둘 다 켭니다. 따로 켜 두면 포트가 겹칩니다.

## 5. 실제 키로 한 번 켜 보기

```powershell
python scripts/supervisor.py
```

- 1분쯤 뒤 http://localhost:8000/health 에서 `"slack_connected": true` 이면 Slack 도 연결된 것입니다.
- Slack 에서 봇을 멘션해 평소처럼 한 번 써 봅니다.
- 화면 로그는 `logs` 폴더에도 남습니다: `supervisor.log`(감시 기록), `core_engine.log`(본체), `mcp_gateway.log`(MCP 서버)
- 확인했으면 **Ctrl + C** 로 끕니다. (다음 단계에서 자동 실행으로 바꿉니다)

## 6. 로그인하면 자동으로 켜지게 등록 (작업 스케줄러)

같은 PowerShell 창(프로젝트 폴더)에서:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_task_scheduler.ps1 -StartNow
```

- `작업 스케줄러 등록 완료: RD-AX-Core-24H` 와 `실행 시간 제한 : PT0S (PT0S = 무제한)` 이 보이면 성공.
- 곧 **`RD-AX Core 24H - do not close (minimize)`** 라는 검은 창이 하나 뜹니다. **닫지 말고 최소화**해 두세요.
- 1~2분 뒤 http://localhost:8000/health 가 열리면 완료.
- 확인: 시작 메뉴 → `작업 스케줄러` → 왼쪽 `작업 스케줄러 라이브러리` → `RD-AX-Core-24H` 가 보이고 상태가 `실행 중`.

자주 쓰는 동작:

| 하고 싶은 것 | 방법 |
|---|---|
| 상태 보기 | `python scripts/supervisor.py --status` |
| 끄기 | `scripts\stop_rd_ax_24h.bat` 더블클릭 (모든 프로세스 정상 종료) |
| 다시 켜기 | `scripts\start_rd_ax_24h.bat` 더블클릭, 또는 PowerShell 에서 `Start-ScheduledTask -TaskName RD-AX-Core-24H` |
| 새 버전으로 바꾸기 | 끄기 → 새 폴더 준비(1~2단계) → 새 폴더에서 6단계 명령 다시 실행 |
| 자동 실행 해제 | `powershell -ExecutionPolicy Bypass -File scripts\register_task_scheduler.ps1 -Unregister` |

## 7. Cloudflare Tunnel + Access (외부 접속)

> 준비물: Cloudflare 계정(무료)과 Cloudflare 에 연결된 내 도메인. 아래 `yourdomain.com` 은 실제 도메인으로 바꿔 읽으세요.

### 7-1. cloudflared 설치
**관리자 권한 PowerShell** (시작 메뉴에서 PowerShell 우클릭 → 관리자 권한으로 실행):
```powershell
winget install --id Cloudflare.cloudflared
```

### 7-2. 터널 만들기
1. https://one.dash.cloudflare.com 접속 → **Networks → Tunnels → Create a tunnel** → **Cloudflared** 선택.
2. 이름: `rd-ax-office-pc` → Save.
3. 운영체제 **Windows** 를 고르면 `cloudflared.exe service install eyJ...` 형태의 명령이 보입니다.
   복사해서 **관리자 권한 PowerShell** 에 붙여 넣고 실행합니다.
   (cloudflared 는 Windows 서비스로 설치되어 PC 를 재부팅해도 혼자 켜집니다)
4. 화면 아래 Connectors 에 내 PC 가 **Connected / Healthy** 로 뜨면 Next.

### 7-3. 주소 연결 (Public Hostname)
같은 화면(또는 터널 → Edit → **Public Hostname** 탭. 화면에 따라 `Published application routes` 라고 나올 수 있음)에서:
- Subdomain: `rd-ax` / Domain: `yourdomain.com`
- Service Type: **HTTP** / URL: **`127.0.0.1:8000`**
- **Save** (DNS 레코드는 Cloudflare 가 자동으로 만듭니다)

### 7-4. 로그인 벽 (Access + 이메일 PIN)
1. 왼쪽 메뉴 **Access → Applications → Add an application → Self-hosted**.
2. Application name: `RD-AX Command Center` / Domain: `rd-ax.yourdomain.com` (Subdomain `rd-ax`, Domain 선택).
3. Policy 추가: 이름 `RD Team Allowed`, Action **Allow**, Include → **Emails** → 팀장님·팀원 이메일을 입력.
4. 로그인 방법은 **One-time PIN** 을 켭니다. (Settings → Authentication → Login methods 에 One-time PIN 이 없으면 Add new 로 추가)
5. 저장.

### 7-5. (권장) 로그인 토큰 서명 검증 켜기
1. **Access → Applications → RD-AX Command Center → Configure(또는 Edit) → Overview** 에서 **Application Audience (AUD) Tag** 를 복사.
2. **Settings → Custom Pages** (또는 Settings → General) 의 **Team domain** 확인 (예: `myteam.cloudflareaccess.com`).
3. `.env` 에 채웁니다.
   ```
   CF_ACCESS_TEAM_DOMAIN=myteam.cloudflareaccess.com
   CF_ACCESS_AUD=복사한긴문자열
   ```
4. `scripts\stop_rd_ax_24h.bat` 더블클릭 → 끝나면 `scripts\start_rd_ax_24h.bat` 더블클릭 으로 다시 켭니다.

## 8. 24시간 운영 필수 설정

1. **절전 해제**: 제어판 → 전원 옵션 → 전원 관리 옵션 설정 편집 → 디스플레이 끄기 **10분**, 컴퓨터를 절전 모드로 설정 **안 함**.
2. **퇴근할 때는 로그아웃 말고 `Win + L`(화면 잠금)**. 로그아웃하면 PowerPoint 와 supervisor 가 같이 꺼집니다.
3. **재부팅되면 한 번 로그인**해야 다시 켜집니다. (cloudflared 는 혼자 켜지지만 본체는 로그인 시 시작)
   Windows 업데이트 자동 재시작이 걱정되면: 설정 → Windows 업데이트 → 고급 옵션 → **사용 시간**을 넓게 잡아 두세요.
4. **포트 확인**: PowerShell 에서
   ```powershell
   netstat -ano | findstr LISTENING | findstr :800
   ```
   `127.0.0.1:8000` ~ `127.0.0.1:8005` 만 보이고 `0.0.0.0:800x` 가 **없으면** 정상입니다.

## 9. 스마트폰으로 최종 확인

1. 스마트폰 **와이파이를 끄고 모바일 데이터**로 `https://rd-ax.yourdomain.com` 접속.
2. Cloudflare 로그인 화면 → 허용한 이메일 입력 → 메일로 온 **6자리 PIN** 입력.
3. 지휘통제실이 열리고, 오른쪽 위에 **👤 내 이메일** 과 초록색 **실시간** 이 보이면 성공. (허용 안 한 이메일은 PIN 이 오지 않습니다)
4. 승인 대기 과제가 있으면 스튜디오 탭에서 **✅ 승인** → Slack 스레드에 `🖥️ 내이메일님이 지휘통제실에서 승인했습니다` 가 올라오면 감사 로그까지 완료.
5. PC 쪽에서 `taskkill` 로 본체를 죽여 보면(4-3 단계처럼), 폰 화면이 잠깐 `재연결 중` 으로 바뀌었다가 1분 안에 다시 `실시간` 으로 돌아옵니다.

## 문제 해결

| 증상 | 확인할 것 |
|---|---|
| `supervisor 가 이미 실행 중입니다` | 이미 작업 스케줄러로 켜져 있는 것. `--status` 로 확인 |
| 폰에서 `Cloudflare Access 로그인이 필요합니다` (403) | 7-4 의 Access 애플리케이션 주소가 터널 주소와 정확히 같은지 확인 |
| 폰에서 502 / Bad gateway | PC 쪽 본체가 꺼져 있음. `--status` 와 `logs\core_engine.log` 확인 |
| `요청이 너무 많습니다` (429) | 1분 기다리면 풀립니다. 자주 걸리면 `.env` 의 `RATE_LIMIT_PER_MIN` 을 늘리기 |
| 계속 `재시작` 이 반복됨 | `logs\core_engine.log` 맨 아래 오류를 보고 알려 주세요 (키 오류, 포트 사용 중 등) |
| 대시보드에 "세션이 만료" 안내 | 새로고침(F5) 후 다시 PIN 로그인 |
| 작업 스케줄러 창이 안 뜸 | 작업 스케줄러 → RD-AX-Core-24H → 마지막 실행 결과, `logs\start_rd_ax_24h.log` 확인 |
