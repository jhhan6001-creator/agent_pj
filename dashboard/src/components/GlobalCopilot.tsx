import { observeSuggestion } from "../lib/copilotTelemetry";
import HideMenu from "./assistant/HideMenu";
// Platform 3.0.0 / Engine 3.0.0 · 전역 AI 코파일럿 (Global Copilot)
//  · 어느 화면에서든 오브 또는 Ctrl/Cmd+K 로 부른다. PC 는 작은 카드 ↔ 오른쪽 도킹 패널, 모바일은 하단 시트(가상 키보드 추적)
//  · 지금 보는 화면 맥락(메뉴 · 과제 · 하위 탭)을 함께 보내고, 답은 SSE 로 한 글자씩 흘려 보여 준다
//  · 코파일럿은 화면 이동(2초 강조) · 메일 초안 모달 · 확인 버튼 · 백그라운드 작업만 돌려준다.
//    메일은 초안 모달에서 사용자가 직접 확인 후 발송하고, 기록 변경은 확인 버튼을 눌러야 기존 API 로 실행된다
//  · 서버가 코파일럿을 모르면(구버전) 종전 즉답 → 과제 지시 경로로 넘긴다
// (Platform 1.20~1.25 플로팅 비서를 대체한다. 모바일 AI 진입점은 여전히 이 하나)
// Platform 4.2.0 능동형 코파일럿
//  · 화면 · 탭이 바뀌면 결정론 목록(L2)을 즉시 보여 주고, 개인 PC 경량 추론(L3)이 끝나 WS 로 오면 같은 화면일 때만 제자리 승격한다
//  · 확신도 0.75 이상이고 입력 중이 아닐 때만 말풍선 + [바로 실행] (7초 뒤 사라짐, 포커스를 가져가지 않음). 0.5~0.75 는 배지만
//  · 드로어 상단 「📌 내 관심·지시사항」에서 상시 지시를 추가 · 끄기 · 삭제한다. 내부 계산 값은 화면에 쓰지 않는다 (한국어 배지만)
// Platform 4.80.0 (5.0 작업 단위 11, ADR 080) 오른쪽 자리의 두 갈래: 「AX 코파일럿」 · 「내 작업 · 내 답 필요 N」
//  · 갈래를 바꿔도 대화 · 초안은 그대로다(대화 부분을 숨길 뿐 지우지 않는다). 패널을 닫아도 접힌 단추 옆에 「내 작업」이 남는다
//  · 작업이 끝나도 패널을 스스로 열지 않는다(8.3). 대화 안의 작업 줄도 작업함과 같은 말(jobWord)을 쓴다
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { ArrowDown, Check, PanelRightClose, PanelRightOpen, Send, Square, Trash2 } from "lucide-react";
import { IconAgent, IconCompare, IconCopy, IconNext, IconOpen, IconUpload } from "./icons/AxIcons";
import ActionButton from "./ActionButton";
import { EngineGlyph } from "./AiSignals";
import { LoadFail, STALE } from "./LoadState";
import { Fold, SkeletonRows } from "./motion";
import { CloseButton, Word } from "./ui";
import { copyText } from "../lib/clipboard";
import { OpticalAperture } from "./fx";
import { artOfKind } from "./fx/fxClips";
import ResultArt from "./fx/ResultArt";
import { LensHello, LensSign } from "./CopilotLens";
import MemoryCard from "./MemoryCard";
import {
  api, ApiError, copilotConfirmAllowed,
  type CopilotAction, type CopilotAx, type CopilotClarify, type CopilotConfirm, type CopilotEvent, type CopilotFollowup, type CopilotJob, type CopilotMemoryNews, type CopilotReview, type CopilotSource,
  type CopilotDirective, type NextActionItem, type NextActionOutcome, type NextActionsResponse,
} from "../api/client";
import type { Route } from "../layouts/AppShell";
import MailDraftModal, { type MailDraftInit } from "./MailDraftModal";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { prefersReducedMotion, usePresence } from "../lib/motion";
import { useIsMobile } from "../hooks/useIsMobile";
import { useFabLift } from "../hooks/useFabLift";
import { useTablet } from "../lib/widthTier";
import { useVisualViewport } from "../hooks/useVisualViewport";
import { useDockFit } from "../hooks/useDockFit";
import { useSessionExpired } from "../lib/apiClient";
import { useAuth } from "../context/AuthContext";
import { openMobileAiComposer } from "./MobileAiCommandSheet";
import { markAccepted, resultLine } from "../lib/aiActivity";
import { GENERAL, useConversations } from "../hooks/useConversations";
import { useFollowTail } from "../hooks/useFollowTail";
import MyWorkPanel from "./MyWorkPanel";
import { SegTabs } from "./SegTabs";
import { useUiPrefs } from "../hooks/useUiPrefs";
import { groupMyWork, jobWord, workBadge } from "../lib/myWork";
import { setPanelTab, usePanelTab } from "../lib/copilotBus";
import { chatToFront, currentProjectView, flashHighlight, onCopilotAsk, onOpenCopilot, onProactiveUpdate, openAiConnection, publishCopilotStatus, requestProjectTab, useRightSlot, VIEW_CHANGE_EVENT } from "../lib/copilotBus";
import { setTelemetryView, startCopilotTelemetry } from "../lib/copilotTelemetry";
import { clearSelection, useAxSelection, type AxSelection } from "../lib/axSelection";
import { TAB_LABEL, type AxMode } from "../lib/copilotSurfaces";
import { CopilotAxBar, ReviewDetails } from "./CopilotAxBar";
import { ask, askEither, askValue } from "../lib/ask";
import { useArmed } from "../hooks/useArmed";
import { justArrived, useBgJobs } from "../lib/bgJobs";
import { offerText, offerWord } from "../lib/deskKinds";
import { useCopilotLife } from "../lib/copilotLife";
import { memoryChanged } from "../lib/memory";
import { useRollout } from "../lib/rollout";
import { pausedOf, rolloutApi } from "../api/rollout";
import { requestIdFor } from "../lib/requestNumber";
import { named, tie } from "../lib/text";

type Tone = "info" | "ok" | "err";
interface Msg {
  id: number;
  role: "user" | "assistant";
  text: string;
  /** 4.19.0: 어떻게 끝났는가. 끊긴 답은 받은 부분을 남기고 「답변 미완료」로 표시한다 */
  end?: "done" | "stopped" | "failed";
  error?: string;
  recovery?: string;
  question?: string; // 다시 시도할 문장
  since?: number;
  held?: CopilotAction[]; // 다른 화면을 보는 동안 도착한 화면 동작. 저절로 옮기지 않고 단추로 남긴다
  status?: string;
  streaming?: boolean;
  sources?: CopilotSource[];
  followups?: CopilotFollowup[];
  confirms?: (CopilotConfirm & { state?: "busy" | "done" | "err" })[];
  jobs?: CopilotJob[];
  clarify?: CopilotClarify; // 3.3.0 역질문 선택지
  tier?: string; // 3.3.0 응답 모델 등급 (balanced = 심층 분석)
  memory?: CopilotMemoryNews; // 4.85.0 방금 기억했거나 물어볼 것
  memories?: number; // 이 답에 넣은 기억 수
  quick?: boolean; // 구버전 서버 즉답
  ms?: number;
  ax?: CopilotAx; // 4.88.0 이 답을 맡은 역할 · 질문 대상
  review?: CopilotReview; // 선임 연구원의 읽기 전용 검토(계산기로 끝난 경우)
}

/** 누르면 입력칸을 채우기만 하는 단추(질문 예시 · 이어 물을 말). 첫 화면의 명령 칩과 같은 모양이다 */
const FILL = "chip press min-h-[36px] text-fg-secondary hover:text-fg-strong max-md:min-h-[44px]";
const DOCK_KEY = "rdax.copilotDock";
const TEASER_MS = 7000; // 4.2.0 말풍선은 7초 뒤 자연 페이드아웃
const TEASER_FADE_MS = 600;
const CONF_TEASER = 0.75;
const CONF_BADGE = 0.5;
type Nudge = "teaser" | "badge" | "list";

/** 4.2.0: 개인 AI 판단(L3)이 있으면 확신도로, 없으면(결정론 목록만) 배지만 조용히 */
function nudgeOf(r: NextActionsResponse): Nudge {
  if (!r.llm_polished) return "badge";
  const c = Number(r.confidence || 0);
  return c >= CONF_TEASER ? "teaser" : c >= CONF_BADGE ? "badge" : "list";
}

/** 지금 입력창 · 편집 영역에 글을 쓰는 중인가 (말풍선이 방해하지 않게) */
function typingNow(): boolean {
  if (typeof document === "undefined") return false;
  const el = document.activeElement as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable
    || (tag === "INPUT" && !["button", "checkbox", "radio", "submit", "reset"].includes((el as HTMLInputElement).type));
}
// 4.19.0 말풍선: 같은 제안은 이 탭에서 한 번만, 원하지 않으면 끈다(이 브라우저에 기억)
const TEASED_KEY = "rdax.teased", TEASER_OFF_KEY = "rdax.copilotTeaserOff";
const teased = (): string[] => { try { return JSON.parse(sessionStorage.getItem(TEASED_KEY) || "[]"); } catch { return []; } };
const wasTeased = (key: string) => teased().includes(key);
const rememberTeased = (key: string) => { try { sessionStorage.setItem(TEASED_KEY, JSON.stringify([...teased(), key].slice(-60))); } catch { /* ignore */ } };
const teaserAllowed = () => { try { return localStorage.getItem(TEASER_OFF_KEY) !== "1"; } catch { return true; } };
const allowTeaser = (on: boolean) => { try { if (on) localStorage.removeItem(TEASER_OFF_KEY); else localStorage.setItem(TEASER_OFF_KEY, "1"); } catch { /* ignore */ } };
const PAGES = new Set(["home", "urgent", "calendar", "research", "improve", "models", "projects", "more", "office", "settings"]);
let seq = 0;

// 4.14.0 10.15 지금 보고 있는 화면 · 과제 탭(「Lead with the active property beside the item」)
const PAGE_LABEL: Record<string, string> = { home: "현황 홈", projects: "과제", urgent: "긴급 · 단기업무", calendar: "일정 및 달력",
  research: "리서치 · 근거 DB", improve: "지식 · 기준 관리", models: "내 AI 연결", more: "더보기", office: "라이브 오피스", settings: "내 설정", project: "과제" };
// 4.88.0 (ADR 090): 과제 탭 이름은 화면 정의 단일 목록(lib/copilotSurfaces, 서버 core/copilot_surfaces.py 사본)에서 가져온다

export default function GlobalCopilot({
  route,
  tick,
  onOpenProject,
  onGo,
  onRefresh,
  toast,
  nameOf,
}: {
  route: Route;
  nameOf: (projectId?: string) => string;
  tick: number;
  onOpenProject: (projectId: string) => void;
  onGo: (r: Route) => void;
  onRefresh: () => void;
  toast: (t: string, tone?: Tone) => void;
}) {
  const projectId = route.page === "project" ? route.id : "";
  const routeName = route.page;
  const mobile = useIsMobile();
  const { can, me } = useAuth();
  const canRun = can("run_commands");

  const [open, setOpen] = useState(false);
  // 4.80.0: 오른쪽 자리의 갈래(대화 · 내 작업)와 그 건수. 건수는 닫혀 있을 때도 접힌 단추 옆에 보인다
  const panelTab = usePanelTab();
  // 4.93.0 (5.0 단위 14, ADR 095): 이전 화면이면 「내 작업」 갈래를 숨긴다(작업은 그대로 돌고 홈 작업함에서 본다)
  const rollout = useRollout();
  const tab = rollout.classic ? "chat" : panelTab;
  const myJobs = useBgJobs();
  const work = groupMyWork(myJobs).counts;
  const workWord = workBadge(work);
  const { prefs: uiPrefs } = useUiPrefs();
  const sceneShown = route.page === "office" || (route.page === "home" && !mobile && !uiPrefs.office_collapsed);
  // 4.13.0 M-04: 단축키로 열면 즉시(움직임 없음), 버튼 · 말풍선으로 열면 버튼 쪽에서 커진다
  const [openedBy, setOpenedBy] = useState<"key" | "click">("key");
  const [docked, setDocked] = useState(() => { try { return localStorage.getItem(DOCK_KEY) === "1"; } catch { return false; } });
  const [teaser, setTeaser] = useState(false);
  const [teaserFading, setTeaserFading] = useState(false);
  const [teaserLine, setTeaserLine] = useState("");
  const eyeFollow = (e: React.PointerEvent<HTMLButtonElement>) => {
    const eye = e.currentTarget.querySelector<HTMLElement>(".cop-eye");
    if (!eye || e.pointerType !== "mouse" || prefersReducedMotion()) return;
    const r = e.currentTarget.getBoundingClientRect();
    const k = (v: number, half: number) => Math.max(-3, Math.min(3, (v / half) * 3));
    eye.style.transform = `translate(${k(e.clientX - (r.left + r.width / 2), r.width / 2).toFixed(2)}px, ${k(e.clientY - (r.top + r.height / 2), r.height / 2).toFixed(2)}px)`;
  };
  const eyeRest = (e: React.PointerEvent<HTMLButtonElement>) => { const eye = e.currentTarget.querySelector<HTMLElement>(".cop-eye"); if (eye) eye.style.transform = ""; };
  // 4.49.0: 화면을 내려 읽는 동안에는 이름 글자를 접고 둥근 단추만 남긴다. 본문을 덮는 자리가 약 140px에서 60px로 준다
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    if (mobile) return;
    let raf = 0;
    const on = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => setCompact(window.scrollY > 48)); };
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => { cancelAnimationFrame(raf); window.removeEventListener("scroll", on); };
  }, [mobile]);
  const [nudge, setNudge] = useState<Nudge>("badge");
  const [viewTab, setViewTab] = useState(() => (projectId ? currentProjectView(projectId).tab : ""));
  // 4.2.0 상시 관심 지시
  const [dirOpen, setDirOpen] = useState(false);
  const [dirCount, setDirCount] = useState(0);
  const [dirs, setDirs] = useState<CopilotDirective[]>([]);
  const [dirLost, setDirLost] = useState("");
  const [dirText, setDirText] = useState("");
  const [dirBusy, setDirBusy] = useState(false);
  const [teaserOn, setTeaserOn] = useState(teaserAllowed);
  const [greeting, setGreeting] = useState("");
  const [items, setItems] = useState<NextActionItem[]>([]);
  /** 제안을 못 읽은 이유. null = 아직 읽는 중, "" = 읽었다 */ const [offerLost, setOfferLost] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState("");
  // 4.19.0: 대화 · 초안 · 이력은 과제마다 따로. keep 은 화면을 옮긴 뒤에도 앞 대화를 이어 볼 때의 대상이다
  const [keep, setKeep] = useState<string | null>(null);
  // 4.88.0 (ADR 090): 고정하면 다른 화면으로 옮겨도 질문 대상(과제 · 고른 문단)이 남는다. 「화면 따라가기」와 「역할 자동」은 따로다
  const [pin, setPin] = useState<{ scope: string; sel: AxSelection | null } | null>(null);
  const [axMode, setAxMode] = useState<AxMode>("auto");
  const [keepMode, setKeepMode] = useState(false);
  const liveSel = useAxSelection();
  const scope = pin?.scope ?? keep ?? (projectId || GENERAL);
  const chat = useConversations<Msg>(scope, `${me?.email ?? ""}|${me?.role ?? ""}`);
  const { msgs, patch, draft: askText, setDraft: setAskText } = chat;
  const sending = chat.running.includes(scope);
  const scopeName = (s: string) => (s ? nameOf(s) : "전체 업무");
  // 4.93.0 (5.0 단위 14, ADR 095 · v1.2 16.3): 이 대화를 개인방 하나로 보관. 같은 대화를 두 번 눌러도 방은 하나(요청 번호)
  const [keeping, setKeeping] = useState(false);
  const keepChat = async () => {
    const turns = msgs.filter((m) => m.text.trim() && !m.streaming).map((m) => ({ role: m.role, text: m.text }));
    if (!turns.some((t) => t.role === "user")) return;
    setKeeping(true);
    try {
      const rid = requestIdFor("keep", scope || "general", JSON.stringify(turns));
      const out = await rolloutApi.keep(turns, rid, scope ? `${scopeName(scope)} 대화` : "");
      toast(`개인방 「${out.room.title}」에 ${out.repeated ? "이미 보관되어 있습니다" : "보관했습니다"}.`, "ok");
    } catch (e: any) {
      const p = pausedOf(e);
      toast(p ? `${p.message} 대화는 이 화면에 그대로 있습니다.` : e?.message || "보관하지 못했습니다.", "err");
    } finally {
      setKeeping(false);
    }
  };
  const lastScope = useRef(projectId || GENERAL);
  const [prevScope, setPrevScope] = useState<string | null>(null);
  const [mailInit, setMailInit] = useState<MailDraftInit | null>(null);
  const [uploading, setUploading] = useState(false);
  const attach = async (files: File[]) => {
    if (!files.length || uploading || !projectId) return;
    let vision = false;
    if (canRun && files.some(f => /[.](png|jpe?g)$/i.test(f.name))) {
      const how = await askEither({ title: "AI가 이미지를 읽게 할까요?", body: "설정된 Vision 모델에 보내며 API 비용이 생길 수 있습니다. 원본은 어느 쪽이든 과제에 공유됩니다.", ok: "읽고 공유", no: "원본만 공유" });
      if (!how) return;
      vision = how === "ok";
    }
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
  const { armed, twice } = useArmed<string>();
  const teaserTimer = useRef<number | undefined>(undefined);
  const fadeTimer = useRef<number | undefined>(undefined);
  const dismissedKeys = useRef<Set<string>>(new Set());
  const askTextRef = useRef("");
  askTextRef.current = askText;
  const dialogRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const { height: vvh, keyboardHeight } = useVisualViewport(mobile && open);
  // 4.19.0: 고정은 본문이 640px 이상 남을 때만. 선호는 저장해 두고 넓어지면 다시 고정한다
  const canDock = useDockFit() && !mobile;
  const isDocked = docked && canDock;
  // 4.69.0 (UX-01, ADR 070): 768~1,279px 는 오른쪽 서랍으로 연다. 닫으면 입력 중인 글은 대화마다 그대로, 초점은 연 자리로 돌아간다
  const tablet = useTablet();
  const drawer = tablet && !mobile && !isDocked;
  const expired = useSessionExpired();

  // 카드 · 도킹 패널은 비모달(포커스 가두기 없음), 모바일 시트는 모달. Esc 는 안쪽 목록 → 대화 순으로 한 층씩 닫는다
  const slot = useRightSlot();
  const yielded = open && !mobile && slot.inspectors > 0 && slot.front === "inspector"; // 상세창에 자리를 내준 동안
  useDialogFocus(dialogRef, { enabled: open && !mailInit && !yielded, trap: mobile || drawer, fallback: "[data-copilot-open]",
    onEscape: () => { if (dirOpen) setDirOpen(false); else setOpen(false); } });

  // 모바일 시트가 열린 동안 뒤 화면은 스크롤하지 않는다
  useEffect(() => {
    if (!mobile || !open) return;
    const el = document.documentElement;
    const before = el.style.overflow;
    el.style.overflow = "hidden";
    return () => { el.style.overflow = before; };
  }, [mobile, open]);

  // 고정을 켜고 끌 때 본문 폭이 바뀌어도 읽던 줄을 같은 높이에 둔다
  const anchor = useRef<{ el: Element; top: number } | null>(null);
  const dockBtn = useRef<HTMLButtonElement>(null);
  const dockAgain = useRef(false); // 카드와 패널은 다른 자리에 새로 그려진다. 누른 단추에 초점을 이어 준다
  const holdLine = () => {
    const main = document.querySelector("main")?.getBoundingClientRect();
    const el = main && window.scrollY > 0 ? document.elementFromPoint(main.left + 60, 140) : null;
    anchor.current = el ? { el, top: el.getBoundingClientRect().top } : null;
  };
  const toggleDock = () => {
    if (canDock) { holdLine(); dockAgain.current = true; }
    else toast("화면을 넓히면 고정할 수 있습니다. 넓어지면 자동으로 고정합니다.", "info");
    setDocked((v) => (canDock ? !v : true));
  };

  useLayoutEffect(() => {
    try { localStorage.setItem(DOCK_KEY, docked ? "1" : "0"); } catch { /* ignore */ }
    if (isDocked && open) document.documentElement.dataset.copilotDock = "1";
    else delete document.documentElement.dataset.copilotDock;
    const a = anchor.current;
    anchor.current = null;
    if (a?.el.isConnected) window.scrollBy(0, a.el.getBoundingClientRect().top - a.top);
    if (dockAgain.current) { dockAgain.current = false; dockBtn.current?.focus({ preventScroll: true }); }
    return () => { delete document.documentElement.dataset.copilotDock; };
  }, [docked, isDocked, open]);

  const openRef = useRef(open);
  openRef.current = open;
  // Ctrl/Cmd + K: 어디서든 열고 입력창으로
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
        // 4.19.0: 다른 확인창 · 시트가 열려 있으면 가로채지 않는다
        const other = Array.from(document.querySelectorAll('[aria-modal="true"], [data-vaul-drawer][data-state="open"]'))
          .some((n) => n !== dialogRef.current && !n.contains(dialogRef.current));
        e.preventDefault();
        if (other) return;
        setTeaser(false);
        // 이미 열려 있으면 초안과 선택 범위를 그대로 두고 초점만 옮긴다
        flushSync(() => { chatToFront(); setPanelTab("chat"); if (!openRef.current) { setOpenedBy("key"); setOpen(true); } });
        inputRef.current?.focus({ preventScroll: true });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // 4.19.0 모바일 머리줄 「AI 비서」 단추: 건수 · 열림을 알려 주고, 누르면 여기서 연다
  useEffect(() => onOpenCopilot(() => { setTeaser(false); chatToFront(); setOpenedBy("click"); setOpen(true); }), []);
  const badgeCount = nudge === "list" ? 0 : items.length;
  const anySending = chat.running.length > 0;
  const answers = chat.unread.length;
  const needsAttention = !open && (badgeCount > 0 || answers > 0);
  // 4.51.0: 단추가 숨 쉬고 깜빡이고 새 답에 깡충 뛴다(lib/copilotLife.ts)
  const launchRef = useRef<HTMLButtonElement>(null);
  // 4.69.0: 본문 하단 단추를 가리면 단추가 그만큼 위로 비킨다(hooks/useFabLift)
  const floatRef = useRef<HTMLDivElement>(null);
  useFabLift(floatRef, launchRef, !mobile);
  useCopilotLife(launchRef, { sending: anySending, answers, compact, open });
  // 화면을 옮기면 대화도 새 범위로 바뀐다. 코파일럿이 옮긴 경우에만 보던 답을 붙잡아 둔다(navigate 의 follow)
  const follow = useRef<string | null>(null);
  useLayoutEffect(() => {
    const now = projectId || GENERAL;
    if (now === lastScope.current) return;
    setPrevScope(lastScope.current);
    lastScope.current = now;
    setKeep(follow.current !== null && follow.current !== now ? follow.current : null);
    follow.current = null;
  }, [projectId]);
  // 답을 기다리는 동안 움직이는 신호는 답변 옆 하나만(사이드바 점멸을 멈춘다)
  useEffect(() => {
    if (!open || !sending) return;
    document.documentElement.dataset.copilotLive = "1";
    return () => { delete document.documentElement.dataset.copilotLive; };
  }, [open, sending]);
  const seenScope = useRef<string | null>(null);
  seenScope.current = open && !yielded ? scope : null;
  const { markRead } = chat;
  useEffect(() => { if (open && !yielded) markRead(scope); }, [open, yielded, scope, chat.unread, markRead]);
  useEffect(() => { publishCopilotStatus({ open, count: badgeCount, sending: anySending, docked: isDocked, answers }); }, [open, badgeCount, anySending, isDocked, answers]);

  // 4.2.0: 화면 체류 텔레메트리 (메타데이터만) · 하위 탭 변화 추적
  useEffect(() => startCopilotTelemetry(), []);
  useEffect(() => { setTelemetryView(routeName, projectId); }, [routeName, projectId]);
  useEffect(() => {
    setViewTab(projectId ? currentProjectView(projectId).tab : "");
    const h = (e: Event) => {
      const d = (e as CustomEvent<{ projectId: string; tab: string }>).detail;
      if (d && d.projectId === projectId) setViewTab(d.tab || "");
    };
    window.addEventListener(VIEW_CHANGE_EVENT, h);
    return () => window.removeEventListener(VIEW_CHANGE_EVENT, h);
  }, [projectId]);

  const hideTeaser = useCallback(() => {
    window.clearTimeout(teaserTimer.current);
    window.clearTimeout(fadeTimer.current);
    setTeaser(false);
    setTeaserFading(false);
  }, []);

  // 읽는 동안(올려 두기 · 초점)에는 시간을 멈추고, 벗어나면 남은 만큼만 더 보여 준다
  const teaserLeft = useRef(0);
  const teaserSince = useRef(0);
  const runTeaser = useCallback(() => {
    window.clearTimeout(teaserTimer.current);
    window.clearTimeout(fadeTimer.current);
    setTeaserFading(false);
    teaserSince.current = Date.now();
    fadeTimer.current = window.setTimeout(() => setTeaserFading(true), Math.max(0, teaserLeft.current - TEASER_FADE_MS));
    teaserTimer.current = window.setTimeout(() => { setTeaser(false); setTeaserFading(false); }, teaserLeft.current);
  }, []);
  const holdTeaser = () => {
    window.clearTimeout(teaserTimer.current);
    window.clearTimeout(fadeTimer.current);
    setTeaserFading(false);
    teaserLeft.current = Math.max(2000, teaserLeft.current - (Date.now() - teaserSince.current));
  };

  // 응답 반영: 목록은 그대로 바꾸고(제자리), 말풍선 · 배지는 확신도로 정한다
  const apply = useCallback((r: NextActionsResponse) => {
    const list = (r.items || []).filter((x) => !dismissedKeys.current.has(x.key));
    setItems(list);
    setGreeting(r.greeting || "");
    if (typeof r.active_directives_count === "number") setDirCount(r.active_directives_count);
    const level = nudgeOf(r);
    setNudge(level);
    const top = list[0];
    if (level !== "teaser" || !top) return;
    const line = r.teaser_line || top.speech || top.title;
    // 4.19.0: 같은 제안은 한 세션에 한 번. 대화 · 다른 창이 열려 있거나 쓰는 중이면 꺼내지 않고 다음 기회로 미룬다
    if (!teaserAllowed() || wasTeased(top.key) || openRef.current || askTextRef.current.trim() || typingNow()
      || document.querySelector('[aria-modal="true"], .inspector, [data-vaul-drawer][data-state="open"]')) return;
    rememberTeased(top.key);
    setTeaserLine(line);
    setTeaserFading(false);
    setTeaser(true);
    teaserLeft.current = TEASER_MS;
    runTeaser();
  }, [runTeaser]);

  // 선제 제안: 결정론 목록 즉시 표시. 구버전 서버면 종전 next-actions
  const offerSeq = useRef(0), offerAt = useRef("");
  const load = useCallback(async () => {
    const mine = ++offerSeq.current, at = [routeName, projectId, viewTab].join("\n");
    try {
      const r = await api.copilotProactive(routeName, projectId, viewTab).catch(() => api.nextActions(projectId, 3, routeName));
      if (mine !== offerSeq.current) return;
      offerAt.current = at;
      apply(r);
      setOfferLost("");
    } catch (e: any) {
      if (mine !== offerSeq.current) return;
      if (offerAt.current !== at) setItems([]); // 다른 화면에서 고른 제안을 이 화면의 것처럼 두지 않는다
      setOfferLost(e.message || "서버가 답하지 않습니다.");
    }
  }, [apply, projectId, routeName, viewTab]);

  useEffect(() => {
    void load();
  }, [load, tick]);
  useEffect(() => () => { window.clearTimeout(teaserTimer.current); window.clearTimeout(fadeTimer.current); }, []);

  // 개인 PC 경량 추론 결과(WS) — 지금 보는 화면과 같을 때만 제자리 승격
  useEffect(() => onProactiveUpdate((d) => {
    const r = d?.payload as NextActionsResponse | undefined;
    if (!r || !Array.isArray(r.items)) return;
    if ((d.route || "home") !== routeName || (d.project_id || "") !== projectId) return;
    if (projectId && (d.tab || "") !== (viewTab || "")) return;
    apply(r);
  }), [apply, projectId, routeName, viewTab]);

  // ------------------------------------------------------------ 상시 관심 지시 (📌)
  const loadDirectives = useCallback(() => api.listCopilotDirectives(true)
    .then((r) => { setDirs(r.items || []); setDirCount(r.active_count ?? (r.items || []).filter((d) => d.active).length); setDirLost(""); })
    .catch((e) => setDirLost(e.message || "서버가 답하지 않습니다.")), []);
  useEffect(() => { if (open && dirOpen) void loadDirectives(); }, [open, dirOpen, loadDirectives]);
  const addDirective = async () => {
    const t = dirText.trim();
    if (!t || dirBusy) return;
    setDirBusy(true);
    try {
      await api.addCopilotDirective(t, /이\s*과제/.test(t) ? projectId : "", /우선|먼저|바로/.test(t) ? 2 : 1);
      setDirText("");
      toast("상시 관심 지시로 등록했습니다.", "ok");
      loadDirectives();
      load();
    } catch (e: any) {
      toast(e.message || "등록하지 못했습니다.", "err");
    } finally {
      setDirBusy(false);
    }
  };
  const toggleDirective = async (d: CopilotDirective) => {
    try { await api.toggleCopilotDirective(d.id, !d.active); loadDirectives(); load(); }
    catch (e: any) { toast(e.message || "바꾸지 못했습니다.", "err"); }
  };
  const removeDirective = async (d: CopilotDirective) => {
    try { await api.deleteCopilotDirective(d.id); loadDirectives(); load(); }
    catch (e: any) { toast(e.message || "삭제하지 못했습니다.", "err"); }
  };
  // 4.5.0: 카드에 적용된 선호를 그 자리에서 일시정지 · 삭제
  const pausePreference = async (id: string) => {
    try { await api.toggleCopilotDirective(id, false); toast("이 선호를 일시정지했습니다.", "ok"); loadDirectives(); load(); }
    catch (e: any) { toast(e.message || "바꾸지 못했습니다.", "err"); }
  };
  const deletePreference = async (id: string) => {
    try { await api.deleteCopilotDirective(id); toast("이 선호를 삭제했습니다.", "ok"); loadDirectives(); load(); }
    catch (e: any) { toast(e.message || "삭제하지 못했습니다.", "err"); }
  };
  const forgetMemory = async () => {
    if (!(await ask({ title: "개인 학습 기록을 모두 지울까요?", body: "가르쳐 주신 기억 · 화면 행동 · 제안에 답한 기록 · 학습된 순서 · 상시 지시가 사라집니다. 과제 자료는 남습니다.", ok: "모두 지우기", danger: true }))) return;
    try { await api.forgetCopilotMemory(false); toast("개인 기억을 삭제했습니다.", "ok"); memoryChanged(); loadDirectives(); load(); }
    catch (e: any) { toast(e.message || "삭제하지 못했습니다.", "err"); }
  };

  const tail = useFollowTail(logRef, msgs, scope, open && msgs.length > 0); // 대화 전에는 첫 제안부터 읽는다(맨 아래로 내리지 않는다)
  const [spoken, setSpoken] = useState(""); // 낭독기에는 시작 · 완료 · 실패만 한 번씩

  // ------------------------------------------------------------ 화면 동작
  const navigate = (a: { route?: string; project_id?: string; tab?: string; highlight_id?: string }) => {
    const r = a.route || "home";
    follow.current = (r === "project" ? a.project_id || GENERAL : GENERAL) === (projectId || GENERAL) ? null : scope;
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
  const sendAsCommand = async (q: string, pid = scope) => {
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
  // 4.2.0: 지금 화면 상태(from_state)를 함께 보내 화면 → 작업 전이를 학습한다
  // 4.3.0: 「열기」와 「실행 완료」를 나눈다. 실행 완료는 작업이 실제로 끝난 뒤에만 보낸다 (실패 · 취소는 따로)
  const sendFeedback = (item: NextActionItem, outcome: NextActionOutcome) => {
    const from_state = `${routeName}:${viewTab || "main"}`;
    api.nextActionFeedback({ impression_id: item.impression_id, suggestion_key: item.key, suggestion_type: item.type, outcome, project_id: item.project_id, from_state,
      commitment_id: item.commitment?.commitment_id }).catch(() => undefined);
  };
  const settle = (item: NextActionItem, outcome: NextActionOutcome) => {
    dismissedKeys.current.add(item.key);
    setItems((prev) => prev.filter((x) => x.key !== item.key));
    sendFeedback(item, outcome);
  };
  const answer = async (item: NextActionItem, option: string) => {
    const c = item.commitment;
    if (!c) return;
    let value: number | undefined;
    if (option.includes("입력")) {
      const raw = await askValue({ title: "확인된 수량을 적어 주세요", ok: "기록",
        field: { label: "수량", number: true, placeholder: "예: 120", problem: (v) => (/^\d+$/.test(v) ? "" : "0 이상의 정수로 적어 주세요.") } });
      if (raw === null) return;
      value = Number.parseInt(raw, 10);
    }
    setBusyKey(item.key);
    try {
      await api.answerCommitment({ project_id: item.project_id, commitment_id: c.commitment_id, action_key: c.action_key,
        state_version: c.state_version, option, ...(value === undefined ? {} : { value }) });
      dismissedKeys.current.add(item.key);
      setItems((prev) => prev.filter((x) => x.key !== item.key));
      toast("응답을 기록했습니다.", "ok");
      load();
    } catch (e: any) {
      toast(e.message || "응답을 기록하지 못했습니다.", "err");
    } finally {
      setBusyKey("");
    }
  };
  // 4.71.0 (ADR 072): 닫는 방법(이번만 · 내일 다시 · 이 종류)은 HideMenu 가 서버에 남긴다. 여기서는 화면에서만 뺀다
  const hidden = (item: NextActionItem) => {
    dismissedKeys.current.add(item.key);
    setItems((prev) => prev.filter((x) => x.key !== item.key));
  };
  const execute = async (item: NextActionItem) => {
    setBusyKey(item.key);
    // 실행형(run_command · synthesize_urgent)은 완료 후 executed, 화면 이동 · 초안 열기는 opened 만 기록한다
    const runs = item.action_kind === "run_command" || item.action_kind === "synthesize_urgent";
    sendFeedback(item, "opened");
    try {
      if (item.action_kind === "open_mail_draft") {
        const cm = item.payload?.context_type === "commitment";
        setMailInit({
          context_type: item.payload?.context_type || "general",
          context_id: String(item.payload?.context_id || ""),
          instruction: cm ? "" : String(item.payload?.instruction || item.title),
          ...(cm ? { project_id: String(item.payload?.project_id || item.project_id || ""),
            commitment_id: String(item.payload?.commitment_id || ""), action_key: String(item.payload?.action_key || ""),
            state_version: String(item.payload?.state_version || "") } : {}),
        });
      } else if (item.action_kind === "synthesize_urgent") {
        const tid = String(item.payload?.task_id || "");
        if (tid) {
          await api.synthesizeUrgentTask(tid);
          sendFeedback(item, "executed");
          toast("#긴급업무 1페이지 취합 요약을 생성했습니다.", "ok");
          onRefresh();
          load();
        }
      } else if (item.action_kind === "run_command") {
        const pid = String(item.payload?.project_id || item.project_id || "");
        const prompt = String(item.quick_prompt || item.payload?.prompt || "");
        if (pid && prompt) {
          await api.command(pid, prompt);
          sendFeedback(item, "executed");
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
        if (pid) navigate({ route: "project", project_id: pid, tab: item.payload?.tab, highlight_id: item.payload?.highlight_id }); // 권한 일이 있는 자리까지 연다
      } else if (item.action_kind === "open_route" && item.payload?.route) {
        navigate({ route: String(item.payload.route) });
      } else if (item.action_kind === "open_bottlenecks") {
        navigate({ route: "calendar" });
      } else if (item.action_kind === "answer_commitment") {
        setOpenedBy("click");
        setOpen(true); // 확인 질문은 패널의 선택지 버튼으로 답한다
      }
    } catch (e: any) {
      if (runs) sendFeedback(item, "failed");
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
    chatToFront();
    setPanelTab("chat"); // 문장을 넘겨받으면 대화 갈래로
    if (!openRef.current) setOpenedBy("click");
    setOpen(true);
    if (d.send && !sendingRef.current) { void sendRef.current(d.prompt); return; }
    fillRef.current(d.prompt);
  }), []);

  // 초안 채우기: 쓰던 글이 있으면 지우지 않고 다음 줄에 붙인다. 앞서 채운 문장을 고치지 않았으면 바꿔 넣는다
  const filled = useRef("");
  const fill = (p: string) => {
    setAskText((d) => (!d.trim() || d === filled.current ? p : `${d.trimEnd()}\n${p}`));
    filled.current = p;
    window.setTimeout(() => {
      const el = inputRef.current;
      if (!el) return;
      el.focus({ preventScroll: true });
      el.setSelectionRange(el.value.length, el.value.length);
    }, 30);
  };
  const fillRef = useRef(fill);
  fillRef.current = fill;

  // ------------------------------------------------------------ 대화 (SSE)
  const send = async (raw?: string) => {
    const q = (raw ?? askText).trim();
    if (!q || uploading) return;
    const at = scope; // 과제 · 처리 범위는 보낸 순간에 고정한다
    const ctrl = chat.begin(at);
    if (!ctrl) return;
    if (raw === undefined) setAskText("");
    setKeep(at === (projectId || GENERAL) ? null : at);
    tail.toEnd();
    setSpoken("응답을 기다리는 중");
    const history = msgs.filter((m) => m.text && !m.streaming && m.end !== "failed" && !m.recovery).slice(-8).map((m) => ({ role: m.role, content: m.text }));
    const uid = ++seq;
    const aid = ++seq;
    chat.append(at, [{ id: uid, role: "user", text: q }, { id: aid, role: "assistant", text: "", streaming: true, status: "", question: q, since: Date.now() }]);
    const pv = at ? currentProjectView(at) : { tab: "", stageId: "", selectedId: "" };
    // 4.88.0: 고른 대상은 보낸 순간의 것으로 묶는다. 고정했으면 고정할 때의 선택, 아니면 같은 과제 · 같은 탭의 현재 선택만
    const picked = pin && pin.scope === at ? pin.sel ?? (liveSel?.projectId === at ? liveSel : null)
      : liveSel && liveSel.projectId === at && liveSel.tab === pv.tab ? liveSel : null;
    const mode = axMode;
    if (!keepMode) setAxMode("auto"); // 수동 역할은 이번 요청만
    let gotAny = false;
    let gotAnswer = false;
    let ended: Msg["end"];
    const finish = (end: NonNullable<Msg["end"]>, error = "") => {
      ended = end;
      patch(aid, (m) => ({ ...m, streaming: false, status: "", end, error }));
      if (ctrl.signal.aborted && end !== "stopped") return;
      if (seenScope.current === at) setSpoken(end === "done" ? "답변 완료" : end === "failed" ? "답변 미완료" : "응답 수신을 중지했습니다");
      else if (end !== "stopped") chat.markUnread(at);
    };
    const onEvent = (e: CopilotEvent) => {
      gotAny = true;
      switch (e.event) {
        case "status":
          if (e.data.session_id) chat.sessions.current.set(at, e.data.session_id);
          patch(aid, (m) => ({ ...m, status: e.data.text }));
          break;
        case "role": {
          const ax = e.data;
          patch(aid, (m) => ({ ...m, ax }));
          break;
        }
        case "delta":
          gotAnswer ||= !!e.data.text.trim();
          patch(aid, (m) => ({ ...m, text: m.text + e.data.text, status: "" }));
          break;
        case "client_action":
          gotAnswer = true;
          if (e.data.type === "confirm_action") {
            const c = e.data;
            patch(aid, (m) => ({ ...m, confirms: [...(m.confirms || []), c] }));
          } else if (e.data.type === "clarify") {
            const c = e.data;
            patch(aid, (m) => ({ ...m, clarify: c }));
          } else if (seenScope.current === at) {
            runAction(e.data);
          } else { // 그사이 다른 화면으로 갔거나 닫았다: 하던 일을 끊지 않는다
            const c = e.data;
            patch(aid, (m) => ({ ...m, held: [...(m.held || []), c] }));
          }
          break;
        case "memory": {
          const news = e.data;
          patch(aid, (m) => ({ ...m, memory: news }));
          memoryChanged(); // 열려 있는 「내 기억」 목록도 새로 읽는다
          break;
        }
        case "background_job": {
          gotAnswer = true;
          const job = e.data;
          patch(aid, (m) => ({ ...m, jobs: [...(m.jobs || []), job] }));
          if (job.project_id && mobile) markAccepted(job.project_id);
          toast(`백그라운드 작업 시작: ${job.title}`, "ok");
          onRefresh();
          break;
        }
        case "error":
          finish("failed", e.data.message);
          break;
        case "done":
          if (e.data.session_id) chat.sessions.current.set(at, e.data.session_id);
          patch(aid, (m) => ({ ...m, sources: e.data.sources, followups: e.data.followups, ms: e.data.elapsed_ms, tier: e.data.tier, recovery: e.data.recovery, memories: e.data.memories,
            ax: e.data.ax ?? m.ax, review: e.data.review }));
          if (!ended) {
            if (gotAnswer) finish("done");
            else finish("failed", "답변 본문을 받지 못했습니다. 질문을 짧게 고쳐 다시 시도하세요.");
          }
          break;
      }
    };
    try {
      await api.copilotChat({
        message: q,
        session_id: chat.sessions.current.get(at),
        view_context: { route: at === (projectId || GENERAL) ? routeName : at ? "project" : "home", project_id: at || undefined, project_tab: pv.tab || undefined,
          active_stage_id: pv.stageId || undefined, selected_item_id: pv.selectedId || picked?.id || undefined,
          selection: picked ? { kind: picked.kind, id: picked.id, text: picked.text, label: picked.label, project_id: picked.projectId, tab: picked.tab } : undefined,
          pinned: pin?.scope === at && !!at ? true : undefined,
          here: pin?.scope === at ? { route: routeName, project_id: projectId || undefined, tab: viewTab || undefined } : undefined,
          role_mode: mode === "auto" ? undefined : mode },
        history,
      }, onEvent, ctrl.signal);
      if (!ended) finish("failed", "완료 신호 없이 연결이 끝났습니다."); // 받은 부분을 다 온 답처럼 보이지 않게
    } catch (err: any) {
      if (err?.name === "AbortError") {
        finish("stopped");
      } else if (!gotAny && err instanceof ApiError && (err.status === 404 || err.status === 405)) {
        // 구버전 서버: 종전 즉답 → 과제 지시 경로. 연결이 끊긴 경우는 이미 처리됐을 수 있어 저절로 다시 보내지 않는다
        await legacyAsk(q, aid);
        finish("done");
      } else {
        finish("failed", err?.message || "응답을 받지 못했습니다.");
      }
    } finally {
      chat.end(at, ctrl);
    }
  };

  const legacyAsk = async (q: string, aid: number, projectId = scope) => {
    try {
      const r = await api.quickAsk(q, projectId);
      if (r.route === "answer" && r.answer) {
        patch(aid, (m) => ({ ...m, text: r.answer || "", streaming: false, status: "", quick: true, ms: r.elapsed_ms }));
        return;
      }
    } catch {
      // 즉답 실패는 조용히 기존 지시 경로로 넘긴다
    }
    patch(aid, (m) => ({ ...m, status: "", text: "과제 AI 지시로 넘깁니다." }));
    await sendAsCommand(q);
  };

  sendRef.current = send;
  const stop = () => chat.stop(scope);
  const followup = (f: CopilotFollowup) => {
    if (f.action) { runAction(f.action); return; }
    if (f.prompt) fill(f.prompt); // 추천은 채우기만 한다. 보내기는 사용자가 누른다
  };

  const copy = async (text: string) => {
    const ok = await copyText(text);
    if (!ok) toast("복사하지 못했습니다. 답변을 직접 선택해 복사해 주세요.", "err");
    return ok;
  };
  // 서버 작업이 남아 있을 수 있을 때 확인하러 가는 곳: 그 과제의 실행 이력, 과제 밖이면 홈의 작업함
  const openWork = (m: Msg) => {
    const pid = m.jobs?.find((j) => j.project_id)?.project_id || scope;
    navigate(pid ? { route: "project", project_id: pid, tab: "flow" } : { route: "home" });
  };
  // 이 화면의 대화가 아닌 것을 보고 있거나, 방금 옮겨 와 앞 대화가 남아 있을 때
  const here = projectId || GENERAL;
  const other = scope !== here ? here
    : [...chat.unread, ...chat.running, ...(prevScope !== null && !msgs.length ? [prevScope] : [])].find((s) => s !== here && chat.has(s)) ?? null;

  // 4.88.0: 머리의 역할 · 대상 줄
  const lastAx = [...msgs].reverse().find((m) => m.role === "assistant" && m.ax)?.ax ?? null;
  const shownSel = liveSel && liveSel.projectId === scope && (scope !== here || liveSel.tab === viewTab) ? liveSel : null;
  const axWhere = scope ? `${scopeName(scope)}${scope === here && routeName === "project" && viewTab && TAB_LABEL[viewTab] ? ` › ${TAB_LABEL[viewTab]}` : ""}` : "전체 업무";
  const leftDraft = prevScope !== null && prevScope !== scope && chat.draftOf(prevScope).trim() ? prevScope : null;
  const topItem = items[0];
  const lastUser = [...msgs].reverse().find((m) => m.role === "user");

  // ------------------------------------------------------------ 화면
  const panelPos = mobile
    ? "fixed inset-x-0 bottom-0 z-modal rounded-t-2xl"
    : isDocked
      ? "fixed right-0 top-0 z-modal h-dvh w-[420px] rounded-none border-l"
      : drawer ? "fixed right-0 top-0 z-modal h-dvh w-[min(420px,100vw)] rounded-none border-l"
      : "w-[min(400px,calc(100vw-32px))] rounded-2xl";
  // 키보드가 올라와 보이는 높이가 줄어도 시트 머리와 입력 줄이 함께 들어온다
  const panelStyle = mobile ? { maxHeight: `${Math.min((vvh || 700) - 8, Math.max(320, Math.round((vvh || 700) * 0.86)))}px`, bottom: keyboardHeight } : undefined;

  const { mounted, state: presence } = usePresence(open, openedBy === "key" || isDocked ? 0 : mobile || drawer ? 500 : 140);
  const context = routeName === "project" && viewTab && TAB_LABEL[viewTab] ? TAB_LABEL[viewTab] : PAGE_LABEL[routeName] ?? "현재 화면";
  const panel = mounted && (
    <div
      ref={dialogRef}
      role="dialog"
      aria-modal={mobile || drawer ? true : undefined}
      aria-label="AX AI 코파일럿"
      style={panelStyle}
      data-state={presence} data-opened-by={openedBy} data-mode={mobile ? "sheet" : isDocked ? "dock" : drawer ? "drawer" : "card"}
      data-yield={yielded || undefined} inert={yielded || undefined}
      className={`copilot-panel glass-thick pointer-events-auto flex flex-col overflow-hidden border ${panelPos}`}
    >
      <div className="cop-head">
        <div>
          <OpticalAperture size={20} state="focus" className="shrink-0 text-accent-icon" />
          {/* 모바일은 제목으로 들어온다(열자마자 키보드가 화면을 덮지 않게). PC 는 입력창으로 */}
          <h2 className="text-t3 text-fg-strong outline-none" tabIndex={-1} data-autofocus={mobile ? "" : undefined} title={scopeName(scope)}>{scope ? scopeName(scope) : "AX 코파일럿"}</h2>
          {!mobile && (
            <button ref={dockBtn} type="button" onClick={toggleDock} aria-pressed={isDocked}
              title={isDocked ? "작은 카드로" : canDock ? "오른쪽에 고정" : "화면을 넓히면 고정할 수 있습니다"}
              className={`btn-quiet is-icon ${canDock ? "" : "opacity-50"}`} aria-label={isDocked ? "작은 카드로 보기" : canDock ? "오른쪽 패널로 고정" : "오른쪽 패널로 고정 · 화면을 넓히면 고정할 수 있습니다"}>
              {isDocked ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
            </button>
          )}
          <CloseButton onClick={() => setOpen(false)} label="코파일럿 닫기" title="닫기 (Esc)" className="" />
        </div>
        {!rollout.classic && <SegTabs label="오른쪽 패널" size="sm" grow value={tab} onChange={setPanelTab} className="mt-1.5"
          items={[{ id: "chat", label: "AX 코파일럿" },
            { id: "work", label: "내 작업", badge: workWord ? <span className="num text-fg-muted" aria-label={workWord}>{workWord}</span> : undefined }]} />}
        <div className={`cop-sub ${tab === "work" ? "hidden" : ""}`}>
          <span title={mobile ? "현재 화면을 보고 답합니다" : "현재 화면을 보고 답합니다 · Ctrl/⌘+K"}>{context}</span>
          {/* 4.2.0 상시 관심 지시. 설정에 가까운 일이라 대화 안이 아니라 머리에서 펼친다 (켜진 건수만) */}
          <button type="button" className="btn-quiet" onClick={() => setDirOpen((v) => !v)} aria-expanded={dirOpen} aria-controls="cop-directives">
            내 관심·지시사항{dirCount > 0 && <span className="num" aria-label={`${dirCount}건 켜짐`}>{dirCount}</span>}</button>
          {can("use_personal_llm") && (
            <button type="button" className="btn-quiet" onClick={() => { if (mobile) { setOpen(false); openAiConnection(); } else onGo({ page: "models" }); }}>연결 정보</button>
          )}
          {/* 4.93.0 (v1.2 16.3): 이 대화는 새로 고치면 사라진다. 본인이 고를 때만 개인방 하나로 보관한다 */}
          {chat.msgs.some((m) => m.role === "user") && (
            <button type="button" className="btn-quiet" data-copilot-keep disabled={keeping || sending} onClick={() => void keepChat()}>개인방에 보관</button>
          )}
        </div>
        {tab !== "work" && !rollout.classic && ( // 4.93.0: 이전 화면이면 화면별 AX 막대(5.0 단위 10)를 숨긴다
          <CopilotAxBar ax={lastAx} where={axWhere} sel={pin && pin.scope === scope ? pin.sel ?? shownSel : shownSel} pinned={!!pin}
            canPin={!!scope} mode={axMode} keepMode={keepMode} onMode={setAxMode} onKeepMode={setKeepMode}
            onPin={() => { if (pin) { setPin(null); setKeep(null); } else setPin({ scope, sel: shownSel }); }}
            onClearSel={() => { if (pin?.sel) setPin({ ...pin, sel: null }); else clearSelection(); }} />
        )}
      </div>
      {tab === "work" && (
        <MyWorkPanel projectId={projectId} nameOf={(pid) => nameOf(pid)} onOpen={onOpenProject} onOffice={() => { onGo({ page: "office" }); if (mobile || drawer) setOpen(false); }}
          sceneShown={sceneShown} mobile={mobile} toast={toast} afterOpen={mobile || drawer ? () => setOpen(false) : undefined}
          bounded={!mobile && !isDocked && !drawer} />
      )}
      {/* 4.80.0: 「내 작업」을 보는 동안에도 대화 · 초안 · 스크롤은 그대로 둔다(숨기기만) */}
      <div className={tab === "work" ? "hidden" : "contents"}>
      <Fold open={dirOpen} id="cop-directives" lazy>
        <div className="cop-dirs" data-copilot-directives>
          <p>「방수 칫솔 기구 건 우선 알려줘」처럼 적어 두면 관련 제안을 먼저 보여 드립니다. 대화에서 「앞으로 ~ 알려줘」라고 말해도 됩니다.</p>
          <form className="talk-new" onSubmit={(e) => { e.preventDefault(); void addDirective(); }}>
            <input className="input" value={dirText} maxLength={200} onChange={(e) => setDirText(e.target.value)} placeholder="늘 먼저 알고 싶은 일" aria-label="상시 관심 지시 추가" />
            <button className="btn-ghost" disabled={dirBusy || !dirText.trim()}>추가</button>
          </form>
          {dirLost && <LoadFail flush word={dirs.length ? STALE : "적어 둔 지시를 불러오지 못했습니다"} retry={loadDirectives}>{dirLost}</LoadFail>}
          {dirs.length > 0 && (
            <ul>
              {dirs.map((d) => (
                <li key={d.id}>
                  <button type="button" role="switch" aria-checked={d.active} aria-label={d.raw_text} className="switch" onClick={() => void toggleDirective(d)}><span className="switch-thumb" aria-hidden /></button>
                  <span data-off={!d.active || undefined}>{d.raw_text}</span>
                  {d.priority >= 2 && <small>우선</small>}
                  <button type="button" onClick={twice(d.id, () => removeDirective(d))} aria-label={armed === d.id ? "한 번 더 누르면 지웁니다" : "지시 삭제"}
                    className={`btn-quiet ${armed === d.id ? "is-armed" : "is-icon"}`}>{armed === d.id ? "한 번 더" : <Trash2 className="h-4 w-4" aria-hidden />}</button>
                </li>
              ))}
            </ul>
          )}
          <div className="cop-dirs-end">
            <label><input type="checkbox" checked={teaserOn} onChange={(e) => { setTeaserOn(e.target.checked); allowTeaser(e.target.checked); if (!e.target.checked) hideTeaser(); }} />먼저 말 거는 제안 표시</label>
            <button type="button" onClick={() => void forgetMemory()} className="btn-quiet">개인 기억 삭제</button>
          </div>
        </div>
      </Fold>
      {expired && (
        <div role="alert" className="cop-strip">
          <Word tone="warn" shape="warn">다시 로그인 필요</Word><span>로그인 시간이 끝나 답을 받을 수 없습니다.</span>
          <button type="button" className="btn-ghost" onClick={() => window.location.reload()}>다시 로그인</button>
        </div>
      )}

      {pin && pin.scope !== here && (
        <div className="cop-strip" data-copilot-pinned>
          <span className="truncate">현재 {scopeName(here)} 화면 · 질문 대상 {scopeName(pin.scope)}</span>
          <button type="button" className="btn-quiet" onClick={() => { setPin(null); setKeep(null); }}>고정 풀기</button>
        </div>
      )}
      {!pin && other === null && leftDraft !== null && (
        <div className="cop-strip">
          <span className="truncate">{scopeName(leftDraft)}에 쓰던 질문이 있습니다</span>
          <button type="button" className="btn-quiet" onClick={() => setKeep(leftDraft)}>이어 쓰기</button>
        </div>
      )}
      {!pin && other !== null && (
        <div className="cop-strip">
          <span className="truncate">{scope !== here ? `${scopeName(scope)} 대화를 보는 중` : `${scopeName(other)} 대화${chat.unread.includes(other) ? "에 새 답변" : chat.running.includes(other) ? "에서 답변을 받는 중" : ""}`}</span>
          <button type="button" className="btn-quiet" onClick={() => setKeep(other === here ? null : other)}>{scope !== here ? "이 화면 대화로" : "이어 보기"}</button>
        </div>
      )}
      <p className="sr-only" role="status">{spoken}</p>
      <div className="cop-body">
      <div ref={logRef} data-copilot-log className={`cop-log ${mobile || isDocked || drawer ? "" : "max-h-[54dvh]"}`}>
        {msgs.length === 0 && (
          <>
            <LensHello />
            {greeting && items.length > 0 && <h3 className="part-h">{greeting}</h3>}
            {items.length === 0 ? (
              offerLost ? <LoadFail flush word="제안을 불러오지 못했습니다" retry={load}>{offerLost}</LoadFail>
                : offerLost === null ? <SkeletonRows rows={2} cols={[4, 14]} />
                : <p className="cop-none">지금 화면에서 급하게 처리할 제안은 없습니다.</p>
            ) : (
              <ul className="cop-offers">
                {items.map((item) => {
                  const [tone, shape] = offerWord(item.badge, item.reason), [title, why] = offerText(item);
                  const wait = busyKey === item.key;
                  return (
                    <li key={item.key}>
                      {item.impression_id && <SeenMarker id={item.impression_id} />}
                      <div className="cop-offer-h">
                        <Word tone={tone} shape={shape}>{item.badge?.replace(/^#/, "") || "제안"}</Word>
                        {item.miss_probability != null && <small>기한을 넘길 가능성 <span className="num">{Math.round(100 * item.miss_probability)}%</span></small>}
                        <HideMenu item={item} onHidden={() => hidden(item)} onError={(m) => toast(m, "err")} />
                      </div>
                      <p>{title}{why && <small>{why}</small>}</p>
                      {(item.commitment?.personal?.applied || []).map((a) => (
                        <div key={a.id} className="cop-why" data-copilot-why>
                          <span title={a.text}>{a.effect === "overridden_by_deadline" ? "기한을 먼저 봤습니다" : "내 선호를 따랐습니다"} · {a.text}</span>
                          <button type="button" onClick={() => void pausePreference(a.id)} className="btn-quiet">일시정지</button>
                          <button type="button" onClick={() => void deletePreference(a.id)} className="btn-quiet">삭제</button>
                        </div>
                      ))}
                      <div className="cop-acts">
                        {item.commitment?.decision === "ask" ? item.commitment.options.map((opt) => (
                          <button key={opt} type="button" disabled={wait} onClick={() => void answer(item, opt)} className="btn-ghost">{opt}</button>
                        )) : (
                          <>
                            <button type="button" disabled={wait} onClick={() => execute(item)} className="btn-ghost">{wait ? "처리 중" : item.cta_label}<IconNext className="h-4 w-4" /></button>
                            {item.commitment && (
                              <>
                                <button type="button" onClick={() => settle(item, "already_done")} className="btn-quiet">이미 처리함</button>
                                <button type="button" onClick={() => settle(item, "later")} className="btn-quiet">나중에</button>
                                <button type="button" onClick={() => settle(item, "morning")} className="btn-quiet">오전에</button>
                              </>
                            )}
                          </>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
            <div className="cop-fill" role="group" aria-label="질문 예시">
              {(scope ? ["이 과제에서 지금 할 일 알려줘", "이 과제 관련 근거 자료 찾아줘"] : ["지연된 병목 알려줘", "이번 주 마감 정리해줘"]).map((q) => (
                <button key={q} type="button" onClick={() => fill(q)} className={FILL}>{q}</button>
              ))}
            </div>
          </>
        )}

        {msgs.map((m) => m.role === "user" ? (
          <p key={m.id} className="cop-mine rounded-xl rounded-br-sm bg-surface-sunken">{tie(m.text)}</p>
        ) : (
          <div key={m.id} className="cop-said" data-wait={(m.streaming && !m.text) || undefined}>
            {/* 움직이는 신호는 여기 하나: 기다리는 동안 렌즈가 답을 찾고, 첫 글자가 오면 작아져 한 번 닫혔다 열린 뒤 멈춘다 */}
            <LensSign waiting={!!m.streaming && !m.text} answered={!!m.text}>
              <OpticalAperture size={18} state={m.streaming ? "focus" : m.end === "done" ? "done" : "idle"} className="copilot-sign text-accent-icon" />
            </LensSign>
            <div>
              {m.ax && (m.ax.role !== "A" || m.ax.manual || m.ax.hold) && <p className="cop-role" data-copilot-role={m.ax.role}>{m.ax.label}{m.ax.scope_line ? ` · ${m.ax.scope_line}` : ""}</p>}
              {m.streaming && !m.text && <Waiting status={m.status} since={m.since ?? 0} />}
              {m.text && <div className="cop-text">{tie(m.text.trim()).split(/\n{2,}/).map((t, i, all) => <p key={i} className={m.streaming && i === all.length - 1 ? "copilot-caret" : undefined}>{t}</p>)}</div>}
              {m.streaming && m.text && m.status && <p className="cop-note">{m.status}</p>}
              {!m.streaming && m.review && <ReviewDetails r={m.review} />}
              {m.recovery && m.end === "done" && (
                <div className="cop-acts">
                  {["model_timeout", "model_busy", "model_empty", "model_error"].includes(m.recovery) && m.question && (
                    <button type="button" className="btn-ghost" disabled={sending} onClick={() => fill(m.question!)}>질문 고쳐 다시 보내기</button>
                  )}
                  {["no_team_key", "model_auth", "quick_limit", "daily_limit", "team_limit", "quick_off", "copilot_off"].includes(m.recovery) && (
                    <button type="button" className="btn-ghost" onClick={() => { if (mobile) { setOpen(false); openAiConnection(); } else onGo({ page: "models" }); }}>내 AI 연결 보기</button>
                  )}
                </div>
              )}
              {m.end === "failed" && (
                <div data-copilot-incomplete>
                  <p className="cop-note"><Word tone="danger" shape="stop">답변 미완료</Word>{m.error && ` ${m.error}`}</p>
                  <p className="cop-note">{m.jobs?.length ? "이 요청의 작업이 이미 시작됐습니다. 다시 보내면 한 번 더 실행될 수 있습니다." : "앞선 요청이 처리됐을 수 있으니 작업 상태를 먼저 확인하세요."}</p>
                  <div className="cop-acts">
                    <button type="button" className="btn-ghost" onClick={() => openWork(m)}>작업 상태 보기</button>
                    {m.question && <button type="button" className="btn-ghost" disabled={sending} onClick={() => void send(m.question)}>다시 시도</button>}
                  </div>
                </div>
              )}
              {m.end === "stopped" && (
                <div className="cop-acts" data-copilot-stopped><Word>응답 수신 중지</Word>
                  {!!m.jobs?.length && <button type="button" className="btn-quiet" onClick={() => openWork(m)}>작업 상태 보기</button>}</div>
              )}
              {!!m.held?.length && (
                <div className="cop-acts">
                  {m.held.map((a, i) => (
                    <button key={`held-${i}`} type="button" className="btn-ghost" onClick={() => runAction(a)}>
                      {a.type === "open_mail_draft" ? "메일 초안 열기" : a.type === "offer_command" ? "과제에 AI 지시로 보내기" : "안내한 화면 열기"}</button>
                  ))}
                </div>
              )}
              {/* 기록을 바꾸는 일은 여기서 확인해야 실행된다. 확인할 것이 하나면 그 단추가 이 대화의 주 단추다 */}
              {m.confirms?.map((c, i) => (
                <div key={i} className="cop-ask">
                  <p>{c.description || c.label}</p>
                  {c.state === "done" ? <span><Word tone="accent" shape="ok">완료됨</Word> {c.label}</span> : (
                    <button type="button" disabled={c.state === "busy"} onClick={() => confirm(m.id, i, c)} className={m.confirms?.length === 1 ? "btn-primary" : "btn-ghost"}>
                      <Check className="h-4 w-4" aria-hidden />{c.state === "busy" ? "처리 중" : `확인 후 ${c.label}`}</button>
                  )}
                </div>
              ))}
              {!m.streaming && m.memory && (
                <MemoryCard news={m.memory} here={scope} hereName={scope ? scopeName(scope) : ""} toast={toast}
                  onOpen={() => navigate({ route: "settings", highlight_id: "settings-memory" })} />
              )}
              {m.jobs?.map((j) => <JobRow key={j.job_id} j={j} onOpen={j.project_id ? () => navigate({ route: "project", project_id: j.project_id, tab: "flow" }) : undefined} />)}
              {!!m.sources?.length && (
                <ul className="cop-src" aria-label="근거와 관련 화면">
                  {m.sources.map((s, i) => (
                    <li key={i}>
                      {s.url
                        ? <a href={s.url} target="_blank" rel="noreferrer noopener"><span>{s.title || s.url}</span><IconOpen className="h-4 w-4" /></a>
                        : <button type="button" onClick={() => s.link && navigate(s.link)}><span>{s.title}</span><IconNext className="h-4 w-4" /></button>}
                    </li>
                  ))}
                </ul>
              )}
              {!m.streaming && !!m.clarify?.options.length && (
                <div className="cop-fill" role="group" aria-label={m.clarify.question || "선택지"} data-clarify>
                  {m.clarify.options.map((o, i) => (
                    <button key={i} type="button" disabled={sending} onClick={() => { void sendRef.current(o.prompt); }} className={`${FILL} border-accent-line/60 text-accent`}>{o.label}</button>
                  ))}
                </div>
              )}
              {!m.streaming && !!m.followups?.length && (
                <div className="cop-fill" role="group" aria-label="이어 물을 말">
                  {m.followups.map((f, i) => <button key={i} type="button" onClick={() => followup(f)} className={FILL}>{f.label}</button>)}
                </div>
              )}
              {!m.streaming && m.text && (
                <div className="cop-acts cop-end">
                  <ActionButton onAction={() => copy(m.text)} done="복사됨" icon={<IconCopy className="h-4 w-4" />} className="btn-quiet">복사</ActionButton>
                  {canRun && m.id === msgs[msgs.length - 1]?.id && lastUser && (
                    <button type="button" onClick={() => { const q = lastUser.text; void sendAsCommand(q); }} className="btn-quiet">과제에 AI 지시로 넘기기</button>
                  )}
                  {!!m.memories && <button type="button" className="btn-quiet" title="가르쳐 주신 작업 방식을 참고했습니다" onClick={() => navigate({ route: "settings", highlight_id: "settings-memory" })}>기억 {m.memories}건 참고</button>}
                  {(m.tier === "balanced" || m.quick) && <small>{m.quick ? `팀 공용 경량 모델${m.ms ? ` · ${(m.ms / 1000).toFixed(1)}초` : ""}` : "심층 분석 모델"}</small>}
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
      {tail.behind && <button type="button" onClick={tail.toEnd}
        className="btn-ghost absolute bottom-2 left-1/2 -translate-x-1/2"><ArrowDown className="h-4 w-4" aria-hidden />새 답변</button>}
      </div>

      <div className="cop-foot" style={mobile ? { paddingBottom: "max(0.75rem, env(safe-area-inset-bottom))" } : undefined}>
      {/* 글자를 치는 동안(휴대폰 키보드가 올라온 동안)에는 대화가 보이도록 접는다 */}
      {!(mobile && keyboardHeight > 0) && (projectId && can("view_artifacts") || mobile && canRun) && (
        <div className="cop-tools">
          {mobile && canRun && (
            <button type="button" className="btn-quiet is-sure" onClick={() => { setOpen(false); openMobileAiComposer(projectId || undefined); }}><IconAgent className="h-4 w-4" />{projectId ? "AI 지시" : "과제를 골라 AI 지시"}</button>
          )}
          {projectId && can("view_artifacts") && (
            <>
              <label className="btn-quiet relative cursor-pointer focus-within:ring-2" title="이 과제에 자료 공유" aria-disabled={uploading || sending || undefined}>
                <IconUpload className="h-4 w-4" />{uploading ? "자료 분석 중" : "자료 공유"}
                <input className="sr-only" disabled={uploading || sending} type="file" multiple
                  accept=".png,.jpg,.jpeg,.pdf,.pptx,.csv,.xlsx,.txt,.md,.docx"
                  onChange={e => { void attach(Array.from(e.target.files || [])); e.target.value = ""; }} />
              </label>
              <button type="button" className="btn-quiet" disabled={sending || uploading} onClick={() => fill("측정값 비교")}><IconCompare className="h-4 w-4" />측정값 비교</button>
            </>
          )}
        </div>
      )}
      {/* 4.21.0 Leica 스타일 AI 커맨드 바(동심원 8px 전송 키캡 + 1줄 정렬 + Zero-Shift 도광선) */}
      <div className="optical-bar flex items-center gap-1.5 p-1">
        <span className="ml-2 flex shrink-0 items-center" aria-hidden>
          <OpticalAperture size={18} strokeWidth={1.75} state={sending ? "thinking" : "idle"} className="text-accent-icon" />
        </span>
        <textarea
          ref={inputRef}
          rows={1}
          data-autofocus={mobile ? undefined : ""}
          className={`max-h-28 flex-1 resize-none bg-transparent px-2 py-2 text-sm leading-[1.45] text-fg-strong outline-none placeholder:text-fg-subtle ${mobile ? "min-h-[44px]" : "min-h-[36px]"}`}
          value={askText}
          onChange={(e) => setAskText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }}
          placeholder={scope ? "이 과제에 질문하기" : "무엇을 도울까요?"}
          aria-label="코파일럿에게 보낼 말"
        />
        {sending ? (
          <button type="button" onClick={stop} className={`btn-icon-metal ${mobile ? "h-[44px] w-[44px]" : "h-9 w-9"}`} aria-label="응답 중지">
            <Square aria-hidden className="h-3.5 w-3.5 fill-current" />
          </button>
        ) : (
          <button type="button" disabled={uploading || !askText.trim()} onClick={() => void send()}
            className={`optical-push flex shrink-0 items-center justify-center ${mobile ? "h-[44px] w-[44px]" : "h-9 w-9"}`} aria-label="보내기">
            <Send className="h-4 w-4" />
          </button>
        )}
      </div>
      </div>
      </div>
    </div>
  );

  return (
    <>
      {(mobile || drawer) && mounted && <div data-state={presence} data-opened-by={openedBy} className="copilot-scrim scrim fixed inset-0 z-scrim bg-scrim/[0.28]" onClick={() => setOpen(false)} aria-hidden="true" />}
      {(mobile || isDocked || drawer) && panel}
      {/* 4.19.0: 떠 있는 호출 단추는 PC 만. 모바일은 머리줄 「AI 비서」(MobileAppShell)가 같은 일을 한다 */}
      {!mobile && <div ref={floatRef} className="pointer-events-none fixed z-fab flex flex-col items-end gap-2.5 copilot-float">
        {!isDocked && !drawer && panel}

        {/* 접힌 상태: 1줄 말풍선 티저 + 오브 */}
        {!(open && (isDocked || drawer) && !yielded) && (
          <div className={`pointer-events-auto flex items-center gap-2 ${slot.inspectors ? "copilot-fab-aside" : ""}`}>
            {/* 4.2.0: 확신도 높은 개인 AI 제안만 말풍선 + [바로 실행]. 포커스를 가져가지 않고 7초 뒤 사라진다 */}
            {!open && teaser && topItem && (
              <div role="status" data-copilot-teaser onPointerEnter={holdTeaser} onPointerLeave={runTeaser} onFocus={holdTeaser} onBlur={runTeaser}
                className={`cop-teaser glass-thin transition-opacity duration-sheet motion-reduce:transition-none ${teaserFading ? "opacity-0" : "opacity-100"}`}>
                {topItem.impression_id && <SeenMarker id={topItem.impression_id} />}
                <button type="button" onClick={() => { hideTeaser(); setOpenedBy("click"); setOpen(true); }}>{teaserLine || topItem.speech || topItem.title}</button>
                <button type="button" disabled={busyKey === topItem.key} onClick={() => { const it = topItem; hideTeaser(); void execute(it); }} className="btn-ghost">
                  {topItem.cta_label || "제안 실행"}<IconNext className="h-4 w-4" />
                </button>
                <CloseButton onClick={hideTeaser} label="말풍선 닫기" className="" />
              </div>
            )}
            {/* 4.80.0: 패널을 닫아도 「내 작업」 진입점이 남는다. 볼 것이 있을 때만(내 답 필요 · 진행 중 · 새 결과) */}
            {workWord && !rollout.classic && !(open && tab === "work" && !yielded) && (
              <button type="button" data-my-work-open onClick={() => { hideTeaser(); setPanelTab("work"); chatToFront(); setOpenedBy("click"); setOpen(true); }}
                aria-label={named("내 작업 열기", workWord)}
                className="glass press flex h-10 items-center gap-1.5 rounded-full border border-line px-3 text-t5 font-semibold text-fg-strong">
                내 작업<span className={`num ${work.needMe ? "text-accent" : "text-fg-muted"}`}>{workWord}</span>
              </button>
            )}
            <button type="button" ref={launchRef} data-copilot-open data-attention={needsAttention || undefined} data-compact={compact || undefined} onPointerMove={eyeFollow} onPointerLeave={eyeRest} onClick={() => { hideTeaser(); setOpenedBy("click"); if (yielded) { chatToFront(); setPanelTab("chat"); } else if (open && tab === "work") setPanelTab("chat"); else { chatToFront(); setPanelTab("chat"); setOpen((v) => !v); } }}
              aria-label={named("AX 코파일럿 열기 (Ctrl/⌘+K)", badgeCount > 0 && `제안 ${badgeCount}건`, answers > 0 && `새 답변 ${answers}건`)} aria-expanded={open && !yielded}
              className="glass optical-orb copilot-launch press group relative flex items-center justify-center gap-2 rounded-full border border-line px-3 text-accent-strong xl:px-4">
              {/* 4.50.0: 마우스를 올리면 조리개가 손끝 쪽으로 최대 3px 다가간다(장식. 정밀 포인터에서만, 움직임 줄이기면 그대로) */}
              <span className="cop-eye" aria-hidden><OpticalAperture size={27} state={anySending ? "thinking" : open ? "focus" : "idle"} /></span>
              <span className="cop-launch-name hidden text-t4 font-semibold xl:inline" aria-hidden="true">AX 코파일럿</span>
              {answers > 0 && <span className="led absolute bottom-0.5 right-0.5" data-tone="ok" title="새 답변" aria-hidden />}
              {badgeCount > 0 && <span className="corner-n num" data-n={badgeCount} aria-hidden />}
            </button>
          </div>
        )}
      </div>}

      <MailDraftModal open={mailInit !== null} init={mailInit} onClose={() => setMailInit(null)} toast={toast} />
    </>
  );
}

/** 대화에서 맡긴 작업 한 줄. 지금 상태는 작업함과 같은 저장소에서 읽는다. 빛은 실제로 도는 동안에만 지나간다 */
function JobRow({ j, onOpen }: { j: CopilotJob; onOpen?: () => void }) {
  const live = useBgJobs().find((x) => x.job_id === j.job_id);
  const st = live?.status ?? "running";
  return (
    <button type="button" className="cop-job" disabled={!onOpen} onClick={onOpen}>
      {st === "done" ? <ResultArt art={artOfKind(live?.kind)} arrive={justArrived(j.job_id)} className="fx-row" /> : <EngineGlyph size={28} />}
      <span><b>{j.title}</b>{live?.message && st !== "running" && <small>{resultLine(live)}</small>}</span>
      {live ? (() => { const w = jobWord(live); return <Word tone={w.tone} shape={w.shape}>{w.text}</Word>; })() : <Word tone="run" shape="run">진행 중</Word>}
      {onOpen && <IconNext className="h-4 w-4" />}
      {st === "running" && <span className="light-sweep absolute inset-x-0 bottom-0" data-source={live?.source === "personal" ? "personal" : "engine"} data-state="run" aria-hidden />}
    </button>
  );
}

/** 첫 글자 전까지의 한 줄. 진행률을 지어내지 않고, 10초가 넘으면 기다리는 중임을 알린다 */
function Waiting({ status, since }: { status?: string; since: number }) {
  const [long, setLong] = useState(false);
  useEffect(() => {
    const t = window.setTimeout(() => setLong(true), Math.max(0, since + 10_000 - Date.now()));
    return () => window.clearTimeout(t);
  }, [since]);
  return <p className="cop-text text-fg-muted" data-copilot-waiting>{long ? `아직 응답을 기다리는 중입니다${status ? ` · ${status}` : ""}` : status || "응답 기다리는 중"}</p>;
}

function SeenMarker({id}: {id:string}) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const card = ref.current?.parentElement;
    if (card) return observeSuggestion(card, () => { void api.copilotSeen(id).catch(() => {}); });
  }, [id]);
  return <span ref={ref} hidden />;
}
