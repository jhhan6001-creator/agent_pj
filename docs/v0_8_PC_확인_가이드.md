# v0.8 PC 확인 가이드 (개인 키 · 개인 구독 연결 · 새 화면)

v0.7 을 쓰고 계신 상태에서 옮기는 업데이트입니다. **DB 형식이 한 번 더 바뀌지만** 프로그램을 켜면 자동으로 백업한 뒤 바뀝니다.

## 무엇이 바뀌었나
| 바뀐 점 | 내용 |
|---|---|
| 이름 변경 | **탐색방 → 아이디어방**. 기존 탐색방은 자동으로 아이디어방이 됩니다. 새 과제 코드는 `EZT-26-03` 형식입니다 (기존 `EZ-2026-01` 코드는 그대로 둡니다). |
| 정식 프로젝트 발의 창 | 아이디어방 화면의 `정식 프로젝트 발의` → AI 가 쓴 초안(과제명·필요성·배경·근거·기술·부품·일정)을 **직접 고친 뒤** 코드·트랙을 정해 확정합니다. Slack 에서는 `@봇 정식과제 발의`(개요서+발의 버튼) / `@봇 요약`(지금까지 대화 요약). |
| 내 모델 설정 (개인 API 키) | 팀원이 각자 Claude/OpenAI/Gemini/OpenRouter 키를 등록하면, **그 사람이 시킨 작업은 그 사람 키로** 돌아갑니다. 키가 없거나 실패하면 팀 공용 키로 이어집니다. 키는 암호화해 저장하고 화면에는 끝 4자리만 보입니다. |
| 개인 구독 앱 연결 | Claude Pro·Google AI Pro·ChatGPT Plus 를 쓰는 팀원이 Claude Code / Claude Desktop / Gemini CLI / Antigravity / Codex 에 `https://mcp.ziaco.dev/mcp` 와 **개인 토큰**을 넣으면, 자기 구독으로 과제 개요서·산출물·지식창고를 읽고 결과를 대시보드와 Slack 에 바로 올립니다. 앱 없이도 과제 화면의 [내 AI용 컨텍스트 복사] / [외부 작업 결과 붙여넣기 & 커밋] 버튼으로 같은 일을 할 수 있습니다. |
| 새 현황 화면 | 둥근 카드 대신 얇은 선 표 형태. 숫자 칸(정식과제·아이디어방·판단대기)이나 에이전트·팀원 줄을 누르면 오른쪽에 자세히 보기 창이 열립니다. 트랙별 단계 막대, 에이전트 24시간 활동 칸, 팀원 7일 활동 막대가 추가됐습니다. |
| 점검 강화 | `doctor.py` 가 cloudflared 서비스, 대시보드 파일, 외부 주소(rd-ax / mcp)까지 확인합니다. |

## 옮기는 순서 (전과 같음)
1. 지금 폴더에서 `scripts\stop_rd_ax_24h.bat` 더블클릭.
2. GitHub 에서 새 ZIP 을 받아 새 폴더(예: `rd-ax-v08`)에 풀고, 옛 폴더의 `.env`, `data`, `workspace` 를 새 폴더로 복사.
3. 새 폴더 PowerShell:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python scripts/migrate_v08.py --new-key
   ```
   - 마지막 줄이 출력한 긴 문자열(예: `CREDENTIAL_MASTER_KEY=abc...=`)을 그대로 복사해 두세요.
4. 새 폴더의 `.env` 를 메모장으로 열어 맨 아래에 추가:
   ```
   CREDENTIAL_MASTER_KEY=(3번에서 복사한 값)
   TEAM_FALLBACK_DAILY_LIMIT_USD=0
   PROJECT_CODE_PREFIX=EZT
   PUBLIC_MCP_URL=
   ```
   - `CREDENTIAL_MASTER_KEY` 는 **한 번 정하면 바꾸지 마세요.** 바꾸면 팀원들이 등록한 개인 키를 못 읽어 다시 등록해야 합니다. `.env` 백업도 같이 보관하세요.
   - `TEAM_FALLBACK_DAILY_LIMIT_USD=5` 처럼 넣으면, 개인 키 없는 팀원이 팀 키로 하루 5달러를 넘게 쓰면 "내 모델 설정에서 키를 등록하세요" 안내와 함께 멈춥니다. `0` 은 제한 없음.
   - `PUBLIC_MCP_URL` 은 아래 "Cloudflare 에 mcp 주소 추가" 를 끝낸 뒤 `https://mcp.ziaco.dev/mcp` 로 채웁니다.
5. 테스트:
   ```powershell
   python scripts/migrate_v08.py --check
   python -m pytest
   ```
   - `--check` 에 `스키마 버전 8` 과 `! 아직 없는 테이블/컬럼` 줄이 나와도 정상입니다 (켜면 자동 적용).
   - 테스트는 `188 passed` (또는 `187 passed, 1 skipped`) 이면 정상.
6. `powershell -ExecutionPolicy Bypass -File scripts\register_task_scheduler.ps1 -StartNow`
7. 1~2분 뒤 http://localhost:8000/health 에 `"version":"0.8.0"`.
8. `python scripts/migrate_v08.py --check` 다시 실행 → `스키마 버전 9` 이고 `! 아직 없는 …` 줄이 없으면 DB 변경 완료. `data\backups\` 에 `…before_v0.8_…db` 백업이 생겼는지 확인.
9. 백업 작업 다시 등록: `powershell -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1`
10. `python scripts/doctor.py` 에 ❌ 가 없으면 끝. (Cloudflare mcp 주소를 아직 안 만들었으면 그 줄은 ⚠️ 로 나오는 게 정상)

## 팀원 등록 (개인 키를 쓰려면 꼭 필요)
Slack 에서 누가 시켰는지 알아야 그 사람 키를 쓸 수 있습니다.
- 대시보드 `관리자 모드 → 사용자` 에서 팀원마다 **이메일 + Slack ID(U0123…)** 를 넣어 저장하세요.
  Slack ID 는 Slack 에서 그 사람 프로필 → `⋮` → `멤버 ID 복사`.
- 팀장님 본인도 등록하세요. 이 PC 에서 직접 열면(`localhost`) `.env` 의 `LEAD_EMAILS` 첫 번째 이메일로 취급됩니다.

## Cloudflare 에 mcp 주소 추가 (팀원 개인 구독 앱용)
rd-ax.ziaco.dev 를 만들 때와 같은 터널에 주소를 하나 더 붙입니다.
1. Cloudflare → Zero Trust → **Networks → Tunnels** → 기존 터널 → **Edit → Published application routes(Public Hostname)** → **Add**.
2. Subdomain: `mcp`, Domain: `ziaco.dev`, Path: 비움, Service Type: **HTTP**, URL: **`127.0.0.1:8000`** → 저장.
3. **Access 로그인 벽을 mcp 주소에는 씌우지 마세요.** 개인 앱(Claude Code 등)은 Cloudflare 로그인 화면을 통과할 수 없고, 대신 팀원별 토큰으로 막습니다.
   - `RD-AX Command Center` 앱이 `rd-ax.ziaco.dev` 만 지정돼 있으면 따로 할 일 없음.
   - 혹시 `*.ziaco.dev` 처럼 전체에 걸었다면: Access → Applications → Add → Self-hosted, 도메인 `mcp.ziaco.dev`, Policy Action 을 **Bypass**, Include = **Everyone** 으로 하나 더 만드세요.
4. `.env` 에 `PUBLIC_MCP_URL=https://mcp.ziaco.dev/mcp` 저장 → `stop_rd_ax_24h.bat` 후 `register_task_scheduler.ps1 -StartNow` 로 다시 켜기.
5. 확인: 브라우저에서 https://mcp.ziaco.dev/mcp 를 열면 `{"error": "unauthorized", "detail": "X-User-Token 헤더가 없거나…"}` 글자가 나오면 정상입니다 (토큰 없이 열었으니 막히는 게 맞음) (Cloudflare 로그인 화면이 나오면 3번을 다시 보세요). `python scripts/doctor.py` 의 공개 MCP 줄도 ✅.

## 확인 방법 (순서대로)
1. **새 화면**: http://localhost:8000 → `Ctrl+F5`. 현황 홈이 얇은 선 표 형태인지, `정식과제` 숫자 칸을 누르면 오른쪽에 목록 창이 열리는지, 주소창에 `?inspect=active_projects` 가 붙는지. 에이전트 줄·팀원 줄을 눌러도 창이 열리는지.
2. **아이디어방 이름**: 왼쪽 메뉴에 `아이디어방 (n)` 으로 보이는지 (예전 탐색방이 여기로).
3. **웹에서 새 아이디어방**: 현황 홈 `새 아이디어방` → 제목·메모 입력 → 왼쪽 목록에 생기는지.
4. **정식 프로젝트 발의 창**: 아이디어방 화면 `정식 프로젝트 발의` → 초안 칸들이 채워져 있는지 → 과제명 한 글자 고치고 확정 → 코드가 `EZT-26-..` 로 붙고 왼쪽 `정식 과제` 로 옮겨지는지, Slack 채널에 알림이 오는지.
5. **Slack 트리거**: 아이디어방 채널에서 `@봇 요약` → 지금까지 대화 요약, `@봇 정식과제 발의` → 개요서와 발의 버튼.
6. **개인 키 (Track A)**: 왼쪽 `내 모델 설정` → Provider 고르고 키 붙여넣기 → `등록` → `연결 테스트` 가 성공인지. 화면에 끝 4자리만 보이는지.
   그다음 **등록한 팀원이** Slack 에서 작업을 시키고, `관리자 모드` 의 비용 표 `누구 키로 냈나` 에 그 사람 이메일 줄이 생기는지 (본인은 `내 모델 설정` 오른쪽 위 `오늘 내 키 사용` 금액이 올라감).
7. **개인 구독 연결 (Track B, Cloudflare mcp 주소 추가 후)**: `내 모델 설정 → 토큰 발급`(이름 예: `노트북 Claude Code`) → 아래 앱별 설정이 토큰 포함으로 바뀌면 `복사`.
   - Claude Code 라면 터미널에 그 한 줄 붙여넣기 → Claude Code 에서 "이지템 과제 목록 보여줘" → 과제가 나오는지.
   - "EZT-26-.. 과제 컨텍스트 읽고 회로 검토 메모 써서 commit_external_work 로 올려줘" → 대시보드 과제 화면 산출물과 Slack 스레드에 올라오는지.
   - 토큰은 발급 때 **한 번만** 보입니다. 잃어버리면 `폐기` 후 새로 발급.
8. **앱 없이 (웹 대체)**: 과제 화면 위쪽 `내 AI용 컨텍스트 복사` → ChatGPT/Gemini 웹에 붙여넣고 작업 → 결과를 `외부 작업 결과 붙여넣기 & 커밋` 에 붙여 저장 → 산출물에 생기는지.

## 문제가 생기면
- 화면이 예전 그대로: `Ctrl+F5`.
- `doctor.py` 의 `개인 키 암호화 키` 가 ❌: `.env` 의 `CREDENTIAL_MASTER_KEY` 가 잘못 복사됨 (44자, 끝이 `=`). 이미 키를 등록했다면 값을 바꾸지 말고, 처음이면 `migrate_v08.py --new-key` 값을 다시 넣으세요.
  (`.env` 에 안 넣고 켰다면 `data\secrets\credential_master.key` 파일을 자동으로 만들어 씁니다. `python scripts/migrate_v08.py --show-key` 로 그 값을 보고 `.env` 로 옮기면 됩니다.)
- 팀원 작업이 팀 키로만 잡힘: `관리자 모드 → 사용자` 에 그 사람 Slack ID 가 맞게 들어갔는지 확인.
- 개인 앱 연결이 401: 토큰 복사 누락 또는 폐기된 토큰. 403/로그인 화면: mcp 주소에 Access 가 걸려 있음 (위 Cloudflare 3번).
- 켜지지 않음: `logs\core_engine.log` 마지막 부분을 보내 주세요.
- DB 를 예전으로 되돌리기: `stop_rd_ax_24h.bat` 후 `data\backups\…before_v0.8_…db` 를 `data\blackboard.db` 로 복사(덮어쓰기)하고 옛 폴더에서 실행.
