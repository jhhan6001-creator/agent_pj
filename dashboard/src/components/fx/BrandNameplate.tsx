// 대시보드 사이드바의 브랜드와 현황 홈 링크
//  - 중복 연결 LED는 두지 않는다(실시간 연결 상태는 바로 아래 내 계정 칸 한 곳만).
//  - 아이콘 선 굵기는 lucide-react와 동일한 1.75로 통일. 부제는 13px(text-t5) 이상.
import { OpticalAperture } from "./OpticalEmblems";

export function BrandNameplate({
  onClick,
}: {
  onClick?: () => void;
}) {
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
