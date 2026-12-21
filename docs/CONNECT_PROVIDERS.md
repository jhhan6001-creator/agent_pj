# AI 도구 연결 조사: 설치·로그인 확인과 개인 구독 연동 범위

[공동 개발 기준서](../PROJECT_CONTEXT.md) · [개발 현황](DEVELOPMENT_STATUS.md) · [개인 AI 연결 결정](adr/004-hosted-personal-ai.md)

- 작성: Claude Code, 2026-12-14 KST. 기준 커밋 `085d4e9`(main).
- 범위: Windows에서 Codex, Antigravity, Claude Code(그리고 비교용 Gemini CLI)의 설치·로그인 상태를 확인하는 **공식** 방법과, 개인 구독을 사내 서비스(RD-AX 서버의 `내 AI 연결`)에 연동할 때의 약관상 허용 범위. 5장은 공동 제품 계획의 분담(Claude Code: 공급자 공식 지원과 T3 Code 재사용 검토)에 따른 T3 Code 재사용 검토다(2026-12-14 추가).
- 이 문서는 조사 기록이다. 법률 자문이 아니며, 최종 판단은 회사 법무·보안 담당과 각 공급자 약관 원문으로 한다.
- 코드·버전은 바꾸지 않았다. Connect 설치·인증·대시보드 구현은 Codex 작업 범위이며 이 문서는 그 작업이 참고할 근거만 제공한다.

## 0. 표기 규칙

| 표기 | 뜻 |
|---|---|
| **[실측]** | 이 조사 중 실제로 명령을 실행하거나 페이지를 열어 확인한 결과. 환경을 함께 적는다. |
| **[문서]** | 공식 문서·약관에 그렇게 적혀 있다는 뜻. 팀 Windows PC에서 직접 실행해 보지는 않았다. |
| **[판단]** | 문서를 근거로 한 이 문서 작성자의 해석. 공급자 확인이나 법무 검토가 필요하다. |

모든 근거 URL의 확인 날짜는 **2026-12-14(KST)** 이다. 페이지가 리디렉션된 경우 최종 URL을 적었다.

### 실제로 확인한 것과 하지 않은 것

- [실측] 클라우드 개발 컨테이너(Linux): `claude --version` → `2.1.346 (Claude Code)`. `codex`, `gemini`, `agy`는 설치되어 있지 않음(`command -v` 결과 없음).
- [실측] 아래 공식 페이지 본문을 직접 열어 읽었다. 일부(learn.chatgpt.com, antigravity.google, developers.google.com, docs.cloud.google.com, developers.googleblog.com, openai.com)는 개발 컨테이너 네트워크에서 차단되어 사용자 PC의 앱 내 브라우저로 읽었다. 로그인이 필요한 페이지는 열지 않았다.
- **하지 않음**: 팀 Windows PC·서버 PC에서 명령 실행, 실제 로그인, 유료 모델 호출, 인증 파일(`auth.json`, `.credentials.json`, `oauth_creds.json`, 키링 항목) 열람·복사. 따라서 Windows 관련 내용은 모두 [문서] 등급이다.

## 1. 요약

1. **Gemini CLI 개인 Google 로그인은 이미 중단됐다.** [문서] 2026-06-18부터 Gemini CLI와 Code Assist IDE 확장은 Code Assist for individuals(무료), Google AI Pro, Google AI Ultra 요청을 처리하지 않는다. 개인 계정의 후속 경로는 Antigravity다. 기업용(Code Assist Standard/Enterprise 라이선스, 유료 Gemini API 키, Vertex AI)은 계속 지원되지만 Code Assist Standard/Enterprise는 2026-10-09부터 신규 구매가 막혔다. → 현재 서버의 Gemini 브라우저 로그인 흐름(v0.92)은 개인 계정 팀원에게 동작하지 않을 가능성이 높다 [판단, 실계정 미확인].
2. **상태 확인 명령은 공식으로 존재한다.** Codex `codex login status`, Claude Code `claude auth status`(JSON, 종료 코드 0/1). Antigravity CLI와 Gemini CLI는 비대화형 로그인 상태 명령이 문서에 없고, 설치 확인은 `--version`으로 한다.
3. **개인 구독 공유·대리 사용은 세 회사 모두 금지한다.** 계정·자격 증명을 타인과 공유하거나, 공급자 공식 런타임 밖에서 OAuth 토큰을 쓰거나, 여러 사용자의 권한을 모으는 행위는 금지다. 허용되는 것은 "각 팀원이 **자기** 계정으로, **수정하지 않은 공식 CLI**에, **공급자 자체 로그인 흐름**으로 로그인"하는 형태에 가깝다. 사내 서버가 이를 대신 실행하는 것은 공급자별로 허용 정도가 다르다(3장).
4. **T3 Code는 통째로 가져오지 않고 설계와 짧은 부분만 참고하는 것을 권한다(5장).** MIT 라이선스라 재사용은 가능하지만, 개인 1인용 제어판 구조와 대형 TypeScript 코드베이스가 RD-AX의 회사 승인·Python 서버 구조와 맞지 않는다.
5. **자동화·공용 환경에는 API 키(또는 기업용 토큰)가 공식 권장 경로다.** OpenAI는 CI 같은 공유 환경에 API 키를, Anthropic은 제품·서비스를 만드는 개발자에게 API 키를, Google은 제3자 도구에 Vertex AI·AI Studio 키를 안내한다.

## 2. Windows에서 설치·로그인 상태 확인

어느 도구든 **인증 파일을 직접 열지 말고** 아래 명령의 출력과 종료 코드로 판단한다. 출력에 이메일이 나올 수 있으므로 로그·대시보드에 그대로 남기지 않는다.

### 2.1 Codex CLI (OpenAI)

| 항목 | 공식 방법 | 등급 |
|---|---|---|
| 설치 | PowerShell 독립 설치 스크립트(`https://chatgpt.com/codex/install.ps1`, `-Release`로 버전 고정 가능) 또는 `npm install -g @openai/codex@<버전>`. 독립 설치기는 `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin`과 **사용자 PATH**에 설치한다. SYSTEM 계정으로 실행하면 SYSTEM 프로필에 설치된다. | [문서] |
| 설치 확인 | `Get-Command codex` 로 실행 파일 위치(독립/npm 중복 여부), `codex --version` 으로 버전. "관리 도구가 성공을 보고해도 직원 계정에서 확인하라"고 명시. | [문서] |
| 로그인 | `codex login`(브라우저), 헤드리스는 `codex login --device-auth`(베타, 개인 계정은 ChatGPT 보안 설정·워크스페이스는 관리자 권한에서 장치 코드 로그인 허용 필요), API 키는 `codex login --with-api-key`(stdin). | [문서] |
| 로그인 상태 | `codex login status` 가 활성 인증 방식을 보여준다. `codex logout` 으로 해제. | [문서] |
| 자격 증명 저장 | `~/.codex/auth.json`(평문) 또는 OS 자격 증명 저장소. `cli_auth_credentials_store = file|keyring|auto|ephemeral`. `auth.json`은 비밀번호처럼 취급하라고 명시. | [문서] |
| 관리 제한 | `forced_login_method = "chatgpt"|"api"`, `forced_chatgpt_workspace_id` 로 로그인 방식·워크스페이스 강제. 불일치 시 로그아웃 후 종료. | [문서] |
| 진단 | `codex login` 실행 시 로그 디렉터리에 `codex-login.log` 생성. 사내 TLS 프록시면 `CODEX_CA_CERTIFICATE`. | [문서] |

근거
- Authentication(Codex CLI): https://learn.chatgpt.com/docs/auth.md (요청 URL https://developers.openai.com/codex/auth 에서 리디렉션)
- Deploy the Windows app and Codex CLI: https://learn.chatgpt.com/docs/enterprise/windows-deployment.md
- Codex 저장소 README(Windows 설치 명령): https://github.com/openai/codex/blob/main/README.md

참고: 저장소 `docs/install.md`는 아직 "Windows 11 via WSL2"를 요구사항으로 적고 있으나, 최신 공식 배포 문서는 네이티브 Windows 설치와 Windows 샌드박스를 안내한다. 두 문서가 다르므로 [실사용 미확인]이다.

### 2.2 Antigravity CLI (`agy`, Google)

| 항목 | 공식 방법 | 등급 |
|---|---|---|
| 설치 | PowerShell `irm https://antigravity.google/cli/install.ps1 \| iex` 또는 CMD `curl -fsSL https://antigravity.google/cli/install.cmd -o install.cmd && install.cmd && del install.cmd`. 데스크톱 앱은 Windows 10(64bit)/11용 `.exe`. 설치 플래그 `--skip-path`, `--skip-aliases`. | [문서] |
| 설치 확인 | 새 터미널에서 `agy --version`. | [문서] |
| 로그인 | `agy` 실행 후 로그인 방식 선택: 개인 계정은 **Google OAuth**, Gemini Enterprise·종량제는 **Use a Google Cloud project**. SSH에서는 URL+코드 수동 흐름. API 키는 `~/.gemini/antigravity-cli/settings.json`의 `"modelProvider": "gemini"` + `GEMINI_API_KEY`. ADC는 `AGY_ADC_AUTH=true`. | [문서] |
| 로그인 상태 | **비대화형 상태 명령은 문서에 없다.** 문서상 저장된 토큰 프로필이 있으면 브라우저 없이 자동 인증되고, 화면 헤더에 계정 이메일(API 키 사용 시 키 표시)이 나온다. `/credits`로 남은 크레딧 확인, `/logout`으로 키링의 프로필 삭제. `agy remote-control status`는 원격 제어 데몬 상태이지 로그인 상태가 아니다. | [문서] |
| 자격 증명 저장 | Windows 자격 증명 관리자(OS 키링). App·CLI·IDE 확장이 같은 인증 계층을 공유한다. | [문서] |

근거
- 인증(Authenticate, CLI 탭): https://antigravity.google/docs/install/?tab=cli (요청 URL https://antigravity.google/docs/cli/install 에서 리디렉션)
- 빠른 시작: https://antigravity.google/docs/getting-started.md
- CLI 참조: https://antigravity.google/docs/cli/reference.md

[판단] 서버에서 "연결됨"을 자동 판정하려면 현재로서는 짧은 헤드리스 호출의 성공 여부를 볼 수밖에 없다. 이는 할당량·비용을 쓰므로 Connect 구현 시 호출 빈도를 제한해야 한다.

### 2.3 Claude Code (Anthropic)

| 항목 | 공식 방법 | 등급 |
|---|---|---|
| 설치 | PowerShell `irm https://claude.ai/install.ps1 \| iex`, CMD `install.cmd` 방식, 또는 `winget install Anthropic.ClaudeCode`(자동 업데이트 없음). Windows 10 1809+ / Server 2019+. 관리자 권한 불필요. Git for Windows는 선택(없으면 PowerShell 도구 사용). | [문서] |
| 설치 확인 | `claude --version`. 상세 점검은 `claude doctor`(세션을 시작하지 않는 읽기 전용 진단). | [문서]·[실측: Linux 컨테이너에서 `--version` = 2.1.346] |
| 로그인 | `claude auth login`(`--console`이면 API 과금용 Console 로그인), 세션 안에서는 `/login`. | [문서] |
| 로그인 상태 | `claude auth status` — JSON 출력, **로그인 시 종료 코드 0, 아니면 1**. `authMethod`는 `none`·`claude.ai`·`oauth_token`·`api_key`·`api_key_helper`·`third_party`. `--text`는 사람이 읽는 형식이며 v2.1.318+에서 `Sign-in ends` 줄로 만료 예상일 표시. 세션 안 `/status`. | [문서] |
| 자격 증명 저장 | Windows: `%USERPROFILE%\.claude\.credentials.json`(사용자 프로필 ACL 상속). `CLAUDE_CONFIG_DIR`로 계정별 분리 가능. | [문서] |
| 관리 제한 | 관리 설정 `forceLoginMethod`, `forceLoginOrgUUID`, `allowedProviders`. | [문서] |

근거
- Authentication: https://code.claude.com/docs/en/authentication
- CLI reference: https://code.claude.com/docs/en/cli-reference
- Set up Claude Code: https://code.claude.com/docs/en/setup

### 2.4 비교용: Gemini CLI (Google)

| 항목 | 공식 방법 | 등급 |
|---|---|---|
| 설치 | `npm install -g @google/gemini-cli`(또는 `npx @google/gemini-cli`). 권장 OS에 Windows 11 24H2+. | [문서] |
| 설치 확인 | `gemini --version`(`-v`). | [문서] |
| 로그인 방식 | Sign in with Google(개인·조직 계정), `GEMINI_API_KEY`(AI Studio), Vertex AI(ADC·서비스 계정·Google Cloud API 키, `GOOGLE_CLOUD_PROJECT`·`GOOGLE_CLOUD_LOCATION` 필수). 회사·학교·Workspace 계정은 `GOOGLE_CLOUD_PROJECT` 필요. | [문서] |
| 로그인 상태 | **비대화형 상태 명령은 문서에 없다.** 대화형 `/auth`(인증 방식 변경 대화상자), `/about`(버전 정보). | [문서] |
| 관리 제한 | 시스템 `settings.json`의 `security.auth.enforcedType`으로 인증 방식 강제, `GEMINI_CLI_HOME`으로 공유 환경 사용자 격리. | [문서] |

근거
- Authentication: https://github.com/google-gemini/gemini-cli/blob/main/docs/get-started/authentication.mdx
- Installation: https://github.com/google-gemini/gemini-cli/blob/main/docs/get-started/installation.mdx
- Commands / CLI reference: https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/commands.md , https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/cli-reference.md
- Enterprise: https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/enterprise.md

## 3. 개인 구독을 사내 서비스에 연동할 수 있는 범위

### 3.1 Google: 개인 계정 Gemini CLI와 기업용 Gemini CLI 구분

| 구분 | 계정·과금 | 적용 약관 | 2026-12-14 현재 Gemini CLI 사용 가능 여부 |
|---|---|---|---|
| 개인 Google 계정, 무료(Code Assist for individuals) | Gmail 등 개인 계정 | Google 서비스 약관 + Code Assist for individuals 개인정보 고지 | **중단** (2026-06-18부터 요청 미처리) [문서] |
| 개인 Google 계정 + Google AI Pro/Ultra | 개인 구독(Google One) | Google 서비스 약관 + Google One 추가 약관 | **중단** (2026-06-18부터) [문서] |
| Workspace 계정 + Code Assist Standard/Enterprise 라이선스 | 조직 좌석 라이선스, `GOOGLE_CLOUD_PROJECT` 필요 | Google Cloud Platform 약관 | 계속 지원. 단 2026-10-09부터 신규 구매 불가, 연간 갱신 2027-01-31·월간 갱신 2027-12-31까지, Gemini Enterprise의 Code Assist 권한은 2027-03-31까지 [문서] |
| Workspace 계정, Code Assist 라이선스 없음 | — | — | Workspace AI Standard/Plus 등은 Gemini CLI 지원 등급이 아니라고 명시 [문서] |
| Gemini API 키(AI Studio) | 무료/유료 | Gemini API 약관(무료·유료 서비스 조항이 다름) | 계속 지원. 공지상 기업용은 "유료" 키로 계속 접근 가능 [문서] |
| Vertex AI(Gemini Enterprise Agent Platform) | Google Cloud 프로젝트 종량제 | Google Cloud 서비스 약관 | 계속 지원 [문서] |

추가로 Gemini CLI 문서는 다음을 명시한다 [문서].
- 제3자 소프트웨어·도구·서비스가 Gemini CLI의 OAuth 인증을 "수확하거나 편승"해 백엔드에 접근하는 것은 약관 위반이며 계정 정지 사유가 될 수 있다. 제3자 에이전트에서 Gemini를 쓰려면 Vertex AI 또는 AI Studio API 키를 쓰라고 안내한다.
- 조직이 관리하는 Google 계정은 관리자가 개인용 Code Assist 접근을 허용하지 않을 수 있다.

Antigravity(개인 Google 계정의 후속 경로) [문서]
- 개인 계정(무료, Google AI Pro/Ultra)은 Antigravity 서비스 약관이 적용되고 조직 관리 기능이 없다. Workspace 플랜에는 Antigravity 요금제가 포함되지 않는다(제한된 기본 할당량만). 조직용은 Google Cloud 프로젝트 종량제 또는 Gemini Enterprise(Google Cloud 약관)다.
- Antigravity 약관은 (a) 공식 Antigravity 런타임 밖의 제3자 소프트웨어에서 OAuth 토큰 등 자격 증명을 직접 쓰는 행위, (b) 런타임을 수정·우회하거나 외부 에이전트 루프용 원시 모델 프록시로 쓰는 행위, (c) **여러 사용자 간에 개인 권한을 공유·풀링·재판매하는 행위**를 금지한다. 반면 수정하지 않은 런타임을 지원 인터페이스로 쓰는 것(ACP로 제3자 UI에 감싸기, 다른 런타임에서 도구·서브에이전트로 호출, **헤드리스 모드 CLI 사용**, MCP·스킬·훅 등)은 허용한다고 명시한다.
- 비즈니스용 Gemini 또는 Google Cloud로 접근하면 관리자가 수락한 약관이 적용된다.

[판단] RD-AX 적용
- 서버에서 팀원 개인 Google 계정으로 Gemini CLI에 로그인시키는 현재 흐름은 공급자 측에서 더 이상 요청을 처리하지 않으므로, 기능적으로 유지할 근거가 약하다. 실계정 1명으로 실패 메시지를 확인한 뒤 안내 문구 또는 비활성화를 Connect 작업에서 결정할 필요가 있다.
- 개인 Google 계정을 계속 쓰려면 Antigravity CLI가 대안이지만, 서버가 여러 팀원 계정의 실행을 대신 관리하는 구조가 (c) "개인 권한 공유·풀링"에 해당하지 않는지는 회색 지대다. 각 팀원이 자기 PC에서 자기 계정으로 `agy`를 헤드리스로 실행하는 워커 방식이 약관 문구에 더 가깝다.
- 회사 업무 데이터를 넣는 용도라면 Google Cloud 약관이 적용되는 Vertex AI·Gemini Enterprise 또는 유료 Gemini API 키가 안전하다. 무료 Gemini API·개인 계정은 상호작용 데이터가 제품 개선에 쓰일 수 있다는 고지가 있다(Antigravity 약관, Gemini CLI 약관 표).

근거
- Gemini Code Assist 소비자 계정(중단 안내, 최종 업데이트 2026-10-10 UTC): https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals?hl=ko (요청 URL https://developers.google.com/gemini-code-assist/resources/faqs 에서 리디렉션)
- Google Developers Blog, "Transitioning Gemini CLI to Antigravity CLI"(2026-05-19): https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/
- Gemini Code Assist Standard and Enterprise subscriptions(최종 업데이트 2026-12-10 UTC): https://docs.cloud.google.com/gemini/docs/codeassist/sunset?hl=en
- Gemini CLI 약관·개인정보: https://github.com/google-gemini/gemini-cli/blob/main/docs/resources/tos-privacy.md
- Gemini CLI FAQ: https://github.com/google-gemini/gemini-cli/blob/main/docs/resources/faq.md
- Gemini CLI 할당량·요금(개인/조직 등급): https://github.com/google-gemini/gemini-cli/blob/main/docs/resources/quota-and-pricing.md
- Antigravity 서비스 약관: https://antigravity.google/terms/
- Antigravity for Google Workspace accounts: https://antigravity.google/docs/workspace.md
- Antigravity Enterprise: https://antigravity.google/docs/enterprise.md

주의: Gemini CLI 저장소 문서(GitHub main)는 여전히 "개인 Google 계정 로그인을 권장"한다고 적혀 있어, 위 중단 공지와 충돌한다. 공지·Cloud 문서가 더 최근이고 구체적이므로 이 문서는 공지를 우선했다.

### 3.2 OpenAI: ChatGPT 구독으로 Codex 사용

[문서]
- 개인 이용약관(한국 등 EEA·스위스·영국 외 지역, 발효 2026-01-01): 계정 자격 증명을 공유하거나 계정을 타인에게 제공할 수 없다. 서비스 데이터·출력을 자동·프로그래밍 방식으로 추출하거나, 요금 한도를 회피하는 행위를 금지한다. ChatGPT Enterprise·API 등 비즈니스 서비스에는 별도 사업자 약관이 적용된다.
- Codex 인증 문서: ChatGPT 로그인은 구독 사용, API 키는 사용량 과금이며 로그인 방식에 따라 관리 통제와 데이터 처리 정책이 달라진다. **CI/CD 같은 프로그래밍 방식 워크플로에는 API 키를 쓰라**고 하고, 신뢰할 수 없는 공개 환경에 Codex 실행을 노출하지 말라고 한다. 요금 페이지도 API 키를 "CI 같은 공유 환경의 자동화"용으로 소개한다.
- ChatGPT Enterprise 워크스페이스는 관리자가 허용한 구성원에게 **Codex 액세스 토큰**을 발급해 신뢰된 스크립트·스케줄러·사설 CI에서 쓰게 할 수 있다.
- 헤드리스 장치 로그인 대안으로 자기 `auth.json`을 자기 다른 머신에 복사하는 방법을 문서가 안내하지만, 비밀번호처럼 취급하라고 경고한다.

[판단] RD-AX 적용
- 팀원이 자기 ChatGPT 계정으로 서버의 격리된 `CODEX_HOME`에 직접 장치 코드 로그인하는 현재 흐름은 "자격 증명 공유"보다는 본인 사용에 가깝지만, 서버가 다른 사용자의 요청을 그 계정으로 실행하면 공유에 해당할 수 있다. 계정 소유자 본인의 요청에만 쓰도록 격리하는 것이 최소 조건이다.
- 회사 업무용 공용 자동화는 API 키(사업자 약관) 또는 Business/Enterprise 워크스페이스와 액세스 토큰이 공식 경로다.

근거
- OpenAI 이용약관(ROW): https://openai.com/policies/row-terms-of-use/ (한국어 페이지 https://openai.com/ko-KR/policies/row-terms-of-use/ 로 열림)
- Codex Authentication: https://learn.chatgpt.com/docs/auth.md
- Pricing: https://learn.chatgpt.com/docs/pricing.md

### 3.3 Anthropic: Claude 구독으로 Claude Code 사용

[문서]
- Free·Pro·Max·Ultra는 소비자 약관, Team·Enterprise·API는 상용 약관이 적용된다.
- 소비자 약관(발효 2025-10-08): 로그인 정보·API 키·자격 증명을 타인과 공유하거나 계정을 타인이 쓰게 할 수 없다. API 키로 접근하는 경우나 별도 허용된 경우를 제외하고 봇·스크립트 등 자동화 수단으로 서비스에 접근할 수 없다.
- Claude Code 법률·준수 문서: OAuth(구독) 인증은 구독 구매자의 일반적인 Claude Code·Anthropic 앱 사용을 위한 것이다. 제품·서비스를 만드는 개발자는 Console API 키나 클라우드 공급자를 써야 하며, 제3자 개발자가 자기 앱에 Claude.ai 로그인을 제공하거나 사용자 대신 Free/Pro/Max/Ultra 자격 증명으로 요청을 라우팅하거나, Claude.ai 자격 증명·세션 토큰을 수집·저장·중개하는 것을 허용하지 않는다.
- 같은 문서는 상용 약관에 동의한 고객이 **수정하지 않은 Claude Code**를 호스팅하고 최종 사용자가 자기 구독으로 로그인하는 것은 막지 않는다고 하면서, 바이너리 무수정·인증 방식 유지·사용량 대리 결제/재판매 금지를 조건으로 둔다.

[판단] RD-AX 적용
- 현재 서버에서 Claude 구독 로그인을 막아 둔 결정(v0.92)은 위 조항과 일치한다. 서버에서 Claude를 쓰려면 팀·회사 명의 Console API 키나 Team/Enterprise가 맞다. 구독 로그인 호스팅을 검토한다면 상용 약관 동의가 전제라 법무 확인이 필요하다.
- 팀원 PC에서 본인이 Claude Code에 로그인해 본인이 쓰는 것은 일반 사용 범위다.

근거
- Legal and compliance: https://code.claude.com/docs/en/legal-and-compliance
- Consumer Terms of Service: https://www.anthropic.com/legal/consumer-terms
- Authentication: https://code.claude.com/docs/en/authentication

### 3.4 공급자별 요약

| | 본인 PC에서 본인 구독 | 사내 서버가 팀원 본인 구독으로 실행 | 구독 계정 하나를 여러 명이 공유 | 공식 권장 자동화 경로 |
|---|---|---|---|---|
| OpenAI Codex | 허용 [문서] | 회색, 본인 요청만 격리 필요 [판단] | 금지 [문서] | API 키, Enterprise 액세스 토큰 [문서] |
| Google Gemini CLI | 개인 계정은 서비스 중단 [문서] | 개인 계정은 서비스 중단 [문서] | 금지(OAuth 편승) [문서] | 유료 Gemini API 키, Vertex AI, Code Assist Standard/Enterprise(판매 종료 예정) [문서] |
| Google Antigravity | 허용 [문서] | 회색, 권한 공유·풀링 금지 조항 [판단] | 금지 [문서] | Google Cloud 프로젝트, Gemini Enterprise, Gemini API 키 [문서] |
| Anthropic Claude Code | 허용 [문서] | 상용 약관 동의 시 조건부, 현재 차단이 안전 [판단] | 금지 [문서] | Console API 키, Team/Enterprise, 클라우드 공급자 [문서] |

## 4. Connect 작업에 넘길 확인 항목

이 문서는 코드를 바꾸지 않는다. Connect 구현(Codex 작업)에서 판단할 항목만 남긴다.

- [ ] 서버 PC에서 개인 Google 계정 1명으로 Gemini CLI 로그인을 시도해 실제 오류 문구를 기록한다(유료 호출 없음). 결과에 따라 개인 계정 안내 문구 또는 Antigravity 전환을 결정한다.
- [ ] Codex 상태 판정은 `codex login status` 출력·종료 코드로, Claude Code는 `claude auth status` 종료 코드로 한다. 인증 파일을 읽어 판정하지 않는다.
- [ ] Antigravity를 추가한다면 비대화형 상태 명령이 없으므로 판정 방법과 호출 비용을 먼저 정한다.
- [ ] 회사 법무·보안과 3.4 표의 "회색" 항목을 확인한다. 특히 서버가 팀원 개인 구독을 대신 실행하는 구조.

## 5. T3 Code 재사용 검토

[공동 기준서](../PROJECT_CONTEXT.md)의 병렬 작업 조율(PR 24로 병합)에 따라 Claude Code가 검토했다. 결론은 **포크하거나 내장하지 않고, 상태 판정·권한·Windows 운영 방식을 설계 참고로 쓰고 필요한 짧은 부분만 출처를 밝혀 옮기는 것**이다. 코드는 바꾸지 않았고 채택 여부는 Connect 통합 담당(Codex)과 사용자가 정한다. 5.4의 1·2번은 [공급자 연결 상태 계약안](CONNECT_PROVIDER_STATUS.md)으로 구체화했다.

### 5.1 확인한 기준과 방법

- [실측] 2026-12-14 KST, 저장소 https://github.com/pingdotgg/t3code main `a57c2c9c`(2026-12-13 커밋)를 얕게 복제해 README, `docs/internals`, `docs/user`, `apps/server/src/provider`의 일부를 읽었다. 빌드·실행·설치는 하지 않았다.
- [실측] 라이선스는 MIT(Copyright 2026 T3 Tools Inc.). README는 MIT가 **소스 코드에만** 적용되고 T3 Code 이름·로고·아이콘은 쓸 수 없으며, 포크는 자체 브랜드와 "비공식" 표시가 필요하다고 명시한다.
- [실측] 구성: TypeScript(Effect) 모노레포, Electron 데스크톱, 웹, iOS·Android 앱, 서버(`apps/server`, 패키지 버전 0.1.16, Node 22.16+). `apps`·`packages`의 `.ts` 파일만 약 186만 줄이다.

### 5.2 T3 Code가 하는 일과 RD-AX Connect와의 차이

| 항목 | T3 Code [문서] | RD-AX Connect 계획 | 맞음 여부 [판단] |
|---|---|---|---|
| 목적 | 개인이 자기 PC의 코딩 에이전트(Claude Code, Codex, Antigravity, ACP 에이전트 등)를 웹·데스크톱·폰에서 조작 | 회사 승인을 받은 팀원 PC를 연구 엔진의 실행 기기로 등록 | 목적이 다름 |
| 신원 | 기기 소유자 1인. 원격 연결은 T3 Connect(Clerk 계정, T3 운영 릴레이) 또는 LAN·Tailscale·SSH 페어링 | 회사 로그인, 관리자 승인, 역할·정지 상태를 서버가 판정 | 다름. 관리자 승인 모델이 없음 |
| 공급자 인증 | 각 CLI의 자체 로그인 흐름을 실행하고 자격 증명은 CLI가 보관. 계정별로 `CODEX_HOME`·`CLAUDE_CONFIG_DIR` 분리 | 개인 AI 인증은 PC에서 관리, 관리자는 상태만 봄 | 맞음 |
| 정책 | 기기별 managed policy(Windows는 HKLM 레지스트리·GPO 또는 `C:\Program Files\T3Code\policy.json`)로 허용 공급자, 최대 권한 모드, 원격 접근, 업데이트 채널 제한 | 관리자 콘솔에서 서버가 승인·권한 판정 | 개념은 맞음, 배포 방식은 다름 |
| Windows 상주 | 작업 스케줄러로 창 없이 실행, 로그인 중에만 동작, 종료 시 재시작 | 트레이·자동 시작 선택(1.5 / 0.5) | 참고 가능 |
| 설치 파일 | NSIS 설치기, Azure Trusted Signing 서명, winget·scoop 배포 | 서명된 설치 파일(1.5 / 0.5) | 참고 가능 |
| 이름 | 원격 연결 기능 이름이 **T3 Connect** | 제품 이름이 **Connect** | 혼동 주의 |

### 5.3 재사용 방식 비교

| 방식 | 내용 | 장점 | 문제 | 권장 |
|---|---|---|---|---|
| A. 포크해서 RD-AX Connect로 개조 | T3 Code를 자체 브랜드로 바꿔 배포 | 데스크톱·모바일·공급자 어댑터를 한 번에 확보 | 코드량과 Effect·Electron·Node 기술 부담, 매일 바뀌는 0.x 추적, 브랜드 교체 의무, Clerk·릴레이를 회사 승인 모델로 바꾸는 큰 개조, 팀원 PC 설치 크기 증가 | 아니오 |
| B. 팀원 PC에 T3 Code를 그대로 설치하고 RD-AX가 MCP로 호출 | T3의 `/mcp`(OAuth)에 RD-AX가 붙어 `t3_thread_launch` 등으로 작업 위임 | 직접 만들 코드가 적음 | 클라우드에서 부르려면 T3 Connect(외부 계정·릴레이)가 필요해 회사 보안 검토 대상, 관리자 승인·정지를 RD-AX가 강제할 수 없음, 설치 부담 추가 | 지금은 아니오. 개인 실험용으로만 |
| C. 설계 참고와 짧은 코드 이식 | 아래 5.4 항목을 RD-AX 워커(Python)와 서버에 맞게 다시 구현 | 현재 구조 유지, 설치 부담 없음 | 직접 구현과 시험 필요 | **예** |

### 5.4 가져올 만한 것 (방식 C)

각 항목의 근거 위치는 위 기준 커밋의 경로다.

1. **공급자 상태 판정은 공식 인터페이스로, 인증 파일은 읽지 않는다.** [실측: 코드]
   - Codex: 짧게 띄운 `codex app-server`에 JSON-RPC `account/read`, 로그인은 `account/login/*`로 하고 `auth.json`은 CLI가 계속 소유한다(`apps/server/src/provider/CodexCliAuth.ts`). 문자열을 파싱하는 `codex login status`보다 구조화된 결과를 얻는다.
   - Claude Code: `claude auth status --json`과 종료 코드(`ClaudeAuth.ts`).
   - Antigravity: 공식 ACP 에이전트로 세션을 시작해 성공하면 인증됨으로 표시하고, 한도는 `agy usage`로 읽는다(`AntigravityProvider.ts`, `docs/user/providers-antigravity.md`). 2.2절의 "비대화형 상태 명령 없음" 문제에 대한 실제 해법이다. 세션 시작이 할당량을 쓰는지는 미확인이다.
   - [판단] 현재 RD-AX `core/hosted_cli.py`의 `account_hint`는 `auth.json`의 `id_token`과 `.gemini/google_accounts.json`을 직접 읽어 이메일을 표시한다. T3 Code는 공급자 로그인 파일에서 신원을 만들지 말라는 규칙을 둔다(`docs/internals/08_product-analytics.md`). Connect 0.4(공급자별 연결 상태)에서 공식 인터페이스로 바꾸는 것을 Codex에 제안한다.
2. **상태 확인은 수동(passive)으로 유지한다.** 백그라운드 점검은 MCP 서버 시작, 훅 실행, 로그인 흐름을 일으키는 세션을 열지 않고 무거운 점검은 사용자가 누를 때만 한다(`docs/internals/03_providers.md`). 관리자 화면의 "최근 성공·확인 시각" 설계에 그대로 맞다.
3. **계정별 격리.** 공급자 인스턴스마다 `CODEX_HOME`·`CLAUDE_CONFIG_DIR`을 분리하고, 인스턴스가 설정하지 않은 주변 자격 증명(환경 변수)은 제거한다. 홈 디렉터리를 바꾸지 말고 공급자 전용 변수만 쓰라고 한다(키체인 경로 보존).
4. **업데이트는 설치 주체가 확실할 때만.** 실행 파일 경로로 설치 방식을 확인하고, 애매하거나 고정된 설치는 수동으로 둔다(`03_providers.md`). Connect가 팀원 CLI를 자동 업데이트할 때의 규칙으로 쓸 수 있다.
5. **기기 연결과 권한.** 1회용 페어링 코드, 권한 범위를 좁히기만 하는 위임, 기기 승인 코드(10분), 세션 목록에 비밀값 미노출, 웹소켓 URL에 장기 토큰을 넣지 않는 단기 티켓(`docs/internals/04_environment-auth.md`, `docs/user/remote-access.md`). Connect 0.1(기기 등록·해제)과 1.3(기기 접근 통제)의 점검표로 쓸 수 있다. 현재 eztem-worker는 개인 토큰을 명령행 또는 `.env`로 받는다.
6. **기기 정책.** 관리자가 허용 공급자·최대 권한 모드·원격 접근을 잠그는 JSON 정책과 검증 명령(`t3 policy check`), 정책이 잘못되면 시작을 거부하는 동작(`docs/user/managed-policy.md`). RD-AX는 서버가 판정하므로 그대로 쓰지 않고, 서버가 내려주는 기기별 허용 목록의 필드 설계에 참고한다.
7. **Windows 상주 방식.** 작업 스케줄러 이름 규칙, 창 없이 실행, 로그인 중에만 동작하고 로그아웃 대신 화면 잠금을 안내(`docs/user/background-service.md`). RD-AX 서버도 이미 작업 스케줄러(`RD-AX-Core-24H`)를 쓰므로 Antigravity의 트레이·자동 시작 설계와 함께 볼 자료다.

### 5.5 이식할 때 지킬 조건

- 옮기는 코드가 짧은 설계·로직 수준이어도, 파일 머리에 원 저장소·커밋·MIT 고지를 남기고 저장소에 `third_party/LICENSE-t3code` 같은 고지 파일을 둔다 [판단].
- T3 Code 이름·로고·아이콘·"T3 Connect" 표현을 RD-AX 화면과 설치 파일에 쓰지 않는다 [문서].
- T3 Code의 "ChatGPT 계정 연결"(자체 Codex 런타임에 ChatGPT 로그인)은 3.2절의 OpenAI 약관 검토 대상과 겹치므로 그대로 따라 하지 않는다. RD-AX는 공식 CLI의 자체 로그인만 쓴다 [판단].

### 5.6 Connect 작업에 넘길 확인 항목

- [ ] Codex(통합 담당): 5.4의 1·2번을 Connect 0.4 공급자 상태 설계에 반영할지 결정한다. 특히 `account_hint`의 인증 파일 직접 읽기 교체.
- [ ] Codex: Connect 0.1 기기 등록 API를 정할 때 5.4의 5번(1회용 코드, 단기 티켓, 비밀값 미노출)을 점검표로 쓴다.
- [ ] Antigravity: 트레이·자동 시작 설계 시 5.4의 7번과 T3 Code의 Windows 설치기 구성을 참고한다.
- [ ] 팀 Windows PC 1대에서 `codex app-server`의 `account/read`가 로그인 상태를 돌려주는지 실측한다(유료 호출 없음).
- [ ] 방식 B(팀원 PC에 T3 Code 설치)를 실험하려면 T3 Connect 사용 여부를 회사 보안 담당과 먼저 확인한다.

근거
- 저장소와 라이선스: https://github.com/pingdotgg/t3code (README의 License, Trademarks and forks)
- 구조: https://github.com/pingdotgg/t3code/blob/main/docs/internals/01_architecture.md
- 공급자 경계와 수동 점검: https://github.com/pingdotgg/t3code/blob/main/docs/internals/03_providers.md
- 환경 인증: https://github.com/pingdotgg/t3code/blob/main/docs/internals/04_environment-auth.md
- T3 Connect 릴레이: https://github.com/pingdotgg/t3code/blob/main/docs/internals/06_t3-connect.md
- 원격 접근: https://github.com/pingdotgg/t3code/blob/main/docs/user/remote-access.md
- 기기 정책: https://github.com/pingdotgg/t3code/blob/main/docs/user/managed-policy.md
- 백그라운드 서비스: https://github.com/pingdotgg/t3code/blob/main/docs/user/background-service.md
- 외부 에이전트 MCP: https://github.com/pingdotgg/t3code/blob/main/docs/user/outside-agents.md
- 공급자별 안내: https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-codex.md , https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-claude.md , https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-antigravity.md

## 6. 재검토 조건

공급자 약관·인증 문서가 바뀌거나, Gemini Code Assist Standard/Enterprise 판매 종료 일정(2027-01-31, 2027-03-31, 2027-12-31)에 도달하거나, 팀 Windows PC에서 실측해 문서와 다른 결과가 나오면 이 문서를 갱신하고 확인 날짜를 바꾼다. T3 Code는 0.x 단계로 매일 바뀌므로 5장의 코드 위치·동작은 재사용 착수 시점에 기준 커밋을 다시 확인한다.

## 7. 개인 Gemini 실행 정책 검토 기록

[ADR 032](adr/032-connect-providers.md)에서 개인 PC의 공식 Antigravity CLI 사용 경로를 추가했다. 서버의 기업용 Gemini CLI와 별도이다.

| 검토 항목 | 상태 |
|---|---|
| 계획서가 인용한 2026-12-01 개정 FAQ 원문과 이후 변경 여부 | 관리자 확인 전 |
| 개인 Google AI 구독 또는 Workspace 계약에서 본인 PC의 ACP 실행 및 팀 과제 결과 전송 허용 여부 | 확인 전 |
| 검토자 · 확인 날짜 · 공식 원문 주소 · 적용 계정 범위 | 미기록 |
| 실행과 자동 설치 | 기본 차단 |

관리자가 원문을 확인해 위 표를 갱신한 후에만 서버 환경에 `RDAX_AGY_TERMS_CONFIRMED=1`을 설정한다. 이후 기본적으로 등록된 팀원은 본인 PC에서 연결할 수 있다. 관리자는 계정별로 사용을 차단하거나 자동 설치를 별도로 허용할 수 있다. PC에서 설치할 때마다 당사자의 승인이 필요하다. 약관 변경 시 해당 변수의 설정을 지우고 서버를 재시작하거나 개별 권한을 해제한다.
