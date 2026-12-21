#!/usr/bin/env node
// 4.12.1 (ADR 041, 계획안 3.1 · 14.1): 판을 고정한 impeccable 을 늘 같은 조건으로 부르는 래퍼.
//   - Pro 엔진 · 네트워크 · 업데이트 확인 · 텔레메트리를 끈다(누가 돌려도 같은 규칙 묶음).
//   - 작업 폴더는 dashboard/ — .impeccable/config.json 과 DESIGN.md 를 여기서 찾는다.
//   - 대상이 없으면 `src index.html`.
//   - 종료 코드: impeccable 2(발견)는 --strict 일 때만 1, 1(검사 실패)은 늘 1, 0은 0.
// 사용: npm --prefix dashboard run lint:impeccable -- [--strict] [--json|--github|--sarif] [detect 옵션 · 대상…]
//       Windows cmd 에서도 같은 명령으로 돈다(셸을 거치지 않고 node 로 실행).
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DASH = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const strict = args.includes("--strict");
const rest = args.filter((a) => a !== "--strict");

// 대상(옵션이 아닌 인자)이 없으면 기본 대상을 붙인다. 값을 받는 옵션의 값은 대상이 아니다
const VALUE_OPTS = new Set(["--scope", "--viewport", "--cdp", "--target", "--rule"]);
let hasTarget = false;
for (let i = 0; i < rest.length; i++) {
  const a = rest[i];
  if (VALUE_OPTS.has(a)) { i++; continue; }
  if (!a.startsWith("-")) { hasTarget = true; break; }
}
const cdp = rest.includes("--cdp") || rest.includes("--list-rules") || rest.includes("--changed");
const detectArgs = ["detect", ...rest, ...(!hasTarget && !cdp ? ["src", "index.html"] : [])];

// node_modules/.bin 의 셸 스크립트 대신 패키지의 cli.js 를 node 로 직접 부른다(Windows cmd 호환)
const cli = path.join(DASH, "node_modules", "impeccable", "cli", "bin", "cli.js");
if (!existsSync(cli)) {
  console.error("impeccable 이 설치되지 않았습니다. dashboard 에서 npm ci 를 먼저 실행하세요.");
  process.exit(1);
}
const env = {
  ...process.env,
  IMPECCABLE_PRO: "off",
  IMPECCABLE_OFFLINE: "1",
  IMPECCABLE_NO_UPDATE_CHECK: "1",
  IMPECCABLE_NO_TELEMETRY: "1",
  DO_NOT_TRACK: "1",
};
const r = spawnSync(process.execPath, [cli, ...detectArgs], { cwd: DASH, env, stdio: "inherit" });
if (r.error) { console.error(r.error.message); process.exit(1); }
const code = r.status ?? 1;
if (code === 0) process.exit(0);
if (code === 2) process.exit(strict ? 1 : 0);
process.exit(1);
