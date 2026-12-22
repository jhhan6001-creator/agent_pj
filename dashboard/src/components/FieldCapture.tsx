// Platform 1.7.0 모바일 빠른 입력 (+)
//  - [실험 사진·파형 찍어 올리기]: 후면 카메라(capture="environment")로 찍어 과제 입력 자료에 첨부 + 과제 스레드 알림
//    사진은 폰에서 긴 변 1600px JPEG 로 줄여 보낸다. 지식창고(RAG) 자동 등록은 유료 이미지 분석이 필요해 하지 않는다.
//  - [10초 음성 메모]: 브라우저 음성 인식으로 받아 적고, 규칙 기반(모델 호출 없음)으로 병목 보고 / 아이디어방 메모로 정리
import { useEffect, useRef, useState } from "react";
import { Square } from "lucide-react";
import { IconCamera, IconVoice } from "./icons/AxIcons";
import { api, type Bottleneck, type Project, projectLabel } from "../api/client";
import MobileBottomSheet from "./MobileBottomSheet";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const BN_WORDS = /(지연|밀리|밀림|밀려|늦어|늦게|안\s?와|안\s?옴|못\s?받|대기\s?중|병목|납기|입고|회신\s?없|막혀|막힘|보류)/;
/** 음성 메모 → 병목 보고인지 아이디어 메모인지 (규칙 기반 · 순수 함수) */
export const classifyMemo = (text: string): "bottleneck" | "idea" => (BN_WORDS.test(text) ? "bottleneck" : "idea");

/** 문장에 나온 과제 코드나 과제 이름으로 과제를 추정 (못 찾으면 "") — 순수 함수 */
export function guessProject(text: string, projects: Pick<Project, "project_id" | "project_name" | "project_code">[]): string {
  const t = text.replace(/\s+/g, "").toLowerCase();
  const byCode = projects.find((p) => p.project_code && t.includes(p.project_code.replace(/\s+/g, "").toLowerCase()));
  if (byCode) return byCode.project_id;
  let best = "", score = 0;
  for (const p of projects) {
    const words = p.project_name.split(/[\s·,/()]+/).filter((w) => w.length >= 2);
    const hit = words.filter((w) => t.includes(w.toLowerCase())).length;
    if (hit > score) { score = hit; best = p.project_id; }
  }
  return best;
}

async function shrinkPhoto(file: File, max = 1600): Promise<string> {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    await new Promise<void>((ok, bad) => { img.onload = () => ok(); img.onerror = () => bad(new Error("사진을 열 수 없습니다.")); img.src = url; });
    const k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
    const c = document.createElement("canvas");
    c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
    c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.82);
  } finally { URL.revokeObjectURL(url); }
}

function ProjectSelect({ value, onChange, projects, ideasOnly = false }: { value: string; onChange: (v: string) => void; projects: Project[]; ideasOnly?: boolean }) {
  const list = ideasOnly ? projects.filter((p) => p.lifecycle_stage === "IDEA") : projects.filter((p) => p.lifecycle_stage !== "ARCHIVED");
  return (
    <label className="block"><span className="label">{ideasOnly ? "아이디어방" : "과제 (스레드에 첨부)"}</span>
      <select className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">선택하세요</option>
        {list.map((p) => <option key={p.project_id} value={p.project_id}>{projectLabel(p)}</option>)}
      </select></label>
  );
}

type PhotoItem = { id: string; name: string; data: string; state: "ready" | "sending" | "ok" | "fail"; error?: string; slack?: boolean };
const newKey = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`);
const isNetworkError = (e: any) => e instanceof TypeError || /network|fetch|Failed to fetch|Load failed/i.test(String(e?.message || ""));

/** 1.22.0: 사진 1장 전송. 같은 시도 번호로 통신 오류 시 1회 자동 재시도 → 서버는 한 건으로 합친다 */
export async function sendPhotoOnce(pid: string, item: Pick<PhotoItem, "id" | "name" | "data">, caption: string,
  upload: typeof api.uploadPhoto = api.uploadPhoto) {
  const body = { name: item.name.replace(/\.\w+$/, ".jpg"), data_url: item.data, caption, client_request_id: item.id };
  try { return await upload(pid, body); } catch (e: any) {
    if (!isNetworkError(e)) throw e;
    return await upload(pid, body);
  }
}

export function FieldCapture({ open, onClose, projects, toast, onDone, defaultProjectId = "" }: { open: boolean; onClose: () => void; projects: Project[]; toast: Toast; onDone: () => void; defaultProjectId?: string }) {
  const [pid, setPidState] = useState(defaultProjectId);
  const [photos, setPhotos] = useState<PhotoItem[]>([]);
  const [caption, setCaption] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!open) { setPhotos([]); setCaption(""); } else setPidState(defaultProjectId); }, [open, defaultProjectId]);
  // 과제를 바꾸면 아직 저장되지 않은 사진은 새 시도 번호로 (같은 사진의 다른 과제 첨부는 별도 건)
  const setPid = (v: string) => { setPidState(v); setPhotos((list) => list.map((x) => (x.state === "ok" ? x : { ...x, id: newKey(), state: "ready", error: undefined }))); };
  const pick = async (fl?: FileList | null) => {
    if (!fl?.length) return;
    for (const f of Array.from(fl).slice(0, 6)) {
      try { const data = await shrinkPhoto(f); setPhotos((list) => [...list, { id: newKey(), name: f.name || "photo.jpg", data, state: "ready" }]); }
      catch (e: any) { toast(e.message, "err"); }
    }
  };
  const pending = photos.filter((x) => x.state === "ready" || x.state === "fail");
  const target = projects.find((x) => x.project_id === pid);
  const send = async () => {
    if (!pid || !pending.length) return;
    setBusy(true);
    let ok = 0, fail = 0, slack = false;
    for (const item of pending) {
      setPhotos((list) => list.map((x) => (x.id === item.id ? { ...x, state: "sending", error: undefined } : x)));
      try {
        const r = await sendPhotoOnce(pid, item, caption.trim());
        ok += 1; slack = slack || !!r.slack;
        setPhotos((list) => list.map((x) => (x.id === item.id ? { ...x, state: "ok", slack: !!r.slack } : x)));
      } catch (e: any) {
        fail += 1;
        setPhotos((list) => list.map((x) => (x.id === item.id ? { ...x, state: "fail", error: e?.message || "전송 실패" } : x)));
      }
    }
    setBusy(false);
    if (fail) { toast(`사진 ${ok}장 저장 · ${fail}장 실패. 실패한 사진만 다시 보낼 수 있습니다.`, "err"); if (ok) onDone(); return; }
    toast(`사진 ${ok}장을 과제에 첨부했습니다${slack ? " · Slack 스레드에도 알렸습니다" : ""}.`, "ok");
    onClose(); onDone();
  };
  const anyFail = photos.some((x) => x.state === "fail");
  return (
    <MobileBottomSheet open={open} onClose={onClose} title="실험 사진·파형 올리기"
      footer={<div className="grid grid-cols-2 gap-2"><button className="btn-ghost justify-center" onClick={onClose}>{photos.some((x) => x.state === "ok") ? "닫기" : "취소"}</button>
        <button className="btn-primary justify-center" disabled={busy || !pid || !pending.length} onClick={send}>
          {busy ? "올리는 중…" : anyFail ? `실패한 ${pending.length}장 다시 보내기` : "첨부"}</button></div>}>
      <div className="space-y-3 px-4 py-3">
        <fieldset disabled={busy}><ProjectSelect value={pid} onChange={setPid} projects={projects} /></fieldset>
        <label className="btn-ghost touch w-full cursor-pointer justify-center py-3 text-base">
          <IconCamera className="h-5 w-5" />{photos.length ? "사진 더 찍기 · 추가" : "카메라로 찍기 · 사진 선택"}
          <input type="file" accept="image/*" capture="environment" multiple className="sr-only" onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
        </label>
        {photos.length > 0 && (
          <ul className="grid grid-cols-3 gap-2" aria-label="첨부할 사진">
            {photos.map((x) => (
              <li key={x.id} className="relative">
                <img src={x.data} alt={`${x.name} 미리보기`} className="h-24 w-full border border-line object-cover" />
                <span className={`absolute inset-x-0 bottom-0 px-1 py-0.5 text-center text-meta ${x.state === "ok" ? "bg-ok-tint/80 text-ok" : x.state === "fail" ? "bg-danger-tint/80 text-danger" : x.state === "sending" ? "bg-surface/80 text-fg" : "bg-surface/70 text-fg-secondary"}`}
                  title={x.error || ""}>
                  {x.state === "ok" ? "저장됨" : x.state === "fail" ? "실패" : x.state === "sending" ? "전송 중" : "대기"}
                </span>
                {x.state !== "ok" && x.state !== "sending" && (
                  <button type="button" aria-label={`${x.name} 빼기`} className="absolute right-0 top-0 bg-surface/80 px-1 text-xs text-fg"
                    onClick={() => setPhotos((list) => list.filter((y) => y.id !== x.id))}>×</button>
                )}
              </li>
            ))}
          </ul>
        )}
        <textarea className="input h-20" value={caption} onChange={(e) => setCaption(e.target.value)} maxLength={500}
          placeholder="무엇을 찍었는지 (예: 2차 시제품 RF 출력 파형, 3 W · 1 MHz)" />
        <p className="text-xs text-fg-muted">{target ? `첨부 대상: ${projectLabel(target)}` : "과제를 선택하세요"} · 과제 자료에 저장 · 스레드에 알림</p>
      </div>
    </MobileBottomSheet>
  );
}

type Rec = { start: () => void; stop: () => void; abort: () => void; lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: any) => void) | null; onend: (() => void) | null; onerror: ((e: any) => void) | null };
export const SpeechCtor = (): (new () => Rec) | null => {
  const w = window as any;
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
};
const LIMIT_S = 10;

export function VoiceMemo({ open, onClose, projects, toast, onDone, onBottleneck }: {
  open: boolean; onClose: () => void; projects: Project[]; toast: Toast; onDone: () => void;
  onBottleneck: (init: Partial<Bottleneck>) => void;
}) {
  const [text, setText] = useState("");
  const [rec, setRec] = useState(false);
  const [left, setLeft] = useState(LIMIT_S);
  const manual = useRef(false);
  const [kind, setKind] = useState<"bottleneck" | "idea">("idea");
  const [pid, setPid] = useState("");
  const [busy, setBusy] = useState(false);
  const r = useRef<Rec | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const supported = typeof window !== "undefined" && !!SpeechCtor();

  const stop = () => { window.clearInterval(timer.current); r.current?.stop(); setRec(false); };
  useEffect(() => { if (!open) { manual.current = false; r.current?.abort(); window.clearInterval(timer.current); setRec(false); setText(""); setPid(""); } }, [open]);
  useEffect(() => { if (text) { if (!manual.current) setKind(classifyMemo(text)); setPid((p) => p || guessProject(text, kind === "idea" ? projects.filter((x) => x.lifecycle_stage === "IDEA") : projects)); } }, [text]); // eslint-disable-line react-hooks/exhaustive-deps

  const startRec = () => {
    const C = SpeechCtor();
    if (!C) return;
    const s = new C();
    s.lang = "ko-KR"; s.interimResults = true; s.continuous = true;
    let base = text ? text + " " : "";
    s.onresult = (e: any) => {
      let finalT = "", interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript;
        if (e.results[i].isFinal) finalT += t; else interim += t;
      }
      if (finalT) base += finalT;
      setText((base + interim).trim());
    };
    s.onerror = (e: any) => { toast(e?.error === "not-allowed" ? "마이크 권한을 허용해 주세요." : "음성을 인식하지 못했습니다. 다시 시도하세요.", "err"); };
    s.onend = () => { window.clearInterval(timer.current); setRec(false); };
    r.current = s;
    try { s.start(); } catch { return; }
    try { navigator.vibrate?.(10); } catch { /* 지원 안 함 */ }
    setRec(true); setLeft(LIMIT_S);
    const t0 = Date.now();
    timer.current = window.setInterval(() => {
      const l = LIMIT_S - Math.floor((Date.now() - t0) / 1000);
      setLeft(Math.max(0, l));
      if (l <= 0) stop();
    }, 250);
  };

  const submit = async () => {
    const body = text.trim();
    if (!body) return;
    setBusy(true);
    try {
      if (kind === "bottleneck") {
        const p = await api.parseBottleneck(body);
        onBottleneck({ ...p, project_id: pid });
      } else {
        if (!pid) throw new Error("아이디어방을 선택하세요.");
        await api.addNote(pid, body);
        toast("아이디어방에 음성 메모를 남겼습니다.", "ok");
        onClose(); onDone();
      }
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };

  return (
    <MobileBottomSheet open={open} onClose={onClose} title="10초 음성 메모"
      footer={<div className="grid grid-cols-2 gap-2"><button className="btn-ghost justify-center" onClick={onClose}>취소</button>
        <button className="btn-primary justify-center" disabled={busy || rec || !text.trim() || (kind === "idea" && !pid)} onClick={submit}>
          {kind === "bottleneck" ? "병목 보고로 정리" : "메모 저장"}</button></div>}>
      <div className="space-y-3 px-4 py-3">
        {supported ? (
          <button className={`touch flex w-full items-center justify-center gap-2 rounded-md border py-4 text-base ${rec ? "border-danger-icon text-danger" : "border-line-strong text-fg-strong"}`}
            onClick={rec ? stop : startRec} aria-pressed={rec}>
            {rec ? <><Square className="h-5 w-5" />멈추기 <span className="mono text-sm text-fg-muted">{left}s</span></> : <><IconVoice className="h-5 w-5" />누르고 10초 동안 말하기</>}
          </button>
        ) : <p className="text-sm text-warn">이 브라우저는 음성 인식을 지원하지 않습니다. 키보드의 마이크(받아쓰기) 버튼으로 입력하세요.</p>}
        <textarea className="input h-28" value={text} onChange={(e) => setText(e.target.value)}
          placeholder="예: 기구개발팀 도면 회신이 늦어서 2차 목업 조립이 다음 주 화요일로 밀릴 것 같아요" />
        {text.trim() && (
          <>
            <div className="flex rounded-md border border-line p-0.5" role="group" aria-label="정리 방식">
              <button className={`seg flex-1 ${kind === "bottleneck" ? "seg-on" : ""}`} onClick={() => { manual.current = true; setKind("bottleneck"); setPid(""); }}>병목 보고</button>
              <button className={`seg flex-1 ${kind === "idea" ? "seg-on" : ""}`} onClick={() => { manual.current = true; setKind("idea"); setPid(""); }}>아이디어방 메모</button>
            </div>
            <ProjectSelect value={pid} onChange={setPid} projects={projects} ideasOnly={kind === "idea"} />
            <p className="text-xs text-fg-muted">{kind === "bottleneck"
              ? "사유 · 관련 부서 · 해소 예정일을 문장에서 찾아 병목 보고 양식에 채웁니다. 확인 후 등록하세요."
              : "말한 내용을 그대로 아이디어방 메모로 남기고 Slack 과제 채널에도 알립니다."} 정리는 규칙 기반이라 AI 요금이 들지 않습니다.</p>
          </>
        )}
        {supported && <p className="text-xs text-fg-subtle">음성 인식은 폰 · 브라우저가 제공하는 받아쓰기 서비스를 사용합니다.</p>}
      </div>
    </MobileBottomSheet>
  );
}
