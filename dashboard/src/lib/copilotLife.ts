/**
 * Platform 4.51.0 — AX 코파일럿 단추를 살아 있는 비서처럼 움직인다(styles/copilot-alive.css).
 * 단추에 data-mood(hello · idle · breathe · work · hop · squish)를, 조리개에 data-blink 를 붙였다 뗀다.
 * 숨쉬기 · 눈 깜빡임 · 두리번거림은 9 ~ 15초 · 4 ~ 9초 · 11 ~ 19초마다 한 번씩만, 탭이 가려져 있거나 움직임 줄이기면 하지 않는다.
 */
import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { prefersReducedMotion } from "./motion";

export type CopilotMood = "hello" | "idle" | "breathe" | "work" | "hop" | "squish";

const rand = (a: number, b: number) => a + Math.random() * (b - a);
/** 이 탭에서 인사를 한 번 했는가 */
let greeted = false;

export function useCopilotLife(btn: RefObject<HTMLButtonElement | null>, { sending, answers, compact, open }: { sending: boolean; answers: number; compact: boolean; open: boolean }) {
  const lastAnswers = useRef(answers);
  const lastCompact = useRef(compact);
  const until = useRef(0); // 잠깐 쓰는 표정(hop · squish · hello)이 끝나는 시각

  const sendingNow = useRef(sending);
  sendingNow.current = sending;
  const base = (): CopilotMood => (sendingNow.current ? "work" : "idle");
  const flash = (mood: CopilotMood, ms: number) => {
    const el = btn.current; if (!el || prefersReducedMotion()) return;
    el.dataset.mood = mood; until.current = performance.now() + ms;
    window.setTimeout(() => { if (performance.now() >= until.current - 5 && btn.current) btn.current.dataset.mood = base(); }, ms);
  };

  // 기본 표정: 답을 쓰기 시작하면 끄덕이고, 쉬는 동안은 가만히 있다(숨쉬기는 아래에서 가끔)
  useEffect(() => {
    const el = btn.current; if (!el) return;
    if (performance.now() >= until.current) el.dataset.mood = sending ? "work" : "idle";
  }, [sending, btn]); // eslint-disable-line react-hooks/exhaustive-deps

  // 처음 나타날 때 한 번 인사. 첫 그림보다 먼저 붙여야 단추가 한 번 보였다 사라지지 않는다
  useLayoutEffect(() => {
    if (greeted) return; greeted = true;
    flash("hello", 900);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // 새 답이 오면 한 번 깡충 뛰고 조리개가 셔터를 닫았다 연다
  useEffect(() => {
    if (answers > lastAnswers.current) flash("hop", 760);
    lastAnswers.current = answers;
  }, [answers]); // eslint-disable-line react-hooks/exhaustive-deps

  // 이름표를 접거나 펼 때 몸을 살짝 움츠렸다 편다
  useEffect(() => {
    if (compact !== lastCompact.current) flash("squish", 300);
    lastCompact.current = compact;
  }, [compact]); // eslint-disable-line react-hooks/exhaustive-deps

  // 눈 깜빡임 · 두리번거림. 창이 열려 있거나 답을 쓰는 동안은 쉰다
  useEffect(() => {
    if (open || sending) return;
    let blinkT = 0, lookT = 0, backT = 0, breatheT = 0, alive = true;
    const eye = () => btn.current?.querySelector<HTMLElement>(".cop-eye");
    const quiet = () => document.hidden || prefersReducedMotion() || !btn.current || btn.current.matches(":hover");
    const blink = () => {
      if (!alive) return;
      const e = eye();
      if (e && !quiet()) {
        e.dataset.blink = ""; window.setTimeout(() => { delete e.dataset.blink; }, 150);
        if (Math.random() < 0.25) window.setTimeout(() => { e.dataset.blink = ""; window.setTimeout(() => { delete e.dataset.blink; }, 130); }, 320); // 가끔 두 번
      }
      blinkT = window.setTimeout(blink, rand(4000, 9000));
    };
    const look = () => {
      if (!alive) return;
      const e = eye();
      if (e && !quiet() && !e.style.transform) {
        const dx = Math.random() < 0.7 ? -2.6 : 2.2, dy = rand(-1.2, 1.2); // 대개 화면 쪽(왼쪽)을 본다
        e.style.transform = `translate(${dx}px, ${dy.toFixed(1)}px)`;
        backT = window.setTimeout(() => { if (!btn.current?.matches(":hover")) e.style.transform = ""; delete e.dataset.look; }, rand(700, 1300));
        e.dataset.look = "";
      }
      lookT = window.setTimeout(look, rand(11000, 19000));
    };
    const breathe = () => {
      if (!alive) return;
      if (!quiet() && performance.now() >= until.current) flash("breathe", 7300);
      breatheT = window.setTimeout(breathe, rand(9000, 15000));
    };
    breatheT = window.setTimeout(breathe, rand(3000, 6000));
    blinkT = window.setTimeout(blink, rand(2500, 5000));
    lookT = window.setTimeout(look, rand(7000, 12000));
    return () => { alive = false; window.clearTimeout(blinkT); window.clearTimeout(lookT); window.clearTimeout(backT); window.clearTimeout(breatheT); };
  }, [open, sending, btn]);
}
