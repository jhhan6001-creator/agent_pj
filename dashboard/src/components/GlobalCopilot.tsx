// Platform 3.0.0 / Engine 3.0.0 · 전역 AI 코파일럿 (Global Copilot)
//  · 어느 화면에서든 오브 또는 Ctrl/Cmd+K 로 부른다. PC 는 작은 카드 ↔ 오른쪽 도킹 패널, 모바일은 하단 시트(가상 키보드 추적)
//  · 지금 보는 화면 맥락(메뉴 · 과제 · 하위 탭)을 함께 보내고, 답은 SSE 로 한 글자씩 흘려 보여 준다
//  · 코파일럿은 화면 이동(2초 강조) · 메일 초안 모달 · 확인 버튼 · 백그라운드 작업만 돌려준다.
//    메일은 초안 모달에서 사용자가 직접 확인 후 발송하고, 기록 변경은 확인 버튼을 눌러야 기존 API 로 실행된다
//  · 서버가 코파일럿을 모르면(구버전) 종전 즉답 → 과제 지시 경로로 넘긴다
// (Platform 1.20~1.25 플로팅 비서를 대체한다. 모바일 AI 진입점은 여전히 이 하나)
import { SpeechCtor } from "./FieldCapture";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Bot, Check, ExternalLink, Mail, PanelRightClose, PanelRightOpen, Send, Sparkles, Square, X } from "lucide-react";
import {
  api, ApiError, copilotConfirmAllowed,
  type CopilotAction, type CopilotClarify, type CopilotConfirm, type CopilotEvent, type CopilotFollowup, type CopilotJob, type CopilotSource,
  type NextActionItem,
} from "../api/client";
import type { Route } from "../layouts/AppShell";
import MailDraftModal, { type MailDraftInit } from "./MailDraftModal";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useIsMobile } from "../hooks/useIsMobile";
import { useVisualViewport } from "../hooks/useVisualViewport";
import { useAuth } from "../context/AuthContext";
import { openMobileAiComposer } from "./MobileAiCommandSheet";
import { markAccepted } from "../lib/aiActivity";
import { currentProjectView, flashHighlight, onCopilotAsk, requestProjectTab } from "../lib/copilotBus";

type Tone = "info" | "ok" | "err";
interface Msg {
  id: number;
  role: "user" | "assistant";
  text: string;
  status?: string;
  streaming?: boolean;
  sources?: CopilotSource[];
  followups?: CopilotFollowup[];
  confirms?: (CopilotConfirm & { state?: "busy" | "done" | "err" })[];
  jobs?: CopilotJob[];
  clarify?: CopilotClarify; // 3.3.0 역질문 선택지
  tier?: string; // 3.3.0 응답 모델 등급 (balanced = 심층 분석)
  quick?: boolean; // 구버전 서버 즉답
  ms?: number;
}

const DOCK_KEY = "rdax.copilotDock";
const PAGES = new Set(["home", "urgent", "calendar", "research", "improve", "models", "projects", "more", "office", "settings"]);
let seq = 0;

export default function GlobalCopilot({
  route,
  tick,
  onOpenProject,
  onGo,
  onRefresh,
  toast,
}: {
  route: Route;
  tick: number;
  onOpenProject: (projectId: string) => void;
  onGo: (r: Route) => void;
  onRefresh: () => void;
  toast: (t: string, tone?: Tone) => void;
}) {
  const projectId = route.page === "project" ? route.id : "";
  const routeName = route.page;
  const mobile = useIsMobile();
  const { can } = useAuth();
  const canRun = can("run_commands");

  const [open, setOpen] = useState(false);
  const [docked, setDocked] = useState(() => { try { return localStorage.getItem(DOCK_KEY) === "1"; } catch { return false; } });
  const [teaser, setTeaser] = useState(false);
  const [greeting, setGreeting] = useState("");
  const [items, setItems] = useState<NextActionItem[]>([]);
  const [busyKey, setBusyKey] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [sending, setSending] = useState(false);
  const [mailInit, setMailInit] = useState<MailDraftInit | null>(null);
  const [askText, setAskText] = useState("");
  const [uploading, setUploading] = useState(false);
  const speech = useRef<{abort: () => void} | null>(null);
  const [listening, setListening] = useState(false);
  useEffect(() => () => { speech.current?.abort(); }, [open, projectId]);
  const dictate = () => {
    const Rec = SpeechCtor();
    if (!Rec) return;
    if (listening) { speech.current?.abort(); return; }
    const rec = new Rec();
    speech.current = rec;
    rec.lang = "ko-KR";
    rec.onresult = e => setAskText(v => (v + " " + e.results[0][0].transcript).trim());
    rec.onerror = (e: any) => { if (e.error !== "aborted") toast("브라우저 받아쓰기와 마이크 권한을 확인해 주세요.", "err"); };
    rec.onend = () => setListening(false);
    try { rec.start(); setListening(true); } catch { setListening(false); }
  };
  const attach = async (files: File[]) => {
    if (!files.length || uploading || !projectId) return;
    const vision = canRun && files.some(f => /[.](png|jpe?g)$/i.test(f.name))
      && window.confirm("이미지를 설정된 Vision 모델에 보내 분석할까요? API 비용이 발생할 수 있습니다. 취소하면 원본만 과제에 공유합니다.");
    setUploading(true);
    try {
      for (const file of files) {
        try {
          const result = await api.uploadProjectInput(projectId, file, "other", "", vision);
          toast(result.material?.status === "unconfirmed" ? file.name + " · 과제 저장 및 자동 추출" : file.name + " · 원본 보관, 판독 필요", "info");
          onRefresh();
        } catch (err: any) { toast(file.name + " · " + err.message, "err"); }
      }
    } finally { setUploading(false); }
  };
  const sessionId = useRef("");
  const abortRef = useRef<AbortController | null>(null);
  const lastTeasedKey = useRef("");
  const teaserTimer = useRef<number | undefined>(undefined);
  const dialogRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const { height: vvh, keyboardHeight } = useVisualViewport(mobile && open);
  const isDocked = docked && !mobile;

  // 카드 · 도킹 패널은 비모달(포커스 가두기 없음), 모바일 시트는 모달
  useDialogFocus(dialogRef, { enabled: open && !mailInit, trap: mobile, onEscape: () => setOpen(false) });

  useEffect(() => {
    try { localStorage.setItem(DOCK_KEY, docked ? "1" : "0"); } catch { /* ignore */ }
    if (isDocked && open) document.documentElement.dataset.copilotDock = "1";
    else delete document.documentElement.dataset.copilotDock;
    return () => { delete document.documentElement.dataset.copilotDock; };
  }, [docked, isDocked, open]);

  // Ctrl/Cmd + K: 어디서든 열고 입력창으로
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setTeaser(false);
        setOpen(true);
        window.setTimeout(() => inputRef.current?.focus(), 30);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // 선제 제안 (다음 작업 제안 엔진 · 180초 캐시). 구버전 서버면 종전 next-actions
  const load = useCallback(() => {
    api.copilotProactive(routeName, projectId)
      .catch(() => api.nextActions(projectId, 3, routeName))
      .then((r) => {
        const list = r.items || [];
        setItems(list);
        setGreeting(r.greeting || "");
        const topKey = `${routeName}:${projectId}:${list[0]?.key || ""}`;
        if (list.length > 0 && topKey !== lastTeasedKey.current) {
          lastTeasedKey.current = topKey;
          setTeaser(true);
          window.clearTimeout(teaserTimer.current);
          teaserTimer.current = window.setTimeout(() => setTeaser(false), 6500);
        }
      })
      .catch(() => undefined);
  }, [projectId, routeName]);

  useEffect(() => {
    load();
    return () => window.clearTimeout(teaserTimer.current);
  }, [load, tick]);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [msgs]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const patch = (id: number, f: (m: Msg) => Msg) => setMsgs((list) => list.map((m) => (m.id === id ? f(m) : m)));

  // ------------------------------------------------------------ 화면 동작
  const navigate = (a: { route?: string; project_id?: string; tab?: string; highlight_id?: string }) => {
    const r = a.route || "home";
    if (r === "project" && a.project_id) {
      if (a.tab) requestProjectTab(a.project_id, a.tab);
      onOpenProject(a.project_id);
    } else if (PAGES.has(r)) {
      onGo({ page: r } as Route);
    }
    if (a.highlight_id) flashHighlight(a.highlight_id);
    if (mobile) setOpen(false); // 모바일: 시트를 닫아 이동한 화면을 보여 준다
  };

  const runAction = (a: CopilotAction) => {
    if (a.type === "navigate") navigate(a);
    else if (a.type === "open_mail_draft") setMailInit({ ...a.init });
    else if (a.type === "offer_command") void sendAsCommand(a.message, a.project_id);
  };

  // 과제 맥락에서 일해야 하는 요청: 기존 개인 구독 경로 (과제 지시 · 모바일 지시 시트)
  const sendAsCommand = async (q: string, pid = projectId) => {
    if (pid && canRun) {
      try {
        await api.command(pid, q);
        if (mobile) markAccepted(pid);
        toast(mobile ? "현재 과제에 AI 지시를 접수했습니다." : "현재 과제에 AI 지시를 보냈습니다.", "ok");
        onRefresh();
      } catch (e: any) {
        toast(e.message, "err");
      }
      return;
    }
    if (mobile && canRun) {
      // 모바일 과제 밖: 지시 시트를 이 문장으로 열어 대상 과제만 고르게 한다
      setOpen(false);
      openMobileAiComposer(undefined, q);
      return;
    }
    toast("과제 안에서 지시하거나 '메일 초안 써줘'처럼 말씀해 주세요.", "info");
  };

  const confirm = async (msgId: number, idx: number, a: CopilotConfirm) => {
    if (!copilotConfirmAllowed(a)) { toast("허용되지 않은 동작입니다.", "err"); return; }
    const set = (state: "busy" | "done" | "err") =>
      patch(msgId, (m) => ({ ...m, confirms: (m.confirms || []).map((c, i) => (i === idx ? { ...c, state } : c)) }));
    set("busy");
    try {
      await api.copilotConfirm(a);
      set("done");
      toast(`${a.label} 완료했습니다.`, "ok");
      onRefresh();
      load();
    } catch (e: any) {
      set("err");
      toast(e.message || "처리하지 못했습니다.", "err");
    }
  };

  // ------------------------------------------------------------ 선제 제안 실행 (종전 비서 동작 유지)
  const sendFeedback = (item: NextActionItem, outcome: "executed" | "dismissed") => {
    api.nextActionFeedback({ suggestion_key: item.key, suggestion_type: item.type, outcome, project_id: item.project_id }).catch(() => undefined);
  };
  const dismiss = (item: NextActionItem) => {
    setItems((prev) => prev.filter((x) => x.key !== item.key));
    sendFeedback(item, "dismissed");
  };
  const execute = async (item: NextActionItem) => {
    setBusyKey(item.key);
    sendFeedback(item, "executed");
    try {
      if (item.action_kind === "open_mail_draft") {
        setMailInit({
          context_type: item.payload?.context_type || "general",
          context_id: String(item.payload?.context_id || ""),
          instruction: String(item.payload?.instruction || item.title),
        });
      } else if (item.action_kind === "synthesize_urgent") {
        const tid = String(item.payload?.task_id || "");
        if (tid) {
          await api.synthesizeUrgentTask(tid);
          toast("#긴급업무 1페이지 취합 요약을 생성했습니다.", "ok");
          onRefresh();
          load();
        }
      } else if (item.action_kind === "run_command") {
        const pid = String(item.payload?.project_id || item.project_id || "");
        const prompt = String(item.payload?.prompt || "");
        if (pid && prompt) {
          await api.command(pid, prompt);
          onRefresh();
          setOpen(false);
          if (mobile) {
            markAccepted(pid);
            toast("AI 작업을 접수했습니다. 진행 단계는 「오늘」에서 확인할 수 있습니다.", "ok");
          } else {
            toast("코파일럿이 AI 작업을 시작했습니다.", "ok");
            onOpenProject(pid);
          }
        }
      } else if (item.action_kind === "open_project") {
        const pid = String(item.payload?.project_id || item.project_id || "");
        if (pid) navigate({ route: "project", project_id: pid });
      } else if (item.action_kind === "open_route" && item.payload?.route) {
        navigate({ route: String(item.payload.route) });
      } else if (item.action_kind === "open_bottlenecks") {
        navigate({ route: "calendar" });
      }
    } catch (e: any) {
      toast(e.message || "실행 중 오류가 발생했습니다.", "err");
    } finally {
      setBusyKey("");
    }
  };

  // 3.2.0: 내 업무 데스크의 명령 칩 · 카드 AI 버튼 → 코파일럿을 열고 바로 보낸다 (콜론으로 끝나면 입력창에 채운다)
  const sendRef = useRef<(raw?: string) => Promise<void>>(async () => undefined);
  const sendingRef = useRef(false);
  sendingRef.current = sending;
  useEffect(() => onCopilotAsk((d) => {
    setTeaser(false);
    setOpen(true);
    if (d.send && !sendingRef.current) { void sendRef.current(d.prompt); return; }
    setAskText(d.prompt);
    window.setTimeout(() => inputRef.current?.focus(), 30);
  }), []);

  // ------------------------------------------------------------ 대화 (SSE)
  const send = async (raw?: string) => {
    const q = (raw ?? askText).trim();
    if (!q || sending || uploading) return;
    setAskText("");
    const history = msgs.filter((m) => m.text && !m.streaming).slice(-8).map((m) => ({ role: m.role, content: m.text }));
    const uid = ++seq;
    const aid = ++seq;
    setMsgs((list) => [...list.slice(-30), { id: uid, role: "user", text: q }, { id: aid, role: "assistant", text: "", streaming: true, status: "요청을 이해하는 중…" }]);
    setSending(true);
    const pv = projectId ? currentProjectView(projectId) : { tab: "", stageId: "", selectedId: "" };
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    let gotAny = false;
    const onEvent = (e: CopilotEvent) => {
      gotAny = true;
      switch (e.event) {
        case "status":
          if (e.data.session_id) sessionId.current = e.data.session_id;
          patch(aid, (m) => ({ ...m, status: e.data.text }));
          break;
        case "delta":
          patch(aid, (m) => ({ ...m, text: m.text + e.data.text, status: "" }));
          break;
        case "client_action":
          if (e.data.type === "confirm_action") {
            const c = e.data;
            patch(aid, (m) => ({ ...m, confirms: [...(m.confirms || []), c] }));
          } else if (e.data.type === "clarify") {
            const c = e.data;
            patch(aid, (m) => ({ ...m, clarify: c }));
          } else {
            runAction(e.data);
          }
          break;
        case "background_job": {
          const job = e.data;
          patch(aid, (m) => ({ ...m, jobs: [...(m.jobs || []), job] }));
          if (job.project_id && mobile) markAccepted(job.project_id);
          toast(`백그라운드 작업 시작: ${job.title}`, "ok");
          onRefresh();
          break;
        }
        case "error":
          patch(aid, (m) => ({ ...m, text: m.text || e.data.message }));
          break;
        case "done":
          if (e.data.session_id) sessionId.current = e.data.session_id;
          patch(aid, (m) => ({ ...m, streaming: false, status: "", sources: e.data.sources, followups: e.data.followups, ms: e.data.elapsed_ms, tier: e.data.tier }));
          break;
      }
    };
    try {
      await api.copilotChat({
        message: q,
        session_id: sessionId.current || undefined,
        view_context: { route: routeName, project_id: projectId || undefined, project_tab: pv.tab || undefined,
          active_stage_id: pv.stageId || undefined, selected_item_id: pv.selectedId || undefined },
        history,
      }, onEvent, ctrl.signal);
      patch(aid, (m) => ({ ...m, streaming: false, status: "" }));
    } catch (err: any) {
      if (err?.name === "AbortError") {
        patch(aid, (m) => ({ ...m, streaming: false, status: "", text: m.text || "중지했습니다." }));
      } else if (!gotAny && (!(err instanceof ApiError) || err.status === 404 || err.status === 405)) {
        // 구버전 서버 · 연결 실패: 종전 즉답 → 과제 지시 경로
        await legacyAsk(q, aid);
      } else {
        patch(aid, (m) => ({ ...m, streaming: false, status: "", text: m.text || err?.message || "응답을 받지 못했습니다." }));
      }
    } finally {
      abortRef.current = null;
      setSending(false);
    }
  };

  const legacyAsk = async (q: string, aid: number) => {
    try {
      const r = await api.quickAsk(q, projectId);
      if (r.route === "answer" && r.answer) {
        patch(aid, (m) => ({ ...m, text: r.answer || "", streaming: false, status: "", quick: true, ms: r.elapsed_ms }));
        return;
      }
    } catch {
      // 즉답 실패는 조용히 기존 지시 경로로 넘긴다
    }
    patch(aid, (m) => ({ ...m, streaming: false, status: "", text: "과제 AI 지시로 넘깁니다." }));
    await sendAsCommand(q);
  };

  sendRef.current = send;
  const stop = () => abortRef.current?.abort();
  const followup = (f: CopilotFollowup) => {
    if (f.action) { runAction(f.action); return; }
    const p = f.prompt || "";
    if (p.endsWith(": ") || p.endsWith(":")) { setAskText(p); inputRef.current?.focus(); return; }
    void send(p);
  };

  const topItem = items[0];
  const lastUser = [...msgs].reverse().find((m) => m.role === "user");

  // ------------------------------------------------------------ 화면
  const panelPos = mobile
    ? "fixed inset-x-0 bottom-0 z-[80] rounded-t-2xl"
    : isDocked
      ? "fixed right-0 top-0 z-[70] h-dvh w-[420px] rounded-none border-l"
      : "w-[min(92vw,400px)] rounded-2xl";
  const panelStyle = mobile ? { maxHeight: `${Math.max(320, Math.round((vvh || 700) * 0.86))}px`, bottom: keyboardHeight } : undefined;

  const panel = open && (
    <div
      ref={dialogRef}
      role="dialog"
      aria-modal={mobile ? true : undefined}
      aria-label="AX AI 코파일럿"
      style={panelStyle}
      className={`pointer-events-auto flex flex-col overflow-hidden border border-brand/40 bg-ink-900/95 shadow-[0_18px_50px_rgba(0,0,0,0.65)] backdrop-blur-xl ${panelPos}`}
    >
      <div className="flex items-center gap-2 border-b border-white/[0.08] bg-gradient-to-r from-brand/15 to-transparent px-4 py-3">
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-brand/25 text-brand-ink">
          <Sparkles className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-xs font-bold text-zinc-100">AX 코파일럿</div>
          <div className="truncate text-meta text-zinc-400">
            {mobile ? "현재 화면을 보고 답합니다" : "현재 화면을 보고 답합니다 · Ctrl/⌘+K"}
          </div>
        </div>
        {!mobile && (
          <button type="button" onClick={() => setDocked((v) => !v)} title={isDocked ? "작은 카드로" : "오른쪽에 고정"}
            className="rounded-full p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100" aria-label={isDocked ? "작은 카드로 보기" : "오른쪽 패널로 고정"}>
            {isDocked ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
          </button>
        )}
        <button type="button" onClick={() => setOpen(false)} className="rounded-full p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100" aria-label="코파일럿 닫기">
          <X className="h-4 w-4" />
        </button>
      </div>

      <div ref={logRef} className={`min-h-0 flex-1 space-y-2.5 overflow-y-auto px-4 py-3.5 ${
        mobile || isDocked ? "" : "max-h-[54dvh]"}`} aria-live="polite">
        {mobile && canRun && (
          <button type="button" onClick={() => { setOpen(false); openMobileAiComposer(projectId || undefined); }}
            className="flex min-h-[44px] w-full items-center justify-center gap-1.5 rounded-xl bg-gradient-to-tr from-brand to-teal-400 px-3 text-sm font-bold text-ink-950 active:scale-[0.98]">
            <Sparkles className="h-4 w-4" />
            <span>{projectId ? "이 과제에 AI 지시 (음성 가능)" : "AI에게 지시 (과제 선택 · 음성 가능)"}</span>
          </button>
        )}

        {msgs.length === 0 && (
          <>
            {greeting && (
              <p className="rounded-xl rounded-tl-sm border border-white/[0.07] bg-white/[0.03] px-3 py-2 text-xs leading-relaxed text-zinc-200">{greeting}</p>
            )}
            {items.length === 0 ? (
              <p className="py-3 text-center text-xs text-zinc-400">지금 화면에서 급하게 처리할 제안은 없습니다.</p>
            ) : items.map((item) => (
              <div key={item.key} className="rounded-xl border border-white/[0.08] bg-ink-850/90 p-3 transition-colors hover:border-brand/45">
                <div className="flex items-start justify-between gap-2">
                  <span className="rounded-md bg-brand/15 px-1.5 py-0.5 text-meta font-semibold text-brand-ink">{item.badge || "제안"}</span>
                  <button type="button" onClick={() => dismiss(item)} className="rounded p-0.5 text-zinc-500 hover:text-zinc-200" title="이 제안 잠시 숨기기" aria-label="제안 숨기기">
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-zinc-100">{item.speech || item.title}</p>
                <div className="mt-2.5 flex items-center justify-end gap-2">
                  <button type="button" disabled={busyKey === item.key} onClick={() => execute(item)}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors ${
                      item.needs_mail ? "bg-amber-400/20 text-amber-200 hover:bg-amber-400/30" : "bg-brand/25 text-brand-ink hover:bg-brand/40"}`}>
                    {item.needs_mail ? <Mail className="h-3.5 w-3.5" /> : <ArrowRight className="h-3.5 w-3.5" />}
                    <span>{busyKey === item.key ? "처리 중…" : item.cta_label}</span>
                  </button>
                </div>
              </div>
            ))}
          </>
        )}

        {msgs.map((m) => m.role === "user" ? (
          <p key={m.id} className="ml-8 rounded-xl rounded-tr-sm bg-brand/20 px-3 py-2 text-xs leading-relaxed text-zinc-100">{m.text}</p>
        ) : (
          <div key={m.id} className="mr-4 space-y-2 rounded-xl rounded-tl-sm border border-white/[0.07] bg-white/[0.03] px-3 py-2.5">
            {m.status && <p className="text-meta text-zinc-400" role="status">{m.status}</p>}
            {(m.text || m.streaming) && (
              <p className={`whitespace-pre-wrap text-xs leading-relaxed text-zinc-100 ${m.streaming ? "copilot-caret" : ""}`}>{m.text}</p>
            )}
            {m.confirms?.map((c, i) => (
              <div key={i} className="rounded-lg border border-amber-400/40 bg-amber-400/[0.06] px-2.5 py-2">
                <p className="text-meta text-amber-200">{c.label}{c.description ? ` · ${c.description}` : ""}</p>
                <div className="mt-1.5 flex justify-end">
                  <button type="button" disabled={c.state === "busy" || c.state === "done"} onClick={() => confirm(m.id, i, c)}
                    className="inline-flex min-h-[32px] items-center gap-1 rounded-lg bg-amber-400/25 px-2.5 text-xs font-semibold text-amber-100 hover:bg-amber-400/35 disabled:opacity-60">
                    <Check className="h-3.5 w-3.5" />
                    {c.state === "done" ? "완료됨" : c.state === "busy" ? "처리 중…" : `확인 후 ${c.label}`}
                  </button>
                </div>
              </div>
            ))}
            {m.jobs?.map((j) => (
              <button key={j.job_id} type="button" onClick={() => j.project_id && navigate({ route: "project", project_id: j.project_id, tab: "flow" })}
                className="flex w-full items-center gap-2 rounded-lg border border-brand/30 bg-brand/[0.06] px-2.5 py-1.5 text-left text-meta text-zinc-200 hover:border-brand">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-brand motion-reduce:animate-none" />
                <span className="min-w-0 flex-1 truncate">백그라운드 작업 · {j.title}</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            ))}
            {!!m.sources?.length && (
              <div className="space-y-1 pt-0.5">
                {m.sources.map((s, i) => (
                  <div key={i}>
                    {s.url ? (
                      <a href={s.url} target="_blank" rel="noreferrer noopener"
                        className="inline-flex max-w-full items-center gap-1.5 rounded-lg border border-brand/30 bg-brand/[0.08] px-2.5 py-1 text-xs font-medium text-brand-ink hover:border-brand hover:bg-brand/15">
                        <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                        <span className="truncate">{s.title || s.url}</span>
                      </a>
                    ) : (
                      <button type="button" onClick={() => s.link && navigate(s.link)}
                        className="flex w-full items-center gap-1.5 rounded-lg border border-brand/35 bg-brand/[0.08] px-2.5 py-1.5 text-left text-xs font-semibold text-brand-ink transition-colors hover:border-brand hover:bg-brand/15">
                        <ArrowRight className="h-3.5 w-3.5 shrink-0" />
                        <span className="min-w-0 flex-1 truncate">{s.title}</span>
                        <span className="shrink-0 text-meta opacity-80">이동</span>
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
            {!m.streaming && !!m.clarify?.options.length && (
              <div className="flex flex-wrap gap-1.5" role="group" aria-label={m.clarify.question || "선택지"} data-clarify>
                {m.clarify.options.map((o, i) => (
                  <button key={i} type="button" disabled={sending} onClick={() => { void sendRef.current(o.prompt); }}
                    className={`rounded-full border border-brand/60 bg-brand/[0.06] px-3 text-meta font-semibold text-brand-ink transition-colors hover:bg-brand/15 disabled:opacity-50 ${mobile ? "min-h-[40px]" : "py-1.5"}`}>
                    {o.label}
                  </button>
                ))}
              </div>
            )}
            {!m.streaming && (
              <div className="flex flex-wrap items-center gap-1.5">
                {m.followups?.map((f, i) => (
                  <button key={i} type="button" onClick={() => followup(f)}
                    className={`rounded-full border border-white/[0.1] px-2.5 text-meta text-zinc-200 hover:border-brand hover:text-brand-ink ${mobile ? "min-h-[36px]" : "py-1"}`}>
                    {f.label}
                  </button>
                ))}
                {m.tier === "balanced" && <span className="text-meta text-zinc-500">심층 분석 모델</span>}
                {m.quick && <span className="text-meta text-zinc-500">즉답 · 팀 공용 경량 모델{m.ms ? ` · ${(m.ms / 1000).toFixed(1)}초` : ""}</span>}
                {canRun && m.id === msgs[msgs.length - 1]?.id && lastUser && m.text && (
                  <button type="button" onClick={() => { const q = lastUser.text; void sendAsCommand(q); }}
                    className={`ml-auto rounded-lg px-2 text-meta font-semibold text-brand-ink hover:bg-brand/15 ${mobile ? "min-h-[36px]" : "py-1"}`}>
                    과제에 AI 지시로 넘기기
                  </button>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2 px-3 py-1 text-xs text-fg-muted">
        {projectId && can("view_artifacts") && <>
          <label className="btn-ghost relative cursor-pointer focus-within:ring-2">
            {uploading ? "자료 분석 중…" : "＋ 과제에 공유"}
            <input className="sr-only" disabled={uploading || sending} type="file" multiple
              accept=".png,.jpg,.jpeg,.pdf,.pptx,.csv,.xlsx,.txt,.md,.docx"
              onChange={e => { void attach(Array.from(e.target.files || [])); e.target.value = ""; }} />
          </label>
          <button className="btn-ghost" disabled={sending || uploading} onClick={() => void send("측정값 비교")}>측정값 비교</button>
        </>}
        {SpeechCtor() && <button className="btn-ghost" onClick={dictate}>{listening ? "듣는 중 · 취소" : "받아쓰기"}</button>}
      </div>
      <div className="flex items-end gap-1.5 border-t border-white/[0.08] bg-ink-950 px-3 py-2.5" style={mobile ? { paddingBottom: "max(0.625rem, env(safe-area-inset-bottom))" } : undefined}>
        <textarea
          ref={inputRef}
          rows={1}
          data-autofocus
          className={`input max-h-28 flex-1 resize-none rounded-lg bg-white/[0.04] px-2.5 py-2 ${mobile ? "min-h-[44px] text-base" : "min-h-[36px] text-xs"}`}
          value={askText}
          onChange={(e) => setAskText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }}
          placeholder={mobile ? "묻거나 시키기 (예: 지연된 병목 알려줘)" : "묻거나 시키기 (예: VCSEL 과제 일정 탭 열어줘 · 팀장님께 결과 메일 써줘)"}
          aria-label="코파일럿에게 보낼 말"
        />
        {sending ? (
          <button type="button" onClick={stop} className={`flex items-center justify-center rounded-lg border border-white/[0.15] text-zinc-200 ${mobile ? "h-11 w-11" : "h-9 w-9"}`} aria-label="응답 중지">
            <Square className="h-3.5 w-3.5" />
          </button>
        ) : (
          <button type="button" disabled={uploading || !askText.trim()} onClick={() => void send()}
            className={`flex items-center justify-center rounded-lg bg-brand text-ink-950 disabled:opacity-40 ${mobile ? "h-11 w-11" : "h-9 w-9"}`} aria-label="보내기">
            <Send className="h-3.5 w-3.5" />
          </button>
        )}
      </div>
    </div>
  );

  return (
    <>
      {mobile && open && <div className="fixed inset-0 z-[79] bg-black/50" onClick={() => setOpen(false)} aria-hidden="true" />}
      {(mobile || isDocked) && panel}
      <div className={`pointer-events-none fixed right-4 z-[65] flex flex-col items-end gap-2.5 ${
        mobile ? "mobile-ai-fab" : "bottom-5 right-5"}`}>
        {!mobile && !isDocked && panel}

        {/* 접힌 상태: 1줄 말풍선 티저 + 오브 */}
        {!(open && (mobile || isDocked)) && (
          <div className="pointer-events-auto flex items-center gap-2">
            {!open && teaser && topItem && (
              <div onClick={() => { setTeaser(false); setOpen(true); }}
                className="flex max-w-[260px] cursor-pointer items-center gap-2 rounded-2xl rounded-br-sm border border-brand/40 bg-ink-900/95 px-3 py-2 text-xs text-zinc-100 shadow-lg backdrop-blur-md hover:border-brand">
                <span className="line-clamp-2 leading-snug">{topItem.speech || topItem.title}</span>
                <button type="button" onClick={(e) => { e.stopPropagation(); setTeaser(false); }} className="shrink-0 text-zinc-500 hover:text-zinc-200" aria-label="말풍선 닫기">
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
            <button type="button" onClick={() => { setTeaser(false); setOpen((v) => !v); }}
              aria-label="AX 코파일럿 열기 (Ctrl/⌘+K)" aria-expanded={open}
              className={`group relative flex h-12 items-center justify-center rounded-full border border-brand-ink/50 bg-gradient-to-br from-brand to-brand-dark text-white shadow-[0_8px_28px_rgba(1,178,186,0.45)] transition-transform hover:scale-105 active:scale-95 ${
                mobile ? "gap-1.5 px-4 text-sm font-bold" : "w-12"}`}>
              <Bot className="h-5 w-5" />
              {mobile && <span>AI 비서</span>}
              {items.length > 0 && (
                <span className="absolute -right-0.5 -top-0.5 flex h-5 min-w-[20px] items-center justify-center rounded-full bg-amber-400 px-1 text-meta font-bold text-zinc-950 shadow">{items.length}</span>
              )}
            </button>
          </div>
        )}
      </div>

      <MailDraftModal open={mailInit !== null} init={mailInit} onClose={() => setMailInit(null)} toast={toast} />
    </>
  );
}
