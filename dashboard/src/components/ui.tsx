import type { ReactNode } from "react";
import { EMPTY_ART, type EmptyArtKind } from "./EmptyArt";
import type { NodeStatus, Signal } from "../api/client";
import { StatusMark, type MarkShape } from "./Glyphs";
import { AmbientBackdrop } from "./fx/AmbientBackdrop";
import { SpotlightCard } from "./fx/SpotlightCard";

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
  idle: { label: "대기 전", cls: "border-line-strong bg-ink-850/90 text-zinc-400" },
  queued: { label: "대기", cls: "border-zinc-600 bg-ink-850 text-zinc-300" },
  running: { label: "실행 중", cls: "border-brand/70 bg-ink-900 text-zinc-100 animate-pulsering" },
  reviewing: { label: "기술 검토 중", cls: "border-brand/70 bg-ink-900 text-zinc-100 animate-pulsering" },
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

/** 1.16.0: 페이지 머리 — L1 제목(28px Bold, 왼쪽 브랜드 막대) + 1줄 설명. 전체 폭(bleed) 페이지는 오로라 메쉬 · 도트 앰비언트 위에 놓는다 */
export function PageHeader({ title, desc, right, bleed = false, eyebrow }: {
  title: ReactNode; desc: ReactNode; right?: ReactNode; bleed?: boolean; eyebrow?: ReactNode;
}) {
  const inner = (
    <header className={`flex flex-wrap items-end gap-3 max-md:flex-col max-md:items-stretch ${bleed ? "px-7 pb-6 pt-7 max-md:px-4 max-md:py-4" : "pb-1"}`}>
      <div className="min-w-0 flex-1">
        {eyebrow && <div className="eyebrow mb-1.5 pl-[0.85rem]">{eyebrow}</div>}
        <h1 className="page-t">{title}</h1>
        <p className="page-d mt-1.5">{desc}</p>
      </div>
      {right && <div className="flex shrink-0 flex-wrap items-center gap-2">{right}</div>}
    </header>
  );
  return bleed ? <AmbientBackdrop variant="hero">{inner}</AmbientBackdrop> : inner;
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

/** 1.16.0: KPI 벤토 타일 — 라벨(13px) + 큰 모노 숫자 + 보조 줄. 마우스를 올리면 따라오는 Teal 광채(SpotlightCard) */
export function Kpi({ label, value, sub, tone = "text-white", onClick, alert }: {
  label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: string; icon?: ReactNode; onClick?: () => void; alert?: "danger" | "warn";
}) {
  return (
    <SpotlightCard onClick={onClick} className="px-5 py-4">
      {alert && <span aria-hidden className={`absolute inset-x-0 top-0 h-[2px] ${alert === "danger" ? "bg-gradient-to-r from-danger via-danger/60 to-transparent" : "bg-gradient-to-r from-warn via-warn/60 to-transparent"}`} />}
      <div className="text-sm font-medium text-fg-muted">{label}</div>
      <div className={`metric mt-1.5 text-t6-kpi ${tone}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-fg-muted">{sub}</div>}
    </SpotlightCard>
  );
}

/** v0.7: 외부 메시지(Slack 진행 문구 등)에 섞인 OS 이모지를 화면에서 제거 */
const EMOJI = /[\p{Extended_Pictographic}\u23F9\u23F8\u23FA][\uFE0F\u200D]*\s?/gu;
export const clean = (t?: string | null) => (t ?? "").replace(EMOJI, "").trim();

/** v0.7: 근거 등급 표시 (A/B/C) */
export function GradeMark({ grade }: { grade: string }) {
  // 1.16.0 유리 칩: A = Teal · B = Sky · C = Amber
  const tone = grade === "A" ? "text-emerald-300 border-brand/50 bg-brand/10" : grade === "B" ? "text-sky-300 border-sky-500/45 bg-sky-500/10"
    : "text-amber-300 border-amber-500/50 bg-amber-500/10";
  return <span title={`${grade}등급`} aria-label={`${grade}등급`} className={`num inline-flex h-6 w-6 items-center justify-center rounded-md border text-xs font-bold ${tone}`}>{grade}</span>;
}
