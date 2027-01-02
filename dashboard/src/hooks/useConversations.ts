// Platform 4.19.0 · 코파일럿 대화 보관(계획 7.2 「과제와 계정 경계」)
//  · 대화는 과제마다 하나, 과제 밖은 하나. 초안 · 이력 · 서버 대화 번호를 함께 나눠 다른 과제의 문맥이 섞여 나가지 않는다
//  · 늦게 온 답은 메시지 번호로 원래 대화를 찾아 들어간다. 계정이 바뀌면 모두 지우고 받던 응답도 끊는다
//  · 화면을 새로고침하면 사라진다(대화 원문을 브라우저 저장소에 남기지 않는다)
import { useCallback, useEffect, useRef, useState } from "react";

export const GENERAL = "";
interface Conv<M> { msgs: M[]; draft: string }
export interface Run { ctrl: AbortController; sessionId?: string }

export function useConversations<M extends { id: number }>(scope: string, account: string) {
  const [convs, setConvs] = useState<Record<string, Conv<M>>>({});
  const [running, setRunning] = useState<string[]>([]);
  const [unread, setUnread] = useState<string[]>([]);
  const runs = useRef(new Map<string, AbortController>());
  const sessions = useRef(new Map<string, string>());

  const edit = useCallback((s: string, f: (c: Conv<M>) => Conv<M>) =>
    setConvs((all) => ({ ...all, [s]: f(all[s] ?? { msgs: [], draft: "" }) })), []);
  const append = useCallback((s: string, add: M[]) => edit(s, (c) => ({ ...c, msgs: [...c.msgs.slice(-30), ...add] })), [edit]);
  const patch = useCallback((id: number, f: (m: M) => M) => setConvs((all) => {
    const s = Object.keys(all).find((k) => all[k].msgs.some((m) => m.id === id));
    return s === undefined ? all : { ...all, [s]: { ...all[s], msgs: all[s].msgs.map((m) => (m.id === id ? f(m) : m)) } };
  }), []);
  const setDraft = useCallback((v: string | ((d: string) => string)) =>
    edit(scope, (c) => ({ ...c, draft: typeof v === "function" ? v(c.draft) : v })), [edit, scope]);

  /** 대화마다 한 번에 하나만 보낸다. 이미 보내는 중이면 null(화면이 다시 그려지기 전의 연타도 막는다) */
  const begin = useCallback((s: string): AbortController | null => {
    if (runs.current.has(s)) return null;
    const ctrl = new AbortController();
    runs.current.set(s, ctrl);
    setRunning([...runs.current.keys()]);
    return ctrl;
  }, []);
  const end = useCallback((s: string, ctrl: AbortController) => {
    if (runs.current.get(s) !== ctrl) return; // 계정이 바뀌어 이미 치운 요청
    runs.current.delete(s);
    setRunning([...runs.current.keys()]);
  }, []);
  const stop = useCallback((s: string) => runs.current.get(s)?.abort(), []);

  const clear = useCallback(() => {
    runs.current.forEach((c) => c.abort());
    runs.current.clear();
    sessions.current.clear();
    setConvs({}); setRunning([]); setUnread([]);
  }, []);
  const who = useRef(account);
  useEffect(() => { if (who.current !== account) { who.current = account; clear(); } }, [account, clear]);
  useEffect(() => () => { runs.current.forEach((c) => c.abort()); }, []);

  const markUnread = useCallback((s: string) => setUnread((u) => (u.includes(s) ? u : [...u, s])), []);
  const markRead = useCallback((s: string) => setUnread((u) => (u.includes(s) ? u.filter((x) => x !== s) : u)), []);

  const mine = convs[scope];
  return {
    msgs: mine?.msgs ?? (EMPTY as M[]), draft: mine?.draft ?? "", setDraft, append, patch, begin, end, stop, sessions,
    running, unread, markUnread, markRead, has: (s: string) => !!convs[s]?.msgs.length,
    /** 4.88.0: 다른 범위에 쓰다 만 질문(「P17에 쓰던 질문이 있습니다」) */ draftOf: (s: string) => convs[s]?.draft ?? "",
  };
}
const EMPTY: never[] = [];
