// Platform 1.12.0 · 「어떤 AI가 돌고 있는가」를 모양으로 구분한다 (docs/UI_MOTION.md 8장)
//  - AX 코어 엔진(서버의 전문 에이전트들): 청록 중심 + 궤도를 도는 점 3개. 점 하나는 지금 일하는 에이전트 색.
//      "여러 전문가가 한 과제를 돌아가며 다룬다"는 뜻. 서버에서 돈다.
//  - 내 AI(내 PC의 GPT · Claude 구독): 왼쪽 PC 모양 → 점선 → 오른쪽 점. 신호 점이 PC에서 대시보드로 건너온다.
//      "내 PC가 일하고 결과를 보내 준다"는 뜻. 보라색.
//      승인 대기는 PC 모양이 호박색으로 천천히 깜빡인다 → 사람이 PC에서 눌러야 한다는 신호.
//  색은 보조이고 모양이 먼저다(색약 · 흑백에서도 구분). prefers-reduced-motion 이면 움직이지 않고 모양만 남는다.
//  가짜 진행률은 쓰지 않는다. 글로 보이는 내용은 모두 서버가 보낸 실제 단계다.
import type { ReactNode } from "react";
import type { Project } from "../api/client";
import { PROVIDER_NAME, personalFor, useAiActivity, type PersonalAct, type PersonalState } from "../lib/aiActivity";
import { ProviderMark } from "./ProviderMark";
import { ProjectMark } from "./Glyphs";

// 4.12.3: 색은 테마 변수(밝은 · 어두운 판이 같은 이름). 글자에는 _INK(아이콘 색은 흰 바탕 3:1 미만일 수 있다)
export const ENGINE_COLOR = "rgb(var(--c-accent-icon))";
export const ENGINE_INK = "rgb(var(--c-accent))";
export const PERSONAL_COLOR = "rgb(var(--c-personal-icon))";
export const PERSONAL_INK = "rgb(var(--c-personal))";
export const WAIT_COLOR = "rgb(var(--c-warn-icon))";
export const FAIL_COLOR = "rgb(var(--c-danger-icon))";

/** AX 코어 엔진 표시 — 중심 + 궤도 점 3개 */
export function EngineGlyph({ size = 20, active = true, agentColor = "", title }: {
  size?: number; active?: boolean; agentColor?: string; title?: string;
}) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className={`ai-glyph shrink-0 ${active ? "is-on" : "is-off"}`}
      role={title ? "img" : undefined} aria-hidden={title ? undefined : true} aria-label={title}>
      {title && <title>{title}</title>}
      <circle cx="12" cy="12" r="8.5" fill="none" stroke={ENGINE_COLOR} strokeOpacity="0.32" strokeWidth="1" />
      <circle className="eg-core" cx="12" cy="12" r="3.4" fill={ENGINE_COLOR} />
      <g className="eg-orbit">
        <circle cx="12" cy="3.5" r="2" fill={agentColor || ENGINE_COLOR} />
        <circle cx="19.36" cy="16.25" r="1.5" fill={ENGINE_COLOR} fillOpacity="0.75" />
        <circle cx="4.64" cy="16.25" r="1.5" fill={ENGINE_COLOR} fillOpacity="0.5" />
      </g>
    </svg>
  );
}

/** 내 AI 표시 — PC → 신호 → 대시보드 */
export function PersonalGlyph({ size = 20, state = "running", title }: { size?: number; state?: PersonalState | "idle"; title?: string }) {
  const pc = state === "approval" || state === "queued" ? WAIT_COLOR : state === "failed" ? FAIL_COLOR : PERSONAL_COLOR;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className={`ai-glyph shrink-0 pg-${state}`}
      role={title ? "img" : undefined} aria-hidden={title ? undefined : true} aria-label={title}>
      {title && <title>{title}</title>}
      <g className="pg-pc" stroke={pc} fill="none" strokeWidth="1.5" strokeLinecap="round">
        <rect x="1.75" y="6" width="9" height="7" rx="1" />
        <path d="M6.25 13v3M3.75 17h5" />
      </g>
      <path d="M12.5 9.5H18" stroke={PERSONAL_COLOR} strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="1.6 1.6" />
      <circle className="pg-packet" cx="12.5" cy="9.5" r="1.5" fill={PERSONAL_COLOR} />
      <circle className="pg-dest" cx="20.5" cy="9.5" r="2.4" fill={state === "done" ? PERSONAL_COLOR : "none"}
        stroke={PERSONAL_COLOR} strokeWidth="1.3" />
    </svg>
  );
}

export function providerName(p: string) { return PROVIDER_NAME[p] || "개인 AI"; }

/** 내 AI 단계 → 사람이 읽는 한 줄 */
export function personalLine(a: PersonalAct): string {
  // 1.23.0: 기기(PC) 이름은 드러내지 않는다 — 제공자 이름만
  const who = providerName(a.provider);
  if (a.state === "queued") return "켜진 내 기기를 기다리는 중 · 기기가 켜지면 이어서 처리";
  if (a.state === "team") return "팀 엔진으로 넘겨 처리";
  if (a.state === "approval") return "요청 전달 중 · Connect 확인 필요";
  if (a.state === "running") return `${who}에서 작성 중`;
  if (a.state === "done") return `${who} 작성 완료 · 화면에 반영`;
  return `${who} 실행이 끝나지 않았습니다`;
}

/** 과제 목록의 표시: 내 AI가 돌면 내 AI 모양, 엔진이 돌면 엔진 모양, 아니면 기존 상태 표시 */
export function ProjectAiMark({ p, hollow = false }: { p: Project; hollow?: boolean }) {
  const snap = useAiActivity();
  const mine = personalFor(snap, p.project_id);
  if (mine) return <PersonalGlyph size={14} state={mine.state} title={personalLine(mine)} />;
  if (p.busy) {
    const eng = snap.engine.find((a) => a.project_id === p.project_id);
    return <EngineGlyph size={14} agentColor={eng?.color} title={eng?.agent ? `AX 코어 엔진 · ${eng.agent} 작업 중` : "AX 코어 엔진 실행 중"} />;
  }
  return <ProjectMark signal={p.signal} busy={false} hollow={hollow} />;
}

function Lane({ glyph, label, color, line, tone = "", hint, onClick }: {
  glyph: ReactNode; label: string; color: string; line: string; tone?: string; hint?: string; onClick?: () => void;
}) {
  return (
    <button onClick={onClick} disabled={!onClick} title={hint} aria-label={hint ? `${label} · ${line} · ${hint}` : undefined}
      className="ai-lane flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-left hover:bg-surface disabled:hover:bg-transparent">
      {glyph}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-xs font-semibold" style={{ color }}>{label}</span>
        <span className={`block truncate text-xs ${tone || "text-fg-muted"}`}>{line}</span>
      </span>
    </button>
  );
}

/** 사이드바 「지금 일하는 AI」 — 무언가 돌 때만 나타난다 (데스크톱) */
export function AiDock({ open, office }: { open: (projectId: string) => void; office?: () => void }) {
  const snap = useAiActivity();
  const { engine, personal } = snap;
  if (!engine.length && !personal.length) return null;
  const e0 = engine[0];
  const p0 = personal[personal.length - 1];
  return (
    <div className="ai-dock border-t border-line px-2 py-2" role="status" aria-live="polite" aria-label="지금 일하는 AI">
      {e0 && (
        <Lane glyph={<EngineGlyph size={22} agentColor={e0.color} />} color={ENGINE_COLOR}
          label={`AX 코어 엔진${engine.length > 1 ? ` · 과제 ${engine.length}개` : ""}`}
          line={`${e0.agent ? `${e0.agent} 담당 · ` : ""}${e0.name || "과제"}`}
          hint="라이브 오피스에서 보기" onClick={office ?? (() => open(e0.project_id))} />
      )}
      {p0 && (
        <Lane glyph={<span className="inline-flex items-center gap-1"><PersonalGlyph size={22} state={p0.state} /><ProviderMark provider={p0.provider} size={16} /></span>} color={PERSONAL_COLOR}
          label={`내 AI · ${providerName(p0.provider)}`} line={personalLine(p0)}
          tone={p0.state === "approval" || p0.state === "queued" ? "text-warn" : p0.state === "failed" ? "text-danger" : ""}
          onClick={p0.project_id ? () => open(p0.project_id) : undefined} />
      )}
    </div>
  );
}

/** 모바일 상단 헤더의 작은 표시 — 모양만, 누르면 그 과제로 */
export function AiHeaderChip({ open }: { open: (projectId: string) => void }) {
  const { engine, personal } = useAiActivity();
  const p0 = personal[personal.length - 1];
  const e0 = engine[0];
  if (!p0 && !e0) return null;
  const label = [e0 ? "AX 코어 엔진 실행 중" : "", p0 ? `내 AI: ${personalLine(p0)}` : ""].filter(Boolean).join(", ");
  const target = p0?.project_id || e0?.project_id || "";
  return (
    <button className="ai-chip touch-icon flex items-center gap-1" aria-label={label} title={label}
      onClick={target ? () => open(target) : undefined}>
      {e0 && <EngineGlyph size={20} agentColor={e0.color} />}
      {p0 && <PersonalGlyph size={20} state={p0.state} />}
    </button>
  );
}
