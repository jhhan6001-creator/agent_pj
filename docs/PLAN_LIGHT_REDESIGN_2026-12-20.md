# RD-AX 화이트 톤 UI/UX 재설계 계획

- 작성: Claude Code · 2026-12-20 KST
- 기준: main `6c88626` (Core PR 5, #86) · Platform 4.5.0 / Engine 4.2.0 / Connect 0.10.5
- 범위: `dashboard/` 전체(웹 · 모바일 · PWA 껍데기). 서버 API · 엔진 · Connect · 권한 로직은 바꾸지 않는다.
- 상태: 계획안(문서만). 이 문서와 [시안](mockups/light_redesign/)은 버전을 올리지 않는다.
- 기준 이후 main 변경(2026-12-21 확인, `b0bf345` #88 · Platform 4.12.0 / Engine 4.9.0 / Connect 0.12.0): 대시보드 파일 25개가 바뀌었다. 이 문서의 `파일:줄` 위치는 `6c88626` 기준이므로 각 PR은 시작할 때 위치를 다시 찾는다. 새로 생긴 화면은 같은 규칙으로 옮긴다: `ClaimBadge` · `ecad/SchematicViewer` · `ecad/BomTable` · `ecad/SimResultPanel` · `RefinementHistory` · `PcFiles`의 `text-zinc-*` · `text-amber-*` · `text-rose-*` · `text-emerald-*`는 PR-2 변환표가 그대로 처리한다. `Model3DViewer.tsx`의 3D 바탕 `bg-[#0a101c]`은 밝은 판에서 `bg-surface-sunken`으로, three.js 장면 배경은 `--c-surface-sunken`을 읽게 하고 강조 표식 `0xff334d`는 `--c-danger-led`로 바꾼다(PR-6 수동 목록). `PdfAnchorViewer.css`의 글자 선택색 `#558cff66`은 `rgb(var(--c-accent-100))`로 바꾼다(PR-4).
- 함께 보는 파일
  - [디자인 기준 초안 DESIGN.draft.md](design/light/DESIGN.draft.md) · [제품 맥락 초안 PRODUCT.draft.md](design/light/PRODUCT.draft.md): PR-1에서 `dashboard/DESIGN.md` · `dashboard/PRODUCT.md`로 옮긴다(impeccable 형식. 위치 이유는 11.1 단계 2).
  - [테마 토큰 원본안 theme-tokens.css](design/light/theme-tokens.css): 밝은 · 어두운 두 테마의 의미 토큰 값. PR-1에서 `dashboard/src/styles/design-tokens.css`에 반영한다.
  - [컴포넌트 기준 CSS components.reference.css](design/light/components.reference.css): 시안에 쓴 컴포넌트 CSS. 구현 때 Tailwind 클래스와 `index.css` 컴포넌트 층으로 옮긴다.
  - [클래스 변환표 codemod-map.json](design/light/codemod-map.json): PR-2 자동 변환 스크립트가 읽는 표.
  - 시안 HTML 5종: [기준표](mockups/light_redesign/style-tile.html) · [현황 홈](mockups/light_redesign/home.html) · [과제 작업실](mockups/light_redesign/project.html) · [달력](mockups/light_redesign/calendar.html) · [모바일](mockups/light_redesign/mobile.html). 렌더링 방법은 [시안 안내](mockups/light_redesign/README.md).

> 이 문서는 구현 에이전트(Codex · Claude Code · Antigravity)가 그대로 따라 코딩할 수 있게 값과 파일 위치를 모두 적었다. 값이 문서와 코드에서 다르면 구현을 멈추고 이 문서의 [결정 항목](#16-팀장-결정-항목)이나 작성자에게 확인한다.

## 목차

1. [한눈에 보기](#1-한눈에-보기)
2. [현재 상태 진단](#2-현재-상태-진단)
3. [세 스킬의 역할과 작업 흐름](#3-세-스킬의-역할과-작업-흐름)
4. [디자인 방향: Optical Bench](#4-디자인-방향-optical-bench)
5. [디자인 토큰](#5-디자인-토큰)
6. [글자](#6-글자)
7. [빛 · 유리 · 깊이](#7-빛--유리--깊이)
8. [움직임 (emil 기준)](#8-움직임-emil-기준)
9. [컴포넌트 규격](#9-컴포넌트-규격)
10. [화면별 적용안](#10-화면별-적용안)
11. [구현 단계 PR-1 ~ PR-8](#11-구현-단계-pr-1--pr-8)
12. [코드 변환표](#12-코드-변환표)
13. [시험 변경표](#13-시험-변경표)
14. [검수 체계 (impeccable 기준)](#14-검수-체계-impeccable-기준)
15. [위험과 대응](#15-위험과-대응)
16. [팀장 결정 항목](#16-팀장-결정-항목)
17. [부록: 근거 원문 위치](#17-부록-근거-원문-위치)

---

## 1. 한눈에 보기

### 1.1 무엇을 바꾸나

지금 대시보드는 남색 바탕(#07090F~#1D2438), 청록 그라데이션 주 단추, 청록 번짐 그림자, 시안(#22D3EE)과 보라(#A78BFA) 포인트, 배경 메시 그림과 점 격자로 된 「어두운 네온」 톤이다. 이것을 **흰 실험대 위에서 빛이 일하는 톤**으로 바꾼다.

| 항목 | 지금 | 바꾼 뒤 |
|---|---|---|
| 바탕 | 남색 4단 + 메시 그림 + 점 격자 | 차가운 흰색 `#F5F8FA` 한 장, 패널은 `#FFFFFF` |
| 경계 | 흰색 6~11% 선 + 넓은 검은 그림자 | 1px 회청색 선 `#E0E5EA` + 위에서 내리는 작은 그림자 |
| 주 단추 | 청록 그라데이션 + 어두운 글자 + hover 번짐 | 청록 700 `#097C82` 단색 + 흰 글자, hover는 800으로 색만 |
| 포인트 색 | 청록 · 시안 · 보라 · 남보라 | 청록 한 가지(역할별 단계), 개인 AI는 파랑 `#265BC5` |
| 빛 효과 | 화면 곳곳의 번짐 · 회전 광선 · 맥박 점 | 「빛은 일하는 곳에만」: 실행 중인 AI, 눌러서 이동하는 조작 카드, 입력 중인 프롬프트, 홈 첫 패널 |
| 투명 효과 | 일부 카드 · 툴팁 반투명 | 떠 있는 층(상단 바 스크롤 시, 하단 메뉴, 시트, 팝오버, 명령창, 토스트, 비서 버튼)에만 흰 유리 |
| 글자 | 28px 제목 · 넓은 자간 라벨 · 숫자 고정폭 글꼴 | 24px 제목, 자간 없는 한글 라벨, 숫자는 Pretendard 표 숫자 |
| 움직임 | 270~650ms, 떠오르는 hover, 카드마다 등장 | 누름 160ms · 메뉴 180ms · 창 250ms · 패널 260ms(시트만 vaul 기본 500ms), 하루 수십 번 쓰는 동작은 움직이지 않음, hover는 색만 |

### 1.2 세 스킬의 역할 (사용자 지정)

| 역할 | 스킬 | 이 계획에서 맡는 일 |
|---|---|---|
| 방향 | [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) `design-taste-frontend` (bada7b7) | 화면마다 대시보드 스타일 하나를 고르고 그 스타일의 opening · turn · phone 규칙으로 배치를 정한다. 카드 두 단계, 떠오르지 않는 hover, 한 화면 한 포인터 효과, 밝은 팔레트에서 빛 쓰는 법 |
| 움직임 | [emilkowalski/skills](https://github.com/emilkowalski/skills) (82d613b) | 빈도에 따른 애니메이션 여부, 곡선 · 시간 표, 누름 피드백, 끊기는 애니메이션 진단, 중간에 바뀌는 동작(interrupt), 모션 계획서 양식 |
| 검수 | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) v4.13.16 (ba1ff6f) | `DESIGN.md` · `PRODUCT.md` 형식, `npx impeccable detect` 63개 규칙(슬롭 31 · 품질 32, 시험용 항목 3개 제외)으로 기계 검사, `audit` · `polish` · `critique` 절차 |

보조로 [Vercel 웹 인터페이스 지침](https://github.com/vercel-labs/web-interface-guidelines)(434b7f9), [ibelick/skills baseline-ui](https://github.com/ibelick/skills)(9cbc21e), [jakubkrehel/skills better-ui](https://github.com/jakubkrehel/skills)(2c72762), [anthropics/skills frontend-design](https://github.com/anthropics/skills)(c82f95b), [Rauno Freiberg interfaces](https://github.com/raunofreiberg/interfaces)(81f523a)를 근거로 썼다. 차트 색은 dataviz 검증기로 계산했다. 세부는 [3장](#3-세-스킬의-역할과-작업-흐름)과 [17장](#17-부록-근거-원문-위치).

### 1.3 한 문장 방향

> **Optical Bench: 빛을 다루는 흰 실험대.** 이지템은 LED 마스크 · VCSEL 같은 빛 기반 미용기기를 만든다. 화면은 잘 정돈된 흰 실험대이고, 빛은 지금 일이 일어나는 곳(실행 중인 AI, 사람이 판단할 카드, 입력 중인 지시)에만 켜진다.

### 1.4 구현 순서 요약

밝은 테마는 기능 플래그(`data-theme`) 뒤에서 단계별로 만들고, 마지막 PR에서 기본값을 바꾼다. 중간 PR이 배포돼도 사용자는 어두운 화면을 계속 본다. 다만 움직임 정리(PR-4)와 화면 배치 정리(PR-5 · PR-6)는 테마와 상관없는 변경이라 어두운 화면에도 바로 보인다. 밝은 색 · 빛 · 유리는 플래그를 켠 사람(PR-3부터 팀장 · 관리자)만 본다.

| PR | 이름 | 사용자 화면 변화 | 핵심 확인 |
|---|---|---|---|
| PR-1 | 의미 토큰 · 테마 스위치 · DESIGN.md | 없음 | 어두운 화면 캡처가 기준과 같다 |
| PR-2 | 클래스 자동 변환(코드모드) | 없음 | 어두운 화면 캡처 차이 0.5% 이하 |
| PR-3 | 밝은 테마 바탕 공사(공통 클래스 · 서드파티 · 껍데기) | 없음(밝은 판은 플래그 켠 사람만) | 밝은 화면 대비 · 넘침 검사 |
| PR-4 | 빛 · 유리 · 움직임 시스템, 슬롭 제거 | 움직임이 짧아지고 줄어듦(모두), 빛 · 유리는 플래그 켠 사람만 | emil 점검표 · impeccable detect 슬롭 0 |
| PR-5 | 화면 1차: 홈 · 과제 작업실 · 코파일럿 · 모바일 껍데기 | 배치 정리(모두, 어두운 색 그대로), 밝은 색은 플래그 켠 사람만 | 화면별 수용 기준 |
| PR-6 | 화면 2차: 달력 · 긴급업무 · 리서치 · 관리 · 내 AI · 설정 · 흐름도 · 라이브 오피스 | 같음 | 화면별 수용 기준 |
| PR-7 | 기본값 전환 · 전체 검수 · 검사 차단 모드 | **모두 밝은 화면** | impeccable audit, axe, 캡처 매트릭스 |
| PR-8 | 한 릴리스 뒤 어두운 토큰 정리 | 없음 | 결정 A일 때만 |

Platform 번호는 병합 시점 main 기준으로 통합 담당이 정한다. 권장: 사용자가 느끼는 변화가 있는 PR-4 · PR-5 · PR-6 · PR-7은 minor(호환 기능 추가, [버전 정책](VERSION_POLICY.md) 1항), 화면 변화가 없는 PR-1 · PR-2 · PR-3과 정리만 하는 PR-8은 patch. 밝은 화면이 모두에게 켜지는 PR-7의 번호를 이력에서 찾기 쉽게 「밝은 화면 전환」으로 적는다.

### 1.5 팀장에게 묻는 것 (요약)

자세한 선택지는 [16장](#16-팀장-결정-항목). 권장안으로 계획을 썼다.

1. 어두운 테마를 사용자 선택지로 남길지(권장: 남기지 않음, 한 릴리스 동안 되돌리기용으로만 보관).
2. 개인 AI 색을 보라에서 파랑 `#265BC5`로 바꾸는 것(권장: 바꿈. 보라는 AI 슬롭 신호이자 밝은 바탕에서 청록과 구분이 약함).
3. 주 단추를 청록 700 단색으로(권장). 브랜드 원색 `#01B2BA`는 흰 바탕 대비 2.6:1이라 글자 · 단추 바탕으로 쓰지 않는다.
4. 라이브 오피스를 「낮 사무실」 팔레트로 다시 그리는 것(권장: PR-6에서 색만 바꾸고 그림 구조는 유지).
5. 로그인 배경 · 앱 아이콘 · 시작 화면 그림을 밝은 판으로 새로 받을지(권장: 받음. 목록은 [10.14](#1014-로그인--시작-화면--pwa)).
6. 검수 도구 impeccable을 `dashboard` 개발 의존성으로 판 고정해 PR-7부터 CI 차단 검사에 쓸지(권장: 씀. 실행 파일 내려받기 · 텔레메트리 · 훅 규칙은 [3장](#3-세-스킬의-역할과-작업-흐름)).

---

## 2. 현재 상태 진단

### 2.1 화면에서 본 것

`run.py --mode api --mock`에 합성 과제 4건(VCSEL 피부 리프팅 모듈 등) · 마일스톤 6 · 병목 2를 넣고 1440×900 10화면, 390×844 4화면을 캡처했다(캡처는 프로젝트 파일 `ui-ux/light_redesign/before/`). 공통으로 보인 것:

| 관찰 | 위치 | 판단 근거 |
|---|---|---|
| 모든 페이지 제목 왼쪽의 청록 그라데이션 세로 막대 | `index.css:46` `.page-t::before` | impeccable `side-tab` 계열, taste 「제목은 글자로 위계」 |
| 제목 위의 작은 머리글(「선행연구팀 AX · 오늘」, 「Slack #긴급업무 실시간 양방향 동기화」, 「2026-12-21 · 내 업무 데스크」) | `ui.tsx` PageHeader `kicker`, MorningDesk | impeccable `kicker-above-heading`, Anthropic frontend-design 「tracked eyebrow」 |
| 사이드바의 고정폭 글꼴 버전 칩(`Platform v4.5.0`, `Engine v4.2.0`)과 `00:23 KST` | `AppShell.tsx` | Anthropic frontend-design 「mono small labels」, 사용자에게 의미가 적은 정보가 맨 위 |
| 홈 첫 화면의 「처음 오셨나요?」 카드 3장(그림 + 제목 + 설명 + 단추) | `OnboardingCard.tsx` | impeccable `nested-cards` · `icon-tile-stack`, taste 「카드는 두 단계까지」 |
| 청록 그라데이션 주 단추 + hover 번짐 그림자 | `index.css:73-74` `.btn-primary` | impeccable `dark-glow`, ibelick 「glow를 주 신호로 쓰지 않는다」 |
| 배경 메시 그림 · 점 격자 · 노이즈 | `fx/AmbientBackdrop.tsx`, `public/brand/hero-mesh-dark.webp`, `blueprint-dot-grid.svg` | impeccable `radial-halo` · `codex-grid-background` |
| 실행 중이 아닐 때도 깜빡이는 점 | `.live-dot`(9곳) · `animate-pulse`(7곳) · `animate-pulsering`(3곳) | impeccable `pulsing-dot` |
| 개인 AI의 보라 `#A78BFA`, 장식용 시안 `#22D3EE` · `#38BDF8` | `tailwind.config.js` `personal` · `brand-bright`, MorningDesk · BorderBeam | impeccable `ai-color-palette` |
| 달력 병목 빗금은 의미가 있어 좋으나 마일스톤 칩이 왼쪽 3px 굵은 선 | `index.css:153,156` `.ev-milestone` · `.ev-meeting` | impeccable `border-accent-on-rounded` |
| 라이브 오피스: 어두운 등각 사무실 + 네온 화면 | `LiveOffice.tsx`(hex 130) · `office/Character.tsx`(hex 97) | 밝은 테마에서 색 전체 재지정 필요 |
| 코파일럿 버튼: 청록 그라데이션 원 + 청록 번짐 그림자 | `GlobalCopilot.tsx:885` | 떠 있는 층은 유리로(7장) |

좋아서 그대로 두는 것: 15px 본문과 「크게」 17px 모드, Pretendard + 한글 `keep-all`, 표 숫자 정렬, 1.14.0 의미 토큰(`fg` · `ok` · `warn` …)과 `line-control` 3:1 입력 경계, 전역 `:focus-visible` 링, `hoverOnlyWhenSupported`, 모션 감소 처리, 시간 표기 KST 고정, 상태를 아이콘 + 글자로 쓰는 `StatusMark`, 병목을 빗금 + 글자로 쓰는 달력 규칙.

### 2.2 코드 전수 조사

`dashboard/src` 116개 파일, 21,690줄. 개수는 `grep -rhoE`로 센 값이며 hover · 반응형 접두사를 포함한다.

| 묶음 | 개수 | 많이 쓴 형태 | 밝은 테마에서 할 일 |
|---|---:|---|---|
| `text-zinc-*` (slate로 재정의된 zinc) | 1,272 | 400 ×594, 300 ×192, 100 ×185, 200 ×161, 500 ×106, 50 ×34 | 의미 토큰 `text-fg-*`로 변환(12.2) |
| `bg-ink-*` | 166 | 850 · 800 · 900 · 950 + 투명도 | `bg-surface-*` · `bg-canvas` · `bg-sidebar` |
| `border-line*` · `divide-line` | 224 | `border-line` ×178 | 이름 유지, 값만 테마별 |
| `bg-white/N` · `border-white/N` | 105 / 133 | 2~11% 흰 막 | 바탕은 `bg-overlay/N`(밝은 테마에서 잉크색 막), 경계는 투명도로 나눠 `border-line` · `border-line-strong`(12.2) |
| `bg-black/N` | 18 | 모달 뒤 막 | `bg-scrim/N` |
| amber | 190 | `text-amber-300` ×95 | `text-warn` 계열 |
| rose | 150 | `text-rose-300` ×61 | `text-danger` 계열 |
| emerald(청록으로 재정의) | 75 | `text-emerald-300` ×25 | `text-ok` 계열 |
| sky · cyan · purple · indigo · red · orange | 43 | 보라는 Slack 출처 표시, 남보라는 팀장 의견, 하늘색은 진행 · 정보 | 출처 칩은 `neutral`, 팀장 의견은 `lead`, 내 AI 진행은 `personal`(12.4) |
| `text-brand*` | 111 | `text-brand-ink` ×72 | `text-accent`(밝은 테마 `#097C82`) |
| `bg-brand*` | 90 | 단색 15, 투명도 75 | 투명도형은 유지. 단색은 짝 글자가 있으면 `bg-accent-solid`(쌍 규칙), 점 · 빛은 그대로, 정보 막대는 화면 PR에서 `.meter`(12.2) |
| `border-brand*` | 85 | `/30~/50` | 모두 `border-accent-line`(투명도 유지) |
| hex 직접 기입 | 432 / 39개 파일 | LiveOffice 130, Character 97, MorningDesk 32(+임의 클래스 31), office/agents 20, NextActionWidget 13, MobileAiCommandSheet 13, AdminMonitor 12, UrgentTaskPanel 10, CostPanel 10 | 파일별 손 변환(12.3) |
| 그라데이션 클래스 | `bg-gradient-to` 31 / 14개 파일 | 단추 · 히어로 · FAB | 빛 예산 안의 것만 남김 |
| `backdrop-blur` | 14 / 11개 파일 | 툴팁 · 시트 · 말풍선 | 유리 규칙(7.3)으로 통일 |
| 효과 컴포넌트 | SpotlightCard 24 / 5개 파일, BorderBeam 14 / 4, AmbientBackdrop 10 / 2 | 홈 · 데스크 · 관제 | 7.2 빛 예산으로 재배치 |
| 떠오르는 hover | `-translate-y-*` 10 / 6개 파일, `.tile-link:hover` | 카드 · 타일 | 제거(taste · impeccable) |
| `hover:scale-` · `active:scale-` | 27 / 11개 파일 | 단추 · 카드 | 누름만 `scale(.97)`(카드 .985) |
| 맥박 점 | `live-dot` 9, `animate-pulse` 7, `animate-pulsering` 3 | 연결 표시 · 코파일럿 | 정적 LED + 실제 실행일 때만 쓸기 선 |

차트 색은 컴포넌트에 직접 들어 있다: `CostPanel.tsx`(공급자 `#338ced` · `#e76624` · `#00a888`, 바탕 `#141417`, 격자 `#1F1F23`), `AdminMonitor.tsx`(`TEAL #01B2BA`, `PERSONAL #A78BFA`, 격자 `#1F2535`, `STORE_COLORS`), `StatusBreakdown.tsx`, `AgentTelemetryPanel.tsx`, `LivePipeline.tsx`(선택 선 `#01B2BA`, 배경 `#07090f`). FullCalendar는 `index.css:126-173`에서 어두운 값으로 덮어쓴다.

### 2.3 impeccable 규칙 대조 (AI 슬롭 진단표)

impeccable `crates/foundation/src/registry.rs`의 63개 규칙 중 지금 코드에 해당할 가능성이 높은 것. 실제 판정은 PR-1(기준선) · PR-4 · PR-7에서 두 가지 검사로 한다(14.1). 소스 파일 검사(`npm run lint:impeccable`)는 TS · TSX · CSS를 정규식 엔진으로 읽어 `side-tab` · `border-accent-on-rounded` · `gradient-text` · `ai-color-palette` · `gray-on-color` · `bounce-easing` · `overused-font` · `codex-grid-background` · `broken-image`와 `design-system-*`만 판정한다(`crates/detect/src/regex_matchers.rs`, `detect_text.rs` `regex_engine_rule_ids`). `dark-glow` · `radial-halo` · `radial-spotlight-glow` · `pulsing-dot` · `kicker-above-heading` · `wide-tracking` · `low-contrast` 같은 나머지 규칙은 그린 화면을 읽는 화면 검사(`npm run shots:impeccable`, `--cdp`)에서만 판정된다.

| 규칙 id | 지금 코드 | 처리 | PR |
|---|---|---|---|
| `side-tab`, `border-accent-on-rounded` | `.page-t::before`(index.css:46), `.pick[aria-pressed]` 안쪽 왼쪽 2px(index.css:515), `.brief-changed`(index.css:467), `.ev-milestone` · `.ev-meeting` 왼쪽 3px(index.css:153,156) | 제거. 선택은 바탕(`accent-softer`) + 글자색(`fg-strong`) + 체크 아이콘으로 보이고 굵기는 바꾸지 않는다(줄 밀림 방지, Rauno 「Font weight should not change on hover or selected state」 · impeccable `hover-layout-shift`). 바뀐 줄은 줄 전체 바탕 | PR-4 |
| `dark-glow` | `--glow-teal-sm/md`, `shadow-glow*`, `.btn-primary:hover`, `.fc-day-today::before` 번짐, FAB 그림자 | 토큰 삭제. 빛은 7장의 다섯 가지 장치로만 | PR-4 |
| `radial-halo` | `--grad-surface-hero`, AmbientBackdrop 메시 | 홈 첫 패널 안 `--light-studio` 하나로 대체 | PR-4 · PR-5 |
| `radial-spotlight-glow` | SpotlightCard(5개 파일), 데스크 히어로 그라데이션 | `onClick` 있는 조작 카드에만 남김(정보 카드 3곳은 끔). 화면 검사에서 걸리면 그 요소에 `data-impeccable-ignore="radial-spotlight-glow"`(화면 검사는 소스 주석을 읽지 않는다)와 사유 주석 | PR-4 |
| `codex-grid-background` (advisory) | `blueprint-dot-grid.svg` | 삭제 | PR-4 |
| `pulsing-dot` | `live-dot`, `animate-pulse`, `animate-pulsering`, `.ai-dot` | 정적 LED. 실제 실행 중이면 쓸기 선(7.2) | PR-4 |
| `blinking-cursor` (advisory) | `.copilot-caret` | 응답이 흐르는 동안만. 끝나면 제거 | PR-4 |
| `kicker-above-heading`, `hero-eyebrow-chip` | `PageHeader`의 `eyebrow` 2곳(StatusHome · UrgentTasksPage), 시트 · 패널 · 카드의 `kicker` 36곳(14개 파일), `.eyebrow` 클래스 20곳(표 머리 · `dt` 라벨 16, 구역 위 라벨 1 등), 데스크 히어로 날짜 줄 | 제목 위 라벨을 없앤다(6.5): `eyebrow`는 지우거나 설명 줄로, `kicker`는 제목 아래 보조 줄로, `.eyebrow`는 표 머리 · `dt` 라벨로만(자간 0) | PR-4 · PR-5 |
| `wide-tracking`, `extreme-negative-tracking` | `t5` 자간 0.06em, `tracking-eyebrow`, `t1` -0.03em | 한글 라벨 자간 0, 제목 -0.01em | PR-4 |
| `ai-color-palette` | 보라 `personal` `#A78BFA`, `indigo` · `purple` 클래스, `brand-bright #22D3EE`, `#38BDF8` | 개인 AI 파랑 `#265BC5`, 시안 삭제 | PR-2 · PR-4 |
| `nested-cards`, `icon-tile-stack` | OnboardingCard 3장, `.tile` 안의 `.tile` | 체크리스트 한 줄형(10.1) | PR-5 |
| `gpt-thin-border-wide-shadow` (advisory) | `.card`의 1px 선 + 넓은 그림자 | e1 그림자(작고 아래로) | PR-3 |
| `repeating-stripes-gradient` (advisory) | 달력 · 연간 간트 병목 빗금 | **유지**. taste roster 「conflicts by texture and text」 근거로 `DESIGN.md`에 사유, 달력 감싸개에 `data-impeccable-ignore="repeating-stripes-gradient"`, CSS 줄에 사유 주석 | PR-6 |
| `low-contrast`, `tiny-text`, `undersized-ui-text` | 렌더링 페이지 검사에서만 판정 | 밝은 토큰이 4.5:1 / 3:1을 보장(5장). 9~11px 고정 크기는 이미 시험으로 금지 | PR-7 |
| `design-system-font`, `design-system-color` · `-radius` · `-font-size` (뒤 셋 advisory) | `DESIGN.md`가 생긴 뒤 판정 | PR-1에서 DESIGN.md 작성, PR-7에서 0건 목표 | PR-1 · PR-7 |
| `overused-font` | 해당 없음. 규칙 목록(`crates/foundation/src/constants.rs` `OVERUSED_FONTS`: Inter · Roboto · Open Sans · Lato · Montserrat · Arial · Helvetica · Fraunces · Instrument · Geist · Mona Sans · Plus Jakarta Sans · Space Grotesk · Recoleta)에 Pretendard · JetBrains Mono가 없고, 판정은 글꼴 목록의 첫 이름(`Pretendard Variable`)만 본다 | 예외 등록 없이 그대로. 나중에 판이 올라 목록에 들어가면 그때 `ignores add-value`로 등록 | – |

### 2.4 시험이 고정한 값

`tests/` 11개 파일이 어두운 값이나 지금 클래스 문자열을 단정한다. 밝은 테마로 가면 반드시 고쳐야 하며 [13장](#13-시험-변경표)에 단정별로 새 값을 적었다. 대표: `test_v091.py`(manifest · theme-color `#09090B`), `test_platform_1140.py`(`ok: "#01B2BA"` 등 Tailwind 문자열), `test_platform_1150.py`(`--ease-enter` 값, LivePipeline 선택 선 `#01B2BA`), `test_platform_1160.py`(SegTabs `layoutId`), `test_platform_1230.py`(`ink: "#7CEAEF"`, `#01B2BA` 임의 클래스 금지), `test_v33_copilot_desk.py`(데스크 히어로 `from-[#0B1218]/90 …` 문자열).

---

## 3. 세 스킬의 역할과 작업 흐름

### 3.1 설치 (구현하는 사람의 PC나 세션에서만)

스킬은 저장소에 넣지 않는다. 각 도구의 공식 설치 방법을 쓰고, 이 계획을 쓴 시점의 커밋을 기준으로 삼는다. 이후 스킬이 바뀌어 이 문서와 다르면 이 문서가 우선한다.

| 스킬 | 기준 커밋 | 설치 | 부르는 이름 |
|---|---|---|---|
| emil | `82d613b` (2026-12-17) | `npx skills@latest add emilkowalski/skills` 또는 Claude Code `/plugin marketplace add emilkowalski/skills` → `/plugin install emil@emilkowalski` | `/emil:review-animations`, `/emil:interrupt-ui`, `/emil:animation-performance`, `/emil:remove-animations`, `/emil:mobile-native` |
| taste | `bada7b7` (2026-12-17) | `npx skills add Leonxlnx/taste-skill --skill design-taste-frontend` 또는 `/plugin marketplace add Leonxlnx/taste-skill` → `/plugin install taste-skill@taste-skill` | `design-taste-frontend`(플러그인은 `taste-skill:` 접두사) |
| impeccable | `ba1ff6f` · v4.13.16 (2026-12-19), Apache-2.0 | 스킬: `npx impeccable install` 후 도구 재시작. CLI: PR-1이 `dashboard`의 devDependency로 `impeccable@4.13.16`을 정확한 판으로 고정하고(결정 6), 검사는 그 판을 부르는 `npm run lint:impeccable`(네트워크 · Pro 엔진을 끄는 래퍼, 14.1)과 화면 검사 `npm run shots:impeccable`로 돌린다 | `/impeccable audit` 등(Codex는 `$impeccable …`) |

주의: taste-skill의 Stop 훅(`scripts/gate.mjs --hook claude`)은 빌드를 검사 대상으로 등록(`.taste-skill/build.json`)했을 때만 브라우저로 페이지를 열고, 등록이 없으면 아무것도 하지 않고 바로 끝난다(gate.mjs 20 ~ 26행). 이 계획은 대시보드에 gate를 등록하지 않는다(검사 항목이 히어로 · 예약 막대 같은 웹사이트용이라, 14.4). impeccable의 디자인 훅은 에이전트가 고친 UI 파일을 매번 검사해 결과를 돌려주고(README 「In your agent」), 첫 편집 때 검사 엔진을 내려받을 수 있다. 이 저장소 같은 신뢰하는 로컬 프로젝트에서만 쓰고, 실제 연구 자료가 든 화면을 외부에 공유하지 않는다(taste-skill SECURITY.md와 같은 내용). 검사용 데이터는 합성 자료(`run.py --mode api --mock`)를 쓴다.

impeccable 문서(`ba1ff6f`의 README · `docs/RUNTIME-ENV.md`)가 적어 둔 네 가지를 이 저장소의 규칙으로 정한다.

- **훅은 모델 승인 밖에서 돈다.** Claude Code에 설치한 명령 훅은 모델의 명령을 거절해도 실행되고, 첫 편집 때 검사 엔진을 내려받을 수 있다(README 「Hooks run outside model approval」). 설치 과정이 디자인 훅을 물으면 자기 PC에서 훅 내용을 읽은 뒤에만 켠다. 무인 실행(예약 작업 · CI)에서는 훅을 켜지 않는다.
- **텔레메트리는 끈다.** 새 디자인을 시작할 때 스킬이 impeccable.style 목록에서 시각 방향을 받아 오고, 텔레메트리가 켜져 있으면 어떤 방향을 골랐는지 익명으로 보낸다(프로젝트 이름 · 파일 · 코드 · `PRODUCT.md`는 보내지 않는다고 적혀 있다). 연구 조직 저장소이므로 PR-1이 `.impeccable/config.json`에 `"telemetry": false`를 넣어 프로젝트 전체에서 끈다. 검사 래퍼(14.1)는 로컬 · CI 모두 `IMPECCABLE_OFFLINE=1`(모든 네트워크 요청 생략)로 돈다.
- **판을 고정한다.** `npx impeccable`이 매번 최신판을 받지 않도록 devDependency로 고정하고 잠금 파일의 무결성 값으로 확인한다. 판을 올릴 때는 PR 하나로 따로 올리고 detect 결과 차이를 PR 설명에 적는다.
- **모두 같은 규칙으로 센다.** Pro 구독으로 로그인한 PC는 다른 규칙 묶음(Pro 엔진)이 돌아 건수가 달라지고, 그 PC에 맞는 Pro 판이 아직 없으면 `--json` · `--github` 실행이 종료 코드 1로 끝난다(`docs/RUNTIME-ENV.md` 「Pro dispatch」). 그래서 래퍼 `scripts/impeccable-scan.mjs`가 `IMPECCABLE_PRO=off`로 공개 엔진만 쓴다(14.1).

### 3.2 역할 경계

세 스킬은 겹치는 기능이 있다. 사용자 지정에 따라 아래처럼 나눈다.

| 일 | 맡는 스킬 | 쓰지 않는 것 |
|---|---|---|
| 화면 구성 · 정보 위계 · 카드 깊이 · 빛을 쓸 곳 | taste (`library/styles.json` 대시보드 스타일 + `references/` 규칙) | impeccable `shape` · `bolder` · `overdrive` · `colorize` · `delight` |
| 애니메이션 여부 · 곡선 · 시간 · 중단 처리 · 성능 | emil (`emil-design-eng`, `review-animations/STANDARDS.md`, `interrupt-ui`, `animation-performance`, `improve-animations/PLAN-TEMPLATE.md`) | impeccable `animate`, taste의 모션 세부값(방향만 참고) |
| 글자 · 여백 · 색 대비 · 접근성 · 반응형 · 최종 점검 | impeccable (`detect` 63개 규칙, `audit`, `critique`, `polish`, `typeset` · `layout` 진단) | 새 디자인 생성 명령 |

충돌하면 이 순서로 정한다: ① 접근성(WCAG 2.2 AA)과 [공동 개발 기준서](../PROJECT_CONTEXT.md) ② 이 문서와 `DESIGN.md` ③ 움직임은 emil ④ 배치는 taste ⑤ impeccable은 마지막 관문(탐지 규칙). 보조 지침(Vercel · ibelick · jakubkrehel · Anthropic)은 빈 곳을 메운다.

### 3.3 PR마다 스킬을 쓰는 법

| PR | taste (방향) | emil (움직임) | impeccable (검수) |
|---|---|---|---|
| PR-1 | 없음 | 없음 | `DESIGN.md` · `PRODUCT.md` 반영(이 문서의 초안을 옮김). `/impeccable document`로 사이드카 `dashboard/.impeccable/design.json`을 만들어 커밋. `npm --prefix dashboard run lint:impeccable -- --json > /tmp/impeccable-before.json`으로 기준선 기록(커밋하지 않음, PR 설명에 건수만) |
| PR-2 | 없음 | 없음 | detect 건수가 늘지 않았는지(설명란에 전후 건수) |
| PR-3 | `references/effects-usage`의 밝은 팔레트 규칙(바탕은 평평하게, 장은 패널 안에) | 없음 | 화면 검사 `npm --prefix dashboard run shots:impeccable -- --theme light`(캡처 리그가 합성 응답으로 화면을 다 그린 뒤 `--cdp`로 붙여 검사, 14.1)로 `low-contrast` · `tiny-text` · `undersized-ui-text` |
| PR-4 | `motion.md`(hover는 색 · 채움만, 떠오르지 않음), `effects-usage`(한 화면 한 포인터 효과, 프롬프트에만 edge-glow) | 8장의 계획서 M-01 ~ M-10 · M-13 ~ M-15를 그대로 실행 → `/emil:review-animations`로 변경분 검토 → `/emil:interrupt-ui`로 연타 · 중간 취소 확인 | 파일 검사(`lint:impeccable`)와 화면 검사(`shots:impeccable`)의 슬롭 규칙 0건(예외는 요소의 `data-impeccable-ignore`와 사유, 11.4 수용 기준) |
| PR-5 · PR-6 | 화면마다 10장의 스타일과 opening · turn · phone 규칙 적용, `cards.md`(두 단계까지, 포인트 색은 조각마다 한 번) | 화면별 새 동작은 8.2 표의 빈도 기준으로만 | 화면마다 `/impeccable critique`(캡처 첨부) → 지적 사항을 PR 설명에 표로 |
| PR-7 | 전체 캡처로 일관성 검토 | `/emil:review-animations` 전체 1회 | `/impeccable audit`(접근성 · 성능 · 반응형) + `/impeccable polish` + detect CI 차단 전환 |

### 3.4 보조 지침에서 가져온 규칙

| 출처 | 가져온 규칙 | 적용 위치 |
|---|---|---|
| Vercel web-interface-guidelines `command.md` | `transition: all` 금지, `transform` · `opacity`만 애니메이션, `color-scheme`과 `theme-color`를 바탕색과 맞춤, `tabular-nums`, `Intl` 날짜 숫자, 초점은 `:focus-visible` | 5.4, 8.3, 10.14 |
| ibelick `baseline-ui` | 요청 없으면 그라데이션 금지, 보라 · 다색 그라데이션 금지, glow를 주 신호로 쓰지 않음, 한 화면 포인트 색 하나, 상호작용 피드백 200ms 이하, 화면 밖 반복 애니메이션 정지, 큰 blur 면을 애니메이션하지 않음, z-index 고정 단계, `text-balance` · `text-pretty`, `h-dvh` | 4.3, 7.3, 8.1, 9.1 |
| jakubkrehel `better-ui` | 동심원 반경(바깥 = 안쪽 + 여백), 밝은 그림자 3겹(고리 · 들림 · 주변광), 강제 색 모드용 투명 테두리, 아이콘 광학 여백 -2px | 5.6, 9.2 |
| anthropics `frontend-design` | AI 기본값 신호(크림 + 테라코타, 거의 검정 + 형광 포인트, 같은 모양 카드에 같은 그림자, 대문자 머리글, 가운뎃점 메타 줄, 「단어 — 조각」 제목, 작은 고정폭 라벨, 끝에 붙인 화살표), 「대담함은 한 곳에」 | 2.3, 4.3, 6.4 |
| raunofreiberg `interfaces` (81f523a) | 선택 · hover에서 글자 굵기를 바꾸지 않음(줄 밀림), 장식 빛 · 그라데이션은 `pointer-events: none`, 목록 항목 사이 죽은 영역 없이 안쪽 여백으로, 라벨을 누르면 입력에 초점 | 2.3, 7.1, 9.2 |
| dataviz 검증기 | 범주색 검증(색각 이상 ΔE ≥ 8, 정상 시각 ≥ 15, 대비), 상태색은 색만으로 쓰지 않음 | 5.3, 9.13 |

---

## 4. 디자인 방향: Optical Bench

### 4.1 북극성

> **흰 실험대 위에서 빛이 일한다.** 바탕은 조용하고 정확하다. 빛(청록)은 지금 일이 일어나는 곳에만 켜진다. 사람이 판단할 것은 글자와 배치로 앞에 나오고, 장식은 뒤로 빠진다.

taste 원칙 「대담함은 한 곳에」(Anthropic frontend-design도 같은 말)를 따라 대담한 곳을 하나로 정했다: **현황 홈 첫 패널의 스튜디오 조명 + AI 지시 입력의 가장자리 빛**. 나머지 화면은 이 빛을 아껴 쓴다.

### 4.2 일곱 가지 원칙

| # | 원칙 | 구체 규칙 | 근거 |
|---|---|---|---|
| P1 | 바탕은 조용히 | 페이지 바탕은 `canvas` 한 색. 메시 · 격자 · 노이즈 · 페이지 그라데이션 없음. 패널은 흰색 + 1px 선 + e1 그림자 | taste effects-usage 「keep page flat」, impeccable `radial-halo` · `codex-grid-background` |
| P2 | 청록은 한 가지, 단계마다 역할 | 500은 빛 전용, 600은 그래픽(초점 · 아이콘 · 차트 · 탭 밑줄), 700은 글자와 주 단추 채움, 800 · 900은 옅은 바탕 위 글자, 25 · 50 · 100은 옅은 바탕 | WCAG 1.4.3 · 1.4.11, ibelick 「accent 하나」 |
| P3 | 빛은 상태다 | 쓸기 선 · 테두리 광선은 실제 실행 중인 AI에만. 포인터 광원은 눌러서 이동하는 조작 카드에만. LED는 정적 고리 | impeccable `pulsing-dot` · `dark-glow`, taste 「one pointer effect per page」 |
| P4 | 유리는 떠 있는 것에만 | 상단 바(스크롤했을 때), 모바일 하단 메뉴, 시트, 팝오버 · 메뉴, 명령창 · 코파일럿, 토스트, 비서 버튼. 사이드바 · 카드 · 표 · 본문 패널은 불투명 | Apple 머티리얼 관례, ibelick 「큰 blur 면을 애니메이션하지 않음」 |
| P5 | 깊이는 위에서 오는 빛 | 그림자는 항상 아래로, 잉크색(17 25 34) 작은 값. 색 번짐 · 중심 정렬 그림자 금지 | jakubkrehel better-ui 그림자 3겹, impeccable `dark-glow` |
| P6 | 위계는 글자로 | 크기 6단계 + 굵기 + 글자색 5단. 머리글(kicker) · 대문자 라벨 · 넓은 자간 · 제목 옆 막대 없음 | impeccable `kicker-above-heading` · `side-tab` · `wide-tracking` |
| P7 | 움직임은 피드백 | 하루 수십 번 쓰는 동작(메뉴 이동, 탭, 행 hover, Ctrl K)은 움직이지 않거나 150ms 이하. hover는 색만, 누름은 `scale(.97)` | emil 빈도 표, taste motion.md 「nothing lifts」 |

### 4.3 빛 예산 (한 화면에서 쓸 수 있는 빛)

| 장치 | 어디에 | 한 화면 최대 | 어디에는 안 됨 |
|---|---|---|---|
| 스튜디오 조명 `--light-studio` | 현황 홈(데스크 · 팀 현황) 첫 패널 안, 로그인 화면 | 1 | 페이지 바탕, 다른 카드 |
| 가장자리 빛 edge-glow | AI 지시 입력(데스크 프롬프트, 코파일럿 입력, 모바일 지시 시트) — 초점이 있거나 AI가 응답 중일 때만 | 1 | 일반 입력, 검색창 |
| 포인터 광원 | 카드 전체를 눌러 이동하는 조작 카드(`SpotlightCard`에 `onClick`이 있을 때: 데스크의 참여 과제 GPS 카드, 팀 현황의 KPI 칸) | 한 종류(그 화면의 조작 카드들) | 정보 카드, 안에 단추가 여럿 있는 카드(집중 TASK), 표 행, 사이드바 |
| 쓸기 선 sweep | 실제로 실행 중인 AI 작업 한 줄마다(진행 막대 자리) | 실행 중인 수만큼 | 대기 · 완료 · 실패 |
| 테두리 광선 beam | 실행 중인 AI 작업을 묶은 카드 하나 | 1 | 장식, 빈 상태 |
| LED | 상태 점(연결 · 실행 · 병목 · 오류 · 개인 AI) | 제한 없음(정적) | 깜빡임 |
| 유리 | 4.2 P4의 떠 있는 층 | 떠 있는 층 수만큼 | 고정된 면 |

이 표는 `DESIGN.md`의 「Elevation & Depth」 절에 그대로 들어간다. 리뷰어는 화면마다 이 표를 대조한다.

### 4.4 하지 말 것 (DESIGN.md Don'ts에 그대로)

- 보라 · 남보라 · 시안 포인트, 다색 그라데이션, 그라데이션 글자, 그라데이션 주 단추.
- 페이지 전체 배경 그림(메시 · 격자 · 노이즈 · 방사형 후광).
- 카드 안의 카드 안의 카드(세 단계). 같은 모양 카드 세 장을 나란히 놓은 안내 카드.
- 둥근 카드 한쪽만 굵은 색 선(왼쪽 막대), 제목 옆 세로 막대.
- 제목 위 작은 머리글, 대문자 · 넓은 자간 라벨, 작은 고정폭 글꼴 라벨(코드 · ID · 파일 이름 제외).
- hover 때 떠오르기(`translateY`), 확대(`scale` > 1), 밝기 필터(`brightness`).
- 실행 중이 아닌데 깜빡이거나 도는 표시.
- 숫자 굴리기(count-up), 페이지 들어올 때 차례로 나타나기(stagger).
- 색만으로 상태 표시(항상 아이콘 + 글자).
- `#01B2BA` 글자, `#01B2BA` 바탕 위 흰 글자(2.6:1).

---

## 5. 디자인 토큰

토큰은 모두 CSS 변수(`--c-*`는 공백으로 구분한 RGB 숫자)로 두고 Tailwind는 `rgb(var(--c-x) / <alpha-value>)`로 읽는다. 그래서 `bg-surface/80`처럼 투명도 클래스가 그대로 동작한다. 원본은 [theme-tokens.css](design/light/theme-tokens.css)이며 PR-1에서 `dashboard/src/styles/design-tokens.css`로 옮긴다.

테마는 `<html data-theme="light|dark">`로 고른다. PR-1 ~ PR-6 동안 기본은 `dark`, PR-7에서 `light`로 바꾼다. 「어두운」 열은 지금 화면과 같은 값이라 PR-1 · PR-2 동안 화면이 바뀌지 않는다.

### 5.1 표면과 선

| 토큰 | 밝은 | 어두운(지금 값) | 쓰는 곳 |
|---|---|---|---|
| `canvas` | `#F5F8FA` | `#07090F` (ink-950) | 페이지 바탕 |
| `sidebar` | `#F0F4F7` | `#0B0E17` (ink-900) | 사이드바(불투명) |
| `surface` | `#FFFFFF` | `#101420` (ink-850) | 패널 · 카드 · 모달 · 서랍 |
| `surface-subtle` | `#F2F5F8` | `#161B2B` (ink-800) | 카드 안 묶음, 표 머리 띠 |
| `surface-sunken` | `#EFF2F6` | `#07090F` | 분할 선택 트랙, 진행 막대 바탕, 코드 · 메모 우물 |
| `surface-raised` | `#FFFFFF` | `#1D2438` (ink-700) | 분할 선택의 선택 알약, 사이드바 활성 메뉴 |
| `surface-hover` | `#EBEFF3` | `#161B2B` | 행 · 메뉴 hover |
| `surface-press` | `#E2E7EB` | `#1A2032` | 누름 |
| `line` | `#E0E5EA` (1.27:1) | `#1F2535` | 장식 구분선 |
| `line-strong` | `#D2D8DF` (1.44:1) | `#343C50` | 표 머리 아래, 보조 단추 테두리 |
| `line-inspect` | `#CBD2D9` | `#2A3142` | 검사 패널 경계 |
| `line-control` | `#848D97` (흰 3.37 · canvas 3.16 · subtle 3.08 · sidebar 3.04) | `#6B7080` | 입력 · 선택 · 체크박스 테두리(WCAG 1.4.11) |
| `overlay` | `17 25 34` | `255 255 255` | `bg-overlay/[0.04]` 같은 막. 밝은 테마에서 잉크색 |
| `scrim` | `17 25 34` (28% + blur 2px) | `0 0 0` | 모달 · 시트 뒤 |

### 5.2 글자색

| 토큰 | 밝은 (흰 / canvas 대비) | 어두운 | 쓰는 곳 |
|---|---|---|---|
| `fg-strong` | `#111922` (17.7 / 16.6) | `#F8FAFC` | 제목, 핵심 수치, 선택된 메뉴 |
| `fg` | `#262E39` (13.7 / 12.9) | `#E2E8F0` | 본문 |
| `fg-secondary` | `#3B434E` (10.0 / 9.4) | `#CBD5E1` | 보조 본문, 표 값 |
| `fg-muted` | `#5C646F` (6.0 / 5.6) | `#A7B1C2` | 설명, 메타, 비활성 탭 |
| `fg-subtle` | `#646D78` (5.25 / 4.92, sidebar 4.75) | `#8C97AA` | 13px 이상 라벨 · 표 머리 · 자리표시 글자 |
| `fg-disabled` | `#9FA5AD` (2.5, 비활성 예외) | `#5B6577` | 비활성 조작 |
| `fg-on-accent` | `#FFFFFF` | `#041416` | 주 단추 글자 |

### 5.3 청록(accent)과 상태색

청록은 숫자 단계 대신 **역할 이름**으로 쓴다. 숫자 단계(25 ~ 900)는 `theme-tokens.css`에서 정의한다. TSX의 클래스는 역할 이름만 쓰고(design-lint L01이 `accent-[숫자]` 클래스를 잡는다), 숫자 단계는 공용 CSS(빛 장치 7장, 진행 막대 9.18, 달력 9.13, 글자 선택 같은 `index.css` · `light.css` 규칙)와 차트(5.5)에서만 `rgb(var(--c-accent-600))`처럼 쓴다.

| 역할 토큰 | 밝은 | 어두운 | 쓰는 곳 |
|---|---|---|---|
| `accent` | `#097C82` (700, 흰 4.98) | `#7CEAEF` (지금 brand-ink) | 링크 글자, 활성 탭 글자 등 청록 글자 |
| `accent-strong` | `#04666B` (800, 흰 6.74) | `#CFF4F6` | 옅은 청록 바탕 위 글자(칩) |
| `accent-icon` | `#0C959C` (600, 흰 3.62) | `#01B2BA` | 청록 아이콘, 차트 팀 계열 |
| `accent-line` | `#0C959C` (600) | `#01B2BA` | 정보를 가진 청록 경계(선택된 칩 · 흐름도 선택 선 · 탭 밑줄) |
| `accent-solid` | `#097C82` (700) | `#01B2BA` | 주 단추 채움(흰 글자 4.98) |
| `accent-solid-hover` | `#04666B` (800) | `#2CC3CA` | 주 단추 hover · 누름 |
| `accent-soft` | `#E5F8F9` (50) | `#0E2A36` | 선택 · 정상 옅은 바탕, 방금 바뀐 줄 |
| `accent-softer` | `#F2FBFC` (25) | `#0F1E29` | 선택 행, 오늘 칸 |
| `accent-led` | `#01B2BA` (500) | `#01B2BA` | LED · 쓸기 선 · 광원. **정보 글자 · 경계에 쓰지 않는다** |
| `brand` | `1 178 186` | 같음 | `bg-brand/10` 같은 기존 투명 청록 막(흰 바탕 위에서도 옅은 청록이 됨) |
| `focus` | `#0C959C` | `#01B2BA` | 초점 고리 2px + 간격 2px |

상태색은 글자(DEFAULT) · 아이콘 · LED(빛 전용) · 옅은 바탕 네 가지로 나눈다. 칩은 「옅은 바탕 + 글자색 + 아이콘」이다.

| 상태 | 글자 (흰 대비) | 아이콘 | LED | 옅은 바탕 | 칩 대비 | 어두운 글자 · 아이콘 |
|---|---|---|---|---|---|---|
| `ok` 정상 · 완료 | `#097C82` (4.98) | `#0C959C` | `#01B2BA` | `#E5F8F9` | 6.13(`accent-strong` 글자) | `#5CD3D8` · `#01B2BA` |
| `run` 실행 중 | `#417429` (5.59) | `#559338` | `#74B955` | `#ECFAE7` | 5.17 | `#73B956` · `#73B956` |
| `warn` 병목 · 지연 | `#7E4F02` (6.99) | `#BB7704` (모든 표면에서 3.25 이상) | `#F59E0A` | `#FFF5EA` | 6.49 | `#FCD34D` · `#F59E0B` |
| `danger` 오류 · 실패 | `#AF302A` (6.40) | `#D03D35` | `#E94F45` | `#FFF2F0` | 5.86 | `#FDA4AF` · `#E94F45` |
| `personal` 내 AI(개인 구독) | `#265BC5` (6.20) | `#447BE4` | `#447BE4` | `#F1F6FE` | 5.72 | `#A78BFA` · `#A78BFA` |

- 개인 AI를 보라에서 파랑으로 바꾸는 이유: 보라는 impeccable `ai-color-palette` 신호이고, 밝은 바탕에서 차트의 팀(청록 600) 계열과 구분해야 한다. dataviz 검증기로 `#0C959C` 대 `#265BC5`를 계산하면 색각 이상 ΔE 17.9, 정상 시각 19.0, 대비 3:1 이상으로 모두 통과한다. 다른 후보는 탈락했다: `#3586E6`(정상 시각 13.4 < 15), `#C04688`(색각 이상 3.5), `#D16022`(통과했지만 병목 주황과 의미가 겹침).
- 어두운 열은 지금 가장 많이 쓰는 클래스의 값이다(경고 글자 `text-amber-300` 96곳, 오류 글자 `text-rose-300` 63곳, 정상 글자 `text-emerald-300` 25곳 — `emerald`는 1.14.0부터 청록 단계로 덮어쓴 이름). PR-2가 다른 클래스를 이 값으로 모으므로 어두운 화면에서 글자색이 조금 바뀌는 곳이 생기고, 그 목록은 PR-2 캡처 차이 보고에 적는다.
- **팀장 표시 `lead`**: 과제 계획의 팀장 의견은 12/17 팀장 요청(「팀장 색」, 3.5.0 「은은한 남색」)을 이어받아 EASYTEM 브랜드 남색으로 둔다. 글자 `lead` `#211554`(흰 16.2:1), 옅은 바탕 `lead-tint` `#F3F1FA`, 칩 테두리 `lead-line` `#C9C4E0`. 어두운 판은 지금 값(글자 `#E0E7FF` · 테두리 `#A5B4FC` · 바탕 `#171B2A`). 남색은 색만으로 쓰지 않고 「팀장」 칩 글자와 함께 쓴다. 다른 화면에는 쓰지 않는다(포인트 색은 청록 하나).
- 상태색끼리는 색만으로 구분되지 않는다(검증기: 병목 주황 대 실행 초록 색각 이상 ΔE 1.9). 그래서 **상태는 언제나 아이콘 + 글자**(`StatusMark`)로 쓰고, LED 점만 단독으로 쓸 때는 `aria-label`과 툴팁 글자를 둔다.

### 5.4 Tailwind 설정 모양 (PR-1)

```js
// dashboard/tailwind.config.js (PR-1 목표 모양, 발췌)
const v = (name) => `rgb(var(--c-${name}) / <alpha-value>)`;
export default {
  darkMode: ["selector", '[data-theme="dark"]'], // dark: 변형은 지금 0곳. 남겨 두기만 한다
  theme: { extend: {
    colors: {
      canvas: v("canvas"), sidebar: v("sidebar"),
      surface: { DEFAULT: v("surface"), subtle: v("surface-subtle"), sunken: v("surface-sunken"),
                 raised: v("surface-raised"), hover: v("surface-hover"), press: v("surface-press") },
      line: { DEFAULT: v("line"), strong: v("line-strong"), inspect: v("line-inspect") },
      "line-control": v("line-control"),
      fg: { DEFAULT: v("fg"), strong: v("fg-strong"), secondary: v("fg-secondary"), muted: v("fg-muted"),
            subtle: v("fg-subtle"), disabled: v("fg-disabled"), "on-accent": v("fg-on-accent") },
      accent: { DEFAULT: v("accent"), strong: v("accent-strong"), icon: v("accent-icon"), line: v("accent-line"),
                solid: v("accent-solid"), "solid-hover": v("accent-solid-hover"), soft: v("accent-soft"),
                softer: v("accent-softer"), led: v("accent-led") },
      ok: { DEFAULT: v("ok"), icon: v("ok-icon"), led: v("ok-led"), tint: v("ok-tint") },
      run: { DEFAULT: v("run"), icon: v("run-icon"), led: v("run-led"), tint: v("run-tint") },
      warn: { DEFAULT: v("warn"), icon: v("warn-icon"), led: v("warn-led"), tint: v("warn-tint") },
      danger: { DEFAULT: v("danger"), icon: v("danger-icon"), led: v("danger-led"), tint: v("danger-tint") },
      personal: { DEFAULT: v("personal"), icon: v("personal-icon"), led: v("personal-led"), tint: v("personal-tint") },
      lead: { DEFAULT: v("lead"), line: v("lead-line"), tint: v("lead-tint") }, // 팀장 의견 표시(5.3 끝)
      overlay: v("overlay"), scrim: v("scrim"), focus: v("focus"),
      brand: { DEFAULT: v("brand"), dark: "#007C83", navy: "#211554", red: "#E94F45", green: "#73B956" },
      // 이행 기간에만 남김(PR-7에서 삭제): ink · zinc(slate 재정의) · emerald(청록 재정의) · brand.ink · brand-bright · st · seg
    },
    boxShadow: { e1: "var(--shadow-e1)", e2: "var(--shadow-e2)", e3: "var(--shadow-e3)", e4: "var(--shadow-e4)",
                 "raised-pill": "var(--shadow-raised-pill)", inset: "var(--shadow-inset)", "glass-edge": "var(--glass-edge)" },
    zIndex: { sticky: "10", sidebar: "20", dock: "40", fab: "50", scrim: "60", modal: "70", popover: "80", toast: "90" },
  } },
};
```

- `fontSize` · `fontFamily`는 6장 값으로 바꾼다(키 이름 `t1` ~ `t5` · `t6-kpi`는 유지해 시험과 호출부를 덜 흔든다).
- `transitionDuration` · `transitionTimingFunction`은 PR-4(M-05)에서 8.1 값으로 바꾼다. 옛 이름(`tap` · `state` · `enter` · `fill` · `expand` · `drawer` · `done`)은 같은 PR에서 호출부를 새 이름으로 바꾼 뒤 지운다. PR-1에서는 건드리지 않는다.

### 5.5 차트 색

| 토큰 | 밝은 | 어두운 | 쓰는 곳 |
|---|---|---|---|
| `--chart-1` | `#257DE0` | `#338CED` | 공급자 1 (Claude) |
| `--chart-2` | `#F47230` | `#E76624` | 공급자 2 (Gemini) |
| `--chart-3` | `#00B894` | `#00A888` | 공급자 3 (OpenAI) |
| `--chart-team` | `#0C959C` | `#01B2BA` | 팀 공용 계열 |
| `--chart-personal` | `#265BC5` | `#A78BFA` | 개인 구독 계열 |
| `--chart-4cat-1` ~ `-4` | `#0C959C` · `#F47230` · `#257DE0` · `#F2A600` | 지금 `STORE_COLORS`(`#01B2BA` · `#A78BFA` · `#F59E0B` · `#73B956`) | 4범주 쌓기(관제 저장소 등), 변수 네 개 |
| `--chart-grid` | `#EBEFF3` | `#1F2535` | 격자 |
| `--chart-axis` | `#D2D8DF` | `#343C50` | 축선 |
| `--chart-baseline` | `#848D97` | 지금 값 | 0 기준선 |
| `--chart-tick` | `#646D78` | `#A7B1C2` | 눈금 글자(Pretendard, 고정폭 아님) |

- 공급자 3색은 흰 바탕 검증에서 색각 이상 ΔE 12.6, 정상 시각 23.0으로 통과했다. 주황(2.88:1) · 초록(2.54:1)은 대비 경고가 있으므로 **범례 + 직접 표기 + 「표로 보기」**를 반드시 같이 둔다(dataviz 규칙).
- 4범주 순서 `#0C959C, #F47230, #257DE0, #F2A600`은 인접 쌍 검증 통과. 지금 관제의 보라(`#A78BFA`)는 쓰지 않는다.
- Recharts에는 `stroke="var(--chart-grid)"`처럼 CSS 변수 문자열을 그대로 넘긴다(Chromium에서 SVG 속성의 `var()` 해석을 확인함). 테마가 바뀌면 다시 그릴 필요가 없다.

### 5.6 그림자 · 반경 · 간격 · 층

| 토큰 | 밝은 | 어두운(지금) | 쓰는 곳 |
|---|---|---|---|
| `--shadow-e1` | `0 1px 2px 0 rgb(17 25 34 / .05)` | `--edge-highlight, --shadow-card` | 패널 · 카드 |
| `--shadow-e2` | `0 1px 2px 0 rgb(17 25 34 / .06), 0 4px 12px -4px rgb(17 25 34 / .10)` | `--shadow-card` | hover 카드, 메뉴 |
| `--shadow-e3` | `0 0 0 1px rgb(17 25 34 / .06), 0 2px 4px -1px rgb(17 25 34 / .06), 0 12px 28px -6px rgb(17 25 34 / .16)` | `boxShadow.float` | 팝오버 · 토스트 · 떠 있는 버튼 |
| `--shadow-e4` | `0 0 0 1px rgb(17 25 34 / .06), 0 4px 8px -2px rgb(17 25 34 / .08), 0 28px 56px -12px rgb(17 25 34 / .28)` | `--shadow-modal` | 모달 · 시트 · 서랍 |
| `--shadow-raised-pill` | `0 1px 2px 0 rgb(17 25 34 / .08), 0 0 0 1px rgb(17 25 34 / .04)` | `--edge-highlight` | 분할 선택 알약, 활성 메뉴 |
| `--shadow-inset` | `inset 0 1px 2px 0 rgb(17 25 34 / .06)` | 없음 | 우물 |
| 반경 | 구역 16 · 카드 12 · 컨트롤 8 · 칩 6 (지금과 같음) | 같음 | 동심원: 바깥 = 안쪽 + 여백 |
| 간격 | 4px 단위. 패널 안 20(모바일 16), 카드 사이 16 · 20, 페이지 좌우 28(모바일 16) | 같음 | `page-wrap` 유지 |
| 층(z) | sticky 10 · sidebar 20 · dock 40 · fab 50 · scrim 60 · modal 70 · popover 80 · toast 90 | 지금 `z-[60]` · `z-[65]` · `z-[79]` 등 | PR-4에서 치환 |

- 그림자를 쓰는 면은 강제 색 모드(Windows 고대비)에서도 경계가 보이도록 `border: 1px solid transparent`를 함께 둔다(jakubkrehel better-ui).
- 색 번짐 그림자(`--glow-teal-sm` · `--glow-teal-md` · `--glow-danger-sm` · `shadow-glow*`)는 PR-4에서 삭제한다.

---


## 6. 글자

### 6.1 글꼴은 두 가지만

| 글꼴 | 쓰는 곳 | 쓰지 않는 곳 |
|---|---|---|
| Pretendard Variable (지금 번들 그대로, `pretendard` 1.3.9) | 모든 글자와 **모든 숫자**(KPI · 표 · 차트 눈금 · 비용 · 시각) | 없음 |
| JetBrains Mono Variable (지금 번들 그대로) | 코드 조각, 과제 코드(`EZ-…`), 커밋 해시, 파일 이름, 토큰 수 같은 기계 식별자 | KPI 숫자, 표의 금액 · 건수, 차트 눈금, 툴팁 합계, 날짜 · 시각 |

- 지금 `font-mono`는 15개 파일 50곳이다. `.metric` · `.kpi-num`(index.css:59, 67)과 `CostPanel`의 눈금(`TICK.fontFamily`)이 숫자를 고정폭 글꼴로 그린다. 밝은 화면에서는 고정폭 숫자가 「터미널」 인상을 주고 Pretendard와 높이가 달라 줄이 흔들린다. 숫자는 Pretendard의 표 숫자(`tnum`)로 자릿수를 맞춘다.
- `fontFamily`는 지금 값을 유지한다(`sans`: Pretendard Variable → Pretendard → Malgun Gothic → Apple SD Gothic Neo → system-ui). impeccable `overused-font` 규칙의 목록(Inter · Roboto · Geist 등 15개, 2.3)에 Pretendard는 없으므로 예외 등록이 필요 없다. Pretendard는 1.6.1에서 승인된 글꼴이고 한글 대시보드에서 가장 널리 쓰이는 본문 글꼴이다.

### 6.2 크기 단계

기준 글자 크기는 지금처럼 `html { font-size: 15px }`, 큰 글자 모드 `17px`(`data-font="large"`)이다. 모든 값은 rem이라 큰 글자 모드에서 같은 비율로 커진다. Tailwind 키 이름은 지금 것(`t1` ~ `t5`, `t4-sub`, `t6-kpi`)을 유지해 호출부와 시험을 덜 흔든다.

| 키 | 지금 | 바꾼 뒤 (15px 기준) | 굵기 | 줄 높이 | 자간 | 쓰는 곳 |
|---|---|---|---|---|---|---|
| `t1` | 1.8667rem(28) · 700 · -0.03em | **1.6rem (24px)** | 700 | 1.35 | -0.01em | 페이지 제목 하나 |
| `t2` | 1.2667rem(19) · 700 · -0.02em | **1.3333rem (20px)** | 650 | 1.4 | -0.005em | 구역 제목, 모달 제목 |
| `t3` | 1.0333rem(15.5) · 600 | **1.1333rem (17px)** | 600 | 1.45 | 0 | 카드 제목, 큰 목록 항목 |
| `t4` | 1rem(15) | 1rem (15px) | 400 | 1.65 | -0.005em(본문 기본) | 본문 |
| `t4-sub` | 0.9333rem(14) | 0.9333rem (14px) | 400 | 1.55 | 0 | 표 본문, 보조 목록, 버튼 |
| `t5` | 0.8667rem(13) · 600 · **0.06em** | 0.8667rem (13px) | 500 (묶음 라벨은 600) | 1.5 | **0** | 메타 줄, 표 머리, 묶음 라벨 |
| `t6-kpi` | 2.2667rem(34) · 700 · Mono | **2rem (30px)** · Pretendard | 650 | 1.1 | -0.01em | KPI 숫자(모바일 1.6rem) |
| `meta` | 0.8rem(12) | 0.8rem (12px) | 500 | 1.4 | 0 | 개수 배지, 단축키 표시만 |

- 한 화면의 제목 단계는 세 개를 넘기지 않는다(t1 → t2 → t3). impeccable `flat-type-hierarchy`(단계 차이가 작음)와 `oversized-h1`을 같이 피하는 값이다. 24 → 20 → 17 → 15는 1.2배 안팎의 비율이다.
- `tracking-heading`(rdax-theme.json `letterSpacing.heading` -0.02em)이 `.card-h` · `.sec-h` · `.page-t` · h1~h3에 `@apply`로 붙어 있다(index.css:35). 이 값이 단계별 자간을 덮어쓰므로 **-0.01em으로 바꾸고**, `t1` ~ `t3`의 자간이 이기도록 `@apply` 순서를 `tracking-heading` → `text-t*`로 둔다. `letterSpacing.display`(-0.03em)는 쓰지 않는다(impeccable `extreme-negative-tracking`).
- 650 굵기는 Pretendard Variable에서 그대로 나온다. 정적 Pretendard로 대체되면 600으로 그려져도 위계가 유지된다.
- 12px(`meta`)는 개수 배지와 단축키에만 쓴다. 문장 · 라벨 · 표 글자는 13px 이상(impeccable `tiny-text` · `undersized-ui-text`). 지금 검사(test_v33 · test_v3_phase3)가 막는 `text-[9px]` ~ `text-[11px]` 금지는 유지한다.

### 6.3 한국어 줄바꿈과 줄 길이

지금 규칙(index.css:14 ~ 19)을 유지한다. `body { word-break: keep-all; overflow-wrap: anywhere; }`, `h1, h2, h3 { text-wrap: balance; }`, `p, li, dd { text-wrap: pretty; }`.

추가한다.

- 긴 글(과제 대화 답, 제안서 미리보기, 리서치 요약, 코파일럿 답)에는 지금 `.readable { max-width: 34em }`(index.css:89, 1.15.0 실측 한 줄 35~45자)을 빠짐없이 붙인다. 마크다운 산출물의 `max-width: 70ch`(index.css:110)는 유지한다. impeccable `line-length`가 넓은 화면의 긴 줄을 잡는다. 표와 폼은 이 제한을 받지 않는다.
- 버튼 · 칩 · 탭 · 표 머리는 `white-space: nowrap`, 칸이 좁으면 말줄임과 지금의 전역 말줄임 툴팁(main.tsx)을 쓴다. 두 줄로 꺾인 버튼은 만들지 않는다.
- `text-align: justify` 금지(impeccable `justified-text`).
- 제목 끝 한 글자 걸림(`straggler`)은 `text-wrap: balance`로 막는다. 카드 제목처럼 1줄 말줄임인 곳은 `truncate`.

### 6.4 숫자 · 단위 · 날짜

- 숫자가 세로로 나란히 있는 곳(표, KPI, 비용, 시간)은 `tabular-nums`. 전역 `font-feature-settings: "tnum" 0`(index.css:14)은 본문 숫자를 비례폭으로 두는 지금 규칙이라 유지한다.
- 단위는 숫자 뒤 반 칸 작게, 한 단계 옅게: `<span class="kpi">12</span><span class="kpi-unit">건</span>` → `.kpi-unit { font-size: 0.5em; font-weight: 500; color: fg-muted; margin-left: 0.15em; }`. 금액 기호는 앞(`$3.8`), 소수는 의미 있는 자리까지만.
- 날짜는 `12월 21일 (월)`, 시각은 24시간 `14:05`, 서울 시각(지금 `fmtTime` KST 고정 유지). 상대 시각(「3분 전」)은 1시간 안쪽에서만, 그 뒤로는 시각.
- 기한 표기는 `D-3` · `D+0` · `D+2`(초과)로 통일하고 초과(`D+n`)는 danger 글자 + 아이콘.

### 6.5 라벨과 장식 글자

- **제목 위 작은 라벨 제거.** 제목 위에 회색 작은 글자를 한 줄 더 얹는 구성은 impeccable `kicker-above-heading` · `hero-eyebrow-chip`이 잡는 슬롭 신호다. 대상과 처리:
  - `PageHeader`의 `eyebrow` 속성(ui.tsx:72): 사용처 `StatusHome.tsx:231` 「선행연구팀 AX · 오늘」, `UrgentTasksPage.tsx:19` 「Slack #긴급업무 실시간 양방향 동기화」. 앞의 것은 지우고, 뒤의 것은 설명 줄(`page-d`) 끝으로 옮긴다. 사용처가 두 곳뿐이라 PR-4에서 속성까지 없앤다.
  - 내 업무 데스크 히어로의 「{날짜} · 내 업무 데스크」 줄(MorningDesk.tsx:136, `tracking-wide text-brand-ink`): 날짜를 제목 아래 메타 줄로 옮긴다(10.1).
  - 시트 · 상세 패널 · 카드의 `kicker` 속성(MobileBottomSheet 6 · MobileStatusHome 5 · MobileTactileCard 4 · AdaptiveInspector 4 · ProjectWorkspace 3 · DecisionDeck 2 등 14개 파일 36곳): 속성 이름은 그대로 두고 **제목 아래 보조 줄**(`t5 fg-muted`)로 그리는 위치만 바꾼다. 내용(과제 이름 · 날짜 · 「3 / 7」)은 쓸모 있는 맥락이라 남긴다.
  - `AdminMonitor.tsx:640` 「Engine 2.6 관제」 같은 구역 위 라벨: 지운다(제목이 이미 말한다).
  - `.eyebrow` 클래스(20곳: 표 머리 `th` 13 · `dt` 3 · 사이드바 묶음 이름 1 · 인라인 라벨 1 · `PageHeader` 안 1 · 구역 위 1)는 표 머리 · `dt` · 묶음 이름 라벨로만 남기고 규칙을 `.eyebrow { @apply text-t5 font-medium text-fg-subtle; }`(지금 `font-semibold`, 자간은 `t5`의 0을 따름)로 바꾼다. `PageHeader` 안 1곳은 속성과 함께, 구역 위 1곳(`AdminMonitor.tsx:640`)은 위 항목대로 지운다.
- `uppercase` 3곳, `tracking-wide` · `tracking-wider` · `tracking-widest` 4곳(MyAiConnectionPage:32, 648 · MorningDesk:136 · MobileStatusHome:306)은 지운다.
- 묶음 라벨(사이드바 「진행 중 과제」, 표 위 구분)은 `t5` 600 · `fg-muted` · 자간 0. 대문자 · 넓은 자간 금지(`all-caps-body`, `wide-tracking`).
- 가운뎃점(·)은 한 줄에 하나까지. 메타 정보가 셋 이상이면 칸을 나눈다(지금 「팀장 · 3건 · 12/21 · 개인 PC」 같은 줄이 많다). impeccable `em-dash-overuse`의 한국어판으로 본다. 대시(—)는 UI 문구에 쓰지 않는다.
- 문구 톤은 지금 규칙(쉬운 말, 「보냄」과 「반영」 구분)을 유지한다. `marketing-buzzword` · `aphoristic-cadence`(격언체 한 줄) 문구는 쓰지 않는다. 예: 「AI가 당신의 연구를 혁신합니다」 같은 빈 문장은 「오늘 판단할 일 3건」처럼 사실로 바꾼다.

### 6.6 글자 색 사용 규칙

| 토큰 | 쓰는 곳 | 금지 |
|---|---|---|
| `fg-strong` | 페이지 · 구역 · 카드 제목, KPI 숫자, 선택된 탭 · 메뉴 | 긴 본문 |
| `fg` | 본문, 표 본문, 입력값 | 없음 |
| `fg-secondary` | 설명 문장, 사이드바 과제 이름, 유리 위 보조 글자 | 없음 |
| `fg-muted` | 메타 줄, 표 머리, 묶음 라벨, 자리 표시 아이콘 | 유리 위 글자(7.3) |
| `fg-subtle` | 시각 · 개수 같은 3순위 메타, 입력 자리 표시 글자 | 문장 두 줄 이상, 유리 위 글자 |
| `fg-disabled` | 사용할 수 없는 컨트롤 글자만(대비 예외) | 정보 글자 |
| `accent` (`#097C82`) | 링크, 선택 강조 글자 | 넓은 면 바탕 글자 |
| 상태 글자(`ok` · `run` · `warn` · `danger` · `personal`) | 칩 · 상태 줄 · 경고 문장 | 상태가 아닌 강조 |

- 색 있는 바탕 위 회색 글자 금지(impeccable `gray-on-color`). 칩 안 글자는 그 칩 계열의 진한 단계(5.3 표)를 쓴다.
- 계열 색 글자 금지: 차트 범례 · 값 · 축 글자는 글자 토큰(`fg` · `fg-muted` · `--chart-tick`)으로 쓰고, 계열 색은 옆 표식이 맡는다(dataviz 규칙).

### 6.7 확대 · 큰 글자

- 큰 글자 모드(17px)와 브라우저 200% 확대에서 가로 넘침 0을 수용 기준으로 둔다(지금 1.14 · 1.15 기준 유지, 14장 캡처 매트릭스).
- 높이 고정(`h-8` 같은 px 높이) 컨트롤은 `min-height`로 바꿔 큰 글자에서 글자가 잘리지 않게 한다. 버튼 높이: 기본 36px(`min-h-9`), 작은 30px, 모바일 터치 44px 이상.

---

## 7. 빛 · 유리 · 깊이

사용자가 지키라고 한 「광원 효과 · 애니메이션 · 투명 효과」는 모두 남긴다. 다만 어두운 화면처럼 곳곳에서 번지는 빛이 아니라 **일이 일어나는 곳에만 켜지는 빛**으로 바꾼다. 흰 바탕에서는 빛이 「밝기」가 아니라 **색온도와 선**으로 보인다는 점이 어두운 화면과 다르다. 청록 빛은 옅은 청록 면(`accent-50` ~ `accent-100`)과 1~1.5px 청록 선으로 표현한다.

### 7.1 빛 6종

| 이름 | 어디 | 언제 | 한 화면 최대 | 지금 무엇을 대신하나 |
|---|---|---|---|---|
| 스튜디오 조명 `light-studio` | 홈 첫 패널(내 업무 데스크 · 현황), 로그인 카드 | 늘(정적) | 1 | `hero-mesh-dark.webp`, `AmbientBackdrop`, 점 격자, `--grad-surface-hero` |
| 가장자리 빛 `light-edge` | AI에게 지시하는 입력창(코파일럿 · 모바일 지시 시트 · 과제 대화) | 초점이 있을 때(정적), AI가 답하는 중(천천히 회전) | 1 | 입력창 청록 링 · 번짐 |
| 포인터 광원 `light-spot` | 누르면 이동하는 조작 카드(`SpotlightCard`에 `onClick`이 있을 때: 데스크의 참여 과제 GPS 카드, 팀 현황의 KPI 칸) | 마우스가 올라갔을 때(정밀 포인터만) | 1종류 | `SpotlightCard` 280px 번짐 · 들림 |
| 쓸기 선 `light-sweep` | 실제로 실행 중인 AI 항목 아래 2px | 실행 중일 때만 | 실행 중 항목 수 | `.ai-bar` · `.ai-sweep-bar` · `.seg-run-live` |
| 테두리 광선 `light-beam` | 실행 중인 AI 묶음 카드(홈의 「AI가 일하는 중」) | 하나 이상 실행 중일 때 | 1 | `BorderBeam` 청록 → 시안 4.5s |
| 상태등 `led` | 상태 점(목록 · 사이드바 · 칩 앞) | 늘(정적, 깜빡이지 않음) | 제한 없음 | `live-dot` · `ai-dot` · `animate-pulse` · `pulsering` |

#### (1) 스튜디오 조명

창가 쪽 위 왼쪽에서 들어오는 부드러운 빛. 패널 하나 안에만 깐다. 페이지 전체 배경에 깔지 않는다(impeccable `radial-halo` · `radial-spotlight-glow`는 화면 배경의 큰 원형 번짐을 잡는다. 패널 안 낮은 대비 그라데이션은 걸리지 않는 값이다. 이 두 규칙은 그린 화면을 읽는 화면 검사에서만 판정되고 화면 검사는 소스 주석을 읽지 않으므로(14.1), 걸리면 그 패널 요소에 `data-impeccable-ignore="radial-spotlight-glow"`를 붙이고 CSS 규칙 위에는 사람을 위한 사유 주석 `/* 홈 첫 패널 스튜디오 조명, DESIGN.md 빛 예산 1. 화면 검사 예외는 요소의 data-impeccable-ignore */`를 남긴다).

```css
/* design-tokens.css — 밝은 테마 */
--light-studio:
  radial-gradient(62% 70% at 14% -6%, rgb(205 242 244 / 0.85) 0%, rgb(229 248 249 / 0.45) 36%, rgb(255 255 255 / 0) 72%),
  radial-gradient(46% 52% at 92% 6%, rgb(241 246 254 / 0.9) 0%, rgb(255 255 255 / 0) 70%),
  linear-gradient(180deg, #FFFFFF 0%, #FBFCFD 100%);
/* 어두운 테마(이행 기간) — 지금 히어로 값을 그대로 옮긴다 */
--light-studio: linear-gradient(135deg, rgb(11 18 24 / 0.9), rgb(12 16 23 / 0.95), #090B10);

/* index.css @layer components */
.light-studio { background: var(--light-studio); border: 1px solid rgb(var(--c-line)); border-radius: var(--radius-section); box-shadow: var(--shadow-e1); }
```

- 두 번째 원(오른쪽 위 `#F1F6FE`)은 개인 AI 파랑 계열의 아주 옅은 반사로, 「팀 청록 + 개인 파랑」 두 주체를 은근히 보여 준다.
- 강제 색 모드에서는 배경 이미지가 사라지고 테두리만 남는다(정상 동작).

#### (2) 가장자리 빛

```css
.light-edge { position: relative; border: 1px solid rgb(var(--c-line-strong)); border-radius: var(--radius-card); background: rgb(var(--c-surface));
  transition: border-color var(--dur-hover) ease, box-shadow var(--dur-hover) ease; }
.light-edge:focus-within, .light-edge[data-state="responding"] { border-color: transparent; box-shadow: 0 0 0 4px rgb(var(--c-accent-50)); }
.light-edge::before { content: ""; position: absolute; inset: -1px; border-radius: inherit; padding: 1.5px; pointer-events: none; opacity: 0;
  background: linear-gradient(100deg, rgb(var(--c-accent-600)) 0%, rgb(var(--c-accent-300)) 45%, rgb(var(--c-line-strong)) 70%, rgb(var(--c-accent-600)) 100%);
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0); -webkit-mask-composite: xor; mask-composite: exclude;
  transition: opacity var(--dur-hover) ease; }
.light-edge:focus-within::before { opacity: 1; }
```

- 응답 중(`data-state="responding"`)에는 정적 그라데이션 대신 `<BorderBeam variant="edge" />`를 입력창 안에 띄운다(3s, `accent-600` → `accent-300`). 회전은 지금 `BorderBeam`처럼 마스크 안의 정사각형을 `transform: rotate`로 돌려 합성 단계에서만 돈다(STANDARDS 성능 절: transform · opacity 우선). 응답이 끝나면 즉시 정적 상태로.
- 입력창의 키보드 초점 표시는 이 빛이 대신하지 않는다. `:focus-visible` 2px 윤곽선(지금 index.css:327)을 그대로 둔다. 빛은 장식이고 윤곽선은 접근성 표시다.
- 모션 감소: 회전 없이 정적 그라데이션만.

#### (3) 포인터 광원

`components/fx/SpotlightCard.tsx`를 밝은 판으로 바꾼다.

```css
--light-spot: rgb(1 178 186 / 0.075);   /* 밝은 */  /* 어두운: rgb(1 178 186 / 0.14) (지금 값) */
--light-spot-size: 240px;                /* 지금 280px */
--light-edge-spot: rgb(12 149 156 / 0.55);
```

- 빛은 두 겹이다. 면: 240px 원형 `--light-spot`. 테두리: 160px 원형 `--light-edge-spot`을 1px 테두리 모양으로 마스크(시안 `components.css`의 `.spot::after`). 흰 바탕에서는 면보다 **테두리에 맺히는 빛**이 잘 보인다.
- 포인터 좌표 변수(`--mx` · `--my`)는 카드가 아니라 **빛 레이어 요소에 직접** 쓴다. 지금은 카드 루트에 써서 모든 자식의 스타일을 다시 계산한다(STANDARDS 성능 절: 부모의 CSS 변수로 자식 변환을 몰지 않는다). `layerRef.current.style.setProperty("--mx", …)`로 바꾸고 rAF 1회/프레임은 유지.
- 추적은 `matchMedia("(hover: hover) and (pointer: fine)").matches && !prefersReducedMotion`일 때만 붙인다. 터치 · 모션 감소에서는 hover 시 정적 상태(`shadow-e2` + `line-strong`)만.
- **들림(`hover:-translate-y-0.5`) 삭제**, 누름은 `scale(0.985)` 160ms(8장 M-01 · M-13).
- 쓰는 곳은 「사람이 판단해야 하는 조작 카드」뿐이다: `MorningDesk`의 집중 카드 · 판단 대기 카드, `StatusHome`의 주의 목록 카드. `AdminMonitor`의 통계 카드처럼 누를 일이 적은 카드는 일반 `.panel`로 바꾼다(지금 SpotlightCard 사용 24곳 → 10장 화면별 표).

#### (4) 쓸기 선

```css
--light-sweep: linear-gradient(90deg, rgb(1 178 186 / 0) 0%, rgb(1 178 186 / 0.95) 50%, rgb(1 178 186 / 0) 100%);
--light-sweep-personal: linear-gradient(90deg, rgb(68 123 228 / 0) 0%, rgb(68 123 228 / 0.95) 50%, rgb(68 123 228 / 0) 100%);
--light-sweep-wait: rgb(var(--c-warn-led) / 0.45);  /* 승인 · 기기 대기: 멈춘 호박색 선 */

.light-sweep { position: relative; height: 2px; border-radius: 2px; overflow: hidden; background: rgb(var(--c-surface-sunken)); }
.light-sweep::after { content: ""; position: absolute; inset: 0 auto 0 0; width: 38%; border-radius: inherit; background: var(--light-sweep);
  animation: light-sweep 1.6s linear infinite; }
.light-sweep[data-source="personal"]::after { background: var(--light-sweep-personal); }
.light-sweep[data-state="wait"]::after { animation: none; width: 100%; background: var(--light-sweep-wait); }
[data-offscreen] .light-sweep::after, .light-sweep[data-offscreen]::after { animation-play-state: paused; }
@keyframes light-sweep { from { transform: translateX(-100%); } to { transform: translateX(263%); } }
```

- 일정한 움직임이라 `linear`(STANDARDS 곡선 표: constant motion → linear). 지금 `.ai-bar`(1.4s ease-in-out) · `.ai-sweep-bar`(1.6s) · `.seg-run-live`(1.8s) 세 가지를 하나로 합친다.
- 화면 밖에서는 멈춘다. 새 훅 `hooks/useOffscreenPause.ts`: IntersectionObserver 하나를 모듈 전역으로 두고 관찰 요소에 `data-offscreen`을 붙였다 뗀다(rootMargin `64px`).
- 모션 감소: `animation: none; width: 100%; opacity: .5`(지금 규칙과 같은 결과).

#### (5) 테두리 광선

`components/fx/BorderBeam.tsx`의 기본값을 바꾼다: `colorFrom = "rgb(1 178 186 / 0)"` 대신 시안 그라데이션 끝색 `#22D3EE`를 없애고 **청록 한 색**(`accent-400 #46C6CE` → `accent-500 #01B2BA`), `durationSec = 6`. 한 화면에 하나만 돈다.

- 새 `BeamSlotProvider`(같은 파일): 화면(`PageEnter` 안쪽) 단위로 「광선 자리」 하나를 둔다. `BorderBeam`은 마운트 때 자리를 요청하고, 이미 다른 광선이 차지했으면 아무것도 그리지 않는다(카드의 정적 테두리만 남음). StrictMode 이중 마운트를 고려해 `useId()`로 소유자를 기록한다.
- 화면 밖 · 탭 숨김에서 멈춤(`useOffscreenPause`), 모션 감소에서는 회전 대신 정적 `1px accent-line/50` 테두리.
- 지금 사용처 14곳(MobileStatusHome · MorningDesk · AiPulseBanner): 「실행 중인 AI 묶음」 카드 하나만 남기고 나머지는 쓸기 선으로 바꾼다(10장).

#### (6) 상태등

```css
.led { display: inline-block; vertical-align: middle; width: 8px; height: 8px; border-radius: 999px; flex: none;
  background: rgb(var(--c-accent-led)); box-shadow: 0 0 0 3px rgb(var(--c-accent-100)); }
.led[data-tone="run"] { background: rgb(var(--c-run-led)); box-shadow: 0 0 0 3px rgb(var(--c-run-tint)); }
.led[data-tone="warn"] { background: rgb(var(--c-warn-led)); box-shadow: 0 0 0 3px rgb(var(--c-warn-tint)); }
.led[data-tone="danger"] { background: rgb(var(--c-danger-led)); box-shadow: 0 0 0 3px rgb(var(--c-danger-tint)); }
.led[data-tone="personal"] { background: rgb(var(--c-personal-icon)); box-shadow: 0 0 0 3px rgb(var(--c-personal-tint)); }
.led[data-tone="off"] { background: transparent; box-shadow: inset 0 0 0 1.5px rgb(var(--c-fg-subtle)); }
@media (forced-colors: active) { .led { forced-color-adjust: none; border: 1px solid CanvasText; } }
```

- 깜빡이지 않는다. 「지금 도는 중」은 쓸기 선이 알린다. 깜빡이는 점은 impeccable `pulsing-dot`이 잡는 슬롭 신호다.
- LED만으로 상태를 말하지 않는다. 옆에 늘 글자(「실행 중」 · 「승인 대기」)나 `StatusMark` 아이콘이 있다(dataviz · WCAG 1.4.1).

### 7.2 빛 배치 규칙

1. 한 화면에서 빛은 「스튜디오 1 + 가장자리 1 + 포인터 1종류 + 광선 1 + 실행 중인 만큼의 쓸기 선」까지다. 화면별 배치는 10장 각 절의 「빛」 줄에 적었다.
2. 빛은 상태가 있을 때만 켠다. 실행 중인 AI가 없으면 광선 · 쓸기 선이 없다. 꾸미기용 상시 빛은 스튜디오 조명 하나뿐이다.
3. 빛 색은 청록(팀 · 엔진)과 파랑(개인 AI) 두 가지뿐이다. 승인 대기는 빛을 끄고 호박색 정지 선으로 바꾼다.
4. 「빛 = 색 번짐 그림자」를 쓰지 않는다. `--glow-teal-sm` · `--glow-teal-md` · `--glow-danger-sm` · `shadow-glow*` · `shadow-[0_8px_28px_rgba(1,178,186,0.45)]`(코파일럿 버튼)은 PR-4에서 지운다. impeccable `dark-glow`가 잡는다.

### 7.3 유리

```css
/* 밝은 */
--glass-thin: rgb(255 255 255 / 0.72);  --glass-blur: 20px;
--glass-thick: rgb(255 255 255 / 0.86); --glass-blur-thick: 28px;
--glass-saturate: 180%;
--glass-edge: inset 0 1px 0 0 rgb(255 255 255 / 0.70);   /* 빛을 받는 윗모서리 */
/* 어두운(이행 기간): 지금 bg-ink-900/95 계열 */
--glass-thin: rgb(11 14 23 / 0.80); --glass-thick: rgb(11 14 23 / 0.95); --glass-edge: inset 0 1px 0 0 rgb(255 255 255 / 0.06);

.glass { background: var(--glass-thin); -webkit-backdrop-filter: blur(var(--glass-blur)) saturate(var(--glass-saturate));
  backdrop-filter: blur(var(--glass-blur)) saturate(var(--glass-saturate)); box-shadow: var(--glass-edge), var(--shadow-e3); border: 1px solid transparent; }
.glass-thick { background: var(--glass-thick); -webkit-backdrop-filter: blur(var(--glass-blur-thick)) saturate(var(--glass-saturate));
  backdrop-filter: blur(var(--glass-blur-thick)) saturate(var(--glass-saturate)); box-shadow: var(--glass-edge), var(--shadow-e4); border: 1px solid transparent; }
@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) { :root { --glass-thin: rgb(var(--c-surface)); --glass-thick: rgb(var(--c-surface)); } }
@media (prefers-reduced-transparency: reduce) { :root { --glass-thin: rgb(var(--c-surface)); --glass-thick: rgb(var(--c-surface)); --glass-blur: 0px; --glass-blur-thick: 0px; } }
@media (prefers-contrast: more) { :root { --glass-thin: rgb(var(--c-surface)); --glass-thick: rgb(var(--c-surface)); } }
@media (forced-colors: active) { .glass, .glass-thick { background: Canvas; border-color: CanvasText; } }
```

| 쓰는 곳 | 종류 | 파일 |
|---|---|---|
| 상단 바(스크롤해 내용이 밑으로 지날 때만, 위에서는 바탕색) | thin | `AppShell.tsx` 상단 바 + 새 `useScrolled()` 훅으로 `data-scrolled` |
| 모바일 하단 메뉴 | thin | `MobileAppShell.tsx` |
| 코파일럿 버튼(FAB) · 말풍선 티저 | thin | `GlobalCopilot.tsx:868`, `:885` |
| 팝오버 · 메뉴 · 선택 목록 | thick | `Disclosure` 계열, 알림 메뉴, 사용자 메뉴 |
| 코파일럿 패널 · 명령창 | thick | `GlobalCopilot.tsx:595` |
| 모바일 시트(vaul) | thick | `MobileBottomSheet.tsx`, `MobileAiCommandSheet.tsx` |
| 토스트 | thick | `App.tsx` 토스트 영역 |

- **유리 위 글자는 `fg-strong` · `fg` · `fg-secondary`만.** 계산: 가장 나쁜 경우(유리 밑이 검정)에 `glass-thin` 합성색은 `#B8B8B8`이다. `fg`는 6.9:1, `fg-secondary`는 5.0:1로 통과하지만 `fg-muted`는 3.0:1로 떨어진다. `glass-thick`(합성 `#DBDBDB`)에서도 `fg-muted`는 4.3:1이다. 그래서 유리 위 보조 글자는 `fg-secondary`로 올린다.
- 패널 · 카드 · 표 · 사이드바는 유리로 만들지 않는다(불투명 흰색 · `#F0F4F7`). 유리를 아무 데나 쓰면 흰 화면이 뿌옇게 보이고 글자 대비가 흔들린다. taste도 「떠 있는 층에만 재질」을 권한다.
- 유리 밑에 깔리는 시트 뒷배경(scrim)은 `rgb(var(--c-scrim) / 0.28)` + `backdrop-filter: blur(2px)`. 지금 `bg-black/50` · `bg-black/60`(어두운 화면용)보다 옅게 한다. 흰 화면에서 50% 검정은 화면 전체가 꺼진 것처럼 보인다.

### 7.4 깊이

빛은 위에서 내려온다. 그래서 그림자는 아래로 짧게 떨어지고, 떠 있는 층의 윗모서리에는 흰 반사선(`--glass-edge`)이 있다.

| 층 | 바탕 | 경계 | 그림자 | 예 |
|---|---|---|---|---|
| 0 바닥 | `canvas #F5F8FA` | 없음 | 없음 | 페이지 뒤 |
| 0 사이드바 | `sidebar #F0F4F7` | 오른쪽 1px `line` | 없음 | 왼쪽 메뉴 |
| 1 패널 | `surface #FFFFFF` | 1px `line` | `e1` | 카드 · 구역 |
| 2 패널 안 칸 | `surface-subtle #F2F5F8` | 없음(또는 1px `line`) | 없음 | KPI 칸, 표 머리 줄, 보조 정보 |
| 3 떠 있는 것 | 유리 또는 `surface-raised` | 투명 1px | `e3` | 팝오버 · 토스트 · 메뉴 |
| 4 막는 것 | `surface` | 투명 1px | `e4` | 모달 · 시트 · 서랍 |

- **카드는 두 단계까지.** 패널(1) 안에 칸(2)까지만 넣는다. 칸 안에 또 테두리 있는 상자를 넣지 않고 구분선(`divide-line`)이나 여백으로 나눈다(impeccable `nested-cards`, taste 「카드 안 카드 금지」). 지금 `.tile` 안의 `.tile`, `Card` 안의 `SpotlightCard` 같은 3단 중첩은 10장 화면별로 푼다.
- 누를 수 있는 카드의 hover: 경계 `line` → `line-strong`, 그림자 `e1` → `e2`, 150ms `ease`. 위로 들지 않는다(M-01). 선택된 카드: 경계 `accent-line` 1px + 바탕 `accent-softer`. 왼쪽 굵은 띠(`inset 2px 0 0`)는 쓰지 않는다(impeccable `side-tab` · `border-accent-on-rounded`; 지금 `.pick[aria-pressed]` index.css:515, `.brief-changed` :467).
- 패널 모서리는 지금처럼 동심원 규칙: 바깥 반경 = 안쪽 반경 + 안쪽 여백(16 = 8 + 8, 12 = 6 + 6).

---

## 8. 움직임 (emil 기준)

세부 계획서는 emil `improve-animations`의 계획서 양식(상태 · 기준 커밋 · 심각도 · 문제와 현재 코드 · 목표 값 · 단계 · 경계 · 확인 방법)으로 [모션 계획서 MOTION_PLANS.md](design/light/MOTION_PLANS.md)에 15건을 따로 적었다. 구현 에이전트는 그 파일을 위에서부터 한 건씩 처리한다. 이 장은 기준값과 요약이다.

### 8.1 곡선과 시간

`dashboard/src/styles/design-tokens.css`의 움직임 토큰을 아래로 바꾼다. 곡선 세 개는 emil `animate/SKILL.md`의 값을 그대로 쓴다(직접 만든 곡선 금지).

| 새 토큰 | 값 | 쓰는 곳 | 지금 이름 → 처리 |
|---|---|---|---|
| `--ease-out` | `cubic-bezier(0.23, 1, 0.32, 1)` | 들어오고 나가는 모든 것 | 지금 `--ease-out (0.16,1,0.3,1)` · `--ease-state` · `--ease-tap` · Tailwind `ease-out` · `ease-tap` → 이 값 |
| `--ease-in-out` | `cubic-bezier(0.77, 0, 0.175, 1)` | 화면 안에서 자리를 옮기는 것(탭 표시기) | 지금 `--ease-in-out (0.65,0,0.35,1)` → 이 값 |
| `--ease-drawer` | `cubic-bezier(0.32, 0.72, 0, 1)` | 시트 · 서랍(vaul 기본과 같음) | 새로 |
| `--ease-enter` | `var(--ease-out)` | 기존 호출부 호환 | 지금 `cubic-bezier(0.2, 0, 0, 1)` → 별칭(시험 변경 13장) |
| `--dur-press` | 160ms | 누름 | 지금 90ms |
| `--dur-hover` | 150ms (`ease`) | 색 · 경계 · 그림자 변화 | 지금 140ms |
| `--dur-fast` | 150ms | 작은 상태 변화(유지) | 같음 |
| `--dur-tooltip` | 150ms (첫 툴팁 뒤 이웃은 0ms) | 툴팁 | 같음 |
| `--dur-menu-in` / `--dur-menu-out` | 180ms / 120ms | 펼침 목록 · 메뉴 | 지금 180 / 150 |
| `--dur-popover-in` / `-out` | 200ms / 140ms | 팝오버(달력 기간 요약 등) | 새로 |
| `--dur-tab` | 200ms (`--ease-in-out`) | 분할 선택 표시기 | 지금 180ms |
| `--dur-panel-in` / `-out` | 260ms / 200ms | 오른쪽 상세 패널 | 지금 270 / 250 |
| `--dur-modal-in` / `-out` | 250ms / 180ms | 모달(가운데, scale .96 + 불투명) | 지금 `--dur-modal 240ms` 하나 |
| `--dur-sheet` | 500ms (`--ease-drawer`) | 모바일 시트(vaul 기본값 유지) | 지금 `--dur-drawer 270ms` |
| `--dur-toast-in` / `-out` | 400ms / 200ms (`ease`) | 토스트(Sonner 방식) | 지금 260ms 등장 · 220ms 퇴장 키프레임 |
| `--dur-changed` | 900ms | 바뀐 값 · 새 행 강조 | 지금 `changed-row 900ms`(유지) |
| `--move-menu` / `--move-panel` | 4px / 16px | 메뉴 · 패널 이동 거리(모션 감소 시 0) | 같음 |

- 지우는 토큰(PR-4에서 호출부 치환 뒤): `--t-fast` · `--t-base` · `--t-enter` · `--t-fill` · `--dur-tap` · `--dur-state` · `--dur-enter` · `--dur-exit` · `--dur-fill` · `--dur-expand`(→ `--dur-menu-in`) · `--dur-done` · `--ease-out-soft`(→ `--ease-out`). Tailwind `transitionDuration`의 `tap` · `state` · `enter` · `fill` · `expand` · `drawer` · `done`도 같이 정리한다.
- UI 움직임은 300ms 이하. 예외는 모달 · 시트 · 토스트뿐(emil AUDIT 2절).
- `ease-in`은 어디에도 쓰지 않는다. 지금 `toast-out`의 `ease-in-out` 퇴장도 바꾼다.

### 8.2 무엇을 움직일까 (빈도 판단)

emil STANDARDS의 빈도 표(100번 이상/일 → 움직이지 않음, 수십 번 → 없애거나 크게 줄임, 가끔 → 표준, 드묾 → 즐거움 허용)를 우리 동작에 적용했다.

| 동작 | 하루 빈도(팀원 1명) | 결정 | 계획 |
|---|---|---|---|
| 사이드바 · 하단 메뉴로 화면 이동 | 수십 ~ 백 번 | **움직이지 않음.** 페이지 페이드(`.page-enter` 260ms)와 활성 메뉴 알약 미끄러짐(`AppShell.tsx:174` `layoutId="nav-pill"` 280ms) 삭제 | M-03 |
| Ctrl/⌘+K로 코파일럿 열기 | 수십 번 | **움직이지 않음**(지금도 즉시 열린다, 그대로 지킨다). 즉시 열고 입력창에 초점 | M-04 |
| 코파일럿 버튼 클릭으로 열기 | 몇 번 | 지금은 즉시. 데스크톱은 버튼 쪽에서 200ms 커짐(scale .96 → 1, 원점 오른쪽 아래), 모바일은 아래에서 올라오는 시트(500ms `ease-drawer`) | M-04 |
| 과제 작업실 탭 · 분할 선택 | 수십 번 | 줄임: 표시기만 200ms 이동, 내용 전환은 즉시 | M-02 |
| 표 · 목록 행 hover | 수백 번 | 바탕색만 150ms `ease`, 이동 없음 | M-05 |
| 카드 hover | 수십 번 | 경계 · 그림자만, **들림 삭제** | M-01 |
| 버튼 누름 | 수백 번 | `scale(0.97)` 160ms(누름은 즉시 피드백이라 예외적으로 유지) | M-13 |
| 펼침 목록 · 메뉴 | 수십 번 | 180ms 들어옴 · 120ms 나감, 단추 쪽에서 | M-06 |
| 툴팁 | 수십 번 | 지연 뒤 150ms, 한 번 열리면 이웃은 즉시 | M-06 |
| 오른쪽 상세 패널 | 수십 번 | 260ms · 200ms, 16px 이동(지금 규칙 유지, 값만) | M-05 |
| 모달 | 몇 번 | 250ms · 180ms, scale .96 + 불투명, 뒷배경 같이 | M-06 |
| 모바일 시트 | 몇 번 | vaul 기본 500ms `ease-drawer`, 끌어서 닫기 | (변경 없음) |
| 토스트 | 몇 번 | 400ms `ease` 들어옴 · 200ms 나감, 전환(transition)으로 | M-07 |
| 달력 월 · 주 · 목록 전환 | 수십 번 | **움직이지 않음.** 일정 막대 등장 · 보기 페이드 삭제 | M-12 |
| 실시간 숫자 갱신 | 수동적(사용자 동작 아님) | 한 번 색 강조 900ms(흰색 번쩍임 삭제) | M-11 |
| 새 의견 · 끝난 작업 행 | 수동적 | `accent-50` 바탕 900ms 한 번(유지) | M-11 |
| AI 실행 중 | 수동적 | 쓸기 선 1.6s 선형 반복, 화면 밖 정지 | M-10 |
| AI 묶음 광선 | 수동적 | 6s 회전, 한 화면 하나 | M-09 |
| 상태 점 | 수동적 | 정지 | M-08 |
| AI 답 쓰는 중 | 몇 번 | 답이 흘러나올 때만 커서, 점 3개 튀기기 삭제 | M-14 |
| 차트 · 막대 · 진행률 | 화면 열 때마다 | 처음 그릴 때 움직이지 않음, 값이 바뀔 때만 300ms(transform) | M-15 |
| 온보딩 · 첫 연결 완료 | 드묾 | 즐거움 허용(완료 체크 그리기 400ms 등) | (10장) |

### 8.3 모션 계획 15건 요약

| # | 제목 | 심각도 | 주요 파일 | PR |
|---|---|---|---|---|
| M-01 | 카드 hover 들림 제거, 경계 · 그림자로만 반응 | MEDIUM | `fx/SpotlightCard.tsx:67`, `index.css:31-33` `.tile-link` | PR-4 |
| M-02 | 분할 선택 표시기를 `layoutId`에서 CSS 변환으로 | MEDIUM | `SegTabs.tsx:36-37`, `index.css` `.seg-pill` | PR-4 |
| M-03 | 화면 전환 · 메뉴 표시 즉시(페이드 · 미끄러짐 삭제), `motion` 의존성 제거 | HIGH | `motion.tsx:31` `PageEnter`, `index.css:265`, `AppShell.tsx:174-178`, `main.tsx`, `index.css:324` `.nav-ind`(사용처 없음) | PR-4 |
| M-04 | 코파일럿: 단축키는 지금처럼 즉시, 버튼으로 열 때만 버튼 쪽에서 | MEDIUM | `GlobalCopilot.tsx:170-182, 581-596, 856-892`, `lib/motion.ts:79` `usePresence` | PR-4 |
| M-05 | 곡선 · 시간 토큰 교체, 원시 `:hover` 정밀 포인터로 한정 | MEDIUM | `design-tokens.css:56-68, 107-121`, `tailwind.config.js:71-73`, `index.css:243-250` | PR-4 |
| M-06 | 모달 · 팝오버 · 펼침 · 툴팁의 원점과 퇴장 | MEDIUM | `index.css:268-272`, `:466`, `:497-511` | PR-4 |
| M-07 | 토스트를 키프레임에서 전환으로 | HIGH | `index.css:274-278`, `App.tsx` 토스트 | PR-4 |
| M-08 | 깜빡이는 점을 정지 LED로 | MEDIUM | `index.css:311`, `:421`, `tailwind.config.js` `pulsering`, `GlobalCopilot.tsx:757` 외 8개 파일 | PR-4 |
| M-09 | 테두리 광선: 청록 한 색 · 6s · 한 화면 하나 · 화면 밖 정지 | MEDIUM | `fx/BorderBeam.tsx:12-24` | PR-4 |
| M-10 | 쓸기 선 하나로 통일 · 선형 · 화면 밖 정지 | LOW | `index.css:258, 294-296, 424-428, 461` | PR-4 |
| M-11 | 변경 강조 통일(숫자 흰색 번쩍임 수정 포함) | HIGH | `index.css:260, 281, 284-285, 467-469, 523-524`, `motion.tsx` `AnimatedNumber` | PR-3 |
| M-12 | 달력 애니메이션 정리 | MEDIUM | `index.css:331-345` | PR-6 |
| M-13 | 누름 피드백 통일(27곳 → `.press` 하나) | LOW | 11개 파일(8.3 표 아래) | PR-4 |
| M-14 | AI 쓰는 중 표시(점 · 커서) 정리 | LOW | `index.css:416-421, 462-466, 526` | PR-4 |
| M-15 | 데이터 채움 · 차트 애니메이션 정리 | MEDIUM | `index.css:291-308`, `CostPanel.tsx:20`, `AdminMonitor.tsx:313, 355-356, 520` | PR-4 |

M-11을 PR-3에 둔 이유: `@keyframes tick { 0% { color: #FFFFFF; } … }`(index.css:260)는 흰 바탕에서 숫자가 순간 사라지는 버그가 된다. 밝은 테마를 켜는 첫 PR에서 고친다.

누름 피드백 27곳: `AiQuickSheet.tsx:55` · `UrgentTaskPanel.tsx:222, 354` · `SwipeableRow.tsx:185` · `MobileStatusHome.tsx:255, 314, 319, 328` · `MobileAiCommandSheet.tsx:332, 347, 368, 445, 468, 482` · `NextActionWidget.tsx:197` · `GlobalCopilot.tsx:622, 885(hover:scale-105 포함)` · `fx/MobileTactileCard.tsx:35, 102` · `fx/SpotlightCard.tsx:67` · `MobileAppShell.tsx:33, 192` · `ProjectWorkspace.tsx:237, 257, 392`.

### 8.4 모션 감소 · 중단 · 성능 규칙

- **모션 감소는 「0」이 아니라 「이동 없이 색과 투명도만」이다**(STANDARDS 접근성 절). 지금 전역 스위치(index.css:477-478)는 전환 시간까지 1ms로 만든다. 바꾼다:
  ```css
  @media (prefers-reduced-motion: reduce) {
    :root { --move-menu: 0px; --move-panel: 0px; }
    *, *::before, *::after {
      animation-duration: 1ms !important; animation-iteration-count: 1 !important; animation-delay: 0ms !important;
      transition-property: opacity, color, background-color, border-color, box-shadow, outline-color, fill, stroke !important;
      scroll-behavior: auto !important; }
    /* …지금 블록의 개별 규칙(.office-done, .ai-glyph, .copilot-hl …)은 유지 … */
  }
  ```
  이동 속성(transform · translate · scale · width · height)은 즉시 바뀌고, 색 · 투명도 전환은 원래 시간대로 남는다. 시험이 읽는 「마지막 모션 감소 블록」 규칙(test_platform_1120 · 1230)은 이 블록 안에 계속 둔다.
- **빠르게 반복되는 것은 전환(transition)으로.** 토스트 · 토글 · 펼침 · 표시기처럼 1초에 두 번 누를 수 있는 것은 키프레임을 쓰지 않는다. 전환은 지금 위치에서 되돌아가고, 키프레임은 처음부터 다시 시작한다(STANDARDS 중단 절).
- **transform과 opacity만 움직인다.** `.meter > i`의 `width` 전환(index.css:308)은 `transform: scaleX()`로 바꾼다(M-15). 펼침 목록의 `grid-template-rows`는 문서화된 예외라 유지한다.
- **레이아웃 애니메이션(`layout`, `layoutId`)은 쓰지 않는다.** 주 스레드에서 돌아 화면 이동 중 끊긴다(STANDARDS 성능 절 118행). 지금 두 곳(`SegTabs.tsx:36` 분할 선택, `AppShell.tsx:174` 사이드바 `nav-pill`)을 M-02 · M-03에서 없앤다. 두 곳이 `motion` 패키지의 유일한 사용처다(`main.tsx` `LazyMotion` · `lib/motionFeatures.ts` 제외). 제스처(시트 끌기 · 당겨서 새로고침 · 스와이프)는 이미 vaul과 자체 코드라 `motion`이 필요 없다. 그래서 M-03 끝에 `motion` 의존성과 `LazyMotion` · `lib/motionFeatures.ts`를 지운다(지연 청크 하나가 빠진다).
- **원시 CSS `:hover`는 정밀 포인터에서만.** Tailwind `hover:`는 `hoverOnlyWhenSupported`로 이미 막혀 있다. `index.css`의 `.tile-link:hover` · `.seg-wrap:hover` · `.block-row:hover` · `.fc .fc-event:hover` · `.fc-daygrid-day:hover`는 `@media (hover: hover) and (pointer: fine) { … }`로 감싼다(M-05).
- **무한 애니메이션은 화면 밖 · 탭 숨김에서 멈춘다**(`useOffscreenPause`, `document.visibilityState`). 대상: 쓸기 선, 테두리 광선, 가장자리 빛 회전, 라이브 오피스 캐릭터.
- **순차 등장은 30~80ms 간격, 묶음 하나에 한 번.** `lib/motion.ts`의 `stagger(i, step = 28, max = 8)`는 지금 쓰는 곳이 없다. 새로 쓸 때는 `step` 40 · `max` 6으로 쓰고, 순차 등장 중에도 누를 수 있어야 한다. `SkeletonRows`의 `r * 90ms`(motion.tsx:22)는 등장이 아니라 반복 깜빡임의 위상 차이라 유지한다(색만 `surface-sunken`으로).

### 8.5 emil로 검수하는 법

- PR-4 착수 전: emil 플러그인을 설치한 세션에서 `/emil:improve-animations`로 [MOTION_PLANS.md](design/light/MOTION_PLANS.md)를 기준 커밋과 대조해 어긋난 줄을 고친다(계획서 양식이 「코드가 바뀌었으면 멈추고 보고」를 요구한다).
- 각 M건 완료 때: `/emil:review-animations`로 그 diff만 검토한다(기준값은 STANDARDS.md). 결론이 「Block」(느린 곡선 · 키보드나 잦은 동작의 애니메이션 · `scale(0)` · UI의 `ease-in` · 쉽게 고칠 수 있는 GPU 밖 속성)이면 병합하지 않고, 「Approve」일 때만 병합한다(SKILL.md 「Required Output Format」).
- PR-7 전체 검수: `/emil:find-animation-opportunities`로 빠진 피드백(누름 없는 단추, 원점 없는 팝오버)을 찾고, `/emil:interrupt-ui`로 토스트 연타 · 펼침 연타 · 시트 끌다 놓기 · 탭 빠른 전환을 시험한다.
- 느낌 확인은 DevTools Animations 패널 10% 재생과 Rendering 패널의 `prefers-reduced-motion` 전환으로 한다(계획서마다 적었다).


---

## 9. 컴포넌트 규격

값은 모두 토큰 이름으로 적는다(5장). 치수는 15px 기준. 시안 CSS는 [components.reference.css](design/light/components.reference.css)에 있고, 구현은 `index.css`의 `@layer components`와 Tailwind 유틸리티로 옮긴다. 각 항목 끝의 「지금」은 바꿀 코드 위치다.

### 9.1 단추

| 종류 | 바탕 | 글자 | 경계 | hover | 쓰는 곳 |
|---|---|---|---|---|---|
| 주(`btn-primary`) | `accent-solid` `#097C82` | `fg-on-accent` 흰색 | 투명 | `accent-solid-hover` `#04666B` | 화면 구역마다 **하나**: 확정 · 보내기 · 저장 |
| 보조(`btn-secondary`) | `surface` | `fg` | `line-strong` | 바탕 `surface-subtle`, 경계 `line-inspect` | 취소 · 열기 · 보조 동작 |
| 조용한(`btn-quiet`) | 투명 | `fg-muted` | 없음 | 바탕 `surface-hover`, 글자 `fg` | 표 행 안 동작, 아이콘 단추 |
| 위험(`btn-danger`) | `surface` | `danger` | `danger-icon` 45% | 바탕 `danger-tint` | 삭제 · 해제 · 중단 |
| 위험 확정(`btn-danger-solid`) | `danger` `#AF302A` (어두운 판 `danger-icon`) | 흰색 (어두운 판 `fg-on-accent`) | 투명 | 한 단계 진하게(`#962823`) | 확인 창의 마지막 확정 · 밀어서 삭제 칸 |

- 크기: 기본 높이 36px(`min-h-9`), 좌 12 · 우 14px, 글자 14px(`t4-sub`) 600, 아이콘 16px · 간격 6px. 작은 30px · 글자 13px. 모바일 터치 대상은 44px 이상(`max-md:min-h-11`).
- 주 단추 윗면에 `inset 0 1px 0 rgb(255 255 255 / .14)` 반사 한 줄(빛이 위에서 온다). 그라데이션 · 번짐 · `brightness()` 없음.
- 누름 `scale(0.97)` 160ms(M-13), 초점 2px `focus` 윤곽 · 2px 띄움(지금 규칙).
- 사용할 수 없음: 바탕 `surface-sunken`, 글자 `fg-disabled`, 그림자 없음, `cursor: not-allowed`. 지금 `disabled:opacity-40`(index.css:70)은 흰 바탕에서 글자가 2:1 아래로 떨어져 읽을 수 없으므로 바꾼다. 이유를 알려야 하면 단추 옆 `t5 fg-muted` 한 줄.
- 진행 중: 단추 안 아이콘 자리에 16px 원형 진행 표시(`stroke: currentColor`, 회전 0.8s linear, 모션 감소 시 정지 원), 글자는 「보내는 중」처럼 바뀐다. 폭이 변하지 않게 `min-width`를 처음 폭으로 고정.
- 지금: `.btn` · `.btn-primary`(index.css:69-72), `.btn-ok`(:73, 사용 1곳 → `btn-secondary`), `.btn-danger`(:74, 10곳), `.btn-ghost`(:76, 190곳 → `btn-secondary`로 이름만 유지하고 값 교체, 이름 정리는 PR-7).

### 9.2 입력

| 요소 | 규격 |
|---|---|
| 한 줄 입력 · 선택 | 높이 38px, 반경 8, 바탕 `surface`, 경계 1px `line-control`(바탕 대비 3.37:1), 글자 14px `fg`, 자리 글자 `fg-subtle` |
| 초점 | 경계 `accent-solid`, 바깥 3px `accent-line` 25% 고리(`ring-[3px] ring-accent-line/25`). 키보드 초점이면 전역 2px 윤곽(:327-328)이 겹쳐 보인다(입력은 `outline-offset: 0`, 지금 규칙) |
| 오류 | 경계 `danger-icon`, 바깥 3px `danger-tint`, 아래 13px `danger` 문장 + 아이콘. 글자색만 바꾸지 않는다 |
| 여러 줄 | 같은 규격, 최소 3줄, `resize: vertical`. 지시 입력처럼 길어지는 곳은 자동 높이(최대 8줄) |
| 라벨 | 위 13px 500 `fg-muted`, 간격 6px. 필수는 라벨 뒤 「필수」 글자(별표만 쓰지 않음) |
| 도움말 | 아래 13px `fg-subtle` |
| 확인란 · 단일 선택 | 18px, 경계 1.5px `line-control`, 켜짐 바탕 `accent-solid` + 흰 체크. `accent-color: rgb(var(--c-accent-solid))`로 기본 컨트롤에도 같은 색 |
| 켜고 끄기 | 36×20, 끔 `line-control` 바탕, 켬 `accent-solid`, 손잡이 흰색 + `e1`, 이동 160ms `--ease-out` |
| 검색 | 왼쪽 16px 돋보기(`fg-subtle`), 오른쪽 지우기 단추, `⌘K` 같은 단축키 표시는 `meta` 크기 칩 |
| AI 지시 입력 | 9.10과 7.1 (2) 가장자리 빛 |

- 지금: `.input`(index.css:78) `bg-ink-950 border-line-control/80 focus:border-brand`, `.label`(:79). `test_v3_phase1`이 보는 모바일 입력 `text-[16px]`(iOS 확대 방지)는 유지한다.

### 9.3 칩 · 태그 · 상태 표지

| 이름 | 모양 | 쓰는 곳 |
|---|---|---|
| 상태 칩 `chip` + `data-tone` | 높이 24px, 반경 6, 좌우 8px, 13px 500, 아이콘 14px + 글자. 바탕 · 글자는 5.3의 칩 표(예: 실행 중 `run-tint` 위 `run` 5.17:1) | 과제 상태, 단계 상태, 판단 대기 |
| 중립 태그 `tag` | 같은 치수, 바탕 `surface-sunken`, 글자 `fg-muted` 5.33:1 | 분류 · 담당 · 공급자 |
| 병목 태그 `bn-tag` | `chip data-tone="warn"`(주황) · `"danger"`(빨강) + 경고 아이콘 + 「D+2」 | 달력 · 목록의 병목 |
| 개인 AI 표지 | `chip data-tone="personal"` + 노트북 아이콘 + 「내 PC」 | 개인 구독으로 실행한 항목 |
| `StatusMark` 아이콘 | 지금 모양 5종(ok · warn · stop · run · idle) 유지, 색만 `*-icon` 토큰 | 표 · 목록의 상태 열 |
| 개수 배지 | 높이 20px, 최소 폭 20, `meta` 12px 600 `tabular-nums`, 바탕 `warn-tint`/`danger-tint` + 진한 글자 | 메뉴 옆 건수 |

- 둥근 알약(`rounded-full`) 칩은 쓰지 않는다. 반경 6px로 통일(지금 `.chip`은 `rounded-full`, `.tag`는 `rounded-md`로 섞여 있다).
- 색만으로 상태를 말하지 않는다. 칩은 늘 아이콘 + 글자.
- 지금: `.tag` · `.chip` · `.bn-tag`(index.css:90-93), `SIGNAL_META` · `STATUS_META`(ui.tsx:8-37, 다크 팔레트 직접 사용 → `data-tone`으로), 메뉴 배지(`AppShell.tsx:181-183`, `--glow-danger-sm` 번짐 삭제).

### 9.4 분할 선택 · 페이지 탭

| 요소 | 규격 |
|---|---|
| 분할 선택(`SegTabs`) | 트랙: 바탕 `surface-sunken`, 반경 10, 안쪽 3px. 알약: `surface`, 반경 7, `drop-shadow(0 1px 1.5px rgb(17 25 34 / .10))`. 항목 높이 32px, 좌우 14px, 14px 500(선택 · 비선택 같은 굵기). 비선택 `fg-muted`, 선택 `fg-strong`. 이동 200ms `--ease-in-out`(M-02) |
| 페이지 탭(과제 작업실 탭 등 「장소」를 바꾸는 탭) | 밑줄형. 간격 22px, 위아래 10 · 11px, 14px 500 `fg-muted`, 선택 600 `fg-strong` + 아래 2px `accent-line`(3.62:1). 탭 줄 아래 1px `line`. 밑줄은 움직이지 않는다(장소 이동은 즉시) |

- 「보기를 바꾸는」 선택(월간 · 주간 · 목록, 내 업무 · 팀 전체)은 분할 선택, 「다른 내용으로 가는」 선택(개요 · 계획 · 흐름 · 산출물)은 페이지 탭. taste `switchboard`의 「Use tabs for distinct views」 규칙.
- 모바일 과제 탭은 지금 PR 55 알약 구조를 유지하고 색만 바꾼다(가로 스크롤, 선택은 `surface` + `line-strong`).

### 9.5 패널 · 카드 · 칸

| 클래스 | 바탕 | 경계 | 반경 | 그림자 | 여백 |
|---|---|---|---|---|---|
| `.panel`(구역) | `surface` | 1px `line` | 16 | `e1` | 머리 `card-h` 20px, 몸 20px(모바일 16) |
| `.card`(카드) | `surface` | 1px `line` | 12 | `e1` | 16 ~ 20px |
| `.tile`(패널 안 칸) | `surface-subtle` | 없음 | 12 | 없음 | 16px |
| `.tile-link`(누르는 칸) | `surface-subtle` | 1px 투명 | 12 | 없음 | hover: 바탕 `surface-hover`, 경계 `line-strong` |
| 조작 카드(SpotlightCard) | `surface` | 1px `line` | 12 | `e1` | hover: 경계 `line-strong`, `e2`, 포인터 광원(7.1 (3)) |
| 선택된 카드 | `accent-softer` | 1px `accent-line` | 12 | `e1` | `aria-pressed="true"` / `aria-current` |

- 카드 머리(`.card-h` · `.sec-h`): 최소 높이 56px, 좌우 20px, 제목 `t2` 또는 `t3`, 아래 1px `line`. 오른쪽에 보조 단추 · 필터. 제목 앞 아이콘은 18px `fg-muted`(청록 아님).
- 패널 상단 반사(`--edge-highlight`, 흰 7%)는 밝은 판에서 지운다. 빛은 그림자 방향으로만 표현한다.
- KPI: 칸(`.tile`) 안에 라벨 `t5 fg-muted`(위) → 숫자 `t6-kpi fg-strong`(아래) → 보조 `t5 fg-subtle`. 숫자 색을 상태색으로 칠하지 않는다. 경고가 있으면 라벨 줄 오른쪽에 상태 칩(「2건 초과」). 지금 `Kpi`(ui.tsx:119-130)의 `tone = "text-white"` 기본값과 위쪽 그라데이션 띠(:124)를 지운다.
- 지금: `.card` · `.panel` · `.tile` · `.tile-link`(index.css:28-34), `.card-h` · `.sec-h` · `.sec-d` · `.drow`(:60-64).

### 9.6 표

| 부분 | 규격 |
|---|---|
| 머리 | 바탕 없음(또는 `surface-subtle` 띠), 13px 500 `fg-subtle`, 아래 1px `line-strong`, 위아래 8px · 좌우 12px. 정렬 가능한 열은 오른쪽 12px 화살표 아이콘 |
| 행 | 높이 최소 44px(지금 `.trow` 3.8667rem = 58px는 밀도가 낮아 44px로), 14px `fg`, 아래 1px `line` |
| hover | 바탕 `surface-hover`(정밀 포인터만) |
| 선택 | 바탕 `accent-softer`(`#F2FBFC`), 왼쪽 띠 없음. 선택 상태는 첫 열 확인란 · `aria-selected`로도 알린다 |
| 숫자 열 | 오른쪽 정렬, `tabular-nums`(지금 `.td-num` 유지) |
| 상태 열 | `StatusMark` + 글자 |
| 비어 있음 | 표 자리에 `Empty`(9.11), 머리는 남긴다 |
| 고정 머리 | 긴 표는 `position: sticky; top: 0; background: surface`(유리 아님) |

- 지금: `.th` · `.td` · `.trow` · `.hover-row` · `.thead-band`(index.css:80-88). `rgb(255 255 255 / .025)` hover와 띠는 `surface-hover` · `surface-subtle`로.

### 9.7 사이드바

| 부분 | 규격 |
|---|---|
| 바탕 | `sidebar #F0F4F7` 불투명(유리 아님), 오른쪽 1px `line`, 폭 지금 그대로(16.5rem, lg 미만 14rem) |
| 브랜드 머리 | 색 로고 `assets/brand/source/easytem-logo-horizontal-color.svg`(밝은 판, 높이 18px) + 「선행연구팀 AX」 `t3` 650 `fg-strong` + 서울 시계 `t5 fg-muted`. **배경 그라데이션(`--grad-surface-hero`) 삭제** |
| 버전 칩 | 머리에서 빼서 사이드바 맨 아래 한 줄(`meta fg-subtle`, 「Platform 4.x · Engine 4.x」). 누르면 상태 정보(health) 팝오버. 지금 `AppShell.tsx:160-163` |
| 대메뉴 | 높이 38px, 반경 8, 좌우 10px, 아이콘 18px · 간격 10, 글자 14.5px 500 `fg-secondary`, 아이콘 `fg-subtle`. hover 바탕 `surface-hover`. 선택: 바탕 `surface` + `shadow-raised-pill`, 글자 600 `fg-strong`, 아이콘 `accent-icon`. 왼쪽 막대 · 번짐 · 그라데이션 없음(M-03) |
| 묶음 라벨 | 「정식 과제」 · 「아이디어방」: 13px 500 `fg-muted` + 오른쪽 개수 `fg-subtle`, 위 1px `line` 구분 |
| 과제 행 | 14px `fg-secondary`, 한 줄 말줄임, 선택: 바탕 `surface` + 글자 `fg-strong` + `shadow-raised-pill`(지금 `inset 2px 0 0 brand` 왼쪽 띠 삭제, `AppShell.tsx:91`) |
| 지금 일하는 AI(`AiDock`) | 사이드바 아래 고정. 엔진 줄(청록 아이콘) · 내 AI 줄(파랑 아이콘) + 아래 `.light-sweep`. 아이콘 회전은 이 한 곳만(M-14) |

### 9.8 상단 바 · 페이지 머리

- 상단 바: 스크롤 0이면 바탕 없음(`canvas` 위). 내용이 밑으로 지나가면(`data-scrolled`) `glass` thin + 아래 1px `line`(그림자 대신 선). 높이 변화 없음.
- 페이지 머리(`PageHeader`): 제목 `t1` 700 `fg-strong`, 아래 설명 `t4 fg-muted` 한 줄(`readable`), 오른쪽 동작 단추(주 단추 하나 + 보조). **제목 왼쪽 3px 그라데이션 막대(`.page-t::before`, index.css:50) 삭제**, **위 작은 라벨(`eyebrow` 속성, ui.tsx:72) 삭제**. `bleed`일 때의 `AmbientBackdrop`(:79)은 쓰지 않는다(홈의 빛은 첫 패널 안 스튜디오 조명).
- 구역 제목(`SectionHead`): `t2` + 설명 `t4-sub fg-muted`.

### 9.9 떠 있는 층

| 층 | 바탕 | 그림자 | 반경 | 움직임 |
|---|---|---|---|---|
| 모달 | `surface` | `e4` | 16 | 250 · 180ms, scale .96(M-06) |
| 모달 뒷배경 | `scrim` 28% + 2px 흐림 | | | 모달과 같은 시간 |
| 오른쪽 상세 패널(`AdaptiveInspector` · `InspectorDrawer`) | `surface` | `e4`, 왼쪽 1px `line` | 데스크톱 16(떠 있는 서랍) | 260 · 200ms, 16px(지금 규칙) |
| 모바일 시트(vaul) | `glass-thick` | `e4` | 위 20 | vaul 기본 500ms |
| 팝오버 · 메뉴 | `glass-thick` | `e3` | 12 | 200 · 140ms, 누른 쪽에서 |
| 툴팁 | **어두운 잉크** `#111922` 94%, 글자 흰색 13px | `e2` | 6 | 150ms |
| 토스트 | `glass-thick` | `e3` | 12 | 400 · 200ms `ease`(M-07) |

- 툴팁만 어둡게 한다. 흰 화면 위 흰 툴팁은 어디서 떴는지 보이지 않는다(Apple · Linear 밝은 판과 같은 선택). 대비 16:1.
- 모달 머리: 제목 `t2`, 오른쪽 닫기(조용한 아이콘 단추, 「닫기」 `aria-label`), 아래 구분선 없음(여백 20px). 바닥: 오른쪽 정렬, 주 단추가 맨 오른쪽.
- 지금: 모달 9개 파일의 `bg-ink-900` · `bg-black/60`(예: `ScheduleCalendarPage.tsx:61-62`), `InspectorDrawer.tsx`, `AdaptiveInspector`, `--shadow-modal`.

### 9.10 코파일럿

taste `inspector` 스타일(「Lead with the active property beside the item」): 지금 보고 있는 과제 · 화면이 맨 위에 있고, 그 맥락에서 할 수 있는 일이 아래에 온다.

| 부분 | 규격 |
|---|---|
| 패널 | `glass-thick`, 반경 16(도킹 시 0, 왼쪽 1px `line`), 폭 400(도킹 420) |
| 머리 | 높이 52px, 「AX 코파일럿」 `t3` + 맥락 칩(「VCSEL 과제 · 개요」 `tag`), 오른쪽 도킹 · 닫기. 지금 머리의 `bg-gradient-to-r from-brand/15`(GlobalCopilot.tsx:597) 삭제 |
| 내 말 | 오른쪽 정렬, 바탕 `surface-sunken`, 글자 `fg`, 반경 12(오른쪽 아래 4) |
| AI 답 | 왼쪽 정렬, 바탕 없음, 글자 `fg`, 최대 폭 `readable`. 출처(엔진 청록 · 내 AI 파랑)는 답 위 `meta` 한 줄 + LED |
| 제안 · 할 일 카드 | `.card`(흰색), 오른쪽 「바로 실행」 보조 단추. 확인이 필요한 기록 변경은 지금처럼 확인 단추를 눌러야 반영 |
| 입력 | 7.1 (2) 가장자리 빛. 높이 44px(여러 줄로 자람), 보내기 단추 32px `accent-solid` 흰 화살표 |
| 떠 있는 버튼(FAB) | `glass` 알약, 높이 48px, 경계 1px `line`, 아이콘 `accent-strong`, 그림자 `e3`. 제안이 있으면 오른쪽 위 개수 배지(`warn`). 모바일은 「AI 비서」 글자 포함. 그라데이션 · 번짐 · hover 확대 삭제(M-04) |
| 말풍선 티저 | `glass` thin, 반경 16(오른쪽 아래 4), 글자 `fg`, 「바로 실행」은 `accent` 글자 단추 |

### 9.11 빈 화면 · 불러오는 중

- `Empty`: 160×120 선화(`EmptyArt.tsx` 12종) + 문장 `t4 fg-muted` + 다음 행동 단추 하나. 선화의 고정 hex(`EmptyArt.tsx:6-9` `BASE #71717A` · `DIM #52525B` · `TEAL #01B2BA` · `CORAL #E94F45`)를 변수로 바꾼다: `--illust-color` 밝은 `#A3ADB7`(어두운: 지금 `#8C97AA`), 새 `--illust-dim` 밝은 `#C9D1D8`(어두운 `#52525B`), `--illust-accent` 밝은 `#0C959C`(어두운 `#01B2BA`), 새 `--illust-alert` 밝은 `#D03D35`(어두운 `#E94F45`). 선화는 장식이라 대비 기준 대상이 아니다(옆 문장이 정보를 말한다). 그리는 애니메이션(`.art-draw`, index.css:351-358)은 빈 화면을 처음 볼 때만 의미가 있으므로 유지(드묾 → 즐거움 허용)하되 700 → 500ms.
- 스켈레톤(`.skel`): 바탕 `surface-sunken`, 1.4s 불투명 .55 ↔ 1(지금 리듬 유지). 실제 내용과 같은 높이로 그려 도착할 때 밀리지 않게 한다(impeccable 레이아웃 이동 검사 대상).
- 처음 쓰는 사람 안내(`OnboardingCard`): 단계 목록 하나(체크 원 + 글자)로 줄인다. 일러스트 카드 여러 장 금지.

### 9.12 차트

- Recharts에 넘기는 색은 CSS 변수 문자열(`fill="var(--chart-1)"`, `stroke="var(--chart-grid)"`). `StatusBreakdown.tsx:47`이 이미 `stroke="var(--chart-baseline)"`로 쓴다.
- 막대: 굵기 최대 16px, 위 모서리 반경 4(`radius={[4, 4, 0, 0]}`), 쌓기 조각 사이 2px 흰 간격(`stroke="rgb(var(--c-surface))" strokeWidth={2}`, 지금 `CostPanel`의 `stroke={SURFACE}` 방식 유지). 선: 2px, 점 8px 이상(hover 때만).
- 격자 가로선만(`vertical={false}`), 눈금 13px Pretendard `--chart-tick`(지금 `CostPanel`의 JetBrains Mono 눈금 교체).
- 범례: 계열 2개 이상이면 차트 위 왼쪽, 색 네모 10px + 글자 `fg-muted`. 4개 이하는 막대 끝 · 선 끝에 직접 이름 표시도 같이.
- 툴팁: 9.9의 어두운 툴팁, 합계 줄 `tabular-nums`.
- 「표로 보기」: 차트마다 오른쪽 위 조용한 단추 → 같은 자료를 표로(주황 · 초록 계열의 대비 경고 때문에 필수, 5.5).
- 애니메이션 없음(M-15). 지금 `CostPanel.tsx:15-19`의 `SURFACE` · `GRID` · `AXIS` · `TICK` 고정 hex와 `AdminMonitor.tsx`의 `TEAL` · `PERSONAL` · `STORE_COLORS`(:403)는 변수로.

### 9.13 달력 (FullCalendar)

- `.fc` 변수(index.css:126-133)를 의미 토큰으로 바꾼다: `--fc-border-color: rgb(var(--c-line))`, `--fc-page-bg-color: rgb(var(--c-surface))`, `--fc-neutral-bg-color: rgb(var(--c-surface-subtle))`, `--fc-neutral-text-color: rgb(var(--c-fg-muted))`, `--fc-today-bg-color: rgb(var(--c-accent-softer))`, `--fc-event-*`는 아래 층별 규칙, `--fc-button-*`는 9.1 보조 단추, `--fc-button-active-bg-color: rgb(var(--c-accent-solid))`, `--fc-highlight-color: rgb(var(--c-accent-100) / .6)`, `--fc-now-indicator-color: rgb(var(--c-danger-icon))`.
- 층 세 개(지금 구분 유지, 왼쪽 굵은 테두리 `border-left-width: 3px` 삭제):

| 층 | 바탕 | 경계 | 글자 | 아이콘 | 완료 |
|---|---|---|---|---|---|
| 과제 마일스톤 | `surface` | 1px `line-control` | `fg` | 깃발 14px `fg-muted` | 줄 긋기 + `fg-subtle` + 체크 `ok-icon` |
| 미팅 · 리뷰 | `accent-soft` | 없음 | `accent-900` `#07494D` | 사람 14px, 시각 `accent-800` `tabular-nums` | 불투명 .55 |
| 병목 · 지연 | 빗금 `repeating-linear-gradient(135deg, rgb(var(--c-warn-led) / .22) 0 6px, rgb(var(--c-warn-led) / .08) 6px 12px)` | 1px 점선 `warn-icon` | `warn` | 경고 14px | 해소: 바탕 없음 + 점선 `line-strong` + 줄 긋기 `fg-subtle` |
| 병목(예정일 초과) | 같은 빗금을 `danger-led`로 | 1px 점선 `danger-icon` | `danger` | 경고 14px | 같음 |

- 빗금 위 글자 대비: `warn` on 빗금 5.79:1, `danger` on 빗금 5.13:1(계산값, 5장).
- 오늘: 칸 바탕 `accent-softer`, 날짜 숫자를 `accent-solid` 바탕 흰 글자 알약으로. 지금의 위쪽 2px 그라데이션 막대 + 번짐(:347) 삭제.
- 공휴일 날짜 `danger` 글자, 다른 달 날짜 칸 바탕 `surface-subtle` + 글자 `fg-subtle`(지금 `rgb(0 0 0 / .18)` 대체).
- 월 제목 `t2`(지금 `.fc-toolbar-title` 1.2667rem 700 `#F8FAFC`). 요일 머리 13px 500 `fg-muted`, 월요일 시작(지금 `firstDay={1}` 유지).
- 연간 간트 빗금(`.gantt-hatch-amber/red`, :403-404)도 같은 빗금 규칙(더 촘촘한 3px 간격 유지).
- 기간 끌기 표시(`.span-drag-tip`, :396-397): 9.9 어두운 툴팁 규격, `.span-drag-edge`(:398-400) 색 `accent-icon`.

### 9.14 흐름도 (React Flow)

- 바탕 `canvas`, 점 격자 끔(`<Background>` 쓰지 않거나 `color="rgb(var(--c-line))" gap={24} size={1}`의 아주 옅은 점, impeccable `codex-grid-background` 회피를 위해 기본은 끔).
- 노드: `.card` 규격(흰 바탕 · 1px `line` · `e1` · 반경 12), 제목 `t4-sub` 600, 상태 칩. 선택: 경계 1.5px `accent-line` `#0C959C`. 실행 중: 아래 `.light-sweep`. 실패: 경계 `danger-icon` + 칩.
- 선: 기본 1.5px `line-strong`, 지나간 길 2px `accent-line`, 실행 중인 길 2px `run-icon`. 화살표 같은 색. 지금 `LivePipeline`의 `stroke: "#01B2BA", strokeWidth: 2.5`(test_platform_1150이 본다)는 `stroke: "var(--chart-team)"`, `strokeWidth: 2`로(13장).
- 노드 글자 13px 이상(지금 규칙 index.css:175 유지).

### 9.15 라이브 오피스 (낮 사무실)

어두운 밤 사무실 그림을 낮 사무실 색으로 다시 칠한다. 그림 구조 · 캐릭터 · 움직임 규칙(1.8.1 · 1.23.0)은 유지한다(결정 4, 16장).

| 요소 | 지금(밤) | 바꾼 뒤(낮) |
|---|---|---|
| 바닥 | 남색 | `#E7ECF0` |
| 벽 | 진남색 | `#DDE4EA` |
| 가구 | 회남색 | `#C9D2DB`, 윗면 `#D7DEE5` |
| 꺼진 화면 | 어두운 회색 | `#AEB8C2` |
| 켜진 화면(실행 중) | 청록 발광 | `accent-100` 면 + `accent-500` 1px 테두리(번짐 없음) |
| 방 조명(분위기) | 밝기 변화 | 창가 햇빛 사각형(`#FFFFFF` 40%)의 불투명도 변화, 500ms(지금 `.office-light` 규칙) |
| 말풍선 | `#1C1C21` 바탕 · `#3F3F46` 경계 | `surface` 바탕 · 1px `line-strong` · `e2`, 글자 `fg`, 오류는 `danger` 글자 + `danger-tint` 경계 |
| 일하는 점 3개 | `#73B956` | `run-icon` |

- 색은 `LiveOffice` 안 상수에 모아 두 테마 값을 둔다(그림 자료 hex는 설계 검사 허용 목록, 11장).
- 화면 밖 · 숨긴 탭 정지(`.office-paused`)는 유지한다.

### 9.16 아이콘

- lucide 그대로, 선 굵기 1.75(지금 규칙), 크기 16(단추 · 칩) · 18(메뉴 · 카드 머리) · 20(빈 화면 보조). 색은 글자 토큰(`fg-muted` 기본, 선택 · 강조 `accent-icon`, 상태 `*-icon`).
- 아이콘을 색 네모 안에 넣는 장식(`icon-tile-stack`: 둥근 색 상자 + 아이콘을 카드마다 반복)은 쓰지 않는다. 카드 머리 아이콘은 맨 아이콘.
- 공급자 로고(GPT · Claude, `assets/brand/providers/`)는 밝은 바탕용 판이 있는지 확인하고, 없으면 원본 그대로(로고 색 변경 금지, 1.8.1 결정).

### 9.17 초점 · 선택 영역 · 스크롤바

- 초점 윤곽: 2px `focus`(`#0C959C`, 흰 바탕 3.62:1), 2px 띄움. 지금 규칙(index.css:327) 값만 토큰으로. 어두운 칸(툴팁 안 단추 등)은 흰 윤곽.
- 글자 선택: `::selection { background: rgb(var(--c-accent-100)); color: rgb(var(--c-fg-strong)); }`.
- 스크롤바: 8px, 손잡이 `line-strong`, hover `line-control`. 지금 `#2A3142`(:123) 대체.

### 9.18 진행 막대 (`SegmentedTrackBar` · GPS 단계 막대 · `meter`)

진행 막대는 「지금 어느 단계인가」를 크기로, 「막힌 곳」을 무늬로 알린다. 색은 보조다. dataviz 검증기(`validate_palette.js --mode light --surface #FFFFFF`)로 확인한 결과: 완료 청록 `#0C959C`와 진행 초록 `#417429`는 정상 시각 ΔE 15.8 · 녹색약 15.4로 통과, 네 색 모두 흰 바탕 3:1 이상. 빨강 `#D03D35`과 호박 `#BB7704`는 정상 시각 ΔE 13.4, 빨강과 초록은 적색약 ΔE 5.3으로 색만으로는 구분이 안 된다. 그래서 「보완 필요」 칸에 빗금을 반드시 넣는다.

| 상태 | 지금 | 밝은 판 | 모양 |
|---|---|---|---|
| 완료 | `bg-seg-done` `#E4E4E7` | `accent-600` `#0C959C` | 높이 8px |
| 진행 중 | `bg-seg-run` `#73B956` + `seg-run-live` 흰 띠 | `run` `#417429` | **높이 12px**(현재 칸), 띠 없음(M-10) |
| 승인 대기 | `bg-seg-run`(진행 중과 같은 색이라 구분 안 됨) | `warn-icon` `#BB7704` | **높이 12px**(현재 칸) |
| 보완 필요 | `bg-seg-bad` `#E94F45` | `danger-icon` `#D03D35` + 45° 빗금(흰색 40%, 2px 선 · 4px 간격) | 높이 8px |
| 대기 | `bg-seg-todo` `#27272A` | `surface-press` `#E2E7EB` | 높이 8px |

```css
.seg-wrap { display: flex; align-items: center; gap: 2px; height: 12px; }
.seg-cell { height: 8px; border-radius: 2px; flex: 1; }
.seg-cell[data-current] { height: 12px; }
.seg-cell[data-status="conflict"] { background-image: repeating-linear-gradient(45deg, rgb(255 255 255 / .4) 0 2px, transparent 2px 4px); }
@media (forced-colors: active) { .seg-cell { forced-color-adjust: none; border: 1px solid CanvasText; } }
```

- 칸 사이 2px 흰 간격(dataviz 「인접 채움 사이 2px」). 반경은 2px(8px 높이에서 4px은 알약처럼 보인다).
- 각 칸의 `title`(지금 `segmentTip`)과 막대 전체 `aria-label`은 그대로. 옆 퍼센트 글자는 Pretendard `tabular-nums` `fg-secondary`(지금 `mono text-zinc-300`).
- 칸이 왼쪽부터 차오르는 등장(`.seg-cell` `fill-x`, index.css:291)과 칸별 `animationDelay`(SegmentedTrackBar.tsx:35)는 지운다. 표 행마다 수십 개가 동시에 움직이고 하루 수십 번 보는 화면이다(emil 빈도 표: 수십 번 → 줄이거나 없앰).
- GPS 단계 막대(`MorningDesk.tsx` `GpsCard`, `ProjectGpsBanner`)도 같은 규칙: 완료 `accent-600`, 현재 칸 12px `run`(차단이면 `danger-icon` + 빗금), 남은 칸 `surface-press`. 「내 단계」 표시는 칸 위 4px 점 `fg-strong`(지금 `bg-zinc-50`). 현재 칸의 청록 번짐 `shadow-[0_0_8px_rgba(1,178,186,0.6)]`은 지운다.
- 한도 · 비율 막대(`.meter`, index.css:308): 트랙 `surface-sunken` 6px, 채움 `accent-600`. 80% 이상이면 채움 `warn-icon`, 100% 이상 `danger-icon` + 막대 옆 글자(「한도 초과」). 채움은 `transform: scaleX(var(--meter))`, 300ms `--ease-out`(M-15). 지금 `--grad-brand` 그라데이션 채움은 지운다.
- 긴급업무 진행 막대(`UrgentTaskPanel.tsx:331-334` `from-brand to-[#2DD4BF]` 그라데이션)도 `.meter`로 바꾼다.


---

## 10. 화면별 적용안

각 절은 같은 순서로 쓴다: **스타일**(taste가 고른 대시보드 스타일과 그 규칙 원문) → **지금**(파일 · 줄) → **바꾼 뒤**(구역 표) → **빛** → **움직임** → **지울 것** → **수용 기준** → **시험**(기존 단정이 걸린 화면만 적었다. 화면별 새 단정은 13.2). 구역 표의 「바꾼 뒤」 값은 5 ~ 9장의 토큰 · 컴포넌트 이름을 쓴다. 9장 규격과 다르게 적은 곳은 그 화면만의 예외다.

taste 스타일 원문은 `skills/taste-skill/library/styles.json`(bada7b7)에서 그대로 옮겼다. `opening`은 첫 화면 배치, `turn`은 상태가 바뀔 때의 규칙, `phone`은 좁은 화면 규칙이다.

### 10.0 모든 화면에 공통

| 부분 | 규칙 |
|---|---|
| 뼈대 | 사이드바(9.7) · 상단 바(9.8, 스크롤 시 유리) · 페이지 머리 · 본문(`.page-wrap`: 최대 1440px, 좌우 28px, 위아래 24px, 구역 간격 24px. 모바일 16px · 16px · 16px) |
| 페이지 머리 | 제목 `t1` + 설명 한 줄 `t4 fg-muted` + 오른쪽 동작. 동작은 **주 단추 하나 + 보조 단추 둘까지**, 그 이상은 「더보기」 메뉴. `eyebrow` · `bleed`(AmbientBackdrop) · 제목 왼쪽 막대는 쓰지 않는다(9.8) |
| 구역 순서 | ① 사람이 판단할 일 → ② 지금 하는 일 → ③ 참고 · 기록. taste `triage-desk` · `switchboard`의 공통 원칙(판단 대상이 먼저, 범위 · 상태가 위) |
| 탭 | 「장소를 바꾸는」 탭은 밑줄형 페이지 탭, 「같은 자료의 보기를 바꾸는」 선택은 분할 선택(9.4). **탭 안에 또 탭을 두지 않는다.** 세 번째 단계가 필요하면 왼쪽 목록(데스크톱) · 선택 상자(모바일)로 바꾼다 |
| 숫자 | Pretendard `tabular-nums`. 단위는 숫자 뒤 한 칸 띄움 없이 작은 글자(`3`건, `12.5` mm) — 6.4 |
| 상태 | LED(정적) + 글자. 색만으로 말하지 않는다 |
| 빈 화면 · 오류 | 9.11. 오류 문구는 「무엇이 안 됐는지 · 왜 · 다음 행동」 세 부분(기준서 Platform 원칙 「실패 시 원인과 다음 행동을 안내한다」) |
| 예시 문구 | 입력란 예시(placeholder) · 안내 문구의 이름 · 주소 · 전화는 합성 값만 쓴다. 실제 사람 · 회사 메일 · 번호를 넣지 않는다 |
| 모바일 | 10.13 껍데기 규칙. 각 화면 절의 「모바일」 줄은 그 화면만의 차이 |

새로 만드는 공통 컴포넌트(PR-3 · PR-4):

| 이름 | 파일 | 하는 일 |
|---|---|---|
| `PageTabs` | `components/PageTabs.tsx` | 밑줄형 페이지 탭(9.4). `SegTabs`와 같은 키보드 규칙(←/→/Home/End, `role="tablist"`), 밑줄은 움직이지 않음 |
| `SubNav` | `components/SubNav.tsx` | 세 번째 단계 구역 목록. 데스크톱 ≥1024px는 왼쪽 220px 세로 목록(`aria-current`), 그보다 좁으면 `<select>` 하나 |
| `Led` | `components/ui.tsx`에 추가 | `<span className="led" data-tone=… aria-hidden />` + 선택적 `sr-only` 글자(M-08) |
| `Meter` | `components/ui.tsx`에 추가 | 9.18 `.meter`. `value` · `max` · `tone` 자동(80% · 100%) |
| `useScrolled` | `hooks/useScrolled.ts` | 상단 바 `data-scrolled`(7.3) |
| `useOffscreenPause` | `hooks/useOffscreenPause.ts` | 화면 밖 빛 정지(7.1 (4)) |

### 10.1 내 업무 데스크 (현황 홈 기본 보기)

- **스타일**: `triage-desk` — opening 「Group by reason beside one open case. Show known owner and age. Reserve warmth for exceptions.」, turn 「Show destination. Hold the next case at eye level. Retries must act only once.」, phone 「Short queue by one case. Return to the next row. Allow taps.」 협조 요청 묶음은 `inbox`(「Pair evidence and decision in a full column. Show the next request at the edge.」).
- **지금**: `components/MorningDesk.tsx`(머리 · 브리핑 · 입력 130-200, 집중 TASK 203-233, 참여 과제 GPS 236-249, 작업함 252-257, 협조 요청 259-275, 배치 277-293, `FocusCard` 299-347, `GpsCard` 349-393), `pages/StatusHome.tsx:117-121`(보기 전환) · `:231`(머리) · `:251`, `components/BackgroundJobTray.tsx`, `components/CollabCard.tsx`.
- **시안**: [현황 홈](mockups/light_redesign/home.html). 시안의 숫자 「판단 대기 · 이번 주 마감」과 「이번 주 일정」 카드는 배치를 보이려고 넣은 예다. 구현은 지금 데스크 응답(`/api/me/morning-desk`)에 있는 값만 쓴다. 새 API는 만들지 않는다.

「reason으로 묶기」는 왼쪽 열의 세 패널 순서로 구현한다. 서버가 정한 각 목록 안의 순위는 바꾸지 않는다.

| 순서 | 구역 | 지금 | 바꾼 뒤 |
|---|---|---|---|
| 1 | 페이지 머리 | `PageHeader bleed eyebrow="선행연구팀 AX · 오늘"`, 설명 끝에 갱신 시각 | 제목 「현황 홈」, 설명 「과제 · 승인 · 병목 · AI 작업을 한눈에 봅니다.」, 설명 오른쪽 끝 `t5 fg-subtle` 「9:12 갱신」. 오른쪽 단추: 보조 「병목·지연 보고」 · 보조 「새 아이디어방」 · 주 「새 과제」 |
| 2 | 보기 전환 | `SegTabs` 내 업무 데스크 · 팀 전체 현황 | 그대로(분할 선택 9.4, M-02). 머리 바로 아래 왼쪽. 선택은 `rdax.homeTab`에 저장(지금 동작) |
| 3 | 첫 패널(`data-desk="hero"`) | 메시 그림 + 3색 hex 그라데이션 + 청록 25% 경계, 날짜 머리글(`tracking-wide`), 알약 3개, 그 안에 브리핑 상자 · 입력 · 칩 | `.light-studio` 패널 하나, 안쪽 24px(모바일 16). ① 인사 `t2 fg-strong`(지금 문구 그대로: 「{이름}님, 좋은 아침입니다」 등) ② 요약 한 문장 `t4 fg-secondary` — 브리핑 첫 항목의 `reason`(없으면 줄 없음) ③ 숫자 3개 `dl`(집중 TASK · 진행 과제 · AI 작업): 라벨 `t5 fg-muted` 위, 숫자 `t2` 650 `fg-strong` 아래, 칸 사이 1px `line` 세로선, 알약 모양 없음 ④ 「AI에게 바로 시키기」 입력 `.light-edge`(높이 44, 왼쪽 `Sparkles` 18px `accent-icon`, 오른쪽 보내기 단추는 36px 정사각 `accent-solid`) ⑤ 추천 칩 최대 3개(`chip`, 앞 아이콘 `accent-icon`). 날짜 머리글은 지운다(사이드바 서울 시계 · 머리 갱신 시각과 겹침, 6.5) |
| 4 | 내 답이 필요한 협조 요청(`data-desk="collabs"`) | 첫 패널 아래 전체 폭, `border-brand/35` | 왼쪽 열 맨 위 패널(있을 때만). 머리 「내 답이 필요한 협조 요청」 `t3` + 오른쪽 개수 칩(`data-tone="accent"`) + 보조 글자 「합의되면 일정 · 할 일에 등록」 `t5 fg-muted`. `CollabCard`는 패널 안 행(테두리 상자 아님, `divide-line`): 요청자 · 경과 시간(「이수민 · 2일 전」) → 요청 내용 → 근거(과제 · 기한) → 동작 줄. 경계는 기본 `line`(청록 경계 지움) |
| 5 | 오늘 먼저 볼 일 | 첫 패널 안의 상자(카드 안 카드 안 카드) | 왼쪽 열 두 번째 패널로 꺼낸다. 머리 「오늘 먼저 볼 일」(팀장: 「팀 판단과 오늘의 우선순위」) + 개수. 행: 앞 LED(`level 0`이면 `danger`, 아니면 없음) → 과제 이름 `t5 fg-muted` · 제목 `t4` 600 `fg-strong`(한 줄) → 이유 `t4-sub fg-secondary`(두 줄까지). 오른쪽 「오늘 숨김」 조용한 단추. 지금 `text-rose-300` 과제 이름 색칠은 LED로 대신한다(「Reserve warmth for exceptions」). 「일일·주간 업무 초안」 `details`는 패널 바닥 `Disclosure`로, 안의 「오늘 할 일 · 최근 7일」은 분할 선택, 초안 글은 `surface-subtle` 칸 안 `t4`(`pre`의 `font-sans` 유지) |
| 6 | 오늘의 집중 TASK(`data-desk="focus"`) | 패널 + `FocusCard`(바탕 `#0C1017`, 왼쪽 3px 색 띠 `w-[3px]` · `bg-rose-400` · `bg-amber-400`) | 왼쪽 열 세 번째 패널. 카드 상자 대신 패널 안 행(`divide-line`, 행 안쪽 16px). 1줄: 종류 칩(`data-tone`: 병목 `danger` · 마감 `warn` · 단계 `neutral` · 승인 `accent`) · 과제 이름 링크 `fg-muted` · 오른쪽 D-day `tabular-nums fg-secondary`(지난 기한만 `danger`). 2줄: 제목 `t3` 600 `fg-strong` `line-clamp-2 break-keep`(지금 `text-[15.5px]` 대체). 3줄: 이유 `t4-sub fg-muted`. 4줄: 「완료 시 → 다음 단계 · 담당」 `tag`(`accent-soft` 바탕 · `accent` 글자, 지금 `bg-[#01B2BA]/10`). 5줄: AI 단추들 보조(`btn-secondary`), 오른쪽 「단계 완료 · 다음 전환」 보조 → 한 번 누르면 주 단추 색 + 「한 번 더 누르면 전환합니다」(지금 두 번 누르기 동작 유지, 색만 150ms `ease`). 왼쪽 색 띠는 지운다(impeccable `side-tab`) |
| 7 | 참여 과제 GPS(`data-desk="projects"`) | 패널 + `GpsCard`(`SpotlightCard`) | 오른쪽 열 패널. `GpsCard`는 `SpotlightCard` 그대로(이 화면의 포인터 광원). 과제 이름 `t4` 600 `fg-strong`, 오른쪽 퍼센트 `tabular-nums` 600 `fg-strong`(청록 글자 지움), 「최종 산출물 · …」 `t4-sub fg-secondary`(깃발 아이콘 `fg-subtle`), 단계 막대 9.18, 현재 단계 줄 `t5 fg-muted` |
| 8 | AI 작업함(`data-desk="jobs-wrap"`) | `BackgroundJobTray` + `BorderBeam`(청록 → 하늘 4.5초) | 오른쪽 열 카드. 실행 중 작업이 하나라도 있으면 `BorderBeam`(청록 한 색 6초, M-09, 화면에 하나). 실행 중 항목마다 아래 `.light-sweep`(엔진 청록 · 내 AI 파랑, `data-source`), 승인 대기는 정지한 호박 선 + 「PC에서 승인」 보조 단추. 끝난 항목은 `fg-muted` 한 줄 + 「열기」 |

- **배치**: 데스크톱은 첫 패널(전체 폭) → 두 열 `md:grid-cols-[minmax(0,65fr)_minmax(0,35fr)]`(지금 비율 유지) 간격 24px. 왼쪽 열 = 4 · 5 · 6, 오른쪽 열 = 7 · 8. 모바일은 지금 순서 `{collabBox}{hero}{focus}{gps}{tray}`를 유지하고, 「오늘 먼저 볼 일」은 첫 패널 바로 다음에 둔다(시험이 보는 순서 문자열은 그대로).
- **turn 규칙 적용**: 「Show destination」 — 집중 TASK 단추를 누르면 어디로 가는지(「과제 계획으로 이동」) 단추 이름이나 `title`에 적는다. 「Hold the next case at eye level」 — 항목을 처리하면 그 자리에 다음 항목이 올라오고 스크롤 위치는 유지(지금 `load()` 뒤 목록 교체 그대로, 스크롤 복원 확인만). 「Retries must act only once」 — 전환 단추 · AI 단추는 요청 중 `disabled`(지금 `busy`)를 유지한다.
- **빛**: 스튜디오(첫 패널) · 가장자리(명령 입력) · 포인터(GPS 카드) · 광선(AI 작업함, 실행 중일 때) · 쓸기(실행 중 항목). 예산(7.2) 안이다.
- **움직임**: M-01(GPS 카드 들림 제거) · M-02 · M-09 · M-10 · M-11(데스크 새로고침으로 바뀐 행 `.is-changed`) · M-13. 숫자 3개는 바뀔 때 `AnimatedNumber`의 짧은 색 표시만(M-11), 세어 올라가는 효과 없음(시험이 금지).
- **지울 것**: `hero-mesh-dark` 그림, `from-[#0B1218]/90 via-[#0C1017]/95 to-[#090B10]`, `border-[#01B2BA]/25`, 날짜 머리글, 알약(`rounded-full border-white/[0.08] bg-white/[0.04]`), 브리핑 상자의 `bg-ink-950/60`, 입력 `bg-[#090B10]/80`, 칩 `border-[#01B2BA]/30 bg-[#01B2BA]/[0.06]`, `FocusCard`의 `bg-[#0C1017]` · 3px 띠, `text-[15.5px]`, GPS 막대 번짐 그림자.
- **수용 기준**: 1440×900에서 첫 패널과 왼쪽 열 첫 패널 머리가 첫 화면에 보인다. 한 화면의 주 단추는 「새 과제」와 명령 입력의 보내기 둘뿐이다. 따뜻한 색(호박 · 빨강)은 지난 기한 · 병목 · 차단에만 있다. 390px에서 가로 넘침 0, 집중 TASK 제목이 두 줄 안에서 끊기지 않는다(`break-keep`).
- **시험**: `test_v33_copilot_desk.py:302-306`의 hex 문자열을 새 클래스로 바꾼다(13장). `data-desk` 속성, 인사 세 문구, 「집중 TASK」 · 「진행 과제」 · 「AI 작업」 · 「오늘의 집중 TASK」 · 「완료 시」 · 「참여 과제 GPS」 · 「한 번 더 누르면 전환합니다」 · `SpotlightCard` · `<BorderBeam` · `<BackgroundJobTray` · `line-clamp-2 break-keep` · 두 열 비율 · `api.planHandoff(` · `askCopilot(` · 모바일 순서 문자열은 그대로 남는다.

### 10.2 팀 전체 현황

- **스타일**: `switchboard` — opening 「Set scope and status over a full-width task. Use tabs for distinct views.」, turn 「Hold scope steady. Keep scroll, sort and filters per view. Announce loading and stale data.」, phone 「Wrap context. Name the view. Collapse long lists to one selector.」 팀 펄스 행렬은 `roster`(「Pin resources beside a pale grid. Map time or capacity to position. Mark conflicts by texture and text.」).
- **지금**: `pages/StatusHome.tsx`(KPI 칸 52-65, 머리 231, 첫 줄 251-258, KPI 263-276, 정식 과제 표 278-385, 팀 펄스 387), `components/AttentionList.tsx`, `DailyBriefingCard.tsx`, `StatusBreakdown.tsx`, `TeamPulseMatrix.tsx`.

| 순서 | 구역 | 지금 | 바꾼 뒤 |
|---|---|---|---|
| 1 | 범위 줄 | 보기 전환 + 설명 안 갱신 시각 | 보기 전환 오른쪽에 범위 · 상태: 「선행연구팀 · 정식 과제 n · 아이디어방 n」 `t5 fg-muted` + 갱신 시각. 마지막 갱신이 90초 넘게 지나면 `warn` 칩 「갱신 지연 · n분 전」(「Announce … stale data」, 지금 `updatedAt` 값으로 계산하는 화면 쪽 작은 추가) |
| 2 | 지금 확인할 항목(`AttentionList`) + 오늘 할 일(`DailyBriefingCard`) | 1.35 : 1 두 카드 | 비율 유지. `AttentionList` 패널이 이 보기의 첫 패널이라 `.light-studio`를 쓴다. 행 앞 LED(사유별 `danger` · `warn` · `accent`) + 사유 칩 + 과제 · 담당 · 경과. 기준 설명(`criteria`)은 머리 오른쪽 `ⓘ` 툴팁으로 옮긴다(지금 본문 위 긴 회색 글) |
| 3 | KPI 6칸(`KpiCell`) | `SpotlightCard` + 위쪽 2px 그라데이션 경고 선 + 숫자 상태색(`text-danger` · `text-warn` · `text-run`) + 모노 숫자 | `SpotlightCard`(이 보기의 포인터 광원). 라벨 `t5 fg-muted` 왼쪽, 누를 수 있으면 오른쪽 `ArrowUpRight` 16px `fg-subtle`(hover `accent-icon`). 숫자 `t6-kpi` Pretendard 650 `fg-strong` + 단위 `t5 fg-muted`. 경고는 숫자 색이 아니라 라벨 줄 아래 칩(「게이트 승인 2」 `danger`, 「최장 D+5」 `warn`). 그라데이션 선 삭제. `tone` 속성은 칩 색으로만 쓰고 기본값 `text-white`는 지운다(밝은 판에서 숫자가 사라지는 결함) |
| 4 | 정식 과제 패널 | `sec-h` + 상태 분포 막대 + 표(머리 `eyebrow`) | 머리 「정식 과제」 `t2` + 개수 칩 + 필터 칩(「진행 중만 보는 중 · 전체 보기 ×」) + 오른쪽 트랙 선택. 상태 분포(`StatusBreakdown`): 애니메이션 없음, 막대 `chart` 토큰, 선택 막대 `accent-line` 외곽. 표는 9.6(머리는 `.eyebrow` 그대로, 규칙이 13px 500 `fg-subtle` · 자간 0으로 바뀜(6.5), 행 44px, hover `surface-hover`), 진행 열은 9.18 막대, 상태 열은 `StatusMark` + 글자. 코드 열 `mono` 유지(ID라서) |
| 5 | 팀 펄스(`TeamPulseMatrix`) | 어두운 칸 색 단계 | `roster`: 사람 이름 열 고정(`position: sticky; left: 0; background: surface`), 칸 바탕 `surface` + 1px `line` 격자(옅게), 활동량은 `accent-50 → accent-300` 4단계 순차 색(한 색상 밝음 → 짙음, dataviz 순차 규칙), 충돌 · 과부하 칸은 빗금 + 칸 안 글자(「3건 겹침」). 0과 기록 없음 구분: 0은 빈 칸, 기록 없음은 `—` |

- **turn 규칙 적용**: 보기를 데스크 ↔ 팀으로 바꿔도 팀 보기의 스크롤 · 정렬 · 필터(상태 · 트랙)를 기억한다(지금 상태 필터는 컴포넌트 상태라 데스크로 갔다 오면 풀림 → `sessionStorage` `rdax.teamFilters`에 저장하는 작은 추가). 불러오는 중에는 표 자리 `SkeletonRows`, 실패하면 표 위 오류 줄(9.11).
- **phone**: 범위 줄은 두 줄로 감싸고, 트랙 필터는 선택 상자 하나, 표는 카드 목록(지금 `MobileStatusHome` 구조, 10.13).
- **빛**: 스튜디오(지금 확인할 항목 패널) · 포인터(KPI 칸). 실행 중인 과제 행은 진행 막대의 현재 칸 크기로만 알리고 쓸기 선은 넣지 않는다(표 행마다 선이 흐르면 화면 전체가 움직인다).
- **움직임**: M-01 · M-11(숫자 · 행 변경 강조) · M-15(분포 막대 · KPI 애니메이션 끔).
- **지울 것**: `PageHeader`의 `eyebrow` · `bleed`, KPI 그라데이션 선, 숫자 상태색, `metric`(모노 흰 숫자), `divide-white/[0.05]`.
- **수용 기준**: KPI 숫자 6개가 모두 `fg-strong`으로 보인다. 필터를 고른 뒤 데스크 → 팀으로 돌아와도 필터가 남아 있다. 표 행 높이 44px, 1440에서 과제 10행이 첫 화면 아래 한 번 스크롤 안에 들어온다.
- **시험**: `test_v3_phase3_morning_desk.py:220-224`(보기 전환 문자열 · 기본값 · `<MorningDesk` 2회)는 그대로.

### 10.3 과제 작업실

- **스타일**: 화면 전체는 `folio` — opening 「Inset one broad document. Align result with source and action.」, turn 「Briefly highlight changed sources. Pair open issues and fixes with the result.」, phone 「Cut margins first. Wrap values with units. Follow evidence with action.」 탭마다 다른 스타일을 하나씩 더한다(아래 표).
- **지금**: `pages/ProjectWorkspace.tsx`(머리 260-334, 작업 GPS 336-360, 아이디어방 발의 361-388, 탭 389-405, 탭 내용 406-452, 모바일 도구 시트 460-515), `ProjectGpsBanner.tsx`, `AiWorking.tsx`, `IdeaRoomPanel.tsx`, `ProjectDialogPanel.tsx`, `PlanReviewBoard.tsx`, `ArtifactStudio.tsx`, `EngineeringStudio.tsx`, `ArtifactLibrary.tsx`, `LivePipeline.tsx`(10.11), `ExternalWorkBar.tsx`, `SlackDeliveryBar.tsx`, `Workspace.tsx`.
- **시안**: [과제 작업실](mockups/light_redesign/project.html).

머리와 공통 줄:

| 구역 | 지금 | 바꾼 뒤 |
|---|---|---|
| 과제 머리 | 제목(고치기) + 채널 + 코드 칩, 설명, 한 줄에 PM 선택 · 트랙 · 생성 당시 버전 · 신호 · 단계 · 갱신 · Slack 링크 · 외부 작업 | 1줄: 제목 `t1`(고치기 단추는 hover · 초점 때만 보이는 연필 아이콘) + 코드 `tag mono` + 병목 칩. 2줄: 설명 `t4 fg-muted`. 3줄: `dl` 가로 목록 — PM(선택) · 트랙 · 단계(「2/4단계」 `tabular-nums`) · 신호(`StatusMark`) · 갱신(「3시간 전」). 라벨 `t5 fg-muted`, 값 `t4-sub fg`. 오른쪽: Slack 스레드 · Canvas는 조용한 링크 단추, `ExternalWorkBar`는 보조 단추. 「생성 당시 Platform v… · AX Engine v…」는 3줄 끝 `ⓘ` 팝오버로 옮긴다(등록 시점 release 기록은 남기되 매일 보는 줄에서 뺀다) |
| GPS 줄(`ProjectGpsBanner`) | 머리 안 | 머리 바로 아래 한 줄 칸(`surface-subtle`, 반경 12): 「현재 집중 TASK」 · 단계 · 최종 산출물, 오른쪽 「과제 계획 열기」. 단계 막대 9.18 |
| 단계 표시(`TrackStepper`) | 머리 안 | GPS 줄 아래. 단계 원 24px: 완료 `accent-solid` + 흰 체크, 현재 `surface` + 2px `run-icon` 고리 + 이름 600, 남은 단계 `surface-sunken` + `fg-subtle` 숫자. 연결선 1px `line-strong`, 완료 구간 `accent-line` |
| AI 진행(`AiWorking`) | 머리 안 카드 | 단계 표시 아래 한 줄 카드: 주체(엔진 · 내 AI) 아이콘 + 「HW 엔지니어가 회로 구현안을 쓰는 중 · 2/4」 + 경과 시간, 아래 `.light-sweep`(`data-source`). 승인 대기는 호박 정지 선 + 「PC에서 승인 필요」 |
| 작업 GPS 패널 | `strong text-brand-ink` 제목의 패널 | 머리 「작업 GPS」 `t3` + 마지막 실행 상태 칩 + 오른쪽 보조 「실행 이력 · 재시도」. 「최근 완료」 줄은 `t5 fg-muted`. PPT 승인 단추는 주 단추. 「기술 확정 · 설계 실행」 입력 줄은 패널 바닥 구분선 아래 |
| 탭 | 데스크톱 `SegTabs`(분할 선택), 모바일 알약 | 데스크톱은 `PageTabs`(밑줄형): 「개요 · 근거」 「과제 계획」 「목표 · 입력자료 · 산출물」 「세부 산출물」 「AI 분석 흐름도」. 안 읽은 의견 수는 탭 이름 뒤 개수 칩(`accent-soft` · `accent`). 오른쪽 트랙 선택(작은 `input`). 모바일은 알약 구조 유지, 선택 `surface` + `line-strong` + `fg-strong`, `active:scale-95` 지움(M-13) |

탭별:

| 탭 | 더하는 taste 스타일 | 바꾼 뒤 |
|---|---|---|
| 개요 · 근거 | `folio` + `inbox`(과제 대화) | 아이디어방(진행 중 과제는 보관 상태로 접힘) → 두 열 `xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]`(지금 비율). 왼쪽 「프로젝트 개요서」: 문서 한 장처럼 `surface` 패널, 안쪽 28px, 본문 `markdown`(70ch), 항목 제목 `t3`, 갱신 시각 머리 오른쪽. 오른쪽: 과제 대화(`ProjectDialogPanel`, 입력 `.light-edge`) · 근거 목록(등급 칩 A `accent` · B `neutral` · C `warn` + 출처 이름). 바뀐 근거는 900ms 강조(M-11, 「Briefly highlight changed sources」). 개요서 항목 옆에 그 항목을 받친 근거 번호를 맞춰 둔다(「Align result with source」, 지금 인용 표시 그대로) |
| 과제 계획 | `editions` — 「Compare from one origin on neutral ground. Set version, owner and decision outside.」 / turn 「Share zoom and position. Link notes to revisions. Flag stale reviews before action.」, AI 재정리 비교는 `audit` — 「Align old and new per field. Mark changes by shape and one accent.」 / turn 「Apply only the choice. Update open counts and totals. Offer original and undo.」 | 계획 보드(`PlanReviewBoard`) 위 줄에 판 · 담당 · 결정: 「v3 · 확정 · 팀장 김 · 12/18」 + 판 선택. 단계 행: 순번 · 이름 `t4` 600 · 담당 · 기간 · 산출물. 의견은 해당 판에 묶여 단계 오른쪽 말풍선 수 → 펼치면 의견 목록. 팀장 의견은 지금처럼 「은은한 남색」으로 구분한다: 의견 칸 바탕 `lead-tint`, 「팀장」 칩(`lead-tint` 바탕 · `lead` 글자 · 1px `lead-line`), 이름 600(5.3 끝). AI 의견은 이름 「AI」만 `accent` 글자, 일반 의견은 바탕 없음. 지금 세 종류에 붙은 왼쪽 띠(`border-l-2` · `border-l`, PlanReviewBoard.tsx:105-107)는 모두 지운다(impeccable `side-tab`). 답글은 `ml-6` 들여쓰기와 `CornerDownRight` 아이콘으로만 표시. AI 재정리 결과는 항목별 이전 · 이후 두 열, 바뀐 글자는 `+` · `−` 기호와 `accent` 밑줄 하나로(색 상자 칠하지 않음). 「적용」 · 「원래대로」 단추, 적용하면 남은 의견 수를 같이 갱신. 확정 후 의견이 달린 판에는 「확정 뒤 의견 2건」 `warn` 칩(「Flag stale reviews before action」) |
| 목표 · 입력자료 · 산출물 | `editions`(산출물 판) + `worktop`(공학 스튜디오) — 「Fill the screen with the work. Align tools left. Mark selection in place and in text.」 / turn 「Open tools at the selection. Hold work still. Preview with undo. Return focus on close.」 | `ArtifactStudio`: 산출물 이름 + 판 이름 선택(위), 메모 · 정정 목록(아래), 동작 단추는 작업물 위에 겹치지 않게 머리 줄에(「Keep actions off the work」). `EngineeringStudio`: 회로도 · 시뮬레이터 · 실험 시트가 패널 폭을 다 쓰고, 확대 · 축소 · 원래대로 도구는 왼쪽 위 세로 줄(`surface` · 1px `line` · 반경 8). 회로도 무대 `surface-sunken` + 1px `line`(지금 `bg-[#0A0E18]` + `blueprint-dot-grid.svg` 점 격자 지움, 그림 자체의 흰 바탕 · 안쪽 여백은 유지). 엔진이 만든 그림 · HTML 시뮬레이터의 색은 바꾸지 않는다(Engine 산출물, 이 계획 범위 밖) |
| 세부 산출물 | `directory` — 「Align record title and index rows. Mark selection in text and color.」 / turn 「Switch in place. Keep search and scroll. On removal focus the next record. Offer undo.」 | `ArtifactLibrary`: 왼쪽 목록(이름 · 종류 · 판 · 갱신) · 오른쪽 상세. 선택 행은 `accent-softer` 바탕 + 이름 600 + 「선택됨」 `sr-only`. 지울 때 다음 항목에 초점 |
| AI 분석 흐름도 | `handover` | 10.11 |

- **phone**: 「Cut margins first」 — 모바일 과제 화면은 좌우 여백 16 → 12px, 패널 안쪽 16 → 12px. 「Wrap values with units」 — 수치 · 단위가 한 덩어리로 줄바꿈(`white-space: nowrap`을 「3.7 V」 같은 값에만). 「Follow evidence with action」 — 근거 카드 바로 아래 해당 동작 단추.
- **빛**: 가장자리(과제 대화 입력) · 쓸기(`AiWorking`, 흐름도의 실행 단계). 스튜디오 · 포인터 · 광선 없음.
- **움직임**: M-02(모바일 알약은 움직임 없음) · M-06(PromoteModal 등) · M-10 · M-11 · M-13.
- **지울 것**: 머리의 `text-zinc-*` · `text-brand` 아이콘 색(PM 아이콘 `fg-subtle`), `chip num font-mono`의 모노(코드만 모노), 탭 배지 `bg-brand/25`, 회로도 무대 점 격자, `bn-tag`(→ 9.3 칩).
- **수용 기준**: 1440에서 머리 3줄 + GPS 줄 + 탭이 첫 화면 위쪽 절반 안에 든다. 페이지 탭 밑줄은 움직이지 않고 탭 전환이 즉시다. 키보드로 탭 ←/→ 이동, 탭 패널 `aria-labelledby` 연결.
- **시험**: `test_platform_1230.py:194`(`<SegmentedTrackBar fluid pct={pct}` 있음 · `to-[#38BDF8]` 없음) 그대로 통과. `test_v3_phase2_plan_gps.py:380`의 「최종 산출물」 · 「현재 집중 TASK」 · 「맞춤 계획으로 전환」 문구 유지.

### 10.4 일정 및 달력

- **스타일**: `agenda` — opening 「Align times by a wide booking lane. Size by known duration only. Mark conflicting entries.」, turn 「Keep time fixed across resources and days. Preview gaps and affected neighbors before save.」, phone 「Show a day and next gap. Group names, times and conflicts. Restore position.」 연간 간트는 `roster`(10.2 원문, turn 「Preview displaced work and free space before commit. Restore both on cancel.」, phone 「List times and capacity by day or group. Show conflicts before confirming a move.」).
- **지금**: `pages/ScheduleCalendarPage.tsx`, `AnnualGanttView.tsx`, `RangeSummary.tsx`, `hooks/useMonthSpanDrag.ts`, `index.css:126-173`(FullCalendar 변수 · 층) · `:331-347`(달력 움직임) · `:395-404`(끌기 · 간트 빗금).
- **시안**: [달력](mockups/light_redesign/calendar.html) · 상세 서랍은 같은 파일 `#insp`.

| 구역 | 바꾼 뒤 |
|---|---|
| 도구 줄 | 왼쪽: 「오늘」 보조 단추 · ‹ › 조용한 아이콘 단추 · 달 제목 `t2`(「2026년 12월」). 가운데: 보기 분할 선택(월간 · 주간 · 목록 · 연간). 오른쪽: 층 토글 칩 3개(「일정」 「마일스톤」 「병목」, `aria-pressed`, 켜지면 `accent-soft` 바탕 · `accent` 글자 · 체크 아이콘) · 과제 선택 · 담당 선택 · 주 단추 「일정 등록」. 시안처럼 필터를 도구 줄 한 곳에 모은다 |
| 긴급 띠 | 도구 줄 아래, 열린 병목이 있을 때만: `warn-tint` 칸 한 줄 — LED `warn-led` + 「가장 급한 병목 · 드라이버 IC 납기 D+2 · VCSEL」 + 오른쪽 「열기」(상세 서랍). 둘 이상이면 「외 2건」 |
| 달 칸 | 칸 바탕 `surface`, 격자 1px `line`. 주말 칸 `surface-subtle` 55%. 다른 달 칸 `surface-subtle` + 날짜 `fg-disabled`. 공휴일: 날짜 `danger` + 이름 `t5 danger`(「성탄절」). 오늘: 칸 `accent-softer` + 날짜를 `accent-solid` 22px 원 안 흰 글자. 지금 오늘 칸 `::before` 번짐(index.css:347 부근) 지움 |
| 일정 층 3종 | 마일스톤: `surface` + 1px `line-strong` + 앞 아이콘(완료 `check` `ok-icon`, 예정 `◆` `accent-icon`), 글자 `fg`. 지금 왼쪽 3px 띠(`border-left`) 지움. 회의: `accent-softer` 바탕 + `accent-strong` 글자 + 사람 아이콘. 병목: `warn-tint` 바탕 + 45° 빗금 `warn` 18% + `alert` 아이콘 + `warn` 글자, 빨간 병목은 `danger-tint` · `danger` 빗금. 「Size by known duration only」 — 기간이 있는 일정만 여러 칸에 걸쳐 그리고, 기간을 모르는 일정은 하루 칸 한 줄 |
| 겹침 | 같은 담당이 같은 시간에 두 일정이면 두 일정 모두 오른쪽 위 `danger` 점 + 상세에 「겹침: 12/23 15:30 리뷰」(「Mark conflicting entries」) — 지금 데이터(담당 · 시각)로 화면에서 계산 |
| 상세 서랍 | 오른쪽 400px 떠 있는 서랍(`AdaptiveInspector`, 9.9), 달 칸을 밀지 않는다(달력 옆 고정 패널은 만들지 않음). 제목 `t2` · 날짜 · 담당 선택 · 메모 작성자 · 등록/수정 기록(지금 1.9.0 항목). 바닥 주 단추 1개(「병목 해소 처리」 등) |
| 끌어서 기간 고르기 | 고른 칸 `accent-softer` + 1px `accent-line` 안쪽 선. 기간 요약(`RangeSummary`)은 끝 칸 모서리에서 열리는 팝오버(`glass-thick`, M-06, `--popover-origin`). 가장자리 0.7초 머물면 다음 달로 넘어가는 동작(`useMonthSpanDrag`)은 유지 |
| 연간 간트 | 과제 이름 열 220px 고정(`sticky`), 달 경계 1px `line`, 오늘 세로선 1px `accent-line`. 막대 반경 4, 높이 16: 진행 `accent-soft` 바탕 + 1px `accent-line` 50% 경계 + `accent-strong` 이름, 완료 `surface-press` + `fg-muted`, 마일스톤 `◆` 12px `accent-icon`, 병목 구간 `warn` 빗금. 분기 이동은 분할 선택. 끌어서 옮길 때 밀리는 일정과 빈 구간을 옅은 윤곽으로 미리 보이고, Esc · 취소면 둘 다 원래 자리(roster turn) |

- **phone**: 하루 보기 + 다음 빈 시간(「Show a day and next gap」): 모바일 기본 보기는 지금처럼 주간 목록(`listWeek`, `ScheduleCalendarPage.tsx:104`, 0.91부터)을 유지한다. 이름 · 시간 · 겹침을 한 줄에 묶고, 상세에서 돌아오면 스크롤 위치를 되살린다.
- **빛**: 없음(유리는 기간 요약 팝오버 · 상단 바만).
- **움직임**: M-12(달력 움직임 정리: 일정 hover 밝기 · 칸 hover 지움, 달 넘김은 즉시, 등장 애니메이션 없음) · M-06(기간 요약 · 서랍).
- **지울 것**: FullCalendar 어두운 변수(index.css:126-145), `rgba` 청록 회의 바탕, 병목 `repeating-linear-gradient` 호박 · 빨강 어두운 값, 다른 달 `rgb(0 0 0 / .18)`, 오늘 번짐.
- **수용 기준**: 1440×1000에서 한 달 6주가 스크롤 없이 보인다. 세 층을 모두 켜도 칸 안 글자가 `fg` 대비 4.5:1 이상. 병목은 색 · 빗금 · 아이콘 세 가지로 구분된다(흑백 출력에서도). 상세 서랍을 닫으면 초점이 누른 일정으로 돌아간다.

### 10.5 긴급 · 단기업무

- **스타일**: `triage-desk`(10.1 원문). 사유(지난 기한 · 이번 주 · 기한 없음)로 묶고, 담당과 경과를 보이고, 따뜻한 색은 지난 기한에만.
- **지금**: `pages/UrgentTasksPage.tsx:16-21`(머리 `eyebrow="Slack #긴급업무 실시간 양방향 동기화"`), `components/UrgentTaskPanel.tsx`(머리 198-227, 등록 폼 229-270, 카드 272-480).

| 구역 | 지금 | 바꾼 뒤 |
|---|---|---|
| 머리 | 페이지 제목 「긴급 · 단기업무」 + 머리글 + 설명, 그 아래 패널에 다시 「단기 · 긴급 분배 보드」 제목 · `#긴급업무` 장미색 칩 · 개수 · 단추 | 페이지 머리 하나로 합친다: 제목 「긴급 · 단기업무」, 설명 「대표님 긴급지시, 보고회 준비, 단기 협조 요청을 나누고 모아 1페이지 요약으로 정리합니다. Slack #긴급업무와 양쪽으로 맞춰집니다.」, 오른쪽 보조 「완료 포함」 토글 칩 · 주 「긴급업무 등록」. 패널 안 중복 제목 지움. `#긴급업무`는 경보가 아니라 채널 이름이므로 `tag`(`Hash` 아이콘 `fg-subtle`) |
| 등록 폼 | 패널 안 `bg-[#0A0D12]` 상자, 입력 `bg-[#080A0E]` | 머리 아래 패널 하나(카드 안 카드 없음). 안내 `t4-sub fg-muted`, 입력 `.input` 3줄(15px), 「자동 분배 미리보기」 결과는 `surface-subtle` 칸: 제목 · 마감 칩 · 담당별 항목 목록. 바닥 오른쪽 보조 「자동 분배 미리보기」 · 주 「등록 · Slack 동기화」 |
| 묶음 | 2열 격자, 지난 기한은 빨간 그라데이션 카드 | 묶음 머리 줄 3개: 「지난 기한 n」(LED `danger`) · 「이번 주 n」 · 「기한 없음 n」, 각 묶음 안 2열 카드. 서버 순서는 묶음 안에서 유지 |
| 카드 | `rounded-2xl` 어두운 바탕, 지난 기한 `from-[#1B1014] to-[#101218]`, 완료 `opacity-75` | `card`(9.5). 지난 기한도 바탕은 흰색 그대로, D-day 칩만 `danger`(「Reserve warmth for exceptions」). 완료 카드는 `surface-subtle` 바탕 + 제목 `fg-muted` 취소선(투명도로 흐리게 하지 않는다: 대비가 떨어짐) |
| 진행 | `from-brand to-[#2DD4BF]` 그라데이션 막대 | `Meter`(9.18) + 「3/5 (60%)」 `tabular-nums fg-secondary` |
| 담당별 할 일 | 버튼 행 `bg-[#0B0D12]`, `transition-all active:scale-[0.99]` | 행 높이 40px(모바일 44), 확인란 아이콘(완료 `accent-icon` 체크 · 미완료 `fg-subtle` 네모), 담당 `tag`. 누름 피드백은 `.press`(M-13) 하나, `transition-all` 지움 |
| 첨부 · 요약 | 파일 칩 · 「1클릭 취합 요약」 | 파일 칩(`tag` + 클립 아이콘) 최대 3개 + 「외 n개」. 요약 생성 중이면 카드 바닥 `.light-sweep`(엔진). 요약 결과는 카드 아래 `Disclosure` |

- **빛**: 쓸기(요약 생성 중인 카드)만.
- **움직임**: M-10 · M-13 · M-15(진행 막대).
- **지울 것**: 머리글, 패널 중복 제목, 장미색 채널 칩, 모든 hex 바탕(`#0A0D12` · `#080A0E` · `#0B0D12` · `#1B1014` · `#101218`), 그라데이션 진행 막대, `text-[#041416]` · `hover:bg-[#1CC2C9]` 단추(→ 주 단추), `opacity-75`.
- **수용 기준**: 지난 기한 카드가 색(칩) · 위치(첫 묶음) · 글자(「D+2」) 세 가지로 구분된다. 빈 상태는 `EmptyArt` + 「진행 중인 #긴급업무가 없습니다」 + 주 단추.

### 10.6 리서치 · 근거 DB

- **스타일**: 문헌 · 자료 탭은 `ledger-room` — opening 「Darken row names. Align units and values. Tint selection. Filter by heading.」, turn 「Pin names. Update rows and totals together. Show denominators. Separate zero from missing.」, phone 「Lead with the key pair. Keep names visible and the full table available.」 설계 · 검토 기준 · 표준 레퍼런스 탭은 `directory`(10.3 원문).
- **지금**: `pages/ResearchDbPage.tsx`(탭 31-40, KPI 4칸 77-82, 필터 84-104, 표 105-107), `ReferenceCases.tsx`, `DesignRules.tsx`.

| 구역 | 지금 | 바꾼 뒤 |
|---|---|---|
| 탭 | 밑줄형 직접 구현(`border-brand`) | `PageTabs`로 교체(같은 모양, 공통 컴포넌트) |
| 등급 KPI 4칸 | A · B · C · 출처 미확인 숫자 카드(대부분 0) | 지운다. 같은 숫자를 아래 등급 분할 선택의 개수로 옮긴다: 「전체 128 · A 40 · B 61 · C 19 · 출처 미확인 8」. C와 출처 미확인 개수가 0보다 크면 개수 앞 `warn` LED. 등급 뜻은 분할 선택 아래 한 줄 `t5 fg-muted`(「A 논문 · 데이터시트 · 규제 문서 · B 특허 · App Note · 사내 리포트 · C 일반 웹 · 추정치」) |
| 필터 줄 | 과제 선택 · 등급 · 출처 선택 · 검색 · 「검증 통과만」 | 한 줄 도구 줄(같은 항목), 스크롤 시 표 머리와 함께 `sticky`. 검색은 `Search` 아이콘 안쪽 입력 |
| 표 | 근거 표 | `ledger-room`: 주장 열 `fg-strong` 500(「Darken row names」), 수치 · 단위 열 오른쪽 정렬 `tabular-nums`, 등급 칩, 출처 · 과제 · 판정 단추. 선택 행 `accent-softer`. 출처 미확인 행은 흐리게(투명도) 대신 「출처 미확인」 `warn` 칩 + 글자 `fg-secondary`. 숫자 0과 값 없음 구분: 0은 「0」, 없음은 「미측정」(1.23.0 규칙 유지) |
| 머리 | `PageHeader` 제목 + 탭 설명 | 그대로(탭 설명이 바뀌는 지금 동작 유지) |

- **phone**: 「Lead with the key pair」 — 모바일 표는 행마다 주장(굵게) + 등급 칩 두 가지만 먼저 보이고, 누르면 나머지 열을 펼친다. 「전체 표 보기」 단추로 가로 스크롤 표.
- **빛**: 없음.
- **지울 것**: KPI 4칸, `text-amber-300/90` 숫자색, `text-zinc-*`.
- **수용 기준**: 첫 화면에서 표 머리가 보인다(지금은 KPI 4칸이 밀어 냄). 등급을 바꿔도 개수와 표가 함께 바뀐다.

### 10.7 아이디어방

- **스타일**: 의견 흐름은 `inbox`(10.1 원문, turn 「Advance to the next valid case on confirmation. Explain errors and keep the draft.」, phone 「Group request and evidence above the action. Show progress and a way back.」), 제안서는 `editions`(10.3 원문).
- **지금**: `components/IdeaRoomPanel.tsx`(단계 줄 125, 타임라인 87, 의견 241-280, 입력 190-210, 제안서 343-500, 모바일 보기 탭 606), `PhotoLightbox.tsx`.

| 구역 | 지금 | 바꾼 뒤 |
|---|---|---|
| 단계 줄 | 4칸 격자 `bg-ink-900` | 단계 표시 4단계(의견 n → 정리 n → 제안서 vN → 정식 발의): 10.3 `TrackStepper`와 같은 원 · 선 규칙 |
| 타임라인 | 세로선 `bg-white/[0.08]`, 종류별 점(`bg-zinc-300` · `bg-personal` · `bg-brand` · `bg-run` · `bg-danger`) | 세로선 1px `line`. 점은 정적 LED 7px: 의견 `fg-subtle` · 내 AI 정리 `personal-icon` · 요청 `accent-icon` · 초안 `run-icon` · 오류 `danger-icon`. 점 옆 종류 글자(색만으로 말하지 않음) |
| 의견 | `idea-event` + 새 의견 `is-changed` | 작성자 원(이니셜 24px `surface-sunken` · `fg-secondary`) · 이름 · 시각 `t5 fg-subtle` · 본문 `t4` · 첨부 칩. 내 AI 정리는 같은 행 안에 들여 쓴 칸(`personal-tint` 바탕, 「내 AI 정리 · 내 PC」 칩), 왼쪽 띠 없음. 새로 온 의견은 M-11 강조 |
| 새 의견 알림 | 「새 의견 2개 보기」 | 목록 위에 붙는 `glass-thin` 알약(`sticky top`), `accent` 글자. 누르면 그 의견으로 이동 · 초점(지금 동작) |
| 의견 쓰기 | 입력 + 첨부 + 끌어 놓기 | 입력 `.input`(가장자리 빛 아님: AI 지시가 아니라 사람 의견), 끌어 놓는 동안 입력 영역 1.5px 점선 `accent-line` + `accent-softer` 바탕. 올리기 실패 시 글은 남기고 오류 줄(「Explain errors and keep the draft」) |
| 제안서 | 판 선택 · 본문 · 수정 대화 · 수정 요청 입력 | 위 줄: 판 선택(「v3 · 12/20 17:20」) · 비교 기준(「v2 대비 +12줄 · −3줄」, `+` `accent` · `−` `fg-muted`) · 동작. 본문 `markdown` 70ch. 수정 요청 입력은 AI에게 보내므로 `.light-edge`. 작성 중이면 본문 머리 아래 `.light-sweep[data-source="personal"]`(개인 AI 파랑) |
| 모바일 보기 | 의견 · 제안서 탭 | 분할 선택 두 칸 |

- **빛**: 가장자리(제안서 수정 요청 입력) · 쓸기(제안서 작성 중, 파랑).
- **움직임**: M-11 · M-10 · M-06(사진 확대 `PhotoLightbox`).
- **수용 기준**: 남의 의견에는 「내 AI로 정리」가 보이지 않는다(지금 규칙). 문구는 「보냄」(전송) · 「반영」(확인됨)을 구분한다(1.14.0 결정).

### 10.8 내 AI 연결

- **스타일**: `layers` — opening 「Emphasize the effective value over its source. Group local exceptions by exact scope.」, turn 「Preview people affected, exceptions and reset. Keep failed edits. Refresh both values together.」, phone 「Lead with scope. Expand sources. Compare local and inherited values on edit.」 연결 단계는 `proof`(opening 「Align the first field in a contrasting side panel with the detail it edits.」, turn 「Show the effect by a fixed source. Flag drafts. Group apply, undo and field errors.」).
- **지금**: `pages/MyAiConnectionPage.tsx`(원시 색 클래스 164곳, 이 계획에서 가장 많음): 페이지 탭 221-243(두 줄 탭), 고급 설정 안 3탭 262-280(`shadow-[inset_0_-2px_0_#01B2BA]`), 만료 경고 283-288(`bg-amber-950/40`), 단계 번호 `Num` 112 · 661, 공급자 카드 636-700, 구독 연결 945-960. `MyDevices.tsx`, `MyModelSettings.tsx`, `ProviderMark.tsx`.

| 구역 | 지금 | 바꾼 뒤 |
|---|---|---|
| 페이지 탭 | 제목 + 작은 설명 두 줄 탭 | `PageTabs` 한 줄(「구독 연결」 「내 PC (Connect)」 「고급 설정」). 탭 설명(「① 내 PC → ② GPT · Claude」 등)은 각 탭 내용 첫 줄 설명으로 |
| 지금 쓰는 값(새 줄) | 없음(카드마다 흩어짐) | 구독 연결 탭 맨 위 한 줄 칸(`surface-subtle`): 「AX 작업은 지금 **GPT · 내 PC(사무실 PC)** 로 실행됩니다」 + 다음 순위 「다음: Claude」. 「effective value over its source」 — 실제로 쓰일 값을 먼저, 출처(어느 카드 · 어느 PC)는 뒤에. 값은 지금 화면이 이미 읽는 연결 상태 · 순위로 계산 |
| ① 내 PC 연결 | 단계 카드, `Num`(모노 원) | 단계 번호 원 24px: 대기 `surface-sunken` + `fg-secondary` 숫자(Pretendard), 완료 `accent-solid` + 흰 체크. 연결된 PC 이름 · 상태 LED · 마지막 신호 |
| ② 구독 연결(GPT · Claude 카드) | 두 카드, 상태 배지, 순위 | 두 카드 나란히(`card`). 로고(색 그대로) · 이름 `t3` · 구독 설명 `t5 fg-muted` · 상태 칩(연결됨 `ok` · 응답 확인 필요 `warn` · 미연결 `neutral` · PC 없음 잠김 `neutral` + 자물쇠). 순위는 「1순위」 칩 + 위 · 아래 단추(끌기 손잡이는 정밀 포인터에서만). 모델 · 노력 정도 선택은 카드 바닥 `Disclosure` |
| 로그인 단계 | 1회용 코드 · 단계 목록 | 코드는 `surface-sunken` 칸 안 큰 `mono` 20px(코드는 ID라서 모노) + 복사 단추. 단계 목록 번호 원은 위 규칙. 실패하면 입력값을 남기고 칸 아래 오류(「Keep failed edits」) |
| 내 PC 탭 | 등록 PC 목록 · 직접 질문 | `directory`: PC 행(이름 · 버전 · LED · 마지막 신호 · 로그인한 구독) + 상세. 직접 질문은 상세 아래 패널 |
| 고급 설정 | 탭 안 3탭(MCP · API 키 · 서버 구독) | 탭 안 탭을 없앤다: 데스크톱은 왼쪽 `SubNav` 세로 목록 3개 + 오른쪽 내용, 모바일은 선택 상자 하나 |
| 만료 경고 | `bg-amber-950/40 text-amber-200` 띠 | 패널 맨 위 `warn-tint` 칸 + `warn-icon` 아이콘 + `warn` 글자 + 「다시 연결」 보조 단추 |

- **빛**: 없음. 연결 상태는 LED와 칩으로만.
- **지울 것**: 원시 색 164곳(코드모드 PR-2가 대부분 처리, 나머지 수동), 두 줄 탭, 안쪽 탭 그림자 선, `Num`의 `mono rounded-full border`.
- **수용 기준**: 첫 화면에서 「지금 무엇으로 실행되는지」가 한 줄로 보인다. 연결 해제 · 순위 변경 전에는 영향(「이 PC에서 AX 작업이 멈춥니다」)을 확인 창에 보인다(「Preview people affected」). 서버 로그인 · PC 로그인 규칙(1.9.0 · ADR 015)은 그대로.

### 10.9 내 설정 · 회사 메일

- **스타일**: `layers` + `proof`(10.8 원문).
- **지금**: `pages/MySettingsPage.tsx`(목차 칩 22-29, 「메일 준비 순서」 30-34, 화면 37-46), `components/MailPersonalSettings.tsx`(카드 제목 107, 하위 상자 3개 127 · 146 · 172 `rounded-xl border bg-ink-900/70`).

| 구역 | 지금 | 바꾼 뒤 |
|---|---|---|
| 목차 | 칩 3개(회사 메일 · 화면 · 내 AI 연결) | 데스크톱: 왼쪽 220px `SubNav`(현재 구역 `aria-current`, 스크롤 위치로 갱신), 모바일: 칩 줄 유지 |
| 메일 준비 순서 | 별도 3단 목록(아래 카드의 단계와 같은 내용) | 지운다. 같은 세 단계가 아래 카드에 번호로 있다(같은 내용 두 번 금지) |
| 회사 메일 카드 | 긴 제목 「회사 메일(이카운트) 개인 설정 · 서명 · 주소록 사전 동기화」, 카드 안 상자 3개(3단 중첩) | 제목 「회사 메일」 + 설명 한 줄 + 오른쪽 상태 칩(「이카운트 인증됨」 `ok` · 「사전 연동 필요」 `warn`). 안의 세 단계(계정 연결 · 서명 불러오기 · 주소록)는 상자 없이 구분선으로 나눈 단계 행: 번호 원 · 제목 `t3` · 그 단계 상태 칩 · 내용. 「암호화 보관 · 실제 로그인 검증」 같은 기술 설명은 단계 제목에서 빼 내용 첫 줄 `t5 fg-muted`로 |
| 화면 | 글자 크기 분할 선택 | 그대로. 시험 기간(PR-3 ~ PR-6)에는 같은 구역에 「테마(시험 중): 어둡게 · 밝게」 분할 선택을 팀장 · 관리자에게만 보인다(11장 PR-3) |

- **빛**: 없음.
- **수용 기준**: 카드 중첩이 두 단계 이하. 예시 문구(서명 예 등)는 합성 값.

### 10.10 지식 · 기준 관리 · 관리자 콘솔

- **스타일**: 콘솔 구조는 `switchboard`(10.2 원문), 시스템 관제 차트는 `telemetry` — opening 「Plot one signal over its readings. Label unit and interval. Keep the baseline faint.」, turn 「Link points and values. Separate gaps and zero. Freeze on pause. Date updates.」, phone 「Lead with value, period and status. Step by key or tap. Offer an accessible table.」 비용 표는 `ledger-room`, 개선 대기함은 `audit`(10.3 원문), 팀원 · 권한은 `layers`.
- **지금**: `pages/PipelineImprovePage.tsx`(KPI 4칸 67-75, 구역 `SegTabs` 76, 대기함 79-109, 콘솔 111), `pages/AdminConsole.tsx`(구역 7개 `SegTabs` 24-43), `components/AdminMonitor.tsx`(관제 4탭 `SegTabs` 643, 기간 `SegTabs` 293, `STORE_COLORS` 403, `animationDuration` 313 · 355-356 · 520, `eyebrow` 169-171 · 607-609 · 640, `live-dot` 147), `CostPanel.tsx`, `RagCategoryMap.tsx`, `ProviderAdmin.tsx`, `ReferenceVaultPanel.tsx`, `ToolchainPanel.tsx`.

지금은 분할 선택이 세 겹이다: 페이지 구역(대기함 · 관제) → 콘솔 구역 7개 → 관제 탭 4개. 이것을 장소 · 장소 · 보기로 나눈다.

| 단계 | 지금 | 바꾼 뒤 |
|---|---|---|
| 1 페이지 구역 | `SegTabs` 2개 | `PageTabs`: 「AI 품질 개선 대기함」 「관제 · 자료 · 비용 · 권한」 |
| 2 콘솔 구역 | `SegTabs` 최대 7개(가로로 넘침) | `SubNav`: 데스크톱 왼쪽 220px 세로 목록(시스템 관제 · RAG DB 맵 · 정화 · API 비용 · 토큰 · AI 연결 현황 · 팀원 · 권한 설정 · 사내 기준 자료실 · 공학 툴체인), 모바일 선택 상자. 팀장 전용 구역은 이름 뒤 `Lock` 14px 아이콘 + `sr-only` 「팀장 전용」. 이름의 🔒 그림 글자는 지운다(`AdminConsole.tsx:30`, `ReferenceVaultPanel.tsx:44, 47`) |
| 3 관제 보기 | `SegTabs` 4개 + 기간 `SegTabs` | 분할 선택 유지(같은 자료의 다른 보기). 기간(7 · 30 · 90일)도 분할 선택 |
| KPI 4칸 | 페이지 맨 위, 두 구역 모두에 보임 | 「AI 품질 개선 대기함」 구역에서만(품질 지표라서). 10.2 KPI 규칙, 포인터 광원 없음(누를 곳이 없는 정보 칸은 `tile`) |

| 화면 | 바꾼 뒤 |
|---|---|
| 개선 대기함(`audit`) | 분류 분할 선택(문헌 검색 · 근거 빈약 · 기획 · 일정 · 설계 조건, 개수 포함) → 분류 설명 한 줄 → 행: 증상 `t4` 600 `fg-strong` · 조치 내용 · 과제 · 출처 · 경과 / 오른쪽 주 「승인 및 반영」 · 조용한 「무시」. 처리하면 다음 행에 초점, 분류 개수 동시 갱신(「Apply only the choice. Update open counts」). 되돌리기는 지금 API에 없으므로 만들지 않고, 승인 확인 문구에 「반영 후 되돌릴 수 없음」을 적는다 |
| 시스템 관제(`telemetry`) | 차트마다 제목에 단위 · 간격(「공용 API 비용 · USD · 일별」), 기준선 `chart-baseline` 옅게, 값 없는 날은 선을 끊고(0으로 그리지 않음, 「Separate gaps and zero」), 차트 오른쪽 위 「마지막 갱신 9:12」. 저장소 4색은 5.5의 4범주 팔레트. 모든 차트에 「표로 보기」(9.12). 상태 점 `live-dot` → LED |
| API 비용(`ledger-room`) | `CostPanel`: 공급자 색 밝은 판(Claude `#257DE0` · Gemini `#F47230` · OpenAI `#00B894`), 표는 공급자 이름 열 고정 · 금액 오른쪽 정렬 · 합계 행 굵게 · 분모(「팀 한도 5 USD 중」) 표시 |
| AI 연결 현황 · 팀원 · 권한(`layers`) | 사람 행마다 실제 적용 권한(역할 + 개인 예외)을 먼저, 출처(「역할: 팀원 · 예외 1」)를 뒤에. 바꾸기 전 「영향 받는 사람 n명」 미리 보기. 관리자 화면에 비밀번호 · 토큰 · 개인 대화를 보이지 않는 규칙(기준서) 유지 |
| RAG DB 맵 | 범주 지도 색은 순차 한 색(`accent` 단계), 선택 범주 `accent-line` |

- **빛**: 없음(관리 화면은 LED만).
- **움직임**: M-15(차트 애니메이션 끔) · M-08(LED).
- **지울 것**: 세 겹 분할 선택, 「Engine 2.6 관제」 구역 위 라벨(`AdminMonitor.tsx:640`. 표 머리 · `dt`의 `.eyebrow`는 자간 0 라벨로 남김, 6.5), `STORE_COLORS` · 공급자 hex · `SURFACE` · `GRID` · `AXIS` · `TICK` hex, JetBrains Mono 눈금, `animationDuration` 650 · `ANIM` 640.
- **수용 기준**: 콘솔 어느 구역에서도 분할 선택이 한 줄에 다 보인다(넘치지 않음). 차트마다 같은 값의 표가 있다.

### 10.11 AI 분석 흐름도

- **스타일**: `handover` — opening 「Give each stage a column and total. Widen the bottleneck for cause and next step.」, turn 「Move by named action. Update both counts. Roll back on failure. Say who acts next.」, phone 「Show one stage and adjacent counts. Move by button. Keep completed work in reach.」 단계 상세 패널은 `inspector` — 「Lead with the active property beside the item. Compare source and value at full size.」 / turn 「Preview on that item only. Pin the tool if it moves. Escape restores values and focus.」.
- **지금**: `pages/LivePipeline.tsx`(연결선 색 176-177 `#01B2BA` 2.5 · `#73B956` · `#343c50`, 캔버스 305-319 `<Background color="#25304a" … bgColor="#07090f" />`, 상세 368-445 `AdaptiveInspector`), `AgentTelemetryPanel.tsx`.

| 구역 | 바꾼 뒤 |
|---|---|
| 캔버스 | 바탕 `canvas`(9.14), 점 격자 없음(`<Background>`를 지우고 감싸는 `div`에 바탕). 확대 단추(`Controls`)는 `surface` · 1px `line` · `fg-secondary` 아이콘 |
| 단계 노드 | `card` 반경 12 · `e1`, 폭 220. 머리: 역할 아이콘 16 `fg-subtle` · 역할 이름 `t5` 600 · 상태 칩. 본문: 산출물 수 · 걸린 시간 `tabular-nums`. 실행 중: 노드 바닥 `.light-sweep`(엔진 청록 · 내 AI 파랑) + `run` LED. 실패 · 막힘: 폭 280으로 넓히고 원인 한 줄 + 다음 행동 단추(「이 단계부터 재시도」)를 노드 안에 둔다(「Widen the bottleneck for cause and next step」). 선택: `accent-softer` 바탕 + 1.5px `accent-line`(9.14) |
| 연결선 | 기본 `line-strong` 1.5px, 실행 중 구간 `run-icon` 2px 점선 흐름(React Flow `animated`, 실행 중일 때만), 고른 단계와 이웃한 선 `var(--chart-team)` 2px, 나머지 선은 고른 동안 투명도 .35(지금 규칙). 지금 hex 세 개는 CSS 변수로 |
| 단계 열 합계 | 트랙 단계(기획 · HW · ME · FW · 리뷰 등)마다 열 머리에 「완료 3 / 4」 `t5`(「Give each stage a column and total」) — 지금 노드 배치(Sugiyama)가 열을 만들면 그 열 위에, 아니면 캔버스 위 단계 띠 한 줄 |
| 상세 패널 | `AdaptiveInspector`(9.9): 맨 위 지금 상태 · 담당 에이전트 · 다음에 할 사람(「다음: 리뷰어」, 「Say who acts next」), 아래 입력 · 산출물 · 로그. Esc로 닫으면 연 노드로 초점(지금 동작) |

- **phone**: 「Show one stage and adjacent counts」 — 모바일은 캔버스 대신 단계 목록(한 단계 펼침 + 앞뒤 단계 개수), 「다음 단계」 단추로 이동.
- **빛**: 쓸기(실행 중 노드).
- **시험**: `test_platform_1150.py:56`의 `'stroke: "#01B2BA", strokeWidth: 2.5'`는 `'stroke: "var(--chart-team)", strokeWidth: 2'`로(9.14 · 13장). 연결선 `style`은 SVG 경로의 인라인 스타일이라 CSS 변수가 그대로 풀린다(5.5에서 Chromium 확인).

### 10.12 라이브 오피스

- **스타일**: taste 대시보드 스타일 대상이 아니다(그림). 9.15 「낮 사무실」 팔레트를 따른다.
- **지금**: `pages/LiveOfficePage.tsx`, `components/LiveOffice.tsx`(hex 130), `components/office/Character*.tsx`(97) · `office/agents`(20), `CharacterCustomizer.tsx`, `index.css:366-393`.
- **바꾼 뒤**: 장면 구조 · 캐릭터 그림은 그대로 두고 색만 `OFFICE_PALETTE = { light: {…}, dark: {…} }` 한 곳으로 모은다(지금 흩어진 130 + 97 + 20개 hex). 낮 사무실 값은 9.15 표. 말풍선은 흰 카드(`surface` · `line-strong` · `e2`). 캐릭터 꾸미기 창은 9.9 모달. 화면 밖 · 숨긴 탭 정지(`.office-paused`)와 모션 감소의 `.office-done { display: none; }`(시험이 마지막 모션 감소 블록에서 읽음)는 유지.
- **빛**: 장면 안 창문 빛(그림 일부)만. 5장 빛 6종은 쓰지 않는다.
- **수용 기준**: 말풍선 글자 대비 4.5:1 이상, 캐릭터 겹침 단추 목표 크기(axe `target-size`, 1.16.0부터 남은 1건)를 이번에 24px 이상으로 해소.

### 10.13 모바일 껍데기와 모바일 화면

- **스타일**: 화면마다 위 절의 `phone` 규칙. 오늘 탭은 `triage-desk` phone(「Short queue by one case. Return to the next row. Allow taps.」).
- **지금**: `layouts/MobileAppShell.tsx`(머리 135-162 `bg-[#0A0C10]/90`, 하단 메뉴 177-198 `bg-[#0C0E14]/92` · 알약 `bg-brand/14 ring-brand/30` · 활성 글자 `#5EEAD4` · 아이콘 `-translate-y-0.5 scale-105`), `MobileStatusHome.tsx`, `MobileBottomSheet.tsx`, `MobileAiCommandSheet.tsx`, `AiQuickSheet.tsx`, `MorePage.tsx`, `SwipeableRow.tsx`, `PullToRefresh.tsx`, `fx/MobileTactileCard.tsx`, `RecentAiResults.tsx`, `MobileSlideViewer.tsx`, `FieldCapture.tsx`.
- **시안**: [모바일](mockups/light_redesign/mobile.html)(오늘 · 스크롤 · 지시 시트 세 장면).

| 구역 | 바꾼 뒤 |
|---|---|
| 머리 | `glass-thin` + 아래 1px `line`, 높이 지금 그대로(3.35rem + 안전 영역). 홈일 때 기호는 색 판 `easytem-symbol-square-color.svg`(지금 `easytem-symbol-ondark.svg`). 제목 `fg-strong` |
| 하단 메뉴 | `glass-thin` + 위 1px `line`, 높이 58px. 활성 알약: `surface` + `shadow-raised-pill`(청록 칠 · 고리 지움), 이동은 지금처럼 `transform`, 200ms `--ease-in-out`(탭 표시기, emil 「tab indicator」). 활성 글자 `fg-strong` 600 · 아이콘 `accent-icon`, 비활성 `fg-muted`. 아이콘 들림 · 확대 지움. 진동(`navigator.vibrate(5)`)은 유지 |
| 비서 버튼(FAB) | 하단 메뉴 위 오른쪽 16px, `glass-thin` 48px 원 + `e3`, 아이콘 `accent-icon`. 알림 수는 `danger` 원 + 흰 숫자. 지금 청록 그라데이션 · 번짐 그림자 · `hover:scale-105 active:scale-95` 지움(누름은 `.press`) |
| 시트(vaul) | `glass-thick`, 위 반경 20, 손잡이 36×4 `fg-disabled`, 뒷배경 `scrim` 28%. 시간은 vaul 기본(500ms, `--ease-drawer`) |
| 오늘 탭(`MobileStatusHome`) | 시안 순서: 첫 패널(`.light-studio`, 인사 + 요약 + 숫자 2개) → 판단할 일 목록(한 항목 한 행, 누르면 상세 시트, 시트를 닫으면 다음 행에 초점 「Return to the next row」) → AI 작업 카드(실행 중이면 `BorderBeam`) → 이번 주 일정 목록. `MobileTactileCard`의 `tone` 고리 · 그라데이션 진행 막대 → 9.5 카드 · 9.18 막대 |
| 밀어서 동작(`SwipeableRow`) | 뒤에 드러나는 동작 칸: 완료 `accent-solid` + `fg-on-accent` 글자 · 삭제 `btn-danger-solid`와 같은 색(9.1), 글자 + 아이콘. 같은 동작을 행의 「⋯」 메뉴로도 제공(「Allow taps」, 밀기만으로 숨기지 않음) |
| 당겨서 새로 고침 | 원형 진행 `accent-icon` 2px 선 |
| AI 지시 시트(`MobileAiCommandSheet`) | 입력 `.light-edge`, 글자 16px 유지(iOS 자동 확대 방지, 시험), `visualViewport` 키보드 높이 보정 유지. 실행 위치 줄(「내 PC · 내 구독으로 실행, PC에서 승인 필요」)은 `personal` 아이콘 + `t5 fg-secondary` |
| 더보기(`MorePage`) | 목록 행 48px, 아이콘 `fg-subtle`, 구역 묶음 사이 8px 간격 + 묶음 이름 `t5 fg-muted` |

- **빛**: 스튜디오(오늘 첫 패널) · 가장자리(지시 시트 입력) · 광선(AI 작업 카드) · 쓸기. 포인터 광원은 터치에서 없다(정밀 포인터 조건).
- **수용 기준**: 390 · 360 · 320px 가로 넘침 0. 하단 메뉴 · 머리 유리 위 글자는 `fg-secondary` 이상. 모든 누름 목표 44px 이상.
- **시험**: `test_platform_1170_mobile.py:28`(`text-[16px]`) · `:31`(`window.visualViewport` · `--kb-h`), `test_platform_1240`(`html[data-thumbbar] .mobile-ai-fab`) 그대로.

### 10.14 로그인 · 시작 화면 · PWA

- **지금**: `context/AuthContext.tsx:69-70`(`auth-bg` 60 : 40 격자), `index.css:361-364`(`.auth-bg` `#07090F` + `auth-bg-v2` 그림), `index.html:9-15`(`theme-color #09090B` · `color-scheme dark` · 상태 표시줄 `black-translucent`) · `:35-45`(시작 화면 `#boot` `#09090B` 바탕 · `#FAFAFA` 선), `public/manifest.json`(`#09090B`), `scripts/brand/build_brand_assets.mjs:28`(`BG = "#09090B"`, 아이콘 · 시작 그림 · og 그림 생성).

| 구역 | 바꾼 뒤 | PR |
|---|---|---|
| 테마 정하기 | `index.html` `<head>` 맨 앞 인라인 스크립트: `localStorage` `rdax.theme` → 없으면 기본값(PR-7 전 `dark`, 후 `light`) → `<html data-theme>` · `style.colorScheme` · `meta[name=theme-color]` 값을 그리기 전에 정한다. 깜빡임(FOUC) 방지 | PR-1 |
| 시작 화면 | `html[data-theme="light"] #boot` 바탕 `#F5F8FA`. 선 그리기 600ms 유지(하루 한 번 보는 화면, emil 빈도 표 「드묾」), 선 색 `#111922`, 채움: 기호 다섯 조각은 브랜드 색(원 `#E94F45` · 막대 `#211554` · 삼각 `#73B956` · 네모 `#01B2BA`, 색 로고와 같음), 글자는 `#111922`. 모션 감소면 바로 채움(지금 규칙) | PR-3 |
| 로그인 | 바탕 `canvas`, 폼 카드 `.light-studio`(이 화면의 스튜디오 조명) 반경 16 · `e2`, 색 로고. 오른쪽 40% 그림은 밝은 판 새 그림(아래 요청 1)이 오기 전까지 숨긴다(빈 `canvas`) | PR-3 · PR-6 |
| `body` 클래스 | `bg-ink-950 text-zinc-200` → `bg-canvas text-fg` | PR-3 |
| `theme-color` · `color-scheme` | 초기값 `#F5F8FA` · `light`(PR-7), 스크립트가 테마에 맞춰 바꿈 | PR-7 |
| 상태 표시줄 | `black-translucent` → `default`(밝은 바탕에 검은 글자). 홈 화면 앱은 설치 시점 값을 읽으므로 PR-7에서 한 번에 바꾼다 | PR-7 |
| `manifest.json` | `background_color` · `theme_color` `#F5F8FA` | PR-7 |
| 아이콘 · 시작 그림 · og 그림 | 생성기 `BG`를 `#F5F8FA`로, 기호는 색 판으로 다시 만든다(`node scripts/brand/build_brand_assets.mjs`). 그림 자체를 새로 그리지 않아도 된다 | PR-7 |

Gemini에게 맡길 새 그림(결정 5가 「받음」일 때, 지금까지처럼 목록만 넘긴다):

1. 로그인 오른쪽 40% 배경, 밝은 판: 2880×1800 webp · png, 차가운 흰색 바탕 `#F5F8FA` 위 아주 옅은 광학 선(렌즈 · 빛줄기 느낌, 대비 낮게), 사람 · 글자 · 로고 없음, 오른쪽 아래가 가장 밝음.
2. 안내 그림(`GuideArt`) 6종 밝은 판: 지금 그림이 어두운 바탕을 전제로 한 색이면 같은 구도로 선 색 `#A3ADB7` · 강조 `#0C959C`. 코드 그림(`EmptyArt` 12종)은 토큰으로 색이 바뀌므로 새로 받지 않는다.
3. (선택) 홈 첫 패널 스튜디오 조명은 CSS 그라데이션이라 그림이 필요 없다. `hero-mesh-dark` · `studio-hardware-hero` · `blueprint-dot-grid` · `noise-texture`는 밝은 판에서 쓰지 않는다(PR-8에서 파일 삭제 검토).

### 10.15 AX 코파일럿

- **스타일**: `inspector`(10.11 원문) + 9.10 규격.
- **지금**: `components/GlobalCopilot.tsx`(단축키 170-182, 위치 581-586, 패널 595, 머리 그라데이션 597, 커서 740, 작업 `animate-pulse` 757, 모바일 뒷배경 856, 말풍선 868, 비서 버튼 885-890).

| 구역 | 바꾼 뒤 |
|---|---|
| 위치 | 데스크톱 떠 있는 패널 오른쪽 아래 400px(`w-min(92vw,400px)`), 도킹 시 오른쪽 420px · 페이지 오른쪽 여백(`html[data-copilot-dock]` 규칙 유지), 모바일은 아래 시트 |
| 열기 · 닫기 | Ctrl/Cmd+K는 지금처럼 즉시 열고 입력에 초점(하루 수십 번 쓰는 단축키, emil: 키보드 동작은 움직이지 않음). 비서 버튼으로 열 때만 버튼 쪽 모서리에서 200ms 커짐(scale .96 → 1, `transform-origin: bottom right`), 닫기 140ms(M-04) |
| 맥락 | 머리 52px: 「AX 코파일럿」 `t3` + 맥락 칩(「VCSEL 리프팅 · 개요」) + 도킹 · 닫기. 맥락 칩이 지금 보고 있는 화면 · 과제를 맨 위에 보인다(「Lead with the active property beside the item」) |
| 대화 | 내 말: 오른쪽 `surface-sunken` 반경 12(오른쪽 아래 4). AI 말: 왼쪽 바탕 없음 + `markdown`. 도구 실행 결과 카드: `card` + 결과 요약 + 「열기」. 기록을 바꾸는 제안은 확인 단추(주) · 취소(조용한)를 같은 카드 안에(사용자가 눌러야만 반영, 3.0.0 규칙) |
| 입력 | `.light-edge`, 응답 중 `BorderBeam variant="edge"`(7.1 (2)), 보내는 중 단추 `disabled` |
| 백그라운드 작업 | 패널 바닥 목록, 실행 중 항목 `.light-sweep`(지금 `animate-pulse` 757 대체) |
| 강조 이동 | 화면 이동 뒤 대상 강조 `.copilot-hl` 1.2초 고리(M-11, 지금 2초 · 6px) |

- **빛**: 가장자리(입력) · 쓸기(작업). 열려 있는 동안 밑 화면의 가장자리 빛은 초점이 없으므로 꺼진다(한 번에 하나).
- **시험**: `test_v3_phase1_copilot_speed.py`의 `.copilot-hl` · `html[data-copilot-dock]`, `test_v3_phase3_morning_desk.py:232-233`(`onCopilotAsk(` · `sendRef.current = send`)은 그대로. `test_v33_copilot_desk.py:280`(`border-brand/60` · `text-brand-ink`)은 PR-2 코드모드가 클래스를 바꾸므로 `border-accent-line/60` · `text-accent`로 고친다(13장 T-04).

### 10.16 화면별 빛 지도

한 화면에서 켜질 수 있는 빛 전부다. 여기 없는 자리에 빛을 넣으려면 DESIGN.md를 먼저 고친다.

| 화면 | 스튜디오 | 가장자리 | 포인터 | 광선 | 쓸기 | 유리 |
|---|---|---|---|---|---|---|
| 내 업무 데스크 | 첫 패널 | 명령 입력 | 참여 과제 GPS 카드 | AI 작업함(실행 중) | 실행 중 작업 | 상단 바(스크롤) · 비서 버튼 |
| 팀 전체 현황 | 지금 확인할 항목 | — | KPI 칸 | — | — | 상단 바 · 비서 버튼 |
| 과제 작업실 | — | 과제 대화 입력 | — | — | AI 진행 · 실행 단계 | 상단 바 · 비서 버튼 |
| 일정 및 달력 | — | — | — | — | — | 기간 요약 팝오버 · 상단 바 |
| 긴급 · 단기업무 | — | — | — | — | 요약 생성 중 카드 | 상단 바 |
| 리서치 · 근거 DB | — | — | — | — | — | 상단 바 |
| 아이디어방 | — | 제안서 수정 요청 | — | — | 제안서 작성 중(파랑) | 새 의견 알약 |
| 내 AI 연결 · 내 설정 | — | — | — | — | — | 상단 바 |
| 지식 · 기준 관리 · 관리자 | — | — | — | — | — | 상단 바 |
| AI 분석 흐름도 | — | — | — | — | 실행 중 노드 | — |
| 라이브 오피스 | (그림 속 창문 빛) | — | — | — | — | — |
| 모바일 오늘 | 첫 패널 | 지시 시트 입력 | (터치라 없음) | AI 작업 카드 | 실행 중 작업 | 머리 · 하단 메뉴 · 시트 · 비서 버튼 |
| 로그인 | 폼 카드 | — | — | — | — | — |
| 코파일럿(겹쳐 열림) | — | 입력 | — | — | 작업 목록 | 패널 · 비서 버튼 |

- 가장자리 빛은 초점이 있는 입력 하나에만 켜지므로 코파일럿이 열려도 한 화면에 둘이 되지 않는다. 응답 중(`data-state="responding"`) 표시는 그 입력의 주인 화면에서만.
- 광선은 `BeamSlotProvider`가 화면마다 하나만 허락한다(7.1 (5)). 모바일 오늘과 데스크톱 데스크는 서로 다른 화면이다.

## 11. 구현 단계 PR-1 ~ PR-8

이 장은 구현 에이전트가 PR 하나씩 그대로 따라 할 수 있게 쓴 작업 지시다. 값은 5 ~ 10장, 움직임은 [MOTION_PLANS.md](design/light/MOTION_PLANS.md), 시험 변경은 [13장](#13-시험-변경표)의 T번호를 본다.

### 11.0 모든 PR에 공통

**순서와 브랜치**

- PR은 앞 PR이 main에 병합된 뒤 최신 main에서 새 브랜치로 시작한다. 쌓아 올리지 않는다(`dashboard/dist` 생성 번들이 매번 충돌한다).
- 브랜치 이름: 도구 접두사 + `light-pr{번호}-{이름}`. 예: `claude/light-pr1-tokens`, `codex/light-pr2-codemod`.
- PR-5와 PR-6은 겹치는 파일이 없어 동시에 진행할 수 있다. 같은 파일(`index.css`, `api/client.ts`, `App.tsx`)을 고치면 나중 PR이 다시 맞춘다.
- [공동 개발 기준서](../PROJECT_CONTEXT.md)의 시작 · 끝 절차를 그대로 따른다(개발 현황 · 버전 원본 확인, `git status -sb` 등 네 명령, 이력 · 현황 갱신).

**검사 묶음 (모든 PR 끝에 실행)**

```bash
cd dashboard && npm ci && npm run build      # dist 갱신. dist/index.html 줄바꿈 LF 확인
cd .. && python -m pytest -q                  # 실패한 시험만 고치며 다시 돌린다
node dashboard/scripts/design-lint.mjs --json > /tmp/design-lint.json        # PR-1에서 만든다. PR-7부터 --strict
npm --prefix dashboard run lint:impeccable -- --json > /tmp/impeccable.json   # 판 고정 래퍼(14.1). 발견이 있어도 0, PR-7부터 --strict
node dashboard/scripts/shots/capture.mjs --themes dark,light --out dashboard/.shots/head
node dashboard/scripts/shots/diff.mjs --base dashboard/.shots/base --head dashboard/.shots/head
git diff --check
```

- `dashboard/.shots/base`는 같은 리그로 병합 기준 커밋의 `dashboard/dist`를 찍은 것이다(`git worktree add /tmp/rdax-base origin/main` 뒤 `--dist /tmp/rdax-base/dashboard/dist`). dist가 저장소에 들어 있어 기준판을 다시 빌드하지 않는다.
- 화면 자료는 리그의 합성 응답만 쓴다. 실제 팀원 이름 · 연구 원문 · 메일 주소를 캡처에 넣지 않는다.

**PR 설명에 적을 것**

기준 커밋, 바꾼 파일, 사용자 화면 변화(어두운 · 밝은 각각), 캡처 전후(합성 자료, 1440px · 390px 최소), 검사 건수 전후(design-lint · impeccable detect · axe), 바꾼 시험(T번호), 미검증 항목, 되돌리는 방법. [버전 정책](VERSION_POLICY.md) 3항의 항목도 같이 적는다.

**중간 배포 때 사용자가 보는 것**

| PR | 어두운 화면(모두) | 밝은 화면 |
|---|---|---|
| PR-1 · PR-2 | 그대로(캡처 차이 0 · 0.5% 이하) | 주소에 `?theme=light`를 붙인 사람만, 미완성 |
| PR-3 | 그대로 | 팀장 · 관리자만 「내 설정 › 화면 테마(시험)」로 켬 |
| PR-4 | 움직임이 짧아지고 줄어든다 | 빛 · 유리가 생김 |
| PR-5 · PR-6 | 화면 배치가 정리된다(색은 어두운 그대로) | 화면별 완성 |
| PR-7 | 사라짐(되돌리기용으로 보관) | 모두의 기본 |

배치를 바꾸는 코드(PR-5 · PR-6)는 두 테마 모두 같은 마크업을 쓴다. 테마마다 마크업을 나누는 `isLight ? <A/> : <B/>` 분기는 만들지 않는다. 테마 차이는 CSS 변수와 `[data-theme="light"]` 범위 규칙으로만 낸다.

---

### 11.1 PR-1 · 의미 토큰 · 테마 스위치 · 기준 문서 · 검사 도구

| 항목 | 내용 |
|---|---|
| 목표 | 두 테마를 고를 수 있는 토큰 구조와 검사 도구를 만든다. 화면은 바꾸지 않는다 |
| 사용자 변화 | 없음 |
| 버전 | Platform patch |
| 스킬 | impeccable(`DESIGN.md` · `PRODUCT.md` 반영, `/impeccable document`로 `.impeccable/design.json`, 기준선 detect) |
| 시험 | T-01 · T-02 · T-03 + 새 시험 `tests/test_light_pr1_tokens.py` |

**단계**

1. **ADR.** `docs/adr/0NN-light-theme-optical-bench.md`를 쓴다. 번호는 병합 시점의 다음 번호다(열린 PR 87이 032 ~ 040을 제안해 두었다. 그쪽이 먼저 병합되면 041). 항목: 배경(2장), 결정(의미 토큰 + `data-theme`, 플래그 뒤 단계 공사, PR-7 전환, PR-8 정리), 버린 대안(① 한 번에 전환 ② Tailwind `dark:` 변형 ③ CSS-in-JS 테마 객체 ④ 어두운 테마를 사용자 선택지로 계속 유지), 영향(시험 단정 26건 변경 · [13장](#13-시험-변경표) T-01 ~ T-26, PR-4에서 `motion` 의존성 삭제로 번들 감소), 재검토 조건(결정 1이 「둘 다 유지」로 바뀌면 PR-8을 하지 않는다).
2. **기준 문서.** [DESIGN.draft.md](design/light/DESIGN.draft.md) → `dashboard/DESIGN.md`, [PRODUCT.draft.md](design/light/PRODUCT.draft.md) → `dashboard/PRODUCT.md`(파일 이름의 `.draft`만 뗀다).
   - **저장소 루트가 아니라 `dashboard/`에 두는 이유**: impeccable detect는 검사 대상 파일에서 위로 올라가며 `DESIGN.md`를 찾는데, `DESIGN.md` 없이 `package.json`만 있는 폴더를 만나면 거기서 멈춘다(`docs/CLI-CONTRACT.md` 「Design system per target」). `dashboard/package.json`이 있으므로 루트에 두면 `dashboard/src`의 파일이 디자인 기준을 찾지 못하고 `design-system-*` 규칙이 돌지 않는다. 설정(`.impeccable/config.json`)도 실행한 폴더 기준으로 읽으므로, impeccable 명령은 모두 `dashboard/`에서 실행한다.
   - 이 단계 전에 8단계의 devDependency(`impeccable@4.13.16`)를 먼저 설치해 고정한 판으로 실행한다. 예외는 CLI로 등록한다(설정 파일을 손으로 쓰지 않는다). 생성 번들만 뺀다. 글꼴 예외는 필요 없다(Pretendard는 `overused-font` 목록에 없음, 2.3):
   ```bash
   cd dashboard
   npx impeccable ignores add-file "dist/**"
   ```
   `dashboard/.impeccable/config.json`에 `"telemetry": false`를 더한다(3.1, README 「Telemetry」의 프로젝트 전체 설정). `.gitignore`에는 impeccable README 「Project files and git」의 묶음(`# impeccable-ignore-start` ~ `# impeccable-ignore-end`, `config.local.json` · 훅 캐시 · 캡처 · `review/` · `questions/` · `live/` 실행 상태)을 그대로 붙인다. 공유 파일인 `config.json` · `design.json` · `critique/ignore.md` · `audit/ignore.md`는 커밋하고, 비평 보고서는 기본값(`reports.commit` 꺼짐)대로 각자 PC에만 둔다. `docs/UI_MOTION.md` 머리에 「색 · 빛 · 글자 기준은 `dashboard/DESIGN.md`, 움직임 세부는 이 문서와 MOTION_PLANS.md」 한 줄을 넣는다.
3. **테마 정하기 스크립트.** `dashboard/index.html`의 `<html lang="ko" class="dark">`를 `<html lang="ko" data-theme="dark">`로 바꾸고, 아래 스크립트를 `<head>`의 `theme-color` · `color-scheme` 메타 두 줄 바로 다음에 넣는다(스타일보다 먼저 실행돼야 깜빡임이 없다):
   ```html
   <script>
     (function () {
       var DEFAULT = "dark"; // PR-7에서 "light"
       var t = DEFAULT;
       try {
         var q = new URLSearchParams(location.search).get("theme");
         if (q === "light" || q === "dark") localStorage.setItem("rdax.theme", q);
         var s = localStorage.getItem("rdax.theme");
         if (s === "light" || s === "dark") t = s;
       } catch (e) {}
       var d = document.documentElement;
       d.setAttribute("data-theme", t);
       d.style.colorScheme = t;
       var m = document.querySelector('meta[name="theme-color"]');
       if (m) m.setAttribute("content", t === "light" ? "#F5F8FA" : "#09090B");
     })();
   </script>
   ```
   - 스크립트가 `meta[name="theme-color"]`을 찾아 고치므로 그 메타보다 **뒤**여야 한다(지금 9 · 10행 바로 다음). 그 자리도 모든 `<link rel="stylesheet">`와 시작 화면 `<style>`보다 앞이다.
   - 대시보드 `index.html`에는 지금 CSP가 없다(`core/api_server.py:4954-4960`의 CSP는 산출물 `.html` · `.svg` 전용). 나중에 CSP를 붙이면 이 스크립트의 해시를 `script-src`에 넣는다.
   - 정적 메타 값(`#09090B`, `color-scheme dark`, `black-translucent`)은 PR-7까지 그대로 둔다(test_v091 · T-22 ~ T-24).
4. **`src/lib/theme.ts`** (새 파일). `AppShell.tsx`의 `useFontSize`(31-39행)와 같은 모양으로 쓴다:
   ```ts
   export type Theme = "light" | "dark";
   export const THEME_KEY = "rdax.theme";
   export function currentTheme(): Theme { return document.documentElement.dataset.theme === "light" ? "light" : "dark"; }
   export function applyTheme(t: Theme): void {
     const d = document.documentElement;
     d.dataset.theme = t; d.style.colorScheme = t;
     document.querySelector('meta[name="theme-color"]')?.setAttribute("content", t === "light" ? "#F5F8FA" : "#09090B");
     try { localStorage.setItem(THEME_KEY, t); } catch { /* 저장 못 해도 이번 화면은 바뀐다 */ }
     window.dispatchEvent(new CustomEvent("rdax:theme", { detail: t }));
   }
   export function useTheme(): [Theme, (t: Theme) => void] { /* useState(currentTheme) + "rdax:theme" 구독 */ }
   ```
   화면에는 아직 붙이지 않는다(PR-3에서 「내 설정」에 연결).
5. **토큰 파일.** `dashboard/src/styles/design-tokens.css`를 [theme-tokens.css](design/light/theme-tokens.css) 구조로 바꾼다.
   - `:root, :root[data-theme="dark"] { … }`에 어두운 값, `:root[data-theme="light"] { … }`에 밝은 값. 두 블록의 `--c-*` 이름 집합은 같아야 한다(새 시험이 검사).
   - **PR-1의 어두운 값은 지금 화면과 같은 값이다.** 상태 글자 세 개만 PR-2에서 바꾼다: `--c-ok` `1 178 186` → `92 211 216`, `--c-warn` `245 158 11` → `252 211 77`, `--c-danger` `233 79 69` → `253 164 175`(theme-tokens.css에 「PR-1 임시값」 주석으로 적어 두었다). 이유는 11.2.
   - 지금 `theme("colors.…")`로 만든 옛 변수 39개(`--rdax-*` 7, `--color-*` 18, `--chart-ok` · `--chart-run` · `--chart-warn` · `--chart-danger` · `--chart-baseline` 5, 1.16.0의 `--bg-canvas` · `--bg-sidebar` · `--surface-1` ~ `3` · `--text-strong` · `--text-primary` · `--text-secondary` · `--text-muted` 9)를 `rgb(var(--c-…))`로 바꾼다. 이름은 그대로 둔다(호출부와 test_platform_1140:21-22가 본다). 대응표는 theme-tokens.css 끝의 「옛 이름」 블록.
   - 움직임 토큰은 건드리지 않는다(PR-4 M-05).
6. **Tailwind.** `dashboard/tailwind.config.js`와 `dashboard/rdax-theme.json`.
   - 5.4의 모양으로 의미 색을 `v(name)`으로 읽는다. `rdax-theme.json`의 `colors.line`도 `v("line")` 등으로 바꾸고 `line.reflect`는 지운다(사용처 0. 지우기 전에 `grep -rn "line-reflect" dashboard/src`로 다시 확인).
   - `ok` · `run` · `warn` · `danger` · `personal`은 지금 문자열(`ok: "#01B2BA"`)에서 객체(`{ DEFAULT, icon, led, tint }`)가 된다. 지금 `bg-danger` · `text-warn` 같은 클래스는 `DEFAULT`를 읽으므로 PR-1의 어두운 `DEFAULT` 값이 지금 hex와 같으면 화면이 바뀌지 않는다.
   - `brand.ink`는 `v("accent")`로(어두운 `--c-accent` = `#7CEAEF`, 같은 값). `brand.DEFAULT`는 `v("brand")`(두 테마 모두 `1 178 186`).
   - 옛 이름(`ink` · `zinc` · `emerald` 재정의 · `brand-bright` · `st` · `seg`)은 hex 그대로 둔다. PR-7에서 지운다.
   - `boxShadow`의 `surface` · `control` · `float`(rdax-theme.json)는 `var(--shadow-surface)` 등으로 바꾸고 어두운 값은 지금 문자열 그대로 토큰 파일에 둔다. 새 이름 `e1` ~ `e4` · `raised-pill` · `inset` · `glass-edge`를 더한다.
   - `zIndex` 단계(5.6)를 더한다. 치환은 PR-4.
   - `darkMode: "class"` → `darkMode: ["selector", '[data-theme="dark"]']`. `dark:` 변형은 지금 0곳이라 영향이 없다.
7. **`index.css`의 `theme()` 7곳**을 변수로 바꾼다: `body`(14행) `background` · `color`, `.tile-link:hover`(33행) `background-color`, 초점 고리 `box-shadow 0 0 0 4px`(43행), `.btn-primary`(71행) `background-color`, `.seg-pill`(100행), `.fc-day-other` 숫자(172행), `.modal-in` 그림자(272행). 값은 같다.
8. **검사 도구 (보고만).**
   - `dashboard/scripts/design-lint.mjs`: 14.1의 규칙 L01 ~ L17을 읽어 건수와 위치를 낸다. `--json`, `--strict`(하나라도 있으면 종료 코드 1), 예외 주석 `// design-lint-disable-next-line L06: 사유` · `/* design-lint-disable-line L06: 사유 */`. 의존성 없이 Node 내장 모듈만 쓴다.
   - `dashboard/scripts/shots/`: 화면 캡처 리그(14.2). `capture.mjs`(dist를 내장 `http` 서버로 띄우고 `page.route('**/api/**')`로 합성 응답, `page.routeWebSocket`으로 실시간 이벤트, `page.clock.install({ time: new Date("2026-12-21T09:00:00+09:00") })`로 날짜 고정, `document.fonts.ready` 대기, 비교용은 애니메이션 · 전환을 0초로 고정), `diff.mjs`(pixelmatch `threshold: 0.1`, `includeAA: false`, 장마다 차이 비율, `report.html`), `matrix.mjs`(화면 × 크기 × 테마 × 환경, 14.2), `a11y.mjs`(`axe-core`를 페이지에 넣어 `wcag2a` · `wcag2aa` · `wcag21aa` · `wcag22aa` 태그로 검사, 위반을 JSON으로), `impeccable-pages.mjs`(Chromium을 원격 디버깅 포트로 띄워 화면을 다 그린 뒤 래퍼로 `--cdp <포트> --target <화면 주소> --json` 검사, 14.1), `fixtures/*.json`(합성 자료), `waivers.json`(허용한 차이와 사유).
   - devDependencies: `playwright-core`(브라우저를 내려받지 않는다. `CHROMIUM_PATH` 환경 변수나 `npx playwright install chromium`으로 받은 브라우저를 쓴다), `pixelmatch`, `pngjs`, `axe-core`(캡처 리그가 페이지에 넣어 WCAG 2.2 AA를 잰다, 14.1), `impeccable@4.13.16`(정확한 판, 결정 6. 실행 파일은 같은 판으로 고정된 `@impeccable/cli-<os>-<arch>` 선택 의존성에서 오고, 패키지에 든 체크섬으로 확인한다. 설치 스크립트 없음). 설치한 판을 `package-lock.json`에 고정한다. 라이선스: Apache-2.0 · ISC · MIT · MPL-2.0 · Apache-2.0. 모두 devDependency라 운영 번들에 들어가지 않는다.
   - `dashboard/scripts/impeccable-scan.mjs`: 고정한 impeccable을 같은 조건으로 부르는 래퍼(14.1). 환경 `IMPECCABLE_PRO=off` · `IMPECCABLE_OFFLINE=1` · `IMPECCABLE_NO_UPDATE_CHECK=1` · `IMPECCABLE_NO_TELEMETRY=1` · `DO_NOT_TRACK=1`을 넣고 `dashboard/`에서 `node_modules/.bin/impeccable detect`를 실행한다. 대상이 없으면 `src index.html`. impeccable 종료 코드 2(발견)는 `--strict`일 때만 1로, 1(검사 실패)은 늘 1로 돌려준다. Windows의 `cmd`에서도 같은 명령으로 돈다.
   - `package.json` scripts: `"lint:design": "node scripts/design-lint.mjs"`, `"lint:impeccable": "node scripts/impeccable-scan.mjs"`, `"shots": "node scripts/shots/capture.mjs"`, `"shots:diff": "node scripts/shots/diff.mjs"`, `"shots:impeccable": "node scripts/shots/impeccable-pages.mjs"`. `.gitignore`에 `dashboard/.shots/`, `dashboard/.codemod-report.json`.
9. **기준선 기록.** design-lint · `npm --prefix dashboard run lint:impeccable -- --json`의 규칙별 건수를 PR 설명에 적는다(파일은 커밋하지 않는다).

**수용 기준**

- 어두운 캡처 매트릭스(14.2) 전체가 기준판과 다른 픽셀 0개(`threshold 0.1`).
- `?theme=light`로 열면 `<html data-theme="light">`가 되고 새로 고쳐도 유지된다(밝은 화면이 미완성인 것은 정상).
- `python -m pytest -q` 통과(T-01 ~ T-03 반영), `npm run build` 통과, 번들 크기 변화 ±1% 이내.
- `grep -n 'theme("colors' dashboard/src/styles/design-tokens.css` 0건.

**되돌리기**: PR 되돌림(revert) 한 번. 데이터 · API 변경 없음. 사용자 저장값 `rdax.theme`은 남아도 해가 없다.

---

### 11.2 PR-2 · 클래스 자동 변환 (코드모드)

| 항목 | 내용 |
|---|---|
| 목표 | 원시 색 클래스 · 임의 hex 클래스를 의미 이름으로 바꾼다. 어두운 화면은 거의 그대로 |
| 사용자 변화 | 어두운 화면 차이 0.5% 이하(상태 글자색 몇 곳이 조금 밝아짐, 목록은 PR 설명) |
| 버전 | Platform patch |
| 스킬 | impeccable(detect 건수가 늘지 않았는지) |
| 시험 | T-04 · T-05 · T-06 |

**단계**

1. [codemod-map.json](design/light/codemod-map.json)을 `dashboard/scripts/codemod/map.json`으로 복사한다.
2. `dashboard/scripts/codemod/light-tokens.mjs`를 만든다. 동작은 [12.3](#123-변환-스크립트-동작). `typescript`(이미 devDependency)의 AST로 문자열 조각만 바꾸고, `index.css`는 `@apply` 줄만, `index.html`은 `<body class>`만 바꾼다.
3. `node scripts/codemod/light-tokens.mjs --dry`로 보고서를 만들고 수동 목록(12.4)을 확인한다. 그다음 `--write`.
4. 수동 목록 중 [12.4](#124-수동-목록) 「PR-2에서 손으로 처리」 표를 이 PR에서 처리한다: 쌍 규칙에서 빠진 어두운 글자 3곳, `AppShell.tsx` 사이드바 `aside` → `bg-sidebar`, 상태 우물 23곳 → `bg-{상태}-tint`와 그 경계 11곳, 팀장 의견 남색 → `lead` 토큰(왼쪽 띠는 PR-5에서 지움), 중립 채움 · 반전 테두리 · 폼 색 · 오류 띠 바탕. 같은 절의 「PR-3 ~ PR-6」 표(그라데이션 · 개인 AI 색 · 진행 막대 등)는 해당 PR로 넘긴다.
5. 어두운 상태 글자 세 값을 최종값으로 바꾼다(11.1 단계 5). 코드모드가 `text-amber-300` · `text-rose-300` · `text-emerald-300`을 `text-warn` · `text-danger` · `text-ok`로 모으므로, 이 세 토큰의 어두운 값을 가장 많이 쓰던 클래스 값으로 맞춰야 차이가 가장 작다. 그 결과 원래 `text-warn`(12곳) · `text-danger`(23곳) · `text-ok`(5곳)였던 글자는 어두운 판에서 조금 밝아진다(대비가 오르는 쪽). 이 목록을 `waivers.json`에 사유와 함께 넣는다.
6. 같은 PR에서 코드모드를 한 번 더 돌려 바뀌는 것이 없음을 확인한다(멱등). PR-2 뒤에 다른 작업이 원시 클래스를 새로 넣으면 그 PR이 스크립트를 다시 돌린다(design-lint L01이 알려 준다).

**수용 기준**

- 어두운 캡처 각 장의 차이 0.5% 이하, 넘는 장은 `waivers.json`에 사유.
- design-lint L01(원시 팔레트) · L02(임의 hex 클래스) 남은 건수 = 수동 목록에서 PR-4 · PR-5로 넘긴 건수와 같다(PR 설명에 파일:줄 표).
- impeccable 파일 검사(`npm --prefix dashboard run lint:impeccable -- --json`) 건수가 PR-1 기준선보다 늘지 않는다.
- pytest(T-04 ~ T-06) · build 통과.

**되돌리기**: revert. 변환은 문자열 치환뿐이라 되돌림이 깨끗하다. 일부만 되돌릴 때는 보고서(`.codemod-report.json`)의 `rule`로 골라 역치환한다.

---

### 11.3 PR-3 · 밝은 테마 바탕 공사

| 항목 | 내용 |
|---|---|
| 목표 | 밝은 판에서 모든 화면이 「읽을 수 있고 깨지지 않는」 상태. 빛 · 유리 · 움직임은 아직 |
| 사용자 변화 | 어두운 화면 그대로. 팀장 · 관리자는 「내 설정 › 화면 테마(시험)」로 밝은 판을 켤 수 있다 |
| 버전 | Platform patch |
| 스킬 | taste `references/effects-usage.md`(밝은 팔레트에서 바탕은 평평하게), impeccable 화면 검사(`shots:impeccable`, 14.1: `low-contrast` · `tiny-text` · `undersized-ui-text`) |
| 시험 | T-07 + 새 시험 `tests/test_light_pr3_foundation.py` |

**단계**

1. **밝은 판 전용 규칙 파일** `dashboard/src/styles/light.css`(새 파일, `index.css` 다음에 가져온다). 모든 규칙은 `:root[data-theme="light"]` 아래에 둔다. 어두운 판에만 있는 장식(메시 그림, 점 격자, 그라데이션 주 단추)을 밝은 판에서 끄고 9장의 밝은 모양을 켠다. PR-7에서 이 파일 내용이 기본이 되고, PR-8에서 어두운 규칙을 지운다.
2. **공통 클래스**(9장): `.panel` · `.card` · `.tile` · `.btn` · `.btn-primary` · `.btn-ghost` · `.input` · `.label` · `.chip` · `.seg-*` · `.trow` · `.page-t` · 스크롤바 · `::selection` · 초점 고리. [components.reference.css](design/light/components.reference.css)의 값을 옮긴다.
3. **서드파티**: FullCalendar 변수 · 규칙(9.13), React Flow 바탕 · 노드 · 선(9.14), Recharts 격자 · 축 · 툴팁을 `var(--chart-*)`로(5.5), vaul 시트 바탕, Sonner 대신 쓰는 자체 토스트 색.
4. **JS 색 상수**(12.6): `AiSignals.tsx:14-17`을 `ENGINE_COLOR = "rgb(var(--c-accent-icon))"` · `ENGINE_INK = "rgb(var(--c-accent))"` · `PERSONAL_COLOR = "rgb(var(--c-personal-icon))"` · `PERSONAL_INK = "rgb(var(--c-personal))"` · `WAIT_COLOR = "rgb(var(--c-warn-icon))"` · `FAIL_COLOR = "rgb(var(--c-danger-icon))"`로. 글자에 쓰는 `AiWorking.tsx:77`은 `_INK`를 쓴다(T-07). `AdminMonitor.tsx:403` `STORE_COLORS`는 `--chart-4cat` 네 변수로, `CostPanel.tsx`의 공급자 색은 `var(--chart-1)` ~ `var(--chart-3)`로.
5. **껍데기**: `index.html` `<body class>`(10.14), 시작 화면 `#boot`의 밝은 규칙(10.14), 로그인 화면(10.14, 오른쪽 그림은 숨김), 색 로고 `assets/brand/source/easytem-logo-horizontal-color.svg` → `dashboard/public/brand/easytem-logo-horizontal-color.svg` 복사 후 밝은 판 사이드바 · 로그인에서 사용.
6. **M-11 변경 강조**(MOTION_PLANS): `@keyframes tick`의 `color: #FFFFFF`가 흰 바탕에서 숫자를 지우는 버그라 밝은 판을 여는 이 PR에서 고친다.
7. **테마 시험 스위치**: `pages/MySettingsPage.tsx`에 「화면 테마(시험)」 두 칸 분할 선택(어둡게 · 밝게)을 `me?.role === "lead"`일 때만 보인다(`AdminConsole.tsx:30-32`와 같은 조건). `lib/theme.ts`의 `useTheme()`을 쓴다. 설명 한 줄: 「밝은 화면은 다듬는 중입니다. 이상한 곳을 보면 알려 주세요.」
8. **밝은 판 대비 고치기**: PR-2가 어두운 판 보존을 우선해 남긴 밝은 판 대비 문제를 axe와 impeccable 화면 검사(`npm --prefix dashboard run shots:impeccable -- --theme light`)로 찾아 고친다. 대표: 글자에 붙은 `text-accent-icon`(흰 바탕 3.62:1) → `text-accent`, 옅은 글자 위 `opacity-60` 겹침.

**수용 기준**

- 밝은 캡처 매트릭스 전체에서: 가로 넘침 0, axe WCAG 2.2 AA 위반 0(라이브 오피스 캐릭터 단추 target-size 기존 1건은 PR-6에서 고침), impeccable 화면 검사 `low-contrast` · `tiny-text` · `undersized-ui-text` 0.
- 어두운 캡처 차이 0(규칙이 모두 `[data-theme="light"]` 아래라 어두운 판이 바뀌지 않는다).
- 팀원 계정(`member`)에는 테마 스위치가 보이지 않는다(새 시험).

**되돌리기**: revert. 시험 스위치를 켠 사람의 저장값은 다음 로드에서 `light`로 남으므로, 되돌릴 때 `index.html` 스크립트가 `light`를 받아도 어두운 판을 쓰도록 `DEFAULT` 강제 줄을 한 번 넣는 방법도 PR 설명에 적어 둔다.

---

### 11.4 PR-4 · 빛 · 유리 · 움직임 시스템과 슬롭 제거

| 항목 | 내용 |
|---|---|
| 목표 | 7장의 빛 6종 · 유리 · 깊이와 8장의 움직임을 시스템으로 만들고, 2.3의 슬롭 신호를 지운다 |
| 사용자 변화 | 모두: 움직임이 짧아지고 줄어든다(화면 이동 즉시, hover 들림 없음, 깜빡이는 점 정지). 밝은 판: 빛 · 유리 |
| 버전 | Platform minor |
| 스킬 | emil(계획서 M-01 ~ M-10 · M-13 ~ M-15 실행, 건마다 `/emil:review-animations`, 끝에 `/emil:interrupt-ui`), taste(`motion.md` · `effects-usage.md`), impeccable(detect 슬롭 규칙 0, 예외는 사유 주석) |
| 시험 | T-08 ~ T-18 |

**단계**

1. MOTION_PLANS.md 머리에 적은 실행 순서대로 한 건씩: M-05(토큰) → M-02 → M-03(`motion` 의존성 삭제까지) → M-01 → M-13 → M-06 → M-07 → M-04 → M-08 → M-10 → M-09 → M-14 → M-15. M-02가 M-03보다 앞인 이유는 두 `layoutId`가 모두 없어져야 `motion`을 지울 수 있어서다. 각 건은 별도 커밋(되돌리기 쉽게). M-11은 PR-3, M-12는 PR-6에서 이미 했거나 할 일이다.
2. 빛 장치 컴포넌트와 유틸(7.1): `.light-studio`, `.light-edge`(+ `BorderBeam variant="edge"`), `SpotlightCard`의 밝은 판 변수(7.1 (3)), `BorderBeam` + `BeamSlotProvider`(화면에 하나), `.light-sweep`, `Led`(9.3). `useOffscreenPause` 훅(`hooks/useOffscreenPause.ts`, IntersectionObserver + `visibilitychange`).
3. 유리(7.3): `.glass-thin` · `.glass-thick`, `@supports not (backdrop-filter: blur(1px))`와 `prefers-reduced-transparency: reduce`에서 불투명. 상단 바는 `useScrolled`(스크롤 0이면 불투명 `canvas`, 넘으면 `glass-thin`).
4. 슬롭 제거(2.3 표): `--glow-teal-*` · `--glow-danger-sm` · `shadow-glow*` · `--grad-brand` · `--grad-surface-hero` 삭제, `AmbientBackdrop` 삭제, 점 격자 · 메시 그림 참조 삭제, `.page-t::before` 막대 삭제, 제목 위 라벨 정리(6.5: `PageHeader`의 `eyebrow` 사용 2곳과 속성 삭제, 시트 · 패널 · 카드의 `kicker` 14개 파일은 제목 아래 보조 줄로 위치만 이동, `.eyebrow`는 표 머리 · `dt` 라벨로만), `uppercase` · `tracking-wide*` 삭제, `t5` 자간 0, `brand-bright` · `#22D3EE` · `#38BDF8` 삭제, 그라데이션 클래스(수동 목록의 `from-` · `via-` · `to-`)를 단색 · 빛 장치로.
5. 층(z): `z-[60]` · `z-[65]` · `z-[79]` 등 임의 값을 5.6 단계 이름으로.
6. 글자(6장): Tailwind `fontSize`의 `t1` 24px · 자간 -0.01em 등 6.2 값, 숫자 `tabular-nums`(`.num` 유틸), `mono`는 코드 · 식별자에만.
7. 이모지 아이콘 정리(12.4 끝 표): 빠른 지시 칩 `⚡🔧📊🔍💡` → lucide 아이콘, 📌 → `Pin`, ⚠ → `TriangleAlert`, ✨ 삭제, 🔒 → 「팀장 전용」 칩. 계획 의견의 반응 ✅ · 👍는 대화 관습이라 그대로 둔다.

**수용 기준**

- emil: M건마다 `/emil:review-animations` 결론 「Approve」(「Block」 0건, 8.5). 계획서마다 적은 Mechanical 검사(grep 0건 등) 통과.
- impeccable 파일 검사(`lint:impeccable`): `side-tab` · `border-accent-on-rounded` · `ai-color-palette` · `gradient-text` · `codex-grid-background` · `gray-on-color` · `bounce-easing` 0건.
- impeccable 화면 검사(`shots:impeccable`, 두 테마 · 1440 · 390의 PR-4 대상 화면): 슬롭 규칙 `dark-glow` · `radial-halo` · `pulsing-dot` · `kicker-above-heading` · `hero-eyebrow-chip` · `side-tab` · `gradient-text`와 품질 규칙 `wide-tracking` 0건. 남는 것은 요소의 `data-impeccable-ignore`와 사유뿐이다(`radial-spotlight-glow` 데스크 첫 패널 1곳, 달력 빗금 `repeating-stripes-gradient`는 PR-6). 파일 검사는 앞의 규칙들을 판정하지 못하므로(14.1) 화면 검사가 빠지면 이 기준을 통과한 것으로 보지 않는다.
- 어두운 판: 캡처를 눈으로 확인(움직임 외 변화가 없는지), 가로 넘침 0.
- 성능: 홈 · 과제 작업실에서 DevTools Performance 10초 기록, 긴 작업(50ms 초과) 수가 기준판보다 늘지 않음. `motion` 지연 청크가 dist에서 사라짐.

**되돌리기**: M건별 커밋을 골라 revert. `motion` 삭제(M-03)를 되돌리면 `package-lock.json`도 같이 돌아간다.

---

### 11.5 PR-5 · 화면 1차 (홈 · 과제 작업실 · 코파일럿 · 모바일 껍데기)

| 항목 | 내용 |
|---|---|
| 목표 | 10.1 · 10.2 · 10.3 · 10.13 · 10.15를 화면별 수용 기준까지 |
| 사용자 변화 | 모두: 화면 배치 정리. 밝은 판: 완성 |
| 버전 | Platform minor |
| 스킬 | taste(화면마다 10장의 스타일과 opening · turn · phone), impeccable(화면마다 `/impeccable critique` 캡처 첨부), emil(새 동작은 8.2 빈도 기준만) |
| 시험 | T-19 · T-20 + 화면별 새 단정(10장 각 절 「시험」) |

**단계**

1. 새 공통 컴포넌트(10.0): `components/PageTabs.tsx`, `components/SubNav.tsx`, `ui.tsx`의 `Led` · `Meter`, `hooks/useScrolled.ts`. `PageTabs`는 `SegTabs`와 같은 키보드 규칙(←/→ · Home · End, `role="tablist"`)이다.
2. 화면 순서: 10.1 내 업무 데스크 → 10.2 팀 전체 현황 → 10.3 과제 작업실(탭 5개, 계획 보드의 팀장 의견 남색 · 띠 삭제 포함) → 10.15 코파일럿 → 10.13 모바일 껍데기 · 오늘 탭.
3. `SegmentedTrackBar` · GPS 단계 막대 · `.meter`를 9.18로 다시 쓴다(밝은 · 어두운 공통 마크업, 색은 토큰).
4. 각 화면의 「지금」 줄 번호는 이 계획의 기준 커밋 `6c88626` 기준이다. 착수 때 줄이 달라졌으면 해당 절의 「지금」을 새 줄로 고쳐 PR 설명에 적는다.

**수용 기준**: 10장 각 절의 「수용 기준」, 밝은 · 어두운 캡처(1440 · 1024 · 390 · 320)에서 가로 넘침 0, axe 0, impeccable critique 지적 중 P0 · P1 0(나머지는 PR 설명 표), 화면별 빛 예산(10.16) 안.

**되돌리기**: 화면별 커밋 revert. 공통 컴포넌트는 다른 화면이 쓰기 전까지 독립.

---

### 11.6 PR-6 · 화면 2차 (달력 · 긴급업무 · 리서치 · 아이디어방 · 내 AI · 설정 · 관리 · 흐름도 · 라이브 오피스)

| 항목 | 내용 |
|---|---|
| 목표 | 10.4 ~ 10.12와 10.14 로그인 그림 자리 |
| 사용자 변화 | PR-5와 같음 |
| 버전 | Platform minor |
| 스킬 | PR-5와 같음. 달력은 emil M-12 |
| 시험 | T-21 + 화면별 새 단정 |

**단계**

1. 10.4 달력(+ M-12, 빗금은 `repeating-stripes-gradient` 예외: 달력 감싸개 요소에 `data-impeccable-ignore="repeating-stripes-gradient"`, CSS 빗금 규칙 위에 사유 주석 `/* taste roster 「conflicts by texture and text」: 병목은 색이 아니라 무늬와 글자로 */`) → 10.5 긴급 → 10.6 리서치 → 10.7 아이디어방 → 10.8 내 AI 연결 → 10.9 내 설정 → 10.10 관리 → 10.11 흐름도 → 10.12 라이브 오피스(`OFFICE_PALETTE`, 캐릭터 단추 24px 이상).
2. 관리자 콘솔의 세 겹 `SegTabs`를 `PageTabs` → `SubNav` → 분할 선택으로(10.10). 되돌릴 수 없는 승인 동작의 확인 문구 「반영 후 되돌릴 수 없음」.
3. 결정 5가 「받음」이면 로그인 · 안내 그림 새 판을 넣는다(10.14 요청 목록). 그림이 아직 없으면 오른쪽 그림 자리는 빈 `canvas`로 두고 PR-7로 넘긴다.

**수용 기준**: PR-5와 같다. 추가로 라이브 오피스 axe target-size 0, 흐름도 1,000 노드 합성 자료에서 끌기 · 확대 60fps 근처(DevTools 프레임 차트, 기준판보다 나빠지지 않음).

---

### 11.7 PR-7 · 기본값 전환과 전체 검수

| 항목 | 내용 |
|---|---|
| 목표 | 밝은 판을 모두의 기본으로. 검사를 차단 모드로 |
| 사용자 변화 | **모두 밝은 화면.** 어두운 판은 `?theme=dark`로만 열린다(되돌리기용, 화면에 스위치 없음. 결정 1이 「둘 다 유지」면 스위치를 「내 설정」에 모두에게 연다) |
| 버전 | Platform minor(「밝은 화면 전환」) |
| 스킬 | taste(전체 캡처로 일관성), emil(`/emil:review-animations` 전체 1회, `/emil:find-animation-opportunities`), impeccable(`/impeccable audit` · `/impeccable polish`, detect 차단) |
| 시험 | T-22 ~ T-25 |

**단계**

1. `index.html`: 스크립트 `DEFAULT = "light"`, 정적 메타 `theme-color` `#F5F8FA` · `color-scheme` `light` · 상태 표시줄 `default`. `public/manifest.json` `background_color` · `theme_color` `#F5F8FA`. `scripts/brand/build_brand_assets.mjs:28` `BG = "#F5F8FA"`로 아이콘 · 시작 그림 · og 그림을 다시 만든다(T-22 ~ T-24).
2. `design-tokens.css`의 `:root` 기본 블록을 밝은 값으로(어두운 값은 `:root[data-theme="dark"]`에만 남김). `light.css`의 `[data-theme="light"]` 범위를 풀어 기본 규칙으로 합친다.
3. 옛 Tailwind 이름 삭제: `ink` · `zinc` 재정의 · `emerald` 재정의 · `brand.ink` · `brand-bright` · `st` · `seg`(코드에서 사용 0건을 design-lint L01 · L04로 확인한 뒤, T-25).
4. 검사 차단: CI에 `node dashboard/scripts/design-lint.mjs --strict`, `npm --prefix dashboard run lint:impeccable -- --strict --github`(Actions 주석. 래퍼가 네트워크 · Pro 엔진을 끈다, 14.1). SARIF는 저장소에 GitHub 코드 스캐닝(비공개 저장소는 Advanced Security 필요)이 켜져 있을 때만 올린다. 아니면 `--json` 결과를 아티팩트로 남기고 건수로 판정한다(14.3).
5. 전체 검수(14장): 캡처 매트릭스 전부, axe, `/impeccable audit`(접근성 · 성능 · 반응형 · 테마), `/impeccable polish`, 팀원 2명 실사용 확인(14.5).
6. `docs/DEVELOPMENT_STATUS.md` · `CHANGELOG_PLATFORM.md`에 「밝은 화면 전환」과 되돌리는 방법(`?theme=dark`, 스크립트 `DEFAULT` 한 줄).

**수용 기준**: 14.3 「PR-7 관문」 전부. 운영 배포 후 `/health` Platform 번호 확인, 팀장 PC · 휴대폰(홈 화면 앱 포함)에서 첫 화면이 밝게 뜨는지 확인(홈 화면 앱은 다시 설치해야 상태 표시줄 색이 바뀔 수 있다고 안내).

**되돌리기**: 급하면 `index.html` 스크립트의 `DEFAULT`를 `"dark"`로 바꾸는 한 줄 PR(어두운 토큰과 규칙이 PR-8 전까지 남아 있다). 완전히 되돌리려면 PR-7 revert.

---

### 11.8 PR-8 · 어두운 토큰 정리 (한 릴리스 뒤)

결정 1이 「남기지 않음」(권장)일 때만 한다. PR-7 배포 뒤 한 릴리스(2주 정도) 동안 되돌림 요청이 없으면:

1. `design-tokens.css`의 `:root[data-theme="dark"]` 블록, `light.css` 밖에 남은 어두운 전용 규칙, `#boot` 어두운 규칙을 지운다. 옛 변수 이름(`--color-*` · `--rdax-*` · `--surface-1` ~ `3` · `--radius-*`)은 별칭으로 계속 둔다(호출부와 시험이 본다, 비용 없음).
2. `public/brand`의 어두운 전용 그림(`hero-mesh-dark.*`, `auth-bg-v2.*`, `blueprint-dot-grid.svg`, `noise-texture.*`, `studio-hardware-hero.*`, `easytem-symbol-ondark.svg`)을 지운다. 지우기 전에 `grep -rn` 사용처 0건, 서버(`core/`)가 이 경로를 내보내지 않는지 확인한다.
3. `index.html` 스크립트에서 `?theme=dark` 처리를 지우고 `data-theme="light"` 고정. `lib/theme.ts`의 스위치는 남겨도 되지만 화면에 노출하지 않는다.
4. ADR에 「어두운 판 삭제 완료」를 덧붙인다.

버전 patch. 시험: `tests/test_light_pr1_tokens.py`의 「두 블록 이름 집합 같음」 단정을 「밝은 블록 하나」로 바꾼다(T-26).

### 11.9 다른 작업과 맞추기

- **PR 87(LLM 3종 · 엔진 실무화 · 코파일럿 v2 계획)**: 그 계획의 구현 PR이 코파일럿 · 다음 행동 추천 화면을 바꾼다. 이 계획의 PR-1이 먼저 병합되면 그쪽은 처음부터 의미 클래스(`text-fg-muted`, `bg-surface`, `border-line` …)로 쓴다. 그쪽이 먼저면 PR-2 코드모드가 같이 바꾼다. 코파일럿 화면 배치(10.15)는 코파일럿 v2의 정보 구조(추천 카드 순서, 이유 표시)를 따르고 이 계획은 색 · 빛 · 움직임만 정한다. 두 계획이 같은 파일(`GlobalCopilot.tsx`, `NextActionWidget.tsx`)을 고치는 PR이 동시에 열리면 나중에 병합하는 쪽이 맞춘다.
- **ADR 번호**: PR 87이 032 ~ 040을 제안했다. 이 계획의 ADR은 병합 시점의 다음 번호.
- **Engine 산출물 화면**: 회로도 · 시뮬레이터 HTML · 실험 시트는 Engine이 만든 파일이라 이 계획에서 색을 바꾸지 않는다(10.3). 작업실의 무대(`EngineeringStudio.tsx:45-52`)만 밝게 하고, 산출물 HTML 안의 어두운 색은 Engine 쪽 작업으로 넘긴다(Engine 이력에 「밝은 대시보드에 맞춘 산출물 색」 후속 항목).

---

## 12. 코드 변환표

이 장은 PR-2(코드모드)와 PR-3 ~ PR-6의 손 작업이 **무엇을 무엇으로** 바꾸는지 정한다. 기계가 읽는 원본은 [codemod-map.json](design/light/codemod-map.json)이고, 이 장은 사람이 읽는 요약과 판단 기준이다. 둘이 다르면 JSON을 고치고 이 장을 맞춘다. 줄 번호는 모두 기준 커밋 `6c88626`이다.

### 12.1 규모

세는 방법: `dashboard/src`의 `.ts` · `.tsx` 문자열 조각과 `index.css`의 `@apply` 줄을 공백으로 나누고, 변형 접두사(`hover:` · `md:` · `group-hover:` …)와 투명도 접미사(`/40` · `/[0.06]`)를 뗀 뒤 색을 받는 접두사(`text-` `bg-` `border-` `ring-` `divide-` `outline-` `decoration-` `from-` `via-` `to-` `accent-`)에 색 이름이 붙은 단어를 셌다. 2.2의 개수는 `grep` 결과라 조금 다르다(주석 · 문서 문자열 포함). 코드모드의 기준은 이 표다.

| 구분 | 개수 | 비율 | 처리 |
|---|---:|---:|---|
| 이미 의미 이름(`text-fg-muted` · `border-line` · `bg-brand` 등 20종) | 561 | 17% | 그대로(`keep`) |
| 규칙으로 자동 변환(규칙 130개) | 2,512 | 78% | PR-2 코드모드 |
| 쌍 규칙 · 수동(81종) | 162 | 5% | PR-2 쌍 규칙 + 12.4 표에 적은 PR |
| 합계 | 3,235 | | 고유 조합 399종(투명도 뗀 이름 219종) |

- 자동 변환 2,512개의 종류: 글자 1,712 · 바탕 457 · 경계 294 · 고리 27 · 그라데이션 정지점 15 · 구분선 5 · 밑줄 1 · 윤곽 1.
- 가장 많은 것: `text-zinc-400` 595 · `text-zinc-300` 198 · `text-zinc-100` 189 · `text-zinc-200` 163 · `text-zinc-500` 107 · `text-amber-300` 85 · `text-brand-ink` 77 · `text-rose-300` 59.
- 문자열을 조립해 만드는 클래스(`` `bg-${tone}-500` ``)는 0곳이다. 그래서 문자열 치환만으로 빠짐없이 바꿀 수 있다. 앞으로도 조립하지 않는다(design-lint가 막지는 않으므로 리뷰 점검표에 둔다).
- 클래스가 아닌 색: TS · TSX 안의 hex · rgb 문자(인라인 `style`, 상수, SVG 속성)는 12.6, `index.css` 원시 색 91곳과 `design-tokens.css`는 12.5.

### 12.2 자동 규칙 요약

모든 규칙은 앞의 변형 접두사를 그대로 둔다(`hover:text-zinc-100` → `hover:text-fg-strong`). 투명도는 「유지」가 기본이다(`bg-rose-500/20` → `bg-danger-led/20`). 「흡수」는 투명도에 따라 이름을 고르고 접미사를 지운다.

**중립 글자** (어두운 값이 지금과 같거나 거의 같다)

| 지금 | 바꾼 뒤 | 어두운 판 |
|---|---|---|
| `text-white` · `text-zinc-50` · `text-zinc-100` · `text-slate-100` | `text-fg-strong` | `#F8FAFC` (`white` · `zinc-100`은 아주 조금 바뀜) |
| `text-zinc-200` | `text-fg` | 같음 |
| `text-zinc-300` | `text-fg-secondary` | 같음 |
| `text-zinc-400` | `text-fg-muted` | 같음 |
| `text-zinc-500` | `text-fg-subtle` | 같음 |
| `text-[#041416]` · `text-[#021314]` | `text-fg-on-accent` | `#041416` |

**표면**

| 지금 | 바꾼 뒤 |
|---|---|
| `bg-ink-950`, 어두운 hex 12종(`bg-[#08090C]` ~ `bg-[#0D1015]`, 밝기 `#0D1018` 이하) | `bg-canvas` |
| `bg-ink-900` · `bg-ink-850`, hex 7종(`bg-[#0F1117]` ~ `bg-[#11151E]`, `#13182A` 이하) | `bg-surface` |
| `bg-ink-800`, hex 4종(`bg-[#121927]` · `bg-[#141928]` · `bg-[#161922]` · `bg-[#1F1F25]`) | `bg-surface-subtle` |
| `bg-ink-700` | `bg-surface-raised` |
| `bg-press` | `bg-surface-press` |
| `bg-zinc-50` · `bg-zinc-100` · `bg-zinc-200`(반전 알약 밖에서) | `bg-fg-strong` |
| `bg-zinc-300` · `bg-zinc-500` | `bg-fg-secondary` · `bg-fg-subtle` |

- 사이드바 `aside`(AppShell)의 `bg-ink-900`은 자동 규칙이 `bg-surface`로 바꾸므로, PR-2 손 작업으로 `bg-sidebar`로 고친다(12.4).

**막**

| 지금 | 바꾼 뒤 |
|---|---|
| `bg-white/NN` | `bg-overlay/NN` (밝은 판은 잉크색 막이 된다. 단색 `bg-white`는 수동) |
| `bg-black/NN` | `bg-scrim/NN` (단색 `bg-black`은 수동) |

**청록**

| 지금 | 바꾼 뒤 |
|---|---|
| `bg-[#01B2BA]` | `bg-brand` (두 테마 모두 `1 178 186`. 짝 글자가 있으면 쌍 규칙이 먼저) |
| `bg-[#1CC2C9]` | `bg-accent-solid-hover` |
| `text-brand` · `text-[#01B2BA]` | `text-accent`. lucide 아이콘의 `className`이면 `text-accent-icon`(아이콘 규칙) |
| `text-brand-ink` · `text-[#7CEAEF]` · `text-[#5EEAD4]` · `text-[#2DD4BF]` · `text-[#5FD4DA]` · `text-[#67D4D9]` · `text-[#6EE7EB]` | `text-accent` |
| `border-brand` · `border-[#01B2BA]` | `border-accent-line` |
| `border-brand-ink` | `border-accent` |
| `ring-brand` · `ring-[#01B2BA]` | `ring-accent-line` |
| `outline-brand` | `outline-focus` |

- 단색 `bg-brand`(16곳)는 두 테마 모두 `#01B2BA`다. 점 · 빛에는 맞지만 흰 바탕에서 2.6:1이라 **정보를 가진 막대 · 칸**(3:1 필요)에는 부족하다. 화면 PR(PR-5 · PR-6)이 해당 화면을 고칠 때 막대는 `.meter`(9.18), 칸은 `bg-accent-icon`으로 바꾼다. design-lint가 잡지 않으므로 화면 PR 점검표에 「단색 `bg-brand` 쓰임 확인」을 넣는다.

**상태 채움(LED) · 상태 글자 · 아이콘**

| 지금 | 바꾼 뒤 |
|---|---|
| `bg-emerald-400` · `bg-emerald-500` · `bg-ok` | `bg-ok-led` |
| `bg-run` | `bg-run-led` |
| `bg-amber-400` · `bg-amber-500` · `bg-warn` | `bg-warn-led` |
| `bg-rose-400` · `bg-rose-500` · `bg-danger` | `bg-danger-led` |
| `bg-personal` | `bg-personal-led` |
| `from-` · `via-` · `to-` + `ok` · `run` · `warn` · `danger` · `personal` | 같은 위치의 `*-led` |
| `text-emerald-200` · `-300` · `-400` | `text-ok` |
| `text-emerald-500` | `text-ok-icon` |
| `text-amber-100` ~ `-400` | `text-warn` |
| `text-amber-500` | `text-warn-icon` |
| `text-rose-100` ~ `-400` · `text-red-300` · `text-[#F07A72]` | `text-danger` |
| `text-rose-500` | `text-danger-icon` |
| `text-[#9BD283]` | `text-run` |

- 투명도가 붙은 상태 채움(`bg-amber-500/10` 등)은 `bg-warn-led/10`처럼 투명도를 유지한다. 흰 바탕 위에서 옅은 크림 · 분홍 막이 되므로 그대로 쓸 만하다. 다만 칩은 9.3에서 `*-tint` 바탕으로 통일하므로 화면 PR에서 `chip data-tone`으로 옮긴다.
- 어두운 판의 상태 글자는 PR-2에서 최종값이 된다(5.3 어두운 열). `text-amber-300` → `text-warn`처럼 가장 많이 쓰던 값으로 모으므로 원래 `text-warn`이던 12곳, `text-danger` 23곳, `text-ok` 5곳이 조금 밝아진다(11.2 단계 5).

**경계 · 고리 · 구분선 · 윤곽**

| 지금 | 바꾼 뒤 |
|---|---|
| `border-white/NN` | 흡수: `[0.05]` ~ `[0.1]` · `/10` → `border-line`, `/12` · `[0.12]` · `/15` · `[0.15]` · `/20` → `border-line-strong`. 단색은 수동(`border-fg-strong`) |
| `border-zinc-500` | `border-line-control` |
| `border-zinc-600` · `border-zinc-700` | `border-line-strong` |
| `border-zinc-800` | `border-line` |
| `border-emerald-400` ~ `-600` | `border-ok-icon` |
| `border-amber-400` · `-500` · `border-warn` | `border-warn-icon` |
| `border-rose-400` ~ `-600` · `border-danger` | `border-danger-icon` |
| `ring-white/NN` | 흡수: `ring-line` |
| `ring-ink-850` | `ring-surface` (겹친 아바타의 바탕색 고리) |
| `ring-amber-400` · `ring-warn` | `ring-warn-icon` |
| `ring-rose-400` · `-500` · `ring-danger` | `ring-danger-icon` |
| `divide-white/NN` | 흡수: `divide-line` |
| `decoration-zinc-600` | `decoration-line-strong` |

**쌍 규칙** (한 문자열 안의 두 단어를 함께 본다. 단일 규칙보다 먼저 적용한다)

| 규칙 | 조건 | 바꾼 뒤 | 이유 |
|---|---|---|---|
| `PAIR-teal-fill` | 청록 단색 채움(`bg-brand` · `bg-[#01B2BA]` · `bg-[#1CC2C9]`) + 어두운 글자(`text-[#041416]` · `text-[#021314]` · `text-[#090B10]` · `text-[#09090B]` · `text-ink-950` · `text-zinc-950` · `text-black`), 같은 문자열에 그라데이션 없음 | `bg-accent-solid` + `text-fg-on-accent`, `hover:bg-[#01B2BA]/90` · `hover:bg-brand/90` → `hover:bg-accent-solid-hover` | 주 단추 색 쌍. 밝은 판에서 흰 글자 4.98:1, 어두운 판은 지금과 같다 |
| `PAIR-inverse` | 밝은 채움(`bg-zinc-50` · `-100` · `-200` · `bg-[#FAFAFA]` · `bg-white`) + 어두운 글자, 그라데이션 없음 | `bg-fg-strong` + `text-surface`, `hover:bg-white` → `hover:bg-fg` | 반전 단추 · 알약. 어두운 판은 지금과 같고, 밝은 판에서는 잉크 채움 + 흰 글자 |

- 대상(기준 커밋, AST 기준): 청록 쌍 5곳(`UrgentTaskPanel.tsx:222` · `NextActionWidget.tsx:120, 197` · `GlobalCopilot.tsx:846` · `MorningDesk.tsx:339`의 조건식 안 문자열), 반전 쌍 3곳(`AiQuickSheet.tsx:76` · `SessionExpiredBanner.tsx:11` · `index.css:73` `.btn-ok`). 정규식 검사로는 `MorningDesk.tsx:339`가 「채움 없는 어두운 글자」로 보였지만, 조건식 안의 문자열 조각 하나에 두 단어가 같이 있어 AST에서는 쌍 규칙이 잡는다. PR-2 보고서에서 이 줄이 `PAIR-teal-fill`로 바뀌었는지 확인한다.
- 그라데이션이 같은 문자열에 있으면 쌍 규칙을 쓰지 않는다(7곳). 그 줄은 12.4의 그라데이션 묶음에서 화면 PR이 다시 쓴다.

**아이콘 규칙**: `text-brand` · `text-[#01B2BA]`가 `lucide-react`에서 가져온 컴포넌트의 `className` 속성 값(문자열 또는 템플릿 문자열)에 바로 있으면 `text-accent-icon`(밝은 판 `#0C959C`, 아이콘은 3:1이면 충분), 그 밖이면 `text-accent`(글자는 4.5:1이 필요해 `#097C82`).

**그대로 두는 이름 20종**: `bg-brand` · `bg-line-strong` · `border-l-line-strong` · `border-line` · `border-line-control` · `border-line-inspect` · `border-line-strong` · `divide-line` · `from-brand` · `via-brand` · `to-brand` · `text-danger` · `text-fg` · `text-fg-muted` · `text-fg-strong` · `text-fg-subtle` · `text-ok` · `text-personal` · `text-run` · `text-warn`. 이름은 그대로지만 값이 테마 변수가 되므로 밝은 판에서 저절로 바뀐다.

### 12.3 변환 스크립트 동작

`dashboard/scripts/codemod/light-tokens.mjs`(PR-2, 새 파일). 의존성은 이미 devDependency인 `typescript`와 Node 내장 모듈뿐이다.

1. **읽기**: `map.json`을 읽고 시작할 때 검사한다. 어떤 규칙의 `to`가 다른 규칙의 `from`이면 멈춘다(두 번 돌려도 같은 결과가 나오게 하는 조건).
2. **대상**: `dashboard/src/**/*.{ts,tsx}`, `dashboard/src/index.css`의 `@apply` 줄, `dashboard/index.html`의 `<body class="…">`. `dashboard/dist`, `node_modules`, `*.test.*`는 건너뛴다.
3. **문자열 찾기**: `ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)`로 읽고 `StringLiteral` · `NoSubstitutionTemplateLiteral` · `TemplateHead` · `TemplateMiddle` · `TemplateTail`의 글자 범위만 고친다. 코드 · 주석 · 정규식은 건드리지 않는다.
4. **단어 나누기**: 공백으로 나누고 공백은 그대로 보존한다. 단어마다 ① 앞의 `!`(important) ② 변형 접두사(대괄호 밖의 마지막 `:`까지) ③ 바탕 이름 ④ 투명도 접미사(`/NN` · `/[0.xx]`)로 쪼갠다. 템플릿 문자열의 `${…}` 경계에서 끊긴 단어는 바꾸지 않고 수동 목록에 올린다.
5. **적용 순서**: 문자열 하나마다 쌍 규칙 → 아이콘 규칙 → 단일 규칙. 쌍 규칙의 「어두운 글자」 자리(`*dark-text*`)는 조건에 걸린 그 글자 단어를 뜻한다.
6. **투명도**: `keep`은 접미사를 그대로 붙이고, `consume`은 `alpha_map`으로 이름을 고른 뒤 접미사를 지운다. `alpha_map`에 없는 투명도는 바꾸지 않고 수동 목록에 올린다. 단색이 수동인 규칙(`bg-white` · `bg-black` · `border-white`)은 투명도가 없으면 바꾸지 않는다.
7. **아이콘 판정**: 파일의 `import … from "lucide-react"` 이름을 모은 뒤, 문자열이 그 이름의 JSX 요소 `className` 속성 값(바로 또는 템플릿 문자열 안)인지 본다.
8. **쓰기**: 바꾼 범위를 뒤에서부터 끼워 넣어 위치가 밀리지 않게 한다. 파일의 줄바꿈(LF · CRLF)과 마지막 줄바꿈 유무를 그대로 둔다. 바뀐 파일만 쓴다.
9. **보고서**: `dashboard/.codemod-report.json`(커밋하지 않음). 바꾼 것 `{ file, line, from, to, rule }`, 수동 `{ file, line, token, suggest, note }`, 규칙별 건수. 화면에는 규칙별 건수와 수동 건수만 찍는다.
10. **옵션**: `--dry`(기본, 보고서만), `--write`, `--check`(바뀔 것이 하나라도 있으면 종료 코드 1, 멱등 확인과 이후 CI용), `--rule <id 접두사>`(일부만), `--files <glob>`.
11. **시험**: `dashboard/scripts/codemod/light-tokens.test.mjs`(`node:test`). 가짜 파일로 변형 접두사, 투명도 유지 · 흡수, 두 쌍 규칙과 그라데이션 예외, 아이콘 규칙(lucide 요소 · 일반 `span`), 템플릿 조각, `${}` 경계 단어, `@apply` 줄, 바꿀 것 없는 파일 무변경, 두 번 실행 무변경을 확인한다. 루트 pytest의 새 시험(13.2)이 이 파일을 `node --test`로 돌린다(Node가 없으면 건너뜀, `test_platform_1230.py`의 Node 시험과 같은 방식).

### 12.4 수동 목록

코드모드가 바꾸지 않고 보고서에 올리는 것과, 다른 PR에서 손으로 다시 쓰는 것이다. 「PR」 열이 그 일을 하는 PR이다. PR-2에서 넘긴 줄은 PR-2 설명에 파일:줄 표로 남기고, design-lint L01 · L02 남은 건수가 이 표의 PR-4 이후 몫과 같아야 한다(11.2 수용 기준).

**PR-2에서 손으로 처리**

| 묶음 | 위치 | 지금 | 바꾼 뒤 |
|---|---|---|---|
| 채움 없는 어두운 글자 | `GlobalCopilot.tsx:890` 제안 개수 배지 | `bg-amber-400 … text-zinc-950 shadow` | 개수 배지(9.3): `bg-warn-tint text-warn ring-1 ring-inset ring-warn-icon/30`, `shadow` 삭제 |
| | `ArtifactStudio.tsx:511` 슬라이드 썸네일 「변경」 | `bg-amber-500/80 … text-black` | `bg-warn-tint text-warn`(썸네일 위 작은 칩) |
| | `MorningDesk.tsx:339` | 쌍 규칙 확인(12.2) | 보고서에서 `PAIR-teal-fill` 적용을 확인, 안 됐으면 같은 값으로 손 수정 |
| 사이드바 | `AppShell.tsx` `aside` | `bg-ink-900`(자동 규칙이면 `bg-surface`) | `bg-sidebar` |
| 상태 우물 23곳 | `bg-rose-950` 12(ActionRadarWidget · MailDraftModal · MobileAiCommandSheet · SlackDeliveryBar · ui · index.css) · `bg-amber-950` 4 · `bg-emerald-950` 2 · `bg-rose-900` 2(ActionRadarWidget:131 · FieldCapture:122) · `bg-amber-900` 1 · `bg-emerald-900` 1 · `bg-orange-950` 1(ui.tsx:36 비용 차단) | 어두운 상태 우물 | `bg-{상태}-tint`(투명도 유지). 비용 차단(주황)은 `warn` |
| 상태 우물 경계 11곳 | `border-rose-900` 6 · `border-rose-700` 2 · `border-rose-800` 1 · `border-amber-800` 1 · `border-orange-500` 1 | 어두운 테두리 | `border-danger-icon/40` · `border-warn-icon/40` |
| 팀장 의견 남색 | `PlanReviewBoard.tsx:105-114` · `ProjectDialogPanel.tsx` · `MorningDesk.tsx`(`bg-indigo-300` 4 · `text-indigo-100` 3 · `border-indigo-300` 3 · `text-indigo-200` 1 · `ring-indigo-300` 1) | 남보라 | `bg-lead-tint` · `text-lead` · `border-lead-line` · `ring-lead-line`(투명도 유지). 왼쪽 띠 삭제는 PR-5(T-06 · T-20) |
| 중립 점 · 막대 · 손잡이 | `bg-zinc-600` 6(AdminMonitor · AnnualGanttView · MobileAiCommandSheet · MobileBottomSheet · TeamPulseWidget) · `bg-zinc-700` 2(ActionRadarWidget · AdminConsole) · `bg-zinc-900` 1(AuthContext) | 회색 채움 | 쓰임별: 꺼진 점 · 시트 손잡이 `bg-line-control`, 빈 막대 · 칸 `bg-surface-press`, 우물 `bg-surface-sunken` |
| 반전 · 강조 테두리 | `border-zinc-100` 2 · `border-zinc-400` 2(AnnualGanttView 오늘 표시) · `border-fg` 1(ScheduleCalendarPage) · 단색 `border-white` 1(CharacterCustomizer.tsx:79 고른 색 견본) | 밝은 테두리 | `border-fg-strong` |
| 겹침 고리 | `border-ink-800` · `border-ink-850`(AdminMonitor 아바타 겹침) | 바탕색 테두리 | `border-surface` |
| 폼 색 | `accent-emerald-500` 2(AdminConsole · ProviderAdmin) · `accent-amber-500` 1 · `accent-zinc-500` 1(ArtifactLibrary) | 확인란 · 범위 입력 | `accent-accent-solid` · `accent-warn-icon` · `accent-fg-subtle` |
| 오류 띠 바탕 | `bg-[#1A0B0E]` 2(AiQuickSheet · SessionExpiredBanner) | 어두운 빨강 | `bg-danger-tint` |
| 단색 흰색 · 검은색 | 켜고 끄기 손잡이 `bg-white` 2(AdminMonitor.tsx:160 · AdminConsole.tsx:194) | 흰 손잡이 | PR-3의 `.switch-thumb`(9.2)로 옮기기 전까지 그대로 |
| | 산출물 종이 `bg-white` 2(EngineeringStudio.tsx:51 · :85) · 전체 화면 슬라이드 `bg-black` 1(MobileSlideViewer.tsx:74) | 두 테마 모두 같은 색이 맞음 | 그대로 + `design-lint-disable-next-line L01: 산출물 종이` 예외 주석 |

**PR-3 ~ PR-6에서 손으로 처리**

| 묶음 | 위치 | 바꾼 뒤 | PR |
|---|---|---|---|
| 켜고 끄기 | AdminMonitor.tsx:160 · AdminConsole.tsx:194 | `.switch` · `.switch-thumb`(9.2) | PR-3 |
| 근거 등급 B | `ui.tsx:139` `GradeMark`(A 청록 · B 하늘 · C 호박) | A `chip data-tone="ok"`, B 중립 `tag`, C `chip data-tone="warn"` | PR-3 |
| 상태표 두 개 | `ui.tsx:8-37` `SIGNAL_META` · `STATUS_META` | 클래스 문자열 대신 `data-tone` + `chip`(9.3). `animate-pulsering` · `animate-pulse`는 PR-4 M-10이 지운다 | PR-3 |
| 출처 표시(Slack, 보라) | `TeamPulseMatrix.tsx:19, 70` · `UrgentTaskPanel.tsx:19` · `AdminConsole.tsx:238` | 중립 `tag` + 출처 이름. 대시보드 출처 숫자(`text-[#6EE7EB]`)도 `fg-strong` | PR-5(10.2) · PR-6(10.5 · 10.10) |
| 카드 머리 아이콘(하늘 · 하늘청) | `AdminConsole.tsx:142`(`text-sky-300`) · `:283`(`text-cyan-300`) | `text-fg-muted`(카드 머리 아이콘은 중립 18px, 9.5) | PR-6(10.10) |
| 정보 칩(하늘청) | `AdminConsole.tsx:316`(`border-cyan-500/25 bg-cyan-500/10 text-cyan-200`) · `ReferenceVaultPanel.tsx:111`(「팀원 읽기 전용」) | 중립 `tag` | PR-6(10.10) |
| 내 AI 확인 중(하늘) | `MyAiConnectionPage.tsx:477, 611, 809` | `chip data-tone="personal"` · `text-personal`(내 PC AI가 일하는 중이라는 뜻) | PR-6(10.8) |
| 진행 막대 `seg-*` | `SegmentedTrackBar.tsx`(`bg-seg-done` · `-run` · `-bad` · `-todo`) · `AgentTelemetryPanel.tsx`(`bg-seg-todo` · `bg-[#27272A]`) | 9.18 `.seg-cell[data-status]` | PR-5 |
| 공학 스튜디오 무대 | `EngineeringStudio.tsx:48`(`bg-[#0A0E18]` · `border-white/[0.06]`) | `bg-surface-sunken` + `border-line` | PR-5(10.3) |
| 빛 쓸기 막대 | `AiPulseBanner.tsx:72`(`ai-sweep-bar … via-[#5EEAD4]`) · `bg-[#5EEAD4]` 3곳(AiPulseBanner) | `.light-sweep`(7.1 (5)), 점은 `Led`(9.3) | PR-4 |
| 밀어서 동작 | `SwipeableRow.tsx:17-19`(그라데이션 3종 + 어두운 글자, `text-[#1A1003]` 포함) | 완료 `bg-accent-solid text-fg-on-accent`, 삭제 `btn-danger-solid` 색, 보조 `bg-surface-press text-fg-strong`(10.13) | PR-5 |
| 라이브 오피스 파랑 | `LiveOffice.tsx`(`text-[#60A5FA]` 1) | `OFFICE_PALETTE`(12.6) | PR-6 |

**그라데이션 30곳** (`bg-gradient-to-*` 기준. 같은 줄의 `from-` · `via-` · `to-` 정지점 hex 23종도 이 일과 함께 사라진다)

| 묶음 | 위치 | 바꾼 뒤 | PR |
|---|---|---|---|
| 단추 · 원형 아이콘 채움 | `GlobalCopilot.tsx:622, 885` · `MobileAiCommandSheet.tsx:278, 482` | 단색 `bg-accent-solid` + `text-fg-on-accent`(주 단추), 떠 있는 버튼은 `glass` 알약(10.15). 번짐 그림자 삭제 | PR-4 |
| 윗변 반사선 | `MobileTactileCard.tsx:82` · `MobileAiCommandSheet.tsx:270` · `SpotlightCard.tsx:86` · `MobileBottomSheet.tsx:47` | 줄을 지운다. 시트 2곳은 `.glass-thick`(7.3)의 `--glass-edge`가 같은 일을 하고, 카드 2곳은 `e1` 그림자와 경계로 충분하다 | PR-4 |
| 카드 위 상태 띠 | `AdminMonitor.tsx:76` · `ui.tsx:124` · `StatusHome.tsx:56`(2px `from-danger via-danger/50 to-transparent`) | 띠 삭제. 카드 머리에 `StatusMark` + 글자, 경계 `border-danger-icon/40` · `border-warn-icon/40` | PR-4 |
| 진행 채움 | `UrgentTaskPanel.tsx:334` · `AdminMonitor.tsx:260, 376` · `MobileTactileCard.tsx:129` | `.meter`(9.18, 단색 `accent-600`, 80% 이상 `warn-icon`) | PR-5 · PR-6 |
| 단계 번호 · 연결선 | `Workspace.tsx:11, 33`(`from-brand to-brand-bright`) | 완료 번호 `bg-accent-soft text-accent-strong` + 체크, 연결선 `bg-accent-line` 2px | PR-5(10.3) |
| 화면 · 카드 바탕 | `MorningDesk.tsx:134`(히어로) · `NextActionWidget.tsx:112, 138` · `UrgentTaskPanel.tsx:288` · `MobileTactileCard.tsx:27-29` · `AiPulseBanner.tsx:40` · `GlobalCopilot.tsx:597` | 히어로 하나만 `.light-studio`(화면의 빛 하나, 10.16), 나머지는 `surface` + 상태면 `*-tint` 칸 | PR-5 · PR-6 |

**이모지 아이콘** (TSX 문자열 안. 반응 이모지는 대화 관습이라 그대로)

| 위치 | 지금 | 바꾼 뒤 | PR |
|---|---|---|---|
| `MobileAiCommandSheet.tsx` 빠른 지시 칩 6 | ⚡ 🔧 📊 🔍 💡 | lucide `Zap` · `Wrench` · `BarChart3` · `Search` · `Lightbulb`(16px `accent-icon`) | PR-4 |
| `GlobalCopilot.tsx` 상시 관심 지시 4 | 📌 | lucide `Pin` | PR-4 |
| `ReferenceVaultPanel.tsx` 3 · `AdminConsole.tsx` 1 | 🔒 | 「팀장 전용」 중립 `tag` + lucide `Lock` 14px | PR-4 |
| `App.tsx` 1 | ⚠ | lucide `TriangleAlert` `warn-icon` | PR-4 |
| `UrgentTaskPanel.tsx` 1 | ✨ | 삭제(장식) | PR-4 |
| `AiWorking.tsx` 2 · `AiPulseBanner.tsx` 1 | ✓ 글자 | lucide `Check` 또는 `StatusMark shape="ok"` | PR-4 |
| `PlanReviewBoard.tsx` 반응 4 | ✅ 👍 | 그대로(design-lint L12 허용 목록) | – |
| `MobileAppShell.tsx` 1 | ☰(주석) | 해당 없음 | – |

### 12.5 CSS 손 수정 (`index.css` · `design-tokens.css`)

**`design-tokens.css`** (PR-1)

- `theme("colors.…")` 39곳을 모두 `rgb(var(--c-…))`로 바꾼다. 대응표는 [theme-tokens.css](design/light/theme-tokens.css) 끝의 「옛 이름」 블록이다. 예: `--color-surface: rgb(var(--c-surface))`, `--rdax-text-secondary: rgb(var(--c-fg-muted))`, `--chart-ok: rgb(var(--c-ok-icon))`(`--chart-baseline`만은 테마 블록마다 값을 둔다). `--color-raised`는 지금 `ink.900`(사이드바 색)을 가리키므로 `rgb(var(--c-sidebar))`로 옮겨 어두운 판 값을 지킨다.
- 이름에 「다크」가 박힌 고정값(`--brand-*` · `--status-*` · `--illust-*`)은 PR-1에서 그대로 두고, PR-3에서 밝은 블록에 같은 이름으로 다시 정의한다(`--illust-color` 밝은 값 `#A3ADB7` 등 9.11 `Empty` 항목, `--status-disconnected` `#848D97`).
- `--surface-glass` · `--border-subtle` · `--border-default` · `--border-strong` · `--border-glow-teal` · `--edge-highlight` · `--shadow-card` · `--shadow-modal`: 두 블록에 각각 둔다(밝은 값은 7.3 · 5.6). `--grad-*` · `--glow-*` · `--brand-teal-bright`는 PR-4에서 삭제(T-15).
- 움직임 토큰(`--dur-*` · `--ease-*`)은 PR-4 M-05가 바꾼다. PR-1은 건드리지 않는다.

**`index.css` 원시 색 91곳** (PR-3에서 한 번에)

규칙은 하나다. **어두운 값이 토큰과 정확히 같으면 그 토큰으로 바꾼다**(어두운 판 차이 0). 같은 토큰이 없으면 지금 줄은 그대로 두고 `light.css`의 `:root[data-theme="light"]` 아래에서 덮어쓴 뒤, PR-7에서 토큰으로 합친다.

| 지금 값 | 토큰 | 대표 위치 |
|---|---|---|
| `#07090F` · `#0B0E17` · `#101420` · `#161B2B` · `#1D2438` | `canvas` · `sidebar` · `surface` · `surface-subtle` · `surface-raised` | `.fc` 변수(126-133), `.fc-popover`(150-151), `.skel`(288), `.meter` 트랙(307), `.auth-bg`(361) |
| `#F8FAFC` · `#E2E8F0` · `#CBD5E1` · `#A7B1C2` · `#8C97AA` | `fg-strong` · `fg` · `fg-secondary` · `fg-muted` · `fg-subtle` | `.fc` 글자(133-149) |
| `#343C50` · `#2A3142` | `line-strong` · `line-inspect` | `.fc` 일정 테두리(128, 163), 스크롤바(123) |
| `#01B2BA` | `brand`(빛 · 점) 또는 `accent-line`(선택 선 · 테두리) | `.fc` 활성 단추(131), 회의(156), 오피스 초점(378), 끌기 가장자리(398-399), `.ai-orb i` · `.ai-dot`(418-421) |
| `#E94F45` · `#F59E0B` · `#73B956` · `#A78BFA` | `danger-led` · `warn-led` · `run-led` · `personal-led` | 지금 시각선(132), 병목(160-168), 오피스 점(385), `.ai-working.is-*`(442-447) |
| `#CFF4F6` | `accent-strong` | `.fc .ev-meeting` 글자(156) |
| `rgba(255,255,255,a)` · `rgb(255 255 255 / a)` | `rgb(var(--c-overlay) / a)` | `.trow:hover` · `.thead-band`(86-88), `.btn-ghost`(76), `.fc` 경계(126-146, 344) |
| `rgba(1,178,186,a)` · `rgb(1 178 186 / a)` | `rgb(var(--c-brand) / a)` | 오늘 칸(127), 강조(132), `.tile-link:hover`(33), `.seg-pill`(101), 바뀐 행(284), `.brief-changed`(467-469), `.pick`(515), `copilot-hl`(524) |
| `rgba(245,158,11,a)` · `rgba(233,79,69,a)` · `rgba(167,139,250,a)` | `rgb(var(--c-warn-led) / a)` · `danger-led` · `personal-led` | 병목 빗금(159-162, 337-341), 간트 빗금(403-404), `.ai-bar`(442-444) |
| `rgb(0 0 0 / a)` | `rgb(var(--c-scrim) / a)` | `.fc-day-other`(173). 밝은 판은 `light.css`에서 `surface-subtle`로 덮어씀 |

같은 토큰이 없어 `light.css`에서 덮어쓰는 값(1.16.0 이전 zinc 계열이 남은 곳): `#1C1C21`(누름 203, 오피스 말풍선 381 · 383), `#1F1F23`(모바일 표 행 212), `#101218`(모바일 카드 228), `#18181B` · `#3F3F46`(끌기 말풍선 397, 오피스 380-384), `#E4E4E7`(`.block-now` 304, 오피스 글자 380), `#FAFAFA`(`.ai-shimmer` 423), `#5EEAD4`(`.ai-typing i` 462), `#F8C9C5` · `#FDE68A` · `#F8B4AF` · `#7F1D1D`(병목 · 오류 글자 160-162, 384), `#09090B`(`.fc` 활성 단추 글자 136), `#FFFFFF`(`.fc .ev-milestone:hover` 335). `@keyframes tick`(260)의 `#FFFFFF`는 덮어쓰지 않고 M-11이 고친다(PR-3).

- `index.css` 머리 주석(9행)의 옛 색 설명(`#A1A1AA` · `#E4E4E7`)은 PR-3에서 「값은 DESIGN.md」 한 줄로 바꾼다.
- 오피스(`office-*`, 376-399)와 달력(`.fc`, 126-173 · 335-347)은 각각 PR-6(10.12) · PR-3(9.13)이 전체 규칙을 다시 쓰므로, 위 표의 치환은 그 PR의 일부로 한다.

### 12.6 JS 색 상수 · 인라인 스타일

| 위치 | 지금 | 바꾼 뒤 | PR |
|---|---|---|---|
| `AiSignals.tsx:14-17` | `ENGINE_COLOR "#01B2BA"` · `PERSONAL_COLOR "#A78BFA"` · `WAIT_COLOR "#F59E0B"` · `FAIL_COLOR "#E94F45"` | `"rgb(var(--c-accent-icon))"` · `"rgb(var(--c-personal-icon))"` · `"rgb(var(--c-warn-icon))"` · `"rgb(var(--c-danger-icon))"`, 글자용 `ENGINE_INK` · `PERSONAL_INK`(`--c-accent` · `--c-personal`) 추가. 글자에 쓰는 `AiWorking.tsx:77`은 `_INK`(T-07) | PR-3 |
| `CostPanel.tsx:10-19, 77, 96` | 공급자 `#338ced` · `#e76624` · `#00a888`, `SURFACE #141417` · `GRID` · `AXIS` · `TICK`(JetBrains Mono), 범례 `#D4D4D8` | `var(--chart-1)` ~ `var(--chart-3)`, `var(--chart-grid)` · `var(--chart-axis)` · `var(--chart-tick)`, 눈금 글꼴 Pretendard + `tabular-nums`, 범례 글자 `rgb(var(--c-fg-secondary))` | PR-3 |
| `AdminMonitor.tsx:41-44, 354, 403, 544-549` | `TEAL` · `PERSONAL` · `GRID` · `TICK`, 툴팁 커서 `#343c50`, `STORE_COLORS` 4색(보라 포함), 원형 계기 `#F59E0B` · `#E94F45` · `#1D2438` | `--chart-team` · `--chart-personal` · `--chart-grid` · `--chart-tick` · `--chart-axis`, `STORE_COLORS` → `--chart-4cat` 네 변수(`--chart-4cat-1` ~ `-4`), 계기는 `--c-warn-icon` · `--c-danger-icon` · 트랙 `--c-surface-sunken` | PR-3 |
| `ProviderMark.tsx:10-13, 43` | 글자 표지 색 3종 + Antigravity `#71717A`, GPT 로고 채움 `#E4E4E7` | 글자 표지는 `var(--chart-1)` ~ `-3`(같은 공급자 같은 색), Antigravity `rgb(var(--c-fg-subtle))`, GPT 로고 채움 `rgb(var(--c-fg-strong))`(밝은 판에서 검정). Claude 로고의 `#D97757`은 공급자 원래 색이라 그대로(L03 허용 목록) | PR-3 |
| `EmptyArt.tsx:6-9` · `GuideArt.tsx:7-9` | `BASE` · `DIM` · `TEAL` · `CORAL` · `LINE` 고정 hex | `var(--illust-color)` · `var(--illust-dim)` · `var(--illust-accent)` · `var(--illust-alert)`(밝은 값 `#A3ADB7` · `#C9D1D8` · `#0C959C` · `#D03D35`, 9.11 `Empty` 항목) | PR-3 |
| `SpotlightCard.tsx:22, 60-65` | 빛 색 `rgba(1,178,186,0.14)`, 바탕 `bg-[#101420]` · `bg-[#121927]` · `bg-[#141928]`, 번짐 그림자 | 빛 색 기본값 `rgb(var(--c-spot) / var(--spot-a))`(밝은 판 7.1 (3)), 바탕 · 경계는 코드모드가 바꾸고 번짐 그림자는 `shadow-e2`(PR-4) | PR-2 · PR-4 |
| `BorderBeam.tsx:13-14` · 호출부(`MorningDesk.tsx:256` 등) | `colorFrom "#01B2BA"` · `colorTo "#22D3EE"` · `"#38BDF8"` | 청록 한 색 `rgb(var(--c-accent-600))` → `rgb(var(--c-accent-300))`(7.1 (4)). 호출부의 색 인자 삭제 | PR-4 |
| `MorningDesk.tsx` 33곳 | `bg-[#01B2BA]` 등 클래스 + `BorderBeam` 색 | 클래스는 코드모드, 히어로 · 집중 카드는 10.1 | PR-2 · PR-5 |
| `LiveOffice.tsx` 130 · `office/Character.tsx` 97 · `office/agents.ts` 20 | 장면 · 인물 · 옷 hex | 새 `components/office/palette.ts`의 `OFFICE_PALETTE`(밝은 · 어두운 두 벌, `useTheme()`로 고름). 인물 · 옷 색은 캐릭터 정체성이라 두 판이 같고, 바닥 · 벽 · 가구 · 조명만 다르다(10.12). L03 허용 목록은 `components/office/**`와 `palette.ts` | PR-6 |
| 흐름도 연결선 | `test_platform_1150.py:56`이 보는 `stroke: "#01B2BA", strokeWidth: 2.5` | `stroke: "var(--chart-team)", strokeWidth: 2`(9.14, T-21) | PR-6 |
| `EngineeringStudio.tsx:45-52` 무대 | `bg-[#0A0E18]` | `bg-surface-sunken`(12.4). 산출물 HTML 안의 색은 Engine 몫(11.9) | PR-5 |

- design-lint L03(TS · TSX 안의 hex · rgb) 허용 목록: `components/office/**`(`palette.ts` 포함), `ProviderMark.tsx`의 Claude 로고 색 한 줄(예외 주석), `lib/theme.ts`의 `theme-color` 두 값(브라우저 상단 막대 색은 CSS 변수를 읽지 못한다). `providerLogos.ts`는 모양 데이터뿐이라 해당 없음. 나머지는 PR-6 끝에서 0건이어야 한다(14.1).
- 인라인 `style={{ color: … }}`에 상태색을 넣을 때는 hex 대신 `rgb(var(--c-…))` 문자열을 쓴다. Recharts · SVG 속성도 같다(5.5에서 Chromium의 `var()` 해석 확인).

---

## 13. 시험 변경표

지금 시험 중 이 계획 때문에 단정을 바꿔야 하는 것은 26건이다. 바꾸는 이유는 모두 같다. **시험이 지키려던 성질은 그대로 두고, 값을 적는 방법(hex → 토큰 이름, 지운 클래스 → 새 클래스)만 바꾼다.** 각 변경은 그 PR의 같은 커밋에 넣고, 커밋 설명에 T번호를 적는다.

### 13.1 바꾸는 단정 (T-01 ~ T-26)

| T | 시험(파일:줄) | 지금 단정 | 바꾼 단정 | PR |
|---|---|---|---|---|
| T-01 | `test_platform_1140.py:18` | `'ok: "#01B2BA"'` 등 의미 색이 hex로 정의됨 | `ok` · `run` · `warn` · `danger` · `personal`이 `v(` 로 정의되고 hex가 없음. `fg:` · `"line-control"` · `hoverOnlyWhenSupported` 단정은 그대로 | PR-1 |
| T-02 | `test_platform_1140.py:26` | `'theme("colors.danger")' in css` | `"--color-danger: rgb(var(--c-danger))" in css` 그리고 `'theme("colors.' not in css`(design-tokens.css) | PR-1 |
| T-03 | `test_platform_1230.py:67` | `'ink: "#7CEAEF"'` | `'ink: v("accent")'` | PR-1 |
| T-04 | `test_v33_copilot_desk.py:280` | `border-brand/60` · `text-brand-ink` | `border-accent-line/60` · `text-accent` | PR-2 |
| T-05 | `test_v33_copilot_desk.py:302-306` | 집중 카드의 hex 클래스 문자열 | 코드모드 결과: `border-accent-line/25` · `bg-brand` · `text-[15.5px] font-bold text-fg-strong` · `bg-brand/10 text-accent` · `bg-danger-led` · `bg-warn-led`. 그라데이션 · 메시 · `w-[3px]` · 그림자 단정은 PR-5까지 그대로 | PR-2 |
| T-06 | `test_v35_collab_dialog_links.py:284` | `border-indigo-300/45` | `border-lead-line/45` | PR-2 |
| T-07 | `test_platform_1230.py:114` | `PERSONAL_COLOR : ENGINE_COLOR` | `PERSONAL_INK : ENGINE_INK` | PR-3 |
| T-08 | `test_platform_1150.py:15` | `--ease-enter` 값 | `"--ease-out: cubic-bezier(0.23, 1, 0.32, 1)" in css` 그리고 `"--ease-enter: var(--ease-out)" in css` | PR-4 |
| T-09 | `test_platform_1230.py:68` | Tailwind 시간 키(`press: "90ms"` 등) | `press: "160ms"` · `hover: "150ms"` · `tab: "200ms"` · `menu: "180ms"` · `panel: "260ms"` · `modal: "250ms"` · `sheet: "500ms"` · `toast: "400ms"` | PR-4 |
| T-10 | `test_platform_1230.py:71-72` | 토큰 시간(`--dur-press: 90ms` 등) | `--dur-press: 160ms` · `--dur-hover: 150ms` · `--dur-tab: 200ms` · `--dur-menu-in: 180ms` · `--dur-panel-in: 260ms` · `--dur-modal-in: 250ms` · `--dur-sheet: 500ms`(별칭 `--dur-expand` · `--dur-modal` · `--dur-drawer` · `--dur-done`이 있어도 됨) | PR-4 |
| T-11 | `test_platform_1230.py:75` | `.modal-in` 규칙 | `'.modal[data-state="open"]' in css` 그리고 `"transition-duration: var(--dur-modal-in)" in css` 그리고 `"modal-in" not in css`(클래스 이름) | PR-4 |
| T-12 | `test_platform_1230.py:76` | `SegTabs`의 `duration: 0.18` | `".seg-indicator" in css` 그리고 `"clip-path var(--dur-tab)" in css` | PR-4 |
| T-13 | `test_platform_1160.py:40` | ``layoutId={`seg-${uid}`}`` | `"seg-indicator" in seg` 그리고 `"layoutId" not in seg` | PR-4 |
| T-14 | `test_platform_1160.py:20, 42` | `motion` 의존성 · `LazyMotion` | `"motion" not in pkg["dependencies"]`, `src` 전체에 `layoutId` 0건 | PR-4 |
| T-15 | `test_platform_1160.py:28` | 토큰 목록에 `--grad-brand` · `--glow-teal-sm` | 두 이름을 목록에서 빼고 `"--glow-" not in tokens` 추가. 표면 · 반경 별칭 단정은 그대로 | PR-4 |
| T-16 | `test_platform_1230.py:99` | `motion-reduce:hover:translate-y-0` | `"hover:-translate-y" not in s` | PR-4 |
| T-17 | `test_platform_1230.py:122` | `.ai-working .ai-dot { animation: none; }` | `"ai-dot" not in css` 그리고 `".led {" in css` | PR-4 |
| T-18 | `test_platform_1230.py:123` | `.ai-working.is-wait .ai-bar::after` | `"ai-bar" not in css` 그리고 `'.light-sweep[data-state="wait"]::after' in css` | PR-4 |
| T-19 | `test_v33_copilot_desk.py:302-306` | T-05의 중간 단정 | 데스크 재작성 후: `data-desk` · 인사 · 라벨 · `SpotlightCard` · `<BorderBeam` · `<BackgroundJobTray` · `line-clamp-2 break-keep` · 두 열 비율 · 바통 문자열 · `{hero}{focus}{gps}{tray}`는 그대로, 그라데이션 대신 `light-studio`, `hero-mesh` · `w-[3px]` 없음, `StatusMark` 사용, `seg-cell`, 번짐 그림자 없음 | PR-5 |
| T-20 | `test_v35_collab_dialog_links.py:284` | T-06의 띠 단정 | `"bg-lead-tint" in board` 그리고 의견 클래스에 `border-l-2` 없음 | PR-5 |
| T-21 | `test_platform_1150.py:56` | `'stroke: "#01B2BA", strokeWidth: 2.5'` | `'stroke: "var(--chart-team)", strokeWidth: 2'` | PR-6 |
| T-22 | `test_v091.py:36` | manifest `#09090B` | `#F5F8FA` | PR-7 |
| T-23 | `test_v091.py:48` | 메타 `theme-color` `#09090B` | `#F5F8FA` | PR-7 |
| T-24 | `test_v091.py:52` | `black-translucent` | `default` | PR-7 |
| T-25 | `test_platform_1230.py:67` | T-03의 `ink: v("accent")` | 옛 이름이 없음: `brand-bright` · `seg:` · `st:` · `brand` 객체의 `ink` 키 | PR-7 |
| T-26 | `tests/test_light_pr1_tokens.py`(새 파일) | 두 블록의 `--c-*` 이름 집합이 같음 | 밝은 블록 하나만 있음(`[data-theme="dark"]` 없음) | PR-8 |

### 13.2 새 시험

각 PR은 루트 `tests/`에 아래 파일을 더한다. 모두 소스 문자열 · 파일 존재 · 작은 Node 실행만 본다(브라우저 없이 1초 안팎). 화면 캡처 · axe · impeccable 화면 검사는 14장의 리그가 맡고 pytest에 넣지 않는다.

| 파일 | PR | 단정 |
|---|---|---|
| `test_light_pr1_tokens.py` | PR-1 | ① `design-tokens.css`에 `:root, :root[data-theme="dark"]`와 `:root[data-theme="light"]` 두 블록, `--c-*` 이름 집합이 같음 ② `tailwind.config.js`의 모든 `v("x")`에 대해 `--c-x`가 두 블록에 있음 ③ `theme("colors.` 0건 ④ `index.html`: 테마 스크립트가 `meta[name="theme-color"]` 뒤 · 첫 `<link rel="stylesheet">` 앞, `DEFAULT = "dark"`, `<html … data-theme="dark">`, `class="dark"` 없음 ⑤ `lib/theme.ts`가 `rdax.theme` · `applyTheme` · `useTheme`를 가짐 ⑥ `node scripts/design-lint.mjs --json`이 JSON(규칙별 건수)을 냄(Node 없으면 건너뜀) ⑦ `package.json` scripts에 `lint:design` · `lint:impeccable` · `shots` · `shots:diff` · `shots:impeccable`, devDependencies의 `impeccable`이 `^` · `~` 없는 정확한 판 ⑧ 밝은 블록의 대비 쌍(5.1 ~ 5.3 표, WCAG 상대 휘도를 파이썬으로 계산): `fg` · `fg-secondary` · `fg-muted` · `fg-subtle`가 `surface` · `canvas` · `sidebar` 위 4.5:1 이상, `accent` · 상태 글자가 흰 바탕과 자기 `*-tint` 위 4.5:1 이상, `*-icon` · `line-control` · `accent-line` · `focus`가 `surface` · `canvas` 위 3:1 이상, `fg-on-accent`가 `accent-solid` 위 4.5:1 이상 |
| `test_light_pr2_codemod.py` | PR-2 | ① `node --test scripts/codemod/` 통과 ② `light-tokens.mjs --check` 종료 코드 0(이미 적용됨, 멱등) ③ 자동 규칙의 `from` 이름이 `src`에 0건(12.4 「PR-3 ~ PR-6」 표의 줄은 예외 목록으로) |
| `test_light_pr3_foundation.py` | PR-3 | ① `styles/light.css`가 있고 `main.tsx`에서 `index.css` 다음에 가져옴 ② `light.css`의 모든 규칙 선택자가 `:root[data-theme="light"]`로 시작 ③ `MySettingsPage.tsx`의 테마 선택이 `me?.role === "lead"` 조건 안 ④ `AiSignals.tsx` 상수에 `#` 없음 · `var(--c-` 있음 ⑤ `@keyframes tick`에 `#FFFFFF` 없음 ⑥ `.switch-thumb` 규칙 있음 ⑦ `public/brand/easytem-logo-horizontal-color.svg` 있음 |
| `test_light_pr4_motion.py` | PR-4 | ① `--dur-*` · `--ease-*` 값(8.1) ② `--glow-` · `--grad-brand` · `shadow-glow` · `AmbientBackdrop` · `brand-bright` · `#22D3EE` · `#38BDF8` 0건 ③ `.light-studio` · `.light-edge` · `.light-sweep` · `.glass-thin` · `.glass-thick` · `prefers-reduced-transparency` 있음 ④ `BeamSlotProvider` 있고 `<BorderBeam`이 그 안에서만 ⑤ `hooks/useOffscreenPause.ts` 있음 ⑥ TSX에 `z-[` 0건(예외 주석 제외) ⑦ `ui.tsx`의 `PageHeader`에 `eyebrow` 속성 없음, `tailwind.config.js`의 `t5` 자간 `0`, `.eyebrow` 규칙에 `tracking-` 없음, TSX에 `uppercase` · `tracking-wide` · `tracking-wider` · `tracking-widest` 0건 ⑧ 이모지 아이콘 0건(L12 허용 목록 제외) |
| `test_light_pr5_screens1.py` | PR-5 | ① `PageTabs` · `SubNav`가 `role="tablist"` · 화살표 · Home · End 처리 ② `SegmentedTrackBar`가 `data-status` · `data-current`를 쓰고 `fill-x` · `animationDelay` 없음 ③ 데스크 T-19 ④ 계획 보드 T-20과 「팀장」 칩 문자열 ⑤ 코파일럿 떠 있는 버튼에 그라데이션 · `hover:scale` 없음 ⑥ 모바일 하단 메뉴 아이콘에 `-translate-y` · `scale-105` 없음 |
| `test_light_pr6_screens2.py` | PR-6 | ① 달력 감싸개에 `data-impeccable-ignore="repeating-stripes-gradient"`, 빗금 규칙 앞에 사유 주석 ② `office/palette.ts`가 `OFFICE_PALETTE` 두 벌을 내보냄 ③ `.office-hit` 최소 24px ④ 관리자 콘솔이 `PageTabs` → `SubNav` 구조(세 겹 `SegTabs` 없음) ⑤ `CostPanel`이 `var(--chart-` 사용 ⑥ T-21 |
| `test_light_pr7_default.py` | PR-7 | ① `DEFAULT = "light"` ② 정적 메타 · manifest(T-22 ~ T-24) ③ 옛 Tailwind 이름 없음(T-25) ④ `.github/workflows`에 `design-lint.mjs --strict` · `lint:impeccable -- --strict` 단계 |

### 13.3 그대로 지키는 단정

아래는 이 계획이 끝날 때까지 **바꾸지 않는다**. 구현 중 이 단정이 깨지면 단정을 고치지 말고 코드를 고친다.

- `test_platform_1140.py:21-22`(옛 변수 이름 `--color-*` · `--rdax-*`가 남아 있음), `:29`(전역 초점 윤곽), `:31`(`border-line-control`), `:32-38`.
- `test_platform_1150.py:19, 25-33, 38-41, 46-50, 57`.
- `test_platform_1160.py:19, 26`(`t1:` 등 글자 단계 이름), `:31`(`.page-t`), `:33, 38-39`.
- `test_platform_1120.py:96-97`과 `test_platform_1230.py:135-136`(마지막 모션 감소 블록 안의 규칙. 새 규칙은 그 블록 안에 넣는다, 8.4).
- `test_platform_1230.py:89`(부정 단정), `:93-98`, `:194`(`<SegmentedTrackBar fluid pct={pct}` 있음, `to-[#38BDF8]` 없음), 대화 상자 닫힌 뒤 초점 복귀 시험.
- `test_v33_copilot_desk.py:278-279, 312`. `test_v3_phase3_morning_desk.py:220-243`. `test_v3_phase2_plan_gps.py:378-382`.
- `test_platform_1170_mobile.py:28`(`text-[16px]`, iOS 확대 방지) · `:31`. `test_platform_1240.py:176, 183, 231`. `test_v3_phase1_copilot_speed.py:458`(`.copilot-hl` · `html[data-copilot-dock]`).
- 글자 크기 금지 단정(`text-[9px]` ~ `text-[11px]` 금지, test_v33 · test_v3_phase3)은 6.2의 13px 하한과 같은 방향이라 그대로 둔다.

## 14. 검수 체계 (impeccable 기준)

검수는 세 겹이다. 첫째는 **기계 검사**로, 누가 돌려도 같은 결과가 나오는 검사다(design-lint, impeccable 파일 검사 · 화면 검사, axe, pytest, 캡처 비교). 둘째는 **스킬 검토**로, 판단이 필요한 검사다(impeccable `critique` · `audit` · `polish`, emil `review-animations` · `interrupt-ui`, taste 점검표). 셋째는 **사람 확인**이다(팀장 시험 사용, 팀원 2명 실사용).

사용자가 정한 대로 검수 기준은 impeccable이 맡는다. 규칙 이름 · 심각도 · 예외 방식은 impeccable 원문을 따른다. impeccable이 보지 않는 것(토큰 이름, 움직임 값, 층 번호, 테마 분기)은 이 저장소의 design-lint가 맡는다. 두 검사가 같은 문제를 볼 때는 impeccable 이름을 PR 설명에 함께 적는다(예: L06 = `dark-glow`).

### 14.1 검사 도구

| 도구 | 무엇을 보나 | 명령(저장소 루트에서) | PR-1 ~ PR-6 | PR-7부터 |
|---|---|---|---|---|
| design-lint (새 스크립트) | 소스의 색 · 그림자 · 움직임 · 층 · 테마 분기 규칙 L01 ~ L17 | `node dashboard/scripts/design-lint.mjs --json` | 보고만. 규칙마다 아래 표의 「0이 되는 PR」부터 그 규칙은 PR 설명에서 0이어야 함 | `--strict`, CI 필수 검사 |
| impeccable 파일 검사 | TS · TSX · CSS의 정규식 규칙 9개와 `design-system-*`, `index.html`은 정적 HTML 엔진 전체 규칙 | `npm --prefix dashboard run lint:impeccable -- --json` | 보고 | `-- --strict --github`, CI 필수 검사 |
| impeccable 화면 검사 | 그린 화면에서 판정하는 나머지 규칙 전부(대비 · 글자 크기 · 넘침 · 가림 · hover 밀림 · 번짐 · 깜빡이는 점 · 제목 위 라벨 등) | `npm --prefix dashboard run shots:impeccable -- --theme light` | PR-3부터 밝은 판 | 캡처 매트릭스 전체(14.2), CI 작업(결과 보관) |
| impeccable 요소 측정 | 요소 하나의 글자 대비, 누름 영역(24px · 44px), 초점 표시 | 화면 검사 리그의 `--measure "<선택자>"`(내부에서 `detect --cdp … --element`) | 유리 · 그라데이션 위 글자처럼 axe가 판단하지 못한 곳 | 같음 |
| axe-core | WCAG 2.2 AA | `node dashboard/scripts/shots/a11y.mjs --theme light` | PR-3부터 | 0건, CI 작업 |
| 캡처 비교 | 화면 픽셀 차이 | `npm --prefix dashboard run shots` · `shots:diff` | PR-1 차이 0, PR-2 0.5% 이하 | 기록용 |
| pytest | 소스 단정(13장), 토큰 대비 계산 | `python -m pytest -q` | 늘 | 늘 |

CI에서 **병합을 막는 필수 검사**는 pytest · build · design-lint `--strict` · impeccable 파일 검사 `--strict` 넷이다. 화면 검사 · axe · 캡처는 브라우저 렌더링이 러너마다 조금씩 달라 필수 검사로 걸지 않고, PR-7부터 CI 작업(`light-ui-check`)으로 돌려 결과 JSON과 캡처를 아티팩트로 남긴다. 그 건수가 14.3 관문을 넘는지는 PR 작성자가 PR 설명에 적고 검토자가 확인한다. GitHub 호스트 러너의 Chrome을 `CHROMIUM_PATH`로 쓴다.

#### design-lint 규칙 L01 ~ L17

`dashboard/scripts/design-lint.mjs`는 의존성 없이 Node 내장 모듈만 쓴다(11.1 단계 8).

- 대상: `dashboard/src/**/*.{ts,tsx,css}`와 `dashboard/index.html`. `dist` · `scripts` · `public` · `node_modules`는 보지 않는다. 주석 안 글자는 예외 주석 말고는 검사하지 않는다.
- 정의 파일 예외: `src/styles/design-tokens.css`는 값을 정의하는 곳이라 L02 · L05 · L06 · L07 · L10 · L15 · L17에서 뺀다.
- 한 곳이 여러 규칙에 걸리면 번호가 가장 작은 규칙 하나로만 센다.
- 예외 주석: `// design-lint-disable-next-line L06: 사유`, `/* design-lint-disable-line L07: 사유 */`. 사유가 없으면 예외로 인정하지 않는다. `--strict`에서는 아무것도 막지 않은 예외 주석도 발견으로 센다.
- 출력: `--json`이면 `{ "version": 1, "rules": { "L01": { "count": 3, "items": [{ "file", "line", "col", "match" }] } }, "total": 3 }`. 종료 코드는 보고 모드 0, `--strict`에서 발견이 있으면 1, 사용법 오류 2.

| 규칙 | 잡는 것 | 허용 · 예외 | 근거 | 0이 되는 PR |
|---|---|---|---|---|
| L01 원시 팔레트 클래스 | 색 유틸(`bg-` `text-` `border-` `ring-` `fill-` `stroke-` `from-` `via-` `to-` `divide-` `outline-` `decoration-` `shadow-` `placeholder-` `caret-` `accent-`) + Tailwind 기본 팔레트 이름 · 숫자(`zinc-400`, `amber-300` 등), `white` · `black` | 예외 주석(산출물 종이 미리보기 등) | 5.3, impeccable `design-system-color` | PR-6 |
| L02 임의 색 클래스 | `[#…]`, `[rgb(`, `[hsl(`, `theme(colors.` | 없음 | 5장 | PR-6 |
| L03 TS · TSX 색 글자 | 문자열 안의 hex · `rgb(` · `hsl(` | `components/office/**`(`palette.ts` 포함), `ProviderMark.tsx`의 Claude 로고 색 한 줄(예외 주석), `lib/theme.ts`의 `theme-color` 두 값 | 12.6 | PR-6 |
| L04 옛 이름을 색 유틸로 | `ink-N`, `brand-ink`, `brand-bright`, `st-*`, `seg-*`를 색 유틸 뒤에 쓴 것 | CSS 클래스 `.seg-cell` 등 이름이 같은 일반 클래스는 해당 없음 | T-25 | PR-6 |
| L05 CSS 원시 색 | `index.css` · `light.css`의 hex · `rgb(숫자)` · 색 이름 | `transparent`, `currentColor`, 마스크용 `#000`, 강제 색 모드 시스템 색(`CanvasText` 등) | 12.5 | PR-7 |
| L06 번짐 그림자 | `shadow-glow*`, `--glow-`, 0 오프셋에 흐림이 있는 유채색 그림자, 유채색 `drop-shadow` | `.light-*` 장치, 초점 고리(흐림 0) | impeccable `dark-glow` | PR-4 |
| L07 그라데이션 | `bg-gradient-*` · `bg-[linear-gradient` · `from-` 클래스, 인라인 `linear-gradient` · `radial-gradient` | 빛 장치(`.light-studio` · `.light-edge` · `.light-sweep`), `fx/BorderBeam.tsx`, `fx/SpotlightCard.tsx`, 달력 빗금(사유 주석) | impeccable `gradient-text` · `radial-halo` | PR-4(빗금 PR-6) |
| L08 유리 남용 | `.glass-*` 밖의 `backdrop-blur*` · `backdrop-filter` | 없음 | 7.3 | PR-4 |
| L09 hover 들림 · 확대 | `hover:` · `group-hover:` · `focus:` 뒤의 `-translate-y` · `translate-y` · `scale-` | `active:scale-[0.97]` 등 누름 | taste `motion.md`, impeccable `hover-layout-shift` | PR-4 |
| L10 원시 움직임 값 | `transition-all`, 숫자 `duration-*` · `delay-*`, `ease-in`(UI), `animate-[…]`, 인라인 ms 숫자 | 토큰 이름 클래스(`duration-press` 등) | emil STANDARDS, Vercel 지침 | PR-4 |
| L11 반복 애니메이션 | `animate-pulse` · `animate-ping` · `animate-bounce` · `pulsering` · `subtle`, `live-dot`, CSS `infinite` | `light-sweep` · `BorderBeam` 회전, `.skel`, 불러오는 중 `animate-spin` + `motion-reduce:animate-none` | impeccable `pulsing-dot` | PR-4 |
| L12 이모지 아이콘 | `\p{Extended_Pictographic}`와 ✓ ✔ ✕ ✖ ⚠ ☰ | `PlanReviewBoard`의 반응 ✅ · 👍 | 9.16 | PR-4 |
| L13 작은 글자 | 13px 미만 고정 크기(`text-[12px]`, `0.8rem` 등, rem은 15px 기준 0.8667 미만) | `text-meta`(12px, 시각 · 보조 숫자) | impeccable `tiny-text` · `undersized-ui-text` | PR-4 |
| L14 넓은 자간 · 대문자 | `tracking-wide*`, `tracking-[0.0…em]` 양수, `uppercase` | 없음 | impeccable `wide-tracking` · `all-caps-body` | PR-4 |
| L15 임의 층 번호 | `z-[…]`, `z-20` ~ `z-50`, CSS `z-index` 2 이상의 숫자 | `z-0` · `z-10`, 토큰 이름(`z-modal` 등) | 5.6 | PR-4 |
| L16 테마 분기 | `isLight` · `isDark`, 테마 값 비교(`theme === "light"`), `dark:` 클래스 | `lib/theme.ts`, `MySettingsPage.tsx`(시험 스위치), `components/office/**`(그림 팔레트), `light.css` | 11.0 | PR-1부터 늘 |
| L17 단계 밖 반경 · 그림자 | `rounded-sm`, `rounded-[…]`(`inherit` 제외), Tailwind 기본 그림자(`shadow-sm` 등), `shadow-[…]` | `rounded` · `-md` · `-lg` · `-xl` · `-2xl` · `-full`, `shadow-e1` ~ `e4` · `raised-pill` · `inset` · `glass-edge` · `none`, 옛 별칭 `surface` · `control` · `float` | 5.6 | PR-6 |

#### impeccable 파일 검사

래퍼 `dashboard/scripts/impeccable-scan.mjs`(11.1 단계 8)를 거쳐서만 부른다. 래퍼가 하는 일:

- 환경 `IMPECCABLE_PRO=off`(Pro 엔진 대신 공개 엔진 63개 규칙), `IMPECCABLE_OFFLINE=1`(네트워크 요청 없음), `IMPECCABLE_NO_UPDATE_CHECK=1`, `IMPECCABLE_NO_TELEMETRY=1`, `DO_NOT_TRACK=1`.
- 작업 폴더를 `dashboard/`로 한다. 그래야 `.impeccable/config.json`과 `DESIGN.md`를 찾는다(11.1 단계 2).
- 대상이 없으면 `src index.html`. 종료 코드: impeccable 2(발견)는 `--strict`일 때만 1, 1(검사 실패)은 늘 1, 0은 0.

판정 범위를 정확히 알고 써야 한다. impeccable은 TS · TSX · CSS 파일을 **정규식 엔진**으로 읽고, 이 엔진이 판정하는 규칙은 `side-tab` · `border-accent-on-rounded` · `gradient-text` · `ai-color-palette` · `gray-on-color` · `bounce-easing` · `overused-font` · `codex-grid-background` · `broken-image` 9개와, `DESIGN.md`를 찾았을 때의 `design-system-font` · `-color` · `-radius` · `-font-size`뿐이다(`crates/detect/src/regex_matchers.rs`의 `REGEX_MATCHERS`, `detect_text.rs`의 `regex_engine_rule_ids`). 번짐 · 원형 번짐 · 깜빡이는 점 · 제목 위 라벨 · 대비 · 글자 크기 규칙은 이 엔진에 없다. `index.html`은 완전한 문서라 정적 HTML 엔진이 요소 · 페이지 규칙까지 돌린다(시작 화면 `#boot`의 인라인 스타일이 여기서 검사된다).

- 예외는 줄 단위 주석만 쓴다: TS · TSX `// impeccable-disable-next-line <규칙>: 사유`, CSS `/* impeccable-disable-next-line <규칙>: 사유 */`(`:` 또는 `--` 뒤가 사유). 파일 전체를 끄는 `impeccable-disable`과 설정의 `ignoreRules`(규칙 전체 끄기)는 쓰지 않는다.
- 프로젝트 예외는 `npx impeccable ignores add-file "dist/**"` 하나뿐이다.
- PR-7부터 `--report-unused-ignores`를 붙여 아무것도 막지 않은 예외 주석을 0으로 유지한다(파일 검사에서만 동작한다).

#### impeccable 화면 검사

`dashboard/scripts/shots/impeccable-pages.mjs`가 캡처 리그(14.2)와 같은 서버 · 합성 응답 · 시계로 화면을 그린 뒤 impeccable을 그 화면에 붙인다.

1. dist를 내장 `http` 서버로 띄운다.
2. 빈 포트 하나를 받아(`net` 모듈로 0번 포트를 열었다 닫음) Chromium을 `--remote-debugging-port=<포트>`로 띄운다(`playwright-core`, `CHROMIUM_PATH`).
3. 화면마다: 새 페이지 → 합성 응답 · 실시간 이벤트 연결 → 주소 이동 → 그리기 끝 대기(대기 중인 API 요청 0, `document.fonts.ready`, 화면별 준비 선택자) → 래퍼로 `detect --cdp 127.0.0.1:<포트> --target "<화면 주소의 고유 조각>" --json` → 페이지 닫기. 한 번에 페이지 하나만 열어 둔다. `--target`이 페이지 하나만 골라야 하고, 가려진 페이지는 대비 픽셀 검사를 건너뛰기 때문이다.
4. 결과를 `dashboard/.shots/impeccable/<테마>/<크기>/<화면>.json`에, 규칙별 합계를 `summary.json`에 쓴다.

impeccable 원문(`docs/CLI-CONTRACT.md` 「Attached pages」)이 정한 성질:

- URL 검사와 같은 규칙 · 같은 출력이다. URL 검사만 하는 `hover-layout-shift`도 돈다. 화면 크기는 페이지의 창 크기 그대로라 `--viewport`를 쓸 수 없다. 크기는 리그가 정한다.
- `DESIGN.md`를 읽지 않는다. `design-system-*` 규칙은 파일 검사에서만 판정된다.
- 소스 주석을 읽지 않는다. 화면 검사에서 걸린 것을 예외로 둘 때는 요소에 `data-impeccable-ignore="<규칙>"` 속성을 붙인다(그 요소와 자식에 적용, `docs/CLI-CONTRACT.md` 「DOM-scoped ignore」). 이 계획에서 쓰는 곳은 둘뿐이다: 데스크 첫 패널 `radial-spotlight-glow`(걸릴 때만), 달력 감싸개 `repeating-stripes-gradient`. 새로 붙이려면 `DESIGN.md` Don'ts의 예외 목록과 PR 설명에 사유를 쓴다.
- 검사가 페이지를 스크롤했다가 되돌린다. 페이지의 스크롤 처리 코드가 돌므로 상단 바 유리(`useScrolled`)가 잠깐 바뀌어도 정상이다.

#### axe

- 리그의 `a11y.mjs`가 `axe-core`를 페이지에 넣고 `runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] }`로 검사한다. 결과는 `dashboard/.shots/a11y/<테마>/<크기>/<화면>.json`.
- axe는 유리 · 그라데이션 위 글자의 대비를 판단하지 못하고 「incomplete」로 남긴다. 이런 항목은 impeccable 요소 측정(`--measure`)으로 다시 재고, 그래도 판단이 안 되면 캡처를 확대해 사람이 본다. 수치는 PR 설명에 적는다.
- 지금 남아 있는 위반은 라이브 오피스 캐릭터 단추의 `target-size` 1건이다(1.14.0부터). PR-6에서 고친다.

#### pytest의 대비 계산

`tests/test_light_pr1_tokens.py` ⑧(13.2)이 `design-tokens.css`의 밝은 블록 값을 읽어 WCAG 상대 휘도로 대비를 계산한다. 토큰을 바꾸는 PR은 이 시험이 먼저 깨지므로 화면 검사 전에 걸러진다. 기준: 글자 4.5:1, 아이콘 · 선택 표시 · 입력 테두리 3:1(WCAG 1.4.3 · 1.4.11).

### 14.2 캡처 매트릭스

**재현 조건(리그 공통)**

- 시계 `2026-12-21T09:00:00+09:00`(월요일 아침, `page.clock.install`), `timezoneId: "Asia/Seoul"`, `locale: "ko-KR"`.
- 합성 자료 `scripts/shots/fixtures/*.json`. 사람 이름은 지어낸 이름(김도윤 · 이수민 · 박서준 · 최유나 · 정하린), 과제 이름 · 메일 주소 · 근거 문서도 합성이다. 실제 팀원 · 과제 · 연구 원문은 넣지 않는다.
- 실시간 이벤트: `page.routeWebSocket`으로 접속 직후 고정 묶음(엔진 실행 중 1건, 내 AI 승인 대기 1건, 완료 1건)을 보낸다.
- 글꼴: `document.fonts.ready` 뒤 Pretendard가 실제로 쓰였는지 `document.fonts.check("15px 'Pretendard Variable'")`로 확인한다.
- 비교용 캡처는 애니메이션 · 전환 시간을 0으로 만드는 스타일을 넣고, 입력 커서 · 스크롤바를 숨긴다. 모션 감소 확인은 이것과 별개인 변형(아래)으로 한다.
- 넘침 검사: 문서(`scrollWidth > innerWidth`)와 모바일 안쪽 스크롤 영역(모바일 껍데기의 `main`, `scrollWidth > clientWidth`) 둘 다.
- 배율: 비교용은 1, 사람이 보는 검토용은 2.

**화면 목록**

데스크톱 1440 × 900, 26장:

| 화면 | 주소 · 상태 |
|---|---|
| `desk` | `#home` 기본 보기 「내 업무 데스크」 |
| `team` | `#home`에서 「팀 전체 현황」 보기 |
| `ws-brief` · `ws-plan` · `ws-spec` · `ws-files` · `ws-flow` | `#p/<합성 과제>`의 다섯 탭(`brief` · `plan` · `spec` · `files` · `flow`). 계획 탭에는 팀장 의견 1개, 흐름도에는 실행 중 단계 1개 |
| `idea` | `#p/<발의 단계 합성 과제>` 아이디어방 |
| `research` · `urgent` | `#research` · `#urgent` |
| `cal-month` · `cal-week` · `cal-list` · `cal-annual` | `#calendar` 네 보기(`dayGridMonth` · `timeGridWeek` · `listWeek` · `annual`), 병목 빗금 1건 포함 |
| `drawer` | 달력 일정을 눌러 연 상세 서랍 |
| `improve-inbox` | `#improve` 「AI 품질 개선 대기함」(팀장 계정) |
| `admin-monitor` · `admin-cost` · `admin-access` | `#improve` 「시스템 관제 · 자료 · 비용 · 권한」 안의 시스템 관제 · API 비용 · 팀원 · 권한 설정 |
| `models` · `settings` · `office` | `#models` · `#settings` · `#office` |
| `login` · `boot` | 세션 없음 응답의 로그인 화면, 스크립트를 멈춰 둔 시작 화면(`#boot`) |
| `copilot` | 코파일럿을 열고 대화 2턴, 선택지 칩 표시 |
| `modal` | 「새 과제」 킥오프 모달 |

데스크톱에서 `#projects`는 홈으로 돌아가므로(`App.tsx:161`) 과제 목록은 `desk` · `team`이 맡는다.

모바일 390 × 844, 22장: `today`(`#home`, 오늘 탭), `projects`(`#projects`), `ws-brief` ~ `ws-flow` 5장, `idea`, `research`, `urgent`, `cal-list` · `cal-month` · `cal-annual`(모바일 탭 세 가지), `improve`, `models`, `settings`, `more`, `login`, `boot`, `copilot`(하단 시트), `command`(AI 지시 시트), `sheet`(일정 상세 하단 시트).

**곱하는 조건**

| 묶음 | 화면 | 장 수 |
|---|---|---|
| 기본 | 위 48장 × 어두운 · 밝은 | 96 |
| 다른 폭(밝은) | 1024 × 768: `desk` · `ws-brief` · `cal-month` · `copilot`, 320 × 640: `today` · `ws-brief` · `cal-list` · `copilot` | 8 |
| 200% 확대(밝은) | 1440 × 900 창을 200%로 연 것과 같은 720 × 450, 배율 2: `desk` · `ws-brief` · `cal-month` · `models` | 4 |
| 큰 글자(밝은) | `data-font="large"`(루트 17px): 같은 4화면 | 4 |
| 모션 감소(밝은) | `reducedMotion: "reduce"`: `desk` · `copilot`. 최종 상태가 기본 캡처와 같아야 한다 | 2 |
| 투명도 감소(밝은) | CDP `Emulation.setEmulatedMedia`의 `prefers-reduced-transparency: reduce`: `copilot` · 모바일 `sheet` · `modal`. 리그 시작 때 `matchMedia`가 실제로 참이 되는지 확인하고, 아니면 이 변형을 「미검증」으로 보고 | 3 |
| 강제 색(밝은) | `forcedColors: "active"`: `desk` · `ws-brief` · `modal`. 경계 · 초점 · LED가 보여야 한다 | 3 |
| 합계 | | 120 |

PR-1 ~ PR-3은 어두운 48장이 비교 기준이고, PR-3부터 밝은 판 전체를, PR-7은 120장 전체를 돌린다. 결과 폴더는 `dashboard/.shots/<이름표>/<테마>/<크기>/<화면>.png`와 `matrix.json`(화면 · 조건 · 넘침 · 콘솔 오류 수)이다. `.shots`는 커밋하지 않는다(11.1).

### 14.3 PR별 관문

관문을 넘지 못하면 병합하지 않는다. 「예외」는 `waivers.json`(캡처) · 예외 주석(design-lint · impeccable 파일 검사) · `data-impeccable-ignore`(화면 검사)에 사유와 함께 적은 것만 인정한다.

| PR | 기계 검사 | 스킬 검토 | 사람 |
|---|---|---|---|
| PR-1 | 어두운 48장 픽셀 차이 0. pytest · build 통과, 번들 크기 변화 ±1%. design-lint · impeccable 파일 검사 기준선 건수를 PR 설명에 | impeccable: `DESIGN.md` · `PRODUCT.md`가 파일 검사에서 인식되는지(`design-system-*` 규칙이 돈다) | 없음 |
| PR-2 | 어두운 캡처 장마다 0.5% 이하(넘는 장은 예외). L01 · L02 남은 건수 = 수동 목록에서 다음 PR로 넘긴 건수. 파일 검사 건수가 기준선보다 늘지 않음. T-04 ~ T-06 | 없음 | 없음 |
| PR-3 | 어두운 캡처 차이 0(규칙이 모두 밝은 범위 안). 밝은 판 전체: 넘침 0, axe 0(오피스 `target-size` 1건 제외), 화면 검사 `low-contrast` · `tiny-text` · `undersized-ui-text` 0. 팀원 계정에 시험 스위치 없음(시험) | taste `effects-usage` 밝은 팔레트 규칙 | 팀장 시험 사용 하루(14.5) |
| PR-4 | design-lint L06 ~ L12 · L14 · L15 = 0. 파일 검사 `side-tab` · `border-accent-on-rounded` · `ai-color-palette` · `gradient-text` · `codex-grid-background` · `gray-on-color` · `bounce-easing` 0. 화면 검사(두 테마, 1440 · 390) `dark-glow` · `radial-halo` · `pulsing-dot` · `kicker-above-heading` · `hero-eyebrow-chip` · `side-tab` · `gradient-text` · `wide-tracking` 0. 홈 · 과제 작업실 10초 성능 기록(CPU 4배 느리게)에서 50ms 넘는 긴 작업이 기준판보다 늘지 않음, `motion` 지연 청크 없음. T-08 ~ T-18 | emil: M건마다 `/emil:review-animations` 「Approve」(「Block」 0건), 끝에 `/emil:interrupt-ui`. taste `motion.md` | 어두운 판 캡처를 눈으로 확인(움직임 외 변화 없음) |
| PR-5 | 대상 화면 두 테마 1440 · 1024 · 390 · 320에서 넘침 0, axe 0, 화면 검사 PR-4 규칙 0 유지. 화면별 빛 예산(10.16) 안. T-19 · T-20 | impeccable `critique`(화면 묶음마다) P0 · P1 0, taste 점검표(14.4) 6줄 통과 | 없음 |
| PR-6 | PR-5와 같음. 끝에 design-lint L01 ~ L04 · L17 = 0, 오피스 `target-size` 0, 흐름도 노드 1,000개 합성 자료에서 끌기 · 확대가 기준판보다 느려지지 않음. T-21 | PR-5와 같음 + `/impeccable harden`(긴 한글 이름 · 빈 자료 · 오류 · 끊긴 연결) | 없음 |
| PR-7 | design-lint `--strict` 0(CI). 파일 검사 `--strict` 0(예외 주석만 남음)과 `--report-unused-ignores` 0. 화면 검사(120장) `low-contrast` · `tiny-text` · `undersized-ui-text` · `text-overflow` · `text-occlusion` · `hover-layout-shift` · `content-hidden-at-rest` 0, 슬롭 규칙은 두 예외 속성 말고 0. axe 0. T-22 ~ T-25 | `/impeccable audit` 다섯 항목 모두 3 이상, 테마 4(20점 만점에 16 이상). `/impeccable polish`. emil `/emil:review-animations` 전체 1회 「Approve」, `/emil:find-animation-opportunities`, `/emil:interrupt-ui`. taste 점검표 전 화면 | 팀원 2명 실사용(14.5) |
| PR-8 | T-26. 밝은 판 캡처가 PR-7과 차이 0(어두운 값만 지웠으므로) | 없음 | 없음 |

### 14.4 스킬 검토 절차

**impeccable(검수)**

| 명령 | 언제 | 무엇을 넣나 | 결과 처리 |
|---|---|---|---|
| `/impeccable critique` | PR-5 · PR-6, 화면 묶음마다 1회 | 그 묶음의 밝은 캡처(1440 · 390), `dashboard/DESIGN.md` · `PRODUCT.md`, 해당 10장 절 | 묶음: 홈 · 팀 / 과제 작업실 / 코파일럿 · 모바일 껍데기 / 달력 / 긴급 · 리서치 · 아이디어방 / 내 AI · 설정 / 관리 / 흐름도 · 오피스. 스킬 원문대로 평가 A(디자인 검토)와 평가 B(검사기)를 서로 결과를 보지 않는 두 하위 에이전트로 돌린다(`skill/reference/critique.md`, 하위 에이전트 도구가 없으면 순서대로 돌리고 보고서 머리에 「degraded」 표시). 지적은 P0 ~ P3(critique.md 「Issue Severity」) |
| `/impeccable audit` | PR-7 1회 | 밝은 판 전체(리그 화면에 `--cdp`로) | 접근성 · 성능 · 테마 · 반응형 · 구현 무결성 다섯 항목을 0 ~ 4로 채점(audit.md). 관문은 14.3 |
| `/impeccable polish` | PR-5 · PR-6 · PR-7 | 그 PR의 화면 | 「refinement, never concealed redesign」(polish.md). 이 계획에 없는 값을 제안하면 적용하지 않고 지적 표에 「계획 밖 제안」으로 남긴다 |
| `/impeccable typeset` · `layout` | PR-4(글자), PR-5 · PR-6(배치) | 해당 화면 | 파일 · 화면 검사를 `--scope type` · `--scope layout`으로 좁혀 함께 돌린다 |
| `/impeccable harden` | PR-6 | 긴 한글 이름, 빈 자료, 오류 응답, 끊긴 실시간 연결의 합성 자료 | 깨지는 화면을 지적 표에 |
| `/impeccable document` | PR-7 끝 | 임시 브랜치 | 코드에서 다시 만든 `DESIGN.md`를 `dashboard/DESIGN.md`와 비교한다. 다르면 코드와 문서 중 틀린 쪽을 고친다. 생성본은 커밋하지 않는다 |

- 비평에서 일부러 받아들이지 않는 지적은 `.impeccable/critique/ignore.md`에 사유와 함께 적는다(이 파일은 공유 파일이라 커밋한다). 비평 보고서 자체는 `reports.commit`을 켜지 않았으므로 로컬에만 남는다.
- `shape` · `bolder` · `overdrive` · `colorize` · `delight`는 쓰지 않는다(17.5). 화면이 시끄럽다는 지적이 나오면 `quieter`를 빛 예산 안에서만 쓴다.

**emil(움직임)**: 8.5 그대로. PR-4 착수 전 `/emil:improve-animations`로 MOTION_PLANS.md를 기준 커밋과 대조, M건마다 `/emil:review-animations`(결론 「Block」이면 병합하지 않음), PR-4 끝과 PR-7에 `/emil:interrupt-ui`, PR-7에 `/emil:find-animation-opportunities`. 성능 기록이 나빠지면 `/emil:animation-performance`로 원인을 찾는다.

**taste(방향)**: 화면마다 아래 여섯 줄을 캡처를 보고 채운다. 하나라도 「아니오」면 PR-5 · PR-6 관문을 넘지 못한다.

1. 첫 화면 배치가 10장에서 그 화면에 고른 스타일의 opening을 따른다.
2. 카드는 두 단계까지다(패널 → 안쪽 칸). 카드 안에 카드가 없다(`cards.md`).
3. 청록 포인트는 한 조각에 한 번이다(주 단추나 선택 표시 중 하나).
4. hover는 색 · 채움만 바뀐다. 떠오르거나 커지지 않는다(`motion.md`).
5. 포인터 효과는 한 화면에 한 종류이고 빛 예산(7.2 · 10.16) 안이다(`effects-usage.md`).
6. 휴대폰에서 그 스타일의 phone 규칙을 따른다.

taste의 `scripts/gate.mjs` · `consistency.mjs`는 히어로 · 예약 막대 · 구역 여백처럼 웹사이트를 보는 검사라 대시보드에 등록하지 않는다(gate는 등록이 없으면 아무것도 하지 않는다, 3.1).

**보조(선택)**: jakubkrehel `interface-review`로 PR-5 · PR-6 브랜치의 화면 회귀를 한 번 더 본다. PR-7에서 `viewport-audit`을 쓰면 캡처가 바탕 화면에 저장되므로 커밋하지 않는다. axe 위반을 고칠 때 ibelick `fixing-accessibility`를 참고한다.

**지적 표 양식**(PR 설명에 붙인다)

| 번호 | 출처 | 화면 · 파일:줄 | 문제 | 우선 | 처리 |
|---|---|---|---|---|---|
| F1 | impeccable critique A | `ws-plan` · `PlanReviewBoard.tsx:212` | 팀장 의견과 일반 의견이 색으로만 구분됨 | P1 | 「팀장」 칩 추가(이 PR) |
| F2 | emil review | `MobileBottomSheet.tsx:88` | 시트 닫힘에 `ease-in` | P2 | `--ease-drawer`(M-07) |

P0 · P1은 그 PR에서 고친다. P2 · P3은 고치거나 다음 PR 번호를 적는다. 위 두 줄은 양식 예시다.

### 14.5 사람 확인

**PR-3 뒤 · 팀장 시험 사용(하루)**: 「내 설정 › 화면 테마(시험)」로 밝은 판을 켜고 평소 업무를 한다. 읽기 어려운 곳 · 눈부신 곳 · 깨진 곳을 캡처와 함께 알려 받는다. PR-4 착수 전에 반영 여부를 정한다.

**PR-7 병합 전 · 팀원 2명 실사용(30분 + 1시간 사용 후 평가)**

- 사람 1: Windows PC, 화면 배율 125%, Edge 또는 Chrome. 사람 2: 휴대폰 홈 화면 앱(PWA).
- 시험 주소: PR-7 브랜치를 배포한 시험 환경, 또는 운영에서 `?theme=light`.

| 단계 | 할 일 | 보는 것 |
|---|---|---|
| 1 | 아침에 데스크를 열고 오늘 판단할 일을 찾는다 | 10초 안에 찾는지, 첫 패널 빛이 거슬리지 않는지 |
| 2 | 과제 작업실 「과제 계획」에서 의견을 단다 | 팀장 의견 구분, 탭 이동, 글자 크기 |
| 3 | 코파일럿에 지시하고 답을 기다린다 | 입력창 가장자리 빛, 실행 중 쓸기 선, 승인 대기 표시 |
| 4 | 달력에서 일정 하나를 끌어 옮긴다 | 끌기 반응, 빗금 병목 표시 |
| 5 | 휴대폰 오늘 탭에서 사진 메모를 남긴다 | 하단 메뉴 유리, 시트 끌기, 상태 표시줄 색 |
| 6 | 1시간 평소대로 쓴 뒤 평가한다 | 눈부심 · 피로 1(편함) ~ 5(불편), 읽기 어려운 곳 |

- 통과: 눈부심 · 피로 평균 2 이하, 「찾지 못함」 · 「읽지 못함」 0건. 못 넘으면 원인 화면을 고친 뒤 같은 사람에게 다시 묻는다.
- 기록: 개발 현황에 「실사용 확인」으로 모의 · 자동 검사와 따로 적는다(공동 기준서 「작업을 마칠 때」 3항). 실제 업무 화면을 캡처했다면 과제 이름 · 사람 이름을 가린 뒤에만 PR에 붙인다.

---

## 15. 위험과 대응

| 위험 | 가능성 | 영향 | 대응 | 확인 방법 |
|---|---|---|---|---|
| 밝은 판에서 글자 대비 부족(옅은 회색 · 청록 아이콘을 글자에 씀) | 중 | 높음 | 글자에는 `*-icon`이 아니라 글자 토큰만(6.6), 토큰 대비를 pytest로 계산 | 13.2 ⑧, 화면 검사 `low-contrast`, axe |
| 새로 고칠 때 어두운 화면이 잠깐 번쩍임(FOUC) | 중 | 중 | `<head>` 첫 스크립트가 CSS보다 먼저 `data-theme`을 정하고 정적 `color-scheme` · `theme-color`를 맞춤(11.1) | 느린 3G로 새로 고침 녹화 |
| 코드모드 오변환 | 중 | 중 | AST 문자열 조각만, `--dry` 보고서와 수동 목록, 멱등 확인, 어두운 캡처 0.5% | 12.3, PR-2 관문 |
| 다른 작업과 충돌(`dist` · `index.css` · `App.tsx` · ADR 번호) | 높음 | 중 | PR을 쌓지 않고 main에서 새로 시작, dist는 마지막에 다시 빌드, ADR 번호는 병합 때 다음 번호(11.9) | 병합 전 `git fetch` · 다시 빌드 |
| 저사양 PC에서 유리 · 포인터 빛 · 광선 · 오피스가 느림 | 중 | 중 | 유리는 떠 있는 층만, 광선 한 화면 하나, 화면 밖 정지, 포인터는 정밀 포인터만, 모션 · 투명도 감소 존중 | CPU 4배 느리게 성능 기록(PR-4), 실사용(14.5) |
| 팀원이 갑자기 바뀐 화면에 당황 | 중 | 중 | 팀장 시험 사용 → 실사용 2명 → 전환. 이력에 「밝은 화면 전환」, 급하면 `DEFAULT` 한 줄로 되돌림, `?theme=dark` | PR-7 되돌리기 절차 |
| 엔진 산출물(PPT · 회로도 · 시뮬레이터 HTML)이 어두운 톤이라 밝은 화면 안에서 튐 | 높음 | 낮음 | 산출물 미리보기는 「종이」 바탕 칸으로 감쌈(11.9). 산출물 자체 색은 이 계획 범위 밖(Engine) | `ws-spec` 캡처 |
| 라이브 오피스 그림 품질이 밝은 색에서 떨어짐 | 중 | 낮음 | 결정 4: 색만 바꾸는 낮 팔레트, 그림 구조 유지 | `office` 캡처, 팀장 확인 |
| 외부 스킬 · 검사 도구 공급망 | 낮음 | 높음 | 판 · 커밋 고정, 패키지 체크섬, 설치 스크립트 없음 확인, 훅은 읽은 뒤에만 켬, 텔레메트리 · 네트워크 · Pro 끔. 이 계획을 쓰는 동안 impeccable 실행 파일과 taste · emil 스크립트는 실행하지 않았다 → PR-1에서 처음 실행하며 확인. 문제가 있으면 결정 6의 B | 3.1, PR-1 설명 |
| 시험을 통과시키려고 단정을 느슨하게 고치는 유혹 | 중 | 높음 | 13.3 「그대로 지키는 단정」, 단정 변경은 T번호로만 | 검토자가 T번호 대조 |
| 홈 화면 앱 · 서비스 워커가 옛 화면을 붙잡음 | 중 | 낮음 | PR-7 안내에 「홈 화면 앱은 다시 설치」, manifest · 메타 색 변경(T-22 ~ T-24) | 휴대폰 실사용 |
| Windows 강제 색(고대비)에서 경계 · 초점 사라짐 | 낮음 | 중 | 그림자 면에 투명 테두리, 초점은 `outline`, LED `forced-color-adjust` | 강제 색 캡처 3장 |
| 125% 배율에서 1px 선(`#E0E5EA`, 흰 바탕 1.27:1)이 흐림 | 중 | 낮음 | 표 · 목록 구분선은 장식이라 대비 기준 밖. 실사용에서 「경계가 안 보임」이 나오면 그 자리만 `line-strong`(1.44:1) | 실사용 1번 사람 |
| impeccable 오탐 | 중 | 낮음 | 줄 단위 예외 주석 · 요소 속성에 사유, `--report-unused-ignores`로 묵은 예외 정리, 판 고정이라 규칙이 몰래 바뀌지 않음 | PR-7 관문 |
| 개인정보 · 연구 자료 노출(캡처 · 비평 보고서 · DESIGN.md 업로드) | 낮음 | 높음 | 합성 자료만, 비평 보고서 로컬, 텔레메트리 끔 · 오프라인이라 DESIGN.md가 올라가지 않음 | 리그 fixtures 검토 |
| 큰 글자(17px) · 200% 확대에서 넘침 | 중 | 중 | 고정 높이 · 고정 폭 대신 `min-height` · 줄바꿈, 숫자 · 단위만 `nowrap` | 확대 · 큰 글자 캡처 8장 |
| 테마별 마크업 분기가 퍼짐 | 중 | 중 | L16, 테마 차이는 CSS 변수와 `[data-theme]` 규칙으로만 | design-lint |
| 버전 번호 충돌 | 높음 | 낮음 | 병합 시점 main 기준으로 통합 담당이 정함(1.4) | 버전 원본 |

---

## 16. 팀장 결정 항목

권장안으로 계획을 썼다. 결정이 권장과 다르면 「바뀌는 곳」만 고치면 된다.

### 결정 1. 어두운 테마를 선택지로 남길까

| 선택지 | 내용 | 바뀌는 곳 |
|---|---|---|
| **A (권장)** | 남기지 않는다. PR-7 뒤 한 릴리스 동안 `?theme=dark`로만 열고(되돌리기용), PR-8에서 어두운 토큰을 지운다 | 계획 그대로 |
| B | 둘 다 유지한다. 「내 설정」에 모두를 위한 테마 선택 | PR-8 없음. 모든 화면 · 검수를 두 벌로 영구 유지(캡처 · axe · 화면 검사 두 배), impeccable `audit` 테마 4를 계속 지켜야 함 |

- 권장 이유: 사용자 요청이 「어두운 톤에서 밝은 톤으로 변신」이고, 두 벌을 유지하면 검수 비용이 두 배다. 되돌릴 길은 PR-8 전까지 남는다.
- 정하기 전 기본값: A로 진행. 기한: PR-7 전.

### 결정 2. 개인 AI 색을 보라에서 파랑으로

| 선택지 | 내용 | 수치 |
|---|---|---|
| **A (권장)** | 파랑 `#265BC5`(글자), 아이콘 `#447BE4`, 옅은 바탕 `#F1F6FE` | 흰 바탕 6.20:1, 옅은 바탕 위 5.72:1. 팀 청록 `#0C959C`와 색각 이상 ΔE 17.9, 정상 시각 19.0(5.3) |
| B | 보라 유지 | 지금 `#A78BFA`는 흰 바탕 2.72:1이라 글자로 못 쓴다. 쓰려면 `#7C3AED`(5.70:1) 같은 진한 보라가 필요한데, 보라는 impeccable `ai-color-palette`가 잡는 AI 슬롭 신호다 |

- 권장 이유: 사용자가 「보라색 그라데이션 같은 AI 슬롭」을 지우라고 했다. 개인 AI와 팀 엔진을 구분하는 역할은 파랑이 더 잘한다.
- 기본값: A. 기한: PR-3 전(밝은 토큰을 화면에 처음 쓰는 PR).

### 결정 3. 주 단추를 청록 700 단색으로

| 선택지 | 내용 | 수치 |
|---|---|---|
| **A (권장)** | `#097C82` 바탕 + 흰 글자, hover `#04666B` | 4.98:1, hover 6.74:1 |
| B | 브랜드 원색 `#01B2BA` 바탕 + 아주 짙은 글자 `#041416` | 7.23:1로 읽기는 되지만, 흰 바탕에서 밝은 청록 면이 네온처럼 떠 보인다. 브랜드 원색을 흰 바탕 글자로 쓰면 2.60:1 |

- 권장 이유: 흰 바탕에서 차분하고 전문적인 인상이고, 브랜드 원색은 LED · 차트 · 스튜디오 빛에 그대로 남는다(`accent-led`).
- 기본값: A. 기한: PR-3 전.

### 결정 4. 라이브 오피스

| 선택지 | 내용 | 비용 |
|---|---|---|
| **A (권장)** | 낮 사무실 팔레트로 색만 바꾼다. 그림 구조 · 캐릭터 · 움직임은 그대로(`OFFICE_PALETTE` 두 벌, 9.15) | PR-6 안 |
| B | 밝은 화면 안에 어두운 「밤 사무실」 틀을 그대로 둔다 | 가장 적지만, 밝은 화면에서 한 화면만 어두워 튄다 |
| C | 그림을 새로 그린다 | 그림 의뢰 · 검수 시간, 범위 밖 |

- 기본값: A. 기한: PR-6 전.

### 결정 5. 밝은 판 그림을 새로 받을까

| 선택지 | 내용 |
|---|---|
| **A (권장)** | 로그인 배경 · 앱 아이콘 · 시작 화면 · 안내 그림의 밝은 판을 받는다(목록 10.14, 이전처럼 Gemini로 만들어 전달). 오는 동안 그 자리는 빈 `canvas` |
| B | 그림을 쓰지 않는다. 단색 바탕 + 로고만 |

- 기본값: A로 목록을 먼저 드리고, PR-6까지 그림이 없으면 B 상태로 PR-7을 진행한다. 기한: PR-6 전.

### 결정 6. 검수 도구 impeccable을 어떻게 쓸까

| 선택지 | 내용 | 바뀌는 곳 |
|---|---|---|
| **A (권장)** | `dashboard` 개발 의존성으로 판 고정(`impeccable@4.13.16`), 래퍼로 네트워크 · 텔레메트리 · Pro 끔, PR-7부터 CI 필수 검사(파일 검사) | 계획 그대로 |
| B | 판 고정은 하되 CI에 넣지 않고 사람이 PR마다 돌린다 | PR-7 단계 4의 CI 줄 삭제, 관문 확인은 PR 설명으로만 |
| C | 쓰지 않는다. design-lint와 axe만 | 14장의 impeccable 줄 삭제. 슬롭 규칙 판정은 design-lint L06 · L07 · L11 · L14로 대신하지만 대비 · 넘침 · 가림 · hover 밀림 판정이 빠진다 |

- 권장 이유: 사용자가 검수를 impeccable로 정했다. 실행 파일은 같은 판으로 고정된 선택 의존성에서 오고 체크섬으로 확인되며 설치 스크립트가 없다. 운영 번들에는 들어가지 않는다.
- 기본값: A. 기한: PR-1 전.

---

## 17. 부록: 근거 원문 위치

### 17.1 핵심 스킬

| 스킬 | 저장소 · 커밋 · 라이선스 | 읽은 파일 | 이 계획에서 쓴 곳 |
|---|---|---|---|
| taste | [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) `bada7b7`(2026-12-17), MIT | `skills/taste-skill/SKILL.md`, `library/styles.json`(대시보드 스타일 opening · turn · phone), `references/cards.md` · `motion.md` · `effects-usage.md` · `gate.md` · `system.md`, `scripts/gate.mjs`(20 ~ 26행: 등록 없으면 바로 끝) | 4장 방향, 7.2 빛 예산, 10장 화면별 스타일, 14.4 점검표 |
| emil | [emilkowalski/skills](https://github.com/emilkowalski/skills) `82d613b`(2026-12-17), MIT | `skills/review-animations/SKILL.md` · `STANDARDS.md`, `skills/improve-animations/SKILL.md` · `PLAN-TEMPLATE.md` · `AUDIT.md`, `skills/interrupt-ui/SKILL.md`, `skills/animation-performance/SKILL.md`, `skills/find-animation-opportunities/SKILL.md`, `skills/remove-animations/SKILL.md`, `skills/mobile-native/SKILL.md`, `skills/emil-design-eng/SKILL.md` | 8장 곡선 · 시간 · 빈도, MOTION_PLANS.md(계획서 양식), 8.5 · 14.4 검토 |
| impeccable | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) `ba1ff6f` · v4.13.16(2026-12-19), Apache-2.0 | `crates/foundation/src/registry.rs`(63개 규칙 · 심각도), `crates/foundation/src/constants.rs`(`OVERUSED_FONTS`), `crates/foundation/src/rules/text.rs`(글자 하한 11px · 작은 글씨 10px), `crates/detect/src/regex_matchers.rs` · `detect_text.rs`(파일 검사 규칙 범위), `crates/core/src/checks/css_scan.rs`(번짐 판정: 흐림 4px 초과 · 유채색), `docs/CLI-CONTRACT.md`(종료 코드, `--cdp` 「Attached pages」, 「DOM-scoped ignore」, `--report-unused-ignores`, `--element`), `docs/RUNTIME-ENV.md`(Pro dispatch, 텔레메트리), README(훅 · 텔레메트리 · 공유 파일), `skill/reference/audit.md` · `critique.md` · `polish.md` · `document.md` · `harden.md` · `typeset.md` · `layout.md` | 2.3 슬롭 진단, 3.1 규칙, 6장 글자, 11.1 도구, 14장 전체 |

### 17.2 보조 지침

| 출처 | 커밋 | 가져온 규칙 |
|---|---|---|
| [vercel-labs/web-interface-guidelines](https://github.com/vercel-labs/web-interface-guidelines) | `434b7f9` | `transition-all` 금지, 숫자 `tabular-nums`, 초점 · 누름 영역, 줄임표 · 따옴표 표기(3.4) |
| [ibelick/skills](https://github.com/ibelick/skills) `baseline-ui` · `fixing-accessibility` · `fixing-motion-performance` | `9cbc21e` | 그라데이션 · 번짐 자제, 접근성 수정 순서, 움직임 성능(3.4) |
| [jakubkrehel/skills](https://github.com/jakubkrehel/skills) `better-ui` · `better-colors` · `interface-review` · `viewport-audit` | `2c72762` | 그림자 면의 투명 테두리, 색 단계 이름, 회귀 검토(5.6 · 14.4) |
| [anthropics/skills](https://github.com/anthropics/skills) `frontend-design` | `c82f95b` | 기본값 · 흔한 조합을 피하는 원칙(4장) |
| [raunofreiberg/interfaces](https://github.com/raunofreiberg/interfaces) | `81f523a` | hover · 선택 때 굵기 고정, 장식 빛에 `pointer-events: none`, 목록 빈틈 없음, 라벨 누르면 입력에 초점(2.3 · 9장) |
| dataviz 검증기(Claude Code 내장 스킬 `scripts/validate_palette.js`) | – | 차트 색 · 공급자 색 · 4범주 순서 검증(5.5) |

### 17.3 저장소 근거 (`6c88626`)

화면별 파일 · 줄은 각 장의 「지금」 줄에 적었다. 계획 전체에 걸린 것만 모으면:

| 사실 | 위치 |
|---|---|
| 테마 색 · 글자 단계 · 시간 토큰 | `dashboard/tailwind.config.js`, `dashboard/rdax-theme.json`, `dashboard/src/styles/design-tokens.css`(옛 변수 39개) |
| `theme()` 사용 7곳 | `dashboard/src/index.css` 14 · 33 · 43 · 71 · 100 · 172 · 272행 |
| 모션 감소 전역 규칙 · 초점 윤곽 | `index.css` 477 ~ 478행 · 327행 |
| `.eyebrow` 규칙 | `index.css` 57행 |
| `motion` 패키지의 유일한 사용처 | `components/SegTabs.tsx:36`, `layouts/AppShell.tsx:174`(+ `main.tsx` `LazyMotion`, `lib/motionFeatures.ts`) |
| JS 색 상수 | `components/AiSignals.tsx:14-17`, `components/AdminMonitor.tsx:403`(`STORE_COLORS`) |
| 제목 위 라벨 | `components/ui.tsx:66-72`(`PageHeader`의 `eyebrow`), `kicker` 14개 파일 36곳 |
| 팀장 조건 | `pages/AdminConsole.tsx:30-32`(`me?.role === "lead"`) |
| 모바일 달력 기본 보기 | `pages/ScheduleCalendarPage.tsx:104`(`listWeek`) |
| 데스크톱 `#projects` → 홈 | `App.tsx:161` |
| 앱 아이콘 바탕색 | `scripts/brand/build_brand_assets.mjs:28` |
| 시험이 고정한 값 | 13장 T-01 ~ T-26, 13.3 |

### 17.4 계산 결과

WCAG 2.x 상대 휘도 대비(흰 바탕 = `#FFFFFF`, 바탕 = `canvas #F5F8FA`).

| 앞 | 뒤 | 대비 | 기준 |
|---|---|---|---|
| `fg-strong #111922` | 흰 바탕 · 바탕 | 17.71 · 16.60 | 글자 4.5 |
| `fg #262E39` | 흰 바탕 | 13.70 | 글자 4.5 |
| `fg-secondary #3B434E` | 흰 바탕 | 10.01 | 글자 4.5 |
| `fg-muted #5C646F` | 흰 바탕 · 바탕 · 사이드바 `#F0F4F7` | 5.99 · 5.61 · 5.41 | 글자 4.5 |
| `fg-subtle #646D78` | 흰 바탕 · 바탕 · 사이드바 | 5.25 · 4.92 · 4.75 | 글자 4.5 |
| `accent #097C82` | 흰 바탕 · `accent-soft #E5F8F9` | 4.98 · 4.54 | 글자 4.5 |
| 흰 글자 | `accent-solid #097C82` · `accent-strong #04666B` | 4.98 · 6.74 | 글자 4.5 |
| `accent-icon #0C959C` | 흰 바탕 · 바탕 | 3.62 · 3.40 | 아이콘 3 (글자로 쓰지 않음) |
| 브랜드 원색 `#01B2BA` | 흰 바탕 | 2.60 | 글자 · 단추 바탕으로 쓰지 않음 |
| `#041416` | 브랜드 원색 바탕 | 7.23 | 결정 3 B |
| `run #417429` · `warn #7E4F02` · `danger #AF302A` | 흰 바탕 | 5.59 · 6.99 · 6.40 | 글자 4.5 |
| 같은 글자 | 자기 옅은 바탕(`#ECFAE7` · `#FFF5EA` · `#FFF2F0`) | 5.17 · 6.49 · 5.86 | 글자 4.5 |
| `run-icon #559338` · `warn-icon #BB7704` · `danger-icon #D03D35` | 흰 바탕 | 3.74 · 3.65 · 4.77 | 아이콘 3 |
| `personal #265BC5` | 흰 바탕 · `#F1F6FE` | 6.20 · 5.72 | 글자 4.5 |
| `personal-icon #447BE4` | 흰 바탕 | 4.04 | 아이콘 3 |
| `lead #211554` | 흰 바탕 · `#F3F1FA` | 16.15 · 14.44 | 글자 4.5 |
| `line-control #848D97` | 흰 바탕 · 바탕 | 3.37 · 3.16 | 입력 테두리 3 |
| `line #E0E5EA` · `line-strong #D2D8DF` | 흰 바탕 | 1.27 · 1.44 | 장식 구분선(기준 밖) |
| 보라 `#A78BFA` · 진한 보라 `#7C3AED` | 흰 바탕 | 2.72 · 5.70 | 결정 2 B |
| 차트 `#257DE0` · `#F47230` · `#00B894` | 흰 바탕 | 4.13 · 2.88 · 2.54 | 그래픽 3 → 주황 · 초록은 범례 · 직접 표기 · 표 필수(5.5) |
| `chart-tick #646D78` | 흰 바탕 | 5.25 | 글자 4.5 |

dataviz 검증기 결과(5.5): 공급자 3색 색각 이상 ΔE 12.6, 정상 시각 23.0 통과. 4범주 순서 `#0C959C, #F47230, #257DE0, #F2A600` 인접 쌍 통과. 개인 파랑 대 팀 청록 색각 이상 ΔE 17.9, 정상 시각 19.0 통과. 탈락 후보: `#3586E6`(정상 시각 13.4 < 15), `#C04688`(색각 이상 3.5).

### 17.5 검토했지만 쓰지 않은 것

| 대상 | 쓰지 않은 이유 |
|---|---|
| impeccable `shape` · `bolder` · `overdrive` · `colorize` · `delight` | 새 시각 방향을 만들거나 강도를 올리는 명령이다. 이 계획은 방향을 taste로 정했고 빛 예산을 줄이는 쪽이다 |
| impeccable `detect --fix` 자동 실행 | 번짐 · 그라데이션을 기계적으로 지우면 빛 장치까지 지울 수 있다. 결과를 보고 사람이 고친다(11.4) |
| impeccable URL 검사(주소만 주는 방식) | 문서가 준비되는 순간(DOMContentLoaded)에 검사해 React 화면이 다 그려지기 전일 수 있다. 리그가 다 그린 화면에 `--cdp`로 붙인다(14.1) |
| taste `scripts/gate.mjs` · `consistency.mjs` | 웹사이트용 검사(히어로 · 예약 막대 · 구역 여백). 대시보드에는 맞지 않는다 |
| GSAP | 1.15.0에서 이미 「CSS 전환으로 충분」으로 정했고, 이 계획은 `motion` 패키지까지 지운다 |
| ibelick/ui-skills | 범위가 위 ibelick/skills와 겹쳐 따로 인용하지 않았다 |
| 보라 · 시안 포인트 색 유지 | 결정 2, `ai-color-palette` |
