// Platform 4.30.0 · 「최근 AI 작업」 한 줄 (ADR 050): 무엇을 시켰고 어떻게 끝났는지만 적는다.
//  탈이 났거나 사람이 이어 갈 일(children)이 있을 때만 판으로 떠오른다. 휴대폰은 한 줄 전체가 단추이고 자세한 내용은 시트에서 본다.
import type { ReactNode } from "react";
import { fmtAgo, type Flow } from "../api/client";
import type { MarkShape } from "./Glyphs";
import FxArt from "./fx/FxArt";
import { IconNext } from "./icons/AxIcons";
import { Dots, Word, type WordTone } from "./ui";

/** 색과 표시는 다른 화면과 뜻이 같다: 빨강 ■ 사람이 풀 때까지 멈춤, 호박 ▲ 확인이 필요함, 초록 ◆ 지금 실행 중. 끝난 일은 표시가 없다 */
interface RunState { label: string; tone: WordTone; shape?: MarkShape }
const STOPPED: Record<string, string> = { gate: "승인 대기", clarify: "답변 대기", error: "실패", failed: "실패", blocked: "차단" };
const ENDED: Record<string, string> = { completed: "완료", direct: "답변 완료", interrupted: "중단", cancelled: "취소" };

/** 마지막 실행의 이름과 표시 (순수 함수) */
export function lastRunState(status: string | undefined, busy: boolean): RunState {
  if (!status) return { label: "첫 실행 전", tone: "muted" };
  if (status === "running") return busy ? { label: "진행 중", tone: "run", shape: "run" } : { label: "실행 상태 확인 필요", tone: "warn", shape: "warn" };
  return STOPPED[status] ? { label: STOPPED[status], tone: "danger", shape: "stop" } : { label: ENDED[status] ?? "기록 확인", tone: "muted" };
}

export function LastRunText({ flow, empty = "" }: { flow: Flow; empty?: string }) {
  if (!flow.last_run_status) return empty ? <span className="last-run-what" data-none title={empty}>{empty}</span> : null;
  const what = flow.last_intent || (flow.health?.damaged ? "이전 지시를 읽을 수 없습니다" : "AI 작업");
  return <span className="last-run-what" title={what}>{what}</span>;
}

export default function LastRunStrip({ flow, busy, compact = false, track, note, onHistory, onSteps, children }: {
  flow: Flow; busy: boolean; compact?: boolean; track?: ReactNode; note?: string; onHistory: () => void; onSteps: () => void; children?: ReactNode;
}) {
  const st = lastRunState(flow.last_run_status, busy), retry = !!flow.health?.can_retry;
  const state = <Word tone={st.tone} shape={st.shape}>{st.label}</Word>;
  const gate = flow.last_run_status === "gate" && <FxArt name="gate" className="fx-gate" />; // 4.59.0: 사람의 승인을 기다리는 문. 승인하면 실행 카드에서 열린다(AiWorking)
  const ago = flow.last_activity && <span className="last-run-ago">{fmtAgo(flow.last_activity)}</span>;
  return (
    <section aria-label="최근 AI 작업" className={children ? "card last-run" : "last-run"}>
      {compact ? (
        <button type="button" onClick={onSteps} className="last-run-row">
          {gate}<span className="last-run-name">최근 AI 작업</span>{state}{ago}<span className="last-run-open">단계 보기<IconNext className="h-4 w-4" /></span>
        </button>
      ) : (
        <div className="last-run-row">
          {gate}<h2 className="last-run-name">최근 AI 작업</h2>{state}<LastRunText flow={flow} empty={note} />{ago}
          {track && <div className="last-run-track"><span>AI 산출물 단계</span>{track}</div>}
          <button type="button" className={retry ? "btn-ghost" : "btn-quiet"} onClick={onHistory}>{retry ? "실행 이력 · 재시도" : "실행 이력"}</button>
        </div>
      )}
      {!compact && !children && (flow.recent_done?.length ? (
        <p className="last-run-more"><span>최근 완료</span><Dots items={flow.recent_done.map((r) => <span key={r.id}>{r.title} <small>{fmtAgo(r.at)}</small></span>)} /></p>
      ) : flow.last_run_status && note && <p className="last-run-more">{note}</p>)}
      {children && <div className="last-run-body">{children}</div>}
    </section>
  );
}
