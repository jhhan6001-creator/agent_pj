// v0.6 🔒 RAG DB 카테고리 현황 맵 & 정화 콘솔
// 사내 공용 / 프로젝트별 / 직군별 3개 영역 × 카테고리 카드(문서·청크·격리·히트)
// 카테고리 클릭 → 문서 목록 → [🔍 청크 열람/인라인 수정] [⚠️ 격리] [🗑️ 영구 삭제]
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Database, RefreshCw, RotateCcw, Save, Search, ShieldAlert, Trash2, X } from "lucide-react";
import { api, fmtTime, type Project, type RagCatalogDoc, type RagChunk, type RagStats } from "../api/client";
import { Card, Empty, GuideCard } from "./ui";
import { useAuth } from "../context/AuthContext";

const TIERS = ["company", "project", "domain"] as const;
const SEQ = "#338ced"; // 크기(문서 수) = 단일 색상 막대

export default function RagCategoryMap({ tick, projects, toast }: {
  tick: number; projects: Project[]; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const { can } = useAuth();
  const [stats, setStats] = useState<RagStats | null>(null);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<{ tier: string; category: string } | null>(null);
  const [docs, setDocs] = useState<RagCatalogDoc[]>([]);
  const [open, setOpen] = useState<RagCatalogDoc | null>(null);
  const [chunks, setChunks] = useState<RagChunk[] | null>(null);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const load = useCallback((sync = true) => {
    setBusy(true);
    api.ragStats(sync).then((s) => { setStats(s); setErr(""); }).catch((e) => setErr(e.message)).finally(() => setBusy(false));
  }, []);
  useEffect(() => { load(true); }, [load]);
  useEffect(() => { if (tick) load(false); }, [tick, load]);
  const loadDocs = useCallback(() => {
    if (!sel) return;
    api.ragCatalog(sel.tier, sel.category).then(setDocs).catch((e) => toast(e.message, "err"));
  }, [sel, toast]);
  useEffect(() => { loadDocs(); }, [loadDocs, stats]);

  const openDoc = async (d: RagCatalogDoc) => {
    setOpen(d); setChunks(null); setEdit({});
    try { setChunks(await api.ragChunks(d.doc_id)); } catch (e: any) { toast(e.message, "err"); setChunks([]); }
  };
  const action = async (d: RagCatalogDoc, a: "quarantine" | "restore" | "delete_permanent") => {
    const msg = a === "delete_permanent"
      ? `'${d.source_file}' 를 영구 삭제할까요?\n벡터·카탈로그·적재 기록이 모두 지워지며 되돌릴 수 없습니다.`
      : a === "quarantine" ? `'${d.source_file}' 를 격리할까요? AI 검색에서 즉시 제외됩니다. (나중에 복구 가능)` : null;
    if (msg && !window.confirm(msg)) return;
    try {
      const r = await api.ragAction(d.doc_id, a);
      toast(a === "delete_permanent" ? `영구 삭제: ${d.source_file} (${r.deleted_chunks}개 청크)` : a === "quarantine" ? `격리: ${d.source_file}` : `복구: ${d.source_file}`, "ok");
      if (open?.doc_id === d.doc_id && a === "delete_permanent") setOpen(null);
      load(false);
    } catch (e: any) { toast(e.message, "err"); }
  };
  const saveChunk = async (c: RagChunk) => {
    if (!open) return;
    try {
      await api.ragUpdateChunk(open.doc_id, c.chunk_id, edit[c.chunk_id]);
      toast("청크를 수정하고 다시 임베딩했습니다.", "ok");
      const next = { ...edit }; delete next[c.chunk_id]; setEdit(next);
      setChunks(await api.ragChunks(open.doc_id));
    } catch (e: any) { toast(e.message, "err"); }
  };
  const setCategory = async (d: RagCatalogDoc, category: string) => {
    try { await api.ragCategory(d.doc_id, category); toast("카테고리를 바꿨습니다.", "ok"); load(false); } catch (e: any) { toast(e.message, "err"); }
  };
  const projName = (id: string) => (id === "GLOBAL" ? "공용" : projects.find((p) => p.project_id === id)?.project_name ?? id);

  const maxDocs = Math.max(1, ...(stats?.cells.map((c) => c.docs) ?? [1]));
  const editable = can("edit_delete_rag");

  return (
    <div className="space-y-4">
      <Card title="RAG DB 카테고리 현황 맵" icon={<Database className="h-4 w-4 text-sky-400" />}
        right={
          <div className="flex items-center gap-3 text-xs font-normal text-slate-400">
            {stats && <>
              <span>문서 <b className="text-slate-100">{stats.total.docs}</b></span>
              <span>청크 <b className="text-slate-100">{stats.total.chunks.toLocaleString()}</b></span>
              <span className="flex items-center gap-1"><ShieldAlert className="h-3.5 w-3.5 text-amber-400" />격리 <b className="text-amber-200">{stats.total.quarantined}</b></span>
              <span>검색 히트 <b className="text-slate-100">{stats.total.hits.toLocaleString()}</b></span>
            </>}
            <button className="btn-ghost py-0.5 text-xs" onClick={() => load(true)} disabled={busy}>
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />Qdrant 동기화
            </button>
          </div>
        }>
        {err ? <Empty>{err}</Empty> : !stats ? <Empty>불러오는 중…</Empty> : stats.total.docs === 0 ? (
          <GuideCard icon="📚" title="아직 지식창고(RAG)에 문서가 없습니다">
            <div>Slack 과제 채널에 PDF/PPTX 를 첨부해 <code>@AI팀장</code> 을 멘션하면 자동으로 등록됩니다.</div>
            <div>사내 공용 자료는 <code>python scripts/ingest_company_kb.py</code> 로 한 번에 적재하세요.</div>
            {stats.sync?.error && <div className="text-rose-300">RAG 서버 연결 실패: {stats.sync.error}</div>}
          </GuideCard>
        ) : (
          <div className="grid gap-3 p-4 lg:grid-cols-3">
            {TIERS.map((t) => {
              const cells = stats.cells.filter((c) => c.tier === t).sort((a, b) => b.docs - a.docs);
              const tot = stats.tiers[t];
              return (
                <section key={t} className="rounded-xl border border-slate-800 bg-slate-950/50 p-3">
                  <div className="mb-2 flex items-baseline gap-2">
                    <h3 className="text-sm font-semibold text-slate-100">{stats.tier_labels[t]}</h3>
                    <span className="ml-auto text-xs text-slate-400">{tot ? `${tot.docs}건 · ${tot.chunks.toLocaleString()}청크` : "0건"}</span>
                  </div>
                  {cells.length === 0 ? <div className="py-4 text-center text-xs text-slate-600">문서 없음</div> : (
                    <ul className="space-y-1.5">
                      {cells.map((c) => {
                        const active = sel?.tier === c.tier && sel.category === c.category;
                        return (
                          <li key={c.category}>
                            <button onClick={() => { setSel(active ? null : { tier: c.tier, category: c.category }); setOpen(null); }}
                              title={`${c.category_label}: 문서 ${c.docs} · 청크 ${c.chunks} · 격리 ${c.quarantined} · 히트 ${c.hits}`}
                              className={`w-full rounded-lg px-2 py-1.5 text-left transition hover:bg-slate-800/80 ${active ? "bg-slate-800 ring-1 ring-sky-500/60" : ""}`}>
                              <div className="flex items-center gap-2 text-xs">
                                <span className="text-slate-200">{c.category_label}</span>
                                {c.quarantined > 0 && <span className="flex items-center gap-0.5 text-amber-300"><AlertTriangle className="h-3 w-3" />격리 {c.quarantined}</span>}
                                <span className="ml-auto font-mono text-slate-300">{c.docs}건</span>
                              </div>
                              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-800">
                                <div className="h-full rounded-full" style={{ width: `${Math.max(4, (c.docs / maxDocs) * 100)}%`, background: SEQ }} />
                              </div>
                              <div className="mt-0.5 flex justify-between text-[10px] text-slate-500">
                                <span>청크 {c.chunks.toLocaleString()}</span><span>히트 {c.hits.toLocaleString()}</span>
                              </div>
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </section>
              );
            })}
          </div>
        )}
      </Card>

      {sel && stats && (
        <Card title={`${stats.tier_labels[sel.tier]} · ${stats.categories[sel.category] ?? sel.category} 문서 (${docs.length})`}
          icon={<Search className="h-4 w-4 text-sky-400" />}
          right={<button className="text-slate-500 hover:text-slate-200" onClick={() => setSel(null)}><X className="h-4 w-4" /></button>}>
          {docs.length === 0 ? <Empty>문서가 없습니다.</Empty> : (
            <div className="max-h-96 overflow-y-auto">
              <table className="w-full">
                <thead className="sticky top-0 bg-slate-900"><tr>
                  <th className="th">문서</th><th className="th">과제/도메인</th><th className="th">분류</th>
                  <th className="th text-right">청크</th><th className="th text-right">히트</th><th className="th">상태</th><th className="th" />
                </tr></thead>
                <tbody>
                  {docs.map((d) => (
                    <tr key={d.doc_id} className={`border-t border-slate-800 ${open?.doc_id === d.doc_id ? "bg-slate-800/40" : ""}`}>
                      <td className="td">{d.source_file}<div className="text-[11px] text-slate-500">{fmtTime(d.updated_at)}</div></td>
                      <td className="td text-xs text-slate-400">{projName(d.project_id)} · {d.domain}</td>
                      <td className="td">
                        <select className="input w-28 py-0.5 text-xs" value={d.category} disabled={!editable} onChange={(e) => setCategory(d, e.target.value)}>
                          {Object.entries(stats.categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                        </select>
                      </td>
                      <td className="td text-right font-mono text-xs">{d.chunk_count}</td>
                      <td className="td text-right font-mono text-xs">{d.hit_count}</td>
                      <td className="td text-xs">{d.status === "quarantined"
                        ? <span className="flex items-center gap-1 text-amber-300"><AlertTriangle className="h-3.5 w-3.5" />격리됨</span>
                        : <span className="text-emerald-300">● 검색 중</span>}</td>
                      <td className="td">
                        <div className="flex justify-end gap-1">
                          <button className="btn-ghost py-0.5 text-xs" onClick={() => openDoc(d)}>🔍 청크 열람{editable ? "/수정" : ""}</button>
                          {editable && (d.status === "quarantined"
                            ? <button className="btn-ghost py-0.5 text-xs" onClick={() => action(d, "restore")}><RotateCcw className="h-3.5 w-3.5" />복구</button>
                            : <button className="btn-ghost py-0.5 text-xs text-amber-200" onClick={() => action(d, "quarantine")}>⚠️ 격리</button>)}
                          {editable && <button className="btn-danger py-0.5 text-xs" onClick={() => action(d, "delete_permanent")}><Trash2 className="h-3.5 w-3.5" />영구 삭제</button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {open && (
        <Card title={`청크 열람 · ${open.source_file}`} icon={<Search className="h-4 w-4 text-sky-400" />}
          right={<button className="text-slate-500 hover:text-slate-200" onClick={() => setOpen(null)}><X className="h-4 w-4" /></button>}>
          {chunks === null ? <Empty>불러오는 중…</Empty> : chunks.length === 0 ? <Empty>청크가 없습니다.</Empty> : (
            <ul className="max-h-[560px] divide-y divide-slate-800 overflow-y-auto">
              {chunks.map((c) => {
                const editing = c.chunk_id in edit;
                return (
                  <li key={c.chunk_id} className="px-4 py-3">
                    <div className="mb-1 flex items-center gap-2 text-[11px] text-slate-500">
                      <span className="rounded bg-slate-800 px-1.5 text-slate-300">p.{c.page_no} · #{c.chunk_no}</span>
                      {c.edited && <span className="text-sky-300">수정됨 {fmtTime(c.edited_at)}</span>}
                      {c.approval_status === "quarantined" && <span className="text-amber-300">격리</span>}
                      {editable && !editing && <button className="btn-ghost ml-auto py-0.5 text-xs" onClick={() => setEdit({ ...edit, [c.chunk_id]: c.text })}>인라인 수정</button>}
                    </div>
                    {editing ? (
                      <div className="space-y-2">
                        <textarea className="input h-40 font-mono text-xs" value={edit[c.chunk_id]} onChange={(e) => setEdit({ ...edit, [c.chunk_id]: e.target.value })} />
                        <div className="flex gap-2">
                          <button className="btn-primary py-1 text-xs" onClick={() => saveChunk(c)} disabled={!edit[c.chunk_id]?.trim()}><Save className="h-3.5 w-3.5" />저장 후 재임베딩</button>
                          <button className="btn-ghost py-1 text-xs" onClick={() => { const n = { ...edit }; delete n[c.chunk_id]; setEdit(n); }}>취소</button>
                        </div>
                      </div>
                    ) : <pre className="whitespace-pre-wrap break-words font-sans text-sm text-slate-300">{c.text}</pre>}
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}
