// Platform 4.30.0 · 진행 경로 그림 (ADR 050): 광학 레일 위에 단계가 놓이고, 지금 단계에만 광점이 켜진다. 빛이 지나온 길이 끝난 단계다.
//   과제 계기판(ProjectGpsBanner)과 아이디어방(IdeaRoomPanel 의 IdeaCourse)이 같은 그림을 쓴다. 여기는 그리기와 손의 움직임만 맡고, 무엇을 적을지는 부르는 쪽이 정한다.
//   · 단계에 마우스 · 초점 · 손가락을 대면 위 눈금판이 그 단계 값으로 바뀐다. 떼면 지금 단계로 돌아온다. 누르면 그 단계를 연다
//   · 눈금판은 모든 단계 값을 같은 칸에 겹쳐 두어 높이가 바뀌지 않는다(훑는 동안 레일이 움직이지 않는다)
import { useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { IconNext, type AxIconType } from "./icons/AxIcons";
import { stationAt, STATION_LABEL, type StationState } from "../lib/course";
import { named } from "../lib/text";
import type { MarkShape } from "./Glyphs";
import { Soft, Word, type WordTone } from "./ui";

export interface CourseStop {
  key: string; label: string; state: StationState;
  /** 상태를 부르는 말. 비우면 STATION_LABEL */ word?: string;
  /** 점 아래 작은 글. 살펴야 할 상태면 상태 말이 대신 나온다 */ sub?: string;
  /** sub 를 소리로 읽을 때의 말. sub 로 시작한다(「12/24」 → 「12/24 마감」) */ subSay?: string;
  /** 눈금판의 값(Fact) */ facts?: ReactNode;
  /** 화면 낭독기가 이름 뒤에 이어 읽는 말 */ say?: (string | false | null | undefined)[];
}
/** 경로의 끝. run 이 없으면 눈금판만 보여 준다 */
export interface CourseGoal { icon: AxIconType; title: string; sub: string; act?: string; run?: () => void }
export interface CourseNext { label: string; go: () => void; primary?: boolean; name?: string }

/** 사람이 살펴야 할 상태만 색을 쓴다(뜻은 homeSignals.PROJ_STATUS 와 같다) */
const ALERT: Partial<Record<StationState, [WordTone, MarkShape]>> = { wait: ["danger", "stop"], bad: ["danger", "stop"], fix: ["warn", "warn"] };
const State = ({ s, mark = false }: { s: CourseStop; mark?: boolean }) => {
  const a = ALERT[s.state], word = s.word ?? STATION_LABEL[s.state];
  return a ? <Word tone={a[0]} shape={mark ? a[1] : undefined}>{word}</Word> : <>{word}</>;
};
/** 단추 이름: 「드라이버 회로 설계 12/24 마감, 3단계, 진행 중, 담당 이수민」 */
const stopName = (s: CourseStop, i: number) => {
  const word = s.word ?? STATION_LABEL[s.state], alert = !!ALERT[s.state], sub = s.subSay ?? s.sub;
  return named([s.label, alert ? word : sub].filter(Boolean).join(" "), `${i + 1}단계`, alert ? sub : word, ...(s.say ?? []));
};

/** 눈금판의 값 한 칸. 비어 있는 값은 무엇이 빠졌는지 적는다 */
export const Fact = ({ name, wide = false, children }: { name: string; wide?: boolean; children: ReactNode }) => (
  <div className={wide ? "min-w-0 flex-1" : "shrink-0"}><dt>{name}</dt><dd>{children}</dd></div>
);

export default function CourseView({ kind, gps = kind, label, stops, at, goal, end, mobile = false, disabled = false, next, onStop }: {
  /** 경로의 종류. 바뀌면 레일을 새로 그린다(광점이 엉뚱한 길을 지나가지 않게) */ kind: string; gps?: string; label: string;
  stops: CourseStop[]; /** 광점이 놓인 단계(0부터). 모두 끝났으면 단계 수와 같다 */ at: number; goal?: CourseGoal | null;
  /** 경로의 끝을 읽는 눈금판 */ end: { title: string; state?: ReactNode; facts?: ReactNode };
  mobile?: boolean; disabled?: boolean; next?: CourseNext | null | false; onStop: (index: number) => void;
}) {
  const [probe, setProbe] = useState<number | null>(null);
  const drag = useRef(false);
  const n = stops.length;
  const cols = n + (goal ? (mobile ? 0.6 : 1.3) : 0);
  const shown = probe ?? at;
  const button = (b: CourseNext) => (
    <button type="button" className={`${b.primary ? "btn-primary" : "btn-ghost"} course-next`} aria-label={b.name} disabled={disabled} onClick={b.go}>{b.label}<IconNext className="h-4 w-4" /></button>
  );
  const nextBtn = mobile && probe !== null && probe !== at
    ? probe < n ? button({ label: "이 단계 열기", go: () => onStop(probe) }) : goal?.run && button({ label: goal.act ?? goal.title, go: goal.run })
    : next && button(next);

  const slide = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === "mouse" || !drag.current) return;
    const b = e.currentTarget.getBoundingClientRect();
    const i = stationAt(e.clientX - b.left, b.width, cols, goal ? n + 1 : n);
    if (i !== shown) { setProbe(i); try { navigator.vibrate?.(5); } catch { /* 지원하지 않는 기기 */ } }
  };
  const drop = () => { drag.current = false; };
  const hold = (i: number) => ({
    onPointerEnter: (e: PointerEvent) => { if (e.pointerType === "mouse") setProbe(i); },
    onFocus: (e: { currentTarget: HTMLElement }) => { if (e.currentTarget.matches(":focus-visible")) setProbe(i); },
    onBlur: () => { if (!mobile) setProbe(null); },
  });

  return (
    <section className="course" data-stage-line data-gps={gps} data-compact={mobile || undefined} data-goal={!!goal || undefined} data-done={at === n || undefined} aria-label={label}
      style={{ "--cols": cols, "--span": goal ? n : Math.max(1, n - 1), "--at": Math.min(at, goal ? n : n - 1) } as CSSProperties}>
      <div className="course-read">
        <div className="course-stack">
          {stops.map((s, i) => (
            <div key={s.key} className="course-panel" data-on={i === shown} aria-hidden={i !== shown || undefined}>
              <p className="course-count"><b className="num">{i + 1}</b><span className="num"> / {n}</span></p>
              <div className="course-name"><p className="course-title">{s.label}</p><p className="course-state"><State s={s} mark /></p></div>
              <dl className="course-facts">{s.facts}</dl>
            </div>
          ))}
          <div className="course-panel" data-on={shown === n} aria-hidden={shown !== n || undefined}>
            <p className="course-count">{at === n ? <><b className="num">{n}</b><span className="num"> / {n}</span></> : goal && <goal.icon size={34} />}</p>
            <div className="course-name"><p className="course-title">{end.title}</p><p className="course-state">{end.state}</p></div>
            {end.facts && <dl className="course-facts">{end.facts}</dl>}
          </div>
        </div>
        {!mobile && nextBtn}
      </div>

      <div key={`${kind}${n}`} className="course-rail" onPointerLeave={(e) => { if (e.pointerType === "mouse") setProbe(null); }}
        onPointerDown={(e) => { drag.current = e.pointerType !== "mouse"; }} onPointerMove={slide} onPointerUp={drop} onPointerCancel={drop}>
        <span className="course-line" aria-hidden />
        <span className="course-line course-beam" aria-hidden />
        <ol className="course-stops">
          {stops.map((s, i) => (
            <li key={s.key} data-state={s.state} data-here={i === at || undefined}>
              <button type="button" aria-current={i === at ? "step" : undefined} data-probe={probe === i || undefined} {...hold(i)}
                aria-label={stopName(s, i)}
                onClick={() => (mobile ? setProbe(i === at ? null : i) : onStop(i))}>
                <span className="course-dot" aria-hidden />
                <span className="course-label"><Soft>{s.label}</Soft></span>{" "}
                <span className="course-sub">{ALERT[s.state] ? <State s={s} /> : s.sub && <span className="num">{s.sub}</span>}</span>
              </button>
            </li>
          ))}
          {goal && (
            <li className="course-goal" data-here={at === n || undefined}>
              <button type="button" data-probe={probe === n || undefined} aria-label={named(`${goal.title} ${goal.sub}`, goal.act !== goal.title && goal.act)} disabled={disabled} {...hold(n)}
                onClick={() => (mobile || !goal.run ? setProbe(n) : goal.run())}>
                <span className="course-dot" aria-hidden><goal.icon size={18} /></span>
                <span className="course-label">{goal.title}</span>{" "}<span className="course-sub">{goal.sub}</span>
              </button>
            </li>
          )}
        </ol>
        {at < n && <span className="course-light" data-state={stops[at].state} aria-hidden />}
        {probe !== null && <span className="course-probe" style={{ "--probe": probe } as CSSProperties} aria-hidden />}
      </div>
      {mobile && nextBtn}
    </section>
  );
}
