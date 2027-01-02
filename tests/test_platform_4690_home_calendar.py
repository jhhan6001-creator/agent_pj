"""Platform 4.69.0: 첫 화면 「일정」 판 · 축약 달력 · 코파일럿 단추 너비 구간 (UX-01, ADR 070). 자료는 합성이다."""
from __future__ import annotations

import json

from .screen_code import css_rules, needs_node, read, run_screen

LIB = "lib/compactCal.ts"


def ev(id_: str, title: str, start: str, *, end: str = "", all_day: bool = False, kind: str = "meeting", **props):
    e = {"id": id_, "title": title, "start": start, "allDay": all_day, "classNames": [], "editable": False,
         "extendedProps": {"kind": kind, "ref_id": id_, "project_id": "", "project_name": "", "status": "open", **props}}
    if end:
        e["end"] = end
    return e


LONG = "B판 커넥터 가공 위치·펌웨어 요구조건 합동 검토"
EVENTS = [
    ev("mm:1", LONG, "2026-12-29T14:00:00"),
    ev("mm:2", "외근", "2026-12-29T14:00:00"),
    ev("mm:2", "외근", "2026-12-29T14:00:00"),  # 같은 번호가 두 번 와도 한 건이다
    ev("bn:9", "시료 입고 지연 D+3", "2026-12-28", end="2027-01-01", all_day=True, kind="bottleneck", alert="", d_label="D+3"),
    ev("mm:3", "Supercalifragilisticexpialidocious_long_english_title", "2026-12-30", all_day=True, kind="milestone"),
]


def cal(expr: str):
    return run_screen({LIB: "compactMode, monthCells, weekCells, dayItems, leadText, cellSpeech, keyMove, addMonths, whenLine, spanOf"},
                      f"(() => {{ const E = {json.dumps(EVENTS, ensure_ascii=False)}; return {expr}; }})()")


@needs_node
def test_mode_follows_the_box_width_not_the_screen():
    got = run_screen({LIB: "compactMode, RICH_MIN, DOTS_MIN"},
                     "[compactMode(0), compactMode(1200), compactMode(588), compactMode(587), compactMode(300), compactMode(266), compactMode(265), compactMode(195), RICH_MIN, DOTS_MIN]")
    assert got[:8] == ["dots", "rich", "rich", "dots", "dots", "dots", "list", "list"]
    assert got[8] == 7 * 84 and got[9] == 7 * 38  # 7칸이 들어가지 않으면 칸을 줄이지 않고 한 주 목록


@needs_node
def test_month_cells_count_by_event_id_and_split_start_and_continue():
    got = cal("""(() => { const m = monthCells(E, '2026-12-29', '2026-12-29');
      const all = m.weeks.flat(); const at = (d) => all.find((c) => c.day === d);
      return { weeks: m.weeks.length, first: all[0].day, last: all[all.length - 1].day, total: m.total,
        c28: at('2026-12-28'), c29: at('2026-12-29'), c30: at('2026-12-30'), n31: at('2026-12-31').count, n01: at('2027-01-01').count,
        labels: [all[0].label, at('2026-12-01').label, at('2026-12-29').label, at('2027-01-01').label, at('2027-01-01').inMonth],
        lead29: leadText(at('2026-12-29')) }; })()""")
    assert got["weeks"] == 5 and got["first"] == "2026-11-30" and got["last"] == "2027-01-03"  # 월요일부터 다음 달 첫 주까지
    assert got["total"] == 4  # 이달에 걸친 일정 번호 수. 날마다 더한 수(8)가 아니다
    assert got["c29"]["count"] == 3 and got["c29"]["ids"] == ["mm:1", "mm:2", "bn:9"]  # 같은 번호는 한 번, 이어지는 병목은 뒤로
    assert got["c29"]["lead"]["when"] == "14:00" and got["c29"]["rest"] == 2
    assert got["lead29"] == f"14:00 {LONG} +2"
    assert got["c28"]["lead"]["when"] == "시작" and got["c28"]["lead"]["span"] == "start"
    assert got["c30"]["lead"]["title"].startswith("Supercali") and got["c30"]["rest"] == 1
    assert got["n31"] == 1 and got["n01"] == 0  # 종일 일정의 끝날(1/1)은 들지 않는다
    assert got["labels"] == ["11/30", "12/1", "29", "1/1", False]  # 다른 달 · 달의 첫날은 달을 붙인다


@needs_node
def test_continuation_days_read_as_continue_and_week_list():
    got = cal("""(() => { const w = weekCells(E, '2026-12-31', '2026-12-29');
      return { days: w.map((c) => c.day), d31: w[3].lead, span: [spanOf(E[3], '2026-12-28'), spanOf(E[3], '2026-12-30'), spanOf(E[0], '2026-12-29')],
        items: dayItems(E, '2026-12-30').map((e) => e.id) }; })()""")
    assert got["days"][0] == "2026-12-28" and got["days"][6] == "2027-01-03"
    assert got["d31"]["when"] == "계속" and got["d31"]["span"] == "cont"
    assert got["span"] == ["start", "cont", ""]
    assert got["items"] == ["mm:3", "bn:9"]  # 그날 새로 시작한 일이 이어지는 일보다 먼저


@needs_node
def test_cell_speech_says_today_selected_and_other_month():
    got = cal("""(() => { const all = monthCells(E, '2026-12-29', '2026-12-29').weeks.flat(); const at = (d) => all.find((c) => c.day === d);
      return [cellSpeech(at('2026-12-29'), true, true), cellSpeech(at('2027-01-02'), false, true), cellSpeech(at('2026-12-02'), false, false)]; })()""")
    assert got[0] == f"12월 29일 화요일, 오늘, 선택됨, 일정 3건, 14:00 {LONG} +2"
    assert got[1] == "1월 2일 토요일, 일정 없음, 다른 달"
    assert got[2] == "12월 2일 수요일, 일정을 읽는 중"  # 읽기 전에는 「없음」이라 단정하지 않는다


@needs_node
def test_keys_move_like_a_date_grid_and_the_week_list_runs_down():
    got = cal("""[keyMove('2026-12-31', 'ArrowRight', false, 'dots'), keyMove('2026-12-29', 'ArrowUp', false, 'rich'),
      keyMove('2026-12-29', 'Home', false, 'dots'), keyMove('2026-12-29', 'End', false, 'dots'),
      keyMove('2027-01-31', 'PageDown', false, 'dots'), keyMove('2026-12-29', 'PageUp', true, 'dots'),
      keyMove('2026-12-29', 'ArrowDown', false, 'list'), keyMove('2026-12-29', 'PageDown', false, 'list'),
      keyMove('2026-12-29', 'a', false, 'dots'), addMonths('2024-03-31', -1)]""")
    assert got == ["2027-01-01", "2026-12-22", "2026-12-28", "2027-01-03", "2027-02-28", "2025-12-29",
                   "2026-12-30", "2027-01-05", None, "2024-02-29"]


@needs_node
def test_when_line_for_detail():
    got = cal("""[whenLine(E[0]), whenLine(E[3]), whenLine(E[4]),
      whenLine({ ...E[0], end: '2026-12-29T15:30:00' }), whenLine({ ...E[3], start: '2026-12-29', end: '2026-12-31' })]""")
    assert got == ["14:00", "12월 28일 ~ 31일", "종일", "14:00 ~ 15:30", "12월 29일 ~ 30일"]


@needs_node
def test_fab_moves_up_only_for_controls_it_covers():
    got = run_screen({"lib/fabLift.ts": "fabLift, countsAsControl", "lib/widthTier.ts": "widthTier, FAB_SIZE"}, """(() => {
      const fab = { top: 800, bottom: 856, left: 1800, right: 1856 };
      return [fabLift(fab, [{ top: 820, bottom: 860, left: 1700, right: 1830 }], 1000),
        fabLift(fab, [{ top: 820, bottom: 860, left: 1500, right: 1600 }], 1000),
        fabLift(fab, [{ top: 300, bottom: 900, left: 1700, right: 1830 }], 1000),
        countsAsControl({ top: 0, bottom: 40, left: 0, right: 120 }, 1920), countsAsControl({ top: 0, bottom: 52, left: 0, right: 1400 }, 1920),
        countsAsControl({ top: 0, bottom: 400, left: 0, right: 300 }, 1920),
        [320, 767, 768, 1279, 1280, 1919, 1920, 2560].map(widthTier), FAB_SIZE]; })()""")
    assert got[0] == 856 - 820 + 8 and got[1] == 0 and got[2] == 0  # 화면 40%를 넘게 올라가야 하면 움직이지 않는다
    assert got[3:6] == [True, False, False]  # 표의 넓은 줄 · 큰 카드는 비킬 까닭이 아니다
    assert got[6] == ["phone", "phone", "tablet", "tablet", "desk", "desk", "wide", "wide"]
    assert got[7] == {"wide": 60, "desk": 56, "tablet": 56, "phone": 48}


def test_home_desk_shows_the_schedule_panel_for_people_who_may_see_it():
    desk = read("components/MorningDesk.tsx")
    assert 'can("view_milestones_meetings") ? <CardBoundary name="일정"><HomeSchedule' in desk and "schedule={schedule}" in desk
    assert "{schedule}{gps}{tray}" in desk  # 기존 배치(PC · 휴대폰)에서도 오른쪽 열 맨 위
    now = read("components/DeskNow.tsx")
    assert "<>{schedule}{trayFirst" in now
    home = read("components/HomeSchedule.tsx")
    assert 'role="grid"' in home and 'aria-selected' in home and "tabIndex={sel ? 0 : -1}" in home
    assert 'useSessionState("rdax.home.calDay"' in home and 'useSessionState("rdax.home.calWho"' in home  # 다녀와도 고른 날 · 범위가 그대로
    assert "ResizeObserver" in home and "compactMode(width)" in home  # 창이 아니라 판의 폭
    assert 'e.key !== "Escape"' in home and "focusCell(day)" in home  # 목록에서 Esc 는 고른 날짜 칸으로
    assert "#calendar?date=" in home
    assert "if (isDay(date)) setDay(date);" in read("pages/ScheduleCalendarPage.tsx") and "okItem" in read("pages/ScheduleCalendarPage.tsx")


def test_copilot_button_follows_the_width_contract():
    cop = read("components/GlobalCopilot.tsx")
    assert 'drawer ? "drawer" : "card"' in cop and "trap: mobile || drawer" in cop and "useFabLift(floatRef, launchRef, !mobile)" in cop
    rules = css_rules("styles/optical-motion.css")
    launch = [r for r in rules if ".copilot-launch" in r["selectors"] and "min-width" in r["set"]]
    assert {(tuple(r["at"]), r["set"]["min-width"]) for r in launch} == {((), "3.5rem"), (("@media (min-width: 1920px)",), "3.75rem")}
    float_ = [r for r in rules if ".copilot-float" in r["selectors"] and "bottom" in r["set"]][0]
    assert "var(--fab-lift, 0px)" in float_["set"]["bottom"]
    wide = [r for r in rules if ".copilot-float" in r["selectors"] and r["at"] == ["@media (min-width: 1920px)"]][0]
    assert "var(--page-max)" in wide["set"]["right"] and wide["set"]["right"].endswith("8rem)")
    index = read("index.css")
    assert '.copilot-panel[data-mode="drawer"][data-state="closed"] { transform: translateX(100%); }' in index
    assert "max-w-[var(--page-max)]" in index
    tokens = read("styles/design-tokens.css")
    assert "--page-max: 1440px;" in tokens and "@media (min-width: 1920px) { :root { --page-max: 1680px; } }" in tokens


def test_home_calendar_css_keeps_the_house_style():
    css = read("styles/home-cal.css")
    assert "border-left" not in css and "border-inline-start" not in css  # 강조 앞 색 막대 없음
    assert "word-break: keep-all" in css and "overflow-wrap: anywhere" in css and "-webkit-line-clamp: 2" in css
    assert "min-height: max(2.75rem, 44px)" in css  # 손가락으로 누르는 칸은 44px 이상. 바탕 글자가 15px 이라 2.75rem 만으로는 41px 이다(4.82.0)
    assert "prefers-reduced-motion" in css and "forced-colors" in css
    assert 'import "./styles/home-cal.css"' in read("main.tsx")
