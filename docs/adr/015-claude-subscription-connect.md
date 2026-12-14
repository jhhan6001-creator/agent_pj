# 015 · Claude 구독 한 번 클릭 연결과 계정 표시

상태: 시험 적용 · 2026-12-14 · Platform 1.9.0 / Connect 0.9.0, 1.9.1 / 0.9.1에서 코드 붙여넣기로 변경

## 결정

- 「Claude 연결」 버튼은 팀원 본인 PC의 RD-AX Connect에 로그인 요청을 보낸다. PC는 수정하지 않은 공식 Claude Code의 `claude auth login --claudeai`를 실행해 Anthropic의 브라우저 로그인 화면으로 끝낸다. 이지템 AX 서버는 Claude 로그인 화면을 띄우지 않고, Claude 자격 증명 · 세션 토큰을 받거나 저장하거나 중계하지 않는다.
- PC는 `claude auth status --json`의 로그인 여부 · 인증 방식 · 이메일 · 요금제와 CLI 버전만 보낸다(`connect_accounts`). 본인 화면에만 보이고 관리자 콘솔 · 다른 팀원에게는 보이지 않는다.
- Claude AX 작업은 그 PC의 Claude Code 인쇄 모드로 실행하고, 요청마다 PC에서 실행과 결과 공유를 승인한다. 도구 · MCP · 세션 저장은 끈다. PC가 꺼져 있으면 Claude 작업은 실패로 끝내고 팀 API로 조용히 넘기지 않는다.
- 모델 · 노력 정도는 서버와 PC 양쪽의 허용 목록(`core/ai_prefs.py`, `Connect.cs SafeModel/SafeEffort`)으로만 고른다.

## 1.9.1 변경 · 코드 붙여넣기

사용자가 GPT와 같은 코드 입력 방식을 원해 바꿨다. 로그인 실행 주체는 그대로 팀원 PC의 수정하지 않은 공식 Claude Code다. PC가 `claude auth login --claudeai`를 창 없이 실행하고 CLI가 출력한 claude.ai 주소(호스트 검사)를 대시보드에 보여 준다. 사용자가 claude.ai에서 받은 1회용 인증 코드를 대시보드에 붙여 넣으면 서버는 그것을 메모리에 잠시 들고 있다가 PC가 가져가는 즉시 지운다. PC는 그 코드를 CLI 표준 입력으로만 넘긴다(T3 Code `ClaudeAuth.ts`와 같은 방식). 서버는 로그인 토큰 · 세션을 받거나 저장하지 않고 Claude 요청을 대신 보내지 않는다. 1회용 코드가 서버를 한 번 거쳐 가는 점은 남는 위험이라 로그 · DB · 화면 응답에서 빼고, 본인 계정 · 본인 PC의 진행 중 로그인에만 받는다. 이 컨테이너의 Claude Code 2.1.346에서 `BROWSER=true claude auth login --claudeai`가 주소를 출력하고 `Paste code here if prompted >`로 표준 입력을 기다리는 것을 확인했다. Windows에서 같은 동작인지는 미검증이다.

사용자는 "약관을 무시하고"라고 했지만 서버가 Claude 로그인을 직접 받는 방식은 만들지 않았다. 화면에서 보이는 단계는 GPT와 같고, 차이는 로그인이 서버 대신 본인 PC에서 끝난다는 점뿐이다.

## 1.10.0 변경 · 순서형 연결 · GPT도 PC · 자동 응답 확인

사용자 요청(2026-12-14): 내 PC 연결을 먼저 하고, GPT도 PC 연결 전에는 막고, GPT · Claude를 같은 방식으로 연결하며, 연결 후 응답 확인까지 자동으로 이어지게. GPT 기본 경로를 서버 로그인에서 PC의 공식 `codex login --device-auth`로 바꿨다(서버 로그인은 고급 설정에 남김). 1.8.0의 "응답 확인은 사용자가 누를 때만"은 "연결(로그인) 직후 1회 + 사용자가 누를 때"로 바꾼다. 자동 실행은 Connect가 서버 문장을 그대로 실행하지 않고, 고정 문장과 정확히 일치할 때 확인 코드만 꺼내 자기 문장으로 다시 만들어 실행한다. 그래서 서버가 바뀌어도 확인 창 없이 임의 질문을 보낼 수 없다. 재검토 조건: 응답 확인이 구독 사용량에 눈에 띄는 영향을 주거나, 공급자가 기기 코드 로그인을 막을 때.

## 배경

- 사용자는 GPT처럼 버튼 하나로 Claude를 연결하고 계정이 보이기를 원했다. 1.8.1까지는 Connect 설치 → AX 작업에 이 PC 사용 → PC에서 직접 `claude` 실행 후 /login → 응답 확인의 네 단계였고, Claude 작업은 Claude 웹 복사 · 붙여넣기였다.
- Anthropic의 Claude Code 법률 · 준수 문서(code.claude.com/docs/en/legal-and-compliance, 2026-12-14 열람)는 제3자 개발자가 자기 제품에서 Claude.ai 로그인을 제공하거나, 사용자 대신 Free · Pro · Max 자격 증명으로 요청을 보내거나, 자격 증명 · 세션 토큰을 수집 · 저장 · 중계하는 것을 허용하지 않는다. 최종 사용자가 수정하지 않은 Claude Code에 자기 구독으로 로그인해 쓰는 것은 허용된다. 그래서 서버 로그인(GPT 방식)은 Claude에 쓸 수 없다.
- T3 Code(`apps/server/src/provider/ClaudeAuth.ts`, `ClaudeProvider.ts`, 커밋 8d445f54)도 같은 방식이다. 사용자 PC에서 공식 `claude auth login`을 실행하고 붙여 넣은 코드만 표준 입력으로 넘기며, 상태는 `claude auth status --json`으로 읽는다. 포크 대신 이 흐름만 옮겼다(ADR 없이 PR 25 검토 결론 유지).

## 대안

- 서버에 Claude 로그인(GPT와 같은 기기 코드): 약관 위반이라 제외.
- Claude 웹 복사 · 붙여넣기 유지: 단계가 많고 자동 처리가 안 돼 제외.
- Claude API 키(BYOK): 구독이 아니라 사용량 과금이다. 고급 설정 「내 API 키로 쓰기」에 그대로 둔다.

## 영향

- Connect 0.9.0이 필요하다. 0.8.0은 트레이 업데이트, 0.7.0 이하는 설치 파일로 한 번 다시 설치한다.
- `claude auth status --json`의 이메일 · 요금제 필드 이름(`email`/`emailAddress`, `subscriptionType`)은 실제 로그인 계정으로 확인하지 못했다. 필드가 없으면 「Claude 로그인 확인됨」으로만 표시한다.
- 사용량 한도는 Anthropic 구독 기준(개인의 일반 사용)을 따른다. 팀원 한 명의 구독을 다른 사람의 작업에 쓰지 않는다(요청자 본인의 PC로만 보낸다).

## 재검토 조건

Anthropic이 제3자 앱용 공식 구독 인증을 내놓거나 약관이 바뀔 때, Claude Code의 `auth` 명령 · 출력 형식이 바뀔 때, 실제 Windows에서 로그인 콘솔이 회사 보안 정책에 막힐 때.
