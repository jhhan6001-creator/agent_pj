/**
 * 4.30.0: 훑어 읽기. 눈금이나 단계에 마우스를 대거나 글쇠로 옮겨 가면 위 눈금판이 그것을 말한다.
 * 과제 계기판 · 과제 눈금 · 근거 눈금 · AI 실행의 빛길이 같은 규칙을 쓴다.
 *  - 마우스로 누르면 초점이 앞서 눌렀던 단추에서 옮겨 온다. 앞 단추가 초점을 잃으면서 지금 읽는 것을 지우지 않도록 제 것일 때만 지운다
 *  - 눌러서 받은 초점은 읽기로 치지 않는다. 손을 뗀 뒤에도 그 이름이 눈금판에 남기 때문이다
 */
import { useState, type FocusEvent, type PointerEvent } from "react";

export function useProbe<T>(same: (a: T, b: T) => boolean = Object.is) {
  const [probe, setProbe] = useState<T | null>(null);
  const drop = (v: T) => setProbe((p) => (p !== null && same(p, v) ? null : p));
  /** 훑을 수 있는 단추에 펼쳐 쓴다. 마우스가 떠날 때 지우는 일은 묶음(또는 drop)이 맡는다 */
  const hold = (v: T) => ({
    onPointerEnter: (e: PointerEvent) => { if (e.pointerType === "mouse") setProbe(v); },
    onFocus: (e: FocusEvent) => { if (e.currentTarget.matches(":focus-visible")) setProbe(v); },
    onBlur: () => drop(v),
  });
  return { probe, setProbe, hold, drop };
}
