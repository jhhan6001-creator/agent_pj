# 대시보드 그림 파일 목록

화면 안의 아이콘 · 표시는 파일이 아니라 부품으로 그린다. 이 폴더의 파일은 브라우저 · 휴대폰 · 공유 링크처럼 부품을 쓸 수 없는 곳과, 문서 · 슬라이드에 넣을 때 쓴다. 모두 `scripts/brand/build_brand_assets.mjs`가 만든다(손으로 고치지 않는다). 쓰는 규칙은 저장소의 `assets/brand/README.md`에 있다.

| 파일 | 쓰는 곳 |
|---|---|
| `/favicon.svg`, `/favicon.ico` | 브라우저 탭. AX 판 |
| `/icon-192.png`, `/icon-512.png`, `/icon-maskable-512.png`, `/apple-touch-icon.png` | 휴대폰 홈 화면 아이콘. 회사 기호 |
| `/splash/*.png` | iOS 시작 화면. 첫 로딩의 로고와 크기 · 자리가 같다 |
| `/og-image.png` | 공유 링크 미리보기 (1200×630) |
| `/brand/easytem-logo-horizontal-color.svg` | 회사 로고(왼쪽 메뉴 · 로그인 · 휴대폰 상단) |
| `/brand/easytem-logo-horizontal-darkbg.svg`, `-mono-white.svg`, `/brand/easytem-symbol-square-*.svg` | 회사 로고 · 기호의 다른 판(문서용) |
| `/brand/gemini.svg` | 연결 대상 표시(내 AI 연결) |
| `/brand/agents/<에이전트>.svg` (8) | researcher · strategist · planner · hw_eng · fw_eng · me_eng · pmo_wbs · ppt_builder |
| `/brand/tracks/<트랙>.svg` (5) | integrated_poc · circuit_device · fw_algorithm · material_me · tech_patent_study |
| `/assets/rdax-tactile-assets-v1/` | 40px 이상으로 홀로 서는 3D 아이콘과 질감(ADR 042). 목록은 그 폴더의 `manifest.json` |

화면에서 쓰는 부품:

| 부품 | 쓰는 곳 |
|---|---|
| `components/icons/AxIcons.tsx` | 단추 · 메뉴 · 표의 아이콘 한 벌 |
| `components/AgentMark.tsx` (`AgentMark`, `KindMark`) | 줄 안의 에이전트 · 산출물 종류(20 ~ 40px) |
| `components/fx/AxMark.tsx` | AX 표시 |
| `components/fx/OpticalEmblems.tsx` | 조리개(코파일럿) · 프리즘(AI 초안) · 다이얼(기준) |
