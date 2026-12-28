// Platform 4.19.0 · 이동과 복귀(계획 5장): 방문 기록 한 칸마다 스크롤 · 누른 행 · 화면 상태를 기억한다.
//   앞으로 가면 새 화면의 제목, 뒤로 가면 떠났던 자리로 돌아온다. 이 탭(sessionStorage)에만 남고 대화 · 연구 원문은 담지 않는다.
import { useEffect, useState } from "react";
import { focusPageTitle } from "../hooks/useDialogFocus";

export type NavKind = "load" | "push" | "back" | "direct";
interface Entry { y?: number; row?: number; view?: Record<string, string> }
const STORE = "rdax.nav";
const MAX = 40;

let kind: NavKind = "load";
let current = "";
let seq = 0;

const store = (): Record<string, Entry> => { try { return JSON.parse(sessionStorage.getItem(STORE) || "{}"); } catch { return {}; } };
function patch(key: string, p: Entry) {
  if (!key) return;
  const all = store();
  const next = { ...all[key], ...p };
  delete all[key]; // 최근 것이 뒤로 가게
  all[key] = next;
  const keys = Object.keys(all);
  keys.slice(0, Math.max(0, keys.length - MAX)).forEach((k) => delete all[k]);
  try { sessionStorage.setItem(STORE, JSON.stringify(all)); } catch { /* 저장 공간 없음: 복귀만 못 한다 */ }
}
const stateKey = (): string => (history.state && typeof history.state.rdaxKey === "string" ? history.state.rdaxKey : "");
const newKey = () => `${Date.now().toString(36)}-${++seq}`;
const tag = (from: string) => { current = newKey(); history.replaceState({ ...history.state, rdaxKey: current, rdaxFrom: from }, ""); };

/** 휴대폰에서는 body 가 스크롤 상자(가로 넘침 막기)라 창 스크롤 값이 늘 0 이다 → 둘을 함께 읽고 쓴다 */
export const pageScroll = () => Math.max(window.scrollY, document.body.scrollTop);
export const scrollPage = (y: number) => { window.scrollTo(0, y); if (Math.abs(window.scrollY - y) > 1) document.body.scrollTop = y; };

/** 행 이름을 그대로 저장하지 않으려고 짧은 숫자로만 남긴다 */
function rowId(el: Element): number {
  const s = `${el.tagName}|${(el.getAttribute("aria-label") || el.textContent || "").trim().slice(0, 120)}`;
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0;
  return h;
}
const CLICKABLE = "a[href], button, [role=button], [role=row][tabindex], tr[tabindex]";

export const navKind = () => kind;
/** 지금 화면을 연 직전 화면의 해시(# 없이). 직접 링크면 빈 문자열 */
export const cameFrom = (): string => (typeof history.state?.rdaxFrom === "string" ? history.state.rdaxFrom : "");

/** 현재 칸의 스크롤 · 마지막으로 누른 본문 요소를 적는다 */
export function rememberPlace() {
  const a = document.activeElement;
  const row = a && a !== document.body && a.closest("main") && a.matches(CLICKABLE) ? rowId(a) : undefined;
  patch(current, { y: Math.round(pageScroll()), ...(row === undefined ? {} : { row }) });
}

/** 앱 시작: 이전 칸이면(새로고침 · 다른 사이트에서 뒤로) 그 자리를 되살린다 */
export function initNav() {
  history.scrollRestoration = "manual";
  const k = stateKey();
  if (k) { current = k; settle("load"); } else tag("");
  const save = () => rememberPlace();
  window.addEventListener("pagehide", save);
  return () => window.removeEventListener("pagehide", save);
}

/** 앱 안에서 연 이동. 주소를 바꾸고 새 칸을 만든다 */
export function pushNav(hash: string, replace = false) {
  const from = location.hash.slice(1);
  if (!replace) rememberPlace();
  if (replace) history.replaceState(history.state, "", `#${hash}`);
  else { history.pushState(null, "", `#${hash}`); tag(from.split("?")[0] || "home"); }
  kind = "push";
}

/** hashchange · popstate: 되돌아온 칸인지, 새 주소(직접 링크)인지 가린다 */
export function arriveNav(oldUrl = ""): NavKind | null {
  const k = stateKey();
  if (k && k === current) return null;
  rememberPlace();
  if (k) { current = k; kind = "back"; } else { tag((oldUrl.split("#")[1] ?? "").split("?")[0] || (oldUrl ? "home" : "")); kind = "direct"; }
  return kind;
}

let stop: (() => void) | undefined;
/** 화면을 옮겨 자리를 잡는 중인지 */
export const settling = () => !!stop;
/** 화면이 그려진 뒤 자리를 잡는다. 사람이 먼저 스크롤하거나 초점을 옮기면 그만둔다 */
export function settle(how: NavKind) {
  stop?.();
  const e = how === "back" || how === "load" ? store()[current] : undefined;
  const y = e?.y ?? 0;
  if (!e) { window.scrollTo(0, 0); document.body.scrollTop = 0; }
  const before = document.activeElement;
  const t0 = performance.now();
  let raf = 0;
  let focused = how === "load";
  const end = () => { cancelAnimationFrame(raf); EVENTS.forEach((n) => window.removeEventListener(n, end)); stop = undefined; };
  const EVENTS = ["wheel", "touchstart", "keydown", "pointerdown"] as const;
  EVENTS.forEach((n) => window.addEventListener(n, end, { passive: true }));
  const step = () => {
    const main = document.querySelector("main");
    const late = performance.now() - t0 > 2500;
    const ready = !!main && !main.querySelector("[data-page-loading]");
    if (ready && y) scrollPage(y);
    if (ready && !focused) {
      const a = document.activeElement;
      if (a !== before && a !== document.body && a !== null) focused = true; // 화면이 스스로 초점을 잡았다
      else {
        const row = e?.row === undefined ? undefined
          : Array.from(main!.querySelectorAll<HTMLElement>(CLICKABLE)).find((n) => n.offsetParent && rowId(n) === e.row);
        if (row) { row.focus({ preventScroll: true }); focused = true; }
        else if (e?.row === undefined ? main!.querySelector("h1, h2") : late) { focusPageTitle(); focused = true; }
      }
    }
    const placed = !y || Math.abs(pageScroll() - y) < 2;
    if ((ready && focused && placed) || late) { end(); return; }
    raf = requestAnimationFrame(step);
  };
  stop = end;
  raf = requestAnimationFrame(step);
}

/** 방문 칸마다 기억하는 화면 상태(고른 탭 · 필터). 새로 들어오면 기본값, 뒤로 오면 떠날 때 값 */
export function useEntryState<T extends string>(name: string, initial: T | (() => T)): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => (store()[current]?.view?.[name] as T | undefined) ?? (typeof initial === "function" ? (initial as () => T)() : initial));
  useEffect(() => { patch(current, { view: { ...store()[current]?.view, [name]: v } }); }, [name, v]);
  return [v, setV];
}

/** 이 탭 안에서 유지하는 화면 상태(달력 기준일 · 필터) */
export function useSessionState(key: string, initial: string): [string, (v: string) => void] {
  const [v, setV] = useState(() => { try { return sessionStorage.getItem(key) ?? initial; } catch { return initial; } });
  useEffect(() => { try { sessionStorage.setItem(key, v); } catch { /* ignore */ } }, [key, v]);
  return [v, setV];
}

/** 연 곳이 첫 화면이면 뒤로 가서 그 행으로, 아니면 첫 화면을 새로 연다 */
export function backToHome() {
  if (cameFrom() === "home") history.back();
  else location.hash = "home";
}
