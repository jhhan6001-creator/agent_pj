// Platform 4.18.0 · RD-AX Optical Bench 전용 시그니처 엠블럼 3종 (진부한 <Sparkles /> 전면 대체)
//  - OpticalAperture: 6날 광학 조리개 × 연산 중 오실로스코프 정현파 (코파일럿 · AI 명령 · 브리핑 · 실행)
//      state="idle"     : 조용히 닫힌 6날 조리개 (휴식 시 움직임 없음 — Optical Bench 빛 예산 준수)
//      state="focus"    : 조리개 날개가 28° 회전하며 개방 + 안쪽 청록 포커스 링 점등
//      state="thinking" : 조리개 완전 개방 + 중앙 오실로스코프 정현파 위상 이동 (실제 AI 연산 중에만)
//      state="done"     : 셔터 스냅 닫힘 + 1회 감쇠 동심원 리플 후 정적 안착
//  - OpticalPrism: 붕규산 광학 분광 프리즘 (아이디어 → 리서치 · 설계 · 초안 · 산출물 분광)
//  - OpticalDial : 정밀 널링 자이로 다이얼 (지식·기준 관리 · 엔진 설정 · 관리자 지표)
// 색은 currentColor 와 테마 토큰만 사용한다(design-lint L03 준수). prefers-reduced-motion 에서는 움직임 없이 모양으로만 구분한다.
import type { SVGProps } from "react";

export type OpticalState = "idle" | "focus" | "thinking" | "done";

export interface OpticalIconProps extends Omit<SVGProps<SVGSVGElement>, "children"> {
  size?: number;
  state?: OpticalState;
  strokeWidth?: number;
  title?: string;
}

const BLADE_ANGLES = [0, 60, 120, 180, 240, 300] as const;

/** 6날 광학 조리개 + 연산 중 오실로스코프 정현파 코어 */
export function OpticalAperture({
  size = 18,
  state = "idle",
  strokeWidth = 1.75,
  className = "",
  title,
  ...rest
}: OpticalIconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      data-optical-state={state}
      className={`optical-aperture shrink-0 ${className}`}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      {...rest}
    >
      {title && <title>{title}</title>}
      {/* 완료 시 1회만 퍼지는 감쇠 동심원 리플 */}
      <circle className="oa-ripple" cx="12" cy="12" r="9.5" strokeWidth="1.2" />
      {/* 외곽 가공 알루미늄 베젤 + 4방위 미세 눈금 */}
      <circle className="oa-bezel" cx="12" cy="12" r="9.6" />
      <path className="oa-ticks" d="M12 1.4v1.4M12 21.2v1.4M1.4 12h1.4M21.2 12h1.4" strokeWidth="1.25" />
      {/* 안쪽 포커스 링 (포커스·연산 시 점등) */}
      <circle className="oa-ring" cx="12" cy="12" r="6.4" strokeWidth="1.15" />
      {/* 6날 기계식 조리개 (회전하며 중앙 광학 구경 개폐) */}
      <g className="oa-blades">
        {BLADE_ANGLES.map((deg) => (
          <line
            key={deg}
            className="oa-blade"
            x1="12"
            y1="8.35"
            x2="17.8"
            y2="4.9"
            strokeWidth="1.35"
            transform={`rotate(${deg} 12 12)`}
          />
        ))}
      </g>
      {/* 중앙 초점 코어 (대기/포커스/완료) */}
      <circle className="oa-core" cx="12" cy="12" r="2.1" fill="currentColor" stroke="none" />
      {/* 연산 중(thinking) 오실로스코프 정현파 */}
      <path
        className="oa-wave"
        d="M5.6 12c1.1-3.1 2.1-3.1 3.2 0s2.1 3.1 3.2 0 2.1-3.1 3.2 0 2.1 3.1 3.2 0"
        strokeWidth="1.6"
      />
    </svg>
  );
}

/** 붕규산 광학 빔 프리즘 — 아이디어/입력을 다중 공학 산출물로 분광 */
export function OpticalPrism({
  size = 18,
  state = "idle",
  strokeWidth = 1.75,
  className = "",
  title,
  ...rest
}: OpticalIconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      data-optical-state={state}
      className={`optical-prism shrink-0 ${className}`}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      {...rest}
    >
      {title && <title>{title}</title>}
      {/* 입사 광선 */}
      <path className="op-in" d="M2 13.5 8.1 11.4" strokeWidth="1.4" />
      {/* 정삼각 광학 프리즘 몸체 + 내부 굴절선 */}
      <path d="M12 4.2 19.2 18.2a.8.8 0 0 1-.71 1.15H5.51a.8.8 0 0 1-.71-1.15L12 4.2Z" />
      <path className="op-core" d="M8.3 11.4 15.6 11.9" strokeWidth="1.2" opacity="0.55" />
      {/* 분광 출력 광선 3갈래 (HW · FW · ME / 보고서) */}
      <path className="op-ray op-ray-1" d="M15.8 11.2 21.8 9.2" strokeWidth="1.35" />
      <path className="op-ray op-ray-2" d="M16.4 12.6 22 12.6" strokeWidth="1.35" />
      <path className="op-ray op-ray-3" d="M17 14 21.6 15.8" strokeWidth="1.35" />
    </svg>
  );
}

/** 정밀 널링 자이로 다이얼 — 지식·기준 관리 · 엔진 설정 */
export function OpticalDial({
  size = 18,
  strokeWidth = 1.75,
  className = "",
  title,
  ...rest
}: Omit<OpticalIconProps, "state">) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`optical-dial shrink-0 ${className}`}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      {...rest}
    >
      {title && <title>{title}</title>}
      {/* 외곽 널링 다이얼 링 */}
      <circle cx="12" cy="12" r="9.4" />
      {/* 안쪽 가공 동심원 링 */}
      <circle cx="12" cy="12" r="5.2" strokeWidth="1.35" opacity="0.72" />
      {/* 12시 정밀 정렬 노치(인디케이터) */}
      <path className="od-notch" d="M12 2.6v3.2" strokeWidth="1.9" />
      {/* 대각 미세 눈금 */}
      <path d="M5.4 5.4l1.1 1.1M18.6 5.4l-1.1 1.1M5.4 18.6l1.1-1.1M18.6 18.6l-1.1-1.1" strokeWidth="1.2" opacity="0.55" />
      {/* 중앙 코어 축 */}
      <circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none" />
    </svg>
  );
}
