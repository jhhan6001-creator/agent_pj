"""Platform 4.53.0: 레이아웃 검토 2단계 — 작업실 주 탭 + 도구 묶음 · 분할 창 아이콘 사이드바 · 사이드바 하단 한 줄 ·
빈 개요서 한 줄 · 휴대폰 병목 배지 · 데스크 오른쪽 열 따라오기."""
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_workspace_tabs_main_then_tools():
    ws = read("pages/ProjectWorkspace.tsx")
    order = [ws.index(f'{{ id: "{k}"') for k in ("brief", "plan", "spec", "files", "flow", "base", "props", "ecad", "design", "solid", "fw", "lab", "aio", "buy", "history")]
    assert order == sorted(order)  # 주 탭 다섯 뒤에 도구 열(4.64.0 과제 기준, 4.67.0 시험 대조, 4.68.0 AI 관측, 4.75.0 구매 품의, 4.86.0 검토할 제안, 4.97.0 정밀 검사)
    assert ws.count("tool: true") == 10 and '<optgroup label="도구">' in ws
    tabs = read("components/PageTabs.tsx")
    assert 'group?: "tool"' in tabs and '<span className="page-tab-sep" aria-hidden="true">도구</span>' in tabs  # 읽어 주는 탭 이름 · 순서는 그대로
    css = read("index.css")
    assert '.page-tab[data-group="tool"] { font-size: 0.8667rem; }' in css


def test_split_window_sidebar_rail():
    css = read("index.css")
    assert "@media (min-width: 768px) and (max-width: 1023.98px)" in css and ".app-sidebar { width: 4.5rem !important; }" in css
    assert "clip-path: inset(50%)" in css  # 이름은 화면에서만 감춘다(display:none 이 아니다)
    assert "content: attr(data-tip)" in css
    shell = read("layouts/AppShell.tsx")
    assert 'data-tip={label}' in shell and shell.count('className="nav-label') >= 3


def test_sidebar_footer_is_one_line_and_font_lives_in_settings():
    shell = read("layouts/AppShell.tsx")
    assert "SegChoice" not in shell and 'className="side-foot' in shell and "<SeoulClock />" in shell
    assert "useFontSize();" in shell  # 저장한 글자 크기는 여전히 처음부터 붙는다
    assert 'SegChoice label="글자 크기"' in read("pages/MySettingsPage.tsx")


def test_empty_brief_row_mobile_badge_and_sticky_side():
    assert "export function Empty({ children, art, title, action, compact = false, row = false }" in read("components/ui.tsx")
    ws = read("pages/ProjectWorkspace.tsx")
    assert "row={!incubating}" in ws and 'className={incubating ? "btn-ghost" : "btn-primary"}' in ws
    assert '병목 {project.bottleneck_count || 1}건<span className="sr-only">' in ws and 'p className="ws-note"><Word' not in ws
    assert ".empty-row {" in read("styles/instruments.css")
    desk = read("components/DeskNow.tsx")
    assert 'el.toggleAttribute("data-stick", el.offsetHeight + 48 < window.innerHeight)' in desk
    assert ".desk-side[data-stick] { position: sticky;" in read("styles/instruments.css")
