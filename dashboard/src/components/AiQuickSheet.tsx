// Platform 1.7.0 모바일 상단 헤더 우측 「내 AI 연결」 칩 + 퀵 바텀시트
//  - 칩: AI 글자 + PC 상태 점 (● 온라인 · ○ 오프라인 · ▲ 세션 만료). 누르면 페이지 이동 없이 시트로 상태 · 대기열 확인
//  - 시트: 로그인 이메일 · 연결된 PC 이름과 상태 · 현재 작업 · 개인 구독 허용 여부 (1열 스택)
//  - 모바일에서는 PC 해제 · 새 연결 코드 발급 · 사용 PC 변경을 잠근다(읽기 전용). 상태 조회 API 만 부른다.
import { ProviderMark } from "./ProviderMark";
import { useCallback, useEffect, useState } from "react";
import { ChevronRight } from "lucide-react";
import { IconLock, IconRefresh } from "./icons/AxIcons";
import { api, fmtAgo, SESSION_EXPIRED, type ConnectStatus } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { EXPIRED_KEEP_TEXT, connectView } from "../lib/connectView";
import { useSessionExpired } from "../lib/apiClient";
import { AI_CONNECTION_EVENT } from "../lib/copilotBus";
import MobileBottomSheet from "./MobileBottomSheet";
import { StatusMark } from "./Glyphs";

const JOB: Record<string, string> = {
  pending: "PC 승인 대기", running: "실행 중", decline: "PC에서 거절", withheld: "결과 공유 안 함",
  quota: "GPT 한도 도달", failed: "실행 실패", complete: "답변 도착",
};

export default function AiQuickSheet({ onOpenFull, compact = false, connected = true, mock = false, hideTrigger = false }: {
  onOpenFull: () => void; compact?: boolean; connected?: boolean; mock?: boolean;
  /** 4.19.0: 단추 없이 시트만 둔다. 코파일럿 머리의 「연결 정보」와 더보기가 openAiConnection() 으로 연다 */
  hideTrigger?: boolean;
}) {
  const { me, can } = useAuth();
  const expired = useSessionExpired();
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<ConnectStatus | null>(null);
  const [error, setError] = useState("");
  const allowed = can("use_personal_llm");
  const load = useCallback(() => {
    if (!allowed) return;
    api.connectStatus().then((d) => { setData(d); setError(""); })
      .catch((e: Error) => { setError(e.message || "확인 실패"); }); // 실패해도 이전 PC 목록을 지우지 않는다
  }, [allowed]);
  useEffect(() => { load(); const t = window.setInterval(load, 30000); return () => window.clearInterval(t); }, [load]);
  useEffect(() => { if (open) load(); }, [open, load]);
  useEffect(() => {
    const h = () => setOpen(true);
    window.addEventListener(AI_CONNECTION_EVENT, h);
    return () => window.removeEventListener(AI_CONNECTION_EVENT, h);
  }, []);
  if (!allowed) {
    if (!compact || hideTrigger) return null;
    return (
      <span className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border border-line bg-overlay/[0.04] px-2.5 text-xs text-fg-secondary"
        title="실시간 연결 상태" aria-label={connected ? "실시간 연결됨" : "재연결 중"}>
        <span className="led" data-tone={connected ? "ok" : "warn"} aria-hidden />
        {mock ? "모의" : connected ? "LIVE" : "재연결"}
      </span>
    );
  }
  const view = connectView(data, error === SESSION_EXPIRED ? "" : error, expired || error === SESSION_EXPIRED);
  const dot = view.kind === "online" ? <StatusMark shape="ok" className="text-accent" />
    : view.kind === "expired" || view.kind === "error" ? <StatusMark shape="warn" className="text-warn-icon" />
      : <StatusMark shape="idle" className="text-fg-subtle" />;

  return (
    <>
      {!hideTrigger && <button onClick={() => setOpen(true)} aria-label={`내 AI 연결: ${view.label}`}
        className={compact
          ? "inline-flex min-h-[36px] shrink-0 items-center gap-1.5 rounded-full border border-line-strong bg-overlay/[0.05] px-2.5 text-xs text-fg press active:bg-overlay/[0.1]"
          : "touch flex h-8 shrink-0 items-center gap-1.5 rounded border border-line-strong px-2 text-xs text-fg active:bg-surface-press"}>
        {compact && (
          <span className="led" data-tone={connected ? "ok" : "warn"}
            title={connected ? "실시간 연결됨" : "재연결 중"} />
        )}
        <span className="text-meta font-semibold text-fg">AI</span>{dot}
        {!compact && (
          <span className="max-w-[5.5rem] truncate">{view.kind === "online" || view.kind === "offline" ? view.host : view.kind === "none" ? "PC 없음" : view.kind === "expired" ? "세션 만료" : view.kind === "loading" ? "…" : view.kind === "forbidden" ? "권한 없음" : "확인"}</span>
        )}
        {compact && mock && <span className="text-meta text-warn">모의</span>}
      </button>}
      <MobileBottomSheet open={open} onClose={() => setOpen(false)} title="내 AI 연결" kicker="빠른 확인">
        <div className="divide-y divide-line">
          <div className="px-4 py-3 text-sm">
            <div className="text-xs text-fg-muted">로그인 계정</div>
            <div className="break-all text-fg-strong">{me?.email || "(로컬 접속)"}</div>
          </div>
          {view.kind === "expired" && (
            <div role="alert" className="flex items-center gap-3 bg-danger-tint px-4 py-3 text-sm text-danger">
              <span className="min-w-0 flex-1">{EXPIRED_KEEP_TEXT}</span>
              <button className="btn touch shrink-0 bg-fg-strong text-surface" onClick={() => window.location.reload()}><IconRefresh className="h-4 w-4" />다시 로그인</button>
            </div>
          )}
          {view.kind === "error" && <div className="px-4 py-3 text-sm text-warn">PC 상태를 지금 확인하지 못했습니다. 서버의 PC 연결은 그대로 유지됩니다. <button className="underline" onClick={load}>다시 확인</button></div>}
          {view.kind === "forbidden" && <div className="px-4 py-3 text-sm text-fg-secondary">개인 AI 연결 권한이 없습니다. 팀장에게 요청하세요.</div>}
          {view.kind === "none" && <div className="px-4 py-3 text-sm text-fg-secondary">아직 연결된 PC가 없습니다. PC 연결은 회사 PC의 대시보드에서 진행하세요.</div>}
          {(data?.devices ?? []).map((d) => (
            <div key={d.id} className="space-y-2 px-4 py-3">
              {/* 1열 스택: 상태 + 이름 / 버전·확인 시각 / 현재 작업 */}
              <div className="flex items-center gap-2 text-base">
                <StatusMark shape={d.online ? "ok" : "idle"} className={d.online ? "text-accent" : "text-fg-subtle"} />
                <span className="min-w-0 flex-1 truncate font-semibold text-fg-strong">{d.hostname}</span>
                <span className={`text-sm ${d.online ? "text-accent" : "text-fg-muted"}`}>{d.online ? "온라인" : "오프라인"}</span>
              </div>
              <div className="text-xs text-fg-muted">Connect v{d.version} · 마지막 확인 {fmtAgo(new Date(d.seen * 1000).toISOString())}{data?.route === d.id ? " · AX 작업에 사용 중" : ""}</div>
              <div className="flex min-h-[44px] items-center rounded-md border border-line px-3 text-sm">
                {d.job ? <span className="inline-flex items-center gap-1.5 text-fg"><ProviderMark provider={d.job.provider} size={16} />{d.job.provider === "agy" ? "Gemini" : d.job.provider === "claude" ? "Claude" : "GPT"}{d.job.kind === "install" ? " 설치" : d.job.kind === "login" ? " 로그인" : d.job.kind === "status" ? " 계정 확인" : d.job.check ? " 응답 확인" : ""} · {JOB[d.job.state] ?? d.job.state}</span>
                  : <span className="text-fg-muted">대기열 비어 있음</span>}
              </div>
            </div>
          ))}
          {data && (
            <div className="grid grid-cols-2 divide-x divide-line text-sm">
              <div className="px-4 py-3"><div className="text-xs text-fg-muted">GPT 개인 구독</div><div className={data.codex_allowed ? "text-fg-strong" : "text-fg-subtle"}>{data.codex_allowed ? "사용 허용" : "제한됨"}</div></div>
              <div className="px-4 py-3"><div className="text-xs text-fg-muted">Claude 개인 구독</div><div className={data.claude_allowed ? "text-fg-strong" : "text-fg-subtle"}>{data.claude_allowed ? "사용 허용" : "제한됨"}</div></div>
              <div className="px-4 py-3"><div className="text-xs text-fg-muted">Gemini 개인 구독</div><div className={data.agy_allowed ? "text-fg-strong" : "text-fg-subtle"}>{data.agy_allowed ? "사용 허용" : "제한됨"}</div></div>
            </div>
          )}
          <div className="flex items-start gap-2 px-4 py-3 text-xs text-fg-muted">
            <IconLock className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            PC 연결 변경은 PC 화면에서만 할 수 있습니다.
          </div>
          <button className="touch flex w-full items-center gap-2 px-4 py-3 text-left text-sm text-fg active:bg-surface-press" onClick={() => { setOpen(false); onOpenFull(); }}>
            <span className="flex-1">내 AI 연결 전체 화면</span><ChevronRight className="h-4 w-4 text-fg-muted" />
          </button>
        </div>
      </MobileBottomSheet>
    </>
  );
}
