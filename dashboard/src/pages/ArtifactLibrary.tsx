// v0.6 세부 산출물 & 부분 공유함
// 카테고리 필터(전체 | 테스트 리포트 | 회로 | 펌웨어 | 기구 | 기획/PPT | 회의록) + 과제별 그룹핑
// create_partial_share 권한일 때만 체크박스 + [선택 항목 부분 공유 패키지 생성]
import { useEffect, useMemo, useState } from "react";
import { Copy, ExternalLink, FileText, Library as LibIcon, Link2, Lock, Trash2 } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, fmtTime, type Library, type LibraryItem, type Project, type ShareRow } from "../api/client";
import { HistoryButton } from "../components/ChangeHistory";
import { MadeByTag, PersonTag } from "../components/People";
import { ProjectThumb } from "../components/ProjectThumb";
import { SegTabs } from "../components/SegTabs";
import { Card, Empty } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { whenText } from "../lib/when";

const GROUP_ORDER = ["all", "test", "circuit", "firmware", "mechanical", "planning", "meeting", "other"];
const VIS: Record<string, { label: string; cls: string }> = {
  team: { label: "팀 공개", cls: "text-fg-muted" },
  lead_only: { label: "팀장 전용", cls: "text-warn" },
  shared_link: { label: "공유 링크", cls: "text-fg-secondary" },
};

export default function ArtifactLibrary({ projects, tick, toast, lockProject }: {
  projects: Project[]; tick: number; toast: (t: string, tone?: "info" | "ok" | "err") => void;
  lockProject?: string; // v0.7: 과제 워크스페이스 안에서는 그 과제만
}) {
  const { can } = useAuth();
  const [group, setGroup] = useState("all");
  const [pidState, setPid] = useState("");
  const pid = lockProject ?? pidState;
  const [lib, setLib] = useState<Library | null>(null);
  const [err, setErr] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [days, setDays] = useState(7);
  const [shares, setShares] = useState<ShareRow[]>([]);
  const [preview, setPreview] = useState<{ item: LibraryItem; content: string } | null>(null);

  const load = () => api.library(pid, "").then((l) => { setLib(l); setErr(""); }).catch((e) => setErr(e.message));
  const loadShares = () => { if (can("create_partial_share")) api.shares().then(setShares).catch(() => undefined); };
  useEffect(() => { load(); loadShares(); }, [pid, tick]); // eslint-disable-line react-hooks/exhaustive-deps

  const items = useMemo(() => (lib?.items ?? []).filter((i) => group === "all" || i.group === group), [lib, group]);
  const byProject = useMemo(() => {
    const m = new Map<string, LibraryItem[]>();
    for (const i of items) m.set(i.project_name, [...(m.get(i.project_name) ?? []), i]);
    return [...m.entries()];
  }, [items]);

  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const share = async () => {
    try {
      const r = await api.createShare(picked, title || "부분 공유 패키지", days);
      const url = `${window.location.origin}${r.url}`;
      try { await navigator.clipboard.writeText(url); } catch { /* ignore */ }
      toast(`공유 링크를 만들었습니다 (민감 정보 ${r.removed_sensitive_lines}줄 제외). 주소를 복사했습니다.`, "ok");
      setPicked([]); setTitle(""); loadShares(); load();
    } catch (e: any) { toast(e.message, "err"); }
  };
  const open = async (i: LibraryItem) => {
    try {
      const detail = await fetchDetail(i);
      setPreview({ item: i, content: detail || "(본문 미리보기가 없는 파일입니다. 파일 열기를 누르세요.)" });
    } catch (e: any) { toast(e.message, "err"); }
  };
  const setVis = async (i: LibraryItem, visibility: string) => {
    try { await api.setArtifactMeta(i.artifact_id, { visibility }); load(); } catch (e: any) { toast(e.message, "err"); }
  };

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="space-y-4">
        <Card title="세부 산출물 라이브러리" icon={<LibIcon className="h-4 w-4 text-fg-muted" />}
          right={lockProject === undefined ? (
            <select className="input w-52 py-0.5 text-xs font-normal" value={pid} onChange={(e) => setPid(e.target.value)}>
              <option value="">전체 과제</option>
              {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
            </select>
          ) : null}>
          <div className="border-b border-line px-4 py-2">
            <SegTabs label="산출물 분류" value={group} onChange={setGroup}
              items={GROUP_ORDER.map((g) => ({ id: g, label: g === "all" ? "전체" : lib?.groups[g] ?? g,
                badge: <span className="num text-fg-muted">{g === "all" ? lib?.items.length ?? 0 : lib?.counts[g] ?? 0}</span> }))} />
          </div>
          {err ? <Empty>{err}</Empty> : !lib ? <Empty>불러오는 중…</Empty> : items.length === 0 ? (
            <Empty art="artifacts">이 분류의 산출물이 없습니다. 계측 CSV 는 Antigravity 의 rd_lab_data 로 리포트를 만들면 자동 등록됩니다.</Empty>
          ) : (
            <div className="divide-y divide-line">
              {byProject.map(([name, list]) => (
                <section key={name} className="px-4 py-3">
                  <h3 className="mb-1.5 flex items-center gap-2 text-t5 font-semibold text-fg-secondary">
                    <ProjectThumb id={list[0].project_id} size={24} /><span className="min-w-0 break-keep">{name}</span><span className="num shrink-0 font-normal text-fg-muted">{list.length}건</span></h3>
                  {/* 4.15.0 10.3 directory: 이름 · 종류 · 판 · 갱신 색인 행, 고른 행은 글자와 색 둘 다로 표시 */}
                  <ul className="divide-y divide-line">
                    {list.map((i) => (
                      <li data-hl={`artifact-${i.artifact_id}`} key={i.artifact_id} aria-current={preview?.item.artifact_id === i.artifact_id ? "true" : undefined}
                        className={`flex items-center gap-2 rounded-md px-2 py-2 text-sm ${preview?.item.artifact_id === i.artifact_id ? "bg-accent-softer" : "hover:bg-surface-hover"}`}>
                        {lib.can_share && (
                          <input type="checkbox" className="h-4 w-4 accent-fg-subtle" checked={picked.includes(i.artifact_id)}
                            onChange={() => toggle(i.artifact_id)} aria-label="부분 공유 선택" />
                        )}
                        <FileText className="h-4 w-4 shrink-0 text-fg-subtle" />
                        <button className={`min-w-0 flex-1 truncate text-left text-fg-strong hover:underline ${preview?.item.artifact_id === i.artifact_id ? "font-semibold" : ""}`} onClick={() => open(i)}>
                          {i.title}{preview?.item.artifact_id === i.artifact_id && <span className="sr-only"> (선택됨)</span>}</button>
                        <MadeByTag by={i.made_by} className="hidden w-32 shrink-0 text-xs text-fg-muted md:inline-flex" />
                        <span className="tag hidden md:inline-flex">{i.sub_category}</span>
                        {lib.can_manage ? (
                          <select className="input h-8 w-auto px-2 py-0 text-xs" value={i.visibility}
                            onChange={(e) => setVis(i, e.target.value)} title="공개 범위">
                            {Object.entries(VIS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                          </select>
                        ) : <span className={`text-xs ${VIS[i.visibility]?.cls}`}>{i.visibility === "lead_only" && <Lock className="mr-0.5 inline h-3 w-3" />}{VIS[i.visibility]?.label}</span>}
                        {i.file_url && <a className="text-fg-muted hover:text-fg-secondary" href={i.file_url} target="_blank" rel="noreferrer" title="파일 열기"><ExternalLink className="h-4 w-4" /></a>}
                        <span className="num w-24 text-right text-xs text-fg-muted">{fmtTime(i.created_at).slice(0, 12)}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          )}
          {lib?.can_share && (
            <div className="sticky bottom-0 flex flex-wrap items-center gap-2 border-t border-line bg-surface px-4 py-3">
              <span className="text-xs text-fg-muted">선택 {picked.length}건</span>
              <input className="input w-64" placeholder="공유 제목 (예: RF 열 테스트 결과 공유)" value={title} onChange={(e) => setTitle(e.target.value)} />
              <select className="input w-24" value={days} onChange={(e) => setDays(Number(e.target.value))}>
                {[1, 7, 14, 30].map((d) => <option key={d} value={d}>{d}일</option>)}
              </select>
              <button className="btn-primary" disabled={picked.length === 0 || picked.length > 5} onClick={share}>
                <Link2 className="h-4 w-4" />선택 항목 부분 공유 패키지 생성
              </button>
              <span className="text-xs text-fg-muted">예산·원가·사업성 줄은 자동으로 빠집니다 (최대 5건).</span>
            </div>
          )}
        </Card>
      </div>

      <div className="space-y-4">
        {preview && (
          <Card title={preview.item.title} icon={<FileText className="h-4 w-4 text-fg-muted" />}
            right={<><HistoryButton entity="artifact" id={preview.item.artifact_id} title={preview.item.title} className="btn-ghost h-8 px-2 py-0 text-sm" icon />
              <button className="btn-ghost h-8 px-2.5 py-0 text-sm" onClick={() => setPreview(null)}>닫기</button></>}>
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-line px-4 py-2 text-xs text-fg-muted">
              {preview.item.made_by ? <MadeByTag by={preview.item.made_by} className="text-fg-secondary" /> : <span>만든 사람 기록 없음</span>}
              <span className="num">{whenText(preview.item.created_at)}</span></p>
            <div className="markdown max-h-[520px] overflow-y-auto px-4 py-2 text-sm">
              <ReactMarkdown remarkPlugins={[remarkGfm]}
                urlTransform={(u) => (preview.item.file_url && !/^(https?:|data:|\/)/.test(u) ? preview.item.file_url.replace(/[^/]+$/, encodeURIComponent(u)) : u)}>
                {preview.content}
              </ReactMarkdown>
            </div>
          </Card>
        )}
        {can("create_partial_share") && (
          <Card title={`공유 링크 (${shares.filter((s) => !s.revoked && !s.expired).length})`} icon={<Link2 className="h-4 w-4 text-fg-muted" />}>
            {shares.length === 0 ? <Empty>아직 만든 공유 링크가 없습니다.</Empty> : (
              <ul className="max-h-96 divide-y divide-line overflow-y-auto">
                {shares.map((s) => (
                  <li key={s.token} className={`px-4 py-2 text-sm ${s.revoked || s.expired ? "text-fg-subtle" : ""}`}>
                    <div className="flex items-center gap-2">
                      <span className="min-w-0 flex-1 truncate text-fg">{s.title}</span>
                      {!s.revoked && !s.expired && <>
                        <a className="text-fg-muted hover:text-fg-secondary" href={s.url} target="_blank" rel="noreferrer" title="열기"><ExternalLink className="h-4 w-4" /></a>
                        <button aria-label="주소 복사" className="text-fg-muted hover:text-fg-secondary" title="주소 복사"
                          onClick={() => navigator.clipboard?.writeText(`${window.location.origin}${s.url}`).then(() => toast("주소를 복사했습니다.", "ok"))}><Copy className="h-4 w-4" /></button>
                        <button aria-label="회수" className="text-fg-muted hover:text-danger" title="회수"
                          onClick={() => api.revokeShare(s.token).then(() => { toast("공유 링크를 회수했습니다.", "ok"); loadShares(); })}><Trash2 className="h-4 w-4" /></button>
                      </>}
                    </div>
                    <div className="mt-0.5 text-xs text-fg-muted">
                      {s.created_by && <><PersonTag email={s.created_by} className="text-fg-secondary" /> {whenText(s.created_at)} · </>}{s.artifact_ids.length}건 · 민감 {s.removed_lines}줄 제외 · {s.revoked ? "회수됨" : s.expired ? "만료" : `${fmtTime(s.expires_at).slice(0, 6)} 까지`}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        )}
      </div>
    </div>
  );
}

async function fetchDetail(i: LibraryItem): Promise<string> {
  const res = await fetch(`/api/projects/${encodeURIComponent(i.project_id)}/artifacts/${encodeURIComponent(i.artifact_id)}`, {
    headers: localStorage.getItem("rdax.devRole") ? { "X-Dev-Role": localStorage.getItem("rdax.devRole")! } : undefined,
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText);
  return (await res.json()).content ?? "";
}
