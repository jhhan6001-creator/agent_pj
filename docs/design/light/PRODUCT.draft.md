<!-- impeccable:product-schema 1 -->
<!-- 계획안 초안: PR-1에서 dashboard/PRODUCT.md 로 옮긴다. 출처: PROJECT_CONTEXT.md, docs/PLAN_LIGHT_REDESIGN_2026-12-20.md 1 · 4장. -->

## Platform

adaptive

## Users

뷰티디바이스 선행연구팀의 팀장과 팀원(10명 안팎). 팀장은 승인 · 판단 대기 · 병목을 보고, 팀원은 내 업무 데스크에서 과제 단계와 AI 작업 결과를 본다. 회사 PC(Windows, 하루 종일 켜 둠)와 휴대폰(이동 중 현황 확인 · 간단한 지시)을 함께 쓴다.

## Product Purpose

아이디어를 회로 · 기구 · 펌웨어 구현안과 검토 가능한 연구 산출물로 발전시킨다. 팀 공용 AI 엔진과 각자의 개인 AI 구독(내 PC의 Codex · Claude Code)이 단계를 나눠 일하고, 사람은 승인 단계를 지킨다. 성공은 팀장이 첫 화면에서 「지금 판단할 것」을 바로 찾고, 팀원이 다음 단계로 막힘 없이 넘어가는 것이다.

## Positioning

일반 프로젝트 관리 도구가 아니라 공학 산출물(회로도 · 시뮬레이터 · 실험 시트 · 보고 슬라이드)을 만드는 연구 실험대다. 팀 엔진과 개인 구독 AI가 누가 일하는지 화면에서 구분된다.

## Operating Context

웹 대시보드(rd-ax.ziaco.dev), Slack 봇, Windows 트레이 앱 RD-AX Connect. 팀 보고는 EASYTEM PPT 템플릿을 쓴다. 회의실 화면 공유와 밝은 사무실 조명 아래에서 읽힌다.

## Capabilities and Constraints

React 19 · Vite · Tailwind 3 대시보드. 한국어 전용, Pretendard. 기존 프로젝트와 산출물이 계속 열려야 한다. 팀원 PC에 추가 설치 부담을 주지 않는다. 테마 전환은 `data-theme`. 다크 테마는 이행 기간에만 남는다.

## Brand Commitments

EASYTEM 로고와 브랜드 색: Teal #01B2BA(주 포인트), Leaf #73B956, Coral #E94F45, Navy #211554. 공급자 로고는 연결 대상 표시에만 쓴다. 쉬운 한국어, 「반영」이 아니라 「보냄」처럼 사실대로 쓰는 문구.

## Evidence on Hand

브랜드 에셋 assets/brand/, 시안 docs/mockups/light_redesign/. 실제 연구 원문 · 개인 정보는 화면 캡처와 시험에 쓰지 않는다(합성 자료만).

## Product Principles

1. 판단할 것이 먼저 보인다.
2. 누가(팀 엔진 · 내 AI · 사람) 일하는지 늘 구분된다.
3. 빛은 실제로 일이 일어나는 곳에만.
4. 실패하면 원인과 다음 행동을 알려 준다.

## Accessibility & Inclusion

WCAG 2.2 AA. 글자 4.5:1, 그래픽 · 입력 경계 3:1. 큰 글자 모드(17px), 움직임 감소, 투명도 줄이기, 강제 색 모드를 지원한다. 상태는 색만으로 전달하지 않는다.
