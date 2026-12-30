"""Platform 4.70.0: 관리 콘솔 「주간보고 취합」 (WR-01, ADR 071). 화면 자료는 실제 서버 코드의 답이며 자료는 합성이다."""
from __future__ import annotations

import json

from .screen_code import DASH, read

ADMIN = json.loads((DASH / "scripts/shots/fixtures/scenarios/admin.json").read_text(encoding="utf-8"))
BOARD = next(r["body"] for r in ADMIN["routes"] if r["path"] == "^/api/admin/weekly/board$")


def test_fixture_is_submitted_text_only():
    dumped = json.dumps(BOARD, ensure_ascii=False)
    assert "비공개" not in dumped and "evidence" not in dumped and "question" not in dumped
    assert BOARD["status"]["missing"] == ["최지우"] and BOARD["after_draft"]["changed_lines"] == 1
    assert BOARD["draft"]["version"] == 1 and BOARD["trial"]["original_kept"]
    assert all(o["email"].endswith("@example.test") for it in BOARD["items"] for o in it["owners"])


def test_panel_is_wired_into_the_admin_console():
    panel = read("components/WeeklyCollectPanel.tsx")
    admin = read("pages/AdminConsole.tsx")
    client = read("api/client.ts")
    assert 'id: "weekly", label: "주간보고 취합"' in admin and "<WeeklyCollectPanel" in admin
    for call in ("weeklyBoard", "weeklyTrial", "weeklyMakeDraft", "weeklyDraftUrl", "weeklyLock", "weeklyLinkItem"):
        assert call in panel and f"{call}:" in client
    assert "/api/admin/weekly/board" in client and "/api/admin/weekly/template/trial" in client
    assert "제출 전 초안 · 확인 질문 · 근거 기록은 이 화면과 PPT에 들어가지 않습니다" in panel
    assert "weekly-collect.css" in read("main.tsx")
    assert '["weekly", "주간보고 취합"]' in (DASH / "scripts/shots/screens.mjs").read_text(encoding="utf-8")
