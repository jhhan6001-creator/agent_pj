// Engine 4.16.0 · 측정 넣기(08장 4절 4~7): 계측 파일 → 표본 행으로 열 해석 확인 → 시료 정보 → 판정 (LAB-01, ADR 068)
//  · 파일은 올린 바이트 그대로 보관한다. 판정은 표본 행을 본 열 구성(layout) 그대로일 때만 한다.
//  · 보드 기록 ID 를 적으면 보드 · 판본 · HEX 와 기록 검증 여부는 서버가 기록 이력에서 읽는다.
import { useState } from "react";
import { api, type LabHome, type LabPlan, type LabPreview, type LabResult, type LabSample } from "../../api/client";
import { axisText, criteriaText } from "../../lib/lab";
import { SegChoice } from "../SegTabs";
import { SheetDialog, useSheet } from "../SheetDialog";
import { Word } from "../ui";

const SAMPLE: { key: keyof LabSample; label: string; hint: string }[] = [
  { key: "sample_id", label: "시료 번호", hint: "예: B-01" }, { key: "flash_job", label: "보드 기록 ID(선택)", hint: "기록 이력의 작업 번호" },
  { key: "board", label: "보드", hint: "기록 ID 가 없을 때" }, { key: "board_rev", label: "보드 판본", hint: "예: B판" },
  { key: "build", label: "빌드", hint: "예: 008" }, { key: "hex_sha256", label: "HEX 지문(선택)", hint: "SHA-256" },
];

export default function RunDialog({ projectId, home, plan, onClose, onDone }: {
  projectId: string; home: LabHome; plan: LabPlan; onClose: () => void; onDone: (r: LabResult) => void;
}) {
  const sheet = useSheet(onClose);
  const [seen, setSeen] = useState<LabPreview | null>(null);
  const [sample, setSample] = useState<LabSample>({ sample_id: "", board: plan.body.board, board_rev: plan.body.board_rev, build: "", hex_sha256: "", flash_job: "", note: "" });
  const [share, setShare] = useState("team");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const look = async (file: File | undefined) => {
    if (!file) return;
    if (file.size > home.max_upload) { setErr(`계측 파일은 ${Math.round(home.max_upload / 1048576)} MB 까지 받습니다.`); return; }
    setBusy(true); setErr("");
    try { const up = await api.uploadLab(projectId, file); setSeen(await api.previewLab(projectId, plan.id, up.sha256)); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const judge = async () => {
    if (!seen?.layout) return;
    setBusy(true); setErr("");
    try { onDone(await api.runLab(projectId, plan.id, { upload: seen.upload.sha256, layout: seen.layout, sample, share })); sheet.close(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const i = seen?.inspect;
  return (
    <SheetDialog sheet={sheet} title="측정 넣기" kicker={`${plan.test_no} ${plan.body.title} · 판 ${String(plan.seq).padStart(2, "0")}`} width={760} locked={busy}
      note={plan.status === "draft" ? "기준 승인 전이라 판정은 미판정으로 남습니다" : criteriaText(plan.body)}
      footer={!seen?.ready
        ? <label className="btn-primary lab-file">{busy ? "읽는 중" : "계측 파일 고르기"}<input type="file" accept=".csv,.txt,text/csv" className="sr-only" disabled={busy} onChange={(e) => void look(e.target.files?.[0])} /></label>
        : <>
          <button type="button" className="btn-quiet" disabled={busy} onClick={() => setSeen(null)}>파일 다시 고르기</button>
          <button type="button" className="btn-primary" disabled={busy || !sample.sample_id.trim()} onClick={() => void judge()}>{busy ? "판정 중" : "열 해석이 맞음, 판정"}</button>
        </>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {!seen ? <p className="sec-note lab-pad">CSV 로 내보낸 계측 파일을 고릅니다. 올린 파일은 바꾸지 않고 그대로 보관합니다.</p>
        : !seen.ready ? <p className="lab-pad"><Word tone="warn" shape="warn" wrap>{seen.error}</Word></p>
        : <div aria-busy={busy || undefined}>
          <section className="base-part"><div className="side-h"><h3>열 해석 확인</h3><span className="num">{seen.upload.name}</span></div>
            <dl className="facts lab-facts">
              <div><dt>시간 열</dt><dd>{i ? axisText(i) : ""}{i?.header_time_unit && i.declared_time_unit && i.header_time_unit !== i.declared_time_unit && <> · 설계 지정 {i.declared_time_unit}</>}</dd></div>
              <div><dt>측정 채널</dt><dd>{i?.channel || "찾지 못함"}</dd></div>
              <div><dt>행</dt><dd className="num">{i?.rows.toLocaleString("ko-KR")}{seen.skipped_lines ? ` · 앞쪽 설정 ${seen.skipped_lines}줄 건너뜀` : ""}</dd></div>
            </dl>
            <div className="m-table-wrap lab-rows"><table className="rig-table"><caption className="sr-only">원본 앞쪽 줄</caption>
              <tbody>{seen.sample_rows.map((r, n) => <tr key={n}>{r.map((c, k) => <td key={k} className="td mono">{c}</td>)}</tr>)}</tbody></table></div>
          </section>
          {(seen.problems ?? []).length > 0 && <section className="base-part"><div className="side-h"><h3><Word tone="warn" shape="warn">판정 전에 볼 점</Word></h3></div>
            <ul className="base-list">{seen.problems!.map((p) => <li key={p.code}><p>{p.text}</p></li>)}</ul>
            <p>이대로 판정하면 결과는 미판정입니다. 계산상 결과는 따로 보입니다.</p></section>}
          <section className="base-part"><div className="side-h"><h3>시료</h3></div>
            <div className="rig-form lab-form">
              {SAMPLE.map((f) => <label key={f.key}><span className="label">{f.label}</span>
                <input className="input" value={sample[f.key]} placeholder={f.hint} maxLength={f.key === "hex_sha256" ? 64 : 80} onChange={(e) => setSample({ ...sample, [f.key]: e.target.value })} /></label>)}
              <div className="wide"><SegChoice label="공유 등급" value={share} onChange={setShare} items={Object.entries(home.shares).map(([id, label]) => ({ id, label }))} /></div>
              <p className="wide sec-note">설계의 보드 · 판본 · HEX 와 다른 시료는 비교용으로 남고 합격 실적에 들어가지 않습니다.</p>
            </div></section>
        </div>}
    </SheetDialog>
  );
}
