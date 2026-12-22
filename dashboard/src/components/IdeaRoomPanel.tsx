// Platform 1.11.0 아이디어방 — 과제 자유의견 · 내 AI 제안서
//  팀원 누구나 의견과 자료(그림 · 문서 · PPT · PDF · 표)를 올린다 → 올린 사람의 개인 AI(내 PC 구독)가 정리한다
//  → 누구든 자기 개인 AI로 「제안서 초안」을 쓴다(버전이 쌓인다) → 팀장이 정식 발의하면 리서치 · 전문 에이전트가 이어 받는다.
//  팀 API 키로 대신 돌리지 않는다. 내 AI가 준비되지 않으면 의견은 저장만 하고 「내 AI 연결」로 안내한다.
// Platform 1.14.0: 읽는 중에 새 의견이 오면 스크롤을 건드리지 않고 「새 의견 N개」로 알린다(누르면 그 자리로).
//  초안에 "보낸" 의견(note_ids = 요청 시점 의견)을 원문으로 다시 찾을 수 있고, 각 의견에 어느 버전 요청에 들어갔는지 표시한다.
//  서버는 보낸 의견만 기록하므로 반영됐다고 단정하지 않는다. 넓은 화면은 제안서 · 의견을 나란히, 좁은 화면은 탭으로 바꾼다
//  (두 칸 모두 그대로 살아 있어 입력 중인 글 · 고른 버전이 보존된다).
// Platform 1.15.0: 자유의견 → 초안 — 누르는 즉시 단추가 「요청 보내는 중」 → 「작성 중」으로 바뀌고 두 번 보낼 수 없다.
//  새 버전이 완성되면 제목줄(버전)을 먼저 보여 주되, 다른 의견을 읽는 중이면 초점을 뺏지 않고 「vN 초안 보기」로 알린다.
//  작성이 실패하면 보냈던 요청 글을 입력칸에 되살리고 오류와 「다시 시도」를 입력칸 바로 위에 둔다.
//  좁은 화면 탭은 탭마다 스크롤 위치를 기억해 돌아오면 같은 자리다. 펼침 목록은 공통 Disclosure(4px · 250/150ms).
import { pageScroll, scrollPage } from "../lib/viewState";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ArrowDown, Check, ChevronDown, ChevronRight, Paperclip, Send, Trash2, X } from "lucide-react";
import { IconImage, IconRefresh, IconReport } from "./icons/AxIcons";
import { OpticalPrism } from "./fx";
import { revealElement } from "../lib/motion";
import { Disclosure } from "./motion";
import { api, fmtAgo, type BusEvent, type IdeaDraft, type IdeaNote, type IdeaRoom } from "../api/client";
import { Card } from "./ui";
import AiWorking from "./AiWorking";
import PhotoLightbox from "./PhotoLightbox";
import { PersonalGlyph, providerName } from "./AiSignals";
import { buildIdeaTimeline, lineDiff, stamp as tlStamp, type TimelineEntry } from "../lib/ideaTimeline";
import { SegTabs } from "./SegTabs";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const stamp = (iso: string) => new Date(iso).toLocaleString("ko-KR", {
  timeZone: "Asia/Seoul", month: "short", day: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit",
});
const MAX_FILES = 6;
const MAX_BYTES = 15 * 1024 * 1024;
const ACCEPT = ".png,.jpg,.jpeg,.gif,.webp,.pdf,.ppt,.pptx,.doc,.docx,.xls,.xlsx,.hwp,.hwpx,.txt,.md,.csv";
const PROVIDER: Record<string, string> = { codex: "GPT", claude: "Claude" };
const kb = (n: number) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`);
const readAsDataUrl = (f: File) => new Promise<string>((ok, bad) => {
  const r = new FileReader();
  r.onload = () => ok(String(r.result));
  r.onerror = () => bad(new Error(`${f.name}을(를) 읽지 못했습니다.`));
  r.readAsDataURL(f);
});

/** 구체화 단계 (순수 함수 · 테스트용) */
export function ideaStage(room: Pick<IdeaRoom, "notes" | "drafts"> | null): { notes: number; digested: number; version: number } {
  const notes = room?.notes ?? [];
  return {
    notes: notes.length,
    digested: notes.filter((n) => n.status === "done").length,
    version: (room?.drafts ?? []).filter((d) => d.status === "done").length,
  };
}

// 1.23.0: 아이디어 발전 과정 — 서버에 남은 시각으로만 만든 시간순 팀 기록.
//  새로 생긴 항목만 잠깐 강조하고, 화면을 강제로 움직이지 않는다. 기본은 최근 6건, 나머지는 펼쳐서 본다.
const TL_DOT: Record<TimelineEntry["kind"], string> = {
  // 4.15.0 10.7: 정적 LED 7px. 종류 글자가 옆에 있어 색만으로 말하지 않는다
  note: "bg-fg-subtle", digest: "bg-personal-icon", request: "bg-accent-icon", draft: "bg-run-icon", "draft-error": "bg-danger-icon",
};
function timelineLabel(e: TimelineEntry): { head: string; meta: string[] } {
  switch (e.kind) {
    case "note": return { head: `${e.who} 의견`, meta: [e.photos ? `사진 ${e.photos}장` : "", e.files && e.files > (e.photos ?? 0) ? `파일 ${e.files - (e.photos ?? 0)}개` : ""] };
    case "digest": return { head: `${e.who} 의견 AI 정리`, meta: [e.provider ? providerName(e.provider) : ""] };
    case "request": return { head: `${e.who} 제안서 v${e.version} 요청`, meta: [e.noteCount ? `의견 ${e.noteCount}개를 요청에 보냄` : ""] };
    case "draft": return { head: `제안서 v${e.version} 완성`, meta: [e.diff ? `v${e.diff.base} 대비 +${e.diff.added}줄 · −${e.diff.removed}줄` : ""] };
    default: return { head: `제안서 v${e.version} 작성 실패`, meta: [] };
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
    <Disclosure className="text-sm text-fg-secondary" summary={<span>발전 과정 <span className="text-fg-muted">· 기록 {items.length}건 · 의견 참여 {authors}명</span></span>}>
      <div className="mt-2 rounded-lg border border-line bg-surface/60 px-3 py-2">
        {items.length > shown.length && (
          <button type="button" className="btn-ghost mb-1 py-0.5 text-meta" onClick={() => setAll(true)}>이전 기록 {items.length - shown.length}건 더 보기</button>
        )}
        <ol className="relative space-y-0.5 before:absolute before:bottom-2 before:left-[4.6rem] before:top-2 before:w-px before:bg-line" aria-label="아이디어 발전 과정(시간순)">
          {shown.map((e) => {
            const { head, meta } = timelineLabel(e);
            const go = e.noteId ? () => onJump(e.noteId!) : e.kind === "draft" ? onShowDraft : undefined;
            const body = (
              <>
                <span className="num w-[4rem] shrink-0 pt-px text-meta text-fg-subtle">{tlStamp(e.at)}</span>
                <span aria-hidden className={`relative z-10 mt-1.5 h-[7px] w-[7px] shrink-0 rounded-full ring-2 ring-surface ${TL_DOT[e.kind]}`} />
                <span className="min-w-0 flex-1">
                  <span className="font-medium text-fg">{head}</span>
                  {meta.filter(Boolean).map((m) => <span key={m} className="ml-1.5 text-meta text-fg-muted">· {m}</span>)}
                  {e.text && <span className="block truncate text-aux text-fg-muted">{e.text}</span>}
                </span>
              </>
            );
            return (
              <li key={e.key} className={fresh.includes(e.key) ? "is-changed rounded-md" : ""}>
                {go ? <button type="button" className="touch flex w-full items-start gap-2 rounded-md px-1 py-1 text-left hover:bg-surface-hover" onClick={go}>{body}</button>
                  : <div className="flex items-start gap-2 px-1 py-1">{body}</div>}
              </li>
            );
          })}
        </ol>
        <p className="mt-1 text-meta text-fg-subtle">서버에 남은 작성·정리·요청 시각만 보여 줍니다. 발의·과제 전환 시각은 아직 기록되지 않습니다.</p>
      </div>
    </Disclosure>
  );
}

function Steps({ room }: { room: IdeaRoom | null }) {
  const s = ideaStage(room);
  const items = [
    { n: "1", label: "자유의견", value: `${s.notes}개`, on: s.notes > 0 },
    { n: "2", label: "내 AI 정리", value: `${s.digested}/${s.notes}`, on: s.digested > 0 },
    { n: "3", label: "제안서 초안", value: s.version ? `v${s.version}` : "없음", on: s.version > 0 },
    { n: "4", label: "정식 발의", value: "리서치 · 전문 에이전트", on: false },
  ];
  // 4.15.0 10.7: TrackStepper 와 같은 원 · 선 규칙(닿은 단계 accent-solid + 체크, 다음 단계 run 테두리, 나머지 sunken)
  const cur = items.findIndex((it) => !it.on);
  return (
    <ol className="flex items-start gap-0 rounded-xl bg-surface px-4 py-3 shadow-e1 max-md:flex-wrap max-md:gap-y-3" aria-label="아이디어 구체화 단계">
      {items.map((it, i) => (
        <li key={it.n} className="flex min-w-0 flex-1 items-start gap-2.5 max-md:basis-1/2" aria-current={i === cur ? "step" : undefined}>
          <span className={`num flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
            it.on ? "bg-accent-solid text-fg-on-accent" : i === cur ? "border-2 border-run-icon text-fg-strong" : "bg-surface-sunken text-fg-secondary"}`}>
            {it.on ? <Check className="h-3.5 w-3.5" strokeWidth={2.5} aria-hidden /> : it.n}</span>
          <span className="min-w-0 flex-1">
            <span className="block text-t5 text-fg-muted">{it.label}</span>
            <span className={`block truncate text-sm ${it.on ? "font-medium text-fg-strong" : "text-fg-subtle"}`}>{it.value}</span>
          </span>
          {i < items.length - 1 && <span aria-hidden className={`mx-2 mt-3 h-px w-6 shrink-0 max-md:hidden ${it.on ? "bg-accent-line" : "bg-line"}`} />}
        </li>
      ))}
    </ol>
  );
}

/** 의견 번호 목록 → 원문으로 이동할 수 있는 목록 */
function NoteRefs({ ids, notes, onJump }: { ids: number[]; notes: IdeaNote[]; onJump: (id: number) => void }) {
  return (
    <ul className="mt-2 space-y-1.5">
      {ids.map((id) => {
        const note = notes.find((n) => n.id === id);
        return <li key={id}>{note ? (
          <button className="touch block w-full rounded-md px-1 py-0.5 text-left hover:bg-surface-subtle" onClick={() => onJump(id)}>
            <span className="num text-fg-subtle">#{id}</span> <span className="text-fg">{note.author_name || note.author_email}</span>
            <span className="text-fg-muted"> · {(note.body || note.files[0]?.name || "").slice(0, 90)}{(note.body?.length ?? 0) > 90 ? "…" : ""}</span>
          </button>) : <span className="px-1 text-fg-subtle">#{id} 삭제된 의견</span>}</li>;
      })}
    </ul>
  );
}

function LlmLine({ room }: { room: IdeaRoom | null }) {
  const m = room?.my_llm;
  if (!m) return null;
  return m.ready
    ? <p className="text-xs text-fg-muted">정리 · 초안: <span className="text-fg">{m.label}</span> (내 구독)</p>
    : <p className="text-xs text-warn/90">{m.label} <a className="underline underline-offset-2" href="#models">내 AI 연결</a></p>;
}

function Composer({ projectId, room, toast, onDone }: { projectId: string; room: IdeaRoom | null; toast: Toast; onDone: () => void }) {
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const add = (list: FileList | File[] | null) => {
    if (!list) return;
    const next = [...files];
    for (const f of Array.from(list)) {
      if (f.size > MAX_BYTES) { toast(`${f.name}: 15MB 이하만 올릴 수 있습니다.`, "err"); continue; }
      if (next.length >= MAX_FILES) { toast(`자료는 한 번에 ${MAX_FILES}개까지입니다.`, "err"); break; }
      next.push(f);
    }
    setFiles(next);
  };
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
    <div className={`space-y-2 border-b border-line px-4 py-3 ${over ? "rounded-lg bg-accent-softer outline-dashed outline-[1.5px] -outline-offset-4 outline-accent-line" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}>
      <textarea className="input min-h-[5.5rem]" maxLength={4000} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="아이디어 · 자료 설명 · 반론을 자유롭게 적으세요. 그림 · 문서 · PPT · PDF를 끌어 놓아도 됩니다." aria-label="자유의견" />
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {files.map((f, i) => (
            <li key={i + f.name} className="tag max-w-full">
              {f.type.startsWith("image/") ? <IconImage className="h-3.5 w-3.5" /> : <IconReport className="h-3.5 w-3.5" />}
              <span className="max-w-[12rem] truncate">{f.name}</span><span className="text-fg-subtle">{kb(f.size)}</span>
              <button aria-label={`${f.name} 빼기`} className="text-fg-muted hover:text-fg-strong" onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="h-3.5 w-3.5" /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button className="btn-ghost" onClick={() => input.current?.click()}><Paperclip className="h-4 w-4" />자료 첨부</button>
        <input ref={input} type="file" multiple accept={ACCEPT} className="sr-only" aria-label="첨부할 자료 파일" tabIndex={-1} onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        <div className="min-w-0 flex-1"><LlmLine room={room} /></div>
        <button className="btn-primary" disabled={busy || (!text.trim() && !files.length)} onClick={send}><Send className="h-4 w-4" />{busy ? "올리는 중" : "의견 올리기"}</button>
      </div>
    </div>
  );
}

function extractOneLineSummary(n: IdeaNote): string {
  const cleanLine = (raw: string) =>
    raw
      .split(/\r?\n/)
      .map((l) => l.replace(/^[\s#>*\-•\d.)]+/, "").replace(/\*\*/g, "").trim())
      .find((l) => l.length > 0) || "";
  const fromDigest = n.status === "done" && n.digest ? cleanLine(n.digest) : "";
  const fromBody = n.body ? cleanLine(n.body) : "";
  const picked = fromDigest || fromBody || (n.files.length > 0 ? `첨부 자료 ${n.files.length}건 공유` : "의견 기록");
  return picked.length > 76 ? picked.slice(0, 75) + "…" : picked;
}

function NoteItem({ n, projectId, progress, canModerate, toast, reload, isNew, versions, expanded, onToggle }: {
  n: IdeaNote; projectId: string; progress: BusEvent[]; canModerate: boolean; toast: Toast; reload: () => void;
  isNew?: boolean; versions?: number[]; expanded: boolean; onToggle: () => void;
}) {
  const [since] = useState(() => Date.now());
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); reload(); } catch (e: any) { toast(e.message, "err"); }
  };
  const images = n.files.filter((f) => f.kind === "image");
  const docs = n.files.filter((f) => f.kind !== "image");
  const [shot, setShot] = useState(-1);
  const isOpen = expanded || n.status === "running";
  const summaryLine = extractOneLineSummary(n);
  return (
    <li id={`opinion-${n.id}`} className={`idea-event scroll-mt-20 px-4 py-2.5 outline-offset-[-2px] ${isNew ? "is-changed" : ""}`}>
      <div
        role="button"
        tabIndex={0}
        aria-expanded={isOpen}
        onClick={onToggle}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onToggle(); } }}
        className="flex cursor-pointer items-center gap-2 text-sm hover:text-fg-strong"
      >
        <span className="shrink-0 text-fg-muted">
          {isOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        </span>
        <span aria-hidden className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-surface-sunken text-xs font-semibold text-fg-secondary">
          {(n.author_name || n.author_email || "?").trim().slice(0, 1).toUpperCase()}</span>
        <span className="shrink-0 font-medium text-fg-strong">{n.author_name || n.author_email}</span>
        <span className="min-w-0 flex-1 truncate text-xs text-fg-secondary">{summaryLine}</span>
        {n.files.length > 0 && (
          <span className="tag shrink-0">첨부 {n.files.length}</span>
        )}
        {n.status === "done" && n.digest && (
          <span className="chip shrink-0" data-tone="personal">내 AI 정리</span>
        )}
        {isNew && <span className="chip shrink-0" data-tone="accent">새 의견</span>}
        <time className="shrink-0 text-meta text-fg-muted max-sm:hidden" dateTime={n.created_at}>{fmtAgo(n.created_at)}</time>
      </div>

      {isOpen && (
        <div className="mt-2.5 space-y-2 border-t border-line pl-6 pt-2.5">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-fg-muted">
            <time dateTime={n.created_at}>{stamp(n.created_at)}</time>
            <span className="num text-fg-subtle">#{n.id}</span>
            {!!versions?.length && <span>{versions.map((v) => `v${v}`).join(" · ")} 초안 요청에 보냄</span>}
            {(n.mine || canModerate) && (
              <button className="ml-auto text-fg-subtle hover:text-danger" aria-label="의견 지우기"
                onClick={(e) => { e.stopPropagation(); window.confirm("팀 의견 기록에서 이 글을 삭제할까요?") && act(() => api.deleteIdeaNote(projectId, n.id), "지웠습니다."); }}>
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          {n.body && <p className="readable whitespace-pre-wrap text-sm text-fg-strong">{n.body}</p>}
          {images.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {images.map((f, i) => (
                // 1.23.0: 누르면 같은 화면에서 크게 본다. Ctrl·가운데 버튼은 기존처럼 새 탭
                <a key={f.stored} href={f.url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-md border border-line" title={`${f.name} · 크게 보기`}
                  onClick={(e) => { if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return; e.preventDefault(); setShot(i); }}>
                  <img src={f.url} alt={f.name} loading="lazy" className="h-24 w-32 object-cover" />
                </a>
              ))}
            </div>
          )}
          {shot >= 0 && <PhotoLightbox images={images.map((f) => ({ url: f.url, name: f.name }))} index={shot} onIndex={setShot} onClose={() => setShot(-1)} />}
          {docs.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {docs.map((f) => (
                <li key={f.stored}><a href={f.url} className="inline-flex max-w-full items-center gap-1.5 rounded-md border border-line px-2 py-1 text-xs text-fg-secondary hover:border-line-strong">
                  <IconReport className="h-3.5 w-3.5" /><span className="max-w-[14rem] truncate">{f.name}</span><span className="text-fg-subtle">{kb(f.bytes)}</span></a></li>
              ))}
            </ul>
          )}
          {n.status === "running" && <AiWorking projectId={projectId} source="personal" who={n.mine ? "" : n.author_name || "팀원"}
            title={n.mine ? "내 AI가 의견을 정리하는 중" : "올린 분의 개인 AI가 의견을 정리하는 중"} events={progress} since={since}
            hint="수동 승인 모드에서는 PC의 Connect 알림을 확인하세요" />}
          {n.status === "done" && n.digest && (
            <div className="rounded-md border border-line bg-canvas px-3 py-2">
              <div className="mb-1 flex items-center gap-1.5 text-xs text-fg-muted"><PersonalGlyph size={14} state="done" title="개인 AI가 작성" />
                {n.author_name || "올린 분"}의 {PROVIDER[n.provider] || "개인 AI"} 정리</div>
              <div className="markdown text-sm"><ReactMarkdown remarkPlugins={[remarkGfm]}>{n.digest}</ReactMarkdown></div>
            </div>
          )}
          {(n.status === "waiting" || n.status === "error") && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className={n.status === "error" ? "text-danger" : "text-fg-muted"}>
                {n.status === "error" ? `정리 실패: ${n.error}` : n.mine ? "아직 정리 전입니다." : "올린 분의 개인 AI로 정리를 기다립니다."}</span>
              {n.mine && <button className="btn-ghost px-2 py-1 text-xs" onClick={() => act(() => api.digestIdeaNote(projectId, n.id), "내 AI로 정리를 시작했습니다.")}>
                <IconRefresh className="h-3.5 w-3.5" />내 AI로 정리</button>}
            </div>
          )}
        </div>
      )}
    </li>
  );
}

/** 1.22.0 초안 버튼 옆 예외 표시: 내용 확인이 필요한 첨부가 있을 때만 한 줄. 누르면 해당 의견으로 이동 */
function AttachmentNotice({ room, onJump }: { room: IdeaRoom | null; onJump: (id: number) => void }) {
  const a = room?.attachments;
  if (!a || !a.unread.length) return null;
  const first = a.unread[0];
  return (
    <button type="button" className="block text-left text-xs text-warn/90 hover:underline" onClick={() => onJump(first.note_id)}
      title={a.unread.map((u) => `${u.name} (${u.reason})`).join("\n")}>
      의견 {a.notes}건 · 첨부 {a.files}건 중 {a.unread.length}건 내용 확인 필요 · 초안에는 제외 사실만 표시됩니다
    </button>
  );
}

function DraftCard({ projectId, room, progress, toast, reload, onJump, onReady }: {
  projectId: string; room: IdeaRoom | null; progress: BusEvent[]; toast: Toast; reload: () => void; onJump: (id: number) => void;
  /** 내가 요청한 새 버전이 완성됐는데 제목줄이 화면 밖일 때 부른다(초점은 옮기지 않는다) */
  onReady: (version: number) => void;
}) {
  const done = useMemo(() => (room?.drafts ?? []).filter((d) => d.status === "done"), [room]);
  const running = (room?.drafts ?? []).find((d) => d.status === "running");
  const failed = room?.drafts[0]?.status === "error" ? room.drafts[0] : null;
  const [pick, setPick] = useState<number | null>(null);
  const [since, setSince] = useState(() => Date.now());
  const shown: IdeaDraft | undefined = done.find((d) => d.id === pick) ?? done[0];
  const [feedback, setFeedback] = useState("");
  const [sending, setSending] = useState(false);
  // 1.15.0: 내가 보낸 요청 — 결과(새 버전 · 실패)가 오면 한 번만 처리한다
  const asked = useRef<{ after: number; after_ts: number; text: string } | null>(null);
  const head = useRef<HTMLDivElement>(null);
  const [fresh1, setFresh1] = useState(0);
  const [lostText, setLostText] = useState<string | null>(null);
  const latest = done[0]?.version ?? 0;
  useEffect(() => {
    const a = asked.current;
    if (!a || !room) return;
    if (latest > a.after) {
      asked.current = null;
      setLostText(null);
      setPick(null);
      setFresh1(latest);
      const r = head.current?.getBoundingClientRect();
      const inView = !!r && r.width > 0 && r.bottom > 0 && r.top < window.innerHeight;
      if (!inView) onReady(latest);
    } else if (failed && !running && Date.parse(failed.created_at) >= a.after_ts) {
      asked.current = null;
      setLostText(a.text);
      setFeedback((f) => f || a.text);
    }
  }, [room, latest, failed, running, onReady]);
  const cited = (shown?.note_ids ?? []).filter(id => shown?.content_md?.includes("[의견 #" + id + "]"));
  const known = !!shown?.note_ids?.length;
  const fresh = known
    ? (room?.notes ?? []).filter(n => !shown!.note_ids.includes(n.id)).length
    : (room?.notes.length ?? 0) - (shown?.note_count ?? 0);
  const allIds = (room?.notes ?? []).map((n) => n.id);
  /** 다음 초안 요청 때 보낼 의견 = 지금 남아 있는 팀 의견 전부 (서버 규칙과 같다) */
  const nextNotes = allIds.length > 0 && (
    <Disclosure className="text-xs text-fg-muted" summary={`다음 초안 요청에 보낼 의견 ${allIds.length}개 확인`}>
      <NoteRefs ids={allIds} notes={room?.notes ?? []} onJump={onJump} />
    </Disclosure>
  );
  const start = async () => {
    if (sending || running) return;
    setSending(true);
    setSince(Date.now());
    setLostText(null);
    const text = feedback.trim();
    try {
      asked.current = { after: latest, after_ts: Date.now() - 5000, text };
      await api.ideaDraft(projectId, text, done[0]?.id);
      setFeedback("");
      setPick(null);
      toast("팀 의견을 모아 제안서를 작성합니다.", "ok");
      reload();
    } catch (e: any) {
      asked.current = null;
      setLostText(text);
      toast(e.message, "err");
      reload();
    } finally { setSending(false); }
  };
  const busyLabel = sending ? "요청 보내는 중…" : running ? "작성 중…" : "";
  return (
    <Card title="제안서 초안" right={
      <div className="flex items-center gap-2">
        {done.length > 1 && (
          <select className="input h-8 w-28 py-0 text-xs" value={shown?.id ?? ""} onChange={(e) => setPick(Number(e.target.value))} aria-label="제안서 버전">
            {done.map((d) => <option key={d.id} value={d.id}>v{d.version}</option>)}
          </select>
        )}
        {!done.length && <button className="btn-primary px-3 py-1.5 text-sm" disabled={sending || !!running || !room?.my_llm.ready} onClick={start}
          title={room?.my_llm.ready ? "" : room?.my_llm.label}>
          <OpticalPrism size={16} state={sending || !!running ? "thinking" : "idle"} />{busyLabel || "내 AI로 초안 쓰기"}</button>}
      </div>}>
      <div className="space-y-3 px-5 py-4">
        {(room?.notes.length ?? 0) > 100 && <p className="text-xs text-fg-muted">긴 토론은 내 AI가 여러 번 나눠 정리할 수 있습니다.</p>}

        {running && <div className="light-sweep" data-source="personal" aria-hidden />}
        {running && <AiWorking projectId={projectId} source="personal" who={running.author_email === room?.me ? "" : running.author_name || "팀원"} title={`${running.author_name || "팀원"}님의 개인 AI가 제안서를 쓰는 중`} events={progress}
          since={Math.min(since, Date.parse(running.created_at) || since)} hint="수동 승인 모드에서는 PC의 Connect 알림을 확인하세요" />}
        {failed && !running && lostText === null && <p className="text-sm text-danger">마지막 작성 실패: {failed.error}</p>}
        {shown ? (
          <>
            <div ref={head} tabIndex={-1} id={`draft-head-${projectId}`} key={fresh1 && shown.version === fresh1 ? `f${fresh1}` : "h"}
              className={`-mx-2 flex scroll-mt-20 flex-wrap items-center gap-x-3 rounded-md px-2 py-1 text-xs text-fg-muted outline-offset-2 ${fresh1 && shown.version === fresh1 ? "is-changed" : ""}`}>
              <span className="text-sm font-semibold text-fg-strong">제안서 v{shown.version}</span>
              {(() => { // 4.15.0 10.7 editions: 비교 기준(바로 앞 판 대비 줄 수)
                const prev = done.filter((d) => (d.version ?? 0) < (shown.version ?? 0)).sort((a, b) => (b.version ?? 0) - (a.version ?? 0))[0];
                const df = prev ? lineDiff(prev.content_md, shown.content_md) : null;
                return df && prev ? <span className="num">v{prev.version} 대비 <span className="text-accent">+{df.added}줄</span> · <span className="text-fg-muted">−{df.removed}줄</span></span> : null;
              })()}
              <span>{shown.author_name || shown.author_email} · {PROVIDER[shown.provider] || "개인 AI"}</span>
              <span>요청 때 의견 {shown.note_count}개를 보냄 · {fmtAgo(shown.finished_at || shown.created_at)}</span>
              {fresh > 0 && <span className="text-warn">{known ? `이후 올라온 의견 ${fresh}개는 아직 보내지 않음` : `이후 올라온 의견 약 ${fresh}개`}</span>}
              {!!shown.excluded_files?.length && <span className="text-fg-muted">내용 미확인 자료 {shown.excluded_files.length}건 제외</span>}
              {!!shown.analyzed_after && <span className="text-warn">초안 이후 자료 {shown.analyzed_after}건 추가 분석</span>}
            </div>
            {cited.length > 0 && <Disclosure className="text-xs text-fg-muted" summary={`본문에 인용한 의견 ${cited.length}개 보기`}>
              <NoteRefs ids={cited} notes={room?.notes ?? []} onJump={onJump} />
            </Disclosure>}
            {known && <Disclosure className="text-xs text-fg-muted" summary={`v${shown.version} 요청에 보낸 의견 ${shown.note_ids.length}개 보기`}>
              <NoteRefs ids={shown.note_ids} notes={room?.notes ?? []} onJump={onJump} />
              <p className="mt-1 text-fg-subtle">보낸 의견입니다. 초안에 어떻게 담겼는지는 본문에서 확인하세요.</p>
            </Disclosure>}
            <div className="markdown max-h-[640px] overflow-y-auto text-sm"><ReactMarkdown remarkPlugins={[remarkGfm]}>{shown.content_md}</ReactMarkdown></div>
          </>
        ) : !running && <>
          <p className="text-sm text-fg-muted">아직 초안이 없습니다. 의견이 모이면 「내 AI로 초안 쓰기」를 누르세요.</p>
          <AttachmentNotice room={room} onJump={onJump} />
          {nextNotes}
        </>}
        {done.length > 0 && <>
          <ol className="space-y-3 border-t border-line pt-3" aria-label="제안서 수정 대화">
            {[...done].reverse().map(d => {
              const cur = d.id === shown?.id;
              return <li key={d.id} className="space-y-1 text-sm">
                {d.feedback && <p className="whitespace-pre-wrap break-words text-fg">
                  <b>{d.author_name || d.author_email}</b> <span className="text-fg-muted">요청</span> · {d.feedback}
                </p>}
                <button aria-current={cur ? "true" : undefined}
                  className={`inline-flex items-center gap-2 rounded-md text-left ${cur ? "text-fg-strong" : "text-accent hover:underline"}`}
                  onClick={() => setPick(d.id)} disabled={cur}>
                  <span className="num">v{d.version}</span> · {PROVIDER[d.provider] || "개인 AI"} 작성 · {stamp(d.created_at)}
                  {cur && <span className="rounded-md bg-surface-subtle px-1.5 text-xs text-fg-secondary">보는 중</span>}
                </button>
              </li>;
            })}
          </ol>
          {shown?.id !== done[0].id
            ? <button className="btn-ghost" onClick={() => setPick(null)}>최신 제안서로 돌아가서 수정</button>
            : <div className="space-y-2">
              {lostText !== null && (
                <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger">
                  <span className="min-w-0 flex-1">초안을 만들지 못했습니다{failed?.error ? ` · ${failed.error}` : ""}. 보낸 요청 글은 아래에 그대로 있습니다.</span>
                  <button className="btn-ghost py-1 text-sm" disabled={sending || !!running || !room?.my_llm.ready} onClick={start}>
                    <IconRefresh className="h-3.5 w-3.5" aria-hidden />다시 시도</button>
                </div>
              )}
              {/* 4.15.0 10.7: 수정 요청은 AI에게 보내므로 가장자리 빛 */}
              <div className="light-edge rounded-lg" data-state={running ? "responding" : undefined}>
              <textarea className="input min-h-20" value={feedback} disabled={sending || !!running} maxLength={2000}
                onChange={e => setFeedback(e.target.value)} aria-label="제안서 수정 요청"
                placeholder="예: 3번 의견의 발열 우려를 반영하고, 검증 방법 두 가지를 비교해 줘." />
              </div>
              <AttachmentNotice room={room} onJump={onJump} />
              {nextNotes}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs text-fg-muted">수정 요청과 새 버전은 팀에 공유됩니다.</span>
                <button className="btn-primary" disabled={sending || !!running || !room?.my_llm.ready} onClick={start} aria-busy={!!busyLabel || undefined}>
                  {busyLabel || (feedback.trim() ? "수정 요청 보내기" : "팀 의견을 모아 다시 쓰기")}
                </button>
              </div>
            </div>}
        </>}
        {failed?.feedback && !running && lostText === null && <button className="btn-ghost" onClick={() => setFeedback(failed.feedback)}>실패한 요청 불러오기</button>}
        <LlmLine room={room} />
      </div>
    </Card>
  );
}

export default function IdeaRoomPanel({ projectId, tick, progress, toast, archived }: { archived?: boolean; projectId: string; tick: number; progress: BusEvent[]; toast: Toast }) {
  const [room, setRoom] = useState<IdeaRoom | null>(null);
  const [expandedIds, setExpandedIds] = useState<Record<number, boolean>>({});
  const toggleNote = (id: number) => setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  const allNotes = room?.notes ?? [];
  const allExpanded = allNotes.length > 0 && allNotes.every((n) => !!expandedIds[n.id]);
  const toggleAllNotes = () => {
    if (allExpanded) setExpandedIds({});
    else setExpandedIds(Object.fromEntries(allNotes.map((n) => [n.id, true])));
  };
  const sequence = useRef(0);
  const [loadError, setLoadError] = useState(false);
  const load = useCallback(() => {
    const current = ++sequence.current;
    api.ideaRoom(projectId).then(data => {
      if (current === sequence.current) { setRoom(data); setLoadError(false); }
    }).catch(() => { if (current === sequence.current) setLoadError(true); });
  }, [projectId]);
  useEffect(() => { load(); }, [load, tick]);
  // 정리 · 작성 중에는 이벤트를 놓쳐도 끝을 알 수 있게 5초마다 다시 읽는다
  const busy = !!room && (room.notes.some((n) => n.status === "running") || room.drafts.some((d) => d.status === "running"));
  useEffect(() => { if (!busy) return; const t = window.setInterval(load, 5000); return () => window.clearInterval(t); }, [busy, load]);

  // 1.14.0 새 의견: 처음 읽은 목록을 기준으로, 이후 들어온 남의 의견이 화면 밖이면 「새 의견 N개」 버튼으로 알린다
  const seen = useRef<Set<number> | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const [unread, setUnread] = useState<number[]>([]);
  const [flash, setFlash] = useState<number[]>([]);
  const [pane, setPaneState] = useState<"draft" | "notes" | "">("");
  const [readyV, setReadyV] = useState(0);
  const gridRef = useRef<HTMLDivElement>(null);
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
  useEffect(() => { seen.current = null; setUnread([]); setFlash([]); setReadyV(0); paneY.current = {}; if (gridRef.current) gridRef.current.style.minHeight = ""; }, [projectId]);
  useEffect(() => {
    if (!room) return;
    if (!seen.current) { seen.current = new Set(room.notes.map((n) => n.id)); return; }
    const added = room.notes.filter((n) => !seen.current!.has(n.id));
    if (!added.length) return;
    added.forEach((n) => seen.current!.add(n.id));
    setFlash((f) => [...f, ...added.map((n) => n.id)]);
    const others = added.filter((n) => !n.mine).map((n) => n.id);
    const end = endRef.current?.getBoundingClientRect();
    const inView = !!end && end.top < window.innerHeight && end.bottom > 0 && end.width > 0;
    if (others.length && !inView) setUnread((u) => [...u, ...others]);
  }, [room]);
  useEffect(() => {
    const el = endRef.current;
    if (!el || !unread.length) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) setUnread([]); });
    io.observe(el);
    return () => io.disconnect();
  }, [unread.length]);
  const jump = useCallback((id: number) => {
    setPane("notes");
    window.requestAnimationFrame(() => revealElement(document.getElementById(`opinion-${id}`)));
  }, []);
  const showUnread = () => { const first = unread[0]; setUnread([]); if (first) jump(first); };
  const onReady = useCallback((v: number) => setReadyV(v), []);
  // 1.15.0: 읽는 중(이 영역까지 내려온 상태)에 옆 칸이 줄어 페이지가 짧아지면 브라우저가 스크롤을 끌어올려 읽던 의견이 움직인다.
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
  }, [projectId, room === null]); // eslint-disable-line react-hooks/exhaustive-deps
  const showDraft = () => {
    setReadyV(0);
    setPane("draft");
    window.requestAnimationFrame(() => revealElement(document.getElementById(`draft-head-${projectId}`), "start"));
  };
  const versionsOf = useMemo(() => {
    const m = new Map<number, number[]>();
    for (const d of [...(room?.drafts ?? [])].reverse()) if (d.status === "done") for (const id of d.note_ids ?? []) m.set(id, [...(m.get(id) ?? []), d.version ?? 0]);
    return m;
  }, [room]);
  if (loadError && !room) return <button className="btn-ghost" onClick={load}>팀 의견을 불러오지 못했습니다 · 다시 시도</button>;
  const hasDraft = !!room?.drafts.some((d) => d.status === "done");
  const active = pane || (hasDraft ? "draft" : "notes");
  activeRef.current = active;
  if (archived && !room?.notes.length && !room?.drafts.length) return null;
  const content = (
    <div className="space-y-4">
      {loadError && <button className="btn-ghost" onClick={load}>최신 의견 다시 불러오기</button>}
      <Steps room={room} />
      <IdeaTimeline key={projectId} room={room} onJump={jump} onShowDraft={showDraft} />
      <p className="sr-only" role="status">{unread.length ? `새 의견 ${unread.length}개가 올라왔습니다.` : ""}{readyV ? ` 제안서 v${readyV} 초안이 완성됐습니다.` : ""}</p>
      {/* 4.15.0 10.7: 모바일 보기는 분할 선택 두 칸 */}
      <div className="xl:hidden">
        <SegTabs label="아이디어방 보기" value={active} onChange={setPane} grow
          items={([["draft", "제안서 초안"], ["notes", `팀 자유의견 ${room?.notes.length ?? 0}개`]] as const).map(([k, label]) => ({ id: k, label,
            badge: k === "notes" && unread.length > 0 ? <span className="text-accent">새 {unread.length}</span> : k === "draft" && readyV > 0 ? <span className="text-accent">v{readyV} 완성</span> : undefined }))} />
      </div>
      <div ref={gridRef} className="grid gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        {/* 스크롤 고정 기준을 의견 칸에서 고르게 한다: 제안서 칸의 작성 중 표시가 사라져도 읽던 의견이 움직이지 않는다 */}
        <div className={`min-w-0 xl:[overflow-anchor:none] ${active === "draft" ? "" : "max-xl:hidden"}`}>
          <DraftCard projectId={projectId} room={room} progress={progress} toast={toast} reload={load} onJump={jump} onReady={onReady} />
        </div>
        <div className={`min-w-0 ${active === "notes" ? "" : "max-xl:hidden"}`}>
          <Card title="과제 자유의견" right={
            <div className="flex items-center gap-2">
              <span className="text-xs font-normal text-fg-muted">팀 기록 · {allNotes.length}개</span>
              {allNotes.length > 0 && (
                <button type="button" className="btn-ghost py-0.5 text-meta font-normal" onClick={toggleAllNotes}>
                  {allExpanded ? "모두 접기" : "모두 펼치기"}
                </button>
              )}
            </div>
          }>
            <Composer projectId={projectId} room={room} toast={toast} onDone={load} />
            {room && room.notes.length === 0 && <p className="px-4 py-6 text-center text-sm text-fg-muted">첫 의견을 올려 아이디어를 키워 보세요.</p>}
            {/* 4.15.0 10.7: 새 의견 알림은 목록 위에 붙는 glass-thin 알약(sticky top) */}
            {(unread.length > 0 || readyV > 0) && (
              <div className="pointer-events-none sticky top-2 z-sticky flex flex-wrap justify-center gap-2 py-2">
                {unread.length > 0 && <button className="glass-thin pointer-events-auto inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-sm font-medium text-accent shadow-e2" onClick={showUnread}>
                  <ArrowDown className="h-4 w-4" aria-hidden />새 의견 {unread.length}개 보기
                </button>}
                {readyV > 0 && <button className="glass-thin pointer-events-auto inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-sm font-medium text-fg shadow-e2" onClick={showDraft}>
                  <IconReport className="h-4 w-4" aria-hidden />v{readyV} 초안 보기
                </button>}
              </div>
            )}
            <ol className="idea-history divide-y divide-line" aria-label="시간순 팀 의견">
              {allNotes.map((n) => (
                <NoteItem key={n.id} n={n} projectId={projectId} progress={progress} canModerate={!!room?.can_moderate} toast={toast} reload={load}
                  isNew={flash.includes(n.id)} versions={versionsOf.get(n.id)}
                  expanded={!!expandedIds[n.id]} onToggle={() => toggleNote(n.id)} />
              ))}
            </ol>
            <div ref={endRef} aria-hidden className="h-px" />
          </Card>
        </div>
      </div>
    </div>
  );
  return archived ? <details>
    <summary className="cursor-pointer py-3 text-sm text-fg-secondary">아이디어방 기록 · 의견 {room?.notes.length}개</summary>
    {content}
  </details> : content;
}
