# 밝은 테마 시안 (Optical Bench)

[화이트톤 UI/UX 재설계 계획안](../../PLAN_LIGHT_REDESIGN_2026-12-20.md)의 정적 시안이다. 브라우저로 파일을 바로 연다. 서버 · 빌드가 필요 없다.

| 파일 | 화면 | 기준 폭 |
|---|---|---|
| [home.html](home.html) | 현황 홈(내 업무 데스크): 스튜디오 조명 패널, AI 지시 입력 가장자리 빛, 실행 중 쓸기 선 | 1440px |
| [project.html](project.html) | 과제 작업실: 페이지 탭, 계획 단계 막대, 스크롤하면 유리가 되는 상단 바 | 1440px |
| [calendar.html](calendar.html) | 일정 및 달력: 월간, 병목 빗금, 상세 패널(`#insp`) | 1440px |
| [mobile.html](mobile.html) | 모바일 오늘 · 하단 메뉴 · 지시 시트(`#sheet`) | 390px |
| [style-tile.html](style-tile.html) | 스타일 타일: 색 · 글자 · 단추 · 칩 · 그림자 · 움직임 값 | 1440px |

- 토큰과 컴포넌트 CSS는 [theme-tokens.css](../../design/light/theme-tokens.css)와 [components.reference.css](../../design/light/components.reference.css)를 그대로 넣었다. 값을 바꾸면 두 원본을 고치고 시안을 다시 묶는다.
- 글꼴은 Pretendard 1.3.9(OFL)를 jsDelivr에서 받는다. 인터넷이 막혀 있으면 맑은 고딕 · 시스템 글꼴로 보인다.
- 아이콘은 시안용으로 직접 그린 24px 선 아이콘이다(구현은 지금 쓰는 아이콘 세트를 그대로 쓴다, 계획안 9.16). 로고는 assets/brand의 EASYTEM 로고.
- 과제 이름 · 사람 이름 · 수치는 모두 합성이다. 실제 연구 자료나 팀원 정보는 없다.
- 시안은 모양을 보여 주는 용도다. 실제 구현 값은 계획안 5 ~ 9장과 토큰 파일이 기준이다.
