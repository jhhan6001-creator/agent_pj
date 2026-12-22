// Platform 4.20.0 · 판본 비교의 순수 계산: 다음 미확인 항목, 두 판이 함께 쓰는 확대 중심
type Pos = { x: number; y: number; w: number; h: number };

/** 지금 항목 다음부터 한 바퀴 돌며 첫 미확인 항목. 모두 확인했으면 빈 값 */
export function nextUnread(changes: { key: string }[], read: string[], from: string): string {
  const i = changes.findIndex((c) => c.key === from);
  const order = [...changes.slice(i + 1), ...changes.slice(0, i + 1)];
  return order.find((c) => !read.includes(c.key))?.key ?? "";
}

/** 두 판을 같은 좌표로 보기 위한 확대. 부품이 옮겨졌으면 두 위치가 모두 보이는 배율로 낮춘다 */
export function viewOf(list: (Pos | null | undefined)[], max = 3): { x: number; y: number; z: number } {
  const p = list.filter((v): v is Pos => !!v);
  if (!p.length) return { x: 0.5, y: 0.5, z: 1 };
  const x0 = Math.min(...p.map((v) => v.x)), x1 = Math.max(...p.map((v) => v.x + v.w));
  const y0 = Math.min(...p.map((v) => v.y)), y1 = Math.max(...p.map((v) => v.y + v.h));
  const z = Math.max(1, Math.min(max, 0.6 / Math.max(x1 - x0, y1 - y0, 0.001)));
  const keep = (v: number) => Math.min(1 - 0.5 / z, Math.max(0.5 / z, v)); // 종이 밖 여백을 비추지 않는다
  return { x: keep((x0 + x1) / 2), y: keep((y0 + y1) / 2), z };
}
