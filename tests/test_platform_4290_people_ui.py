"""Platform 4.29.0: 내 계정 · 사람 · 썸네일 · 변경 이력이 화면에서 같은 말과 같은 그림으로 보인다 (ADR 049). 자료는 모두 합성이다."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from core.blackboard import CHARTER_LABELS

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8")


def _node_ok() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    v = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")
    return tuple(int(x) for x in v[:2]) >= (22, 6)


needs_node = pytest.mark.skipif(not _node_ok(), reason="node 22.6 이상 필요 (--experimental-strip-types)")


def run_ts(lib: str, names: str, expr: str):
    script = f"import {{ {names} }} from {json.dumps((SRC / 'lib' / lib).as_uri())};\nconsole.log(JSON.stringify({expr}));"
    res = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
                         capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


@needs_node
def test_times_are_read_in_seoul():
    at = ["2026-12-22T15:30:00+00:00", "2026-12-22T14:59:00+00:00", "2026-12-20T05:20:00+00:00", "2025-12-20T05:20:00+00:00",
          "언젠가", None]
    now = "Date.parse('2026-12-23T01:00:00Z')"  # 서울 12월 23일 10:00
    assert run_ts("when.ts", "whenText", f"{json.dumps(at)}.map((x) => whenText(x, {now}))") == [
        "오늘 00:30", "어제 23:59", "12월 20일 (일) 14:20", "2025년 12월 20일 (토) 14:20", "언젠가", ""]
    # 이력에 남은 날짜 값은 언제 읽어도 같은 말이다 (오늘 · 어제로 바꾸지 않는다)
    assert run_ts("when.ts", "dateText", f"['2026-12-23', '2026-12-22'].map((d) => dateText(d, {now}))") == ["12월 23일 (수)", "12월 22일 (화)"]


@needs_node
def test_letters_on_the_avatar():
    names = ["한지호", "한지호 책임", "김 연구", "jiho.han.2@example.test", "Dana", "  "]
    assert run_ts("people.ts", "initials", f"{json.dumps(names)}.map((n) => [initials(n, 2), initials(n, 1)])") == [
        ["지호", "한"], ["지호", "한"], ["연구", "김"], ["J2", "J"], ["DA", "D"], ["?", "?"]]
    assert run_ts("people.ts", "roleName", "['lead', 'member', '', undefined].map(roleName)") == ["팀장", "팀원", "", ""]


@needs_node
def test_a_change_reads_as_a_sentence():
    rows = [{"label": "일정", "title": "1차 목업", "verb": "수정"}, {"label": "과제 썸네일", "title": "", "verb": "올림"}]
    assert run_ts("changes.ts", "whatText", f"{json.dumps(rows)}.map(whatText)") == ["일정 「1차 목업」 수정", "과제 썸네일 올림"]
    who = [{"by_ai": ai, "actor": {"name": name}, "via": via} for ai, name, via in (
        (True, "한지호", "dashboard"), (False, "김서연", "slack"), (False, "", "slack"), (False, "", "system"))]
    # 이름이 남지 않은 일을 AX 가 했거나 누가 했다고 짐작하지 않는다. 4.30.0 부터 AI 가 한 일의 주체는 화면 어디서나 「AX」다 (ADR 050)
    assert run_ts("changes.ts", "whoText", f"{json.dumps(who)}.map(whoText)") == ["AX", "김서연", "Slack 사용자 (이름 미확인)", "시스템"]


def test_the_same_thumbnail_component_on_every_screen():
    """그림 주소는 한 곳에서만 만들고, 과제가 나오는 화면은 모두 같은 썸네일 조각을 쓴다."""
    makes = [p.name for p in SRC.rglob("*.ts*") if re.search(r"/thumb/\$\{", p.read_text(encoding="utf-8"))]
    assert makes == ["client.ts"]
    for screen in ("layouts/AppShell.tsx", "layouts/MobileAppShell.tsx", "pages/StatusHome.tsx", "pages/ProjectWorkspace.tsx",
                   "pages/ScheduleCalendarPage.tsx", "pages/ArtifactLibrary.tsx", "components/MorningDesk.tsx",
                   "components/MobileStatusHome.tsx", "components/ChangeHistory.tsx"):
        assert re.search(r"<(ProjectThumb|ProjectTag|ProjectFace|ThumbButton|ProjectGallery)\b", read(screen)), screen


def test_history_buttons_open_something_that_is_recorded():
    recorded = {m for p in (ROOT / "core").glob("*.py") for m in re.findall(r'= Entity\("(\w+)"', p.read_text(encoding="utf-8"))}
    used: set[str] = set()
    for p in SRC.rglob("*.tsx"):
        for prop in re.findall(r'<HistoryButton entity=("\w+"|\{[^}]*\})', p.read_text(encoding="utf-8")):
            used |= {prop.strip('"')} if prop.startswith('"') else set(re.findall(r'[?:]\s*"(\w+)"', prop))
    assert {"plan", "plan_stage", "urgent", "item", "bottleneck", "artifact", "project"} <= used
    assert used <= recorded, "서버가 남기지 않는 이력을 여는 단추"


def test_my_account_is_always_in_view():
    side = read("layouts/AppShell.tsx")
    assert side.index("<AccountCard") < side.index("<nav")
    # 세로로 긴 화면을 내려도 메뉴와 내 계정이 남는다: 바깥 틀의 높이를 화면에 묶으면 붙어 있던 메뉴가 함께 밀려 올라간다
    frame = re.search(r'className="(min-h-app flex[^"]*)"', side).group(1).split()
    assert "h-full" not in frame and re.search(r"<aside[^>]*sticky top-0", side)
    phone = read("layouts/MobileAppShell.tsx")
    assert "<AccountButton" in phone and "<AccountNotice" in phone and "<AccountNotice" in side  # 등록 안 된 계정이면 두 화면 모두 알린다
    assert "<AccountPanel" in read("pages/MySettingsPage.tsx") and "<AccountHead" in read("pages/MorePage.tsx")


def test_small_window_can_take_focus_while_opening():
    """여는 순간에 inert 가 남아 있으면 초점이 들어가지 못해 Esc 로 닫히지 않는다."""
    assert "inert={!open || undefined}" in read("components/AnchoredPopover.tsx")


def test_history_uses_the_words_on_the_screen():
    screen = read("pages/ArtifactStudio.tsx")
    assert set(CHARTER_LABELS) == {"core_hypothesis", "success_kpis", "proto_budget_krw", "target_demo_weeks", "regulatory_boundary"}
    assert [label for label in CHARTER_LABELS.values() if label not in screen] == []
