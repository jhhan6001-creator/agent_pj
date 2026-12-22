// Platform 1.17.0 · 내 기기 연결(멀티 디바이스)
//  - 켜진 내 기기 자동 배정: 요청은 켜져 있는 내 기기로 간다. 여러 대면 최근에 작업을 마친 기기 → 최근 접속 순.
//  - 대기열: 모든 내 기기가 꺼져 있으면 요청을 보관했다가 기기가 켜지면 처리한다(서버 메모리, 기본 30분).
//  - 팀 엔진 수동 실행: 본인이 직접 누를 때만 30분 동안 팀 비용으로 돈다. 팀원별 하루 횟수 한도.
//  - 본인 기기끼리만: 다른 사람의 기기 · 계정으로는 보내지 않는다(서버가 판정).
import { useCallback, useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { IconDevice, IconTeam } from "./icons/AxIcons";
import { api, AUTO_ROUTE, fmtAgo, type ConnectQueue, type ConnectStatus } from "../api/client";

type Device = ConnectStatus["devices"][number];
type Toast = (msg: string, kind?: "ok" | "err" | "info") => void;

const PROVIDERS: { id: "codex" | "claude" | "agy"; label: string }[] = [{ id: "codex", label: "GPT" }, { id: "claude", label: "Claude" }, { id: "agy", label: "Gemini" }];
const clock = (sec: number) => new Date(sec * 1000).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Seoul" });

/** 서버의 자동 배정과 같은 순서: 켜짐 · 최신 Connect → 로그인된 구독 → 최근 작업 → 최근 접속 */
export function nextDevice(data: ConnectStatus): Device | undefined {
  const ready = data.devices.filter((d) => d.online && d.version === data.version);
  const logged = (d: Device) => Object.values(d.logins ?? {}).some(Boolean);
  return [...ready].sort((a, b) =>
    Number(logged(b)) - Number(logged(a)) || (b.last_used ?? 0) - (a.last_used ?? 0) || b.seen - a.seen)[0];
}

export function MyDevicesPanel({ data, mobile, busy, change, toast }: {
  data: ConnectStatus; mobile: boolean; busy: boolean;
  change: (task: () => Promise<void>) => Promise<void>; toast: Toast;
}) {
  const auto = data.route === AUTO_ROUTE;
  const next = nextDevice(data);
  const [queue, setQueue] = useState<ConnectQueue | null>(null);
  const [acting, setActing] = useState("");
  const load = useCallback(() => { api.connectQueue().then(setQueue).catch(() => setQueue(null)); }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 5000); return () => window.clearInterval(t); }, [load]);

  const toggleAuto = (on: boolean) => {
    if (on) { change(async () => { await api.routeConnect(AUTO_ROUTE); toast("이제 켜져 있는 내 기기가 요청을 처리합니다.", "ok"); }); return; }
    const keep = next ?? data.devices[0];
    if (!keep) return;
    change(async () => { await api.routeConnect(keep.id); toast(`${keep.hostname} 한 대만 사용합니다.`, "info"); });
  };
  const act = async (key: string, task: () => Promise<unknown>, msg: string) => {
    setActing(key);
    try { await task(); toast(msg, "ok"); load(); } catch (e) { toast(e instanceof Error ? e.message : "다시 시도하세요.", "err"); } finally { setActing(""); }
  };
  const team = queue?.team;
  const teamOn = !!team?.active_until;

  return (
    <div className="space-y-4 rounded-xl border border-line-strong bg-surface p-4">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <h3 className="text-lg font-semibold text-fg-strong">내 기기 연결 · {data.devices.length}대</h3>
          <p className="mt-1 text-sm text-fg-muted">어디서 요청하든 켜져 있는 내 기기가 내 구독으로 처리합니다. 다른 팀원의 기기로는 보내지 않습니다.</p>
        </div>
        <label className="flex min-h-[44px] cursor-pointer items-center gap-2 text-sm font-semibold text-fg-strong max-sm:w-full">
          <input type="checkbox" className="h-4 w-4" checked={auto} disabled={mobile || busy || data.devices.length === 0}
            onChange={(e) => toggleAuto(e.target.checked)} />
          켜진 내 기기 자동 배정
        </label>
      </div>

      <ul className="grid gap-2 sm:grid-cols-2" aria-label="내 기기">
        {data.devices.map((d) => {
          const current = d.version === data.version;
          const takes = auto ? next?.id === d.id : data.route === d.id;
          return (
            <li key={d.id} className={`rounded-lg border px-3 py-2.5 text-sm ${takes ? "border-accent-line/60" : "border-line"}`}>
              <div className="flex items-center gap-2">
                <IconDevice className="h-4 w-4 shrink-0 text-fg-muted" aria-hidden />
                <span className="min-w-0 flex-1 truncate font-semibold text-fg-strong" title={d.hostname}>{d.hostname}</span>
                <span className={`text-xs ${d.online ? "text-ok" : "text-fg-muted"}`}>{d.online ? "켜짐" : "꺼짐"}</span>
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
                {PROVIDERS.map((p) => <span key={p.id} className={d.logins?.[p.id] ? "font-semibold text-fg-strong" : "text-fg-muted"}>
                  {p.label} {d.logins?.[p.id] ? "로그인됨" : "미로그인"}</span>)}
                <span>마지막 작업 {d.last_used ? fmtAgo(new Date(d.last_used * 1000).toISOString()) : "없음"}</span>
                {!current && <span className="text-warn">Connect 업데이트 필요</span>}
              </div>
              {takes && <p className="mt-1.5 text-xs font-semibold text-accent">{auto ? "다음 요청을 맡을 기기" : "지금 쓰는 기기"}</p>}
            </li>
          );
        })}
      </ul>
      {auto && !next && <p className="text-sm text-warn">지금 켜진 내 기기가 없습니다. 새 요청은 보관했다가 기기가 켜지면 처리합니다(최대 {Math.round((queue?.wait_s ?? 1800) / 60)}분).</p>}

      {(queue?.items.length || teamOn) ? <div className="space-y-2 border-t border-line pt-3" aria-live="polite">
        {queue!.items.map((w) => <div key={w.id} className="flex flex-wrap items-center gap-2 text-sm">
          <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none text-warn" aria-hidden />
          <span className="min-w-0 flex-1 text-warn max-sm:basis-[calc(100%-1.5rem)]">켜진 내 기기를 기다리는 요청 · {Math.max(1, Math.round(w.waited_s / 60))}분째</span>
          {w.team_ok && <button className="btn-ghost touch" disabled={!!acting || !team || (!teamOn && team.left <= 0)}
            onClick={() => window.confirm(`이 요청과 앞으로 30분 동안의 내 에이전트 작업을 팀 엔진(팀 비용)으로 실행할까요? 오늘 ${team?.left ?? 0}회 남았습니다.`)
              && act("team:" + w.id, () => api.teamEngine(w.id), "팀 엔진으로 실행합니다.")}>
            {acting === "team:" + w.id ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : <IconTeam className="h-4 w-4" aria-hidden />}팀 엔진으로 실행</button>}
          <button className="btn-ghost touch" disabled={!!acting} onClick={() => act("cancel:" + w.id, () => api.cancelQueued(w.id), "요청을 취소했습니다.")}>취소</button>
        </div>)}
        {teamOn && <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="min-w-0 flex-1 text-fg">팀 엔진으로 실행 중 · {clock(team!.active_until)}까지 · 오늘 {team!.used}/{team!.limit}회</span>
          <button className="btn-ghost touch" disabled={!!acting} onClick={() => act("off", () => api.teamEngineOff(), "다시 내 기기로 처리합니다.")}>내 기기로 되돌리기</button>
        </div>}
      </div> : null}
      {team && <p className="text-xs text-fg-muted">‘팀 엔진으로 실행’은 기기를 기다리는 에이전트 작업에서 직접 누를 때만 팀 비용으로 돕니다. 오늘 {team.left}/{team.limit}회 남음. 아이디어방 · Slack 개인 작업은 내 기기로만 처리합니다.</p>}
    </div>
  );
}
