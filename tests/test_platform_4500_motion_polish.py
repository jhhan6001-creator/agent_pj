"""Platform 4.50.0: 디자인 · 애니메이션 다듬기(ADR 058) — 튕겨서 처리하기 · 단추 얼굴 흐림 · 탭 밑줄 scaleX ·
드문 순간의 움직임(바뀐 숫자 · 하루 첫 화면 · 할 일 완료 · 그래프 드러남) · 스프링 곡선 · 코파일럿 조리개."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_a_quick_flick_counts_as_a_swipe():
    row = read("components/SwipeableRow.tsx")
    assert "export const FLICK_PX_S = 650;" in row and "export const FLICK_MIN_PX = 32;" in row
    assert "Math.abs(x) >= SWIPE_THRESHOLD || isFlick(x, v)" in row
    deck = read("components/DecisionDeck.tsx")
    assert "Math.abs(x) >= THROW / 2 && isFlick(x, v)" in deck  # 판단은 문턱의 반은 밀어야


def test_button_faces_blur_and_tab_bar_scales():
    css = read("styles/motion-response.css")
    assert "filter: blur(2px);" in css and ".ack-face[data-on=\"true\"] { opacity: 1; translate: 0 0; filter: none;" in css
    assert "scaleX(${to.offsetWidth / 100})" in read("components/PageTabs.tsx")
    idx = read("index.css")
    assert re.search(r"\.page-tab-bar \{[^}]*width: 100px;[^}]*transform-origin: 0 0;", idx)
    assert '.page-tab-bar[data-slide="true"] { transition: transform var(--dur-tab) var(--ease-in-out); }' in idx


def test_rare_moments_move_once():
    css = read("styles/motion-response.css")
    sec = css[css.index("4. 드물게 보는 순간"):]
    assert "@keyframes" not in sec and "infinite" not in sec
    for s in ('[data-roll="up"]', '[data-roll="down"]', ".trail[data-enter] li", ".desk-cleared", ".corner-n", ".cop-teaser.glass-thin", ".cop-eye"):
        assert s in sec, s
    assert "@media (prefers-reduced-motion: no-preference)" in sec  # 차례 지연은 움직임을 원할 때만
    desk = read("components/DeskNow.tsx")
    assert "let deskEntered = false;" in desk and "data-enter={entering || undefined}" in desk
    assert "hadWork.current" in desk and "지금 맡은 일을 모두 마쳤습니다" in desk
    num = read("components/motion.tsx")
    assert 'data-roll={pulse ? last.current.dir : undefined}' in num


def test_charts_reveal_left_to_right_once():
    rev = read("lib/reveal.ts")
    assert 'inset(0 100% 0 0)' in rev and "io.observe(outer)" in rev and "io.disconnect()" in rev
    assert "prefersReducedMotion()" in rev
    assert read("components/AdminMonitor.tsx").count("<Reveal") == 2
    assert read("components/CostPanel.tsx").count("<Reveal") == 1


def test_spring_easing_token():
    tokens = read("styles/design-tokens.css")
    m = re.search(r"--ease-spring: linear\(([^)]*)\);", tokens)
    pts = [float(x) for x in m.group(1).split(",")]
    assert pts[0] == 0 and pts[-1] == 1 and 1 < max(pts) <= 1.03  # 살짝만 넘친다
    assert "--dur-spring: 446ms;" in tokens
    cop = read("components/GlobalCopilot.tsx")
    assert 'e.pointerType !== "mouse" || prefersReducedMotion()' in cop and "Math.max(-3, Math.min(3" in cop
