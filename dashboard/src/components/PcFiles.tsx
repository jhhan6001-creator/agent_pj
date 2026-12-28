// 연결한 PC 의 프로그램으로 산출물 파일을 열고, 저장해 올린 수정본을 원본과 견준다. 4.30.0: 줄 · 상태 글자 · 단추를 다른 목록과 같은 모양으로(ADR 050)
import { useState } from "react";
import { api, type FileInfo } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { sizeText } from "../lib/library";
import ActionButton from "./ActionButton";
import { IconCompare, IconDevice } from "./icons/AxIcons";
import { Word } from "./ui";

type Revision = Awaited<ReturnType<typeof api.fileRevisions>>[number];

export function PcFiles({ pid, files }: { pid: string; files: FileInfo[] }) {
  const [rows, setRows] = useState<Revision[]>();
  const [notice, setNotice] = useState("");
  const available = files.filter((f) => f.pc_file_id);
  const fail = (e: Error) => { setNotice(e.message); return false; };
  if (!available.length) return null;
  return (
    <details className="card pc-files">
      <summary className="sec-h"><h2>내 PC에서 고치기</h2><span className="sec-n">파일 {available.length}개</span></summary>
      <p className="measure px-5 pt-3 text-sm text-fg-muted max-md:px-4">연결한 PC의 프로그램으로 엽니다. 저장한 뒤 Connect에서 올리기를 승인하면 원본은 그대로 두고 수정본이 따로 쌓입니다.</p>
      <ul className="mt-2 divide-y divide-line border-t border-line">
        {available.map((f) => (
          <li key={f.pc_file_id} className="drow !flex-nowrap">
            <span className="min-w-0 flex-1 break-words">{f.name} <span className="num ml-2 text-t5 text-fg-muted">{sizeText(f.size)}</span></span>
            <ActionButton className="btn-quiet -mr-2 shrink-0" icon={<IconDevice className="h-4 w-4" />} done="열기 요청함" aria-label={`${f.name} PC에서 열기`}
              onAction={() => api.openOnPc(pid, f.pc_file_id!).then((r) => { setNotice(`${r.hostname}에서 여는 중입니다.`); return true; }).catch(fail)}>PC에서 열기</ActionButton>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-3 border-t border-line px-5 py-2.5 max-md:px-4">
        <button type="button" className="btn-quiet -ml-2" onClick={() => api.fileRevisions(pid).then((r) => { setRows(r); setNotice(""); }).catch(fail)}><IconCompare className="h-4 w-4" />올린 수정본 {rows ? "다시 확인" : "보기"}</button>
        <span role="status" className="text-sm text-fg-muted">{notice || (rows?.length === 0 ? "아직 올린 수정본이 없습니다." : "")}</span>
      </div>
      {!!rows?.length && <ul className="divide-y divide-line border-t border-line">{rows.map((r) => <RevisionRow key={r.revision} pid={pid} r={r} onDone={setNotice} fail={fail} />)}</ul>}
    </details>
  );
}

const signed = (n: number, text: string) => `${n > 0 ? "+" : n < 0 ? "-" : ""}${text}`;
function RevisionRow({ pid, r, onDone, fail }: { pid: string; r: Revision; onDone: (t: string) => void; fail: (e: Error) => boolean }) {
  const { can } = useAuth();
  const d = r.diff;
  const facts: [string, string][] = [["크기", signed(d.bytes_delta, sizeText(Math.abs(d.bytes_delta)))]];
  if (d.changed_pages) facts.push(["바뀐 장 · 시트", d.changed_pages.join(", ") || "없음"]);
  if (d.geometry) facts.push(["외형", `${d.geometry.bbox_delta_mm.map((n) => n.toFixed(2)).join(" × ")} mm`], ["부피", `${d.geometry.volume_delta_mm3.toFixed(2)} mm³`]);
  if (d.geometry_check && !d.geometry) facts.push(["형상", "CAD 결과를 기다리는 중"]);
  if (d.lines_delta != null) facts.push(["코드", `${signed(d.lines_delta, String(Math.abs(d.lines_delta)))}줄, 빌드 전`]);
  if (d.lab) facts.push(["측정 판정", d.lab.status]);
  return (
    <li className="px-5 py-3 text-sm max-md:px-4">
      <div className="flex flex-wrap items-center gap-x-3">
        <a className="font-medium text-fg-strong underline decoration-line-control underline-offset-4 hover:text-accent" href={`/api/projects/${encodeURIComponent(pid)}/files/revisions/${r.revision}/download`}>{r.name}</a>
        <code className="text-t5 text-fg-muted">{r.revision.slice(0, 8)}</code>
        {d.conflict && <Word tone="warn" shape="warn">원본이 그사이 바뀌어 자동으로 반영할 수 없습니다</Word>}
      </div>
      <dl className="facts mt-1">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd className="num">{v}</dd></div>)}</dl>
      {!!d.lab?.measurements.length && (
        <details className="mt-1 text-fg-secondary"><summary>측정값 {d.lab.measurements.length}건</summary>
          <dl className="facts pl-5">{d.lab.measurements.map((m) => <div key={m.metric}><dt>{m.metric}</dt><dd>{m.value} <span className="text-fg-muted">{m.verdict}</span></dd></div>)}</dl>
        </details>
      )}
      {d.candidates?.map((c, i) => (
        <div key={i} className="mt-1 flex flex-wrap items-center gap-x-3">
          <span className="min-w-0"><span className="text-fg-muted">{c.node}</span> <del className="text-fg-muted">{String(c.before)}</del> <b className="font-semibold text-fg-strong">{String(c.after)}</b></span>
          {!d.conflict && can("manage_artifacts") && (
            <ActionButton className="btn-quiet is-sure" done="승인됨" onAction={() => api.acceptRevision(pid, r.revision, i).then(() => { onDone("변경을 승인했습니다. 관련 검증을 다시 실행해 주세요."); return true; }).catch(fail)}>변경 승인</ActionButton>
          )}
        </div>
      ))}
    </li>
  );
}
