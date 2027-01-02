// Platform 1.7.0: 개인 화면 설정(캐릭터 꾸미기 · 오피스 접힘 · 오피스 조명) — 서버 /api/me/ui-prefs 를 한 번 읽고 화면끼리 공유
import { useCallback, useEffect, useState } from "react";
import { api, type UiPrefs } from "../api/client";

const DEFAULT: UiPrefs = { preset: "minimal", office_collapsed: false, office_lights_off: false, panel_office_open: false, agents: {} };
let cache: UiPrefs | null = null;
let loading: Promise<void> | null = null;
const subs = new Set<(p: UiPrefs) => void>();
const emit = (p: Partial<UiPrefs>) => { const next = { ...DEFAULT, ...p }; cache = next; subs.forEach((f) => f(next)); };

// Also invalidate an unmounted office so the next page does not reuse stale preferences.
let generation = 0;
function readPrefs() {
  const id = ++generation;
  loading = api.uiPrefs().then(value => {
    if (id === generation) emit(value);
  }).catch(() => {
    if (id === generation && !cache) emit(DEFAULT);
  }).finally(() => { if (id === generation) loading = null; });
}
if (typeof window !== "undefined") window.addEventListener("rdax:settings", event => {
  if ((event as CustomEvent).detail !== "ui") return;
  if (subs.size) readPrefs();
  else { generation++; cache = null; loading = null; }
});

export function useUiPrefs() {
  const [prefs, setPrefs] = useState<UiPrefs>(cache ?? DEFAULT);
  const [ready, setReady] = useState(!!cache);
  useEffect(() => {
    const f = (p: UiPrefs) => { setPrefs(p); setReady(true); };
    subs.add(f);
    if (!cache && !loading) {
      readPrefs();
    } else if (cache) f(cache);
    return () => { subs.delete(f); };
  }, []);
  /** 화면에 바로 반영하고 서버에 저장한다. 실패하면 이전 값으로 되돌리고 오류를 던진다. */
  const save = useCallback(async (next: UiPrefs) => {
    const prev = cache ?? DEFAULT;
    const id = ++generation;
    loading = null;
    emit(next);
    try {
      const { preset, office_collapsed, office_lights_off, panel_office_open = false, agents } = next;
      const saved = await api.putUiPrefs({ preset, office_collapsed, office_lights_off, panel_office_open, agents });
      if (id === generation) emit(saved);
    } catch (e) { if (id === generation) emit(prev); throw e; }
  }, []);
  return { prefs, ready, save };
}
