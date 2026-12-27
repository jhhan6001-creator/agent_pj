// Platform 4.30.0 「과제 눈금」 (ADR 050): 눈금 하나가 정식 과제 하나다. 상태별 홈 위에 과제 수만큼 서고, 색이 켜진 눈금만 살피면 된다.
//  - 눈금에 손을 대면 그 과제의 이름 · 상태 · 갱신이 위 한 줄에 나오고(높이는 그대로), 누르면 과제가 열린다.
//  - 상태 이름은 단추다: 누르면 아래 표가 그 상태로 걸러지고, 다시 누르면 풀린다(키보드 · 터치 동일). 같은 내용의 표가 바로 아래에 있다.
//  - 눈금 수와 표의 행 수는 같은 함수(projectStatus)로 센다. 0건은 홈만 남기고, 아직 못 불러온 상태는 숫자를 비운다.
// (이력) 1.14.0 가로 막대 → 1.15.0 고른 상태 표시 · 막대 두께 14px
import { Check } from "lucide-react";
import { fmtAgo, type Project } from "../api/client";
import { useProbe } from "../hooks/useProbe";
import { projectStatus, statusMeta, type countByStatus, type ProjStatus } from "../lib/homeSignals";
import { StatusMark } from "./Glyphs";
import { Word } from "./ui";

const NEEDS_LOOK: ProjStatus[] = ["gate", "stopped", "review"];

export default function StatusBreakdown({ rows, projects, loaded, filter, onFilter, onOpen }: {
  rows: ReturnType<typeof countByStatus>; projects: Project[]; loaded: boolean; filter: ProjStatus | "";
  onFilter: (k: ProjStatus | "", from?: HTMLElement | null) => void; onOpen: (projectId: string) => void;
}) {
  const { probe, setProbe, hold } = useProbe<{ key: ProjStatus; pid?: string }>((a, b) => a.key === b.key && a.pid === b.pid);
  const look = rows.filter((r) => NEEDS_LOOK.includes(r.key)).reduce((n, r) => n + r.count, 0);
  const hit = probe?.pid ? projects.find((p) => p.project_id === probe.pid) : undefined;
  const seen = probe ? statusMeta(probe.key) : null;
  const names = probe && !hit ? projects.filter((p) => projectStatus(p) === probe.key).map((p) => p.project_name).join(", ") : "";
  return (
    <div className="bench" data-probing={!!probe || undefined} onPointerLeave={() => setProbe(null)}>
      <p className="bench-read" aria-hidden>
        {!loaded ? "상태를 불러오는 중입니다"
          : hit && seen ? <><b className="bench-give">{hit.project_name}</b><Word tone={seen.tone}>{seen.label}</Word><span>{fmtAgo(hit.latest_run_updated_at || hit.updated_at)}</span></>
          : seen ? <><b>{seen.label}</b><span className="bench-give">{names || "해당하는 과제가 없습니다"}</span></>
          : look ? <><b>{look}건</b><span className="bench-give">확인이 필요합니다</span></>
          : <span className="bench-give">확인이 필요한 과제가 없습니다</span>}
      </p>
      <p className="sr-only">{loaded ? `상태별 정식 과제: ${rows.map((r) => `${r.label} ${r.count}건`).join(", ")}` : "상태별 정식 과제를 불러오는 중"}</p>
      <ul aria-label="상태로 표 거르기" className="bench-groups">
        {rows.map((r) => {
          const on = filter === r.key;
          return (
            <li key={r.key} data-status={r.key} data-on={on || undefined} data-dim={(filter && !on) || undefined}>
              <div className="bench-ticks" aria-hidden>
                {loaded && projects.filter((p) => projectStatus(p) === r.key).map((p) => (
                  <button key={p.project_id} type="button" tabIndex={-1} className="bench-tick" data-hit={probe?.pid === p.project_id || undefined}
                    onPointerEnter={() => setProbe({ key: r.key, pid: p.project_id })} onClick={() => onOpen(p.project_id)} />
                ))}
              </div>
              <button type="button" aria-pressed={on} data-pick={r.key} className="bench-label" onClick={(e) => onFilter(on ? "" : r.key, e.currentTarget)}
                {...hold({ key: r.key })}>
                {/* 고르면 표시 자리에 체크가 온다(글자 폭이 그대로라 옆 묶음이 밀리지 않는다) */}
                <span className="bench-mark" data-zero={!r.count || undefined}>{on ? <Check aria-hidden className="h-3 w-3" /> : <StatusMark shape={r.shape} />}</span>
                <span>{r.label}</span><b className="num">{loaded ? r.count : ""}</b>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
