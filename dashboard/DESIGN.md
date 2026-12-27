---
name: RD-AX
description: 뷰티디바이스 선행연구팀의 아이디어를 공학 산출물로 바꾸는 흰 실험대. 빛은 일하는 곳에만 켜진다.
colors:
  canvas: "#F5F8FA"
  sidebar: "#F0F4F7"
  surface: "#FFFFFF"
  surface-subtle: "#F2F5F8"
  surface-sunken: "#EFF2F6"
  surface-hover: "#EBEFF3"
  surface-press: "#E2E7EB"
  line: "#E0E5EA"
  line-strong: "#D2D8DF"
  line-control: "#848D97"
  ink-strong: "#111922"
  ink: "#262E39"
  ink-secondary: "#3B434E"
  ink-muted: "#5C646F"
  ink-subtle: "#646D78"
  ink-disabled: "#9FA5AD"
  teal-text: "#097C82"
  teal-deep: "#04666B"
  teal-graphic: "#0C959C"
  teal-light: "#01B2BA"
  teal-wash: "#E5F8F9"
  teal-mist: "#F2FBFC"
  leaf-text: "#417429"
  leaf-light: "#74B955"
  leaf-wash: "#ECFAE7"
  amber-text: "#7E4F02"
  amber-graphic: "#BB7704"
  amber-light: "#F59E0A"
  amber-wash: "#FFF5EA"
  coral-text: "#AF302A"
  coral-graphic: "#D03D35"
  coral-light: "#E94F45"
  coral-wash: "#FFF2F0"
  personal-blue: "#265BC5"
  personal-graphic: "#447BE4"
  personal-wash: "#F1F6FE"
  lead-navy: "#211554"
  lead-wash: "#F3F1FA"
typography:
  page-title:
    fontFamily: "Pretendard Variable, Pretendard, system-ui, sans-serif"
    fontSize: "1.6rem"
    fontWeight: 700
    lineHeight: 1.35
    letterSpacing: "-0.01em"
  section-title:
    fontFamily: "Pretendard Variable, Pretendard, system-ui, sans-serif"
    fontSize: "1.3333rem"
    fontWeight: 650
    lineHeight: 1.4
    letterSpacing: "-0.005em"
  card-title:
    fontFamily: "Pretendard Variable, Pretendard, system-ui, sans-serif"
    fontSize: "1.1333rem"
    fontWeight: 600
    lineHeight: 1.45
  body:
    fontFamily: "Pretendard Variable, Pretendard, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.65
  body-sub:
    fontFamily: "Pretendard Variable, Pretendard, system-ui, sans-serif"
    fontSize: "0.9333rem"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "Pretendard Variable, Pretendard, system-ui, sans-serif"
    fontSize: "0.8667rem"
    fontWeight: 500
    lineHeight: 1.5
    letterSpacing: "0em"
  kpi:
    fontFamily: "Pretendard Variable, Pretendard, system-ui, sans-serif"
    fontSize: "2rem"
    fontWeight: 650
    lineHeight: 1.1
    letterSpacing: "-0.01em"
    fontFeature: "\"tnum\" 1"
  meta:
    fontFamily: "Pretendard Variable, Pretendard, system-ui, sans-serif"
    fontSize: "0.8rem"
    fontWeight: 500
    lineHeight: 1.4
  code:
    fontFamily: "JetBrains Mono, ui-monospace, Consolas, monospace"
    fontSize: "0.9333rem"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  section: "16px"
  card: "12px"
  track: "10px"
  control: "8px"
  thumb: "7px"
  chip: "6px"
  mark: "2px"
  round: "999px"
spacing:
  unit: "4px"
  panel: "20px"
  panel-mobile: "16px"
  gap: "16px"
  page-x: "28px"
  page-x-mobile: "16px"
components:
  button-primary:
    backgroundColor: "{colors.teal-text}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    typography: "{typography.body-sub}"
    height: "36px"
    padding: "0 14px"
  button-primary-hover:
    backgroundColor: "{colors.teal-deep}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "36px"
    padding: "0 14px"
  button-secondary-hover:
    backgroundColor: "{colors.surface-subtle}"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.control}"
    height: "36px"
    padding: "0 10px"
  button-danger:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.coral-text}"
    rounded: "{rounded.control}"
    height: "36px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "38px"
    padding: "0 12px"
  panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.section}"
    padding: "{spacing.panel}"
  card:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.card}"
    padding: "16px"
  segmented-track:
    backgroundColor: "{colors.surface-sunken}"
    rounded: "10px"
    padding: "3px"
  segmented-selected:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-strong}"
    rounded: "7px"
    height: "32px"
  chip-ok:
    backgroundColor: "{colors.teal-wash}"
    textColor: "{colors.teal-deep}"
    rounded: "{rounded.chip}"
  chip-run:
    backgroundColor: "{colors.leaf-wash}"
    textColor: "{colors.leaf-text}"
    rounded: "{rounded.chip}"
  chip-warn:
    backgroundColor: "{colors.amber-wash}"
    textColor: "{colors.amber-text}"
    rounded: "{rounded.chip}"
  chip-danger:
    backgroundColor: "{colors.coral-wash}"
    textColor: "{colors.coral-text}"
    rounded: "{rounded.chip}"
  chip-personal:
    backgroundColor: "{colors.personal-wash}"
    textColor: "{colors.personal-blue}"
    rounded: "{rounded.chip}"
  chip-lead:
    backgroundColor: "{colors.lead-wash}"
    textColor: "{colors.lead-navy}"
    rounded: "{rounded.chip}"
  sidebar-item-active:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.control}"
---

<!-- 4.12.1 (ADR 041): 디자인 기준 원본. 값의 원본은 src/styles/design-tokens.css. 이 파일을 dashboard/ 에 두는 이유는 impeccable detect 가 검사 파일에서 위로 올라가며 DESIGN.md 를 찾다가 package.json 이 있는 폴더에서 멈추기 때문이다.
     출처: docs/PLAN_LIGHT_REDESIGN_2026-12-20.md 4 ~ 9장. 그림자 · 움직임 · 유리 값은 이 형식의 frontmatter 에 넣을 수 없어 본문과 토큰 파일에 둔다. -->

## Overview

**Creative North Star: Optical Bench — 빛을 다루는 흰 실험대.**

흰 실험대 위에서 빛이 일한다. 바탕은 조용하고 정확하다. 청록 빛은 지금 일이 일어나는 곳에만 켜진다. 사람이 판단할 것은 글자와 배치로 앞에 나오고, 장식은 뒤로 빠진다.

RD-AX는 하루 종일 켜 두는 업무 도구다. 사용자는 뷰티디바이스 선행연구팀 팀장과 팀원이고, 회로 · 기구 · 펌웨어 산출물과 일정을 본다. 화면은 실험실 장비의 표시창처럼 읽혀야 한다. 소비자 앱의 화려함이나 「AI 제품」 느낌(보라 그라데이션, 네온 번짐)은 쓰지 않는다.

대담함은 한 곳에만 둔다: **현황 홈 첫 패널의 스튜디오 조명**과 **AI 지시 입력의 가장자리 빛**. 나머지 화면은 그 빛을 아껴 쓴다.

일곱 원칙:

1. 바탕은 조용히. 페이지 바탕은 `canvas` 한 색, 패널은 흰색 + 1px 선 + 가장 얕은 그림자.
2. 청록은 한 가지, 단계마다 역할. `teal-light`(#01B2BA)는 빛 전용, `teal-graphic`은 아이콘 · 초점 · 차트, `teal-text`는 글자와 주 단추.
3. 빛은 상태다. 쓸기 선과 테두리 광선은 실제 실행 중인 AI에만 켠다.
4. 유리는 떠 있는 것에만.
5. 깊이는 위에서 오는 빛. 그림자는 아래로, 잉크색, 작게.
6. 위계는 글자로. 크기 · 굵기 · 글자색으로 나누고 장식 머리글을 쓰지 않는다.
7. 움직임은 피드백. 자주 쓰는 동작은 움직이지 않거나 150ms 이하.

## Colors

중립은 차가운 슬레이트(H≈250)다. 크림 · 베이지는 쓰지 않는다. 글자는 한 가지 근흑 잉크(`ink-strong` #111922)에서 다섯 단계로 내려가며 순수한 검정은 쓰지 않는다.

- **표면 단계:** `canvas`(페이지) → `sidebar` → `surface`(패널 · 카드, 흰색) → `surface-subtle`(카드 안 묶음) → `surface-sunken`(우물 · 트랙). hover는 `surface-hover`, 누름은 `surface-press`.
- **선:** `line`은 장식 구분선(1.27:1), `line-strong`은 표 머리 아래와 보조 단추, `line-control`은 입력 · 선택 테두리(3:1 이상, WCAG 1.4.11).
- **청록 EASYTEM Teal:** 브랜드 원색 #01B2BA는 흰 바탕에서 2.6:1이라 글자 · 정보 경계에 쓰지 않는다. 글자와 주 단추 채움은 `teal-text` #097C82(흰 대비 4.98), 옅은 청록 바탕 위 글자는 `teal-deep`.
- **상태:** 정상 `teal`, 실행 중 `leaf`, 병목 · 지연 `amber`, 오류 `coral`, 내 AI(개인 구독) `personal-blue`. 각각 글자 · 그래픽 · 빛 · 옅은 바탕 네 단계가 있다. 상태는 색만으로 전달하지 않는다(아이콘 + 글자). 실행 초록과 병목 호박은 적록 색각 이상에서 거의 같아 보인다.
- **팀장 남색 `lead-navy`:** 과제 계획의 팀장 의견 칩에만 쓴다.
- **차트:** 공급자 3색 #257DE0 · #F47230 · #00B894, 팀 #0C959C, 개인 #265BC5. 주황 · 초록은 대비가 낮아 범례 · 직접 표기 · 표로 보기를 함께 둔다.

## Typography

Pretendard Variable 한 가족. 코드 · ID · 파일 이름만 JetBrains Mono. 기준 15px(큰 글자 모드 17px), 모두 rem.

| 역할 | 크기 | 쓰는 곳 |
|---|---|---|
| page-title | 24px 700 | 페이지 제목 하나 |
| section-title | 20px 650 | 구역 · 모달 제목 |
| card-title | 17px 600 | 카드 제목 |
| body | 15px 400, 줄 높이 1.65 | 본문 |
| body-sub | 14px | 표 본문, 단추 |
| label | 13px 500, 자간 0 | 표 머리, 메타 줄, 묶음 라벨 |
| kpi | 30px 650 tabular-nums | 핵심 수치 |
| meta | 12px | 개수 배지 · 단축키만 |

한 화면의 제목은 세 단계까지. 문장 · 라벨은 13px 이상. 한국어 줄바꿈은 `word-break: keep-all`.

## Layout

4px 단위. 패널 안 여백 20px(모바일 16), 카드 사이 16 · 20px, 페이지 좌우 28px(모바일 16). 사이드바 + 본문 두 단. 카드 안의 카드 안의 카드는 만들지 않는다. 같은 모양 카드 세 장을 나란히 놓은 안내 칸 대신 목록이나 표를 쓴다. 큰 글자 모드와 200% 확대에서 가로 넘침이 없어야 한다.

## Elevation & Depth

빛은 위에서 온다. 그림자는 언제나 아래로 떨어지는 잉크색(17 25 34)이다.

- e1 패널 · 카드(휴식), e2 hover 카드 · 메뉴, e3 팝오버 · 토스트 · 떠 있는 버튼, e4 모달 · 시트 · 서랍.
- 유리(흰색 72% / 86%, blur 20 / 28px, saturate 180%)는 떠 있는 층에만: 스크롤된 상단 바, 모바일 하단 메뉴, 시트, 팝오버, 명령창 · 코파일럿, 토스트. 투명도 줄이기 설정이면 불투명.

빛 예산(한 화면):

| 장치 | 어디에 | 최대 |
|---|---|---|
| 스튜디오 조명 | 현황 홈 첫 패널 안, 로그인 | 1 |
| 가장자리 빛 | AI 지시 입력(초점 · 응답 중) | 1 |
| 포인터 광원 | 눌러서 이동하는 조작 카드 | 한 종류 |
| 쓸기 선 | 실제 실행 중인 AI 작업 줄 | 실행 수만큼 |
| 테두리 광선 | 실행 중 작업을 묶은 카드 | 1 |
| LED | 상태 점(정적 고리) | 제한 없음 |

## Shapes

동심원 반경: 구역 16 · 카드 12 · 컨트롤 8 · 칩 6. 바깥 반경 = 안쪽 반경 + 여백. 아이콘은 18px 선 1.75. 그림자를 쓰는 면은 강제 색 모드에서도 경계가 보이도록 투명 1px 테두리를 둔다.

## Components

- **단추:** 한 화면에 채운 주 단추 하나(`button-primary`). 나머지는 `button-secondary` · `button-quiet`. 누르면 `scale(.97)` 160ms. 그라데이션 · 글로우 없음. 초점 고리 2px `teal-graphic` + 간격 2px.
- **입력:** 테두리 `line-control`, 초점 시 테두리 `teal-text` + 3px 옅은 청록 고리.
- **분할 선택:** 「보기를 바꾸는」 선택. 우물 트랙 위 흰 알약(raised-pill 그림자). 「다른 내용으로 가는」 선택은 밑줄 탭.
- **칩:** 옅은 바탕 + 진한 글자 + 아이콘. 개수 배지는 12px tabular-nums.
- **표:** 머리 `label` `ink-subtle`, 머리 아래 `line-strong`, 행 hover `surface-hover`, 숫자는 오른쪽 정렬 tabular-nums.
- **진행 막대:** 칸 사이 2px 간격, 현재 칸 12px, 막힌 칸은 45° 빗금. 등장 애니메이션 없음.
- **코파일럿 · 명령창:** 두꺼운 유리, 입력에 가장자리 빛.
- **코파일럿 자리(4.19.0):** 모바일은 상단 단추, PC는 오른쪽 아래. 고정은 본문 640px 이상이 남을 때만. 상세창과 오른쪽 자리를 번갈아 쓴다. 응답 중 움직임은 답변 옆 조리개 하나.
- **추천 · 예시 단추:** 입력창을 채우기만 한다. 전송은 사용자가 누른다.
- **밑줄 탭 · 사이드바 표시:** 선택 표시는 묶음마다 하나. 가까운 항목끼리만 `--dur-tab`으로 미끄러지고 먼 항목은 새 자리에서 나타난다.
- **첫 화면 목록:** 채운 단추는 첫 행 하나. 새 소식은 읽던 순서를 바꾸지 않고 건수 단추로 알린다.
- **누름과 경계:** 줄어드는 것은 판뿐이고 누르는 영역은 그대로다. 초점 · 경계 테두리는 한 겹.
- **사람(4.29.0):** 동그란 얼굴 자리(이름 두 글자) + 이름. 나는 짙은 바탕, AI는 둥근 네모 「AI」, 접속 중은 초록 점. 「누가」를 쓰는 자리는 `PersonTag` · `PersonAvatar`만 쓴다. 등록되지 않은 계정은 주의색 글자로 알린다.
- **과제 썸네일(4.29.0):** 과제가 나오는 자리는 `ProjectThumb`(이름과 함께면 `ProjectTag`)만 쓴다. 늘 정사각형, 올린 그림이 없으면 트랙 기본 그림. 그림은 장식이고 옆에 과제 이름을 쓴다.
- **바뀐 값(4.29.0):** 이전 값은 줄을 그어 옅게, 화살표, 새 값은 진하게. 긴 글은 지운 말에 줄, 새 말에 옅은 청록 바탕. 빨강 · 초록으로 나누지 않는다.

## Do's and Don'ts

**Do**
- 상태는 아이콘 + 글자로. LED 점만 쓸 때는 `aria-label`과 툴팁.
- hover는 색만 바꾼다. 누름은 짧게 줄어든다.
- 차트에는 범례 · 직접 표기 · 표로 보기를 둔다.
- 움직임 감소 설정이면 이동 · 크기 변화를 끄고 색 · 투명도만 남긴다.

**Don't**
- 보라 · 남보라 · 시안 포인트, 다색 그라데이션, 그라데이션 글자, 그라데이션 주 단추.
- 페이지 전체 배경 그림(메시 · 격자 · 노이즈 · 방사형 후광).
- 둥근 카드 한쪽만 굵은 색 선, 제목 옆 세로 막대.
- 제목 위 작은 머리글, 대문자 · 넓은 자간 라벨, 고정폭 글꼴 라벨(코드 · ID · 파일 이름 제외).
- hover 때 떠오르기 · 확대 · 밝기 필터.
- 실행 중이 아닌데 깜빡이거나 도는 표시. 숫자 굴리기, 들어올 때 차례로 나타나기.
- #01B2BA 글자, #01B2BA 바탕 위 흰 글자.

**허용 예외(사람이 확인한 것, 요소에 `data-impeccable-ignore`와 사유 주석)**
- `radial-spotlight-glow`: 현황 홈 첫 패널의 스튜디오 조명(빛 예산 1).
- `repeating-stripes`: 달력 · 진행 막대의 병목 · 막힘 빗금(색각 이상 대비 무늬).
