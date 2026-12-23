// Platform 4.30.0 · 일의 종류 → 그림 (ADR 050). 같은 일은 어느 화면에서나 같은 그림이다: 여기 한 곳에서만 짝을 정한다.
//  조리개 · 프리즘 · 다이얼은 여기에 없다. 조리개는 코파일럿이 답할 때, 프리즘은 AI 초안을 만들 때, 다이얼은 기준을 고칠 때만 쓴다.
import type { PartKind } from "./studio";
import { IconBottleneck, IconCalendar, IconCamera, IconCircuit, IconCompare, IconDesign, IconDigest, IconEdit, IconFiles, IconFirmware, IconFlow, IconKnowledge, IconMail, IconMaterial, IconMechanical, IconMeeting, IconNext, IconOwner, IconParts, IconPatent, IconPlan, IconPrototype, IconReport, IconResearch, IconSheet, IconShield, IconSimulator, IconSlides, IconStrategy, IconTeam, IconTest, IconToday, type AxIconType } from "../components/icons/AxIcons";

/** 과제 트랙 */
export const TRACK_ICON: Record<string, AxIconType> = {
  circuit_device: IconCircuit, fw_algorithm: IconFirmware, material_me: IconMaterial, integrated_poc: IconPrototype, tech_patent_study: IconPatent,
};
/** 직군 */
export const ROLE_ICON: Record<string, AxIconType> = { plan: IconPlan, hw: IconCircuit, fw: IconFirmware, me: IconMechanical };

/** 산출물 분류(산출물 보관함) */
export const LIBRARY_ICON: Record<string, AxIconType> = {
  all: IconFiles, test: IconTest, circuit: IconCircuit, firmware: IconFirmware, mechanical: IconMechanical, planning: IconSlides, meeting: IconMeeting, other: IconReport,
};
export const libraryIcon = (group?: string | null): AxIconType => LIBRARY_ICON[group ?? ""] ?? IconReport;

/** 산출물 종류(산출물 탭 · core/blackboard.py ARTIFACT_TYPE_LABELS) */
const TYPE_ICON: Record<string, AxIconType> = {
  research: IconResearch, business: IconStrategy, prd: IconPlan, hw: IconCircuit, fw: IconFirmware, me: IconMechanical, wbs: IconCalendar, ppt: IconSlides,
};
export const typeIcon = (type?: string | null): AxIconType => TYPE_ICON[type ?? ""] ?? IconReport;
/** 산출물에 딸린 볼거리(lib/studio) */
export const PART_ICON: Record<PartKind, AxIconType> = { schematic: IconCircuit, sim: IconSimulator, lab: IconSheet, model: IconParts };
/** 입력자료 분류(lib/inputs) */
const INPUT_ICON: Record<string, AxIconType> = {
  circuit: IconCircuit, mechanical: IconCamera, drawing: IconDesign, paper: IconKnowledge, test_data: IconTest,
};
export const inputIcon = (category?: string | null): AxIconType => INPUT_ICON[category ?? ""] ?? IconFiles;

/** AI 에이전트. 하위 에이전트는 상위로 묶는다(라이브 오피스 officeAgentOf 와 같은 규칙) */
const AGENT_RULES: [RegExp, AxIconType][] = [
  [/^(researcher|sub_|lead_researcher)/, IconResearch], [/^strateg/, IconStrategy], [/^plan/, IconPlan], [/^hw/, IconCircuit], [/^fw/, IconFirmware], [/^me(_|$)/, IconMechanical],
  [/^(ppt|slide)/, IconSlides], [/^(pmo|wbs)/, IconCalendar], [/^engineering/, IconDesign], [/^reviewer/, IconShield], [/^(human_gate|gate)/, IconOwner], [/^router/, IconFlow],
];
export function agentIcon(agentId?: string | null): AxIconType | null {
  const a = (agentId ?? "").toLowerCase();
  return AGENT_RULES.find(([re]) => re.test(a))?.[1] ?? null;
}

/** AI 에게 맡기는 일: 단계별 AX 작업(lib/axSupport) · 데스크 명령(core/morning_desk) · 긴급업무 추천(core/urgent_tasks) · 다음 제안(core/next_actions) */
const TASK_ICON: Record<string, AxIconType> = {
  research: IconResearch, integrated: IconDesign, circuit: IconCircuit, test: IconTest, tradeoff: IconCompare, report: IconReport,
  today: IconToday, weekly: IconReport, bn_mail: IconMail, mail: IconMail,
  rec_res: IconResearch, rec_split: IconTeam, rec_synth: IconDigest, rec_mail: IconMail, rec_eng: IconTest, rec_sched: IconCalendar, rec_guide: IconEdit,
  open_mail_draft: IconMail, synthesize_urgent: IconDigest, run_command: IconFlow, open_bottlenecks: IconBottleneck,
  ppt: IconSlides, plan: IconPlan, urgent: IconDigest, command: IconFlow,
};
/** 모르는 일이면 「다음으로」 그림. 긴급업무 추천 id 는 rec_종류_업무번호 꼴이다 */
export function taskIcon(id?: string | null): AxIconType {
  const k = id ?? "";
  return TASK_ICON[k] ?? TASK_ICON[k.split("_").slice(0, 2).join("_")] ?? IconNext;
}
