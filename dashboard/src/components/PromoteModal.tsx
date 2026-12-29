// v0.8 아이디어방 → 정식 프로젝트 등록 창
// 1) core/intake_brief.py 가 대화·첨부 PDF/PPT 로 초안 작성 (과제명 · EZT-26-XX · 추천 트랙 · 필요성/배경/문헌 근거 · 기술·재료 · 일정)
// 2) 팀장이 확인·수정 → 「정식 프로젝트 등록」 → lifecycle_stage=ACTIVE + 선택 트랙 파이프라인 착수
import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import { api, type Brief, type PromoteDraft } from "../api/client";
import { trackAssetKey } from "../lib/tactileAssets";
import { whenText } from "../lib/when";
import { useLinger } from "../hooks/useLinger";
import AiPulseBanner from "./AiPulseBanner";
import { OpticalPrism } from "./fx";
import { TactileIcon } from "./fx/TactileIcon";
import LoadState from "./LoadState";
import { SheetDialog, useSheet } from "./SheetDialog";
import { haptic } from "../lib/haptics";
import { Word } from "./ui";

const list = (v?: string[]) => (v ?? []).join(", ");
const split = (v: string) => v.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
const evText = (b: Brief) => (b.evidence ?? []).map((e) => (e.source ? `${e.point} — ${e.source}` : e.point)).join("\n");
// 긴 줄표는 자판에 없다. 띄어 쓴 붙임표 「내용 - 출처」도 받는다
const parseEv = (v: string) => v.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
  const cut = l.includes(" — ") ? " — " : " - ";
  const [point, ...rest] = l.split(cut);
  return { point: point.trim(), source: rest.join(cut).trim() };
});

export default function PromoteModal({ projectId, onClose, toast, onDone }: {
  projectId: string; onClose: () => void; toast: (t: string, tone?: "info" | "ok" | "err") => void; onDone: () => void;
}) {
  const sheet = useSheet(onClose);
  const [d, setD] = useState<PromoteDraft | null>(null);
  const [lost, setLost] = useState("");
  const [busy, setBusy] = useState<"" | "draft" | "submit">("");
  const [since, setSince] = useState(0);
  const [wrote, setWrote] = useState(false);
  const drafting = useLinger(busy === "draft", wrote ? "done" : "");
  const [f, setF] = useState({ title: "", code: "", track: "", necessity: "", background: "", evidence: "", tech: "",
    materials: "", weeks: 8, research: true });

  const fill = (x: PromoteDraft) => {
    setD(x);
    const b = x.brief || {};
    setF({ title: b.title || x.project_name || "", code: x.suggested_code || "", track: x.recommended_track || "", necessity: b.necessity || "",
      background: b.background || "", evidence: evText(b), tech: list(b.core_technologies), materials: list(b.materials_parts),
      weeks: b.total_weeks || 8, research: true });
  };
  const load = useCallback(() => api.promoteDraft(projectId)
    .then((x) => { if (Array.isArray(x?.tracks)) { fill(x); setLost(""); } else setLost("트랙 목록을 받지 못했습니다."); })
    .catch((e) => setLost(e.message || "응답이 없습니다.")), [projectId]);
  useEffect(() => { void load(); }, [load]);

  const draft = async () => {
    setBusy("draft"); setSince(Date.now()); setWrote(false);
    try { fill(await api.generateDraft(projectId)); setWrote(true); toast("초안을 썼습니다. 확인하고 고쳐 주세요.", "ok"); }
    catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const submit = async () => {
    setBusy("submit");
    try {
      await api.promoteWith(projectId, {
        track_type: f.track, run_research: f.research, project_code: f.code.trim().toUpperCase(),
        brief_updates: { title: f.title, necessity: f.necessity, background: f.background, evidence: parseEv(f.evidence),
          core_technologies: split(f.tech), materials_parts: split(f.materials), total_weeks: Number(f.weeks) || 8 },
      });
      haptic("success"); // 4.55.0
      toast(`정식 프로젝트로 등록했습니다.${f.research ? " 심층리서치부터 시작합니다." : ""}`, "ok");
      onDone();
      sheet.close();
    } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const set = (k: keyof typeof f) => (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setF((x) => ({ ...x, [k]: k === "research" ? (e.target as HTMLInputElement).checked : e.target.value }));
  const tracks = d?.tracks ?? [];
  const track = tracks.find((t) => t.track_type === f.track);
  // 채워진 단추는 지금 할 한 가지에만: 아무것도 적지 않았으면 초안 받기, 적은 것이 있으면 등록
  const blank = !!d && !d.has_brief && !f.necessity.trim() && !f.background.trim();

  return (
    <SheetDialog sheet={sheet} title="정식 프로젝트 등록" kicker={d?.project_name || undefined} width={760} locked={!!busy}
      note="제안서와 자유의견이 리서치와 직군별 AX에 넘어갑니다" footer={<>
        <button type="button" className="btn-ghost" onClick={sheet.close} disabled={!!busy}>취소</button>
        <button type="button" className={blank ? "btn-ghost" : "btn-primary"} disabled={!!busy || !d || !f.track || !f.title.trim()} onClick={() => void submit()}>{busy === "submit" ? "등록 중" : "정식 프로젝트 등록"}</button>
      </>}>
      {lost || !d ? <div className="py-2"><LoadState what="등록할 내용을" lost={lost} retry={load} rows={6} cols={[40, 60]} /></div> : (
        <>
          {drafting.value
            ? <AiPulseBanner className="plan-ai" since={since} done={!!drafting.end} title={drafting.end ? "초안을 다 썼습니다" : "초안을 쓰고 있습니다"} detail="아이디어방의 대화와 첨부 파일을 읽는 중입니다. 30초에서 1분쯤 걸립니다." />
            : <div className="win-lead">
              <p>{d.has_brief ? <><b>AI 초안</b>{d.brief?.updated_at && <span>{whenText(d.brief.updated_at)}</span>}</> : "아이디어방의 대화와 첨부 파일을 읽고 아래 칸을 채워 드립니다. 30초에서 1분쯤 걸립니다."}</p>
              <button type="button" className={blank ? "btn-primary" : "btn-quiet"} disabled={!!busy} onClick={() => void draft()}><OpticalPrism size={16} />{d.has_brief ? "대화를 반영해 다시 쓰기" : "초안 받기"}</button>
            </div>}
          <div className="win-form">
            <label className="wide"><span className="label">과제 이름</span><input className="input" value={f.title} onChange={set("title")} /></label>
            <label><span className="label">과제 코드</span><input className="input mono" value={f.code} onChange={set("code")} placeholder="EZT-26-01" /></label>
            <label><span className="label">예상 기간</span><span className="goal-unit"><input className="input num" type="number" min={1} value={f.weeks} onChange={set("weeks")} /><span>주</span></span></label>
            {/* 4.17.0 트랙 선택 카드: 3D 아이콘(40px, 장식) + 이름. 같은 name 의 단일 선택이라 방향키로 옮긴다 */}
            <fieldset className="wide">
              <legend className="label">트랙</legend>
              <div className="pick-cards">
                {tracks.map((t) => {
                  const on = f.track === t.track_type;
                  const art = trackAssetKey(t.track_type, t.name);
                  return (
                    <label key={t.track_type} className="pick-card press-card" data-on={on || undefined}>
                      <input type="radio" name="promote-track" className="sr-only" value={t.track_type} checked={on}
                        onChange={() => setF((x) => ({ ...x, track: t.track_type }))} />
                      {art && <TactileIcon key={on ? "on" : "off"} track={art} size={40} className={on ? "tactile-pick" : ""} />}
                      <b>{t.name}</b>
                      {t.track_type === d.recommended_track && <Word tone="accent">추천</Word>}
                    </label>
                  );
                })}
              </div>
              {track && <dl className="facts win-facts">
                <div><dt>진행 단계</dt><dd>{(track.stages ?? []).map((s) => s.label).join(", ")}</dd></div>
                <div><dt>빠지는 단계</dt><dd>{track.excluded_label || "없음"}</dd></div>
              </dl>}
            </fieldset>
            <label className="wide"><span className="label">필요성</span><textarea className="input h-24" value={f.necessity} onChange={set("necessity")} /></label>
            <label className="wide"><span className="label">배경과 기존 기술의 한계</span><textarea className="input h-20" value={f.background} onChange={set("background")} /></label>
            <label className="wide"><span className="label">문헌 근거<span>한 줄에 하나, 「내용 - 출처」</span></span><textarea className="input h-24" value={f.evidence} onChange={set("evidence")} /></label>
            <label><span className="label">필요 기술<span>쉼표로 나누기</span></span><input className="input" value={f.tech} onChange={set("tech")} /></label>
            <label><span className="label">재료와 부품<span>쉼표로 나누기</span></span><input className="input" value={f.materials} onChange={set("materials")} /></label>
            <label className="wide flex items-center gap-2.5"><input type="checkbox" checked={f.research} onChange={set("research")} /><span className="text-sm text-fg">등록하면 심층리서치부터 바로 시작</span></label>
          </div>
        </>
      )}
    </SheetDialog>
  );
}
