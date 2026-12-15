import { useEffect, useState } from "react";

export interface VisualViewportState {
  /** 현재 가상 키보드를 제외한 실제 가시 화면 높이 (px) */
  height: number;
  /** iOS Safari 스크롤 보정 오프셋 (px) */
  offsetTop: number;
  /** 추정 가상 키보드 높이 (px). 키보드가 닫혀 있으면 0 */
  keyboardHeight: number;
  /** 가상 키보드가 열려 있다고 판단되는지 여부 (차이 >= 120px) */
  isKeyboardOpen: boolean;
}

const KEYBOARD_THRESHOLD_PX = 120;

function readViewport(): VisualViewportState {
  if (typeof window === "undefined") {
    return { height: 844, offsetTop: 0, keyboardHeight: 0, isKeyboardOpen: false };
  }
  const vv = window.visualViewport;
  const layoutHeight = window.innerHeight || document.documentElement.clientHeight || 844;
  if (!vv) {
    return { height: layoutHeight, offsetTop: 0, keyboardHeight: 0, isKeyboardOpen: false };
  }
  const rawKeyboard = Math.max(0, Math.round(layoutHeight - vv.height - vv.offsetTop));
  const isKeyboardOpen = rawKeyboard >= KEYBOARD_THRESHOLD_PX;
  return {
    height: Math.round(vv.height),
    offsetTop: Math.round(vv.offsetTop),
    keyboardHeight: isKeyboardOpen ? rawKeyboard : 0,
    isKeyboardOpen,
  };
}

/**
 * 모바일(iOS Safari · Android Chrome) 가상 키보드 등장 시 실제 가시 뷰포트와 키보드 높이를 추적한다.
 * - MobileAiCommandSheet / MobileBottomSheet 하단 전송 바를 키보드 바로 위에 밀착시킬 때 사용
 * - 동시에 :root CSS 변수 `--vvh`, `--kb-h`를 갱신해 순수 CSS 스타일에서도 참조 가능
 */
export function useVisualViewport(enabled = true): VisualViewportState {
  const [state, setState] = useState<VisualViewportState>(() => readViewport());

  useEffect(() => {
    if (!enabled || typeof window === "undefined") return;
    let raf = 0;

    const sync = () => {
      raf = 0;
      const next = readViewport();
      document.documentElement.style.setProperty("--vvh", `${next.height}px`);
      document.documentElement.style.setProperty("--kb-h", `${next.keyboardHeight}px`);
      setState((prev) =>
        prev.height === next.height &&
        prev.offsetTop === next.offsetTop &&
        prev.keyboardHeight === next.keyboardHeight &&
        prev.isKeyboardOpen === next.isKeyboardOpen
          ? prev
          : next
      );
    };

    const schedule = () => {
      if (!raf) raf = window.requestAnimationFrame(sync);
    };

    sync();
    const vv = window.visualViewport;
    vv?.addEventListener("resize", schedule);
    vv?.addEventListener("scroll", schedule);
    window.addEventListener("resize", schedule);
    window.addEventListener("orientationchange", schedule);

    return () => {
      if (raf) window.cancelAnimationFrame(raf);
      vv?.removeEventListener("resize", schedule);
      vv?.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      window.removeEventListener("orientationchange", schedule);
    };
  }, [enabled]);

  return state;
}
