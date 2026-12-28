// Platform 1.16.0 → 4.30.0 휴대폰 목록의 한 줄 (ADR 050)
//  상태마다 카드를 칠하던 것을 한 상자(.m-list) 안의 줄로 바꿨다. 상태는 오른쪽 위 글자 하나가 말한다.
//  왼쪽은 그림 자리(media), 오른쪽 44px 는 언제나 같은 자리다: 누르면 열리는 줄은 >, 밀 수 있는 줄은 ⋯(SwipeableRow)
import type { ReactNode } from "react";
import { ChevronRight } from "lucide-react";

export interface MobileTactileCardProps {
  /** 과제 · 항목 제목. 한 줄로 자르지 않고 두 줄까지 보인다 */
  title: string;
  /** 제목 아래 한 줄: 트랙 · 코드 · 과제 이름 */
  kicker?: ReactNode;
  /** 오른쪽 위 상태 글자(ui.tsx Word) */
  statusBadge?: ReactNode;
  /** 지금 알아야 할 내용. 글이면 두 줄까지, 여러 조각이면 자리가 모자랄 때 다음 줄로 넘어간다 */
  summary?: ReactNode;
  /** 작은 레일(SegmentedTrackBar fluid) */
  track?: ReactNode;
  /** 왼쪽 그림 자리 */
  media?: ReactNode;
  /** 오른쪽 끝에서 바로 할 일(단추 하나). 있으면 여는 표시(>) 자리를 쓴다 */
  action?: ReactNode;
  onPress?: () => void;
  className?: string;
}

export function MobileTactileCard({ title, kicker, statusBadge, summary, track, media, action, onPress, className = "" }: MobileTactileCardProps) {
  // 4.47.0: 줄을 누르는 것만으로는 울리지 않는다. 진동은 승인 · 완료처럼 뜻이 있는 순간에 아낀다(lib/haptics.ts)
  const tap = () => onPress?.();
  return (
    <article className={`m-card ${className}`} data-act={action ? "" : undefined}>
      <div className={`m-hit ${onPress ? "press-card cursor-pointer" : ""}`}
        {...(onPress ? {
          role: "button", tabIndex: 0, onClick: tap,
          onKeyDown: (e: React.KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); tap(); } },
        } : {})}>
        {media && <span className="shrink-0">{media}</span>}
        <div className="m-body">
          <div className="flex items-start gap-2.5">
            <h3 className="m-title line-clamp-2 break-keep">{title}</h3>
            {statusBadge && <span className="mt-0.5 flex shrink-0">{statusBadge}</span>}
          </div>
          {kicker && <div className="m-meta">{kicker}</div>}
          {summary && <div className={typeof summary === "string" ? "m-sum line-clamp-2 break-keep" : "m-sum flex flex-wrap items-baseline gap-x-2"}>{summary}</div>}
          {track}
        </div>
        {onPress && !action && <span className="m-end" aria-hidden><ChevronRight className="h-4 w-4" /></span>}
      </div>
      {action && <div className="m-act">{action}</div>}
    </article>
  );
}
