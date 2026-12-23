// Platform 4.30.0 · 묻는 창 (ADR 050 · lib/ask.ts): PC 는 가운데 작은 창, 휴대폰은 엄지가 닿는 아래 시트.
//  Enter 는 초점이 놓인 단추다. 지우거나 끊는 일은 초점이 하지 않는 쪽에서 시작하므로 Enter 를 잘못 눌러도 안전하다
import { useId, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { currentAsk, dropAsk, onAsk, type Answer, type AskItem } from "../lib/ask";
import { useDialogFocus } from "../hooks/useDialogFocus";
import { useIsMobile } from "../hooks/useIsMobile";
import { useModalPresence } from "../lib/motion";
import MobileBottomSheet from "./MobileBottomSheet";

export default function AskHost() {
  const item = useSyncExternalStore(onAsk, currentAsk);
  return item && <AskDialog key={item.id} item={item} />;
}

function AskDialog({ item }: { item: AskItem }) {
  const { title, body, facts, field, danger = false } = item;
  const mobile = useIsMobile();
  const { state, close } = useModalPresence(() => dropAsk(item.id), mobile ? 500 : 180);
  const [value, setValue] = useState(field?.value ?? "");
  const [problem, setProblem] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const done = useRef(false);
  const id = useId();
  const answer = (a: Answer) => {
    if (done.current) return;
    if (a === "ok" && field && !field.readOnly) {
      const p = field.problem?.(value.trim()) ?? "";
      if (p) { setProblem(p); return; }
    }
    done.current = true;
    item.answer(a, value.trim()); // 답은 바로 전하고, 창은 그 뒤에 물러난다
    close();
  };
  useDialogFocus(box, { enabled: !mobile, onEscape: () => answer("close") });

  const text = (body || facts || field) && (
    <div className="ask-body">
      {body && <p id={`${id}b`}>{body}</p>}
      {facts && <dl className="ask-facts">{facts.map(([k, v, tone]) => <div key={k}><dt>{k}</dt><dd className={tone === "warn" ? "text-warn" : undefined}>{v}</dd></div>)}</dl>}
      {field && (
        <label className="block"><span className="label">{field.label}</span>
          <span className="flex items-center gap-2">
            <input className="input" data-autofocus autoFocus={mobile} value={value} readOnly={field.readOnly} placeholder={field.placeholder} inputMode={field.number ? "numeric" : undefined}
              aria-invalid={!!problem || undefined} aria-describedby={problem ? `${id}p` : undefined}
              onFocus={(e) => { if (field.readOnly) e.currentTarget.select(); }} onChange={(e) => { setValue(e.target.value); setProblem(""); }} />
            {field.unit && <span className="shrink-0 text-fg-muted">{field.unit}</span>}
          </span>
          {problem && <span id={`${id}p`} role="alert" className="mt-1 block text-aux text-danger">{problem}</span>}
        </label>
      )}
    </div>
  );
  const no = <button type="button" className="btn-ghost" data-autofocus={(danger && !field) || undefined} onClick={() => answer("no")}>{item.no ?? "취소"}</button>;
  const ok = <button type="submit" className={danger ? "btn-danger" : "btn-primary"} data-autofocus={(!danger && !field) || undefined}>{item.ok}</button>;
  const submit = (e: FormEvent) => { e.preventDefault(); answer("ok"); };

  if (mobile) return (
    <MobileBottomSheet open={state === "open"} onClose={() => answer("close")} title={title}>
      <form onSubmit={submit}>{text}<div className="ask-acts">{no}{ok}</div></form>
    </MobileBottomSheet>
  );
  return createPortal(
    <div data-state={state} className="scrim fixed inset-0 z-popover flex items-center justify-center bg-scrim/60 p-6"
      onMouseDown={(e) => { if (e.target === e.currentTarget) answer("close"); }}>
      <div ref={box} role={danger ? "alertdialog" : "dialog"} aria-modal="true" aria-labelledby={`${id}t`} aria-describedby={body ? `${id}b` : undefined} data-state={state}
        className="modal ask max-h-full overflow-y-auto rounded-2xl border border-line bg-surface-raised">
        <form onSubmit={submit}>
          <h2 id={`${id}t`} className="ask-t">{title}</h2>
          {text}
          <div className="ask-acts">{no}{ok}</div>
        </form>
      </div>
    </div>, document.body);
}
