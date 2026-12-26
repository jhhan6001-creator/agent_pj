// v0.6: 필요 미팅과 작은 마일스톤 (팀 전체 현황)
//  4.30.0 (ADR 050): 위의 「AI 분석 작업 | 팀원 활동」과 같은 두 칸이다. 왼쪽은 열어야 할 미팅, 오른쪽은 끝낼 마일스톤
//   - 끝낸 줄은 그 자리에 남아 결과를 말한다. 잘못 눌렀으면 같은 줄에서 되돌린다(화면을 옮기면 사라진다)
//   - 색은 기한이 지났거나 오늘인 날짜 글자에만 쓴다. 담당은 사람으로, 없으면 직군으로 보인다
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Check, Plus } from "lucide-react";
import { api, dday, fmtDay, type Milestones, type MMItem, type Project } from "../api/client";
import { RoleTag } from "./Glyphs";
import { IconMeeting } from "./icons/AxIcons";
import { SkeletonRows } from "./motion";
import NewItemModal from "./NewItemModal";
import { PersonTag } from "./People";
import { ProjectTag } from "./ProjectThumb";
import { DueWord, Empty } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Settled = Record<string, "done" | "dismissed">;
const SOURCE: Partial<Record<MMItem["source"], string>> = { ai_detected: "AX가 찾음", slack_extracted: "Slack 대화에서 찾음" };
const FEW = 6;

/** 방금 끝낸 줄은 서버 목록에서 빠져도 제자리에 남긴다 */
const keep = (next: MMItem[], prev: MMItem[], settled: Settled) => {
  const out = next.slice();
  prev.forEach((m, i) => { if (settled[m.id] && !next.some((n) => n.id === m.id)) out.splice(Math.min(i, out.length), 0, m); });
  return out;
};

/** 미팅은 마감이 아니라 여는 날이다: 지났으면 「2일 지남」, 오늘이면 「오늘」, 아니면 날짜 */
function MeetDay({ due }: { due: string }) {
  const d = dday(due);
  return !d ? null : d.n < 0 ? <DueWord due={due} /> : <span className="num">{d.n === 0 ? "오늘" : fmtDay(due)}</span>;
}

/** 6줄까지 보이고 나머지는 눌러서 편다 */
function Part({ id, title, count, acts, rows, none }: { id: string; title: string; count: ReactNode; acts?: ReactNode; rows: ReactNode[]; none: string }) {
  const [all, setAll] = useState(false);
  return (
    <section className="panel overflow-hidden" aria-labelledby={id}>
      <header className="sec-h"><h2 id={id}>{title}</h2><span className="sec-n num">{count}</span>{acts && <div className="sec-acts">{acts}</div>}</header>
      {rows.length === 0 ? <p className="duty-none">{none}</p> : <ul className="duty">{all ? rows : rows.slice(0, FEW)}</ul>}
      {rows.length > FEW && <button type="button" className="btn-quiet duty-more" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "접기" : `나머지 ${rows.length - FEW}건 보기`}</button>}
    </section>
  );
}

export default function ActionRadarWidget({ projects, tick, toast }: { projects: Project[]; tick: number; toast: Toast }) {
  const [data, setData] = useState<Milestones | null>(null);
  const [err, setErr] = useState("");
  const [settled, setSettled] = useState<Settled>({});
  const [adding, setAdding] = useState(false);
  const now = useRef(settled);
  now.current = settled;

  const load = () => api.milestones("").then((d) => {
    setData((old) => ({ ...d, meetings: keep(d.meetings ?? [], old?.meetings ?? [], now.current), milestones: keep(d.milestones ?? [], old?.milestones ?? [], now.current) }));
    setErr("");
  }).catch((e) => setErr(e.message));
  useEffect(() => { void load(); }, [tick]); // eslint-disable-line react-hooks/exhaustive-deps

  /** 화면을 먼저 바꾸고, 저장하지 못하면 그 줄을 되돌린다 */
  const settle = async (m: MMItem, to: "done" | "dismissed" | "open") => {
    const before = settled[m.id];
    const put = (v?: "done" | "dismissed") => setSettled((s) => { const n = { ...s }; if (v) n[m.id] = v; else delete n[m.id]; return n; });
    put(to === "open" ? undefined : to);
    try { await api.updateItem(m.id, { status: to }); void load(); }
    catch (e: any) { put(before); toast(e.message, "err"); }
  };

  if (err && !data) return <section className="panel"><Empty art="offline" action={<button type="button" className="btn-ghost" onClick={() => void load()}>다시 불러오기</button>}>미팅과 마일스톤을 불러오지 못했습니다.</Empty></section>;
  if (!data) return <div className="panel overflow-hidden"><SkeletonRows rows={3} cols={[1.4, 16, 8]} /></div>;

  const manage = !!data.can_manage;
  const name = (id: string) => (id ? projects.find((p) => p.project_id === id)?.project_name ?? "과제" : "공통 일정");
  const open = data.meetings.filter((m) => !settled[m.id]).length;
  const { done = 0, total = 0 } = data.progress ?? {};
  const facts = (m: MMItem, extra?: ReactNode) => (
    <span className="duty-m">
      <ProjectTag id={m.project_id} name={name(m.project_id)} />
      {m.owner_email ? <PersonTag email={m.owner_email} /> : m.owner_discipline ? <RoleTag role={m.owner_discipline} /> : null}
      {extra}
      {SOURCE[m.source] && <span>{SOURCE[m.source]}</span>}
    </span>
  );

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <Part id="need-meet" title="필요 미팅" count={`${open}건`} none="지금 필요한 미팅이 없습니다."
        rows={data.meetings.map((m) => {
          const end = settled[m.id];
          const notes = (m.agenda_or_notes || "").split("\n").map((l) => l.replace(/^[-•·]\s*/, "").trim()).filter(Boolean).slice(0, 3);
          return (
            <li key={m.id} className="duty-row" data-done={end || undefined}>
              <IconMeeting size={20} />
              <div className="duty-t"><span className="duty-name">{m.title}</span>
                {facts(m, <>{(m.attendees ?? []).map((a) => <RoleTag key={a} role={a} />)}{m.due_date && !end && <MeetDay due={m.due_date} />}</>)}
                {notes.length > 0 && !end && <ul className="duty-notes">{notes.map((l, i) => <li key={i}>{l}</li>)}</ul>}
              </div>
              {end ? <span className="duty-end"><span role="status">{end === "done" ? "완료" : "필요 없음"}</span><button type="button" className="btn-quiet" onClick={() => void settle(m, "open")}>되돌리기</button></span>
                : manage && <span className="duty-end">
                  <button type="button" className="btn-ghost" onClick={() => void settle(m, "done")}><Check className="h-4 w-4" aria-hidden />완료</button>
                  <button type="button" className="btn-quiet" onClick={() => void settle(m, "dismissed")}>필요 없음</button>
                </span>}
            </li>
          );
        })} />

      <Part id="small-ms" title="작은 마일스톤" none="열린 마일스톤이 없습니다."
        count={total > 0 ? <span className="inline-flex items-center gap-2.5"><span className="meter w-20" role="progressbar" aria-label="작은 마일스톤 완료율" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}><i style={{ "--meter": Math.min(1, done / total) } as CSSProperties} /></span>{total}건 중 {done}건 완료</span> : "0건"}
        acts={manage && <button type="button" className="btn-quiet" onClick={() => setAdding(true)}><Plus className="h-4 w-4" aria-hidden />추가</button>}
        rows={data.milestones.map((m) => {
          const end = settled[m.id];
          return (
            <li key={m.id} data-done={end || undefined}>
              <label className="duty-row" title={manage ? undefined : "일정을 바꿀 권한이 없습니다"}>
                <input type="checkbox" checked={!!end} disabled={!manage} onChange={() => void settle(m, end ? "open" : "done")} />
                <span className="duty-t"><span className="duty-name">{m.title}</span>{facts(m)}</span>
                <span className="duty-end">{end ? "완료" : m.due_date ? <DueWord due={m.due_date} /> : "마감 없음"}</span>
              </label>
            </li>
          );
        })} />
      {adding && <NewItemModal date={new Date().toLocaleDateString("sv-SE")} pid="" projects={projects} toast={toast} onClose={() => setAdding(false)} onDone={() => { setAdding(false); void load(); }} />}
    </div>
  );
}
