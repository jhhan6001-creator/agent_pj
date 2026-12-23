// Platform 4.22.0 · 설계함(계획안 5 · 6장, ADR 045): PCB · 하우징 파일을 올리고 같은 화면에서 겹쳐 본다
//  · 왼쪽: 설계 파일과 판본, 가운데: 겹쳐 보기(원본 선분 · 호를 그대로 그림), 오른쪽: 지금 볼 항목과 다음 조치
//  · 판정은 서버가 원본 곡선으로 계산한다. 화면의 그림은 위치 확인용이며 합격을 정하지 않는다.
//  · 상태는 글자 · 아이콘 · 색을 함께 쓴다. 움직임 효과는 쓰지 않는다(자동 회전 · 미끄러짐 없음).
//  · 공유 링크는 보기 상태만 담고, 받는 사람이 열 때 서버가 과제 권한을 다시 확인한다.
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type MouseEvent } from "react";
import { Maximize2, ZoomIn, ZoomOut } from "lucide-react";
import { IconAlign, IconApprove, IconComment, IconFail, IconShare, IconSkip, IconUnknown, IconUpload } from "./icons/AxIcons";
import { api, ApiError, fmtAgo, type DesignAlignCandidate, type DesignBoxData, type DesignFile, type DesignItem, type DesignPairDetail,
  type DesignPrim, type DesignRules, type DesignStatus } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { copyText } from "../lib/clipboard";
import ActionButton from "./ActionButton";
import { PersonTag } from "./People";
import { SegTabs } from "./SegTabs";
import { askValue } from "../lib/ask";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type View = { cx: number; cy: number; zoom: number };
const STATUS_CLS: Record<DesignStatus, string> = { pass: "text-ok", fail: "text-danger", undetermined: "text-warn", na: "text-fg-muted" };
const STATUS_ICON: Record<DesignStatus, typeof IconApprove> = { pass: IconApprove, fail: IconFail, undetermined: IconUnknown, na: IconSkip };
const RULE_FIELDS: [keyof DesignRules, string][] = [
  ["min_edge_clearance_mm", "외곽 최소 간격"], ["hole_offset_max_mm", "홀 허용 편차"], ["assembly_tol_mm", "조립 위치 공차"], ["housing_tol_mm", "하우징 공차"],
];
const mm = (v?: number | null) => (v === null || v === undefined ? "미등록" : `${v} mm`);

function StatusMark({ status, label }: { status: DesignStatus; label: string }) {
  const Icon = STATUS_ICON[status];
  return <span className={`inline-flex shrink-0 items-center gap-1 font-semibold ${STATUS_CLS[status]}`}><Icon className="h-4 w-4" aria-hidden />{label}</span>;
}

/** CAD 좌표(위가 +y) → 화면 좌표(아래가 +y) */
const P = (p: [number, number]) => `${p[0]} ${-p[1]}`;
function pathOf(prims: DesignPrim[]): string {
  if (!prims.length) return "";
  let d = `M ${P(prims[0].a)}`;
  for (const p of prims) {
    if (p.t === "l") d += ` L ${P(p.b)}`;
    else if (Math.abs(Math.abs(p.sweep) - 360) < 1e-6) {
      const mid: [number, number] = [2 * p.c[0] - p.a[0], 2 * p.c[1] - p.a[1]];
      d += ` A ${p.r} ${p.r} 0 0 ${p.sweep > 0 ? 0 : 1} ${P(mid)} A ${p.r} ${p.r} 0 0 ${p.sweep > 0 ? 0 : 1} ${P(p.b)}`;
    } else d += ` A ${p.r} ${p.r} 0 ${Math.abs(p.sweep) > 180 ? 1 : 0} ${p.sweep > 0 ? 0 : 1} ${P(p.b)}`;
  }
  return d;
}

function bounds(d?: DesignPairDetail | null): [number, number, number, number] | null {
  const pts: [number, number][] = [];
  const g = d?.result.geometry;
  const add = (ps: DesignPrim[]) => ps.forEach((p) => { pts.push(p.a, p.b); if (p.t === "a") pts.push([p.c[0] - p.r, p.c[1] - p.r], [p.c[0] + p.r, p.c[1] + p.r]); });
  g?.housing?.loops.forEach(add);
  g?.housing?.circles.forEach((c) => pts.push([c.c[0] - c.r, c.c[1] - c.r], [c.c[0] + c.r, c.c[1] + c.r]));
  if (g?.pcb) { add(g.pcb.outline); g.pcb.loops.forEach(add); }
  if (!pts.length) return null;
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

export default function DesignBox({ projectId, tick, toast, viewToken }: { projectId: string; tick: number; toast: Toast; viewToken?: string }) {
  const { can } = useAuth();
  const [data, setData] = useState<DesignBoxData | null>(null);
  const [pairId, setPairId] = useState("");
  const [detail, setDetail] = useState<DesignPairDetail | null>(null);
  const [picked, setPicked] = useState("");
  const [view, setView] = useState<View | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [kind, setKind] = useState<"pcb" | "mech">("pcb");
  const [board, setBoard] = useState("");
  const [revision, setRevision] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [placing, setPlacing] = useState(false);
  const [pin, setPin] = useState<[number, number] | null>(null);
  const [note, setNote] = useState("");
  const svg = useRef<SVGSVGElement>(null);
  const shared = useRef("");

  const load = useCallback(() => {
    api.designBox(projectId).then((d) => {
      setData(d);
      setPairId((cur) => (cur && d.pairs.some((p) => p.id === cur) ? cur : d.pairs[0]?.id || ""));
      setBoard((b) => b || d.files[0]?.board || "");
    }).catch((e) => setErr(e.message));
  }, [projectId]);
  useEffect(load, [load, tick]);

  const openPair = useCallback(async (id: string) => {
    if (!id) { setDetail(null); return; }
    try { setDetail(await api.designPair(projectId, id)); setErr(""); } catch (e: any) { setErr(e.message); }
  }, [projectId]);
  useEffect(() => { void openPair(pairId); }, [openPair, pairId, tick]);

  // 공유 링크로 들어온 경우: 서버가 권한을 확인한 뒤 같은 조합 · 같은 위치에서 시작한다
  useEffect(() => {
    if (!viewToken || shared.current === viewToken) return;
    shared.current = viewToken;
    api.designView(viewToken).then((v) => {
      if (v.project_id !== projectId) return;
      if (v.pair_id) setPairId(v.pair_id);
      if (v.state.center && v.state.zoom) setView({ cx: v.state.center[0], cy: v.state.center[1], zoom: v.state.zoom });
      if (v.state.item_id) setPicked(v.state.item_id);
    }).catch((e) => setErr(e instanceof ApiError && e.status === 403 ? "이 공유 보기를 열 권한이 없습니다." : e.message));
  }, [viewToken, projectId]);

  const box = useMemo(() => bounds(detail), [detail]);
  const fit = useMemo<View | null>(() => (box ? { cx: (box[0] + box[2]) / 2, cy: (box[1] + box[3]) / 2, zoom: 1 } : null), [box]);
  const v = view ?? fit;
  const span = box ? Math.max(box[2] - box[0], box[3] - box[1], 1) * 1.08 : 100;
  const w = v ? span / v.zoom : span;
  const viewBox = v ? `${v.cx - w / 2} ${-v.cy - w * 0.32} ${w} ${w * 0.64}` : "0 0 100 64";
  const stroke = w / 500;

  const items = detail?.result.items ?? [];
  const pickedItem = items.find((i) => i.id === picked);
  const focus = (it: DesignItem) => {
    setPicked(it.id);
    if (it.at) setView({ cx: it.at[0], cy: it.at[1], zoom: 8 });
  };
  const zoomBy = (f: number) => v && setView({ ...v, zoom: Math.min(200, Math.max(0.5, v.zoom * f)) });

  const upload = async (e: FormEvent) => {
    e.preventDefault();
    if (!file || busy) return;
    setBusy(true); setErr("");
    try {
      const r = await api.uploadDesignFile(projectId, file, kind, board, revision);
      toast(r.file.duplicate ? `같은 내용의 판본 ${r.file.revision}이 이미 있어 그 결과를 엽니다.` : `${r.file.kind_label} ${r.file.revision}을 올렸습니다.`, "ok");
      if (r.pair) { setPairId(r.pair.pair.id); setDetail(r.pair); setView(null); setPicked(""); }
      setFile(null); setRevision("");
      load();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const setUnits = async (f: DesignFile, units: string) => {
    try { await api.setDesignUnits(projectId, f.id, units); load(); void openPair(pairId); } catch (e: any) { setErr(e.message); }
  };

  const choose = async (c: DesignAlignCandidate | null) => {
    if (!detail) return;
    try { setDetail(await api.setDesignAlignment(projectId, detail.pair.id, c)); setView(null); } catch (e: any) { setErr(e.message); }
  };

  const onCanvas = (e: MouseEvent<SVGSVGElement>) => {
    if (!placing || !svg.current) return;
    const m = svg.current.getScreenCTM();
    if (!m) return;
    const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse());
    setPin([Math.round(pt.x * 1000) / 1000, Math.round(-pt.y * 1000) / 1000]);
    setPlacing(false);
  };
  const sendNote = async (e: FormEvent) => {
    e.preventDefault();
    if (!detail || !note.trim() || busy) return;
    setBusy(true);
    try {
      const at = pin ?? pickedItem?.at ?? undefined;
      const r = await api.addDesignComment(projectId, detail.pair.id, { body: note.trim(), x: at?.[0], y: at?.[1], item_id: picked,
        request_id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}` });
      setDetail({ ...detail, comments: r.comments }); setNote(""); setPin(null);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const share = async (): Promise<boolean> => {
    if (!detail || !v) return false;
    try {
      const r = await api.shareDesignView(projectId, detail.pair.id, { center: [v.cx, v.cy], zoom: v.zoom, item_id: picked || undefined });
      const url = `${location.origin}${location.pathname}${r.path}`;
      if (!(await copyText(url))) { await askValue({ title: "링크를 자동으로 복사하지 못했습니다", body: "아래 주소를 직접 복사해 보내 주세요.", field: { label: "공유 링크", value: url, readOnly: true }, ok: "닫기", no: "취소" }); return false; }
      toast("받는 사람도 이 과제를 볼 권한이 있어야 링크가 열립니다.", "info");
      return true;
    } catch (e: any) { setErr(e.message); return false; }
  };

  const review = async (verdict: "checked" | "needs_change") => {
    const ins = detail?.result.inputs;
    if (!detail || !ins) return;
    try {
      const r = await api.reviewDesignPair(projectId, detail.pair.id, ins.pcb.sha256, ins.mech.sha256, verdict);
      setDetail({ ...detail, reviews: r.reviews });
      toast(verdict === "checked" ? "검토 확인을 남겼습니다. 산출물 승인은 따로 진행해 주세요." : "수정 필요로 남겼습니다.", "ok");
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409) void openPair(detail.pair.id);
      setErr(e.message);
    }
  };

  if (!data) return <p role={err ? "alert" : "status"} className="text-sm text-fg-muted">{err || "설계함을 불러오는 중입니다."}</p>;
  const fileOf = (id: string) => data.files.find((f) => f.id === id);
  const boards = [...new Set(data.files.map((f) => f.board))];
  const g = detail?.result.geometry;
  const al = detail?.result.alignment;
  const curBoard = detail ? fileOf(detail.pair.pcb_id)?.board ?? "" : boards[0] ?? "";
  const rules = data.rules[curBoard];
  const ruleEditor = can("manage_rules") || can("approve_gates");

  return (
    <div className="space-y-4 text-sm">
      <form onSubmit={upload} className="flex flex-wrap items-end gap-3 rounded-xl border border-line p-4" aria-label="설계 파일 올리기">
        <SegTabs label="파일 종류" size="sm" value={kind} onChange={setKind} items={[{ id: "pcb", label: "PCB" }, { id: "mech", label: "하우징 · 기구" }]} />
        <label className="flex min-w-[12rem] flex-1 flex-col gap-1">
          <span className="text-fg-secondary">보드 이름</span>
          <input className="input" value={board} onChange={(e) => setBoard(e.target.value)} placeholder="예: 제어 보드 B" list="design-boards" />
          <datalist id="design-boards">{boards.map((b) => <option key={b} value={b} />)}</datalist>
        </label>
        <label className="flex w-28 flex-col gap-1">
          <span className="text-fg-secondary">판본</span>
          <input className="input" value={revision} onChange={(e) => setRevision(e.target.value)} placeholder="자동" />
        </label>
        <label className="flex min-w-[14rem] flex-1 flex-col gap-1">
          <span className="text-fg-secondary">DXF 외곽 · 홀 도면 또는 STEP</span>
          <input className="input" type="file" accept=".dxf,.step,.stp" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <button type="submit" className="btn-primary press" disabled={!file || busy}><IconUpload className="h-4 w-4" aria-hidden />설계함에 올리기</button>
        <p className="basis-full text-fg-muted">같은 보드의 상대 파일이 있으면 자동으로 겹쳐 검사합니다. 같은 내용을 다시 올리면 기존 판본을 엽니다.</p>
      </form>
      {err && <p role="alert" className="rounded-lg bg-danger-tint px-3 py-2 text-danger">{err}</p>}

      <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)_20rem]">
        <section aria-label="설계 파일" className="space-y-3">
          <h3 className="font-semibold text-fg-strong">설계 파일</h3>
          {!data.files.length && <p className="text-fg-muted">아직 올린 파일이 없습니다. PCB 외곽 DXF 와 하우징 DXF 를 올리면 바로 겹쳐 봅니다.</p>}
          {boards.map((b) => (
            <div key={b} className="space-y-2">
              <p className="font-semibold text-fg-secondary">{b}</p>
              <ul className="space-y-2">
                {data.files.filter((f) => f.board === b).map((f) => <FileRow key={f.id} f={f} projectId={projectId} onUnits={setUnits}
                  active={!!detail && (detail.pair.pcb_id === f.id || detail.pair.mech_id === f.id)} />)}
              </ul>
            </div>
          ))}
          {data.pairs.length > 0 && (
            <label className="flex flex-col gap-1">
              <span className="text-fg-secondary">검토 조합</span>
              <select className="input" value={pairId} onChange={(e) => { setPairId(e.target.value); setView(null); setPicked(""); }}>
                {data.pairs.map((p) => <option key={p.id} value={p.id}>
                  {fileOf(p.pcb_id)?.revision} × {fileOf(p.mech_id)?.revision} · {p.verdict_label || "검사 전"}</option>)}
              </select>
            </label>
          )}
        </section>

        <section aria-label="겹쳐 보기" className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-fg-secondary">
              {detail ? <>PCB {fileOf(detail.pair.pcb_id)?.revision} × 하우징 {fileOf(detail.pair.mech_id)?.revision}</> : "겹쳐 볼 조합이 없습니다"}
            </p>
            <div className="flex flex-wrap gap-1">
              <button type="button" className="btn-ghost" onClick={() => zoomBy(0.6)} aria-label="축소" disabled={!v}><ZoomOut className="h-4 w-4" aria-hidden /></button>
              <button type="button" className="btn-ghost" onClick={() => zoomBy(1.6)} aria-label="확대" disabled={!v}><ZoomIn className="h-4 w-4" aria-hidden /></button>
              <button type="button" className="btn-ghost" onClick={() => setView(null)} disabled={!v}><Maximize2 className="h-4 w-4" aria-hidden />전체</button>
              <button type="button" className="btn-ghost" onClick={() => setPlacing((p) => !p)} disabled={!detail} aria-pressed={placing}>
                <IconComment className="h-4 w-4" aria-hidden />{placing ? "도면을 눌러 위치 지정" : "위치에 의견"}</button>
              <ActionButton icon={<IconShare className="h-4 w-4" />} done="링크 복사됨" disabled={!detail} onAction={share}>보기 공유</ActionButton>
            </div>
          </div>
          <div className={`relative overflow-hidden rounded-lg border border-line bg-surface ${placing ? "cursor-crosshair" : ""}`}>
            {g && (g.housing || g.pcb) ? (
              <svg ref={svg} viewBox={viewBox} className="block h-[44dvh] min-h-[16rem] w-full" role="img" onClick={onCanvas}
                aria-label="PCB 와 하우징을 겹친 평면도. 오른쪽 목록에서 항목을 고르면 그 위치로 이동합니다.">
                <g fill="none" strokeWidth={stroke} vectorEffect="non-scaling-stroke">
                  <g className="text-fg-subtle" stroke="currentColor">
                    {g.housing?.loops.map((l, i) => <path key={i} d={pathOf(l)} vectorEffect="non-scaling-stroke" />)}
                    {g.housing?.circles.map((c, i) => <circle key={i} cx={c.c[0]} cy={-c.c[1]} r={c.r} vectorEffect="non-scaling-stroke" />)}
                  </g>
                  {g.pcb && <g className="text-accent" stroke="currentColor">
                    <path d={pathOf(g.pcb.outline)} strokeWidth={stroke * 2} vectorEffect="non-scaling-stroke" />
                    {g.pcb.loops.map((l, i) => <path key={i} d={pathOf(l)} vectorEffect="non-scaling-stroke" />)}
                    {g.pcb.holes.map((c, i) => <circle key={i} cx={c.c[0]} cy={-c.c[1]} r={c.r} strokeDasharray={`${stroke * 4} ${stroke * 3}`} />)}
                  </g>}
                </g>
                {items.filter((it) => it.at && it.status !== "pass").map((it) => (
                  <g key={it.id} className={STATUS_CLS[it.status]} onClick={(e) => { e.stopPropagation(); focus(it); }}>
                    <circle cx={it.at![0]} cy={-it.at![1]} r={w / 60} fill="none" stroke="currentColor" strokeWidth={it.id === picked ? stroke * 3 : stroke * 1.5} />
                    <text x={it.at![0] + w / 50} y={-it.at![1] - w / 60} fontSize={w / 40} fill="currentColor" fontWeight={600}>{it.no}</text>
                  </g>
                ))}
                {detail?.comments.filter((c) => c.x !== null && c.y !== null).map((c, n) => (
                  <g key={c.id} className="text-fg-strong"><rect x={c.x! - w / 120} y={-c.y! - w / 120} width={w / 60} height={w / 60} fill="currentColor" />
                    <text x={c.x! + w / 80} y={-c.y! + w / 50} fontSize={w / 45} fill="currentColor">의견 {n + 1}</text></g>
                ))}
                {pin && <g className="text-accent"><rect x={pin[0] - w / 120} y={-pin[1] - w / 120} width={w / 60} height={w / 60} fill="currentColor" /></g>}
              </svg>
            ) : <p className="flex h-[30dvh] items-center justify-center p-4 text-center text-fg-muted">
              {detail ? "평면 도면이 없어 겹쳐 보기를 그리지 않았습니다. 오른쪽에서 이유를 확인해 주세요." : "같은 보드 이름으로 PCB 와 하우징 파일을 하나씩 올려 주세요."}</p>}
          </div>
          <p className="text-fg-muted">파란 선은 PCB(점선은 홀), 회색 선은 하우징입니다. 번호는 오른쪽 목록과 같습니다. 그림은 위치 확인용이며 판정은 원본 곡선으로 계산합니다.</p>
          {detail && <Moves title="PCB 이전 판본 대비" diff={detail.pcb_diff} />}
        </section>

        <aside aria-label="지금 볼 항목" className="space-y-3">
          {!detail ? <p className="text-fg-muted">검토 조합을 고르면 결과가 여기에 보입니다.</p> : <>
            <div className="rounded-xl border border-line p-3">
              <StatusMark status={detail.result.verdict} label={detail.result.verdict_label} />
              <p className="mt-1 text-fg-strong">{detail.result.summary}</p>
              {detail.result.reused && <p className="text-fg-muted">입력과 기준이 같아 이전 계산을 다시 보여 줍니다.</p>}
            </div>
            {al?.status === "ambiguous" && <div className="rounded-xl border border-warn-icon p-3">
              <p className="font-semibold text-warn">방향 확인 필요</p>
              <p className="text-fg-secondary">{al.reason}</p>
              <div className="mt-2 flex flex-wrap gap-2">{al.candidates.map((c) => <button key={c.index} type="button" className="btn-ghost" onClick={() => choose(c)}>
                {Math.round(c.rotation_deg)}° 회전{c.mirror ? " · 뒤집음" : ""}</button>)}</div>
            </div>}
            {al?.how === "chosen" && <button type="button" className="btn-ghost" onClick={() => choose(null)}>
              <IconAlign className="h-4 w-4" aria-hidden />고른 방향 지우고 자동 정렬</button>}
            <ol className="space-y-2">
              {items.map((it) => (
                <li key={it.id} className={`rounded-lg border p-2 ${it.id === picked ? "border-accent-line" : "border-line"}`}>
                  <div className="flex items-start justify-between gap-2">
                    <p className="font-semibold text-fg-strong">{it.no}. {it.title}</p>
                    <StatusMark status={it.status} label={it.status_label} />
                  </div>
                  <p className="text-fg-secondary">{it.detail}</p>
                  {it.value_mm !== undefined && <p className="text-fg-muted">
                    측정 {it.value_mm} mm{it.dx_mm !== undefined && ` (X ${it.dx_mm}, Y ${it.dy_mm})`}{it.worst_mm !== undefined && ` · 최악 ${it.worst_mm} mm`}
                    {it.limit_mm !== undefined && ` · 기준 ${mm(it.limit_mm)}`}</p>}
                  {it.at && <button type="button" className="btn-ghost mt-1" onClick={() => focus(it)}>위치 보기</button>}
                </li>
              ))}
            </ol>
            <form onSubmit={sendNote} className="space-y-2 rounded-xl border border-line p-3" aria-label="의견 남기기">
              <p className="font-semibold text-fg-strong">의견 {detail.comments.length}건</p>
              <ul className="space-y-1">{detail.comments.map((c, n) => <li key={c.id} className="text-fg-secondary">
                <PersonTag email={c.author} name={c.author_name} className="font-semibold text-fg-strong" /> <b className="text-fg-strong">의견 {n + 1}</b> {c.body} <span className="text-fg-muted">{fmtAgo(c.created_at)}</span></li>)}</ul>
              <textarea className="input min-h-[4rem] w-full" value={note} onChange={(e) => setNote(e.target.value)}
                placeholder={pin ? "고른 위치에 남길 의견" : picked ? "선택한 항목에 남길 의견" : "이 조합에 남길 의견"} aria-label="의견" />
              <button type="submit" className="btn-ghost" disabled={!note.trim() || busy}>의견 남기기</button>
            </form>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-ghost" onClick={() => review("checked")}>검토 확인</button>
              <button type="button" className="btn-ghost" onClick={() => review("needs_change")}>수정 필요</button>
            </div>
            {detail.reviews.length > 0 && <div className="space-y-1 text-fg-muted">
              {detail.reviews.map((r) => <p key={r.reviewer} className="flex items-center gap-1.5"><PersonTag email={r.reviewer} className="text-fg-secondary" />
                <span className="shrink-0">{r.verdict === "checked" ? "확인" : "수정 필요"} · {fmtAgo(r.reviewed_at)}</span></p>)}
              <p>확인은 이 두 판본에만 해당합니다.</p></div>}
            <RulesBox board={curBoard} rules={rules?.rules ?? detail.result.rules} setBy={rules?.set_by ?? ""} editable={ruleEditor}
              onSave={async (r) => { try { await api.setDesignRules(projectId, curBoard, r); load(); void openPair(detail.pair.id); toast("검사 기준을 저장했습니다.", "ok"); } catch (e: any) { setErr(e.message); } }} />
          </>}
        </aside>
      </div>
    </div>
  );
}

function FileRow({ f, projectId, active, onUnits }: { f: DesignFile; projectId: string; active: boolean; onUnits: (f: DesignFile, u: string) => void }) {
  const s = f.summary;
  return (
    <li className={`rounded-lg border p-2 ${active ? "border-accent-line" : "border-line"}`}>
      <p className="font-semibold text-fg-strong">{f.kind_label} {f.revision}</p>
      <p className="break-all text-fg-secondary">{f.original_name}</p>
      <p className="flex items-center gap-1.5 text-fg-muted"><PersonTag email={f.uploaded_by} className="text-fg-secondary" /><span className="shrink-0">{fmtAgo(f.uploaded_at)}</span></p>
      <p className="text-fg-muted">{f.format_label}{f.units ? ` · ${f.units}${f.units_source === "person" ? "(사람이 지정)" : ""}` : ""}
        {s.size_mm ? ` · ${s.size_mm[0]} × ${s.size_mm[1]} mm` : ""}{s.open_chains ? ` · 열린 윤곽 ${s.open_chains}` : ""}</p>
      {f.format === "dxf" && !f.units && s.size_if && <div className="mt-1 space-y-1">
        <p className="text-warn">단위가 파일에 없습니다. 크기를 보고 골라 주세요.</p>
        <div className="flex flex-wrap gap-1">
          <button type="button" className="btn-ghost" onClick={() => onUnits(f, "mm")}>mm: {s.size_if.mm[0]} × {s.size_if.mm[1]}</button>
          <button type="button" className="btn-ghost" onClick={() => onUnits(f, "inch")}>inch: {s.size_if.inch[0]} × {s.size_if.inch[1]} mm</button>
        </div>
      </div>}
      {f.format === "step" && <p className="text-fg-muted">솔리드 {s.solids ?? 0}개 · {s.check}</p>}
      <a className="text-accent underline" href={api.designRawUrl(projectId, f.id)}>원본 받기</a>
    </li>
  );
}

function Moves({ title, diff }: { title: string; diff: DesignPairDetail["pcb_diff"] }) {
  if (!diff) return null;
  if (!diff.comparable) return <p className="text-fg-muted">{title}: {diff.base ?? "이전 판본"}와 비교할 수 없습니다(평면 도면 · 단위 필요).</p>;
  return (
    <div className="rounded-lg border border-line p-2">
      <p className="font-semibold text-fg-strong">{title} ({diff.base})</p>
      {!diff.moves.length ? <p className="text-fg-muted">홀 위치 변화 없음</p> : <ul>{diff.moves.map((m, i) => <li key={i} className="text-fg-secondary">
        {m.change === "moved" ? `홀 ${m.hole}: X ${m.dx_mm} · Y ${m.dy_mm} mm 이동` : m.change === "added" ? `홀 ${m.hole} 추가` : "이전 홀 1개 삭제"}
        {` (${m.at[0]}, ${m.at[1]})`}</li>)}</ul>}
    </div>
  );
}

function RulesBox({ board, rules, setBy, editable, onSave }: {
  board: string; rules: DesignRules; setBy: string; editable: boolean; onSave: (r: Partial<DesignRules>) => void;
}) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  useEffect(() => { setDraft({}); }, [board, rules]);
  const val = (k: keyof DesignRules) => draft[k] ?? (rules[k] === null || rules[k] === undefined ? "" : String(rules[k]));
  return (
    <details className="rounded-xl border border-line p-3">
      <summary className="cursor-pointer font-semibold text-fg-strong">검사 기준 · {board}</summary>
      <p className="mt-1 text-fg-muted">{setBy ? `${setBy} 등록${rules.source ? ` · 출처 ${rules.source}` : ""}` : "기준 미등록: 값만 보이고 적합 판정은 보류합니다."}</p>
      <dl className="mt-2 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1">
        {RULE_FIELDS.map(([k, label]) => <div key={k} className="contents">
          <dt className="text-fg-secondary">{label}</dt>
          <dd>{editable ? <input className="input w-24" inputMode="decimal" aria-label={`${label}(mm)`} value={val(k)}
            onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} /> : mm(rules[k] as number | null)}</dd>
        </div>)}
      </dl>
      {editable && <div className="mt-2 space-y-2">
        <input className="input w-full" aria-label="기준 출처" placeholder="출처(예: 사내 공차 규정 3.2)" value={draft.source ?? rules.source ?? ""}
          onChange={(e) => setDraft({ ...draft, source: e.target.value })} />
        <button type="button" className="btn-ghost" onClick={() => onSave(Object.fromEntries(
          [...RULE_FIELDS.map(([k]) => [k, val(k) === "" ? null : Number(val(k))]), ["source", draft.source ?? rules.source ?? ""]]) as Partial<DesignRules>)}>기준 저장</button>
      </div>}
    </details>
  );
}
