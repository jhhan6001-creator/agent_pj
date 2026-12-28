"""Platform 4.55.0: 모바일 검토 2단계 — AI 비서를 하단 메뉴 가운데로 · 과제 탭 칩과 본문 밀기 · 달력 밀기 ·
과제 줄 길게 누르기 빠른 메뉴 · 일이 끝나는 순간의 짧은 보상."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_ai_tab_in_middle_of_bottom_nav():
    shell = read("layouts/MobileAppShell.tsx")
    assert "function CopilotTab(" in shell and "AI_AT" in shell
    head = shell.split("<nav", 1)[0]
    assert "<CopilotButton" not in head  # 머리줄에는 AI 단추를 두지 않는다
    assert 'setMode("voice")' in shell  # 길게 누르면 음성 메모


def test_swipe_tabs_rule():
    hook = read("hooks/useSwipeTabs.ts")
    assert "export const SWIPE_TAB_PX = 72;" in hook and "const EDGE_PX = 24;" in hook
    assert "[data-swipe-row]" in hook  # 줄 밀기 위에서는 받지 않는다
    assert "{...swipeTabs}" in read("pages/ProjectWorkspace.tsx")
    cal = read("pages/ScheduleCalendarPage.tsx")
    assert "useSwipeTabs(mobile && view !== \"annual\"" in cal and "{...swipeCal}" in cal
    assert 'data-swipe-row=""' in read("components/SwipeableRow.tsx")


def test_long_press_quick_menu():
    q = read("lib/projectQuick.ts")
    assert "export const HOLD_MS = 450;" in q and 'haptic("tick")' in q and 'pointerType !== "touch"' in q
    rows = read("components/ListRows.tsx")
    assert "useLongPress(() => openProjectQuick(p.project_id))" in rows
    shell = read("layouts/MobileAppShell.tsx")
    for label in ("AI 에게 지시", "현장 사진", "병목 · 지연 보고", "Slack 스레드 열기", "과제 열기"):
        assert label in shell
    assert 'can("report_bottlenecks")' in shell  # 권한 없는 사람에게 병목 보고를 보이지 않는다
    assert "-webkit-touch-callout: none" in read("styles/instruments.css")


def test_completion_rewards_once_and_short():
    css = read("styles/reward.css")
    assert "infinite" not in css  # 한 번만 움직이고 멈춘다
    assert "@media (prefers-reduced-motion: reduce)" in css
    for ms in ("1000ms", "1200ms", "1500ms", "2s"):
        assert ms not in css
    assert 'haptic("success")' in read("components/PlanReviewBoard.tsx") and "data-reward=" in read("components/PlanReviewBoard.tsx")
    deck = read("components/DecisionDeck.tsx")
    assert "오늘 {handled}건 처리" in deck and 'className="deck-ring"' in deck
    assert "data-arrive=" in read("components/RecentAiResults.tsx")
    assert "data-fresh=" in read("components/UrgentTaskPanel.tsx")
    assert 'haptic("success")' in read("components/PromoteModal.tsx")
    assert 'import "./styles/reward.css";' in read("main.tsx")
