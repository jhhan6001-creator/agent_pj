// 4.19.0: 조작 검사. 화면 캡처로는 보이지 않는 것(초점 복귀 · 빠른 재열기 · 고정 폭 · 가로 넘침 · 전송 의도)을 합성 자료로 확인한다.
//   node scripts/shots/interactions.mjs [--only 이름,이름] [--dist 경로]
import path from "node:path";
import { DASH, launch, newContext, parseArgs, serveDist } from "./rig.mjs";

const args = parseArgs(process.argv.slice(2));
const { server, url } = await serveDist(args.dist ? path.resolve(args.dist) : path.join(DASH, "dist"));
const browser = await launch();
const PC = { width: 1440, height: 900 };
const PHONE = { width: 390, height: 844 };

async function open(size, { hash = "home", scenario = "", init, reducedMotion, font, stream } = {}) {
  const ctx = await newContext(browser, { size, theme: "light", scenario, reducedMotion, font });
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
const active = (page) => page.evaluate(() => {
  const a = document.activeElement;
  return !a || a === document.body ? "body" : a.hasAttribute("data-copilot-open") ? "copilot-open" : `${a.tagName}:${(a.getAttribute("aria-label") || a.textContent || "").trim().slice(0, 30)}`;
});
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
    await page.waitForTimeout(260);
    ok("행 위치에 정확히 놓인다", (await mark("업무")).off === 0, JSON.stringify(await mark("업무")));
    ok("글자 위치는 그대로", (await lefts()) === l0);
    ok("새 화면 제목에 초점", (await active(page)).startsWith("H1:긴급"), await active(page));
    await link(/현황 홈/).click();
    await link(/지식/).click();
    ok("먼 행은 새 자리에서 나타난다", (await mark("업무")).move === "appear" && (await mark("업무")).off === 0, JSON.stringify(await mark("업무")));
    await link(/내 설정/).click();
    ok("다른 묶음이면 원래 묶음 표시가 사라진다", !(await mark("업무")).shown && (await mark("개인 설정")).move === "appear");
    ok("선택은 한 곳", (await page.locator("nav [aria-current=page]").count()) === 1);
    ok("장식은 클릭을 가로채지 않는다", (await mark("업무")).hits === "none");
    for (const n of [/현황 홈/, /긴급/, /일정/, /리서치/]) await link(n).click({ noWaitAfter: true });
    await page.waitForTimeout(700);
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
      await page.waitForTimeout(200);
      const y0 = await page.evaluate(() => Math.round(Math.max(scrollY, document.body.scrollTop)));
      await go.focus();
      const y1 = await page.evaluate(() => Math.round(Math.max(scrollY, document.body.scrollTop)));
      await go.press("Enter");
      await page.locator("[data-stage-line]").first().waitFor();
      await page.waitForTimeout(500);
      ok(`${w}: 과제는 맨 위에서 제목 초점`, (await page.evaluate(() => Math.max(scrollY, document.body.scrollTop))) === 0 && (await active(page)).startsWith("H1:"), await active(page));
      if (w > 768) await page.getByRole("button", { name: "오늘 할 일" }).click(); else await page.getByLabel("오늘 할 일로 돌아가기").click();
      await page.waitForTimeout(900);
      const y2 = await page.evaluate(() => Math.round(Math.max(scrollY, document.body.scrollTop)));
      ok(`${w}: 돌아오면 같은 스크롤`, Math.abs(y2 - y1) < 3 && y1 > 0, `${y0} ${y1} ${y2}`);
      ok(`${w}: 돌아오면 누른 행에 초점`, (await active(page)).includes("과제 계획 보기"), await active(page));
      await page.goForward();
      await page.waitForTimeout(500);
      ok(`${w}: 앞으로 가면 떠날 때 탭`, (await page.getByRole("tab", { selected: true }).first().innerText()).includes("과제 계획"));
      await ctx.close();
    }
    const { ctx, page } = await open(PC, { hash: "calendar" });
    await page.getByLabel("과제 필터").selectOption("P-SYN-001");
    await page.locator(".fc-next-button").click();
    const t = await page.locator(".fc-toolbar-title").innerText();
    const reqs = [];
    page.on("request", (r) => reqs.push(r.url()));
    await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link", { name: /일정 및 달력/ }).click();
    await page.waitForTimeout(300);
    ok("같은 메뉴를 다시 눌러도 달력을 다시 조회하지 않는다", !reqs.some((u) => /calendar/.test(u)), reqs[0]);
    await page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link", { name: /VCSEL/ }).click();
    await page.locator("[data-stage-line]").waitFor();
    await page.goBack();
    await page.locator(".fc-toolbar-title").waitFor();
    ok("달력 기준일과 필터 유지", (await page.locator(".fc-toolbar-title").innerText()) === t && (await page.getByLabel("과제 필터").inputValue()) === "P-SYN-001");
    await ctx.close();
  },
  async "tabs"(ok) {
    for (const size of [PC, PHONE]) {
      const { ctx, page } = await open(size, { hash: "p/P-SYN-001" });
      const w = size.width;
      const list = page.getByRole("tablist", { name: "과제 화면" });
      await list.waitFor();
      const bar = () => list.evaluate((l) => { const m = l.querySelector(".page-tab-bar").getBoundingClientRect(), t = l.querySelector("[aria-selected=true]").getBoundingClientRect(), b = l.getBoundingClientRect();
        return { slide: l.querySelector(".page-tab-bar").dataset.slide, off: Math.round(Math.abs(m.left - t.left) + Math.abs(m.width - t.width)), seen: t.left >= b.left - 1 && t.right <= b.right + 1 }; });
      await list.getByRole("tab").nth(1).click();
      ok(`${w}: 옆 탭은 밑줄이 이동`, (await bar()).slide === "true");
      await page.waitForTimeout(260);
      ok(`${w}: 밑줄 폭과 자리 일치`, (await bar()).off <= 1, JSON.stringify(await bar()));
      await list.getByRole("tab").nth(1).press("End");
      await page.waitForTimeout(100);
      ok(`${w}: 먼 탭은 바로 놓이고 잘리지 않는다`, (await bar()).slide === "false" && (await bar()).seen && (await bar()).off <= 1, JSON.stringify(await bar()));
      ok(`${w}: 탭과 패널 연결`, await page.evaluate(() => { const t = document.querySelector('[role=tablist][aria-label="과제 화면"] [aria-selected=true]'); return document.getElementById(t.getAttribute("aria-controls"))?.getAttribute("aria-labelledby") === t.id; }));
      if (w < 768) ok("휴대폰 탭 높이 44 이상", (await list.getByRole("tab").evaluateAll((n) => Math.min(...n.map((x) => x.offsetHeight)))) >= 44);
      await ctx.close();
    }
  },
  async "press"(ok) {
    const { ctx, page } = await open(PC);
    const b = page.getByRole("button", { name: "새 과제" });
    const r = await b.boundingBox();
    await page.mouse.move(r.x + 1, r.y + r.height / 2);
    await page.mouse.down();
    await page.waitForTimeout(200);
    const d = await b.boundingBox();
    ok("누르는 동안 클릭 면적이 그대로", Math.abs(d.width - r.width) < 0.1 && Math.abs(d.height - r.height) < 0.1);
    await page.mouse.up();
    await page.getByRole("dialog").waitFor({ timeout: 2000 });
    ok("가장자리를 눌러도 실행된다", true);
    await ctx.close();
  },
  async "short"(ok) {
    const { ctx, page } = await open({ width: 1280, height: 560 });
    const last = page.getByRole("navigation", { name: "주 메뉴" }).getByRole("link", { name: /내 설정/ });
    await last.focus();
    await page.waitForTimeout(100);
    ok("낮은 창에서도 마지막 메뉴에 닿는다", await last.evaluate((n) => { const r = n.getBoundingClientRect(); return n.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }));
    await ctx.close();
  },
  async "phone-focus"(ok) {
    const { ctx, page } = await open(PHONE);
    await page.locator("[data-copilot-open]").click();
    await page.waitForTimeout(650);
    ok("열면 제목에 초점(키보드를 띄우지 않음)", (await active(page)).startsWith("H2:"), await active(page));
    for (let i = 0; i < 25; i++) await page.keyboard.press("Tab");
    ok("Tab 이 시트 안에서 돈다", await page.evaluate((s) => !!document.activeElement?.closest(s), PANEL));
    await page.getByLabel("코파일럿 닫기").click();
    ok("닫으면 호출 단추로 복귀", (await active(page)) === "copilot-open", await active(page));
    const both = [];
    for (let i = 0; i < 12; i++) { both.push(await page.evaluate(() => `${!!document.querySelector(".copilot-panel")}/${!!document.querySelector(".copilot-scrim")}`)); await page.waitForTimeout(60); }
    ok("시트와 배경이 함께 사라진다", both.every((x) => x === "true/true" || x === "false/false") && both.at(-1) === "false/false", both.join(" "));
    ok("본문 위에 떠 있는 호출 단추가 없다", await page.evaluate(() => [...document.querySelectorAll("[data-copilot-open]")].every((n) => n.closest("header"))));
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
      await page.waitForTimeout(700);
      ok(`${size.width}: 20번 여닫은 뒤 열린 상태 유지`, (await page.locator(PANEL).getAttribute("data-state").catch(() => "")) === "open");
      ok(`${size.width}: 창은 하나, 오류 없음`, (await page.locator(PANEL).count()) === 1 && !errors.length, errors[0]);
      await ctx.close();
    }
  },
  async "dock"(ok) {
    for (const [w, font] of [[1024], [1279], [1280], [1366], [1440], [1440, "large"], [1920]]) {
      const { ctx, page } = await open({ width: w, height: 900 }, { font, init: () => localStorage.setItem("rdax.copilotDock", "1") });
      await page.locator("[data-copilot-open]").click();
      await page.waitForTimeout(250);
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
    await page.waitForTimeout(250);
    ok("Esc 로 닫힌다", (await page.locator(PANEL).count()) === 0);
    await page.getByRole("button", { name: "병목·지연 보고" }).first().click();
    await page.waitForTimeout(300);
    await page.keyboard.press("Control+k");
    await page.waitForTimeout(200);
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
    await page.waitForTimeout(400);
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
    await page.waitForTimeout(100);
    ok("예시는 채우기만 한다", (await box.inputValue()).length > 3 && !chats.length);
    await box.fill("내가 쓰던 글");
    await page.getByRole("group", { name: "질문 예시" }).getByRole("button").first().click();
    ok("쓰던 글을 지우지 않는다", (await box.inputValue()).startsWith("내가 쓰던 글\n"), await box.inputValue());
    await page.keyboard.press("Escape");
    await page.waitForTimeout(250);
    const home = page.locator('[data-desk="now"] input, [data-desk="now"] textarea').first();
    await home.fill("이번 주 마감 알려줘");
    await home.press("Enter");
    await page.waitForTimeout(400);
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
    await page.waitForTimeout(150);
    ok("연타해도 요청은 하나", (await n()) === 1, String(await n()));
    ok("첫 글자 전 문구", /응답 기다리는 중/.test(await log.innerText()));
    const moving = () => panel.evaluate((p) => { const own = new Set(); document.getAnimations().forEach((a) => { const t = a.effect?.target; if (a.playState === "running" && a.effect.getTiming().iterations === Infinity && t?.checkVisibility?.()) own.add(t.closest?.("svg,.ai-glyph,.light-sweep,.copilot-caret") ?? t); }); return [...own].map((x) => String(x.className?.baseVal ?? x.className)); });
    await page.clock.runFor(10_500);
    ok("10초가 넘으면 기다린다고 알린다", /아직 응답을 기다리고 있어요/.test(await log.innerText()), await log.innerText());
    await emit(0, "status", { text: "자료 찾는 중…", session_id: "cp_a" });
    await emit(0, "delta", { text: "가나다라 ".repeat(400) });
    await page.waitForTimeout(150);
    const end = () => log.evaluate((e) => Math.round(e.scrollHeight - e.scrollTop - e.clientHeight));
    ok("바닥에서는 답을 따라간다", (await end()) <= 2, String(await end()));
    const m = await moving();
    ok("끝없이 도는 신호는 하나 이하", m.length <= 1, m.join(" | "));
    await log.evaluate((e) => { e.scrollTop = 40; });
    await page.waitForTimeout(80);
    await emit(0, "delta", { text: "추가 ".repeat(300) });
    await page.waitForTimeout(150);
    ok("위로 읽으면 줄이 그대로", (await log.evaluate((e) => e.scrollTop)) === 40);
    await page.getByRole("button", { name: "새 답변", exact: true }).click();
    ok("새 답변 단추는 끝으로", (await end()) <= 2 && (await page.getByRole("button", { name: "새 답변", exact: true }).count()) === 0);

    await box.fill("A 초안");
    await go("p/P-SYN-002");
    ok("다른 과제에는 초안 · 이력이 섞이지 않는다", (await box.inputValue()) === "" && !(await log.innerText()).includes("측정 조건 정리"));
    await box.fill("둘째 질문");
    await box.press("Enter");
    await page.waitForTimeout(120);
    const b = await body(1);
    ok("보낸 과제 · 이력이 정확하다", (await n()) === 2 && b.view_context.project_id === "P-SYN-002" && !b.history?.length && !b.session_id, JSON.stringify(b));
    await emit(0, "client_action", { type: "navigate", route: "calendar" });
    await emit(0, "done", { elapsed_ms: 1200, session_id: "cp_a", sources: [], followups: [] });
    await page.evaluate(() => window.__chat[0].close());
    await page.waitForTimeout(250);
    ok("앞 대화의 화면 이동이 끼어들지 않는다", (await page.evaluate(() => location.hash)) === "#p/P-SYN-002");
    ok("새 답변 도착을 한 줄로 알린다", (await panel.getByText(/대화에 새 답변/).count()) === 1);
    await page.getByRole("button", { name: "중지", exact: true }).or(page.getByRole("button", { name: /중지/ })).first().click();
    await page.waitForTimeout(200);
    ok("중지하면 수신 중지로 표시", (await page.locator("[data-copilot-stopped]").count()) === 1 && (await page.evaluate(() => window.__chat[1].aborted)));
    await go("p/P-SYN-001");
    ok("돌아오면 초안이 그대로", (await box.inputValue()) === "A 초안", await box.inputValue());
    ok("안내한 화면은 단추로 남는다", (await page.getByRole("button", { name: "안내한 화면 열기" }).count()) === 1);

    await box.press("Enter");
    await page.waitForTimeout(120);
    ok("이어 물으면 같은 대화", (await body(2)).session_id === "cp_a" && (await body(2)).history.length >= 1, JSON.stringify(await body(2)));
    await emit(2, "delta", { text: "부분 답변입니다" });
    await panel.getByRole("button", { name: "코파일럿 닫기" }).click();
    await page.waitForTimeout(250);
    ok("닫아도 요청을 끊지 않는다", !(await page.evaluate(() => window.__chat[2].aborted)));
    await page.evaluate(() => window.__chat[2].close());
    await page.waitForTimeout(150);
    ok("닫힌 동안 온 결과를 단추에 표시", /새 답변 1건/.test((await page.locator("[data-copilot-open]").getAttribute("aria-label")) ?? ""));
    await page.locator("[data-copilot-open]").click();
    await page.waitForTimeout(250);
    ok("끊긴 답은 부분을 남기고 미완료로 표시", /부분 답변입니다/.test(await log.innerText()) && (await page.locator("[data-copilot-incomplete]").count()) === 1);
    ok("저절로 다시 보내지 않는다", (await n()) === 3);
    await page.getByRole("button", { name: "다시 시도" }).click();
    await page.waitForTimeout(120);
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
    await page.waitForTimeout(150);
    await page.evaluate(() => { const c = window.__chat[0]; c.push("delta", { text: "긴 답 ".repeat(700) }); c.push("done", { elapsed_ms: 900, sources: [], followups: [] }); c.close(); });
    await box.fill("이어 쓸 말");
    await page.waitForTimeout(250);
    await log.evaluate((e) => { e.scrollTop = 60; });
    await page.waitForTimeout(80);
    await page.locator("main .group").filter({ hasText: /^정식 과제/ }).first().click({ timeout: 4000 });
    await page.waitForTimeout(400);
    ok("상세창이 열리면 대화는 비킨다", (await page.locator(".inspector").count()) === 1 && !(await panel.isVisible()));
    await page.getByRole("button", { name: "대화로 돌아가기" }).click({ timeout: 3000 });
    await page.waitForTimeout(400);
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
    await page.getByRole("button", { name: /산출물|스펙|설계/ }).or(page.getByRole("tab", { name: /산출물|스펙|설계/ })).first().click();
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
  async "overflow"(ok) {
    for (const w of [320, 390, 767, 768, 1024, 1279, 1280, 1440]) {
      const { ctx, page } = await open({ width: w, height: 800 });
      const bad = [];
      for (const h of ["home", "calendar", "p/P-SYN-001", "settings", "models"]) {
        await page.evaluate((x) => { location.hash = x; }, h);
        await page.waitForTimeout(450);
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
