// Platform 1.16.0 · Engine 2.4 공학 스튜디오 뷰어 (과제 스튜디오 탭)
//  산출물 outputs/ 의 *_schematic.svg(회로도 · 블록도) · *_simulator.html(대화형 웹 시뮬레이터) · *_lab_setup.xlsx(실험 셋팅 시트)를
//  다운로드 링크가 아니라 화면 안에서 본다. 서버는 .html 에 CSP sandbox(allow-scripts allow-downloads)를 붙여 내보내고,
//  여기서도 iframe sandbox 를 같은 범위로 건다(같은 출처 쿠키 · API 접근 불가). 셋 다 없으면 아무것도 그리지 않는다.
import { lazy, Suspense, useState } from "react";
import { TransformComponent, TransformWrapper } from "react-zoom-pan-pinch";
import { CircuitBoard, Download, ExternalLink, FileSpreadsheet, Maximize2, MonitorPlay, ZoomIn, ZoomOut } from "lucide-react";
import type { FileInfo } from "../api/client";
import { SegTabs } from "./SegTabs";

const Model3DViewer = lazy(() => import("./Model3DViewer"));

const kb = (n: number) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const when = (s: number) => new Date(s * 1000).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
/** art_proj_gan_hw_v1_schematic.svg → 「hw v1 회로도」 처럼 사람이 읽는 이름 */
const pretty = (name: string, kind: string) => {
  const m = name.match(/_(hw|fw|me|planner|researcher|strategist)_v(\d+)_/i);
  return `${m ? `${m[1].toUpperCase()} v${m[2]} · ` : ""}${kind}`;
};
export const isLabSheet = (f: FileInfo) => f.kind === "xlsx" && /_lab_setup\.xlsx$/i.test(f.name);

export function studioFiles(files: FileInfo[]) {
  return {
    schematics: files.filter((f) => f.kind === "svg"),
    sims: files.filter((f) => f.kind === "html"),
    labs: files.filter(isLabSheet),
  };
}

function SchematicViewer({ files }: { files: FileInfo[] }) {
  const [sel, setSel] = useState(files[0]?.name ?? "");
  const f = files.find((x) => x.name === sel) ?? files[0];
  if (!f) return null;
  return (
    <article className="card flex min-w-0 flex-col overflow-hidden" aria-labelledby="sch-h">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
        <CircuitBoard className="h-[18px] w-[18px] text-accent-icon" strokeWidth={1.75} aria-hidden />
        <h3 id="sch-h" className="t-card">회로도 · 블록도</h3>
        <span className="chip">SVG 벡터</span>
        <a className="btn-ghost ml-auto px-2.5 py-1 text-xs" href={f.url} download={f.name}><Download className="h-3.5 w-3.5" aria-hidden />SVG 원본</a>
      </div>
      {files.length > 1 && (
        <div className="px-4 pt-3">
          <SegTabs label="회로도 고르기" size="sm" value={f.name} onChange={setSel}
            items={files.map((x) => ({ id: x.name, label: pretty(x.name, "회로도"), title: x.name }))} />
        </div>
      )}
      <TransformWrapper key={f.url} minScale={0.6} maxScale={6} initialScale={1} centerOnInit wheel={{ step: 0.12 }} doubleClick={{ step: 0.8 }}>
        {({ zoomIn, zoomOut, resetTransform }) => (
          <div className="relative m-4 mt-3 overflow-hidden rounded-lg border border-line bg-[#0A0E18]">
            <span aria-hidden className="pointer-events-none absolute inset-0 opacity-70" style={{ backgroundImage: "url('/brand/blueprint-dot-grid.svg')", backgroundSize: "48px 48px" }} />
            <TransformComponent wrapperClass="!h-[22rem] !w-full max-md:!h-[16rem]" contentClass="!h-full !w-full !flex items-center justify-center">
              {/* design-lint-disable-next-line L01: 산출물 종이 */}
              <img src={f.url} alt={`${pretty(f.name, "회로도")} (${f.name})`} className="max-h-[21rem] w-auto max-w-full rounded-md bg-white p-2 max-md:max-h-[15rem]" draggable={false} />
            </TransformComponent>
            <div className="absolute bottom-2 right-2 flex gap-1 rounded-lg border border-line bg-surface/85 p-1 backdrop-blur" role="group" aria-label="회로도 확대 · 축소">
              <button className="touch-icon rounded-md p-1.5 text-fg-secondary hover:bg-overlay/[0.08]" onClick={() => zoomIn()} aria-label="확대"><ZoomIn className="h-4 w-4" /></button>
              <button className="touch-icon rounded-md p-1.5 text-fg-secondary hover:bg-overlay/[0.08]" onClick={() => zoomOut()} aria-label="축소"><ZoomOut className="h-4 w-4" /></button>
              <button className="touch-icon rounded-md p-1.5 text-fg-secondary hover:bg-overlay/[0.08]" onClick={() => resetTransform()} aria-label="화면에 맞추기"><Maximize2 className="h-4 w-4" /></button>
            </div>
          </div>
        )}
      </TransformWrapper>
      <p className="-mt-2 px-4 pb-3 text-xs text-fg-muted">마우스 휠 · 두 손가락으로 확대하고 끌어서 옮깁니다. 두 번 누르면 확대합니다. 갱신 {when(f.modified)} · {kb(f.size)}</p>
    </article>
  );
}

function SimulatorPreview({ files }: { files: FileInfo[] }) {
  const [sel, setSel] = useState(files[0]?.name ?? "");
  const f = files.find((x) => x.name === sel) ?? files[0];
  if (!f) return null;
  return (
    <article className="card flex min-w-0 flex-col overflow-hidden" aria-labelledby="sim-h">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
        <MonitorPlay className="h-[18px] w-[18px] text-accent-icon" strokeWidth={1.75} aria-hidden />
        <h3 id="sim-h" className="t-card">대화형 웹 시뮬레이터</h3>
        <span className="chip">샌드박스 실행</span>
        <a className="btn-ghost ml-auto px-2.5 py-1 text-xs" href={f.url} target="_blank" rel="noopener noreferrer">
          <ExternalLink className="h-3.5 w-3.5" aria-hidden />새 탭 전체 화면</a>
      </div>
      {files.length > 1 && (
        <div className="px-4 pt-3">
          <SegTabs label="시뮬레이터 고르기" size="sm" value={f.name} onChange={setSel}
            items={files.map((x) => ({ id: x.name, label: pretty(x.name, "시뮬레이터"), title: x.name }))} />
        </div>
      )}
      {/* design-lint-disable-next-line L01: 산출물 종이 */}
      <div className="m-4 mt-3 overflow-hidden rounded-lg border border-line bg-white">
        <iframe key={f.url} src={f.url} title={`${pretty(f.name, "웹 시뮬레이터")} 미리보기`} loading="lazy"
          sandbox="allow-scripts allow-downloads" referrerPolicy="no-referrer"
          className="block h-[22rem] w-full max-md:h-[26rem]" />
      </div>
      <p className="-mt-2 px-4 pb-3 text-xs text-fg-muted">슬라이더를 움직이면 파형 · 손실 · 온도가 바로 다시 계산됩니다. 이 창에서는 로그인 정보와 다른 화면에 접근하지 못합니다. 갱신 {when(f.modified)}</p>
    </article>
  );
}

function LabSheets({ files }: { files: FileInfo[] }) {
  return (
    <article className="card min-w-0 overflow-hidden xl:col-span-2" aria-labelledby="lab-h">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
        <FileSpreadsheet className="h-[18px] w-[18px] text-accent-icon" strokeWidth={1.75} aria-hidden />
        <h3 id="lab-h" className="t-card">실험 셋팅 시트</h3>
        <span className="chip num">{files.length}개</span>
      </div>
      <ul className="grid gap-3 p-4 md:grid-cols-2">
        {files.map((f) => (
          <li key={f.name} className="tile tile-link flex items-center gap-3">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-ok-led/10 ring-1 ring-accent-line/30">
              <FileSpreadsheet className="h-5 w-5 text-ok" aria-hidden /></span>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold text-fg-strong">{pretty(f.name, "실험 셋팅 워크북")}</div>
              <div className="mt-1 flex flex-wrap gap-1">
                <span className="chip">1 · 장비 셋팅</span>
                <span className="chip">2 · 측정값 입력 → 자동 PASS/FAIL</span>
              </div>
              <div className="mt-1 truncate text-xs text-fg-subtle">{f.name} · {kb(f.size)} · {when(f.modified)}</div>
            </div>
            <a className="btn-primary shrink-0" href={f.url} download={f.name} aria-label={`${f.name} 내려받기`}><Download className="h-4 w-4" aria-hidden />XLSX</a>
          </li>
        ))}
      </ul>
    </article>
  );
}

export default function EngineeringStudio({ files }: { files: FileInfo[] }) {
  const { schematics, sims, labs } = studioFiles(files);
  const hasModels = files.some(f => f.kind === "glb" && f.url.includes("/mcad/"));
  if (!hasModels && !schematics.length && !sims.length && !labs.length) return null;
  return (
    <section className="panel overflow-hidden" aria-labelledby="studio-h">
      <div className="relative flex flex-wrap items-center gap-2 border-b border-line px-5 py-3.5">
        <span aria-hidden className="pointer-events-none absolute inset-0" style={{ backgroundImage: "var(--grad-surface-hero)" }} />
        <h2 id="studio-h" className="t-section relative">공학 스튜디오</h2>
        <span className="relative text-sm text-fg-muted">AI가 만든 회로도 · 시뮬레이터 · 실험 시트를 화면에서 바로 확인합니다</span>
        <span className="relative ml-auto flex flex-wrap gap-1.5">
          {schematics.length > 0 && <span className="chip num">회로도 {schematics.length}</span>}
          {sims.length > 0 && <span className="chip num">시뮬레이터 {sims.length}</span>}
          {labs.length > 0 && <span className="chip num">실험 시트 {labs.length}</span>}
        </span>
      </div>
      <div className="grid gap-4 p-4 xl:grid-cols-2">
        {hasModels && <Suspense fallback={<p>3D 뷰어 준비 중…</p>}><Model3DViewer files={files}/></Suspense>}
        {schematics.length > 0 && <SchematicViewer files={schematics} />}
        {sims.length > 0 && <SimulatorPreview files={sims} />}
        {labs.length > 0 && <LabSheets files={labs} />}
      </div>
    </section>
  );
}
