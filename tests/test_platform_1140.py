"""Platform 1.14.0: 대시보드 UI/UX 개선 — 화면 코드만 바뀌고 API · 권한 · 구독 라우팅은 그대로다.
소스 수준에서 공통 토큰, 현황 홈 읽는 순서, 아이디어방 표기 원칙, 모션 감소, 접근성 이름을 지킨다."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_semantic_tokens_have_one_source():
    tw = (DASH / "tailwind.config.js").read_text(encoding="utf-8")
    for name in ("fg:", 'ok: "#01B2BA"', 'run: "#73B956"', 'warn: "#F59E0B"', 'danger: "#E94F45"', '"line-control"', "hoverOnlyWhenSupported"):
        assert name in tw
    css = read("styles/design-tokens.css")
    for var in ("--color-bg", "--color-surface", "--color-raised", "--color-border-control", "--color-focus", "--chart-baseline",
                "--dur-fast", "--dur-menu-in", "--dur-panel-in"):
        assert var in css
    # 색 원본은 tailwind 한 곳: CSS 의미 토큰은 theme() 로 읽는다
    assert 'theme("colors.danger")' in css


def test_low_contrast_text_and_thin_focus_ring_are_gone():
    css = read("index.css")
    assert "outline: 2px solid var(--color-focus)" in css
    assert "color: #71717A" not in css  # 4.1:1 — 본문 글자 기준 미달
    assert "border-line-control" in css  # 입력 경계 3:1 이상
    assert not re.search(r"text-(zinc-600|zinc-700|\[#71717A\]|\[#52525B\])", "".join(p.read_text(encoding="utf-8") for p in SRC.rglob("*.tsx")))


def test_motion_rules():
    css = read("index.css")
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "march 2.4s linear infinite" not in css and "animation: ai-shimmer" not in css  # 무한 장식 효과 제거
    motion = read("components/motion.tsx")
    assert "useCountUp(" not in motion  # 숫자 굴리기 없음
    assert "prefersReducedMotion()" in read("lib/motion.ts")


def test_status_home_reading_order_and_shared_status_function():
    home = read("pages/StatusHome.tsx")
    att, kpi, table, office = (home.index("<AttentionList"), home.index('label="정식 과제"'),
                               home.index("<StatusBreakdown"), home.index("<LiveOffice execs={execs} projects={projects} tick={tick} onOpen"))
    assert att < kpi < table < office
    assert "projectStatus(p) === statusFilter" in home and "countByStatus(byTrack)" in home
    sig = read("lib/homeSignals.ts")
    assert "export function attentionItems" in sig and "export function projectStatus" in sig
    chart = read("components/StatusBreakdown.tsx")
    assert "ReferenceLine x={0}" in chart and "aria-pressed" in chart and "accessibilityLayer={false}" in chart


def test_idea_room_never_claims_reflection():
    idea = read("components/IdeaRoomPanel.tsx")
    assert "반영 완료" not in idea and "미반영" not in idea
    assert "새 의견 {unread.length}개 보기" in idea and 'role="status"' in idea
    assert "max-xl:hidden" in idea  # 좁은 화면은 탭, 두 칸 모두 살아 있어 입력 · 스크롤 보존


def test_pipeline_and_connect_layers():
    flow = read("pages/LivePipeline.tsx")
    assert "function StepList" in flow and "MiniMap" not in flow and "nodesDraggable={false}" in flow
    ai = read("pages/MyAiConnectionPage.tsx")
    assert "export function connectLayers" in ai and "계정 연결은 그대로입니다" in ai
