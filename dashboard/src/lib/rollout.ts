// Platform 4.91.0 · 운영 전환 상태 (5.0 단위 14, ADR 091)
//  · 서버 GET /api/me/rollout 를 한 번 받아 여러 화면이 함께 쓴다(메뉴 · 코파일럿 패널 · 안내 띠)
//  · classic = 이전 화면. 5.0 에서 생긴 화면 요소(오른쪽 「내 작업」 갈래 · 나의 워크스페이스 메뉴 등)를 숨길 뿐, 자료는 그대로 둔다
//  · 운영자가 바꾸면 설정 변경 알림(rollout)으로, 본인이 바꾸면(ui) 곧바로 다시 읽는다. 그 밖에는 보고 있는 동안 2분마다
import { useEffect, useSyncExternalStore } from "react";
import { rolloutApi, type MyRollout } from "../api/rollout";

const EVERY_MS = 120_000;
export const NEW_UI: MyRollout = { classic: false, forced: false, why: "", choice: null, paused: [], in_pilot: false };
let state: MyRollout = NEW_UI;
let owner = "";
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((f) => f());

export async function reloadRollout(): Promise<void> {
  const who = owner;
  try {
    const next = await rolloutApi.mine();
    if (who !== owner) return; // 그사이 계정이 바뀌었다
    state = next;
  } catch {
    return; // 못 읽으면 종전 화면을 유지한다(새 화면을 갑자기 닫지 않는다)
  }
  tell();
}

export function setRollout(next: MyRollout): void { state = next; tell(); }

/** App 에서 한 번만 부른다. account: 로그인 계정(바뀌면 앞 사람의 상태를 먼저 비운다) */
export function useRolloutFeed(account: string): void {
  useEffect(() => {
    owner = account;
    state = NEW_UI;
    tell();
    if (!account) return;
    const ask = () => { if (document.visibilityState === "visible") void reloadRollout(); };
    ask();
    const timer = window.setInterval(ask, EVERY_MS);
    const changed = (e: Event) => { const k = (e as CustomEvent<string>).detail; if (k === "rollout" || k === "ui") void reloadRollout(); };
    document.addEventListener("visibilitychange", ask);
    window.addEventListener("rdax:settings", changed);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", ask); window.removeEventListener("rdax:settings", changed); };
  }, [account]);
}

const subscribe = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; };
export const useRollout = (): MyRollout => useSyncExternalStore(subscribe, () => state);
/** 이 기능의 새 쓰기가 나에게 멈췄는지 */
export const isPaused = (r: MyRollout, key: string) => r.paused.some((p) => p.key === key);
