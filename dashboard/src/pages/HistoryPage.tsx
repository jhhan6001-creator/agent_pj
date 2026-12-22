// 4.28.0 팀 전체 변경 이력 (ADR 048): 누가 무엇을 바꿨는지 과제를 가로질러 보고, 옆에서 지금 누가 무엇을 하는지 함께 본다
import { useState } from "react";
import type { ChangePage } from "../api/client";
import { TeamNowList } from "../components/AccountCard";
import { ChangeFilters, ChangeList, ProjectSelect } from "../components/ChangeHistory";
import { PageHeader } from "../components/ui";
import { useAccount } from "../hooks/useAccount";
import type { Route } from "../layouts/AppShell";
import { useSessionState } from "../lib/viewState";
import { dayOf, dayText } from "../lib/when";

export default function HistoryPage({ by = "", go, tick }: { by?: string; go: (r: Route, replace?: boolean) => void; tick: number }) {
  const me = useAccount();
  const [project, setProject] = useSessionState("rdax.history.project", "");
  const [area, setArea] = useSessionState("rdax.history.area", "");
  const [page, setPage] = useState<ChangePage | null>(null);
  return (
    <div className="space-y-5">
      <PageHeader title="변경 이력" desc={page?.started_at ? `${dayText(dayOf(page.started_at))}부터 바뀐 모든 내용이 남습니다. 고치거나 지울 수 없습니다.` : "누가 무엇을 바꿨는지 모두 남습니다. 고치거나 지울 수 없습니다."} />
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_21rem]">
        <section className="card min-w-0 p-5 max-md:p-4" aria-label="변경 이력">
          <ChangeFilters page={page} actor={by} area={area} onActor={(v) => go({ page: "history", by: v || undefined }, true)} onArea={setArea}>
            <ProjectSelect value={project} onChange={setProject} />
          </ChangeFilters>
          <div className="mt-4 border-t border-line pt-4">
            <ChangeList query={{ project_id: project, actor: by === "me" ? me?.email : by, area }} tick={tick} withProject={!project} onPage={setPage}
              onOpen={(id) => go({ page: "project", id })} />
          </div>
        </section>
        <aside className="card overflow-hidden max-xl:hidden" aria-label="지금 누가">
          <TeamNowList go={go} />
        </aside>
      </div>
    </div>
  );
}
