// Platform 1.16.0 휴대폰에서 AI에게 여러 줄로 지시하는 시트 (머리줄 「AI 비서」의 「AI 지시」가 연다)
//  - useVisualViewport() 로 가상 키보드 높이를 좇아 보내기 단추가 키보드 바로 위에 붙는다(MobileBottomSheet keyboardDock)
//  - 16px 글자 칸(iOS 자동 확대 방지), 보내지 못해도 쓴 글은 남는다
// 4.30.0 (ADR 050): 순서를 「어느 과제에 → 무엇을 → 보내기」 하나로 줄였다.
//  - 과제는 썸네일과 온전한 이름 한 줄로 보이고, 누르면 휴대폰의 고르기 목록이 열린다. 옆으로 밀어 찾던 알약 줄은 이름이 잘려 뺐다
//  - 틀은 다른 시트와 같은 MobileBottomSheet 다. 초점이 안으로 들어갔다가 연 단추로 돌아온다
import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Send } from "lucide-react";
import { IconCalendar, IconCamera, IconCircuit, IconDigest, IconIdea, IconNewProject, IconResearch, IconRisk, IconSlides, type AxIconType } from "./icons/AxIcons";
import { ProjectThumb } from "./ProjectThumb";
import MobileBottomSheet from "./MobileBottomSheet";
import { SegChoice } from "./SegTabs";
import { Word } from "./ui";
import { api, type Perm, type Project } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { markAccepted } from "../lib/aiActivity";
import { sentence } from "../lib/dialogText";
import { projectStatus, statusMeta } from "../lib/homeSignals";
import { useVisualViewport } from "../hooks/useVisualViewport";

const OPEN_EVENT = "rdax:open-mobile-ai";
const NEW = "__new";
const MAX = 3000;

export interface MobileAiTriggerDetail {
  projectId?: string;
  prompt?: string;
}

/** 어느 모바일 화면에서나 1탭으로 AI 컴포저 시트를 여는 전역 헬퍼 */
export function openMobileAiComposer(projectId?: string, prompt?: string) {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<MobileAiTriggerDetail>(OPEN_EVENT, { detail: { projectId, prompt } }));
}

/** 누르면 글자 칸에 들어가는 예시. 보내지는 않는다 */
const PROMPT_CHIPS: { label: string; text: string; icon: AxIconType }[] = [
  { icon: IconDigest, label: "3줄 현황 요약", text: "현재 진행 단계, 핵심 리스크, 다음 액션을 3줄로 요약해줘." },
  { icon: IconCircuit, label: "회로·설계 대안", text: "현재 설계의 병목 포인트를 점검하고 현실적인 토폴로지·구현 대안 2가지를 비교해줘." },
  { icon: IconSlides, label: "PPT 보완", text: "결과 PPT에서 핵심 수치 근거와 실험 검증 계획 슬라이드를 보완해줘." },
  { icon: IconResearch, label: "논문·특허 보강", text: "최신 논문과 특허 기준으로 기술 타당성 근거를 추가로 조사해 정리해줘." },
  { icon: IconIdea, label: "아이디어 구체화", text: "지금까지 쌓인 의견과 자료를 바탕으로 핵심 목적·산출물·구현안을 정리해줘." },
];

export type QuickToolAction = "photo" | "bottleneck" | "idea" | "milestone";
const TOOLS: { id: QuickToolAction; label: string; icon: AxIconType; perm?: Perm }[] = [
  { id: "photo", label: "실험 사진", icon: IconCamera },
  { id: "bottleneck", label: "병목 보고", icon: IconRisk, perm: "report_bottlenecks" },
  { id: "idea", label: "아이디어 메모", icon: IconIdea },
  { id: "milestone", label: "일정 추가", icon: IconCalendar, perm: "manage_milestones_meetings" },
];

const nameOf = (p: Project) => p.project_name || "제목 미정 과제";
const buzz = (ms: number | number[]) => { try { navigator.vibrate?.(ms); } catch { /* 지원 안 함 */ } };

/** 고른 과제의 지금 상태 한 줄. 지시를 보내기 전에 알아야 할 것만 적는다 */
function TargetNote({ p }: { p: Project | null }) {
  if (!p) return <small>첫 지시로 과제를 새로 만듭니다</small>;
  const s = statusMeta(projectStatus(p));
  if (s.key === "running") return <small><Word tone={s.tone} shape={s.shape}>{s.label}</Word> 끝난 뒤에 보낼 수 있습니다</small>;
  if (p.lifecycle_stage === "IDEA") return <small>아이디어방</small>;
  return <small>{s.key === "ok" ? p.phase_label : <Word tone={s.tone} shape={s.shape}>{s.label}</Word>}</small>;
}

export default function MobileAiCommandSheet({ open, onClose, projects, initialProjectId = "", initialPrompt = "", toast, onSent, onQuickTool }: {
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
  const { can } = useAuth();
  const { keyboardHeight } = useVisualViewport(open);
  const [targetId, setTargetId] = useState<string>(initialProjectId || NEW);
  const [ideaAction, setIdeaAction] = useState<"note" | "draft">("note");
  const [prompt, setPrompt] = useState(initialPrompt);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);

  // 최근에 바뀐 과제가 위로 온다
  const { active, ideas } = useMemo(() => {
    const alive = projects.filter((p) => p.lifecycle_stage !== "ARCHIVED").sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || ""));
    return { active: alive.filter((p) => p.lifecycle_stage !== "IDEA"), ideas: alive.filter((p) => p.lifecycle_stage === "IDEA") };
  }, [projects]);
  const target = [...active, ...ideas].find((p) => p.project_id === targetId) ?? null;
  const isNew = targetId === NEW;
  const isIdea = target?.lifecycle_stage === "IDEA";

  // 열릴 때 부른 화면의 과제와 글을 받는다
  useEffect(() => {
    if (!open) return;
    setErrorMsg("");
    if (initialProjectId) setTargetId(initialProjectId);
    else if (isNew && active.length + ideas.length) setTargetId((active[0] ?? ideas[0]).project_id);
    if (initialPrompt) setPrompt(initialPrompt);
  }, [open, initialProjectId, initialPrompt]); // eslint-disable-line react-hooks/exhaustive-deps

  // 쓰는 만큼 자란다 (세 줄 ~ 184px)
  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.max(96, Math.min(184, el.scrollHeight))}px`;
  }, [prompt, open]);

  const applyChip = (text: string) => {
    buzz(6);
    setPrompt((prev) => (prev.trim() ? `${prev.trim()}\n${text}` : text));
    requestAnimationFrame(() => area.current?.focus());
  };

  const submit = async () => {
    const body = prompt.trim();
    if (!body || busy) return;
    setBusy(true);
    setErrorMsg("");
    try {
      let openPid = targetId;
      let aiStarted = true; // 1.24.0: AI 가 실제로 일을 시작하는 전송이면 바로 「접수」 표시
      if (isNew) {
        openPid = `web_${Date.now().toString(36)}`;
        await api.command(openPid, body);
        toast("새 과제를 열고 지시를 접수했습니다.", "ok");
      } else if (isIdea && ideaAction === "draft") {
        await api.ideaDraft(targetId, body);
        toast("제안서 초안 수정을 접수했습니다.", "ok");
      } else if (isIdea) {
        const r = await api.addIdeaNote(targetId, { text: body, files: [] });
        aiStarted = !!r.digesting;
        toast(r.digesting ? "의견을 올렸습니다. 내 AI가 정리합니다." : "아이디어방에 의견을 올렸습니다.", "ok");
      } else {
        await api.command(targetId, body);
        toast(`「${target ? nameOf(target) : "과제"}」 지시를 접수했습니다. 진행 단계는 오늘 화면에서 볼 수 있습니다.`, "ok");
      }
      if (aiStarted && openPid) markAccepted(openPid);
      buzz([10, 28, 10]);
      setPrompt("");
      onClose();
      onSent(openPid, isNew);
    } catch (e: any) {
      setErrorMsg(sentence(e?.message || "서버에 닿지 못했습니다"));
    } finally {
      setBusy(false);
    }
  };

  const run = isNew ? "새 과제로 지시 보내기" : !isIdea ? "AI 지시 보내기" : ideaAction === "draft" ? "수정 요청 보내기" : "의견 올리기";
  const tools = TOOLS.filter((t) => !t.perm || can(t.perm));

  return (
    <MobileBottomSheet open={open} onClose={onClose} title="AI 지시" keyboardDock locked={busy} fallback="[data-copilot-open]"
      footer={<div className="win-f"><button type="button" className="btn-primary" disabled={busy || !prompt.trim()} onClick={submit}>
        <Send className="h-4 w-4" aria-hidden />{busy ? "보내는 중…" : errorMsg ? "다시 보내기" : run}</button></div>}>
      <div className="cmd">
        <label className="cmd-to">
          {target ? <ProjectThumb id={target.project_id} size={40} /> : <span className="cmd-new" aria-hidden><IconNewProject size={20} /></span>}
          <span><b>{isNew ? "새 과제" : target ? nameOf(target) : "과제를 고르세요"}</b><TargetNote p={target} /></span>
          <ChevronDown className="h-5 w-5" aria-hidden />
          <select aria-label="지시할 과제" value={targetId} disabled={busy} onChange={(e) => { setTargetId(e.target.value); setErrorMsg(""); }}>
            <option value={NEW}>새 과제로 시작</option>
            {active.length > 0 && <optgroup label="정식 과제">{active.map((p) => <option key={p.project_id} value={p.project_id}>{nameOf(p)}</option>)}</optgroup>}
            {ideas.length > 0 && <optgroup label="아이디어방">{ideas.map((p) => <option key={p.project_id} value={p.project_id}>{nameOf(p)}</option>)}</optgroup>}
          </select>
        </label>

        {isIdea && <SegChoice label="아이디어방에 할 일" grow value={ideaAction} onChange={setIdeaAction}
          items={[{ id: "note", label: "의견 올리기" }, { id: "draft", label: "제안서 고치기" }]} />}

        <div className="light-edge ask-box" data-state={busy ? "responding" : undefined}>
          <textarea ref={area} value={prompt} onChange={(e) => setPrompt(e.target.value)} rows={3} maxLength={MAX} readOnly={busy}
            aria-label={isIdea ? "아이디어방에 보낼 글" : "AI 지시 내용"} className="text-[16px]"
            placeholder={isNew ? "새로 검토할 주제나 요청\n예: 핸드헬드 RF 기기의 배터리 구동 전력 회로를 비교해줘"
              : isIdea ? (ideaAction === "draft" ? "제안서에서 고칠 곳과 방향" : "떠오른 의견이나 참고할 내용")
                : "이 과제에서 AI가 할 일\n예: GaN 증폭기 변경안으로 회로 블록도를 고쳐줘"} />
          <div className="ask-box-end">
            <span className="num">{prompt.length.toLocaleString("ko-KR")} / {MAX.toLocaleString("ko-KR")}</span>
            {prompt.length > 0 && !busy && <button type="button" className="btn-quiet" onClick={() => { setPrompt(""); area.current?.focus(); }}>지우기</button>}
          </div>
        </div>

        {errorMsg && <p role="alert" className="cmd-fail"><Word tone="danger" shape="stop">보내지 못했습니다</Word><span>{errorMsg} 쓴 글은 그대로 있습니다.</span></p>}

        {!isIdea && (
          <div className="cop-fill" role="group" aria-label="지시 예시">
            {PROMPT_CHIPS.map((c) => (
              <button key={c.label} type="button" disabled={busy} onClick={() => applyChip(c.text)} className="chip press min-h-[44px] text-fg-secondary">
                <c.icon className="h-4 w-4" aria-hidden />{c.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* 키보드가 올라오면 접는다. AI를 거치지 않고 바로 남기는 네 가지 */}
      {keyboardHeight === 0 && onQuickTool && tools.length > 0 && (
        <section className="cmd-tools" aria-labelledby="cmd-tools">
          <h3 id="cmd-tools">AI 없이 바로 남기기</h3>
          <div>
            {tools.map(({ id, label, icon: Icon }) => (
              <button key={id} type="button" disabled={busy} onClick={() => { onClose(); onQuickTool(id); }}><Icon size={20} aria-hidden />{label}</button>
            ))}
          </div>
        </section>
      )}
    </MobileBottomSheet>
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
