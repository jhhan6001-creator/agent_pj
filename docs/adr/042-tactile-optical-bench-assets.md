# 042 Tactile Optical Bench 에셋 · 질감 · 9-Slice · 3D 아이콘

- 상태: 적용(Platform 4.17.0).
- 기준: 팀장 전달 지시서 「RD-AX Tactile Optical Bench 에셋 통합」(2026-12-21)과 묶음 `rdax-tactile-assets-v1`(WebP 28종, manifest.json). 바탕 설계는 [041](041-light-theme-optical-bench.md)과 [계획안](../PLAN_LIGHT_REDESIGN_2026-12-20.md).

## 배경

밝은 판(041)은 흰 패널 · 1px 선 · 옅은 그림자로 정리했지만 넓은 흰 면이 밋밋하고, 전문 에이전트 · 과제 트랙을 구분하는 그림은 16px 선 아이콘뿐이었다. 지시서는 실물 질감(세라믹 · 양극산화 · 서리 유리 · 미세 입자), 베벨이 구워진 9-Slice 판과 단추, 256px 3D 아이콘 13종, 밝은 판 로그인 그림을 내려 주었다.

## 결정

1. **묶음은 `dashboard/public/assets/rdax-tactile-assets-v1/` 한 곳.** WebP 28종과 manifest.json만 넣는다. 미리보기(`contact_sheet_preview.png`)와 셰이더 원본 PNG(`textures/src/*.png`, 약 6.9 MB)는 배포 번들에 넣지 않고 저장소에도 넣지 않는다(디자인 원본 보관처에서 관리).
2. **CSS는 `src/styles/tactile.css` 한 파일**(main.tsx 에서 light.css 다음). 그림 경로는 `--tactile-*` 변수, 색 · 그림자 값은 새로 만들지 않는다(design-lint L05 · L06 · L07 0건 유지).
   - 질감: `::after` 한 겹(누르기 통과, 반경 상속). 대상과 불투명도는 지시서 3.1 표 그대로. 위치 선언은 `:where()`(우선순위 0)라 `absolute` · `fixed` · `sticky`가 늘 이긴다.
   - 9-Slice: manifest 의 `slice_px` · `border_width_px`를 그대로 쓰고, 그림 둘레 투명 여백(원본 px ÷ 2)은 `border-image-outset`(카드 6 · 히어로 8 · 단추 4 · 트랙 3px)으로 상자 밖에 둔다. 그래야 판 가장자리가 요소 경계와 겹치고 구워진 그림자가 아래로 떨어진다. 카드 · 히어로 · 트랙은 요소 자신의 1px 경계 위에, 경계 0px인 주 단추와 보조 단추는 `::before`(z -1, `isolation: isolate`)에 그린다.
   - 바탕 · 경계 · 그림자 · 반경을 유틸리티로 바꾼 요소(`bg-` · `border-` · `shadow-` · `rounded-` 클래스)와 패널 · 카드 · 유리 안의 카드에는 9-Slice 를 붙이지 않는다. 상태 색(경고 카드 등)과 평평한 안쪽 칸을 지키기 위해서다. 빼고 싶은 곳은 `.no-9slice` · `.no-texture`.
   - 강제 색 모드와 대비 높임에서는 9-Slice · 질감을 끄고 기존 선으로 돌아간다.
3. **3D 아이콘은 40px 이상 포인트 자리만.** `lib/tactileAssets.ts`가 역할 · 트랙 · 작업 종류를 파일에 잇고, `components/fx/TactileIcon.tsx`가 `alt="" aria-hidden loading="lazy"`로 그린다(40px 미만 요청은 40px로 올림). 16~18px 메뉴 · 표 · 단추 아이콘은 lucide-react 그대로.
4. **움직임은 짧고 한 번.** 아이콘 등장(투명도 260ms), 누를 수 있는 부모에 올리면 4도 기울기(들지 않음, M-01), 트랙 카드 고른 순간 .94 → 1(200ms), 단추 누름 그림 교체(기존 .97 축소와 함께), 로그인 그림 등장(500ms). 모두 토큰 시간 · 곡선이고 모션 줄이기에서 꺼진다. 화면 이동은 여전히 즉시(M-03).

## 버린 대안

- **질감을 배경 겹으로:** `background-image` 겹에는 투명도를 따로 줄 수 없어 지시서의 0.03~0.06을 맞추려면 그라데이션 덮개가 필요하다(L07).
- **9-Slice 를 모든 카드에:** 상태 색 카드의 바탕 · 경계를 흰 판이 덮어 뜻이 사라진다.
- **질감 아래로 깔기(`z-index: -1` + `isolation`):** 카드마다 쌓임 맥락이 생겨 카드 안 메뉴 · 팝오버가 이웃 카드 아래로 갇힌다. 지시서대로 위에 얹고 불투명도를 낮게 둔다.

## 영향

- 스튜디오 조명 그라데이션(`--light-studio`)은 히어로 9-Slice 채움에 덮인다. 홈 첫 패널 · 로그인 카드의 빛은 판의 베벨과 세라믹 질감이 대신한다.
- `.card` · `.panel` · `.glass` 등이 static 이던 곳은 relative 가 된다. 바깥 조상을 기준으로 놓이던 absolute 자식이 있으면 위치가 바뀔 수 있다(화면 확인 대상).
- 서버: 내 업무 데스크 응답의 과제 카드에 `track_type`을 더했다(필드 추가만).
- 질감 위 글자 대비(WCAG 상대 휘도, 질감 최암 · 최명 픽셀 기준): 가장 옅은 본문 `fg-subtle`이 흰 바탕 5.25 → 5.23, 서리 유리 4.72, 우물 4.61로 4.5 이상. 주 단추 그림 위 흰 글자는 평균 5.02, 글자 영역 최저 4.92(눌림 · 올림 6.5 이상).

## 재검토 조건

- 실제 브라우저 캡처(1440 · 390 · 큰 글자 · 200%)에서 9-Slice 모서리가 깨지거나 relative 전환으로 위치가 바뀐 곳이 나오면 그 요소에 `.no-9slice` · `.no-texture`를 붙이거나 대상 선택자를 줄인다.
- 카드 수가 많은 화면에서 `mix-blend-mode` 겹이 그리기 성능을 떨어뜨리면 질감 대상을 패널 · 사이드바로 줄인다.
