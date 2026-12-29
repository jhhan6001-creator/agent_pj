// Platform 1.7.0 ~ 4.60.0 의 선으로 그린 사무실과 조명. 4.61.0 부터는 방 그림(OfficeRoom)을 받지 못했을 때만 보인다
import { memo, type ReactElement } from "react";
import { ZONES, type AgentLive, type Zone } from "./agents";
import { FRAME, ZONE_RECT, iso } from "./floor";
import type { OfficePalette } from "./palette";

const pts = (...p: [number, number][]) => p.map(([x, y]) => iso(x, y).join(",")).join(" ");

function IsoBox({ P, x, y, w, d, h, z = 0, top = P.boxTop, side = P.boxSide, front = P.boxFront, stroke = P.boxLine }: {
  P: OfficePalette; x: number; y: number; w: number; d: number; h: number; z?: number; top?: string; side?: string; front?: string; stroke?: string;
}) {
  const up = (p: [number, number], k: number): [number, number] => [p[0], p[1] - k];
  const a = iso(x, y), b = iso(x + w, y), c = iso(x + w, y + d), e = iso(x, y + d);
  const s = (...p: [number, number][]) => p.map((q) => q.join(",")).join(" ");
  return (
    <g stroke={stroke} strokeWidth={0.8}>
      <polygon points={s(up(e, z), up(c, z), up(c, z + h), up(e, z + h))} fill={front} />
      <polygon points={s(up(c, z), up(b, z), up(b, z + h), up(c, z + h))} fill={side} />
      <polygon points={s(up(a, z + h), up(b, z + h), up(c, z + h), up(e, z + h))} fill={top} />
    </g>
  );
}

// 뒷벽(y=0)과 왼벽(x=0) 위의 평면. 벽 위 x(또는 y) 구간, 바닥에서 높이 z0~z1
const WALL_H = 46;
const onBack = (x0: number, x1: number, z0: number, z1: number) => {
  const a = iso(x0, 0), b = iso(x1, 0);
  return `${a[0]},${a[1] - z0} ${b[0]},${b[1] - z0} ${b[0]},${b[1] - z1} ${a[0]},${a[1] - z1}`;
};
const onLeft = (y0: number, y1: number, z0: number, z1: number) => {
  const a = iso(0, y0), b = iso(0, y1);
  return `${a[0]},${a[1] - z0} ${b[0]},${b[1] - z0} ${b[0]},${b[1] - z1} ${a[0]},${a[1] - z1}`;
};
/** 뒷벽 위 한 점 */
const bw = (x: number, z: number): [number, number] => { const p = iso(x, 0); return [p[0], p[1] - z]; };
const lw = (y: number, z: number): [number, number] => { const p = iso(0, y); return [p[0], p[1] - z]; };
const zoneQuad = (z: Zone) => { const [x0, y0, x1, y1] = ZONE_RECT[z]; return pts([x0, y0], [x1, y0], [x1, y1], [x0, y1]); };

/** 정적 배경. 색이 그대로면 처음 한 번만 그려진다 */
export const SvgRoom = memo(function SvgRoom({ P }: { P: OfficePalette }) {
  const grid = (z: Zone, step: number, dir: "x" | "y" | "both") => {
    const [x0, y0, x1, y1] = ZONE_RECT[z];
    const out: ReactElement[] = [];
    if (dir !== "y") for (let x = x0 + step; x < x1 - 0.01; x += step) out.push(<polyline key={`x${x}`} points={pts([x, y0], [x, y1])} />);
    if (dir !== "x") for (let y = y0 + step; y < y1 - 0.01; y += step) out.push(<polyline key={`y${y}`} points={pts([x0, y], [x1, y])} />);
    return <g stroke={P.zone[z].line} strokeWidth={0.6} fill="none">{out}</g>;
  };
  const books = (x0: number, x1: number, z: number) => {
    const out: ReactElement[] = [];
    const cols = P.books;
    let i = 0;
    for (let x = x0 + 0.05; x < x1 - 0.12; x += 0.13 + (i % 3) * 0.02) {
      const h = 7 + ((i * 7) % 4);
      out.push(<polygon key={`${z}-${i}`} points={onBack(x, x + 0.11, z, z + h)} fill={cols[i % cols.length]} />);
      i += 1;
    }
    return out;
  };
  return (
    <g>
      {/* 벽: 뒷벽 3구역 · 왼벽 2구역 */}
      <g stroke={P.boxLine} strokeWidth={0.8}>
        <polygon points={onBack(0, 4, 0, WALL_H)} fill={P.zone.plan.wall} /><polygon points={onBack(4, 8, 0, WALL_H)} fill={P.zone.research.wall} />
        <polygon points={onBack(8, 12, 0, WALL_H)} fill={P.zone.lab.wall} />
        <polygon points={onLeft(0, 4, 0, WALL_H)} fill={P.leftWallPlan} /><polygon points={onLeft(4, 8, 0, WALL_H)} fill={P.leftWallReview} />
      </g>
      {/* 바닥 */}
      <polygon points={pts([0, 0], [12, 0], [12, 8], [0, 8])} fill={P.floorBase} stroke={P.floorLine} />
      {ZONES.map((z) => <polygon key={z.id} points={zoneQuad(z.id)} fill={P.zone[z.id].floor} stroke={P.boxLine} />)}
      {grid("plan", 0.5, "y")}{grid("lounge", 0.5, "y")}{grid("lab", 0.5, "both")}

      {/* 기획: 화이트보드 · 포스트잇 · 화분 */}
      <polygon points={onBack(0.4, 3.6, 10, 38)} fill={P.boardFrame} stroke={P.boardFrameLine} strokeWidth={0.8} />
      <polygon points={onBack(0.5, 3.5, 11, 37)} fill={P.boardFace} />
      {([[0.8, 28, P.notes[0]], [1.2, 28, P.notes[1]], [0.8, 21, P.notes[2]], [2.9, 30, P.notes[3]], [3.2, 30, P.notes[0]], [3.05, 23, P.notes[1]]] as [number, number, string][]).map(([x, z, c], i) =>
        <polygon key={i} points={onBack(x, x + 0.3, z, z + 5)} fill={c} opacity={0.7} />)}
      <polyline fill="none" stroke={P.chartLine} strokeWidth={0.9} points={[bw(1.7, 20), bw(2.0, 27), bw(2.3, 22), bw(2.6, 31)].map((p) => p.join(",")).join(" ")} />
      <polygon points={onBack(0.45, 3.55, 8.5, 10)} fill={P.boardTray} />
      <IsoBox P={P} x={0.15} y={1.0} w={0.5} d={0.5} h={7} top={P.potTop} side={P.potSide} front={P.potFront} />
      <ellipse cx={iso(0.4, 1.25)[0]} cy={iso(0.4, 1.25)[1] - 16} rx={8} ry={6} fill={P.leafDark} />
      <ellipse cx={iso(0.4, 1.25)[0] + 3} cy={iso(0.4, 1.25)[1] - 20} rx={5} ry={4} fill={P.leafLight} />

      {/* 리서치: 서가 2단 · 모니터 책상 · 스탠드 */}
      <polygon points={onBack(4.2, 7.8, 0, 40)} fill={P.shelf} stroke={P.shelfLine} strokeWidth={0.8} />
      {[3, 14, 25].map((z) => <polygon key={z} points={onBack(4.2, 7.8, z - 1.5, z)} fill={P.shelfLine} />)}
      {books(4.25, 7.75, 3)}{books(4.25, 7.75, 14)}{books(4.25, 6.4, 25)}
      <IsoBox P={P} x={4.5} y={0.6} w={1.3} d={0.7} h={10} top={P.boxTop} side={P.boxSide} front={P.boxFront} />
      <IsoBox P={P} x={6.3} y={0.6} w={1.3} d={0.7} h={10} top={P.boxTop} side={P.boxSide} front={P.boxFront} />
      <IsoBox P={P} x={4.9} y={0.7} w={0.5} d={0.1} h={9} z={10} top={P.monitorTop} side={P.monitorSide} front={P.monitorFront} />
      <IsoBox P={P} x={6.7} y={0.7} w={0.5} d={0.1} h={9} z={10} top={P.monitorTop} side={P.monitorSide} front={P.monitorFront} />

      {/* 엔지니어링 랩: 공구 보드 · 실험대 · 오실로스코프 · 3D 프린터 · 안전선 */}
      <polygon points={onBack(8.3, 10.5, 16, 38)} fill={P.labBoard} stroke={P.labBoardLine} strokeWidth={0.8} />
      {[8.6, 9.0, 9.4, 9.8, 10.2].map((x, i) => <polyline key={x} fill="none" stroke={[P.scopeTrace, P.scopeAlert, P.scopeTrace, P.scopeWarn, P.scopeTrace][i]} strokeWidth={1.2}
        points={[bw(x, 33), bw(x, 23 + (i % 2) * 4)].map((p) => p.join(",")).join(" ")} />)}
      <IsoBox P={P} x={8.4} y={0.4} w={2.3} d={0.8} h={11} top={P.benchTop} side={P.benchSide} front={P.benchFront} />
      <IsoBox P={P} x={8.7} y={0.5} w={0.8} d={0.4} h={6} z={11} top={P.instTop} side={P.instSide} front={P.instFront} />
      <polyline fill="none" stroke={P.instTrace} strokeWidth={0.9}
        points={[0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7].map((t, i) => { const p = iso(8.75 + t * 0.85, 0.9); return `${p[0]},${p[1] - 14 - (i % 2 ? 2.4 : -0.6)}`; }).join(" ")} />
      <IsoBox P={P} x={10.95} y={0.35} w={0.8} d={0.7} h={24} top={P.rackTop} side={P.rackSide} front={P.rackFront} />
      <IsoBox P={P} x={11.1} y={0.5} w={0.5} d={0.4} h={5} z={8} top={P.rackLightTop} side={P.rackLightSide} front={P.rackLightFront} stroke={P.rackLightLine} />
      <polyline fill="none" stroke={P.cableDash} strokeWidth={1.4} strokeDasharray="4 3" points={pts([8.15, 3.85], [11.85, 3.85])} />

      {/* 검토 · 회의: 왼벽 스크린 · 회의 테이블 · 의자 */}
      <polygon points={onLeft(4.5, 7.3, 12, 40)} fill={P.screen} stroke={P.boardFrameLine} strokeWidth={0.8} />
      <polygon points={onLeft(4.6, 7.2, 13, 39)} fill={P.screenInner} />
      {[0, 1, 2, 3].map((i) => { const y = 5.0 + i * 0.5, h = [8, 14, 11, 19][i]; return <polygon key={i} points={onLeft(y, y + 0.3, 17, 17 + h)} fill={i === 3 ? P.screenBarOn : P.screenBar} />; })}
      <polygon points={`${lw(4.6, 39).join(",")} ${lw(7.2, 39).join(",")} ${iso(4.2, 6.8).join(",")} ${iso(1.8, 5.2).join(",")}`} fill={P.screenGlow} opacity={0.04} />
      <ellipse cx={iso(3, 6)[0]} cy={iso(3, 6)[1]} rx={48} ry={21} fill={P.table} stroke={P.tableLine} strokeWidth={0.8} />
      <ellipse cx={iso(3, 6)[0]} cy={iso(3, 6)[1] - 1.5} rx={42} ry={17} fill={P.tableTop} />
      {[[2.3, 5.6], [3.4, 6.5]].map(([x, y]) => <IsoBox P={P} key={`${x}`} x={x} y={y} w={0.35} d={0.45} h={0.6} z={1} top={P.cupTop} side={P.cupSide} front={P.cupFront} stroke={P.cupLine} />)}

      {/* 라운지: 러그 · 소파 · 커피 머신 · 화분 · 조명 */}
      <ellipse cx={iso(9, 6)[0]} cy={iso(9, 6)[1]} rx={88} ry={36} fill={P.lampGlow} opacity={0.035} />
      <polygon points={pts([7.2, 4.8], [10.8, 4.8], [10.8, 7.0], [7.2, 7.0])} fill={P.rug} stroke={P.rugLine} strokeWidth={0.8} />
      <polygon points={pts([7.5, 5.05], [10.5, 5.05], [10.5, 6.75], [7.5, 6.75])} fill="none" stroke={P.rugInner} strokeWidth={0.8} />
      <IsoBox P={P} x={11.1} y={4.3} w={0.6} d={0.6} h={22} top={P.machineTop} side={P.machineSide} front={P.machineFront} />
      <IsoBox P={P} x={11.22} y={4.5} w={0.3} d={0.1} h={6} z={8} top={P.cupLine} side={P.machineSide} front={P.machineLight} stroke={P.machineSide} />
      <IsoBox P={P} x={7} y={7.18} w={2.6} d={0.66} h={6} top={P.sofaTop} side={P.sofaSide} front={P.sofaFront} />
      <IsoBox P={P} x={7} y={7.64} w={2.6} d={0.2} h={12} top={P.sofaTop} side={P.sofaSide} front={P.sofaFront} />
      <IsoBox P={P} x={11.2} y={7.2} w={0.5} d={0.5} h={7} top={P.potTop} side={P.potSide} front={P.potFront} />
      <ellipse cx={iso(11.45, 7.45)[0]} cy={iso(11.45, 7.45)[1] - 18} rx={9} ry={8} fill={P.leafDark} />
      <ellipse cx={iso(11.45, 7.45)[0] - 3} cy={iso(11.45, 7.45)[1] - 24} rx={5} ry={5} fill={P.leafLight} />
    </g>
  );
});

// ---------------------------------------------------------------- 1.23.0 2.5D 조명 층
// 실제 상태가 있는 구역에만 낮은 밝기의 국소 조명을 켠다(작업=책상 조명, 검토=회의 탁자, 조사=자료 서가).
// 대기 구역은 어둡게 두고, 오류는 조명이 아니라 캐릭터 표시로만 알린다. 사람 수가 늘어도 밝기는 상한을 넘지 않는다.
const LIGHT: Record<"working" | "review" | "research", { at: (z: Zone) => [number, number] }> = {
  working: { at: (z) => { const [x0, y0, x1] = ZONE_RECT[z]; return iso((x0 + x1) / 2, y0 + 1.7); } },
  review: { at: () => iso(3, 6) },
  research: { at: (z) => { const [x0, y0, x1] = ZONE_RECT[z]; return iso((x0 + x1) / 2, y0 + 1.2); } },
};
export function zoneLights(live: Record<string, AgentLive>): { key: string; zone: Zone; kind: keyof typeof LIGHT; count: number; opacity: number }[] {
  const acc: Record<string, { zone: Zone; kind: keyof typeof LIGHT; count: number }> = {};
  for (const l of Object.values(live)) {
    if (l.state !== "working" && l.state !== "review" && l.state !== "research") continue;
    const key = `${l.zone}:${l.state}`;
    (acc[key] ??= { zone: l.zone, kind: l.state, count: 0 }).count += 1;
  }
  return Object.entries(acc).map(([key, v]) => ({ key, ...v, opacity: Math.min(0.2, 0.11 + 0.03 * (v.count - 1)) }));
}
export const SvgLights = memo(function SvgLights({ lights, scope, P }: { lights: ReturnType<typeof zoneLights>; scope: string; P: OfficePalette }) {
  return (
    <svg viewBox={FRAME} className="office-lights pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
      <defs>
        {(Object.keys(LIGHT) as (keyof typeof LIGHT)[]).map((k) => (
          <radialGradient key={k} id={`${scope}-lt-${k}`}>
            <stop offset="0" stopColor={P.stateGlow[k]} stopOpacity="1" />
            <stop offset="0.55" stopColor={P.stateGlow[k]} stopOpacity="0.35" />
            <stop offset="1" stopColor={P.stateGlow[k]} stopOpacity="0" />
          </radialGradient>
        ))}
      </defs>
      {lights.map((l) => {
        const [cx, cy] = LIGHT[l.kind].at(l.zone);
        return <ellipse key={l.key} className="office-light" cx={cx} cy={cy} rx={l.kind === "review" ? 70 : 58} ry={l.kind === "review" ? 30 : 25}
          fill={`url(#${scope}-lt-${l.kind})`} style={{ opacity: l.opacity }} />;
      })}
    </svg>
  );
});
