"""밝은 테마 재설계 PR-4 (Platform 4.13.0): 빛 · 유리 · 움직임 정리 · 슬롭 제거.

계획안 13.2 `test_light_pr4_motion.py` ① ~ ⑧. 파일만 읽는 정적 검사다(브라우저 없음).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def tsx_files():
    return [p for p in SRC.rglob("*.ts*") if "node_modules" not in p.parts]


# ① 움직임 토큰 값(8.1)
def test_motion_tokens():
    t = read("styles/design-tokens.css")
    for s in ("--ease-out: cubic-bezier(0.23, 1, 0.32, 1)", "--ease-in-out: cubic-bezier(0.77, 0, 0.175, 1)",
              "--ease-drawer: cubic-bezier(0.32, 0.72, 0, 1)", "--dur-press: 160ms", "--dur-hover: 150ms",
              "--dur-menu-in: 180ms", "--dur-tab: 200ms", "--dur-modal-in: 250ms", "--dur-modal-out: 180ms",
              "--dur-sheet: 500ms", "--dur-toast-in: 400ms"):
        assert s in t.replace("0.23,1,0.32,1", "0.23, 1, 0.32, 1"), s


# ② 번짐 · 그라데이션 · 옛 밝은 청록 0건
def test_slop_tokens_gone():
    bad = ("--glow-", "--grad-brand", "shadow-glow", "AmbientBackdrop", "brand-bright", "#22D3EE", "#38BDF8")
    texts = [(p, p.read_text(encoding="utf-8")) for p in tsx_files()]
    texts += [(p, p.read_text(encoding="utf-8")) for p in (SRC / "index.css", SRC / "styles/light.css", SRC / "styles/design-tokens.css", DASH / "tailwind.config.js")]
    for p, t in texts:
        for b in bad:
            assert b not in t, f"{p.name}: {b}"
    assert not (SRC / "components/fx/AmbientBackdrop.tsx").exists()


# ③ 빛 장치 · 유리
def test_light_devices_and_glass():
    css = read("index.css")
    for s in (".light-studio", ".light-edge", ".light-sweep", ".glass-thin", ".glass-thick",
              "prefers-reduced-transparency", "@supports not ((backdrop-filter: blur(1px))"):
        assert s in css, s


# ④ 테두리 광선은 화면에 하나
def test_border_beam_slot():
    app = (SRC / "App.tsx").read_text(encoding="utf-8")
    beam = read("components/fx/BorderBeam.tsx")
    assert "<BeamSlotProvider>" in app and "export function BeamSlotProvider" in beam and "useBeamSlot" in beam


# ⑤ 화면 밖 정지 훅
def test_offscreen_pause_hook():
    h = read("hooks/useOffscreenPause.ts")
    assert "IntersectionObserver" in h and "visibilitychange" in h


# ⑥ TSX의 임의 층 번호 0건(예외 주석이 바로 위에 있는 줄 제외)
def test_no_arbitrary_z():
    for p in tsx_files():
        lines = p.read_text(encoding="utf-8").splitlines()
        for i, ln in enumerate(lines):
            if "z-[" in ln:
                prev = lines[i - 1] if i else ""
                assert "design-lint-disable-next-line L15:" in prev or "design-lint-disable-line L15:" in ln, f"{p.name}:{i + 1}"
    tw = (DASH / "tailwind.config.js").read_text(encoding="utf-8")
    assert 'zIndex: { sticky: "10", sidebar: "20", dock: "40", fab: "50", scrim: "60", modal: "70", popover: "80", toast: "90" }' in tw


# ⑦ 제목 위 라벨 · 넓은 자간 · 대문자
def test_kicker_and_tracking():
    ui = read("components/ui.tsx")
    head = ui[ui.index("export function PageHeader"):ui.index("export function Empty")]  # 4.30.0: 쓰지 않던 SectionHead 를 지웠다
    assert "eyebrow" not in head and "bleed" not in head
    tw = (DASH / "tailwind.config.js").read_text(encoding="utf-8")
    assert re.search(r't5: \["0\.8667rem", \{[^}]*letterSpacing: "0"', tw)
    assert re.search(r't1: \["1\.6rem", \{[^}]*letterSpacing: "-0\.01em"', tw)
    css = read("index.css")
    eb = re.search(r"\.eyebrow \{[^}]*\}", css).group(0)
    assert "tracking-" not in eb and "font-medium" in eb
    for p in tsx_files():
        t = p.read_text(encoding="utf-8")
        for w in ("uppercase", "tracking-wide", "tracking-wider", "tracking-widest"):
            assert not re.search(rf"(?<![\w-]){w}(?![\w-])", t), f"{p.name}: {w}"
    # 시트 · 패널 · 카드의 kicker는 제목 아래
    for f, title in (("components/MobileBottomSheet.tsx", "<Drawer.Title"), ("components/fx/MobileTactileCard.tsx", "<h3"),
                     ("components/AdaptiveInspector.tsx", "{title}</span>")):
        t = read(f)
        assert t.index(title) < t.index("{kicker &&"), f


# ⑧ 이모지 아이콘 0건(반응 이모지 · 사유 주석 제외)
def test_no_emoji_icons():
    pic = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u23F9\u2713\u2714\u2715\u2716\u26A0\u2630]")
    for p in tsx_files():
        if p.name == "PlanReviewBoard.tsx" or "office" in p.parts:
            continue
        lines = p.read_text(encoding="utf-8").splitlines()
        for i, ln in enumerate(lines):
            code = re.sub(r"/\*.*?\*/", "", ln)
            code = re.sub(r"(?<!:)//.*$", "", code)
            if pic.search(code):
                prev = lines[i - 1] if i else ""
                assert "design-lint-disable" in prev and "L12:" in prev, f"{p.name}:{i + 1}: {ln.strip()[:60]}"


# 설계 검사(design-lint) L06 ~ L15 0건
def test_design_lint_pr4_rules_zero():
    import json
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("node 없음")
    out = subprocess.run([node, "scripts/design-lint.mjs", "--json"], cwd=DASH, capture_output=True, text=True, timeout=120)
    j = json.loads(out.stdout)
    for r in ("L06", "L07", "L08", "L09", "L10", "L11", "L12", "L13", "L14", "L15"):
        assert j["rules"][r]["count"] == 0, (r, j["rules"][r]["items"][:3])
