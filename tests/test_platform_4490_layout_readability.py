"""Platform 4.49.0: 레이아웃 · 가독성 1단계 — 코파일럿 단추 접기 · 설명 문단 한 줄 폭 · 손끝 44px.
소스 수준에서 단추가 내려 읽는 동안 둥글게 접히는지, 넓은 판의 설명 문단이 한 줄 폭 규칙을 쓰는지, 손가락 화면의 조작부가 44px 이상인지 확인한다."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_copilot_launcher_folds_while_reading():
    cop = read("components/GlobalCopilot.tsx")
    assert "setCompact(window.scrollY > 48)" in cop and '{ passive: true }' in cop
    assert "data-compact={compact || undefined}" in cop and "cop-launch-name" in cop
    css = read("styles/optical-motion.css")
    assert ".copilot-launch[data-compact] .cop-launch-name { display: none; }" in css
    # 마지막 줄이 단추(바닥 40px + 높이 60px) 밑에 숨지 않는다
    assert 'className="min-w-0 flex-1 pb-32"' in read("layouts/AppShell.tsx")


def test_wide_notes_wrap_near_44_characters():
    css = read("styles/instruments.css")
    assert ".measure { padding-right: max(var(--measure-min, 0px), calc(100% - 44em)); }" in css
    users = {
        "pages/MyAiConnectionPage.tsx": 3, "pages/ProviderAdmin.tsx": 1, "components/CostPanel.tsx": 1,
        "pages/AdminConsole.tsx": 1, "components/ReferenceVaultPanel.tsx": 1, "components/PcFiles.tsx": 1,
    }
    for rel, n in users.items():
        assert len(re.findall(r'className="[^"]*\bmeasure\b', read(rel))) >= n, rel


def test_touch_targets_are_44px_on_coarse_pointers():
    css = read("styles/instruments.css")
    block = css[css.index("32. 손끝 크기"):]
    for rule in (".btn-quiet { min-width: 44px; min-height: 44px; }", ".btn-quiet.is-icon { width: 44px; min-width: 44px; }",
                 ":is(button, a).chip { min-height: 44px; }", ".optical-push.h-9 { width: 44px; height: 44px; }",
                 ".input, .disclose-btn { min-height: 44px; }"):
        assert rule in block, rule
    assert "@media (pointer: coarse)" in block
    assert "disclose-btn" in read("components/motion.tsx")
