// Platform 4.61.0 라이브 오피스의 방 (ADR 063). 캐릭터와 같은 카메라 · 빛으로 만든 그림 한 장 위에, 일하는 구역의 불 켠 모습만 겹친다.
//  · 불은 그 구역에서 실제로 작업 · 검토 · 조사 중인 사람이 있을 때만 켜진다. 불 켠 그림은 처음 켤 때 받는다
//  · 밝은 화면은 낮, 어두운 화면은 밤 사무실이다. 가구 자리는 floor.ts 의 BLOCKS 와 같다
//  · 받는 동안에는 바닥 윤곽만, 받지 못하면 예전의 선으로 그린 방을 보인다
import { memo, useEffect, useMemo, useState } from "react";
import { readyImage } from "../../lib/recolor";
import { useTheme } from "../../lib/theme";
import { ZONES, type AgentLive, type Zone } from "./agents";
import { FRAME, SIGN, iso } from "./floor";
import { useOfficePalette } from "./palette";
import { SvgLights, SvgRoom, zoneLights } from "./SvgRoom";

const DIR = "/assets/office-room-v1/";
/** 방 그림의 주소. zone 을 주면 그 구역에 불이 켜진 모습(그 구역만 있고 나머지는 투명) */
export const roomSrc = (night: boolean, zone?: Zone) => `${DIR}room_${night ? "night" : "day"}${zone ? `_on_${zone}` : ""}.webp`;

function Lamp({ src, on }: { src: string; on: boolean }) {
  const [asked, setAsked] = useState(on), [ready, setReady] = useState(false);
  useEffect(() => { if (on) setAsked(true); }, [on]);
  if (!asked) return null;
  return <img src={src} alt="" className="office-room office-lamp" data-on={(on && ready) || undefined} onLoad={() => setReady(true)} onError={() => setAsked(false)} />;
}

export default memo(function OfficeRoom({ live, scope }: { live: Record<string, AgentLive>; scope: string }) {
  const P = useOfficePalette(), night = useTheme()[0] === "dark", src = roomSrc(night);
  const [got, setGot] = useState<{ src: string; ok: boolean } | null>(null);
  useEffect(() => {
    let on = true;
    readyImage(src).then(() => { if (on) setGot({ src, ok: true }); }, () => { if (on) setGot({ src, ok: false }); });
    return () => { on = false; };
  }, [src]);
  const lights = useMemo(() => zoneLights(live), [live]);
  const ok = got?.src === src && got.ok, lost = got?.src === src && !got.ok;
  return (
    <>
      {ok && <img src={src} alt="" className="office-room" />}
      {ok && ZONES.map((z) => z.id !== "lounge" && <Lamp key={`${src}${z.id}`} src={roomSrc(night, z.id)} on={lights.some((l) => l.zone === z.id)} />)}
      <svg viewBox={FRAME} className="relative block h-auto w-full" aria-hidden>
        {lost ? <SvgRoom P={P} /> : !ok && <polygon points={[iso(0, 0), iso(12, 0), iso(12, 8), iso(0, 8)].map((p) => p.join()).join(" ")} fill={P.floorBase} />}
        {ZONES.map((z) => <text key={z.id} x={SIGN[z.id][0]} y={SIGN[z.id][1]} fill={P.zoneLabel} className="office-sign select-none" data-zone={z.id}>{z.label}</text>)}
      </svg>
      {lost && <SvgLights lights={lights} scope={scope} P={P} />}
    </>
  );
});
