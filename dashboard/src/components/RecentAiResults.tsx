// Platform 1.24.0 모바일 「최근 AI 결과」
//  - 화면이 꺼져 있던 동안 끝난 결과도 다시 볼 수 있게 서버 보관 목록(/api/me/recent-results)과 실시간 결과 이벤트를 합친다
//  - 카드: 과제명 · 상태(완료 · 확인 필요 · 실패) · 첫 줄 요약 · 경과 시간. 누르면 전문을 바텀 시트로 본다
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import { api, fmtAgo, type BusEvent, type Project, type RecentResult } from "../api/client";
import { mergeResults, resultHeadline, resultTone, RECENT_RESULTS_MAX } from "../lib/mobileToday";
import type { MarkShape } from "./Glyphs";
import MobileBottomSheet from "./MobileBottomSheet";
import { ProjectTag } from "./ProjectThumb";
import { Word, clean, type WordTone } from "./ui";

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
  const [stored, setStored] = useState<RecentResult[]>([]);
  const [all, setAll] = useState(false);
  const [sel, setSel] = useState<RecentResult | null>(null);

  const load = useCallback(() => { api.recentResults(RECENT_RESULTS_MAX).then((r) => setStored(r.items ?? [])).catch(() => undefined); }, []);
  useEffect(() => { load(); }, [load]);

  const live = useMemo(() => progress.filter((e) => e.type === "result").map(eventToResult), [progress]);
  const items = useMemo(() => mergeResults(stored, live), [stored, live]);
  const shown = all ? items : items.slice(0, limit);
  const nameOf = (pid: string) => projects.find((p) => p.project_id === pid)?.project_name || (pid ? "과제" : "공통");

  return (
    <section data-flip="sec:results" aria-labelledby="mh-results">
      <div className="m-head"><h2 id="mh-results">최근 AI 결과</h2>{items.length > 0 && <span className="sec-n num">{items.length}건</span>}</div>
      <div className="m-list">
        {items.length === 0 && <p className="m-empty">아직 끝난 AI 작업이 없습니다. 지시를 보내면 결과가 여기에 모입니다.</p>}
        {shown.map((r, i) => {
          const t = resultTone(r.kind);
          const [tone, shape] = WORD[t.tone];
          return (
            <button key={`${r.run_id || r.created_at}-${i}`} type="button" onClick={() => setSel(r)} className="m-hit press-card">
              <span className="m-body">
                <span className="flex items-start gap-2.5">
                  <span className="line-clamp-2 min-w-0 flex-1 break-keep text-t4 font-semibold text-fg-strong">{clean(resultHeadline(r))}</span>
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
        title={sel ? clean(resultHeadline(sel)) : "AI 결과"}
        kicker={sel ? `${nameOf(sel.project_id)} · ${resultTone(sel.kind).label} · ${fmtAgo(sel.created_at)}` : undefined}>
        {sel && (
          <div className="space-y-3 px-4 py-4">
            <div className="whitespace-pre-wrap break-keep text-sm leading-relaxed text-fg">
              {clean(sel.text || sel.message) || "본문이 없습니다."}
            </div>
            {sel.truncated && <p className="text-meta text-fg-subtle">본문이 길어 앞부분만 보입니다. 전체는 과제 화면에서 확인하세요.</p>}
            {sel.files.length > 0 && (
              <ul className="space-y-1 text-xs text-fg-muted">
                {sel.files.map((f) => <li key={f} className="truncate">· {f}</li>)}
              </ul>
            )}
            {sel.project_id && (
              <button type="button" className="btn-primary w-full justify-center rounded-xl"
                onClick={() => { const pid = sel.project_id; setSel(null); onOpen(pid); }}>
                과제 열기
              </button>
            )}
            <div className="pb-safe" />
          </div>
        )}
      </MobileBottomSheet>
    </section>
  );
}
