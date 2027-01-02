// Engine 4.22.0 · 구매 품의(통합 실행계획안 12장 · ERP-01, ADR 076): 승인 BOM · 창고 재고 · 입고 예정 · 견적 → 부족한 부품만 품의 초안
//  · 수량 대조는 계획안 12장 4절 표 그대로(총소요 · 가용 · 확정 입고 · 순부족 · 구매 제안 · 남는 양). 계산은 서버가 한다.
//  · 이카운트는 조회(품목 · 창고별 재고 · 발주서)를 바로 하고, 구매 입력은 검수한 수량을 미리보기로 확인한 뒤 등록 권한이 있는 사람이 보낸다.
//  · 결과를 모르는 등록은 다시 보내지 않는다. 이카운트 화면에서 보고 「등록됨(전표 번호) · 등록 안 됨」으로 정리한다.
import { useCallback, useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { api, fmtNear } from "../api/client";
import { ask, askEither, askValue } from "../lib/ask";
import { driftText, holdCount, incomingText, JOB_KO, lineState, money, netText, pieces, prevText, suggestNote,
  type EcountPreview, type EcountState, type PurchaseFull, type PurchaseHome, type PurchaseLine } from "../lib/purchase";
import LoadState from "./LoadState";
import { SheetDialog, useSheet } from "./SheetDialog";
import { Empty, Word } from "./ui";
import StudioSpotCard from "./StudioSpotCard";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const today = () => new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10);

const TABLE_HINT: Record<string, string> = {
  stock: "품목코드 · 창고 · 실재고 · 예약(또는 가용) 열. 조회 시각을 꼭 적습니다.",
  incoming: "품목코드 · 수량 · 입고예정일 · 확정여부 · 배정(이 건) 열.",
  quote: "제조사 · 품번 · 수량 · 단가(· 최소주문 · 주문배수 · 납기) 열. 공급가 · 세액 · 합계는 아래 칸에 견적서 그대로 적습니다.",
  prev: "제조사 · 품번 · 단가(· 최소주문) 열. 같은 조건일 때만 비교합니다.",
  receipt: "품목코드(또는 품번) · 입고수량 열. 검수한 수량입니다.",
  bom: "승인 BOM 이 없을 때만: 제조사 · 품번 · 대당수량 열.",
};

function TableDialog({ projectId, full, tables, onClose, onDone }: {
  projectId: string; full: PurchaseFull; tables: Record<string, string>; onClose: () => void; onDone: (f: PurchaseFull, say: string) => void;
}) {
  const sheet = useSheet(onClose);
  const [kind, setKind] = useState("stock");
  const [asOf, setAsOf] = useState("");
  const [head, setHead] = useState<Record<string, string>>({ vendor: "", quote_no: "", date: today(), currency: "KRW", supply_total: "", tax: "", shipping: "0", total: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const send = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true); setErr("");
    try {
      const f = await api.purchaseTable(projectId, full.case.id, kind, full.case.version, file, { as_of: kind === "stock" ? asOf : undefined, header: kind === "quote" ? head : undefined });
      onDone(f, f.note || `${tables[kind]} 표를 넣었습니다.` + (f.ignored?.length ? ` 모르는 열 ${f.ignored.length}개는 쓰지 않았습니다.` : ""));
      sheet.close();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const HEAD: [string, string][] = [["vendor", "거래처"], ["quote_no", "견적번호"], ["date", "견적일"], ["currency", "통화"], ["supply_total", "공급가"], ["tax", "세액(기재값)"], ["shipping", "배송료"], ["total", "합계"]];
  return (
    <SheetDialog sheet={sheet} title="표 넣기" kicker={full.case.title || "구매 건"} width={640} locked={busy} note={TABLE_HINT[kind]}
      footer={<label className="btn-primary lab-file">{busy ? "읽는 중" : "CSV · XLSX 고르기"}
        <input type="file" accept=".csv,.txt,.xlsx" className="sr-only" disabled={busy || (kind === "stock" && !asOf)} onChange={(e) => void send(e.target.files?.[0])} /></label>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      <div className="rig-form pur-form">
        <label className="wide"><span className="label">표 종류</span>
          <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>{Object.entries(tables).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        {kind === "stock" && <label className="wide"><span className="label">재고 조회 시각</span>
          <input className="input" type="datetime-local" value={asOf} onChange={(e) => setAsOf(e.target.value)} /></label>}
        {kind === "quote" && HEAD.map(([k, label]) => <label key={k}><span className="label">{label}</span>
          <input className="input" value={head[k]} onChange={(e) => setHead({ ...head, [k]: e.target.value })} /></label>)}
      </div>
    </SheetDialog>
  );
}

function CaseDialog({ projectId, home, full, onClose, onDone }: {
  projectId: string; home: PurchaseHome; full?: PurchaseFull; onClose: () => void; onDone: (f: PurchaseFull, say: string) => void;
}) {
  const sheet = useSheet(onClose);
  const d = full?.case.data ?? {};
  const [v, setV] = useState<Record<string, string>>({
    board: full?.case.board ?? home.boards[0]?.board ?? "", builds: String(d.builds ?? 5), purpose: d.purpose ?? "", needed_by: d.needed_by ?? "", title: d.title ?? "",
    form_id: d.form_id ?? "", approval_line: d.approval_line ?? "", vendor_code: d.vendor_code ?? "", warehouse: d.warehouse ?? "",
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const save = async () => {
    setBusy(true); setErr("");
    try {
      const builds = Number(v.builds);
      if (!Number.isInteger(builds) || builds < 0) throw new Error("제작 대수는 0 이상의 정수로 적어 주세요.");
      const f = full ? await api.editPurchase(projectId, full.case.id, full.case.version, { ...v, builds, board: undefined })
        : await api.openPurchase(projectId, { board: v.board, builds, purpose: v.purpose, needed_by: v.needed_by, title: v.title });
      onDone(f, full ? "구매 건을 고쳤습니다." : "구매 건을 열었습니다.");
      sheet.close();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const F: [string, string, string][] = [["builds", "제작 대수", "예: 5"], ["purpose", "목적", "관련 시험 · 사용 목적"], ["needed_by", "필요일", "YYYY-MM-DD"], ["title", "제목(비우면 자동)", ""],
    ...(full ? [["form_id", "회사 서식", "서식 대응표의 서식"], ["approval_line", "결재선", "예: 팀장-본부장"], ["vendor_code", "거래처 코드", "이카운트 거래처"], ["warehouse", "입고 창고", "창고 코드"]] as [string, string, string][] : [])];
  return (
    <SheetDialog sheet={sheet} title={full ? "구매 건 고치기" : "구매 건 열기"} width={600} locked={busy}
      note={full ? "ERP 번호가 붙은 건은 수량 · 금액 칸을 고치지 않습니다." : "보드를 고르면 그 보드의 지금 승인 기준판을 BOM 으로 씁니다."}
      footer={<button type="button" className="btn-primary" disabled={busy} onClick={() => void save()}>{busy ? "저장 중" : full ? "저장" : "구매 건 열기"}</button>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      <div className="rig-form pur-form">
        {!full && <label className="wide"><span className="label">보드(승인 기준판)</span>
          <select className="input" value={v.board} onChange={(e) => setV({ ...v, board: e.target.value })}>
            {home.boards.map((b) => <option key={b.baseline_id} value={b.board}>{b.board} {b.board_rev}판 · 기준 {String(b.seq).padStart(2, "0")}</option>)}
            <option value="">승인 BOM 없이(직접 올림)</option></select></label>}
        {F.map(([k, label, hint]) => <label key={k} className={k === "purpose" ? "wide" : ""}><span className="label">{label}</span>
          <input className="input" value={v[k]} placeholder={hint} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></label>)}
      </div>
    </SheetDialog>
  );
}

function EcountDialog({ projectId, full, onClose, onDone }: { projectId: string; full: PurchaseFull; onClose: () => void; onDone: (f: PurchaseFull, say: string) => void }) {
  const sheet = useSheet(onClose);
  const [ioDate, setIoDate] = useState(today());
  const [pv, setPv] = useState<EcountPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const look = useCallback(async () => {
    setErr("");
    try { setPv(await api.ecountPreview(projectId, full.case.id, ioDate)); } catch (e) { setPv(null); setErr((e as Error).message); }
  }, [projectId, full.case.id, ioDate]);
  useEffect(() => { void look(); }, [look]);
  const send = async () => {
    if (!pv) return;
    const ok = await ask({ title: `이카운트 ${pv.mode}에 구매 입력을 등록할까요?`, ok: "구매 입력 등록",
      body: "등록하면 이카운트의 재고와 채무에 반영됩니다. 정정은 이카운트의 취소 · 정정 절차로 합니다. 응답이 끊기면 다시 보내지 않고 결과 확인을 요청합니다.",
      facts: [["회사코드", pv.com_code], ["거래처", pv.vendor], ["창고", pv.warehouse], ["일자", pv.io_date], ["공급가(입고분)", money(pv.received_supply)],
        ...(pv.diff && Number(pv.diff) ? [["증빙과 차이", money(pv.diff), "warn"] as [string, string, "warn"]] : [])] });
    if (!ok) return;
    setBusy(true); setErr("");
    try { const f = await api.ecountRegister(projectId, full.case.id, pv.print, ioDate); onDone(f, `이카운트 전표 ${f.case.external_no}로 등록했습니다.`); sheet.close(); }
    catch (e) { setErr((e as Error).message); void look(); } finally { setBusy(false); }
  };
  return (
    <SheetDialog sheet={sheet} title="이카운트 구매 입력" kicker={pv ? `${pv.mode} · ${pv.menu}` : "미리보기"} width={720} locked={busy}
      note={!pv ? "" : pv.codes?.needed && !pv.codes.confirmed ? "「구매 코드 확인」을 마친 뒤 보낼 수 있습니다" : !pv.write ? "관리자가 서버 설정에서 등록을 켜야 보낼 수 있습니다" : !pv.can_register ? "등록 권한이 있는 사람이 보냅니다" : "검수한 수량으로 보냅니다"}
      footer={<button type="button" className="btn-primary" disabled={busy || !pv || !pv.write || !pv.can_register || (!!pv.codes?.needed && !pv.codes.confirmed)} onClick={() => void send()}>{busy ? "보내는 중" : "보낼 내용 확인"}</button>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      <div className="rig-form pur-form"><label><span className="label">입고 일자</span><input className="input" type="date" value={ioDate} onChange={(e) => setIoDate(e.target.value)} /></label></div>
      {pv && <section className="base-part"><div className="m-table-wrap"><table className="rig-table"><caption className="sr-only">보낼 행</caption>
        <thead><tr><th className="th">품목코드</th><th className="th num">수량</th><th className="th num">단가</th><th className="th num">공급가액</th><th className="th">창고</th></tr></thead>
        <tbody>{pv.lines.map((l) => <tr key={l.UPLOAD_SER_NO}><td className="td mono">{l.PROD_CD}</td><td className="td num">{l.QTY}</td><td className="td num">{money(l.PRICE)}</td>
          <td className="td num">{money(l.SUPPLY_AMT)}</td><td className="td">{l.WH_CD}</td></tr>)}</tbody></table></div>
        {pv.notes.length > 0 && <ul className="base-list">{pv.notes.map((n) => <li key={n}><p>{n}</p></li>)}</ul>}
        <p className="sec-note pur-pad">첨부 근거: {pv.attach.join(" · ")}</p></section>}
    </SheetDialog>
  );
}

function ItemsDialog({ projectId, full, onClose, onDone }: { projectId: string; full: PurchaseFull; onClose: () => void; onDone: (f: PurchaseFull, say: string) => void }) {
  const sheet = useSheet(onClose);
  const [got, setGot] = useState<Awaited<ReturnType<typeof api.ecountItems>> | null>(null);
  const [sel, setSel] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.ecountItems(projectId, full.case.id).then(setGot).catch((e) => setErr((e as Error).message)); }, [projectId, full.case.id]);
  const link = async () => {
    setBusy(true); setErr("");
    try {
      const lines = full.result.lines.filter((ln) => sel[ln.key]);
      const map = await api.erpMap();
      const v = map.tables.find((t) => t.kind === "item")?.version ?? 0;
      await api.linkErpItems(v, lines.map((ln) => ({ mpn: ln.mpn, manufacturer: ln.manufacturer, erp_code: sel[ln.key] })));
      onDone(await api.purchaseCase(projectId, full.case.id), `품목 ${lines.length}개를 대응표에 이었습니다.`);
      sheet.close();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <SheetDialog sheet={sheet} title="이카운트 품목에서 찾기" width={640} locked={busy} note="품번이 품목코드 · 품목명 · 규격에 든 품목만 후보로 보입니다. 고른 것만 회사 품목 대응표에 더합니다."
      footer={<button type="button" className="btn-primary" disabled={busy || !Object.values(sel).some(Boolean)} onClick={() => void link()}>{busy ? "잇는 중" : "고른 품목 잇기"}</button>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {!got ? <p className="sec-note pur-pad">이카운트 품목을 읽는 중입니다.</p> : <div className="rig-form pur-form">
        {got.lines.map((ln) => <label key={ln.key} className="wide"><span className="label">{ln.name} · {ln.mpn}</span>
          <select className="input" value={sel[ln.key] ?? ""} onChange={(e) => setSel({ ...sel, [ln.key]: e.target.value })}>
            <option value="">{ln.candidates.length ? "잇지 않음" : "후보 없음"}</option>
            {ln.candidates.map((c) => <option key={c.erp_code} value={c.erp_code}>{c.erp_code} {c.erp_name} {c.spec}</option>)}</select></label>)}
      </div>}
    </SheetDialog>
  );
}

function LineRow({ ln, canChoose, onChoose }: { ln: PurchaseLine; canChoose: boolean; onChoose: (code: string) => void }) {
  const st = lineState(ln);
  return (
    <tr>
      <td className="td"><b>{ln.name}</b><small className="mono">{ln.mpn}{ln.refs.length ? ` · ${ln.refs.slice(0, 6).join(", ")}${ln.refs.length > 6 ? " 외" : ""}` : ""}</small></td>
      <td className="td" data-label="ERP 품목">{ln.erp.code ? <><span className="mono">{ln.erp.code}</span><small>{ln.erp.unit || "EA"}{ln.erp.per_unit !== "1" ? ` · ${ln.erp.per_unit}개 묶음` : ""}</small></>
        : canChoose && ln.erp.candidates.length > 0 ? <select className="input pur-pick" aria-label={`${ln.name} ERP 품목 고르기`} value="" onChange={(e) => onChoose(e.target.value)}>
          <option value="">후보 {ln.erp.candidates.length}개에서 고르기</option>{ln.erp.candidates.map((c) => <option key={c.erp_code} value={c.erp_code}>{c.erp_code} {c.erp_name}{c.match === "package" ? " (포장 다름)" : c.match === "maker?" ? " (제조사 미상)" : ""}</option>)}</select>
        : <Word tone="warn">코드 없음</Word>}</td>
      <td className="td num" data-label="순부족">{netText(ln)}<small>재고 {pieces(ln.available)} · 입고 {incomingText(ln)}</small></td>
      <td className="td num" data-label="구매 제안"><b>{pieces(ln.suggest)}</b>{suggestNote(ln) && <small>{suggestNote(ln)}</small>}</td>
      <td className="td num" data-label="공급가액">{ln.suggest ? money(ln.supply) : ""}<small>{ln.unit_price ? `단가 ${money(ln.unit_price)} · 직전 대비 ${prevText(ln)}` : ""}</small></td>
      <td className="td" data-label="상태"><Word tone={st.tone}>{st.text}</Word>{ln.holds.map((h) => <small key={h}>{h}</small>)}</td>
    </tr>
  );
}

/** 5.0 단위 19: 구매 코드 확인. 품목 · 거래처 · 창고 · 부서 · 비용 코드를 회사 대응표와 한 줄씩 본다. 모두 맞아야 「코드 확인」을 누를 수 있다 */
function CodesCard({ codes, canConfirm, onConfirm }: { codes: PurchaseFull["result"]["codes"]; canConfirm: boolean; onConfirm: () => void }) {
  const tone = (s: string) => (s === "ok" ? "accent" : s === "pick" ? "warn" : "danger") as "accent" | "warn" | "danger";
  return (
    <section className="card" aria-label="구매 코드 확인">
      <div className="sec-h"><h2>구매 코드 확인</h2>
        {codes.confirmed ? <Word tone="accent">확인함 · {fmtNear(codes.confirmed_at)}</Word>
          : codes.ok ? <Word tone="warn" shape="warn">확인 전</Word> : <Word tone="warn" shape="warn">고칠 코드 {codes.left}줄</Word>}
        {canConfirm && !codes.confirmed && <div className="sec-acts">
          <button type="button" className="btn-primary" disabled={!codes.ok} onClick={onConfirm}>코드 확인</button></div>}</div>
      {codes.stale && !codes.confirmed && <p className="sec-note pur-pad pur-hold">확인한 뒤 코드 · 견적 · 대응표가 바뀌었습니다. 바뀐 줄을 보고 다시 확인해 주세요.</p>}
      <div className="m-table-wrap"><table className="rig-table"><caption className="sr-only">구매 코드와 회사 대응표 대조</caption>
        <thead><tr><th className="th">항목</th><th className="th">코드</th><th className="th">대조</th></tr></thead>
        <tbody>{codes.rows.map((x) => <tr key={`${x.kind}-${x.key}`}><td className="td">{x.label}</td><td className="td mono">{x.value || "비어 있음"}</td>
          <td className="td"><Word tone={tone(x.status)}>{x.status_label}</Word>{x.note && <small className={x.status === "ok" ? "" : "pur-hold"}> {x.note}</small>}</td></tr>)}</tbody></table></div>
      <p className="sec-note pur-pad">거래처 · 창고는 「건 고치기」에서 고릅니다. 이카운트 구매 입력은 코드 확인 뒤에 보냅니다.</p>
    </section>
  );
}

function CaseView({ projectId, home, full, ec, busy, act, onEdit, onTable, onEcount, onItems }: {
  projectId: string; home: PurchaseHome; full: PurchaseFull; ec: EcountState | null; busy: boolean; act: (w: () => Promise<PurchaseFull>, say: string) => void;
  onEdit: () => void; onTable: () => void; onEcount: () => void; onItems: () => void;
}) {
  const c = full.case, r = full.result, m = r.money, edit = home.access.edit && !busy;
  const locked = !!c.external_no;
  const holds = holdCount(r);
  const choose = (key: string, code: string) => act(() => api.editPurchase(projectId, c.id, c.version, { choose: { ...(c.data.choose ?? {}), [key]: code } }), "ERP 품목을 골랐습니다.");
  const saveDraft = async () => {
    if (holds && !(await ask({ title: `보류 ${holds}건이 남은 채로 초안을 저장할까요?`, ok: "초안 저장", body: "저장한 초안은 지금 수량 · 금액을 기억합니다. 보류는 상신 전에 풀어야 합니다." }))) return;
    act(() => api.savePurchaseDraft(projectId, c.id, c.version, r.print), "초안을 저장했습니다.");
  };
  const linkNo = async () => {
    const no = await askValue({ title: "이카운트에서 등록한 번호를 연결할까요?", ok: "번호 연결", body: "번호는 「사용자 입력」으로 남습니다. 연결한 뒤에는 수량 · 금액을 고치지 않습니다.",
      field: { label: "ERP 등록 번호", placeholder: "예: 20270105-1" } });
    if (no) act(() => api.linkPurchaseNumber(projectId, c.id, c.version, no), "ERP 번호를 연결했습니다.");
  };
  const invoice = async () => {
    const doc = await askValue({ title: "매입 증빙 번호를 적을까요?", ok: "다음", field: { label: "증빙 번호", value: c.data.receipt_invoice?.doc_no ?? "" } });
    if (doc === null) return;
    const sup = await askValue({ title: "증빙의 공급가를 적을까요?", ok: "저장", field: { label: "공급가", value: c.data.receipt_invoice?.supply ?? "", number: true, unit: "원" } });
    if (sup !== null) act(() => api.editPurchase(projectId, c.id, c.version, { receipt_invoice: { ...(c.data.receipt_invoice ?? {}), doc_no: doc, supply: sup } }), "증빙을 적었습니다.");
  };
  const resolve = async (jobId: string) => {
    const a = await askEither({ title: "이카운트 화면에서 이 구매 입력이 등록됐나요?", ok: "등록됨", no: "등록 안 됨",
      body: "이카운트 구매 입력 목록에서 같은 일자 · 거래처 · 적요(RD-AX 번호)를 찾아 본 뒤 고릅니다. 「등록 안 됨」을 고르면 다시 보낼 수 있습니다." });
    if (a === null) return;
    if (a === "no") { act(() => api.ecountResolve(projectId, c.id, jobId, false, ""), "등록 안 된 것으로 정리했습니다."); return; }
    const no = await askValue({ title: "확인한 전표 번호를 적을까요?", ok: "등록됨으로 정리", field: { label: "전표 번호", placeholder: "예: 20270105-1" } });
    if (no) act(() => api.ecountResolve(projectId, c.id, jobId, true, no), "등록된 것으로 정리했습니다.");
  };
  const unknown = full.jobs.find((j) => j.state === "unknown");
  return (
    <>
      <section className="card" aria-label="수량 대조">
        <div className="sec-h"><h2>{r.form.fields[0]?.value || c.title || "구매 건"}</h2>
          <span className="sec-n">{c.board ? `${c.board} ${c.board_rev}판` : "직접 올린 BOM"} · {r.builds}대</span>
          {edit && <div className="sec-acts">
            {ec?.configured && !locked && <button type="button" className="btn-ghost" onClick={() => act(() => api.ecountSync(projectId, c.id, c.version), "이카운트에서 재고 · 발주를 읽었습니다.")}>이카운트에서 재고 · 발주 읽기</button>}
            {ec?.configured && home.access.manage && r.lines.some((ln) => !ln.erp.code) && <button type="button" className="btn-quiet" onClick={onItems}>이카운트 품목에서 찾기</button>}
            {!locked && <button type="button" className="btn-ghost" onClick={onTable}>표 넣기</button>}
            <button type="button" className="btn-quiet" onClick={onEdit}>건 고치기</button></div>}</div>
        <p className="sec-note pur-pad">{r.stock_as_of ? `재고 조회 ${r.stock_as_of.replace("T", " ").slice(0, 16)}${c.data.stock?.source ? ` · ${c.data.stock.source}` : ""}` : "재고를 아직 넣지 않았습니다."}
          {!r.bom_current && " · 지금 승인 기준판과 다른 판본입니다."}{r.two_cases && " · 입고가 불확실해 지연되는 경우로 셉니다."}</p>
        {!r.lines.length ? <Empty art="bom" compact title="BOM 줄이 없습니다">승인 기준판에 품번이 있는 부품이 없거나, 직접 올린 BOM 이 비었습니다.</Empty>
          : <div className="m-table-wrap"><table className="rig-table pur-table"><caption className="sr-only">BOM · 재고 · 입고 · 견적 대조</caption>
            <thead><tr><th className="th">품목</th><th className="th">ERP 품목</th><th className="th num">총소요 − 가용 − 확정 입고</th><th className="th num">구매 제안</th><th className="th num">공급가액</th><th className="th">상태</th></tr></thead>
            <tbody>{r.lines.map((ln) => <LineRow key={ln.key} ln={ln} canChoose={edit && !locked} onChoose={(code) => choose(ln.key, code)} />)}</tbody></table></div>}
        {full.skipped_refs.length > 0 && <p className="sec-note pur-pad">품번이 없어 뺀 부품: {full.skipped_refs.join(", ")}</p>}
        {r.quote_compare.order.length > 1 && <p className="sec-note pur-pad">{r.quote_compare.sorted ? "견적 조건이 같아 합계순으로 보입니다." : `견적 조건이 달라 가격순으로 줄 세우지 않았습니다: ${r.quote_compare.differs.join(", ")}`}</p>}
      </section>
      <section className="card" aria-label="품의 초안">
        <div className="sec-h"><h2>품의 초안</h2>{holds ? <Word tone="warn" shape="warn">보류 {holds}건</Word> : <Word tone="accent">상신 전 검토 가능</Word>}
          <div className="sec-acts">
            <a className="btn-quiet" href={api.purchaseExportUrl(projectId, c.id, "csv")}>이카운트 입력용 CSV</a>
            <a className="btn-quiet" href={api.purchaseExportUrl(projectId, c.id, "md")}>문서로 받기</a>
            {edit && !locked && <button type="button" className="btn-primary" onClick={() => void saveDraft()}>초안 저장</button>}</div></div>
        {full.drift.length > 0 && <div className="pur-pad"><Word tone="warn" shape="warn" wrap>저장한 초안 뒤에 바뀐 내용이 있습니다. 확인한 뒤 다시 저장해 주세요.</Word>
          <ul className="base-list">{full.drift.map((d) => <li key={d.key || "sum"}><p>{driftText(d)}</p></li>)}</ul></div>}
        <dl className="facts pur-facts">{r.form.fields.map((f) => <div key={f.key}><dt>{f.label}</dt><dd>{f.value || "비어 있음"}{f.holds.map((h) => <small key={h} className="pur-hold">{h}</small>)}</dd></div>)}</dl>
        {r.form.form_holds.map((h) => <p key={h} className="sec-note pur-pad pur-hold">{h}</p>)}
        <p className="pur-body">{r.form.body}</p>
        <p className="sec-note pur-pad">금액 {money(m.total ?? m.supply, m.currency)}{m.leftover !== "0" ? ` · 최소 주문으로 남는 금액 ${money(m.leftover, m.currency)}` : ""} · {r.grade.text}
          {c.draft_at && ` · 초안 저장 ${fmtNear(c.draft_at)}`}</p>
        {edit && c.draft && !locked && <div className="base-act"><p>이카운트에서 직접 등록했다면 번호를 연결합니다.</p><button type="button" className="btn-ghost" onClick={() => void linkNo()}>ERP 번호 연결</button></div>}
        {locked && <p className="pur-pad"><Word tone="accent">ERP {c.external_no}</Word> <small>{c.external_source === "user" ? "사용자 입력" : "이카운트 응답"} · {fmtNear(c.external_at)}</small></p>}
      </section>
      {r.codes?.needed && <CodesCard codes={r.codes} canConfirm={edit} onConfirm={() => act(() => api.confirmPurchaseCodes(projectId, c.id, c.version, r.codes.print), "구매 코드를 확인했습니다.")} />}
      <section className="card" aria-label="입고 · 검수">
        <div className="sec-h"><h2>입고 · 검수</h2>
          {edit && <div className="sec-acts"><button type="button" className="btn-quiet" onClick={() => void invoice()}>매입 증빙 적기</button>
            {full.receipt && ec?.configured && !locked && <button type="button" className="btn-ghost" onClick={onEcount}>이카운트 구매 입력</button>}</div>}</div>
        {!full.receipt ? <p className="sec-note pur-pad">입고 · 검수 표를 넣으면 발주 · 입고 · 미입고와 증빙 차이를 보입니다. 견적서로 증빙을 대신하지 않습니다.</p>
          : <><div className="m-table-wrap"><table className="rig-table"><caption className="sr-only">발주와 입고</caption>
            <thead><tr><th className="th">품목</th><th className="th num">발주</th><th className="th num">입고</th><th className="th num">미입고</th><th className="th num">입고분 공급가</th></tr></thead>
            <tbody>{full.receipt.rows.map((x) => <tr key={x.key}><td className="td">{x.name}</td><td className="td num">{x.ordered}</td><td className="td num">{x.received}</td>
              <td className="td num">{x.outstanding || ""}</td><td className="td num">{money(x.supply)}</td></tr>)}</tbody></table></div>
            <p className="sec-note pur-pad">입고분 {money(full.receipt.received_supply)} · 증빙 {money(full.receipt.invoice_supply)}{full.receipt.diff && Number(full.receipt.diff) ? ` · 차이 ${money(full.receipt.diff)}` : ""}</p>
            {full.receipt.notes.map((n) => <p key={n} className="sec-note pur-pad pur-hold">{n}</p>)}</>}
        {full.jobs.length > 0 && <ul className="base-list pur-pad">{full.jobs.map((j) => <li key={j.id}><p>{JOB_KO[j.state]} · {j.mode === "live" ? "실서버" : "테스트 서버"} · {fmtNear(j.at)}{j.slip_nos && ` · 전표 ${j.slip_nos}`}{j.error && ` · ${j.error}`}</p></li>)}</ul>}
        {unknown && ec?.access.register && <div className="base-act"><p>앞선 등록의 결과를 모릅니다. 이카운트 화면에서 확인한 뒤 정리해야 다시 보낼 수 있습니다.</p>
          <button type="button" className="btn-primary" onClick={() => void resolve(unknown.id)}>결과 정리</button></div>}
      </section>
    </>
  );
}

export default function PurchasePanel({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const [home, setHome] = useState<PurchaseHome | null>(null);
  const [ec, setEc] = useState<EcountState | null>(null);
  const [pick, setPick] = useState("");
  const [full, setFull] = useState<PurchaseFull | null>(null);
  const [dialog, setDialog] = useState<"" | "new" | "edit" | "table" | "ecount" | "items">("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const asked = useRef(0);
  const load = useCallback(async () => {
    const n = ++asked.current;
    try {
      const h = await api.purchaseHome(projectId);
      if (n !== asked.current) return;
      setHome(h); setErr("");
      const id = pick || h.cases[0]?.id || "";
      if (id) { const f = await api.purchaseCase(projectId, id); if (n === asked.current) { setFull(f); setPick(id); } }
    } catch (e) { if (n === asked.current) setErr((e as Error).message); }
  }, [projectId, pick]);
  useEffect(() => { void load(); }, [load, tick]);
  useEffect(() => { api.ecountState().then(setEc).catch(() => setEc(null)); }, []);

  if (!home) return <LoadState whole what="구매 품의를" lost={err} retry={load} rows={4} cols={[10, 8, 8, 6, 8, 8]} />;
  const act = async (work: () => Promise<PurchaseFull>, say: string) => {
    setBusy(true); setErr("");
    try { const f = await work(); setFull(f); setPick(f.case.id); toast(f.note || say, "ok"); } catch (e) { setErr((e as Error).message); await load(); } finally { setBusy(false); }
  };
  const done = (f: PurchaseFull, say: string) => { setFull(f); setPick(f.case.id); toast(say, "ok"); void api.purchaseHome(projectId).then(setHome); };
  return (
    <div className="rig">
      <section className="card" aria-label="구매 품의">
        <div className="sec-h"><h2>구매 품의</h2><span className="sec-n num">{home.cases.length}</span>
          {home.access.edit && <div className="sec-acts"><button type="button" className={home.cases.length ? "btn-ghost" : "btn-primary"} onClick={() => setDialog("new")}>
            <Plus className="h-4 w-4" strokeWidth={1.75} />구매 건 열기</button></div>}</div>
        {err && <p role="alert" className="rig-err">{err}</p>}
        <p className="sec-note pur-pad">{ec?.configured ? `이카운트 ${ec.mode_label} 연결 · 조회는 바로, 구매 입력은 ${ec.write ? "검수 뒤 승인하면 등록" : "관리자가 등록을 켜기 전까지 꺼짐"}`
          : `이카운트 연결 설정이 없습니다${ec?.missing.length ? `(${ec.missing.join(", ")})` : ""}. 표 파일로 대조하고 품의 초안만 만듭니다.`}
          {ec?.last_error && ` · 최근 오류: ${ec.last_error}`}</p>
        {!home.cases.length ? <>
          <StudioSpotCard spot="bomErpProcurement" />
          <Empty art="bom" compact title="아직 구매 건이 없습니다">보드를 고르고 제작 대수를 적으면, 승인 BOM 에서 창고 재고와 입고 예정을 빼고 부족한 부품만 품의 초안으로 만듭니다.</Empty>
        </>
          : home.cases.length > 1 && <div className="pur-cases" role="tablist" aria-label="구매 건">{home.cases.map((x) => <button key={x.id} type="button" role="tab" aria-selected={x.id === pick}
            className={x.id === pick ? "btn-ghost" : "btn-quiet"} onClick={() => { setPick(x.id); setFull(null); }}>{x.title || `${x.board} ${x.builds}대분`}{x.external_no && ` · ERP ${x.external_no}`}</button>)}</div>}
      </section>
      {full && <CaseView projectId={projectId} home={home} full={full} ec={ec} busy={busy} act={(w, s) => void act(w, s)}
        onItems={() => setDialog("items")} onEdit={() => setDialog("edit")} onTable={() => setDialog("table")} onEcount={() => setDialog("ecount")} />}
      {dialog === "new" && <CaseDialog projectId={projectId} home={home} onClose={() => setDialog("")} onDone={done} />}
      {dialog === "edit" && full && <CaseDialog projectId={projectId} home={home} full={full} onClose={() => setDialog("")} onDone={done} />}
      {dialog === "table" && full && <TableDialog projectId={projectId} full={full} tables={home.tables} onClose={() => setDialog("")} onDone={done} />}
      {dialog === "items" && full && <ItemsDialog projectId={projectId} full={full} onClose={() => setDialog("")} onDone={done} />}
      {dialog === "ecount" && full && <EcountDialog projectId={projectId} full={full} onClose={() => setDialog("")} onDone={done} />}
    </div>
  );
}
