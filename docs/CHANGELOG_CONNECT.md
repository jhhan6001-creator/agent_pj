# RD-AX Connect 변경 이력

## 0.10.0 · 업데이트 결과 알림 · GPT PC 로그인 · 계정 · 요금제 · 자동 응답 확인

- 트레이 「업데이트 확인」: 결과(최신 버전 · 업데이트 있음 · 실패 이유 · 서버 연결 실패 · 다른 작업 중 · 미등록)를 항상 트레이 알림으로 보여 준다. 0.8.0~0.9.1은 결과를 숨겨진 창에만 적어 트레이에서는 반응이 없는 것처럼 보였다.
- GPT 로그인: 공식 `codex login --device-auth`를 창 없이 실행하고 출력된 OpenAI 주소와 1회용 코드를 대시보드로 보낸다. 사용자가 OpenAI 페이지에 코드를 넣으면 CLI가 끝나고 계정을 보고한다(최대 15분, 대시보드 취소 시 멈춤). PC 확인 창은 없다.
- Codex 찾기: `npm i -g @openai/codex`로 설치하면 PATH에는 `codex.cmd`만 있고 실제 `codex.exe`는 `%APPDATA%\npm\node_modules\@openai\...\vendor\<플랫폼>\bin`에 있다. 이 위치도 찾는다(0.9.x는 못 찾아 GPT가 PC에서 동작하지 않을 수 있었다).
- 계정 읽기: `codex app-server` JSON-RPC `account/read`로 이메일 · 요금제(planType), 실패하면 `codex login status`로 로그인 여부만.
- 응답 확인: 서버의 고정 확인 문장(확인 코드만 바뀜)과 정확히 같을 때만 앱이 그 문장을 스스로 다시 만들어 확인 창 없이 실행한다. 다른 질문은 그대로 PC 승인이 필요하다. 실패하면 CLI 오류 마지막 줄을 함께 보낸다. 로그인 직후 서버가 붙인 응답 확인은 15초 주기를 기다리지 않고 바로 가져온다.
- CLI에 넘기는 환경 변수에 `CODEX_HOME`과 기본 셸 변수(ComSpec · PATHEXT · HOMEDRIVE 등)를 더했다. API 키 등 다른 값은 여전히 넘기지 않는다.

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
