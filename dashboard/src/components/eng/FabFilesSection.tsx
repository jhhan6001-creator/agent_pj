// Platform 4.99.0 · 제조 파일(5.0 단위 20, ADR 101): Gerber · Excellon · 적층표 · STL · STEP 머리말을 읽고 형식별 한계를 함께 보인다
//  · 파일은 읽고 돌려줄 뿐 서버에 저장하지 않는다. 형식은 내용으로 가리고, 층 역할은 파일 속성(TF.FileFunction)에서만 읽는다
//  · 읽지 않은 명령은 이름과 개수로, 단위 · 좌표 형식이 확정되지 않으면 추정 대신 확인할 점으로 보인다. DRC · 제조 가능 판정은 하지 않는다
import { useEffect, useState, type ChangeEvent } from "react";
import { engApi, type FabLimit, type FabResult, type FabUpload, type StackBody } from "../../api/engExt";
import { Word, type WordTone } from "../ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
const CHECK_TONE: Record<string, WordTone> = {
  closed: "accent", inside: "accent", ok: "accent", aligned: "accent", match: "accent",
  open: "danger", outside: "danger", short: "danger", offset: "danger", mismatch: "danger", undetermined: "warn",
};
const CHECK_KO: Record<string, string> = {
  closed: "닫힘", inside: "안쪽", ok: "기준 이상", aligned: "맞음", match: "일치", open: "열림", outside: "밖", short: "기준 미달", offset: "어긋남",
  mismatch: "불일치", undetermined: "미판정",
};
const KINDS = [["copper", "동박"], ["core", "코어"], ["prepreg", "프리프레그"], ["mask", "솔더마스크"], ["silk", "실크"], ["finish", "표면 처리"]];
const MAX_BYTES = 4 * 1024 * 1024;

/** 앞부분에 NUL 이 있으면 이진(base64), 아니면 글자로 보낸다 */
async function toUpload(f: File): Promise<FabUpload> {
  const buf = new Uint8Array(await f.arrayBuffer());
  const binary = buf.subarray(0, 1024).includes(0);
  if (!binary) return { name: f.name, text: new TextDecoder("utf-8").decode(buf) };
  let s = "";
  for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return { name: f.name, base64: btoa(s) };
}

function Limits({ limits }: { limits: FabLimit[] }) {
  return (
    <details className="sc-report sc-pad" open><summary>형식별로 읽는 것과 읽지 않는 것</summary>
      <div className="m-table-wrap"><table className="rig-table sc-table"><caption className="sr-only">제조 파일 형식별 한계</caption>
        <thead><tr><th className="th">형식</th><th className="th">읽는 것</th><th className="th">읽지 않는 것</th><th className="th">대조한 기준 자료</th></tr></thead>
        <tbody>{limits.map((l) => (
          <tr key={l.kind}><td className="td"><b>{l.label}</b></td><td className="td sc-why">{l.reads.join(" · ")}</td>
            <td className="td sc-why">{l.not_read.join(" · ")}</td><td className="td sc-why">{l.checked_with}</td></tr>))}</tbody></table></div>
    </details>
  );
}

export default function FabFilesSection({ projectId, toast }: { projectId: string; toast: Toast }) {
  const [limits, setLimits] = useState<FabLimit[]>([]);
  const [files, setFiles] = useState<File[]>([]);
  const [stack, setStack] = useState<StackBody>({ layers: [], declared_mm: "", declared_source: "", source: "" });
  const [edge, setEdge] = useState({ min_edge_mm: "", min_edge_source: "" });
  const [res, setRes] = useState<FabResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { engApi.fabFormats(projectId).then((r) => setLimits(r.limits)).catch((e) => setErr((e as Error).message)); }, [projectId]);

  const pick = (e: ChangeEvent<HTMLInputElement>) => {
    const list = Array.from(e.target.files ?? []);
    const big = list.find((f) => f.size > MAX_BYTES);
    if (big) { setErr(`${big.name}: 파일은 4 MB 까지 읽습니다.`); return; }
    setFiles(list.slice(0, 10)); setErr("");
  };
  const read = async () => {
    setBusy(true); setErr("");
    try {
      const up = await Promise.all(files.map(toUpload));
      const r = await engApi.fabRead(projectId, up, stack.layers.length ? stack : null, edge);
      setRes(r); toast(`파일 ${r.files.length}개를 읽었습니다. 저장하지 않았습니다.`, "ok");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const setLayer = (i: number, k: string, v: string) => setStack({ ...stack, layers: stack.layers.map((l, j) => (j === i ? { ...l, [k]: v } : l)) });

  return (
    <>
      <section className="card" aria-label="제조 파일">
        <div className="sec-h"><h2>제조 파일</h2><span className="sec-n num">{files.length}</span></div>
        <p className="sec-note sc-pad">Gerber · Excellon 드릴 · STL · STEP 을 읽어 외곽 · 구멍 · 층을 대조합니다. 파일은 저장하지 않습니다.
          층 역할은 파일 속성에서만 읽고 파일 이름으로 정하지 않습니다. 동박 간격 규칙(DRC)과 제조 가능 판정은 하지 않습니다.</p>
        {err && <p role="alert" className="rig-err">{err}</p>}
        <div className="rig-form">
          <label className="wide"><span className="label">파일(10개까지, 각 4 MB)</span><input className="input" type="file" multiple onChange={pick} /></label>
          <label><span className="label">구멍 가장자리와 외곽 사이 기준 (mm)</span><input className="input num" inputMode="decimal" value={edge.min_edge_mm} onChange={(e) => setEdge({ ...edge, min_edge_mm: e.target.value })} /></label>
          <label><span className="label">기준 출처</span><input className="input" maxLength={200} value={edge.min_edge_source} onChange={(e) => setEdge({ ...edge, min_edge_source: e.target.value })} /></label>
        </div>
        <fieldset className="rig-form"><legend className="label">보드 적층표(선택)</legend>
          {stack.layers.map((l, i) => (
            <div key={i} className="wide ff-layer">
              <input className="input" aria-label={`${i + 1}층 이름`} value={l.name} onChange={(e) => setLayer(i, "name", e.target.value)} placeholder={`${i + 1}층`} />
              <select className="input" aria-label={`${i + 1}층 종류`} value={l.kind} onChange={(e) => setLayer(i, "kind", e.target.value)}>{KINDS.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
              <input className="input num" aria-label={`${i + 1}층 두께 mm`} inputMode="decimal" value={l.thickness_mm} onChange={(e) => setLayer(i, "thickness_mm", e.target.value)} placeholder="두께 mm" />
              <button type="button" className="btn-quiet" onClick={() => setStack({ ...stack, layers: stack.layers.filter((_, j) => j !== i) })}>빼기</button>
            </div>))}
          <div className="wide"><button type="button" className="btn-ghost" onClick={() => setStack({ ...stack, layers: [...stack.layers, { name: "", kind: "copper", thickness_mm: "" }] })}>층 더하기</button></div>
          {stack.layers.length > 0 && <>
            <label><span className="label">선언 두께 (mm)</span><input className="input num" inputMode="decimal" value={stack.declared_mm} onChange={(e) => setStack({ ...stack, declared_mm: e.target.value })} /></label>
            <label><span className="label">선언 두께 출처</span><input className="input" value={stack.declared_source} onChange={(e) => setStack({ ...stack, declared_source: e.target.value })} /></label>
            <label className="wide"><span className="label">적층표 출처</span><input className="input" value={stack.source} onChange={(e) => setStack({ ...stack, source: e.target.value })} /></label></>}
        </fieldset>
        <div className="sc-go"><button type="button" className="btn-primary" disabled={busy || !files.length} onClick={() => void read()}>{busy ? "읽는 중" : "읽고 대조하기"}</button></div>
        {limits.length > 0 && <Limits limits={limits} />}
      </section>
      {res && <section className="card" aria-label="제조 파일 읽은 결과">
        <div className="sec-h"><h2>읽은 결과</h2><small>저장하지 않았습니다</small></div>
        <div className="sc-result">
          <p className="pl-sum">{res.summary}</p>
          {res.checks.length > 0 && <ul className="pl-ev">{res.checks.map((c, i) => (
            <li key={i}><Word tone={CHECK_TONE[c.status] ?? "muted"}>{c.check} · {CHECK_KO[c.status] ?? c.status}</Word> <span className="sc-why">{c.detail}</span></li>))}</ul>}
          {res.stackup && <p className="sc-why">적층: {res.stackup.detail}</p>}
          <div className="m-table-wrap"><table className="rig-table sc-table"><caption className="sr-only">파일별로 읽은 값</caption>
            <thead><tr><th className="th">파일</th><th className="th">형식 · 역할</th><th className="th">읽은 값</th><th className="th">확인할 점 · 읽지 않은 명령</th></tr></thead>
            <tbody>{res.files.map((f) => (
              <tr key={f.name}><td className="td">{f.name}</td>
                <td className="td">{f.kind_label}{f.function?.raw ? <span className="block sc-why">{f.function.raw}</span> : f.kind === "gerber" || f.kind === "excellon" ? <span className="block sc-why">층 역할 속성 없음</span> : null}</td>
                <td className="td sc-why">
                  {f.unit !== undefined && <span className="block">단위 {f.unit || "미확인"}</span>}
                  {f.counts && <span className="block num">{Object.entries(f.counts).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(" · ")}</span>}
                  {f.extent && <span className="block num">범위 {f.extent.x.join("…")} × {f.extent.y.join("…")}{f.extent.z ? ` × ${f.extent.z.join("…")}` : ""}{f.extent_reliable === false ? " (일부 명령 미해석)" : ""}</span>}
                  {f.tools?.map((t) => <span key={t.tool} className="block num">{t.tool} ⌀{t.diameter_mm ?? "?"} mm · 구멍 {t.holes}{t.slots ? ` · 슬롯 ${t.slots}` : ""}</span>)}
                  {f.kind === "stl" && <span className="block">{f.closed ? "닫힘" : "열림"}{f.volume !== null && f.volume !== undefined ? ` · 체적 ${f.volume}` : ""}</span>}
                  {f.ap && <span className="block">{f.ap}</span>}{f.geometry && <span className="block">{f.geometry}</span>}{f.note && <span className="block">{f.note}</span>}
                </td>
                <td className="td sc-why">{[...f.asks, ...Object.entries(f.unsupported).map(([k, v]) => `${k} ${v}건`)].join(" · ") || "없음"}</td></tr>))}</tbody></table></div>
          <p className="sc-why">미확인: {res.report.unchecked.join(" · ")}</p>
        </div>
      </section>}
    </>
  );
}
