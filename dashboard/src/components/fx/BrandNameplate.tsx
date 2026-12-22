// Platform 4.21.0 · 「선행연구팀 AX」 브러시드 알루미늄 · 붕규산 유리 명판 (StyleSeed · DESIGN.md 규격 준수)
//  - 중복 연결 LED는 두지 않는다(실시간 연결 상태는 사이드바 하단 한 곳만).
//  - 아이콘 선 굵기는 lucide-react와 동일한 1.75로 통일. 부제는 13px(text-t5) 이상.
import { OpticalAperture } from "./OpticalEmblems";

export function BrandNameplate({
  onClick,
  compact = false,
}: {
  onClick?: () => void;
  compact?: boolean;
}) {
  if (compact) {
    return (
      <span className="brand-mobile-pill">
        <span className="brand-nameplate-emblem brand-nameplate-emblem-sm" aria-hidden="true">
          <OpticalAperture size={16} state="idle" strokeWidth={1.75} />
        </span>
        <span className="truncate text-t3 font-bold tracking-heading text-fg-strong">
          선행연구팀 AX
        </span>
      </span>
    );
  }

  return (
    <button
      type="button"
      onClick={onClick}
      className="brand-nameplate text-left"
      aria-label="이지템 선행연구팀 AX 현황 홈"
    >
      <span className="brand-nameplate-emblem" aria-hidden="true">
        <OpticalAperture size={20} state="idle" strokeWidth={1.75} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="brand-nameplate-title">선행연구팀 AX</span>
        <span className="brand-nameplate-sub">EASYTEM · 선행연구 R&amp;D</span>
      </span>
    </button>
  );
}
