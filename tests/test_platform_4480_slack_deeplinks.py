"""Platform 4.48.0: Slack 알림의 [AX에서 보기]를 과제 · 항목 단위 링크로 (모바일 검토 1단계 3번).

과제 · 사람 이름은 모두 지어낸 것이다.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from adapters.slack_app import bottleneck_blocks, gate_blocks
from core import deep_links
from core.engine import EngineResult
from core.slack_actions import project_link
from core.urgent_tasks import urgent_task_blocks

URL = "https://ax.example.com/"
CFG = SimpleNamespace(public_url=URL)


def test_link_builders_are_item_level_and_safe():
    assert deep_links.project(CFG, "p_1") == "https://ax.example.com/#p/p_1"
    assert deep_links.project(CFG, "C1:17.5", collab="cr_9") == "https://ax.example.com/#p/C1%3A17.5?collab=cr_9"
    assert deep_links.project(CFG, "p_1", collab="x&y=1") == "https://ax.example.com/#p/p_1"   # 이상한 값은 버린다
    assert deep_links.calendar(CFG, "mi_1", "2027-01-08T00:00") == "https://ax.example.com/#calendar?item=mi_1&date=2027-01-08"
    assert deep_links.calendar(CFG, "mi_1", "언젠가") == "https://ax.example.com/#calendar?item=mi_1"
    assert deep_links.urgent(URL, "ut_3") == "https://ax.example.com/#urgent?task=ut_3"
    assert deep_links.project(SimpleNamespace(public_url=""), "p_1") == "" and deep_links.urgent("", "ut_3") == ""
    assert deep_links.mrkdwn("", "제목") == "제목" and deep_links.mrkdwn("https://a/#x", "a|b") == "<https://a/#x|a｜b>"


def test_slack_blocks_open_the_item():
    gate = gate_blocks(EngineResult("gate", "승인", "p_1", "t", gate={"kind": "ppt_approval"}), URL)
    assert "https://ax.example.com/#p/p_1|" in gate[1]["elements"][0]["text"]
    bn = bottleneck_blocks({"id": "bn_7", "title": "합성 병목", "status": "open", "reported_date": "2027-01-04"}, URL)
    urls = [e.get("url") for b in bn if b["type"] == "actions" for e in b["elements"] if e.get("url")]
    assert urls == ["https://ax.example.com/#calendar?item=bn_7&date=2027-01-04"]
    ut = urgent_task_blocks({"id": "ut_3", "title": "합성 긴급", "items": [], "status": "open"}, URL)
    urls = [e.get("url") for b in ut if b["type"] == "actions" for e in b["elements"] if e.get("url")]
    assert urls == ["https://ax.example.com/#urgent?task=ut_3"]


def test_dm_links(settings):
    settings.public_url = URL
    eng = SimpleNamespace(settings=settings)
    assert project_link(eng, "p_1", collab="cr_2") == "https://ax.example.com/#p/p_1?collab=cr_2"


def test_briefing_links_items(settings, monkeypatch):
    from core.morning_briefing import MorningBriefing

    settings.public_url = URL
    brief = {"overdue": [{"id": "mi_1", "item_type": "milestone", "delta_days": -1, "project_name": "[합성] 시제품",
                          "title": "평가 보고", "due_date": "2027-01-05"}],
             "due_today": [], "pending_gates": [{"project_id": "p_1", "project_name": "[합성] 시제품"}],
             "urgent_tasks": [{"task_id": "ut_3", "title": "합성 긴급"}]}
    engine = SimpleNamespace(settings=settings, daily=SimpleNamespace(build_daily_briefing=lambda **_: brief),
                             sheet=SimpleNamespace(on=lambda *a: [], state=lambda: {"configured": False, "last_error": ""}))
    mb = MorningBriefing.__new__(MorningBriefing)
    mb.engine = engine
    monkeypatch.setattr(mb, "absent", lambda today: set(), raising=False)
    text, blocks = mb.personal({"email": "kim@example.com", "display_name": "김연구"}, date(2027, 1, 6))
    flat = str(blocks)
    assert "#calendar?item=mi_1&date=2027-01-05|평가 보고>" in flat
    assert "#urgent?task=ut_3|합성 긴급>" in flat and "#p/p_1|[합성] 시제품>" in flat
    assert "<https" not in text                                         # 알림 미리보기 글에는 링크 표기를 넣지 않는다
