#!/usr/bin/env node
// 4.12.2 (ADR 041, 계획안 11.2 · 12.3): 원시 색 클래스 · 임의 hex 클래스를 의미 이름으로 바꾸는 코드모드.
//   - map.json(계획안 codemod-map.json 사본)을 읽는다. 어떤 규칙의 to 가 다른 규칙의 from 이면 멈춘다(두 번 돌려도 같은 결과).
//   - 대상: src/**/*.{ts,tsx}(문자열 조각만, TypeScript AST), src/index.css 의 @apply 줄, index.html 의 <body class>.
//   - 순서: 문자열마다 쌍 규칙 → 아이콘 규칙 → 단일 규칙. 템플릿 ${…} 경계에서 끊긴 단어는 바꾸지 않고 수동 목록에 올린다.
//   - 보고서: dashboard/.codemod-report.json (커밋하지 않음)
// 사용: node scripts/codemod/light-tokens.mjs [--dry | --write | --check] [--rule <id 접두사>] [--files <glob>] [--root <dashboard 경로>] [--quiet]
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const HERE = path.dirname(fileURLToPath(import.meta.url));

// ---------------------------------------------------------------- 단어 나누기
// 한 단어 = [!][변형 접두사:…][바탕 이름][/투명도]. 변형 접두사는 대괄호 밖의 마지막 : 까지.
export function splitWord(w) {
  let imp = "";
  let s = w;
  let depth = 0, lastColon = -1;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (c === "[") depth++;
    else if (c === "]") depth--;
    else if (c === ":" && depth === 0) lastColon = i;
  }
  let variant = lastColon >= 0 ? s.slice(0, lastColon + 1) : "";
  let rest = lastColon >= 0 ? s.slice(lastColon + 1) : s;
  if (rest.startsWith("!")) { imp = "!"; rest = rest.slice(1); }
  // 투명도: 대괄호 밖 마지막 / 뒤가 숫자 또는 [0.xx]
  let alpha = "";
  depth = 0; let slash = -1;
  for (let i = 0; i < rest.length; i++) {
    const c = rest[i];
    if (c === "[") depth++; else if (c === "]") depth--; else if (c === "/" && depth === 0) slash = i;
  }
  if (slash > 0) {
    const a = rest.slice(slash + 1);
    if (/^(\d+(\.\d+)?|\[[0-9.]+%?\])$/.test(a)) { alpha = a; rest = rest.slice(0, slash); }
  }
  return { variant, imp, base: rest, alpha };
}
const joinWord = ({ variant, imp, base, alpha }) => `${variant}${imp}${base}${alpha ? "/" + alpha : ""}`;
// 대소문자: 임의 hex 는 대문자로 맞춰 비교한다
const normBase = (b) => b.replace(/\[#([0-9a-fA-F]{3,8})\]/, (m, h) => `[#${h.toUpperCase()}]`);

// ---------------------------------------------------------------- 규칙 묶음
export function loadMap(file = path.join(HERE, "map.json")) {
  const map = JSON.parse(fs.readFileSync(file, "utf8"));
  const froms = new Set(map.rules.map((r) => normBase(r.from)));
  for (const r of map.rules) if (r.to && froms.has(normBase(r.to))) throw new Error(`규칙 순환: ${r.from} → ${r.to} 의 결과가 다른 규칙의 from 입니다`);
  const byFrom = new Map(map.rules.map((r) => [normBase(r.from), r]));
  const manual = new Map(map.manual.map((m) => [normBase(m.from), m]));
  return { map, byFrom, manual };
}

const globMatch = (pat, word) => pat.endsWith("*") ? word.startsWith(pat.slice(0, -1)) : word === pat;

/**
 * 공백으로 나눈 문자열 하나를 바꾼다. edgeLeft/edgeRight 가 참이면 양 끝 단어가 ${…} 경계에 붙은 것.
 * @returns {{ text: string, changes: {from,to,rule}[], manual: {token,suggest,note}[] }}
 */
export function transformClassString(text, M, { icon = false, edgeLeft = false, edgeRight = false, rulePrefix = "" } = {}) {
  const parts = text.split(/(\s+)/);
  const changes = [], manual = [];
  const wordIdx = parts.map((p, i) => (p && !/^\s+$/.test(p) ? i : -1)).filter((i) => i >= 0);
  const firstW = wordIdx[0], lastW = wordIdx[wordIdx.length - 1];
  const touchesEdge = (i) => (edgeLeft && i === firstW && !/^\s/.test(text)) || (edgeRight && i === lastW && !/\s$/.test(text));
  const words = wordIdx.map((i) => ({ i, ...splitWord(parts[i]) }));
  const done = new Set();
  const allow = (id) => !rulePrefix || id.startsWith(rulePrefix);

  // 1) 쌍 규칙
  for (const pair of M.map.pairs) {
    if (!allow(pair.id)) continue;
    const [fills, darks] = pair.when_all;
    const plain = words.filter((w) => !w.variant && !touchesEdge(w.i));
    const fill = plain.find((w) => fills.includes(normBase(w.base)));
    const dark = plain.find((w) => darks.includes(normBase(w.base)));
    if (!fill || !dark) continue;
    const blocked = words.some((w) => pair.unless_any.some((p) => globMatch(p, w.base)));
    if (blocked) continue;
    for (const w of words) {
      if (done.has(w.i) || touchesEdge(w.i)) continue;
      const full = joinWord(w);
      const fullNorm = `${w.variant}${w.imp}${normBase(w.base)}${w.alpha ? "/" + w.alpha : ""}`;
      let to = pair.replace[fullNorm] || pair.replace[full];
      if (!to && w === dark) to = pair.replace["*dark-text*"];
      else if (!to && !w.variant && pair.replace[normBase(w.base)]) to = joinWord({ ...w, base: pair.replace[normBase(w.base)] });
      if (to && to !== full) { changes.push({ from: full, to, rule: pair.id }); parts[w.i] = to; done.add(w.i); }
    }
  }

  // 2) 아이콘 규칙 · 3) 단일 규칙
  for (const w of words) {
    if (done.has(w.i)) continue;
    const base = normBase(w.base);
    const full = joinWord(w);
    if (touchesEdge(w.i)) {
      if (M.byFrom.has(base) || M.manual.has(base)) manual.push({ token: full, suggest: M.byFrom.get(base)?.to || M.manual.get(base)?.suggest, note: "${…} 경계에서 끊긴 단어" });
      continue;
    }
    if (icon && M.map.icon_rule.applies_to.includes(base) && allow("ICON")) {
      const to = joinWord({ ...w, base: "text-accent-icon" });
      changes.push({ from: full, to, rule: "ICON" }); parts[w.i] = to; continue;
    }
    const r = M.byFrom.get(base);
    if (r && allow(r.from)) {
      if (r.alpha === "consume") {
        if (!w.alpha) {
          if (r.solid === "manual") { manual.push({ token: full, suggest: r.solid_suggest || r.note, note: "단색은 수동" }); continue; }
          if (!r.to) { manual.push({ token: full, suggest: "", note: "투명도 없음" }); continue; }
        }
        const target = r.alpha_map ? r.alpha_map[w.alpha] : r.to;
        if (!target) { manual.push({ token: full, suggest: r.to || "", note: `alpha_map 에 없는 투명도 /${w.alpha}` }); continue; }
        const to = `${w.variant}${w.imp}${target}`;
        changes.push({ from: full, to, rule: r.from }); parts[w.i] = to; continue;
      }
      if (!w.alpha && r.solid === "manual") { manual.push({ token: full, suggest: r.note, note: "단색은 수동" }); continue; }
      const to = joinWord({ ...w, base: r.to });
      if (to !== full) { changes.push({ from: full, to, rule: r.from }); parts[w.i] = to; }
      continue;
    }
    const m = M.manual.get(base);
    if (m) manual.push({ token: full, suggest: m.suggest, note: m.note });
  }
  return { text: parts.join(""), changes, manual };
}

// ---------------------------------------------------------------- 파일별
function loadTs(root) {
  const require = createRequire(path.join(root, "package.json"));
  return require("typescript");
}

function lineOf(text, idx) { let n = 1; for (let i = 0; i < idx && i < text.length; i++) if (text.charCodeAt(i) === 10) n++; return n; }

export function transformTs(text, file, M, ts, opts = {}) {
  const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  // lucide-react 에서 가져온 이름
  const lucide = new Set();
  for (const st of sf.statements) {
    if (ts.isImportDeclaration(st) && st.moduleSpecifier.text === "lucide-react" && st.importClause?.namedBindings && ts.isNamedImports(st.importClause.namedBindings)) {
      for (const el of st.importClause.namedBindings.elements) lucide.add(el.name.text);
    }
  }
  const isIconClass = (node) => {
    // 문자열이 lucide 요소의 className 값(바로, {"…"}, {`…`} 조각)인가
    let p = node.parent;
    if (p && (ts.isTemplateSpan(p) || ts.isTemplateExpression(p))) p = ts.isTemplateSpan(p) ? p.parent : p;
    if (p && ts.isTemplateExpression(p)) p = p.parent;
    if (p && ts.isJsxExpression(p)) p = p.parent;
    if (!p || !ts.isJsxAttribute(p) || p.name.getText() !== "className") return false;
    const el = p.parent?.parent; // JsxAttributes → JsxOpeningElement | JsxSelfClosingElement
    if (!el || !(ts.isJsxOpeningElement(el) || ts.isJsxSelfClosingElement(el))) return false;
    return lucide.has(el.tagName.getText());
  };
  const edits = []; // { start, end, text }
  const changes = [], manual = [];
  const visit = (node) => {
    let start = -1, end = -1, raw = "", edgeLeft = false, edgeRight = false;
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      start = node.getStart(sf) + 1; end = node.getEnd() - 1;
    } else if (ts.isTemplateHead(node)) {
      start = node.getStart(sf) + 1; end = node.getEnd() - 2; edgeRight = true;
    } else if (ts.isTemplateMiddle(node)) {
      start = node.getStart(sf) + 1; end = node.getEnd() - 2; edgeLeft = true; edgeRight = true;
    } else if (ts.isTemplateTail(node)) {
      start = node.getStart(sf) + 1; end = node.getEnd() - 1; edgeLeft = true;
    }
    if (start >= 0 && end >= start) {
      raw = text.slice(start, end);
      if (raw && /[a-z]-/.test(raw)) {
        const r = transformClassString(raw, M, { icon: isIconClass(node), edgeLeft, edgeRight, rulePrefix: opts.rulePrefix });
        const line = lineOf(text, start);
        for (const c of r.changes) changes.push({ file, line, ...c });
        for (const m of r.manual) manual.push({ file, line, ...m });
        if (r.text !== raw) edits.push({ start, end, text: r.text });
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return { out: applyEdits(text, edits), changes, manual };
}

function applyEdits(text, edits) {
  edits.sort((a, b) => b.start - a.start);
  let out = text;
  for (const e of edits) out = out.slice(0, e.start) + e.text + out.slice(e.end);
  return out;
}

export function transformCss(text, file, M, opts = {}) {
  const edits = [], changes = [], manual = [];
  const rx = /@apply\s+([^;}\n]+)/g; let m;
  while ((m = rx.exec(text))) {
    const start = m.index + m[0].length - m[1].length, end = m.index + m[0].length;
    const r = transformClassString(m[1], M, { rulePrefix: opts.rulePrefix });
    const line = lineOf(text, start);
    for (const c of r.changes) changes.push({ file, line, ...c });
    for (const x of r.manual) manual.push({ file, line, ...x });
    if (r.text !== m[1]) edits.push({ start, end, text: r.text });
  }
  return { out: applyEdits(text, edits), changes, manual };
}

export function transformHtml(text, file, M, opts = {}) {
  const m = text.match(/<body class="([^"]*)"/);
  if (!m) return { out: text, changes: [], manual: [] };
  const start = m.index + '<body class="'.length, end = start + m[1].length;
  const r = transformClassString(m[1], M, { rulePrefix: opts.rulePrefix });
  const line = lineOf(text, start);
  return { out: applyEdits(text, r.text !== m[1] ? [{ start, end, text: r.text }] : []), changes: r.changes.map((c) => ({ file, line, ...c })), manual: r.manual.map((x) => ({ file, line, ...x })) };
}

// ---------------------------------------------------------------- 실행
function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) { if (!["node_modules", "dist"].includes(e.name)) walk(p, out); }
    else if (/\.(tsx?)$/.test(e.name) && !/\.test\./.test(e.name) && !e.name.endsWith(".d.ts")) out.push(p);
  }
  return out;
}
function globToRe(g) { return new RegExp("^" + g.split("**").map((s) => s.split("*").map((x) => x.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join("[^/]*")).join(".*") + "$"); }

export function run({ root, mode = "dry", rulePrefix = "", files = "", quiet = false }) {
  const M = loadMap();
  const ts = loadTs(root);
  const rel = (p) => path.relative(root, p).split(path.sep).join("/");
  let targets = [...walk(path.join(root, "src")), path.join(root, "src", "index.css"), path.join(root, "index.html")];
  if (files) { const re = globToRe(files); targets = targets.filter((p) => re.test(rel(p))); }
  const report = { changes: [], manual: [], counts: {} };
  let changedFiles = 0;
  for (const p of targets) {
    if (!fs.existsSync(p)) continue;
    const text = fs.readFileSync(p, "utf8");
    const f = rel(p);
    const r = p.endsWith(".css") ? transformCss(text, f, M, { rulePrefix }) : p.endsWith(".html") ? transformHtml(text, f, M, { rulePrefix }) : transformTs(text, f, M, ts, { rulePrefix });
    report.changes.push(...r.changes); report.manual.push(...r.manual);
    if (r.out !== text) { changedFiles++; if (mode === "write") fs.writeFileSync(p, r.out); }
  }
  for (const c of report.changes) report.counts[c.rule] = (report.counts[c.rule] || 0) + 1;
  fs.writeFileSync(path.join(root, ".codemod-report.json"), JSON.stringify(report, null, 2));
  if (!quiet) {
    const rows = Object.entries(report.counts).sort((a, b) => b[1] - a[1]);
    console.log(`${mode === "write" ? "바꿈" : "바꿀 것"}: ${report.changes.length}곳 · 파일 ${changedFiles}개 · 수동 ${report.manual.length}곳`);
    for (const [k, v] of rows.slice(0, 40)) console.log(`  ${String(v).padStart(5)}  ${k}`);
    if (rows.length > 40) console.log(`  … 규칙 ${rows.length - 40}개 더`);
  }
  return { changes: report.changes.length, manual: report.manual.length, changedFiles };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const a = process.argv.slice(2);
  const get = (k) => { const i = a.indexOf(k); return i >= 0 ? a[i + 1] : ""; };
  const mode = a.includes("--write") ? "write" : a.includes("--check") ? "check" : "dry";
  const root = path.resolve(get("--root") || path.join(HERE, "..", ".."));
  const r = run({ root, mode, rulePrefix: get("--rule"), files: get("--files"), quiet: a.includes("--quiet") });
  if (mode === "check" && r.changes > 0) { console.error(`--check: 아직 바꿀 것이 ${r.changes}곳 있습니다`); process.exitCode = 1; }
}
