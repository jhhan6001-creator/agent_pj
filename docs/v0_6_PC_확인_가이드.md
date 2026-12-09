# v0.6 PC 확인 가이드 (ZIP 기준)

v0.6 에서 새로 생긴 것:
- **팀장/팀원 권한 분리**: 팀원은 API 비용, 관리자 모드, RAG 수정·삭제, 과제 지시·승인, 비공개 과제, 팀장 전용 산출물이 **화면에서 아예 안 보이고** 서버에서도 막힙니다.
  무엇을 열고 닫을지는 코드 수정 없이 **관리자 모드 → 팀원·권한 설정** 의 스위치로 바꿉니다.
- **운영 홈(첫 화면)**: 과제 흐름 5단계 바, Slack 팀원 활동판(누가 어느 채널에서 무엇을 했는지), 필요 미팅·작은 마일스톤(D-day).
- **산출물 라이브러리**: 회로·펌웨어·기구·테스트 리포트 등 세부 산출물 모아 보기, 민감한 내용을 뺀 **부분 공유 링크** 만들기.
- **관리자 모드**: RAG 지식창고 카테고리 맵(문서·청크 보기, 문장 고치기, 격리/삭제), API 비용, 팀원·권한 설정, 과제 비공개 지정.
- **새 MCP 서버 4개** (8006~8009): 산출물 정리, RAG 관리, 미팅·마일스톤, 실험 CSV → 테스트 리포트(그래프 포함) 자동 작성.
- 기존 `data\blackboard.db` 는 처음 켤 때 **자동으로 v0.6 형식으로 바뀌고**, 바꾸기 전에 `data\backups\` 에 **백업본이 자동으로** 만들어집니다.

> 대시보드 화면은 미리 만들어 둔 파일(`dashboard\dist`)이 들어 있어서 **Node.js / npm 설치가 필요 없습니다.**

---

## 1. 지금 돌고 있는 24시간 실행 끄기

새 폴더로 바꾸기 전에 반드시 끕니다. (안 끄면 옛 폴더가 `data` 를 계속 쓰고 있어서 복사가 꼬입니다)

1. **지금 쓰는(v0.5) 폴더**에서 `scripts\stop_rd_ax_24h.bat` 을 **더블클릭**합니다.
2. `RD-AX Core 24H - do not close` 검은 창이 저절로 닫히면 꺼진 것입니다. (1분 안쪽)
3. 확인: 크롬에서 http://localhost:8000/health 가 **안 열리면** 정상입니다.

## 2. 새 버전 받기

1. GitHub 저장소 페이지 → **Code → Download ZIP** 으로 받아 **새 폴더**에 풉니다.
   (PR 이 아직 합쳐지기 전이면, PR 페이지 위쪽의 브랜치 이름 `claude/project-thread-mbzjqa` 를 눌러 그 화면에서 Code → Download ZIP)
2. 새 폴더 이름 예: `C:\Users\user\Desktop\Dev\6.AI\2_Agent\rd-ax-v06`. **정한 뒤에는 옮기지 마세요.**
3. **옛 폴더에서 아래 3가지를 새 폴더로 복사**합니다. (빠뜨리면 키·과제·지식창고가 사라진 것처럼 보입니다)
   - `.env` 파일
   - `data` 폴더
   - `workspace` 폴더
   > 옛 폴더는 지우지 말고 며칠 그대로 두세요. 문제가 생기면 옛 폴더에서 `scripts\start_rd_ax_24h.bat` 만 누르면 v0.5 로 돌아갑니다.

## 3. 설치와 자동 테스트

새 폴더에서 PowerShell 을 열고 한 줄씩 실행합니다.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest
```

마지막 줄이 `115 passed` (또는 `114 passed, 1 skipped`) 이면 정상입니다.
(v0.6 은 테스트 리포트 그래프용 `matplotlib` 을 씁니다. `pip install` 줄을 꼭 실행하세요)

## 4. DB 자동 변환(마이그레이션) 확인

같은 창에서:

```powershell
python -m core.db_v6_migration
python -m core.db_v6_migration --check
```

- 첫 줄은 v0.6 형식으로 바꿉니다. (이미 바뀌었으면 아무것도 안 합니다. 켤 때도 자동으로 하므로 안 해도 되지만 눈으로 확인하는 용도)
- `--check` 결과에 `version: 6` 이 보이고, `rows:` 의 `projects` 숫자가 예전 과제 수와 같으면 정상입니다.
- `data\backups\blackboard_before_v0.6_날짜.db` 파일이 생겼는지 탐색기로 확인합니다. 이게 **변환 전 원본 백업**입니다.

## 5. .env 에 추가할 줄

`.env` 를 메모장으로 열어 맨 아래에 붙여 넣습니다.

```
# v0.6: 팀장/팀원 권한
# 이 PC 에서 localhost 로 열 때는 팀장(관리자 모드 포함)
LOCAL_DEV_ROLE=lead
# 매핑 표에 없는 Cloudflare 로그인 이메일은 팀원
DEFAULT_ROLE=member
# 팀장님 이메일 (Cloudflare 를 켠 뒤에 쓰입니다. 여러 개면 쉼표)
LEAD_EMAILS=팀장님이메일@회사.com
# 부분 공유 링크를 로그인 없이 열게 할지 (지금은 false 그대로)
PUBLIC_SHARE_LINKS=false
```

> 아직 Cloudflare 를 켜지 않았으니, 지금은 PC 에서 localhost 로 여는 사람 = 팀장으로 동작합니다.

## 6. 키 없이 화면 확인 (모의 실행)

```powershell
python scripts/supervisor.py --mock
```

1. 30초~1분 기다린 뒤 크롬에서 **http://localhost:8000/health** 를 엽니다.
   `"version":"0.6.0"` 과 `"mcp_ports_up":[8001,8002,8003,8004,8005,8006,8007,8008,8009]` (9개) 가 보이면 정상.
2. **http://localhost:8000** 을 엽니다. 첫 화면이 **운영 홈**이고, 오른쪽 위에 **팀장** 표시가 보이면 됩니다.
   - 위쪽 과제 흐름 바(과제 발의 → 리서치 → HW/FW/ME 검토 → 테스트 → 경영진 PPT)
   - 왼쪽 팀원 활동판, 오른쪽 필요 미팅·마일스톤 (처음에는 비어 있을 수 있습니다)
3. 메뉴의 **관리자 모드** → **RAG DB 맵·정화** 에서 `Qdrant 동기화` 를 누르면, 지금까지 넣은 사내 문서가 카테고리별로 보입니다.
4. **팀원 화면 미리보기**: 관리자 모드 → **팀원·권한 설정** → `팀원 화면 미리보기` 버튼.
   위에 주황색 띠가 생기고 **관리자 모드 메뉴가 사라지면** 정상입니다. (비용·승인 버튼·비공개 과제도 안 보임)
   띠의 `미리보기 끝내기` 로 돌아옵니다.
5. 확인했으면 PowerShell 창에서 **Ctrl + C** 로 끕니다.

## 7. 24시간 자동 실행을 새 폴더로 옮기기

작업 스케줄러에는 **옛 폴더 경로**가 들어 있어서, 새 폴더에서 한 번 다시 등록해야 합니다.
새 폴더의 PowerShell(가상환경 켠 상태)에서:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_task_scheduler.ps1 -StartNow
```

- `작업 스케줄러 등록 완료: RD-AX-Core-24H` 가 보이면 성공. (같은 이름이라 옛 등록을 자동으로 덮어씁니다)
- `RD-AX Core 24H - do not close (minimize)` 검은 창이 뜨면 **닫지 말고 최소화**.
- 1~2분 뒤 http://localhost:8000/health 에 `"version":"0.6.0"` 이 보이면 완료.
- 포트 확인:
  ```powershell
  netstat -ano | findstr LISTENING | findstr :800
  ```
  `127.0.0.1:8000` ~ `127.0.0.1:8009` 만 보이면 정상입니다.

## 8. Antigravity 설정 다시 만들기 (MCP 서버가 4개 늘었음)

```powershell
python scripts/start_mcp_servers.py --write-antigravity-config --global
```

Antigravity 를 껐다 켜면 `rd_artifact_curator`, `rd_rag_admin`, `rd_meeting_milestone`, `rd_lab_data` 가 추가로 보입니다.
(24시간 실행이 MCP 서버를 이미 켜 두었으므로, 이 명령은 설정 파일만 고치고 끝납니다)

시험 삼아 Antigravity 에게: *"rd_lab_data 로 workspace 안의 CSV 파일을 테스트 리포트로 만들어줘"* 라고 해 보세요.
`workspace\과제ID\reports\` 에 그래프(.png)와 리포트(.md)가 생기고, 산출물 라이브러리의 **테스트 리포트** 에 나타납니다.

## 9. Slack 팀원 활동판 켜기 (선택)

지금도 봇을 **멘션**하거나 승인 버튼을 누르면 활동판에 기록됩니다.
봇이 들어가 있는 채널의 **일반 대화**까지 기록하고, 이름·채널명을 예쁘게 보이려면 Slack 앱 설정에서 아래를 추가합니다.

1. https://api.slack.com/apps → 내 앱 → **OAuth & Permissions → Bot Token Scopes** 에 추가:
   `channels:history`, `channels:read`, `users:read`
2. **Event Subscriptions → Subscribe to bot events** 에 `message.channels` 추가 → Save.
3. 위쪽 노란 띠의 **reinstall your app** 을 눌러 다시 설치합니다. (Bot Token 은 보통 그대로지만, 바뀌면 `.env` 의 `SLACK_BOT_TOKEN` 을 새 값으로)
4. `scripts\stop_rd_ax_24h.bat` → `scripts\start_rd_ax_24h.bat` 로 다시 켭니다.

> 일반 대화 중 `TODO: 시제품 발주 12/20` 이나 `[ ] 지그 도면 출도 D-5` 처럼 쓰면 **작은 마일스톤으로 자동 등록**됩니다.
> 에이전트가 판단을 못 해 팀장 판단 대기로 멈추면 **필요 미팅**이 자동으로 생깁니다.

## 10. (Cloudflare 를 켠 뒤에) 팀원 권한 설정

Cloudflare 설정을 마친 뒤에 하면 됩니다. 지금은 건너뛰어도 됩니다.

1. 팀장님이 폰/노트북으로 `https://rd-ax.내도메인.com` 에 로그인 → 오른쪽 위에 **팀장** 표시가 보이는지 확인 (`LEAD_EMAILS` 덕분)
2. 관리자 모드 → **팀원·권한 설정** → 팀원 매핑에 팀원 이메일·이름·직군(회로/펌웨어/기구/기획)·Slack ID 를 추가.
3. 팀원이 로그인하면 팀원 화면만 보입니다. 어떤 항목을 팀원에게 열지는 같은 화면의 스위치로 바꾸고 **저장**하면, 접속 중인 화면에도 바로 반영됩니다.
4. 특정 과제를 팀원에게 숨기려면 같은 화면의 **과제 공개 범위**에서 `비공개` 로 바꿉니다.

## 자주 쓰는 동작

| 하고 싶은 것 | 방법 |
|---|---|
| 상태 보기 | `python scripts/supervisor.py --status` |
| 끄기 | `scripts\stop_rd_ax_24h.bat` 더블클릭 |
| 다시 켜기 | `scripts\start_rd_ax_24h.bat` 더블클릭 |
| 새 버전으로 바꾸기 | 1단계(끄기) → 2~3단계 → 7단계 |
| v0.5 로 되돌리기 | 끄기 → **옛 폴더**에서 `register_task_scheduler.ps1 -StartNow` 실행 |
| 바꾼 권한을 처음 상태로 | 끄기 → `data\permissions.json` 삭제 → 다시 켜기 |

## 문제 해결

| 증상 | 확인할 것 |
|---|---|
| `/health` 에 `mcp_ports_up` 이 9개가 안 됨 | `logs\mcp_gateway.log` 맨 아래 오류. `No module named matplotlib` 이면 3단계 `pip install -r requirements.txt` 다시 |
| 관리자 모드 메뉴가 안 보임 | 오른쪽 위가 `팀원` 이면 미리보기 중일 수 있음 → `미리보기 끝내기`. 아니면 `.env` 의 `LOCAL_DEV_ROLE=lead` 확인 |
| `권한이 없습니다` (403) | 지금 역할에서 꺼진 기능. 관리자 모드 → 팀원·권한 설정에서 스위치 확인 |
| 예전 과제가 안 보임 | `data` 폴더를 새 폴더로 복사했는지, `--check` 의 `projects` 숫자 확인 |
| DB 변환 중 오류 | 끄기 → `data\backups\blackboard_before_v0.6_날짜.db` 를 `data\blackboard.db` 로 이름 바꿔 덮어쓰기 → 오류 메시지를 알려 주세요 |
| 활동판에 Slack 일반 대화가 안 뜸 | 9단계 (`message.channels` 이벤트 + 재설치) |
