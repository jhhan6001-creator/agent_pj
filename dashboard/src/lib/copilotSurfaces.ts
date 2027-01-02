// Platform 4.88.0 · 화면별 AX 이름표 (RD-AX 5.0 작업 단위 10, ADR 090)
//  · 원본은 서버의 core/copilot_surfaces.py 단일 목록이다. 여기는 즉시 그리기 위한 이름 사본이며,
//    시험(tests/test_platform_4880_screen_ax.py)이 두 목록의 id · 이름 · 순서가 같은지 확인한다
//  · 역할 이름과 수동 선택(이번 요청만)도 서버(core/copilot_roles.py)와 같은 낱말을 쓴다

/** 과제 화면 15영역(4.97.0: 정밀 검사) — ProjectWorkspace 의 탭 순서 */
export const PROJECT_SURFACES: readonly (readonly [string, string])[] = [
  ["brief", "개요 · 근거"],
  ["plan", "과제 계획"],
  ["spec", "목표 · 입력자료 · 산출물"],
  ["files", "세부 산출물"],
  ["flow", "AI 분석 흐름도"],
  ["base", "과제 기준"],
  ["props", "검토할 제안"], // 4.91.0 (5.0 단위 08, ADR 093)
  ["ecad", "회로"],
  ["design", "설계함"],
  ["solid", "정밀 검사"],
  ["fw", "펌웨어 빌드"],
  ["lab", "시험 대조"],
  ["aio", "AI 관측"],
  ["buy", "구매 품의"],
  ["history", "변경 이력"],
];

export const TAB_LABEL: Record<string, string> = Object.fromEntries(PROJECT_SURFACES);

export type AxRole = "A" | "B" | "C";
export const ROLE_LABEL: Record<AxRole, string> = { A: "개인비서", B: "선임 연구원", C: "자율 연구원" };

/** 「자동 ▾」 — 수동 선택은 이번 요청에만 적용한다(유지는 명시적으로 고른다) */
export type AxMode = "auto" | AxRole;
export const MODE_LABEL: Record<AxMode, string> = { auto: "자동", A: "정리만", B: "깊이 검토", C: "작업 맡기기" };
export const MODES: AxMode[] = ["auto", "A", "B", "C"];
