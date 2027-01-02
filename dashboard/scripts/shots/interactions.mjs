// 4.19.0: 조작 검사. 화면 캡처로는 보이지 않는 것(초점 복귀 · 빠른 재열기 · 고정 폭 · 가로 넘침 · 전송 의도)을 합성 자료로 확인한다.
//   node scripts/shots/interactions.mjs [--only 이름,이름] [--dist 경로]
import fs from "node:fs";
import path from "node:path";
import { DASH, chooseProjectView, launch, newContext, parseArgs, serveDist } from "./rig.mjs";

const args = parseArgs(process.argv.slice(2));
const { server, url } = await serveDist(args.dist ? path.resolve(args.dist) : path.join(DASH, "dist"));
const browser = await launch();
const PC = { width: 1440, height: 900 };
const PHONE = { width: 390, height: 844 };

/** routes = { 주소식: 응답 | 상태 번호 | (요청) => 응답 } 는 합성 자료보다 먼저 답한다 */
async function open(size, { hash = "home", scenario = "", init, reducedMotion, forcedColors, font, stream, routes = {} } = {}) {
  const ctx = await newContext(browser, { size, theme: "light", scenario, reducedMotion, forcedColors, font });
  for (const [re, reply] of Object.entries(routes)) {
    await ctx.route((u) => new RegExp(re).test(u.pathname), (r) => {
      const a = typeof reply === "function" ? reply(r.request()) : reply;
      return r.fulfill(typeof a === "number" ? { status: a, json: { detail: "합성 오류" } } : { json: a });
    });
  }
  if (stream) await ctx.addInitScript(fakeStream);
  if (init) await ctx.addInitScript(init);
  const page = await ctx.newPage();
  const errors = [];
  const chats = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => { if (/\/api\/copilot\/chat$/.test(r.url())) chats.push(r.postDataJSON()); });
  await page.goto(`${url}/#${hash}`, { waitUntil: "domcontentloaded" });
  await page.waitForLoadState("networkidle", { timeout: 8000 }).catch(() => {});
  await page.locator("[data-copilot-open]").first().waitFor({ timeout: 8000 });
  return { ctx, page, errors, chats };
}
/** 변의 길이가 모두 다른 상자 하나짜리 GLB */
function boxGlb() {
  const pos = new Float32Array(24), idx = new Uint16Array([0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 4, 5, 0, 5, 1, 2, 3, 7, 2, 7, 6, 0, 2, 6, 0, 6, 4, 1, 5, 7, 1, 7, 3]);
  for (let i = 0; i < 8; i++) pos.set([i & 1 ? 40 : 0, i & 2 ? 10 : 0, i & 4 ? 22 : 0], i * 3);
  const bin = Buffer.concat([Buffer.from(pos.buffer), Buffer.from(idx.buffer)]);
  let json = JSON.stringify({ asset: { version: "2.0" }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0, name: "top" }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 }, indices: 1 }] }], buffers: [{ byteLength: bin.length }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 96 }, { buffer: 0, byteOffset: 96, byteLength: 72 }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 8, type: "VEC3", min: [0, 0, 0], max: [40, 10, 22] }, { bufferView: 1, componentType: 5123, count: 36, type: "SCALAR" }] });
  json = json.padEnd(Math.ceil(json.length / 4) * 4);
  const u32 = (...n) => Buffer.from(new Uint32Array(n).buffer);
  return Buffer.concat([u32(0x46546c67, 2, 28 + json.length + bin.length), u32(json.length, 0x4e4f534a), Buffer.from(json), u32(bin.length, 0x004e4942), bin]);
}
/** 코파일럿 답변을 검사에서 한 조각씩 흘려보낸다: window.__chat[i].push(event, data) · close() */
function fakeStream() {
  window.__chat = [];
  const real = window.fetch;
  window.fetch = (u, o) => {
    if (!String(u).endsWith("/api/copilot/chat")) return real(u, o);
    let c;
    const e = { body: JSON.parse(o.body), aborted: false, close: () => c.close(), push: (ev, d) => c.enqueue(new TextEncoder().encode(`event: ${ev}\ndata: ${JSON.stringify(d)}\n\n`)) };
    window.__chat.push(e);
    o.signal?.addEventListener("abort", () => { e.aborted = true; try { c.error(new DOMException("stop", "AbortError")); } catch { /* 이미 끝남 */ } });
    return Promise.resolve(new Response(new ReadableStream({ start: (x) => { c = x; } }), { headers: { "Content-Type": "text/event-stream" } }));
  };
}
/** 합성 자료의 한 응답을 꺼낸다. 검사에서 한 칸만 바꿔 쓸 때 */
const FIX = (file, route) => JSON.parse(fs.readFileSync(path.join(DASH, "scripts", "shots", "fixtures", `${file}.json`), "utf8")).routes.find((r) => r.path === route).body;
/** 화면에서 실행한다: 새 줄이 가운뎃점으로 시작하거나 숫자와 단위가 갈라진 글을 모은다 */
function tornLines() {
  const unit = /^(?:°C|℃|[µμmknpMG]?(?:m|g|s|A|V|W|F|H|Ω|L|Hz|Pa|Ah|Wh|cd)|cm|dB|J|N|K|lx|lm|sr|rpm|%p?)(?![A-Za-z0-9])/;
  const block = (n) => { let e = n.parentElement; while (e && getComputedStyle(e).display === "inline") e = e.parentElement; return e; };
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2 && e.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !e.closest("svg, .sr-only, [aria-hidden=true], [inert]"); };
  const range = document.createRange(), out = [];
  const at = (n, i) => { range.setStart(n, i); range.setEnd(n, i + 1); return range.getClientRects()[0]; };
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let prev = null;
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const t = n.data;
    if (!t.trim() || !n.parentElement || !seen(n.parentElement)) continue;
    const b = block(n);
    for (const m of t.matchAll(/·|(?<=\d )\S+/g)) {
      if (m[0] !== "·" && !unit.test(m[0])) continue;
      const r = at(n, m.index);
      let k = m.index - 1;
      while (k >= 0 && /\s/.test(t[k])) k--;
      const q = k >= 0 ? at(n, k) : prev?.b === b ? at(prev.n, prev.k) : null;
      if (r?.width && q && r.top > q.bottom - 4) out.push(t.replace(/\s+/g, " ").trim().slice(0, 40));
    }
    prev = { n, b, k: t.trimEnd().length - 1 };
  }
  return out;
}
/** 보이는 말이 읽어 주는 이름에 없는 단추(WCAG 2.5.3). 말로 누르는 사람은 보이는 말을 부른다 */
const unsaidWords = () => {
  const words = (t) => (t ?? "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  return [...document.querySelectorAll(":is(button, a[href], [role=button], [role=tab])[aria-label]")].filter((e) => e.checkVisibility() && words(e.innerText) && !` ${words(e.getAttribute("aria-label"))} `.includes(` ${words(e.innerText)} `))
    .map((e) => `${e.innerText.trim().replace(/\s+/g, " ").slice(0, 30)} ≠ ${e.getAttribute("aria-label").slice(0, 40)}`);
};
const active = (page, max = 30) => page.evaluate((n) => {
  const a = document.activeElement;
  return !a || a === document.body ? "body" : a.hasAttribute("data-copilot-open") ? "copilot-open" : `${a.tagName}:${(a.getAttribute("aria-label") || a.textContent || "").trim().slice(0, n)}`;
}, max);
/** 정한 시간을 기다린 뒤, 아직 움직이는 것이 있으면 멈출 때까지 더 기다린다. 바쁜 PC 에서 움직이는 중간을 재지 않는다. 끝없이 도는 표시는 세지 않는다 */
const rest = async (page, ms) => {
  await page.waitForTimeout(ms);
  await page.waitForFunction(() => !document.getAnimations().some((a) => a.playState === "running" && a.effect?.getComputedTiming().endTime < 5000), null, { polling: 30, timeout: 2000 }).catch(() => {});
};
/** 창이 화면에서 빠질 때까지 기다린다. 초점은 빠진 다음 박자에 돌아오므로 어디든 설 때까지 함께 기다린다 */
const gone = async (box) => {
  await box.waitFor({ state: "detached", timeout: 4000 }).catch(() => {});
  await box.page().waitForFunction(() => document.activeElement !== document.body, null, { timeout: 1000 }).catch(() => {});
};
const PANEL = ".copilot-panel";
const HAS_FILL = 'textarea[aria-label="코파일럿에게 보낼 말"]';

const checks = {
  async "nav"(ok) {
    const { ctx, page, errors } = await open(PC);
    const nav = page.getByRole("navigation", { name: "주 메뉴" });
    const link = (n) => nav.getByRole("link", { name: n });
    const mark = (g) => page.evaluate((g) => {
      const box = document.querySelector(`nav [role=group][aria-label="${g}"]`), m = box.querySelector("[data-nav-mark]");
      const on = box.querySelector("[aria-current=page]")?.getBoundingClientRect(), r = m.getBoundingClientRect();
      return { move: m.dataset.move, shown: m.style.opacity === "1", off: on ? Math.round(Math.abs(on.top - r.top)) : -1, hits: getComputedStyle(m).pointerEvents };
    }, g);
    ok("묶음 순서: 업무, 과제, 개인 설정", (await nav.locator("[role=group]").evaluateAll((n) => n.map((x) => x.getAttribute("aria-label")))).join() === "업무,정식 과제,아이디어방,개인 설정");
    ok("첫 표시는 움직임 없음", (await mark("업무")).move === "still");
    const lefts = () => nav.locator("[data-nav-row] span.flex-1").evaluateAll((n) => n.map((x) => Math.round(x.getBoundingClientRect().left * 10 + x.getBoundingClientRect().top * 1000)).join());
    const l0 = await lefts();
    await link(/긴급/).click();
    ok("바로 옆 행은 미끄러진다", (await mark("업무")).move === "slide");
    await rest(page, 260);
    ok("행 위치에 정확히 놓인다", (await mark("업무")).off === 0, JSON.stringify(await mark("업무")));
    ok("글자 위치는 그대로", (await lefts()) === l0);
    // 화면 묶음은 처음 열 때 받아 온다. 제목이 그려진 뒤에 초점이 옮겨 가는지 본다
    await page.waitForFunction(() => document.activeElement?.tagName === "H1", null, { timeout: 3000 }).catch(() => undefined);
    ok("새 화면 제목에 초점", (await active(page)).startsWith("H1:긴급"), await active(page));
    await link(/현황 홈/).click();
    await link(/지식/).click();
    ok("먼 행은 새 자리에서 나타난다", (await mark("업무")).move === "appear" && (await mark("업무")).off === 0, JSON.stringify(await mark("업무")));
    await link(/내 설정/).click();
    ok("다른 묶음이면 원래 묶음 표시가 사라진다", !(await mark("업무")).shown && (await mark("개인 설정")).move === "appear");
    ok("선택은 한 곳", (await nav.locator("[aria-current=page]").count()) === 1); // 주 메뉴 안에서만 센다: 내 설정은 자기 목차에도 현재 구역이 있다(4.83.0 부터 바로 그려져 함께 잡혔다)
    ok("장식은 클릭을 가로채지 않는다", (await mark("업무")).hits === "none");
    for (const n of [/현황 홈/, /긴급/, /일정/, /리서치/]) await link(n).click({ noWaitAfter: true });
    await rest(page, 700);
    ok("빠르게 눌러도 마지막 화면", (await page.evaluate(() => location.hash)) === "#research" && (await mark("업무")).off === 0);
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
  },
  async "back"(ok) {
    for (const size of [PC, PHONE]) {
      const { ctx, page } = await open(size, { hash: "home" });
      const w = size.width;
      await page.setViewportSize({ width: w, height: 620 });
      const go = page.locator('[data-desk="now"]').getByRole("button", { name: "과제 계획 보기" }).first();
      await go.waitFor();
      await go.scrollIntoViewIfNeeded();
      await page.evaluate(() => { window.scrollBy(0, 90); if (!scrollY) document.body.scrollTop += 90; });
      await rest(page, 200);
      const y0 = await page.evaluate(() => Math.round(Math.max(scrollY, document.body.scrollTop)));
      await go.focus();
      const y1 = await page.evaluate(() => Math.round(Math.max(scrollY, document.body.scrollTop)));
      await go.press("Enter");
      await page.locator(".plan-wrap").waitFor();
      await rest(page, 500);
      ok(`${w}: 과제는 맨 위에서 제목 초점`, (await page.evaluate(() => Math.max(scrollY, document.body.scrollTop))) === 0 && (await active(page)).startsWith("H1:"), await active(page));
      const tab = async () => {
        const picker = page.getByRole("combobox", { name: "과제 화면", exact: true });
        return (await picker.isVisible()) ? picker.locator("option:checked").innerText()
          : page.getByRole("tablist", { name: "과제 화면" }).locator("[aria-selected=true]").innerText();
      };
      ok(`${w}: 단추가 말한 탭이 열린다`, (await tab()).includes("과제 계획"), await tab()); // 4.30.0: 과제 화면을 처음 불러오는 순간에도
      if (w > 768) await page.getByRole("button", { name: "오늘 할 일" }).click(); else await page.getByLabel("오늘 할 일로 돌아가기").click();
      await rest(page, 900);
      const y2 = await page.evaluate(() => Math.round(Math.max(scrollY, document.body.scrollTop)));
      ok(`${w}: 돌아오면 같은 스크롤`, Math.abs(y2 - y1) < 3 && y1 > 0, `${y0} ${y1} ${y2}`);
      ok(`${w}: 돌아오면 누른 행에 초점`, (await active(page, 200)).includes("과제 계획 보기"), await active(page, 200));
      await page.goForward();
      await page.locator(".plan-wrap").waitFor({ timeout: 8000 });
      ok(`${w}: 앞으로 가면 떠날 때 탭`, (await tab()).includes("과제 계획"), await tab());
      await ctx.close();
    }
    const { ctx, page } = await open(PC, { hash: "calendar" });
    await page.getByLabel("과제 필터").selectOption("P-SYN-001");
    await page.getByRole("button", { name: "다음 달" }).click();
    const t = await page.locator(".cal-title").innerText();
    const reqs = [];
    page.on("request", (r) => reqs.push(r.url()));
    await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link", { name: /일정 및 달력/ }).click();
    await rest(page, 300);
    ok("같은 메뉴를 다시 눌러도 달력을 다시 조회하지 않는다", !reqs.some((u) => /calendar/.test(u)), reqs[0]);
    await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link", { name: /VCSEL/ }).click();
    await page.locator("[data-stage-line]").waitFor();
    await page.goBack();
    await page.locator(".cal-title").waitFor();
    ok("달력 기준일과 필터 유지", (await page.locator(".cal-title").innerText()) === t && (await page.getByLabel("과제 필터").inputValue()) === "P-SYN-001");
    await ctx.close();
  },
  async "tabs"(ok) {
    for (const size of [PC, PHONE]) {
      const { ctx, page } = await open(size, { hash: "p/P-SYN-001" });
      const w = size.width;
      const picker = page.getByRole("combobox", { name: "과제 화면", exact: true });
      if (await picker.isVisible()) {
        await chooseProjectView(page, "변경 이력");
        ok("휴대폰에서 끝 화면을 바로 고른다", (await picker.inputValue()) === "history");
        ok("화면 선택 높이 44 이상", await picker.evaluate((element) => element.offsetHeight >= 44));
        await ctx.close();
        continue;
      }
      const list = page.getByRole("tablist", { name: "과제 화면" });
      await list.waitFor();
      const bar = () => list.evaluate((l) => { const m = l.querySelector(".page-tab-bar").getBoundingClientRect(), t = l.querySelector("[aria-selected=true]").getBoundingClientRect(), b = l.getBoundingClientRect();
        return { slide: l.querySelector(".page-tab-bar").dataset.slide, off: Math.round(Math.abs(m.left - t.left) + Math.abs(m.width - t.width)), seen: t.left >= b.left - 1 && t.right <= b.right + 1 }; });
      await list.getByRole("tab").nth(1).click();
      ok(`${w}: 옆 탭은 밑줄이 이동`, (await bar()).slide === "true");
      await rest(page, 60);
      ok(`${w}: 밑줄 폭과 자리 일치`, (await bar()).off <= 1, JSON.stringify(await bar()));
      await list.getByRole("tab").nth(1).press("End");
      await rest(page, 100);
      ok(`${w}: 먼 탭은 바로 놓이고 잘리지 않는다`, (await bar()).slide === "false" && (await bar()).seen && (await bar()).off <= 1, JSON.stringify(await bar()));
      ok(`${w}: 탭과 패널 연결`, await page.evaluate(() => { const t = document.querySelector('[role=tablist][aria-label="과제 화면"] [aria-selected=true]'); return document.getElementById(t.getAttribute("aria-controls"))?.getAttribute("aria-labelledby") === t.id; }));

      await ctx.close();
    }
  },
  async "press"(ok) {
    const { ctx, page } = await open(PC);
    const b = page.getByRole("button", { name: "새 과제" });
    const r = await b.boundingBox();
    await page.mouse.move(r.x + 1, r.y + r.height / 2);
    await page.mouse.down();
    await rest(page, 200);
    const d = await b.boundingBox();
    ok("누르는 동안 클릭 면적이 그대로", Math.abs(d.width - r.width) < 0.1 && Math.abs(d.height - r.height) < 0.1);
    await page.mouse.up();
    await page.getByRole("dialog").waitFor({ timeout: 2000 });
    ok("가장자리를 눌러도 실행된다", true);
    await ctx.close();

    // 4.30.0 (ADR 050): 단추 · 칩 · 둥근 단추가 모두 1px 내려앉고 크기는 그대로다. 글자 단추와 탭은 바탕만 바뀐다
    const sink = async (page, sel) => {
      const el = page.locator(`${sel} >> visible=true`).first();
      await el.evaluate((n) => n.scrollIntoView({ block: "center" }));
      await rest(page, 100);
      const a = await el.boundingBox();
      await page.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
      await page.mouse.down();
      await rest(page, 60);
      const c = await el.boundingBox();
      await page.mouse.move(1, 1); // 밖에서 손을 떼 실행하지 않는다
      await page.mouse.up();
      return [c.y - a.y, c.width - a.width, c.height - a.height].map((n) => Math.round(n * 10) / 10 + 0).join();
    };
    for (const [size, kinds] of [[PC, [[".btn-primary", "1,0,0"], [".btn-ghost", "1,0,0"], [".chip.press", "1,0,0"], ["main button.press", "1,0,0"], [".optical-orb", "1,0,0"], [".btn-quiet", "0,0,0"], ["main [role=tab]", "0,0,0"]]],
      [PHONE, [["nav .press", "1,0,0"], [".btn-ghost", "1,0,0"]]]]) {
      const w = await open(size), got = [];
      for (const [sel, want] of kinds) { const v = await sink(w.page, sel); if (v !== want) got.push(`${sel} ${v}`); }
      ok(`${size.width}: 어느 단추든 같은 느낌으로 눌린다`, !got.length, got.join(" · "));
      await w.ctx.close();
    }
  },
  /** 4.30.0: 과제 눈금. 상태 이름을 누르면 표가 걸러지고, 다른 상태로 갈아탔다가 풀어도 마지막에 누른 단추에 머문다 */
  async "gauge"(ok) {
    const { ctx, page, errors } = await open(PC, { scenario: "team-many" });
    await page.getByText("팀 전체 현황").first().click();
    const label = (t) => page.locator(".bench-label", { hasText: t }), read = () => page.locator(".bench-read").innerText();
    const count = async (t) => Number(await label(t).locator("b").innerText()), rows = () => page.locator("tbody tr[data-flip]").count();
    await label("보완 필요").waitFor({ timeout: 8000 });
    const all = await rows();
    await label("보완 필요").click();
    ok("누른 상태만 남는다", (await rows()) === (await count("보완 필요")) && (await rows()) < all, `${await rows()} / ${all}`);
    await label("엔진 실행 중").click();
    ok("다른 상태로 바로 갈아탄다", (await rows()) === (await count("엔진 실행 중")));
    await label("엔진 실행 중").click();
    await rest(page, 150);
    ok("다시 누르면 모두 보인다", (await rows()) === all);
    ok("초점은 마지막에 누른 단추에 남는다", /엔진 실행 중/.test(await active(page)), await active(page));
    ok("위 한 줄도 손을 댄 상태를 말한다", /^엔진 실행 중/.test(await read()), await read());
    await label("보완 필요").click();
    await page.getByRole("button", { name: "전체 보기" }).click();
    await page.mouse.move(700, 5);
    await rest(page, 150);
    ok("전체 보기를 누르면 걸렀던 단추로 돌아온다", /보완 필요/.test(await active(page)) && (await rows()) === all, await active(page));
    ok("손을 떼면 한 줄은 다시 전체를 말한다", /확인이 필요합니다/.test(await read()), await read());
    await label("보완 필요").click();
    await page.reload();
    await page.getByRole("button", { name: "전체 보기" }).click();
    await rest(page, 150);
    ok("거른 채 다시 들어와서 풀어도 초점을 잃지 않는다", /보완 필요/.test(await active(page)), await active(page));
    await label("정상").focus();
    await page.keyboard.press("Shift+Tab");
    ok("글쇠로 옮겨 다니면 한 줄이 따라온다", /^엔진 실행 중/.test(await read()), await read());
    // 도구가 늘어 줄이 좁아져도 상태 이름과 시각은 끝까지 읽힌다(과제 이름과 이름 목록만 줄어든다)
    await page.setViewportSize({ width: 1280, height: 900 });
    await label("보완 필요").click();
    const cut = new Set();
    for (const spot of await page.locator(".bench-label, .bench-tick").all()) {
      await spot.hover();
      for (const t of await page.evaluate(() => {
        const line = document.querySelector(".bench-read"), edge = line.getBoundingClientRect().right + 1;
        return [...line.children].filter((e) => e.getBoundingClientRect().right > edge || (!e.matches(".bench-give") && e.scrollWidth > e.clientWidth + 1)).map((e) => e.textContent);
      })) cut.add(t);
    }
    ok("좁은 창에서 걸러도 한 줄의 상태 이름과 시각이 잘리지 않는다", !cut.size, [...cut].join(", "));
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
  },
  /** 휴대폰 판단함: 주소창이 떠 있는 낮은 화면에서도 카드와 안내가 다 보이고, 판단은 5초 뒤에만 서버로 간다 */
  async "deck"(ok) {
    for (const [height, font] of [[844, ""], [664, ""], [664, "large"]]) {
      const name = `${height}${font && " 큰 글자"}`, sent = [];
      const { ctx, page, errors } = await open({ width: 390, height }, { font, scenario: "team-many", routes: { "/gate/approve$": (r) => { sent.push(r.method()); return { ok: true }; } } });
      await page.getByText("팀 전체 현황").first().click();
      await page.getByRole("button", { name: /오늘의 판단함/ }).click();
      const card = page.locator(".deck-card"), title = () => card.locator("p").first().innerText(), step = () => page.locator("[data-vaul-drawer] .num").first().innerText();
      await card.waitFor();
      await rest(page, 700);
      const cut = await page.evaluate(() => { const s = document.querySelector(".sheet-scroll"); return s.scrollHeight - s.clientHeight; });
      ok(`${name}: 카드와 안내가 잘리지 않는다`, cut <= 0, `${cut}px 가려짐`);
      const first = await title(), at = await step();
      await page.getByRole("button", { name: "승인", exact: true }).click();
      await rest(page, 600);
      ok(`${name}: 판단하면 다음 장이 올라온다`, (await title()) !== first && (await step()) !== at, `${await step()} ${await title()}`);
      await page.getByRole("button", { name: "실행 취소" }).click();
      await rest(page, 400);
      await page.clock.runFor(6000);
      ok(`${name}: 되돌리면 그 장이 돌아오고 서버로 가지 않는다`, (await title()) === first && (await step()) === at && !sent.length, `${await title()} ${sent.length}건`);
      await page.getByRole("button", { name: "승인", exact: true }).click();
      await rest(page, 600);
      const early = sent.length;
      await page.clock.runFor(6000);
      await rest(page, 200);
      ok(`${name}: 5초 안에 되돌리지 않으면 한 번만 보낸다`, early === 0 && sent.join() === "POST", `${early} / ${sent.join()}`);
      ok(`${name}: 오류 없음`, !errors.length, errors[0]);
      await ctx.close();
    }
  },
  /** 4.30.0: 한 실행의 지난 시간을 두 곳에서 보여도 늘 같은 초다(부품마다 따로 재던 때는 1초씩 어긋났다) */
  async "clock"(ok) {
    const { ctx, page } = await open(PC, { hash: "p/P-SYN-001", scenario: "runs" });
    await page.getByRole("tab", { name: "AI 분석 흐름도" }).click();
    const fact = page.locator("dl > div", { has: page.getByText("지난 시간", { exact: true }) }).first();
    await fact.waitFor({ timeout: 8000 });
    const seen = [];
    for (let i = 0; i < 6; i++) {
      await page.clock.runFor(1000);
      seen.push(await page.evaluate(() => [document.querySelector(".ai-working .num:last-child")?.textContent, [...document.querySelectorAll("dl > div")].find((d) => d.querySelector("dt")?.textContent === "지난 시간")?.querySelector("dd")?.textContent]));
    }
    ok("위 작업 줄과 실행 기록이 같은 시간을 말한다", seen.every(([a, b]) => a && a === b), JSON.stringify(seen));
    ok("한 초씩 나아간다", new Set(seen.map(([a]) => a)).size === seen.length, seen.map(([a]) => a).join(" · "));
    await ctx.close();
  },
  /** 4.30.0: 근거 눈금. 눈금 하나가 근거 하나이고, 누르면 그 줄로 간다 */
  async "evidence"(ok) {
    const { ctx, page, errors } = await open(PC, { hash: "research", scenario: "results" });
    const ticks = page.locator(".bench-tick"), label = page.locator(".bench-label"), rows = page.locator("[data-hl^=ev_]");
    await ticks.first().waitFor({ timeout: 8000 });
    const said = (await label.allInnerTexts()).map((t) => +/(\d+)\s*$/.exec(t)[1]);
    ok("눈금 수와 등급마다 적힌 건수가 같다", (await ticks.count()) === said.reduce((a, b) => a + b, 0), `${await ticks.count()} ${said}`);
    const ids = () => rows.evaluateAll((e) => e.map((x) => x.dataset.hl)), shown = await ids();
    await label.last().click();
    const kept = await ids();
    ok("출처 미확인은 골랐을 때만 목록에 나온다", kept.length === said.at(-1) && !kept.some((x) => shown.includes(x)), `${kept}`);
    await label.last().click();
    await ticks.nth(9).click();
    await rest(page, 700);
    const hit = await page.locator("[data-hl^=ev_].copilot-hl").boundingBox({ timeout: 1000 }).catch(() => null);
    ok("눈금을 누르면 그 근거의 줄이 보이는 곳에서 켜진다", !!hit && hit.y >= 0 && hit.y + hit.height <= PC.height, JSON.stringify(hit));
    await label.first().focus();
    await page.keyboard.press("Enter");
    ok("글쇠로 등급을 고르면 그 등급만 남는다", (await label.first().getAttribute("aria-pressed")) === "true" && (await rows.count()) === said[0], `${await rows.count()}`);
    await page.keyboard.press("Enter");
    ok("다시 누르면 모두 돌아온다", (await label.first().getAttribute("aria-pressed")) === "false" && (await rows.count()) > said[0]);
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
  },
  async "short"(ok) {
    const { ctx, page } = await open({ width: 1280, height: 560 });
    const last = page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link", { name: /내 설정/ });
    await last.focus();
    await rest(page, 100);
    ok("낮은 창에서도 마지막 메뉴에 닿는다", await last.evaluate((n) => { const r = n.getBoundingClientRect(); return n.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }));
    await ctx.close();
  },
  async "phone-focus"(ok) {
    const { ctx, page } = await open(PHONE);
    await page.locator("[data-copilot-open]").click();
    await rest(page, 650);
    ok("열면 제목에 초점(키보드를 띄우지 않음)", (await active(page)).startsWith("H2:"), await active(page));
    for (let i = 0; i < 25; i++) await page.keyboard.press("Tab");
    ok("Tab 이 시트 안에서 돈다", await page.evaluate((s) => !!document.activeElement?.closest(s), PANEL));
    await page.getByLabel("코파일럿 닫기").click();
    ok("닫으면 호출 단추로 복귀", (await active(page)) === "copilot-open", await active(page));
    const both = [];
    for (let i = 0; i < 12; i++) { both.push(await page.evaluate(() => `${!!document.querySelector(".copilot-panel")}/${!!document.querySelector(".copilot-scrim")}`)); await page.waitForTimeout(60); }
    ok("시트와 배경이 함께 사라진다", both.every((x) => x === "true/true" || x === "false/false") && both.at(-1) === "false/false", both.join(" "));
    ok("본문 위에 떠 있는 호출 단추가 없다", await page.evaluate(() => [...document.querySelectorAll("[data-copilot-open]")].every((n) => n.closest("header, nav[aria-label=\"하단 메뉴\"]"))));
    await ctx.close();
  },
  async "reopen"(ok) {
    for (const size of [PC, PHONE]) {
      const { ctx, page, errors } = await open(size);
      for (let i = 0; i < 20; i++) {
        await page.evaluate(() => document.querySelector("[data-copilot-open]")?.click());
        await page.waitForTimeout(30);
        await page.evaluate(() => document.querySelector('[aria-label="코파일럿 닫기"]')?.click());
        await page.waitForTimeout(30);
      }
      await page.evaluate(() => document.querySelector("[data-copilot-open]")?.click());
      await rest(page, 700);
      ok(`${size.width}: 20번 여닫은 뒤 열린 상태 유지`, (await page.locator(PANEL).getAttribute("data-state").catch(() => "")) === "open");
      ok(`${size.width}: 창은 하나, 오류 없음`, (await page.locator(PANEL).count()) === 1 && !errors.length, errors[0]);
      await ctx.close();
    }
  },
  async "dock"(ok) {
    for (const [w, font] of [[1024], [1279], [1280], [1366], [1440], [1440, "large"], [1920]]) {
      const { ctx, page } = await open({ width: w, height: 900 }, { font, init: () => localStorage.setItem("rdax.copilotDock", "1") });
      await page.locator("[data-copilot-open]").click();
      await rest(page, 250);
      const r = await page.evaluate(() => {
        const p = document.querySelector(".copilot-panel"); const m = document.querySelector("main").getBoundingClientRect(); const b = p.getBoundingClientRect();
        return { mode: p.dataset.mode, pad: getComputedStyle(document.getElementById("root")).paddingRight, body: Math.round(m.width - 64), overlap: p.dataset.mode === "dock" && m.right > b.left + 1, inView: b.left >= 0 && b.right <= innerWidth + 1 && b.top >= 0 };
      });
      const same = (r.mode === "dock") === (r.pad === "420px");
      ok(`${w}${font ? " 큰 글자" : ""}: ${r.mode} · 본문 안쪽 ${r.body}`, same && r.inView && !r.overlap && (r.mode !== "dock" || r.body >= 640), JSON.stringify(r));
      if (w === 1024) ok("1024: 고정 선호는 남아 있다", (await page.evaluate(() => localStorage.getItem("rdax.copilotDock"))) === "1");
      await ctx.close();
    }
  },
  async "shortcut"(ok) {
    const { ctx, page } = await open(PC);
    await page.keyboard.press("Control+k");
    ok("Ctrl+K 바로 입력", (await active(page)).startsWith("TEXTAREA"), await active(page));
    await page.keyboard.type("측정 조건 비교");
    await page.locator(HAS_FILL).evaluate((t) => t.setSelectionRange(0, 2));
    await page.locator("h1").first().click();
    await page.keyboard.press("Control+k");
    const t = await page.locator(HAS_FILL).evaluate((x) => [x.value, x.selectionStart, x.selectionEnd, document.activeElement === x].join("|"));
    ok("다시 눌러도 초안 · 선택 범위 유지", t === "측정 조건 비교|0|2|true", t);
    await page.keyboard.press("Escape");
    await rest(page, 250);
    ok("Esc 로 닫힌다", (await page.locator(PANEL).count()) === 0);
    await page.getByRole("button", { name: "병목·지연 보고" }).first().click();
    await rest(page, 300);
    await page.keyboard.press("Control+k");
    await rest(page, 200);
    ok("다른 확인창이 열려 있으면 가로채지 않는다", (await page.locator(PANEL).count()) === 0);
    await ctx.close();
  },
  async "desk"(ok) {
    const { ctx, page } = await open({ width: 1366, height: 768 }, { scenario: "member" });
    const now = page.locator('[data-desk="now"]');
    const box = await now.locator(".btn-primary").first().boundingBox();
    ok("첫 업무와 행동이 1366×768 첫 화면에 보인다", !!box && box.y + box.height < 768, JSON.stringify(box));
    ok("채운 단추는 첫 행 하나", (await now.locator(".btn-primary").count()) === 1);
    ok("같은 협조 요청은 한 번만", (await now.getByText("드라이버 보호 회로 조건 확인").count()) === 1);
    const titles = () => now.locator("ol > li").evaluateAll((n) => n.map((x) => x.dataset.hl).join(","));
    const before = await titles();
    const desk = await page.evaluate(() => fetch("/api/me/morning-desk").then((r) => r.json()));
    desk.focus.reverse(); desk.focus.pop();
    await ctx.route("**/api/me/morning-desk", (r) => r.fulfill({ json: desk }));
    await page.clock.runFor(61000);
    await rest(page, 400);
    ok("새 소식이 와도 읽던 행이 그대로", (await titles()) === before);
    const btn = now.getByRole("button", { name: /변경\s*\d+\s*건 반영/ });
    ok("변경 건수 단추를 보인다", (await btn.count()) === 1);
    await btn.click();
    ok("누르면 새 순서를 반영한다", (await titles()) !== before && (await btn.count()) === 0);
    await page.keyboard.press("Control+k");
    ok("대화가 열리면 홈 입력은 이동 단추로 바뀐다", (await now.getByRole("button", { name: "열린 대화로 이동" }).count()) === 1);
    await page.evaluate(() => localStorage.setItem("rdax.deskLayout", "classic"));
    await page.reload();
    ok("기존 배치로 되돌릴 수 있다", await page.locator('[data-desk="hero"]').waitFor({ timeout: 8000 }).then(() => true, () => false));
    await ctx.close();
    const lead = await open(PC);
    ok("승인 권한이 있으면 판단 대기가 첫 행", /승인 대기/.test(await lead.page.locator('[data-desk="now"] ol > li').first().innerText()));
    await lead.ctx.close();
    const denied = await open(PC, { scenario: "denied" });
    await denied.ctx.route("**/api/me/morning-desk", (r) => r.fulfill({ status: 500, json: { detail: "서버 오류" } }));
    await denied.page.reload();
    await denied.page.getByRole("button", { name: "다시 불러오기" }).waitFor({ timeout: 8000 }).catch(() => {});
    ok("조회 실패에 0건 문구를 쓰지 않는다", (await denied.page.getByText("지금 맡은 일이 없습니다").count()) === 0 && (await denied.page.getByRole("button", { name: "다시 불러오기" }).count()) === 1);
    await denied.ctx.close();
  },
  async "ask"(ok) {
    const { ctx, page, chats } = await open(PC);
    const box = page.locator(HAS_FILL);
    await page.locator("[data-copilot-open]").click();
    await page.getByRole("group", { name: "질문 예시" }).getByRole("button").first().click();
    await rest(page, 100);
    ok("예시는 채우기만 한다", (await box.inputValue()).length > 3 && !chats.length);
    await box.fill("내가 쓰던 글");
    await page.getByRole("group", { name: "질문 예시" }).getByRole("button").first().click();
    ok("쓰던 글을 지우지 않는다", (await box.inputValue()).startsWith("내가 쓰던 글\n"), await box.inputValue());
    await page.keyboard.press("Escape");
    await rest(page, 250);
    const home = page.locator('[data-desk="now"] input, [data-desk="now"] textarea').first();
    await home.fill("이번 주 마감 알려줘");
    await home.press("Enter");
    await rest(page, 400);
    ok("직접 쓴 문장은 한 번 보낸다", chats.length === 1 && chats[0].message === "이번 주 마감 알려줘", JSON.stringify(chats));
    ok("쓰던 초안은 남아 있다", (await box.inputValue()).startsWith("내가 쓰던 글"));
    await ctx.close();
  },
  async "chat"(ok) {
    const { ctx, page, errors } = await open(PC, { hash: "p/P-SYN-001", init: () => { localStorage.setItem("rdax.copilotDock", "1"); }, stream: true });
    const box = page.locator(HAS_FILL), log = page.locator("[data-copilot-log]"), panel = page.locator(PANEL);
    const emit = (i, event, data) => page.evaluate(([i, e, d]) => window.__chat[i].push(e, d), [i, event, data]);
    const n = () => page.evaluate(() => window.__chat.length);
    const body = (i) => page.evaluate((i) => window.__chat[i].body, i);
    const go = (h) => page.evaluate((h) => { location.hash = h; }, h).then(() => page.waitForTimeout(500));
    await page.locator("[data-copilot-open]").click();
    await box.fill("측정 조건 정리");
    await box.evaluate((t) => { for (let i = 0; i < 2; i++) t.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })); });
    await rest(page, 150);
    ok("연타해도 요청은 하나", (await n()) === 1, String(await n()));
    ok("첫 글자 전 문구", /응답 기다리는 중/.test(await log.innerText()));
    const moving = () => panel.evaluate((p) => { const own = new Set(); document.getAnimations().forEach((a) => { const t = a.effect?.target; if (a.playState === "running" && a.effect.getTiming().iterations === Infinity && t?.checkVisibility?.()) own.add(t.closest?.("svg,.ai-glyph,.light-sweep,.copilot-caret") ?? t); }); return [...own].map((x) => String(x.className?.baseVal ?? x.className)); });
    await page.clock.runFor(10_500);
    ok("10초가 넘으면 기다린다고 알린다", /아직 응답을 기다리는 중입니다/.test(await log.innerText()), await log.innerText());
    await emit(0, "status", { text: "자료 찾는 중…", session_id: "cp_a" });
    await emit(0, "delta", { text: "가나다라 ".repeat(400) });
    await rest(page, 150);
    const end = () => log.evaluate((e) => Math.round(e.scrollHeight - e.scrollTop - e.clientHeight));
    ok("바닥에서는 답을 따라간다", (await end()) <= 2, String(await end()));
    const m = await moving();
    ok("끝없이 도는 신호는 하나 이하", m.length <= 1, m.join(" | "));
    await log.evaluate((e) => { e.scrollTop = 40; });
    await page.waitForTimeout(80);
    await emit(0, "delta", { text: "추가 ".repeat(300) });
    await rest(page, 150);
    ok("위로 읽으면 줄이 그대로", (await log.evaluate((e) => e.scrollTop)) === 40);
    await page.getByRole("button", { name: "새 답변", exact: true }).click();
    ok("새 답변 단추는 끝으로", (await end()) <= 2 && (await page.getByRole("button", { name: "새 답변", exact: true }).count()) === 0);

    await box.fill("A 초안");
    await go("p/P-SYN-002");
    ok("다른 과제에는 초안 · 이력이 섞이지 않는다", (await box.inputValue()) === "" && !(await log.innerText()).includes("측정 조건 정리"));
    await box.fill("둘째 질문");
    await box.press("Enter");
    await rest(page, 120);
    const b = await body(1);
    ok("보낸 과제 · 이력이 정확하다", (await n()) === 2 && b.view_context.project_id === "P-SYN-002" && !b.history?.length && !b.session_id, JSON.stringify(b));
    await emit(0, "client_action", { type: "navigate", route: "calendar" });
    await emit(0, "done", { elapsed_ms: 1200, session_id: "cp_a", sources: [], followups: [] });
    await page.evaluate(() => window.__chat[0].close());
    await rest(page, 250);
    ok("앞 대화의 화면 이동이 끼어들지 않는다", (await page.evaluate(() => location.hash)) === "#p/P-SYN-002");
    ok("새 답변 도착을 한 줄로 알린다", (await panel.getByText(/대화에 새 답변/).count()) === 1);
    await page.getByRole("button", { name: "중지", exact: true }).or(page.getByRole("button", { name: /중지/ })).first().click();
    await rest(page, 200);
    ok("중지하면 수신 중지로 표시", (await page.locator("[data-copilot-stopped]").count()) === 1 && (await page.evaluate(() => window.__chat[1].aborted)));
    await go("p/P-SYN-001");
    ok("돌아오면 초안이 그대로", (await box.inputValue()) === "A 초안", await box.inputValue());
    ok("안내한 화면은 단추로 남는다", (await page.getByRole("button", { name: "안내한 화면 열기" }).count()) === 1);

    await box.press("Enter");
    await rest(page, 120);
    ok("이어 물으면 같은 대화", (await body(2)).session_id === "cp_a" && (await body(2)).history.length >= 1, JSON.stringify(await body(2)));
    await emit(2, "delta", { text: "부분 답변입니다" });
    await panel.getByRole("button", { name: "코파일럿 닫기" }).click();
    await rest(page, 250);
    ok("닫아도 요청을 끊지 않는다", !(await page.evaluate(() => window.__chat[2].aborted)));
    await page.evaluate(() => window.__chat[2].close());
    await rest(page, 150);
    ok("닫힌 동안 온 결과를 단추에 표시", /새 답변 1건/.test((await page.locator("[data-copilot-open]").getAttribute("aria-label")) ?? ""));
    await page.locator("[data-copilot-open]").click();
    await rest(page, 250);
    ok("끊긴 답은 부분을 남기고 미완료로 표시", /부분 답변입니다/.test(await log.innerText()) && (await page.locator("[data-copilot-incomplete]").count()) === 1);
    ok("저절로 다시 보내지 않는다", (await n()) === 3);
    await page.getByRole("button", { name: "다시 시도" }).click();
    await rest(page, 120);
    ok("다시 시도는 같은 질문 한 번", (await n()) === 4 && (await body(3)).message === "A 초안");

    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
  },
  async "slot"(ok) {
    const { ctx, page, errors } = await open(PC, { init: () => { localStorage.setItem("rdax.copilotDock", "1"); localStorage.setItem("rdax.homeTab", "team"); }, stream: true });
    const box = page.locator(HAS_FILL), log = page.locator("[data-copilot-log]"), panel = page.locator(PANEL);
    await page.locator("[data-copilot-open]").click();
    await box.fill("병목 정리");
    await box.press("Enter");
    await rest(page, 150);
    await page.evaluate(() => { const c = window.__chat[0]; c.push("delta", { text: "긴 답 ".repeat(700) }); c.push("done", { elapsed_ms: 900, sources: [], followups: [] }); c.close(); });
    await box.fill("이어 쓸 말");
    await rest(page, 250);
    await log.evaluate((e) => { e.scrollTop = 60; });
    await page.waitForTimeout(80);
    await page.getByRole("button", { name: /진행 중인 AI 작업/ }).first().click({ timeout: 4000 }); // 4.30.0: 상세창은 숫자 띠에서 연다
    await rest(page, 400);
    ok("상세창이 열리면 대화는 비킨다", (await page.locator(".inspector").count()) === 1 && !(await panel.isVisible()));
    await page.getByRole("button", { name: "대화로 돌아가기" }).click({ timeout: 3000 });
    await rest(page, 400);
    ok("돌아오면 위치 · 초안 유지", (await panel.isVisible()) && (await log.evaluate((e) => e.scrollTop)) === 60 && (await box.inputValue()) === "이어 쓸 말", String(await log.evaluate((e) => e.scrollTop)));
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
  },
  async "model"(ok) {
    const { ctx, page } = await open(PC, { hash: "p/P-SYN-001" });
    const f = { name: "assembly.glb", kind: "glb", size: 900, url: "/api/projects/P-SYN-001/files/mcad/v1/assembly.glb", modified: 1 };
    await ctx.route("**/api/projects/P-SYN-001/artifacts", (r) => r.fulfill({ json: { artifacts: [], files: [f], slides: [], pptx: null, xlsx: null, gate: null } }));
    let up = false;
    await ctx.route("**/mcad/v1/*", (r) => (!up ? r.fulfill({ status: 500, body: "" }) : r.request().url().endsWith("json") ? r.fulfill({ json: { checks: [] } }) : r.fulfill({ body: boxGlb() })));
    await page.reload();
    await page.getByRole("tab", { name: "목표 · 입력자료 · 산출물" }).click();
    const again = page.getByRole("button", { name: "다시 열기" });
    await again.waitFor({ timeout: 8000 });
    ok("열지 못하면 파일 이름과 내려받기를 남긴다", (await page.getByRole("link", { name: /assembly\.glb/ }).count()) === 1);
    up = true;
    await again.click();
    const views = page.getByRole("group", { name: "보는 방향" });
    await views.waitFor({ timeout: 8000 });
    const shot = async (n) => { await views.getByRole("button", { name: n }).click(); return (await page.locator('[aria-label="기구 모델 회전 및 확대"]').screenshot()).toString("base64"); };
    const [reset, front, side, reset2] = [await shot("초기화"), await shot("앞"), await shot("옆"), await shot("초기화")];
    ok("앞 · 옆은 서로 다른 모습", front !== side && front !== reset);
    ok("초기화는 처음 모습으로", reset === reset2);
    await ctx.close();
  },
  // ---------------------------------------------------------------- 4.20.0
  async "gps"(ok) {
    for (const size of [PC, PHONE]) {
      const { ctx, page, errors } = await open(size, { hash: "p/P-SYN-001", scenario: "flow42" });
      const w = size.width, box = page.locator("[data-run-health]");
      await box.waitFor({ timeout: 8000 });
      const t = await box.innerText();
      ok(`${w}: 실패 직군 · 원인 · 남은 결과를 함께 보인다`, /회로 실패/.test(t) && /한글 깨짐/.test(t) && /방열 구조 검토/.test(t), t);
      ok(`${w}: 깨진 계획은 이어서 재시도할 수 없다`, (await page.getByRole("button", { name: /이 단계부터 재시도|실행 이력 · 재시도/ }).count()) === 0);
      await box.getByRole("button", { name: "새 계획 미리보기" }).click();
      const dlg = page.getByRole("dialog", { name: "새 계획 미리보기" });
      ok(`${w}: 원문과 실행 위치 · 비용을 먼저 보인다`, /보호 회로/.test(await dlg.locator("textarea").inputValue()) && /개인 구독/.test(await dlg.innerText()));
      ok(`${w}: 미리보기 전에는 실행 단추가 없다`, (await dlg.getByRole("button", { name: "이 계획으로 실행" }).count()) === 0);
      await rest(page, 300);
      await page.keyboard.press("Escape");
      await gone(dlg);
      ok(`${w}: 닫으면 누른 단추로 돌아온다`, (await active(page)).includes("새 계획 미리보기"), await active(page));
      ok(`${w}: 오류 없음`, !errors.length, errors[0]);
      await ctx.close();
    }
  },
  async "recipient"(ok) {
    for (const size of [PC, PHONE]) {
      const w = size.width;
      const { ctx, page, errors } = await open(size, { scenario: "flow42", stream: true });
      await page.locator("[data-copilot-open]").first().click();
      await page.locator(HAS_FILL).fill("민호님께 메일 써줘");
      await page.locator(HAS_FILL).press("Enter");
      await rest(page, 150);
      await page.evaluate(() => { window.__chat[0].push("client_action", { type: "open_mail_draft", init: { instruction: "합성 요청" } }); window.__chat[0].push("done", { sources: [], followups: [] }); window.__chat[0].close(); });
      const to = page.getByRole("combobox", { name: "받는 사람" });
      await to.waitFor({ timeout: 5000 });
      await to.click();
      await page.getByText("최근 연락처").waitFor({ timeout: 3000 });
      await to.fill("민호");
      await page.clock.runFor(200);
      const opts = page.getByRole("option");
      await opts.nth(2).waitFor();
      ok(`${w}: 동명이인을 주소와 소속으로 나눈다`, /기구팀/.test(await opts.nth(0).innerText()) && /구매팀/.test(await opts.nth(1).innerText()) && /외부/.test(await opts.nth(2).innerText()));
      ok(`${w}: 고르지 않으면 아무도 들어가지 않는다`, (await opts.locator("[aria-selected=true]").count()) === 0 && (await page.getByRole("button", { name: /빼기$/ }).count()) === 0);
      await to.press("ArrowDown"); await to.press("ArrowDown"); await to.press("Enter");
      const dlg = page.getByRole("dialog").filter({ has: to });
      ok(`${w}: 고른 사람만 받는 사람 칸에 들어간다`, (await page.getByRole("button", { name: /빼기$/ }).count()) === 1 && /minho\.lee2@example\.test/.test(await dlg.innerText()));
      ok(`${w}: 이어서 다음 사람을 쓸 수 있다`, (await to.inputValue()) === "" && (await to.evaluate((e) => e === document.activeElement)));
      await page.keyboard.press("Escape");
      ok(`${w}: Esc 는 목록만 닫는다`, (await page.locator("[data-recipient-list]").count()) === 0 && (await to.count()) === 1);
      const cc = page.getByRole("combobox", { name: "참조" });
      await cc.fill("minho.lee2@example.test"); await cc.press("Enter");
      ok(`${w}: 받는 사람과 참조에 겹쳐 넣지 않는다`, (await page.getByRole("button", { name: /빼기$/ }).count()) === 1 && /이미 받는 사람/.test(await dlg.innerText()));
      ok(`${w}: 가로 넘침 · 오류 없음`, !errors.length && (await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)), errors[0]);
      await ctx.close();
    }
  },
  async "collab"(ok) {
    for (const size of [PC, PHONE]) {
      const w = size.width;
      const { ctx, page, errors } = await open(size, { hash: "p/P-SYN-001", scenario: "flow42" });
      const sent = [];
      page.on("request", (r) => { if (/collab-requests\/.+\/(respond|schedule)$/.test(r.url())) sent.push([r.url().split("/").pop(), r.postDataJSON()]); });
      await chooseProjectView(page, "과제 계획");
      const card = page.locator("li").filter({ hasText: "드라이버 보호 회로 조건 확인" }).last();
      await card.waitFor({ timeout: 8000 });
      const t = await card.innerText();
      ok(`${w}: 누구 차례인지와 제안 기한을 보인다`, /내가 답할 차례/.test(t) && /12[-/.월 ]+29|29일/.test(t), t);
      const wait = page.locator("li").filter({ hasText: "전극 시료 준비" }).last();
      ok(`${w}: 일정에 못 올린 합의는 완료라고 하지 않는다`, (await wait.getByRole("button", { name: /일정 다시 등록/ }).count()) === 1 && !/일정에 올렸|등록했습니다/.test(await wait.innerText()), await wait.innerText());
      await wait.getByRole("button", { name: /일정 다시 등록/ }).click();
      await rest(page, 200);
      ok(`${w}: 일정만 다시 등록한다`, sent.length === 1 && sent[0][0] === "schedule", JSON.stringify(sent));
      ok(`${w}: 오류 없음`, !errors.length, errors[0]);
      await ctx.close();
    }
  },
  async "review"(ok) {
    for (const size of [PC, PHONE]) {
      const w = size.width, pc = size === PC;
      const { ctx, page, errors } = await open(size, { hash: "p/P-SYN-001", scenario: "flow42" });
      const keys = [];
      await ctx.route("**/changes/*/read", (r) => { const k = r.request().url().split("/").at(-2); if (r.request().postDataJSON().read) keys.push(k); else keys.splice(keys.indexOf(k), 1); return r.fulfill({ json: { read_keys: keys } }); });
      await page.getByRole("tab", { name: "회로", exact: true }).click();
      const opener = page.getByRole("button", { name: "변경점 검토" });
      await opener.click();
      const dlg = page.getByRole("dialog", { name: "변경점 검토" });
      const list = dlg.getByRole("list", { name: "바뀐 항목" }).getByRole("button");
      await list.first().waitFor({ timeout: 5000 });
      await rest(page, 500);
      ok(`${w}: 바뀐 항목만 번호로 보인다`, (await list.count()) === 4, String(await list.count()));
      ok(`${w}: 두 판이 함께 보인다`, (await dlg.locator("figure").count()) === 2);
      const tops = await dlg.locator("figure").evaluateAll((n) => n.map((x) => Math.round(x.getBoundingClientRect().top)));
      ok(`${w}: ${pc ? "나란히" : "위아래로"} 놓인다`, pc ? tops[0] === tops[1] : tops[1] > tops[0], tops.join());
      ok(`${w}: 없던 부품은 이전 도면에 표시하지 않는다`, (await dlg.locator('[data-side=before] [data-mark="D2"]').count()) === 0 && (await dlg.locator('[data-side=after] [data-mark="D2"]').count()) === 1);
      // 표시가 그림 속 부품 상자 위에 정확히 놓이는지: 원본 SVG 좌표를 화면 좌표로 옮겨 비교한다
      const off = await dlg.locator("[data-side=after]").evaluate(async (f) => {
        const img = f.querySelector("img"), r = img.getBoundingClientRect(), m = f.querySelector('[data-mark="R1"]').getBoundingClientRect();
        const svg = new DOMParser().parseFromString(await (await fetch(img.src)).text(), "image/svg+xml");
        const t = [...svg.querySelectorAll("text[font-weight=bold]")].find((x) => x.textContent === "R1"), b = t.previousElementSibling;
        const k = r.width / +svg.documentElement.getAttribute("width");
        return Math.max(Math.abs(r.left + b.getAttribute("x") * k - m.left), Math.abs(r.top + b.getAttribute("y") * k - m.top), Math.abs(b.getAttribute("width") * k - m.width));
      });
      ok(`${w}: 표시가 부품 상자와 겹친다`, off < 1.5, String(off));
      await dlg.getByRole("button", { name: "변경 위치 확대" }).click(); // 전체 도면에서 다른 표시를 누른다
      await rest(page, 300);
      await dlg.locator('[data-side=after] [data-mark="R1"]').click();
      ok(`${w}: 도면에서 고르면 목록과 설명이 따라온다`, (await list.nth(1).getAttribute("aria-current")) === "true" && (await dlg.locator('[data-change="R1"]').count()) === 1);
      ok(`${w}: 이전 값과 제안 값`, /100 mOhm[\s\S]*150 mOhm/.test(await dlg.locator('[data-change="R1"] table').innerText()));
      if (pc) {
        await dlg.getByRole("radio", { name: "한 장씩" }).click();
        const y = () => dlg.locator("[data-change]").evaluate((e) => Math.round(e.getBoundingClientRect().top));
        const y0 = await y(), hold = dlg.getByRole("button", { name: "누르고 이전 판 보기" });
        await hold.hover(); await page.mouse.down(); await page.waitForTimeout(80);
        ok("누르는 동안만 이전 판", (await dlg.locator("figure").getAttribute("data-side")) === "before" && (await y()) === y0, `${y0} ${await y()}`);
        await page.mouse.up(); await page.waitForTimeout(80);
        ok("떼면 제안 판, 설명 자리는 그대로", (await dlg.locator("figure").getAttribute("data-side")) === "after" && (await y()) === y0);
        await dlg.getByRole("radio", { name: "이전", exact: true }).click();
        ok("누르고 있기 어려우면 단추로 바꾼다", (await dlg.locator("figure").getAttribute("data-side")) === "before");
        await dlg.getByRole("radio", { name: "나란히" }).click();
      } else {
        const fig = await dlg.locator("figure").last().boundingBox(), btn = await dlg.getByRole("button", { name: "확인 후 다음" }).first().boundingBox();
        ok("휴대폰은 도면 바로 아래에서 확인한다", btn.y > fig.y + fig.height && btn.y - fig.y - fig.height < 90, `${fig.y + fig.height} ${btn.y}`);
      }
      const next = dlg.getByRole("button", { name: "확인 후 다음" }).last();
      // PC 는 글쇠로만 누른다: 저장하는 동안 단추가 잠겨도 누른 자리를 잃지 않아야 이어서 누를 수 있다
      if (pc) await next.focus();
      const press = async () => { await (pc ? page.keyboard.press("Enter") : next.click()); await next.click({ trial: true }); await rest(page, 100); };
      await press();
      ok(`${w}: 확인하면 다음 미확인 항목`, (await list.nth(2).getAttribute("aria-current")) === "true");
      const claim = await dlg.locator("[data-change]").innerText();
      ok(`${w}: 위치 없는 근거는 문서와 쪽만 알린다`, /이전 근거 4쪽 열기/.test(claim) && /정확한 위치 정보는 없습니다/.test(claim), claim);
      await press(); await press();
      ok(`${w}: 한 바퀴 돌아 남은 항목으로`, (await list.nth(0).getAttribute("aria-current")) === "true");
      await press();
      ok(`${w}: 모두 확인해도 승인은 아니다`, /확인 4 \/ 4/.test((await dlg.innerText()).replace(/\s+/g, " ")) && /승인이 아닙니다/.test(await dlg.innerText()));
      ok(`${w}: 가로 넘침 없음`, await dlg.evaluate((e) => e.scrollWidth <= e.clientWidth + 1));
      await page.keyboard.press("Escape");
      await gone(dlg);
      ok(`${w}: 닫으면 연 단추로 돌아온다`, (await active(page)).includes("변경점 검토"), await active(page));
      ok(`${w}: 오류 없음`, !errors.length, errors[0]);
      await ctx.close();
    }
    const { ctx, page } = await open(PC, { hash: "p/P-SYN-001", scenario: "flow42", reducedMotion: true });
    await page.getByRole("tab", { name: "회로", exact: true }).click();
    await page.getByRole("button", { name: "변경점 검토" }).click();
    const plane = page.locator("[data-side=after] .rev-plane");
    await plane.waitFor();
    ok("모션 감소: 위치 이동이 즉시 끝난다", (await plane.evaluate((e) => parseFloat(getComputedStyle(e).transitionDuration))) <= 0.001);
    await ctx.close();
  },
  /* 4.30.0 휴대폰 시트 위에 여는 창: 화면 안에 온전히 서고, Esc 와 닫기는 맨 위의 것 하나만 닫는다 */
  async "layers"(ok) {
    const { ctx, page, errors } = await open(PHONE, { hash: "p/P-SYN-001", scenario: "flow42" });
    const pages = [3, 4, 5, 6]; // 빈 쪽 네 장짜리 PDF. 상호 참조표가 없어도 PDF.js 가 다시 만든다
    const pdf = ["%PDF-1.4", "1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj", `2 0 obj<</Type/Pages/Count 4/Kids[${pages.map((n) => `${n} 0 R`).join(" ")}]>>endobj`,
      ...pages.map((n) => `${n} 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]>>endobj`), "trailer<</Root 1 0 R>>"].join("\n");
    await ctx.route(/\/api\/docs\/[^/]+\/pdf/, (r) => r.fulfill({ status: 200, contentType: "application/pdf", body: pdf }));
    const names = () => page.evaluate(() => [...document.querySelectorAll('[role="dialog"][data-state="open"], dialog[open]')].map((d) => d.getAttribute("aria-label") || d.querySelector("h2")?.textContent).join(" > "));
    await page.getByRole("tab", { name: "목표 · 입력자료 · 산출물" }).click();
    await page.locator(".shelf").getByRole("button", { name: /정전류 구동 회로/ }).first().click();
    const doc = page.getByRole("dialog", { name: /정전류 구동 회로/ });
    for (const name of ["변경 이력", "변경점 검토"]) {
      await doc.getByRole("button", { name }).click();
      const top = page.getByRole("dialog", { name });
      await top.waitFor({ timeout: 5000 });
      await rest(page, 700);
      const b = await top.boundingBox();
      ok(`「${name}」이 화면 안에 온전히 선다`, b.y >= 0 && b.y + b.height <= PHONE.height + 1, JSON.stringify(b));
      if (name === "변경 이력") { await page.keyboard.press("Escape"); await rest(page, 700); }
    }
    const rev = page.getByRole("dialog", { name: "변경점 검토" }), three = await names();
    await rev.getByRole("list", { name: "바뀐 항목" }).getByRole("button").nth(2).click();
    const evidence = rev.getByRole("button", { name: /근거 4쪽 열기/ }), paper = page.locator("dialog[open]");
    await evidence.click();
    await paper.locator("canvas").waitFor({ timeout: 8000 });
    ok("근거 원문에 자리를 표시한다", await paper.locator("canvas + div + div").evaluate((m) => m.getBoundingClientRect().width > 40));
    await paper.getByRole("button", { name: "닫기" }).click({ timeout: 3000 }).catch(() => {});
    await rest(page, 300);
    ok("시트 위의 원문도 닫기 단추로 닫힌다", (await names()) === three, `${await names()} / ${three}`);
    if (!(await paper.count())) await evidence.click();
    await paper.waitFor({ timeout: 3000 });
    const steps = [];
    for (const top of [paper, rev, doc]) { await page.keyboard.press("Escape"); await gone(top); steps.push(`${await names()} | ${(await active(page)).trim().slice(0, 40)}`); }
    ok("Esc 한 번에 맨 위의 것 하나만 닫고 연 단추로 돌아온다", steps[0].startsWith(`${three} |`) && /근거 4쪽 열기/.test(steps[0]) && /변경점 검토$/.test(steps[1]) && steps[2].startsWith(" |") && /정전류 구동 회로/.test(steps[2]), steps.join(" → "));
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
  },
  /* 4.30.0 과제 계획: 줄을 펼쳐 고치고, 되돌리기 어려운 일은 AX 확인 창이 묻는다 */
  async "plan-board"(ok) {
    for (const size of [PC, PHONE]) {
      const w = size.width;
      const { ctx, page, errors } = await open(size, { hash: "p/P-SYN-001", scenario: "plan-review" });
      const sent = [];
      page.on("request", (r) => { if (r.method() !== "GET" && /\/plan(\/|$)/.test(r.url()) && !/read/.test(r.url())) sent.push(`${r.method()} ${r.url().split("/plan").pop()}`); });
      await chooseProjectView(page, "과제 계획");
      const stop = (n) => page.locator(".plan-course .stop").nth(n), headOf = (n) => stop(n).locator(".plan-head");
      await headOf(0).waitFor({ timeout: 8000 });
      const isOpen = async (n) => (await headOf(n).getAttribute("aria-expanded")) === "true";
      ok(`${w}: 첫 단계와 새 의견이 달린 단계만 펼쳐 둔다`, (await isOpen(0)) && !(await isOpen(1)) && (await isOpen(2)) && !(await isOpen(3)));
      ok(`${w}: 닫힌 줄에서도 목표 · 산출물을 읽는다`, /정전류 스위칭[\s\S]*비교표와 추천안/.test(await stop(1).innerText()));
      ok(`${w}: 채운 단추는 하나(반영할 의견이 있으면 재정리)`, (await page.locator(".plan-wrap .btn-primary:visible").allInnerTexts()).join() === "AI에게 의견 반영해 계획 재정리", (await page.locator(".plan-wrap .btn-primary:visible").allInnerTexts()).join());
      await headOf(1).click();
      await page.getByRole("button", { name: "2단계 고치기" }).click();
      ok(`${w}: 고치기는 그 줄에서 열리고 첫 칸에 초점이 간다`, (await page.evaluate(() => document.activeElement?.value)) === "구동 방식 비교");
      ok(`${w}: 고치는 동안 채운 단추는 저장 하나`, (await page.locator(".plan-wrap .btn-primary:visible").allInnerTexts()).join().trim() === "저장");
      await stop(1).getByRole("button", { name: "취소" }).click();
      const drop = page.getByRole("button", { name: "1단계 빼기" });
      await drop.click();
      const dlg = page.getByRole("alertdialog").or(page.getByRole("dialog", { name: /계획에서 뺄까요/ })).last();
      await dlg.waitFor({ timeout: 3000 });
      await rest(page, 350);
      ok(`${w}: 지우는 물음은 「그대로 두기」에 초점을 둔다`, /그대로 두기/.test(await active(page)), await active(page));
      await page.keyboard.press("Escape");
      await gone(dlg);
      ok(`${w}: Esc 로 닫으면 아무것도 보내지 않고 눌렀던 단추로 돌아온다`, !sent.length && /1단계 빼기/.test(await active(page)), `${sent.join()} ${await active(page)}`);
      await drop.click();
      await dlg.getByRole("button", { name: "단계 빼기" }).click();
      await rest(page, 300);
      ok(`${w}: 단계 빼기를 누르면 한 번 보낸다`, sent.length === 1 && /^DELETE \/stages\/st_r1/.test(sent[0]), sent.join());
      ok(`${w}: 가로 넘침 · 오류 없음`, !errors.length && (await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)), errors[0]);
      await ctx.close();
    }
  },
  async "plan-diff"(ok) {
    const { ctx, page, errors } = await open(PC, { hash: "p/P-SYN-001", scenario: "flow42" });
    await chooseProjectView(page, "과제 계획");
    const t = page.getByRole("button", { name: /달라진 단계만/ });
    await t.click();
    const d = page.locator("[data-plan-diff]");
    await d.waitFor();
    const s = await d.innerText();
    ok("달라진 단계만 담당 · 기한을 비교한다", /시제품 검증/.test(s) && /박서준[\s\S]*이수민/.test(s) && /1월 8일[\s\S]*1월 15일/.test(s) && !/요구 조건 정리/.test(s), s);
    await t.click();
    ok("끄면 전체 단계로 돌아온다", (await d.count()) === 0 && (await page.getByText("요구 조건 정리").count()) > 0);
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
    const home = await open(PC, { hash: "home" });
    await home.page.goto(home.page.url().replace("/#", "/?inspect=bottlenecks#"));
    const h = home.page.locator("[data-bn-history]");
    await h.waitFor({ timeout: 8000 });
    await home.ctx.route(/\/api\/bottlenecks\?.*status=resolved/, (r) => r.fulfill({ json: { items: [{ id: "bn_old", project_id: "P-SYN-001", project_name: "VCSEL 피부 리프팅 모듈", title: "방열판 견적 회신 지연", resolved_at: "2026-12-17T01:00:00+00:00", resolution_note: "다른 업체 견적으로 진행했습니다.", days_open: 7, status: "resolved" }], summary: {} } }));
    ok("해결된 병목은 펼치기 전에는 보이지 않는다", (await home.page.getByText("방열판 견적 회신 지연").count()) === 0);
    await h.getByRole("button", { name: "해결 이력 보기" }).click();
    await h.getByText("방열판 견적 회신 지연").waitFor({ timeout: 3000 }).catch(() => {});
    ok("이력에서 해결 내용을 본다", /다른 업체 견적/.test(await h.innerText()) && /7일 걸림/.test(await h.innerText()), await h.innerText());
    await home.ctx.close();
  },
  /** 4.30.0 (lib/keepFocus.ts): 글쇠로 누른 단추가 잠기거나 사라져도 누르던 자리를 잃지 않는다 */
  async "keys"(ok) {
    const press = async (page, el) => { await el.focus(); await page.keyboard.press("Enter"); await rest(page, 300); return active(page); };
    const home = await open(PC);
    ok("펼치면 펼친 것의 제목으로", (await press(home.page, home.page.getByRole("button", { name: "빠른 시작 펼치기" }))) === "H2:빠른 시작", await active(home.page));
    await home.page.getByRole("button", { name: "다시 보지 않기" }).focus();
    for (let i = 0; i < 6; i++) { await home.page.keyboard.down("Enter"); await home.page.waitForTimeout(80); } // 두 번째부터는 누르고 있는 글쇠다
    await home.page.keyboard.up("Enter");
    await rest(home.page, 200);
    const heir = home.page.locator(":focus");
    ok("줄과 함께 사라지면 가까운 단추로 옮기고, 누르고 있던 글쇠가 그 단추까지 누르지는 않는다", (await heir.count()) === 1 && (await heir.getAttribute("aria-expanded")) !== "true" && !(await home.page.locator("[role=dialog]:visible, dialog[open]").count()), await active(home.page));
    await home.page.keyboard.press("Control+k");
    await home.page.locator(PANEL).waitFor();
    await rest(home.page, 250);
    ok("코파일럿을 고정해도 그 단추에 남는다", /작은 카드로 보기/.test(await press(home.page, home.page.getByRole("button", { name: "오른쪽 패널로 고정" }))), await active(home.page));
    await home.page.keyboard.press("Enter");
    await rest(home.page, 300);
    ok("이어서 누르면 다시 작은 카드가 된다", /오른쪽 패널로 고정/.test(await active(home.page)) && (await home.page.locator(PANEL).getAttribute("data-mode")) === "card", await active(home.page));
    ok("오류 없음", !home.errors.length, home.errors[0]);
    await home.ctx.close();

    const moved = FIX("scenarios/plan-review", "^/api/projects/P-SYN-001/plan$");
    const [a, b] = moved.plan.stages;
    moved.plan.stages.splice(0, 2, { ...b, seq: 1 }, { ...a, seq: 2 });
    moved.plan.updated_at = "2026-12-21T00:20:00+00:00";
    let sent = 0;
    const ws = await open(PC, { hash: "p/P-SYN-001", scenario: "plan-review", routes: { "/plan/stages/[^/]+/move$": () => { sent++; return moved; } } });
    const page = ws.page;
    await chooseProjectView(page, "과제 계획");
    await page.locator(".plan-head").nth(1).click();
    ok("단계를 맨 위로 올리면 초점이 줄을 따라간다", (await press(page, page.getByRole("button", { name: "2단계 위로" }))) === "BUTTON:1단계 위로" && sent === 1, `${sent} ${await active(page)}`);
    await page.keyboard.press("Enter");
    await rest(page, 200);
    ok("맨 위에서 한 번 더 눌러도 보내지 않고 자리도 지킨다", sent === 1 && (await active(page)) === "BUTTON:1단계 위로" && (await page.locator(":focus").getAttribute("aria-disabled")) === "true", `${sent} ${await active(page)}`);
    await page.getByRole("tab", { name: /목표 · 입력자료 · 산출물/ }).click();
    const edit = page.locator(".goal-card").getByRole("button", { name: "수정" }), cancel = page.locator(".goal-form").getByRole("button", { name: "취소" });
    await edit.waitFor();
    ok("고치기를 누르면 첫 칸으로", /^TEXTAREA/.test(await press(page, edit)), await active(page));
    ok("취소하면 눌렀던 단추로 돌아온다", (await press(page, cancel)) === "BUTTON:수정", await active(page));
    await edit.click();
    await cancel.click();
    await rest(page, 300);
    ok("마우스로 누를 때는 초점을 옮기지 않는다", (await active(page)) === "body" && !(await page.locator(":focus-visible").count()), await active(page));
    ok("오류 없음", !ws.errors.length, ws.errors[0]);
    await ws.ctx.close();

    const room = await open(PC, { hash: "p/P-SYN-004", scenario: "idea" });
    const text = room.page.getByRole("textbox", { name: "자유의견" });
    await text.fill("합성 의견 한 줄");
    ok("의견을 올리면 비워진 글자 칸으로", /^TEXTAREA:자유의견/.test(await press(room.page, room.page.getByRole("button", { name: "의견 올리기" }))) && (await text.inputValue()) === "", await active(room.page));
    ok("오류 없음", !room.errors.length, room.errors[0]);
    await room.ctx.close();

    const list = FIX("screens", "^/api/rules$"), asked = list.filter((r) => r.status === "proposed");
    let left = list;
    const rules = await open(PC, { hash: "research/rules", routes: { "/api/rules$": () => left, "/api/rules/[^/]+/(approve|reject)$": (r) => { const id = r.url().split("/").at(-2); left = left.map((x) => (x.rule_id === id ? { ...x, status: /approve$/.test(r.url()) ? "approved" : "archived" } : x)); return { ok: true }; } } });
    const yes = rules.page.locator(".rule-wait").getByRole("button", { name: "확정" });
    await yes.first().waitFor({ timeout: 8000 });
    const next = await press(rules.page, yes.first());
    ok("제안을 확정하면 다음 제안의 같은 단추로", next === "BUTTON:확정" && (await yes.count()) === asked.length - 1, `${next} ${await yes.count()}`);
    await press(rules.page, rules.page.locator(".rule-wait [aria-expanded=false]").first());
    const last = await press(rules.page, rules.page.getByRole("button", { name: "보관", exact: true }));
    ok("같은 단추가 없으면 저장 · 확정 · 삭제가 아닌 가까운 단추로", /^(BUTTON|SUMMARY|A):/.test(last) && !/(확정|보관|저장|삭제|취소)$/.test(last), last);
    ok("오류 없음", !rules.errors.length, rules.errors[0]);
    await rules.ctx.close();
  },
  /** 4.29.0 (ADR 049): 내 계정 · 접속 중인 사람 · 과제 썸네일 · 변경 이력 */
  async "people"(ok) {
    const { ctx, page, errors } = await open(PC, { hash: "p/P-SYN-001" });
    const side = page.locator("aside.app-sidebar"), me = side.getByRole("button", { name: /김도윤/ });
    const dialog = (name) => page.getByRole("dialog", { name });
    await page.evaluate(() => scrollTo(0, 700));
    await rest(page, 200);
    ok("긴 화면을 내려도 메뉴와 내 계정이 남는다", (await page.evaluate(() => scrollY)) > 0 && (await side.boundingBox()).y === 0);
    await me.focus();
    await page.keyboard.press("Enter");
    await dialog("내 계정").waitFor();
    ok("키보드로 연 내 계정 창이 초점을 받는다", await dialog("내 계정").evaluate((e) => e.contains(document.activeElement)));
    await page.keyboard.press("Escape");
    await dialog("내 계정").waitFor({ state: "hidden", timeout: 2000 }).catch(() => {});
    ok("Esc 로 닫고 초점은 내 계정 칸으로 돌아온다", !(await dialog("내 계정").count()) && (await active(page)).includes("김도윤"), await active(page));

    const shas = await page.locator('img[src*="/projects/P-SYN-001/thumb/"]').evaluateAll((n) => n.map((x) => x.src.match(/thumb\/([0-9a-f]+)/)[1]));
    ok("과제 머리와 왼쪽 목록의 썸네일이 같은 그림", shas.length >= 2 && new Set(shas).size === 1, shas.join());
    const pic = page.locator("main button[aria-label*='썸네일']").first();
    await pic.scrollIntoViewIfNeeded();
    await pic.click();
    await dialog("과제 썸네일").waitFor();
    ok("전에 쓰던 그림으로 되돌릴 수 있다", (await dialog("과제 썸네일").getByRole("button", { name: /이 그림으로 바꾸기/ }).count()) === 1);
    await page.keyboard.press("Escape");
    await dialog("과제 썸네일").waitFor({ state: "hidden", timeout: 2000 }).catch(() => {});
    ok("썸네일 창을 닫으면 초점이 단추로 돌아온다", await pic.evaluate((e) => e === document.activeElement), await active(page));

    await chooseProjectView(page, "변경 이력");
    const list = page.locator("main");
    await list.getByText("구동 전류 측정표 정리").first().waitFor();
    await list.getByText(/^이전 활동 기록/).waitFor(); // 따로 부르는 묶음이라 늦게 붙는다
    const text = await list.innerText();
    ok("이력에 사람 · 앞뒤 값 · AI 를 시킨 사람이 보인다", /이수민/.test(text) && /12월 19일[\s\S]*12월 21일/.test(text) && /AI[\s\S]*요청 김도윤/.test(text), text);
    ok("이력 이전의 활동은 이름을 지어내지 않는다", /기록 없음/.test(text), text.slice(-200));

    await side.getByRole("button", { name: /접속 중/ }).click();
    await dialog("접속 중인 사람").waitFor();
    const now = await dialog("접속 중인 사람").innerText();
    ok("누가 어느 과제에서 무엇을 하는지 보인다", /이수민[\s\S]*VCSEL 피부 리프팅 모듈 보는 중/.test(now) && /박서준[\s\S]*AI 작업 중/.test(now), now);
    await dialog("접속 중인 사람").getByRole("button", { name: /이수민/ }).click();
    await page.waitForFunction(() => location.hash.startsWith("#history"));
    ok("사람을 누르면 그 사람의 이력으로 간다", /by=sumin\.lee/.test(page.url()), page.url());
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();

    const phone = await open(PHONE);
    await phone.page.locator("header").getByRole("button", { name: /^내 계정/ }).click();
    const sheet = phone.page.getByRole("dialog", { name: "내 계정" });
    await sheet.waitFor();
    ok("휴대폰: 머리줄에서 내 이메일과 접속 중인 사람을 본다", /doyun\.kim@example\.test[\s\S]*접속 중 3명/.test(await sheet.innerText()), await sheet.innerText());
    await sheet.getByRole("button", { name: /이수민/ }).click();
    await sheet.waitFor({ state: "hidden", timeout: 2000 }).catch(() => {});
    ok("휴대폰: 사람을 누르면 창이 닫히고 그 사람의 이력으로 간다", !(await sheet.count()) && /#history\?by=sumin\.lee/.test(phone.page.url()), phone.page.url());
    ok("휴대폰 오류 없음", !phone.errors.length, phone.errors[0]);
    await phone.ctx.close();
  },
  /** 4.30.0 (ADR 050): 아이디어방. 제안서의 인용과 의견을 오가고, 적던 글은 잃지 않는다 */
  async "idea"(ok) {
    const { ctx, page, errors } = await open(PC, { hash: "p/P-SYN-004", scenario: "idea", init: () => localStorage.setItem("rdax.idea.seen.P-SYN-004", "3") });
    const doc = page.locator(".idea-doc"), note = (n) => page.locator(`#opinion-${n}`), ask = page.getByRole("textbox", { name: "제안서 수정 요청" });
    const inside = (sel) => page.evaluate((s) => !!document.activeElement?.closest(s), sel);
    await doc.waitFor({ timeout: 8000 });
    const pill = page.getByRole("button", { name: "새 의견 2개 보기" });
    ok("다녀간 뒤 올라온 남의 의견만 새 의견으로 센다", (await pill.count()) === 1 && (await page.getByText("새 의견", { exact: true }).count()) === 2);
    await pill.click();
    await rest(page, 500);
    ok("누르면 첫 새 의견이 펼쳐지고 알림은 사라진다", (await note(4).locator(".opinion-head").getAttribute("aria-expanded")) === "true" && !(await pill.count()) && (await inside("#opinion-4")));
    await doc.scrollIntoViewIfNeeded();
    const cite = doc.locator('[data-cite="2"]').first();
    await cite.scrollIntoViewIfNeeded();
    const y0 = (await doc.boundingBox()).y;
    await cite.click();
    await rest(page, 600);
    const seen = await note(2).boundingBox();
    ok("인용을 누르면 읽던 제안서는 그대로 있고 의견만 그 자리로 간다", Math.abs((await doc.boundingBox()).y - y0) < 1 && (await inside("#opinion-2")) && seen.y >= 0 && seen.y < PC.height - 100, `${y0} ${seen.y}`);
    await note(2).getByRole("button", { name: "v2 본문에서 보기" }).click();
    await rest(page, 400);
    ok("의견에서 본문의 인용으로 돌아온다", await page.evaluate(() => document.activeElement?.getAttribute("data-cite") === "2"), await active(page));
    let reads = 0;
    page.on("request", (r) => { if (/\/idea$/.test(r.url())) reads++; });
    await page.clock.runFor(5100); // 정리 중인 의견이 있으면 5초마다 다시 읽는다
    await rest(page, 200);
    ok("그사이 새로 읽어도 인용에 선 초점이 그대로고, Tab 순서에도 남는다", reads > 0 && (await page.evaluate(() => document.activeElement?.getAttribute("data-cite") === "2" && document.activeElement.tabIndex === 0)), `${reads} ${await active(page)}`);

    const words = "두께 조건을 표로 바꿔 줘";
    await ask.fill(words);
    await page.getByRole("radiogroup", { name: "제안서" }).getByRole("radio", { name: "v1" }).click();
    ok("옛 판을 볼 때는 고쳐 쓰기를 최신 판으로 안내한다", (await page.getByRole("article", { name: "제안서 v1" }).count()) === 1 && !(await ask.count()));
    await page.locator(".dlg-wait").getByRole("button", { name: "v2 보기" }).click();
    ok("최신 판으로 돌아오면 적던 글이 남아 있다", (await ask.inputValue()) === words);
    await chooseProjectView(page, "과제 계획");
    await page.getByRole("tab", { name: /개요/ }).click();
    ok("다른 탭에 다녀와도 적던 글이 남고, 브라우저 저장소에는 두지 않는다", (await ask.inputValue()) === words
      && !(await page.evaluate((w) => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]).includes(w), words)));
    await ctx.route(/\/idea\/drafts$/, (r) => r.fulfill({ status: 409, json: { detail: "다른 분이 먼저 고쳐 썼습니다" } }));
    await ask.press("Enter");
    const alert = page.getByRole("alert").filter({ hasText: "초안을 쓰지 못했습니다" });
    await alert.waitFor({ timeout: 4000 }).catch(() => {});
    ok("요청이 실패하면 이유를 말하고 적은 글을 되살린다", (await alert.count()) === 1 && (await ask.inputValue()) === words, await ask.inputValue());

    await page.locator(".brief-asks").getByRole("button").first().click();
    await rest(page, 400);
    ok("개요서의 정할 것을 누르면 의견 칸에 질문이 적힌다", (await inside(".idea-compose")) && /니켈 용출 허용 기준/.test(await page.evaluate(() => document.activeElement?.value ?? "")), await active(page));
    const one = note(1).locator(".opinion-head");
    if ((await one.getAttribute("aria-expanded")) !== "true") await one.click();
    const photo = note(1).locator(".opinion-photos a").first();
    await photo.click();
    const box = page.getByRole("dialog", { name: /사진 크게 보기/ });
    await box.waitFor();
    await page.keyboard.press("ArrowRight");
    ok("사진은 ← → 로 넘긴다", /2 \/ 2/.test(await box.innerText()), await box.innerText());
    await page.keyboard.press("Escape");
    await gone(box);
    ok("Esc 로 닫으면 누른 사진으로 돌아온다", !(await box.count()) && (await photo.evaluate((e) => e === document.activeElement)), await active(page));
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();

    const phone = await open(PHONE, { hash: "p/P-SYN-004", scenario: "idea" });
    const p = phone.page, title = p.locator(".topbar-title");
    await p.locator(".idea-doc").waitFor({ timeout: 8000 });
    const hidden = () => title.evaluate((e) => getComputedStyle(e).visibility === "hidden");
    ok("휴대폰: 큰 제목이 보이는 동안 위쪽 작은 제목은 비켜 있다", await hidden());
    await p.locator('.idea-doc [data-cite="2"]').first().scrollIntoViewIfNeeded();
    await rest(p, 400);
    ok("휴대폰: 내려가면 위쪽 제목이 나온다", !(await hidden()));
    await p.locator('.idea-doc [data-cite="2"]').first().click();
    await rest(p, 600);
    const at = await p.locator("#opinion-2").boundingBox();
    ok("휴대폰: 인용을 누르면 의견 탭의 그 의견으로 간다", (await p.getByRole("tab", { name: /자유의견/ }).getAttribute("aria-selected")) === "true" && at && at.y >= 0 && at.y < PHONE.height - 160, JSON.stringify(at));
    ok("휴대폰: 가로 넘침 · 오류 없음", !phone.errors.length && (await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth)), phone.errors[0]);
    await phone.ctx.close();
  },
  /** 4.30.0: 목록과 읽는 칸. 좁은 창에서는 읽는 칸이 옆에서 열리고, 그동안 승인 바는 비켜 있다 */
  async "reader"(ok) {
    const name = /정전류 벅 구동 회로와 과열 차단 조건/;
    for (const w of [1440, 1024]) {
      const { ctx, page, errors } = await open({ width: w, height: 800 }, { hash: "p/P-SYN-001", scenario: "studio" });
      await page.getByRole("tab", { name: "목표 · 입력자료 · 산출물" }).click();
      const row = page.locator(".shelf-open").filter({ hasText: name }).first(), bar = page.locator(".studio-bar"), note = page.getByRole("textbox", { name: "보완할 점" });
      await row.waitFor({ timeout: 8000 });
      await note.fill("방열판 두께를 표로");
      await row.click();
      await rest(page, 600);
      if (w >= 1280) {
        ok(`${w}: 고른 산출물을 같은 화면에서 읽고 승인 바도 남는다`, name.test(await page.getByRole("article", { name: "산출물 읽기" }).innerText()) && (await bar.isVisible()));
      } else {
        const side = page.getByRole("dialog").filter({ hasText: name });
        ok(`${w}: 읽는 칸이 옆에서 열리고 승인 바는 비켜 있다`, (await side.count()) === 1 && !(await bar.isVisible()), `${await side.count()} ${await bar.isVisible()}`);
        await page.keyboard.press("Escape");
        await gone(side);
        ok(`${w}: 닫으면 누른 줄로 돌아오고, 적던 보완 글이 그대로 있다`, (await row.evaluate((e) => e === document.activeElement)) && (await bar.isVisible()) && (await note.inputValue()) === "방열판 두께를 표로", await active(page));
      }
      ok(`${w}: 오류 없음`, !errors.length, errors[0]);
      await ctx.close();
    }
  },
  /** 4.30.0: AX가 물은 과제. 머리의 단추에서 답하는 칸까지 한 번에 간다 */
  async "answer"(ok) {
    const project = { ...FIX("core", "^/api/projects$")[0], gate_kind: "stage_input", signal: "ok" };
    const sent = [];
    const routes = {
      "^/api/projects$": [project],
      "^/api/projects/P-SYN-001/dialog$": (r) => { if (r.method() !== "POST") return { items: [], awaiting: { kind: "answer", label: "AI 질문에 답하기", hint: "예산 · 일정 조건을 적어 주세요.", gate_kind: "stage_input" }, busy: false, brief_running: false }; sent.push(r.postDataJSON()); return { ok: true, items: [] }; },
      "^/api/projects/P-SYN-001/(?:revise|commands?)$": (r) => { sent.push(r.postDataJSON()); return { ok: true, status: "accepted" }; },
    };
    const { ctx, page, errors } = await open(PC, { hash: "p/P-SYN-001", routes });
    const go = page.getByRole("button", { name: "질문에 답하기" });
    await go.first().waitFor({ timeout: 8000 });
    ok("「승인」이 아니라 「답변 대기」로 부른다", (await page.getByText("답변 대기", { exact: true }).count()) > 0 && !(await page.getByText("승인할 결과 검토").count()));
    await go.first().click();
    await rest(page, 700);
    const box = page.locator('[data-hl="dialog-answer"]').locator("xpath=ancestor::*[self::section or self::div][.//textarea][1]").locator("textarea");
    ok("누르면 물은 말과 답하는 칸이 보인다", (await box.count()) === 1 && (await box.isVisible()) && (await page.getByText("예산 · 일정 조건을 적어 주세요.").first().isVisible()));
    await box.fill("예산 500만원, 6주");
    await box.press("Enter");
    await rest(page, 500);
    ok("Enter 로 답을 보내고 칸을 비운다", sent.length === 1 && JSON.stringify(sent[0]).includes("예산 500만원, 6주") && (await box.inputValue()) === "", JSON.stringify(sent));
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
  },
  /** 4.30.0: 못 읽은 자료는 못 읽었다고 말한다. 다시 부르는 단추는 제자리에 남아 초점을 잃지 않는다 */
  async "reload"(ok) {
    let state = 500, calls = 0;
    const body = FIX("people", "^/api/changes$");
    const { ctx, page, errors } = await open(PC, { hash: "history", routes: { "^/api/changes$": () => { calls++; return state === 200 ? body : state === 0 ? {} : 500; } } });
    const main = page.locator("main"), again = main.getByRole("button", { name: "다시 불러오기" });
    await again.waitFor({ timeout: 8000 });
    ok("서버가 답하지 않으면 불러오지 못했다고 알린다", /불러오지 못했습니다/.test(await main.innerText()) && !/변경 이력이 없습니다|기록이 없습니다/.test(await main.innerText()), (await main.innerText()).slice(0, 200));
    await again.focus();
    const n = calls;
    await page.keyboard.press("Enter");
    await rest(page, 500);
    ok("다시 불러오기가 또 실패해도 단추와 초점이 그대로다", calls > n && (await again.evaluate((e) => e === document.activeElement)), await active(page));
    state = 0;
    await page.keyboard.press("Enter");
    await rest(page, 500);
    ok("모양이 다른 답도 빈 목록이 아니라 실패로 다룬다", (await again.count()) === 1 && !errors.length, errors[0]);
    state = 200;
    await page.keyboard.press("Enter");
    await rest(page, 700);
    ok("읽고 나면 내용이 나오고 실패 알림은 사라진다", !(await again.count()) && /이수민/.test(await main.innerText()));
    await ctx.close();
  },
  /** 4.30.0: 제안은 그 일이 있는 자리를 연다 */
  async "offer"(ok) {
    const { ctx, page, errors } = await open(PC);
    await page.keyboard.press("Control+k");
    const panel = page.locator(PANEL);
    await panel.getByRole("button", { name: "검토하기" }).waitFor({ timeout: 6000 });
    ok("제안에는 상태가 이름표로 붙고 제목에 되풀이하지 않는다", ((await panel.innerText()).match(/승인 대기/g) || []).length === 1, await panel.innerText());
    await panel.getByRole("button", { name: "검토하기" }).click();
    await page.waitForFunction(() => location.hash.startsWith("#p/P-SYN-002"), null, { timeout: 4000 }).catch(() => {});
    await rest(page, 600);
    ok("승인 제안은 목표와 견주는 탭을 연다", (await page.getByRole("tab", { name: "목표 · 입력자료 · 산출물" }).getAttribute("aria-selected")) === "true", page.url());
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
  },
  /** 4.30.0: 좁은 창에서도 줄이 가운뎃점으로 시작하지 않고, 숫자와 기호 단위가 두 줄로 갈라지지 않는다 */
  async "lines"(ok) {
    for (const [w, font] of [[1280], [960], [390], [320, "large"]]) {
      const { ctx, page } = await open({ width: w, height: 800 }, { font });
      const bad = [];
      for (const h of ["home", "p/P-SYN-001", "p/P-SYN-004", "calendar", "urgent", "models", "settings"]) {
        await page.evaluate((x) => { location.hash = x; }, h);
        await rest(page, 500);
        for (const t of await page.evaluate(tornLines)) bad.push(`${h}: ${t}`);
      }
      ok(`${w}${font ? " 큰 글자" : ""}: 줄이 바르게 바뀐다`, !bad.length, bad.slice(0, 4).join(" / "));
      await ctx.close();
    }
  },
  /** 4.30.0: Windows 대비 테마. 바탕색이 지워져도 고른 것과 고르지 않은 것이 눈으로 갈린다 */
  async "contrast"(ok) {
    const { ctx, page } = await open(PC, { hash: "improve", scenario: "admin", forcedColors: true });
    const look = (sel) => page.locator(`${sel} >> visible=true`).first().evaluate((e) => { const s = getComputedStyle(e); return [s.backgroundColor, s.color, s.outlineStyle, s.borderColor].join(); });
    await page.getByRole("tab", { name: /관제/ }).click();
    await page.getByRole("tab", { name: "팀원 · 권한 설정" }).click();
    await page.locator(".perm-table .switch").first().waitFor();
    ok("켠 손잡이와 끈 손잡이", (await look(".switch[aria-checked=true]")) !== (await look(".switch[aria-checked=false]")), await look(".switch[aria-checked=true]"));
    await page.evaluate(() => { location.hash = "calendar"; });
    await page.locator(".seg.is-on").first().waitFor();
    ok("고른 칸", (await look(".seg.is-on")) !== (await look(".seg:not(.is-on)")), await look(".seg.is-on"));
    await page.evaluate(() => { location.hash = "home"; });
    await page.getByRole("button", { name: "새 과제" }).first().click();
    await page.getByRole("dialog").waitFor();
    ok("창은 테두리로 바탕과 갈린다", await page.getByRole("dialog").evaluate((e) => { const s = getComputedStyle(e); return s.outlineStyle !== "none" || (s.borderTopStyle !== "none" && parseFloat(s.borderTopWidth) >= 1); }));
    await ctx.close();
  },
  /** 4.30.0: 단추를 읽어 주는 이름에 화면에 보이는 말이 그대로 들어 있다. 제안 수처럼 그림으로만 보이던 것도 이름이 말한다 */
  async "names"(ok) {
    for (const [size, screens] of [[PC, ["home", "p/P-SYN-001", "p/P-SYN-004", "calendar", "urgent", "history", "office"]], [PHONE, ["home", "projects", "p/P-SYN-001", "p/P-SYN-004", "calendar", "urgent", "office"]]]) {
      const { ctx, page } = await open(size, { scenario: "flow42" });
      const bad = [];
      for (const h of screens) {
        await page.evaluate((x) => { location.hash = x; }, h);
        await rest(page, 500);
        for (const t of await page.evaluate(unsaidWords)) bad.push(`${h}: ${t}`);
      }
      ok(`${size.width}: 보이는 말과 읽어 주는 이름이 같다`, !bad.length, [...new Set(bad)].slice(0, 5).join(" / "));
      const orb = page.locator("[data-copilot-open]"), count = await orb.locator(".corner-n").getAttribute("data-n").catch(() => null);
      ok(`${size.width}: 코파일럿 단추가 제안 수를 말한다`, !!count && (await orb.getAttribute("aria-label")).includes(`제안 ${count}건`), `${count} · ${await orb.getAttribute("aria-label")}`);
      await ctx.close();
    }
  },
  /** 4.30.0: 휴대폰 「내 AI 연결」 시트. 읽기만 하고, 못 읽었을 때 연결이 없다고 말하지 않는다 */
  async "connect"(ok) {
    const writes = [];
    const show = async (routes = {}) => {
      const o = await open(PHONE, { hash: "home", scenario: "connected", routes });
      o.page.on("request", (r) => { if (r.method() !== "GET" && r.url().includes("/api/me/connect")) writes.push(r.url()); });
      await o.page.locator("[data-copilot-open]").click();
      await o.page.locator(PANEL).getByRole("button", { name: "연결 정보" }).click();
      const sheet = o.page.getByRole("dialog", { name: "내 AI 연결" });
      await sheet.waitFor({ timeout: 4000 });
      await rest(o.page, 700);
      return { ...o, sheet, text: (await sheet.innerText()).replace(/\s+/g, " ") };
    };
    const a = await show();
    ok("다음 요청을 맡을 구독을 말한다", a.text.includes("다음 요청은 GPT가 맡습니다."), a.text.slice(0, 120));
    ok("코파일럿은 닫히고 시트만 남는다", (await a.page.locator(PANEL).count()) === 0);
    ok("내 PC와 구독이 연결 화면과 같은 순서로 선다", (await a.sheet.locator(".route-name h3").allInnerTexts()).map((t) => t.split(/\s/)[0]).join() === "SYN-PC,GPT,Claude,Gemini", (await a.sheet.locator(".route-name h3").allInnerTexts()).join());
    await a.page.keyboard.press("Escape");
    await gone(a.sheet);
    ok("닫으면 초점이 코파일럿 단추로 간다", (await active(a.page)) === "copilot-open", await active(a.page));
    await a.page.locator("[data-copilot-open]").click();
    await a.page.locator(PANEL).getByRole("button", { name: "연결 정보" }).click();
    await a.sheet.getByRole("button", { name: "내 AI 연결 열기" }).click();
    await gone(a.sheet);
    ok("전체 화면으로 이어진다", (await a.page.evaluate(() => location.hash)).includes("models") && (await a.sheet.count()) === 0, await a.page.evaluate(() => location.hash));
    ok("새 화면의 제목에서 읽기 시작한다", /^H1:/.test(await active(a.page)), await active(a.page));
    ok("오류 없음", !a.errors.length, a.errors[0]);
    await a.ctx.close();
    const lost = await show({ "^/api/me/connect$": 503 });
    ok("못 읽으면 연결이 없다고 하지 않는다", lost.text.includes("PC 연결은 서버에 그대로 남아 있습니다.") && !/연결 전|꺼짐|로그인 필요/.test(lost.text), lost.text.slice(0, 160));
    await lost.ctx.close();
    ok("휴대폰에서는 연결을 바꾸지 않는다", !writes.length, writes[0]);
  },
  /** 4.30.0: 휴대폰의 라이브 오피스는 캐릭터가 손끝보다 작다. 그림을 누르면 가장 가까운 캐릭터가 골라지고, 키보드는 캐릭터 단추로 간다 */
  async "office"(ok) {
    const { ctx, page, errors } = await open(PHONE, { hash: "office" });
    const hit = page.locator(".office-hit").first(), name = (await hit.getAttribute("aria-label")).split(" 대기")[0];
    await page.locator(".office-stage").scrollIntoViewIfNeeded();
    const b = await hit.boundingBox();
    await page.touchscreen.tap(b.x + b.width / 2 - 4, b.y + b.height * 0.5);
    const sheet = page.getByRole("dialog");
    await sheet.waitFor({ timeout: 4000 }).catch(() => {});
    ok("그림을 눌러 가장 가까운 캐릭터를 고른다", (await sheet.innerText().catch(() => "")).includes(name), `${name} · ${await sheet.innerText().catch(() => "창 없음")}`);
    await page.keyboard.press("Escape");
    await gone(sheet);
    const s = await page.locator(".office-stage").boundingBox();
    await page.touchscreen.tap(s.x + 8, s.y + 8);
    await rest(page, 400);
    ok("먼 곳을 누르면 아무도 고르지 않는다", (await sheet.count()) === 0);
    await hit.focus();
    await page.keyboard.press("Enter");
    await sheet.waitFor({ timeout: 4000 }).catch(() => {});
    ok("키보드로도 고른다", (await sheet.innerText().catch(() => "")).includes(name));
    ok("오류 없음", !errors.length, errors[0]);
    await ctx.close();
    const pc = await open(PC, { hash: "office" });
    await pc.page.locator(".office-hit").last().click({ position: { x: 29, y: 20 } });
    ok("PC 는 캐릭터를 바로 누른다", (await pc.page.locator('.office-hit[aria-pressed="true"]').count()) === 1);
    await pc.ctx.close();
  },
  async "overflow"(ok) {
    for (const w of [320, 390, 767, 768, 1024, 1279, 1280, 1440]) {
      const { ctx, page } = await open({ width: w, height: 800 });
      const bad = [];
      for (const h of ["home", "calendar", "p/P-SYN-001", "history", "settings", "models"]) {
        await page.evaluate((x) => { location.hash = x; }, h);
        await rest(page, 450);
        const o = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        if (o > 0) bad.push(`${h}+${o}`);
      }
      ok(`${w}: 가로 넘침 없음`, !bad.length, bad.join(" "));
      await ctx.close();
    }
  },
};

let fail = 0;
const only = args.only ? new Set(String(args.only).split(",")) : null;
const jobs = Object.entries(checks).filter(([n]) => !only || only.has(n));
const run = async () => {
  for (let j = jobs.shift(); j; j = jobs.shift()) {
    const [name, fn] = j;
    const lines = [];
    const ok = (label, pass, detail = "") => { if (!pass) fail++; lines.push(`  ${pass ? "통과" : "실패"} ${label}${pass || !detail ? "" : ` (${detail})`}`); };
    await fn(ok).catch((e) => ok("실행", false, e.message.split("\n")[0]));
    console.log([name, ...lines].join("\n"));
  }
};
await Promise.all([run(), run(), run()]);
await browser.close();
server.close();
console.log(fail ? `실패 ${fail}건` : "모두 통과");
process.exit(fail ? 1 : 0);
