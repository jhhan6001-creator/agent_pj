// Platform 4.80.0 · 오른쪽 「내 작업」 아래 축소 오피스 (RD-AX 5.0 설계안 v1.2 8.1 · 8.4 · 18.1, 작업 단위 11, ADR 080)
//  · 전체 장면(현황 홈 · 라이브 오피스 화면)은 그대로 두고, 여기에는 지금 움직이는 에이전트 최대 3명과 한 줄 상태만 둔다
//  · 처음은 접힘(18.1). 펼침 여부는 계정에 저장한다(ui-prefs panel_office_open). 접힌 동안에는 이벤트를 읽지도 그리지도 않는다
//  · 얼굴은 라이브 오피스와 같은 캐릭터 그림(AgentFace · 사용자가 고른 색)이다. 새 그림을 만들지 않는다. 움직이지 않는 얼굴만 쓴다
//  · 사람의 업무로 오해하지 않게 「에이전트가 처리 중인 일」이라고 적는다. 전체 장면이 이미 화면에 있으면 같은 장면을 두 번 그리지 않는다
//  · 휴대폰은 얼굴 없이 같은 순서의 상태 목록이다
import { useMemo, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { api } from "../api/client";
import useLoad from "../hooks/useLoad";
import { useUiPrefs } from "../hooks/useUiPrefs";
import { useAiActivity } from "../lib/aiActivity";
import { useLiveExecs } from "../lib/liveExecs";
import { knit } from "../lib/text";
import { AgentFace } from "./AgentMark";
import { Fold } from "./motion";
import { OFFICE_AGENTS, STATE_LABEL, deriveOffice, type AgentLive, type AgentMeta, type OfficeState } from "./office/agents";
import { Word } from "./ui";

const RANK: Record<OfficeState, number> = { working: 0, review: 1, research: 2, error: 3, idle: 9 };
const FACES = 3;

/** 지금 움직이는 에이전트(쉬는 에이전트 제외), 일하는 순서대로 — 순수 함수 */
export function activeAgents(live: Record<string, AgentLive>): { meta: AgentMeta; row: AgentLive }[] {
  return OFFICE_AGENTS.map((meta) => ({ meta, row: live[meta.id] }))
    .filter((x) => x.row && x.row.state !== "idle")
    .sort((a, b) => RANK[a.row.state] - RANK[b.row.state] || (b.row.at || "").localeCompare(a.row.at || ""));
}

/** 접힌 줄의 요약: 「회로 작업 · 기구 작업」. 엔진 활동 표시(사이드바와 같은 값)만 쓰므로 접힌 동안 따로 읽지 않는다 */
export function foldedLine(engine: { agent: string }[]): string {
  const names = Array.from(new Set(engine.map((e) => (e.agent ? `${e.agent} 작업` : "AX 엔진 작업"))));
  return names.slice(0, FACES).join(" · ") + (names.length > FACES ? ` 외 ${names.length - FACES}` : "");
}

export default function MiniOffice({ onOffice, nameOf, sceneShown, mobile }: {
  onOffice: () => void; nameOf: (projectId: string) => string;
  /** 전체 오피스 장면이 지금 화면에 있다(라이브 오피스 화면 · 펼친 홈 오피스) */ sceneShown: boolean; mobile: boolean;
}) {
  const { prefs, ready, save } = useUiPrefs();
  const open = ready && !!prefs.panel_office_open;
  const [failed, setFailed] = useState("");
  const { engine } = useAiActivity();
  const toggle = () => { setFailed(""); save({ ...prefs, panel_office_open: !open }).catch((e) => setFailed(e.message || "저장하지 못했습니다")); };
  const line = foldedLine(engine) || "지금 움직이는 에이전트가 없습니다";
  return (
    <section className="border-t border-line" aria-label="라이브 오피스 축소 보기" data-mini-office>
      <button type="button" className="hover-row flex w-full items-center gap-2 px-4 py-2.5 text-left" onClick={toggle} aria-expanded={open} aria-controls="mini-office">
        {open ? <ChevronDown className="h-4 w-4 shrink-0 text-fg-muted" aria-hidden /> : <ChevronRight className="h-4 w-4 shrink-0 text-fg-muted" aria-hidden />}
        <span className="shrink-0 text-t5 font-semibold text-fg-strong">라이브 오피스</span>
        <span className="min-w-0 flex-1 truncate text-t5 text-fg-muted">{knit(line)}</span>
      </button>
      {failed && <p role="alert" className="px-4 pb-2 text-sm text-danger">펼침 설정을 저장하지 못했습니다 · {failed}</p>}
      <Fold open={open} id="mini-office" lazy>
        <MiniBody onOffice={onOffice} nameOf={nameOf} sceneShown={sceneShown} mobile={mobile} />
      </Fold>
    </section>
  );
}

function MiniBody({ onOffice, nameOf, sceneShown, mobile }: { onOffice: () => void; nameOf: (id: string) => string; sceneShown: boolean; mobile: boolean }) {
  const { data: seed, lost, load } = useLoad(() => api.recentEvents(80));
  const live = useLiveExecs(true);
  const [list, setList] = useState(mobile);
  const rows = useMemo(() => activeAgents(deriveOffice([...(seed ?? []), ...live])), [seed, live]);
  const { prefs } = useUiPrefs();
  const who = (m: AgentMeta) => prefs.agents[m.id]?.nickname || m.label;
  const shown = list ? rows : rows.slice(0, FACES);
  return (
    <div className="space-y-2 px-4 pb-3">
      {sceneShown ? (
        <p className="text-sm text-fg-muted">전체 오피스가 지금 화면에 열려 있어 여기에는 따로 그리지 않습니다.</p>
      ) : (
        <>
          <p className="text-sm text-fg-muted">에이전트가 처리 중인 일입니다. 팀원이 직접 하는 일은 아닙니다.</p>
          {lost && !seed && <p role="alert" className="text-sm text-warn">지난 움직임을 불러오지 못했습니다 · <button type="button" className="underline" onClick={() => void load()}>다시 읽기</button></p>}
          {rows.length === 0 ? <p className="text-sm text-fg-muted">지금은 모두 쉬는 중입니다.</p> : (
            <ul className={list ? "divide-y divide-line" : "space-y-1.5"} aria-live="polite">
              {shown.map(({ meta, row }) => (
                <li key={meta.id} className="flex items-center gap-2.5 py-1">
                  {!list && !mobile && <AgentFace agent={meta.id} size={40} running={row.state !== "error"} />}
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5 text-t5">
                      <span className="font-semibold text-fg-strong">{who(meta)}</span>
                      <Word tone={row.state === "error" ? "danger" : "run"} shape={row.state === "error" ? "stop" : "run"}>{STATE_LABEL[row.state]}</Word>
                    </span>
                    <span className="block truncate text-t5 text-fg-muted">{knit([row.projectId && nameOf(row.projectId), row.message].filter(Boolean).join(" · ") || "단계 진행 중")}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <div className="flex items-center gap-2">
        {!sceneShown && rows.length > 0 && !mobile && (
          <button type="button" className="btn-quiet" onClick={() => setList((v) => !v)}>{list ? "얼굴로 보기" : rows.length > FACES ? `목록으로 · ${rows.length}명` : "목록으로"}</button>
        )}
        <button type="button" className="btn-quiet ml-auto" onClick={onOffice}>전체 오피스</button>
      </div>
    </div>
  );
}
