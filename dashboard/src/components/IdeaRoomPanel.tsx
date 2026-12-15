// Platform 1.11.0 아이디어방 — 과제 자유의견 · 내 AI 제안서
//  팀원 누구나 의견과 자료(그림 · 문서 · PPT · PDF · 표)를 올린다 → 올린 사람의 개인 AI(내 PC 구독)가 정리한다
//  → 누구든 자기 개인 AI로 「제안서 초안」을 쓴다(버전이 쌓인다) → 팀장이 정식 발의하면 리서치 · 전문 에이전트가 이어 받는다.
//  팀 API 키로 대신 돌리지 않는다. 내 AI가 준비되지 않으면 의견은 저장만 하고 「내 AI 연결」로 안내한다.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { FileText, ImageIcon, Paperclip, RefreshCw, Send, Sparkles, Trash2, X } from "lucide-react";
import { api, fmtAgo, type BusEvent, type IdeaDraft, type IdeaNote, type IdeaRoom } from "../api/client";
import { Card } from "./ui";
import AiWorking from "./AiWorking";
import { PersonalGlyph } from "./AiSignals";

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

function Steps({ room }: { room: IdeaRoom | null }) {
  const s = ideaStage(room);
  const items = [
    { n: "1", label: "자유의견", value: `${s.notes}개`, on: s.notes > 0 },
    { n: "2", label: "내 AI 정리", value: `${s.digested}/${s.notes}`, on: s.digested > 0 },
    { n: "3", label: "제안서 초안", value: s.version ? `v${s.version}` : "없음", on: s.version > 0 },
    { n: "4", label: "정식 발의", value: "리서치 · 전문 에이전트", on: false },
  ];
  return (
    <ol className="grid grid-cols-4 border border-line bg-ink-900 max-md:grid-cols-2" aria-label="아이디어 구체화 단계">
      {items.map((it, i) => (
        <li key={it.n} className={`flex items-center gap-2.5 px-4 py-3 ${i ? "border-l border-line max-md:[&:nth-child(3)]:border-l-0" : ""} max-md:[&:nth-child(n+3)]:border-t`}>
          <span className={`mono flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs ${it.on ? "border-brand bg-brand/15 text-zinc-100" : "border-line text-zinc-500"}`}>{it.n}</span>
          <span className="min-w-0">
            <span className="block text-xs text-zinc-400">{it.label}</span>
            <span className={`block truncate text-sm ${it.on ? "text-zinc-100" : "text-zinc-500"}`}>{it.value}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

function LlmLine({ room }: { room: IdeaRoom | null }) {
  const m = room?.my_llm;
  if (!m) return null;
  return m.ready
    ? <p className="text-xs text-zinc-400">정리 · 초안: <span className="text-zinc-200">{m.label}</span> (내 구독)</p>
    : <p className="text-xs text-amber-300/90">{m.label} <a className="underline underline-offset-2" href="#models">내 AI 연결</a></p>;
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
    <div className={`space-y-2 border-b border-line px-4 py-3 ${over ? "bg-brand/5" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}>
      <textarea className="input min-h-[5.5rem]" maxLength={4000} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="아이디어 · 자료 설명 · 반론을 자유롭게 적으세요. 그림 · 문서 · PPT · PDF를 끌어 놓아도 됩니다." aria-label="자유의견" />
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {files.map((f, i) => (
            <li key={i + f.name} className="inline-flex max-w-full items-center gap-1.5 rounded-sm border border-line px-2 py-1 text-xs text-zinc-300">
              {f.type.startsWith("image/") ? <ImageIcon className="h-3.5 w-3.5" /> : <FileText className="h-3.5 w-3.5" />}
              <span className="max-w-[12rem] truncate">{f.name}</span><span className="text-zinc-500">{kb(f.size)}</span>
              <button aria-label={`${f.name} 빼기`} className="text-zinc-400 hover:text-zinc-100" onClick={() => setFiles(files.filter((_, j) => j !== i))}><X className="h-3.5 w-3.5" /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button className="btn-ghost" onClick={() => input.current?.click()}><Paperclip className="h-4 w-4" />자료 첨부</button>
        <input ref={input} type="file" multiple accept={ACCEPT} className="sr-only" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        <div className="min-w-0 flex-1"><LlmLine room={room} /></div>
        <button className="btn-primary" disabled={busy || (!text.trim() && !files.length)} onClick={send}><Send className="h-4 w-4" />{busy ? "올리는 중" : "의견 올리기"}</button>
      </div>
    </div>
  );
}

function NoteItem({ n, projectId, progress, canModerate, toast, reload }: {
  n: IdeaNote; projectId: string; progress: BusEvent[]; canModerate: boolean; toast: Toast; reload: () => void;
}) {
  const [since] = useState(() => Date.now());
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); reload(); } catch (e: any) { toast(e.message, "err"); }
  };
  const images = n.files.filter((f) => f.kind === "image");
  const docs = n.files.filter((f) => f.kind !== "image");
  return (
    <li id={`opinion-${n.id}`} className="idea-event scroll-mt-20 space-y-2 px-4 py-4">
      <div className="flex items-baseline gap-2 text-sm">
        <span className="font-medium text-zinc-100">{n.author_name || n.author_email}</span>
        <time className="text-xs text-zinc-400" dateTime={n.created_at}>{stamp(n.created_at)}</time>
        <span className="mono text-zinc-400">#{n.id}</span>
        {(n.mine || canModerate) && (
          <button className="ml-auto text-zinc-500 hover:text-rose-300" aria-label="의견 지우기"
            onClick={() => window.confirm("팀 의견 기록에서 이 글을 삭제할까요?") && act(() => api.deleteIdeaNote(projectId, n.id), "지웠습니다.")}><Trash2 className="h-4 w-4" /></button>
        )}
      </div>
      {n.body && <p className="whitespace-pre-wrap text-sm text-zinc-200">{n.body}</p>}
      {images.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {images.map((f) => (
            <a key={f.stored} href={f.url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-sm border border-line" title={f.name}>
              <img src={f.url} alt={f.name} loading="lazy" className="h-24 w-32 object-cover" />
            </a>
          ))}
        </div>
      )}
      {docs.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {docs.map((f) => (
            <li key={f.stored}><a href={f.url} className="inline-flex max-w-full items-center gap-1.5 rounded-sm border border-line px-2 py-1 text-xs text-zinc-300 hover:border-line-strong">
              <FileText className="h-3.5 w-3.5" /><span className="max-w-[14rem] truncate">{f.name}</span><span className="text-zinc-500">{kb(f.bytes)}</span></a></li>
          ))}
        </ul>
      )}
      {n.status === "running" && <AiWorking projectId={projectId} source="personal" who={n.mine ? "" : n.author_name || "팀원"}
        title={n.mine ? "내 AI가 의견을 정리하는 중" : "올린 분의 개인 AI가 의견을 정리하는 중"} events={progress} since={since}
        hint="수동 승인 모드에서는 PC의 Connect 알림을 확인하세요" />}
      {n.status === "done" && n.digest && (
        <div className="rounded-sm border border-line bg-ink-950 px-3 py-2">
          <div className="mb-1 flex items-center gap-1.5 text-xs text-zinc-400"><PersonalGlyph size={14} state="done" title="개인 AI가 작성" />
            {n.author_name || "올린 분"}의 {PROVIDER[n.provider] || "개인 AI"} 정리</div>
          <div className="markdown text-sm"><ReactMarkdown remarkPlugins={[remarkGfm]}>{n.digest}</ReactMarkdown></div>
        </div>
      )}
      {(n.status === "waiting" || n.status === "error") && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className={n.status === "error" ? "text-rose-300" : "text-zinc-400"}>
            {n.status === "error" ? `정리 실패: ${n.error}` : n.mine ? "아직 정리 전입니다." : "올린 분의 개인 AI로 정리를 기다립니다."}</span>
          {n.mine && <button className="btn-ghost px-2 py-1 text-xs" onClick={() => act(() => api.digestIdeaNote(projectId, n.id), "내 AI로 정리를 시작했습니다.")}>
            <RefreshCw className="h-3.5 w-3.5" />내 AI로 정리</button>}
        </div>
      )}
    </li>
  );
}

function DraftCard({ projectId, room, progress, toast, reload }: { projectId: string; room: IdeaRoom | null; progress: BusEvent[]; toast: Toast; reload: () => void }) {
  const done = useMemo(() => (room?.drafts ?? []).filter((d) => d.status === "done"), [room]);
  const running = (room?.drafts ?? []).find((d) => d.status === "running");
  const failed = room?.drafts[0]?.status === "error" ? room.drafts[0] : null;
  const [pick, setPick] = useState<number | null>(null);
  const [since, setSince] = useState(() => Date.now());
  const shown: IdeaDraft | undefined = done.find((d) => d.id === pick) ?? done[0];
  const [feedback, setFeedback] = useState("");
  const [sending, setSending] = useState(false);
  const fresh = shown?.note_ids?.length
    ? (room?.notes ?? []).filter(n => !shown.note_ids.includes(n.id)).length
    : (room?.notes.length ?? 0) - (shown?.note_count ?? 0);
  const start = async () => {
    if (sending || running) return;
    setSending(true);
    setSince(Date.now());
    try {
      await api.ideaDraft(projectId, feedback.trim(), done[0]?.id);
      setFeedback("");
      setPick(null);
      toast("팀 의견을 모아 제안서를 작성합니다.", "ok");
      reload();
    } catch (e: any) {
      toast(e.message, "err");
      reload();
    } finally { setSending(false); }
  };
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
          <Sparkles className="h-4 w-4" />내 AI로 초안 쓰기</button>}
      </div>}>
      <div className="space-y-3 px-5 py-4">
        {(room?.notes.length ?? 0) > 100 && <p className="text-xs text-zinc-400">긴 토론은 내 AI가 여러 번 나눠 정리할 수 있습니다.</p>}

        {running && <AiWorking projectId={projectId} source="personal" who={running.author_email === room?.me ? "" : running.author_name || "팀원"} title={`${running.author_name || "팀원"}님의 개인 AI가 제안서를 쓰는 중`} events={progress}
          since={Math.min(since, Date.parse(running.created_at) || since)} hint="수동 승인 모드에서는 PC의 Connect 알림을 확인하세요" />}
        {failed && !running && <p className="text-sm text-rose-300">마지막 작성 실패: {failed.error}</p>}
        {shown ? (
          <>
            <div className="flex flex-wrap items-center gap-x-3 text-xs text-zinc-400">
              <span>v{shown.version} · {shown.author_name || shown.author_email} · {PROVIDER[shown.provider] || "개인 AI"}</span>
              <span>의견 {shown.note_count}개 참조 · {fmtAgo(shown.finished_at || shown.created_at)}</span>
              {fresh > 0 && <span className="text-amber-300/90">새 의견 {fresh}개 미반영</span>}
            </div>
            {!!shown.note_ids?.length && <details className="text-xs text-zinc-400">
              <summary className="cursor-pointer">이 버전에 사용한 의견 보기</summary>
              <ul className="mt-2 space-y-1">
                {shown.note_ids.map(id => {
                  const note = room?.notes.find(n => n.id === id);
                  return <li key={id}>{note ? <button className="block w-full truncate text-left hover:text-emerald-300"
                    onClick={() => document.getElementById(`opinion-${id}`)?.scrollIntoView({ block: "center" })}>
                    #{id} {note.author_name || note.author_email} · {note.body || note.files[0]?.name}
                  </button> : `#${id} 삭제된 의견`}</li>;
                })}
              </ul>
            </details>}
            <div className="markdown max-h-[640px] overflow-y-auto text-sm"><ReactMarkdown remarkPlugins={[remarkGfm]}>{shown.content_md}</ReactMarkdown></div>
          </>
        ) : !running && <p className="text-sm text-zinc-400">아직 초안이 없습니다. 의견이 모이면 내 AI로 초안을 쓰세요.</p>}
        {done.length > 0 && <>
          <ol className="space-y-2 border-t border-line pt-3" aria-label="제안서 수정 대화">
            {[...done].reverse().map(d => <li key={d.id} className="space-y-1 text-sm">
              {d.feedback && <p className="whitespace-pre-wrap break-words text-zinc-200">
                <b>{d.author_name || d.author_email}</b> · {d.feedback}
              </p>}
              <button className="text-left text-emerald-300 hover:underline" onClick={() => setPick(d.id)}>
                {PROVIDER[d.provider] || "개인 AI"} · v{d.version} 열기 · {stamp(d.created_at)}
              </button>
            </li>)}
          </ol>
          {shown?.id !== done[0].id
            ? <button className="btn-ghost" onClick={() => setPick(null)}>최신 제안서로 돌아가서 수정</button>
            : <div className="space-y-2">
              <textarea className="input min-h-20" value={feedback} disabled={sending || !!running} maxLength={2000}
                onChange={e => setFeedback(e.target.value)} aria-label="제안서 수정 요청"
                placeholder="예: 3번 의견의 발열 우려를 반영하고, 검증 방법 두 가지를 비교해 줘." />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs text-zinc-400">수정 요청과 새 버전은 팀에 공유됩니다.</span>
                <button className="btn-primary" disabled={sending || !!running || !room?.my_llm.ready} onClick={start}>
                  {feedback.trim() ? "수정 요청 보내기" : "팀 의견 반영해 다시 쓰기"}
                </button>
              </div>
            </div>}
        </>}
        {failed?.feedback && !running && <button className="btn-ghost" onClick={() => setFeedback(failed.feedback)}>실패한 요청 불러오기</button>}
        <LlmLine room={room} />
      </div>
    </Card>
  );
}

export default function IdeaRoomPanel({ projectId, tick, progress, toast, archived }: { archived?: boolean; projectId: string; tick: number; progress: BusEvent[]; toast: Toast }) {
  const [room, setRoom] = useState<IdeaRoom | null>(null);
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
  if (loadError && !room) return <button className="btn-ghost" onClick={load}>팀 의견을 불러오지 못했습니다 · 다시 시도</button>;
  if (archived && !room?.notes.length && !room?.drafts.length) return null;
  const content = (
    <div className="space-y-4">
      {loadError && <button className="btn-ghost" onClick={load}>최신 의견 다시 불러오기</button>}
      <Steps room={room} />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <DraftCard projectId={projectId} room={room} progress={progress} toast={toast} reload={load} />
        <Card title="과제 자유의견" right={<span className="text-xs font-normal text-zinc-400">팀 기록 · {room?.notes.length ?? 0}개</span>}>
          <Composer projectId={projectId} room={room} toast={toast} onDone={load} />
          {room && room.notes.length === 0 && <p className="px-4 py-6 text-center text-sm text-zinc-400">첫 의견을 올려 아이디어를 키워 보세요.</p>}
          <ol className="idea-history divide-y divide-line" aria-label="시간순 팀 의견">
            {(room?.notes ?? []).map((n) => (
              <NoteItem key={n.id} n={n} projectId={projectId} progress={progress} canModerate={!!room?.can_moderate} toast={toast} reload={load} />
            ))}
          </ol>
        </Card>
      </div>
    </div>
  );
  return archived ? <details>
    <summary className="cursor-pointer py-3 text-sm text-zinc-300">아이디어방 기록 · 의견 {room?.notes.length}개</summary>
    {content}
  </details> : content;
}
