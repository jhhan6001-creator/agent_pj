// Platform 4.30.0 · 종류 표 (ADR 050): 줄 안에서 어느 에이전트의 일인지, 어떤 산출물인지 알려 주는 20 ~ 36px 표.
//  - 40px 이상으로 홀로 서는 자리(흐름도 카드 · 트랙 카드)는 3D 그림(fx/TactileIcon)을 쓰고, 그보다 작으면 이것을 쓴다.
//  - 그림은 산출물 · 직군과 같은 AX 아이콘이다(lib/workIcons). 실행 중이거나 고른 줄이면 판에 불이 들어온다.
//  - 4.58.0 (ADR 060): 흐름도처럼 담당이 곧 주인공인 자리는 오피스와 같은 캐릭터 얼굴을 쓴다(AgentFace). 사람이 하는 팀장 승인은 표 그대로다.
import { useEffect, useState, type CSSProperties } from "react";
import { useUiPrefs } from "../hooks/useUiPrefs";
import { readyImage } from "../lib/recolor";
import { OFFICE_AGENTS, officeAgentOf } from "./office/agents";
import { faceOf, tintOf } from "./office/sprites";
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

/** 담당 캐릭터의 얼굴. 오피스에서 고른 색을 따르고, 그림을 못 받는 동안에는 표를 보인다. 상태는 테두리와 글자가 말한다 */
export function AgentFace({ agent, size = 40, running = false }: { agent: string; size?: number; running?: boolean }) {
  const { prefs } = useUiPrefs();
  const meta = OFFICE_AGENTS.find((a) => a.id === officeAgentOf(agent));
  const color = meta ? tintOf(prefs.agents[meta.id]?.color ?? "", meta.color) : "";
  const id = meta?.id ?? "";
  const [face, setFace] = useState("");
  useEffect(() => {
    if (!id) { setFace(""); return; }
    let on = true;
    const p = faceOf(id);
    readyImage(p.src, color, p.tint).then((href) => { if (on) setFace(href); }, () => { if (on) setFace(""); });
    return () => { on = false; };
  }, [id, color]);
  if (!face) return <AgentMark agent={agent} size={size} running={running} />;
  return (
    <span className="agent-mark" style={{ "--m": `${size}px` } as CSSProperties} data-lit={running || undefined}>
      <img className="agent-face" src={face} alt="" width={size} height={size} />
    </span>
  );
}
