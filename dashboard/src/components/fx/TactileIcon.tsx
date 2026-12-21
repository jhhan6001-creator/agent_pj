// Platform 4.17.0 (ADR 042): Tactile 3D 아이콘 한 장. 장식 그림이라 늘 alt="" · aria-hidden · lazy 로 그린다(뜻은 옆 글자가 말한다).
//  · 크기는 40px 이상만(TACTILE_ICON_MIN). 작은 자리는 lucide-react 아이콘을 쓴다.
//  · 나타날 때 한 번 옅게 떠오르고(.tactile-icon, 260ms · 투명도만), 누를 수 있는 부모에 마우스를 올리면 4도 기운다. 모션 줄이기면 둘 다 없다.
import type { CSSProperties } from "react";
import {
  agentAssetUrl, TACTILE_ICON_MIN, trackAssetUrl, type AgentAssetKey, type TrackAssetKey,
} from "../../lib/tactileAssets";

type Props = { size?: number; className?: string; style?: CSSProperties } & (
  | { agent: AgentAssetKey; track?: never }
  | { track: TrackAssetKey; agent?: never }
);

export function TactileIcon({ size = TACTILE_ICON_MIN, className = "", style, ...k }: Props) {
  const px = Math.max(TACTILE_ICON_MIN, Math.round(size));
  const src = k.agent ? agentAssetUrl(k.agent) : trackAssetUrl(k.track as TrackAssetKey);
  return (
    <img
      src={src}
      alt=""
      aria-hidden="true"
      loading="lazy"
      decoding="async"
      draggable={false}
      width={px}
      height={px}
      style={style}
      className={`tactile-icon shrink-0 select-none ${className}`}
    />
  );
}
