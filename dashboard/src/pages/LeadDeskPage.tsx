// Platform 4.87.0 · 팀 운영(팀장 전용 결정 · 지원 · 근거) — RD-AX 5.0 단위 12, ADR 089
//  첫 5분에 얻을 답(설계안 9.1): 내가 결정하면 풀리는 일 → 여러 과제를 막는 공통 원인 → 마감 위험 → 자료 불충분.
//  팀원별 보기는 맡은 결과 · 확인된 결과 · 외부 의존 · 기여 근거 · 지원 약속만 보인다. 점수 · 순위 · 활동량 비교 · 제안 수락 성향은 없다.
//  개인방 · 개인 초안 · 활동 기록은 서버가 애초에 보내지 않는다.
import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { leadApi, type LeadItem, type LeadSupport, type MemberCard, type MemberEvidence, type MemberEvidencePage } from "../api/lead";
import ActionButton from "../components/ActionButton";
import LoadState from "../components/LoadState";
import StatStrip from "../components/StatStrip";
import { Fold } from "../components/motion";
import { Card, Empty, PageHeader, Word } from "../components/ui";
import useLoad from "../hooks/useLoad";
import { ask, askValue } from "../lib/ask";
import { newRequestId } from "../lib/requestNumber";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const clock = (iso: string) => (iso ? new Date(iso).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "");
const plusDays = (n: number) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);

export default function LeadDeskPage({ tick, toast }: { tick: number; toast: Toast }) {
  const brief = useLoad(() => leadApi.briefing(), [], tick);
  const members = useLoad(() => leadApi.members(), [], tick);
  const support = useLoad(() => leadApi.support(), [], tick);
  const reload = async () => { await Promise.all([brief.load(), members.load(), support.load()]); return true; };
  const b = brief.data;

  /** 지원 약속 남기기: 받는 사람에게는 요청 내용 · 근거 · 기한만 보인다(9.4 의 4). 같은 조작은 같은 번호로 한 건 */
  const promise = async (to: string, toName: string, kind: string, what: string, project_id = "", evidence: { key: string; label: string }[] = [], member = to) => {
    if (!to) { toast("담당자가 없는 일입니다. 먼저 담당자를 정해 주세요.", "info"); return false; }
    const due = plusDays(3);
    const text = await askValue({ title: "지원 약속을 남길까요?", ok: "약속 남기기", facts: [["받는 사람", toName || to], ["기한", due]],
      body: "받는 사람에게는 이 한 줄과 근거 · 기한만 보입니다. 답이 없으면 동의로 보지 않습니다.", field: { label: "무엇을 지원할지", value: what } });
    if (!text) return false;
    try {
      await leadApi.addSupport({ to_email: to, member_email: member, project_id, kind, what: text, due_date: due, evidence }, newRequestId());
      toast("지원 약속을 남겼습니다.", "ok"); await reload(); return true;
    } catch (e: any) { toast(e.message, "err"); return false; }
  };

  return (
    <div className="space-y-5">
      <PageHeader title="팀 운영" desc={b ? `자료 기준 ${clock(b.as_of)} · 볼 수 있는 과제 ${b.scope.projects}개 · ${b.period.start} ~ ${b.period.end}` : "팀장 전용 결정 · 지원 · 근거"}
        right={<ActionButton className="btn-quiet" done="갱신됨" onAction={reload}>새로 읽기</ActionButton>} />
      {!b ? <LoadState whole what="팀 운영 요약을" lost={brief.lost} retry={brief.load} rows={4} /> : <>
        <StatStrip label="팀 운영 요약" items={[
          { key: "d", label: b.counts.decisions.label, value: b.counts.decisions.value, unit: "건", title: b.counts.decisions.basis, tone: b.counts.decisions.value ? "warn" : undefined },
          { key: "s", label: b.counts.shared.label, value: b.counts.shared.value, unit: "건", title: b.counts.shared.basis },
          { key: "c", label: b.counts.conflicts.label, value: b.counts.conflicts.value, unit: "건", title: b.counts.conflicts.basis },
          { key: "w", label: b.counts.weekly.label, value: `${b.counts.weekly.value}/${b.counts.weekly.total ?? 0}`, title: b.counts.weekly.basis },
        ]} />
        <Basis counts={b.counts} note={b.scope.note} partial={b.partial} />
        <Card title="먼저 풀 일">
          {b.items.length === 0 ? <Empty art="done" compact>지금 결정하거나 지원할 일이 없습니다.</Empty> : (
            <ol className="divide-y divide-line">{b.items.map((it) => <BriefRow key={it.key} it={it} onPromise={promise} reload={reload} toast={toast} />)}</ol>)}
        </Card>
        {b.conflicts.length > 0 && (
          <Card title="일정 충돌">
            <ul className="divide-y divide-line px-5 max-md:px-4">{b.conflicts.map((c) => (
              <li key={c.email + c.date} className="py-3 text-sm"><b>{c.name}</b> · <span className="num">{c.date}</span> 마감 {c.items.length}건
                <span className="block text-fg-muted">{c.items.map((i) => `${i.project_name} ${i.title}`).join(" · ")}</span></li>))}</ul>
          </Card>)}
      </>}
      <Card title="팀원별 보기">
        {!members.data ? <LoadState what="팀원별 근거를" lost={members.lost} retry={members.load} rows={4} /> : <>
          <p className="measure px-5 pt-3 text-sm text-fg-muted max-md:px-4">{members.data.note} 최근 {members.data.recent_days}일.</p>
          {members.data.members.length === 0 ? <Empty art="team" compact>볼 수 있는 팀원이 없습니다.</Empty> : (
            <ul className="divide-y divide-line">{members.data.members.map((m) => <MemberRow key={m.email} m={m} onPromise={promise} toast={toast} />)}</ul>)}
        </>}
      </Card>
      <Card title="지원 약속">
        {!support.data ? <LoadState what="지원 약속을" lost={support.lost} retry={support.load} rows={2} />
          : support.data.items.length === 0 ? <Empty art="done" compact>진행 중인 지원 약속이 없습니다.</Empty>
          : <ul className="divide-y divide-line px-5 max-md:px-4">{support.data.items.map((s) => <SupportRow key={s.id} s={s} reload={reload} toast={toast} />)}</ul>}
      </Card>
    </div>
  );
}

/** 모든 집계는 분모 · 기간 · 빠진 조건을 열 수 있어야 한다(9.5) */
function Basis({ counts, note, partial }: { counts: Record<string, { label: string; basis: string }>; note: string; partial: string[] }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="text-sm">
      <button type="button" className="btn-quiet" aria-expanded={open} onClick={() => setOpen(!open)}>집계 기초 보기<ChevronDown className="h-4 w-4" aria-hidden /></button>
      {partial.length > 0 && <Word tone="warn" className="ml-2">일부 자료를 읽지 못했습니다: {partial.join(", ")}</Word>}
      <Fold open={open}><dl className="facts mt-2 px-1">{Object.values(counts).map((c) => <div key={c.label}><dt>{c.label}</dt><dd>{c.basis}</dd></div>)}
        <div><dt>범위</dt><dd>{note}</dd></div></dl></Fold>
    </div>
  );
}

function Evidence({ ev }: { ev: { key: string; label: string; project_name: string; at: string }[] }) {
  if (!ev.length) return null;
  return <p className="mt-1 text-xs text-fg-muted">근거 {ev.map((e) => [e.project_name, e.label, e.at && clock(e.at)].filter(Boolean).join(" · ")).join("  /  ")}</p>;
}

function BriefRow({ it, onPromise, reload, toast }: {
  it: LeadItem; reload: () => Promise<boolean>; toast: Toast;
  onPromise: (to: string, toName: string, kind: string, what: string, project_id?: string, evidence?: { key: string; label: string }[]) => Promise<boolean>;
}) {
  const ev = it.evidence.map((e) => ({ key: e.key, label: e.label }));
  const decide = async (decision: "accepted" | "rejected") => {
    const reason = await askValue({ title: decision === "accepted" ? "정정을 받아들일까요?" : "근거를 그대로 둘까요?", ok: decision === "accepted" ? "정정 반영" : "그대로 두기",
      body: "판단 사유는 당사자에게 그대로 보입니다. 받아들이면 다음 요약과 집계에서 그 근거가 빠지고, 요청 때의 근거판은 남습니다.", field: { label: "판단 사유" } });
    if (!reason) return false;
    try { await leadApi.decideCorrection(it.key.replace(/^correction:/, ""), decision, reason); toast("판단을 남겼습니다.", "ok"); await reload(); return true; }
    catch (e: any) { toast(e.message, "err"); return false; }
  };
  const agree = async () => {
    try { await leadApi.closeSupport(it.key.replace(/^support:/, ""), "agree_adjusted"); toast("제안한 기한으로 바꿨습니다.", "ok"); await reload(); return true; }
    catch (e: any) { toast(e.message, "err"); return false; }
  };
  const draftText = it.draft ? `${it.draft.title}\n받는 사람: ${it.draft.assignee_name || "담당 미지정"}\n기한: ${it.draft.due_date}\n근거: ${it.evidence.map((e) => e.label).join(", ")}` : "";
  return (
    <li className="px-5 py-3.5 max-md:px-4">
      <p className="flex flex-wrap items-center gap-2"><Word tone={it.section === "decision" ? "warn" : it.section === "thin" ? "muted" : "neutral"}>{it.section_label}</Word>
        <b className="text-fg-strong">{it.title}</b>{it.owner_name && <span className="text-sm text-fg-muted">담당 {it.owner_name}</span>}</p>
      <p className="text-sm">{it.why}</p>
      <Evidence ev={it.evidence} />
      <div className="mt-2 flex flex-wrap gap-2">
        {it.actions.includes("correction") && <>
          <ActionButton className="btn-ghost" done="반영함" onAction={() => decide("accepted")}>정정 반영</ActionButton>
          <ActionButton className="btn-quiet" done="유지함" onAction={() => decide("rejected")}>그대로 두기</ActionButton></>}
        {it.actions.includes("support_answer") && <ActionButton className="btn-ghost" done="바꿈" onAction={agree}>제안 기한 받아들이기</ActionButton>}
        {(it.actions.includes("collab") || it.actions.includes("confirm") || it.actions.includes("schedule")) && (
          <ActionButton className="btn-ghost" done="남김" onAction={() => onPromise(it.owner_email || it.draft?.assignee_email || "", it.owner_name || it.draft?.assignee_name || "",
            it.actions.includes("collab") ? "collab" : it.actions.includes("schedule") ? "schedule" : "confirm", it.draft?.title || it.title, it.project_id, ev)}>지원 약속 남기기</ActionButton>)}
        {it.draft && <button type="button" className="btn-quiet" onClick={() => void ask({ title: "협조 요청 초안", ok: "닫기",
          body: "보내지 않은 초안입니다. 받는 사람에게는 요청 내용 · 근거 · 기한만 보이도록 과제의 협조 요청에서 고쳐 보내세요.", field: { label: "초안", value: draftText, readOnly: true } })}>협조 요청 초안</button>}
        {it.project_id && <a className="btn-quiet" href={`#p/${encodeURIComponent(it.project_id)}`}>과제 열기</a>}
      </div>
    </li>
  );
}

const COLS: [keyof MemberCard, string][] = [["assigned", "맡은 결과"], ["confirmed", "확인된 결과"], ["external", "외부 의존"], ["contribution", "기여 근거"], ["support", "지원 약속"]];

function MemberRow({ m, onPromise, toast }: { m: MemberCard; toast: Toast;
  onPromise: (to: string, toName: string, kind: string, what: string, project_id?: string, evidence?: { key: string; label: string }[], member?: string) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState<MemberEvidencePage | null>(null);
  const [lost, setLost] = useState("");
  const loadEvidence = async () => { try { setPage(await leadApi.memberEvidence(m.email)); setLost(""); return true; } catch (e: any) { setLost(e.message); return false; } };
  const note = async (q = "") => {
    const body = await askValue({ title: `${m.name}님과 1:1에서 물을 것`, ok: "메모 남기기", body: "이 메모는 작성한 팀장에게만 보입니다. 팀에 공유하지 않습니다.", field: { label: "질문 · 메모", value: q } });
    if (!body) return false;
    try { await leadApi.addNote(m.email, body, newRequestId()); toast("1:1 메모를 남겼습니다.", "ok"); return true; } catch (e: any) { toast(e.message, "err"); return false; }
  };
  const toggle = () => { const next = !open; setOpen(next); if (next && !page) void loadEvidence(); };
  return (
    <li className="px-5 py-3 max-md:px-4">
      <button type="button" className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 text-left" aria-expanded={open} onClick={toggle}>
        <b className="text-fg-strong">{m.name}</b><span className="text-sm text-fg-muted">{m.discipline_label}</span>
        {m.thin_label ? <Word tone="muted">{m.thin_label}</Word> : COLS.map(([k, label]) => <span key={k} className="text-sm">{label} <span className="num">{(m[k] as unknown[]).length}</span></span>)}
        {m.weekly.owner && <Word tone={m.weekly.done ? "neutral" : "warn"}>주간보고 {m.weekly.done ? "제출" : `${m.weekly.submitted}/${m.weekly.items}`}</Word>}
        {m.correction_pending > 0 && <Word tone="warn">정정 요청 {m.correction_pending}</Word>}
        <ChevronDown className="ml-auto h-4 w-4" aria-hidden />
      </button>
      <Fold open={open} lazy>
        <div className="mt-2 grid gap-3 text-sm md:grid-cols-2">
          {COLS.filter(([k]) => k !== "support").map(([k, label]) => <EvList key={k} label={label} rows={m[k] as MemberEvidence[]} />)}
          <div><p className="label">지원 약속</p>{m.support.length ? <ul>{m.support.map((s) => <li key={s.id}>{s.kind_label} · {s.what} · <span className="text-fg-muted">{s.status_label}</span></li>)}</ul> : <p className="text-fg-muted">없음</p>}</div>
          <div><p className="label">1:1에서 확인할 점</p>{m.questions.length ? <ul>{m.questions.map((q) => <li key={q} className="flex items-start gap-2"><span className="flex-1">{q}</span>
            <button type="button" className="btn-quiet" onClick={() => void note(q)}>메모로</button></li>)}</ul> : <p className="text-fg-muted">없음</p>}</div>
        </div>
        {m.corrected > 0 && <p className="mt-2 text-xs text-fg-muted">당사자 정정으로 뺀 근거 {m.corrected}건</p>}
        <div className="mt-2 flex flex-wrap gap-2">
          <ActionButton className="btn-ghost" done="남김" onAction={() => onPromise(m.email, m.name, "support", "", "", [], m.email)}>지원 약속 남기기</ActionButton>
          <ActionButton className="btn-quiet" done="남김" onAction={() => note()}>1:1 질문 만들기</ActionButton>
        </div>
        {lost ? <p className="mt-2 text-sm text-danger">{lost}</p> : page && (
          <p className="mt-2 text-xs text-fg-muted">근거 {page.evidence.length}건 · 쓰지 않는 자료: {page.excluded_sources.join(", ")}
            {page.corrections.length > 0 && ` · 정정 이력 ${page.corrections.length}건 (${page.corrections.map((c) => `${c.status_label}: ${c.decision_reason || c.reason}`).join(" / ")})`}</p>)}
      </Fold>
    </li>
  );
}

function EvList({ label, rows }: { label: string; rows: MemberEvidence[] }) {
  return (
    <div><p className="label">{label}</p>
      {rows.length ? <ul>{rows.slice(0, 6).map((e) => <li key={e.key}>{e.project_name && <span className="text-fg-muted">{e.project_name} · </span>}{e.label}
        {e.due_date && <span className="num text-fg-muted"> · 기한 {e.due_date}</span>}</li>)}{rows.length > 6 && <li className="text-fg-muted">외 {rows.length - 6}건</li>}</ul>
        : <p className="text-fg-muted">확인할 자료 없음</p>}
    </div>
  );
}

function SupportRow({ s, reload, toast }: { s: LeadSupport; reload: () => Promise<boolean>; toast: Toast }) {
  const close = async (status: "done" | "dropped") => {
    try { await leadApi.closeSupport(s.id, status); toast(status === "done" ? "해소를 확인했습니다." : "약속을 거뒀습니다.", "ok"); await reload(); return true; }
    catch (e: any) { toast(e.message, "err"); return false; }
  };
  return (
    <li className="flex flex-wrap items-center gap-2 py-3 text-sm">
      <span className="min-w-0 flex-1"><b>{s.kind_label}</b> · {s.what}<span className="block text-fg-muted">받는 사람 {s.to_email} · 기한 {s.due_date || "미정"}
        {s.status === "open" && ` · 답 기다림 ${s.waiting_days}일(답이 없으면 동의로 보지 않습니다)`}{s.status === "adjusted" && ` · 조율 제안 ${s.answer_due}`}</span></span>
      <Word tone={s.status === "adjusted" ? "warn" : "muted"}>{s.status_label}</Word>
      <ActionButton className="btn-ghost" done="확인함" onAction={() => close("done")}>해소 확인</ActionButton>
      <ActionButton className="btn-quiet" done="거둠" onAction={() => close("dropped")}>거두기</ActionButton>
    </li>
  );
}
