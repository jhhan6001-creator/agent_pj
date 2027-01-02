// Platform 4.93.0 · 지식·기준 관리 › 「운영 전환 · 측정」 (5.0 단위 14, ADR 095)
//  - 기능마다 모두 사용 · 시범 명단만 · 쓰기 멈춤. 끄더라도 읽기 · 열기 · 중지는 그대로다(서버가 막고 보낸 내용을 돌려준다)
//  - 중지 징후를 알리면 그 징후의 경로만 꺼진다. 다시 켜는 것은 사람이 한다
//  - 측정은 팀 전체 건수만. 사람별 표 · 순위 · 수락률은 없다. 표본이 작으면 비율 대신 건수만
//  - 과제 열람 점검: 과제마다 지금 읽는 길로 열리는지(이전 과제 열람)
import { useState } from "react";
import { IconRefresh } from "./icons/AxIcons";
import { rolloutApi, type Ratio, type RolloutMetric, type RolloutState, type RolloutSwitch } from "../api/rollout";
import { fmtTime } from "../api/client";
import ActionButton from "./ActionButton";
import LoadState from "./LoadState";
import { SegChoice } from "./SegTabs";
import StatStrip from "./StatStrip";
import { Card, Word } from "./ui";
import { useArmed } from "../hooks/useArmed";
import useLoad from "../hooks/useLoad";
import { setRollout } from "../lib/rollout";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const STATE_TONE: Record<RolloutState, "accent" | "warn" | "danger"> = { on: "accent", pilot: "warn", off: "danger" };

function ratioText(r: Ratio, unit: string): string {
  if (!r.den) return "기록 없음";
  return r.rate == null ? `${r.num} / ${r.den}${unit}` : `${r.num} / ${r.den}${unit} (${Math.round(r.rate * 100)}%)`;
}

function metricText(m: RolloutMetric): string {
  if (m.status === "not_connected") return "연결 전";
  if (m.status === "not_computable") return "산출 불가";
  if (m.status === "error") return "읽지 못함";
  const v = m.value;
  if (v && typeof v === "object" && "den" in v) return ratioText(v as Ratio, m.unit);
  if (typeof v === "number") return `${v}${m.unit}`;
  if (m.key === "jobs_by_state") return `완료 ${v.done} · 진행 ${v.running} · 멈춤 ${v.stopped} · 실패 ${v.failed} · 끊김 ${v.interrupted}`;
  if (m.key === "edit_safety") return `보존한 초안 ${v.drafts_kept ?? "–"}건 · 유실 보고 ${v.loss_reports}건`;
  if (m.key === "per_result") return v.per_result == null ? "산출 불가" : `${v.per_result.toLocaleString()} 토큰 (맞음 ${v.passed}건)`;
  if (m.key === "latency") return `첫 응답 중앙값 ${v.first_ms.median ?? "–"}ms · 95% ${v.first_ms.p95 ?? "표본 부족"}`;
  if (m.key === "classic_ui") return `이전 화면 ${v.chose_classic}명`;
  const entries = Object.entries(v || {});
  return entries.length ? entries.map(([k, n]) => `${k} ${n}`).join(" · ") : "0건";
}

function SwitchRow({ s, labels, onSaved, toast }: { s: RolloutSwitch; labels: Record<RolloutState, string>; onSaved: () => void; toast: Toast }) {
  const [next, setNext] = useState<RolloutState>(s.state);
  const [reason, setReason] = useState("");
  const changed = next !== s.state;
  const save = async () => {
    try {
      await rolloutApi.setState(s.key, next, reason);
      toast(`${s.label}: ${labels[next]}`, "ok");
      setReason(""); onSaved();
      void rolloutApi.mine().then(setRollout).catch(() => undefined);
    } catch (e: any) { toast(e.message, "err"); }
  };
  return (
    <li className="space-y-2 py-3" data-rollout-switch={s.key}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <b className="text-t4 font-semibold text-fg-strong">{s.label}</b>
        <span className="text-t5 text-fg-muted">단위 {s.unit}</span>
        <Word tone={STATE_TONE[s.state]}>{s.state_label}</Word>
        {s.forced_by_env && <Word tone="danger">환경 변수로 꺼짐</Word>}
        <span className="ml-auto">
          <SegChoice size="sm" label={`${s.label} 상태`} value={next} onChange={setNext}
            items={(["on", "pilot", "off"] as RolloutState[]).map((k) => ({ id: k, label: labels[k], disabled: s.forced_by_env }))} />
        </span>
      </div>
      <p className="text-t4 text-fg-secondary break-keep">멈추면: {s.stops}. 그대로 되는 것: {s.keeps}.</p>
      {s.state !== "on" && s.reason && <p className="text-t4 text-fg-muted break-keep">이유: {s.reason}{s.changed_at && ` · ${fmtTime(s.changed_at)}`}</p>}
      {changed && (
        <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <input className="input min-w-0 flex-1" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)}
            placeholder={next === "on" ? "다시 켜는 이유(선택)" : "멈추거나 좁히는 이유(필수)"} aria-label={`${s.label} 바꾸는 이유`} />
          <button className="btn-primary" disabled={next !== "on" && !reason.trim()}>{labels[next]}(으)로 바꾸기</button>
          <button type="button" className="btn-quiet" onClick={() => { setNext(s.state); setReason(""); }}>취소</button>
        </form>
      )}
    </li>
  );
}

export default function RolloutAdmin({ toast }: { toast: Toast }) {
  const ov = useLoad(() => rolloutApi.overview(), []);
  const [days, setDays] = useState<"7" | "14" | "30">("14");
  const mx = useLoad(() => rolloutApi.metrics(Number(days)), [days]);
  const [auditOn, setAuditOn] = useState(false);
  const au = useLoad(() => (auditOn ? rolloutApi.audit() : Promise.resolve(null)), [auditOn]);
  const [pilotText, setPilotText] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const { armed, twice } = useArmed<string>();

  if (!ov.data) return <Card title="운영 전환 · 측정"><LoadState what="운영 전환 설정을" lost={ov.lost} retry={ov.load} rows={6} cols={[8, 14, 6]} /></Card>;
  const o = ov.data;
  const off = o.switches.filter((s) => s.state === "off").length;
  const pilot = o.switches.filter((s) => s.state === "pilot").length;
  const report = async (signal: string) => {
    try {
      const r = await rolloutApi.signal(signal, note);
      toast(r.turned_off.length ? `${r.label}: ${r.turned_off.length}개 경로를 멈췄습니다. ${r.first}` : `${r.label}: 이미 멈춘 경로입니다.`, "ok");
      setNote(""); await ov.load();
    } catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <div className="space-y-5" data-rollout-admin>
      <Card title="운영 전환" right={<ActionButton icon={<IconRefresh className="h-4 w-4" />} done="새로 읽음" onAction={ov.load}>다시 읽기</ActionButton>}>
        <StatStrip band label="운영 전환 현황" items={[
          { key: "on", label: "모두 사용", value: o.switches.length - off - pilot, unit: "개" },
          { key: "pilot", label: "시범 명단만", value: pilot, unit: "개", tone: pilot ? "warn" : undefined },
          { key: "off", label: "쓰기 멈춤", value: off, unit: "개", tone: off ? "danger" : undefined },
          { key: "people", label: "시범 명단", value: o.pilot.length, unit: "명" },
        ]} />
        <div className="px-5 pb-2 max-md:px-4">
          <p className="pt-3 text-t4 text-fg-muted break-keep">
            멈춘 기능은 서버가 새 쓰기만 받지 않고 보낸 내용을 그 사람 화면에 돌려줍니다. 읽기 · 열기 · 작업 중지와 이미 만든 5.0 자료는 그대로입니다.
            {o.env_off.length > 0 && ` 환경 변수(RDAX_ROLLOUT_OFF)로 꺼진 기능은 여기서 켤 수 없습니다.`}
          </p>
          <ul className="divide-y divide-line">
            {o.switches.map((s) => <SwitchRow key={`${s.key}:${s.state}:${s.changed_at}`} s={s} labels={o.state_labels} onSaved={ov.load} toast={toast} />)}
          </ul>
        </div>
      </Card>

      <Card title={<>시범 명단 <span className="sec-n num">{o.pilot.length}</span></>}>
        <div className="space-y-2 p-5 max-md:px-4">
          <p className="text-t4 text-fg-muted break-keep">「시범 명단만」인 기능은 이 명단의 계정에게만 열립니다(최대 {o.pilot_max}명). 한 줄에 메일 하나.</p>
          <textarea className="input min-h-[6rem] w-full font-mono text-t5" aria-label="시범 명단" value={pilotText ?? o.pilot.join("\n")}
            onChange={(e) => setPilotText(e.target.value)} />
          <ActionButton className="btn-primary" disabled={pilotText == null} done="저장함" onAction={async () => {
            try {
              await rolloutApi.setPilot((pilotText ?? "").split(/[\s,;]+/).filter(Boolean));
              setPilotText(null); await ov.load(); return true;
            } catch (e: any) { toast(e.message, "err"); return false; }
          }}>명단 저장</ActionButton>
        </div>
      </Card>

      <Card title="중지 징후 알리기">
        <div className="space-y-2 p-5 max-md:px-4">
          <p className="text-t4 text-fg-muted break-keep">재현한 징후를 고르면 그 징후의 경로만 멈춥니다(통합개발기준 2.13). 같은 단추를 한 번 더 눌러야 실행됩니다.</p>
          <input className="input w-full" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} placeholder="재현한 장면 한 줄(선택)" aria-label="징후 메모" />
          <ul className="divide-y divide-line">
            {o.signals.map((g) => (
              <li key={g.key} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
                <span className="min-w-0 flex-1 break-keep"><b className="font-semibold text-fg-strong">{g.label}</b>
                  <span className="block text-t5 text-fg-muted">멈출 경로: {g.switches.map((k) => o.switches.find((s) => s.key === k)?.label ?? k).join(" · ")}. 재개 기준: {g.resume}</span></span>
                <button type="button" className={armed === g.key ? "btn-primary" : "btn-ghost"} onClick={twice(g.key, () => report(g.key))}>
                  {armed === g.key ? "한 번 더 누르면 멈춤" : "징후 알리기"}</button>
              </li>
            ))}
          </ul>
          {o.events.length > 0 && (
            <details className="pt-2 text-t5 text-fg-secondary">
              <summary className="cursor-pointer text-fg-muted">최근 바꾼 기록 {o.events.length}건</summary>
              <ul className="mt-1 space-y-0.5">
                {o.events.map((e) => <li key={e.seq}><span className="num">{fmtTime(e.at)}</span> · {o.switches.find((s) => s.key === e.key)?.label ?? e.key}: {o.state_labels[e.before as RolloutState] ?? e.before} → {o.state_labels[e.after as RolloutState] ?? e.after}{e.source === "signal" ? " (징후)" : ""}{e.reason ? ` · ${e.reason}` : ""}</li>)}
              </ul>
            </details>
          )}
        </div>
      </Card>

      <Card title="전환 측정" right={<SegChoice size="sm" label="기간" value={days} onChange={setDays} items={[{ id: "7", label: "7일" }, { id: "14", label: "14일" }, { id: "30", label: "30일" }]} />}>
        {!mx.data ? <LoadState what="전환 측정을" lost={mx.lost} retry={mx.load} rows={6} cols={[8, 14]} /> : (
          <div className="space-y-3 p-5 max-md:px-4">
            <ul className="divide-y divide-line" data-rollout-metrics>
              {mx.data.metrics.map((m) => (
                <li key={m.key} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2">
                  <span className="w-44 shrink-0 font-semibold text-fg-strong max-md:w-full">{m.label}</span>
                  <span className={`num min-w-0 flex-1 ${m.status === "measured" ? "text-fg" : "text-fg-muted"}`}>{metricText(m)}</span>
                  {m.target && <span className="text-t5 text-fg-muted">목표 {m.target}</span>}
                  {m.note && <span className="w-full text-t5 text-fg-muted break-keep">{m.note}</span>}
                </li>
              ))}
            </ul>
            <p className={`text-t4 break-keep ${mx.data.policy.same ? "text-fg-muted" : "text-warn"}`}>
              추천 비교 고정값: 2·3위 교환 {mx.data.policy.actual.swap} · 탐색 {mx.data.policy.actual.explore}{mx.data.policy.warning ? ` — ${mx.data.policy.warning}` : " (고정값과 같음)"}
            </p>
            <p className="text-t4 text-fg-secondary break-keep">
              AX 평가 세트: {mx.data.eval.status === "linked"
                ? `${mx.data.eval.folder} · 장면 묶음 ${mx.data.eval.set_version} · ${Object.entries(mx.data.eval.stages ?? {}).map(([k, v]) => `${k} 조건 ${v.conditions.pass}/${v.conditions.total}`).join(" · ")}`
                : mx.data.eval.note}
            </p>
            <ul className="list-disc pl-5 text-t5 text-fg-muted">{mx.data.rules.map((r) => <li key={r}>{r}</li>)}</ul>
          </div>
        )}
      </Card>

      <Card title="이전 과제 열람 점검" right={<button type="button" className="btn-ghost" onClick={() => (auditOn ? void au.load() : setAuditOn(true))}>{auditOn ? "다시 점검" : "점검하기"}</button>}>
        <div className="p-5 max-md:px-4">
          {!auditOn ? <p className="text-t4 text-fg-muted break-keep">과제마다 지금 읽는 길로 열리는지, 승인 · 열린 승인 · Slack 연결 건수를 읽기만 해서 봅니다. 아무것도 고치지 않습니다.</p>
            : !au.data ? <LoadState what="과제 열람 점검을" lost={au.lost} retry={au.load} rows={3} cols={[10, 6]} />
              : (
                <div className="space-y-2" data-rollout-audit>
                  <p className="text-t4">과제 {au.data.summary.projects ?? 0}건 중 <b className="num">{au.data.summary.open ?? 0}</b>건이 열립니다.
                    {" "}승인 산출물 {au.data.summary.approved ?? 0}건 · 열린 승인 {au.data.summary.gates_open ?? 0}건 · Slack 연결 {au.data.summary.slack_linked ?? 0}건.</p>
                  {au.data.not_open.length > 0
                    ? <ul className="text-t5 text-danger">{au.data.not_open.map((p) => <li key={p.project_id} className="num">{p.project_id} · {p.error || "열리지 않음"}</li>)}</ul>
                    : <p className="text-t4 text-fg-muted">열리지 않는 과제가 없습니다.</p>}
                </div>
              )}
        </div>
      </Card>
    </div>
  );
}
