// Platform 4.83.0 · 나의 워크스페이스 (RD-AX 5.0 작업 단위 05, ADR 083)
//  · 일반 질문 · 업무방 · 임시 대화를 나눠 두고, 다른 기기에서도 서버에 저장된 방 · 위치 · 초안으로 이어 간다(4.1, U01 · U02)
//  · 방 안: 복사 · 다시 답하기 · 질문 고치기(새 갈래) · 여기서 대화 나누기 · 기억에 추가. 갈래는 ‹ 2/3 › 로 오간다
//  · 기억: 사용자가 정한 것만. 답마다 「참고한 기억」을 열고 이번만 제외 · 이 기억 없이 다시 보기 · 잊기(29.4)
//  · 과제 자료는 읽지 않는다(18.1 과제 자동 참조 꺼짐). 오른쪽 작업 패널 · 셸 배치는 단위 11 이 맡는다
//  · 4.89.0(단위 06): 그림 · PDF · 표를 붙이고 읽은 범위 · 실패 복구를 보인다. 방마다 내 AI 경로를 고른다(components/RoomAttach)
//  · 4.90.0(단위 07): 답 아래 「팀에 제안」 → 고른 문장 · 표시한 그림 영역만 아이디어방 사본으로(components/ShareSheet). 답 아래에 사본 번호가 돌아온다
//  · 4.97.0(단위 19): 보낸 사본 줄의 「메일 초안」 → 그 사본(가린 그림 포함)만으로 회사 메일 초안. 보내기 전에 받는 사람의 공개 범위를 다시 본다
import { forwardRef, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError } from "../api/client";
import { markTurnFinished, meAssets, meShare, rooms, type Attach } from "../api/rooms";
import ShareSheet from "../components/ShareSheet";
import MailDraftModal, { type MailDraftInit } from "../components/MailDraftModal";
import type { Handoff } from "../lib/share";
import {
  AttachBar, DropZone, IssueBox, pasteHandler, RecoveryButtons, RouteChooser, SendTarget, TurnFiles, TurnRefs, useAttachments,
} from "../components/RoomAttach";
import { assetIssue, looksLikeTable, otherFamily, type AiRoutes, type Issue } from "../lib/assets";
import { Empty, PageHeader, Word } from "../components/ui";
import Markdown from "../components/Markdown";
import RoomProposals from "../components/RoomProposals";
import { SegChoice, SegTabs } from "../components/SegTabs";
import { ask, askValue } from "../lib/ask";
import { copyText } from "../lib/clipboard";
import {
  branchLabel, branchStep, conflictAction, daysLeft, groupRooms, leafOf, MEMORY_MODE_LABEL, pendingTurn, STARTERS, statusLine, usedMemories,
  type Memory, type MemoryMode, type Room, type RoomKind, type RoomView, type Turn,
} from "../lib/rooms";

const DRAFT_SAVE_MS = 1200; // 쓰기를 멈추고 잠시 뒤 서버에 초안 저장(다른 기기에서 이어 쓰기)
type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type View = "active" | "archived" | "trash";

const KIND_ITEMS: { id: RoomKind; label: string }[] = [
  { id: "general", label: "일반 질문" }, { id: "work", label: "업무방" }, { id: "temp", label: "임시 대화" }];

export default function MyRoomsPage({ roomId, go, toast, openModels }: { roomId?: string; go: (id?: string) => void; toast: Toast; openModels?: () => void }) {
  const [view, setView] = useState<View>("active");
  const [q, setQ] = useState("");
  const [list, setList] = useState<Room[] | null>(null);
  const [listErr, setListErr] = useState("");
  const [data, setData] = useState<RoomView | null>(null);
  const [loadErr, setLoadErr] = useState("");
  const [mems, setMems] = useState<Memory[]>([]);
  const [routes, setRoutes] = useState<AiRoutes | null>(null);
  const resumed = useRef(false);
  // 내 AI 경로: 방을 열 때 · 창으로 돌아올 때 다시 읽는다(PC 켜짐 · 로그인 갱신을 따라간다). 요청은 보내지 않는다
  const loadRoutes = useCallback(() => { meAssets.routes().then(setRoutes).catch(() => undefined); }, []);
  useEffect(() => {
    loadRoutes();
    const on = () => { if (document.visibilityState === "visible") loadRoutes(); };
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, [loadRoutes, roomId]);

  const loadList = useCallback(() => {
    rooms.list({ view, q }).then((r) => { setList(r.rooms); setListErr(""); }).catch((e) => setListErr(e.message));
  }, [view, q]);
  useEffect(() => { const t = window.setTimeout(loadList, q ? 250 : 0); return () => window.clearTimeout(t); }, [loadList, q]);

  const loadRoom = useCallback(async (id: string) => {
    try {
      const v = await rooms.get(id);
      setData(v); setLoadErr("");
      rooms.memories(id).then((m) => setMems(m.memories)).catch(() => undefined);
      const last = v.turns[v.turns.length - 1];
      if (last && last.status !== "pending") rooms.read(id, last.turn_id).catch(() => undefined);
    } catch (e: any) {
      setData(null); setLoadErr(e instanceof ApiError && e.status === 404 ? "이 방을 찾을 수 없습니다. 지웠거나 다른 계정의 방입니다." : e.message);
    }
  }, []);

  // 주소에 방이 없으면 서버에 저장된 마지막 방을 연다(다른 기기에서 이어 가기). 한 번만
  const goRef = useRef(go);
  goRef.current = go;
  useEffect(() => {
    if (roomId) { void loadRoom(roomId); return; }
    setData(null);
    if (resumed.current) return;
    resumed.current = true;
    rooms.resume().then((r) => { if (r.room) goRef.current(r.room.room_id); }).catch(() => undefined);
  }, [roomId, loadRoom]);

  // 도는 답이 있으면 그 답 자리를 읽어 붙는다(다른 기기에서 시작한 답도 다시 돌리지 않는다)
  const pending = data ? pendingTurn(data.turns) : undefined;
  useEffect(() => {
    if (!data || !pending) return;
    const id = data.room.room_id;
    const t = window.setInterval(async () => {
      try {
        const { turn } = await rooms.turn(id, pending.turn_id);
        if (turn.status === "pending") {
          setData((d) => d && d.room.room_id === id ? { ...d, turns: d.turns.map((x) => x.turn_id === turn.turn_id ? { ...x, content: turn.content } : x) } : d);
        } else {
          markTurnFinished(turn.turn_id);
          await loadRoom(id);
          loadList();
        }
      } catch { /* 다음 번에 다시 읽는다 */ }
    }, 800);
    return () => window.clearInterval(t);
  }, [data?.room.room_id, pending?.turn_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const open = (id: string) => { if (id !== roomId) go(id); };
  const started = (room: Room) => { loadList(); go(room.room_id); };

  return (
    <div className="space-y-4">
      <PageHeader title="나의 워크스페이스" desc="일반 질문과 업무방을 나눠 두고, 다른 기기에서도 같은 자리에서 이어 갑니다. 이 방들은 나만 봅니다." />
      <div className="rooms-grid" data-open={roomId ? "room" : "list"}>
        <aside className="rooms-side card" aria-label="내 대화 목록">
          <div className="rooms-side-h">
            <button type="button" className="btn-primary w-full" onClick={() => go(undefined)}>새 대화</button>
            <input className="input w-full" type="search" placeholder="제목 · 본문 찾기" aria-label="내 대화 찾기" value={q}
              onChange={(e) => setQ(e.target.value)} />
            <SegTabs label="목록 종류" size="sm" grow value={view} onChange={setView}
              items={[{ id: "active", label: "대화" }, { id: "archived", label: "보관" }, { id: "trash", label: "휴지통" }]} />
          </div>
          <RoomList rooms={list} err={listErr} view={view} q={q} current={roomId} onOpen={open} onChanged={() => { loadList(); if (roomId) void loadRoom(roomId); }} toast={toast} />
        </aside>
        <section className="rooms-main card" aria-label="대화">
          {roomId && loadErr && <div className="p-5"><Empty title="방을 열지 못했습니다">{loadErr}</Empty></div>}
          {!roomId && <NewRoom onStarted={started} toast={toast} routes={routes} />}
          {roomId && data && (
            <RoomPane key={data.room.room_id} data={data} mems={mems} reload={() => loadRoom(data.room.room_id)} reloadList={loadList}
              openRoom={(id) => go(id)} newRoom={(text, kind) => rooms.start(text, kind).then((r) => started(r.room))}
              back={() => go(undefined)} toast={toast} routes={routes} reloadRoutes={loadRoutes} openModels={openModels} />
          )}
        </section>
      </div>
    </div>
  );
}

function RoomList({ rooms: list, err, view, q, current, onOpen, onChanged, toast }: {
  rooms: Room[] | null; err: string; view: View; q: string; current?: string; onOpen: (id: string) => void; onChanged: () => void; toast: Toast;
}) {
  if (err) return <p className="rooms-note" role="alert">{err}</p>;
  if (!list) return <p className="rooms-note">불러오는 중입니다.</p>;
  if (!list.length) return <p className="rooms-note">{q ? "찾는 대화가 없습니다. 임시 대화와 지운 대화는 찾지 않습니다." : view === "trash" ? "휴지통이 비어 있습니다." : view === "archived" ? "보관한 대화가 없습니다." : "아직 대화가 없습니다. 첫 질문을 보내면 방이 생깁니다."}</p>;
  const now = new Date();
  const act = (p: Promise<unknown>, ok: string) => p.then(() => { toast(ok, "ok"); onChanged(); }).catch((e) => toast(e.message, "err"));
  return (
    <div className="rooms-list">
      {groupRooms(list, now).map((g) => (
        <div key={g.label}>
          <p className="rooms-group">{g.label}</p>
          <ul>
            {g.rooms.map((r) => (
              <li key={r.room_id} className="rooms-row" data-on={r.room_id === current || undefined}>
                <button type="button" className="rooms-row-b" onClick={() => view !== "trash" && onOpen(r.room_id)} disabled={view === "trash"}
                  aria-current={r.room_id === current ? "page" : undefined}>
                  <span className="rooms-row-t">{r.title}</span>
                  <span className="rooms-row-d">
                    <Word tone={r.kind === "work" ? "accent" : "muted"}>{r.kind_label}</Word>
                    {r.pending && <Word tone="run">답 준비 중</Word>}
                    {r.unread && <Word tone="accent">새 답</Word>}
                    {view === "trash" && <Word tone="warn">{daysLeft(r.purge_after, now)}일 뒤 영구 삭제</Word>}
                  </span>
                  {(r.match?.snippet || r.last_line) && <span className="rooms-row-s">{r.match?.snippet || r.last_line}</span>}
                </button>
                {view === "trash" && (
                  <span className="rooms-row-a">
                    <button type="button" className="btn-quiet" onClick={() => act(rooms.restore(r.room_id), "대화를 되살렸습니다.")}>복구</button>
                    <button type="button" className="btn-quiet" onClick={async () => {
                      if (await ask({ title: "이 대화를 영구 삭제할까요?", body: "본문 · 갈래 · 이 방의 기억이 지워지고 되돌릴 수 없습니다.", ok: "영구 삭제", danger: true }))
                        void act(rooms.remove(r.room_id, true), "영구 삭제했습니다.");
                    }}>영구 삭제</button>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function NewRoom({ onStarted, toast, routes }: { onStarted: (r: Room) => void; toast: Toast; routes: AiRoutes | null }) {
  const [kind, setKind] = useState<RoomKind>("general");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState("mine");
  const [issue, setIssue] = useState<Issue | null>(null);
  const [whenReady, setWhenReady] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  const pick = useRef<HTMLInputElement>(null);
  const att = useAttachments("", toast);
  useEffect(() => { ref.current?.focus(); }, []);
  const send = async (t = text, onIssue: Attach["on_issue"] = "") => {
    if (!t.trim() || busy) return;
    setBusy(true);
    const ids = att.items.filter((a) => !a.asset_id.startsWith("up_")).map((a) => a.asset_id);
    try {
      onStarted((await rooms.start(t.trim(), kind, { asset_ids: ids, on_issue: onIssue, model_route: mode })).room);
      setText(""); setIssue(null); att.clear();
    } catch (e: any) {
      const is = e instanceof ApiError && e.status === 409 ? assetIssue(e.detail) : null;
      if (is) setIssue(is); else toast(e.message, "err");
    } finally { setBusy(false); }
  };
  // 준비되면 보내기: 붙인 자료가 다 읽히면 한 번 보낸다
  useEffect(() => { if (whenReady && !att.busy) { setWhenReady(false); void send(); } }, [whenReady, att.busy]); // eslint-disable-line react-hooks/exhaustive-deps
  const choose = (id: string) => {
    setIssue(null);
    if (id === "send_when_ready") setWhenReady(true);
    else if (id === "send_without") void send(text, "without");
    else if (id === "name_only") void send(text, "name_only");
    else if (id === "retry") toast("열 수 없음으로 표시된 파일의 「이 파일만 다시 올리기」를 눌러 주세요.", "info");
    else if (id === "use_team") toast("팀 경로는 방을 만든 뒤 방 위쪽 「내 AI」에서 동의하고 고를 수 있습니다. 지금은 이름만 보내거나 빼고 보낼 수 있습니다.", "info");
  };
  return (
    <div className="rooms-new">
      <div className="rooms-bar">
        <Word tone="muted">나만 보기</Word>
        <Word tone="muted">과제 참조 없음</Word>
        <RouteChooser routes={routes} mode={mode} onChange={(m) => setMode(m)} allowTeam={false} />
        <span className="ml-auto"><SegChoice label="대화 종류" value={kind} onChange={setKind} items={KIND_ITEMS} /></span>
      </div>
      <p className="rooms-lead">어떤 일을 같이 할까요?</p>
      <p className="rooms-note">{kind === "temp" ? "임시 대화는 기억을 쓰지도 만들지도 않고, 검색에 나오지 않으며 하루 뒤 지워집니다." : "과제 · 일정 · 팀원 자료는 불러오지 않습니다. 첫 질문을 보내면 방이 생깁니다."}</p>
      <div className="rooms-starters">
        {STARTERS.map((s) => <button key={s} type="button" className="btn-ghost" disabled={busy} onClick={() => void send(s)}>{s}</button>)}
      </div>
      {issue && <IssueBox issue={issue} onChoose={choose} onClose={() => setIssue(null)} />}
      {whenReady && <p className="rooms-note">자료를 다 읽으면 보냅니다.</p>}
      <DropZone att={att}>
        <AttachBar att={att} pickRef={pick} />
        <Composer ref={ref} value={text} onChange={setText} onSend={() => void send()} busy={busy} label="첫 질문"
          onPaste={pasteHandler(att, looksLikeTable)} onAttach={() => pick.current?.click()}
          footer={<SendTarget routes={routes} mode={mode} files={att.items.length} />} />
      </DropZone>
    </div>
  );
}

const Composer = forwardRef<HTMLTextAreaElement, {
  value: string; onChange: (v: string) => void; onSend: () => void; busy: boolean; label: string; hint?: string;
  footer?: ReactNode; onPaste?: (e: React.ClipboardEvent) => void; onAttach?: () => void;
}>(
  function Composer({ value, onChange, onSend, busy, label, hint, footer, onPaste, onAttach }, ref) {
    return (
      <form className="rooms-compose" onSubmit={(e) => { e.preventDefault(); onSend(); }}>
        <textarea ref={ref} className="input" rows={3} aria-label={label} value={value} maxLength={4000} placeholder="질문이나 할 일을 적어 주세요. Enter 로 보내고, Shift+Enter 로 줄을 바꿉니다."
          onChange={(e) => onChange(e.target.value)} onPaste={onPaste}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend(); } }} />
        <div className="rooms-compose-f">
          {footer ? <span className="min-w-0 flex-1">{footer}{hint && <span className="rooms-note">{hint}</span>}</span>
            : <span className="rooms-note">{hint || "보내는 곳: AX 답변 모델 · 팀에 공유되는 항목 없음"}</span>}
          <span className="flex gap-2">
            {onAttach && <button type="button" className="btn-ghost" onClick={onAttach} title="그림 · PDF · 표 · 문서. 붙여 넣기와 끌어 놓기도 됩니다">자료 추가</button>}
            <button type="submit" className="btn-primary" disabled={busy || !value.trim()}>보내기</button>
          </span>
        </div>
      </form>
    );
  });

function RoomPane({ data, mems, reload, reloadList, openRoom, newRoom, back, toast, routes, reloadRoutes, openModels }: {
  data: RoomView; mems: Memory[]; reload: () => Promise<void>; reloadList: () => void; openRoom: (id: string) => void;
  newRoom: (text: string, kind: RoomKind) => Promise<void>; back: () => void; toast: Toast;
  routes: AiRoutes | null; reloadRoutes: () => void; openModels?: () => void;
}) {
  const { room, turns } = data;
  const [text, setText] = useState(data.draft.text);
  const [conflict, setConflict] = useState<{ kind: string; message: string } | null>(null);
  const [queued, setQueued] = useState("");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [showMem, setShowMem] = useState(false);
  const [issue, setIssue] = useState<Issue | null>(null);
  const [whenReady, setWhenReady] = useState(false);
  const [sharing, setSharing] = useState<Turn | null>(null);
  const [sent, setSent] = useState<Handoff[]>([]);
  const [mailInit, setMailInit] = useState<MailDraftInit | null>(null);
  const loadSent = useCallback(() => { meShare.list(room.room_id).then((r) => setSent(r.handoffs)).catch(() => setSent([])); }, [room.room_id]);
  useEffect(() => { loadSent(); }, [loadSent]);
  const pick = useRef<HTMLInputElement>(null);
  const att = useAttachments("", toast); // 방에는 보낼 때 붙는다. 보내기 전에 뺀 자료는 바로 지운다
  const pending = pendingTurn(turns);
  const leaf = leafOf(data);
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [turns.length]);

  // 초안은 서버에 둔다: 다른 기기에서 같은 방을 열면 쓰던 글이 있다(1초 멈추면 저장)
  const saved = useRef(data.draft.text);
  useEffect(() => {
    if (text === saved.current) return;
    const t = window.setTimeout(() => { saved.current = text; rooms.draft(room.room_id, text, leaf).catch(() => undefined); }, DRAFT_SAVE_MS);
    return () => window.clearTimeout(t);
  }, [text, room.room_id, leaf]);

  const run = async (p: Promise<unknown>, ok?: string) => {
    try { await p; if (ok) toast(ok, "ok"); setConflict(null); setIssue(null); await reload(); reloadList(); return true; }
    catch (e: any) {
      const is = e instanceof ApiError && e.status === 409 ? assetIssue(e.detail) : null;
      if (is) setIssue(is);
      else if (e instanceof ApiError && e.status === 409 && (e.detail as any)?.code === "team_consent") toast(e.message, "err");
      else if (e instanceof ApiError && e.status === 409) { setConflict(conflictAction(e.detail)); await reload(); }
      else toast(e.message, "err");
      return false;
    }
  };
  const send = async (t = text, onIssue: Attach["on_issue"] = "") => {
    if (!t.trim()) return;
    const ids = att.items.filter((a) => !a.asset_id.startsWith("up_")).map((a) => a.asset_id);
    if (await run(rooms.send(room.room_id, t.trim(), leaf, ids.length ? { asset_ids: ids, on_issue: onIssue } : undefined))) {
      setText(""); saved.current = ""; setQueued(""); att.clear();
    }
  };
  useEffect(() => { if (whenReady && !att.busy) { setWhenReady(false); void send(); } }, [whenReady, att.busy]); // eslint-disable-line react-hooks/exhaustive-deps
  const setRoute = async (mode: string, consent?: boolean) => {
    const ok = await run(rooms.patch(room.room_id, consent ? { model_route: mode, team_consent: true } : { model_route: mode }),
      mode === "team" ? "이 방은 팀 경로로 답합니다(팀 사용량 차감)." : "답을 보낼 경로를 바꿨습니다.");
    reloadRoutes();
    return ok;
  };
  const choose = async (id: string) => {
    setIssue(null);
    if (id === "send_when_ready") setWhenReady(true);
    else if (id === "send_without") void send(text, "without");
    else if (id === "name_only") void send(text, "name_only");
    else if (id === "retry") toast("열 수 없음으로 표시된 파일의 「이 파일만 다시 올리기」를 눌러 주세요.", "info");
    else if (id === "use_team" && await ask({ title: "팀 경로로 바꿀까요?", ok: "팀 경로 쓰기",
      body: "이 방의 답을 팀 사용량에서 차감되는 팀 경로로 만듭니다. 그림과 고른 자료가 팀 공용 모델로 갑니다." })) {
      if (await setRoute("team", true)) void send();
    }
  };
  // 받지 못한 답의 복구(11.6): 다른 내 모델 · 팀 경로 · 내 연결로 바꾼 뒤 같은 질문을 다시 답한다
  const recover = async (t: Turn, action: string) => {
    if (action === "connect") { if (openModels) openModels(); else toast("「내 AI 연결」 화면에서 PC와 구독을 확인해 주세요.", "info"); return; }
    if (action === "retry") { void run(rooms.regenerate(room.room_id, t.turn_id)); return; }
    let mode = "";
    if (action === "other_model") mode = otherFamily(t.other_families, room.model_route) ? `mine:${otherFamily(t.other_families, room.model_route)}` : "mine";
    if (action === "mine") mode = "mine";
    if (action === "team") {
      if (!(await ask({ title: "팀 경로로 바꿀까요?", ok: "팀 경로 쓰기", body: "이 방의 답을 팀 사용량에서 차감되는 팀 경로로 만듭니다. 질문과 고른 자료가 팀 공용 모델로 갑니다." }))) return;
      if (await setRoute("team", true)) void run(rooms.regenerate(room.room_id, t.turn_id));
      return;
    }
    if (mode && (await setRoute(mode))) void run(rooms.regenerate(room.room_id, t.turn_id));
  };
  // 응답 뒤에 보내기: 지금 답이 끝나면 한 번 보낸다(갈래 끝이 바뀌므로 새 부모로 보낸다)
  useEffect(() => { if (queued && !pending) void send(queued); }, [queued, pending]); // eslint-disable-line react-hooks/exhaustive-deps

  const memById = useMemo(() => new Map(mems.map((m) => [m.memory_id, m])), [mems]);
  const patch = (p: Parameters<typeof rooms.patch>[1], ok: string) => run(rooms.patch(room.room_id, p), ok);

  return (
    <div className="rooms-pane">
      <div className="rooms-bar">
        <button type="button" className="btn-quiet md:hidden" onClick={back}>목록</button>
        {renaming !== null ? (
          <form className="flex min-w-0 flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void patch({ title: renaming }, "이름을 바꿨습니다.").then(() => setRenaming(null)); }}>
            <input className="input min-w-0 flex-1" value={renaming} maxLength={60} aria-label="방 이름" onChange={(e) => setRenaming(e.target.value)} autoFocus />
            <button type="submit" className="btn-ghost">저장</button>
            <button type="button" className="btn-quiet" onClick={() => setRenaming(null)}>취소</button>
          </form>
        ) : (
          <h2 className="rooms-title" title="누르면 이름을 바꿉니다"><button type="button" onClick={() => setRenaming(room.title)}>{room.title}</button></h2>
        )}
        <Word tone="muted">나만 보기</Word>
        <Word tone="muted">과제 참조 없음</Word>
      </div>
      <div className="rooms-bar rooms-bar-sub">
        {room.kind === "temp" ? <Word tone="warn">임시 대화 · 기억과 검색에서 빠짐</Word> : (
          <SegChoice label="방 종류" value={room.kind} onChange={(k) => void patch({ kind: k }, "방 종류를 바꿨습니다.")}
            items={KIND_ITEMS.filter((k) => k.id !== "temp")} />
        )}
        <RouteChooser routes={routes} mode={room.model_route} allowTeam
          onChange={(m, consent) => void setRoute(m, consent)} />
        {room.kind !== "temp" && (
          <label className="rooms-inline">기억
            <select className="input" value={room.memory_mode} onChange={(e) => void patch({ memory_mode: e.target.value as MemoryMode }, "기억 사용 범위를 바꿨습니다.")}>
              {(Object.keys(MEMORY_MODE_LABEL) as MemoryMode[]).map((k) => <option key={k} value={k}>{MEMORY_MODE_LABEL[k]}</option>)}
            </select>
          </label>
        )}
        <span className="ml-auto flex flex-wrap gap-1">
          {room.kind !== "temp" && <button type="button" className="btn-quiet" aria-expanded={showMem} onClick={() => setShowMem((v) => !v)}>기억 관리</button>}
          <button type="button" className="btn-quiet" onClick={() => void patch({ pinned: !room.pinned }, room.pinned ? "고정을 풀었습니다." : "목록 위에 고정했습니다.")}>{room.pinned ? "고정 풀기" : "고정"}</button>
          <button type="button" className="btn-quiet" onClick={() => void patch({ archived: !room.archived }, room.archived ? "보관을 풀었습니다." : "보관했습니다. 보관 목록에서 찾을 수 있습니다.")}>{room.archived ? "보관 풀기" : "보관"}</button>
          <a className="btn-quiet" href={rooms.exportUrl(room.room_id)} download>내보내기</a>
          <button type="button" className="btn-quiet" onClick={async () => {
            const kept = sent.length ? ` 팀에 보낸 사본 ${sent.length}건은 팀 자료라 그대로 남습니다.` : "";
            if (!(await ask({ title: "이 대화를 휴지통으로 옮길까요?", body: `목록 · 찾기 · 기억 사용에서 바로 빠지고, 14일 안에는 되살릴 수 있습니다.${kept}`, ok: "휴지통으로 옮기기" }))) return;
            try { await rooms.remove(room.room_id); toast("휴지통으로 옮겼습니다.", "ok"); reloadList(); back(); } catch (e: any) { toast(e.message, "err"); }
          }}>삭제</button>
        </span>
      </div>
      {showMem && <MemoryPanel room={room} mems={mems} reload={reload} toast={toast} />}
      <RoomProposals key={room.room_id} roomId={room.room_id} toast={toast} />

      <ol className="rooms-turns">
        {turns.map((t) => (
          <li key={t.turn_id} className="rooms-turn" data-role={t.role}>
            <div className="rooms-turn-h">
              <span className="rooms-who">{t.role === "user" ? "나" : "AX"}</span>
              {branchLabel(t) && (
                <span className="rooms-branch" aria-label={`갈래 ${branchLabel(t)}`}>
                  <button type="button" className="btn-quiet" disabled={!branchStep(t, -1) || !!pending} aria-label="이전 갈래"
                    onClick={() => void run(rooms.select(room.room_id, branchStep(t, -1)))}>‹</button>
                  <span className="num">{branchLabel(t)}</span>
                  <button type="button" className="btn-quiet" disabled={!branchStep(t, 1) || !!pending} aria-label="다음 갈래"
                    onClick={() => void run(rooms.select(room.room_id, branchStep(t, 1)))}>›</button>
                </span>
              )}
            </div>
            {t.role === "user" && editing?.id === t.turn_id ? (
              <form className="rooms-edit" onSubmit={(e) => { e.preventDefault(); void run(rooms.edit(room.room_id, t.turn_id, editing.text)).then((ok) => ok && setEditing(null)); }}>
                <textarea className="input" rows={3} value={editing.text} aria-label="질문 고치기" onChange={(e) => setEditing({ id: t.turn_id, text: e.target.value })} />
                <span className="flex gap-2"><button type="submit" className="btn-ghost" disabled={!editing.text.trim()}>고친 질문으로 새 갈래</button>
                  <button type="button" className="btn-quiet" onClick={() => setEditing(null)}>취소</button></span>
              </form>
            ) : t.role === "user" ? <p className="rooms-q">{t.content}</p>
              : t.content ? <div className="rooms-a prose-body"><Markdown>{t.content}</Markdown></div> : null}
            {t.role === "user" && <TurnFiles assets={t.assets} />}
            {statusLine(t) && <p className="rooms-status" role={t.status === "error" ? "alert" : undefined}>{statusLine(t)}</p>}
            {t.role === "assistant" && t.status === "error" && <RecoveryButtons actions={t.recovery_actions} busy={!!pending} onAction={(a) => void recover(t, a)} />}
            {t.role === "assistant" && t.status !== "pending" && (
              <TurnRefs refs={t.refs} route={t.route_used} busy={!!pending} onExclude={(ids) => void run(rooms.regenerate(room.room_id, t.turn_id, [], ids))} />
            )}
            {t.memory_created && (
              <p className="rooms-memo">기억에 넣었습니다 ({t.memory_created.scope_label}): {t.memory_created.text}{t.memory_created.replaced && ` · 앞의 「${t.memory_created.replaced}」 대신 둡니다.`}
                <button type="button" className="btn-quiet" onClick={() => void run(rooms.undoMemory(t.memory_created!.memory_id), "기억을 되돌렸습니다.")}>되돌리기</button></p>
            )}
            {t.memory_notice && <p className="rooms-status">{t.memory_notice}</p>}
            {sent.filter((h) => h.turn_id === t.turn_id).map((h) => (
              <p key={h.handoff_id} className="rooms-sent">
                <Word tone={h.status === "withdrawn" ? "muted" : "accent"}>{h.snapshot_label}</Word>
                <span>{h.visible ? `${h.project_name} 아이디어방 · ${h.status_label}` : h.status_label}</span>
                {h.visible && h.status === "submitted" && h.project_id && (
                  <button type="button" className="btn-quiet" onClick={() => setMailInit({ context_type: "share_snapshot",
                    context_id: `${h.project_id}:${h.snapshot_label.replace(/^S-/, "")}` })}>메일 초안</button>
                )}
                {h.visible && h.status === "submitted" && (
                  <button type="button" className="btn-quiet" onClick={async () => {
                    if (!(await ask({ title: `${h.snapshot_label} 사본을 철회할까요?`, body: "아이디어방에는 철회한 사본으로 표시되고 기록은 남습니다.", ok: "철회" }))) return;
                    try { await meShare.withdraw(h.handoff_id); toast("사본을 철회했습니다.", "ok"); loadSent(); } catch (e: any) { toast(e.message, "err"); }
                  }}>철회</button>
                )}
              </p>
            ))}
            <TurnActions t={t} room={room} busy={!!pending} memById={memById} run={run} edit={() => setEditing({ id: t.turn_id, text: t.content })}
              openRoom={openRoom} toast={toast} onShare={() => setSharing(t)} />
          </li>
        ))}
      </ol>
      <div ref={endRef} />
      {conflict && (
        <div className="rooms-conflict" role="alert">
          <p>{conflict.message}</p>
          {conflict.kind === "busy" && (
            <span className="flex flex-wrap gap-2">
              <button type="button" className="btn-ghost" onClick={() => { setQueued(text); setConflict(null); }}>응답 뒤에 보내기</button>
              <button type="button" className="btn-ghost" onClick={() => void newRoom(text, room.kind === "temp" ? "temp" : "general").then(() => setText(""))}>여기서 새 대화</button>
            </span>
          )}
        </div>
      )}
      {queued && <p className="rooms-note">답이 끝나면 쓰던 글을 보냅니다.</p>}
      {pending && (
        <div className="rooms-stop"><button type="button" className="btn-quiet" onClick={() => void run(rooms.stop(room.room_id, pending.turn_id), "답을 멈췄습니다.")}>답 멈추기</button></div>
      )}
      {issue && <IssueBox issue={issue} onChoose={(id) => void choose(id)} onClose={() => setIssue(null)} />}
      {sharing && <ShareSheet room={room} turn={sharing} toast={toast} onClose={() => setSharing(null)} onDone={() => loadSent()} />}
      <MailDraftModal open={mailInit !== null} init={mailInit} onClose={() => setMailInit(null)} toast={toast} />
      {whenReady && <p className="rooms-note">자료를 다 읽으면 보냅니다.</p>}
      <DropZone att={att}>
        <AttachBar att={att} pickRef={pick} />
        <Composer value={text} onChange={setText} onSend={() => pending ? setConflict(conflictAction({ code: "busy" })) : void send()} busy={false}
          label="이어서 질문" hint={room.kind === "temp" ? " · 임시 대화: 기억 · 검색에서 빠지고 하루 뒤 지워집니다" : undefined}
          onPaste={pasteHandler(att, looksLikeTable)} onAttach={() => pick.current?.click()}
          footer={<SendTarget routes={routes} mode={room.model_route} files={att.items.length} />} />
      </DropZone>
    </div>
  );
}

function TurnActions({ t, room, busy, memById, run, edit, openRoom, toast, onShare }: {
  t: Turn; room: Room; busy: boolean; memById: Map<string, Memory>; run: (p: Promise<unknown>, ok?: string) => Promise<boolean>;
  edit: () => void; openRoom: (id: string) => void; toast: Toast; onShare: () => void;
}) {
  const [open, setOpen] = useState(false);
  if (t.status === "pending") return null;
  const used = usedMemories(t, [...memById.values()]);
  const addMemory = async () => {
    const text = await askValue({ title: "이 방의 기억에 넣을까요?", body: "AX가 이 방에서 따를 표현 선호를 한 줄로 적어 주세요. 수치는 기억으로 저장하지 않습니다.", ok: "기억에 넣기",
      field: { label: "기억할 선호", value: t.role === "user" ? t.content.slice(0, 200) : "", placeholder: "예: 비교표에는 단위 열을 넣어" } });
    if (text?.trim()) await run(rooms.addMemory(text.trim(), "room", room.room_id, t.turn_id), "이 방의 기억에 넣었습니다.");
  };
  return (
    <div className="rooms-acts">
      {t.content && <button type="button" className="btn-quiet" onClick={() => copyText(t.content).then((ok) => toast(ok ? "복사했습니다." : "복사하지 못했습니다.", ok ? "ok" : "err"))}>복사</button>}
      {t.role === "user" && <button type="button" className="btn-quiet" disabled={busy} onClick={edit}>고치기</button>}
      {t.role === "assistant" && <button type="button" className="btn-quiet" disabled={busy} onClick={() => void run(rooms.regenerate(room.room_id, t.turn_id))}>다시 답하기</button>}
      {t.status === "done" && <button type="button" className="btn-quiet" onClick={async () => {
        try { openRoom((await rooms.fork(room.room_id, t.turn_id)).room.room_id); toast("여기까지를 새 대화로 나눴습니다.", "ok"); } catch (e: any) { toast(e.message, "err"); }
      }}>여기서 대화 나누기</button>}
      {room.kind !== "temp" && <button type="button" className="btn-quiet" onClick={() => void addMemory()}>기억에 추가</button>}
      {room.kind !== "temp" && t.role === "assistant" && t.status === "done" && t.content && (
        <button type="button" className="btn-quiet" onClick={onShare} title="고른 문장과 표시한 그림 영역만 아이디어방에 보냅니다">팀에 제안</button>)}
      {t.role === "assistant" && t.memory_ids.length > 0 && (
        <button type="button" className="btn-quiet" aria-expanded={open} onClick={() => setOpen((v) => !v)}>참고한 기억 {t.memory_ids.length}</button>
      )}
      {open && (
        <div className="rooms-used">
          <ul>
            {used.kept.map((m) => (
              <li key={m.memory_id}><span>{m.text}</span> <Word tone="muted">{m.scope_label}</Word>
                <button type="button" className="btn-quiet" disabled={busy} onClick={() => void run(rooms.regenerate(room.room_id, t.turn_id, [m.memory_id]))}>이번만 제외하고 다시</button>
                <button type="button" className="btn-quiet" onClick={() => void run(rooms.forgetMemory(m.memory_id), "기억을 잊게 했습니다.")}>잊기</button></li>
            ))}
            {used.gone > 0 && <li className="rooms-note">지운 기억 {used.gone}개는 보이지 않습니다.</li>}
          </ul>
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => void run(rooms.regenerate(room.room_id, t.turn_id, t.memory_ids))}>이 기억 없이 다시 보기</button>
        </div>
      )}
    </div>
  );
}

function MemoryPanel({ room, mems, reload, toast }: { room: Room; mems: Memory[]; reload: () => Promise<void>; toast: Toast }) {
  const [text, setText] = useState("");
  const [scope, setScope] = useState<"room" | "all">("room");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const act = async (p: Promise<unknown>, ok: string) => { try { await p; toast(ok, "ok"); await reload(); } catch (e: any) { toast(e.message, "err"); } };
  return (
    <div className="rooms-mem">
      <p className="rooms-note">AX가 이 방에서 쓰는 기억입니다. 내가 직접 정한 표현 선호만 남고, 다른 사람의 기록 · 과제 자료 · 수치는 넣지 않습니다.
        「모든 곳」은 코파일럿에게 가르친 기억과 같고 내 설정의 「내 기억」에서도 보입니다.
        지금 범위: {MEMORY_MODE_LABEL[room.memory_mode]}.</p>
      {mems.length === 0 ? <p className="rooms-note">아직 기억이 없습니다. 대화에서 「기억해: …」라고 쓰거나 아래에서 넣을 수 있습니다.</p> : (
        <ul>
          {mems.map((m) => (
            <li key={m.memory_id} className="rooms-mem-row" data-off={!m.active || undefined}>
              {editing?.id === m.memory_id ? (
                <form className="flex min-w-0 flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); void act(rooms.patchMemory(m.memory_id, { text: editing.text }), "기억을 고쳤습니다.").then(() => setEditing(null)); }}>
                  <input className="input min-w-0 flex-1" value={editing.text} maxLength={200} aria-label="기억 고치기" onChange={(e) => setEditing({ id: m.memory_id, text: e.target.value })} />
                  <button type="submit" className="btn-ghost">저장</button>
                </form>
              ) : <span className="min-w-0 flex-1">{m.text}</span>}
              <Word tone="muted">{m.scope_label}</Word>
              {!m.active && <Word tone="warn">꺼짐</Word>}
              <span className="flex flex-wrap gap-1">
                <button type="button" className="btn-quiet" onClick={() => setEditing({ id: m.memory_id, text: m.text })}>고치기</button>
                <button type="button" className="btn-quiet" onClick={() => void act(rooms.patchMemory(m.memory_id, m.scope === "room" ? { scope: "all" } : { scope: "room", room_id: room.room_id }), "범위를 바꿨습니다.")}>
                  {m.scope === "room" ? "모든 곳에서" : "이 방에만"}</button>
                <button type="button" className="btn-quiet" onClick={() => void act(rooms.patchMemory(m.memory_id, { active: !m.active }), m.active ? "기억을 껐습니다." : "기억을 켰습니다.")}>{m.active ? "끄기" : "켜기"}</button>
                <button type="button" className="btn-quiet" onClick={() => void act(rooms.forgetMemory(m.memory_id), "기억을 잊게 했습니다.")}>잊기</button>
              </span>
            </li>
          ))}
        </ul>
      )}
      <form className="rooms-mem-add" onSubmit={(e) => { e.preventDefault(); if (text.trim()) void act(rooms.addMemory(text.trim(), scope, room.room_id), "기억에 넣었습니다.").then(() => setText("")); }}>
        <input className="input min-w-0 flex-1" value={text} maxLength={200} placeholder="예: 비교표에는 단위 열을 넣어" aria-label="새 기억" onChange={(e) => setText(e.target.value)} />
        <SegChoice label="기억 범위" value={scope} onChange={setScope} items={[{ id: "room", label: "이 방에만" }, { id: "all", label: "모든 곳" }]} />
        <button type="submit" className="btn-ghost" disabled={!text.trim()}>넣기</button>
      </form>
    </div>
  );
}
