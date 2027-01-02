// Platform 1.6.1 · 첫 로그인 안내. 처음 들어온 사람에게 시작하는 길 세 가지를 보여 준다.
// [다시 보지 않기]를 누르면 이 브라우저에서는 다시 나오지 않는다(localStorage). 더보기 · 현황 홈 하단에서 다시 열 수 있다.
//  4.30.0 (ADR 050): 셋은 차례가 아니라 고르는 길이라 번호를 떼고, 다른 목록과 같은 줄(그림 | 제목과 설명 | 할 일)로 놓았다
import { useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { KindMark } from "./AgentMark";
import { perAccount } from "../lib/accountScope";
import { IconComment, IconConnect, IconIdea, type AxIconType } from "./icons/AxIcons";

// 4.77.0 (ADR 078 · 5.0 U01): 닫은 표시는 계정마다 둔다. 같은 PC 에 처음 온 사람은 안내를 본다. 예전 열쇠는 읽기만 한다
const LEGACY = "rdax.onboarding.v1";
const key = () => perAccount(LEGACY);
export const onboardingDismissed = () => { try { return localStorage.getItem(key()) === "done" || localStorage.getItem(LEGACY) === "done"; } catch { return false; } };
export const resetOnboarding = () => { try { localStorage.removeItem(key()); localStorage.removeItem(LEGACY); } catch { /* ignore */ } };

export default function OnboardingCard({ onNewIdea, collapsed = false }: { onNewIdea?: () => void; /** 4.19.0: 한 줄로 접어 둔다(진행 중 과제가 있는 사람) */ collapsed?: boolean }) {
  const [hidden, setHidden] = useState(onboardingDismissed);
  const [folded, setFolded] = useState(collapsed);
  const title = useRef<HTMLHeadingElement>(null);
  const unfold = () => { flushSync(() => setFolded(false)); title.current?.focus({ preventScroll: true }); }; // 누른 단추는 사라진다. 펼친 것의 제목에서 읽기 시작한다
  if (hidden) return null;
  if (folded) {
    return (
      <p className="start-fold">처음이라면 아이디어방 · Slack · 내 AI 연결 중 하나로 시작하세요.
        <button type="button" className="btn-quiet" aria-expanded={false} onClick={unfold}>빠른 시작 펼치기</button></p>
    );
  }
  const close = () => { try { localStorage.setItem(key(), "done"); } catch { /* ignore */ } setHidden(true); };
  const ways: { icon: AxIconType; title: string; body: string; act?: ReactNode }[] = [
    { icon: IconIdea, title: "아이디어방 열기", body: "떠오른 과제를 한 줄로 적으면 방이 열립니다. 대화로 다듬어 개요서가 정리되면 정식 과제로 등록합니다.",
      act: onNewIdea && <button type="button" className="btn-ghost" onClick={onNewIdea}>새 아이디어방</button> },
    { icon: IconComment, title: "Slack에서 지시하기", body: "과제 채널에서 봇을 멘션해 지시하면 리서치와 문서가 만들어지고, 진행 상황은 이 화면에 그대로 보입니다." },
    { icon: IconConnect, title: "내 AI 연결하기", body: "쓰고 있는 개인 구독이 있으면 이 PC를 일회용 코드로 등록해 내 AI로도 작업할 수 있습니다.",
      act: <a className="btn-ghost" href="#models">내 AI 연결</a> },
  ];
  return (
    <section className="panel overflow-hidden" aria-labelledby="onboarding-title">
      <header className="sec-h"><h2 id="onboarding-title" ref={title} tabIndex={-1}>빠른 시작</h2><span className="sec-n">처음이라면 이 중 하나로 시작하세요</span>
        <div className="sec-acts"><button type="button" className="btn-quiet" onClick={close}>다시 보지 않기</button></div></header>
      <ul className="duty" data-plate>
        {ways.map((w) => (
          <li key={w.title} className="duty-row">
            <KindMark icon={w.icon} size={36} />
            <div className="duty-t">{w.title}<span className="duty-m">{w.body}</span></div>
            {w.act && <span className="duty-end">{w.act}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** 첫 안내를 닫은 뒤 다시 열 수 있는 작은 단추 */
export function OnboardingReopen() {
  if (!onboardingDismissed()) return null;
  return <button type="button" className="btn-quiet" onClick={() => { resetOnboarding(); location.reload(); }}>빠른 시작 다시 보기</button>;
}
