// v0.8 멀티-트랙 세그먼트 진행 바 — 트랙 단계 수(4~5)만큼 얇은 직사각형, 칸 사이 2px
// 4.14.0 계획안 9.18: 현재 칸은 높이 12px(크기로 알림), 보완 필요 칸은 빗금(무늬로 알림), 색은 테마 토큰(--c-seg-*).
//   칸이 차오르는 등장 · 칸별 지연 · 칸 안 흰 띠는 없다. 호버 시 단계명/산출물 수/반려 사유(title).
import type { Segment } from "../api/client";
import { AnimatedNumber } from "./motion";

const LABEL: Record<string, string> = { done: "완료", in_progress: "진행 중", waiting: "승인 대기", conflict: "보완 필요", todo: "대기" };
const STATUSES = new Set(Object.keys(LABEL));

export function segmentTip(s: Segment) {
  return [`${s.label} · ${LABEL[s.status] ?? s.status}`, `산출물 ${s.artifact_count}건`,
    s.rejections ? `보완 필요 ${s.rejections}회${s.reject_reason ? `: ${s.reject_reason}` : ""}` : ""].filter(Boolean).join("\n");
}

/** 현재 칸: 진행 중 · 승인 대기 · 보완 필요 중 첫 칸 */
export function currentSegment(segments: { status: string }[]) {
  return segments.findIndex((s) => s.status === "in_progress" || s.status === "waiting" || s.status === "conflict");
}

export default function SegmentedTrackBar({ segments, pct, note, compact = false, fluid = false }: {
  segments: Segment[]; pct?: number; note?: string; compact?: boolean;
  /** 1.23.0: 모바일 과제 머리처럼 남는 폭을 모두 쓰는 경우 */
  fluid?: boolean;
}) {
  if (!segments.length) return <span className="text-fg-muted">-</span>;
  const cur = currentSegment(segments);
  return (
    <div className={`flex min-w-0 items-center gap-3 ${fluid ? "w-full" : ""}`}>
      <div className={`seg-wrap ${fluid ? "min-w-0 flex-1" : compact ? "w-24" : "w-36"}`} role="img"
        aria-label={segments.map((s) => `${s.label} ${LABEL[s.status] ?? s.status}`).join(", ")}>
        {segments.map((s, i) => (
          <div key={s.key} title={segmentTip(s)} className="seg-cell"
            data-status={STATUSES.has(s.status) ? s.status : "todo"} data-current={i === cur || undefined} />
        ))}
      </div>
      {pct !== undefined && <span className="num w-9 text-right text-fg-secondary"><AnimatedNumber value={pct} />%</span>}
      {note && <span className="truncate text-xs text-fg-muted">{note}</span>}
    </div>
  );
}
