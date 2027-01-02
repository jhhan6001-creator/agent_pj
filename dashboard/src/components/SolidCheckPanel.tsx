// Platform 4.97.0 · 정밀 검사 시범: 등록한 솔리드 쌍의 정적 3D 겹침 · 접촉 · 최소 거리 (RD-AX 5.0 작업 단위 17, ADR 099)
//  · 사람이 등록한 볼록 Z 기둥(직육면체 · Z축 원기둥 · 볼록 다각형 기둥)만 계산한다. STEP 파일 · X/Y 회전 · mm 밖 단위는 「계산 불가」와 까닭을 보인다
//  · 형상 유효성 → 후보 쌍 좁히기 → 교차 체적과 최단거리 → 위치 → 보고서(계산 도구 · 허용오차 · 제외 형상 · 실패 쌍) 순서(v1.2 14.3)
//  · 기록(CK)은 그때의 솔리드 판 · 지문을 고정한다. 형상이 바뀌면 「다시 확인」, 재검사는 새 기록으로 잇고 바뀐 판정은 분명히 거둔다
//  · 결과는 늘 「정적 겹침만. 삽입 경로 · 조립 순서 · 변형 · 실물 조립 미확인」과 함께 읽는다
import { useCallback, useEffect, useMemo, useState, type ChangeEvent } from "react";
import { Plus } from "lucide-react";
import { fmtNear } from "../api/client";
import { solidApi, type CheckFull, type CheckResult, type CheckRow, type CheckState, type PairRow, type RulesBody, type Solid,
  type SolidKind, type SolidStatus, type SolidView } from "../api/solids";
import LoadState from "./LoadState";
import { PersonTag } from "./People";
import { SegChoice } from "./SegTabs";
import { Empty, Word, type WordTone } from "./ui";
import type { MarkShape } from "./Glyphs";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const TONE: Record<SolidStatus, { tone: WordTone; shape: MarkShape }> = {
  interfere: { tone: "danger", shape: "stop" }, short: { tone: "danger", shape: "stop" }, invalid: { tone: "danger", shape: "stop" },
  contact: { tone: "warn", shape: "warn" }, undetermined: { tone: "warn", shape: "warn" }, unsupported: { tone: "muted", shape: "idle" },
  clear: { tone: "neutral", shape: "ok" }, ok: { tone: "accent", shape: "ok" }, far: { tone: "muted", shape: "idle" },
};
const STATE: Record<CheckState, { tone: WordTone; shape: MarkShape }> = {
  valid: { tone: "accent", shape: "ok" }, recheck: { tone: "warn", shape: "warn" }, gone: { tone: "muted", shape: "idle" }, superseded: { tone: "muted", shape: "idle" },
};
const REF_KO: Partial<Record<SolidStatus, string>> = { interfere: "간섭", contact: "접촉", clear: "떨어짐" };
const KIND: Record<SolidKind, string> = { box: "직육면체", cylinder: "원기둥", prism: "다각형 기둥", step: "STEP 파일" };
const n2 = (v?: number | null) => (v === undefined || v === null ? "" : `${v.toFixed(2)} mm`);
const emptyRules: RulesBody = { tolerance_mm: "", tolerance_source: "", min_clear_mm: "", min_source: "", frame_ok: false };
type Form = Record<string, string>;
const blank: Form = { kind: "box", name: "", unit: "mm", source: "", ref: "", x: "0", y: "0", z: "0", rz_deg: "0", rx_deg: "0", ry_deg: "0",
  size_x: "", size_y: "", height: "", diameter: "", points: "", file: "" };

function toForm(s: Solid): Form {
  const p = s.spec;
  const v = (x: unknown) => (x === undefined || x === null || (typeof x === "number" && !Number.isFinite(x)) ? "" : String(x));
  return { ...blank, kind: p.kind, name: p.name, unit: p.unit, source: p.source, ref: p.ref, x: v(p.x), y: v(p.y), z: v(p.z), rz_deg: v(p.rz_deg),
    rx_deg: v(p.rx_deg), ry_deg: v(p.ry_deg), size_x: v(p.size_x), size_y: v(p.size_y), height: v(p.height), diameter: v(p.diameter),
    points: (p.points ?? []).map((q) => q.join(" ")).join("\n"), file: p.file ?? "" };
}

/** 「x y」를 줄마다 적은 꼭짓점 → [[x, y], …]. 잘못된 줄은 그대로 보내 서버가 형상 오류로 알린다 */
function toSpec(f: Form): Record<string, unknown> {
  const out: Record<string, unknown> = { ...f };
  if (f.kind === "prism") out.points = f.points.split(/\n+/).map((l) => l.trim()).filter(Boolean).map((l) => l.split(/[\s,]+/).slice(0, 2));
  else delete out.points;
  return out;
}

function dims(s: Solid): string {
  const p = s.spec;
  if (p.kind === "box") return `${n2(p.size_x)} × ${n2(p.size_y)} × 높이 ${n2(p.height)}`;
  if (p.kind === "cylinder") return `지름 ${n2(p.diameter)} × 높이 ${n2(p.height)}`;
  if (p.kind === "prism") return `꼭짓점 ${p.points?.length ?? 0}개 × 높이 ${n2(p.height)}`;
  return p.file || "파일 이름 없음";
}

function SolidForm({ init, busy, onSave, onCancel }: { init: Form; busy: boolean; onSave: (f: Form) => void; onCancel: () => void }) {
  const [f, setF] = useState<Form>(init);
  const set = (k: string) => (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const num = (k: string, label: string) => <label><span className="label">{label}</span><input className="input num" inputMode="decimal" value={f[k]} onChange={set(k)} /></label>;
  return (
    <div className="rig-form sc-form">
      <SegChoice className="wide" label="종류" value={f.kind} onChange={(k) => setF({ ...f, kind: k })}
        items={(Object.keys(KIND) as SolidKind[]).map((k) => ({ id: k, label: KIND[k] }))} />
      <label><span className="label">이름</span><input className="input" maxLength={60} value={f.name} onChange={set("name")} placeholder="예: 시험 보드 외곽" /></label>
      <label><span className="label">단위</span><input className="input" maxLength={8} value={f.unit} onChange={set("unit")} /></label>
      {f.kind === "box" && <>{num("size_x", "X 폭 (mm)")}{num("size_y", "Y 폭 (mm)")}{num("height", "높이 (mm)")}</>}
      {f.kind === "cylinder" && <>{num("diameter", "지름 (mm)")}{num("height", "높이 (mm)")}</>}
      {f.kind === "prism" && <>{num("height", "높이 (mm)")}
        <label className="wide"><span className="label">꼭짓점 (한 줄에 x y, 볼록 다각형)</span><textarea className="input num" rows={4} value={f.points} onChange={set("points")} /></label></>}
      {f.kind === "step" && <label className="wide"><span className="label">파일 이름</span><input className="input" maxLength={120} value={f.file} onChange={set("file")} /></label>}
      {f.kind !== "step" && <>{num("x", "중심 X (mm)")}{num("y", "중심 Y (mm)")}{num("z", "바닥 Z (mm)")}{num("rz_deg", "Z축 회전 (도)")}
        {num("rx_deg", "X축 회전 (도)")}{num("ry_deg", "Y축 회전 (도)")}</>}
      <label className="wide"><span className="label">출처</span><input className="input" maxLength={200} value={f.source} onChange={set("source")} placeholder="예: 기구 시안 판에서 옮겨 적음" /></label>
      <div className="wide goal-end"><small>값이 틀려도 저장합니다. 검사 때 어느 칸이 틀렸는지 「형상 오류」로 알립니다</small>
        <button type="button" className="btn-quiet" onClick={onCancel}>취소</button>
        <button type="button" className="btn-primary" disabled={busy || !f.name.trim()} onClick={() => onSave(f)}>저장</button></div>
    </div>
  );
}

function Rules({ rules, set, locked }: { rules: RulesBody; set: (r: RulesBody) => void; locked: boolean }) {
  const f = (k: keyof RulesBody) => (e: ChangeEvent<HTMLInputElement>) => set({ ...rules, [k]: k === "frame_ok" ? e.target.checked : e.target.value });
  return (
    <fieldset className="rig-form sc-rules" disabled={locked}>
      <legend className="label">판정 기준</legend>
      <label><span className="label">공차 합 (mm)</span><input className="input num" inputMode="decimal" value={rules.tolerance_mm} onChange={f("tolerance_mm")} placeholder="없으면 명목까지만" /></label>
      <label><span className="label">공차 출처</span><input className="input" maxLength={200} value={rules.tolerance_source} onChange={f("tolerance_source")} /></label>
      <label><span className="label">최소 거리 (mm)</span><input className="input num" inputMode="decimal" value={rules.min_clear_mm} onChange={f("min_clear_mm")} /></label>
      <label><span className="label">기준 출처</span><input className="input" maxLength={200} value={rules.min_source} onChange={f("min_source")} /></label>
      <label className="wide pl-check"><input type="checkbox" checked={rules.frame_ok} onChange={f("frame_ok")} />
        <span>고른 솔리드를 모두 같은 조립 좌표계 · 기준면에서 적었습니다</span></label>
    </fieldset>
  );
}

/** 위에서 본 모양(XY)과 옆에서 본 Z 범위(XZ). 고른 쌍은 진하게, 겹침 범위는 점선 상자 */
function Views({ views, pick }: { views: SolidView[]; pick: PairRow | null }) {
  const drawn = views.filter((v) => v.shape);
  const box = useMemo(() => {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity;
    for (const v of drawn) {
      const s = v.shape!;
      const pts = s[0] === "poly" ? s[1] : [[s[1][0] - s[1][2], s[1][1] - s[1][2]], [s[1][0] + s[1][2], s[1][1] + s[1][2]]];
      for (const [x, y] of pts) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      z0 = Math.min(z0, v.z![0]); z1 = Math.max(z1, v.z![1]);
    }
    const pad = Math.max(x1 - x0, y1 - y0, z1 - z0, 1) * 0.08;
    return { x0: x0 - pad, y0: y0 - pad, x1: x1 + pad, y1: y1 + pad, z0: z0 - pad, z1: z1 + pad };
  }, [drawn]);
  if (!drawn.length) return <p className="sc-why">그릴 수 있는 솔리드가 없습니다.</p>;
  const w = box.x1 - box.x0, h = box.y1 - box.y0, zh = box.z1 - box.z0;
  const on = (id: string) => !pick || pick.a === id || pick.b === id;
  const fy = (y: number) => box.y0 + box.y1 - y, fz = (z: number) => box.z0 + box.z1 - z; // 위가 +Y · +Z
  const label = (v: SolidView, x: number, y: number, size: number) => <text x={x} y={y} fontSize={size}>{v.label}</text>;
  const wh = pick?.where;
  return (
    <div className="sc-views">
      <figure className="sc-fig">
        <svg viewBox={`${box.x0} ${box.y0} ${w} ${h}`} role="img" aria-label="위에서 본 솔리드 배치(XY)" preserveAspectRatio="xMidYMid meet">
          {drawn.map((v) => { const s = v.shape!; return (
            <g key={v.id} className={on(v.id) ? "sc-on" : "sc-off"}>
              {s[0] === "poly" ? <polygon points={s[1].map(([x, y]) => `${x},${fy(y)}`).join(" ")} vectorEffect="non-scaling-stroke" />
                : <circle cx={s[1][0]} cy={fy(s[1][1])} r={s[1][2]} vectorEffect="non-scaling-stroke" />}
              {label(v, s[0] === "poly" ? s[1][0][0] : s[1][0], s[0] === "poly" ? fy(s[1][0][1]) : fy(s[1][1]), Math.max(w, h) * 0.04)}
            </g>); })}
          {wh && wh.x[1] > wh.x[0] && wh.y[1] > wh.y[0] && <rect className="sc-where" x={wh.x[0]} y={fy(wh.y[1])} width={wh.x[1] - wh.x[0]} height={wh.y[1] - wh.y[0]} vectorEffect="non-scaling-stroke" />}
        </svg>
        <figcaption>위에서 본 모양(XY, mm)</figcaption>
      </figure>
      <figure className="sc-fig">
        <svg viewBox={`${box.x0} ${box.z0} ${w} ${zh}`} role="img" aria-label="옆에서 본 높이 범위(XZ)" preserveAspectRatio="xMidYMid meet">
          {drawn.map((v) => { const s = v.shape!;
            const xs = s[0] === "poly" ? s[1].map((p) => p[0]) : [s[1][0] - s[1][2], s[1][0] + s[1][2]];
            const a = Math.min(...xs), b = Math.max(...xs);
            return <g key={v.id} className={on(v.id) ? "sc-on" : "sc-off"}><rect x={a} y={fz(v.z![1])} width={b - a} height={v.z![1] - v.z![0]} vectorEffect="non-scaling-stroke" /></g>; })}
          {wh && wh.z[1] > wh.z[0] && wh.x[1] > wh.x[0] && <rect className="sc-where" x={wh.x[0]} y={fz(wh.z[1])} width={wh.x[1] - wh.x[0]} height={wh.z[1] - wh.z[0]} vectorEffect="non-scaling-stroke" />}
        </svg>
        <figcaption>옆에서 본 높이 범위(XZ, mm){wh && !wh.exact && " · 점선 상자는 두 외곽 상자의 겹침 범위입니다"}</figcaption>
      </figure>
    </div>
  );
}

function Result({ res, views }: { res: CheckResult; views: SolidView[] }) {
  const [pick, setPick] = useState<PairRow | null>(null);
  useEffect(() => setPick(null), [res]);
  const r = res.report;
  return (
    <div className="sc-result">
      <p className="pl-sum">{res.summary}</p>
      <Views views={views} pick={pick} />
      <div className="m-table-wrap">
        <table className="rig-table sc-table"><caption className="sr-only">쌍별 정적 겹침 판정</caption>
          <thead><tr><th className="th">쌍</th><th className="th">판정</th><th className="th num">겹침 체적</th><th className="th num">최단거리</th><th className="th num">관통 깊이</th><th className="th">까닭</th></tr></thead>
          <tbody>{res.rows.map((row) => (
            <tr key={`${row.a}-${row.b}`} data-pick={pick?.a === row.a && pick?.b === row.b || undefined} onClick={() => setPick(row)}>
              <td className="td"><button type="button" className="btn-quiet" onClick={() => setPick(row)}>{row.pair}</button></td>
              <td className="td"><Word {...TONE[row.status]}>{row.status_label}</Word>{row.reference && row.reference !== row.status && <span className="block sc-why">계산상 {REF_KO[row.reference] ?? ""}</span>}</td>
              <td className="td num">{row.volume_mm3 !== undefined ? `${row.volume_mm3.toFixed(3)} mm³` : ""}</td>
              <td className="td num">{row.distance_mm !== undefined ? n2(row.distance_mm) : row.aabb_gap_mm !== undefined ? `≥ ${n2(row.aabb_gap_mm)}` : ""}</td>
              <td className="td num">{row.depth_mm ? n2(row.depth_mm) : ""}</td>
              <td className="td sc-why">{row.detail}</td>
            </tr>))}</tbody>
        </table>
      </div>
      <details className="sc-report"><summary>보고서</summary>
        <ul className="pl-ev">
          <li>계산 도구: {r.tool} · 규칙 {r.rule_version}</li>
          <li>허용오차 <span className="num">{r.eps_mm} mm</span> · 외곽 상자 거리가 기준 + 공차 + <span className="num">{r.far_margin_mm} mm</span> 이상이면 정밀 계산 생략</li>
          <li>기준: 좌표계 확인 {r.rules.frame_ok ? "함" : "안 함"} · 공차 합 {r.rules.tolerance_mm === null ? "없음" : n2(r.rules.tolerance_mm)}{r.rules.tolerance_source && ` (${r.rules.tolerance_source})`}
            {" "}· 최소 거리 {r.rules.min_clear_mm === null ? "없음" : n2(r.rules.min_clear_mm)}{r.rules.min_source && ` (${r.rules.min_source})`}</li>
          <li>제외 형상: {r.excluded.length ? r.excluded.map((e) => `${e.label} ${e.name} ${e.status_label}(${e.why})`).join(" · ") : "없음"}</li>
          <li>실패 쌍: {r.failed.length ? r.failed.map((f) => `${f.pair} ${f.status_label}`).join(" · ") : "없음"}</li>
          <li>미확인: {r.unchecked.join(" · ")}</li>
        </ul>
      </details>
    </div>
  );
}

export default function SolidCheckPanel({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const [solids, setSolids] = useState<Solid[] | null>(null);
  const [checks, setChecks] = useState<CheckRow[]>([]);
  const [edit, setEdit] = useState(false);
  const [lost, setLost] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [rules, setRules] = useState<RulesBody>(emptyRules);
  const [editing, setEditing] = useState<{ id?: string; form: Form; version?: number } | null>(null);
  const [preview, setPreview] = useState<{ result: CheckResult; views: SolidView[] } | null>(null);
  const [full, setFull] = useState<CheckFull | null>(null);
  const [side, setSide] = useState<"then" | "now">("now");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    try { const r = await solidApi.list(projectId); setSolids(r.solids); setChecks(r.checks); setEdit(r.access.edit); setLost(""); }
    catch (e) { setLost((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);

  const act = async <T,>(fn: () => Promise<T>, then: (r: T) => void) => {
    setBusy(true); setErr("");
    try { then(await fn()); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const save = (f: Form) => act(
    () => (editing?.id ? solidApi.put(projectId, editing.id, toSpec(f), editing.version ?? 0) : solidApi.add(projectId, toSpec(f))),
    (r) => { toast(`${r.solid.label} ${r.solid.spec.name}을 저장했습니다.`, "ok"); setEditing(null); setPreview(null); void load(); });
  const drop = (s: Solid) => act(() => solidApi.remove(projectId, s.id), () => {
    toast(`${s.label}을 지웠습니다. 이 솔리드를 쓴 기록은 「솔리드가 지워짐」으로 바뀝니다.`, "ok"); setPicked((p) => p.filter((x) => x !== s.id)); void load(); });
  const look = () => act(() => solidApi.preview(projectId, picked, rules), (r) => { setPreview({ result: r.result, views: r.views }); setFull(null); });
  const record = () => act(() => solidApi.record(projectId, picked, rules), (r) => { setFull(r); setSide("now"); setPreview(null); toast(`${r.check.label}로 기록했습니다.`, "ok"); void load(); });
  const open = (id: string) => act(() => solidApi.one(projectId, id), (r) => { setFull(r); setSide("now"); setPreview(null); });
  const recheck = () => full && act(() => solidApi.recheck(projectId, full.check.id), (r) => { setFull(r); toast(`지금 솔리드로 재검사해 ${r.check.label}로 남겼습니다.`, "ok"); void load(); });

  if (!solids) return <LoadState what="정밀 검사를" lost={lost} retry={load} />;
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const rec = full?.check, now = full?.now;
  const shown = rec ? (side === "then" || !now?.result ? rec.snapshot.result : now.result) : preview?.result;
  const views = rec ? rec.snapshot.views : preview?.views ?? [];

  return (
    <div className="rig">
      <section className="card" aria-label="정밀 검사">
        <div className="sec-h"><h2>정밀 검사</h2><span className="sec-n num">{solids.length}</span>
          {edit && <div className="sec-acts"><button type="button" className={solids.length ? "btn-ghost" : "btn-primary"} onClick={() => setEditing({ form: blank })}>
            <Plus className="h-4 w-4" strokeWidth={1.75} />솔리드 등록</button></div>}</div>
        <p className="sec-note sc-pad">시범 기능입니다. 등록한 직육면체 · Z축 원기둥 · 볼록 다각형 기둥 사이의 정적 겹침 · 접촉 · 최단거리만 해석식으로 계산합니다.
          STEP 파일과 X · Y축 회전은 아직 계산하지 않습니다. 삽입 경로 · 조립 순서 · 변형 · 실물 조립은 따로 확인해야 합니다.</p>
        {err && <p role="alert" className="rig-err">{err}</p>}
        {editing && <SolidForm key={editing.id ?? "new"} init={editing.form} busy={busy} onSave={(f) => void save(f)} onCancel={() => setEditing(null)} />}
        {solids.length === 0 && !editing ? <Empty compact>등록한 솔리드가 없습니다. 검사할 두 형상의 치수와 배치를 적어 주세요.</Empty>
          : <ul className="base-list">{solids.map((s) => (
            <li key={s.id}><label className="pl-check"><input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} aria-label={`${s.label} 고르기`} />
              <div><b>{s.label} · {s.spec.name}</b> <span className="sc-why">{KIND[s.spec.kind]} · {dims(s)} · {s.version}판</span>
                <p className="shelf-meta">{s.check.status === "ready" ? <Word tone="neutral" shape="ok">계산 가능</Word>
                  : <Word {...TONE[s.check.status]}>{s.check.status === "invalid" ? "형상 오류" : "계산 불가"}</Word>}
                  {s.check.why && <span className="sc-why">{s.check.why}</span>}{s.spec.source && <span>출처 {s.spec.source}</span>}
                  <PersonTag email={s.updated_by} /><span className="num">{fmtNear(s.updated_at)}</span></p></div></label>
              {edit && <span className="sc-acts"><button type="button" className="btn-quiet" onClick={() => setEditing({ id: s.id, form: toForm(s), version: s.version })}>고치기</button>
                <button type="button" className="btn-quiet" disabled={busy} onClick={() => void drop(s)}>지우기</button></span>}</li>))}</ul>}
        {solids.length > 1 && <>
          <Rules rules={rules} set={setRules} locked={busy} />
          <div className="sc-go"><small>고른 솔리드 {picked.length}개 · 쌍 {picked.length * (picked.length - 1) / 2}개</small>
            <button type="button" className="btn-ghost" disabled={busy || picked.length < 2} onClick={() => void look()}>미리보기</button>
            {edit && <button type="button" className="btn-primary" disabled={busy || picked.length < 2} onClick={() => void record()}>{busy ? "계산하는 중" : "검사 기록 남기기"}</button>}</div>
        </>}
      </section>

      {rec && now && <section className="card" data-ax-sel={`solid_check:${rec.id}`} data-ax-label={`${rec.label} 정밀 검사`}>
        <div className="sec-h"><h2>{rec.label}</h2><Word {...STATE[now.state.state]}>{now.state.label}</Word>
          <div className="sec-acts">{edit && !rec.superseded_by && now.state.state !== "gone" && <button type="button" className={now.state.state === "recheck" ? "btn-primary" : "btn-ghost"} disabled={busy} onClick={() => void recheck()}>지금 솔리드로 재검사</button>}
            <button type="button" className="btn-quiet" onClick={() => setFull(null)}>닫기</button></div></div>
        <p className="shelf-meta sc-pad"><PersonTag email={rec.created_by} /><span className="num">{fmtNear(rec.created_at)}</span>
          {Object.values(rec.snapshot.solids).map((s) => <span key={s.label}>{s.label} {s.version}판</span>)}</p>
        {now.state.changed.length > 0 && <ul className="pl-ev">{now.state.changed.map((c) => <li key={c.label}>{c.label} 형상이 {c.was}판 → {c.now}판으로 바뀜</li>)}</ul>}
        {now.state.gone.length > 0 && <p className="sc-why sc-pad">지워진 솔리드: {now.state.gone.join(", ")}. 남은 솔리드를 골라 새로 검사해 주세요.</p>}
        {full?.withdrawn?.map((w) => <p key={w} role="status" className="sc-pad"><Word tone="warn" shape="warn" wrap>{w}</Word></p>)}
        {now.result && <SegChoice className="mt-2" size="sm" label="보기" value={side} onChange={(v) => setSide(v as "then" | "now")} items={[{ id: "then", label: "당시 보기" }, { id: "now", label: "최신과 비교" }]} />}
        {shown && <Result res={shown} views={views} />}
      </section>}
      {!rec && preview && <section className="card" aria-label="검사 미리보기"><div className="sec-h"><h2>미리보기</h2><small>저장하지 않았습니다</small></div><Result res={preview.result} views={preview.views} /></section>}

      {checks.length > 0 && <section className="card" aria-label="검사 기록">
        <div className="sec-h"><h2>검사 기록</h2><span className="sec-n num">{checks.length}</span></div>
        <ul className="base-list">{checks.map((c) => (
          <li key={c.id} data-ax-sel={`solid_check:${c.id}`} data-ax-label={`${c.label} 정밀 검사`}><div><b>{c.label}</b> <span className="sc-why">{c.summary}</span>
            <p className="shelf-meta"><Word {...STATE[c.state.state]}>{c.state.label}</Word><PersonTag email={c.created_by} /><span className="num">{fmtNear(c.created_at)}</span></p></div>
            <button type="button" className="btn-ghost" onClick={() => void open(c.id)}>열기</button></li>))}</ul>
      </section>}
    </div>
  );
}
