// v0.8 멀티-트랙 세그먼트 진행 바 — 트랙 단계 수(4~5)만큼 얇은 직사각형(h-2, gap 2px)
// 완료 #E4E4E7 · 진행 중 #73B956(subtle pulse) · 반려·충돌 #E94F45 · 대기 #27272A · 호버 시 단계명/산출물 수/반려 사유
// Platform 1.0.2: 칸이 왼쪽부터 순서대로 차오르고, 호버한 칸만 밝게. 4.13.0 M-10: 칸 안 흰 띠 삭제(실행 중 표시는 카드 아래 쓸기 선 하나).
import type { Segment } from "../api/client";
import { AnimatedNumber } from "./motion";

const TONE: Record<string, string> = {
  done: "bg-seg-done",
  in_progress: "bg-seg-run",
  waiting: "bg-seg-run",
  conflict: "bg-seg-bad",
  todo: "bg-seg-todo",
};
const LABEL: Record<string, string> = { done: "완료", in_progress: "진행 중", waiting: "승인 대기", conflict: "보완 필요", todo: "대기" };

export function segmentTip(s: Segment) {
  return [`${s.label} · ${LABEL[s.status] ?? s.status}`, `산출물 ${s.artifact_count}건`,
    s.rejections ? `보완 필요 ${s.rejections}회${s.reject_reason ? `: ${s.reject_reason}` : ""}` : ""].filter(Boolean).join("\n");
}

export default function SegmentedTrackBar({ segments, pct, note, compact = false, fluid = false }: {
  segments: Segment[]; pct?: number; note?: string; compact?: boolean;
  /** 1.23.0: 모바일 과제 머리처럼 남는 폭을 모두 쓰는 경우 */
  fluid?: boolean;
}) {
  if (!segments.length) return <span className="mono text-fg-muted">-</span>;
  return (
    <div className={`flex min-w-0 items-center gap-3 ${fluid ? "w-full" : ""}`}>
      <div className={`seg-wrap flex gap-[2px] ${fluid ? "min-w-0 flex-1" : compact ? "w-24" : "w-36"}`} role="img"
        aria-label={segments.map((s) => `${s.label} ${LABEL[s.status]}`).join(", ")}>
        {segments.map((s, i) => (
          <div key={s.key} title={segmentTip(s)} style={{ animationDelay: `${i * 70}ms` }}
            className={`seg-cell h-2 flex-1 ${TONE[s.status] ?? TONE.todo}`} />
        ))}
      </div>
      {pct !== undefined && <span className="mono w-9 text-right text-fg-secondary"><AnimatedNumber value={pct} />%</span>}
      {note && <span className="truncate text-xs text-fg-muted">{note}</span>}
    </div>
  );
}
