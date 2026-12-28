// 대시보드 사이드바의 브랜드와 현황 홈 링크. 4.28.1 에서 은색 판 · 테두리 · 그림자를 없앴다 (되살리지 않는다)
//  - 중복 연결 LED는 두지 않는다(실시간 연결 상태는 바로 아래 내 계정 칸 한 곳만).
//  - 4.30.0: 표시는 AX 글자 표시(AxMark). 조리개는 코파일럿이 답하는 자리에만 쓴다. 바로 위에 회사 로고가 있어
//    부제(EASYTEM · 선행연구 R&D)를 빼고 한 줄로 줄였다 → 그만큼 과제 목록이 길게 보인다.
import { AxMark } from "./AxMark";
import Scramble from "../Scramble";

export function BrandNameplate({ onClick }: { onClick?: () => void }) {
  return (
    <button type="button" onClick={onClick} className="brand-nameplate text-left" aria-label="이지템 선행연구팀 AX 현황 홈">
      <span className="brand-nameplate-emblem" aria-hidden="true"><AxMark size={20} plate /></span>
      <span className="brand-nameplate-title"><Scramble text="선행연구팀 AX" onMount={false} onHover /></span>
    </button>
  );
}
