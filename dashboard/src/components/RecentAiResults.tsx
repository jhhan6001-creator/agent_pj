// Platform 1.24.0 모바일 「최근 AI 결과」
//  - 화면이 꺼져 있던 동안 끝난 결과도 다시 볼 수 있게 서버 보관 목록(/api/me/recent-results)과 실시간 결과 이벤트를 합친다
//  - 카드: 과제명 · 상태(완료 · 확인 필요 · 실패) · 첫 줄 요약 · 경과 시간. 누르면 전문을 바텀 시트로 본다
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import { api, fmtAgo, type BusEvent, type Project, type RecentResult } from "../api/client";
import { mergeResults, resultHeadline, resultTone, RECENT_RESULTS_MAX } from "../lib/mobileToday";
import MobileBottomSheet from "./MobileBottomSheet";
import { ProjectTag } from "./ProjectThumb";
import { clean } from "./ui";

const TONE_BADGE = {
  ok: "bg-ok-led/15 text-ok",
  wait: "bg-warn-led/20 text-warn",
  err: "bg-danger-led/20 text-danger",
} as const;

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

  const load = useCallback(() => { api.recentResults(RECENT_RESULTS_MAX).then((r) => setStored(r.items)).catch(() => undefined); }, []);
  useEffect(() => { load(); }, [load]);

  const live = useMemo(() => progress.filter((e) => e.type === "result").map(eventToResult), [progress]);
  const items = useMemo(() => mergeResults(stored, live), [stored, live]);
  const shown = all ? items : items.slice(0, limit);
  const nameOf = (pid: string) => projects.find((p) => p.project_id === pid)?.project_name || (pid ? "과제" : "공통");

  return (
    <section>
      <div className="mb-2.5 flex items-center justify-between px-1">
        <h2 className="text-t5 font-bold text-fg">최근 AI 결과</h2>
        <span className="mono rounded-full bg-overlay/[0.06] px-2 py-0.5 text-meta text-fg-muted">{items.length}</span>
      </div>
      {items.length === 0 ? (
        <div className="rounded-2xl border border-line bg-surface px-4 py-4 text-sm text-fg-muted">
          아직 끝난 AI 작업이 없습니다. 지시를 보내면 결과가 여기에 모입니다.
        </div>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-line bg-surface">
          {shown.map((r, i) => {
            const t = resultTone(r.kind);
            return (
              <button key={`${r.run_id || r.created_at}-${i}`} type="button" onClick={() => setSel(r)}
                className="flex min-h-[56px] w-full items-center gap-3 border-b border-line px-4 py-2.5 text-left last:border-b-0 active:bg-overlay/[0.04]">
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-2 text-meta text-fg-muted">
                    <span className={`shrink-0 rounded-full px-2 py-0.5 font-semibold ${TONE_BADGE[t.tone]}`}>{t.label}</span>
                    <ProjectTag id={r.project_id} name={nameOf(r.project_id)} />
                    <span className="ml-auto shrink-0">{fmtAgo(r.created_at)}</span>
                  </span>
                  <span className="mt-1 line-clamp-2 break-keep text-sm text-fg-strong">{clean(resultHeadline(r))}</span>
                </span>
                <ChevronRight className="h-4 w-4 shrink-0 text-fg-subtle" />
              </button>
            );
          })}
          {items.length > limit && (
            <button type="button" onClick={() => setAll((v) => !v)}
              className="min-h-[44px] w-full border-t border-line text-xs font-semibold text-accent active:bg-overlay/[0.04]">
              {all ? "접기" : `${items.length - limit}건 더 보기`}
            </button>
          )}
        </div>
      )}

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
