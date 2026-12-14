// v0.85 표준 레퍼런스 과제 (구 '모범 과제' golden_cases) — 팀원 전원 열람 / 지정 · 해제는 팀장
import { useCallback, useEffect, useState } from "react";
import { api, type GoldenCase, type Project } from "../api/client";
import { Empty, SectionHead } from "./ui";
import { TrackLabel } from "./Glyphs";

export default function ReferenceCases({ tick, projects, onOpen, toast }: { tick: number; projects: Project[];
  onOpen: (id: string) => void; toast: (t: string, tone?: "info" | "ok" | "err") => void }) {
  const [items, setItems] = useState<GoldenCase[]>([]);
  const [canManage, setCanManage] = useState(false);
  const [pid, setPid] = useState("");
  const [lessons, setLessons] = useState("");
  const load = useCallback(() => api.goldenPublic().then((d) => { setItems(d.items); setCanManage(d.can_manage); }).catch(() => undefined), []);
  useEffect(() => { load(); }, [load, tick]);
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast(ok, "ok"); load(); } catch (e: any) { toast(e.message, "err"); }
  };
  const trackName = (t: string) => projects.find((p) => p.track_type === t)?.track_name ?? t;

  return (
    <div className="border border-line bg-ink-900">
      <SectionHead title={`표준 레퍼런스 과제 (${items.length})`}
        desc="완료된 우수 과제의 기획 구조 · 작업 분해 · 실제 일정입니다. 새 아이디어방 개요서와 일정 추정의 기준선으로 씁니다." />
      {items.length === 0 ? <Empty>지정된 표준 레퍼런스 과제가 없습니다.{canManage ? " 아래에서 완료된 과제를 지정하세요." : ""}</Empty> : (
        <table className="m-cards w-full table-fixed text-sm">
          <thead className="border-b border-line">
            <tr><th className="th">과제</th><th className="th w-44">트랙</th><th className="th th-num w-28">실제 소요</th>
              <th className="th">핵심 시사점</th>{canManage && <th className="th w-24" />}</tr>
          </thead>
          <tbody className="divide-y divide-line">
            {items.map((g) => (
              <tr key={g.id} className="trow">
                <td className="td" data-label="과제"><button className="text-left text-zinc-100 hover:underline" onClick={() => onOpen(g.project_id)}>{g.title}</button>
                  {g.brief?.work_packages?.length ? <div className="text-xs text-zinc-400">작업 패키지 {g.brief.work_packages.length}개</div> : null}</td>
                <td className="td text-zinc-300" data-label="트랙"><TrackLabel type={g.track_type} name={trackName(g.track_type)} /></td>
                <td className="td mono td-num text-zinc-200" data-label="실제 소요">{g.actual_duration_days}일</td>
                <td className="td readable text-zinc-300" data-label="핵심 시사점">{g.key_lessons || "-"}</td>
                {canManage && <td className="td text-right">
                  <button className="btn-ghost py-0.5 text-xs" onClick={() => act(() => api.deleteGolden(g.id), "지정을 해제했습니다.")}>해제</button></td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {canManage && (
        <div className="flex flex-wrap items-end gap-2 border-t border-line px-4 py-3">
          <label className="block w-72"><span className="label">완료된 과제 지정 (팀장)</span>
            <select className="input" value={pid} onChange={(e) => setPid(e.target.value)}>
              <option value="">과제 선택</option>
              {projects.filter((p) => p.lifecycle_stage !== "IDEA").map((p) => (
                <option key={p.project_id} value={p.project_id}>{p.project_code ? `${p.project_code} ` : ""}{p.project_name}</option>))}
            </select></label>
          <label className="block min-w-[18rem] flex-1"><span className="label">핵심 시사점</span>
            <input className="input" value={lessons} onChange={(e) => setLessons(e.target.value)} placeholder="예: 기구 협의는 착수 1주 차에 잡아야 일정이 맞는다" /></label>
          <button className="btn-primary" disabled={!pid}
            onClick={() => act(() => api.addGolden(pid, lessons), "표준 레퍼런스 과제로 지정했습니다.").then(() => { setPid(""); setLessons(""); })}>지정</button>
        </div>
      )}
    </div>
  );
}
