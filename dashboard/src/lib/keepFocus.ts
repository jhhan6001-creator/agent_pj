// Platform 4.30.0 (ADR 050): 글쇠로 일하는 사람은 누른 자리를 잃지 않는다. main.tsx 가 한 번 켠다.
//  누른 단추가 저장하는 동안 잠기거나, 「접기」가 「펼치기」로 바뀌거나, 줄과 함께 사라지면 브라우저는 초점을 버린다.
//  그러면 다음 Enter 는 아무 일도 하지 않고, 화면 낭독기는 맨 위에서 다시 읽는다. 초점이 아무 데도 없을 때만 아래 차례로 돌려준다.
//   1. 누른 것이 아직 있으면(잠겼다 풀림 · 줄의 순서가 바뀜) 그것. 글을 올리고 나서 다음 글을 기다리며 잠겨 있으면 그 글자 칸
//   2. 없으면 이름이 같은 옆 단추, 먼저 눌러 사라졌다가 되돌아온 단추(「취소」 뒤의 「수정」), 같은 칸에 새로 생긴 단추, 가장 가까이 있는 단추.
//      가까이 있어도 저장 · 확정 · 삭제처럼 일을 저지르는 단추는 고르지 않는다. 한 번 더 누른 Enter 가 하지 않은 결정을 남긴다
//   3. 칸까지 사라졌으면 화면 제목
//  화면이 스스로 초점을 옮기는 곳(창 닫기 · 다음 화면 · 첫 칸)은 그 뒤에 살피므로 건드리지 않는다. 마우스와 손가락으로 누를 때는 아무 일도 하지 않는다.
import { focusPageTitle } from "../hooks/useDialogFocus";
import { settling } from "./viewState";

/** 이어받을 수 있는 것. 글자 칸은 뺀다: 받는 사람 칸처럼 초점만으로 목록이 펼쳐지는 것이 있다 */
const HEIRS = 'a[href], button, summary, [role="tab"], [role="radio"]';
const TYPING = "input, textarea, select";
const PROSE = 'textarea, input:not([type]), input[type="text"]';
const DECIDES = /(저장|취소|삭제|확정|승인|반려|확인|보내기|보관|빼기|해제|중지)$/;
/** 화면이 스스로 초점을 옮길 틈(ms) */
const WAIT = 120;
/** 닫히는 중인 창. 다 닫히면 창이 연 단추로 돌려보낸다 */
const CLOSING = ':is([role="dialog"], [role="alertdialog"])[data-state="closed"]';

export function keepFocus(): void {
  let at: { el: HTMLElement; name: string; boxes: HTMLElement[]; x: number; y: number } | null = null;
  /** 눌러서 사라진 단추의 이름(새것부터) */
  let gone: string[] = [];
  /** 마지막으로 누르기 직전: 그때 있던 단추들, 보낼 글이 적혀 있던 칸 */
  let there = new WeakSet<Element>(), said: HTMLInputElement | undefined;
  let timer = 0, passed = false;

  const nameOf = (el: Element) => (el.getAttribute("aria-label") || el.textContent || "").trim();
  const seen = (el: Element) => el.checkVisibility?.({ visibilityProperty: true }) ?? el.getClientRects().length > 0; // iOS 17.3 이하에는 앞의 것이 없다
  const ready = (el: Element) => seen(el) && !el.matches(":disabled") && !el.closest("[inert]");
  const middle = (el: Element) => { const r = el.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; };
  const lost = () => !document.activeElement || document.activeElement === document.body;
  const coarse = () => window.matchMedia("(pointer: coarse)").matches; // 휴대폰: 닫힌 가상 키보드를 다시 올리지 않는다

  const note = (el: Element | null) => {
    if (!(el instanceof HTMLElement) || el === document.body) return;
    if (at && at.el !== el && !at.el.isConnected) gone = [at.name, ...gone].slice(0, 8);
    if (el.matches(TYPING) && coarse()) { at = null; return; }
    const boxes: HTMLElement[] = [], [x, y] = middle(el);
    for (let p = el.parentElement; p && !p.matches("main, body") && !p.querySelector("main"); p = p.parentElement) boxes.push(p);
    at = { el, name: nameOf(el), boxes, x, y };
  };

  const heir = ({ name, boxes, x, y }: NonNullable<typeof at>): HTMLElement | undefined => {
    const far = (e: Element) => { const [ex, ey] = middle(e); return Math.hypot(ex - x, ey - y); };
    const nearest = (l: HTMLElement[] = []) => l.reduce<HTMLElement | undefined>((a, b) => (a && far(a) <= far(b) ? a : b), undefined);
    const called = (l: HTMLElement[] = [], n: string) => l.filter((e) => nameOf(e) === n);
    const rings = boxes.filter((b) => b.isConnected).map((b) => [...b.querySelectorAll<HTMLElement>(HEIRS)].filter(ready)).filter((l) => l.length); // 안쪽 칸부터
    const fresh = (l: HTMLElement[] = []) => l.filter((e) => !there.has(e));
    const calm = rings.map((l) => l.filter((e) => !e.matches(".btn-primary, .btn-danger") && !DECIDES.test(nameOf(e)))).find((l) => l.length);
    return nearest(called(rings[0], name))
      ?? gone.map((n) => nearest(called(fresh(rings[rings.length - 1]), n))).find(Boolean)
      ?? nearest(fresh(calm)) ?? nearest(calm);
  };

  const give = () => {
    timer = 0;
    if (!at || !lost()) return;
    if (settling() || document.querySelector(CLOSING)) { timer = window.setTimeout(give, WAIT); return; } // 옮겨 가거나 닫히는 중에는 그쪽이 자리를 정한다
    if (at.el.isConnected) {
      if (ready(at.el)) at.el.focus({ preventScroll: true });
      else if (said?.isConnected && !said.value && ready(said) && !coarse()) { passed = true; said.focus({ preventScroll: true }); }
      return; // 아직 잠겨 있으면 풀릴 때 다시 온다
    }
    passed = true;
    const to = heir(at);
    if (to) to.focus({ preventScroll: true });
    else focusPageTitle();
  };

  document.addEventListener("focusin", (e) => { if ((e.target as Element).matches(":focus-visible")) note(e.target as Element); });
  document.addEventListener("pointerdown", () => { at = null; }, true);
  document.addEventListener("keydown", (e) => {
    if (e.repeat && passed) { e.preventDefault(); return; } // 누르고 있던 글쇠가 이어받은 단추까지 누르지 않는다
    passed = false;
    note(document.activeElement);
    if (!at || (e.key !== "Enter" && e.key !== " ")) return;
    there = new WeakSet(at.boxes[at.boxes.length - 1]?.querySelectorAll(HEIRS));
    said = at.boxes.slice(0, 3).flatMap((b) => [...b.querySelectorAll<HTMLInputElement>(PROSE)]).find((f) => f.value);
  }, true);
  new MutationObserver(() => {
    if (at && !timer && (lost() || document.activeElement?.matches(":disabled"))) timer = window.setTimeout(give, WAIT);
  }).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["disabled"] });
}
