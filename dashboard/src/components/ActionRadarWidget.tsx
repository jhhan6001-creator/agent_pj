// v0.6: 필요 미팅 & 이번 주 작은 마일스톤 보드
// 상단: 필요 미팅 카드 (AI 감지 안건 + 참석 직군 태그 + 핵심 쟁점 3줄)
// 하단: 작은 마일스톤 체크리스트 (D-day 배지, 직군 컬러 태그, 완료율 프로그레스 바)
import { useEffect, useState } from "react";
import { Check, Plus, X } from "lucide-react";
import { IconDue, IconMeeting } from "./icons/AxIcons";
import { api, dday, type Milestones, type MMItem, type Project } from "../api/client";
import { Card, Empty } from "./ui";
import { DisciplineBadge } from "./TeamPulseWidget";
import { AnimatedNumber } from "./motion";

const SOURCE: Record<string, string> = { ai_detected: "AI 감지", slack_extracted: "Slack", manual: "직접" };

export default function ActionRadarWidget({ projectId, projects, tick, toast }: {
  projectId: string; projects: Project[]; tick: number; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [scope, setScope] = useState<"project" | "all">("all");
  const [data, setData] = useState<Milestones | null>(null);
  const [err, setErr] = useState("");
  const [form, setForm] = useState<{ type: "milestone" | "meeting"; title: string; owner: string; due: string } | null>(null);
  const pid = scope === "project" ? projectId : "";

  const load = () => api.milestones(pid).then((d) => { setData(d); setErr(""); }).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, [pid, tick]); // eslint-disable-line react-hooks/exhaustive-deps

  const name = (id: string) => projects.find((p) => p.project_id === id)?.project_name ?? id;
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const save = async () => {
    if (!form?.title.trim()) return;
    await act(() => api.createItem({ item_type: form.type, title: form.title.trim(), project_id: projectId,
      owner_discipline: form.owner || undefined, due_date: form.due || undefined,
      attendees: form.type === "meeting" && form.owner ? [form.owner] : undefined } as any), "등록했습니다.");
    setForm(null);
  };
  const pct = data && data.progress.total ? Math.round((data.progress.done / data.progress.total) * 100) : 0;
  const manage = data?.can_manage;

  return (
    <Card title="필요 미팅 & 작은 마일스톤" icon={<IconMeeting className="h-4 w-4 text-danger" />}
      right={
        <div className="flex items-center gap-1 text-xs font-normal">
          {(["all", "project"] as const).map((s) => (
            <button key={s} onClick={() => setScope(s)} disabled={s === "project" && !projectId}
              className={`rounded px-2 py-0.5 ${scope === s ? "bg-surface-press text-fg-strong" : "text-fg-muted hover:bg-surface-subtle"}`}>
              {s === "all" ? "전체 과제" : "선택 과제"}
            </button>
          ))}
          {manage && <button className="btn-ghost ml-1 py-0.5 text-xs" disabled={!projectId}
            onClick={() => setForm({ type: "milestone", title: "", owner: "", due: "" })}><Plus className="h-3.5 w-3.5" />추가</button>}
        </div>
      }>
      {err ? <Empty>{err}</Empty> : !data ? <Empty>불러오는 중…</Empty> : (
        <div className="space-y-4 p-4">
          {form && (
            <div className="grid gap-2 rounded-lg border border-line-strong bg-canvas p-3 sm:grid-cols-[110px_1fr_100px_110px_auto]">
              <select className="input" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value as any })}>
                <option value="milestone">마일스톤</option><option value="meeting">필요 미팅</option>
              </select>
              <input className="input" autoFocus placeholder={form.type === "meeting" ? "예: 냉각 방식 Go/No-Go" : "예: Eval-Kit 발주"}
                value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} onKeyDown={(e) => e.key === "Enter" && save()} />
              <select className="input" value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })}>
                <option value="">직군</option><option value="planner">기획</option><option value="hw">회로</option>
                <option value="fw">펌웨어</option><option value="me">기구</option>
              </select>
              <input className="input" placeholder="12/15 또는 D-3" value={form.due} onChange={(e) => setForm({ ...form, due: e.target.value })} />
              <div className="flex gap-1">
                <button className="btn-primary" onClick={save}>저장</button>
                <button aria-label="입력 닫기" className="btn-ghost" onClick={() => setForm(null)}><X className="h-4 w-4" /></button>
              </div>
            </div>
          )}

          <section>
            <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-danger">필요 미팅 ({data.meetings.length})</h3>
            {data.meetings.length === 0 ? <div className="text-xs text-fg-muted">지금 필요한 미팅이 없습니다.</div> : (
              <div className="grid gap-2 md:grid-cols-2">
                {data.meetings.map((m, i) => (
                  <div key={m.id} className="rise rounded-lg border border-danger-icon/40 bg-danger-tint/20 p-3 transition-colors duration-tab hover:border-danger-icon/70"
                    style={{ animationDelay: `${i * 40}ms` }}>
                    <div className="flex items-start gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-semibold text-fg-strong">{m.title}</div>
                        <div className="text-xs text-fg-muted">{name(m.project_id)} · {SOURCE[m.source]}</div>
                      </div>
                      {manage && (
                        <div className="flex gap-1">
                          <button aria-label="완료" title="완료" className="text-fg-muted hover:text-ok" onClick={() => act(() => api.updateItem(m.id, { status: "done" }), "미팅 완료 처리")}><Check className="h-4 w-4" /></button>
                          <button aria-label="불필요" title="불필요" className="text-fg-muted hover:text-danger" onClick={() => act(() => api.updateItem(m.id, { status: "dismissed" }), "보관했습니다")}><X className="h-4 w-4" /></button>
                        </div>
                      )}
                    </div>
                    {m.attendees.length > 0 && <div className="mt-1.5 flex flex-wrap gap-1">{m.attendees.map((a) => <DisciplineBadge key={a} d={a} />)}</div>}
                    {m.agenda_or_notes && (
                      <ul className="mt-1.5 space-y-0.5 text-xs text-fg-secondary">
                        {m.agenda_or_notes.split("\n").filter(Boolean).slice(0, 3).map((l, i) => <li key={i} className="line-clamp-2">{l.replace(/^-\s*/, "• ")}</li>)}
                      </ul>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section>
            <h3 className="mb-2 flex items-center gap-2 text-xs font-semibold text-fg-secondary">
              작은 마일스톤 ({data.milestones.length})
              <span className="ml-auto flex items-center gap-2 font-normal text-fg-muted">
                완료 {data.progress.done}/{data.progress.total}
                <span className="meter w-28" data-level={pct >= 100 ? "over" : pct >= 80 ? "high" : undefined} role="progressbar" aria-label="작은 마일스톤 완료율" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
                  <i style={{ ["--meter" as string]: Math.min(1, pct / 100) }} />
                </span>
                <AnimatedNumber value={pct} className="mono w-9 text-right" />%
              </span>
            </h3>
            {data.milestones.length === 0 ? <div className="text-xs text-fg-muted">열린 마일스톤 없음</div> : (
              <ul className="divide-y divide-line rounded-lg border border-line">
                {data.milestones.map((m) => <MilestoneRow key={m.id} m={m} name={name(m.project_id)} manage={!!manage}
                  onDone={() => act(() => api.updateItem(m.id, { status: "done" }), `완료: ${m.title}`)} />)}
              </ul>
            )}
          </section>
        </div>
      )}
    </Card>
  );
}

function MilestoneRow({ m, name, manage, onDone }: { m: MMItem; name: string; manage: boolean; onDone: () => void }) {
  const d = dday(m.due_date);
  const tone = !d ? "text-fg-muted" : d.n < 0 ? "bg-danger-tint/60 text-danger" : d.n <= 2 ? "bg-warn-tint/60 text-warn" : "bg-surface-subtle text-fg-secondary";
  return (
    <li className="flex items-center gap-2 px-3 py-2 text-sm transition-colors duration-hover hover:bg-surface">
      <button disabled={!manage} onClick={onDone} title={manage ? "완료로 표시" : "팀장만 변경할 수 있습니다"}
        className="flex h-4 w-4 shrink-0 items-center justify-center rounded-md border border-line-strong transition-colors duration-hover hover:border-ok-icon hover:bg-ok-led/10 disabled:cursor-default disabled:hover:border-line-strong" />
      <span className="min-w-0 flex-1 truncate text-fg">{m.title}</span>
      <DisciplineBadge d={m.owner_discipline} />
      <span className="hidden text-xs text-fg-muted md:inline">{name}</span>
      {m.source !== "manual" && <span className="text-xs text-fg-muted">{SOURCE[m.source]}</span>}
      {d ? <span className={`flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-semibold ${tone}`}><IconDue className="h-3 w-3" />{d.label}</span>
        : <span className="text-xs text-fg-muted">마감 없음</span>}
    </li>
  );
}
