// 4.28.0 이력 한 줄을 읽는 말로 바꾸고, 긴 글은 달라진 낱말만 가려낸다 (순수 함수, node 로 바로 시험)
import type { ChangeRow } from "../api/client";

/** 무엇을: 일정 「1차 목업」 수정 · 과제 썸네일 등록 */
export const whatText = (r: Pick<ChangeRow, "label" | "title" | "verb">): string =>
  [r.label, r.title && `「${r.title}」`, r.verb].filter(Boolean).join(" ");

export interface Piece { kind: "same" | "del" | "add"; text: string }

const MAX_CELLS = 400_000;  // 두 글의 낱말 수를 곱한 값. 넘으면 달라진 가운데를 통째로 바뀐 것으로 본다
const MIN_SAME = 0.25;      // 남은 글이 이보다 적으면 새로 쓴 글이다: 섞지 않고 앞 글 · 뒤 글로 나눠 보인다
const EDGE = 48;            // 짧게 볼 때 바뀐 곳 앞뒤로 남기는 글자

const words = (s: string) => s.match(/\S+\s*|\s+/g) ?? [];

/** 두 글에서 지운 말과 새로 쓴 말. 값이 그대로면 same 한 조각 */
export function wordDiff(before: string, after: string): Piece[] {
  const a = words(before), b = words(after);
  const out: Piece[] = [];
  const push = (kind: Piece["kind"], text: string) => {
    if (!text) return;
    const last = out[out.length - 1];
    if (last?.kind === kind) last.text += text; else out.push({ kind, text });
  };
  let head = 0, tail = 0;
  while (head < a.length && head < b.length && a[head] === b[head]) head++;
  while (tail < a.length - head && tail < b.length - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;
  const x = a.slice(head, a.length - tail), y = b.slice(head, b.length - tail);
  push("same", a.slice(0, head).join(""));
  if (x.length * y.length > MAX_CELLS) {
    push("del", x.join(""));
    push("add", y.join(""));
  } else {
    const w = y.length + 1;
    const common = new Uint16Array((x.length + 1) * w); // [i][j] 뒤에 남은 가장 긴 공통 낱말 수
    for (let i = x.length - 1; i >= 0; i--) {
      for (let j = y.length - 1; j >= 0; j--) {
        common[i * w + j] = x[i] === y[j] ? common[(i + 1) * w + j + 1] + 1 : Math.max(common[(i + 1) * w + j], common[i * w + j + 1]);
      }
    }
    for (let i = 0, j = 0; i < x.length || j < y.length;) {
      if (i < x.length && j < y.length && x[i] === y[j]) { push("same", x[i]); i++; j++; }
      else if (i < x.length && (j === y.length || common[(i + 1) * w + j] >= common[i * w + j + 1])) push("del", x[i++]);
      else push("add", y[j++]);
    }
  }
  push("same", a.slice(a.length - tail).join(""));
  const same = out.reduce((n, p) => n + (p.kind === "same" ? p.text.length : 0), 0);
  if (before && after && same < MIN_SAME * Math.max(before.length, after.length)) return [{ kind: "del", text: before }, { kind: "add", text: after }];
  return out;
}

/** 바뀐 곳과 그 앞뒤만 남긴다 */
export function briefDiff(pieces: Piece[]): Piece[] {
  if (!pieces.some((p) => p.kind !== "same")) return pieces;
  return pieces.map((p, i) => {
    if (p.kind !== "same" || p.text.length <= EDGE * 2 + 8) return p;
    const start = i > 0 ? p.text.slice(0, EDGE).trimEnd() : "", end = i < pieces.length - 1 ? p.text.slice(-EDGE).trimStart() : "";
    return { ...p, text: `${start} … ${end}` };
  });
}
