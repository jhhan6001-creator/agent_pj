// Platform 4.85.0 · 개인방 자료 붙이기 · 내 AI 경로 고르기 · 참조한 자료 (RD-AX 5.0 작업 단위 06, ADR 085)
//  · 자료는 파일 단위로 상태를 보인다. 한 파일이 실패해도 방을 막지 않고 그 파일만 다시 올린다(4.3)
//  · 붙여 넣은 그림 · 표도 자료가 된다. 끌어 놓기 · 붙여 넣기 · 파일 고르기 모두 같은 길
//  · 경로: 내 AI 자동(기본) · 특정 내 모델 · 팀 경로(팀 사용량 차감, 방에서 동의). 못 쓰는 경로는 이유와 함께 보인다(4.4)
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { meAssets } from "../api/rooms";
import { ask } from "../lib/ask";
import {
  ACCEPT, actionLabel, assetTone, busyAsset, partialRef, precheck, refLine, routeUsedLine, sendTarget,
  type AiRoutes, type Asset, type AssetRef, type Issue, type TurnAsset,
} from "../lib/assets";
import { Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const readAsDataUrl = (f: Blob) => new Promise<string>((res, rej) => {
  const r = new FileReader();
  r.onload = () => res(String(r.result));
  r.onerror = () => rej(new Error("파일을 읽지 못했습니다."));
  r.readAsDataURL(f);
});

/** 이 작성창에 붙인 자료. roomId 가 없으면(새 대화) 첫 메시지 때 방에 붙는다 */
export function useAttachments(roomId: string, toast: Toast) {
  const [items, setItems] = useState<Asset[]>([]);
  const patch = (id: string, a: Partial<Asset>) => setItems((xs) => xs.map((x) => (x.asset_id === id ? { ...x, ...a } : x)));

  const upload = useCallback(async (files: File[] | FileList) => {
    for (const f of Array.from(files)) {
      const bad = precheck(f.name, f.size);
      const tmp = `up_${Math.random().toString(36).slice(2)}`;
      const shell = { asset_id: tmp, name: f.name, status: "uploading", status_label: "올리는 중", summary: "", kind_label: "" } as Asset;
      if (bad) { toast(bad, "err"); continue; }
      setItems((xs) => [...xs, shell]);
      try {
        const { asset } = await meAssets.upload(f.name || "붙여넣은 그림.png", await readAsDataUrl(f), roomId);
        setItems((xs) => xs.map((x) => (x.asset_id === tmp ? asset : x)));
      } catch (e: any) {
        patch(tmp, { status: "failed", status_label: "올리지 못함", summary: e.message, error: e.message });
      }
    }
  }, [roomId, toast]);

  const table = useCallback(async (text: string) => {
    try { const { asset } = await meAssets.table(text, roomId); setItems((xs) => [...xs, asset]); toast("붙여 넣은 표를 자료로 올렸습니다. 표 모양을 그대로 읽습니다.", "ok"); }
    catch (e: any) { toast(e.message, "err"); }
  }, [roomId, toast]);

  const retry = useCallback(async (id: string, f: File) => {
    const bad = precheck(f.name, f.size);
    if (bad) { toast(bad, "err"); return; }
    patch(id, { status: "uploading", status_label: "올리는 중", summary: "" });
    try { const { asset } = await meAssets.retry(id, f.name, await readAsDataUrl(f)); patch(id, asset); }
    catch (e: any) { patch(id, { status: "failed", status_label: "올리지 못함", summary: e.message }); }
  }, [toast]);

  const drop = useCallback(async (id: string) => {
    const a = items.find((x) => x.asset_id === id);
    setItems((xs) => xs.filter((x) => x.asset_id !== id));
    if (a && !id.startsWith("up_") && !a.room_id) meAssets.remove(id).catch(() => undefined); // 아직 방에 안 붙은 자료는 지운다
  }, [items]);

  // 검사 · 읽는 중인 자료만 다시 읽는다(화면이 닫혀도 서버는 이어서 읽는다)
  const waiting = items.filter((a) => (a.status === "checking" || a.status === "reading") && !a.asset_id.startsWith("up_")).map((a) => a.asset_id).join(",");
  useEffect(() => {
    if (!waiting) return;
    const t = window.setInterval(() => {
      for (const id of waiting.split(",")) meAssets.get(id).then(({ asset }) => patch(id, asset)).catch(() => undefined);
    }, 700);
    return () => window.clearInterval(t);
  }, [waiting]);

  return { items, upload, table, retry, drop, clear: () => setItems([]), busy: items.some(busyAsset) };
}
export type Attachments = ReturnType<typeof useAttachments>;

/** 작성창 위 자료 줄 + 숨은 파일 고르기 */
export function AttachBar({ att, pickRef }: { att: Attachments; pickRef: React.RefObject<HTMLInputElement | null> }) {
  const retryRef = useRef<HTMLInputElement>(null);
  const [retryId, setRetryId] = useState("");
  return (
    <>
      <input ref={pickRef} type="file" multiple accept={ACCEPT} hidden aria-hidden onChange={(e) => { if (e.target.files) void att.upload(e.target.files); e.target.value = ""; }} />
      <input ref={retryRef} type="file" accept={ACCEPT} hidden aria-hidden onChange={(e) => { const f = e.target.files?.[0]; if (f && retryId) void att.retry(retryId, f); e.target.value = ""; }} />
      {att.items.length > 0 && (
        <ul className="rooms-files" aria-label="붙인 자료">
          {att.items.map((a) => (
            <li key={a.asset_id} className="rooms-file" data-status={a.status}>
              <span className="rooms-file-n">{a.name}</span>
              <Word tone={assetTone(a.status)}>{a.status_label}</Word>
              {a.summary && <span className="rooms-file-s">{a.summary}</span>}
              <span className="rooms-file-a">
                {a.status === "failed" && !a.asset_id.startsWith("up_") && (
                  <button type="button" className="btn-quiet" onClick={() => { setRetryId(a.asset_id); retryRef.current?.click(); }}>이 파일만 다시 올리기</button>
                )}
                {a.has_display && <a className="btn-quiet" href={meAssets.fileUrl(a.asset_id, true)} target="_blank" rel="noreferrer">보기</a>}
                <button type="button" className="btn-quiet" aria-label={`${a.name} 빼기`} onClick={() => void att.drop(a.asset_id)}>빼기</button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** 붙여 넣기: 그림은 자료로, 탭으로 나뉜 여러 줄(표)은 표 자료로. 나머지 글은 그대로 입력창에 */
export function pasteHandler(att: Attachments, isTable: (t: string) => boolean) {
  return (e: React.ClipboardEvent) => {
    const files = Array.from(e.clipboardData.files || []).filter((f) => f.type.startsWith("image/"));
    if (files.length) { e.preventDefault(); void att.upload(files.map((f, i) => new File([f], f.name && f.name !== "image.png" ? f.name : `붙여넣은 그림 ${i + 1}.png`, { type: f.type }))); return; }
    const text = e.clipboardData.getData("text/plain");
    if (text && isTable(text)) { e.preventDefault(); void att.table(text); }
  };
}

/** 끌어 놓기 영역 */
export function DropZone({ att, children }: { att: Attachments; children: ReactNode }) {
  const [over, setOver] = useState(false);
  return (
    <div className="rooms-drop" data-over={over || undefined}
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { if (e.dataTransfer.files.length) { e.preventDefault(); setOver(false); void att.upload(e.dataTransfer.files); } }}>
      {children}
      {over && <p className="rooms-drop-hint" aria-hidden>여기에 놓으면 이 질문의 자료로 붙습니다</p>}
    </div>
  );
}

/** 내 AI 경로 고르기. 팀 경로는 동의를 받은 뒤 바꾼다 */
export function RouteChooser({ routes, mode, onChange, allowTeam }: {
  routes: AiRoutes | null; mode: string; onChange: (mode: string, consent?: boolean) => void; allowTeam: boolean;
}) {
  const modes = (routes?.modes ?? [{ id: "mine", label: "내 AI · 자동 선택", available: false, reason: "", reason_label: "", image_input: false }])
    .filter((m) => allowTeam || m.id !== "team");
  const pick = async (id: string) => {
    if (id === "team") {
      const ok = await ask({ title: "팀 경로로 바꿀까요?", ok: "팀 경로 쓰기",
        body: "이 방의 답은 팀 사용량에서 차감되는 팀 경로로 만듭니다. 그림을 읽을 수 있는 대신 질문 · 고른 자료가 팀 공용 모델로 갑니다. 언제든 내 연결로 되돌릴 수 있습니다." });
      if (ok) onChange(id, true);
      return;
    }
    onChange(id);
  };
  return (
    <label className="rooms-inline">내 AI
      <select className="input" value={mode} onChange={(e) => void pick(e.target.value)} aria-label="답을 보낼 경로">
        {modes.map((m) => <option key={m.id} value={m.id}>{m.label}{m.available ? "" : ` · ${m.reason_label || "지금 못 씀"}`}</option>)}
      </select>
    </label>
  );
}

/** 작성창 아래 한 줄: 어디로 무엇이 가는지 */
export function SendTarget({ routes, mode, files }: { routes: AiRoutes | null; mode: string; files: number }) {
  return <span className="rooms-note">{sendTarget(routes, mode, files)}</span>;
}

/** 보내기 전 고를 것(409) */
export function IssueBox({ issue, onChoose, onClose }: { issue: Issue; onChoose: (id: string) => void; onClose: () => void }) {
  return (
    <div className="rooms-conflict" role="alert">
      <p>{issue.message}</p>
      <span className="flex flex-wrap gap-2">
        {issue.options.map((o) => <button key={o.id} type="button" className="btn-ghost" onClick={() => onChoose(o.id)}>{o.label}</button>)}
        <button type="button" className="btn-quiet" onClick={onClose}>닫기</button>
      </span>
    </div>
  );
}

/** 질문에 붙인 자료(질문 말풍선 아래) */
export function TurnFiles({ assets }: { assets?: TurnAsset[] }) {
  if (!assets?.length) return null;
  return (
    <ul className="rooms-turn-files" aria-label="붙인 자료">
      {assets.map((a) => <li key={a.asset_id}><Word tone="muted">{a.name}</Word>{a.send === "name" && <span className="rooms-note">이름만</span>}</li>)}
    </ul>
  );
}

/** 답의 경로 · 참조한 자료(읽은 범위) · 자료 빼고 다시 */
export function TurnRefs({ refs, route, busy, onExclude }: {
  refs?: AssetRef[]; route?: Parameters<typeof routeUsedLine>[0]; busy: boolean; onExclude: (ids: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const line = routeUsedLine(route);
  const part = (refs ?? []).filter(partialRef).length;
  return (
    <>
      {line && <p className="rooms-route">답한 경로: {line}</p>}
      {refs && refs.length > 0 && (
        <div className="rooms-refs">
          <button type="button" className="btn-quiet" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            참조한 자료 {refs.length}{part ? ` · 일부만 읽음 ${part}` : ""}</button>
          {open && (
            <ul className="rooms-used">
              {refs.map((r) => (
                <li key={r.asset_id}>
                  <span className="min-w-0 flex-1"><strong>{r.name}</strong> · {refLine(r)}</span>
                  {r.status !== "deleted" && <a className="btn-quiet" href={meAssets.fileUrl(r.asset_id)} download>원본 열기</a>}
                  {r.status !== "deleted" && <button type="button" className="btn-quiet" disabled={busy} onClick={() => onExclude([r.asset_id])}>이 자료 빼고 다시</button>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </>
  );
}

/** 받지 못한 답의 복구 단추(11.6). 나중에 = 아무것도 하지 않음 */
export function RecoveryButtons({ actions, busy, onAction }: { actions?: string[]; busy: boolean; onAction: (id: string) => void }) {
  const acts = (actions ?? []).filter((a) => a !== "later");
  if (!acts.length) return null;
  return (
    <span className="rooms-recover">
      {acts.map((a) => <button key={a} type="button" className="btn-ghost" disabled={busy && a !== "connect"} onClick={() => onAction(a)}>{actionLabel(a)}</button>)}
    </span>
  );
}
