// Engine 4.20.0 · 핀표 · 조건표로 펌웨어 만들기 (계획안 05장 3 · 4절, FW-03, ADR 073)
//  · 회로 담당은 보드 핀표에서 입력 · 출력을 고르고 시간만 적는다. 코드는 검증된 기본 모듈이고, 조건표는 설정 표 하나가 된다.
//  · 정하지 않은 동작은 질문으로 묻고, 표로 표현할 수 없는 동작은 만들지 않는다.
//  · 실행 종료 · 필수 시험 · HEX 검사 · 기록 후보 · 실물 동작은 서로 대신하지 않는다. 실물 동작은 늘 「미확인」이다.
import { useCallback, useEffect, useState } from "react";
import { Loader2, Plus, Trash2 } from "lucide-react";
import { ApiError, api, fmtNear, type FwAction, type FwAfter, type FwDraft, type FwMakeHome, type FwMakeRun, type FwRule, type FwRun, type FwSpec, type FwSpecCheck } from "../../api/client";
import { say, type State } from "../../lib/bench";
import { draftLines, timelineText } from "../../lib/fwChain";
import { knit } from "../../lib/text";
import { IconBuild, IconDownload, IconUpload } from "../icons/AxIcons";
import { LoadFail } from "../LoadState";
import { Disclosure } from "../motion";
import { PersonTag } from "../People";
import { Word } from "../ui";
import { RunTrail } from "./FwResult";
import FwTimingPreview from "./FwTimingPreview";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const EMPTY: FwSpec = { debounce_ms: 30, rules: [] };
const blank = (n: number): FwRule => ({ id: `R${String(n).padStart(2, "0")}`, input: "", output: "", action: "pulse", hold_ms: 1000, on_ms: null, after: "", note: "" });
const message = (e: unknown) => {
  const d = e instanceof ApiError ? e.detail : null;
  return d && typeof d === "object" ? String(d.message ?? (e as Error).message) : (e as Error).message;
};

function verdicts(m?: FwMakeRun): { name: string; state: State; note?: string }[] {
  const r = m?.result, t = r?.tests, h = r?.hex, w = r?.write;
  const run: State = !m ? say.rest("만들기 전") : m.status === "running" ? say.live("만드는 중") : m.status === "done" ? say.plain("끝남") : say.care("이어서 할 일 있음");
  const tests: State = !t ? say.rest("하지 않음") : t.status === "passed" ? say.plain(`${t.passed}/${t.total} 통과`) : t.status === "tool_required" ? say.care("컴파일러 없음") : say.stop(`${(t.total ?? 0) - (t.passed ?? 0)}건 실패`);
  const hex: State = !h ? say.rest("하지 않음") : h.ok ? say.plain("통과") : say.stop("불일치");
  const write: State = !w || m?.status !== "done" ? say.rest("판정 전") : w.ok ? say.plain("올릴 수 있음") : say.rest("참고용");
  return [{ name: "실행", state: run }, { name: "필수 시험", state: tests }, { name: "HEX 검사", state: hex }, { name: "기록 후보", state: write },
    { name: "실물 동작", state: say.rest("미확인"), note: "보드 기록 뒤 사람이 적습니다" }];
}

export default function FwMake({ projectId, board, tick, toast }: { projectId: string; board: string; tick: number; toast: Toast }) {
  const [home, setHome] = useState<FwMakeHome | null>(null);
  const [spec, setSpec] = useState<FwSpec>(EMPTY);
  const [check, setCheck] = useState<FwSpecCheck | null>(null);
  const [template, setTemplate] = useState("");
  const [live, setLive] = useState<FwMakeRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [dirty, setDirty] = useState(false);
  const [wish, setWish] = useState("");
  const [draft, setDraft] = useState<FwDraft | null>(null);

  const load = useCallback(async () => {
    try {
      const h = await api.fwMakeHome(projectId, board);
      setHome(h); setErr("");
      if (!dirty) { setSpec(h.spec?.spec ?? { ...EMPTY, rules: [blank(1)] }); setCheck(h.check); }
      setTemplate((t) => t || (h.templates.find((x) => x.usable && x.startup === "vendor")?.id ?? ""));
    } catch (e) { setErr(message(e)); }
  }, [projectId, board, dirty]);
  useEffect(() => { void load(); }, [load, tick]);

  const latest = live ?? home?.makes[0];
  const going = latest?.status === "running" ? latest.id : "";
  useEffect(() => {
    if (!going) return;
    let on = true, timer = 0;
    const poll = () => api.fwMake(projectId, going).then((m) => {
      if (!on) return;
      setLive(m);
      if (m.status === "running") timer = window.setTimeout(poll, 1200); else void load();
    }).catch((e) => { if (on) setErr(message(e)); });
    timer = window.setTimeout(poll, 500);
    return () => { on = false; window.clearTimeout(timer); };
  }, [projectId, going, load]);

  if (!home) return err ? <section className="card" aria-label="펌웨어 만들기"><LoadFail retry={load}>{err}</LoadFail></section> : null;

  const inputs = home.signals.filter((s) => s.function === "gpio_in" || s.function === "exti"), outputs = home.signals.filter((s) => s.function === "gpio_out");
  const setRule = (i: number, patch: Partial<FwRule>) => { setSpec({ ...spec, rules: spec.rules.map((r, n) => (n === i ? { ...r, ...patch } : r)) }); setDirty(true); };
  const answer = (rule: string, field: string, value: string) => {
    const i = spec.rules.findIndex((r) => r.id === rule);
    if (i >= 0) setRule(i, { [field]: value } as Partial<FwRule>);
    setCheck(check && { ...check, questions: check.questions.filter((q) => !(q.rule === rule && q.field === field)) });
  };
  const toTable = async () => {
    if (busy || !wish.trim()) return;
    setBusy(true); setErr("");
    try {
      const d = await api.fwDraft(projectId, board, wish);
      setDraft(d);
      if (d.spec.rules.length) { setSpec(d.spec); setDirty(true); } // 초안은 저장 전이다. 새로고침으로 덮지 않는다
    } catch (e) { setErr(message(e)); } finally { setBusy(false); }
  };
  const make = async () => {
    if (busy) return;
    setBusy(true); setErr("");
    try {
      const saved = await api.saveFwSpec(projectId, board, spec);
      setSpec(saved.spec.spec); setCheck(saved.check); setDirty(false);
      if (!saved.check.ready) { toast(`조건표 ${saved.spec.seq}판을 저장했습니다. 정할 칸이 남아 있습니다.`, "info"); await load(); return; }
      const r = await api.startFwMake(projectId, board, saved.spec.id, template);
      setLive(r.make);
      toast(r.reused ? "같은 조건표 · 보드 · 도구로 이미 만든 결과를 엽니다." : "펌웨어를 만들기 시작했습니다.", "ok");
      await load();
    } catch (e) { setErr(message(e)); } finally { setBusy(false); }
  };
  const offer = async (m: FwMakeRun) => {
    if (busy) return;
    setBusy(true);
    try { const r = await api.offerFwMake(projectId, m.id); toast(r.duplicate ? "이미 기록 후보에 있는 HEX입니다." : "기록 후보로 올렸습니다. 보드 기록에서 팀장이 승인합니다.", "ok"); }
    catch (e) { toast(message(e), "err"); } finally { setBusy(false); }
  };

  const res = latest?.result, tests = res?.tests?.tests ?? [], failed = tests.filter((t) => t.status === "failed");
  const questions = dirty ? [] : check?.questions ?? [];
  const usable = home.templates.filter((t) => t.usable);
  return (
    <section className="card" aria-label="펌웨어 만들기">
      <div className="sec-h"><h2>펌웨어 만들기</h2>{home.spec && <span className="sec-n num">조건표 {home.spec.seq}판</span>}</div>
      <p className="sec-note fw-make-pad">{knit("보드 핀표의 입력과 출력을 골라 규칙을 적으면, 검증된 기본 모듈로 HEX와 시험표를 만듭니다. 소스는 고치지 않습니다.")}</p>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {!inputs.length || !outputs.length ? <p className="rig-care"><span>{knit("보드 설정의 핀 연결표에 디지털 입력과 디지털 출력이 하나씩 있어야 규칙을 만들 수 있습니다.")}</span></p> : <>
        <div className="fw-make-pad fw-wish">
          <label><span className="label">하고 싶은 동작</span>
            <textarea className="input" rows={2} maxLength={1000} value={wish} onChange={(e) => setWish(e.target.value)}
              placeholder="예: KEY1을 1초 누르면 LED1을 3초 켜고, 계속 누르면 한 번만 동작" /></label>
          <div className="fw-make-row"><button type="button" className="btn-ghost" disabled={busy || !wish.trim()} onClick={() => void toTable()}>조건표 초안으로 옮기기</button>
            <small>{knit("정해진 낱말로만 읽고 AI 를 부르지 않습니다. 읽은 칸을 표에서 확인한 뒤 만드세요.")}</small></div>
          {draft && (() => { const d = draftLines(draft); return <div className="fw-draft" role="status">
            {d.read.length > 0 && <><h3>글에서 읽은 칸</h3><ul className="fw-why">{d.read.map((x) => <li key={x}>{knit(x)}</li>)}</ul></>}
            {d.assumed.length > 0 && <><h3>가정한 칸</h3><ul className="fw-why">{d.assumed.map((x) => <li key={x}>{knit(x)}</li>)}</ul></>}
            {draft.questions.length > 0 && <><h3>정할 칸</h3><ul className="fw-why">{draft.questions.map((q) => <li key={`${q.rule}:${q.field}`}>{knit(q.ask)}</li>)}</ul></>}
            {d.outside.length > 0 && <p className="rig-care"><Word tone="warn" shape="warn" wrap>별도 구현 검토</Word><span>{knit(d.outside.join(" "))}</span></p>}
            {draft.timeline.filter((t) => t.edges?.length).map((t) => <p key={t.rule} className="sec-note num">{knit(`${timelineText(t)}. ${t.basis}`)}</p>)}
          </div>; })()}
        </div>
        <div className="m-table-wrap fw-make-pad"><table className="pin-form fw-rules">
          <caption className="sr-only">조건표</caption>
          <thead><tr>{["규칙", "입력", "누름 시간 (ms)", "출력", "동작", "켜 둘 시간 (ms)", "계속 누르면"].map((h) => <th key={h}>{h}</th>)}<th><span className="sr-only">빼기</span></th></tr></thead>
          <tbody>{spec.rules.map((r, i) => (
            <tr key={i}>
              <td data-label="규칙"><b className="num">{r.id}</b></td>
              <td data-label="입력"><select className="input" aria-label={`${r.id} 입력`} value={r.input} onChange={(e) => setRule(i, { input: e.target.value })}>
                <option value="">골라 주세요</option>{inputs.map((s) => <option key={s.signal_id} value={s.signal_id}>{`${s.signal_id} · ${s.pin}`}</option>)}</select></td>
              <td data-label="누름 시간"><input className="input num" inputMode="numeric" aria-label={`${r.id} 누름 시간`} value={r.hold_ms} onChange={(e) => setRule(i, { hold_ms: Number(e.target.value.replace(/\D/g, "")) || 0 })} /></td>
              <td data-label="출력"><select className="input" aria-label={`${r.id} 출력`} value={r.output} onChange={(e) => setRule(i, { output: e.target.value })}>
                <option value="">골라 주세요</option>{outputs.map((s) => <option key={s.signal_id} value={s.signal_id}>{`${s.signal_id} · ${s.pin}`}</option>)}</select></td>
              <td data-label="동작"><select className="input" aria-label={`${r.id} 동작`} value={r.action} onChange={(e) => setRule(i, { action: e.target.value as FwAction })}>
                {(Object.keys(home.actions) as FwAction[]).map((a) => <option key={a} value={a}>{home.actions[a]}</option>)}</select></td>
              <td data-label="켜 둘 시간"><input className="input num" inputMode="numeric" aria-label={`${r.id} 켜 둘 시간`} disabled={r.action !== "pulse"} value={r.action === "pulse" ? r.on_ms ?? "" : ""}
                placeholder={r.action === "pulse" ? "3000" : "해당 없음"} onChange={(e) => setRule(i, { on_ms: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null })} /></td>
              <td data-label="계속 누르면"><select className="input" aria-label={`${r.id} 계속 누르면`} value={r.after} onChange={(e) => setRule(i, { after: e.target.value as FwAfter })}>
                <option value="">정하지 않음</option>{Object.entries(home.afters).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></td>
              <td data-out=""><button type="button" className="btn-quiet is-icon" aria-label={`${r.id} 빼기`} title="이 규칙 빼기" onClick={() => { setSpec({ ...spec, rules: spec.rules.filter((_, n) => n !== i) }); setDirty(true); }}><Trash2 className="h-4 w-4" strokeWidth={1.75} /></button></td>
            </tr>
          ))}</tbody>
        </table></div>
        <div className="fw-make-row fw-make-pad">
          {spec.rules.length < home.limits.rules && <button type="button" className="btn-quiet" onClick={() => { setSpec({ ...spec, rules: [...spec.rules, blank(spec.rules.length + 1)] }); setDirty(true); }}><Plus className="h-4 w-4" strokeWidth={1.75} />규칙 추가</button>}
          <label><span className="label">흔들림 인정 (ms)</span><input className="input num" inputMode="numeric" value={spec.debounce_ms} onChange={(e) => { setSpec({ ...spec, debounce_ms: Number(e.target.value.replace(/\D/g, "")) || 0 }); setDirty(true); }} /></label>
          <label><span className="label">보드 묶음 (시작 파일 · 클록)</span><select className="input" value={template} onChange={(e) => setTemplate(e.target.value)}>
            <option value="">없음 · 참고용 결과</option>{usable.map((t) => <option key={t.id} value={t.id}>{`${t.revision} · ${t.startup === "vendor" ? "제조사 시작 파일" : "시작 파일 없음"}`}</option>)}</select></label>
        </div>
        {spec.rules[0] && <FwTimingPreview rule={spec.rules[0]} debounceMs={spec.debounce_ms} actionLabel={home.actions[spec.rules[0].action]} />}
        {questions.length > 0 && <ul className="fw-asks fw-make-pad" aria-label="정할 칸">{questions.map((q) => (
          <li key={`${q.rule}:${q.field}`}><p>{knit(q.ask)}</p>{q.choices.length > 0 && <div className="fw-make-row">{q.choices.map((c) => <button key={c.value} type="button" className="btn-ghost" onClick={() => answer(q.rule, q.field, c.value)}>{c.label}</button>)}</div>}</li>
        ))}</ul>}
        {home.diff && !home.diff.first && home.diff.text && !dirty && <p className="rig-care"><Word tone="warn" shape="warn" wrap>{`${home.spec?.seq ?? ""}판에서 바뀐 점`}</Word><span>{knit(`${home.diff.text}. 실물에서 다시 볼 시험 ${home.diff.recheck.join(", ")}`)}</span></p>}
        <div className="goal-end fw-make-pad"><small>{knit("누르면 조건표를 새 판으로 저장하고 시험 · 빌드 · HEX 검사를 이어서 합니다. 같은 조건이면 이전 결과를 씁니다.")}</small>
          <button type="button" className="btn-primary" disabled={busy || !!going || !spec.rules.length} onClick={() => void make()}>
            {busy || going ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : <IconBuild className="h-4 w-4" />}펌웨어 만들기</button></div>
      </>}
      {latest && <div className="rig-body">
        <div className="rig-main">
          <ol className="fw-verdicts" aria-label="판정">{verdicts(latest).map((v) => <li key={v.name}><h3>{v.name}</h3><Word tone={v.state.tone}>{v.state.text}</Word>{v.note && <small>{v.note}</small>}</li>)}</ol>
          {res?.write && !res.write.ok && latest.status === "done" && <ul className="fw-why" aria-label="기록 후보가 아닌 이유">{res.write.why.map((w) => <li key={w}>{knit(w)}</li>)}</ul>}
          <div className="run-acts fw-make-pad"><div>
            {res?.hex?.ok && <a className="btn-ghost" href={api.fwMakeHexUrl(projectId, latest.id)}><IconDownload className="h-4 w-4" />HEX 내려받기</a>}
            {res?.bundle && <a className="btn-ghost" href={api.fwMakeBundleUrl(projectId, latest.id)} title={res.bundle.name}><IconDownload className="h-4 w-4" />결과 묶음</a>}
            {res?.write?.ok && <button type="button" className="btn-primary" disabled={busy} onClick={() => void offer(latest)}><IconUpload className="h-4 w-4" />기록 후보로 올리기</button>}
          </div></div>
          {failed.length > 0 && <section className="side-part run-part" aria-label="실패한 시험">
            <div className="side-h"><h3>실패한 시험</h3><span className="num">{failed.length}건</span></div>
            <ul className="run-fixes">{failed.map((t) => <li key={t.id}><b className="num">{`${t.id} ${t.name}`}</b><p>{knit(t.detail)}</p></li>)}</ul>
          </section>}
          {tests.length > 0 && <Disclosure className="side-part run-part" summary={<h3>{`필수 시험 ${tests.length}건`}</h3>}>
            <div className="m-table-wrap"><table className="m-cards m-pack rig-table">
              <caption className="sr-only">필수 시험</caption>
              <thead><tr>{["시험", "내용", "결과", "출력 바뀜"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
              <tbody>{tests.map((t) => <tr key={t.id}><td className="td num">{t.id}</td><td className="td" data-label="내용">{t.name}</td>
                <td className="td" data-label="결과">{t.status === "passed" ? "통과" : t.status === "skipped" ? "건너뜀" : <Word tone="danger">실패</Word>}</td>
                <td className="td" data-label="출력 바뀜">{knit(t.detail)}</td></tr>)}</tbody>
            </table></div>
          </Disclosure>}
          {res?.hex && <Disclosure className="side-part run-part" defaultOpen={!res.hex.ok} summary={<h3>HEX 검사표</h3>}>
            <dl className="facts">{res.hex.checks.map((c) => <div key={c.key}><dt>{c.label}</dt><dd>{c.ok ? knit(c.detail) : <Word tone="danger" wrap>{c.detail}</Word>}</dd></div>)}
              {res.hex.erase?.first && <div><dt>지우는 쪽</dt><dd className="num">{`${res.hex.erase.first} ~ ${res.hex.erase.last} · ${res.hex.pages}쪽`}</dd></div>}
              {res.hex.vs_previous?.changed_bytes !== undefined && <div><dt>앞 결과와 다른 곳</dt><dd className="num">{`${res.hex.vs_previous.changed_bytes.toLocaleString()} B · ${res.hex.vs_previous.changed_pages}쪽`}</dd></div>}
              <div><dt>파일 식별값</dt><dd className="num mono">{res.hex.sha256.slice(0, 16)}</dd></div></dl>
          </Disclosure>}
          {res?.target?.log_tail && <Disclosure className="side-part run-part run-log" defaultOpen summary={<h3>빌드 기록</h3>}><pre className="raw">{res.target.log_tail}</pre></Disclosure>}
        </div>
        <aside className="rig-side" aria-label="진행한 단계">
          <div className="side-part">
            <div className="side-h"><h3>진행한 단계</h3>{res?.spec_seq && <span className="num">{`조건표 ${res.spec_seq}판`}</span>}</div>
            <RunTrail run={latest as unknown as FwRun} />
            <p className="shelf-meta run-by"><PersonTag email={latest.started_by} /><span className="num">{fmtNear(latest.started_at)}</span></p>
          </div>
        </aside>
      </div>}
    </section>
  );
}
