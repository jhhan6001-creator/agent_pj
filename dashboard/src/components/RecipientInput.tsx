// Platform 4.20.0 · 메일 받는 사람 · 참조 공용 입력
//  · 칸에 들어가면 최근 연락처(최대 5명), 이름을 치면 0.15초 뒤 등록 팀원과 내 주소록을 함께 찾는다
//  · 누르거나 ↑↓ + Enter 로 고른 사람만 지금 칸에 들어간다. 이름이 같은 사람을 대신 고르지 않는다
//  · 한글 조합 중의 Enter 는 고르지 않는다. 늦게 도착한 앞선 검색 결과는 버린다
//  · 4.97.0 (단위 19): 「ㅎㄱㄷ」처럼 초성으로도 찾는다(서버). 이름이 같은 사람은 「동명이인 N명」과 주소 · 팀으로 구별해 보인다
//  · 주소를 직접 써도 되고, 주소가 아닌 이름은 「확인 필요」로 남아 발송 전에 이 칸으로 돌아온다
import { forwardRef, useEffect, useId, useImperativeHandle, useRef, useState } from "react";
import { X } from "lucide-react";
import { api, type MailPerson } from "../api/client";
import { addRecipient, addressOf, splitRecipients } from "../lib/recipients";
import { Soft, Word } from "./ui";

export interface RecipientHandle {
  /** 쓰던 글을 정리한다. 주소면 칸에 넣고, 이름이면 초점을 돌려주고 false */
  settle: () => { value: string; ok: boolean };
}
type State = "idle" | "loading" | "ready" | "failed";

export default forwardRef<RecipientHandle, {
  label: string; /** 비워 둬도 되는 칸 */ optional?: boolean; value: string; onChange: (v: string) => void; otherLabel: string; otherValue: string;
  people: Map<string, MailPerson>; onPeople: (list: MailPerson[], domains: string[]) => void;
  startQuery?: string; placeholder?: string; onSync?: () => void; syncing?: boolean; synced?: number;
  /** 4.73.0 (COL-01): 다른 칸에 이미 있는 주소를 이 칸으로 옮길 때. 없으면 알리기만 한다 */
  onOtherChange?: (v: string) => void;
}>(function RecipientInput({ label, optional = false, value, onChange, otherLabel, otherValue, people, onPeople, startQuery = "", placeholder, onSync, syncing, synced = 0, onOtherChange }, ref) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const seq = useRef(0);
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [items, setItems] = useState<MailPerson[]>([]);
  const [book, setBook] = useState(true); // 내 주소록을 한 번이라도 가져왔는지
  const [state, setState] = useState<State>("idle");
  const [note, setNote] = useState("");
  const [moving, setMoving] = useState(""); // 다른 칸에 있어 옮길 수 있는 주소
  const tokens = splitRecipients(value ?? "");

  // 코파일럿이 이름만 넘겼으면(동명이인) 고를 목록을 바로 연다
  useEffect(() => { if (startQuery) { setText(startQuery); setOpen(true); input.current?.focus({ preventScroll: true }); } }, [startQuery]);

  useEffect(() => {
    if (!open) return;
    const mine = ++seq.current;
    setState("loading");
    setActive(-1);
    const t = window.setTimeout(() => {
      api.mailRecipients(text.trim()).then((r) => {
        if (mine !== seq.current) return;
        const got = r.items ?? [];
        setItems(got); setBook(!!r.synced); setState("ready");
        onPeople(got, r.org_domains ?? []);
      }).catch(() => { if (mine === seq.current) { setItems([]); setState("failed"); } });
    }, text.trim() ? 150 : 0);
    return () => { window.clearTimeout(t); seq.current += 1; };
  }, [text, open, synced]); // eslint-disable-line react-hooks/exhaustive-deps

  const put = (token: string, shown = token): string | null => {
    const r = addRecipient(value, token, otherValue);
    if (!r.added) {
      setNote(`${shown}님은 이미 ${r.reason === "other" ? otherLabel : label}에 있습니다.${r.reason === "other" && onOtherChange ? " 그대로 두거나 옮길 수 있습니다." : ""}`);
      setMoving(r.reason === "other" ? addressOf(token) : "");
      return null;
    }
    setNote(""); setMoving("");
    onChange(r.value);
    return r.value;
  };
  const pick = (p: MailPerson) => {
    put(p.email, p.name || p.email);
    setText(""); // 같은 칸에서 다음 사람을 바로 찾는다
    setActive(-1);
    input.current?.focus();
  };
  /** 직접 쓴 글: 주소들은 칸에 넣고 이름은 입력 칸에 그대로 둔다 */
  const takeTyped = (raw: string): { value: string; left: string } => {
    let v = value;
    const left: string[] = [];
    for (const t of splitRecipients(raw)) {
      if (!addressOf(t)) { left.push(t); continue; }
      const r = addRecipient(v, t, otherValue);
      if (!r.added) { setNote(`${addressOf(t)} 주소는 이미 ${r.reason === "other" ? otherLabel : label}에 있습니다.`); setMoving(r.reason === "other" ? addressOf(t) : ""); }
      v = r.value;
    }
    if (v !== value) onChange(v);
    setText(left.join(", "));
    return { value: v, left: left.join(", ") };
  };

  useImperativeHandle(ref, () => ({
    settle: () => {
      const got = takeTyped(text);
      const names = [...splitRecipients(got.value).filter((t) => !addressOf(t)), ...splitRecipients(got.left)];
      if (names.length) {
        setNote(`「${names.join(", ")}」의 메일 주소를 확인해 주세요. 목록에서 고르거나 주소를 입력하세요.`);
        input.current?.focus();
        setOpen(true);
      }
      return { value: got.value, ok: names.length === 0 };
    },
  }));

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) { setOpen(true); return; }
      if (items.length) setActive((a) => (e.key === "ArrowDown" ? (a + 1) % items.length : (a <= 0 ? items.length : a) - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (open && state === "ready" && items[active]) { pick(items[active]); return; }
      if (text.trim() && takeTyped(text).left) setNote("목록에서 고르거나 메일 주소를 입력해 주세요.");
    } else if ((e.key === "," || e.key === ";") && addressOf(text)) {
      e.preventDefault();
      takeTyped(text);
    } else if (e.key === "Escape" && open) {
      e.preventDefault(); // 목록만 닫고 메일 창은 그대로 둔다
      setOpen(false);
    } else if (e.key === "Backspace" && !text && tokens.length) {
      onChange(tokens.slice(0, -1).join(", "));
    }
  };

  const listId = `${id}-list`;
  const message = state === "failed" ? "연락처를 불러오지 못했습니다. 메일 주소를 직접 입력할 수 있습니다."
    : state === "ready" && !items.length ? (text.trim()
      ? `「${text.trim()}」에 맞는 연락처가 없습니다.${book ? "" : " 주소록을 아직 동기화하지 않았습니다."}`
      : "아직 연락처가 없습니다. 메일 주소를 직접 입력할 수 있습니다.")
      : state === "ready" && !book ? "등록 팀원만 보입니다. 주소록을 아직 동기화하지 않았습니다." : "";

  return (
    <div className="relative" onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) { setOpen(false); if (addressOf(text)) takeTyped(text); } }}>
      <label className="label" htmlFor={id}>{label}{optional && <span>선택</span>}</label>
      <div className="recipient-box input flex min-h-[2.5rem] flex-wrap items-center gap-1.5 py-1.5" onMouseDown={(e) => { if (e.target === e.currentTarget) { e.preventDefault(); input.current?.focus(); } }}>
        {tokens.map((t) => {
          const addr = addressOf(t);
          const p = people.get(addr);
          return (
            <span key={t} className="chip min-h-[2rem] max-w-full text-t5" data-tone={addr ? "neutral" : "warn"} title={addr || t}>
              <span className="truncate">{addr ? (p?.name ? `${p.name} · ${addr}` : t) : `${t} · 확인 필요`}</span>
              <button type="button" className="press -mr-1 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded hover:bg-surface-hover pointer-coarse-44" aria-label={`${p?.name || t} 빼기`}
                onClick={() => { onChange(tokens.filter((x) => x !== t).join(", ")); setNote(""); input.current?.focus(); }}>
                <X className="h-3.5 w-3.5" aria-hidden />
              </button>
            </span>
          );
        })}
        <input ref={input} id={id} role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" autoComplete="off"
          aria-activedescendant={open && active >= 0 ? `${id}-${active}` : undefined} aria-describedby={`${id}-note`}
          className="min-w-[5rem] flex-1 bg-transparent py-0.5 text-sm text-fg-strong outline-none placeholder:text-fg-subtle"
          data-autofocus={startQuery ? "" : undefined} value={text} placeholder={tokens.length ? "" : placeholder}
          onFocus={() => setOpen(true)} onClick={() => setOpen(true)} onKeyDown={onKeyDown}
          onChange={(e) => { setNote(""); setOpen(true); setText(e.target.value); }}
          onPaste={(e) => {
            const raw = e.clipboardData.getData("text");
            if (splitRecipients(raw).filter(addressOf).length) { e.preventDefault(); takeTyped(raw); }
          }} />
      </div>
      <p id={`${id}-note`} role="status" className={note ? "mt-1 text-t5 text-warn" : "sr-only"}>{note}
        {note && moving && onOtherChange && <button type="button" className="btn-quiet ml-1" onClick={() => {
          const keep = splitRecipients(otherValue).filter((t) => addressOf(t) !== moving);
          const from = splitRecipients(otherValue).find((t) => addressOf(t) === moving) ?? moving;
          onOtherChange(keep.join(", "));
          onChange([...tokens, from].join(", "));
          setNote(`${moving} 주소를 ${label} 칸으로 옮겼습니다.`); setMoving("");
        }}>{label} 칸으로 옮기기</button>}</p>
      {open && (
        <div className="absolute inset-x-0 top-full z-10 mt-1 overflow-hidden rounded-lg border border-line-strong bg-surface shadow-e3" data-recipient-list>
          <div className="flex items-center justify-between gap-2 px-3 pt-2 text-t5 text-fg-muted">
            <span>{text.trim() ? "팀원 · 내 주소록" : "최근 연락처"}</span>
            {state === "loading" && <span role="status">찾는 중</span>}
          </div>
          <ul id={listId} role="listbox" aria-label={`${label} 추천`} className="py-1" aria-busy={state === "loading"}>
            {items.map((p, i) => (
              <li key={p.email} id={`${id}-${i}`} role="option" aria-selected={i === active}
                className={`flex min-h-[44px] cursor-pointer items-center gap-2 px-3 py-1.5 ${i === active ? "bg-accent-soft" : "hover:bg-surface-hover"}`}
                onMouseDown={(e) => e.preventDefault()} onClick={() => pick(p)}>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-fg-strong">{p.name || p.email}</span>
                  <span className="block text-t5 text-fg-muted"><Soft>{p.email}</Soft></span>
                </span>
                {(p.team || p.role) && <span className="shrink-0 text-t5 text-fg-muted">{[p.team, p.role].filter(Boolean).join(" · ")}</span>}
                {!!p.same_name && <Word tone="warn">동명이인 {p.same_name}명</Word>}
                {p.external && <Word tone="warn">외부</Word>}
              </li>
            ))}
          </ul>
          {message && (
            <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-2 text-t5 text-fg-secondary">
              <span className="min-w-0 flex-1 break-keep">{message}</span>
              {!book && onSync && state === "ready" && (
                <button type="button" className="btn-quiet" disabled={syncing} onMouseDown={(e) => e.preventDefault()} onClick={onSync}>
                  {syncing ? "동기화 중" : "주소록 동기화"}</button>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
});
