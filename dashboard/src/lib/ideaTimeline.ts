// Platform 1.23.0: 아이디어 발전 과정(시간순 팀 기록)
//  서버가 준 시각만 쓴다 — 의견 작성(created_at), AI 정리 완료(digested_at), 제안서 요청(created_at), 초안 완성·실패(finished_at).
//  · 발의 · 정식 과제 전환 시각은 API에 없으므로 만들지 않는다.
//  · 제안서 요청에 담긴 의견은 「요청에 보냄」으로만 적는다(초안이 실제로 그 의견을 반영했는지는 알 수 없다).
//  · 같은 데이터를 다시 불러와도 항목 키가 같아 중복되지 않는다.
//  순수 함수만 둔다(node --experimental-strip-types 로 바로 시험할 수 있게 type import 만 사용).
import type { IdeaDraft, IdeaNote } from "../api/client";

export type TimelineKind = "note" | "digest" | "request" | "draft" | "draft-error";
export interface TimelineEntry {
  key: string; kind: TimelineKind; at: string; who: string; text: string;
  noteId?: number; version?: number; files?: number; photos?: number; provider?: string; noteCount?: number;
  /** 초안 완성 항목: 바로 앞 완성 버전과의 줄 비교(둘 다 있을 때만) */
  diff?: { base: number; added: number; removed: number };
}

const time = (s: string) => { const t = Date.parse(s); return Number.isFinite(t) ? t : NaN; };
const firstLine = (s: string, max = 60) => {
  const line = (s || "").split(/\r?\n/).map((x) => x.trim()).find(Boolean) ?? "";
  return line.length > max ? `${line.slice(0, max - 1)}…` : line;
};

/** 두 문서의 줄 단위 차이(LCS). 너무 긴 문서는 비교하지 않는다(null). */
export function lineDiff(prev: string, cur: string, limit = 1500): { added: number; removed: number } | null {
  const a = (prev || "").split(/\r?\n/).map((x) => x.trimEnd()).filter((x) => x.trim());
  const b = (cur || "").split(/\r?\n/).map((x) => x.trimEnd()).filter((x) => x.trim());
  if (!a.length || !b.length || a.length > limit || b.length > limit) return null;
  const n = a.length, m = b.length;
  let row = new Array<number>(m + 1).fill(0);
  for (let i = 1; i <= n; i++) {
    const next = new Array<number>(m + 1).fill(0);
    for (let j = 1; j <= m; j++) next[j] = a[i - 1] === b[j - 1] ? row[j - 1] + 1 : Math.max(row[j], next[j - 1]);
    row = next;
  }
  const same = row[m];
  return { added: m - same, removed: n - same };
}

export function buildIdeaTimeline(room: { notes: IdeaNote[]; drafts: IdeaDraft[] } | null | undefined): TimelineEntry[] {
  if (!room) return [];
  const out = new Map<string, TimelineEntry>();
  const put = (e: TimelineEntry) => { if (e.at && Number.isFinite(time(e.at)) && !out.has(e.key)) out.set(e.key, e); };
  for (const n of room.notes) {
    const files = n.files?.length ?? 0;
    const photos = n.files?.filter((f) => f.kind === "image").length ?? 0;
    put({ key: `note-${n.id}`, kind: "note", at: n.created_at, who: n.author_name || "팀원", text: firstLine(n.body) || (files ? "첨부만 올림" : ""), noteId: n.id, files, photos });
    if (n.status === "done" && n.digested_at && n.digest) {
      put({ key: `digest-${n.id}`, kind: "digest", at: n.digested_at, who: n.author_name || "팀원", text: firstLine(n.digest), noteId: n.id, provider: n.provider });
    }
  }
  const done = room.drafts.filter((d) => d.status === "done" && d.finished_at && d.content_md)
    .sort((x, y) => time(x.finished_at) - time(y.finished_at) || x.id - y.id);
  for (const d of room.drafts) {
    const v = d.version ?? 0;
    put({ key: `request-${d.id}`, kind: "request", at: d.created_at, who: d.author_name || "팀원", text: firstLine(d.feedback) || "팀 의견을 모아 다시 쓰기",
      version: v, noteCount: d.note_ids?.length ?? 0 });
    if (d.status === "done" && d.finished_at) {
      const i = done.findIndex((x) => x.id === d.id);
      const prev = i > 0 ? done[i - 1] : undefined;
      const diff = prev ? lineDiff(prev.content_md, d.content_md) : null;
      put({ key: `draft-${d.id}`, kind: "draft", at: d.finished_at, who: d.author_name || "팀원", text: "", version: v, provider: d.provider,
        diff: diff && prev ? { base: prev.version ?? 0, ...diff } : undefined });
    } else if (d.status === "error") {
      put({ key: `draft-${d.id}`, kind: "draft-error", at: d.finished_at || d.created_at, who: d.author_name || "팀원", text: firstLine(d.error || "", 80), version: v });
    }
  }
  const order: Record<TimelineKind, number> = { note: 0, digest: 1, request: 2, draft: 3, "draft-error": 3 };
  return [...out.values()].sort((x, y) => time(x.at) - time(y.at) || order[x.kind] - order[y.kind] || x.key.localeCompare(y.key));
}

/** 「12.16 09:26」 형식(사용자 기기 시간대) */
export function stamp(at: string): string {
  const d = new Date(at);
  if (Number.isNaN(d.getTime())) return "";
  const p = (x: number) => String(x).padStart(2, "0");
  return `${p(d.getMonth() + 1)}.${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
