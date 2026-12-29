// Platform 4.59.0 결과물 그림 (ADR 061). 보고 있는 동안 끝난 일이면 뒤에서 빛이 한 번 퍼지고 그림이 튀어나온다. 새로 연 화면에서는 멈춰 있다
import { useState } from "react";
import { useReducedMotion } from "../../lib/motion";
import FxArt from "./FxArt";
import type { FxStill } from "./fxClips";

export default function ResultArt({ art, arrive = false, className = "" }: { art: FxStill; arrive?: boolean; className?: string }) {
  const reduced = useReducedMotion();
  const [fresh] = useState(arrive); // 처음 그릴 때 한 번만 정한다
  const [lit, setLit] = useState(true);
  const play = fresh && !reduced;
  return (
    <span className={`fx-result ${className}`} data-arrive={play || undefined} aria-hidden>
      {play && lit && <FxArt name="result_arrive" className="fx-result-light" onEnd={() => setLit(false)} />}
      <FxArt name={art} className="fx-result-item" />
    </span>
  );
}
