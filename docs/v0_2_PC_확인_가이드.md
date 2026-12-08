# v0.2 PC 확인 가이드 (Windows)

클라우드에서는 PowerPoint 를 실행할 수 없어서, 아래 항목은 팀장님 PC 에서 한 번 확인이 필요합니다.
v0.1 을 실행하던 방식(ZIP 다운로드) 그대로 따라 하시면 됩니다.

## 0. 준비 (처음 한 번)

1. GitHub 저장소 페이지에서 **Code → Download ZIP** 으로 새 버전을 받습니다.
2. 압축을 풀고, 기존 폴더에 있던 `.env` 파일을 새 폴더로 복사합니다.
3. 새 폴더에서 주소창에 `powershell` 을 입력해 창을 엽니다.
4. 아래를 한 줄씩 실행합니다. (v0.1 때 만든 가상환경이 있으면 1번은 건너뛰고 2번만)
   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
5. `.env` 맨 아래에 v0.2 항목이 없다면 `.env.example` 의 `# ==== v0.2` 아래 줄들을 복사해 붙여 넣습니다. (비워 두면 기본값)

> Slack 앱 권한에 `files:write` 가 이미 있으니 새로 설정할 것은 없습니다.

## 1. 키 없이 먼저 돌려보기 (약 1분)

```powershell
python run.py --mode cli --mock --once "RF 홈뷰티 디바이스 PoC 제안서 만들어줘. 예산 2000만원, 10주" --auto-approve
```
- 마지막에 `📎 PPT 생성 완료 (7장, ...)` 와 `.pptx` 경로가 나오면 성공입니다.
- **PowerPoint 확인 포인트:** 실행 중 PowerPoint 가 잠깐 뜨거나 백그라운드로 돌 수 있습니다. 결과 줄에 `이미지 검수 생략` 이라는 말이 **없으면** PowerPoint 로 슬라이드 이미지를 만든 것입니다.
- 만들어진 `.pptx` 를 열어 한글 글꼴(맑은 고딕), 표 색, 차트 한글이 깨지지 않는지 봐 주세요.

## 2. 실제 키로 문서 학습 확인

```powershell
python run.py --mode cli --project rf_test --ingest "C:\자료\논문.pdf"
```
- `등록: 논문.pdf · N페이지 · ... 임베딩 gemini:gemini-embedding-001` 이 나오면 성공입니다.
- PPTX 도 같은 방법으로 넣어 보세요. 방식이 `powerpoint` 로 나오면 PowerPoint 변환이 된 것입니다.

## 3. Slack 전체 흐름 (명세서 Step 6)

```powershell
python run.py --mode slack
```
1. 테스트 채널에 논문 PDF 를 올리면서 봇을 멘션합니다. 예: `@RD-AX-Lead 이 논문 기반으로 RF 디바이스 PoC 제안서 만들어줘`
2. 스레드에 `📚 첨부 문서 N페이지 멀티모달 분석 및 프로젝트 지식창고 등록 완료` 가 보이는지 확인합니다.
3. 리서치 → 전략 → 기획 → HW/FW/ME 진행 메시지 후 버튼이 나오면 **`✅ 승인 및 PPT 생성`** 을 누릅니다.
4. 스레드에 `.pptx` 파일이 올라오면 완료입니다.

## 문제가 생기면

| 증상 | 확인할 것 |
| --- | --- |
| `Storage folder ... is already accessed` | Slack 봇과 CLI 를 동시에 켜지 않았는지 (지식창고는 한 프로그램만 사용 가능) |
| PowerPoint 관련 오류 후 `libreoffice`/`none` 으로 진행 | PowerPoint 가 설치·정품 인증되어 있는지. 오류가 나도 PPT 파일은 만들어집니다 |
| `.pptx` 가 Slack 에 안 올라옴 | 스레드의 `파일 업로드 실패` 메시지와 Slack 앱의 `files:write` 권한 |
| MCP 서버 오류 | `data\logs\mcp_rag.log`, `data\logs\mcp_ppt.log` 내용을 보내 주세요 |
| 하위 프로세스 문제가 계속될 때 | `.env` 에 `MCP_TRANSPORT=inprocess` 를 넣으면 같은 프로그램 안에서 실행합니다 |

확인 결과(성공 여부, 오류 메시지, 만들어진 `.pptx`)를 알려 주시면 이어서 고치겠습니다.
