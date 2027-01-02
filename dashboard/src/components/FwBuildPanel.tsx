// Platform 4.23.0 · 펌웨어 검증 빌드(계획안 3장, ADR 046): 「이 판본 빌드」 한 번으로 기준 고정부터 검토 묶음까지
//  4.72.0 (ADR 073): 소스 없이 핀표 · 조건표로 만드는 「펌웨어 만들기」를 보드 기록 위에 둔다.
//  4.30.0 (ADR 050): 판본 띠(소스 · 대상) → 결과와 세 가지 증거 | 진행한 단계 → 보드 설정. 다음에 할 일 하나만 채운 단추로 둔다.
//  · PC 시험 · 대상 빌드 · 실보드 시험은 서로 대신하지 않는다. 실보드 시험은 늘 「미확인」이다.
//  · 실패하거나 컴파일러가 없으면 그 실행에는 실행 파일이 없다(과거 HEX 를 보이지 않음).
//  · 보드와 소스가 다 있기 전에는 할 차례를 번호로 보이고, 지금 차례의 입력칸만 그 자리에서 연다.
import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, Plus } from "lucide-react";
import { api, fmtNear, type FwHome, type FwRun, type FwSource } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { focusFirstField } from "../hooks/useDialogFocus";
import { fwMove, pinSummary, runLine, runState } from "../lib/bench";
import { revealElement } from "../lib/motion";
import { BoardForm, PinTable } from "./fw/FwBoard";
import FwFlash from "./fw/FwFlash";
import FwChainPanel from "./fw/FwChain";
import FwMake from "./fw/FwMake";
import { ChangeFacts, Fixes, Proofs, RunTrail } from "./fw/FwResult";
import FwSourceForm from "./fw/FwSourceForm";
import { IconBuild, IconDownload, IconEdit, IconUpload } from "./icons/AxIcons";
import LoadState from "./LoadState";
import { Disclosure, Fold } from "./motion";
import { PersonTag } from "./People";
import { SegChoice } from "./SegTabs";
import { Step, Steps } from "./Steps";
import { Word } from "./ui";
import VersionStrip from "./VersionStrip";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

export default function FwBuildPanel({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const { can } = useAuth();
  const lead = can("approve_gates") || can("manage_rules");
  const [home, setHome] = useState<FwHome | null>(null);
  const [sel, setSel] = useState({ board: "", source: "", run: "" });
  const [live, setLive] = useState<FwRun | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState(false);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const boardCard = useRef<HTMLElement>(null);
  const rig = useRef<HTMLDivElement>(null);
  useEffect(() => { if (editing || adding) focusFirstField(rig.current?.querySelector<HTMLElement>(".board-form") ?? null); }, [editing, adding]);

  const load = useCallback(async () => {
    try { setHome(await api.fwHome(projectId)); setErr(""); } catch (e) { setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);

  // 고른 적이 없으면 가장 최근 소스의 가장 최근 실행을 본다
  const all = home?.sources ?? [];
  const names = [...new Set([...(home?.boards ?? []).map((b) => b.board), ...all.map((s) => s.board)])];
  const name = sel.board || all[0]?.board || names[0] || "";
  const board = home?.boards.find((b) => b.board === name);
  const sources = all.filter((s) => s.board === name);
  const source = sources.find((s) => s.id === sel.source) ?? sources[0];
  const every = live ? [live, ...(home?.runs ?? []).filter((r) => r.id !== live.id)] : home?.runs ?? [];
  const runs = every.filter((r) => r.source_id === source?.id);
  const run = runs.find((r) => r.id === sel.run) ?? runs[0];
  const going = run?.status === "running" ? run.id : "";

  useEffect(() => {
    if (!going) return;
    let on = true, timer = 0;
    const poll = () => api.fwRun(projectId, going).then((r) => {
      if (!on) return;
      setLive(r);
      if (r.status === "running") timer = window.setTimeout(poll, 1500); else void load();
    }).catch((e) => { if (on) setErr(e.message); });
    timer = window.setTimeout(poll, 600);
    return () => { on = false; window.clearTimeout(timer); };
  }, [projectId, going, load]);

  const start = async () => {
    if (busy || !source) return;
    setBusy(true); setErr("");
    try {
      const r = await api.startFwRun(projectId, source.id);
      setLive(r.run); setSel({ board: name, source: source.id, run: r.run.id });
      toast(r.reused ? "같은 소스와 설정으로 이미 실행한 기록을 엽니다." : "검증 빌드를 시작했습니다.", "ok");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const saveBoard = async (b: Parameters<typeof api.setFwBoard>[1]) => {
    try { await api.setFwBoard(projectId, b); await load(); setSel({ board: b.board, source: "", run: "" }); setAdding(false); setEditing(false); toast("보드 설정을 저장했습니다.", "ok"); return true; }
    catch (e) { setErr((e as Error).message); return false; }
  };
  const made = (s: FwSource) => {
    toast(s.duplicate ? `같은 내용의 판본 ${s.revision}이 이미 있어 그 판본을 엽니다.` : `새 판본 ${s.revision}을 만들었습니다.`, "ok");
    setErr(""); setForm(false); setSel({ board: s.board, source: s.id, run: "" }); void load();
  };
  const goBoard = (b: string) => { setSel({ board: b, source: "", run: "" }); setForm(false); setEditing(false); setAdding(false); };

  if (!home) return <LoadState whole what="펌웨어 빌드 자료를" lost={err} retry={load} rows={5} cols={[4, 16, 6]} />;

  const setup = adding || !board || !source; // 보드와 소스가 다 있어야 빌드할 수 있다
  const pins = board ? pinSummary(board) : null;
  const stale = !!run && !!board && board.set_at > run.started_at, move = fwMove(run, stale), state = runState(run);
  const calm = form || editing; // 입력칸이 열려 있으면 그 칸의 저장만 채운 단추다
  const lack = [home.tools.arm_none_eabi_gcc !== "ok" && "Arm GCC", home.tools.mingw_gcc !== "ok" && "PC 시험용 GCC"].filter(Boolean).join("와 ");
  const strong = calm ? "btn-ghost" : "btn-primary", t = run?.result?.target, bundle = run?.result?.bundle;
  const build = (text: string, cls: string) => <button type="button" className={cls} disabled={busy} onClick={() => void start()}>{busy ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : <IconBuild className="h-4 w-4" />}{text}</button>;
  const fixPins = () => { setEditing(true); revealElement(boardCard.current, "start"); };
  const boardForm = (b = board) => <BoardForm key={`${b?.board ?? "new"}:${b?.set_at ?? ""}`} name={adding ? "" : name} board={b} parts={home.parts} memory={home.part_memory} functions={home.functions} lead={lead}
    onSave={saveBoard} onCancel={adding && names.length ? () => setAdding(false) : editing ? () => setEditing(false) : undefined} />;

  return (
    <div ref={rig} className="rig">
      <section className="card" aria-label="펌웨어 검증 빌드">
        <div className="sec-h rig-top">
          <h2>펌웨어 검증 빌드</h2>
          {names.length === 1 && !adding && <span className="sec-n">{name}</span>}
          {names.length > 1 && names.length < 4 && !adding && <SegChoice className="ml-2" size="sm" label="보드" value={name} onChange={goBoard} items={names.map((b) => ({ id: b, label: b }))} />}
          {names.length > 3 && !adding && <select className="input w-auto" aria-label="보드" value={name} onChange={(e) => goBoard(e.target.value)}>{names.map((b) => <option key={b}>{b}</option>)}</select>}
          {!setup && <div className="sec-acts"><button type="button" className="btn-ghost" aria-expanded={form} onClick={() => setForm(!form)}><IconUpload className="h-4 w-4" />{form ? "올리기 닫기" : "소스 올리기"}</button></div>}
        </div>
        {err && <p role="alert" className="rig-err">{err}</p>}
        {setup ? (
          <div className="rig-setup"><Steps label="검증 빌드를 시작하는 차례">
            <Step n={1} title="보드 설정" note={board && !adding ? `${board.mcu_part}, ${pins!.text}` : "MCU 형번과 핀 연결표"} state={board && !adding ? "done" : "now"}>{(!board || adding) && boardForm(undefined)}</Step>
            <Step n={2} title="소스 올리기" note={!adding && source ? source.revision : ""} state={adding || !board ? (source && !adding ? "done" : "wait") : "now"}>{board && !adding && !source && <FwSourceForm projectId={projectId} board={name} onDone={made} onError={setErr} />}</Step>
            <Step n={3} title="이 판본 빌드" state="wait"><p className="sec-note">기준 고정부터 검토 묶음까지 한 번에 진행합니다.</p></Step>
          </Steps></div>
        ) : <>
          <Fold open={form} lazy><FwSourceForm key={source.id} projectId={projectId} board={name} base={source} onDone={made} onError={setErr} /></Fold>
          <div className="versions-row">
            <VersionStrip label="소스" value={source.id} onChange={(id) => setSel({ board: name, source: id, run: "" })} items={sources.map((s) => ({ id: s.id, name: s.revision, state: runState(every.find((r) => r.source_id === s.id)) }))}
              note={<><span>{source.origin === "change" ? "변경안" : "올린 소스"}</span><span>C 파일 <span className="num">{source.c_files}개</span></span><PersonTag email={source.uploaded_by} /><span className="num">{fmtNear(source.uploaded_at)}</span></>} />
            <div className="versions"><span className="versions-name">대상</span><b className="versions-chip num">{board.mcu_part}</b>
              <div className="shelf-meta versions-note"><span>{pins!.ok ? pins!.text : <Word tone="warn" shape="warn">{pins!.text}</Word>}</span>{board.pc_tests_allowed ? <span className="versions-by">PC 시험 허용 {board.pc_tests_by && <PersonTag email={board.pc_tests_by} />}</span> : <span>PC 시험 허용 전</span>}</div></div>
          </div>
          {lack && <p className="rig-care"><Word tone="warn" shape="warn">서버에 {lack}가 없습니다</Word><span>지식·기준 관리의 「공학 툴체인」에서 설치하면 이어서 빌드할 수 있습니다.</span></p>}
          <div className="rig-body" data-one={!run || undefined}>
            <div className="rig-main">
              <div className="run-head">
                <div><h3>{going ? <span className="word" data-tone="run"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden />{state.text}</span> : <Word {...state}>{state.text}</Word>}</h3><p role="status">{runLine(run)}</p>
                  {stale && move === "build" && <p className="run-stale"><Word tone="warn" shape="warn" wrap>이 결과 뒤에 보드 설정이 바뀌었습니다</Word></p>}</div>
                {!going && <div className="run-acts"><div>
                  {(move === "build" || move === "tool") && build(run ? "다시 빌드" : "이 판본 빌드", strong)}
                  {move === "source" && <>{t?.status === "build_failed" && build("다시 빌드", "btn-quiet")}<button type="button" className={strong} onClick={() => setForm(true)}><IconUpload className="h-4 w-4" />고친 소스 올리기</button></>}
                  {move === "pins" && <button type="button" className={strong} onClick={fixPins}><IconEdit className="h-4 w-4" />핀 연결표 고치기</button>}
                  {bundle && <a className={move === "bundle" ? strong : "btn-ghost"} href={api.fwBundleUrl(projectId, run!.id)} title={`${bundle.name}, 파일 ${bundle.entries.length}개`}><IconDownload className="h-4 w-4" />검토 묶음 받기</a>}</div>
                  {bundle && t?.status !== "built" && <small>실행 파일은 들어 있지 않습니다</small>}
                </div>}
              </div>
              <Proofs run={run} memory={home.part_memory?.[board.mcu_part]} />
              {run && <Fixes run={run} />}
              <ChangeFacts source={source} from={sources.find((s) => s.id === source.parent_id)?.revision} />
              {t?.log_tail && <Disclosure key={run!.id} className="side-part run-part run-log" defaultOpen={t.status === "build_failed"} summary={<h3>빌드 기록</h3>}><pre className="raw">{t.log_tail}</pre></Disclosure>}
            </div>
            {run && <aside className="rig-side" aria-label="진행한 단계와 실행 기록">
              <div className="side-part">
                <div className="side-h"><h3>진행한 단계</h3></div>
                <RunTrail run={run} />
                <p className="shelf-meta run-by"><PersonTag email={run.started_by} /><span className="num">{fmtNear(run.started_at)}</span></p>
              </div>
              {runs.length > 1 && <section className="side-part" aria-label="이 판본의 실행 기록">
                <div className="side-h"><h3>이 판본의 실행 기록</h3></div>
                <ul className="moves">{runs.map((r) => { const s = runState(r); return <li key={r.id}><button type="button" aria-pressed={r.id === run.id} onClick={() => setSel({ board: name, source: source.id, run: r.id })}><b className="num">{fmtNear(r.started_at)}</b><Word {...s}>{s.text}</Word></button></li>; })}</ul>
              </section>}
            </aside>}
          </div>
        </>}
      </section>
      {board && !adding && <FwMake projectId={projectId} board={name} tick={tick} toast={toast} />}
      {board && !adding && <FwFlash projectId={projectId} board={name} mcu={board.mcu_part} tick={tick} toast={toast} />}
      {board && !adding && <FwChainPanel projectId={projectId} board={name} tick={tick} toast={toast} />}
      {!setup && <section ref={boardCard} className="card" aria-label="보드 설정" tabIndex={-1}>
        <div className="sec-h"><h2>보드 설정</h2>{names.length > 1 && <span className="sec-n">{name}</span>}
          <div className="sec-acts"><button type="button" className="btn-quiet" onClick={() => { setAdding(true); setForm(false); setEditing(false); }}><Plus className="h-4 w-4" strokeWidth={1.75} />새 보드</button>
            {!editing && <button type="button" className="btn-ghost" onClick={() => setEditing(true)}><IconEdit className="h-4 w-4" />고치기</button>}</div></div>
        {editing ? boardForm() : <>
          <PinTable board={board} />
          <p className="rig-foot shelf-meta"><span>마지막 저장</span><PersonTag email={board.set_by} /><span className="num">{fmtNear(board.set_at)}</span></p>
        </>}
      </section>}
    </div>
  );
}
