import type { ReactNode } from "react";
import { X } from "lucide-react";
import { EMPTY_ART, type EmptyArtKind } from "./EmptyArt";
import type { NodeStatus, Signal } from "../api/client";
import { dday } from "../lib/dates";
import { StatusMark, type MarkShape } from "./Glyphs";

/** 상태 색은 data-tone 한 이름으로 고른다(9.3). 클래스 문자열은 지금 모양을 위한 것 */
export type Tone = "ok" | "run" | "warn" | "danger" | "personal" | "neutral";

export const SIGNAL_META: Record<Signal, { label: string; dot: string; text: string; ring: string; shape: MarkShape; mark: string; tone: Tone }> = {
  ok: { label: "정상", dot: "bg-ok-led", text: "text-fg-secondary", ring: "", shape: "ok", mark: "text-ok-icon", tone: "ok" },
  review_rejected: { label: "보완 필요", dot: "bg-warn-led", text: "text-warn/90", ring: "", shape: "warn", mark: "text-warn-icon", tone: "warn" },
  gate_waiting: { label: "팀장 승인 대기", dot: "bg-danger-led", text: "text-danger/90", ring: "", shape: "stop", mark: "text-danger-icon", tone: "danger" },
};

/** v0.7: 알약 배지 대신 점 + 텍스트 (Anti-Slop) */
export function SignalBadge({ signal }: { signal: Signal }) {
  const m = SIGNAL_META[signal] ?? SIGNAL_META.ok;
  return (
    <span data-tone={m.tone} className={`status-mark inline-flex items-center gap-1.5 text-xs ${m.text}`}>
      <StatusMark shape={m.shape} className={m.mark} />
      {m.label}
    </span>
  );
}

/** 「3일 전 만듦 · 아직 사용 안 함」처럼 조각을 가운뎃점으로 잇는다. 좁은 화면에서 줄이 바뀌어도 조각 안에서는 끊기지 않는다 */
export function Dots({ items }: { items: (ReactNode | false | null | undefined)[] }) {
  return <span className="dots">{items.filter(Boolean).map((it, i) => <span key={i}>{it}</span>)}</span>;
}

/** 창 · 시트 · 패널 · 제안을 닫는 단추. 어디서나 같은 자리(머리 오른쪽 끝) · 같은 크기 · 같은 반응이다. focus: 창이 열릴 때 첫 초점 */
export function CloseButton({ onClick, label = "닫기", title, disabled, focus = false, className = "ml-auto" }: {
  onClick: () => void; label?: string; title?: string; disabled?: boolean; focus?: boolean; className?: string;
}) {
  return <button type="button" className={`btn-quiet is-icon close-x ${className}`} onClick={onClick} aria-label={label} title={title} disabled={disabled} data-autofocus={focus ? "" : undefined}><X className="h-4 w-4" aria-hidden /></button>;
}

/** 4.30.0 상태 글자: 한 상태에 표시는 하나(모양 + 글자)뿐이다. 바탕 · 테두리 없이, 살펴야 할 상태에만 색이 붙는다 */
export type WordTone = "muted" | "neutral" | "accent" | "run" | "warn" | "danger" | "lead";
export function Word({ tone = "muted", shape, children, className = "" }: { tone?: WordTone; shape?: MarkShape; children: ReactNode; className?: string }) {
  return <span className={`word ${className}`} data-tone={tone}>{shape && <StatusMark shape={shape} />}{children}</span>;
}

/** 남은 날 「D-3」 · 「오늘 마감」 · 「2일 지남」. 색은 오늘(호박)과 지난 기한(빨강)에만 */
export function DueWord({ due, className = "" }: { due: string; className?: string }) {
  const d = dday(due);
  return d ? <Word tone={d.n < 0 ? "danger" : d.n === 0 ? "warn" : "muted"} className={`num ${className}`}>{d.label}</Word> : null;
}

export const STATUS_META: Record<NodeStatus, { label: string; cls: string; tone: Tone }> = {
  idle: { label: "대기 전", cls: "border-line-strong bg-surface/90 text-fg-muted", tone: "neutral" },
  queued: { label: "대기", cls: "border-line-strong bg-surface text-fg-secondary", tone: "neutral" },
  running: { label: "실행 중", cls: "border-accent-line/70 bg-surface text-fg-strong", tone: "run" },
  reviewing: { label: "기술 검토 중", cls: "border-accent-line/70 bg-surface text-fg-strong", tone: "run" },
  rejected: { label: "보완 필요", cls: "border-warn-icon bg-warn-tint text-warn", tone: "warn" },
  passed: { label: "기술 검토 완료", cls: "border-ok-icon bg-ok-tint text-ok", tone: "ok" },
  escalated: { label: "에스컬레이션", cls: "border-danger-icon bg-danger-tint text-danger", tone: "danger" },
  waiting: { label: "승인 대기", cls: "border-danger-icon bg-danger-tint text-danger", tone: "danger" },
  failed: { label: "오류", cls: "border-danger-icon bg-danger-tint text-danger", tone: "danger" },
  cancelled: { label: "중단됨", cls: "border-line-control bg-surface text-fg-secondary", tone: "neutral" },
  blocked: { label: "비용 차단", cls: "border-warn-icon/40 bg-warn-tint text-warn", tone: "warn" },
};

export function StatusPill({ status }: { status: NodeStatus }) {
  const m = STATUS_META[status] ?? STATUS_META.idle;
  // 4.12.3: 클래스 문자열 대신 tone 필드로 고른다(9.3)
  const text = m.tone === "danger" ? "text-danger/90" : m.tone === "warn" ? "text-warn/90" : m.tone === "ok" ? "text-ok/90" : "text-fg-muted";
  const shape: MarkShape = m.tone === "danger" ? "stop" : m.tone === "warn" ? "warn" : m.tone === "ok" ? "ok" : m.tone === "run" ? "run" : "idle";
  return <span data-tone={m.tone} className={`status-mark inline-flex items-center gap-1.5 text-xs ${text}`}><StatusMark shape={shape} />{m.label}</span>;
}

export function Card({ title, icon, right, children, className = "" }: {
  title?: ReactNode; icon?: ReactNode; right?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`card ${className}`}>
      {title !== undefined && (
        <div className="card-h">
          {icon}
          <span>{title}</span>
          <div className="ml-auto flex items-center gap-2">{right}</div>
        </div>
      )}
      {children}
    </section>
  );
}

/** 4.13.0: 페이지 머리 — 제목(t1) + 설명 한 줄 + 오른쪽 동작. 제목 위 라벨 · 배경 그림 · 제목 옆 막대 없음(6.5 · 9.8). padded는 페이지 머리 여백만 */
export function PageHeader({ title, desc, right, padded = false }: {
  title: ReactNode; desc?: ReactNode; right?: ReactNode; padded?: boolean;
}) {
  return (
    <header className={`flex flex-wrap items-end gap-3 max-md:flex-col max-md:items-stretch ${padded ? "px-7 pb-5 pt-6 max-md:px-4 max-md:py-4" : "pb-1"} ${desc || right ? "" : "max-md:sr-only"}`}>
      <div className="min-w-0 flex-1">
        {/* 4.30.0: 휴대폰은 머리줄에 같은 제목이 있으니 화면에는 한 번만 적는다(낭독기에는 남긴다) */}
        <h1 className="page-t max-md:sr-only">{title}</h1>
        {desc && <p className="page-d md:mt-1.5">{desc}</p>}
      </div>
      {right && <div className="flex shrink-0 flex-wrap items-center gap-2">{right}</div>}
    </header>
  );
}

/** 1.16.0: 구역 제목(L2 19px Bold) + 1줄 설명 */
export function SectionHead({ title, desc, right, icon }: { title: ReactNode; desc?: ReactNode; right?: ReactNode; icon?: ReactNode }) {
  return (
    <>
      <div className="sec-h">{icon}{title}{right && <div className="ml-auto flex items-center gap-2 text-sm font-normal">{right}</div>}</div>
      {desc && <div className="sec-d">{desc}</div>}
    </>
  );
}

/** 빈 화면 한 가지 모양(4.30.0): 그림 → (제목) → 무엇이 비었고 어떻게 채우는지 한 문장 → 바로 할 수 있는 단추.
 *  art 는 선화 12종(EmptyArt.tsx). compact 는 카드 안처럼 낮은 자리 */
export function Empty({ children, art, title, action, compact = false }: {
  children: ReactNode; art?: EmptyArtKind; title?: ReactNode; action?: ReactNode; compact?: boolean;
}) {
  const Art = art ? EMPTY_ART[art] : null;
  return (
    <div className="empty" data-compact={compact || undefined}>
      {Art && <Art size={compact ? 96 : 128} />}
      {title && <p className="empty-t">{title}</p>}
      <div className="empty-d">{children}</div>
      {action && <div className="empty-a">{action}</div>}
    </div>
  );
}

/** 4.14.0 상태등(9.3 · M-08): 정적인 점. 색만으로 말하지 않도록 label 은 화면 읽기용 글자 */
export type LedTone = "ok" | "run" | "warn" | "danger" | "personal" | "off";
export function Led({ tone, label, className = "" }: { tone: LedTone; label?: string; className?: string }) {
  return (
    <>
      <span className={`led ${className}`} data-tone={tone} aria-hidden />
      {label && <span className="sr-only">{label}</span>}
    </>
  );
}

/** 4.14.0 한도 · 비율 막대(9.18): 80% 이상 주의 · 100% 이상 초과(막대 옆 「한도 초과」) */
export function Meter({ value, max = 100, label, className = "", showOver = true }: {
  value: number; max?: number; label: string; className?: string; showOver?: boolean;
}) {
  const ratio = max > 0 ? value / max : 0;
  const level = ratio >= 1 ? "over" : ratio >= 0.8 ? "high" : undefined;
  return (
    <span className={`inline-flex min-w-0 items-center gap-2 ${className}`}>
      <span className="meter min-w-0 flex-1" data-level={level} role="meter" aria-label={label}
        aria-valuemin={0} aria-valuemax={max} aria-valuenow={Math.round(Math.min(value, max) * 10) / 10}>
        <i style={{ ["--meter" as string]: Math.max(0, Math.min(1, ratio)) }} />
      </span>
      {showOver && level === "over" && <span className="shrink-0 text-xs font-medium text-danger">한도 초과</span>}
    </span>
  );
}

/** v0.7: 외부 메시지(Slack 진행 문구 등)에 섞인 OS 이모지를 화면에서 제거 */
const EMOJI = /[\p{Extended_Pictographic}\u23F9\u23F8\u23FA][\uFE0F\u200D]*\s?/gu;
export const clean = (t?: string | null) => (t ?? "").replace(EMOJI, "").trim();

/** v0.7: 근거 등급 표시 (A/B/C) */
export function GradeMark({ grade }: { grade: string }) {
  // 4.30.0(ADR 050): 등급은 상태가 아니라 차례다. 상태 색(호박 · 빨강)을 쓰지 않고 채움 → 옅은 채움 → 테두리로 무게만 나타낸다
  return <span className="grade-mark num" data-grade={grade} title={`${grade}등급`} aria-label={`${grade}등급`} role="img">{grade}</span>;
}
