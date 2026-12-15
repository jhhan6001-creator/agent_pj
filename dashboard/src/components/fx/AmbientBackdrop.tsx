// RD-AX Design Asset Pack v2.0 — Atmospheric Precision R&D Header Backdrop
// EASYTEM Teal(#01B2BA) + Deep Navy(#211554) 앰비언트 워시 + 미세 블루프린트 도트 패턴 + 노이즈 텍스처
import type { ReactNode } from "react";

export interface AmbientBackdropProps {
  children: ReactNode;
  variant?: "hero" | "subtle" | "blueprint";
  className?: string;
}

export function AmbientBackdrop({ children, variant = "hero", className = "" }: AmbientBackdropProps) {
  return (
    <div className={`relative overflow-hidden ${className}`}>
      {variant === "hero" && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-70"
          style={{
            backgroundImage: "url('/brand/hero-mesh-dark.webp'), url('/brand/hero-mesh-dark.png')",
            backgroundSize: "cover",
            backgroundPosition: "center top",
            maskImage: "linear-gradient(to bottom, rgba(0,0,0,0.95) 0%, rgba(0,0,0,0.35) 75%, transparent 100%)",
            WebkitMaskImage: "linear-gradient(to bottom, rgba(0,0,0,0.95) 0%, rgba(0,0,0,0.35) 75%, transparent 100%)",
          }}
        />
      )}
      {variant !== "subtle" && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-65"
          style={{
            backgroundImage: "url('/brand/blueprint-dot-grid.svg')",
            backgroundSize: "48px 48px",
            maskImage: "radial-gradient(ellipse 80% 75% at 25% 15%, #000 10%, transparent 100%)",
            WebkitMaskImage: "radial-gradient(ellipse 80% 75% at 25% 15%, #000 10%, transparent 100%)",
          }}
        />
      )}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-[0.03] mix-blend-overlay"
        style={{ backgroundImage: "url('/brand/noise-texture.svg')", backgroundSize: "240px 240px" }}
      />
      <div className="relative z-10">{children}</div>
    </div>
  );
}
