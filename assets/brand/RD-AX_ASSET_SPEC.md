# RD-AX × EASYTEM 디자인 에셋 통합 명세서 (Coding Agent Handoff Spec)

- **기준 문서:** `reference/에셋_목록.md` (Platform 1.0.2 / `05fc75b` + Connect 시안)
- **작성 목적:** Claude Code, Codex, Antigravity 등 코딩 에이전트에 이 폴더(`RD-AX_Design_Asset_Pack`)를 통째로 전달해 웹 대시보드 · PWA · Connect(Windows) · Slack · PPT 산출물 에셋을 일괄 반영하기 위한 통합 명세서
- **포함 파일 목록:**
  - `tokens/design-tokens.css`, `tokens/design-tokens.json`
  - `assets/logo/easytem-logo-horizontal-color.svg` (#1 밝은 배경용)
  - `assets/logo/easytem-logo-horizontal-darkbg.svg` (#1 `#09090B` 다크 배경용: 컬러 도형 + 흰 바/흰 글자)
  - `assets/logo/easytem-logo-horizontal-mono-white.svg` (#1 흰색 단색 / 로딩 모션용)
  - `assets/logo/easytem-symbol-square-color.svg` (#2 정사각 심볼 투명 배경)
  - `assets/logo/easytem-symbol-square-darkbg.svg` (#2 정사각 심볼 `#09090B` 배경 + 흰 바)
  - `assets/logo/easytem-symbol-square-mono-white.svg` (#2 정사각 심볼 흰색 단색)
  - `assets/logo/easytem-logo-horizontal-original.png` (원본 가로 로고 PNG)
  - `assets/logo/easytem-symbol-square-1024.png` (정사각 심볼 1024×1024 PNG)
  - `assets/ppt/master_template.pptx` (#34 선행연구팀 보고 템플릿 36p)

---

## 1. 브랜드 기본 결정 사항 (#1 ~ #4)

| # | 항목 | 결정 / 제공 결과 | 파일 / 값 |
|---|---|---|---|
| 1 | **로고 가로형** | 제공 완료 (컬러 / 다크배경용 / 흰색단색 SVG 3종 + 원본 PNG) | `assets/logo/easytem-logo-horizontal-*.svg` |
| 2 | **로고 심볼(정사각)** | 재생성 완료 (컬러 / 다크배경용 / 흰색단색 SVG 3종 + 1024px PNG) | `assets/logo/easytem-symbol-square-*.svg`, `*-1024.png` |
| 3 | **브랜드 색 1개 (주 포인트)** | EASYTEM 로고 및 PPT 강조색에서 실측 추출한 **Teal `#01B2BA`** 확정 | `#01B2BA` (Hover: `#007C83`) |
| 4 | **웹폰트 결정** | **승인 (적용 진행)** — `Pretendard` + `JetBrains Mono` (둘 다 OFL 무료) | CSS/Next.js/Vite에 내장 또는 self-host |

### 실측 추출 컬러 팔레트 (EASYTEM 원본 PNG · PPTX 검증 완료)
- **대시보드 배경:** `#09090B` (유지), 표면 `#121216`, 보더 `#27272A`, 기본 텍스트 `#FAFAFA`, 보조 텍스트 `#A1A1AA`
- **브랜드 주 강조색 (Primary Accent):** `#01B2BA` (Teal — 주 버튼, 활성 탭/선, 링크 포커스에만 제한 사용)
- **브랜드 보조 팔레트:** Deep Navy `#211554`, Coral Red `#E94F45`, Leaf Green `#73B956`
- **상태색 4종 매핑:**
  - 연결됨 / 정상 (`connected`): `#01B2BA`
  - 작업 중 / 완료 (`working`): `#73B956`
  - 확인 필요 / 오류 (`attention`): `#E94F45`
  - 끊김 / 비활성 (`disconnected`): `#71717A`

---

## 2. 대시보드 웹 · PWA 자동 생성 지침 (#5 ~ #10)

코딩 에이전트는 `assets/logo/easytem-symbol-square-darkbg.svg` 및 `easytem-logo-horizontal-darkbg.svg`를 원본으로 빌드 스크립트(예: `sharp` + `png-to-ico`)를 실행해 아래 파일을 생성·연결한다.

- **#5 파비콘:** `favicon.svg` (`easytem-symbol-square-darkbg.svg` 사용) + `favicon.ico` (16px, 32px 멀티 사이즈)
- **#6 PWA 아이콘:** `icon-192.png`, `icon-512.png`, `icon-maskable-512.png` (배경 `#09090B`, 사방 20% 안전 여백)
- **#7 iPhone 홈 화면 아이콘:** `apple-touch-icon.png` (180×180, 불투명 `#09090B` 배경)
- **#8 폰 앱 시작 화면:** `#09090B` 단색 배경 중앙에 `easytem-logo-horizontal-darkbg.svg` 배치 (iOS 기종별 splash PNG 코드 생성)
- **#9 공유 링크 미리보기(OG):** `og-image.png` (1200×630, `#09090B` 배경, 상단/중앙 EASYTEM 로고 + 하단 한 줄 문구 `RD-AX · 선행연구팀 연구·실행 관제 플랫폼`, 하단 얇은 `#01B2BA` 액센트 바)
- **#10 사용자 아바타:** 현행 유지 (이름 첫 글자 네모 또는 추후 Slack 프로필 연동)

---

## 3. 빈 화면 · 안내 일러스트 12종 (#11 ~ #22)

**제작 방식:** 코딩 에이전트가 인라인 React/SVG 컴포넌트로 직접 생성 (외부 래스터 이미지 사용 금지).
- **공통 규격:** `viewBox="0 0 160 120"`, 단색 선화, `stroke-width="1.5"`, `stroke-linecap="round"`, `stroke-linejoin="round"`
- **색상 규칙:** 기본 선 `#52525B` ~ `#71717A`, 핵심 포인트 요소 1곳만 `#01B2BA` (또는 경고 화면 #17/#18/#19/#22는 `#E94F45`)

| # | 컴포넌트명 (제안) | 우선순위 | 선화 모티프 |
|---|---|---|---|
| 11 | `EmptyTrackRail` | 권장 (1차 필수 구현) | 빈 트랙 레일 + 점선 마커 |
| 12 | `EmptyFlowNodes` | 권장 (1차 필수 구현) | 점선으로 연결 대기 중인 노드 3개 |
| 13 | `EmptyArtifacts` | 권장 (1차 필수 구현) | 빈 문서 묶음 + 점선 체크 영역 |
| 17 | `EmptyAiDisconnected` | 권장 (1차 필수 구현) | 끊긴 플러그 2개 |
| 21 | `EmptyPendingApproval` | 권장 (1차 필수 구현) | 모래시계 또는 반쯤 열린 문 |
| 14 | `EmptyTeamActivity` | 선택 (2차 구현) | 빈 말풍선 선화 |
| 15 | `EmptySchedule` | 선택 (2차 구현) | 빈 달력 한 칸 |
| 16 | `EmptyNoSuggestions` | 선택 (2차 구현) | 원 안의 얇은 체크 표시 |
| 18 | `EmptyNoPermission` | 선택 (2차 구현) | 자물쇠 선화 |
| 19 | `EmptyOffline` | 선택 (2차 구현) | 끊긴 신호 파형 |
| 20 | `EmptySearchResult` | 선택 (2차 구현) | 돋보기 + 빈 문서 라인 |
| 22 | `EmptyAccountSuspended` | 선택 (2차 구현) | 일시정지(Pause) 심볼 |

---

## 4. 아이콘 (#23 ~ #26)

- **#23 일반 UI 아이콘 (~55종):** 기존 `lucide-react` (선 굵기 `2px`) 유지
- **#24 AI 공급자 로고 (Codex·Claude·Gemini·Antigravity):** 브랜드 가이드라인 이슈 회피를 위해 텍스트 뱃지 유지
- **#25 직군 표시 (기획·회로·펌웨어·기구):** 필요 시 `lucide` 16px 단색 아이콘 매핑 (`Compass`, `Cpu`, `Binary`, `Box`)
- **#26 과제 트랙 5종:** 텍스트 태그 + `#01B2BA` / 중립 보더 배지 유지

---

## 5. Connect (Windows 프로그램) (#27 ~ #32)

- **#27 실행 파일 · 바로가기 아이콘 (`app.ico`):** `easytem-symbol-square-darkbg.svg` 기반 `16, 24, 32, 48, 64, 256px` 멀티 해상도 ICO 생성
- **#28 트레이 아이콘 4상태 × 2테마 (총 8벌):** `16, 20, 24, 32px` ICO
  - 밝은 작업 표시줄용: 심볼 기본색 `#211554` / 어두운 작업 표시줄용: 심볼 기본색 `#FFFFFF`
  - 우측 하단 상태 점(Status Dot):
    1. `connected`: `#01B2BA`
    2. `working`: `#73B956`
    3. `attention`: `#E94F45`
    4. `disconnected`: `#71717A` (심볼 불투명도 50%)
- **#29 설치기 배너 · 사이드 이미지:** `#09090B` 배경 + `easytem-logo-horizontal-darkbg.svg` + `RD-AX Connect` 타이포 (설치 도구 확정 크기에 맞춰 BMP 164×314 또는 PNG 생성)
- **#30 바탕화면 웹 바로가기 아이콘:** #27 `app.ico` 재사용
- **#31 코드 서명 인증서:** 1.5 정식 배포 전 회사 명의 구매 진행 (개발 에이전트 작업 범위 외 — TODO 유지)
- **#32 Windows 알림(토스트) 아이콘:** `toast-48.png`, `toast-96.png` (`easytem-symbol-square-darkbg.svg` 기반)

---

## 6. Slack · 산출물 (#33 ~ #35)

- **#33 Slack 봇 프로필 이미지:** `assets/logo/easytem-symbol-square-1024.png` (또는 `#09090B` 배경 512×512 PNG 빌드본) 사용 — 사용자가 Slack App 설정에 업로드
- **#34 PPT 마스터 템플릿:** `assets/ppt/master_template.pptx`를 프로젝트의 `assets/master_template.pptx` 경로에 배치
  - 슬라이드 크기: 16:9 (`13.333 × 7.5 in`), 총 36장 레이아웃 라이브러리 포함
  - PPT 폰트: `Noto Sans KR` + `Outfit`
  - PPT 컬러: Navy `#211554`, Teal `#01B2BA`, Coral Red `#E94F45`, Leaf Green `#73B956`, Light BG `#FBFBFD`
- **#35 보고서 표지 이미지:** 현재 템플릿 내장 표지 레이아웃(슬라이드 1, 34) 우선 사용

---

## 7. 애니메이션 (#36 ~ #45)

외부 Lottie 파일 없이 CSS/SVG/Canvas 코드로만 구현한다.
- **#36:** 완료 항목 유지
- **#37 첫 로딩 화면:** `easytem-logo-horizontal-mono-white.svg`의 각 path에 `stroke-dasharray` / `stroke-dashoffset` 드로잉(0.6s ease-out) 후 fill 페이드인
- **#38 ~ #45:** `에셋_목록.md` 명세대로 CSS transition / SVG animation 구현 (상태색은 `#01B2BA`, `#73B956`, `#E94F45` 토큰 사용)

---

## 8. 코딩 에이전트 즉시 투입용 프롬프트 (복붙용)

```text
첨부한 `RD-AX_Design_Asset_Pack` 폴더의 `RD-AX_ASSET_SPEC.md`, `tokens/`, `assets/` 파일을 기준으로 RD-AX 프로젝트(대시보드 · PWA · Connect · PPT 산출물)에 디자인 에셋을 일괄 반영해줘.

1. `tokens/design-tokens.css`의 컬러(`#01B2BA` 브랜드 포인트 포함)와 웹폰트(`Pretendard`, `JetBrains Mono`)를 대시보드 전역 테마에 적용해줘.
2. `assets/logo/`의 SVG를 사용해 좌상단 헤더 로고, 첫 로딩 드로잉 모션(#37), 파비콘(#5), PWA 아이콘(#6), Apple Touch Icon(#7), OG 이미지(#9)를 생성·연결해줘.
3. `RD-AX_ASSET_SPEC.md` 3장의 규격(`160×120`, `stroke 1.5px`)에 맞춰 빈 화면 선화 SVG 컴포넌트를 구현해줘 (권장 5종 #11,#12,#13,#17,#21 우선, 나머지 선택 7종도 함께).
4. Connect용 ICO(#27, #28 4상태×2테마 8벌, #30), 토스트 PNG(#32), 설치기 배너(#29) 생성 스크립트와 에셋을 준비해줘.
5. `assets/ppt/master_template.pptx`를 `assets/master_template.pptx` 경로에 배치하고 자동 제안서 생성 로직과 연결 상태를 점검해줘.
```
