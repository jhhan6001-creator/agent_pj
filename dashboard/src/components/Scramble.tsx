// Platform 4.51.0 · 글자 뒤섞임(lib/scramble.ts). 처음 보일 때(이 탭에서 같은 글은 한 번), 글이 바뀔 때, 마우스를 올릴 때 한 번 섞였다가 자리 잡는다.
//  끝 글자가 늘 제자리에 있어(투명) 폭이 흔들리지 않고, 화면 낭독기는 끝 글자만 읽는다.
import { useEffect, useRef, useState } from "react";
import { prefersReducedMotion } from "../lib/motion";
import { SCRAMBLE_FRAME_MS, scrambleAt, settleFrames } from "../lib/scramble";

const seen = new Set<string>();

export default function Scramble({ text, onMount = true, onHover = false, className = "" }: {
  text: string; /** 처음 보일 때 섞기(이 탭에서 같은 글은 한 번) */ onMount?: boolean; /** 마우스를 올리면 다시 섞기 */ onHover?: boolean; className?: string;
}) {
  const [run, setRun] = useState<{ c: string; live: boolean }[] | null>(null);
  const timer = useRef(0);
  const prev = useRef<string | null>(null);
  const play = () => {
    if (prefersReducedMotion() || !text) return;
    window.clearInterval(timer.current);
    const settle = settleFrames(text);
    let f = 0;
    timer.current = window.setInterval(() => {
      const s = scrambleAt(text, settle, f++);
      if (s.done) { window.clearInterval(timer.current); setRun(null); } else setRun(s.chars);
    }, SCRAMBLE_FRAME_MS);
  };
  useEffect(() => {
    const first = prev.current === null;
    prev.current = text;
    if (first ? onMount && !seen.has(text) : true) play();
    seen.add(text);
    return () => window.clearInterval(timer.current);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <span className={`scramble ${className}`} data-run={run ? "" : undefined}
      onPointerEnter={onHover ? (e) => { if (e.pointerType === "mouse" && !run) play(); } : undefined}>
      <span className="scramble-final">{text}</span>
      {/* 섞인 글자는 스타일로만 그린다(content: attr). 화면 글(textContent)은 늘 끝 글자 하나다 */}
      {run && <span className="scramble-run" aria-hidden data-s={run.map((x) => x.c).join("")} />}
    </span>
  );
}
