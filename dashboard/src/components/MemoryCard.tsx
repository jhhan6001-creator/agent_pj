// Platform 4.85.0 · 답 아래의 기억 카드 (ADR 085)
//  · 「기억했습니다」는 서버가 저장한 뒤에만 나온다(memory 이벤트). 모델이 한 말로는 그리지 않는다
//  · 가르친 말은 바로 저장하고 [되돌리기]를 둔다. 답을 고쳐 준 말은 한 번 묻고, [기억하기]를 눌러야 저장된다
import { useState } from "react";
import { api, type CopilotMemory, type CopilotMemoryNews } from "../api/client";
import { memoryChanged, scopeUse } from "../lib/memory";
import { Word } from "./ui";

type State = { kind: CopilotMemoryNews["kind"] | "undone" | "declined"; memory: CopilotMemory; replaced?: string; back?: string };

export default function MemoryCard({ news, here, hereName, onOpen, toast }: {
  news: CopilotMemoryNews; /** 이 대화의 과제. 없으면 빈 값 */ here: string; hereName: string; onOpen: () => void;
  toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [s, setS] = useState<State>(news);
  const [busy, setBusy] = useState(false);
  const m = s.memory;
  const run = async (fn: () => Promise<State>) => {
    if (busy) return;
    setBusy(true);
    try { setS(await fn()); memoryChanged(); }
    catch (e: any) { toast(e.message || "처리하지 못했습니다.", "err"); }
    finally { setBusy(false); }
  };
  const accept = () => run(async () => api.acceptMemory(m.id));
  const decline = () => run(async () => { await api.declineMemory(m.id); return { ...s, kind: "declined" }; });
  const undo = () => run(async () => { const r = await api.undoMemory(m.id); return { ...s, kind: "undone", back: r.restored?.text }; });
  const use = (pid: string) => run(async () => ({ ...s, memory: await api.editMemory(m.id, { scope_project_id: pid }) }));

  return (
    <div className="cop-ask mem-card" data-memory={s.kind} role="group" aria-label={s.kind === "proposed" ? "기억할지 묻기" : "기억"}>
      <div role="status">
        {s.kind === "saved" && <Word tone="accent" shape="ok">기억했습니다</Word>}
        {s.kind === "same" && <Word>이미 기억하고 있습니다</Word>}
        {s.kind === "proposed" && <b>다음에도 이렇게 할까요?</b>}
        {s.kind === "undone" && <Word>{s.back ? "되돌리고 앞의 기억을 살렸습니다" : "되돌렸습니다. 기억하지 않습니다"}</Word>}
        {s.kind === "declined" && <Word>이번에만 적용합니다. 같은 말은 다시 묻지 않습니다</Word>}
      </div>
      {s.kind !== "declined" && <p data-off={(s.kind === "undone" && !s.back) || undefined}>{s.kind === "undone" && s.back ? s.back : m.text}</p>}
      {(s.kind === "saved" || s.kind === "same") && <small>{scopeUse(m)}{s.replaced && ` 앞의 기억 「${s.replaced}」 대신 둡니다.`}</small>}
      {s.kind === "proposed" && <small>기억하면 {scopeUse(m)}</small>}
      {s.kind === "proposed" && (
        <div className="cop-acts">
          <button type="button" className="btn-ghost" disabled={busy} onClick={accept}>기억하기</button>
          <button type="button" className="btn-quiet" disabled={busy} onClick={decline}>이번만</button>
        </div>
      )}
      {(s.kind === "saved" || s.kind === "same") && (
        <div className="cop-acts">
          {s.kind === "saved" && <button type="button" className="btn-quiet" disabled={busy} onClick={undo}>되돌리기</button>}
          {m.scope_project_id ? <button type="button" className="btn-quiet" disabled={busy} onClick={() => use("")}>모든 곳에서 쓰기</button>
            : here && <button type="button" className="btn-quiet" disabled={busy} title={hereName} onClick={() => use(here)}>이 과제에서만 쓰기</button>}
          <button type="button" className="btn-quiet" onClick={onOpen}>내 기억 보기</button>
        </div>
      )}
    </div>
  );
}
