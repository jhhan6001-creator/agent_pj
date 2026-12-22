// Platform 1.6.1 · 첫 로그인 안내 카드 — 처음 들어온 사람에게 "다음에 할 일" 세 가지를 그림과 함께 보여 준다.
// [다시 보지 않기]를 누르면 이 브라우저에서는 다시 나오지 않는다(localStorage). 더보기·현황 홈 하단에서 다시 열 수 있다.
import { useState } from "react";
import { X } from "lucide-react";

const KEY = "rdax.onboarding.v1";
export const onboardingDismissed = () => { try { return localStorage.getItem(KEY) === "done"; } catch { return false; } };
export const resetOnboarding = () => { try { localStorage.removeItem(KEY); } catch { /* ignore */ } };

export default function OnboardingCard({ onNewIdea, compact = false, collapsed = false }: { onNewIdea?: () => void; compact?: boolean; /** 4.19.0: 한 줄로 접어 둔다(진행 중 과제가 있는 사람) */ collapsed?: boolean }) {
  const [hidden, setHidden] = useState(onboardingDismissed);
  const [folded, setFolded] = useState(collapsed);
  if (hidden) return null;
  if (folded) {
    return (
      <section className="flex min-h-[44px] flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-line px-4 py-1.5 text-sm text-fg-muted" aria-label="첫 사용 안내">
        <span>첫 사용 안내 · 아이디어방 / Slack / 내 AI 연결</span>
        <button type="button" className="btn-ghost ml-auto" aria-expanded={false} onClick={() => setFolded(false)}>펼치기</button>
      </section>
    );
  }
  const close = () => { try { localStorage.setItem(KEY, "done"); } catch { /* ignore */ } setHidden(true); };
  const steps = [
    { title: "1. 아이디어방 열기",
      body: "떠오른 과제를 한 줄로 적으면 아이디어방이 열립니다. 대화로 다듬은 뒤 개요서가 정리되면 정식 과제로 발의합니다.",
      action: onNewIdea && <button className="btn-ghost" onClick={onNewIdea}>새 아이디어방</button> },
    { title: "2. Slack에서 지시하기",
      body: "과제 채널에서 봇을 멘션해 지시하면 리서치와 문서가 만들어지고, 진행 상황은 이 화면에 그대로 보입니다." },
    { title: "3. 내 AI 연결하기 (선택)",
      body: "개인 AI를 쓰려면 내 AI 연결에서 Connect를 설치하고 일회용 코드로 이 PC를 등록합니다.",
      action: <a className="btn-ghost" href="#models">내 AI 연결 열기</a> },
  ];
  return (
    <section className="rise panel overflow-hidden" aria-labelledby="onboarding-title">
      <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3">
        <span id="onboarding-title" className="text-t3 font-bold text-fg-strong">빠른 시작</span>
        <span className="text-t5 text-fg-muted">3단계로 선행연구팀 AX를 바로 씁니다</span>
        <button className="btn-ghost ml-auto h-8 px-3 text-xs" onClick={close} aria-label="첫 사용 안내 닫고 다시 보지 않기">
          <X className="h-3.5 w-3.5" />다시 보지 않기
        </button>
      </div>
      <ol className={`divide-line ${compact ? "divide-y" : "grid md:grid-cols-3 md:divide-x md:divide-y-0"}`}>
        {steps.map((s) => (
          <li key={s.title} className="flex flex-col gap-2 px-4 py-4">
            <div className="flex items-center gap-2">
              <h3 className="text-t4 font-semibold text-fg-strong">{s.title}</h3>
              {s.action && <div className="ml-auto shrink-0">{s.action}</div>}
            </div>
            <p className="text-t4-sub leading-relaxed text-fg-muted">{s.body}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** 첫 안내를 닫은 뒤 다시 열 수 있는 작은 링크 */
export function OnboardingReopen() {
  if (!onboardingDismissed()) return null;
  return (
    <button className="text-xs text-fg-muted underline-offset-4 hover:text-fg hover:underline"
      onClick={() => { resetOnboarding(); location.reload(); }}>첫 사용 안내 다시 보기</button>
  );
}

