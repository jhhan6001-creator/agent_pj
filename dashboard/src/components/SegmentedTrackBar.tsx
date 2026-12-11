// v0.8 멀티-트랙 세그먼트 진행 바 — 트랙 단계 수(4~5)만큼 얇은 직사각형(h-2, gap 2px)
// 완료 #E4E4E7 · 진행 중 #3B82F6(subtle pulse) · 반려·충돌 #EF4444 · 대기 #27272A · 호버 시 단계명/산출물 수/반려 사유
import type { Segment } from "../api/client";

const TONE: Record<string, string> = {
  done: "bg-seg-done",
  in_progress: "bg-seg-run animate-subtle",
  waiting: "bg-seg-run",
  conflict: "bg-seg-bad",
  todo: "bg-seg-todo",
};
const LABEL: Record<string, string> = { done: "완료", in_progress: "진행 중", waiting: "승인 대기", conflict: "반려·충돌", todo: "대기" };

export function segmentTip(s: Segment) {
  return [`${s.label} · ${LABEL[s.status] ?? s.status}`, `산출물 ${s.artifact_count}건`,
    s.rejections ? `반려 ${s.rejections}회${s.reject_reason ? `: ${s.reject_reason}` : ""}` : ""].filter(Boolean).join("\n");
}

export default function SegmentedTrackBar({ segments, pct, note, compact = false }: {
  segments: Segment[]; pct?: number; note?: string; compact?: boolean;
}) {
  if (!segments.length) return <span className="mono text-zinc-600">-</span>;
  return (
    <div className="flex min-w-0 items-center gap-3">
      <div className={`flex gap-[2px] ${compact ? "w-24" : "w-36"}`} role="img"
        aria-label={segments.map((s) => `${s.label} ${LABEL[s.status]}`).join(", ")}>
        {segments.map((s) => (
          <div key={s.key} title={segmentTip(s)} className={`h-2 flex-1 ${TONE[s.status] ?? TONE.todo}`} />
        ))}
      </div>
      {pct !== undefined && <span className="mono w-9 text-right text-zinc-300">{pct}%</span>}
      {note && <span className="truncate text-[12px] text-zinc-500">{note}</span>}
    </div>
  );
}
