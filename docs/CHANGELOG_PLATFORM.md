# RD-AX Platform 변경 이력

## 미배정 · Connect 0.4 준비 (Claude Code)

- 팀원 PC용 공급자 연결 상태 점검 `worker/provider_status.py`를 추가한다. Codex·Claude Code·Antigravity·Gemini CLI의 설치, 버전, 로그인 상태, 공식 요금제·한도를 모델 호출 없이 확인한다. 인증 파일은 읽지 않고 이메일·토큰은 결과에 넣지 않는다. 계약안은 [CONNECT_PROVIDER_STATUS.md](CONNECT_PROVIDER_STATUS.md)다.
- 워커 ZIP에 포함되지만 eztem-worker·서버·대시보드와는 아직 연결하지 않았다. 버전 번호는 통합 담당(Codex)이 1.3.0 작업본과 합칠 때 정한다.

## 1.0.1 · 분리 기준점

- 기존 Gemini 연결 실패 원인과 한국어 안내 표시를 포함한다.
- 버전 분리 도입으로 대시보드와 Slack에서 두 버전을 확인할 수 있다. 기존 상태 API의 version은 유지한다.
- Windows 실행 버전과 Gemini 실계정 확인은 대기 중이다.
