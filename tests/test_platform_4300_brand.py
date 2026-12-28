"""Platform 4.30.0 (ADR 050): 아이콘 · AX 표시 · 회사 로고의 약속. 화면이 그리는 부품과 저장소에 넣은 그림 파일이 같은 선을 쓰는지 견준다."""
from __future__ import annotations

import re

import pytest

from .screen_code import DASH, ROOT, needs_node, read, run_screen, sources

PUB, AX = DASH / "public", ROOT / "assets" / "brand" / "ax"
AGENTS = ("researcher", "strategist", "planner", "hw_eng", "fw_eng", "me_eng", "pmo_wbs", "ppt_builder")
LIGHT, INK, GLOW = "#0C959C", "#111922", "#A3E9EE"
_DRAW = "const h = require('react').createElement, html = require('react-dom/server').renderToStaticMarkup;"

pytestmark = needs_node


@pytest.fixture(scope="module")
def drawn() -> dict[str, dict[str, str]]:
    """화면이 실제로 그리는 그림."""
    return run_screen(
        {"components/icons/AxIcons.tsx": "AX_ICONS", "components/fx/AxMark.tsx": "AxMark", "lib/workIcons.ts": "agentIcon, TRACK_ICON"},
        "(() => {" + _DRAW + "const each = (o) => Object.fromEntries(Object.entries(o).map(([k, I]) => [k, html(h(I, { size: 24 }))]));"
        "return { icons: each(AX_ICONS), tracks: each(TRACK_ICON),"
        f"agents: each(Object.fromEntries({list(AGENTS)!r}.map((a) => [a, agentIcon(a)]))),"
        "mark: { big: html(h(AxMark, { size: 48 })), small: html(h(AxMark, { size: 24 })) } }; })()")


def _lines(svg: str) -> list[str]:
    """선과 점의 자리만 뽑는다. 색 · 굵기는 놓이는 곳에 따라 다르다."""
    return [" ".join(re.findall(r' (?:d|cx|cy|r|x|y|width|height|rx)="[^"]*"', tag))
            for tag in re.findall(r"<(?:path|circle|rect|ellipse|line)\b[^>]*>", svg)]


def _file_lines(path) -> list[str]:
    svg = path.read_text(encoding="utf-8")
    return _lines(re.sub(r'<rect (?:x="0\.5" y="0\.5" )?width="3[12]"[^>]*>', "", svg))  # 바탕 판은 뺀다


def test_every_icon_has_at_most_one_light_point(drawn):
    """구조는 선, 지금 볼 곳은 채운 점 하나. 점이 없는 그림은 뜻이 선에 있는 것들이고, 늘릴 때는 여기에 적는다."""
    points = {name: svg.count('class="axi-s"') for name, svg in drawn["icons"].items()}
    assert len(points) >= 75 and max(points.values()) == 1
    assert {n for n, c in points.items() if c == 0} == {
        "new-project", "approve", "due", "history", "shield", "user", "owner", "team", "comment", "storage", "cost", "fail", "skip"}


def test_icons_share_one_grid_and_one_colour(drawn):
    for name, svg in drawn["icons"].items():
        assert svg.startswith('<svg viewBox="0 0 24 24"') and 'stroke-width="1.75"' in svg, name
        assert not re.search(r"#[0-9A-Fa-f]{3,8}\b|rgb\(|url\(", svg), name
        assert set(re.findall(r'(?:fill|stroke)="([^"]+)"', svg)) <= {"none", "currentColor"}, name
        assert 'aria-hidden="true"' in svg, name  # 글자 없이 쓸 때만 이름을 준다


@pytest.mark.parametrize("kind", ["agents", "tracks"])
def test_agent_and_track_files_are_the_icons_on_screen(drawn, kind):
    files = {p.stem: p for p in (PUB / "brand" / kind).glob("*.svg")}
    assert set(files) == set(drawn[kind])
    for name, path in files.items():
        assert _file_lines(path) == _lines(drawn[kind][name]), f"{name}: npx -y -p playwright@1 node scripts/brand/build_brand_assets.mjs --only marks"
        assert path.read_text(encoding="utf-8").count(LIGHT) <= 1, name


def test_ax_mark_files_are_the_mark_on_screen(drawn):
    big, small = _lines(drawn["mark"]["big"]), _lines(drawn["mark"]["small"])
    assert big != small and len(big) == len(small) == 3  # 획 둘과 광점 하나. 작은 그림은 따로 그린다
    for path, lines, ink, light in (
        (AX / "ax-mark.svg", big, INK, LIGHT), (AX / "ax-mark-small.svg", small, INK, LIGHT), (AX / "ax-mark-mono.svg", big, INK, INK),
        (AX / "ax-mark-reverse.svg", big, "#FFFFFF", GLOW), (AX / "ax-plate.svg", big, "#FFFFFF", GLOW), (PUB / "favicon.svg", small, "#FFFFFF", GLOW)):
        svg = path.read_text(encoding="utf-8")
        assert _file_lines(path) == lines, path.name
        assert f'<g stroke="{ink}"' in svg and f'stroke="none" fill="{light}"' in svg, path.name


def test_company_logo_and_ax_mark_stay_apart(drawn):
    """회사 로고는 만든 곳, AX 표시는 AX 가 한 일. 한 그림으로 합치지 않고, 함께 나올 때는 회사 로고가 먼저다."""
    strokes = [d for d in re.findall(r' d="([^"]+)"', drawn["mark"]["big"] + drawn["mark"]["small"])]
    for logo in [*(ROOT / "assets/brand/source").glob("*.svg"), *(PUB / "brand").glob("easytem-*.svg")]:
        svg = logo.read_text(encoding="utf-8")
        assert not any(d in svg for d in strokes), logo.name
    shell = read("layouts/AppShell.tsx")
    assert shell.index("easytem-logo-horizontal-color.svg") < shell.index("<BrandNameplate")
    assert 'className="h-auto w-[200px] max-w-full"' in shell and "size={20} plate" in read("components/fx/BrandNameplate.tsx")


def test_retired_drawings_do_not_come_back():
    """4.21.0 까지의 어두운 네온 그림과 서명 배지. 이름표 옆 은색 판은 4.28.1 에서 걷었다."""
    assert not [n for n in sources() if n.endswith("AgentSignatureBadge.tsx")]
    for path in [*(PUB / "brand" / "agents").glob("*.svg"), *(PUB / "brand" / "tracks").glob("*.svg"), PUB / "favicon.svg"]:
        svg = path.read_text(encoding="utf-8").lower()
        assert not re.search(r"#0a101c|#09090b|#00f0ff|#22d3ee|#a855f7|#8b5cf6", svg), path.name
    plate = re.search(r"\.brand-nameplate \{([^}]*)\}", read("styles/glass-aluminum.css"))
    assert plate and not re.search(r"background|box-shadow|border(?!-radius)", plate[1])
