// Platform 3.5.0 · 개발 단계별 AX 지원 — 지금 단계에 맞는 AI 작업을 먼저 권한다 (순수 함수, node 로 시험)
// 버튼을 누르면 「과제 대화」에 지시로 남고, 결과 · 질문도 같은 대화로 돌아온다.

export interface AxAction {
  id: string;
  label: string;
  /** 엔진에 보낼 지시 */
  prompt: string;
  /** 결과가 생기는 곳 (사람이 읽는 말) */
  where: string;
  /** 무엇을 해 주는지 한 줄 */
  what: string;
}

export const AX_ACTIONS: AxAction[] = [
  {
    id: "research", label: "심층 리서치",
    what: "논문 · 특허 · 경쟁 제품 근거를 찾아 등급을 매깁니다",
    prompt: "이 과제의 핵심 기술에 대해 논문 · 특허 · 경쟁 제품 근거를 심층 조사해 근거 표와 리서치 보고서로 정리해줘. 과제 입력 자료함의 자료를 먼저 읽고, 특허 회피 포인트와 남은 의문점도 적어줘.",
    where: "근거 매트릭스 · 세부 산출물",
  },
  {
    id: "integrated", label: "HW · FW · ME 통합 설계",
    what: "회로 · 펌웨어 · 기구 설계안을 서로 맞물리게 만듭니다",
    prompt: "과제 개요와 입력 자료(회로도 · 기구 사진 · 도면)를 바탕으로 회로(전력 · 주요 부품 · BOM) · 펌웨어(제어 · 안전 인터락) · 기구(구조 · 방열 · 소재) 통합 설계안을 만들어줘. 세 분야가 서로 맞물리는 조건(전류 · 발열 · 크기 · 타이밍)을 표로 정리해줘.",
    where: "목표 · 입력자료 · 산출물 탭",
  },
  {
    id: "circuit", label: "회로도 · 동작 시뮬레이터",
    what: "블록도 · 회로도와 수치를 바꿔 보는 시뮬레이터를 만듭니다",
    prompt: "핵심 회로의 블록도와 회로도를 그리고, 주요 수치(전압 · 전류 · 주파수 · 온도)를 바꿔 볼 수 있는 동작 시뮬레이터를 만들어줘.",
    where: "세부 산출물",
  },
  {
    id: "test", label: "시험 · 검증 계획과 측정 시트",
    what: "검증 항목 · 합격 기준 · 측정 시트를 만듭니다",
    prompt: "성능 · 신뢰성 · 안전성 검증 항목과 합격 기준을 정하고, 측정값만 채우면 판정이 나오는 실험 시트를 만들어줘.",
    where: "세부 산출물",
  },
  {
    id: "tradeoff", label: "설계안 비교 · 추천",
    what: "후보안을 성능 · 원가 · 일정 · 위험으로 비교합니다",
    prompt: "지금 검토 중인 후보 설계안 2~3개를 성능 · 원가 · 일정 · 위험으로 비교하고, 추천안과 그 근거를 정리해줘.",
    where: "과제 대화 · 세부 산출물",
  },
  {
    id: "report", label: "보고서 · 발표 PPT 초안",
    what: "지금까지의 결과를 보고서와 발표 자료로 묶습니다",
    prompt: "지금까지의 개요 · 근거 · 설계안을 묶어 경영진 보고용 보고서와 발표 PPT 초안을 만들어줘.",
    where: "PPT 슬라이드 뷰어 · 세부 산출물",
  },
];

/** 단계 이름 · 목표로 먼저 권할 AX 작업 2개 (id). 단계가 없으면 리서치 → 통합 설계 */
export function recommendAx(stageTitle = "", stageGoal = ""): string[] {
  const t = `${stageTitle} ${stageGoal}`;
  if (/(보고|발표|결과\s*정리|최종\s*정리|승인|이관|양산)/.test(t)) return ["report", "test"];
  if (/(시제품|제작|시험|검증|평가|측정|실험|신뢰성)/.test(t)) return ["test", "integrated"];
  if (/(설계|회로|기구|펌웨어|HW|FW|ME|구조|BOM|아키텍처|사양|시뮬)/i.test(t)) return ["integrated", "circuit"];
  if (/(조사|리서치|문헌|특허|선행|시장|벤치마크|타당성|기획)/.test(t)) return ["research", "tradeoff"];
  return ["research", "integrated"];
}

export function axById(id: string): AxAction | undefined {
  return AX_ACTIONS.find((a) => a.id === id);
}
