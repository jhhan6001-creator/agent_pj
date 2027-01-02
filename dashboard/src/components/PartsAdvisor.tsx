// Platform 4.24.0 · 회로 모듈 부품 추천(계획안 4장, ADR 047): LED 정전류 구동 — 구동 방식 · 요구 정격 · 권장 1개와 대안 최대 2개
//  4.30.0 (ADR 050): 부품표 띠 → 조건 | 구동 방식과 전압 범위 → 고른 품번 세 개와 비교표.
//  · 품번은 팀 부품표에서만 고른다. 없으면 빈자리로 둔다.
//  · 제외 · 자료 필요 사유를 값과 함께 보인다. 승인 상태와 조달 정보(확인한 날)를 나눠 보인다.
//  · 검토자가 채택하기 전까지 승인 BOM 은 바뀌지 않는다.
//  4.76.0 (ADR 077): 대장은 올리기 전에 미리 보고(열 · 단위 · 충돌 · 자료 필요), 올릴 때마다 판 번호가 붙는다. 결과 아래에 회로 사례(H02).
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, fmtNear, type LedgerReport, type PartLibrarySummary, type PartRecommendation } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { partBody } from "../lib/bench";
import { useSessionState } from "../lib/viewState";
import CardBoundary from "./CardBoundary";
import FilePick from "./FilePick";
import { IconUpload } from "./icons/AxIcons";
import { Fold } from "./motion";
import { knit } from "../lib/text";
import LedgerPreview from "./parts/LedgerPreview";
import PartCases from "./parts/PartCases";
import PartForm from "./parts/PartForm";
import { Assumptions, PickCells, ROLE_ORDER, RoleTable, VoltPlot } from "./parts/PartResult";
import { PersonTag } from "./People";
import { Word } from "./ui";
import StudioSpotCard from "./StudioSpotCard";

type Form = Record<string, string>;
const read = (raw: string): Form => { try { return JSON.parse(raw) as Form; } catch { return {}; } };

export default function PartsAdvisor({ projectId, toast }: { projectId: string; toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const { can } = useAuth();
  const keeper = can("manage_rules") || can("approve_gates");
  const [lib, setLib] = useState<PartLibrarySummary | null>(); // 아직 모름 = undefined, 불러오지 못함 = null
  const [raw, setRaw] = useSessionState(`rdax.parts.${projectId}`, '{"led_count":"2"}'); // 다른 탭에 다녀와도 적던 조건이 남는다
  const form = useMemo(() => read(raw), [raw]);
  const [res, setRes] = useState<{ got: PartRecommendation; from: string; form: Form } | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const [seen, setSeen] = useState<LedgerReport | null>(null); // 고른 파일의 미리 보기. 파일을 바꾸면 지운다
  const load = useCallback(() => { api.partLibrary().then((r) => setLib(typeof r?.count === "number" ? r : null)).catch(() => setLib(null)); }, []);
  useEffect(load, [load]);

  const body = JSON.stringify(partBody(form));
  const stale = !!res && res.from !== body;
  const run = async () => {
    setBusy(true); setErr("");
    try { setRes({ got: await api.recommendParts(projectId, partBody(form)), from: body, form }); }
    catch (e) { setErr((e as Error).message); setRes(null); } finally { setBusy(false); }
  };
  const look = async () => {
    if (!file || sending) return;
    setSending(true); setErr("");
    try { setSeen(await api.previewPartLibrary(file)); } catch (e) { setErr((e as Error).message); } finally { setSending(false); }
  };
  const replace = async () => {
    if (!file || sending) return;
    setSending(true); setErr("");
    try {
      const r = await api.uploadPartLibrary(file);
      setLib(r); setFile(null); setRes(null); setSeen(null);
      if (!r.skipped?.length) setOpen(false);
      toast(`부품 대장 ${r.version ? `${r.version}판 ` : ""}${r.count}행을 올렸습니다${r.skipped?.length ? `(건너뜀 ${r.skipped.length}행)` : ""}.`, "ok");
    } catch (e) { setErr((e as Error).message); } finally { setSending(false); }
  };
  const got = res?.got, empty = lib?.count === 0;

  return (
    <div className="rig">
      <section className="card" aria-label="부품 추천">
        <div className="sec-h"><h2>부품 추천</h2><span className="sec-note">LED 정전류 구동</span>
          {keeper && lib && <div className="sec-acts"><button type="button" className={empty ? "btn-ghost" : "btn-quiet"} aria-expanded={open} onClick={() => setOpen(!open)}><IconUpload className="h-4 w-4" />{empty ? "부품표 올리기" : "부품표 교체"}</button></div>}
        </div>
        {err && <p role="alert" className="rig-err">{err}</p>}
        <Fold open={open} lazy>
          <div className="rig-form">
            <div className="wide"><FilePick label="팀 부품 대장" accept=".csv" file={file} onPick={(f) => { setFile(f); setSeen(null); }} disabled={sending} hint="분류 · 품번 열이 있는 CSV를 끌어다 놓으세요. 단위는 열 이름 괄호에 적습니다(예: 포화 전류 (mA))" /></div>
            {seen && <div className="wide"><LedgerPreview r={seen} /></div>}
            {!!lib?.skipped?.length && <div className="wide part-skipped"><Word tone="warn" shape="warn">{lib.skipped.length}행을 건너뛰었습니다</Word><ul>{lib.skipped.slice(0, 5).map((s) => <li key={s}>{s}</li>)}</ul></div>}
            <div className="wide goal-end"><small>모든 과제가 함께 쓰는 대장입니다. 이전 판은 지우지 않고, 새 추천은 새 판을 씁니다.</small>
              {seen ? <button type="button" className="btn-primary" disabled={!file || sending || !seen.kept} onClick={() => void replace()}>{sending ? "올리는 중" : `${seen.version_next ?? 1}판으로 올리기`}</button>
                : <button type="button" className="btn-primary" disabled={!file || sending} onClick={() => void look()}>{sending ? "읽는 중" : "미리 보기"}</button>}</div>
          </div>
        </Fold>
        {lib === null && <div className="versions-row"><div className="versions"><span className="versions-name">부품표</span><Word tone="warn" shape="warn">불러오지 못했습니다</Word><button type="button" className="btn-quiet" onClick={load}>다시 불러오기</button></div></div>}
        {lib && <div className="versions-row"><div className="versions"><span className="versions-name">부품표</span>
          {empty ? <Word tone="warn" shape="warn">아직 올린 표가 없습니다</Word> : <b className="versions-chip">{lib.version ? `${lib.version}판 · ` : ""}{lib.source_name || "팀 부품표"}</b>}
          <div className="shelf-meta versions-note">{empty ? <span>필요한 정격만 계산합니다</span> : <><span className="num">{lib.count.toLocaleString("ko-KR")}행</span>{lib.approved ? <span className="num">사내 승인 {lib.approved.toLocaleString("ko-KR")}행</span> : <span><Word tone="warn" shape="warn">사내 승인 부품 없음</Word></span>}
            {!!lib.no_source && <span><Word tone="warn" shape="warn">출처 없음 {lib.no_source.toLocaleString("ko-KR")}행</Word></span>}
            {!!lib.gaps && <span><Word tone="warn" shape="warn">자료 필요 {lib.gaps.toLocaleString("ko-KR")}행</Word></span>}
            {lib.uploaded_by && <PersonTag email={lib.uploaded_by} />}{lib.uploaded_at && <span className="num">{fmtNear(lib.uploaded_at)}</span>}</>}</div></div></div>}
        {!res && !open && <StudioSpotCard spot="partReelLedger" />}
        <div className="rig-body">
          <div className="rig-main">
            <PartForm form={form} onChange={(f) => setRaw(JSON.stringify(f))} onRun={() => void run()} busy={busy} primary={(!res || stale) && !open} action={res ? "다시 추천받기" : "부품 추천받기"}
              note={!form.fsw_kHz?.trim() ? "스위칭 주파수를 비우면 인덕터는 고르지 않습니다" : "품번은 팀 부품표에서만 고릅니다"} />
          </div>
          <aside className="rig-side" aria-label="구동 방식과 전압 범위">
            {got && <div className="side-part topo"><div className="side-h"><h3>구동 방식</h3></div><b>{got.topology.label}</b><p>{knit(got.topology.reason)}</p></div>}
            <div className="side-part"><div className="side-h"><h3>전압 범위</h3></div><VoltPlot form={form} /></div>
          </aside>
        </div>
      </section>
      {got && res && (
        <section className="card" aria-label="추천 부품">
          <div className="sec-h"><h2>추천 부품</h2>{stale && <Word className="ml-auto" tone="warn" shape="warn">바꾸기 전 조건의 결과입니다</Word>}</div>
          <PickCells roles={got.roles} />
          {ROLE_ORDER.map((k) => <RoleTable key={`${res.from}-${k}`} role={k} r={got.roles[k]} asked={k === "driver_ic" ? "" : (res.form[k] ?? "").trim()}
            formula={k === "driver_ic" ? undefined : got.ratings[k]?.formula && `${got.ratings[k]!.formula}${k === "sense_resistor" && got.vref_source ? ` (기준 전압은 ${got.vref_source})` : ""}`} />)}
          <Assumptions res={got} />
        </section>
      )}
      <CardBoundary name="회로 사례" k={projectId}><PartCases projectId={projectId} res={got ?? null} body={res ? JSON.parse(res.from) as Record<string, any> : null} /></CardBoundary>
    </div>
  );
}
