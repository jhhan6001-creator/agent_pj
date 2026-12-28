// Platform 4.47.0 홈 화면 설치 안내 (모바일 UI/UX 검토 1단계)
//  · Android Chrome 이 보내는 설치 제안(beforeinstallprompt)을 앱이 뜨자마자 받아 둔다. 「더보기」의 카드가 그 제안을 띄운다
//  · iPhone 은 설치 제안이 없다. Safari 공유 단추 → 「홈 화면에 추가」 순서를 그림 없이 두 줄로 안내한다
//  · 이미 홈 화면 앱(standalone)으로 열었으면 아무것도 보이지 않는다
import { useEffect, useState } from "react";

interface InstallPrompt extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}
export type InstallState = "installed" | "prompt" | "ios" | "manual";

let deferred: InstallPrompt | null = null;
let installed = false;
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());

if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferred = e as InstallPrompt; emit(); });
  window.addEventListener("appinstalled", () => { installed = true; deferred = null; emit(); });
}

export function isStandalone(): boolean {
  if (typeof window === "undefined") return false;
  return installed || window.matchMedia?.("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;
}

/** iPhone · iPad(데스크톱 모드 포함) — 순수 함수 */
export function isIosAgent(ua: string, touchPoints = 0): boolean {
  return /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && touchPoints > 1);
}

/** 지금 보여 줄 안내 — 순수 함수 */
export function installState(standalone: boolean, hasPrompt: boolean, ios: boolean): InstallState {
  if (standalone) return "installed";
  if (hasPrompt) return "prompt";
  return ios ? "ios" : "manual";
}

export function useInstall(): { state: InstallState; install: () => Promise<boolean> } {
  const [, setN] = useState(0);
  useEffect(() => { const f = () => setN((n) => n + 1); subs.add(f); return () => { subs.delete(f); }; }, []);
  const ios = typeof navigator !== "undefined" && isIosAgent(navigator.userAgent, navigator.maxTouchPoints);
  const state = installState(isStandalone(), !!deferred, ios);
  const install = async () => {
    const p = deferred;
    if (!p) return false;
    deferred = null;
    await p.prompt();
    const { outcome } = await p.userChoice;
    if (outcome === "accepted") installed = true;
    emit();
    return outcome === "accepted";
  };
  return { state, install };
}
