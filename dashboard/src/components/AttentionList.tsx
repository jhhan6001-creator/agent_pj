// Platform 1.14.0 현황 홈 첫 구역 「지금 확인할 항목」
//  읽는 순서: 무엇(종류 · 모양 + 글자) → 어느 과제 → 왜(이유 원문, 말줄임 없이) → 언제 → 할 수 있는 일(버튼 하나)
//  색만으로 구분하지 않는다: 모양(■ 정지 · ▲ 주의)과 종류 글자가 함께 간다.
//  4.30.0 (ADR 050): 한 상태에 표시는 하나만. 상태등 · 칩 바탕을 빼고 모양과 글자에만 색을 쓴다.
import { useId, useState } from "react";
import { IconNext } from "./icons/AxIcons";
import { fmtAgo } from "../api/client";
import type { AttentionItem } from "../lib/homeSignals";
import { StatusMark } from "./Glyphs";
import LoadState, { LoadFail } from "./LoadState";
import { ProjectThumb } from "./ProjectThumb";
import { StatusLegend } from "./StatusLegend";
import { Word } from "./ui";

export default function AttentionList({ items, loaded, lost = "", retry, criteria, onOpen, onBottlenecks }: {
  items: AttentionItem[]; loaded: boolean; /** 못 받은 자료와 이유. 있으면 「없습니다」라고 말하지 않는다 */ lost?: string; retry: () => unknown; criteria: string;
  onOpen: (projectId: string, tab?: string) => void; onBottlenecks: () => void;
}) {
  const listId = useId();
  const [expanded, setExpanded] = useState(false);
  const priority = items.filter((item, index) => index < 3 || item.severity === "danger");
  const hidden = items.length - priority.length;
  const danger = items.filter((i) => i.severity === "danger").length;
  const secTone = danger > 0 ? "danger" : items.length > 0 ? "warn" : undefined;
  return (
    // 4.14.0 10.2: 팀 보기의 첫 패널이라 스튜디오 조명(light-studio). 기준 설명은 머리 오른쪽 ⓘ 툴팁
    <section className="light-studio attention overflow-hidden" aria-labelledby="attn-h">
      <div className="sec-h" data-tone={secTone}>
        <h2 id="attn-h" className="t-section">지금 확인할 항목</h2>
        {loaded && items.length > 0 && <span className="sec-n num">{items.length}건</span>}
        {/* 4.53.0: 「먼저 볼 것」 도 다른 상태와 같은 「모양 + 짧은 글자」 형식(■ 막힘) */}
        {loaded && danger > 0 && <Word tone="danger" shape="stop" className="num">먼저 볼 것 {danger}</Word>}
        {/* 4.53.0: 기준 설명과 표시 안내를 ⓘ 하나로 */}
        <StatusLegend className="ml-auto" note={criteria} />
      </div>
      {lost && items.length > 0 && <LoadFail word="일부를 불러오지 못했습니다" retry={retry}>{lost}</LoadFail>}
      {items.length === 0 && (lost || !loaded) ? <LoadState what="확인할 항목을" lost={lost} retry={retry} rows={2} cols={[5, 20, 6]} />
      : items.length === 0 ? (
        <p className="flex items-center gap-2 px-5 py-5 text-sm text-fg-secondary">
          <StatusMark shape="ok" className="text-ok" />지금 확인할 항목이 없습니다. 아래 진행 현황에서 과제별 상태를 볼 수 있습니다.
        </p>
      ) : (
        <>
          <ul id={listId} className="divide-y divide-line">
            {(expanded ? items : priority).map((it) => (
              <li key={it.key} data-tone={it.severity} className="hover-row hotspot-row attention-row">
                <Word tone={it.severity} shape={it.shape} className="min-h-6" wrap>{it.kind}</Word>
                <div className="attention-body min-w-0">
                  <div className="flex items-center gap-2 text-sm font-medium text-fg-strong">{it.project_id && <ProjectThumb id={it.project_id} size={20} />}<span className="min-w-0 break-keep">{it.project_name || "과제 미지정"}</span></div>
                  <p className="mt-0.5 text-sm leading-relaxed text-fg-secondary">{it.reason}</p>
                </div>
                <div className="attention-actions">
                  {it.at && <time className="num whitespace-nowrap text-xs text-fg-muted" dateTime={it.at}>{fmtAgo(it.at)}</time>}
                  <button className="btn-ghost whitespace-nowrap"
                    onClick={() => (it.target === "bottlenecks" ? onBottlenecks() : onOpen(it.project_id, it.tab))}
                    aria-label={`${it.project_name} ${it.act}`}>
                    {it.act}<IconNext className="h-4 w-4" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
          {hidden > 0 && <div className="border-t border-line px-4 py-1">
            <button type="button" className="btn-quiet min-h-[44px]" aria-controls={listId} aria-expanded={expanded}
              onClick={() => setExpanded(!expanded)}>{expanded ? "추가 항목 접기" : hidden + "건 더 보기"}</button>
          </div>}
        </>
      )}
    </section>
  );
}
