// Platform 4.10.0 · 회로 탭. 4.30.0 (ADR 050): 판본 띠 → 도면 | 검사 → 부품표 · 시뮬레이션
//  검사는 막는 것부터 읽는다. 부품을 가리키는 지적을 누르면 부품표의 그 줄이 켜진다. 통과한 검사는 한 줄로 접는다.
//  사용자가 받아 여는 파일(KiCad · 엑셀 · CSV)은 만들어진 자리 옆에 둔다.
import { useEffect, useMemo, useState } from "react";
import { api, fmtNear, type Artifact, type ArtifactBundle } from "../../api/client";
import { checkName, checkState, SEVERITY, sortChecks, sortFindings, targetName, targetPart, type CircuitCheck, type State } from "../../lib/bench";
import { flashHighlight } from "../../lib/copilotBus";
import { statusName } from "../../lib/studio";
import { StatusMark } from "../Glyphs";
import { IconDownload } from "../icons/AxIcons";
import { SkeletonRows } from "../motion";
import { PcFiles } from "../PcFiles";
import { AuthorTag } from "../People";
import { RevisionReviewButton } from "../RevisionReview";
import { SegTabs } from "../SegTabs";
import SheetStage, { STAGE_NOTE } from "../SheetStage";
import { Empty, Word } from "../ui";
import VersionStrip from "../VersionStrip";
import { BomTable, type BomRow } from "./BomTable";
import { SimResultPanel, type Simulation } from "./SimResultPanel";

interface Ecad {
  files?: string[]; images?: string[]; bom?: BomRow[]; sim?: Simulation[];
  kicad?: { version?: string; roundtrip?: boolean; reason?: string }; checks: CircuitCheck[];
}
type Board = Artifact & { verification?: { ecad?: Ecad } };
type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

/** 판본 하나의 결과: 막는 검사가 있으면 ■, 판정하지 못한 것이 있으면 ▲ */
function versionState(e: Ecad): State {
  const bad = e.checks.filter((c) => c.status.toLowerCase() === "fail").length;
  if (bad) return { tone: "danger", shape: "stop", text: `검사 ${bad}개 실패` };
  return e.checks.some((c) => c.status.toLowerCase() === "indeterminate") ? { tone: "warn", shape: "warn", text: "미판정 있음" } : { tone: "neutral", text: "검사 통과" };
}

export function SchematicViewer({ projectId, tick, toast }: { projectId: string; tick: number; toast?: Toast }) {
  const [bundle, setBundle] = useState<ArtifactBundle>();
  const [chosen, setChosen] = useState("");
  const [sheet, setSheet] = useState("");
  const [failed, setFailed] = useState(false);
  const [again, setAgain] = useState(0);
  useEffect(() => {
    let active = true;
    api.artifacts(projectId).then((data) => { if (active) { setBundle(data); setFailed(false); } }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [projectId, tick, again]);

  const versions = ((bundle?.artifacts ?? []) as Board[]).filter((a) => a.artifact_type === "hw" && a.verification?.ecad);
  const current = versions.find((a) => a.artifact_id === chosen) ?? versions[0];
  const info = current?.verification?.ecad;
  const refs = useMemo(() => new Set((info?.bom ?? []).map((r) => r.refdes)), [info]);

  if (!bundle && !failed) return <section className="card" role="status" aria-label="회로 자료를 불러오는 중입니다"><SkeletonRows rows={5} cols={[4, 16, 6]} /></section>;
  if (!info || !current) return (
    <section className="card">
      {failed && !bundle ? <Empty art="offline" title="회로 자료를 불러오지 못했습니다" action={<button type="button" className="btn-ghost" onClick={() => setAgain((n) => n + 1)}>다시 불러오기</button>}>잠시 뒤 다시 시도해 주세요.</Empty>
        : <Empty art="artifacts" title="회로 설계 자료가 아직 없습니다">HW 설계를 AX에게 맡기면 회로도와 부품표, 검사 결과가 여기에 모입니다. 예전 회로도는 「목표 · 입력자료 · 산출물」에 있습니다.</Empty>}
    </section>
  );

  const url = (name: string) => `/api/projects/${encodeURIComponent(projectId)}/ecad/${encodeURIComponent(current.artifact_id)}/${encodeURIComponent(name)}`;
  const sheets = info.images ?? [];
  const shown = sheets.includes(sheet) ? sheet : sheets[0];
  return (
    <div className="bench">
      <section className="card" aria-label="회로도">
        <div className="sec-h">
          <h2>회로도</h2>
          <div className="sec-acts">
            {info.files?.includes("board.zip") && <a className="btn-quiet" href={url("board.zip")}><IconDownload className="h-4 w-4" />{info.files.includes("board.kicad_sch") ? "KiCad 프로젝트 받기" : "회로 자료 받기"}</a>}
            <RevisionReviewButton projectId={projectId} artifact={current} all={versions} toast={toast} />
          </div>
        </div>
        <div className="versions-row">
          <VersionStrip label="판본" value={current.artifact_id} onChange={setChosen} items={versions.map((a) => ({ id: a.artifact_id, name: `v${a.version}`, state: versionState(a.verification!.ecad!) }))}
            note={<><span>{statusName(current.status)}</span><AuthorTag by={current.made_by} name={current.author.name} /><span className="num">{fmtNear(current.created_at)}</span></>} />
        </div>
        <div className="bench-body">
          <div className="bench-main">
            {sheets.length > 1 && <SegTabs className="mx-5 mb-3 max-md:mx-4" size="sm" label="회로도 장" value={shown} onChange={setSheet} items={sheets.map((s, i) => ({ id: s, label: <span className="num">{i + 1}번 장</span>, title: s }))} />}
            {shown ? (
              <SheetStage key={current.artifact_id + shown} label="회로도">
                {/* design-lint-disable-next-line L01: 산출물 종이 */}
                <img alt={`회로도 v${current.version} ${shown}`} src={url(shown)} className="max-h-full max-w-full rounded-md bg-white p-2" draggable={false} />
              </SheetStage>
            ) : <Empty compact art="artifacts">이 판본에는 도면 그림이 없습니다.</Empty>}
            <p className="view-note">{info.kicad?.roundtrip ? `KiCad ${info.kicad.version ?? ""}로 열어 확인한 배치 초안입니다.` : `KiCad로 확인하지 않은 초안 그림입니다${info.kicad?.reason ? ` (${info.kicad.reason})` : ""}.`} {shown && STAGE_NOTE}</p>
          </div>
          <Checks key={current.artifact_id} checks={info.checks} refs={refs} />
        </div>
      </section>
      <BomTable rows={info.bom ?? []} url={url("board_bom.xlsx")} />
      <SimResultPanel cases={info.sim ?? []} url={url} />
      <PcFiles pid={projectId} files={bundle!.files.filter((f) => f.url === url("board.kicad_sch"))} />
    </div>
  );
}

function Checks({ checks, refs }: { checks: CircuitCheck[]; refs: Set<string> }) {
  const sorted = sortChecks(checks);
  const quiet = sorted.filter((c) => c.status.toLowerCase() === "pass" && !c.findings.length && !c.reason);
  const open = sorted.filter((c) => !quiet.includes(c));
  return (
    <aside className="bench-side" aria-label="설계 검사">
      <div className="side-h"><h3>설계 검사</h3><span>제작 승인 전</span></div>
      <ul className="checks">
        {open.map((c) => {
          const s = checkState(c.status);
          return (
            <li key={c.verifier}>
              <p className="checks-h"><b>{checkName(c.verifier)}</b><Word tone={s.tone} shape={s.shape}>{s.text}</Word></p>
              {c.reason && <p>{c.reason}</p>}
              {c.findings.length > 0 && (
                <ul>
                  {sortFindings(c.findings).map((f, i) => {
                    const sev = SEVERITY[f.severity] ?? SEVERITY.info, part = targetPart(f.target, refs), loud = sev.tone !== "muted";
                    return (
                      <li key={i}>
                        <span className="word" data-tone={sev.tone}>{loud && <StatusMark shape={sev.shape!} title={sev.text} />}</span>
                        <span>{part ? <button type="button" className="link" title={`부품표에서 ${part} 보기`} onClick={() => flashHighlight(`bom-${part}`)}>{f.target}</button> : <b>{targetName(f.target)}</b>} {f.detail}</span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
      {quiet.length > 0 && <p className="checks-ok">{open.length ? "통과 " : `검사 ${quiet.length}개를 모두 통과했습니다: `}{open.length ? `${quiet.length}개: ` : ""}{quiet.map((c) => checkName(c.verifier)).join(", ")}</p>}
      {!checks.length && <p className="checks-ok">이 판본에는 검사 기록이 없습니다.</p>}
    </aside>
  );
}
