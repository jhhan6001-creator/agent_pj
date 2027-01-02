// Engine 4.17.0 · AI 관측(통합 실행계획안 03장 · AI-01, ADR 069): 같은 입력의 답변 · 처리 시간 · 호출을 나란히 본다
//  · 「비교 실행」은 코파일럿과 같은 경로로 한 번 답하고, 그 실행만 질문 · 답변 글을 남긴다(이 과제를 볼 수 있는 사람에게 보임).
//  · 과제 담당이 답변을 읽고 맞음 · 틀림을 고르면, 그 건수로 결과당 토큰을 낸다. 판정 전 실행은 셈에 넣지 않는다.
//  · 일반 요청은 글 없이 의도 · 경로 · 근거 범위 · 호출 · 시간만 보인다. 토큰 수는 「API 비용 · 토큰 보기」 권한이 있을 때만.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, fmtNear, type AiCase, type AiObserveHome, type AiRequest } from "../api/client";
import { attemptText, caseTitle, kindText, msText, overText, perResultText, scopeText, statusState, timesText, tokenText } from "../lib/aiObserve";
import LoadState from "./LoadState";
import { PersonTag } from "./People";
import { Empty, Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

function RunRow({ r, open, onOpen }: { r: AiRequest; open: boolean; onOpen: () => void }) {
  const st = statusState(r), over = overText(r);
  return (
    <tr aria-selected={open}>
      <td className="td"><button type="button" className="base-open" aria-expanded={open} onClick={onOpen}>{attemptText(r.attempt)}</button>
        <small className="num">{fmtNear(r.created_at)}</small></td>
      <td className="td num" data-label="첫 내용">{msText(r.first_ms) || "없음"}</td>
      <td className="td num" data-label="끝까지">{msText(r.total_ms) || "진행 중"}</td>
      <td className="td" data-label="호출">{tokenText(r.tokens)}{over && <small>{over}</small>}</td>
      <td className="td" data-label="상태"><Word {...st}>{st.text}</Word>{r.verdict_label && <small>판정 {r.verdict_label}</small>}</td>
    </tr>
  );
}

function RunDetail({ r, canJudge, busy, onJudge }: { r: AiRequest; canJudge: boolean; busy: boolean; onJudge: (v: "" | "pass" | "fail") => void }) {
  return (
    <div className="aio-detail">
      <p className="aio-answer">{r.answer_text || "남긴 답변 글이 없습니다."}</p>
      <dl className="facts aio-facts">
        <div><dt>근거 범위</dt><dd>{scopeText(r.scope)}</dd></div>
        {r.model_path && <div><dt>모델 경로</dt><dd>{r.model_path}</dd></div>}
        {r.tools.length > 0 && <div><dt>도구</dt><dd>{r.tools.join(", ")}</dd></div>}
        <div><dt>실행</dt><dd><PersonTag email={r.actor} /> · {r.surface_label}</dd></div>
        {r.verdict && <div><dt>판정</dt><dd>{r.verdict_label}{r.verdict_note && ` · ${r.verdict_note}`} · <PersonTag email={r.verdict_by} /></dd></div>}
      </dl>
      {canJudge && r.answer_text && <div className="base-act aio-act">
        <p>답변이 요청의 대상 · 판본 · 행동 · 근거에 모두 맞으면 맞음입니다. 맞음 건수가 결과당 토큰의 분모가 됩니다.</p>
        <button type="button" className={r.verdict === "pass" ? "btn-ghost" : "btn-primary"} disabled={busy || r.verdict === "pass"} onClick={() => onJudge("pass")}>맞음</button>
        <button type="button" className="btn-ghost" disabled={busy || r.verdict === "fail"} onClick={() => onJudge("fail")}>틀림</button>
        {r.verdict && <button type="button" className="btn-quiet" disabled={busy} onClick={() => onJudge("")}>판정 취소</button>}
      </div>}
    </div>
  );
}

function CaseCard({ c, home, busy, onAgain, onJudge }: {
  c: AiCase; home: AiObserveHome; busy: boolean; onAgain: () => void; onJudge: (r: AiRequest, v: "" | "pass" | "fail") => void;
}) {
  const [pick, setPick] = useState<string>("");
  const cur = c.runs.find((r) => r.id === pick);
  return (
    <section className="card" aria-label={caseTitle(c)}>
      <div className="sec-h"><h2>{caseTitle(c)}</h2><span className="sec-n num">{c.n}회</span>
        <div className="sec-acts"><button type="button" className="btn-ghost" disabled={busy || !c.input_text} onClick={onAgain}>같은 입력으로 다시</button></div></div>
      <div className="base-top"><h3>{kindText(c)}</h3>
        <p>끝까지 {timesText(c.total_ms)} · 첫 내용 {timesText(c.first_ms)}</p>
        <p>{perResultText(c.per_result)}</p>
        {c.label && <p className="aio-q">{c.input_text}</p>}</div>
      <div className="m-table-wrap"><table className="m-cards m-pack rig-table aio-table"><caption className="sr-only">{caseTitle(c)} 실행별 결과</caption>
        <thead><tr>{["실행", "첫 내용", "끝까지", "호출", "상태"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
        <tbody>{c.runs.map((r) => <RunRow key={r.id} r={r} open={pick === r.id} onOpen={() => setPick(pick === r.id ? "" : r.id)} />)}</tbody></table></div>
      {cur && <RunDetail r={cur} canJudge={home.access.judge} busy={busy} onJudge={(v) => onJudge(cur, v)} />}
      {c.total_ms.n > 1 && c.total_ms.p95 === null && <p className="sec-note aio-pad">95 백분위는 같은 입력이 {home.p95_min}회 이상 쌓이면 보입니다.</p>}
    </section>
  );
}

export default function AiObservePanel({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const [home, setHome] = useState<AiObserveHome | null>(null);
  const [text, setText] = useState("");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const asked = useRef(0);
  const load = useCallback(async () => {
    const n = ++asked.current;
    try { const h = await api.aiObserve(projectId); if (n === asked.current) { setHome(h); setErr(""); } } catch (e) { if (n === asked.current) setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);

  if (!home) return <LoadState whole what="AI 관측 기록을" lost={err} retry={load} rows={4} cols={[6, 6, 6, 12, 6]} />;

  const run = async (message: string, name: string) => {
    if (!message.trim()) { setErr("비교할 질문을 적어 주세요."); return; }
    setBusy(true); setErr("");
    try {
      const r = await api.runAiCompare(projectId, message.trim(), name.trim());
      toast(`답변을 받았습니다. 끝까지 ${msText(r.total_ms) || "기록 없음"}`, "ok");
      setText(""); setLabel(""); await load();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const judge = async (r: AiRequest, v: "" | "pass" | "fail") => {
    setBusy(true);
    try { await api.judgeAiRun(projectId, r.id, v); toast(v ? `${v === "pass" ? "맞음" : "틀림"}으로 판정했습니다.` : "판정을 취소했습니다.", "ok"); await load(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="rig">
      <section className="card" aria-label="AI 관측">
        <div className="sec-h"><h2>AI 관측</h2><span className="sec-n num">{home.recent.length}</span></div>
        {err && <p role="alert" className="rig-err">{err}</p>}
        <div className="aio-form">
          <label className="block"><span className="label">비교할 질문<span>코파일럿과 같은 경로로 한 번 답합니다</span></span>
            <textarea className="input h-20" maxLength={2000} value={text} disabled={busy} onChange={(e) => setText(e.target.value)}
              placeholder="예: 이거 좀 더 길게 켜고, 보고에도 넣어 줘." /></label>
          <label className="block"><span className="label">이름<span>선택</span></span>
            <input className="input" maxLength={40} value={label} disabled={busy} onChange={(e) => setLabel(e.target.value)} placeholder="예: LED 점등 시간 질문" /></label>
          <div className="aio-go"><p className="sec-note">이 실행의 질문과 답변은 이 과제를 볼 수 있는 사람에게 보입니다. 일반 코파일럿 요청은 글을 남기지 않습니다.</p>
            <button type="button" className="btn-primary" disabled={busy || !text.trim()} onClick={() => void run(text, label)}>{busy ? "답변을 기다리는 중" : "비교 실행"}</button></div>
        </div>
        <p className="sec-note aio-pad">전체 비교 실행 · {perResultText(home.summary)}</p>
      </section>

      {home.cases.length === 0
        ? <section className="card"><Empty art="flow" compact title="아직 비교 실행이 없습니다">같은 질문을 두 번 이상 실행하면 답변 · 처리 시간 · 호출 수를 나란히 봅니다.</Empty></section>
        : home.cases.map((c) => <CaseCard key={c.fp} c={c} home={home} busy={busy} onAgain={() => void run(c.input_text, c.label)} onJudge={(r, v) => void judge(r, v)} />)}

      {home.routes.length > 0 && <section className="card" aria-label="처리 경로별 요약">
        <div className="sec-h"><h2>처리 경로별 요약</h2><span className="sec-n num">최근 {home.days}일</span></div>
        <div className="m-table-wrap"><table className="m-cards m-pack rig-table aio-table"><caption className="sr-only">처리 경로별 요청 · 호출 · 시간</caption>
          <thead><tr>{["경로", "요청", "모델 호출", "예산 초과", "끝까지"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
          <tbody>{home.routes.map((r) => <tr key={r.route}>
            <td className="td">{r.label}<small>{r.budget.calls === null ? "기본 예산 없음" : `기본 호출 ${r.budget.calls}회 · 보정 ${r.budget.extra ?? 0}회`}</small></td>
            <td className="td num" data-label="요청">{r.n}건{r.failed > 0 && <small>실패 {r.failed}건</small>}</td>
            <td className="td num" data-label="모델 호출">{r.model_calls}회{r.evidence_median !== undefined && r.evidence_median !== null && <small>근거 중앙값 {r.evidence_median.toLocaleString("ko-KR")} 토큰</small>}</td>
            <td className="td num" data-label="예산 초과">{r.over}건</td>
            <td className="td" data-label="끝까지">{timesText(r.total_ms)}</td></tr>)}</tbody></table></div>
      </section>}

      {home.recent.length > 0 && <section className="card" aria-label="최근 요청">
        <div className="sec-h"><h2>최근 요청</h2><span className="sec-n num">{home.recent.length}</span></div>
        <p className="sec-note aio-pad">요청 글은 남기지 않습니다. 무엇을 하려는 요청이었는지와 보낸 근거의 범위 · 호출 · 시간만 보입니다.</p>
        <div className="m-table-wrap"><table className="m-cards m-pack rig-table aio-table"><caption className="sr-only">최근 AI 요청</caption>
          <thead><tr>{["요청", "근거 범위", "호출", "끝까지", "상태"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
          <tbody>{home.recent.map((r) => { const st = statusState(r), over = overText(r); return <tr key={r.id}>
            <td className="td">{kindText(r)}<small>{r.surface_label} · <span className="num">{fmtNear(r.created_at)}</span>{r.actor && <> · <PersonTag email={r.actor} /></>}</small></td>
            <td className="td" data-label="근거 범위">{scopeText(r.scope)}</td>
            <td className="td" data-label="호출">{tokenText(r.tokens)}{over && <small>{over}</small>}</td>
            <td className="td num" data-label="끝까지">{msText(r.total_ms) || "진행 중"}</td>
            <td className="td" data-label="상태"><Word {...st}>{st.text}</Word></td></tr>; })}</tbody></table></div>
      </section>}
    </div>
  );
}
