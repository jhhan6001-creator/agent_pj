# Connect 공급자 연결 상태 계약안 (Platform 1.4 / Connect 0.4 대비)

[공동 개발 기준서](../PROJECT_CONTEXT.md) · [AI 도구 연결 조사](CONNECT_PROVIDERS.md) · [개발 현황](DEVELOPMENT_STATUS.md)

- 작성: Claude Code, 2026-12-14 KST. 기준 커밋 `a681c30`(main, PR 24 병합).
- 상태: **합의용 초안**. 공동 기준서는 "제품 코드 병렬 수정 전 API 경로·스키마·권한·오류와 담당 파일을 합의한다"고 정한다. 이 문서는 공급자 쪽 사실(판정 명령, 결과의 뜻, 비용, 개인정보)을 Claude Code가 정리한 것이고, API 경로·저장 방식·화면은 통합 담당(Codex)이 정한다.
- 사용자가 알린 Codex 작업본 Platform 1.3.0 / Connect 0.3.0은 이 문서 작성 시점에 GitHub에 없어 대조하지 못했다. 필드 이름은 그 작업본에 맞춰 바꿔도 된다. 뜻은 유지한다.
- PC 쪽 점검 초안을 [worker/provider_status.py](../worker/provider_status.py)로 구현했다(표준 라이브러리만 사용, 아직 워커·서버와 미연결). 버전 번호는 통합 담당이 정한다.

## 1. 기준서가 요구하는 항목과 대응

공동 기준서의 개인 AI 인증 문단을 필드로 옮겼다.

| 기준서 항목 | 필드 | 누가 정하나 |
|---|---|---|
| 공급자별 허용 | `allowed` | 서버(관리자 정책) |
| 설치 | `installed`, `version`, `install_source` | PC 점검 |
| 인증 | `auth.state`, `auth.method` | PC 점검 |
| 사용 가능 여부 | `usable` | 서버가 위 항목으로 계산 |
| 최근 성공 | `last_success_at` | 실제 작업 성공 시 서버 기록 |
| 한도 | `limits` | PC 점검(공급자가 알려줄 때만) |
| 확인 시각 | `checked_at` | PC 점검 |
| 요금제 출처(공식 확인·본인 신고·미확인) | `plan.value`, `plan.source` | PC 점검 또는 본인 입력 |

## 2. 상태 값

```text
ProviderStatus
  provider        "codex" | "claude" | "antigravity" | "gemini_cli"
  allowed         bool                      서버 정책. false면 PC는 점검하지 않는다
  installed       bool | null               null = 아직 확인 안 함
  version         string | null             예: "0.177.0"
  install_source  "official_installer" | "npm" | "winget" | "other" | null
  auth.state      "signed_in" | "signed_out" | "expired" | "unsupported_account" | "error" | "unknown"
  auth.method     "subscription" | "api_key" | "enterprise" | null
  plan.value      string | null             공급자가 준 요금제 이름 그대로
  plan.source     "official" | "self_reported" | "unknown"
  limits[]        { window_minutes, used_percent, resets_at(ISO 8601), source: "official" } (없으면 빈 배열)
  checked_at      ISO 8601
  check_kind      "passive" | "active"      active는 사용자가 누른 점검
  error_code      string | null             3장
  usable          bool                      서버 계산: allowed && installed && auth.state == "signed_in"
  last_success_at ISO 8601 | null           실제 작업이 성공한 마지막 시각(서버 기록)
```

- `unsupported_account`는 Gemini CLI에 개인 Google 계정으로 로그인한 경우처럼 로그인은 됐지만 공급자가 그 계정 유형을 더는 처리하지 않는 상태다([조사 3.1](CONNECT_PROVIDERS.md)).
- `plan.source`가 `official`이면 공급자 공식 인터페이스가 돌려준 값만 쓴다. 본인이 화면에서 입력한 값은 `self_reported`로 따로 둔다. 결제일은 어느 공급자도 공식 인터페이스로 주지 않으므로 항상 본인 신고 또는 미확인이다 [판단].
- 시각은 모두 ISO 8601(UTC)로 보낸다. Codex의 `resetsAt`(Unix 초)은 PC에서 바꿔 보낸다.
- 한도 창의 개수와 길이는 요금제마다 다르다. 화면은 받은 창만 그린다. 2026-12-14 Windows 실측에서 Codex free 요금제는 30일(43200분) 창 하나만 돌려줬다.
- `auth.state`가 `unknown`이면 오류로 표시하지 않고 "로그인 여부를 자동으로 확인할 수 없음" 안내를 `message`로 보여준다. Gemini CLI는 계정 유형을 확인하지 못하므로 `unsupported_account`로 단정하지 않고 개인 계정 중단 사실만 안내한다.
- 계정 이메일은 상태에 넣지 않는다. 화면에 보여야 하면 PC에서 가린 값(`j***@g***.com`)만 보낸다.

## 3. 공급자별 판정 방법

원칙: 인증 파일(`auth.json`, `.credentials.json`, `oauth_creds.json`, 키링)은 열지 않는다. 공급자의 공식 명령·프로토콜 결과만 쓴다. 배경 점검은 모델을 호출하지 않는다.

| 공급자 | 설치 확인 | 인증 확인 (passive) | 요금제·한도 | 비용 | 근거 등급 |
|---|---|---|---|---|---|
| Codex | `codex --version`, `Get-Command codex` | `codex app-server`를 짧게 띄워 JSON-RPC `account/read` (`refreshToken: false`). `account`가 없으면 `signed_out`. 대안은 `codex login status` 종료 코드(문구는 stderr로 나옴) | `account/read`의 `account.type`·`planType`(official), `account/rateLimits/read`의 창별 `usedPercent`·`resetsAt`·`windowDurationMins` | 모델 호출 없음 | [실측: Windows 11, codex 0.175.0에서 로그인·요금제·한도 정상 판독] |
| Claude Code | `claude --version` | `claude auth status` (JSON, 종료 코드 0/1). `loggedIn`과 `authMethod`로 `subscription`(`claude.ai`)·`api_key` 구분 | 공식 비대화형 한도 조회 없음 → `limits` 빈 배열, 요금제 `unknown` | 없음 | [실측: Windows 11 claude 2.1.341 로그인됨, Linux 2.1.346 로그인 안 됨 모두 정상 판정] |
| Antigravity (개인 Gemini) | 전용 프로필의 agy | ACP 로그인 및 계정 상태 확인. Connect의 agy 식별자는 상태 어댑터에서 antigravity로 정규화 | agy usage --json의 Gemini 그룹 5시간·주간 잔여량. 실제 값이 없으면 미확인 | 공식 CLI의 실기기 한도 영향 미확인 | [ADR 032](adr/032-connect-providers.md) |
| Gemini CLI | `gemini --version` | 비대화형 상태 명령 없음. 개인 Google 계정은 2026-06-18부터 처리 중단이므로 기업용(`GOOGLE_CLOUD_PROJECT`, API 키, Vertex)일 때만 허용 대상 | 없음 | 상태 확인에 모델 호출이 필요하면 active만 | [문서] |

### 오류 코드와 안내

화면 문구는 대시보드·Slack·Connect에서 같게 쓴다(기준서 Platform 원칙).

| `error_code` | 뜻 | 사용자 안내(다음 행동) |
|---|---|---|
| `not_installed` | 실행 파일 없음 | "PC에 ○○가 설치되어 있지 않습니다. 설치 안내를 따라 설치한 뒤 다시 확인하세요." |
| `signed_out` | 로그인 안 됨 | "○○에 로그인되어 있지 않습니다. PC에서 ○○ 로그인을 마친 뒤 다시 확인하세요." |
| `expired` | 로그인 만료 | "○○ 로그인이 만료되었습니다. PC에서 다시 로그인하세요." |
| `unsupported_account` | 공급자가 계정 유형을 지원하지 않음 | "이 계정 유형은 ○○에서 더 이상 지원되지 않습니다. 관리자에게 대체 방법을 문의하세요." |
| `device_code_disabled` | ChatGPT 장치 코드 로그인 꺼짐 | "ChatGPT 보안 설정에서 Codex 장치 코드 로그인을 켜거나 PC에서 직접 로그인하세요." |
| `probe_timeout` | 점검 시간 초과 | "확인이 시간 안에 끝나지 않았습니다. 잠시 후 다시 확인하세요." 반복되면 관리자에게 기록 전달 |
| `not_allowed` | 관리자 정책상 비허용 | "이 공급자는 관리자 정책상 사용할 수 없습니다." |
| `unknown` | 분류 불가 | 원문 대신 요약 300자 이내, 토큰·이메일 제거 후 기록 |

## 4. 점검 주기와 비용

- passive 점검: Connect 시작 시, 그리고 30분마다. 모델 호출·로그인 흐름·MCP 서버 시작을 하지 않는다. 동시에 한 공급자당 하나만 실행하고 시간 제한은 20초(Codex는 첫 실행이 느릴 수 있어 60초까지 설정 가능).
- active 점검: 사용자가 "다시 확인"을 누를 때만. 1분에 한 번으로 제한한다.
- `last_success_at`은 점검이 아니라 실제 작업 성공으로만 갱신한다. 관리자가 "최근 성공"과 "확인 시각"을 혼동하지 않게 한다.

## 5. 개인정보와 권한

- PC는 2장의 필드만 서버로 보낸다. 명령 원문 출력, 이메일 원문, 토큰, 대화 내용은 보내지 않는다.
- 관리자 화면에는 사용자별 `allowed`·`installed`·`auth.state`·`usable`·`plan.source`·`checked_at`·`last_success_at`만 보인다. `plan.value`와 `limits`는 본인과, 본인이 공유를 승인한 경우의 관리자에게만 보인다 [판단, Codex와 합의 필요].
- 계정 정지 시 서버는 상태 보고를 받되 작업 배정은 하지 않는다(기준서: 정지 시 기기와 신규 작업 차단).

## 6. 현재 코드와 다른 점

- `core/hosted_cli.py`의 `account_hint`는 서버에 저장된 `auth.json`의 `id_token`과 `.gemini/google_accounts.json`을 직접 읽어 이메일을 표시한다. 이 계약안에서는 쓰지 않는 방식이다. Connect 0.4에서 PC 측 공식 판정으로 옮기면 서버 쪽 직접 읽기는 없앨 수 있다.
- `worker/adapters`는 현재 Codex·Gemini CLI 실행만 다룬다. 네 공급자의 상태 판정은 `worker/provider_status.py`에 따로 두었고, 실행 어댑터(Claude 실행 비활성, v0.92 결정)는 바꾸지 않았다.

## 7. 0.5 통합 결정과 남은 확인

- [x] 기존 워커는 개인 워커 토큰으로 POST /api/connect/provider-status를 사용한다. Windows 앱은 기기 등록 키로 POST /api/worker/connect/report에 provider와 status만 보낸다. 서버가 등록 ID를 붙이고 rdax.windows/0.11 어댑터를 통해 같은 저장소에 넣는다. 기기 등록을 해제하면 해당 보고를 지운다.
- [x] 두 경로 모두 CONNECT_STATUS_ENABLED 기본 꺼짐을 유지한다. 이 설정은 선택적 상태 보고용이며 PC 등록과 버전 확인은 계속된다. 기존 0.4 시험판의 별도 보고 테이블은 이전하지 않는다. 새로 공유한다.
- [x] 관리자 모드의 AI 연결 현황은 등록 기기에 한해 보고 시각과 인증 상태를 표시한다. 요금제 값·한도·인증 파일·이메일 힌트는 제외한다. 공통 조회 API의 usable은 상태 정책과 개인별 제한을 적용한 진단값이다. 실제 실행 시 기기, 역할, 실행 공급자와 사용자 동의를 별도로 확인한다.
- [x] 기존 서버 호스팅 프로필의 account_hint는 본인 화면 호환을 위해 유지한다. 공식 상태 명령만으로 같은 이메일 표시를 보장할 수 없다. Windows 보고에는 이 값을 사용하지 않는다. 보고와 구분되는 성공 시각은 device_success에서 조회한다.


- [x] 개인 Gemini의 계정 다시 읽기, 확인 오류, PC 설치·로그인 대기를 내 AI 연결 카드에서 구분한다. Windows 실기기는 별도 검증한다.
- [ ] 사용자: 팀 Windows PC 1대에서 `codex app-server`의 `account/read`·`account/rateLimits/read`와 `claude auth status`를 실측할 수 있게 허락한다(모델 호출 없음).

## 8. 서버 뼈대와 확장 지점 (2026-12-14 추가)

사용자 결정에 따라 Connect 프로그램이 아니라 RD-AX 웹 서버 쪽에 받을 틀을 먼저 만들었다. 프로토콜은 확정하지 않았다. [ADR 006](adr/006-connect-status-adapter.md)(제안)에 설계 결정을 적었다.

| 층 | 위치 | 바뀌는 시점 |
|---|---|---|
| ① 변환 계층 | `core/connect_status.py`의 `PROTOCOL_ADAPTERS`, `register_adapter(schema, fn)`. 지금은 `rdax.provider-status/0`(= `worker/provider_status.py --report`)만 등록 | Connect 프로토콜이 정해질 때 **이것만** 추가한다 |
| ② 정규화·정책 | `normalize()`(모르는 필드 버림, 값 허용 목록, 이메일·토큰 제거, 시각 ISO 통일), `apply_policy()`(허용·usable은 서버 계산) | 필드 의미가 바뀔 때 |
| ③ 저장 | `ConnectStatusStore`, 표 `connect_provider_status`(사용자·기기·공급자 단위). 처음 쓸 때 생성, user_version 미변경. `record_success()`는 실제 작업 성공 시 호출용(미연결) | 정식 마이그레이션 편입, 기기 등록(1.1) ID 체계 확정 시 |
| API | `POST /api/connect/provider-status`(개인 워커 토큰), `GET /api/me/connect/providers`, `GET /api/admin/connect/providers`(사용자·권한 관리 권한, 요금제 값·한도 제외) | 전송 경로가 WSS로 정해지면 수신부만 바꾸고 ①~③ 재사용 |
| 설정 | `CONNECT_STATUS_ENABLED`(기본 꺼짐, 꺼지면 모든 경로 404·DB 무변경), `CONNECT_ALLOWED_PROVIDERS`(기본 `codex`) | 관리자 콘솔 정책 저장소가 생기면 대체 |

화면: 대시보드 표시는 관리자 콘솔(Codex 1.3.0)과 생성 번들(dashboard/dist) 충돌을 피하려고 이번에 만들지 않았다. 조회 API가 `label`, `message`, `usable`, `summary`를 돌려주므로 화면은 그대로 그리면 된다.

## 근거

- Codex app-server 프로토콜(생성 스키마, `account/read`, `account/rateLimits/read`): https://github.com/pingdotgg/t3code/tree/main/packages/effect-codex-app-server (기준 커밋 `a57c2c9c`), 사용 예 https://github.com/pingdotgg/t3code/blob/main/apps/server/src/provider/CodexCliAuth.ts
- Codex 인증: https://learn.chatgpt.com/docs/auth.md
- Claude Code 인증 상태: https://code.claude.com/docs/en/cli-reference
- Antigravity 사용량·인증: https://antigravity.google/docs/cli/reference.md , https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-antigravity.md
- Gemini 개인 계정 중단: [조사 3.1](CONNECT_PROVIDERS.md)
