import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// Platform 1.0.3: 웹폰트 내장 (OFL) — Pretendard 가변 글꼴은 글자 범위별로 나뉜 파일만 필요할 때 받는다
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "@fontsource-variable/jetbrains-mono";
import "@xyflow/react/dist/style.css";
import "./index.css";
import "./styles/light.css"; // 4.12.3 밝은 판 전용 규칙(:root[data-theme="light"] 아래만)
import { LazyMotion, MotionConfig } from "motion/react";
const motionFeatures = () => import("./lib/motionFeatures").then((r) => r.default);
import App from "./App";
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

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* 1.16.0: 운영체제 「동작 줄이기」면 motion 의 이동 · 크기 전환을 끄고 투명도만 남긴다 */}
    <LazyMotion features={motionFeatures} strict>
      <MotionConfig reducedMotion="user">
        <AuthProvider>
          <App />
        </AuthProvider>
      </MotionConfig>
    </LazyMotion>
  </StrictMode>,
);
