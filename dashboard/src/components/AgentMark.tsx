// Platform 4.30.0 · 종류 표 (ADR 050): 줄 안에서 어느 에이전트의 일인지, 어떤 산출물인지 알려 주는 20 ~ 36px 표.
//  - 40px 이상으로 홀로 서는 자리(흐름도 카드 · 트랙 카드)는 3D 그림(fx/TactileIcon)을 쓰고, 그보다 작으면 이것을 쓴다.
//  - 그림은 산출물 · 직군과 같은 AX 아이콘이다(lib/workIcons). 실행 중이거나 고른 줄이면 판에 불이 들어온다.
import type { CSSProperties } from "react";
import { agentIcon } from "../lib/workIcons";
import { IconFlow, type AxIconType } from "./icons/AxIcons";

export function KindMark({ icon: Icon, size = 32, lit = false, title, className = "" }: {
  icon: AxIconType; size?: number; /** true = 고른 줄(청록) · "run" = 실행 중(초록) */ lit?: boolean | "run"; title?: string; className?: string;
}) {
  return (
    <span className={`agent-mark ${className}`} style={{ "--m": `${size}px` } as CSSProperties} data-lit={lit === "run" ? "true" : undefined} data-on={lit === true || undefined}>
      <Icon size={Math.round(size * 0.62)} title={title} />
    </span>
  );
}

export default function AgentMark({ agent, size = 28, running = false, title, className = "" }: {
  agent?: string | null; size?: number; running?: boolean; title?: string; className?: string;
}) {
  return <KindMark icon={agentIcon(agent) ?? IconFlow} size={size} lit={running ? "run" : false} title={title} className={className} />;
}
