// Platform 4.30.0 「근거 눈금」 (ADR 050): 눈금 하나가 근거 하나다. 등급이 높을수록 길고 짙어서, 색을 못 보아도 무게가 어디에 실렸는지 읽힌다.
//  - 첫 화면 「과제 눈금」과 같은 자리 · 같은 조작이다: 눈금에 손을 대면 그 주장과 값이 위 한 줄에 나오고, 누르면 목록의 그 줄로 간다
//  - 이름은 단추다: 그 묶음만 남기고 다시 누르면 풀린다. 눈금 · 숫자 · 목록 줄 수는 같은 함수(lib/evidence)로 센다
import type { CSSProperties } from "react";
import { Check } from "lucide-react";
import type { Evidence } from "../api/client";
import { useProbe } from "../hooks/useProbe";
import { EVIDENCE_GROUPS, tickUnit, type EvidenceGroup } from "../lib/evidence";

export default function EvidenceBench({ groups, loaded, filter, onFilter, onOpen }: {
  groups: Record<EvidenceGroup, Evidence[]>; loaded: boolean; filter: EvidenceGroup | "";
  onFilter: (g: EvidenceGroup | "") => void; onOpen: (e: Evidence) => void;
}) {
  const { probe, setProbe, hold } = useProbe<{ group: EvidenceGroup; e?: Evidence }>((a, b) => a.group === b.group && a.e?.id === b.e?.id);
  // 등급 셋은 0건이어도 자리를 지키고, 사람이 볼 묶음은 있을 때만 나온다
  const shown = EVIDENCE_GROUPS.filter((g) => ["A", "B", "C"].includes(g.id) || groups[g.id].length > 0);
  const total = shown.reduce((n, g) => n + groups[g.id].length, 0);
  const unit = tickUnit(total);
  const seen = probe && EVIDENCE_GROUPS.find((g) => g.id === probe.group);
  return (
    <div className="bench" data-kind="evidence" data-probing={!!probe || undefined} onPointerLeave={() => setProbe(null)}>
      <p className="bench-read" aria-hidden>
        {!loaded ? null
          : probe?.e ? <><b className="bench-give">{probe.e.claim_summary}</b>{probe.e.quantitative_data?.trim() && <span className="bench-give">{probe.e.quantitative_data}</span>}</>
          : seen ? <><b>{seen.name}</b><span className="bench-give">{seen.what}</span></>
          : groups.decide.length ? <><b>{groups.decide.length}건</b><span className="bench-give">이전 결과를 고칠지 정해야 합니다</span></>
          : groups.open.length ? <span className="bench-give">출처 미확인 {groups.open.length}건은 목록에서 빼 두었습니다</span>
          : total ? <span className="bench-give">모든 근거의 출처를 확인했습니다</span> : null}
      </p>
      {loaded && <p className="sr-only">근거 {total}건: {shown.map((g) => `${g.name} ${groups[g.id].length}건`).join(", ")}</p>}
      <ul aria-label="근거 등급" className="bench-groups">
        {shown.map((g) => {
          const on = filter === g.id, rows = groups[g.id], n = Math.ceil(rows.length / unit);
          return (
            <li key={g.id} style={{ "--n": n } as CSSProperties} data-status={g.id} data-on={on || undefined} data-dim={(filter && !on) || undefined}>
              <div className="bench-ticks" aria-hidden>
                {unit === 1 ? rows.map((e) => (
                  <button key={e.id} type="button" tabIndex={-1} className="bench-tick" data-hit={probe?.e?.id === e.id || undefined}
                    onPointerEnter={() => setProbe({ group: g.id, e })} onClick={() => onOpen(e)} />
                )) : Array.from({ length: n }, (_, i) => <i key={i} className="bench-tick" />)}
              </div>
              <button type="button" aria-pressed={on} className="bench-label" title={g.what} onClick={() => onFilter(on ? "" : g.id)}
                {...hold({ group: g.id })}>
                <span className="bench-mark" data-zero={!rows.length || undefined}>{on ? <Check aria-hidden className="h-3 w-3" /> : <i className="bench-key" />}</span>
                <span>{g.name}</span><b className="num">{loaded ? rows.length : ""}</b>
              </button>
              <p className="bench-what" aria-hidden>{g.what}</p>
            </li>
          );
        })}
      </ul>
      {unit > 1 && <p className="bench-unit">눈금 하나가 {unit}건입니다</p>}
    </div>
  );
}
