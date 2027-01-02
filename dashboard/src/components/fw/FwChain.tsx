// Platform 4.90.0 · 시험 근거 (RD-AX 5.0 작업 단위 18, ADR 092)
//  · HEX 마다 조건표 → 필수 시험 → HEX 검사 → 기록 후보 → 기록 승인 → 보드 기록 → 실물 동작 → 시험 대조를 기록에서 다시 읽어 잇는다
//  · 서버가 정한 상태만 보인다. 앞 단계가 통과했다고 뒤 단계를 채우지 않고, 다른 보드판 · 다른 HEX 의 시험은 합격 근거로 세지 않는다
//  · 전 과정이 확인된 HEX 만 검증 템플릿으로 남긴다. 적용하면 새 보드의 핀은 대조 전, 측정 설계는 작업안이다
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, api, fmtNear, type FwChain as Chain, type FwChainHome, type FwTemplate, type FwTemplateApplied } from "../../api/client";
import { axMark, reached, stageState } from "../../lib/fwChain";
import { knit } from "../../lib/text";
import { LoadFail } from "../LoadState";
import { Disclosure } from "../motion";
import { PersonTag } from "../People";
import { Word } from "../ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const message = (e: unknown) => {
  const d = e instanceof ApiError ? e.detail : null;
  return d && typeof d === "object" ? String(d.headline ?? d.message ?? (e as Error).message) : (e as Error).message;
};

function ChainRow({ c, open, canSave, busy, onSave }: { c: Chain; open: boolean; canSave: boolean; busy: boolean; onSave: (c: Chain) => void }) {
  const r = reached(c);
  const label = `${c.rev ? `${c.rev} · ` : ""}${c.hex_name}`;
  return (
    <Disclosure className="side-part run-part fw-chain" defaultOpen={open}
      summary={<><h3 data-ax-sel={axMark(c)} data-ax-label={label}>{label}</h3><span className="num">{`${r.ok}/${r.total} 확인`}</span></>}>
      <p className="fw-chain-head" data-ax-sel={axMark(c)} data-ax-label={label}>{knit(c.headline)}</p>
      <ol className="fw-chain-steps" aria-label={`${label}의 단계`}>
        {c.stages.map((s) => { const st = stageState(s); return (
          <li key={s.key}><b>{s.name}</b><Word tone={st.tone} shape={st.shape}>{st.text}</Word><small>{knit(s.detail)}</small></li>); })}
      </ol>
      {c.newer_spec && <p className="rig-care"><Word tone="warn" shape="warn" wrap>{`조건표 ${c.newer_spec.seq}판이 새로 있음`}</Word>
        <span>{knit(`이 HEX 는 이전 조건표로 만들었습니다. ${c.newer_spec.text}. 새 판으로 만들면 실물에서 다시 볼 시험 ${c.newer_spec.recheck.join(", ")}`)}</span></p>}
      <p className="fw-chain-foot shelf-meta">
        <span className="num mono">{c.sha256.slice(0, 16)}</span>
        <span>{c.replay.possible ? (c.replay.modules_now_same ? "같은 조건으로 다시 만들면 같은 기록을 엽니다" : "기본 모듈 판이 바뀌어 다시 만들면 새로 빌드합니다") : knit(c.replay.why ?? "")}</span>
      </p>
      {c.verified && canSave && <div className="run-acts fw-make-pad"><div>
        <button type="button" className="btn-ghost" disabled={busy} onClick={() => onSave(c)}>검증 템플릿으로 남기기</button></div>
        <small>{knit("핀 배치 · 조건표 · 측정 기준만 남깁니다. 판본 · HEX · 승인 · 시료 · 결과는 넣지 않습니다.")}</small></div>}
    </Disclosure>
  );
}

function TemplateRow({ t, canApply, busy, onApply }: { t: FwTemplate; canApply: boolean; busy: boolean; onApply: (t: FwTemplate, board: string) => void }) {
  const [board, setBoard] = useState("");
  const submit = (e: FormEvent) => { e.preventDefault(); if (board.trim()) onApply(t, board.trim()); };
  return (
    <li className="fw-tpl">
      <p><b>{t.name}</b><span className="shelf-meta"><span>{t.mcu_part}</span><PersonTag email={t.made_by} /><span className="num">{fmtNear(t.made_at)}</span></span></p>
      <p className="sec-note">{knit(`${t.summary.rules.join(" · ")} · 시험 ${t.summary.tests.join(", ") || "없음"}`)}</p>
      {t.applicable.length > 0 && <ul className="fw-why">{t.applicable.map((w) => <li key={w}>{knit(w)}</li>)}</ul>}
      {canApply && <form className="fw-make-row" onSubmit={submit}>
        <label><span className="label">새 보드 이름</span><input className="input" value={board} maxLength={80} onChange={(e) => setBoard(e.target.value)} placeholder="예: 시험판 C" /></label>
        <button type="submit" className="btn-ghost" disabled={busy || !board.trim()}>새 보드에 적용</button>
      </form>}
    </li>
  );
}

export default function FwChainPanel({ projectId, board, tick, toast }: { projectId: string; board: string; tick: number; toast: Toast }) {
  const [home, setHome] = useState<FwChainHome | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [applied, setApplied] = useState<FwTemplateApplied | null>(null);
  const load = useCallback(async () => {
    try { setHome(await api.fwChain(projectId, board)); setErr(""); } catch (e) { setErr(message(e)); }
  }, [projectId, board]);
  useEffect(() => { void load(); }, [load, tick]);

  if (!home) return err ? <section className="card" aria-label="시험 근거"><LoadFail retry={load}>{err}</LoadFail></section> : null;
  const save = async (c: Chain) => {
    if (busy) return;
    setBusy(true);
    try { const r = await api.saveFwTemplate(projectId, board, c.sha256); toast(r.new ? `「${r.template.name}」을 남겼습니다.` : "같은 내용의 템플릿이 이미 있습니다.", "ok"); await load(); }
    catch (e) { toast(message(e), "err"); } finally { setBusy(false); }
  };
  const apply = async (t: FwTemplate, to: string) => {
    if (busy) return;
    setBusy(true);
    try { const r = await api.applyFwTemplate(projectId, t.id, to); setApplied(r); toast(`${r.board}에 적용했습니다. 핀 ${r.pins_unverified}개는 대조 전입니다.`, "ok"); }
    catch (e) { toast(message(e), "err"); } finally { setBusy(false); }
  };
  const [first, ...rest] = home.chains;
  return (
    <section className="card" aria-label="시험 근거">
      <div className="sec-h"><h2>시험 근거</h2>{home.chains.length > 0 && <span className="sec-n num">{`HEX ${home.chains.length}개 · 전 과정 확인 ${home.verified.length}개`}</span>}</div>
      <p className="sec-note fw-make-pad">{knit("HEX 마다 조건표부터 시험 대조까지 실제로 남은 기록만 잇습니다. 다른 보드판이나 다른 HEX 로 잰 시험은 합격 근거로 세지 않습니다.")}</p>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {!first ? <p className="sec-note fw-make-pad">{knit("아직 이 보드의 HEX 가 없습니다. 펌웨어 만들기를 마치면 이곳에 단계가 이어집니다.")}</p> : <div className="fw-make-pad fw-chain-list">
        <ChainRow c={first} open canSave={home.can.save_template} busy={busy} onSave={(c) => void save(c)} />
        {rest.length > 0 && <Disclosure className="side-part run-part" summary={<h3>{`이전 HEX ${rest.length}개`}</h3>}>
          {rest.map((c) => <ChainRow key={`${c.sha256}:${c.hex_id}`} c={c} open={false} canSave={home.can.save_template} busy={busy} onSave={(x) => void save(x)} />)}
        </Disclosure>}
      </div>}
      {home.templates.length > 0 && <Disclosure className="side-part run-part fw-make-pad" summary={<h3>{`검증 템플릿 ${home.templates.length}개`}</h3>}>
        <ul className="fw-tpls">{home.templates.map((t) => <TemplateRow key={t.id} t={t} canApply={home.can.apply_template} busy={busy} onApply={(x, b) => void apply(x, b)} />)}</ul>
      </Disclosure>}
      {applied && <div className="fw-make-pad" role="status">
        <p className="rig-care"><Word tone="warn" shape="warn" wrap>{`${applied.board} 에서 할 일`}</Word><span>{knit("템플릿은 구조만 옮겼습니다. 아래는 새 보드에서 다시 기록해야 합니다.")}</span></p>
        <ol className="fw-why">{applied.steps.map((s) => <li key={s}>{knit(s)}</li>)}</ol>
        {applied.skipped.length > 0 && <ul className="fw-why">{applied.skipped.map((s) => <li key={s.test_no}>{knit(`${s.test_no}: ${s.why}`)}</li>)}</ul>}
      </div>}
    </section>
  );
}
