// Engine 4.15.0 · 회로 자료 읽기(연결표, ADR 067): 입력자료의 부품표 · 네트리스트 · 좌표 파일을 읽어 작업안에 넣는다
//  · 먼저 미리 보고, 본 내용 그대로일 때만 넣는다. 승인한 기준판과 쓰던 부품표는 바뀌지 않는다.
//  · 읽지 못한 값은 비워 두고 까닭을 적는다. 단위가 없는 길이는 사람이 단위를 고르기 전까지 쓰지 않는다.
import { useEffect, useState } from "react";
import { api, fmtNear, type BaselineCard, type BaselineLinkPreview, type ProjectInputItem } from "../../api/client";
import { linkSummary, rowText } from "../../lib/baseline";
import { Disclosure } from "../motion";
import { SegChoice } from "../SegTabs";
import { SheetDialog, useSheet } from "../SheetDialog";
import { Word } from "../ui";

const SHOWN = 6;

export default function LinkDialog({ projectId, card, onClose, onCard }: {
  projectId: string; card: BaselineCard; onClose: () => void; onCard: (c: BaselineCard, say: string) => void;
}) {
  const sheet = useSheet(onClose);
  const bid = card.baseline.id;
  const [inputs, setInputs] = useState<ProjectInputItem[] | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [mcu, setMcu] = useState("");
  const [unit, setUnit] = useState("");
  const [seen, setSeen] = useState<BaselineLinkPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    api.projectInputs(projectId).then((r) => setInputs(r.items)).catch((e: Error) => setErr(e.message));
  }, [projectId]);

  const look = async (over: { mcu?: string; unit?: string } = {}) => {
    const body = { inputs: picked, mcu: over.mcu ?? mcu, unit: over.unit ?? unit };
    setBusy(true); setErr("");
    try { setSeen(await api.previewBaselineLink(projectId, bid, body)); setMcu(body.mcu); setUnit(body.unit); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const put = async () => {
    if (!seen?.plan) return;
    setBusy(true); setErr("");
    try {
      const c = await api.applyBaselineLink(projectId, bid, { inputs: picked, mcu, unit, print: seen.plan.print, version: card.baseline.version });
      onCard(c, "읽은 내용을 작업안에 넣었습니다."); sheet.close();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  const pl = seen?.plan, edits = pl ? pl.add.length + pl.change.length + pl.remove.length : 0;
  const notes = seen ? [...(seen.clash ?? []).map((t) => `서로 다름: ${t}`), ...(seen.problems ?? []), ...(pl?.skipped ?? [])] : [];
  const choices = seen?.mcu ? [...new Map([...seen.mcu.candidates, ...seen.mcu.refs].map((r) => [r.ref, r])).values()] : [];

  return (
    <SheetDialog sheet={sheet} title="회로 자료 읽기" kicker={`${card.baseline.board_rev} ${card.baseline.name}`} width={720} locked={busy}
      note={seen?.ready ? "승인한 기준판은 바뀌지 않습니다" : "입력자료에 올린 파일만 읽습니다"}
      footer={!seen?.ready
        ? <button type="button" className="btn-primary" disabled={busy || !picked.length} onClick={() => void look()}>{busy ? "읽는 중" : "미리 보기"}</button>
        : <>
          <button type="button" className="btn-quiet" disabled={busy} onClick={() => setSeen(null)}>파일 다시 고르기</button>
          <button type="button" className="btn-primary" disabled={busy || !edits || !!pl?.too_many} onClick={() => void put()}>{busy ? "넣는 중" : "작업안에 반영"}</button>
        </>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      {!seen?.ready ? <div className="link-pick">
        <p className="sec-note">부품표(CSV · XLSX), KiCad 네트리스트(.net), 좌표 파일(.pos · CSV)을 함께 고르면 참조번호마다 한 줄로 합칩니다.</p>
        {seen && <ul className="base-list">{seen.files.map((f) => <li key={f.id}><div><b>{f.name}</b><p><Word tone="warn" shape="warn" wrap>{f.error}</Word></p></div></li>)}</ul>}
        {!inputs ? <p className="sec-note">입력자료를 불러오는 중입니다.</p>
          : !inputs.length ? <p className="sec-note">입력자료가 없습니다. 과제의 입력자료에 부품표나 네트리스트를 먼저 올려 주세요.</p>
          : <ul className="base-list">{inputs.map((i) => (
            <li key={i.id}><label htmlFor={`lnk-${i.id}`}><b>{i.original_name}</b><p className="shelf-meta"><span>{i.category_label}</span><span className="num">{fmtNear(i.created_at)}</span></p></label>
              <input id={`lnk-${i.id}`} type="checkbox" checked={picked.includes(i.id)} disabled={!picked.includes(i.id) && picked.length >= 6}
                onChange={() => setPicked(picked.includes(i.id) ? picked.filter((x) => x !== i.id) : [...picked, i.id])} /></li>))}</ul>}
        <Disclosure className="side-part" summary={<h3>읽는 파일과 읽지 않는 파일</h3>}><p className="sec-note">{seen?.reads ?? "부품표, 네트리스트, 좌표 파일을 읽습니다."}</p>
          {seen?.not_read && <p className="sec-note">{seen.not_read}</p>}</Disclosure>
      </div> : <div className="link-seen" aria-busy={busy || undefined}>
        <ul className="base-list">{seen.files.map((f) => <li key={f.id}><div><b>{f.name}</b>
          <p>{f.error ? <Word tone="warn" shape="warn" wrap>{f.error}</Word> : <>{f.format_label}{f.tool && ` · ${f.tool}`}{f.unit_chosen && ` · 단위 ${f.unit_chosen} 로 읽음`}</>}</p></div></li>)}</ul>
        <dl className="facts link-facts">
          <div><dt>읽은 것</dt><dd>{linkSummary(seen)}</dd></div>
          <div><dt>MCU</dt><dd>{choices.length ? <select className="input" aria-label="MCU" value={mcu || seen.mcu?.ref || "-"} disabled={busy} onChange={(e) => void look({ mcu: e.target.value })}>
            {choices.map((r) => <option key={r.ref} value={r.ref}>{r.ref}{r.mpn && ` · ${r.mpn}`} · 핀 {r.pins}개</option>)}
            <option value="-">MCU 신호를 넣지 않음</option></select> : "네트리스트를 고르면 MCU 핀의 신호를 넣습니다"}
            {seen.mcu?.ref && !mcu && <p className="sec-note">{seen.mcu.chosen_by === "list" ? "품번이 사내 MCU 목록에 있습니다." : "연결된 핀이 가장 많은 부품을 골랐습니다. 다르면 바꿔 주세요."}</p>}</dd></div>
          {seen.unit_needed && <div><dt>길이 단위</dt><dd><SegChoice size="sm" label="단위가 없는 길이" value={unit} onChange={(u) => void look({ unit: u })} items={[{ id: "mm", label: "mm" }, { id: "inch", label: "inch" }]} />
            <p className="sec-note">단위가 적히지 않은 좌표 · 높이는 단위를 고르기 전까지 넣지 않습니다.</p></dd></div>}
        </dl>
        {pl && <section className="base-part"><div className="side-h"><h3>작업안에 들어갈 내용</h3><span className="num">{edits ? `${edits}건` : "바뀐 것 없음"}</span></div>
          {pl.too_many && <p><Word tone="danger" shape="stop" wrap>항목이 {pl.total}개가 되어 넣을 수 없습니다. 기준 항목은 300개까지입니다.</Word></p>}
          <p>{[pl.add.length && `새로 넣음 ${pl.add.length}`, pl.change.length && `고침 ${pl.change.length}`, pl.remove.length && `뺌 ${pl.remove.length}`, pl.same && `그대로 ${pl.same}`].filter(Boolean).join(" · ") || "읽은 값이 작업안과 같습니다"}</p>
          {pl.change.length > 0 && <ul className="base-list">{pl.change.slice(0, SHOWN).map((c) => <li key={c.key}><div><b>{c.title}</b><p>{rowText(c.rows)}</p></div></li>)}
            {pl.change.length > SHOWN && <li><p>고친 항목 {pl.change.length - SHOWN}개는 반영한 뒤 「바뀐 것」에서 봅니다.</p></li>}</ul>}
          {pl.remove.length > 0 && <p>뺄 항목: {pl.remove.map((r) => r.title).join(", ")}. 전에 읽어 넣은 항목만 빼고, 손으로 넣은 항목은 그대로 둡니다.</p>}
        </section>}
        {notes.length > 0 && <section className="base-part"><div className="side-h"><h3><Word tone="warn" shape="warn">확인할 점</Word></h3><span className="num">{notes.length}</span></div>
          <ul className="base-list">{notes.slice(0, SHOWN).map((t, i) => <li key={i}><p>{t}</p></li>)}</ul>
          {notes.length > SHOWN && <Disclosure className="side-part" summary={<h3>나머지 {notes.length - SHOWN}개</h3>}><ul className="base-list">{notes.slice(SHOWN).map((t, i) => <li key={i}><p>{t}</p></li>)}</ul></Disclosure>}
        </section>}
      </div>}
    </SheetDialog>
  );
}
