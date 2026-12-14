// Platform 1.7.0 라이브 오피스 캐릭터 (SVG · 발끝이 (0,0), 높이 약 44)
//  프리셋 4종: minimal(미니멀 봇) · pixel(픽셀 연구원) · mascot(마스코트) · geometric(기하학 아이콘)
//  소품: 안경 · 헤드셋 · 안전모 · 노트북 · 커피 · 사원증 / 개인 아바타(64×64 PNG)는 머리 자리에 원형으로
import type { ReactElement } from "react";
import type { OfficePreset } from "../../api/client";
import type { AgentMeta, OfficeState } from "./agents";

const INK = "#09090B";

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

export default function Character({ meta, preset, color, accessory, avatar, state, uid }: {
  meta: AgentMeta; preset: OfficePreset; color: string; accessory: string; avatar: string; state: OfficeState; uid: string;
}) {
  const shadow = <ellipse cx={0} cy={0} rx={11} ry={4} fill="#000" opacity={0.45} />;
  const dim = state === "idle" ? 0.78 : 1;
  let body: ReactElement;
  let headY = -30;
  let headR = 7;
  if (preset === "geometric") {
    headY = -18; headR = 8;
    body = <g opacity={dim}><Shape shape={meta.shape} color={color} s={10} />
      {avatar && <Avatar href={avatar} cx={0} cy={-14} r={9} id={uid} />}</g>;
  } else if (preset === "pixel") {
    headY = -30; headR = 7;
    const px = (x: number, y: number, w: number, h: number, f: string) => <rect x={x * 3} y={y * 3} width={w * 3} height={h * 3} fill={f} />;
    body = (
      <g opacity={dim} shapeRendering="crispEdges">
        {px(-2, -4, 2, 4, "#3F3F46")}{px(0, -4, 2, 4, "#3F3F46")}
        {px(-3, -9, 6, 5, color)}{px(-4, -8, 1, 3, color)}{px(3, -8, 1, 3, color)}
        {px(-1, -9, 2, 2, "#FAFAFA")}
        {avatar ? null : <>{px(-3, -14, 6, 5, "#E7C9A9")}{px(-3, -15, 6, 2, "#27272A")}{px(-2, -12, 1, 1, INK)}{px(1, -12, 1, 1, INK)}</>}
        {avatar && <Avatar href={avatar} cx={0} cy={-35} r={8} id={uid} />}
      </g>
    );
  } else if (preset === "mascot") {
    headY = -20; headR = 11;
    body = (
      <g opacity={dim} className={state === "idle" ? "" : "office-wiggle"}>
        <path d="M-13 -2 C-15 -22 -8 -32 0 -32 C8 -32 15 -22 13 -2 Z" fill={color} />
        {avatar ? <Avatar href={avatar} cx={0} cy={-19} r={9} id={uid} /> : <>
          <circle cx={-4.5} cy={-19} r={2.2} fill={INK} /><circle cx={4.5} cy={-19} r={2.2} fill={INK} />
          <circle cx={-3.8} cy={-19.8} r={0.7} fill="#fff" /><circle cx={5.2} cy={-19.8} r={0.7} fill="#fff" />
          <path d="M-2.5 -14 q2.5 2 5 0" stroke={INK} strokeWidth={1.2} fill="none" strokeLinecap="round" />
          <circle cx={-8} cy={-15} r={1.8} fill="#F9A8D4" opacity={0.55} /><circle cx={8} cy={-15} r={1.8} fill="#F9A8D4" opacity={0.55} /></>}
        <path d="M-2 -32 q2 -6 5 -5" stroke={color} strokeWidth={2} fill="none" strokeLinecap="round" />
      </g>
    );
  } else {
    // minimal 봇: 몸통 사각 + 원형 머리 + 바이저
    body = (
      <g opacity={dim}>
        <rect x={-7} y={-8} width={5} height={8} fill="#3F3F46" /><rect x={2} y={-8} width={5} height={8} fill="#3F3F46" />
        <rect x={-10} y={-22} width={20} height={15} rx={3} fill={color} />
        <rect x={-6} y={-18} width={12} height={2} fill={INK} opacity={0.25} />
        {avatar ? <Avatar href={avatar} cx={0} cy={-30} r={8} id={uid} /> : <>
          <circle cx={0} cy={-30} r={7.5} fill={color} />
          <rect x={-5.5} y={-32} width={11} height={4} rx={2} fill={INK} />
          <circle cx={-2.5} cy={-30} r={0.9} fill="#01B2BA" /><circle cx={2.5} cy={-30} r={0.9} fill="#01B2BA" /></>}
        <path d="M0 -37.5 v-3" stroke={color} strokeWidth={1.4} /><circle cx={0} cy={-41.5} r={1.4} fill={state === "error" ? "#E94F45" : state === "idle" ? "#52525B" : "#73B956"} />
      </g>
    );
  }
  return (
    <g className={state === "idle" ? "office-breathe" : state === "error" ? "" : "office-bob"}>
      {shadow}
      {body}
      {!avatar && <Accessory kind={accessory} headY={headY} r={headR} />}
      {avatar && accessory && ["laptop", "coffee", "badge"].includes(accessory) && <Accessory kind={accessory} headY={headY} r={headR} />}
    </g>
  );
}
