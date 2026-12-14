// Platform 1.7.0 현황 홈 「에이전트 라이브 오피스」
//  ┌ 상태 카운터 스트립(1px 헤어라인): 작업 중 · 검토·회의 · 자료 조사 · 대기 · 오류·보완 ··· [캐릭터 꾸미기] [접기]
//  ├ 아이소메트릭 연구실(SVG): 5개 구역으로 캐릭터가 부드럽게 이동, 머리 위 말풍선에 현재 작업 1줄
//  └ 미니 라이브 피드 3줄 · 캐릭터 클릭 → 해당 에이전트 실행 기록
//  모바일(767px 이하): 컴팩트 캐릭터 스트립. prefers-reduced-motion 이면 이동·호흡 모션 없이 최종 위치만 그린다.
import { useEffect, useMemo, useState, type ReactElement } from "react";
import { ChevronDown, ChevronUp, Palette, X } from "lucide-react";
import { api, type ExecEvent, type Project } from "../api/client";
import { useUiPrefs } from "../hooks/useUiPrefs";
import { StatusMark, type MarkShape } from "./Glyphs";
import MobileBottomSheet from "./MobileBottomSheet";
import CharacterCustomizer from "./CharacterCustomizer";
import Character from "./office/Character";
import {
  OFFICE_AGENTS, STATE_LABEL, ZONES, countStates, deriveOffice, lookOf, officeAgentOf, type AgentLive, type OfficeState, type Zone,
} from "./office/agents";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
type Ev = Pick<ExecEvent, "id" | "agent_id" | "status" | "message" | "created_at" | "project_id">;

export const STATE_MARK: Record<OfficeState, { shape: MarkShape; cls: string }> = {
  working: { shape: "run", cls: "text-[#73B956]" }, review: { shape: "run", cls: "text-[#01B2BA]" },
  research: { shape: "run", cls: "text-[#60A5FA]" }, idle: { shape: "idle", cls: "text-zinc-500" }, error: { shape: "stop", cls: "text-[#E94F45]" },
};
const ORDER: OfficeState[] = ["working", "review", "research", "idle", "error"];

// ---------------------------------------------------------------- 아이소메트릭 좌표
const TW = 56, TH = 28, OX = 8 * (TW / 2) + 24, OY = 64;
const iso = (x: number, y: number): [number, number] => [OX + (x - y) * (TW / 2), OY + (x + y) * (TH / 2)];
const ZONE_RECT: Record<Zone, [number, number, number, number]> = {
  plan: [0, 0, 4, 4], research: [4, 0, 8, 4], lab: [8, 0, 12, 4], review: [0, 4, 6, 8], lounge: [6, 4, 12, 8],
};
const pts = (...p: [number, number][]) => p.map(([x, y]) => iso(x, y).join(",")).join(" ");

/** 구역 안 i 번째 자리 (그리드 좌표) */
export function slotOf(zone: Zone, i: number): [number, number] {
  const [x0, y0, x1] = ZONE_RECT[zone];
  const cols = Math.max(2, x1 - x0 - 1);
  const col = i % cols, row = Math.floor(i / cols);
  return [x0 + 1 + col * ((x1 - x0 - 2) / Math.max(1, cols - 1)), y0 + 1.6 + row * 1.25];
}

function IsoBox({ x, y, w, d, h, top = "#1F1F25", side = "#16161A", front = "#1A1A1F" }: {
  x: number; y: number; w: number; d: number; h: number; top?: string; side?: string; front?: string;
}) {
  const up = (p: [number, number]): [number, number] => [p[0], p[1] - h];
  const a = iso(x, y), b = iso(x + w, y), c = iso(x + w, y + d), e = iso(x, y + d);
  const s = (...p: [number, number][]) => p.map((q) => q.join(",")).join(" ");
  return (
    <g stroke="#2A2A30" strokeWidth={0.8}>
      <polygon points={s(e, c, up(c), up(e))} fill={front} />
      <polygon points={s(c, b, up(b), up(c))} fill={side} />
      <polygon points={s(up(a), up(b), up(c), up(e))} fill={top} />
    </g>
  );
}

function Floor() {
  const lines: ReactElement[] = [];
  for (let i = 1; i < 12; i++) lines.push(<polyline key={`x${i}`} points={pts([i, 0], [i, 8])} />);
  for (let j = 1; j < 8; j++) lines.push(<polyline key={`y${j}`} points={pts([0, j], [12, j])} />);
  return (
    <g>
      <polygon points={pts([0, 0], [12, 0], [12, 8], [0, 8])} fill="#111114" stroke="#242429" />
      {ZONES.map((z) => {
        const [x0, y0, x1, y1] = ZONE_RECT[z.id];
        return <polygon key={z.id} points={pts([x0, y0], [x1, y0], [x1, y1], [x0, y1])} fill={z.id === "lounge" ? "#121216" : "#141418"} stroke="#2A2A30" />;
      })}
      <g stroke="#1B1B20" strokeWidth={0.6} fill="none">{lines}</g>
      {/* 가구: 화이트보드 · 리서치 책상 · 랩 벤치 · 회의 테이블 · 커피 머신 */}
      <polygon points={[iso(0.4, 0.15), iso(3.6, 0.15)].map(([x, y]) => `${x},${y}`).join(" ") + " " + [iso(3.6, 0.15), iso(0.4, 0.15)].map(([x, y]) => `${x},${y - 34}`).join(" ")}
        fill="#1F1F25" stroke="#3F3F46" strokeWidth={0.8} />
      <g stroke="#52525B" strokeWidth={0.8}><polyline fill="none" points={`${iso(1, 0.15)[0]},${iso(1, 0.15)[1] - 24} ${iso(1.8, 0.15)[0]},${iso(1.8, 0.15)[1] - 18} ${iso(2.6, 0.15)[0]},${iso(2.6, 0.15)[1] - 26}`} /></g>
      <IsoBox x={4.5} y={0.5} w={1.3} d={0.7} h={10} /><IsoBox x={6.3} y={0.5} w={1.3} d={0.7} h={10} />
      <IsoBox x={4.9} y={0.6} w={0.5} d={0.1} h={20} top="#27272A" side="#0E3B3D" front="#0E3B3D" />
      <IsoBox x={6.7} y={0.6} w={0.5} d={0.1} h={20} top="#27272A" side="#0E3B3D" front="#0E3B3D" />
      <IsoBox x={8.4} y={0.4} w={3.2} d={0.8} h={11} />
      <IsoBox x={9.2} y={0.5} w={0.7} d={0.3} h={19} top="#27272A" side="#173018" front="#173018" />
      <ellipse cx={iso(3, 6)[0]} cy={iso(3, 6)[1]} rx={46} ry={20} fill="#1C1C21" stroke="#3F3F46" strokeWidth={0.8} />
      <IsoBox x={11.1} y={4.3} w={0.6} d={0.6} h={22} />
      <IsoBox x={7} y={7.1} w={2.6} d={0.6} h={6} top="#202026" />
      {ZONES.map((z) => {
        const [x0, , , y1] = ZONE_RECT[z.id];
        const [lx, ly] = iso(x0 + 0.25, y1 - 0.25); // 구역 앞쪽 왼 모서리 안쪽 (캐릭터 자리와 겹치지 않는다)
        return <text key={z.id} x={lx + 4} y={ly + 3} fontSize={10.5} fill="#8A8A93" className="select-none">{z.label}</text>;
      })}
    </g>
  );
}

const p2 = (n: number) => String(n).padStart(2, "0");
const hhmmss = (iso_: string) => { const d = new Date(iso_); return isNaN(d.getTime()) ? "--:--:--" : `${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`; };
const short = (t: string, n: number) => (t.length > n ? t.slice(0, n - 1) + "…" : t);

function Bubble({ live, x, y }: { live: AgentLive; x: number; y: number }) {
  if (live.state === "idle") return null;
  const text = live.state === "error" ? `보완 필요 · ${short(live.message || "오류", 12)}` : short(live.message || STATE_LABEL[live.state], 16);
  const w = Math.max(48, Math.min(150, text.length * 9 + 16));
  return (
    <g transform={`translate(${x - w / 2}, ${y})`} className="pointer-events-none">
      <rect width={w} height={17} fill="#1C1C21" stroke={live.state === "error" ? "#7F1D1D" : "#3F3F46"} strokeWidth={0.8} />
      <path d={`M${w / 2 - 4} 17 L${w / 2} 21 L${w / 2 + 4} 17`} fill="#1C1C21" stroke={live.state === "error" ? "#7F1D1D" : "#3F3F46"} strokeWidth={0.8} />
      <text x={6} y={12} fontSize={9.5} fill={live.state === "error" ? "#F8B4AF" : "#E4E4E7"}>{text}</text>
      {live.state !== "error" && <g className="office-dots" fill="#73B956">{[0, 1, 2].map((i) => <circle key={i} cx={w - 14 + i * 4} cy={8.5} r={1.1} />)}</g>}
    </g>
  );
}

function AgentLog({ id, events, names, onOpen }: { id: string; events: Ev[]; names: Record<string, string>; onOpen?: (pid: string) => void }) {
  const rows = events.filter((e) => officeAgentOf(e.agent_id) === id).slice(-20).reverse();
  if (!rows.length) return <div className="px-4 py-6 text-sm text-zinc-400">최근 실행 기록이 없습니다.</div>;
  return (
    <ul className="divide-y divide-line text-sm">
      {rows.map((e) => (
        <li key={e.id} className="px-4 py-2">
          <div className="flex flex-wrap items-center gap-x-2 text-xs text-zinc-400">
            <span className="mono whitespace-nowrap">{hhmmss(e.created_at)}</span><span className="whitespace-nowrap">{e.agent_id} · {e.status}</span>
            {e.project_id && onOpen && <button className="ml-auto max-w-full truncate text-zinc-300 hover:underline" onClick={() => onOpen(e.project_id)}>{names[e.project_id] || e.project_id}</button>}
          </div>
          <div className="mt-0.5 break-words text-zinc-200">{e.message || "-"}</div>
        </li>
      ))}
    </ul>
  );
}

export default function LiveOffice({ execs, projects, tick, mobile = false, onOpen, toast }: {
  execs: Ev[]; projects: Project[]; tick: number; mobile?: boolean; onOpen?: (pid: string) => void; toast: Toast;
}) {
  const { prefs, save } = useUiPrefs();
  const [seed, setSeed] = useState<Ev[]>([]);
  const [now, setNow] = useState(Date.now());
  const [sel, setSel] = useState("");
  const [custom, setCustom] = useState(false);
  useEffect(() => { api.recentEvents(80).then((r) => setSeed(r)).catch(() => undefined); }, [tick]);
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 30000); return () => window.clearInterval(t); }, []);

  const events = useMemo(() => {
    const m = new Map<number | string, Ev>();
    [...seed, ...execs].forEach((e) => m.set(e.id ?? `${e.agent_id}${e.created_at}`, e));
    return [...m.values()].sort((a, b) => (a.created_at || "").localeCompare(b.created_at || ""));
  }, [seed, execs]);
  const live = useMemo(() => deriveOffice(events, Math.max(now, Date.now() - 1)), [events, now]);
  const counts = countStates(live);
  const names = useMemo(() => Object.fromEntries(projects.map((p) => [p.project_id, p.project_name])), [projects]);
  const feed = events.filter((e) => officeAgentOf(e.agent_id) && e.message).slice(-3).reverse();
  const collapsed = prefs.office_collapsed;
  const toggle = () => save({ ...prefs, office_collapsed: !collapsed }).catch((e) => toast(e.message, "err"));
  const selMeta = OFFICE_AGENTS.find((a) => a.id === sel);

  // 구역별 자리 배정 (목록 순서대로)
  const positions = useMemo(() => {
    const used: Record<string, number> = {};
    const out: Record<string, [number, number]> = {};
    OFFICE_AGENTS.forEach((a) => { const z = live[a.id].zone; const i = used[z] ?? 0; used[z] = i + 1; out[a.id] = iso(...slotOf(z, i)); });
    return out;
  }, [live]);

  // 가까이 선 캐릭터끼리 말풍선이 겹치지 않게 같은 구역의 활성 캐릭터는 번갈아 한 줄 위로 올린다
  const bubbleRow = useMemo(() => {
    const seen: Record<string, number> = {};
    const out: Record<string, number> = {};
    OFFICE_AGENTS.forEach((a) => { const l = live[a.id]; if (l.state === "idle") return; const n = seen[l.zone] ?? 0; seen[l.zone] = n + 1; out[a.id] = n % 2; });
    return out;
  }, [live]);

  const strip = (
    <div className="flex min-h-[3.4rem] flex-wrap items-center border-b border-line">
      <div className="flex min-w-0 items-center gap-2 px-4 py-2 text-lg font-bold text-[#F4F4F5] max-md:w-full max-md:text-base">
        에이전트 라이브 오피스
        <span className="text-xs font-normal text-zinc-400 max-md:ml-auto">실시간</span>
      </div>
      <div className="flex flex-1 items-stretch max-md:w-full max-md:border-t max-md:border-line">
        {ORDER.map((s) => (
          <div key={s} className="flex flex-1 items-center justify-center gap-1.5 border-l border-line px-3 py-2 first:max-md:border-l-0 md:flex-none md:px-4" title={STATE_LABEL[s]}>
            <StatusMark shape={STATE_MARK[s].shape} className={STATE_MARK[s].cls} live={s !== "idle" && s !== "error" && counts[s] > 0} />
            <span className="text-xs text-zinc-400 max-md:hidden">{STATE_LABEL[s]}</span>
            <span className={`mono tabular-nums text-base font-semibold ${counts[s] ? (s === "error" ? "text-[#F07A72]" : "text-zinc-100") : "text-zinc-500"}`}
              aria-label={`${STATE_LABEL[s]} ${counts[s]}`}>{counts[s]}</span>
          </div>
        ))}
      </div>
      <div className="flex items-center gap-1 border-l border-line px-2 max-md:w-full max-md:justify-end max-md:border-l-0 max-md:border-t">
        <button className="btn-ghost touch px-2.5 py-1 text-xs" onClick={() => setCustom(true)}><Palette className="h-3.5 w-3.5" />캐릭터 꾸미기</button>
        <button className="btn-ghost touch px-2 py-1 text-xs" onClick={toggle} aria-expanded={!collapsed} aria-label={collapsed ? "오피스 펼치기" : "오피스 접기"}>
          {collapsed ? <ChevronDown className="h-4 w-4" /> : <ChevronUp className="h-4 w-4" />}{collapsed ? "펼치기" : "접기"}
        </button>
      </div>
    </div>
  );

  const detail = selMeta && (
    <>
      <div className="flex min-h-[3rem] items-center gap-2 border-b border-line px-4">
        <StatusMark shape={STATE_MARK[live[sel].state].shape} className={STATE_MARK[live[sel].state].cls} />
        <span className="font-semibold text-zinc-100">{prefs.agents[sel]?.nickname || selMeta.label}</span>
        <span className="text-xs text-zinc-400">{selMeta.en} · {STATE_LABEL[live[sel].state]}</span>
        {!mobile && <button className="touch-icon ml-auto text-zinc-400" onClick={() => setSel("")} aria-label="닫기"><X className="h-4 w-4" /></button>}
      </div>
      <AgentLog id={sel} events={events} names={names} onOpen={onOpen} />
    </>
  );

  const ordered = [...OFFICE_AGENTS].sort((a, b) => ORDER.indexOf(live[a.id].state) - ORDER.indexOf(live[b.id].state));
  const activeAgents = ordered.filter((a) => live[a.id].state !== "idle");
  const idleN = ordered.length - activeAgents.length;

  return (
    <section className="border-b border-line" aria-label="에이전트 라이브 오피스">
      {strip}
      {!collapsed && (mobile ? (
        <div className="no-scrollbar flex snap-x gap-0 overflow-x-auto border-b border-line" role="list" aria-label="활성 에이전트">
          {activeAgents.map((a) => {
            const l = live[a.id];
            const look = lookOf(a, prefs.agents[a.id]);
            return (
              <button key={a.id} role="listitem" onClick={() => setSel(a.id)}
                className="flex w-[9.5rem] shrink-0 snap-start items-center gap-2 border-r border-line px-3 py-2 text-left active:bg-[#1C1C21]">
                <svg viewBox="-18 -46 36 50" width={34} height={46} aria-hidden className="shrink-0">
                  <Character meta={a} preset={prefs.preset} {...look} state={l.state} uid={`m-${a.id}`} />
                </svg>
                <span className="min-w-0">
                  <span className="flex items-center gap-1 text-sm text-zinc-100"><StatusMark shape={STATE_MARK[l.state].shape} className={STATE_MARK[l.state].cls} />{look.nickname || a.label}</span>
                  <span className="line-clamp-2 text-xs text-zinc-400">{l.message || STATE_LABEL[l.state]}</span>
                </span>
              </button>
            );
          })}
          <div className="flex shrink-0 items-center gap-2 px-3 py-2 text-sm text-zinc-400" role="listitem">
            <StatusMark shape="idle" className="text-zinc-500" />{activeAgents.length ? `대기 ${idleN}` : `모든 에이전트 대기 (${idleN})`}
          </div>
        </div>
      ) : (
        <div className={`grid ${sel ? "xl:grid-cols-[1fr_360px]" : ""}`}>
          <div className="min-w-0">
            <svg viewBox="0 0 640 340" className="block h-auto w-full max-h-[380px]" role="img"
              aria-label={`에이전트 ${OFFICE_AGENTS.length}명: ${ORDER.map((s) => `${STATE_LABEL[s]} ${counts[s]}`).join(", ")}`}>
              <Floor />
              {OFFICE_AGENTS.map((a) => {
                const [x, y] = positions[a.id];
                const l = live[a.id];
                const look = lookOf(a, prefs.agents[a.id]);
                return (
                  <g key={a.id} className="office-agent" style={{ transform: `translate(${x}px, ${y}px)` }}
                    role="button" tabIndex={0} aria-label={`${look.nickname || a.label} ${STATE_LABEL[l.state]}${l.message ? `: ${l.message}` : ""}`}
                    onClick={() => setSel(sel === a.id ? "" : a.id)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSel(a.id); } }}>
                    <title>{`${look.nickname || a.label} (${a.en}) · ${STATE_LABEL[l.state]}${l.message ? ` · ${l.message}` : ""}`}</title>
                    {sel === a.id && <ellipse cx={0} cy={0} rx={15} ry={6} fill="none" stroke="#01B2BA" strokeWidth={1.2} />}
                    <Character meta={a} preset={prefs.preset} {...look} state={l.state} uid={a.id} />
                    <text y={12} fontSize={9} textAnchor="middle" fill={l.state === "idle" ? "#71717A" : "#D4D4D8"} className="select-none">{short(look.nickname || a.label, 7)}</text>
                    <Bubble live={l} x={0} y={-72 - (bubbleRow[a.id] ?? 0) * 30} />
                  </g>
                );
              })}
            </svg>
            <div className="border-t border-line px-4 py-2 font-mono text-xs leading-6 text-zinc-400" aria-live="polite" aria-label="라이브 피드">
              {feed.length ? feed.map((e) => {
                const a = OFFICE_AGENTS.find((x) => x.id === officeAgentOf(e.agent_id))!;
                return (
                  <div key={e.id} className="truncate"><span className="text-zinc-500">{hhmmss(e.created_at)}</span>{" "}
                    <button className="text-zinc-200 hover:underline" onClick={() => setSel(a.id)}>[{a.en}]</button> {e.message}</div>
                );
              }) : <div>아직 실행 기록이 없습니다. 과제를 지시하면 캐릭터가 해당 구역으로 이동합니다.</div>}
            </div>
          </div>
          {sel && <aside className="border-line max-xl:border-t xl:border-l">{detail}</aside>}
        </div>
      ))}
      {mobile && <MobileBottomSheet open={!!sel} onClose={() => setSel("")} title={selMeta ? (prefs.agents[sel]?.nickname || selMeta.label) : ""} kicker="실행 기록">
        {selMeta && <AgentLog id={sel} events={events} names={names} onOpen={(pid) => { setSel(""); onOpen?.(pid); }} />}
      </MobileBottomSheet>}
      <CharacterCustomizer open={custom} onClose={() => setCustom(false)} mobile={mobile} toast={toast} />
    </section>
  );
}
