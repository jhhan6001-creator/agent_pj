// Platform 4.30.0 · 펌웨어를 올릴 보드: MCU 와 핀 연결표 (ADR 046 · 050). 읽을 때는 표, 고칠 때만 입력칸이 된다
//  회로도와 대조하지 않은 핀이 하나라도 있으면 서버는 실행 파일을 만들지 않는다.
import { useState, type FormEvent } from "react";
import { Plus, Trash2 } from "lucide-react";
import type { FwBinding, FwBoard } from "../../api/client";
import { PIN_FUNCTION, pinSeen } from "../../lib/bench";
import { Word } from "../ui";

type Memory = Record<string, { flash_kb: number | null; ram_kb: number | null }>;
const NEW_PIN: FwBinding = { signal_id: "", pin: "", function: "gpio_in", resource: "", active_level: "", epistemic_state: "unverified" };
const LEVEL: Record<string, string> = { high: "High", low: "Low" };
const digital = (f: string) => ["gpio_in", "gpio_out", "exti"].includes(f);

export function PinTable({ board }: { board: FwBoard }) {
  return (
    <div className="m-table-wrap"><table className="m-cards m-pack bench-table">
      <caption className="sr-only">{board.board} 핀 연결표</caption>
      <thead><tr>{["신호", "핀", "기능", "자원", "활성 레벨", "회로도 대조"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
      <tbody>{board.bindings.map((b) => (
        <tr key={b.signal_id}>
          <td className="td"><b className="num">{b.signal_id}</b></td>
          <td className="td num" data-label="핀" data-head="">{b.pin || <i>없음</i>}</td>
          <td className="td" data-label="기능">{PIN_FUNCTION[b.function] ?? b.function}</td>
          <td className="td num" data-label="자원">{b.resource}</td>
          <td className="td" data-label="활성 레벨" data-say="">{b.active_level ? LEVEL[b.active_level] : digital(b.function) ? <Word tone="warn" shape="warn">미정</Word> : null}</td>
          <td className="td" data-label="회로도 대조" data-end="">{pinSeen(b) ? "대조함" : <Word tone="warn" shape="warn">대조 전</Word>}</td>
        </tr>
      ))}</tbody>
    </table></div>
  );
}

export function BoardForm({ name, board, parts, memory, functions, lead, onSave, onCancel }: {
  /** 이름이 정해진 보드. 비어 있으면 이름부터 적는다 */ name: string; board?: FwBoard; parts: string[]; memory?: Memory; functions: string[]; lead: boolean;
  onSave: (b: { board: string; mcu_part: string; bindings: FwBinding[]; pc_tests_allowed?: boolean }) => Promise<boolean>; onCancel?: () => void;
}) {
  const [title, setTitle] = useState(name);
  const [part, setPart] = useState(board?.mcu_part ?? "");
  const [rows, setRows] = useState<FwBinding[]>(board?.bindings.length ? board.bindings : [{ ...NEW_PIN }]);
  const [pc, setPc] = useState(board?.pc_tests_allowed ?? false);
  const [busy, setBusy] = useState(false);
  const set = (i: number, patch: Partial<FwBinding>) => setRows(rows.map((r, n) => (n === i ? { ...r, ...patch } : r)));
  const twice = (r: FwBinding) => !!r.pin && rows.filter((x) => x.pin === r.pin).length > 1;
  const kb = memory?.[part], used = rows.filter((r) => r.signal_id.trim());
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    await onSave({ board: title.trim(), mcu_part: part, bindings: used, ...(lead ? { pc_tests_allowed: pc } : {}) });
    setBusy(false);
  };
  return (
    <form className="board-form" onSubmit={submit} aria-label="보드 설정">
      <div className="board-top">
        {!name && <label><span className="label">보드 이름</span><input className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="예: 제어 보드 B" /></label>}
        <label><span className="label">MCU 형번</span>
          <select className="input" value={part} onChange={(e) => setPart(e.target.value)}><option value="" disabled>골라 주세요</option>{parts.map((p) => <option key={p}>{p}</option>)}</select>
          {kb?.flash_kb && <small className="num">Flash {kb.flash_kb} KB, RAM {kb.ram_kb} KB</small>}</label>
        <div><span className="label">PC 시험</span>
          <div className="switch-row"><button type="button" role="switch" aria-checked={pc} aria-label="서버에서 시험 코드 실행하기" disabled={!lead} className="switch" onClick={() => setPc(!pc)}><span className="switch-thumb" aria-hidden /></button>서버에서 시험 코드 실행하기</div>
          {!lead && <small>팀장이 정합니다</small>}</div>
      </div>
      <table className="pin-form">
        <caption>핀 연결표</caption>
        <thead><tr>{["신호", "핀", "기능", "자원", "활성 레벨", "회로도 대조"].map((h) => <th key={h}>{h}</th>)}<th><span className="sr-only">빼기</span></th></tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={i}>
            <td data-label="신호"><input className="input" aria-label={`${i + 1}번째 신호`} value={r.signal_id} onChange={(e) => set(i, { signal_id: e.target.value })} placeholder="SIG-BTN" /></td>
            <td data-label="핀"><input className="input num" aria-label={`${r.signal_id || `${i + 1}번째`} 핀`} aria-invalid={twice(r) || undefined} title={twice(r) ? "다른 신호와 같은 핀입니다" : undefined} value={r.pin} onChange={(e) => set(i, { pin: e.target.value.toUpperCase() })} placeholder="PA0" /></td>
            <td data-label="기능"><select className="input" aria-label={`${r.signal_id || `${i + 1}번째`} 기능`} value={r.function} onChange={(e) => set(i, { function: e.target.value })}>{functions.map((f) => <option key={f} value={f}>{PIN_FUNCTION[f] ?? f}</option>)}</select></td>
            <td data-label="자원"><input className="input num" aria-label={`${r.signal_id || `${i + 1}번째`} 자원`} value={r.resource} onChange={(e) => set(i, { resource: e.target.value.toUpperCase() })} placeholder={digital(r.function) ? "" : "TIMER2_CH0"} /></td>
            <td data-label="활성 레벨"><select className="input" aria-label={`${r.signal_id || `${i + 1}번째`} 활성 레벨`} value={r.active_level} onChange={(e) => set(i, { active_level: e.target.value as FwBinding["active_level"] })}>
              <option value="">{digital(r.function) ? "미정" : "해당 없음"}</option><option value="high">High</option><option value="low">Low</option></select></td>
            <td data-seen=""><label><input type="checkbox" checked={r.epistemic_state === "verified"} aria-label={`${r.signal_id || `${i + 1}번째`} 회로도와 대조함`} onChange={(e) => set(i, { epistemic_state: e.target.checked ? "verified" : "unverified" })} /><span>대조함</span></label></td>
            <td data-out=""><button type="button" className="btn-quiet is-icon" aria-label={`${r.signal_id || "빈 줄"} 빼기`} title="이 핀 빼기" onClick={() => setRows(rows.filter((_, n) => n !== i))}><Trash2 className="h-4 w-4" strokeWidth={1.75} /></button></td>
          </tr>
        ))}</tbody>
      </table>
      <button type="button" className="btn-quiet pin-add" onClick={() => setRows([...rows, { ...NEW_PIN }])}><Plus className="h-4 w-4" strokeWidth={1.75} />핀 추가</button>
      <div className="goal-end"><small>회로도와 대조한 핀에만 표시해 주세요. 대조하지 않은 핀이 있으면 실행 파일을 만들지 않습니다.</small>
        {onCancel && <button type="button" className="btn-ghost" disabled={busy} onClick={onCancel}>취소</button>}
        <button type="submit" className="btn-primary" disabled={busy || !title.trim() || !part}>{busy ? "저장하는 중" : "보드 저장"}</button></div>
    </form>
  );
}
