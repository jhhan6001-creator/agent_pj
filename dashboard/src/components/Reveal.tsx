// Platform 4.50.0 · 처음 보일 때 한 번 왼쪽부터 그려지는 그래프 칸(lib/reveal.ts)
import type { ReactNode } from "react";
import { useRevealOnce } from "../lib/reveal";

export default function Reveal({ className = "", children }: { className?: string; children: ReactNode }) {
  const { box, ref } = useRevealOnce<HTMLDivElement>();
  return <div ref={box} className={className}><div ref={ref} className="h-full w-full">{children}</div></div>;
}
