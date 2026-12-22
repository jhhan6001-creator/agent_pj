// v0.6: 필요 미팅 & 이번 주 작은 마일스톤 보드
// 상단: 필요 미팅 (AI 감지 안건 + 참석 직군 + 핵심 쟁점 3줄)
// 하단: 작은 마일스톤 체크리스트 (마감 · 직군 · 완료율)
// 4.29.0 (ADR 049): 붉은 카드 대신 줄로 놓고 선으로만 나눈다. 색은 기한이 지났거나 가까운 날짜 글자에만 쓴다.
import { useEffect, useState } from "react";
import { Check, Plus, X } from "lucide-react";
import { IconDue, IconMeeting } from "./icons/AxIcons";
import { api, dday, type Milestones, type MMItem, type Project } from "../api/client";
import { Card, Empty } from "./ui";
import { DisciplineBadge } from "./TeamPulseWidget";
import { SegTabs } from "./SegTabs";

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
    <Card title="필요 미팅 & 작은 마일스톤"
      right={projectId ? (
        <div className="flex items-center gap-2 font-normal">
          <SegTabs size="sm" label="볼 과제" value={scope} onChange={setScope} items={[{ id: "all", label: "전체 과제" }, { id: "project", label: "선택 과제" }]} />
          {manage && <button className="btn-ghost" onClick={() => setForm({ type: "milestone", title: "", owner: "", due: "" })}><Plus className="h-4 w-4" />추가</button>}
        </div>
      ) : undefined}>
      {err ? <Empty>{err}</Empty> : !data ? <Empty>불러오는 중입니다.</Empty> : (
        <div className="space-y-5 px-5 py-4">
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

          <section aria-labelledby="need-meet">
            <h3 id="need-meet" className="flex items-baseline gap-2 pb-1.5 text-t4 font-semibold text-fg-strong">필요 미팅<span className="sec-n num">{data.meetings.length}건</span></h3>
            {data.meetings.length === 0 ? <p className="border-t border-line py-3 text-sm text-fg-muted">지금 필요한 미팅이 없습니다.</p> : (
              <ul className="divide-y divide-line border-t border-line">
                {data.meetings.map((m) => (
                  <li key={m.id} className="flex items-start gap-3 py-3">
                    <IconMeeting className="mt-0.5 text-fg-muted" />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-t4 font-medium text-fg-strong">{m.title}{m.attendees.map((a) => <DisciplineBadge key={a} d={a} />)}</div>
                      <div className="text-sm text-fg-muted">{name(m.project_id)} · {SOURCE[m.source]}</div>
                      {m.agenda_or_notes && (
                        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-sm text-fg-secondary">
                          {m.agenda_or_notes.split("\n").filter(Boolean).slice(0, 3).map((l, i) => <li key={i}>{l.replace(/^-\s*/, "")}</li>)}
                        </ul>
                      )}
                    </div>
                    {manage && (
                      <div className="flex shrink-0 gap-1.5">
                        <button className="btn-ghost" onClick={() => act(() => api.updateItem(m.id, { status: "done" }), "미팅 완료 처리")}><Check className="h-4 w-4" />완료</button>
                        <button className="btn-quiet" onClick={() => act(() => api.updateItem(m.id, { status: "dismissed" }), "보관했습니다")}>필요 없음</button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="small-ms">
            <h3 id="small-ms" className="flex items-baseline gap-2 pb-1.5 text-t4 font-semibold text-fg-strong">작은 마일스톤
              {data.progress.total > 0 ? (
                <span className="sec-n num ml-auto inline-flex items-center gap-2.5">
                  <span className="meter w-28" role="progressbar" aria-label="작은 마일스톤 완료율" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><i style={{ ["--meter" as string]: Math.min(1, pct / 100) }} /></span>
                  {data.progress.total}건 중 {data.progress.done}건 완료
                </span>
              ) : <span className="sec-n num">0건</span>}
            </h3>
            {data.milestones.length === 0 ? <p className="border-t border-line py-3 text-sm text-fg-muted">열린 마일스톤이 없습니다.</p> : (
              <ul className="divide-y divide-line border-t border-line">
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
  const tone = !d || d.n > 2 ? "text-fg-muted" : d.n < 0 ? "font-semibold text-danger" : "font-semibold text-warn";
  return (
    <li className="flex min-h-[2.9333rem] items-center gap-3 py-1.5 text-sm">
      <button disabled={!manage} onClick={onDone} aria-label={`${m.title} 완료로 표시`} title={manage ? "완료로 표시" : "팀장만 변경할 수 있습니다"} className="tick-box"><Check className="h-3.5 w-3.5" aria-hidden /></button>
      <span className="min-w-0 flex-1 text-t4 text-fg">{m.title}</span>
      <DisciplineBadge d={m.owner_discipline} />
      <span className="max-w-[16rem] truncate text-fg-muted max-md:hidden" title={name}>{name}{m.source !== "manual" ? ` · ${SOURCE[m.source]}` : ""}</span>
      <span className={`num inline-flex w-20 shrink-0 items-center justify-end gap-1 ${tone}`}>{d ? <><IconDue className="h-4 w-4" />{d.label}</> : "마감 없음"}</span>
    </li>
  );
}
