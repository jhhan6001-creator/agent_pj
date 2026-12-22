// Platform 4.20.0 · 변경점 검토(읽기 전용): 바뀐 항목 목록 ↔ 두 판의 도면 ↔ 이전 값과 제안 값 ↔ 원문 근거
//  · 위치는 서버가 도면 자료에서 읽은 것만 표시한다. 없으면 「위치 정보 없음」과 문서 · 쪽만 알린다.
//  · 「확인」은 내 읽음 표시다. 산출물의 승인 상태를 바꾸지 않는다.
import { lazy, Suspense, useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { Check, Loader2, X } from "lucide-react";
import { IconCompare } from "./icons/AxIcons";
import { api, ApiError, fmtTime, type Artifact, type RevisionChange, type RevisionDiff, type RevisionEvidence, type RevisionMeta, type RevisionPos } from "../api/client";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useIsMobile } from "../hooks/useIsMobile";
import { useModalPresence } from "../lib/motion";
import { nextUnread, viewOf } from "../lib/revisionView";

const PdfAnchorViewer = lazy(() => import("./PdfAnchorViewer"));
type Side = "before" | "after";
type Size = { w: number; h: number };
const SIDE: Record<Side, string> = { before: "이전", after: "제안" };
const KIND = { part: "부품", claim: "근거", metric: "수치" };
const CHANGE = { added: "추가", removed: "삭제", changed: "변경" };
const STATUS: Record<string, string> = { draft: "초안", verified: "검증됨", approved: "승인됨", rejected: "반려" };
const label = (m: RevisionMeta) => `v${m.version} · ${STATUS[m.status] ?? m.status}`;

/** 같은 종류의 이전 판본이 있을 때만 보인다. 「세부 문서」는 서로 다른 문서가 번호를 나눠 써서 비교하지 않는다 */
export function RevisionReviewButton({ projectId, artifact, all, toast }: {
  projectId: string; artifact: Artifact; all: Artifact[]; toast?: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [open, setOpen] = useState(false);
  if (artifact.artifact_type === "detail" || !all.some((a) => a.artifact_type === artifact.artifact_type && a.version < artifact.version)) return null;
  return (
    <>
      <button type="button" className="btn-ghost press mb-3" onClick={() => setOpen(true)}><IconCompare className="h-4 w-4" aria-hidden />변경점 검토</button>
      {open && <RevisionReview projectId={projectId} artifactId={artifact.artifact_id} onClose={() => setOpen(false)} toast={toast} />}
    </>
  );
}

function Sheet({ side, meta, src, changes, picked, onPick, view, size, onSize }: {
  side: Side; meta: RevisionMeta; src: string; changes: RevisionChange[]; picked: string; onPick: (key: string) => void;
  view: { x: number; y: number; z: number }; size: Size; onSize: (n: Size) => void;
}) {
  const name = decodeURIComponent(src.split("/").pop() ?? "");
  const marks = changes.flatMap((c) => { const p = side === "before" ? c.before_pos : c.after_pos; return p && p.image === name ? [{ c, p }] : []; });
  const style = { "--ratio": size.w / size.h, "--z": view.z, "--tx": `${(0.5 - view.x * view.z) * 100}%`, "--ty": `${(0.5 - view.y * view.z) * 100}%` } as CSSProperties;
  return (
    <figure className="min-w-0" data-side={side}>
      <figcaption className="mb-1 flex h-6 items-center gap-2 text-t5 text-fg-secondary"><b className="text-fg-strong">{SIDE[side]}</b>{label(meta)}</figcaption>
      {/* design-lint-disable-next-line L01: 산출물 종이 */}
      <div className="rev-frame relative h-[28dvh] min-h-[11rem] overflow-hidden rounded-lg border border-line bg-white md:h-[44dvh]">
        {src ? (
          <div className="rev-sheet" style={style}>
            <div className="rev-plane relative h-full w-full">
              <img src={src} alt={`${SIDE[side]} 도면 ${name}`} className="h-full w-full" draggable={false}
                onLoad={(e) => { const i = e.currentTarget; if (i.naturalWidth) onSize({ w: i.naturalWidth, h: i.naturalHeight }); }} />
              {marks.map(({ c, p }) => <Mark key={c.key} c={c} p={p} on={c.key === picked} onPick={onPick} />)}
            </div>
          </div>
        ) : <p className="flex h-full items-center justify-center p-4 text-center text-sm text-fg-muted">이 판본에는 도면이 없습니다.</p>}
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
      className={`rev-mark absolute ${point ? "rounded-full" : "rounded"} ${on ? "z-10 border-accent-line" : "border-dashed border-warn-icon"}`}>
      <span className={`rev-badge absolute bottom-full left-0 whitespace-nowrap rounded px-1.5 text-t5 font-semibold ${on ? "bg-accent-soft text-accent" : "bg-warn-tint text-warn"}`}>{c.no}{on && ` ${c.title}`}</span>
    </button>
  );
}

function Evidence({ side, ev, onOpen }: { side: Side; ev?: RevisionEvidence | null; onOpen: (ev: RevisionEvidence, el: HTMLElement) => void }) {
  if (!ev) return null;
  return ev.located
    ? <button type="button" className="btn-ghost" onClick={(e) => onOpen(ev, e.currentTarget)}>{SIDE[side]} 근거 {ev.page}쪽 열기</button>
    : <p className="break-all text-sm text-fg-muted">{SIDE[side]} 근거: {ev.doc_id}{ev.page > 0 && `, ${ev.page}쪽`}. 문서 안의 정확한 위치 정보는 없습니다.</p>;
}

function RevisionReview({ projectId, artifactId, onClose: closeNow, toast }: {
  projectId: string; artifactId: string; onClose: () => void; toast?: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { state: presence, close: onClose } = useModalPresence(closeNow);
  const box = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLOListElement>(null);
  useDialogFocus(box, { onEscape: onClose });
  const mobile = useIsMobile();
  const [base, setBase] = useState("");
  const [d, setD] = useState<RevisionDiff | null>(null);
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
    setErr("");
    try {
      const r = await api.revisionDiff(projectId, artifactId, want);
      if (n !== asked.current) return; // 비교 대상을 빠르게 바꾸면 마지막 것만 그린다
      setD(r);
      setRead(r.read_keys);
      setPicked((cur) => (r.changes.some((c) => c.key === cur) ? cur : nextUnread(r.changes, r.read_keys, "") || r.changes[0]?.key || ""));
    } catch (e: any) { if (n === asked.current) setErr(e.message); }
  }, [projectId, artifactId]);
  useEffect(() => { void load(base); }, [load, base]);

  const c = d?.changes.find((x) => x.key === picked);
  const pick = (key: string) => {
    setPicked(key);
    window.requestAnimationFrame(() => list.current?.querySelector(`[data-key="${key}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" }));
  };
  const mark = async (value: boolean) => {
    if (!d?.base || !c || busy) return;
    setBusy(true); setErr("");
    try {
      const r = await api.markRevisionRead(projectId, artifactId, d.base.artifact_id, c.key, value);
      setRead(r.read_keys);
      if (value) {
        const next = nextUnread(d.changes, r.read_keys, c.key);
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
  const confirm = (
    <button type="button" className="btn-primary" disabled={!c || busy} onClick={() => void mark(true)}>
      <Check className="h-4 w-4" aria-hidden />확인 후 다음</button>
  );

  return (
    <div className="scrim fixed inset-0 z-modal flex items-end justify-center bg-scrim/70 md:items-center md:p-4" data-state={presence}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} role="dialog" aria-modal="true" aria-labelledby="rev-h" data-state={presence} data-revision-review
        className="flex h-[96dvh] w-full flex-col overflow-hidden rounded-t-2xl border border-line-strong bg-surface text-left shadow-e4 md:max-w-[88rem] md:rounded-2xl">
        <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line px-4 py-3">
          <h2 id="rev-h" className="text-t3 text-fg-strong">변경점 검토</h2>
          {d?.base && (
            <label className="flex items-center gap-2 text-sm text-fg-secondary">
              <select aria-label="비교할 이전 판본" className="input h-9 w-auto py-1" value={base || d.base.artifact_id} onChange={(e) => setBase(e.target.value)}>
                {d.bases.map((b) => <option key={b.artifact_id} value={b.artifact_id}>{label(b)}</option>)}
              </select>
              에서 {label(d.current)}
            </label>
          )}
          <span className="ml-auto text-sm text-fg-secondary" role="status">{d && d.changes.length > 0 && <>확인 <span className="num">{done}</span> / <span className="num">{d.changes.length}</span></>}</span>
          <button type="button" data-autofocus className="press inline-flex h-9 w-9 items-center justify-center rounded-lg hover:bg-surface-hover pointer-coarse-44" aria-label="닫기" onClick={onClose}><X className="h-4 w-4" aria-hidden /></button>
        </header>

        {!d ? (
          <div className="flex-1 p-6 text-sm">
            {err ? <><p role="alert" className="mb-3 text-danger">{err}</p><button type="button" className="btn-ghost" onClick={() => void load(base)}>다시 불러오기</button></>
              : <p role="status" className="flex items-center gap-2 text-fg-secondary"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden />두 판본을 비교하는 중입니다.</p>}
          </div>
        ) : !d.changes.length ? (
          <div className="flex-1 space-y-2 p-6 text-sm text-fg-secondary">
            <p className="text-t4 font-semibold text-fg-strong">{!d.base ? "비교할 이전 판본이 없습니다." : Object.values(d.comparable ?? {}).some(Boolean) ? "비교한 항목에서 달라진 값이 없습니다." : "이 두 판본은 자동으로 비교할 수 없습니다."}</p>
            <p className="break-keep">부품표와 연결, 원문에 묶인 근거, 핵심 수치를 비교합니다. 본문 문장의 차이는 산출물 원문에서 직접 확인해 주세요.</p>
            <Hidden n={d.hidden_claims} />
            {err && <p role="alert" className="text-danger">{err}</p>}
          </div>
        ) : (
          <div className="flex min-h-0 flex-1 flex-col md:grid md:grid-cols-[17rem_1fr]">
            <ol ref={list} aria-label="바뀐 항목" className="flex shrink-0 gap-2 overflow-x-auto border-b border-line p-2 md:block md:space-y-1 md:overflow-y-auto md:border-b-0 md:border-r">
              {d.changes.map((x) => (
                <li key={x.key} className="w-44 shrink-0 md:w-auto">
                  <button type="button" data-key={x.key} aria-current={x.key === picked || undefined} onClick={() => pick(x.key)}
                    className={`press w-full rounded-lg border px-3 py-2 text-left text-sm ${x.key === picked ? "border-accent-line bg-accent-soft" : "border-transparent hover:bg-surface-hover"}`}>
                    <span className="flex items-center gap-1.5 font-semibold text-fg-strong"><span className="num">{x.no}</span><span className="min-w-0 flex-1 truncate">{x.title}</span>
                      {read.includes(x.key) && <span className="inline-flex items-center gap-0.5 text-t5 font-normal text-ok"><Check className="h-3.5 w-3.5" aria-hidden />확인</span>}</span>
                    <span className="mt-0.5 line-clamp-2 break-words text-fg-secondary">{KIND[x.kind]} {CHANGE[x.change]}{x.change === "changed" && ` · ${x.headline}`}</span>
                  </button>
                </li>
              ))}
            </ol>
            <div className="min-h-0 flex-1 overflow-y-auto p-4">
              {hasDrawing && d.base && c?.kind === "part" && (
                <section aria-label="도면 비교" className="mb-4">
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    {!mobile && <div role="group" aria-label="도면 보기 방식" className="flex gap-1">
                      <button type="button" className="chip" aria-pressed={mode === "both"} data-tone={mode === "both" ? "accent" : undefined} onClick={() => setMode("both")}>나란히</button>
                      <button type="button" className="chip" aria-pressed={mode === "one"} data-tone={mode === "one" ? "accent" : undefined} onClick={() => setMode("one")}>한 장씩</button>
                    </div>}
                    {located && <button type="button" className="chip" aria-pressed={zoom} data-tone={zoom ? "accent" : undefined} onClick={() => setZoom(!zoom)}>변경 위치 확대</button>}
                    {!mobile && mode === "one" && <>
                      <div role="group" aria-label="보이는 판" className="flex gap-1">
                        {(["before", "after"] as const).map((s) => <button key={s} type="button" className="chip" aria-pressed={side === s} data-tone={side === s ? "accent" : undefined} onClick={() => setSide(s)}>{SIDE[s]}</button>)}
                      </div>
                      <button type="button" className="chip touch-none select-none" {...hold}>누르고 이전 판 보기</button>
                    </>}
                  </div>
                  <div className={mobile || mode === "one" ? "space-y-3" : "grid grid-cols-2 gap-3"}>
                    {(mobile || mode === "both" ? (["before", "after"] as const) : [shown]).map((s) => (
                      <Sheet key={mode === "one" && !mobile ? "one" : s} side={s} meta={s === "before" ? d.base! : d.current} src={url(s === "before" ? d.base! : d.current, imageOf(s))}
                        changes={d.changes} picked={picked} onPick={pick} view={view(s)} size={sizes[s]} onSize={(n) => setSizes((r) => (r[s].w === n.w && r[s].h === n.h ? r : { ...r, [s]: n }))} />
                    ))}
                  </div>
                  {!located && <p className="mt-2 text-sm text-fg-muted">이 항목은 도면 안의 위치 정보가 없습니다. 아래 값으로 비교해 주세요.</p>}
                  {!same && d.drawing!.before.length > 0 && d.drawing!.after.length > 0 && <p className="mt-2 break-keep text-sm text-fg-muted">두 도면의 크기가 달라 같은 좌표로 맞추지 않았습니다. 각 도면에서 이 항목의 위치를 따로 보여 드립니다.</p>}
                  {mobile && <div className="mt-3">{confirm}</div>}
                </section>
              )}
              {c && (
                <section aria-label={`${c.no}번 ${c.title}`} data-change={c.title}>
                  <h3 className="break-words text-t4 font-semibold text-fg-strong"><span className="num">{c.no}</span>. {c.title} <span className="font-normal text-fg-muted">{KIND[c.kind]} {CHANGE[c.change]}</span></h3>
                  <div className="mt-2 overflow-x-auto">
                    <table className="w-full min-w-[20rem] table-fixed text-left text-sm">
                      <thead><tr className="border-b border-line text-fg-muted"><th scope="col" className="w-24 py-1.5 font-medium">항목</th><th scope="col" className="py-1.5 pr-3 font-medium">이전</th><th scope="col" className="py-1.5 font-medium">제안</th></tr></thead>
                      <tbody>
                        {c.rows.map((r) => (
                          <tr key={r.label} className={`border-b border-line align-top ${r.changed ? "bg-warn-tint" : ""}`}>
                            <th scope="row" className="py-2 pl-1 font-medium text-fg-secondary">{r.label}{r.changed && <span className="block text-t5 font-semibold text-warn">달라짐</span>}</th>
                            <td className="break-words py-2 pr-3 text-fg-secondary">{r.before || "없음"}</td>
                            <td className={`break-words py-2 ${r.changed ? "font-semibold text-fg-strong" : "text-fg-secondary"}`}>{r.after || "없음"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {c.kind === "claim" && <div className="mt-3 flex flex-wrap items-center gap-2">
                    <Evidence side="before" ev={c.before_evidence} onOpen={(ev, from) => setDoc({ ev, from })} />
                    <Evidence side="after" ev={c.after_evidence} onOpen={(ev, from) => setDoc({ ev, from })} />
                  </div>}
                  <p className="mt-3 text-sm text-fg-muted">제안 판 등록: {d.current.author}, {fmtTime(d.current.created_at)}</p>
                </section>
              )}
              <Hidden n={d.hidden_claims} />
            </div>
          </div>
        )}
        {d && d.changes.length > 0 && (
          <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-3">
            <p className="min-w-0 flex-1 basis-48 break-keep text-sm text-fg-muted">{err ? <span role="alert" className="text-danger">{err}</span> : "확인은 내 읽음 표시이며 승인이 아닙니다."}</p>
            {isRead && <button type="button" className="btn-ghost" disabled={busy} onClick={() => void mark(false)}>확인 취소</button>}
            {confirm}
          </footer>
        )}
      </div>
      {doc && <Suspense fallback={null}><PdfAnchorViewer docId={doc.ev.doc_id} page={doc.ev.page} sha={doc.ev.sha} bbox={doc.ev.bbox!}
        onClose={() => { const back = doc.from; setDoc(null); window.setTimeout(() => back.focus({ preventScroll: true }), 0); }} /></Suspense>}
    </div>
  );
}

function Hidden({ n }: { n?: number }) {
  return n ? <p className="mt-3 break-keep text-sm text-fg-muted">열람할 수 없거나 원문이 바뀐 근거 {n}건은 비교에서 뺐습니다.</p> : null;
}
