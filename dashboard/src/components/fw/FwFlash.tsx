// Platform 4.63.0 · 보드 기록 (ADR 065): 승인한 HEX 를 연결된 PC 에서 보드에 기록하고 결과를 이 과제로 돌려받는다
//  · 파일 검사 · 기록 허용 · 기록 검증 · 실물 동작은 서로 대신하지 않는다. 확인하지 않은 값은 「미확인」 그대로 둔다.
//  · 여기서는 요청만 한다. 실제 기록은 보드가 꽂힌 PC 의 Connect 에서 판본을 적고 한 번 더 승인해야 시작된다.
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, fmtNear, type FlashHex, type FlashHome, type FlashJob, type FlashProof } from "../../api/client";
import { say, type State } from "../../lib/bench";
import { knit } from "../../lib/text";
import FilePick from "../FilePick";
import { IconDownload, IconUpload } from "../icons/AxIcons";
import { LoadFail } from "../LoadState";
import { Fold } from "../motion";
import { PersonTag } from "../People";
import { Dots, Word } from "../ui";
import { GuideGdlinkSafety } from "../GuideArt";
import StudioSpotCard from "../StudioSpotCard";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const PROOFS: { key: keyof FlashJob["proofs"]; name: string }[] = [
  { key: "file", name: "파일 검사" }, { key: "allowed", name: "기록 허용" }, { key: "verified", name: "기록 검증" }, { key: "behavior", name: "실물 동작" }];
const proofState = (key: string, v: FlashProof): State => ({
  ok: say.plain("통과"), waiting: say.rest("PC 확인 전"), running: say.live("기록 중"), stopped: say.rest("기록 안 함"), none: say.rest("미확인"),
  failed: say.stop(key === "behavior" ? "다르게 동작" : "불일치"), unknown: say.care("결과 확인 필요") }[v]);
const HEX_STATE: Record<FlashHex["status"], State> = { draft: say.care("승인 전"), approved: say.plain("승인함"), withdrawn: say.rest("승인 거둠") };
const sameLabel = (a: string, b: string) => a.replace(/[\s_-]+/g, "").toUpperCase() === b.replace(/[\s_-]+/g, "").toUpperCase();
const short = (sha: string) => sha.slice(0, 12);

/** 지금 이 기록에서 사람이 할 일 */
function nextStep(j: FlashJob): string {
  switch (j.state) {
    case "waiting": return `${j.hostname}의 RD-AX Connect에서 기판 판본을 확인하고 승인하면 기록합니다.`;
    case "writing": return "전원과 GD-Link를 건드리지 마세요. 결과가 오면 이 줄이 바뀝니다.";
    case "unknown": return `다시 기록하지 마세요. 같은 보드를 ${j.hostname}에 연결하고 트레이의 「보드를 다시 읽어 결과 확인」을 누르세요.`;
    case "verify_failed": return "이 보드는 사용하지 마세요. 같은 PC에서 백업으로 되돌린 뒤 다시 확인합니다.";
    case "verified": return j.behavior ? j.behavior_note : "출력 부하를 확인하고 전원을 껐다 켠 뒤, 실제 동작을 적어 주세요.";
    case "closed": return j.closed_note;
    default: return j.reason;
  }
}

export default function FwFlash({ projectId, board, mcu, tick, toast }: { projectId: string; board: string; mcu: string; tick: number; toast: Toast }) {
  const [home, setHome] = useState<FlashHome | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<"" | "board" | "hex">("");
  const load = useCallback(async () => {
    try { setHome(await api.flashHome(projectId)); setErr(""); } catch (e) { setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);
  const moving = home?.jobs.some((j) => j.state === "waiting" || j.state === "writing");
  useEffect(() => { if (!moving) return; const t = window.setInterval(() => void load(), 5000); return () => window.clearInterval(t); }, [moving, load]);

  const act = async (work: () => Promise<unknown>, done: string) => {
    if (busy) return false;
    setBusy(true);
    try { await work(); toast(done, "ok"); await load(); return true; } catch (e) { toast((e as Error).message, "err"); return false; } finally { setBusy(false); }
  };
  if (!home) return err ? <section className="card" aria-label="보드 기록"><LoadFail retry={load}>{err}</LoadFail></section> : null;

  const reg = home.boards.find((b) => b.board === board), supported = home.supported.includes(mcu);
  const hexes = home.hexes.filter((h) => h.board === board), jobs = home.jobs.filter((j) => j.board === board);
  const pcs = home.pcs.filter((p) => p.allowed);
  const lead = home.can.approve;
  return (
    <section className="card" aria-label="보드 기록">
      <div className="sec-h"><h2>보드 기록</h2>{reg && <span className="sec-n">{reg.rev}</span>}
        <div className="sec-acts">
          {supported && lead && <button type="button" className="btn-quiet" aria-expanded={open === "board"} onClick={() => setOpen(open === "board" ? "" : "board")}>{reg ? "판본 고치기" : "기판 판본 등록"}</button>}
          {supported && reg && <button type="button" className="btn-ghost" aria-expanded={open === "hex"} onClick={() => setOpen(open === "hex" ? "" : "hex")}><IconUpload className="h-4 w-4" />HEX 올리기</button>}
        </div></div>
      {!supported ? <p className="rig-care"><span>{knit(`${mcu}은 아직 이 화면에서 기록하지 않습니다. 지원 형번은 ${home.supported.join(", ")}입니다.`)}</span></p>
        : !reg ? <p className="rig-care"><span>{knit(lead ? "기판에 인쇄된 판본을 등록하면 HEX를 올릴 수 있습니다." : "팀장이 기판 판본을 등록하면 HEX를 올릴 수 있습니다.")}</span></p> : null}
      {supported && <Fold open={open === "board"} lazy><BoardReg key={`${board}:${reg?.rev ?? ""}`} rev={reg?.rev ?? ""} keep={reg?.keep ?? []} busy={busy}
        onSave={async (rev, keep) => { if (await act(() => api.setFlashBoard(projectId, { board, rev, keep }), "기판 판본을 저장했습니다.")) setOpen(""); }} /></Fold>}
      {supported && reg && <Fold open={open === "hex"} lazy><HexForm busy={busy}
        onSend={async (file) => { if (await act(() => api.uploadFlashHex(projectId, file, board), "HEX를 검사하고 등록했습니다.")) setOpen(""); }} /></Fold>}
      {home.enabled && !home.engine && supported && <p className="rig-care"><Word tone="warn" shape="warn" wrap>서버에 기록 엔진이 없습니다</Word><span>관리자 「공학 툴체인」에서 OpenOCD를 설치하면 허용된 PC가 받아 씁니다.</span></p>}
      {reg?.basis && !sameLabel(reg.basis, reg.rev) && <p className="rig-care"><Word tone="warn" shape="warn" wrap>{`지금 과제 기준은 ${reg.basis}입니다`}</Word><span>연결할 기판에 인쇄된 판본을 확인하세요.</span></p>}
      {!home.enabled && supported && <p className="rig-care"><Word tone="warn" shape="warn">기록 기능이 꺼져 있습니다</Word><span>HEX 등록과 내려받기는 그대로 쓸 수 있습니다.</span></p>}
      {!hexes.length && !jobs.length && <StudioSpotCard spot="fwGdlinkProbe" />}
      {supported && (hexes.length > 0 || moving) && (
        <div className="mx-5 my-2 flex flex-wrap items-center gap-3 rounded-lg border border-line bg-canvas px-4 py-2.5 max-md:mx-4">
          <GuideGdlinkSafety size={136} />
          <div className="min-w-0 flex-1 space-y-0.5">
            <p className="text-xs font-semibold text-fg-strong">기록 전 보드 안전 확인</p>
            <p className="break-keep text-xs text-fg-muted">GD-Link SWD 4핀과 기판 실크 판본을 맞추고, 히터 · 전극 · 모터 같은 출력 부하는 분리한 상태에서 기록하세요.</p>
          </div>
        </div>
      )}
      {hexes.length > 0 && <ul className="flash-list" aria-label="기록용 HEX">
        {hexes.map((h) => <HexRow key={h.id} h={h} lead={lead} busy={busy} url={api.flashHexUrl(projectId, h.id)} stale={h.rev !== reg?.rev}
          onDecide={(ok, note) => act(() => api.decideFlashHex(projectId, h.id, ok, note), ok ? "이 HEX를 승인했습니다." : "승인을 거뒀습니다.")}>
          {home.enabled && h.status === "approved" && h.rev === reg?.rev && <Send pcs={pcs} busy={busy} onSend={(id) => act(() => api.requestFlash(projectId, { hex_id: h.id, device_id: id }), "PC로 기록 요청을 보냈습니다.")} />}
        </HexRow>)}
      </ul>}
      {jobs.length > 0 && <div className="side-part run-part">
        <div className="side-h"><h3>기록 이력</h3><span className="num">{jobs.length}건</span></div>
        <ul className="flash-jobs">{jobs.map((j) => <JobRow key={j.id} j={j} lead={lead} busy={busy} canRestore={home.enabled && pcs.some((p) => p.id === j.device)}
          onAct={(name, body, done) => act(() => api.flashJob(projectId, j.id, name, body), done)}
          onRestore={() => act(() => api.requestFlash(projectId, { restore_of: j.id, device_id: j.device }), "되돌리기 요청을 PC로 보냈습니다.")} />)}</ul>
      </div>}
      {home.can.manage && supported && <div className="side-part run-part">
        <div className="side-h"><h3>기록 허용</h3><span>관리자</span></div>
        <div className="switch-row"><button type="button" role="switch" aria-checked={home.enabled} aria-label="보드 기록 기능" className="switch" disabled={busy}
          onClick={() => void act(() => api.switchFlash(!home.enabled), home.enabled ? "보드 기록을 껐습니다. 이력은 남습니다." : "보드 기록을 켰습니다.")}><span className="switch-thumb" aria-hidden /></button>보드 기록 기능 (모든 과제)</div>
        {home.pcs.map((p) => <div key={p.id} className="switch-row"><button type="button" role="switch" aria-checked={p.allowed} aria-label={`${p.hostname} 기록 허용`} className="switch" disabled={busy}
          onClick={() => void act(() => api.allowFlashPc(p.id, !p.allowed), p.allowed ? "이 PC의 기록 허용을 해제했습니다." : "이 PC에 기록을 허용했습니다.")}><span className="switch-thumb" aria-hidden /></button>
          <span><Dots items={[p.hostname, <PersonTag key="o" email={p.owner} />, p.online ? "켜짐" : "꺼짐", !p.ready && "Connect 업데이트 필요"]} /></span></div>)}
        {!home.pcs.length && <p className="sec-note">연결된 PC가 없습니다. 보드가 꽂힌 PC에 RD-AX Connect를 먼저 연결해 주세요.</p>}
      </div>}
    </section>
  );
}

function BoardReg({ rev, keep, busy, onSave }: { rev: string; keep: FlashHome["boards"][number]["keep"]; busy: boolean; onSave: (rev: string, keep: FlashHome["boards"][number]["keep"]) => void }) {
  const [name, setName] = useState(rev);
  const [text, setText] = useState(keep.map((k) => `${k.start} ${k.end} ${k.label}`.trim()).join("\n"));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSave(name.trim(), text.split("\n").map((l) => l.trim().split(/[\s,~]+/)).filter((p) => p[0]).map(([start, end = "", ...label]) => ({ start, end, label: label.join(" ") })));
  };
  return (
    <form className="rig-form" onSubmit={submit} aria-label="기판 판본 등록">
      <label><span className="label">기판에 인쇄된 판본</span><input className="input" value={name} maxLength={40} onChange={(e) => setName(e.target.value)} placeholder="예: REV 1.0" /></label>
      <label className="wide"><span className="label">지우면 안 되는 주소 (설정, 보정값)</span><textarea className="input mono" rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="0x0800F000 0x0800FFFF 보정값" spellCheck={false} /></label>
      <div className="wide goal-end"><small>{knit("한 줄에 시작 주소, 끝 주소, 이름을 적습니다. HEX가 이 범위를 건드리면 기록하지 않습니다.")}</small><button type="submit" className="btn-primary" disabled={busy || !name.trim()}>저장</button></div>
    </form>
  );
}

function HexForm({ busy, onSend }: { busy: boolean; onSend: (f: File) => void }) {
  const [file, setFile] = useState<File | null>(null);
  return (
    <form className="rig-form" onSubmit={(e) => { e.preventDefault(); if (file) onSend(file); }} aria-label="HEX 올리기">
      <div className="wide"><FilePick label="HEX 파일" accept=".hex" file={file} onPick={setFile} disabled={busy} hint="동작을 확인한 HEX를 끌어다 놓으세요" /></div>
      <div className="wide goal-end"><small>주소, 체크섬, 시작 값을 검사합니다. 팀장이 승인한 뒤 기록할 수 있습니다.</small><button type="submit" className="btn-primary" disabled={busy || !file}>{busy ? "검사하는 중" : "HEX 올리기"}</button></div>
    </form>
  );
}

function HexRow({ h, lead, busy, url, stale, onDecide, children }: { h: FlashHex; lead: boolean; busy: boolean; url: string; stale: boolean; onDecide: (ok: boolean, note: string) => Promise<boolean>; children?: ReactNode }) {
  const [note, setNote] = useState("");
  return (
    <li>
      <div className="flash-row"><b>{h.name}</b><Word {...HEX_STATE[h.status]}>{HEX_STATE[h.status].text}</Word>
        <a className="btn-quiet is-icon" href={url} aria-label={`${h.name} 내려받기`} title="HEX 내려받기"><IconDownload className="h-4 w-4" /></a></div>
      <p className="shelf-meta"><Dots items={[h.rev, <span key="r" className="num">{h.info.start} ~ {h.info.end}</span>, <span key="s" className="num" title={h.sha256}>SHA256 {short(h.sha256)}</span>, <PersonTag key="p" email={h.uploaded_by} />, <span key="t" className="num">{fmtNear(h.uploaded_at)}</span>]} /></p>
      {h.note && <p className="proof-why">{knit(h.note)}</p>}
      {stale && <p className="proof-why"><Word tone="warn" shape="warn" wrap>지금 등록된 기판 판본과 달라 기록하지 않습니다</Word></p>}
      {lead && h.status !== "approved" && <div className="flash-act"><input className="input" value={note} maxLength={500} aria-label={`${h.name} 확인한 내용`} onChange={(e) => setNote(e.target.value)} placeholder="확인한 동작을 적습니다. 예: 버튼과 LED 정상" />
        <button type="button" className="btn-ghost" disabled={busy || !note.trim()} onClick={() => void onDecide(true, note.trim())}>승인</button></div>}
      {(children || (lead && h.status === "approved")) && <div className="flash-act">{children}{lead && h.status === "approved" && <button type="button" className="btn-quiet" disabled={busy} onClick={() => void onDecide(false, h.note)}>승인 거두기</button>}</div>}
    </li>
  );
}

function Send({ pcs, busy, onSend }: { pcs: FlashHome["pcs"]; busy: boolean; onSend: (id: string) => void }) {
  const [id, setId] = useState("");
  const pick = pcs.find((p) => p.id === id) ?? pcs.find((p) => p.online && p.ready) ?? pcs[0];
  if (!pick) return <p className="sec-note">기록을 허용한 PC가 없습니다. 관리자가 PC를 허용하면 요청할 수 있습니다.</p>;
  return <>
    <select className="input w-auto" aria-label="기록할 PC" value={pick.id} onChange={(e) => setId(e.target.value)}>{pcs.map((p) => <option key={p.id} value={p.id}>{p.hostname}{p.online ? "" : " (꺼짐)"}</option>)}</select>
    <button type="button" className="btn-primary" disabled={busy || !pick.ready} onClick={() => onSend(pick.id)}>이 PC로 기록 요청</button>
    {!pick.ready && <small>Connect 업데이트가 필요합니다</small>}
  </>;
}

function JobRow({ j, lead, busy, canRestore, onAct, onRestore }: { j: FlashJob; lead: boolean; busy: boolean; canRestore: boolean; onRestore: () => void;
  onAct: (name: "cancel" | "behavior" | "close" | "release", body: Record<string, unknown>, done: string) => Promise<boolean> }) {
  const [note, setNote] = useState("");
  const words = (label: string, hint: string, acts: ReactNode) => <div className="flash-act"><input className="input" value={note} maxLength={500} aria-label={label} placeholder={hint} onChange={(e) => setNote(e.target.value)} />{acts}</div>;
  const said = note.trim();
  return (
    <li>
      <div className="flash-row"><b>{j.kind === "restore" ? "이전 백업으로 되돌리기" : j.hex_name}</b><span className="num">{fmtNear(j.requested_at)}</span></div>
      <dl className="flash-proofs">{PROOFS.map((p) => { const s = proofState(p.key, j.proofs[p.key]); return <div key={p.key}><dt>{p.name}</dt><dd><Word {...s}>{s.text}</Word></dd></div>; })}</dl>
      <p className="proof-why" role="status">{knit(nextStep(j))}</p>
      <p className="shelf-meta"><Dots items={[j.basis || j.rev, j.hostname, j.uid_tail && <span key="u" className="num">칩 끝자리 {j.uid_tail}</span>, j.pages > 0 && <span key="p" className="num">{j.pages}페이지</span>, j.checked_by === "readback" && "다시 읽어 확인", <PersonTag key="r" email={j.requested_by} />]} /></p>
      {j.state === "waiting" && <div className="flash-act"><button type="button" className="btn-quiet" disabled={busy} onClick={() => void onAct("cancel", {}, "요청을 취소했습니다.")}>요청 취소</button></div>}
      {j.state === "verified" && !j.behavior && words("실물 동작", "예: 버튼 1초 누름, LED 3초 켜짐", <>
        <button type="button" className="btn-ghost" disabled={busy || !said} onClick={() => void onAct("behavior", { ok: true, note: said }, "실물 동작을 확인으로 남겼습니다.")}>동작 확인</button>
        <button type="button" className="btn-quiet" disabled={busy || !said} onClick={() => void onAct("behavior", { ok: false, note: said }, "다르게 동작한 내용을 남겼습니다.")}>다르게 동작</button></>)}
      {(j.state === "verified" || j.state === "verify_failed") && canRestore && j.backup_sha256 && <div className="flash-act"><button type="button" className={j.state === "verify_failed" ? "btn-ghost" : "btn-quiet"} disabled={busy} onClick={onRestore}>기록 전 백업으로 되돌리기 요청</button></div>}
      {j.unit_locked && lead && <div className="flash-act"><button type="button" className="btn-quiet" disabled={busy} onClick={() => void onAct("release", {}, "이 기판의 판본 연결을 풀었습니다.")}>기판을 확인했고 판본 연결 풀기</button></div>}
      {j.state === "unknown" && lead && words("닫는 이유", "보드를 다시 읽을 수 없는 이유", <button type="button" className="btn-quiet" disabled={busy || !said} onClick={() => void onAct("close", { note: said }, "결과 미확인으로 닫았습니다.")}>미확인으로 닫기</button>)}
    </li>
  );
}
