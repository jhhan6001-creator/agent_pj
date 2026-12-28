"""Platform 1.24.0: 모바일 단순화 1차 — 오늘 · 과제 탭, AI 진행 단계, 최근 AI 결과, 화면 분할 로딩, 정적 파일 캐시.
서버(결과 보관 · 권한 필터 · 캐시 헤더)는 실제 앱으로, 화면 순수 함수는 node 로, 나머지는 소스 수준에서 확인한다.
모든 데이터는 합성 값이다."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.event_bus import EventBus

from .conftest import make_engine

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
DASH = ROOT / "dashboard"
SRC = DASH / "src"
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
LEAD_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEAD}
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_versions_1240():
    v = tomllib.loads((ROOT / "core" / "versions.toml").read_text(encoding="utf-8"))
    pkg = json.loads((DASH / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((DASH / "package-lock.json").read_text(encoding="utf-8"))
    py = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    # 1.25.0 부터는 test_engine_2120_quick_ask 가 정확한 번호를 본다. 여기서는 버전 파일끼리 맞는지만 확인한다
    assert v["platform"] == pkg["version"] == lock["version"] == lock["packages"][""]["version"] == py["project"]["version"]
    assert tuple(int(x) for x in v["platform"].split(".")) >= (1, 24, 0)
    assert tuple(map(int, v["connect"].split("."))) >= (0, 10, 4)  # 1.24.0 당시 Connect 변경 없음, 3.5.0 에서 0.10.5
    assert "## 1.24.0" in (ROOT / "docs" / "CHANGELOG_PLATFORM.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- 서버: 최근 결과 보관
def test_event_bus_keeps_recent_results_newest_first_with_filter():
    bus = EventBus()
    bus.broadcast({"type": "progress", "project_id": "p1", "message": "단계 진행"})  # 결과가 아니면 보관하지 않는다
    for i in range(3):
        bus.broadcast({"type": "result", "project_id": "p1" if i != 1 else "secret", "kind": "completed",
                       "message": f"결과 {i}", "text": "가" * 5000, "files": ["a.pptx"], "run_id": f"r{i}"})
    items = bus.recent_results(10)
    assert [r["run_id"] for r in items] == ["r2", "r1", "r0"]
    assert items[0]["truncated"] is True and len(items[0]["text"]) == 4000
    assert items[0]["created_at"]  # 서버 시각을 붙인다
    hidden = bus.recent_results(10, visible=lambda pid: pid != "secret")
    assert [r["run_id"] for r in hidden] == ["r2", "r0"]
    assert len(bus.recent_results(1)) == 1


def test_event_bus_result_limit_and_shared_timestamp():
    bus = EventBus()
    sent = []
    import asyncio

    q: asyncio.Queue = bus.subscribe()
    for i in range(205):
        bus.broadcast({"type": "result", "project_id": "p", "kind": "direct", "message": str(i)})
    while not q.empty():
        sent.append(q.get_nowait())
    assert len(bus.recent_results(500)) == 200  # 최근 200건만
    # 실시간으로 보낸 결과 이벤트에도 보관 목록과 같은 시각이 붙어 화면에서 한 건으로 합쳐진다
    assert sent[-1]["created_at"] == bus.recent_results(1)[0]["created_at"]


@pytest.fixture
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="kim", role="member")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def test_recent_results_api_respects_private_projects(client):
    eng = client.engine
    eng.ops.set_project_private("hidden_p", True)
    eng.events.broadcast({"type": "result", "project_id": "open_p", "kind": "completed", "message": "공개 결과", "run_id": "o1"})
    eng.events.broadcast({"type": "result", "project_id": "hidden_p", "kind": "error", "message": "비공개 결과", "run_id": "h1"})
    lead = client.get("/api/me/recent-results?limit=5", headers=LEAD_H).json()
    assert {r["run_id"] for r in lead["items"]} == {"o1", "h1"}
    kim = client.get("/api/me/recent-results?limit=5", headers=KIM_H)
    assert kim.status_code == 200
    assert "h1" not in {r["run_id"] for r in kim.json()["items"]}  # 비공개 과제 결과는 팀원에게 보이지 않는다
    assert client.get("/api/me/recent-results?limit=999", headers=LEAD_H).status_code == 200  # 상한 50으로 자름


def test_hashed_assets_are_immutable_and_index_is_not(client):
    assets = sorted((DASH / "dist" / "assets").glob("index-*.js"))
    assert assets, "dist 가 없다"
    r = client.get(f"/assets/{assets[0].name}")
    assert r.status_code == 200 and "immutable" in r.headers.get("cache-control", "")
    idx = client.get("/index.html")
    assert idx.headers.get("cache-control") == "no-cache"


# ---------------------------------------------------------------- 화면 순수 함수 (node)
NODE_SCRIPT = r"""
import { mergeResults, resultTone, resultHeadline, stageLabel, refreshKind, todayOrder, resultKey } from "./dashboard/src/lib/mobileToday.ts";
const r = (o) => ({ project_id: "p", kind: "completed", message: "", text: "", files: [], run_id: "", created_at: "2026-12-16T01:00:00+00:00", ...o });
const out = {};
const merged = mergeResults([r({ run_id: "a", text: "긴 본문 전체", created_at: "2026-12-16T01:00:00+00:00" })],
  [r({ run_id: "a", text: "짧음" }), r({ run_id: "b", created_at: "2026-12-16T02:00:00+00:00" })]);
out.merged = merged.map((x) => [x.run_id, x.text]);
out.max = mergeResults(Array.from({ length: 30 }, (_, i) => r({ run_id: "x" + i })), [], 20).length;
out.keyNoRun = resultKey(r({ message: "같은 결과", created_at: "2026-12-16T01:00:00.123Z" })) === resultKey(r({ message: "같은 결과", created_at: "2026-12-16T01:00:00+00:00" }));
out.tones = ["completed", "direct", "clarify", "gate", "error", "blocked", "cancelled"].map((k) => resultTone(k).label);
out.head = [resultHeadline(r({ message: "✅ 시험 보고서 완성\n둘째 줄" })), resultHeadline(r({}))];
out.stages = [
  stageLabel({ accepted: true }), stageLabel({ accepted: true, personal: "queued" }), stageLabel({ personal: "approval" }),
  stageLabel({ personal: "running" }), stageLabel({ agent: "연구원", busy: true }), stageLabel({ busy: true }), stageLabel({}),
];
out.refresh = ["hello", "personal_ai", "progress", "execution", "team_activity", "result", "project", "bottleneck"].map(refreshKind);
out.order = todayOrder([
  { project_id: "old", updated_at: "2026-12-01" }, { project_id: "new", updated_at: "2026-12-15" },
  { project_id: "red", bottleneck_alert: "red" }, { project_id: "gate", signal: "gate_waiting" }, { project_id: "busy", busy: true },
], 4).map((p) => p.project_id);
console.log(JSON.stringify(out));
"""


def _node_ok() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    v = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")
    return (int(v[0]), int(v[1])) >= (22, 6)


@pytest.mark.skipif(not _node_ok(), reason="node 22.6 이상 필요 (--experimental-strip-types)")
def test_mobile_today_pure_functions(tmp_path):
    script = ROOT / ".tmp_test_mobile_today.mts"
    script.write_text(NODE_SCRIPT, encoding="utf-8")
    try:
        p = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", str(script)], cwd=ROOT,
                           capture_output=True, text=True, timeout=60)
    finally:
        script.unlink(missing_ok=True)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert out["merged"] == [["b", ""], ["a", "긴 본문 전체"]]  # 새것 먼저 · 같은 결과는 긴 본문 하나
    assert out["max"] == 20
    assert out["keyNoRun"] is True  # run_id 가 없어도 초 단위까지 같으면 한 건
    assert out["tones"] == ["완료", "완료", "확인 필요", "확인 필요", "실패", "실패", "취소"]
    assert out["head"] == ["시험 보고서 완성", "AI 작업이 끝났습니다"]
    assert out["stages"] == ["지시 접수 · 시작 준비 중", "켜진 내 기기를 기다리는 중", "내 PC에서 실행 승인 대기",
                             "내 PC의 AI가 처리 중", "연구원 작업 중", "AI가 단계별로 처리 중", ""]
    assert out["refresh"] == ["none", "none", "soft", "soft", "soft", "now", "now", "now"]
    assert out["order"] == ["busy", "gate", "red", "new"]


# ---------------------------------------------------------------- 화면 구성 (소스)
def test_mobile_tabs_and_routes():
    shell = read("layouts/MobileAppShell.tsx")
    for label in ('label: "오늘"', 'label: "과제"', 'label: "일정"', 'label: "더보기"'):
        assert label in shell
    assert 'label: "리서치"' not in shell  # 리서치·근거 DB는 더보기로
    assert 'go({ page: "projects" })' in shell and "과제 목록으로" in shell
    assert "showAiFab" not in shell and "mobile-ai-fab fixed" not in shell  # 별도 AI 지시 버튼 없음 (비서 하나)
    assert "useMobileAiTrigger(" in shell and "<MobileAiCommandSheet" in shell  # 지시 시트는 유지
    assert "if (openPid && isNew)" in shell  # 기존 과제 지시는 화면을 옮기지 않는다
    assert 'page === "projects"' in read("layouts/AppShell.tsx")  # 4.47.0: 주소 뒤 ?값 을 떼고 화면을 고른다
    more = read("pages/MorePage.tsx")
    assert 'go({ page: "research" })' in more and 'go({ page: "urgent" })' in more
    css = read("index.css")
    # 4.19.0: 떠 있는 비서 단추가 본문을 가려 머리줄 「AI 비서」로 옮겼다. 승인 바가 뜨면 본문 끝 여백을 늘린다
    assert "data-copilot-open" in shell and "mobile-ai-fab" not in css
    assert "html[data-thumbbar] .pb-tabbar" in css
    assert "dataset.thumbbar" in read("pages/ProjectWorkspace.tsx")


def test_mobile_home_today_and_projects_views():
    home = read("components/MobileStatusHome.tsx")
    assert 'view === "projects"' in home
    assert "<RecentAiResults" in home and "stageLabel(" in home and "todayOrder(" in home
    for gone in ("TeamPulseMatrix", "AgentTelemetryPanel", "CHIPS", 'role="tablist"', "liveOffice", "이 과제 AI 지시"):
        assert gone not in home, gone
    sh = read("pages/StatusHome.tsx")
    assert "!mobile ? api.pulse(7)" in sh  # 모바일은 팀 활동 집계를 받지 않는다
    assert "<LiveOffice execs={execs} projects={projects} tick={tick} onOpen" in sh  # 데스크톱 유지
    rr = read("components/RecentAiResults.tsx")
    assert "api.recentResults(" in rr and "mergeResults(" in rr and "whitespace-pre-wrap" in rr and "과제 열기" in rr


def test_accepted_stage_and_app_refresh_policy():
    act = read("lib/aiActivity.ts")
    assert "export function markAccepted" in act and "accepted: []" in act
    assert "markAccepted(openPid)" in read("components/MobileAiCommandSheet.tsx")
    app = read("App.tsx")
    assert "refreshKind(e.type)" in app and "SOFT_REFRESH_MS" in app
    assert "<GlobalCopilot" in app and "!isMobile && (" not in app  # 플로팅 비서(3.0.0 코파일럿)는 모바일에서도 그린다
    for page in ("ProjectWorkspace", "ResearchDbPage", "PipelineImprovePage", "MyAiConnectionPage", "ScheduleCalendarPage", "UrgentTasksPage"):
        assert f'const {page} = lazy(() => import("./pages/{page}"))' in app, page
    assert "<Suspense" in app
    assert "feedAiEvent(e)" in app and "setBusyProjects(" in app
    client = read("api/client.ts")
    assert "/api/me/recent-results" in client


def test_first_bundle_is_split():
    # 첫 화면 번들에 과제 작업실 · 일정 달력이 같이 들어가지 않는다 (나눠 받는다)
    names = [p.name for p in (DASH / "dist" / "assets").glob("*.js")]
    assert any(n.startswith("ProjectWorkspace-") for n in names)
    assert any(n.startswith("ScheduleCalendarPage-") for n in names)
    main = max((DASH / "dist" / "assets").glob("index-*.js"), key=lambda p: p.stat().st_size)
    assert main.stat().st_size < 1_500_000


def test_mobile_single_ai_entry_is_floating_assistant():
    # 사용자 결정(12/16): 플로팅 비서는 모바일에도 둔다 — 모바일 AI 진입점은 비서 하나
    fa = read("components/GlobalCopilot.tsx")  # 3.0.0: 플로팅 비서 → 전역 코파일럿 (모바일 진입점 유지)
    assert "useIsMobile()" in fa and 'can("run_commands")' in fa
    assert "openMobileAiComposer(projectId || undefined)" in fa  # 카드 안 「AI에게 지시」 → 지시 시트
    assert "openMobileAiComposer(undefined, q)" in fa  # 과제 밖 짧은 지시는 시트로 넘겨 과제만 고르게
    assert "markAccepted(pid)" in fa and "markAccepted(job.project_id)" in fa  # 접수 단계 표시
    assert "mobile-ai-fab" not in fa and "{!mobile && <div" in fa  # 4.19.0: 떠 있는 호출 단추는 PC 만
    assert "useDialogFocus(" in fa
