// Platform 4.30.0 · 좁은 자리의 목록 줄 (ADR 050). 휴대폰 목록과 오른쪽 상세 창이 같은 줄을 쓴다.
//  그림 → 이름 · 상태 → 무엇에 관한 것인지 → 지금 알아야 할 내용. 오른쪽 끝에는 여는 표시(>)나 그 자리에서 할 일(단추) 하나만 온다
import type { ReactNode } from "react";
import { dayWord, fmtDay, type Bottleneck, type PendingAction, type Project, type ProjectSegments } from "../api/client";
import { pendingState, projectStatus, statusMeta } from "../lib/homeSignals";
import { MobileTactileCard } from "./fx";
import { TrackIcon } from "./Glyphs";
import { ProjectTag, ProjectThumb } from "./ProjectThumb";
import SegmentedTrackBar from "./SegmentedTrackBar";
import { openProjectQuick, useLongPress } from "../lib/projectQuick";
import { clean, Dots, Word } from "./ui";

/** 승인 대기 · 답변 대기 · 보완 필요. 휴대폰 목록 · 판단함 · 오른쪽 상세 창이 같은 글자와 색을 쓴다 */
export function PendingWord({ a }: { a: Pick<PendingAction, "kind" | "gate_kind"> }) {
  const s = pendingState(a);
  return <Word tone={s.tone} shape={s.shape}>{s.label}</Word>;
}

/** 정식 과제 한 줄. next: 다음 일정까지 남은 날(「D-2」) */
export function ProjectRow({ p, seg, next = "", size = 48, onOpen }: {
  p: Project; seg?: ProjectSegments; next?: string; size?: number; onOpen: () => void;
}) {
  const now = seg?.segments[seg.current_index];
  const st = statusMeta(projectStatus(p));
  const issue = clean(p.issues?.[0]);
  const hold = useLongPress(() => openProjectQuick(p.project_id)); // 4.55.0: 길게 누르면 빠른 메뉴
  return (
    <div {...hold} className="hold-target">
    <MobileTactileCard
      title={p.project_name}
      media={<ProjectThumb id={p.project_id} size={size} />}
      statusBadge={<Word tone={st.tone} shape={st.key === "ok" ? undefined : st.shape}>{st.label}</Word>}
      kicker={p.track_name && <span className="inline-flex min-w-0 items-center gap-1"><TrackIcon type={p.track_type} name={p.track_name} size={16} /><span className="truncate">{p.track_name}</span></span>}
      summary={
        <>
          <span className="break-keep">{[now ? now.label : p.phase_label, next && `다음 일정 ${next.replace(" 마감", "")}`].filter(Boolean).join(" · ")}</span>
          {p.bottleneck_tag ? <Word tone={p.bottleneck_alert === "red" ? "danger" : "warn"} shape={p.bottleneck_alert === "red" ? "stop" : "warn"} wrap>{dayWord(p.bottleneck_tag, true)}</Word>
            : issue && <span className="line-clamp-1 min-w-0 text-fg-muted">{issue}</span>}
        </>
      }
      track={seg && seg.segments.length > 0 ? <SegmentedTrackBar fluid segments={seg.segments} pct={seg.progress_pct} /> : undefined}
      onPress={onOpen} />
    </div>
  );
}

/** 아이디어방 한 줄 */
export function IdeaRow({ p, size = 48, action, onOpen }: { p: Project; size?: number; action?: ReactNode; onOpen: () => void }) {
  return (
    <MobileTactileCard title={p.project_name} media={<ProjectThumb id={p.project_id} size={size} />}
      kicker={p.has_brief ? `개요서 · 추천 ${p.track_name || "트랙 검토"}` : "자유 논의 중"}
      summary={p.channel_name ? `Slack #${p.channel_name.replace(/^#/, "")}` : undefined}
      action={action} onPress={onOpen} />
  );
}

/** 병목 한 줄: 며칠째인지가 오른쪽 위, 누구 때문에 막혔고 언제 풀리는지가 아래 */
export function BottleneckRow({ b, action, onOpen }: { b: Bottleneck; action?: ReactNode; onOpen?: () => void }) {
  const red = b.alert === "red";
  return (
    <MobileTactileCard title={b.title}
      statusBadge={<Word tone={red ? "danger" : "warn"} shape={red ? "stop" : "warn"}>{dayWord(b.d_label, true)}</Word>}
      kicker={<><ProjectTag id={b.project_id} name={b.project_name || "공통"} /><span className="shrink-0">{b.category_label}</span></>}
      summary={
        <>
          <Dots items={[
            b.counterparty && `대상 ${b.counterparty}`,
            b.expected_resolve_date && `해소 예정 ${fmtDay(b.expected_resolve_date)}`,
            b.overdue && <Word tone="danger">예정일 지남</Word>,
            b.status === "escalated" && <Word tone="danger">팀장 개입 필요</Word>,
          ]} />
          {b.impact_summary && <span className="basis-full break-keep text-fg-muted">{b.impact_summary}</span>}
        </>
      }
      action={action} onPress={onOpen} />
  );
}
