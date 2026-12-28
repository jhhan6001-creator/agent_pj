// Engine 2.7 / Platform 1.18 · `#긴급업무` 경량 업무 분배 · 취합 · Slack ↔ 대시보드 양방향 실시간 패널
//  - Slack `#긴급업무` 채널(또는 `@봇 긴급업무:`)에 올린 지시와 대시보드/모바일에서 등록한 업무를 한곳에서 관리
//  - 담당자별 체크박스 클릭 시 Slack 스레드 카드(`chat.update`)와 대시보드 진행률이 양방향 즉시 동기화
//  - 스레드에 올라온 파일·사진을 자동 취합하고, [취합 요약] 원클릭으로 1페이지 보고 요약을 생성
import { useCallback, useEffect, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, CheckSquare, ExternalLink, FileText, Hash, Mail, Paperclip, Plus, Square, Trash2, X } from "lucide-react";
import { OpticalAperture } from "./fx";
import { api, type UrgentAiRec, type UrgentParsed, type UrgentTask } from "../api/client";
import { askCopilot } from "../lib/copilotBus";
import { whenText } from "../lib/when";
import AiPulseBanner from "./AiPulseBanner";
import { HistoryButton } from "./ChangeHistory";
import MailDraftModal, { type MailDraftInit } from "./MailDraftModal";
import { PersonTag } from "./People";
import { Led, Meter, PageHeader } from "./ui";
import { EmptyTeamActivity } from "./EmptyArt";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

function SourcePill({ source, slackUrl, channelName }: { source: string; slackUrl?: string; channelName?: string }) {
  if (source === "slack" || slackUrl) {
    const badge = (
      <span className="tag inline-flex items-center gap-1">
        <Hash className="h-3 w-3 text-fg-subtle" />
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
    <span className="tag">{label}</span>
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
  // 4.15.0 10.5 triage-desk: 사유로 묶는다(지난 기한 · 이번 주 · 기한 없음). 묶음 안은 서버 순서 유지
  const groups = useMemo(() => {
    const now = new Date();
    const sunday = new Date(now.getFullYear(), now.getMonth(), now.getDate() + ((7 - now.getDay()) % 7));
    const weekEnd = `${sunday.getFullYear()}-${String(sunday.getMonth() + 1).padStart(2, "0")}-${String(sunday.getDate()).padStart(2, "0")}`;
    const g: Record<string, UrgentTask[]> = { overdue: [], week: [], later: [], none: [], done: [] };
    for (const t of tasks) {
      if (t.status === "done") g.done.push(t);
      else if (t.overdue) g.overdue.push(t);
      else if (!t.due_date) g.none.push(t);
      else if (t.due_date <= weekEnd) g.week.push(t);
      else g.later.push(t);
    }
    return ([["overdue", "지난 기한"], ["week", "이번 주"], ["later", "다음 주 이후"], ["none", "기한 없음"], ["done", "완료"]] as const)
      .map(([id, label]) => ({ id, label, items: g[id] })).filter((x) => x.items.length > 0);
  }, [tasks]);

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
    <section className={compact ? "rounded-2xl border border-line bg-surface p-4 space-y-3" : ""} aria-labelledby="urgent-h">
      {/* 4.15.0 10.5: 페이지 머리 하나로 합친다(패널 안 중복 제목 · 장미색 칩 지움). #긴급업무는 채널 이름이라 tag */}
      {compact ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="urgent-h" className="flex items-center gap-2 text-sm font-bold text-fg-strong"><span className="tag"><Hash className="h-3 w-3 text-fg-subtle" />긴급업무</span>
            <span className="num font-normal text-fg-muted">{tasks.filter((t) => t.status !== "done").length}건</span></h2>
          <button type="button" className="btn-primary h-8 px-3 text-sm" onClick={() => setCreating((v) => !v)}>
            {creating ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}{creating ? "닫기" : "긴급업무 등록"}</button>
        </div>
      ) : (
        <PageHeader padded title={<span id="urgent-h">긴급 · 단기업무</span>}
          desc={<>대표님 긴급지시, 보고회 준비, 단기 협조 요청을 나누고 모아 1페이지 요약으로 정리합니다. <span className="tag align-middle"><Hash className="h-3 w-3 text-fg-subtle" />{channelName.replace(/^#/, "")}</span> 와 양쪽으로 맞춰집니다.</>}
          right={<>
            <button type="button" aria-pressed={showDone} onClick={() => setShowDone((v) => !v)}
              className={`press inline-flex h-9 items-center gap-1.5 rounded-full border px-3 text-sm ${showDone ? "border-transparent bg-accent-soft font-medium text-accent" : "border-line-strong bg-surface text-fg-muted hover:text-fg"}`}>
              {showDone && <Check className="h-3.5 w-3.5" aria-hidden />}완료 포함</button>
            <button type="button" className="btn-primary" onClick={() => setCreating((v) => !v)}>
              {creating ? <X className="h-4 w-4" /> : <Plus className="h-4 w-4" />}{creating ? "닫기" : "긴급업무 등록"}</button>
          </>} />
      )}

      {/* 등록 폼 (자연어 1줄 지시 → 자동 분배) */}
      {creating && (
        <div className={compact ? "space-y-2.5 rounded-xl border border-line bg-surface p-3" : "card mx-7 mb-4 space-y-3 p-5 max-md:mx-4"}>
          <div className="text-t4 text-fg-muted">
            Slack <code className="text-accent">{channelName}</code> 채널에 적듯이 한 줄로 입력하면 마감일과 담당자별 체크리스트가 자동 분배됩니다.
          </div>
          <textarea
            value={rawText}
            onChange={(e) => { setRawText(e.target.value); setParsed(null); }}
            rows={3}
            placeholder="예: 이번주 금요일까지 선행연구팀 보고회 발표 준비 — @민수 시장자료 정리, @지영 시제품 사진 촬영, @현우 발표 장표 초안"
            className="input min-h-[82px] p-3 text-[15px] leading-relaxed"
          />
          {parsed && (
            <div className="space-y-1.5 rounded-lg bg-surface-subtle p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2 font-semibold text-fg-strong">
                <span>제목: {parsed.title}</span>
                {parsed.due_date && <span className="chip num" data-tone="accent">마감 {parsed.due_date}</span>}
              </div>
              {parsed.items.length > 0 ? (
                <ul className="space-y-1 text-fg-secondary">
                  {parsed.items.map((it, idx) => (
                    <li key={idx} className="flex items-center gap-2"><span className="min-w-0 flex-1">{it.title}</span>{it.assignee_name && <span className="tag">{it.assignee_name}</span>}</li>
                  ))}
                </ul>
              ) : (
                <div className="text-fg-muted">담당자 구분이 없으면 단일 긴급업무로 등록 후 항목을 추가할 수 있습니다.</div>
              )}
            </div>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-ghost text-sm" disabled={!rawText.trim()} onClick={previewParse}>
              자동 분배 미리보기
            </button>
            <button type="button" className="btn-primary text-sm" disabled={!rawText.trim() || busy} onClick={submitCreate}>
              {busy ? "등록 중…" : "등록 · Slack 동기화"}
            </button>
          </div>
        </div>
      )}

      {/* 목록 */}
      <div className={compact ? "space-y-3" : "page-wrap space-y-6 pt-2"}>
        {tasks.length === 0 ? (
          <div className="flex flex-col items-center gap-3 py-10 text-center">
            <EmptyTeamActivity />
            <p className="text-t4 text-fg-muted">진행 중인 #긴급업무가 없습니다</p>
            <button type="button" className="btn-primary" onClick={() => setCreating(true)}><Plus className="h-4 w-4" />긴급업무 등록</button>
          </div>
        ) : (
          groups.map((g) => (
          <section key={g.id} aria-label={`${g.label} ${g.items.length}건`} className="space-y-3">
            <h3 className="flex items-center gap-2 text-t4 font-semibold text-fg-strong">
              {g.id === "overdue" && <Led tone="danger" />}{g.label}<span className="num font-normal text-fg-muted">{g.items.length}</span>
            </h3>
            <div className={compact ? "space-y-3" : "grid gap-3.5 lg:grid-cols-2"}>
          {g.items.map((task) => {
            const isDone = task.status === "done";
            return (
              <article
                key={task.id}
                data-hl={task.id}
                className={`card relative space-y-3 overflow-hidden p-4 ${isDone ? "bg-surface-subtle" : ""}`}
              >
                {/* 상단 메타 배지 */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <SourcePill source={task.source} slackUrl={task.slack_url} channelName={channelName} />
                    {task.due_date && (
                      <span className="chip num" data-tone={task.overdue ? "danger" : "neutral"}>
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
                        className="btn-ghost press h-8 px-2.5 text-sm"
                      >
                        <Check className="h-3 w-3" />완료
                      </button>
                    )}
                    <HistoryButton entity="urgent" id={task.id} title={task.title} className="btn-ghost press h-8 px-2.5 text-sm" icon />
                    <button
                      type="button"
                      onClick={() => removeTask(task)}
                      aria-label="긴급업무 삭제"
                      className="rounded-lg p-1 text-fg-subtle hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                {/* 제목 & 진행률 */}
                <div>
                  <h3 className={`line-clamp-2 break-keep text-t3 font-semibold leading-snug ${isDone ? "line-through text-fg-muted" : "text-fg-strong"}`}>
                    {task.title}
                  </h3>
                  {(task.requester_name || task.requester_email) && (
                    <p className="mt-1 flex items-center gap-1.5 text-aux text-fg-muted">
                      <PersonTag email={task.requester_email} name={task.requester_name} className="text-fg-secondary" /><span className="shrink-0">{whenText(task.created_at)} 등록</span></p>
                  )}
                  <div className="mt-2 flex items-center gap-2.5">
                    <Meter value={task.progress_pct} label={`${task.title} 진행률`} className="flex-1" />
                    <span className="num text-sm text-fg-secondary">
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
                            className={`press flex min-h-[40px] w-full items-center gap-2.5 rounded-lg px-3 py-1.5 text-left text-sm max-md:min-h-[44px] ${
                              checked ? "text-fg-muted" : "text-fg hover:bg-surface-hover"}`}
                          >
                            {checked ? (
                              <CheckSquare className="h-4 w-4 shrink-0 text-accent-icon" />
                            ) : (
                              <Square className="h-4 w-4 shrink-0 text-fg-subtle" />
                            )}
                            <span className="min-w-0 flex-1 break-keep">
                              <span className={checked ? "line-through" : ""}>{it.title}</span>
                              {checked && it.done_by && <span className="block text-aux text-fg-muted">{it.done_by} 완료{it.done_at && ` · ${whenText(it.done_at)}`}</span>}
                            </span>
                            {it.assignee_name && <PersonTag email={it.assignee_email} name={it.assignee_name} className="shrink-0 text-fg-secondary" />}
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
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2.5 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {task.files.length > 0 ? (
                      (allFiles[task.id] ? task.files : task.files.slice(0, 3)).map((f) => (
                        <a
                          key={f.id}
                          href={f.url_path}
                          target="_blank"
                          rel="noreferrer"
                          title={[f.original_name, f.uploaded_by && `${f.uploaded_by} 올림`, whenText(f.created_at)].filter(Boolean).join(" · ")}
                          className="tag max-w-[11rem] truncate hover:text-fg-strong"
                        >
                          <Paperclip className="h-3 w-3 shrink-0 text-fg-subtle" />
                          <span className="truncate">{f.original_name}</span>
                        </a>
                      ))
                    ) : (
                      <span className="text-meta text-fg-subtle">스레드에 올린 파일이 이곳에 자동 취합됩니다</span>
                    )}
                    {task.files.length > 3 && (
                      <button type="button" className="text-meta text-accent hover:underline"
                        onClick={() => setAllFiles((m) => ({ ...m, [task.id]: !m[task.id] }))}>
                        {allFiles[task.id] ? "접기" : `외 ${task.files.length - 3}개`}
                      </button>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => loadRecommendations(task.id)}
                      className="btn-ghost press h-8 px-2.5 text-sm"
                    >
                      <OpticalAperture size={14} state={recLoading[task.id] ? "thinking" : "idle"} />
                      <span>{hiddenRecs[task.id] ? "AX 추천 다시 보기" : "AX 추천 새로 받기"}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => (task.summary_md && !openSummary[task.id] ? setOpenSummary((m) => ({ ...m, [task.id]: true })) : synthesize(task.id))}
                      className="btn-ghost press h-8 px-2.5 text-sm"
                    >
                      {task.summary_md ? <FileText className="h-3 w-3" /> : <OpticalAperture size={14} state={synthLoading[task.id] ? "thinking" : "idle"} />}
                      <span>{task.summary_md ? "취합 요약 업데이트" : "취합 요약"}</span>
                    </button>
                  </div>
                </div>

                {synthLoading[task.id] && <div className="absolute inset-x-0 bottom-0" aria-hidden><div className="light-sweep" /></div>}
                {(recLoading[task.id] || synthLoading[task.id]) && (
                  <AiPulseBanner
                    compact
                    title={synthLoading[task.id] ? "AI가 #긴급업무 1페이지 취합 요약을 정리 중입니다" : "AX가 이 긴급업무에서 도울 수 있는 작업을 분석 중입니다"}
                  />
                )}

                {(() => { const recs = recsByTask[task.id] ?? (task.status !== "done" ? task.ax_recs : undefined); return !!recs?.length && !hiddenRecs[task.id] && (
                  <div className="space-y-1.5 rounded-lg bg-surface-subtle p-3 text-sm">
                    <div className="flex items-center justify-between text-meta font-semibold text-accent">
                      <span>AX가 이 업무에서 대신 해 줄 수 있는 일</span>
                      <button type="button" className="text-fg-muted hover:text-fg-strong" onClick={() => setHiddenRecs((m) => ({ ...m, [task.id]: true }))}>접기</button>
                    </div>
                    <div className="grid gap-1.5">
                      {recs.map((rec) => (
                        <div key={rec.id} className="flex flex-wrap items-center gap-2 rounded-lg bg-surface px-2.5 py-2 shadow-e1">
                          <span className="chip" data-tone="accent">{rec.badge}</span>
                          <div className="min-w-0 flex-1">
                            <div className="font-medium text-fg-strong">{rec.title}</div>
                            <div className="text-meta text-fg-muted">{rec.reason}</div>
                          </div>
                          <button type="button" onClick={() => runRec(rec)}
                            className="btn-ghost press h-8 shrink-0 px-2.5 text-sm">
                            {rec.kind === "mail" ? <Mail className="h-3 w-3" /> : <OpticalAperture size={14} />}
                            <span>{rec.cta_label}</span>
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                ); })()}

                {task.summary_md && openSummary[task.id] && (
                  <div className="rounded-lg bg-surface-subtle p-3 text-sm">
                    <div className="mb-1 flex justify-between text-meta text-fg-muted">
                      <span>취합 보고 요약{task.summary_at ? ` · 작성 ${fmtKst(task.summary_at)}` : ""}</span>
                      <button type="button" onClick={() => setOpenSummary((m) => ({ ...m, [task.id]: false }))}>접기</button>
                    </div>
                    <div className={`mb-2 rounded-lg px-2 py-1 text-meta ${task.summary_stale ? "bg-warn-tint text-warn" : "bg-surface text-fg-muted"}`}>
                      현재 진행 {task.done_count}/{task.total_count} ({task.progress_pct}%)
                      {task.summary_stale ? " · 요약 작성 이후 변경 있음, 업데이트 필요" : " · 요약 작성 이후 변경 없음"}
                    </div>
                    <div className="markdown text-sm"><ReactMarkdown remarkPlugins={[remarkGfm]}>{task.summary_md}</ReactMarkdown></div>
                  </div>
                )}
              </article>
            );
          })}
            </div>
          </section>
          ))
        )}
      </div>
      <MailDraftModal open={mailInit !== null} init={mailInit} onClose={() => setMailInit(null)} toast={toast} />
    </section>
  );
}
