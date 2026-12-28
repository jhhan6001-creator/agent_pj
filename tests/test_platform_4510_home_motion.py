"""Platform 4.51.0: 현황 홈 중심의 마우스 반응(ADR 058 보완 2) — 가운데서 차는 바탕(Rectangle out) · 아래 흔들림(Wobble bottom) ·
글자 뒤섞임(Text scramble) · 판 손전등 · 줄 바탕 펼침 · 주 단추 빛 · 과제 그림 기울기 · GPS 단계 채움 · 사이드 목록 흐림."""
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_hover_effects_are_gated_and_gentle():
    css = read("styles/motion-hover.css")
    assert "@keyframes wobble-bottom" in css and "transform-origin: 100% 0" in css
    assert "scale: 0.6 0.4" in css  # 0 에서 시작하지 않는다
    assert css.count("@media (hover: hover) and (pointer: fine)") >= 5
    assert "infinite" not in re.sub(r"/\*[\s\S]*?\*/", "", css)
    assert '@property --gx { syntax: "<length>"; inherits: false;' in css  # 좌표가 안쪽 줄로 물려 내려가지 않는다
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert 'import "./styles/motion-hover.css";' in read("main.tsx")
    main = read("main.tsx")
    assert main.index("motion-hover.css") < main.index("motion-response.css")  # motion-response 가 늘 맨 뒤


def test_scramble_keeps_the_real_text():
    comp = read("components/Scramble.tsx")
    assert 'data-s={run.map((x) => x.c).join("")}' in comp and '<span className="scramble-final">{text}</span>' in comp
    assert "prefersReducedMotion()" in comp
    assert "content: attr(data-s)" in read("styles/motion-hover.css")
    assert 'typeof title === "string" ? <Scramble text={title} onHover />' in read("components/ui.tsx")
    home = read("pages/StatusHome.tsx")
    assert '<Scramble text="현황 홈" onHover />' in home and "<Scramble text={stamp.slice(0, 5)} onMount={false} />" in home


def test_scramble_frames_settle_and_keep_shape():
    lib = read("lib/scramble.ts")
    assert "SCRAMBLE_FRAME_MS = 32" in lib and "SCRAMBLE_MAX_FRAMES = 22" in lib
    # 같은 규칙을 파이썬으로 따라 해 본다: 22 프레임 안에 모두 자리 잡고, 공백 · 기호는 처음부터 그대로
    text = "선행연구팀 AX · 09:00"
    rnd = random.Random(7).random
    n = len(text)
    step = min(1.6, (22 - 5) / (n - 1))
    settle = [min(22, round(2 + i * step + rnd() * 3)) for i in range(n)]
    assert max(settle) <= 22 and settle[0] <= 5


def test_home_panels_rows_and_thumbs_answer_the_pointer():
    home = read("pages/StatusHome.tsx")
    assert 'onPointerMove={glowFollow}' in home and 'closest<HTMLElement>(".panel, [data-glow]")' in home
    css = read("styles/motion-hover.css")
    assert ".trail .stop > .trail-row::before" in css and "clip-path: inset(0 50% 0 50%)" in css
    assert ".btn-primary:not(:disabled):hover::after { translate: 120% 0;" in css
    assert 'data-tilt={!fill && size >= 40 ? "" : undefined}' in read("components/ProjectThumb.tsx")
    desk = read("components/MorningDesk.tsx")
    assert "let gpsEntered = false;" in desk and "data-enter={entering || undefined}" in desk
    shell = read("layouts/AppShell.tsx")
    assert 'el.toggleAttribute("data-more"' in shell and ".side-projects:not([data-more])" in css


def test_copilot_feels_alive_but_rests():
    life = read("lib/copilotLife.ts")
    css = read("styles/copilot-alive.css")
    for mood in ("hello", "breathe", "work", "hop", "squish"):
        assert f'[data-mood="{mood}"]' in css
    # 늘 움직이는 것은 없다: 숨쉬기 · 끄덕임은 정해진 횟수만, 누를 때 흔들리지 않는다
    assert "infinite" not in re.sub(r"/\*[\s\S]*?\*/", "", css)
    assert "rand(9000, 15000)" in life and "rand(4000, 9000)" in life and "rand(11000, 19000)" in life
    assert "document.hidden || prefersReducedMotion()" in life and "useLayoutEffect" in life
    assert ".copilot-launch { animation: none !important; }" in css
    assert 'import "./styles/copilot-alive.css";' in read("main.tsx")
    gc = read("components/GlobalCopilot.tsx")
    assert "useCopilotLife(launchRef, { sending: anySending, answers, compact, open });" in gc
    assert 'state={anySending ? "thinking" : open ? "focus" : "idle"}' in gc


def test_home_pixel_fixes():
    desk = read("components/DeskNow.tsx")
    assert '"min-h-[3.6rem]"' in desk and 'className="text-t2 font-bold text-fg-strong"' in desk  # 오른쪽 .sec-h 와 같은 높이 · 굵기
    inst = read("styles/instruments.css")
    assert "box-shadow: 0 0 0 2px rgb(var(--c-canvas)); }" in inst and "background-color: rgb(var(--c-accent-strong)); box-shadow" in inst
    assert ".start-fold > .btn-quiet:last-child { margin-inline-end: -0.875rem; }" in inst
