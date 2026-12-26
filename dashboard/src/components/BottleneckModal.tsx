// v0.85 병목·지연 사유 보고 및 해소 모달
//  - 보고: 자연어 한 줄 붙여넣기 → [자동 채우기] (분류 · 관련 부서·업체 · 해소 예정일) → 확인 후 등록
//  - 해소: 해소 메모 입력 → [병목 해소 처리]  /  [팀장 개입 요청]
//  4.30.0: 일정 등록 창과 같은 틀. 무엇이 막혔는지부터 적고, 나머지 칸은 한 줄 붙여넣기로도 채운다
import { useState, type ChangeEvent } from "react";
import { IconBring } from "./icons/AxIcons";
import { dateText } from "../lib/when";
import { api, dayWord, type BnCategory, type Bottleneck, type Project, projectLabel } from "../api/client";
import { StatusMark } from "./Glyphs";
import { SheetDialog, useSheet } from "./SheetDialog";
import { Dots, Word } from "./ui";

export const BN_CATEGORIES: { id: BnCategory; label: string; hint: string }[] = [
  { id: "cross_team", label: "타 부서 협조", hint: "예: 기구개발팀 도면 전달 지연" },
  { id: "vendor", label: "외주·업체 회신", hint: "예: 외주 PCB 업체 견적 회신 대기" },
  { id: "parts", label: "부품·시편 수급", hint: "예: 샘플·시편 입고 지연" },
  { id: "internal", label: "내부 기술 이슈", hint: "예: 발열 원인 분석 중" },
  { id: "approval", label: "의사결정 대기", hint: "예: 발주 결재 대기" },
];

const today = () => new Date().toLocaleDateString("sv-SE");

export default function BottleneckModal({ projects, initial, onClose, onSaved, toast }: {
  projects: Project[];
  initial?: Partial<Bottleneck> & { mode?: "create" | "resolve" };
  onClose: () => void;
  onSaved: (b: Bottleneck) => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const sheet = useSheet(onClose);
  const resolving = initial?.mode === "resolve" && initial.id;
  const editing = !!initial?.id && !resolving;
  const [raw, setRaw] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [f, setF] = useState({
    project_id: initial?.project_id ?? "", title: initial?.title ?? "", category: (initial?.category ?? "cross_team") as BnCategory,
    counterparty: initial?.counterparty ?? "", impact_summary: initial?.impact_summary ?? "",
    expected_resolve_date: initial?.expected_resolve_date ?? "", reported_at: (initial?.reported_date ?? initial?.reported_at ?? today()).slice(0, 10),
  });

  const autofill = async () => {
    if (!raw.trim()) return;
    try {
      const p = await api.parseBottleneck(raw.trim());
      setF((x) => ({ ...x, title: p.title, category: p.category, counterparty: p.counterparty || x.counterparty,
        impact_summary: p.impact_summary || x.impact_summary, expected_resolve_date: p.expected_resolve_date || x.expected_resolve_date }));
    } catch (e: any) { toast(e.message, "err"); }
  };
  const save = async () => {
    setBusy(true);
    try {
      const b = editing
        ? await api.updateBottleneck(initial!.id!, { ...f, reported_at: undefined } as Partial<Bottleneck>)
        : await api.createBottleneck(f as Partial<Bottleneck>);
      toast(editing ? "병목 내용을 고쳤습니다." : "병목·지연을 등록했습니다. 과제 채널에도 알립니다.", "ok");
      onSaved(b);
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const resolve = async () => {
    setBusy(true);
    try { const b = await api.resolveBottleneck(initial!.id!, note.trim()); toast("병목 해소 처리했습니다.", "ok"); onSaved(b); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const escalate = async () => {
    setBusy(true);
    try { const b = await api.updateBottleneck(initial!.id!, { status: "escalated" }); toast("팀장 개입을 요청했습니다.", "ok"); onSaved(b); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const active = projects.filter((p) => p.lifecycle_stage !== "ARCHIVED");

  const set = (k: keyof typeof f) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <SheetDialog sheet={sheet} title={resolving ? "병목 해소" : editing ? "병목 · 지연 수정" : "병목 · 지연 보고"} width={600} locked={busy}
      note={!resolving && !editing ? "Slack 과제 채널에서 「@봇 병목 보고: …」로도 등록할 수 있습니다" : undefined} footer={<>
        {resolving && initial?.status !== "escalated" && <button type="button" className="btn-quiet md:mr-auto" disabled={busy} onClick={escalate}>팀장 개입 요청</button>}
        <button type="button" className="btn-ghost" disabled={busy} onClick={sheet.close}>취소</button>
        {resolving
          ? <button type="button" className="btn-primary" disabled={busy} onClick={resolve}>해소로 표시</button>
          : <button type="button" className="btn-primary" disabled={busy || !f.title.trim() || !f.project_id} onClick={save}>{busy ? "저장 중" : editing ? "저장" : "등록"}</button>}
      </>}>
      {resolving ? (
        <div className="win-form">
          <div className="wide">
            <b className="text-t3 text-fg-strong">{initial?.title}</b>
            <div className="mt-1 text-sm text-fg-muted"><Dots items={[initial?.d_label && <Word tone={initial.status === "escalated" || initial.overdue ? "danger" : "warn"}>{dayWord(initial.d_label, true)}</Word>, initial?.category_label, initial?.counterparty,
              initial?.expected_resolve_date && `해소 예정 ${dateText(initial.expected_resolve_date)}`]} /></div>
          </div>
          <label className="wide"><span className="label">해소 메모<span>선택</span></span>
            <textarea data-autofocus className="input h-24" value={note} onChange={(e) => setNote(e.target.value)} placeholder="예: 12/16 도면 수령, 조립 재개" /></label>
        </div>
      ) : (
        <div className="win-form">
          {!editing && (
            <div className="wide">
              <label className="label" htmlFor="bn-raw">받은 글로 채우기<span>선택</span></label>
              <div className="flex gap-2">
                <input id="bn-raw" className="input" value={raw} onChange={(e) => setRaw(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) void autofill(); }}
                  placeholder="예: 기구개발팀 도면 전달 지연으로 목업 조립이 다음 주 화요일까지 밀릴 예정" />
                <button type="button" className="btn-ghost shrink-0" disabled={!raw.trim()} onClick={() => void autofill()}><IconBring className="h-4 w-4" />채우기</button>
              </div>
            </div>
          )}
          <label className="wide"><span className="label">무엇이 막혔나요</span>
            <input className="input" value={f.title} onChange={set("title")} placeholder="예: 타팀 기구설계 도면 전달 지연" /></label>
          <label className="wide"><span className="label">과제</span>
            <select className="input" value={f.project_id} onChange={set("project_id")}>
              <option value="">과제 선택</option>
              {active.map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
            </select></label>
          <label><span className="label">분류</span>
            <select className="input" value={f.category} onChange={set("category")}>
              {BN_CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
            </select></label>
          <label><span className="label">관련 부서 · 업체</span>
            <input className="input" value={f.counterparty} onChange={set("counterparty")} placeholder="예: 기구개발팀, OO전자" /></label>
          <label><span className="label">처음 보고한 날</span>
            <input type="date" className="input" value={f.reported_at} disabled={editing} onChange={set("reported_at")} /></label>
          <label><span className="label">해소 예정일</span>
            <input type="date" className="input" value={f.expected_resolve_date} onChange={set("expected_resolve_date")} /></label>
          <label className="wide"><span className="label">영향 범위</span>
            <input className="input" value={f.impact_summary} onChange={set("impact_summary")} placeholder="예: 1차 프로토타입 조립 일정 5일 순연 예상" /></label>
        </div>
      )}
    </SheetDialog>
  );
}

/** 상태 점 6px (앰버 = 진행 중 3일 이상 · 레드 = 팀장 개입 필요 / 예정일 초과) */
// 1.6.1 (R6): 색만이 아니라 모양으로도 — ■ 팀장 개입·예정일 초과 · ▲ 3일 이상 · ○ 막 보고됨
export function BnDot({ alert }: { alert: string }) {
  if (alert === "red") return <StatusMark shape="stop" className="text-danger" title="팀장 개입 필요 또는 예정일 초과" />;
  if (alert === "amber") return <StatusMark shape="warn" className="text-warn" title="3일 이상 지연" />;
  return <StatusMark shape="idle" className="text-fg-subtle" title="보고됨" />;
}
