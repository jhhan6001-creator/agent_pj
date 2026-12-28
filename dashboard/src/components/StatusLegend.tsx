// Platform 4.53.0 · 상태 표시 안내(레이아웃 검토 3단계). 화면마다 같은 다섯 모양 · 색을 쓴다:
//   ■ 막힘(빨강) · ▲ 주의(호박) · ◆ AI 실행 중(청록) · ● 정상(초록) · ○ 대기(회색). 「점 + 짧은 글자」 가 한 형식이다(ui.tsx Word).
import { useRef, useState } from "react";
import { AnchoredPopover } from "./AnchoredPopover";
import { StatusMark, type MarkShape } from "./Glyphs";
import { IconInfo } from "./icons/AxIcons";

export const STATUS_KEY: { shape: MarkShape; tone: string; word: string; what: string }[] = [
  { shape: "stop", tone: "text-danger", word: "막힘", what: "승인 대기 · 예정일이 지난 병목 · 실행 멈춤" },
  { shape: "warn", tone: "text-warn", word: "주의", what: "열린 병목 · 보완 필요 · 오늘 마감" },
  { shape: "run", tone: "text-accent-icon", word: "AI 실행 중", what: "엔진이나 내 AI 가 일하는 중" },
  { shape: "ok", tone: "text-ok", word: "정상", what: "막힌 것 없이 진행 중" },
  { shape: "idle", tone: "text-fg-muted", word: "대기", what: "아직 시작하지 않음" },
];

export function StatusLegendList() {
  return (
    <ul className="status-legend" aria-label="상태 표시 안내">
      {STATUS_KEY.map((k) => (
        <li key={k.shape}><StatusMark shape={k.shape} className={k.tone} /><b>{k.word}</b><span>{k.what}</span></li>
      ))}
    </ul>
  );
}

/** 작은 ⓘ 단추. 누르면 다섯 표시의 뜻이 바로 아래에 열린다 */
/** note: 이 목록의 기준(예: 지금 확인할 항목에 들어오는 조건). 표시 안내 위에 함께 보인다 */
export function StatusLegend({ className = "", note }: { className?: string; note?: string }) {
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  return (
    <>
      <button ref={btn} type="button" aria-haspopup="dialog" aria-expanded={open} aria-label="상태 표시 안내" title="상태 표시 안내"
        onClick={() => setOpen((v) => !v)} className={`inline-flex h-7 w-7 items-center justify-center rounded-md text-fg-subtle hover:text-fg ${className}`}>
        <IconInfo className="h-4 w-4" aria-hidden />
      </button>
      <AnchoredPopover anchor={btn} open={open} onClose={() => setOpen(false)} label="상태 표시 안내" width={300}>
        <div className="px-4 py-3">{note && <p className="mb-3 break-keep text-t4-sub text-fg-secondary">{note}</p>}<h3 className="mb-2 text-t5 font-semibold text-fg-strong">표시 안내</h3><StatusLegendList /></div>
      </AnchoredPopover>
    </>
  );
}
