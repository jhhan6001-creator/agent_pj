// Engine 3.0.0 / Platform 3.0.0 · 전역 코파일럿 ↔ 화면 연결
//  · 코파일럿이 과제 하위 탭을 열라고 하면: 이미 열린 과제는 이벤트로, 아직 안 열린 과제는 대기 값으로 전달한다
//  · 화면은 지금 보고 있는 하위 탭 · 선택 항목을 알려 준다 (코파일럿 view_context)
//  · 이동 뒤 data-hl 표식이 붙은 요소를 2초간 강조한다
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

export function reportProjectView(projectId: string, tab: string, stageId = "", selectedId = ""): void {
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
      el.scrollIntoView({ block: "center", behavior: "smooth" });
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

export function askCopilot(prompt: string): void {
  const p = (prompt || "").trim() ? prompt : "";
  if (!p || typeof window === "undefined") return;
  const send = !/:\s*$/.test(p);
  window.dispatchEvent(new CustomEvent<CopilotAskDetail>(COPILOT_ASK_EVENT, { detail: { prompt: p, send } }));
}

export function onCopilotAsk(fn: (d: CopilotAskDetail) => void): () => void {
  const h = (e: Event) => fn((e as CustomEvent<CopilotAskDetail>).detail);
  window.addEventListener(COPILOT_ASK_EVENT, h);
  return () => window.removeEventListener(COPILOT_ASK_EVENT, h);
}
