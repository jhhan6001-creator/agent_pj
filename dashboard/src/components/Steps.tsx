// Platform 4.30.0 · 차례대로 하는 일 (ADR 050): 번호 원과 선 하나. 끝난 단계는 체크로 바뀌고 선이 차오르며, 지금 할 단계만 진하다.
//  설치 · 로그인 · 연결처럼 순서가 있는 안내는 모두 이 모양이다. 순서가 없는 목록에는 번호를 붙이지 않는다
import type { ReactNode } from "react";
import { Check } from "lucide-react";

export function StepNum({ n, done = false }: { n: number; done?: boolean }) {
  return <span className="step-n num" data-done={done || undefined}>{done ? <Check className="h-3.5 w-3.5" strokeWidth={2.5} aria-label={`${n}단계 완료`} /> : n}</span>;
}

export function Steps({ label, children, className = "" }: { label: string; children: ReactNode; className?: string }) {
  return <ol className={`steps ${className}`} aria-label={label}>{children}</ol>;
}

export function Step({ n, title, note, state, children }: {
  n: number; title: ReactNode; /** 제목 뒤 옅은 글 */ note?: ReactNode; /** 비우면 순서만 보인다 */ state?: "done" | "now" | "wait"; children?: ReactNode;
}) {
  return (
    <li className="step" data-state={state} aria-current={state === "now" ? "step" : undefined}>
      <StepNum n={n} done={state === "done"} />
      <div className="step-body">
        <p className="step-t">{title}{note && <span> {note}</span>}</p>
        {children}
      </div>
    </li>
  );
}
