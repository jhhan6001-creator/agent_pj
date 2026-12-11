# RD-AX v0.9 적용

## 운영 주소 `rd-ax.ziaco.dev` 업데이트

기존 운영 구성에서 이 주소는 Cloudflare Tunnel을 통해 사무실 Windows PC의 `127.0.0.1:8000`으로 연결됩니다. 배포 작업은 그 PC에서 진행합니다. [Cloudflare 연결 가이드](ziaco_dev_Cloudflare_연결_가이드.md)

1. v0.9 변경이 GitHub `main`에 병합된 상태에서 진행합니다. 사무실 PC의 RD-AX 폴더 위치를 작업 스케줄러의 `RD-AX-Core-24H` 작업에서 확인합니다. 해당 폴더에서 `scripts\stop_rd_ax_24h.bat`을 실행하고 종료를 확인한 뒤 백업합니다.
2. 운영 폴더가 `main`을 체크아웃한 Git 작업 폴더라면 `git pull --ff-only origin main`으로 갱신합니다. 최초 Git 배포라면 새 폴더에 저장소를 복제하고 기존 `.env`, `data`, `workspace`를 옮깁니다. `.env`가 별도 데이터 경로를 지정하는 경우 해당 경로를 유지합니다. 저장소에는 빌드된 `dashboard\dist`가 포함됩니다.
3. 새 폴더에 배포했다면 `py -3 -m venv .venv`로 가상환경을 만듭니다. 배포 폴더의 PowerShell에서 의존성과 DB를 갱신합니다. 기존 경로에 배포했으면 `Start-ScheduledTask -TaskName RD-AX-Core-24H`로 작업을 시작합니다. 새 경로에 배포했으면 `scripts\register_task_scheduler.ps1 -StartNow`로 작업 경로를 갱신합니다. 수동 운영에서는 `scripts\start_rd_ax_24h.bat`으로 시작합니다.

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe scripts\migrate_v09.py
   ```

4. PC에서 `Invoke-RestMethod http://127.0.0.1:8000/health`를 실행해 `version`이 `0.9.0`인지 확인합니다. 운영 주소로 로그인한 뒤 새로고침하여 사이드바에도 `v0.9.0`이 표시되는지 확인합니다.

### 이후 자동 배포

GitHub Actions는 `main`의 테스트와 대시보드 빌드가 통과한 커밋을 `production` 브랜치에 게시합니다. 저장소 내부 PR에 `auto-merge` 라벨을 붙이면 해당 커밋의 테스트가 통과했을 때 GitHub 병합 규칙에 따라 자동 병합을 시도합니다.

사무실 PC의 운영 Git 폴더에 v0.9를 처음 적용한 뒤, `RD-AX-Core-24H` 작업을 실행하는 Windows 사용자로 아래 명령을 한 번 실행합니다.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_production_deploy.ps1 -StartNow
```

`RD-AX-Production-Deploy` 작업은 사용자가 로그인한 동안 5분마다 `origin/production`을 확인합니다. 새 커밋이 있으면 로컬 변경 여부를 검사하고, 서비스를 정지하고 SQLite를 백업한 다음 Git 갱신·의존성 설치·마이그레이션·재시작을 수행합니다. 로컬 `/health`에서 운영 버전이 응답한 뒤 적용된 커밋을 기록합니다. 실패 내역은 `logs\production-deploy.log`에 남고, 다음 주기에 다시 확인합니다. 운영 주소와 Cloudflare 설정은 기존 구성을 사용합니다.

## Slack 앱 설정

1. **RD-AX-Lead → App Manifest**의 기존 설정을 내보내 보관합니다. 워크스페이스에서 추가로 사용 중인 명령이나 이벤트가 있으면 기존 설정과 병합합니다. [Slack 앱 관리](https://api.slack.com/apps)
2. [Slack Manifest](../config/slack_manifest.yaml)를 YAML 탭에 넣고 저장합니다. Slack이 새 범위 승인을 요청하면 **Install App → Reinstall to Workspace**에서 승인합니다.
3. Socket Mode의 앱 토큰에는 `connections:write` 범위가 필요합니다. `RD-AX-Lead`를 `#Easytem_AX`에 초대하고 채널 링크에 있는 채널 ID를 복사합니다.

## Core와 팀원 PC

1. Core의 기존 `.env`에 `SLACK_MAIN_CHANNEL_ID=C…`와 팀장의 `LEAD_SLACK_USER_IDS`를 설정합니다. 대시보드의 사용자 관리에서 팀원 이메일과 Slack 사용자 ID를 연결합니다.
2. Core를 실행하는 PC에서 의존성을 갱신하고 마이그레이션을 적용합니다. 기존 프로젝트가 있으면 DB를 먼저 백업합니다. 평소 실행 방식이 작업 스케줄러라면 그 방식을 사용해 재시작합니다.

   ```powershell
   python -m pip install -r requirements.txt
   python scripts/migrate_v09.py
   python scripts/migrate_v09.py --check
   python run.py --mode all
   ```

3. 각 팀원의 **내 AI 연결**에서 v0.9 워커 ZIP을 받아 압축을 풀고 ZIP 내 `requirements.txt`를 설치합니다. 기존에 로그인한 CLI를 최신 버전으로 갱신한 뒤, **내 AI 연결**에서 발급한 개인 토큰과 서버 주소로 워커를 실행합니다. Windows 기본 폴더는 `C:\Easytem_MyWork`이며 `EZTEM_WORK_ROOT` 또는 `--work-root`로 바꿀 수 있습니다.
4. 원격 PC를 쓰면 워커 호스트에서 `/ws/worker`와 `/api/worker/upload-dropzone`, `/api/worker/download-mirror`에 연결할 수 있어야 합니다. 세 경로는 서버가 워커 토큰으로 인증합니다. 파일 API는 연결된 Slack 사용자의 팀 채널 멤버십도 확인합니다. 기존 워커 호스트에 경로 제한이 있을 때만 파일 API 경로를 추가합니다.

## 기능 확인

| 확인 항목 | 실행과 기대 결과 |
| --- | --- |
| 스레드와 교차 모델 | 새 팀 채널 메시지가 대시보드 아이디어방에 표시됩니다. 앨리스가 `/spark <스레드 메시지 링크> 실험안 확장`을 실행하고 밥이 같은 스레드에 `@RD-AX-Lead 반론검토`를 입력하면 각자의 워커가 답하고 사용자·모델이 표시됩니다. |
| 정식 발의 | 등록된 팀장이 `@RD-AX-Lead 정식과제 발의`를 입력하거나 발화 카드에서 **정식 프로젝트 발의**를 누르면 동일 스레드에 과제 코드가 붙습니다. 버튼을 사용하면 트랙을 고를 수 있습니다. |
| 드롭존과 미러 | PDF를 `02_팀공유_드롭존\아이디어방`에 복사하면 새 스레드에 파일과 요약이 올라갑니다. 정식 과제는 `02_팀공유_드롭존\EZT-26-01_과제명`처럼 등록된 코드를 붙인 하위 폴더를 사용합니다. 다른 팀원의 `03_팀자료_미러`에 같은 파일이 읽기 전용으로 저장됩니다. 서버와 워커의 기본 파일 크기 한도는 각각 50MB입니다. |
| 반응·Canvas | 💡 요약 카드, 📌 검토 기준 후보, 🚨 현황판과 달력의 병목, 📝 스레드 링크 및 과제 화면의 Canvas를 확인합니다. Canvas는 활성화된 Slack 워크스페이스에서 사용할 수 있습니다. |
| 개인 작업과 공유 | Assistant에서 `내자료참고 "실험/결과.pdf" 팀 설계 기준과 비교해줘`처럼 `01_개인작업` 기준의 상대 경로를 지정합니다. 워커가 지정 파일을 읽어 선택한 모델로 분석합니다. Slack DM에서 결과를 확인하고 팀에 보낼 때만 **#Easytem_AX에 발화 카드 공유**를 누릅니다. |
| App Home | 본인 워커 상태, 모델 선택, 오늘 드롭존 건수, 최근 미러 파일, 참여한 스레드와 담당 항목이 표시됩니다. |

`/spark`에는 Slack이 현재 스레드를 전달하지 않으므로 스레드 메시지 링크를 받습니다. 스레드 안에서 봇을 직접 멘션하면 링크를 생략할 수 있습니다. Assistant도 Slack이 열린 스레드 정보를 넘기지 않으면 링크가 필요합니다. 스레드 토론 맥락은 앱이 수집한 메시지와 공유된 발화 카드로 구성됩니다.

Claude와 Gemini는 사용 가능한 텍스트 델타를 스트리밍합니다. Codex CLI는 완료된 메시지 단위로 출력을 제공합니다. Slack Streaming API가 실패하면 스레드 메시지로 결과를 전달합니다. 개인 파일 분석은 초안 전체를 만든 뒤 DM에 표시합니다.

RAG가 활성화되면 공유된 PDF, PPTX, Markdown, 텍스트와 지원되는 구조화 텍스트를 색인합니다. 그 외 공유 형식은 파일 정보를 색인합니다. `01_개인작업`은 드롭존 감시 범위 밖에 있으며 지정한 문서의 분석은 연결된 개인 구독 모델을 사용합니다.
