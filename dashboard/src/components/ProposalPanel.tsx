// Platform 4.91.0 · 과제의 「검토할 제안」 (5.0 단위 08, ADR 093)
//  · 팀원이 보낸 제안을 받는 곳 · 현재 판 · 변경 전후 · 근거로 읽고, 검토 → 채택 → 반영(변경 번호) → 검증으로 옮긴다.
//  · 반영은 실제 변경 번호가 있어야 된다: 기준판 항목은 서버가 반영 직전에 그 칸을 다시 읽어 바꾸고, 다른 대상은 원래 도구에서 고친 변경 번호를 붙인다.
//  · 다른 사람이 먼저 고쳤으면 세 값(제안할 때 · 지금 팀 · 제안)을 보이고 아무것도 바꾸지 않는다. 늦게 누른 단추는 누가 먼저 했는지 알린다.
//  · 제안자의 개인방은 이 화면에 없다. 결과는 서버가 제안자의 회신함으로 보낸다.
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, fmtNear } from "../api/client";
import { proposalsApi, type ActBody, type ChangeCandidate, type Proposal, type ProposalAction, type ProposalConflict } from "../api/proposals";
import { ask, askValue } from "../lib/ask";
import { ACTION_ORDER, conflictsOf, PRIMARY, staleText, STATUS_TONE, valueText, writesDirectly } from "../lib/proposals";
import CopyBox from "./CopyBox";
import LoadState from "./LoadState";
import { SegChoice } from "./SegTabs";
import { Empty, Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const VIEWS = [{ id: "open", label: "열린 제안" }, { id: "applied", label: "반영 · 검증 대기" }, { id: "", label: "전체" }];
const SAID: Partial<Record<ProposalAction, string>> = {
  take: "검토를 맡았습니다.", ask: "보완을 요청했습니다.", resubmit: "보완한 사본을 보냈습니다.", adopt: "채택했습니다. 아직 반영 전입니다.",
  apply: "반영했습니다. 변경 번호가 제안자에게 회신됩니다.", verify: "검증 완료로 기록했습니다.", correct: "정정을 기록했습니다.",
  hold: "보류했습니다.", reopen: "다시 검토합니다.", reject: "반려했습니다.", withdraw: "철회했습니다.", merge: "다른 제안에 합쳤습니다.",
};

function Conflicts({ rows }: { rows: ProposalConflict[] }) {
  return <div className="prp-conflict" role="alert">
    <b>제안한 뒤 같은 칸을 다른 사람이 먼저 고쳤습니다. 아무것도 바꾸지 않았습니다.</b>
    <table className="prp-table"><thead><tr><th scope="col">칸</th><th scope="col">제안할 때</th><th scope="col">지금 팀 값</th><th scope="col">제안 값</th></tr></thead>
      <tbody>{rows.map((c) => <tr key={c.field}><th scope="row">{c.label}</th><td className="num">{valueText(c.base, c.unit)}</td>
        <td className="num">{valueText(c.current, c.unit)}</td><td className="num">{valueText(c.mine, c.unit)}</td></tr>)}</tbody></table>
    <p>지금 팀 값을 그대로 쓸지, 제안을 고쳐 다시 보낼지 정해 주세요. 원래 도구에서 고쳤다면 그 변경 번호를 붙여 반영할 수 있습니다.</p>
  </div>;
}

function LinkPicker({ projectId, p, onPick, onClose }: { projectId: string; p: Proposal; onPick: (id: number) => void; onClose: () => void }) {
  const [rows, setRows] = useState<ChangeCandidate[] | null>(null);
  const [err, setErr] = useState("");
  const [pick, setPick] = useState(0);
  const load = useCallback(() => proposalsApi.changeCandidates(projectId, p.id).then((r) => { setRows(r.changes); setErr(""); }, (e) => setErr((e as Error).message)), [projectId, p.id]);
  useEffect(() => { void load(); }, [load]);
  return <section className="prp-part" aria-label="변경 번호 붙이기">
    <div className="side-h"><h3>실제로 바뀐 변경 번호</h3></div>
    <p>채택한 뒤 이 과제에서 실제로 값을 바꾼 기록만 보입니다. 초안 · 열람 · 제안 기록은 반영 근거가 되지 않습니다.</p>
    {err && <p role="alert" className="rig-err">{err}</p>}
    {!rows ? <LoadState what="변경 이력을" lost={err} retry={load} rows={2} cols={[6, 16]} />
      : !rows.length ? <Empty compact>채택 뒤 이 과제에서 바뀐 기록이 아직 없습니다. 원래 도구에서 고친 뒤 다시 열어 주세요.</Empty>
      : <ul className="prp-list" role="radiogroup" aria-label="변경 번호">{rows.map((c) => <li key={c.change_id}>
          <label className="prp-pick"><input type="radio" name="prp-change" checked={pick === c.change_id} onChange={() => setPick(c.change_id)} />
            <span className="num">#{c.change_id}</span><span>{c.label} · {c.verb} · {c.title}</span><span className="prp-meta">{c.by} · {fmtNear(c.at)}</span></label></li>)}</ul>}
    <div className="prp-acts"><button type="button" className="btn-primary" disabled={!pick} onClick={() => onPick(pick)}>이 변경으로 반영</button>
      <button type="button" className="btn-quiet" onClick={onClose}>닫기</button></div>
  </section>;
}

function Detail({ projectId, p, busy, act, toast }: { projectId: string; p: Proposal; busy: boolean; toast: Toast;
  act: (p: Proposal, body: Omit<ActBody, "decision_no">) => Promise<boolean> }) {
  const [parts, setParts] = useState<string[]>([]);
  const [linking, setLinking] = useState<"" | "apply" | "correct">("");
  const [conflict, setConflict] = useState<ProposalConflict[]>([]);
  useEffect(() => { setParts(p.changes.map((c) => c.field)); setLinking(""); setConflict([]); }, [p.id, p.changes]);
  const can = new Set((p.actions ?? []).map((a) => a.action));
  const label = (a: ProposalAction) => p.actions?.find((x) => x.action === a)?.label ?? a;

  const run = async (a: ProposalAction) => {
    const facts: [string, string][] = [["제안", `${p.number} ${p.title}`], ["받는 곳", p.target.label]];
    if (a === "take" || a === "reopen" || a === "withdraw") {
      if (await ask({ title: `${p.number}을(를) ${label(a)}할까요?`, facts, ok: label(a), danger: a === "withdraw" })) await act(p, { action: a });
    } else if (a === "ask") {
      const q = await askValue({ title: "무엇을 보완하면 되나요?", body: "질문 하나와 필요한 근거를 적습니다. 제안자에게 그대로 회신됩니다.", facts, ok: "보완 요청",
        field: { label: "질문", placeholder: "예: 측면 여유 기준의 근거 도면이 필요합니다", problem: (v) => (v.trim() ? "" : "질문을 적어 주세요") } });
      if (q !== null) await act(p, { action: a, reason: q });
    } else if (a === "resubmit") {
      const t = await askValue({ title: "보완한 제안을 보낼까요?", body: p.question ? `받은 질문: ${p.question}` : "이전 사본은 그대로 남습니다.", facts, ok: "보내기",
        field: { label: "보완한 제안", value: p.proposed_text, problem: (v) => (v.trim() ? "" : "내용을 적어 주세요") } });
      if (t !== null) await act(p, { action: a, copy: { proposed: t } });
    } else if (a === "adopt") {
      if (p.changes.length && !parts.length) { toast("채택할 칸을 하나 이상 고르세요.", "err"); return; }
      const some = p.changes.length > 0 && parts.length < p.changes.length;
      const ok = await ask({ title: some ? `${parts.length}/${p.changes.length}칸만 채택할까요?` : `${p.number}을(를) 채택할까요?`, facts,
        body: "채택은 방향에 동의한다는 결정입니다. 값은 아직 바뀌지 않고, 반영과 검증이 따로 남습니다.", ok: "채택" });
      if (ok) await act(p, { action: a, parts: some ? parts : [] });
    } else if (a === "apply" || a === "correct") {
      if (a === "apply" && writesDirectly(p)) {
        const ok = await ask({ title: "기준판 작업안에 바로 반영할까요?", facts: [...facts, ["기준", `${p.target.board ?? ""} ${p.target.board_rev ?? ""}`.trim()]],
          body: "반영 직전에 그 칸의 지금 값을 다시 읽습니다. 제안한 뒤 다른 사람이 같은 칸을 고쳤으면 바꾸지 않고 세 값을 보여 드립니다.", ok: "반영" });
        if (!ok) return;
        try { await act(p, { action: a, mode: "write" }); }
        catch (e) { const c = e instanceof ApiError ? conflictsOf(e.detail) : []; if (c.length) setConflict(c); else throw e; }
      } else setLinking(a);
    } else if (a === "verify") {
      const v = await askValue({ title: "무엇을 확인했나요?", body: "확인 항목과 결과를 「항목: 결과」로 적습니다. 확인한 사람으로 기록됩니다.", facts, ok: "검증 완료",
        field: { label: "확인 항목: 결과", placeholder: "예: 측면 여유: 0.62 mm로 기준 0.50 mm 통과", problem: (x) => (x.includes(":") && x.split(":")[1].trim() ? "" : "「항목: 결과」로 적어 주세요") } });
      if (v !== null) { const [l, ...r] = v.split(":"); await act(p, { action: a, checks: [{ label: l.trim(), result: r.join(":").trim() }] }); }
    } else if (a === "hold") {
      const why = await askValue({ title: "왜 보류하나요?", facts, ok: "다음", field: { label: "사유", problem: (v) => (v.trim() ? "" : "사유를 적어 주세요") } });
      if (why === null) return;
      const when = await askValue({ title: "언제 다시 볼까요?", body: "재검토 조건이 제안자에게 같이 회신됩니다.", ok: "보류", field: { label: "재검토 조건", placeholder: "예: 시료 입고 뒤", problem: (v) => (v.trim() ? "" : "조건을 적어 주세요") } });
      if (when !== null) await act(p, { action: a, reason: why, recheck: when });
    } else if (a === "reject") {
      const why = await askValue({ title: `${p.number}을(를) 반려할까요?`, body: "사유가 제안자에게 그대로 회신됩니다.", facts, ok: "반려", danger: true,
        field: { label: "사유", problem: (v) => (v.trim() ? "" : "사유를 적어 주세요") } });
      if (why !== null) await act(p, { action: a, reason: why });
    } else if (a === "merge") {
      const into = await askValue({ title: "어느 제안에 합칠까요?", body: "원래 제안자는 기여자로 남고, 이후 결과도 함께 받습니다.", facts, ok: "합치기",
        field: { label: "합칠 제안 번호", placeholder: "예: PRP-3", problem: (v) => (/^PRP-\d+$/i.test(v.trim()) ? "" : "PRP-번호로 적어 주세요") } });
      if (into !== null) await act(p, { action: a, into: into.trim().toUpperCase() });
    }
  };

  const ordered = ACTION_ORDER.filter((a) => can.has(a));
  return <div className="prp-detail" aria-busy={busy || undefined}>
    <div className="prp-head"><span className="num">{p.number}</span><h3>{p.title}</h3><Word tone={STATUS_TONE[p.status]}>{p.status_label}</Word></div>
    <dl className="prp-facts">
      <div><dt>받는 곳</dt><dd>{p.target.label}{p.target.state === "approved" && <Word tone="warn" shape="warn">승인판 · 새 작업안 필요</Word>}</dd></div>
      {p.base.version != null && <div><dt>기준 판</dt><dd className="num">{p.target.board_rev} {p.base.state === "draft" ? "작업안" : "승인판"} v{p.base.version}</dd></div>}
      <div><dt>제안자</dt><dd>{p.contributors.map((c) => c.name).join(", ")} <span className="prp-meta">{p.source_label}</span></dd></div>
      {p.reviewer_name && <div><dt>검토자</dt><dd>{p.reviewer_name}</dd></div>}
    </dl>
    {p.current_text && <section className="prp-part"><div className="side-h"><h4>현재</h4></div><p className="prp-text">{p.current_text}</p></section>}
    <section className="prp-part"><div className="side-h"><h4>제안</h4>{p.copies.length > 1 && <span className="num">사본 {p.copies.length}</span>}</div><p className="prp-text">{p.proposed_text}</p>
      {p.basis && <p className="prp-meta">근거 · {p.basis}</p>}</section>
    {p.changes.length > 0 && <section className="prp-part"><div className="side-h"><h4>바꿀 값</h4></div>
      <table className="prp-table"><thead><tr>{can.has("adopt") && <th scope="col"><span className="sr-only">채택</span></th>}<th scope="col">칸</th><th scope="col">제안할 때</th><th scope="col">제안 값</th></tr></thead>
        <tbody>{p.changes.map((c) => <tr key={c.field}>
          {can.has("adopt") && <td><input type="checkbox" aria-label={`${c.label} 채택`} checked={parts.includes(c.field)}
            onChange={(e) => setParts((x) => (e.target.checked ? [...x, c.field] : x.filter((f) => f !== c.field)))} /></td>}
          <th scope="row">{c.label}{p.adopted.length > 0 && !p.adopted.includes(c.field) && <Word tone="muted">채택 안 함</Word>}</th>
          <td className="num">{valueText(c.before, c.unit)}</td><td className="num">{valueText(c.after, c.unit)}</td></tr>)}</tbody></table></section>}
    {p.copies.length > 1 && <details className="prp-part"><summary>이전 사본 {p.copies.length - 1}개</summary>
      <ol className="prp-list">{p.copies.slice(0, -1).map((c) => <li key={c.n}><span className="num">#{c.n}</span> {c.text}<span className="prp-meta">{c.by} · {fmtNear(c.at)}</span></li>)}</ol></details>}
    {p.question && p.status === "needs_info" && <p className="prp-note"><Word tone="warn" shape="warn">보완 요청</Word> {p.question}</p>}
    {p.reason && (p.status === "held" || p.status === "rejected") && <p className="prp-note">사유 · {p.reason}{p.recheck && <> · 재검토 조건 · {p.recheck}</>}</p>}
    {p.change.change_id && <p className="prp-note">변경 <span className="num">#{p.change.change_id}</span>{p.change.mode === "write"
      ? <> · {p.change.board} {p.change.board_rev} 작업안 <span className="num">v{p.change.version_before}→v{p.change.version_after}</span></> : <> · {p.change.title}</>}</p>}
    {p.checks.length > 0 && <ul className="prp-list">{p.checks.map((c, i) => <li key={i}>{c.label}: {c.result}<span className="prp-meta">{c.by}</span></li>)}</ul>}
    {conflict.length > 0 && <Conflicts rows={conflict} />}
    {linking && <LinkPicker projectId={projectId} p={p} onClose={() => setLinking("")} onPick={async (id) => { if (await act(p, { action: linking, change_id: id })) setLinking(""); }} />}
    {ordered.length > 0 && <div className="prp-acts">{ordered.map((a) => <button key={a} type="button" disabled={busy}
      className={PRIMARY.includes(a) && a === ordered.find((x) => PRIMARY.includes(x)) ? "btn-primary" : a === "reject" || a === "withdraw" ? "btn-quiet" : "btn-ghost"}
      onClick={() => void run(a).catch((e) => toast((e as Error).message, "err"))}>{label(a)}</button>)}</div>}
    {(p.events?.length ?? 0) > 0 && <section className="prp-part"><div className="side-h"><h4>이력</h4></div>
      <ol className="prp-log">{p.events!.map((e) => <li key={e.id}><div className="prp-log-h"><b>{e.action_label}</b>{e.stage_label && e.stage !== "decision" && <Word tone="muted">{e.stage_label}</Word>}
        <span className="prp-meta">{e.actor_name} · {fmtNear(e.at)}</span></div>
        {(e.change_id > 0 || e.stage === "verified") && <CopyBox text={e.cite} label="인용 문장을" toast={toast} />}</li>)}</ol></section>}
  </div>;
}

export default function ProposalPanel({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const [view, setView] = useState("open");
  const [rows, setRows] = useState<Proposal[] | null>(null);
  const [pick, setPick] = useState("");
  const [one, setOne] = useState<Proposal | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const asked = useRef(0);

  const load = useCallback(async () => {
    try { const r = await proposalsApi.list(projectId, view); setRows(r.proposals); setErr(""); } catch (e) { setErr((e as Error).message); }
  }, [projectId, view]);
  useEffect(() => { void load(); }, [load, tick]);
  const id = rows?.some((r) => r.id === pick) ? pick : rows?.[0]?.id ?? "";
  const loadOne = useCallback(async (pid: string) => {
    const n = ++asked.current;
    if (!pid) { setOne(null); return; }
    try { const p = await proposalsApi.one(projectId, pid); if (n === asked.current) setOne(p); } catch (e) { if (n === asked.current) setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void loadOne(id); }, [loadOne, id, tick]);

  const act = async (p: Proposal, body: Omit<ActBody, "decision_no">): Promise<boolean> => {
    setBusy(true);
    try {
      const next = await proposalsApi.act(projectId, p.id, { ...body, decision_no: p.decision_no });
      asked.current++; setOne(next); setErr(""); toast(SAID[body.action] ?? "기록했습니다.", "ok"); void load();
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        const late = staleText(e.detail);
        if (late) { toast(`이미 처리된 제안입니다. ${late}`, "info"); await loadOne(p.id); return false; }
        if (conflictsOf(e.detail).length) throw e;
      }
      setErr((e as Error).message);
      return false;
    } finally { setBusy(false); }
  };

  if (!rows) return <LoadState whole what="검토할 제안을" lost={err} retry={load} rows={4} cols={[4, 16, 6]} />;
  const shown = one?.id === id ? one : null;
  return <div className="rig">
    <section className="card" aria-label="검토할 제안">
      <div className="sec-h rig-top"><h2>검토할 제안</h2><span className="sec-n">{rows.length}</span>
        <SegChoice className="ml-2" size="sm" label="보기" value={view} onChange={setView} items={VIEWS} /></div>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {!rows.length ? <Empty art="artifacts" title={view === "open" ? "열린 제안이 없습니다" : "제안이 없습니다"}>
        개인방에서 「팀에 제안」으로 보낸 내용이 여기로 옵니다. 검토 · 채택 · 반영 · 검증 결과는 보낸 사람의 원래 방으로 회신됩니다.</Empty>
        : <div className="rig-body prp-body">
          <ul className="prp-rows" aria-label="제안 목록">{rows.map((r) => <li key={r.id}>
            <button type="button" className="prp-row" aria-current={r.id === id || undefined} onClick={() => setPick(r.id)}>
              <span className="prp-row-t"><span className="num">{r.number}</span> {r.title}</span>
              <span className="prp-row-d"><Word tone={STATUS_TONE[r.status]}>{r.status_label}</Word><span>{r.target.label}</span><span className="prp-meta">{fmtNear(r.updated_at)}</span></span>
            </button></li>)}</ul>
          <div className="rig-main">{shown ? <Detail projectId={projectId} p={shown} busy={busy} act={act} toast={toast} />
            : <LoadState what="제안 내용을" lost={err} retry={() => loadOne(id)} rows={4} cols={[10, 20]} />}</div>
        </div>}
    </section>
  </div>;
}
