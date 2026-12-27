// Platform 1.12.0 · 지금 어떤 AI가 돌고 있는지 한곳에 모은다
//  - 엔진(AX 코어 엔진): 서버의 여러 에이전트가 과제를 처리 중 (과제 busy + 실행 이벤트의 에이전트)
//  - 내 AI(개인 구독): 내 PC의 GPT · Claude가 처리 중 (서버가 보내는 personal_ai 이벤트 — 본인 화면에만 온다)
//    단계: approval(PC 알림에서 승인 대기) → running(PC에서 실행 중) → done / failed (잠깐 보여 주고 사라짐)
//    1.17.0: queued(켜진 내 기기를 기다리는 중, 기기가 켜지면 approval 로 이어짐) · team(본인이 팀 엔진으로 넘김)
import { useSyncExternalStore } from "react";
import type { BusEvent } from "../api/client";
import { OFFICE_AGENTS, officeAgentOf } from "../components/office/agents";
import { resultHeadline } from "./mobileToday";
import { clean, tie, unslack } from "./text";

export type PersonalState = "queued" | "approval" | "running" | "done" | "failed" | "team";
export interface PersonalAct { job: string; project_id: string; state: PersonalState; provider: string; pc: string; auto: boolean; at: number }
export interface EngineAct { project_id: string; name: string; agent: string; color: string; message: string; at: number }
/** 1.24.0: 지시를 보낸 직후(서버가 받았고 아직 실행 신호가 오기 전) — 「접수」를 바로 보여 준다 */
export interface AcceptedAct { project_id: string; at: number }
export interface AiSnapshot { engine: EngineAct[]; personal: PersonalAct[]; accepted: AcceptedAct[] }

const KEEP_DONE_MS = 4000;
const ACCEPTED_MAX_MS = 3 * 60 * 1000;
let snap: AiSnapshot = { engine: [], personal: [], accepted: [] };
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());
const lastAgent = new Map<string, { agent: string; color: string; message: string; at: number }>();

export const PROVIDER_NAME: Record<string, string> = { codex: "GPT", claude: "Claude", agy: "Gemini" };

/** 에이전트 ID → 사람이 읽는 이름 (순수 함수) */
export function agentLabel(agentId: string): string {
  const id = officeAgentOf(agentId);
  return OFFICE_AGENTS.find((a) => a.id === id)?.label ?? "";
}

/** 엔진이 보내는 진행 메시지에서 앞의 이모지 · [태그] · 마침 기호를 떼고 본문만 남긴다 (순수 함수) */
export function cleanStep(msg = ""): string {
  return msg
    .replace(/^[\p{Extended_Pictographic}️‍\s]+/u, "")
    .replace(/^\[[^\]]{1,24}\]\s*/, "")
    .replace(/\*/g, "")
    .replace(/\.{3}$|…$/, "")
    .trim();
}
/** 엔진 글에 섞인 에이전트의 영문 이름을 화면 이름으로 바꾸고 숫자와 단위를 묶는다: 「HW Eng 실패」 → 「회로 실패」 (순수 함수) */
const EN_NAME = OFFICE_AGENTS.map((a) => [new RegExp(`\\b${a.en}\\b`, "g"), a.label] as const);
export const agentWords = (text = ""): string => EN_NAME.reduce((t, [en, ko]) => t.replace(en, ko), tie(text));
/** 엔진이 보낸 글을 화면에 적는 세 가지: 진행 한 줄 · 결과의 첫 줄 · 결과 전문. 서버 글을 그대로 찍지 않는다 */
export const stepText = (msg = ""): string => agentWords(cleanStep(msg));
/** 실패한 단계의 글을 「할 말」과 「프로그램이 남긴 오류 원문」으로 나눈다. 원문은 영문 예외라 접어 두고 할 말만 적는다 */
export function failText(msg = ""): [say: string, raw: string] {
  const text = stepText(msg), m = /^(.*?)\s*\((?:마지막 )?오류: ([\s\S]+?)\)?$/.exec(text);
  return m ? [m[1], m[2]] : /[가-힣]/.test(text) ? [text, ""] : ["", text];
}
export const resultLine = (r: { message?: string; text?: string }): string => agentWords(clean(resultHeadline({ message: r.message ?? "", text: r.text ?? "" })));
export const resultText = (msg = ""): string => agentWords(unslack(msg));

/** 에이전트 ID → 그 에이전트 색 (엔진 표시의 궤도 점 색) */
export function agentColor(agentId: string): string {
  const id = officeAgentOf(agentId);
  return OFFICE_AGENTS.find((a) => a.id === id)?.color ?? "";
}

/** 1.24.0: 지시 전송이 성공한 순간 부른다. 실행 신호나 결과가 오면, 아니면 3분 뒤 사라진다 */
export function markAccepted(projectId: string) {
  if (!projectId) return;
  const at = Date.now();
  snap = { ...snap, accepted: [...snap.accepted.filter((a) => a.project_id !== projectId), { project_id: projectId, at }] };
  emit();
  window.setTimeout(() => {
    if (!snap.accepted.some((a) => a.project_id === projectId && a.at === at)) return;
    snap = { ...snap, accepted: snap.accepted.filter((a) => !(a.project_id === projectId && a.at === at)) };
    emit();
  }, ACCEPTED_MAX_MS);
}

function clearAccepted(projectId: string) {
  if (!snap.accepted.some((a) => a.project_id === projectId)) return;
  snap = { ...snap, accepted: snap.accepted.filter((a) => a.project_id !== projectId) };
}

/** 서버 이벤트 하나를 반영한다 (App 의 이벤트 스트림에서 부른다) */
export function feedAiEvent(e: BusEvent) {
  if (e.type === "result" && e.project_id && snap.accepted.some((a) => a.project_id === e.project_id)) {
    clearAccepted(e.project_id);
    emit();
    return;
  }
  if (e.type === "personal_ai") {
    const act: PersonalAct = {
      job: String(e.job ?? ""), project_id: e.project_id ?? "", state: e.state as PersonalState, provider: String(e.provider ?? ""),
      pc: String(e.pc ?? ""), auto: !!e.auto, at: Date.now(),
    };
    const rest = snap.personal.filter((p) => p.job !== act.job);
    clearAccepted(act.project_id);
    snap = { ...snap, personal: [...rest, act] };
    if (act.state === "done" || act.state === "failed" || act.state === "team") {
      window.setTimeout(() => {
        snap = { ...snap, personal: snap.personal.filter((p) => !(p.job === act.job && p.state === act.state)) };
        emit();
      }, KEEP_DONE_MS);
    }
    emit();
    return;
  }
  if (e.type === "execution" && e.project_id && e.agent_id && ["running", "reviewing"].includes(String(e.status))) {
    lastAgent.set(e.project_id, { agent: agentLabel(e.agent_id), color: agentColor(e.agent_id), message: String(e.message ?? ""), at: Date.now() });
    snap = { ...snap, engine: snap.engine.map((a) => (a.project_id === e.project_id ? { ...a, ...lastAgent.get(e.project_id)! } : a)) };
    emit();
  }
}

/** 지금 실행 중인 과제 목록(busy)을 반영한다 */
export function setBusyProjects(list: { project_id: string; project_name: string }[]) {
  const key = (xs: { project_id: string; name?: string; project_name?: string }[]) => xs.map((p) => p.project_id + ":" + (p.name ?? p.project_name)).join("|");
  if (key(list) === key(snap.engine)) return;
  for (const p of list) clearAccepted(p.project_id);
  snap = {
    ...snap,
    engine: list.map((p) => ({ project_id: p.project_id, name: p.project_name, agent: "", color: "", message: "", at: Date.now(), ...(lastAgent.get(p.project_id) ?? {}) })),
  };
  emit();
}

export function useAiActivity(): AiSnapshot {
  return useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => snap, () => snap);
}

/** 이 과제에서 지금 돌고 있는 내 AI 작업 (가장 최근) */
export function personalFor(s: AiSnapshot, projectId: string): PersonalAct | undefined {
  const mine = s.personal.filter((p) => p.project_id === projectId);
  return mine[mine.length - 1];
}

/** 이 과제를 지금 엔진이 처리 중인지 */
export function engineFor(s: AiSnapshot, projectId: string): EngineAct | undefined {
  return s.engine.find((a) => a.project_id === projectId);
}

/** 테스트용 초기화 */
export function resetAiActivity() { snap = { engine: [], personal: [], accepted: [] }; lastAgent.clear(); emit(); }
