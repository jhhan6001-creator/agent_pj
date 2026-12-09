# v0.4 PC 확인 가이드 (ZIP 기준)

v0.4 에서 새로 생긴 것:
- **웹 지휘통제실** `http://localhost:8000` : 전 과제 관제판 / 실시간 에이전트 흐름도 / 스펙·산출물 스튜디오 / AX 두뇌 & 비용
- 대시보드에서 **승인**하면 Slack 스레드에도 `🖥️ 팀장님이 지휘통제실에서 승인했습니다` 가 올라가고, Slack 에서 승인해도 대시보드에 바로 보임
- 팀 **경험 규칙 승격함**: 승인한 규칙이 다음 실행부터 모든 에이전트·리뷰어에게 자동으로 전달됨
- 모델별·일별 **API 비용 차트**
- 팀장님 **Antigravity App** 에서 쓸 수 있는 HTTP MCP 서버 5종 (토큰으로 보호, 이 PC 에서만 접속)

> 대시보드 화면은 미리 만들어 둔 파일(`dashboard\dist`)이 들어 있어서 **Node.js / npm 설치가 필요 없습니다.**

---

## 1. 새 버전 받기

1. 실행 중인 봇 창에서 **Ctrl + C** 를 눌러 끕니다.
2. GitHub 저장소 페이지 → **Code → Download ZIP** 으로 받아 **새 폴더**에 풉니다.
   (PR 이 아직 합쳐지기 전이면, PR 페이지 위쪽의 브랜치 이름 `claude/project-thread-dkvf8f` 를 눌러 그 화면에서 Code → Download ZIP)
3. 지금 쓰는 폴더에서 아래 3가지를 새 폴더로 **복사**합니다. (빠뜨리면 키·과제·지식창고가 사라진 것처럼 보입니다)
   - `.env` 파일
   - `data` 폴더
   - `workspace` 폴더

## 2. 설치와 자동 테스트

새 폴더에서 PowerShell 을 열고 한 줄씩 실행합니다. (지난번처럼 Python 3.12 를 쓰셔도 됩니다)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest
```

마지막 줄이 `79 passed, 1 skipped` (또는 `80 passed`) 이면 정상입니다.
이번에 웹 서버 부품(fastapi, uvicorn)이 새로 설치됩니다.

## 3. .env 에 추가할 줄

`.env` 를 메모장으로 열어 맨 아래에 붙여 넣고, **토큰은 아무 긴 문자열로 바꿔 주세요.** (예: `rdax-2026-팀장-아무거나-길게`)

```
# 팀장님 Antigravity 전용 MCP 토큰 (꼭 바꾸세요)
LEAD_MCP_TOKEN=rd-ax-lead-secret-change-me
# 지휘통제실 주소 포트 (http://localhost:8000)
DASHBOARD_PORT=8000
MCP_HOST=127.0.0.1
```

기존 `.env` 에 `MCP_TRANSPORT=stdio` 줄이 있으면 `MCP_TRANSPORT=auto` 로 바꿔 주세요.
(auto = 5번의 MCP 서버가 켜져 있으면 그쪽을 쓰고, 꺼져 있으면 예전처럼 알아서 실행)

## 4. 키 없이 지휘통제실 둘러보기 (모의 실행)

```powershell
python run.py --mode api --mock
```

1. 크롬에서 **http://localhost:8000** 을 엽니다.
2. `전 과제 관제판` 오른쪽 **지휘통제실 지시** 칸에
   - 과제 ID: `web_test`, 과제 이름: `RF 리프팅`
   - 지시 내용: `홈뷰티 RF 리프팅 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 8주`
   - **에이전트에게 지시** 를 누릅니다.
3. 몇 초 뒤 과제 카드가 생기고 **빨간 `팀장 판단 대기`** 배지가 보입니다. 카드를 누르면 `실시간 에이전트 흐름도` 로 갑니다.
   - Router → Researcher/Strategist → … → Reviewer → Human Gate 노드가 초록(통과)으로, Human Gate 는 빨강(승인 대기)으로 보이면 정상
   - 노드를 누르면 오른쪽에 SummaryCard 와 리뷰 기록이 나옵니다.
4. `스펙·산출물 스튜디오` 탭에서
   - `Spec Diff 매트릭스` 에 에이전트 예상 비용이 예산 2,000만 원과 비교되어 `OK` 로 표시
   - 아래 **✅ 승인 및 Slack 전송** 을 누르면 PPT 가 만들어지고, 잠시 뒤 `PPT 슬라이드 뷰어` 에 슬라이드가 보이고 **PPTX 다운로드** 가 켜집니다.
     (슬라이드 그림은 PowerPoint 로 이미지를 뽑을 수 있을 때 나옵니다. 안 되면 제목·불릿 텍스트로 대신 보여 줍니다)
5. `AX 두뇌 & 비용` 탭에서 규칙 입력칸에 `RF 전극 표면 온도는 42℃ 를 넘기지 않는다` (분류 HW) 를 쓰고 **제안** →
   **팀 영구 규칙으로 승격** 을 누르면 오른쪽 `팀 영구 규칙` 으로 옮겨집니다.
   모의 실행은 비용이 `$0` 으로 기록되고, 토큰 차트에만 막대가 보입니다.
6. 확인이 끝나면 PowerShell 창에서 **Ctrl + C** 로 끕니다.

## 5. 실제 사용: Slack + 지휘통제실 함께 켜기

```powershell
python run.py --mode all
```

- 화면에 `🖥️ 지휘통제실: http://localhost:8000  (+ Slack 연결)` 이 나오면 정상입니다. 이제 `--mode slack` 대신 이걸 쓰시면 됩니다.
- Slack 채널에서 봇을 멘션해 PoC 제안을 요청하면, 대시보드의 흐름도 노드가 **실시간으로** 파랗게 깜빡이며 움직입니다.
- 승인 버튼이 Slack 에 뜨면, Slack 대신 대시보드 `스펙·산출물 스튜디오` 의 **✅ 승인 및 Slack 전송** 을 눌러 보세요.
  - Slack 의 승인 버튼이 사라지고 `→ 🖥️ 지휘통제실에서 승인` 으로 바뀜
  - 스레드에 `🖥️ 팀장님이 지휘통제실에서 승인했습니다` → 진행 메시지 → `.pptx` 업로드
- 대시보드에서 PoC 헌장(예산 등)을 **수정 → 저장 + Slack 알림** 하면 그 스레드에 변경 내용이 올라갑니다.
- 새 Slack 권한은 필요 없습니다.

> **주의:** 대시보드에서 직접 보낸 지시(4번처럼)는 Slack 으로 가지 않고 대시보드에서만 보입니다.
> Slack 채널 과제는 Slack 에서 시작해 주세요.

## 6. (선택) 팀장님 Antigravity App 연결

Antigravity 에서 지식창고 검색, PPT 생성, 과제 현황 조회, 경험 규칙 제안을 직접 쓰고 싶을 때만 하시면 됩니다.

1. **PowerShell 창을 하나 더** 열고 (같은 폴더, `.\.venv\Scripts\Activate.ps1` 먼저) MCP 서버를 켭니다.
   **5번의 봇보다 먼저 켜 주세요.** (봇이 먼저 지식창고를 잡고 있으면 서버가 열지 못합니다)
   ```powershell
   python scripts/start_mcp_servers.py
   ```
   아래처럼 5줄이 모두 ✅ 이면 정상입니다. 이 창은 켜 둔 채로 둡니다.
   ```
   ✅ rd_rag         http://127.0.0.1:8001/mcp
   ✅ rd_ppt         http://127.0.0.1:8002/mcp
   ✅ rd_research    http://127.0.0.1:8003/mcp
   ✅ rd_compute     http://127.0.0.1:8004/mcp
   ✅ rd_blackboard  http://127.0.0.1:8005/mcp
   ```
2. 원래 창에서 `python run.py --mode all` 을 켭니다. 대시보드 오른쪽 위 회색 글씨에 `MCP auto` 가 보이고,
   봇이 자동으로 이 서버들을 씁니다.
3. Antigravity 설정 파일을 자동으로 만듭니다. (한 번만 하면 됩니다. 세 번째 PowerShell 창에서 `.\.venv\Scripts\Activate.ps1` 후 실행)
   ```powershell
   python scripts/start_mcp_servers.py --write-antigravity-config --global
   ```
   `C:\Users\<이름>\.gemini\config\mcp_config.json` 에 `rd_rag`, `rd_blackboard` 등 5개가 들어갑니다.
   원래 있던 다른 MCP 설정은 그대로 두고, 바꾸기 전 파일은 `mcp_config.json.bak` 으로 백업합니다.
   (`.env` 의 `LEAD_MCP_TOKEN` 이 그대로 들어가므로 토큰을 바꾸면 이 명령을 다시 실행하세요)
4. Antigravity 를 다시 시작하거나, 에이전트 패널의 `…` → **MCP Servers** → **Refresh** 를 누릅니다.
5. Antigravity 에이전트에게 이렇게 시켜 봅니다.
   - `rd_blackboard 로 지금 진행 중인 선행과제 목록 보여줘` → 과제 이름·단계·신호등이 나오면 성공
   - `rd_rag 로 "RF 전극 온도" 검색해줘` → 지식창고 검색 결과
   - `rd_blackboard 의 propose_learned_rule 로 hw 분야에 "전극 가장자리 열집중 주의" 규칙 제안해줘`
     → 대시보드 `AX 두뇌 & 비용` 탭 승격함에 나타나면 성공
6. 토큰이 틀리면 Antigravity 에 `401` 오류가 납니다. `.env` 의 `LEAD_MCP_TOKEN` 과 3번 명령을 다시 확인하세요.

> 명세서 예시는 `"url"` 이라고 되어 있지만, 현재 Antigravity 는 원격 MCP 주소를 `"serverUrl"` 로 받습니다.
> 자동 생성 파일은 `serverUrl` 로 만들어집니다. 직접 쓰실 때는 `.agents\mcp_config.example.json` 을 참고하세요.

## 7. 사내 자료 넣기(v0.3 기능)를 쓸 때

`scripts/ingest_company_kb.py` 는 지식창고를 직접 엽니다. **봇(5번)과 MCP 서버(6번) 창을 모두 Ctrl + C 로 끈 뒤** 실행하세요.

## 문제가 생기면

- `python -m pytest` 가 실패하면 마지막 20줄을 복사해 알려 주세요.
- `포트 8000 을 이미 다른 프로그램이 쓰고 있습니다` → 이미 켜 둔 창이 있는지 확인하거나 `python run.py --mode all --port 8010` 처럼 바꾸면 `http://localhost:8010` 으로 열립니다.
- 대시보드가 하얀 화면이거나 `dashboard/dist 가 없습니다` 가 나오면 ZIP 을 다시 받아 `dashboard\dist` 폴더가 있는지 확인해 주세요.
- MCP 서버 오류는 `data\logs\mcp_http_rag.log` 등 `mcp_http_*.log` 파일을 보내 주시면 원인 찾기가 빠릅니다.
