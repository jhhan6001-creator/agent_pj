import type { ReactNode } from "react";
import { EMPTY_ART, type EmptyArtKind } from "./EmptyArt";
import type { NodeStatus, Signal } from "../api/client";
import { StatusMark, type MarkShape } from "./Glyphs";

export const SIGNAL_META: Record<Signal, { label: string; dot: string; text: string; ring: string; shape: MarkShape; mark: string }> = {
  ok: { label: "정상", dot: "bg-emerald-500", text: "text-zinc-300", ring: "", shape: "ok", mark: "text-emerald-500" },
  review_rejected: { label: "보완 필요", dot: "bg-amber-500", text: "text-amber-300/90", ring: "", shape: "warn", mark: "text-amber-500" },
  gate_waiting: { label: "팀장 승인 대기", dot: "bg-rose-500", text: "text-rose-300/90", ring: "", shape: "stop", mark: "text-rose-500" },
};

/** v0.7: 알약 배지 대신 점 + 텍스트 (Anti-Slop) */
export function SignalBadge({ signal }: { signal: Signal }) {
  const m = SIGNAL_META[signal] ?? SIGNAL_META.ok;
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs ${m.text}`}>
      <StatusMark shape={m.shape} className={m.mark} />
      {m.label}
    </span>
  );
}

export const STATUS_META: Record<NodeStatus, { label: string; cls: string }> = {
  idle: { label: "대기 전", cls: "border-line-strong bg-ink-850 text-zinc-400" },
  queued: { label: "대기", cls: "border-zinc-600 bg-ink-850 text-zinc-300" },
  running: { label: "실행 중", cls: "border-zinc-400 bg-ink-950 text-zinc-200 animate-pulsering" },
  reviewing: { label: "기술 검토 중", cls: "border-zinc-400 bg-ink-950 text-zinc-200 animate-pulsering" },
  rejected: { label: "보완 필요", cls: "border-amber-400 bg-amber-950 text-amber-200" },
  passed: { label: "기술 검토 완료", cls: "border-emerald-500 bg-emerald-950 text-emerald-200" },
  escalated: { label: "에스컬레이션", cls: "border-rose-500 bg-rose-950 text-rose-200" },
  waiting: { label: "승인 대기", cls: "border-rose-500 bg-rose-950 text-rose-200 animate-pulse" },
  failed: { label: "오류", cls: "border-rose-600 bg-rose-950 text-rose-300" },
  cancelled: { label: "중단됨", cls: "border-zinc-500 bg-ink-850 text-zinc-300" },
  blocked: { label: "비용 차단", cls: "border-orange-500 bg-orange-950 text-orange-200" },
};

export function StatusPill({ status }: { status: NodeStatus }) {
  const m = STATUS_META[status] ?? STATUS_META.idle;
  const tone = /rose/.test(m.cls) ? "text-rose-300/90" : /amber|orange/.test(m.cls) ? "text-amber-300/90"
    : /emerald/.test(m.cls) ? "text-emerald-300/90" : "text-zinc-400";
  const shape: MarkShape = /rose/.test(m.cls) ? "stop" : /amber|orange/.test(m.cls) ? "warn" : /emerald/.test(m.cls) ? "ok"
    : status === "running" || status === "reviewing" ? "run" : "idle";
  return <span className={`inline-flex items-center gap-1.5 text-xs ${tone}`}><StatusMark shape={shape} />{m.label}</span>;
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

/** v0.85: 모든 페이지 상단 — 제목(22px) + 누구나 바로 이해하는 1줄 설명(13px #A1A1AA) */
export function PageHeader({ title, desc, right, bleed = false }: { title: ReactNode; desc: ReactNode; right?: ReactNode; bleed?: boolean }) {
  return (
    <header className={`flex flex-wrap items-end gap-3 max-md:flex-col max-md:items-stretch ${bleed ? "border-b border-line px-6 py-5 max-md:px-4 max-md:py-4" : "pb-1"}`}>
      <div className="min-w-0 flex-1">
        <h1 className="page-t">{title}</h1>
        <p className="page-d mt-1">{desc}</p>
      </div>
      {right && <div className="flex shrink-0 flex-wrap items-center gap-2">{right}</div>}
    </header>
  );
}

/** v0.85: 섹션 제목(16px) + 1줄 설명(13px) */
export function SectionHead({ title, desc, right, icon }: { title: ReactNode; desc?: ReactNode; right?: ReactNode; icon?: ReactNode }) {
  return (
    <>
      <div className="sec-h">{icon}{title}{right && <div className="ml-auto flex items-center gap-2 text-sm font-normal">{right}</div>}</div>
      {desc && <div className="sec-d">{desc}</div>}
    </>
  );
}

/** 1.0.3: art 를 주면 160×120 선화가 글자 위에 그려진다 (EmptyArt.tsx 12종) */
export function Empty({ children, art }: { children: ReactNode; art?: EmptyArtKind }) {
  const Art = art ? EMPTY_ART[art] : null;
  return (
    <div className="px-4 py-8 text-center text-sm text-zinc-400">
      {Art && <div className="mb-3"><Art /></div>}
      {children}
    </div>
  );
}

/** v0.61: 처음 쓰는 사람을 위한 빈 화면 안내 (v0.7: 카드 안 카드 금지 → 테두리 없는 안내 블록) */
export function GuideCard({ title, children, icon = null }: { title: ReactNode; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="mx-auto my-6 max-w-xl px-5 py-4 text-sm text-zinc-200">
      <div className="flex items-start gap-3">
        {icon && <div className="mt-0.5 leading-none text-zinc-400">{icon}</div>}
        <div>
          <div className="font-semibold text-zinc-100">{title}</div>
          {children && <div className="readable mt-1.5 space-y-1 text-sm text-zinc-400">{children}</div>}
        </div>
      </div>
    </div>
  );
}

/** v0.7: 숫자 중심 KPI (tabular-nums, 아이콘 박스 없음) */
export function Kpi({ label, value, sub, tone = "text-zinc-100" }: {
  label: string; value: ReactNode; sub?: ReactNode; tone?: string; icon?: ReactNode;
}) {
  return (
    <div className="card px-5 py-4">
      <div className="text-xs text-zinc-400">{label}</div>
      <div className={`num mt-1 font-mono text-3xl font-semibold ${tone}`}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-zinc-400">{sub}</div>}
    </div>
  );
}

/** v0.7: 외부 메시지(Slack 진행 문구 등)에 섞인 OS 이모지를 화면에서 제거 */
const EMOJI = /[\p{Extended_Pictographic}\u23F9\u23F8\u23FA][\uFE0F\u200D]*\s?/gu;
export const clean = (t?: string | null) => (t ?? "").replace(EMOJI, "").trim();

/** v0.7: 근거 등급 표시 (A/B/C) */
export function GradeMark({ grade }: { grade: string }) {
  const tone = grade === "A" ? "text-zinc-100 border-zinc-400" : grade === "B" ? "text-zinc-300 border-zinc-600"
    : "text-amber-300/90 border-amber-700/70";
  return <span title={`${grade}등급`} aria-label={`${grade}등급`} className={`num inline-flex h-5 w-5 items-center justify-center rounded border text-xs font-semibold ${tone}`}>{grade}</span>;
}
