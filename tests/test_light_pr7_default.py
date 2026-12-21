"""밝은 테마 재설계 PR-7 (Platform 4.16.0): 기본값 전환과 검사 차단 모드.

계획안 13.2 `test_light_pr7_default.py` ① ~ ④. 파일만 읽는 정적 검사다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"


# ① 기본값 light, 되돌리기는 ?theme=dark 또는 DEFAULT 한 줄
def test_default_light():
    html = (DASH / "index.html").read_text(encoding="utf-8")
    assert 'var DEFAULT = "light"' in html and '<html lang="ko" data-theme="light">' in html
    assert 'if (q === "light" || q === "dark")' in html  # ?theme=dark 되돌리기 길은 PR-8 전까지 남는다
    theme = (SRC / "lib" / "theme.ts").read_text(encoding="utf-8")
    assert 'dataset.theme === "dark" ? "dark" : "light"' in theme
    tokens = (SRC / "styles" / "design-tokens.css").read_text(encoding="utf-8")
    assert ':root,\n:root[data-theme="light"] {' in tokens and ':root[data-theme="dark"] {' in tokens
    assert ':root,\n:root[data-theme="dark"]' not in tokens
    light = (SRC / "styles" / "light.css").read_text(encoding="utf-8")
    assert ':root[data-theme="light"]' not in light and ':root:not([data-theme="dark"])' in light


# ② 정적 메타 · manifest(T-22 ~ T-24) · 그림 생성기 바탕
def test_static_meta_and_manifest():
    html = (DASH / "index.html").read_text(encoding="utf-8")
    assert '<meta name="theme-color" content="#F5F8FA" />' in html
    assert '<meta name="color-scheme" content="light" />' in html
    assert 'name="apple-mobile-web-app-status-bar-style" content="default"' in html
    m = json.loads((DASH / "public" / "manifest.json").read_text(encoding="utf-8"))
    assert m["background_color"] == m["theme_color"] == "#F5F8FA"
    gen = (ROOT / "scripts" / "brand" / "build_brand_assets.mjs").read_text(encoding="utf-8")
    assert 'const BG = "#F5F8FA";' in gen and 'const BG_DARK = "#09090B";' in gen
    assert 'fill="#F5F8FA"' in (DASH / "public" / "favicon.svg").read_text(encoding="utf-8")


# ③ 옛 Tailwind 이름 없음(T-25)
def test_old_tailwind_names_removed():
    tw = (DASH / "tailwind.config.js").read_text(encoding="utf-8")
    for gone in ('ink: v("accent")', "brand-bright", "seg: {", "st: {", "emerald: {", 'press: "#1A2032"'):
        assert gone not in tw, gone
    theme = json.loads((DASH / "rdax-theme.json").read_text(encoding="utf-8"))
    colors = theme["theme"]["extend"]["colors"]
    assert "ink" not in colors and "zinc" not in colors


# ④ CI 차단 모드
def test_ci_strict_design_checks():
    wf = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    assert "design-lint.mjs --strict" in wf
    assert re.search(r"lint:impeccable -- --strict", wf)
    # 지금 코드가 차단 모드를 통과해야 한다: CSS 원시 색 0건
    for rel in ("index.css", "components/PdfAnchorViewer.css"):
        css = (SRC / rel).read_text(encoding="utf-8")
        assert not re.search(r"#1C1C21|#3F3F46|#101218|#558cff66", css), rel
