// Platform 4.30.0 (ADR 050) · 사람을 기다리는 자리(게이트)를 부르는 말 한 벌 (순수 함수, node 로 시험)
//  데스크 · 오늘 할 일 · 승인 대기 목록 · 판단함 · 승인 바가 같은 일을 같은 이름으로 적는다. 서버의 core/gates.py 와 같은 말이다.
interface Gate { /** 무엇을 정하는지 */ what: string; /** 왜 멈췄는지 */ why: string; /** 정하면 이어지는 일 */ then: string }

const GATE: Record<string, Gate> = {
  ppt_approval: { what: "제안 내용", why: "기술 검토가 끝났습니다", then: "결과 PPT를 만듭니다" },
  escalation: { what: "지적이 남은 산출물", why: "기술 검토에서 보완을 거듭했지만 지적이 남았습니다", then: "지금 결과로 다음 단계를 진행합니다" },
  stage_input: { what: "다음 단계 조건", why: "AX가 다음 단계에 필요한 조건을 물었습니다", then: "이어서 진행합니다" },
};
const ANY: Gate = { what: "다음 단계", why: "승인을 기다리는 작업이 있습니다", then: "다음 단계를 진행합니다" };
const of = (kind = "") => GATE[kind] ?? ANY;

/** 승인이 아니라 답을 적어 보내야 이어지는 게이트 */
export const needsAnswer = (kind = "") => kind === "stage_input";
export const gateWord = (kind = "") => (needsAnswer(kind) ? "답변 대기" : "승인 대기");
export const gateLead = (kind = "") => (needsAnswer(kind) ? "답하면" : "승인하면");
export const gateWhat = (kind = "") => of(kind).what;
/** 여는 단추의 말. 목록 줄(short)에서는 짧게 적는다 */
export const gateAct = (kind = "", short = false) => (needsAnswer(kind) ? (short ? "답하기" : "질문에 답하기") : short ? "검토하기" : "승인할 결과 검토");
/** 여는 자리: 물은 것은 과제 대화에서 답하고, 승인할 것은 목표와 견줘 보며 정한다(산출물을 볼 수 없으면 흐름도) */
export const gateTab = (kind = "", canArtifacts = true): "brief" | "spec" | "flow" => (needsAnswer(kind) ? "brief" : canArtifacts ? "spec" : "flow");
/** 두 문장 설명: 왜 멈췄고 정하면 무슨 일이 이어지는지. 한 문장만 적는 줄과 달리 마침표까지 찍는다 */
export const gateText = (kind = "") => `${of(kind).why}. ${gateLead(kind)} ${of(kind).then}.`;
