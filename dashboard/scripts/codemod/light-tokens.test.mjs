// 4.12.2 (계획안 12.3 11): 코드모드 시험. node --test scripts/codemod/
import { test } from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { loadMap, splitWord, transformClassString, transformTs, transformCss, transformHtml } from "./light-tokens.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const ts = createRequire(path.join(ROOT, "package.json"))("typescript");
const M = loadMap();
const tx = (s, o) => transformClassString(s, M, o).text;

test("단어 나누기: 변형 · important · 투명도", () => {
  assert.deepEqual(splitWord("md:hover:!bg-[#01B2BA]/[0.06]"), { variant: "md:hover:", imp: "!", base: "bg-[#01B2BA]", alpha: "[0.06]" });
  assert.deepEqual(splitWord("data-[state=open]:text-zinc-400"), { variant: "data-[state=open]:", imp: "", base: "text-zinc-400", alpha: "" });
});

test("변형 접두사는 그대로, 투명도 유지", () => {
  assert.equal(tx("hover:text-zinc-100 text-zinc-400"), "hover:text-fg-strong text-fg-muted");
  assert.equal(tx("bg-rose-500/20 md:bg-ink-850/80"), "bg-danger-led/20 md:bg-surface/80");
  assert.equal(tx("bg-[#0a0c10]"), "bg-canvas"); // 소문자 hex
});

test("투명도 흡수(consume)", () => {
  assert.equal(tx("border border-white/[0.06] hover:border-white/15"), "border border-line hover:border-line-strong");
  assert.equal(tx("divide-y divide-white/[0.05]"), "divide-y divide-line");
  const r = transformClassString("border-white/30", M);
  assert.equal(r.text, "border-white/30"); // alpha_map 에 없음 → 수동
  assert.equal(r.manual.length, 1);
});

test("단색이 수동인 규칙은 바꾸지 않는다", () => {
  const r = transformClassString("bg-white text-zinc-900", M);
  assert.equal(r.text, "bg-fg-strong text-surface"); // 반전 쌍이 먼저
  const r2 = transformClassString("rounded bg-white", M);
  assert.equal(r2.text, "rounded bg-white");
  assert.equal(r2.manual[0].token, "bg-white");
});

test("쌍 규칙: 청록 채움 + 어두운 글자", () => {
  assert.equal(tx("bg-[#01B2BA] text-[#041416] hover:bg-[#01B2BA]/90"), "bg-accent-solid text-fg-on-accent hover:bg-accent-solid-hover");
  assert.equal(tx("bg-brand text-ink-950"), "bg-accent-solid text-fg-on-accent");
});

test("쌍 규칙: 그라데이션이 같이 있으면 적용하지 않는다", () => {
  assert.equal(tx("bg-gradient-to-r from-brand to-brand-bright text-[#041416]"), "bg-gradient-to-r from-brand to-brand-bright text-fg-on-accent");
});

test("아이콘 규칙: lucide 요소 className 이면 accent-icon, 일반 span 이면 accent", () => {
  const src = `import { Sparkles } from "lucide-react";\nexport const A = () => (<div><Sparkles className="h-4 w-4 text-brand" /><span className="text-brand">x</span><Sparkles className={\`h-4 \${1 ? "text-brand" : ""}\`} /></div>);\n`;
  const r = transformTs(src, "a.tsx", M, ts);
  assert.match(r.out, /<Sparkles className="h-4 w-4 text-accent-icon" \/>/);
  assert.match(r.out, /<span className="text-accent">/);
});

test("템플릿 조각과 ${} 경계 단어", () => {
  const src = "const c = `text-zinc-400 bg-ink-${n} ${x}text-zinc-300 hover:text-zinc-100`;\n";
  const r = transformTs(src, "b.ts", M, ts);
  assert.equal(r.out, "const c = `text-fg-muted bg-ink-${n} ${x}text-zinc-300 hover:text-fg-strong`;\n");
  assert.ok(r.manual.some((m) => m.token === "text-zinc-300"));
});

test("코드 · 주석은 건드리지 않는다", () => {
  const src = "// text-zinc-400\nconst textZinc = 1; /* bg-ink-900 */\nconst s = 'text-zinc-400';\n";
  assert.equal(transformTs(src, "c.ts", M, ts).out, "// text-zinc-400\nconst textZinc = 1; /* bg-ink-900 */\nconst s = 'text-fg-muted';\n");
});

test("@apply 줄과 body class", () => {
  assert.equal(transformCss(".x { @apply text-zinc-300 bg-ink-800; color: #fff; }\n", "i.css", M).out, ".x { @apply text-fg-secondary bg-surface-subtle; color: #fff; }\n");
  assert.equal(transformHtml('<body class="bg-ink-950 text-zinc-200">', "index.html", M).out, '<body class="bg-canvas text-fg">');
});

test("바꿀 것 없는 문자열과 두 번 실행", () => {
  assert.equal(tx("flex items-center gap-2"), "flex items-center gap-2");
  const once = tx("text-zinc-400 border-white/10 bg-[#01B2BA] text-[#041416]");
  assert.equal(tx(once), once);
});

test("규칙 to 가 다른 규칙 from 이 아니다(멱등 조건)", () => {
  const froms = new Set(M.map.rules.map((r) => r.from));
  for (const r of M.map.rules) assert.ok(!r.to || !froms.has(r.to), `${r.from} → ${r.to}`);
});
