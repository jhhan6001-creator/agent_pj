// Platform 4.30.0 · 되돌리기 어려운 작은 동작 (ADR 050): 확인 창 대신 같은 단추를 4초 안에 한 번 더 눌러야 실행된다.
//  두 번째 누름에서 무슨 일이 생기는지는 단추가 스스로 말한다: 「한 번 더 누르면 회수」
import { useEffect, useState } from "react";

export function useArmed<K extends string>(ms = 4000) {
  const [armed, setArmed] = useState<K | "">("");
  useEffect(() => {
    if (!armed) return;
    const t = window.setTimeout(() => setArmed(""), ms);
    return () => window.clearTimeout(t);
  }, [armed, ms]);
  const twice = (key: K, run: () => unknown) => () => { if (armed === key) { setArmed(""); void run(); } else setArmed(key); };
  return { armed, twice };
}
