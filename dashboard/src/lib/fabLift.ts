// Platform 4.69.0 · 떠 있는 코파일럿 단추가 본문의 단추를 가리면 그만큼 위로 비킨다 (UX-01, ADR 070). 순수 함수
//  · 가린 것은 단추 · 링크 · 입력 칸만 센다. 표의 줄 · 큰 카드처럼 넓은 것은 비킬 까닭이 아니다
//  · 너무 높이 올라가야 하면(화면의 40% 넘게) 움직이지 않는다. 단추가 화면 가운데로 튀어 오르지 않게
export interface Box { top: number; bottom: number; left: number; right: number }

/** 비킬 대상으로 세는 크기: 높이 120px 이하, 폭은 화면의 60% 이하 */
export function countsAsControl(b: Box, viewportW: number): boolean {
  return b.bottom - b.top <= 120 && b.right - b.left <= viewportW * 0.6 && b.bottom > b.top;
}

/** fab = 비키지 않았을 때의 단추 자리. 가린 것들의 위쪽 끝보다 gap 만큼 위로 올릴 높이(px) */
export function fabLift(fab: Box, hits: Box[], viewportH: number, gap = 8): number {
  let lift = 0;
  for (const h of hits) {
    const across = h.left < fab.right && h.right > fab.left;
    const down = h.top < fab.bottom && h.bottom > fab.top;
    if (across && down) lift = Math.max(lift, fab.bottom - h.top + gap);
  }
  return lift > viewportH * 0.4 ? 0 : Math.ceil(lift);
}
