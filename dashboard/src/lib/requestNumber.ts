// Platform 4.79.0 · 공통 요청 번호 (5.0 설계안 작업 단위 04 · 13장 3절, ADR 079)
//  · 조작 한 번에 번호 하나. 같은 화면 · 같은 대상 · 같은 내용을 다시 보내면(두 번 누름 · 응답을 못 받고 다시 누름 ·
//    새로 고친 뒤 다시 누름) 같은 번호를 실어 보내고, 서버는 처음 접수한 작업을 돌려준다(repeated)
//  · 그 번호로 선 작업이 끝났으면 다음 전송은 새 번호 = 일부러 다시 시키는 일은 새 작업
//  · 탭 저장소(sessionStorage)에는 내용 대신 지문만 둔다. 계정이 바뀌면 rdax.* 탭 저장값은 모두 지워진다(ADR 078)
const KEY = "rdax.pendingReq";
const TTL_MS = 15 * 60 * 1000;
const MAX = 40;

interface Pending { id: string; at: number; job?: string }
type Book = Record<string, Pending>;

/** 문자열 지문 (FNV-1a 32비트 두 벌). 내용을 저장하지 않으려는 용도이며 보안용이 아니다 */
export function digest(text: string): string {
  let a = 0x811c9dc5, b = 0x01000193 ^ text.length;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    a = Math.imul(a ^ c, 0x01000193) >>> 0;
    b = Math.imul(b ^ c, 0x5bd1e995) >>> 0;
  }
  return a.toString(16).padStart(8, "0") + b.toString(16).padStart(8, "0");
}

export function newRequestId(): string {
  const bytes = new Uint8Array(10);
  try { crypto.getRandomValues(bytes); } catch { for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256); }
  return "rq_" + Array.from(bytes, (x) => x.toString(16).padStart(2, "0")).join("");
}

const slot = (form: string, scope: string, content: string) => digest(`${form}\u0001${scope}\u0001${content.trim()}`);

function read(): Book {
  try { const v = JSON.parse(sessionStorage.getItem(KEY) || "{}"); return v && typeof v === "object" ? v : {}; } catch { return {}; }
}
function write(book: Book): void {
  const now = Date.now();
  const kept = Object.entries(book).filter(([, p]) => p && now - p.at < TTL_MS)
    .sort((x, y) => y[1].at - x[1].at).slice(0, MAX);
  try { sessionStorage.setItem(KEY, JSON.stringify(Object.fromEntries(kept))); } catch { /* 저장 못 해도 번호는 이번 전송에 쓴다 */ }
}

/** 이 조작의 요청 번호. jobFinished(job_id) 가 true 면 그 작업은 끝났으니 새 번호를 준다 — 순수 판단은 pickRequestId */
export function pickRequestId(book: Book, key: string, now: number, jobFinished: (jobId: string) => boolean,
  make: () => string = newRequestId): { id: string; reused: boolean } {
  const p = book[key];
  if (p && now - p.at < TTL_MS && !(p.job && jobFinished(p.job))) return { id: p.id, reused: true };
  return { id: make(), reused: false };
}

export function requestIdFor(form: string, scope: string, content: string,
  jobFinished: (jobId: string) => boolean = () => false): string {
  const book = read();
  const key = slot(form, scope, content);
  const { id, reused } = pickRequestId(book, key, Date.now(), jobFinished);
  book[key] = { id, at: reused ? book[key].at : Date.now(), job: reused ? book[key].job : undefined };
  write(book);
  return id;
}

/** 서버가 접수한 작업 번호를 적어 둔다. 그 작업이 끝나면 같은 내용도 새 작업으로 보낸다 */
export function noteRequestJob(form: string, scope: string, content: string, jobId: string | undefined): void {
  if (!jobId) return;
  const book = read();
  const key = slot(form, scope, content);
  if (book[key]) { book[key] = { ...book[key], job: jobId }; write(book); }
}
