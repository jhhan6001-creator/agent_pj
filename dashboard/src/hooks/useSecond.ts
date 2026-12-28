/**
 * 4.30.0: 지난 시간을 보이는 곳이 모두 같은 순간에 같은 초를 읽는다.
 * 부품마다 따로 재던 타이머는 시작한 때와 반올림이 달라, 한 화면에서 같은 실행이 「19분 0초」와 「18분 59초」로 보였다.
 */
import { useSyncExternalStore } from "react";

const whole = () => Math.floor(Date.now() / 1000) * 1000;
const readers = new Set<() => void>();
let now = whole(), timer = 0;

/** 초가 바뀐 바로 뒤에 깨어난다. 1000ms마다 부르면 조금씩 밀려 한 초를 건너뛰거나 두 번 보인다 */
const wait = () => { timer = window.setTimeout(() => { now = whole(); readers.forEach((f) => f()); wait(); }, 1005 - (Date.now() % 1000)); };
const join = (f: () => void) => {
  if (!readers.size) { now = whole(); wait(); }
  readers.add(f);
  return () => { readers.delete(f); if (!readers.size) window.clearTimeout(timer); };
};
const still = () => () => undefined;
const read = () => (readers.size ? now : whole());

/** 지금 시각(ms, 초 단위). 도는 일이 없으면(alive 가 거짓) 다시 그리지 않는다 */
export const useSecond = (alive = true): number => useSyncExternalStore(alive ? join : still, read);
