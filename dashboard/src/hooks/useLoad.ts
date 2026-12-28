// 4.30.0 판 하나가 보여 줄 자료 읽기 (ADR 050). 화면은 components/LoadState.tsx 가 그린다
//  · 열 때, deps(기간 · 분류 같은 조건)나 tick(실시간 알림)이 바뀔 때 읽는다. load() 는 다시 읽고 읽었는지를 돌려준다(새로 고침 단추가 「갱신됨」을 보일지 정한다)
//  · 같은 조건으로 다시 읽다 실패하면 보던 값을 그대로 두고 lost 만 채운다. 조건이 바뀐 뒤 실패하면 지운다: 7일을 골랐는데 30일 값이 남아 있으면 안 된다
//  · 조건을 바꾸고 새 답이 오기 전에는 stale 이다. 제목이 먼저 바뀌는 판은 이때 옛 목록을 감춘다
import { useCallback, useEffect, useRef, useState } from "react";

export default function useLoad<T>(read: () => Promise<T>, deps: (string | number | boolean)[] = [], tick: unknown = 0) {
  const key = deps.join("\n");
  const [got, setGot] = useState<{ key: string; data: T; at: Date } | null>(null);
  const [bad, setBad] = useState<{ key: string; why: string } | null>(null);
  const seq = useRef(0);
  const load = useCallback(async (): Promise<boolean> => {
    const mine = ++seq.current; // 늦게 온 옛 답이 새 답을 덮지 않게
    try {
      const data = await read();
      if (mine === seq.current) { setGot({ key, data, at: new Date() }); setBad(null); }
      return true;
    } catch (e: any) {
      if (mine === seq.current) { setGot((g) => (g?.key === key ? g : null)); setBad({ key, why: e.message || "서버가 답하지 않습니다." }); }
      return false;
    }
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { void load(); return () => { seq.current++; }; }, [load, tick]);
  return {
    data: got?.data ?? null, at: got?.at ?? null, stale: !!got && got.key !== key, lost: bad?.key === key ? bad.why : "", load,
    /** 저장하고 받은 답을 그대로 넣을 때 */ put: (data: T) => setGot({ key, data, at: new Date() }),
  };
}
