// v0.6 지식창고(RAG) 현황과 정화
//  4.30.0 (ADR 050): 위 = 어디에 얼마나 있나(사내 공용 · 과제 · 직군, 세 칸이 같은 자로 견준다), 아래 = 고른 분류의 색인과 읽는 칸.
//   검색에서 빼기 · 다시 넣기는 되돌릴 수 있으므로 스위치 하나, 되돌릴 수 없는 영구 삭제만 확인을 받는다 (1.7.0 용어: 격리 → 검색 제외)
import { useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Save, Trash2, X } from "lucide-react";
import { IconRefresh } from "./icons/AxIcons";
import { api, DISCIPLINE_LABEL, fmtDay, fmtTime, type Project, type RagCatalogDoc, type RagChunk, type RagStats } from "../api/client";
import ActionButton from "./ActionButton";
import AdaptiveInspector from "./AdaptiveInspector";
import { Bars } from "./Gauges";
import StatStrip from "./StatStrip";
import { Card, Dots, Empty, Word } from "./ui";
import { useAuth } from "../context/AuthContext";
import { useMedia } from "../hooks/useIsMobile";
import { ask } from "../lib/ask";

const TIERS = ["company", "project", "domain"] as const;

export default function RagCategoryMap({ tick, projects, toast, extra }: {
  tick: number; projects: Project[]; toast: (t: string, tone?: "info" | "ok" | "err") => void; /** 머리줄 오른쪽에 함께 둘 것(시험 자료 포함) */ extra?: ReactNode;
}) {
  const { can } = useAuth();
  const split = useMedia("(min-width: 1280px)");
  const [stats, setStats] = useState<RagStats | null>(null);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<{ tier: string; category: string } | null>(null);
  const [docs, setDocs] = useState<RagCatalogDoc[] | null>(null);
  const [openId, setOpenId] = useState("");

  const load = useCallback(async (sync = true): Promise<boolean> => {
    try { setStats(await api.ragStats(sync)); setErr(""); return true; } catch (e: any) { setErr(e.message); return false; }
  }, []);
  useEffect(() => { void load(true); }, [load]);
  useEffect(() => { if (tick) void load(false); }, [tick, load]);
  const loadDocs = useCallback(() => {
    if (sel) api.ragCatalog(sel.tier, sel.category).then(setDocs).catch((e) => toast(e.message, "err"));
  }, [sel, toast]);
  useEffect(() => { loadDocs(); }, [loadDocs, stats]);
  const pick = (tier: string, category: string) => {
    setOpenId(""); setDocs(null);
    setSel(sel?.tier === tier && sel.category === category ? null : { tier, category });
  };

  const setSearch = async (d: RagCatalogDoc, on: boolean) => {
    try { await api.ragAction(d.doc_id, on ? "restore" : "quarantine"); toast(on ? `AI 검색에 다시 넣었습니다: ${d.source_file}` : `AI 검색에서 뺐습니다: ${d.source_file}. 같은 자리에서 다시 켤 수 있습니다.`, "ok"); void load(false); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const remove = async (d: RagCatalogDoc) => {
    if (!(await ask({ title: `「${d.source_file}」을 영구 삭제할까요?`, body: "벡터 · 카탈로그 · 적재 기록이 모두 지워지며 되돌릴 수 없습니다. 검색에서만 빼려면 「AI 검색에 사용」을 끄세요.", ok: "영구 삭제", danger: true }))) return;
    try { const r = await api.ragAction(d.doc_id, "delete_permanent"); toast(`영구 삭제했습니다: ${d.source_file} (조각 ${r.deleted_chunks}개)`, "ok"); setOpenId(""); void load(false); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const setCategory = async (d: RagCatalogDoc, category: string) => {
    try { await api.ragCategory(d.doc_id, category); toast("분류를 바꿨습니다.", "ok"); void load(false); } catch (e: any) { toast(e.message, "err"); }
  };
  const projName = (id: string) => (id === "GLOBAL" ? "공용" : projects.find((p) => p.project_id === id)?.project_name ?? "제목 미정 과제");
  const meta = (d: RagCatalogDoc) => <Dots items={[projName(d.project_id), DISCIPLINE_LABEL[d.domain] ?? d.domain, `조각 ${d.chunk_count}개`, `검색 ${d.hit_count}회`]} />;

  const maxDocs = Math.max(1, ...(stats?.cells.map((c) => c.docs) ?? [1]));
  const editable = can("edit_delete_rag");
  const open = docs?.find((d) => d.doc_id === openId) ?? (split ? docs?.[0] : undefined) ?? null;
  const reader = open && <Chunks key={open.doc_id} doc={open} editable={editable} toast={toast} />;
  const tools = open && stats && (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <select className="input w-32 text-sm" aria-label="분류" value={open.category} disabled={!editable} onChange={(e) => void setCategory(open, e.target.value)}>
        {Object.entries(stats.categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <label className="flex cursor-pointer items-center gap-2 text-sm text-fg-secondary">
        <button role="switch" aria-checked={open.status !== "quarantined"} aria-label="AI 검색에 쓰기" disabled={!editable} className="switch" onClick={() => void setSearch(open, open.status === "quarantined")}><span className="switch-thumb" aria-hidden /></button>AI 검색에 쓰기
      </label>
      {editable && <button className="btn-quiet ml-auto" onClick={() => void remove(open)}><Trash2 className="h-4 w-4" />영구 삭제</button>}
    </div>
  );

  return (
    <div className="space-y-5">
      <Card title="지식창고" right={<>{extra}<ActionButton icon={<IconRefresh className="h-4 w-4" />} done="맞춤" onAction={() => load(true)}>Qdrant 동기화</ActionButton></>}>
        {err ? <Empty art="offline" compact title="지식창고를 읽지 못했습니다">{err}</Empty> : !stats ? <Empty compact>불러오는 중입니다.</Empty> : stats.total.docs === 0 ? (
          <Empty art="artifacts" title="아직 지식창고에 문서가 없습니다">
            Slack 과제 채널에 PDF · PPTX를 올리고 <code>@AI팀장</code> 을 부르면 자동으로 들어옵니다. 사내 공용 자료는 <code>python scripts/ingest_company_kb.py</code> 로 한 번에 넣습니다.
            {stats.sync?.error && <span className="block text-danger">RAG 서버에 연결하지 못했습니다: {stats.sync.error}</span>}
          </Empty>
        ) : (
          <>
            <StatStrip label="지식창고 합계" band items={[
              { key: "docs", label: "문서", value: stats.total.docs, unit: "건" },
              { key: "chunks", label: "나눠 담은 조각", value: stats.total.chunks, unit: "개", title: "검색은 문서를 나눈 조각(청크) 단위로 합니다" },
              { key: "hits", label: "AI가 찾아 쓴 횟수", value: stats.total.hits, unit: "회" },
              { key: "off", label: "검색에서 뺀 문서", value: stats.total.quarantined, unit: "건" },
            ]} />
            <div className="cells border-t border-line" style={{ "--col": "15rem" } as CSSProperties}>
              {TIERS.map((t) => {
                const cells = stats.cells.filter((c) => c.tier === t).sort((a, b) => b.docs - a.docs);
                return (
                  <section key={t}>
                    <h3 className="cell-h">{stats.tier_labels[t]}<span className="num">{stats.tiers[t]?.docs ?? 0}건</span></h3>
                    {cells.length === 0 ? <p className="cell-note">아직 문서가 없습니다.</p> : (
                      <Bars label={`${stats.tier_labels[t]} 분류별 문서 수`} max={maxDocs} items={cells.map((c) => ({
                        key: c.category, value: c.docs, text: `${c.docs}건`, note: `검색 ${c.hits.toLocaleString()}`, on: sel?.tier === c.tier && sel.category === c.category, onPick: () => pick(c.tier, c.category),
                        name: <>{c.category_label}{c.quarantined > 0 && <small> {c.quarantined}건 제외</small>}</>,
                      }))} />
                    )}
                  </section>
                );
              })}
            </div>
          </>
        )}
      </Card>

      {sel && stats && (
        <Card className="archive" title={<>{stats.tier_labels[sel.tier]} · {stats.categories[sel.category] ?? sel.category} {docs && <span className="sec-n num">{docs.length}</span>}</>}
          right={<button className="btn-quiet !px-2" aria-label="문서 목록 닫기" onClick={() => { setSel(null); setOpenId(""); }}><X className="h-4 w-4" /></button>}>
          {!docs ? <Empty compact>불러오는 중입니다.</Empty> : docs.length === 0 ? <Empty compact>이 분류에는 문서가 없습니다.</Empty> : (
            <div className="archive-body">
              <ul className="shelf min-w-0">
                {docs.map((d) => (
                  <li key={d.doc_id} aria-current={open?.doc_id === d.doc_id ? "true" : undefined} className={open?.doc_id === d.doc_id ? "bg-accent-softer" : ""}>
                    <button type="button" className="shelf-open !grid-cols-[minmax(0,1fr)_auto]" onClick={() => setOpenId(d.doc_id)}>
                      <span className="min-w-0"><span className="shelf-title">{d.source_file}{open?.doc_id === d.doc_id && <span className="sr-only"> (선택됨)</span>}</span><span className="shelf-meta">{meta(d)}</span></span>
                      {d.status === "quarantined" ? <Word shape="idle">검색 제외</Word> : <span className="num text-xs text-fg-muted">{fmtDay(d.updated_at)}</span>}
                    </button>
                  </li>
                ))}
              </ul>
              {split && open && (
                <div className="archive-read">
                  <article className="reader" aria-label="문서 조각 읽기">
                    <header className="reader-head"><div className="min-w-0"><h3>{open.source_file}</h3><span className="shelf-meta">{meta(open)}<span className="num">{fmtTime(open.updated_at)} 갱신</span></span></div></header>
                    <div className="border-y border-line px-5 py-2">{tools}</div>
                    <div className="reader-body" tabIndex={0} role="region" aria-label={`${open.source_file} 조각`}>{reader}</div>
                  </article>
                </div>
              )}
            </div>
          )}
        </Card>
      )}
      {!split && (
        <AdaptiveInspector open={!!open} onClose={() => setOpenId("")} label="문서 조각 읽기" title={open?.source_file ?? ""} kicker={open ? <span className="shelf-meta">{meta(open)}</span> : undefined} bodyClass="" footer={tools}>
          {reader}
        </AdaptiveInspector>
      )}
    </div>
  );
}

/** 문서 하나를 나눈 조각들. 잘못 읽힌 글자는 그 자리에서 고치고, 저장하면 그 조각만 다시 색인한다 */
function Chunks({ doc, editable, toast }: { doc: RagCatalogDoc; editable: boolean; toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const [chunks, setChunks] = useState<RagChunk[] | null>(null);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    api.ragChunks(doc.doc_id).then((c) => { if (alive.current) setChunks(c); }).catch((e) => { toast(e.message, "err"); if (alive.current) setChunks([]); });
    return () => { alive.current = false; };
  }, [doc.doc_id, toast]);
  const drop = (id: string) => setEdit((e) => { const n = { ...e }; delete n[id]; return n; });
  const save = async (c: RagChunk): Promise<boolean> => {
    try { await api.ragUpdateChunk(doc.doc_id, c.chunk_id, edit[c.chunk_id]); setChunks(await api.ragChunks(doc.doc_id)); drop(c.chunk_id); return true; }
    catch (e: any) { toast(e.message, "err"); return false; }
  };
  if (!chunks) return <Empty compact>불러오는 중입니다.</Empty>;
  if (!chunks.length) return <Empty compact>읽을 조각이 없습니다.</Empty>;
  return (
    <ul className="divide-y divide-line px-5 max-md:px-4">
      {chunks.map((c) => {
        const editing = c.chunk_id in edit;
        return (
          <li key={c.chunk_id} className="py-3">
            <div className="flex min-h-[2.4rem] items-center gap-3 text-xs text-fg-muted">
              <span className="num">{c.page_no}쪽 · 조각 {c.chunk_no}</span>
              {c.edited && <span className="num">{fmtTime(c.edited_at)} 고침</span>}
              {c.approval_status === "quarantined" && <Word shape="idle">검색 제외</Word>}
              {editable && !editing && <button className="btn-quiet -mr-2 ml-auto" onClick={() => setEdit({ ...edit, [c.chunk_id]: c.text })}>고치기</button>}
            </div>
            {editing ? (
              <div className="space-y-2">
                <textarea className="input h-40 text-sm" aria-label={`${c.page_no}쪽 조각 ${c.chunk_no} 고치기`} value={edit[c.chunk_id]} onChange={(e) => setEdit({ ...edit, [c.chunk_id]: e.target.value })} />
                <div className="flex justify-end gap-2">
                  <button className="btn-quiet" onClick={() => drop(c.chunk_id)}>취소</button>
                  <ActionButton className="btn-primary" icon={<Save className="h-4 w-4" />} done="저장됨" disabled={!edit[c.chunk_id]?.trim()} onAction={() => save(c)}>저장하고 다시 색인</ActionButton>
                </div>
              </div>
            ) : <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-fg-secondary">{c.text}</p>}
          </li>
        );
      })}
    </ul>
  );
}
