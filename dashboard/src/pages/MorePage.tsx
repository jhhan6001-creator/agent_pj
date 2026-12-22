// v0.91/v0.92 모바일 [더보기] 탭 (1.24.0: 긴급·단기업무 · 리서치·근거 DB 추가) — 내 AI 연결(GPT · Gemini 구독 상태) · 글자 크기 · 지식·기준 관리(팀장) · 팀원 뷰 미리보기(팀장) 1열 리스트
import { ChevronRight, Database, History, Lock, Plug, Type, Zap, Settings } from "lucide-react";
import { OpticalDial } from "../components/fx";
import type { Health } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { WorkerStatus, useFontSize, type Route } from "../layouts/AppShell";
import { OnboardingReopen } from "../components/OnboardingCard";
import { AccountHead } from "../components/AccountCard";

export default function MorePage({ go, connected, health }: { go: (r: Route) => void; connected: boolean; health: Health | null }) {
  const { can } = useAuth();
  const [font, setFont] = useFontSize();
  const isLead = can("manage_rules") || can("manage_users_permissions");
  const row = "touch flex w-full items-center gap-3 px-4 py-3 text-left text-base text-fg-strong";
  return (
    <div>
      <h1 className="px-4 pt-4 text-t2 text-fg-strong">더보기</h1>
      {/* 4.28.0: 누르면 접속 중인 사람 · 내 작업 이력 · 다른 계정으로 로그인 */}
      <AccountHead go={go} connected={connected} />
      <div className="divide-y divide-line border-b border-line">
        {/* 1.24.0: 하단 탭에서 빠진 화면은 여기서 들어간다 */}
        <button className={row} onClick={() => go({ page: "urgent" })}>
          <Zap className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">긴급 · 단기업무</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
        </button>
        {can("view_artifacts") && (
          <button className={row} onClick={() => go({ page: "research" })}>
            <Database className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">리서치 · 근거 DB</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
          </button>
        )}
        {can("view_team_pulse") && (
          <button className={row} onClick={() => go({ page: "history" })}>
            <History className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">변경 이력</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
          </button>
        )}
        {can("use_personal_llm") && (
          // 4.19.0: 이름과 상태를 한 행으로. 상태는 작은 줄이고 행 전체가 단추다
          <button className={row} onClick={() => go({ page: "models" })}>
            <Plug className="h-5 w-5 shrink-0 text-fg-muted" aria-hidden />
            <span className="min-w-0 flex-1"><span className="block">내 AI 연결</span><WorkerStatus /></span>
            <ChevronRight className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />
          </button>
        )}
        <button className={row} onClick={() => go({ page: "settings" })}>
          <Settings className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">내 설정 · 회사 메일</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
        </button>
        <div className="flex min-h-[56px] items-center gap-3 px-4" role="group" aria-label="글자 크기">
          <Type className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1 text-base text-fg-strong">글자 크기</span>
          <div className="flex rounded-md border border-line p-0.5">
            <button className={`seg px-4 ${font !== "large" ? "seg-on" : ""}`} onClick={() => setFont("base")}>기본</button>
            <button className={`seg px-4 ${font === "large" ? "seg-on" : ""}`} onClick={() => setFont("large")}>크게</button>
          </div>
        </div>
        {isLead && (
          <button className={row} onClick={() => go({ page: "improve" })}>
            <OpticalDial size={20} className="text-fg-muted" /><span className="flex-1">지식·기준 관리</span>
            <Lock className="h-3.5 w-3.5 text-fg-subtle" /><ChevronRight className="h-4 w-4 text-fg-subtle" />
          </button>
        )}
      </div>
      <div className="px-4 py-4 text-xs leading-relaxed text-fg-muted">
        <div className="mb-2"><OnboardingReopen /></div>
        {health?.mock && <div className="mb-2">모의 LLM으로 실행 중</div>}
        이지템 선행연구팀 AX · 홈 화면에 추가하면 앱처럼 전체 화면으로 열립니다
        (iPhone: Safari 공유 버튼 → 홈 화면에 추가 · Android: Chrome ⋮ → 홈 화면에 추가).
      </div>
    </div>
  );
}
