// Platform 4.30.0 · 과제 계기판 (ADR 050): 정식 과제의 진행 경로에 무엇을 적을지 정한다. 그림과 손의 움직임은 components/CourseView.tsx
//   [최종 산출물] · [현재 위치 N/M단계] · [현재 집중 TASK: 담당 → 다음: 담당] 을 한 그림에서 읽는다(3.1.0 GPS 바 · 4.19.0 머리 한 줄 · 트랙 스테퍼를 합쳤다).
//   · 경로의 끝(깃발)은 최종 산출물이다. 맞춤 계획이 없는 과제는 트랙 단계가 경로이고, 그 끝에서 「맞춤 계획으로 전환」할 수 있다
import { IconPlan, IconStage } from "./icons/AxIcons";
import { dday, fmtDay, type Flow, type PlanGps, type PlanGpsStage, type PlanResponse, type Project } from "../api/client";
import { buildCourse, isWaiting, nextStep, type Course, type StageTab, type Station } from "../lib/course";
import { gateWord, needsAnswer } from "../lib/gate";
import CourseView, { Fact, type CourseGoal } from "./CourseView";
import { LoadFail } from "./LoadState";
import { PersonTag } from "./People";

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

/** 끝난 단계는 날짜만(지난 기한이어도 붉게 하지 않는다) */
function Due({ due, done }: { due: string; done: boolean }) {
  if (!due) return <span className="text-fg-muted">기한 미정</span>;
  if (done) return <span className="num">{fmtDay(due)}</span>;
  const d = dday(due);
  if (d && d.n < 0) return <span className="num text-danger">{fmtDay(due)} · {-d.n}일 지남</span>;
  return <span className="num">{fmtDay(due)} <span className="text-fg-muted">{d?.label}</span></span>;
}

/** 눈금판의 값. 비어 있는 값은 무엇이 빠졌는지 적는다(휴대폰은 줄인다) */
function StationFacts({ s, plan, here, pm, compact }: { s: Station; plan: boolean; here: boolean; pm: string; compact: boolean }) {
  const owner = s.owner || (here && !plan ? pm : "");
  return (
    <>
      {(plan || here) && <Fact name="담당">{s.owner && s.ownerEmail ? <PersonTag email={s.ownerEmail} name={s.owner} /> : owner || <span className={here ? "text-warn" : "text-fg-muted"}>{here ? "지정 필요" : "미정"}</span>}</Fact>}
      {plan && <Fact name="마감"><Due due={s.due} done={s.state === "done"} /></Fact>}
      {(s.out || (plan && !compact)) && <Fact name={here ? "이번 산출물" : "산출물"} wide>{s.out || <span className="text-fg-muted">아직 정하지 않았습니다</span>}</Fact>}
    </>
  );
}

export default function ProjectGpsBanner({ flow, data, lost = "", retry, project, pmName = "", busy = false, mobile = false, converting = false, canApprove = false, canAnswer = false, canArtifacts = false,
  onOpenPlan, onConvert, onOpen, onStation, quiet = false }: {
  flow: Flow | null; data: PlanResponse | null; /** 계획을 읽지 못한 까닭 */ lost?: string; retry?: () => unknown; project?: Project; pmName?: string; busy?: boolean; mobile?: boolean; converting?: boolean; /** 같은 화면에 승인 단추가 따로 있으면 머리 단추는 채우지 않는다 */ quiet?: boolean;
  canApprove?: boolean; canAnswer?: boolean; canArtifacts?: boolean;
  onOpenPlan: () => void; onConvert: () => void; onOpen: (t: StageTab) => void; onStation: (key: string, kind: Course["kind"]) => void;
}) {
  const plan = data?.plan ?? null;
  const gps = data?.gps?.agreed ? data.gps : null;
  const course = data && buildCourse(flow, data, isWaiting(project)); // 계획이 있는지 모르는 동안 트랙의 기본 단계를 그리면 과제가 다른 단계에 있는 것처럼 보인다
  if (!data && lost) return <div className="course-wait"><LoadFail flush word="과제 계획을 불러오지 못했습니다" retry={retry}>{lost}</LoadFail></div>;
  if (!course) return <div className="course-wait" role="status">현재 단계를 불러오는 중입니다.</div>;

  const { stations, at, kind } = course;
  const canConvert = !!data && !plan && data.can_edit;
  const planNote = !plan ? "" : gps ? `v${gps.version} ${gps.status === "locked" ? "확정" : "개정 협의"}` : `계획 ${plan.status_label}${plan.open_comments ? ` · 의견 ${plan.open_comments}건` : ""}`;
  /* 경로의 끝: 최종 산출물(누르면 계획) 또는 맞춤 계획으로 전환 */
  const goal: CourseGoal | null = plan ? { icon: IconStage, title: plan.final_deliverable || "최종 산출물 미기재", sub: `최종 산출물 · ${planNote}`, act: "과제 계획 열기", run: onOpenPlan }
    : canConvert ? { icon: IconPlan, title: converting ? "옮기는 중" : "맞춤 계획으로 전환", sub: "단계 · 담당 · 완료 기준을 이 과제에 맞게", act: "맞춤 계획으로 전환", run: onConvert } : null;
  const step = nextStep({ flow, plan: data, project, busy, canApprove, canAnswer, canArtifacts });
  const next = mobile && quiet && needsAnswer(project?.gate_kind) ? null : step; // 휴대폰은 아래 엄지 자리의 「질문에 답하기」 하나만 둔다

  return (
    <CourseView kind={kind} gps={gps ? "agreed" : plan ? "draft" : "track"} label={gps ? `과제 GPS: ${gpsLine(gps)}` : "과제 진행 단계"} at={at} goal={goal} mobile={mobile} disabled={converting}
      stops={stations.map((s, i) => ({
        key: s.key, label: s.label, state: s.state, word: s.state === "wait" ? gateWord(project?.gate_kind) : undefined,
        sub: kind === "plan" ? s.due && <span className="num">{fmtDay(s.due)}</span> : s.count > 0 && <span className="num">산출물 {s.count}건</span>,
        facts: <StationFacts s={s} plan={kind === "plan"} here={i === at} pm={pmName} compact={mobile} />,
        say: [s.owner && `담당 ${s.owner}`, s.due && `마감 ${fmtDay(s.due)}`, s.out],
      }))}
      end={{ title: goal?.title ?? "모든 단계를 마쳤습니다", state: at === stations.length ? `모든 단계 완료${goal ? ` · ${goal.sub}` : ""}` : goal?.sub,
        facts: plan?.definition_of_done && <Fact name="완료 기준" wide>{plan.definition_of_done}</Fact> }}
      next={next && { label: next.label, name: `다음 행동: ${next.label}`, primary: next.urgent && !quiet, go: () => onOpen(next.tab) }}
      onStop={(i) => onStation(stations[i].key, kind)} />
  );
}
