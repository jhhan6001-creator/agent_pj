"""밝은 테마 PR-3: 밝은 판 바탕 공사 시험 (계획안 11.3 · 13.2)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def _rules(css: str):
    """주석을 빼고 최상위 · @media 안의 규칙 선택자를 돌려준다."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    sels, depth, buf = [], 0, ""
    for ch in css:
        if ch == "{":
            head = buf.strip()
            if not head.startswith("@"):
                sels.append(head)
            depth += 1
            buf = ""
        elif ch == "}":
            depth -= 1
            buf = ""
        elif ch == ";" and depth == 0:
            buf = ""
        else:
            buf += ch
    return sels


# ① light.css 가 있고 index.css 다음에 가져온다
def test_light_css_imported_after_index():
    assert (SRC / "styles" / "light.css").is_file()
    main = read("main.tsx")
    assert 'import "./index.css";' in main and 'import "./styles/light.css";' in main
    assert main.index('import "./index.css";') < main.index('import "./styles/light.css";')


# ② 모든 규칙 선택자가 :root[data-theme="light"] 로 시작
def test_light_css_rules_scoped_to_light():
    sels = _rules(read("styles/light.css"))
    assert len(sels) > 30
    for sel in sels:
        for part in sel.split(","):
            assert part.strip().startswith(':root[data-theme="light"]'), part


# ③ 테마 시험 스위치는 팀장에게만
def test_theme_switch_lead_only():
    s = read("pages/MySettingsPage.tsx")
    assert 'const canTryTheme = me?.role === "lead";' in s
    assert "{canTryTheme && (" in s and "useTheme()" in s
    block = s[s.index("{canTryTheme && ("):]
    assert "화면 테마(시험)" in block and "밝은 화면은 다듬는 중입니다. 이상한 곳을 보면 알려 주세요." in block
    assert 'setTheme("light")' in block and 'setTheme("dark")' in block


# ④ JS 색 상수는 테마 변수
def test_js_color_constants_use_vars():
    sig = read("components/AiSignals.tsx")
    consts = re.findall(r'export const (\w+_(?:COLOR|INK)) = "([^"]+)";', sig)
    assert {n for n, _ in consts} >= {"ENGINE_COLOR", "ENGINE_INK", "PERSONAL_COLOR", "PERSONAL_INK", "WAIT_COLOR", "FAIL_COLOR"}
    for n, v in consts:
        assert "#" not in v and "var(--c-" in v, n
    for rel in ("components/CostPanel.tsx", "components/EmptyArt.tsx", "components/GuideArt.tsx"):
        assert not re.search(r'"#[0-9A-Fa-f]{3,8}"', read(rel)), rel
    adm = read("components/AdminMonitor.tsx")
    assert 'const STORE_COLORS = ["var(--chart-4cat-1)", "var(--chart-4cat-2)", "var(--chart-4cat-3)", "var(--chart-4cat-4)"];' in adm
    assert "JetBrains Mono" not in read("components/CostPanel.tsx")
    tokens = read("styles/design-tokens.css")
    light = tokens.split(':root[data-theme="light"]')[1]
    for v in ("--illust-color: #A3ADB7;", "--illust-dim: #C9D1D8;", "--illust-accent: #0C959C;", "--illust-alert: #D03D35;",
              "--status-disconnected: #848D97;"):
        assert v in light, v


# ⑤ M-11: tick 이 흰색에서 시작하지 않는다
def test_tick_not_white():
    css = read("index.css")
    tick = re.search(r"@keyframes tick \{[^}]*\}[^}]*\}", css).group(0)
    assert "#FFFFFF" not in tick.upper() and "var(--c-changed-ink)" in tick
    assert "@keyframes brief-changed" not in css
    assert ".is-changed, .brief-changed" in css


# ⑥ 켜고 끄기
def test_switch_component():
    css = read("index.css")
    assert ".switch-thumb {" in css and '.switch[aria-checked="true"] .switch-thumb' in css
    for rel in ("components/AdminMonitor.tsx", "pages/AdminConsole.tsx"):
        s = read(rel)
        assert 'className="switch' in s and 'className="switch-thumb"' in s and "bg-white" not in s, rel


# ⑦ 색 로고 · 껍데기
def test_shell_light_assets():
    assert (DASH / "public" / "brand" / "easytem-logo-horizontal-color.svg").is_file()
    shell = (SRC / "layouts" / "AppShell.tsx").read_text(encoding="utf-8")
    assert "easytem-logo-horizontal-color.svg" in shell and "only-light" in shell and "only-dark" in shell
    html = (DASH / "index.html").read_text(encoding="utf-8")
    assert 'html[data-theme="light"] #boot { background: #F5F8FA; }' in html
    assert '<body class="bg-canvas text-fg">' in html
    light = read("styles/light.css")
    assert '.auth-bg { background-color: rgb(var(--c-canvas)); background-image: none; }' in light


# 상태 표지는 tone 필드로(9.3)
def test_status_meta_tone():
    ui = read("components/ui.tsx")
    assert 'export type Tone = "ok" | "run" | "warn" | "danger" | "personal" | "neutral";' in ui
    assert ui.count("tone: \"") >= 14
    assert "data-tone={m.tone}" in ui and "sky-" not in ui
    assert '.chip[data-tone="ok"]' in read("index.css")
