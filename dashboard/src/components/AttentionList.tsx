// Platform 1.14.0 현황 홈 첫 구역 「지금 확인할 항목」
//  읽는 순서: 무엇(종류 · 모양 + 글자) → 어느 과제 → 왜(이유 원문, 말줄임 없이) → 언제 → 할 수 있는 일(버튼 하나)
//  색만으로 구분하지 않는다: 모양(■ 정지 · ▲ 주의)과 종류 글자가 함께 간다.
//  4.30.0 (ADR 050): 한 상태에 표시는 하나만. 상태등 · 칩 바탕을 빼고 모양과 글자에만 색을 쓴다.
import { IconInfo, IconNext } from "./icons/AxIcons";
import { fmtAgo } from "../api/client";
import type { AttentionItem } from "../lib/homeSignals";
import { StatusMark } from "./Glyphs";
import { ProjectThumb } from "./ProjectThumb";

export default function AttentionList({ items, loaded, criteria, onOpen, onBottlenecks }: {
  items: AttentionItem[]; loaded: boolean; criteria: string;
  onOpen: (projectId: string) => void; onBottlenecks: () => void;
}) {
  const danger = items.filter((i) => i.severity === "danger").length;
  return (
    // 4.14.0 10.2: 팀 보기의 첫 패널이라 스튜디오 조명(light-studio). 기준 설명은 머리 오른쪽 ⓘ 툴팁
    <section className="light-studio overflow-hidden" aria-labelledby="attn-h">
      <div className="sec-h">
        <h2 id="attn-h" className="t-section">지금 확인할 항목</h2>
        {loaded && items.length > 0 && <span className="sec-n num">{items.length}건{danger > 0 && <b>긴급 {danger}</b>}</span>}
        <span className="ml-auto inline-flex h-8 w-8 items-center justify-center rounded-md text-fg-subtle hover:text-fg" title={criteria}
          tabIndex={0} role="img" aria-label={criteria}><IconInfo className="h-4 w-4" aria-hidden /></span>
      </div>
      {!loaded ? (
        <p className="px-5 py-5 text-sm text-fg-muted" role="status">확인할 항목을 불러오는 중입니다.</p>
      ) : items.length === 0 ? (
        <p className="flex items-center gap-2 px-5 py-5 text-sm text-fg-secondary">
          <StatusMark shape="ok" className="text-ok" />지금 확인할 항목이 없습니다. 아래 진행 현황에서 과제별 상태를 볼 수 있습니다.
        </p>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((it) => (
            <li key={it.key} className="hover-row grid grid-cols-[6.75rem_minmax(0,1fr)_auto] items-start gap-x-4 gap-y-1 px-5 py-3.5 max-md:grid-cols-[minmax(0,1fr)_auto]">
              <span className={`inline-flex items-center gap-1.5 text-sm font-semibold ${it.severity === "danger" ? "text-danger" : "text-warn"}`}>
                <StatusMark shape={it.shape} />{it.kind}
              </span>
              <div className="min-w-0 max-md:col-span-2 max-md:row-start-2">
                <div className="flex items-center gap-2 text-sm font-medium text-fg-strong">{it.project_id && <ProjectThumb id={it.project_id} size={20} />}<span className="min-w-0 break-keep">{it.project_name || "과제 미지정"}</span></div>
                <p className="mt-0.5 text-sm leading-relaxed text-fg-secondary">{it.reason}</p>
              </div>
              <div className="flex items-center gap-3 max-md:col-start-2 max-md:row-start-1">
                {it.at && <time className="num whitespace-nowrap text-xs text-fg-muted" dateTime={it.at}>{fmtAgo(it.at)}</time>}
                <button className="btn-ghost whitespace-nowrap"
                  onClick={() => (it.target === "bottlenecks" ? onBottlenecks() : onOpen(it.project_id))}
                  aria-label={`${it.project_name} ${it.target === "bottlenecks" ? "병목 목록 보기" : "과제 열기"}`}>
                  {it.target === "bottlenecks" ? "병목 보기" : it.kind === "팀장 승인" ? "검토하기" : "과제 열기"}<IconNext className="h-4 w-4" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
