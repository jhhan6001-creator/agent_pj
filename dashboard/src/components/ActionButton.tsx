// Platform 4.29.0 · 답하는 단추 (ADR 049 · docs/UI_MOTION.md 4.29.0)
//  누른 자리에서 결과까지 보여 준다: 쉬는 글자 → 하는 중(표시만 돈다) → 체크가 그려지고 「복사됨」 → 제자리.
//  - 두 얼굴이 같은 칸에 겹쳐 있어 글자 길이가 달라도 단추 크기가 바뀌지 않는다. 끝난 글자는 짧게 쓴다(복사됨 · 저장됨 · 갱신됨)
//  - onAction 이 false 를 돌려주면 끝남을 보이지 않는다(실패 · 취소. 사유는 부른 쪽이 알린다)
//  - 화면 낭독기에는 끝난 문구를 한 번만 읽어 준다
import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Loader2 } from "lucide-react";

export type ActionResult = void | boolean;
interface Props extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "onClick" | "children"> {
  icon?: ReactNode;
  children?: ReactNode;
  /** 끝난 뒤 잠깐 보이는 글자 */
  done?: string;
  /** 끝남을 보여 주는 시간(ms) */
  doneMs?: number;
  onAction: () => ActionResult | Promise<ActionResult>;
}

/** 획 하나가 그려지는 체크. 색은 글자색을 따른다 */
export function DrawnCheck({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={`ack-check shrink-0 ${className}`} fill="none" stroke="currentColor" strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path pathLength={1} d="m5 12.75 4.5 4.5L19 7.25" />
    </svg>
  );
}

export default function ActionButton({ icon, children, done = "완료됨", doneMs = 1600, onAction, className = "btn-ghost", disabled, type = "button", ...rest }: Props) {
  const [state, setState] = useState<"idle" | "busy" | "done">("idle");
  const timer = useRef(0);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; window.clearTimeout(timer.current); }; }, []);

  const run = async () => {
    if (state === "busy") return;
    window.clearTimeout(timer.current);
    let result: ActionResult = false;
    try {
      const r = onAction();
      if (r instanceof Promise) { setState("busy"); result = await r; } else result = r;
    } finally {
      if (alive.current) {
        if (result === false) setState("idle");
        else { setState("done"); timer.current = window.setTimeout(() => setState("idle"), doneMs); }
      }
    }
  };
  const isDone = state === "done";
  return (
    <>
      <button type={type} className={className} disabled={disabled || state === "busy"} aria-busy={state === "busy" || undefined} data-state={state} onClick={() => void run()} {...rest}>
        <span className="ack">
          <span className="ack-face" data-face="idle" data-on={!isDone} aria-hidden={isDone || undefined}>
            {state === "busy" ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : icon}{children}
          </span>
          <span className="ack-face" data-face="done" data-on={isDone} aria-hidden>
            <DrawnCheck />{children ? done : null}
          </span>
        </span>
      </button>
      <span className="sr-only" role="status">{isDone ? done : ""}</span>
    </>
  );
}
