// Platform 4.24.0 · 회로 모듈 부품 추천(계획안 4장, ADR 047): LED 정전류 구동 — 구동 방식 · 요구 정격 · 권장 1개와 대안 최대 2개
//  · 품번은 팀 부품표에서만 고른다. 없으면 빈자리로 둔다.
//  · 제외 · 자료 필요 사유를 수치와 함께 보인다. 승인 상태와 조달 정보(확인 시각)를 나눠 보인다.
//  · 검토자가 채택하기 전까지 승인 BOM 은 바뀌지 않는다.
import { useEffect, useState, type FormEvent } from "react";
import { IconCircuit, IconUpload } from "./icons/AxIcons";
import { api, fmtAgo, type PartLibrarySummary, type PartPick, type PartRecommendation, type PartRole } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { PersonTag } from "./People";

const FIELDS: [string, string, string][] = [
  ["vin_min_V", "입력 최저", "V"], ["vin_max_V", "입력 최고", "V"], ["led_count", "LED 직렬 수", "개"], ["vf_max_V", "LED Vf 최대", "V"],
  ["vf_min_V", "LED Vf 최소", "V"], ["i_led_A", "목표 전류", "A"], ["fsw_kHz", "스위칭 주파수", "kHz"], ["vref_V", "감지 기준 전압", "V"],
  ["max_height_mm", "허용 높이", "mm"],
];
const ROLE: Record<string, string> = { driver_ic: "구동 IC", inductor: "인덕터", sense_resistor: "전류 감지 저항" };

function supply(p: PartPick): string {
  const s = p.supply;
  const parts = [s.price_krw !== null ? `${s.price_krw}원${s.price_qty ? `(${s.price_qty}개 기준)` : ""}` : "가격 미확인",
    s.stock !== null ? `재고 ${s.stock}` : "재고 미확인", s.lead_weeks !== null ? `납기 ${s.lead_weeks}주` : "납기 미확인"];
  return `${parts.join(" · ")}${s.checked_at ? ` · ${s.checked_at} 확인` : " · 확인 시각 없음"}`;
}

function Pick({ p, tag }: { p: PartPick; tag: string }) {
  return (
    <li className="rounded-lg border border-line p-2">
      <p><b className="text-fg-strong">{tag} · {p.mpn}</b> <span className="text-fg-secondary">{p.manufacturer} · {p.approval_label}</span></p>
      <p className="text-fg-secondary">{p.checks.filter((c) => c.status === "pass").map((c) => c.detail).join(" · ")}</p>
      {p.loss_W !== null && <p className="text-fg-muted">직류 저항 손실 {(p.loss_W * 1000).toFixed(0)} mW</p>}
      <p className="text-fg-muted">{supply(p)}{p.evidence.datasheet ? ` · 근거 ${p.evidence.datasheet}${p.evidence.page ? ` ${p.evidence.page}쪽` : ""}` : " · 근거 문서 미기재"}</p>
    </li>
  );
}

function Role({ name, r }: { name: string; r: PartRole }) {
  return (
    <section className="space-y-2 rounded-xl border border-line p-3" aria-label={ROLE[name]}>
      <h4 className="font-semibold text-fg-strong">{ROLE[name]}</h4>
      {r.empty ? <p className="text-warn">{r.detail || "조건을 만족하는 품번이 없습니다."}</p> : <ul className="space-y-2">
        {r.recommended && <Pick p={r.recommended} tag="권장" />}
        {r.alternatives.map((a, i) => <Pick key={a.mpn} p={a} tag={`대안 ${i + 1}`} />)}
      </ul>}
      {r.impact && r.current && <p className="text-fg-secondary">현재 {r.current.mpn} → 권장: <b className="text-fg-strong">{r.impact.detail}</b>
        {r.loss_delta_W !== undefined && ` · 손실 ${r.loss_delta_W >= 0 ? "+" : ""}${(r.loss_delta_W * 1000).toFixed(0)} mW(코어 손실 제외)`}</p>}
      {r.excluded.length > 0 && <details><summary className="cursor-pointer text-fg-secondary">제외 {r.excluded.length}개</summary>
        <ul className="mt-1 space-y-1">{r.excluded.map((e) => <li key={e.mpn} className="text-fg-secondary"><b className="text-danger">{e.mpn}</b> {e.reasons.join(" · ")}</li>)}</ul></details>}
      {r.need_data.length > 0 && <details><summary className="cursor-pointer text-fg-secondary">자료 필요 {r.need_data.length}개</summary>
        <ul className="mt-1 space-y-1">{r.need_data.map((e) => <li key={e.mpn} className="text-fg-secondary"><b className="text-warn">{e.mpn}</b> {e.reasons.join(" · ")}</li>)}</ul></details>}
    </section>
  );
}

export default function PartsAdvisor({ projectId, toast }: { projectId: string; toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const { can } = useAuth();
  const [lib, setLib] = useState<PartLibrarySummary | null>(null);
  const [form, setForm] = useState<Record<string, string>>({ led_count: "2" });
  const [current, setCurrent] = useState({ inductor: "", sense_resistor: "" });
  const [footprints, setFootprints] = useState("");
  const [res, setRes] = useState<PartRecommendation | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.partLibrary().then(setLib).catch(() => setLib(null)); }, []);

  const run = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const body: Record<string, any> = Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim()).map(([k, v]) => [k, Number(v)]));
      body.current = current;
      body.footprints = footprints.split(",").map((s) => s.trim()).filter(Boolean);
      setRes(await api.recommendParts(projectId, body));
    } catch (e: any) { setErr(e.message); setRes(null); } finally { setBusy(false); }
  };

  return (
    <section aria-label="부품 추천" className="space-y-3 text-sm">
      <h3 className="text-base font-semibold text-fg-strong">회로 모듈 부품 추천 · LED 정전류 구동</h3>
      <p className="text-fg-secondary">
        팀 부품표 {lib ? `${lib.count}행(승인 ${lib.approved})` : "확인 중"}{lib?.uploaded_at && <> · <PersonTag email={lib.uploaded_by} /> {fmtAgo(lib.uploaded_at)}</>}.
        품번은 이 표에서만 고르고, 채택 전까지 승인 BOM 은 바뀌지 않습니다.
      </p>
      {(can("manage_rules") || can("approve_gates")) && <label className="btn-ghost inline-flex cursor-pointer">
        <IconUpload className="h-4 w-4" aria-hidden />팀 부품표 CSV 교체
        <input type="file" accept=".csv" className="sr-only" onChange={async (e) => {
          const f = e.target.files?.[0]; if (!f) return;
          try { const r = await api.uploadPartLibrary(f); setLib(r); toast(`부품표 ${r.count}행을 올렸습니다${r.skipped?.length ? `(건너뜀 ${r.skipped.length}행)` : ""}.`, "ok"); }
          catch (er: any) { setErr(er.message); }
          e.target.value = "";
        }} />
      </label>}
      <form onSubmit={run} className="space-y-2 rounded-xl border border-line p-3">
        <div className="grid gap-2 sm:grid-cols-3">{FIELDS.map(([k, label, unit]) => (
          <label key={k} className="flex flex-col gap-1"><span className="text-fg-secondary">{label} ({unit})</span>
            <input className="input" inputMode="decimal" value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></label>
        ))}</div>
        <div className="grid gap-2 sm:grid-cols-3">
          <label className="flex flex-col gap-1"><span className="text-fg-secondary">현재 인덕터 품번</span>
            <input className="input" value={current.inductor} onChange={(e) => setCurrent({ ...current, inductor: e.target.value })} /></label>
          <label className="flex flex-col gap-1"><span className="text-fg-secondary">현재 감지 저항 품번</span>
            <input className="input" value={current.sense_resistor} onChange={(e) => setCurrent({ ...current, sense_resistor: e.target.value })} /></label>
          <label className="flex flex-col gap-1"><span className="text-fg-secondary">허용 풋프린트(쉼표)</span>
            <input className="input" value={footprints} onChange={(e) => setFootprints(e.target.value)} /></label>
        </div>
        <button type="submit" className="btn-primary press" disabled={busy}><IconCircuit className="h-4 w-4" aria-hidden />회로안과 부품 후보 만들기</button>
      </form>
      {err && <p role="alert" className="rounded-lg bg-danger-tint px-3 py-2 text-danger">{err}</p>}
      {res && <div className="space-y-3">
        <div className="rounded-xl border border-line p-3">
          <p className="font-semibold text-fg-strong">구동 방식: {res.topology.label}</p>
          <p className="text-fg-secondary">{res.topology.reason}</p>
          <ul className="text-fg-muted">{res.topology.rows.map((r) => <li key={r.item}>{r.item}: {r.value}</li>)}</ul>
          {res.ratings.inductor && <p className="text-fg-secondary">인덕터: {res.ratings.inductor.formula}</p>}
          {res.ratings.sense_resistor && <p className="text-fg-secondary">감지 저항: {res.ratings.sense_resistor.formula}{res.vref_source ? ` (기준 전압: ${res.vref_source})` : ""}</p>}
          {res.ratings.notes.map((n) => <p key={n} className="text-warn">{n}</p>)}
          {res.library.note && <p className="text-warn">{res.library.note}</p>}
        </div>
        <div className="grid gap-3 lg:grid-cols-3">{(["driver_ic", "inductor", "sense_resistor"] as const).map((k) => <Role key={k} name={k} r={res.roles[k]} />)}</div>
        <ul className="text-fg-muted">{res.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
      </div>}
    </section>
  );
}
