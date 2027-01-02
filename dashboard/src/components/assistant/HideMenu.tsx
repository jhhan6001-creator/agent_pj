// Platform 4.71.0 · 제안 닫기 세 가지 (09장 3절, ADR 072)
//  [이번만 닫기] 같은 근거가 바뀔 때까지 · [내일 다시] 내일 09:00(한국시간)까지 · [이 종류 숨기기] 해제할 때까지.
//  서버에 남기므로 웹 · Slack · 휴대폰 어디서 받은 제안이든 같은 기한이 적용된다. 해제는 「비서 설정」의 숨긴 제안에서 한다.
import { useEffect, useId, useRef, useState, type KeyboardEvent as ReactKey } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { api, type HideMode, type NextActionItem } from "../../api/client";

const MODES: { id: HideMode; label: string; hint: string }[] = [
  { id: "once", label: "이번만 닫기", hint: "근거가 바뀌면 다시 보입니다" },
  { id: "until", label: "내일 다시", hint: "내일 오전 9시에 다시 보입니다" },
  { id: "kind", label: "이 종류 숨기기", hint: "비서 설정에서 해제할 때까지" },
];

export default function HideMenu({ item, onHidden, onError, className = "" }: {
  item: Pick<NextActionItem, "key" | "type" | "title" | "evidence" | "impression_id" | "project_id">;
  onHidden: (mode: HideMode) => void; onError?: (message: string) => void; className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState<{ top: number; right: number } | null>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => { const t = e.target as Node; if (!box.current?.contains(t) && !menu.current?.contains(t)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); box.current?.querySelector<HTMLButtonElement>("button")?.focus(); } };
    document.addEventListener("mousedown", off);
    document.addEventListener("keydown", esc);
    const shut = () => setOpen(false); // 화면이 움직이면 단추와 떨어지므로 닫는다
    window.addEventListener("scroll", shut, true);
    window.addEventListener("resize", shut);
    requestAnimationFrame(() => menu.current?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus());
    return () => { document.removeEventListener("mousedown", off); document.removeEventListener("keydown", esc);
      window.removeEventListener("scroll", shut, true); window.removeEventListener("resize", shut); };
  }, [open]);
  const choose = async (mode: HideMode) => {
    if (busy) return;
    setBusy(true);
    try {
      await api.assistantHide({ mode, suggestion_key: item.key, suggestion_type: item.type, evidence: item.evidence || item.key, label: item.title, via: "web" });
      if (mode === "kind") {
        // 종류를 숨긴 것은 그 종류의 유용성이 낮다는 뜻이라 종전 학습에도 남긴다. 나머지 둘은 가중치를 바꾸지 않는다
        void api.nextActionFeedback({ impression_id: item.impression_id, suggestion_key: item.key, suggestion_type: item.type, outcome: "not_needed", project_id: item.project_id }).catch(() => undefined);
      }
      setOpen(false);
      onHidden(mode);
    } catch (e) { onError?.((e as Error).message); } finally { setBusy(false); }
  };
  const move = (e: ReactKey<HTMLDivElement>) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const items = Array.from(menu.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? []);
    const i = items.indexOf(e.target as HTMLButtonElement);
    items[(i + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus();
  };
  return (
    <div ref={box} className={`pa-hide ${className}`}>
      <button type="button" aria-haspopup="menu" aria-expanded={open} aria-controls={id} aria-label="제안 닫기"
        title="이번만 닫기 · 내일 다시 · 이 종류 숨기기" className="pa-hide-btn" onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setAt({ top: r.bottom + 4, right: Math.max(8, window.innerWidth - r.right) }); setOpen(!open);
        }}>
        <X className="h-3.5 w-3.5" aria-hidden />
      </button>
      {open && at && createPortal(<div ref={menu} id={id} role="menu" aria-label="제안 닫는 방법" className="pa-hide-menu z-popover" style={{ top: at.top, right: at.right }} onKeyDown={move}>
        {MODES.map((m) => <button key={m.id} type="button" role="menuitem" disabled={busy} onClick={() => choose(m.id)}>
          <b>{m.label}</b><small>{m.hint}</small></button>)}
      </div>, document.body)}
    </div>
  );
}
