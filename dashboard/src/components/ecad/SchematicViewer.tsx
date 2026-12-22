import { useEffect, useState } from "react";
import { TransformComponent, TransformWrapper } from "react-zoom-pan-pinch";
import { api, type Artifact, type ArtifactBundle } from "../../api/client";
import { PcFiles } from "../PcFiles";
import { RevisionReviewButton } from "../RevisionReview";
import { BomTable, type BomRow } from "./BomTable";
import { SimResultPanel, CheckStatus, type Simulation } from "./SimResultPanel";

type Ecad = {
  files?: string[]; images?: string[]; bom?: BomRow[]; sim?: Simulation[];
  kicad?: { version?: string; roundtrip?: boolean; reason?: string };
  checks: { verifier: string; status: string; reason?: string;
    findings: { severity: string; target: string; detail: string }[] }[];
};
type Board = Artifact & { verification?: { ecad?: Ecad } };

export function SchematicViewer({ projectId, tick }: { projectId: string; tick: number }) {
  const [bundle, setBundle] = useState<ArtifactBundle>();
  const [chosen, setChosen] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    api.artifacts(projectId).then(data => {
      if (active) { setBundle(data); setFailed(false); }
    }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [projectId, tick]);

  if (failed) return <p role="alert">회로 자료를 불러오지 못했습니다.</p>;
  if (!bundle) return <p role="status">회로 자료를 불러오는 중입니다.</p>;
  const versions = (bundle.artifacts as Board[]).filter(a => a.artifact_type === "hw" && a.verification?.ecad);
  const current = versions.find(a => a.artifact_id === chosen) ?? versions[0];
  const info = current?.verification?.ecad;
  if (!info) return <p className="rounded-xl border border-line p-5 text-sm text-fg-muted">
    회로 설계 자료가 아직 없습니다. 이전 회로도는 목표 · 입력자료 · 산출물에서 볼 수 있습니다.
  </p>;
  const url = (name: string) => "/api/projects/" + encodeURIComponent(projectId) + "/ecad/" +
    encodeURIComponent(current.artifact_id) + "/" + encodeURIComponent(name);
  const files = bundle.files.filter(f => f.url === url("board.kicad_sch"));
  return <div className="space-y-4 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <select aria-label="회로 설계 버전" className="rounded-lg border border-line bg-canvas px-3 py-2"
        value={current.artifact_id} onChange={e => setChosen(e.target.value)}>
        {versions.map(a => <option key={a.artifact_id} value={a.artifact_id}>HW v{a.version} · {a.status}</option>)}
      </select>
      <RevisionReviewButton projectId={projectId} artifact={current} all={versions} />
      {info.files?.includes("board.zip") && <a href={url("board.zip")} className="rounded-lg border border-line px-3 py-2 text-accent">
        {info.files.includes("board.kicad_sch") ? "KiCad 프로젝트 받기" : "회로 자료 받기"} · ZIP
      </a>}
    </div>
    {info.images?.map(name => <section key={current.artifact_id + name} className="rounded-xl border border-line p-4">
      <TransformWrapper minScale={1} maxScale={8}>
        {({ zoomIn, zoomOut, resetTransform }) => <>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <span>{info.kicad?.roundtrip ? "KiCad " + info.kicad.version + " · 배치 초안" :
              (info.kicad?.reason || "KiCad 검증 미완료") + " · 초안 그림"}</span>
            <div className="flex gap-1">
              <button className="rounded border border-line px-3 py-1" onClick={() => zoomOut()} aria-label="축소">−</button>
              <button className="rounded border border-line px-3 py-1" onClick={() => resetTransform()}>원래 크기</button>
              <button className="rounded border border-line px-3 py-1" onClick={() => zoomIn()} aria-label="확대">+</button>
            </div>
          </div>
          <TransformComponent wrapperStyle={{ width: "100%" }} contentStyle={{ width: "100%" }}>
            {/* design-lint-disable-next-line L01: 산출물 종이 */}
            <img alt={"회로도 " + name} src={url(name)} className="w-full rounded-lg bg-white" />
          </TransformComponent>
        </>}
      </TransformWrapper>
    </section>)}
    <PcFiles pid={projectId} files={files} />
    <section className="rounded-xl border border-line p-4">
      <h3 className="mb-2 font-semibold">설계 검사 · 제작 승인 전</h3>
      {info.checks.map(c => <details key={c.verifier} open={c.status === "fail"} className="border-t border-line py-2">
        <summary className="cursor-pointer">{c.verifier} · <CheckStatus value={c.status} /> {c.reason}</summary>
        {c.findings.map((f, i) => <p key={i} className="mt-1 break-words pl-4 text-fg-muted">
          {f.severity} · {f.target} · {f.detail}
        </p>)}
      </details>)}
    </section>
    <BomTable rows={info.bom ?? []} url={url("board_bom.xlsx")} />
    <SimResultPanel cases={info.sim ?? []} url={url} />
  </div>;
}
