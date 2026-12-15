"""Platform 1.16.0: 대시보드 UI/UX 전면 개편 — 화면 코드만 바뀌고 서버 API · 권한 · 엔진은 그대로다.
소스 수준에서 디자인 토큰(6단계 타이포 · 4단 서피스 · 라운드), 공통 탭, Engine 2.4 · 2.5 · 2.6 화면 연결,
시뮬레이터 샌드박스를 확인한다."""
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_versions_in_sync():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    assert tuple(map(int, v["platform"].split("."))) >= (1, 17, 0)  # 1.17.1: 이후 판도 같은 파일을 쓴다
    pkg = json.loads((ROOT / "dashboard" / "package.json").read_text(encoding="utf-8"))
    assert pkg["version"] == v["platform"]
    assert "motion" in pkg["dependencies"]


def test_typography_and_surface_tokens():
    tw = (ROOT / "dashboard" / "tailwind.config.js").read_text(encoding="utf-8")
    for t in ("t1:", "t2:", "t3:", "t4:", "t5:", '"t6-kpi":'):
        assert t in tw
    css = read("styles/design-tokens.css")
    for var in ("--surface-1", "--surface-2", "--surface-3", "--grad-brand", "--glow-teal-sm", "--radius-section", "--radius-card"):
        assert var in css
    idx = read("index.css")
    assert ".panel" in idx and ".tile" in idx and ".page-t" in idx
    # 본문은 그라데이션 · 네온 금지: 글로우는 단추 · 활성 표시에만
    assert "outline: 2px solid var(--color-focus)" in idx


def test_seg_tabs_keyboard_and_shared_pill():
    seg = read("components/SegTabs.tsx")
    assert 'role="tablist"' in seg and 'role="tab"' in seg and "aria-selected" in seg
    assert "ArrowRight" in seg and "Home" in seg and "End" in seg
    assert "layoutId={`seg-${uid}`}" in seg
    main = read("main.tsx")
    assert "LazyMotion" in main and 'reducedMotion="user"' in main


def test_daily_briefing_on_home():
    card = read("components/DailyBriefingCard.tsx")
    assert "api.dailyBriefing" in card and "api.captureIntent" in card
    client = read("api/client.ts")
    assert '"/api/me/daily-briefing"' in client and '"/api/me/intent/capture"' in client
    home = read("pages/StatusHome.tsx")
    # 1.17.0 통합: 데스크톱은 이 카드, 모바일은 PR 55 의 요약 브리핑 카드(MobileStatusHome)가 같은 API 를 쓴다
    assert home.count("<DailyBriefingCard") == 1
    assert "api.dailyBriefing" in read("components/MobileStatusHome.tsx")


def test_engineering_studio_sandboxed():
    st = read("components/EngineeringStudio.tsx")
    assert 'sandbox="allow-scripts allow-downloads"' in st
    assert "allow-same-origin" not in st
    assert "TransformWrapper" in st
    studio = read("pages/ArtifactStudio.tsx")
    assert "<EngineeringStudio" in studio and "isLabSheet" in studio


def test_admin_monitor_four_endpoints():
    client = read("api/client.ts")
    for p in ("/api/admin/monitor/users", "/api/admin/monitor/overview", "/api/admin/monitor/api-usage", "/api/admin/monitor/underutilized"):
        assert p in client
    mon = read("components/AdminMonitor.tsx")
    for fn in ("api.monitorUsers", "api.monitorOverview", "api.monitorApiUsage", "api.monitorUnderutilized"):
        assert fn in mon
    console = read("pages/AdminConsole.tsx")
    assert "<AdminMonitor" in console
