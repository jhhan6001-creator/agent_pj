import { useEffect, useState } from "react";

const clock = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", hourCycle: "h23", hour: "2-digit", minute: "2-digit",
});

export default function SeoulClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const refresh = () => setNow(new Date());
    const timer = window.setInterval(refresh, 10000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);
  return <time dateTime={now.toISOString()} title="한국 표준시" className="mono shrink-0 text-fg-secondary">
    {clock.format(now)}<span className="ml-1 hidden text-fg-muted md:inline">KST</span>
  </time>;
}
