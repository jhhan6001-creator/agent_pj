// Platform 4.61.0 라이브 오피스의 방 (ADR 063). 캐릭터와 같은 카메라 · 빛으로 만든 그림 한 장 위에, 일하는 구역의 불 켠 모습만 겹친다.
//  · 구역의 불은 그 구역에서 실제로 작업 · 검토 · 조사 중인 사람이 있을 때만 켜진다. 방의 불을 꺼도 그대로라 더 또렷하다
//  · 4.64.1: 방의 불을 켜면 낮, 끄면 밤 그림이다. 두 방을 겹쳐 두고 밤만 서서히 나타나거나 사라진다. 새 그림이 올 때까지 있던 방을 보인다
//  · 가구 자리는 floor.ts 의 BLOCKS 와 같다. 받는 동안에는 바닥 윤곽만, 받지 못하면 예전의 선으로 그린 방을 보인다
import { memo, useContext, useEffect, useMemo, useState } from "react";
import { readyImage } from "../../lib/recolor";
import { ZONES, type AgentLive, type Zone } from "./agents";
import { FRAME, SIGN, iso } from "./floor";
import { OfficeNight, useOfficePalette } from "./palette";
import { SvgLights, SvgRoom, zoneLights } from "./SvgRoom";

const DIR = "/assets/office-room-v1/";
/** 방 그림의 주소. zone 을 주면 그 구역에 불이 켜진 모습(그 구역만 있고 나머지는 투명) */
export const roomSrc = (night: boolean, zone?: Zone) => `${DIR}room_${night ? "night" : "day"}${zone ? `_on_${zone}` : ""}.webp`;
/** 지금 보일 방. 고른 방의 그림이 아직 없으면 있던 방을 그대로 둔다 */
export const shownRooms = (night: boolean, got: { day?: boolean; night?: boolean }) => ({ day: !!got.day && (!night || !got.night), night: !!got.night && (night || !got.day) });

function Lamp({ src, on }: { src: string; on: boolean }) {
  const [asked, setAsked] = useState(on), [ready, setReady] = useState(false);
  useEffect(() => { if (on) setAsked(true); }, [on]);
  if (!asked) return null;
  return <img src={src} alt="" className="office-room office-lamp" data-on={(on && ready) || undefined} onLoad={() => setReady(true)} onError={() => setAsked(false)} />;
}

/** wait: 저장한 조명을 아직 못 읽었다. 낮 방이 잠깐 비쳤다 꺼지지 않게 기다린다 */
export default memo(function OfficeRoom({ live, scope, wait }: { live: Record<string, AgentLive>; scope: string; wait?: boolean }) {
  const P = useOfficePalette(), night = useContext(OfficeNight), now = night ? "night" : "day";
  const [got, setGot] = useState<{ day?: boolean; night?: boolean }>({});
  useEffect(() => {
    if (wait) return;
    let on = true;
    const tell = (ok: boolean) => { if (on) setGot((g) => (g[now] === ok ? g : { ...g, [now]: ok })); };
    readyImage(roomSrc(night)).then(() => tell(true), () => tell(false));
    return () => { on = false; };
  }, [night, now, wait]);
  const lights = useMemo(() => zoneLights(live), [live]);
  const lost = got[now] === false, shown = shownRooms(night, got);
  return (
    <>
      {!lost && (["day", "night"] as const).map((t) => got[t] && (
        <div key={t} className="office-tone" data-tone={t} data-on={shown[t] || undefined}>
          <img src={roomSrc(t === "night")} alt="" className="office-room" />
          {ZONES.map((z) => z.id !== "lounge" && <Lamp key={z.id} src={roomSrc(t === "night", z.id)} on={shown[t] && lights.some((l) => l.zone === z.id)} />)}
        </div>
      ))}
      <svg viewBox={FRAME} className="relative block h-auto w-full" aria-hidden>
        {lost ? <SvgRoom P={P} /> : !shown.day && !shown.night && <polygon points={[iso(0, 0), iso(12, 0), iso(12, 8), iso(0, 8)].map((p) => p.join()).join(" ")} fill={P.floorBase} />}
        {ZONES.map((z) => <text key={z.id} x={SIGN[z.id][0]} y={SIGN[z.id][1]} fill={P.zoneLabel} className="office-sign select-none" data-zone={z.id}>{z.label}</text>)}
      </svg>
      {lost && <SvgLights lights={lights} scope={scope} P={P} />}
    </>
  );
});
