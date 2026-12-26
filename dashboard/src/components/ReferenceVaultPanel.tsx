// 코어 PR 2: 사내 기준 자료실 (팀장 전용)
//  업로드 파일은 이 PC 안에서만 구조를 추출하며 외부 AI 로 보내지 않는다. 처음에는 비어 있다.
//  4.30.0 (ADR 050): 갈래 넷을 위에서 아래로 놓고, 자료 한 줄을 열면 그 자리에서 추출 내용 · 공개 범위 · 새 개정 · 철회를 다룬다
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ChevronDown, Trash2 } from "lucide-react";
import { IconDownload, IconLock, IconRefresh, IconUpload } from "./icons/AxIcons";
import { api, fmtDay, fmtTime, type VaultCategory, type VaultItem } from "../api/client";
import ActionButton from "./ActionButton";
import LoadState, { LoadFail } from "./LoadState";
import { Fold } from "./motion";
import { Card, Dots, Word } from "./ui";
import { useArmed } from "../hooks/useArmed";
import { PersonTag } from "./People";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
/** 추출 결과. 다 읽었으면 아무 말도 하지 않는다 */
const EXTRACT: Record<string, string> = { partial: "일부만 읽음", failed: "읽지 못함", pending: "읽는 중" };
const ACTION: Record<string, string> = { upload: "처음 올림", upload_revision: "새 개정", visibility: "공개 범위 변경", revoke: "철회" };
const extractWord = (s: string) => (s === "extracted" ? null : <Word tone={s === "pending" ? "muted" : "warn"} shape={s === "pending" ? "idle" : "warn"}>{EXTRACT[s] ?? s}</Word>);

export default function ReferenceVaultPanel({ toast }: { toast: Toast }) {
  const [cats, setCats] = useState<VaultCategory[] | null>(null);
  const [lost, setLost] = useState("");
  const load = async (): Promise<boolean> => {
    setLost("");
    try { setCats((await api.vaultList()).categories); return true; }
    catch (e: any) { if (cats) toast(e.message, "err"); else setLost(e.message); return false; } // 보던 목록이 있으면 그대로 두고 알리기만 한다
  };
  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Card title={<span className="flex items-center gap-2.5">사내 기준 자료실 <Word tone="lead" className="font-semibold"><IconLock className="h-4 w-4" aria-hidden />팀장 전용</Word></span>}
      right={<ActionButton icon={<IconRefresh className="h-4 w-4" />} done="갱신됨" onAction={load}>새로 고침</ActionButton>}>
      <p className="px-5 pb-1 pt-3 text-sm text-fg-muted max-md:px-4">올린 자료는 이 PC 안에서만 구조를 읽어 색인합니다. 외부 AI와 에이전트 프롬프트로는 보내지 않고, 팀원에게는 읽기를 열어 준 자료만 보입니다.</p>
      {!cats ? <LoadState what="기준 자료 목록을" lost={lost} retry={load} cols={[14, 6, 4]} /> : cats.map((c) => <Category key={c.category} cat={c} toast={toast} reload={load} />)}
    </Card>
  );
}

function Category({ cat, toast, reload }: { cat: VaultCategory; toast: Toast; reload: () => Promise<boolean> }) {
  const file = useRef<HTMLInputElement>(null);
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState("");
  const [open, setOpen] = useState("");
  const pick = (vaultId = "") => { setTarget(vaultId); file.current?.click(); };
  const onFile = async (f: File | undefined) => {
    if (!f) return;
    setBusy(true);
    try {
      const it = await api.vaultUpload(cat.category, f, (target ? "" : title) || f.name, "", target);
      toast(it.extraction_status === "extracted" ? `올렸습니다: ${it.title} (개정 ${it.current_rev})` : `올렸지만 ${EXTRACT[it.extraction_status] ?? it.extraction_status}: ${it.title}`, it.extraction_status === "extracted" ? "ok" : "info");
      setTitle(""); setAdding(false);
      void reload();
    } catch (e: any) { toast(e.message, "err"); }
    finally { setBusy(false); if (file.current) file.current.value = ""; }
  };
  return (
    <section className="vault">
      <header>
        <div className="min-w-0"><h3>{cat.label}</h3><p>{cat.guide}</p></div>
        <button className="btn-ghost" aria-expanded={adding} disabled={busy} onClick={() => setAdding(!adding)}><IconUpload className="h-4 w-4" />{busy ? "올리는 중" : "올리기"}</button>
      </header>
      <Fold open={adding}>
        <div className="flex flex-wrap items-end gap-2 px-5 pb-4 max-md:px-4">
          <label className="block min-w-[14rem] flex-1"><span className="label">자료 이름</span><input className="input" placeholder="비워 두면 파일 이름을 씁니다" value={title} onChange={(e) => setTitle(e.target.value)} /></label>
          <button className="btn-primary" disabled={busy} onClick={() => pick()}>파일 고르기</button>
          <span className="w-full text-xs text-fg-muted">받는 형식: {cat.accepts.join(" · ")}</span>
        </div>
      </Fold>
      <input ref={file} type="file" hidden accept={cat.accepts.join(",")} onChange={(e) => void onFile(e.target.files?.[0])} />
      {cat.items.length > 0 && (
        <ul className="roster" style={{ "--cols": "minmax(0,1fr) auto auto" } as CSSProperties}>
          {cat.items.map((it) => (
            <li key={it.vault_id} data-open={open === it.vault_id || undefined}>
              <div className="roster-row">
                <div><b>{it.title}</b><small className="num"><Dots items={[`개정 ${it.current_rev}`, `${fmtDay(it.updated_at)} 갱신`]} /></small></div>
                <div className="flex flex-wrap items-center gap-x-4 md:justify-end">{extractWord(it.extraction_status)}<span className="text-fg-muted">{it.visibility === "team_readonly" ? "팀원도 읽음" : "팀장만"}</span></div>
                <button className="btn-quiet" aria-expanded={open === it.vault_id} aria-label={`${it.title} 자세히`} onClick={() => setOpen(open === it.vault_id ? "" : it.vault_id)}>자세히<ChevronDown className="roster-turn h-4 w-4" aria-hidden /></button>
              </div>
              <Fold open={open === it.vault_id} lazy><Detail it={it} busy={busy} toast={toast} reload={reload} onRevise={() => pick(it.vault_id)} /></Fold>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** 추출해 둔 구조를 이름 · 값 줄로 */
function facts(it: VaultItem): [string, ReactNode][] {
  const m = it.manifest || {};
  const out: [string, ReactNode][] = [["원본 파일", it.original_filename], ["SHA-256", <code key="sha">{it.sha256.slice(0, 16)}</code>]];
  for (const p of Array.isArray(m.projects) ? m.projects : []) {
    for (const [cfg, c] of Object.entries<any>(p.per_config || {})) out.push([`${p.path} · ${cfg}`, `디바이스 ${c.device || "미확인"} · 매크로 ${(c.defines || []).length}개 · ICF ${c.linker_icf || "없음"}`]);
  }
  if (Array.isArray(m.refdes)) out.push(["부품 기호", `${m.refdes.length}개`]);
  if (Array.isArray(m.nets)) out.push(["넷", `${m.nets.length}개`]);
  for (const s of Array.isArray(m.sheets) ? m.sheets : []) out.push([`시트 ${s.name}`, (s.headers || []).map((h: any) => h.text).join(", ")]);
  if (Array.isArray(m.fonts)) out.push(["글꼴", m.fonts.join(", ") || "없음"]);
  return out;
}

function Detail({ it, busy, toast, reload, onRevise }: { it: VaultItem; busy: boolean; toast: Toast; reload: () => Promise<boolean>; onRevise: () => void }) {
  const [item, setItem] = useState<VaultItem | null>(null);
  const [lost, setLost] = useState("");
  const [again, setAgain] = useState(0);
  const { armed, twice } = useArmed<"revoke">();
  useEffect(() => {
    let alive = true;
    setLost("");
    api.vaultItem(it.vault_id).then((r) => { if (alive) setItem(r); }).catch((e) => { if (alive) setLost(e.message); });
    return () => { alive = false; };
  }, [it.vault_id, it.current_rev, it.visibility, again]);
  const team = it.visibility === "team_readonly";
  const share = async () => {
    try { await api.vaultSetVisibility(it.vault_id, team ? "lead_only" : "team_readonly"); await reload(); } catch (e: any) { toast(e.message, "err"); }
  };
  const revoke = async () => {
    try { await api.vaultRevoke(it.vault_id); toast(`철회했습니다: ${it.title}`, "ok"); await reload(); } catch (e: any) { toast(e.message, "err"); }
  };
  const notes = (item?.manifest?.notes ?? []) as string[];
  // 올린 일 · 공개 범위 · 철회가 모두 기록에 있다. 기록을 남기기 전 자료만 개정 목록으로 대신한다
  const log: { at: string; what: string; who: string; detail?: string }[] = item?.audit?.length ? item.audit.map((a) => ({ at: a.created_at, what: ACTION[a.action] ?? a.action, who: a.actor, detail: a.detail }))
    : (item?.revisions ?? []).map((r) => ({ at: r.created_at, what: `개정 ${r.rev}`, who: r.uploaded_by }));
  return (
    <div className="roster-more">
      <dl className="facts">{facts(item ?? it).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      {notes.length > 0 && <p className="text-sm text-warn">{notes.join(" · ")}</p>}
      {lost && <LoadFail word="추출 내용과 기록을 불러오지 못했습니다" retry={() => setAgain(again + 1)}>{lost}</LoadFail>}
      <div className="roster-end !mt-0">
        <label className="flex cursor-pointer items-center gap-2 text-sm text-fg-secondary">
          <button role="switch" aria-checked={team} aria-label={`${it.title} 팀원도 읽기`} className="switch" onClick={() => void share()}><span className="switch-thumb" aria-hidden /></button>팀원도 읽을 수 있게 하기
        </label>
        <span>
          <button className={`btn-quiet ${armed ? "is-armed" : ""}`} title="검색 색인이 바로 지워지고 되돌릴 수 없습니다" onClick={twice("revoke", revoke)}><Trash2 className="h-4 w-4" />{armed ? "한 번 더 누르면 철회" : "철회"}</button>
          <a className="btn-quiet" href={api.vaultDownloadUrl(it.vault_id)}><IconDownload className="h-4 w-4" />원본 받기</a>
          <button className="btn-ghost" disabled={busy} onClick={onRevise}><IconUpload className="h-4 w-4" />새 개정 올리기</button>
        </span>
      </div>
      {log.length > 0 && <div><h4 className="part-h">기록</h4><ul className="log">{log.map((l, i) => <li key={i}><span className="num">{fmtTime(l.at)}</span><span>{l.what}</span><span className="flex min-w-0 flex-wrap items-center gap-x-2"><PersonTag email={l.who} className="text-fg-secondary" />{l.detail}</span></li>)}</ul></div>}
    </div>
  );
}
