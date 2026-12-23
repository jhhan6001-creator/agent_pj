// Platform 4.30.0 · 과제 계기판 (ADR 050): 광학 레일 위에 단계가 놓이고, 지금 단계에만 광점이 켜진다. 빛이 지나온 길이 끝난 단계다.
//   [최종 산출물] · [현재 위치 N/M단계] · [현재 집중 TASK: 담당 → 다음: 담당] 을 한 그림에서 읽는다(3.1.0 GPS 바 · 4.19.0 머리 한 줄 · 트랙 스테퍼를 합쳤다).
//   · 단계에 마우스 · 초점 · 손가락을 대면 위 눈금판이 그 단계 값으로 바뀐다. 떼면 지금 단계로 돌아온다. 누르면 그 단계를 연다
//   · 눈금판은 모든 단계 값을 같은 칸에 겹쳐 두어 높이가 바뀌지 않는다(훑는 동안 레일이 움직이지 않는다)
//   · 경로의 끝(깃발)은 최종 산출물이다. 맞춤 계획이 없는 과제는 트랙 단계가 경로이고, 그 끝에서 「맞춤 계획으로 전환」할 수 있다
import { useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { IconNext, IconPlan, IconStage } from "./icons/AxIcons";
import { dday, fmtDay, type Flow, type PlanGps, type PlanGpsStage, type PlanResponse, type Project } from "../api/client";
import { buildCourse, nextStep, stationAt, STATION_LABEL, type Course, type StageTab, type Station } from "../lib/course";
import type { MarkShape } from "./Glyphs";
import { PersonTag } from "./People";
import { Word, type WordTone } from "./ui";

const who = (s: PlanGpsStage | null) => {
  if (!s) return "";
  const name = s.owner_name || s.discipline_label || "담당 미정";
  return s.owner_name && s.discipline_label ? `${name}(${s.discipline_label})` : name;
};

/** 한 줄로 읽는 과제 GPS (화면 낭독기) */
export function gpsLine(g: PlanGps): string {
  if (g.all_done) return `최종 산출물: ${g.final_deliverable} · 전체 ${g.total}단계 완료`;
  const c = g.current;
  return [`최종 산출물: ${g.final_deliverable || "미기재"}`,
    c ? `현재 위치: ${c.seq}/${g.total}단계 · ${c.title}` : "",
    c ? `현재 집중 TASK: ${who(c)}${g.next ? ` → 다음: ${who(g.next)}` : ""}` : ""].filter(Boolean).join(" · ");
}

/** 사람이 살펴야 할 상태만 색을 쓴다(뜻은 homeSignals.PROJ_STATUS 와 같다) */
const ALERT: Partial<Record<Station["state"], [WordTone, MarkShape]>> = { wait: ["danger", "stop"], bad: ["danger", "stop"], fix: ["warn", "warn"] };
const State = ({ of, mark = false }: { of: Station["state"]; mark?: boolean }) => {
  const a = ALERT[of];
  return a ? <Word tone={a[0]} shape={mark ? a[1] : undefined}>{STATION_LABEL[of]}</Word> : <>{STATION_LABEL[of]}</>;
};

/** 끝난 단계는 날짜만(지난 기한이어도 붉게 하지 않는다) */
function Due({ due, done }: { due: string; done: boolean }) {
  if (!due) return <span className="text-fg-muted">기한 미정</span>;
  if (done) return <span className="num">{fmtDay(due)}</span>;
  const d = dday(due);
  if (d && d.n < 0) return <span className="num text-danger">{fmtDay(due)} · {-d.n}일 지남</span>;
  return <span className="num">{fmtDay(due)} <span className="text-fg-muted">{d?.label}</span></span>;
}

const Fact = ({ name, wide = false, children }: { name: string; wide?: boolean; children: ReactNode }) => (
  <div className={wide ? "min-w-0 flex-1" : "shrink-0"}><dt>{name}</dt><dd>{children}</dd></div>
);

/** 눈금판 한 장. 비어 있는 값은 무엇이 빠졌는지 적는다(휴대폰은 줄인다) */
function Reading({ course, s, here, pm, compact }: { course: Course; s: Station; here: boolean; pm: string; compact: boolean }) {
  const plan = course.kind === "plan";
  const owner = s.owner || (here && !plan ? pm : "");
  return (
    <>
      <p className="course-count"><b className="num">{s.seq}</b><span className="num"> / {course.stations.length}</span></p>
      <div className="course-name">
        <p className="course-title">{s.label}</p>
        <p className="course-state"><State of={s.state} mark /></p>
      </div>
      <dl className="course-facts">
        {(plan || here) && <Fact name="담당">{s.owner && s.ownerEmail ? <PersonTag email={s.ownerEmail} name={s.owner} /> : owner || <span className={here ? "text-warn" : "text-fg-muted"}>{here ? "지정 필요" : "미정"}</span>}</Fact>}
        {plan && <Fact name="마감"><Due due={s.due} done={s.state === "done"} /></Fact>}
        {(s.out || (plan && !compact)) && <Fact name={here ? "이번 산출물" : "산출물"} wide>{s.out || <span className="text-fg-muted">아직 정하지 않았습니다</span>}</Fact>}
      </dl>
    </>
  );
}

export default function ProjectGpsBanner({ flow, data, project, pmName = "", busy = false, incubating = false, mobile = false, converting = false, canApprove = false, canArtifacts = false,
  onOpenPlan, onConvert, onOpen, onStation, quiet = false }: {
  flow: Flow | null; data: PlanResponse | null; project?: Project; pmName?: string; busy?: boolean; incubating?: boolean; mobile?: boolean; converting?: boolean; /** 같은 화면에 승인 단추가 따로 있으면 머리 단추는 채우지 않는다 */ quiet?: boolean;
  canApprove?: boolean; canArtifacts?: boolean;
  onOpenPlan: () => void; onConvert: () => void; onOpen: (t: StageTab) => void; onStation: (key: string, kind: Course["kind"]) => void;
}) {
  const [probe, setProbe] = useState<number | null>(null);
  const drag = useRef(false);
  const plan = data?.plan ?? null;
  const gps = data?.gps?.agreed ? data.gps : null;
  const canConvert = !!data && !plan && data.can_edit;
  const planNote = !plan ? "" : gps ? `v${gps.version} ${gps.status === "locked" ? "확정" : "개정 협의"}` : `계획 ${plan.status_label}${plan.open_comments ? ` · 의견 ${plan.open_comments}건` : ""}`;

  /* 경로의 끝: 최종 산출물(누르면 계획) 또는 맞춤 계획으로 전환 */
  const goal = plan ? { icon: IconStage, title: plan.final_deliverable || "최종 산출물 미기재", sub: `최종 산출물 · ${planNote}`, act: "과제 계획 열기", run: onOpenPlan }
    : canConvert ? { icon: IconPlan, title: converting ? "옮기는 중" : "맞춤 계획으로 전환", sub: "단계 · 담당 · 완료 기준을 이 과제에 맞게", act: "맞춤 계획으로 전환", run: onConvert } : null;
  if (incubating) return goal && (
    <button type="button" className="course-goal-row border-y border-line py-2" data-gps={gps ? "agreed" : plan ? "draft" : undefined} onClick={goal.run} disabled={converting}>
      <goal.icon size={18} className="shrink-0 text-fg-subtle" />
      <span className="min-w-0 flex-1"><span className="course-label">{goal.title}</span><span className="course-sub">{goal.sub}</span></span>
      <IconNext className="h-4 w-4 shrink-0 text-fg-subtle" />
    </button>
  );

  const course = buildCourse(flow, data, project?.signal === "gate_waiting");
  if (!course) return <div className="course-wait" role="status">현재 단계를 불러오는 중</div>;

  const { stations, at, kind } = course;
  const n = stations.length;
  const cols = n + (goal ? (mobile ? 0.6 : 1.3) : 0);
  const shown = probe ?? at;
  const next = nextStep({ flow, plan: data, project, busy, canApprove, canArtifacts });
  const button = (label: string, go: () => void, urgent = false, name?: string) => (
    <button type="button" className={`${urgent ? "btn-primary" : "btn-ghost"} course-next`} aria-label={name} disabled={converting} onClick={go}>{label}<IconNext className="h-4 w-4" /></button>
  );
  const nextBtn = mobile && probe !== null && probe !== at
    ? probe < n ? button("이 단계 열기", () => onStation(stations[probe].key, kind)) : goal && button(goal.act, goal.run)
    : next && button(next.label, () => onOpen(next.tab), next.urgent && !quiet, `다음 행동: ${next.label}`);

  const slide = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === "mouse" || !drag.current) return;
    const b = e.currentTarget.getBoundingClientRect();
    const i = stationAt(e.clientX - b.left, b.width, cols, goal ? n + 1 : n);
    if (i !== shown) { setProbe(i); try { navigator.vibrate?.(5); } catch { /* 지원하지 않는 기기 */ } }
  };
  const drop = () => { drag.current = false; };

  return (
    <section className="course" data-stage-line data-gps={gps ? "agreed" : plan ? "draft" : "track"} data-compact={mobile || undefined} data-goal={!!goal || undefined} data-done={at === n || undefined}
      aria-label={gps ? `과제 GPS: ${gpsLine(gps)}` : "과제 진행 단계"}
      style={{ "--cols": cols, "--span": goal ? n : Math.max(1, n - 1), "--at": Math.min(at, goal ? n : n - 1) } as CSSProperties}>
      <div className="course-read">
        <div className="course-stack">
          {stations.map((s, i) => (
            <div key={s.key} className="course-panel" data-on={i === shown} aria-hidden={i !== shown || undefined}>
              <Reading course={course} s={s} here={i === at} pm={pmName} compact={mobile} />
            </div>
          ))}
          <div className="course-panel" data-on={shown === n} aria-hidden={shown !== n || undefined}>
            <p className="course-count">{at === n ? <><b className="num">{n}</b><span className="num"> / {n}</span></> : goal && <goal.icon size={34} />}</p>
            <div className="course-name"><p className="course-title">{goal?.title ?? "모든 단계를 마쳤습니다"}</p><p className="course-state">{at === n ? `모든 단계 완료${goal ? ` · ${goal.sub}` : ""}` : goal?.sub}</p></div>
            {plan?.definition_of_done && <dl className="course-facts"><Fact name="완료 기준" wide>{plan.definition_of_done}</Fact></dl>}
          </div>
        </div>
        {!mobile && nextBtn}
      </div>

      {/* 경로가 트랙 ↔ 계획으로 바뀌면 새로 그린다(광점이 엉뚱한 길을 지나가지 않게) */}
      <div key={`${kind}${n}`} className="course-rail" onPointerLeave={(e) => { if (e.pointerType === "mouse") setProbe(null); }}
        onPointerDown={(e) => { drag.current = e.pointerType !== "mouse"; }} onPointerMove={slide} onPointerUp={drop} onPointerCancel={drop}>
        <span className="course-line" aria-hidden />
        <span className="course-line course-beam" aria-hidden />
        <ol className="course-stops">
          {stations.map((s, i) => (
            <li key={s.key} data-state={s.state} data-here={i === at || undefined}>
              <button type="button" aria-current={i === at ? "step" : undefined} data-probe={probe === i || undefined}
                aria-label={[`${s.seq}단계 ${s.label}`, STATION_LABEL[s.state], s.owner && `담당 ${s.owner}`, s.due && `마감 ${fmtDay(s.due)}`, s.out].filter(Boolean).join(", ")}
                onPointerEnter={(e) => { if (e.pointerType === "mouse") setProbe(i); }}
                onFocus={(e) => { if (e.currentTarget.matches(":focus-visible")) setProbe(i); }} onBlur={() => { if (!mobile) setProbe(null); }}
                onClick={() => (mobile ? setProbe(i === at ? null : i) : onStation(s.key, kind))}>
                <span className="course-dot" aria-hidden />
                <span className="course-label">{s.label}</span>
                <span className="course-sub">{ALERT[s.state] ? <State of={s.state} />
                  : kind === "plan" ? s.due && <span className="num">{fmtDay(s.due)}</span> : s.count > 0 && <span className="num">산출물 {s.count}건</span>}</span>
              </button>
            </li>
          ))}
          {goal && (
            <li className="course-goal" data-here={at === n || undefined}>
              <button type="button" data-probe={probe === n || undefined} aria-label={`${goal.title}, ${goal.sub}. ${goal.act}`} disabled={converting}
                onPointerEnter={(e) => { if (e.pointerType === "mouse") setProbe(n); }}
                onFocus={(e) => { if (e.currentTarget.matches(":focus-visible")) setProbe(n); }} onBlur={() => { if (!mobile) setProbe(null); }}
                onClick={() => (mobile ? setProbe(n) : goal.run())}>
                <span className="course-dot" aria-hidden><goal.icon size={18} /></span>
                <span className="course-label">{goal.title}</span><span className="course-sub">{goal.sub}</span>
              </button>
            </li>
          )}
        </ol>
        {at < n && <span className="course-light" data-state={stations[at].state} aria-hidden />}
        {probe !== null && <span className="course-probe" style={{ "--probe": probe } as CSSProperties} aria-hidden />}
      </div>
      {mobile && nextBtn}
    </section>
  );
}
