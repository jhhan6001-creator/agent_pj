import { useState } from "react";
import { api, type FileInfo } from "../api/client";
import { useAuth } from "../context/AuthContext";

export function PcFiles({pid,files}: {pid:string;files: FileInfo[]}) {
  const [rows,setRows]=useState<Awaited<ReturnType<typeof api.fileRevisions>>>();
  const [notice,setNotice]=useState("");
  const {can}=useAuth();
  const available=files.filter(f=>f.pc_file_id);
  const fail=(e:Error)=>setNotice(e.message);
  if (!available.length) return null;
  return <details className="rounded-xl border border-line p-4 text-sm">
    <summary className="cursor-pointer font-semibold">내 PC에서 열기 · 수정본 비교</summary>
    <p className="my-3 text-zinc-400">연결한 PC에서 열고 저장하세요. Connect에서 업로드를 승인하면 원본을 보존한 채 수정본이 추가됩니다.</p>
    {available.map(f=><div key={f.pc_file_id} className="flex items-center justify-between gap-2 py-1">
      <span className="truncate">{f.name}</span>
      <button className="shrink-0 text-sky-300" onClick={()=>api.openOnPc(pid,f.pc_file_id!).then(r=>setNotice(r.hostname+"에 열기를 요청했습니다.")).catch(fail)}>PC에서 열기</button>
    </div>)}
    <button className="my-3 rounded-lg border border-line px-3 py-1" onClick={()=>api.fileRevisions(pid).then(setRows).catch(fail)}>수정본 비교</button>
    {notice && <p role="status">{notice}</p>}
    {rows?.length===0 && <p>아직 올린 수정본이 없습니다.</p>}
    {rows?.map(r=><div key={r.revision} className="border-t border-line py-2">
      <a className="underline" href={`/api/projects/${encodeURIComponent(pid)}/files/revisions/${r.revision}/download`}>{r.name} · {r.revision.slice(0,8)}</a>
      <span> ({r.diff.bytes_delta>0?"+":""}{r.diff.bytes_delta} B)</span>
      {r.diff.conflict && <p className="text-amber-300">원본이 변경돼 자동으로 반영할 수 없습니다.</p>}
      {r.diff.changed_pages && <p>수정한 장 또는 시트 · {r.diff.changed_pages.join(", ")||"없음"}</p>}
      {r.diff.geometry && <p>
        외형 변화 {r.diff.geometry.bbox_delta_mm.map(n => n.toFixed(2)).join(" × ")} mm
        {" · "}부피 변화 {r.diff.geometry.volume_delta_mm3.toFixed(2)} mm³
      </p>}
      {r.diff.geometry_check && !r.diff.geometry && <p>형상 대조 대기 · CAD 결과 없음</p>}
      {r.diff.lines_delta != null && <p>코드 줄 수 변화 {r.diff.lines_delta} · 빌드 미실행</p>}
      {r.diff.lab && <details>
        <summary>수정본 측정 판정 · {r.diff.lab.status}</summary>
        <ul>{r.diff.lab.measurements.map(m=><li key={m.metric}>{m.metric} · {m.value} · {m.verdict}</li>)}</ul>
      </details>}
      {r.diff.candidates?.map((c,i)=><div key={i}>{c.node} · {String(c.before)} → {String(c.after)}{" "}
        {!r.diff.conflict && can("manage_artifacts") && <button className="text-sky-300" onClick={()=>api.acceptRevision(pid,r.revision,i).then(()=>setNotice("변경을 승인했습니다. 관련 검증을 다시 실행하세요.")).catch(fail)}>변경 승인</button>}
      </div>)}
    </div>)}
  </details>;
}
