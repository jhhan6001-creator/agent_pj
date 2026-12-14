# 016 · 내 PC 먼저 연결하고 GPT · Claude를 같은 방식으로 연결

상태: 시험 적용 · 2026-12-14 · Platform 1.10.0 / Connect 0.10.0

## 결정

- 「구독 연결」 탭은 ① 내 PC 연결 → ② 구독 연결의 두 단계다. 최신 Connect를 실행 중인 온라인 PC가 없으면 GPT · Claude 카드 모두 잠근다.
- GPT도 Claude와 같은 방식으로 내 PC에서 로그인한다. PC의 RD-AX Connect가 수정하지 않은 공식 Codex의 `codex app-server`(JSON-RPC, 표준 입출력)에 `account/login/start`(`chatgptDeviceCode`)를 보내 OpenAI 로그인 주소와 기기 코드를 받고, 대시보드는 그 둘만 보여 준다. 사용자가 OpenAI 페이지에서 코드를 입력해 승인하면 Codex가 그 PC에 로그인 정보를 저장한다. 서버는 OpenAI 주소(`openai.com` · `chatgpt.com`, https, 기본 포트)와 코드 형식만 확인한다. 이전 Codex처럼 app-server 기기 코드가 안 되면 0.9의 보이는 콘솔 `codex login`으로 돌아간다.
- GPT 계정 · 요금제는 같은 app-server의 `account/read`(`refreshToken: false`)로 읽는다(이메일 · `planType`). 로그인 파일(`auth.json`)은 열지 않는다. `planType`의 밑줄은 하이픈으로 바꿔 저장한다.
- 로그인이 확인되면 서버가 같은 PC에 응답 확인(고정 질문 1회, 확인 코드만 답함)을 바로 이어 보내고, 최신 Connect라면 그 PC를 개인 구독 사용 PC로 지정한다. PC는 ① 그 PC에서 방금(3분 이내) 로그인한 구독이고 ② 서버가 `auto`로 표시했으며 ③ 질문이 고정 문장과 정확히 같을 때만 승인 창 없이 실행한다. 다른 경우는 지금처럼 PC에서 승인한다. 응답 확인 버튼은 실패했을 때의 「다시 확인」으로만 남는다.
- 서버 로그인(이전 GPT 방식)은 지우지 않고 고급 설정 「서버 구독 세부 설정」으로 옮긴다. 남아 있는 연결은 GPT 카드에 한 줄로 알린다.
- 트레이 「업데이트 확인」은 창을 앞으로 띄우고 결과(최신 버전 여부 포함)를 창과 트레이 알림에 함께 보여 준다. 결과 문구는 10분 동안 15초 주기 확인이 지우지 않는다.

## 배경

- 사용자 보고(2026-12-14): 업데이트 확인을 눌러도 반응이 없다. 트레이 메뉴에서 누르면 창이 숨겨진 채 결과가 창 라벨에만 쓰였고, 15초 주기 확인이 곧바로 덮어썼다. 주기 확인 중에 누르면 아무 표시 없이 끝났다.
- 사용자 요청: 내 PC 연결 → 구독 연결의 자연스러운 흐름, GPT도 PC 연결 전에는 막고 Claude와 같은 방식으로, GPT에도 요금제와 계정 표시, 응답 확인은 연결 후 자동으로.
- 1.9.x의 GPT 카드는 서버 로그인이었고 「응답 확인」은 서버 Codex 실행이었다. 사용자는 GPT 응답 확인을 받지 못했다고 했으나 서버 로그가 없어 원인은 확인하지 못했다.
- npm 전역 설치 Codex는 PATH에 `codex.cmd`만 있고 `codex.exe`는 `%APPDATA%\npm\node_modules\@openai\codex\node_modules\@openai\codex-win32-x64\vendor\x86_64-pc-windows-msvc\bin`에 있다. 0.9의 `Cli.Find`는 이 위치를 찾지 않았다. 0.10.0은 이 위치(호이스트된 경로 · arm64 포함)도 찾는다.

## 대안

- `codex login status` 출력만 쓰기: 이메일 · 요금제가 없어 요청 4를 만족하지 못한다.
- `%USERPROFILE%\.codex\auth.json`의 id_token을 PC에서 해석: 자격 증명 파일을 여는 것이라 제외(공식 상태 명령만 쓰는 원칙 유지).
- `codex login --device-auth` 출력 해석: 사람이 읽는 출력이라 형식이 바뀌기 쉽다. app-server는 스키마가 있는 JSON-RPC라 이것을 쓴다.
- 응답 확인도 매번 PC 승인: 사용자 요청과 반대. 자동 실행 범위를 고정 질문 · 방금 로그인한 구독 · 3분으로 좁혀 대신한다.

## 영향

- Connect 0.10.0이 필요하다. 0.9.1은 트레이 「업데이트 확인」으로 올라간다(0.9.0 이하는 1.9.1 안내대로 설치 파일로 한 번).
- PC의 Codex가 app-server 기기 코드 로그인(`account/login/start` `chatgptDeviceCode`)을 지원해야 대시보드 코드 방식이 된다. 이 환경의 Codex 0.177.4로 요청 형식과 로그아웃 상태 `account/read` 응답을 확인했고, 로그인 상태 응답 · 실제 기기 코드 발급은 네트워크 제한으로 확인하지 못했다(생성 스키마 기준).
- 자동 응답 확인은 구독 사용량을 아주 조금 쓴다(로그인할 때마다 1회).

## 재검토 조건

Codex app-server 프로토콜(`account/*`)이 바뀔 때, OpenAI가 기기 코드 로그인을 막거나 바꿀 때, 회사 PC 정책이 app-server 실행을 막을 때.
