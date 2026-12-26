# 브랜드 에셋 (회사 로고 · AX 표시 · 아이콘)

2026-12-14에 사용자가 제공한 `RD-AX_Design_Asset_Pack`(회사 로고와 Connect 그림)과, Platform 4.30.0에서 만든 AX 표시 · 아이콘을 정리한 폴더다. 처음 받은 명세는 [RD-AX_ASSET_SPEC.md](RD-AX_ASSET_SPEC.md)이며 어두운 화면을 기준으로 쓴 기록이다. 지금 화면의 기준은 [dashboard/DESIGN.md](../../dashboard/DESIGN.md)와 `dashboard/src/styles/design-tokens.css`를 따른다.

| 위치 | 내용 |
|---|---|
| `source/` | 회사 로고 원본: 가로형(컬러 · 어두운 바탕 · 흰 단색 SVG, 원본 PNG), 정사각 기호(컬러 · 어두운 바탕 · 흰 단색 SVG, 1024 PNG). **고치지 않는다** |
| `ax/` | AX 표시 5종(아래 「AX 표시」) |
| `connect/app.ico` | Connect 실행 파일 · 바로가기 아이콘 (16 · 24 · 32 · 48 · 64 · 256, PNG 내장 ICO) |
| `connect/tray/tray-<connected|working|attention|disconnected>-<light|dark>.ico` | 트레이 4상태 × 작업 표시줄 밝은 · 어두운 테마 (16 · 20 · 24 · 32). `preview/`는 확인용 32px PNG |
| `connect/toast-48.png`, `toast-96.png` | Windows 알림 아이콘 |
| `connect/installer-side-164x314.(bmp|png)`, `installer-header-150x57.(bmp|png)` | 설치기 이미지 (NSIS · Inno 기본 크기, 24bit BMP) |
| `slack-bot-512.png` | Slack 봇 프로필 이미지 (Slack 앱 설정 > Basic Information > App icon에 직접 올림) |
| `icons/`, `illustrations/guide/`, `backgrounds/` | 1.6.1 가독성 팩의 원본 기록. **화면에서는 더 쓰지 않는다**(4.30.0 부터 아이콘은 `AxIcons.tsx`, 안내 그림은 `GuideArt.tsx` · `EmptyArt.tsx`) |

대시보드 쪽 결과물(브라우저 탭 아이콘, 홈 화면 아이콘, 공유 미리보기, iOS 시작 화면, 에이전트 · 트랙 표시)은 `dashboard/public/`에 있다. 목록은 [ASSET_CATALOG.md](../../dashboard/public/brand/ASSET_CATALOG.md).

## 어떤 표시를 어디에 쓰나

회사 로고와 AX 표시는 하는 일이 다르다. 회사 로고는 "누가 만든 곳인가", AX 표시는 "AX가 한 일 · AX의 화면"을 뜻한다.

| 자리 | 표시 |
|---|---|
| 왼쪽 메뉴 맨 위 · 로그인 · 첫 로딩 · 시작 화면 · 공유 미리보기 | 회사 가로 로고 |
| 휴대폰 홈 화면 아이콘(60px 이상) | 회사 정사각 기호 |
| 브라우저 탭(16 ~ 32px) | AX 판. 회사 기호는 옆으로 길어 16px 에서 2 ~ 3px 짜리 점 다섯 개로 뭉개진다 |
| 왼쪽 메뉴 「선행연구팀 AX」 · AX가 만든 산출물과 이력의 작성자 자리 | AX 판 또는 AX 표시 |

## AX 표시

`Λ`와 `X`가 획 하나를 함께 쓰고, 획이 만나는 자리에 빛나는 점이 하나 놓인다. 여러 사람과 AI의 일이 한 점에서 만나 확인된다는 뜻이다. 화면 전체가 지키는 "구조는 선, 지금 볼 곳은 광점 하나"와 같은 규칙이다.

| 파일 | 쓰는 곳 |
|---|---|
| `ax/ax-mark.svg` | 25px 이상, 밝은 바탕 |
| `ax/ax-mark-small.svg` | 24px 이하. 획이 굵고 팔이 짧은 별도 그림이다. 큰 그림을 줄여 쓰지 않는다 |
| `ax/ax-mark-mono.svg` | 한 색만 쓸 수 있는 곳(인쇄 · 각인) |
| `ax/ax-mark-reverse.svg` | 어두운 바탕 |
| `ax/ax-plate.svg` | 청록 판이 필요한 곳(프로필 그림 · 바로가기) |

- 둘레에 광점 지름만큼(표시 폭의 1/5) 비워 둔다. 가장 작은 크기는 16px이다.
- 획 색은 잉크 `#111922`, 흰색, 또는 놓인 글자의 색만 쓴다. 광점만 청록이다. 그라데이션 · 그림자 · 기울이기 · 외곽선을 더하지 않는다.
- 회사 로고와 나란히 놓을 때는 회사 로고가 먼저(위 또는 왼쪽)이고 더 크다. 두 표시를 한 그림으로 합치지 않는다.
- 조리개 그림은 코파일럿이 답하는 자리, 프리즘은 AI가 초안을 만드는 자리에만 쓴다. AX 표시로 대신하지 않는다.

## 다시 만들기

로고나 아이콘이 바뀔 때만 실행한다. `dashboard`에서 `npm ci`를 마친 뒤 저장소 루트에서:

```text
npx -y -p playwright@1 node scripts/brand/build_brand_assets.mjs --only marks,dashboard
```

`--only`를 빼면 Connect · Slack 그림까지 모두 만든다. AX 표시와 에이전트 · 트랙 표시는 화면이 쓰는 부품(`AxMark.tsx`, `AxIcons.tsx`)을 그대로 그려 파일로 만들기 때문에 화면과 어긋나지 않는다. Chromium이 없으면 `npx playwright install chromium`을 먼저 실행한다. 그다음 dashboard에서 `npm run build`로 dist를 갱신한다.

## 알려진 한계

- 트레이 아이콘(16px)은 회사 기호를 그대로 쓴다. '확인 필요'(Coral) 점은 기호의 빨간 원과 색이 같아 구분이 약할 수 있다. 실제 Windows 작업 표시줄에서 확인한다.
- 이미 홈 화면에 추가한 휴대폰은 예전 검은 아이콘과 시작 화면을 계속 보여 줄 수 있다. 지우고 다시 추가하면 바뀐다.
- iOS 시작 화면의 로고 자리는 기종별 상태 표시줄 높이로 계산한 값이다. 실제 기기에서 확인한다.
- 코드 서명 인증서는 2026-12-14 사용자 결정으로 구매 보류(설치 시 Windows "알 수 없는 게시자" 경고가 남는다. 정식 배포 판단 때 다시 정한다).
