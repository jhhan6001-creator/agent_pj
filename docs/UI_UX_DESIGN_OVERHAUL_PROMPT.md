# RD-AX Command Center 전면 UI/UX 디자인 개편 마스터 프롬프트 (Platform 2.0 Design System)

> **사용 방법**: [에이전트 핸드오프 및 GitHub 에셋·스킬 다운로드 가이드](./AGENT_UI_HANDOFF_GUIDE.md)를 먼저 확인한 뒤, 이 문서를 프론트엔드 코딩 에이전트(Claude Code 등)에게 전달하세요.
> **적용 범위**: `dashboard/` 프론트엔드 전용 (백엔드 API·DB·Engine 코어는 이미 `AX Engine 2.6.0`까지 완성되어 있으므로 수정하지 말 것).
> **추출·선별한 GitHub 레퍼런스 및 디자인 스킬**:
> - [`jakubkrehel/skills`](https://github.com/jakubkrehel/skills) — 정량 UI/모션/타이포/컬러/접근성 규격 (`better-interface`, `better-ui`, `better-motion`, `better-typography`, `better-colors`, `better-layout`, `better-accessibility`, `interface-review`)
> - [`DavidHDev/react-bits`](https://github.com/DavidHDev/react-bits) *(GitHub `web-design` 최상위, ~54k★, MIT)* — 인터랙티브 모션·스포트라이트 카드·오로라 백드롭 레시피
> - [`magicuidesign/magicui`](https://github.com/magicuidesign/magicui) *(GitHub `web-design` 대표, ~22k★, MIT)* — `BorderBeam`, `DotPattern`, `NumberTicker`, `BentoGrid`, `AnimatedBeam` 패턴
> - [`motiondivision/motion`](https://github.com/motiondivision/motion) *(React 19 호환 `motion/react`)* — 공유 레이아웃 전환(`layoutId`) 및 물리 기반 스프링 모션
> - [`tremorlabs/tremor`](https://github.com/tremorlabs/tremor) *(GitHub `dashboard-design` 표준)* — 고가독성 KPI 델타 카드, 트래커 바, 그라데이션 Area/Donut 차트 패턴

---

## 0. 미션 및 사전 설치 · 도입 에셋 전략

너는 **이지템(EASYTEM) 선행연구팀 RD-AX 웹 대시보드(`dashboard/`)의 수석 디자인 엔지니어(Principal Design Engineer)**다.
현재 대시보드는 기능은 강력하지만 시각적으로 **딱딱한 직각 네모 그리드("AI 슬롭" 느낌)**와 **희미한 타이포그래피 계층(볼드 상위 메뉴·제목과 일반 본문 구분 불명확)** 때문에 전문 R&D 플랫폼처럼 보이지 않는다.

작업을 시작하기 전, 환경이 허용되면 아래 스킬과 경량 모션 엔진을 설치하라(네트워크가 막힌 환경이면 이 문서의 정량 CSS/TSX 레시피를 직접 구현한다):
```bash
npx skills add jakubkrehel/skills
cd dashboard && npm install motion
```

### 추천 도입 에셋 카탈로그 (오픈소스 컴포넌트 + 맞춤형 브랜드 에셋)

`github.com/topics/web-design`과 `website-design`에서 우리 대시보드 조건(**가독성 · 직관성 · 탈-네모네모 · 절제된 네온/그라데이션 · 전문 R&D 감성**)에 가장 완벽하게 부합하는 에셋만 엄선했다. `dashboard/src/components/fx/` 폴더에 MIT/자체 구현으로 경량 도입하라.

| 구분 | 에셋 / 패턴명 | 출처 / 방식 | 적용 위치 | 기대 효과 & 남용 금지 규칙 |
|---|---|---|---|---|
| **오픈소스 모션** | `motion/react` (`layoutId`, `AnimatePresence`) | `motiondivision/motion` | 사이드바 활성 메뉴, 페이지 탭 바, 우측 인스펙터 드로어, 모달 | 탭 전환 시 배경 Pill과 네온 바가 물리적으로 미끄러지며 직관적 위치 감각 제공 |
| **인터랙션 카드** | `SpotlightCard` (마우스 추적 미세 광채) | `DavidHDev/react-bits` 패턴 (순수 CSS 변수 `--mx/--my`) | 현황 홈 6대 KPI 타일, 관리자 관제 핵심 카드, 내 AI 연결 카드 | 마우스를 올릴 때만 10~12% Teal 빛이 따라와 입체감 부여 (정지 시엔 차분함 유지) |
| **활성 에너지 보더** | `BorderBeam` (흐르는 1px Teal 빛줄기) | `magicuidesign/magicui` 패턴 (순수 CSS `@property`/conic-gradient) | **현재 AI가 실행 중인 과제 카드 · 활성 AI 연결 완료 카드에만** 제한 사용 | "지금 AI가 살아 움직이고 있다"를 즉시 직관 전달 (일반 정적 카드에는 절대 금지) |
| **배경 텍스처** | `BlueprintDotGrid` (방사형 마스크 미세 도트 패턴) | `magicuidesign/magicui` `DotPattern` 패턴 (SVG 3.5% opacity) | 앱 최상단 히어로 헤더, AI 분석 흐름도(React Flow) 배경, 회로도 뷰어 배경 | 단조로운 단색 배경을 정밀 HW/R&D 계측 캔버스 분위기로 격상 |
| **데이터 시각화** | `Tremor` 스타일 Gradient Area / Donut / Tracker | 기존 `recharts` 3.11 + 커스텀 SVG `<linearGradient>` | 공용 API 일별 비용 추이, 개인 구독 분담률 도넛, 24h 에이전트 트래커 | 평면 막대 대신 상단 선명→하단 투명 그라데이션 채우기 + 호버 글래스 툴팁 |
| **맞춤형 에셋 1 (제작 완료)** | **8대 전문 에이전트 + 5대 트랙 시그니처 SVG 배지** | `dashboard/public/brand/agents/*.svg` · `tracks/*.svg` + `src/components/fx/AgentSignatureBadge.tsx` | 과제 흐름도, 라이브 오피스, 관리자 텔레메트리, 산출물 헤더 | Researcher(문헌) · HW(오실로 파형) · FW(칩) · ME(열/구조) 등 직군별 고유 컬러 틴트+심볼로 0.5초 식별 |
| **맞춤형 에셋 2 (제작 완료)** | **히어로 오로라 메쉬 + 블루프린트 도트 + 노이즈 텍스처** | `/brand/hero-mesh-dark.webp`, `/brand/blueprint-dot-grid.svg`, `/brand/noise-texture.svg` + `src/components/fx/AmbientBackdrop.tsx` | 각 페이지 최상단 `PageHeader`, 사이드바 헤더, 흐름도/회로도 배경 | EASYTEM Teal(`#01B2BA`) + Deep Navy(`#211554`)의 품격 있는 깊이감 (6.5KB 초경량 WebP) |
| **맞춤형 에셋 3 (제작 완료)** | **로그인 · 가입 승인 대기 전용 하이테크 배경 아트워크** | `/brand/auth-bg-v2.webp` (`.png` 폴백) | 허가제 로그인 및 승인 대기 화면 (`.auth-bg`) | 좌측 55% 옵시디언 여백(폼 가독성 100%), 우측 45% 스모크 글래스 + Teal RF 파형 |
| **맞춤형 에셋 4 (제작 완료)** | **R&D 하드웨어 프로토타입 3D 컨셉 비주얼** | `/brand/studio-hardware-hero.webp` (`.png` 폴백) | 온보딩 카드, 아이디어방/스튜디오 빈 화면 배너 | 티타늄·스모크글래스 핸드헬드 RF/광학 프로토타입과 내부 발광 PCB 트레이스 |
| **맞춤형 에셋 5 (제작 완료)** | **재사용 FX 컴포넌트 팩 (Zero-Deps TSX)** | `dashboard/src/components/fx/` (`SpotlightCard`, `BorderBeam`, `AmbientBackdrop`, `AgentSignatureBadge`, `TrackSignatureIcon`) | 현황 홈 KPI, 실행 중 과제 카드, 관리자 통합 관제 센터 | `dashboard/public/brand/ASSET_CATALOG.md` 참고해 바로 import 후 적용 |

### 절대 원칙 (Non-Negotiables)
1. **가독성과 직관성 최우선**: 화려함 때문에 숫자와 한글 본문이 흐려지면 실패다. 모든 장식(그라데이션·글로우·모션)은 **시선을 핵심 정보와 다음 행동(CTA)으로 안내하는 역할**만 한다.
2. **"네모네모 직각 그리드" 완전 탈피**: 기존 `index.css`의 *"둥근 카드 금지 · gap 금지 · 글로우/그라데이션 금지"* 구 규칙을 공식 폐기한다.
3. **고정밀 R&D 인스트루먼트 미학 (Precision Dark + Luminous Teal)**:
   - 싸구려 사이버펑크식 원색 남발이 아니라, **깊은 옵시디언/네이비 다크 캔버스 + 미세한 탑 엣지 하이라이트 + 절제된 브랜드 Teal(`#01B2BA`) 네온 글로우 & 그라데이션**으로 정밀 계측기·하이엔드 SaaS 같은 깊이감을 구현한다.
4. **백엔드 계약 및 기능 100% 보존**: 기존 API 호출, 권한(RBAC), 모바일 PWA(`MobileAppShell`), WebSocket 실시간 갱신, FullCalendar, React Flow, Recharts 동작을 깨뜨리지 않는다.

---

## 1. 현재 대시보드 문제점 정밀 진단 (Before → After)

현재 코드(`dashboard/src/`)를 전수 분석한 결과, 다음 6가지가 사용자 체감 품질을 가장 크게 떨어뜨리고 있다.

| # | 현재 문제 (실제 코드 근거) | 체감 증상 | 개편 목표 (After) |
|---|---|---|---|
| **1** | **압축된 타이포 스케일** (`tailwind.config.js`: `xs 14px · sm 15px · base 16px · lg 17px`, 단계 간격이 겨우 1px) | 볼드 문구·상위 메뉴·소제목·본문이 거의 똑같아 보여 한눈에 위계가 안 잡힘 | **명확한 6단계 한글 타이포 계층** (크기 + 굵기 + 명도 + 자간 + 여백 5중 대비) |
| **2** | **직각 무여백 박스 도배** (`index.css`: `.card { rounded-none }`, gap 없는 1px `#1F1F23` 분할) | 딱딱한 네모네모 표·와이어프레임·AI 슬롭 느낌, 시선이 쉴 공간 없음 | **동심원 라운드(`16px/12px/8px`) + 레이어드 서피스 + 16~20px 호흡 여백** |
| **3** | **평면 단색 다크 배경** (`#09090B` + `#141417` 단조로운 무채색, 글로우·그라데이션 전면 금지) | 생동감·입체감·브랜드 아이덴티티 부재, 중요한 상태가 묻힘 | **앰비언트 딥 네이비/틸 라디얼 글로우 + 1px 스페큘러 상단 경계 + 절제된 네온 포인트** |
| **4** | **사이드바 메뉴 계층 붕괴** (`AppShell.tsx`: 대메뉴 `text-base` 일반 굵기, 그룹 헤더 `14px` vs 과제 목록 `15px`) | 어디가 상위 메뉴이고 어디가 하위 과제인지 즉각 구분 불가 | **대메뉴 Bold + 아이콘 뱃지 + 글로우 활성 필(Pill), 그룹 라벨은 상단 구분선 + Uppercase/Tracking + 카운트 칩** |
| **5** | **기계적·단조로운 모션** (`motion.tsx`: 단순 opacity/6px rise만 허용, 공유 레이아웃 전환·촉각 피드백 부족) | 클릭·탭 전환·데이터 갱신 시 반응이 둔하고 평면적 | **`better-motion` 정량 커브(Spring-like `cubic-bezier`), 탭 인디케이터 슬라이드, 카드 스포트라이트, 숫자 롤링** |
| **6** | **신규 Engine 2.4~2.6 기능 미시각화** (`AdminConsole`, `StatusHome`, `ArtifactStudio`) | 백엔드에 구현된 회로도·웹 시뮬레이터·오늘 할 일 비서·공용 API 비용·로컬 DB 관제가 화면에 안 보임 | **전용 시각화 카드·게이지·임베드 뷰어로 직관적 통합** |

---

## 2. 디자인 시스템 v2.0 정량 규격 (`jakubkrehel/skills` 정밀 반영)

### 2.1 컬러 & 라이팅 시스템 (`better-colors`)
기존 `dashboard/src/styles/design-tokens.css`와 `tailwind.config.js`를 아래 **4단 깊이(Elevation) + 정밀 네온 악센트** 토큰으로 개편하라.

```css
:root {
  /* 1) 깊이감 있는 4단 다크 서피스 (완전 무채색 대신 극미량의 Cool Slate/Navy 기조로 고급감 확보) */
  --bg-canvas: #07090F;               /* 최하단 앱 배경 */
  --bg-sidebar: #0B0E17;              /* 사이드바 배경 */
  --surface-1: #101420;               /* 기본 카드 / 패널 */
  --surface-2: #161B2B;               /* 호버 / 상승 카드 / 활성 입력창 */
  --surface-3: #1D2438;               /* 팝오버 / 드롭다운 / 모달 */
  --surface-glass: rgba(16, 20, 32, 0.72); /* Glassmorphism 헤더/드로어 (backdrop-filter: blur(16px)) */

  /* 2) 경계선 & 스페큘러 하이라이트 (네모 경계선 대신 빛을 머금은 미세 테두리) */
  --border-subtle: rgba(255, 255, 255, 0.07);
  --border-default: rgba(255, 255, 255, 0.11);
  --border-strong: rgba(255, 255, 255, 0.18);
  --border-glow-teal: rgba(1, 178, 186, 0.45);
  --edge-highlight: inset 0 1px 0 rgba(255, 255, 255, 0.07);

  /* 3) 4단계 텍스트 명도 계층 (WCAG AA/AAA 보장 — 본문 대비 ≥ 10:1, 보조 ≥ 5.5:1) */
  --text-strong: #F8FAFC;             /* Tier 1~2: 페이지 제목, 볼드 대메뉴, KPI 핵심 숫자 */
  --text-primary: #E2E8F0;            /* Tier 3: 카드 제목, 표 핵심 열, 본문 */
  --text-secondary: #94A3B8;          /* Tier 4: 설명, 부제, 표 보조 열 */
  --text-muted: #64748B;              /* Tier 5: 타임스탬프, 캡션, 그룹 라벨 */

  /* 4) EASYTEM 브랜드 & 시맨틱 네온 팔레트 */
  --brand-teal: #01B2BA;              /* 주 액센트 */
  --brand-teal-bright: #22D3EE;       /* 그라데이션 하이엔드 포인트 */
  --brand-indigo: #4F46E5;            /* 보조 딥 인디고(그라데이션 조화용) */
  --brand-navy: #211554;              /* EASYTEM 딥 네이비 앰비언트 */
  --status-ok: #34D399;               /* 정상 / 완료 / 연결됨 */
  --status-run: #73B956;              /* AI 실행 중 / 활성 */
  --status-warn: #FBBF24;             /* 주의 / 보완 필요 / 병목 */
  --status-danger: #F87171;           /* 긴급 / 승인 대기 / 오류 */

  /* 5) 절제된 그라데이션 & 네온 글로우 레시피 */
  --grad-brand: linear-gradient(135deg, #01B2BA 0%, #22D3EE 100%);
  --grad-surface-hero: radial-gradient(80% 120% at 12% 0%, rgba(1, 178, 186, 0.14) 0%, rgba(33, 21, 84, 0.16) 45%, rgba(16, 20, 32, 0) 100%);
  --grad-card-active: linear-gradient(135deg, rgba(1, 178, 186, 0.14) 0%, rgba(16, 20, 32, 0.92) 60%);
  --glow-teal-sm: 0 0 12px rgba(1, 178, 186, 0.28), 0 0 2px rgba(34, 211, 238, 0.45);
  --glow-teal-md: 0 4px 20px rgba(1, 178, 186, 0.22), 0 0 0 1px rgba(1, 178, 186, 0.35);
  --glow-danger-sm: 0 0 12px rgba(233, 79, 69, 0.30);
  --shadow-card: 0 1px 2px rgba(0, 0, 0, 0.35), 0 8px 24px -8px rgba(0, 0, 0, 0.45);
  --shadow-modal: 0 24px 64px -12px rgba(0, 0, 0, 0.72), 0 0 0 1px rgba(255, 255, 255, 0.10);
}
```

**네온 & 그라데이션 사용 가드레일 (고급스러움 vs 촌스러움의 경계)**:
- **사용할 곳**:
  1. 앱 최상단 헤더/Hero 영역의 은은한 **라디얼 앰비언트 워시**(`opacity 10~15%`)
  2. 활성화된 좌측 대메뉴 Pill, Primary CTA 버튼(`--grad-brand` + hover 시 `--glow-teal-sm`), 활성 탭 언더라인 바
  3. 실시간 가동 중인 AI 상태 점(`live-dot`), 파이프라인 실행 중 엣지/노드, KPI 중요 경고 숫자(승인 대기·긴급 병목)의 **미세 광채(Halo)**
  4. 차트 영역 채우기(Area Chart / Bar Chart의 상단 불투명 → 하단 투명 세로 그라데이션)
- **절대 금지할 곳**:
  - 모든 카드 전체에 무지개빛 네온 테두리를 두르지 말 것 (초점이 분산되어 오히려 피곤하고 AI 슬롭처럼 보임). 기본 카드는 `var(--border-subtle)` + `var(--edge-highlight)`만 사용하고, **호버/선택/실행 중 상태에서만** Teal 글로우가 켜지도록 설계한다.
  - 본문 텍스트에는 절대 그라데이션/네온 블러를 넣지 말 것 (가독성 파괴).

---

### 2.2 한글 최적화 6단계 타이포그래피 계층 (`better-typography`)

**핵심 해결 과제**: *"각 메뉴의 높은 레벨인 bold 문구와 아닌 것과의 차이가 미비해 구분이 되지 않는 문제"*를 완전히 해결한다.
단순히 `font-bold`만 넣는 게 아니라 **크기(Size) + 굵기(Weight) + 명도(Color) + 자간(Tracking) + 상하 여백(Spacing)** 5가지를 동시에 차별화한다.

| 계층 (Level) | 용도 | 크기 (기본 15px 기준) | 굵기 (Weight) | 색상 | 자간 / 행간 | 구분 장치 |
|---|---|---|---|---|---|---|
| **L1 · Page Display** | 페이지 최상단 대제목 (`현황 홈`, `과제명`) | `28px` (`1.867rem`) | `700` (Bold) | `#F8FAFC` | `-0.03em` / `1.25` | 좌측 3px 브랜드 그라데이션 액센트 바 또는 상단 브레드크럼 카테고리 라벨 |
| **L2 · Section Title** | 주요 구역 제목 (`정식 과제`, `오늘 할 일`, `공용 API 관제`) | `19px` (`1.267rem`) | `700` (Bold) | `#F8FAFC` | `-0.02em` / `1.35` | 아이콘 배지 + 우측 카운트 Pill + 하단 여백 `mb-3` (하위 내용과 뚜렷한 단절) |
| **L3 · Card / Nav Primary** | **사이드바 대메뉴**, 카드 소제목, 표의 과제명 | `15.5px` (`1.033rem`) | `600` (SemiBold) | `#F1F5F9` (비활성 `#94A3B8`) | `-0.01em` / `1.45` | 활성 시 `font-bold text-white` + 좌측 Teal 글로우 바 + 은은한 그라데이션 배경 |
| **L4 · Body / Sub-item** | 일반 본문, **사이드바 하위 과제 목록**, 표 셀 | `14px` (`0.933rem`) | `400` (Regular) | `#CBD5E1` | `0` / `1.65` | 대메뉴와 확실한 굵기·명도 차이(`400` vs `600~700`) + 좌측 들여쓰기(`pl-3`) |
| **L5 · Group Eyebrow** | 사이드바 그룹명(`정식 과제`, `아이디어방`), 표 헤더(`th`), 폼 라벨 | `12px` (`0.8rem`) | `600` (SemiBold) | `#64748B` | `+0.06em` / `1.3` | 대메뉴와 시각적 언어를 완전히 분리 (작고 넓게 벌린 자간 + 낮은 명도 + 상단 `mt-5 pt-3 border-t`) |
| **L6 · Mono Metric** | KPI 숫자, 금액, 토큰 수, D-day, 과제 코드 | KPI `32~36px` / 표 `13px` | `700` / `500` | `#FFFFFF` / `#94A3B8` | `tabular-nums` 고정 | `JetBrains Mono` 필수 적용, 표 숫자 우측 정렬 |

**`better-typography` 필수 세부 규칙**:
- 한글 줄바꿈 깨짐 방지: 제목과 버튼에 `word-break: keep-all; text-wrap: balance;` 적용.
- 긴 본문(보고서 Markdown, 아이디어방 메모): `max-width: 68ch; line-height: 1.75;` 유지.
- 다중 줄 말줄임: `-webkit-line-clamp`와 `overflow-wrap: anywhere`로 긴 영문 URL/부품명 레이아웃 붕괴 차단.
- 모바일 iOS Safari 입력창 자동 확대 방지: `<768px`에서 `input, textarea, select` 최소 `16px` 유지.
- `html[data-font="large"]` (`크게` 모드 17px) 전환 시 위 6단계 비율이 그대로 유지되도록 `rem` 단위 사용.

---

### 2.3 서피스 · 동심원 라운드 · 광학 정렬 (`better-ui` & `better-layout`)

**딱딱한 네모네모 디자인을 끝내는 기하학 규칙**:
1. **동심원 라운드(Concentric Border Radius)**:
   - 최상위 섹션/모달/대형 패널: `rounded-2xl` (`16px`)
   - 일반 카드 / KPI 타일 / 차트 컨테이너: `rounded-xl` (`12px`)
   - 버튼 / 입력창 / 세그먼트 탭 / 사이드바 메뉴 아이템: `rounded-lg` (`8px`)
   - 상태 배지 / 태그 / 카운트 칩: `rounded-full` (Pill) 또는 `rounded-md` (`6px`)
   - 내부 중첩 요소는 반드시 `outer_radius - padding` 법칙을 지켜 모서리 곡률이 어색하지 않게 맞춘다.
2. **호흡하는 레이아웃 리듬 (Spatial Breathing Room)**:
   - 모든 페이지에 일관된 컨테이너 패딩(`px-7 py-6`, 모바일 `px-4 py-4`)과 섹션 간격(`space-y-6`)을 준다.
   - 카드들을 1px 선으로 딱 붙이지 말고 **`gap-4` ~ `gap-5`로 분리된 모듈형 벤토 그리드(Bento Grid)**로 배치한다.
   - 카드 내부는 `p-5`를 기본으로 하고, 카드 헤더와 본문 사이에는 미세한 구분선(`border-white/[0.06]`)과 명확한 패딩 차이를 둔다.
3. **입체 표면 처리 (Layered Surface Craft)**:
   - 모든 카드에 `background: var(--surface-1); border: 1px solid var(--border-subtle); box-shadow: var(--edge-highlight), var(--shadow-card);` 적용.
   - 클릭 가능한 카드/KPI 타일은 호버 시 `translateY(-2px)` + `border-color: rgba(1, 178, 186, 0.35)` + 미세한 상단 광택 변화로 "눌러볼 수 있다"는 직관적 어포던스 제공.
4. **광학 정렬(Optical Alignment)**:
   - Lucide 아이콘(`strokeWidth={1.75}`)과 한글 텍스트가 나란히 올 때 수직 중심이 어긋나지 않도록 `inline-flex items-center gap-2`와 아이콘 크기 규칙(대메뉴 `18px`, 버튼 `16px`, 메타 `14px`)을 엄격히 통일한다.

---

### 2.4 정밀 마이크로 애니메이션 시스템 (`better-motion`)

`dashboard/src/components/motion.tsx`와 `index.css`의 모션을 **`jakubkrehel/skills/better-motion`** 원칙으로 업그레이드한다.

1. **커브 & 타이밍 표준**:
   - 즉각 피드백(호버·눌림·아이콘 토글): `140ms cubic-bezier(0.22, 1, 0.36, 1)`
   - 상태·탭·필터 전환: `220ms cubic-bezier(0.16, 1, 0.3, 1)`
   - 패널·모달·드로어 등장: `280ms cubic-bezier(0.16, 1, 0.3, 1)` (퇴장은 더 빠르게 `180ms`)
   - 데이터 차트·진행률·게이지 채움: `650ms cubic-bezier(0.16, 1, 0.3, 1)`
2. **핵심 모션 레시피 (의미 있는 곳에만 정교하게 적용)**:
   - **공유 슬라이딩 필(Shared Sliding Pill)**: 좌측 사이드바 활성 메뉴, 상단 세그먼트 탭(`월간/주간/목록/연간`, `개요/스펙/산출물/흐름도`) 전환 시 배경 Pill과 좌측 네온 바가 탄성 있게 미끄러져 이동.
   - **KPI & 카드 스태거 등장(Staggered Entrance)**: 초기 로드 시 `35ms` 간격으로 `translateY(10px) scale(0.985) → none` 부드러운 등장(최대 6개까지만 delay 적용해 느려 보이지 않게 함).
   - **포인터 스포트라이트 글로우 (Pointer-tracking Subtle Sheen)**: 주요 KPI 카드 및 AI 연결 카드 위에서 마우스 위치에 따라 테두리/상단에 극미한 Teal 빛(`radial-gradient(240px circle at var(--mx) var(--my), rgba(1,178,186,0.12), transparent 70%)`)이 반응.
   - **버튼 촉각 반응(Tactile Press)**: `:active { transform: scale(0.975); }`, 복사/저장 완료 시 아이콘이 `scale(0.6) opacity(0) → scale(1) opacity(1)`로 부드럽게 체크(`Check`)로 스왑.
   - **실시간 AI 펄스 & 데이터 스트림**: 실행 중인 에이전트 카드·노드에 Teal 펄스 링 + 상단 그라데이션 쉬머 바, 숫자 갱신 시 부드러운 카운트업 + Teal 플래시.
   - **접근성 필수 준수**: `@media (prefers-reduced-motion: reduce)`에서는 이동·회전·스포트라이트를 즉시 비활성화하고 투명도/색상 전환만 남긴다.

---

## 3. 페이지별 · 메뉴별 정밀 개편 명세 (하나하나 전수 점검)

### 3.1 좌측 사이드바 & 상단 컨텍스트 (`AppShell.tsx`, `MobileAppShell.tsx`)
**현재 문제**: 대메뉴·그룹명·하위 과제·하단 상태가 좁은 공간에 비슷한 글자 크기와 굵기로 빽빽하게 붙어 있어 시선 분리가 안 됨.
**개편안**:
1. **브랜드 헤더**: 상단에 은은한 `--grad-surface-hero` 배경을 깔고, EASYTEM 로고 + `선행연구팀 AX`를 Bold로 강조, 버전(`Platform v2.0 · Engine v2.6`)은 작은 모노 칩으로 정돈.
2. **1차 대메뉴(Primary Navigation)** — *시각적 최상위*:
   - 각 항목 높이 `42px`, `rounded-lg`, 아이콘 `18px` + **`15.5px font-semibold`**.
   - **활성 메뉴**: `bg-gradient-to-r from-[#01B2BA]/18 to-[#01B2BA]/04` + `text-white font-bold` + `border border-[#01B2BA]/30` + 좌측 3px 네온 Teal 인디케이터(`box-shadow: var(--glow-teal-sm)`).
   - **승인 대기 / 병목 알림 배지**: `현황 홈`이나 `일정 및 달력` 우측에 숫자 칩(긴급 시 코랄 글로우 점)을 붙여 메뉴를 열지 않아도 즉시 인지.
3. **2차 과제 목록(Workspace Projects)** — *1차 대메뉴와 명확히 분리*:
   - 상단에 여유로운 구분선(`mt-4 pt-4 border-t border-white/[0.06]`).
   - 섹션 라벨(`정식 과제`, `아이디어방`): **`11.5px font-bold tracking-wider text-slate-500`** + 우측 둥근 카운트 배지.
   - 각 과제 행: **`13.5px font-normal text-slate-300`** (`pl-2.5 py-1.5 rounded-lg`), 좌측 상태 점(실행 중일 때만 미세 글로우) + 과제명 1줄 말줄임 + 코드 미니 칩. 대메뉴와 굵기·크기·여백이 확실히 달라 한눈에 위계가 구분됨.
4. **하단 상태 독(Status Dock)**:
   - `내 AI 연결` 상태를 독립된 **미니 상태 카드(`rounded-xl bg-white/[0.03] border border-white/[0.08] p-2.5`)**로 묶어 GPT/Claude 연결 아이콘과 온라인 펄스 점을 선명하게 표시.
   - 글자 크기 토글(`기본 | 크게`)과 사용자 프로필(관리자 배지 포함)을 깔끔한 2줄로 정리.

---

### 3.2 현황 홈 (`StatusHome.tsx`) — "오늘 할 일 비서" + 벤토 KPI + 시각화 테이블
**개편안**:
1. **상단 히어로 헤더**:
   - 페이지 대제목(`28px Bold`) + 우측 액션 버튼(주 버튼 `+ 새 아이디어방`은 Teal 그라데이션 `--grad-brand` + 글로우, 보조 버튼 `병목·지연 보고`는 고스트 글래스 버튼).
2. **[신규 · Engine 2.5 연동] 오늘 당신이 해야 할 일 · 일정 비서 스포트라이트 카드 (`GET /api/me/daily-briefing`)**:
   - 로그인한 팀원의 **지연(`P0`) · 오늘 마감(`P1`) · 승인 대기 · 열린 병목** Top 5를 상단 벤토 카드에 직관적으로 배치.
   - 우측에 **빠른 자연어 일정 입력 한 줄(`POST /api/me/intent/capture`)** 제공 (예: *"금요일에 기구팀 방열 미팅 잡자"* 입력 시 즉시 달력·할 일에 반영 + 토스트 피드백).
3. **6대 KPI 벤토 타일 (`grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3.5`)**:
   - 기존의 붙어있는 직각 셀을 **독립된 `rounded-xl` 스포트라이트 카드**로 전환.
   - 각 카드에 `라벨(13px medium #94A3B8)` + `초대형 모노 숫자(32px bold tabular-nums)` + `의미 있는 보조 칩/트렌드` + 우측 상단 미세 상태 아이콘 배치.
   - `팀장 승인 대기 > 0` 또는 `병목 경고` 시 카드 상단에 2px 코랄/앰버 그라데이션 라인과 은은한 글로우로 즉각 시선 유도.
4. **라이브 오피스(`LiveOffice.tsx`)**:
   - 둥근 `rounded-2xl` 프레임 안에 담아 상단 바에 "실시간 에이전트 활동 현황" 제목과 `접기/펼치기` 토글을 명확히 제공(가독성 중심 작업 시 시선 방해 최소화).
5. **정식 과제 & 아이디어방 테이블**:
   - 둥근 `rounded-2xl` 카드 컨테이너 + 명확한 열 헤더(`bg-white/[0.025] text-[12px] font-semibold tracking-wide text-slate-400`).
   - 과제명(SemiBold `#F8FAFC`)과 트랙 배지(직군별 시맨틱 컬러 틴트), 진행 세그먼트 바(완료 Teal 그라데이션 / 진행 중 쉬머 애니메이션 / 반려 Coral), 상태 Pill을 넉넉한 행 높이(`58px`)로 배치.

---

### 3.3 과제 워크스페이스 & 스튜디오 (`ProjectWorkspace.tsx`, `ArtifactStudio.tsx`, `LivePipeline.tsx`)
**개편안**:
1. **과제 헤더 & 트랙 스테퍼(`TrackStepper`)**:
   - 과제명을 `26px Bold`로 강조하고, 트랙·상태·버전 메타 정보를 깔끔한 칩 라인으로 정돈.
   - 트랙 스테퍼는 연결선과 원형 노드에 **완료=Teal 그라데이션, 현재 단계=Teal 네온 펄스 링, 반려=Coral 링**으로 진행 상태를 1초 만에 파악하게 만든다.
2. **하위 탭 네비게이션**:
   - `개요 · 근거` | `스펙 · 산출물 · 결과 PPT` | `세부 산출물` | `AI 분석 흐름도` 탭에 **슬라이딩 필 인디케이터** 적용.
3. **[신규 · Engine 2.4 공학 스튜디오 뷰어 통합 (`ArtifactStudio.tsx`)]**:
   - 산출물 `files`에 `.svg` 회로도, `.html` 대화형 시뮬레이터, `.xlsx` 실험 셋팅 시트가 있을 때 단순 다운로드 링크로만 두지 말고 **전용 비주얼 스튜디오 섹션**으로 렌더링하라:
     - **회로도 / 블록도 (`.svg`/`.png`)**: 기존 `react-zoom-pan-pinch`를 활용한 **확대/축소/팬 인터랙티브 회로도 뷰어** + 원본 SVG 다운로드 버튼.
     - **대화형 웹 시뮬레이터 (`.html`)**: 백엔드가 `CSP: sandbox allow-scripts`로 안전 서빙하므로, **임베드 `<iframe sandbox="allow-scripts allow-downloads">` 라이브 프리뷰** + `[새 탭 전체화면으로 열기]` 버튼 제공.
     - **실측 입력형 실험 셋팅 시트 (`.xlsx`)**: 장비 셋팅 + 자동 PASS/FAIL 수식 시트 배지 및 원클릭 다운로드 카드.
4. **AI 분석 흐름도 (`LivePipeline.tsx`, `@xyflow/react`)**:
   - 노드를 직각 박스 대신 `rounded-xl` 글래스 카드로 스타일링하고, 활성 실행 중인 노드에는 Teal 네온 글로우 테두리, 연결 엣지에는 흐르는 애니메이션 대시 적용.

---

### 3.4 일정 및 달력 (`ScheduleCalendarPage.tsx`, `AnnualGanttView.tsx`)
**개편안**:
1. 상단 툴바의 `[월간 | 주간 | 목록 | 연간(간트)]` 세그먼트 컨트롤과 레이어 토글(`마일스톤`, `미팅·리뷰`, `병목·지연`)을 `rounded-xl` 글래스 툴바로 정돈.
2. FullCalendar 셀을 답답한 격자선 대신 저대비 미세 그리드(`rgba(255,255,255,0.06)`)로 부드럽게 바꾸고, **오늘 날짜 칸**은 상단 2px Teal 그라데이션 바와 은은한 `rgba(1,178,186,0.08)` 배경으로 단번에 눈에 띄게 강조.
3. 이벤트 바는 `rounded-md` + 좌측 3px 시맨틱 컬러 바 + 담당자 이니셜 미니 칩으로 가독성을 극대화.

---

### 3.5 리서치 · 근거 DB (`ResearchDbPage.tsx`) & 내 AI 연결 (`MyAiConnectionPage.tsx`)
**개편안**:
1. **리서치 · 근거 DB**:
   - `A등급 / B등급 / C등급` 배지를 직관적인 컬러 글래스 칩(A=Teal, B=Sky, C=Amber)으로 시각화.
   - 검색 바와 필터를 하나의 통합 글래스 바(`rounded-xl`)로 묶어 시각적 노이즈 감소.
2. **내 AI 연결**:
   - ① 내 PC 연결 → ② GPT / Claude 구독 연결 흐름을 **2단계 스텝 카드(`rounded-2xl`)**로 시각화.
   - 연결 완료 시 카드 테두리에 은은한 Teal/Emerald 그라데이션 글로우와 계정·요금제 배지, 미연결/잠금 시 명확한 잠금 오버레이 안내 제공.

---

### 3.6 [신규 핵심] 관리자 통합 관제 센터 (`AdminConsole.tsx`, `PipelineImprovePage.tsx`) — Engine 2.6 API 전면 시각화
기존 `AdminConsole.tsx`에 **`AX Engine 2.6.0`의 관리자 관제 API 4종**을 연결하여, 관리자가 우리 시스템의 모든 맥박을 실시간 시각화 차트로 점검할 수 있는 **「시스템 관제」 최상위 탭**을 신설하라.

1. **탭 1 · 계정 · 허가제 · 실시간 접속자 (`GET /api/admin/monitor/users`, `POST /api/admin/users/{email}/designate-admin`)**:
   - 상단 요약 카드 4종: `현재 접속 중(online_now)`(초록 네온 점), `가입 승인 대기(pending_approvals)`(코랄 알림), `관리자 수`, `모바일 등록 인원`.
   - 팀원별 카드/테이블: **PC(`desktop`) / 스마트폰(`mobile`) / Connect PC 기기 배지**, 온라인 펄스 점, 최근 접속 시각, 최근 Slack 활동 요약, 원클릭 `[승인]` / `[관리자 지정/해제]` 버튼.
   - 허가제(가입 승인제) 토글과 **관리자 지정 3가지 방법 안내 아코디언** 포함.
2. **탭 2 · 공용 API 토큰 · 비용 · 예산 가드 (`GET /api/admin/monitor/api-usage`)**:
   - **일일 예산 소진 게이지 바(Progress Ring/Bar)**: `today_shared_cost_usd / daily_cost_limit_usd` (80% 이상 시 앰버→코랄 네온 경고).
   - **개인 구독 토큰 분담률(`token_offload_ratio_pct`) 도넛/스택 차트** (Recharts): 공용 API vs 팀원 개인 구독 토큰 절감 효과 한눈에 표시.
   - **일자별 공용 vs 개인 토큰·비용 AreaChart (그라데이션 채우기)** + 제공사(`Claude / OpenAI / Gemini`) · 에이전트 · 과제별 비용 순위 바 차트.
3. **탭 3 · 내 PC 로컬 DB · 멀티모달 자산 · 벤치마크 (`GET /api/admin/monitor/overview`, `POST /api/admin/benchmark/run`)**:
   - **로컬 저장소 스토리지 바**: `blackboard.db`, `qdrant_local`, `knowledge_base`, `workspace/` 실제 MB 용량 및 12개 테이블 레코드 수 카드.
   - **멀티모달 데이터 인벤토리 그리드**: PDF · PPTX · 이미지(PNG/JPG) · 회로도(SVG) · 웹 시뮬레이터(HTML) · 실험 시트(XLSX) · Slack 기억(MD) · 공학 온톨로지(엔티티/관계) 개수를 아이콘 타일로 시각화.
   - **AX Engine 벤치마크 점수 추이 차트(100점 만점)** + `[지금 벤치마크 실행]` & `[재귀 개선 사이클 실행]` (`POST /api/admin/recursive-improve`) 원클릭 버튼.
4. **탭 4 · 저활용 영역 자동 진단 & 패치 권고 (`GET /api/admin/monitor/underutilized`)**:
   - 상단 **활용률 스코어보드 5종** (에이전트 커버리지 %, RAG 인용률 %, 그래픽 스튜디오 비율 %, 온톨로지 활성 여부, 활성 팀원 비율 %).
   - 우선순위(`HIGH` 코랄 / `MEDIUM` 앰버) 진단 카드 리스트: 문제 지표 + 근거 + 구체적 패치 권고안 + 바로 이동/실행 액션 버튼.

---

## 4. 구현 순서 및 검증 체크리스트 (`interface-review` 필수 통과)

### 단계별 구현 순서
1. **Phase 1 — 토큰 & 타이포 & 서피스 기반 교체**: `styles/design-tokens.css`, `tailwind.config.js`, `index.css`, `components/ui.tsx`, `components/motion.tsx` 전면 개편.
2. **Phase 2 — 네비게이션 계층 & 홈 개편**: `AppShell.tsx`, `MobileAppShell.tsx`, `StatusHome.tsx` (오늘 할 일 비서 카드 + 벤토 KPI + 테이블 가독성 개선).
3. **Phase 3 — 워크스페이스 & 스튜디오 시각화**: `ProjectWorkspace.tsx`, `ArtifactStudio.tsx` (SVG 회로도 줌 뷰어 + HTML5 시뮬레이터 iframe + XLSX 실험 시트), `LivePipeline.tsx`, `ScheduleCalendarPage.tsx`.
4. **Phase 4 — 관리자 통합 관제 센터 구축**: `api/client.ts`에 Engine 2.5/2.6 타입·메서드 추가 후 `AdminConsole.tsx`에 접속자·공용 API 비용·로컬 DB/멀티모달·저활용 진단 4대 관제 뷰 구현.
5. **Phase 5 — `better-interface` / `interface-review` 자가 QA 및 빌드 검증**:
   - `dashboard`: `npm run build` (`tsc -b && vite build`) 에러 0건, `dist/` 갱신.
   - 루트: `python -m pytest -q` 전체 통과 확인.
   - 실제 브라우저/Playwright 렌더링 점검 (1440px 데스크톱 + 390px 모바일):
     - [ ] **타이포 위계 검사**: 사이드바 대메뉴 Bold vs 그룹 라벨 vs 하위 과제 목록이 3초 안에 시각적으로 분리되는가?
     - [ ] **네모네모 탈피 검사**: `rounded-none` 딱딱한 격자가 사라지고 동심원 라운드·서피스 깊이·적절한 여백(`gap-4/5`)이 살아있는가?
     - [ ] **가독성 & 대비 검사**: 그라데이션·네온 글로우가 본문 텍스트와 숫자의 가독성(WCAG AA 이상)을 해치지 않는가?
     - [ ] **모션 & 접근성 검사**: 탭/메뉴 전환·호버·로딩 애니메이션이 부드럽고(60fps), `prefers-reduced-motion: reduce`에서 안전하게 정지하는가?
     - [ ] **모바일 검사**: 390px 폭에서 가로 스크롤(`scrollWidth > 390`) 0건, 터치 타겟 44px 이상, 콘솔 오류 0건인가?
   - **버전 관리 (`docs/VERSION_POLICY.md` 준수)**: Platform만 변경하므로 `core/versions.toml`의 `platform`을 올리고(`engine`과 `connect` 번호는 절대 건드리지 말 것), `docs/CHANGELOG_PLATFORM.md`와 `docs/DEVELOPMENT_STATUS.md`에 기록한다.

---

## 5. 코딩 에이전트에게 바로 붙여넣는 실행 프롬프트 (복사용)

```text
docs/UI_UX_DESIGN_OVERHAUL_PROMPT.md 를 처음부터 끝까지 읽고, RD-AX 대시보드(dashboard/)의 UI/UX를 Platform 2.0 수준으로 전면 개편해줘.

핵심 목표:
1. 가독성과 직관성 최우선: 6단계 한글 타이포 계층(L1 28px Bold ~ L6 Mono)을 적용해 사이드바 대메뉴·그룹 헤더·하위 과제·본문·수치의 위계를 한눈에 구분되게 만들어줘.
2. 딱딱한 네모네모 AI슬롭 그리드 완전 탈피: rounded-none 1px 직각 격자를 폐기하고 동심원 라운드(16/12/8px), 4단 다크 서피스 깊이, gap-4/5 벤토 그리드, 1px 스페큘러 상단 하이라이트로 재설계해줘.
3. 절제된 그라데이션 & 네온 글로우 + 정밀 모션: jakubkrehel/skills(better-ui/motion/typography/colors/interface-review)와 react-bits(SpotlightCard), magicui(BorderBeam, BlueprintDotGrid), motion/react(공유 슬라이딩 탭/메뉴 Pill), Tremor 스타일 그라데이션 Recharts 패턴을 적용해줘. (본문 텍스트에는 네온·그라데이션 금지, 가독성 최우선)
4. Engine 2.4~2.6 신규 기능 시각화 통합:
   - 현황 홈: 오늘 할 일·일정 비서 카드(/api/me/daily-briefing) + 자연어 빠른 등록(/api/me/intent/capture)
   - 과제 스튜디오: 벡터 회로도 SVG 줌 뷰어 + HTML5 시뮬레이터 샌드박스 iframe 프리뷰 + 실험 셋팅 XLSX 카드
   - 관리자 콘솔: Engine 2.6 관제 4대 탭(/api/admin/monitor/users, /overview, /api-usage, /underutilized) 시각화
5. 백엔드 코어(core/, agents/, connect/)는 수정하지 말고 dashboard/와 Platform 버전/문서만 갱신한 뒤 npm run build, pytest, 1440px/390px 렌더링 QA까지 완료해줘.
```

