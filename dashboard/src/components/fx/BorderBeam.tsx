// RD-AX 테두리 광선(계획안 7.1 (5) · MOTION_PLANS M-09)
// 4.13.0: 청록 한 색(accent-400 → accent-led) · 6초 · 한 화면에 하나 · 화면 밖 · 숨긴 탭에서 정지 · 모션 감소면 정적 테두리.
//   variant="edge" 는 AI 지시 입력창의 「응답 중」 가장자리 빛(3초, accent-600 → accent-300)으로 따로 하나.
//   회전은 마스크 안 큰 정사각형을 transform: rotate 로 돌린다(합성 단계). CSS 변수로 각도를 돌리지 않는다.
import { createContext, useCallback, useContext, useEffect, useId, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { useOffscreenPause } from "../../hooks/useOffscreenPause";

type Variant = "card" | "edge";
interface Slots { owner: Record<Variant, string | null>; claim: (v: Variant, id: string) => void; release: (v: Variant, id: string) => void }
const BeamSlots = createContext<Slots | null>(null);

/** 화면(PageEnter 안쪽) 단위로 광선 자리 하나씩을 둔다. 먼저 붙은 광선만 그린다. */
export function BeamSlotProvider({ children }: { children: ReactNode }) {
  const [owner, setOwner] = useState<Record<Variant, string | null>>({ card: null, edge: null });
  const claim = useCallback((v: Variant, id: string) => setOwner((o) => (o[v] ? o : { ...o, [v]: id })), []);
  const release = useCallback((v: Variant, id: string) => setOwner((o) => (o[v] === id ? { ...o, [v]: null } : o)), []);
  const value = useMemo(() => ({ owner, claim, release }), [owner, claim, release]);
  return <BeamSlots.Provider value={value}>{children}</BeamSlots.Provider>;
}

/** 이 광선이 자리를 차지했는지. Provider 밖이면 늘 그린다(StrictMode 이중 마운트는 useId 로 같은 소유자). */
export function useBeamSlot(variant: Variant): boolean {
  const ctx = useContext(BeamSlots);
  const id = useId();
  useEffect(() => {
    if (!ctx) return;
    ctx.claim(variant, id);
    return () => ctx.release(variant, id);
  }, [ctx?.claim, ctx?.release, variant, id]); // eslint-disable-line react-hooks/exhaustive-deps
  return !ctx || ctx.owner[variant] === id;
}

export interface BorderBeamProps {
  variant?: Variant;
  durationSec?: number;
  className?: string;
}

export function BorderBeam({ variant = "card", durationSec, className = "" }: BorderBeamProps) {
  const slot = useBeamSlot(variant);
  const ref = useOffscreenPause<HTMLDivElement>();
  if (!slot) return null;
  const sec = durationSec ?? (variant === "edge" ? 3 : 6);
  const from = variant === "edge" ? "rgb(var(--c-accent-600))" : "rgb(var(--c-accent-400))";
  const to = variant === "edge" ? "rgb(var(--c-accent-300))" : "rgb(var(--c-accent-led))";
  const style: CSSProperties = {
    background: `conic-gradient(from 0deg, transparent 0deg, transparent 250deg, ${from} 320deg, ${to} 350deg, transparent 360deg)`,
    animation: `spin ${sec}s linear infinite`,
  };
  return (
    <div ref={ref} aria-hidden className={`beam-static pointer-events-none absolute inset-0 rounded-[inherit] ${className}`}>
      <div
        className="absolute inset-0 overflow-hidden rounded-[inherit] p-[1px] motion-reduce:hidden"
        style={{
          WebkitMask: "linear-gradient(white 0 0) content-box, linear-gradient(white 0 0)",
          WebkitMaskComposite: "xor",
          maskComposite: "exclude",
        }}
      >
        <div className="beam-rotor absolute left-1/2 top-1/2 aspect-square w-[220%] -translate-x-1/2 -translate-y-1/2" style={style} />
      </div>
    </div>
  );
}
