// Platform 4.59.0 라이브 오피스 이펙트 규칙 (ADR 061): 서류를 넘겨받은 순간과 기다리는 사람을 골라낸다. 순수 함수
//  4.60.0: 시작 · 통과는 진행표(crew.ts)가 그 자리에 닿은 순간에 알린다
import type { AgentLive } from "./agents";

type Live = Record<string, Pick<AgentLive, "state" | "status" | "at" | "projectId">>;

const BUSY = new Set(["working", "review", "research"]);
/** 앞사람이 끝낸 지 이 안에 같은 과제를 다음 사람이 이어받으면 넘겨준 것으로 본다 */
const HANDOFF_MS = 20_000;
const WAIT_MS = 15 * 60 * 1000;

/** 이번에 같은 과제를 이어받은 사람과 넘긴 사람. 처음 읽은 상태는 넣지 않는다 */
export function handoffs(prev: Live, next: Live): { from: string; id: string }[] {
  const out: { from: string; id: string }[] = [], ids = Object.keys(next).filter((id) => prev[id]);
  for (const id of ids) {
    const n = next[id];
    if (BUSY.has(prev[id].state) || !BUSY.has(n.state)) continue;
    const from = ids.find((o) => o !== id && !out.some((g) => g.from === o) && next[o].status === "passed" && !!n.projectId && next[o].projectId === n.projectId
      && Math.abs(Date.parse(n.at) - Date.parse(next[o].at)) <= HANDOFF_MS);
    if (from) out.push({ from, id });
  }
  return out;
}

/** 쉬고 있지만 순번이나 승인을 기다리는 에이전트. 15분이 지나면 표시를 뗀다 */
export const isWaiting = (l: Live[string], now: number): boolean =>
  l.state === "idle" && (l.status === "queued" || l.status === "waiting") && now - Date.parse(l.at) < WAIT_MS;
