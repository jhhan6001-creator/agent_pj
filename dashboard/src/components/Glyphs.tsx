// Platform 1.6.1 · 가독성 글리프
// - StatusMark: 상태를 색만이 아니라 모양으로도 구분한다(R6). ● 정상·연결 / ▲ 주의 / ■ 정지·오류 / ○ 대기 / ◆ 실행 중
// - TrackIcon·RoleIcon: RD-AX_Readability_Asset_Pack icons/tracks·roles (24×24, currentColor, 선 1.5px)
//   원본 SVG는 assets/brand/icons/ 에 있다. 16px 에서도 선이 뭉개지지 않도록 vectorEffect 로 굵기를 고정하지 않고 원본 비율을 그대로 쓴다.
import type { ReactNode } from "react";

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
    <svg viewBox="0 0 8 8" width={8} height={8} className={`shrink-0 ${live ? "live-dot" : ""} ${className}`}
      role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
      {title && <title>{title}</title>}
      {body}
    </svg>
  );
}
export const markLabel = (s: MarkShape) => SHAPE_LABEL[s];

function Icon({ size = 16, label, className = "", children }: { size?: number; label?: string; className?: string; children: ReactNode }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={1.5}
      strokeLinecap="round" strokeLinejoin="round" className={`shrink-0 ${className}`}
      role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}>
      {children}
    </svg>
  );
}

const TRACK_PATHS: Record<string, ReactNode> = {
  circuit_device: <>
    <path d="M7 6h10a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1Z" />
    <path d="M3 9h3M3 15h3M18 9h3M18 15h3" />
    <path d="M9 12h1.5l1-2.5 1.5 5 1-2.5H15" />
  </>,
  fw_algorithm: <>
    <path d="M6.5 8 2.5 12l4 4" /><path d="M17.5 8 21.5 12l-4 4" />
    <path d="M9 10.5a3.5 3.5 0 0 1 6 0" /><path d="M15 13.5a3.5 3.5 0 0 1-6 0" />
    <path d="M13.8 10.5H15.5V8.8" /><path d="M10.2 13.5H8.5v1.7" />
  </>,
  material_me: <>
    <path d="M12 4 3 8.5 12 13l9-4.5L12 4Z" />
    <path d="M4.5 12.2 12 16l7.5-3.8" strokeDasharray="1.5 2" />
    <path d="M3 15.5 12 20l9-4.5" />
  </>,
  integrated_poc: <>
    <path d="M9 4.5C9 3.1 10.3 2.5 12 2.5s3 .6 3 2v4.5l-.8 10.5a2.2 2.2 0 0 1-4.4 0L9 9V4.5Z" />
    <path d="M9 8.5h6" /><path d="M12 12.5v2" />
  </>,
  tech_patent_study: <>
    <path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h5" /><path d="M14 3l4 4v3" />
    <path d="M8 9h4M8 13h2" />
    <path d="M15.5 13a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7Z" /><path d="M18 19l2.5 2.5" />
  </>,
};

/** 트랙 이름(한글)만 아는 화면을 위해 이름으로도 찾는다 */
const TRACK_BY_NAME: [RegExp, string][] = [
  [/회로|소자/, "circuit_device"], [/펌웨어|알고리즘/, "fw_algorithm"], [/소재|기구|공정/, "material_me"],
  [/통합|프로토타입/, "integrated_poc"], [/선행기술|특허/, "tech_patent_study"],
];
export function trackKey(trackType?: string | null, trackName?: string | null) {
  if (trackType && TRACK_PATHS[trackType]) return trackType;
  const hit = TRACK_BY_NAME.find(([re]) => re.test(trackName ?? ""));
  return hit?.[1];
}

export function TrackIcon({ type, name, size = 16, className = "text-zinc-400" }: {
  type?: string | null; name?: string | null; size?: number; className?: string;
}) {
  const key = trackKey(type, name);
  if (!key) return null;
  return <Icon size={size} className={className}>{TRACK_PATHS[key]}</Icon>;
}

/** 트랙 아이콘 + 이름. 표·배지에서 이름이 잘려도 아이콘으로 구분된다 */
export function TrackLabel({ type, name, className = "" }: { type?: string | null; name?: string | null; className?: string }) {
  if (!name) return <span className="text-zinc-400">-</span>;
  return (
    <span className={`inline-flex min-w-0 max-w-full items-center gap-1.5 ${className}`}>
      <TrackIcon type={type} name={name} size={18} />
      <span className="truncate">{name}</span>
    </span>
  );
}

const ROLE_PATHS: Record<string, ReactNode> = {
  plan: <>
    <path d="M6 3h12a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z" />
    <path d="M8 8.5l1 1 2-2M13 8.5h3" /><path d="M8 12.5l1 1 2-2M13 12.5h3" /><path d="M8 16.5l1 1 2-2M13 16.5h3" />
  </>,
  hw: <>
    <path d="M2.5 12H6l1.5-4 2.5 8 2.5-8 2.5 8L16.5 12h5" /><path d="M12 4.5v2M12 17.5v2" />
  </>,
  fw: <>
    <path d="M7 5h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Z" />
    <path d="M9 2.5V5M15 2.5V5M9 19v2.5M15 19v2.5" /><path d="M9 10h6" /><path d="M9 14h4" />
  </>,
  me: <>
    <path d="M8 4h8a1 1 0 0 1 1 1v2.5H7V5a1 1 0 0 1 1-1Z" />
    <path d="M9.5 7.5v10L12 20l2.5-2.5v-10" /><path d="M9.5 11.5l5-1M9.5 15l5-1" />
    <path d="M4 7.5v12.5M3 7.5h2M3 20h2" />
  </>,
};
// 화면마다 직군 키 이름이 달라 한곳에서 맞춘다 (planner·prd → plan)
const ROLE_ALIAS: Record<string, string> = { plan: "plan", planner: "plan", prd: "plan", hw: "hw", fw: "fw", me: "me" };

export function RoleIcon({ role, size = 16, className = "text-zinc-400" }: { role?: string | null; size?: number; className?: string }) {
  const key = ROLE_ALIAS[role ?? ""];
  if (!key) return null;
  return <Icon size={size} className={className}>{ROLE_PATHS[key]}</Icon>;
}

/** 과제 목록의 상태 기호: 실행 중 ◆ · 승인 대기 ■ · 보완 필요 ▲ · 정상 ● · 아이디어방 ○ */
export function ProjectMark({ signal, busy, hollow = false }: { signal?: string; busy?: boolean; hollow?: boolean }) {
  if (busy) return <StatusMark shape="run" live className="text-[#73B956]" title="실행 중" />;
  if (hollow) return <StatusMark shape="idle" className="text-zinc-500" title="아이디어방" />;
  if (signal === "gate_waiting") return <StatusMark shape="stop" className="text-rose-500" title="팀장 승인 대기" />;
  if (signal === "review_rejected") return <StatusMark shape="warn" className="text-amber-500" title="보완 필요" />;
  return <StatusMark shape="ok" className="text-zinc-500" title="정상" />;
}

/** 병목·지연 표시: 빨강(팀장 개입·예정일 초과)은 ■, 그 외는 ▲ */
export function BottleneckMark({ red, title }: { red?: boolean; title?: string }) {
  return <StatusMark shape={red ? "stop" : "warn"} className={red ? "text-[#E94F45]" : "text-[#F59E0B]"}
    title={title || (red ? "병목 · 팀장 개입 필요" : "병목·지연")} />;
}
