// v0.91/v0.92 모바일 [더보기] 탭 (1.24.0: 긴급·단기업무 · 리서치·근거 DB 추가) — 내 계정 · 변경 이력 · 내 AI 연결(GPT · Gemini 구독 상태) · 글자 크기 · 지식·기준 관리(팀장) 1열 리스트
// 4.47.0: 진동 켜기 · 끄기(진동이 되는 기기만) · 홈 화면 설치 카드(설치되면 숨김)
import { ChevronRight, Type, Vibrate } from "lucide-react";
import { IconConnect, IconDigest, IconHistory, IconLock, IconResearch, IconSettings, IconTeam, IconUrgent } from "../components/icons/AxIcons";
import { canLeadDesk } from "../api/lead";
import { OpticalDial } from "../components/fx";
import type { Health } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { WorkerStatus, useFontSize, type Route } from "../layouts/AppShell";
import { SegChoice } from "../components/SegTabs";
import { AccountHead } from "../components/AccountCard";
import { hapticsSupported, useHapticsPref } from "../lib/haptics";
import { useInstall } from "../lib/install";
import { useRollout } from "../lib/rollout";
import { IconDownload } from "../components/icons/AxIcons";

/** 홈 화면에 추가 안내. Android 는 설치 제안 단추, iPhone 은 공유 단추 순서, 그 밖은 브라우저 메뉴 */
function InstallCard() {
  const { state, install } = useInstall();
  if (state === "installed") return null;
  return (
    <section className="m-4 rounded-2xl border border-line bg-surface p-4" aria-labelledby="install-h" data-install={state}>
      <div className="flex items-start gap-3">
        <IconDownload className="mt-0.5 h-5 w-5 shrink-0 text-accent-icon" aria-hidden />
        <div className="min-w-0 flex-1">
          <h2 id="install-h" className="text-t4 font-semibold text-fg-strong">홈 화면에 추가</h2>
          <p className="mt-0.5 break-keep text-t4-sub text-fg-muted">앱처럼 전체 화면으로 열리고, 주소창 없이 바로 들어옵니다.</p>
          {state === "ios" && (
            <ol className="mt-2 list-decimal space-y-0.5 pl-5 text-t4-sub text-fg-secondary">
              <li>Safari 아래쪽 공유 단추를 누릅니다.</li>
              <li>「홈 화면에 추가」를 누릅니다.</li>
            </ol>
          )}
          {state === "manual" && <p className="mt-2 break-keep text-t4-sub text-fg-secondary">Chrome 메뉴(⋮)에서 「홈 화면에 추가」 또는 「앱 설치」를 누르세요.</p>}
          {state === "prompt" && <button type="button" className="btn-primary mt-3" onClick={() => void install()}>홈 화면에 추가</button>}
        </div>
      </div>
    </section>
  );
}

export default function MorePage({ go, connected, health }: { go: (r: Route) => void; connected: boolean; health: Health | null }) {
  const { me, can } = useAuth();
  const rollout = useRollout();
  const [font, setFont] = useFontSize();
  const [buzz, setBuzz] = useHapticsPref();
  const isLead = can("manage_rules") || can("manage_users_permissions");
  const row = "touch flex w-full items-center gap-3 px-4 py-3 text-left text-sm text-fg-strong";
  return (
    <div>
      <h1 className="sr-only">더보기</h1>
      {/* 4.29.0: 누르면 접속 중인 사람 · 내 작업 이력 · 다른 계정으로 로그인 */}
      <AccountHead go={go} connected={connected} />
      <div className="divide-y divide-line border-b border-line">
        {/* 1.24.0: 하단 탭에서 빠진 화면은 여기서 들어간다 */}
        <button className={row} onClick={() => go({ page: "urgent" })}>
          <IconUrgent className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">긴급 · 단기업무</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
        </button>
        {can("view_artifacts") && (
          <button className={row} onClick={() => go({ page: "research" })}>
            <IconResearch className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">리서치 · 근거 DB</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
          </button>
        )}
        {can("view_team_pulse") && (
          <button className={row} onClick={() => go({ page: "history" })}>
            <IconHistory className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">변경 이력</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
          </button>
        )}
        {!rollout.classic && ( // 4.91.0: 이전 화면이면 숨긴다. 5.0 대화는 안내 띠의 「5.0 대화 열기」로 연다
          <button className={row} onClick={() => go({ page: "rooms" })}>
            <IconDigest className="h-5 w-5 shrink-0 text-fg-muted" aria-hidden /><span className="flex-1">나의 워크스페이스</span><ChevronRight className="h-4 w-4 text-fg-subtle" aria-hidden />
          </button>
        )}
        {canLeadDesk(me, can) && !rollout.classic && (
          <button className={row} onClick={() => go({ page: "lead" })}>
            <IconTeam className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">팀 운영</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
          </button>
        )}
        {can("use_personal_llm") && (
          // 4.19.0: 이름과 상태를 한 행으로. 상태는 작은 줄이고 행 전체가 단추다
          <button className={row} onClick={() => go({ page: "models" })}>
            <IconConnect className="h-5 w-5 shrink-0 text-fg-muted" aria-hidden />
            <span className="min-w-0 flex-1"><span className="block">내 AI 연결</span><WorkerStatus /></span>
            <ChevronRight className="h-4 w-4 shrink-0 text-fg-subtle" aria-hidden />
          </button>
        )}
        <button className={row} onClick={() => go({ page: "settings" })}>
          <IconSettings className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1">내 설정 · 회사 메일</span><ChevronRight className="h-4 w-4 text-fg-subtle" />
        </button>
        <div className="flex min-h-[56px] items-center gap-3 px-4">
          <Type className="h-5 w-5 shrink-0 text-fg-muted" /><span className="flex-1 text-sm text-fg-strong">글자 크기</span>
          <SegChoice label="글자 크기" value={font === "large" ? "large" : "base"} onChange={setFont} items={[{ id: "base", label: "기본" }, { id: "large", label: "크게" }]} />
        </div>
        {hapticsSupported() && (
          <div className="flex min-h-[56px] items-center gap-3 px-4">
            <Vibrate className="h-5 w-5 shrink-0 text-fg-muted" aria-hidden /><span className="flex-1 text-sm text-fg-strong">진동</span>
            <SegChoice label="진동" value={buzz ? "on" : "off"} onChange={(v) => setBuzz(v === "on")} items={[{ id: "on", label: "켬" }, { id: "off", label: "끔" }]} />
          </div>
        )}
        {isLead && (
          <button className={row} onClick={() => go({ page: "improve" })}>
            <OpticalDial size={20} className="text-fg-muted" /><span className="flex-1">지식·기준 관리</span>
            <IconLock className="h-3.5 w-3.5 text-fg-subtle" /><ChevronRight className="h-4 w-4 text-fg-subtle" />
          </button>
        )}
      </div>
      <InstallCard />
      {health?.mock && <div className="px-4 py-4 text-xs leading-relaxed text-fg-muted">모의 LLM으로 실행 중</div>}
    </div>
  );
}
