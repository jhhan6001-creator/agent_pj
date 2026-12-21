// Platform 1.16.0 모바일 전용 AI 지시·분석 컴포저 ("집에서 AI 바로 돌리기")
//  - useVisualViewport() 로 iOS Safari · Android Chrome 가상 키보드 높이를 추적해 전송 바를 키보드 바로 위에 밀착
//  - 16px 자동 확장 멀티라인 textarea (iOS 자동 확대 방지) + 1탭 R&D 프롬프트 스타터 칩 + 한국어 음성→프롬프트 직결
//  - 대상 과제 가로 스크롤 알약 선택 (정식 과제 · 아이디어방 · 새 과제 시작) + 실패 시 입력 글 보존 & 즉시 재시도
import { useEffect, useMemo, useRef, useState } from "react";
import { Drawer } from "vaul";
import {
  AlertTriangle,
  CalendarPlus,
  Camera,
  Eraser,
  Mic,
  NotebookPen,
  RefreshCw,
  Send,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { api, type Project } from "../api/client";
import { markAccepted } from "../lib/aiActivity";
import { useVisualViewport } from "../hooks/useVisualViewport";

const OPEN_EVENT = "rdax:open-mobile-ai";

export interface MobileAiTriggerDetail {
  projectId?: string;
  prompt?: string;
}

/** 어느 모바일 화면에서나 1탭으로 AI 컴포저 시트를 여는 전역 헬퍼 */
export function openMobileAiComposer(projectId?: string, prompt?: string) {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<MobileAiTriggerDetail>(OPEN_EVENT, { detail: { projectId, prompt } }));
}

type SpeechRec = {
  start: () => void;
  stop: () => void;
  abort: () => void;
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((e: any) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: any) => void) | null;
};

const getSpeechCtor = (): (new () => SpeechRec) | null => {
  if (typeof window === "undefined") return null;
  const w = window as any;
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
};

const PROMPT_CHIPS: { label: string; text: string }[] = [
  { label: "⚡ 3줄 현황 요약", text: "현재 진행 단계, 핵심 리스크, 다음 액션을 3줄로 요약해줘." },
  { label: "🔧 회로·설계 대안", text: "현재 설계의 병목 포인트를 점검하고 현실적인 토폴로지·구현 대안 2가지를 비교해줘." },
  { label: "📊 PPT 보완", text: "결과 PPT에서 핵심 수치 근거와 실험 검증 계획 슬라이드를 보완해줘." },
  { label: "🔍 논문·특허 보강", text: "최신 논문과 특허 기준으로 기술 타당성 근거를 추가로 조사해 정리해줘." },
  { label: "💡 아이디어 구체화", text: "지금까지 쌓인 의견과 자료를 바탕으로 핵심 목적·산출물·구현안을 정리해줘." },
];

export type QuickToolAction = "photo" | "bottleneck" | "idea" | "milestone";

export default function MobileAiCommandSheet({
  open,
  onClose,
  projects,
  initialProjectId = "",
  initialPrompt = "",
  toast,
  onSent,
  onQuickTool,
}: {
  open: boolean;
  onClose: () => void;
  projects: Project[];
  initialProjectId?: string;
  initialPrompt?: string;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
  /** isNew: 새 과제를 만든 전송인지 (모바일은 새 과제일 때만 그 화면으로 이동) */
  onSent: (projectId?: string, isNew?: boolean) => void;
  onQuickTool?: (tool: QuickToolAction) => void;
}) {
  const { height: vvh, keyboardHeight, isKeyboardOpen } = useVisualViewport(open);
  const [targetId, setTargetId] = useState<string>(initialProjectId || "__new");
  const [ideaAction, setIdeaAction] = useState<"note" | "draft">("note");
  const [prompt, setPrompt] = useState(initialPrompt);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [recording, setRecording] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const speechRef = useRef<SpeechRec | null>(null);
  const speechSupported = useMemo(() => !!getSpeechCtor(), []);

  const selectable = useMemo(() => {
    const alive = projects.filter((p) => p.lifecycle_stage !== "ARCHIVED");
    return [...alive].sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || "")).slice(0, 12);
  }, [projects]);

  const selectedProject = useMemo(
    () => selectable.find((p) => p.project_id === targetId) ?? null,
    [selectable, targetId]
  );
  const isIdea = selectedProject?.lifecycle_stage === "IDEA";

  // 시트 오픈 시 초기 대상 과제 / 프롬프트 동기화
  useEffect(() => {
    if (!open) {
      speechRef.current?.abort();
      setRecording(false);
      return;
    }
    setErrorMsg("");
    if (initialProjectId) {
      setTargetId(initialProjectId);
    } else if (selectable.length > 0 && targetId === "__new") {
      setTargetId(selectable[0].project_id);
    }
    if (initialPrompt) setPrompt(initialPrompt);
  }, [open, initialProjectId, initialPrompt]); // eslint-disable-line react-hooks/exhaustive-deps

  // textarea 자동 높이 확장 (88px ~ 184px)
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.max(88, Math.min(184, el.scrollHeight))}px`;
  }, [prompt, open]);

  // sheet-open 클래스 동기화 (PullToRefresh 충돌 방지)
  useEffect(() => {
    if (!open) return;
    document.documentElement.classList.add("sheet-open");
    return () => {
      document.documentElement.classList.remove("sheet-open");
    };
  }, [open]);

  const toggleVoice = () => {
    if (recording) {
      speechRef.current?.stop();
      setRecording(false);
      return;
    }
    const Ctor = getSpeechCtor();
    if (!Ctor) {
      toast("이 브라우저는 음성 받아쓰기를 지원하지 않습니다. 키보드 마이크를 사용해 주세요.", "info");
      return;
    }
    const rec = new Ctor();
    rec.lang = "ko-KR";
    rec.interimResults = true;
    rec.continuous = true;
    let base = prompt.trim() ? `${prompt.trim()} ` : "";
    rec.onresult = (e: any) => {
      let finalChunk = "";
      let interimChunk = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const text = e.results[i][0].transcript;
        if (e.results[i].isFinal) finalChunk += text;
        else interimChunk += text;
      }
      if (finalChunk) base += finalChunk;
      setPrompt((base + interimChunk).trim());
    };
    rec.onerror = (e: any) => {
      toast(e?.error === "not-allowed" ? "마이크 권한을 허용해 주세요." : "음성 인식 중 오류가 발생했습니다.", "err");
      setRecording(false);
    };
    rec.onend = () => setRecording(false);
    speechRef.current = rec;
    try {
      rec.start();
      try {
        navigator.vibrate?.(10);
      } catch {
        // ignore
      }
      setRecording(true);
    } catch {
      setRecording(false);
    }
  };

  const applyChip = (text: string) => {
    try {
      navigator.vibrate?.(6);
    } catch {
      // ignore
    }
    setPrompt((prev) => (prev.trim() ? `${prev.trim()}\n${text}` : text));
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const submit = async () => {
    const body = prompt.trim();
    if (!body || busy) return;
    if (recording) {
      speechRef.current?.stop();
      setRecording(false);
    }
    setBusy(true);
    setErrorMsg("");
    try {
      let openPid = targetId;
      let aiStarted = true; // 1.24.0: AI 가 실제로 일을 시작하는 전송이면 바로 「접수」 표시
      const isNew = targetId === "__new";
      if (isNew) {
        const newId = `web_${Date.now().toString(36)}`;
        await api.command(newId, body);
        openPid = newId;
        toast("새 AI 분석 지시를 접수했습니다.", "ok");
      } else if (isIdea) {
        if (ideaAction === "draft") {
          await api.ideaDraft(targetId, body);
          toast("제안서 초안 수정을 접수했습니다.", "ok");
        } else {
          const r = await api.addIdeaNote(targetId, { text: body, files: [] });
          aiStarted = !!r.digesting;
          toast(r.digesting ? "의견을 올렸습니다 · 내 AI가 정리합니다." : "아이디어방에 의견을 올렸습니다.", "ok");
        }
      } else {
        await api.command(targetId, body);
        toast(`'${selectedProject?.project_name || "과제"}' 지시를 접수했습니다. 진행 단계는 오늘 화면에서 볼 수 있습니다.`, "ok");
      }
      if (aiStarted && openPid) markAccepted(openPid);
      try {
        navigator.vibrate?.([10, 28, 10]);
      } catch {
        // ignore
      }
      setPrompt("");
      onClose();
      onSent(openPid, isNew);
    } catch (e: any) {
      const msg = e?.message || "전송하지 못했습니다. 작성한 글은 그대로 유지됩니다.";
      setErrorMsg(msg);
      toast(msg, "err");
    } finally {
      setBusy(false);
    }
  };

  const maxSheetHeight = Math.max(320, Math.min(vvh - 12, Math.round(vvh * 0.92)));

  return (
    <Drawer.Root
      open={open}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      noBodyStyles
      repositionInputs={false}
    >
      <Drawer.Portal>
        <Drawer.Overlay className="fixed inset-0 z-[70] bg-scrim/65 backdrop-blur-[3px]" />
        <Drawer.Content
          aria-describedby={undefined}
          style={{
            maxHeight: `${maxSheetHeight}px`,
            bottom: keyboardHeight > 0 ? `${keyboardHeight}px` : "0px",
          }}
          className="fixed inset-x-0 z-[71] flex flex-col rounded-t-[24px] border-t border-accent-line/35 bg-canvas shadow-[0_-16px_48px_rgba(0,0,0,0.65)] outline-none transition-[bottom] duration-150 ease-[cubic-bezier(0.32,0.72,0,1)]"
        >
          {/* 상단 유리 반사 엣지 & 드래그 핸들 */}
          <div
            aria-hidden
            className="pointer-events-none absolute inset-x-10 top-0 h-px bg-gradient-to-r from-transparent via-brand/55 to-transparent"
          />
          <div className="flex shrink-0 justify-center pb-1 pt-2.5">
            <Drawer.Handle className="!h-1 !w-11 !rounded-full !bg-line-control/80" />
          </div>

          {/* 헤더 */}
          <div className="flex shrink-0 items-center gap-2 border-b border-line px-4 pb-2.5 pt-1">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-tr from-brand to-[#2DD4BF] text-fg-on-accent shadow-[0_0_16px_rgba(1,178,186,0.45)]">
              <Sparkles className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1">
              <Drawer.Title className="text-[1.02rem] font-bold leading-tight text-fg-strong">
                AI에게 바로 지시하기
              </Drawer.Title>
              <p className="text-meta text-fg-muted">
                집에서도 모바일로 분석 · 보완 · 아이디어 정리를 실행합니다
              </p>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="닫기"
              className="touch-icon rounded-full text-fg-muted active:bg-overlay/[0.08]"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          {/* 스크롤 본문 */}
          <div className="sheet-scroll min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3">
            {/* 대상 과제 1탭 선택 알약 */}
            <div>
              <div className="mb-1.5 flex items-center justify-between text-xs font-medium text-fg-muted">
                <span>대상 과제 선택</span>
                {isIdea && (
                  <div className="inline-flex rounded-full border border-line bg-overlay/[0.04] p-0.5 text-meta">
                    <button
                      type="button"
                      onClick={() => setIdeaAction("note")}
                      className={`rounded-full px-2.5 py-0.5 transition-colors ${
                        ideaAction === "note" ? "bg-accent-solid font-semibold text-fg-on-accent" : "text-fg-muted"
                      }`}
                    >
                      의견+정리
                    </button>
                    <button
                      type="button"
                      onClick={() => setIdeaAction("draft")}
                      className={`rounded-full px-2.5 py-0.5 transition-colors ${
                        ideaAction === "draft" ? "bg-accent-solid font-semibold text-fg-on-accent" : "text-fg-muted"
                      }`}
                    >
                      초안 수정
                    </button>
                  </div>
                )}
              </div>
              <div className="no-scrollbar flex gap-1.5 overflow-x-auto pb-1">
                <button
                  type="button"
                  onClick={() => setTargetId("__new")}
                  className={`min-h-[36px] shrink-0 rounded-full border px-3 text-xs font-medium transition-all active:scale-95 ${
                    targetId === "__new"
                      ? "border-accent-line bg-brand/20 text-accent"
                      : "border-line bg-overlay/[0.03] text-fg-secondary"
                  }`}
                >
                  + 새 과제 시작
                </button>
                {selectable.map((p) => {
                  const active = targetId === p.project_id;
                  return (
                    <button
                      key={p.project_id}
                      type="button"
                      onClick={() => setTargetId(p.project_id)}
                      className={`min-h-[36px] max-w-[14rem] shrink-0 truncate rounded-full border px-3 text-xs font-medium transition-all active:scale-95 ${
                        active
                          ? "border-accent-line bg-brand/20 text-accent"
                          : "border-line bg-overlay/[0.03] text-fg-secondary"
                      }`}
                    >
                      {p.lifecycle_stage === "IDEA" ? "💡 " : ""}
                      {p.project_name}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* 1탭 R&D 프롬프트 스타터 칩 */}
            <div className="no-scrollbar flex gap-1.5 overflow-x-auto pb-0.5">
              {PROMPT_CHIPS.map((chip) => (
                <button
                  key={chip.label}
                  type="button"
                  onClick={() => applyChip(chip.text)}
                  className="min-h-[34px] shrink-0 rounded-xl border border-line bg-surface-subtle px-3 text-xs font-medium text-fg transition-transform active:scale-95 active:border-accent-line/50"
                >
                  {chip.label}
                </button>
              ))}
            </div>

            {/* 실패 시 보존 알림 + 다시 시도 */}
            {errorMsg && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-xl border border-danger-icon/40 bg-danger-tint/35 px-3 py-2 text-xs text-danger"
              >
                <span className="min-w-0 flex-1 break-keep">{errorMsg}</span>
                <button
                  type="button"
                  onClick={submit}
                  disabled={busy}
                  className="inline-flex min-h-[32px] shrink-0 items-center gap-1 rounded-lg bg-danger-led/20 px-2.5 font-semibold text-danger"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  다시 시도
                </button>
              </div>
            )}

            {/* 자동 확장 16px 멀티라인 입력창 */}
            <div className="relative rounded-2xl border border-line-strong bg-canvas p-3 focus-within:border-accent-line/80 focus-within:ring-1 focus-within:ring-accent-line/40">
              <textarea
                ref={textareaRef}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                rows={3}
                maxLength={3000}
                placeholder={
                  targetId === "__new"
                    ? "새로 검토할 R&D 주제나 요청을 편하게 적어 주세요.\n예: 핸드헬드 RF 디바이스 배터리 구동 전력 토폴로지 비교해줘"
                    : isIdea
                      ? "아이디어 보완 의견이나 제안서 수정 요청을 적어 주세요."
                      : "이 과제에서 AI가 바로 돌릴 작업을 적어 주세요.\n예: GaN 증폭기 변경안으로 회로 블록도와 시뮬레이션 업데이트해줘"
                }
                aria-label="AI 지시 내용"
                className="w-full resize-none bg-transparent text-[16px] leading-[1.55] text-fg-strong placeholder:text-fg-subtle focus:outline-none"
              />
              {prompt.length > 0 && (
                <div className="mt-1 flex items-center justify-between text-meta text-fg-subtle">
                  <span>{prompt.length} / 3000</span>
                  <button
                    type="button"
                    onClick={() => setPrompt("")}
                    className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-fg-muted active:bg-overlay/[0.06]"
                  >
                    <Eraser className="h-3 w-3" />
                    지우기
                  </button>
                </div>
              )}
            </div>

            {/* 키보드가 닫혀 있을 때만 보조 빠른 입력 도구 노출 */}
            {!isKeyboardOpen && onQuickTool && (
              <div className="grid grid-cols-4 gap-2 pt-1">
                {(
                  [
                    { id: "photo", label: "실험 사진", icon: Camera },
                    { id: "bottleneck", label: "병목 보고", icon: AlertTriangle },
                    { id: "idea", label: "아이디어", icon: NotebookPen },
                    { id: "milestone", label: "일정 추가", icon: CalendarPlus },
                  ] as const
                ).map(({ id, label, icon: Icon }) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => {
                      onClose();
                      onQuickTool(id);
                    }}
                    className="flex min-h-[54px] flex-col items-center justify-center gap-1 rounded-xl border border-line bg-overlay/[0.03] text-meta font-medium text-fg-secondary transition-transform active:scale-95 active:bg-overlay/[0.08]"
                  >
                    <Icon className="h-4 w-4 text-fg-muted" />
                    <span>{label}</span>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* 키보드 바로 위에 밀착되는 하단 전송 바 */}
          <div
            className="flex shrink-0 items-center gap-2 border-t border-line bg-canvas/95 px-4 pt-2.5"
            style={{
              paddingBottom: keyboardHeight > 0 ? "0.65rem" : "calc(0.75rem + var(--safe-bottom))",
            }}
          >
            {speechSupported && (
              <button
                type="button"
                onClick={toggleVoice}
                aria-pressed={recording}
                aria-label={recording ? "음성 인식 멈추기" : "말로 지시 입력"}
                className={`inline-flex min-h-[46px] shrink-0 items-center gap-1.5 rounded-xl border px-3.5 text-sm font-medium transition-all active:scale-95 ${
                  recording
                    ? "border-danger-icon/70 bg-danger-led/15 text-danger"
                    : "border-line-strong bg-overlay/[0.04] text-fg"
                }`}
              >
                {recording ? <Square className="h-4 w-4 fill-current" /> : <Mic className="h-4 w-4 text-accent" />}
                <span>{recording ? "듣는 중…" : "말로 입력"}</span>
              </button>
            )}
            <button
              type="button"
              disabled={busy || !prompt.trim()}
              onClick={submit}
              className="inline-flex min-h-[46px] flex-1 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-brand to-[#2DD4BF] px-4 text-[0.95rem] font-bold text-fg-on-accent shadow-[0_8px_20px_-6px_rgba(1,178,186,0.55)] transition-transform active:scale-[0.98] disabled:opacity-40"
            >
              <Send className="h-4 w-4" />
              <span>{busy ? "전송 중…" : targetId === "__new" ? "새 AI 분석 시작" : "AI 바로 실행"}</span>
            </button>
          </div>
        </Drawer.Content>
      </Drawer.Portal>
    </Drawer.Root>
  );
}

/** MobileAppShell에서 openMobileAiComposer() 전역 이벤트를 구독하는 훅 */
export function useMobileAiTrigger(onOpen: (detail: MobileAiTriggerDetail) => void) {
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<MobileAiTriggerDetail>).detail ?? {};
      onOpen(detail);
    };
    window.addEventListener(OPEN_EVENT, handler);
    return () => window.removeEventListener(OPEN_EVENT, handler);
  }, [onOpen]);
}
