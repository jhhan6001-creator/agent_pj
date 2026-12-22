// Platform 4.19.0: 코파일럿을 오른쪽에 고정할 수 있는 폭인지 한 곳에서 판정한다 (메뉴와 본문 여백이 같은 값을 쓴다)
//  · 화면 1280px 이상이고, 사이드바 · 패널 · 본문 좌우 여백을 뺀 안쪽 폭이 640px 이상일 때만 고정한다
//  · 글자 크기 · 확대로 사이드바 폭이 바뀌어도 다시 잰다
import { useEffect, useState } from "react";

export const DOCK_WIDTH = 420;
const MIN_VIEWPORT = 1280;
const MIN_BODY = 640;
const BODY_PADDING = 64; // 본문 px-8 양쪽

function fits(): boolean {
  if (typeof window === "undefined") return false;
  const vw = document.documentElement.clientWidth || window.innerWidth;
  const side = document.querySelector<HTMLElement>(".app-sidebar")?.offsetWidth ?? 0;
  return window.innerWidth >= MIN_VIEWPORT && vw - side - DOCK_WIDTH - BODY_PADDING >= MIN_BODY;
}

export function useDockFit(): boolean {
  const [ok, setOk] = useState(fits);
  useEffect(() => {
    const sync = () => setOk(fits());
    sync();
    window.addEventListener("resize", sync);
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(sync);
    const side = document.querySelector(".app-sidebar");
    if (side) ro?.observe(side);
    return () => { window.removeEventListener("resize", sync); ro?.disconnect(); };
  }, []);
  return ok;
}
