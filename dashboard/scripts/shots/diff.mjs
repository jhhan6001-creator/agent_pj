#!/usr/bin/env node
// 4.12.1 (계획안 11.0 · 14.3): 두 캡처 묶음의 픽셀 차이. pixelmatch threshold 0.1, includeAA false.
// 예) node scripts/shots/diff.mjs --base .shots/base --head .shots/head [--max 0.005]
import fs from "node:fs";
import path from "node:path";
import { PNG } from "pngjs";
import pixelmatch from "pixelmatch";
import { DASH, parseArgs, ensureDir } from "./rig.mjs";

const o = parseArgs(process.argv.slice(2), { base: path.join(DASH, ".shots", "base"), head: path.join(DASH, ".shots", "head"), max: "0" });
const base = path.resolve(o.base), head = path.resolve(o.head);
const waivers = JSON.parse(fs.readFileSync(path.join(DASH, "scripts", "shots", "waivers.json"), "utf8")).waivers || [];
const files = [];
(function walk(d) { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, e.name); if (e.isDirectory()) walk(p); else if (e.name.endsWith(".png")) files.push(path.relative(head, p)); } })(head);
const rows = []; let fail = 0;
for (const f of files.sort()) {
  const bp = path.join(base, f);
  if (!fs.existsSync(bp)) { rows.push({ file: f, ratio: null, note: "기준 없음" }); continue; }
  const a = PNG.sync.read(fs.readFileSync(bp)), b = PNG.sync.read(fs.readFileSync(path.join(head, f)));
  if (a.width !== b.width || a.height !== b.height) { rows.push({ file: f, ratio: 1, note: "크기 다름" }); fail++; continue; }
  const d = new PNG({ width: a.width, height: a.height });
  const n = pixelmatch(a.data, b.data, d.data, a.width, a.height, { threshold: 0.1, includeAA: false });
  const ratio = n / (a.width * a.height);
  const [theme, size, name] = f.split(path.sep); const screen = name.replace(/\.png$/, "");
  const w = waivers.find((x) => x.screen === screen && x.theme === theme && (!x.size || x.size === size));
  const limit = w ? w.maxRatio : +o.max;
  const ok = ratio <= limit;
  if (!ok) fail++;
  if (n) fs.writeFileSync(path.join(ensureDir(path.join(head, "_diff", theme, size)), name), PNG.sync.write(d));
  rows.push({ file: f, pixels: n, ratio: +ratio.toFixed(5), ok, waiver: w?.reason });
}
const report = path.join(head, "report.html");
fs.writeFileSync(report, `<!doctype html><meta charset="utf-8"><title>캡처 차이</title><table border=1 cellpadding=4><tr><th>화면<th>차이 픽셀<th>비율<th>통과<th>예외 사유</tr>${rows.map((r) => `<tr><td>${r.file}<td>${r.pixels ?? "-"}<td>${r.ratio ?? "-"}<td>${r.ok === false ? "아니오" : "예"}<td>${r.waiver || r.note || ""}</tr>`).join("")}</table>`);
fs.writeFileSync(path.join(head, "diff.json"), JSON.stringify(rows, null, 2));
console.log(`비교 ${rows.length}장, 기준 넘음 ${fail}장 → ${report}`);
process.exit(fail ? 1 : 0);
