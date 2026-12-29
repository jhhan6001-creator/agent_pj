# 대시보드 모션 기준과 시각화 점검

> 4.12.1부터 색 · 빛 · 글자 기준은 [`dashboard/DESIGN.md`](../dashboard/DESIGN.md), 움직임 세부는 이 문서와 [MOTION_PLANS.md](design/light/MOTION_PLANS.md)를 따른다([ADR 041](adr/041-light-theme-optical-bench.md)).

[공동 개발 기준서](../PROJECT_CONTEXT.md) · [Connect 화면 안](CONNECT_UX_PROPOSAL.md) · [Platform 이력](CHANGELOG_PLATFORM.md)

**지금 지켜야 할 기준은 바로 아래 「지금 기준 (4.30.0)」 절이다.** 그 뒤의 절은 버전 순서대로 쌓은 이력이라 지금은 쓰지 않는 이름과 값이 섞여 있다.

## 지금 기준 (4.30.0)

움직임은 대답이다. 누른 것 · 바뀐 곳 · 끝난 일만 반응하고, 아무 일도 없으면 화면은 멈춰 있다. 화면에서 실제로 움직이는 것은 되도록 빛점 하나다([ADR 050](adr/050-one-light-point.md)). 값의 원본은 `dashboard/src/styles/design-tokens.css`, 규칙은 `styles/motion-response.css`에 있다.

| 언제 | 무엇이 | 시간 · 곡선 | 어디에 |
|---|---|---|---|
| 손을 댐 | 색만 바뀐다. 아이콘의 빛점이 청록으로 켜지고 뜻하는 쪽으로 1 ~ 2칸 옮긴다 | 150ms · 돌아올 때 180ms | `AxIcons.tsx`, `.axi-*` |
| 누름 | 단추 · 칩 · 카드 · 둥근 단추 · 휴대폰 아래 메뉴가 1px 내려앉는다. 크기는 그대로다. 탭 · 메뉴 · 넓은 줄 · 글자 단추는 바탕색만 | 누를 때 100ms(`--dur-press-in`) · 뗄 때 180ms(`--dur-press-out`) | `glass-aluminum.css` |
| 단추의 답 | 하는 중 → 체크가 그려짐 → 제자리. 단추 너비는 그대로 | 체크 200ms(`--dur-ack`), 1.6초 뒤 돌아온다 | `ActionButton.tsx` |
| 들어옴 | 메뉴 180 · 팝오버 200 · 창 250 · 패널 260 · 시트 500ms | `--ease-out`, 시트만 `--ease-drawer` | 각 부품 |
| 나감 | 들어올 때보다 늘 짧고, 점점 빨라지며 빠진다 | 120 · 140 · 180 · 200ms, `--ease-exit` | `motion-response.css` 2 |
| 자리 바뀜 | 사용자가 거르거나 정렬하거나 처리한 줄이 새 자리로 미끄러진다. 새로 온 줄은 옅게 나타난다. 뒤에서 도착한 자료에는 쓰지 않는다 | 280ms(`--dur-move`), 한 번에 60줄까지 | `lib/flip.ts` |
| 손가락으로 밂 | 놓으면 밀던 속도를 이어받아 스프링으로 돌아오거나, 밀던 쪽으로 빠져나간다. **스프링은 몸짓에만 쓴다** | 스프링 420 / 36, 최대 0.6초 | `lib/spring.ts`, `SwipeableRow` · `DecisionDeck` |
| 단계가 넘어감 | 계기판의 빛점이 다음 단계로 옮겨 가고, 끝난 곳에 체크가 남는다 | 280ms | `PlanReviewBoard`, `DeskNow` |
| 값이 바뀜 | 바뀐 줄의 바탕이 한 번 켜졌다 옅어진다. 수는 굴리지 않고 바로 바뀐다 | 900ms(`--dur-changed`) | `.is-changed`, `AnimatedNumber` |
| AI가 일함 | 쓸기 선, 에이전트 궤도, 조리개가 돈다. **실제로 실행되는 동안에만** 켜고, 코파일럿이 답하는 동안에는 답 옆의 하나만 움직인다 | 1.1 ~ 4.8초 되풀이 | `.light-sweep`, `AiSignals`, `OpticalAperture` |
| 도면에서 고름 | 고른 자리로 화면이 옮겨 간다 | 280ms | 설계함(`PlaneStage.tsx`) |

- 바꾸는 속성은 `translate` · `rotate` · `opacity` · 색뿐이다. 높이를 움직이는 곳은 펼침(`Disclosure`) 하나이고 grid 0fr → 1fr 을 쓴다.
- 화면을 옮길 때의 전환 효과, 들어올 때 차례로 나타나기, 숫자 굴리기는 쓰지 않는다.
- 4.50.0 예외([ADR 058](adr/058-rare-moment-motion.md)): 드물게 보는 순간에만 한 번 움직인다. 바뀐 숫자는 늘면 아래 · 줄면 위에서 들어오고(굴리지 않음), 하루 첫 화면의 「지금 할 일」은 40ms 간격으로 차례로 들어오며, 할 일을 다 끝낸 순간 고리와 체크가 그려지고, 처음 보는 그래프는 왼쪽부터 드러난다. 배지 · 말풍선은 스프링 곡선(`--ease-spring`)으로 나타난다.
- 4.51.0 예외([ADR 058](adr/058-rare-moment-motion.md) 보완 2): AX 코파일럿 단추만 가끔 숨 쉬고 깜빡이고 두리번거리며, 인사 · 끄덕임 · 깡충 · 움츠림은 그 순간에 한 번씩이다. 마우스 반응(가운데서 차는 바탕 · 아이콘 흔들림 · 글자 뒤섞임 · 판 손전등)은 `styles/motion-hover.css` 에 모았다.
- 4.58.0 · 4.60.0 예외([ADR 060](adr/060-office-character-sprites.md) · [ADR 062](adr/062-living-office.md)): 라이브 오피스 장면 안의 캐릭터만 늘 움직인다. 쉬는 사람은 숨 쉬며 저마다 다른 때에 눈 깜빡임 · 두리번 · 기지개 · 음료 · 대화를 하고, 일하는 사람은 작업 사이에 손을 멈춘다. 이동은 가구를 피해 걷고 발 빠르기에 맞춘다. 통과 · 오류는 한 번이다. 화면 밖이면 멈추고 움직임 줄이기면 정지 그림이다. 규칙은 `office/crew.ts`(언제 무엇을) · `floor.ts`(길) · `walk.ts`(빠르기) · `styles/office-sprite.css`(재생)에 있다. 흐름도와 목록의 얼굴 · 캐릭터는 움직이지 않는다.
- 4.59.0 예외([ADR 061](adr/061-ai-motion-effects.md)): AI 가 일하는 자리의 이펙트 그림(`FxArt`)이 그 카드에서 움직이는 하나다. 실행 신호가 있는 동안에만 되풀이하고, 접수 · 완료 · 멈춤 · 승인 · 결과 도착은 보고 있는 동안 바뀐 것에만 한 번이다. 카드 아래 빛 줄은 멈춘다. 화면 밖 · 숨긴 탭이면 멈추고 움직임 줄이기면 정지 그림이다. 규칙은 `styles/ai-fx.css`와 `components/fx/fxClips.ts`, 오피스 장면은 `office/fxRules.ts`에 있다.
- 모든 움직임은 도중에 방향이 바뀌면 지금 보이는 자리에서 이어 간다.
- 움직임 감소 설정이면 이동 · 회전 · 되풀이가 멈추고 색과 투명도만 남는다. 규칙은 `index.css`의 마지막 `prefers-reduced-motion` 블록에 모은다(시험이 마지막 블록을 읽는다).
- 새 라이브러리는 없다. 1.16.0의 `motion`(LazyMotion · `layoutId`)은 걷어 냈고 CSS 전환과 Web Animations API만 쓴다.
- 더는 없는 이름: `page-enter`, `rise`(줄의 순차 등장)와 `stagger()`, `overlay-in`, `modal-in`, `toast-in` · `toast-out`, `seg-run-live`, `block-cell` · `block-row` · `grow-y`, `live-dot`, `nav-ind`, `seg-pill`, `nav-pill`.

이 아래는 버전별 이력이다.

---

Platform 1.0.2(Claude Code, 2026-12-13 KST)에서 대시보드에 공통 모션 계층을 넣었다. v0.8 hairline 톤(1px 선, 직각, 모노크롬과 상태색)은 그대로 두고 움직임만 더했다.

## 원칙

- 반응은 1px 선, 명도, 6px 이하 이동으로만 한다. 글로우, 그라데이션 배경, 바운스, 회전 장식, 이모지는 쓰지 않는다.
- 데이터는 "변한 만큼" 움직인다. 처음 그릴 때 차오르고, 실시간 갱신 때는 이전 값에서 새 값으로 이동한다. 15~30초 주기 재조회로 같은 값이 다시 오면 움직이지 않는다.
- 깜빡임(opacity 점멸) 대신 느린 명도 호흡(`live-dot`, 2.4s)이나 지나가는 1px 띠(`seg-run-live`)를 쓴다.
- `prefers-reduced-motion: reduce`이면 index.css 마지막 전역 규칙이 모든 애니메이션과 전환을 끄고, `useCountUp`은 최종값을 바로 그린다.

## 토큰

| 토큰 | 값 | 용도 |
|---|---|---|
| `--ease-out` | `cubic-bezier(0.16, 1, 0.3, 1)` | 등장, 채움, 이동 |
| `--ease-in-out` | `cubic-bezier(0.65, 0, 0.35, 1)` | 퇴장, 반복 |
| `--t-fast` | 120ms | 호버, 눌림 |
| `--t-base` | 200ms | 상태 전환 |
| `--t-enter` | 260ms | 페이지·모달·토스트 등장 |
| `--t-fill` | 640ms | 진행 막대, 완료율 |

## 클래스와 훅

| 이름 | 위치 | 쓰는 곳 |
|---|---|---|
| `page-enter` | index.css | 화면 전환(투명도만. transform은 안쪽 fixed 모달 기준을 흔들어 쓰지 않음) |
| `rise`, `stagger(i)` | index.css, lib/motion.ts | 표 행, 미팅 카드 순차 등장 |
| `overlay-in`, `modal-in` | index.css | 모든 중앙 모달 |
| `toast-in`, `toast-out`, `toast-bar` | index.css, App.tsx | 토스트 등장·퇴장·남은 시간 선 |
| `seg-cell`, `seg-run-live`, `seg-wrap` | index.css, SegmentedTrackBar | 진행 세그먼트 |
| `block-cell`, `block-row`, `grow-y` | index.css | 24시간 블록, 7일 스파크 |
| `meter` | index.css | 완료율 막대(직각 4px) |
| `live-dot` | index.css | 실행 중·실시간 연결 점 |
| `nav-ind` | index.css, AppShell | 좌측 메뉴 활성 선 이동 |
| `skel`, `SkeletonRows` | index.css, components/motion.tsx | 로딩 자리표시 |
| `AnimatedNumber`, `useCountUp`, `useChangePulse` | components/motion.tsx, lib/motion.ts | KPI 숫자, 퍼센트 |
| `useReducedMotion` | lib/motion.ts | JS 애니메이션 분기 |

## 1.0.3 추가

| 이름 | 위치 | 내용 |
|---|---|---|
| 첫 로딩 드로잉 `#boot` | dashboard/index.html, main.tsx | EASYTEM 흰 단색 로고 선이 600ms 동안 그려지고 채워짐. 앱 준비 후 최소 820ms 시점에 300ms 페이드. 모션 줄이기면 바로 채워진 로고 |
| `art-draw` | index.css, EmptyArt.tsx | 빈 화면 선화의 실선이 순차로 그려지고 점선은 뒤이어 나타남 |
| 색 | tailwind.config.js | `brand`, `st`(상태 4색) 추가, `emerald` 계열을 Teal로, `seg.run` Leaf, `seg.bad` Coral |

## 1.6.1 추가

| 대상 | 동작 |
|---|---|
| 안내 일러스트 6종(`GuideArt.tsx`) | 빈 화면 선화와 같은 `.art-draw`. 도형이 순서대로 그려지고(최대 360ms 지연), 채운 점(`.art-dot`)은 640ms 뒤 켜진다. 모션 줄이기면 바로 완성 |
| 상태 기호(`StatusMark`) | 실행 중 ◆만 기존 `live-dot` 깜빡임. 나머지는 정지 |

## 1.12.0 추가 · 누가 일하는지 보이는 AI 표시

원칙: AI가 돌 때는 「무엇이」「어디서」 돌고, 사람이 할 일이 있는지를 모양으로 먼저 알린다. 색은 보조다(색약 · 흑백에서도 모양으로 구분). 진행률을 꾸며 내지 않고 글은 서버가 보낸 실제 단계만 쓴다. 모션 줄이기면 모양만 남고 멈춘다.

| 주체 | 모양(`AiSignals.tsx`) | 색 | 뜻 |
|---|---|---|---|
| AX 코어 엔진 | 중심 원 + 궤도를 도는 점 3개(2.4초 한 바퀴). 큰 점은 지금 일하는 에이전트 색 | 청록 `#01B2BA` | 서버의 전문 에이전트들이 과제를 돌아가며 다룬다 |
| 내 AI(내 PC의 GPT · Claude) | PC 모양 → 점선 → 대시보드 점. 신호 점이 PC에서 건너온다(1.1초) | 보라 `#A78BFA` | 내 PC가 내 구독으로 쓰고 결과를 보낸다 |
| 내 PC 승인 대기 | PC 모양이 호박색으로 천천히 깜빡임(1.6초), 신호 없음 | 호박 `#F59E0B` | 사람이 PC 알림에서 「실행」을 눌러야 한다 |
| 완료 · 실패 | 대시보드 점이 채워지며 커짐(420ms) · PC 모양 산호색 | 보라 · 산호 | 4초 보이고 사라진다 |

| 자리 | 동작 |
|---|---|
| 사이드바 「지금 일하는 AI」(`AiDock`) | 무언가 돌 때만 나타난다. 줄마다 주체 · 과제 · 담당 에이전트 또는 PC 이름 · 단계. 누르면 그 과제로 |
| 모바일 상단 헤더(`AiHeaderChip`) | 모양만. 누르면 그 과제로 |
| 과제 목록 · 현황 홈 상태 칸(`ProjectAiMark`) | 엔진 실행 중이면 궤도 모양 「엔진 실행 중」, 내 AI가 돌면 PC 신호 모양 |
| 진행 카드(`AiWorking`) | 맨 위 실행 주체 한 줄(「AX 코어 엔진 · 회로 담당」 / 「내 AI · GPT · PC 이름」 / 「○○님의 개인 AI」), 승인 대기면 제목 · 안내 · 막대가 호박색. 막대 색도 주체 색 |
| 개인 AI 결과 머리말 | 작은 PC 신호 모양 + 「○○의 GPT 정리」로 출처 표시 |

서버: `connect_jobs.execute`가 `personal_ai` 이벤트(approval → running → done/failed, 과제 ID · 공급자 · PC 이름만)를 보내고 `/ws/events`는 `owner`가 본인일 때만 전달한다. 프롬프트와 답변은 싣지 않는다.

## 1.14.0 추가 · 빈도와 거리로 정한 시간

| 상황 | 시간 | 방식 |
|---|---|---|
| 입력 · 표 행 · 탭 · 상태 필터 | 즉시~150ms (`--dur-fast`, `duration-fast`) | 배경 · 색만 바뀐다 |
| 툴팁 · 상태 표시 | 150ms | 투명도 |
| 드롭다운 · 메뉴 | 열기 250ms · 닫기 150ms (`--dur-menu-in/out`) | 버튼 쪽에서 짧게 |
| 모달 · 상세 패널 | 열기 350~400ms · 닫기 250ms (`--dur-panel-in/out`) | 모달은 scale 0.98 + 8px, float 그림자 |
| 새 의견 · 끝난 작업 | 즉시 켜지고 1.2초에 사라짐 (`.is-changed`) | 바뀐 행만 한 번, 「새 의견」 글자가 남는다 |

- 숫자 굴리기는 없앴다(`AnimatedNumber`는 최종값을 바로 그리고 바뀐 순간에만 `num-tick`).
- 무한 장식(병목 사선 흐름, AI 글자 반짝임)은 없앴다. 진행 중임을 알리는 막대 · 점 · 궤도는 남긴다(모션 감소면 멈춘 모양).
- 화면 안 이동은 `revealElement()`(lib/motion.ts): 모션 감소면 미끄러지지 않고 바로 옮기고 초점도 옮긴다.
- 터치에서 hover 가 남지 않게 tailwind `hoverOnlyWhenSupported`.

## 1.15.0 추가 · 동작별 구현 규약

시작 조건 / 대상 / 속성 / 거리 / 시간 / 곡선 / 중단 시 / 모션 감소 시. 곡선 `--ease-enter` = `cubic-bezier(0.2, 0, 0, 1)`.

| 동작 | 시작 조건 | 대상 · 속성 | 거리 | 시간 | 중단 시 | 모션 감소 |
|---|---|---|---|---|---|---|
| 입력 · 표 행 · 탭 | 누름 · 입력 | 배경 · 선 색 | 0 | 150ms | 새 값으로 이어감 | 1ms |
| 펼침 목록 `Disclosure` | 단추 누름 | 높이(grid 0fr→1fr) · 내용 opacity · translateY | 위에서 4px | 열기 250 · 닫기 150ms | transition 이 현재 위치에서 반대로 | 이동 0, 1ms |
| 상세 패널 `.inspector` | 단계 · 항목 선택 | opacity · translateX, 닫힌 뒤 visibility | 오른쪽 16px | 열기 400 · 닫기 250ms | 반대로 이어감, 닫힌 동안 inert | 이동 0, 1ms |
| 상태 선택 `.pick` | 상태 단추 · 막대 | 배경 · 안쪽 선(box-shadow) | 0 | 150ms | 새 선택으로 이어감 | 1ms |
| 바뀐 행 `.is-changed` | 새 의견 · 새 초안 버전 | 배경 Teal 14% | 0 | 150ms 안에 나타나 1.5초에 걸쳐 한 번 옅어짐 | 같은 항목은 다시 재생 안 함 | 1ms(색만 남지 않음) |
| 바뀐 노드 `.node-changed` | 흐름도 단계 상태 변화 | 아이콘 · 상태 이름 opacity | 0 | 150ms | 같은 상태 반복 시 재생 안 함 | 1ms |
| 연결선 강조 | 단계 선택 | stroke · 굵기 · 나머지 opacity 0.35 | 0 | 150ms | 새 선택으로 이어감 | 1ms |

- 데이터 요청은 애니메이션 끝을 기다리지 않는다(초안 요청은 누른 즉시 전송, 화면은 응답 · 다시 읽기로만 바뀐다).
- 무한 장식은 늘리지 않았다. 남은 무한 효과는 실행 중 표시(live-dot · AI 모양)와 라이브 오피스 캐릭터이며, 모션 감소면 멈춘다.
- GSAP은 쓰지 않았다: 위 동작이 모두 CSS transition 으로 끊김 없이 되돌아가고, 순차 연출이 필요한 화면이 없다. 번들 증가 없이 끝낸 것이 이유다. 설명 페이지의 스크롤 연출을 만들 때 다시 검토한다.

## 시각화 점검 결과 (2026-12-13, 모의 데이터)

| 화면 | 부족했던 점 | 이번 변경 | 남은 일 |
|---|---|---|---|
| KPI 스트립(홈·모바일·달력) | 값이 바뀌어도 그대로 바뀜, 클릭 가능 여부가 화살표뿐 | 카운트업, 갱신 순간 흰색에서 원래 색으로, 호버 시 아래 1px 선 | - |
| 진행 세그먼트 | 정적, 진행 칸은 점멸 | 왼쪽부터 순차 채움, 진행 칸 위로 띠가 지나감, 호버한 칸만 밝게, 퍼센트 카운트업 | 단계 툴팁이 브라우저 기본 title(느림) → 커스텀 툴팁 검토 |
| AI 분석 24시간 블록 | 정적, 오류·실행 구분이 색뿐 | 아래에서 순차 성장, 실행 중 행에 호흡 점과 현재 칸 밑줄, 행 호버 시 블록 밝힘 | 시간축 눈금(0·6·12·18시) 없음 |
| 팀원 7일 스파크 | 정적 | 막대 성장, 활동 중 점 호흡 | 오늘 칸 표시가 색 차이뿐 |
| 필요 미팅·마일스톤 | 완료율 막대만 둥근 초록(톤 불일치) | 직각 `meter`로 교체, 폭 전환, 카드 순차 등장, 체크 박스 호버 | 미팅 카드의 로즈 배경이 화면에서 가장 무거움 → 테두리만 남길지 결정 필요 |
| 일정·병목 달력 | 보기 전환·일정 등장 없음, 병목 사선 정적 | 보기 전환 페이드, 일정 막대 등장, 호버 밝힘, 미해소 병목 사선이 천천히 흐름(해소는 정지), 오늘 칸 위 1px 파란 선 | 드래그 중 미리보기 투명도만 있음 |
| 토스트·모달·인스펙터 | 토스트는 갑자기 생기고 사라짐, 모달 즉시 표시 | 등장·퇴장, 남은 시간 선, 눌러서 닫기, 모달 팝 | 인스펙터 닫힐 때 퇴장 애니메이션 없음(언마운트 구조) |
| 로딩 | "불러오는 중…" 글자 | 텔레메트리·팀원 활동에 자리표시 막대 | 나머지 화면 |
| LLM 비용 차트(관리자) | 슬레이트 색·둥근 막대·recharts 기본 1.5s 애니메이션으로 다른 화면과 톤이 다름 | **손대지 않음**(관리자 콘솔은 Codex 1.3.0 작업과 충돌 우려) | Codex 병합 후 zinc 축·직각 막대·`--t-fill` 길이로 맞추기 |

## 1.16.0 추가

전면 개편(지시서 [UI_UX_DESIGN_OVERHAUL_PROMPT.md](UI_UX_DESIGN_OVERHAUL_PROMPT.md))으로 위 「원칙」의 일부를 바꿨다. 아래가 우선한다.

- 직각 hairline → 동심원 라운드(구역 16 · 카드 12 · 단추 8px). 표면은 4단 남색(`--surface-1..3`).
- Teal 그라데이션(`--grad-brand`)과 글로우(`--glow-teal-sm/md`)는 기본 단추, 활성 탭 · 메뉴 표시, 실행 중 노드에만 쓴다. 본문 글자 · 표 · 차트 수치에는 쓰지 않는다. `BorderBeam`은 실행 중처럼 살아 있는 요소에만 쓴다.
- 미끄러지는 선택 표시: `motion` 15의 `layoutId`(`SegTabs`의 `seg-pill`, 사이드바 `nav-pill`), 0.22s `cubic-bezier(0.16, 1, 0.3, 1)`. `LazyMotion` + `motion/react-m`으로 쓰고 기능 묶음(`lib/motionFeatures.ts`)은 따로 불러온다. `MotionConfig reducedMotion="user"`라 모션 감소면 이동 없이 바뀐다.
- 누름: 단추 `scale(0.975)`, 카드 `scale(0.985)`, `--dur-tap`. 모션 감소 블록에서 이동 · 축소를 끈다. (4.30.0에서 바뀜: 줄어들지 않고 1px 내려앉는다)
- 숫자 굴리기는 계속 쓰지 않는다(1.14.0 결정).
