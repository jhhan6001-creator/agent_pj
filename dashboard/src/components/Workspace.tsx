// v0.7 과제 워크스페이스 공용 부품: 트랙 스테퍼 · 프로젝트 개요서 · 근거 목록
import { projectLabel } from "../api/client";
import { useState, type ReactNode } from "react";
import { Check } from "lucide-react";
import type { Brief, Evidence, Flow, StageStatus, TrackInfo } from "../api/client";
import { Empty, GradeMark, Word } from "./ui";
import { TrackLabel } from "./Glyphs";
import { IconOpen } from "./icons/AxIcons";
import { evidenceOrder, groupEvidence, replaced, unverified } from "../lib/evidence";
import { quantDelta, quantText, UNMEASURED } from "../lib/measure";

const STEP_TONE: Record<StageStatus, { num: string; label: string; hint: string }> = {
  // 4.14.0 10.3: 완료 = accent-solid 원 + 흰 체크 · 현재 = 흰 원 + 2px run 고리 + 이름 600 · 남은 단계 = 우물 원 + 옅은 숫자 (색 + 글자로 함께 알림)
  // 4.29.0: 고리 색을 과제 상태(homeSignals.PROJ_STATUS)와 맞췄다. 승인 대기 = 빨강(멈춤) · 보완 필요 = 호박(고치는 중)
  done: { num: "bg-accent-solid text-fg-on-accent", label: "text-fg", hint: "완료" },
  in_progress: { num: "border-2 border-run-icon bg-surface text-fg-strong", label: "font-semibold text-fg-strong", hint: "진행 중" },
  conflict: { num: "border-2 border-warn-icon bg-surface text-warn", label: "font-semibold text-warn", hint: "보완 필요 (근거 부족 · 스펙 충돌 · 설계 재검토)" },
  waiting: { num: "border-2 border-danger-icon bg-surface text-danger", label: "font-semibold text-danger", hint: "승인 대기" },
  todo: { num: "bg-surface-sunken text-fg-subtle", label: "text-fg-muted", hint: "대기 전" },
};

/** 트랙 맞춤형 컴팩트 스테퍼 (트랙에서 빠진 기구/목업 단계는 아예 표시하지 않는다). 4.29.0 시트에서는 세로 목록 */
export function TrackStepper({ flow, selected, onSelect, vertical = false }: { flow: Flow | null; selected?: string; onSelect?: (key: string) => void; vertical?: boolean }) {
  if (!flow) return <div className="h-10" />;
  if (vertical) return (
    <ol className="divide-y divide-line">
      {flow.stages.map((s, i) => {
        const t = STEP_TONE[s.status] ?? STEP_TONE.todo;
        return (
          <li key={s.key}>
            <button type="button" onClick={() => onSelect?.(s.key)} className="press-card flex min-h-[48px] w-full items-center gap-3 text-left">
              <span className={`num flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${t.num}`}>
                {s.status === "done" ? <Check className="h-3.5 w-3.5" strokeWidth={2.5} aria-hidden /> : i + 1}</span>
              <span className={`min-w-0 flex-1 text-sm ${t.label}`}>{s.label}</span>
              <span className="shrink-0 text-t5 text-fg-muted">{s.artifact_count > 0 ? `${t.hint.split(" (")[0]} · 산출물 ${s.artifact_count}건` : t.hint.split(" (")[0]}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
  return (
    <ol className="flex flex-wrap items-center gap-y-2">
      {flow.stages.map((s, i) => {
        const t = STEP_TONE[s.status] ?? STEP_TONE.todo;
        return (
          <li key={s.key} className="flex items-center">
            <button onClick={() => onSelect?.(s.key)} title={`${t.hint}${s.artifact_count ? ` · 산출물 ${s.artifact_count}건` : ""}`}
              className={`flex items-center gap-2 rounded-lg px-2 py-1.5 transition-colors duration-hover hover:bg-surface-hover ${selected === s.key ? "bg-surface-subtle" : ""}`}>
              <span className={`num flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${t.num}`}>
                {s.status === "done" ? <Check className="h-3.5 w-3.5" strokeWidth={2.5} aria-label={`${i + 1} 완료`} /> : i + 1}</span>
              <span className={`text-sm ${t.label}`}>{s.label}</span>
              {s.artifact_count > 0 && <span className="num text-xs text-fg-muted">{s.artifact_count}</span>}
            </button>
            {i < flow.stages.length - 1 && <span aria-hidden className={`mx-1 w-6 ${s.status === "done" ? "h-[2px] bg-accent-line" : "h-px bg-line-strong"}`} />}
          </li>
        );
      })}
    </ol>
  );
}

function Section({ n, title, children, changed = false }: { n: number; title: string; children: ReactNode; changed?: boolean }) {
  return (
    <section className={`border-t border-line py-4 first:border-t-0 first:pt-0 ${changed ? "brief-changed" : ""}`}>
      <h3 className="mb-2 flex items-baseline gap-2 text-xs font-semibold text-fg">
        <span className="num text-fg-muted">{n}.</span>{title}
        {changed && <span className="rounded-full border border-accent-line/40 bg-brand/10 px-1.5 text-meta font-medium text-accent">방금 바뀜</span>}
      </h3>
      <div className="space-y-2 text-sm text-fg-secondary">{children}</div>
    </section>
  );
}

function Chips({ label, items }: { label: string; items?: string[] }) {
  if (!items?.length) return null;
  return (
    <div className="flex flex-wrap items-baseline gap-1.5">
      <span className="w-20 shrink-0 text-xs text-fg-muted">{label}</span>
      {items.map((x, i) => <span key={i} className="tag">{x}</span>)}
    </div>
  );
}

/** 프로젝트 개요서 (목적 · 최종 산출물 / 필요성·배경·문헌근거 / 기술·재료·장비 / 작업·일정 / 추천 트랙)
 *  3.5.0: changed = 방금 AI가 고친 항목 key → 해당 구역에 「방금 바뀜」 표시. 목적 · 최종 산출물도 보여 준다. */
export function BriefView({ brief, tracks, changed = [] }: { brief: Brief; tracks: TrackInfo[]; changed?: string[] }) {
  const rec = tracks.find((t) => t.track_type === brief.recommended_track);
  const weeks = Math.max(brief.total_weeks ?? 0, ...(brief.work_packages ?? []).map((w) => (w.start_week ?? 1) + (w.duration_weeks ?? 1) - 1), 1);
  const hit = (...keys: string[]) => keys.some((k) => changed.includes(k));
  return (
    <div>
      {(brief.purpose || brief.final_deliverable) && (
        <Section n={0} title="목적 · 최종 산출물" changed={hit("purpose", "final_deliverable", "title")}>
          {brief.purpose && <p><span className="text-fg-muted">목적 </span>{brief.purpose}</p>}
          {brief.final_deliverable && <p><span className="text-fg-muted">최종 산출물 </span>{brief.final_deliverable}</p>}
        </Section>
      )}
      <Section n={1} title="과제 필요성 · 배경 · 1차 문헌 근거" changed={hit("necessity", "background", "evidence")}>
        {brief.necessity && <p><span className="text-fg-muted">필요성 </span>{brief.necessity}</p>}
        {brief.background && <p><span className="text-fg-muted">배경 </span>{brief.background}</p>}
        {!!brief.evidence?.length && (
          <ul className="space-y-1 pt-1">
            {brief.evidence.map((e, i) => (
              <li key={i} className="flex gap-2 text-xs">
                <span className="num w-5 shrink-0 text-fg-muted">{i + 1}</span>
                <span className="flex-1">{e.point}{e.source && <span className="ml-1.5 text-fg-muted">({e.source})</span>}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section n={2} title="필요 핵심 기술 · 재료/부품 · 계측장비" changed={hit("core_technologies", "materials_parts", "equipment")}>
        <Chips label="핵심 기술" items={brief.core_technologies} />
        <Chips label="재료/부품" items={brief.materials_parts} />
        <Chips label="계측장비" items={brief.equipment} />
      </Section>
      <Section n={3} title={`세부 수행 작업 & 개략 일정 (총 ${brief.total_weeks ?? "?"}주)`} changed={hit("work_packages", "total_weeks")}>
        <div className="space-y-1">
          {(brief.work_packages ?? []).map((w, i) => {
            const start = Math.max(1, w.start_week ?? 1);
            const dur = Math.max(1, w.duration_weeks ?? 1);
            return (
              <div key={i} className="grid grid-cols-1 items-center gap-1.5 text-xs sm:grid-cols-[minmax(160px,1fr)_2fr] sm:gap-3">
                <div className="break-keep text-fg sm:truncate" title={w.deliverable}>
                  {w.name} {w.discipline && <span className="text-fg-muted">· {w.discipline}</span>}
                </div>
                <div className="relative h-4 rounded-full bg-surface-subtle sm:rounded">
                  <div className="absolute top-0 h-4 rounded-full bg-brand/60 sm:rounded sm:bg-fg-subtle/70"
                    style={{ left: `${((start - 1) / weeks) * 100}%`, width: `${(dur / weeks) * 100}%` }} />
                  <span className="num absolute right-1.5 top-0 text-meta leading-4 text-fg-secondary">W{start}–{start + dur - 1}</span>
                </div>
              </div>
            );
          })}
        </div>
      </Section>
      <Section n={4} title="추천 과제 트랙" changed={hit("recommended_track", "track_reason", "skippable", "open_questions")}>
        <p className="text-fg-strong"><TrackLabel type={brief.recommended_track} name={rec?.name ?? brief.recommended_track} /></p>
        {rec && <p className="text-xs text-fg-muted">단계: {rec.stages.map((s) => s.label).join(" → ")}</p>}
        {brief.track_reason && <p className="text-xs">{brief.track_reason}</p>}
        {!!brief.skippable?.length && <p className="text-xs text-fg-muted">생략 가능: {brief.skippable.join(", ")}</p>}
        {!!brief.open_questions?.length && (
          <div className="pt-2">
            <div className="text-xs text-fg-muted">팀이 더 정할 것</div>
            <ul className="mt-1 list-disc pl-5 text-xs">{brief.open_questions.map((q, i) => <li key={i}>{q}</li>)}</ul>
          </div>
        )}
      </Section>
    </div>
  );
}

export const SOURCE_LABEL: Record<string, string> = {
  paper: "논문", patent: "특허", datasheet: "데이터시트", internal_rag: "사내 자료", web: "웹",
};

function SourceRef({ e }: { e: Evidence }) {
  const url = /^https?:\/\//.test(e.source_ref) ? e.source_ref
    : /^PMID:\s*(\d+)/i.test(e.source_ref) ? `https://pubmed.ncbi.nlm.nih.gov/${e.source_ref.replace(/\D/g, "")}/` : "";
  const text = e.source_title || e.source_ref;
  return url
    ? <a href={url} target="_blank" rel="noreferrer" className="ev-link" title={e.source_ref}>{text}<IconOpen className="h-3.5 w-3.5" /></a>
    : <span title={e.source_ref}>{text}</span>;
}

/** 근거 목록 (등급 · 주장 · 정량 값 · 출처) */
// Platform 1.21: 같은 이름 자료의 정정 · 별도 측정 표시 (결정 대기 자료는 팀원이 한 번에 고른다)
function RevisionMark({ e, onDecide }: { e: Evidence; onDecide?: (revisionId: string, d: "correction" | "separate") => void }) {
  const r = e.revision;
  if (!r || !r.is_new || replaced(e)) return null;
  // 1.23.0: 빈 값은 「미측정」, 같은 단위의 숫자 하나끼리일 때만 변화량을 덧붙인다
  const delta = quantDelta(r.prev_quant, r.new_quant);
  const change = <><span className="num">{quantText(r.prev_quant)}</span>에서 <span className="num">{quantText(r.new_quant)}</span>{delta && <span className="num"> ({delta})</span>}</>;
  if (r.status === "correction") return <p className="ev-note">정정본입니다. 이전 {change}</p>;
  if (r.status === "separate") return <p className="ev-note">별도 측정으로 두어 이전 자료와 함께 씁니다</p>;
  return (
    <div className="ev-decide">
      <p><Word tone="warn" shape="warn">같은 이름의 이전 자료가 있습니다</Word> <span>{change}</span></p>
      {onDecide && (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-ghost" onClick={() => onDecide(r.id, "correction")}>이전 결과 정정</button>
          <button type="button" className="btn-ghost" onClick={() => onDecide(r.id, "separate")}>별도 측정</button>
        </div>
      )}
    </div>
  );
}

/** 카드 머리의 작은 눈금: 등급마다 판 하나와 건수. 사람이 볼 것이 있을 때만 뒤에 말이 붙는다 */
export function GradeCounts({ items }: { items: Evidence[] }) {
  const g = groupEvidence(items);
  return (
    <span className="grade-counts">
      {(["A", "B", "C"] as const).map((k) => <span key={k}><GradeMark grade={k} /><b className="num">{g[k].length}</b></span>)}
      {g.decide.length > 0 && <Word tone="warn" shape="warn">정정 확인 {g.decide.length}건</Word>}
      {g.open.length > 0 && <Word>출처 미확인 {g.open.length}건</Word>}
    </span>
  );
}

const STEP = 80; // 한 번에 그리는 줄 수. 나머지는 「더 보기」로 잇는다

/** 4.29.0(ADR 049): 표 여섯 칸을 네 칸으로. 주장이 가장 크고 값이 그다음, 질문 · 과제는 주장 아래 한 줄로 내려온다(과제 이름을 자르지 않는다).
 *  정정본이 나온 이전 값은 지우지 않고 맨 아래에 기록으로 남긴다 */
export function EvidenceTable({ items, showProject = false, onOpenProject, onDecide, reveal = "" }: {
  items: Evidence[]; showProject?: boolean; onOpenProject?: (id: string) => void;
  onDecide?: (revisionId: string, d: "correction" | "separate") => void; reveal?: string;
}) {
  const [limit, setLimit] = useState(STEP);
  const { live, old } = evidenceOrder(items);
  const upto = Math.max(limit, live.findIndex((e) => e.id === reveal) + 1); // 눈금에서 고른 줄은 늘 그려져 있다
  if (!items.length) return <Empty art="search" title="모은 근거가 없습니다">정식 발의 뒤 심층리서치가 끝나면 채워집니다.</Empty>;
  const row = (e: Evidence) => {
    const value = e.quantitative_data?.trim();
    return (
      <li key={e.id} data-hl={e.id} data-flip={e.id} data-old={replaced(e) || undefined}>
        <GradeMark grade={e.evidence_grade} />
        <p className="ev-claim" data-open={unverified(e) || undefined}>{e.claim_summary}</p>
        <div className="ev-more-of">
          <div className="shelf-meta">
            {unverified(e) && <Word tone="warn" shape="warn">출처 미확인</Word>}
            <span>{e.rq_topic}</span>
            {showProject && <button type="button" className="ev-link" onClick={() => onOpenProject?.(e.project_id)}>{projectLabel(e)}</button>}
          </div>
          {e.verifier_note && <p className="ev-note">{e.verifier_note}</p>}
          <RevisionMark e={e} onDecide={onDecide} />
        </div>
        <p className="ev-value" data-none={!value || undefined} title={value ? undefined : "측정값이 기록되지 않았습니다(0과 다름)"}>{value || UNMEASURED}</p>
        <div className="ev-src">
          <span>{SOURCE_LABEL[e.source_type] ?? e.source_type}{e.sub_agent === "slack_shared" && " (Slack 공유)"}</span>
          <SourceRef e={e} />
        </div>
      </li>
    );
  };
  return (
    <div className="ev-wrap">
      <ul className="ev">{live.slice(0, upto).map(row)}</ul>
      {live.length > upto && <button type="button" className="m-more ev-more" onClick={() => setLimit(upto + STEP)}>{Math.min(STEP, live.length - upto)}건 더 보기</button>}
      {old.length > 0 && <>
        <p className="ev-old-h">정정되어 쓰지 않는 값 <span className="num">{old.length}건</span></p>
        <ul className="ev">{old.map(row)}</ul>
      </>}
    </div>
  );
}
