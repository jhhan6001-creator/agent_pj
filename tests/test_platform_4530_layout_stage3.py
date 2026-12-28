"""Platform 4.54.0: 레이아웃 검토 3단계 — 상태 표시 안내(한 형식) · 지식·기준 관리 탐색 한 겹 · 13px 은 단어형 정보만."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_status_legend_one_form():
    leg = read("components/StatusLegend.tsx")
    for shape, word in (("stop", "막힘"), ("warn", "주의"), ("run", "AI 실행 중"), ("ok", "정상"), ("idle", "대기")):
        assert f'shape: "{shape}"' in leg and f'word: "{word}"' in leg
    attn = read("components/AttentionList.tsx")
    assert '<Word tone="danger" shape="stop" className="num">먼저 볼 것 {danger}</Word>' in attn and "<b>먼저 볼 것" not in attn
    assert '<StatusLegend className="ml-auto" note={criteria} />' in attn
    assert "{first && <span className=\"nav-label ml-auto -my-1\"><StatusLegend /></span>}" in read("layouts/AppShell.tsx")


def test_knowledge_page_has_one_navigation():
    page = read("pages/PipelineImprovePage.tsx")
    assert "<PageTabs" not in page and "<AdminConsole" in page
    console = read("pages/AdminConsole.tsx")
    assert '{ id: "inbox", label: "AI 품질 개선 대기함", show: !!inbox, count: inbox?.count },' in console
    assert '<SubNav label="지식·기준 관리 구역"' in console


def test_sentences_are_not_13px():
    """문장(<p>)에 13px(t5 · aux)을 쓰는 곳은 날짜 · 출처 · 사람 같은 단어형 정보만 남는다."""
    allowed = {"components/ThumbDialog.tsx", "components/SheetDialog.tsx", "components/MobileStatusHome.tsx", "components/AccountGate.tsx"}
    hits = set()
    for path in [*SRC.glob("components/**/*.tsx"), *SRC.glob("pages/*.tsx"), *SRC.glob("layouts/*.tsx")]:
        if re.search(r'<p [^>]*className="[^"]*\btext-(t5|aux)\b', path.read_text(encoding="utf-8")):
            hits.add(path.relative_to(SRC).as_posix())
    assert hits <= allowed, hits - allowed
    assert "13px(`t5` · `aux`)은 날짜 · 출처 · 건수 · 사람 같은 단어형 정보에만" in (ROOT / "dashboard" / "DESIGN.md").read_text(encoding="utf-8")
