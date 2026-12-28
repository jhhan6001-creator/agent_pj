// Platform 4.30.0 · 「AX에게 맡기는 일」 한 줄 (ADR 050). 과제 대화의 단계별 작업과 긴급업무 추천이 같은 모양 · 같은 그림을 쓴다.
//  - cta 가 없으면 줄 전체가 단추다(누르면 바로 맡긴다). 있으면 오른쪽 단추만 누를 수 있다
//  - 추천은 색 칠한 카드가 아니라 자리(맨 위)와 그림 판의 색으로만 알린다
import type { ReactNode } from "react";
import { taskIcon } from "../lib/workIcons";
import { knit } from "../lib/text";
import { IconNext } from "./icons/AxIcons";

export const TaskList = ({ children, label }: { children: ReactNode; label: string }) => <ul className="task-list" aria-label={label}>{children}</ul>;

export default function TaskRow({ id, title, detail, meta, cta, disabled = false, onRun }: {
  id: string; title: string; detail: string; meta?: string; cta?: string; disabled?: boolean; onRun: () => void;
}) {
  const Icon = taskIcon(id);
  const body = (
    <>
      <span className="task-plate" aria-hidden><Icon size={20} /></span>
      <span className="task-text"><span className="task-title">{title}</span><span className="task-detail">{knit(detail)}</span></span>
    </>
  );
  return (
    <li>
      {cta ? (
        <div className="task-row">{body}<button type="button" className="btn-ghost task-end" disabled={disabled} onClick={onRun}>{cta}<IconNext className="h-4 w-4" /></button></div>
      ) : (
        <button type="button" className="task-row" data-bare={meta ? undefined : ""} disabled={disabled} onClick={onRun}>{body}<span className="task-end task-meta">{meta && knit(meta)}<IconNext className="h-4 w-4" /></span></button>
      )}
    </li>
  );
}
