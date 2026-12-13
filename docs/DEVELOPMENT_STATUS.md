# RD-AX 개발 현황과 인수인계

[공동 개발 기준서](../PROJECT_CONTEXT.md) · [버전 원본](../core/versions.toml) · [분리 전 점검 기록](STATUS_2026-12-13.md)

## 2026-12-14 KST · Claude Code (PR 25·26 병합)

사용자 요청으로 PR 25(Connect 0.4 준비, PR 23 포함)를 main에 병합(`b54191c`)하고 PR 23은 닫았다. 이어 PR 26(대시보드 모션, Platform 1.0.2) 브랜치에 최신 main을 합쳤다. 충돌은 [Platform 이력](CHANGELOG_PLATFORM.md) 한 곳이며 1.0.2 항목과 미배정 Connect 항목을 모두 남기고, 1.0.2 빌드에 PR 25 코드가 기본 꺼짐으로 포함된다고 적었다. 동작 변경 없음.

- 검사: 합친 리비전에서 루트 `python -m pytest -q` 260 passed(경고 2, Linux 컨테이너 Python 3.13), dashboard `npm ci`·`npm run build` 성공, dist 변경 없음, `git diff --check` 통과.
- 배포: main 병합 후 자동 배포 대상이다. 운영 `/health`의 build가 병합 커밋과 같은지는 배포 후 확인한다(이 기록 시점 미확인).
- Codex 1.3.0 / Connect 0.3.0 작업본은 이 시점에도 GitHub에 없다. Codex는 이 main 위로 다시 올린 뒤 versions.toml 번호(현재 1.0.2)를 통합 담당으로 정한다.

## 2026-12-14 KST · Claude Code

브랜치 `claude/project-thread-z6ek93`, 기준 커밋 `a681c30`(main, PR 24 병합). PR 23 커밋 `4a20b9c`를 포함한다. 공동 기준서의 분담 중 Claude Code 몫인 "공급자 공식 지원과 T3 Code 재사용 검토"를 정리하고, 그 결과를 Connect 0.4 공급자 연결 상태 계약안, PC 점검 초안, 서버 수신 뼈대로 구체화했다. main의 Platform 1.0.1 / Engine 2.0.0 번호는 그대로 두고, Platform 변경은 [Platform 이력](CHANGELOG_PLATFORM.md)에 '미배정'으로 적었다(버전 통합은 Codex 담당). 사용자가 알린 Codex 작업본 Platform 1.3.0 / Connect 0.3.0은 이 시점 GitHub에 없어 대조하지 못했다.

| 범위 | 완료한 작업 | 검증 근거와 한계 |
|---|---|---|
| 공급자 공식 지원 (PR 23 내용 포함) | Codex·Antigravity·Claude Code·Gemini CLI의 Windows 설치·로그인 상태 확인 방법과 개인 구독 연동 약관 범위 | 공식 문서 열람만. 팀 Windows PC 실행, 실계정 로그인, 유료 호출은 미검증 |
| T3 Code 재사용 검토 ([조사 5장](CONNECT_PROVIDERS.md)) | MIT 라이선스·상표 조건, 구조 비교, 재사용 방식 3안 비교. 권장은 포크 대신 설계 참고와 짧은 이식 | t3code `a57c2c9c` 문서·코드 일부 열람. 빌드·설치·실행은 하지 않음 |
| 공급자 연결 상태 계약안 ([CONNECT_PROVIDER_STATUS.md](CONNECT_PROVIDER_STATUS.md)) | 기준서 항목별 필드, 상태 값, 공급자별 passive/active 판정 명령, 오류 코드·안내 문구, 점검 주기, 개인정보 노출 범위, 합의 항목 | 합의용 초안. Codex 1.3.0 작업본과 미대조. Codex·Claude 판정 방식은 Windows에서 실측 확인 |
| PC 공급자 상태 점검 초안 ([worker/provider_status.py](../worker/provider_status.py)) | 계약안의 PC 쪽 구현. 네 공급자의 설치·버전·로그인·공식 요금제·한도를 모델 호출 없이 판정, 인증 파일 미열람, 이메일·토큰 제외. `python provider_status.py [--json]`. 워커·서버·대시보드와는 미연결. [Platform 이력](CHANGELOG_PLATFORM.md)에 미배정 항목으로 기록, 버전 번호는 통합 담당이 정함 | 가짜 CLI 테스트 `tests/test_provider_status.py` 7개 통과. 컨테이너의 실제 `claude auth status`(로그인 안 됨: `loggedIn` false, `authMethod` none, 종료 코드 1)와 판정 일치. 2026-12-14 01:10 KST 사용자 PC 실측(Windows 11 Pro 26H2, Python 3.12.10, 사용자 승인 후 원격 세션, 읽기 전용): codex 0.175.0 로그인·요금제(free, official)·한도(30일 창 하나) 판독, claude 2.1.341 로그인됨, agy 1.5.29·gemini 0.73.0 설치·인증 unknown, 4개 3.0초. 실측 피드백으로 Gemini를 `unsupported_account`로 단정하지 않게 바꾸고, unknown 안내 문구 추가, `resets_at`을 ISO로 통일. Claude 값은 Claude 앱 세션 안에서 잰 것이라 일반 터미널과 다를 수 있음 |
| 서버 수신 뼈대 ([core/connect_status.py](../core/connect_status.py), [ADR 006 제안](adr/006-connect-status-adapter.md)) | 사용자 결정(웹 쪽을 Connect에 맞출 틀만 먼저)에 따라 변환 계층 → 정규화·정책 → 저장 → 본인·관리자 조회 API. `CONNECT_STATUS_ENABLED` 기본 꺼짐(경로 404, DB 무변경), 허용 공급자 기본 `codex`. 기존 코드는 `core/api_server.py`에 등록 16줄만 추가. 대시보드 화면은 만들지 않음 | `tests/test_connect_status.py` 5개 통과(플래그 꺼짐 404·DB 무변경, 토큰 인증, 서버 정책 우선, 이메일·토큰 제거, 관리자 노출 제한, 미지원 형식 400, 새 어댑터 등록, PC 보고 본문과 서버 변환 일치). 운영 서버에서는 켜지 않았음 |
| 운영 /health 대조 | `https://mcp.ziaco.dev/health` 읽기: build `a681c30` = main·production, platform 1.0.1, engine 2.0.0, Slack 연결, MCP 8001~8008 정상 | 사용자 PC 내장 브라우저로 확인(2026-12-14 00:56 KST). rd-ax.ziaco.dev는 Cloudflare Access 로그인 필요로 미확인. 대시보드·Slack ‘버전’ 비교는 미실시 |

검사: 루트 `python -m pytest -q` 260 passed(Linux 컨테이너, Python 3.13. 운영 대상 Windows·3.11은 미확인), `git diff --check` 통과, 변경 문서의 상대 링크 확인.

다음 행동: Codex(통합 담당)는 Connect 프로토콜이 정해지면 `core/connect_status.py`에 `register_adapter`로 변환 함수만 추가하고(확장 지점은 CONNECT_PROVIDER_STATUS.md 8장), ADR 006 채택 여부와 표의 정식 마이그레이션 편입, 관리자 콘솔 화면 연결, CONNECT_PROVIDER_STATUS.md 7장 합의 항목을 1.3.0 작업본 기준으로 정한다. 특히 `core/hosted_cli.py`의 `account_hint`가 공급자 인증 파일을 직접 읽는 부분은 공식 상태 인터페이스로 바꾸는 것을 제안한다. Codex는 워커 연결과 서버 전송 경로를 정할 때 이 모듈을 쓰거나 바꿀 수 있다.

## 2026-12-13 KST · Codex

기준 커밋은 `0b21097`이다. 버전 분리와 공동 개발 문서는 이를 기반으로 한 work 브랜치의 후속 변경이다. 원격 병합과 배포는 별도 확인한다. 다른 체크아웃에서는 파일 존재와 Git 상태를 다시 확인한다.

| 범위 | 완료한 작업 | 검증 근거와 한계 |
|---|---|---|
| Platform 1.0.1 / Engine 2.0.0 | 버전 원본, 상태 API, 대시보드와 Slack 조회, 새 프로젝트·산출물 등록 정보, 패키지 버전 동기화 | 이전 작업에서 전체 pytest 247개 통과, 경고 3건. 이후 과거 데이터 호환성 테스트를 추가하고 관련 10개 통과. 중복 포함. 기존 의존성으로 대시보드 빌드 성공 |
| 공동 개발 문서 | 공통 기준서, 도구별 진입점, 구조도, ADR 001~005 | 버전 유지. 문서 15개에서 상대 참조 92건과 진입점 4개 확인, git diff --check 통과. 도구별 실제 세션 자동 로딩은 미확인 |

## 2026-12-13 KST · Claude Code (UI/UX)

브랜치 `claude/project-thread-258qkk`, 기준 커밋 `a681c30`. Platform 1.0.1 → 1.0.2, Engine 2.0.0 유지.

| 범위 | 완료한 작업 | 검증 근거와 한계 |
|---|---|---|
| 대시보드 모션 계층 | [모션 기준](UI_MOTION.md)의 토큰·클래스·훅, 홈·달력·모바일 시각화와 토스트·모달·메뉴 반응 | 자동: 전체 pytest 248개 통과(경고 2), `npm ci` 후 `npm run build` 성공, dist 갱신, `git diff --check` 통과. 모의 데이터(`--mock`, 합성 과제 3·병목 2·마일스톤 4)로 Chromium 1440px·390px 캡처, 콘솔 오류 0, reduced-motion에서 즉시 최종 상태 확인. 미검증: 실제 Windows Edge/Chrome, 실제 폰, 운영 데이터량에서의 체감 성능 |
| Connect 화면 안 | [Connect 화면 안](CONNECT_UX_PROPOSAL.md), [시안 HTML](mockups/connect_ux.html) | 제안 문서. 구현 없음. PR 25 계약안(미병합)에 맞춤 |

- 손대지 않은 곳: 관리자 콘솔(AdminConsole, CostPanel, RagCategoryMap), 내 AI 연결 화면. Codex 1.3.0 병합 시 index.css 끝부분과 App.tsx 토스트 영역이 겹칠 수 있다.
- 버전 번호: 1.0.2는 Codex 작업본 1.3.0보다 낮다. 먼저 병합되는 쪽 기준으로 통합 담당이 재배정한다.
- 다음 행동: 에셋(로고, 앱 아이콘, 웹폰트 사용 여부) 수령 후 반영, LLM 비용 차트 톤 맞춤(Codex 병합 후), Connect 상태 창 구현 방식 합의.

## 다음 확인 순서

- [ ] 로컬 변경 공유 시 미추적 파일과 교체된 dashboard/dist 번들이 빠지지 않았는지 확인한다. 최종 리비전에서 전체 pytest와 깨끗한 npm 설치 후 빌드를 확인한다.
- [ ] 도구별 새 세션에서 공통 기준서와 현황을 읽었는지 확인한다. 자동 로딩이 안 되면 두 문서를 직접 지정한다.
- [ ] 배포 후 Windows 서버의 /health 빌드와 production 커밋을 대조한다. 대시보드와 Slack 봇 멘션 ‘버전’ 결과도 비교한다.
- [ ] [Gemini 실계정](v1_0_1_PC_확인_가이드.md), [연구 과제와 부분 수정](v1_0_PC_확인_가이드.md), [엔진 기준 점수](ENGINE_BENCHMARK.md)를 확인한다.

## 갱신 양식

날짜·작업자 / 브랜치·기준 SHA / 변경 영역·버전 / 완료 내용 / 검사 명령·환경·결과 / 실사용 및 배포 단계 / 남은 작업과 주의사항. 완료한 장기 이력은 변경 기록으로 옮기고 열린 항목은 유지한다.
