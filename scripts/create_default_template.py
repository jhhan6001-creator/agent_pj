"""기본 경영진 보고 마스터 템플릿 생성기.

    python scripts/create_default_template.py            # assets/master_template.pptx 생성
    python scripts/create_default_template.py --out my.pptx

16:9 와이드, 네이비/슬레이트 팔레트, 맑은 고딕. 7종 레이아웃(cover ~ risk_mitigation)의
예시 슬라이드를 한 장씩 담아 둔다. PPT 빌더는 이 파일의 슬라이드 마스터/빈 레이아웃을
사용하고 예시 슬라이드는 지운 뒤 새로 채운다. 슬롯 위치 규격은 mcp_servers/ppt_render.py 의 LAYOUTS.

회사 템플릿으로 바꿀 때는 이 파일을 회사 .pptx 로 교체하거나 .env 의 PPT_TEMPLATE 에 경로를 지정한다.
(회사 템플릿에 '빈 화면'/'Blank' 레이아웃이 있으면 그것을 사용)
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pptx.util import Inches  # noqa: E402

from mcp_servers.ppt_render import (  # noqa: E402
    SLIDE_H_IN, SLIDE_W_IN, WHITE, new_presentation, render_slide, sample_deck,
)


def create_template(out_path: Path) -> Path:
    prs = new_presentation(None)
    prs.slide_width = Inches(SLIDE_W_IN)
    prs.slide_height = Inches(SLIDE_H_IN)
    # 마스터 배경: 흰색
    bg = prs.slide_master.background.fill
    bg.solid()
    bg.fore_color.rgb = WHITE
    deck = sample_deck()
    deck.deck_title = "[템플릿 예시] " + deck.deck_title
    with tempfile.TemporaryDirectory() as tmp:
        for page, item in enumerate(deck.slides, start=1):
            render_slide(prs, item, deck, Path(tmp), page)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(out_path))
    return out_path


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="기본 마스터 템플릿(.pptx) 생성")
    p.add_argument("--out", default=str(ROOT / "assets" / "master_template.pptx"))
    args = p.parse_args()
    path = create_template(Path(args.out))
    print(f"템플릿 생성 완료: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
