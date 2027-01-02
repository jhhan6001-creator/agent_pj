// Platform 4.77.0 · 펌웨어 조건표 예상 동작 타이밍 도해 (RD-AX 5.0 24.5절 · ADR 050)
//  · 접점 흔들림 인정(debounce_ms) 뒤 누름 시간(hold_ms)을 채웠을 때 출력이 켜지는 기대 파형을 한눈에 보여 준다.
//  · 색은 테마 일러스트 변수(--illust-*)만 써서 디자인 검사(L03 · L05)를 지킨다.
import type { FwRule } from "../../api/client";

const BASE = "var(--illust-color)";
const DIM = "var(--illust-dim)";
const TEAL = "var(--illust-accent)";

export default function FwTimingPreview({ rule, debounceMs, actionLabel }: {
  rule?: FwRule;
  debounceMs: number;
  actionLabel?: string;
}) {
  if (!rule) return null;
  const deb = Math.max(0, debounceMs || 0);
  const hold = Math.max(0, rule.hold_ms || 0);
  const isPulse = rule.action === "pulse";
  const onMs = isPulse ? Math.max(0, rule.on_ms ?? 3000) : 0;
  const inName = rule.input || "입력 핀";
  const outName = rule.output || "출력 핀";

  // SVG 고정 눈금 좌표: 버튼 누름 x=58 → 흔들림 끝 x=118 → 누름 인정(출력 시작) x=230 → 펄스 종료 x=366
  return (
    <figure className="mx-5 my-2 rounded-lg border border-line bg-canvas px-4 py-3 max-md:mx-4" aria-label={`${rule.id} 예상 동작 타이밍`}>
      <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2">
        <figcaption className="text-xs font-semibold text-fg-strong">
          <span className="num">{rule.id}</span> 예상 타이밍 ({inName} → {outName}{actionLabel ? ` · ${actionLabel}` : ""})
        </figcaption>
        <span className="text-xs text-fg-muted">기대 동작 기준선 (실물 보드 측정값과 별도 확인)</span>
      </div>
      <svg viewBox="0 0 460 112" className="block h-auto w-full" role="img" aria-label={`흔들림 ${deb}ms 이후 ${hold}ms 유지 시 출력 동작`}>
        {/* 기준 수직 점선: 누름 시작 / 디바운스 완료 / 출력 전이 */}
        <g stroke={DIM} strokeWidth={1} strokeDasharray="2.5 3">
          <line x1="58" y1="14" x2="58" y2="96" />
          <line x1="118" y1="14" x2="118" y2="96" />
          <line x1="230" y1="14" x2="230" y2="96" />
          {isPulse && <line x1="366" y1="54" x2="366" y2="96" />}
        </g>

        {/* 위쪽 파형: 입력 신호 (접점 흔들림 구간 포함) */}
        <text x="8" y="34" fill="currentColor" className="text-xs text-fg-muted">입력</text>
        <path
          d="M 42 40 H 58 V 22 H 65 V 37 H 72 V 22 H 79 V 35 H 86 V 22 H 118 H 398 V 40 H 444"
          fill="none"
          stroke={BASE}
          strokeWidth={1.75}
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {/* 구간 치수 화살표: 흔들림 인정 + 누름 시간 */}
        <path d="M 60 14 H 116 M 120 14 H 228" stroke={DIM} strokeWidth={1.25} strokeLinecap="round" />
        <text x="88" y="11" textAnchor="middle" fill="currentColor" className="num text-xs text-fg-muted">{deb}ms</text>
        <text x="174" y="11" textAnchor="middle" fill="currentColor" className="num text-xs text-fg-secondary">+{hold}ms</text>

        {/* 아래쪽 파형: 출력 신호 + 전이 지점 청록 광점 하나 */}
        <text x="8" y="84" fill="currentColor" className="text-xs text-fg-muted">출력</text>
        <path
          d={isPulse ? "M 42 90 H 230 V 68 H 366 V 90 H 444" : "M 42 90 H 230 V 68 H 444"}
          fill="none"
          stroke={TEAL}
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="230" cy="68" r="7.5" fill={TEAL} opacity={0.18} />
        <circle cx="230" cy="68" r="3.8" fill={TEAL} />
        {isPulse && (
          <text x="298" y="63" textAnchor="middle" fill="currentColor" className="num text-xs text-fg-strong">
            켜 둠 {onMs}ms
          </text>
        )}
      </svg>
    </figure>
  );
}
