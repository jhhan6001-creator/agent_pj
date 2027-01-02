// Platform 4.80.0 · 오른쪽 「내 작업」 (RD-AX 5.0 설계안 v1.2 8장 · 작업 단위 11 · 26장 U04 · U05, ADR 080)
//  · 코파일럿과 같은 오른쪽 자리의 두 번째 갈래다. 어느 화면에서든 같은 작업 목록을 본다(lib/bgJobs · 서버 /api/me/jobs)
//  · 묶음: 내 답 필요(검토 · 답변 · 기준 변경) → 진행 중 → 최근 결과. 범위는 전체 / 이 과제
//  · 패널을 접거나 닫거나 갈래를 바꿔도 작업은 계속된다. 멈추는 것은 「작업 중지」(한 번 더 눌러 확인)뿐이고, 서버가 과제 실행을 실제로 멈춘 뒤에만 「중단」이 된다
//  · 줄을 누르면 결과 · 단계가 있는 자리(과제 탭)로 간다. 결과가 실제로 열렸을 때만 확인 표시가 바뀐다(4.79.0 · U05)
//  · 「범위」는 맡긴 일의 범위 카드다(v1.2 27.4): 맡긴 자리 · 대상 · 대상 판 · 만들 결과 · 쓸 수 있는 자료와 AI · 검사 기준 · 한도 · 멈추는 조건
import { useEffect, useState, type ReactNode } from "react";
import { api, fmtAgo, type BackgroundJob } from "../api/client";
import { useArmed } from "../hooks/useArmed";
import { resultLine } from "../lib/aiActivity";
import { JOB_KIND_LABEL, justArrived, setBgJob, useBgJobs } from "../lib/bgJobs";
import { jobCheck } from "../lib/jobsSeen";
import { groupMyWork, jobWord, scopeRows, type WorkRange } from "../lib/myWork";
import { knit, named } from "../lib/text";
import { taskIcon } from "../lib/workIcons";
import { KindMark } from "./AgentMark";
import { openJob } from "./BackgroundJobTray";
import { artOfKind } from "./fx/fxClips";
import ResultArt from "./fx/ResultArt";
import MiniOffice from "./MiniOffice";
import { Fold } from "./motion";
import { SegChoice } from "./SegTabs";
import { Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const RANGE_KEY = "rdax.workRange";

/** 줄을 눌렀을 때 하는 일(8.2 표의 첫 버튼) */
export function firstAction(j: BackgroundJob): string {
  const c = jobCheck(j);
  if (c === "running") return "단계 보기";
  if (c === "basis_changed") return "변경 보기";
  if (c === "needs_review") return j.result_kind === "clarify" ? "답하기" : "검토하기";
  if (c === "failed") return j.result_kind === "cancelled" ? "기록 보기" : "원인 보기";
  return "결과 열기";
}

export default function MyWorkPanel({ projectId, nameOf, onOpen, onOffice, sceneShown, mobile, toast, afterOpen, bounded = false }: {
  projectId: string; nameOf: (pid: string) => string; onOpen: (pid: string) => void; onOffice: () => void;
  sceneShown: boolean; mobile: boolean; toast: Toast; /** 서랍 · 시트처럼 본문을 덮는 모양이면 연 뒤에 닫는다 */ afterOpen?: () => void;
  /** 떠 있는 작은 카드: 높이를 제한하고 안에서 넘긴다 */ bounded?: boolean;
}) {
  const jobs = useBgJobs();
  const [range, setRange] = useState<WorkRange>(() => { try { return sessionStorage.getItem(RANGE_KEY) === "project" ? "project" : "all"; } catch { return "all"; } });
  useEffect(() => { try { sessionStorage.setItem(RANGE_KEY, range); } catch { /* ignore */ } }, [range]);
  const here = range === "project" && projectId ? "project" : "all";
  const g = groupMyWork(jobs, here, projectId, 30);
  const [allRecent, setAllRecent] = useState(false);
  const [scopeOf, setScopeOf] = useState("");
  const [busy, setBusy] = useState("");
  const { armed, twice } = useArmed<string>();

  const open = (j: BackgroundJob) => { openJob(j, onOpen); afterOpen?.(); };
  const stop = async (j: BackgroundJob) => {
    setBusy(j.job_id);
    try {
      const out = await api.stopMyJob(j.job_id);
      if (out.job) setBgJob(out.job);
      toast(out.stopped ? `작업을 멈췄습니다: ${j.title}` : "이미 끝난 작업입니다.", out.stopped ? "ok" : "info");
    } catch (e: any) {
      toast(e?.message || "작업을 멈추지 못했습니다.", "err");
    } finally { setBusy(""); }
  };

  const row = (j: BackgroundJob) => {
    const w = jobWord(j);
    const c = jobCheck(j);
    const act = firstAction(j);
    const sub = [JOB_KIND_LABEL[j.kind] ?? "AI 작업", here === "all" && j.project_id && nameOf(j.project_id),
      c === "running" ? `${fmtAgo(j.started_at)} 시작` : `${fmtAgo(j.finished_at)} ${j.status === "done" ? "완료" : "멈춤"}`,
      c === "basis_changed" && j.stale_steps?.length ? `다시 볼 단계 ${j.stale_steps.join(", ")}` : c !== "running" && j.message && resultLine(j)]
      .filter(Boolean).join(" · ");
    const canStop = c === "running" && !!j.project_id;
    return (
      <li key={j.job_id} className="relative" data-work-row={c}>
        <div className="flex items-start gap-2.5 px-4 py-2.5">
          {j.status === "done" ? <ResultArt art={artOfKind(j.kind)} arrive={justArrived(j.job_id)} className="fx-row" />
            : <span className="fx-row"><KindMark icon={taskIcon(j.kind)} size={32} lit={c === "running" ? "run" : false} /></span>}
          <span className="min-w-0 flex-1">
            <button type="button" disabled={!j.project_id} onClick={() => open(j)} aria-label={named(j.title, j.project_id && act)}
              className="block w-full text-left disabled:cursor-default">
              <span className="line-clamp-2 break-keep text-t4 font-semibold text-fg-strong hover:underline">{j.title}</span>
              <span className="line-clamp-2 break-keep text-t5 text-fg-muted">{knit(sub)}</span>
            </button>
            <span className="mt-1 flex flex-wrap items-center gap-1.5">
              <Word tone={w.tone} shape={w.shape}>{w.text}</Word>
              {j.project_id && <button type="button" className="btn-quiet" onClick={() => open(j)}>{act}</button>}
              <button type="button" className="btn-quiet" aria-expanded={scopeOf === j.job_id} aria-controls={`scope-${j.job_id}`}
                onClick={() => setScopeOf((v) => (v === j.job_id ? "" : j.job_id))}>범위</button>
              {canStop && (
                <button type="button" disabled={busy === j.job_id} onClick={twice(j.job_id, () => stop(j))}
                  className={`btn-quiet ${armed === j.job_id ? "is-armed" : ""}`}
                  aria-label={armed === j.job_id ? "한 번 더 누르면 작업을 멈춥니다" : named("작업 중지", j.title)}>
                  {busy === j.job_id ? "멈추는 중" : armed === j.job_id ? "한 번 더 누르면 멈춤" : "작업 중지"}</button>
              )}
            </span>
          </span>
        </div>
        <Fold open={scopeOf === j.job_id} id={`scope-${j.job_id}`} lazy>
          <dl className="mx-4 mb-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 rounded-lg border border-line px-3 py-2 text-t5" data-scope-card>
            <dt className="text-fg-muted">요청한 사람</dt><dd className="text-fg-strong">나</dd>
            {scopeRows(j).map((r) => (
              <div key={r.key} className="contents">
                <dt className="text-fg-muted">{r.label}</dt>
                <dd className={`break-keep ${r.missing ? "text-fg-muted" : "text-fg-strong"}`}>{knit(r.value)}</dd>
              </div>
            ))}
            {j.supplement_used && <><dt className="text-fg-muted">보완 확인</dt><dd className="text-fg-strong">같은 범위에서 한 번 더 확인함</dd></>}
          </dl>
        </Fold>
        {c === "running" && <div className="light-sweep mx-4 mb-1" data-source={j.source === "personal" ? "personal" : "engine"} data-state="run" aria-hidden />}
      </li>
    );
  };

  const recent = allRecent ? g.recent : g.recent.slice(0, 5);
  const section = (title: string, list: BackgroundJob[], n: number, tail?: ReactNode) => list.length > 0 && (
    <section aria-label={`${title} ${n}건`}>
      <h3 className="flex items-center gap-2 px-4 pb-1 pt-3 text-t5 font-semibold text-fg-muted">{title}<span className="num">{n}</span>{tail}</h3>
      <ul className="divide-y divide-line">{list.map(row)}</ul>
    </section>
  );

  return (
    <div className={`flex min-h-0 flex-1 flex-col ${bounded ? "max-h-[60dvh]" : ""}`} data-my-work>
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2">
        <SegChoice label="보는 범위" size="sm" value={here} onChange={setRange}
          items={[{ id: "all", label: "전체" }, { id: "project", label: "이 과제", disabled: !projectId, title: projectId ? nameOf(projectId) : "과제 화면에서 고를 수 있습니다" }]} />
        <span className="ml-auto text-t5 text-fg-muted" role="status">
          {[g.counts.needMe && `내 답 필요 ${g.counts.needMe}`, g.counts.running && `진행 중 ${g.counts.running}`, g.counts.unread && `새 결과 ${g.counts.unread}`].filter(Boolean).join(" · ") || (g.counts.total ? "새로 볼 것 없음" : "")}
        </span>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto" aria-live="polite">
        {g.counts.total === 0 ? (
          <p className="px-4 py-5 text-sm text-fg-muted">{here === "project" ? "이 과제에 맡긴 AI 작업이 없습니다." : "맡긴 AI 작업이 없습니다. 코파일럿이나 과제 지시로 맡기면 여기에 모이고, 화면을 옮기거나 패널을 닫아도 계속됩니다."}</p>
        ) : (
          <>
            {section("내 답 필요", g.needMe, g.counts.needMe)}
            {section("진행 중", g.running, g.counts.running)}
            {section("최근 결과", recent, g.recent.length,
              g.recent.length > 5 && <button type="button" className="btn-quiet ml-auto" onClick={() => setAllRecent((v) => !v)}>{allRecent ? "줄여 보기" : "모두 보기"}</button>)}
          </>
        )}
      </div>
      <MiniOffice onOffice={onOffice} nameOf={nameOf} sceneShown={sceneShown} mobile={mobile} />
    </div>
  );
}
