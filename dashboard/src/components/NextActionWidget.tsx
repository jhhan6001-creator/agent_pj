// Engine 2.8 / Platform 1.19 · AI 다음 작업 제안 위젯 (홈 카드 모드 + 과제 상세 1줄 컨텍스트 바)
//  - DB 사실 기반 트리거 + 개인별 업무 성향 가중치 + [실행]/[무시] 피드백 학습 루프
//  - 제안이 없으면 아예 숨겨 화면을 방해하지 않는다.
import { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";
import { IconMail, IconNext } from "./icons/AxIcons";
import { OpticalAperture } from "./fx";
import { api, type NextActionItem, type NextActionOutcome } from "../api/client";
import MailDraftModal, { type MailDraftInit } from "./MailDraftModal";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

export default function NextActionWidget({
  tick,
  toast,
  onOpenProject,
  onRefresh,
  projectId = "",
  compact = false,
}: {
  tick: number;
  toast: Toast;
  onOpenProject: (id: string) => void;
  onRefresh?: () => void;
  /** 지정하면 해당 과제 전용 1줄 컨텍스트 제안 바로 동작 */
  projectId?: string;
  compact?: boolean;
}) {
  const [items, setItems] = useState<NextActionItem[]>([]);
  const [busyKey, setBusyKey] = useState("");
  const [mailInit, setMailInit] = useState<MailDraftInit | null>(null);

  const load = useCallback(() => {
    api.nextActions(projectId, projectId ? 2 : 4)
      .then((res) => setItems(res.items || []))
      .catch(() => undefined);
  }, [projectId]);

  useEffect(() => { load(); }, [load, tick]);

  const dismiss = async (item: NextActionItem) => {
    setItems((prev) => prev.filter((x) => x.key !== item.key));
    try {
      await api.nextActionFeedback({
        suggestion_key: item.key,
        suggestion_type: item.type,
        outcome: "dismissed",
        project_id: item.project_id,
      });
    } catch {
      // ignore
    }
  };

  // 4.3.0: 「열기」와 「실행 완료」를 나눈다. 실행 완료는 실제 작업이 끝난 뒤에만, 실패는 따로 기록한다
  const feedback = (item: NextActionItem, outcome: NextActionOutcome) => {
    void api.nextActionFeedback({
      suggestion_key: item.key,
      suggestion_type: item.type,
      outcome,
      project_id: item.project_id,
    }).catch(() => undefined);
  };

  const execute = async (item: NextActionItem) => {
    setBusyKey(item.key);
    const runs = item.action_kind === "run_command" || item.action_kind === "synthesize_urgent";
    try {
      feedback(item, "opened");

      if (item.action_kind === "open_mail_draft") {
        setMailInit({
          context_type: item.payload.context_type,
          context_id: item.payload.context_id,
          instruction: item.payload.instruction,
        });
      } else if (item.action_kind === "synthesize_urgent") {
        const tid = item.payload.task_id;
        if (tid) {
          await api.synthesizeUrgentTask(tid);
          feedback(item, "executed");
          toast("#긴급업무 1페이지 취합 요약을 생성했습니다.", "ok");
          onRefresh?.();
          load();
        }
      } else if (item.action_kind === "run_command") {
        const pid = item.payload.project_id || item.project_id;
        const prompt = item.payload.prompt;
        if (pid && prompt) {
          await api.command(pid, prompt);
          feedback(item, "executed");
          toast("제안된 AI 보완 작업을 바로 실행했습니다.", "ok");
          onRefresh?.();
          onOpenProject(pid);
        }
      } else if (item.action_kind === "open_project") {
        const pid = item.payload.project_id || item.project_id;
        if (pid) onOpenProject(pid);
      }
    } catch (e: any) {
      if (runs) feedback(item, "failed");
      toast(e.message, "err");
    } finally {
      setBusyKey("");
    }
  };

  // 과제 상세 1줄 컨텍스트 제안 바
  if (projectId) {
    const top = items[0];
    return (
      <>
        {top && (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-accent-line/35 bg-accent-softer px-3.5 py-2 text-xs">
            <OpticalAperture size={15} state={busyKey === top.key ? "thinking" : "idle"} className="text-accent" />
            <span className="font-semibold text-accent">다음 제안</span>
            <span className="min-w-0 flex-1 break-keep text-fg">{top.title} — <span className="text-fg-muted">{top.reason}</span></span>
            <button
              type="button"
              disabled={busyKey === top.key}
              onClick={() => execute(top)}
              className="inline-flex items-center gap-1 rounded-lg bg-accent-solid px-2.5 py-1 text-xs font-bold text-fg-on-accent hover:bg-accent-solid-hover"
            >
              <span>{busyKey === top.key ? "실행 중…" : top.cta_label}</span>
              <IconNext className="h-3 w-3" />
            </button>
            <button type="button" onClick={() => dismiss(top)} aria-label="제안 닫기" className="rounded-md p-1 text-fg-muted hover:text-fg-strong">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
        <MailDraftModal open={!!mailInit} init={mailInit} onClose={() => setMailInit(null)} toast={toast} />
      </>
    );
  }

  return (
    <>
      <section className={compact
        ? "rounded-2xl border border-accent-line/25 bg-surface p-4 space-y-3"
        : "panel overflow-hidden border-accent-line/25"} aria-labelledby="next-act-h">
        <div className={compact ? "flex items-center justify-between gap-2" : "sec-h flex-wrap gap-2"}>
          <div className="flex items-center gap-2">
            <OpticalAperture size={17} state={busyKey ? "thinking" : "idle"} className="text-accent" />
            <h2 id="next-act-h" className={compact ? "text-sm font-bold text-fg-strong" : "t-section"}>
              AI 다음 작업 제안
            </h2>
            <span className="text-xs font-normal text-fg-muted">실제 데이터 기반 · 클릭 학습</span>
          </div>
          <button
            type="button"
            onClick={() => setMailInit({ context_type: "general", instruction: "" })}
            className="inline-flex min-h-[32px] items-center gap-1.5 rounded-xl border border-line bg-overlay/[0.04] px-3 py-1 text-xs font-semibold text-fg hover:border-accent-line/50 hover:text-accent"
          >
            <IconMail className="h-3.5 w-3.5 text-accent" />
            <span>회사 메일 초안</span>
          </button>
        </div>

        {items.length === 0 ? (
          <div className={compact ? "text-xs text-fg-muted" : "px-5 py-4 text-xs text-fg-muted"}>
            지금 바로 처리할 신규 제안이 없습니다. 새 Slack 자료나 `#긴급업무`·병목 변화가 생기면 자동으로 제안합니다.
          </div>
        ) : (
          <div className={compact ? "space-y-2.5" : "grid gap-3 p-4 md:grid-cols-2"}>
            {items.map((item) => (
              <div
                key={item.key}
                className="flex flex-col justify-between gap-2.5 rounded-xl border border-line bg-canvas/90 p-3.5 transition-colors hover:border-accent-line/35"
              >
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded-md bg-brand/15 px-2 py-0.5 text-meta font-semibold text-accent">
                      {item.badge || "추천 액션"}
                    </span>
                    <button
                      type="button"
                      onClick={() => dismiss(item)}
                      aria-label="제안 무시"
                      title="이 제안 닫기 (선호도 학습에 반영)"
                      className="rounded-md p-1 text-fg-subtle hover:bg-overlay/[0.06] hover:text-fg"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <div className="line-clamp-2 break-keep text-sm font-semibold leading-snug text-fg-strong">
                    {item.title}
                  </div>
                  <p className="line-clamp-2 break-keep text-xs leading-relaxed text-fg-muted">{item.reason}</p>
                </div>
                <div className="flex items-center justify-between gap-2 pt-1">
                  <span className="truncate text-meta text-fg-subtle">
                    {item.profile_hint ? `맞춤: ${item.profile_hint}` : ""}
                  </span>
                  <button
                    type="button"
                    disabled={busyKey === item.key}
                    onClick={() => execute(item)}
                    className="inline-flex min-h-[34px] shrink-0 items-center gap-1 rounded-xl bg-accent-solid px-3 text-xs font-bold text-fg-on-accent hover:bg-accent-solid-hover press"
                  >
                    <span>{busyKey === item.key ? "실행 중…" : item.cta_label}</span>
                    <IconNext className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
      <MailDraftModal open={!!mailInit} init={mailInit} onClose={() => setMailInit(null)} toast={toast} />
    </>
  );
}
