// Platform 4.51.0 · 글자 뒤섞임(Text scramble): 무작위 글자가 앞에서부터 한 자씩 제 글자로 자리 잡는다.
//  한글은 한글 음절로, 영문 · 숫자는 기호 섞인 영문으로 섞는다. 띄어쓰기 · 문장 부호는 그대로 둔다.
//  32ms 마다 한 번 바꾸고 전체는 0.7초를 넘지 않는다. 움직임 줄이기 설정이면 바로 끝 글자를 보인다.
export const SCRAMBLE_FRAME_MS = 32;
export const SCRAMBLE_MAX_FRAMES = 22;
const GLYPHS = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&*+=<>/";

const isHangul = (c: string) => c >= "\uac00" && c <= "\ud7a3";
const isAlnum = (c: string) => /[A-Za-z0-9]/.test(c);

export function randomLike(c: string, rnd: () => number = Math.random): string {
  if (isHangul(c)) return String.fromCharCode(0xac00 + Math.floor(rnd() * 11172));
  if (isAlnum(c)) return GLYPHS[Math.floor(rnd() * GLYPHS.length)];
  return c;
}

/** 글자마다 자리 잡는 차례(프레임). 앞 글자일수록 일찍, 조금씩 어긋나게 */
export function settleFrames(text: string, rnd: () => number = Math.random): number[] {
  const n = [...text].length;
  const step = n > 1 ? Math.min(1.6, (SCRAMBLE_MAX_FRAMES - 5) / (n - 1)) : 0;
  return [...text].map((_, i) => Math.min(SCRAMBLE_MAX_FRAMES, Math.round(2 + i * step + rnd() * 3)));
}

/** frame 번째 모습: 아직 자리 못 잡은 글자는 무작위, 잡은 글자는 제 글자. done 이면 끝 */
export function scrambleAt(text: string, settle: number[], frame: number, rnd: () => number = Math.random): { chars: { c: string; live: boolean }[]; done: boolean } {
  const chars = [...text].map((c, i) => (frame >= settle[i] || !(isHangul(c) || isAlnum(c)) ? { c, live: false } : { c: randomLike(c, rnd), live: true }));
  return { chars, done: chars.every((x) => !x.live) };
}
