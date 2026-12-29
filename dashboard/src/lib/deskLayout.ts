// 4.19.0: 첫 화면 배치 선택. 새 배치(「지금 할 일」 먼저)가 기본이고, 내 설정 › 화면에서 기존 배치로 되돌릴 수 있다 (이 브라우저에만 저장)
import { useSyncExternalStore } from "react";

export type DeskLayout = "next" | "classic";
const KEY = "rdax.deskLayout";
const subs = new Set<() => void>();
const read = (): DeskLayout => { try { return localStorage.getItem(KEY) === "classic" ? "classic" : "next"; } catch { return "next"; } };
let value = read();
if (typeof window !== "undefined") window.addEventListener("storage", e => {
  if (e.key === KEY) { value = read(); subs.forEach(f => f()); }
});

export function setDeskLayout(v: DeskLayout): void {
  value = v;
  try { localStorage.setItem(KEY, v); } catch { /* ignore */ }
  subs.forEach((f) => f());
}
export function useDeskLayout(): [DeskLayout, (v: DeskLayout) => void] {
  const v = useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => value);
  return [v, setDeskLayout];
}
