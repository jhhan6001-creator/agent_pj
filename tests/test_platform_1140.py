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
    for name in ("fg:", '"line-control"', "hoverOnlyWhenSupported"):
        assert name in tw
    # T-01 (4.12.1, ADR 041): 상태 의미 색은 hex 가 아니라 테마 변수(v("…"))로 정의한다
    for st in ("ok", "run", "warn", "danger", "personal"):
        m = re.search(rf"\n\s*{st}: \{{([^}}]*)\}}", tw)
        assert m and f'DEFAULT: v("{st}")' in m.group(1) and "#" not in m.group(1), st
    css = read("styles/design-tokens.css")
    for var in ("--color-bg", "--color-surface", "--color-raised", "--color-border-control", "--color-focus", "--chart-baseline",
                "--dur-fast", "--dur-menu-in", "--dur-panel-in"):
        assert var in css
    # T-02 (4.12.1): 색 원본은 design-tokens.css 의 --c-* 한 곳. 옛 이름은 rgb(var(--c-…)) 로 읽고 theme() 는 쓰지 않는다
    assert "--color-danger: rgb(var(--c-danger))" in css
    assert 'theme("colors.' not in css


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
    # 4.30.0(ADR 050): 가로 막대 → 과제 눈금. 눈금도 표와 같은 함수로 세고, 상태 이름은 누르는 단추, 건수는 글로도 읽힌다
    assert "projectStatus(p) === r.key" in chart and "aria-pressed={on}" in chart and "onClick={() => onOpen(p.project_id)}" in chart
    assert "recharts" not in chart and 'className="sr-only"' in chart


def test_idea_room_never_claims_reflection():
    idea = read("components/IdeaRoomPanel.tsx")
    assert "반영 완료" not in idea and "미반영" not in idea
    assert "새 의견 {unread.length}개 보기" in idea and 'role="status"' in idea
    assert "max-xl:hidden" in idea  # 좁은 화면은 탭, 두 칸 모두 살아 있어 입력 · 스크롤 보존


def test_pipeline_and_connect_layers():
    # 4.30.0(ADR 050): 끌고 확대하는 캔버스와 따로 있던 단계 목록을 「빛길 + 걸린 시간」으로 합쳤다. 도표 라이브러리도 뺐다
    flow = read("pages/LivePipeline.tsx")
    assert "<RunStage" in flow and "<RunLanes" in flow and "MiniMap" not in flow
    assert "@xyflow" not in (SRC.parent / "package.json").read_text(encoding="utf-8") and "xyflow" not in read("main.tsx")
    ai = read("pages/MyAiConnectionPage.tsx")
    assert "export function connectLayers" in ai and "계정 연결은 그대로입니다" in ai
