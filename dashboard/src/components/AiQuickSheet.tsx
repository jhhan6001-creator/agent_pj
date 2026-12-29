// Platform 1.7.0 휴대폰의 「내 AI 연결」 시트. 코파일럿 머리의 「연결 정보」가 openAiConnection() 으로 연다
//  4.30.0 (ADR 050): 대화를 떠나지 않고 위에서부터 본다. 다음 요청이 누구에게 가는지 → PC로 보낸 요청이 어디까지 갔는지 → 내 PC와 구독의 상태.
//   줄 · 말 · 색은 연결 화면(MyAiConnectionPage)과 같은 것을 쓴다(ConnectRoute.tsx · lib/connectView.ts)
//  휴대폰에서는 PC 해제 · 새 연결 코드 발급 · 사용 PC 변경을 하지 않는다(읽기 전용). 상태 조회 API 만 부른다
import { useEffect, useState } from "react";
import { IconDevice, IconRefresh } from "./icons/AxIcons";
import { SESSION_EXPIRED, type LocalProvider } from "../api/client";
import { useAuth } from "../context/AuthContext";
import useSettingsChange from "../hooks/useSettingsChange";
import useConnectStatus from "../hooks/useConnectStatus";
import { useSessionExpired } from "../lib/apiClient";
import { jobName, jobSay, keepText, planText, readPc, readProvider, SUB_NAME, usableProviders } from "../lib/connectView";
import { AI_CONNECTION_EVENT } from "../lib/copilotBus";
import { LimitMeters, RouteNow, RouteStop, STOP_WORD } from "./ConnectRoute";
import LoadState, { LoadFail, STALE } from "./LoadState";
import MobileBottomSheet from "./MobileBottomSheet";
import { ProviderMark } from "./ProviderMark";
import { Dots, Empty, Word } from "./ui";

function Glance() {
  const { data: pc, error, refresh } = useConnectStatus();
  useSettingsChange("connect admin", refresh);
  const expired = useSessionExpired() || error === SESSION_EXPIRED;
  const notice = expired ? (
    <div role="alert" className="dlg-wait"><Word tone="danger" shape="stop">로그인 만료</Word><span>PC 연결은 서버에 그대로 남아 있습니다.</span>
      <button type="button" className="btn-ghost touch" onClick={() => window.location.reload()}><IconRefresh className="h-4 w-4" />다시 로그인</button></div>
  ) : error && pc ? <LoadFail word={STALE} retry={refresh}>{keepText(error)}</LoadFail> : null;
  if (!pc) return notice ?? <LoadState what="연결 상태를" lost={keepText(error)} retry={refresh} rows={4} cols={[2.4, 9, 4]} />;

  const order: LocalProvider[] = pc.priority ?? ["codex", "claude", "agy"];
  const { device, main, state, word, sub, name } = readPc(pc);
  const lead = usableProviders(pc, device, order)[0];
  const others = pc.devices.filter((d) => d.id !== main?.id);
  return (
    <>
      {notice}
      {/* 움직이는 중이거나 사람이 알아야 하는 끝만 적는다. 로그인 · 설치는 그 구독의 줄이 말한다 */}
      {pc.devices.map((d) => {
        const say = d.job && !["login", "status", "install"].includes(d.job.kind || "") ? jobSay(d, d.job) : null;
        return say && say.state !== "done" && (
          <div key={d.id} role="status" className="dlg-wait"><Word {...STOP_WORD[say.state]}>{say.word}</Word><span>{jobName(d.job!)} · {say.more}</span></div>);
      })}
      <div className="route-head"><p className="route-now"><RouteNow pc={pc} order={order} mobile brief /></p></div>
      <div className="trail route" data-glance>
        <section><ol aria-label="요청이 지나는 순서">
          <RouteStop id="glance-pc" onPath={!!lead} mark={<IconDevice className="h-[22px] w-[22px]" />} name={name} rank={main ? "내 PC" : undefined} sub={sub} state={state} word={word}
            meters={others.length > 0 && <p className="route-more-pc"><Dots items={["다른 내 PC", ...others.map((d) => `${d.hostname} ${d.online ? "켜짐" : "꺼짐"}`)]} /></p>} />
          {order.map((p, i) => {
            const r = readProvider(pc, p);
            return <RouteStop key={p} id={`glance-${p}`} lead={p === lead} onPath={!!lead && i < order.indexOf(lead)} mark={<ProviderMark provider={p} size={26} />} name={SUB_NAME[p]} rank={`${i + 1}순위`}
              sub={r.checkFailed && r.loggedIn ? r.lastCheck?.detail : r.loggedIn ? planText(p, r.acct?.plan) || r.acct?.account : undefined} state={r.state} word={r.word}
              meters={r.limits.length > 0 && <LimitMeters limits={r.limits} />} />;
          })}
        </ol></section>
      </div>
      <footer className="route-foot"><p className="part-note">PC 등록과 구독 로그인은 PC 화면의 대시보드에서 합니다.</p></footer>
    </>
  );
}

export default function AiQuickSheet({ onOpenFull }: { onOpenFull: () => void }) {
  const { me, can } = useAuth();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(AI_CONNECTION_EVENT, show);
    return () => window.removeEventListener(AI_CONNECTION_EVENT, show);
  }, []);
  const allowed = can("use_personal_llm");
  return (
    <MobileBottomSheet open={open} onClose={() => setOpen(false)} title="내 AI 연결" kicker={me?.email} fallback="[data-copilot-open]"
      footer={allowed ? <div className="win-f"><button type="button" className="btn-primary" onClick={() => { setOpen(false); onOpenFull(); }}>내 AI 연결 열기</button></div> : undefined}>
      {allowed ? <Glance /> : <Empty art="locked" compact>개인 AI 연결 권한이 없습니다. 팀장에게 요청하세요.</Empty>}
    </MobileBottomSheet>
  );
}
