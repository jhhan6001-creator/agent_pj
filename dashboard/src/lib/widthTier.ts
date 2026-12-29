// Platform 4.69.0 · 너비별 가독성 계약의 네 구간 (계획안 02장 3절, ADR 070)
//  1,920px 이상 · 1,280~1,919px · 768~1,279px · 767px 이하. 코파일럿 단추 크기와 열리는 모양이 이 구간을 따른다.
//  축약 달력은 이 구간이 아니라 놓인 상자의 폭으로 정한다(lib/compactCal.ts)
import { useMedia } from "../hooks/useIsMobile";

export type WidthTier = "wide" | "desk" | "tablet" | "phone";
export const widthTier = (w: number): WidthTier => (w >= 1920 ? "wide" : w >= 1280 ? "desk" : w >= 768 ? "tablet" : "phone");
/** 코파일럿 호출 단추의 지름(px). 휴대폰은 머리줄 단추(48px 이상)가 같은 일을 한다 */
export const FAB_SIZE: Record<WidthTier, number> = { wide: 60, desk: 56, tablet: 56, phone: 48 };

export const TABLET_QUERY = "(min-width: 768px) and (max-width: 1279px)";
export const useTablet = () => useMedia(TABLET_QUERY);
