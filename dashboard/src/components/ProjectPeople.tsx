// 4.28.0 과제와 사람 (ADR 048): 이 과제를 지금 함께 보는 사람과 마지막으로 고친 사람
import { fmtAgo, type Project } from "../api/client";
import { useAccount } from "../hooks/useAccount";
import { whatText } from "../lib/changes";
import { useTeamNow } from "../lib/teamNow";
import { whenText } from "../lib/when";
import { AiAvatar, AvatarStack, PersonAvatar } from "./People";

/** 나 말고 지금 이 과제를 보고 있는 사람. 없으면 아무것도 그리지 않는다. short: 좁은 자리에서 두 명부터 이름 대신 인원만 */
export function ViewersNow({ projectId, short = false }: { projectId: string; short?: boolean }) {
  const others = useTeamNow().people.filter((p) => p.online && !p.me && p.project_id === projectId);
  if (!others.length) return null;
  const rest = others.length - 1;
  const who = !rest ? others[0].name : short ? `${others.length}명` : `${others[0].name} 외 ${rest}명`;
  return (
    <span className="inline-flex items-center gap-1.5" title={others.map((p) => p.name).join(", ")}>
      <AvatarStack people={others} />
      <span className="text-t5 text-fg-muted">{who} 함께 보는 중</span>
    </span>
  );
}

/** 마지막으로 고친 사람의 얼굴 자리. AI 가 고쳤으면 AI 표시 */
export function LastEditor({ project, size = 24 }: { project: Project; size?: number }) {
  const me = useAccount();
  const last = project.last_change;
  if (!last) return null;
  const who = last.actor.name || "시스템";
  return (
    <span className="inline-flex shrink-0" title={`${last.by_ai ? `AI (요청 ${who})` : who} · ${whatText(last)} · ${whenText(last.at)}`}>
      {last.by_ai || !last.actor.name ? <AiAvatar size={size} /> : <PersonAvatar name={who} size={size} me={!!me?.email && last.actor.email === me.email} />}
    </span>
  );
}

/** 마지막 수정: 누가 · 언제. 누르면 변경 이력으로 간다. 이력이 없는 과제는 갱신 시각만. short: 좁은 자리에서 앞말 없이 */
export function LastEdited({ project, onOpen, short = false }: { project: Project; onOpen: () => void; short?: boolean }) {
  const last = project.last_change;
  if (!last) return project.updated_at ? <span className="inline-flex items-center gap-1.5"><span className="text-t5 text-fg-muted">갱신</span>{fmtAgo(project.updated_at)}</span> : null;
  return (
    <button type="button" onClick={onOpen} className="inline-flex items-center gap-1.5 rounded-md underline-offset-2 hover:underline max-md:min-h-[44px]">
      {!short && <span className="text-t5 text-fg-muted">마지막 수정</span>}
      <LastEditor project={project} />
      <span>{last.by_ai ? "AI" : last.actor.name || "시스템"} <span className="text-fg-muted">{fmtAgo(last.at)}{short && " 수정"}</span></span>
    </button>
  );
}
