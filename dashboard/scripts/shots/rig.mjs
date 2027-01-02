// 4.12.1 (ADR 041, 계획안 14.2): 화면 캡처 리그 공통부.
//   - dist 를 내장 http 서버로 띄우고 /api/** 는 합성 응답(fixtures), /ws/events 는 고정 이벤트 묶음으로 답한다.
//   - 시계 2026-12-21 09:00 KST(월요일 아침), timezone Asia/Seoul, locale ko-KR.
//   - 브라우저는 내려받지 않는다: CHROMIUM_PATH 환경 변수 또는 `npx playwright install chromium` 으로 받은 것을 쓴다.
//   - 실제 팀원 이름 · 연구 원문 · 메일 주소를 캡처에 넣지 않는다(합성 자료만).
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { SCREENS } from "./screens.mjs";

export const DASH = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
export const NOW = "2026-12-21T09:00:00+09:00";
export const SIZES = { desktop: { width: 1440, height: 900 }, mobile: { width: 390, height: 844 } };

export function parseArgs(argv, defaults = {}) {
  const o = { ...defaults };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith("--")) continue;
    const k = a.slice(2);
    const next = argv[i + 1];
    if (next === undefined || next.startsWith("--")) o[k] = true; else { o[k] = next; i++; }
  }
  return o;
}

const MIME = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png",
  ".webp": "image/webp", ".ico": "image/x-icon", ".json": "application/json", ".woff2": "font/woff2", ".woff": "font/woff", ".txt": "text/plain" };

/** dist 를 정적으로 내보내는 서버. 주소의 경로가 파일이 아니면 index.html. */
export function serveDist(distDir = path.join(DASH, "dist")) {
  if (!fs.existsSync(path.join(distDir, "index.html"))) throw new Error(`dist 가 없습니다: ${distDir} (npm run build 먼저)`);
  const server = http.createServer((req, res) => {
    const u = new URL(req.url, "http://x");
    let p = path.normalize(path.join(distDir, decodeURIComponent(u.pathname)));
    if (!p.startsWith(distDir)) { res.writeHead(403); res.end(); return; }
    if (!fs.existsSync(p) || fs.statSync(p).isDirectory()) p = path.join(distDir, "index.html");
    res.writeHead(200, { "content-type": MIME[path.extname(p)] || "application/octet-stream" });
    fs.createReadStream(p).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve({ server, url: `http://127.0.0.1:${server.address().port}` })));
}

export function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => resolve(port)); });
    s.on("error", reject);
  });
}

export async function launch({ cdpPort, headless = true } = {}) {
  const { chromium } = await import("playwright-core");
  const executablePath = process.env.CHROMIUM_PATH || undefined;
  const args = ["--font-render-hinting=none", "--disable-lcd-text", "--force-color-profile=srgb"];
  if (cdpPort) args.push(`--remote-debugging-port=${cdpPort}`);
  try {
    return await chromium.launch({ executablePath, headless, args });
  } catch (e) {
    throw new Error(`Chromium 을 열 수 없습니다. CHROMIUM_PATH 를 지정하거나 \`npx playwright install chromium\` 으로 받으세요. (${e.message.split("\n")[0]})`);
  }
}

/** 기본 자료(fixtures/*.json)에 상황별 자료(scenarios/<이름>.json)를 앞에 얹는다: member · empty · denied · slow. 없으면 팀장 정상 */
function loadFixtures(scenario) {
  const dir = path.join(DASH, "scripts", "shots", "fixtures");
  const files = fs.readdirSync(dir).filter((x) => x.endsWith(".json")).sort().map((f) => path.join(dir, f));
  if (scenario && scenario !== "lead") {
    const f = path.join(dir, "scenarios", `${scenario}.json`);
    if (!fs.existsSync(f)) throw new Error(`상황 자료가 없습니다: ${scenario}`);
    files.unshift(f);
  }
  const routes = []; const ws = [];
  for (const f of files) {
    const j = JSON.parse(fs.readFileSync(f, "utf8"));
    for (const r of j.routes || []) routes.push({ re: new RegExp(r.path), method: (r.method || "GET").toUpperCase(), status: r.status || 200, body: r.body, type: r.type || "", delayMs: r.delayMs || 0 });
    ws.push(...(j.ws || []));
  }
  return { routes, ws };
}

/** 새 문맥: 크기 · 시계 · 언어 · 합성 응답 · 실시간 이벤트. */
export async function newContext(browser, { size, theme, font, reducedMotion, forcedColors, scale = 1, session = true, scenario = "" }) {
  const ctx = await browser.newContext({
    viewport: size, deviceScaleFactor: scale, locale: "ko-KR", timezoneId: "Asia/Seoul",
    reducedMotion: reducedMotion ? "reduce" : "no-preference", forcedColors: forcedColors ? "active" : "none",
    isMobile: size.width < 768, hasTouch: size.width < 768, colorScheme: theme === "light" ? "light" : "dark",
  });
  await ctx.clock.install({ time: new Date(NOW) });
  await ctx.addInitScript(([t, f]) => {
    try { localStorage.setItem("rdax.theme", t); if (f) localStorage.setItem("rdax.fontSize", "large"); } catch { /* ignore */ }
  }, [theme, font === "large"]);
  const fx = loadFixtures(scenario);
  await ctx.route("**/api/**", async (route) => {
    const req = route.request();
    const u = new URL(req.url());
    if (!session && /\/api\/(auth\/)?me$/.test(u.pathname)) return route.fulfill({ status: 401, json: { detail: "login required" } });
    const hit = fx.routes.find((r) => r.method === req.method() && r.re.test(u.pathname));
    if (hit) {
      if (hit.delayMs) await new Promise((r) => { setTimeout(r, hit.delayMs).unref(); });
      return route.fulfill(hit.type ? { status: hit.status, contentType: hit.type, body: hit.body } : { status: hit.status, json: hit.body }).catch(() => {}); // 늦은 응답은 화면이 먼저 닫힐 수 있다
    }
    // 모르는 GET 은 빈 목록, 쓰기 요청은 빈 성공. 화면이 깨지지 않을 만큼만 답한다
    if (req.method() === "GET") return route.fulfill({ status: 200, json: /s$|list|events|people|members|documents/.test(u.pathname) ? [] : {} });
    return route.fulfill({ status: 200, json: { ok: true } });
  });
  if (ctx.routeWebSocket) await ctx.routeWebSocket(/\/ws\/events/, (ws) => { for (const e of fx.ws) ws.send(JSON.stringify(e)); });
  return ctx;
}

/** 비교용: 애니메이션 · 전환 0초, 입력 커서 · 스크롤바 숨김. */
export const FREEZE_CSS = `*, *::before, *::after { animation-duration: 0s !important; animation-delay: 0s !important; transition-duration: 0s !important; transition-delay: 0s !important; caret-color: transparent !important; }
::-webkit-scrollbar { display: none !important; } * { scrollbar-width: none !important; }`;

/** 화면을 열고 다 그려질 때까지 기다린다. 넘침 · 콘솔 오류 · 글꼴 확인 결과를 돌려준다. */
export async function chooseProjectView(page, name) {
  const picker = page.getByRole("combobox", { name: "과제 화면", exact: true });
  if (await picker.isVisible()) {
    const option = picker.locator("option").filter({ hasText: name }).first();
    await picker.selectOption(await option.getAttribute("value"), { timeout: 4000 });
  } else {
    await page.getByRole("tablist", { name: "과제 화면" }).getByRole("tab", { name }).first().click({ timeout: 4000 });
  }
}

export async function openScreen(ctx, baseUrl, screen, { freeze = true } = {}) {
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error" && !(screen.expect || []).some((x) => m.text().includes(x))) errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  if (screen.boot) await page.route("**/assets/*.js", (r) => r.abort());
  await page.goto(`${baseUrl}/${screen.hash ? `#${screen.hash}` : ""}`, { waitUntil: "domcontentloaded" });
  if (freeze) await page.addStyleTag({ content: FREEZE_CSS });
  await page.waitForLoadState("networkidle", { timeout: screen.scenario === "slow" ? 1500 : 30000 }).catch(() => {});
  await page.evaluate(() => document.fonts.ready).catch(() => {});
  for (const step of screen.steps || []) {
    if (step.projectView) await chooseProjectView(page, step.projectView).catch(() => errors.push("과제 화면 선택 실패: " + step.projectView));
    if (step.click) await page.getByText(step.click, { exact: false }).first().click({ timeout: 4000 }).catch(() => errors.push(`step click 실패: ${step.click}`));
    // 4.30.0: 구역 목록(SubNav). 넓으면 세로 목록의 탭, 좁으면 고르기 하나다
    if (step.section) {
      const tab = page.locator(`[role=tab]:has-text("${step.section}")`).first(), pick = page.locator(`select:has(option:text("${step.section}"))`).first();
      const go = async () => ((await tab.isVisible()) ? tab.click({ timeout: 4000 }) : pick.selectOption({ value: await pick.locator(`option:text("${step.section}")`).first().getAttribute("value") }, { timeout: 4000 }));
      await go().catch(() => errors.push(`step section 실패: ${step.section}`));
    }
    if (step.fill) await page.locator(step.fill[0]).first().fill(step.fill[1], { timeout: 4000 }).catch(() => errors.push(`step fill 실패: ${step.fill[0]}`)); // 4.85.0
    if (step.press) await page.keyboard.press(step.press);
    if (step.selector) await page.locator(step.selector).first().click({ timeout: 4000 }).catch(() => errors.push(`step selector 실패: ${step.selector}`));
    await page.waitForTimeout(step.wait ?? 150);
  }
  if (screen.ready) await page.locator(screen.ready).first().waitFor({ timeout: 5000 }).catch(() => errors.push(`준비 선택자 없음: ${screen.ready}`));
  await page.clock.runFor(1000).catch(() => {});
  // 4.19.0: 빈 화면을 성공으로 세지 않는다. 화면마다 있어야 할 제목 · 첫 행동을 확인한다
  for (const sel of screen.must || []) {
    if (!(await page.locator(sel).first().isVisible().catch(() => false))) errors.push(`필수 요소 없음: ${sel}`);
  }
  if (!screen.boot && !screen.must && !(await page.locator("h1, h2, [role=dialog]").first().isVisible().catch(() => false))) errors.push("제목 없음(빈 화면)");
  const info = await page.evaluate(() => {
    const doc = document.documentElement;
    const main = document.querySelector("main");
    return {
      overflowDoc: doc.scrollWidth > window.innerWidth,
      overflowMain: !!main && main.scrollWidth > main.clientWidth + 1,
      pretendard: document.fonts.check("15px 'Pretendard Variable'"),
      theme: doc.dataset.theme,
    };
  });
  return { page, errors, info };
}

export function screensFor(kind, filter) {
  const list = SCREENS[kind] || [];
  if (!filter) return list;
  const set = new Set(String(filter).split(","));
  return list.filter((s) => set.has(s.name));
}

export function ensureDir(p) { fs.mkdirSync(p, { recursive: true }); return p; }
