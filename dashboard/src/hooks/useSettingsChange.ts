import { useEffect, useRef } from "react";

// Listen only to changes that affect this panel. Coalesce multi-step saves.
export default function useSettingsChange(kinds: string, refresh: () => unknown) {
  const latest = useRef(refresh);
  latest.current = refresh;
  useEffect(() => {
    let timer: number | undefined;
    const changed = (event: Event) => {
      if (!kinds.split(" ").includes((event as CustomEvent<string>).detail)) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => { void latest.current(); }, 90);
    };
    window.addEventListener("rdax:settings", changed);
    return () => { window.clearTimeout(timer); window.removeEventListener("rdax:settings", changed); };
  }, [kinds]);
}
