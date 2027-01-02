// Engine 4.14.0 · 과제 기준(통합 실행계획안 01장, ADR 064): 팀이 함께 쓰는 판본, 바뀐 것, 그 때문에 다시 확인할 것
//  · 보드 판본 → 기준판 → 바뀐 것 | 누가 언제 → 기준 항목 → 판본을 모르는 이전 자료 순으로 읽는다.
//  · 승인한 기준판은 읽기만 한다. 고치려면 새 작업안을 열고, 이전 승인은 이전 내용에만 남는다.
//  · 관계를 확인하지 않은 항목은 「영향 없음」이라고 하지 않고 「미확인」으로 보인다. 판정은 서버가 한다.
// Engine 4.15.0 · 「회로 자료 읽기」로 부품표 · 네트리스트 · 좌표를 작업안에 넣고, 부품을 바꾸면 대체 검토 칸을 보인다(ADR 067).
// Platform 4.92.0 · 위치 · 형상이 바뀐 부품 행에서 「평면 검토」를 열고, 그 부품 · 개구의 검토 기록 상태를 행에 붙인다(5.0 단위 13, ADR 094).
import { useCallback, useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { api, ApiError, fmtNear, type BaselineCard, type BaselineHome, type BaselineItem, type BaselineLoose } from "../api/client";
import { planarApi, type PlanarRow } from "../api/planar";
import { useAuth } from "../context/AuthContext";
import { useAccount } from "../hooks/useAccount";
import { ask, askValue } from "../lib/ask";
import { amount, blocked, briefState, causeText, checkState, clip, headline, heightState, nameList, verifiedState } from "../lib/baseline";
import { say } from "../lib/bench";
import { tie } from "../lib/text";
import ItemDialog from "./baseline/ItemDialog";
import LinkDialog from "./baseline/LinkDialog";
import OpenForm from "./baseline/OpenForm";
import PlanarReview from "./baseline/PlanarReview";
import RelationDialog from "./baseline/RelationDialog";
import { IconApprove, IconEdit } from "./icons/AxIcons";
import LoadState from "./LoadState";
import { Disclosure, Fold } from "./motion";
import { PersonTag } from "./People";
import { SegChoice } from "./SegTabs";
import { Empty, Word } from "./ui";
import VersionStrip from "./VersionStrip";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Check = NonNullable<BaselineCard["changes"][number]["check"]>;

/** 부품을 바꿨을 때: 정격 · 풋프린트 · 핀 연결 · 높이를 같음 · 바뀜 · 자료 없음으로, 높이는 기구 한도와 견준다 */
function PartCheck({ check }: { check: Check }) {
  const h = heightState(check.height);
  return <dl className="base-check">
    {check.rows.map((r) => { const v = checkState(r); return <div key={r.field}><dt>{r.label}</dt><dd><Word {...v}>{v.text}</Word>
      {r.state === "changed" && <span>{r.field === "nets" ? r.after : <>{r.before ? <del className="num">{clip(r.before)}</del> : "없음"} → <span className="num">{clip(r.after)}</span></>}</span>}
      {r.state === "same" && r.after && <span className="num">{clip(r.after)}</span>}</dd></div>; })}
    <div><dt>높이 한도</dt><dd><Word {...h}>{h.text}</Word><span>{check.height.text}</span></dd></div>
  </dl>;
}
type Shown = { item?: BaselineItem; file?: BaselineLoose } | null;
const RIGHTS = (a: BaselineCard["access"]) => ["보기", a.edit && "작업안 고치기", a.approve && "승인"].filter(Boolean).join(", ");

type Planar = { part?: string; review?: string } | null;
type PlanarRec = PlanarRow & { part_key: string };

export default function BaselinePanel({ projectId, tick, toast, planarId = "" }: { projectId: string; tick: number; toast: Toast;
  /** 공유 주소(?planar=)로 연 평면 검토 기록 */ planarId?: string }) {
  const me = useAccount()?.email, { can } = useAuth();
  const [home, setHome] = useState<BaselineHome | null>(null);
  const [want, setWant] = useState(""); // 사람이 고른 기준판. 비어 있으면 열린 작업안, 없으면 지금 쓰는 기준판
  const [card, setCard] = useState<BaselineCard | null>(null);
  const [opening, setOpening] = useState(false);
  const [shown, setShown] = useState<Shown>(null);
  const [relating, setRelating] = useState(false);
  const [linking, setLinking] = useState(false);
  const [planar, setPlanar] = useState<Planar>(null);
  const [plans, setPlans] = useState<PlanarRec[]>([]);
  useEffect(() => { if (planarId) setPlanar({ review: planarId }); }, [planarId]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const asked = useRef(0);

  const every = home?.baselines ?? [];
  const id = every.some((b) => b.id === want) ? want : home?.default_id ?? "";
  const loadHome = useCallback(async () => {
    try { setHome(await api.baselineHome(projectId)); setErr(""); } catch (e) { setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void loadHome(); }, [loadHome, tick]);
  const loadCard = useCallback(async (bid: string) => {
    const n = ++asked.current;
    if (!bid) { setCard(null); return; }
    try { const c = await api.baseline(projectId, bid); if (n === asked.current) setCard(c); } // 판본을 빠르게 바꾸면 마지막에 고른 것만 그린다
    catch (e) { if (n === asked.current) setErr((e as Error).message); }
  }, [projectId]);
  useEffect(() => { void loadCard(id); }, [loadCard, id, tick]);
  const board = card?.baseline.board ?? "";
  useEffect(() => { // 평면 검토 기록의 지금 상태. 못 읽어도 기준 화면은 그대로 쓴다
    if (!board) return;
    let live = true;
    planarApi.list(projectId, board).then((r) => { if (live) setPlans(r.reviews.filter((x) => !x.superseded_by)); }).catch(() => { if (live) setPlans([]); });
    return () => { live = false; };
  }, [projectId, board, tick, planar]);

  const took = (c: BaselineCard, say: string) => { asked.current++; setCard(c); setWant(c.baseline.id); setErr(""); toast(say, "ok"); void loadHome(); };
  const run = async (work: () => Promise<BaselineCard>, say: string) => {
    setBusy(true);
    try { took(await work(), say); }
    catch (e) { setErr((e as Error).message); if (e instanceof ApiError && e.status === 409) await loadCard(id); }
    finally { setBusy(false); }
  };

  if (!home) return <LoadState whole what="과제 기준을" lost={err} retry={loadHome} rows={5} cols={[4, 16, 6]} />;

  const now = every.find((b) => b.id === id), boards = [...new Set(every.map((b) => b.board))], mine = every.filter((b) => b.board === now?.board);
  const revs = [...new Set(mine.map((b) => b.board_rev))], here = mine.filter((b) => b.board_rev === now?.board_rev);
  const c = card?.baseline.id === id ? card : null; // 다른 판본의 내용을 이 판본의 이름 아래에 두지 않는다
  const go = (list: typeof every) => { setWant((list.find((b) => b.status === "draft") ?? list[0]).id); setOpening(false); setErr(""); };
  const draft = c?.baseline.status === "draft", edit = !!c && draft && c.access.edit;
  const newest = !!now && now.status === "approved" && here[0]?.id === now.id;
  const recheck = c?.impact.recheck ?? [], unknown = c?.impact.unknown ?? [], keep = c?.impact.keep ?? [], left = recheck.filter((r) => !r.done).length;
  const loose = (c?.items ?? []).filter((i) => !i.deps_ok && !i.hidden), stop = c ? blocked(c) : "";
  const fresh = new Set((c?.items ?? []).flatMap((i) => (i.newer ? [i.newer.id] : []))); // 이 기준이 쓰는 파일보다 나중에 올라온 것
  const read = !!c && c.readers.some((r) => r.email === me);

  const confirm = async (key: string, token: string, title: string) => {
    const note = await askValue({ title: `「${title}」 항목을 다시 확인했나요?`, body: "지금 바뀐 내용을 놓고 확인했다는 기록입니다. 그 내용이 또 바뀌면 다시 묻습니다.", ok: "확인함",
      field: { label: "확인한 내용", placeholder: "예: 개구 여유 0.6 mm로 그대로 사용" } });
    if (note !== null) void run(() => api.recheckBaseline(projectId, id, key, token, note), "다시 확인한 것으로 기록했습니다.");
  };
  const approve = async () => {
    if (!c) return;
    const facts: [string, string][] = [["기준", `${c.baseline.board} ${c.baseline.board_rev}`], ["항목", `${c.items.length}개`], ...(c.changes.length ? [["바뀐 것", nameList(c.changes.map((x) => x.title))] as [string, string]] : [])];
    const body = "승인하면 이 내용은 고칠 수 없고, AI 실행과 다른 도구가 이 값을 기준으로 씁니다. 검증 기록을 대신하지 않습니다.";
    const note = unknown.length
      ? await askValue({ title: `미확인 ${unknown.length}개를 남기고 승인할까요?`, body, facts, ok: "기준 승인", field: { label: "그대로 승인하는 이유", problem: (v) => (v.trim() ? "" : "이유를 적어 주세요") } })
      : (await ask({ title: "이 작업안을 기준으로 승인할까요?", body, facts, ok: "기준 승인" })) ? "" : null;
    if (note !== null) void run(() => api.approveBaseline(projectId, id, { fingerprint: c.fingerprint, version: c.baseline.version, note }), "과제 기준으로 승인했습니다.");
  };
  const drop = async () => {
    if (!now || !await ask({ title: `${now.board_rev} 작업안을 취소할까요?`, body: "이 작업안에서 고친 내용은 쓰지 않습니다. 승인한 기준판은 그대로 남습니다.", ok: "작업안 취소", no: "계속 고치기", danger: true })) return;
    try { await api.dropBaseline(projectId, id); setWant(""); toast("작업안을 취소했습니다.", "ok"); await loadHome(); } catch (e) { setErr((e as Error).message); }
  };
  const opened = (x: BaselineCard) => { setOpening(false); took(x, `${x.baseline.board_rev} 작업안을 열었습니다.`); };

  return (
    <div className="rig">
      <section className="card" aria-label="과제 기준">
        <div className="sec-h rig-top">
          <h2>과제 기준</h2>
          {boards.length === 1 && <span className="sec-n">{boards[0]}</span>}
          {boards.length > 1 && boards.length < 4 && <SegChoice className="ml-2" size="sm" label="보드" value={now!.board} onChange={(b) => go(every.filter((x) => x.board === b))} items={boards.map((b) => ({ id: b, label: b }))} />}
          {boards.length > 3 && <select className="input w-auto" aria-label="보드" value={now!.board} onChange={(e) => go(every.filter((x) => x.board === e.target.value))}>{boards.map((b) => <option key={b}>{b}</option>)}</select>}
          {newest && c?.access.edit && <div className="sec-acts"><button type="button" className="btn-ghost" aria-expanded={opening} onClick={() => setOpening(!opening)}><IconEdit className="h-4 w-4" />{opening ? "닫기" : "변경 시작"}</button></div>}
        </div>
        {err && <p role="alert" className="rig-err">{err}</p>}
        {!every.length ? (opening ? <OpenForm projectId={projectId} onDone={opened} onError={setErr} />
          : <Empty art="artifacts" title="아직 과제 기준이 없습니다" action={can("edit_project_plans") && <button type="button" className="btn-primary" onClick={() => setOpening(true)}>첫 기준 만들기</button>}>
            회로, 기구, 펌웨어, 시험이 함께 쓸 보드 판본과 값을 정합니다. 값이 바뀌면 다시 확인할 항목을 알려 드립니다.</Empty>) : <>
          <Fold open={opening} lazy><OpenForm key={id} projectId={projectId} from={now} onDone={opened} onError={setErr} /></Fold>
          <div className="versions-row">
            <VersionStrip label="보드 판본" noun="보드 판본" value={now!.board_rev} onChange={(r) => go(mine.filter((b) => b.board_rev === r))} items={revs.map((r) => ({ id: r, name: r }))} />
            <VersionStrip label="기준" noun="기준" value={id} onChange={(x) => { setWant(x); setOpening(false); setErr(""); }} items={here.map((b) => ({ id: b.id, name: b.name, state: briefState(b) }))}
              note={<><PersonTag email={now!.approved_by || now!.created_by} /><span className="num">{fmtNear(now!.approved_at || now!.created_at)} {now!.approved_at ? "승인" : "시작"}</span></>} />
          </div>
          {!c ? <div className="rig-body" data-one=""><LoadState what="기준 내용을" lost={err} retry={() => loadCard(id)} rows={4} cols={[10, 20]} /></div> : <>
            <div className="base-top"><h3>{tie(headline(c))}</h3>{c.baseline.reason && <p>{c.baseline.reason}</p>}
              {c.parent_newer && <p><Word tone="warn" shape="warn" wrap>바탕 뒤에 승인된 기준이 있습니다: {c.parent_newer.board_rev} {c.parent_newer.name}</Word></p>}</div>
            <div className="rig-body">
              <div className="rig-main" aria-busy={busy || undefined}>
                {c.changes.length > 0 && <section className="base-part"><div className="side-h"><h3>바뀐 것</h3><span className="num">{c.changes.length}</span></div>
                  <ul className="base-list">{c.changes.map((x, i) => { const mine = plans.filter((p) => p.part_key === x.key || p.mech_key === x.key); return <li key={i}><div><b>{x.title}</b>
                    {x.check ? <PartCheck check={x.check} /> : x.rows.length ? x.rows.map((r) => <p key={r.label}>{r.label} {r.before ? <del className="num">{amount(clip(r.before), r.unit)}</del> : "없음"} → <span className="num">{amount(clip(r.after), r.unit) || "없음"}</span></p>)
                      : <p>{x.text}</p>}
                    {mine.length > 0 && <p className="shelf-meta">{mine.map((p) => <button key={p.id} type="button" className="btn-quiet" data-ax-sel={`planar:${p.id}`} data-ax-label={`${p.label} ${p.part_key} 평면 검토`}
                      onClick={() => setPlanar({ review: p.id })}><Word tone={p.state.state === "keep" ? "accent" : "warn"} shape={p.state.state === "keep" ? "ok" : "warn"}>{p.label} {p.state.label}</Word></button>)}</p>}</div>
                    {x.kind === "part" && x.change === "changed" && x.aspects.some((a) => a === "place" || a === "size") && x.rows.length > 0 &&
                      <button type="button" className="btn-ghost" onClick={() => setPlanar({ part: x.key })}>평면 검토</button>}</li>; })}</ul></section>}
                {recheck.length > 0 && <section className="base-part"><div className="side-h"><h3>다시 확인할 것</h3><span className="num">{left ? `${left}개 남음` : "모두 확인함"}</span></div>
                  <ul className="base-list">{recheck.map((r, i) => <li key={i}><div><b>{r.title}</b><p>{causeText(r, home.aspects)}</p>
                    {r.done && <p className="shelf-meta"><span>확인함</span><PersonTag email={r.done.email} />{r.done.note && <span>{r.done.note}</span>}</p>}</div>
                    {!r.done && edit && !c.items.find((x) => x.key === r.key)?.hidden && <button type="button" className="btn-ghost" disabled={busy} onClick={() => void confirm(r.key, r.token, r.title)}>확인함</button>}</li>)}</ul></section>}
                {unknown.length > 0 && <section className="base-part"><div className="side-h"><h3><Word tone="warn" shape="warn">영향 미확인</Word></h3><span className="num">{unknown.length}</span></div>
                  <p>바뀐 항목과의 관계를 아직 확인하지 않아 영향이 있는지 알 수 없습니다.</p>
                  <ul className="base-list">{unknown.map((u, i) => <li key={i}><div><b>{u.title}</b>{(u.maybe.length > 0 || u.hints.length > 0) && <p>관련될 수 있는 변경: {nameList([...new Set([...u.maybe, ...u.hints])])}</p>}</div></li>)}</ul></section>}
                {keep.length > 0 && <section className="base-part"><div className="side-h"><h3>그대로 쓰는 것</h3><span className="num">{keep.length}</span></div>
                  <p>{nameList(keep.map((k) => k.title), 12)}</p></section>}
                {draft && loose.length > 0 && <section className="base-part"><div className="side-h"><h3>관계 확인 전</h3><span className="num">{loose.length}</span>
                  {edit && <button type="button" className="btn-ghost" onClick={() => setRelating(true)}>관계 확인하기</button>}</div>
                  <p>무엇이 바뀌면 다시 확인할지 정해 두면, 다음 변경부터 영향을 가려 드립니다.</p></section>}
                {!c.changes.length && !(draft && loose.length) && <section className="base-part"><div className="side-h"><h3>{draft ? "바뀐 내용이 아직 없습니다" : "이 기준에 남은 확인이 없습니다"}</h3></div>
                  <p>{draft ? "아래 항목을 열어 값을 고치면 다시 확인할 것이 여기에 나옵니다." : "값을 바꾸려면 「변경 시작」으로 새 작업안을 엽니다."}</p></section>}
              </div>
              <aside className="rig-side" aria-label="기준 정보">
                <div className="base-facts"><dl className="facts">
                  <div><dt>작업 ID</dt><dd className="mono">{c.baseline.work_id}</dd></div>
                  <div><dt>바탕</dt><dd>{c.parent ? `${c.parent.board_rev} ${c.parent.name}` : "없음"}</dd></div>
                  <div><dt>승인</dt><dd>{draft ? "승인 전" : <PersonTag email={c.baseline.approved_by} />}{c.baseline.approve_note && <> {c.baseline.approve_note}</>}</dd></div>
                  <div><dt>읽음</dt><dd>{c.readers.length ? <span className="flex flex-wrap gap-x-3">{c.readers.map((r) => <PersonTag key={r.email} email={r.email} />)}</span> : "아직 없음"}</dd></div>
                  <div><dt>내 권한</dt><dd>{RIGHTS(c.access)}</dd></div>
                  <div><dt>공개 범위</dt><dd>{c.access.private ? "비공개 과제" : "과제를 볼 수 있는 팀원"}</dd></div>
                </dl></div>
                {(draft || !read) && <div className="base-act">
                  {draft && c.access.approve && <>{stop && <p>{stop}</p>}
                    <button type="button" className="btn-primary" disabled={busy || !!stop} onClick={() => void approve()}><IconApprove className="h-4 w-4" />기준 승인</button></>}
                  {draft && !c.access.approve && <p>{stop || "승인 권한이 있는 사람이 확인한 뒤 승인합니다"}</p>}
                  {!draft && <button type="button" className="btn-ghost" disabled={busy} onClick={() => void run(() => api.readBaseline(projectId, id, c.fingerprint), "읽음으로 표시했습니다.")}>내용을 읽었습니다</button>}
                  {draft && (c.access.approve || c.baseline.created_by === me) && <button type="button" className="btn-quiet justify-self-center" disabled={busy} onClick={() => void drop()}>작업안 취소</button>}
                </div>}
              </aside>
            </div></>}
        </>}
      </section>

      {c && <section className="card" aria-label="기준 항목">
        <div className="sec-h"><h2>기준 항목</h2><span className="sec-n num">{c.items.length}</span>
          {edit && <div className="sec-acts"><button type="button" className="btn-ghost" onClick={() => setLinking(true)}>회로 자료 읽기</button>
            <button type="button" className={c.items.length ? "btn-ghost" : "btn-primary"} onClick={() => setShown({})}><Plus className="h-4 w-4" strokeWidth={1.75} />항목 넣기</button></div>}</div>
        {!c.items.length ? <Empty art="bom" compact title="아직 항목이 없습니다">부품 위치, 핀, 동작 조건처럼 다른 사람이 기준으로 삼을 값부터 넣습니다. 부품표와 네트리스트가 있으면 「회로 자료 읽기」로 한꺼번에 넣습니다.</Empty>
          : <div className="m-table-wrap"><table className="m-cards m-pack rig-table"><caption className="sr-only">{c.baseline.board_rev} {c.baseline.name}의 항목</caption>
            <thead><tr>{["항목", "값과 파일", "검증", "다시 확인할 때"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
            <tbody>{c.items.map((i, n) => { const v = verifiedState(i.verified); return (
              <tr key={i.hidden ? n : i.key}>
                <td className="td">{i.hidden ? <b>{i.title}</b> : <button type="button" className="base-open" onClick={() => setShown({ item: i })}>{i.title}</button>}<small>{home.kinds[i.kind]?.label}{!i.hidden && i.key !== i.title && ` ${i.key}`}</small></td>
                <td className="td" data-label="값과 파일">{i.hidden ? <i>팀장만 볼 수 있습니다</i> : <>{i.values.map((x) => <span key={x.label} className="block" title={x.value.length > 48 ? x.value : undefined}>{x.label} <b className="num">{amount(clip(x.value), x.unit)}</b></span>)}
                  {i.source && <span className="block">{i.source.label}</span>}
                  {i.source?.missing && <Word tone="warn" shape="warn">원본 파일을 찾을 수 없음</Word>}
                  {i.newer && <Word tone="warn" shape="warn" wrap>승인 전 새 파일: {i.newer.label}</Word>}</>}</td>
                <td className="td" data-label="검증"><Word {...v}>{v.text}</Word></td>
                <td className="td" data-label="다시 확인할 때" data-say="">{i.hidden ? null : i.deps_ok ? i.deps_text : <Word tone="warn" shape="warn">관계 확인 전</Word>}</td>
              </tr>); })}</tbody></table></div>}
      </section>}

      {home.loose_total > 0 && <section className="card" aria-label="기준에 넣지 않은 파일">
        <Disclosure className="side-part" summary={<h3>기준에 넣지 않은 파일 <span className="num">{home.loose_total}</span></h3>}>
          <p className="sec-note">어느 보드 판본의 파일인지 정해지지 않았습니다. 원본과 대조해 항목에 연결한 뒤에만 기준으로 씁니다.</p>
          <ul className="base-list -mx-5">{home.loose.map((f) => <li key={`${f.type}/${f.id}`}><div><b>{f.label}</b><p className="shelf-meta"><Word {...(fresh.has(f.id) ? say.care("승인 전 새 파일") : say.rest("이전 자료, 판본 미상"))}>{fresh.has(f.id) ? "승인 전 새 파일" : "이전 자료, 판본 미상"}</Word><span>{f.type_label}</span>{f.board && <span>{f.board}</span>}<span className="num">{fmtNear(f.created_at)}</span></p></div>
            {edit && <button type="button" className="btn-quiet" onClick={() => setShown({ file: f })}>기준에 넣기</button>}</li>)}</ul>
          {home.loose_total > home.loose.length && <p className="sec-note">최근 {home.loose.length}개만 보입니다.</p>}
        </Disclosure>
      </section>}
      {shown && c && <ItemDialog key={shown.item?.key ?? shown.file?.id ?? "new"} projectId={projectId} home={home} card={c} item={shown.item} file={shown.file} onClose={() => { setShown(null); void loadCard(id); }} onCard={took} />}
      {linking && c && <LinkDialog projectId={projectId} card={c} onClose={() => setLinking(false)} onCard={took} />}
      {planar && (planar.review || c) && <PlanarReview key={planar.review ?? planar.part} projectId={projectId} baselineId={planar.part ? c?.baseline.id : undefined} part={planar.part}
        reviewId={planar.review} edit={can("edit_project_plans")} onClose={() => setPlanar(null)} toast={toast} />}
      {relating && c && <RelationDialog projectId={projectId} card={c} items={loose} onClose={() => setRelating(false)} onCard={took} />}
    </div>
  );
}
