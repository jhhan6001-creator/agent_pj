"""화면 코드(dashboard/src)를 시험에서 읽고 돌리는 도구. 순수 함수는 esbuild 로 묶어 node 에서 그대로 실행한다."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"

needs_node = pytest.mark.skipif(
    not (shutil.which("node") and (DASH / "node_modules" / "esbuild").is_dir()),
    reason="node 와 dashboard/node_modules 필요 (dashboard 에서 npm ci)")

_RUN = """
const { buildSync } = require("esbuild");
const job = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = buildSync({ stdin: { contents: job.code, resolveDir: job.dir, loader: "ts" }, bundle: true, write: false,
  platform: "node", format: "cjs", jsx: "automatic", define: { "import.meta.env": "{}" }, logLevel: "silent" });
globalThis.window ??= { location: { protocol: "https:", host: "example.test", search: "", hash: "" }, addEventListener() {} }; // 주소를 읽는 파일도 열린다
const m = { exports: {} };
new Function("module", "exports", "require", out.outputFiles[0].text)(m, m.exports, require);
process.stdout.write(JSON.stringify(m.exports.out));
"""


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def sources(*suffixes: str) -> dict[str, str]:
    """화면 소스 전부. 열쇠는 src 아래 경로."""
    return {p.relative_to(SRC).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(SRC.rglob("*")) if p.suffix in (suffixes or (".ts", ".tsx"))}


def run_screen(imports: dict[str, str], expr: str) -> Any:
    """imports = {"lib/gate.ts": "gateWord, gateText"}. expr 의 값을 돌려준다. 시계는 서울이다."""
    code = "".join(f"import {{ {names} }} from {json.dumps('./' + rel)};\n" for rel, names in imports.items())
    res = subprocess.run(["node", "-e", _RUN], cwd=DASH, capture_output=True, text=True, encoding="utf-8", timeout=60,
                         env={**os.environ, "TZ": "Asia/Seoul"},
                         input=json.dumps({"code": f"{code}export const out = {expr};", "dir": str(SRC)}))
    assert res.returncode == 0, res.stderr[-2000:]
    return json.loads(res.stdout) if res.stdout else None


_CSS = """
const postcss = require("postcss"), out = [];
postcss.parse(require("fs").readFileSync(process.argv[1], "utf8")).walkRules((r) => {
  const at = [];
  for (let p = r.parent; p && p.type !== "root"; p = p.parent) if (p.type === "atrule") at.unshift(`@${p.name} ${p.params}`);
  if (at.some((a) => a.startsWith("@keyframes"))) return;
  const set = {};
  r.walkDecls((d) => { set[d.prop] = d.value; });
  out.push({ at, line: r.source.start.line, selectors: r.selectors, set });
});
process.stdout.write(JSON.stringify(out));
"""


def css_rules(rel: str) -> list[dict[str, Any]]:
    """스타일 파일의 규칙 목록: at(@media 따위) · line · selectors · set(속성 → 값)."""
    res = subprocess.run(["node", "-e", _CSS, str(SRC / rel)], cwd=DASH, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr[-2000:]
    return json.loads(res.stdout)
