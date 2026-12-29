import { useState } from "react";
// Platform 1.7.0 라이브 오피스 캐릭터 (SVG · 발끝이 (0,0), 높이 약 44)
//  프리셋 4종: minimal(미니멀 봇) · pixel(픽셀 연구원) · mascot(마스코트) · geometric(기하학 아이콘)
//  소품: 안경 · 헤드셋 · 안전모 · 노트북 · 커피 · 사원증 / 개인 아바타(64×64 PNG)는 머리 자리에 원형으로
//  Platform 1.8.1: 역할별 기본 복장(상의 · 머리 · 손 소품)을 그린다. 그림은 모두 이 파일의 자체 도형이다.
//   React.memo 로 감싸 오피스가 다시 그려질 때 바뀐 캐릭터만 다시 만든다.
//  Platform 4.58.0 (ADR 060): 미니멀 테마의 기본 모습은 Blender 캐릭터 10명이다(Sprite.tsx). 색은 그대로 바꿀 수 있고,
//   소품 · 얼굴 이미지 · 「기존 캐릭터」를 고르거나 그림을 못 읽으면 이 파일의 도형으로 그린다. 바닥 그림자는 흔들리지 않는다.
import { memo, type ReactElement } from "react";
import type { OfficePreset } from "../../api/client";
import type { AgentMeta, HeadWear, OfficeState, Prop, Torso } from "./agents";
import Sprite from "./Sprite";
import { clipOf, hasSprite, tintOf, type Clip } from "./sprites";

const INK = "#09090B";
const HEAD_ACCESSORY = new Set(["glasses", "headset", "helmet"]);

function Accessory({ kind, headY, r }: { kind: string; headY: number; r: number }) {
  switch (kind) {
    case "glasses":
      return <g stroke={INK} strokeWidth={1.6} fill="none"><circle cx={-4} cy={headY} r={2.6} /><circle cx={4} cy={headY} r={2.6} /><path d={`M-1.4 ${headY}h2.8`} /></g>;
    case "headset":
      return <g fill="none" stroke="#27272A" strokeWidth={2}><path d={`M${-r} ${headY} A${r} ${r} 0 0 1 ${r} ${headY}`} /><rect x={-r - 2} y={headY - 1} width={3} height={5} fill="#27272A" /><rect x={r - 1} y={headY - 1} width={3} height={5} fill="#27272A" /></g>;
    case "helmet":
      return <path d={`M${-r - 1} ${headY - 1} A${r + 1} ${r + 1} 0 0 1 ${r + 1} ${headY - 1} Z`} fill="#FCD34D" stroke={INK} strokeWidth={0.8} />;
    case "laptop":
      return <g><rect x={-9} y={-15} width={18} height={10} fill="#3F3F46" stroke="#71717A" strokeWidth={0.8} /><rect x={-11} y={-5} width={22} height={2} fill="#71717A" /></g>;
    case "coffee":
      return <g><rect x={8} y={-17} width={6} height={7} fill="#F4F4F5" /><path d="M14 -15.5a2 2 0 0 1 0 4" stroke="#F4F4F5" fill="none" strokeWidth={1.2} /></g>;
    case "badge":
      return <g><path d="M0 -26 L-3 -18" stroke="#01B2BA" strokeWidth={0.8} /><rect x={-5.5} y={-19} width={5} height={6} fill="#FAFAFA" stroke="#01B2BA" strokeWidth={0.8} /></g>;
    default:
      return null;
  }
}

/** 상의 영역(몸통 사각형)과 머리 중심 */
interface Frame { x0: number; x1: number; y0: number; y1: number; hy: number; hr: number }

function TorsoWear({ kind, f, color }: { kind: Torso; f: Frame; color: string }) {
  const w = f.x1 - f.x0, h = f.y1 - f.y0, mid = (f.x0 + f.x1) / 2;
  const v = (d: number) => `M${mid - d} ${f.y0} L${mid} ${f.y0 + d * 1.4} L${mid + d} ${f.y0}`;
  switch (kind) {
    case "labcoat": // 흰 실험 가운 + 가슴 주머니 펜
      return <g><rect x={f.x0 - 1} y={f.y0} width={w + 2} height={h + 3} fill="#E4E4E7" /><path d={v(3)} fill={color} />
        <path d={`M${mid} ${f.y0 + 4} V${f.y1 + 3}`} stroke="#A1A1AA" strokeWidth={0.7} /><rect x={f.x0 + 2} y={f.y0 + 6} width={4} height={3} fill="#D4D4D8" stroke="#A1A1AA" strokeWidth={0.4} />
        <rect x={f.x0 + 3} y={f.y0 + 4.6} width={0.9} height={2.4} fill="#01B2BA" /></g>;
    case "suit": // 짙은 정장 + 흰 셔츠 + 넥타이(캐릭터 색)
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill="#27272A" /><path d={v(3.4)} fill="#F4F4F5" />
        <path d={`M${mid - 1} ${f.y0 + 1.5} h2 l0.8 ${h * 0.55} l-1.8 1.8 l-1.8 -1.8 Z`} fill={color} /></g>;
    case "blazer": // 캐릭터 색 블레이저 + 짙은 깃
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill={color} /><path d={v(3)} fill="#E4E4E7" />
        <path d={`M${mid - 3} ${f.y0} L${mid - 5} ${f.y0 + 5} L${mid} ${f.y0 + 4.2} Z M${mid + 3} ${f.y0} L${mid + 5} ${f.y0 + 5} L${mid} ${f.y0 + 4.2} Z`} fill={INK} opacity={0.35} />
        <circle cx={mid} cy={f.y0 + h * 0.7} r={0.8} fill={INK} opacity={0.5} /></g>;
    case "cardigan": // 열린 카디건 + 단추
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill={color} /><rect x={mid - 2.2} y={f.y0} width={4.4} height={h} fill="#E4E4E7" />
        {[0.3, 0.55, 0.8].map((t) => <circle key={t} cx={mid + 2.8} cy={f.y0 + h * t} r={0.7} fill={INK} opacity={0.55} />)}</g>;
    case "hoodie": // 후드티 + 끈 + 캥거루 주머니
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill={color} /><path d={`M${f.x0 + 1} ${f.y0} Q${mid} ${f.y0 + 4} ${f.x1 - 1} ${f.y0}`} fill="none" stroke={INK} strokeWidth={1} opacity={0.45} />
        <path d={`M${mid - 1.5} ${f.y0 + 1.5} v3.5 M${mid + 1.5} ${f.y0 + 1.5} v3.5`} stroke="#F4F4F5" strokeWidth={0.7} />
        <rect x={mid - 4.5} y={f.y1 - 5} width={9} height={4} fill={INK} opacity={0.2} /></g>;
    case "safety": // 형광 안전 조끼 + 반사띠
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill="#52525B" /><rect x={f.x0} y={f.y0} width={w} height={h} fill="#F97316" opacity={0.92} />
        <rect x={f.x0} y={f.y0 + h * 0.45} width={w} height={1.6} fill="#E4E4E7" /><rect x={f.x0} y={f.y0 + h * 0.72} width={w} height={1.6} fill="#E4E4E7" />
        <path d={`M${mid} ${f.y0} V${f.y1}`} stroke={INK} strokeWidth={0.6} opacity={0.4} /></g>;
    case "shirt": // 셔츠 + 얇은 넥타이
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill="#E4E4E7" /><path d={v(2.6)} fill="#A1A1AA" />
        <path d={`M${mid - 0.7} ${f.y0 + 1.5} h1.4 l0.4 ${h * 0.6} l-1.1 1.2 l-1.1 -1.2 Z`} fill={color} /></g>;
    case "scarf": // 스웨터 + 목도리
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill={color} /><rect x={f.x0 + 1} y={f.y0 - 1} width={w - 2} height={3} rx={1.4} fill="#E94F45" />
        <rect x={mid + 1} y={f.y0 + 1} width={2.6} height={h * 0.55} fill="#E94F45" /><path d={`M${mid + 1} ${f.y0 + 1 + h * 0.55} h2.6`} stroke="#FCA5A5" strokeWidth={0.8} /></g>;
    case "knitvest": // 셔츠 위 니트 조끼
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill="#E4E4E7" />
        <path d={`M${f.x0 + 1.5} ${f.y0} L${mid} ${f.y0 + 6} L${f.x1 - 1.5} ${f.y0} L${f.x1 - 1.5} ${f.y1} L${f.x0 + 1.5} ${f.y1} Z`} fill={color} />
        {[0.5, 0.75].map((t) => <path key={t} d={`M${f.x0 + 1.5} ${f.y0 + h * t} H${f.x1 - 1.5}`} stroke={INK} strokeWidth={0.5} opacity={0.3} />)}</g>;
    default: // polo: 캐릭터 색 + 깃
      return <g><rect x={f.x0} y={f.y0} width={w} height={h} fill={color} /><path d={`M${mid - 3.5} ${f.y0} L${mid} ${f.y0 + 3} L${mid + 3.5} ${f.y0} L${mid + 2} ${f.y0 + 2.5} L${mid} ${f.y0 + 3} L${mid - 2} ${f.y0 + 2.5} Z`} fill="#F4F4F5" />
        <circle cx={mid} cy={f.y0 + 4.5} r={0.6} fill={INK} opacity={0.5} /></g>;
  }
}

function HeadItem({ kind, f }: { kind: HeadWear; f: Frame }) {
  const { hy, hr } = f;
  switch (kind) {
    case "headset": // 헤드셋 + 마이크
      return <g><path d={`M${-hr} ${hy} A${hr} ${hr} 0 0 1 ${hr} ${hy}`} fill="none" stroke="#27272A" strokeWidth={1.8} />
        <rect x={-hr - 2} y={hy - 1.5} width={3} height={5} fill="#3F3F46" /><rect x={hr - 1} y={hy - 1.5} width={3} height={5} fill="#3F3F46" />
        <path d={`M${hr + 0.5} ${hy + 3} q-1 4 -6 4`} fill="none" stroke="#3F3F46" strokeWidth={1} /><circle cx={hr - 5.8} cy={hy + 7} r={1.1} fill="#01B2BA" /></g>;
    case "glasses":
      return <g stroke={INK} strokeWidth={1.3} fill="#FFFFFF" fillOpacity={0.15}><rect x={-hr + 1} y={hy - 1.6} width={hr - 1.8} height={3.4} rx={1} /><rect x={0.8} y={hy - 1.6} width={hr - 1.8} height={3.4} rx={1} /></g>;
    case "goggles":
      return <g><path d={`M${-hr - 0.5} ${hy - 0.5} H${hr + 0.5}`} stroke="#3F3F46" strokeWidth={1.4} />
        <rect x={-hr + 0.5} y={hy - 2.4} width={hr * 2 - 1} height={4.2} rx={2} fill="#7DD3FC" fillOpacity={0.55} stroke="#27272A" strokeWidth={0.9} /></g>;
    case "helmet":
      return <g><path d={`M${-hr - 1.2} ${hy - 1.5} A${hr + 1.2} ${hr + 1.2} 0 0 1 ${hr + 1.2} ${hy - 1.5} Z`} fill="#FCD34D" stroke={INK} strokeWidth={0.7} />
        <rect x={-hr - 2.4} y={hy - 2.4} width={hr * 2 + 4.8} height={1.8} fill="#EAB308" /><path d={`M0 ${hy - hr - 1} V${hy - 2.4}`} stroke="#EAB308" strokeWidth={1.2} /></g>;
    case "beret":
      return <g><ellipse cx={-1.5} cy={hy - hr + 1.2} rx={hr + 1.6} ry={3.2} fill="#7C3AED" opacity={0.92} /><circle cx={-1.5} cy={hy - hr - 2.2} r={1} fill="#7C3AED" /></g>;
    default:
      return null;
  }
}

/** 손에 든 소품. 몸 오른쪽(화면 기준)에 든다 */
function PropItem({ kind, f }: { kind: Prop; f: Frame }) {
  const x = f.x1 - 1, y = f.y0 + (f.y1 - f.y0) * 0.35;
  switch (kind) {
    case "clipboard":
      return <g><rect x={x} y={y} width={7} height={9} fill="#A16207" /><rect x={x + 1} y={y + 1.4} width={5} height={7} fill="#FAFAFA" />
        <rect x={x + 2.3} y={y - 0.6} width={2.4} height={1.6} fill="#71717A" />{[3, 5, 7].map((d) => <path key={d} d={`M${x + 1.8} ${y + d}h3.4`} stroke="#A1A1AA" strokeWidth={0.6} />)}</g>;
    case "checklist":
      return <g><rect x={x} y={y} width={7} height={9} fill="#3F3F46" /><rect x={x + 1} y={y + 1.2} width={5} height={7.2} fill="#FAFAFA" />
        {[3, 5.5].map((d) => <path key={d} d={`M${x + 1.6} ${y + d} l0.9 0.9 l1.6 -1.8`} stroke="#16A34A" strokeWidth={0.8} fill="none" />)}
        <path d={`M${x + 4.4} ${y + 3.2}h1.2 M${x + 4.4} ${y + 5.7}h1.2`} stroke="#A1A1AA" strokeWidth={0.6} /></g>;
    case "tablet":
      return <g><rect x={x} y={y} width={7} height={9.5} rx={1} fill="#18181B" stroke="#52525B" strokeWidth={0.7} />
        <path d={`M${x + 1.5} ${y + 7} l1.6 -2 l1.4 1 l1.6 -3`} stroke="#01B2BA" strokeWidth={0.8} fill="none" /></g>;
    case "book":
      return <g><rect x={x} y={y + 1} width={7} height={8.5} fill="#1D4ED8" /><rect x={x} y={y + 1} width={1.4} height={8.5} fill="#1E3A8A" />
        <path d={`M${x + 2.6} ${y + 3.5}h3`} stroke="#BFDBFE" strokeWidth={0.7} /></g>;
    case "probe":
      return <g><path d={`M${x + 1} ${y + 9} L${x + 6} ${y}`} stroke="#E94F45" strokeWidth={1.6} strokeLinecap="round" /><path d={`M${x + 6} ${y} l1 -1.8`} stroke="#D4D4D8" strokeWidth={0.8} />
        <path d={`M${x + 1} ${y + 9} q-3 4 -6 3`} fill="none" stroke="#E94F45" strokeWidth={0.7} /></g>;
    case "laptop":
      return <g><rect x={f.x0 - 1} y={f.y1 - 7} width={f.x1 - f.x0 + 2} height={6} fill="#3F3F46" stroke="#71717A" strokeWidth={0.7} />
        <circle cx={(f.x0 + f.x1) / 2} cy={f.y1 - 4} r={1} fill="#A1A1AA" /><rect x={f.x0 - 2.5} y={f.y1 - 1.2} width={f.x1 - f.x0 + 5} height={1.6} fill="#71717A" /></g>;
    case "caliper":
      return <g stroke="#D4D4D8" strokeWidth={1} fill="none"><path d={`M${x + 1} ${y + 9} V${y}`} /><path d={`M${x + 1} ${y + 0.6} h5 M${x + 1} ${y + 4} h4`} /></g>;
    case "palette":
      return <g><ellipse cx={x + 3.5} cy={y + 4.5} rx={4.2} ry={3.2} fill="#D6C7A1" />{[["#E94F45", -1.8, -1], ["#60A5FA", 0.4, -1.8], ["#73B956", 2, 0]].map(([c, dx, dy]) => <circle key={c as string} cx={x + 3.5 + (dx as number)} cy={y + 4.5 + (dy as number)} r={0.9} fill={c as string} />)}</g>;
    case "calendar":
      return <g><rect x={x} y={y} width={8} height={8} fill="#FAFAFA" /><rect x={x} y={y} width={8} height={2.2} fill="#01B2BA" />
        {[0, 1, 2].map((r) => [0, 1, 2].map((c) => <rect key={`${r}${c}`} x={x + 1 + c * 2.2} y={y + 3 + r * 1.6} width={1.4} height={1} fill={r === 1 && c === 1 ? "#E94F45" : "#A1A1AA"} />))}</g>;
    default:
      return null;
  }
}

function Avatar({ href, cx, cy, r, id }: { href: string; cx: number; cy: number; r: number; id: string }) {
  return (
    <g>
      <clipPath id={`av-${id}`}><circle cx={cx} cy={cy} r={r} /></clipPath>
      <image href={href} x={cx - r} y={cy - r} width={r * 2} height={r * 2} clipPath={`url(#av-${id})`} preserveAspectRatio="xMidYMid slice" />
      <circle cx={cx} cy={cy} r={r} fill="none" stroke="#3F3F46" strokeWidth={1} />
    </g>
  );
}

function Shape({ shape, color, s }: { shape: AgentMeta["shape"]; color: string; s: number }) {
  const y = -s - 4;
  switch (shape) {
    case "circle": return <circle cx={0} cy={y} r={s} fill={color} />;
    case "square": return <rect x={-s} y={y - s} width={s * 2} height={s * 2} fill={color} />;
    case "triangle": return <path d={`M0 ${y - s * 1.1} L${s * 1.1} ${y + s * 0.9} L${-s * 1.1} ${y + s * 0.9} Z`} fill={color} />;
    case "diamond": return <path d={`M0 ${y - s * 1.2} L${s * 1.1} ${y} L0 ${y + s * 1.2} L${-s * 1.1} ${y} Z`} fill={color} />;
    default: {
      const p = Array.from({ length: 6 }, (_, i) => { const a = Math.PI / 6 + (i * Math.PI) / 3; return `${(Math.cos(a) * s).toFixed(1)},${(y + Math.sin(a) * s).toFixed(1)}`; }).join(" ");
      return <polygon points={p} fill={color} />;
    }
  }
}

/** 오피스 장면이 정한 지금 동작. 없으면 상태에 맞는 정지 그림이다 */
export interface Act { clip: Clip; moving: boolean; once?: boolean; flip?: boolean }

function Character({ meta, preset, color, accessory, avatar, bodyImage, classic, state, uid, animate = false, act, big, onEnd }: {
  meta: AgentMeta; preset: OfficePreset; color: string; accessory: string; avatar: string; state: OfficeState; uid: string; animate?: boolean; bodyImage?: string; classic?: boolean;
  act?: Act; /** 크게 보는 자리(꾸미기 미리보기) */ big?: boolean; onEnd?: () => void;
}) {
  // 1.23.0: 바닥 접지 그림자 — 가장자리가 부드럽게 사라지는 그라데이션(단색 타원의 딱딱한 테두리 제거)
  const shadow = <g><defs><radialGradient id={`sh-${uid}`}><stop offset="0" stopColor="#000" stopOpacity="0.55" /><stop offset="0.6" stopColor="#000" stopOpacity="0.28" /><stop offset="1" stopColor="#000" stopOpacity="0" /></radialGradient></defs>
    <ellipse cx={0} cy={0.5} rx={13} ry={4.8} fill={`url(#sh-${uid})`} /></g>;
  const [failed, setFailed] = useState("");
  // 동작 띠가 없는 그림은 일하는 동안 몸만 살짝 오르내린다. 그림자는 바닥에 남는다
  const bob = animate && state !== "idle" && state !== "error" ? "office-bob" : undefined;
  if (bodyImage && bodyImage !== failed) {
    return <g>{shadow}<g className={bob}><image href={bodyImage} x={-19.2} y={-45} width={38.4} height={48} onError={() => setFailed(bodyImage)} /></g></g>;
  }
  if (!avatar && !classic && preset === "minimal" && hasSprite(meta.id) && failed !== meta.id) {
    const now = act ?? { clip: clipOf(state), moving: false };
    return <g>{shadow}<Sprite id={meta.id} color={tintOf(color, meta.color)} {...now} big={big} onEnd={onEnd} onFail={() => setFailed(meta.id)} /></g>;
  }
  const dim = state === "idle" ? 0.78 : 1;
  const o = meta.outfit;
  const showHead = !avatar && !HEAD_ACCESSORY.has(accessory);
  let body: ReactElement;
  let headY = -30;
  let headR = 7;
  if (preset === "geometric") {
    headY = -18; headR = 8;
    body = <g opacity={dim}><Shape shape={meta.shape} color={color} s={10} />
      {avatar && <Avatar href={avatar} cx={0} cy={-14} r={9} id={uid} />}</g>;
  } else if (preset === "pixel") {
    headY = -36; headR = 8;
    const f: Frame = { x0: -9, x1: 9, y0: -27, y1: -12, hy: -36, hr: 8 };
    const px = (x: number, y: number, w: number, h: number, c: string) => <rect x={x * 3} y={y * 3} width={w * 3} height={h * 3} fill={c} />;
    body = (
      <g opacity={dim} shapeRendering="crispEdges">
        {px(-2, -4, 2, 4, "#3F3F46")}{px(0, -4, 2, 4, "#3F3F46")}
        {px(-4, -8, 1, 3, color)}{px(3, -8, 1, 3, color)}
        <TorsoWear kind={o.torso} f={f} color={color} />
        {avatar ? null : <>{px(-3, -14, 6, 5, "#E7C9A9")}{px(-3, -15, 6, 2, "#27272A")}{px(-2, -12, 1, 1, INK)}{px(1, -12, 1, 1, INK)}</>}
        {avatar && <Avatar href={avatar} cx={0} cy={-35} r={8} id={uid} />}
        {showHead && <HeadItem kind={o.head} f={f} />}
        <PropItem kind={o.prop} f={f} />
      </g>
    );
  } else if (preset === "mascot") {
    headY = -20; headR = 11;
    const f: Frame = { x0: -10, x1: 10, y0: -13, y1: -3, hy: -22, hr: 10 };
    body = (
      <g opacity={dim} className={animate && state !== "idle" ? "office-wiggle" : ""}>
        <path d="M-13 -2 C-15 -22 -8 -32 0 -32 C8 -32 15 -22 13 -2 Z" fill={color} />
        {avatar ? <Avatar href={avatar} cx={0} cy={-19} r={9} id={uid} /> : <>
          <circle cx={-4.5} cy={-19} r={2.2} fill={INK} /><circle cx={4.5} cy={-19} r={2.2} fill={INK} />
          <circle cx={-3.8} cy={-19.8} r={0.7} fill="#fff" /><circle cx={5.2} cy={-19.8} r={0.7} fill="#fff" />
          <path d="M-2.5 -14 q2.5 2 5 0" stroke={INK} strokeWidth={1.2} fill="none" strokeLinecap="round" />
          <circle cx={-8} cy={-15} r={1.8} fill="#F9A8D4" opacity={0.55} /><circle cx={8} cy={-15} r={1.8} fill="#F9A8D4" opacity={0.55} /></>}
        <path d="M-2 -32 q2 -6 5 -5" stroke={color} strokeWidth={2} fill="none" strokeLinecap="round" />
        {showHead && o.head !== "glasses" && o.head !== "goggles" && <HeadItem kind={o.head} f={{ ...f, hy: -24, hr: 11 }} />}
        <PropItem kind={o.prop} f={f} />
      </g>
    );
  } else {
    // minimal 봇: 몸통 사각 + 원형 머리 + 바이저, 몸통 위에 역할 복장
    const f: Frame = { x0: -10, x1: 10, y0: -22, y1: -7, hy: -30, hr: 7.5 };
    const eyewear = o.head === "glasses" || o.head === "goggles";
    body = (
      <g opacity={dim}>
        <rect x={-7} y={-8} width={5} height={8} fill="#3F3F46" /><rect x={2} y={-8} width={5} height={8} fill="#3F3F46" />
        <rect x={-10} y={-22} width={20} height={15} rx={3} fill={color} />
        <TorsoWear kind={o.torso} f={f} color={color} />
        {avatar ? <Avatar href={avatar} cx={0} cy={-30} r={8} id={uid} /> : <>
          <circle cx={0} cy={-30} r={7.5} fill={color} />
          {!(showHead && eyewear) && <><rect x={-5.5} y={-32} width={11} height={4} rx={2} fill={INK} />
            <circle cx={-2.5} cy={-30} r={0.9} fill="#01B2BA" /><circle cx={2.5} cy={-30} r={0.9} fill="#01B2BA" /></>}
          {showHead && eyewear && <><circle cx={-2.6} cy={-29.8} r={0.9} fill={INK} /><circle cx={2.6} cy={-29.8} r={0.9} fill={INK} /></>}</>}
        {showHead && <HeadItem kind={o.head} f={f} />}
        {o.head !== "helmet" && o.head !== "beret" || !showHead ? <>
          <path d="M0 -37.5 v-3" stroke={color} strokeWidth={1.4} /><circle cx={0} cy={-41.5} r={1.4} fill={state === "error" ? "#E94F45" : state === "idle" ? "#52525B" : "#73B956"} /></> : null}
        <PropItem kind={o.prop} f={f} />
      </g>
    );
  }
  return (
    <g>
      {shadow}
      <g className={bob}>
        {body}
        {!avatar && <Accessory kind={accessory} headY={headY} r={headR} />}
        {avatar && accessory && ["laptop", "coffee", "badge"].includes(accessory) && <Accessory kind={accessory} headY={headY} r={headR} />}
      </g>
    </g>
  );
}

export default memo(Character);
