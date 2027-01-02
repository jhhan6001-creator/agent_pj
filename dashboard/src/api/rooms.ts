// Platform 4.83.0 · 나의 워크스페이스 주소 (5.0 단위 05, ADR 083). 공용 client.ts 와 파일을 나눠 병렬 작업과 겹치지 않게 한다
import { checkSession, onFetchFailure } from "../lib/apiClient";
import { noteRequestJob, requestIdFor } from "../lib/requestNumber";
import type { Memory, MemoryMode, Room, RoomKind, RoomView, Turn } from "../lib/rooms";
import { API_BASE_URL, ApiError, SESSION_EXPIRED, devRole } from "./client";

async function call<T>(method: string, url: string, body?: unknown, requestId?: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (devRole()) headers["X-Dev-Role"] = devRole();
  if (requestId) headers["X-Request-Id"] = requestId; // ADR 079: 같은 조작은 같은 번호 → 방 · 질문은 한 번만 접수
  let res: Response;
  try {
    res = await fetch(API_BASE_URL + url, { method, credentials: "same-origin", headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch {
    onFetchFailure();
    throw new Error(SESSION_EXPIRED);
  }
  if (checkSession(res, url)) throw new Error(SESSION_EXPIRED);
  if (!res.ok) {
    let detail: any = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* 글 그대로 */ }
    const msg = typeof detail === "string" ? detail : typeof detail?.message === "string" ? detail.message : "처리하지 못했습니다.";
    throw new ApiError(msg, res.status, detail);
  }
  return res.json() as Promise<T>;
}

const enc = encodeURIComponent;
type Sent = { room?: Room; user: Turn | null; assistant: Turn; repeated: boolean };

/** 답이 끝난 답 자리. 그 뒤 같은 글을 다시 보내면 일부러 다시 묻는 것이므로 새 번호를 쓴다 */
const finished = new Set<string>();
export const markTurnFinished = (turnId: string) => { finished.add(turnId); };
const done = (j: string) => finished.has(j);

/** 한 번만 접수: 같은 조작 · 같은 내용이면 같은 번호. 서버가 연 답 자리 번호를 적어 둔다 */
async function once<T extends Sent>(form: string, scope: string, content: string, run: (rid: string) => Promise<T>): Promise<T> {
  const out = await run(requestIdFor(form, scope, content, done));
  noteRequestJob(form, scope, content, out.assistant?.turn_id);
  return out;
}

export const rooms = {
  list: (p: { view?: string; q?: string; since?: string } = {}) =>
    call<{ rooms: Room[] }>("GET", `/api/me/rooms?view=${enc(p.view || "active")}&q=${enc(p.q || "")}&since=${enc(p.since || "")}`),
  resume: () => call<RoomView | { room: null }>("GET", "/api/me/rooms/resume"),
  get: (id: string) => call<RoomView>("GET", `/api/me/rooms/${enc(id)}`),
  start: (text: string, kind: RoomKind) =>
    once("me.room.new", kind, text, (rid) => call<Sent & { room: Room }>("POST", "/api/me/rooms", { text, kind }, rid)),
  send: (id: string, text: string, parentId: string) =>
    once("me.room.send", `${id}:${parentId}`, text, (rid) => call<Sent>("POST", `/api/me/rooms/${enc(id)}/turns`, { text, parent_id: parentId }, rid)),
  turn: (id: string, turnId: string) => call<{ turn: Turn }>("GET", `/api/me/rooms/${enc(id)}/turns/${enc(turnId)}`),
  regenerate: (id: string, turnId: string, exclude: string[] = []) =>
    once("me.room.regen", `${id}:${turnId}`, exclude.join(","),
      (rid) => call<Sent>("POST", `/api/me/rooms/${enc(id)}/turns/${enc(turnId)}/regenerate`, { exclude_memory_ids: exclude }, rid)),
  edit: (id: string, turnId: string, text: string) =>
    once("me.room.edit", `${id}:${turnId}`, text, (rid) => call<Sent>("POST", `/api/me/rooms/${enc(id)}/turns/${enc(turnId)}/edit`, { text }, rid)),
  select: (id: string, turnId: string) => call<RoomView>("POST", `/api/me/rooms/${enc(id)}/turns/${enc(turnId)}/select`),
  fork: (id: string, turnId: string) => call<RoomView>("POST", `/api/me/rooms/${enc(id)}/turns/${enc(turnId)}/fork`),
  stop: (id: string, turnId: string) => call<{ stopped: boolean }>("POST", `/api/me/rooms/${enc(id)}/turns/${enc(turnId)}/stop`),
  patch: (id: string, p: Partial<{ title: string; pinned: boolean; archived: boolean; memory_mode: MemoryMode; kind: RoomKind }>) =>
    call<{ room: Room }>("PATCH", `/api/me/rooms/${enc(id)}`, p),
  remove: (id: string, purge = false) => call<{ deleted: string; purged: boolean }>("DELETE", `/api/me/rooms/${enc(id)}?purge=${purge ? 1 : 0}`),
  restore: (id: string) => call<{ room: Room }>("POST", `/api/me/rooms/${enc(id)}/restore`),
  draft: (id: string, text: string, parentId: string) => call<{ ok: boolean }>("PUT", `/api/me/rooms/${enc(id)}/draft`, { text, parent_id: parentId }),
  read: (id: string, turnId: string) => call<{ ok: boolean }>("POST", `/api/me/rooms/${enc(id)}/read`, { turn_id: turnId }),
  exportUrl: (id: string) => `${API_BASE_URL}/api/me/rooms/${enc(id)}/export`,
  memories: (roomId = "") => call<{ memories: Memory[]; memory_rev: number }>("GET", roomId ? `/api/me/rooms/${enc(roomId)}/memories` : "/api/me/room-memories"),
  addMemory: (text: string, scope: "room" | "all", roomId: string, sourceTurnId = "") =>
    call<{ memory: Memory }>("POST", "/api/me/room-memories", { text, scope, room_id: roomId, source_turn_id: sourceTurnId }),
  patchMemory: (id: string, p: Partial<{ text: string; scope: "room" | "all"; room_id: string; active: boolean }>) =>
    call<{ memory: Memory }>("PATCH", `/api/me/room-memories/${enc(id)}`, p),
  undoMemory: (id: string) => call<{ deleted: string }>("DELETE", `/api/me/room-memories/${enc(id)}?undo=1`),
  forgetMemory: (id: string) => call<{ deleted: string }>("DELETE", `/api/me/room-memories/${enc(id)}`),
};
