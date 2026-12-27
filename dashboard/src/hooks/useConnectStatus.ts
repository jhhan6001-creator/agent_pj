// 내 PC(Connect) 상태. 로그인 · 확인 요청이 진행 중이면 3초, 아니면 15초마다 다시 읽는다. 못 읽어도 보던 값을 지우지 않는다.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type ConnectStatus } from "../api/client";

export default function useConnectStatus(revision = 0) {
  const [data, setData] = useState<ConnectStatus | null>(null);
  const [error, setError] = useState("");
  const seq = useRef(0);
  const refresh = useCallback(async () => {
    const cur = ++seq.current;
    try { const s = await api.connectStatus(); if (cur === seq.current) { setData(s); setError(""); } }
    catch (e) { if (cur === seq.current) setError(e instanceof Error ? e.message : "PC 상태를 불러오지 못했습니다."); }
  }, []);
  const busyJob = !!data?.devices.some((d) => d.job && ["pending", "running"].includes(d.job.state));
  const fast = busyJob || !!data?.pending;
  useEffect(() => {
    refresh();
    const t = window.setInterval(refresh, fast ? 3000 : 15000);
    return () => { seq.current++; window.clearInterval(t); };
  }, [refresh, fast, revision]);
  return { data, error, refresh };
}
