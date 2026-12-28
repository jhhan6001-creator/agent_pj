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


# ② 모든 규칙 선택자가 밝은 판 범위로 시작(4.16.0: 밝은 판이 기본이라 :root:not([data-theme="dark"]))
def test_light_css_rules_scoped_to_light():
    sels = _rules(read("styles/light.css"))
    assert len(sels) > 15  # 규칙을 실제로 읽었는지 보는 하한. 4.30.0에서 달력 규칙을 index.css 한 곳으로 모으고 흐름도 라이브러리 규칙을 없애 36개 → 20개로 줄었다
    for sel in sels:
        for part in sel.split(","):
            assert part.strip().startswith(':root:not([data-theme="dark"])'), part


# ③ 테마 시험 스위치(PR-3 ~ PR-6, 팀장 전용)는 4.16.0 밝은 화면 전환에서 지웠다(결정 1 권장안 A)
def test_theme_switch_removed_after_default():
    s = read("pages/MySettingsPage.tsx")
    assert "canTryTheme" not in s and "화면 테마(시험)" not in s and "useTheme()" not in s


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
    light = tokens.split("color-scheme: light;")[1]  # 4.16.1: 밝은 블록 하나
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
    # 4.16.1 PR-8: 색 로고만 남고 어두운 판 로고(only-dark)는 지웠다
    assert "easytem-logo-horizontal-color.svg" in shell and "only-light" not in shell and "only-dark" not in shell
    html = (DASH / "index.html").read_text(encoding="utf-8")
    assert "justify-content: center; background: #F5F8FA;" in html and "#09090B" not in html  # 시작 화면 밝은 값 하나
    assert '<body class="bg-canvas text-fg">' in html
    light = read("styles/light.css")
    assert '.auth-bg { background-color: rgb(var(--c-canvas)); background-image: none; }' in light


# 상태 표지는 tone 필드로(9.3)
def test_status_meta_tone():
    # 4.30.0(ADR 050): 알약 · 신호 배지 두 벌을 지우고 상태 글자(Word) 하나로 모았다. 어느 상태가 어느 색인지는 화면별 말 목록이 정하고, 고르는 이름은 그대로 data-tone 이다
    ui = read("components/ui.tsx")
    assert 'export type WordTone = "muted" | "neutral" | "accent" | "run" | "warn" | "danger" | "lead";' in ui
    assert "data-tone={tone}" in ui and "sky-" not in ui
    assert "STATUS_META" not in ui and "SIGNAL_META" not in ui
    assert read("lib/homeSignals.ts").count("tone: \"") >= 5 and "export const say" in read("lib/bench.ts")
    assert '.chip[data-tone="ok"]' in read("index.css")
