#!/usr/bin/env node
// 4.30.0 (ADR 050): 글자 대비(WCAG 1.4.3)를 직접 잰다. axe 는 바탕이 그러데이션이면 「미판정」으로 남기는데, 이 화면의 판 · 단추 · 사이드바는 모두 금속 그러데이션이다.
//   글자마다 뒤에 깔린 바탕을 차례로 겹치고, 그러데이션은 가장 불리한 색으로 친다. --hover 는 손을 댄 모습(:hover)을 모두 켠 채로 잰다.
// 예) node scripts/shots/contrast.mjs [--kind desktop,mobile] [--hover] [--only desk] [--dist <빌드 폴더>]
import path from "node:path";
import { SIZES, parseArgs, serveDist, launch, newContext, openScreen, screensFor } from "./rig.mjs";

const o = parseArgs(process.argv.slice(2), { kind: "desktop,mobile" });

/** 페이지 안에서 돈다. 기준에 못 미치는 글자를 돌려준다 */
function faintText(hover) {
  if (hover) {
    const rules = [];
    const walk = (list) => {
      for (const r of list) {
        if (r instanceof CSSMediaRule && !matchMedia(r.conditionText).matches) continue;
        if (r.cssRules?.length) walk(r.cssRules);
        if (r.selectorText?.includes(":hover")) rules.push(`${r.selectorText.replaceAll(":hover", ".is-hovered")}{${r.style.cssText}}`);
      }
    };
    for (const s of document.styleSheets) walk(s.cssRules);
    document.head.append(Object.assign(document.createElement("style"), { textContent: rules.join("\n") }));
    document.querySelectorAll("body *").forEach((e) => e.classList.add("is-hovered"));
  }
  const rgba = (t) => { const [r, g, b, a = 1] = (t.match(/[\d.]+/g) ?? []).map(Number); return [r, g, b, a]; };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const light = (c) => [0.2126, 0.7152, 0.0722].reduce((sum, k, i) => { const v = c[i] / 255; return sum + k * (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); }, 0);
  const ratio = (a, b) => { const [hi, lo] = [light(a), light(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
  /** 글자 뒤에 올 수 있는 바탕색들. 글자를 실제로 덮는 조상만 센다(1px 선에 매달린 눈금 글자의 바탕은 그 선이 아니다).
      아직 내려 보지 않아 스크롤 칸 밖에 있는 글자는, 칸 안으로 끌어왔을 때의 자리에서 잰다 */
  const grounds = (el, { x, y }) => {
    const chain = [];
    for (let e = el; e; e = e.parentElement) {
      const b = e.getBoundingClientRect();
      const under = b.left <= x && x <= b.right && b.top <= y && y <= b.bottom;
      const scrolls = !under && /auto|scroll/.test(getComputedStyle(e).overflow);
      if (scrolls) { x = Math.min(b.right, Math.max(b.left, x)); y = Math.min(b.bottom, Math.max(b.top, y)); }
      if (e === el || under || scrolls) chain.unshift(e);
    }
    let set = [[255, 255, 255, 1]];
    for (const e of chain) {
      const s = getComputedStyle(e);
      set = set.map((g) => over(rgba(s.backgroundColor), g));
      const stops = s.backgroundImage.includes("gradient") ? [...s.backgroundImage.matchAll(/rgba?\([^)]+\)/g)].map((m) => rgba(m[0])) : [];
      if (stops.length) set = [...new Map(set.flatMap((g) => stops.map((c) => over(c, g))).map((c) => [c.map(Math.round).join(), c])).values()].slice(0, 40);
    }
    return set;
  };
  const out = [];
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = texts.nextNode(); n; n = texts.nextNode()) {
    const el = n.parentElement;
    if (!n.nodeValue.trim() || el.closest("svg, script, style, option, .sr-only, :disabled, [aria-disabled=true]")) continue; // 쓸 수 없는 단추는 기준에서 빠진다
    const r = document.createRange();
    r.selectNodeContents(n);
    const box = r.getBoundingClientRect(), s = getComputedStyle(el);
    let shown = 1;
    for (let e = el; e; e = e.parentElement) shown *= Number(getComputedStyle(e).opacity);
    if (box.width < 2 || box.height < 2 || s.visibility === "hidden" || shown < 0.05) continue;
    const ink = rgba(s.color), px = parseFloat(s.fontSize), need = px >= 24 || (px >= 18.66 && Number(s.fontWeight) >= 700) ? 3 : 4.5;
    ink[3] *= shown;
    const worst = grounds(el, { x: box.left + box.width / 2, y: box.top + box.height / 2 }).map((g) => [ratio(over(ink, g), g), g]).sort((a, b) => a[0] - b[0])[0];
    if (worst[0] < need - 0.005) out.push({ ratio: worst[0].toFixed(2), ink: ink.slice(0, 3).join(" "), on: worst[1].slice(0, 3).map(Math.round).join(" "), text: n.nodeValue.trim().slice(0, 24) });
  }
  return out;
}

const { server, url } = await serveDist(o.dist ? path.resolve(o.dist) : undefined);
const browser = await launch();
const found = new Map();
let screens = 0;
try {
  for (const kind of String(o.kind).split(",")) for (const s of screensFor(kind, o.only)) {
    const ctx = await newContext(browser, { size: SIZES[kind], theme: "light", session: s.session !== false, scenario: s.scenario });
    const { page } = await openScreen(ctx, url, s);
    for (const f of await page.evaluate(faintText, !!o.hover)) {
      const key = `${f.ink} / ${f.on}`, g = found.get(key) ?? { ...f, n: 0, on: f.on, screens: new Set() };
      g.n++;
      g.screens.add(`${kind}:${s.name}`);
      found.set(key, g);
    }
    screens++;
    await ctx.close();
  }
} finally { await browser.close(); server.close(); }
for (const g of [...found.values()].sort((a, b) => b.n - a.n)) console.log(`${g.ratio}  글자 ${g.ink}  바탕 ${g.on}  ${g.n}건  「${g.text}」  ${[...g.screens].slice(0, 4).join(" ")}`);
console.log(`화면 ${screens}개 · 기준에 못 미치는 글자 ${[...found.values()].reduce((n, g) => n + g.n, 0)}건${o.hover ? " (손을 댄 모습)" : ""}`);
process.exit(found.size ? 1 : 0);
