// Platform 1.24.0 모바일 「최근 AI 결과」
//  - 화면이 꺼져 있던 동안 끝난 결과도 다시 볼 수 있게 서버 보관 목록(/api/me/recent-results)과 실시간 결과 이벤트를 합친다
//  - 카드: 과제명 · 상태(완료 · 확인 필요 · 실패) · 첫 줄 요약 · 경과 시간. 누르면 전문을 바텀 시트로 본다
import { useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import { api, fmtAgo, type BusEvent, type Project, type RecentResult } from "../api/client";
import useLoad from "../hooks/useLoad";
import { resultLine, resultText } from "../lib/aiActivity";
import { mergeResults, resultTone, RECENT_RESULTS_MAX } from "../lib/mobileToday";
import type { MarkShape } from "./Glyphs";
import { IconFiles } from "./icons/AxIcons";
import { LoadFail } from "./LoadState";
import MobileBottomSheet from "./MobileBottomSheet";
import { SkeletonRows } from "./motion";
import { ProjectTag } from "./ProjectThumb";
import { artOfFiles } from "./fx/fxClips";
import ResultArt from "./fx/ResultArt";
import { Dots, Word, type WordTone } from "./ui";
import { markJobIdSeen } from "../lib/jobsSeen";

/** 작업함(BackgroundJobTray)과 같은 말 · 같은 색: 끝난 것은 조용히, 확인할 것은 청록, 실패는 빨강 */
const WORD: Record<ReturnType<typeof resultTone>["tone"], [WordTone, MarkShape?]> = { ok: ["muted"], wait: ["accent", "ok"], err: ["danger", "stop"] };

/** 실시간 결과 이벤트 → 결과 카드 형식 */
export function eventToResult(e: BusEvent): RecentResult {
  return {
    project_id: e.project_id ?? "", kind: String(e.kind ?? ""), message: String(e.message ?? ""), text: String(e.text ?? ""),
    files: Array.isArray(e.files) ? e.files.map(String) : [], run_id: String(e.run_id ?? ""), created_at: e.created_at || new Date().toISOString(),
  };
}

export default function RecentAiResults({ projects, progress, onOpen, limit = 5 }: {
  projects: Project[]; progress: BusEvent[]; onOpen: (id: string) => void; limit?: number;
}) {
  const { data: stored, lost, load } = useLoad(() => api.recentResults(RECENT_RESULTS_MAX).then((r) => r.items));
  const [all, setAll] = useState(false);
  const [sel, setSel] = useState<RecentResult | null>(null);

  const live = useMemo(() => progress.filter((e) => e.type === "result").map(eventToResult), [progress]);
  const items = useMemo(() => mergeResults(stored ?? [], live), [stored, live]);
  const liveIds = useMemo(() => new Set(live.map((r) => r.run_id || r.created_at)), [live]); // 4.55.0: 이번에 도착한 줄은 위에서 들어온다
  const shown = all ? items : items.slice(0, limit);
  const nameOf = (pid: string) => projects.find((p) => p.project_id === pid)?.project_name || (pid ? "과제" : "공통");

  return (
    <section data-flip="sec:results" aria-labelledby="mh-results">
      <div className="m-head"><h2 id="mh-results">최근 AI 결과</h2>{items.length > 0 && <span className="sec-n num">{items.length}건</span>}</div>
      <div className="m-list">
        {lost && <LoadFail word="지난 결과를 불러오지 못했습니다" retry={load}>{lost}</LoadFail>}
        {items.length === 0 && !lost && (stored ? <p className="m-empty">아직 끝난 AI 작업이 없습니다. 지시를 보내면 결과가 여기에 모입니다.</p> : <SkeletonRows rows={2} cols={[14, 4]} />)}
        {shown.map((r, i) => {
          const t = resultTone(r.kind);
          const [tone, shape] = WORD[t.tone];
          const art = t.tone === "ok" ? artOfFiles(r.files ?? []) : null;
          return (
            <button key={`${r.run_id || r.created_at}-${i}`} type="button" onClick={() => { setSel(r); markJobIdSeen(r.job_id); /* 4.79.0: 전문을 연 것 = 작업함에서도 확인함 */ }} className="m-hit press-card"
              data-arrive={liveIds.has(r.run_id || r.created_at) || undefined}>
              {art && <ResultArt art={art} arrive={liveIds.has(r.run_id || r.created_at) && Date.now() - Date.parse(r.created_at) < 5000} className="fx-row mr-3" />}
              <span className="m-body">
                <span className="flex items-start gap-2.5">
                  <span className="line-clamp-2 min-w-0 flex-1 break-keep text-t4 font-semibold text-fg-strong">{resultLine(r)}</span>
                  <Word tone={tone} shape={shape} className="mt-0.5">{t.label}</Word>
                </span>
                <span className="m-meta"><ProjectTag id={r.project_id} name={nameOf(r.project_id)} /><span className="shrink-0">{fmtAgo(r.created_at)}</span></span>
              </span>
              <span className="m-end"><ChevronRight className="h-4 w-4" aria-hidden /></span>
            </button>
          );
        })}
        {items.length > limit && <button type="button" onClick={() => setAll((v) => !v)} className="m-more">{all ? "접기" : `${items.length - limit}건 더 보기`}</button>}
      </div>

      <MobileBottomSheet open={!!sel} onClose={() => setSel(null)} snap
        title={sel ? resultLine(sel) : "AI 결과"}
        kicker={sel ? <Dots items={[<ProjectTag key="p" id={sel.project_id} name={nameOf(sel.project_id)} />, resultTone(sel.kind).label, fmtAgo(sel.created_at)]} /> : undefined}
        footer={sel?.project_id ? <div className="win-f"><button type="button" className="btn-primary" onClick={() => { const pid = sel.project_id; setSel(null); onOpen(pid); }}>과제 열기</button></div> : undefined}>
        {sel && (
          <div className="space-y-4 px-4 py-4">
            <div className="whitespace-pre-wrap break-keep text-t4 leading-relaxed text-fg">{resultText(sel.text || sel.message) || "본문이 없습니다."}</div>
            {sel.truncated && <p className="part-note">본문이 길어 앞부분만 보입니다. 전체는 과제 화면에 있습니다.</p>}
            {sel.files.length > 0 && <ul className="win-files" aria-label="만든 파일">{sel.files.map((f) => <li key={f}><IconFiles size={18} /><p>{f}</p></li>)}</ul>}
          </div>
        )}
      </MobileBottomSheet>
    </section>
  );
}
