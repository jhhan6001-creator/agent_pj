"""Platform 4.20.0: 계획 판본 비교 · 검토 화면 계산 · 해결된 병목 이력."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def run_ts(module: str, expr: str):
    node = shutil.which("node")
    if not node:
        pytest.skip("node 없음")
    ver = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    major, minor = (int(x) for x in re.match(r"v(\d+)\.(\d+)", ver).groups())
    if (major, minor) < (22, 6):
        pytest.skip("node 22.6 이상 필요")
    code = f'import * as m from {json.dumps((SRC / "lib" / module).as_uri())}; console.log(JSON.stringify({expr}));'
    r = subprocess.run([node, "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", code],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def diff(before, after, names=None):
    return run_ts("planDiff.ts", f"m.planDiff({json.dumps(before)}, {json.dumps(after)}, {json.dumps(names or {})})")


A, B, C = ({"stage_id": i, "title": t, "owner_email": "a@x.test", "due_date": d}
           for i, t, d in (("s1", "회로", "2026-12-26"), ("s2", "기구", "2026-12-29"), ("s3", "시험", "2027-01-05")))


def test_only_owner_due_and_predecessor_are_compared_side_by_side():
    after = [A, {**B, "owner_email": "B@x.test", "due_date": "2027-01-02", "goal": "새 목표"}, C]
    r = diff([A, B, C], after, {"b@x.test": "이민호"})
    assert [x["title"] for x in r["rows"]] == ["기구"] and r["byTitle"] is False
    assert r["rows"][0]["rows"] == [{"label": "담당", "before": "a", "after": "이민호"},
                                    {"label": "기한", "before": "2026-12-29", "after": "2027-01-02"}]
    assert r["rows"][0]["others"] == ["목표"]
    assert diff([A, B, C], [A, B, C])["rows"] == []


def test_reorder_changes_predecessor_but_rename_does_not():
    moved = {x["title"]: [v["label"] for v in x["rows"]] for x in diff([A, B, C], [B, A, C])["rows"]}
    assert moved == {"기구": ["선행 단계"], "회로": ["선행 단계"], "시험": ["선행 단계"]}
    renamed = diff([A, B, C], [{**A, "title": "회로 수정"}, B, C])["rows"]
    assert len(renamed) == 1 and renamed[0]["rows"] == [] and renamed[0]["others"] == ["단계 이름"]


def test_old_snapshot_without_ids_matches_unique_titles_only():
    old = [{k: v for k, v in x.items() if k != "stage_id"} for x in (A, B, B)]
    r = diff(old, [A, B, C])
    assert r["byTitle"] is True
    assert sorted((x["title"], x["change"]) for x in r["rows"]) == [("기구", "added"), ("기구", "removed"), ("기구", "removed"), ("시험", "added")]


def test_confirm_next_goes_around_to_the_first_unread_item():
    cs = json.dumps([{"key": k} for k in "abcd"])
    assert run_ts("revisionView.ts", f'[m.nextUnread({cs}, ["b"], "a"), m.nextUnread({cs}, ["d","c"], "c"), m.nextUnread({cs}, ["a","b","c","d"], "a")]') == ["c", "a", ""]


def test_zoom_keeps_both_positions_in_view():
    p, q = {"x": .1, "y": .1, "w": 0, "h": 0}, {"x": .9, "y": .8, "w": .05, "h": .05}
    near, far, none = run_ts("revisionView.ts", f"[m.viewOf([{json.dumps(p)}, null]), m.viewOf([{json.dumps(p)}, {json.dumps(q)}]), m.viewOf([])]")
    assert near["z"] == 3 and near["x"] == pytest.approx(.5 / 3)
    assert far["z"] == 1 and none == {"x": .5, "y": .5, "z": 1}


def test_locked_snapshot_keeps_stage_ids(tmp_path):
    from core.plan_architect import PlanStore
    store = PlanStore(tmp_path / "plan.db")
    store.create("p1", deliverable_kind="tangible", final_deliverable="[합성] 보드 2매",
                 stages=[{"title": "사양 정의", "owner_discipline": "planner"}, {"title": "측정", "owner_discipline": "hw"}])
    plan = store.lock("p1", actor="lead@example.com")
    snap = store.revision("p1", 1)["plan"]["stages"]
    assert [s["stage_id"] for s in snap] == [s["stage_id"] for s in plan["stages"]]
    renamed = store.update_stage("p1", snap[1]["stage_id"], {"title": "측정과 판정"})
    r = diff(snap, renamed["stages"])
    assert [(x["title"], x["change"], x["others"]) for x in r["rows"]] == [("측정과 판정", "changed", ["단계 이름"])]


def test_resolved_bottleneck_leaves_active_list_and_stays_in_history(settings):
    from fastapi.testclient import TestClient

    from core.api_server import create_app

    from .conftest import make_engine
    settings.lead_emails = ("lead@example.com",)
    e = make_engine(settings)
    e.ops.upsert_user("lead@example.com", display_name="한팀장", role="lead", discipline="lead")
    e.bb.get_project("p_syn", "[합성] 과제")
    h = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": "lead@example.com"}
    b = e.bottlenecks.create(project_id="p_syn", title="[합성] 전극 납기 지연")
    with TestClient(create_app(e)) as c:
        assert [x["id"] for x in c.get("/api/bottlenecks", headers=h).json()["items"]] == [b["id"]]
        e.bottlenecks.resolve(b["id"], "대체 업체로 바꿈")
        assert c.get("/api/bottlenecks", headers=h).json()["items"] == []
        past = c.get("/api/bottlenecks", params={"status": "resolved"}, headers=h).json()["items"]
        assert [(x["id"], x["resolution_note"], bool(x["resolved_at"])) for x in past] == [(b["id"], "대체 업체로 바꿈", True)]
