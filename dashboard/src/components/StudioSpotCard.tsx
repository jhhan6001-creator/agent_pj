// Platform 4.77.0 · 도메인 스튜디오 스팟 카드 (설계함 · 리서치 근거 DB · 보드 기록 · 시험 대조 · 부품 대장 · 구매 품의 공통)
import { BEAUTY_MED_SPOTS, type BeautyMedSpotKey } from "../lib/beautyMedAssets";

export default function StudioSpotCard({ spot, className = "" }: { spot: BeautyMedSpotKey; className?: string }) {
  const item = BEAUTY_MED_SPOTS[spot];
  return (
    <div className={`studio-spot-card ${className}`.trim()} aria-hidden="true">
      <div className="studio-spot-media">
        <img src={item.url} alt="" loading="lazy" decoding="async" draggable={false} />
      </div>
      <div className="min-w-0 space-y-1">
        <p className="text-t4 font-semibold text-fg-strong">{item.title}</p>
        <p className="break-keep text-t4-sub text-fg-muted">{item.caption}</p>
      </div>
    </div>
  );
}
