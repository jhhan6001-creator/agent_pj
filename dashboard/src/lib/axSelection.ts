// Platform 4.88.0 · 코파일럿에 넘길 「현재 선택」 (RD-AX 5.0 작업 단위 10, ADR 090)
//  · 과제 화면에서 고른 문단 · 행을 기억한다. 화면은 종류와 번호, 보이던 글만 넘기고 서버가 원본을 다시 읽는다(통합개발기준 2.3)
//  · 고르기만으로는 모델을 부르지 않는다(27.3). 보낼 때만 함께 간다
//  · 탭 · 과제를 옮기면 지운다: 이전 행을 끌고 가지 않는다. 끌고 가려면 코파일럿의 「고정」을 쓴다
//  · 어디에도 저장하지 않는다(브라우저 저장소에 연구 글을 남기지 않는다)
import { useEffect, useSyncExternalStore } from "react";
import { VIEW_CHANGE_EVENT } from "./copilotBus";

export interface AxSelection { projectId: string; tab: string; kind: string; id: string; text: string; label: string }

let current: AxSelection | null = null;
const subs = new Set<() => void>();
const notify = () => subs.forEach((f) => f());

export function reportSelection(s: AxSelection | null): void {
  if (s === current || (s && current && s.projectId === current.projectId && s.tab === current.tab && s.kind === current.kind
    && s.id === current.id && s.text === current.text)) return;
  current = s;
  notify();
}

export const clearSelection = () => reportSelection(null);
export const currentSelection = (): AxSelection | null => current;

export function useAxSelection(): AxSelection | null {
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => current, () => null);
}

// 탭 · 과제가 바뀌면 이전 선택을 버린다
if (typeof window !== "undefined") {
  window.addEventListener(VIEW_CHANGE_EVENT, (e) => {
    const d = (e as CustomEvent<{ projectId: string; tab: string }>).detail;
    if (current && (!d || d.projectId !== current.projectId || d.tab !== current.tab)) reportSelection(null);
  });
}

const MAX = 300;
const clip = (t: string) => t.replace(/\s+/g, " ").trim().slice(0, MAX);

/** 고를 수 있는 자리: data-ax-sel="종류:번호" (개요서 문단 등), 과제 계획의 단계 줄(data-hl="plan-stage-…") */
function markOf(el: Element | null): { el: Element; kind: string; id: string } | null {
  const hit = el?.closest("[data-ax-sel], [data-hl^='plan-stage-']");
  if (!hit) return null;
  const sel = hit.getAttribute("data-ax-sel");
  if (sel) {
    const i = sel.indexOf(":");
    return i > 0 ? { el: hit, kind: sel.slice(0, i), id: sel.slice(i + 1) } : null;
  }
  return { el: hit, kind: "plan_stage", id: (hit.getAttribute("data-hl") || "").slice("plan-stage-".length) };
}

const inCopilot = (n: Node | null) => !!(n instanceof Element ? n : n?.parentElement)?.closest(".copilot-panel, [role='dialog']");

/** 과제 작업실에 한 번 붙인다. 글을 끌어 고르거나 표시된 문단 · 행을 누르면 「현재 선택」이 바뀐다 */
export function useSelectionCapture(projectId: string, tab: string): void {
  useEffect(() => {
    if (!projectId || typeof document === "undefined") return;
    let timer = 0;
    const fromRange = () => {
      const s = window.getSelection();
      if (!s || s.isCollapsed || !s.anchorNode || inCopilot(s.anchorNode)) return;
      const text = clip(s.toString());
      if (text.length < 2) return;
      const node = s.anchorNode instanceof Element ? s.anchorNode : s.anchorNode.parentElement;
      if (!node?.closest("main, [data-ax-root]")) return;
      const m = markOf(node);
      reportSelection({ projectId, tab, kind: m?.kind || "text", id: m?.id || "screen", text, label: text.slice(0, 40) });
    };
    const onSel = () => { window.clearTimeout(timer); timer = window.setTimeout(fromRange, 300); };
    const onClick = (e: MouseEvent) => {
      const t = e.target as Element | null;
      if (!t || inCopilot(t)) return;
      const s = window.getSelection();
      if (s && !s.isCollapsed) return; // 끌어 고른 글이 먼저다
      const m = markOf(t);
      if (!m || !m.id) return;
      const text = clip((m.el as HTMLElement).innerText || m.el.textContent || "");
      if (text) reportSelection({ projectId, tab, kind: m.kind, id: m.id, text, label: m.el.getAttribute("data-ax-label") || text.slice(0, 40) });
    };
    document.addEventListener("selectionchange", onSel);
    document.addEventListener("click", onClick, true);
    return () => { window.clearTimeout(timer); document.removeEventListener("selectionchange", onSel); document.removeEventListener("click", onClick, true); };
  }, [projectId, tab]);
}
