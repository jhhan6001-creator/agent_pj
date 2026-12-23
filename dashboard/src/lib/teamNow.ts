// 4.29.0 지금 누가 (서버 GET /api/team/now): 접속해 있는 사람 · 보고 있는 과제 · AI 에게 시킨 작업을 한 번만 받아 여러 화면이 함께 쓴다.
//  화면을 보고 있는 동안만 45초마다 묻고, 다른 과제로 옮기면 바로 묻는다(서버는 150초 동안 소식이 없으면 나간 것으로 본다).
import { useEffect, useSyncExternalStore } from "react";
import { api, type TeamNowPerson } from "../api/client";

export interface TeamNow { people: TeamNowPerson[]; /** 팀 전체를 볼 수 있는 계정 */ everyone: boolean }

const EVERY_MS = 45_000, STALE_MS = 150_000;
const NOBODY: TeamNow = { people: [], everyone: false };
let state = NOBODY;
let received = 0;
const listeners = new Set<() => void>();

async function load(viewing: string) {
  try {
    state = await api.teamNow(viewing);
    received = Date.now();
  } catch {
    if (state === NOBODY || Date.now() - received < STALE_MS) return;
    state = NOBODY; // 오래 끊겼으면 접속 중이라고 말하지 않는다
  }
  listeners.forEach((tell) => tell());
}

/** App 에서 한 번만 부른다. viewing: 보고 있는 과제 (과제 밖이면 빈 값) */
export function useTeamNowFeed(viewing: string, enabled: boolean): void {
  useEffect(() => {
    if (!enabled) return;
    const ask = () => { if (document.visibilityState === "visible") load(viewing); };
    ask();
    const timer = window.setInterval(ask, EVERY_MS);
    document.addEventListener("visibilitychange", ask);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", ask); };
  }, [viewing, enabled]);
}

const subscribe = (tell: () => void) => { listeners.add(tell); return () => { listeners.delete(tell); }; };
export const useTeamNow = (): TeamNow => useSyncExternalStore(subscribe, () => state);
