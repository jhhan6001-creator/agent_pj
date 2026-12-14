// Platform 1.7.0 모바일 빠른 입력 (+)
//  - [실험 사진·파형 찍어 올리기]: 후면 카메라(capture="environment")로 찍어 과제 입력 자료에 첨부 + 과제 스레드 알림
//    사진은 폰에서 긴 변 1600px JPEG 로 줄여 보낸다. 지식창고(RAG) 자동 등록은 유료 이미지 분석이 필요해 하지 않는다.
//  - [10초 음성 메모]: 브라우저 음성 인식으로 받아 적고, 규칙 기반(모델 호출 없음)으로 병목 보고 / 아이디어방 메모로 정리
import { useEffect, useRef, useState } from "react";
import { Camera, Mic, Square } from "lucide-react";
import { api, type Bottleneck, type Project } from "../api/client";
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
        {list.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code ? `${p.project_code} ` : ""}{p.project_name}</option>)}
      </select></label>
  );
}

export function FieldCapture({ open, onClose, projects, toast, onDone }: { open: boolean; onClose: () => void; projects: Project[]; toast: Toast; onDone: () => void }) {
  const [pid, setPid] = useState("");
  const [photo, setPhoto] = useState<{ name: string; data: string } | null>(null);
  const [caption, setCaption] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!open) { setPhoto(null); setCaption(""); } }, [open]);
  const pick = async (f?: File) => {
    if (!f) return;
    try { setPhoto({ name: f.name || "photo.jpg", data: await shrinkPhoto(f) }); } catch (e: any) { toast(e.message, "err"); }
  };
  const send = async () => {
    if (!pid || !photo) return;
    setBusy(true);
    try {
      const r = await api.uploadPhoto(pid, { name: photo.name.replace(/\.\w+$/, ".jpg"), data_url: photo.data, caption: caption.trim() });
      toast(`사진을 과제에 첨부했습니다${r.slack ? " · Slack 스레드에도 알렸습니다" : ""}.`, "ok");
      onClose(); onDone();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  return (
    <MobileBottomSheet open={open} onClose={onClose} title="실험 사진·파형 올리기"
      footer={<div className="grid grid-cols-2 gap-2"><button className="btn-ghost justify-center" onClick={onClose}>취소</button>
        <button className="btn-primary justify-center" disabled={busy || !pid || !photo} onClick={send}>{busy ? "올리는 중…" : "첨부"}</button></div>}>
      <div className="space-y-3 px-4 py-3">
        <ProjectSelect value={pid} onChange={setPid} projects={projects} />
        <label className="btn-ghost touch w-full cursor-pointer justify-center py-3 text-base">
          <Camera className="h-5 w-5" />{photo ? "다시 찍기" : "카메라로 찍기 · 사진 선택"}
          <input type="file" accept="image/*" capture="environment" className="sr-only" onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
        </label>
        {photo && <img src={photo.data} alt="첨부할 사진 미리보기" className="max-h-56 w-full border border-line object-contain" />}
        <textarea className="input h-20" value={caption} onChange={(e) => setCaption(e.target.value)} maxLength={500}
          placeholder="무엇을 찍었는지 (예: 2차 시제품 RF 출력 파형, 3 W · 1 MHz)" />
        <p className="text-xs text-zinc-400">과제 입력 자료에 저장하고 과제 스레드에 알립니다. 지식창고 검색 등록은 PC에서 자료 등록으로 진행하세요.</p>
      </div>
    </MobileBottomSheet>
  );
}

type Rec = { start: () => void; stop: () => void; abort: () => void; lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: any) => void) | null; onend: (() => void) | null; onerror: ((e: any) => void) | null };
const SpeechCtor = (): (new () => Rec) | null => {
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
  const [kind, setKind] = useState<"bottleneck" | "idea">("idea");
  const [pid, setPid] = useState("");
  const [busy, setBusy] = useState(false);
  const r = useRef<Rec | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const supported = typeof window !== "undefined" && !!SpeechCtor();

  const stop = () => { window.clearInterval(timer.current); r.current?.stop(); setRec(false); };
  useEffect(() => { if (!open) { r.current?.abort(); window.clearInterval(timer.current); setRec(false); setText(""); setPid(""); } }, [open]);
  useEffect(() => { if (text) { setKind(classifyMemo(text)); setPid((p) => p || guessProject(text, kind === "idea" ? projects.filter((x) => x.lifecycle_stage === "IDEA") : projects)); } }, [text]); // eslint-disable-line react-hooks/exhaustive-deps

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
          <button className={`touch flex w-full items-center justify-center gap-2 rounded-sm border py-4 text-base ${rec ? "border-[#E94F45] text-rose-200" : "border-line-strong text-zinc-100"}`}
            onClick={rec ? stop : startRec} aria-pressed={rec}>
            {rec ? <><Square className="h-5 w-5" />멈추기 <span className="mono text-sm text-zinc-400">{left}s</span></> : <><Mic className="h-5 w-5" />누르고 10초 동안 말하기</>}
          </button>
        ) : <p className="text-sm text-amber-300">이 브라우저는 음성 인식을 지원하지 않습니다. 키보드의 마이크(받아쓰기) 버튼으로 입력하세요.</p>}
        <textarea className="input h-28" value={text} onChange={(e) => setText(e.target.value)}
          placeholder="예: 기구개발팀 도면 회신이 늦어서 2차 목업 조립이 다음 주 화요일로 밀릴 것 같아요" />
        {text.trim() && (
          <>
            <div className="flex rounded-sm border border-line p-0.5" role="group" aria-label="정리 방식">
              <button className={`seg flex-1 ${kind === "bottleneck" ? "seg-on" : ""}`} onClick={() => setKind("bottleneck")}>병목 보고</button>
              <button className={`seg flex-1 ${kind === "idea" ? "seg-on" : ""}`} onClick={() => setKind("idea")}>아이디어방 메모</button>
            </div>
            <ProjectSelect value={pid} onChange={setPid} projects={projects} ideasOnly={kind === "idea"} />
            <p className="text-xs text-zinc-400">{kind === "bottleneck"
              ? "사유 · 관련 부서 · 해소 예정일을 문장에서 찾아 병목 보고 양식에 채웁니다. 확인 후 등록하세요."
              : "말한 내용을 그대로 아이디어방 메모로 남기고 Slack 과제 채널에도 알립니다."} 정리는 규칙 기반이라 AI 요금이 들지 않습니다.</p>
          </>
        )}
        {supported && <p className="text-xs text-zinc-500">음성 인식은 폰 · 브라우저가 제공하는 받아쓰기 서비스를 사용합니다.</p>}
      </div>
    </MobileBottomSheet>
  );
}
