// Platform 4.30.0 · 입력자료 (ADR 050): AX 에게 먼저 읽힐 자료를 놓는 칸. 카드 전체가 놓는 자리이고, 분류와 설명은 필요한 사람만 편다.
//  올린 자료는 줄마다 「누가 · 언제 · 얼마나」와 AX 가 읽었는지를 한 낱말로 답한다. 읽지 못한 자료에만 색이 붙는다
import { useCallback, useEffect, useRef, useState } from "react";
import { Trash2 } from "lucide-react";
import { api, fmtNear, type ProjectInputItem } from "../api/client";
import { ask } from "../lib/ask";
import { AUTO_CAT, INPUT_CATS, inputCategory } from "../lib/inputs";
import { sizeText } from "../lib/library";
import { inputIcon } from "../lib/workIcons";
import { useIsMobile } from "../hooks/useIsMobile";
import { KindMark } from "./AgentMark";
import { IconUpload } from "./icons/AxIcons";
import { Disclosure, SkeletonRows } from "./motion";
import { PersonTag } from "./People";
import { Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

export default function InputShelf({ projectId, tick, toast }: { projectId: string; tick: number; toast: Toast }) {
  const mobile = useIsMobile();
  const [items, setItems] = useState<ProjectInputItem[]>();
  const [cat, setCat] = useState(AUTO_CAT);
  const [memo, setMemo] = useState("");
  const [busy, setBusy] = useState(0);
  const [over, setOver] = useState(false);
  const [all, setAll] = useState(false);
  const file = useRef<HTMLInputElement>(null);

  const load = useCallback(() => api.projectInputs(projectId).then((r) => setItems(r.items || [])).catch(() => setItems((x) => x ?? [])), [projectId]);
  useEffect(() => { void load(); }, [load, tick]);

  const upload = async (files: File[]) => {
    if (!files.length || busy) return;
    setBusy(files.length);
    let ok = 0;
    for (const f of files) {
      try { await api.uploadProjectInput(projectId, f, inputCategory(cat, f.name), memo.trim()); ok += 1; }
      catch (e: any) { toast(`「${f.name}」 자료를 올리지 못했습니다. ${e.message}`, "err"); }
    }
    if (ok) setMemo("");
    await load();
    setBusy(0);
  };
  const remove = async (i: ProjectInputItem) => {
    if (!(await ask({ title: `「${i.original_name}」 자료를 삭제할까요?`, body: "이 과제의 입력자료 목록과 AX가 읽는 근거에서 빠집니다.", ok: "삭제", danger: true }))) return;
    try { await api.deleteProjectInput(projectId, i.id); void load(); } catch (e: any) { toast(e.message, "err"); }
  };

  const max = mobile ? 3 : 6;
  const shown = all ? items : items?.slice(0, max);
  return (
    <section className="card intake" aria-label="입력자료" data-over={over || undefined}
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }}
      onDrop={(e) => { e.preventDefault(); setOver(false); void upload(Array.from(e.dataTransfer.files || [])); }}>
      <div className="sec-h"><h2>입력자료</h2>{!!items?.length && <span className="sec-n">{items.length}건</span>}</div>
      <div className="intake-drop">
        <p>{over ? "여기에 놓으면 올립니다" : mobile ? "사진, 도면, 논문, 측정 파일" : "이 칸에 파일을 끌어다 놓거나"}</p>
        <button type="button" className="btn-ghost" disabled={!!busy} onClick={() => file.current?.click()}><IconUpload className="h-4 w-4" />{busy ? `${busy}개 올리는 중` : "파일 고르기"}</button>
        <input ref={file} type="file" multiple className="sr-only" tabIndex={-1} aria-label="올릴 파일" onChange={(e) => { void upload(Array.from(e.target.files || [])); e.target.value = ""; }} />
      </div>
      <Disclosure className="intake-more" summary="분류와 설명 붙이기">
        <div className="intake-form">
          <label><span className="label">분류</span>
            <select className="input" value={cat} onChange={(e) => setCat(e.target.value)}>
              <option value={AUTO_CAT}>파일 종류로 자동 분류</option>
              {INPUT_CATS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select></label>
          <label><span className="label">설명</span><input className="input" value={memo} onChange={(e) => setMemo(e.target.value)} placeholder="예: 은사 전극 통전 기구 초안 도면 v1" /></label>
          <p>고른 값은 다음에 올리는 파일에 붙습니다. 파일 하나에 25MB까지 받습니다.</p>
        </div>
      </Disclosure>
      {!items ? <SkeletonRows rows={3} cols={[2, 10]} className="shelf-skel" /> : items.length === 0 ? (
        <p className="intake-none">회로도, 기구 사진, 도면, 논문, 측정 CSV를 먼저 올려 두면 AX가 리서치와 설계에 근거로 씁니다.</p>
      ) : (
        <ul className="intake-list">{shown!.map((i) => <Row key={i.id} i={i} onRemove={() => void remove(i)} />)}</ul>
      )}
      {items && items.length > max && <button type="button" className="intake-all" aria-expanded={all} onClick={() => setAll((v) => !v)}>{all ? "처음 몇 건만 보기" : `모두 보기 ${items.length}건`}</button>}
    </section>
  );
}

function Row({ i, onRemove }: { i: ProjectInputItem; onRemove: () => void }) {
  const unread = i.ai_status === "failed" || i.material?.status === "unread";
  const found = Object.entries(i.material?.measurements ?? {});
  return (
    <li>
      <KindMark icon={inputIcon(i.category)} size={30} title={i.category_label} />
      <div className="min-w-0">
        <a href={i.url_path} target="_blank" rel="noreferrer">{i.original_name}</a>
        <span className="shelf-meta">
          <PersonTag email={i.uploaded_by} name={i.uploaded_by_name} />
          <span className="num">{fmtNear(i.created_at)}</span>
          <span className="num">{sizeText(i.size_bytes)}</span>
          {unread ? <Word tone="warn" shape="warn">읽지 못함, 파일은 보관</Word> : i.ai_status === "indexing" ? <Word tone="run" shape="run">AX가 읽는 중</Word>
            : i.ai_status === "indexed" ? <span>지식창고에 등록됨</span> : i.ai_status === "text" ? <span>AX가 읽음</span> : i.ai_status === "stored" ? <span>근거 표에 연결됨</span> : null}
        </span>
        {i.memo && <p className="intake-memo">{i.memo}</p>}
        {i.material && !unread && (
          <Disclosure className="intake-read" summary={found.length ? `AX가 읽은 값 ${found.length}개` : "AX가 읽은 내용"}>
            {found.length > 0 && <dl>{found.map(([name, v]) => <div key={name}><dt>{name}</dt><dd>{v.value}<small>{v.cell}</small></dd></div>)}</dl>}
            {i.material.excerpt && <p className="whitespace-pre-wrap">{i.material.excerpt}</p>}
            <p className="text-fg-muted">자동으로 읽은 값이라 확인이 필요합니다. {i.material.range && <span className="num">읽은 범위 {i.material.range}</span>}</p>
          </Disclosure>
        )}
      </div>
      <button type="button" className="btn-quiet is-icon" title="삭제" aria-label={`${i.original_name} 삭제`} onClick={onRemove}><Trash2 className="h-4 w-4" strokeWidth={1.75} /></button>
    </li>
  );
}
