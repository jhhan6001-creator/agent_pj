// Platform 4.30.0 · 부품 추천의 조건 (ADR 047 · 050): 전원과 LED 는 꼭, 나머지는 아는 만큼만. 단위는 칸 안에 있다
import { useId, useRef, useState, type FormEvent } from "react";
import { PART_GROUPS, partErrors } from "../../lib/bench";

export default function PartForm({ form, onChange, onRun, busy, action, primary, note }: {
  form: Record<string, string>; onChange: (f: Record<string, string>) => void; onRun: () => void; busy: boolean;
  /** 단추의 말 */ action: string; /** 지금 할 일이 이 단추일 때만 채운다 */ primary: boolean; note: string;
}) {
  const [tried, setTried] = useState(false);
  const box = useRef<HTMLFormElement>(null);
  const id = useId();
  const bad = tried ? partErrors(form) : {};
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const first = Object.keys(partErrors(form))[0]; // 화면에 놓인 차례의 첫 잘못
    setTried(true);
    if (first) box.current?.querySelector<HTMLInputElement>(`[name="${first}"]`)?.focus(); else onRun();
  };
  return (
    <form ref={box} className="part-form" onSubmit={send} noValidate aria-label="부품 추천 조건">
      {PART_GROUPS.map((g) => (
        <div key={g.name} className="part-group" role="group" aria-label={g.name} data-wide={g.fields.length > 2 || undefined}>
          <h3>{g.name}{!g.fields.some((f) => f.need) && <span> 선택</span>}</h3>
          {g.fields.map((f) => {
            const wrong = bad[f.key], at = `${id}${f.key}`;
            const input = <input id={at} name={f.key} className={`input${f.unit ? " num" : ""}`} inputMode={f.unit ? "decimal" : undefined} autoComplete="off" spellCheck={false} placeholder={f.hint}
              required={f.need} aria-invalid={!!wrong || undefined} aria-describedby={wrong ? `${at}-why` : undefined} value={form[f.key] ?? ""} onChange={(e) => onChange({ ...form, [f.key]: e.target.value })} />;
            return (
              <div key={f.key}>
                <label className="label" htmlFor={at}>{f.name}{!f.need && g.fields.some((x) => x.need) && <span> 선택</span>}</label>
                {f.unit ? <span className="goal-unit">{input}<span aria-hidden>{f.unit}</span></span> : input}
                {wrong && <small id={`${at}-why`}>{wrong}</small>}
              </div>
            );
          })}
        </div>
      ))}
      <div className="goal-end"><small>{note}</small><button type="submit" className={primary ? "btn-primary" : "btn-ghost"} disabled={busy}>{busy ? "고르는 중" : action}</button></div>
    </form>
  );
}
