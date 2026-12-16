// RD-AX Design Asset Pack v2.0 — Spotlight Card
// Platform 1.23.0: 카드의 성격에 따라 광원을 나눈다.
//  · 정보 카드(onClick 없음): 위쪽 가장자리의 정적 하이라이트만. 포인터 추적·들림 없음.
//  · 조작 카드(onClick 있음): 포인터 추적 광원(rAF 1회/프레임) + 최대 2px 들림 + 누름 90ms.
//  · disabled: 광원·들림·클릭 모두 끔(aria-disabled). active: 선택 상태를 테두리로 유지.
//  · 키보드: Enter는 누를 때 1회, Space는 뗄 때 1회. 길게 눌러 생기는 반복 입력은 무시.
//  · prefers-reduced-motion: 추적 광원과 들림을 끄고 테두리 변화만 남긴다.
import { useEffect, useRef, type CSSProperties, type KeyboardEvent, type MouseEvent, type ReactNode } from "react";

export interface SpotlightCardProps {
  children: ReactNode;
  className?: string;
  spotlightColor?: string;
  active?: boolean;
  disabled?: boolean;
  onClick?: () => void;
}

export function SpotlightCard({
  children,
  className = "",
  spotlightColor = "rgba(1, 178, 186, 0.14)",
  active = false,
  disabled = false,
  onClick,
}: SpotlightCardProps) {
  const ref = useRef<HTMLDivElement>(null);
  const frame = useRef(0);
  const interactive = !!onClick && !disabled;

  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  const handleMove = (e: MouseEvent<HTMLDivElement>) => {
    const el = ref.current;
    if (!el || frame.current) return;
    const { clientX, clientY } = e;
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const rect = el.getBoundingClientRect();
      el.style.setProperty("--mx", `${clientX - rect.left}px`);
      el.style.setProperty("--my", `${clientY - rect.top}px`);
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

  const tone = disabled
    ? "border-white/[0.06] bg-[#101420] opacity-60"
    : active
      ? "border-brand/45 bg-[#121927] shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_4px_24px_rgba(1,178,186,0.16)]"
      : interactive
        ? "border-white/[0.08] bg-[#101420] shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_6px_20px_-8px_rgba(0,0,0,0.5)] hover:border-brand/35 hover:bg-[#141928]"
        : "border-white/[0.08] bg-[#101420] shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_6px_20px_-8px_rgba(0,0,0,0.5)]";
  const motion = interactive
    ? "cursor-pointer transition-[transform,border-color,background-color,box-shadow] duration-hover ease-out hover:-translate-y-0.5 active:translate-y-0 active:scale-[0.985] active:duration-press motion-reduce:transform-none motion-reduce:hover:translate-y-0"
    : "transition-[border-color,background-color] duration-hover";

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
      className={`group relative overflow-hidden rounded-xl border ${tone} ${motion} ${className}`}
    >
      {/* 정적 상단 하이라이트 — 모든 카드 공통, 움직이지 않는다 */}
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-white/[0.14] to-transparent" />
      {interactive && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-hover group-hover:opacity-100 motion-reduce:hidden"
          style={{ background: "radial-gradient(280px circle at var(--mx, 50%) var(--my, 0%), var(--spot-color), transparent 72%)" }}
        />
      )}
      <div className="relative z-10">{children}</div>
    </div>
  );
}
