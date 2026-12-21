// Platform 3.5.0 · 내 설정: 업무 도중이 아니라 미리 해 두는 개인 설정을 한곳에 모은다.
//   회사 메일(이카운트) 계정 연결 · 서명 · 주소록을 먼저 맞춰 두면, 메일 초안 창에서는 쓰기만 하면 된다.
//   개인 AI 구독(ChatGPT · Claude) 연결은 「내 AI 연결」 화면 그대로 두고 여기서 바로 갈 수 있게 한다.
import { useEffect, useState } from "react";
import { ArrowRight, Mail, Plug, Type } from "lucide-react";
import { SubNav } from "../components/SubNav";
import { PageHeader } from "../components/ui";
import MailPersonalSettings from "../components/MailPersonalSettings";
import { useAuth } from "../context/AuthContext";
import { useFontSize } from "../layouts/AppShell";
import { useTheme } from "../lib/theme";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
// 주소창 해시는 화면 이동에 쓰이므로 목차는 해시 대신 스크롤로 옮긴다.
const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });

export default function MySettingsPage({ toast, goModels }: { toast: Toast; goModels: () => void }) {
  const { can, me } = useAuth();
  const [font, setFont] = useFontSize();
  const [theme, setTheme] = useTheme();
  // 4.12.3 (계획안 11.3 단계 7): 밝은 화면 시험 스위치는 팀장에게만 보인다(AdminConsole 팀장 전용 탭과 같은 조건)
  const canTryTheme = me?.role === "lead";
  // 4.15.0 10.9: 목차는 데스크톱 왼쪽 SubNav(현재 구역 aria-current, 스크롤 위치로 갱신), 모바일은 칩 줄
  const [here, setHere] = useState<"mail" | "view">("mail");
  useEffect(() => {
    const els = ["settings-mail", "settings-view"].map((id) => document.getElementById(id)).filter(Boolean) as HTMLElement[];
    if (!els.length || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((ents) => {
      const top = ents.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (top) setHere(top.target.id === "settings-view" ? "view" : "mail");
    }, { rootMargin: "-20% 0px -60% 0px" });
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);
  const navItems = [
    { id: "mail" as const, label: "회사 메일", icon: <Mail className="h-4 w-4" /> },
    { id: "view" as const, label: "화면", icon: <Type className="h-4 w-4" /> },
    ...(can("use_personal_llm") ? [{ id: "models" as const, label: "내 AI 연결", icon: <Plug className="h-4 w-4" /> }] : []),
  ];
  return (
    <div className="min-h-app">
      <PageHeader padded title="내 설정"
        desc="회사 메일 계정 · 서명 · 주소록을 미리 연결해 두면 메일이 필요한 순간에 바로 초안을 쓰고 보낼 수 있습니다." />
      <div className="mx-auto flex max-w-6xl gap-6 p-6 max-md:p-3">
        <div className="sticky top-4 hidden self-start lg:block">
          <SubNav label="내 설정 목차" value={here} onChange={(v) => (v === "models" ? goModels() : jump(`settings-${v}`))} items={navItems} />
        </div>
        <div className="min-w-0 flex-1 space-y-5">
        <nav aria-label="내 설정 목차" className="flex flex-wrap gap-2 text-sm lg:hidden">
          <button type="button" onClick={() => jump("settings-mail")} className="chip border border-line text-fg-secondary hover:text-fg-strong"><Mail className="h-3.5 w-3.5" />회사 메일</button>
          <button type="button" onClick={() => jump("settings-view")} className="chip border border-line text-fg-secondary hover:text-fg-strong"><Type className="h-3.5 w-3.5" />화면</button>
          {can("use_personal_llm") && (
            <button type="button" onClick={goModels} className="chip border border-line text-fg-secondary hover:text-fg-strong">
              <Plug className="h-3.5 w-3.5" />내 AI 연결 (ChatGPT · Claude)<ArrowRight className="h-3.5 w-3.5" /></button>
          )}
        </nav>
        <section id="settings-mail" aria-label="회사 메일" className="scroll-mt-20">
          <MailPersonalSettings toast={toast} />
        </section>
        <section id="settings-view" aria-label="화면" className="card scroll-mt-20 p-5">
          <h2 className="mb-3 text-base font-semibold text-fg-strong">화면</h2>
          <div className="flex items-center gap-3" role="group" aria-label="글자 크기">
            <span className="flex-1 text-sm text-fg-secondary">글자 크기</span>
            <div className="flex rounded-md border border-line p-0.5">
              <button className={`seg px-4 ${font !== "large" ? "seg-on" : ""}`} onClick={() => setFont("base")}>기본</button>
              <button className={`seg px-4 ${font === "large" ? "seg-on" : ""}`} onClick={() => setFont("large")}>크게</button>
            </div>
          </div>
          {canTryTheme && (
            <div className="mt-4 border-t border-line pt-4" data-theme-switch>
              <div className="flex items-center gap-3" role="group" aria-label="화면 테마(시험)">
                <span className="flex-1 text-sm text-fg-secondary">화면 테마(시험)</span>
                <div className="flex rounded-md border border-line p-0.5">
                  <button className={`seg px-4 ${theme !== "light" ? "seg-on" : ""}`} aria-pressed={theme !== "light"} onClick={() => setTheme("dark")}>어둡게</button>
                  <button className={`seg px-4 ${theme === "light" ? "seg-on" : ""}`} aria-pressed={theme === "light"} onClick={() => setTheme("light")}>밝게</button>
                </div>
              </div>
              <p className="mt-2 text-sm text-fg-muted">밝은 화면은 다듬는 중입니다. 이상한 곳을 보면 알려 주세요.</p>
            </div>
          )}
        </section>
        </div>
      </div>
    </div>
  );
}
