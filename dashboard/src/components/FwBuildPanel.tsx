// Platform 4.23.0 · 펌웨어 검증 빌드(계획안 3장, ADR 046): 「이 판본 빌드」 한 번으로 기준 고정부터 검토 묶음까지
//  · 실행 전에는 대상 보드와 작업 범위를, 실행 중에는 실제 단계를, 끝나면 결과와 묶음을 보인다.
//  · PC 시험 · 대상 빌드 · 실보드 시험은 서로 대신하지 않는다. 실보드 시험은 늘 「미확인」이다.
//  · 실패하거나 컴파일러가 없으면 그 실행에는 실행 파일이 없다(과거 HEX 를 보이지 않음).
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Loader2, Plus, Trash2 } from "lucide-react";
import { IconApprove, IconBuild, IconDownload, IconDue, IconFail, IconPending, IconSkip, IconUnknown, IconUpload } from "./icons/AxIcons";
import { api, fmtAgo, type FwBinding, type FwBoard, type FwHome, type FwRun, type FwStepStatus } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { PersonTag } from "./People";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const STEP: Record<FwStepStatus, { label: string; cls: string; Icon: typeof IconApprove }> = {
  pending: { label: "대기", cls: "text-fg-muted", Icon: IconPending },
  ok: { label: "완료", cls: "text-ok", Icon: IconApprove },
  warn: { label: "확인 필요", cls: "text-warn", Icon: IconUnknown },
  skipped: { label: "건너뜀", cls: "text-fg-muted", Icon: IconSkip },
  waiting: { label: "도구 대기", cls: "text-warn", Icon: IconDue },
  blocked: { label: "막힘", cls: "text-danger", Icon: IconFail },
  failed: { label: "실패", cls: "text-danger", Icon: IconFail },
};
const PC: Record<string, string> = { passed: "통과", failed: "실패", no_tests: "시험 코드 없음", not_allowed: "실행 미허용", tool_required: "컴파일러 없음", not_run: "미실행" };
const TARGET: Record<string, string> = { built: "빌드 성공", blocked: "막힘", blocked_unconfirmed_pin: "미확인 핀으로 보류", tool_required: "컴파일러 없음",
  build_failed: "빌드 실패", not_run: "미실행" };
const EMPTY_ROW: FwBinding = { signal_id: "", pin: "", function: "gpio_in", resource: "", active_level: "", epistemic_state: "unverified" };
const delta = (v?: number | null) => (v === null || v === undefined ? "" : ` (${v >= 0 ? "+" : ""}${v} B)`);

export default function FwBuildPanel({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const { can } = useAuth();
  const [home, setHome] = useState<FwHome | null>(null);
  const [err, setErr] = useState("");
  const [boardName, setBoardName] = useState("");
  const [runId, setRunId] = useState("");
  const [run, setRun] = useState<FwRun | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.fwHome(projectId).then((h) => {
      setHome(h); setErr("");
      setBoardName((b) => b || h.boards[0]?.board || h.sources[0]?.board || "");
      setRunId((r) => r || h.runs[0]?.id || "");
    }).catch((e) => setErr(e.message));
  }, [projectId]);
  useEffect(load, [load, tick]);

  useEffect(() => {
    if (!runId) { setRun(null); return; }
    let alive = true;
    let timer = 0;
    const poll = () => api.fwRun(projectId, runId).then((r) => {
      if (!alive) return;
      setRun(r);
      if (r.status === "running") timer = window.setTimeout(poll, 1500); else load();
    }).catch((e) => alive && setErr(e.message));
    void poll();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [projectId, runId, load]);

  const board = home?.boards.find((b) => b.board === boardName);
  const sources = useMemo(() => (home?.sources ?? []).filter((s) => !boardName || s.board === boardName), [home, boardName]);

  const start = async (sourceId: string) => {
    if (busy) return;
    setBusy(true); setErr("");
    try {
      const r = await api.startFwRun(projectId, sourceId);
      setRunId(r.run.id); setRun(r.run);
      toast(r.reused ? "같은 소스와 설정으로 이미 실행한 기록을 엽니다." : "검증 빌드를 시작했습니다.", "ok");
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  if (!home) return <p role={err ? "alert" : "status"} className="text-sm text-fg-muted">{err || "펌웨어 빌드 자료를 불러오는 중입니다."}</p>;
  const boards = [...new Set([...home.boards.map((b) => b.board), ...home.sources.map((s) => s.board)])];

  return (
    <div className="space-y-4 text-sm">
      <p className="text-fg-secondary">
        대상 컴파일러(Arm GCC) <b className={home.tools.arm_none_eabi_gcc === "ok" ? "text-ok" : "text-warn"}>{home.tools.arm_none_eabi_gcc === "ok" ? "준비됨" : "미설치"}</b>
        {" · "}PC 시험 컴파일러 <b className={home.tools.mingw_gcc === "ok" ? "text-ok" : "text-warn"}>{home.tools.mingw_gcc === "ok" ? "준비됨" : "미설치"}</b>
        {" · "}실보드 시험 · 플래시 기록 · 양산 배포는 이 화면의 범위가 아닙니다.
      </p>
      {err && <p role="alert" className="rounded-lg bg-danger-tint px-3 py-2 text-danger">{err}</p>}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <label className="flex flex-col gap-1">
            <span className="text-fg-secondary">보드</span>
            <input className="input" value={boardName} onChange={(e) => setBoardName(e.target.value)} list="fw-boards" placeholder="예: 제어 보드 B" />
            <datalist id="fw-boards">{boards.map((b) => <option key={b} value={b} />)}</datalist>
          </label>
          <BoardForm key={boardName + (board?.set_at ?? "")} name={boardName} board={board} parts={home.parts} functions={home.functions}
            lead={can("approve_gates") || can("manage_rules")}
            onSave={async (b) => { try { await api.setFwBoard(projectId, b); toast("보드 설정을 저장했습니다.", "ok"); load(); } catch (e: any) { setErr(e.message); } }} />
          <SourceUpload board={boardName} onUpload={async (f, rev) => {
            try {
              const s = await api.uploadFwSource(projectId, f, boardName, rev);
              toast(s.duplicate ? `같은 내용의 판본 ${s.revision}이 이미 있습니다.` : `소스 ${s.revision}을 올렸습니다.`, "ok"); load();
            } catch (e: any) { setErr(e.message); }
          }} />
        </div>
        <div className="space-y-4">
          <section aria-label="소스 판본" className="space-y-2">
            <h3 className="font-semibold text-fg-strong">소스 판본</h3>
            {!sources.length && <p className="text-fg-muted">GD32 프로젝트 폴더(User/ 포함)를 zip 으로 올리면 여기에 판본이 생깁니다.</p>}
            <ul className="space-y-2">{sources.map((s) => (
              <li key={s.id} className="rounded-lg border border-line p-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold text-fg-strong">{s.revision}{s.origin === "change" ? " · 변경안" : ""}</p>
                    <p className="text-fg-muted">{s.board} · C {s.c_files}개{s.has_tests ? " · PC 시험 코드 있음" : ""}</p>
                    <p className="flex items-center gap-1.5 text-fg-muted"><PersonTag email={s.uploaded_by} className="text-fg-secondary" /><span className="shrink-0">{fmtAgo(s.uploaded_at)}</span></p>
                    {s.change && <p className="text-fg-secondary">{s.change.path} {s.change.hunks}곳 · {s.change.requirement_ids.join(", ")}</p>}
                  </div>
                  <button type="button" className="btn-primary press" disabled={busy || !home.boards.some((b) => b.board === s.board)}
                    title={`대상 ${s.board} · ${home.boards.find((b) => b.board === s.board)?.mcu_part ?? "보드 설정 필요"} · 기준 고정부터 묶음 생성까지`}
                    onClick={() => start(s.id)}><IconBuild className="h-4 w-4" aria-hidden />이 판본 빌드</button>
                </div>
                <ChangeBox onApply={async (raw) => {
                  try { const n = await api.applyFwChange(projectId, s.id, raw); toast(`변경안을 새 판본 ${n.revision}으로 만들었습니다.`, "ok"); load(); }
                  catch (e: any) { setErr(e.message); }
                }} />
              </li>
            ))}</ul>
          </section>
          {home.runs.length > 0 && <label className="flex flex-col gap-1">
            <span className="text-fg-secondary">실행 기록</span>
            <select className="input" value={runId} onChange={(e) => setRunId(e.target.value)}>
              {home.runs.map((r) => <option key={r.id} value={r.id}>
                {home.sources.find((s) => s.id === r.source_id)?.revision ?? "?"} · {r.status === "running" ? "실행 중" : r.status === "done" ? "완료" : "미완료"} · {fmtAgo(r.started_at)}</option>)}
            </select>
          </label>}
          {run && <RunView run={run} projectId={projectId} />}
        </div>
      </div>
    </div>
  );
}

function BoardForm({ name, board, parts, functions, lead, onSave }: {
  name: string; board?: FwBoard; parts: string[]; functions: string[]; lead: boolean;
  onSave: (b: { board: string; mcu_part: string; bindings: FwBinding[]; pc_tests_allowed?: boolean }) => void;
}) {
  const [part, setPart] = useState(board?.mcu_part ?? parts[parts.length - 1] ?? "");
  const [rows, setRows] = useState<FwBinding[]>(board?.bindings.length ? board.bindings : [{ ...EMPTY_ROW }]);
  const [pc, setPc] = useState(board?.pc_tests_allowed ?? false);
  const set = (i: number, patch: Partial<FwBinding>) => setRows(rows.map((r, n) => (n === i ? { ...r, ...patch } : r)));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSave({ board: name, mcu_part: part, bindings: rows.filter((r) => r.signal_id.trim()), ...(lead ? { pc_tests_allowed: pc } : {}) });
  };
  return (
    <form onSubmit={submit} className="space-y-2 rounded-xl border border-line p-3" aria-label="보드 설정">
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1"><span className="text-fg-secondary">MCU 형번</span>
          <select className="input" value={part} onChange={(e) => setPart(e.target.value)}>{parts.map((p) => <option key={p}>{p}</option>)}</select></label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={pc} disabled={!lead} onChange={(e) => setPc(e.target.checked)} />
          <span className="text-fg-secondary">PC 시험 실행 허용{board?.pc_tests_by ? ` (${board.pc_tests_by})` : ""}{lead ? "" : " · 팀장 설정"}</span>
        </label>
      </div>
      <p className="font-semibold text-fg-strong">핀 연결표</p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem]">
          <thead><tr className="text-left text-fg-secondary"><th>신호</th><th>핀</th><th>기능</th><th>자원</th><th>활성</th><th>확인</th><th><span className="sr-only">삭제</span></th></tr></thead>
          <tbody>{rows.map((r, i) => (
            <tr key={i}>
              <td><input className="input w-32" aria-label="신호" value={r.signal_id} onChange={(e) => set(i, { signal_id: e.target.value })} /></td>
              <td><input className="input w-16" aria-label="핀" value={r.pin} onChange={(e) => set(i, { pin: e.target.value.toUpperCase() })} placeholder="PA0" /></td>
              <td><select className="input" aria-label="기능" value={r.function} onChange={(e) => set(i, { function: e.target.value })}>{functions.map((f) => <option key={f}>{f}</option>)}</select></td>
              <td><input className="input w-28" aria-label="자원" value={r.resource} onChange={(e) => set(i, { resource: e.target.value.toUpperCase() })} placeholder="TIMER2_CH0" /></td>
              <td><select className="input" aria-label="활성 레벨" value={r.active_level} onChange={(e) => set(i, { active_level: e.target.value as FwBinding["active_level"] })}>
                <option value="">미정</option><option value="high">high</option><option value="low">low</option></select></td>
              <td><input type="checkbox" aria-label="핀 · 극성 확인함" checked={r.epistemic_state === "verified"}
                onChange={(e) => set(i, { epistemic_state: e.target.checked ? "verified" : "unverified" })} /></td>
              <td><button type="button" className="btn-ghost" aria-label={`${r.signal_id || "빈 행"} 삭제`} onClick={() => setRows(rows.filter((_, n) => n !== i))}>
                <Trash2 className="h-4 w-4" aria-hidden /></button></td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-ghost" onClick={() => setRows([...rows, { ...EMPTY_ROW }])}><Plus className="h-4 w-4" aria-hidden />행 추가</button>
        <button type="submit" className="btn-ghost" disabled={!name.trim() || !part}>보드 설정 저장</button>
      </div>
      <p className="text-fg-muted">「확인」은 회로도와 대조한 핀만 표시합니다. 확인하지 않은 핀이 있으면 배포용 실행 파일을 만들지 않습니다.</p>
    </form>
  );
}

function SourceUpload({ board, onUpload }: { board: string; onUpload: (f: File, rev: string) => Promise<void> }) {
  const [file, setFile] = useState<File | null>(null);
  const [rev, setRev] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form className="flex flex-wrap items-end gap-2 rounded-xl border border-line p-3" aria-label="소스 올리기"
      onSubmit={async (e) => { e.preventDefault(); if (!file) return; setBusy(true); await onUpload(file, rev); setBusy(false); setFile(null); setRev(""); }}>
      <label className="flex min-w-[12rem] flex-1 flex-col gap-1"><span className="text-fg-secondary">프로젝트 zip (User/, 선택: tests/test_*.c)</span>
        <input className="input" type="file" accept=".zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      <label className="flex w-24 flex-col gap-1"><span className="text-fg-secondary">판본</span>
        <input className="input" value={rev} onChange={(e) => setRev(e.target.value)} placeholder="자동" /></label>
      <button type="submit" className="btn-ghost" disabled={!file || !board.trim() || busy}><IconUpload className="h-4 w-4" aria-hidden />소스 올리기</button>
    </form>
  );
}

function ChangeBox({ onApply }: { onApply: (raw: string) => Promise<void> }) {
  const [raw, setRaw] = useState("");
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-fg-secondary">변경안 적용(Codex 응답)</summary>
      <textarea className="input mt-1 min-h-[5rem] w-full font-mono" value={raw} onChange={(e) => setRaw(e.target.value)} aria-label="변경 응답 JSON"
        placeholder='{"path": "User/main.c", "base_sha256": "...", "hunks": [...], "requirement_ids": [...], "tests": [...], "assumptions": [...]}' />
      <button type="button" className="btn-ghost mt-1" disabled={!raw.trim()} onClick={async () => { await onApply(raw); setRaw(""); }}>새 판본으로 적용</button>
      <p className="text-fg-muted">기준 해시가 지금 파일과 다르면 적용하지 않습니다. 원래 판본은 그대로 남습니다.</p>
    </details>
  );
}

function RunView({ run, projectId }: { run: FwRun; projectId: string }) {
  const r = run.result;
  const t = r?.target;
  return (
    <section aria-label="실행 결과" className="space-y-2 rounded-xl border border-line p-3" aria-live="polite">
      <div className="flex flex-wrap items-center gap-3">
        {run.status === "running" && <span className="inline-flex items-center gap-1 text-fg-secondary"><Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden />실행 중</span>}
        <span>PC 시험 <b className="text-fg-strong">{PC[r?.pc.status ?? "not_run"] ?? r?.pc.status}{r?.pc.total ? ` ${r.pc.passed}/${r.pc.total}` : ""}</b></span>
        <span>대상 빌드 <b className="text-fg-strong">{TARGET[t?.status ?? "not_run"] ?? t?.status}</b></span>
        <span>실보드 시험 <b className="text-fg-strong">미확인</b></span>
      </div>
      <ol className="space-y-1">{run.steps.map((s) => {
        const m = STEP[s.status] ?? STEP.pending;
        return (
          <li key={s.key} className="flex items-start gap-2">
            <span className={`inline-flex w-24 shrink-0 items-center gap-1 font-semibold ${m.cls}`}><m.Icon className="h-4 w-4" aria-hidden />{m.label}</span>
            <span><b className="text-fg-strong">{s.label}</b> <span className="text-fg-secondary">{s.detail}</span>
              {(s.data?.violations as any[] | undefined)?.map((v, i) => <span key={i} className="block text-danger">{v.signal_id} · {v.pin || v.resource} · {v.code}{v.other ? ` (${v.other}와 겹침)` : ""}</span>)}
              {(s.data?.unknown as any[] | undefined)?.map((v, i) => <span key={i} className="block text-warn">{v.signal_id ?? ""} {v.detail}</span>)}
              {(s.data?.tests as any[] | undefined)?.filter((x) => x.status !== "passed").map((x, i) => <span key={i} className="block text-danger">{x.name}: {x.output}</span>)}
            </span>
          </li>
        );
      })}</ol>
      {t?.status === "built" && <p className="text-fg-secondary">Flash {t.flash_bytes} B{delta(t.flash_delta_bytes)} · RAM {t.ram_bytes} B{delta(t.ram_delta_bytes)}{t.memory_fits === false ? " · 메모리 초과" : ""}</p>}
      {t?.log_tail && <details><summary className="cursor-pointer text-fg-secondary">빌드 기록</summary><pre className="max-h-48 overflow-auto whitespace-pre-wrap text-fg-secondary">{t.log_tail}</pre></details>}
      {r?.error && <p className="text-danger">{r.error}</p>}
      {r?.bundle && <a className="btn-ghost inline-flex" href={api.fwBundleUrl(projectId, run.id)}><IconDownload className="h-4 w-4" aria-hidden />검토 묶음 받기{t?.status === "built" ? " (실행 파일 포함)" : " (실행 파일 없음)"}</a>}
      <p className="flex items-center gap-1.5 text-fg-muted"><PersonTag email={run.started_by} className="text-fg-secondary" /><span className="shrink-0">{fmtAgo(run.started_at)} 실행</span></p>
    </section>
  );
}
