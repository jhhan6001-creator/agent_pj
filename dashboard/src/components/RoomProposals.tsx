// Platform 4.91.0 · 원래 방으로 돌아온 제안 결과 (5.0 단위 08, ADR 093)
//  · 이 방에서 팀에 보낸 제안의 접수 · 채택(생성) · 반영(사용) · 검증 · 정정과 보완 · 보류 · 반려를 한 카드에 모은다.
//  · 인용 문장(과제 · 제안 번호 · 변경 번호 · 판 · 바뀐 값 · 결정자 · 시각)은 그대로 복사해 보고서에 쓸 수 있다.
//  · 지금 그 과제를 볼 수 없으면 서버가 상태와 결론만 보낸다. 본인만 보는 카드다.
import { useCallback, useEffect, useState } from "react";
import { fmtNear } from "../api/client";
import { proposalsApi, type ProposalCard } from "../api/proposals";
import { stageWord, STATUS_TONE } from "../lib/proposals";
import CopyBox from "./CopyBox";
import { Word } from "./ui";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;

export default function RoomProposals({ roomId, toast }: { roomId: string; toast: Toast }) {
  const [cards, setCards] = useState<ProposalCard[]>([]);
  const load = useCallback(async () => {
    try { setCards((await proposalsApi.inRoom(roomId)).proposals); } catch { setCards([]); } // 회신을 못 읽어도 대화는 그대로 쓴다
  }, [roomId]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    for (const c of cards) if (c.unread) void proposalsApi.read(c.proposal_id).catch(() => undefined); // 본 것만 읽음(다음 기기에서도 같은 상태)
  }, [cards]);
  if (!cards.length) return null;
  return <section className="prp-room" aria-label="보낸 제안의 결과">
    <h3>보낸 제안의 결과</h3>
    {cards.map((c) => {
      const last = c.returns[c.returns.length - 1];
      return <details key={c.proposal_id} className="prp-card" open={c.unread > 0 || undefined}>
        <summary><span className="num">{c.number}</span><span className="prp-card-t">{c.title || "볼 수 없는 과제의 제안"}</span>
          <Word tone={STATUS_TONE[c.status]}>{c.status_label}</Word>{c.unread > 0 && <Word tone="accent">새 결과 {c.unread}</Word>}</summary>
        <ol className="prp-log">{c.returns.map((r) => <li key={r.id}>
          <div className="prp-log-h"><b>{stageWord(r)}</b><span className="prp-meta">{fmtNear(r.at)}</span></div>
          <p>{r.text}</p>
          {r.cite && r === last && <CopyBox text={r.cite} label="인용 문장을" toast={toast} />}
        </li>)}</ol>
        {!c.visible && <p className="prp-meta">지금 이 과제를 볼 권한이 없어 상세 내용은 가렸습니다.</p>}
      </details>;
    })}
  </section>;
}
