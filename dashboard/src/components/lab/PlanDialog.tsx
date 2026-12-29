// Engine 4.16.0 · 측정 설계(08장 3절): 무엇을, 어느 채널에서, 어떤 기준으로 볼지 정한다 (LAB-01, ADR 068)
//  · 과제 기준의 요구를 고르면 번호 · 이름 · 보드를 옮긴다. 허용 범위 숫자는 사람이 적는다(요구 문장을 숫자로 짐작하지 않는다).
//  · 승인한 설계는 고칠 수 없다. 바꾸려면 새 판을 연다.
import { useState, type FormEvent } from "react";
import { api, type LabHome, type LabPlan, type LabPlanBody } from "../../api/client";
import { blankPlan } from "../../lib/lab";
import { SegChoice } from "../SegTabs";
import { SheetDialog, useSheet } from "../SheetDialog";

type Field = { key: keyof LabPlanBody; label: string; hint?: string; wide?: boolean; only?: "pulse" | "level" };
const FIELDS: Field[] = [
  { key: "test_no", label: "시험 번호", hint: "예: T03" }, { key: "title", label: "시험 이름", hint: "예: 점등 시간" },
  { key: "board", label: "보드", hint: "예: 제어 보드" }, { key: "board_rev", label: "보드 판본", hint: "예: B판" },
  { key: "channel", label: "측정 채널(열 이름)", hint: "예: LED_EN" }, { key: "time_column", label: "시간 열", hint: "비우면 이름으로 찾습니다" },
  { key: "unit", label: "기준 단위", hint: "예: ms" }, { key: "target", label: "목표값", hint: "예: 3000" },
  { key: "lower", label: "허용 하한", hint: "예: 2950" }, { key: "upper", label: "허용 상한", hint: "예: 3050" },
  { key: "vih", label: "켜짐 문턱값", hint: "예: 2.0", only: "pulse" }, { key: "vil", label: "꺼짐 문턱값", hint: "예: 0.8", only: "pulse" },
  { key: "level_unit", label: "문턱값 단위", hint: "예: V" }, { key: "max_step", label: "허용 표본 간격", hint: "비우면 허용 폭의 1/10", only: "pulse" },
  { key: "rail_lo", label: "포화 하한(선택)", hint: "예: 0" }, { key: "rail_hi", label: "포화 상한(선택)", hint: "예: 3.3" },
  { key: "hex_sha256", label: "HEX 지문(선택)", hint: "합격 판정에 쓸 HEX 의 SHA-256", wide: true },
];

export default function PlanDialog({ projectId, home, plan, from, onClose, onDone }: {
  projectId: string; home: LabHome; /** 고칠 작업안 */ plan?: LabPlan; /** 새 판의 바탕 승인본 */ from?: LabPlan;
  onClose: () => void; onDone: (p: LabPlan, say: string) => void;
}) {
  const sheet = useSheet(onClose);
  const [b, setB] = useState<LabPlanBody>({ ...blankPlan(), ...(plan?.body ?? from?.body ?? {}) });
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k: keyof LabPlanBody, v: string | number) => setB((x) => ({ ...x, [k]: v }));
  const pick = (key: string) => {
    const r = home.requirements.find((x) => `${x.baseline_id}/${x.key}` === key);
    if (!r) { set("req_key", ""); return; }
    setB((x) => ({ ...x, req_key: r.key, board: r.board, board_rev: r.board_rev, title: x.title || r.title }));
  };
  const send = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setErr("");
    try {
      const p = plan ? await api.editLabPlan(projectId, plan.id, b) : await api.openLabPlan(projectId, b, from?.id ?? "", reason);
      onDone(p, plan ? "측정 설계를 고쳤습니다." : from ? "새 판을 열었습니다. 승인 전에는 판정하지 않습니다." : "측정 설계를 열었습니다."); sheet.close();
    } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  const req = home.requirements.find((r) => r.key === b.req_key && r.board === b.board);
  return (
    <SheetDialog sheet={sheet} title={plan ? "측정 설계 고치기" : from ? `${from.test_no} 새 판` : "측정 설계 열기"} width={720} locked={busy}
      note="승인한 설계는 고칠 수 없습니다"
      footer={<button type="submit" form="lab-plan" className="btn-primary" disabled={busy || !b.test_no.trim() || !b.title.trim() || (!!from && !reason.trim())}>{busy ? "저장 중" : "저장"}</button>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      <form id="lab-plan" className="rig-form lab-form" onSubmit={send} aria-label="측정 설계">
        <div className="wide"><SegChoice label="관측량" value={b.quantity} onChange={(q) => set("quantity", q)}
          items={Object.entries(home.quantities).map(([id, label]) => ({ id: id as LabPlanBody["quantity"], label }))} /></div>
        <label className="wide"><span className="label">과제 기준의 요구</span>
          <select className="input" value={req ? `${req.baseline_id}/${req.key}` : ""} onChange={(e) => pick(e.target.value)}>
            <option value="">연결하지 않음</option>
            {home.requirements.map((r) => <option key={`${r.baseline_id}/${r.key}`} value={`${r.baseline_id}/${r.key}`}>{r.board} {r.board_rev} · {r.key} {r.title}{r.value && ` · ${r.value}`}{r.tolerance && ` ${r.tolerance}`}</option>)}
          </select>
          {req && <small>요구 문장: {[req.value, req.tolerance, req.condition].filter(Boolean).join(" · ") || "값 없음"}. 허용 범위는 아래에 숫자로 적어 주세요.</small>}</label>
        {FIELDS.filter((f) => !f.only || f.only === b.quantity).map((f) => (
          <label key={f.key} className={f.wide ? "wide" : ""}><span className="label">{f.label}</span>
            <input className="input" value={String(b[f.key] ?? "")} placeholder={f.hint} maxLength={f.key === "hex_sha256" ? 64 : 120}
              disabled={f.key === "test_no" && (!!plan || !!from)} onChange={(e) => set(f.key, e.target.value)} /></label>))}
        <label><span className="label">시간 열 단위</span>
          <select className="input" value={b.time_unit} onChange={(e) => set("time_unit", e.target.value)}>
            <option value="">열 제목에서 읽음</option>{["s", "ms", "us", "ns"].map((u) => <option key={u}>{u}</option>)}</select></label>
        <label><span className="label">최소 반복 횟수</span>
          <input className="input" type="number" min={1} max={1000} value={b.min_repeats} onChange={(e) => set("min_repeats", Number(e.target.value) || 1)} /></label>
        {from && <label className="wide"><span className="label">새 판을 여는 이유</span>
          <input className="input" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} placeholder="예: 상한을 기준서에 맞춰 조정" /></label>}
        <p className="wide sec-note">허용 범위는 양 끝을 포함합니다. 시간 열 제목에 단위가 없고 여기서도 정하지 않으면 계산하지 않습니다.</p>
      </form>
    </SheetDialog>
  );
}
