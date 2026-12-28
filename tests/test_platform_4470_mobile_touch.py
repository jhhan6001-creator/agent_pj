"""Platform 4.47.0: 휴대폰 손맛 1단계 — 진동 공통 모듈 · 내 업무 데스크와 긴급업무 줄 밀기 · 당겨서 새로고침 확대 · 홈 화면 설치 카드.
소스 수준에서 진동이 한 모듈로 모였는지, 밀기 · 당기기가 정한 화면에만 붙었는지, 설치 안내가 상태별로 갈리는지 확인한다."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def test_vibration_goes_through_one_module():
    lib = read("lib/haptics.ts")
    for kind in ("tick", "select", "confirm", "success", "warn"):
        assert re.search(rf"\b{kind}: ", lib), kind
    assert "HAPTIC_GAP_MS = 300" in lib and "hapticDue(" in lib
    assert 'localStorage.getItem(HAPTIC_KEY) !== "off"' in lib  # 기본은 켬
    # 진동을 직접 부르는 곳은 이 모듈 하나다
    direct = sorted(str(p.relative_to(SRC)) for p in SRC.rglob("*.ts*")
                    if re.search(r"navigator\.vibrate\??\.?\(", p.read_text(encoding="utf-8")))
    assert direct == ["lib/haptics.ts"], direct
    # 줄을 누르는 것만으로는 울리지 않는다
    assert "haptic(" not in read("components/fx/MobileTactileCard.tsx")
    swipe = read("components/SwipeableRow.tsx")
    assert 'haptic("tick")' in swipe and '=== "ok" ? "success" : "confirm"' in swipe
    assert 'if (tone === "err") haptic("warn")' in read("App.tsx")


def test_vibration_can_be_switched_off_on_supported_phones():
    more = read("pages/MorePage.tsx")
    assert "hapticsSupported() &&" in more and "useHapticsPref()" in more
    assert 'label="진동"' in more


def test_desk_rows_swipe_on_phone_from_the_second_row():
    desk = read("components/DeskNow.tsx")
    assert "<SwipeableRow menu={false}" in desk
    assert "const swipe = mobile && !lead" in desk
    assert 'label: "오늘 숨김", exits: true' in desk and 'label: "내일 다시", exits: true' in desk
    # 「내일 다시」는 할 일 줄에만, 답할 일(승인)에는 없다. 같은 동작을 펼친 단추로도 준다
    assert 'g.id === "work" && r.type === "focus" && r.f.kind !== "gate"' in desk
    assert "aria-label={`내일 다시: ${title}`}" in desk
    assert 'undo.schedule(`snooze:${id}`' in desk
    snooze = read("lib/deskSnooze.ts")
    assert "export function liveSnoozes" in snooze and "until > today" in snooze


def test_urgent_rows_finish_my_item_without_opening_the_sheet():
    panel = read("components/UrgentTaskPanel.tsx")
    assert 'onRight={{ label: "내 할 일 완료", run: onMine }}' in panel
    assert "if (!stay) setOpenId(t.id)" in panel
    assert "i.assignee_email?.toLowerCase() === mail" in panel


def test_swipe_menu_can_be_left_out_when_taps_exist():
    swipe = read("components/SwipeableRow.tsx")
    assert "menu: withMenu = true" in swipe
    assert "acts.length > 0 && withMenu ?" in swipe


def test_pull_to_refresh_reaches_desk_calendar_urgent_and_project():
    shell = read("layouts/MobileAppShell.tsx")
    assert 'route.page === "calendar" || route.page === "urgent" || route.page === "project"' in shell
    assert "<PullToRefresh onRefresh=" in shell
    home = read("pages/StatusHome.tsx")
    assert "tick={tick + pulled}" in home
    ptr = read("components/PullToRefresh.tsx")
    assert "closest?.(NO_PULL)" in ptr and ".react-transform-wrapper" in ptr


def test_install_card_by_state():
    lib = read("lib/install.ts")
    assert '"beforeinstallprompt"' in lib and '"(display-mode: standalone)"' in lib
    assert 'if (standalone) return "installed"' in lib
    assert 'import "./lib/install"' in read("main.tsx")
    more = read("pages/MorePage.tsx")
    assert 'if (state === "installed") return null' in more
    assert "<InstallCard />" in more
