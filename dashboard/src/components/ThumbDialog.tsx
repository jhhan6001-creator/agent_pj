// 4.29.0 과제 썸네일 창 (ADR 049): 크게 보기 · 새 그림 고르기(파일 · 끌어 놓기 · 붙여넣기 · 휴대폰 사진) · 보이는 부분 맞추기 · 전에 쓰던 그림으로 되돌리기
//  · 보이는 부분만 정사각형으로 잘라 보낸다. 원본 파일과 촬영 위치 같은 사진 정보는 이 PC · 휴대폰을 떠나지 않는다.
//  · 그림을 가장 작게 하면 전체가 들어오고 남는 곳은 흰색이다(가로로 긴 도면 · 화면 캡처).
import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent, type PointerEvent } from "react";
import { RotateCcw, Sparkles } from "lucide-react";
import { api, thumbUrl } from "../api/client";
import { useProject, useProjects } from "../context/ProjectsContext";
import useLoad from "../hooks/useLoad";
import { BEAUTY_MED_PRESETS, matchBeautyMedPreset } from "../lib/beautyMedAssets";
import { whenText } from "../lib/when";
import FileImage from "./FileImage";
import { IconCamera, IconImage } from "./icons/AxIcons";
import { ProjectThumb } from "./ProjectThumb";
import { LoadFail, STALE } from "./LoadState";
import { SheetDialog, useSheet } from "./SheetDialog";
import { Word } from "./ui";

/** 칸 가운데에 놓인 그림 위치(그림 픽셀) · 크기 1 = 짧은 변이 칸에 꽉 참 */
interface View { x: number; y: number; zoom: number }
const MAX_ZOOM = 5, MIN_SIDE = 64, OUT_MAX = 1024;
const FILES = "image/jpeg,image/png,image/webp"; // 이렇게 적어 두면 아이폰이 HEIC 사진을 JPG 로 바꿔 준다
const MOVES: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

const shortSide = (img: HTMLImageElement) => Math.min(img.naturalWidth, img.naturalHeight);
const wholeZoom = (img: HTMLImageElement) => shortSide(img) / Math.max(img.naturalWidth, img.naturalHeight);

/** 칸 밖으로 벗어나지 않게 맞춘다. 칸보다 짧은 방향은 늘 한가운데 */
function settle(img: HTMLImageElement, v: View): View {
  const zoom = Math.min(MAX_ZOOM, Math.max(wholeZoom(img), v.zoom));
  const side = shortSide(img) / zoom;
  const fit = (at: number, len: number) => (side >= len ? len / 2 : Math.min(len - side / 2, Math.max(side / 2, at)));
  return { zoom, x: fit(v.x, img.naturalWidth), y: fit(v.y, img.naturalHeight) };
}

async function openImage(file: Blob): Promise<HTMLImageElement> {
  const img = new Image();
  img.src = URL.createObjectURL(file);
  try {
    await img.decode();
  } catch {
    URL.revokeObjectURL(img.src);
    throw new Error("이 파일은 그림으로 열 수 없습니다. JPG · PNG · WebP 파일로 올려 주세요.");
  }
  if (shortSide(img) < MIN_SIDE) {
    URL.revokeObjectURL(img.src);
    throw new Error(`그림이 너무 작습니다. 가로 · 세로 ${MIN_SIDE}픽셀 이상인 그림을 올려 주세요.`);
  }
  return img;
}

function cut(img: HTMLImageElement, view: View): Promise<Blob> {
  const side = shortSide(img) / view.zoom;
  const out = Math.min(OUT_MAX, Math.max(MIN_SIDE, Math.round(side)));
  const k = out / side;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = out;
  const g = canvas.getContext("2d");
  if (!g) return Promise.reject(new Error("이 브라우저에서는 그림을 자를 수 없습니다."));
  g.fillStyle = "white";
  g.fillRect(0, 0, out, out);
  g.imageSmoothingQuality = "high";
  g.drawImage(img, out / 2 - view.x * k, out / 2 - view.y * k, img.naturalWidth * k, img.naturalHeight * k);
  return new Promise((ok, no) => canvas.toBlob((b) => (b ? ok(b) : no(new Error("그림을 저장하지 못했습니다. 다시 시도해 주세요."))), "image/jpeg", 0.92));
}

/** 맞춘 그대로를 어떤 크기의 칸에도 그린다 (큰 칸 · 목록 미리보기) */
function Framed({ img, view }: { img: HTMLImageElement; view: View }) {
  const side = shortSide(img) / view.zoom;
  const pct = (n: number) => `${(n / side) * 100}%`;
  return (
    <img src={img.src} alt="" draggable={false} className="pointer-events-none absolute max-w-none select-none"
      style={{ width: pct(img.naturalWidth), height: pct(img.naturalHeight), left: pct(side / 2 - view.x), top: pct(side / 2 - view.y) }} />
  );
}

/** 끌어서 옮기고, 휠 · 두 손가락 · 방향키와 + − 로도 맞춘다 */
function CropBox({ img, view, onView }: { img: HTMLImageElement; view: View; onView: (v: View) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const fingers = useRef(new Map<number, { x: number; y: number }>());
  const latest = useRef(view);
  latest.current = view;
  /** 화면에서 움직인 거리(px)와 확대 배수 */
  const change = (dx: number, dy: number, times = 1) => {
    const v = latest.current;
    const per = shortSide(img) / v.zoom / (box.current?.clientWidth || 1);
    latest.current = settle(img, { x: v.x - dx * per, y: v.y - dy * per, zoom: v.zoom * times });
    onView(latest.current);
  };
  const wheel = useRef(change);
  wheel.current = change;
  useEffect(() => {
    const el = box.current;
    const onWheel = (e: WheelEvent) => { e.preventDefault(); wheel.current(0, 0, Math.exp(-e.deltaY * 0.0015)); };
    el?.addEventListener("wheel", onWheel, { passive: false });
    return () => el?.removeEventListener("wheel", onWheel);
  }, []);
  const onMove = (e: PointerEvent) => {
    const from = fingers.current.get(e.pointerId);
    if (!from) return;
    const to = { x: e.clientX, y: e.clientY };
    const other = [...fingers.current].find(([id]) => id !== e.pointerId)?.[1];
    fingers.current.set(e.pointerId, to);
    if (!other) { change(to.x - from.x, to.y - from.y); return; }
    const gap = (p: { x: number; y: number }) => Math.max(1, Math.hypot(p.x - other.x, p.y - other.y));
    change((to.x - from.x) / 2, (to.y - from.y) / 2, gap(to) / gap(from));
  };
  const onUp = (e: PointerEvent) => { fingers.current.delete(e.pointerId); };
  const onKey = (e: KeyboardEvent) => {
    const move = MOVES[e.key];
    if (move) change(move[0] * 12, move[1] * 12);
    else if (e.key === "+" || e.key === "=") change(0, 0, 1.1);
    else if (e.key === "-") change(0, 0, 1 / 1.1);
    else return;
    e.preventDefault();
  };
  return (
    <div ref={box} role="group" tabIndex={0} data-vaul-no-drag aria-label="보이는 부분 맞추기. 방향키로 옮기고 + − 로 크기를 바꿉니다"
      className="relative aspect-square w-full cursor-grab touch-none overflow-hidden rounded-xl border border-line-strong bg-surface active:cursor-grabbing"
      onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY }); }}
      onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp} onKeyDown={onKey}>
      <Framed img={img} view={view} />
    </div>
  );
}

export default function ThumbDialog({ projectId, onClose: closeNow, toast }: {
  projectId: string; onClose: () => void; toast: (t: string, tone?: "info" | "ok" | "err") => void;
}) {
  const sheet = useSheet(closeNow);
  const { mobile, close } = sheet;
  const { reload } = useProjects();
  const project = useProject(projectId);
  const sha = project?.thumb?.sha ?? "";
  // 다른 팀원이 방금 바꾼 그림도 바로 보인다 (목록의 sha 가 바뀌면 다시 받는다)
  const { data: info, lost, load } = useLoad(() => api.thumb(projectId), [projectId], sha);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const [view, setView] = useState<View>({ x: 0, y: 0, zoom: 1 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [over, setOver] = useState(false);
  const [generating, setGenerating] = useState(false);
  const generation = useRef<AbortController | null>(null);
  useEffect(() => () => generation.current?.abort(), []);
  const picker = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);

  useEffect(() => () => { if (img) URL.revokeObjectURL(img.src); }, [img]);

  const canEdit = !!info?.can_edit;
  const choose = async (file?: Blob | null) => {
    if (!file || !canEdit || busy || generation.current) return;
    setError("");
    try {
      const next = await openImage(file);
      setView(settle(next, { x: next.naturalWidth / 2, y: next.naturalHeight / 2, zoom: 1 }));
      setImg(next);
    } catch (e) { setError((e as Error).message); }
  };
  const latestChoose = useRef(choose);
  latestChoose.current = choose;
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const file = Array.from(e.clipboardData?.files ?? []).find((f) => f.type.startsWith("image/"));
      if (file) { e.preventDefault(); latestChoose.current(file); }
    };
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
  }, []);

  const apply = async (job: () => Promise<unknown>, done: string) => {
    if (generation.current || busy) return;
    setBusy(true);
    setError("");
    try {
      await job();
      await reload();
      toast(done, "ok");
      close();
    } catch (e) { setError((e as Error).message); setBusy(false); }
  };
  const save = () => apply(async () => { if (img) await api.uploadThumb(projectId, await cut(img, view)); }, "썸네일을 올렸습니다. 모든 팀원에게 같은 그림이 보입니다.");
  const restore = (to: string) => apply(() => api.restoreThumb(projectId, to), to ? "전에 쓰던 그림으로 바꿨습니다." : "기본 그림으로 되돌렸습니다.");
  const pickPreset = async (url: string) => {
    if (!canEdit || busy || generation.current) return;
    setError("");
    try {
      const res = await fetch(url);
      if (!res.ok) throw new Error("스튜디오 그림을 불러오지 못했습니다.");
      await choose(await res.blob());
    } catch (e) { setError((e as Error).message); }
  };

  const preset = matchBeautyMedPreset(project) ?? BEAUTY_MED_PRESETS[BEAUTY_MED_PRESETS.length - 1];
  const generate = async (personal: boolean) => {
    if (!canEdit || !(personal ? info?.can_generate_personal : info?.can_generate) || busy || generation.current) return;
    const controller = new AbortController();
    generation.current = controller;
    setGenerating(true);
    setError("");
    try {
      const raw = await api.generateThumb(projectId, preset.id, controller.signal, personal);
      const next = await openImage(raw);
      if (controller.signal.aborted) { URL.revokeObjectURL(next.src); return; }
      setView(settle(next, { x: next.naturalWidth / 2, y: next.naturalHeight / 2, zoom: 1 }));
      setImg(next);
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof TypeError ? "서버에 연결하지 못했습니다. 연결을 확인한 뒤 다시 시도하세요." : (e as Error).message);
    } finally {
      generation.current = null;
      if (!controller.signal.aborted) setGenerating(false);
    }
  };

  if (!project) return null;
  const thumb = info?.thumb;
  const whole = img ? wholeZoom(img) : 1;
  const drop = canEdit && !generating && !busy ? {
    onDragOver: (e: DragEvent) => { e.preventDefault(); setOver(true); },
    onDragLeave: (e: DragEvent) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); },
    onDrop: (e: DragEvent) => { e.preventDefault(); setOver(false); choose(e.dataTransfer.files[0]); },
  } : {};

  const picture = img ? <CropBox img={img} view={view} onView={setView} />
    : thumb ? <FileImage src={thumbUrl(projectId, thumb.sha)} alt={`${project.project_name} 썸네일`} className="aspect-square w-full rounded-xl border border-line object-cover"
        lost={<div className="grid aspect-square w-full place-items-center rounded-xl border border-line bg-surface-subtle"><Word tone="warn" shape="warn">그림을 불러오지 못했습니다</Word></div>} />
      : canEdit ? (
        <button type="button" disabled={generating} onClick={() => picker.current?.click()}
          className="flex aspect-square w-full flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-line-control bg-surface-subtle px-6 text-t4-sub text-fg-secondary hover:bg-surface-hover">
          <IconImage className="h-7 w-7 text-accent-icon" strokeWidth={1.5} aria-hidden />
          {mobile ? "눌러서 사진 고르기" : "그림을 여기로 끌어 놓거나 눌러서 고르세요"}
        </button>
      ) : <div className="grid aspect-square w-full place-items-center rounded-xl border border-line bg-surface-subtle"><ProjectThumb id={projectId} size={120} className="border-transparent" /></div>;

  const side = img ? (
    <>
      <label className="block w-full">
        <span className="label">크기</span>
        <input type="range" data-vaul-no-drag className="w-full" min={Math.log(whole)} max={Math.log(MAX_ZOOM)} step={0.01} value={Math.log(view.zoom)}
          aria-valuetext={`${Math.round(view.zoom * 100)}%`} onChange={(e) => setView(settle(img, { ...view, zoom: Math.exp(Number(e.target.value)) }))} />
      </label>
      {whole < 0.99 && (
        <button type="button" className="btn-ghost" onClick={() => setView(settle(img, { ...view, zoom: view.zoom > whole + 0.01 ? whole : 1 }))}>
          {view.zoom > whole + 0.01 ? "그림 전체 넣기" : "칸에 꽉 채우기"}
        </button>
      )}
      <div>
        <span className="label">목록에서 보이는 모습</span>
        <div className="flex items-center gap-3" aria-hidden>
          {[48, 32, 24].map((px) => (
            <span key={px} style={{ width: px, height: px }} className={`relative shrink-0 overflow-hidden border border-line bg-surface ${px > 24 ? "rounded-lg" : "rounded-md"}`}>
              <Framed img={img} view={view} />
            </span>
          ))}
        </div>
      </div>
      <p className="text-t4-sub text-fg-muted">끌어서 위치를 맞추고 {mobile ? "두 손가락으로" : "휠로"} 크기를 바꿉니다.</p>
    </>
  ) : (
    <>
      <div className="space-y-0.5 text-t4-sub">
        <p className="break-keep font-semibold text-fg-strong">{project.project_name}</p>
        <p className="text-t5 text-fg-muted">{!info ? (lost ? "누가 올린 그림인지 확인하지 못했습니다" : "불러오는 중") : thumb ? `${thumb.by} 올림 · ${whenText(thumb.at)}` : "아직 올린 그림이 없어 기본 그림을 씁니다"}</p>
      </div>
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          <button type="button" data-autofocus className={thumb || info?.can_generate || info?.can_generate_personal ? "btn-ghost" : "btn-primary"} disabled={busy || generating} onClick={() => picker.current?.click()}>
            <IconImage className="h-4 w-4" aria-hidden />{thumb ? "다른 그림 고르기" : "그림 고르기"}
          </button>
          {mobile && <button type="button" className="btn-ghost" disabled={busy || generating} onClick={() => camera.current?.click()}><IconCamera className="h-4 w-4" aria-hidden />사진 찍기</button>}
        </div>
      )}
      {canEdit && (
        <div className="w-full space-y-1.5 border-t border-line pt-3">
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary" disabled={busy || generating || !info?.can_generate_personal}
              onClick={() => void generate(true)} aria-busy={generating}>
              <Sparkles className="h-4 w-4" aria-hidden />내 Gemini로 대표 이미지 만들기
            </button>
            {info?.can_generate && <button type="button" className="btn-ghost" disabled={busy || generating}
              onClick={() => void generate(false)}>팀 Gemini API로 만들기</button>}
          </div>
          {generating && <p role="status" className="text-t4-sub text-fg-secondary">대표 이미지를 준비합니다. 내 PC에 승인 창이 뜨면 확인하세요.</p>}
          <p className="text-t4-sub text-fg-muted">
            {info?.can_generate_personal ? `「${preset.title}」 구도를 참고합니다. 과제 제목·개요와 예시를 내 PC의 Gemini로 보내며 개인 구독 사용량이 적용됩니다.`
              : "내 PC의 최신 Connect와 Gemini 로그인을 확인하세요. 기존 파일이나 아래 예시도 선택할 수 있습니다."}
          </p>
        </div>
      )}
      {canEdit && !mobile && <p className="text-t4-sub text-fg-muted">끌어 놓거나 Ctrl+V로 붙여 넣어도 됩니다.</p>}
      {canEdit && (
        <div className="w-full">
          <span className="label">선행연구 기기 스튜디오 그림</span>
          <ul className="mt-1 grid grid-cols-3 gap-2">
            {BEAUTY_MED_PRESETS.map((p) => (
              <li key={p.id}>
                <button type="button" disabled={busy || generating} onClick={() => void pickPreset(p.url)} title={p.domain}
                  aria-label={`스튜디오 그림 고르기: ${p.title}`}
                  className="press flex w-full flex-col items-center gap-1 rounded-lg border border-line bg-surface p-1.5 text-left hover:bg-surface-hover">
                  <img src={p.url} alt="" loading="lazy" decoding="async" draggable={false} className="aspect-square w-full rounded-md border border-line object-cover" />
                  <span className="line-clamp-2 w-full break-keep text-xs font-medium leading-snug text-fg-strong">{p.title}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!!info?.past.length && (
        <div>
          <span className="label">전에 쓰던 그림</span>
          <ul className="flex flex-wrap gap-2">
            {info.past.map((x) => {
              const picture = <FileImage src={thumbUrl(projectId, x.sha, "s")} alt="" className="h-11 w-11 rounded-lg border border-line object-cover" lost={<span className="grid h-11 w-11 place-items-center rounded-lg border border-line text-fg-subtle"><IconImage className="h-4 w-4" aria-hidden /></span>} />;
              const text = `${x.by} 올림 · ${whenText(x.at)}`;
              return (
                <li key={x.sha} title={text}>
                  {canEdit ? <button type="button" className="press rounded-lg" disabled={busy || generating} aria-label={`이 그림으로 바꾸기: ${text}`} onClick={() => restore(x.sha)}>{picture}</button>
                    : <span role="img" aria-label={text}>{picture}</span>}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {canEdit && thumb && <button type="button" className="btn-ghost" disabled={busy || generating} onClick={() => restore("")}><RotateCcw className="h-4 w-4" aria-hidden />기본 그림으로 되돌리기</button>}
    </>
  );

  const foot = img ? (
    <>
      <button type="button" className="btn-ghost" disabled={busy} onClick={() => setImg(null)}>취소</button>
      <button type="button" className="btn-primary" disabled={busy} onClick={save}>{busy ? "올리는 중" : "이 그림으로 저장"}</button>
    </>
  ) : null;

  return (
    <SheetDialog sheet={sheet} title="과제 썸네일" width={640} backdrop={drop} locked={busy} note="한 번 올리면 모든 팀원이 같은 그림을 봅니다" footer={foot}>
      {lost && <LoadFail word={info ? STALE : "썸네일을 불러오지 못했습니다"} retry={load}>{lost}</LoadFail>}
      <div className="px-5 py-5 max-md:px-4 max-md:py-4">
        <div className="grid gap-5 md:grid-cols-[17rem_minmax(0,1fr)]">
          <div className="relative mx-auto w-full max-w-[17rem]">
            {picture}
            {over && <div className="pointer-events-none absolute inset-0 grid place-items-center rounded-xl border-2 border-accent-line bg-accent-soft text-t4 font-semibold text-accent-strong">여기에 놓으세요</div>}
          </div>
          <div className="flex min-w-0 flex-col items-start gap-4">{side}</div>
        </div>
        {error && <p role="alert" className="mt-4 text-t4-sub text-fg-secondary"><Word tone="danger" shape="stop" className="mr-2">바꾸지 못했습니다</Word>{error}</p>}
        <input ref={picker} type="file" accept={FILES} className="hidden" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
        <input ref={camera} type="file" accept="image/*" capture="environment" className="hidden" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
    </SheetDialog>
  );
}
