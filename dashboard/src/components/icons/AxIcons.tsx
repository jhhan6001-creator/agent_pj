// Platform 4.30.0 · AX 아이콘 — 단추 · 메뉴 · 산출물 · 직군이 함께 쓰는 한 벌 (ADR 050)
//
//  규격: 24 격자 · 선 1.75 · 둥근 끝 · 한 색(currentColor) · 그림 영역 3 ~ 21
//  약속 1) 구조는 선, 지금 볼 곳은 광점(.axi-s) 하나. 화살표는 광점에서 출발한다.
//  약속 2) 같은 뜻은 어느 화면에서나 같은 그림이다(회로 = 칩, 펌웨어 = 괄호, 기구 = 너트 …).
//  약속 3) 조리개는 코파일럿이 답할 때, 프리즘은 AI 초안을 만들 때만 쓴다. 나머지 일에는 여기 그림을 쓴다.
//  약속 4) 16px 에서 읽혀야 한다. 선은 네 가닥까지, 선 사이는 2 이상 띄운다.
//
//  움직임은 styles/motion-response.css 가 맡는다: 누를 수 있는 것 위에 오면 광점이 켜지고(청록) 정해진 방향으로 조금 옮긴다.
//  닫기 · 꺾쇠 · 돌아가는 표시처럼 뜻이 이미 굳은 기호는 lucide 를 그대로 쓴다(선 굵기만 1.75 로 맞춘다).
import type { CSSProperties, ReactNode, SVGProps } from "react";

export interface AxIconProps extends Omit<SVGProps<SVGSVGElement>, "children"> {
  size?: number;
  /** 글자 없이 그림만 쓸 때의 이름. 주지 않으면 화면 낭독기에서 숨긴다 */
  title?: string;
}

/** 광점. to = 반응할 때 옮겨 갈 거리(격자 단위) */
function S({ x, y, r = 1.6, to }: { x: number; y: number; r?: number; to?: [number, number] }) {
  const style = to ? ({ "--sx": `${to[0]}px`, "--sy": `${to[1]}px` } as CSSProperties) : undefined;
  return <circle className="axi-s" cx={x} cy={y} r={r} fill="currentColor" stroke="none" style={style} />;
}
/** 반응할 때 함께 옮겨 가는 선(화살표) */
function M({ to, children }: { to: [number, number]; children: ReactNode }) {
  return <g className="axi-m" style={{ "--sx": `${to[0]}px`, "--sy": `${to[1]}px` } as CSSProperties}>{children}</g>;
}

function make(name: string, body: ReactNode) {
  function AxIcon({ size = 18, title, className = "", strokeWidth = 1.75, "aria-label": ariaLabel, ...rest }: AxIconProps) {
    const label = title ?? ariaLabel;
    return (
      <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth={strokeWidth}
        strokeLinecap="round" strokeLinejoin="round" data-axi={name} className={`axi shrink-0 ${className}`}
        role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true} {...rest}>
        {title && <title>{title}</title>}
        {body}
      </svg>
    );
  }
  AxIcon.displayName = `AxIcon(${name})`;
  return AxIcon;
}
export type AxIconType = ReturnType<typeof make>;

const SHEET = "M7 3h7l4.5 4.5V19a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z";
const FOLD = "M13.75 3.25v4.5h4.5";
const FOLDER = "M3.25 7.25a2 2 0 0 1 2-2h3.6a2 2 0 0 1 1.5.7l1.3 1.5h7.1a2 2 0 0 1 2 2v7.3a2 2 0 0 1-2 2h-13.5a2 2 0 0 1-2-2v-9.5Z";

// ------------------------------------------------------------------ 메뉴
export const IconHome = make("home", <>
  <path d="M3.25 11.25 12 3.75l8.75 7.5" /><path d="M5.75 9.5v9a1.75 1.75 0 0 0 1.75 1.75h9a1.75 1.75 0 0 0 1.75-1.75v-9" />
  <S x={12} y={14.5} r={1.75} to={[0, -1.5]} />
</>);
export const IconCalendar = make("calendar", <>
  <rect x="3.5" y="5" width="17" height="15.5" rx="2.75" /><path d="M3.5 10h17M8 2.75V6.5M16 2.75V6.5" />
  <S x={8.25} y={15.25} r={1.75} to={[3.75, 0]} />
</>);
export const IconUrgent = make("urgent", <>
  <path d="M6.25 16.5v-4.25a5.75 5.75 0 0 1 11.5 0v4.25" /><path d="M4 20.25h16M5 16.5h14" /><path d="M12 2.75V3M3.9 6.1l.2.2M20.1 6.1l-.2.2" />
  <S x={12} y={12} r={1.75} />
</>);
export const IconResearch = make("research", <>
  <circle cx="10.5" cy="10.5" r="6.75" /><path d="m15.5 15.5 5 5" /><S x={10.5} y={10.5} r={1.75} to={[1.5, -1.5]} />
</>);
export const IconConnect = make("connect", <>
  <path d="M8.5 7V3.25M15.5 7V3.25" /><path d="M5.75 7h12.5v3.75a6.25 6.25 0 0 1-12.5 0V7Z" /><path d="M12 17v3.75" /><S x={12} y={11.25} r={1.75} />
</>);
export const IconSettings = make("settings", <>
  <path d="M3.5 7.5h8M18.5 7.5h2" /><circle cx="15" cy="7.5" r="2.5" /><path d="M3.5 16.5H6M12 16.5h8.5" /><S x={9} y={16.5} r={2.5} to={[2, 0]} />
</>);
export const IconProjects = make("projects", <><path d={FOLDER} /><S x={16.25} y={14.75} r={1.75} to={[-8.5, 0]} /></>);
export const IconMore = make("more", <>
  <circle cx="5.25" cy="12" r="1.6" fill="currentColor" stroke="none" /><S x={12} y={12} /><circle cx="18.75" cy="12" r="1.6" fill="currentColor" stroke="none" />
</>);

// ------------------------------------------------------------------ 하는 일
export const IconToday = make("today", <>
  <path className="axi-d" pathLength={1} d="m3.25 6.25 1.6 1.6L7.9 4.6" /><path d="M11.5 6.25h9M11.5 12.25h9M11.5 18.25h5.5" />
  <S x={5.5} y={12.25} r={1.75} to={[0, 6]} /><path d="M5.5 18.25h.01" />
</>);
export const IconMail = make("mail", <>
  <rect x="3" y="5.25" width="18" height="13.5" rx="2.5" /><path d="m3.9 7.1 6.6 5M20.1 7.1l-6.6 5" /><S x={12} y={13.1} r={1.9} />
</>);
export const IconDigest = make("digest", <>
  <path d="M3.25 5.5h4.5c2.4 0 2.6 4.6 4.75 5.75M3.25 12h8.5M3.25 18.5h4.5c2.4 0 2.6-4.6 4.75-5.75" /><S x={15} y={12} r={1.9} to={[1, 0]} /><path d="M19.25 12h1.5" />
</>);
export const IconRefresh = make("refresh", <>
  <g className="axi-turn"><path d="M20.25 12a8.25 8.25 0 1 1-2.6-6" /><path d="M20.5 3v4.25h-4.25" /></g><S x={12} y={12} r={1.75} />
</>);
export const IconEdit = make("edit", <>
  <M to={[1, -1]}><path d="m4 19 1-4L15.4 4.6a2 2 0 0 1 2.8 0l1.2 1.2a2 2 0 0 1 0 2.8L9 19H4Z" /></M><path d="M13.25 19.5h3" /><S x={20} y={19.5} />
</>);
export const IconBottleneck = make("bottleneck", <>
  <path d="M3.25 4.75c5.75 0 4.5 3.5 8.75 3.5s3-3.5 8.75-3.5M3.25 19.25c5.75 0 4.5-3.5 8.75-3.5s3 3.5 8.75 3.5" /><S x={12} y={12} r={1.9} to={[-4, 0]} />
</>);
export const IconNewProject = make("new-project", <><path d={FOLDER} /><path d="M12 10.75v5M9.5 13.25h5" /></>);
export const IconIdea = make("idea", <>
  <path d="M9.25 17.25c0-1.7-.7-2.6-1.7-3.7a6.25 6.25 0 1 1 8.9 0c-1 1.1-1.7 2-1.7 3.7h-5.5Z" /><path d="M10 20.75h4" /><S x={12} y={9.5} r={1.9} />
</>);
export const IconApprove = make("approve", <>
  <circle cx="12" cy="12" r="8.75" /><path className="axi-d" pathLength={1} d="m8 12.4 2.8 2.8L16 9.4" />
</>);
export const IconRevise = make("revise", <>
  <M to={[-1.5, 0]}><path d="M8.25 4.5 3.75 9l4.5 4.5" /><path d="M4.25 9h10.5a5.25 5.25 0 0 1 0 10.5h-1.5" /></M><S x={9.5} y={19.5} />
</>);
export const IconCopy = make("copy", <>
  <rect x="8.75" y="8.75" width="12" height="12" rx="2.5" /><path d="M15.25 5.5V5.25a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h.25" /><S x={14.75} y={14.75} />
</>);
export const IconShare = make("share", <>
  <circle cx="17.75" cy="5.75" r="2.5" /><circle cx="17.75" cy="18.25" r="2.5" /><path d="m8.5 10.75 6.6-3.6M8.5 13.25l6.6 3.6" /><S x={5.75} y={12} r={2.4} />
</>);
export const IconOpen = make("open", <>
  <M to={[1, -1]}><path d="M10.25 13.75 18.5 5.5" /><path d="M11.25 5.25h7.5v7.5" /></M><S x={6.5} y={17.5} r={1.75} />
</>);
export const IconNext = make("next", <>
  <M to={[1.5, 0]}><path d="M9.25 12h10.5" /><path d="m14.5 6.5 5.5 5.5-5.5 5.5" /></M><S x={4.75} y={12} r={1.75} />
</>);
export const IconDownload = make("download", <>
  <M to={[0, 1.25]}><path d="M12 8.25v7M7.5 11l4.5 4.5 4.5-4.5" /></M><S x={12} y={4} r={1.6} /><path d="M4.5 20.25h15" />
</>);
export const IconUpload = make("upload", <>
  <M to={[0, -1.25]}><path d="M12 11.25v-7M7.5 8.5 12 4l4.5 4.5" /></M><S x={12} y={15.5} r={1.6} /><path d="M4.5 20.25h15" />
</>);
export const IconBring = make("bring", <>
  <path d="M13.25 4h4a2.5 2.5 0 0 1 2.5 2.5v11a2.5 2.5 0 0 1-2.5 2.5h-4" /><M to={[1.25, 0]}><path d="M8.25 12h5.5M10.5 8l4 4-4 4" /></M><S x={4.5} y={12} />
</>);
export const IconCompare = make("compare", <>
  <path d="M12 3.25v17.5" /><path d="M8.5 6h-3a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h3" /><path d="M15.5 6h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-3" /><S x={16.5} y={12} r={1.75} to={[-9, 0]} />
</>);
export const IconVoice = make("voice", <>
  <rect x="8.75" y="2.75" width="6.5" height="11.5" rx="3.25" /><path d="M5.25 11.5a6.75 6.75 0 0 0 13.5 0M12 18.25v2.5" /><S x={12} y={7} r={1.4} to={[0, 3]} />
</>);

// ------------------------------------------------------------------ 산출물 · 직군 (같은 뜻은 같은 그림)
export const IconReport = make("report", <><path d={SHEET} /><path d={FOLD} /><path d="M8.75 12.5h6M8.75 16.5h2.75" /><S x={14.5} y={16.5} r={1.5} /></>);
export const IconSlides = make("slides", <>
  <rect x="3" y="3.75" width="18" height="12.5" rx="2.25" /><path d="M8.25 20.5 12 16.5l3.75 4" /><path d="m7 12.25 3-3 2.5 2" /><S x={16.25} y={8} />
</>);
export const IconCircuit = make("circuit", <>
  <rect x="6.75" y="6.75" width="10.5" height="10.5" rx="2" /><path d="M3 10h3.75M3 14h3.75M17.25 10H21M17.25 14H21M12 3v3.75M12 17.25V21" /><S x={12} y={12} r={1.75} />
</>);
export const IconFirmware = make("firmware", <><path d="m8 6.75-5 5.25 5 5.25M16 6.75l5 5.25-5 5.25" /><S x={12} y={12} r={1.9} /></>);
export const IconMechanical = make("mechanical", <><path d="m12 2.75 8 4.6v9.3l-8 4.6-8-4.6v-9.3l8-4.6Z" /><circle cx="12" cy="12" r="3.75" /><S x={12} y={12} r={1.1} /></>);
export const IconTest = make("test", <><path d="M3 13h3l2.5-7.5 4 13L15 13h1.75" /><S x={20} y={13} r={1.75} /></>);
export const IconMeeting = make("meeting", <>
  <path d="M5.5 4.25h13A2.5 2.5 0 0 1 21 6.75v7a2.5 2.5 0 0 1-2.5 2.5h-6.75L7.25 20v-3.75H5.5a2.5 2.5 0 0 1-2.5-2.5v-7a2.5 2.5 0 0 1 2.5-2.5Z" />
  <path d="M11.25 10.25h5.5" /><S x={7.75} y={10.25} />
</>);
export const IconPlan = make("plan", <><path d="M3.25 5.75h8.5M7.75 12h8.5M12.25 18.25h3.25" /><S x={19.25} y={18.25} r={1.75} /></>);
// 나침반은 가리키는 쪽 바늘이 광점이다
export const IconStrategy = make("strategy", <>
  <circle cx="12" cy="12" r="8.75" /><path d="m15.75 8.25-2.4 5.1-5.1 2.4 2.4-5.1 5.1-2.4Z" />
  <path className="axi-s" d="m15.75 8.25-2.4 5.1-2.7-2.7 5.1-2.4Z" fill="currentColor" stroke="none" />
</>);
export const IconMaterial = make("material", <>
  <path d="m12 3.25 8.75 4.5L12 12.25l-8.75-4.5L12 3.25Z" /><path d="m3.25 12.25 8.75 4.5 8.75-4.5" /><S x={12} y={20.25} r={1.5} to={[0, -1]} />
</>);
export const IconPrototype = make("prototype", <>
  <path d="M8.5 5.75A2.75 2.75 0 0 1 11.25 3h1.5a2.75 2.75 0 0 1 2.75 2.75v3.5l-.9 9.4a2.6 2.6 0 0 1-5.2 0l-.9-9.4v-3.5Z" /><path d="M8.5 8.5h7" /><S x={12} y={13} />
</>);
export const IconPatent = make("patent", <>
  <path d="M10 21H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7l4.5 4.5v1.75" /><path d="M8.75 8.25h3M8.75 12.25h1" /><circle cx="15.75" cy="15.75" r="3.75" /><path d="m18.6 18.6 2.4 2.4" /><S x={15.75} y={15.75} r={1.25} />
</>);
export const IconFiles = make("files", <>
  <path d="M8.25 6.75V5.25a2 2 0 0 1 2-2h5L20 8v8a2 2 0 0 1-2 2h-1.5" /><path d="M6 7h6.5L16.5 11v7.75a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Z" /><S x={8.25} y={16.5} r={1.5} />
</>);

// ------------------------------------------------------------------ 과제 화면
export const IconFlow = make("flow", <>
  <rect x="3" y="3.75" width="7" height="6.5" rx="1.75" /><rect x="14" y="13.75" width="7" height="6.5" rx="1.75" /><path d="M10 7h4.75a2.75 2.75 0 0 1 2.75 2.75v4" /><S x={6.5} y={17} r={1.75} to={[3, 0]} />
</>);
export const IconDesign = make("design", <>
  <path d="M3.5 8V5.5a2 2 0 0 1 2-2H8M16 3.5h2.5a2 2 0 0 1 2 2V8M20.5 16v2.5a2 2 0 0 1-2 2H16M8 20.5H5.5a2 2 0 0 1-2-2V16" /><path d="M12 7v1.5M12 15.5V17M7 12h1.5M15.5 12H17" /><S x={12} y={12} />
</>);
export const IconParts = make("parts", <>
  <rect x="3.5" y="3.5" width="7" height="7" rx="1.75" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.75" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.75" /><S x={17} y={17} r={2.4} />
</>);
export const IconBrief = make("brief", <>
  <path d="M8.5 4.5H7a2 2 0 0 0-2 2V19a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V6.5a2 2 0 0 0-2-2h-1.5" /><rect x="8.5" y="2.75" width="7" height="3.75" rx="1.25" /><path d="M8.75 11.5h6.5M8.75 15.75h2.5" /><S x={14.25} y={15.75} r={1.5} />
</>);
export const IconStage = make("stage", <><path d="M6 17.5V3.75" /><path d="M6 4.25h12.5l-3 4 3 4H6" /><S x={6} y={20.25} r={1.6} /></>);
export const IconLocate = make("locate", <><path d="M12 21.25s7-5.9 7-11.25a7 7 0 0 0-14 0c0 5.35 7 11.25 7 11.25Z" /><S x={12} y={10} r={2.1} /></>);
export const IconDue = make("due", <><circle cx="12" cy="12" r="8.75" /><path d="M12 6.75V12l3.5 2" /></>);
export const IconHistory = make("history", <>
  <g className="axi-turn-back"><path d="M3.75 12A8.25 8.25 0 1 0 6.4 6" /><path d="M3.5 3v4.25h4.25" /></g><path d="M12 7.5v4.75l3 1.75" />
</>);
export const IconRisk = make("risk", <>
  <path d="M10.6 4.35 2.9 17.6a1.6 1.6 0 0 0 1.4 2.4h15.4a1.6 1.6 0 0 0 1.4-2.4L13.4 4.35a1.6 1.6 0 0 0-2.8 0Z" /><path d="M12 9.25v3.5" /><S x={12} y={16.25} r={1.35} />
</>);
export const IconInfo = make("info", <><circle cx="12" cy="12" r="8.75" /><path d="M12 11.5v4.75" /><S x={12} y={7.9} r={1.35} /></>);
export const IconShield = make("shield", <>
  <path d="M12 2.75 19.75 6v5.5c0 4.7-3.2 8-7.75 9.75-4.55-1.75-7.75-5.05-7.75-9.75V6L12 2.75Z" /><path className="axi-d" pathLength={1} d="m8.5 11.9 2.5 2.5 4.6-5" />
</>);
export const IconLock = make("lock", <><rect x="4.75" y="10.25" width="14.5" height="10.5" rx="2.5" /><path d="M8 10.25V7.5a4 4 0 0 1 8 0v2.75" /><S x={12} y={15.5} r={1.6} /></>);
export const IconUser = make("user", <><circle cx="12" cy="8" r="4" /><path d="M4.25 20.25c.8-3.9 3.9-6 7.75-6s6.95 2.1 7.75 6" /></>);
export const IconOwner = make("owner", <>
  <circle cx="10" cy="8" r="4" /><path d="M2.75 20.25c.75-3.9 3.6-6 7.25-6 1.3 0 2.5.27 3.55.78" /><path className="axi-d" pathLength={1} d="m14.75 18.4 2.1 2.1 4.1-4.4" />
</>);
export const IconTeam = make("team", <>
  <circle cx="9" cy="8.5" r="3.5" /><path d="M2.75 19.5c.6-3.3 3-5 6.25-5s5.65 1.7 6.25 5" /><path d="M15.5 5.3a3.4 3.4 0 0 1 0 6.4M18 14.9c1.8.8 2.9 2.3 3.25 4.6" />
</>);
export const IconDevice = make("device", <><rect x="4.25" y="4.5" width="15.5" height="11" rx="2" /><path d="M2.5 19.25h19" /><S x={12} y={10} r={1.6} /></>);
export const IconKnowledge = make("knowledge", <>
  <path d="M12 6.75C10.2 5.3 7.5 4.5 3.5 4.5v13.25c4 0 6.7.8 8.5 2.25 1.8-1.45 4.5-2.25 8.5-2.25V4.5c-4 0-6.7.8-8.5 2.25Z" /><path d="M12 6.75V20" /><S x={16.25} y={10.75} r={1.4} />
</>);

// ------------------------------------------------------------------ 자료 종류 · 도구
export const IconSheet = make("sheet", <><rect x="3.5" y="4.25" width="17" height="15.5" rx="2.5" /><path d="M3.5 9.5h17M9.5 9.5v10.25" /><S x={15} y={14.6} r={1.75} to={[0, -1]} /></>);
export const IconImage = make("image", <>
  <rect x="3.25" y="4.5" width="17.5" height="15" rx="2.5" /><path d="m3.75 16.75 4.5-4.5 3.75 3.75 2.5-2.5 5.75 5.25" /><S x={15.5} y={9} r={1.75} to={[0, -0.75]} />
</>);
export const IconCamera = make("camera", <>
  <path d="M4.75 7.75h2.5l1.5-2.5h6.5l1.5 2.5h2.5A1.75 1.75 0 0 1 21 9.5V18a1.75 1.75 0 0 1-1.75 1.75H4.75A1.75 1.75 0 0 1 3 18V9.5a1.75 1.75 0 0 1 1.75-1.75Z" /><circle cx="12" cy="13.25" r="3.5" /><S x={12} y={13.25} r={1.1} />
</>);
export const IconSimulator = make("simulator", <>
  <rect x="3" y="4" width="18" height="12.5" rx="2.25" /><path d="M8.5 20.25h7" /><path d="M6.25 10.25c1.2-3.4 3-3.4 4.25 0s3.05 3.4 4.25 0" /><S x={17.25} y={10.25} r={1.4} />
</>);
export const IconBuild = make("build", <>
  <path d="m12 3 7.75 4.25v9.5L12 21l-7.75-4.25v-9.5L12 3Z" /><path d="m4.5 7.4 7.5 4.1 7.5-4.1M12 11.5V21" /><S x={16} y={13.75} r={1.3} />
</>);
export const IconComment = make("comment", <>
  <path d="M5.5 4.25h13A2.5 2.5 0 0 1 21 6.75v7a2.5 2.5 0 0 1-2.5 2.5h-6.75L7.25 20v-3.75H5.5a2.5 2.5 0 0 1-2.5-2.5v-7a2.5 2.5 0 0 1 2.5-2.5Z" /><path d="M12 7.5v5.5M9.25 10.25h5.5" />
</>);
export const IconAlign = make("align", <><circle cx="12" cy="12" r="5.75" /><path d="M12 3v3.25M12 17.75V21M3 12h3.25M17.75 12H21" /><S x={12} y={12} /></>);
export const IconTarget = make("target", <><circle cx="12" cy="12" r="8.75" /><circle cx="12" cy="12" r="4.75" /><S x={12} y={12} r={1.5} /></>);
export const IconAgent = make("agent", <>
  <rect x="4.25" y="8" width="15.5" height="11.5" rx="3.25" /><path d="M12 8V5.75M9 12.75v1.75M15 12.75v1.75" /><S x={12} y={4} r={1.6} />
</>);
export const IconKey = make("key", <><circle cx="8" cy="15.75" r="4.25" /><path d="m11.1 12.65 8.4-8.4M15.75 8l2.75 2.75" /><S x={8} y={15.75} r={1.4} /></>);
export const IconUsage = make("usage", <><path d="M4.4 17.75a9 9 0 1 1 15.2 0" /><path d="m13.4 11.6 2.6-3.1" /><S x={12} y={13.25} r={1.9} /></>);
export const IconStorage = make("storage", <>
  <ellipse cx="12" cy="6.25" rx="8" ry="3" /><path d="M4 6.25v11.5c0 1.65 3.6 3 8 3s8-1.35 8-3V6.25M4 12c0 1.65 3.6 3 8 3s8-1.35 8-3" />
</>);
export const IconPhone = make("phone", <><rect x="6.75" y="2.75" width="10.5" height="18.5" rx="2.5" /><S x={12} y={17.5} r={1.4} /></>);
export const IconCost = make("cost", <>
  <circle cx="12" cy="12" r="8.75" /><path d="M14.9 9.4c-.4-1-1.5-1.55-2.9-1.55-1.65 0-2.8.8-2.8 2.05 0 2.9 5.7 1.3 5.7 4.2 0 1.25-1.2 2.05-2.9 2.05-1.45 0-2.6-.55-3-1.6M12 6.1v1.75M12 16.15v1.75" />
</>);

// ------------------------------------------------------------------ 판정 (같은 원 안에 표시만 바뀐다)
export const IconFail = make("fail", <><circle cx="12" cy="12" r="8.75" /><path d="m9 9 6 6M15 9l-6 6" /></>);
export const IconSkip = make("skip", <><circle cx="12" cy="12" r="8.75" /><path d="M8.5 12h7" /></>);
export const IconUnknown = make("unknown", <><circle cx="12" cy="12" r="8.75" /><path d="M9.6 9.6a2.45 2.45 0 1 1 3.6 2.15c-.8.45-1.2.9-1.2 1.75" /><S x={12} y={16.4} r={1.2} /></>);
export const IconPending = make("pending", <><circle cx="12" cy="12" r="8.75" strokeDasharray="2.9 3.96" /><S x={12} y={12} r={1.75} /></>);

/** 이름 → 그림. 그림 모음표 · 시험 · 과제 유형 표에서 쓴다 */
export const AX_ICONS = {
  home: IconHome, calendar: IconCalendar, urgent: IconUrgent, research: IconResearch, connect: IconConnect, settings: IconSettings, projects: IconProjects, more: IconMore,
  today: IconToday, mail: IconMail, digest: IconDigest, refresh: IconRefresh, edit: IconEdit, bottleneck: IconBottleneck, "new-project": IconNewProject, idea: IconIdea,
  approve: IconApprove, revise: IconRevise, copy: IconCopy, share: IconShare, open: IconOpen, next: IconNext, download: IconDownload, upload: IconUpload, bring: IconBring, compare: IconCompare, voice: IconVoice,
  report: IconReport, slides: IconSlides, circuit: IconCircuit, firmware: IconFirmware, mechanical: IconMechanical, test: IconTest, meeting: IconMeeting, plan: IconPlan, strategy: IconStrategy,
  material: IconMaterial, prototype: IconPrototype, patent: IconPatent, files: IconFiles,
  flow: IconFlow, design: IconDesign, parts: IconParts, brief: IconBrief, stage: IconStage, locate: IconLocate, due: IconDue, history: IconHistory, risk: IconRisk, info: IconInfo, shield: IconShield,
  lock: IconLock, user: IconUser, owner: IconOwner, team: IconTeam, device: IconDevice, knowledge: IconKnowledge,
  sheet: IconSheet, image: IconImage, camera: IconCamera, simulator: IconSimulator, build: IconBuild, comment: IconComment, align: IconAlign, target: IconTarget, agent: IconAgent, key: IconKey,
  usage: IconUsage, storage: IconStorage, phone: IconPhone, cost: IconCost, fail: IconFail, skip: IconSkip, unknown: IconUnknown, pending: IconPending,
} as const;
export type AxIconName = keyof typeof AX_ICONS;
