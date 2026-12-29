// Platform 1.7.0 현황 홈 「에이전트 라이브 오피스」
//  ┌ 상태 카운터 스트립(1px 헤어라인): 작업 중 · 검토·회의 · 자료 조사 · 대기 · 오류·보완 ··· [캐릭터 꾸미기] [접기]
//  ├ 아이소메트릭 연구실(SVG): 5개 구역으로 캐릭터가 부드럽게 이동, 머리 위 말풍선에 현재 작업 1줄
//  └ 미니 라이브 피드 3줄 · 캐릭터 클릭 → 해당 에이전트 실행 기록
//  prefers-reduced-motion 이면 이동·호흡 모션 없이 최종 위치만 그린다.
//  4.30.0 (ADR 050): 쉬는 캐릭터는 두 줄로 나란히 서고 이름은 일하는 캐릭터에만 단다(쉬는 캐릭터는 손을 대거나 고르면 나온다).
//  4.58.0 (ADR 060): 캐릭터 10명은 Blender 그림이다. 자리를 옮기는 동안 걷고, 일하는 동안 움직이고, 통과 · 오류는 한 번 보인다(office/useAct).
//   구역 이름은 방 밖에 적고, 말풍선 · 피드 · 기록은 「AI 분석 흐름도」와 같은 말을 쓴다. 휴대폰은 말풍선이 상태만 말하고 기록은 아래 시트로 연다
import { memo, useCallback, useEffect, useId, useMemo, useRef, useState, type MouseEvent, type ReactElement, type ReactNode, type RefObject } from "react";
import { ChevronDown, ChevronUp, Palette } from "lucide-react";
import { api, fmtClock, type ExecEvent, type OfficePreset, type Project } from "../api/client";
import { useIsMobile } from "../hooks/useIsMobile";
import useLoad from "../hooks/useLoad";
import { useUiPrefs } from "../hooks/useUiPrefs";
import { useReducedMotion } from "../lib/motion";
import { StatusMark, type MarkShape } from "./Glyphs";
import { eventWords, stepState } from "../lib/runView";
import { requestProjectTab } from "../lib/copilotBus";
import { tie } from "../lib/text";
import { dayOf, dayText } from "../lib/when";
import { CloseButton, Empty, Word } from "./ui";
import LoadState, { LoadFail } from "./LoadState";
import MobileBottomSheet from "./MobileBottomSheet";
import CharacterCustomizer from "./CharacterCustomizer";
import Character from "./office/Character";
import { hasSprite, tintOf } from "./office/sprites";
import { useAct, useStir, useWarmStrips } from "./office/useAct";
import { useOfficePalette, type OfficePalette } from "./office/palette";
import {
  OFFICE_AGENTS, STATE_LABEL, ZONES, countStates, deriveOffice, lookOf, officeAgentOf, type AgentLive, type AgentMeta, type OfficeState, type Zone,
} from "./office/agents";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Ev = Pick<ExecEvent, "id" | "agent_id" | "status" | "message" | "created_at" | "project_id"> & { data?: ExecEvent["data"] };

/** 셋 다 「지금 돌고 있음」이라 색은 하나(초록)다. 무엇을 하는지는 글자가 말한다 */
const STATE_MARK: Record<OfficeState, { shape: MarkShape; cls: string }> = {
  working: { shape: "run", cls: "text-run" }, review: { shape: "run", cls: "text-run" }, research: { shape: "run", cls: "text-run" },
  idle: { shape: "idle", cls: "text-fg-subtle" }, error: { shape: "stop", cls: "text-danger" },
};
const ORDER: OfficeState[] = ["working", "review", "research", "idle", "error"];
const StateMark = ({ s, live }: { s: OfficeState; live?: boolean }) =>
  <span className={`inline-flex ${STATE_MARK[s].cls}`}><StatusMark shape={STATE_MARK[s].shape} live={live} /></span>;

// ---------------------------------------------------------------- 아이소메트릭 좌표
const TW = 56, TH = 28, OX = 8 * (TW / 2) + 24, OY = 64;
/** 그림판. 방의 앞 모서리(y 344)까지 다 들어온다 */
const FRAME = "0 0 640 350";
const iso = (x: number, y: number): [number, number] => [OX + (x - y) * (TW / 2), OY + (x + y) * (TH / 2)];
const ZONE_RECT: Record<Zone, [number, number, number, number]> = {
  plan: [0, 0, 4, 4], research: [4, 0, 8, 4], lab: [8, 0, 12, 4], review: [0, 4, 6, 8], lounge: [6, 4, 12, 8],
};
const pts = (...p: [number, number][]) => p.map(([x, y]) => iso(x, y).join(",")).join(" ");

/** 구역 안 i 번째 자리 (그리드 좌표). 이웃과 1.2칸 넘게 떨어져 이름이 겹치지 않는다.
 *  쉬는 자리는 다섯씩 두 줄로 서서 가운데부터 차고(모두 1.3칸 간격이라 뒷줄도 24px 넘게 드러난다), 검토 자리는 회의 탁자 둘레다(탁자 위에 서지 않는다) */
const SEATS: [number, number][] = [
  [7.75, 4.9], [9.05, 4.9], [7.75, 6.35], [9.05, 6.35], [10.35, 6.35], [6.45, 4.9], [6.45, 6.35], [10.35, 4.9], [11.65, 6.35], [11.65, 4.9],
];
const AROUND: [number, number][] = [[1, 5.2], [2.2, 4.7], [3.6, 4.6], [1.2, 7], [4.9, 5]];
export function slotOf(zone: Zone, i: number): [number, number] {
  if (zone === "lounge") return SEATS[i % SEATS.length];
  if (zone === "review") return AROUND[i % AROUND.length];
  const [x0, y0] = ZONE_RECT[zone];
  return [x0 + 1 + (i % 3) * 1.2, y0 + 1.6 + Math.floor(i / 3) * 1.25];
}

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
/** 구역 이름은 방 밖에 적는다(뒷벽 위 둘 · 앞 모서리 아래 셋). 선이 글자에서 멀어지는 쪽이라 겹치지 않고, 어느 캐릭터도 이름을 가리지 않는다 */
const SIGN: Record<Zone, [number, number]> = { plan: bw(0.9, WALL_H + 5), research: bw(4.7, WALL_H + 5), lab: [500, 279], review: [6, 220], lounge: [418, 320] };
const zoneQuad = (z: Zone) => { const [x0, y0, x1, y1] = ZONE_RECT[z]; return pts([x0, y0], [x1, y0], [x1, y1], [x0, y1]); };

/** 구역별 분위기: 바닥 · 벽 색 (어두운 화면에 맞춘 낮은 채도) */

/** 정적 배경. props 가 없어 처음 한 번만 그려진다 */
const OfficeScene = memo(function OfficeScene({ P }: { P: OfficePalette }) {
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
      <IsoBox P={P} x={7} y={7.1} w={2.6} d={0.6} h={6} top={P.sofaTop} side={P.sofaSide} front={P.sofaFront} />
      <IsoBox P={P} x={7} y={7.5} w={2.6} d={0.2} h={12} top={P.sofaTop} side={P.sofaSide} front={P.sofaFront} />
      <IsoBox P={P} x={11.2} y={7.2} w={0.5} d={0.5} h={7} top={P.potTop} side={P.potSide} front={P.potFront} />
      <ellipse cx={iso(11.45, 7.45)[0]} cy={iso(11.45, 7.45)[1] - 18} rx={9} ry={8} fill={P.leafDark} />
      <ellipse cx={iso(11.45, 7.45)[0] - 3} cy={iso(11.45, 7.45)[1] - 24} rx={5} ry={5} fill={P.leafLight} />

      {ZONES.map((z) => {
        const [x, y] = SIGN[z.id];
        return <text key={z.id} x={x} y={y} fill={P.zoneLabel} className="office-sign select-none" data-zone={z.id}>{z.label}</text>;
      })}
    </g>
  );
});

const short = (t: string, n: number) => (t.length > n ? t.slice(0, n - 1) + "…" : t);

/** 말풍선 (HTML · 글자는 화면 픽셀로 또렷하게). 휴대폰은 발밑 이름을 지우고 말풍선이 누구인지 말한다 */
const bubbleText = (l: AgentLive, name: string) => {
  const said = l.state === "error" ? stepState(l.status).text : name ? "" : short(l.message || STATE_LABEL[l.state], 16);
  return [name, said].filter(Boolean).join(" ");
};
/** 말풍선 한 줄의 높이 · 글자 폭 (그림판 단위). 휴대폰은 그림이 절반으로 줄어 같은 글자가 두 배로 자리를 쓴다 */
const BUBBLE = { wide: { row: 25, char: 11, pad: 34, most: 134, sign: 11 }, narrow: { row: 45, char: 22, pad: 62, most: 267, sign: 21 } };

const Bubble = memo(function Bubble({ live, name, up, dx, x, y }: { live: AgentLive; name: string; up: number; dx: number; x: number; y: number }) {
  const err = live.state === "error";
  const text = bubbleText(live, name);
  return (
    <div className="office-agent office-bubble-anchor" style={{ transform: `translate3d(calc(${x.toFixed(1)} * var(--u)), calc(${y.toFixed(1)} * var(--u)), 0)` }} aria-hidden>
      <div className={`office-bubble ${err ? "is-err" : ""}`} style={{ bottom: `calc(${up} * var(--u))`, marginLeft: `calc(${dx} * var(--u))`, ["--tail" as string]: `calc(50% - ${dx} * var(--u))` }}>
        <span className="truncate">{text}</span>
        {!err && <span className="office-dots"><i /><i /><i /></span>}
      </div>
    </div>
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
const OfficeLights = memo(function OfficeLights({ lights, scope, P }: { lights: ReturnType<typeof zoneLights>; scope: string; P: OfficePalette }) {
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

/** 캐릭터 한 명. 위치 이동은 바깥 div 의 transform(합성 레이어)만 바꾼다 */
const AgentSprite = memo(function AgentSprite({ meta, x, y, live, selected, preset, color, accessory, nickname, avatar, bodyImage, classic, onSelect, scope, stir }: {
  meta: AgentMeta; x: number; y: number; live: AgentLive; selected: boolean; preset: OfficePreset;
  color: string; accessory: string; nickname: string; avatar: string; bodyImage?: string; classic?: boolean; onSelect: (id: string) => void; scope: string; /** 쉬는 동안 한 번 움직이라는 신호 */ stir: number;
}) {
  const P = useOfficePalette();
  const name = nickname || meta.label;
  // 1.23.0: 실제로 작업 → 통과(passed)로 바뀐 순간에만 한 번 완료 물결. 첫 표시·새로 불러오기·시간 경과로 쉬게 된 경우는 없다.
  // 4.58.0: 쉬는 자리로 걸어간 뒤에 완료 동작과 함께 퍼진다
  const { act, cheer, onEnd } = useAct({ state: live.state, passed: live.status === "passed", x, y, stir });
  return (
    <div className="office-agent" style={{ transform: `translate3d(calc(${x.toFixed(1)} * var(--u)), calc(${y.toFixed(1)} * var(--u)), 0)`, zIndex: Math.round(y) }}>
      <button type="button" className="office-hit" onClick={() => onSelect(meta.id)} aria-pressed={selected}
        aria-label={`${name} ${STATE_LABEL[live.state]}${live.message ? `: ${live.message}` : ""}`}
        title={`${name} (${meta.en}) · ${meta.outfit.desc} · ${STATE_LABEL[live.state]}${live.message ? ` · ${live.message}` : ""}`}>
        <svg viewBox="-26 -50 52 66" className="h-full w-full overflow-visible" aria-hidden>
          {selected && <ellipse cx={0} cy={0} rx={15} ry={6} fill="none" stroke={P.selectRing} strokeWidth={1.2} />}
          {cheer > 0 && <ellipse key={cheer} className="office-done" cx={0} cy={0} rx={16} ry={6.5} fill="none" stroke={P.doneRing} strokeWidth={1.4} />}
          <Character meta={meta} preset={preset} color={color} accessory={accessory} avatar={avatar} bodyImage={bodyImage} classic={classic} state={live.state} uid={`${scope}-${meta.id}`} animate
            act={act} onEnd={onEnd} />
          <text y={7} textAnchor="middle" fill={live.state === "idle" ? P.nameIdle : P.nameActive} className="office-name select-none" data-rest={live.state === "idle" && !selected ? "true" : undefined}>{short(name, 8)}</text>
        </svg>
      </button>
    </div>
  );
});

/** 화면 밖이거나 탭이 숨겨지면 false. 그 동안 애니메이션과 시계 갱신을 멈춘다 */
function useAwake(ref: RefObject<HTMLElement | null>) {
  const [awake, setAwake] = useState(true);
  useEffect(() => {
    const el = ref.current;
    let inView = true, shown = document.visibilityState !== "hidden";
    const upd = () => setAwake(inView && shown);
    const onVis = () => { shown = document.visibilityState !== "hidden"; upd(); };
    document.addEventListener("visibilitychange", onVis);
    let io: IntersectionObserver | undefined;
    if (el && "IntersectionObserver" in window) {
      io = new IntersectionObserver((es) => { inView = es.some((e) => e.isIntersecting); upd(); }, { rootMargin: "80px" });
      io.observe(el);
    }
    return () => { document.removeEventListener("visibilitychange", onVis); io?.disconnect(); };
  }, [ref]);
  return awake;
}

/** 한 에이전트가 한 일. 「AI 분석 흐름도」의 전체 기록과 같은 말이고, 과제와 날이 이어지는 동안은 머리글을 처음 한 번만 적는다 */
function AgentLog({ id, events, names, onOpen, blank }: { id: string; events: Ev[]; names: Record<string, string>; onOpen?: (pid: string) => void; /** 기록을 아직 못 받았을 때 */ blank: ReactNode }) {
  const rows = events.filter((e) => officeAgentOf(e.agent_id) === id && e.status !== "queued").slice(-20).reverse();
  if (!rows.length) return blank || <Empty art="flow" compact>최근 실행 기록이 없습니다.</Empty>;
  return (
    <ul className="office-log">
      {rows.map((e, i) => {
        const { state, more } = eventWords(e), day = dayOf(e.created_at), name = names[e.project_id] || "제목 미정 과제";
        const head = e.project_id !== rows[i - 1]?.project_id || day !== dayOf(rows[i - 1].created_at);
        return (
          <li key={e.id}>
            {head && (
              <div className="office-log-h">
                {onOpen && e.project_id ? <button type="button" className="btn-quiet" onClick={() => onOpen(e.project_id)}>{name}</button> : <b>{name}</b>}
                <span>{dayText(day)}</span>
              </div>
            )}
            <time className="num">{fmtClock(e.created_at, true)}</time>
            <span><Word tone={state.tone} shape={state.shape}>{state.text}</Word>{more && <small>{more}</small>}</span>
          </li>
        );
      })}
    </ul>
  );
}

export default function LiveOffice({ execs, projects, tick, onOpen, toast }: {
  execs: Ev[]; projects: Project[]; tick: number; onOpen?: (pid: string) => void; toast: Toast;
}) {
  const mobile = useIsMobile();
  const { prefs, save } = useUiPrefs();
  const { data: seed, lost, load } = useLoad(() => api.recentEvents(80), [], tick);
  const [now, setNow] = useState(Date.now());
  const [sel, setSel] = useState("");
  const [showMap, setShowMap] = useState(false);
  const [custom, setCustom] = useState(false);
  // 1.23.0: 한 화면에 사무실이 둘 이상 그려져도 SVG id(그라데이션·아바타 자르기)가 겹치지 않도록 범위를 붙인다
  const P = useOfficePalette();
  const scope = `o${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const stageRef = useRef<HTMLDivElement>(null);
  const awake = useAwake(stageRef);
  useEffect(() => {
    if (!awake) return; // 화면에 보이지 않으면 30초 시계도 멈춘다
    setNow(Date.now());
    const t = window.setInterval(() => setNow(Date.now()), 30000);
    return () => window.clearInterval(t);
  }, [awake]);
  const onSelect = useCallback((id: string) => setSel((cur) => (cur === id ? "" : id)), []);
  /** 휴대폰은 캐릭터가 손끝보다 작다. 그림을 누르면 가장 가까운 캐릭터를 고른다(index.css 의 520px 이하 규칙과 짝) */
  const pickNear = (e: MouseEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect(), u = box.width / 640;
    if (box.width > 520 || (e.target as Element).closest(".office-hit")) return; // 넓은 화면과 키보드는 캐릭터 단추가 직접 받는다
    const far = (a: AgentMeta) => { const [x, y] = positions[a.id]; return Math.hypot((e.clientX - box.left) / u - x, (e.clientY - box.top) / u - (y - 17)); };
    const near = OFFICE_AGENTS.reduce((a, b) => (far(b) < far(a) ? b : a));
    if (far(near) * u <= 32) onSelect(near.id);
  };

  const events = useMemo(() => {
    const m = new Map<number | string, Ev>();
    [...(seed ?? []), ...execs].forEach((e) => m.set(e.id ?? `${e.agent_id}${e.created_at}`, e));
    return [...m.values()].sort((a, b) => (a.created_at || "").localeCompare(b.created_at || ""));
  }, [seed, execs]);
  /** 말풍선 · 상태는 엔진 글 대신 사람이 읽는 말로 */
  const told = useMemo(() => events.map((e) => ({ ...e, message: eventWords(e).more })), [events]);
  // 상태가 그대로인 에이전트는 이전 객체를 재사용해 그 캐릭터는 다시 그리지 않는다
  const liveRef = useRef<Record<string, AgentLive>>({});
  const live = useMemo(() => {
    const next = deriveOffice(told, Math.max(now, Date.now() - 1));
    const prev = liveRef.current;
    for (const id of Object.keys(next)) {
      const p = prev[id], n = next[id];
      if (p && p.state === n.state && p.zone === n.zone && p.message === n.message && p.at === n.at && p.projectId === n.projectId && p.status === n.status) next[id] = p;
    }
    liveRef.current = next;
    return next;
  }, [told, now]);
  const counts = countStates(live);
  const lights = useMemo(() => zoneLights(live), [live]);
  const names = useMemo(() => Object.fromEntries(projects.map((p) => [p.project_id, p.project_name])), [projects]);
  const recentQueue = (row: AgentLive) => row.status === "queued" && now - Date.parse(row.at) < 15 * 60 * 1000;
  const mobileAgents = OFFICE_AGENTS.filter(agent => live[agent.id].state !== "idle" || recentQueue(live[agent.id]))
    .sort((a, b) => Number(live[b.id].state === "error") - Number(live[a.id].state === "error"));
  const feed = events.filter((e) => officeAgentOf(e.agent_id) && e.status !== "queued").slice(-3).reverse();
  const collapsed = prefs.office_collapsed;
  const toggle = () => save({ ...prefs, office_collapsed: !collapsed }).catch((e) => toast(e.message, "err"));
  const selMeta = OFFICE_AGENTS.find((a) => a.id === sel);

  /** 휴대폰 말풍선에 적는 이름. PC 는 발밑에 있어 빈 값 */
  const tagOf = useCallback((a: AgentMeta) => (mobile ? prefs.agents[a.id]?.nickname || a.label : ""), [mobile, prefs.agents]);

  // 4.58.0: 장면이 보이는 동안에만 쉬는 캐릭터를 가끔 한 명 움직이고, 일이 시작되면 걷기 그림을 미리 받는다
  const shown = !collapsed && (!mobile || showMap), still = useReducedMotion();
  const studio = OFFICE_AGENTS.map((a) => ({ a, look: lookOf(a, prefs.agents[a.id]) }))
    .filter(({ a, look }) => prefs.preset === "minimal" && hasSprite(a.id) && !look.classic && !look.avatar && !look.bodyImage);
  const stir = useStir(studio.filter(({ a }) => live[a.id].state === "idle").map(({ a }) => a.id), shown && awake && !still);
  useWarmStrips(studio.map(({ a, look }) => ({ id: a.id, color: tintOf(look.color, a.color) })), shown && awake && !still && counts.idle < OFFICE_AGENTS.length);

  // 구역별 자리 배정 (목록 순서대로)
  const positions = useMemo(() => {
    const used: Record<string, number> = {};
    const out: Record<string, [number, number]> = {};
    OFFICE_AGENTS.forEach((a) => { const z = live[a.id].zone; const i = used[z] ?? 0; used[z] = i + 1; out[a.id] = iso(...slotOf(z, i)); });
    return out;
  }, [live]);

  // 말풍선 배치: 앞쪽(화면 아래) 캐릭터부터 자리를 잡고, 벽 위 구역 이름 · 이미 놓인 말풍선과 겹치면 좌우 · 한 줄 위로 비켜 놓는다. 그림판 안에 자리가 없으면 그리지 않는다(누가 무엇을 하는지는 발밑 이름 · 아래 피드에 있다) (SVG 좌표)
  const bubbleAt = useMemo(() => {
    const B = BUBBLE[mobile ? "narrow" : "wide"];
    const placed = ZONES.filter((z) => z.id === "plan" || z.id === "research")
      .map((z): [number, number, number, number] => { const [x, y] = SIGN[z.id]; return [x - 4, y - B.sign - 2, x + z.label.length * B.sign, y + 2]; });
    const out: Record<string, { up: number; dx: number }> = {};
    const act = OFFICE_AGENTS.filter((a) => live[a.id].state !== "idle").sort((a, b) => positions[b.id][1] - positions[a.id][1]);
    for (const a of act) {
      const [x, y] = positions[a.id];
      const w = Math.min(B.most, bubbleText(live[a.id], tagOf(a)).length * B.char + B.pad - (live[a.id].state === "error" ? 18 : 0));
      search: for (let row = 0; row < 5; row++) for (const dx of [0, -36, 36, -54, 54, -72, 72]) {
        if (Math.abs(dx) > w / 2 - 14) continue; // 꼬리가 말풍선 안에 남는 만큼만 비킨다
        const up = 58 + row * B.row, r: [number, number, number, number] = [x + dx - w / 2 - 3, y - up - B.row + 3, x + dx + w / 2 + 3, y - up];
        if (r[0] >= 0 && r[1] >= 0 && r[2] <= 640 && !placed.some((q) => r[0] < q[2] && q[0] < r[2] && r[1] < q[3] && q[1] < r[3])) { out[a.id] = { up, dx }; placed.push(r); break search; }
      }
    }
    return out;
  }, [live, positions, mobile, tagOf]);

  const strip = (
    <div className="sec-h">
      <h2 className="t-section">에이전트 라이브 오피스</h2>
      <ul className="office-tally" aria-label="에이전트 상태">
        {ORDER.map((s) => (
          <li key={s} data-zero={counts[s] ? undefined : "true"}>
            <StateMark s={s} live={s !== "idle" && s !== "error" && counts[s] > 0} />{STATE_LABEL[s]} <b className="num">{counts[s]}</b>
          </li>
        ))}
      </ul>
      <div className="ml-auto flex items-center">
        <button type="button" className="btn-quiet" onClick={() => setCustom(true)}><Palette className="h-4 w-4" aria-hidden />캐릭터 꾸미기</button>
        <button type="button" className="btn-quiet" onClick={toggle} aria-expanded={!collapsed} aria-label={collapsed ? "오피스 펼치기" : "오피스 접기"}>
          {collapsed ? <ChevronDown className="h-4 w-4" aria-hidden /> : <ChevronUp className="h-4 w-4" aria-hidden />}{collapsed ? "펼치기" : "접기"}
        </button>
      </div>
    </div>
  );

  const blank = seed ? null : <LoadState what="실행 기록을" lost={lost} retry={load} cols={[3, 14]} />;
  const detail = selMeta && (
    <>
      <div className="flex min-h-[3rem] items-center gap-2 border-b border-line px-4">
        <StateMark s={live[sel].state} />
        <span className="font-semibold text-fg-strong">{prefs.agents[sel]?.nickname || selMeta.label}</span>
        <span className="text-aux text-fg-muted">{STATE_LABEL[live[sel].state]}</span>
        <CloseButton className="-mr-2 ml-auto" onClick={() => setSel("")} />
      </div>
      <AgentLog id={sel} events={events} names={names} onOpen={onOpen} blank={blank} />
    </>
  );

  return (
    <section ref={stageRef} className="border-b border-line" aria-label="에이전트 라이브 오피스">
      {strip}
      {!collapsed && (
        <div className={`grid ${sel ? "xl:grid-cols-[1fr_360px]" : ""}`}>
          <div className="min-w-0">
            {mobile && <div className="px-4 py-3">
              {mobileAgents.length ? <ul className="divide-y divide-line" aria-label="에이전트 현재 작업">
                {mobileAgents.map(agent => {
                  const row = live[agent.id];
                  const nickname = prefs.agents[agent.id]?.nickname;
                  const project = names[row.projectId];
                  const canOpen = !!project && !!onOpen;
                  const queued = recentQueue(row);
                  return <li key={agent.id}>
                    <button type="button" className="flex min-h-11 w-full items-center gap-3 rounded-lg py-2 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                      onClick={() => {
                        if (canOpen) { requestProjectTab(row.projectId, "flow"); onOpen?.(row.projectId); }
                        else onSelect(agent.id);
                      }}>
                      <svg viewBox="-24 -48 48 52" width={36} height={40} className="shrink-0" aria-hidden>
                        <Character meta={agent} preset={prefs.preset} {...lookOf(agent, prefs.agents[agent.id])} state={row.state} uid={`${scope}-list-${agent.id}`} />
                      </svg>
                      <span className="min-w-0 flex-1">
                        <span className="block break-words font-semibold text-fg-strong">{agent.label}{nickname && nickname !== agent.label ? ` · ${nickname}` : ""}</span>
                        {project && <span className="line-clamp-2 break-words text-t5 text-fg-muted" title={project}>{project}</span>}
                      </span>
                      <span className="shrink-0 text-t5"><StateMark s={row.state} /> {queued ? "순번 대기" : STATE_LABEL[row.state]}</span>
                    </button>
                  </li>;
                })}
              </ul> : <p className="py-2 text-t4 text-fg-muted">{lost ? "실행 기록을 확인하지 못했습니다." : seed ? "지금 확인할 작업이 없습니다." : "실행 상태를 불러오는 중입니다."}</p>}
              <button type="button" className="btn-quiet min-h-11" aria-expanded={showMap} onClick={() => setShowMap(value => !value)}>
                {showMap ? "오피스 장면 닫기" : "오피스 장면 보기"}
              </button>
              <details className="py-1">
                <summary className="cursor-pointer py-2 text-t5">전체 에이전트 실행 기록</summary>
                <ul className="divide-y divide-line">
                  {OFFICE_AGENTS.map(agent => <li key={agent.id}>
                    <button type="button" className="min-h-11 w-full py-2 text-left text-t5" onClick={() => onSelect(agent.id)}>{agent.label} 실행 기록</button>
                  </li>)}
                </ul>
              </details>
            </div>}
            {(!mobile || showMap) && <>
            <div className={`office-stage mx-auto max-w-[716px] ${awake ? "" : "office-paused"}`} onClick={pickNear}
              role="group" aria-label={`에이전트 ${OFFICE_AGENTS.length}명: ${ORDER.map((s) => `${STATE_LABEL[s]} ${counts[s]}`).join(", ")}`}>
              <svg viewBox={FRAME} className="block h-auto w-full" aria-hidden><OfficeScene P={P} /></svg>
              <OfficeLights lights={lights} scope={scope} P={P} />
              {OFFICE_AGENTS.map((a) => {
                const [x, y] = positions[a.id];
                const look = lookOf(a, prefs.agents[a.id]);
                return <AgentSprite key={a.id} meta={a} x={x} y={y} live={live[a.id]} selected={sel === a.id}
                  preset={prefs.preset} color={look.color} accessory={look.accessory} nickname={look.nickname} avatar={look.avatar} bodyImage={look.bodyImage} classic={look.classic} onSelect={onSelect} scope={scope}
                  stir={stir.id === a.id ? stir.n : 0} />;
              })}
              {/* 말풍선은 캐릭터 위 별도 층 — 앞줄 캐릭터에 가려지지 않는다 */}
              <div className="office-bubbles">
                {OFFICE_AGENTS.map((a) => bubbleAt[a.id] && (
                  <Bubble key={a.id} live={live[a.id]} name={tagOf(a)} {...bubbleAt[a.id]} x={positions[a.id][0]} y={positions[a.id][1]} />
                ))}
              </div>
            </div>
            <div className="border-t border-line px-5 py-2.5 text-t5 leading-6 text-fg-muted max-md:px-4" role="group" aria-live="off" aria-label="라이브 피드">
              {feed.length ? feed.map((e) => {
                const a = OFFICE_AGENTS.find((x) => x.id === officeAgentOf(e.agent_id))!, { state, more } = eventWords(e);
                return (
                  <div key={e.id} className="line-clamp-2 break-keep md:truncate"><span className="num mr-2 text-fg-subtle">{fmtClock(e.created_at, true)}</span>
                    <button type="button" className="mr-1.5 font-semibold text-fg hover:underline" onClick={() => setSel(a.id)}>{prefs.agents[a.id]?.nickname || a.label}</button><Word tone={state.tone} shape={state.shape}>{state.text}</Word>{more && ` · ${tie(more)}`}</div>
                );
              }) : lost ? <LoadFail flush word="실행 기록을 불러오지 못했습니다" retry={load}>{lost}</LoadFail>
                : <div>{seed ? "아직 실행 기록이 없습니다. 과제를 지시하면 캐릭터가 해당 구역으로 이동합니다." : <span className="skel inline-block h-3 w-56 max-w-full align-middle" role="status" aria-label="불러오는 중" />}</div>}
            </div>
            </>}
          </div>
          {detail && !mobile && <aside className="border-line max-xl:border-t xl:border-l">{detail}</aside>}
        </div>
      )}
      {mobile && <MobileBottomSheet open={!!sel} onClose={() => setSel("")} title={selMeta ? (prefs.agents[sel]?.nickname || selMeta.label) : ""} kicker="실행 기록">
        {selMeta && <AgentLog id={sel} events={events} names={names} blank={blank} onOpen={(pid) => { setSel(""); onOpen?.(pid); }} />}
      </MobileBottomSheet>}
      <CharacterCustomizer open={custom} onClose={() => setCustom(false)} toast={toast} />
    </section>
  );
}
