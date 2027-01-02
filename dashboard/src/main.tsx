import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// Platform 1.0.3: 웹폰트 내장 (OFL) — Pretendard 가변 글꼴은 글자 범위별로 나뉜 파일만 필요할 때 받는다
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "@fontsource-variable/jetbrains-mono";
import "./index.css";
import "./styles/light.css"; // 4.12.3 밝은 판 전용 규칙(:root[data-theme="light"] 아래만)
import "./styles/tactile.css"; // 4.17.0 Tactile 에셋: 질감 · 9-Slice · 3D 아이콘 · 로그인 그림(ADR 042)
import "./styles/optical-motion.css"; // 4.18.0 광학 조리개 엠블럼 · 물리 키캡 챔퍼 · 60fps 광학 모션
import "./styles/glass-aluminum.css"; // 4.21.0 브러시드 알루미늄 · 붕규산 유리 명판 · 동작 Bar · StyleSeed 일관성
import "./styles/instruments.css"; // 4.30.0 계기: 과제 광학 레일 · 팀 현황 단계 띠 · 산출물 색인(ADR 050)
import "./styles/motion-hover.css";
import "./styles/copilot-alive.css"; // 4.51.0 살아 있는 AX 코파일럿(ADR 058) // 4.51.0 마우스가 지나갈 때의 반응(ADR 058)
import "./styles/reward.css"; // 4.55.0 일이 끝나는 순간의 짧은 보상
import "./styles/office-sprite.css"; // 4.58.0 라이브 오피스 캐릭터 동작 띠(ADR 060)
import "./styles/baseline.css"; // Engine 4.14.0 과제 기준(ADR 064)
import "./styles/lab.css"; // Engine 4.16.0 시험 대조(ADR 068)
import "./styles/weekly-collect.css"; // Engine 4.18.0 주간보고 취합(ADR 071)
import "./styles/fw-make.css"; // Engine 4.20.0 펌웨어 만들기(ADR 073)
import "./styles/parts-ledger.css"; // Platform 4.76.0 부품 대장 · 회로 사례(ADR 077)
import "./styles/assistant.css"; // Platform 4.71.0 개인 비서 일정(ADR 072)
import "./styles/memory.css"; // Platform 4.85.0 코파일럿에게 가르친 기억(ADR 085)
import "./styles/planar.css"; // Platform 4.92.0 평면 검토(5.0 단위 13, ADR 094)
import "./styles/solid.css"; // Platform 4.97.0 정밀 검사(5.0 단위 17, ADR 099)
import "./styles/ai-observe.css";
import "./styles/purchase.css"; // Engine 4.22.0 구매 품의(ADR 076)
import "./styles/rooms.css"; // Platform 4.83.0 나의 워크스페이스 개인방(ADR 083)
import "./styles/proposals.css"; // Platform 4.91.0 검토할 제안 · 결과 회신(ADR 093)
import "./styles/home-cal.css"; // 4.69.0 첫 화면 일정 · 축약 달력(ADR 070) // Engine 4.17.0 AI 관측(ADR 069)
import "./styles/ai-fx.css"; // 4.59.0 AI 동작 이펙트(ADR 061)
import "./styles/motion-response.css"; // 4.30.0 광점 하나: 아이콘 · 단추 · 자리 바꿈 반응(ADR 050). 늘 맨 뒤
import App from "./App";
import PageBoundary from "./components/PageBoundary";
import { keepFocus } from "./lib/keepFocus";
import "./lib/install"; // 4.47.0: Android 설치 제안을 앱이 뜨자마자 받아 둔다(더보기의 설치 카드가 쓴다)
import { AuthProvider } from "./context/AuthContext";

// v0.85: 글자 크기 [기본 15px | 크게 17px] — 첫 화면부터 적용 (깜빡임 방지)
try { if (localStorage.getItem("rdax.fontSize") === "large") document.documentElement.dataset.font = "large"; } catch { /* ignore */ }

// Platform 1.0.3: 첫 로딩 로고 드로잉(#37)은 index.html 에 있다. 앱이 붙으면 짧게 사라진다
//   드로잉(0.6초)+채움이 끝나기 전에 앱이 먼저 준비되면 그때까지만 기다린다 (모션 줄이기 설정이면 바로)
{
  const boot = document.getElementById("boot");
  const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const wait = reduce ? 0 : Math.max(0, 820 - performance.now());
  if (boot) window.setTimeout(() => {
    boot.classList.add("boot-out");
    window.setTimeout(() => boot.remove(), 320);
  }, wait);
}

// Platform 1.6.1 (R3): 말줄임(…)으로 잘린 글자는 마우스를 올리거나 키보드로 초점을 주면 전체 문장을 보여 준다.
//   .truncate 를 쓰는 모든 곳에 한 번에 적용된다. 이미 title 이 있으면 건드리지 않는다
const showFullText = (e: Event) => {
  const el = (e.target as HTMLElement | null)?.closest?.(".truncate") as HTMLElement | null;
  if (!el || el.hasAttribute("title")) return;
  if (el.scrollWidth > el.clientWidth + 1) el.title = (el.textContent ?? "").trim();
};
document.addEventListener("mouseover", showFullText, { passive: true });
document.addEventListener("focusin", showFullText);
keepFocus();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <PageBoundary page="app" whole>
      <AuthProvider>
        <App />
      </AuthProvider>
    </PageBoundary>
  </StrictMode>,
);
