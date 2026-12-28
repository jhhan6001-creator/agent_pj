"""밝은 테마 재설계 PR-5 (Platform 4.14.0): 화면 1차(데스크 · 팀 현황 · 과제 작업실 · 코파일럿 · 모바일 껍데기).

계획안 13.2 `test_light_pr5_screens1.py` ① ~ ⑥ + 10장 화면별 단정. 파일만 읽는 정적 검사다.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


# ① 페이지 탭 · 구역 목록의 키보드 규칙
def test_page_tabs_and_subnav_keyboard():
    for rel in ("components/PageTabs.tsx", "components/SubNav.tsx"):
        t = read(rel)
        assert 'role="tablist"' in t and 'role="tab"' in t, rel
        for k in ('"Home"', '"End"', "ArrowRight", "ArrowLeft"):
            assert k in t, (rel, k)
    pt = read("components/PageTabs.tsx")
    assert "aria-controls" in pt and '"aria-labelledby"' in pt
    css = read("index.css")
    # 4.19.0: 밑줄은 줄마다 하나. 기본은 즉시 놓이고, 바로 옆 탭으로 옮길 때(data-slide)만 탭 시간으로 움직인다
    rule = re.search(r"\.page-tab-bar \{[^}]*\}", css).group(0)
    assert "transition" not in rule
    assert re.search(r'\.page-tab-bar\[data-slide="true"\] \{ transition: transform var\(--dur-tab\)', css)
    assert "prefersReducedMotion()" in pt and "=== 1)" in pt
    sub = read("components/SubNav.tsx")
    # 4.30.0 (ADR 050): 1024px 창에서 목록이 본문을 표 한 칸씩 꺾이게 좁혀, 목록은 1200px 부터 세우고 그 아래는 고르개로 접는다
    assert "<select" in sub and "aria-current" in sub and "1200px" in sub
    ui = read("components/ui.tsx")
    assert "export function Led" in ui and "export function Meter" in ui


# ② 진행 막대 9.18 → 4.30.0 「작은 레일」(ADR 050): 규칙은 styles/instruments.css 로 옮겼다. 확인하는 내용은 같다 —
#    지금 칸은 크기로, 승인 대기와 보완 필요는 색과 함께 모양으로 알리고, 들어올 때 차오르는 움직임은 없다
def test_segmented_track_bar_9_18():
    t = read("components/SegmentedTrackBar.tsx")
    assert "data-status=" in t and "data-current=" in t
    assert "fill-x" not in t and "animationDelay" not in t and "bg-seg-" not in t
    css = read("styles/instruments.css")
    rest = re.search(r"\.seg-cell::after \{[^}]*width: (\d+)px; height: \1px", css)
    here = re.search(r"\.seg-cell\[data-current\]::after \{[^}]*width: (\d+)px; height: \1px", css)
    assert int(here[1]) > int(rest[1])
    assert '.seg-cell[data-status="conflict"]::after { background-color: rgb(var(--c-seg-bad))' in css
    assert re.search(r'\.seg-cell:is\(\[data-status="waiting"\], \[data-status="blocked"\]\)::after \{ border-radius: var\(--radius-mark\); background-color: rgb\(var\(--c-seg-wait\)\)', css)
    assert "fill-x" not in css and "fill-x" not in read("index.css")
    assert "infinite" not in css and "@keyframes" not in css
    tokens = read("styles/design-tokens.css")
    for n in ("--c-seg-done", "--c-seg-run", "--c-seg-wait", "--c-seg-bad", "--c-seg-todo"):
        assert tokens.count(n + ":") == 1, n  # 4.16.1: 밝은 블록 하나


# ③ 데스크(T-19와 같은 줄기)
def test_desk_layout():
    d = read("components/MorningDesk.tsx")
    assert 'data-desk="hero" className={`light-studio' in d and 'className="optical-bar' in d
    assert "w-[3px]" not in d and "text-[15.5px]" not in d and "hero-mesh" not in d
    assert 'data-desk="brief"' in d and "{hero}{focus}{gps}{tray}" in d
    assert "<dl" in d and "divide-x divide-line" in d  # 숫자 3개는 알약이 아니라 dl


# ④ 계획 보드 T-20과 「팀장」 칩
def test_plan_board_lead():
    b = read("components/PlanReviewBoard.tsx")
    assert "bg-lead-tint" in b and "border-l-2" not in b
    assert ">팀장</span>" in b
    assert "확정 뒤 의견" in b


# ⑤ 코파일럿 떠 있는 버튼: 그라데이션 · hover 확대 없음, 입력은 가장자리 빛
def test_copilot_fab_and_input():
    g = read("components/GlobalCopilot.tsx")
    assert "bg-gradient" not in g and "hover:scale" not in g
    assert 'className="optical-bar' in g
    assert "BorderBeam" not in g and g.count("copilot-sign") == 1  # 4.19.0: 응답 중 움직임은 답변 옆 조리개 하나
    assert "PAGE_LABEL" in g and "rounded-br-sm bg-surface-sunken" in g


# ⑥ 모바일 하단 메뉴 아이콘: 들림 · 확대 없음
def test_mobile_nav_icons_still():
    m = read("layouts/MobileAppShell.tsx")
    assert "-translate-y" not in m and "scale-105" not in m
    assert "bg-surface shadow-raised-pill" in m and "easytem-logo-horizontal-color.svg" in m  # 4.26.0: 작은 심볼 → 가로 로고


# 10.2 팀 현황: 필터 기억 · 갱신 지연 · KPI 숫자 색
def test_team_view():
    h = read("pages/StatusHome.tsx")
    assert '"rdax.teamFilters"' in h and "sessionStorage" in h
    assert "갱신 지연" in h and "90000" in h
    kpi = h[h.index("function KpiCell"):h.index("function NewIdeaModal")]
    assert "text-fg-strong" in kpi and "tone?: string" not in kpi and "metric" not in kpi
    att = read("components/AttentionList.tsx")
    assert "light-studio" in att and 'className="sec-d"' not in att


# 10.3 과제 작업실: 페이지 탭 · 단계 표시
def test_workspace_tabs():
    w = read("pages/ProjectWorkspace.tsx")
    assert "<PageTabs" in w and "pageTabPanelProps(" in w and "<SegTabs" not in w
    ws = read("components/Workspace.tsx")
    assert "bg-accent-solid text-fg-on-accent" in ws and "border-run-icon" in ws
