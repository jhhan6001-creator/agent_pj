// Engine 2.7 / Platform 1.18 · `#긴급업무` 경량 업무 분배 · 취합 · Slack ↔ 대시보드 양방향 실시간 패널
//  - Slack `#긴급업무` 채널(또는 `@봇 긴급업무:`)에 올린 지시와 대시보드/모바일에서 등록한 업무를 한곳에서 관리
//  - 담당자별 체크박스 클릭 시 Slack 스레드 카드(`chat.update`)와 대시보드 진행률이 양방향 즉시 동기화
//  - 스레드에 올라온 파일·사진을 자동 취합하고, [취합 요약] 원클릭으로 1페이지 보고 요약을 생성
import { useCallback, useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, CheckSquare, ExternalLink, FileText, Hash, Mail, Paperclip, Plus, Sparkles, Square, Trash2, X } from "lucide-react";
import { api, type UrgentAiRec, type UrgentParsed, type UrgentTask } from "../api/client";
import { askCopilot } from "../lib/copilotBus";
import AiPulseBanner from "./AiPulseBanner";
import MailDraftModal, { type MailDraftInit } from "./MailDraftModal";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

function SourcePill({ source, slackUrl, channelName }: { source: string; slackUrl?: string; channelName?: string }) {
  if (source === "slack" || slackUrl) {
    const badge = (
      <span className="inline-flex items-center gap-1 rounded-full border border-purple-400/35 bg-purple-500/15 px-2 py-0.5 text-meta font-semibold text-purple-200">
        <Hash className="h-3 w-3" />
        <span>Slack {channelName || "#긴급업무"}</span>
        {slackUrl && <ExternalLink className="h-2.5 w-2.5 opacity-80" />}
      </span>
    );
    return slackUrl ? (
      <a href={slackUrl} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} title="Slack 원본 스레드 열기">
        {badge}
      </a>
    ) : badge;
  }
  const label = source === "mobile" ? "모바일 등록" : "웹 대시보드";
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-brand/35 bg-brand/15 px-2 py-0.5 text-meta font-semibold text-brand-ink">
      <span>{label}</span>
    </span>
  );
}

function fmtKst(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16);
  const k = new Date(d.getTime() + 9 * 3600 * 1000);
  return `${k.getUTCMonth() + 1}/${k.getUTCDate()} ${String(k.getUTCHours()).padStart(2, "0")}:${String(k.getUTCMinutes()).padStart(2, "0")}`;
}

export default function UrgentTaskPanel({
  tick,
  toast,
  compact = false,
  onChanged,
}: {
  tick: number;
  toast: Toast;
  compact?: boolean;
  onChanged?: () => void;
}) {
  const [tasks, setTasks] = useState<UrgentTask[]>([]);
  const [channelName, setChannelName] = useState("#긴급업무");
  const [showDone, setShowDone] = useState(false);
  // 1.21: 취합 자료 전체 보기 (기본 3개만 보이면 메일 첨부 대조가 어렵다)
  const [allFiles, setAllFiles] = useState<Record<string, boolean>>({});
  const [creating, setCreating] = useState(false);
  const [rawText, setRawText] = useState("");
  const [parsed, setParsed] = useState<UrgentParsed | null>(null);
  const [busy, setBusy] = useState(false);
  const [newItemText, setNewItemText] = useState<Record<string, string>>({});
  const [newItemWho, setNewItemWho] = useState<Record<string, string>>({});
  const [openSummary, setOpenSummary] = useState<Record<string, boolean>>({});
  const [recsByTask, setRecsByTask] = useState<Record<string, UrgentAiRec[]>>({});
  const [recLoading, setRecLoading] = useState<Record<string, boolean>>({});
  const [hiddenRecs, setHiddenRecs] = useState<Record<string, boolean>>({});
  const [synthLoading, setSynthLoading] = useState<Record<string, boolean>>({});
  const [mailInit, setMailInit] = useState<MailDraftInit | null>(null);

  const loadRecommendations = async (taskId: string) => {
    setRecLoading((m) => ({ ...m, [taskId]: true }));
    try {
      const r = await api.urgentRecommendations(taskId);
      setRecsByTask((m) => ({ ...m, [taskId]: r.items || [] }));
      setHiddenRecs((m) => ({ ...m, [taskId]: false }));
    } catch (e: any) { toast(e.message, "err"); }
    finally { setRecLoading((m) => ({ ...m, [taskId]: false })); }
  };

  const runRec = (rec: UrgentAiRec) => {
    if (rec.kind === "synthesize" && rec.task_id) { void synthesize(rec.task_id); return; }
    if (rec.kind === "mail") {
      setMailInit({ context_type: rec.context_type || "urgent_task", context_id: rec.context_id || "", instruction: rec.instruction || rec.title });
      return;
    }
    if (rec.prompt) askCopilot(rec.prompt);
  };

  const load = useCallback(() => {
    api.urgentTasks(showDone).then((res) => {
      setTasks(res.items);
      if (res.channel_name) setChannelName(res.channel_name);
    }).catch(() => undefined);
  }, [showDone]);

  useEffect(() => { load(); }, [load, tick]);

  const previewParse = async () => {
    if (!rawText.trim()) return;
    try {
      const p = await api.parseUrgentTask(rawText.trim());
      setParsed(p);
    } catch (e: any) {
      toast(e.message, "err");
    }
  };

  const submitCreate = async () => {
    if (!rawText.trim() || busy) return;
    setBusy(true);
    try {
      await api.createUrgentTask({ raw_text: rawText.trim() });
      toast(`#긴급업무를 등록했습니다 (${channelName} 동기화).`, "ok");
      setRawText("");
      setParsed(null);
      setCreating(false);
      load();
      onChanged?.();
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setBusy(false);
    }
  };

  // 목표 상태 지정: 화면에 보인 상태의 반대값을 명시 전송 → 중복 클릭·재전송 시 1회만 반영
  const toggleItem = async (taskId: string, itemId: string, desired: "open" | "done") => {
    try {
      const updated = await api.toggleUrgentItem(taskId, itemId, desired);
      setTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
      onChanged?.();
    } catch (e: any) {
      toast(e.message, "err");
    }
  };

  const addSubItem = async (taskId: string) => {
    const title = (newItemText[taskId] || "").trim();
    const who = (newItemWho[taskId] || "").trim();
    if (!title) return;
    try {
      const updated = await api.addUrgentItem(taskId, { title, assignee_name: who });
      setTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
      setNewItemText((m) => ({ ...m, [taskId]: "" }));
      setNewItemWho((m) => ({ ...m, [taskId]: "" }));
      onChanged?.();
    } catch (e: any) {
      toast(e.message, "err");
    }
  };

  const completeTask = async (task: UrgentTask) => {
    try {
      await api.updateUrgentTask(task.id, { status: "done", complete_all_items: true });
      toast(`'${task.title}' 완료 처리했습니다.`, "ok");
      load();
      onChanged?.();
    } catch (e: any) {
      toast(e.message, "err");
    }
  };

  const synthesize = async (taskId: string) => {
    setSynthLoading((m) => ({ ...m, [taskId]: true }));
    try {
      const updated = await api.synthesizeUrgentTask(taskId);
      setTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
      setOpenSummary((m) => ({ ...m, [taskId]: true }));
      toast("취합 요약을 생성했습니다.", "ok");
    } catch (e: any) {
      toast(e.message, "err");
    } finally {
      setSynthLoading((m) => ({ ...m, [taskId]: false }));
    }
  };

  const removeTask = async (task: UrgentTask) => {
    if (!window.confirm(`'#긴급업무: ${task.title}' 항목을 삭제할까요?`)) return;
    try {
      await api.deleteUrgentTask(task.id);
      toast("삭제했습니다.", "ok");
      load();
      onChanged?.();
    } catch (e: any) {
      toast(e.message, "err");
    }
  };

  return (
    <section className={compact
      ? "rounded-2xl border border-white/[0.09] bg-ink-850 p-4 space-y-3"
      : "panel overflow-hidden"} aria-labelledby="urgent-h">
      {/* 헤더 */}
      <div className={compact ? "flex flex-wrap items-center justify-between gap-2" : "sec-h flex-wrap gap-2"}>
        <div className="flex items-center gap-2">
          <span className="inline-flex h-6 items-center gap-1 rounded-md bg-rose-500/18 px-2 text-xs font-bold text-rose-300 ring-1 ring-rose-500/35">
            <Hash className="h-3.5 w-3.5" />긴급업무
          </span>
          <h2 id="urgent-h" className={compact ? "text-sm font-bold text-zinc-100" : "t-section"}>
            단기 · 긴급 분배 보드
          </h2>
          <span className="mono rounded-full bg-white/[0.06] px-2 py-0.5 text-xs text-zinc-300">
            {tasks.filter((t) => t.status !== "done").length}건
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowDone((v) => !v)}
            className="rounded-lg border border-white/[0.08] px-2.5 py-1 text-xs text-zinc-400 hover:text-zinc-200"
          >
            {showDone ? "진행 중만" : "완료 포함"}
          </button>
          <button
            type="button"
            onClick={() => setCreating((v) => !v)}
            className="inline-flex min-h-[34px] items-center gap-1 rounded-xl bg-brand px-3 py-1 text-xs font-bold text-[#041416] hover:bg-[#1CC2C9] active:scale-95"
          >
            {creating ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
            <span>{creating ? "닫기" : "긴급업무 등록"}</span>
          </button>
        </div>
      </div>

      {/* 등록 폼 (자연어 1줄 지시 → 자동 분배) */}
      {creating && (
        <div className={compact ? "space-y-2.5 rounded-xl border border-brand/35 bg-[#0A0D12] p-3" : "border-b border-line bg-ink-900/80 px-5 py-4 space-y-3"}>
          <div className="text-xs text-zinc-300">
            Slack <code className="text-brand-ink">{channelName}</code> 채널에 적듯이 한 줄로 입력하면 마감일과 담당자별 체크리스트가 자동 분배됩니다.
          </div>
          <textarea
            value={rawText}
            onChange={(e) => { setRawText(e.target.value); setParsed(null); }}
            rows={3}
            placeholder="예: 이번주 금요일까지 선행연구팀 보고회 발표 준비 — @민수 시장자료 정리, @지영 시제품 사진 촬영, @현우 발표 장표 초안"
            className="input min-h-[82px] rounded-xl bg-[#080A0E] p-3 text-[15px] leading-relaxed"
          />
          {parsed && (
            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3 text-xs space-y-1.5">
              <div className="flex flex-wrap items-center gap-2 font-semibold text-zinc-100">
                <span>제목: {parsed.title}</span>
                {parsed.due_date && <span className="mono rounded bg-brand/20 px-1.5 py-0.5 text-brand-ink">마감 {parsed.due_date}</span>}
              </div>
              {parsed.items.length > 0 ? (
                <ul className="space-y-1 text-zinc-300">
                  {parsed.items.map((it, idx) => (
                    <li key={idx}>• {it.title} {it.assignee_name && <span className="text-brand-ink">({it.assignee_name})</span>}</li>
                  ))}
                </ul>
              ) : (
                <div className="text-zinc-400">담당자 구분이 없으면 단일 긴급업무로 등록 후 항목을 추가할 수 있습니다.</div>
              )}
            </div>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-ghost rounded-xl text-xs" disabled={!rawText.trim()} onClick={previewParse}>
              자동 분배 미리보기
            </button>
            <button type="button" className="btn-primary rounded-xl text-xs font-bold" disabled={!rawText.trim() || busy} onClick={submitCreate}>
              {busy ? "등록 중…" : "등록 · Slack 동기화"}
            </button>
          </div>
        </div>
      )}

      {/* 목록 */}
      <div className={compact ? "space-y-3" : "grid gap-3.5 p-4 lg:grid-cols-2"}>
        {tasks.length === 0 ? (
          <div className="col-span-full rounded-xl border border-dashed border-white/[0.08] px-4 py-5 text-center text-xs text-zinc-400">
            진행 중인 <strong className="text-zinc-200">#긴급업무</strong>가 없습니다. Slack <code className="text-zinc-300">{channelName}</code> 채널에 글을 올리거나 우측 상단 <strong>[긴급업무 등록]</strong>으로 빠르게 업무를 분배하세요.
          </div>
        ) : (
          tasks.map((task) => {
            const isDone = task.status === "done";
            return (
              <article
                key={task.id}
                data-hl={task.id}
                className={`rounded-2xl border p-4 space-y-3 transition-colors ${
                  isDone
                    ? "border-white/[0.06] bg-white/[0.02] opacity-75"
                    : task.overdue
                      ? "border-rose-500/40 bg-gradient-to-br from-[#1B1014] to-[#101218]"
                      : "border-white/[0.1] bg-ink-850"
                }`}
              >
                {/* 상단 메타 배지 */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <SourcePill source={task.source} slackUrl={task.slack_url} channelName={channelName} />
                    {task.due_date && (
                      <span className={`mono rounded-full px-2 py-0.5 text-meta font-semibold ${
                        task.overdue ? "bg-rose-500/20 text-rose-300" : "bg-amber-500/15 text-amber-300"
                      }`}>
                        {task.d_label || task.due_date} · {task.due_date.slice(5)}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1">
                    {!isDone && (
                      <button
                        type="button"
                        onClick={() => completeTask(task)}
                        title="전체 완료 처리"
                        className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.04] px-2 py-1 text-meta font-medium text-zinc-300 hover:border-brand/50 hover:text-brand-ink"
                      >
                        <Check className="h-3 w-3" />완료
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => removeTask(task)}
                      aria-label="긴급업무 삭제"
                      className="rounded-lg p-1 text-zinc-500 hover:text-rose-300"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {/* 제목 & 진행률 */}
                <div>
                  <h3 className={`line-clamp-2 break-keep text-[1rem] font-bold leading-snug ${isDone ? "line-through text-zinc-400" : "text-zinc-50"}`}>
                    {task.title}
                  </h3>
                  <div className="mt-2 flex items-center gap-2.5">
                    <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.08]">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-brand to-[#2DD4BF] transition-[width] duration-300"
                        style={{ width: `${task.progress_pct}%` }}
                      />
                    </div>
                    <span className="mono text-xs text-zinc-300">
                      {task.done_count}/{task.total_count} ({task.progress_pct}%)
                    </span>
                  </div>
                </div>

                {/* 담당자별 체크리스트 */}
                {task.items.length > 0 && (
                  <ul className="space-y-1.5">
                    {task.items.map((it) => {
                      const checked = it.status === "done";
                      return (
                        <li key={it.id}>
                          <button
                            type="button"
                            onClick={() => toggleItem(task.id, it.id, checked ? "open" : "done")}
                            className={`flex min-h-[38px] w-full items-center gap-2.5 rounded-xl border px-3 py-1.5 text-left text-xs transition-all active:scale-[0.99] ${
                              checked
                                ? "border-white/[0.05] bg-white/[0.02] text-zinc-500"
                                : "border-white/[0.08] bg-[#0B0D12] text-zinc-200 hover:border-brand/40"
                            }`}
                          >
                            {checked ? (
                              <CheckSquare className="h-4 w-4 shrink-0 text-brand-ink" />
                            ) : (
                              <Square className="h-4 w-4 shrink-0 text-zinc-500" />
                            )}
                            <span className={`min-w-0 flex-1 break-keep ${checked ? "line-through" : ""}`}>
                              {it.title}
                            </span>
                            {it.assignee_name && (
                              <span className="shrink-0 rounded-md bg-white/[0.06] px-2 py-0.5 text-meta font-medium text-zinc-300">
                                {it.assignee_name}
                              </span>
                            )}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}

                {/* 빠른 세부 항목 추가 */}
                {!isDone && (
                  <div className="flex gap-1.5">
                    <input
                      value={newItemWho[task.id] || ""}
                      onChange={(e) => setNewItemWho((m) => ({ ...m, [task.id]: e.target.value }))}
                      placeholder="담당자"
                      className="input h-8 w-20 rounded-lg px-2 text-xs"
                    />
                    <input
                      value={newItemText[task.id] || ""}
                      onChange={(e) => setNewItemText((m) => ({ ...m, [task.id]: e.target.value }))}
                      onKeyDown={(e) => { if (e.key === "Enter") addSubItem(task.id); }}
                      placeholder="할 일 항목 추가…"
                      className="input h-8 flex-1 rounded-lg px-2.5 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => addSubItem(task.id)}
                      disabled={!(newItemText[task.id] || "").trim()}
                      className="btn-ghost h-8 shrink-0 rounded-lg px-2.5 text-xs"
                    >
                      추가
                    </button>
                  </div>
                )}

                {/* 스레드 취합 자료 + 1클릭 취합 요약 */}
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-2.5 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {task.files.length > 0 ? (
                      (allFiles[task.id] ? task.files : task.files.slice(0, 3)).map((f) => (
                        <a
                          key={f.id}
                          href={f.url_path}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex max-w-[11rem] items-center gap-1 truncate rounded-lg border border-white/10 bg-white/[0.04] px-2 py-1 text-meta text-zinc-200 hover:border-brand/50"
                        >
                          <Paperclip className="h-3 w-3 shrink-0 text-brand-ink" />
                          <span className="truncate">{f.original_name}</span>
                        </a>
                      ))
                    ) : (
                      <span className="text-meta text-zinc-500">스레드에 올린 파일이 이곳에 자동 취합됩니다</span>
                    )}
                    {task.files.length > 3 && (
                      <button type="button" className="text-meta text-brand-ink hover:underline"
                        onClick={() => setAllFiles((m) => ({ ...m, [task.id]: !m[task.id] }))}>
                        {allFiles[task.id] ? "접기" : `전체 ${task.files.length}개 보기`}
                      </button>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => loadRecommendations(task.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-brand/35 bg-brand/10 px-2.5 py-1 text-meta font-semibold text-brand-ink hover:bg-brand/20"
                    >
                      <Sparkles className="h-3 w-3" />
                      <span>{hiddenRecs[task.id] ? "AX 추천 다시 보기" : "AX 추천 새로 받기"}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => (task.summary_md && !openSummary[task.id] ? setOpenSummary((m) => ({ ...m, [task.id]: true })) : synthesize(task.id))}
                      className="inline-flex items-center gap-1 rounded-lg bg-brand/15 px-2.5 py-1 text-meta font-semibold text-brand-ink hover:bg-brand/25"
                    >
                      {task.summary_md ? <FileText className="h-3 w-3" /> : <Sparkles className="h-3 w-3" />}
                      <span>{task.summary_md ? "취합 요약 업데이트" : "취합 요약"}</span>
                    </button>
                  </div>
                </div>

                {(recLoading[task.id] || synthLoading[task.id]) && (
                  <AiPulseBanner
                    compact
                    title={synthLoading[task.id] ? "AI가 #긴급업무 1페이지 취합 요약을 정리 중입니다" : "AX가 이 긴급업무에서 도울 수 있는 작업을 분석 중입니다"}
                  />
                )}

                {(() => { const recs = recsByTask[task.id] ?? (task.status !== "done" ? task.ax_recs : undefined); return !!recs?.length && !hiddenRecs[task.id] && (
                  <div className="space-y-1.5 rounded-xl border border-brand/30 bg-brand/[0.05] p-3 text-xs">
                    <div className="flex items-center justify-between text-meta font-semibold text-brand-ink">
                      <span>✨ AX가 이 업무에서 대신 해 줄 수 있는 일</span>
                      <button type="button" className="text-zinc-400 hover:text-zinc-100" onClick={() => setHiddenRecs((m) => ({ ...m, [task.id]: true }))}>접기</button>
                    </div>
                    <div className="grid gap-1.5">
                      {recs.map((rec) => (
                        <div key={rec.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-white/[0.08] bg-[#0B0E14] px-2.5 py-2">
                          <span className="rounded bg-brand/15 px-1.5 py-0.5 text-meta font-semibold text-brand-ink">{rec.badge}</span>
                          <div className="min-w-0 flex-1">
                            <div className="font-medium text-zinc-100">{rec.title}</div>
                            <div className="text-meta text-zinc-400">{rec.reason}</div>
                          </div>
                          <button type="button" onClick={() => runRec(rec)}
                            className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-brand/20 px-2.5 py-1 text-meta font-semibold text-brand-ink hover:bg-brand/30">
                            {rec.kind === "mail" ? <Mail className="h-3 w-3" /> : <Sparkles className="h-3 w-3" />}
                            <span>{rec.cta_label}</span>
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                ); })()}

                {task.summary_md && openSummary[task.id] && (
                  <div className="rounded-xl border border-white/[0.08] bg-[#090B10] p-3 text-xs">
                    <div className="mb-1 flex justify-between text-meta text-zinc-400">
                      <span>취합 보고 요약{task.summary_at ? ` · 작성 ${fmtKst(task.summary_at)}` : ""}</span>
                      <button type="button" onClick={() => setOpenSummary((m) => ({ ...m, [task.id]: false }))}>접기</button>
                    </div>
                    <div className={`mb-2 rounded-lg px-2 py-1 text-meta ${task.summary_stale ? "bg-amber-500/10 text-amber-300" : "bg-white/[0.04] text-zinc-400"}`}>
                      현재 진행 {task.done_count}/{task.total_count} ({task.progress_pct}%)
                      {task.summary_stale ? " · 요약 작성 이후 변경 있음, 업데이트 필요" : " · 요약 작성 이후 변경 없음"}
                    </div>
                    <div className="markdown text-xs"><ReactMarkdown remarkPlugins={[remarkGfm]}>{task.summary_md}</ReactMarkdown></div>
                  </div>
                )}
              </article>
            );
          })
        )}
      </div>
      <MailDraftModal open={mailInit !== null} init={mailInit} onClose={() => setMailInit(null)} toast={toast} />
    </section>
  );
}
