import React, { useState } from "react";

export interface MobileTactileCardProps {
  /** 과제/항목 제목 — 1줄 말줄임 대신 최대 2줄 keep-all로 잘림 방지 */
  title: string;
  /** 제목 왼쪽 그림 (4.29.0 과제 썸네일) */
  media?: React.ReactNode;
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
  default: "border-line bg-surface/90",
  active: "border-accent-line/40 bg-accent-softer",
  warn: "border-warn-icon/35 bg-warn-tint",
  danger: "border-danger-icon/40 bg-danger-tint",
};

/**
 * 모바일 전용 요약 우선(Summary-First) 터치 피드백 카드.
 * - 1줄 강제 절단(`truncate`) 대신 `line-clamp-2` + `break-keep`으로 한글 과제명 잘림 차단
 * - 터치 시 네이티브 스프링 눌림(`눌림(.press-card)`)과 미세 보더 반사 제공
 * - 선택적 아코디언(`grid-rows-[0fr/1fr]`)으로 빽빽한 정보를 숨겼다가 탭 시 부드럽게 전개
 */
export function MobileTactileCard({
  title,
  media,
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
        "relative overflow-hidden rounded-2xl border",
        "transition-transform duration-tab ease-drawer",
        "motion-reduce:transition-none",
        TONE_RING[tone],
        className,
      ].join(" ")}
    >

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
            ? "cursor-pointer press-card"
            : "",
        ].join(" ")}
      >
        <div className="flex items-start gap-3">
          {media}
          <div className="min-w-0 flex-1">
            <div className="flex items-start gap-2">
              <h3 className="line-clamp-2 min-w-0 flex-1 break-keep text-[1.0625rem] font-semibold leading-[1.38] text-fg-strong">
                {title}
              </h3>
              {statusBadge && <div className="shrink-0">{statusBadge}</div>}
            </div>
            {kicker && (
              <div className="mt-0.5 flex min-w-0 items-center gap-1.5 text-t5 text-fg-muted">
                {kicker}
              </div>
            )}
          </div>
        </div>

        {summary && (
          <div className="mt-1.5 line-clamp-2 break-keep text-[0.875rem] leading-[1.55] text-fg-muted">
            {summary}
          </div>
        )}

        {clampedPct !== null && (
          <div className="mt-3 flex items-center gap-2.5">
            <div className="meter flex-1" aria-hidden>
              <i
                style={{ ["--meter" as string]: clampedPct / 100 }}
              />
            </div>
            <span className="font-mono text-xs font-medium tabular-nums text-fg-secondary">
              {clampedPct}%
            </span>
          </div>
        )}
      </div>

      {expandableDetail && (
        <div
          className={[
            "grid transition-[grid-template-rows,opacity] duration-modal ease-drawer motion-reduce:transition-none",
            expanded ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0",
          ].join(" ")}
        >
          <div className="overflow-hidden">
            <div className="border-t border-line px-4 py-3 text-sm leading-relaxed text-fg-secondary">
              {expandableDetail}
            </div>
          </div>
        </div>
      )}

      {(footer || (expandableDetail && onPress)) && (
        <div className="flex items-center justify-between gap-2 border-t border-line px-4 py-2.5">
          <div className="min-w-0 flex-1">{footer}</div>
          {expandableDetail && onPress && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setExpanded((prev) => !prev);
              }}
              aria-expanded={expanded}
              className="min-h-[36px] shrink-0 rounded-lg px-2.5 text-xs font-medium text-fg-muted active:bg-overlay/[0.06] active:text-fg-strong"
            >
              {expanded ? "요약 접기" : "미리보기"}
            </button>
          )}
        </div>
      )}
    </article>
  );
}
