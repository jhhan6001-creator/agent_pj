// Engine 4.14.0 · 관계 한꺼번에 확인: 규칙이 제안한 「다시 확인할 때」를 읽고 맞는 것만 확정한다. 확인하기 전에는 효력이 없다
// Engine 4.15.0 · 회로 연결에서 만든 후보(그 네트에 붙은 부품만 보는 신호 등)가 있으면 그 후보를 보이고 저장한다(ADR 067)
import { useState } from "react";
import { api, type BaselineCard, type BaselineItem } from "../../api/client";
import { SheetDialog, useSheet } from "../SheetDialog";

export default function RelationDialog({ projectId, card, items, onClose, onCard }: {
  projectId: string; card: BaselineCard; items: BaselineItem[]; onClose: () => void; onCard: (c: BaselineCard, say: string) => void;
}) {
  const sheet = useSheet(onClose);
  const [off, setOff] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const on = items.filter((i) => !off.includes(i.key));
  const save = async () => {
    setBusy(true); setErr("");
    try { onCard(await api.setBaselineRelations(projectId, card.baseline.id, Object.fromEntries(on.map((i) => [i.key, i.proposal ?? null])), card.baseline.version), `항목 ${on.length}개의 관계를 확인했습니다.`); sheet.close(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <SheetDialog sheet={sheet} title="무엇이 바뀌면 다시 확인할까요?" kicker={`${card.baseline.board_rev} ${card.baseline.name}`} width={680} locked={busy}
      note="맞지 않는 줄은 표시를 풀고, 항목을 열어 직접 고릅니다"
      footer={<button type="button" className="btn-primary" disabled={busy || !on.length} onClick={() => void save()}>{busy ? "저장하는 중" : `${on.length}개 확인`}</button>}>
      {err && <p role="alert" className="rig-err">{err}</p>}
      <ul className="base-list">{items.map((i) => (
        <li key={i.key}><label htmlFor={`rel-${i.key}`}><b>{i.title}</b><p>{i.deps_text}</p>{i.from_link && <p className="shelf-meta"><span>회로 연결에서 찾은 부품</span></p>}</label>
          <input id={`rel-${i.key}`} type="checkbox" checked={!off.includes(i.key)} onChange={() => setOff(off.includes(i.key) ? off.filter((k) => k !== i.key) : [...off, i.key])} /></li>
      ))}</ul>
    </SheetDialog>
  );
}
