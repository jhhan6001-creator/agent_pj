// Platform 1.21: 과제 저장과 Slack 알림 전달을 분리해 보여 준다.
// 저장은 끝났지만 Slack 전송이 실패한 알림만 모아 [알림만 재시도] — 과제 실행 · 승인은 다시 일으키지 않는다.
import { useCallback, useEffect, useState } from "react";
import { api, fmtTime, type SlackDelivery } from "../api/client";

export default function SlackDeliveryBar({ projectId, tick, toast }: {
  projectId: string; tick: number; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const [items, setItems] = useState<SlackDelivery[]>([]);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    if (!projectId) return;
    try {
      setItems((await api.notifications(projectId, "failed")).items.slice(0, 3));
    } catch {
      setItems([]);
    }
  }, [projectId]);
  useEffect(() => { load(); }, [load, tick]);

  const retry = async (n: SlackDelivery) => {
    if (!n.id) return;
    setBusy(n.id);
    try {
      const r = await api.retryNotification(n.id);
      toast(r.status === "sent" ? `${n.summary || "알림"}을 Slack 스레드에 다시 보냈습니다.` : `Slack 재전송 실패: ${r.last_error || r.status}`,
        r.status === "sent" ? "ok" : "err");
      await load();
    } catch (e: any) {
      toast(`Slack 재전송 실패: ${e.message}`, "err");
    } finally {
      setBusy("");
    }
  };

  if (!items.length) return null;
  return (
    <div className="mx-4 mt-3 space-y-1.5 rounded-lg border border-danger-icon/50 bg-danger-tint/30 p-2.5 text-xs text-danger">
      {items.map((n) => (
        <div key={n.id} className="flex flex-wrap items-center gap-2">
          <span className="font-medium">저장됨 · Slack 전송 실패</span>
          <span className="text-danger/80">{n.summary} · {n.created_at ? fmtTime(n.created_at) : ""}{n.last_error ? ` · ${n.last_error}` : ""}</span>
          <button className="btn-ghost ml-auto py-0.5 text-xs" disabled={busy === n.id} onClick={() => retry(n)}>
            {busy === n.id ? "보내는 중" : "알림만 재시도"}
          </button>
        </div>
      ))}
    </div>
  );
}
