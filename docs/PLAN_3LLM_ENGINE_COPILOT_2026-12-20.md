# RD-AX 개선 계획안 — 개인 구독 LLM 3종 연결 · AX 코어 엔진 실무화 · 코파일럿 추천 알고리즘 v2

- 작성: 2026-12-20 KST · Claude Code (Opus 5.5) · 프로젝트 스레드 요청(노력 max)
- 기준: main `6c88626` (Core PR 5, #86) = Platform 4.5.0 / Engine 4.2.0 / Connect 0.10.5
- 독자: 이 계획을 구현할 코딩 에이전트와 팀장. 문서만 있고 제품 코드는 바꾸지 않았다.
- 근거 표기: 「확인」은 이 환경에서 직접 읽거나 실행한 것, 「자료」는 검색 결과 · 2차 자료, 「추정」은 근거가 약한 판단이다.

---

## 0. 이 문서를 쓰는 방법 (구현 에이전트용)

1. 작업 전후 절차는 [공동 개발 기준서](../PROJECT_CONTEXT.md)를 그대로 따른다. 시작할 때 개발 현황 · 버전 원본 · 구조도 · ADR을 읽고, 마칠 때 이력 · 버전 · 개발 현황 · `git diff --check`를 맞춘다.
2. 각 PR 절은 「목표 → 범위(파일) → 설계 → 수용 기준 → 테스트 → 미검증 · 위험 → 되돌리기」 순서다. 수용 기준을 모두 만족해야 PR을 연다.
3. 새 동작은 기능 플래그로 넣고 기본값은 `off` 또는 `shadow`로 시작한다(4.3.0 `RDAX_COPILOT_COMMITMENTS`와 같은 관례). 화면에 보이는 변화는 플래그를 `on`으로 바꾸는 별도 결정으로 연다.
4. 버전 번호는 병합 순서에 따라 바뀐다. 아래 번호는 현재 main 기준 제안이며 통합 담당이 다시 매긴다.
5. 바꾸지 않는 원칙
   - 개인 구독은 본인 계정 · 본인 PC · 수정하지 않은 공식 실행 파일 · 공급자의 공식 로그인 흐름으로만 쓴다. 서버는 구독 토큰을 보관하거나 중계하지 않는다(ADR 011 · 015 · 016).
   - 한 팀원의 구독으로 다른 팀원의 요청을 처리하지 않는다(ADR 017, owner-only 라우팅).
   - 외부 발송 · 업무 배정 · 승인은 자동 실행하지 않는다(ADR 024 `forbid`). 기판 쓰기(flash)는 영구 금지다(ADR 029).
   - 키 · 토큰 · 실제 연구 원문을 커밋 · 인수인계에 남기지 않는다. 테스트는 합성 자료를 쓴다.
   - Connect는 Windows 기본 csc(C# 5)로 컴파일된다. `catch` · `finally` 안의 `await`, 문자열 보간, `?.`, `nameof`, 식 본문 멤버를 쓰지 않는다. Mono `mcs -langversion:5`는 이를 놓치므로 Roslyn `csc /langversion:5` 검사를 함께 돌린다(1.9.1의 CS1985 사고, `tests/test_platform_191.py`).
6. 이 환경의 한계: `antigravity.google`, `discuss.ai.google.dev`는 네트워크 정책상 열 수 없었다. Antigravity 약관 · FAQ 내용은 검색 요약과 2차 자료 기준이다. 운영 적용 전에 관리자가 원문을 직접 확인하고 결과를 [공급자 조사](CONNECT_PROVIDERS.md)에 기록한다.

---

## 1. 한눈에 보는 결론

1. **운영 서버가 멈춰 있다.** `mcp.ziaco.dev/health`의 build는 `ef3d1aa`(#77, 12/18 07:04Z, Platform 4.2.0 / Engine 4.1.0)이고 가동 시간은 약 50시간이다(2026-12-20 확인). 그 뒤 병합된 #78~#86 9건(Engine 4.2.0 순위 감쇠, 4.3~4.5 코파일럿, 코어 PR 1~5)이 운영에서 돌지 않는다. 12/18 GitHub Actions 「production health check」가 두 번 실패했다. 다른 개선보다 배포 복구가 먼저다. 지금 사용자가 체감하는 코파일럿은 4.2.0이다.
2. **Gemini 개인 구독은 연결할 수 있다.** 단, Gemini CLI가 아니라 **Antigravity CLI(`agy`)** 를 팀원 PC의 Connect가 실행하는 방식이다. Gemini CLI · Code Assist의 개인 계정(무료 · AI Pro · AI Ultra) 로그인은 2026-06-18에 끝났다(Google 개발자 문서). Codex · Claude Code와 같은 「본인 PC의 공식 CLI」 구조라 기존 설계에 그대로 들어간다. `agy acp`(ACP v1 stdio 서버)로 구동하면 도구 실행을 Connect가 모두 거절할 수 있다.
3. **약관 판단은 「허용으로 보이나 원문 확인 필수」다.** 2차 자료 기준으로 2026-12-01 개정 FAQ는 수정하지 않은 Antigravity 런타임을 지원 인터페이스(헤드리스 `agy -p`, `agy acp`)로 다른 도구의 도구 · 하위 에이전트로 부르는 것을 허용한다. 금지는 OAuth 토큰 · 권한을 공식 런타임 밖 제3자 소프트웨어에서 쓰는 것(OpenClaw 사례)과 계정 공유 · 순환이다. 그 전 FAQ는 소비자 요금제에서 이런 위임을 「지원하지 않음」이라고 적었다. 그래서 Gemini 경로는 기본 꺼짐, 팀원별 동의 후 켬, 문제 시 즉시 팀 Gemini API 키로 전환하는 구조로 둔다.
4. **세 CLI 모두 Node 없이 공식 PowerShell 설치 스크립트가 있다.** T3 Code(MIT)가 같은 표를 쓴다(소스 확인).
   - Claude: `irm https://claude.ai/install.ps1 | iex` → `%USERPROFILE%\.local\bin`
   - Codex: `$env:CODEX_NON_INTERACTIVE='1'; irm https://chatgpt.com/codex/install.ps1 | iex` → `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin`
   - Antigravity: `irm https://antigravity.google/cli/install.ps1 | iex` → `%LOCALAPPDATA%\agy\bin`
   명령은 Connect 실행 파일 안에 고정하고, 서버는 공급자 이름만 보낸다. PC에서 사용자가 승인하고, 설치 후 서명을 확인한 뒤 로그인 단계로 자동으로 넘어간다.
5. **3종 연결의 효과를 막는 결함 두 가지를 먼저 고친다.**
   - 개인 PC로 만든 산출물은 `author_provider`가 `connect`가 된다. 그래서 Codex(GPT)가 쓴 결과를 GPT가 다시 리뷰할 수 있다(`core/schemas.py:102`, `core/reviewer.py:106`).
   - 개인 PC 경로는 에이전트별 모델 지정을 무시한다. 8개 에이전트가 한 구독 모델로 돈다(`core/llm_clients.py:476`).
6. **엔진 실무화의 원칙은 다섯 단계다.**
   - LLM은 설계 「코드 · 구조」를 쓴다.
   - 결정론 도구가 실제 파일로 컴파일한다.
   - 결정론 도구가 검증한다.
   - 다른 계열 LLM은 근거 있는 지적만 한다.
   - 사람이 승인한다.
   근거는 아래 연구 결과다.
   - SPICE 시뮬레이션 피드백과 추론 모델을 함께 쓰자 SMPS 설계 과제 269건의 해결률이 15%에서 91%로 올랐다(arXiv 2507.10639).
   - 회로를 LLM에 맞춘 코드 표현으로 내게 하면 다른 표현보다 배선 연결 정확도와 기능 정확도가 크게 높았다(Microsoft SchGen, arXiv 2605.30345).
   - 다중 에이전트 토론에서 얻는 이득의 대부분은 토론 과정이 아니라 독립 답안의 투표에서 나온다(Debate or Vote, NeurIPS 2025, arXiv 2508.17536).
   - 심사 모델은 자기 답을 더 좋게 평가하는 편향을 보인다(arXiv 2508.06709). 같은 계열 선호를 따로 재는 방법도 나왔다(arXiv 2609.17857).
7. **진짜 결과물**
   - 회로: JSON 회로 IR → SKiDL(MIT) → KiCad 10 회로도 · 넷리스트 · BOM. 검증은 `kicad-cli sch erc`와 ngspice `.meas`가 맡는다.
   - 기구: 파라메트릭 외함 생성기와 CadQuery → STEP · STL · GLB. 간섭 · 두께 · 외형을 검사한다.
   - 뷰어: 회로도는 KiCanvas(MIT), 3D는 three.js GLB와 Online3DViewer(MIT), PDF는 EmbedPDF(MIT) 또는 PDF.js로 근거 위치를 강조한다.
   - 업무 툴: Connect가 작업 파일을 PC의 KiCad · FreeCAD · IAR · PowerPoint로 연다. 수정본을 올리면 차이를 설계 IR에 반영한다.
8. **코파일럿의 핵심 문제는 점수의 뜻이다.** 지금 점수는 단위가 다른 세 값(화면 집중 · 행동 패턴 · 잔여 긴급도)의 가중합이다. 그래서 「지금 무엇을 해야 하나」의 답(기대 효용)과 어긋난다. 같은 공식으로 계산하면 마감이 지난 다른 과제의 고객 보고가 46.7점이고, 화면에 떠 있는 급하지 않은 항목이 67.8점이다(5.2절). 제안하는 v2는 다음과 같다.
   - 기대 효용 = 수락 확률 × 지금 할 때의 가치(지연 비용) − 개입 비용
   - 수락 확률: 팀 전체에서 빌려 오는 계층 베이지안 로지스틱에 위치 편향 보정을 더한다.
   - 가치: ATC 지수와 로그정규 마감 위험에 선후행 전파를 더한다.
   - 푸시: 작업 경계에서만 보내고, 하루 예산은 라그랑주 승수로 지킨다.
   - 탐색: 톰슨 샘플링으로 탐색하고 성향 점수를 남긴다. 이 기록으로 오프라인 평가(SNIPS · DR)를 한다.
9. **순서**
   1. 0단계: 운영 정상화
   2. PR-1: 3종 연결
   3. PR-2: 계열 라우팅과 리뷰어 수정
   4. PR-3: 다듬기 루프
   5. PR-4~6: 회로 · PDF · 기구
   6. PR-7: 업무 툴
   7. PR-8: 실무 벤치마크
   코파일럿 PR-9 · 10은 다른 파일만 건드리므로 엔진 작업과 병렬로 진행할 수 있다(6장).

---

## 2. 현재 상황 재점검 (2026-12-20 KST)

### 2.1 저장소 · 배포 · 기기

| 항목 | 확인 결과 | 근거 |
|---|---|---|
| main | `6c88626` Core PR 5 (#86). Platform 4.5.0 / Engine 4.2.0 / Connect 0.10.5 | `core/versions.toml` (확인) |
| production 브랜치 | `6c88626`. 「RD-AX CI and deployment」 12/18 15:28Z 성공 | Actions (확인) |
| 운영 서버 실행본 | build `ef3d1aa`(#77). platform 4.2.0, engine 4.1.0, uptime 179,971초(약 50시간). Slack 연결, MCP 8001~8008 정상 | `GET https://mcp.ziaco.dev/health` (확인) |
| 실행본과 main 차이 | #78 Engine 4.2.0 랭커 감쇠 · 즉시 DAG, #79 4.3.0 약속 추적, #80 4.4.0 업무 관계, #81 4.5.0 개인 시점, #82~#86 코어 PR 1~5 | `git log ef3d1aa..origin/main` (확인) |
| 운영 점검 | 「RD-AX production health check」 12/18 15:36Z · 17:23Z 두 번 실패. 실행 커밋이 production과 다름 | Actions (확인) |
| 열린 PR | #61 Codex 「서버 런처 1.1 · 자동 배포 종료 및 줄바꿈 정리」(12/16). #34 · #32 · #13은 오래되어 충돌 상태 | GitHub (확인) |
| 팀원 PC Connect | 0.10.5 트레이 업데이트 대기 | 프로젝트 메모(미확인) |
| 의존성 | `core/design_ir.py` · `core/engineering_studio.py`가 `networkx`를 쓰지만 requirements에 없다. 지금은 `pymupdf`가 끌어온다 | `pip --dry-run --report` (확인) |

의미: 4.3~4.5 코파일럿과 코어 PR 1~5의 운영 효과는 아직 관찰할 수 없다. 이 계획의 측정 기준선(코파일럿 수락률, 엔진 벤치마크)도 배포 복구 뒤에 잡는다.

### 2.2 목표 대비 격차

| 목표 | 지금 | 격차 | 해결 PR |
|---|---|---|---|
| 개인 LLM 3종 연결 | Connect가 `codex` · `claude`만 안다(`Connect.cs` `ProcessPendingJob`, `core/connect_jobs.py` Literal 4곳). 서버 호스팅 Gemini CLI 경로(`core/hosted_cli.py`)는 개인 계정 로그인 종료로 쓸 수 없다 | Gemini 실행 · 로그인 · 상태 · 사용량, 자동 설치, 3카드 화면 | PR-1 |
| 3종을 실제로 섞어 쓰기 | 개인 PC 경로가 에이전트의 공급자 지정을 무시한다. 리뷰어가 `connect` 계열을 알아보지 못한다 | 계열 정규화, 에이전트 친화 라우팅, 교차 계열 리뷰 | PR-2 |
| 서로 데이터를 주고받으며 다듬기 | 작성 → 리뷰(PASS/REJECT) → 최대 2회 재작성 → 2-Strike → 사람. 리뷰는 텍스트 판단 중심 | 검증기 우선 루프, 근거 필수 지적, 판정 · 종료 규칙 | PR-3 |
| 진짜 회로 | `SchematicSpecLLM`은 블록 노드 · 엣지(토폴로지 Literal 몇 종) → SVG. 시뮬레이터는 공식 기반 HTML 4종. 핀 · 넷 · 풋프린트 · 실존 부품이 없다 | KiCad 회로도 · 넷리스트 · BOM, ERC, ngspice, 조달 확인 | PR-4 |
| 진짜 PDF 뷰어 · 근거 | RAG 청크 인용. 페이지 · 좌표 근거와 수치 대조가 없고 대시보드에 PDF 뷰어가 없다 | 앵커 추출, 수치 대조 검증기, 근거 강조 뷰어 | PR-5 |
| 진짜 기구 · 기구 뷰어 | 기구 산출물에 3D 형상이 없다. 회로와 기구가 연결되지 않는다 | CadQuery 외함 · 부품, STEP/GLB, 간섭 · 두께, 3D 뷰어 | PR-6 |
| 진짜 업무 툴 연동 | 결과가 대시보드 안에서 끝난다(IAR 감지 · 빌드만 일부) | PC 앱으로 열기, 수정본 왕복, 차이 반영 | PR-7 |
| 실무 적용성 측정 | [벤치마크](ENGINE_BENCHMARK.md) 3단계 100점(온열 패드 1종) | 실무 준비 수준(PRL), 과제 6종, 오프라인 프롬프트 개선 | PR-8 |
| 코파일럿 | 4.2.0 L2 가중합 + Bayes-UCB + 규칙 피로 + MMR-lite, 4.3~4.5 약속 · 관계 · 시점 규칙 | 기대 효용, 계층 학습, 위치 편향, 개입 예산, 오프라인 평가 | PR-9 · 10 |

### 2.3 분석 중 발견한 결함

| # | 결함 | 위치 | 영향 | 해결 |
|---|---|---|---|---|
| B1 | 개인 PC 산출물의 `author_model`이 `connect:codex` 형식이라 `author_provider`가 `connect`가 된다. `reviewer_provider()`는 작성자가 `openai`가 아니면 `openai`를 고른다 | `agents/registry.py:837`, `core/schemas.py:102`, `core/reviewer.py:104-115` | Codex가 쓴 산출물을 GPT가 리뷰한다(같은 계열 자기 선호 편향) | PR-2 계열 정규화 |
| B2 | `_via_worker()`가 Connect를 호출할 때 에이전트가 요청한 `provider`를 넘기지 않는다 | `core/llm_clients.py:461-487` | 리서처=Gemini, 기획=Claude 같은 역할 배치가 개인 구독에서 사라진다 | PR-2 `family` 힌트 |
| B3 | 서버 호스팅 Gemini CLI 로그인(PTY 코드 입력)은 개인 계정에서 2026-06-18부터 동작하지 않는다 | `core/hosted_cli.py` | 화면에 쓸 수 없는 선택지가 남는다 | PR-1 문구 · 안내 변경(Workspace · Code Assist 전용) |
| B4 | Connect가 Codex가 없을 때 `npm install -g @openai/codex`를 안내한다(Node 필요) | `connect/windows/Connect.cs:945` | 설치 부담. 공식 독립 설치 스크립트가 있다 | PR-1 자동 설치 |
| B5 | 코파일럿 노출 · 무응답 카운터가 메모리에만 있다. 성향 점수 · 순위 위치를 남기지 않는다 | `core/proactive_store.py` 머리말 6행, `record_impression` | 재시작하면 피로도가 초기화된다. 정책을 오프라인으로 비교할 수 없다 | PR-9 |
| B6 | 코파일럿 v1 점수에서 잔여 긴급도의 최대 기여가 22.2점이다(가중치 2/9). 화면 집중은 44.4점까지 기여한다 | `core/proactive_engine.py:505-589` | 마감 지난 외부 약속이 화면 위 비긴급 항목보다 아래로 간다(5.2절 수치 예) | PR-10 |
| B7 | `d_curve`(현재 화면 체류 시간)가 모든 후보에 같은 값으로 더해진다 | 같은 곳 | 순위에는 영향이 없고 점수 절댓값만 부풀린다. 「지금 끼어들어도 되나」의 신호인데 「무엇을」에 섞여 있다 | PR-10 시점 판단으로 이동 |
| B8 | `networkx` 직접 의존성 미선언 | `requirements.txt` | `pymupdf`가 의존성을 바꾸면 설계 IR 가져오기가 실패한다 | PR-2에서 한 줄 추가 |

### 2.4 0단계 · 운영 정상화 (코드 작업 전)

1. 서버 PC에서 RD-AX 예약 작업(5분 간격 자동 배포) 상태와 최근 로그를 본다. `git -C <repo> log -1`이 `6c88626`인지, 서버 프로세스가 재시작했는지 확인한다. 막혔으면 수동으로 갱신하고 다시 시작한다. 확인은 `/health` build = `6c88626`, Engine 4.2.0, Platform 4.5.0이다.
2. 서버 의존성: 코어 PR 3 · 4가 쓰는 도구(ngspice 등)는 툴체인 관리자 「점검」으로 감지만 한다. `pip install -r requirements.txt`가 성공했는지 본다.
3. PR #61(자동 배포 종료 · 수동 릴리스)을 채택할지 사용자가 정한다. 채택하면 이 계획의 각 PR은 「병합 → 수동 릴리스 → /health 확인」 순서로 배포한다.
4. 오래된 PR #13 · #32 · #34를 닫을지 정한다. 내용은 이후 PR에 이미 들어갔거나 번호가 맞지 않는다.
5. 팀원 PC Connect가 0.10.5인지 트레이 「업데이트 확인」으로 확인한다. PR-1의 0.11.0도 같은 경로로 배포된다.
6. 배포 직후 1주간 코파일럿 로그(4.3~4.5 shadow 결정 포함)를 모아 PR-10 비교 기준선으로 쓴다.

---

## 3. 목표 1 · GPT · Claude · Gemini 개인 구독 3종 연결

### 3.1 조사 결과: Gemini 개인 구독

| 주제 | 내용 | 근거 |
|---|---|---|
| Gemini CLI 개인 로그인 | Code Assist IDE 확장과 Gemini CLI의 소비자 등급(개인용 Code Assist, Google AI Pro, AI Ultra)은 2026-06-18에 서비스를 끝냈다. 「Login with Google」을 쓸 수 없다. Standard · Enterprise 구독은 별도 일정이다. 유료 Gemini API 키와 Enterprise Agent Platform 키로는 Gemini CLI를 계속 쓸 수 있다 | Google 개발자 문서 「Gemini Code Assist consumer accounts」(자료) |
| 후속 제품 | Antigravity CLI(`agy`). Agent Skills · Hooks · Subagents · Extensions(이제 Antigravity plugins)를 옮겼다. 1:1 기능 동등은 아니다 | TechRadar, Medium 이전 안내(자료) |
| Windows 설치 | `irm https://antigravity.google/cli/install.ps1 \| iex` → `%LOCALAPPDATA%\agy\bin\agy.exe`. winget `Google.AntigravityCLI`도 있다는 보고가 있다 | T3 Code `packages/shared/src/vendorCliInstall.ts`(확인), 가이드(자료 · winget 미검증) |
| 헤드리스 | `agy -p "…"`, `--output-format text\|json\|stream-json`, `--json-schema`, `--model`(`agy models`의 슬러그). 첫 로그인은 대화형 세션이나 `agy acp --login`으로 한다. 예전 비TTY 빈 출력 버그(#76)는 1.2.11부터 해결되었다는 보고가 있다 | 치트시트 · `agy-headless-bridge` README(자료) |
| ACP | `agy acp` = Agent Client Protocol v1 stdio 서버(1.5.0+). Zed는 `{"command":"agy","args":["acp"]}`로 쓴다. `agy acp --login`은 Google 링크를 출력하고 Antigravity 완료 페이지의 코드를 입력받는다. 개인 계정은 `agy acp --login`, 그 밖에는 ACP `authenticate`를 쓴다 | Antigravity 문서 요약(자료), T3 Code `AntigravityAuth.ts`(확인) |
| ACP v1 메서드 | 에이전트 쪽 `initialize` · `authenticate` · `session/new` · `session/set_mode` · `session/set_config_option` · `session/prompt` · `session/cancel` · `session/close` · `logout` · `auth/status`. 클라이언트 쪽 `session/request_permission` · `session/update` · `fs/*` · `terminal/*` · `elicitation/*` | `agent-client-protocol` `schema/v1/meta.json`(확인) |
| 사용량 | `agy usage --json`(1.5.22+)은 `status:"SUCCESS"`와 `command.data.groups[]{name, buckets[]{id, window:"5h"\|"weekly", remaining_fraction, reset_time}}`를 낸다. 그룹은 Gemini와 「Claude and GPT」로 나뉜다. 계정 이메일은 `--log-file` 로그의 `applyAuthResult: email=…` 줄에 있다 | T3 Code `antigravityUsageLimits.ts`(확인) |
| 프로필 | 실행은 `GEMINI_HOME`으로 프로필을 나눌 수 있다. `agy usage`는 `GEMINI_HOME`을 무시하고 `$HOME/.gemini`를 읽는다 | T3 Code `antigravityAuthSupport.ts` 주석(확인) |
| 도구 차단 | T3 Code의 텍스트 생성은 빈 임시 폴더에서 ACP 세션을 연다. 권한 요청은 `cancelled`로, 파일 · 터미널 요청은 `-32601`로 거절한다. `tool_call`이 오면 실패로 끝낸다. 전역 MCP · 훅이 있는 프로필에서는 쓰지 않는다 | `AntigravityTextGeneration.ts`(확인) |
| Windows 샌드박스 | Windows 10에는 agy 터미널 샌드박스가 없다. 새 권한 · 샌드박스 체계는 macOS · Linux 먼저라는 보고가 있다 | `agy-headless-bridge` README, 치트시트(자료) |
| 모델 | ACP에서 제3자 모델(Claude · GPT)은 JetBrains · Android Studio · Zed · Xcode에만 제공된다는 보고가 있다. RD-AX Connect에서는 Gemini 계열만 기대한다 | Antigravity ACP 문서 요약(자료) |
| 약관 · FAQ | 2026-12-01 개정본 기준 허용: 수정하지 않은 런타임을 지원 인터페이스로 실행, 다른 하네스의 도구 · 하위 에이전트로 호출. 금지: 공식 런타임 밖에서 OAuth 토큰 · 권한 사용(OpenClaw · OpenCode · Claude Code에 Antigravity OAuth를 쓰는 경우), 계정 순환. 이전 FAQ는 소비자 요금제에서 「제3자 에이전트 · 앱 안에 agy를 감싸는 것」을 지원하지 않는다고 적었다. 포럼 답변에는 「원격 서버에서 OAuth agy 세션을 외부 서비스 백엔드로 노출하는 것은 불가, 로컬 스크립트는 허용」, 「Zed 같은 ACP 클라이언트에서 공식 바이너리는 단일 사용자 대화형 개발에 허용」이 있다 | aq.dev · Layer3 Labs · SmartScope · TorchTree · note.com · Google 포럼 요약(자료, 원문 미열람) |

**판단**

1. 기술적으로 가능하다. T3 Code가 같은 구조(공식 설치 → Google 로그인 → `agy acp` 세션 → `agy usage`)를 상용 수준으로 구현했다.
2. 약관 위험은 「중간」이다. RD-AX 구조는 본인 PC · 본인 계정 · 공식 바이너리이고 토큰에 손대지 않는다. 그래서 12/1 개정 기준으로는 허용 범위로 보인다. 그러나 「팀 서버가 만든 작업을 PC의 agy가 처리하는 구조」가 「외부 서비스의 백엔드」로 읽힐 여지가 있다. FAQ 문구도 한 번 바뀌었다. 다음 설계로 위험을 줄인다.
   - 작업은 그 팀원 본인이 요청했거나 본인이 담당한 과제에서만 만든다(지금 owner-only 규칙 유지).
   - 「매번 승인」 모드를 Gemini 기본값으로 둔다(ADR 011). 팀원이 바꿀 수 있다.
   - 관리자 정책으로 공급자별 허용을 켜고 끈다(`core/provider_admin.py`). Gemini 기본값은 꺼짐이다.
   - 계정 공유 · 순환 · 여러 팀원의 작업 몰아 처리는 구조적으로 막는다(기기는 본인 소유 · 본인 작업만).
   - 문제가 생기면 Gemini 역할을 팀 Gemini API 키(이미 리서처 기본)로 즉시 돌린다. 개인 경로만 끄면 된다.
3. 대안: 팀 공용 Gemini API 키(현재 경로), Vertex AI, 회사 Google Workspace라면 Gemini Enterprise · Code Assist Standard/Enterprise. 회사 계정을 쓰면 T3 Code처럼 「Gemini Enterprise」 로그인 방식(GCP 프로젝트 · 위치)이 필요할 수 있다(7장 결정 사항).

참고로 같은 시기 다른 두 공급자의 조건도 요약한다(자료).

- **Anthropic**: 구독 OAuth 토큰은 Claude Code · Claude.ai 전용이다. 제3자 하네스에 쓰면 약관 위반이다(2026-02). 2026-05에 Agent SDK · `claude -p` 사용을 별도 월 크레딧으로 나누겠다고 발표했다가 6/15 시행 전에 보류했다. 10월 보도로는 Max · Team에 프로그래밍 용도 API 크레딧이 포함되고 `claude -p`는 구독 한도도 쓸 수 있다. 수치는 support.claude.com에서 확인이 필요하다. RD-AX는 공식 `claude -p`만 쓰므로 구조는 그대로다(ADR 015). 다만 자동 실행량이 구독 한도를 빠르게 쓸 수 있으니 사용량을 표시한다.
- **OpenAI**: Codex는 ChatGPT 구독 로그인이 공식 경로다. 자동화 조항은 명시가 적다. RD-AX는 공식 `codex exec` · `app-server`만 쓴다(ADR 016).

### 3.2 공급자 3종 비교 (구현 기준표)

| 항목 | GPT · Codex CLI | Claude · Claude Code | Gemini · Antigravity CLI |
|---|---|---|---|
| Connect 공급자 id / 계열 | `codex` / `openai` | `claude` / `claude` | `agy` / `gemini` |
| 공식 설치(Windows) | `$env:CODEX_NON_INTERACTIVE='1'; irm https://chatgpt.com/codex/install.ps1 \| iex` | `irm https://claude.ai/install.ps1 \| iex` | `irm https://antigravity.google/cli/install.ps1 \| iex` |
| 설치 위치 | `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe` | `%USERPROFILE%\.local\bin\claude.exe` | `%LOCALAPPDATA%\agy\bin\agy.exe` |
| 기존 대체 위치(탐색 유지) | npm `@openai/codex`(지금 `Cli.Find`) | winget `Anthropic.ClaudeCode`(WinGet Links) | winget `Google.AntigravityCLI`(미검증) |
| 업데이트 | 설치 스크립트 다시 실행 | `claude update` | `agy update` |
| 로그인 | app-server `account/login/start` 기기 코드(ADR 016, 구현됨) | `claude auth login --claudeai` 코드 붙여넣기(1.9.1, 구현됨) | ① PC 루프백: ACP `authenticate` → PC 브라우저 ② 원격: `agy acp --login` 링크 + 코드 붙여넣기 |
| 로그인 상태 | app-server `account/read` | `claude auth status --json` | ACP `auth/status`, 보조로 `agy usage --json` 성공 여부 |
| 계정 · 요금제 표시 | email · planType | email · subscriptionType | email(로그). 요금제는 직접 제공하지 않으므로 한도 창으로 표시 |
| 모델 목록 | app-server `model/list`(0.10.4, 구현됨) | 별칭 고정 목록 | ACP 세션 정보 · `session/set_config_option` 대상(필드는 실기기에서 확인 후 고정) |
| 한도 | `turn.failed` 문구 감지 → 5분 쿨다운(구현됨) | 실패 문구 | `agy usage` 5h · weekly 잔여율, 그룹별 |
| AX 실행(도구 차단) | `codex exec --json --ephemeral --sandbox read-only --disable shell_tool --disable hooks --disable multi_agent …`(구현됨) | `claude -p --output-format text --tools "" --strict-mcp-config --no-session-persistence`(구현됨) | `agy acp` 세션, 빈 임시 폴더, 모든 도구 · 파일 · 터미널 요청 거절, `tool_call` 오면 취소(신규) |
| 구조화 출력 | `--output-schema FILE` | `--json-schema '<schema>'`(2.1.353 `--help` 확인) | 헤드리스 `--json-schema`(자료). ACP는 프롬프트 지시 + 서버 Pydantic 검증 |
| 첨부(후속 0.11.1) | `-i <image>` | `--restricted --tools Read --add-dir <tmp>`(작업 폴더로 제한) | ACP `prompt`의 image · resource 블록 |

### 3.3 PR-1 · Connect 0.11.0 + Platform 4.6.0 — 공급자 드라이버 · Gemini · 자동 설치 · 3카드 연결

**목표**: 팀원이 대시보드에서 버튼 한 번으로 세 CLI를 설치하고 로그인 · 응답 확인까지 마치게 한다. AX 작업은 세 구독 중 하나로 실행한다.

**범위(파일)**
- Connect: `connect/windows/Connect.cs`(드라이버 분리, 설치기, AgyDriver), `connect/windows/Install.cmd` 참조 목록(필요 시), `docs/CONNECT.md`, `docs/CHANGELOG_CONNECT.md`.
- 서버: `core/connect_jobs.py`, `core/ai_prefs.py`, `core/connect_devices.py`, `core/connect_status.py`, `core/provider_admin.py`, `core/hosted_cli.py`(문구), `core/versions.toml`.
- 대시보드: `src/api/client.ts`, `src/pages/MyAiConnectionPage.tsx`, `src/components/MyDevices.tsx`, `src/layouts/AppShell.tsx`, `src/components/AiSignals.tsx`(공급자 표시), 공급자 로고 자산(사용자 제공 필요).
- 문서: 새 ADR 032 「Antigravity 개인 구독과 공급자 드라이버」, `docs/CONNECT_PROVIDERS.md`(12/1 개정 약관 확인 기록), `docs/CONNECT_PROVIDER_STATUS.md`(Antigravity 행 갱신).

**설계 A · Connect 공급자 드라이버**

지금은 `ProcessPendingJob`이 `bool claude = item.provider == "claude"`로 갈라진다. `LocalCodex` · `LocalClaude` · `ClaudeLogin` · `CodexServer` · `Accounts`가 따로 있다. 세 번째 공급자를 넣으면 분기가 폭증하므로 먼저 구조를 바꾼다.

```csharp
// C# 5 문법만 사용 (await-in-catch 금지, 문자열 보간 금지, ?. 금지)
internal interface IProviderDriver {
    string Id { get; }            // "codex" | "claude" | "agy"
    string Family { get; }        // "openai" | "claude" | "gemini"
    InstallSpec Install { get; }  // 고정 명령 · 예상 경로 · 서명자 · 최소 버전
    string Find();                // 저장 경로 → 공식 설치 경로 → 기존 대체 경로 → PATH
    Task<AccountItem> Status(CancellationToken ct);
    Task<LoginFlow> Login(LoginRequest req, CancellationToken ct);  // url · usercode · paste 단계
    Task<string> Ask(JobItem job, CancellationToken ct);            // 텍스트 전용, 도구 차단
    Task<UsageItem> Usage(CancellationToken ct);                    // 한도(없으면 null)
}
internal static class Drivers { public static readonly IProviderDriver[] All = { new CodexDriver(), new ClaudeDriver(), new AgyDriver() }; }
```

- 기존 `LocalCodex` · `LocalClaude` · `ClaudeLogin` · `CodexServer`의 동작과 인자는 그대로 두고 드라이버 안으로 옮긴다(동작 변경 0, 회귀 테스트로 확인).
- `Cli.Find`에 공식 설치 위치 두 곳(`%LOCALAPPDATA%\Programs\OpenAI\Codex\bin`, `%LOCALAPPDATA%\agy\bin`)을 더한다.
- 환경 변수 화이트리스트는 지금 `LocalCodex.Invoke`와 같다. 서버 API 키 · Slack 토큰은 넘기지 않는다. 드라이버 공통 함수로 뺀다.

**설계 B · AgyDriver.Ask (ACP v1, 줄 단위 JSON-RPC)**

1. `agy acp`를 띄운다. 환경은 화이트리스트에 `GEMINI_HOME=%LOCALAPPDATA%\RD-AX Connect\providers\agy`(전용 프로필)를 더한다. 개인 MCP · 훅 · 전역 규칙이 AX 작업에 끼어들지 않게 하기 위해서다. 작업 폴더(cwd)는 작업마다 새로 만든 빈 임시 폴더다.
2. `initialize` → `{protocolVersion:1, clientCapabilities:{fs:{readTextFile:false, writeTextFile:false}, terminal:false}, clientInfo:{name:"RD-AX Connect", version:"0.11.0"}}`. 응답의 `authMethods`와 에이전트 버전을 기록한다.
3. `session/new` → `{cwd:<임시 폴더>, mcpServers:[]}`. `sessionId`를 받고, 모드 · 모델 · 설정 옵션이 응답에 있으면 기록한다.
4. 사용자가 모델을 골랐으면 `session/set_config_option`(또는 응답이 알려 준 방식)으로 적용한다. 없으면 계정 기본 모델을 쓴다.
5. `session/prompt` → `{sessionId, prompt:[{type:"text", text:<system + "\n\n" + prompt>}]}`. `session/update` 알림 중 `agent_message_chunk`(text)만 이어 붙인다. 60,000자(`AxAnswerMax`)를 넘으면 실패로 끝낸다.
6. 에이전트가 보내는 요청은 이렇게 처리한다.
   - `session/request_permission` → `{outcome:{outcome:"cancelled"}}`
   - `fs/*` · `terminal/*` · `elicitation/*` · 모르는 메서드 → JSON-RPC 오류 `-32601`
   - `session/update`에 `tool_call` · `tool_call_update`가 오면 `session/cancel`을 보내고 작업을 「도구 실행 시도 차단」으로 실패시킨다.
7. 응답 `stopReason`이 `end_turn`이면 성공이다. `refusal` · `max_tokens` · `cancelled`는 사유를 붙여 실패시킨다.
8. 시간 제한은 600초(`AxTimeout`)다. 넘으면 프로세스 트리를 끝낸다(`taskkill /T /F`, 자식 Python 트리 먼저). 끝나면 임시 폴더와 세션 파일을 지운다.
9. 예비 경로로 `agy -p` 헤드리스를 둔다. 플래그 `RDAX_AGY_RUNNER=acp|print`, 기본 `acp`다. 실기기에서 「도구가 하나도 실행되지 않음」을 확인하기 전에는 `print`를 켜지 않는다.

**설계 C · AgyDriver.Login · Status · Usage · Models**

- **PC 루프백(기본, 팀원이 PC 앞에 있을 때)**
  1. 대시보드 「Gemini 연결」 → 서버가 `kind=login` 작업을 만든다.
  2. Connect가 ACP `initialize` 뒤 브라우저형 `authenticate`를 호출한다.
  3. PC 기본 브라우저에서 Google 로그인을 한다.
  4. 완료 응답이 오면 `auth/status`로 확인한다.
- **원격 · 휴대폰(코드 붙여넣기)**
  1. Connect가 `agy acp --login`을 실행한다.
  2. 출력에서 주소를 뽑는다. origin이 `https://accounts.google.com`일 때만 받는다(T3와 같은 검사).
  3. 서버에 `login_step{url}`을 보낸다.
  4. 팀원이 완료 페이지의 코드를 대시보드에 붙여 넣는다.
  5. 서버는 그 코드를 한 번만 PC로 전달하고 저장하지 않는다(1.9.1 Claude 방식과 같음).
  6. Connect가 코드를 표준 입력에 쓰고 종료 코드를 확인한다.
- **상태 · 사용량**: `agy --log-file <tmp> usage --json`을 실행한다. 결과를 `AccountItem{provider:"agy", email, plan:"", usage:[{group, window, remaining, resets_at}]}`로 바꾼다. `unexpected argument "usage"`가 나오면 「1.5.22 이상으로 업데이트 필요」로 보고한다. `please sign in`이 나오면 로그인 필요로 본다. `HOME`과 `GEMINI_HOME`의 차이(3.1)는 구현 단계에서 T3 방식과 맞춰 확인한다.
- **모델**: `session/new` 응답이나 설정 옵션에서 모델 목록을 받아 `AccountItem.models`로 보낸다. 0.10.4 Codex `model/list`와 같은 경로다. 받지 못하면 「계정 기본」 하나만 둔다.

**설계 D · 자동 설치(세 공급자 공통)**

1. 서버 → PC: 새 작업 종류 `kind=install`, 본문은 `{provider ∈ {"codex","claude","agy"}}`뿐이다. 설치 명령 · URL · 예상 경로 · 서명자 · 최소 버전은 **Connect 실행 파일 안에 고정**한다. 서버가 침해되어도 PC에서 임의 스크립트를 돌릴 수 없다(툴체인 매니페스트 해시 고정과 같은 원칙).
2. PC 승인: 트레이 창에 「RD-AX가 Google 공식 설치 스크립트로 Antigravity CLI를 설치합니다. 실행 명령: … [설치] [취소]」를 띄운다. 사용자가 눌러야만 진행한다. AX 동의와는 별개이고, 자동 승인 설정은 만들지 않는다.
3. 실행: `powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "<고정 명령>"`을 보이는 창으로 띄운다. 출력은 `%LOCALAPPDATA%\RD-AX Connect\install.log`에 남긴다.
4. 확인
   1. 예상 경로를 찾고, 없으면 `where.exe`로 다시 찾는다.
   2. `--version`이 최소 버전 이상인지 본다.
   3. Authenticode 서명을 확인한다(`WinVerifyTrust` P/Invoke). 서명 회사명 문자열은 실기기에서 세 공급자 실행 파일을 확인해 고정하고 테스트에 넣는다.
   4. 실패하면 파일은 지우지 않는다(사용자 소유). 서명 확인 실패로 보고하고, 실행 경로로 쓰지 않는다.
5. 실행 중인 프로세스의 PATH는 바뀌지 않으므로 찾은 경로를 Connect 설정에 저장한다(`Cli.Find` 저장 경로).
6. 이어서 연결: 설치 성공을 보고하면 서버가 같은 공급자의 `login` 작업을 곧바로 넣는다. 로그인에 성공하면 지금 Codex · Claude처럼 응답 확인을 자동으로 돌리고 사용할 PC로 지정한다(1.10.0 동작을 3종으로 확장).
7. 트레이 「AI 도구 업데이트 확인」: `agy update`, `claude update`, Codex 설치 스크립트 재실행.
8. 실패 안내
   - 회사 프록시 · 방화벽: 차단된 도메인을 보여 주고 수동 설치 명령을 복사하게 한다.
   - 백신 차단: `install.log` 경로를 안내한다.
   - 관리자 정책으로 자동 설치를 막았을 때: 「관리자가 자동 설치를 막았습니다」를 보여 준다.
9. 관리자 정책: `provider_admin`에 공급자별 「자동 설치 허용」을 추가한다. 기본값은 Codex · Claude 허용, Gemini 꺼짐이다.

**설계 E · 서버 · DB**

- `core/connect_jobs.py`
  - `provider: Literal["codex","claude"]` 4곳을 `"agy"`까지 넓힌다.
  - `InstallRequest`와 `kind="install"` 처리를 넣는다.
  - `login_step`에 `agy`(url origin 검사)를 넣는다.
  - 한도 쿨다운을 공급자별 사전으로 일반화한다. 지금은 Codex 한도 뒤 5분 동안 Claude로 간다.
  - `preferred()`가 세 공급자와 사용자 순서를 따르게 한다. 계열 힌트는 PR-2에서 넣는다.
  - FW 구현은 계속 Codex로 고정한다(코어 PR 3).
- `core/ai_prefs.py`
  - `PROVIDERS = ("codex","claude","agy")`로 바꾼다.
  - 우선순위를 한 칸(`first_provider`)에서 순서 배열로 바꾼다. 표에 `order_json TEXT NOT NULL DEFAULT ''`를 ALTER로 더하고, 비었으면 기존 `first_provider`로 읽는다(이전 행 호환).
  - `MODEL_OPTIONS` · `EFFORT_OPTIONS`에 `agy`를 넣는다. 기본은 「계정 기본」이다.
- `core/connect_devices.py`: `agy_allowed`, 계정 · 한도 필드를 넣는다.
- `core/connect_status.py`: `authenticated` 허용 목록에 `agy`를 넣는다.
- `connect_device_accounts`: provider 값 `agy`를 추가한다. 스키마는 바뀌지 않는다.
- 동의: 기기 단위 AX 동의(`connect_consent`)를 유지하고, 공급자별 「매번 승인」 설정을 추가한다. Gemini는 기본 켬이다.
- `core/hosted_cli.py`: Gemini 서버 로그인 항목 이름을 「Google Workspace · Code Assist Standard/Enterprise 계정 전용」으로 바꾸고, 개인 계정이면 「내 PC의 Antigravity로 연결」을 안내한다. 코드는 지우지 않는다.

**설계 F · 대시보드 「내 AI 연결」**

- ② 단계 카드를 3개(GPT · Claude · Gemini)로 늘리고 맨 위에 「세 가지 한 번에 설치 · 연결」 버튼을 둔다.
- 카드 상태는 다음과 같다.
  - 설치 안 됨
  - PC 설치 승인 대기
  - 설치 중
  - 로그인 필요
  - 로그인 대기(코드 입력)
  - 응답 확인 중
  - 연결됨
  - 오류(원인 · 다음 행동)
- 연결됨 카드에는 계정, 요금제 또는 한도 창(Gemini 「5시간 72% 남음 · 주간 40% 남음」), 사용 모델을 보여 준다.
- 우선순위는 3개를 끌어서 정한다(4.1.0 GPT · Claude 순서 끌기 확장).
- 사이드바 「지금 일하는 AI」(1.12.0)에 공급자 로고를 표시한다. 로고는 연결 대상 표시에만 쓰고, 사용자가 준 자산을 쓴다(1.8.1 결정과 같음). Gemini 로고 자산은 요청이 필요하다.
- 글자 · 색 토큰 · 모션 규칙은 1.14.0~1.17.0 기준을 따른다(`docs/UI_MOTION.md`).

**수용 기준**
1. Codex · Claude 기존 동작(로그인 · 상태 · 모델 · AX 실행 · 한도 전환 · FW Codex 고정)이 바뀌지 않는다. 기존 테스트가 모두 통과한다.
2. 모의 `agy acp`(테스트용 가짜 ACP 서버)를 쓰는 테스트가 통과한다.
   - 정상 답변
   - 권한 요청 거절
   - `fs/read_text_file` 거절
   - `tool_call` 수신 시 취소 · 실패
   - 60,000자 초과 실패
   - 600초 시간 초과
   - 로그인 링크 origin 검사
   - 코드 1회 전달 · 비저장
   - `usage --json` 해석(구버전 · 미로그인 포함)
3. 설치 작업 본문에 명령 문자열이 없다. 공급자 id 외의 값은 400을 받는다.
4. 대시보드에서 3카드가 상태 8단계를 모두 보여 준다(Playwright 응답 가로채기 화면). 390px · 1440px에서 가로 넘침이 없다.
5. Connect.cs가 Mono `mcs -langversion:5`와 Roslyn `csc /langversion:5`로 경고 없이 컴파일된다.
6. 이전 `ai_priority` 행(`first_provider`만 있는 행)을 읽을 수 있다.

**테스트**
- 새 `tests/test_connect_011_providers.py`(서버 · 모의 ACP), `tests/test_platform_460.py`(화면 · API), 기존 `tests/test_platform_191.py`의 C# 5 검사 대상을 새 클래스까지 넓힌다.
- 실기기 확인(미검증으로 남김)
  1. Windows 11 PC에서 세 공급자를 설치하고 로그인한다.
  2. 응답 확인을 돌린다.
  3. 아이디어방 초안을 Gemini로 받는다.
  4. 한도 표시를 확인한다.
  5. Windows 10 PC에서 도구 차단을 확인한다(터미널 샌드박스가 없는 환경).

**위험 · 되돌리기**
- agy 출력 · ACP 필드가 버전마다 바뀔 수 있다. 최소 버전 검사와 해석 실패 시 「업데이트 필요」 안내로 대응한다.
- 약관이 바뀌면 관리자 정책으로 Gemini를 끈다(서버 설정만 바꾸면 되고 배포는 필요 없다).
- 되돌리기: 서버를 이전 버전으로 돌리면 `agy` 행은 무시된다. Connect 0.11.0은 0.10.5 서버와 통신할 때 `install` · `agy` 작업을 받지 않으므로 그대로 동작한다.

### 3.4 PR-2 · Engine 4.3.0 — 계열 정규화 · 에이전트 친화 라우팅 · 교차 계열 리뷰 복구

**목표**: 세 구독을 「역할에 맞게 나눠 쓰고」 「다른 계열이 검토하게」 만든다. B1 · B2 · B8을 고친다.

**범위**: `core/llm_clients.py`, `core/connect_jobs.py`(`run` · `preferred`), `core/reviewer.py`, `core/schemas.py`, `agents/registry.py`, `core/config.py`, `requirements.txt`(networkx), `docs/CHANGELOG_ENGINE.md`, ADR 033 「계열 기반 라우팅과 교차 검토」.

**설계**

1. 계열 함수: `family(author_model)`는 아래처럼 바꾼다. 과거 기록은 바꾸지 않고 읽을 때만 정규화한다.

   | `author_model` 접두 | 계열 |
   |---|---|
   | `connect:codex` · `hosted:codex` · `openai:` | `openai` |
   | `connect:claude` · `claude:` | `claude` |
   | `connect:agy` · `gemini:` · `hosted:gemini` | `gemini` |

   `Artifact.author_provider`는 계열을 돌려준다. 원문 접두는 `author_runtime`으로 새로 둔다.
2. 리뷰어 선택: `reviewer_provider(author_family, agent_id)`.
   - 작성 계열과 다른 계열 가운데 역할 표의 1순위를 고른다.
   - HW · 안전 리뷰는 Claude, 단 작성자가 Claude면 GPT다.
   - FW 코드 리뷰는 GPT, 단 작성자가 GPT면 Claude다.
   - 자료 · 근거 리뷰는 Gemini, 단 작성자가 Gemini면 Claude다.
   - 다른 계열이 하나도 없으면 「단일 계열 검토」 표시를 산출물 메타데이터에 남긴다. 화면에는 「같은 계열 검토(신뢰 낮음)」를 보여 준다.
3. 에이전트 친화(개인 구독일 때). 이 표는 `AGENT_SPECS`를 바꾸지 않는 라우팅 힌트다.

   | 에이전트 | 1순위 계열 | 이유 |
   |---|---|---|
   | researcher(+ 하위 5종) | gemini | 긴 문서 · 데이터시트 · 특허 자료 |
   | strategist | openai | 비교 · 수치 계산 |
   | planner · pmo_wbs | claude | 구조화 · 일정 |
   | hw_eng | claude | 회로 구조 · 안전 |
   | fw_eng | openai | 코드(구현 단계는 이미 Codex 고정) |
   | me_eng | openai | CAD 코드 · 치수 계산 |
   | ppt_builder | claude | 문서 구성 |

4. `_via_worker(provider, job)`는 `connect_run(email, prompt, team_ok=True, family=provider)`를 부른다. `connect_jobs.run`은 다음 순서를 따른다.
   1. 그 계열로 로그인된 켜진 내 기기
   2. 사용자 우선순위의 다른 계열
   3. 팀 엔진 통행권(직접 누른 경우만)
   대체가 일어나면 `usage.fallback_from`을 남긴다. 화면에는 기존 「대체 실행」 안내가 그대로 뜬다.
5. 리뷰 경로 설정 `REVIEW_ROUTE=auto|team_api|personal`
   - `auto`(제안 기본): 작성 계열과 다른 계열의 개인 구독이 있으면 개인 구독으로 리뷰하고, 없으면 지금처럼 팀 API(`SYSTEM_API_FOR_FINAL`)로 한다.
   - `team_api`: 지금 동작이다.
   - `personal`: 개인 구독만 쓰고, 없으면 단일 계열 검토로 남긴다.
   비용 · 품질 선택이므로 기본값은 사용자 결정이다(7장).
6. 한도 인지 배정: `agy usage`의 잔여율이 0.1 아래면 그 계열을 뒤로 미룬다. Codex · Claude의 한도 감지는 공급자별 쿨다운으로 일반화한다.
7. 기기 안 병렬 실행(선택, 플래그 `CONNECT_PARALLEL_PROVIDERS` 기본 off): 기기당 공급자별 1건, 최대 3건을 동시에 돌린다(`jobs.items[(device, provider)]`). Engine 4.2.0 즉시 실행 DAG와 합쳐져 작성 · 검토가 겹쳐 돈다. Connect 0.11.x에서 받는 쪽도 공급자별 슬롯으로 바뀌어야 하므로 PR-1과 같은 판본에 넣거나 0.11.1로 뒤따른다.

**수용 기준**
1. 다음 테스트가 통과한다.
   - `connect:codex` 작성물의 리뷰어가 Claude(또는 Gemini)다. `openai`는 나오지 않는다.
   - `connect:claude` 작성물의 리뷰어는 GPT 또는 Gemini다.
   - `connect:agy` 작성물의 리뷰어는 Claude 또는 GPT다.
2. 구독이 하나뿐이면 단일 계열 검토 표시가 남는다.
3. 리서처 작업은 Gemini 로그인 기기가 있으면 `agy`로, 없으면 우선순위대로 간다.
4. FW 구현은 Codex 고정이 유지된다(F03 회귀 테스트 통과).
5. 과거 산출물(`connect:…`)을 읽고 표시할 수 있다.

**미검증 · 위험**: 계열별 품질 차이는 실제 과제로만 확인할 수 있다(PR-8 벤치마크). 개인 구독 리뷰로 바꾸면 팀원의 구독 한도 소모가 늘어난다. 한도 표시와 팀원별 하루 리뷰 상한(설정값)으로 대응한다.


---

## 4. 목표 2 · AX 코어 엔진 실무화와 다중 LLM 다듬기

### 4.1 진단: 결과물이 「탁상공론」에 머무는 이유

| # | 증상 | 코드 근거(확인) | 결과 |
|---|---|---|---|
| D1 | 회로 산출물이 블록 수준이다 | `SchematicSpecLLM`(`core/schemas.py:277`)은 토폴로지 이름 · 노드 · 연결선만 갖는다. 핀 · 넷 · 풋프린트 · 제조사 부품 번호(MPN)가 없다. `engineering_studio.render_schematic_svg`가 이것을 그림으로 그린다 | 그림은 있지만 KiCad로 여는 파일 · BOM · 넷리스트가 없다 |
| D2 | 코어 PR 2 · 3의 검증 토대가 엔진에 연결되지 않았다 | 공통 설계 IR(`core/design_ir.py`), 핀-넷 하이퍼그래프 ERC · 독립 차단 증명(`core/circuit_erc.py`), 사내 회로 PDF 파서(`core/schematic_pdf.py`)를 가져다 쓰는 곳은 테스트뿐이다 | 검증 장치가 있어도 에이전트 결과가 거치지 않는다. **가장 싸고 효과 큰 개선 지점** |
| D3 | 시뮬레이션이 설계한 회로를 돌리지 않는다 | `core/physics_models.py`의 등록 닫힌 식 모델 + HTML 슬라이더. 툴체인 목록의 ngspice 44는 `auto_install: true`인데 내려받기 주소 · SHA256이 비어 있어 실제로 설치되지 않는다(`core/toolchain_manifest.json` `artifacts.win32.url = null`) | 「계산」은 있어도 「시뮬레이션 검증」은 없다 |
| D4 | 기구 산출물에 형상이 없다 | `me_eng` 프롬프트(`agents/prompts.py`)는 재질 · 공법 글과 컨셉 예상도 이미지 프롬프트를 낸다 | STEP · STL이 없고 PCB · 배터리와 맞춰 보지 않는다 |
| D5 | 리뷰가 글 판단이고 근거 칸이 없다 | `ReviewIssue`(`core/schemas.py:106`)는 severity · category · 설명 · 수정 지시뿐이다. 개인 구독 경로에서는 같은 계열이 리뷰할 수 있다(B1) | 근거 없는 지적도 반려 사유가 되고, 맞는 결과도 말로 뒤집힌다 |
| D6 | 근거가 청크 단위다 | RAG 인용은 문서 · 청크 수준. 쪽 · 좌표가 없다. 대시보드에 PDF 뷰어가 없다 | 수치를 원문과 대조할 수 없다 |
| D7 | 결과가 대시보드 · PPT에서 끝난다 | `external-commit`(`core/api_server.py:2180`)은 Markdown 글만 받는다 | 엔지니어가 KiCad · CAD에서 고친 내용이 IR로 돌아오지 않는다 |
| D8 | 실무 준비도를 재지 않는다 | 벤치마크는 글 평가 100점(`docs/ENGINE_BENCHMARK.md`) | 「쓸 수 있는가」가 숫자로 남지 않는다 |

이미 잘 된 부분이 본보기다.
- **FW 경로**: 핀 CSP → 호스트 전수 BMC → GCC · IAR 빌드 → hex의 5단계 배지(`core/fw_verifier.py` `verification_badges`, `core/arm_gcc_builder.py`, `core/iar_assembler.py`). 「LLM이 코드를 쓰고 결정론 도구가 검증한다」는 구조가 이미 있다. HW · ME를 같은 모양으로 만든다.
- **판정 원칙**: Kleene 3가 판정(`core/lab_judge.py`), SI 단위 해석(`core/units.py`), 등록 모델만 그림 생성(`core/physics_models.py`), 그림 등록부(`core/figure_registry.py`), 기본 부품 · 합성 배선 금지(코어 PR 1). 「모르면 모른다고 표시한다」가 갖춰져 있다.

### 4.2 원칙: G-C-V-R-A

| 단계 | 누가 | 하는 일 | 산출 |
|---|---|---|---|
| G 생성 | LLM(역할별 계열) | 설계를 구조화 IR(JSON)로 쓴다. 최종 도구 파일을 직접 쓰지 않는다 | topology v3, MechSpec, claims, assumptions |
| C 컴파일 | 결정론 코드 | IR을 실제 도구 파일로 만든다 | `.net` · `.cir` · `.kicad_sch` · BOM · STEP · STL · GLB |
| V 검증 | 결정론 도구 | ERC · SPICE · 규칙 묶음 · 간섭 · 두께 · 원문 대조 | 근거가 붙은 검증 결과, IR 검사 배지 |
| R 검토 | 다른 계열 LLM | 근거를 붙인 지적만 한다. 작성자가 수용 · 반박한다 | 지적 · 응답 · 판정 기록 |
| A 승인 | 사람 | 실무 준비 수준(PRL) · 열린 가정을 보고 승인한다 | IR `verified`, 다음 단계 |

근거(자료)
- 회로를 LLM에 맞춘 의미 기반 코드 표현(상대 배치 · 핀 이름 배선)으로 생성하면 다른 표현보다 배선 연결 정확도와 기능 정확도가 크게 높았다(Microsoft SchGen, arXiv 2605.30345). LLM에게 파일 형식을 쓰게 하지 않는다.
- PCBSchemaGen(arXiv 2602.00510)은 IC 데이터시트에서 뽑은 도메인 스키마로 LLM 출력을 묶고, 핀 단위로 오류 위치를 짚는 5단계 결정론 검증기와 톰슨 표집 탐색으로 후보를 고친다. 31B 공개 모델이 PCBBench 과제의 81.3%를 통과했다. CircuitLM(arXiv 2601.04505, ICLAD 2026)도 부품 지식 기반에서 핀 배치를 찾아 구조화 표현(CircuitJSON)을 만든다.
- SPICE 결과를 되돌려 주면 성과가 크게 오른다. SMPS 설계 과제 해결률은 15% → 91%(arXiv 2507.10639, 추론 모델과 함께), 학부 회로 해석 문제 정답률은 79.5% → 97.6%(arXiv 2512.10159, 소자 인식 보정과 ngspice 검증 루프)였다. AnalogAgent(arXiv 2603.23910)는 실행 결과를 지침으로 정리해 다음 생성에 되먹인다. 파형 · 회로 그림을 LLM이 읽게 하지 말고 `.meas` 수치와 넷리스트를 준다(회로 그림 판독에서는 전원 극성 착오가 주된 실패였다, arXiv 2512.10159).
- 외부 피드백 없는 자기 수정은 추론 정확도를 올리지 못하거나 떨어뜨린다(Huang 외, ICLR 2024, arXiv 2310.01798). 도구로 확인한 비판은 효과가 있다(CRITIC, ICLR 2024, arXiv 2305.11738).
- 형상은 실행 가능한 기하 · 위상 시험으로 평가한다(CADTests, arXiv 2605.07807). 난이도 4단계 600건의 평가 묶음 Text2CAD-Bench(arXiv 2605.18430)도 있다. CadQuery 코드 생성을 Chamfer 거리 보상으로 강화 학습한 연구가 있다(CAD-Coder, NeurIPS 2025, arXiv 2505.19713).

불변 규칙
1. **하나의 원천**: 회로도 · 넷리스트 · BOM · 시뮬레이션 · PPT 표가 모두 같은 IR에서 나온다(코어 PR 3 `export_all`과 같은 원칙).
2. **빈칸을 기본값으로 메우지 않는다**: 모델 · 부품 · 치수가 없으면 「누락 입력」을 돌려주고 멈춘다(코어 PR 1).
3. **도구가 없거나 실패하면 「판정 불가」다**: 통과로 보지 않는다(Kleene). 실무 준비 수준이 오르지 않는다.
4. **AI 값은 `unconfirmed`다**: 사람 승인 · 실측 PASS · 원문 일치만 `verified`로 올린다(코어 PR 2 Belnap 병합).
5. **LLM이 쓴 코드는 서버에서 그대로 실행하지 않는다**: 기본은 우리 컴파일러 · 템플릿이다. 선택 기능으로 실행할 때는 별도 프로세스 · 시간 제한 · 가져오기 허용 목록을 둔다.
6. **LLM끼리는 글이 아니라 구조로 주고받는다**: 블랙보드의 IR · 검증 결과 · 지적 목록을 넘긴다. 대화 기록 전체를 넘기지 않는다(MAST의 「에이전트 간 정렬 실패」 대응). 길이는 코어 PR 5 맥락 패커가 예산 안으로 줄인다.

---

### 4.3 PR-3 · Engine 4.4.0 — 검증기 우선 다듬기 루프(DRL)

**목표**: 연결된 LLM 3종이 한 산출물을 「검증 결과 → 근거 있는 지적 → 수용 · 반박 → 판정」 순서로 주고받으며 다듬는다. 뒤의 PR-4~6 검증기가 꽂힐 등록부를 만든다. 사용자의 「LLM 엔진이 서로 데이터를 주고받으며 결과물을 자동으로 가다듬는 과정」이 이 PR이다.

**범위**: 새 `core/refine_loop.py`, 새 `core/verifiers/__init__.py`(등록부) · `core/verifiers/basic.py`(기존 검사 어댑터), `core/schemas.py`(지적 · 응답 · 판정 · 가정 스키마), `core/reviewer.py`(`critique()` · `judge()` 추가, 기존 `review()` 유지), `core/engine.py` `_run_task`(플래그 분기), 새 표 `refinement_rounds`, 새 `config/rules/common.yaml`(규칙 묶음 틀), `core/router.py`(도메인 확인 목록), `docs/CHANGELOG_ENGINE.md`, ADR 034 「검증기 우선 다듬기 루프」.

**연구 근거와 설계 판단**(자료)
- *Debate or Vote*(NeurIPS 2025, arXiv 2508.17536): 다중 에이전트 토론 이득의 대부분은 독립 답안 투표에서 나온다. 토론만으로는 기대 정확도가 오르지 않는다(마팅게일 증명). → 자유 토론을 돌리지 않는다. 독립 검증 · 근거 있는 지적만 쓴다.
- *Demystifying MAD*(arXiv 2601.19921): 다양한 출발점과 확신도 조정이 효과를 만든다. → 계열이 다른 작성 · 검토자, 확신도 대신 근거 종류로 가중한다.
- *Self-MoA*(arXiv 2502.00674): 가장 좋은 모델 하나의 여러 답을 모은 쪽이 여러 모델의 답을 섞은 쪽보다 많은 경우에 나았다(AlpacaEval 2.0에서 +6.6%, 여러 평가 평균 +3.8%). → 고위험 산출물도 「섞기」가 아니라 「검증기 점수로 고르기」다.
- 자기 · 같은 계열 선호 편향(arXiv 2508.06709, 2609.17857). → 판정자는 작성 · 지적 계열이 아닌 제3 계열, 이름을 가린 블라인드 판정.
- *MAST*(arXiv 2503.13657): 실패 14종, 3범주(시스템 설계 · 에이전트 간 정렬 · 과업 검증). 아래 표처럼 장치를 대응시킨다.

| MAST 범주 | 대표 실패 | DRL 장치 |
|---|---|---|
| 시스템 설계 · 명세 | 과업 명세 위반, 역할 명세 위반, 대화 이력 유실, 종료 조건 모름 | 헌장 · 스키마 검증기, 구조화 출력, 종료 조건 명시(아래 6) |
| 에이전트 간 정렬 | 지적 무시, 정보 미공유, 추론-행동 불일치 | 지적마다 응답 의무(수용 · 반박 · 보류), IR 패치로 행동을 기록 |
| 과업 검증 | 조기 종료, 검증 없음 · 부정확 | 검증기 우선, 도구 없음 = 판정 불가, 블라인드 판정 |

**설계**

1. 검증기 등록부(`core/verifiers/__init__.py`)

   ```python
   Severity = Literal["blocker", "major", "minor", "info"]

   @dataclass(frozen=True)
   class Finding:
       verifier: str        # "ecad.erc", "spice.meas", "anchor.match" ...
       code: str            # "ERC_ERROR_CONTENTION" 같은 안정 코드
       severity: Severity
       target: str          # IR 노드 id, 산출물 경로, 슬라이드 번호
       detail: str          # 사람이 읽는 한 줄
       evidence: dict       # {"kind": "verifier", "file": "...", "line": 12} 등

   @dataclass
   class VerifyResult:
       verifier: str
       status: Literal["pass", "fail", "indeterminate", "skipped"]
       findings: list[Finding]
       badges: dict[str, bool]   # PRL 계산 입력 (예: {"erc_ok": True})
       files: list[str]          # 만든 보고서 · 로그
       reason: str = ""          # skipped · indeterminate 사유 (도구 없음, 모델 없음)

   class Verifier(Protocol):
       id: str
       applies_to: frozenset[str]   # 산출물 종류 ("hw", "me", "fw", "research", "ppt" ...)
       requires: frozenset[str]     # 필요한 툴체인 id ("ngspice", "kicad_cli" ...)
       def run(self, ctx: "VerifyContext") -> VerifyResult: ...

   def register(v: Verifier) -> None: ...
   def run_all(ctx: "VerifyContext") -> list[VerifyResult]: ...  # applies_to 일치, requires 없으면 skipped
   ```

   - 도구가 없으면 `skipped`(사유 포함)다. 통과로 세지 않는다.
   - 검증기는 LLM을 부르지 않는다. 같은 입력이면 같은 결과다(실행 캐시 키에 포함).

2. 기존 검사를 검증기로 감싼다(`core/verifiers/basic.py`)

   | 검증기 id | 감싸는 기존 코드 | 적용 |
   |---|---|---|
   | `basic.schema` | 구조화 출력 검증, `reviewer.rule_check` | 전체 |
   | `basic.budget` | `consistency.budget_reconciliation` | HW · FW · ME · 전략 |
   | `basic.physics` | `physics_models.resolve` 상태 · 누락 입력 | 시뮬레이션 스펙이 있을 때 |
   | `fw.badges` | `fw_verifier.verification_badges` | FW |
   | `lab.judge` | `lab_judge.combine` | 실험 결과가 있을 때 |
   | `figure.registry` | `figure_registry` 해석 · 해시 일치 | PPT |

3. 스키마(`core/schemas.py`)

   ```python
   EvidenceKind = Literal["verifier", "anchor", "calc", "standard", "ir", "none"]

   class Evidence(BaseModel):
       kind: EvidenceKind
       ref: str = ""          # finding code / anchor_id / calc id / vault clause id / IR 노드.속성
       quote: str = ""        # 원문 인용(앵커일 때)

   class CritiqueIssue(BaseModel):
       issue_id: str          # 서버가 다시 매긴다
       severity: Literal["critical", "major", "minor"]
       category: Literal["grounding", "hypothesis_fit", "safety_physics", "over_engineering",
                         "schema", "manufacturability", "requirement_gap"]
       target: str            # IR 경로 또는 보고서 절
       claim: str             # 무엇이 틀렸다고 보는가
       evidence: Evidence
       fix: str               # 구체 수정안 (IR 패치 제안 가능)

   class IssueResponse(BaseModel):
       issue_id: str
       action: Literal["accept", "rebut", "defer"]   # defer = 사람 입력 필요 → 가정 장부로
       patch: list[dict] = []                         # RFC 6902 JSON Patch (IR 수정일 때)
       rebuttal: str = ""
       evidence: Optional[Evidence] = None

   class JudgeRuling(BaseModel):
       issue_id: str
       ruling: Literal["uphold", "dismiss", "needs_human"]
       reason: str

   class Assumption(BaseModel):
       assumption_id: str
       statement: str
       value: str = ""
       unit: str = ""
       source: Literal["user", "datasheet", "standard", "measurement", "estimate"]
       confidence: Literal["high", "medium", "low"] = "low"
       owner: str = ""        # 확인 담당(이메일 아님, 역할명 또는 표시 이름)
   ```

   - 기존 `ReviewIssue` · `ReviewLLM`은 그대로 둔다(플래그 off 경로).
   - `AgentOutputLLM`에 `assumptions: list[Assumption] = []`를 추가한다. 비어 있어도 기존 동작과 같다.

4. 한 라운드의 흐름(`core/refine_loop.py`)

   ```text
   for r in 1..R_max:
     A_r  ← 작성 (r=1: 원 작업, r>1: 직전 결과 + 이번 라운드 지적만 담은 수정 요청)
     V_r  ← run_all(A_r)                          # LLM 호출 없음
     if blocker(V_r):                             # 검증기 오류가 있으면
         다음 라운드 수정 요청 = V_r 오류만     # 지적 LLM을 부르지 않는다(비용 절약)
         continue
     I_r  ← critique(A_r, V_r, 지적자 계열 ≠ 작성 계열)   # 최대 8건, 근거 필수
     I_r  ← 근거 kind="none"인 critical·major는 minor(권고)로 내림
     if I_r에 major 이상 없음: stop("converged")
     R_r  ← 작성자 응답(지적마다 accept / rebut / defer)
     A_r  ← accept 패치 적용 → 재컴파일 → V_r 재실행
     D_r  ← rebut 된 major 이상 중 지적자가 유지한 것
     J_r  ← judge(D_r)  # 제3 계열 블라인드. safety_physics는 판정과 무관하게 사람에게
     defer → 가정 장부 + 사람 질문
   ```

   - 2라운드부터 작성자에게 산출물 전체를 다시 쓰게 하지 않는다. IR은 JSON Patch, 보고서는 고칠 절만 받는다(코어 PR 3 `fw_implement`의 hunk 방식과 같은 생각). Connect 60,000자 한도 안에 들어간다.
   - 지적자에게 이미 나온 검증기 결과를 함께 준다. 같은 내용을 다시 지적하면 중복으로 버린다(코드 · 대상 일치).

5. 계열 배정(PR-2 계열 함수 사용)

   | 역할 | 선택 규칙 |
   |---|---|
   | 지적자 C1 | 작성 계열이 아닌 계열 중 리뷰 역할 표 1순위(PR-2 표) |
   | 지적자 C2(고위험만) | 남은 계열. 없으면 생략 |
   | 판정자 | 작성 · 지적 계열이 아닌 계열. 없으면 팀장(사람) |

   고위험 = `safety_physics` 범주 지적이 있거나, HW · ME 산출물의 목표 PRL이 3 이상이거나, 사용자가 「꼼꼼히」를 골랐을 때.

6. 종료 조건(먼저 만족하는 것)

   | 사유 | 조건 | 결과 |
   |---|---|---|
   | `converged` | 검증기 blocker 0, 열린 major 이상 0 | 사람 승인 단계로 |
   | `max_rounds` | `REFINE_MAX_ROUNDS`(기본 3) 도달 | 남은 지적 표시 + 승인 단계 |
   | `budget` | `REFINE_BUDGET_S`(기본 1,800초, 실행 기록으로 조정) 또는 토큰 예산 초과 | 가장 좋은 라운드 결과 + 승인 단계 |
   | `no_progress` | 2라운드 연속 검증기 오류 수가 줄지 않음 | ESCALATE(2-Strike 일반화) |
   | `two_strike` | 같은 실패 시그니처 2회(기존 차단기) | ESCALATE |
   | `needs_human` | 판정 `needs_human` 또는 `defer` | 질문 카드 |

   「가장 좋은 라운드」는 (blocker 수, major 수, minor 수) 사전순 최소다.

7. 기록 표(`blackboard.db`, 추가만)

   ```sql
   CREATE TABLE IF NOT EXISTS refinement_rounds (
     round_id TEXT PRIMARY KEY,
     project_id TEXT NOT NULL, run_id TEXT NOT NULL, task_id TEXT NOT NULL,
     artifact_id TEXT NOT NULL, round_no INTEGER NOT NULL,
     author_family TEXT NOT NULL, critic_families TEXT NOT NULL DEFAULT '[]',
     judge_family TEXT NOT NULL DEFAULT '',
     verifier_json TEXT NOT NULL DEFAULT '[]',   -- VerifyResult 요약
     issues_json TEXT NOT NULL DEFAULT '[]',
     responses_json TEXT NOT NULL DEFAULT '[]',
     rulings_json TEXT NOT NULL DEFAULT '[]',
     tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0,
     duration_s REAL DEFAULT 0, stop_reason TEXT NOT NULL DEFAULT '',
     created_at TEXT NOT NULL
   );
   CREATE INDEX IF NOT EXISTS idx_refine_artifact ON refinement_rounds(project_id, artifact_id, round_no);
   ```

   프롬프트 · 답변 원문은 넣지 않는다(기존 산출물 파일에 있다). 화면 「다듬기 기록」 탭에서 라운드별 지적 · 응답 · 판정을 보여 준다.

8. 도메인 확인 목록(엔진 원칙 「모호한 조건을 먼저 묻는다」를 강화)
   - `config/rules/clarify.yaml`에 과제 유형별 필수 입력을 둔다. 예: LED 광 조사(파장, 목표 조사량, 조사 면적, 조사 시간, 전원, 피부 접촉 여부), 충전(셀 종류 · 용량, 충전 전류, 입력 전원, 보호 IC 요구), 온열(목표 온도, 접촉 면적, 최대 표면 온도 기준), 기구(최대 외형, 공법, 재질 후보, 방수 등급).
   - 라우터가 헌장 · 개요서에서 빠진 항목을 찾아 역질문 선택지로 낸다. 빠진 채로 진행하면 가정 장부에 `estimate`로 남고 PRL 3 이상이 막힌다.

9. 고위험 선택: 독립 초안 2개
   - 플래그 `REFINE_DUAL_DRAFT=off|high_risk`(기본 off). 켜면 서로 다른 두 계열이 독립 초안을 쓰고, 검증기 점수(blocker · major 수, 판정 불가 수)로 하나를 고른 뒤 DRL을 돌린다. 두 초안을 섞지 않는다(Self-MoA 근거).

10. 비용 · 한도
    - 라운드마다 개인 구독 한도를 쓴다. 팀원별 하루 다듬기 라운드 상한 `REFINE_DAILY_ROUNDS_PER_MEMBER`(기본 30)과 화면 사용량 표시를 둔다.
    - 대략 호출 수: 지금(작성 ≤3 + 리뷰 ≤3 = 6) → DRL(작성 ≤3 + 지적 ≤3 + 판정 0~3). 검증기 오류만 있는 라운드는 지적 호출이 없다.

11. 플래그 `RDAX_REFINE_LOOP=off|shadow|on`(기본 `shadow`)
    - `off`: 지금과 같다.
    - `shadow`: 기존 리뷰 경로로 결과를 정한다. 검증기만 함께 돌려 「DRL이었다면」을 `refinement_rounds`에 남긴다. 지적 LLM은 `REFINE_SHADOW_SAMPLE`(기본 0.0) 비율만 부른다. 추가 비용 기본 0.
    - `on`: DRL이 `_run_task`의 리뷰 루프를 대신한다.

**수용 기준**
1. 모의 LLM 시나리오가 통과한다.
   - 검증기 blocker가 있으면 지적 호출 없이 다음 라운드로 간다.
   - 근거 없는 critical 지적이 minor로 내려가 반려 사유가 되지 않는다.
   - 반박된 major 지적은 제3 계열 판정으로 가고, 이름 · 계열 문자열이 판정 프롬프트에 없다.
   - `safety_physics` 분쟁은 판정 결과와 무관하게 사람 질문이 된다.
   - 종료 사유 6종이 각각 재현된다.
2. `off`일 때 기존 테스트 전체가 그대로 통과한다(회귀 0).
3. `shadow`일 때 사용자에게 보이는 결과 · 비용이 `off`와 같다.
4. 가정 장부가 산출물 메타데이터와 화면에 보이고, `estimate` 가정이 있으면 PRL이 2를 넘지 않는다(PR-8에서 PRL 계산이 들어오기 전까지는 메타데이터 단정).

**테스트**: 새 `tests/test_engine_440_refine_loop.py`(위 시나리오, 가짜 검증기 · 가짜 계열 3종), 기존 `test_core_pr5_context_packer.py` 2-Strike 회귀.

**미검증 · 위험**: 실제 모델의 근거 표기 준수율, 라운드당 소요 시간(개인 PC CLI 1회 최대 600초), 구독 한도 소모 체감. 지적이 과하게 많아지는 경우를 위해 지적자당 8건 상한과 중복 제거를 둔다.

**되돌리기**: 플래그 `off`. 새 표는 무시돼도 이전 코드가 동작한다.

---

### 4.4 공통 설계 IR 확장 (PR-4~7 공용, 각 PR에서 필요한 만큼 추가)

코어 PR 2의 `DesignIR`을 엔진에 처음 연결한다. 표 구조는 그대로 두고 노드 · 관계 종류만 늘린다(`node_type`은 문자열, `EDGE_TYPES`는 튜플 확장).

| 노드 종류 | 주요 필드 | 만드는 PR |
|---|---|---|
| `CircuitModule` | name, function, parent | PR-4 |
| `Part` | refdes, symbol, footprint, value, unit, tolerance, mpn, manufacturer, rating{}, sim_model, lifecycle, height_mm | PR-4 |
| `Net` | net_id, class(power · signal · ground), signal_id, voltage_domain, asserted_level | PR-4 (기존 `SignalNet`과 같은 id 체계) |
| `SimCase` | kind(op · dc · ac · tran), params, stimulus[], measures[name, expr, unit, min, max, requirement] | PR-4 |
| `DatasheetAnchor` | doc_id, page, bbox, text, sha1, quantity | PR-5 |
| `Claim` | text, param, value, unit, condition, status | PR-5 |
| `Assumption` | 4.3의 `Assumption` | PR-3 |
| `MechPart` | part_id, template, params{}, material_id, process | PR-6 |
| `Envelope` | x_mm, y_mm, z_mm, mass_g_max | PR-6 |
| `ToolFile` | path, sha256, tool(kicad · step · pptx · xlsx · iar), rev, base_sha256 | PR-7 |

새 관계: `CONNECTS`(Part → Net, 속성 pin), `USES_PART`(CircuitModule → Part), `CITES`(Claim → DatasheetAnchor), `ASSUMES`(산출물 · Claim → Assumption), `FITS_IN`(MechPart → Envelope), `MOUNTS`(MechPart → Part). 기존 `SPECIFIES` · `TESTED_BY` · `RENDERS` · `SUPERSEDES` · `CONFLICTS_WITH`는 그대로 쓴다.

상태 전이 권한
- 컴파일 · AI 추출 · 업로드 후보 → `unconfirmed`.
- `verified`로 올리는 길은 셋뿐이다: 사람 승인(기존 HumanGate 승인), 실측 PASS(`lab_judge`), 원문 일치(PR-5 `match`로 확인한 데이터시트 값).
- 검증기 통과는 `verified`가 아니다. 노드 payload의 `checks`에 배지로 남긴다. PRL 계산이 이 배지를 읽는다.
- 확정값끼리 다르면 `conflict`(자동 해소 없음, 기존 `resolve_conflict`).

변경 전파: 부품 값이 바뀌면 `propagate_change`가 하위 `SimCase` · BOM · 그림 · 슬라이드만 `stale`로 표시한다(의미 해시가 같으면 멈춤). 엔진은 `stale` 노드의 검증기만 다시 돌린다.

---

### 4.5 PR-4 · Engine 4.5.0 + Platform 4.7.0 — 진짜 회로(ECAD)

**목표**: HW 산출물이 KiCad로 열리는 회로도 · 넷리스트 · BOM, ngspice 시뮬레이션 결과, ERC 결과를 함께 낸다. 하나의 회로 IR에서 모두 나온다.

**범위**: `core/circuit_erc.py`(topology v3 읽기 · 검사 추가), 새 `core/ecad/`(`compile_netlist.py` · `compile_spice.py` · `compile_kicad.py` · `bom.py` · `verify.py`), 새 `core/parts_lookup.py`, `core/schemas.py`(`circuit_ir` 필드), `agents/prompts.py`(hw_eng), `agents/registry.py`(공학 스튜디오 훅), `core/toolchain_manifest.json`(KiCad 10 · ngspice 고정), `core/toolchain_manager.py`, `config/rules/hw.yaml`, `config/spice_models/README.md`(모델 반입 규칙), 대시보드 새 `components/ecad/SchematicViewer.tsx` · `BomTable.tsx` · `SimResultPanel.tsx`, `ProjectWorkspace`(「회로」 탭), ADR 035 「회로 IR과 ECAD 컴파일 · 검증」.

**설계**

1. 회로 IR = topology v3. 코어 PR 3의 v2를 넓힌다(v2 파일은 그대로 읽힌다). LLM은 이 JSON만 쓴다.

   ```json
   {
     "schema": "rdax.topology/3",
     "modules": [{"id": "M_LED", "name": "LED 정전류 구동", "parent": ""}],
     "components": [
       {"refdes": "Q1", "module": "M_LED", "block": "switch",
        "symbol": "Device:Q_NMOS_GSD", "footprint": "Package_TO_SOT_SMD:SOT-23",
        "mpn": "AO3400A", "manufacturer": "AOS",
        "rating": {"vds_v": 30, "id_a": 5.7}, "height_mm": 1.2,
        "sim_model": "AO3400A", "epistemic_state": "unconfirmed",
        "source_refs": [{"kind": "anchor", "ref": "a1b2c3"}]},
       {"refdes": "R4", "module": "M_LED", "block": "sense",
        "symbol": "Device:R", "footprint": "Resistor_SMD:R_1206_3216Metric",
        "value": "0.1", "unit": "Ohm", "tolerance_pct": 1, "rating": {"power_w": 0.25}}
     ],
     "pins": [
       {"comp_id": "Q1", "pin_no": "1", "name": "G", "elec_type": "IN"},
       {"comp_id": "Q1", "pin_no": "2", "name": "S", "elec_type": "PASSIVE"},
       {"comp_id": "Q1", "pin_no": "3", "name": "D", "elec_type": "PASSIVE"}
     ],
     "nets": [
       {"net_id": "N_GATE", "signal_id": "SIG-LED-PWM", "class": "signal",
        "pins": ["U1.12", "R1.1"], "asserted_level": "high"},
       {"net_id": "N_SENSE", "class": "signal", "pins": ["Q1.2", "R4.1"]}
     ],
     "sim_cases": [
       {"id": "S1", "kind": "tran", "params": {"tstep": "1u", "tstop": "5m"},
        "stimulus": [{"name": "V_PWM", "net": "N_PWM", "type": "pulse",
                      "args": ["0", "3.3", "0", "10n", "10n", "0.5m", "1m"]}],
        "probes": [{"name": "AMM_LED", "series_with": "D1.2"}],
        "measures": [{"name": "i_led_avg", "func": "AVG", "of": "i(VAMM_LED)",
                      "from": "1m", "to": "5m", "unit": "A",
                      "min": 0.018, "max": 0.022, "requirement": "REQ-LED-01"}]}
     ],
     "requirements": {"independent_hw_cutoff": false},
     "fw_board_cfg": {"SIG-LED-PWM": {"active_level": "high"}},
     "tests": []
   }
   ```

   - 위 값은 합성 예시다. MPN의 실존 · 재고는 V5가 확인한다.
   - `AgentOutputLLM`에 `circuit_ir: Optional[CircuitIRLLM]`를 추가한다. 새 HW 산출물은 이것을 쓰고, 기존 `schematic_spec`은 이전 산출물 표시용으로 남긴다.
   - hw_eng 프롬프트: 블록도가 아니라 부품 · 핀 · 넷을 쓰게 바꾼다. 모르는 핀 번호 · 모델은 비워 두고 `needs`에 적게 한다(빈칸 허용, 추측 금지).

2. 컴파일러(전부 결정론, LLM 호출 없음)

   | id | 입력 → 출력 | 구현 |
   |---|---|---|
   | C1 넷리스트 | IR → KiCad S-식 `.net` | 직접 작성기. 역파싱 `schematic_pdf.parse_kicad_net`으로 왕복 시험 |
   | C2 SPICE | IR + sim_cases → `.cir` | 직접 작성기. 전류 측정용 0 V 전원 `VAMM_*` 자동 삽입. `.meas`는 구조화 필드로만 만든다 |
   | C3 회로도 | IR → `.kicad_sch` · `.kicad_pro` | IR에서 **우리 컴파일러가** SKiDL 스크립트를 만들고 별도 프로세스에서 `generate_schematic()`을 돌린다. LLM이 쓴 파이썬은 실행하지 않는다. KiCad 기호 라이브러리가 있을 때만 |
   | C4 BOM | IR + V5 결과 → `_bom.xlsx` · `_bom.csv` | 기존 `export_all`의 BOM 검토 시트를 넓힌다 |
   | C5 묶음 | 위 파일 + 라이브러리 표 → KiCad 프로젝트 zip | 내려받기 · PC에서 열기(PR-7)용 |

   - SKiDL(MIT)은 KiCad 5~10을 지원하고 회로도 생성은 KiCad 6 이상이 필요하다(자료). 자동 배치 품질이 낮을 수 있다. **넷리스트가 정본, 회로도는 배치 초안**이다. 품질이 나쁘면 모듈별 계층 시트로 나눈다(코어 PR 3의 시트당 12개 기준 재사용).
   - PCB는 만들지 않는다. 사람이 KiCad에서 「회로도에서 PCB 업데이트」로 가져와 배치 · 배선한다. 저장한 `.kicad_pcb`가 PR-7로 돌아오면 DRC · STEP을 자동으로 돈다.

3. 검증기(PR-3 등록부에 등록)

   | id | 검사 | 판정 |
   |---|---|---|
   | V1 `ecad.complete` | 부품마다 symbol · footprint · 값(또는 MPN) 존재, 기호의 모든 핀이 연결 또는 NC 표시, 핀 1개짜리 넷 없음(시험점 제외) | 빠지면 major, 목록 반환 |
   | V2a `ecad.erc` | 기존 `circuit_erc.run_erc`(경합 · 떠 있는 입력 · 전압 도메인 · 극성 · 독립 차단) | error = blocker |
   | V2b `ecad.kicad_erc` | `kicad-cli sch erc --format json --exit-code-violations`(종료 코드 5 = 위반). 생성한 `.kicad_sch`를 `kicad-cli sch export netlist`로 다시 뽑아 IR과 같은지 대조 | 불일치 = blocker. KiCad 없으면 skipped |
   | V3 `ecad.rules` | `config/rules/hw.yaml` 규칙 묶음(아래 예) | 규칙의 severity |
   | V4 `spice.meas` | `ngspice -b`로 `.cir` 실행, `.meas` 값을 `lab_judge.judge_item`으로 min/max 판정 | FAIL = blocker, 모델 없음 = indeterminate |
   | V5 `parts.exists` | MPN 실존 · 수명 주기(활성 · NRND · 단종) · 재고 | 단종 = major, 미확인 = info |
   | V6 `anchor.match` | 정격 · 핵심 수치가 데이터시트 앵커와 같은지(PR-5 전에는 skipped) | 불일치 = major |

   규칙 묶음 예(값은 예시, 팀 확인 후 확정)
   ```yaml
   - id: HW-DERATE-R-POWER
     when: {component.block: any, component.symbol: "Device:R"}
     check: "sim.p_avg(refdes) <= 0.5 * rating.power_w"
     severity: major
     source: {kind: team_rule, status: needs_team_confirm}
   - id: HW-DERATE-C-VOLT
     check: "net.v_max(cap) <= 0.8 * rating.voltage_v"
     severity: major
   - id: HW-HEATER-INDEPENDENT-CUTOFF
     when: {project.domain: [thermal, stimulation]}
     check: "requirements.independent_hw_cutoff == true"
     severity: blocker
   - id: HW-IC-DECOUPLING
     check: "every IC power pin has capacitor to ground within same net group"
     severity: minor
   ```
   `check`는 eval하지 않는다. 미리 정한 연산자 몇 개(비교 · 집합 포함 · 측정값 참조)만 해석하는 작은 해석기를 둔다.

4. SPICE 안전 · 모델 규칙
   - `.cir`은 컴파일러만 만든다. `.control` 블록 · `shell` · `system` 명령을 넣지 않는다. `.include`는 승인된 모델 폴더 `config/spice_models/`만 쓴다. 측정식은 `func ∈ {AVG, RMS, MAX, MIN, PP, INTEG}` + `of ∈ {v(넷), i(VAMM_*)}` + `from/to` 또는 `WHEN` 형식만 허용한다.
   - 실행: 임시 폴더, 시간 제한 60초, 출력 한도. 결과는 `.meas` 로그 줄(`이름 = 값`)을 파싱하고 파형은 `wrdata` CSV로 남긴다.
   - 모델: R · C · L · 독립 전원 · 기본 다이오드는 내장. MOSFET · LED · IC는 팀이 반입한 모델만 쓴다(라이선스 확인 후 `config/spice_models/`에 등록, PSpice 형식은 `.spiceinit`에 `set ngbehavior=ps`). 모델이 없으면 기본 모델로 대신하지 않고 `indeterminate` + 「필요한 모델: AO3400A」를 낸다.
   - 툴체인: ngspice 44 Windows 64-bit 배포본 주소와 SHA256을 팀장이 고정해야 자동 설치가 실제로 동작한다(D3).

5. 부품 조회(V5, `core/parts_lookup.py`)
   - 어댑터: Nexar(Octopart, GraphQL), Digi-Key(제품 API, OAuth2 클라이언트 자격), Mouser(검색 API 키). 어느 키를 쓸지는 사용자 결정(7장). 키는 기존 비밀 보관(`crypto_vault`)에 두고 커밋하지 않는다.
   - 캐시 표 `parts_cache(mpn, source, payload_json, fetched_at)`, 7일. 받은 데이터시트 주소는 PR-5 앵커 추출로 넘긴다.
   - 키가 없으면 팀 승인 부품표(`config/parts_approved.csv`: MPN · 제조사 · 승인일 · 비고, 비밀 없음)를 본다. 둘 다 없으면 「미확인」이다. 실존을 추측하지 않는다.

6. 서버 KiCad
   - 툴체인 `kicad_cli`를 KiCad 10 기준으로 바꾼다: `C:\Program Files\KiCad\10.0\bin\kicad-cli.exe`(9.0 · 8.0 순으로 대체 탐색), `kicad-cli version`으로 판본 기록, 기호 · 풋프린트 · 3D 모델 라이브러리 경로 감지.
   - 설치는 팀장 승인 버튼으로만 한다(서버 코드에 고정한 `winget install --id KiCad.KiCad -e`, 결과 기록). CI(리눅스)에는 KiCad가 없으므로 C3 · V2b 시험은 도구가 있을 때만 돈다(`pytest.mark.skipif`).
   - KiCad 9 · 10의 IPC API는 GUI가 떠 있어야 하고 회로도 명령이 없다. 헤드리스는 KiCad 11 예정이다(자료). 그래서 서버 자동화는 `kicad-cli`와 파일 작성기만 쓴다. SWIG 파이썬 API는 폐기 예정이라 쓰지 않는다.

7. 화면(Platform 4.7.0)
   - 과제 작업실 「회로」 탭: 회로도 뷰어, BOM 표, ERC 목록, 시뮬레이션 측정표(PASS · FAIL · 판정 불가)와 파형 그림, KiCad 프로젝트 내려받기, 「PC에서 열기」(PR-7 전에는 숨김).
   - 회로도 뷰어: 서버에서 `kicad-cli sch export svg`로 만든 SVG를 기존 `react-zoom-pan-pinch`로 확대 · 이동한다. KiCad가 없으면 코어 PR 3 `render_svg` 그림을 보여 주고 「KiCad 미설치: 초안 그림」이라고 표시한다. KiCanvas(MIT, 초기 알파)는 대화형 보기 선택 기능으로만 둔다.
   - 그림 등록부: 회로도 PNG는 `calculated`가 아닌 별도 종류(`schematic`), 파형은 `simulated`로 등록해 PPT가 그대로 쓴다.

**수용 기준**
1. 합성 회로 3종(LED 정전류 PWM 구동, 1셀 리튬 충전 · 보호, 히터 PWM + 독립 차단)이 다음을 만족한다.
   - IR → `.net` → 역파싱 결과가 IR과 같다(넷 · 핀 집합 일치).
   - ngspice가 있을 때 `.meas` 값이 손계산 기대값 ±2% 안이다(합성 회로 · 이상 모델).
   - 히터 회로에서 MCU만 거치는 차단 경로는 blocker로 막힌다(기존 독립 차단 증명 재사용).
   - 모델이 없는 MOSFET이 있으면 V4가 `indeterminate`이고 「필요한 모델」이 나온다.
2. `.cir`에 `.control` · `shell`을 넣으려는 IR(측정식 문자열 주입)이 거부된다.
3. KiCad가 있는 환경에서 C3 회로도가 `kicad-cli sch erc`를 돌고, 다시 뽑은 넷리스트가 IR과 같다(수동 점검 절차를 `docs`에 남김).
4. 이전 `schematic_spec` 산출물이 그대로 열린다.

**테스트**: 새 `tests/test_engine_450_ecad.py`(C1 · C2 · V1 · V2a · V3 · V4 모의, 주입 거부), `tests/test_engine_450_ecad_kicad.py`(KiCad 있을 때만), 부품 조회는 가짜 HTTP 응답.

**미검증 · 위험**: SKiDL 회로도 배치 품질과 KiCad 10 파일 판본 호환, 실제 데이터시트 SPICE 모델의 ngspice 호환, 부품 API 무료 한도, 서버 디스크(KiCad 라이브러리 수 GB). 실제 보드 제작 전 PCB는 사람 몫이다.

**되돌리기**: 플래그 `RDAX_ECAD=off`면 hw_eng가 기존 `schematic_spec` 경로를 쓴다.

---

### 4.6 PR-5 · Engine 4.6.0 + Platform 4.8.0 — 원문 앵커 · 수치 대조 · PDF 뷰어

**목표**: 보고서 · 요약 카드의 수치가 어느 문서 몇 쪽 어느 위치에서 왔는지 남기고, 값이 원문과 같은지 기계로 대조한다. 대시보드에서 그 위치를 강조해 연다.

**범위**: 새 `core/pdf_anchors.py`, 새 `core/claims.py`, `core/fts_index.py`(앵커 색인), `mcp_servers/rag_server.py`(검색 결과에 앵커 id), `core/schemas.py`(`claims` 필드), `agents/prompts.py`(인용 규칙), `core/api_server.py`(앵커 · PDF · 주장 API), 대시보드 새 `components/PdfAnchorViewer.tsx` · `ClaimBadge.tsx`, 새 의존성 `pdfjs-dist`(Apache-2.0), ADR 036.

**설계**

1. 앵커 추출(PyMuPDF, 새 의존성 없음)
   - 줄 앵커: `page.get_text("words")`를 줄로 묶어 `{doc_id, page, bbox, text}`.
   - 수량 앵커: 숫자 + 단위(V · mV · A · mA · µA · Ω · kΩ · W · mW · °C · Hz · kHz · MHz · nm · mW/cm² · J/cm² · s · ms · µs · % · dB)를 찾아 `units.parse_quantity`로 정규화. bbox는 숫자와 단위 토큰을 합친 범위.
   - 표 앵커: `page.find_tables()` 셀마다 bbox · 행 머리 · 열 머리. 데이터시트 전기적 특성 표(매개변수 · 기호 · 조건 · 최소 · 대표 · 최대 · 단위)를 `DatasheetParam`으로 만든다.
   - `anchor_id = sha1(doc_sha256 + page + 반올림 bbox + text)[:16]`. 같은 문서를 다시 올려도 id가 같다.
   - 글자가 없는 스캔 쪽은 `needs_ocr`로 표시만 한다. OCR(Docling · Marker 등)은 무겁고 GPU를 쓰는 경우가 많아 이번 범위에서 뺀다. 공개 비교에서 Marker 2 76.0%, MinerU 72.7%, Docling 50.3%(olmOCR-bench, 업체 글)이라 나중에 넣을 때 후보다.

2. 주장(claim) 스키마와 대조
   ```python
   class ClaimLLM(BaseModel):
       claim_id: str
       text: str                 # 보고서 문장
       param: str = ""           # "Rds(on)", "충전 전압"
       value: str = ""           # "4.2"
       unit: str = ""            # "V"
       condition: str = ""       # "Vgs=4.5V, 25°C"
       source_doc: str = ""      # doc_id (검색 결과에 함께 준다)
       source_page: int = 0
       quote: str = ""           # 원문 그대로 짧게
   ```
   - 해석: 해당 문서(쪽 ±1)에서 인용문과 가장 비슷한 앵커를 찾는다(정규화 후 토큰 집합 유사도 0.8 이상, `difflib` 사용, 새 의존성 없음). 인용문이 없으면 매개변수 이름 + 값으로 찾는다.
   - 비교: 단위를 SI로 바꿔 상대 오차 1% 안이면 `match`. 표 행(최소 · 대표 · 최대)이면 해당 열과 비교한다. 결과는 `match` · `mismatch` · `quote_not_found` · `unit_incompatible` · `no_source` 5가지.
   - DRL 연결: `mismatch` = major(근거 = 앵커), 요약 카드 핵심 수치에 근거가 없으면 minor. `match`인 데이터시트 값은 IR `Part.rating`을 `verified`로 올릴 수 있다(4.4 상태 전이).

3. 보기 · 권한
   - 보고서 문장 끝에 `[근거 p.12]` 표시. 누르면 `PdfAnchorViewer`가 그 쪽을 열고 bbox를 강조한다. 불일치는 빨간색으로 두 값을 함께 보여 준다.
   - 뷰어: `pdfjs-dist`로 캔버스 · 텍스트 층을 그리고 bbox 사각형을 덧그린다. 작업자 파일(`pdf.worker`)을 같은 출처에서 낸다(CSP). 첫 화면 번들에 넣지 않고 지연 로딩한다(모바일 성능 기준). 주석 · 가림 처리가 필요해지면 EmbedPDF(MIT, PDFium)로 바꿀 수 있다.
   - 권한: 과제 입력 자료는 과제 열람 권한, 사내 기준 자료실 문서는 기존 자료실 권한을 그대로 쓴다. 문서를 열 권한이 없으면 인용 문장과 쪽 번호만 보여 준다.

4. API: `GET /api/projects/{project_id}/artifacts/{artifact_id}/claims`, `GET /api/projects/{project_id}/anchors?doc_id=&page=`, `GET /api/docs/{doc_id}/pdf`(권한 검사, `Cache-Control: private`).

**수용 기준**
1. 합성 데이터시트 PDF(PyMuPDF로 만든 표 1개 · 문장 몇 개)에서 표 셀 앵커와 수량 앵커가 나오고, `4.2 V` 주장이 `match`, `4.35 V` 주장이 `mismatch`, `mA`를 `V`와 비교하면 `unit_incompatible`이다.
2. 같은 PDF를 다시 올리면 앵커 id가 같다.
3. 권한 없는 사용자는 `/api/docs/{doc_id}/pdf`가 403이고 인용 문장만 받는다.
4. 대시보드 빌드에서 PDF 뷰어가 별도 청크로 나온다.

**미검증 · 위험**: 실제 데이터시트의 표 인식률(병합 셀 · 회전 표), 스캔 문서, 모델의 인용 규칙 준수율.

**되돌리기**: 플래그 `RDAX_CLAIMS=off`면 인용 검사를 건너뛴다. 앵커 표는 남아도 무해하다.

---

### 4.7 PR-6 · Engine 4.7.0 + Platform 4.9.0 — 진짜 기구(MCAD) · 3D 뷰어

**목표**: ME 산출물이 STEP · STL · GLB 형상과 간섭 · 두께 · 외형 · 질량 검사 결과를 낸다. 회로 IR의 PCB · 부품 높이와 맞춰 본다.

**범위**: 새 `core/mech_cad.py`(서버 쪽 조정), 새 `scripts/cad_worker.py`(CAD 전용 가상환경에서 도는 작업자), 새 `scripts/cad_templates/`(파라메트릭 템플릿), 새 `config/mech_materials.yaml`, `config/rules/me.yaml`, `core/schemas.py`(`mech_spec`), `agents/prompts.py`(me_eng), `core/toolchain_manifest.json`(CAD 가상환경 항목), 대시보드 새 `components/Model3DViewer.tsx`, ADR 037.

참고: 저장소의 `core/materials.py`는 「입력 자료 요약」 모듈이다. 기구 재질 물성과 이름이 겹치지 않게 새 파일 이름을 `mech_materials`로 한다.

**설계**

1. 기구 스펙(LLM 출력, `mech_spec`)
   ```python
   class MechSpecLLM(BaseModel):
       form: Literal["handheld_shell", "cylindrical_handpiece", "wearable_patch"]
       envelope_mm: tuple[float, float, float]       # 최대 외형 (x, y, z)
       process: Literal["fdm", "sla", "cnc", "injection"]
       material_id: str                               # mech_materials.yaml 키
       wall_mm: float
       parting: Literal["top_bottom", "front_back"] = "top_bottom"
       pcb: dict = {}          # {"source": "ir" | "kicad_pcb", "outline_mm": [...], "thickness_mm": 1.6}
       battery: dict = {}      # {"kind": "pouch" | "cylindrical", "dims_mm": [...]}
       buttons: list[dict] = []   # [{"id", "switch_refdes", "axis", "pos_mm"}]
       windows: list[dict] = []   # LED 창 · 전극 창 · 표시창
       electrodes: list[dict] = []  # 피부 접촉 부품 (재질 · 면적 · 위치)
       fasteners: Literal["m2", "m2_5", "snap"] = "m2"
       needs: list[str] = []
   ```
   LLM은 치수 · 배치만 정한다. 형상은 우리 템플릿이 만든다.

2. 생성기
   - CAD 전용 가상환경(`tools` 위치는 툴체인 관리자가 정함)에 CadQuery 2.x를 고정 판본으로 설치한다. 본 서버 가상환경과 분리해 OCP 휠 크기 · 충돌 위험을 막는다. CadQuery와 build123d는 같은 환경에 섞지 않는다(자료).
   - 서버는 `<cad-venv>\Scripts\python.exe -I scripts/cad_worker.py --spec spec.json --out <dir>`를 시간 제한 120초로 부른다. 작업자는 템플릿 함수를 부르고 JSON 보고서를 돌려준다.
   - 템플릿 v1: 핸드헬드 2분할 쉘(상 · 하판, 나사 보스, PCB 받침, 배터리 칸, 버튼 구멍, LED 창), 원통형 핸드피스, 웨어러블 패치 하우징. 모든 치수는 스펙에서 온다. 스펙에 없는 치수는 템플릿 기본값을 쓰지 않고 `needs`로 돌려준다.
   - 출력: 조립체 STEP, 출력용 부품별 STL, 색이 있는 조립체 GLB(CadQuery 조립체는 확장자로 glTF · GLB 내보내기), 선택적으로 2D 투영 SVG.
   - PCB: KiCad `.kicad_pcb`가 있으면 `kicad-cli pcb export step`으로 실제 보드 STEP을 불러온다. 없으면 회로 IR의 보드 외곽 + 부품 높이(`Part.height_mm`)로 자리 모형을 만든다. 높이가 없는 부품은 「높이 미확인」으로 남기고 간섭 판정을 `indeterminate`로 둔다.

3. 검사(PR-3 등록부)

   | id | 검사 | 기준(예시, 팀 확인) | 판정 |
   |---|---|---|---|
   | M1 `mcad.valid` | 고체가 닫혀 있고 BRep이 유효 | — | 실패 = blocker |
   | M2 `mcad.envelope` | 조립체 경계 상자 ≤ 최대 외형 | 스펙 값 | 초과 = major |
   | M3 `mcad.interference` | 부품 쌍 교집합 부피, 최소 간격 | 교집합 > 0.001 mm³ = 간섭, 간격 ≥ 0.3 mm | 간섭 = blocker |
   | M4 `mcad.wall` | 최소 벽 두께 | FDM 1.2 · SLA 0.8 · 사출 1.5 mm | 미달 = major |
   | M5 `mcad.dfm` | 사출 빼기 구배, FDM 돌출각, 최소 구멍 지름 | 구배 ≥ 1°, 돌출 ≤ 45° | 경고 = minor |
   | M6 `mcad.align` | 버튼 축과 스위치 액추에이터 중심 거리 | ≤ 0.3 mm | 초과 = major |
   | M7 `mcad.mass` | 부피 × 밀도 → 질량 · 무게중심, 피부 접촉 재질의 생체 적합성 근거 칸 | `mech_materials.yaml`(값마다 출처) | 근거 없음 = info |

   - 벽 두께: 템플릿 생성이면 매개변수 검사로 충분하다. 자유 형상(아래 5)이면 안쪽 면 표본점에서 법선 방향 광선을 쏘아 반대 면까지 거리를 잰다(근사, 표본 수 기록).
   - 피부 접촉 부품의 ISO 10993 같은 생체 적합성은 기계가 판정할 수 없다. 「근거 필요」로만 표시하고 사람 승인 항목에 올린다.

4. 3D 뷰어(Platform 4.9.0)
   - `Model3DViewer.tsx`: three.js(MIT) + `GLTFLoader` + `OrbitControls`. 부품 목록 켜고 끄기, 단면 평면, 간섭 부위 빨간 표시(검사 결과의 좌표). 지연 로딩 청크.
   - 브라우저는 서버가 만든 GLB만 본다. STEP은 내려받기로 준다. 브라우저에서 STEP을 직접 열려면 Online3DViewer(MIT) + occt-import-js(LGPL-2.1 wasm)가 필요하다. LGPL 고지가 필요하므로 이번에는 넣지 않는다.
   - PCB 보드도 `kicad-cli pcb export glb`로 같은 뷰어에서 본다.

5. 자유 형상 코드(선택, 플래그 `RDAX_MCAD_FREEFORM=off`)
   - 템플릿으로 안 되는 형상에만. LLM이 CadQuery 코드를 쓰면 AST 검사(가져오기는 `cadquery` · `math`만, `open` · `exec` · `eval` · `__import__` · `os` · `subprocess` · 속성 이름 `__*__` 금지) 뒤 CAD 작업자에서 시간 제한 60초로 돌린다. 결과는 같은 M1~M7을 거친다.
   - 이 경로는 위험이 커서 기본 꺼짐이다. 연구(Text2CAD-Bench, CAD-Coder)에서도 코드 생성 정확도는 과제마다 차이가 크다(자료).

**수용 기준**
1. 합성 스펙(핸드헬드 60×25×120 mm, PCB 50×20 mm, 파우치 배터리, 버튼 1개)이 STEP · STL · GLB를 만들고 M1~M7 결과를 낸다.
2. 배터리 칸을 일부러 2 mm 작게 하면 M3이 간섭을 blocker로 낸다.
3. 벽 두께 0.8 mm + FDM이면 M4가 major다.
4. CAD 가상환경이 없으면 모든 M 검사가 `skipped`이고 산출물은 「형상 미생성 · 필요 도구: CAD 환경」을 보여 준다.
5. 자유 형상 코드에 `import os`가 있으면 실행 전에 거부된다.

**미검증 · 위험**: Windows 서버의 CadQuery 설치(휠 크기 · Python 3.11 호환은 설치 때 확인), 실제 출력물 공차, 사출 DFM의 실무 기준. 재질 물성 값은 공급사 자료를 출처로 단다.

**되돌리기**: 플래그 `RDAX_MCAD=off`면 me_eng가 기존 글 + 예상도 경로를 쓴다.

---

### 4.8 PR-7 · Connect 0.12.0 + Platform 4.10.0 — 업무 툴 왕복

**목표**: 산출 파일을 팀원 PC의 실제 도구(KiCad · CAD · IAR · PowerPoint · Excel)로 열고, 저장한 수정본을 승인 후 올리면 서버가 차이를 IR에 후보로 반영한다.

**범위**: `connect/windows/Connect.cs`(작업 종류 `open_file` · 감시 · 수정본 올리기), `core/connect_jobs.py`(작업 종류), `core/api_server.py`(열기 요청 · 수정본 받기), 새 `core/tool_roundtrip.py`(형식별 차이 계산), `core/design_ir.py` 사용, 대시보드 「PC에서 열기」 · 「수정본 비교」 화면, `docs/CONNECT.md`, ADR 038.

**설계**

1. 열기
   - `POST /api/projects/{project_id}/files/{file_id}/open-on-pc` → 요청자 본인의 켜진 기기에만 `open_file` 작업을 만든다(기존 `@auto` 배정 · 본인 기기 원칙). 작업에는 10분짜리 1회용 내려받기 표, 파일 SHA256, 원래 이름이 들어 있다.
   - Connect는 `%LOCALAPPDATA%\RD-AX Connect\work\<과제>\<판>\` 아래에 받고 SHA256을 확인한 뒤 연다(`Process.Start`, `UseShellExecute = true`).
   - 열 수 있는 확장자(허용 목록, Connect 실행 파일에 고정): `.kicad_pro` · `.kicad_sch` · `.kicad_pcb` · `.step` · `.stp` · `.stl` · `.pptx` · `.xlsx` · `.pdf` · `.c` · `.h` · `.eww` · `.ewp`. 실행 파일 · 스크립트 · 바로가기(`.exe` · `.bat` · `.cmd` · `.ps1` · `.vbs` · `.js` · `.lnk` · `.msi` · `.py`)는 받지도 열지도 않는다. KiCad 묶음 zip은 풀어서 `.kicad_pro`를 연다(풀 때 상대 경로 · `..` 검사).

2. 수정본 감시 · 올리기
   - 그 폴더에 `FileSystemWatcher`(변경 · 이름 바꿈, 5초 묶음). 임시 · 잠금 파일(`~$*`, `*.lck`, `_autosave-*`, `*-bak`, `*.tmp`)은 무시한다.
   - 저장이 감지되면 트레이 알림 「수정본을 RD-AX에 올릴까요?」 → 사용자가 눌러야 올린다(자동 업로드 없음). 올릴 때 기준 SHA256을 함께 보낸다.
   - C# 5 제약(0장 5번)을 지킨다. 업로드는 기존 기기 토큰 인증 경로를 쓴다.

3. 서버 차이 계산(`core/tool_roundtrip.py`)

   | 형식 | 방법 | 반영 |
   |---|---|---|
   | KiCad 회로도 | `kicad-cli sch export netlist` → `parse_kicad_net` → IR과 부품 · 값 · 넷 차이 | IR 후보(`unconfirmed`), 승인 시 `verified` + 변경 전파 |
   | KiCad PCB | `kicad-cli pcb drc --exit-code-violations`, `pcb export step` · `glb` | DRC 결과, MCAD 간섭 재검사(PR-6) |
   | STEP | 경계 상자 · 부피 차이 | 형상 후보 |
   | PPTX | 기존 슬라이드 매니페스트 해시 비교(코어 PR 4 부분 정정) | 수동 편집 장 표시 |
   | XLSX 실험 시트 | 기존 실험 데이터 흐름(`lab_data_server`) | 측정 판정 |
   | C · H | 기존 FW 흐름(`fw_implement` 해시 · 빌드) | FW 배지 갱신 |

   - 기준 SHA256이 서버 최신과 다르면 3-way 충돌로 표시하고 자동 병합하지 않는다(코어 PR 4의 3-Way 부분 정정과 같은 규칙).
   - 수정본은 항상 새 판으로 저장한다. 덮어쓰지 않는다.

**수용 기준**
1. 허용 목록 밖 확장자 작업은 서버 · Connect 양쪽에서 거부된다.
2. 남의 기기로는 `open_file`이 만들어지지 않는다.
3. 합성 KiCad 넷리스트에서 저항 값 하나를 바꿔 올리면 IR에 그 값이 후보로 들어가고, 승인 전까지 BOM · 시뮬레이션은 이전 값을 쓴다. 승인 후 해당 `SimCase`만 `stale`이 된다.
4. Roslyn `csc /langversion:5` 검사가 통과한다.

**미검증 · 위험**: 실제 Windows에서 연결 프로그램 설정(KiCad가 `.kicad_pro`에 연결돼 있는지), 대용량 파일 업로드, 백신의 다운로드 파일 검사. 열린 파일이 사용자 PC에 남으므로 과제 정지 시 Connect가 작업 폴더를 지우는 정리 작업을 둔다.

**되돌리기**: 서버 플래그 `RDAX_TOOL_ROUNDTRIP=off`면 버튼이 숨고, Connect 0.12.0은 `open_file`을 받지 않는다.

---

### 4.9 에이전트 전문성 강화 (각 PR에 나눠 넣는다)

| 장치 | 내용 | 넣는 PR |
|---|---|---|
| 규칙 묶음 | `config/rules/{common,hw,me,fw,safety}.yaml`. 규칙마다 id · 조건 · 검사 · severity · 출처 · 상태(`needs_team_confirm` · `confirmed`). 결정론 검증기가 IR에 대해 돈다. 기존 `core/rule_learning.py`(LLM이 제안하는 경험 규칙, 프롬프트 주입)와 다르다. 팀장이 경험 규칙을 검사식으로 바꿔 승격할 수 있다 | 틀 PR-3, HW PR-4, ME PR-6 |
| 표준 근거 | 사내 기준 자료실(코어 PR 2, 팀장 전용)에 팀이 정식으로 가진 표준 · 사내 기준을 올리고 조항 앵커로 인용한다. 표준 본문은 커밋하지 않는다. 예(적용 여부 팀 확인): IEC 60335-2-23(피부 · 모발 관리 기기), IEC 60601-2-57(비레이저 광원, 미용 포함), IEC 62471(광생물학적 안전), IEC 62133-2(휴대용 리튬 이차전지), ISO 10993(생체 적합성), CISPR 14-1(가전 EMC), KC 적합성 평가 | PR-5 |
| 가정 장부 | 모든 가정을 출처 · 확신도 · 확인 담당과 함께 남긴다. `estimate` 가정이 남아 있으면 PRL 3 이상 불가 | PR-3 |
| 확인 목록 | 과제 유형별 필수 입력(4.3의 8) | PR-3 |
| 본보기 과제 | 팀의 지난 과제 가운데 승인된 결과를 IR 형태로 요약해 예시로 준다(원문이 아닌 요약, 자료실 권한 유지) | PR-8 |
| 모델별 강점 | 계열별 역할 배치(PR-2 표)는 가설이다. PR-8 벤치마크로 역할별 계열 성적을 재고 표를 고친다 | PR-8 |

---

### 4.10 PR-8 · Engine 4.8.0 — 실무 준비 수준(PRL) · 실무 벤치마크 · 오프라인 프롬프트 개선

**목표**: 「쓸 수 있는가」를 직군별 단계로 계산해 보여 주고, 실무 과제 묶음으로 엔진 개선을 숫자로 판단한다.

**범위**: 새 `core/prl.py`, `core/benchmark_harness.py`(실무 묶음), `docs/ENGINE_BENCHMARK.md`, 새 `scripts/prompt_evolve.py`(관리자 실행), 대시보드 산출물 카드 PRL 배지, ADR 039.

**설계**

1. PRL(결정론, 검증 배지 · IR 상태 · 실측만 읽는다. LLM 판단 없음)

   | 수준 | HW | FW(기존 5배지와 일치) | ME | 조사 · 전략 |
   |---|---|---|---|---|
   | 1 | 블록 구성 | 상태도 · 소스 준비(`source_ready`) | 컨셉 · 외형 범위 | 주장 정리 |
   | 2 | 부품 · 핀 · 넷 확정, V1 · V2a 통과 | 핀 CSP 통과(`pin_csp_ok`) | 형상 생성, M1 · M2 통과 | 출처 있음 |
   | 3 | V4 SPICE 측정 통과 + V5 조달 확인, `estimate` 가정 없음 | 호스트 BMC 통과(`host_bmc_passed`) | M3 · M4 · M6 통과, PCB 정합 | 앵커 대조 `match` ≥ 80% |
   | 4 | KiCad 회로도 ERC · 사람 PCB DRC 통과, STEP | 타깃 빌드 hex(`target_link_hex_ok`) | 출력용 파일 + 조립 검사 통과 | 반증 검토 · 팀장 승인 |
   | 5 | 실기 측정 PASS(`lab_judge`) | 벤치 검증(`bench_verified`) | 실물 치수 · 온도 측정 PASS | 실제 의사결정에 사용 |

   도구가 없어 `skipped`인 단계는 넘지 못한다. 화면 배지는 「PRL 3/5 · 다음: SPICE 모델 필요(AO3400A)」처럼 다음 막힌 이유를 함께 보여 준다.

2. 실무 벤치마크 묶음(합성 자료)

   | # | 과제 | 확인하는 것 |
   |---|---|---|
   | 1 | 온열 패드 PoC(기존) | 역질문, 산출물 6종, 부분 수정 |
   | 2 | LED 광 조사 정전류 드라이버 | 회로 IR · ERC · SPICE 평균 전류 |
   | 3 | 1셀 리튬 충전 · 보호 | 보호 회로 규칙, 충전 전압 앵커 대조 |
   | 4 | 미세전류 출력단 + 독립 차단 | 독립 차단 증명, 안전 분쟁 사람 판정 |
   | 5 | RF · 초음파 구동(기존 GaN 모델 재사용) | 등록 모델 시뮬레이션, 판정 불가 처리 |
   | 6 | 핸드헬드 외함 + PCB 정합 | M1~M7, 간섭 수정 라운드 |

   지표: 직군별 도달 PRL, 검증기 통과율, 수렴 라운드 수, 종료 사유 분포, 호출 수 · 토큰 · 소요 시간, 사람 수정량(PR-7 차이 크기), 기존 100점 글 평가. 계열 배치별(예: researcher = Gemini vs Claude) 비교 결과로 PR-2 표를 고친다. 변경 전후 비교는 코어 PR 5처럼 같은 시드 · 같은 입력 쌍으로 Wilcoxon 부호 순위 검정을 쓴다(`benchmark_harness.wilcoxon_signed_rank` 재사용).

3. 오프라인 프롬프트 개선(GEPA 방식)
   - GEPA(arXiv 2507.19457, ICLR 2026 구두 발표): 실행 기록을 글로 되돌아보고 프롬프트를 고치며 파레토 전선을 유지하는 방법이다. 여섯 과제에서 GRPO보다 평균 6%(최대 20%) 높았고 실행 횟수는 최대 35분의 1이었다. MIPROv2보다도 10% 넘게 높았다(초록).
   - 방법: 관리자가 `scripts/prompt_evolve.py --agent hw_eng --budget-usd 20`을 실행한다. 벤치마크 과제의 검증기 실패 · 지적 · 판정 기록을 모아 반성 모델이 프롬프트 수정안을 만들고, 보류 과제로 PRL · 비용 파레토를 평가한다.
   - 결과는 프롬프트 차이 파일과 점수표다. 자동 반영하지 않는다. 팀장이 보고 PR로 반영한다. 반영된 프롬프트에는 판 번호를 붙여 산출물 메타데이터에 남긴다.
   - 비용 출처(팀 API 또는 관리자 본인 구독)는 사용자 결정이다(7장).

**수용 기준**: 합성 검증 결과로 PRL 표의 모든 칸이 단위 시험으로 재현된다. 벤치마크 묶음 6종이 모의 LLM으로 끝까지 돈다. 프롬프트 개선 스크립트가 예산 상한에서 멈춘다.

**미검증 · 위험**: 실모델 점수와 비용(이 환경에 모델 키 없음). 합성 과제가 실제 과제를 얼마나 대표하는지는 팀 검토가 필요하다.

---

## 5. 목표 3 · 코파일럿 추천 알고리즘 v2 (수학적 재설계)

코파일럿의 목적은 「사용자가 다음에 무엇을 해야 할지 알아서 추천하고 제안하는 것」이다. 이 목적은 두 가지 결정으로 나뉜다.
- **무엇을**: 지금 보여 줄 제안 3장(패널 · 아침 브리핑)의 순서.
- **언제**: 말풍선으로 먼저 끼어들지(푸시), 다음 작업 경계 · 아침 묶음으로 미룰지, 패널에만 둘지.

### 5.1 목적을 식으로 쓰기

```text
사용자 u, 시각 t, 맥락 x_t(화면 · 과제 · 시각 · 최근 행동), 후보 집합 A_t
제안 a의 기대 효용:  EU(a | x_t) = P(수락 | a, x_t) · V(a, t)
푸시 결정의 순이익:  P · ΔV(a)  −  (1 − P) · C_int(x_t)  −  λ_t
목표:  최대화  Σ_t [ Σ_k θ_k · EU(a_tk) ]  +  Σ_push [ 순이익 ]
조건:  하루 푸시 수 ≤ B(예산),  ≤ 45(기존 상한),  권한(RBAC) · 정책(action_policy forbid) · 본인 담당 규칙
```

- `V(a, t)`는 「지금 하면 얻는 가치」, 즉 미루면 생기는 손해(지연 비용)다. 단위는 「내부 업무 1시간 지연 = 1」이다.
- `θ_k`는 k번째 자리를 사용자가 실제로 볼 확률(위치 편향)이다.
- `C_int`는 거절된 끼어들기의 비용, `λ_t`는 하루 예산을 지키기 위한 라그랑주 승수다.
- 수락된 끼어들기는 비용으로 보지 않는다. Horvitz(1999)의 혼합 주도 원칙과 같은 구조다.

### 5.2 v1 진단 (현재 4.2~4.5 공식)

```text
score = 100 · (w_F·F + w_P·P + w_R·R) · M · D,   (w_F, w_P, w_R) = (4, 3, 2) / 9
F = 0.45·a_view + 0.30·d_curve + 0.25·e_recent
    a_view: 같은 과제+탭 1.0 / 같은 과제 0.75 / 화면 친화 0.85 / 그 외 0.10
    d_curve = 0.05 (체류 < 3초) 또는 1 − exp(−체류초/25),  e_recent = max exp(−경과초/900)
P = 0.45·p_markov + 0.30·(0.85·BayesUCB(Beta(1+실행, 1+무시), κ=0.5) + 0.15·min(1, weight/2)) + 0.25·rhythm
R = max(u_deadline, u_gate, u_bn)    u_deadline: 지남 1.0 / ≤1일 0.88 / ≤3일 0.65 / ≤7일 0.35 / 없음 0.15
M = 지시 일치 1.25 · 1.35,  D = 노출 피로(3회 0.55, 이후 ×0.85, 하한 0.35)
뒤처리: 같은 action_kind 두 번째부터 ×0.75 (MMR-lite)
```

계산 예(평일 14:00, 과제 P1 스펙 탭 60초 체류, 반응 기록 없음, 지시 없음, 팀원). 공식은 `core/proactive_engine.py`의 함수를 그대로 썼다.

| 후보 | 입력 | F | P | R | 점수 |
|---|---|---|---|---|---|
| A. P1의 비긴급 스펙 검토 | a_view 1.0, 방금 방문, p_markov 0.5, rhythm 0.90 | 0.9728 | 0.6368 | 0.15 | **67.80** |
| B. 다른 과제 P2의 마감 지난 고객 보고 | a_view 0.10, 방문 없음, p_markov 0, rhythm 0.50 | 0.3178 | 0.3118 | 1.00 | **46.74** |

문제
1. **점수에 뜻이 없다.** F(관심) · P(수락 성향) · R(긴급도)은 단위가 다른 양이다. 가중합은 확률도 가치도 아니다. 4 : 3 : 2는 정한 값이라 데이터로 고치거나 검증할 길이 없다.
2. **긴급도 상한이 낮다.** R은 최대 22.22점, F는 44.44점까지 기여한다. 위 예처럼 마감이 지난 고객 보고가 화면 위 비긴급 항목보다 21점 낮다. 4.3.0 약속 구간 병합은 등록된 약속을 모든 점수 후보 앞에 놓는 사전식 규칙(반대 극단)이고, 기본값 `shadow`라 화면에 반영되지 않는다(`merge_commitments`는 `mode == "on"`에서만).
3. **공통항.** `d_curve`(지금 화면 체류)는 모든 후보에 같은 값(60초에 12.12점)으로 더해진다. 순위를 바꾸지 못하고, 「지금 끼어들어도 되나」라는 시점 신호를 「무엇을」에 섞는다.
4. **수락 추정이 확률이 아니고 빌려 오지 못한다.** 행동 종류별 Beta 하나뿐이라 과제 · 시간 · 직군 맥락을 모른다. 기록이 없는 종류는 모두 0.644다. 팀 전체에서 배우지 못한다(16종 × 팀원 수만큼 표본이 흩어진다).
5. **위치 편향을 보정하지 않는다.** 1번 자리의 반응이 과대 집계된다. 무응답은 기록되지 않아(노출이 메모리에만 있음, B5) 「봤는데 안 함」과 「못 봄」을 구별하지 못한다. 많이 보인 것이 더 많이 보이는 쏠림이 생긴다(Joachims 외 2017, Wang 외 2018).
6. **1차 마르코프 전이.** `화면:탭 → 행동 종류` 하나뿐이라 희소하고, 실행 피드백에서만 기록된다. 업무 단계 · 시간대 흐름을 쓰지 못한다.
7. **피로 규칙이 노출 횟수뿐이다.** 시간이 지나도 회복되지 않고(재시작하면 초기화), 종류별 피로가 없으며, 하루 45회 상한이 가치와 무관하다.
8. **평가할 수 없다.** 순위가 결정론이라 성향(propensity)이 없다. 다른 정책을 오프라인으로 비교(OPE)할 수 없고, 사용자 간 A/B는 팀 규모로는 검정력이 부족하다(5.5).

### 5.3 v2 설계: 기대 효용 다음 행동(NBA-EU)

#### (a) 후보

기존 생성기 16종 + 4.3 약속 결정 + 4.4 업무 관계(막힌 일) + 과정 마이닝 사전(아래 i) + L3 LLM 후보(아래 j). 권한 · 정책 · 본인 담당 검사는 지금처럼 후보 단계에서 먼저 거른다(하드 제약).

#### (b) 가치 V: 지연 비용 ÷ 작업 시간

작업 시간은 로그정규 분포로 본다(활동 시간 모형으로 널리 쓰인다, Trietsch 외 2012). 지연 손해는 마감을 넘긴 시간에 비례한다고 본다.

```text
작업 시간          D_a ~ LogNormal(μ_a, σ_a²),  μ_a = ln m_a  (m_a = 작업 시간 중앙값, σ_a 기본 0.5)
남은 작업 시간      K_a(δ) = H(t + δ, d_a) − Q_a
                   H = 근무 달력 기준 작업 시간(KST, 주말 · 공휴일 · 점심 제외)
                   Q_a = 마감이 a보다 이른 내 열린 일들의 기대 작업 시간 합 (EDD 순서 대기열)
기대 지연 시간      T(K) = E[(D − K)⁺]
                   K > 0:  e^{μ+σ²/2} · Φ((μ + σ² − ln K)/σ)  −  K · Φ((μ − ln K)/σ)
                   K ≤ 0:  e^{μ+σ²/2} − K
미룸 손해          ΔV_a(δ) = c̃_a · [ T(K_a(δ)) − T(K_a(0)) ]
순위 가치          V_a = ( ΔV_a(δ_ref) + β · c̃_a ) / m_a          (δ_ref = 1 h, β = 0.05)
가중치 전파        c̃_a = c_a + Σ_{b가 a에 막힘} γ^{거리(a,b)} · c_b    (γ = 0.5, 깊이 ≤ 3, 4.4 업무 관계 그래프)
마감 넘길 확률      P_miss = 1 − Φ((ln K − μ)/σ)  (K > 0),  1 (K ≤ 0)   ← 화면 표시용
```

- `V_a`는 「지연 비용 ÷ 작업 시간」(Reinertsen의 CD3, Smith 1956 WSPT 규칙과 같은 꼴)이다. 마감이 없는 일은 `β·c̃_a/m_a`만 남아 수락 확률(화면 관심 포함)이 순서를 정한다.
- 닫힌 식은 몬테카를로 200만 표본과 소수 넷째 자리까지 맞았다(예: K = −1, m = 1.5 h, σ = 0.5 → 닫힌 식 2.69972, 표본 2.69921).
- 기본 가중치 `c`: 대외 약속 3, 승인 · 협조 요청 2, 내부 마감 1, 마감 없음 1. 값은 팀장 결정이다(7장).
- ATC 지수(Vepsalainen & Morton 1987)는 같은 생각의 근사다. 작업 시간 기록이 없을 때의 점검용 기준선으로 테스트에 둔다.

같은 상황의 v2 계산 예(가정 값으로 계산, 수락 확률은 예시)

| 후보 | c | m | 남은 작업 시간 K₀ | ΔV(1 h 미룸) | V | P(수락) | EU | P_miss |
|---|---|---|---|---|---|---|---|---|
| A. 화면 위 비긴급 검토 | 1 | 1.0 h | 마감 없음 | 0 | 0.050 | 0.55 | 0.0275 | — |
| B. 마감 1시간 지난 고객 보고 | 3 | 1.5 h | −1 h | 3.000 | 2.100 | 0.35 | **0.7350** | 1.000 |
| C. 2일 뒤 마감 승인(앞선 일 10 h) | 2 | 0.5 h | 6 h | 0.000 | 0.200 | 0.50 | 0.1000 | 0.000 |
| D. 3시간 뒤 내부 보고 | 1 | 1.5 h | 3 h | 0.163 | 0.142 | 0.40 | 0.0568 | 0.083 |

v2 순서는 B > C > D > A다. v1에서는 A(67.80)가 B(46.74)보다 앞섰다.

#### (c) 수락 확률 P: 계층 베이지안 로지스틱

```text
logit P(수락 | a, x, u) = (β_0 + δ_u)ᵀ φ(a, x)
β_0 ~ N(m_0, S_0)            팀 공통
δ_u ~ N(0, τ² I)  (τ² = 0.5)  개인 편차. 절편 + 행동 종류 계수에만 둔다
```

- 특징 φ: 행동 종류(16종 원-핫), 과제 관계(지금 과제+탭 · 지금 과제 · 내 과제 · 다른 과제), 최근 방문 `exp(−경과초/900)`, 마감 구간, 승인 종류, 시각(sin · cos), 요일 · 주말, 과정 마이닝 다음 행동 확률의 로그(i), 4.5 개인 유용성, 지시 일치(우선순위), 피로 `L_a` · 부하 `G`(e), L3 관련도(j, 없음 표시 포함).
- 학습: 매일 03:00 KST 일괄. 라플라스 근사(뉴턴-랩슨, L2 사전)로 평균 `β̂`와 헤시안 `H`를 구한다. 개인 편차는 팀 평균으로 당겨진다(혼합 효과 톰슨 표집 IntelligentPooling, arXiv 2008.01571).
- 콜드 스타트: 첫 2주 기록으로 v1 순서를 재현하도록 `m_0`를 짝 비교 로지스틱으로 증류한다. 처음에는 v1과 비슷하게 움직이고 기록이 쌓이면 벗어난다.
- 학습 표지: `executed` = 1. `dismissed` · `not_needed` · 본 뒤 무응답 = 0. `later` · `morning` = 미룸(학습 제외, 미룸 선택지 효용에 반영). `already_done` · `not_mine` · `failed` · `cancelled` = 후보 생성 오류(학습 제외, 생성기 품질 지표로).

#### (d) 위치 편향: 위치 기반 모형(PBM)

```text
P(실행 | 자리 k) = θ_k · P(수락 | a, x),   θ_1 = 1
```

- `θ_2`, `θ_3`는 회귀 EM(Wang 외 WSDM 2018, 개인 검색에서 검증)으로 추정한다.
- 식별을 위해 요청의 20%에서 2번 · 3번 자리를 바꿔 보여 주고 기록한다.
- 화면에서 카드가 1초 이상 보이면 `seen`을 기록한다(IntersectionObserver). 3.5.0 의견 읽음 표시와 같은 기준이다. `seen`이 있으면 「보고도 안 함」이 확실해져 EM 불확실성이 줄어든다.

#### (e) 피로와 개입 비용

```text
항목 피로  L_a(t) = Σ_{a를 보인 시각 t_i} exp(−(t − t_i)/24h)
전체 부하  G(t)   = Σ_{모든 푸시 t_j}     exp(−(t − t_j)/3h)
→ φ에 넣는다(사전 계수 −0.6, −0.3). 개인별로 학습된다.
개입 비용  C_int(x) = c_0 · (1 + α·G(t)) · b(x)      c_0 = 0.25, α = 0.5
           b(x) = 1 (작업 경계: 작업 완료 · 화면 이동 · 2분 이상 입력 없음),  3 (최근 60초 안에 입력 중)
```

- 시간이 지나면 피로가 풀린다. 회복형 슬롯 머신 문제(rotting bandits arXiv 1702.07274, recovering bandits arXiv 1910.14354)와 같은 구조다. Duolingo 연구진은 반복 알림 최적화에 잠자는 · 회복형 슬롯 머신 모형을 제안했다(Yancey & Settles, KDD 2020).
- 노출 기록을 DB에 남겨(PR-9) 재시작해도 피로가 이어진다(B5 해결).
- 작업 경계에서 끼어들면 재개 지연과 불쾌감이 줄었다(Iqbal & Bailey, CHI 2006 등). 그래서 `b(x)`를 둔다. 입력 내용은 기록하지 않고, 입력 중 여부만 본다.

#### (f) 3장 구성: 위치 가중 MMR

```text
a_k = argmax_{a ∉ S}  θ_k · EU(a) · (1 − μ · max_{b ∈ S} sim(a, b)),   μ = 0.5
sim: 같은 대상 1.0 / 같은 과제 + 같은 종류 0.7 / 같은 종류 0.4 / 같은 과제 0.3 / 그 외 0
```

- MMR(Carbonell & Goldstein 1998)의 탐욕 선택이다. 다양성 항이 단조 부분 모듈 함수일 때 탐욕 선택은 최적의 (1 − 1/e)를 보장한다(Nemhauser 외 1978). 곱셈 꼴은 그 근사다.
- 보호 규칙: 「내 담당 · 마감 지난 대외 약속」이 있으면 3장 가운데 1장을 반드시 차지한다. 남은 시간이 24시간 이하로 남았거나 지났으면 1번 자리다. 4.3.0의 의도는 지키되 다른 모든 후보를 밀어내지는 않는다.

#### (g) 푸시(말풍선) 결정

혼합 주도 임계값(Horvitz 1999)에서 「수락하면 ΔV를 얻고, 거절되면 C_int를 잃는다」로 두면 다음이 나온다.

```text
조건 1  P(수락) > p* = C_int / (ΔV + C_int)
조건 2  P · ΔV − (1 − P) · C_int − λ_t > 0
조건 3  작업 경계일 때만. 예외: 대외 약속이 2시간 안에 마감이거나 이미 지남
선택지  {지금 푸시, 다음 경계로 미룸, 아침 묶음(4.5 개인 시점), 패널에만}
        각 선택지의 순이익을 계산해 가장 큰 것을 고른다. 미룸의 ΔV는 δ를 그 시점까지로 둔다.
예산    λ_{t+1} = max(0, λ_t + η · (n_t − B · F(t)))
        n_t = 오늘 푸시 수, F(t) = 오늘 근무 시간 중 지난 비율, B = 6/일(제안), η = 최근 2주 푸시 순이익 중앙값의 0.1배
        하루 45회 상한은 하드 상한으로 남긴다
```

위 예의 문턱값(`c_0 = 0.25`, `α = 0.5`)

| 후보 | ΔV | p*(부하 G = 0) | p*(G = 2) | 판단(P 예시 값 기준) |
|---|---|---|---|---|
| A | 0 | 1.000 | 1.000 | 푸시하지 않음(패널만) |
| B | 3.000 | 0.077 | 0.143 | P 0.35 > p* → 경계에서 푸시 |
| C | 0.000 | 1.000 | 1.000 | 패널만 |
| D | 0.163 | 0.605 | 0.754 | P 0.40 < p* → 패널만 |

마감이 없는 일은 ΔV가 0이라 끼어들지 않는다. 「무엇을」과 「언제」가 같은 식에서 일관되게 나온다.

#### (h) 탐색과 성향 기록: 톰슨 표집

- 요청마다 사후 분포에서 `β̃ ~ N(β̂, H⁻¹)`를 하나 뽑아 EU를 계산하고 3장을 고른다(Chapelle & Li 2011).
- 성향 `π_0(a, k | x)`(a가 k번째 자리에 놓일 확률)은 같은 요청에서 사후 표본 M = 1,000개로 몬테카를로 추정해 노출과 함께 남긴다. 표준 오차는 p = 0.1에서 M = 200이면 0.0212, M = 1,000이면 0.0095다. 계산량은 후보 20개 × 특징 40개 수준이라 작다. 요청 id로 난수 씨앗을 정해 재현한다.
- 자리 바꿈 20%(d)와 선택 탐색 ε(3번째 자리를 자격 있는 후보 중 무작위로, 기본 0.05)를 기록한다. ε은 관련도 손해가 있어 사용자 결정이다(7장).
- 오프라인 평가 안정을 위해 성향은 0.01 아래로 내리지 않는다(자르기).

#### (i) 과정 마이닝 사전: 다음 행동 예측

- 1차 마르코프 대신 사용자 행동 순서(행동 종류 · 화면 · 과제 단계)에 PPM(Cleary & Witten 1984) 방식의 가변 길이 문맥 모형을 둔다. 희소한 긴 문맥은 Kneser–Ney 평활로 짧은 문맥에 기댄다.
- 결과 `log P(다음 = a | 최근 3단계)`는 φ의 특징 하나다. 팀 전체 모형 + 개인 모형을 섞는다. 기존 `user_transition_matrix`는 첫 문맥 길이 1로 그대로 쓴다.

#### (j) LLM(L3)의 자리

- 4.2.0 L3(개인 PC 경량 모델, 600초 캐시)는 두 가지만 한다: ① 정해진 행동 종류 안에서 후보를 제안, ② 상위 후보의 관련도 점수 `[0, 1]`을 특징으로 제공. 말풍선 문구 작성은 그대로 L3가 한다.
- LLM 점수는 학습된 계수로만 반영된다. 권한 · 정책 · 예산 · 보호 규칙을 넘을 수 없다. PC가 없으면 「없음」 표시 특징으로 처리한다.
- 근거: 능동형 에이전트 연구는 사용자의 수락 · 거절 판단을 기준으로 제안을 평가한다(Proactive Agent, arXiv 2410.12361). 관련 평가 묶음으로 ProAgentBench(arXiv 2602.04482), ProactBench(arXiv 2605.09228)가 있다. 정답의 원천은 사용자의 실제 반응이므로, LLM 판단을 곧바로 순위로 쓰지 않고 반응으로 보정한다.

### 5.4 학습 절차 (매일 03:00 KST, 서버 내부 예약 작업)

1. 지난 90일 노출 · 결과를 모은다. 노출 뒤 30분 안에 결과가 없고 `seen`이면 무응답(0), `seen`이 없으면 미관측으로 둔다.
2. PBM EM으로 `θ_k`를 갱신한다(자리 바꿈 표본 사용).
3. 수락 모형을 라플라스 근사로 다시 맞춘다(팀 → 개인 순).
4. 작업 시간 모형: 행동 종류 × 과제 단계별 로그 시간의 정규 사후(σ 고정)로 `m_a`를 갱신한다. 기록이 5건 미만이면 종류 기본값.
5. 과정 마이닝 모형 갱신.
6. 검증: 최근 7일을 떼어 두고 로그 손실 · 보정 오차(ECE)를 이전 매개변수와 비교한다. 나빠지면 이전 판을 유지하고 관리자 화면에 표시한다.
7. 매개변수는 `copilot_model_params`에 판 번호와 함께 저장한다. 되돌리기는 판 번호 지정.

### 5.5 평가

지표
- 주 지표: 실행 가치 = Σ(실행된 제안의 V), 실행률(노출 대비 24시간 안 실행), 「마감 지난 대외 약속」의 표시까지 걸린 근무 시간.
- 보조: 1번 자리 실행률, 무시율, `not_mine` 비율, 하루 푸시 수, 푸시 수락률, 말풍선 5초 안 닫힘 비율.
- 보호(어기면 v2 중단): G1 마감 지난 내 대외 약속이 1근무시간 안에 3장 안에 뜬다 100% · G2 하루 평균 푸시 ≤ B, 하루 45 이하 · G3 무시율 상대 증가 ≤ 10% · G4 순위 계산 p95 < 50 ms(LLM 호출 없음) · G5 권한 밖 과제 · 금지 행동 0건.

오프라인 정책 평가(OPE, 기록만으로 v1 · v2 비교)

```text
가중치        w_ik = π_e(a_ik, k | x_i) / π_0(a_ik, k | x_i)          (자리별, PBM 가정)
SNIPS         V̂ = Σ_i Σ_k w_ik · r_ik  /  Σ_i Σ_k w_ik                (Swaminathan & Joachims 2015)
β*-IPS        V̂ = (1/N) Σ_i Σ_k w_ik · (r_ik − β̂) + β̂,   β̂ = Ĉov(w, w·r) / V̂ar(w)   (N = 노출 자리 수, arXiv 2602.14914)
DR            V̂ = (1/n) Σ_i [ Σ_{a,k} π_e(a,k|x_i) · q̂(x_i,a,k)  +  Σ_k w_ik · (r_ik − q̂(x_i,a_ik,k)) ]   (Dudík 외 2011)
유효 표본     ESS = (Σ w)² / Σ w²      ESS ≥ 500일 때만 판단
신뢰 구간     사용자-날짜 묶음 단위 붓스트랩 1,000회, 95%
```

- v1은 결정론이라 그대로는 OPE가 불가능하다(지원 집합이 없음). 그래서 PR-9에서 v1에도 자리 바꿈 20%와 선택 탐색 ε을 먼저 넣어 기록한다.
- SNIPS와 β*-IPS를 함께 보고한다. 최적 가산 기준선을 쓰는 β*-IPS는 평균 제곱 오차에서 SNIPS를 점근적으로 지배한다는 증명이 있다(SIGIR 2026, arXiv 2602.14914). 표본이 적으면 β̂ 추정 비용이 있다. 항목 3개짜리 합성 기록 시험(2만 회 반복)에서 평균 제곱 오차(×10⁻⁴)는 n = 200일 때 IPS 55.0 · SNIPS 35.3 · β*-IPS 36.4, n = 1,000일 때 11.1 · 7.14 · 7.09였다. 판단은 DR로 하고 두 값은 점검용으로 본다.
- 더 정교한 변형(순위의 연쇄 가정을 쓰는 Cascade DR arXiv 2202.01562, 여러 추정치를 묶는 meta-OPE arXiv 2508.07914)은 표본이 충분해진 뒤 비교 후보로 둔다.

온라인 비교: 같은 사용자 안의 팀 드래프트 끼워 넣기(Radlinski 외 2008)
- 요청마다 v1 · v2가 번갈아 한 장씩 고르고(첫 선택은 동전), 실행된 카드의 팀에 점수를 준다. 세션별 승패를 부호 검정한다.
- 같은 사용자 안에서 비교하므로 사람 간 차이가 상쇄된다. 대규모 검증에서 A/B보다 훨씬 적은 표본으로 차이를 잡았다(Chapelle 외 2012).

왜 사용자 간 A/B가 아닌가(계산)
- 수락률 0.30 → 0.35를 양측 α 0.05, 검정력 0.8로 구별하려면 군당 약 1,377건(이항 정규 근사, 아크사인 공식 1,376건)이 필요하다. 하루 노출 200건(두 군 합) 가정이면 13.8일이다.
- 그런데 같은 사람의 반응끼리는 독립이 아니다. 팀원 10명을 5 : 5로 나누면 사람당 275건이 되어, 사람 내 상관(ICC)이 0.01이면 설계 효과 3.74(약 52일), 0.05면 14.72(약 203일)가 된다.
- 팀 규모에서는 OPE + 사용자 내 끼워 넣기가 현실적인 평가 수단이다.

도입 순서
1. PR-9 배포 → 2주 기록(v1 + 자리 바꿈 · ε).
2. PR-10 `shadow` 2주: v2가 순위 · 푸시를 계산만 하고 기록한다. OPE로 v2 가치를 추정한다.
3. 끼워 넣기 2주(패널 순위만). 푸시는 v1 유지, v2 푸시 결정은 shadow.
4. 끼워 넣기 승률이 0.5보다 유의하게 높고(p < 0.05) G1~G5를 지키면 `v2`로 전환. 푸시도 같은 절차로 따로 전환.

### 5.6 데이터와 스키마 (`blackboard.db`, 추가만)

```sql
CREATE TABLE IF NOT EXISTS copilot_impressions (
  impression_id TEXT PRIMARY KEY,
  user_email TEXT NOT NULL,
  request_id TEXT NOT NULL,            -- 한 번 보인 3장의 묶음
  ts TEXT NOT NULL,
  surface TEXT NOT NULL,               -- panel | bubble | morning
  position INTEGER NOT NULL,           -- 1~3, 말풍선 0
  candidate_key TEXT NOT NULL,         -- 후보 키(원문 없음)
  cand_type TEXT NOT NULL,
  project_id TEXT NOT NULL DEFAULT '',
  ranker TEXT NOT NULL,                -- v1 | v2 | il:v1 | il:v2
  ranker_version TEXT NOT NULL,
  propensity REAL NOT NULL,            -- π_0(a, k | x)
  swapped INTEGER NOT NULL DEFAULT 0,
  explored INTEGER NOT NULL DEFAULT 0,
  features_json TEXT NOT NULL,         -- φ 숫자만
  p_accept REAL, value REAL, eu REAL, c_int REAL,
  context_json TEXT NOT NULL DEFAULT '{}'  -- 화면 · 탭 · 시각 등 메타데이터
);
CREATE INDEX IF NOT EXISTS idx_copilot_imp_user_ts ON copilot_impressions(user_email, ts);

CREATE TABLE IF NOT EXISTS copilot_outcomes (
  impression_id TEXT NOT NULL,
  ts TEXT NOT NULL,
  outcome TEXT NOT NULL,   -- seen | executed | dismissed | not_needed | opened | later | morning | already_done | not_mine | failed | cancelled | expired
  latency_s REAL,
  PRIMARY KEY (impression_id, outcome)
);

CREATE TABLE IF NOT EXISTS copilot_model_params (
  model_id TEXT NOT NULL,     -- p_accept | pbm_theta | effort | ppm | pacing
  scope TEXT NOT NULL,        -- team | user
  owner TEXT NOT NULL DEFAULT '',   -- scope=user일 때 이메일
  version INTEGER NOT NULL,
  params_json TEXT NOT NULL,
  metrics_json TEXT NOT NULL DEFAULT '{}',
  trained_at TEXT NOT NULL,
  PRIMARY KEY (model_id, scope, owner, version)
);
```

- 원문(제안 문구 · 화면 내용 · 입력 내용)은 남기지 않는다. 숫자 특징 · 키 · 메타데이터만 남긴다(4.2.0 텔레메트리 원칙).
- 보관 기간 기본 180일(사용자 결정). 사용자 삭제 시 기존 `forget_user`와 같은 방식으로 세 표의 본인 행을 지운다.
- 개인 매개변수는 본인과 관리자 집계 화면에서만 쓴다. 다른 팀원에게 노출하지 않는다.

### 5.7 PR-9 · Platform 4.x(병합 순서대로) — 기록 기반 · 탐색 · 품질 화면

**목표**: v2를 학습 · 평가할 수 있는 기록을 먼저 쌓는다. v1 동작은 거의 그대로다.

**범위**: `core/proactive_store.py`(표 3개, 노출 영구 기록), `core/proactive_engine.py`(요청 id · 노출 기록 · 자리 바꿈 · ε · v1 성향), `core/api_server.py`(`GET /api/copilot/proactive` 응답에 `impression_id`, `POST /api/me/next-actions/feedback`에 `impression_id`, 새 `POST /api/copilot/seen`), 대시보드 `GlobalCopilot` · `lib/copilotTelemetry.ts`(1초 보임 → `seen`), 관리자 화면 「코파일럿 품질」(종류 · 자리별 실행률, 무시율, 하루 푸시, G1 감시), `docs/CHANGELOG_PLATFORM.md`.

**설계 요점**
- v1 성향: 결정론 순위에 자리 바꿈만 있으므로 `π_0 = 0.8`(그 자리 유지) 또는 `0.2`(바꿈), ε 탐색 자리는 `ε / 자격 후보 수`.
- 피로: `impressions()`가 DB의 24시간 감쇠 합을 읽는다. 메모리 계수기는 캐시로만 남긴다.
- 무응답: 30분 뒤 결과가 없으면 `expired`를 남긴다(일괄 작업).
- 플래그: `RDAX_COPILOT_LOGGING=on`(기본 on), `RDAX_COPILOT_SWAP=0.2`, `RDAX_COPILOT_EXPLORE=0.0`(사용자 결정 전까지 0).

**수용 기준**: 노출 · 결과가 재시작 뒤에도 남는다. 같은 요청 id의 3장이 자리 · 성향과 함께 기록된다. `RDAX_COPILOT_SWAP=0`이면 기존 순위 테스트가 그대로 통과한다. 원문 문구가 표에 들어가지 않는다(테스트로 확인).

### 5.8 PR-10 · Engine 4.x(병합 순서대로) — v2 순위 · 푸시 정책

**범위**: 새 `core/copilot_math.py`(로그정규 지연, PBM EM, 라플라스 적합, 톰슨 표집, MMR, 문턱값: 모두 순수 함수, numpy만 사용), 새 `core/copilot_policy_v2.py`(후보 → EU → 3장 · 푸시 결정), 새 `core/work_calendar.py`(KST 근무 달력, `config/holidays_kr.yaml` 공휴일 · 대체 공휴일 표, 표가 없으면 주말만 제외하고 경고), 새 `core/effort_model.py`, `core/proactive_engine.py`(정책 선택), 서버 내부 예약 작업(03:00 학습), ADR 040 「코파일럿 v2: 기대 효용 순위와 예산 푸시」.

**플래그**: `RDAX_COPILOT_RANKER=v1|shadow|il|v2`(기본 `shadow`), `RDAX_COPILOT_PUSH=v1|shadow|v2`(기본 `shadow`).

**매개변수 기본값**(모두 환경 변수 · 관리자 설정으로 바꿀 수 있게)

| 이름 | 기본 | 뜻 | 근거 |
|---|---|---|---|
| σ | 0.5 | 작업 시간 로그 표준편차 | 추정, 기록으로 갱신 |
| β | 0.05 | 마감 없는 일의 기본 가치 비율 | 추정 |
| δ_ref | 1 h | 순위용 미룸 기준 | 평균 대안 작업 길이 가정 |
| c | 대외 약속 3, 승인 · 협조 2, 내부 1 | 지연 비용 단가 | 팀장 결정 |
| γ, 깊이 | 0.5, 3 | 막힌 일 가치 전파 | 추정 |
| τ_L, τ_G | 24 h, 3 h | 피로 감쇠 | 추정, 계수는 학습 |
| 피로 사전 계수 | −0.6, −0.3 | L_a, G | 추정 |
| c_0, α, 입력 중 배수 | 0.25, 0.5, 3 | 개입 비용 | 추정(작업 경계 연구) |
| B | 6 / 일 | 푸시 예산 | 사용자 결정 |
| 하드 상한 | 45 / 일 | 기존 값 유지 | 기존 |
| μ | 0.5 | 다양성 감점 | 추정 |
| 자리 바꿈 | 0.2 | 위치 편향 식별 | 추정 |
| ε | 0.05(제안) | 3번째 자리 탐색 | 사용자 결정 |
| M | 1,000 | 성향 추정 표본 | p = 0.1에서 표준 오차 0.0095 |
| 성향 하한 | 0.01 | OPE 안정 | 관례 |
| τ² | 0.5 | 개인 편차 사전 분산 | 추정 |
| ESS 하한 | 500 | OPE 판단 최소 | 관례 |

**수용 기준**
1. 5.3 계산 예(A · B · C · D)가 단위 시험으로 재현된다(B > C > D > A, 문턱값 표 일치).
2. 로그정규 기대 지연 닫힌 식이 몬테카를로와 상대 오차 1% 안에서 맞는다(시험용 고정 씨앗).
3. 보호 규칙 G1: 마감 지난 내 대외 약속이 있으면 어떤 특징 값에서도 3장 안에 든다(속성 기반 시험).
4. 합성 사용자 시뮬레이터(알려진 수락 모형 · 위치 편향)에서 PBM EM이 `θ_2`, `θ_3`를 ±0.05 안으로 되찾고, SNIPS · β*-IPS · DR 추정이 실제 정책 가치의 붓스트랩 구간 안에 든다.
5. 예산 승수: 시뮬레이션 하루 동안 푸시 수가 B ± 1 안에 든다.
6. `RDAX_COPILOT_RANKER=v1`이면 기존 코파일럿 테스트가 그대로 통과한다.
7. 순위 계산 p95 < 50 ms(후보 30개, 특징 40개).

**미검증 · 위험**: 실제 팀 반응량(하루 노출 수는 배포 뒤 확인), 작업 시간 기록의 정확도(실행 버튼 → 완료 이벤트 사이를 작업 시간으로 보는 가정), 공휴일 표 관리. 팀원이 적어 개인 모형은 오래 팀 평균에 가깝다(의도된 동작). 학습이 실패하면 이전 판 매개변수로 돌고, 매개변수가 없으면 v1로 돈다.

**되돌리기**: `RDAX_COPILOT_RANKER=v1`, `RDAX_COPILOT_PUSH=v1`. 표는 남아도 무해하다.

---

## 6. 실행 순서 (로드맵)

| 순서 | 묶음 | 판본(제안) | 먼저 끝나야 하는 것 | 규모(추정) | 핵심 산출 |
|---|---|---|---|---|---|
| 0 | 운영 정상화 | 변경 없음 | — | 작음 | /health = main, PR #61 결정, 기준선 기록 1주 |
| 1 | PR-1 공급자 드라이버 · Gemini · 자동 설치 · 3카드 | Connect 0.11.0 + Platform 4.6.0, ADR 032 | 0 | 큼 | `agy` 실행 · 로그인 · 사용량, 설치 자동화 |
| 2 | PR-2 계열 정규화 · 친화 라우팅 · 교차 리뷰 | Engine 4.3.0, ADR 033 | 1(Codex · Claude만으로 먼저 시작 가능) | 작음 | B1 · B2 · B8 해결 |
| 3 | PR-3 다듬기 루프(DRL) · 검증기 등록부 | Engine 4.4.0, ADR 034 | 2 | 중간 | 근거 있는 지적 · 판정 · 기록 |
| 4 | PR-4 회로(ECAD) | Engine 4.5.0 + Platform 4.7.0, ADR 035 | 3 | 큼 | topology v3, `.net` · `.cir` · `.kicad_sch` · BOM, V1~V6 |
| 5 | PR-5 원문 앵커 · PDF 뷰어 | Engine 4.6.0 + Platform 4.8.0, ADR 036 | 3 | 중간 | 앵커 · 수치 대조 · 강조 뷰어 |
| 6 | PR-6 기구(MCAD) · 3D 뷰어 | Engine 4.7.0 + Platform 4.9.0, ADR 037 | 3(4가 있으면 PCB 정합) | 큼 | STEP · STL · GLB, M1~M7 |
| 7 | PR-7 업무 툴 왕복 | Connect 0.12.0 + Platform 4.10.0, ADR 038 | 4 · 6 | 중간 | PC에서 열기 · 수정본 차이 반영 |
| 8 | PR-8 PRL · 실무 벤치마크 · 프롬프트 개선 | Engine 4.8.0, ADR 039 | 3~6 | 중간 | PRL 배지, 과제 6종, GEPA 스크립트 |
| 병렬 | PR-9 코파일럿 기록 · 탐색 · 품질 화면 | Platform 4.x | 0 | 작음~중간 | 노출 · 결과 · 성향 기록 |
| 병렬 | PR-10 코파일럿 v2 순위 · 푸시 | Engine 4.x, ADR 040 | 9 + 기록 2주 | 큼 | NBA-EU, OPE, 끼워 넣기 |

병렬 작업 경계(같은 파일 동시 수정을 피한다)
- **A 연결**: PR-1 → PR-7의 Connect 부분. 파일: `connect/windows/Connect.cs`, `core/connect_*.py`, `core/ai_prefs.py`, 내 AI 연결 화면.
- **B 엔진**: PR-2 → PR-3 → PR-4 → PR-6 → PR-8. 파일: `core/engine.py`, `core/reviewer.py`, `agents/*`, `core/ecad/`, CAD 작업자.
- **C 근거**: PR-5(PR-3 뒤). 파일: `core/pdf_anchors.py`, `core/claims.py`, `core/fts_index.py`, `mcp_servers/rag_server.py`.
- **D 코파일럿**: PR-9 → PR-10. 파일: `core/proactive_*.py`, 새 `core/copilot_*`, `GlobalCopilot`.
- 함께 쓰는 파일은 통합 담당이 순서를 정한다: `core/schemas.py`, `core/api_server.py`, `core/versions.toml`, `docs/CHANGELOG_*.md`, `docs/DEVELOPMENT_STATUS.md`, `dashboard/src/api/client.ts`, 생성 번들 `dashboard/dist/`(병합 직전에 다시 빌드).

## 7. 사용자(팀장) 결정이 필요한 것

권장안을 먼저 적었다. 결정 전에는 권장안의 기본값으로 구현하되 플래그는 꺼 둔다.

1. **운영 배포 복구 방식**: 서버 PC 예약 작업 점검 후 수동 갱신(권장). PR #61(자동 배포 종료 · 수동 릴리스) 채택 여부도 함께 정한다.
2. **Gemini 연결 경로**: Antigravity CLI 개인 구독을 팀원별 동의 후 켬(권장, 기본 꺼짐) / 팀 Gemini API 키만 사용 / Vertex · Gemini Enterprise(회사 계약).
3. **Google 계정 종류**: 팀원 개인 계정(AI Pro · Ultra)인지 회사 Workspace인지. 약관과 관리 방식이 다르다.
4. **약관 원문 확인 담당**: 관리자가 Antigravity FAQ(2026-12-01 개정) 원문을 직접 읽고 `docs/CONNECT_PROVIDERS.md`에 기록한 뒤 Gemini 경로를 켠다(필수).
5. **CLI 자동 설치 정책**: 관리자 허용 공급자 + PC에서 본인 승인 필수(권장). 승인 없는 무인 설치는 하지 않는다.
6. **교차 리뷰 경로(`REVIEW_ROUTE`)**: `auto`(개인 구독으로 다른 계열 리뷰, 구독 한도 사용, 권장) / `team_api`(지금처럼 팀 API, 비용 팀 부담).
7. **다듬기 루프 켜는 시점 · 하루 라운드 상한**: `shadow` 2주 뒤 `on`(권장), 팀원당 하루 30라운드.
8. **사내 설계 도구**: 회로는 KiCad인가 Altium · OrCAD인가, 기구는 SolidWorks · Creo · Fusion인가. 왕복 형식이 달라진다. STEP은 대부분의 기구 CAD가 연다. Altium은 KiCad 가져오기 기능이 있다(자료, 판본 확인 필요).
9. **부품 조회 API**: Nexar · Digi-Key · Mouser 중 어느 것을 쓸지와 키 발급 담당. 키 없이 팀 승인 부품표만 쓸 수도 있다.
10. **서버 도구 설치 승인**: KiCad 10(라이브러리 포함 수 GB), CAD 전용 가상환경(CadQuery), ngspice 배포본 주소 · SHA256 고정.
11. **기준값 확정 담당**: 디레이팅 비율, 최소 벽 두께, 간격 · 정렬 허용치, 피부 접촉 온도 상한, 적용 표준 목록. 표준 · 사내 기준 문서의 자료실 반입.
12. **SPICE 모델 반입 책임**: 제조사 모델의 라이선스 확인과 등록 절차.
13. **코파일럿 설정**: 푸시 예산 B(6/일 권장), 탐색 ε(0.05 권장, 0이면 오프라인 평가 범위가 좁아짐), 지연 가중치 c(대외 3 · 승인 2 · 내부 1 권장), 기록 보관 기간(180일 권장).
14. **오프라인 프롬프트 개선 비용 출처**: 팀 API 예산(실행당 상한) 또는 관리자 본인 구독.
15. **Gemini 표시 자산**: 3카드 화면의 Gemini 로고. 기존 GPT · Claude처럼 팀이 가진 로고를 주면 쓰고, 없으면 중립 글자 표시를 쓴다(상표).

## 8. 검증 계획

| 묶음 | 자동(CI · 이 저장소) | 실제 PC · 계정 | 운영 |
|---|---|---|---|
| 0 | Actions 「production health check」 통과 | — | /health build = main |
| PR-1 | 가짜 `agy` ACP · 가짜 설치 스크립트로 순서 · 거부 · 기록, Roslyn `csc /langversion:5` | Windows 10 · 11 각 1대: 설치 → 로그인(루프백 · 코드) → `agy usage --json` → AX 작업 1건 → 거절 · 도구 호출 차단 확인 | 팀원 1명 시범 1주 |
| PR-2 | 계열 함수 · 리뷰어 선택 · 대체 실행 단위 시험 | 구독 2종 이상 팀원 계정으로 리서처 → Gemini, HW → Claude 배정 확인 | 리뷰 계열 분포 |
| PR-3 | 모의 LLM 시나리오 · 종료 사유 6종 · off 회귀 | 실제 구독으로 과제 1건 shadow → on 비교 | `refinement_rounds` 수렴 · 비용 |
| PR-4 | C1 · C2 · V1~V5 모의, 주입 거부, KiCad 있을 때 C3 · V2b | 서버 KiCad 10: 합성 회로 3종 ERC · 넷리스트 왕복, ngspice 실행 | 실제 과제 1건 PRL |
| PR-5 | 합성 PDF 앵커 · 대조 5종 · 권한 403 | 실제 데이터시트 3종 표 인식률 | 근거 불일치 비율 |
| PR-6 | 템플릿 · M1~M7 · AST 거부(CAD 환경 있을 때) | FDM 출력 1개로 공차 · 조립 확인 | 실제 과제 1건 |
| PR-7 | 허용 목록 · 본인 기기 · 차이 계산 | KiCad · PowerPoint로 열기 → 저장 → 올리기 → 차이 승인 | 왕복 횟수 · 충돌 |
| PR-8 | PRL 표 · 벤치마크 6종 모의 · 예산 정지 | 실모델 벤치마크 1회(비용 기록) | 판본별 PRL 추이 |
| PR-9 | 기록 · 원문 없음 · 재시작 유지 | 대시보드에서 `seen` · 결과 기록 | 하루 노출 수 · 실행률 기준선 |
| PR-10 | 계산 예 재현, 닫힌 식 대 표본, 합성 사용자 시뮬레이터로 EM · OPE · 예산 | — | shadow → 끼워 넣기 → 전환(5.5) |

보고 규칙은 기준서를 따른다. 모의 시험, 실제 계정 확인, 배포 확인을 나눠 적는다.

## 9. 위험 목록

| 위험 | 가능성 | 영향 | 대응 |
|---|---|---|---|
| Antigravity 약관 해석 변경 · 계정 제한 | 중간 | 큼 | 기본 꺼짐, 본인 PC · 본인 계정 · 공식 런타임만, 원문 확인 후 켬, 한 번에 팀 API로 바꾸는 스위치 |
| 구독 한도 소모(3계열 다듬기 · 교차 리뷰) | 높음 | 중간 | 사용량 표시, 팀원별 하루 상한, 검증기 오류만 있는 라운드는 LLM 지적 생략 |
| CLI 판 변경으로 출력 · 프로토콜 변화 | 중간 | 중간 | 드라이버별 판 감지와 계약 시험, 실패 시 「판정 불가」 + 이전 드라이버 |
| Connect C# 5 컴파일 실패(트레이 업데이트 실패) | 중간 | 큼 | Roslyn `/langversion:5` 검사를 CI에 고정(1.9.1 사고 재발 방지) |
| KiCad 10 파일 판 · SKiDL 호환 | 중간 | 중간 | 넷리스트를 정본으로, 회로도는 초안 표시, 넷리스트 왕복 대조 |
| SPICE 모델 없음 · 라이선스 | 높음 | 중간 | 판정 불가 + 필요한 모델 목록, 반입 절차 |
| CAD 환경 설치 실패 · 크기 | 중간 | 중간 | 별도 가상환경, 없으면 skipped, 기존 글 경로 유지 |
| LLM 코드 실행 보안 | 낮음(기본 꺼짐) | 큼 | 템플릿 우선, AST 검사, 별도 프로세스 · 시간 제한 |
| 코파일럿 기록의 개인정보 | 낮음 | 중간 | 원문 없음, 보관 기한, 본인 삭제, 다른 팀원 비노출 |
| 팀 규모가 작아 학습 데이터 부족 | 높음 | 중간 | 계층 모형, v1 증류, OPE · 끼워 넣기 |
| 운영 배포 지연(지금처럼 멈춤) | 중간 | 큼 | health check 실패 알림, 수동 릴리스 절차, 매 PR 뒤 /health 확인 |
| 여러 코딩 에이전트의 같은 파일 수정 | 높음 | 중간 | 6장 작업 경계, 통합 담당, 번호는 병합 순서로 다시 매김 |

## 10. 참고 자료

검색으로 확인한 자료는 2026-12 기준이다. 접속이 막힌 곳(antigravity.google, discuss.ai.google.dev)은 검색 요약과 2차 자료로만 확인했다. 논문은 2026-12-20에 arXiv 기록 29편과 Crossref 기록 11편으로 제목 · 첫 저자 · 연도를 대조했다. 모두 본문에 쓴 논문과 일치했고 철회 표시는 없었다. 본문에 옮긴 수치는 각 논문 초록과 맞췄다. 기록 대조를 하지 않은 것: Chapelle & Li 2011, Swaminathan & Joachims 2015, Kaufmann 외 2012, Nemhauser 외 1978, Cleary & Witten 1984, Kneser & Ney 1995, Reinertsen 2009(책).

**공급자 · 도구**
- T3 Code(MIT): https://github.com/pingdotgg/t3code (`packages/shared/src/vendorCliInstall.ts`, Antigravity 텍스트 생성 경로)
- Agent Client Protocol v1 스키마: https://github.com/zed-industries/agent-client-protocol (`schema/v1/meta.json`)
- 공식 설치 스크립트: `https://claude.ai/install.ps1`, `https://chatgpt.com/codex/install.ps1`, `https://antigravity.google/cli/install.ps1`
- KiCad 문서(`kicad-cli`): https://docs.kicad.org/
- SKiDL: https://github.com/devbisme/skidl · KiCanvas: https://github.com/theacodes/kicanvas · ngspice: https://ngspice.sourceforge.io/
- CadQuery: https://github.com/CadQuery/cadquery · build123d: https://github.com/gumyr/build123d
- three.js: https://threejs.org/ · Online3DViewer: https://github.com/kovacsv/Online3DViewer · occt-import-js: https://github.com/kovacsv/occt-import-js
- PDF.js: https://github.com/mozilla/pdf.js · PyMuPDF: https://github.com/pymupdf/PyMuPDF
- 부품 조회: Nexar https://nexar.com/api · Digi-Key https://developer.digikey.com/ · Mouser https://www.mouser.com/api-hub/

**회로 · 기구 생성과 검증**
- PCBSchemaGen: arXiv 2602.00510 · CircuitLM(ICLAD 2026): arXiv 2601.04505 · AnalogAgent: arXiv 2603.23910
- SPICE 피드백 루프: arXiv 2507.10639, arXiv 2512.10159
- Microsoft SchGen: arXiv 2605.30345 (https://github.com/microsoft/SchGen)
- Text2CAD-Bench: arXiv 2605.18430 · CAD-Coder(NeurIPS 2025): arXiv 2505.19713 · CADTests: arXiv 2605.07807

**다중 LLM 협업 · 자기 수정**
- Debate or Vote(NeurIPS 2025 Spotlight): arXiv 2508.17536
- Demystifying Multi-Agent Debate: arXiv 2601.19921
- Self-MoA: arXiv 2502.00674
- 자기 · 같은 계열 선호 편향: arXiv 2508.06709, arXiv 2609.17857
- MAST: arXiv 2503.13657
- GEPA(ICLR 2026 Oral): arXiv 2507.19457
- Huang 외, Large Language Models Cannot Self-Correct Reasoning Yet(ICLR 2024): arXiv 2310.01798
- Gou 외, CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing(ICLR 2024): arXiv 2305.11738

**코파일럿 · 추천 · 평가**
- Horvitz, Principles of Mixed-Initiative User Interfaces(CHI 1999): https://doi.org/10.1145/302979.303030
- Iqbal & Bailey, Leveraging Characteristics of Task Structure to Predict the Cost of Interruption(CHI 2006): https://doi.org/10.1145/1124772.1124882
- 알림 시스템 개관: arXiv 1711.10171
- Proactive Agent: arXiv 2410.12361 · ProAgentBench: arXiv 2602.04482 · ProactBench: arXiv 2605.09228
- IntelligentPooling(혼합 효과 톰슨 표집): arXiv 2008.01571
- Rotting bandits: arXiv 1702.07274 · Recovering bandits: arXiv 1910.14354
- Yancey & Settles, A Sleeping, Recovering Bandit Algorithm for Optimizing Recurring Notifications(KDD 2020, Duolingo): https://doi.org/10.1145/3394486.3403351
- Chapelle & Li, An Empirical Evaluation of Thompson Sampling(NeurIPS 2011)
- Kaufmann 외, Bayes-UCB(AISTATS 2012)
- Joachims 외, Unbiased Learning-to-Rank with Biased Feedback(WSDM 2017): https://doi.org/10.1145/3018661.3018699
- Wang 외, Position Bias Estimation for Unbiased Learning to Rank in Personal Search(WSDM 2018): https://doi.org/10.1145/3159652.3159732
- Swaminathan & Joachims, The Self-Normalized Estimator for Counterfactual Learning(NeurIPS 2015)
- Dudík 외, Doubly Robust Policy Evaluation and Learning(ICML 2011): arXiv 1103.4601
- OPE 변형: Cascade DR(WSDM 2022) arXiv 2202.01562 · β*-IPS(SIGIR 2026) arXiv 2602.14914 · Meta-OPE(RecSys 2025) arXiv 2508.07914
- Radlinski 외, How Does Clickthrough Data Reflect Retrieval Quality?(CIKM 2008, 팀 드래프트 끼워 넣기): https://doi.org/10.1145/1458082.1458092
- Chapelle 외, Large-Scale Validation and Analysis of Interleaved Search Evaluation(ACM TOIS 2012): https://doi.org/10.1145/2094072.2094078
- Carbonell & Goldstein, MMR(SIGIR 1998, SIGIR Forum 2017 재수록 https://doi.org/10.1145/3130348.3130369) · Nemhauser 외, 부분 모듈 함수 탐욕 근사(Mathematical Programming 1978)
- Smith, WSPT 규칙(Naval Research Logistics Quarterly 1956, https://doi.org/10.1002/nav.3800030106) · Vepsalainen & Morton, ATC(Management Science 1987, https://doi.org/10.1287/mnsc.33.8.1035) · Reinertsen, The Principles of Product Development Flow(2009, CD3)
- Trietsch 외, Modeling Activity Times by the Parkinson Distribution with a Lognormal Core: Theory and Validation(European Journal of Operational Research 2012): https://doi.org/10.1016/j.ejor.2011.07.054
- Cleary & Witten, PPM(IEEE Transactions on Communications 1984) · Kneser & Ney, 평활(ICASSP 1995)

---

*이 문서는 계획이다. 제품 코드 · 설정 · 배포는 바꾸지 않았다. 5장의 계산 예는 가정한 값으로 계산한 설명용 수치다. 실제 값은 PR-9 기록으로 다시 잡는다.*
