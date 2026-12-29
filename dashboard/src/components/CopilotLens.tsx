// Platform 4.59.0 코파일럿의 렌즈 (ADR 061). 대화가 비어 있으면 한 번 인사하고, 첫 글자를 기다리는 동안 조리개를 크게 여닫으며 찾는다.
//  글이 오면 작은 자리로 돌아가 한 번 닫혔다 열린 뒤 원래의 선 그림이 된다. 답을 읽는 동안에는 움직이지 않는다
import { useEffect, useRef, useState, type ReactNode } from "react";
import FxArt from "./fx/FxArt";

let greeted = false; // 인사는 이 창을 연 뒤 한 번

export function LensHello() {
  const [first] = useState(() => !greeted);
  useEffect(() => { greeted = true; }, []);
  return <FxArt name={first ? "lens_hello" : "lens"} after="lens" className="fx-lens-hi" />;
}

/** 답 옆의 표시 하나. children = 다 받은 뒤의 선 그림 */
export function LensSign({ waiting, answered, children }: { waiting: boolean; /** 글이 오기 시작했다 */ answered: boolean; children: ReactNode }) {
  const was = useRef(waiting);
  const [snap, setSnap] = useState(false);
  useEffect(() => {
    if (was.current && !waiting && answered) setSnap(true);
    was.current = waiting;
  }, [waiting, answered]);
  if (waiting) return <FxArt name="lens_think" className="fx-lens-wait" fallback={children} />;
  return snap ? <FxArt name="lens_answer" className="fx-lens-sign" fallback={children} onEnd={() => setSnap(false)} /> : <>{children}</>;
}
