// v0.8 트랙 단계 진행 → 4.30.0 「작은 레일」(ADR 050, styles/instruments.css 7절): 과제 계기판과 같은 홈 · 점 · 빛을 표와 카드 크기로 줄였다.
//  지나온 길은 빛이 차 있고 지금 단계에 광점이 놓인다. 승인 대기 = 빨강 네모, 보완 필요 = 호박, 모두 끝나면 광점이 끝에 선다.
//  들어올 때 차오르는 움직임은 없다. 칸에 손을 대면 단계명 · 산출물 수 · 반려 사유(title)가 나온다. 색은 테마 토큰(--c-seg-*)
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
  const rail = (
    <div className={`flex min-w-0 items-center gap-3 ${fluid ? "w-full" : ""}`}>
      <div className={`seg-wrap min-w-0 ${fluid ? "flex-1" : compact ? "w-24" : "w-36"}`} data-done={segments.every((s) => s.status === "done") || undefined} role="img"
        aria-label={segments.map((s) => `${s.label} ${LABEL[s.status] ?? s.status}`).join(", ")}>
        {segments.map((s, i) => (
          <div key={s.key} title={segmentTip(s)} className="seg-cell"
            data-status={STATUSES.has(s.status) ? s.status : "todo"} data-current={i === cur || undefined} />
        ))}
      </div>
      {pct !== undefined && <span className="num min-w-9 shrink-0 text-right text-fg-secondary"><AnimatedNumber value={pct} />%</span>}
    </div>
  );
  // 지금 단계 이름은 레일 아래 한 줄: 옆에 두면 좁은 표에서 「설…」만 남는다
  return note ? <div className="min-w-0">{rail}<p className="break-keep text-xs leading-snug text-fg-muted">{note}</p></div> : rail;
}
