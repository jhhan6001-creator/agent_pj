// Platform 4.47.0 휴대폰 진동 공통 모듈 (모바일 UI/UX 검토 1단계)
//  · 진동은 뜻별로 다섯 가지만 쓴다. 파일마다 ms 를 직접 적지 않는다
//      tick    : 탭 전환 · 밀기/당기기 임계 도달 · 단계 고르기
//      select  : 시트 열기 · 선택 확정 · 녹음 시작
//      confirm : 밀기 확정 · 제출
//      success : 승인 · 완료 · 해소처럼 일이 끝나는 처리
//      warn    : 실패 · 권한 없음 · 서버 오류
//  · 같은 진동은 0.3초 안에 한 번만 울린다(빠르게 연달아 밀 때)
//  · 「더보기 › 진동」에서 끌 수 있다. 기기마다 따로 저장한다(회의 중인 휴대폰만 끄기)
//  · iPhone(모든 iOS 브라우저)은 Vibration API 가 없어 울리지 않는다. 진동은 언제나 화면 변화와 함께 쓰는 보조 신호다
import { useCallback, useEffect, useState } from "react";

export type Haptic = "tick" | "select" | "confirm" | "success" | "warn";

export const HAPTIC: Record<Haptic, number | number[]> = {
  tick: 5,
  select: 8,
  confirm: 12,
  success: [10, 60, 20],
  warn: [30, 80, 30],
};

export const HAPTIC_KEY = "rdax.haptics";
export const HAPTIC_GAP_MS = 300;
const last: Partial<Record<Haptic, number>> = {};

/** 이 기기가 진동을 낼 수 있는지 (iPhone · PC 는 false) */
export function hapticsSupported(): boolean {
  return typeof navigator !== "undefined" && typeof navigator.vibrate === "function";
}

export function hapticsOn(): boolean {
  try { return localStorage.getItem(HAPTIC_KEY) !== "off"; } catch { return true; }
}

export function setHapticsOn(on: boolean): void {
  try { localStorage.setItem(HAPTIC_KEY, on ? "on" : "off"); } catch { /* 저장 못 해도 이번 화면은 그대로 */ }
}

/** 같은 진동을 다시 울려도 되는지 — 순수 함수 */
export function hapticDue(prev: number | undefined, now: number, gap = HAPTIC_GAP_MS): boolean {
  return prev === undefined || now - prev >= gap;
}

/** 뜻에 맞는 진동을 한 번 울린다. 울렸으면 true */
export function haptic(kind: Haptic, now: number = Date.now()): boolean {
  if (!hapticsSupported() || !hapticsOn() || !hapticDue(last[kind], now)) return false;
  last[kind] = now;
  try { return navigator.vibrate(HAPTIC[kind]); } catch { return false; }
}

/** 설정 화면용: 켜짐 상태와 바꾸기 */
export function useHapticsPref(): [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(hapticsOn);
  useEffect(() => {
    const sync = (e: StorageEvent) => { if (e.key === HAPTIC_KEY) setOn(hapticsOn()); };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  const set = useCallback((v: boolean) => {
    setHapticsOn(v);
    setOn(v);
    if (v) haptic("confirm"); // 켜면 어떤 느낌인지 한 번 울려 준다
  }, []);
  return [on, set];
}
