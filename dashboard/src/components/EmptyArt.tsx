// Platform 1.0.3 · 빈 화면 선화 12종 (EASYTEM 에셋 명세 3장), 4.30.0 화면 오류 1종 추가
// Platform 4.30.0 (ADR 050): 단추 아이콘 · 안내 그림(GuideArt)과 같은 말로 다시 그렸다 — 구조는 선, 볼 곳은 채운 광점 하나.
//   광점은 다음 일이 시작될 자리(청록)나 멈춘 까닭(붉은색)에 놓인다. 4.17.0에서 선화 옆에 붙였던 작은 3D 아이콘은
//   한 그림에 두 가지 그림체가 섞여 뺐다(3D 아이콘은 40px 이상으로 홀로 서는 자리에만 쓴다, ADR 042).
// 규격: viewBox 0 0 160 120 · 선 1.75 · round cap/join. 나타날 때 선이 그려지고 광점은 마지막에 켜진다(.art-draw).
import { useState } from "react";
import { BEAUTY_MED_BASE, STUDIO_REV } from "../lib/beautyMedAssets";
import type { ReactNode, SVGProps } from "react";

// 4.12.3: 색은 테마 변수(design-tokens.css --illust-*, 9.11)
const BASE = "var(--illust-color)";
export const DIM = "var(--illust-dim)";
const TEAL = "var(--illust-accent)";
const CORAL = "var(--illust-alert)";

export interface ArtProps { /** 그림 폭(px). 높이는 3/4 */ size?: number }
export function Art({ label, size = 128, children }: ArtProps & { label: string; children: ReactNode }) {
  return (
    <svg viewBox="0 0 160 120" width={size} height={size * 0.75} role="img" aria-label={label} className="art-draw mx-auto block h-auto max-w-[45vw]"
      fill="none" stroke={BASE} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round">
      {children}
    </svg>
  );
}
// 실선만 pathLength=1 (그리기 애니메이션용). 점선에 주면 점선 간격까지 길이 1 기준으로 바뀌어 실선이 된다
const len = (dash: unknown) => (dash === undefined ? { pathLength: 1 } : {});
export const P = (props: SVGProps<SVGPathElement>) => <path {...len(props.strokeDasharray)} {...props} />;
const C = (props: SVGProps<SVGCircleElement>) => <circle {...len(props.strokeDasharray)} {...props} />;
export const R = (props: SVGProps<SVGRectElement>) => <rect {...len(props.strokeDasharray)} {...props} />;
/** 광점: 점 하나와 둘레의 옅은 빛 */
export const Light = ({ x, y, alert = false }: { x: number; y: number; alert?: boolean }) => (
  <g className="art-dot" stroke="none" fill={alert ? CORAL : TEAL}><circle cx={x} cy={y} r={9} opacity={0.16} /><circle cx={x} cy={y} r={4.5} /></g>
);

/** #11 정식 과제 없음 — 첫 단계에 불이 켜진 빈 경로(과제 계기판과 같은 그림) */
export const EmptyTrackRail = (a: ArtProps) => (
  <Art label="첫 단계만 켜진 빈 과제 경로" {...a}>
    <P d="M31 66H50M58 66H82M90 66H114M122 66H134" />
    <C cx="54" cy="66" r="4" /><C cx="86" cy="66" r="4" /><C cx="118" cy="66" r="4" />
    <P d="M140 74V46h12l-3.5 5 3.5 5h-12" />
    <P d="M18 40H52M18 50H40" stroke={DIM} /><P d="M46 82H66M78 82H98M110 82H128" stroke={DIM} />
    <Light x={22} y={66} />
  </Art>
);

/** #12 실행 기록 없음 — 첫 노드에 불이 켜진 흐름도 */
export const EmptyFlowNodes = (a: ArtProps) => (
  <Art label="실행을 기다리는 흐름도" {...a}>
    <R x="14" y="46" width="34" height="28" rx="6" />
    <R x="66" y="22" width="34" height="28" rx="6" /><R x="66" y="70" width="34" height="28" rx="6" />
    <R x="118" y="46" width="28" height="28" rx="6" stroke={DIM} />
    <P d="M48 60h5a5 5 0 0 0 5-5V41a5 5 0 0 1 5-5h3M48 60h5a5 5 0 0 1 5 5v14a5 5 0 0 0 5 5h3" />
    <P d="M100 36h4a5 5 0 0 1 5 5v14a5 5 0 0 0 5 5h4M100 84h4a5 5 0 0 0 5-5V65" stroke={DIM} />
    <Light x={31} y={60} />
  </Art>
);

/** #13 산출물 없음 — 첫 줄을 기다리는 문서 */
export const EmptyArtifacts = (a: ArtProps) => (
  <Art label="첫 줄을 기다리는 빈 문서" {...a}>
    <P d="M60 18h32l18 18v52a5 5 0 0 1-5 5H60a5 5 0 0 1-5-5V23a5 5 0 0 1 5-5Z" />
    <P d="M92 18v13a5 5 0 0 0 5 5h13" />
    <P d="M47 28v68a6 6 0 0 0 6 6h44" stroke={DIM} />
    <P d="M80 54h18M67 66h31M67 77h20" stroke={DIM} />
    <Light x={69} y={54} />
  </Art>
);

/** #14 팀원 활동 없음 — 첫 마디를 기다리는 말풍선 */
export const EmptyTeamActivity = (a: ArtProps) => (
  <Art label="첫 마디를 기다리는 말풍선" {...a}>
    <P d="M36 24h62a8 8 0 0 1 8 8v28a8 8 0 0 1-8 8H60L46 80V68H36a8 8 0 0 1-8-8V32a8 8 0 0 1 8-8Z" />
    <P d="M116 48h8a8 8 0 0 1 8 8v28a8 8 0 0 1-8 8h-8v11l-13-11H82a8 8 0 0 1-8-8v-5" stroke={DIM} />
    <C cx="68" cy="46" r="2.5" stroke={DIM} /><C cx="85" cy="46" r="2.5" stroke={DIM} />
    <Light x={50} y={46} />
  </Art>
);

/** #15 일정 없음 — 오늘 자리에 불이 켜진 달력 */
export const EmptySchedule = (a: ArtProps) => (
  <Art label="오늘만 켜진 빈 달력" {...a}>
    <R x="38" y="24" width="84" height="74" rx="7" />
    <P d="M38 43h84M58 18v11M102 18v11" />
    <P d="M54 57h6M77 57h6M100 57h6M54 71h6M100 71h6M54 85h6M77 85h6" stroke={DIM} />
    <Light x={80} y={71} />
  </Art>
);

/** #16 승인 대기·개선안 없음 — 마지막 빈틈까지 닫힌 고리 */
export const EmptyNoSuggestions = (a: ArtProps) => (
  <Art label="모두 처리됨" {...a}>
    <P d="M98.4 34.8A31 31 0 1 0 110.6 55.7" />
    <P d="M66 61l10 10 18-20" />
    <P d="M34 60h6M120 60h6M80 14v5M80 101v5" stroke={DIM} />
    <Light x={106.8} y={44.5} />
  </Art>
);

/** #17 내 AI 미연결 — 떨어진 플러그와 그 사이 */
export const EmptyAiDisconnected = (a: ArtProps) => (
  <Art label="연결이 끊긴 플러그" {...a}>
    <P d="M10 60h20M36 46h16a6 6 0 0 1 6 6v16a6 6 0 0 1-6 6H36a6 6 0 0 1-6-6V52a6 6 0 0 1 6-6Z" />
    <P d="M58 54h8M58 66h8" />
    <P d="M150 60h-20M124 46h-16a6 6 0 0 0-6 6v16a6 6 0 0 0 6 6h16a6 6 0 0 0 6-6V52a6 6 0 0 0-6-6Z" />
    <P d="M110 54h6M110 66h6" stroke={DIM} />
    <Light x={84} y={60} alert />
  </Art>
);

/** #18 권한 없음 — 자물쇠 */
export const EmptyNoPermission = (a: ArtProps) => (
  <Art label="자물쇠" {...a}>
    <R x="52" y="50" width="56" height="46" rx="8" />
    <P d="M64 50V38a16 16 0 0 1 32 0v12" />
    <P d="M80 78v7" />
    <P d="M34 104h92" stroke={DIM} />
    <Light x={80} y={70} alert />
  </Art>
);

/** #19 세션 만료·오프라인 — 끊긴 신호 */
export const EmptyOffline = (a: ArtProps) => (
  <Art label="끊긴 신호" {...a}>
    <P d="M10 62h24l9-20 11 40 9-28 4 8h3" />
    <P d="M94 62h5l7-11 9 23 6-12h29" stroke={DIM} strokeDasharray="3 5" />
    <Light x={82} y={62} alert />
  </Art>
);

/** #20 검색 결과 없음 — 돋보기와 빈 줄 */
export const EmptySearchResult = (a: ArtProps) => (
  <Art label="검색 결과 없음" {...a}>
    <C cx="74" cy="54" r="25" />
    <P d="M92 72l22 22" />
    <P d="M116 36h26M118 50h16M22 36h12M18 50h16M22 64h12" stroke={DIM} />
    <Light x={74} y={54} />
  </Art>
);

/** 미뤄 둔 판단 — 모래시계 */
export const EmptyPending = (a: ArtProps) => (
  <Art label="모래시계" {...a}>
    <P d="M56 20h48M56 100h48" />
    <P d="M62 20c0 24 14 30 14 40S62 76 62 100" /><P d="M98 20c0 24-14 30-14 40s14 16 14 40" />
    <P d="M70 34h20" stroke={DIM} /><P d="M80 64v8" stroke={DIM} strokeDasharray="1.5 4" />
    <Light x={80} y={86} />
  </Art>
);

/** 화면 오류 — 그리다 멈춘 화면 */
export const EmptyBrokenPage = (a: ArtProps) => (
  <Art label="그리다 멈춘 화면" {...a}>
    <P d="M104 95H42a6 6 0 0 1-6-6V31a6 6 0 0 1 6-6h76a6 6 0 0 1 6 6v44" />
    <P d="M36 42h88M44.5 33.5h.01M51.5 33.5h.01" />
    <P d="M49 57h36M49 69h48M49 81h24" stroke={DIM} />
    <Light x={118} y={89} alert />
  </Art>
);

/** 측정 · 시험 대기 — 시료 자리에 불이 켜진 계측 스탠드 */
export const EmptyLabBench = (a: ArtProps) => (
  <Art label="시료 측정을 기다리는 계측대" {...a}>
    <R x="30" y="84" width="100" height="14" rx="4" />
    <P d="M50 84V30h44v14" />
    <C cx="94" cy="76" r="16" stroke={DIM} />
    <Light x={94} y={76} />
  </Art>
);

/** 부품 · BOM 대기 — 첫 칸에 불이 켜진 부품 정리함 */
export const EmptyBomTray = (a: ArtProps) => (
  <Art label="첫 부품을 기다리는 정리함" {...a}>
    <R x="30" y="30" width="100" height="64" rx="6" />
    <P d="M30 62h100M63 30v64M97 30v64" stroke={DIM} />
    <Light x={46} y={46} />
  </Art>
);

const FALLBACK = {
  track: EmptyTrackRail, flow: EmptyFlowNodes, artifacts: EmptyArtifacts, team: EmptyTeamActivity, schedule: EmptySchedule,
  done: EmptyNoSuggestions, ai: EmptyAiDisconnected, locked: EmptyNoPermission, offline: EmptyOffline, search: EmptySearchResult,
  pending: EmptyPending, broken: EmptyBrokenPage, lab: EmptyLabBench, bom: EmptyBomTray,
} as const;
export type EmptyArtKind = keyof typeof FALLBACK;

const descriptions: Record<EmptyArtKind, string> = {
  track: "빈 광학 레일", flow: "연결 전 노드", artifacts: "빈 서류 트레이", team: "빈 회의석",
  schedule: "탁상 달력", done: "완료 표시", ai: "광섬유 커넥터", locked: "잠긴 상자",
  offline: "분리된 전원선", search: "돋보기", pending: "시료 트레이", broken: "금이 간 슬라이드",
  lab: "빈 계측 실험대", bom: "빈 부품 정리함",
};

function studioArt(kind: EmptyArtKind) {
  const LineArt = FALLBACK[kind];
  return function StudioArt({ size = 128 }: ArtProps) {
    const [failed, setFailed] = useState(false);
    if (failed) return <LineArt size={size} />;
    return <img src={`${BEAUTY_MED_BASE}/empty/empty_${kind}.webp${STUDIO_REV}`} alt={descriptions[kind]}
      width={size} height={size * 0.75} loading="lazy" decoding="async" onError={() => setFailed(true)}
      className="mx-auto block h-auto max-w-[45vw]" />;
  };
}

export const EMPTY_ART = Object.fromEntries(
  (Object.keys(FALLBACK) as EmptyArtKind[]).map(kind => [kind, studioArt(kind)]),
) as Record<EmptyArtKind, ReturnType<typeof studioArt>>;
