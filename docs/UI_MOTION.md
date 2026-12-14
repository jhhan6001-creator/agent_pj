# 대시보드 모션 기준과 시각화 점검

[공동 개발 기준서](../PROJECT_CONTEXT.md) · [Connect 화면 안](CONNECT_UX_PROPOSAL.md) · [Platform 이력](CHANGELOG_PLATFORM.md)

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

## 1.5.1 추가

| 대상 | 동작 |
|---|---|
| 안내 일러스트 6종(`GuideArt.tsx`) | 빈 화면 선화와 같은 `.art-draw`. 도형이 순서대로 그려지고(최대 360ms 지연), 채운 점(`.art-dot`)은 640ms 뒤 켜진다. 모션 줄이기면 바로 완성 |
| 상태 기호(`StatusMark`) | 실행 중 ◆만 기존 `live-dot` 깜빡임. 나머지는 정지 |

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
