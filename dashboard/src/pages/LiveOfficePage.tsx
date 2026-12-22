// Platform 3.5.0 「라이브 오피스」 — 사이드바 아래 「AX 코어 엔진」 표시를 누르면 오는 곳.
//  ┌ 지금 일하는 AI: 과제별 엔진 단계(담당 에이전트 · 현재 작업)와 내 PC AI 단계, [흐름도 보기] → 그 과제의 흐름도 탭
//  └ 에이전트 라이브 오피스(현황 홈 「팀 전체 현황」과 같은 장면)
import { IconFlow, IconNext } from "../components/icons/AxIcons";
import type { ExecEvent, Project } from "../api/client";
import LiveOffice from "../components/LiveOffice";
import { EngineGlyph, PersonalGlyph } from "../components/AiSignals";
import { PROVIDER_NAME, useAiActivity, type PersonalAct } from "../lib/aiActivity";
import { requestProjectTab } from "../lib/copilotBus";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const PERSONAL_STATE: Record<string, string> = {
  queued: "켜진 내 PC를 기다리는 중", approval: "PC 승인 대기", running: "작성 중", done: "완료", failed: "실패", team: "팀 엔진으로 넘김",
};

function personalText(p: PersonalAct): string {
  const who = PROVIDER_NAME[p.provider] || "내 AI";
  return `${who}${p.pc ? ` · ${p.pc}` : ""} · ${PERSONAL_STATE[p.state] || p.state}`;
}

export default function LiveOfficePage({ execs, projects, tick, onOpen, toast }: {
  execs: ExecEvent[]; projects: Project[]; tick: number; onOpen: (id: string) => void; toast: Toast;
}) {
  const { engine, personal } = useAiActivity();
  const nameOf = (pid: string) => projects.find((p) => p.project_id === pid)?.project_name || "과제";
  const openFlow = (pid: string) => { requestProjectTab(pid, "flow"); onOpen(pid); };
  const live = personal.filter((p) => p.state !== "done");

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-t1">라이브 오피스</h1>
          <p className="mt-1 text-xs text-fg-muted">지금 어떤 AI가 어느 과제의 무슨 단계를 하고 있는지 한곳에서 봅니다.</p>
        </div>
      </header>

      <section className="panel p-4" aria-label="지금 일하는 AI" aria-live="polite">
        <div className="mb-3 text-t5 text-fg-muted">지금 일하는 AI</div>
        {!engine.length && !live.length ? (
          <p className="text-sm text-fg-muted">지금 실행 중인 AI 작업이 없습니다. 과제에 지시를 보내면 여기와 아래 사무실에서 움직임이 보입니다.</p>
        ) : (
          <ul className="grid gap-2 md:grid-cols-2">
            {engine.map((e) => (
              <li key={`e${e.project_id}`} className="ai-run-card flex items-center gap-3 rounded-xl border border-line bg-overlay/[0.02] px-3 py-2.5">
                <EngineGlyph size={26} agentColor={e.color} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-semibold text-fg-strong">{e.name || nameOf(e.project_id)}</div>
                  <div className="truncate text-xs text-fg-muted">
                    AX 코어 엔진{e.agent ? ` · ${e.agent} 담당` : ""}{e.message ? ` · ${e.message}` : ""}
                  </div>
                </div>
                <button className="btn-ghost shrink-0" onClick={() => openFlow(e.project_id)}>
                  <IconFlow size={14} aria-hidden /> 흐름도 보기
                </button>
              </li>
            ))}
            {live.map((p) => (
              <li key={`p${p.job}`} className="ai-run-card flex items-center gap-3 rounded-xl border border-line bg-overlay/[0.02] px-3 py-2.5">
                <PersonalGlyph size={26} state={p.state} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-semibold text-fg-strong">{p.project_id ? nameOf(p.project_id) : "내 AI 작업"}</div>
                  <div className={`truncate text-xs ${p.state === "failed" ? "text-danger" : p.state === "approval" || p.state === "queued" ? "text-warn" : "text-fg-muted"}`}>
                    내 AI · {personalText(p)}
                  </div>
                </div>
                {p.project_id && (
                  <button className="btn-ghost shrink-0" onClick={() => openFlow(p.project_id)}>
                    과제 열기 <IconNext size={14} aria-hidden />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="panel overflow-hidden">
        <LiveOffice execs={execs} projects={projects} tick={tick} onOpen={onOpen} toast={toast} />
      </div>
    </div>
  );
}
