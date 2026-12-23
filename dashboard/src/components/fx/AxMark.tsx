// Platform 4.30.0 · AX 표시 (ADR 050) — A(Λ)와 X가 획 하나를 함께 쓰고, 만나는 자리에 광점 하나가 놓인다
//  · 뜻: 여러 사람과 AI의 일이 한 점에서 만나 확인된다. 화면 전체가 쓰는 「지금 볼 곳은 광점 하나」와 같은 규칙이다
//  · 회사 로고(EASYTEM)를 대신하지 않는다. 제품 안에서 AX를 가리킬 때만 쓴다(왼쪽 메뉴 명판 · 시작 화면 · AX가 한 일)
//  · 24px 이하는 획을 굵게 하고 팔을 짧게 한 별도 그림이다. 큰 그림을 그냥 줄이면 광점이 획에 붙는다
export function AxMark({ size = 20, plate = false, title, className = "" }: {
  size?: number; /** 짙은 청록 판 위에 놓을 때: 광점을 밝게 */ plate?: boolean; title?: string; className?: string;
}) {
  const small = size <= 24;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={small ? 3 : 2.7}
      strokeLinecap="round" strokeLinejoin="round" className={`ax-mark shrink-0 ${className}`}
      role={title ? "img" : undefined} aria-hidden={title ? undefined : true} aria-label={title}>
      {small
        ? <><path d="M3.4 19.25 9.8 4.75 14.12 10.55" /><path d="M20.6 4.75 16.28 10.55M20.6 19.25 16.28 13.45M9.8 19.25 14.12 13.45" /></>
        : <><path d="M3.4 19.25 9.6 4.75 13.12 9.39" /><path d="M20.6 4.75 17.08 9.39M20.6 19.25 17.08 14.61M9.6 19.25 13.12 14.61" /></>}
      <circle cx={small ? 15.2 : 15.1} cy="12" r={small ? 2.7 : 2.5} stroke="none" className={plate ? "fill-accent-200" : "fill-accent-icon"} />
    </svg>
  );
}
