// 4.29.0 변경 이력 (ADR 049): 누가 · 언제 · 무엇을 어떻게 바꿨는지 한 가지 모양으로 보여 준다.
//  · 과제 하나(과제 화면의 「변경 이력」) · 팀 전체(HistoryPage) · 항목 하나(HistoryButton) 가 같은 목록을 쓴다
//  · 이력은 고치거나 지울 수 없다. 기록이 없던 때의 일은 짐작해 채우지 않고 「기록 없음」 으로 둔다
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { api, pickLabel, projectLabel, thumbUrl, type ChangePage, type ChangeQuery, type ChangeRow, type FieldChange, type TeamPerson } from "../api/client";
import { useProject, useProjects } from "../context/ProjectsContext";
import { useAccount } from "../hooks/useAccount";
import useLoad from "../hooks/useLoad";
import { whatText, whoText } from "../lib/changes";
import { tie } from "../lib/text";
import { clockOf, dateText, dayOf, dayText, whenText } from "../lib/when";
import FileImage from "./FileImage";
import { IconHistory, IconImage, IconNext } from "./icons/AxIcons";
import LoadState, { LoadFail, NotFresh } from "./LoadState";
import { Disclosure } from "./motion";
import { ActorAvatar, AiAvatar, PersonAvatar } from "./People";
import { ProjectThumb } from "./ProjectThumb";
import { SheetDialog, useSheet } from "./SheetDialog";
import { Empty, Word } from "./ui";

const FEW = 3;          // 처음에 보이는 바뀐 항목 수
const isLong = (text: string) => text.length > 220 || text.split("\n").length > 5; // 긴 글은 몇 줄만 먼저 보인다
const VIA_TEXT: Record<string, string> = { mobile: "휴대폰에서", slack: "Slack에서", mcp: "외부 AI 도구에서", pc: "내 PC 연결에서", cli: "서버 PC 명령창에서" };

/** 조건에 맞는 이력. 다시 불러와도 펼친 아래쪽은 그대로 두고 새 줄만 위에 얹는다 (한 번 적힌 줄은 바뀌지 않는다) */
function useChanges(query: ChangeQuery, tick: number) {
  const key = JSON.stringify(query);
  /** error: 첫 쪽을 읽지 못한 이유. cut: 그 아래를 더 읽지 못한 이유 */
  const [got, setGot] = useState<{ key: string; page: ChangePage | null; error: string; cut: string }>({ key: "", page: null, error: "", cut: "" });
  const [adding, setAdding] = useState(false);
  const seq = useRef(0);
  const load = useCallback(async () => {
    const mine = ++seq.current; // 늦게 온 옛 답이 새 답을 덮지 않게
    try {
      const first = await api.changes(JSON.parse(key));
      if (mine === seq.current) setGot((old) => {
        const seen = old.key === key ? old.page : null;
        const fresh = seen ? first.items.filter((r) => r.id > (seen.items[0]?.id ?? 0)) : [];
        const joined = seen && (fresh.length < first.items.length || !first.next);
        return { key, error: "", cut: "", page: joined ? { ...first, items: [...fresh, ...seen.items], next: seen.next } : first };
      });
    } catch (e) {
      if (mine === seq.current) setGot((old) => ({ key, cut: "", page: old.key === key ? old.page : null, error: (e as Error).message }));
    }
  }, [key]);
  useEffect(() => { void load(); return () => { seq.current++; }; }, [load, tick]);
  const page = got.key === key ? got.page : null;
  const more = async () => {
    if (!page?.next || adding) return;
    setAdding(true);
    try {
      const next = await api.changes({ ...query, before: page.next });
      setGot((old) => (old.key === key && old.page ? { ...old, cut: "", page: { ...old.page, items: [...old.page.items, ...next.items], next: next.next } } : old));
    } catch (e) { setGot((old) => (old.key === key ? { ...old, cut: (e as Error).message } : old)); }
    setAdding(false);
  };
  return { page, error: got.key === key ? got.error : "", cut: got.key === key ? got.cut : "", more, adding, load };
}

const shown = (kind: FieldChange["kind"], v: string) => (kind === "date" ? dateText(v) : kind === "time" && dayOf(v) ? `${dateText(dayOf(v))} ${clockOf(v)}` : v);

/** 긴 글: 지운 말은 줄을 긋고 새로 쓴 말은 옅은 바탕을 깐다. 새로 쓰거나 지운 글은 표시 없이 통째로 보인다 */
function LongText({ c, full }: { c: FieldChange; full: boolean }) {
  const box = full ? "block whitespace-pre-wrap break-words" : "line-clamp-4 break-words";
  if (!c.pieces) return c.after ? <span className={box}>{c.after}</span> : <del className={`${box} text-fg-muted decoration-line-control`}>{c.before}</del>;
  return (
    <span className={box}>
      {c.pieces.map(([kind, text], i) => kind === "same" ? <span key={i}>{text}</span>
        : kind === "del" ? <del key={i} className="text-fg-muted decoration-line-control">{text}</del>
          : <ins key={i} className="bg-accent-soft font-medium text-fg-strong no-underline">{text}</ins>)}
      {c.pieces.every(([kind]) => kind === "same") && <span className="text-fg-muted"> (띄어쓰기 · 줄바꿈만 바뀜)</span>}
    </span>
  );
}

function Picture({ id, sha }: { id: string; sha: string }) {
  return sha ? <FileImage src={thumbUrl(id, sha, "s")} alt="" loading="lazy" className="h-14 w-14 rounded-lg border border-line object-cover" lost={<span className="grid h-14 w-14 place-items-center rounded-lg border border-line text-fg-subtle" title="그림을 불러오지 못했습니다"><IconImage className="h-5 w-5" aria-hidden /></span>} />
    : <span className="grid h-14 w-14 place-items-center rounded-lg border border-dashed border-line-control text-aux text-fg-muted">기본</span>;
}

function Change({ c, row, full }: { c: FieldChange; row: ChangeRow; full: boolean }) {
  const before = tie(shown(c.kind, c.before)), after = tie(shown(c.kind, c.after));
  const whole = c.kind === "date" || c.kind === "time" ? "whitespace-nowrap" : ""; // 날짜 하나가 두 줄로 갈라지지 않게
  const arrow = <IconNext className="mx-1.5 inline h-3.5 w-3.5 shrink-0 align-[-0.15em] text-fg-subtle" aria-label="에서" />;
  return (
    <div className="flex gap-2.5">
      <dt className="w-[5.2rem] shrink-0 break-keep text-fg-muted">{c.label}</dt>
      <dd className="min-w-0 flex-1 text-fg">
        {c.kind === "image" ? <span className="flex flex-wrap items-center gap-y-1.5">{row.action === "update" && <><Picture id={row.project_id} sha={c.before} />{arrow}</>}<Picture id={row.project_id} sha={row.action === "delete" ? c.before : c.after} /></span>
          : c.kind === "long" ? <LongText c={c} full={full} />
            : row.action !== "update" ? <span className="break-words">{after || before}</span>
              : <span className="break-words">{before ? <del className={`text-fg-muted decoration-line-control ${whole}`}>{before}</del> : <span className="text-fg-muted">없음</span>}
                {arrow}<span className={`font-medium text-fg-strong ${whole}`}>{after || "없음"}</span></span>}
      </dd>
    </div>
  );
}

function Row({ row: listed, withProject, onOpen }: { row: ChangeRow; withProject: boolean; onOpen?: (projectId: string) => void }) {
  const known = useProject(withProject ? listed.project_id : "");
  const [open, setOpen] = useState(false);
  const [whole, setWhole] = useState<ChangeRow | null>(null);
  const [short, setShort] = useState(false); // 줄여 받은 글의 나머지를 읽지 못했다
  const row = open && whole ? whole : listed;
  const { actor } = row;
  const text = (c: FieldChange) => (c.pieces ? c.pieces.map(([, t]) => t).join("") : c.before + c.after);
  const expandable = listed.cut || row.changes.length > FEW || isLong(row.summary) || row.changes.some((c) => c.kind === "long" && isLong(text(c)));
  const full = open || !expandable;
  const toggle = () => {
    setOpen(!open);
    if (!open && listed.cut && !whole) api.change(listed.id).then((r) => { setWhole(r); setShort(false); }).catch(() => setShort(true));
  };
  const where = [VIA_TEXT[row.via], row.auto && `${row.auto}에 따라 자동으로`].filter(Boolean).join(" · ");
  return (
    <li className="relative pb-5 pl-12 last:pb-1">
      <span className="absolute left-0 top-0"><ActorAvatar row={row} /></span>
      <div className="flex items-baseline gap-3">
        <p className="min-w-0 flex-1 break-keep text-t4 text-fg">
          <b className="font-semibold text-fg-strong" title={actor.email || undefined}>{whoText(row)}</b>
          {row.by_ai && actor.name && <span className="text-fg-muted"> 요청 {actor.name}</span>}
          <span className="mx-1.5 text-fg-subtle" aria-hidden="true">·</span>{whatText(row)}
        </p>
        <time dateTime={row.at} title={whenText(row.at)} className="num shrink-0 text-aux text-fg-muted">{clockOf(row.at)}</time>
      </div>
      {row.summary && <p className={`mt-1 break-words text-t4 text-fg-secondary ${full ? "whitespace-pre-wrap" : "line-clamp-3"}`}>“{row.summary}”</p>}
      {row.changes.length > 0 && (
        <dl className="mt-1 space-y-1 text-t4">{(open ? row.changes : row.changes.slice(0, FEW)).map((c, i) => <Change key={i} c={c} row={row} full={full} />)}</dl>
      )}
      {(expandable || where || known) && (
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-aux text-fg-muted">
          {known && (
            <button type="button" className="inline-flex min-h-6 min-w-0 items-center gap-1.5 rounded-md text-left text-fg-secondary hover:text-fg-strong" onClick={() => onOpen?.(known.project_id)}>
              <ProjectThumb id={known.project_id} size={20} /><span className="break-keep">{projectLabel(known)}</span>
            </button>
          )}
          {where && <span>{where}</span>}
          {open && short && !whole && <span role="alert"><Word tone="warn" shape="warn">나머지 글을 불러오지 못했습니다</Word></span>}
          {expandable && (
            <button type="button" aria-expanded={open} onClick={toggle} className="inline-flex items-center gap-1 rounded-md font-medium text-accent hover:text-accent-strong">
              {open ? "접기" : row.changes.length > FEW ? `모두 보기 (${row.changes.length})` : "전체 보기"}
              <ChevronDown className={`disclose-chevron h-3.5 w-3.5 ${open ? "rotate-180" : ""}`} aria-hidden="true" />
            </button>
          )}
        </div>
      )}
    </li>
  );
}

/** 날짜별로 묶은 이력 목록 */
export function ChangeList({ query, tick = 0, withProject = false, onOpen, onPage, end }: {
  query: ChangeQuery; tick?: number; /** 줄마다 과제 이름 (팀 전체) */ withProject?: boolean; onOpen?: (projectId: string) => void;
  /** 첫 쪽에 딸려 온 거르기 목록 */ onPage?: (page: ChangePage) => void; /** 끝까지 본 뒤 아래에 붙일 것 */ end?: ReactNode;
}) {
  const { page, error, cut, more, adding, load } = useChanges(query, tick);
  useEffect(() => { if (page?.people) onPage?.(page); }, [page, onPage]);
  if (!page) return <LoadState what="이력을" lost={error} retry={load} rows={5} cols={[2, 20, 3]} />;
  const days = new Map<string, ChangeRow[]>();
  for (const r of page.items) days.set(dayOf(r.at), [...(days.get(dayOf(r.at)) ?? []), r]);
  return (
    <div>
      {error && <p className="pb-3"><NotFresh lost={error} /></p>}
      {!days.size && <Empty art="track">아직 남은 기록이 없습니다. 이제부터 바뀌는 내용이 누가 바꿨는지와 함께 여기에 남습니다.</Empty>}
      {[...days].map(([day, rows]) => (
        <section key={day} aria-label={dayText(day)} className="mb-2">
          <h3 className="pb-3 pt-1 text-t4 font-semibold text-fg-strong">{dayText(day)}</h3>
          <ol className="change-line relative">{rows.map((r) => <Row key={r.id} row={r} withProject={withProject} onOpen={onOpen} />)}</ol>
        </section>
      ))}
      {cut && <LoadFail className="!border-0 !px-0">{cut}</LoadFail>}
      {page.next ? <button type="button" className="btn-ghost w-full justify-center" disabled={adding} onClick={more}>{adding ? "불러오는 중" : "이전 기록 더 보기"}</button> : end}
    </div>
  );
}

/** 사람 · 종류로 거르기 */
export function ChangeFilters({ page, actor, area, onActor, onArea, children }: {
  page: ChangePage | null; actor: string; area: string; onActor: (v: string) => void; onArea: (v: string) => void; children?: ReactNode;
}) {
  const me = useAccount();
  const people = [...(page?.people ?? [])].sort((a, b) => Number(b.email === me?.email) - Number(a.email === me?.email));
  const peopleOptions = people.map((p) => ({ ...p, value: p.email === me?.email ? "me" : p.email }));
  const known = actor === "" || actor === "ai" || peopleOptions.some((p) => p.value === actor);
  const chip = (on: boolean) => `inline-flex min-h-[2.2rem] shrink-0 items-center gap-1.5 rounded-full border py-0.5 pl-1.5 pr-3 text-t4 ${
    on ? "border-accent-line bg-accent-soft font-semibold text-accent-strong" : "border-line bg-surface text-fg-secondary hover:bg-surface-hover"}`;
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2.5">
      <div role="group" aria-label="사람으로 거르기" className="hidden max-w-full flex-wrap gap-1.5 md:flex">
        <button type="button" aria-pressed={!actor} className={`${chip(!actor)} pl-3`} onClick={() => onActor("")}>모든 사람</button>
        {peopleOptions.map(({ email, name, value }) => (
          <button key={email} type="button" title={email} aria-pressed={actor === value} className={chip(actor === value)} onClick={() => onActor(value)}>
            <PersonAvatar name={name} size={24} me={value === "me"} />{value === "me" ? "나" : name}
          </button>
        ))}
        <button type="button" aria-pressed={actor === "ai"} className={chip(actor === "ai")} onClick={() => onActor("ai")}><AiAvatar size={24} />AX가 바꾼 것</button>
      </div>
      <select className="input w-full min-h-[44px] md:hidden" aria-label="사람으로 거르기" value={actor} onChange={(e) => onActor(e.target.value)}>
        <option value="">모든 사람</option>
        {!known && <option value={actor}>{actor === "me" ? "나" : actor}</option>}
        {peopleOptions.map(({ email, name, value }) => <option key={email} value={value}>{value === "me" ? "나" : name}</option>)}
        <option value="ai">AX가 바꾼 것</option>
      </select>
      <div className="flex min-w-0 gap-2 max-md:w-full">
        <select className="input h-9 w-44 min-w-0 py-0 text-sm max-md:h-11 max-md:flex-1" aria-label="종류로 거르기" value={area} onChange={(e) => onArea(e.target.value)}>
          <option value="">모든 종류</option>
          {Object.entries(page?.areas ?? {}).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
        {children}
      </div>
    </div>
  );
}

/** 이력 기능 전에 남아 있던 활동 요약. 바뀐 값은 남아 있지 않다 */
function Earlier({ projectId }: { projectId: string }) {
  const { data, lost, load } = useLoad(() => api.earlierChanges(projectId), [projectId]);
  if (lost && !data) return <LoadFail className="mt-2 !px-0" word="이전 활동 기록을 불러오지 못했습니다" retry={load}>{lost}</LoadFail>;
  const rows = data?.items ?? [];
  if (!rows.length) return null;
  return (
    <Disclosure className="mt-2 border-t border-line pt-3 text-t4 text-fg-secondary" summary={`이전 활동 기록 ${rows.length}건`}>
      <p className="py-1 text-t4-sub text-fg-muted">변경 이력을 남기기 전의 활동 요약입니다. 바뀐 값은 남아 있지 않습니다.</p>
      <ul className="divide-y divide-line">
        {rows.map((r) => (
          <li key={r.id} className="flex items-baseline gap-3 py-1.5">
            <span className="w-24 shrink-0 truncate font-medium text-fg" title={r.email || undefined}>{r.name || "기록 없음"}</span>
            <span className="min-w-0 flex-1 break-words text-fg-secondary">{r.text}</span>
            <time dateTime={r.at} className="num shrink-0 text-aux text-fg-muted">{whenText(r.at)}</time>
          </li>
        ))}
      </ul>
    </Disclosure>
  );
}

/** 만든 사람 · 담당 · 마지막 수정 한 칸 */
function Who({ label, person, at, note }: { label: string; person?: TeamPerson | null; at?: string; note?: string }) {
  const me = useAccount();
  return (
    <div className="min-w-0 bg-surface px-4 py-3">
      <dt className="text-aux text-fg-muted">{label}</dt>
      <dd className="mt-1.5 flex min-w-0 items-center gap-2.5">
        {person?.name ? <>
          <PersonAvatar name={person.name} size={32} me={!!me?.email && person.email === me.email} />
          <span className="min-w-0"><span className="block truncate text-t4 font-semibold text-fg-strong" title={person.email || undefined}>{person.name}</span>
            {(at || note) && <span className="block break-keep text-aux text-fg-muted">{[at && whenText(at), note].filter(Boolean).join(" · ")}</span>}</span>
        </> : <span className="text-t4 text-fg-muted">{note || "기록 없음"}</span>}
      </dd>
    </div>
  );
}

/** 과제 화면의 「변경 이력」 */
export function ProjectHistory({ projectId, tick }: { projectId: string; tick: number }) {
  const project = useProject(projectId);
  const me = useAccount();
  const [actor, setActor] = useState(""), [area, setArea] = useState("");
  const [page, setPage] = useState<ChangePage | null>(null);
  const last = project?.last_change;
  return (
    <div className="space-y-4">
      <dl className="grid gap-px overflow-hidden rounded-xl border border-line bg-line md:grid-cols-3">
        <Who label="만든 사람" person={project?.created_by} at={project?.created_at} />
        <Who label="담당" person={project?.owner} note={project?.owner ? "" : "아직 정하지 않음"} />
        <Who label="마지막 수정" person={last?.actor && { ...last.actor, discipline: "" }} at={last?.at} note={last ? `${last.by_ai ? "AX · " : ""}${whatText(last)}` : ""} />
      </dl>
      <section className="card p-5 max-md:p-4" aria-label="변경 이력">
        <ChangeFilters page={page} actor={actor} area={area} onActor={setActor} onArea={setArea} />
        <div className="mt-4 border-t border-line pt-4">
          <ChangeList query={{ project_id: projectId, actor: actor === "me" ? me?.email : actor, area }} tick={tick} onPage={setPage} end={<Earlier projectId={projectId} />} />
        </div>
      </section>
    </div>
  );
}

function HistoryDialog({ query, title, onClose }: { query: ChangeQuery; title: string; onClose: () => void }) {
  const sheet = useSheet(onClose);
  return (
    <SheetDialog sheet={sheet} title="변경 이력" kicker={title} width={620}>
      <div className="px-5 py-4 max-md:px-4"><ChangeList query={{ ...query, auto: true }} /></div>
    </SheetDialog>
  );
}

/** 항목 하나(일정 · 계획 · 긴급업무 · 병목 · 산출물)의 이력을 여는 단추. icon: 좁은 자리에서 그림만 */
export function HistoryButton({ entity, id, title, className = "btn-ghost", icon = false }: {
  entity: string; id: string | number; title: string; className?: string; icon?: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className={className} aria-haspopup="dialog" title={icon ? "변경 이력" : undefined}
        aria-label={icon ? `${title} 변경 이력` : undefined} onClick={(e) => { e.stopPropagation(); setOpen(true); }}>
        <IconHistory className="h-4 w-4" aria-hidden="true" />{!icon && "변경 이력"}
      </button>
      {open && <span className="contents" onClick={(e) => e.stopPropagation()}><HistoryDialog query={{ entity, entity_id: String(id) }} title={title} onClose={() => setOpen(false)} /></span>}
    </>
  );
}

/** 과제로 거르기 (팀 전체 이력) */
export function ProjectSelect({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const { projects } = useProjects();
  return (
    <select className="input h-9 w-64 min-w-0 py-0 text-sm max-md:h-11 max-md:flex-1" aria-label="과제로 거르기" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">모든 과제</option>
      {projects.map((p) => <option key={p.project_id} value={p.project_id}>{pickLabel(p, projects)}</option>)}
    </select>
  );
}
