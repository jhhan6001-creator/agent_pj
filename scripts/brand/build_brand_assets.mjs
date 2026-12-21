// Platform 1.0.3 · EASYTEM 에셋 팩 → 대시보드·PWA·Connect·Slack 래스터 에셋 생성기
//
// 원본: assets/brand/source/*.svg (사용자 제공 RD-AX_Design_Asset_Pack)
// 결과물은 저장소에 커밋한다. 로고가 바뀔 때만 다시 실행한다 (서버·팀원 PC에서는 실행할 필요 없음).
//
// 실행 (저장소 루트):
//   npx -y -p playwright@1 node scripts/brand/build_brand_assets.mjs
//   (Chromium 이 없으면 먼저 npx playwright install chromium)
//
// 생성물
//   dashboard/public/  favicon.svg · favicon.ico(16·32) · icon-192/512 · icon-maskable-512 · apple-touch-icon(180)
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

let browser;
async function render(html, w, h, { transparent = false, bg = BG } = {}) {
  const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  await page.setContent(`<!doctype html><html><head><style>
    @font-face { font-family: "Pretendard Variable"; src: url("file://${join(ROOT, "dashboard/node_modules/pretendard/dist/web/variable/woff2/PretendardVariable.woff2")}") format("woff2"); font-weight: 45 920; }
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

async function main() {
  browser = await chromium.launch();
  const darkSquare = symbolSvg({ bg: BG_DARK, rx: 28 });
  const logoColor = svgText("easytem-logo-horizontal-color.svg");

  console.log("대시보드 · PWA");
  mkdirSync(join(PUB, "brand"), { recursive: true });
  for (const f of ["easytem-logo-horizontal-darkbg.svg", "easytem-logo-horizontal-mono-white.svg", "easytem-symbol-square-darkbg.svg", "easytem-symbol-square-color.svg"]) {
    copyFileSync(join(SRC, f), join(PUB, "brand", f));
  }
  // 어두운 화면 위 투명 배경 심볼(바는 흰색) — 모바일 헤더용
  write(join(PUB, "brand/easytem-symbol-ondark.svg"), Buffer.from(symbolSvg({ pad: 0 })));
  write(join(PUB, "favicon.svg"), Buffer.from(symbolSvg({ bars: INK, bg: BG, rx: 24, pad: 0.02 })));
  const fav = [];
  for (const size of [16, 32, 48]) fav.push({ size, buf: await render(img(tightSymbolLess(BG, INK), size, size), size, size, { transparent: true }) });
  write(join(PUB, "favicon.ico"), ico(fav));
  for (const size of [192, 512]) write(join(PUB, `icon-${size}.png`), await render(img(symbolSvg({ bars: INK, bg: BG, rx: 0, pad: 0.06 }), size, size), size, size));
  write(join(PUB, "icon-maskable-512.png"), await render(img(symbolSvg({ bars: INK, bg: BG, rx: 0, pad: 0.2 }), 512, 512), 512, 512));
  write(join(PUB, "apple-touch-icon.png"), await render(img(symbolSvg({ bars: INK, bg: BG, rx: 0, pad: 0.1 }), 180, 180), 180, 180));
  write(join(PUB, "og-image.png"), await render(`
    <div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:44px">
      ${img(logoColor, 640, 118)}
      <div style="font-size:34px;font-weight:500;letter-spacing:-0.01em;color:#4A5561">RD-AX · 선행연구팀 연구·실행 관제 플랫폼</div>
    </div>
    <div style="position:absolute;left:0;right:0;bottom:0;height:8px;background:${TEAL}"></div>`, 1200, 630));
  // iOS 시작 화면 (세로) — index.html 의 apple-touch-startup-image 와 같은 목록
  for (const [w, h] of SPLASH) {
    const lw = Math.round(w * 0.56);
    write(join(PUB, `splash/splash-${w}x${h}.png`), await render(
      `<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center">${img(logoColor, lw, Math.round(lw * 96 / 520))}</div>`, w, h));
  }

  console.log("Connect");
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
    <div style="position:absolute;inset:0;padding:28px 18px;display:flex;flex-direction:column;gap:18px">
      ${img(symbolSvg({}), 64, 64, "margin-left:-6px")}
      <div style="font-size:19px;font-weight:700;letter-spacing:-0.01em;line-height:1.2">RD-AX<br>Connect</div>
      <div style="font-size:11px;color:#A1A1AA;line-height:1.5">선행연구팀 개인 PC 연동</div>
      <div style="margin-top:auto">${img(svgText("easytem-logo-horizontal-mono-white.svg"), 110, 20, "opacity:.55")}</div>
    </div><div style="position:absolute;left:0;top:0;bottom:0;width:3px;background:${TEAL}"></div>`, 164, 314, { bg: BG_DARK });
  write(join(CONNECT, "installer-side-164x314.png"), side);
  write(join(CONNECT, "installer-side-164x314.bmp"), await bmpFromPng(side, 164, 314));
  const header = await render(`
    <div style="position:absolute;inset:0;display:flex;align-items:center;gap:8px;padding:0 10px">
      ${img(symbolSvg({}), 40, 40, "margin-left:-4px")}
      <div style="font-size:13px;font-weight:700;line-height:1.1">RD-AX<br><span style="font-weight:500;color:#A1A1AA">Connect</span></div>
    </div>`, 150, 57, { bg: BG_DARK });
  write(join(CONNECT, "installer-header-150x57.png"), header);
  write(join(CONNECT, "installer-header-150x57.bmp"), await bmpFromPng(header, 150, 57));

  console.log("Slack");
  write(join(ROOT, "assets/brand/slack-bot-512.png"), await render(img(symbolSvg({ bg: BG_DARK, rx: 0, pad: 0.08 }), 512, 512), 512, 512, { bg: BG_DARK }));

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

export const SPLASH = [[1290, 2796], [1179, 2556], [1170, 2532], [1125, 2436], [828, 1792], [750, 1334]];

main().catch((e) => { console.error(e); process.exit(1); });
