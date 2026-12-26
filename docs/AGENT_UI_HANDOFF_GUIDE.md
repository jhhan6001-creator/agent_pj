# RD-AX UI/UX 개편 에이전트 핸드오프 & GitHub 에셋·스킬 다운로드 가이드

> **지난 기록이다(2026-12-15, Platform 1.16 기준).** 아래의 어두운 그림 · 네온 배지 · `AmbientBackdrop` · `AgentSignatureBadge`와 `motion` 설치 안내는 더 유효하지 않다. 화면을 고칠 때는 [DESIGN.md](../dashboard/DESIGN.md) · [ADR 041](adr/041-light-theme-optical-bench.md) · [ADR 050](adr/050-one-light-point.md) · [그림 목록](../dashboard/public/brand/ASSET_CATALOG.md)을 따른다.

> **대상**: 프론트엔드 UI/UX 개편을 수행하는 모든 코딩 에이전트 (Claude Code · Codex · Cursor · Antigravity)
> **목표**: 이 저장소(`main`)에 사전 준비된 **RD-AX Design Asset Pack v2.0**과 외부 GitHub 디자인 스킬·라이브러리(`jakubkrehel/skills`, `react-bits`, `magicui`, `motion`, `tremor`)를 빠르게 내려받아 [UI/UX 개편 마스터 프롬프트](./UI_UX_DESIGN_OVERHAUL_PROMPT.md)를 즉시 실행한다.

---

## 1. 사전 준비: 저장소 최신 동기화 & 사전 제작 에셋 확인

먼저 `main` 최신 커밋을 내려받으면 아래 **커스텀 브랜드 에셋 & FX 컴포넌트**가 이미 `dashboard/`에 배치되어 있다.

```bash
git checkout main && git pull origin main
```

### 이미 저장소에 포함된 에셋 (`dashboard/public/brand/` & `src/components/fx/`)
- **고해상도 아트워크 (`.webp` 우선 · `.png` 폴백)**:
  - `/brand/auth-bg-v2.webp` — 로그인·허가 승인 대기 화면 좌측 여백형 하이테크 백드롭
  - `/brand/hero-mesh-dark.webp` — 상단 헤더·사이드바 앰비언트 오로라 메쉬
  - `/brand/studio-hardware-hero.webp` — 온보딩·스튜디오 배너용 R&D 디바이스 3D 컨셉 비주얼
- **벡터 텍스처 & 시그니처 아이콘 팩 (15종)**:
  - `/brand/blueprint-dot-grid.svg`, `/brand/noise-texture.svg`
  - `/brand/agents/{researcher,strategist,planner,hw_eng,fw_eng,me_eng,pmo_wbs,ppt_builder}.svg`
  - `/brand/tracks/{integrated_poc,circuit_device,fw_algorithm,material_me,tech_patent_study}.svg`
- **즉시 import 가능한 React 19 FX 컴포넌트 & 모바일 훅 (`dashboard/src/components/fx/`, `dashboard/src/hooks/`)**:
  - `SpotlightCard`, `BorderBeam`, `AmbientBackdrop`, `AgentSignatureBadge`, `TrackSignatureIcon`, `MobileTactileCard`
  - `useVisualViewport` (iOS/Android 가상 키보드 높이 추적 — 모바일 AI 컴포저 도킹용)
  - 상세 사용법: [ASSET_CATALOG.md](../dashboard/public/brand/ASSET_CATALOG.md)
- **모바일 전용(< 768px) 집중 개편 마스터 프롬프트**:
  - [MOBILE_UI_UX_OVERHAUL_PROMPT.md](./MOBILE_UI_UX_OVERHAUL_PROMPT.md) — 글자 잘림 제거 · 빼기/요약 IA · 집에서 AI 돌리기 키보드 밀착 컴포저 · 모바일 네이티브 모션 6종

---

## 2. 외부 GitHub 디자인 스킬 · 컴포넌트 다운로드 명령어

작업 환경의 네트워크가 열려 있다면 아래 명령어로 **디자인 스킬과 오픈소스 자료**를 내려받아 참조·적용한다.

### ① 디자인 리뷰 & 정량 규칙 스킬 (`jakubkrehel/skills`)
```bash
# Claude Code / Cursor / Codex 용 UI/Motion/Typography/Color/Accessibility 스킬 일괄 설치
npx skills add jakubkrehel/skills
```
- **참고할 핵심 스킬**: `better-interface`, `better-ui`, `better-motion`, `better-typography`, `better-colors`, `better-layout`, `better-accessibility`, `interface-review`
- *(네트워크 제한 시)* [UI_UX_DESIGN_OVERHAUL_PROMPT.md](./UI_UX_DESIGN_OVERHAUL_PROMPT.md) 2장에 모든 정량 수치(컬러 토큰, 6단계 타이포 스케일, 동심원 라운드, `cubic-bezier` 타이밍)가 이식되어 있으므로 그대로 적용하면 된다.

### ② React 19 모션 엔진 (`motiondivision/motion`)
```bash
cd dashboard && npm install motion
```
- `import { motion, AnimatePresence } from "motion/react"` 형태로 사용.
- 사이드바 활성 메뉴(`layoutId="nav-pill"`), 페이지 탭(`layoutId="subtab-pill"`), 모달/인스펙터 드로어(`AnimatePresence`) 전환에 사용한다.

### ③ GitHub `web-design` / `website-design` 레퍼런스 코드 로컬 클론 (필요 시)
직접 소스 코드를 참고하거나 필요한 컴포넌트 패턴을 발췌하려면 임시 폴더(`/tmp` 등, 저장소 밖)에 shallow clone 하여 참조한다. *(주의: 대용량 레포를 `agent_pj/` 내부에 클론하지 말 것)*
```bash
# 1. 인터랙티브 애니메이션 컴포넌트 (DavidHDev/react-bits, MIT)
git clone --depth 1 https://github.com/DavidHDev/react-bits.git /tmp/ref-react-bits

# 2. SaaS 모션 · 보더 · 그리드 컴포넌트 (magicuidesign/magicui, MIT)
git clone --depth 1 https://github.com/magicuidesign/magicui.git /tmp/ref-magicui

# 3. 대시보드 데이터 시각화 패턴 (tremorlabs/tremor, Apache-2.0)
git clone --depth 1 https://github.com/tremorlabs/tremor.git /tmp/ref-tremor
```
> **참고**: `SpotlightCard`(react-bits 패턴), `BorderBeam`·`BlueprintDotGrid`(magicui 패턴)의 경량 버전은 이미 `dashboard/src/components/fx/`에 무의존성으로 구현되어 있다. 추가 패턴(예: `NumberTicker`, `AnimatedBeam`, `Tracker` 바)이 필요할 때만 위 레퍼런스를 참고해 Tailwind/CSS로 이식하라.

---

## 3. 작업 규칙 및 절대 건드리지 말아야 할 영역

1. **프론트엔드(`dashboard/`) 전용 작업**:
   - `core/`, `agents/`, `adapters/`, `mcp_servers/`, `connect/` 는 이미 **AX Engine `2.6.0` · Connect `0.10.1`**까지 완성되어 있으므로 수정하지 않는다.
2. **Engine 2.4 ~ 2.6 신규 API 프론트엔드 연결 목록**:
   - **현황 홈**: `GET /api/me/daily-briefing`, `POST /api/me/intent/capture` (오늘 할 일·일정 비서 카드)
   - **과제 스튜디오**: 산출물 `files`의 `.svg`(회로도 줌 뷰어), `.html`(시뮬레이터 `<iframe sandbox="allow-scripts allow-downloads">`), `.xlsx`(실험 셋팅 카드)
   - **관리자 관제 센터 (`AdminConsole`)**: `GET /api/admin/monitor/users`, `POST /api/admin/users/{email}/designate-admin`, `GET /api/admin/monitor/overview`, `GET /api/admin/monitor/api-usage`, `GET /api/admin/monitor/underutilized`
3. **빌드 & 버전 정책 (`docs/VERSION_POLICY.md`)**:
   - 작업 완료 후 반드시 `cd dashboard && npm run build` 실행하여 `dashboard/dist/`를 갱신하고, 루트 `python -m pytest -q`를 통과시킨다.
   - 버전 파일(`core/versions.toml`)은 `platform`만 올리고(`engine`과 `connect` 번호 유지), `docs/CHANGELOG_PLATFORM.md`와 `docs/DEVELOPMENT_STATUS.md`에 기록한다.

---

## 4. 코딩 에이전트에게 전달할 최종 원클릭 실행 프롬프트

아래 블록을 그대로 복사해 코딩 에이전트(Claude Code 등)에게 전달하세요.

```text
먼저 저장소 최신 main을 pull 받고, docs/AGENT_UI_HANDOFF_GUIDE.md 와 docs/UI_UX_DESIGN_OVERHAUL_PROMPT.md 를 순서대로 읽은 뒤 dashboard/ UI/UX 전면 개편(Platform 2.0)을 진행해줘.

1. 사전 준비:
   - 가능하면 `npx skills add jakubkrehel/skills` 와 `cd dashboard && npm install motion` 을 설치해 활용하고,
   - 이미 저장소에 준비된 `dashboard/public/brand/` 에셋 팩(auth-bg-v2, hero-mesh-dark, studio-hardware-hero, 8대 에이전트·5대 트랙 SVG, blueprint-dot-grid)과 `dashboard/src/components/fx/`(SpotlightCard, BorderBeam, AmbientBackdrop, AgentSignatureBadge)를 적극 사용해줘.
2. 디자인 핵심:
   - 가독성과 직관성 최우선: 6단계 한글 타이포 계층(L1 28px Bold ~ L6 Mono)으로 볼드 대메뉴·그룹 헤더·하위 과제·본문의 위계를 확실히 분리해줘.
   - 네모네모 AI슬롭 그리드 완전 폐기: 동심원 라운드(16/12/8px), 4단 다크 서피스 깊이, gap-4/5 벤토 그리드, 절제된 Teal 그라데이션 & 네온 글로우, 부드러운 슬라이딩 모션을 적용해줘. (본문 텍스트에는 네온·그라데이션 금지)
3. 기능 통합:
   - 현황 홈에 Engine 2.5 오늘 할 일 비서(/api/me/daily-briefing, /api/me/intent/capture) 추가
   - 과제 스튜디오에 Engine 2.4 회로도(.svg) 줌 뷰어 · 웹 시뮬레이터(.html) iframe · 실험 시트(.xlsx) 카드 추가
   - 관리자 콘솔에 Engine 2.6 통합 관제 4대 탭(/api/admin/monitor/users, /overview, /api-usage, /underutilized) 시각화 추가
4. 검증:
   - 백엔드(core/, agents/, connect/)는 수정하지 말고 dashboard/와 Platform 버전/문서만 갱신해줘.
   - `cd dashboard && npm run build` (dist/ 포함), 루트 `python -m pytest -q`, 1440px/390px 렌더링·접근성 QA 완료 후 보고해줘.
```
