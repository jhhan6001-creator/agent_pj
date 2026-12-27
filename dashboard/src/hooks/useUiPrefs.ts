// Platform 1.7.0: 개인 화면 설정(캐릭터 꾸미기 · 오피스 접힘) — 서버 /api/me/ui-prefs 를 한 번 읽고 화면끼리 공유
import { useCallback, useEffect, useState } from "react";
import { api, type UiPrefs } from "../api/client";

const DEFAULT: UiPrefs = { preset: "minimal", office_collapsed: false, agents: {} };
let cache: UiPrefs | null = null;
let loading: Promise<void> | null = null;
const subs = new Set<(p: UiPrefs) => void>();
const emit = (p: Partial<UiPrefs>) => { const next = { ...DEFAULT, ...p }; cache = next; subs.forEach((f) => f(next)); };

export function useUiPrefs() {
  const [prefs, setPrefs] = useState<UiPrefs>(cache ?? DEFAULT);
  const [ready, setReady] = useState(!!cache);
  useEffect(() => {
    const f = (p: UiPrefs) => { setPrefs(p); setReady(true); };
    subs.add(f);
    if (!cache && !loading) {
      loading = api.uiPrefs().then(emit).catch(() => emit(DEFAULT)).finally(() => { loading = null; });
    } else if (cache) f(cache);
    return () => { subs.delete(f); };
  }, []);
  /** 화면에 바로 반영하고 서버에 저장한다. 실패하면 이전 값으로 되돌리고 오류를 던진다. */
  const save = useCallback(async (next: UiPrefs) => {
    const prev = cache ?? DEFAULT;
    emit(next);
    try {
      const { preset, office_collapsed, agents } = next;
      emit(await api.putUiPrefs({ preset, office_collapsed, agents }));
    } catch (e) { emit(prev); throw e; }
  }, []);
  return { prefs, ready, save };
}
