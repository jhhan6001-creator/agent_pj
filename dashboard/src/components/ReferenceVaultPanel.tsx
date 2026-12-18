// 코어 PR 2: 사내 기준 자료실 (🔒 팀장 전용)
// 4개 범주 카드(IAR 기준 ZIP · 회로 모음 · 실험 템플릿 · PPT 템플릿) · 업로드 · 공개 범위(팀원 읽기 전용) · 철회
// 업로드 파일은 로컬에서만 구조를 추출하며 외부 AI 로 보내지 않는다. 초기 상태는 비어 있다.
import { useCallback, useEffect, useRef, useState } from "react";
import { Download, Eye, EyeOff, Lock, RefreshCw, Trash2, Upload } from "lucide-react";
import { api, fmtTime, type VaultCategory, type VaultItem } from "../api/client";
import { Card, Empty } from "./ui";

export default function ReferenceVaultPanel({ toast }: { toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const [cats, setCats] = useState<VaultCategory[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<VaultItem | null>(null);

  const load = useCallback(() => {
    setBusy(true);
    api.vaultList().then((r) => setCats(r.categories)).catch((e) => toast(e.message, "err")).finally(() => setBusy(false));
  }, [toast]);
  useEffect(() => { load(); }, [load]);

  const openItem = async (id: string) => {
    try { setOpen(await api.vaultItem(id)); } catch (e: any) { toast(e.message, "err"); }
  };
  const toggleShare = async (it: VaultItem) => {
    const next = it.visibility === "lead_only" ? "team_readonly" : "lead_only";
    try {
      await api.vaultSetVisibility(it.vault_id, next);
      toast(next === "team_readonly" ? `${it.title}: 팀원 읽기 전용 공개` : `${it.title}: 팀장 전용으로 환원`, "ok");
      load();
      if (open?.vault_id === it.vault_id) openItem(it.vault_id);
    } catch (e: any) { toast(e.message, "err"); }
  };
  const revoke = async (it: VaultItem) => {
    if (!window.confirm(`「${it.title}」을(를) 철회합니다. 검색 색인이 즉시 삭제되며 되돌릴 수 없습니다.`)) return;
    try {
      await api.vaultRevoke(it.vault_id);
      toast(`${it.title}: 철회 완료`, "ok");
      if (open?.vault_id === it.vault_id) setOpen(null);
      load();
    } catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <div className="space-y-4">
      <Card title={<span className="flex items-center gap-2"><Lock className="h-4 w-4" /> 사내 기준 자료실 (🔒 팀장 전용)</span>}
        right={<button className="btn-ghost" onClick={load} disabled={busy}><RefreshCw className="h-4 w-4" /></button>}>
        <p className="mb-3 text-xs text-zinc-400">
          <span className="mr-2 rounded bg-amber-500/15 px-1.5 py-0.5 text-amber-300">🔒 팀장 전용 · 외부 AI 미전송</span>
          업로드 자료는 로컬에서 구조만 추출해 색인한다. 팀원 화면 · 에이전트 프롬프트에는 노출되지 않는다.
        </p>
        {!cats ? <Empty>불러오는 중</Empty> : (
          <div className="grid gap-3 md:grid-cols-2">
            {cats.map((c) => <CategoryCard key={c.category} cat={c} toast={toast} reload={load}
              onOpen={openItem} onToggle={toggleShare} onRevoke={revoke} />)}
          </div>
        )}
      </Card>
      {open && <ItemDetail item={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function CategoryCard({ cat, toast, reload, onOpen, onToggle, onRevoke }: {
  cat: VaultCategory; toast: (t: string, tone?: "info" | "ok" | "err") => void; reload: () => void;
  onOpen: (id: string) => void; onToggle: (it: VaultItem) => void; onRevoke: (it: VaultItem) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [uploading, setUploading] = useState(false);
  const [target, setTarget] = useState("");

  const pick = (vaultId = "") => { setTarget(vaultId); fileRef.current?.click(); };
  const onFile = async (f: File | undefined) => {
    if (!f) return;
    setUploading(true);
    try {
      const it = await api.vaultUpload(cat.category, f, title || f.name, "", target);
      toast(`${it.title}: rev ${it.current_rev} 등록 (${it.extraction_status})`, "ok");
      setTitle("");
      reload();
    } catch (e: any) { toast(e.message, "err"); }
    finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  return (
    <div className="rounded-lg border border-zinc-800 p-3">
      <div className="flex items-center gap-2">
        <h4 className="text-sm font-semibold text-zinc-100">{cat.label}</h4>
        <span className="text-xs text-zinc-500">{cat.accepts.join(" · ")}</span>
      </div>
      <p className="mt-1 text-xs text-zinc-400">{cat.guide}</p>
      <div className="mt-2 flex gap-2">
        <input className="input flex-1 text-xs" placeholder="자료 제목 (비우면 파일명)" value={title}
          onChange={(e) => setTitle(e.target.value)} />
        <button className="btn-primary text-xs" disabled={uploading} onClick={() => pick()}>
          <Upload className="h-3.5 w-3.5" /> {uploading ? "업로드 중" : "업로드"}
        </button>
        <input ref={fileRef} type="file" hidden accept={cat.accepts.join(",")} onChange={(e) => onFile(e.target.files?.[0])} />
      </div>
      {cat.empty ? <p className="mt-3 text-xs text-zinc-500">등록된 자료 없음</p> : (
        <ul className="mt-3 space-y-1.5">
          {cat.items.map((it) => (
            <li key={it.vault_id} className="flex items-center gap-2 text-xs">
              <button className="truncate text-left text-zinc-200 hover:underline" onClick={() => onOpen(it.vault_id)}>
                {it.title}
              </button>
              <span className="text-zinc-500">rev {it.current_rev}</span>
              {it.visibility === "team_readonly" &&
                <span className="rounded bg-sky-500/15 px-1 text-sky-300">팀원 읽기 전용</span>}
              {it.extraction_status !== "extracted" &&
                <span className="rounded bg-amber-500/15 px-1 text-amber-300">추출 {it.extraction_status}</span>}
              <span className="ml-auto flex items-center gap-1.5">
                <button title="새 개정 업로드" className="text-zinc-400 hover:text-zinc-100" onClick={() => pick(it.vault_id)}>
                  <Upload className="h-3.5 w-3.5" />
                </button>
                <a title="원본 다운로드" className="text-zinc-400 hover:text-zinc-100" href={api.vaultDownloadUrl(it.vault_id)}>
                  <Download className="h-3.5 w-3.5" />
                </a>
                <button title={it.visibility === "lead_only" ? "팀원 읽기 전용으로 공개" : "팀장 전용으로 환원"}
                  className="text-zinc-400 hover:text-zinc-100" onClick={() => onToggle(it)}>
                  {it.visibility === "lead_only" ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                </button>
                <button title="철회" className="text-zinc-400 hover:text-rose-400" onClick={() => onRevoke(it)}>
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ItemDetail({ item, onClose }: { item: VaultItem; onClose: () => void }) {
  const m = item.manifest || {};
  const summary: [string, string][] = [];
  if (Array.isArray(m.projects)) {
    for (const p of m.projects) {
      for (const [cfg, c] of Object.entries<any>(p.per_config || {})) {
        summary.push([`${p.path} · ${cfg}`, `디바이스 ${c.device || "미확인"} · 매크로 ${(c.defines || []).length}개 · ICF ${c.linker_icf || "없음"}`]);
      }
    }
  }
  if (Array.isArray(m.refdes)) summary.push(["부품 기호", `${m.refdes.length}개`]);
  if (Array.isArray(m.nets)) summary.push(["넷", `${m.nets.length}개`]);
  if (Array.isArray(m.sheets)) for (const s of m.sheets) summary.push([`시트 ${s.name}`, (s.headers || []).map((h: any) => h.text).join(", ")]);
  if (Array.isArray(m.fonts)) summary.push(["글꼴", m.fonts.join(", ") || "없음"]);
  return (
    <Card title={`${item.title} · rev ${item.current_rev}`}
      right={<button className="btn-ghost text-xs" onClick={onClose}>닫기</button>}>
      <dl className="grid grid-cols-[10rem_1fr] gap-x-3 gap-y-1 text-xs">
        <dt className="text-zinc-500">원본 파일</dt><dd className="text-zinc-200">{item.original_filename}</dd>
        <dt className="text-zinc-500">SHA-256</dt><dd className="font-mono text-zinc-400">{item.sha256.slice(0, 16)}…</dd>
        <dt className="text-zinc-500">추출 상태</dt><dd className="text-zinc-200">{item.extraction_status}</dd>
        {summary.map(([k, v]) => <FragmentRow key={k} k={k} v={v} />)}
      </dl>
      {(m.notes || []).length > 0 && <p className="mt-2 text-xs text-amber-300">{(m.notes as string[]).join(" · ")}</p>}
      {item.revisions && (
        <div className="mt-3 text-xs">
          <p className="mb-1 text-zinc-500">개정 이력</p>
          {item.revisions.map((r) => <p key={r.rev} className="text-zinc-400">rev {r.rev} · {r.uploaded_by} · {fmtTime(r.created_at)}</p>)}
        </div>
      )}
      {item.audit && (
        <div className="mt-3 text-xs">
          <p className="mb-1 text-zinc-500">감사 기록</p>
          {item.audit.map((a, i) => <p key={i} className="text-zinc-400">{fmtTime(a.created_at)} · {a.action} · {a.actor} · {a.detail}</p>)}
        </div>
      )}
    </Card>
  );
}

function FragmentRow({ k, v }: { k: string; v: string }) {
  return (<><dt className="text-zinc-500">{k}</dt><dd className="text-zinc-200">{v}</dd></>);
}
