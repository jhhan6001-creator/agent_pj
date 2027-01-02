"""Platform 4.84.0: 화면 파일 미리 받기 · 칸 오류 · 필요한 자료만 다시 읽기 · 휴대폰 단추 (ADR 084). 자료는 합성이다."""
from __future__ import annotations

import json
import re
import subprocess
import tomllib

from .screen_code import DASH, ROOT, SRC, needs_node, read, run_screen

TODAY = "lib/mobileToday.ts"
_ASYNC = """
const { buildSync } = require("esbuild");
const job = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = buildSync({ stdin: { contents: job.code, resolveDir: job.dir, loader: "tsx" }, bundle: true, write: false,
  platform: "node", format: "cjs", jsx: "automatic", define: { "import.meta.env": "{}" }, logLevel: "silent" });
globalThis.window ??= { location: { protocol: "https:", host: "example.test", search: "", hash: "" }, addEventListener() {} };
const m = { exports: {} };
new Function("module", "exports", "require", out.outputFiles[0].text)(m, m.exports, require);
m.exports.run().then((v) => process.stdout.write(JSON.stringify(v)));
"""


def run_async(imports: str, body: str):
    code = f'import {{ renderToStaticMarkup, renderToString }} from "react-dom/server";\nimport {{ Suspense }} from "react";\n{imports}\nexport async function run() {{ {body} }}'
    res = subprocess.run(["node", "-e", _ASYNC], cwd=DASH, capture_output=True, text=True, encoding="utf-8", timeout=60,
                         input=json.dumps({"code": code, "dir": str(SRC)}))
    assert res.returncode == 0, res.stderr[-2000:]
    return json.loads(res.stdout)


@needs_node
def test_ready_page_draws_without_the_waiting_screen():
    got = run_async('import { lazy } from "./lib/pageFiles";', """
      let asks = 0, fail = true;
      const P = lazy(async () => { asks++; return { default: () => <b>화면</b> }; });
      const view = (X: any) => renderToString(<Suspense fallback={<i>기다림</i>}><X /></Suspense>);
      const before = view(P); await P.preload(); await P.preload(); const after = view(P);
      const Q = lazy(async () => { if (fail) throw new Error("끊김"); return { default: () => <b>둘째</b> }; });
      await Q.preload(); const lost = view(Q); fail = false; await Q.preload(); await Q.preload(); const again = view(Q);
      return { before: before.includes("기다림"), after: after.includes("화면") && !after.includes("기다림"), asks,
        lost: lost.includes("둘째"), again: again.includes("둘째") };""")
    # 한 번만 받고, 받은 뒤에는 기다림 안내 없이 그린다. 못 받은 것은 다음에 다시 받는다
    assert got == {"before": True, "after": True, "asks": 1, "lost": False, "again": True}


@needs_node
def test_slow_or_saving_connections_are_left_alone():
    got = run_screen({"lib/pageFiles.ts": "mayWarm"}, """[mayWarm(undefined, true), mayWarm({ effectiveType: "4g" }, true),
      mayWarm({ effectiveType: "3g" }, true), mayWarm({ effectiveType: "slow-2g" }, true), mayWarm({ saveData: true, effectiveType: "4g" }, true), mayWarm(undefined, false)]""")
    assert got == [True, True, False, False, False, False]


def test_heavy_pages_are_warmed_only_by_intent():
    app = read("App.tsx")
    idle = app[app.index("return warmPages("):]
    idle = idle[:idle.index("}, [list.ready]")]
    assert "ProjectWorkspace" in idle and "ScheduleCalendarPage" in idle
    assert "PipelineImprovePage" not in idle and "LiveOfficePage" not in idle  # 크고 드문 화면
    assert "warmOnIntent((hash) => FILES[hashToRoute(hash).page])" in app


@needs_node
def test_progress_refreshes_only_the_screen_it_concerns():
    got = run_screen({TODAY: "refreshScope"}, """[refreshScope("progress", "A", "A"), refreshScope("progress", "B", "A"), refreshScope("execution", "A", ""),
      refreshScope("progress", undefined, "A"), refreshScope("progress", undefined, ""),
      refreshScope("team_activity", "B", "A"), refreshScope("plan_read", "B", ""), refreshScope("result", "B", ""), refreshScope("collab", "B", "")]""")
    assert got == ["page", "list", "list", "page", "list", "page", "page", "page", "page"]


@needs_node
def test_start_end_gate_and_bottleneck_change_the_list_mark():
    got = run_screen({TODAY: "listMark, LIST_POLL_MS"}, """(() => { const p = { project_id: "A", busy: false, signal: "green", bottleneck_alert: "" };
      const base = listMark([p]);
      return { same: listMark([{ ...p, project_name: "새 이름" }]) === base, busy: listMark([{ ...p, busy: true }]) !== base,
        signal: listMark([{ ...p, signal: "red" }]) !== base, bn: listMark([{ ...p, bottleneck_alert: "x" }]) !== base,
        add: listMark([p, { ...p, project_id: "B" }]) !== base, poll: LIST_POLL_MS.live > LIST_POLL_MS.lost }; })()""")
    assert got == {"same": True, "busy": True, "signal": True, "bn": True, "add": True, "poll": True}


def test_hidden_tabs_do_not_poll():
    poll = read("hooks/usePoll.ts")
    assert "if (document.hidden) { missed = true; return; }" in poll and "visibilitychange" in poll
    for rel in ("App.tsx", "pages/StatusHome.tsx", "components/MorningDesk.tsx", "layouts/AppShell.tsx", "hooks/useConnectStatus.ts",
                "context/AuthContext.tsx", "pages/ProviderAdmin.tsx", "components/MyDevices.tsx", "pages/MyAiConnectionPage.tsx"):
        src = read(rel)
        assert "usePoll(" in src, rel
        assert not re.search(r"setInterval\((load|loadProjects|refresh|reload)\b", src), rel
    home = read("pages/StatusHome.tsx")
    assert "usePoll(load, 30000, teamShown)" in home  # 데스크를 보는 동안 팀 자료를 읽지 않는다


@needs_node
def test_card_error_stays_in_its_card_and_says_what_to_do():
    got = run_async('import CardBoundary from "./components/CardBoundary";', """
      const draw = (props: any, error: Error | null) => { const b = new CardBoundary({ name: "주간보고 초안", children: <b>내용</b>, ...props }); b.state = { error }; const r = b.render(); return r ? renderToStaticMarkup(<>{r}</>) : ""; };
      return { ok: draw({}, null), err: draw({}, new Error("x")), stale: draw({}, new Error("Failed to fetch dynamically imported module")), quiet: draw({ quiet: true }, new Error("x")) };""")
    assert got["ok"] == "<b>내용</b>" and got["quiet"] == ""
    assert "주간보고 초안: 그리지 못했습니다" in got["err"] and "다른 칸은 그대로" in got["err"] and "다시 불러오기" in got["err"]
    assert "새 판으로 바뀌었습니다" in got["stale"]


def test_every_project_tab_and_desk_card_has_its_own_boundary():
    ws = read("pages/ProjectWorkspace.tsx")
    tabs = re.findall(r'\{curSub === "(\w+)" && <(\w+)', ws)
    assert len(tabs) >= 13 and {t[1] for t in tabs} == {"CardBoundary"}, tabs
    assert '<CardBoundary name="회로 사례"' in read("components/PartsAdvisor.tsx")
    desk = read("components/MorningDesk.tsx")
    for name in ("주간보고 초안", "일정", "참여 과제 GPS", "AI 작업함"):
        assert f'<CardBoundary name="{name}">' in desk
    client = read("api/client.ts")
    assert 'load<WeeklyDraftView>("/api/weekly/me/draft", "items")' in client
    assert 'parts/cases`, "cases", "can")' in client
    assert '/api/me/jobs?limit=${limit}`, "jobs")' in client  # 답이 비어도 보던 작업 목록을 지우지 않는다


def test_capture_rig_answers_the_missing_addresses():
    routes = json.loads((DASH / "scripts/shots/fixtures/core.json").read_text(encoding="utf-8"))["routes"]
    for url in ("/api/weekly/me/draft", "/api/projects/P-SYN-001/parts/cases", "/api/me/jobs"):
        assert any(re.search(r["path"], url) and r.get("method", "GET") == "GET" for r in routes), url


def test_short_tabs_and_switches_are_44px_wide_on_phones():
    assert ".page-tab { flex: none; min-height: 44px; min-width: 44px;" in read("index.css")  # flex: none 이 없으면 긴 탭까지 44px 로 줄어 글이 겹친다
    assert ".seg { min-width: 44px; }" in read("styles/instruments.css")
    assert "min-height: 2.75rem;" not in read("styles/home-cal.css")  # 바탕 글자 15px 에서 41px 이다


def test_versions_4840():
    v = tomllib.loads((ROOT / "core/versions.toml").read_text(encoding="utf-8"))["platform"]
    assert tuple(map(int, v.split("."))) >= (4, 83, 0)
    lock = json.loads((DASH / "package-lock.json").read_text(encoding="utf-8"))
    assert json.loads((DASH / "package.json").read_text(encoding="utf-8"))["version"] == v == lock["version"] == lock["packages"][""]["version"]
    assert "## 4.84.0" in (ROOT / "docs/CHANGELOG_PLATFORM.md").read_text(encoding="utf-8")
