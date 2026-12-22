#!/usr/bin/env node
// 4.12.1 (계획안 11.0 · 14.2): 화면 캡처. 예) node scripts/shots/capture.mjs --themes dark,light --out .shots/head [--dist <dir>] [--only desk,team] [--kind desktop|mobile]
import fs from "node:fs";
import path from "node:path";
import { DASH, SIZES, parseArgs, serveDist, launch, newContext, openScreen, screensFor, ensureDir } from "./rig.mjs";

const o = parseArgs(process.argv.slice(2), { themes: "dark", out: path.join(DASH, ".shots", "head"), kind: "desktop,mobile", scale: "1" });
const out = path.resolve(o.out);
const { server, url } = await serveDist(o.dist ? path.resolve(o.dist) : undefined);
const browser = await launch();
const matrix = [];
try {
  for (const theme of String(o.themes).split(",")) {
    for (const kind of String(o.kind).split(",")) {
      const size = SIZES[kind];
      for (const s of screensFor(kind, o.only)) {
        const ctx = await newContext(browser, { size, theme, scale: +o.scale, session: s.session !== false, scenario: s.scenario });
        const { page, errors, info } = await openScreen(ctx, url, s);
        const file = path.join(ensureDir(path.join(out, theme, `${size.width}x${size.height}`)), `${s.name}.png`);
        await page.screenshot({ path: file, fullPage: false, animations: "disabled", caret: "hide" });
        matrix.push({ screen: s.name, theme, size: `${size.width}x${size.height}`, overflow: info.overflowDoc || info.overflowMain, consoleErrors: errors.length, errors, pretendard: info.pretendard, file: path.relative(out, file) });
        await ctx.close();
        process.stdout.write(".");
      }
    }
  }
} finally {
  await browser.close();
  server.close();
}
fs.writeFileSync(path.join(ensureDir(out), "matrix.json"), JSON.stringify(matrix, null, 2));
const over = matrix.filter((m) => m.overflow);
console.log(`\n캡처 ${matrix.length}장 → ${out}  (가로 넘침 ${over.length}${over.length ? ": " + over.map((m) => `${m.theme}/${m.size}/${m.screen}`).join(", ") : ""})`);
const bad = matrix.filter((m) => m.consoleErrors);
if (bad.length) {
  console.log(`확인 실패 ${bad.length}장\n` + bad.map((m) => `  ${m.size}/${m.screen}: ${m.errors.slice(0, 3).join(" | ")}`).join("\n"));
  process.exitCode = 1;
}
