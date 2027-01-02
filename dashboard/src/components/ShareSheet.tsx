// Platform 4.90.0 · 팀에 제안 (RD-AX 5.0 작업 단위 07, ADR 092)
//  · 1 고르기: 이 답의 문장과 이 방에 올린 그림의 표시한 영역(가릴 곳은 칠한다)
//  · 2 받는 곳: 진행 중인 아이디어방(비슷한 의견이 있으면 그 의견에 붙일 수 있다) 또는
//    4.91.0 진행 과제의 「검토할 제안」(단위 08, ADR 093): 반영 위치 후보 최대 3곳 중에서 고르고, 바꿀 값을 적는다
//  · 3 다듬기 · 받는 화면: 서버가 고정한 받는 화면 그대로를 보고 한 번 보낸다. 칸을 고치면 다시 미리 본다
//  · 보내기 전에는 팀 목록 · 검색 · 알림에 흔적이 없다. 판단 변경 이유 네 줄은 일반화한 절차만, 팀 학습 사용은 기본 꺼짐
import { Fragment, useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { api, ApiError, type Project } from "../api/client";
import { meAssets, meShare } from "../api/rooms";
import type { Asset } from "../lib/assets";
import type { Room, Turn } from "../lib/rooms";
import {
  EMPTY_FIELDS, EMPTY_LEARN, excludedLine, FIELD_LABEL, flagGroups, FULL, LEARN_LABEL, rectFrom, shareConflict, splitSentences,
  type LearnFields, type Rect, type ShareFields, type ShareImage, type SharePreview, type ShareResult,
} from "../lib/share";
import Markdown from "./Markdown";
import { SheetDialog, useSheet } from "./SheetDialog";
import { SegChoice } from "./SegTabs";
import { Word } from "./ui";
import type { ProposalTarget } from "../api/proposals";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

const isIdea = (p: Project) => p.lifecycle_stage === "IDEA" || (p.lifecycle_stage as string) === "INCUBATING";

export default function ShareSheet({ room, turn, onClose, onDone, toast }: {
  room: Room; turn: Turn; onClose: () => void; onDone: (r: ShareResult) => void; toast: Toast;
}) {
  const sheet = useSheet(onClose);
  const sentences = useMemo(() => splitSentences(turn.content), [turn.content]);
  const [picked, setPicked] = useState<number[]>([]);
  const [images, setImages] = useState<Asset[]>([]);
  const [chosen, setChosen] = useState<Record<string, ShareImage>>({});
  const [all, setAll] = useState<Project[] | null>(null);
  const [kind, setKind] = useState<"idea" | "project">("idea");
  const [target, setTarget] = useState<ProposalTarget | null>(null);
  const [change, setChange] = useState({ field: "", after: "" });
  const [projectId, setProjectId] = useState("");
  const [title, setTitle] = useState("");
  const [fields, setFields] = useState<ShareFields>(EMPTY_FIELDS);
  const [learnOpen, setLearnOpen] = useState(false);
  const [learn, setLearn] = useState<LearnFields>(EMPTY_LEARN);
  const [teamLearning, setTeamLearning] = useState(false);
  const [allowContacts, setAllowContacts] = useState(false);
  const [attachTo, setAttachTo] = useState<number | null>(null);
  const [preview, setPreview] = useState<SharePreview | null>(null);
  const [busy, setBusy] = useState<"" | "preview" | "send">("");
  const [err, setErr] = useState("");

  useEffect(() => {
    meAssets.list(room.room_id).then((r) => setImages(r.assets.filter((a) => a.kind === "image" && a.has_display))).catch(() => setImages([]));
    api.projects().then((ps) => {
      setAll(ps);
      const ideas = ps.filter(isIdea);
      if (ideas.length === 1) setProjectId(ideas[0].project_id);
    }).catch(() => setAll([]));
  }, [room.room_id]);
  const projects = all === null ? null : all.filter((p) => (kind === "idea" ? isIdea(p) : !isIdea(p) && !["DONE", "CLOSED", "ARCHIVED"].includes(String(p.lifecycle_stage))));

  // 무엇이든 고치면 이전 확인은 쓸 수 없다(서버도 새 미리보기를 만들면 이전 것을 만료시킨다)
  const stale = () => { setPreview(null); setErr(""); };
  const changes = target?.kind === "baseline_item" && change.field.trim() && change.after.trim() ? [{ field: change.field.trim(), after: change.after.trim() }] : [];
  const quotes = picked.map((i) => sentences[i]);
  const can = !!projectId && (quotes.length > 0 || Object.keys(chosen).length > 0 || Object.values(fields).some((v) => v.trim()));

  const runPreview = async (mode: "new" | "attach" = attachTo ? "attach" : "new", note: number | null = attachTo, place: ProposalTarget | null = target) => {
    setBusy("preview"); setErr("");
    try {
      const p = await meShare.preview({
        room_id: room.room_id, turn_id: turn.turn_id, project_id: projectId, title: title.trim() || quotes[0]?.slice(0, 80) || "",
        quotes, fields, images: Object.values(chosen), mode, note_id: note, learn: learnOpen ? learn : undefined,
        team_learning: learnOpen && teamLearning, allow_contacts: allowContacts,
        ...(kind === "project" ? { dest_kind: "project" as const, target: place ?? undefined, changes: place?.kind === "baseline_item" ? changes : [] } : {}),
      });
      setPreview(p);
      if (!title.trim()) setTitle(p.recipient_view.title);
    } catch (e: any) {
      setPreview(null);
      setErr(e instanceof ApiError && e.status === 409 ? shareConflict(e.detail) : e.message);
    } finally { setBusy(""); }
  };
  const submit = async () => {
    if (!preview?.ready) return;
    setBusy("send"); setErr("");
    try {
      const r = await meShare.submit(preview.preview_id, preview.confirm);
      toast(r.dest_kind === "project" ? `${r.proposal_number}로 접수했습니다. 과제의 「검토할 제안」에 올렸고, 결과는 이 방으로 돌아옵니다.`
        : `${r.snapshot_label}로 접수했습니다. ${r.mode === "attach" ? `#${r.parent_note_id} 의견에 붙였습니다.` : "아이디어방에 의견으로 올렸습니다."}`, "ok");
      onDone(r);
      sheet.close();
    } catch (e: any) {
      setErr(e instanceof ApiError && e.status === 409 ? shareConflict(e.detail) : e.message);
      if (e instanceof ApiError && e.status === 409 && (e.detail as any)?.code !== "in_progress") setPreview(null);
    } finally { setBusy(""); }
  };

  const groups = flagGroups(preview?.flags ?? []);
  const dest = projects?.find((p) => p.project_id === projectId);
  return (
    <SheetDialog sheet={sheet} title="팀에 제안" kicker="고른 문장과 표시한 그림 영역만 보냅니다" width={760} locked={busy === "send"}
      note={!preview ? "받는 화면을 먼저 확인합니다" : preview.ready ? `받는 곳: ${preview.destination.project_name} ${kind === "project" ? "검토할 제안" : "아이디어방"}` : "강조한 문구를 고치면 보낼 수 있습니다"}
      footer={<>
        <button type="button" className="btn-ghost" disabled={busy === "send"} onClick={sheet.close}>내 방에 보관</button>
        {!preview || !preview.ready
          ? <button type="button" className="btn-primary" disabled={!can || busy !== ""} onClick={() => void runPreview()}>{busy === "preview" ? "준비 중" : "받는 화면 미리보기"}</button>
          : <button type="button" className="btn-primary" disabled={busy !== ""} onClick={() => void submit()}>
              {busy === "send" ? "보내는 중" : preview.destination.kind === "project" ? "검토 요청 보내기" : preview.destination.mode === "attach" ? "기존 의견에 붙이기" : "의견 등록"}</button>}
      </>}>
      <div className="share-body">
        <section className="share-step" aria-label="1. 고르기">
          <h3>1. 보낼 문장</h3>
          <p className="rooms-note">고른 문장만 갑니다. 이전 질문 · 다른 답 · 기억 · 개인 메모는 가지 않습니다.</p>
          <ul className="share-sent">
            {sentences.map((s, i) => (
              <li key={i}><label><input type="checkbox" checked={picked.includes(i)}
                onChange={(e) => { stale(); setPicked((p) => e.target.checked ? [...p, i].sort((a, b) => a - b) : p.filter((x) => x !== i)); }} />
                <span>{s}</span></label></li>
            ))}
          </ul>
          {images.length > 0 && (
            <>
              <h3>그림 영역</h3>
              <p className="rooms-note">끌어서 보낼 영역을 표시합니다. 「가릴 곳」을 켜고 끌면 그 자리를 검게 칠한 새 그림으로 보냅니다. 원본과 촬영 정보는 가지 않습니다.</p>
              <div className="share-imgs">
                {images.map((a) => (
                  <RegionPicker key={a.asset_id} asset={a} value={chosen[a.asset_id] ?? null}
                    onChange={(v) => { stale(); setChosen((c) => { const n = { ...c }; if (v) n[a.asset_id] = v; else delete n[a.asset_id]; return n; }); }} />
                ))}
              </div>
            </>
          )}
        </section>

        <section className="share-step" aria-label="2. 받는 곳">
          <h3>2. 받는 곳</h3>
          <SegChoice size="sm" label="받는 곳 종류" value={kind} onChange={(k) => { stale(); setAttachTo(null); setTarget(null); setProjectId(""); setKind(k); }}
            items={[{ id: "idea", label: "아이디어방" }, { id: "project", label: "진행 과제" }]} />
          {projects === null ? <p className="rooms-note">받는 곳을 불러오는 중입니다.</p>
            : !projects.length ? <p className="rooms-note">{kind === "idea" ? "보낼 수 있는 진행 중인 아이디어방이 없습니다. 아이디어방을 연 뒤 다시 보내 주세요." : "볼 수 있는 진행 과제가 없습니다."}</p>
              : (
                <select className="input" value={projectId} aria-label={kind === "idea" ? "받는 아이디어방" : "받는 과제"}
                  onChange={(e) => { stale(); setAttachTo(null); setTarget(null); setProjectId(e.target.value); }}>
                  <option value="">고르세요</option>
                  {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_name}</option>)}
                </select>
              )}
          {kind === "project" && projectId && <p className="rooms-note">미리보기에서 반영할 자리 후보를 최대 3곳 보여 드립니다. 고르지 않으면 「검토할 제안(위치 미정)」으로 갑니다.</p>}
          {kind === "project" && target?.kind === "baseline_item" && (
            <div className="share-change">
              <p className="rooms-note">{target.label} · 바꿀 칸과 값(선택). 지금 값은 서버가 기준판에서 읽습니다.</p>
              <label className="share-field"><span>칸</span>
                <input className="input" list="share-change-fields" value={change.field} placeholder="예: x_mm" onChange={(e) => { stale(); setChange((c) => ({ ...c, field: e.target.value })); }} /></label>
              <datalist id="share-change-fields">{["x_mm", "y_mm", "rotation_deg", "height_mm", "value", "tolerance", "mpn", "unit_price"].map((f) => <option key={f} value={f} />)}</datalist>
              <label className="share-field"><span>제안 값</span>
                <input className="input" value={change.after} onChange={(e) => { stale(); setChange((c) => ({ ...c, after: e.target.value })); }} /></label>
            </div>
          )}
          {dest && <p className="rooms-note">공개 범위는 미리보기에서 서버가 확인합니다.</p>}
        </section>

        <section className="share-step" aria-label="3. 다듬기">
          <h3>3. 다듬기</h3>
          <label className="share-field"><span>제목</span>
            <input className="input" value={title} maxLength={80} placeholder={quotes[0]?.slice(0, 80) || "제안 제목"} onChange={(e) => { stale(); setTitle(e.target.value); }} /></label>
          {FIELD_LABEL.map(([k, label, hint]) => (
            <label key={k} className="share-field"><span>{label}</span>
              <textarea className="input" rows={2} maxLength={600} placeholder={hint} value={fields[k]} onChange={(e) => { stale(); setFields((f) => ({ ...f, [k]: e.target.value })); }} /></label>
          ))}
          <button type="button" className="btn-quiet" aria-expanded={learnOpen} onClick={() => { stale(); setLearnOpen((v) => !v); }}>
            {learnOpen ? "판단 변경 이유 빼기" : "판단 변경 이유 네 줄 더하기"}</button>
          {learnOpen && (
            <div className="share-learn">
              <p className="rooms-note">다음에도 쓸 수 있는 일반화한 절차만 적습니다. 구체 수치 · 개인 성향 문장은 고쳐야 보낼 수 있습니다.</p>
              {LEARN_LABEL.map(([k, label]) => (
                <label key={k} className="share-field"><span>{label}</span>
                  <input className="input" maxLength={300} value={learn[k]} onChange={(e) => { stale(); setLearn((l) => ({ ...l, [k]: e.target.value })); }} /></label>
              ))}
              <label className="rooms-inline"><input type="checkbox" checked={teamLearning} onChange={(e) => { stale(); setTeamLearning(e.target.checked); }} />
                팀 학습 자료로 써도 됩니다(기본 꺼짐)</label>
            </div>
          )}
        </section>

        {err && <p className="share-err" role="alert">{err}</p>}

        {preview && (
          <section className="share-step share-recv" aria-label="받는 화면">
            <h3>받는 화면</h3>
            <dl className="share-facts">
              <dt>받는 곳</dt><dd>{preview.destination.kind === "project"
                ? `${preview.destination.project_name} · 검토할 제안 · ${preview.destination.target?.label ?? "위치 미정"}`
                : `${preview.destination.project_name} 아이디어방${preview.destination.mode === "attach" ? ` · #${preview.destination.note_id} 의견에 붙임` : ""}`}</dd>
              {(preview.destination.changes ?? []).map((c) => <Fragment key={c.field}><dt>바꿀 값</dt>
                <dd className="num">{c.label} {c.before || "빈 값"} → {c.after}{c.unit ? ` ${c.unit}` : ""}</dd></Fragment>)}
              <dt>공개 범위</dt><dd>{preview.recipient_view.audience.label}</dd>
              <dt>출처 표시</dt><dd>{preview.recipient_view.source_label}</dd>
              <dt>제외</dt><dd>{excludedLine(preview.excluded)}</dd>
              {preview.team_learning && <><dt>팀 학습</dt><dd>사용 동의함</dd></>}
            </dl>
            <div className="share-card prose-body"><Markdown>{preview.recipient_view.body_md}</Markdown></div>
            {preview.recipient_view.files.length > 0 && (
              <div className="share-shots">
                {preview.recipient_view.files.map((f) => <figure key={f.n}><img src={f.url} alt={`보낼 그림 ${f.n}`} /><figcaption className="num">{f.width}×{f.height}</figcaption></figure>)}
              </div>
            )}
            {groups.must.length > 0 && (
              <div className="share-flags" role="alert">
                <p><Word tone="warn" shape="warn">고쳐야 보낼 수 있습니다</Word></p>
                <ul>{groups.must.map((f, i) => <li key={i}><b>{f.label}</b> · {f.text}</li>)}</ul>
              </div>
            )}
            {groups.contacts.length > 0 && (
              <div className="share-flags">
                <p>연락처가 들어 있습니다: {groups.contacts.map((f) => f.text).join(", ")}</p>
                <label className="rooms-inline"><input type="checkbox" checked={allowContacts} onChange={(e) => { setAllowContacts(e.target.checked); setPreview(null); }} />
                  연락처를 그대로 보냅니다</label>
              </div>
            )}
            {preview.placements && (
              <div className="share-dups">
                <p>반영할 자리 후보입니다. 이유는 판본 · 참조명 · 좌표처럼 확인할 수 있는 것만 적습니다.{preview.placements.ask === "board" && " 같은 참조명이 여러 보드에 있어 보드부터 골라야 합니다."}</p>
                <ul>
                  {preview.placements.candidates.map((c, i) => {
                    const on = JSON.stringify(preview.destination.target ?? {}) !== "{}" && preview.destination.target?.label === c.target.label;
                    return <li key={i}><b>{c.target.label}</b> <span className="rooms-note">{c.why.join(" · ")}</span>
                      {on ? <Word tone="accent">이 자리로 보냅니다</Word>
                        : <button type="button" className="btn-quiet" disabled={busy !== ""} onClick={() => { setTarget(c.target); void runPreview("new", null, c.target); }}>이 자리로</button>}</li>;
                  })}
                </ul>
              </div>
            )}
            {kind === "project" && preview.duplicates.length > 0 && (
              <div className="share-dups">
                <p>이 과제에 비슷한 열린 제안이 있습니다. 합칠지는 검토하는 사람이 정합니다.</p>
                <ul>{preview.duplicates.map((d) => <li key={String(d.note_id)}><span className="num">{d.note_id}</span> {d.author} · {d.excerpt}<span className="rooms-note">{d.reason}</span></li>)}</ul>
              </div>
            )}
            {kind === "idea" && preview.duplicates.length > 0 && (
              <div className="share-dups">
                <p>비슷한 의견이 있습니다. 합칠지는 직접 고릅니다.</p>
                <ul>
                  {preview.duplicates.map((d) => (
                    <li key={d.note_id}>
                      <span className="num">#{d.note_id}</span> {d.author} · {d.excerpt}
                      <span className="rooms-note">{d.reason}</span>
                      {preview.destination.note_id === d.note_id
                        ? <Word tone="accent">여기에 붙입니다</Word>
                        : <button type="button" className="btn-quiet" disabled={busy !== ""} onClick={() => { setAttachTo(Number(d.note_id)); void runPreview("attach", Number(d.note_id)); }}>이 의견에 붙이기</button>}
                    </li>
                  ))}
                </ul>
                {attachTo && <button type="button" className="btn-quiet" onClick={() => { setAttachTo(null); void runPreview("new", null); }}>새 의견으로 올리기</button>}
              </div>
            )}
          </section>
        )}
      </div>
    </SheetDialog>
  );
}

/** 그림 한 장: 쓸지 · 보낼 영역 · 가릴 곳. 좌표는 표시본 기준 0–1 */
function RegionPicker({ asset, value, onChange }: { asset: Asset; value: ShareImage | null; onChange: (v: ShareImage | null) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [masking, setMasking] = useState(false);
  const [drag, setDrag] = useState<{ a: { x: number; y: number }; b: { x: number; y: number } } | null>(null);
  const at = (e: RPointerEvent) => {
    const r = box.current!.getBoundingClientRect();
    return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height };
  };
  const end = () => {
    if (!drag) return;
    const r = rectFrom(drag.a, drag.b);
    setDrag(null);
    if (!r) return;
    const cur = value ?? { asset_id: asset.asset_id, rect: FULL, masks: [] };
    onChange(masking ? { ...cur, masks: [...cur.masks, r].slice(0, 8) } : { ...cur, rect: r });
  };
  const live = drag ? rectFrom(drag.a, drag.b, 0) : null;
  const pct = (r: Rect) => ({ left: `${r.x * 100}%`, top: `${r.y * 100}%`, width: `${r.w * 100}%`, height: `${r.h * 100}%` });
  return (
    <div className="share-img" data-on={!!value || undefined}>
      <label className="rooms-inline"><input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked ? { asset_id: asset.asset_id, rect: FULL, masks: [] } : null)} />
        {asset.name}</label>
      {value && (
        <>
          <div ref={box} className="share-img-box" role="img" aria-label={`${asset.name} 영역 표시`}
            onPointerDown={(e) => { (e.target as HTMLElement).setPointerCapture?.(e.pointerId); const p = at(e); setDrag({ a: p, b: p }); }}
            onPointerMove={(e) => drag && setDrag({ ...drag, b: at(e) })} onPointerUp={end} onPointerCancel={() => setDrag(null)}>
            <img src={meAssets.fileUrl(asset.asset_id, true)} alt="" draggable={false} />
            <span className="share-rect" style={pct(value.rect)} />
            {value.masks.map((m, i) => <span key={i} className="share-mask" style={pct(m)} />)}
            {live && <span className={masking ? "share-mask" : "share-rect"} style={pct(live)} />}
          </div>
          <span className="flex flex-wrap gap-2">
            <button type="button" className="btn-quiet" aria-pressed={!masking} onClick={() => setMasking(false)}>보낼 영역</button>
            <button type="button" className="btn-quiet" aria-pressed={masking} onClick={() => setMasking(true)}>가릴 곳</button>
            <button type="button" className="btn-quiet" onClick={() => onChange({ asset_id: asset.asset_id, rect: FULL, masks: [] })}>다시 표시</button>
          </span>
        </>
      )}
    </div>
  );
}
