import type { ReactNode } from "react";
import type { NodeStatus, Signal } from "../api/client";

export const SIGNAL_META: Record<Signal, { label: string; dot: string; text: string; ring: string }> = {
  ok: { label: "정상", dot: "bg-emerald-400", text: "text-emerald-300", ring: "border-emerald-500/40" },
  review_rejected: { label: "리뷰 수정 중", dot: "bg-amber-400", text: "text-amber-300", ring: "border-amber-500/50" },
  gate_waiting: { label: "팀장 판단 대기", dot: "bg-rose-500", text: "text-rose-300", ring: "border-rose-500/60" },
};

export function SignalBadge({ signal }: { signal: Signal }) {
  const m = SIGNAL_META[signal] ?? SIGNAL_META.ok;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs ${m.ring} ${m.text}`}>
      <span className={`h-2 w-2 rounded-full ${m.dot} ${signal !== "ok" ? "animate-pulse" : ""}`} />
      {m.label}
    </span>
  );
}

export const STATUS_META: Record<NodeStatus, { label: string; cls: string }> = {
  idle: { label: "대기 전", cls: "border-slate-700 bg-slate-900 text-slate-400" },
  queued: { label: "대기", cls: "border-slate-600 bg-slate-900 text-slate-300" },
  running: { label: "실행 중", cls: "border-sky-400 bg-sky-950 text-sky-200 animate-pulsering" },
  reviewing: { label: "리뷰 중", cls: "border-violet-400 bg-violet-950 text-violet-200 animate-pulsering" },
  rejected: { label: "반려", cls: "border-amber-400 bg-amber-950 text-amber-200" },
  passed: { label: "통과", cls: "border-emerald-500 bg-emerald-950 text-emerald-200" },
  escalated: { label: "에스컬레이션", cls: "border-rose-500 bg-rose-950 text-rose-200" },
  waiting: { label: "승인 대기", cls: "border-rose-500 bg-rose-950 text-rose-200 animate-pulse" },
  failed: { label: "오류", cls: "border-rose-600 bg-rose-950 text-rose-300" },
  cancelled: { label: "중단됨", cls: "border-slate-500 bg-slate-900 text-slate-300" },
  blocked: { label: "비용 차단", cls: "border-orange-500 bg-orange-950 text-orange-200" },
};

export function StatusPill({ status }: { status: NodeStatus }) {
  const m = STATUS_META[status] ?? STATUS_META.idle;
  return <span className={`rounded-full border px-2 py-0.5 text-[11px] ${m.cls.replace(/animate-\S+/g, "")}`}>{m.label}</span>;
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

export function Empty({ children }: { children: ReactNode }) {
  return <div className="px-4 py-8 text-center text-sm text-slate-500">{children}</div>;
}

/** v0.61: 처음 쓰는 사람을 위한 빈 화면 안내 카드 */
export function GuideCard({ title, children, icon = "👋" }: { title: ReactNode; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="mx-auto my-6 max-w-xl rounded-xl border border-sky-800/60 bg-sky-950/30 px-5 py-4 text-sm text-slate-200">
      <div className="flex items-start gap-3">
        <div className="text-2xl leading-none">{icon}</div>
        <div>
          <div className="font-semibold text-sky-100">{title}</div>
          {children && <div className="mt-1.5 space-y-1 text-xs text-slate-400">{children}</div>}
        </div>
      </div>
    </div>
  );
}

export function Kpi({ label, value, sub, tone = "text-slate-100", icon }: {
  label: string; value: ReactNode; sub?: ReactNode; tone?: string; icon?: ReactNode;
}) {
  return (
    <div className="card flex items-center gap-4 px-5 py-4">
      <div className="rounded-lg bg-slate-800/80 p-2.5 text-sky-300">{icon}</div>
      <div>
        <div className="text-xs text-slate-400">{label}</div>
        <div className={`text-2xl font-bold ${tone}`}>{value}</div>
        {sub && <div className="text-xs text-slate-500">{sub}</div>}
      </div>
    </div>
  );
}
