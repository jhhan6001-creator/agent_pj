// Platform 4.29.0 · 에이전트 표시 (ADR 049): 줄 안에서 어느 에이전트의 일인지 알려 주는 20 ~ 32px 표.
//  - 40px 이상으로 홀로 서는 자리(흐름도 카드 · 트랙 카드)는 3D 그림(fx/TactileIcon)을 쓰고, 그보다 작으면 이것을 쓴다.
//  - 그림은 산출물 · 직군과 같은 AX 아이콘이다(lib/workIcons agentIcon). 실행 중이면 판에 불이 들어온다.
import type { CSSProperties } from "react";
import { agentIcon } from "../lib/workIcons";
import { IconFlow } from "./icons/AxIcons";

export default function AgentMark({ agent, size = 28, running = false, title, className = "" }: {
  agent?: string | null; size?: number; running?: boolean; title?: string; className?: string;
}) {
  const Icon = agentIcon(agent) ?? IconFlow;
  return (
    <span className={`agent-mark ${className}`} style={{ "--m": `${size}px` } as CSSProperties} data-lit={running ? "true" : undefined}>
      <Icon size={Math.round(size * 0.62)} title={title} />
    </span>
  );
}
