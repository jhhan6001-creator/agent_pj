# 015 · Claude 구독 한 번 클릭 연결과 계정 표시

상태: 시험 적용 · 2026-12-14 · Platform 1.9.0 / Connect 0.9.0

## 결정

- 「Claude 연결」 버튼은 팀원 본인 PC의 RD-AX Connect에 로그인 요청을 보낸다. PC는 수정하지 않은 공식 Claude Code의 `claude auth login --claudeai`를 실행해 Anthropic의 브라우저 로그인 화면으로 끝낸다. 이지템 AX 서버는 Claude 로그인 화면을 띄우지 않고, Claude 자격 증명 · 세션 토큰을 받거나 저장하거나 중계하지 않는다.
- PC는 `claude auth status --json`의 로그인 여부 · 인증 방식 · 이메일 · 요금제와 CLI 버전만 보낸다(`connect_accounts`). 본인 화면에만 보이고 관리자 콘솔 · 다른 팀원에게는 보이지 않는다.
- Claude AX 작업은 그 PC의 Claude Code 인쇄 모드로 실행하고, 요청마다 PC에서 실행과 결과 공유를 승인한다. 도구 · MCP · 세션 저장은 끈다. PC가 꺼져 있으면 Claude 작업은 실패로 끝내고 팀 API로 조용히 넘기지 않는다.
- 모델 · 노력 정도는 서버와 PC 양쪽의 허용 목록(`core/ai_prefs.py`, `Connect.cs SafeModel/SafeEffort`)으로만 고른다.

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
