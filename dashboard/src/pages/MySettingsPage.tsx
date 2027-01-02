// Platform 3.5.0 · 내 설정: 업무 도중이 아니라 미리 해 두는 개인 설정을 한곳에 모은다.
//   회사 메일(이카운트) 계정 연결 · 서명 · 주소록을 먼저 맞춰 두면, 메일 초안 창에서는 쓰기만 하면 된다.
//   4.29.0: 맨 위에 「내 계정」 — 지금 어느 계정으로 들어와 있는지 · 역할 · 팀원 등록 여부 (ADR 049)
//   개인 AI 구독(ChatGPT · Claude) 연결은 「내 AI 연결」 화면 그대로 두고 여기서 바로 갈 수 있게 한다.
import { useEffect, useState } from "react";
import { SegChoice } from "../components/SegTabs";
import { UiGenerationSetting } from "../components/RolloutNotice";
import { SubNav } from "../components/SubNav";
import MyLeadEvidenceCard from "../components/MyLeadEvidenceCard";
import { Card, PageHeader } from "../components/ui";
import MailPersonalSettings from "../components/MailPersonalSettings";
import HistoryLearningSettings from "../components/HistoryLearningSettings";
import MemorySettings from "../components/MemorySettings";
import { useAuth } from "../context/AuthContext";
import { useDeskLayout } from "../lib/deskLayout";
import { useFontSize, type Route } from "../layouts/AppShell";
import { AccountPanel } from "../components/AccountCard";

type Toast = (t: string, tone?: "info" | "ok" | "err") => void;
// 주소창 해시는 화면 이동에 쓰이므로 목차는 해시 대신 스크롤로 옮긴다.
const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });

export default function MySettingsPage({ toast, go }: { toast: Toast; go: (r: Route) => void }) {
  const goModels = () => go({ page: "models" });
  const { can } = useAuth();
  const [layout, setLayout] = useDeskLayout();
  const [font, setFont] = useFontSize();
  // 4.16.0 밝은 화면 전환: 시험용 테마 스위치는 지웠다(결정 1 권장안 A). 어두운 판은 주소 뒤 ?theme=dark 로만 연다
  // 4.15.0 10.9: 목차는 데스크톱 왼쪽 SubNav(현재 구역 aria-current, 스크롤 위치로 갱신). 4.30.0: 휴대폰은 구역이 이어져 있어 목차를 두지 않는다
  const [here, setHere] = useState<"account" | "memory" | "mail" | "view">("account");
  useEffect(() => {
    const els = ["settings-account", "settings-memory", "settings-mail", "settings-view"].map((id) => document.getElementById(id)).filter(Boolean) as HTMLElement[];
    if (!els.length || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((ents) => {
      const top = ents.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (top) setHere(top.target.id.replace("settings-", "") as "account" | "memory" | "mail" | "view");
    }, { rootMargin: "-20% 0px -60% 0px" });
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);
  const navItems = [
    { id: "account" as const, label: "내 계정" },
    { id: "memory" as const, label: "내 기억" },
    { id: "mail" as const, label: "회사 메일" },
    { id: "view" as const, label: "화면" },
    ...(can("use_personal_llm") ? [{ id: "models" as const, label: "내 AI 연결" }] : []),
  ];
  return (
    <div className="space-y-5">
      <PageHeader title="내 설정"
        desc="지금 로그인한 계정, 코파일럿이 기억하는 것, 회사 메일(서명 · 주소록), 화면 보기 방식을 한곳에서 맞춥니다." />
      <div className="with-subnav">
        <div className="subnav-index">
          <SubNav label="내 설정 목차" value={here} onChange={(v) => (v === "models" ? goModels() : jump(`settings-${v}`))} items={navItems} />
        </div>
        <div className="min-w-0 flex-1 space-y-5">
        <section id="settings-account" aria-label="내 계정" className="scroll-mt-20">
          <Card title="내 계정"><div className="p-5 max-md:px-4"><AccountPanel go={go} /></div></Card>
        </section>
        <section id="settings-memory" data-hl="settings-memory" aria-label="내 기억" className="scroll-mt-20">
          <MemorySettings toast={toast} />
        </section>
        <section id="settings-history" aria-label="이력으로 배우기" className="scroll-mt-20">
          <HistoryLearningSettings toast={toast} />
        </section>
        <section id="settings-mail" aria-label="회사 메일" className="scroll-mt-20">
          <MailPersonalSettings toast={toast} />
        </section>
        {/* 4.87.0 (5.0 단위 12): 팀장 화면에 나에게 연결된 공식 근거 · 정정 요청 · 받은 지원 */}
        <section id="settings-evidence" aria-label="팀장 화면에 보이는 내 근거" className="scroll-mt-20">
          <MyLeadEvidenceCard toast={toast} />
        </section>
        <section id="settings-view" aria-label="화면" className="scroll-mt-20">
          <Card title="화면">
          <div className="set-row">
            <span>글자 크기</span>
            <SegChoice label="글자 크기" value={font === "large" ? "large" : "base"} onChange={setFont} items={[{ id: "base", label: "기본" }, { id: "large", label: "크게" }]} />
          </div>
          {/* 4.19.0: 새 첫 화면 배치를 써 보고, 맞지 않으면 기존 배치로 돌아간다 */}
          <div className="set-row">
            <span>내 업무 데스크 배치<small>새 배치는 할 일을 맨 위에 둡니다. 이 브라우저에만 적용됩니다.</small></span>
            <SegChoice label="내 업무 데스크 배치" value={layout} onChange={setLayout} items={[{ id: "next", label: "새 배치" }, { id: "classic", label: "기존 배치" }]} />
          </div>
          {/* 4.93.0 (5.0 단위 14, ADR 095): 이전 화면으로 돌아가기. 계정에 저장되고 자료는 그대로다 */}
          <UiGenerationSetting toast={toast} />
          </Card>
        </section>
        </div>
      </div>
    </div>
  );
}
