// Platform 4.30.0 · 아이디어방 자료: 과제 머리의 계기판(IdeaCourse)과 본문(IdeaRoomPanel)이 같은 자료를 함께 읽는다
//  늦게 온 답이 새 답을 덮지 않게 차례를 세고, 정리 · 작성 중에는 이벤트를 놓쳐도 끝을 알 수 있게 5초마다 다시 읽는다
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type IdeaRoom } from "../api/client";

export interface IdeaData { room: IdeaRoom | null; /** 마지막으로 읽지 못한 이유. room 이 남아 있으면 그 전 내용이다 */ lost: string; load: () => Promise<void> }

/** 빠진 칸이 있어도 화면이 멈추지 않게 채운다. 목록 자체가 없으면 받지 못한 것으로 본다 */
function whole(r: IdeaRoom): IdeaRoom {
  if (!Array.isArray(r?.notes) || !Array.isArray(r.drafts)) throw new Error("서버 답에 의견 목록이 없습니다.");
  return {
    ...r,
    notes: r.notes.map((n) => ({ ...n, files: n.files ?? [], body: n.body ?? "" })),
    drafts: r.drafts.map((d) => ({ ...d, note_ids: d.note_ids ?? [], content_md: d.content_md ?? "" })),
    my_llm: r.my_llm ?? { ready: false, reason: "", label: "내 AI 상태를 확인하지 못했습니다." },
  };
}

export function useIdeaRoom(projectId: string, tick: number, enabled: boolean): IdeaData {
  const [st, setSt] = useState<{ id: string; room: IdeaRoom | null; lost: string }>({ id: projectId, room: null, lost: "" });
  const seq = useRef(0);
  const load = useCallback(async () => {
    const mine = ++seq.current;
    try {
      const room = whole(await api.ideaRoom(projectId));
      if (mine === seq.current) setSt({ id: projectId, room, lost: "" });
    } catch (e: any) {
      if (mine === seq.current) setSt((s) => ({ id: projectId, room: s.id === projectId ? s.room : null, lost: e.message }));
    }
  }, [projectId]);
  useEffect(() => { if (enabled) void load(); }, [load, tick, enabled]);
  const room = st.id === projectId ? st.room : null;
  const busy = enabled && !!room && (room.notes.some((n) => n.status === "running") || room.drafts.some((d) => d.status === "running"));
  useEffect(() => { if (!busy) return; const t = window.setInterval(load, 5000); return () => window.clearInterval(t); }, [busy, load]);
  return { room, lost: st.id === projectId ? st.lost : "", load };
}
