// Platform 1.16.0 · Engine 2.4 공학 뷰어 → 4.30.0 산출물 탭의 읽는 칸 안에서 고른 것 하나만 크게 보여 준다 (ADR 050)
//  산출물 outputs/ 의 *_schematic.svg(회로도 · 블록도) · *_simulator.html(대화형 웹 시뮬레이터) · *_lab_setup.xlsx(실험 셋팅 시트)와 기구 GLB.
//  서버는 .html 에 CSP sandbox(allow-scripts allow-downloads)를 붙여 내보내고, 여기서도 iframe sandbox 를 같은 범위로 건다(같은 출처 쿠키 · API 접근 불가).
import { lazy, Suspense } from "react";
import type { FileInfo } from "../api/client";
import { PART_NAME, type PartKind } from "../lib/studio";
import FileImage from "./FileImage";
import { SkeletonRows } from "./motion";
import SheetStage, { STAGE_NOTE } from "./SheetStage";
import { Step, Steps } from "./Steps";

const Model3DViewer = lazy(() => import("./Model3DViewer"));

function SchematicViewer({ f }: { f: FileInfo }) {
  return (
    <>
      <SheetStage key={f.url} label={PART_NAME.schematic}>
        {/* design-lint-disable-next-line L01: 산출물 종이 */}
        <FileImage src={f.url} alt={`${PART_NAME.schematic} ${f.name}`} lost="도면을 불러오지 못했습니다" className="max-h-full max-w-full rounded-md bg-white p-2" draggable={false} />
      </SheetStage>
      <p className="view-note" data-how>{STAGE_NOTE}</p>
    </>
  );
}

function SimulatorPreview({ f }: { f: FileInfo }) {
  return (
    <>
      {/* design-lint-disable-next-line L01: 산출물 종이 */}
      <div className="view-stage bg-white" data-kind="sim" data-vaul-no-drag>
        <iframe key={f.url} src={f.url} title={`${PART_NAME.sim} ${f.name}`} loading="lazy" sandbox="allow-scripts allow-downloads" referrerPolicy="no-referrer" className="block h-full w-full" />
      </div>
      <p className="view-note">값을 움직이면 결과가 바로 다시 계산됩니다. 이 창은 로그인 정보와 다른 화면에 접근하지 못합니다.</p>
    </>
  );
}

function LabSheet() {
  return (
    <div className="px-5 pb-5 pt-1 max-md:px-4">
      <Steps label="실험 시트 쓰는 차례">
        <Step n={1} title="엑셀을 내려받아 「1_실험환경_셋팅」 시트대로 장비를 맞춥니다" />
        <Step n={2} title="「2_측정값_입력_자동판정」 시트에 잰 값을 적습니다"><p className="text-sm text-fg-muted">합격 기준과 견준 판정은 시트가 바로 계산합니다.</p></Step>
        <Step n={3} title="채운 시트를 이 화면의 입력자료에 올립니다"><p className="text-sm text-fg-muted">측정값을 읽어 과제 자료로 남깁니다.</p></Step>
      </Steps>
    </div>
  );
}

export default function EngineeringStudio({ kind, file, all }: { kind: PartKind; file: FileInfo; /** 3D 모델에 딸린 내려받기 파일까지 */ all: FileInfo[] }) {
  if (kind === "model") return <Suspense fallback={<SkeletonRows rows={4} cols={[3, 14]} />}><Model3DViewer files={all} /></Suspense>;
  return kind === "schematic" ? <SchematicViewer f={file} /> : kind === "sim" ? <SimulatorPreview f={file} /> : <LabSheet />;
}
