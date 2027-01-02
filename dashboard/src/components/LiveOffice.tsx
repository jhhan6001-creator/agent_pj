// Platform 1.7.0 현황 홈 「에이전트 라이브 오피스」
//  ┌ 상태 카운터 스트립(1px 헤어라인): 작업 중 · 검토·회의 · 자료 조사 · 대기 · 오류·보완 ··· [캐릭터 꾸미기] [접기]
//  ├ 아이소메트릭 연구실(SVG): 5개 구역으로 캐릭터가 부드럽게 이동, 머리 위 말풍선에 현재 작업 1줄
//  └ 미니 라이브 피드 3줄 · 캐릭터 클릭 → 해당 에이전트 실행 기록
//  prefers-reduced-motion 이면 이동·호흡 모션 없이 최종 위치만 그린다.
//  4.30.0 (ADR 050): 이름은 일하는 캐릭터에만 단다(쉬는 캐릭터는 손을 대거나 고르면 나온다).
//  4.58.0 (ADR 060): 캐릭터 10명은 Blender 그림이다. 자리를 옮기는 동안 걷고, 일하는 동안 움직이고, 통과 · 오류는 한 번 보인다.
//  4.61.0 (ADR 063): 방은 캐릭터와 같은 빛으로 만든 Blender 그림이고, 일하는 구역에만 불이 켜진다(office/OfficeRoom).
//  4.64.1 (ADR 063): 장면 오른쪽 위에서 방의 불을 끄고 켠다. 사람마다 저장하고, 장면 안에서만 바뀐다.
//  4.60.0 (ADR 062): 쉬는 동안에도 숨 쉬고 둘러보고 서로 이야기한다. 이동은 가구를 피해 걷는다(office/crew · floor · walk).
//   구역 이름은 방 밖에 적고, 말풍선 · 피드 · 기록은 「AI 분석 흐름도」와 같은 말을 쓴다. 휴대폰은 말풍선이 상태만 말하고 기록은 아래 시트로 연다
import { memo, useCallback, useEffect, useId, useMemo, useRef, useState, type MouseEvent, type ReactNode, type RefObject } from "react";
import { ChevronDown, ChevronUp, Lightbulb, LightbulbOff, Palette } from "lucide-react";
import { api, fmtClock, type ExecEvent, type Project } from "../api/client";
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
import OfficeFx from "./office/OfficeFx";
import { tintOf } from "./office/sprites";
import type { Crew } from "./office/crew";
import { SIGN, iso } from "./office/floor";
import OfficeRoom from "./office/OfficeRoom";
import { standAt, useCrew, useView, useWalk } from "./office/useCrew";
import { OfficeNight, useOfficePalette } from "./office/palette";
import {
  OFFICE_AGENTS, STATE_LABEL, ZONES, countStates, deriveOffice, lookOf, officeAgentOf, type AgentLive, type AgentMeta, type OfficeState,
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

const short = (t: string, n: number) => (t.length > n ? t.slice(0, n - 1) + "…" : t);

/** 말풍선 (HTML · 글자는 화면 픽셀로 또렷하게). 휴대폰은 발밑 이름을 지우고 말풍선이 누구인지 말한다 */
const bubbleText = (l: AgentLive, name: string) => {
  const said = l.state === "error" ? stepState(l.status).text : name ? "" : short(l.message || STATE_LABEL[l.state], 16);
  return [name, said].filter(Boolean).join(" ");
};
/** 말풍선 한 줄의 높이 · 글자 폭 (그림판 단위). 휴대폰은 그림이 절반으로 줄어 같은 글자가 두 배로 자리를 쓴다 */
const BUBBLE = { wide: { row: 25, char: 11, pad: 34, most: 134, sign: 11, lamp: [548, 40] }, narrow: { row: 45, char: 22, pad: 62, most: 267, sign: 21, lamp: [556, 84] } };

const Bubble = memo(function Bubble({ live, name, up, dx, crew }: { live: AgentLive; name: string; up: number; dx: number; crew: Crew }) {
  const ref = useRef<HTMLDivElement>(null), view = useView(crew, live.id);
  useWalk(ref, view);
  const err = live.state === "error";
  const text = bubbleText(live, name);
  return (
    <div ref={ref} className="office-agent office-bubble-anchor" style={{ transform: standAt(view.seat) }} aria-hidden>
      <div className={`office-bubble ${err ? "is-err" : ""}`} style={{ bottom: `calc(${up} * var(--u))`, marginLeft: `calc(${dx} * var(--u))`, ["--tail" as string]: `calc(50% - ${dx} * var(--u))` }}>
        <span className="truncate">{text}</span>
        {!err && <span className="office-dots"><i /><i /><i /></span>}
      </div>
    </div>
  );
});

/** 캐릭터 한 명. 걸음은 바깥 div 의 transform(합성 레이어)만 바꾼다 */
const AgentSprite = memo(function AgentSprite({ meta, live, selected, color, nickname, onSelect, scope, crew }: {
  meta: AgentMeta; live: AgentLive; selected: boolean;
  color: string; nickname: string; onSelect: (id: string) => void; scope: string; crew: Crew;
}) {
  const P = useOfficePalette();
  const name = nickname || meta.label;
  const ref = useRef<HTMLDivElement>(null), view = useView(crew, meta.id);
  useWalk(ref, view, true);
  const onEnd = useCallback((seq: number) => crew.ended(meta.id, seq), [crew, meta.id]);
  return (
    <div ref={ref} className="office-agent" style={{ transform: standAt(view.seat), zIndex: Math.round(iso(...view.seat)[1]) }}>
      <button type="button" className="office-hit" onClick={() => onSelect(meta.id)} aria-pressed={selected}
        aria-label={`${name} ${STATE_LABEL[live.state]}${live.message ? `: ${live.message}` : ""}`}
        title={`${name} (${meta.en}) · ${meta.wear} · ${STATE_LABEL[live.state]}${live.message ? ` · ${live.message}` : ""}`}>
        <svg viewBox="-26 -50 52 66" className="h-full w-full overflow-visible" aria-hidden>
          {selected && <ellipse cx={0} cy={0} rx={15} ry={6} fill="none" stroke={P.selectRing} strokeWidth={1.2} />}
          <Character meta={meta} color={color} state={live.state} uid={`${scope}-${meta.id}`} act={view.act} onEnd={onEnd} />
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
  const { prefs, ready, save } = useUiPrefs();
  const { data: seed, lost, load } = useLoad(() => api.recentEvents(80), [], tick);
  const [now, setNow] = useState(Date.now());
  const [sel, setSel] = useState("");
  const [showMap, setShowMap] = useState(false);
  const [custom, setCustom] = useState(false);
  // 1.23.0: 한 화면에 사무실이 둘 이상 그려져도 SVG id(그라데이션·아바타 자르기)가 겹치지 않도록 범위를 붙인다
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
    if (box.width > 520 || (e.target as Element).closest(".office-hit, .office-switch")) return; // 넓은 화면과 키보드는 캐릭터 단추가 직접 받는다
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
  const names = useMemo(() => Object.fromEntries(projects.map((p) => [p.project_id, p.project_name])), [projects]);
  const recentQueue = (row: AgentLive) => row.status === "queued" && now - Date.parse(row.at) < 15 * 60 * 1000;
  const mobileAgents = OFFICE_AGENTS.filter(agent => live[agent.id].state !== "idle" || recentQueue(live[agent.id]))
    .sort((a, b) => Number(live[b.id].state === "error") - Number(live[a.id].state === "error"));
  const feed = events.filter((e) => officeAgentOf(e.agent_id) && e.status !== "queued").slice(-3).reverse();
  const collapsed = prefs.office_collapsed;
  const toggle = () => save({ ...prefs, office_collapsed: !collapsed }).catch((e) => toast(e.message, "err"));
  const night = ready && prefs.office_lights_off;
  const flip = () => save({ ...prefs, office_lights_off: !night }).catch((e) => toast(e.message, "err"));
  const selMeta = OFFICE_AGENTS.find((a) => a.id === sel);

  /** 휴대폰 말풍선에 적는 이름. PC 는 발밑에 있어 빈 값 */
  const tagOf = useCallback((a: AgentMeta) => (mobile ? prefs.agents[a.id]?.nickname || a.label : ""), [mobile, prefs.agents]);

  // 4.60.0 (ADR 062): 장면이 보이고 실행 기록을 받은 동안에만 움직인다. 자리 · 동작 · 걸음은 진행표가 정한다
  const shown = !collapsed && (!mobile || showMap), still = useReducedMotion();
  const members = useMemo(() => OFFICE_AGENTS.map((a) => ({ id: a.id, state: live[a.id].state, zone: live[a.id].zone, passed: live[a.id].status === "passed" })), [live]);
  const colors = useMemo(() => Object.fromEntries(OFFICE_AGENTS.map((a) => [a.id, tintOf(lookOf(a, prefs.agents[a.id]).color, a.color)])), [prefs.agents]);
  const { crew, seats } = useCrew(members, colors, shown && awake && !still && !!seed);
  const positions = useMemo(() => Object.fromEntries(OFFICE_AGENTS.map((a) => [a.id, iso(...seats[a.id])])), [seats]);

  // 말풍선 배치: 앞쪽(화면 아래) 캐릭터부터 자리를 잡고, 벽 위 구역 이름 · 조명 단추 · 이미 놓인 말풍선과 겹치면 좌우 · 한 줄 위로 비켜 놓는다. 그림판 안에 자리가 없으면 그리지 않는다(누가 무엇을 하는지는 발밑 이름 · 아래 피드에 있다) (SVG 좌표)
  const bubbleAt = useMemo(() => {
    const B = BUBBLE[mobile ? "narrow" : "wide"];
    const placed = ZONES.filter((z) => z.id === "plan" || z.id === "research")
      .map((z): [number, number, number, number] => { const [x, y] = SIGN[z.id]; return [x - 4, y - B.sign - 2, x + z.label.length * B.sign, y + 2]; });
    placed.push([B.lamp[0], 0, 640, B.lamp[1]]); // 조명 단추 자리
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
                    <button type="button" className="flex min-h-[44px] w-full items-center gap-3 rounded-lg py-2 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                      onClick={() => {
                        if (canOpen) { requestProjectTab(row.projectId, "flow"); onOpen?.(row.projectId); }
                        else onSelect(agent.id);
                      }}>
                      <svg viewBox="-24 -48 48 52" width={36} height={40} className="shrink-0" aria-hidden>
                        <Character meta={agent} color={lookOf(agent, prefs.agents[agent.id]).color} state={row.state} uid={`${scope}-list-${agent.id}`} />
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
              <button type="button" className="btn-quiet min-h-[44px]" aria-expanded={showMap} onClick={() => setShowMap(value => !value)}>
                {showMap ? "오피스 장면 닫기" : "오피스 장면 보기"}
              </button>
              <details className="py-1">
                <summary className="cursor-pointer py-2 text-t5">전체 에이전트 실행 기록</summary>
                <ul className="divide-y divide-line">
                  {OFFICE_AGENTS.map(agent => <li key={agent.id}>
                    <button type="button" className="min-h-[44px] w-full py-2 text-left text-t5" onClick={() => onSelect(agent.id)}>{agent.label} 실행 기록</button>
                  </li>)}
                </ul>
              </details>
            </div>}
            {(!mobile || showMap) && <>
            <div className={`office-stage mx-auto max-w-[716px] ${awake ? "" : "office-paused"}`} data-night={night || undefined} onClick={pickNear}
              role="group" aria-label={`에이전트 ${OFFICE_AGENTS.length}명: ${ORDER.map((s) => `${STATE_LABEL[s]} ${counts[s]}`).join(", ")}`}>
              <OfficeNight.Provider value={night}>
              <OfficeRoom live={live} scope={scope} wait={!ready} />
              {OFFICE_AGENTS.map((a) => {
                const look = lookOf(a, prefs.agents[a.id]);
                return <AgentSprite key={a.id} meta={a} live={live[a.id]} selected={sel === a.id}
                  color={look.color} nickname={look.nickname} onSelect={onSelect} scope={scope} crew={crew} />;
              })}
              <OfficeFx live={live} crew={crew} ready={!!seed} on={shown && awake && !still} now={now} />{/* 4.59.0 시작 · 통과 · 넘겨주기 · 오류 · 대기 (ADR 061) */}
              {/* 말풍선은 캐릭터 위 별도 층 — 앞줄 캐릭터에 가려지지 않는다 */}
              <div className="office-bubbles">
                {OFFICE_AGENTS.map((a) => bubbleAt[a.id] && (
                  <Bubble key={a.id} live={live[a.id]} name={tagOf(a)} {...bubbleAt[a.id]} crew={crew} />
                ))}
              </div>
              </OfficeNight.Provider>
              <button type="button" className="office-switch" onClick={flip} disabled={!ready} aria-label={night ? "오피스 불 켜기" : "오피스 불 끄기"}>
                {night ? <LightbulbOff className="h-4 w-4" aria-hidden /> : <Lightbulb className="h-4 w-4" aria-hidden />}<span>{night ? "불 켜기" : "불 끄기"}</span>
              </button>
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
