// Platform 4.74.0 · 고정한 지적 (FIT-01, ADR 075): 한 자리의 값을 그때의 조건과 함께 남기고, 다른 사람이 같은 조건으로 다시 계산해 본다
//  「재현 확인」은 저장된 결과를 쓰지 않고 서버가 다시 계산한다. 같은 자리 · 같은 값이면 그 사람의 이름이 재현한 사람에 오른다.
//  지금 결과가 고정할 때와 다르면(판본 · 기준 · 정렬 · 역할이 바뀜) 따로 알린다.
import type { DesignItem, DesignPin } from "../../api/client";
import { mmText, pointName, sourceText } from "../../lib/bench";
import ActionButton from "../ActionButton";
import { PersonTag } from "../People";
import { Word } from "../ui";

export default function PinList({ pins, me, item, onPin, onCheck, onShow }: {
  pins: DesignPin[]; me?: string; item?: DesignItem; onPin: (key: string) => Promise<boolean>; onCheck: (id: string) => Promise<boolean>; onShow: (key: string) => void;
}) {
  const pinned = item?.key ? pins.find((p) => p.item_key === item.key) : undefined;
  if (!pins.length && !item?.key) return null;
  return (
    <section className="side-part">
      <div className="side-h"><h3>고정한 지적</h3><span>두 사람이 같은 값을 얻으면 재현으로 남습니다</span></div>
      {item?.key && !pinned && <div className="design-acts"><ActionButton className="btn-ghost" done="고정함" onAction={() => onPin(item.key!)}>{pointName(item.title)} 고정</ActionButton></div>}
      {pins.length > 0 && <ul className="moves">{pins.map((p) => {
        const mine = p.checks.find((c) => c.checker === me), value = p.snapshot.value_mm;
        return (
          <li key={p.id}>
            <button type="button" onClick={() => onShow(p.item_key)}>
              <b>{pointName(p.title)}</b><span className="num">{value === undefined || value === null ? p.snapshot.status : mmText(value)}</span>
              {p.reproduced ? <Word tone="neutral">{p.reproduced_by.length}명 재현</Word> : <Word tone="muted">재현 확인 전</Word>}
              {p.now === "changed" && <Word tone="warn" shape="warn">지금 값 다름</Word>}
              {p.now === "gone" && <Word tone="warn" shape="warn">지금 결과에 없음</Word>}
            </button>
            {p.snapshot.source && <p className="part-note num">{sourceText(p.snapshot.source)}</p>}
            <p className="part-note"><PersonTag email={p.created_by} />{p.note && ` ${p.note}`}{mine && !mine.same && ` ${mine.detail}`}</p>
            {me && me !== p.created_by && !mine?.same && <ActionButton className="btn-quiet" done="확인함" onAction={() => onCheck(p.id)}>재현 확인</ActionButton>}
          </li>
        );
      })}</ul>}
    </section>
  );
}
