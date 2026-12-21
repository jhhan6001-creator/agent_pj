"""v0.91: 모바일 반응형 · 터치 인터랙션 · PWA — 매니페스트/메타 태그, 빌드 산출물, 모바일 빠른 입력 API."""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

from core.api_server import VERSION, create_app

from .conftest import make_engine

ROOT = Path(__file__).resolve().parent.parent
DASH = ROOT / "dashboard"
CHAN = "C0MOBILE01"
MEMBER_H = {"X-Dev-Role": "member"}


def test_version_bumped():
    from core.versions import ENGINE
    for version in (VERSION, ENGINE):
        assert re.fullmatch(r"(?:0|[1-9][0-9]*)(?:[.](?:0|[1-9][0-9]*)){2}", version)
    lock = json.loads((DASH / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["version"] == lock["packages"][""]["version"] == VERSION
    assert json.loads((DASH / "package.json").read_text(encoding="utf-8"))["version"] == VERSION
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == VERSION


def test_pwa_manifest_in_public_and_dist():
    for base in (DASH / "public", DASH / "dist"):
        m = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        assert m["name"] == "이지템 선행연구팀 AX" and m["short_name"] == "이지템 AX"
        assert m["display"] == "standalone"
        assert m["background_color"] == m["theme_color"] == "#F5F8FA"  # 4.16.0 T-22
        sizes = {i["sizes"] for i in m["icons"]}
        assert {"192x192", "512x512"} <= sizes
        assert any(i.get("purpose") == "maskable" for i in m["icons"])
        for icon in m["icons"]:
            assert (base / icon["src"].lstrip("/")).is_file(), icon["src"]
        assert (base / "apple-touch-icon.png").is_file()


def test_index_html_mobile_meta_tags():
    for html in ((DASH / "index.html").read_text(encoding="utf-8"), (DASH / "dist" / "index.html").read_text(encoding="utf-8")):
        assert "viewport-fit=cover" in html
        assert re.search(r'<meta name="theme-color" content="#F5F8FA"', html)  # 4.16.0 T-23
        # Cloudflare Access 뒤에서는 쿠키를 같이 보내야 매니페스트를 받을 수 있다
        assert re.search(r'<link rel="manifest" href="/manifest.json" crossorigin="use-credentials"', html)
        assert 'name="apple-mobile-web-app-capable" content="yes"' in html
        assert 'name="apple-mobile-web-app-status-bar-style" content="default"' in html  # 4.16.0 T-24
        assert 'rel="apple-touch-icon"' in html


def test_dashboard_dependencies_and_mobile_css_rules():
    pkg = json.loads((DASH / "package.json").read_text(encoding="utf-8"))
    assert "vaul" in pkg["dependencies"] and "react-zoom-pan-pinch" in pkg["dependencies"]
    css = (DASH / "src" / "index.css").read_text(encoding="utf-8")
    assert "100dvh" in css and "safe-area-inset-bottom" in css and "safe-area-inset-top" in css
    mobile = css[css.index("@media (max-width: 767px)"):]
    assert re.search(r"input, textarea, select[^{]*\{\s*font-size: 16px !important", mobile)
    assert "-webkit-tap-highlight-color: transparent" in mobile and "min-height: 44px" in mobile
    src = DASH / "src"
    for f in ("hooks/useIsMobile.ts", "hooks/useMobileReconnect.ts", "lib/apiClient.ts", "layouts/MobileAppShell.tsx",
              "components/AdaptiveInspector.tsx", "components/SwipeableRow.tsx", "components/MobileSlideViewer.tsx",
              "components/PullToRefresh.tsx", "components/MobileBottomSheet.tsx"):
        assert (src / f).is_file(), f
    assert "max-width: 767px" in (src / "hooks" / "useIsMobile.ts").read_text(encoding="utf-8")
    # h-screen(100vh) 은 쓰지 않는다
    for f in src.rglob("*.tsx"):
        assert not re.search(r'["\s]h-screen["\s]|min-h-screen', f.read_text(encoding="utf-8")), f
    # 세션 만료 문구 · 재인증 버튼 (1.7.0: PC 연결은 유지된다고 명시)
    assert "인증 세션이 만료되었습니다 (기존 PC 연결은 유지됩니다)" in (src / "lib" / "apiClient.ts").read_text(encoding="utf-8")
    assert "window.location.reload()" in (src / "components" / "SessionExpiredBanner.tsx").read_text(encoding="utf-8")
    # 빌드 산출물에도 반영되어 있어야 한다 (PC 에는 npm 이 없다)
    js = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (DASH / "dist" / "assets").glob("*.js"))
    assert "인증 세션이 만료되었습니다" in js and "이 슬라이드 보완 메모" in js and "주간목록" in js


def test_spa_serves_manifest_and_no_cache_index(settings):
    engine = make_engine(settings)
    with TestClient(create_app(engine)) as c:
        r = c.get("/manifest.json")
        assert r.status_code == 200 and r.json()["short_name"] == "이지템 AX"
        assert r.headers.get("cache-control") == "no-cache"
        idx = c.get("/")
        assert idx.status_code == 200 and "viewport-fit=cover" in idx.text
        assert idx.headers.get("cache-control") == "no-cache"
        assert c.get("/icon-192.png").headers["content-type"] == "image/png"


def test_idea_memo_and_slide_feedback_go_to_blackboard(settings):
    engine = make_engine(settings)
    engine.bb.get_project(CHAN, "표피냉각 RF 복합기")
    engine.ax.set_lifecycle(CHAN, "IDEA")
    with TestClient(create_app(engine)) as c:
        r = c.post(f"/api/projects/{CHAN}/notes", json={"text": "냉각 팁 온도 센서를 하나 더 넣으면?"})
        assert r.status_code == 200, r.text
        assert r.json()["ok"] is True and r.json()["slack"] is False  # Slack 미연결
        assert c.post(f"/api/projects/{CHAN}/notes", json={"text": "   "}).status_code == 400
        # 팀원도 메모 가능 (병목 보고 권한)
        assert c.post(f"/api/projects/{CHAN}/notes", json={"text": "팀원 메모"}, headers=MEMBER_H).status_code == 200
        r = c.post(f"/api/projects/{CHAN}/slides/3/feedback", json={"text": "출력 단위를 W 로 통일"})
        assert r.status_code == 200 and r.json()["slide_no"] == 3
        assert c.post(f"/api/projects/{CHAN}/slides/0/feedback", json={"text": "x"}).status_code == 400
        assert c.post(f"/api/projects/{CHAN}/slides/2/feedback", json={"text": ""}).status_code == 400
        assert c.post("/api/projects/NOPE/notes", json={"text": "x"}).status_code == 404
    msgs = [e["message"] for e in engine.bb.recent_events(CHAN, limit=20)]
    assert "냉각 팁 온도 센서를 하나 더 넣으면?" in msgs and "팀원 메모" in msgs
    assert "[슬라이드 3 보완 메모] 출력 단위를 W 로 통일" in msgs
