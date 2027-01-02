"""Platform 4.71.0: 시간 찾기 · 비서 설정 · 제안 닫기 세 가지 · 비서 일정 취소 화면 (PA-01, ADR 072). 장비 예약 화면은 없다."""
from __future__ import annotations

from .screen_code import read


def test_calls_are_in_the_client():
    client = read("api/client.ts")
    for call, url in (("assistantHome", "/api/me/assistant"), ("assistantPrefs", "/api/me/assistant/prefs"), ("assistantHide", "/api/me/assistant/hide"),
                      ("assistantOffer", "/api/me/assistant/offer"), ("assistantForget", "/api/me/assistant/memory"), ("scheduleRead", "/api/me/schedule/read"),
                      ("scheduleFind", "/api/me/schedule/find"), ("schedulePreview", "/api/me/schedule/preview"), ("scheduleCreate", "/api/me/schedule/events")):
        assert f"{call}:" in client and url in client
    assert "evidence?: string" in client


def test_hide_menu_replaces_plain_dismiss():
    menu = read("components/assistant/HideMenu.tsx")
    for word in ("이번만 닫기", "내일 다시", "이 종류 숨기기", 'role="menu"', 'role="menuitem"', "aria-haspopup", "assistantHide", "z-popover"):
        assert word in menu
    for f in ("components/NextActionWidget.tsx", "components/GlobalCopilot.tsx"):
        code = read(f)
        assert "<HideMenu" in code and 'outcome: "dismissed"' not in code and 'sendFeedback(item, "dismissed")' not in code


def test_find_time_dialog_rechecks_and_shows_what_is_sent():
    dlg = read("components/assistant/FindTimeDialog.tsx")
    for word in ("빈 시간 다시 확인하고 저장", "idem_key", "e.status === 409", "어느 날인가요?", "확인 전", "빠진 시간", "장비 예약과 메일 · Slack 초대는 이번 기능에 없습니다"):
        assert word in dlg
    assert "equipment" in dlg  # 미리보기에 「장비 예약은 없음」을 그대로 보인다


def test_card_dialog_shows_memory_and_switch():
    card = read("components/assistant/AssistantCardDialog.tsx")
    for word in ("개인화", "먼저 볼 시간대", "집중 시간", "숨긴 제안", "기억한 것", "쓰는 곳", "assistantUnhide", "assistantForget", "assistantOffer", "저장한 일정은 공식 기록이라"):
        assert word in card


def test_calendar_page_wires_the_dialogs_and_assistant_events():
    page = read("pages/ScheduleCalendarPage.tsx")
    assert "<FindTimeDialog" in page and "<AssistantCardDialog" in page and "시간 찾기" in page and "비서 설정" in page
    assert 'sp.source === "assistant" ? <PaEventActions' in page and "<PaEventFacts" in page
    panel = read("components/assistant/PaEventPanel.tsx")
    assert "scheduleCancel" in panel and "이후 회차" in panel and "if (!p.mine) return null" in panel
    assert "assistant.css" in read("main.tsx")
