# RD-AX 모바일 전용 UI/UX 전면 개편 설계서 & 코딩 에이전트 마스터 프롬프트

> **버전 타깃**: `Platform 2.1 (Mobile-First Overhaul)` — `< 768px` 모바일 뷰포트 집중 개편 (기반: `Platform 1.15.0` · `AX Engine 2.6.1` · `RD-AX Design Asset Pack v2.0`)
> **핵심 미션**: 데스크톱 화면을 억지로 줄여놓은 웹페이지가 아니라, **스마트폰에서 3초 만에 프로젝트 현황을 요약 파악하고 집에서도 편하게 타이핑해 AI를 바로 돌릴 수 있는 네이티브 감성의 모바일 R&D 앱**으로 재설계한다.
> **참조 문서**: [데스크톱 UI/UX 개편 설계서](./UI_UX_DESIGN_OVERHAUL_PROMPT.md) · [에이전트 핸드오프 가이드](./AGENT_UI_HANDOFF_GUIDE.md) · [에셋 카탈로그](../dashboard/public/brand/ASSET_CATALOG.md)

---

## 1. 현재 모바일(`Platform 1.15.0`) 실측 코드 결함 진단

실제 `dashboard/src/` 코드를 정밀 점검한 결과, 모바일에서 **글이 잘리고 빽빽하며 AI를 돌리기 불편한 8가지 구조적 원인**을 확인했다.

| # | 위치 (파일 · 라인) | 현재 코드의 실측 문제 | 사용자 체감 불편 | 이번 개편 해법 |
|---|---|---|---|---|
| **M1** | `MobileAppShell.tsx:161-175` | 48px 상단 헤더 한 줄에 **7개 요소**(`☰` + 로고 + `title` + `SeoulClock` + `AiHeaderChip` + `AiQuickSheet` + `● 모의`)가 충돌 | 390px 폰에서 제목 폭이 **70~90px**만 남아 `"고주파…"`처럼 2~4글자로 절단 | `SeoulClock` 제거(OS 시계 중복) + 우측 3개 상태 칩을 **1개 통합 AI 상태 알약**으로 압축 → 제목 폭 **+130px 확보** |
| **M2** | `MobileAppShell.tsx:65-71` | 하단 `+` 빠른 입력 FAB에 사진·음성·병목·메모·마일스톤만 있고 **정작 「AI에게 지시 / 분석 돌리기 (`api.command`)」가 없음** | 집에서 모바일로 AI 작업을 바로 돌릴 수 없음 | 하단 핵심 액션으로 **글로우 Teal `[AI 실행]` 전용 시트(`MobileAiCommandSheet`)** 신설 |
| **M3** | `ProjectWorkspace.tsx:191-203` | 과제 지시 입력창이 **1줄 `<input>`**이며, 모바일 화면 맨 아래로 한참 스크롤해야 등장 | 긴 프롬프트 입력 시 앞 글자가 잘리고 줄바꿈 불가, 모바일 타이핑 극도로 불편 | `useVisualViewport()` 기반 **키보드 밀착 자동 확장 `textarea` + 1탭 프롬프트 칩 + 음성→프롬프트** 시트 제공 |
| **M4** | `MobileBottomSheet.tsx:77`, `FieldCapture.tsx:176` | `MemoSheet` 등이 고정 `h-32` textarea + `vaul` 기본 `repositionInputs`에만 의존 | iOS Safari / Android Chrome에서 가상 키보드가 올라올 때 전송 버튼이 가려지거나 시트가 튐 | 사전 제작된 `dashboard/src/hooks/useVisualViewport.ts`로 실제 가시 높이(`--vvh`, `--kb-h`) 추적, 전송 바를 키보드 바로 위에 고정 |
| **M5** | `MobileStatusHome.tsx:240,254,259,294,314` | 모든 과제명·트랙·마일스톤·설명에 `truncate`(1줄 강제 말줄임) 적용 + 영문 `"Active Projects"` 번역 누락 | 한글 R&D 과제명이 단어 중간에 `…`로 끊겨 무슨 과제인지 식별 불가 | `MobileTactileCard` 도입: **`line-clamp-2` + `break-keep`** 적용, `"진행 중인 과제"`로 한글 통일 |
| **M6** | `MobileStatusHome.tsx:143-239`, `StatusHome.tsx` | 첫 화면에 `OnboardingCard` → `DecisionDeck` → **`LiveOffice`(PC 픽셀 그림)** → `AI 배너` → `2×2 KPI` → `3탭` → `6필터칩` → 전체 리스트가 끝없이 적층 | 스크롤 피로 극심, 한눈에 현황 요약 파악 불가 | **과감한 빼기(Trim)**: `LiveOffice` 기본 숨김, `OnboardingCard` 1줄 축약, **오늘의 요약 브리핑 + 요약 카드 우선**으로 재편 |
| **M7** | `ProjectWorkspace.tsx:100-135`, `Workspace.tsx:91-99` | 모바일 과제 헤더에 버전(`Platform v1.15.0 · AX Engine v2.6.1`), Slack 링크 2개, `ExternalWorkBar`, 6단계 `TrackStepper`가 쏟아지고 `BriefView` 일정표가 `minmax(160px,1fr)_2fr` 고정 2열 | 첫 화면 절반이 메타정보로 덮이고 WBS 작업명이 절반 잘림 | PC용 메타·`ExternalWorkBar`를 `[⋯]` 시트로 이동, 스테퍼는 **현재 단계 1줄 진행 바 + 탭 시 전체 펼침**, `BriefView` WBS는 모바일 1열 스택 전환 |
| **M8** | `MobileAppShell.tsx`, `SwipeableRow.tsx`, `PullToRefresh.tsx` | 데스크톱의 직각 1px 검정 박스(`rounded-sm`)를 그대로 축소해 모바일 특유의 손맛·탄성·시각적 깊이 부족 | "웹페이지를 폰으로 억지로 보는" 딱딱한 인상 | **모바일 전용 네이티브 모션 6종** + `RD-AX Design Asset Pack v2.0`(`hero-mesh-dark.webp`, `AgentSignatureBadge`, `BorderBeam`) 적용 |

---

## 2. 참고할 최고 GitHub 모바일 UI/모션 오픈소스 & 사전 준비 에셋

이 개편은 검증된 GitHub 오픈소스 모바일 UI 패턴과 이미 `main`에 병합된 커스텀 에셋 팩을 결합한다.

### 2-1. 이미 저장소에 설치·준비된 자산 (재제작 금지 · 즉시 import)
| 자산 | 경로 | 모바일 활용처 |
|---|---|---|
| **`vaul` v1.1.2** | `dashboard/package.json` (설치 완료) | iOS/Android 네이티브 스냅 바텀시트 (`shouldScaleBackground` 입체 전환 활성화) |
| **`useVisualViewport`** | `dashboard/src/hooks/useVisualViewport.ts` | 가상 키보드 높이(`keyboardHeight`) 및 실제 가시 높이(`height`) 60fps 추적 |
| **`MobileTactileCard`** | `dashboard/src/components/fx/MobileTactileCard.tsx` | 2줄 `keep-all` 잘림 방지 + 터치 스프링(`scale(0.975)`) + 아코디언 요약 카드 |
| **`BorderBeam` · `AmbientBackdrop` · `AgentSignatureBadge`** | `dashboard/src/components/fx/` | AI 실행 중 카드 테두리 흐름 빛, 상단 앰비언트 메쉬, 8대 에이전트 시그니처 아이콘 |
| **브랜드 아트워크 & SVG 15종** | `dashboard/public/brand/` (`hero-mesh-dark.webp`, `tracks/*.svg`, `agents/*.svg`) | 모바일 홈 요약 헤더 배경, 과제 카드 트랙 아이콘, 에이전트 진행 상태 표시 |

### 2-2. 추가로 참조·설치할 최고의 GitHub 모바일 디자인/모션 소스
```bash
# 1. 정량 UI/UX·모션·타이포·접근성 스킬 (jakubkrehel/skills)
npx skills add jakubkrehel/skills

# 2. React 19 스프링 모션 엔진 (motiondivision/motion — 하단 탭 필·카드 전환·바텀시트)
cd dashboard && npm install motion

# 3. (선택) 모바일 스와이프 토스트 (emilkowalski/sonner — 아래로 스와이프해 닫는 네이티브 토스트)
cd dashboard && npm install sonner
```
- **참고 아키텍처 패턴 (GitHub 검증 소스)**:
  - **`emilkowalski/vaul`**: `shouldScaleBackground` + `--swipe-amount` 기반 60fps 드래그 시트 + `visualViewport` 가상 키보드 보정 패턴
  - **`stipsan/react-spring-bottom-sheet`**: 저항감(damping) 및 속도(velocity) 기반 스냅 포인트 전환 물리 모델
  - **`jakubkrehel/skills` (`better-motion`, `better-typography`, `better-layout`)**: 터치 타깃 최소 `44×44px`, 감속 곡선 `cubic-bezier(0.32, 0.72, 0, 1)`(iOS 시트 커브), `prefers-reduced-motion` 존중

---

## 3. 모바일 정보구조(IA): 과감한 빼기(Trim) vs 2대 핵심 미션 집중(Focus)

모바일에서 데스크톱의 모든 기능을 억지로 우겨넣지 않는다. **모바일 사용자의 90% 목적은 단 두 가지**다:
1. **현황 3초 파악**: "지금 내 과제들이 어디까지 갔지? 내가 승인하거나 봐야 할 긴급 건이 있나? AI가 잘 돌고 있나?"
2. **집에서 AI 바로 돌리기**: "떠오른 수정 지시나 분석 요청을 폰에서 편하게 입력해서 AI 엔진/내 AI에 바로 돌려놓고 싶다."

### 3-1. 모바일(`< 768px`)에서 과감히 빼거나 접는 요소 (Trim List)
| 항목 | 현재 상태 | 모바일 처리 방침 |
|---|---|---|
| **`SeoulClock` (헤더 시계)** | 상단 헤더에 상시 표시 | **완전 제거** (`hidden md:inline` — 스마트폰 OS 상태바 시계와 100% 중복) |
| **`LiveOffice` (픽셀 오피스 그림)** | 홈 상단에서 세로 260px+ 점유 | **기본 숨김** (모바일 `AI 작업` 탭 하단 또는 `[라이브 오피스 펼치기]` 접이식 토글로 이동) |
| **생성 버전 문자열 (`Platform v1.15 · Engine v2.6`)** | `ProjectWorkspace` 상단 노출 | **모바일 숨김** (`[⋯ 과제 정보]` 시트 내부로 이동) |
| **`ExternalWorkBar` (클립보드 복사/붙여넣기)** | `ProjectWorkspace` 상단 노출 | **모바일 숨김** (PC 워크플로우 전용 기능 → `[⋯]` 시트 하단으로 격리) |
| **6단계 `TrackStepper` 전체 펼침** | 여러 줄 `flex-wrap`으로 상단 절반 점유 | **컴팩트 1줄 진행 바 (`3/6단계 · 회로 설계 중`)**로 압축, 탭할 때만 전체 단계 시트 펼침 |
| **표준 레퍼런스 과제 지정 / 트랙 변경 드롭다운** | `ProjectWorkspace` 본문에 상시 배치 | **모바일 숨김** (`[⋯ 관리]` 시트 또는 "PC에서 설정"으로 정리) |
| **관리자 콘솔의 대용량 표 · RAG 청크 원문 편집** | 모바일에서 가로 깨짐/과밀 | **핵심 KPI 요약 카드(접속 인원 · 공용 API 비용 · DB 상태)만 노출**, 세부 청크 편집은 PC 안내 |
| **홈 상단 장문 `OnboardingCard` & 스와이프 가이드** | 첫 화면 스크롤 점유 | 첫 방문 1회만 1줄 닫기 가능 칩으로 축약 |

### 3-2. 모바일 홈(`MobileStatusHome`) 새로운 3단 요약 구조
1. **Zone 1 · Executive Greeting & Today's Briefing Card (`hero-mesh-dark.webp` 배경 + `rounded-2xl`)**:
   - Engine 2.5의 `GET /api/me/daily-briefing` 연동: **"오늘 확인할 일 N건 · 진행 중 과제 M건"**을 2줄로 요약.
   - 바로 아래 3개 컴팩트 상태 알약(Pill): `[진행 중 N]` `[승인·병목 N]` `[AI 작업 중 N]` (탭하면 해당 섹션으로 즉시 필터링).
   - **원탭 `[AI에게 지금 지시하기 ✦]` 빠른 실행 바** 배치 (홈에서 스크롤 없이 1탭으로 AI 실행 가능).
2. **Zone 2 · 긴급 의사결정 & AI 라이브 카드 (있을 때만 표시)**:
   - 팀장 승인 대기 / 긴급 병목이 있을 때만 최상단 **스와이프 의사결정 카드** 노출 (우측 스와이프 = 즉시 승인, 좌측 스와이프 = 보완 요청).
   - AI 엔진 또는 내 AI가 실행 중이면 `BorderBeam` + `AgentSignatureBadge`가 적용된 **라이브 진행 요약 카드** 1장 표시 (현재 단계명 + 경과 시간만 깔끔하게).
3. **Zone 3 · 요약 중심 과제 피드 (`MobileTactileCard` 리스트)**:
   - 딱딱한 `divide-y` 표 행 폐기 → 카드 간 `space-y-3` 여백 + `px-4` 패딩의 둥근 카드(`rounded-2xl`).
   - 각 카드는 **① 트랙 아이콘 + 상태 배지 → ② 2줄 과제명(`line-clamp-2`, `break-keep`) → ③ 현재 단계 1줄 요약 + D-Day → ④ 그라데이션 진행 바 + `%`**만 깔끔하게 표시.
   - 카드 하단에 **`[미리보기]`(아코디언으로 최신 요약·병목 3줄 펼침)** + **`[AI 지시]`(이 과제가 자동 선택된 채 AI 컴포저 시트 오픈)** 버튼 제공!

---

## 4. 글자 잘림 제로(Zero-Truncation) 가독성 & 헤더 규약

### 4-1. 모바일 상단 헤더 3-요소 슬림 구조 (`MobileAppShell.tsx`)
기존 7개 요소를 **3개 영역**으로 정리하여 어떤 한글 과제명도 잘리지 않게 한다:
```
┌───────────────────────────────────────────────┐
│ [☰]  고주파 RF 핸드헬드 기기     [● AI 상태]   │  ← h-14 (56px), backdrop-blur-xl
└───────────────────────────────────────────────┘
```
- **좌측 (`44×44px`)**: `[☰]` 과제·아이디어방 전환 버튼 (로고 아이콘은 홈 화면에서만 표시하거나 전환 시트 헤더로 이동해 30px 추가 확보)
- **중앙 (`flex-1 min-w-0`)**: 페이지 또는 과제명 (`text-[1.0625rem] font-bold tracking-tight text-zinc-50`). 과제 화면에서는 필요 시 최대 2줄(`line-clamp-2 text-[0.9375rem] leading-tight`)까지 허용해 **한글 과제명이 3글자로 잘리는 현상을 100% 제거**.
- **우측 (단일 통합 칩)**: `AiHeaderChip` + `AiQuickSheet` + `● 실시간 연결 점`을 **1개의 컴팩트 알약 버튼**으로 통합:
  - 평상시: `[● AI]` (초록/청록 점 = 연결됨, 보라 점 = 내 AI 활성, 주황 점 = 재연결/승인대기 — 아이콘 + 짧은 상태만, 호스트명 긴 문자열은 시트 안으로 이동!)
  - AI 실행 중: `[EngineGlyph / PersonalGlyph + 1]` (누르면 실행 중 현황 & 내 AI 연결 시트 오픈)

### 4-2. 한글 모바일 타이포그래피 & 말줄임 해제 규칙
- **전역 한글 줄바꿈**: `word-break: keep-all; overflow-wrap: anywhere;` 유지.
- **제목·과제명·병목명**: `truncate`(1줄 강제 절단) 금지 → **`line-clamp-2 break-keep`** 적용.
- **요약 본문**: 기본 `15px` (`line-height: 1.6`, `color: #A1A1AA`), 3줄 초과 시 `"더 보기"` 아코디언 토글로 빽빽함 방지.
- **입력 요소 폰트**: 모든 `input`, `textarea`, `select`는 반드시 **`font-size: 16px`** 유지 (iOS Safari 자동 확대 방지).
- **`BriefView` WBS 일정표 (`Workspace.tsx:91`)**: `grid-cols-1 sm:grid-cols-[minmax(160px,1fr)_2fr]`로 변경해 모바일에서는 윗줄에 작업명·담당 직군 전체를 표시하고 아랫줄에 전체 폭 간트 막대 표시.

---

## 5. 최고의 모바일 타이핑 경험: `MobileAiCommandSheet` ("집에서 AI 돌리기")

모바일에서 타이핑이 괴로운 이유는 ① 좁은 1줄 입력창, ② 가상 키보드가 전송 버튼을 가림, ③ 처음부터 끝까지 손가락으로 다 쳐야 함, ④ 어떤 과제에 명령하는지 헷갈림 때문이다. 이를 해결하는 전용 컴포저 시트를 구축한다.

### 5-1. 진입점 (어느 화면에서나 1탭)
- **하단 플로팅 탭바 중앙 또는 우하단 Teal Glow FAB (`✦ AI`)**:
  - 기존 흰색 사각형 `+` 버튼(`MobileAppShell.tsx:88`)을 **Teal 그라데이션 원형/알약 글로우 버튼**(`bg-gradient-to-tr from-[#01B2BA] to-[#2DD4BF] text-[#041416] shadow-[0_8px_24px_rgba(1,178,186,0.45)]`)으로 업그레이드.
  - **1탭 → `MobileAiCommandSheet` 바로 오픈** (집에서 가장 자주 쓰는 AI 지시·분석을 최단 동선으로).
  - 시트 상단 탭 또는 하단 보조 칩으로 기존 빠른 입력(`[실험 사진]` `[병목 보고]` `[아이디어 메모]` `[마일스톤]`)도 1탭 전환 가능하게 통합.

### 5-2. 키보드 완벽 대응 & 편안한 타이핑 UX 규격
1. **가상 키보드 밀착 도킹 (`useVisualViewport`)**:
   - 시트 높이를 `maxHeight: Math.min(height - 16, window.innerHeight * 0.92)`로 동적 제한하고, `paddingBottom`에 `keyboardHeight` 또는 `safe-area-inset-bottom`을 반영해 **키보드가 올라와도 하단 `[음성] [사진] [실행 보내기]` 액션 바가 키보드 바로 위 0px에 딱 붙어 보이도록 고정**.
2. **대상 과제 1탭 선택 알약 (Horizontal Scroll Pills)**:
   - 답답한 네이티브 `<select>` 드롭다운 대신, 시트 상단에 최근 활성 과제들을 **가로 스와이프 알약 칩**으로 배치 (현재 보고 있는 과제 화면에서 열면 해당 과제가 자동 선택, `[+ 새 과제 시작]` 칩 포함).
3. **자동 확장(Auto-Grow) 멀티라인 입력창**:
   - 초기 3줄(`min-h-[88px]`)에서 타이핑할수록 최대 6줄(`max-h-[180px]`)까지 부드럽게 자동 확장되는 `16px` `textarea`.
   - 우측 상단에 `[지우기]` 버튼, 글자 수 제한 표시.
4. **타이핑을 80% 줄여주는 1탭 R&D 프롬프트 스타터 칩**:
   - 입력창 위에 가로 스크롤 프롬프트 칩 배치 — 탭하면 입력창에 자연스러운 한국어 템플릿이 즉시 채워지고 커서가 수정 위치로 이동:
     - `⚡ 현재 진행 현황 3줄 요약해줘`
     - `🔧 회로·토폴로지 대안 비교해줘`
     - `📊 PPT 슬라이드 핵심 수치 보완해줘`
     - `🔍 최신 논문·특허 근거 더 찾아줘`
     - `💡 내 아이디어방 메모 정리 & 초안 써줘`
5. **음성 → AI 프롬프트 직결 (`SpeechRecognition`)**:
   - 기존 `FieldCapture.tsx`의 `VoiceMemo`는 병목/아이디어 메모로만 보낼 수 있었음.
   - 이제 컴포저 하단 **`[🎤 말로 지시]`** 버튼을 누르면 실시간 파형 링 애니메이션과 함께 한국어 음성이 입력창에 그대로 받아 적히고, 오타만 손가락으로 살짝 고쳐 바로 `[AI 실행]` 전송!
6. **전송 즉시 피드백 & 백그라운드 실행**:
   - `[AI 실행]` 클릭 시 `api.command(projectId, prompt)` (또는 아이디어방이면 `api.addIdeaNote` / `api.ideaDraft`) 호출.
   - `navigator.vibrate?.([10, 30, 10])` 완료 햅틱 + 시트 부드럽게 닫힘 + 상단 라이브 진행 카드(`BorderBeam`) 즉시 점등.
   - 실패 시 작성 중이던 프롬프트 텍스트를 **절대 날리지 않고 보존 + `[다시 시도]` 버튼** 노출.

---

## 6. 모바일에서만 느껴지는 네이티브 애니메이션 6종 스펙

모든 모션은 **GPU 합성 속성(`transform`, `opacity`, `clip-path`)만 사용**하여 60/120fps를 유지하며, `@media (prefers-reduced-motion: reduce)` 환경에서는 모든 이동·탄성을 즉시 비활성화한다.

| # | 애니메이션 이름 | 적용 대상 | 물리 곡선 & 시각 디테일 |
|---|---|---|---|
| **A1** | **Tactile Press Spring** | `MobileTactileCard`, 핵심 버튼, 프롬프트 칩 | 터치다운 시 `scale(0.975)` (`120ms`, `cubic-bezier(0.32, 0.72, 0, 1)`), 미세 햅틱 `vibrate(6)`, 손을 떼면 부드럽게 복원 |
| **A2** | **Floating Glass Tab Bar + Spring Pill** | `MobileAppShell.tsx` 하단 4탭 바 | 하단에서 살짝 떠 있는 반투명 유리 바(`bg-[#0E1015]/88 backdrop-blur-xl border-white/10`), 탭 전환 시 활성 배경 알약이 `motion` `layoutId="mobile-tab-pill"` 스프링(`stiffness: 420, damping: 32`)으로 미끄러지며 아이콘 미세 리프트(`-2px`) |
| **A3** | **Elastic Pull-to-Refresh Arc** | `PullToRefresh.tsx` | 아래로 당길수록 저항감이 걸리는 러버밴드(`dy * 0.52`), 당긴 비율(0→100%)에 따라 **Teal 원형 SVG 스트로크(`strokeDashoffset`)**가 채워지고 임계치(76px) 도달 시 링이 미세 팝(`scale(1.12)`) + `vibrate(12)` 햅틱 |
| **A4** | **Swipe-to-Act Neon Edge + Icon Pop** | `SwipeableRow.tsx` (승인 · 보완 · 완료) | 우측 스와이프 시 좌측에서 **Teal 그라데이션 + 체크 아이콘**, 임계치(72px) 넘는 순간 아이콘이 `scale(1.2)` 팝 + `vibrate(10)` + 하단 플로팅 실행취소(Undo) 토스트에 5초 원형/선형 카운트다운 바 표시 |
| **A5** | **Depth Sheet Scale (`vaul`)** | `MobileBottomSheet.tsx` & `MobileAiCommandSheet` | `vaul`의 `shouldScaleBackground` 활성화: 바텀시트가 올라올 때 뒤의 메인 앱 화면이 `scale(0.96)` + `rounded-2xl`로 살짝 물러나며 네이티브 iOS/Android 앱 특유의 공간 깊이감 구현 |
| **A6** | **Summary Accordion & Live Beam** | `MobileTactileCard` 펼침 · AI 실행 카드 | 카드 `[미리보기]` 탭 시 `grid-template-rows: 0fr → 1fr` (`250ms`, iOS easing)로 주변 레이아웃 점프 없이 전개; AI 작업 실행 중 카드에는 `BorderBeam` 청록 빛이 테두리를 부드럽게 순환 |

---

## 7. 코딩 에이전트 원클릭 실행 프롬프트 (Claude Code · Codex · Antigravity)

아래 프롬프트를 그대로 복사해 코딩 에이전트에게 전달하면, 위 설계를 `dashboard/` 모바일 환경에 즉시 구현·검증할 수 있습니다.

```text
저장소 최신 main을 pull 받고, docs/MOBILE_UI_UX_OVERHAUL_PROMPT.md 와 docs/AGENT_UI_HANDOFF_GUIDE.md 를 먼저 읽은 뒤 이번 버전의 핵심 목표인 **모바일 환경(< 768px) 집중 UI/UX 전면 개편(Platform 2.1)**을 dashboard/에 구현해줘.

1. 절대 지켜야 할 4대 원칙:
   - 백엔드(core/, agents/, connect/)는 수정하지 말고 dashboard/와 버전/문서(core/versions.toml의 platform, docs/CHANGELOG_PLATFORM.md)만 갱신해.
   - 데스크톱(>= 768px) 레이아웃은 깨뜨리지 말고, 모바일(< 768px) 사용성·가독성·타이핑·모바일 전용 모션에 집중해.
   - 이미 저장소에 준비된 `dashboard/src/hooks/useVisualViewport.ts`, `dashboard/src/components/fx/MobileTactileCard.tsx`, `dashboard/src/components/fx/{BorderBeam,AmbientBackdrop,AgentSignatureBadge}`, `dashboard/public/brand/` 에셋 팩을 적극 활용해.
   - 필요하면 `cd dashboard && npm install motion` 을 추가하고, 모든 애니메이션은 GPU(transform/opacity) 전용 + `prefers-reduced-motion`을 준수해.

2. 필수 구현 5대 작업:
   (1) 상단 헤더 슬림화 & 잘림 제거 (`MobileAppShell.tsx`):
       - 모바일 헤더에서 중복 `SeoulClock` 제거, `AiHeaderChip`+`AiQuickSheet`+연결점을 1개 통합 상태 알약으로 압축해 제목 가용 폭 확보.
       - 과제명/병목명/마일스톤의 1줄 `truncate`를 `line-clamp-2 break-keep`으로 전환하고 `"Active Projects"` → `"진행 중인 과제"`로 한글 통일.
       - `Workspace.tsx`의 `BriefView` WBS 일정 막대를 모바일 1열 스택으로 수정.
   (2) 과감한 빼기 & 요약 우선 홈 (`MobileStatusHome.tsx`, `StatusHome.tsx`):
       - 모바일 홈에서 `LiveOffice` 기본 숨김(AI 탭 접이식으로 이동), 상단에 `hero-mesh-dark.webp` 기반 **오늘의 요약 브리핑 카드**(`/api/me/daily-briefing` 연동 + 3개 상태 필터 알약 + 원탭 AI 실행 트리거) 배치.
       - 과제 리스트를 `MobileTactileCard` 기반의 여유로운 2줄 요약 + 아코디언 `[미리보기]` + `[AI 지시]` 카드로 전환.
   (3) 집에서 AI 돌리기 전용 `MobileAiCommandSheet` 구축:
       - `useVisualViewport()`로 iOS/Android 가상 키보드 높이에 맞춰 하단 전송 바가 키보드 바로 위에 밀착되도록 구현.
       - 16px 자동 확장 멀티라인 `textarea`, 가로 스크롤 과제 선택 알약, 1탭 R&D 프롬프트 스타터 칩 5종, 음성 받아쓰기(`SpeechRecognition`)→프롬프트 직결, 사진 첨부 통합.
       - 하단 Teal 글로우 FAB(`✦ AI`) 또는 홈/과제 카드의 `[AI 지시]` 버튼에서 1탭으로 열고 `api.command` / 아이디어방 API 호출.
   (4) 과제 워크스페이스 모바일 경량화 (`ProjectWorkspace.tsx`, `IdeaRoomPanel.tsx`):
       - PC용 버전 문자열·`ExternalWorkBar`·트랙 변경·표준 레퍼런스 지정을 모바일 `[⋯]` 바텀시트로 정리.
       - 6단계 `TrackStepper`를 모바일에서 컴팩트 1줄 진행 바로 압축(탭 시 전체 단계 시트), 과제 화면 내 1줄 `<input>` 과제 지시창을 `MobileAiCommandSheet` 연동 버튼/멀티라인 입력으로 개선.
   (5) 모바일 전용 네이티브 애니메이션 6종 (`MobileAppShell.tsx`, `PullToRefresh.tsx`, `SwipeableRow.tsx`, `MobileBottomSheet.tsx`):
       - Floating Glass 하단 탭바 + 스프링 활성 알약, 러버밴드 Pull-to-Refresh Teal SVG 링 + 햅틱, SwipeableRow 네온 엣지 + 아이콘 팝, Vaul `shouldScaleBackground` 깊이감, AI 실행 중 카드 `BorderBeam`.

3. 완료 검증 체크리스트 (모두 확인 후 보고):
   - `cd dashboard && npm run build` (tsc + vite build 0 errors, `dist/` 반영)
   - 루트 `python -m pytest -q` 전체 통과
   - 375×667 (iPhone SE) & 390×844 (iPhone 15) 뷰포트에서:
     * 가로 오버플로우(scrollWidth > innerWidth) = 0
     * 상단 헤더 및 과제 카드 한글 제목 1줄 절단 = 0
     * 가상 키보드 오픈 시 AI 컴포저 전송 바 가림 = 0
     * 홈에서 2탭 이내로 AI 지시 전송 가능 확인
```
