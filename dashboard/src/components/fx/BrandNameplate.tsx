// Platform 4.21.0 · 「선행연구팀 AX」 브러시드 알루미늄 · 붕규산 유리 명판 (StyleSeed · DESIGN.md 규격 준수)
//  - 중복 연결 LED는 두지 않는다(실시간 연결 상태는 계정 칸 한 곳만).
//  - 4.30.0: 표시는 AX 글자 표시(AxMark). 조리개는 코파일럿이 답하는 자리에만 쓴다. 바로 위에 회사 로고가 있어
//    부제(EASYTEM · 선행연구 R&D)를 빼고 한 줄로 줄였다 → 그만큼 과제 목록이 길게 보인다.
import { AxMark } from "./AxMark";

export function BrandNameplate({ onClick, compact = false }: { onClick?: () => void; compact?: boolean }) {
  if (compact) {
    return (
      <span className="brand-mobile-pill">
        <span className="brand-nameplate-emblem brand-nameplate-emblem-sm" aria-hidden="true"><AxMark size={16} plate /></span>
        <span className="truncate text-t3 font-bold tracking-heading text-fg-strong">선행연구팀 AX</span>
      </span>
    );
  }
  return (
    <button type="button" onClick={onClick} className="brand-nameplate text-left" aria-label="이지템 선행연구팀 AX 현황 홈">
      <span className="brand-nameplate-emblem" aria-hidden="true"><AxMark size={20} plate /></span>
      <span className="brand-nameplate-title">선행연구팀 AX</span>
    </button>
  );
}
