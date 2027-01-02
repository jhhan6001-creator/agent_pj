// Platform 1.0.3 · EASYTEM 에셋 팩 → 대시보드·PWA·Connect·Slack 래스터 에셋 생성기
//
// 원본: assets/brand/source/*.svg (사용자 제공 RD-AX_Design_Asset_Pack · 회사 로고)
//       dashboard/src/components/fx/AxMark.tsx · icons/AxIcons.tsx (4.30.0 · AX 표시와 아이콘. 화면이 쓰는 부품을 그대로 그려 파일로 만든다)
// 결과물은 저장소에 커밋한다. 로고나 아이콘이 바뀔 때만 다시 실행한다 (서버·팀원 PC에서는 실행할 필요 없음).
//
// 실행 (저장소 루트, dashboard 에서 npm ci 를 마친 뒤):
//   npx -y -p playwright@1 node scripts/brand/build_brand_assets.mjs [--only marks,dashboard,connect,slack]
//   (Chromium 이 없으면 먼저 npx playwright install chromium)
//
// 생성물
//   marks      assets/brand/ax/*.svg(AX 표시 5종) · dashboard/public/favicon.svg · brand/agents/*.svg(8) · brand/tracks/*.svg(5)
//   dashboard  dashboard/public/  favicon.ico(16·32·48) · icon-192/512 · icon-maskable-512 · apple-touch-icon(180)
//                      og-image.png(1200×630) · splash/*.png(iOS 시작 화면 6종) · brand/*.svg(로고)
//   assets/brand/connect/  app.ico(16·24·32·48·64·256) · tray/tray-<상태>-<light|dark>.ico(16·20·24·32) 8벌
//                          toast-48.png · toast-96.png · installer-side-164x314.(bmp|png) · installer-header-150x57.(bmp|png)
//   assets/brand/slack-bot-512.png
import { createRequire } from "node:module";
import { mkdirSync, readFileSync, writeFileSync, copyFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const SRC = join(ROOT, "assets/brand/source");
const PUB = join(ROOT, "dashboard/public");
const CONNECT = join(ROOT, "assets/brand/connect");
// 4.16.0 밝은 화면 전환(계획안 10.14 · 11.7): 대시보드 · PWA 그림은 차가운 흰 바탕 + 색 기호(바는 남색 그대로).
// Connect 트레이 · 설치 그림 · Slack 봇은 어두운 바탕 + 흰 바를 유지한다(BG_DARK).
const BG = "#F5F8FA";
const BG_DARK = "#09090B";
const INK = "#211554";
const TEAL = "#01B2BA";
const PARTS = ["marks", "dashboard", "connect", "slack"];
const only = process.argv.includes("--only") ? process.argv[process.argv.indexOf("--only") + 1].split(",") : PARTS;
if (only.some((p) => !PARTS.includes(p))) { console.error(`--only 는 ${PARTS.join(" · ")} 중에서 고른다`); process.exit(1); }

const svgText = (name) => readFileSync(join(SRC, name), "utf8");
const dataUri = (svg) => `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`;

// 심볼 안쪽 도형만 꺼낸다 (정사각 SVG 의 <g transform=...> 내부, 128 좌표계)
const SYMBOL_INNER = svgText("easytem-symbol-square-color.svg").match(/<g[\s\S]*<\/g>/)[0];
function symbolSvg({ bars = "#FFFFFF", bg = null, rx = 28, pad = 0, dot = null, dotRing = null, dim = 1 } = {}) {
  // pad: 0~0.3 바깥 여백 비율 (maskable 아이콘은 0.2 이상)
  const inner = SYMBOL_INNER.replaceAll("#211554", bars);
  const s = 1 - pad * 2;
  const t = 64 - 64 * s;
  const dotSvg = dot ? `<circle cx="104" cy="104" r="20" fill="${dot}" ${dotRing ? `stroke="${dotRing}" stroke-width="8"` : ""}/>` : "";
  const mask = dot && !dotRing ? `<mask id="m"><rect width="128" height="128" fill="#fff"/><circle cx="104" cy="104" r="28" fill="#000"/></mask>` : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">${mask}
    ${bg ? `<rect width="128" height="128" rx="${rx}" fill="${bg}"/>` : ""}
    <g transform="translate(${t} ${t}) scale(${s})" opacity="${dim}" ${mask ? 'mask="url(#m)"' : ""}>${inner}</g>${dotSvg}</svg>`;
}
// 작은 크기(트레이·16px)용: 여백 없이 가로를 꽉 채운 심볼 + 오른쪽 위 상태 점 (Teal 사각과 겹치지 않게 위쪽)
function tightSymbolSvg({ bars, dot, dim = 1 }) {
  // 원본 도형 x 2..192, y 21..86 → 가로 190 을 128 에 맞춘다
  const inner = SYMBOL_INNER.replace(/<g[^>]*>/, "").replace(/<\/g>$/, "").replaceAll("#211554", bars);
  const k = 124 / 190;
  const y = 64 - ((21 + 86) / 2) * k;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
    <mask id="m"><rect width="128" height="128" fill="#fff"/><circle cx="107" cy="21" r="27" fill="#000"/></mask>
    <g mask="url(#m)" opacity="${dim}"><g transform="translate(${2 - 2 * k} ${y + 8}) scale(${k})">${inner}</g></g>
    <circle cx="107" cy="21" r="20" fill="${dot}"/></svg>`;
}

// ---- 4.30.0 · AX 표시와 에이전트 · 트랙 표시 (ADR 050) ----
// 화면의 부품(AxMark · AxIcons)을 묶어 그대로 그린다 → 화면과 파일의 그림이 어긋나지 않는다.
// 색 이름은 dashboard/src/styles/design-tokens.css 의 밝은 판 값이다(파일은 CSS 변수를 못 읽으므로 값으로 적는다).
const C = { ink: "#111922", mute: "#3B434E", line: "#D2D8DF", plate: "#FFFFFF", light: "#0C959C", teal: "#097C82", glow: "#A3E9EE" };
let kit;
function parts() {
  if (kit) return kit;
  const { buildSync } = require(join(ROOT, "dashboard/node_modules/esbuild"));
  const src = `export { AxMark } from "./src/components/fx/AxMark"; export { agentIcon, TRACK_ICON } from "./src/lib/workIcons";
    export { createElement as h } from "react"; export { renderToStaticMarkup as html } from "react-dom/server";`;
  const js = buildSync({ stdin: { contents: src, resolveDir: join(ROOT, "dashboard"), loader: "ts" }, bundle: true, write: false, format: "cjs", platform: "node", jsx: "automatic" }).outputFiles[0].text;
  const mod = { exports: {} };
  new Function("module", "exports", "require", js)(mod, mod.exports, require);
  return (kit = mod.exports);
}
/** 화면 부품의 안쪽 선만 꺼내 색을 값으로 바꾼다. 광점만 light 로 칠한다 */
const lines = (markup, light) => markup.replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, "")
  .replace(/<(circle|path)([^>]*class="[^"]*(?:axi-s|fill-accent)[^"]*"[^>]*)>/g, (_, tag, rest) => `<${tag}${rest.replace(' fill="currentColor"', "")} fill="${light}">`)
  .replace(/ (?:class|style)="[^"]*"/g, "").replace(/><\/(?:path|circle|rect|ellipse|line)>/g, "/>");
const vb = (w, h, body) => `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" fill="none">${body}</svg>\n`;
/** AX 표시. small = 24px 이하에서 쓰는 굵은 그림 */
const axLines = (small, stroke, light) => { const { AxMark, h, html } = parts();
  return `<g stroke="${stroke}" stroke-width="${small ? 3 : 2.7}" stroke-linecap="round" stroke-linejoin="round">${lines(html(h(AxMark, { size: small ? 24 : 48 })), light)}</g>`; };
/** 청록 판 위의 AX(32 격자). 왼쪽 메뉴 명판 · 브라우저 탭과 같은 모양 */
const axPlate = (small) => `<rect width="32" height="32" rx="8" fill="${C.teal}"/><g transform="translate(4 4)">${axLines(small, "#FFFFFF", C.glow)}</g>`;
/** 흰 판 위의 아이콘(32 격자). 화면의 AgentMark · KindMark 와 같은 모양 */
const kindPlate = (Icon) => { const { h, html } = parts();
  return `<rect x="0.5" y="0.5" width="31" height="31" rx="9" fill="${C.plate}" stroke="${C.line}"/><g transform="translate(6.4 6.4) scale(0.8)" stroke="${C.mute}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">${lines(html(h(Icon, {})), C.light)}</g>`; };
const AGENTS = ["researcher", "strategist", "planner", "hw_eng", "fw_eng", "me_eng", "pmo_wbs", "ppt_builder"];
function marks() {
  console.log("AX 표시 · 에이전트 · 트랙");
  const { agentIcon, TRACK_ICON } = parts();
  const ax = join(ROOT, "assets/brand/ax");
  write(join(ax, "ax-mark.svg"), vb(24, 24, axLines(false, C.ink, C.light)));
  write(join(ax, "ax-mark-small.svg"), vb(24, 24, axLines(true, C.ink, C.light)));
  write(join(ax, "ax-mark-mono.svg"), vb(24, 24, axLines(false, C.ink, C.ink)));
  write(join(ax, "ax-mark-reverse.svg"), vb(24, 24, axLines(false, "#FFFFFF", C.glow)));
  write(join(ax, "ax-plate.svg"), vb(32, 32, axPlate(false)));
  write(join(PUB, "favicon.svg"), vb(32, 32, axPlate(true)));
  for (const id of AGENTS) write(join(PUB, `brand/agents/${id}.svg`), vb(32, 32, kindPlate(agentIcon(id))));
  for (const [id, Icon] of Object.entries(TRACK_ICON)) write(join(PUB, `brand/tracks/${id}.svg`), vb(32, 32, kindPlate(Icon)));
}

let browser;
// 시작 페이지(about:blank)에서는 file:// 글꼴을 읽지 못한다 → 글꼴을 문서 안에 넣는다
let fontCss = "";
const font = () => (fontCss ||= `@font-face { font-family: "Pretendard Variable"; src: url("data:font/woff2;base64,${readFileSync(join(ROOT, "dashboard/node_modules/pretendard/dist/web/variable/woff2/PretendardVariable.woff2")).toString("base64")}") format("woff2"); font-weight: 45 920; }`);
async function render(html, w, h, { transparent = false, bg = BG } = {}) {
  const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  await page.setContent(`<!doctype html><html><head><style>
    ${/>[^<>]*[가-힣A-Za-z]/.test(html) ? font() : ""}
    html,body{margin:0;width:${w}px;height:${h}px;overflow:hidden;${transparent ? "background:transparent" : `background:${bg}`}}
    body{font-family:"Pretendard Variable",sans-serif;color:${bg === BG ? "#111922" : "#FAFAFA"}}
    </style></head><body>${html}</body></html>`, { waitUntil: "load" });
  await page.evaluate(() => document.fonts.ready);
  const buf = await page.screenshot({ type: "png", omitBackground: transparent });
  await page.close();
  return buf;
}
const img = (svg, w, h, style = "") => `<img src="${dataUri(svg)}" style="display:block;width:${w}px;height:${h}px;${style}">`;

// ---- ICO (PNG 내장, Windows Vista+) ----
function ico(pngs) {
  const n = pngs.length;
  const head = Buffer.alloc(6 + 16 * n);
  head.writeUInt16LE(0, 0); head.writeUInt16LE(1, 2); head.writeUInt16LE(n, 4);
  let off = head.length;
  pngs.forEach(({ size, buf }, i) => {
    const e = 6 + 16 * i;
    head.writeUInt8(size >= 256 ? 0 : size, e); head.writeUInt8(size >= 256 ? 0 : size, e + 1);
    head.writeUInt8(0, e + 2); head.writeUInt8(0, e + 3);
    head.writeUInt16LE(1, e + 4); head.writeUInt16LE(32, e + 6);
    head.writeUInt32LE(buf.length, e + 8); head.writeUInt32LE(off, e + 12);
    off += buf.length;
  });
  return Buffer.concat([head, ...pngs.map((p) => p.buf)]);
}
// ---- 24bit BMP (NSIS·Inno 설치기 이미지) ----
async function bmpFromPng(png, w, h) {
  const page = await browser.newPage();
  const rgba = await page.evaluate(async ({ b64, w, h }) => {
    const im = new Image(); im.src = `data:image/png;base64,${b64}`; await im.decode();
    const c = document.createElement("canvas"); c.width = w; c.height = h;
    const x = c.getContext("2d"); x.drawImage(im, 0, 0);
    return Array.from(x.getImageData(0, 0, w, h).data);
  }, { b64: png.toString("base64"), w, h });
  await page.close();
  const rowSize = Math.ceil((w * 3) / 4) * 4;
  const data = Buffer.alloc(rowSize * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const s = ((h - 1 - y) * w + x) * 4; const d = y * rowSize + x * 3;
    data[d] = rgba[s + 2]; data[d + 1] = rgba[s + 1]; data[d + 2] = rgba[s];
  }
  const hdr = Buffer.alloc(54);
  hdr.write("BM", 0); hdr.writeUInt32LE(54 + data.length, 2); hdr.writeUInt32LE(54, 10);
  hdr.writeUInt32LE(40, 14); hdr.writeInt32LE(w, 18); hdr.writeInt32LE(h, 22);
  hdr.writeUInt16LE(1, 26); hdr.writeUInt16LE(24, 28); hdr.writeUInt32LE(data.length, 34);
  hdr.writeInt32LE(2835, 38); hdr.writeInt32LE(2835, 42);
  return Buffer.concat([hdr, data]);
}

const write = (p, b) => { mkdirSync(dirname(p), { recursive: true }); writeFileSync(p, b); console.log("  ", p.replace(ROOT + "/", "")); };

// 4.30.0 · 공유 링크 미리보기: 회사 로고 → 제품 이름 → 과제 계기판(지금 볼 곳에만 광점 하나). 색은 화면과 같은 토큰을 읽는다
const TOKENS = () => readFileSync(join(ROOT, "dashboard/src/styles/design-tokens.css"), "utf8");
function ogHtml(logo) {
  const X = 88, W = 1200 - X * 2, Y = 512, STOPS = 7, AT = 4;
  const x = (i) => X + 9 + ((W - 9) * i) / STOPS; // 첫 점의 왼쪽 끝이 로고 · 판과 한 줄에 선다
  const dot = (i) => `<i style="position:absolute;left:${x(i) - 9}px;top:${Y - 9}px;width:18px;height:18px;border-radius:50%;box-sizing:border-box;${i < AT
    ? "background:rgb(var(--c-accent-700))" : "background:rgb(var(--c-canvas));border:3px solid rgb(var(--c-line-control))"}"></i>`;
  return `<style>${TOKENS()}</style>
    <div style="position:absolute;left:${X - 11}px;top:84px">${img(logo, 292, 54)}</div>
    <div style="position:absolute;left:${X}px;top:232px;display:flex;align-items:center;gap:28px">
      ${img(vb(32, 32, axPlate(false)), 104, 104)}
      <div style="font-size:88px;font-weight:700;letter-spacing:-0.025em;line-height:1;color:rgb(var(--c-fg-strong))">선행연구팀 AX</div>
    </div>
    <div style="position:absolute;left:${X + 132}px;top:360px;font-size:34px;font-weight:450;letter-spacing:-0.005em;color:rgb(var(--c-fg-muted))">연구 · 실행 관제 플랫폼</div>
    <div style="position:absolute;left:${X + 4}px;top:${Y - 5}px;width:${W - 30}px;height:10px;border-radius:5px;background:rgb(var(--c-line))"></div>
    <div style="position:absolute;left:${X + 4}px;top:${Y - 5}px;width:${x(AT) - X - 4}px;height:10px;border-radius:5px;background:var(--light-course)"></div>
    ${Array.from({ length: STOPS }, (_, i) => (i === AT ? "" : dot(i))).join("")}
    <i style="position:absolute;left:${x(AT) - 17}px;top:${Y - 17}px;width:34px;height:34px;border-radius:50%;background:rgb(var(--c-accent-led));box-shadow:0 0 0 12px rgb(var(--c-accent-led) / 0.18)"></i>
    <svg style="position:absolute;left:${X + W - 18}px;top:${Y - 23}px" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="rgb(var(--c-fg-subtle))" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round"><path d="M5 21V4.5M5 5.25h12.5l-2.75 4 2.75 4H5"/></svg>`;
}

async function dashboard() {
  console.log("대시보드 · PWA");
  const logoColor = svgText("easytem-logo-horizontal-color.svg");
  mkdirSync(join(PUB, "brand"), { recursive: true });
  for (const f of ["easytem-logo-horizontal-darkbg.svg", "easytem-logo-horizontal-mono-white.svg", "easytem-symbol-square-darkbg.svg", "easytem-symbol-square-color.svg"]) {
    copyFileSync(join(SRC, f), join(PUB, "brand", f));
  }
  // 4.16.1 PR-8: 어두운 화면용 심볼(easytem-symbol-ondark.svg)은 만들지 않는다(밝은 판 하나)
  // 4.30.0: 브라우저 탭(16 ~ 32px)은 AX 판을 쓴다. 회사 기호는 옆으로 길어 16px 에서 점 다섯 개로 뭉개진다. 28px 보다 큰 자리(홈 화면 아이콘 · 시작 화면)는 회사 기호 · 로고 그대로다
  const fav = [];
  for (const size of [16, 32, 48]) fav.push({ size, buf: await render(img(vb(32, 32, axPlate(size <= 32)), size, size), size, size, { transparent: true }) });
  write(join(PUB, "favicon.ico"), ico(fav));
  for (const size of [192, 512]) write(join(PUB, `icon-${size}.png`), await render(img(symbolSvg({ bars: INK, bg: BG, rx: 0, pad: 0.06 }), size, size), size, size));
  write(join(PUB, "icon-maskable-512.png"), await render(img(symbolSvg({ bars: INK, bg: BG, rx: 0, pad: 0.2 }), 512, 512), 512, 512));
  write(join(PUB, "apple-touch-icon.png"), await render(img(symbolSvg({ bars: INK, bg: BG, rx: 0, pad: 0.1 }), 180, 180), 180, 180));
  write(join(PUB, "og-image.png"), await render(ogHtml(logoColor), 1200, 630));
  // iOS 시작 화면 (세로) — index.html 의 apple-touch-startup-image 와 같은 목록.
  // 로고 크기와 자리는 index.html 의 첫 로딩(#boot svg: 폭 min(260px, 60vw), 화면 가운데)과 같다 → 이어서 뜰 때 로고가 튀지 않는다.
  // 상태 표시줄(style=default)만큼 웹 화면이 아래에서 시작하므로 그 절반만큼 내린다
  for (const [w, h, dpr, bar] of SPLASH) {
    const lw = Math.round(Math.min(260 * dpr, w * 0.6));
    write(join(PUB, `splash/splash-${w}x${h}.png`), await render(
      `<div style="position:absolute;inset:${bar * dpr}px 0 0;display:flex;align-items:center;justify-content:center">${img(logoColor, lw, Math.round(lw * 96 / 520))}</div>`, w, h));
  }
}

async function connect() {
  console.log("Connect");
  const darkSquare = symbolSvg({ bg: BG_DARK, rx: 28 });
  const app = [];
  for (const size of [16, 24, 32, 48, 64, 256]) app.push({ size, buf: await render(img(size <= 32 ? tightSymbolLess(BG_DARK) : darkSquare, size, size), size, size, { transparent: true }) });
  write(join(CONNECT, "app.ico"), ico(app));
  const STATES = { connected: "#01B2BA", working: "#73B956", attention: "#E94F45", disconnected: "#71717A" };
  const THEMES = { light: "#211554", dark: "#FFFFFF" };
  for (const [state, dot] of Object.entries(STATES)) for (const [theme, bars] of Object.entries(THEMES)) {
    const svg = tightSymbolSvg({ bars, dot, dim: state === "disconnected" ? 0.5 : 1 });
    const pngs = [];
    for (const size of [16, 20, 24, 32]) pngs.push({ size, buf: await render(img(svg, size, size), size, size, { transparent: true }) });
    write(join(CONNECT, `tray/tray-${state}-${theme}.ico`), ico(pngs));
    write(join(CONNECT, `tray/preview/tray-${state}-${theme}-32.png`), pngs[3].buf);
  }
  for (const size of [48, 96]) write(join(CONNECT, `toast-${size}.png`), await render(img(darkSquare, size, size), size, size, { transparent: true }));
  const side = await render(`
    <div style="position:absolute;inset:0;padding:26px 18px;display:flex;flex-direction:column;gap:14px;background:linear-gradient(180deg,#F5F8FA 0%,#EDF3F7 100%)">
      ${img(vb(32, 32, axPlate(false)), 52, 52)}
      <div style="font-size:19px;font-weight:700;letter-spacing:-0.015em;line-height:1.18;color:#111922">RD-AX<br><span style="color:#097C82">Connect</span></div>
      <div style="font-size:11px;color:#4C5663;line-height:1.5">선행연구팀 개인 PC ·<br>GD-Link 보드 연동</div>
      <div style="margin-top:auto;padding-top:12px;border-top:1px solid #D2D8DF">${img(svgText("easytem-logo-horizontal-color.svg"), 112, 21)}</div>
    </div><div style="position:absolute;left:0;top:0;bottom:0;width:3px;background:#0C959C"></div><div style="position:absolute;right:0;top:0;bottom:0;width:1px;background:#D2D8DF"></div>`, 164, 314, { bg: BG });
  write(join(CONNECT, "installer-side-164x314.png"), side);
  write(join(CONNECT, "installer-side-164x314.bmp"), await bmpFromPng(side, 164, 314));
  const header = await render(`
    <div style="position:absolute;inset:0;display:flex;align-items:center;gap:9px;padding:0 12px;background:#F5F8FA;border-bottom:1px solid #D2D8DF">
      ${img(vb(32, 32, axPlate(true)), 34, 34)}
      <div style="font-size:13px;font-weight:700;line-height:1.15;color:#111922">RD-AX<br><span style="font-weight:600;color:#097C82">Connect</span></div>
    </div>`, 150, 57, { bg: BG });
  write(join(CONNECT, "installer-header-150x57.png"), header);
  write(join(CONNECT, "installer-header-150x57.bmp"), await bmpFromPng(header, 150, 57));
}

async function slack() {
  console.log("Slack");
  write(join(ROOT, "assets/brand/slack-bot-512.png"), await render(img(symbolSvg({ bg: BG_DARK, rx: 0, pad: 0.08 }), 512, 512), 512, 512, { bg: BG_DARK }));
}

async function main() {
  if (only.includes("marks")) marks();
  if (only.every((p) => p === "marks")) return;
  browser = await chromium.launch();
  if (only.includes("dashboard")) await dashboard();
  if (only.includes("connect")) await connect();
  if (only.includes("slack")) await slack();
  await browser.close();
}

// 16~32px 용: 둥근 사각 배경(선택) + 가로를 꽉 채운 심볼, 상태 점 없음
function tightSymbolLess(bg = null, bars = "#FFFFFF") {
  const inner = SYMBOL_INNER.replace(/<g[^>]*>/, "").replace(/<\/g>$/, "").replaceAll("#211554", bars);
  const padX = bg ? 10 : 2;
  const k = (128 - padX * 2) / 190;
  const y = 64 - ((21 + 86) / 2) * k;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
    ${bg ? `<rect width="128" height="128" rx="24" fill="${bg}"/>` : `<rect width="128" height="128" rx="24" fill="${BG_DARK}"/>`}
    <g transform="translate(${padX - 2 * k} ${y}) scale(${k})">${inner}</g></svg>`;
}

// [가로, 세로, 배율, 상태 표시줄 높이(pt)]
export const SPLASH = [[1290, 2796, 3, 59], [1179, 2556, 3, 59], [1170, 2532, 3, 47], [1125, 2436, 3, 44], [828, 1792, 2, 48], [750, 1334, 2, 20]];

main().catch((e) => { console.error(e); process.exit(1); });
