// Engine 3.0.0 / Platform 3.0.0 · 전역 코파일럿 ↔ 화면 연결
//  · 코파일럿이 과제 하위 탭을 열라고 하면: 이미 열린 과제는 이벤트로, 아직 안 열린 과제는 대기 값으로 전달한다
//  · 화면은 지금 보고 있는 하위 탭 · 선택 항목을 알려 준다 (코파일럿 view_context)
//  · 이동 뒤 data-hl 표식이 붙은 요소를 2초간 강조한다
import { useSyncExternalStore } from "react";
import { prefersReducedMotion } from "./motion";

export const PROJECT_TAB_EVENT = "rdax:project-tab";
export interface ProjectTabDetail { projectId: string; tab: string }

let pendingTab: ProjectTabDetail | null = null;
const view: { projectId: string; tab: string; stageId: string; selectedId: string } = { projectId: "", tab: "", stageId: "", selectedId: "" };

export function requestProjectTab(projectId: string, tab: string): void {
  if (!projectId || !tab) return;
  pendingTab = { projectId, tab };
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent<ProjectTabDetail>(PROJECT_TAB_EVENT, { detail: pendingTab }));
}

/** 과제 작업실이 처음 뜰 때 한 번 꺼낸다 (코파일럿이 먼저 요청한 탭) */
export function takePendingTab(projectId: string): string {
  if (pendingTab && pendingTab.projectId === projectId) {
    const t = pendingTab.tab;
    pendingTab = null;
    return t;
  }
  return "";
}

export const VIEW_CHANGE_EVENT = "rdax:view-change";

export function reportProjectView(projectId: string, tab: string, stageId = "", selectedId = ""): void {
  const changed = view.projectId !== projectId || view.tab !== tab;
  // 4.2.0: 하위 탭이 바뀌면 텔레메트리가 직전 체류를 먼저 보낸다
  if (changed && typeof window !== "undefined") window.dispatchEvent(new CustomEvent(VIEW_CHANGE_EVENT, { detail: { projectId, tab } }));
  view.projectId = projectId;
  view.tab = tab;
  view.stageId = stageId;
  view.selectedId = selectedId;
}

export function currentProjectView(projectId: string): { tab: string; stageId: string; selectedId: string } {
  return view.projectId === projectId ? { tab: view.tab, stageId: view.stageId, selectedId: view.selectedId } : { tab: "", stageId: "", selectedId: "" };
}

const HL_CLASS = "copilot-hl";
const HL_MS = 2000;

/** data-hl="id" 요소가 나타날 때까지 잠깐 기다렸다가 스크롤하고 2초간 강조한다 */
export function flashHighlight(id: string, waitMs = 3500): void {
  if (!id || typeof document === "undefined") return;
  const started = Date.now();
  const sel = `[data-hl="${id.replace(/["\\]/g, "")}"]`;
  const tryOnce = () => {
    const el = document.querySelector<HTMLElement>(sel);
    if (el) {
      el.scrollIntoView({ block: "center", behavior: prefersReducedMotion() ? "auto" : "smooth" });
      el.classList.add(HL_CLASS);
      window.setTimeout(() => el.classList.remove(HL_CLASS), HL_MS);
      return;
    }
    if (Date.now() - started < waitMs) window.setTimeout(tryOnce, 150);
  };
  window.setTimeout(tryOnce, 60);
}

// ---------------------------------------------------------------- 3.2.0 내 업무 데스크 → 코파일럿 직결
//  · 데스크의 명령 칩 · 카드 AI 버튼은 문장만 코파일럿에 넘긴다. 실행은 코파일럿 도구의 권한 검사 · 확인 버튼을 그대로 거친다
//  · "빠른 조사: " 처럼 콜론으로 끝나는 문장은 보내지 않고 입력창에 채워 이어 쓰게 한다
export const COPILOT_ASK_EVENT = "rdax:copilot-ask";
export interface CopilotAskDetail { prompt: string; send: boolean }

/** 코파일럿이 받았으면 true. 아직 준비되지 않았으면(늦게 불러오는 중) false 이므로 부른 쪽은 적은 글을 지우지 않는다 */
export function askCopilot(prompt: string): boolean {
  const p = (prompt || "").trim() ? prompt : "";
  if (!p || typeof window === "undefined") return false;
  const send = !/:\s*$/.test(p);
  return !window.dispatchEvent(new CustomEvent<CopilotAskDetail>(COPILOT_ASK_EVENT, { detail: { prompt: p, send }, cancelable: true }));
}

export function onCopilotAsk(fn: (d: CopilotAskDetail) => void): () => void {
  const h = (e: Event) => { e.preventDefault(); fn((e as CustomEvent<CopilotAskDetail>).detail); };
  window.addEventListener(COPILOT_ASK_EVENT, h);
  return () => window.removeEventListener(COPILOT_ASK_EVENT, h);
}

// ---------------------------------------------------------------- 4.2.0 능동형 코파일럿 · 서버 푸시(WS copilot_proactive) 전달
//  · 서버는 본인(owner)에게만 보낸다. App 의 이벤트 스트림이 받아 코파일럿에 넘기고, 코파일럿은 같은 화면일 때만 제자리 승격한다
export const PROACTIVE_UPDATE_EVENT = "rdax:copilot-proactive";
export interface ProactiveUpdateDetail { route?: string; project_id?: string; tab?: string; state_hash?: string; payload?: unknown }

export function emitProactiveUpdate(e: ProactiveUpdateDetail): void {
  if (!e || typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<ProactiveUpdateDetail>(PROACTIVE_UPDATE_EVENT, { detail: e }));
}

export function onProactiveUpdate(fn: (d: ProactiveUpdateDetail) => void): () => void {
  const h = (e: Event) => fn((e as CustomEvent<ProactiveUpdateDetail>).detail);
  window.addEventListener(PROACTIVE_UPDATE_EVENT, h);
  return () => window.removeEventListener(PROACTIVE_UPDATE_EVENT, h);
}

// ---------------------------------------------------------------- 4.19.0 호출 단추 ↔ 코파일럿
//  · 모바일 호출 단추는 머리줄에 늘 있다(떠 있는 단추 제거). 코파일럿은 열림 · 건수만 알려 주고 단추는 그것만 그린다
//  · 코파일럿은 늦게 불러오므로(lazy) 먼저 누른 요청을 기억했다가 준비되면 연다
export interface CopilotStatus { open: boolean; count: number; sending: boolean; docked: boolean }
let status: CopilotStatus = { open: false, count: 0, sending: false, docked: false };
const statusSubs = new Set<() => void>();
export function publishCopilotStatus(next: CopilotStatus): void {
  if ((Object.keys(next) as (keyof CopilotStatus)[]).every((k) => next[k] === status[k])) return;
  status = next;
  statusSubs.forEach((f) => f());
}
export function useCopilotStatus(): CopilotStatus {
  return useSyncExternalStore((f) => { statusSubs.add(f); return () => { statusSubs.delete(f); }; }, () => status);
}

let openRequested = false;
const openSubs = new Set<() => void>();
export function openCopilot(): void {
  openRequested = !openSubs.size;
  openSubs.forEach((f) => f());
}
export function onOpenCopilot(fn: () => void): () => void {
  openSubs.add(fn);
  if (openRequested) { openRequested = false; fn(); }
  return () => { openSubs.delete(fn); };
}

/** 모바일 「내 AI 연결」 빠른 확인 시트 열기 (코파일럿 머리의 「연결 정보」 · 더보기) */
export const AI_CONNECTION_EVENT = "rdax:ai-connection";
export const openAiConnection = () => window.dispatchEvent(new Event(AI_CONNECTION_EVENT));
