// Engine 3.0.0 / Platform 3.0.0 · 전역 코파일럿 ↔ 화면 연결
//  · 코파일럿이 과제 하위 탭을 열라고 하면: 이미 열린 과제는 이벤트로, 아직 안 열린 과제는 대기 값으로 전달한다
//  · 화면은 지금 보고 있는 하위 탭 · 선택 항목을 알려 준다 (코파일럿 view_context)
//  · 이동 뒤 data-hl 표식이 붙은 요소를 2초간 강조한다
import { useEffect, useRef, useSyncExternalStore } from "react";
import { prefersReducedMotion, takeFocus } from "./motion";

export const PROJECT_TAB_EVENT = "rdax:project-tab";
export interface ProjectTabDetail { projectId: string; tab: string }

let pendingTab: ProjectTabDetail | null = null;
const view: { projectId: string; tab: string; stageId: string; selectedId: string } = { projectId: "", tab: "", stageId: "", selectedId: "" };

export function requestProjectTab(projectId: string, tab: string): void {
  if (!projectId || !tab) return;
  pendingTab = { projectId, tab };
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent<ProjectTabDetail>(PROJECT_TAB_EVENT, { detail: pendingTab }));
}

/** 요청된 탭을 지우지 않고 본다. 그리는 도중에는 이것만 쓴다: 그리다 만 화면은 버려지고 처음부터 다시 그려진다 */
export const pendingTabFor = (projectId: string): string => (pendingTab?.projectId === projectId ? pendingTab.tab : "");

/** 과제 작업실이 붙은 뒤에 한 번 꺼낸다 (코파일럿이 먼저 요청한 탭) */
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
const HL_EVENT = "rdax:hl";

/** 4.30.0: 코파일럿이 짚은 줄(data-hl)을 「색인 + 읽는 칸」 화면이 스스로 연다 */
export function useHighlighted(onHit: (id: string) => void): void {
  const cb = useRef(onHit);
  cb.current = onHit;
  useEffect(() => {
    const h = (e: Event) => cb.current((e as CustomEvent<string>).detail);
    document.addEventListener(HL_EVENT, h);
    return () => document.removeEventListener(HL_EVENT, h);
  }, []);
}

/** data-hl="id" 요소가 나타날 때까지 잠깐 기다렸다가 스크롤하고 2초간 강조한다. 누른 단추가 화면과 함께 사라졌으면 초점도 그리로 옮긴다 */
export function flashHighlight(id: string, waitMs = 3500): void {
  if (!id || typeof document === "undefined") return;
  const started = Date.now();
  const from = document.activeElement;
  const sel = `[data-hl="${id.replace(/["\\]/g, "")}"]`;
  const tryOnce = () => {
    const el = document.querySelector<HTMLElement>(sel);
    if (el) {
      el.scrollIntoView({ block: "center", behavior: prefersReducedMotion() ? "auto" : "smooth" });
      el.classList.add(HL_CLASS);
      window.setTimeout(() => el.classList.remove(HL_CLASS), HL_MS);
      document.dispatchEvent(new CustomEvent<string>(HL_EVENT, { detail: id }));
      if (from && !from.isConnected) takeFocus(el);
      return;
    }
    if (Date.now() - started < waitMs) window.setTimeout(tryOnce, 150);
  };
  window.setTimeout(tryOnce, 60);
}

// ---------------------------------------------------------------- 3.2.0 내 업무 데스크 → 코파일럿 직결
//  · 데스크의 명령 칩 · 카드 AI 버튼은 문장만 코파일럿에 넘긴다. 실행은 코파일럿 도구의 권한 검사 · 확인 버튼을 그대로 거친다
//  · 4.19.0: 채우기와 보내기를 부르는 쪽이 정한다(문장 끝 기호로 짐작하지 않는다). 추천 · 칩 · 카드 단추는 늘 채우기만 하고,
//    사용자가 직접 써서 보낸 문장만 send 다. 누르는 것만으로 모델 호출이 나가지 않는다
export const COPILOT_ASK_EVENT = "rdax:copilot-ask";
export interface CopilotAskDetail { prompt: string; send: boolean }

/** 코파일럿이 받았으면 true. 아직 준비되지 않았으면(늦게 불러오는 중) false 이므로 부른 쪽은 적은 글을 지우지 않는다 */
export function askCopilot(prompt: string, mode: "fill" | "send" = "fill"): boolean {
  const p = (prompt || "").trim() ? prompt : "";
  if (!p || typeof window === "undefined") return false;
  return !window.dispatchEvent(new CustomEvent<CopilotAskDetail>(COPILOT_ASK_EVENT, { detail: { prompt: p, send: mode === "send" }, cancelable: true }));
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
export interface CopilotStatus { open: boolean; count: number; sending: boolean; docked: boolean; /** 보지 않은 답변 */ answers: number }
let status: CopilotStatus = { open: false, count: 0, sending: false, docked: false, answers: 0 };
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

// ---------------------------------------------------------------- 4.19.0 오른쪽 자리 교대 (상세창 480px ↔ 코파일럿)
//  · 둘 다 열려 있으면 나중에 부른 쪽만 보인다. 코파일럿은 숨을 뿐 닫히지 않으므로 답 · 인용 · 초안이 그대로다
export interface RightSlot { inspectors: number; front: "inspector" | "chat" }
let slot: RightSlot = { inspectors: 0, front: "chat" };
const slotSubs = new Set<() => void>();
function setSlot(next: RightSlot) { slot = next; slotSubs.forEach((f) => f()); }
export function enterInspector(): () => void {
  setSlot({ inspectors: slot.inspectors + 1, front: "inspector" });
  return () => setSlot({ inspectors: slot.inspectors - 1, front: slot.inspectors > 1 ? slot.front : "chat" });
}
export const chatToFront = () => { if (slot.front !== "chat") setSlot({ ...slot, front: "chat" }); };
export function useRightSlot(): RightSlot {
  return useSyncExternalStore((f) => { slotSubs.add(f); return () => { slotSubs.delete(f); }; }, () => slot);
}

// ---------------------------------------------------------------- 4.80.0 오른쪽 패널의 두 갈래 (5.0 작업 단위 11, ADR 080)
//  · 「AX 코파일럿」과 「내 작업」이 한 자리를 나눠 쓴다. 고른 갈래는 이 탭에만 남는다(계정을 바꾸면 rdax.* 탭 저장값이 지워진다)
//  · 갈래를 바꾸거나 패널을 닫아도 대화 · 작업은 그대로다. 작업을 멈추는 것은 「작업 중지」뿐이다
export type PanelTab = "chat" | "work";
const TAB_KEY = "rdax.panelTab";
let panelTab: PanelTab = (() => { try { return sessionStorage.getItem(TAB_KEY) === "work" ? "work" : "chat"; } catch { return "chat"; } })();
const tabSubs = new Set<() => void>();
export function setPanelTab(t: PanelTab): void {
  if (t === panelTab) return;
  panelTab = t;
  try { sessionStorage.setItem(TAB_KEY, t); } catch { /* ignore */ }
  tabSubs.forEach((f) => f());
}
export function usePanelTab(): PanelTab {
  return useSyncExternalStore((f) => { tabSubs.add(f); return () => { tabSubs.delete(f); }; }, () => panelTab, () => "chat" as PanelTab);
}
/** 오른쪽 패널을 「내 작업」으로 연다(홈 작업함 · 접힌 단추) */
export function openMyWork(): void {
  setPanelTab("work");
  openCopilot();
}
