// v0.6 세부 산출물 & 부분 공유함 → 4.30.0 산출물 보관함 (ADR 050)
//   한 판 안에서 왼쪽은 고르는 색인(종류 그림 · 제목 · 대표 수치), 오른쪽은 읽는 칸(대표 수치 → 본문)이다.
//   한 산출물의 여러 판은 최신 판 한 줄로 모으고 이전 판은 그 아래 번호로 연다. 좁은 폭과 휴대폰에서는 읽는 칸이 옆 창 · 바텀 시트로 열린다
//   create_partial_share 권한이면 「골라서 공유」로 최대 5건을 골라 팀 밖으로 보낼 읽기 전용 링크를 만든다
import { useEffect, useMemo, useRef, useState } from "react";
import { Trash2 } from "lucide-react";
import { api, fmtDay, fmtTime, type LibraryItem, type Project, type ShareRow } from "../api/client";
import ActionButton from "../components/ActionButton";
import { useArmed } from "../hooks/useArmed";
import AdaptiveInspector from "../components/AdaptiveInspector";
import { KindMark } from "../components/AgentMark";
import { IconCopy, IconFiles, IconLock, IconOpen, IconShare } from "../components/icons/AxIcons";
import LoadState, { LoadFail, NotFresh, STALE } from "../components/LoadState";
import Markdown from "../components/Markdown";
import { SkeletonRows } from "../components/motion";
import { SegTabs } from "../components/SegTabs";
import { Empty, Word } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useIsMobile, useMedia } from "../hooks/useIsMobile";
import useLoad from "../hooks/useLoad";
import { copyText } from "../lib/clipboard";
import { flashHighlight, requestProjectTab, useHighlighted } from "../lib/copilotBus";
import { useFlip } from "../lib/flip";
import { authorName, bodyWithoutTitle, figures, groupCounts, groupName, shelves, subName, type Shelf } from "../lib/library";
import { usePresence } from "../lib/motion";
import { tie } from "../lib/text";
import { libraryIcon } from "../lib/workIcons";
import { PersonTag, MadeByTag } from "../components/People";
import { ProjectThumb } from "../components/ProjectThumb";
import { HistoryButton } from "../components/ChangeHistory";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Doc = { id: string; text?: string; error?: string };
interface Pick { on: boolean; full: boolean; toggle: () => void }

const VIS: Record<string, string> = { team: "팀 공개", lead_only: "팀장 전용", shared_link: "공유 링크" };
const MAX_SHARE = 5;

export default function ArtifactLibrary({ projects, tick, toast, lockProject }: {
  projects: Project[]; tick: number; toast: Toast;
  lockProject?: string; // v0.7: 과제 워크스페이스 안에서는 그 과제만
}) {
  const { can } = useAuth();
  const mobile = useIsMobile();
  const split = useMedia("(min-width: 1280px)"); // 색인과 읽는 칸이 나란히 놓이는 폭
  const [group, setGroup] = useState("all");
  const [pidState, setPid] = useState("");
  const pid = lockProject ?? pidState;
  const { data, stale, lost, load } = useLoad(() => api.library(pid, ""), [pid], tick);
  const lib = stale ? null : data; // 다른 과제를 고르면 앞 과제의 목록을 남겨 두지 않는다
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [openId, setOpenId] = useState("");
  const [doc, setDoc] = useState<Doc | null>(null);
  const [fresh, setFresh] = useState("");
  const flip = useFlip<HTMLDivElement>();

  const { data: shares, lost: sharesLost, load: loadShares } = useLoad<ShareRow[]>(() => (can("create_partial_share") ? api.shares() : Promise.resolve([])), [], tick);

  const rows = useMemo(() => shelves(lib?.items ?? []), [lib]);
  const groups = useMemo(() => groupCounts(rows), [rows]);
  const cur = groups.some((g) => g.id === group) ? group : "all";
  const shown = cur === "all" ? rows : rows.filter((r) => r.item.group === cur);
  const byProject = useMemo(() => {
    const m = new Map<string, Shelf[]>();
    for (const r of shown) m.set(r.item.project_name, [...(m.get(r.item.project_name) ?? []), r]);
    return [...m.entries()];
  }, [shown]);

  // 나란히 놓이는 폭에서는 읽는 칸을 비워 두지 않는다: 고르기 전에는 가장 최근 산출물이 열려 있다
  const open = lib?.items.find((i) => i.artifact_id === openId) ?? (split ? rows[0]?.item : undefined) ?? null;
  const read = (i: LibraryItem) => {
    setDoc((d) => (d?.id === i.artifact_id ? d : { id: i.artifact_id })); // 다시 부르는 동안 실패한 이유와 단추를 그대로 둔다
    return fetchDetail(i).then((text) => setDoc((d) => (d?.id === i.artifact_id ? { id: d.id, text } : d)))
      .catch((e) => setDoc((d) => (d?.id === i.artifact_id ? { id: d.id, error: e.message } : d)));
  };
  useEffect(() => { if (open && doc?.id !== open.artifact_id) void read(open); }, [open?.artifact_id]); // eslint-disable-line react-hooks/exhaustive-deps

  useHighlighted((id) => { const i = lib?.items.find((x) => `artifact-${x.artifact_id}` === id); if (split && i) setOpenId(i.artifact_id); });

  const canShare = !!lib?.can_share;
  const stopPicking = () => { setPicking(false); setPicked([]); };
  const pickOf = (id: string): Pick => ({
    on: picked.includes(id), full: picked.length >= MAX_SHARE,
    toggle: () => { setPicking(true); setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length < MAX_SHARE ? [...p, id] : p)); },
  });
  const setVis = async (i: LibraryItem, visibility: string) => {
    try { await api.setArtifactMeta(i.artifact_id, { visibility }); load(); } catch (e: any) { toast(e.message, "err"); }
  };

  if (lib && rows.length === 0) {
    return (
      <section className="card">
        <Empty art="artifacts" title="아직 산출물이 없습니다" action={lockProject && !mobile && can("run_commands") && <button className="btn-ghost" onClick={() => { requestProjectTab(lockProject, "brief"); flashHighlight("ax-tasks"); }}>AX에게 맡길 작업 보기</button>}>
          조사 · 설계 · 검토 결과가 나오면 여기에 모입니다. 계측 CSV로 만든 시험 리포트도 자동으로 등록됩니다.
        </Empty>
      </section>
    );
  }

  const kinds = [{ id: "all", n: rows.length }, ...groups];
  const selectKind = (group: string) => { flip.capture(); setGroup(group); };
  const text = open && <Reader item={open} doc={doc?.id === open.artifact_id ? doc : null} retry={() => read(open)} />;
  const tools = open && <ReaderTools item={open} canManage={!!lib?.can_manage} onVis={(v) => setVis(open, v)} pick={canShare ? pickOf(open.artifact_id) : null} />;
  return (
    <div className="space-y-5">
      <section className="card archive" aria-label="세부 산출물">
        <div className="sec-h">
          <h2>세부 산출물</h2>{lib && <span className="sec-n">{rows.length}건</span>}
          {lib && <NotFresh lost={lost} />}
          {canShare && (
            <button type="button" className="btn-quiet archive-pick" aria-pressed={picking} title="골라서 팀 밖으로 보낼 읽기 전용 링크를 만듭니다"
              onClick={() => (picking ? stopPicking() : setPicking(true))}><IconShare className="h-4 w-4" />골라서 공유</button>
          )}
        </div>
        {(lockProject === undefined || groups.length > 1) && <div className="archive-filters">
          {lockProject === undefined && (
            <select className="input min-w-0" aria-label="과제" value={pid} onChange={(e) => { setOpenId(""); setPid(e.target.value); }}>
              <option value="">전체 과제</option>
              {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
            </select>
          )}
          {groups.length > 1 && <>
            <SegTabs className="archive-kinds" label="산출물 분류" value={cur} onChange={selectKind}
              items={kinds.map(({ id, n }) => {
                const Icon = id === "all" ? IconFiles : libraryIcon(id);
                return { id, label: <><Icon className="h-4 w-4" />{id === "all" ? "전체" : groupName(id, lib?.groups)}</>, badge: <span className="num font-normal text-fg-muted">{n}</span> };
              })} />
            <select className="input archive-kind-pick" aria-label="산출물 분류" value={cur} onChange={(e) => selectKind(e.target.value)}>
              {kinds.map(({ id, n }) => <option key={id} value={id}>{id === "all" ? "모든 산출물" : groupName(id, lib?.groups)} ({n})</option>)}
            </select>
          </>}
        </div>}
        {!lib ? <LoadState what="산출물을" lost={lost} retry={load} rows={5} cols={[2.2, 14, 4]} skel="shelf-skel" /> : <div className="archive-body">
          <div className="min-w-0">
            <div ref={flip.ref} className="shelf-wrap">
              {byProject.map(([name, list]) => (
                <section key={name}>
                  {lockProject === undefined && <h3 className="flex items-center gap-2 px-5 pb-1 pt-4 text-t5 font-semibold text-fg-secondary"><ProjectThumb id={list[0].item.project_id} size={24} /><span className="min-w-0 break-keep">{name}</span></h3>}
                  <ul className="shelf">
                    {list.map((r) => <Row key={r.item.artifact_id} row={r} openId={open?.artifact_id ?? ""} onOpen={(i) => setOpenId(i.artifact_id)} pick={picking ? pickOf(r.item.artifact_id) : null} />)}
                  </ul>
                </section>
              ))}
            </div>
            {canShare && <ShareBar open={picking} picked={picked} stop={stopPicking} toast={toast} onMade={(token) => { setFresh(token); loadShares(); load(); }} />}
          </div>
          {split && (
            <div className="archive-read">
              {open ? (
                <article className="reader" aria-label="산출물 읽기">
                  <header className="reader-head">
                    <KindMark icon={libraryIcon(open.group)} size={36} />
                    <div className="min-w-0"><h3>{open.title}</h3><Meta item={open} full /></div>
                  </header>
                  <div className="reader-body" tabIndex={0} role="region" aria-label={`${open.title} 본문`}>{text}</div>
                  <footer className="reader-foot">{tools}</footer>
                </article>
              ) : <SkeletonRows rows={6} cols={[3, 16]} />}
            </div>
          )}
        </div>}
      </section>
      {!split && (
        <AdaptiveInspector open={!!open} onClose={() => setOpenId("")} label="산출물 읽기" title={open?.title ?? ""} kicker={open ? <Meta item={open} full /> : undefined} bodyClass="" footer={tools}>
          {text}
        </AdaptiveInspector>
      )}
      {(!!shares?.length || sharesLost) && <Shares rows={shares ?? []} lost={sharesLost} fresh={fresh} toast={toast} reload={loadShares} mobile={mobile} />}
    </div>
  );
}

/** 종류 · 누가 · 언제 · 상태 · 시킨 사람. 정상이면 색을 쓰지 않고, 보완이 필요하거나 팀장만 보는 것만 표시한다 */
function Meta({ item: i, full = false }: { item: LibraryItem; full?: boolean }) {
  const author = authorName(i.author);
  const uploaded = !!i.made_by && !i.made_by.ai; // 직접 올린 자료는 끝의 「○○ 올림」이 그 사람이다. 이름을 두 번 적지 않는다
  return (
    <span className="shelf-meta">
      <span>{subName(i.sub_category)}</span>
      {author && !uploaded && <span>{author}</span>}
      <span className="num">{full ? fmtTime(i.created_at) : fmtDay(i.created_at)}</span>
      {full && i.artifact_type !== "detail" && <span className="num">v{i.version}</span>}
      {i.status === "rejected" ? <Word tone="warn" shape="warn">보완 필요</Word> : full && i.status === "approved" ? <span>승인됨</span> : full && i.status === "draft" ? <span>초안</span> : null}
      <MadeByTag by={i.made_by} className={full ? "text-fg-secondary" : ""} />
      {full && !i.made_by && (!author || author === "AX") && <span>만든 사람 기록 없음</span>}
      {i.visibility === "lead_only" && <Word tone="lead"><IconLock className="h-3.5 w-3.5" />팀장 전용</Word>}
    </span>
  );
}

/** 색인 한 줄. 고르는 중(pick)에는 종류 그림 자리가 확인란으로 바뀌고 줄 전체가 고르기가 된다(글자는 움직이지 않는다) */
function Row({ row: { item: i, older }, openId, onOpen, pick }: { row: Shelf; openId: string; onOpen: (i: LibraryItem) => void; pick: Pick | null }) {
  const on = openId === i.artifact_id;
  const figs = figures(i.key_metrics, 2);
  const body = (
    <>
      {pick ? <span className="shelf-box"><input type="checkbox" checked={pick.on} disabled={pick.full && !pick.on} onChange={pick.toggle} /></span>
        : <KindMark icon={libraryIcon(i.group)} size={34} lit={on} />}
      <span className="min-w-0">
        <span className="shelf-title">{tie(i.title)}{on && !pick && <span className="sr-only"> (선택됨)</span>}</span>
        <Meta item={i} />
      </span>
      {figs.length > 0 && (
        <span className="shelf-figs">
          {figs.map((f) => <span key={f.name} title={`${f.name} ${f.value}`}><b>{f.value}</b><span>{f.name}</span></span>)}
        </span>
      )}
    </>
  );
  return (
    <li data-hl={`artifact-${i.artifact_id}`} data-flip={i.artifact_id} aria-current={on ? "true" : undefined} data-picked={pick?.on || undefined} className={(pick ? pick.on : on) ? "bg-accent-softer" : ""}>
      {pick ? <label className="shelf-open" title={pick.full && !pick.on ? `한 번에 ${MAX_SHARE}건까지 공유할 수 있습니다` : undefined}>{body}</label>
        : <button type="button" className="shelf-open" onClick={() => onOpen(i)}>{body}</button>}
      {older.length > 0 && !pick && (
        <div className="shelf-old">
          <span>이전 판</span>
          {older.map((o) => (
            <button key={o.artifact_id} type="button" data-hl={`artifact-${o.artifact_id}`} aria-current={openId === o.artifact_id ? "true" : undefined}
              title={`${o.title} · ${fmtTime(o.created_at)}`} onClick={() => onOpen(o)}>v{o.version}{openId === o.artifact_id && <span className="sr-only"> (선택됨)</span>}</button>
          ))}
        </div>
      )}
    </li>
  );
}

/** 대표 수치와 본문. 머리와 도구는 놓이는 자리(판 안 · 옆 창 · 시트)가 맡는다 */
function Reader({ item, doc, retry }: { item: LibraryItem; doc: Doc | null; retry: () => unknown }) {
  const figs = figures(item.key_metrics, 6);
  return (
    <>
      {figs.length > 0 && <dl className="figs">{figs.map((f) => <div key={f.name}><dt>{f.name}</dt><dd data-long={f.value.length > 14 || undefined}>{f.value}</dd></div>)}</dl>}
      {doc?.text === undefined ? <LoadState what="본문을" lost={doc?.error} retry={retry} rows={6} cols={[3, 16]} /> : doc.text.trim() === "" ? (
        <Empty art="artifacts" compact>본문 미리보기가 없는 파일입니다.{item.file_url ? " 아래 「파일 열기」로 확인해 주세요." : ""}</Empty>
      ) : (
        <div className="markdown reader-text text-sm">
          <Markdown
            urlTransform={(u) => (item.file_url && !/^(https?:|data:|\/)/.test(u) ? item.file_url.replace(/[^/]+$/, encodeURIComponent(u)) : u)}>
            {bodyWithoutTitle(doc.text, item.title)}
          </Markdown>
        </div>
      )}
    </>
  );
}

function ReaderTools({ item, canManage, onVis, pick }: { item: LibraryItem; canManage: boolean; onVis: (v: string) => void; pick: Pick | null }) {
  return (
    <div className="flex w-full flex-wrap items-center gap-x-1 gap-y-2">
      {item.file_url && <a className="btn-ghost" href={item.file_url} target="_blank" rel="noreferrer"><IconOpen className="h-4 w-4" />파일 열기</a>}
      {pick && (
        <button type="button" className={`btn-quiet ${item.file_url ? "" : "-ml-2"}`} disabled={pick.full && !pick.on} onClick={pick.toggle}
          title={pick.full && !pick.on ? `한 번에 ${MAX_SHARE}건까지 공유할 수 있습니다` : undefined}><IconShare className="h-4 w-4" />{pick.on ? "공유에서 빼기" : "공유에 담기"}</button>
      )}
      <span className="ml-auto"><HistoryButton entity="artifact" id={item.artifact_id} title={item.title} className="btn-quiet" icon /></span>
      {canManage ? (
        <label className="flex items-center gap-2 text-sm text-fg-muted"><span className="max-md:sr-only">공개 범위</span>
          <select className="input w-auto" value={item.visibility} onChange={(e) => onVis(e.target.value)}>
            {Object.entries(VIS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
      ) : <span className="text-sm text-fg-muted">{VIS[item.visibility]}</span>}
    </div>
  );
}

/** 고르는 동안만 색인 아래에 머문다. 만든 뒤에는 단추가 「링크 복사됨」이라고 답하고 물러난다 */
function ShareBar({ open, picked, stop, toast, onMade }: {
  open: boolean; picked: string[]; stop: () => void; toast: Toast; onMade: (token: string) => void;
}) {
  const [title, setTitle] = useState("");
  const [days, setDays] = useState(7);
  const bar = usePresence(open, 200);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const share = async () => {
    try {
      const r = await api.createShare(picked, title.trim() || "부분 공유 패키지", days);
      const copied = await copyText(`${window.location.origin}${r.url}`);
      if (!copied) toast("공유 링크를 만들었습니다. 아래 「공유 링크」에서 주소를 복사해 주세요.", "ok");
      onMade(r.token);
      timer.current = window.setTimeout(() => { stop(); setTitle(""); }, 1300);
      return copied;
    } catch (e: any) { toast(e.message, "err"); return false; }
  };
  if (!bar.mounted) return null;
  return (
    <div className="share-bar glass-thick" data-state={bar.state} role="group" aria-label="골라서 공유">
      <div className="flex items-center gap-2">
        <span className="min-w-0 text-sm text-fg-muted" role="status">
          {picked.length === 0 ? "목록에서 보낼 산출물을 고르세요. " : <><b className="font-semibold text-fg-strong">{picked.length}건 선택</b>{picked.length === MAX_SHARE && " (최대)"} · </>}예산 · 원가 · 사업성 줄은 빠집니다
        </span>
        <button type="button" className="btn-quiet -mr-2 ml-auto" onClick={stop}>취소</button>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <input className="input min-w-0 flex-[1_1_9rem]" aria-label="공유 제목" placeholder="공유 제목 (예: 열 시험 결과)" value={title} onChange={(e) => setTitle(e.target.value)} />
        <select className="input w-auto" aria-label="링크 유효 기간" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[1, 7, 14, 30].map((d) => <option key={d} value={d}>{d}일 동안</option>)}
        </select>
        <ActionButton className="btn-primary" disabled={!picked.length} icon={<IconShare className="h-4 w-4" />} done="링크 복사됨" onAction={share}>공유 링크 만들기</ActionButton>
      </div>
    </div>
  );
}

function Shares({ rows, lost, fresh, toast, reload, mobile }: { rows: ShareRow[]; lost: string; fresh: string; toast: Toast; reload: () => unknown; mobile: boolean }) {
  const { armed, twice } = useArmed<string>();
  const over = (s: ShareRow) => s.revoked || s.expired;
  const live = rows.filter((s) => !over(s));
  const revoke = async (s: ShareRow) => {
    try { await api.revokeShare(s.token); reload(); } catch (e: any) { toast(e.message, "err"); }
  };
  const copy = async (s: ShareRow) => {
    const ok = await copyText(`${window.location.origin}${s.url}`);
    if (!ok) toast("브라우저가 복사를 막았습니다. 링크를 연 뒤 주소창에서 복사해 주세요.", "err");
    return ok;
  };
  return (
    <section className="card" aria-label="공유 링크">
      <div className="sec-h"><h2>공유 링크</h2>{live.length > 0 && <span className="sec-n">{live.length}건 사용 중</span>}</div>
      {lost && <LoadFail word={rows.length ? STALE : undefined} retry={reload}>{rows.length ? lost : `${lost} 이미 보낸 링크는 그대로 열립니다.`}</LoadFail>}
      <ul className="max-h-96 divide-y divide-line overflow-y-auto">
        {[...live, ...rows.filter(over)].map((s) => (
          <li key={s.token} className={`drow !flex-nowrap ${s.token === fresh ? "is-changed" : ""}`}>
            <div className="min-w-0 flex-1 py-1">
              <div className={`break-keep ${over(s) ? "text-fg-muted" : "font-medium text-fg-strong"}`}>{s.title}</div>
              <div className="shelf-meta">
                {s.created_by && <span className="inline-flex items-center gap-1.5"><PersonTag email={s.created_by} className="text-fg-secondary" /><span className="num">{fmtDay(s.created_at)}</span></span>}
                <span>산출물 {s.artifact_ids.length}건</span>
                {s.removed_lines > 0 && <span>민감 {s.removed_lines}줄 제외</span>}
                <span>{s.revoked ? "회수함" : s.expired ? "기간 끝남" : `${fmtDay(s.expires_at)}까지`}</span>
              </div>
            </div>
            {!over(s) && (
              <div className="-mr-2 flex shrink-0 items-center">
                {armed !== s.token && <>
                  <ActionButton className="btn-quiet" icon={<IconCopy className="h-4 w-4" />} done="복사됨" aria-label={`${s.title} 주소 복사`} onAction={() => copy(s)}>{mobile ? null : "주소 복사"}</ActionButton>
                  <a className="btn-quiet" href={s.url} target="_blank" rel="noreferrer" title="공유 화면 열기" aria-label={`${s.title} 공유 화면 열기`}><IconOpen className="h-4 w-4" /></a>
                </>}
                <button type="button" className={`btn-quiet ${armed === s.token ? "is-armed" : ""}`} title="회수" aria-label={armed === s.token ? `${s.title} 회수 확인` : `${s.title} 회수`}
                  onClick={twice(s.token, () => revoke(s))}><Trash2 className="h-4 w-4" strokeWidth={1.75} />{armed === s.token && <span role="status">한 번 더 누르면 회수</span>}</button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

async function fetchDetail(i: LibraryItem): Promise<string> {
  const res = await fetch(`/api/projects/${encodeURIComponent(i.project_id)}/artifacts/${encodeURIComponent(i.artifact_id)}`, {
    headers: localStorage.getItem("rdax.devRole") ? { "X-Dev-Role": localStorage.getItem("rdax.devRole")! } : undefined,
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText);
  return (await res.json()).content ?? "";
}
