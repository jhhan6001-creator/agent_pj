// Engine 2.9 / Platform 1.20 · 전역 플로팅 AI 비서 (어느 메뉴든 맥락 추측 · LLM 자연어 제안 · 조건부 메일 초안)
// Platform 1.24.0 · 모바일에서도 유지하며 모바일 AI 진입점을 이 비서 하나로 일원화한다
//   (별도 「AI 지시」 버튼 폐지 → 비서 카드 안 「AI에게 지시」가 음성·과제 선택 지시 시트를 연다)
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Bot, Mail, Send, Sparkles, X } from "lucide-react";
import { api, type NextActionItem } from "../api/client";
import type { Route } from "../layouts/AppShell";
import MailDraftModal, { type MailDraftInit } from "./MailDraftModal";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useIsMobile } from "../hooks/useIsMobile";
import { useAuth } from "../context/AuthContext";
import { openMobileAiComposer } from "./MobileAiCommandSheet";
import { markAccepted } from "../lib/aiActivity";

export default function FloatingAssistant({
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
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const projectId = route.page === "project" ? route.id : "";
  const routeName = route.page;
  const mobile = useIsMobile();
  const { can } = useAuth();
  const canRun = can("run_commands");

  const [open, setOpen] = useState(false);
  const [teaser, setTeaser] = useState(false);
  const [greeting, setGreeting] = useState("");
  const [items, setItems] = useState<NextActionItem[]>([]);
  const [busyKey, setBusyKey] = useState("");
  // Engine 2.12.0: 조회·요약 질문은 팀 공용 경량 모델이 카드 안에서 바로 답한다
  const [quick, setQuick] = useState<{ q: string; answer: string; ms: number } | null>(null);
  const [asking, setAsking] = useState(false);
  const [mailInit, setMailInit] = useState<MailDraftInit | null>(null);
  const [askText, setAskText] = useState("");
  const lastTeasedKey = useRef("");
  const teaserTimer = useRef<number | undefined>(undefined);
  const dialogRef = useRef<HTMLDivElement>(null);
  // 1.23.0: 비모달 카드 — 포커스 가두기 없이, 열 때 카드로 이동하고 닫으면 연 버튼으로 돌아간다
  useDialogFocus(dialogRef, { enabled: open && !mailInit, trap: false, onEscape: () => setOpen(false) });

  const load = useCallback(() => {
    api.nextActions(projectId, 3, routeName)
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

  const sendFeedback = (item: NextActionItem, outcome: "executed" | "dismissed") => {
    api.nextActionFeedback({
      suggestion_key: item.key,
      suggestion_type: item.type,
      outcome,
      project_id: item.project_id,
    }).catch(() => undefined);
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
        setOpen(false);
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
            // 모바일: 화면을 옮기지 않고 「오늘」의 진행 단계 · 최근 결과로 확인한다
            markAccepted(pid);
            toast("AI 작업을 접수했습니다. 진행 단계는 「오늘」에서 확인할 수 있습니다.", "ok");
          } else {
            toast("비서가 AI 작업을 시작했습니다.", "ok");
            onOpenProject(pid);
          }
        }
      } else if (item.action_kind === "open_project") {
        const pid = String(item.payload?.project_id || item.project_id || "");
        if (pid) {
          onOpenProject(pid);
          setOpen(false);
        }
      } else if (item.action_kind === "open_route" && item.payload?.route) {
        onGo({ page: item.payload.route } as Route);
        setOpen(false);
      }
    } catch (e: any) {
      toast(e.message || "실행 중 오류가 발생했습니다.", "err");
    } finally {
      setBusyKey("");
    }
  };

  // 과제 맥락에서 일해야 하는 요청: 기존 개인 구독 경로 (과제 지시 · 모바일 지시 시트)
  const sendAsCommand = async (q: string) => {
    if (projectId && canRun) {
      try {
        await api.command(projectId, q);
        if (mobile) markAccepted(projectId);
        toast(mobile ? "현재 과제에 AI 지시를 접수했습니다." : "현재 과제에 AI 지시를 보냈습니다.", "ok");
        onRefresh();
        setOpen(false);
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

  const handleQuickAsk = async () => {
    const q = askText.trim();
    if (!q || asking) return;
    setAskText("");
    // 메일 관련 요청이면 즉시 맥락형 AI 메일 초안 모달 열기
    if (/메일|이메일|mail|회신|발송/i.test(q)) {
      setMailInit({
        context_type: projectId ? "project" : "general",
        context_id: projectId,
        instruction: q,
      });
      setOpen(false);
      return;
    }
    setAsking(true);
    try {
      const r = await api.quickAsk(q, projectId);
      if (r.route === "answer" && r.answer) {
        setQuick({ q, answer: r.answer, ms: r.elapsed_ms ?? 0 });
        return;
      }
    } catch {
      // 즉답 실패는 조용히 기존 지시 경로로 넘긴다
    } finally {
      setAsking(false);
    }
    setQuick(null);
    await sendAsCommand(q);
  };

  const topItem = items[0];

  return (
    <>
      <div className={`pointer-events-none fixed right-4 z-[65] flex flex-col items-end gap-2.5 ${
        mobile ? "mobile-ai-fab" : "bottom-5 right-5"}`}>
        {/* 확장된 플로팅 비서 카드 */}
        {open && (
          <div
            ref={dialogRef}
            role="dialog"
            aria-label="AI 다음 작업 비서"
            className="pointer-events-auto w-[min(92vw,390px)] overflow-hidden rounded-2xl border border-brand/40 bg-[#0D1118]/95 shadow-[0_18px_50px_rgba(0,0,0,0.65)] backdrop-blur-xl"
          >
            <div className="flex items-center gap-2 border-b border-white/[0.08] bg-gradient-to-r from-brand/15 to-transparent px-4 py-3">
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-brand/25 text-brand-ink">
                <Sparkles className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-xs font-bold text-zinc-100">AX AI 비서</div>
                <div className="truncate text-meta text-zinc-400">
                  현재 화면 맥락을 보고 다음 작업을 제안합니다
                </div>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="rounded-full p-1 text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100"
                aria-label="비서 닫기"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className={`${mobile ? "max-h-[48dvh]" : "max-h-[54dvh]"} space-y-2.5 overflow-y-auto px-4 py-3.5`}>
              {mobile && canRun && (
                <button
                  type="button"
                  onClick={() => { setOpen(false); openMobileAiComposer(projectId || undefined); }}
                  className="flex min-h-[44px] w-full items-center justify-center gap-1.5 rounded-xl bg-gradient-to-tr from-brand to-[#2DD4BF] px-3 text-sm font-bold text-[#041416] active:scale-[0.98]"
                >
                  <Sparkles className="h-4 w-4" />
                  <span>{projectId ? "이 과제에 AI 지시 (음성 가능)" : "AI에게 지시 (과제 선택 · 음성 가능)"}</span>
                </button>
              )}
              {(asking || quick) && (
                <div className="rounded-xl border border-brand/35 bg-brand/[0.06] px-3 py-2.5" aria-live="polite">
                  {asking ? (
                    <p className="text-xs text-zinc-300">현황을 확인하고 있습니다…</p>
                  ) : quick && (
                    <>
                      <p className="text-meta text-zinc-400">Q. {quick.q}</p>
                      <p className="mt-1 whitespace-pre-wrap text-xs leading-relaxed text-zinc-100">{quick.answer}</p>
                      <div className="mt-2 flex items-center justify-between gap-2">
                        <span className="text-meta text-zinc-500">
                          즉답 · 팀 공용 경량 모델{quick.ms ? ` · ${(quick.ms / 1000).toFixed(1)}초` : ""}
                        </span>
                        {canRun && (
                          <button
                            type="button"
                            onClick={() => { const q = quick.q; setQuick(null); void sendAsCommand(q); }}
                            className={`rounded-lg px-2 text-meta font-semibold text-brand-ink hover:bg-brand/15 ${mobile ? "min-h-[36px]" : "py-1"}`}
                          >
                            과제에 AI 지시로 넘기기
                          </button>
                        )}
                      </div>
                    </>
                  )}
                </div>
              )}
              {greeting && (
                <p className="rounded-xl rounded-tl-sm border border-white/[0.07] bg-white/[0.03] px-3 py-2 text-xs leading-relaxed text-zinc-200">
                  {greeting}
                </p>
              )}

              {items.length === 0 ? (
                <p className="py-3 text-center text-xs text-zinc-400">
                  지금 화면에서 급하게 처리할 제안은 없습니다.
                </p>
              ) : (
                items.map((item) => (
                  <div
                    key={item.key}
                    className="rounded-xl border border-white/[0.08] bg-[#131823]/90 p-3 transition-colors hover:border-brand/45"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="rounded-md bg-brand/15 px-1.5 py-0.5 text-meta font-semibold text-brand-ink">
                        {item.badge || "제안"}
                      </span>
                      <button
                        type="button"
                        onClick={() => dismiss(item)}
                        className="rounded p-0.5 text-zinc-500 hover:text-zinc-200"
                        title="이 제안 잠시 숨기기"
                        aria-label="제안 숨기기"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-zinc-100">
                      {item.speech || item.title}
                    </p>
                    <div className="mt-2.5 flex items-center justify-end gap-2">
                      <button
                        type="button"
                        disabled={busyKey === item.key}
                        onClick={() => execute(item)}
                        className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold transition-colors ${
                          item.needs_mail
                            ? "bg-amber-400/20 text-amber-200 hover:bg-amber-400/30"
                            : "bg-brand/25 text-brand-ink hover:bg-brand/40"
                        }`}
                      >
                        {item.needs_mail ? <Mail className="h-3.5 w-3.5" /> : <ArrowRight className="h-3.5 w-3.5" />}
                        <span>{busyKey === item.key ? "처리 중…" : item.cta_label}</span>
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>

            {/* 비서에게 바로 말하기 (메일 요청 시 조건부 메일 초안 바로 열림) */}
            <div className="flex items-center gap-1.5 border-t border-white/[0.08] bg-[#090C12] px-3 py-2.5">
              <input
                className={`input flex-1 rounded-lg bg-white/[0.04] px-2.5 ${mobile ? "h-11 text-sm" : "h-8 text-xs"}`}
                value={askText}
                onChange={(e) => setAskText(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") handleQuickAsk(); }}
                placeholder={mobile ? "묻거나 지시하기 (예: 이번 주 마감 뭐 있어?)" : "비서에게 묻거나 지시하기 (예: 이번 주 마감 뭐 있어?)"}
              />
              <button
                type="button"
                disabled={!askText.trim() || asking}
                onClick={handleQuickAsk}
                className={`flex items-center justify-center rounded-lg bg-brand text-[#051014] disabled:opacity-40 ${mobile ? "h-11 w-11" : "h-8 w-8"}`}
                aria-label="보내기"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}

        {/* 접힌 상태: 1줄 말풍선 티저 + 플로팅 오브 */}
        <div className="pointer-events-auto flex items-center gap-2">
          {!open && teaser && topItem && (
            <div
              onClick={() => { setTeaser(false); setOpen(true); }}
              className="flex max-w-[260px] cursor-pointer items-center gap-2 rounded-2xl rounded-br-sm border border-brand/40 bg-[#0D121B]/95 px-3 py-2 text-xs text-zinc-100 shadow-lg backdrop-blur-md hover:border-brand"
            >
              <span className="line-clamp-2 leading-snug">{topItem.speech || topItem.title}</span>
              <button
                type="button"
                onClick={(e) => { e.stopPropagation(); setTeaser(false); }}
                className="shrink-0 text-zinc-500 hover:text-zinc-200"
                aria-label="말풍선 닫기"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={() => { setTeaser(false); setOpen((v) => !v); }}
            aria-label="AX AI 비서 열기"
            aria-expanded={open}
            className={`group relative flex h-12 items-center justify-center rounded-full border border-brand-ink/50 bg-gradient-to-br from-brand to-[#0D5C63] text-white shadow-[0_8px_28px_rgba(1,178,186,0.45)] transition-transform hover:scale-105 active:scale-95 ${
              mobile ? "gap-1.5 px-4 text-sm font-bold" : "w-12"}`}
          >
            <Bot className="h-5 w-5" />
            {mobile && <span>AI 비서</span>}
            {items.length > 0 && (
              <span className="absolute -right-0.5 -top-0.5 flex h-5 min-w-[20px] items-center justify-center rounded-full bg-amber-400 px-1 text-meta font-bold text-zinc-950 shadow">
                {items.length}
              </span>
            )}
          </button>
        </div>
      </div>

      <MailDraftModal
        open={mailInit !== null}
        init={mailInit}
        onClose={() => setMailInit(null)}
        toast={toast}
      />
    </>
  );
}
