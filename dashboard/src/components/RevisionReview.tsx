// Platform 4.20.0 · 변경점 검토(읽기 전용): 바뀐 항목 목록 ↔ 두 판의 도면 ↔ 이전 값과 제안 값 ↔ 원문 근거
//  · 위치는 서버가 도면 자료에서 읽은 것만 표시한다. 없으면 「위치 정보 없음」과 문서 · 쪽만 알린다.
//  · 「확인」은 내 읽음 표시다. 산출물의 승인 상태를 바꾸지 않는다.
//  · 4.30.0: 창 틀(.win)과 색인(.shelf)을 다른 화면과 같이 쓴다. 채운 번호 하나가 지금 보는 항목이고, 도면의 표시와 목록이 같은 번호를 쓴다
import { lazy, Suspense, useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { Check, ZoomIn } from "lucide-react";
import { IconCompare } from "./icons/AxIcons";
import { AuthorTag } from "./People";
import { SegChoice } from "./SegTabs";
import LoadState from "./LoadState";
import MobileBottomSheet from "./MobileBottomSheet";
import { SkeletonRows } from "./motion";
import { CloseButton, Empty, Word } from "./ui";
import { api, ApiError, fmtNear, type Artifact, type RevisionChange, type RevisionDiff, type RevisionEvidence, type RevisionMeta, type RevisionPos } from "../api/client";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useIsMobile } from "../hooks/useIsMobile";
import { useModalPresence } from "../lib/motion";
import { nextUnread, viewOf } from "../lib/revisionView";
import { statusName } from "../lib/studio";

const PdfAnchorViewer = lazy(() => import("./PdfAnchorViewer"));
type Side = "before" | "after";
type Size = { w: number; h: number };
const SIDE: Record<Side, string> = { before: "이전", after: "제안" };
const KIND = { part: "부품", claim: "근거", metric: "수치" };
const CHANGE = { added: "추가", removed: "삭제", changed: "변경" };
const label = (m: RevisionMeta) => `v${m.version} · ${statusName(m.status)}`;

/** 같은 종류의 이전 판본이 있을 때만 보인다. 「세부 문서」는 서로 다른 문서가 번호를 나눠 써서 비교하지 않는다 */
export function RevisionReviewButton({ projectId, artifact, all, toast }: {
  projectId: string; artifact: Artifact; all: Artifact[]; toast?: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [open, setOpen] = useState(false);
  if (artifact.artifact_type === "detail" || !all.some((a) => a.artifact_type === artifact.artifact_type && a.version < artifact.version)) return null;
  return (
    <>
      <button type="button" className="btn-ghost" onClick={() => setOpen(true)}><IconCompare className="h-4 w-4" aria-hidden />변경점 검토</button>
      {open && <RevisionReview projectId={projectId} artifactId={artifact.artifact_id} onClose={() => setOpen(false)} toast={toast} />}
    </>
  );
}

function Sheet({ side, meta, src, changes, picked, onPick, view, size, onSize }: {
  side: Side; meta: RevisionMeta; src: string; changes: RevisionChange[]; picked: string; onPick: (key: string) => void;
  view: { x: number; y: number; z: number }; size: Size; onSize: (n: Size) => void;
}) {
  const name = decodeURIComponent(src.split("/").pop() ?? "");
  const [bad, setBad] = useState(""); // 도면 파일을 못 읽으면 표시도 함께 뺀다: 빈 종이 위의 번호는 뜻이 없다
  const marks = changes.flatMap((c) => { const p = side === "before" ? c.before_pos : c.after_pos; return p && p.image === name ? [{ c, p }] : []; });
  const style = { "--ratio": size.w / size.h, "--z": view.z, "--tx": `${(0.5 - view.x * view.z) * 100}%`, "--ty": `${(0.5 - view.y * view.z) * 100}%` } as CSSProperties;
  return (
    <figure className="min-w-0" data-side={side}>
      <figcaption className="rev-cap"><b>{SIDE[side]}</b><span className="num">v{meta.version}</span></figcaption>
      {/* design-lint-disable-next-line L01: 산출물 종이 */}
      <div className="rev-frame relative h-[28dvh] min-h-[11rem] overflow-hidden rounded-lg border border-line bg-white md:h-[44dvh]">
        {src && bad !== src ? (
          <div className="rev-sheet" style={style}>
            <div className="rev-plane relative h-full w-full">
              <img src={src} alt={`${SIDE[side]} 도면 ${name}`} className="h-full w-full" draggable={false}
                onLoad={(e) => { const i = e.currentTarget; if (i.naturalWidth) onSize({ w: i.naturalWidth, h: i.naturalHeight }); }} onError={() => setBad(src)} />
              {marks.map(({ c, p }) => <Mark key={c.key} c={c} p={p} on={c.key === picked} onPick={onPick} />)}
            </div>
          </div>
        ) : <p className="flex h-full items-center justify-center p-4 text-center text-sm text-fg-muted">{src ? <Word tone="warn" shape="warn">도면을 불러오지 못했습니다</Word> : "이 판본에는 도면이 없습니다"}</p>}
      </div>
    </figure>
  );
}

/** 번호 · 테두리 · 이름을 함께 써서 색만으로 구분하지 않는다. 크기를 모르는 부품(KiCad)은 중심에 같은 크기 고리를 둔다 */
function Mark({ c, p, on, onPick }: { c: RevisionChange; p: RevisionPos; on: boolean; onPick: (key: string) => void }) {
  const point = !p.w;
  const box: CSSProperties = point
    ? { left: `${p.x * 100}%`, top: `${p.y * 100}%`, width: "calc(2.25rem / var(--z))", height: "calc(2.25rem / var(--z))", translate: "-50% -50%" }
    : { left: `${p.x * 100}%`, top: `${p.y * 100}%`, width: `${p.w * 100}%`, height: `${p.h * 100}%` };
  return (
    <button type="button" tabIndex={-1} data-on={on} data-mark={c.title} aria-label={`${c.no} ${c.title} 고르기`} onClick={() => onPick(c.key)} style={box}
      className={`rev-mark absolute ${point ? "rounded-full" : "rounded"} ${on ? "z-10" : "border-dashed"}`}>
      <span className="rev-badge num">{c.no}{on && ` ${c.title}`}</span>
    </button>
  );
}

function Evidence({ side, ev, onOpen }: { side: Side; ev?: RevisionEvidence | null; onOpen: (ev: RevisionEvidence, el: HTMLElement) => void }) {
  if (!ev) return null;
  return ev.located
    ? <button type="button" className="btn-ghost" onClick={(e) => onOpen(ev, e.currentTarget)}>{SIDE[side]} 근거 {ev.page}쪽 열기</button>
    : <p className="part-note break-all">{SIDE[side]} 근거: {ev.doc_id}{ev.page > 0 && `, ${ev.page}쪽`}. 문서 안의 정확한 위치 정보는 없습니다.</p>;
}

function RevisionReview({ projectId, artifactId, onClose: closeNow, toast }: {
  projectId: string; artifactId: string; onClose: () => void; toast?: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const mobile = useIsMobile();
  const { state: presence, close: onClose } = useModalPresence(closeNow, mobile ? 500 : 180);
  const box = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const reader = useRef<HTMLDivElement>(null);
  useDialogFocus(box, { enabled: !mobile, onEscape: onClose });
  const [base, setBase] = useState("");
  const [got, setGot] = useState<{ base: string; d: RevisionDiff } | null>(null);
  const d = got?.base === base ? got.d : null; // 비교 대상을 바꾸면 앞 비교를 남겨 두지 않는다. 고르는 칸(got)은 그대로 있다
  const [read, setRead] = useState<string[]>([]);
  const [picked, setPicked] = useState("");
  const [mode, setMode] = useState<"both" | "one">("both");
  const [side, setSide] = useState<Side>("after");
  const [held, setHeld] = useState(false);
  const [zoom, setZoom] = useState(true);
  const [sizes, setSizes] = useState<Record<Side, Size>>({ before: { w: 297, h: 210 }, after: { w: 297, h: 210 } });
  const [doc, setDoc] = useState<{ ev: RevisionEvidence; from: HTMLElement } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const asked = useRef(0);

  const load = useCallback(async (want: string) => {
    const n = ++asked.current;
    try {
      const r = await api.revisionDiff(projectId, artifactId, want);
      if (n !== asked.current) return; // 비교 대상을 빠르게 바꾸면 마지막 것만 그린다
      const seen = r.read_keys ?? [], changes = r.changes ?? [];
      setGot({ base: want, d: { ...r, changes, bases: r.bases ?? [] } });
      setErr("");
      setRead(seen);
      setPicked((cur) => (changes.some((c) => c.key === cur) ? cur : nextUnread(changes, seen, "") || changes[0]?.key || ""));
    } catch (e: any) { if (n === asked.current) setErr(e.message); }
  }, [projectId, artifactId]);
  useEffect(() => { void load(base); }, [load, base]);

  const c = d?.changes.find((x) => x.key === picked);
  const pick = (key: string) => {
    setPicked(key);
    (mobile ? reader.current?.closest(".sheet-scroll") : reader.current)?.scrollTo({ top: 0 }); // 새 항목은 처음부터 읽는다
    window.requestAnimationFrame(() => list.current?.querySelector(`[data-key="${key}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" }));
  };
  const mark = async (value: boolean) => {
    if (!d?.base || !c || busy) return;
    setBusy(true); setErr("");
    try {
      const r = await api.markRevisionRead(projectId, artifactId, d.base.artifact_id, c.key, value);
      const seen = r.read_keys ?? (value ? [...read, c.key] : read.filter((k) => k !== c.key));
      setRead(seen);
      if (value) {
        const next = nextUnread(d.changes, seen, c.key);
        if (next) pick(next); else toast?.("바뀐 항목을 모두 확인했습니다. 승인은 따로 진행해 주세요.", "ok");
      }
    } catch (e: any) {
      if (e instanceof ApiError && e.status === 409) await load(base);
      setErr(e.message);
    } finally { setBusy(false); }
  };

  const url = (m: RevisionMeta, name?: string) => (name ? `/api/projects/${encodeURIComponent(projectId)}/ecad/${encodeURIComponent(m.artifact_id)}/${encodeURIComponent(name)}` : "");
  const imageOf = (s: Side) => {
    const names = d?.drawing?.[s] ?? [];
    const own = (s === "before" ? c?.before_pos : c?.after_pos)?.image ?? (s === "before" ? c?.after_pos : c?.before_pos)?.image;
    return own && names.includes(own) ? own : names[0];
  };
  const located = !!(c?.before_pos || c?.after_pos);
  // 종이 크기가 같을 때만 같은 좌표로 보고 두 판을 함께 움직인다. 다르면 각 도면에서 그 부품 위치를 따로 비춘다
  const same = sizes.before.w === sizes.after.w && sizes.before.h === sizes.after.h;
  const view = (s: Side) => viewOf(!zoom ? [] : same ? [c?.before_pos, c?.after_pos] : [s === "before" ? c?.before_pos : c?.after_pos]);
  const shown: Side = held ? "before" : side;
  const done = d ? d.changes.filter((x) => read.includes(x.key)).length : 0;
  const isRead = !!c && read.includes(c.key);
  const hasDrawing = !!d?.drawing && (d.drawing.before.length > 0 || d.drawing.after.length > 0);
  const hold = {
    onPointerDown: (e: React.PointerEvent<HTMLButtonElement>) => { e.currentTarget.setPointerCapture(e.pointerId); setHeld(true); },
    onPointerUp: () => setHeld(false), onPointerCancel: () => setHeld(false), onLostPointerCapture: () => setHeld(false), onBlur: () => setHeld(false),
    onContextMenu: (e: React.MouseEvent) => e.preventDefault(),
    onKeyDown: (e: React.KeyboardEvent) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); setHeld(true); } },
    onKeyUp: () => setHeld(false),
  };
  const confirm = (main: boolean) => (
    <button type="button" className={main ? "btn-primary" : "btn-ghost w-full"} disabled={!c || busy} onClick={() => void mark(true)}>
      <Check className="h-4 w-4" aria-hidden />확인 후 다음</button>
  );

  const pair = got?.d.base && (
    <p className="rev-pair">
      <select aria-label="비교할 이전 판본" className="input" value={base || got.d.base.artifact_id} onChange={(e) => { setErr(""); setBase(e.target.value); }}>
        {got.d.bases.map((b) => <option key={b.artifact_id} value={b.artifact_id}>{label(b)}</option>)}
      </select>
      <span>에서 {label(got.d.current)}</span>
    </p>
  );
  const count = (
    <p className="rev-count" role="status">{d && d.changes.length > 0 && <>
      <span className="item-ticks" aria-hidden>{d.changes.map((x) => <i key={x.key} data-on={read.includes(x.key) || undefined} />)}</span>
      <span>확인 <span className="num">{done}</span> / <span className="num">{d.changes.length}</span></span></>}</p>
  );
  const content = (
    <>
      {!d ? (
        err ? <div role="alert" className="flex flex-1 flex-col justify-center pb-10"><LoadState what="두 판본을" lost={err} retry={() => load(base)} /></div>
          : <div className="flex-1 px-5 py-4"><p role="status" className="part-note mb-3">두 판본을 비교하는 중입니다.</p><SkeletonRows rows={6} cols={[2, 14, 30]} /></div>
      ) : !d.changes.length ? (
        <div className="flex flex-1 flex-col justify-center pb-10">
          <Empty art={d.base && Object.values(d.comparable ?? {}).some(Boolean) ? "done" : "artifacts"}
            title={!d.base ? "비교할 이전 판본이 없습니다" : Object.values(d.comparable ?? {}).some(Boolean) ? "비교한 항목에서 달라진 값이 없습니다" : "이 두 판본은 자동으로 비교할 수 없습니다"}>
            부품표와 연결, 원문에 묶인 근거, 핵심 수치를 비교합니다. 본문 문장의 차이는 산출물 원문에서 직접 확인해 주세요.
          </Empty>
          <div className="mx-auto max-w-prose text-center"><Hidden n={d.hidden_claims} /></div>
        </div>
      ) : (
        <div className="rev-body">
          <ol ref={list} aria-label="바뀐 항목" className="shelf rev-index">
            {d.changes.map((x) => (
              <li key={x.key}>
                <button type="button" className="shelf-open" data-key={x.key} aria-current={x.key === picked || undefined} onClick={() => pick(x.key)}>
                  <span className="rev-no num">{x.no}</span>
                  <span className="min-w-0">
                    <span className="shelf-title" data-done={read.includes(x.key) || undefined}>{x.title}</span>
                    <span className="shelf-meta"><span>{KIND[x.kind]} {CHANGE[x.change]}</span>{x.change === "changed" && <span>{x.headline}</span>}</span>
                  </span>
                  {read.includes(x.key) && <span className="rev-seen"><Check className="h-3.5 w-3.5" aria-hidden />확인</span>}
                </button>
              </li>
            ))}
          </ol>
          <div ref={reader} className="rev-reader">
            {hasDrawing && d.base && c?.kind === "part" && (
              <section aria-label="도면 비교">
                <div className="rev-bar">
                  {!mobile && <SegChoice size="sm" label="도면 보기 방식" value={mode} onChange={setMode} items={[{ id: "both", label: "나란히" }, { id: "one", label: "한 장씩" }]} />}
                  {!mobile && mode === "one" && <>
                    <SegChoice size="sm" label="보이는 판" value={shown} onChange={setSide} items={(["before", "after"] as const).map((id) => ({ id, label: SIDE[id] }))} />
                    <button type="button" className="btn-quiet touch-none select-none" {...hold}>누르고 이전 판 보기</button>
                  </>}
                  {located && <button type="button" className="btn-quiet ml-auto" aria-pressed={zoom} onClick={() => setZoom(!zoom)}><ZoomIn className="h-4 w-4" aria-hidden />변경 위치 확대</button>}
                </div>
                <div className={mobile || mode === "one" ? "space-y-2" : "grid grid-cols-2 gap-3"}>
                  {(mobile || mode === "both" ? (["before", "after"] as const) : [shown]).map((s) => (
                    <Sheet key={mode === "one" && !mobile ? "one" : s} side={s} meta={s === "before" ? d.base! : d.current} src={url(s === "before" ? d.base! : d.current, imageOf(s))}
                      changes={d.changes} picked={picked} onPick={pick} view={view(s)} size={sizes[s]} onSize={(n) => setSizes((r) => (r[s].w === n.w && r[s].h === n.h ? r : { ...r, [s]: n }))} />
                  ))}
                </div>
                {!located && <p className="part-note mt-2">이 항목은 도면 안의 위치 정보가 없습니다. 아래 값으로 비교해 주세요.</p>}
                {!same && d.drawing!.before.length > 0 && d.drawing!.after.length > 0 && <p className="part-note mt-2">두 도면의 크기가 달라 같은 좌표로 맞추지 않았습니다. 각 도면에서 이 항목의 위치를 따로 보여 드립니다.</p>}
                {mobile && <div className="mt-3">{confirm(false)}</div>}
              </section>
            )}
            {c && (
              <section aria-label={`${c.no}번 ${c.title}`} data-change={c.title}>
                <h3 className="rev-h"><span className="rev-no num">{c.no}</span><span>{c.title}</span><small>{KIND[c.kind]} {CHANGE[c.change]}</small></h3>
                <table className="rev-table">
                  <thead><tr><th scope="col">항목</th><th scope="col">이전</th><th scope="col">제안</th></tr></thead>
                  <tbody>
                    {c.rows.map((r) => r.changed
                      ? <tr key={r.label} data-changed><th scope="row">{r.label}</th><td>{r.before || "없음"}</td><td>{r.after || "없음"}</td></tr>
                      : <tr key={r.label}><th scope="row">{r.label}</th><td colSpan={2}>{r.after || r.before || "없음"}<small>그대로</small></td></tr>)}
                  </tbody>
                </table>
                {c.kind === "claim" && <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Evidence side="before" ev={c.before_evidence} onOpen={(ev, from) => setDoc({ ev, from })} />
                  <Evidence side="after" ev={c.after_evidence} onOpen={(ev, from) => setDoc({ ev, from })} />
                </div>}
                <p className="shelf-meta mt-3"><AuthorTag name={d.current.author} /><span>제안 판 등록 <span className="num">{fmtNear(d.current.created_at)}</span></span></p>
              </section>
            )}
            <Hidden n={d.hidden_claims} />
          </div>
        </div>
      )}
    </>
  );
  const foot = !!d?.changes.length && <>
    <p className="win-note">{err ? <span role="alert"><Word tone="danger" shape="stop">{err}</Word></span> : "확인은 내 읽음 표시이며 승인이 아닙니다"}</p>
    {isRead && <button type="button" className="btn-ghost" disabled={busy} onClick={() => void mark(false)}>확인 취소</button>}
    {confirm(true)}
  </>;
  const page = doc && <Suspense fallback={null}><PdfAnchorViewer docId={doc.ev.doc_id} page={doc.ev.page} sha={doc.ev.sha} bbox={doc.ev.bbox!}
    onClose={() => { const back = doc.from; setDoc(null); window.setTimeout(() => back.focus({ preventScroll: true }), 0); }} /></Suspense>;

  // 휴대폰에서는 다른 창처럼 시트로 연다: 산출물 시트 안에서 열어도 그 위에 온전히 선다
  if (mobile) return (
    <MobileBottomSheet open={presence === "open"} onClose={onClose} title="변경점 검토" kicker={<div className="rev-top">{pair}{count}</div>} tall
      footer={foot ? <div className="win-f">{foot}</div> : undefined}>
      <div className="flex min-h-full flex-col">{content}</div>
      {page}
    </MobileBottomSheet>
  );
  return (
    <div className="scrim fixed inset-0 z-modal flex items-center justify-center bg-scrim/60 p-6" data-state={presence}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} role="dialog" aria-modal="true" aria-labelledby="rev-h" data-state={presence} className="modal win rev">
        <header className="win-h">
          <h2 id="rev-h" className="t-section">변경점 검토</h2>
          {pair}{count}
          <CloseButton focus className="" onClick={onClose} />
        </header>
        {content}
        {foot && <footer className="win-f">{foot}</footer>}
      </div>
      {page}
    </div>
  );
}

function Hidden({ n }: { n?: number }) {
  return n ? <p className="part-note mt-3">열람할 수 없거나 원문이 바뀐 근거 {n}건은 비교에서 뺐습니다.</p> : null;
}
