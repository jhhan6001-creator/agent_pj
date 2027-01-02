// Platform 4.100.0 · 작업을 마친 뒤 한 번 묻는 선호 후보 (5.0 단위 24, ADR 102)
//  같은 종류 최종본 4건 중 3건에서 같은 서식으로 고쳤을 때만 온다. 답하지 않으면 올리지 않는다. 내 설정 › 이력으로 배우기에 남는다
import { useState } from "react";
import { historyApi, type Answer, type HistoryCandidate } from "../api/historyLearning";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const SAY: Record<Answer, string> = {
  apply: "내 기억에 넣었습니다. 내 설정 › 내 기억에서 고치거나 지울 수 있습니다.",
  once: "이번만 그렇게 쓴 것으로 둡니다.", later: "7일 뒤 한 번 더 묻겠습니다.", discard: "묻지 않겠습니다.",
};

export default function HistoryAsk({ ask, onDone, toast }: { ask: HistoryCandidate; onDone: () => void; toast: Toast }) {
  const [busy, setBusy] = useState(false);
  const pick = async (a: Answer) => {
    if (busy) return;
    setBusy(true);
    try { await historyApi.answer(ask.id, a); toast(SAY[a], "ok"); onDone(); }
    catch (e: any) { toast(e.message || "처리하지 못했습니다.", "err"); }
    finally { setBusy(false); }
  };
  return (
    <div className="mt-2 border-t border-line pt-2" role="group" aria-label="다음에도 이렇게 할까요">
      <p className="break-keep text-t4">{ask.question}</p>
      <p className="text-t4-sub text-fg-muted">{ask.because}</p>
      <div className="mem-acts mt-1">
        <button type="button" className="btn-ghost" disabled={busy} onClick={() => void pick("apply")}>다음에도</button>
        <button type="button" className="btn-quiet" disabled={busy} onClick={() => void pick("once")}>이번만</button>
        <button type="button" className="btn-quiet" disabled={busy} onClick={() => void pick("later")}>나중에</button>
      </div>
    </div>
  );
}
