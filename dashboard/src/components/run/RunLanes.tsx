// Platform 4.30.0 · 걸린 시간 (ADR 050): 한 실행을 같은 시간축에 놓는다. 무엇이 함께 돌았고 어디서 오래 걸렸는지, 보완을 몇 번 받았는지 한눈에 보인다.
//  채운 막대 = 만드는 시간, 테두리 막대 = 검토받는 시간. 지금 이어지는 막대만 초록이다. 줄을 누르면 빛길의 단계를 누른 것과 같다.
import type { CSSProperties, ReactNode } from "react";
import { fmtClock } from "../../api/client";
import { spanText, tookText } from "../../lib/dates";
import { laneTime, timeTicks, type Lane, type RunStep, type Timing } from "../../lib/runView";
import { named } from "../../lib/text";
import { StatusMark } from "../Glyphs";

const KIND = { work: "작업", check: "검토" };
const pct = (v: number, total: number) => `${total > 0 ? (v / total) * 100 : 0}%`;

/** 한 단계의 막대. 휴대폰 단계 목록도 같은 것을 쓴다 */
export function LaneTrack({ lane, total, start }: { lane?: Lane; total: number; start: string }) {
  const clock = (s: number) => fmtClock(Date.parse(start) + s * 1000);
  return (
    <span className="lane-track" aria-hidden>
      {/* 규칙으로만 본 1 ~ 2초짜리 검토는 막대로 읽히지 않아 그리지 않는다(단계 기록에는 남는다) */}
      {lane?.spans.filter((s) => s.open || s.to - s.from >= 3).map((s) => (
        <i key={s.from} data-kind={s.kind} data-open={s.open || undefined} title={`${KIND[s.kind]} ${tookText(s.to - s.from)} (${clock(s.from)} ~ ${s.open ? "지금" : clock(s.to)})`}
          style={{ "--from": pct(s.from, total), "--wide": pct(s.to - s.from, total) } as CSSProperties} />
      ))}
      {lane?.marks.map((m) => (
        <span key={m.at} className="lane-mark word" data-tone={m.kind === "stop" ? "danger" : "warn"} title={`${m.kind === "stop" ? "멈춤" : "보완 요청"} (${clock(m.at)})`} style={{ "--from": pct(m.at, total) } as CSSProperties}>
          <StatusMark shape={m.kind === "stop" ? "stop" : "warn"} />
        </span>
      ))}
    </span>
  );
}

/** 막대를 글로: 「작업 2분 45초, 검토 1분 12초, 보완 요청 1번」 */
export const laneSay = (lane?: Lane): string => (!lane ? "" : [
  lane.work >= 1 && `작업 ${tookText(lane.work)}`, lane.check >= 1 && `검토 ${tookText(lane.check)}`,
  lane.marks.some((m) => m.kind === "fix") && `보완 요청 ${lane.marks.filter((m) => m.kind === "fix").length}번`, lane.marks.some((m) => m.kind === "stop") && "여기서 멈춤",
].filter(Boolean).join(", "));

export default function RunLanes({ steps, timing, start, sel, onPick, children }: {
  steps: RunStep[]; timing: Timing; start: string; sel: string; onPick: (id: string, from: HTMLElement) => void; /** 막대 아래: 전체 기록 */ children?: ReactNode;
}) {
  const { total, lanes } = timing;
  const rows = steps.filter((s) => s.kind === "agent");
  const all = [...lanes.values()];
  const seen = { live: all.some((l) => l.spans.some((s) => s.open)), fix: all.some((l) => l.marks.some((m) => m.kind === "fix")), stop: all.some((l) => l.marks.some((m) => m.kind === "stop")) };
  return (
    <section className="card" aria-label="단계마다 걸린 시간">
      <div className="sec-h">
        <h2>걸린 시간</h2>
        <div className="sec-acts legend">
          <span><i className="lane-key" data-kind="work" />작업</span><span><i className="lane-key" data-kind="check" />검토</span>
          {seen.live && <span><i className="lane-key" data-kind="work" data-open />지금 하는 일</span>}
          {seen.fix && <span><span className="word" data-tone="warn"><StatusMark shape="warn" /></span>보완 요청</span>}
          {seen.stop && <span><span className="word" data-tone="danger"><StatusMark shape="stop" /></span>멈춤</span>}
        </div>
      </div>
      <div className="lanes">
        <div className="lanes-grid" aria-hidden>{timeTicks(total).map((t) => <i key={t.at} style={{ "--from": pct(t.at, total) } as CSSProperties}><span>{t.text}</span></i>)}</div>
        <ol>
          {rows.map((s) => {
            const lane = lanes.get(s.id), time = laneTime(lane);
            const text = s.reused ? "지난 결과" : time >= 1 ? (s.state.tone === "run" ? spanText : tookText)(time) : s.done ? "1초 안" : s.state.text;
            return (
              <li key={s.id}>
                <button type="button" className="lane" data-lane={s.id} aria-pressed={sel === s.id} aria-label={named(`${s.name} ${text}`, text !== s.state.text && s.state.text, laneSay(lane))} onClick={(e) => onPick(s.id, e.currentTarget)}>
                  <span className="lane-name">{s.name}</span>{" "}
                  <LaneTrack lane={lane} total={total} start={start} />
                  <span className="lane-time num" data-none={time < 1 || undefined}>{text}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>
      {children}
    </section>
  );
}
