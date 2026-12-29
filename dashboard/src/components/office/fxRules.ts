// Platform 4.59.0 라이브 오피스 이펙트 규칙 (ADR 061): 상태가 바뀐 순간만 골라낸다. 순수 함수
import type { AgentLive } from "./agents";

type Live = Record<string, Pick<AgentLive, "state" | "status" | "at" | "projectId">>;
export type OfficeShot = { kind: "start" | "done"; id: string } | { kind: "handoff"; from: string; id: string };

const BUSY = new Set(["working", "review", "research"]);
/** 앞사람이 끝낸 지 이 안에 같은 과제를 다음 사람이 이어받으면 넘겨준 것으로 본다 */
const HANDOFF_MS = 20_000;
const WAIT_MS = 15 * 60 * 1000;

/** 이번에 바뀐 것. 일을 시작함 · 통과함 · 같은 과제를 이어받음. 시간이 지나 쉬게 된 것과 처음 읽은 상태는 넣지 않는다 */
export function officeShots(prev: Live, next: Live): OfficeShot[] {
  const out: OfficeShot[] = [], given = new Set<string>();
  const ids = Object.keys(next).filter((id) => prev[id]);
  for (const id of ids) if (BUSY.has(prev[id].state) && next[id].state === "idle" && next[id].status === "passed") out.push({ kind: "done", id });
  for (const id of ids) {
    const n = next[id];
    if (BUSY.has(prev[id].state) || !BUSY.has(n.state)) continue;
    out.push({ kind: "start", id });
    const from = ids.find((o) => o !== id && !given.has(o) && next[o].status === "passed" && !!n.projectId && next[o].projectId === n.projectId
      && Math.abs(Date.parse(n.at) - Date.parse(next[o].at)) <= HANDOFF_MS);
    if (from) { given.add(from); out.push({ kind: "handoff", from, id }); }
  }
  return out;
}

/** 쉬고 있지만 순번이나 승인을 기다리는 에이전트. 15분이 지나면 표시를 뗀다 */
export const isWaiting = (l: Live[string], now: number): boolean =>
  l.state === "idle" && (l.status === "queued" || l.status === "waiting") && now - Date.parse(l.at) < WAIT_MS;
