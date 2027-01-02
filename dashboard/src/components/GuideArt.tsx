// Platform 1.6.1 → 4.77.0 · 처음 쓰는 사람 및 현장 연결용 스튜디오 안내 그림
//  · Blender 3D 광학 실험대 그림을 기본으로 쓰고, 그림을 받지 못하면 ADR 050 선화(구조는 선, 광점 하나)로 돌아간다.
import { useState } from "react";
import { BEAUTY_MED_GUIDES } from "../lib/beautyMedAssets";
import { Art, DIM, Light, P, R, type ArtProps } from "./EmptyArt";

const GuideConnectFallback = (a: ArtProps) => (
  <Art label="내 PC와 AX를 잇는 연결" {...a}>
    <R x="8" y="34" width="52" height="36" rx="5" />
    <P d="M34 70v9M23 79h22" />
    <R x="106" y="26" width="46" height="26" rx="5" /><R x="106" y="58" width="46" height="26" rx="5" />
    <P d="M115 39h.01M115 71h.01" strokeWidth={3} />
    <P d="M125 39h18M125 71h18M17 45h18M17 54h10" stroke={DIM} />
    <P d="M67 55h5M94 55h5" />
    <Light x={83} y={55} />
  </Art>
);

const GuideGdlinkFallback = (a: ArtProps) => (
  <Art label="GD-Link 연결과 출력 부하 분리 점검" {...a}>
    <R x="38" y="36" width="76" height="48" rx="6" />
    <R x="64" y="48" width="24" height="20" rx="3" stroke={DIM} />
    <R x="16" y="48" width="22" height="22" rx="4" />
    <R x="128" y="48" width="20" height="22" rx="4" stroke={DIM} />
    <P d="M114 54h7M114 64h7" stroke={DIM} />
    <Light x={27} y={59} />
    <Light x={128} y={59} alert />
  </Art>
);

/** 내 PC 연결 — PC 와 AX 사이의 광학 페어링 브리지 */
export function GuideConnect({ size = 220 }: ArtProps) {
  const [failed, setFailed] = useState(false);
  if (failed) return <GuideConnectFallback size={size} />;
  return (
    <img
      src={BEAUTY_MED_GUIDES.pcConnect}
      alt="내 PC와 AX를 잇는 연결"
      width={size}
      height={Math.round(size * 0.75)}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className="mx-auto block h-auto max-w-[55vw]"
    />
  );
}

/** GD-Link 보드 기록 안전 도해 — SWD 4핀 연결 확인 · 출력 부하 분리 · 기판 판본 실크 대조 */
export function GuideGdlinkSafety({ size = 192 }: ArtProps) {
  const [failed, setFailed] = useState(false);
  if (failed) return <GuideGdlinkFallback size={size} />;
  return (
    <img
      src={BEAUTY_MED_GUIDES.gdlinkSafety}
      alt="GD-Link 연결 및 출력 부하 분리 확인"
      width={size}
      height={Math.round(size * 0.5625)}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className="block h-auto max-w-full"
    />
  );
}
