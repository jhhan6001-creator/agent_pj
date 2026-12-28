---
name: RD-AX
description: 뷰티디바이스 선행연구팀의 아이디어를 공학 산출물로 바꾸는 흰 실험대. 구조는 선, 지금 볼 곳은 빛점 하나.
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
    rounded: "{rounded.track}"
    padding: "3px"
  segmented-selected:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink-strong}"
    rounded: "{rounded.thumb}"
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

<!-- 디자인 기준 원본(4.12.1 ADR 041, 4.30.0 ADR 050). 값의 원본은 src/styles/design-tokens.css. 이 파일을 dashboard/ 에 두는 이유는 impeccable detect 가 검사 파일에서 위로 올라가며 DESIGN.md 를 찾다가 package.json 이 있는 폴더에서 멈추기 때문이다.
     글자 크기 · 모서리 · 색은 위 머리말에 적힌 값만 쓴다(tests/test_platform_4300_rules.py 가 견준다). 그림자 · 움직임 · 유리 값은 머리말 형식에 넣을 수 없어 토큰 파일에 둔다. -->

## Overview

**Creative North Star: Optical Bench — 빛을 다루는 흰 실험대.**

흰 실험대 위에서 빛이 일한다. 구조는 가는 선이 만들고, 지금 볼 곳에만 빛점 하나가 켜진다. 사람이 판단할 것은 글자와 배치로 앞에 나오고, 장식은 뒤로 빠진다.

RD-AX는 하루 종일 켜 두는 업무 도구다. 사용자는 뷰티디바이스 선행연구팀 팀장과 팀원이고, 회로 · 기구 · 펌웨어 산출물과 일정을 본다. 화면은 실험실 장비의 표시창처럼 읽혀야 한다. 소비자 앱의 화려함이나 「AI 제품」 느낌(보라 그라데이션, 네온 번짐)은 쓰지 않는다.

**광점 하나.** 화면 전체를 묶는 한 가지 규칙이다. 무엇을 새로 그리든 먼저 「이 화면의 빛점은 어디인가」를 정한다.

| 어디 | 빛점 |
|---|---|
| 아이콘 | 선으로 그린 모양 안에 채운 점 하나. 쉴 때는 글자색이고, 고르거나 누르면 청록으로 켜진다 |
| 화면 | 눈에 띄는 표현 하나와 채운 단추 하나 |
| 진행 | 계기판에서 지금 단계 한 곳 |
| 빈 화면 그림 | 청록 점은 다음 일이 시작되는 곳, 붉은 점은 멈춘 까닭 |
| AX 표시 | X의 획이 만나는 자리 |
| 움직임 | 반응하는 것은 이 점이고 나머지 선은 가만히 있다 |

여덟 원칙:

1. **바탕은 조용히.** 페이지 바탕은 `canvas` 한 색, 판은 흰색 · 1px 선 · 가장 얕은 그림자.
2. **덜어 낸다.** 같은 사실을 두 번 적지 않는다. 뜻을 더하지 않는 이름표 · 아이콘 · 상자는 지운다. 칸을 나누는 일은 상자보다 여백과 가는 선이 먼저다.
3. **뜻은 하나씩.** 상태 하나에 이름 하나, 모양 하나, 색 하나. 색은 사람이 할 일이 있을 때만 켜진다.
4. **빛은 일하는 곳에만.** 쓸기 선과 도는 표시는 AI가 정말 일하는 동안에만 켠다.
5. **유리는 떠 있는 것에만.**
6. **깊이는 위에서 오는 빛.** 그림자는 아래로, 잉크색, 작게.
7. **위계는 글자로.** 크기 · 굵기 · 글자색으로 나누고 장식 머리글을 쓰지 않는다.
8. **움직임은 대답이다.** 누른 것 · 바뀐 곳 · 끝난 일만 반응한다. 자주 쓰는 동작은 움직이지 않거나 150ms 이하다. 자세한 값은 [docs/UI_MOTION.md](../docs/UI_MOTION.md).

## Colors

중립은 차가운 슬레이트(H≈250)다. 크림 · 베이지는 쓰지 않는다. 글자는 한 가지 근흑 잉크(`ink-strong` #111922)에서 다섯 단계로 내려가며 순수한 검정은 쓰지 않는다.

- **표면 단계:** `canvas`(페이지) → `sidebar` → `surface`(판, 흰색) → `surface-subtle`(판 안 묶음) → `surface-sunken`(우물 · 트랙). 손을 대면 `surface-hover`, 누르면 `surface-press`.
- **선:** `line`은 장식 구분선, `line-strong`은 표 머리 아래와 보조 단추, `line-control`은 입력 · 선택 테두리(3:1 이상, WCAG 1.4.11).
- **청록 EASYTEM Teal:** 브랜드 원색 #01B2BA는 흰 바탕에서 2.6:1이라 빛에만 쓴다. `teal-graphic`은 아이콘 · 초점 · 차트, `teal-text`(흰 바탕 4.98)는 글자와 주 단추 채움이다.
- **어두운 바닥 위의 청록 글자는 한 단계 진하게.** `teal-text`는 `surface-hover` 위에서 4.31, 사이드바에서 4.2로 떨어진다. 손을 댄 줄 · 조용한 단추 · 사이드바의 AI 칸은 `--c-accent`를 `teal-deep`으로 바꿔 쓴다(`instruments.css` 6절). 사이드바 글자는 `ink-muted`보다 옅게 쓰지 않는다.
- **팀장 남색 `lead-navy`:** 팀장이라는 사실을 알리는 칩과 과제 계획의 팀장 의견에만 쓴다.
- **차트:** 공급자 3색 #257DE0 · #F47230 · #00B894, 팀 #0C959C, 개인 #265BC5. 주황 · 초록은 대비가 낮아 범례 · 직접 표기 · 표로 보기를 함께 둔다.

**상태의 뜻.** 어느 화면에서나 같다. 모양과 글자가 먼저이고 색은 그다음이라 색을 구분하지 못해도 읽힌다.

| 표시 | 뜻 | 쓰는 말 |
|---|---|---|
| ■ 붉은색 `coral` | 사람이 풀기 전에는 멈춰 있다. 날이 지났다. 긴급업무 | 승인 대기 · 답변 대기 · 실행 멈춤 · 실패 · 막힘 · 기준 초과 · 2일 지남 |
| ▲ 호박색 `amber` | 고치면서 계속 갈 수 있다 | 보완 필요 · 오늘 마감 · 출처 미확인 · 조율 중 · 다시 로그인 필요 · 불러오지 못함 |
| ◆ 초록 `leaf` | 지금 AI가 일한다 | 작업 중 · 검토 중 |
| ● 청록 `teal` | 새로 왔거나 이어져 있다 | 확인 필요 · 새 의견 · 방금 바뀜 · 연결됨 |
| 표시 없음 | 정상 · 끝남 · 아직 시작 전 | 진행 중 · 완료 · 정상 · D-3 |
| 파랑 `personal-blue` | 상태가 아니라 주체. 내 구독으로 도는 내 AI | 내 AI |

- 병목은 서버가 급하다고 판정했을 때(`alert === "red"`)만 ■이고 나머지는 ▲이다.
- 모르는 것은 쓰지 않는다. 확인하지 못한 값을 정상이나 0으로 적지 않는다.
- 과제 상태는 `lib/homeSignals.ts`, 공학 탭과 실행 기록은 `lib/bench.ts`의 `say`, 승인 · 답변 대기는 `lib/gate.ts` 한 곳에서 온다.
- 근거 등급은 상태가 아니라 순서다. 색 대신 채운 칸 수로 보인다(`GradeMark`).

## Typography

Pretendard Variable 한 가족. 코드 · ID · 파일 이름만 JetBrains Mono. 기준 15px(큰 글자 17px), 모두 rem. **크기는 여덟 가지뿐이고** 휴대폰도 같은 크기를 쓴다.

| 역할 | 크기 | 쓰는 곳 |
|---|---|---|
| kpi | 30px 650 | 판 하나의 대표 수치. 한 판에 하나 |
| page-title | 24px 700 | 페이지 제목 하나, 숫자 띠의 수 |
| section-title | 20px 650 | 구역 · 창 제목, 과제 이름, 읽는 칸의 수치 |
| card-title | 17px 600 | 카드 제목, 크게 적는 상태와 날짜 |
| body | 15px 400, 줄 높이 1.65 | 본문, 목록 줄의 제목 |
| body-sub | 14px | 표 본문, 단추, 줄의 설명 |
| label | 13px 500, 자간 0 | 표 머리, 이름표, 때와 사람 |
| meta | 12px | 건수 배지 · 단축키만 |

- 한 화면의 제목은 세 단계까지. 문장과 이름표는 13px 이상.
- 4.53.0: 13px(`t5` · `aux`)은 날짜 · 출처 · 건수 · 사람 같은 단어형 정보에만 쓴다. 문장으로 된 설명(`<p>`)은 14px(`t4-sub`) 이상이다.
- 크게 홀로 선 수는 비례폭, 위아래로 견주는 열만 고정폭(`tabular-nums`).
- 입력칸은 휴대폰에서 16px(iOS가 화면을 확대하지 않는 크기). 라이브 오피스 그림 속 글자는 예외다.
- **줄이 바뀌는 자리.** 낱말 안에서 꺾지 않는다(`word-break: keep-all`). 수와 단위, 가운뎃점과 앞말은 한 덩어리다(`lib/text.ts`의 `knit`).
- **자르지 않는 것.** 과제 이름 · 일정 이름 · 메일 주소 · 꼭 알아야 할 사실은 줄을 바꿔서라도 다 보인다. 몇 글자만 남을 미리보기라면 자르지 말고 숨긴다.

## Layout

4px 단위. 판 안 여백 20px(모바일 16), 판 사이 16 · 20px, 페이지 좌우 28px(모바일 16).

- **페이지 틀은 하나.** 제목, 설명 한 줄, 오른쪽 위에 그 화면 전체에 대한 단추. 과제 전체에 대한 일(결과 가져오기 · 함께 보는 사람)도 과제 화면의 오른쪽 위에 선다.
- **구역 머리**(`.sec-h`)는 제목 · 건수 · 오른쪽 일. 아이콘과 머리글을 붙이지 않는다.
- **판 안은 줄로 채운다.** 상자 안에 상자를 또 두르지 않고 가는 선으로 나눈다. 같은 모양 카드 세 장을 나란히 놓은 안내 칸 대신 목록이나 표를 쓴다.
- **색인과 읽는 칸.** 고를 것이 많은 화면은 왼쪽에서 고르고 오른쪽에서 읽는다(산출물 · 설계 기준 · 레퍼런스 과제). 설정은 그 줄에서 펼친다(`Fold`).
- **왼쪽은 정해진 것, 오른쪽은 그것을 만드는 것.** 개요서 옆의 과제 대화, 계획 옆의 의견, 목표 옆의 입력자료.
- **나란한 두 판은 높이를 맞춘다.** 여섯 줄이 넘으면 「나머지 n건 보기」.
- **접히는 기준은 창이 아니라 그 부품의 폭.** 표와 명단은 46rem 아래에서 줄로 바뀐다(`@container rows`). 구역 메뉴는 1200px부터 왼쪽 목록이고 그 아래에서는 탭이다. 768px 미만은 휴대폰 화면.
- **옆으로 넘치는 줄**은 가려진 쪽 끝이 흐려져 더 있음을 알린다(`useRowScroll`).
- **휴대폰.** 상자 안의 모든 줄은 제목과 같은 왼쪽 1rem에서 시작한다. 큰 제목이 보이는 동안 위 줄의 이름은 감춘다. 누르는 곳은 44px 이상.
- 320 · 390 · 768 · 960 · 1024 · 1280 · 1440px, 큰 글자, 200% 확대에서 가로 넘침이 없어야 한다.

## Elevation & Depth

빛은 위에서 온다. 그림자는 언제나 아래로 떨어지는 잉크색(17 25 34)이다.

- e1 판(휴식), e2 메뉴 · 끌려오는 것, e3 팝오버 · 토스트 · 떠 있는 단추, e4 창 · 시트 · 서랍.
- **판은 한 모양이다.** `.panel`과 `.card`가 같은 규칙을 쓴다: 반경 16, 흰 금속 바탕(`--metal-surface`), 위 가장자리의 빛, e1. 다른 판 안에 든 `.card`는 평평하다.
- **유리**(흰색 72% / 86%, blur 20 / 28px, saturate 180%)는 떠 있는 층에만: 스크롤된 상단 바, 모바일 하단 메뉴, 시트, 팝오버, 코파일럿, 토스트. 투명도 줄이기 설정이면 불투명하고 창 뒤 흐림도 끈다(`--scrim-blur`).
- 4.17.0의 구운 단추 · 카드 그림은 화면에서 쓰지 않는다. 그림 파일은 남아 있고, 분할 선택의 트랙만 그림을 쓴다.

빛 예산(한 화면):

| 장치 | 어디에 | 최대 |
|---|---|---|
| 스튜디오 조명 | 현황 홈 첫 판 안, 로그인 | 1 |
| 가장자리 빛 | AI에게 쓰는 칸(초점 · 응답 중) | 1 |
| 계기판의 빛점 | 지금 단계 | 계기판마다 1 |
| 쓸기 선 · 빛길 | 실제 실행 중인 AI 작업 | 실행 수만큼 |
| LED | 상태 점(정적 고리) | 제한 없음 |

## Shapes

- **반경은 여덟 값.** 구역 16 · 카드 12 · 트랙 10 · 컨트롤 8 · 손잡이 7 · 칩과 확인란 6 · 눈금과 막대 끝 2 · 둥근 것 999. 바깥 반경 = 안쪽 반경 + 여백(트랙 10 = 손잡이 7 + 여백 3). 값 대신 `var(--radius-*)`을 쓴다.
- **아이콘은 한 벌**(`components/icons/AxIcons.tsx`, 75종). 24 격자, 선 1.75, 둥근 끝, 빛점 하나. 같은 뜻은 어디서나 같은 그림이고 뜻과 그림의 짝은 `lib/workIcons.ts`에 있다. 승인 · 사람 · 돈 · 실패처럼 조용해야 하는 13종에는 빛점이 없다. 닫기 · 꺾쇠 · 도는 표시처럼 뜻이 굳은 기호는 lucide를 같은 굵기로 쓴다.
- **사람은 원, AX와 과제는 둥근 네모.** 모양만 보고 누가 한 일인지 안다.
- **입체 그림**(4.17.0)은 40px 이상으로 홀로 설 때만. 줄 안에서는 `AgentMark` · `KindMark`.
- 그림자를 쓰는 면은 강제 색 모드에서도 경계가 보이도록 투명 1px 테두리를 둔다. 바탕색으로만 알리던 「고른 것 · 켠 것 · 막대」는 시스템 색으로 다시 그린다(`instruments.css` 31절).

## Components

부품을 새로 만들기 전에 아래에서 찾는다. 같은 일을 하는 부품이 둘이 되면 시험이 막는다(`tests/test_platform_4300_rules.py`).

### 단추와 고르기

- **단추 세 단계:** 한 화면에 채운 주 단추 하나(`button-primary`), 나머지는 `button-secondary`(`.btn-ghost`)와 글자만 있는 `button-quiet`(`.btn-quiet`). 글자만 있는 단추는 글자가 옆 줄과 맞게 놓는다. 초점 고리 2px `teal-graphic` + 간격 2px.
- **누름은 한 가지 대답이다.** 단추 · 칩 · 카드 · 둥근 단추 · 휴대폰 아래 메뉴는 1px 내려앉고 크기는 그대로다. 탭 · 분할 선택 · 메뉴 링크 · 넓은 줄 · 글자 단추는 바탕색만 바뀐다. 누르는 영역은 줄지 않는다.
- **그 자리에서 답한다**(`ActionButton`). 하는 중 → 체크 → 제자리. 「복사됨 · 저장됨 · 갱신됨」. 토스트는 그 자리를 떠난 뒤에 끝난 일에만 쓴다.
- **고르기 넷:** 값 하나는 `SegChoice`, 같은 것을 다르게 보기는 `SegTabs`, 다른 내용으로 가기는 밑줄 탭 `PageTabs`, 구역 옮기기는 `SubNav`. 휴대폰에서 고를 것이 많으면 기본 `select`, 그림이 있는 두세 가지는 `.pick-cards`.
- **확인란 · 스위치 · 펼침 화살표**는 운영체제 모양 대신 단추와 같은 선과 모서리를 쓴다. 닫기는 `CloseButton` 하나.
- **되돌리기 어려운 일은 먼저 묻는다.** 가벼우면 한 번 더 누르기(`useArmed`), 무거우면 묻는 창(`lib/ask.ts`). 브라우저 기본 물음창은 쓰지 않는다.
- 추천 · 예시 단추는 입력창을 채우기만 한다. 보내는 것은 사람이 한다. 추천을 누르면 그것이 말하는 바로 그 자리가 열린다.

### 판과 줄

- 목록 줄(`ListRows` · `TaskRow` · `EvidenceTable`)은 그 자리에서 할 일 하나 또는 여는 표시 하나만 갖는다. 둘을 함께 두지 않는다.
- 끝낸 줄은 자리를 지킨다. 제목에 줄을 긋고 되돌리기를 그 자리에 둔다.
- 표: 머리 13px `ink-subtle`, 머리 아래 `line-strong`, 수는 오른쪽 정렬 고정폭. 손을 댄 줄은 어디서나 바탕만 `surface-hover`.
- 차례를 바꾸는 손잡이는 「순서 바꾸기」를 누른 동안에만 보인다.

### 진행: 계기판

- **과제 계기판**(`CourseView`): 과제 머리에 하나. 위는 몇 번째 · 무슨 단계 · 담당 · 마감 · 산출물, 아래는 단계 레일. 없는 단계를 그리지 않는다. 계획이 없으면 없다고 말한다.
- **작은 레일**(`SegmentedTrackBar`): 표와 카드 크기로 줄인 같은 그림.
- **할 일의 길**(`.trail`): 위에서 아래로 한 줄. 첫 화면의 할 일, 세로로 펼친 과제 계획, 실행 기록이 쓴다. 채운 단추는 첫 줄 하나이고, 새 소식은 읽던 순서를 바꾸지 않고 건수로 알린다.
- **빛길**(`LivePipeline` · `components/run/`): AI 실행 한 번. 단계마다 걸린 시간을 같은 눈금 위에 놓고, 멈춘 곳에 까닭을 적는다.
- **연결 길**(`ConnectRoute`): 내 PC에서 구독까지. 차례대로 하는 일은 `Steps`. 차례가 없는 목록에는 번호를 붙이지 않는다.
- **세는 눈금:** 눈금 하나가 하나다. 과제(`StatusBreakdown`), 근거(`EvidenceBench`), 할 일. 근거가 100건을 넘으면 눈금 하나가 몇 건인지 적는다.

### 숫자와 견주기

- **숫자 띠**(`StatStrip`)와 **읽는 칸의 수치**(`.figs`)는 같은 식으로 접힌다. 카드로 두르지 않는다. 읽지 못한 값은 0이 아니라 비워 둔다.
- 크기를 견줄 때는 **가로 막대 한 가지**(`Gauges.tsx`의 `Bars` · `Scale` · `Split` · `Gauge`). 한도는 `Meter`. 축은 하나, 말풍선은 `ChartTip` 하나, 표로 보기를 함께 둔다.
- 과제 목표는 값마다 단위가 달라도 목표선 하나에 맞춰 「기준의 몇 배」로 견준다(`lib/goals.ts`).
- 바뀐 값: 이전 값은 줄을 그어 옅게, 화살표, 새 값은 진하게. 긴 글은 지운 말에 줄, 새 말에 옅은 청록 바탕. 빨강 · 초록으로 나누지 않는다.

### 대화와 AI

- **여럿이 남기는 글은 줄이다.** 색 상자에 넣지 않는다. 지시와 답은 한 묶음이다. 혼자 보는 코파일럿은 내 말만 우묵한 칸에 두고 답은 상자 없이 놓는다.
- **AI에게 쓰는 칸:** 여러 줄은 `.ask-box`, 한 줄은 `.optical-bar`. Enter로 보내고 Shift+Enter로 줄을 바꾼다. 팀원에게 남기는 의견 칸은 빛 없는 보통 입력이다.
- **AI가 일하는 중**은 한 틀(`AiWorking` · `AiPulseBanner`). 누가, 무엇을, 얼마나 되었는지 적고 움직이는 것은 아래 선 하나다. 코파일럿이 답하는 동안 다른 AI 표시는 멈춘다.
- **AI가 한 일의 이름은 「AX」**와 AX 표시, 사람은 얼굴, 자동 작업은 톱니(`ActorAvatar`). 조리개는 코파일럿이 답하는 자리에만, 프리즘은 AI가 산출물을 쓰는 자리에만, 눈금판은 기준에만 쓴다.
- **엔진이 보낸 글을 그대로 찍지 않는다.** 단계 · 결과 · 실패는 `lib/aiActivity.ts`가 사람의 말로 바꾸고, 영어 오류는 「오류 원문」 아래로 접는다. 마크다운은 `Markdown.tsx` 하나가 그린다.
- **코파일럿 자리:** 모바일은 상단 단추, PC는 오른쪽 아래. 고정은 본문 640px 이상이 남을 때만. 상세창과 오른쪽 자리를 번갈아 쓴다.

### 창 · 시트 · 알림

- 창은 `SheetDialog` 하나이고 휴대폰에서는 아래 시트(`MobileBottomSheet`)가 된다. 시트의 고정된 아랫줄에는 누를 것만 둔다. 닫으면 누른 자리로 초점이 돌아간다. 시트 위에 연 것도 시트이고, Esc와 닫기는 맨 위의 것 하나만 닫는다.
- 오른쪽 상세는 `AdaptiveInspector`, 단추 옆 작은 판은 `AnchoredPopover`.
- 기다림과 알림은 한 줄(`.dlg-wait`): 상태 말 · 까닭 · 할 수 있는 일 하나.

### 불러오기 · 빈 화면 · 실패

- 읽는 동안은 줄 모양 자리표시(`SkeletonRows`). 읽지 못하면 까닭과 「다시 불러오기」(`LoadState`). 보던 내용이 있으면 지우지 않고 위에 한 줄만 알린다(`NotFresh`).
- 읽지 못한 것을 「없습니다」 · 「0건」 · 「연결 전」이라고 하지 않는다.
- 권한이 없어 못 보는 것은 오류가 아니라 잠긴 그림으로 보인다. 그림 파일을 못 읽으면 깨진 표시 대신 이름을 보인다(`FileImage`).
- 빈 화면은 그 사람이 할 수 있는 일만 권한다. 할 수 없으면 누가 할 수 있는지 말한다.

### 사람 · 과제 · 날짜

- **사람**(`People.tsx`만): 동그란 얼굴 자리(이름 두 글자) + 이름. 나는 짙은 바탕, 접속 중은 초록 점. 사람이 정해지지 않은 직군은 `RoleTag`. 등록되지 않은 계정은 호박색 글자.
- **과제**(`ProjectThumb.tsx`만): 늘 정사각형 그림 + 이름. 올린 그림이 없으면 트랙 그림. 그림은 장식이고 이름이 뜻을 말한다. 코드는 과제 머리 · 사이드바 말풍선 · 정식 등록 창에만 적는다.
- **날짜**(`lib/dates.ts`만): 줄에는 「12/22 10:20」, 문장에는 「12월 22일 (화) 14:20」. 서울 시각.
- **마감**(`DueWord`): 지난 날은 붉은 「2일 지남」, 오늘은 호박 「오늘 마감」, 남은 날은 색 없는 「D-3」. 미팅은 마감이 아니라 여는 날이다. 병목은 생긴 지 며칠인지 「5일째」.

### 화면별

- **달력:** ◆ 마일스톤 · ● 미팅 · ▲/■ 병목 · ✓ 완료. 범례가 곧 켜고 끄는 단추다. 상자와 빗금으로 칠하지 않는다. 이름은 자르지 않고 줄을 바꾼다.
- **공학 탭**(회로 · 설계함 · 펌웨어 · 부품): 판본 띠 → 무대 또는 결과 → 근거 표. 고른 자리로 옮겨 갈 때만 화면이 280ms 움직인다.
- **라이브 오피스:** 캐릭터를 누르면 그 담당의 일이 열린다. 휴대폰에서는 캐릭터가 손끝보다 작아 그림을 누르면 가장 가까운 캐릭터를 고른다.
- **변경점 검토:** 읽기 전용이다. 「확인」은 내가 읽었다는 표시이고 승인이 아니다.

## 말과 표기

- **한 목소리: 합니다체.** 묻는 말만 「…할까요?」. 줄표로 문장을 잇지 않는다.
- **마침표:** 이름표나 줄에 홀로 선 한 문장에는 찍지 않는다. 두 문장 이상이 이어지면 모두 찍는다.
- **한 상태 한 이름:** 「승인 대기」(「팀장 승인」은 흐름의 단계 이름), AX가 사람의 답을 기다리면 「답변 대기」. 결정은 「승인」과 「보완 요청」. 기준은 「확정 · 보관 · 적용 중지 · 다시 쓰기」.
- **다시 하기 둘:** 화면을 새로 읽는 것은 「다시 불러오기」, 실패한 일을 또 하는 것은 「다시 시도」.
- 「입력자료」 · 「과제 목표」 · 「정식 프로젝트 등록」(짧게 「정식 등록」)으로 적고 「입력물」 · 「발의」는 쓰지 않는다.
- 수는 세 자리마다 쉼표, 돈은 「2,000만원」, 온도는 °C, 없는 기록은 「기록 없음」, 기간은 「~」.
- 메일 · 보고서에 붙여 넣을 업무 초안은 한 줄에 하나: 「- [과제] 할 일 (상태, 날): 까닭」.

## 로고와 AX 표시

- **회사 로고는 「누가 만들었나」, AX 표시는 「AX가 한 일」.** 회사 가로 로고는 사이드바 맨 위 · 로그인 · 첫 로딩 · 공유 미리보기, 회사 기호는 휴대폰 홈 화면 아이콘에 쓴다. AX 표시는 「선행연구팀 AX」 이름과 AX가 쓴 기록에 쓴다.
- 브라우저 탭(16px)은 AX 표시다. 회사 기호는 옆으로 길어 그 크기에서 점 다섯 개로 뭉개진다.
- 두 표시를 한 그림으로 합치지 않는다. 나란히 놓으면 회사 로고가 먼저이고 더 크다. 「선행연구팀 AX」 줄에 판 · 테두리 · 그림자를 두르지 않는다.
- 크기 · 여백 · 색 · 다시 만드는 법은 [assets/brand/README.md](../assets/brand/README.md).

## 접근성 기준

- **자동 검사 0건을 지킨다.** `npm run shots:a11y`(axe, WCAG 2.2 AA)와 `npm run shots:contrast`(금속 · 유리 바탕 위 글자까지 화면에서 직접 잰 대비, `--hover`로 손을 댄 모습). 4.30.0에서 PC 59 · 휴대폰 51개 화면이 모두 0건이다.
- **읽어 주는 이름은 보이는 말로 시작한다**(WCAG 2.5.3). 내용이 이미 말하고 있으면 `aria-label`을 붙이지 않는다. 더할 뜻이 있으면 쉼표로 뒤에 붙인다(`lib/text.ts`의 `named`).
- 초점은 늘 보이고, 창을 닫거나 되돌아오면 떠난 자리로 간다. 다시 불러오기가 실패해도 단추와 초점은 그대로다.
- **글쇠로 일하는 사람은 누르던 자리를 잃지 않는다.** 누른 단추가 저장하는 동안 잠기거나 줄과 함께 사라지면 `lib/keepFocus.ts`가 이어받을 단추를 고른다. 저장 · 확정 · 삭제처럼 일을 저지르는 단추는 고르지 않는다. 화면마다 초점을 따로 되돌리지 않는다.
  - 제자리에서 펼친 입력 칸은 `focusFirstField`로 첫 칸에, 다른 탭의 자리를 짚어 주는 단추는 `flashHighlight`로 그 자리에 선다.
  - 끝에 닿아 더 누를 수 없는 단추(맨 위의 「위로」)는 `disabled` 대신 `aria-disabled`를 쓴다. 잠그면 누르던 자리가 사라진다.
- 움직임 감소 · 투명도 감소 · 대비 높임 · Windows 대비 테마에서 고른 것과 켠 것이 구분된다.
- 화면을 바꾸면 `npm run shots:interactions`로 초점 · 되돌아오기 · 읽어 주는 이름을 함께 확인한다.

## Do's and Don'ts

**Do**
- 새 화면은 빛점 하나와 채운 단추 하나를 먼저 정하고, 나머지는 줄과 여백으로 푼다.
- 상태는 모양 + 글자로. LED 점만 쓸 때는 읽어 주는 이름과 말풍선.
- 손을 대면 색만 바뀌고, 누르면 1px 내려앉는다.
- 차트에는 범례 · 직접 표기 · 표로 보기를 둔다.
- 움직임 감소 설정이면 이동을 끄고 색 · 투명도만 남긴다.

**Don't**
- 보라 · 남보라 · 시안 포인트, 다색 그라데이션, 그라데이션 글자.
- 페이지 전체 배경 그림(메시 · 격자 · 노이즈 · 방사형 후광).
- 둥근 카드 한쪽만 굵은 색 선, 제목 옆 세로 막대.
- 제목 위 작은 머리글, 대문자 · 넓은 자간 이름표, 고정폭 글꼴 이름표(코드 · ID · 파일 이름 제외).
- 손을 댔을 때 떠오르기 · 확대 · 밝기 필터, 눌렀을 때 줄어들기.
- 실행 중이 아닌데 깜빡이거나 도는 표시. 숫자 굴리기, 들어올 때 차례로 나타나기.
- #01B2BA 글자, #01B2BA 바탕 위 흰 글자.
- 값만으로 색을 칠하기, 정상에 색 입히기.

**허용 예외(사람이 확인한 것, 요소에 `data-impeccable-ignore`와 사유 주석)**
- `radial-spotlight-glow`: 현황 홈 첫 판의 스튜디오 조명(빛 예산 1).
