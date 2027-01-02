// Platform 1.11.0 아이디어방 — 과제 자유의견 · 내 AI 제안서
//  팀원 누구나 의견과 자료(그림 · 문서 · PPT · PDF · 표)를 올린다 → 올린 사람의 개인 AI(내 PC 구독)가 정리한다
//  → 누구든 자기 개인 AI로 「제안서 초안」을 쓴다(버전이 쌓인다) → 팀장이 정식 프로젝트로 등록하면 리서치 · 전문 에이전트가 이어 받는다.
//  팀 API 키로 대신 돌리지 않는다. 내 AI가 준비되지 않으면 의견은 저장만 하고 「내 AI 연결」로 안내한다.
// Platform 1.14.0: 읽는 중에 새 의견이 오면 스크롤을 건드리지 않고 「새 의견 N개」로 알린다(누르면 그 자리로).
//  초안에 "보낸" 의견(note_ids = 요청 시점 의견)을 원문으로 다시 찾을 수 있다. 서버는 보낸 의견만 기록하므로 본문에 담겼다고 단정하지 않는다.
//  넓은 화면은 제안서 · 의견을 나란히, 좁은 화면은 탭으로 바꾼다(두 칸 모두 그대로 살아 있어 입력 중인 글 · 고른 버전이 보존된다).
// Platform 1.15.0: 새 버전이 완성되면 제목줄(버전)을 먼저 보여 주되, 다른 의견을 읽는 중이면 초점을 뺏지 않고 「vN 초안 보기」로 알린다.
//  작성이 실패하면 보냈던 요청 글을 입력칸에 되살리고 오류와 「다시 시도」를 입력칸 바로 위에 둔다.
//  좁은 화면 탭은 탭마다 스크롤 위치를 기억해 돌아오면 같은 자리다.
// Platform 4.30.0 (ADR 050): 진행 단계는 과제 계기판과 같은 레일(IdeaCourse)로 과제 머리에 놓인다. 본문의 [의견 #번호] 는 「최유나 의견」 이름표가 되어
//  누르면 읽던 글은 그대로 두고 오른쪽 의견만 그 자리로 간다. 넓은 화면의 의견 칸은 글을 읽는 동안 옆에 머문다.
//  다녀간 뒤 올라온 의견은 「새 의견」으로 보인다(마지막으로 본 번호만 이 브라우저에 남긴다).
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useRef, useState, type MutableRefObject, type ReactNode } from "react";
import type { Components } from "react-markdown";
import { ArrowDown, ChevronDown, Paperclip, Send, Trash2, X } from "lucide-react";
import { IconImage, IconRefresh, IconReport, IconStage } from "./icons/AxIcons";
import { OpticalPrism } from "./fx";
import { prefersReducedMotion, revealElement } from "../lib/motion";
import { pageScroll, scrollPage } from "../lib/viewState";
import { api, fmtNear, fmtTime, type BusEvent, type IdeaDraft, type IdeaNote, type IdeaRoom } from "../api/client";
import { citeName, citedIds, doneDrafts, ideaPath, noteAuthor, noteLead, noteLink, plainLine, withCites, type IdeaPath, type NoteLink } from "../lib/idea";
import { sentence } from "../lib/dialogText";
import { buildIdeaTimeline, lineDiff, type TimelineEntry } from "../lib/ideaTimeline";
import { ask } from "../lib/ask";
import { tie } from "../lib/text";
import { sizeText } from "../lib/library";
import type { IdeaData } from "../hooks/useIdeaRoom";
import CourseView, { Fact, type CourseNext } from "./CourseView";
import FileImage from "./FileImage";
import LoadState, { LoadFail, STALE } from "./LoadState";
import Markdown from "./Markdown";
import { Disclosure, Fold } from "./motion";
import { PersonAvatar, PersonTag } from "./People";
import { Empty, Word } from "./ui";
import AiWorking from "./AiWorking";
import PhotoLightbox from "./PhotoLightbox";
import { PersonalGlyph, providerName } from "./AiSignals";
import { SegTabs } from "./SegTabs";
import { VersionPick } from "./VersionStrip";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
/** 머리의 계기판에서 갈 수 있는 자리: 의견 적기 · 의견 목록 · 제안서 · 의견 하나(번호) */
export type IdeaSpot = "compose" | "notes" | "draft" | number;

const MAX_FILES = 6;
const MAX_BYTES = 15 * 1024 * 1024;
const ACCEPT = ".png,.jpg,.jpeg,.gif,.webp,.pdf,.ppt,.pptx,.doc,.docx,.xls,.xlsx,.hwp,.hwpx,.txt,.md,.csv";
const WIDE = "(min-width: 1280px)";
const HINT = "수동 승인 모드에서는 PC의 Connect 알림을 확인하세요";
const aiName = (p: string) => providerName(p) || "개인 AI";
const readAsDataUrl = (f: File) => new Promise<string>((ok, bad) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result));
  r.onerror = () => bad(new Error(`${f.name}을(를) 읽지 못했습니다.`));
  r.readAsDataURL(f);
});

/** 적던 글. 다른 탭에 다녀와도 남지만, 연구 내용이라 브라우저 저장소에는 두지 않고 이 창이 열려 있는 동안만 기억한다 */
const kept = new Map<string, string>();
function useKept(key: string) {
  const [v, setV] = useState(() => kept.get(key) ?? "");
  useEffect(() => { if (v) kept.set(key, v); else kept.delete(key); }, [key, v]);
  return [v, setV] as const;
}

/** 마지막으로 본 의견 번호. 숫자 하나만 이 브라우저에 남긴다 */
const seenKey = (pid: string) => `rdax.idea.seen.${pid}`;
const lastSeen = (pid: string) => { try { return Number(localStorage.getItem(seenKey(pid))) || 0; } catch { return 0; } };
const keepSeen = (pid: string, id: number) => { try { if (id > lastSeen(pid)) localStorage.setItem(seenKey(pid), String(id)); } catch { /* 저장하지 못하면 다음 방문의 「새 의견」 표시만 빠진다 */ } };

const canceled = (e: { button: number; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean }) => e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey;

// ── 진행 경로 ────────────────────────────────────────────────────────────────

/** 아이디어방의 진행 경로: 의견 → 정리 → 제안서 초안, 끝에는 정식 프로젝트 등록. 과제 머리에 놓이고 과제 계기판과 같은 그림이다 */
export function IdeaCourse({ data, mobile = false, busy = false, track = "", onGo, onPromote }: {
  data: IdeaData; mobile?: boolean; busy?: boolean; /** 개요서가 추천한 트랙 */ track?: string; onGo: (to: IdeaSpot) => void; /** 등록할 수 있는 사람에게만 */ onPromote?: () => void;
}) {
  const { room, lost } = data;
  if (!room) return lost ? null : <div className="course-wait" role="status">진행 단계를 불러오는 중입니다.</div>;
  const p = ideaPath(room), n = room.notes.length, rest = room.notes.find((x) => x.status !== "done");
  const facts: ReactNode[] = [
    n ? <><Fact name="의견"><span className="num">{n}개</span></Fact><Fact name="참여"><span className="num">{p.people}명</span></Fact>
      {p.last && <Fact name="최근" wide><span className="idea-by"><PersonTag email={p.last.author_email} name={noteAuthor(p.last)} /><span className="num text-fg-muted">{fmtNear(p.last.created_at)}</span></span></Fact>}</>
      : <Fact name="올릴 수 있는 것" wide>생각, 사진, 문서, 표. 팀원 누구나 올립니다</Fact>,
    n ? <><Fact name="정리된 의견"><span className="num">{p.digested} / {n}개</span></Fact>
      {p.running.length > 0 && <Fact name="정리 중"><span className="num">{p.running.length}개</span></Fact>}
      {p.stopped.length > 0 ? <Fact name="멈춤" wide><span className="num">{p.stopped.length}개</span></Fact> : <Fact name="정리하는 AI" wide>올린 사람의 개인 AI</Fact>}</>
      : <Fact name="정리하는 AI" wide>올린 사람의 개인 AI가 의견과 자료를 읽습니다</Fact>,
    p.latest ? <><Fact name="최신"><span className="num">v{p.version}</span></Fact><Fact name="작성"><PersonTag email={p.latest.author_email} name={noteAuthor(p.latest)} /></Fact>
      <Fact name="보낸 의견" wide><span className="num">{p.latest.note_ids.length || p.latest.note_count}개</span>{p.later.length > 0 && <span className="num text-fg-muted"> · 요청 뒤 {p.later.length}개 더 올라옴</span>}</Fact></>
      : <Fact name="쓰는 AI" wide>누구든 자기 개인 AI로 씁니다. 버전이 쌓입니다</Fact>,
  ];
  const next: CourseNext | null = p.at === 0 ? { label: "의견 올리기", go: () => onGo("compose") }
    : p.at === 1 ? { label: p.running.length ? "정리 중인 의견 보기" : "정리할 의견 보기", go: () => onGo(rest?.id ?? "notes") }
    : p.at === 2 ? (p.writing ? null : { label: "제안서 초안 쓰기", go: () => onGo("draft") })
    : onPromote ? { label: "정식 프로젝트 등록", primary: !p.writing, go: onPromote } : null;
  const spots: IdeaSpot[] = ["notes", rest?.id ?? "notes", "draft"];
  return (
    <CourseView kind="idea" mobile={mobile} at={p.at} disabled={busy && p.at === 3} next={next} onStop={(i) => onGo(spots[i])}
      label={`아이디어방 진행 단계: 의견 ${n}개, 정리 ${p.digested}개, 제안서 ${p.version ? `v${p.version}` : "없음"}`}
      stops={p.steps.map((s, i) => ({ key: s.key, label: s.label, state: s.state, word: s.word, sub: s.sub, facts: facts[i] }))}
      goal={{ icon: IconStage, title: "정식 프로젝트 등록", sub: track || "팀장이 등록합니다", run: onPromote }}
      end={{ title: "정식 프로젝트 등록", state: p.at < 3 ? "보통 제안서 초안이 나온 뒤에 등록합니다" : onPromote ? "등록할 차례입니다" : "팀장이 등록하면 시작합니다",
        facts: <>{track && <Fact name="추천 트랙">{track}</Fact>}<Fact name="등록하면" wide>리서치 · 전문 에이전트가 제안서를 이어 받습니다</Fact></> }} />
  );
}

// ── 발전 과정 ────────────────────────────────────────────────────────────────

/** 1.23.0: 서버에 남은 시각으로만 만든 시간순 팀 기록. 새로 생긴 항목만 잠깐 강조하고 화면을 움직이지 않는다 */
function timelineText(e: TimelineEntry): { head: ReactNode; meta: (string | false | undefined)[] } {
  const docs = (e.files ?? 0) - (e.photos ?? 0);
  switch (e.kind) {
    case "note": return { head: `의견 #${e.noteId}`, meta: [!!e.photos && `사진 ${e.photos}장`, docs > 0 && `파일 ${docs}개`] };
    case "digest": return { head: `의견 #${e.noteId} ${aiName(e.provider ?? "")} 정리`, meta: [] };
    case "request": return { head: `제안서 v${e.version} 요청`, meta: [!!e.noteCount && `의견 ${e.noteCount}개를 요청에 보냄`] };
    case "draft": return { head: `제안서 v${e.version} 완성`, meta: [e.diff && `v${e.diff.base}보다 +${e.diff.added}줄 −${e.diff.removed}줄`] };
    default: return { head: <Word tone="danger" shape="stop">제안서 v{e.version} 쓰지 못함</Word>, meta: [] };
  }
}
function IdeaTimeline({ room, onJump, onShowDraft }: { room: IdeaRoom | null; onJump: (id: number) => void; onShowDraft: () => void }) {
  const items = useMemo(() => buildIdeaTimeline(room), [room]);
  const seen = useRef<Set<string> | null>(null);
  const [fresh, setFresh] = useState<string[]>([]);
  const [all, setAll] = useState(false);
  useEffect(() => {
    if (!room) return;
    if (!seen.current) { seen.current = new Set(items.map((i) => i.key)); return; }
    const added = items.filter((i) => !seen.current!.has(i.key)).map((i) => i.key);
    added.forEach((k) => seen.current!.add(k));
    if (added.length) setFresh((f) => [...f, ...added]);
  }, [items, room]);
  if (!items.length) return null;
  const authors = new Set(items.filter((i) => i.kind === "note").map((i) => i.who)).size;
  const shown = all ? items : items.slice(-6);
  return (
    <section className="card idea-past" aria-label="발전 과정">
      <Disclosure lazy summary={<span className="idea-past-h"><b>발전 과정</b><span className="num">기록 {items.length}건</span><span className="num">의견 참여 {authors}명</span></span>}>
        {items.length > shown.length && <button type="button" className="btn-quiet idea-more" onClick={() => setAll(true)}>이전 기록 {items.length - shown.length}건 더 보기</button>}
        <ol className="idea-log" aria-label="아이디어 발전 과정(시간순)">
          {shown.map((e) => {
            const { head, meta } = timelineText(e);
            const go = e.noteId ? () => onJump(e.noteId!) : e.kind === "draft" ? onShowDraft : undefined;
            const body = <><time className="num" dateTime={e.at}>{fmtTime(e.at)}</time><span>{e.who}</span>
              <span><b>{head}</b>{meta.filter(Boolean).map((m) => <span key={String(m)} className="num">{m}</span>)}{e.text && <span className="idea-log-text">{e.kind === "digest" ? plainLine(e.text) : e.text}</span>}</span></>;
            return <li key={e.key} className={fresh.includes(e.key) ? "is-changed" : ""}>{go ? <button type="button" onClick={go}>{body}</button> : <div>{body}</div>}</li>;
          })}
        </ol>
        <p className="part-note">의견 · 정리 · 초안의 시각입니다. 정식 프로젝트 등록과 이름 변경은 「변경 이력」 탭에 남습니다.</p>
      </Disclosure>
    </section>
  );
}

// ── 자유의견 ─────────────────────────────────────────────────────────────────

/** 내 AI가 준비되지 않았을 때 무엇을 해야 하는지. 서버가 준 문장 그대로이고, 문장 안의 화면 이름이 곧 링크다 */
const PAGE = "내 AI 연결";
function NeedAi({ room }: { room: IdeaRoom }) {
  const { label, reason } = room.my_llm, at = label.indexOf(PAGE), link = <a className="link" href="#models">{PAGE}</a>;
  if (reason === "login") return <>{label}</>; // 팀원 계정이 아니면 그 화면에서 할 일이 없다
  return at < 0 ? <>{label} {link}</> : <>{label.slice(0, at)}{link}{label.slice(at + PAGE.length)}</>;
}

interface Inbox { add: (files: File[]) => void; say: (text: string) => void }

function Composer({ projectId, room, primary, toast, onDone, area, inbox }: {
  projectId: string; room: IdeaRoom; primary: boolean; toast: Toast; onDone: () => void;
  area: MutableRefObject<HTMLTextAreaElement | null>; /** 밖에서 넣기: 의견 칸에 놓은 파일, 개요서에서 고른 질문 */ inbox: MutableRefObject<Inbox>;
}) {
  const [text, setText] = useKept(`note:${projectId}`);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const add = (list: File[]) => {
    const next = [...files];
    for (const f of list) {
      if (f.size > MAX_BYTES) { toast(`${f.name}: 15MB 이하만 올릴 수 있습니다.`, "err"); continue; }
      if (next.length >= MAX_FILES) { toast(`자료는 한 번에 ${MAX_FILES}개까지입니다.`, "err"); break; }
      next.push(f);
    }
    setFiles(next);
  };
  useEffect(() => { inbox.current = { add, say: (t) => setText((v) => `${v.trim() ? `${v.trimEnd()}\n\n` : ""}${t}\n`) }; });
  const send = async () => {
    setBusy(true);
    try {
      const payload = await Promise.all(files.map(async (f) => ({ name: f.name, data_url: await readAsDataUrl(f) })));
      const r = await api.addIdeaNote(projectId, { text: text.trim(), files: payload });
      toast(r.digesting ? "올렸습니다. 내 AI가 정리합니다." : "올렸습니다. 내 AI를 연결하면 정리할 수 있습니다.", "ok");
      setText(""); setFiles([]); onDone();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  return (
    <div className="idea-compose">
      <textarea ref={area} className="input" rows={2} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} aria-label="자유의견"
        placeholder="아이디어, 자료 설명, 반론을 자유롭게 적으세요. 그림 · 문서 · PPT · PDF를 끌어 놓아도 됩니다." />
      {files.length > 0 && (
        <ul className="win-files">
          {files.map((f, i) => (
            <li key={i + f.name}>{f.type.startsWith("image/") ? <IconImage className="h-4 w-4" /> : <IconReport className="h-4 w-4" />}<p>{f.name}<small className="num">{sizeText(f.size)}</small></p>
              <button type="button" className="btn-quiet is-icon" aria-label={`${f.name} 빼기`} disabled={busy} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="h-4 w-4" /></button></li>
          ))}
        </ul>
      )}
      <div className="idea-compose-end">
        <button type="button" className="btn-quiet" disabled={busy} onClick={() => input.current?.click()}><Paperclip className="h-4 w-4" />자료 첨부</button>
        <input ref={input} type="file" multiple accept={ACCEPT} className="sr-only" aria-label="첨부할 자료 파일" tabIndex={-1} onChange={(e) => { add(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
        <button type="button" className={primary ? "btn-primary" : "btn-ghost"} disabled={busy || (!text.trim() && !files.length)} onClick={() => void send()}>{busy ? "올리는 중" : "의견 올리기"}</button>
      </div>
      <p>{room.my_llm.ready ? <>올리면 {room.my_llm.label}가 정리합니다.</> : room.my_llm.reason === "login" ? "의견은 바로 저장됩니다. 정리는 팀원 계정으로 로그인해야 할 수 있습니다."
        : <>의견은 바로 저장됩니다. 정리는 <a className="link" href="#models">내 AI</a>가 연결되면 할 수 있습니다.</>}</p>
    </div>
  );
}

function NoteItem({ n, projectId, progress, canModerate, toast, reload, flash, fresh, versions, link, version, open, onToggle, onCite }: {
  n: IdeaNote; projectId: string; progress: BusEvent[]; canModerate: boolean; toast: Toast; reload: () => void;
  /** 방금 올라옴(잠깐 표시) */ flash: boolean; /** 다녀간 뒤 올라온 남의 의견 */ fresh: boolean; /** 이 의견을 보낸 초안들 */ versions: number[];
  /** 보고 있는 초안과의 사이 */ link?: NoteLink; version: number; open: boolean; onToggle: () => void; /** 본문의 인용으로 */ onCite: () => void;
}) {
  const id = useId();
  const [shot, setShot] = useState(-1);
  const began = useRef(0);
  const running = n.status === "running";
  if (!running) began.current = 0;
  else if (!began.current) { const at = Date.parse(n.created_at); began.current = Date.now() - at < 600_000 ? at : Date.now(); } // 올리자마자 정리하면 올린 때부터 잰다
  const act = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); toast(ok, "ok"); reload(); } catch (e: any) { toast(e.message, "err"); } };
  const remove = async () => {
    if (await ask({ title: "이 의견을 삭제할까요?", body: "팀 의견 기록에서 사라집니다. 이미 만든 초안은 그대로 남습니다.", ok: "삭제", danger: true })) void act(() => api.deleteIdeaNote(projectId, n.id), "지웠습니다.");
  };
  const digest = () => void act(() => api.digestIdeaNote(projectId, n.id), "내 AI로 정리를 시작했습니다.");
  const images = n.files.filter((f) => f.kind === "image"), docs = n.files.filter((f) => f.kind !== "image");
  const who = noteAuthor(n), text = n.body.trim();
  const shared = !!n.snapshot_id; // 4.91.0 (단위 07): 개인방에서 고른 문장 · 그림 영역만 보낸 사본. AI 정리 대상이 아니다
  const old = versions.filter((v) => v !== version || link !== "cited");
  return (
    <li id={`opinion-${n.id}`} data-note={n.id} data-open={open || undefined} className={`opinion ${flash ? "is-changed" : ""}`}>
      <PersonAvatar name={who} size={24} me={n.mine} />
      <div className="opinion-main">
        <button type="button" className="opinion-head" aria-expanded={open} aria-controls={id} onClick={onToggle}>
          <b>{who}</b><span className="num">#{n.id}</span><time className="num" dateTime={n.created_at}>{fmtNear(n.created_at)}</time>{fresh && <Word tone="accent" shape="ok">새 의견</Word>}
          {shared && <Word tone="muted">S-{n.snapshot_id} · 제안자가 제공한 발췌본</Word>}{n.parent_note_id ? <span className="num">#{n.parent_note_id}에 붙임</span> : null}
          {n.withdrawn_at && <Word tone="warn">제안자가 철회</Word>}
          <ChevronDown className="roster-turn h-4 w-4" aria-hidden />
        </button>
        {shared && open ? <div className="opinion-text markdown text-sm"><Markdown>{text}</Markdown></div>
          : <p className="opinion-text" data-none={!text || undefined}>{tie(open ? text || "글 없이 자료만 올렸습니다." : shared ? plainLine(text) : noteLead(n))}</p>}
        {!open && (
          <span className="shelf-meta">
            {images.length > 0 && <span className="num">사진 {images.length}장</span>}{docs.length > 0 && <span className="num">파일 {docs.length}개</span>}
            {shared ? <span>공유 사본</span> : running ? !n.mine && <Word tone="run" shape="run">정리 중</Word> : n.status === "error" ? <Word tone="warn" shape="warn">정리 멈춤</Word> : n.status === "waiting" ? <span>정리 전</span> : <span>{aiName(n.provider)} 정리</span>}
            {link === "cited" ? <span className="num">v{version}에 인용</span> : link === "later" && <span className="num">v{version} 요청 뒤</span>}
          </span>
        )}
        {running && n.mine && <AiWorking projectId={projectId} source="personal" title="의견을 정리하는 중" events={progress} since={began.current} hint={HINT} className="mt-2" />}
        <Fold id={id} open={open} lazy>
          <div className="opinion-more">
            {images.length > 0 && (
              <div className="opinion-photos">
                {images.map((f, i) => ( // 1.23.0: 누르면 같은 화면에서 크게 본다. Ctrl·가운데 버튼은 기존처럼 새 탭
                  <a key={f.stored} href={f.url} target="_blank" rel="noreferrer" title={`${f.name} 크게 보기`} onClick={(e) => { if (canceled(e)) return; e.preventDefault(); setShot(i); }}><FileImage src={f.url} alt={f.name} loading="lazy" lost={<span className="opinion-lost">{f.name}</span>} /></a>
                ))}
              </div>
            )}
            {docs.length > 0 && <ul className="opinion-files">{docs.map((f) => <li key={f.stored}><IconReport className="h-4 w-4" /><a href={f.url}>{f.name}</a><span className="num">{sizeText(f.bytes)}</span></li>)}</ul>}
            {!shared && n.status === "done" && n.digest && (
              <div className="opinion-digest"><p><PersonalGlyph size={14} state="done" title="개인 AI가 정리" />{aiName(n.provider)} 정리</p><div className="markdown text-sm"><Markdown>{n.digest}</Markdown></div></div>
            )}
            {running && !n.mine && <p className="opinion-say"><Word tone="run" shape="run">정리 중</Word><span>{who}님의 개인 AI가 읽고 있습니다.</span></p>}
            {n.status === "error" && <p className="opinion-say"><Word tone="warn" shape="warn">정리 멈춤</Word><span>{sentence(n.error) || "이유를 받지 못했습니다."}{!n.mine && " 다시 정리는 올린 분만 할 수 있습니다."}</span></p>}
            {n.status === "waiting" && <p className="opinion-say">{n.mine ? "아직 정리하지 않았습니다." : "올린 분의 개인 AI로 정리를 기다립니다."}</p>}
            <div className="talk-acts">
              {n.mine && (n.status === "waiting" || n.status === "error") && <button type="button" onClick={digest}><IconRefresh className="h-4 w-4" />{n.status === "error" ? "다시 정리" : "내 AI로 정리"}</button>}
              {link === "cited" && <button type="button" onClick={onCite}>v{version} 본문에서 보기</button>}
              {old.length > 0 && <span className="num">{old.map((v) => `v${v}`).join(", ")} 요청에 보냄</span>}
              {link === "later" && <span className="num">v{version} 요청 뒤에 올라옴</span>}
              {((n.mine && !shared) || canModerate) && <button type="button" className="ml-auto" aria-label="의견 지우기" title="의견 지우기" onClick={() => void remove()}><Trash2 className="h-4 w-4" /></button>}
            </div>
          </div>
        </Fold>
        {shot >= 0 && <PhotoLightbox images={images.map((f) => ({ url: f.url, name: f.name }))} index={shot} onIndex={setShot} onClose={() => setShot(-1)} />}
      </div>
      {!open && images[0] && <FileImage className="opinion-thumb" src={images[0].url} alt="" loading="lazy" lost={null} />}
    </li>
  );
}

// ── 제안서 초안 ──────────────────────────────────────────────────────────────

const REL: Record<NoteLink, string> = { cited: "본문에 인용", sent: "요청에 보냄", later: "요청 뒤" };

/** 이 초안과 의견의 사이. 접힌 줄에서 몇 개가 쓰였는지, 펼치면 의견마다 */
function Relations({ room, shown, cited, onJump }: { room: IdeaRoom; shown: IdeaDraft; cited: number[]; onJump: (id: number) => void }) {
  const rel = room.notes.map((n) => ({ n, link: noteLink(shown, n, cited) }));
  const count = (k: NoteLink) => rel.filter((r) => r.link === k).length;
  const gone = new Set([...cited, ...shown.note_ids].filter((id) => !room.notes.some((n) => n.id === id))).size;
  if (!rel.length) return null;
  const used = count("cited"), later = count("later");
  return (
    <Disclosure lazy className="idea-rel" summary={<span className="idea-rel-h">
      {rel.length <= 24 && <span className="item-ticks" aria-hidden>{rel.map((r) => <i key={r.n.id} data-on={r.link === "cited" || undefined} />)}</span>}
      <span className="num">{used ? <>의견 {rel.length}개 가운데 <b>{used}개</b>를 본문에 인용</> : <>의견 {rel.length}개, 본문에 인용 표시 없음</>}</span>
      {later > 0 && <span className="num text-fg-muted">{later}개는 요청 뒤에 올라옴</span>}</span>}>
      <ul className="idea-log">
        {rel.map(({ n, link }) => (
          <li key={n.id}><button type="button" onClick={() => onJump(n.id)}><span className={link === "cited" ? "text-accent" : ""}>{REL[link]}</span><span>{noteAuthor(n)}</span><span className="idea-log-one">{noteLead(n)}</span></button></li>
        ))}
      </ul>
      <p className="part-note">{gone > 0 && `보낸 의견 가운데 ${gone}개는 그 뒤에 삭제됐습니다. `}보낸 의견이 어떻게 담겼는지는 본문에서 확인하세요.</p>
    </Disclosure>
  );
}

/** 1.22.0: 내용 확인이 필요한 첨부가 있을 때만 한 줄. 누르면 그 의견으로 간다 */
function UnreadFiles({ room, onJump }: { room: IdeaRoom; onJump: (id: number) => void }) {
  const list = room.attachments?.unread ?? [];
  if (!list.length) return null;
  return (
    <div className="dlg-wait"><Word tone="warn" shape="warn">읽지 않은 자료 {list.length}개</Word>
      <span title={list.map((u) => `${u.name} (${u.reason})`).join("\n")}>{list[0].name}{list.length > 1 && ` 외 ${list.length - 1}개`}, {list[0].reason}. 초안에는 빠졌다는 사실만 적힙니다.</span>
      <button type="button" className="btn-quiet" onClick={() => onJump(list[0].note_id)}>의견 보기</button></div>
  );
}

/** 본문의 「최유나 의견」 이름표가 읽는 의견들. 그리는 부품은 늘 같은 하나라, 새 의견이 와도 초점이 선 이름표를 새로 끼우지 않는다 */
const Cites = createContext<{ notes: IdeaNote[]; onJump: (id: number) => void }>({ notes: [], onJump: () => {} });
function Cite({ href = "", children }: { href?: string; children?: ReactNode }) {
  const { notes, onJump } = useContext(Cites);
  const id = Number(/^#opinion-(\d+)$/.exec(href)?.[1] ?? 0);
  if (!id) return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
  const n = notes.find((x) => x.id === id);
  return n ? <button type="button" className="idea-cite" data-cite={id} title={noteLead(n).slice(0, 120)} onClick={() => onJump(id)}>{citeName(id, notes)}</button> : <span className="idea-cite" data-gone>{citeName(id, notes)}</span>;
}
const MARKS: Components = { a: Cite };

function DraftPane({ projectId, room, path, shown, cited, onPick, primary, progress, toast, reload, onJump, onReady }: {
  projectId: string; room: IdeaRoom; path: IdeaPath; /** 보고 있는 판 */ shown?: IdeaDraft; cited: number[]; onPick: (id: number | null) => void; /** 이 화면에서 채운 단추인가 */ primary: boolean;
  progress: BusEvent[]; toast: Toast; reload: () => void; onJump: (id: number) => void;
  /** 내가 요청한 새 버전이 완성됐는데 제목줄이 화면 밖일 때 부른다(초점은 옮기지 않는다) */
  onReady: (version: number) => void;
}) {
  const done = useMemo(() => doneDrafts(room.drafts), [room]);
  const { writing: running, failed, later, version: latest } = path, { notes, my_llm: ai } = room;
  const [feedback, setFeedback] = useKept(`ask:${projectId}`);
  const [sending, setSending] = useState(false);
  const [since, setSince] = useState(() => Date.now());
  const [older, setOlder] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null), head = useRef<HTMLDivElement>(null);
  // 1.15.0: 내가 보낸 요청 — 결과(새 버전 · 실패)가 오면 한 번만 처리한다
  const asked = useRef<{ after: number; after_ts: number; text: string } | null>(null);
  const [fresh, setFresh] = useState(0);
  const [lostText, setLostText] = useState<string | null>(null);
  useEffect(() => {
    const a = asked.current;
    if (!a) return;
    if (latest > a.after) {
      asked.current = null;
      setLostText(null);
      onPick(null);
      setFresh(latest);
      const r = head.current?.getBoundingClientRect();
      const inView = !!r && r.width > 0 && r.bottom > 0 && r.top < window.innerHeight;
      if (!inView) onReady(latest);
    } else if (failed && !running && Date.parse(failed.created_at) >= a.after_ts) {
      asked.current = null;
      setLostText(a.text);
      setFeedback((f) => f || a.text);
    }
  }, [room, latest, failed, running, onReady, onPick, setFeedback]);
  const start = async () => {
    if (sending || running || !ai.ready) return;
    const text = feedback.trim();
    setSending(true); setSince(Date.now()); setLostText(null);
    try {
      asked.current = { after: latest, after_ts: Date.now() - 5000, text };
      await api.ideaDraft(projectId, text, done[0]?.id);
      setFeedback("");
      onPick(null);
      toast("팀 의견을 모아 제안서를 작성합니다.", "ok");
    } catch (e: any) {
      asked.current = null;
      setLostText(text);
      toast(e.message, "err");
    } finally { setSending(false); reload(); }
  };
  const busyLabel = sending ? "요청 보내는 중…" : running ? "작성 중…" : "";
  const prev = shown && done.find((d) => (d.version ?? 0) < (shown.version ?? 0));
  const diff = useMemo(() => (prev && shown ? lineDiff(prev.content_md, shown.content_md) : null), [prev, shown]);
  const body = useMemo(() => withCites(shown?.content_md ?? "", notes), [shown, notes]);
  const cites = useMemo(() => ({ notes, onJump }), [notes, onJump]);
  const turns = [...done].reverse(), talk = turns.length > 1 || !!turns[0]?.feedback, hidden = older ? 0 : Math.max(0, turns.length - 4);
  const old = !!shown && shown.id !== done[0]?.id;
  const toAsk = () => { if (old) onPick(null); requestAnimationFrame(() => { revealElement(area.current ?? document.getElementById(`draft-ask-${projectId}`)); }); };

  const failure = lostText !== null ? (
    <div role="alert" className="dlg-wait"><Word tone="danger" shape="stop">초안을 쓰지 못했습니다</Word>
      <span>{sentence(failed?.error ?? "") || "요청을 보내지 못했습니다."}{lostText && " 적은 글은 아래에 그대로 있습니다."}</span>
      <button type="button" className="btn-ghost" disabled={!!busyLabel || !ai.ready} onClick={() => void start()}><IconRefresh className="h-4 w-4" />다시 시도</button></div>
  ) : failed && !running && (
    <div className="dlg-wait"><Word tone="danger" shape="stop">마지막 요청은 쓰지 못했습니다</Word><span>{sentence(failed.error) || "이유를 받지 못했습니다."}</span>
      {failed.feedback && !feedback && done.length > 0 && <button type="button" className="btn-quiet" onClick={() => { setFeedback(failed.feedback); area.current?.focus(); }}>요청 글 가져오기</button>}</div>
  );
  const working = running && <AiWorking projectId={projectId} source="personal" who={running.author_email === room.me ? "" : noteAuthor(running)} title={`제안서 v${latest + 1} 쓰는 중`} events={progress}
    since={Math.min(since, Date.parse(running.created_at) || since)} hint={running.author_email === room.me ? HINT : "다 쓰면 여기에서 바로 볼 수 있습니다"} />;

  return (
    <section className="card idea-draft" aria-label="제안서 초안">
      <div ref={head} id={`draft-head-${projectId}`} tabIndex={-1} key={fresh && shown?.version === fresh ? `f${fresh}` : "h"} className={`sec-h ${fresh && shown?.version === fresh ? "is-changed" : ""}`}>
        <h2>제안서 초안</h2>
        {shown && <div className="sec-acts">
          <VersionPick label="제안서" value={String(shown.id)} onChange={(v) => onPick(Number(v))} items={done.map((d) => ({ id: String(d.id), name: `v${d.version}` }))} />
          {busyLabel ? <Word tone="run" shape="run">{busyLabel}</Word> : <button type="button" className="btn-quiet" onClick={toAsk}>고쳐 쓰기</button>}
        </div>}
      </div>
      {shown ? (
        <>
          <div className="reader-notes">
            <p className="text-fg-muted"><PersonTag email={shown.author_email} name={noteAuthor(shown)} className="text-fg-secondary" /><span>{aiName(shown.provider)}로 작성</span><time className="num" dateTime={shown.finished_at || shown.created_at}>{fmtNear(shown.finished_at || shown.created_at)}</time>
              {prev && diff && <span className="num">v{prev.version}보다 +{diff.added}줄 −{diff.removed}줄</span>}</p>
            <Relations room={room} shown={shown} cited={cited} onJump={onJump} />
            {(!!shown.excluded_files?.length || !!shown.analyzed_after) && <p className="text-fg-muted">{!!shown.excluded_files?.length && <span className="num">그때 읽지 못해 뺀 자료 {shown.excluded_files.length}건</span>}{!!shown.analyzed_after && <Word tone="warn" shape="warn">그 뒤에 읽은 자료 {shown.analyzed_after}건</Word>}</p>}
          </div>
          <article className="markdown reader-text idea-doc" aria-label={`제안서 v${shown.version}`}><Cites.Provider value={cites}><Markdown components={MARKS}>{body}</Markdown></Cites.Provider></article>
        </>
      ) : running ? <div className="dlg-ask">{working}</div> : (
        <>
          <Empty art="artifacts" title="아직 제안서 초안이 없습니다" action={
            <button type="button" className={primary ? "btn-primary" : "btn-ghost"} disabled={!!busyLabel || !ai.ready} onClick={() => void start()}><OpticalPrism size={16} state={sending ? "thinking" : "idle"} />{busyLabel || "내 AI로 초안 쓰기"}</button>}>
            {ai.ready ? <>모인 의견과 자료를 {ai.label}가 읽고 씁니다. 쓴 뒤에도 의견을 더해 고쳐 쓸 수 있습니다.</> : <NeedAi room={room} />}</Empty>
          {failure}
          <UnreadFiles room={room} onJump={onJump} />
        </>
      )}
      {shown && talk && (
        <section className="part idea-turns" aria-label="제안서 수정 대화">
          <h3 className="part-h">수정 대화</h3>
          {hidden > 0 && <button type="button" className="btn-quiet dlg-more" onClick={() => setOlder(true)}>이전 요청 {hidden}개 더 보기</button>}
          <ol>
            {turns.slice(hidden).map((d) => {
              const cur = d.id === shown.id;
              return (
                <li key={d.id} className="talk-item" aria-current={cur ? "true" : undefined}>
                  <PersonAvatar name={noteAuthor(d)} size={24} me={d.author_email === room.me} />
                  <div className="min-w-0"><p className="talk-by"><b>{noteAuthor(d)}</b><time className="num" dateTime={d.created_at}>{fmtNear(d.created_at)}</time></p>
                    <p className="talk-body" data-plain={!d.feedback || undefined}>{tie(d.feedback) || `팀 의견 ${d.note_ids.length || d.note_count}개를 모아 썼습니다.`}</p>
                    <div className="talk-acts">{cur ? <span className="num">v{d.version} 보는 중</span> : <button type="button" className="num" onClick={() => { onPick(d.id); revealElement(head.current, "start"); }}>v{d.version} 보기</button>}</div></div>
                </li>
              );
            })}
          </ol>
        </section>
      )}
      {shown && (old ? (
        <div id={`draft-ask-${projectId}`} className="dlg-wait"><span className="num">지금 보는 판은 v{shown.version}입니다. 고쳐 쓰기는 최신 v{latest}에서 합니다.</span><button type="button" className="btn-ghost" onClick={() => onPick(null)}>v{latest} 보기</button></div>
      ) : (
        <>
          {!running && failure}
          {!running && <UnreadFiles room={room} onJump={onJump} />}
          <div id={`draft-ask-${projectId}`} className="dlg-ask">
            {working || (
              <>
                {/* 4.15.0 10.7: 수정 요청은 AI에게 보내므로 가장자리 빛 */}
                <div className="light-edge ask-box" data-source="personal" data-state={sending ? "responding" : undefined}>
                  <textarea ref={area} rows={2} value={feedback} disabled={sending} maxLength={2000} aria-label="제안서 수정 요청"
                    placeholder="예: 3번 의견의 발열 우려를 넣고, 검증 방법 두 가지를 비교해 줘." onChange={(e) => setFeedback(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (feedback.trim()) void start(); } }} />
                  <div className="ask-box-end">
                    {sending ? <Word tone="run" shape="run">{busyLabel}</Word> : feedback.trim() ? later.length > 0 && <span className="idea-also num">새 의견 {later.length}개도 함께 보냅니다</span>
                      : <button type="button" className="btn-quiet" disabled={!ai.ready} onClick={() => void start()}>{later.length ? `새 의견 ${later.length}개 넣어 다시 쓰기` : "의견 다시 모아 쓰기"}</button>}
                    <button type="button" className="optical-push" aria-label="수정 요청 보내기" disabled={!feedback.trim() || sending || !ai.ready} onClick={() => void start()}><Send className="h-4 w-4" /></button>
                  </div>
                </div>
                <p>{ai.ready ? <>{ai.label}로 씁니다. 수정 요청과 새 버전은 팀이 함께 봅니다.{notes.length > 100 && " 긴 토론은 내 AI가 여러 번 나눠 정리할 수 있습니다."} Enter로 보내고 Shift+Enter로 줄을 바꿉니다.</> : <NeedAi room={room} />}</p>
              </>
            )}
          </div>
        </>
      ))}
    </section>
  );
}

// ── 아이디어방 ───────────────────────────────────────────────────────────────

export default function IdeaRoomPanel({ projectId, data, progress, toast, archived = false, go = null, onWent }: {
  projectId: string; data: IdeaData; progress: BusEvent[]; toast: Toast; /** 정식 과제가 된 뒤의 기록 */ archived?: boolean;
  /** 머리의 계기판 · 개요서의 질문에서 가려는 자리. say 는 의견 칸에 미리 적을 글 */ go?: { at: IdeaSpot; say?: string } | null; onWent?: () => void;
}) {
  const { room, lost, load } = data;
  const notes = useMemo(() => room?.notes ?? [], [room]);
  const path = useMemo(() => (room ? ideaPath(room) : null), [room]);
  const [pick, setPick] = useState<number | null>(null);
  const shown = room?.drafts.find((d) => d.id === pick && d.status === "done") ?? path?.latest;
  const cited = useMemo(() => citedIds(shown?.content_md), [shown]);
  const [openArchive, setOpenArchive] = useState(false);

  // 펼친 의견
  const [opened, setOpened] = useState<Record<number, boolean>>({});
  const allOpen = notes.length > 0 && notes.every((n) => opened[n.id]);
  const toggleAll = () => setOpened(allOpen ? {} : Object.fromEntries(notes.map((n) => [n.id, true])));

  // 새 의견: 처음에는 마지막으로 본 번호보다 뒤에 올라온 남의 의견, 그 뒤로는 화면 밖에서 새로 들어온 남의 의견
  const seen = useRef<Set<number> | null>(null);
  const [counted, setCounted] = useState(0);
  const [fresh, setFresh] = useState<number[]>([]);
  const [unread, setUnread] = useState<number[]>([]);
  const [flash, setFlash] = useState<number[]>([]);
  const mineSent = useRef(false);
  const [pane, setPaneState] = useState<"draft" | "notes" | "">("");
  const [readyV, setReadyV] = useState(0);
  const gridRef = useRef<HTMLDivElement>(null), listRef = useRef<HTMLDivElement>(null), endRef = useRef<HTMLDivElement>(null);
  const area = useRef<HTMLTextAreaElement | null>(null);
  const inbox = useRef<Inbox>({ add: () => undefined, say: () => undefined });
  const [over, setOver] = useState(false);

  // 1.15.0: 좁은 화면 탭은 탭마다 스크롤 위치를 기억한다(제안서 ↔ 의견을 오가도 읽던 자리)
  const paneY = useRef<Record<string, number>>({});
  const activeRef = useRef<"draft" | "notes">("notes");
  const setPane = useCallback((k: "draft" | "notes") => {
    if (k === "draft") setReadyV(0);
    const from = activeRef.current;
    if (from !== k) {
      paneY.current[from] = pageScroll();
      const y = paneY.current[k];
      if (y !== undefined) requestAnimationFrame(() => scrollPage(y));
    }
    setPaneState(k);
  }, []);

  useEffect(() => {
    if (!room) return;
    const top = room.notes.reduce((m, n) => Math.max(m, n.id), 0);
    if (!seen.current) {
      const base = lastSeen(projectId);
      const news = base ? room.notes.filter((n) => !n.mine && n.id > base).map((n) => n.id) : [];
      seen.current = new Set(room.notes.map((n) => n.id));
      if (news.length) { setFresh(news); setUnread(news); }
      setCounted(top);
      return;
    }
    const added = room.notes.filter((n) => !seen.current!.has(n.id));
    if (!added.length) return;
    added.forEach((n) => seen.current!.add(n.id));
    setFlash((f) => [...f, ...added.map((n) => n.id)]);
    setCounted(top);
    const others = added.filter((n) => !n.mine).map((n) => n.id);
    if (others.length) setFresh((f) => [...f, ...others]);
    const end = endRef.current?.getBoundingClientRect(), box = listRef.current?.getBoundingClientRect();
    const inView = !!end && !!box && end.width > 0 && end.top < Math.min(window.innerHeight, box.bottom + 1) && end.bottom > 0;
    if (others.length && !inView) setUnread((u) => [...u, ...others]);
    if (mineSent.current && added.some((n) => n.mine)) { // 방금 올린 내 의견은 맨 아래에 생긴다
      mineSent.current = false;
      requestAnimationFrame(() => listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: prefersReducedMotion() ? "auto" : "smooth" }));
    }
  }, [room, projectId]);
  useEffect(() => { if (counted && !unread.length) keepSeen(projectId, counted); }, [counted, unread.length, projectId]);
  useEffect(() => {
    const el = endRef.current;
    if (!el || !unread.length) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) setUnread([]); });
    io.observe(el);
    return () => io.disconnect();
  }, [unread.length, openArchive]);

  /** 의견 하나를 펼쳐 그 자리로. 넓은 화면은 의견 칸 안에서만 움직이고 읽던 제안서는 그대로 둔다 */
  const jump = useCallback((id: number) => {
    setPane("notes");
    setOpened((o) => ({ ...o, [id]: true }));
    window.requestAnimationFrame(() => {
      const row = document.getElementById(`opinion-${id}`), box = listRef.current;
      if (!row || !box) return;
      if (window.matchMedia(WIDE).matches && !archived) {
        const behavior = prefersReducedMotion() ? "auto" : "smooth", frame = box.getBoundingClientRect();
        const want = row.getBoundingClientRect().top - frame.top + box.scrollTop, to = Math.min(want, box.scrollHeight - box.clientHeight);
        box.scrollTo({ top: to, behavior });
        const y = frame.top + want - Math.max(0, to); // 옮긴 뒤 이 줄이 놓이는 창 높이
        if (y < 0 || y > window.innerHeight - 120) window.scrollBy({ top: y - 96, behavior });
        row.querySelector<HTMLElement>(".opinion-head")?.focus({ preventScroll: true });
      } else revealElement(row, "start");
      row.classList.remove("is-changed"); void row.offsetWidth; row.classList.add("is-changed");
    });
  }, [setPane, archived]);
  const showUnread = () => { const first = unread[0]; setUnread([]); if (first) jump(first); };
  const onReady = useCallback((v: number) => setReadyV(v), []);
  const showDraft = useCallback(() => {
    setPane("draft");
    window.requestAnimationFrame(() => revealElement(document.getElementById(`draft-head-${projectId}`), "start"));
  }, [setPane, projectId]);
  const compose = useCallback((say?: string) => {
    setPane("notes");
    if (say) inbox.current.say(say);
    window.requestAnimationFrame(() => { const el = area.current; el?.focus(); el?.setSelectionRange(el.value.length, el.value.length); });
  }, [setPane]);
  const toCite = (id: number) => { setPane("draft"); window.requestAnimationFrame(() => revealElement(gridRef.current?.querySelector<HTMLElement>(`[data-cite="${id}"]`) ?? null)); };

  useEffect(() => {
    if (!go || !room) return;
    const raf = requestAnimationFrame(() => {
      if (go.at === "compose") compose(go.say);
      else if (go.at === "draft") showDraft();
      else if (go.at === "notes") { setPane("notes"); requestAnimationFrame(() => revealElement(document.getElementById(`opinions-${projectId}`), "nearest")); }
      else jump(go.at);
      onWent?.();
    });
    return () => cancelAnimationFrame(raf);
  }, [go, !room]); // eslint-disable-line react-hooks/exhaustive-deps

  // 1.15.0: 읽는 중(이 영역까지 내려온 상태)에 옆 칸이 줄어 페이지가 짧아지면 브라우저가 스크롤을 끌어올려 읽던 글이 움직인다.
  useEffect(() => {
    const el = gridRef.current;
    if (!el) return;
    // 읽는 동안(영역 윗부분이 화면 위로 올라간 동안)은 지금 높이 아래로 줄지 않게 잡아 두고, 위로 돌아오면 푼다
    let raf = 0;
    const hold = () => {
      raf = 0;
      if (el.getBoundingClientRect().top < 0) {
        const h = el.offsetHeight;
        if (h > (parseFloat(el.style.minHeight) || 0)) el.style.minHeight = `${h}px`;
      } else if (el.style.minHeight) el.style.minHeight = "";
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(hold); };
    window.addEventListener("scroll", onScroll, { passive: true });
    hold();
    return () => { cancelAnimationFrame(raf); window.removeEventListener("scroll", onScroll); };
  }, [projectId, room === null, openArchive]); // eslint-disable-line react-hooks/exhaustive-deps

  const versionsOf = useMemo(() => {
    const m = new Map<number, number[]>();
    for (const d of doneDrafts(room?.drafts ?? []).reverse()) for (const id of d.note_ids) m.set(id, [...(m.get(id) ?? []), d.version ?? 0]);
    return m;
  }, [room]);

  // 가리킨 인용과 그 의견을 함께 밝힌다. 가리킨 쪽은 제 반응이 있으므로 반대쪽만 켠다
  const lit = useRef<HTMLElement | null>(null);
  const light = (to: EventTarget | null) => {
    const el = to instanceof Element ? to.closest<HTMLElement>("[data-cite], [data-note]") : null;
    if (el === lit.current) return;
    lit.current = el;
    gridRef.current?.querySelectorAll("[data-lit]").forEach((x) => x.removeAttribute("data-lit"));
    const id = el?.dataset.cite ?? el?.dataset.note;
    if (id) gridRef.current?.querySelectorAll(el!.dataset.cite ? `[data-note="${id}"]` : `[data-cite="${id}"]`).forEach((x) => x.setAttribute("data-lit", ""));
  };

  if (!room || !path) {
    if (archived) return lost ? <section className="panel"><LoadFail word="아이디어방 기록을 불러오지 못했습니다" retry={load}>{lost}</LoadFail></section> : null;
    return <LoadState whole what="의견과 초안을" lost={lost && `${lost} 적어 둔 의견은 서버에 그대로 있습니다.`} retry={load} rows={4} cols={[2, 12]} skel="shelf-skel" />;
  }
  if (archived && !room.notes.length && !room.drafts.length) return null;
  const active = pane || (path.latest ? "draft" : "notes");
  activeRef.current = active;
  const content = (
    <div className="space-y-4" data-archived={archived || undefined}>
      {lost && <div className="panel"><LoadFail word={STALE} retry={load}>{lost}</LoadFail></div>}
      <p className="sr-only" role="status">{unread.length ? `새 의견 ${unread.length}개가 올라왔습니다.` : ""}{readyV ? ` 제안서 v${readyV} 초안이 완성됐습니다.` : ""}</p>
      {/* 4.15.0 10.7: 모바일 보기는 분할 선택 두 칸 */}
      <div className="xl:hidden">
        <SegTabs label="아이디어방 보기" value={active} onChange={setPane} grow
          items={([["draft", "제안서 초안"], ["notes", `자유의견 ${notes.length}개`]] as const).map(([k, label]) => ({ id: k, label,
            badge: k === "notes" && unread.length > 0 ? <span className="text-accent">새 {unread.length}</span> : k === "draft" && readyV > 0 ? <span className="text-accent">v{readyV} 완성</span> : undefined }))} />
      </div>
      <div ref={gridRef} className="idea" onPointerOver={(e) => { if (e.pointerType === "mouse") light(e.target); }} onPointerLeave={() => light(null)} onFocus={(e) => light(e.target)} onBlur={() => light(null)}>
        {/* 스크롤 고정 기준을 의견 칸에서 고르게 한다: 제안서 칸의 작성 중 표시가 사라져도 읽던 의견이 움직이지 않는다 */}
        <div className={`min-w-0 xl:[overflow-anchor:none] ${active === "draft" ? "" : "max-xl:hidden"}`}>
          <DraftPane projectId={projectId} room={room} path={path} shown={shown} cited={cited} onPick={setPick} primary={notes.length > 0} progress={progress} toast={toast} reload={load} onJump={jump} onReady={onReady} />
        </div>
        <section className={`card idea-side ${active === "notes" ? "" : "max-xl:hidden"}`} aria-label="자유의견" data-over={over || undefined}
          onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
          onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }}
          onDrop={(e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); setOver(false); inbox.current.add(Array.from(e.dataTransfer.files)); }}>
          <div className="sec-h" id={`opinions-${projectId}`} tabIndex={-1}>
            <h2>자유의견</h2>{notes.length > 0 && <span className="sec-n num">{notes.length}</span>}
            {notes.length > 0 && <div className="sec-acts"><button type="button" className="btn-quiet" onClick={toggleAll}>{allOpen ? "모두 접기" : "모두 펼치기"}</button><button type="button" className="btn-quiet" onClick={() => compose()}>의견 적기</button></div>}
          </div>
          <div ref={listRef} className="idea-list">
            {!notes.length && <Empty art="team" title="첫 의견을 올려 주세요">떠오른 생각, 사진, 자료 무엇이든 좋습니다. 짧게 적어도 됩니다.</Empty>}
            <ol aria-label="시간순 팀 의견">
              {notes.map((n) => (
                <NoteItem key={n.id} n={n} projectId={projectId} progress={progress} canModerate={room.can_moderate} toast={toast} reload={load}
                  flash={flash.includes(n.id)} fresh={fresh.includes(n.id)} versions={versionsOf.get(n.id) ?? []} link={shown && noteLink(shown, n, cited)} version={shown?.version ?? 0}
                  open={!!opened[n.id]} onToggle={() => setOpened((o) => ({ ...o, [n.id]: !o[n.id] }))} onCite={() => toCite(n.id)} />
              ))}
            </ol>
            <div ref={endRef} aria-hidden className="h-px" />
          </div>
          {/* 4.15.0 10.7: 새 의견 알림은 떠 있는 glass-thin 알약. 4.30.0: 목록 첫 줄을 가리지 않게 아래쪽에 붙는다 */}
          {(unread.length > 0 || readyV > 0) && (
            <div className="idea-pills z-sticky">
              {unread.length > 0 && <button type="button" className="glass-thin" onClick={showUnread}><ArrowDown className="h-4 w-4" aria-hidden />새 의견 {unread.length}개 보기</button>}
              {readyV > 0 && <button type="button" className="glass-thin" onClick={showDraft}><IconReport className="h-4 w-4" aria-hidden />v{readyV} 초안 보기</button>}
            </div>
          )}
          <Composer projectId={projectId} room={room} primary={!notes.length} toast={toast} onDone={() => { mineSent.current = true; load(); }} area={area} inbox={inbox} />
        </section>
      </div>
      <IdeaTimeline key={projectId} room={room} onJump={jump} onShowDraft={showDraft} />
    </div>
  );
  if (!archived) return content;
  return (
    <section className="idea-archive" aria-label="아이디어방 기록">
      <button type="button" className="card idea-archive-h" aria-expanded={openArchive} onClick={() => setOpenArchive((v) => !v)}>
        <b>아이디어방 기록</b><span className="num">의견 {notes.length}개</span>{path.latest && <span className="num">제안서 v{path.version}</span>}{unread.length > 0 && <Word tone="accent" shape="ok">새 의견 {unread.length}개</Word>}
        <ChevronDown className="roster-turn h-4 w-4" aria-hidden />
      </button>
      {openArchive && content}
    </section>
  );
}
