// Engine 4.22.0 · 구매 품의(통합 실행계획안 12장 · ERP-01, ADR 076)의 자료 모양과 읽는 말. 계산은 서버가 하고 여기서는 글로만 바꾼다
//  · 수량은 개, 금액은 견적 통화. 빈 값은 「미상」으로 쓰고 0으로 채우지 않는다.
//  · 보류 까닭은 줄마다 서버가 쓴 문장을 그대로 보인다.
import { tie } from "./text";

export type PurchaseGrade = { code: string; label: string; text: string };
export type PurchaseCandidate = { erp_code: string; erp_name: string; unit: string; match: "same" | "package" | "maker?" };
export type PurchaseLine = {
  key: string; name: string; mpn: string; manufacturer: string; refs: string[]; per_board: number; builds: number; margin: number; gross: number;
  available: number; stock: { pieces: number; rows: { warehouse: string; on_hand: string | null; reserved: string | null; available: string | null; how: string; pieces: string | null; used: boolean; why: string }[]; notes: string[]; as_of: string };
  incoming: { certain: number; uncertain: number; late: number; other: number; rows: { order_no: string; qty: number; due: string; class: string }[] };
  net: number; moq: number; multiple: number; suggest: number; leftover: number; alt: { net: number; suggest: number } | null;
  erp: { code: string; name: string; unit: string; per_unit: string; qty: string; candidates: PurchaseCandidate[] };
  unit_price: string | null; basis: string; supply: string | null; leftover_amount: string; prev_price: string | null; prev_diff: string | null; prev_note: string;
  lead_days: string; holds: string[];
};
export type PurchaseField = { key: string; label: string; value: string; holds: string[] };
export type PurchaseMoney = { currency: string; supply: string | null; tax: string | null; shipping: string | null; total: string | null; quote_total: string | null;
  same_as_quote: boolean; leftover: string; prev_diff: string | null };
export type PurchaseResult = {
  builds: number; needed_by: string; lines: PurchaseLine[]; money: PurchaseMoney; quote: { id: string; problems: string[]; currency: string } | null;
  quote_compare: { sorted: boolean; order: string[]; differs: string[] }; two_cases: boolean; bom_current: boolean; stock_as_of: string; grade: PurchaseGrade;
  form: { fields: PurchaseField[]; body: string; form_id: string; form_version: string; form_holds: string[]; ready: boolean }; print: string;
  codes: PurchaseCodes;
};
/** 5.0 단위 19: 품의 · 이카운트 양식에 옮길 코드를 회사 대응표와 한 줄씩 대조한 결과. 확인은 지금 줄의 지문(print)에 묶인다 */
export type PurchaseCodeRow = { kind: "item" | "vendor" | "warehouse" | "cost"; key: string; label: string; value: string;
  status: "ok" | "pick" | "missing" | "mismatch"; status_label: string; note: string };
export type PurchaseCodes = { rows: PurchaseCodeRow[]; print: string; ok: boolean; needed: boolean; confirmed: boolean; stale: boolean;
  confirmed_by: string; confirmed_at: string; left: number };
export type PurchaseQuote = { id: string; vendor: string; quote_no: string; rev?: string; date: string; currency: string; supply_total: string; tax: string; total: string; file_name?: string };
export type PurchaseCaseData = {
  title?: string; purpose?: string; builds?: number; needed_by?: string; margins?: Record<string, number>; choose?: Record<string, string>; quote_id?: string;
  form_id?: string; approval_line?: string; vendor_code?: string; warehouse?: string; quotes?: PurchaseQuote[]; bom_source?: string;
  codes_ok?: { print: string; by: string; at: string };
  stock?: { as_of: string; source?: string; file_name?: string }; receipt_invoice?: { doc_no?: string; date?: string; supply?: string; tax?: string; total?: string; vendor?: string };
};
export type PurchaseCase = {
  id: string; project_id: string; board: string; board_rev: string; baseline_id: string; title: string; version: number; data: PurchaseCaseData;
  draft: { print: string; money: { supply: string | null; tax: string | null; total: string | null } } | null; draft_by: string; draft_at: string;
  external_no: string; external_by: string; external_at: string; external_source: string; created_by: string; created_at: string;
};
export type PurchaseJob = { id: string; menu: string; state: "sending" | "done" | "unknown" | "failed"; slip_nos: string; error: string; mode: string; by_email: string; at: string };
export type PurchaseReceipt = { rows: { key: string; name: string; ordered: number; received: number; outstanding: number; over: number; supply: string | null }[];
  received_supply: string; invoice_supply: string | null; diff: string | null; notes: string[]; complete: boolean; invoice: Record<string, string> };
export type PurchaseDrift = { key: string; name: string; before: Record<string, unknown> | null; after: Record<string, unknown> | null };
export type PurchaseFull = {
  case: PurchaseCase; result: PurchaseResult; drift: PurchaseDrift[]; receipt: PurchaseReceipt | null; skipped_refs: string[]; jobs: PurchaseJob[];
  ecount: { configured: boolean; mode: string; mode_label: string; write: boolean }; quote_elsewhere: Record<string, string[]>; note?: string;
};
export type PurchaseHome = {
  cases: { id: string; title: string; board: string; board_rev: string; version: number; draft_at: string; external_no: string; builds: number; created_by: string; created_at: string }[];
  boards: { board: string; board_rev: string; seq: number; baseline_id: string }[]; grade: PurchaseGrade; tables: Record<string, string>;
  maps: Record<string, { label: string; rows: number; version: number }>; access: { edit: boolean; manage: boolean };
};
export type EcountState = { configured: boolean; missing: string[]; mode: string; mode_label: string; write: boolean; zone: string; key_set: boolean;
  last_ok: string; last_error: string; menus: Record<string, string>; access: { manage: boolean; register: boolean } };
export type EcountPreview = { menu: string; mode: string; com_code: string; vendor: string; warehouse: string; io_date: string;
  lines: Record<string, string>[]; received_supply: string; diff: string | null; notes: string[]; attach: string[]; print: string; jobs: PurchaseJob[]; write: boolean; can_register: boolean;
  codes?: PurchaseCodes };

const n0 = (x: number) => x.toLocaleString("ko-KR");

/** 「28,600원」 · 「12.5 USD」. 값이 없으면 「미상」 */
export function money(v: string | null | undefined, cur = "KRW"): string {
  if (v === null || v === undefined || v === "") return "미상";
  const n = Number(v);
  if (!Number.isFinite(n)) return "미상";
  const t = n.toLocaleString("ko-KR", { maximumFractionDigits: 4 });
  return tie(cur === "KRW" || !cur ? `${t}원` : `${t} ${cur}`);
}

/** 「10개」 · 「없음」 */
export const pieces = (n: number) => (n ? tie(`${n0(n)}개`) : "0");

/** 순부족 한 줄: 「10 − 3 − 2 = 5」. 계획안 12장 4절 표와 같은 꼴 */
export function netText(ln: PurchaseLine): string {
  const parts = [n0(ln.gross), n0(ln.available), ...(ln.incoming.certain ? [n0(ln.incoming.certain)] : [])];
  return `${parts.join(" − ")} = ${n0(ln.net)}`;
}

/** 구매 제안 옆의 작은 글: 최소주문 · 배수 · 남는 양 · 지연 조건 */
export function suggestNote(ln: PurchaseLine): string {
  const out = [];
  if (ln.moq > 1 || ln.multiple > 1) out.push(`최소 ${n0(ln.moq)} · 배수 ${n0(ln.multiple)}`);
  if (ln.leftover) out.push(`${n0(ln.leftover)}개 남음`);
  if (ln.alt) out.push(`제때 들어오면 ${n0(ln.alt.suggest)}개`);
  return out.join(" · ");
}

/** 직전 단가 대비: 「+1,000원」 · 「같음」 · 조건이 달라 비교 안 함 */
export function prevText(ln: PurchaseLine): string {
  if (ln.prev_note) return "조건 달라 비교 안 함";
  if (ln.prev_diff === null) return "직전 단가 없음";
  const d = Number(ln.prev_diff);
  return d === 0 ? "같음" : `${d > 0 ? "+" : "−"}${money(String(Math.abs(d)))}`;
}

/** 입고 예정: 확정 · 불확실 · 늦음 · 다른 건 */
export function incomingText(ln: PurchaseLine): string {
  const i = ln.incoming;
  return [i.certain && `확정 ${n0(i.certain)}`, i.uncertain && `불확실 ${n0(i.uncertain)}`, i.late && `늦음 ${n0(i.late)}`, i.other && `다른 건 ${n0(i.other)}`]
    .filter(Boolean).join(" · ") || "없음";
}

/** 줄의 상태 낱말: 보류가 있으면 확인 필요, 살 것이 없으면 재고로 충분 */
export function lineState(ln: PurchaseLine): { text: string; tone: "warn" | "muted" | "accent" } {
  if (ln.holds.length) return { text: "확인 필요", tone: "warn" };
  if (!ln.suggest) return { text: "재고로 충분", tone: "muted" };
  return { text: "구매", tone: "accent" };
}

/** 품의 전체의 보류 수(칸 + 서식 + 줄) */
export function holdCount(r: PurchaseResult): number {
  return r.form.fields.reduce((a, f) => a + f.holds.length, 0) + r.form.form_holds.length + r.lines.filter((l) => l.suggest).reduce((a, l) => a + l.holds.length, 0);
}

export const JOB_KO: Record<PurchaseJob["state"], string> = { sending: "보내는 중", done: "등록됨", unknown: "결과 미확인", failed: "실패" };

/** 바뀐 줄 한 줄: 「커넥터 4개 → 5개 · 14,000원 → 17,500원」 */
export function driftText(d: PurchaseDrift): string {
  const a = (d.before ?? {}) as Record<string, string | number | null>, b = (d.after ?? {}) as Record<string, string | number | null>;
  if (!d.key) return `합계 ${money(a.total as string)} → ${money(b.total as string)}`;
  const out = [];
  if (a.suggest !== b.suggest) out.push(`${a.suggest ?? 0}개 → ${b.suggest ?? 0}개`);
  if (a.supply !== b.supply) out.push(`${money(a.supply as string)} → ${money(b.supply as string)}`);
  if (a.erp_code !== b.erp_code) out.push(`코드 ${a.erp_code || "코드 없음"} → ${b.erp_code || "코드 없음"}`);
  return `${d.name} ${out.join(" · ")}`;
}
