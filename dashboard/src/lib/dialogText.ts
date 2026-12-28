// Platform 4.30.0 · 과제 대화의 AI 답을 읽기 좋게 나누는 순수 함수 (ADR 050)
// 개요서를 고친 답은 서버(core/project_dialog.py brief_reply)가 「• 항목: 값」 줄로 적어 보낸다. 화면은 그 줄을 항목 표로 보인다.
// 줄 모양이 다르면 null 을 돌려주고, 화면은 받은 글을 그대로 보인다.
export interface BriefAnswer {
  /** 항목 줄이 없는 답(처음 쓴 개요서)의 첫 문장 */
  lead: string;
  /** 바뀐 항목과 새 값 */
  rows: { label: string; value: string }[];
  /** 바뀌었지만 답에 값이 적히지 않은 항목 */
  more: string[];
  /** AI가 확인하고 싶은 점 */
  asks: string[];
}

export function splitBriefAnswer(text: string, changes: { label: string }[] = []): BriefAnswer | null {
  const rows: BriefAnswer["rows"] = [];
  let asks: string[] = [];
  for (const line of text.split("\n")) {
    const hit = /^•\s*([^:]+):\s*(.+)$/.exec(line.trim());
    if (hit) { rows.push({ label: hit[1].trim(), value: hit[2].trim() }); continue; }
    const q = /^AI가 확인하고 싶은 점:\s*(.+)$/.exec(line.trim());
    if (q) asks = q[1].split(" — ")[0].split(" / ").map((x) => x.trim()).filter(Boolean);
  }
  if (!rows.length) return asks.length ? { lead: text.split("\n")[0].trim(), rows, more: [], asks } : null;
  const said = new Set(rows.map((r) => r.label));
  return { lead: "", rows, more: changes.map((c) => c.label).filter((l) => !said.has(l)), asks };
}

/** 뒤에 다른 문장을 이어 붙일 글. 서버가 보낸 이유는 마침표가 있을 때도 없을 때도 있다 */
export const sentence = (text: string) => { const t = text.trim(); return !t || /[.!?…]$/.test(t) ? t : `${t}.`; };

/** 지시 하나와 그에 딸린 답을 한 묶음으로. 앞에 지시가 없는 답은 저희끼리 한 묶음이 된다 */
export function turnsOf<T extends { role: string }>(items: T[]): T[][] {
  const out: T[][] = [];
  for (const m of items) {
    if (m.role === "user" || !out.length) out.push([m]);
    else out[out.length - 1].push(m);
  }
  return out;
}
