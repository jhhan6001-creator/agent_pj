// Engine 4.14.0 · 기준 항목 하나: 값 · 파일 · 다시 확인할 때 · 검증. 승인본에서는 읽기만 하고 검증 기록만 더할 수 있다
import { useState } from "react";
import { api, editConflictOf, fmtNear, type BaselineCard, type BaselineItemBody, type EditConflictDetail, type EditConflictItem, type BaselineDep, type BaselineHome, type BaselineItem, type BaselineLoose } from "../../api/client";
import { ask, askValue } from "../../lib/ask";
import { depKinds, pickDepItem, toggleDep, verifiedState } from "../../lib/baseline";
import { PersonTag } from "../People";
import { SheetDialog, useSheet } from "../SheetDialog";
import { Word } from "../ui";
import { EditClash, MyDraftNote } from "../EditClash";

export default function ItemDialog({ projectId, home, card, item, file, onClose, onCard }: {
  projectId: string; home: BaselineHome; card: BaselineCard; /** 고칠 항목. 없으면 새 항목 */ item?: BaselineItem; /** 새 항목에 미리 고른 파일 */ file?: BaselineLoose;
  onClose: () => void; onCard: (c: BaselineCard, say: string) => void;
}) {
  const sheet = useSheet(onClose);
  const bid = card.baseline.id, open = card.baseline.status === "draft", edit = open && card.access.edit;
  const [kind, setKind] = useState(item?.kind ?? file?.kind ?? "part");
  const [key, setKey] = useState(item?.key ?? "");
  const [title, setTitle] = useState(item?.title ?? "");
  const [fields, setFields] = useState<Record<string, string>>(item?.fields ?? {});
  const [src, setSrc] = useState(item?.source ? `${item.source.type}/${item.source.id}` : file ? `${file.type}/${file.id}` : "");
  const [evidence, setEvidence] = useState(item?.evidence ?? "");
  const [deps, setDeps] = useState<BaselineDep[] | null>(item?.deps_ok ? item.deps : null); // null: 아직 아무도 확인하지 않음
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // 4.86.0 (ADR 086): 이 항목을 열었을 때의 값. 다른 항목을 남이 고쳐도 막지 않고, 같은 칸만 세 값으로 비교한다
  const [start, setStart] = useState<NonNullable<BaselineItemBody["base"]> | undefined>(() => item
    ? { kind: item.kind, title: item.title, fields: { ...item.fields }, evidence: item.evidence, source: item.source ? { type: item.source.type, id: item.source.id } : null }
    : undefined);
  const [clash, setClash] = useState<EditConflictDetail | null>(null);
  const useCurrent = (c: EditConflictItem) => {
    const v = c.current ?? "";
    if (c.field.startsWith("f.")) setFields((f) => ({ ...f, [c.field.slice(2)]: String(v) }));
    else if (c.field === "title") setTitle(String(v));
    else if (c.field === "evidence") setEvidence(String(v));
    else if (c.field === "kind") setKind(String(v));
    setClash((x) => (x ? { ...x, conflicts: x.conflicts.filter((y) => y.field !== c.field) } : x));
  };
  const files = [...(item?.source ? [item.source] : []), ...home.loose.filter((f) => f.id !== item?.source?.id)];
  const spec = home.kinds[kind], touched = !item || kind !== item.kind || title !== item.title || evidence !== item.evidence
    || src !== (item.source ? `${item.source.type}/${item.source.id}` : "") || spec.fields.some((f) => (fields[f.key] ?? "") !== (item.fields[f.key] ?? ""));
  const depsTouched = !!item && deps !== null && (!item.deps_ok || JSON.stringify(deps) !== JSON.stringify(item.deps));
  const kinds = item ? depKinds(home.kinds, card.items, item.key) : [];

  const run = async (work: () => Promise<BaselineCard>, say: string) => {
    setBusy(true); setErr("");
    try { onCard(await work(), say); sheet.close(); } catch (e) {
      const d = editConflictOf(e);
      if (d && (d.code === "edit_conflict" || d.code === "base_required") && start) {
        // 다시 저장하면 내 입력으로 바꾼다: 대조 기준을 지금 팀 값으로 옮긴다
        const f = { ...start.fields };
        const top: Record<string, string> = {};
        for (const c of d.conflicts) { if (c.field.startsWith("f.")) f[c.field.slice(2)] = String(c.current ?? ""); else if (!c.rule) top[c.field] = String(c.current ?? ""); }
        setStart({ ...start, ...top, fields: f });
      }
      if (d) setClash(d); else setErr((e as Error).message);
    } finally { setBusy(false); }
  };
  const save = () => run(async () => {
    let c = card;
    if (touched) {
      const [type, ...id] = src.split("/");
      c = await api.putBaselineItem(projectId, bid, { key, new: !item, kind, title: title.trim() || key, fields, evidence, source: src ? { type, id: id.join("/") } : null, version: c.baseline.version, base: start });
    }
    // 종류를 바꾸면 확인해 둔 관계의 뜻도 달라지므로 서버가 비운다. 새 종류의 관계는 저장한 뒤 다시 확인한다
    if (item && depsTouched && kind === item.kind) c = await api.setBaselineRelations(projectId, bid, { [item.key]: deps }, c.baseline.version);
    return c;
  }, item ? "항목을 저장했습니다." : "항목을 넣었습니다.");
  const remove = async () => {
    if (item && await ask({ title: `「${item.title}」 항목을 이 작업안에서 뺄까요?`, body: "이전 기준판에는 그대로 남습니다.", ok: "빼기", danger: true }))
      void run(() => api.removeBaselineItem(projectId, bid, item.key, card.baseline.version), "항목을 뺐습니다.");
  };
  const verify = async () => {
    const note = item && await askValue({ title: `「${item.title}」의 검증을 기록합니다`, body: `${card.baseline.board_rev}의 지금 내용에만 남습니다. 승인과는 별개입니다.`, ok: "검증 기록",
      field: { label: "무엇으로 확인했는지", placeholder: "예: 시제품 1대에서 점등 시간 3회 측정" } });
    if (item && note?.trim()) void run(() => api.verifyBaseline(projectId, bid, item.key, item.print, note), "검증을 기록했습니다.");
  };

  const v = item && verifiedState(item.verified);
  return (
    <SheetDialog sheet={sheet} title={item?.title ?? "기준 항목 넣기"} kicker={`${card.baseline.board_rev} ${card.baseline.name}`} width={680} locked={busy}
      note={open ? undefined : "승인한 기준판입니다. 고치려면 새 작업안을 엽니다"}
      footer={edit ? <>
        {item && <button type="button" className="btn-quiet" disabled={busy} onClick={() => void remove()}>빼기</button>}
        <button type="button" className="btn-primary" disabled={busy || !(touched || depsTouched) || !(title.trim() || key.trim())} onClick={() => void save()}>{busy ? "저장하는 중" : item ? "저장" : "넣기"}</button>
      </> : undefined}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {item && edit && <MyDraftNote projectId={projectId} kind="baseline_item" targetId={`${bid}:${item.key}`} onLoad={(d) => {
        if (d.mine.title) setTitle(String(d.mine.title));
        if (d.mine.evidence !== undefined) setEvidence(String(d.mine.evidence ?? ""));
        if (d.mine.fields) setFields({ ...(d.mine.fields as Record<string, string>) });
        if (d.base && Object.keys(d.base).length) setStart(d.base as NonNullable<BaselineItemBody["base"]>);
      }} />}
      {clash && <EditClash detail={clash} onUseCurrent={clash.code === "edit_conflict" ? useCurrent : undefined} onClose={() => sheet.close()} />}
      <div className="win-form">
        <label><span className="label">종류</span>
          <select className="input" value={kind} disabled={!edit} onChange={(e) => setKind(e.target.value)}>{Object.entries(home.kinds).map(([k, x]) => <option key={k} value={k}>{x.label}</option>)}</select></label>
        <label><span className="label">번호<span>판본이 바뀌어도 이 번호로 잇습니다</span></span>
          <input className="input" value={key} disabled={!!item || !edit} maxLength={40} onChange={(e) => setKey(e.target.value)} placeholder="예: J2, R03" /></label>
        <label className="wide"><span className="label">이름</span><input className="input" value={title} disabled={!edit} maxLength={80} onChange={(e) => setTitle(e.target.value)} placeholder="예: 전원 커넥터" /></label>
        {spec.fields.map((f) => <label key={f.key}><span className="label">{f.label}{f.unit && <span>{f.unit}</span>}</span>
          <input className={`input ${f.number ? "num" : ""}`} inputMode={f.number ? "decimal" : undefined} value={fields[f.key] ?? ""} disabled={!edit} onChange={(e) => setFields({ ...fields, [f.key]: e.target.value })} /></label>)}
        <label className="wide"><span className="label">파일</span>
          <select className="input" value={src} disabled={!edit} onChange={(e) => setSrc(e.target.value)}><option value="">연결하지 않음</option>
            {files.map((f) => <option key={`${f.type}/${f.id}`} value={`${f.type}/${f.id}`}>{f.type_label} · {f.label}</option>)}</select></label>
        <label className="wide"><span className="label">근거 위치</span><input className="input" value={evidence} disabled={!edit} maxLength={300} onChange={(e) => setEvidence(e.target.value)} placeholder="예: 사양서 4쪽 표 2" /></label>
        {item && kinds.length > 0 && <fieldset className="wide">
          <legend className="label">다시 확인할 때<span>표시한 것이 바뀔 때만 이 항목을 다시 확인합니다</span></legend>
          {deps === null
            ? <><p>아직 확인하지 않았습니다. 확인하기 전에는 다른 항목이 바뀌어도 「미확인」으로 남습니다.</p>
              {edit && <button type="button" className="btn-ghost mt-2" onClick={() => setDeps(item.proposal ?? item.deps)}>관계 고르기</button>}</>
            : <div className="base-deps">{kinds.map((k) => { const d = deps.find((x) => x.kind === k), same = card.items.filter((i) => i.kind === k && i.key !== item.key);
              return <div key={k}><b>{home.kinds[k].label}</b>
                {home.kinds[k].aspects.map((a) => <label key={a}><input type="checkbox" disabled={!edit} checked={!!d?.aspects.includes(a)} onChange={() => setDeps(toggleDep(deps, k, a))} />{home.aspects[a]}</label>)}
                {d && same.length > 1 && <select className="input" aria-label={`${home.kinds[k].label} 가운데 볼 항목`} disabled={!edit} value={d.keys.length > 1 ? "*" : d.keys[0] ?? ""} onChange={(e) => setDeps(pickDepItem(deps, k, e.target.value))}>
                  <option value="">모든 항목</option>{d.keys.length > 1 && <option value="*" disabled>고른 {d.keys.length}개</option>}{same.map((i) => <option key={i.key} value={i.key}>{i.title}</option>)}</select>}
              </div>; })}</div>}
        </fieldset>}
        {item && v && <div className="wide"><span className="label">검증</span>
          <p><Word {...v}>{v.text}</Word>{item.verified.note && <> {item.verified.note}</>}</p>
          {item.verified.at && <p className="shelf-meta"><PersonTag email={item.verified.email} /><span className="num">{fmtNear(item.verified.at)}</span></p>}
          {card.access.edit && !touched && <button type="button" className="btn-ghost mt-2" disabled={busy} onClick={() => void verify()}>검증 기록 남기기</button>}</div>}
      </div>
    </SheetDialog>
  );
}
