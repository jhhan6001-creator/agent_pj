// Platform 1.0.3 · 빈 화면 선화 12종 (EASYTEM 에셋 명세 3장)
// 규격: viewBox 0 0 160 120 · 단색 선 1.5px · round cap/join · 기본 선 #52525B~#71717A · 포인트 1곳만 Teal(경고류는 Coral)
// 나타날 때 선이 그려진다(.art-draw, index.css). 모션 줄이기 설정이면 바로 완성된 그림.
import type { ReactNode } from "react";
import type { AgentAssetKey, TrackAssetKey } from "../lib/tactileAssets";
import { TactileIcon } from "./fx/TactileIcon";

// 4.12.3: 색은 테마 변수(design-tokens.css --illust-*, 9.11)
const BASE = "var(--illust-color)";
const DIM = "var(--illust-dim)";
const TEAL = "var(--illust-accent)";
const CORAL = "var(--illust-alert)";

// 4.17.0 (ADR 042): 일을 맡는 빈 화면 6종은 오른쪽 아래에 그 일을 하는 에이전트 · 트랙의 3D 아이콘(44px, 장식)을 포인트로 둔다.
//   선화의 청록 포인트는 그대로. 잠금 · 끊김 · 대기 · 정지 같은 상태 화면에는 붙이지 않는다(차분하게).
type Point = { agent: AgentAssetKey } | { track: TrackAssetKey };
function Art({ label, point, children }: { label: string; point?: Point; children: ReactNode }) {
  const svg = (
    <svg viewBox="0 0 160 120" width={160} height={120} role="img" aria-label={label} className="art-draw mx-auto block h-auto max-w-[45vw]"
      fill="none" stroke={BASE} strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round">
      {children}
    </svg>
  );
  if (!point) return svg;
  return (
    <span className="relative mx-auto block w-fit">
      {svg}
      <TactileIcon {...point} size={44} className="absolute -bottom-1 -right-3" />
    </span>
  );
}
// 실선만 pathLength=1 (그리기 애니메이션용). 점선에 주면 점선 간격까지 길이 1 기준으로 바뀌어 실선이 된다
const len = (dash: unknown) => (dash === undefined ? { pathLength: 1 } : {});
const P = (props: React.SVGProps<SVGPathElement>) => <path {...len(props.strokeDasharray)} {...props} />;
const C = (props: React.SVGProps<SVGCircleElement>) => <circle {...len(props.strokeDasharray)} {...props} />;
const R = (props: React.SVGProps<SVGRectElement>) => <rect {...len(props.strokeDasharray)} {...props} />;

/** #11 정식 과제 없음 — 빈 트랙 레일 + 점선 마커 */
export const EmptyTrackRail = () => (
  <Art label="빈 과제 트랙" point={{ track: "integrated_poc" }}>
    <P d="M20 46 H140" stroke={DIM} /><P d="M20 74 H140" stroke={DIM} />
    {[34, 58, 82, 106, 130].map((x) => <P key={x} d={`M${x - 4} 42 V78`} stroke={DIM} />)}
    <R x="44" y="53" width="22" height="14" rx="2" strokeDasharray="3 3" />
    <C cx="104" cy="60" r="5" stroke={TEAL} />
    <P d="M70 60 H96" strokeDasharray="2 4" />
  </Art>
);

/** #12 실행 기록 없음 — 점선으로 연결 대기 중인 노드 3개 */
export const EmptyFlowNodes = () => (
  <Art label="연결 대기 중인 흐름도 노드" point={{ agent: "planner" }}>
    <R x="16" y="48" width="30" height="24" rx="3" />
    <R x="65" y="30" width="30" height="24" rx="3" />
    <R x="114" y="62" width="30" height="24" rx="3" stroke={TEAL} />
    <P d="M46 60 C56 60 56 42 65 42" strokeDasharray="3 4" stroke={DIM} />
    <P d="M95 42 C106 42 104 74 114 74" strokeDasharray="3 4" stroke={DIM} />
    <C cx="129" cy="74" r="2" stroke={TEAL} />
  </Art>
);

/** #13 산출물 없음 — 빈 문서 묶음 + 점선 체크 영역 */
export const EmptyArtifacts = () => (
  <Art label="빈 산출물 문서 묶음" point={{ agent: "ppt_builder" }}>
    <P d="M52 26 H96 L108 38 V96 H52 Z" stroke={DIM} />
    <P d="M44 32 H88 L100 44 V102 H44 Z" />
    <P d="M88 32 V44 H100" />
    <P d="M54 58 H88" stroke={DIM} /><P d="M54 66 H80" stroke={DIM} />
    <R x="54" y="78" width="14" height="14" rx="2" strokeDasharray="2.5 2.5" stroke={TEAL} />
    <P d="M74 85 H90" stroke={DIM} />
  </Art>
);

/** #14 팀원 활동 없음 — 빈 말풍선 */
export const EmptyTeamActivity = () => (
  <Art label="빈 말풍선" point={{ agent: "strategist" }}>
    <P d="M34 30 H100 A8 8 0 0 1 108 38 V66 A8 8 0 0 1 100 74 H62 L48 86 V74 H34 A8 8 0 0 1 26 66 V38 A8 8 0 0 1 34 30 Z" />
    <P d="M108 60 H126 A8 8 0 0 1 134 68 V86 A8 8 0 0 1 126 94 H118 V104 L106 94 H82 A8 8 0 0 1 74 86 V74" stroke={DIM} />
    <C cx="54" cy="52" r="2" stroke={TEAL} /><C cx="67" cy="52" r="2" stroke={DIM} /><C cx="80" cy="52" r="2" stroke={DIM} />
  </Art>
);

/** #15 일정 없음 — 빈 달력 한 칸 */
export const EmptySchedule = () => (
  <Art label="빈 달력" point={{ agent: "pmo_wbs" }}>
    <R x="40" y="28" width="80" height="70" rx="4" />
    <P d="M40 44 H120" /><P d="M58 22 V34" /><P d="M102 22 V34" />
    <P d="M66 44 V98" stroke={DIM} /><P d="M93 44 V98" stroke={DIM} /><P d="M40 71 H120" stroke={DIM} />
    <R x="70" y="75" width="19" height="19" rx="2" stroke={TEAL} strokeDasharray="3 3" />
  </Art>
);

/** #16 승인 대기·개선안 없음 — 원 안의 얇은 체크 */
export const EmptyNoSuggestions = () => (
  <Art label="모두 처리됨">
    <C cx="80" cy="60" r="30" />
    <C cx="80" cy="60" r="38" stroke={DIM} strokeDasharray="2 5" />
    <P d="M67 61 L76 70 L94 51" stroke={TEAL} />
  </Art>
);

/** #17 내 AI 미연결 — 끊긴 플러그 2개 */
export const EmptyAiDisconnected = () => (
  <Art label="연결이 끊긴 플러그">
    <P d="M14 60 H40" stroke={DIM} />
    <R x="40" y="48" width="22" height="24" rx="3" />
    <P d="M62 54 H72" /><P d="M62 66 H72" />
    <R x="98" y="48" width="22" height="24" rx="3" />
    <P d="M90 54 H98" /><P d="M90 66 H98" stroke={DIM} />
    <P d="M120 60 H146" stroke={DIM} />
    <P d="M80 40 L77 48 M86 42 L82 49 M80 80 L77 72 M86 78 L82 71" stroke={CORAL} />
  </Art>
);

/** #18 권한 없음 — 자물쇠 */
export const EmptyNoPermission = () => (
  <Art label="자물쇠">
    <R x="56" y="54" width="48" height="40" rx="5" />
    <P d="M66 54 V42 A14 14 0 0 1 94 42 V54" />
    <C cx="80" cy="70" r="4" stroke={CORAL} /><P d="M80 74 V82" stroke={CORAL} />
    <P d="M40 100 H120" stroke={DIM} strokeDasharray="2 5" />
  </Art>
);

/** #19 세션 만료·오프라인 — 끊긴 신호 파형 */
export const EmptyOffline = () => (
  <Art label="끊긴 신호">
    <P d="M14 62 H38 L46 44 L56 80 L64 54 L70 62 H76" />
    <P d="M88 62 H94 L100 54 L108 74 L114 62 H146" stroke={DIM} strokeDasharray="3 4" />
    <P d="M78 52 L86 72" stroke={CORAL} />
  </Art>
);

/** #20 검색 결과 없음 — 돋보기 + 빈 문서 라인 */
export const EmptySearchResult = () => (
  <Art label="검색 결과 없음" point={{ agent: "researcher" }}>
    <P d="M30 34 H78" stroke={DIM} /><P d="M30 46 H70" stroke={DIM} /><P d="M30 58 H62" stroke={DIM} /><P d="M30 70 H56" stroke={DIM} />
    <C cx="98" cy="60" r="20" />
    <P d="M112 74 L128 90" stroke={TEAL} />
    <P d="M90 60 H106" stroke={DIM} strokeDasharray="2 4" />
  </Art>
);

/** #21 가입 승인 대기 — 모래시계 */
export const EmptyPendingApproval = () => (
  <Art label="승인 대기 모래시계">
    <P d="M60 24 H100" /><P d="M60 96 H100" />
    <P d="M64 24 C64 46 80 50 80 60 C80 70 64 74 64 96" />
    <P d="M96 24 C96 46 80 50 80 60 C80 70 96 74 96 96" />
    <P d="M70 88 C74 80 86 80 90 88 Z" stroke={TEAL} />
    <P d="M80 62 V76" stroke={TEAL} strokeDasharray="1.5 3.5" />
  </Art>
);

/** #22 계정 정지·거절 — 일시정지 심볼 */
export const EmptyAccountSuspended = () => (
  <Art label="일시 정지">
    <C cx="80" cy="60" r="32" />
    <P d="M72 46 V74" stroke={CORAL} /><P d="M88 46 V74" stroke={CORAL} />
    <P d="M36 60 H44 M116 60 H124" stroke={DIM} />
  </Art>
);

export const EMPTY_ART = {
  track: EmptyTrackRail, flow: EmptyFlowNodes, artifacts: EmptyArtifacts, team: EmptyTeamActivity, schedule: EmptySchedule,
  done: EmptyNoSuggestions, ai: EmptyAiDisconnected, locked: EmptyNoPermission, offline: EmptyOffline, search: EmptySearchResult,
  pending: EmptyPendingApproval, suspended: EmptyAccountSuspended,
} as const;
export type EmptyArtKind = keyof typeof EMPTY_ART;
