import React, { useState } from "react";

export interface MobileTactileCardProps {
  /** 과제/항목 제목 — 1줄 말줄임 대신 최대 2줄 keep-all로 잘림 방지 */
  title: string;
  /** 제목 위 또는 옆에 표시되는 트랙·상태 보조 칩 */
  kicker?: React.ReactNode;
  /** 우측 상태 배지 (진행 중 · 승인 대기 · 병목 등) */
  statusBadge?: React.ReactNode;
  /** 핵심 1~2줄 요약 텍스트 (빽빽한 본문 대신 핵심 요약 우선 노출) */
  summary?: React.ReactNode;
  /** 0~100 진행률 (지정 시 그라데이션 얇은 진행 바 표시) */
  progressPct?: number;
  /** 강조 상태 (Teal 글로우 테두리 또는 경고 강조) */
  tone?: "default" | "active" | "warn" | "danger";
  /** 탭하여 펼칠 수 있는 추가 상세 영역 (요약 보기 → 탭 시 아코디언 확장) */
  expandableDetail?: React.ReactNode;
  /** 카드 본문 탭 핸들러 (상세 이동 등) */
  onPress?: () => void;
  /** 하단 빠른 액션 슬롯 (예: [AI 지시], [상세 보기]) */
  footer?: React.ReactNode;
  className?: string;
}

const TONE_RING: Record<NonNullable<MobileTactileCardProps["tone"]>, string> = {
  default: "border-white/[0.08] bg-[#101218]/90",
  active: "border-[#01B2BA]/40 bg-gradient-to-br from-[#0F1B1E]/95 to-[#101218]/95 shadow-[0_8px_28px_-12px_rgba(1,178,186,0.28)]",
  warn: "border-amber-500/35 bg-gradient-to-br from-[#1C160C]/95 to-[#101218]/95",
  danger: "border-rose-500/40 bg-gradient-to-br from-[#1E1014]/95 to-[#101218]/95",
};

/**
 * 모바일 전용 요약 우선(Summary-First) 터치 피드백 카드.
 * - 1줄 강제 절단(`truncate`) 대신 `line-clamp-2` + `break-keep`으로 한글 과제명 잘림 차단
 * - 터치 시 네이티브 스프링 눌림(`active:scale-[0.975]`)과 미세 보더 반사 제공
 * - 선택적 아코디언(`grid-rows-[0fr/1fr]`)으로 빽빽한 정보를 숨겼다가 탭 시 부드럽게 전개
 */
export function MobileTactileCard({
  title,
  kicker,
  statusBadge,
  summary,
  progressPct,
  tone = "default",
  expandableDetail,
  onPress,
  footer,
  className = "",
}: MobileTactileCardProps) {
  const [expanded, setExpanded] = useState(false);

  const handleMainTap = () => {
    if (typeof navigator !== "undefined" && "vibrate" in navigator) {
      try {
        navigator.vibrate(6);
      } catch {
        // Ignore browsers blocking haptics
      }
    }
    if (onPress) {
      onPress();
    } else if (expandableDetail) {
      setExpanded((prev) => !prev);
    }
  };

  const clampedPct = typeof progressPct === "number" ? Math.max(0, Math.min(100, progressPct)) : null;

  return (
    <article
      className={[
        "relative overflow-hidden rounded-2xl border backdrop-blur-md",
        "transition-transform duration-200 ease-[cubic-bezier(0.32,0.72,0,1)]",
        "motion-reduce:transition-none",
        TONE_RING[tone],
        className,
      ].join(" ")}
    >
      {/* 상단 1px 유리 하이라이트 엣지 */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-4 top-0 h-px bg-gradient-to-r from-transparent via-white/15 to-transparent"
      />

      <div
        role={onPress || expandableDetail ? "button" : undefined}
        tabIndex={onPress || expandableDetail ? 0 : undefined}
        onClick={onPress || expandableDetail ? handleMainTap : undefined}
        onKeyDown={
          onPress || expandableDetail
            ? (e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  handleMainTap();
                }
              }
            : undefined
        }
        className={[
          "w-full p-4 text-left outline-none",
          onPress || expandableDetail
            ? "cursor-pointer active:scale-[0.975] transition-transform duration-150 ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:active:scale-100"
            : "",
        ].join(" ")}
      >
        {(kicker || statusBadge) && (
          <div className="mb-2 flex items-center justify-between gap-2">
            <div className="min-w-0 flex items-center gap-1.5 text-xs font-medium text-zinc-400">
              {kicker}
            </div>
            {statusBadge && <div className="shrink-0">{statusBadge}</div>}
          </div>
        )}

        <h3 className="line-clamp-2 break-keep text-[1.0625rem] font-semibold leading-[1.38] tracking-[-0.015em] text-zinc-50">
          {title}
        </h3>

        {summary && (
          <div className="mt-1.5 line-clamp-2 break-keep text-[0.875rem] leading-[1.55] text-zinc-400">
            {summary}
          </div>
        )}

        {clampedPct !== null && (
          <div className="mt-3 flex items-center gap-2.5">
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.07]">
              <div
                className="h-full rounded-full bg-gradient-to-r from-[#01B2BA] to-[#38BDF8] transition-[width] duration-500 ease-[cubic-bezier(0.16,1,0.3,1)] motion-reduce:transition-none"
                style={{ width: `${clampedPct}%` }}
              />
            </div>
            <span className="font-mono text-xs font-medium tabular-nums text-zinc-300">
              {clampedPct}%
            </span>
          </div>
        )}
      </div>

      {expandableDetail && (
        <div
          className={[
            "grid transition-[grid-template-rows,opacity] duration-250 ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none",
            expanded ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0",
          ].join(" ")}
        >
          <div className="overflow-hidden">
            <div className="border-t border-white/[0.06] px-4 py-3 text-sm leading-relaxed text-zinc-300">
              {expandableDetail}
            </div>
          </div>
        </div>
      )}

      {(footer || (expandableDetail && onPress)) && (
        <div className="flex items-center justify-between gap-2 border-t border-white/[0.06] px-4 py-2.5">
          <div className="min-w-0 flex-1">{footer}</div>
          {expandableDetail && onPress && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setExpanded((prev) => !prev);
              }}
              aria-expanded={expanded}
              className="min-h-[36px] shrink-0 rounded-lg px-2.5 text-xs font-medium text-zinc-400 active:bg-white/[0.06] active:text-zinc-100"
            >
              {expanded ? "요약 접기" : "미리보기"}
            </button>
          )}
        </div>
      )}
    </article>
  );
}
