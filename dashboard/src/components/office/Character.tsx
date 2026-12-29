// 라이브 오피스 캐릭터 한 명 (발끝이 (0,0), 높이 약 44)
//  Platform 4.58.0 (ADR 060): 모습은 Blender 로 만든 캐릭터 10명 한 가지다. 사용자는 색과 별명만 바꾼다.
//   예전의 도형 캐릭터 · 테마 · 소품 · 올린 그림은 없앴다. 저장돼 있어도 쓰지 않는다.
//   바닥 그림자는 캐릭터와 따로 그려 뛰거나 걸어도 바닥에 남고, 그림을 못 읽으면 그림자만 남는다(이름은 바깥이 적는다).
import { memo } from "react";
import type { AgentMeta, OfficeState } from "./agents";
import Sprite from "./Sprite";
import { clipOf, tintOf, type Clip } from "./sprites";

/** 오피스 장면이 정한 지금 동작. 없으면 상태에 맞는 정지 그림이다 */
export interface Act {
  clip: Clip; moving: boolean; once?: boolean; flip?: boolean; /** 걸음처럼 빠르기가 달라지는 동작의 초당 칸 수 */ fps?: number;
  /** 지금 되풀이가 한 바퀴를 마칠 때까지 기다렸다 이어 붙는다 */ soft?: boolean; /** 동작 번호. 같은 동작을 또 하면 번호가 다르다 */ seq?: number;
}

function Character({ meta, color, state, uid, act, big, onEnd }: {
  meta: AgentMeta; color: string; state: OfficeState; uid: string; act?: Act; /** 크게 보는 자리(꾸미기 미리보기) */ big?: boolean; onEnd?: (seq: number) => void;
}) {
  const now = act ?? { clip: clipOf(state), moving: false };
  return (
    <g>
      <defs><radialGradient id={`sh-${uid}`}><stop offset="0" stopColor="#000" stopOpacity="0.55" /><stop offset="0.6" stopColor="#000" stopOpacity="0.28" /><stop offset="1" stopColor="#000" stopOpacity="0" /></radialGradient></defs>
      <ellipse cx={0} cy={0.5} rx={13} ry={4.8} fill={`url(#sh-${uid})`} />
      <Sprite id={meta.id} color={tintOf(color, meta.color)} {...now} big={big} onEnd={onEnd} />
    </g>
  );
}

export default memo(Character);
