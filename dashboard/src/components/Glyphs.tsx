// Platform 1.6.1 · 가독성 글리프
// - StatusMark: 상태를 색만이 아니라 모양으로도 구분한다(R6). ● 정상·연결 / ▲ 주의 / ■ 정지·오류 / ○ 대기 / ◆ 실행 중
// - TrackIcon·RoleIcon: 4.30.0 부터 단추 · 산출물과 같은 AX 아이콘을 쓴다(회로 = 칩, 펌웨어 = 괄호, 기구 = 너트). 짝은 lib/workIcons.ts 한 곳에 있다.
//   1.6.1 가독성 팩의 옛 그림(assets/brand/icons/)은 16px 에서 선이 붙어 보여 화면에서는 더 쓰지 않는다.
import { DISCIPLINE_LABEL } from "../api/client";
import { dayWord } from "../lib/dates";
import { ROLE_ICON, TRACK_ICON } from "../lib/workIcons";

export type MarkShape = "ok" | "warn" | "stop" | "idle" | "run";

const SHAPE_LABEL: Record<MarkShape, string> = { ok: "정상", warn: "주의", stop: "정지", idle: "대기", run: "실행 중" };

/** 8px 상태 기호. 색은 className(text-*)으로, 모양은 shape 로 정한다. 글자와 함께 쓴다. */
export function StatusMark({ shape, className = "", live = false, title }: {
  shape: MarkShape; className?: string; live?: boolean; title?: string;
}) {
  const body = {
    ok: <circle cx="4" cy="4" r="3.5" fill="currentColor" />,
    run: <path d="M4 0.4 7.6 4 4 7.6 0.4 4Z" fill="currentColor" />,
    warn: <path d="M4 0.6 7.7 7.4H0.3Z" fill="currentColor" />,
    stop: <rect x="0.6" y="0.6" width="6.8" height="6.8" fill="currentColor" />,
    idle: <circle cx="4" cy="4" r="3" fill="none" stroke="currentColor" strokeWidth="1.2" />,
  }[shape];
  return (
    <svg viewBox="0 0 8 8" width={8} height={8} className={`shrink-0 ${className}`} data-live={live || undefined}
      role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
      {title && <title>{title}</title>}
      {body}
    </svg>
  );
}
export const markLabel = (s: MarkShape) => SHAPE_LABEL[s];

/** 트랙 이름(한글)만 아는 화면을 위해 이름으로도 찾는다 */
const TRACK_BY_NAME: [RegExp, string][] = [
  [/회로|소자|하드웨어/, "circuit_device"], [/펌웨어|알고리즘/, "fw_algorithm"], [/소재|기구|공정/, "material_me"],
  [/통합|프로토타입/, "integrated_poc"], [/선행기술|특허/, "tech_patent_study"],
];
export function trackKey(trackType?: string | null, trackName?: string | null) {
  if (trackType && TRACK_ICON[trackType]) return trackType;
  const hit = TRACK_BY_NAME.find(([re]) => re.test(trackName ?? ""));
  return hit?.[1];
}

export function TrackIcon({ type, name, size = 16, className = "text-fg-muted" }: {
  type?: string | null; name?: string | null; size?: number; className?: string;
}) {
  const key = trackKey(type, name);
  if (!key) return null;
  const Icon = TRACK_ICON[key];
  return <Icon size={size} className={className} />;
}

/** 트랙 아이콘 + 이름. 표·배지에서 이름이 잘려도 아이콘으로 구분된다 */
export function TrackLabel({ type, name, className = "" }: { type?: string | null; name?: string | null; className?: string }) {
  if (!name) return <span className="text-fg-muted">-</span>;
  return (
    <span className={`inline-flex min-w-0 max-w-full items-center gap-1.5 ${className}`}>
      <TrackIcon type={type} name={name} size={18} />
      <span className="line-clamp-2 min-w-0 break-keep leading-snug">{name}</span>
    </span>
  );
}

// 화면마다 직군 키 이름이 달라 한곳에서 맞춘다 (planner·prd → plan)
const ROLE_ALIAS: Record<string, string> = { plan: "plan", planner: "plan", prd: "plan", hw: "hw", fw: "fw", me: "me" };

export function RoleIcon({ role, size = 16, className = "text-fg-muted" }: { role?: string | null; size?: number; className?: string }) {
  const key = ROLE_ALIAS[role ?? ""];
  if (!key) return null;
  const Icon = ROLE_ICON[key];
  return <Icon size={size} className={className} />;
}

/** 직군 한 마디: 그림과 이름. 상태가 아니라서 색도 테두리도 없다 */
export function RoleTag({ role, className = "" }: { role?: string | null; className?: string }) {
  if (!role) return null;
  return <span className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap text-sm text-fg-muted ${className}`}><RoleIcon role={role} size={16} />{DISCIPLINE_LABEL[role] ?? role}</span>;
}

/** 과제 목록의 상태 기호: 실행 중 ◆ · 승인 대기 ■ · 보완 필요 ▲ · 정상 ● · 아이디어방 ○ */
export function ProjectMark({ signal, busy, hollow = false }: { signal?: string; busy?: boolean; hollow?: boolean }) {
  if (busy) return <StatusMark shape="run" live className="text-run" title="실행 중" />;
  if (hollow) return <StatusMark shape="idle" className="text-fg-subtle" title="아이디어방" />;
  if (signal === "gate_waiting") return <StatusMark shape="stop" className="text-danger-icon" title="팀장 승인 대기" />;
  if (signal === "review_rejected") return <StatusMark shape="warn" className="text-warn-icon" title="보완 필요" />;
  return <StatusMark shape="ok" className="text-fg-subtle" title="정상" />;
}

/** 병목·지연 표시: 빨강(팀장 개입·예정일 초과)은 ■, 그 외는 ▲ */
export function BottleneckMark({ red, title }: { red?: boolean; title?: string }) {
  return <StatusMark shape={red ? "stop" : "warn"} className={red ? "text-danger" : "text-warn"}
    title={title ? dayWord(title, true) : (red ? "병목 · 팀장 개입 필요" : "병목·지연")} />;
}
