// Platform 4.22.0 · 설계함(계획안 5 · 6장, ADR 045): PCB · 하우징 파일을 올리고 같은 화면에서 겹쳐 본다
//  4.30.0 (ADR 050): 판본 띠 두 줄 → 도면 무대 | 판정 → 올린 파일. 어느 PCB 와 어느 하우징이든 골라 겹칠 수 있다.
//  · 판정은 서버가 원본 곡선으로 계산한다. 화면의 그림은 위치 확인용이며 합격을 정하지 않는다.
//  · 겹치기 전에 정할 것(단위 · 방향)과 빠진 도면은 무대가 놓일 자리에서 묻는다. 답하면 그 자리에 도면이 겹쳐진다.
//  · 공유 링크는 보기 상태만 담고, 받는 사람이 열 때 서버가 과제 권한을 다시 확인한다.
//  4.74.0 (FIT-01, ADR 075): 레이어 역할 지정 · 정렬 오차 · 지적 고정과 재현 확인. 공유 링크는 고정 열쇠(item_key)로 같은 자리를 연다.
import { useCallback, useEffect, useRef, useState, type FormEvent, type Ref } from "react";
import { ChevronDown, X } from "lucide-react";
import { api, ApiError, fmtNear, type DesignBoxData, type DesignComment, type DesignFile, type DesignMove, type DesignPairDetail, type DesignRules } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useAccount } from "../hooks/useAccount";
import { useMedia } from "../hooks/useIsMobile";
import { askValue } from "../lib/ask";
import { BEAUTY_MED_SPOTS } from "../lib/beautyMedAssets";
import { fitState, fitSummary, isCheck, isGap, mmText, place, pointName, signed, spotKey, spotState, turnText, type Align, type State } from "../lib/bench";
import { copyText } from "../lib/clipboard";
import { sizeText } from "../lib/library";
import { prefersReducedMotion } from "../lib/motion";
import { tie } from "../lib/text";
import ActionButton from "./ActionButton";
import { StageAsk, TurnAsk, UnitsAsk } from "./design/DesignAsk";
import DesignUpload from "./design/DesignUpload";
import FixAsk from "./design/FixAsk";
import FitList from "./design/FitList";
import LayerRoles from "./design/LayerRoles";
import PinList from "./design/PinList";
import PlaneStage, { type PlaneHandle, type Pt, type Spot, type View } from "./design/PlaneStage";
import { IconAlign, IconDownload, IconShare, IconUpload } from "./icons/AxIcons";
import LoadState from "./LoadState";
import { Fold, SkeletonRows } from "./motion";
import { PersonAvatar, PersonTag } from "./People";
import { SegChoice } from "./SegTabs";
import { Empty, Word } from "./ui";
import VersionStrip from "./VersionStrip";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Kind = "pcb" | "mech";
const RULE_FIELDS: [keyof DesignRules, string][] = [
  ["min_edge_clearance_mm", "외곽 최소 간격"], ["hole_offset_max_mm", "홀 허용 편차"], ["assembly_tol_mm", "조립 위치 공차"], ["housing_tol_mm", "하우징 공차"],
  ["opening_min_margin_mm", "개구 최소 여유"],
];
const reqId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
const noUnits = (f?: DesignFile) => !!f && f.format === "dxf" && !f.units;
const sizeOf = (f: DesignFile) => (f.summary.size_mm ? `${f.summary.size_mm[0]} × ${f.summary.size_mm[1]} mm` : f.format === "step" ? "3D 모델" : "단위 없음");

export default function DesignBox({ projectId, tick, toast, viewToken }: { projectId: string; tick: number; toast: Toast; viewToken?: string }) {
  const { can } = useAuth();
  const me = useAccount()?.email;
  const wide = useMedia("(min-width: 1280px)");
  const [data, setData] = useState<DesignBoxData | null>(null);
  const [sel, setSel] = useState({ board: "", pcb: "", mech: "" });
  const [detail, setDetail] = useState<DesignPairDetail | null>(null);
  const [picked, setPicked] = useState("");
  const [move, setMove] = useState<{ key: string; name: string; from: Pt; to: Pt } | null>(null);
  const [openNote, setOpenNote] = useState("");
  const [shared, setShared] = useState<{ pair: string; view: View | null; item: string } | null>(null);
  const [form, setForm] = useState<Kind | "">("");
  const [rulesOpen, setRulesOpen] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [pin, setPin] = useState<Pt | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [fixing, setFixing] = useState(false); // 4.73.0: 담당자에게 보완 요청 (이 두 판본 · 이 자리)
  const stage = useRef<PlaneHandle>(null);
  const stageBox = useRef<HTMLDivElement>(null);
  const say = useRef<HTMLTextAreaElement>(null);
  const token = useRef("");

  const load = useCallback(async () => {
    try { setData(await api.designBox(projectId)); setErr(""); } catch (e) { setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);

  // 고른 적이 없으면 공유받은 조합, 그다음은 가장 최근에 만든 조합에서 시작한다
  const files = data?.files ?? [], pairs = data?.pairs ?? [];
  const boards = [...new Set(files.map((f) => f.board))];
  const boardOf = (id?: string) => files.find((f) => f.id === id)?.board ?? "";
  const lead = pairs.find((p) => p.id === shared?.pair) ?? pairs[0];
  const board = sel.board || boardOf(lead?.pcb_id) || boards[0] || "";
  const here = files.filter((f) => f.board === board), pcbs = here.filter((f) => f.kind === "pcb"), mechs = here.filter((f) => f.kind === "mech");
  const recent = lead && boardOf(lead.pcb_id) === board ? lead : pairs.find((p) => boardOf(p.pcb_id) === board);
  const pcb = pcbs.find((f) => f.id === sel.pcb) ?? pcbs.find((f) => f.id === recent?.pcb_id) ?? pcbs[0];
  const mech = mechs.find((f) => f.id === sel.mech) ?? mechs.find((f) => f.id === recent?.mech_id) ?? mechs[0];
  const pair = pcb && mech ? pairs.find((p) => p.pcb_id === pcb.id && p.mech_id === mech.id) : undefined;

  const pairId = pair?.id ?? "";
  useEffect(() => {
    if (!pairId) { setDetail(null); return; }
    let on = true;
    api.designPair(projectId, pairId).then((d) => { if (on) setDetail(d); }).catch((e) => { if (on) setErr(e.message); });
    return () => { on = false; };
  }, [projectId, pairId, tick]);

  // 공유 링크로 들어온 경우: 서버가 권한을 확인한 뒤 같은 조합 · 같은 위치에서 시작한다
  useEffect(() => {
    if (!viewToken || token.current === viewToken) return;
    token.current = viewToken;
    api.designView(viewToken).then((v) => {
      if (v.project_id !== projectId) return;
      setShared({ pair: v.pair_id, item: v.state.item_key ?? v.state.item_id ?? "", view: v.state.center && v.state.zoom ? { cx: v.state.center[0], cy: v.state.center[1], zoom: v.state.zoom } : null });
    }).catch((e) => setErr(e instanceof ApiError && e.status === 403 ? "이 공유 보기를 열 권한이 없습니다." : e.message));
  }, [viewToken, projectId]);
  const items = detail?.result.items ?? [];
  useEffect(() => {
    const it = shared?.item && detail?.pair.id === shared.pair ? detail.result.items.find((i) => i.key === shared.item) ?? detail.result.items.find((i) => i.id === shared.item) : undefined;
    if (it) setPicked(spotKey(it));
  }, [shared, detail]);

  const clear = () => { setMove(null); setOpenNote(""); setPin(null); setPlacing(false); };
  /** 판본을 바꾼다. 처음 만나는 두 판본이면 조합을 만들어 검사까지 받는다. 고른 자리는 같은 이름으로 이어서 본다 */
  const choose = async (kind: Kind, id: string) => {
    const next = { board, pcb: pcb?.id ?? "", mech: mech?.id ?? "", [kind]: id };
    setSel(next); clear();
    if (!next.pcb || !next.mech || pairs.some((p) => p.pcb_id === next.pcb && p.mech_id === next.mech)) return;
    setBusy(true);
    try { setDetail(await api.makeDesignPair(projectId, next.pcb, next.mech)); await load(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const goBoard = (b: string) => { setSel({ board: b, pcb: "", mech: "" }); setPicked(""); setForm(""); clear(); };

  const show = () => { if (!wide) stageBox.current?.scrollIntoView({ block: "nearest", behavior: prefersReducedMotion() ? "auto" : "smooth" }); };
  const focus = (a: Pt, b: Pt = a) => { stage.current?.focus([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]); show(); };
  const pick = (key: string) => {
    setMove(null); setOpenNote("");
    if (key === picked) { setPicked(""); return; }
    setPicked(key);
    const it = items.find((i) => spotKey(i) === key);
    if (it?.at) focus(it.at, it.to ?? it.at);
  };
  const openComment = (id: string) => {
    const c = detail?.comments.find((x) => x.id === id);
    setOpenNote(id); setMove(null);
    if (c && c.x !== null && c.y !== null) focus([c.x, c.y]);
  };

  const uploaded = ({ file, pair: made }: { file: DesignFile; pair: DesignPairDetail | null }) => {
    toast(file.duplicate ? `같은 내용의 판본 ${file.revision}이 이미 있어 그 결과를 엽니다.` : `${file.kind_label} ${file.revision}을 올렸습니다.`, "ok");
    setErr(""); setForm(""); setPicked(""); clear();
    setSel(made ? { board: file.board, pcb: made.pair.pcb_id, mech: made.pair.mech_id } : { board: file.board, pcb: file.kind === "pcb" ? file.id : "", mech: file.kind === "mech" ? file.id : "" });
    if (made) setDetail(made);
    void load();
  };
  const setUnits = async (f: DesignFile, units: string) => {
    try { await api.setDesignUnits(projectId, f.id, units); await load(); if (pairId) setDetail(await api.designPair(projectId, pairId)); } catch (e) { setErr((e as Error).message); }
  };
  const align = async (c: Parameters<typeof api.setDesignAlignment>[2]) => {
    try { setDetail(await api.setDesignAlignment(projectId, pairId, c)); await load(); } catch (e) { setErr((e as Error).message); }
  };
  const share = async (): Promise<boolean> => {
    if (!detail) return false;
    try {
      const v = stage.current?.view(), it = items.find((i) => spotKey(i) === picked);
      const r = await api.shareDesignView(projectId, detail.pair.id, { ...(v && { center: [v.cx, v.cy], zoom: v.zoom }), item_id: it?.id, item_key: it?.key });
      const url = `${location.origin}${location.pathname}${r.path}`;
      if (!(await copyText(url))) { await askValue({ title: "링크를 자동으로 복사하지 못했습니다", body: "아래 주소를 직접 복사해 보내 주세요.", field: { label: "공유 링크", value: url, readOnly: true }, ok: "닫기", no: "취소" }); return false; }
      toast("받는 사람도 이 과제를 볼 권한이 있어야 링크가 열립니다.", "info");
      return true;
    } catch (e) { setErr((e as Error).message); return false; }
  };
  const refresh = useCallback(async () => { await load(); if (pairId) setDetail(await api.designPair(projectId, pairId)); }, [load, projectId, pairId]);
  const pinItem = async (key: string) => {
    if (!detail) return false;
    try { const r = await api.pinDesignItem(projectId, detail.pair.id, { item_key: key, request_id: reqId() }); setDetail({ ...detail, pins: r.pins }); return true; }
    catch (e) { setErr((e as Error).message); return false; }
  };
  const checkPin = async (id: string) => {
    if (!detail) return false;
    try {
      const r = await api.checkDesignPin(projectId, detail.pair.id, id);
      setDetail({ ...detail, pins: r.pins });
      const p = r.pins.find((x) => x.id === id);
      toast(p?.checks.find((c) => c.checker === me)?.same ? "같은 조건으로 다시 계산해 같은 자리 · 같은 값을 얻었습니다." : "다시 계산한 값이 고정할 때와 다릅니다. 줄 아래 설명을 확인해 주세요.", "info");
      return true;
    } catch (e) { setErr((e as Error).message); return false; }
  };
  const review = async (verdict: "checked" | "needs_change") => {
    const ins = detail?.result.inputs;
    if (!detail || !ins) return;
    try {
      const r = await api.reviewDesignPair(projectId, detail.pair.id, ins.pcb.sha256, ins.mech.sha256, verdict);
      setDetail({ ...detail, reviews: r.reviews });
      toast(verdict === "checked" ? "검토 확인을 남겼습니다. 산출물 승인은 따로 진행해 주세요." : "수정 필요로 남겼습니다.", "ok");
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setDetail(await api.designPair(projectId, detail.pair.id));
      setErr((e as Error).message);
    }
  };

  if (!data) return <LoadState whole what="설계함을" lost={err} retry={load} rows={5} cols={[4, 16, 6]} />;

  const res = detail?.result, turn = res?.alignment, ready = !busy && detail?.pair.id === pairId;
  const step = [pcb, mech].find((f) => f?.format === "step"), blank = [pcb, mech].find(noUnits), missing: Kind | "" = !pcb ? "pcb" : !mech ? "mech" : "";
  const plan = !!res && !!(res.geometry.pcb || res.geometry.housing) && turn?.status !== "ambiguous";
  const spots: Spot[] = items.filter((i) => i.at).map((i) => ({
    id: spotKey(i), at: i.at!, to: i.to ?? i.at!, name: i.kind === "outline" ? "간격" : isCheck(i) ? pointName(i.title) : "확인할 곳",
    value: i.value_mm === undefined ? "" : mmText(i.value_mm), state: spotState(i), gap: isGap(i),
  }));
  const mark = (f: DesignFile, kind: Kind): State | undefined => {
    if ((kind === "pcb" ? pcbs : mechs).length < 2) return undefined;
    if (noUnits(f)) return { tone: "warn", shape: "warn", text: "단위 확인 필요" };
    return fitState(pairs.find((p) => (kind === "pcb" ? p.pcb_id === f.id && p.mech_id === mech?.id : p.mech_id === f.id && p.pcb_id === pcb?.id))?.verdict);
  };
  const strip = (kind: Kind, name: string, list: DesignFile[], cur?: DesignFile) => (cur ? (
    <VersionStrip label={name} value={cur.id} busy={busy} onChange={(id) => void choose(kind, id)} items={list.map((f) => ({ id: f.id, name: f.revision, state: mark(f, kind) }))}
      note={<><span className="num">{sizeOf(cur)}</span><PersonTag email={cur.uploaded_by} /><span className="num">{fmtNear(cur.uploaded_at)}</span></>} />
  ) : (
    <div className="versions"><span className="versions-name">{name}</span><span className="versions-none">아직 없음</span></div>
  ));
  const open = form || (files.length ? "" : "pcb");
  const upload = (kind: Kind, text: string) => <button type="button" className="btn-ghost" onClick={() => setForm(kind)}><IconUpload className="h-4 w-4" />{text}</button>;
  const rules = data.rules[board], editor = can("manage_rules") || can("approve_gates");
  const mine = detail?.reviews.find((r) => r.reviewer === me);
  const sure = !open && !mine && ready && plan; // 채운 단추는 한 화면에 하나: 올리는 중이거나 이미 검토했으면 비운다

  return (
    <div className="rig">
      <section className="card" aria-label="PCB와 하우징 겹쳐 보기">
        <div className="sec-h rig-top">
          <h2>PCB와 하우징 겹쳐 보기</h2>
          {boards.length === 1 && <span className="sec-n">{board}</span>}
          {boards.length > 1 && boards.length < 4 && <SegChoice className="ml-2" size="sm" label="보드" value={board} onChange={goBoard} items={boards.map((b) => ({ id: b, label: b }))} />}
          {boards.length > 3 && <select className="input w-auto" aria-label="보드" value={board} onChange={(e) => goBoard(e.target.value)}>{boards.map((b) => <option key={b}>{b}</option>)}</select>}
          <div className="sec-acts">
            {plan && <ActionButton className="btn-quiet" icon={<IconShare className="h-4 w-4" />} done="링크 복사됨" onAction={share}>보기 공유</ActionButton>}
            {files.length > 0 && <button type="button" className="btn-ghost" aria-expanded={!!open} onClick={() => setForm(open ? "" : missing || "pcb")}><IconUpload className="h-4 w-4" />{open ? "올리기 닫기" : "파일 올리기"}</button>}
          </div>
        </div>
        {err && <p role="alert" className="rig-err">{err}</p>}
        <Fold open={!!open} lazy><DesignUpload key={`${board}:${open}`} projectId={projectId} boards={boards} kind={open || "pcb"} board={board} onDone={uploaded} onError={setErr} /></Fold>
        {!files.length ? <>
          <div className="studio-spot-card" aria-hidden="true">
            <div className="studio-spot-media"><img src={BEAUTY_MED_SPOTS.cadHousingFit.url} alt="" loading="lazy" decoding="async" draggable={false} /></div>
            <div className="min-w-0 space-y-1">
              <p className="text-t4 font-semibold text-fg-strong">{BEAUTY_MED_SPOTS.cadHousingFit.title}</p>
              <p className="break-keep text-t4-sub text-fg-muted">{BEAUTY_MED_SPOTS.cadHousingFit.caption}</p>
            </div>
          </div>
          <Empty art="artifacts" title="올린 설계 파일이 아직 없습니다">PCB 외곽 DXF와 하우징 DXF를 같은 보드 이름으로 올리면 바로 겹쳐서 홀과 간격을 잽니다.</Empty>
        </> : <>
          <div className="versions-row">{strip("pcb", "PCB", pcbs, pcb)}{strip("mech", "하우징", mechs, mech)}</div>
          <div className="rig-body" data-one={!plan || undefined}>
            <div className="rig-main" ref={stageBox} aria-busy={!ready || undefined}>
              {missing ? <StageAsk title={`${missing === "pcb" ? "PCB" : "하우징"} 도면이 아직 없습니다`} action={upload(missing, missing === "pcb" ? "PCB 올리기" : "하우징 올리기")}><p>「{board}」 이름으로 {missing === "pcb" ? "PCB 외곽" : "하우징"} DXF를 올리면 바로 겹쳐 봅니다.</p></StageAsk>
                : step ? <StageAsk title={`${step.kind_label} ${step.revision}은 3D 모델이라 평면으로 겹칠 수 없습니다`} action={upload(step.kind, "외곽 DXF 올리기")}><p>같은 부품의 외곽 DXF를 올리면 홀과 간격을 잽니다. 3D 모델은 보관하고 나눠 볼 수 있습니다.</p></StageAsk>
                : blank ? <UnitsAsk key={blank.id} file={blank} other={blank === pcb ? mech : pcb} onPick={(u) => setUnits(blank, u)} />
                : !res ? <SkeletonRows rows={6} cols={[4, 16, 6]} />
                : turn?.status === "ambiguous" ? <TurnAsk result={res} onPick={align} />
                : !plan ? <StageAsk title="겹쳐 볼 도면이 없습니다"><p>{items[0]?.detail}</p></StageAsk>
                : <>
                  <PlaneStage key={`${detail!.pair.mech_id}:${shared?.pair ?? ""}`} ref={stage} geometry={res.geometry} label={`PCB ${pcb!.revision}과 하우징 ${mech!.revision}을 겹친 평면도`}
                    start={shared?.pair === detail!.pair.id ? shared.view : null} spots={spots} picked={picked} onPick={pick} comments={detail!.comments} openComment={openNote} onComment={openComment}
                    ghost={move} pin={pin} placing={placing} onPlacing={setPlacing} onPlace={(p) => { setPin(p); setPlacing(false); say.current?.focus(); }} />
                  <div className="plane-legend"><span><i data-k="pcb" />PCB {pcb!.revision}</span><span><i data-k="wall" />하우징 {mech!.revision}</span>
                    <p>{turn?.how === "chosen" ? `사람이 고른 방향(${turnText(turn as Align)})으로 맞췄습니다.` : turn?.status === "ok" ? turn.note || `홀 ${turn.reference_holes}개를 기준으로 맞췄습니다.` : ""}
                      {typeof turn?.max_error_mm === "number" && ` 기준 홀 정렬 오차는 최대 ${mmText(turn.max_error_mm)}입니다.`} 판정은 원본 곡선으로 계산하며, 높이와 3D 간섭은 검사하지 않습니다.</p>
                    {turn?.how === "chosen" && <button type="button" className="btn-quiet" onClick={() => void align(null)}><IconAlign className="h-4 w-4" />방향 다시 고르기</button>}</div>
                </>}
            </div>
            {res && plan && <aside className="rig-side" aria-label="판정">
              <div className="fit-head"><Word {...fitState(res.verdict)}>{fitState(res.verdict).text}</Word><p>{fitSummary(res.verdict, items)}</p>
                {!rules?.set_by && editor && !rulesOpen && <button type="button" className="btn-ghost" onClick={() => setRulesOpen(true)}>검사 기준 등록</button>}</div>
              <FitList items={items} picked={picked} onPick={pick} />
              <PinList pins={detail!.pins ?? []} me={me} item={items.find((i) => spotKey(i) === picked && isCheck(i))} onPin={pinItem} onCheck={checkPin}
                onShow={(key) => { const it = items.find((i) => i.key === key); if (it) { setPicked(spotKey(it)); if (it.at) focus(it.at, it.to ?? it.at); } }} />
              <Moves name={pcb!.revision} diff={detail!.pcb_diff} turn={turn as Align} on={move?.key} onPick={(m) => { setMove(m); if (m) { setPicked(""); focus(m.from, m.to); } }} />
              <Moves name={mech!.revision} diff={detail!.mech_diff} on={move?.key} onPick={(m) => { setMove(m); if (m) { setPicked(""); focus(m.from, m.to); } }} />
              {pcb!.format === "dxf" && <LayerRoles key={pcb!.id} projectId={projectId} file={pcb!} onSaved={refresh} onError={setErr} />}
              {mech!.format === "dxf" && <LayerRoles key={mech!.id} projectId={projectId} file={mech!} onSaved={refresh} onError={setErr} />}
              <Rules key={board} rules={rules?.rules ?? res.rules} by={rules?.set_by ?? ""} editable={editor} open={rulesOpen} onOpen={setRulesOpen}
                onSave={async (r) => { try { await api.setDesignRules(projectId, board, r); await load(); setDetail(await api.designPair(projectId, pairId)); return true; } catch (e) { setErr((e as Error).message); return false; } }} />
              <section className="side-part">
                <div className="side-h"><h3>검토</h3><span>이 두 판본에만 해당합니다</span></div>
                {detail!.reviews.length > 0 && <ul className="design-seen">{detail!.reviews.map((r) => <li key={r.reviewer}><PersonTag email={r.reviewer} />{r.verdict === "checked" ? <Word tone="neutral">확인함</Word> : <Word tone="warn" shape="warn">수정 필요</Word>}<span className="num">{fmtNear(r.reviewed_at)}</span></li>)}</ul>}
                <div className="design-acts">
                  <button type="button" className={sure && res.verdict !== "fail" ? "btn-primary" : "btn-ghost"} disabled={!ready} onClick={() => void review("checked")}>검토 확인</button>
                  <button type="button" className={sure && res.verdict === "fail" ? "btn-primary" : "btn-ghost"} disabled={!ready} onClick={() => void review("needs_change")}>수정 필요</button>
                  {(can("edit_project_plans") || can("approve_gates")) && !fixing && <button type="button" className="btn-quiet" disabled={!ready} onClick={() => setFixing(true)}>담당자에게 보완 요청</button>}
                </div>
                <Fold open={fixing && ready} lazy>
                  <FixAsk key={detail!.pair.id} projectId={projectId} pairId={detail!.pair.id} toast={toast} onClose={() => setFixing(false)}
                    where={[`PCB ${pcb!.revision}`, `하우징 ${mech!.revision}`, items.find((i) => spotKey(i) === picked)?.title].filter(Boolean).join(" · ")}
                    view={() => { const v = stage.current?.view(), it = items.find((i) => spotKey(i) === picked); return { ...(v && { center: [v.cx, v.cy] as [number, number], zoom: v.zoom }), item_id: it?.id }; }} />
                </Fold>
              </section>
            </aside>}
            {detail && plan && <Talk key={detail.pair.id} ref={say} detail={detail} ready={ready} picked={picked} pin={pin} onUnpin={() => setPin(null)} onOpen={openComment} open={openNote}
                onSend={async (body) => {
                  const it = items.find((i) => spotKey(i) === picked), at = pin ?? it?.at ?? undefined;
                  const r = await api.addDesignComment(projectId, detail.pair.id, { body, x: at?.[0], y: at?.[1], item_id: it?.id, request_id: `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}` });
                  setDetail({ ...detail, comments: r.comments }); setPin(null);
                }} onError={setErr} />}
          </div>
        </>}
      </section>
      {here.length > 0 && <Files files={here} board={boards.length > 1 ? board : ""} projectId={projectId} raw={can("view_artifacts")} />}
    </div>
  );
}

/** 이 조합의 의견. 도면에서 고른 자리나 찍은 자리에 붙고, 줄에서 다시 그 자리로 간다 */
function Talk({ ref, detail, ready, picked, pin, onUnpin, onSend, onOpen, open, onError }: {
  ref: Ref<HTMLTextAreaElement>; detail: DesignPairDetail; ready: boolean; picked: string; pin: Pt | null; onUnpin: () => void; onSend: (body: string) => Promise<void>; onOpen: (id: string) => void; open: string; onError: (m: string) => void;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const at = pin ? "도면에 찍은 자리" : picked;
  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim() || busy || !ready) return;
    setBusy(true);
    try { await onSend(text.trim()); setText(""); } catch (x) { onError((x as Error).message); } finally { setBusy(false); }
  };
  const where = (c: DesignComment) => { const it = detail.result.items.find((i) => i.id === c.item_id); return it ? spotKey(it) : "찍은 자리"; };
  return (
    <section className="side-part rig-talk" aria-label="의견">
      <div className="side-h"><h3>의견</h3>{detail.comments.length > 0 && <span className="num">{detail.comments.length}건</span>}</div>
      <ul className="talk">{detail.comments.map((c) => (
        <li key={c.id} className="talk-item" data-on={c.id === open || undefined}>
          <PersonAvatar name={c.author_name} size={24} />
          <div><p className="talk-by"><b>{c.author_name}</b><span className="num">{fmtNear(c.created_at)}</span>{c.x !== null && <button type="button" className="link" onClick={() => onOpen(c.id)}>{where(c)} 보기</button>}</p>
            <p className="talk-body">{tie(c.body)}</p></div>
        </li>
      ))}</ul>
      <form className="design-say" onSubmit={send}>
        <textarea ref={ref} className="input" rows={2} value={text} onChange={(e) => setText(e.target.value)} aria-label="의견" placeholder={at ? `${at}에 남길 의견` : "이 조합에 남길 의견"} />
        <div>{pin && <button type="button" className="btn-quiet" onClick={onUnpin}>찍은 자리 빼기<X className="h-3.5 w-3.5" strokeWidth={1.75} /></button>}<button type="submit" className="btn-ghost" disabled={!text.trim() || busy || !ready}>의견 남기기</button></div>
      </form>
    </section>
  );
}

/** 이전 판본에서 옮긴 홀. 누르면 도면에 예전 자리가 점선으로 겹친다 */
function Moves({ name, diff, turn, on, onPick }: { name: string; diff: DesignPairDetail["pcb_diff"]; turn?: Align; on?: string; onPick: (m: { key: string; name: string; from: Pt; to: Pt } | null) => void }) {
  if (!diff) return null;
  const spot = (m: DesignMove, i: number) => {
    const was: Pt = [m.at[0] - (m.dx_mm ?? 0), m.at[1] - (m.dy_mm ?? 0)];
    return { key: `${name}:${i}`, name: `${diff.base ?? "이전 판본"} 자리`, from: turn ? place(was, turn) : was, to: turn ? place(m.at, turn) : m.at };
  };
  const text = (m: DesignMove) => (m.change === "moved" ? [m.dx_mm && `X ${signed(m.dx_mm)}`, m.dy_mm && `Y ${signed(m.dy_mm)}`].filter(Boolean).join(", ") + "\u00a0mm" : m.change === "added" ? "새로 생김" : "없어짐");
  return (
    <section className="side-part">
      <div className="side-h"><h3>{diff.base ?? "이전 판본"}에서 바뀐 곳</h3></div>
      {!diff.comparable ? <p className="part-note">단위가 있는 평면 도면끼리만 견줄 수 있습니다.</p>
        : !diff.moves.length ? <p className="part-note">홀 위치가 같습니다.</p>
        : <ul className="moves">{diff.moves.map((m, i) => { const s = spot(m, i); return (
          <li key={s.key}><button type="button" aria-pressed={on === s.key} onClick={() => onPick(on === s.key ? null : s)}><b>{m.hole ? `홀 ${m.hole}` : "이전 홀"}</b><span className="num">{text(m)}</span></button></li>
        ); })}</ul>}
    </section>
  );
}

function Rules({ rules, by, editable, open, onOpen, onSave }: { rules: DesignRules; by: string; editable: boolean; open: boolean; onOpen: (o: boolean) => void; onSave: (r: Partial<DesignRules>) => Promise<boolean> }) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  const val = (k: keyof DesignRules) => draft[k] ?? (rules[k] === null || rules[k] === undefined ? "" : String(rules[k]));
  const save = async () => {
    const ok = await onSave(Object.fromEntries([...RULE_FIELDS.map(([k]) => [k, val(k).trim() === "" ? null : Number(val(k))]), ["source", draft.source ?? rules.source ?? ""]]) as Partial<DesignRules>);
    if (ok) setDraft({});
    return ok;
  };
  const bad = RULE_FIELDS.some(([k]) => val(k).trim() !== "" && !(Number(val(k)) >= 0));
  return (
    <section className="side-part">
      <button type="button" className="side-h side-open" aria-expanded={open} onClick={() => onOpen(!open)}><h3>검사 기준</h3><span>{by ? rules.source || "출처 없음" : "등록 전"}</span><ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button>
      <Fold open={open} lazy>
        <dl className="rule-list">{RULE_FIELDS.map(([k, label]) => (
          <div key={k}><dt>{label}</dt><dd>{editable ? <span className="goal-unit"><input className="input num" inputMode="decimal" aria-label={`${label}(mm)`} aria-invalid={(val(k).trim() !== "" && !(Number(val(k)) >= 0)) || undefined} value={val(k)} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} /><span>mm</span></span> : val(k) ? mmText(Number(val(k))) : "없음"}</dd></div>
        ))}</dl>
        {editable && <label className="rule-from"><span className="label">출처</span><input className="input" placeholder="예: 사내 조립 공차 규정 3.2" value={draft.source ?? rules.source ?? ""} onChange={(e) => setDraft({ ...draft, source: e.target.value })} /></label>}
        <div className="rule-end">{by && <PersonTag email={by} />}{editable && <ActionButton done="저장됨" disabled={bad} onAction={save}>기준 저장</ActionButton>}</div>
      </Fold>
    </section>
  );
}

function Files({ files, board, projectId, raw }: { files: DesignFile[]; board: string; projectId: string; raw: boolean }) {
  return (
    <section className="card" aria-label="올린 설계 파일">
      <div className="sec-h"><h2>올린 파일</h2><span className="sec-n">{board && `${board} · `}{files.length}개</span></div>
      <div className="m-table-wrap"><table className="m-cards m-pack rig-table design-files">
        <thead className="thead-band"><tr><th className="th">판본</th><th className="th">파일</th><th className="th">크기</th><th className="th">올린 사람</th>{raw && <th className="th"><span className="sr-only">원본</span></th>}</tr></thead>
        <tbody>{files.map((f) => (
          <tr key={f.id}>
            <td className="td"><b className="num">{f.revision}</b><small>{f.kind_label}</small></td>
            <td className="td" data-label="파일">{f.original_name}<small>{f.format_label}, {sizeText(f.size)}</small></td>
            <td className="td num" data-label="크기" data-head>{f.summary.size_mm ? sizeOf(f) : <i>{sizeOf(f)}</i>}{f.units_source === "person" && <small>단위는 사람이 정함</small>}</td>
            <td className="td" data-label="올린 사람"><PersonTag email={f.uploaded_by} /><small className="num">{fmtNear(f.uploaded_at)}</small></td>
            {raw && <td className="td td-num" data-end><a className="btn-quiet" href={api.designRawUrl(projectId, f.id)}><IconDownload className="h-4 w-4" />원본 받기</a></td>}
          </tr>
        ))}</tbody>
      </table></div>
    </section>
  );
}
