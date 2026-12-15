// RD-AX Design Asset Pack v2.0 — Pointer-Tracking Spotlight Card (DavidHDev/react-bits pattern, zero deps)
import { useRef, type CSSProperties, type MouseEvent, type ReactNode } from "react";

export interface SpotlightCardProps {
  children: ReactNode;
  className?: string;
  spotlightColor?: string;
  active?: boolean;
  onClick?: () => void;
}

export function SpotlightCard({
  children,
  className = "",
  spotlightColor = "rgba(1, 178, 186, 0.14)",
  active = false,
  onClick,
}: SpotlightCardProps) {
  const ref = useRef<HTMLDivElement>(null);

  const handleMove = (e: MouseEvent<HTMLDivElement>) => {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    el.style.setProperty("--mx", `${e.clientX - rect.left}px`);
    el.style.setProperty("--my", `${e.clientY - rect.top}px`);
  };

  const baseStyle = {
    "--spot-color": spotlightColor,
  } as CSSProperties;

  return (
    <div
      ref={ref}
      onMouseMove={handleMove}
      onClick={onClick}
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(); } } : undefined}
      style={baseStyle}
      className={`group relative overflow-hidden rounded-xl border transition-all duration-200 ${
        active
          ? "border-[#01B2BA]/45 bg-[#121927] shadow-[inset_0_1px_0_rgba(255,255,255,0.08),0_4px_24px_rgba(1,178,186,0.16)]"
          : "border-white/[0.08] bg-[#101420] shadow-[inset_0_1px_0_rgba(255,255,255,0.06),0_6px_20px_-8px_rgba(0,0,0,0.5)] hover:border-[#01B2BA]/35 hover:bg-[#141928]"
      } ${onClick ? "cursor-pointer hover:-translate-y-0.5 active:translate-y-0 active:scale-[0.985] motion-reduce:hover:translate-y-0" : ""} ${className}`}
    >
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover:opacity-100 motion-reduce:hidden"
        style={{
          background:
            "radial-gradient(280px circle at var(--mx, 50%) var(--my, 0%), var(--spot-color), transparent 72%)",
        }}
      />
      <div className="relative z-10">{children}</div>
    </div>
  );
}
