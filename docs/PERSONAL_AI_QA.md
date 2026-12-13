# 개인 AI 연결 검증 및 T3 Code 연동 검토

2026-12-13 KST · Codex · Platform 1.0.1 / Engine 2.0.0 · work 91a61d6과 main 085d4e9의 소스 트리 동일. 기존 [개인 AI 연결 결정](adr/004-hosted-personal-ai.md)을 검토하기 위한 자료다.

> 1.0.1 기준 검토 기록이다. 이후 1.1.0에서 구독 비활성화 표시를 수정했다. 현재 [Connect 도입 결정](adr/006-connect.md)과 [설치 범위](CONNECT.md)를 우선한다.

## 확인한 동작

| 범위 | 관찰 결과 |
|---|---|
| 기존 자동 검사 | Linux에서 tests/test_v08.py, test_v085.py, test_v09.py, test_v091.py, test_v092.py, test_v0921.py, test_v10.py를 함께 실행해 71개 통과. 하위 프로세스 정리 중 이벤트 루프 종료 경고 1건 |
| 대시보드 | 기존 설치로 npm run build 통과. dist 변경 없음. 1,500 kB 초과 청크 경고. 브라우저 화면 조작과 Windows 검증은 미실시 |
| 웹 API ↔ Slack Home | 임시 DB, 가짜 CLI와 Slack 클라이언트로 같은 사용자 매핑. 웹에서 Gemini 선택 후 Slack 홈을 다시 생성하면 Gemini, Slack에서 GPT 선택 후 웹 API를 다시 조회하면 Codex |
| 추가 시나리오 실패 | 연결된 계정에서 구독 우선 사용을 해제하면 enabled와 hosted.available은 false지만 active_label은 GPT, Slack은 서버 구독 사용 중으로 표시. 실제 과금 발생은 관찰하지 않음 |
| T3 Code | 공식 Linux x64 v0.1.16 배포본 SHA-256 검증 후 임시 HOME과 루프백 서버 사용. HTTP 200, 빈 테스트 프로젝트 등록, 기존 worker.adapters.base.Adapter를 확장한 조회 전용 프로브로 thread list --json의 빈 배열 확인 후 종료. 인증·추론·취소·Windows 설치·실계정 한도는 미검증 |

## 먼저 정리할 사항

1. [호스팅 상태](../core/hosted_cli.py)의 status는 pick_engine으로 후보를 구한다. 실제 available은 사용자 설정, 서버 설정과 일시 중지도 확인한다. [웹](../dashboard/src/pages/MyAiConnectionPage.tsx)과 [Slack](../adapters/slack_assistant.py)은 연결 여부, 요청 가능 여부, 마지막 실행 공급자를 구분해야 한다. 비활성화 시 인증 연결은 유지하되 양쪽에 ‘구독 사용 꺼짐’을 표시하는 것이 기대 결과다.
2. [일반 엔진](../core/llm_clients.py)은 호스팅 실패 시 개인 키·팀 키로 넘어갈 수 있다. [Slack Spark](../adapters/slack_spark.py)는 호스팅 호출 실패를 오류로 반환한다. 공용 API를 사용하는 최종 작업도 있다. ‘추가 API 비용 0원’ 일괄 표시를 피하고 요청별 대체 여부, 비용 주체, 전송 대상을 알려야 한다. 개인 전용 모드에서는 동의 없는 외부 대체 호출을 막는다.
3. [Google 공식 안내](https://github.com/google-gemini/gemini-cli#gemini-cli)에 따르면 2026-06-18부터 개인 무료·Google AI Pro/Ultra는 Antigravity CLI로 이전했다. 기존 Gemini CLI를 자격이 있는 기업 계정과 구분한다. 개인 계정은 별도 Antigravity 어댑터에서 검증한다. 단순 실행 파일 교체로 인증과 응답 규격이 맞는다고 가정하지 않는다.
4. 현재 개인 Claude는 명시적으로 차단된다. T3 Code의 Claude Code 로그인 지원만으로 사내 웹에서 개인 구독을 자동 사용해도 된다는 근거가 되지 않는다. 공급자별 허용 용도와 조직 데이터 정책 확인 전까지 개인 Claude 차단을 유지한다. 공용 API 사용은 별도다.

## 제안하는 최소 도입 범위

기존 대시보드와 Slack을 유지한다. 공용 API와 허용된 서버 연결에는 팀원 PC 설치가 필요 없다. 개인 로그인과 로컬 자료가 필요한 사용자는 기존 PC 워커에 선택형 연결을 붙인다. T3 Code는 계정 소유자 PC에서만 실행하고 서버로 공급자 인증 파일을 복사하지 않는다. 초기에는 합성 과제를 사용하고 별도 테스트 프로젝트로 한정한다.

- 워커가 기존 인증 연결을 통해 본인 요청만 수신한다. 서버에서 임의 명령, 임의 프로젝트 경로, 다른 사람의 스레드 ID를 넘길 수 없게 한다.
- T3의 [외부 연결 문서](https://github.com/pingdotgg/t3code/blob/fc9d1b57cf517bac7375d82b9d6fffec1985aef0/docs/user/outside-agents.md) 기준으로 조회부터 검증한다. 실행 실험은 사용자별 승인과 제한된 권한, 별도 프로젝트, 작업 중단 및 승인 대기 처리를 갖춘 후 진행한다. 호스트 CLI는 사용자 권한으로 동작하며 [기본 권한](https://github.com/pingdotgg/t3code/blob/fc9d1b57cf517bac7375d82b9d6fffec1985aef0/docs/user/permission-modes.md)이 넓으므로 채널 문장을 바로 실행하지 않는다.
- PC가 꺼진 경우와 모델 한도 초과 시 양쪽 화면에서 같은 안내를 표시한다. 승인 대기를 실패로 오인해 유료 API가 중복 호출되지 않도록 검증한다.
- 전용 설치 패키지나 관리 정책을 공식 인터페이스로 충족할 수 없을 때 포크를 검토한다. [MIT 고지와 상표 조건](https://github.com/pingdotgg/t3code#trademarks-and-forks)을 지키고 배포 시 독립 이름과 아이콘을 사용한다. 공개 포크에 사내 설정·대화·인증 자료를 포함하지 않는다.
