// Platform 1.17.0 · 내 기기 연결(멀티 디바이스)
//  - 켜진 내 기기 자동 배정: 요청은 켜져 있는 내 기기로 간다. 여러 대면 최근에 작업을 마친 기기 → 최근 접속 순.
//  - 대기열: 모든 내 기기가 꺼져 있으면 요청을 보관했다가 기기가 켜지면 처리한다(서버 메모리, 기본 30분).
//  - 팀 엔진 수동 실행: 본인이 직접 누를 때만 30분 동안 팀 비용으로 돈다. 팀원별 하루 횟수 한도.
//  - 본인 기기끼리만: 다른 사람의 기기 · 계정으로는 보내지 않는다(서버가 판정).
import { useEffect, useState, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { IconDevice, IconTeam } from "./icons/AxIcons";
import { Fold } from "./motion";
import { ProviderMark } from "./ProviderMark";
import { RouteStop } from "./ConnectRoute";
import { LoadFail } from "./LoadState";
import { Dots, Word } from "./ui";
import { api, fmtClock, AUTO_ROUTE, fmtAgo, type ConnectStatus } from "../api/client";
import useLoad from "../hooks/useLoad";
import { ask } from "../lib/ask";

type Device = ConnectStatus["devices"][number];
type Toast = (msg: string, kind?: "ok" | "err" | "info") => void;

const PROVIDERS: { id: "codex" | "claude" | "agy"; label: string }[] = [{ id: "codex", label: "GPT" }, { id: "claude", label: "Claude" }, { id: "agy", label: "Gemini" }];

/** 서버의 자동 배정과 같은 순서: 켜짐 · 최신 Connect → 로그인된 구독 → 최근 작업 → 최근 접속 */
export function nextDevice(data: ConnectStatus): Device | undefined {
  const ready = data.devices.filter((d) => d.online && d.version === data.version);
  const logged = (d: Device) => Object.values(d.logins ?? {}).some(Boolean);
  return [...ready].sort((a, b) =>
    Number(logged(b)) - Number(logged(a)) || (b.last_used ?? 0) - (a.last_used ?? 0) || b.seen - a.seen)[0];
}

export function MyDevicesPanel({ data, mobile, busy, change, toast, add, detail, foot }: {
  data: ConnectStatus; mobile: boolean; busy: boolean;
  change: (task: () => Promise<void>) => Promise<void>; toast: Toast;
  /** PC 추가 안내(PC 화면에서만) */ add?: ReactNode; /** 한 기기를 펼친 자리 */ detail: (d: Device) => ReactNode; foot?: ReactNode;
}) {
  const auto = data.route === AUTO_ROUTE;
  const next = nextDevice(data);
  const { data: queue, lost, load } = useLoad(() => api.connectQueue());
  const [acting, setActing] = useState("");
  useEffect(() => { const t = window.setInterval(load, 5000); return () => window.clearInterval(t); }, [load]);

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

  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<Record<string, boolean>>({});

  return (
    <article className="panel" aria-labelledby="my-pcs">
      <header className="route-head">
        <h2 id="my-pcs" className="t-section">내 PC <span className="sec-n num">{data.devices.length}대</span></h2>
        <label className="flex min-h-[2.4rem] cursor-pointer items-center gap-2 text-t4 font-semibold text-fg-strong max-md:min-h-[44px]">
          <input type="checkbox" checked={auto} disabled={mobile || busy || data.devices.length === 0} onChange={(e) => toggleAuto(e.target.checked)} />
          켜진 내 기기 자동 배정
        </label>
        {add && <button type="button" className="btn-ghost" aria-expanded={adding} onClick={() => setAdding(!adding)}>{adding ? "설치 안내 접기" : "PC 추가"}</button>}
        <p className="route-now">어디서 요청하든 켜져 있는 내 기기가 내 구독으로 처리합니다.</p>
      </header>
      {add && <Fold open={adding}><div className="route-setup"><div className="min-w-0 flex-1">{add}</div></div></Fold>}

      <div className="trail route" data-flat>
        <section><ul aria-label="내 기기" aria-live="polite">
          {data.devices.map((d) => {
            const current = d.version === data.version;
            const takes = auto ? next?.id === d.id : data.route === d.id;
            const shown = open[d.id] ?? !!d.job; // 이 PC에 보낸 요청이 있으면 열어 둔다
            return (
              <RouteStop key={d.id} id={`pc-${d.id}`} lead={takes} mark={<IconDevice className="h-[22px] w-[22px]" />} name={d.hostname}
                rank={takes ? (auto ? "다음 요청을 맡을 기기" : "지금 쓰는 기기") : undefined}
                sub={<Dots items={[`Connect v${d.version}`, `확인 ${fmtAgo(new Date(d.seen * 1000).toISOString())}`, `마지막 작업 ${d.last_used ? fmtAgo(new Date(d.last_used * 1000).toISOString()) : "없음"}`]} />}
                state={!current ? "warn" : d.online ? "done" : "off"} word={!current ? "업데이트 필요" : d.online ? "켜짐" : "꺼짐"}
                meters={<ul className="route-subs" aria-label="이 PC에 로그인된 구독">{PROVIDERS.map((p) => (
                  <li key={p.id} data-on={d.logins?.[p.id] || undefined}><ProviderMark provider={p.id} size={16} />{p.label}<span className={d.logins?.[p.id] ? "sr-only" : undefined}>{d.logins?.[p.id] ? "로그인됨" : "로그인 전"}</span></li>))}</ul>}
                toggle={{ text: "설정", open: shown, onToggle: () => setOpen({ ...open, [d.id]: !shown }) }}>{detail(d)}</RouteStop>
            );
          })}
        </ul></section>
      </div>
      {auto && !next && <p className="border-t border-line px-5 py-3 text-t4 text-warn max-md:px-4">지금 켜진 내 기기가 없습니다. 새 요청은 보관했다가 기기가 켜지면 처리합니다(최대 {Math.round((queue?.wait_s ?? 1800) / 60)}분).</p>}

      {!queue && lost && <LoadFail word="기다리는 요청을 불러오지 못했습니다" retry={load}>{lost}</LoadFail>}
      {(queue?.items.length || teamOn) ? <div className="space-y-2 border-t border-line px-5 py-3 max-md:px-4" aria-live="polite">
        {queue!.items.map((w) => <div key={w.id} className="flex flex-wrap items-center gap-2 text-t4">
          <Word tone="run" shape="run" className="min-w-0 flex-1 max-sm:basis-full">켜진 내 기기를 기다리는 요청 · {Math.max(1, Math.round(w.waited_s / 60))}분째</Word>
          {w.team_ok && <button className="btn-ghost touch" disabled={!!acting || !team || (!teamOn && team.left <= 0)}
            onClick={async () => (await ask({ title: "팀 엔진으로 실행할까요?", body: `이 요청과 앞으로 30분 동안의 내 에이전트 작업이 팀 비용으로 돕니다. 오늘 ${team?.left ?? 0}회 남았습니다.`, ok: "팀 엔진으로 실행" }))
              && act("team:" + w.id, () => api.teamEngine(w.id), "팀 엔진으로 실행합니다.")}>
            {acting === "team:" + w.id ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : <IconTeam className="h-4 w-4" aria-hidden />}팀 엔진으로 실행</button>}
          <button className="btn-ghost touch" disabled={!!acting} onClick={() => act("cancel:" + w.id, () => api.cancelQueued(w.id), "요청을 취소했습니다.")}>취소</button>
        </div>)}
        {teamOn && <div className="flex flex-wrap items-center gap-2 text-t4">
          <span className="min-w-0 flex-1 text-fg">팀 엔진으로 실행 중 · {fmtClock(team!.active_until * 1000)}까지 · 오늘 {team!.used}/{team!.limit}회</span>
          <button className="btn-ghost touch" disabled={!!acting} onClick={() => act("off", () => api.teamEngineOff(), "다시 내 기기로 처리합니다.")}>내 기기로 되돌리기</button>
        </div>}
      </div> : null}
      <footer className="route-foot">
        <p className="part-note">다른 팀원의 기기로는 보내지 않습니다. {team && <>‘팀 엔진으로 실행’은 기기를 기다리는 에이전트 작업에서 직접 누를 때만 팀 비용으로 돕니다. 오늘 {team.left}/{team.limit}회 남음. </>}아이디어방 · Slack 개인 작업은 내 기기로만 처리합니다.</p>
        {foot}
      </footer>
    </article>
  );
}
