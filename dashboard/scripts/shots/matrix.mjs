#!/usr/bin/env node
// 4.12.1 (계획안 14.2): 캡처 매트릭스(화면 × 크기 × 테마 × 환경). 기본 48장 × 두 테마 + 밝은 판 추가 조건 24장 = 120장.
// 예) node scripts/shots/matrix.mjs --out .shots/pr7 [--themes dark,light] [--extra]
import fs from "node:fs";
import path from "node:path";
import { DASH, SIZES, parseArgs, serveDist, launch, newContext, openScreen, screensFor, ensureDir } from "./rig.mjs";
import { EXTRA } from "./screens.mjs";

const o = parseArgs(process.argv.slice(2), { themes: "dark,light", out: path.join(DASH, ".shots", "matrix") });
const out = path.resolve(o.out);
const { server, url } = await serveDist(o.dist ? path.resolve(o.dist) : undefined);
const browser = await launch();
const rows = [];
async function shot(label, kind, size, s, cond) {
  const ctx = await newContext(browser, { size, theme: cond.theme, font: cond.font, reducedMotion: cond.reducedMotion, forcedColors: cond.forcedColors, scale: cond.scale || 1, session: s.session !== false, scenario: s.scenario });
  const { page, errors, info } = await openScreen(ctx, url, s, { freeze: !cond.reducedMotion });
  let reducedTransparency = null;
  if (cond.reducedTransparency) {
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-transparency", value: "reduce" }] });
    reducedTransparency = await page.evaluate(() => matchMedia("(prefers-reduced-transparency: reduce)").matches);
  }
  const file = path.join(ensureDir(path.join(out, label, cond.theme, `${size.width}x${size.height}`)), `${s.name}.png`);
  await page.screenshot({ path: file, animations: cond.reducedMotion ? "allow" : "disabled", caret: "hide" });
  rows.push({ screen: s.name, label, theme: cond.theme, size: `${size.width}x${size.height}`, overflow: info.overflowDoc || info.overflowMain, consoleErrors: errors.length, errors,
    reducedTransparency: reducedTransparency === null ? undefined : (reducedTransparency ? "확인" : "미검증") });
  await ctx.close();
}
try {
  for (const theme of String(o.themes).split(",")) for (const kind of ["desktop", "mobile"]) for (const s of screensFor(kind)) await shot("base", kind, SIZES[kind], s, { theme });
  if (o.extra !== "false") for (const x of EXTRA) {
    for (const s of screensFor(x.kind, x.screens.join(","))) await shot(x.label, x.kind, x.size, s, { theme: "light", ...x });
    if (x.mobileScreens) for (const s of screensFor("mobile", x.mobileScreens.join(","))) await shot(x.label, "mobile", SIZES.mobile, s, { theme: "light", ...x });
  }
} finally { await browser.close(); server.close(); }
fs.writeFileSync(path.join(ensureDir(out), "matrix.json"), JSON.stringify(rows, null, 2));
console.log(`매트릭스 ${rows.length}장, 가로 넘침 ${rows.filter((r) => r.overflow).length} → ${out}`);
