// Platform 4.92.0 · 차이 행 → 평면 검토 위치 → 기록 → 변경 후 재검사 (RD-AX 5.0 작업 단위 13, ADR 094)
//  · 기준판의 바뀐 부품 행에서 연다. 부품과 하우징 개구를 같은 보드 좌표에 놓고 이전 · 현재 · 정렬안 세 칸을 서버가 계산한다
//  · 기록(RV)은 그때의 판 · 칸 값 · 기준을 고정한다. 동료가 읽은 칸을 고치면 「다시 확인」이 되고, 최신 판에서 재검사한다
//  · 평면 결과는 한 축의 여유뿐이다. 벽 두께 · 다른 방향 · 삽입 경로 · 실물 조립은 미확인으로 늘 함께 적는다
//  · 기준판에는 쓰지 않는다. 고른 정렬안을 반영하는 일은 「검토할 제안」(단위 08)에서 한다
import { useCallback, useEffect, useRef, useState, type ChangeEvent } from "react";
import { fmtNear } from "../../api/client";
import { planarApi, planarLink, type PlanarAligned, type PlanarColumn, type PlanarCompare, type PlanarDecision, type PlanarFull,
  type PlanarLocation, type PlanarReapply, type PlanarRect, type PlanarState, type PlanarStatus, type PlanarView, type RulesBody } from "../../api/planar";
import { PersonTag } from "../People";
import { SegChoice } from "../SegTabs";
import { SheetDialog, useSheet } from "../SheetDialog";
import { Word, type WordTone } from "../ui";
import type { MarkShape } from "../Glyphs";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const STATUS: Record<PlanarStatus, { tone: WordTone; shape: MarkShape }> = {
  pass: { tone: "accent", shape: "ok" }, fail: { tone: "danger", shape: "stop" }, undetermined: { tone: "warn", shape: "warn" },
};
const STATE: Record<PlanarState, { tone: WordTone; shape: MarkShape }> = {
  keep: { tone: "accent", shape: "ok" }, recheck: { tone: "warn", shape: "warn" }, confirm: { tone: "warn", shape: "warn" }, hidden: { tone: "muted", shape: "idle" },
};
const FIELD: Record<string, string> = { x_mm: "X 좌표", y_mm: "Y 좌표", size_x_mm: "X 폭", size_y_mm: "Y 폭", "*": "붙인 파일" };
const n2 = (v?: number | null) => (v === undefined || v === null ? "" : `${v.toFixed(2)} mm`);
const signed = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(2)} mm`;
const emptyRules: RulesBody = { tolerance_mm: "", tolerance_source: "", min_clear_mm: "", min_source: "", frame_ok: false };
const asBody = (r?: PlanarView["rules"]): RulesBody => r
  ? { tolerance_mm: r.tolerance_mm === null ? "" : String(r.tolerance_mm), tolerance_source: r.tolerance_source,
    min_clear_mm: r.min_clear_mm === null ? "" : String(r.min_clear_mm), min_source: r.min_source, frame_ok: r.frame_ok } : emptyRules;
const STATUS_KO: Record<PlanarStatus, string> = { pass: "적합", fail: "부적합", undetermined: "미판정" };

/** 같은 보드 좌표의 평면 그림. 이전은 점선, 현재는 실선. 색만으로 가르지 않고 이름표를 함께 단다 */
function Plane({ loc, part, mech }: { loc: PlanarLocation; part: string; mech: string }) {
  if (!loc.view) return <p className="pl-none">좌표와 폭이 있는 항목이 없어 그림을 그리지 않았습니다.</p>;
  const v = loc.view, flip = (y: number) => v.y + v.h - (y - v.y); // 보드 좌표는 위가 +Y
  const box = (r: PlanarRect | null, cls: string, name: string) => r && (
    <g className={cls} data-partial={r.partial || undefined}>
      <rect x={r.x0} y={flip(r.y1)} width={r.x1 - r.x0} height={r.y1 - r.y0} vectorEffect="non-scaling-stroke" />
      <text x={r.x0} y={flip(r.y1) - v.h * 0.015} fontSize={v.h * 0.045}>{name}</text>
    </g>);
  const s = loc.shapes;
  return (
    <figure className="pl-fig">
      <svg viewBox={`${v.x} ${v.y} ${v.w} ${v.h}`} role="img" aria-label={`${part}와 ${mech}의 ${loc.axis.toUpperCase()} 방향 평면 위치`} preserveAspectRatio="xMidYMid meet">
        {box(s.open_before, "pl-open pl-was", "")}
        {box(s.open_after, "pl-open", mech)}
        {box(s.part_before, "pl-part pl-was", "")}
        {box(s.part_after, "pl-part", part)}
      </svg>
      <figcaption>점선은 바탕 기준판, 실선은 이 판입니다. 보드 좌표(mm){Object.values(s).some((r) => r?.partial) && " · 다른 축 크기를 모르는 항목은 띠로 그렸습니다"}</figcaption>
    </figure>
  );
}

function Cell({ c, aligned }: { c: PlanarColumn | PlanarAligned | null; aligned?: boolean }) {
  if (!c) return <td className="td">바탕 판 없음</td>;
  const st = STATUS[c.status];
  const a = aligned ? (c as PlanarAligned) : null;
  return (
    <td className="td">
      <Word {...st}>{c.status_label}</Word>
      {a && <span className="block num">개구 {signed(a.move_mm)} 이동 ({n2(a.from_mm)} → {n2(a.to_mm)})</span>}
      {c.residual_mm !== undefined && <span className="block">중심 편차 <b className="num">{n2(c.residual_mm)}</b></span>}
      {c.nominal_mm !== undefined && <span className="block">명목 여유 <b className="num">{n2(c.nominal_mm)}</b></span>}
      {c.worst_mm !== undefined && <span className="block">최악 여유 <b className="num">{n2(c.worst_mm)}</b></span>}
      <span className="block pl-why">{c.detail}</span>
      {a?.note && <span className="block pl-why">{a.note}</span>}
      {a?.needed_open_width_mm !== undefined && <span className="block pl-why">중심을 맞춰도 모자랍니다. 필요한 개구 폭 {n2(a.needed_open_width_mm)}</span>}
    </td>
  );
}

function Columns({ cmp, titles }: { cmp: PlanarCompare; titles: [string, string] }) {
  const cur = cmp.current.values;
  return (
    <div className="m-table-wrap">
      <table className="rig-table pl-table"><caption className="sr-only">이전 · 현재 · 정렬안 평면 여유</caption>
        <thead><tr><th className="th">바탕 기준판</th><th className="th">이 판</th><th className="th">정렬안</th></tr></thead>
        <tbody><tr><Cell c={cmp.before} /><Cell c={cmp.current} /><Cell c={cmp.aligned} aligned /></tr></tbody>
      </table>
      {cur.part_center !== null && <p className="pl-note num">{titles[0]} 중심 {n2(cur.part_center)} · 폭 {n2(cur.part_width)} / {titles[1]} 중심 {n2(cur.open_center)} · 폭 {n2(cur.open_width)}</p>}
      <p className="pl-sum">{cmp.summary}</p>
    </div>
  );
}

function Rules({ rules, set, locked }: { rules: RulesBody; set: (r: RulesBody) => void; locked: boolean }) {
  const f = (k: keyof RulesBody) => (e: ChangeEvent<HTMLInputElement>) => set({ ...rules, [k]: k === "frame_ok" ? e.target.checked : e.target.value });
  return (
    <fieldset className="rig-form pl-rules" disabled={locked}>
      <legend className="label">판정 기준</legend>
      <label><span className="label">공차 합 (mm)</span><input className="input num" inputMode="decimal" value={rules.tolerance_mm} onChange={f("tolerance_mm")} placeholder="없으면 명목까지만" /></label>
      <label><span className="label">공차 출처</span><input className="input" maxLength={200} value={rules.tolerance_source} onChange={f("tolerance_source")} placeholder="예: 승인 공차표 판" /></label>
      <label><span className="label">최소 여유 (mm)</span><input className="input num" inputMode="decimal" value={rules.min_clear_mm} onChange={f("min_clear_mm")} /></label>
      <label><span className="label">기준 출처</span><input className="input" maxLength={200} value={rules.min_source} onChange={f("min_source")} placeholder="예: 기구 설계 기준 판" /></label>
      <label className="wide pl-check"><input type="checkbox" checked={rules.frame_ok} onChange={f("frame_ok")} />
        <span>두 항목의 좌표와 폭을 같은 보드 좌표 · 기준면에서 적었습니다</span></label>
    </fieldset>
  );
}

function Decisions({ projectId, full, edit, onDone, toast }: { projectId: string; full: PlanarFull; edit: boolean; onDone: (d: PlanarDecision[]) => void; toast: Toast }) {
  const [option, setOption] = useState("");
  const [state, setState] = useState<"adopted" | "rejected" | "held">("rejected");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [trying, setTrying] = useState<{ id: string; width: string; open: string; out?: PlanarReapply } | null>(null);
  const save = async () => {
    setBusy(true); setErr("");
    try { const r = await planarApi.decide(projectId, full.review.id, { option, state, reason, reopen_on: [] }); onDone(r.decisions); setOption(""); setReason(""); toast(`${r.decision.label}로 남겼습니다.`, "ok"); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const tryOn = async () => {
    if (!trying) return;
    try {
      const values: Record<string, number> = {};
      if (trying.width.trim()) values.part_width = Number(trying.width);
      if (trying.open.trim()) values.open_width = Number(trying.open);
      setTrying({ ...trying, out: await planarApi.reapply(projectId, trying.id, { values, label: "새 조건" }) });
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <section className="base-part"><div className="side-h"><h3>결정 기록</h3><span className="num">{full.decisions.length}</span></div>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {full.decisions.length > 0 && <ul className="base-list">{full.decisions.map((d) => (
        <li key={d.id}><div><b>{d.label} · {d.state_label} · {d.option}</b>
          <p>{d.reason || "사유 없음"} · 근거판 {d.basis.board_rev} {d.basis.name} · {d.basis.review}</p>
          <p className="shelf-meta"><PersonTag email={d.created_by} /><span className="num">{fmtNear(d.created_at)}</span></p>
          {trying?.id === d.id ? <div className="pl-try">
            <label><span className="label">새 부품 폭 (mm)</span><input className="input num" inputMode="decimal" value={trying.width} onChange={(e) => setTrying({ ...trying, width: e.target.value, out: undefined })} /></label>
            <label><span className="label">새 개구 폭 (mm)</span><input className="input num" inputMode="decimal" value={trying.open} onChange={(e) => setTrying({ ...trying, open: e.target.value, out: undefined })} /></label>
            <button type="button" className="btn-ghost" onClick={() => void tryOn()}>다시 계산</button>
            {trying.out && <p className="pl-why">{trying.out.note}{trying.out.result && <> <Word {...STATUS[trying.out.result.status]}>{trying.out.result.status_label}</Word> {trying.out.result.detail}</>}</p>}
          </div> : <button type="button" className="btn-quiet" onClick={() => setTrying({ id: d.id, width: "", open: "" })}>다른 조건에 쓰기 전 확인</button>}
        </div></li>))}</ul>}
      {edit && <div className="rig-form pl-decide">
        <label className="wide"><span className="label">정한 안</span><input className="input" maxLength={300} value={option} onChange={(e) => setOption(e.target.value)} placeholder="예: 개구를 정렬안대로 옮김" /></label>
        <SegChoice label="결정" value={state} onChange={(v) => setState(v as typeof state)} items={[{ id: "adopted", label: "채택" }, { id: "rejected", label: "기각" }, { id: "held", label: "보류" }]} />
        <label className="wide"><span className="label">사유{state !== "adopted" && " (필수)"}</span><input className="input" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
        <div className="wide goal-end"><small>이 기록의 판 · 값과 함께 남습니다. 다른 조건에 그대로 물려주지 않습니다</small>
          <button type="button" className="btn-ghost" disabled={busy || !option.trim() || (state !== "adopted" && !reason.trim())} onClick={() => void save()}>결정 남기기</button></div>
      </div>}
    </section>
  );
}

export default function PlanarReview({ projectId, baselineId, part, reviewId, edit, onClose, toast }: {
  projectId: string; /** 차이 행의 기준판(작업안) */ baselineId?: string; part?: string; /** 공유 주소로 연 기록 */ reviewId?: string;
  edit: boolean; onClose: () => void; toast: Toast;
}) {
  const sheet = useSheet(onClose);
  const [view, setView] = useState<PlanarView | null>(null);
  const [full, setFull] = useState<PlanarFull | null>(null);
  const [mech, setMech] = useState("");
  const [axis, setAxis] = useState("");
  const [rules, setRules] = useState<RulesBody>(emptyRules);
  const [side, setSide] = useState<"then" | "now">("now");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const asked = useRef(0);
  const wait = useRef(0);

  const look = useCallback(async (b: { mech?: string; axis?: string; rules?: RulesBody }) => {
    if (!baselineId || !part) return;
    const n = ++asked.current;
    try {
      const v = await planarApi.view(projectId, { baseline_id: baselineId, part, ...b });
      if (n !== asked.current) return; // 빠르게 바꾸면 마지막 것만 그린다
      setView(v); setMech(v.mech); setAxis(v.axis); setErr("");
      if (!b.rules) setRules(asBody(v.rules));
    } catch (e) { if (n === asked.current) setErr((e as Error).message); }
  }, [projectId, baselineId, part]);
  useEffect(() => { void look({}); return () => window.clearTimeout(wait.current); }, [look]);
  const openRec = useCallback(async (id: string) => {
    try { setFull(await planarApi.one(projectId, id)); setSide("now"); setErr(""); } catch (e) { setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { if (reviewId) void openRec(reviewId); }, [reviewId, openRec]);

  const record = async () => {
    if (!view) return;
    setBusy(true); setErr("");
    try {
      const r = await planarApi.record(projectId, { baseline_id: view.baseline.id, part: view.part, mech, axis, rules });
      setFull(r); toast(`${r.review.label}로 기록했습니다.`, "ok"); void look({ mech, axis, rules });
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const recheck = async () => {
    if (!full) return;
    setBusy(true); setErr("");
    try { const r = await planarApi.recheck(projectId, full.review.id); setFull(r); toast(`최신 판에서 재검사해 ${r.review.label}로 남겼습니다.`, "ok"); void look({ mech, axis, rules }); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const copy = async () => {
    if (!full) return;
    try { await navigator.clipboard.writeText(planarLink(projectId, full.review.id)); toast("같은 위치를 다시 여는 주소를 복사했습니다.", "ok"); }
    catch { toast("주소를 복사하지 못했습니다.", "err"); }
  };

  const rec = full?.review, now = full?.now;
  const cmp = rec ? (side === "then" ? rec.snapshot.compare : now?.compare ?? rec.snapshot.compare) : view?.compare;
  const loc = rec ? (side === "then" ? rec.snapshot.location : now?.location ?? rec.snapshot.location) : view?.location;
  const pk = rec?.part_key ?? view?.part ?? part ?? "", mk = rec?.mech_key ?? mech;
  const titles: [string, string] = [(rec?.snapshot.titles ?? view?.titles ?? {})[pk] ?? pk, (rec?.snapshot.titles ?? view?.titles ?? {})[mk] ?? mk];
  const st = now ? STATE[now.state.state] : null;
  const kicker = rec ? `${rec.board_rev} · ${rec.label}` : view ? `${view.baseline.board_rev} ${view.parent ? `${view.parent.name} 대비 ` : ""}${view.baseline.name}` : "";

  return (
    <SheetDialog sheet={sheet} title={`${pk} 평면 검토`} kicker={kicker} width={860} locked={busy}
      note={rec ? "기록은 지우지 않습니다. 재검사는 새 기록으로 남습니다" : "저장하지 않고 계산만 합니다. 기록하면 같은 위치를 다시 열 수 있습니다"}
      footer={<>
        {rec && <button type="button" className="btn-ghost" onClick={() => void copy()}>링크 복사</button>}
        {rec && edit && !rec.superseded_by && <button type="button" className={now?.state.state === "keep" ? "btn-ghost" : "btn-primary"} disabled={busy || now?.state.state === "hidden"} onClick={() => void recheck()}>최신 판에서 재검사</button>}
        {!rec && edit && view?.compare && <button type="button" className="btn-primary" disabled={busy || !mech} onClick={() => void record()}>{busy ? "기록하는 중" : "검토 기록 남기기"}</button>}
        {rec && view && <button type="button" className="btn-quiet" onClick={() => setFull(null)}>위치로 돌아가기</button>}
      </>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {rec && now && st && <section className="base-part" data-ax-sel={`planar:${rec.id}`} data-ax-label={`${rec.label} ${rec.part_key} 평면 검토`}>
        <div className="side-h"><h3>{rec.label} · {titles[0]} · {titles[1]} · {rec.axis.toUpperCase()} 방향</h3><Word {...st}>{now.state.label}</Word></div>
        <p className="shelf-meta"><span>{rec.snapshot.parent_name && `${rec.snapshot.parent_name} 대비 `}{rec.snapshot.baseline_name}에서 기록</span><PersonTag email={rec.created_by} /><span className="num">{fmtNear(rec.created_at)}</span>
          {now.latest && <span>최신: {now.latest.board_rev} {now.latest.name}</span>}</p>
        {now.state.evidence.length > 0 && <ul className="pl-ev">{now.state.evidence.map((e, i) => <li key={i}>{e.item} {FIELD[e.field] ?? e.field}{e.kind === "attribute" ? <> <del className="num">{e.before || "없음"}</del> → <span className="num">{e.after || "없음"}</span></> : e.kind === "removed" ? " 항목이 빠짐" : " 파일이 바뀜"}</li>)}</ul>}
        {now.state.untouched.length > 0 && now.state.state === "keep" && <p className="pl-why">바뀌었지만 이 판정의 근거가 아닌 칸: {now.state.untouched.join(", ")}</p>}
        {rec.superseded_by && <p><Word tone="muted" shape="idle">재검사한 새 기록이 있습니다</Word></p>}
        {full?.withdrawn?.map((w) => <p key={w} role="status"><Word tone="warn" shape="warn" wrap>{w}</Word></p>)}
        <SegChoice className="mt-2" size="sm" label="보기" value={side} onChange={(v) => setSide(v as "then" | "now")} items={[{ id: "then", label: "당시 보기" }, { id: "now", label: "최신과 비교" }]} />
      </section>}
      {!rec && view && <div className="pl-top">
        <SegChoice size="sm" label="축" value={axis} onChange={(a) => { setAxis(a); void look({ mech, axis: a, rules }); }} items={[{ id: "x", label: "X 방향" }, { id: "y", label: "Y 방향" }]} />
        <label><span className="label">견줄 개구</span>
          <select className="input w-auto" value={mech} onChange={(e) => { setMech(e.target.value); void look({ mech: e.target.value, axis, rules }); }}>
            <option value="">고르기</option>
            {view.candidates.map((c) => <option key={c.key} value={c.key} disabled={!c.ready}>{c.title}{c.related ? " · 관계 확인됨" : ""}{c.ready ? "" : ` · ${c.missing.join(", ")} 없음`}</option>)}
          </select></label>
        {!view.candidates.some((c) => c.ready) && <p className="pl-why">이 축의 중심 좌표와 폭이 있는 기구 항목이 없습니다. 기준 항목에서 개구의 좌표와 폭을 넣어 주세요.</p>}
      </div>}
      {loc && <Plane loc={loc} part={pk} mech={mk} />}
      {cmp && <Columns cmp={cmp} titles={titles} />}
      {!rec && view && <Rules rules={rules} locked={busy} set={(r) => { // 적는 동안은 기다렸다가 한 번만 다시 계산한다
        setRules(r); window.clearTimeout(wait.current); wait.current = window.setTimeout(() => void look({ mech, axis, rules: r }), 400); }} />}
      {rec && full && <Decisions projectId={projectId} full={full} edit={edit} onDone={(d) => setFull({ ...full, decisions: d })} toast={toast} />}
      {!rec && view && view.reviews.length > 0 && <section className="base-part"><div className="side-h"><h3>이 부품의 검토 기록</h3><span className="num">{view.reviews.length}</span></div>
        <ul className="base-list">{view.reviews.map((r) => { const s = STATE[r.state.state]; return (
          <li key={r.id} data-ax-sel={`planar:${r.id}`} data-ax-label={`${r.label} ${pk} 평면 검토`}><div><b>{r.label} · {r.mech_key} · {r.axis.toUpperCase()} 방향</b>
            <p className="shelf-meta"><span>{r.board_rev}</span><Word {...STATUS[r.status]}>{STATUS_KO[r.status]}</Word><Word {...s}>{r.state.label}</Word><PersonTag email={r.created_by} /><span className="num">{fmtNear(r.created_at)}</span>{r.superseded_by && <span>재검사함</span>}</p></div>
            <button type="button" className="btn-ghost" onClick={() => void openRec(r.id)}>열기</button></li>); })}</ul></section>}
    </SheetDialog>
  );
}
