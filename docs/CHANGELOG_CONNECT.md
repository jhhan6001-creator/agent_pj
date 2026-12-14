# RD-AX Connect 변경 이력

## 0.10.1 · 자동 설치와 Windows 호환성

- 서버에 새 Connect 버전이 게시되면 15초 연결 확인 주기에 감지하고, AI 요청이 없는 때 내려받아 설치한다. 자동 설치를 끄거나 **업데이트 확인**으로 바로 확인할 수 있다.
- Windows 기본 C# 5 컴파일러에서 소스 설치가 실패하던 구문을 수정했다. 파일의 해시·크기·버전을 점검하고, 새 앱이 등록 정보를 읽고 창을 초기화한 뒤 준비를 알린다. 준비에 실패하면 기존 실행 파일을 복원한다.
- 창과 트레이에 새 아이콘을 적용했다. 연결 상태, GPT·Claude 요청, 대시보드와 업데이트 상태를 한 화면에서 확인한다.

## 0.10.0 · 업데이트 확인 결과 표시 · GPT 기기 코드 로그인 · 계정 · 요금제 · 자동 응답 확인

- 「업데이트 확인」: 트레이 메뉴에서 눌러도 창을 앞으로 띄우고, 결과(「최신 버전입니다 · vX」, 업데이트 미룸, 실패 이유)를 창과 트레이 알림에 함께 보여 준다. 15초 주기 확인 중이면 끝날 때까지(최대 15초) 기다렸다 진행하고, 그래도 바쁘면 알림으로 알린다. PC 등록 전이면 연결 방법을 알린다. 결과 문구는 10분 동안 주기 확인이 지우지 않는다. 서버가 최신 버전 정보를 주지 않으면 그렇다고 표시한다(이전에는 「최신 버전입니다」로 보였다).
- GPT 연결: 공식 `codex app-server`의 `account/login/start`(`chatgptDeviceCode`)로 OpenAI 로그인 주소와 기기 코드를 받아 대시보드에 보내고, `account/login/completed`를 기다린다(최대 9분, 대시보드 취소 시 멈춤). 이전 Codex는 0.9처럼 보이는 콘솔 `codex login`을 연다. Codex가 없으면 `npm install -g @openai/codex` 안내를 보여 준다.
- GPT 계정 표시: 로그인돼 있으면 `codex app-server`의 `account/read`로 ChatGPT 이메일과 요금제(`planType`)를 읽어 보낸다. 로그인 파일은 열지 않는다.
- 로그인이 확인되면(GPT · Claude 모두) 서버가 이어 보낸 응답 확인을 바로 가져와 승인 창 없이 실행한다. 방금 이 PC에서 로그인한 구독 · 3분 이내 · 고정 확인 질문일 때만이며, 그 밖의 응답 확인 · 질문은 지금처럼 승인한다.
- Codex 찾기: npm 전역 설치 위치(`%APPDATA%\npm\node_modules\@openai\…\vendor\<triple>\bin\codex.exe`, x64 · arm64)를 추가했다.

## 0.9.1 · 트레이 업데이트 실패 수정 · Claude 코드 붙여넣기 로그인

- 원인: 트레이 「업데이트 확인」과 Install.cmd는 Windows에 기본으로 있는 .NET Framework 컴파일러(`csc.exe`, C# 5)로 소스를 빌드한다. 0.8.0과 0.9.0 소스에는 C# 5가 허용하지 않는 `catch` 블록 안의 `await`가 있어 PC에서 컴파일이 실패했고(CS1985), 0.8.0은 이유 없이 「업데이트하지 못했습니다」만 보여 줬다. 이 환경의 Mono 컴파일러(`mcs -langversion:5`)는 이 규칙을 검사하지 않아 놓쳤다. 이제 Roslyn `csc /langversion:5`로 확인하고, 같은 실수를 막는 자동 검사(`tests/test_platform_191.py`)를 넣었다.
- 업데이트가 실패하면 예외 종류를 창에 보여 주고 `%LOCALAPPDATA%\RD-AX Connect\update.log`에 이유(컴파일러 출력 · 해시 불일치 · 버전 불일치)를 남긴다.
- 0.8.0 · 0.9.0 PC는 트레이 업데이트가 계속 실패하므로 한 번만 대시보드 「내 PC」 탭의 설치 파일로 다시 설치한다(트레이에서 종료 → ZIP 압축 풀기 → Install.cmd). 0.9.1부터는 트레이 업데이트가 동작한다.
- Claude 로그인: 확인 창과 보이는 콘솔 대신 공식 `claude auth login --claudeai`를 창 없이 실행(BROWSER=true)하고 출력된 claude.ai 주소를 대시보드로 보낸 뒤, 대시보드에서 붙여 넣은 코드를 2초마다 받아 CLI 입력으로 넘긴다. 9분 안에 코드가 없거나 대시보드에서 취소하면 멈춘다.

## 0.9.0 · Claude 한 번 클릭 연결 · Claude Code로 AX 작업 · 모델과 노력 정도

- 대시보드 「Claude 연결」 「계정 다시 읽기」 요청(`kind` login · status)을 처리한다. status는 창 없이 `claude auth status --json` · `codex login status`를 읽어 보낸다. login은 이미 로그인돼 있으면 바로 보고하고, 아니면 확인 창 뒤 공식 `claude auth login --claudeai`(Codex는 `codex login`)를 보이는 콘솔로 실행해 최대 9분 기다린 뒤 다시 보고한다. Claude Code가 없으면 Anthropic 공식 설치 명령(`irm https://claude.ai/install.ps1 | iex`)을 PowerShell 창으로 열지 묻는다.
- Claude 질문 · AX 작업은 Claude 웹 대신 PC의 Claude Code 인쇄 모드(`-p --output-format text --tools "" --strict-mcp-config --no-session-persistence`, 선택한 `--model` · `--effort`)로 실행한다. 실행 전 로그인 상태를 먼저 확인하고 답변은 8,000자로 자른다. 실행 승인 · 결과 공유 승인은 그대로다.
- GPT(Codex) 실행에도 선택한 모델(`-m`)과 노력 정도(`model_reasoning_effort`, xhigh · max는 high)를 붙인다. 모델 · 노력 정도는 PC에서도 허용 목록으로 다시 확인한다.
- CLI 위치를 `%USERPROFILE%\.local\bin`, `%LOCALAPPDATA%\Programs`, PATH 순으로 찾고, 사용자가 고른 경로는 `cli.txt`에 기억한다(UNC 경로 거절).
- 새 요청을 15초마다 확인하고 오면 바로 처리 창을 띄운다. 계정 상태 읽기는 알림을 띄우지 않는다.
- 0.8.0은 트레이 「업데이트 확인」으로 0.9.0이 된다. 0.7.0 이하는 설치 파일로 한 번 다시 설치한다.

## 0.8.0 · 트레이 자동 업데이트 · 응답 확인

- 트레이 「업데이트 확인」이 실제로 업데이트한다: 서버에서 버전·해시·크기를 받고, 패키지를 내려받아 SHA-256과 크기를 확인한 뒤, 서명된 설치 EXE가 고정돼 있으면 그것을, 아니면 소스를 이 PC의 .NET Framework 컴파일러로 빌드해 버전을 다시 확인한다. 실행 중인 EXE를 `.old`로 바꾸고 새 EXE를 시작해 30초 안에 준비 신호가 오면 넘겨주고, 오지 않으면 이전 EXE로 되돌린다. 새 버전이 있으면 창의 버튼도 「vX 업데이트 설치」로 바뀐다. `POST /api/worker/connect/update`, `/update/file`.
- 대시보드 「AI 응답 확인」 요청을 처리한다. GPT는 Codex, Claude는 Claude Code(`claude -p`, 도구·MCP·세션 저장 없음, haiku)로 짧은 질문 1회를 실행하고 확인 코드만 돌려보낸다. 실행 전 승인 창은 그대로다.
- PR 34의 .NET Framework 호환 수정(`Split` 오버로드)을 옮겼다.
- 0.7.0 이하에는 업데이트 기능이 없어 한 번은 설치 파일로 직접 업데이트해야 한다. 코드 서명 인증서가 없어 다운로드한 설치 EXE를 처음 실행할 때 Windows가 「알 수 없는 게시자」로 경고할 수 있다. 트레이 업데이트는 PC에서 직접 컴파일하므로 이 경고가 뜨지 않지만, 회사 백신·AppLocker 정책이 막을 수 있다.

## 0.6.0 · GPT와 Claude 웹

새 요청 트레이 알림과 GPT 한도 감지, 사용자 승인 후 Claude 웹에서 이어가기 및 결과 검토를 추가했다. 공식 Codex 실행 경로는 앱 실행 중에만 기억한다. [사용 방법](CONNECT.md)

## 0.5.1 · 회사 서버 자동 설정

신규 설치 시 회사 도메인을 채우고 등록 전 대시보드로 바로 이동할 수 있다. 기존 기기 등록과 회사별 ZIP 설정을 유지한다. Platform 1.5.0에서 0.5.0과 0.5.1 모두 Codex 질문을 지원한다.

## 0.5.0 · Windows 설치와 트레이

- 현재 사용자 설치 EXE, 시작 메뉴 바로가기, 선택형 로그인 자동 시작, 트레이 복원·종료와 대시보드 열기를 지원한다.
- 서버 버전 확인과 새 버전 안내를 제공한다. 사용자가 업데이트를 설치한다. [사용 및 서명 절차](CONNECT.md)

## 0.4.0 · 선택적 상태 공유

팀원이 선택한 도구의 설치 및 지원되는 로그인 상태를 확인하고 승인한 결과만 관리자에게 공유한다. [사용 방법](CONNECT.md)

## 0.3.0 · 계정 승인 연동

- Platform 1.3.0 정책에 따라 기기 인증이 해제되면 계정 승인 확인과 재등록을 안내한다. 0.2.0에서 업데이트해야 새 서버의 Codex 질문을 사용할 수 있다. [설치와 확인](CONNECT.md)

## 0.2.0 · Codex 질문 시험판

- Windows에서 질문을 검토하고 ChatGPT 로그인 상태를 확인한 뒤 사용자가 지정한 공식 Codex CLI로 실행한다. 결과는 공유를 승인한 경우에만 전송한다. [시험 절차](CONNECT.md)

## 0.1.0 · Windows 기기 등록 시험판

- 본인 대시보드에서 5분 일회용 코드로 등록한다. Windows 사용자별 자격 증명 보관, 30초 상태 전송, 연결 해제와 재등록을 지원한다.
- 개인 구독 실행과 폴더 브릿지는 기존 경로를 유지한다. [설치와 검증 절차](CONNECT.md)
