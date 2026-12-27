// Platform 4.30.0 · 단계 하나의 자세한 내용 (ADR 050): 앞뒤 단계 → 지시 → 결과 → 기술 검토 → 기록.
//  PC 는 오른쪽 패널, 휴대폰은 단계 목록의 그 줄 아래에서 같은 내용을 연다. 엔진 내부 이름(작업 번호 · 영문 직군)은 적지 않는다.
import type { ReactNode } from "react";
import { fmtClock, type Pipeline } from "../../api/client";
import { stepText } from "../../lib/aiActivity";
import { figures } from "../../lib/library";
import { issueName, laneTime, modelName, runRows, stepState, type Lane, type RunRow, type RunStep } from "../../lib/runView";
import { spanText, tookText } from "../../lib/dates";
import { Ledger } from "../Gauges";
import { Disclosure } from "../motion";
import { ProviderMark } from "../ProviderMark";
import { Word } from "../ui";
import { laneSay } from "./RunLanes";

export const ModelTag = ({ model }: { model: string }) => (model ? <span className="flow-model"><ProviderMark provider={model} size={14} />{modelName(model)}</span> : null);

interface Issue { severity?: string; category?: string; description?: string; fix_instruction?: string }
const Part = ({ title, children }: { title: string; children: ReactNode }) => <section className="part"><h4 className="part-h">{title}</h4>{children}</section>;
const words = (t: unknown) => stepText(String(t ?? ""));

export default function StepDetail({ p, steps, step, lane, latest, onPick }: {
  p: Pipeline; steps: RunStep[]; step: RunStep; lane?: Lane; latest: boolean; /** 앞뒤 단계로 옮겨 간다 */ onPick: (id: string) => void;
}) {
  const rows = runRows(p, steps, latest);
  const mine = step.kind === "reviewer" ? [] : rows.filter((r) => r.step === step.id);
  const events = p.events.filter((e) => e.task_id === step.id);
  const sum = [...events].reverse().find((e) => e.data?.summary)?.data.summary;
  const reviews = events.filter((e) => e.agent_id === "reviewer");
  const found = [...events].reverse().find((e) => e.data?.evidence_verified != null)?.data;
  const metrics = figures(sum?.key_metrics).map((f) => ({ key: f.name, name: f.name, value: f.value }));
  if (found?.evidence_verified) metrics.push({ key: "근거 확인", name: "확인한 근거", value: `${found.evidence_verified}건` });
  const headline = words(sum?.headline) || (step.done ? step.note : "");
  const points = ((sum?.key_findings ?? []) as unknown[]).map(words).filter(Boolean), risks = ((sum?.open_risks ?? []) as unknown[]).map(words).filter(Boolean);
  const tasks = steps.filter((s) => s.kind === "agent");
  const to = (ids: string[]) => ids.map((id) => steps.find((s) => s.id === id)).filter((s): s is RunStep => !!s);
  const beside = [["앞 단계", to(step.before)], ["다음 단계", to(step.after)]] as const;

  return (
    <div className="flow-detail">
      {!step.done && step.note && step.kind === "agent" && step.state.tone !== "run" && <p className="flow-why" data-tone={step.state.tone}>{step.note}</p>}
      {step.raw && <Disclosure lazy className="flow-raw" summary="오류 원문"><p className="raw">{step.raw}</p></Disclosure>}
      {step.instruction && <Part title="지시"><p>{step.instruction}</p></Part>}
      {step.kind === "router" && (
        <Part title="나눈 작업">
          {step.note && <p className="part-note">{step.note}</p>}
          <ul className="flow-tasks">{tasks.map((t) => <li key={t.id}><button type="button" className="btn-quiet" onClick={() => onPick(t.id)}>{t.name}</button><span>{t.instruction}</span></li>)}</ul>
        </Part>
      )}
      {step.kind === "gate" && step.note && <Part title="승인할 내용"><p>{step.note}</p></Part>}
      {(headline || points.length > 0 || metrics.length > 0) && step.kind === "agent" && (
        <Part title="결과">
          {headline && <p className="flow-lead">{headline}</p>}
          {points.length > 0 && <ul className="flow-points">{points.map((t) => <li key={t}>{t}</li>)}</ul>}
          {metrics.length > 0 && <Ledger label={`${step.name} 결과 수치`} items={metrics} />}
          {risks.length > 0 && <><h5 className="flow-sub">남은 위험</h5><ul className="flow-points">{risks.map((t) => <li key={t}>{t}</li>)}</ul></>}
        </Part>
      )}
      {step.kind === "reviewer" && (
        <Part title="단계마다 받은 검토">
          <ul className="flow-tasks" data-wide>{tasks.map((t) => {
            const got = p.events.filter((e) => e.agent_id === "reviewer" && e.task_id === t.id), last = got[got.length - 1], fixes = got.filter((e) => e.status === "rejected").length;
            return (
              <li key={t.id}><button type="button" className="btn-quiet" onClick={() => onPick(t.id)}>{t.name}</button>
                <span>{last ? <>{verdict(last.status)}{fixes > 0 && last.status === "passed" && <small>보완 {fixes}번 뒤</small>}<ModelTag model={String(last.data?.reviewer_model ?? "")} /></> : t.reused ? "지난 결과 사용" : "아직 받지 않음"}</span></li>
            );
          })}</ul>
        </Part>
      )}
      {reviews.length > 0 && step.kind === "agent" && (
        <Part title="기술 검토">
          <ol className="flow-checks">{reviews.map((r) => (
            <li key={r.id}>
              <p className="flow-check-h">{verdict(r.status)}<ModelTag model={String(r.data?.reviewer_model ?? r.model ?? "")} /><time className="num">{fmtClock(r.created_at)}</time></p>
              {((r.data?.issues ?? []) as Issue[]).map((i, k) => {
                const [about, weight] = issueName(i);
                return (
                  <div key={k} className="flow-issue">
                    <p>{about}{weight && <small>{weight}</small>}</p>
                    <div><p>{words(i.description)}</p>{i.fix_instruction && <p>고칠 방법: {words(i.fix_instruction)}</p>}</div>
                  </div>
                );
              })}
              {((r.data?.advisory_notes ?? []) as string[]).map((n) => <p key={n} className="part-note">참고: {words(n)}</p>)}
            </li>
          ))}</ol>
        </Part>
      )}
      {beside.some(([, list]) => list.length > 0) && (
        <Part title="앞뒤 단계">
          <dl className="facts flow-beside">{beside.map(([name, list]) => list.length > 0 && (
            <div key={name}><dt>{name}</dt><dd>{list.map((s) => <button key={s.id} type="button" className="btn-quiet" onClick={() => onPick(s.id)}>{s.name}</button>)}</dd></div>
          ))}</dl>
        </Part>
      )}
      {mine.length > 0 && (
        <Part title="기록">
          {step.kind === "agent" && laneSay(lane) && <p className="part-note">{laneSay(lane)}</p>}
          <LogList rows={mine} />
        </Part>
      )}
    </div>
  );
}

const verdict = (status: string) => {
  if (status === "passed") return <Word tone="neutral">통과</Word>;
  const s = status === "rejected" ? { ...stepState(status), text: "보완 요청" } : stepState(status);
  return <Word tone={s.tone} shape={s.shape}>{s.text}</Word>;
};

/** 시각 · 한 일. 단계 이름은 이미 제목에 있으므로 적지 않는다 */
const LogList = ({ rows }: { rows: RunRow[] }) => (
  <ul className="flow-log">{rows.map((r) => (
    <li key={r.id}><time className="num">{fmtClock(r.at, true)}</time><Word tone={r.state.tone} shape={r.state.shape}>{r.state.text}</Word><span>{r.tokens > 0 && <span className="num">토큰 {r.tokens.toLocaleString("ko-KR")}</span>}</span></li>
  ))}</ul>
);

/** 실행 전체의 기록 표 */
export function RunLog({ rows }: { rows: RunRow[] }) {
  return (
    <div className="m-table-wrap"><table className="m-cards m-pack rig-table flow-table">
      <thead><tr className="thead-band"><th className="th">시각</th><th className="th">단계</th><th className="th">한 일</th><th className="th">AI 모델</th><th className="th th-num">토큰</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.id}>
          <td className="td num whitespace-nowrap" data-label="시각">{fmtClock(r.at, true)}</td>
          <td className="td whitespace-nowrap" data-label="단계" data-head><b>{r.name}</b></td>
          <td className="td" data-label="한 일" data-end><span className="flow-did"><Word tone={r.state.tone} shape={r.state.shape}>{r.state.text}</Word>{r.more && <span>{r.more}</span>}</span></td>
          <td className="td whitespace-nowrap" data-label="AI 모델">{r.model && <ModelTag model={r.model} />}</td>
          <td className="td td-num num" data-label="토큰" data-say={r.tokens > 0 || undefined}>{r.tokens > 0 ? r.tokens.toLocaleString("ko-KR") : ""}</td>
        </tr>
      ))}</tbody>
    </table></div>
  );
}

/** 걸린 시간을 글로. 지금 하는 단계는 초까지 움직이고, 하지 않은 단계는 비운다 */
export const stepTime = (lane?: Lane): string => {
  const t = laneTime(lane);
  return t < 1 ? "" : lane!.spans.some((s) => s.open) ? spanText(t) : tookText(t);
};
