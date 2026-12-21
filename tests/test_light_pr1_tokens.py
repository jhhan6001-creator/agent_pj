"""Platform 4.12.1 · 밝은 테마 PR-1 (ADR 041, 계획안 11.1 · 13.2): 의미 토큰 · 테마 스위치 · 기준 문서 · 검사 도구.

화면은 바뀌지 않는다(어두운 값 = 지금 값). 소스 문자열 · 파일 존재 · 작은 Node 실행만 본다(브라우저 없음)."""
import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"
TOKENS = SRC / "styles" / "design-tokens.css"


def _block(css: str, head: str) -> str:
    i = css.index(head)
    j = css.index("\n}\n", i)
    return css[i:j]


def _channels(block: str) -> dict[str, tuple[int, int, int]]:
    out = {}
    for name, r, g, b in re.findall(r"(--c-[a-z0-9-]+):\s*(\d+)\s+(\d+)\s+(\d+)\s*;", block):
        out[name] = (int(r), int(g), int(b))
    return out


def _dark_light():
    css = TOKENS.read_text(encoding="utf-8")
    dark = _block(css, ':root[data-theme="dark"] {')
    light = _block(css, ':root,\n:root[data-theme="light"] {')  # 4.16.0: 밝은 판이 기본(:root)
    return css, dark, light


# ① 두 블록, 같은 이름 집합
def test_two_theme_blocks_with_same_names():
    css, dark, light = _dark_light()
    dn, ln = set(re.findall(r"(--c-[a-z0-9-]+):", dark)), set(re.findall(r"(--c-[a-z0-9-]+):", light))
    assert dn and dn == ln, dn ^ ln
    assert "color-scheme: dark" in dark and "color-scheme: light" in light


# ② tailwind 의 모든 v("x") 에 대해 --c-x 가 두 블록에 있다
def test_tailwind_vars_exist_in_both_blocks():
    _, dark, light = _dark_light()
    tw = (DASH / "tailwind.config.js").read_text(encoding="utf-8")
    names = set(re.findall(r'v\("([a-z0-9-]+)"\)', tw))
    theme = json.loads((DASH / "rdax-theme.json").read_text(encoding="utf-8"))
    names |= set(re.findall(r"--c-([a-z0-9-]+)", json.dumps(theme)))
    assert {"canvas", "surface", "fg", "accent", "ok", "personal", "lead", "line"} <= names
    for n in names:
        assert f"--c-{n}:" in dark and f"--c-{n}:" in light, n


# ③ theme("colors.…") 0건
def test_no_theme_colors_function():
    assert 'theme("colors' not in TOKENS.read_text(encoding="utf-8")
    assert 'theme("colors' not in (SRC / "index.css").read_text(encoding="utf-8")


# ④ index.html: 테마 스크립트 위치 · 기본값
def test_index_html_theme_script():
    html = (DASH / "index.html").read_text(encoding="utf-8")
    assert '<html lang="ko" data-theme="light">' in html and 'class="dark"' not in html  # 4.16.0 밝은 화면 전환
    script = html.index('var DEFAULT = "light"')
    assert html.index('<meta name="theme-color"') < script
    first_css = html.find('<link rel="stylesheet"')
    assert first_css == -1 or script < first_css
    assert script < html.index("<style>")  # 시작 화면 스타일보다 먼저
    assert 'localStorage.setItem("rdax.theme", q)' in html and "d.style.colorScheme = t" in html


# ⑤ lib/theme.ts
def test_theme_module():
    ts = (SRC / "lib" / "theme.ts").read_text(encoding="utf-8")
    for k in ('"rdax.theme"', "export function applyTheme", "export function useTheme", "export function currentTheme", '"rdax:theme"'):
        assert k in ts


# ⑥ design-lint 가 JSON(규칙별 건수)을 낸다
@pytest.mark.skipif(shutil.which("node") is None, reason="Node 없음")
def test_design_lint_json():
    r = subprocess.run(["node", str(DASH / "scripts" / "design-lint.mjs"), "--json"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    j = json.loads(r.stdout)
    assert j["version"] == 1 and set(j["rules"]) == {f"L{i:02d}" for i in range(1, 18)}
    assert all("count" in v and "items" in v for v in j["rules"].values())
    # L16 테마 분기는 PR-1부터 늘 0
    assert j["rules"]["L16"]["count"] == 0, j["rules"]["L16"]["items"][:3]


# ⑦ package.json scripts · 개발 의존성
def test_package_scripts_and_exact_impeccable():
    pkg = json.loads((DASH / "package.json").read_text(encoding="utf-8"))
    for s in ("lint:design", "lint:impeccable", "shots", "shots:diff", "shots:impeccable"):
        assert s in pkg["scripts"], s
    dev = pkg["devDependencies"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", dev["impeccable"]), dev["impeccable"]
    for d in ("playwright-core", "pixelmatch", "pngjs", "axe-core"):
        assert d in dev and d not in pkg["dependencies"]
    cfg = json.loads((DASH / ".impeccable" / "config.json").read_text(encoding="utf-8"))
    assert cfg["telemetry"] is False and "dist/**" in cfg["detector"]["ignoreFiles"]
    assert (DASH / "DESIGN.md").exists() and (DASH / "PRODUCT.md").exists()
    wrapper = (DASH / "scripts" / "impeccable-scan.mjs").read_text(encoding="utf-8")
    for k in ('IMPECCABLE_PRO: "off"', 'IMPECCABLE_OFFLINE: "1"', 'IMPECCABLE_NO_TELEMETRY: "1"', 'DO_NOT_TRACK: "1"'):
        assert k in wrapper


# ⑧ 밝은 블록 대비(WCAG 2.x 상대 휘도)
def _lum(c):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_light_contrast_pairs():
    _, _, light = _dark_light()
    c = _channels(light)
    bgs = [c["--c-surface"], c["--c-canvas"], c["--c-sidebar"]]
    for fg in ("--c-fg", "--c-fg-secondary", "--c-fg-muted", "--c-fg-subtle"):
        for bg in bgs:
            assert _ratio(c[fg], bg) >= 4.5, (fg, bg, round(_ratio(c[fg], bg), 2))
    white = (255, 255, 255)
    for st in ("accent", "ok", "run", "warn", "danger", "personal", "lead"):
        assert _ratio(c[f"--c-{st}"], white) >= 4.5, st
        tint = {"accent": "--c-accent-soft"}.get(st, f"--c-{st}-tint")
        assert _ratio(c[f"--c-{st}"], c[tint]) >= 4.5, (st, round(_ratio(c[f"--c-{st}"], c[tint]), 2))
    for g in ("--c-accent-icon", "--c-ok-icon", "--c-run-icon", "--c-warn-icon", "--c-danger-icon", "--c-personal-icon",
              "--c-line-control", "--c-accent-line", "--c-focus"):
        for bg in (c["--c-surface"], c["--c-canvas"]):
            assert _ratio(c[g], bg) >= 3.0, (g, round(_ratio(c[g], bg), 2))
    assert _ratio(c["--c-fg-on-accent"], c["--c-accent-solid"]) >= 4.5


def test_dark_values_equal_current_screen():
    """PR-1 의 어두운 값은 지금 화면과 같다(대표값)."""
    _, dark, _ = _dark_light()
    c = _channels(dark)
    assert c["--c-canvas"] == (7, 9, 15) and c["--c-surface"] == (16, 20, 32) and c["--c-fg"] == (226, 232, 240)
    assert c["--c-accent"] == (124, 234, 239) and c["--c-brand"] == (1, 178, 186) and c["--c-personal"] == (167, 139, 250)


def test_version_4121_and_adr():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    assert tuple(map(int, v["platform"].split("."))) >= (4, 12, 1)
    assert (ROOT / "docs" / "adr" / "041-light-theme-optical-bench.md").exists()
    assert "041-light-theme-optical-bench.md" in (ROOT / "docs" / "adr" / "README.md").read_text(encoding="utf-8")
