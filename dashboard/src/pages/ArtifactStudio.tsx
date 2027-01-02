// 탭 3: 목표 · 입력자료 · 산출물. 4.30.0(ADR 050)부터 두 단이다.
//   위: 「과제 목표」(산출물의 추정값을 목표선 하나에 맞춘 비교판)와 「입력자료」(놓는 칸)
//   아래: 「산출물」. 왼쪽은 고르는 색인(문서 한 줄 아래에 그 문서의 회로도 · 시뮬레이터 · 실험 시트 · 3D 모델), 오른쪽은 고른 것 하나를 읽는 칸.
//   좁은 폭에서는 읽는 칸이 옆 창 · 바텀 시트로 열린다. 발표 슬라이드만 제자리에 남는다(옆으로 넘기는 손짓이 시트와 부딪히지 않게)
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { ChevronLeft, ChevronRight, Plus, Trash2 } from "lucide-react";
import {
  api, fmtDay, fmtTime, type Artifact, type ArtifactBundle, type Charter, type EditConflictDetail, type EditConflictItem, editConflictOf, type EvidenceNotice,
  type Slide, type SpecDiff,
} from "../api/client";
import AdaptiveInspector from "../components/AdaptiveInspector";
import { KindMark } from "../components/AgentMark";
import { HistoryButton } from "../components/ChangeHistory";
import { EditClash, MyDraftNote } from "../components/EditClash";
import { ClaimReport } from "../components/ClaimBadge";
import EngineeringStudio from "../components/EngineeringStudio";
import { IconApprove, IconDownload, IconEdit, IconOpen, IconSheet, IconSlides } from "../components/icons/AxIcons";
import FileImage from "../components/FileImage";
import InputShelf from "../components/InputShelf";
import LoadState, { NotFresh } from "../components/LoadState";
import MobileSlideViewer from "../components/MobileSlideViewer";
import { Disclosure } from "../components/motion";
import { PcFiles } from "../components/PcFiles";
import { MadeByTag } from "../components/People";
import { ProviderMark } from "../components/ProviderMark";
import { RefinementHistory } from "../components/RefinementHistory";
import { RevisionReviewButton } from "../components/RevisionReview";
import { SegTabs } from "../components/SegTabs";
import SlackDeliveryBar from "../components/SlackDeliveryBar";
import TaskRow, { TaskList } from "../components/TaskRow";
import { Card, Empty, Word, type WordTone } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { focusFirstField } from "../hooks/useDialogFocus";
import { useIsMobile, useMedia } from "../hooks/useIsMobile";
import { axById } from "../lib/axSupport";
import { flashHighlight, requestProjectTab } from "../lib/copilotBus";
import { goals, goalSpan, kpiRecord, kpiRows, type Estimate, type KpiRow } from "../lib/goals";
import { bodyWithoutTitle, figures, metricName, metricText, sizeText, typeName, won } from "../lib/library";
import { revealElement } from "../lib/motion";
import { gateText, gateWord, needsAnswer } from "../lib/gate";
import { fileLabel, isLabSheet, PART_NAME, studioRows, type Part, type StudioRow } from "../lib/studio";
import { named, tie } from "../lib/text";
import { PART_ICON, typeIcon } from "../lib/workIcons";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
interface Props { projectId: string; busy: boolean; tick: number; toast: Toast }

export default function ArtifactStudio({ projectId, busy, tick, toast }: Props) {
  const { can } = useAuth();
  const mobile = useIsMobile();
  const split = useMedia("(min-width: 1280px)"); // 색인과 읽는 칸이 나란히 놓이는 폭
  const [diff, setDiff] = useState<SpecDiff>();
  const [diffLost, setDiffLost] = useState("");
  const [bundle, setBundle] = useState<ArtifactBundle>();
  const [error, setError] = useState("");
  const [openId, setOpenId] = useState("");
  const [slide, setSlide] = useState(0);
  const [editing, setEditing] = useState(false);
  const shelf = useRef<HTMLElement>(null);
  const deck = useRef<HTMLElement>(null);

  const load = useCallback(async () => {
    if (!projectId) return;
    const goal = api.specDiff(projectId).then((d) => { setDiff(d); setDiffLost(""); }).catch((e) => setDiffLost(e.message));
    try {
      const b = await api.artifacts(projectId);
      setError("");
      setBundle((prev) => {
        // 1.22.0: 새 PPT 판본이 들어오면 바뀐 첫 장부터 보여준다
        if (b.deck_ref && prev?.deck_ref?.artifact_id !== b.deck_ref.artifact_id && b.changed_slides?.length) {
          const i = b.slides.findIndex((x) => x.slide_no === b.changed_slides![0]);
          if (i >= 0) setSlide(i);
        }
        return b;
      });
    } catch (e: any) { setError(e.message); }
    await goal;
  }, [projectId]);
  useEffect(() => { setSlide(0); setOpenId(""); }, [projectId]);
  useEffect(() => { void load(); }, [load, tick]);

  const { rows, rest } = useMemo(() => studioRows(bundle ?? { artifacts: [], files: [] }), [bundle]);
  if (!projectId) return <Empty art="track">과제를 선택하세요.</Empty>;

  const slides = bundle?.slides ?? [];
  const loose = slides.length > 0 && !rows.some((r) => r.art.artifact_type === "ppt"); // 문서 없이 슬라이드만 있는 예전 과제
  // 고른 것은 판 번호가 아니라 종류로 기억한다: 새 판이 들어와도 보던 자리가 그대로 새 판으로 바뀐다
  const picks: Pick[] = [
    ...rows.flatMap((r): Pick[] => [{ id: r.art.artifact_type, art: r.art }, ...r.parts.map((part) => ({ id: part.id, art: r.art, part }))]),
    ...rest.map((part) => ({ id: part.id, part })), ...(loose ? [{ id: "slides" }] : []),
  ];
  const cur = picks.find((p) => p.id === openId) ?? (split ? picks[0] : undefined);
  const isDeck = (p?: Pick) => slides.length > 0 && !p?.part && (p?.id === "ppt" || p?.id === "slides");
  const open = (id: string, from?: "goal") => {
    if (!split && isDeck({ id })) return revealElement(deck.current, "start");
    setOpenId(id);
    if (from && split) revealElement(shelf.current, "start");
  };
  // 1.16.0: 실험 셋팅 시트(*_lab_setup.xlsx)가 일정 내려받기에 잡히지 않게 일정 엑셀만 고른다
  const wbs = bundle?.files.find((f) => f.kind === "xlsx" && !isLabSheet(f));
  const gate = bundle?.gate;
  const bar = !!gate && !mobile && can("approve_gates") && !busy;
  const slideDeck = isDeck(split ? cur : { id: "slides" }) && !mobile
    && <SlideDeck slides={slides} index={slide} onIndex={setSlide} changed={bundle?.changed_slides ?? []} />;
  const doc = (p: Pick) => p.art && <DocText projectId={projectId} art={p.art} />;
  const body = cur && (cur.part ? <PartView key={cur.id} part={cur.part} /> : split && isDeck(cur) ? (
    <>{slideDeck}{cur.art?.content && <Disclosure lazy className="slides-more" summary="슬라이드 글로 보기">{doc(cur)}</Disclosure>}</>
  ) : doc(cur));
  const read = cur?.part ? undefined : cur?.art;
  const foot = read && <DocTools projectId={projectId} art={read} all={bundle?.artifacts ?? []} toast={toast}>{!mobile && <Made art={read} />}</DocTools>;

  return (
    <div className={`studio ${bar ? "pb-24" : ""}`}>
      <div className="studio-top">
        {diff ? <GoalCard projectId={projectId} diff={diff} lost={diffLost} tick={tick} toast={toast} onSaved={load} onEditing={setEditing} onOpen={(type) => open(type, "goal")} canOpen={(type) => picks.some((p) => p.id === type)} />
          : <Card title="과제 목표"><LoadState what="과제 목표를" lost={diffLost} retry={load} rows={4} cols={[3, 9, 3]} skel="shelf-skel" /></Card>}
        <InputShelf projectId={projectId} tick={tick} toast={toast} />
      </div>

      <section ref={shelf} className="card archive" aria-label="산출물">
        <div className="sec-h">
          <h2>산출물</h2>{rows.length > 0 && <span className="sec-n">{rows.length}건</span>}
          {busy && <Word tone="run" shape="run" className="ml-2">AX가 만드는 중</Word>}
          <span className="-mr-2 ml-auto flex items-center">
            {bundle && <NotFresh lost={error} />}
            {bundle?.pptx && <a className="btn-quiet" href={bundle.pptx.url} download title={bundle.pptx.name}><IconDownload className="h-4 w-4" />PPT 받기</a>}
            {wbs && <a className="btn-quiet" href={wbs.url} download title={wbs.name}><IconSheet className="h-4 w-4" />일정 엑셀 받기</a>}
          </span>
        </div>
        {!bundle ? <LoadState what="산출물을" lost={error} retry={load} rows={4} cols={[2.2, 14, 4]} skel="shelf-skel" />
          : picks.length === 0 ? <FirstTasks projectId={projectId} busy={busy} toast={toast} /> : (
            <div className="archive-body studio-body">
              <div className="min-w-0">
                <ul className="shelf">{rows.map((r) => <DocRow key={r.art.artifact_type} row={r} openId={cur?.id ?? ""} onOpen={open} />)}</ul>
                {(rest.length > 0 || loose) && (
                  <section>
                    {rows.length > 0 && <h3 className="studio-rest">문서와 이어지지 않은 파일</h3>}
                    <ul className="shelf">
                      {rest.map((p) => <PlainRow key={p.id} on={cur?.id === p.id} icon={PART_ICON[p.kind]} title={PART_NAME[p.kind]} meta={<span className="break-all">{p.files[0].name}</span>} onOpen={() => open(p.id)} />)}
                      {loose && <PlainRow on={cur?.id === "slides"} icon={IconSlides} title="발표 슬라이드" meta={<span className="num">{slides.length}장</span>} onOpen={() => open("slides")} />}
                    </ul>
                  </section>
                )}
              </div>
              {split && cur && (
                <div className="archive-read">
                  <article className="reader" aria-label="산출물 읽기">
                    <header className="reader-head">
                      <KindMark icon={iconOf(cur)} size={36} />
                      <div className="min-w-0 flex-1"><h3>{titleOf(cur)}</h3><PickMeta p={cur} /></div>
                    </header>
                    <div className="reader-body" tabIndex={0} role="region" aria-label={`${titleOf(cur)} 본문`}>{body}</div>
                    {foot && <footer className="reader-foot">{foot}</footer>}
                  </article>
                </div>
              )}
            </div>
          )}
      </section>

      {!split && slides.length > 0 && (
        <section ref={deck} className="card" aria-label="발표 슬라이드">
          <div className="sec-h"><h2>발표 슬라이드</h2></div>
          {mobile ? <div className="px-4 pb-4"><MobileSlideViewer projectId={projectId} slides={slides} toast={toast} canMemo={can("view_artifacts")} deckRef={bundle?.deck_ref} changedSlides={bundle?.changed_slides} /></div> : slideDeck}
        </section>
      )}
      {!split && (
        <AdaptiveInspector open={!!cur} onClose={() => setOpenId("")} label="산출물 읽기" title={cur ? titleOf(cur) : ""} kicker={cur && <PickMeta p={cur} />} bodyClass="" footer={foot || undefined}>{body}{mobile && read && <Made art={read} />}</AdaptiveInspector>
      )}
      <PcFiles key={projectId} pid={projectId} files={bundle?.files ?? []} />
      {/* 휴대폰의 승인 · 보완 요청은 과제 화면의 엄지 영역 바(ProjectWorkspace)가 맡는다 */}
      {bar && <ApprovalBar key={gate.thread_id} projectId={projectId} kind={gate.kind} quiet={editing} aside={!split && !!cur} toast={toast} />}
    </div>
  );
}

// ── 색인 ────────────────────────────────────────────────────────────────────
interface Pick { id: string; art?: Artifact; part?: Part }
const iconOf = (p: Pick) => (p.part ? PART_ICON[p.part.kind] : p.art ? typeIcon(p.art.artifact_type) : IconSlides);
const titleOf = (p: Pick) => (p.part ? PART_NAME[p.part.kind] : p.art ? tie(p.art.summary.headline || typeName(p.art.artifact_type)) : "발표 슬라이드");

function DocRow({ row: { art, parts }, openId, onOpen }: { row: StudioRow; openId: string; onOpen: (id: string) => void }) {
  const on = openId === art.artifact_type;
  return (
    <li aria-current={on ? "true" : undefined} className={on ? "bg-accent-softer" : ""}>
      <button type="button" className="shelf-open" onClick={() => onOpen(art.artifact_type)}>
        <KindMark icon={typeIcon(art.artifact_type)} size={34} lit={on} />
        <span className="min-w-0">
          <span className="shelf-title">{titleOf({ id: "", art })}{on && <span className="sr-only"> (선택됨)</span>}</span>
          <span className="shelf-meta">
            <span>{typeName(art.artifact_type)}</span><span className="num">v{art.version}</span><span className="num">{fmtDay(art.created_at)}</span>
            {art.status === "rejected" && <Word tone="warn" shape="warn">보완 필요</Word>}
            {!!art.evidence_notices?.some((n) => n.kind === "value_changed") && <Word tone="warn" shape="warn">인용 근거 정정</Word>}
            <MadeByTag by={art.made_by} />
          </span>
        </span>
      </button>
      {parts.length > 0 && (
        <div className="shelf-old studio-parts">
          {parts.map((p) => {
            const Icon = PART_ICON[p.kind];
            return <button key={p.id} type="button" aria-current={openId === p.id ? "true" : undefined} onClick={() => onOpen(p.id)}><Icon className="h-4 w-4" />{PART_NAME[p.kind]}{openId === p.id && <span className="sr-only"> (선택됨)</span>}</button>;
          })}
        </div>
      )}
    </li>
  );
}
function PlainRow({ on, icon, title, meta, onOpen }: { on: boolean; icon: typeof IconSlides; title: string; meta: ReactNode; onOpen: () => void }) {
  return (
    <li aria-current={on ? "true" : undefined} className={on ? "bg-accent-softer" : ""}>
      <button type="button" className="shelf-open" onClick={onOpen}><KindMark icon={icon} size={34} lit={on} /><span className="min-w-0"><span className="shelf-title">{title}</span><span className="shelf-meta">{meta}</span></span></button>
    </li>
  );
}

// ── 읽는 칸 ─────────────────────────────────────────────────────────────────
function PickMeta({ p }: { p: Pick }) {
  const f = p.part?.files[0];
  return (
    <span className="shelf-meta">
      {p.art && <span>{typeName(p.art.artifact_type)}</span>}
      {f ? <><span className="num">{fmtTime(new Date(f.modified * 1000).toISOString())}</span><span className="num">{sizeText(f.size)}</span></> : p.art && (
        <>
          <span className="num">v{p.art.version}</span><span className="num">{fmtTime(p.art.created_at)}</span>
          {p.art.status === "rejected" ? <Word tone="warn" shape="warn">보완 필요</Word> : p.art.status === "approved" ? <span>승인됨</span> : p.art.status === "draft" ? <span>초안</span> : null}
          <MadeByTag by={p.art.made_by} className="text-fg-secondary" />
        </>
      )}
    </span>
  );
}

function DocText({ projectId, art }: { projectId: string; art: Artifact }) {
  const figs = art.artifact_type === "ppt" ? [] : figures(art.summary.key_metrics);
  return (
    <>
      {figs.length > 0 && <dl className="figs">{figs.map((f) => <div key={f.name}><dt>{f.name}</dt><dd data-long={f.value.length > 14 || undefined}>{f.value}</dd></div>)}</dl>}
      <Readiness prl={art.prl} />
      <RefinementHistory key={art.artifact_id} project={projectId} item={art} />
      <EvidenceNotices notices={art.evidence_notices} />
      {art.content?.trim() ? (
        <div className="markdown reader-text text-sm"><ClaimReport key={art.artifact_id} projectId={projectId} artifactId={art.artifact_id} content={bodyWithoutTitle(art.content, art.summary.headline)} /></div>
      ) : <Empty art="artifacts" compact>본문이 없는 산출물입니다.</Empty>}
    </>
  );
}
/** 실무 준비 단계(core/prl.py 0~5). 다음에 채울 것 하나를 함께 말한다 */
function Readiness({ prl }: { prl: Artifact["prl"] }) {
  if (!prl) return null;
  return (
    <div className="reader-notes"><p>실무 준비 <span className="item-ticks" aria-hidden>{[1, 2, 3, 4, 5].map((n) => <i key={n} data-on={n <= prl.level || undefined} />)}</span> <b className="num">{prl.level} / 5</b>{prl.next && <span className="text-fg-muted">다음은 {prl.next}</span>}</p></div>
  );
}
function EvidenceNotices({ notices }: { notices?: EvidenceNotice[] }) {
  if (!notices?.length) return null;
  return (
    <div className="reader-notes">
      {notices.map((n, i) => (
        <p key={i} title={n.names?.join(", ")}>{n.kind === "value_changed" ? <Word tone="warn" shape="warn">인용 근거 정정</Word> : <Word tone="accent" shape="idle">새 근거</Word>}<span>{tie(n.text)}</span></p>
      ))}
      <p className="text-fg-muted">본문은 작성 당시 그대로입니다.</p>
    </div>
  );
}
/** 어느 모델이 어느 판의 AX에서 만들었는지. PC는 도구 줄 오른쪽, 휴대폰은 본문 끝에 둔다: 시트 바닥에는 누를 것만 남는다 */
function Made({ art }: { art: Artifact }) {
  return (
    <span className="studio-made">
      {art.author_model && <span><ProviderMark provider={art.author_model} size={14} />{art.author_model}</span>}
      {art.release && <span title={art.release.build || undefined}>Platform v{art.release.platform_version} · AX Engine v{art.release.engine_version}</span>}
    </span>
  );
}
function DocTools({ projectId, art, all, toast, children }: { projectId: string; art: Artifact; all: Artifact[]; toast: Toast; children: ReactNode }) {
  return (
    <div className="flex w-full flex-wrap items-center gap-x-3 gap-y-1">
      <RevisionReviewButton projectId={projectId} artifact={art} all={all} toast={toast} />
      <HistoryButton entity="artifact" id={art.artifact_id} title={titleOf({ id: "", art })} className="btn-quiet -ml-2" />
      {children}
    </div>
  );
}

/** 회로도 · 시뮬레이터 · 실험 시트 · 3D 모델. 같은 종류의 파일이 여럿이면 판을 고른다(3D 모델은 뷰어 안에서 고른다) */
function PartView({ part: { kind, files } }: { part: Part }) {
  const [url, setUrl] = useState("");
  const f = files.find((x) => x.url === url) ?? files[0];
  const many = files.length > 1 && kind !== "model";
  return (
    <div className="part-view">
      {many && <SegTabs className="mx-5 mb-3 max-md:mx-4" size="sm" label={`${PART_NAME[kind]} 판`} value={f.url} onChange={setUrl} items={files.map((x) => ({ id: x.url, label: <span className="num">{fileLabel(x, files)}</span> }))} />}
      <EngineeringStudio kind={kind} file={f} all={files} />
      {kind !== "model" && (
        <p className="view-files">{kind === "lab"
          ? <a className="btn-ghost" href={f.url} download title={f.name}><IconDownload className="h-4 w-4" />엑셀 받기</a>
          : <a className="btn-ghost" href={f.url} target="_blank" rel="noreferrer" title={f.name}><IconOpen className="h-4 w-4" />새 창에서 열기</a>}</p>
      )}
    </div>
  );
}

/** 넓은 화면의 슬라이드. 그림 위에는 아무것도 얹지 않는다: 넘기는 단추와 제목은 바로 아래 한 줄에 있다 */
function SlideDeck({ slides, index, onIndex, changed }: { slides: Slide[]; index: number; onIndex: (i: number) => void; changed: number[] }) {
  const i = Math.min(index, slides.length - 1);
  const cur = slides[i];
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const row = strip.current, el = row?.children[i] as HTMLElement | undefined;
    if (row && el) row.scrollTo({ left: el.offsetLeft - (row.clientWidth - el.clientWidth) / 2 });
  }, [i]);
  const go = (n: number) => onIndex(Math.max(0, Math.min(slides.length - 1, n)));
  const onKeyDown = (e: KeyboardEvent) => {
    const to = ({ ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: slides.length - 1 } as Record<string, number>)[e.key];
    if (to === undefined) return;
    e.preventDefault();
    go(to);
  };
  /** 그림이 없는 장은 제목과 내용을 글로 보여 준다 */
  const words = (why = "") => <div className="slides-text"><b>{cur.title}</b><ul>{(cur.bullets ?? []).map((b, n) => <li key={n}>{b}</li>)}</ul>{why && <small>{why}</small>}</div>;
  const tag = (n: number, cls = "") => changed.includes(n) && <span className={`rounded bg-accent-soft px-1 text-meta text-accent-strong ${cls}`} title="앞 판과 달라진 장">변경</span>;
  return (
    <div className="slides" role="group" aria-roledescription="슬라이드" aria-label="발표 슬라이드" onKeyDown={onKeyDown}>
      <div className="slides-stage" tabIndex={0} aria-label={`${cur.slide_no}번 슬라이드. 좌우 방향키로 넘깁니다`}>
        {cur.image_url ? <FileImage src={cur.image_url} alt={`${cur.slide_no}번 슬라이드 ${cur.title}`} lost={words("그림을 불러오지 못해 글로 보여 줍니다.")} /> : words()}
      </div>
      <div className="slides-line">
        <button type="button" className="btn-quiet is-icon" aria-label="이전 슬라이드" disabled={i <= 0} onClick={() => go(i - 1)}><ChevronLeft className="h-5 w-5" strokeWidth={1.75} /></button>
        <b className="num" aria-live="polite">{i + 1} / {slides.length}</b>
        <button type="button" className="btn-quiet is-icon" aria-label="다음 슬라이드" disabled={i >= slides.length - 1} onClick={() => go(i + 1)}><ChevronRight className="h-5 w-5" strokeWidth={1.75} /></button>
        <span className="min-w-0 break-keep">{cur.title}</span>{tag(cur.slide_no)}
      </div>
      <div ref={strip} className="slides-strip no-scrollbar">
        {slides.map((s, n) => (
          <button key={s.slide_no} type="button" aria-label={named(`${s.slide_no}번${changed.includes(s.slide_no) ? " 변경" : ""}`, s.title)} aria-current={n === i ? "true" : undefined} onClick={() => go(n)}>
            {s.image_url ? <FileImage src={s.image_url} alt="" loading="lazy" lost={<span className="num">{s.slide_no}번</span>} /> : <span className="num">{s.slide_no}번</span>}{" "}{tag(s.slide_no, "absolute right-0 top-0")}
          </button>
        ))}
      </div>
      {!cur.image_url && <p className="view-note">서버에 슬라이드 그림을 만드는 도구가 없어 글로 보여 줍니다.</p>}
      {cur.notes && <div className="slides-notes"><h4>발표 노트 · 예상 질문</h4><p>{tie(cur.notes)}</p></div>}
    </div>
  );
}

// ── 산출물이 아직 없을 때 ───────────────────────────────────────────────────
function FirstTasks({ projectId, busy, toast }: { projectId: string; busy: boolean; toast: Toast }) {
  const canRun = useAuth().can("run_commands"); // 맡길 수 없는 사람에게는 무엇이 쌓이는지만 알린다
  const [asked, setAsked] = useState(false);
  const run = async (label: string, prompt: string) => {
    setAsked(true);
    try { await api.command(projectId, prompt); toast(`「${label}」 작업을 맡겼습니다. 끝나면 이 자리에 나타납니다.`, "ok"); }
    catch (e: any) { toast(e.message, "err"); } finally { setAsked(false); }
  };
  return (
    <>
      <Empty art="artifacts" title="아직 산출물이 없습니다">AX에게 일을 맡기면 보고서 · 회로도 · 시뮬레이터 · 발표 자료가 이 자리에 쌓입니다. 입력자료를 먼저 올려 두면 그 자료를 근거로 씁니다.</Empty>
      {canRun && (
        <div className="studio-first">
          <TaskList label="먼저 맡길 일">
            {["research", "integrated", "report"].map((id) => { const a = axById(id)!; return <TaskRow key={id} id={id} title={a.label} detail={a.what} disabled={busy || asked} onRun={() => void run(a.label, a.prompt)} />; })}
          </TaskList>
        </div>
      )}
    </>
  );
}

// ── 승인 ────────────────────────────────────────────────────────────────────
/** 승인을 기다릴 때만 아래에 뜬다. quiet: 목표를 고치는 동안에는 채운 단추가 둘이 되지 않게 승인을 윤곽선으로 낮춘다.
    aside: 좁은 창에서 읽는 칸이 옆에서 열려 있는 동안에는 반쯤 가려지므로 물러난다(쓰던 글은 그대로 남는다) */
function ApprovalBar({ projectId, kind, quiet, aside, toast }: { projectId: string; kind: string; quiet: boolean; aside: boolean; toast: Toast }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const act = async (fn: () => Promise<{ slack_delivery?: { status: string } }>, done: string, fail: string) => {
    setBusy(true);
    try {
      const r = await fn();
      toast(`${done}${r.slack_delivery?.status === "queued" ? " Slack 스레드에도 알립니다." : ""}`, "ok");
      setText("");
    } catch (e: any) { toast(`${fail} ${e.message}`, "err"); } finally { setBusy(false); }
  };
  return (
    <div role="region" aria-label="승인" hidden={aside} className="studio-bar glass-thin fixed inset-x-0 bottom-0 z-sticky border-t border-line px-5 py-3 md:left-[14rem] md:pr-20 lg:left-[16.5rem]">{/* 메뉴를 덮지 않고, 오른쪽 아래 AI 단추 자리를 비운다 */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p className="mr-auto text-sm text-fg-secondary"><Word tone="danger" shape="stop" className="mr-2">{gateWord(kind)}</Word>{gateText(kind)}</p>
        {needsAnswer(kind) ? <button type="button" className={quiet ? "btn-ghost" : "btn-primary"} onClick={() => { requestProjectTab(projectId, "brief"); flashHighlight("dialog-answer"); }}>과제 대화에서 답하기</button> : (
          <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) void act(() => api.revise(projectId, text.trim()), "보완 요청을 보냈습니다. AX가 다시 작업합니다.", "보완 요청을 보내지 못했습니다."); }}>
            <input className="input w-72" aria-label="보완할 점" placeholder="보완할 점 (예: 예산을 1,500만원으로)" value={text} onChange={(e) => setText(e.target.value)} />
            <button type="submit" className="btn-ghost" disabled={busy || !text.trim()}><IconEdit className="h-4 w-4" />보완 요청</button>
            <button type="button" className={quiet ? "btn-ghost" : "btn-primary"} disabled={busy} title="승인하면 다음 단계를 실행하고 Slack 스레드에 알립니다"
              onClick={() => void act(() => api.approve(projectId), "승인했습니다. 다음 단계를 실행합니다.", "승인하지 못했습니다.")}><IconApprove className="h-4 w-4" />승인</button>
          </form>
        )}
      </div>
    </div>
  );
}

// ── 과제 목표 ───────────────────────────────────────────────────────────────
const CHARTER_LABEL: Record<string, string> = {
  core_hypothesis: "핵심 가설", proto_budget_krw: "시제품 예산", target_demo_weeks: "시연 목표", success_kpis: "성공 KPI", regulatory_boundary: "규제 경계",
};
const VERDICT: Record<Estimate["status"], [text: string, tone: WordTone, shape?: "warn" | "stop"]> = {
  OK: ["적합", "muted"], WARNING: ["주의", "warn", "warn"], CONFLICT: ["기준 초과", "danger", "stop"],
};
interface CharterForm { hyp: string; budget: string; weeks: string; reg: string; kpis: KpiRow[] }
const FIELD: Record<string, keyof CharterForm> = { core_hypothesis: "hyp", proto_budget_krw: "budget", target_demo_weeks: "weeks", regulatory_boundary: "reg", success_kpis: "kpis" };
const formOf = (c: Charter): CharterForm => ({
  hyp: c.core_hypothesis ?? "", budget: c.proto_budget_krw?.toString() ?? "", weeks: c.target_demo_weeks?.toString() ?? "", reg: c.regulatory_boundary ?? "", kpis: kpiRows(c.success_kpis),
});
const digits = (s: string) => Number(s.replace(/[,\s]/g, ""));
const charterOf = (f: CharterForm): Charter => ({
  core_hypothesis: f.hyp, proto_budget_krw: f.budget.trim() ? digits(f.budget) : null, target_demo_weeks: f.weeks.trim() ? digits(f.weeks) : null, regulatory_boundary: f.reg, success_kpis: kpiRecord(f.kpis),
});
const showVal = (field: string, v: any): string => {
  if (v === null || v === undefined || v === "") return "비어 있음";
  if (field === "proto_budget_krw") return won(Number(v));
  if (field === "target_demo_weeks") return `${v}주`;
  if (field === "success_kpis") return Object.entries(v).map(([k, x]) => { const { name, unit } = metricName(k); return `${name} ${metricText(x, unit)}`; }).join(", ") || "비어 있음";
  return String(v);
};

function GoalCard({ projectId, diff, lost, tick, toast, onSaved, onOpen, canOpen, onEditing }: {
  projectId: string; diff: SpecDiff; /** 새로 읽지 못한 이유 */ lost: string; tick: number; toast: Toast; onSaved: () => void; onOpen: (type: string) => void; canOpen: (type: string) => boolean; onEditing: (v: boolean) => void;
}) {
  const canEdit = useAuth().can("approve_gates");
  const [edit, setEditState] = useState(false);
  const [deliveryTick, setDeliveryTick] = useState(0);
  const setEdit = (v: boolean) => { setEditState(v); onEditing(v); };
  const card = useRef<HTMLElement>(null);
  useEffect(() => { if (edit) focusFirstField(card.current); }, [edit]);
  const c = diff.charter;
  const list = goals(diff);
  const span = goalSpan(list);
  const started = list.some((g) => g.estimates.length > 0);
  const empty = !c.core_hypothesis && !c.regulatory_boundary && !list.length;
  return (
    <section ref={card} className="card goal-card" aria-label="과제 목표">
      <div className="sec-h">
        <h2>과제 목표</h2>
        <span className="-mr-2 ml-auto flex items-center">
          <NotFresh lost={lost} />
          <HistoryButton entity="project" id={projectId} title="과제 목표" className="btn-quiet" icon />
          {canEdit && !edit && <button type="button" className="btn-quiet" onClick={() => setEdit(true)}><IconEdit className="h-4 w-4" />수정</button>}
        </span>
      </div>
      <SlackDeliveryBar projectId={projectId} tick={tick + deliveryTick} toast={toast} />
      {edit ? <GoalForm projectId={projectId} charter={c} toast={toast} onClose={() => setEdit(false)} onSaved={(failed) => { if (failed) setDeliveryTick((n) => n + 1); setEdit(false); onSaved(); }} /> : empty ? (
        <Empty art="track" compact title="아직 정한 목표가 없습니다" action={canEdit && <button type="button" className="btn-ghost" onClick={() => setEdit(true)}>목표 정하기</button>}>예산과 기간, 성공 기준을 적어 두면 산출물의 추정값을 여기서 바로 견줍니다.</Empty>
      ) : (
        <>
          {c.core_hypothesis && <p className="goal-thesis"><span>핵심 가설</span>{tie(c.core_hypothesis)}</p>}
          <div className="goal-board" style={{ "--goal": `${100 / span}%` } as CSSProperties}>
            {/* 견줄 추정값이 하나도 없으면 빈 눈금을 늘어놓지 않고 목표만 적는다 */}
            {started && <div className="goal goal-axis" aria-hidden><span /><div className="goal-est"><span /><span className="goal-bar"><em>목표</em></span><span /></div></div>}
            {!started && list.map((g) => <div key={g.key} className="goal" data-text><div className="goal-name"><b>{g.name}</b></div><p className="num">{g.target}</p></div>)}
            {started && list.map((g) => (
              <div key={g.key} className="goal" role="group" aria-label={`${g.name}, 목표 ${g.target}`}>
                <div className="goal-name"><b>{g.name}</b><span>목표 {g.target}</span></div>
                <div>
                  {g.estimates.length === 0 && <div className="goal-est" data-none><span className="goal-value">추정 전</span>{g.scale && <span className="goal-bar" aria-hidden />}</div>}
                  {g.estimates.map((e) => {
                    const [text, tone, shape] = VERDICT[e.status];
                    return (
                      <div key={e.key} className="goal-est" data-status={e.status}>
                        <div className="goal-value"><b>{e.text}</b>{canOpen(e.type) ? <button type="button" title="이 값이 나온 산출물 열기" onClick={() => onOpen(e.type)}>{typeName(e.type)}</button> : <span>{typeName(e.type)}</span>}</div>
                        <GoalBar e={e} span={span} scale={g.scale} />
                        <div className="goal-state"><Word tone={tone} shape={shape}>{text}</Word>{e.note && <small>{e.note}</small>}</div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
            {c.regulatory_boundary && <div className="goal" data-text><div className="goal-name"><b>규제 경계</b></div><p>{tie(c.regulatory_boundary)}</p></div>}
          </div>
        </>
      )}
    </section>
  );
}
/** 추정 ÷ 목표. 목표까지는 한 색으로 차고, 넘친 만큼만 판정 색을 입는다. 모자란 KPI 는 목표까지 점선으로 남은 거리를 보인다 */
function GoalBar({ e, span, scale }: { e: Estimate; span: number; scale: boolean }) {
  if (e.ratio === null) return <span className={scale ? "goal-bar" : ""} aria-hidden />;
  return (
    <span className="goal-bar" role="img" aria-label={`목표의 ${Math.round(e.ratio * 100)}%`} data-side={e.ratio > 1 ? "over" : e.status !== "OK" ? "short" : undefined}
      style={{ "--to": `${(Math.min(e.ratio, span) / span) * 100}%` } as CSSProperties}><i /><i /></span>
  );
}

function GoalForm({ projectId, charter, toast, onClose, onSaved }: { projectId: string; charter: Charter; toast: Toast; onClose: () => void; onSaved: (slackFailed: boolean) => void }) {
  // 1.21: 고치기 시작한 시점의 목표(base). 실시간 갱신이 와도 입력 중인 값은 덮어쓰지 않는다
  const [base, setBase] = useState(charter);
  const [form, setForm] = useState(() => formOf(charter));
  // 4.86.0 (ADR 086): 세 값 비교. 내 입력은 서버의 개인 초안에도 남는다
  const [clash, setClash] = useState<EditConflictDetail | null>(null);
  const conflicts = clash?.conflicts ?? [];
  const [busy, setBusy] = useState(false);
  const set = (part: Partial<CharterForm>) => setForm((f) => ({ ...f, ...part }));
  const setKpi = (i: number, part: Partial<KpiRow>) => set({ kpis: form.kpis.map((k, n) => (n === i ? { ...k, ...part } : k)) });
  const bad = (s: string) => s.trim() !== "" && !(digits(s) > 0);
  const changedOutside = JSON.stringify(base) !== JSON.stringify(charter);

  const save = async () => {
    // 내가 바꾼 항목만 보낸다 → 다른 사람이 같은 시각에 다른 항목을 저장해도 서로 지우지 않는다
    const mine = Object.fromEntries(Object.entries(charterOf(form)).filter(([k, v]) => JSON.stringify(v ?? null) !== JSON.stringify((base as any)[k] ?? null))) as Partial<Charter>;
    if (Object.keys(mine).length === 0) { toast("바뀐 항목이 없습니다."); return onClose(); }
    setBusy(true);
    try {
      const res = await api.putCharter(projectId, mine, base);
      const n = Object.keys(res.changed).length;
      const slack = res.slack_delivery?.status;
      if (n) toast(`과제 목표 ${n}개 항목을 저장했습니다.${slack === "failed" ? " Slack 알림은 보내지 못했습니다." : slack === "sent" ? " Slack에도 알렸습니다." : ""}`, slack === "failed" ? "err" : "ok");
      onSaved(slack === "failed");
    } catch (e: any) {
      setBusy(false);
      const d = editConflictOf(e);
      if (d) {
        // 같은 항목을 다른 사람이 먼저 저장 → 처음 값 · 현재 팀 값 · 내 입력을 나란히 보여 주고, 다시 저장하면 내 입력으로 확정
        setClash(d);
        if (d.charter) setBase(d.charter as Charter);
        return;
      }
      toast(`과제 목표를 저장하지 못했습니다. ${e.message}`, "err");
    }
  };
  const keepCurrent = (x: EditConflictItem) => {
    const key = FIELD[x.field];
    if (key) set({ [key]: formOf({ ...charter, [x.field]: x.current } as Charter)[key] });
    setClash((c) => (c ? { ...c, conflicts: c.conflicts.filter((y) => y.field !== x.field) } : c));
  };

  return (
    <form className="goal-form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <MyDraftNote projectId={projectId} kind="charter" targetId={projectId} onLoad={(d) => {
        setForm(formOf({ ...charter, ...d.mine } as Charter));
        if (d.base && Object.keys(d.base).length) setBase({ ...charter, ...d.base } as Charter); // 초안을 쓸 때 본 값과 다시 대조한다
      }} />
      {clash && conflicts.length > 0 ? (
        <EditClash detail={{ ...clash, conflicts: conflicts.map((x) => ({ ...x, label: CHARTER_LABEL[x.field] ?? x.label })) }}
          show={(x, v) => String(showVal(x.field, v))} onUseCurrent={keepCurrent} onClose={onClose} />
      ) : changedOutside && <p className="text-sm text-fg-muted">고치는 사이 다른 사람이 목표를 저장했습니다. 저장하면 내가 바꾼 항목만 반영하고, 같은 항목이면 두 값을 견주어 보여 드립니다.</p>}
      <label className="goal-wide"><span className="label">핵심 가설</span><textarea className="input" rows={2} value={form.hyp} onChange={(e) => set({ hyp: e.target.value })} placeholder="무엇을 하면 무엇이 달라지는지 한 문장으로" /></label>
      <label><span className="label">시제품 예산</span><span className="goal-unit"><input className="input num" inputMode="numeric" value={form.budget} onChange={(e) => set({ budget: e.target.value })} placeholder="20000000" aria-invalid={bad(form.budget) || undefined} /><span>원</span></span>
        <small>{bad(form.budget) ? "숫자로 적어 주세요" : form.budget.trim() ? won(digits(form.budget)) : "정하지 않으면 견주지 않습니다"}</small></label>
      <label><span className="label">시연 목표</span><span className="goal-unit"><input className="input num" inputMode="numeric" value={form.weeks} onChange={(e) => set({ weeks: e.target.value })} placeholder="10" aria-invalid={bad(form.weeks) || undefined} /><span>주</span></span>
        <small>{bad(form.weeks) ? "숫자로 적어 주세요" : "시작부터 시연까지"}</small></label>
      <fieldset className="goal-wide goal-kpis">
        <legend className="label">성공 KPI</legend>
        {form.kpis.map((k, i) => (
          <div key={i}>
            <input className="input" aria-label={`${i + 1}번 지표 이름`} placeholder="예: 표면 온도" value={k.name} onChange={(e) => setKpi(i, { name: e.target.value })} />
            <input className="input num" aria-label={`${k.name || `${i + 1}번 지표`} 목표값`} placeholder="41" value={k.value} onChange={(e) => setKpi(i, { value: e.target.value })} />
            <input className="input" aria-label={`${k.name || `${i + 1}번 지표`} 단위`} placeholder="단위" value={k.unit} onChange={(e) => setKpi(i, { unit: e.target.value })} />
            <button type="button" className="btn-quiet is-icon" title="지표 빼기" aria-label={`${k.name || `${i + 1}번 지표`} 빼기`} onClick={() => set({ kpis: form.kpis.filter((_, n) => n !== i) })}><Trash2 className="h-4 w-4" strokeWidth={1.75} /></button>
          </div>
        ))}
        <button type="button" className="btn-quiet -ml-2" onClick={() => set({ kpis: [...form.kpis, { name: "", value: "", unit: "" }] })}><Plus className="h-4 w-4" />지표 추가</button>
      </fieldset>
      <label className="goal-wide"><span className="label">규제 경계</span><textarea className="input" rows={2} value={form.reg} onChange={(e) => set({ reg: e.target.value })} placeholder="지켜야 할 규격, 쓰지 않을 표현" /></label>
      <div className="goal-wide goal-end"><small>저장하면 과제 Slack 스레드에 알립니다</small>
        <button type="button" className="btn-ghost" onClick={onClose}>취소</button>
        <button type="submit" className="btn-primary" disabled={busy || bad(form.budget) || bad(form.weeks)}>{conflicts.length ? "내 입력으로 저장" : "저장"}</button></div>
    </form>
  );
}
