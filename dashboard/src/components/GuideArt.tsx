// Platform 1.6.1 · 처음 쓰는 사람용 안내 일러스트 6종 (RD-AX_Readability_Asset_Pack illustrations/guide)
// 규격: viewBox 0 0 320 200 · 선 1.5px #E4E4E7 · 강조 점 1곳(Teal, 병목만 Coral). 원본 SVG는 assets/brand/illustrations/guide/
// 빈 화면 선화(EmptyArt.tsx)와 같은 .art-draw 로 선이 그려지며 나타난다. 모션 줄이기 설정이면 바로 완성된 그림.
// 원본의 <g> 묶음은 풀어서 도형마다 직접 자식으로 두었다(그리기 순서·지연을 CSS 가 도형 단위로 주기 때문).
import type { ReactNode, SVGProps } from "react";

// 4.12.3: 색은 테마 변수(design-tokens.css --illust-*, 9.11)
const LINE = "var(--illust-guide)";
const TEAL = "var(--illust-accent)";
const CORAL = "var(--illust-alert)";

function Frame({ label, size = 320, children }: { label: string; size?: number; children: ReactNode }) {
  return (
    <svg viewBox="0 0 320 200" width={size} height={(size * 200) / 320} role="img" aria-label={label}
      className="art-draw mx-auto block h-auto max-w-full" fill="none" stroke={LINE} strokeWidth={1.5}
      strokeLinecap="round" strokeLinejoin="round">
      {children}
    </svg>
  );
}
// 실선만 pathLength=1 (점선에 주면 간격이 길이 1 기준으로 바뀌어 실선이 된다)
const len = (dash: unknown) => (dash === undefined ? { pathLength: 1 } : {});
const P = (p: SVGProps<SVGPathElement>) => <path {...len(p.strokeDasharray)} {...p} />;
const R = (p: SVGProps<SVGRectElement>) => <rect {...len(p.strokeDasharray)} {...p} />;
const C = (p: SVGProps<SVGCircleElement>) => <circle {...len(p.strokeDasharray)} {...p} />;
/** 채운 점(강조·손잡이)은 선 그리기 대신 마지막에 나타난다 (.art-dot) */
const Dot = ({ fill, ...p }: SVGProps<SVGCircleElement>) => <circle className="art-dot" stroke="none" fill={fill} {...p} />;

type Props = { size?: number };

export const GuideWelcome = ({ size }: Props) => (
  <Frame label="열린 문 너머의 대시보드" size={size}>
    <P d="M88 152V54a2 2 0 0 1 2-2h54a2 2 0 0 1 2 2v98" />
    <P d="M88 52l34 12v88l-34 0" />
    <P d="M72 152h176" opacity={0.45} />
    <R x="158" y="64" width="76" height="68" rx="2" />
    <P d="M158 84h76M196 84v48M158 108h38" opacity={0.7} />
    <Dot cx="114" cy="108" r="2" fill={LINE} />
    <Dot cx="177" cy="96" r="4" fill={TEAL} />
  </Frame>
);

export const GuideFirstIdea = ({ size }: Props) => (
  <Frame label="빈 아이디어 메모 카드" size={size}>
    <P d="M112 52h98a2 2 0 0 1 2 2v82" opacity={0.35} strokeDasharray="3 4" />
    <R x="98" y="62" width="106" height="84" rx="2" />
    <P d="M112 78h40" opacity={0.6} />
    <P d="M151 96v24M139 108h24" />
    <Dot cx="204" cy="62" r="4.5" fill={TEAL} />
  </Frame>
);

export const GuideSlack = ({ size }: Props) => (
  <Frame label="Slack 메시지가 문서가 되는 흐름" size={size}>
    <P d="M76 74a2 2 0 0 1 2-2h58a2 2 0 0 1 2 2v40a2 2 0 0 1-2 2h-36l-14 12v-12h-8a2 2 0 0 1-2-2V74Z" />
    <P d="M90 90h34M90 102h22" opacity={0.7} />
    <P d="M150 96h24" />
    <P d="M168 90l6 6-6 6" />
    <P d="M188 64h42l12 12v60a2 2 0 0 1-2 2h-52a2 2 0 0 1-2-2V66a2 2 0 0 1 2-2Z" />
    <P d="M230 64v12h12" />
    <P d="M198 92h32M198 106h32M198 120h20" opacity={0.7} />
    <Dot cx="162" cy="96" r="3.5" fill={TEAL} />
  </Frame>
);

export const GuideConnect = ({ size }: Props) => (
  <Frame label="내 PC와 서버를 잇는 연결" size={size}>
    <R x="74" y="76" width="54" height="36" rx="2" />
    <P d="M66 118h70" />
    <P d="M138 98h48" strokeDasharray="4 4" />
    <R x="196" y="66" width="48" height="28" rx="2" />
    <R x="196" y="102" width="48" height="28" rx="2" />
    <P d="M206 80h18M206 116h18" opacity={0.7} />
    <Dot cx="234" cy="80" r="1.5" fill={LINE} />
    <Dot cx="234" cy="116" r="1.5" fill={LINE} />
    <Dot cx="162" cy="98" r="4.5" fill={TEAL} />
  </Frame>
);

export const GuideApproval = ({ size }: Props) => (
  <Frame label="문서 확인, 승인, 공유 흐름" size={size}>
    <R x="76" y="66" width="48" height="66" rx="2" />
    <P d="M86 84h28M86 98h28M86 112h18" opacity={0.7} />
    <P d="M132 99h14" />
    <C cx="168" cy="99" r="18" />
    <P d="M160 99l5.5 5.5L177 93" stroke={TEAL} />
    <P d="M192 99h44" />
    <P d="M228 91l8 8-8 8" />
    <P d="M214 99c0-10 8-16 18-16" opacity={0.45} />
    <Dot cx="242" cy="99" r="3.5" fill={TEAL} />
  </Frame>
);

export const GuideBottleneck = ({ size }: Props) => (
  <Frame label="좁아지는 흐름과 병목 지점" size={size}>
    <P d="M84 64h46l36 26h70" />
    <P d="M84 136h46l36-26h70" />
    <P d="M96 84h24M96 100h34M96 116h24" opacity={0.55} />
    <P d="M188 100h42" strokeDasharray="3 4" opacity={0.55} />
    <Dot cx="168" cy="100" r="5" fill={CORAL} />
  </Frame>
);

export const GUIDE_ART = {
  welcome: GuideWelcome, firstIdea: GuideFirstIdea, slack: GuideSlack,
  connect: GuideConnect, approval: GuideApproval, bottleneck: GuideBottleneck,
} as const;
export type GuideArtKind = keyof typeof GUIDE_ART;
