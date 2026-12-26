"""Platform 1.15.0: 모션 구현 규약과 대표 인터랙션 세 가지 — 화면 코드만 바뀌고 API · 권한 · 구독 라우팅은 그대로다.
소스 수준에서 모션 토큰, 끊고 되돌릴 수 있는 전환(transition), 초점 복귀, 표기 원칙을 지킨다."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_motion_tokens_and_reduced_motion():
    css = read("styles/design-tokens.css")
    for var in ("--dur-tooltip: 150ms", "--dur-changed-in: 150ms", "--ease-out: cubic-bezier(0.23, 1, 0.32, 1)", "--ease-enter: var(--ease-out)", "--move-menu: 4px", "--move-panel: 16px"):
        assert var in css
    idx = read("index.css")
    # 모션 감소: 이동 거리를 0 으로
    assert "--move-menu: 0px; --move-panel: 0px;" in idx


def test_disclosure_and_panel_use_interruptible_transitions():
    idx = read("index.css")
    for rule in (".disclose[data-state=\"open\"]", ".inspector[data-state=\"open\"]"):
        assert rule in idx
    # 메뉴 열기 250 · 닫기 150, 패널 열기 400 · 닫기 250 — 키프레임이 아니라 transition
    assert "transition: grid-template-rows var(--dur-menu-out)" in idx
    assert "transition-duration: var(--dur-menu-in)" in idx
    assert "visibility var(--dur-instant) linear var(--dur-panel-out)" in idx  # 4.13.0: 숫자 0s 대신 토큰(L10)
    motion = read("components/motion.tsx")
    assert "export function Disclosure" in motion and "inert={!open" in motion and "aria-expanded={open}" in motion
    insp = read("components/AdaptiveInspector.tsx")
    assert "usePresence(open && !mobile, 200)" in insp  # 4.19.0: --dur-panel-out 과 같은 값
    assert "returnFocus" in insp and "animate-slidein" not in insp


def test_status_bar_filter_restores_position():
    home = read("pages/StatusHome.tsx")
    assert "pickStatus" in home and "window.scrollTo({ top: b.y })" in home
    assert 'className="trow rise' not in home  # 자주 바뀌는 표 행은 등장 애니메이션 없음
    # 4.30.0(ADR 050): 고른 상태는 막대 테두리 대신 홈에 켜지는 빛과 체크로 보인다. 등장 · 반복 애니메이션은 없다
    bench, css = read("components/StatusBreakdown.tsx"), read("styles/instruments.css")
    assert "data-on={on || undefined}" in bench and "{on ? <Check" in bench
    assert ".bench-groups > li[data-on] .bench-ticks::after { scale: 1 1; }" in css and "infinite" not in css


def test_draft_request_flow():
    idea = read("components/IdeaRoomPanel.tsx")
    assert "요청 보내는 중…" in idea and "작성 중…" in idea
    assert "초안 보기" in idea and "onReady" in idea
    assert "setLostText(a.text)" in idea and 'role="alert"' in idea  # 실패해도 보낸 글을 입력칸에 되살린다
    assert "overflow-anchor:none" in idea  # 옆 칸 변화로 읽던 의견이 움직이지 않음
    assert "반영 완료" not in idea and "의견 반영해" not in idea


def test_pipeline_error_detail():
    flow = read("pages/LivePipeline.tsx")
    assert "node-changed" in flow and "prevStatus" in flow  # 바뀐 노드만, 같은 상태 반복은 재생하지 않음
    # 4.30.0(ADR 050): 고른 단계의 이웃한 길만 진해진다. 지나온 길은 청록, 아직 가지 않은 길은 진한 회색
    css = read("styles/instruments.css")
    assert ".flow-lines > .flow-near[data-lit] { stroke: var(--chart-team); }" in css
    assert ".flow-lines > .flow-near { stroke: rgb(var(--c-line-control)); stroke-width: 3; }" in css
    assert "<AdaptiveInspector" in flow and "returnFocus={() => openedFrom.current}" in flow  # 닫으면 누른 단계로 돌아간다
