// Platform 4.19.0 · 답변 따라가기(계획 7.2): 바닥에서 48px 안에 있고 글을 고르는 중이 아닐 때만 새 글을 따라 내려간다.
//   위로 읽는 동안에는 줄을 붙잡아 두고 「새 답변」 단추를 보여 준다.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

const NEAR = 48;

export function useFollowTail(ref: RefObject<HTMLElement | null>, content: unknown, scope: string, active: boolean) {
  const follow = useRef(true);
  const [behind, setBehind] = useState(false);
  const toEnd = useCallback(() => {
    follow.current = true;
    setBehind(false);
    const el = ref.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [ref]);
  useEffect(() => {
    const el = ref.current;
    if (!el || !active) return;
    const on = () => {
      follow.current = el.scrollHeight - el.scrollTop - el.clientHeight <= NEAR;
      if (follow.current) setBehind(false);
    };
    el.addEventListener("scroll", on, { passive: true });
    return () => el.removeEventListener("scroll", on);
  }, [ref, active]);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const sel = window.getSelection();
    const picking = !!sel && !sel.isCollapsed && el.contains(sel.anchorNode);
    if (follow.current && !picking) el.scrollTop = el.scrollHeight;
    else if (el.scrollHeight - el.scrollTop - el.clientHeight > NEAR) setBehind(true);
  }, [ref, content]);
  useLayoutEffect(() => { if (active) toEnd(); }, [scope, active, toEnd]);
  return { behind, toEnd };
}
