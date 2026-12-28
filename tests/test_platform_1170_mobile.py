"""Platform 1.16.0: 모바일(< 768px) 집중 UI/UX 전면 개편 — 글자 잘림 제거 · 요약 보기 · 집에서 AI 바로 돌리기 · 모바일 전용 네이티브 모션.
소스 수준에서 헤더 슬림화, 키보드 밀착 AI 컴포저, 요약 우선 카드, 데스크톱 요소 분리를 검증한다."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_mobile_header_removes_redundant_clock_and_unifies_chip():
    shell = read("layouts/MobileAppShell.tsx")
    assert "import SeoulClock" not in shell
    assert "<SeoulClock" not in shell
    # 4.30.0 (ADR 050): 4.19.0 부터 그리지 않던 머리 단추를 지우고 시트만 남겼다. 코파일럿의 「연결 정보」가 연다
    assert "<AiQuickSheet onOpenFull" in shell
    assert "line-clamp-2" in shell and "break-keep" in shell
    assert "MobileAiCommandSheet" in shell


def test_mobile_ai_composer_has_keyboard_dock_and_chips_without_dictation():
    composer = read("components/MobileAiCommandSheet.tsx")
    assert "useVisualViewport" in composer
    assert "keyboardHeight" in composer
    assert "SpeechRecognition" not in composer
    assert "말로 입력" not in composer
    copilot = read("components/GlobalCopilot.tsx")
    assert "SpeechCtor" not in copilot
    assert "받아쓰기" not in copilot
    assert "PROMPT_CHIPS" in composer
    assert "text-[16px]" in composer  # iOS Safari 자동 확대 방지
    assert "api.command(" in composer
    hook = read("hooks/useVisualViewport.ts")
    assert "window.visualViewport" in hook and "--kb-h" in hook


def test_mobile_home_is_summary_first_and_trimmed():
    home = read("components/MobileStatusHome.tsx")
    assert "Active Projects" not in home  # 영문 미번역 제거
    assert "진행 중인 과제" in home
    assert "MobileTactileCard" in home
    assert "api.dailyBriefing()" in home
    # 1.24.0: 모바일은 현황 파악 · 간단한 AI 처리 위주로 줄였다. 카드마다 있던 AI 버튼과 라이브 오피스는
    # 모바일에서 빼고(AI 지시는 MobileAppShell 의 버튼 하나), 라이브 오피스는 데스크톱 현황 홈에만 둔다.
    assert "openMobileAiComposer" not in home
    assert "라이브 오피스 보기" not in home
    status_home = read("pages/StatusHome.tsx")
    assert "liveOffice={<LiveOffice" not in status_home
    assert "<LiveOffice execs={execs}" in status_home  # 데스크톱은 그대로


def test_mobile_readability_and_tactile_components():
    card = read("components/fx/MobileTactileCard.tsx")
    assert "line-clamp-2 break-keep" in card
    assert "press-card" in card and "active:scale-" not in card  # 4.13.0 M-13: 누름은 .press-card(.985 · 160ms)
    # 4.30.0 (ADR 050): 작업 묶음 막대는 개요서와 표준 레퍼런스 과제가 함께 쓰는 WorkWeeks 로 옮겼다. 휴대폰에서 이름 아래로 접히는 규칙은 그대로다
    weeks = read("components/WorkWeeks.tsx")
    assert "grid-cols-1" in weeks and "sm:grid-cols-[minmax(160px,1fr)_2fr]" in weeks
    assert "<WorkWeeks" in read("components/Workspace.tsx") and "<WorkWeeks" in read("components/ReferenceCases.tsx")
    pw = read("pages/ProjectWorkspace.tsx")
    # 1.24.0: 과제 화면의 AI 버튼은 화면 공통 「AI 지시」 버튼으로 모았다 (대상 과제는 자동 선택)
    assert "openMobileAiComposer(projectId)" not in pw
    assert "과제 정보 · 추가 도구" in pw
    ptr = read("components/PullToRefresh.tsx")
    assert "strokeDashoffset" in ptr and "PULL_TRIGGER" in ptr
    swipe = read("components/SwipeableRow.tsx")
    assert "SWIPE_THRESHOLD" in swipe and "scale-125" in swipe
