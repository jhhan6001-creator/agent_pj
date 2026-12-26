// RD-AX Design Asset Pack v2.0 — Spotlight Card
// Platform 1.23.0 · 4.13.0(계획안 7.1 (3) 포인터 광원): 카드의 성격에 따라 광원을 나눈다.
//  · 정보 카드(onClick 없음): 광원 없음. 경계 · e1 그림자만(윗변 반사선은 지웠다).
//  · 조작 카드(onClick 있음): 포인터 광원 두 겹(면 240px · 테두리 160px), 들림 없음, 누름 .press-card(.985 · 160ms).
//    좌표 변수는 카드가 아니라 빛 레이어에 직접 쓴다(자식 스타일을 다시 계산하지 않게). 정밀 포인터 · 모션 감소 아님일 때만 추적.
//  · disabled: 광원·들림·클릭 모두 끔(aria-disabled). active: 선택 상태를 테두리로 유지.
//  · row(4.30.0): 판 안의 한 줄. 테두리 · 둥근 모서리 · 그림자를 빼서 상자 안에 상자를 만들지 않는다. 포인터 광원만 남는다.
//  · 키보드: Enter는 누를 때 1회, Space는 뗄 때 1회. 길게 눌러 생기는 반복 입력은 무시.
//  · prefers-reduced-motion: 추적 광원과 들림을 끄고 테두리 변화만 남긴다.
import { useEffect, useRef, type CSSProperties, type KeyboardEvent, type MouseEvent, type ReactNode } from "react";

export interface SpotlightCardProps {
  children: ReactNode;
  className?: string;
  spotlightColor?: string;
  active?: boolean;
  disabled?: boolean;
  row?: boolean;
  onClick?: () => void;
}

export function SpotlightCard({
  children,
  className = "",
  spotlightColor = "var(--light-spot)",
  active = false,
  disabled = false,
  row = false,
  onClick,
}: SpotlightCardProps) {
  const ref = useRef<HTMLDivElement>(null);
  const layer = useRef<HTMLDivElement>(null);
  const frame = useRef(0);
  const interactive = !!onClick && !disabled;
  const track = useRef(false);
  useEffect(() => {
    track.current = typeof window !== "undefined" && !!window.matchMedia
      && window.matchMedia("(hover: hover) and (pointer: fine)").matches
      && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }, []);

  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const handleMove = (e: MouseEvent<HTMLDivElement>) => {
    const el = ref.current;
    const lit = layer.current;
    if (!el || !lit || !track.current || frame.current) return;
    const { clientX, clientY } = e;
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const rect = el.getBoundingClientRect();
      lit.style.setProperty("--mx", `${clientX - rect.left}px`);
      lit.style.setProperty("--my", `${clientY - rect.top}px`);
    });
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    if (e.repeat) return;
    if (e.key === "Enter") onClick?.();
  };
  const onKeyUp = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== " ") return;
    e.preventDefault();
    onClick?.();
  };

  const baseStyle = { "--spot-color": spotlightColor } as CSSProperties;

  // 4.13.0 깊이(7.4): 기본 e1, 조작 카드 hover 는 경계 line-strong + e2, 선택은 accent-line 경계 + accent-softer 바탕(번짐 없음)
  const tone = disabled
    ? "border-line bg-surface opacity-60"
    : active
      ? "border-accent-line bg-accent-softer shadow-e1"
      : "border-line bg-surface shadow-e1";
  const motion = row
    ? interactive ? "cursor-pointer transition-colors duration-hover hover:bg-overlay/[0.025] active:bg-overlay/[0.05]" : ""
    : interactive
    ? "press-card cursor-pointer transition-[border-color,background-color,box-shadow] duration-hover ease-[ease] hover:border-line-strong hover:shadow-e2"
    : "transition-[border-color,background-color] duration-hover ease-[ease]";

  return (
    <div
      ref={ref}
      data-card={interactive ? "action" : "info"}
      onMouseMove={interactive ? handleMove : undefined}
      onClick={interactive ? onClick : undefined}
      role={onClick ? "button" : undefined}
      tabIndex={interactive ? 0 : undefined}
      aria-disabled={onClick && disabled ? true : undefined}
      aria-pressed={onClick && active ? true : undefined}
      onKeyDown={interactive ? onKeyDown : undefined}
      onKeyUp={interactive ? onKeyUp : undefined}
      style={baseStyle}
      className={`group relative overflow-hidden ${row ? "" : `rounded-xl border ${tone}`} ${motion} ${className}`}
    >
      {interactive && (
        <div ref={layer} aria-hidden className="light-spot pointer-events-none absolute inset-0 rounded-[inherit] opacity-0 transition-opacity duration-hover group-hover:opacity-100 motion-reduce:hidden" />
      )}
      <div className="relative z-10">{children}</div>
    </div>
  );
}
