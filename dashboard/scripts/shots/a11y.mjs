#!/usr/bin/env node
// 4.12.1 (계획안 14.1): axe-core 를 페이지에 넣어 WCAG 2.2 AA 검사. 결과 .shots/a11y/<테마>/<크기>/<화면>.json
// 예) node scripts/shots/a11y.mjs --theme light [--kind desktop,mobile] [--only desk]
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { DASH, SIZES, parseArgs, serveDist, launch, newContext, openScreen, screensFor, ensureDir } from "./rig.mjs";

const require = createRequire(import.meta.url);
const axeSource = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const o = parseArgs(process.argv.slice(2), { theme: "light", kind: "desktop,mobile", out: path.join(DASH, ".shots", "a11y") });
const { server, url } = await serveDist(o.dist ? path.resolve(o.dist) : undefined);
const browser = await launch();
// 검사기가 잘못 세는 것. 달력 칸의 「30」과 칸 이름 「2026년 11월 30일」은 같은 날인데, 낱말을 「30일」로 묶어 서로 다른 말로 본다
const KNOWN = { "label-content-name-mismatch": /^<td aria-labelledby="fc-dom-/ };
const summary = { violations: 0, incomplete: 0, known: 0, screens: [] };
try {
  for (const theme of String(o.theme).split(",")) for (const kind of String(o.kind).split(",")) {
    const size = SIZES[kind];
    for (const s of screensFor(kind, o.only)) {
      const ctx = await newContext(browser, { size, theme, session: s.session !== false, scenario: s.scenario });
      const { page } = await openScreen(ctx, url, s);
      await page.addScriptTag({ content: axeSource });
      const r = await page.evaluate(() => window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } }));
      for (const v of r.violations) if (KNOWN[v.id]) { const left = v.nodes.filter((n) => !KNOWN[v.id].test(n.html)); summary.known += v.nodes.length - left.length; v.nodes = left; }
      r.violations = r.violations.filter((v) => v.nodes.length);
      const file = path.join(ensureDir(path.join(path.resolve(o.out), theme, `${size.width}x${size.height}`)), `${s.name}.json`);
      fs.writeFileSync(file, JSON.stringify({ violations: r.violations, incomplete: r.incomplete.map(({ id, nodes }) => ({ id, nodes: nodes.length })) }, null, 2));
      const v = r.violations.reduce((n, x) => n + x.nodes.length, 0);
      summary.violations += v; summary.incomplete += r.incomplete.length;
      summary.screens.push({ screen: s.name, theme, size: `${size.width}x${size.height}`, violations: v, rules: r.violations.map((x) => x.id) });
      await ctx.close();
    }
  }
} finally { await browser.close(); server.close(); }
fs.writeFileSync(path.join(ensureDir(path.resolve(o.out)), "summary.json"), JSON.stringify(summary, null, 2));
console.log(`axe 위반 ${summary.violations}건(미판정 ${summary.incomplete}, 검사기 오류로 뺀 것 ${summary.known}) → ${o.out}`);
process.exit(summary.violations ? 1 : 0);
