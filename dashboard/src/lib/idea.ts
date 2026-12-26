// Platform 4.30.0 · 아이디어방 (ADR 050): 의견이 제안서가 되기까지의 자리와, 제안서와 의견을 잇는 규칙 (순수 함수, node 로 시험)
//  서버가 알려 주는 것만 쓴다. 어떤 의견을 보냈는지(note_ids)와 본문에 [의견 #번호] 로 적혔는지는 알 수 있지만, 뜻이 담겼는지는 알 수 없으므로 단정하지 않는다.
import type { IdeaDraft, IdeaNote, IdeaRoom } from "../api/client";
import type { StationState } from "./course";

type Who = Pick<IdeaNote, "author_name" | "author_email">;
export const noteAuthor = (n: Who) => n.author_name || n.author_email || "팀원";

export interface IdeaStep { key: "notes" | "digest" | "draft"; label: string; state: StationState; word: string; sub: string }
export interface IdeaPath {
  /** 지금 자리: 0 자유의견 · 1 내 AI 정리 · 2 제안서 초안 · 3 등록할 차례 */
  at: number; steps: IdeaStep[];
  digested: number; /** 의견을 남긴 사람 수 */ people: number; last?: IdeaNote;
  running: IdeaNote[]; stopped: IdeaNote[];
  latest?: IdeaDraft; version: number; writing?: IdeaDraft; /** 마지막 작성이 실패했을 때만 */ failed?: IdeaDraft;
  /** 최신 초안을 요청한 뒤에 올라온 의견 */ later: IdeaNote[];
}

/** 완성된 초안. 새것이 먼저 */
export const doneDrafts = (drafts: IdeaDraft[]) => drafts.filter((d) => d.status === "done").sort((a, b) => (b.version ?? 0) - (a.version ?? 0) || b.id - a.id);

export function ideaPath(room: Pick<IdeaRoom, "notes" | "drafts">): IdeaPath {
  const { notes, drafts } = room;
  const digested = notes.filter((n) => n.status === "done").length;
  const running = notes.filter((n) => n.status === "running"), stopped = notes.filter((n) => n.status === "error");
  const latest = doneDrafts(drafts)[0], writing = drafts.find((d) => d.status === "running");
  const failed = drafts[0]?.status === "error" ? drafts[0] : undefined;
  const version = latest ? latest.version ?? drafts.filter((d) => d.status === "done").length : 0;
  const n = notes.length, rest = n - digested;
  const at = latest ? 3 : writing ? 2 : !n ? 0 : digested ? 2 : 1;
  return {
    at, digested, running, stopped, latest, version, writing, failed, last: notes[n - 1],
    people: new Set(notes.map((x) => x.author_email || x.author_name)).size,
    later: latest ? notes.filter((x) => noteLink(latest, x) === "later") : [],
    steps: [
      { key: "notes", label: "자유의견", state: at === 0 ? "now" : "done", word: n ? "모으는 중" : "첫 의견을 기다립니다", sub: n ? `${n}개` : "아직 없음" },
      { key: "digest", label: "내 AI 정리", state: stopped.length ? "fix" : at === 1 ? "now" : at > 1 && digested ? "done" : "todo",
        word: stopped.length ? `멈춤 ${stopped.length}개` : running.length ? "정리 중" : !n ? "의견이 올라오면 시작합니다" : rest ? (digested ? `${rest}개 남음` : "정리 전") : "모두 정리됨",
        sub: n ? `${digested} / ${n}개` : "" },
      { key: "draft", label: "제안서 초안", state: latest ? "done" : failed ? "bad" : at === 2 ? "now" : "todo",
        word: writing ? `v${version + 1} 쓰는 중` : latest ? `v${version} 완성` : failed ? "쓰지 못함" : at === 2 ? "쓸 차례" : "아직 없음",
        sub: writing ? "쓰는 중" : latest ? `v${version}` : at === 2 ? "쓸 차례" : "" },
    ],
  };
}

/* 본문의 인용. 서버가 [의견 #번호] 로 적게 하지만 「[의견 #1, #3]」 「[의견 #1 최유나]」 「[의견 #1](최유나)」 처럼 적어 오기도 한다 */
const CITE = /\[\s*의견[^[\]\n]*#\s*\d+[^[\]\n]*\](?:\s?\(([^()\n]*)\))?/g;
const numbers = (s: string) => Array.from(s.matchAll(/#\s*(\d+)/g), (m) => Number(m[1]));

/** 본문에 인용한 의견 번호. 처음 나온 차례 */
export const citedIds = (md = ""): number[] => [...new Set(Array.from(md.matchAll(CITE), (m) => numbers(m[0].split("]")[0])).flat())];

/** 본문의 [의견 #1] 을 그 의견으로 가는 링크로 바꾼다. 괄호 하나에 여럿이면 하나씩 풀고, 이름 말고 덧붙인 말은 지우지 않는다. 코드로 적은 부분은 그대로 둔다 */
export function withCites(md: string, notes: Who[]): string {
  const names = [...new Set(notes.map(noteAuthor))].sort((a, b) => b.length - a.length);
  const bare = (s: string) => names.reduce((t, name) => t.split(name).join(" "), s).replace(/의견|#\s*\d+|[,·/]|님/g, " ").replace(/\s+/g, " ").trim();
  const link = (all: string, after?: string) => {
    if (after && /^(#|https?:)/.test(after)) return all; // 이미 링크
    const said = [bare(all.slice(1, all.indexOf("]"))), after ? bare(after) : ""].filter(Boolean).join(", ");
    return numbers(all.split("]")[0]).map((id) => `[의견 #${id}](#opinion-${id})`).join(" ") + (said ? ` (${said})` : "");
  };
  return md.split(/(```[\s\S]*?```|`[^`\n]*`)/).map((part, i) => (i % 2 ? part : part.replace(CITE, link))).join("");
}

/** 인용을 부르는 말: 「최유나 의견」. 같은 사람의 의견이 여럿이면 번호를 붙인다 */
export function citeName(id: number, notes: (Who & { id: number })[]): string {
  const n = notes.find((x) => x.id === id);
  if (!n) return "삭제된 의견";
  const who = noteAuthor(n);
  return `${who} 의견${notes.some((x) => x.id !== id && noteAuthor(x) === who) ? ` #${id}` : ""}`;
}

export type NoteLink = "cited" | "sent" | "later";
/** 이 의견과 그 초안의 사이: 본문에 인용 · 요청에 보냄 · 요청 뒤에 올라옴. 보낸 의견을 적어 두지 않은 옛 초안은 시각으로 가린다 */
export function noteLink(d: Pick<IdeaDraft, "note_ids" | "content_md" | "created_at">, n: Pick<IdeaNote, "id" | "created_at">, cited: number[] = citedIds(d.content_md)): NoteLink {
  if (cited.includes(n.id)) return "cited";
  const sent = d.note_ids?.length ? d.note_ids.includes(n.id) : Date.parse(n.created_at) <= Date.parse(d.created_at);
  return sent ? "sent" : "later";
}

/** AI가 적은 마크다운에서 글이 있는 첫 줄. 기호는 뺀다 */
export const plainLine = (s: string) => s.split(/\r?\n/).map((l) => l.replace(/^[\s#>*•-]+|\*\*/g, "").trim()).find(Boolean) ?? "";

/** 접힌 줄에 보이는 말: 쓴 사람의 글이 먼저. 글이 없으면 정리의 첫 줄, 그것도 없으면 파일 이름 */
export function noteLead(n: Pick<IdeaNote, "body" | "digest" | "files">): string {
  return n.body?.trim() || plainLine(n.digest ?? "") || n.files.map((f) => f.name).join(", ") || "내용 없는 의견";
}
