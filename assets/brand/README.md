# EASYTEM 브랜드 에셋 (Platform 1.0.3 · 가독성 팩 1.6.1)

사용자가 2026-12-14에 제공한 `RD-AX_Design_Asset_Pack`을 정리한 폴더다. 명세는 [RD-AX_ASSET_SPEC.md](RD-AX_ASSET_SPEC.md), 토큰은 [design-tokens.json](design-tokens.json)과 `dashboard/src/styles/design-tokens.css`.

| 위치 | 내용 |
|---|---|
| `source/` | 원본 로고: 가로형(컬러·다크 배경·흰 단색 SVG, 원본 PNG), 정사각 심볼(컬러·다크 배경·흰 단색 SVG, 1024 PNG) |
| `connect/app.ico` | Connect 실행 파일·바로가기 아이콘 (16·24·32·48·64·256, PNG 내장 ICO) |
| `connect/tray/tray-<connected|working|attention|disconnected>-<light|dark>.ico` | 트레이 4상태 × 작업 표시줄 밝은·어두운 테마 (16·20·24·32). `preview/`는 확인용 32px PNG |
| `connect/toast-48.png`, `toast-96.png` | Windows 알림 아이콘 |
| `connect/installer-side-164x314.(bmp|png)`, `installer-header-150x57.(bmp|png)` | 설치기 이미지 (NSIS·Inno 기본 크기, 24bit BMP) |
| `slack-bot-512.png` | Slack 봇 프로필 이미지 (Slack 앱 설정 > Basic Information > App icon에 직접 올림) |
| `icons/tracks/track-*.svg` (5) · `icons/roles/role-*.svg` (4) | 가독성 팩(2026-12-14): 과제 트랙·직군 아이콘. 24×24, currentColor, 선 1.5px. 화면에서는 `dashboard/src/components/Glyphs.tsx`(TrackIcon·RoleIcon)로 쓴다 |
| `illustrations/guide/guide-*.svg` (6) | 가독성 팩: 첫 사용 안내 일러스트 320×200. 화면에서는 `GuideArt.tsx` (선 그리기 진입 효과) |
| `backgrounds/auth-bg.(webp|png)` | 가독성 팩: 로그인·가입 배경 2560×1440, 왼쪽 60% 비움. 배포본은 `dashboard/public/brand/`, CSS 클래스 `.auth-bg` |

대시보드 쪽 결과물(파비콘, PWA·Apple 아이콘, OG 이미지, iOS 시작 화면, `brand/*.svg`)은 `dashboard/public/`에 있다.

## 다시 만들기

로고가 바뀔 때만 실행한다. 저장소 루트에서:

```text
npx -y -p playwright@1 node scripts/brand/build_brand_assets.mjs
```

Chromium이 없으면 `npx playwright install chromium`을 먼저 실행한다. 그다음 dashboard에서 `npm run build`로 dist를 갱신한다.

## 알려진 한계

- 트랙 아이콘 중 회로·펌웨어, 직군 아이콘 중 기구·기획은 16px·1배율(Windows 배율 100%)에서 선이 붙어 보인다. 화면에서는 표 18px, 태그 16px 이상으로만 쓴다.

- 심볼이 가로로 긴 형태라 16px(파비콘·트레이)에서는 요소가 2~3px이 된다. 작은 크기 전용 단순화 마크가 필요하면 사용자 결정이 필요하다.
- 트레이 '확인 필요'(Coral) 점은 심볼의 빨간 원과 색이 같아 16px에서 구분이 약할 수 있다. 실제 Windows 작업 표시줄에서 확인한다.
- 코드 서명 인증서는 2026-12-14 사용자 결정으로 구매 보류(설치 시 Windows "알 수 없는 게시자" 경고가 남는다. 정식 배포 판단 때 다시 정한다).
