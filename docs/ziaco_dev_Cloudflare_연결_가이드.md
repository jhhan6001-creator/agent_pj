# ziaco.dev 로 지휘통제실 외부 접속 연결하기 (Cloudflare Tunnel + Access)

목표: 폰·팀원 PC 에서 **https://rd-ax.ziaco.dev** 를 열면, 허용한 이메일로 받은 PIN 을 넣은 사람만 지휘통제실에 들어오게 합니다.
회사 방화벽·공유기 설정은 건드리지 않습니다. PC 의 8000 번 포트는 계속 이 PC 안(127.0.0.1)에서만 열려 있고, Cloudflare 터널이 안전하게 연결해 줍니다.

> 준비: `ziaco.dev` 를 Cloudflare 에서 샀으면 이미 Cloudflare 에 연결돼 있어 DNS 설정은 따로 할 필요가 없습니다.
> `.dev` 도메인은 HTTPS 로만 열리는데, Cloudflare 가 인증서를 자동으로 붙여 주므로 신경 쓰지 않아도 됩니다.
> Cloudflare 화면 메뉴 이름은 가끔 바뀝니다. 아래 이름과 조금 달라도 비슷한 메뉴를 찾으면 됩니다.
> 24시간 실행(v0.62.1)이 켜져 있고 이 PC 에서 http://localhost:8000 이 열리는 상태에서 시작하세요.

정할 값 (이 가이드 전체에서 이대로 씁니다)
| 항목 | 값 |
|---|---|
| 접속 주소 | `rd-ax.ziaco.dev` |
| 터널 이름 | `rd-ax-office-pc` |
| Access 앱 이름 | `RD-AX Command Center` |

---

## 1. 로그인 벽 먼저 만들기 (Access) ★ 순서 중요

Cloudflare 는 **터널보다 로그인 벽을 먼저** 만들라고 권장합니다. 순서를 거꾸로 하면 몇 분 동안 아무나 들어올 수 있습니다.

1. https://one.dash.cloudflare.com 접속 (Zero Trust). 처음이면 팀 이름을 정하라고 나옵니다 → 예: `ziaco` 입력, **Free** 플랜 선택.
   - 이때 정한 이름이 **Team domain** 이 됩니다: `ziaco.cloudflareaccess.com` (4단계에서 씀)
2. **로그인 방법 켜기**: 왼쪽 **Settings → Authentication**(또는 **Integrations → Identity providers**) → **Login methods** 에서
   **One-time PIN** 이 없으면 **Add new → One-time PIN** 추가. (메일 서버 설정은 필요 없습니다. Cloudflare 가 PIN 메일을 보내 줍니다)
3. **앱 만들기**: 왼쪽 **Access → Applications → Add an application → Self-hosted**.
   - Application name: `RD-AX Command Center`
   - **Public hostname / Domain**: Subdomain `rd-ax`, Domain `ziaco.dev` 선택 (경로 칸은 비워 둠)
   - Session Duration: `24 hours` (하루 한 번 PIN 입력)
   - Login methods: **One-time PIN** 체크
4. **누가 들어올지 정책**: Policy name `RD Team Allowed`, Action **Allow**, Include → **Emails** → 팀장님·팀원 이메일을 한 줄에 하나씩.
5. 저장 → **Applications 목록에서 RD-AX Command Center → Configure(Edit) → Overview(Basic information)** 에서
   **Application Audience (AUD) Tag** 를 복사해 메모장에 붙여 둡니다. (4단계에서 씀)

## 2. 이 PC 에 cloudflared 설치 + 터널 만들기

1. **관리자 권한 PowerShell** (시작 메뉴 → PowerShell 우클릭 → 관리자 권한으로 실행):
   ```powershell
   winget install --id Cloudflare.cloudflared
   ```
2. Zero Trust 화면 왼쪽 **Networks → Tunnels**(또는 **Networks → Connectors → Cloudflare Tunnels**) → **Create a tunnel** → **Cloudflared**.
3. 이름 `rd-ax-office-pc` → Save.
4. 운영체제 **Windows** 를 고르면 `cloudflared.exe service install eyJ...` 로 시작하는 명령이 보입니다.
   **복사 → 관리자 권한 PowerShell 에 붙여 넣고 Enter.** (Windows 서비스로 설치되어 재부팅해도 혼자 켜집니다)
5. 화면 아래 **Connectors** 에 이 PC 가 **Connected / Healthy** 로 뜨면 **Next**.

## 3. 주소 연결 (Published application route)

터널 설정 다음 화면(나중에는 터널 → **Edit → Published application routes / Public Hostname** 탭)에서:
- Subdomain: `rd-ax`
- Domain: `ziaco.dev`
- Path: (비움)
- Service Type: **HTTP**, URL: **`127.0.0.1:8000`** (https 아님, localhost 대신 127.0.0.1)
- (있으면) **Additional application settings → Access → Protect with Access** 켜고 `RD-AX Command Center` 선택 — 이중 잠금
- **Save**. DNS 레코드(`rd-ax.ziaco.dev`)는 Cloudflare 가 자동으로 만듭니다.

## 4. .env 채우고 다시 켜기

PC 의 RD-AX 폴더에서 `.env` 를 메모장으로 열어 아래 줄을 찾아 값을 넣습니다 (없으면 맨 아래에 추가).

```
REQUIRE_CF_ACCESS=true
CF_ACCESS_TEAM_DOMAIN=ziaco.cloudflareaccess.com
CF_ACCESS_AUD=1단계-5에서-복사한-긴-문자열
PUBLIC_URL=https://rd-ax.ziaco.dev
# 처음 외부 접속 때 팀장 권한을 줄 이메일 (팀장님 이메일)
LEAD_EMAILS=팀장님이메일@회사.com
```

- `CF_ACCESS_TEAM_DOMAIN` 은 1단계에서 정한 팀 이름에 따라 다릅니다. Zero Trust → **Settings → Custom Pages**(또는 General) 의 **Team domain** 값을 그대로 쓰세요.
- `PUBLIC_URL` 을 넣으면 Slack 승인 메시지에 **🖥️ 지휘통제실에서 산출물·슬라이드 미리보기** 링크가 붙고, 부분 공유 링크도 전체 주소로 만들어집니다.

저장 후 `scripts\stop_rd_ax_24h.bat` 더블클릭 → 창이 닫히면 `scripts\start_rd_ax_24h.bat` 더블클릭.

## 5. 확인

1. **폰 LTE**(와이파이 끄고)로 https://rd-ax.ziaco.dev 접속.
2. Cloudflare 로그인 화면 → 허용한 이메일 입력 → 메일로 온 **6자리 PIN** 입력.
3. 지휘통제실이 열리고 오른쪽 위에 **👤 내 이메일**, 위쪽에 **🟢 실시간 연결됨** 이 보이면 성공.
4. 허용하지 않은 이메일로 해 보면 PIN 이 오지 않아야 정상입니다.
5. 팀장 이메일로 들어오면 **관리자 모드**가 보이고, 팀원 이메일은 안 보여야 합니다 (팀원 역할은 관리자 모드 → 팀원·권한 설정에서 등록).
6. PC 에서 `python scripts/doctor.py` → `Cloudflare Access` 관련 항목이 ✅ 인지 확인.
7. Slack 에서 PoC 를 하나 돌려 승인 메시지에 **지휘통제실 바로가기** 링크가 붙는지 확인.

## 팀원 추가 / 빼기
- 들어올 수 있는 사람: Zero Trust → Access → Applications → RD-AX Command Center → **Policies → RD Team Allowed** 에서 이메일 추가·삭제.
- 들어와서 할 수 있는 일(팀장/팀원): 지휘통제실 **관리자 모드 → 팀원·권한 설정**.

## 문제 해결
| 증상 | 확인할 것 |
|---|---|
| `rd-ax.ziaco.dev` 가 안 열림 (사이트에 연결할 수 없음) | 3단계 저장했는지, Zero Trust → Tunnels 에서 `rd-ax-office-pc` 가 **Healthy** 인지. PC 가 꺼져 있거나 절전이면 안 열립니다 |
| **502 / Bad gateway** | 본체가 꺼져 있음. PC 에서 http://localhost:8000/health 가 열리는지, `python scripts/supervisor.py --status` |
| PIN 메일이 안 옴 | 1단계 2번 One-time PIN 추가 여부, 4번 정책에 그 이메일이 있는지, 스팸함 |
| 로그인은 됐는데 `Cloudflare Access 로그인이 필요합니다`(403) | 1단계 앱 주소가 `rd-ax.ziaco.dev` 와 정확히 같은지, `.env` 의 `CF_ACCESS_TEAM_DOMAIN`·`CF_ACCESS_AUD` 오타 |
| 들어왔는데 관리자 모드가 없음 | `.env` 의 `LEAD_EMAILS` 에 로그인한 이메일이 정확히 있는지 → 끄고 다시 켜기 |
| 공유 링크를 외부인(로그인 없이)에게 주고 싶음 | `.env` `PUBLIC_SHARE_LINKS=true` + Access 에 `rd-ax.ziaco.dev/share/*` 경로를 **Bypass** 하는 앱을 따로 추가. 꼭 필요할 때만 |

참고: [Cloudflare Tunnel 만들기](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel) ·
[Self-hosted 앱 보호](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)
