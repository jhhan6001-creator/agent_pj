#!/usr/bin/env node
// 4.12.1 (계획안 14.1 「impeccable 화면 검사」): 리그가 합성 응답으로 화면을 다 그린 뒤, 판 고정 impeccable 을 --cdp 로 붙여 검사한다.
//   한 번에 페이지 하나만 열어 둔다(--target 이 한 페이지만 고르고, 가려진 페이지는 대비 픽셀 검사를 건너뛰기 때문).
//   화면 검사는 소스 주석을 읽지 않는다. 예외는 요소의 data-impeccable-ignore="<규칙>" 과 DESIGN.md 사유.
// 예) npm --prefix dashboard run shots:impeccable -- --theme light [--kind desktop,mobile] [--only desk] [--measure ".light-edge"]
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { DASH, SIZES, parseArgs, serveDist, launch, freePort, newContext, openScreen, screensFor, ensureDir } from "./rig.mjs";

const o = parseArgs(process.argv.slice(2), { theme: "light", kind: "desktop,mobile", out: path.join(DASH, ".shots", "impeccable") });
const port = await freePort();
const { server, url } = await serveDist();
const browser = await launch({ cdpPort: port });
const wrapper = path.join(DASH, "scripts", "impeccable-scan.mjs");
const totals = {}; let failed = 0;
try {
  for (const theme of String(o.theme).split(",")) for (const kind of String(o.kind).split(",")) {
    const size = SIZES[kind];
    for (const s of screensFor(kind, o.only)) {
      const ctx = await newContext(browser, { size, theme, session: s.session !== false, scenario: s.scenario });
      const { page } = await openScreen(ctx, url, s, { freeze: true });
      // 주소의 고유 조각: 화면마다 붙인 질의 문자열로 한 페이지만 고른다
      const tag = `shot=${theme}-${kind}-${s.name}-${Date.now()}`;
      await page.evaluate((t) => history.replaceState(null, "", `${location.pathname}?${t}${location.hash}`), tag);
      const args = ["--json", "--cdp", `127.0.0.1:${port}`, "--target", tag];
      if (o.measure) args.push("--element", String(o.measure));
      const r = spawnSync(process.execPath, [wrapper, ...args], { cwd: DASH, encoding: "utf8" });
      if (r.status === 1) { failed++; console.error(`검사 실패: ${s.name} ${r.stderr.slice(0, 300)}`); }
      let found = [];
      try { found = JSON.parse(r.stdout || "[]"); } catch { found = []; }
      const file = path.join(ensureDir(path.join(path.resolve(o.out), theme, `${size.width}x${size.height}`)), `${s.name}.json`);
      fs.writeFileSync(file, JSON.stringify(found, null, 2));
      for (const f of found) { const id = f.antipattern || f.rule || f.id; totals[id] = (totals[id] || 0) + 1; }
      await ctx.close();
    }
  }
} finally { await browser.close(); server.close(); }
fs.writeFileSync(path.join(ensureDir(path.resolve(o.out)), "summary.json"), JSON.stringify(totals, null, 2));
console.log("impeccable 화면 검사 규칙별 건수:", totals);
process.exit(failed ? 1 : 0);
