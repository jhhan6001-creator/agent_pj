#!/usr/bin/env node
// 4.12.1 (ADR 041, 계획안 14.1): 디자인 규칙 검사 L01 ~ L17. 의존성 없이 Node 내장 모듈만 쓴다.
//   대상: dashboard/src/**/*.{ts,tsx,css} 와 dashboard/index.html (dist · scripts · public · node_modules 제외)
//   주석 안 글자는 예외 주석 말고는 검사하지 않는다. 한 곳이 여러 규칙에 걸리면 번호가 가장 작은 규칙 하나로만 센다.
//   예외 주석(사유 필수): // design-lint-disable-next-line L06: 사유 · /* design-lint-disable-line L07: 사유 */
// 사용: node dashboard/scripts/design-lint.mjs [--json] [--strict] [--rule L01,L02] [파일…]
//   종료 코드: 보고 모드 0, --strict 에서 발견이 있으면 1, 사용법 오류 2.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DASH = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SRC = path.join(DASH, "src");

const RULES = {
  L01: "원시 팔레트 클래스",
  L02: "임의 색 클래스",
  L03: "TS · TSX 색 글자",
  L04: "옛 이름을 색 유틸로",
  L05: "CSS 원시 색",
  L06: "번짐 그림자",
  L07: "그라데이션",
  L08: "유리 남용",
  L09: "hover 들림 · 확대",
  L10: "원시 움직임 값",
  L11: "반복 애니메이션",
  L12: "이모지 아이콘",
  L13: "작은 글자",
  L14: "넓은 자간 · 대문자",
  L15: "임의 층 번호",
  L16: "테마 분기",
  L17: "단계 밖 반경 · 그림자",
};

// ---------------------------------------------------------------- 인자
const argv = process.argv.slice(2);
const opts = { json: false, strict: false, rules: null, files: [] };
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === "--json") opts.json = true;
  else if (a === "--strict") opts.strict = true;
  else if (a === "--rule") { opts.rules = new Set((argv[++i] || "").split(",").filter(Boolean)); }
  else if (a === "-h" || a === "--help") { usage(0); }
  else if (a.startsWith("-")) { console.error(`알 수 없는 옵션: ${a}`); usage(2); }
  else opts.files.push(path.resolve(a));
}
function usage(code) {
  console.log("사용: node scripts/design-lint.mjs [--json] [--strict] [--rule L01,L02] [파일…]");
  process.exit(code);
}
if (opts.rules) for (const r of opts.rules) if (!RULES[r]) { console.error(`알 수 없는 규칙: ${r}`); process.exit(2); }

// ---------------------------------------------------------------- 대상 파일
function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) { if (!["node_modules", "dist"].includes(e.name)) walk(p, out); }
    else if (/\.(tsx?|css)$/.test(e.name) && !/\.test\./.test(e.name)) out.push(p);
  }
  return out;
}
const files = opts.files.length ? opts.files : [...walk(SRC), path.join(DASH, "index.html")];
const rel = (p) => path.relative(DASH, p).split(path.sep).join("/");

// ---------------------------------------------------------------- 주석 · 문자열 범위
// 주석은 같은 길이의 공백으로 바꾸고(줄 위치 유지) 문자열 범위를 모은다. 정규식 글자는 대략 판정한다.
function scan(text, kind) {
  const out = text.split("");
  const strings = []; // [start, end) — 따옴표 안쪽
  const comments = []; // { start, end, text }
  const n = text.length;
  let i = 0;
  const blank = (s, e) => { for (let k = s; k < e; k++) if (out[k] !== "\n") out[k] = " "; };
  const isCode = kind === "ts";
  let lastSig = "";
  while (i < n) {
    const c = text[i], d = text[i + 1];
    if (c === "/" && d === "*") {
      const e = text.indexOf("*/", i + 2); const end = e < 0 ? n : e + 2;
      comments.push({ start: i, end, text: text.slice(i, end) }); blank(i, end); i = end; continue;
    }
    if (kind === "html" && c === "<" && text.startsWith("<!--", i)) {
      const e = text.indexOf("-->", i + 4); const end = e < 0 ? n : e + 3;
      comments.push({ start: i, end, text: text.slice(i, end) }); blank(i, end); i = end; continue;
    }
    if (isCode && c === "/" && d === "/") {
      let e = text.indexOf("\n", i); if (e < 0) e = n;
      comments.push({ start: i, end: e, text: text.slice(i, e) }); blank(i, e); i = e; continue;
    }
    if ((isCode || kind === "css") && (c === '"' || c === "'" || (isCode && c === "`"))) {
      let j = i + 1;
      while (j < n && text[j] !== c) { if (text[j] === "\\") j++; else if (c !== "`" && text[j] === "\n") break; j++; }
      strings.push([i + 1, Math.min(j, n)]); i = j + 1; lastSig = c; continue;
    }
    if (isCode && c === "/" && /[(,=:[!&|?{};+\-*%<>~^]$|^$/.test(lastSig)) {
      // 정규식 글자: 닫는 / 까지 건너뛴다(문자 클래스 안의 / 제외)
      let j = i + 1, cls = false;
      while (j < n && text[j] !== "\n") {
        if (text[j] === "\\") { j += 2; continue; }
        if (text[j] === "[") cls = true; else if (text[j] === "]") cls = false;
        else if (text[j] === "/" && !cls) break;
        j++;
      }
      if (text[j] === "/") { blank(i, j + 1); i = j + 1; lastSig = "/re"; continue; }
    }
    if (!/\s/.test(c)) lastSig = c;
    i++;
  }
  return { code: out.join(""), strings, comments };
}

function lineStarts(text) {
  const s = [0];
  for (let i = 0; i < text.length; i++) if (text[i] === "\n") s.push(i + 1);
  return s;
}
function posOf(starts, idx) {
  let lo = 0, hi = starts.length - 1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (starts[m] <= idx) lo = m; else hi = m - 1; }
  return { line: lo + 1, col: idx - starts[lo] + 1 };
}

// CSS: 위치가 속한 규칙의 선택자(가장 가까운 열린 { 앞)
function cssSelectorAt(code, idx) {
  let depth = 0;
  for (let i = idx; i >= 0; i--) {
    const ch = code[i];
    if (ch === "}") depth++;
    else if (ch === "{") {
      if (depth === 0) {
        let s = i - 1;
        while (s >= 0 && code[s] !== "}" && code[s] !== ";" && code[s] !== "{") s--;
        return code.slice(s + 1, i).trim();
      }
      depth--;
    }
  }
  return "";
}

// ---------------------------------------------------------------- 규칙
const PALETTE = "slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose";
const COLOR_UTIL = "bg|text|border(?:-[trblxyse])?|ring(?:-offset)?|fill|stroke|from|via|to|divide|outline|decoration|shadow|placeholder|caret|accent";
const VARIANT = "(?:[a-z0-9\\[\\]&_=\"'.\\-:]*?:)?";
const re = {
  L01: new RegExp(`(?<![\\w-])${VARIANT}!?(?:${COLOR_UTIL})-(?:(?:${PALETTE})-\\d{2,3}|white|black)(?:\\/(?:\\d+|\\[[^\\]]+\\]))?(?![\\w-])`, "g"),
  L02: /(?<![\w-])[a-z:!-]*-\[(?:#[0-9a-fA-F]{3,8}|rgba?\(|hsla?\()[^\]]*\]|theme\(\s*["']?colors\./g,
  L04: new RegExp(`(?<![\\w-])${VARIANT}!?(?:${COLOR_UTIL})-(?:ink-\\d{3}|brand-ink|brand-bright|st-[a-z]+|seg-[a-z]+)(?:\\/(?:\\d+|\\[[^\\]]+\\]))?(?![\\w-])`, "g"),
  L06cls: /(?<![\w-])[a-z:-]*shadow-glow[\w-]*|--glow-[\w-]+/g,
  L07cls: /(?<![\w-])[a-z:-]*(?:bg-gradient-[\w-]+|bg-\[(?:repeating-)?(?:linear|radial|conic)-gradient[^\]]*\]|from-[\w#\[\]\/.-]+)/g,
  L07inl: /(?:repeating-)?(?:linear|radial|conic)-gradient\(/g,
  L08cls: /(?<![\w-])[a-z:-]*backdrop-(?:blur|filter)[\w\[\]\/.-]*/g,
  L09: /(?<![\w-])(?:[a-z-]+:)*(?:hover|group-hover|focus|focus-visible|focus-within):-?(?:translate-y|scale)-[\w\[\].\/-]+/g,
  L10cls: /(?<![\w-])[a-z:-]*(?:transition-all|duration-\d+|delay-\d+|ease-in(?![\w-])|animate-\[[^\]]*\])/g,
  L10inl: /(?:transition|animation)(?:Duration|Delay)?\s*:\s*[`"'][^`"'\n]*\d(?:\.\d+)?m?s\b|(?:animationDelay|transitionDelay|animationDuration|transitionDuration)\s*:\s*[`"']?[^,}\n]*\d+\s*(?:ms|s)\b/g,
  L11cls: /(?<![\w-])[a-z:-]*(?:animate-(?:pulse|ping|bounce|pulsering|subtle)|live-dot)(?![\w-])/g,
  L12: /[\p{Extended_Pictographic}✓✔✕✖⚠☰]/gu,
  L13cls: /(?<![\w-])[a-z:-]*text-\[(\d+(?:\.\d+)?)(px|rem)\]/g,
  L14cls: /(?<![\w-])[a-z:-]*(?:tracking-(?:wide|wider|widest|eyebrow)|tracking-\[0?\.\d+em\]|uppercase)(?![\w-])/g,
  L15cls: /(?<![\w-])[a-z:-]*-?z-(?:\[[^\]]+\]|[2-5]0)(?![\w-])/g,
  L16: /\b(?:isLight|isDark)\b|theme\s*===?\s*["'](?:light|dark)["']|["'](?:light|dark)["']\s*===?\s*theme\b|(?<![\w-])dark:[\w-]+/g,
  L17cls: /(?<![\w-])[a-z:-]*(?:rounded-sm|rounded-(?:[trblse]{1,2}-)?\[(?!inherit)[^\]]*\]|shadow-(?:sm|md|lg|xl|2xl|inner)|shadow-\[[^\]]*\])(?![\w-])/g,
};

const ALLOW_L03 = (f) => f.startsWith("src/components/office/") || f === "src/lib/theme.ts";
const ALLOW_L07_FILE = (f) => f === "src/components/fx/BorderBeam.tsx" || f === "src/components/fx/SpotlightCard.tsx";
const ALLOW_L16 = (f) => f === "src/lib/theme.ts" || f === "src/pages/MySettingsPage.tsx" || f.startsWith("src/components/office/") || f === "src/styles/light.css";
const DEF_FILE = "src/styles/design-tokens.css"; // 값 정의 파일: L02 · L05 · L06 · L07 · L10 · L15 · L17 제외
const isLightDevice = (sel) => /\.light-(studio|edge|sweep)|\.light-spot|light-beam/.test(sel);

function isChromatic(r, g, b) { return Math.max(r, g, b) - Math.min(r, g, b) > 24; }
function parseColor(s) {
  s = s.trim();
  let m = s.match(/^#([0-9a-f]{3,8})$/i);
  if (m) { let h = m[1]; if (h.length <= 4) h = h.split("").map((x) => x + x).join(""); return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]; }
  m = s.match(/^rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/i);
  if (m) return [+m[1], +m[2], +m[3]];
  return null;
}
// 그림자 값에서 오프셋 0 · 흐림 > 0 · 유채색인 겹이 있으면 번짐
function glowInShadow(val) {
  const layers = val.split(/,(?![^()]*\))/);
  for (const l of layers) {
    if (/\binset\b/.test(l)) continue;
    const color = (l.match(/#[0-9a-f]{3,8}\b|rgba?\([^)]*\)/i) || [])[0];
    if (!color) continue;
    const c = parseColor(color); if (!c || !isChromatic(...c)) continue;
    const nums = l.replace(color, "").trim().split(/\s+/).map((x) => parseFloat(x)).filter((x) => !Number.isNaN(x));
    if (nums.length >= 3 && nums[0] === 0 && nums[1] === 0 && nums[2] > 0) return true;
  }
  return false;
}

// ---------------------------------------------------------------- 검사
const findings = []; // { rule, file, line, col, match, idx }
const disables = []; // { file, line(대상 줄), rules:Set, used:bool, at }

for (const abs of files) {
  if (!fs.existsSync(abs)) continue;
  const file = rel(abs);
  const text = fs.readFileSync(abs, "utf8");
  const ext = path.extname(abs);
  const kind = ext === ".css" ? "css" : ext === ".html" ? "html" : "ts";
  const { code, strings, comments } = scan(text, kind);
  const starts = lineStarts(text);
  const add = (rule, idx, match) => {
    if (opts.rules && !opts.rules.has(rule)) return;
    const { line, col } = posOf(starts, idx);
    findings.push({ rule, file, line, col, match: match.slice(0, 120), idx });
  };
  const each = (rx, s, fn) => { rx.lastIndex = 0; let m; while ((m = rx.exec(s))) { fn(m); if (m[0] === "") rx.lastIndex++; } };

  // 예외 주석
  for (const c of comments) {
    const m = c.text.match(/design-lint-disable-(next-line|line)\s+((?:L\d\d\s*,?\s*)+):\s*(\S.*?)\s*(?:\*\/|-->|\})?\s*$/);
    if (!m) continue;
    const { line } = posOf(starts, c.start);
    const target = m[1] === "next-line" ? line + 1 : line;
    disables.push({ file, line: target, rules: new Set(m[2].match(/L\d\d/g)), used: false, at: line, reason: m[3] });
  }

  // 클래스 문자열이 있는 곳: TS/TSX 는 코드 전체(문자열 포함), CSS 는 @apply 줄, HTML 은 class 속성
  let classText = code;
  if (kind === "css") classText = code.replace(/^(?![^\n]*@apply)[^\n]*$/gm, (l) => " ".repeat(l.length));
  if (kind === "html") classText = code.replace(/[^\n]/g, " ").split("");
  if (kind === "html") {
    const ct = classText;
    each(/class="([^"]*)"/g, code, (m) => { const s = m.index + 7; for (let k = 0; k < m[1].length; k++) ct[s + k] = m[1][k]; });
    classText = ct.join("");
  }

  // L01 · L02 · L04 (클래스)
  each(re.L01, classText, (m) => add("L01", m.index, m[0]));
  if (file !== DEF_FILE) each(re.L02, kind === "css" ? code : classText, (m) => add("L02", m.index, m[0]));
  each(re.L04, classText, (m) => add("L04", m.index, m[0]));

  // L03: TS · TSX 문자열 안의 hex · rgb( · hsl(
  if (kind === "ts" && !ALLOW_L03(file)) {
    for (const [s, e] of strings) {
      const str = text.slice(s, e);
      each(/#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(\s*\d/g, str, (m) => {
        // 주소 조각(#home, #p/…)은 색이 아니다: 앞이 글자이거나 뒤가 / 이면 건너뛴다
        if (m[0].startsWith("#") && (/[\w/]/.test(str[m.index - 1] || "") || str[m.index + m[0].length] === "/")) return;
        add("L03", s + m.index, m[0]);
      });
    }
  }

  // L05: index.css · light.css 의 원시 색
  if (kind === "css" && file !== DEF_FILE) {
    each(/#[0-9a-fA-F]{3,8}\b|\brgba?\(\s*\d[^)]*\)|\bhsla?\(\s*\d[^)]*\)|:\s*(?:white|black)\b/g, code, (m) => {
      if (/^#000$/i.test(m[0]) || /^#0{6}$/i.test(m[0])) { // 마스크용 #000
        const line = code.slice(code.lastIndexOf("\n", m.index) + 1, code.indexOf("\n", m.index));
        if (/mask/i.test(line)) return;
      }
      const sel = cssSelectorAt(code, m.index);
      if (/^@media \(forced-colors/.test(sel)) return;
      add("L05", m.index, m[0]);
    });
  }

  // L06 번짐 그림자
  if (file !== DEF_FILE) {
    each(re.L06cls, kind === "css" ? code : classText, (m) => add("L06", m.index, m[0]));
    if (kind === "css") {
      each(/box-shadow\s*:\s*([^;}]+)/g, code, (m) => {
        const sel = cssSelectorAt(code, m.index);
        if (isLightDevice(sel)) return;
        if (glowInShadow(m[1])) add("L06", m.index, m[0]);
      });
      each(/drop-shadow\(([^)]*\)?[^)]*)\)/g, code, (m) => { const c = parseColor((m[1].match(/#[0-9a-f]{3,8}|rgba?\([^)]*\)/i) || [""])[0]); if (c && isChromatic(...c)) add("L06", m.index, m[0]); });
    } else {
      each(/shadow-\[([^\]]+)\]/g, classText, (m) => { if (glowInShadow(m[1].replace(/_/g, " "))) add("L06", m.index, m[0]); });
      each(/boxShadow\s*:\s*[`"']([^`"']+)/g, code, (m) => { if (glowInShadow(m[1])) add("L06", m.index, m[0]); });
    }
  }

  // L07 그라데이션
  if (file !== DEF_FILE && !ALLOW_L07_FILE(file)) {
    if (kind !== "css") each(re.L07cls, classText, (m) => add("L07", m.index, m[0]));
    else each(re.L07cls, classText, (m) => add("L07", m.index, m[0]));
    const target = kind === "ts" ? strings.map(([s, e]) => [s, text.slice(s, e)]) : [[0, code]];
    for (const [off, s] of target) each(re.L07inl, s, (m) => {
      if (kind === "css") { const sel = cssSelectorAt(code, off + m.index); if (isLightDevice(sel)) return; }
      add("L07", off + m.index, m[0]);
    });
  }

  // L08 유리 남용
  if (kind === "css") {
    each(/(?:-webkit-)?backdrop-filter\s*:/g, code, (m) => { const sel = cssSelectorAt(code, m.index); if (!/\.glass/.test(sel) && file !== DEF_FILE) add("L08", m.index, m[0]); });
    each(re.L08cls, classText, (m) => add("L08", m.index, m[0]));
  } else each(re.L08cls, classText, (m) => add("L08", m.index, m[0]));

  // L09 hover 들림 · 확대
  each(re.L09, classText, (m) => add("L09", m.index, m[0]));
  if (kind === "css") each(/transform\s*:\s*([^;}]+)/g, code, (m) => {
    const sel = cssSelectorAt(code, m.index);
    if (!/:hover|:focus/.test(sel)) return;
    if (/translateY\(\s*-|scale\(\s*1\.\d*[1-9]/.test(m[1])) add("L09", m.index, m[0]);
  });

  // L10 원시 움직임 값
  if (file !== DEF_FILE) {
    each(re.L10cls, classText, (m) => add("L10", m.index, m[0]));
    if (kind === "ts") each(re.L10inl, code, (m) => add("L10", m.index, m[0]));
    if (kind === "css") {
      each(/transition(?:-duration)?\s*:\s*([^;}]+)/g, code, (m) => { if (/(?<![\w-])\d*\.?\d+m?s\b/.test(m[1].replace(/var\([^)]*\)/g, ""))) add("L10", m.index, m[0]); if (/\ball\b/.test(m[1])) add("L10", m.index, m[0]); });
      each(/(?<![\w-])ease-in(?![\w-])/g, code, (m) => add("L10", m.index, m[0]));
    }
  }

  // L11 반복 애니메이션
  each(re.L11cls, classText, (m) => add("L11", m.index, m[0]));
  if (kind === "ts") each(/animate-spin/g, classText, (m) => {
    const lineEnd = classText.indexOf("\n", m.index); const lineStart = classText.lastIndexOf("\n", m.index);
    if (!/motion-reduce:animate-none/.test(classText.slice(lineStart, lineEnd))) add("L11", m.index, m[0]);
  });
  if (kind === "css") each(/animation\s*:[^;}]*\binfinite\b/g, code, (m) => {
    const sel = cssSelectorAt(code, m.index);
    if (/light-sweep|beam|\.skel|animate-spin|\.office-|\.fx-strip/.test(sel)) return; // .fx-strip: 실제로 AI 가 도는 동안에만 켜지는 이펙트 띠(ADR 061)
    add("L11", m.index, m[0]);
  });

  // L12 이모지 아이콘 (코드 · 문자열 · JSX 글자. 주석 제외)
  if (kind === "ts") each(re.L12, code, (m) => { if (file === "src/components/PlanReviewBoard.tsx" && /[✅👍]/u.test(m[0])) return; add("L12", m.index, m[0]); });

  // L13 작은 글자
  each(re.L13cls, classText, (m) => { const v = +m[1], u = m[2]; if ((u === "px" && v < 13) || (u === "rem" && v < 0.8667)) add("L13", m.index, m[0]); });
  if (kind === "css") each(/font-size\s*:\s*(\d*\.?\d+)(px|rem)\b/g, code, (m) => { const v = +m[1]; if ((m[2] === "px" && v < 13) || (m[2] === "rem" && v < 0.8667 && v !== 0.8)) add("L13", m.index, m[0]); });

  // L14 넓은 자간 · 대문자
  each(re.L14cls, classText, (m) => add("L14", m.index, m[0]));
  if (kind === "css") {
    each(/letter-spacing\s*:\s*\+?0?\.\d+em/g, code, (m) => add("L14", m.index, m[0]));
    each(/text-transform\s*:\s*uppercase/g, code, (m) => add("L14", m.index, m[0]));
  }

  // L15 임의 층 번호
  if (file !== DEF_FILE) {
    each(re.L15cls, classText, (m) => add("L15", m.index, m[0]));
    if (kind === "css") each(/z-index\s*:\s*(\d+)/g, code, (m) => { if (+m[1] >= 2) add("L15", m.index, m[0]); });
    if (kind === "ts") each(/zIndex\s*:\s*(\d+)/g, code, (m) => { if (+m[1] >= 2) add("L15", m.index, m[0]); });
  }

  // L16 테마 분기
  if (!ALLOW_L16(file)) each(re.L16, kind === "ts" ? code : classText, (m) => add("L16", m.index, m[0]));

  // L17 단계 밖 반경 · 그림자
  if (file !== DEF_FILE) each(re.L17cls, classText, (m) => add("L17", m.index, m[0]));
}

// ---------------------------------------------------------------- 정리: 한 곳 한 규칙, 예외 적용
findings.sort((a, b) => a.file.localeCompare(b.file) || a.idx - b.idx || a.rule.localeCompare(b.rule));
const kept = [];
const seen = new Map(); // file:idx → rule
for (const f of findings) {
  // 같은 위치(겹치는 범위 시작)가 이미 더 작은 규칙에 잡혔으면 건너뛴다
  const key = `${f.file}:${f.idx}`;
  if (seen.has(key)) continue;
  seen.set(key, f.rule);
  const d = disables.find((x) => x.file === f.file && x.line === f.line && x.rules.has(f.rule));
  if (d) { d.used = true; continue; }
  kept.push(f);
}
const result = { version: 1, rules: {}, total: 0 };
for (const id of Object.keys(RULES)) {
  if (opts.rules && !opts.rules.has(id)) continue;
  const items = kept.filter((f) => f.rule === id).map(({ file, line, col, match }) => ({ file, line, col, match }));
  result.rules[id] = { name: RULES[id], count: items.length, items };
  result.total += items.length;
}
const unused = disables.filter((d) => !d.used && (!opts.rules || [...d.rules].some((r) => opts.rules.has(r))));
result.unusedDisables = { count: unused.length, items: unused.map(({ file, at, rules }) => ({ file, line: at, rules: [...rules] })) };
if (opts.strict) result.total += unused.length;

if (opts.json) fs.writeSync(1, JSON.stringify(result, null, 2) + "\n"); // 파이프에서도 잘리지 않게 동기 쓰기
else {
  for (const [id, r] of Object.entries(result.rules)) {
    if (!r.count) continue;
    console.log(`${id} ${r.name}: ${r.count}`);
    for (const it of r.items.slice(0, 5)) console.log(`   ${it.file}:${it.line}:${it.col}  ${it.match}`);
    if (r.items.length > 5) console.log(`   … 외 ${r.items.length - 5}곳`);
  }
  if (unused.length) console.log(`쓰이지 않은 예외 주석: ${unused.length}${opts.strict ? " (--strict 에서 발견으로 센다)" : ""}`);
  console.log(`합계 ${result.total}`);
}
process.exitCode = opts.strict && result.total > 0 ? 1 : 0;
