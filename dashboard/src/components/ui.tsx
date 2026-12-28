import { Fragment, type ReactNode } from "react";
import { X } from "lucide-react";
import { EMPTY_ART, type EmptyArtKind } from "./EmptyArt";
import { dday } from "../lib/dates";
import { knit } from "../lib/text";
import { StatusMark, type MarkShape } from "./Glyphs";
import Scramble from "./Scramble";

/** 문장이면 줄이 바뀌는 자리를 다듬는다 */
const line = (t: ReactNode) => (typeof t === "string" ? knit(t) : t);

/** 「3일 전 만듦 · 아직 사용 안 함」처럼 조각을 가운뎃점으로 잇는다. 좁은 화면에서 줄이 바뀌어도 조각 안에서는 끊기지 않는다 */
export function Dots({ items }: { items: (ReactNode | false | null | undefined)[] }) {
  return <span className="dots">{items.filter(Boolean).map((it, i) => <span key={i}>{it}</span>)}</span>;
}

/** 띄어쓰기 없는 긴 이름이 꺾일 자리를 정해 준다: 「HW/FW/ME」는 빗금 뒤, 이메일은 @ 앞. 자르거나 글자 가운데에서 꺾지 않는다 */
export function Soft({ children }: { children: string }) {
  return <>{children.replace(/\/(?=\S)/g, "/\n").replace(/@/g, "\n@").split("\n").map((t, i) => <Fragment key={i}>{i > 0 && <wbr />}{t}</Fragment>)}</>;
}

/** 창 · 시트 · 패널 · 제안을 닫는 단추. 어디서나 같은 자리(머리 오른쪽 끝) · 같은 크기 · 같은 반응이다. focus: 창이 열릴 때 첫 초점 */
export function CloseButton({ onClick, label = "닫기", title, disabled, focus = false, className = "ml-auto" }: {
  onClick: () => void; label?: string; title?: string; disabled?: boolean; focus?: boolean; className?: string;
}) {
  return <button type="button" className={`btn-quiet is-icon close-x ${className}`} onClick={onClick} aria-label={label} title={title} disabled={disabled} data-autofocus={focus ? "" : undefined}><X className="h-4 w-4" aria-hidden /></button>;
}

/** 4.30.0 상태 글자: 한 상태에 표시는 하나(모양 + 글자)뿐이다. 바탕 · 테두리 없이, 살펴야 할 상태에만 색이 붙는다.
 *  색은 data-tone 한 이름으로 고른다. 어느 상태가 어느 색인지는 lib/homeSignals(과제) · lib/runView(AI 단계) · lib/bench(검사)가 정한다.
 *  wrap: 좁은 칸에서 줄을 바꿔도 되는 긴 말. 표시는 첫 줄에 선다 */
export type WordTone = "muted" | "neutral" | "accent" | "run" | "warn" | "danger" | "lead";
export function Word({ tone = "muted", shape, wrap = false, children, className = "" }: { tone?: WordTone; shape?: MarkShape; wrap?: boolean; children: ReactNode; className?: string }) {
  return <span className={`word ${className}`} data-tone={tone} data-wrap={wrap || undefined}>{shape && <StatusMark shape={shape} />}{children}</span>;
}

/** 남은 날 「D-3」 · 「오늘 마감」 · 「2일 지남」. 색은 오늘(호박)과 지난 기한(빨강)에만 */
export function DueWord({ due, className = "" }: { due: string; className?: string }) {
  const d = dday(due);
  return d ? <Word tone={d.n < 0 ? "danger" : d.n === 0 ? "warn" : "muted"} className={`num ${className}`}>{d.label}</Word> : null;
}

/** 제목 줄이 있는 판. 4.30.0: 제목 줄은 모든 구역이 .sec-h 하나를 쓴다(제목 앞 그림 없음, 낭독기에는 h2) */
export function Card({ title, right, children, className = "" }: {
  title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`card ${className}`}>
      {title !== undefined && (
        <div className="sec-h">
          <h2>{title}</h2>
          {right && <div className="sec-acts">{right}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

/** 4.13.0: 페이지 머리 — 제목(t1) + 설명 한 줄 + 오른쪽 동작. 제목 위 라벨 · 배경 그림 · 제목 옆 막대 없음(6.5 · 9.8). padded는 페이지 머리 여백만 */
export function PageHeader({ title, desc, right, padded = false, hideRule = false }: {
  title: ReactNode; desc?: ReactNode; right?: ReactNode; padded?: boolean; hideRule?: boolean;
}) {
  return (
    <header className={`flex flex-wrap items-end gap-3 max-md:flex-col max-md:items-stretch ${padded ? "px-7 pb-5 pt-6 max-md:px-4 max-md:py-4" : "pb-1"} ${desc || right ? "" : "max-md:sr-only"}`}>
      <div className="min-w-0 flex-1">
        {/* 4.30.0: 휴대폰은 머리줄에 같은 제목이 있으니 화면에는 한 번만 적는다(낭독기에는 남긴다) */}
        <h1 className="page-t max-md:sr-only">{typeof title === "string" ? <Scramble text={title} onHover /> : title}</h1>
        {!hideRule && <span className="light-beam-rule max-md:hidden" aria-hidden="true" />}
        {desc && <p className="page-d md:mt-2">{line(desc)}</p>}
      </div>
      {right && <div className="flex shrink-0 flex-wrap items-center gap-2">{right}</div>}
    </header>
  );
}

/** 빈 화면 한 가지 모양(4.30.0): 그림 → (제목) → 무엇이 비었고 어떻게 채우는지 한 문장 → 바로 할 수 있는 단추.
 *  art 는 선화 12종(EmptyArt.tsx). compact 는 카드 안처럼 낮은 자리 */
/** row: 넓은 판 안의 빈 자리를 한 줄로(그림 · 글 · 다음 행동). 4.52.0 */
export function Empty({ children, art, title, action, compact = false, row = false }: {
  children: ReactNode; art?: EmptyArtKind; title?: ReactNode; action?: ReactNode; compact?: boolean; row?: boolean;
}) {
  const Art = art ? EMPTY_ART[art] : null;
  if (row) return (
    <div className="empty-row">
      {Art && <Art size={64} />}
      <div className="min-w-0 flex-1">{title && <p className="empty-t">{line(title)}</p>}<div className="empty-d">{line(children)}</div></div>
      {action && <div className="empty-a">{action}</div>}
    </div>
  );
  return (
    <div className="empty" data-compact={compact || undefined}>
      {Art && <Art size={compact ? 96 : 128} />}
      {title && <p className="empty-t">{line(title)}</p>}
      <div className="empty-d">{line(children)}</div>
      {action && <div className="empty-a">{action}</div>}
    </div>
  );
}

/** 4.14.0 상태등(9.3 · M-08): 정적인 점. 색만으로 말하지 않도록 label 은 화면 읽기용 글자 */
export type LedTone = "ok" | "run" | "warn" | "danger" | "personal" | "off";
export function Led({ tone, label, className = "" }: { tone: LedTone; label?: string; className?: string }) {
  return (
    <>
      <span className={`led ${className}`} data-tone={tone} aria-hidden />
      {label && <span className="sr-only">{label}</span>}
    </>
  );
}

/** 4.14.0 한도 · 비율 막대(9.18): 80% 이상 주의 · 100% 이상 초과(막대 옆 「한도 초과」) */
export function Meter({ value, max = 100, label, className = "", showOver = true }: {
  value: number; max?: number; label: string; className?: string; showOver?: boolean;
}) {
  const ratio = max > 0 ? value / max : 0;
  const level = ratio >= 1 ? "over" : ratio >= 0.8 ? "high" : undefined;
  return (
    <span className={`inline-flex min-w-0 items-center gap-2 ${className}`}>
      <span className="meter min-w-0 flex-1" data-level={level} role="meter" aria-label={label}
        aria-valuemin={0} aria-valuemax={max} aria-valuenow={Math.round(Math.min(value, max) * 10) / 10}>
        <i style={{ ["--meter" as string]: Math.max(0, Math.min(1, ratio)) }} />
      </span>
      {showOver && level === "over" && <span className="shrink-0 text-xs font-medium text-danger">한도 초과</span>}
    </span>
  );
}

export { clean } from "../lib/text";

/** v0.7: 근거 등급 표시 (A/B/C) */
export function GradeMark({ grade }: { grade: string }) {
  // 4.30.0(ADR 050): 등급은 상태가 아니라 차례다. 상태 색(호박 · 빨강)을 쓰지 않고 채움 → 옅은 채움 → 테두리로 무게만 나타낸다
  return <span className="grade-mark num" data-grade={grade} title={`${grade}등급`} aria-label={`${grade}등급`} role="img">{grade}</span>;
}
