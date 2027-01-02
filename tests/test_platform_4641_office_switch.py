"""Platform 4.64.1: 라이브 오피스의 불을 끄고 켠다. 사람마다 저장하고 장면 안에서만 바뀐다 (ADR 063)."""
from pathlib import Path

from core.ui_prefs import UiPrefsStore, clean_prefs

from .screen_code import needs_node, read, run_screen


def test_choice_is_saved_per_person(tmp_path: Path):
    store = UiPrefsStore(tmp_path / "prefs.db")
    assert store.get("a@x.kr")["office_lights_off"] is False  # 처음에는 켜져 있다
    assert store.put("a@x.kr", {"office_lights_off": True, "agents": {}})["office_lights_off"] is True
    assert store.get("A@x.kr")["office_lights_off"] is True and store.get("b@x.kr")["office_lights_off"] is False
    assert clean_prefs({"office_lights_off": "yes"})["office_lights_off"] is False
    assert clean_prefs({"preset": "minimal"})["office_lights_off"] is False  # 예전에 저장한 설정
    assert "putUiPrefs({ preset, office_collapsed, office_lights_off, panel_office_open, agents })" in read("hooks/useUiPrefs.ts")


@needs_node
def test_old_room_stays_until_the_new_one_arrives():
    got = run_screen({"components/office/OfficeRoom.tsx": "shownRooms"}, """[
      shownRooms(false, {}), shownRooms(false, { day: true }), shownRooms(true, { day: true }), shownRooms(true, { day: true, night: true }),
      shownRooms(false, { day: true, night: true }), shownRooms(true, { night: true }), shownRooms(false, { night: true })].map((s) => (s.day ? "d" : "") + (s.night ? "n" : ""))""")
    assert got == ["", "d", "d", "n", "d", "n", "n"]


def test_switch_changes_only_the_scene():
    office, css = read("components/LiveOffice.tsx"), read("index.css")
    stage = office[office.index("office-stage mx-auto"):office.index('aria-label="라이브 피드"')]
    assert "data-night={night || undefined}" in stage and "<OfficeNight.Provider value={night}>" in stage
    assert 'className="office-switch"' in stage and 'night ? "오피스 불 켜기" : "오피스 불 끄기"' in stage
    assert "applyTheme" not in office and "wait={!ready}" in office  # 저장한 값을 읽기 전에 낮 방이 비치지 않는다
    assert '.closest(".office-hit, .office-switch")' in office  # 휴대폰에서 단추를 눌러도 캐릭터가 골라지지 않는다
    # 밤만 서서히 바뀌고 낮은 다 가려진 뒤에 빠진다
    assert '.office-tone[data-tone="night"]:not([data-on]) { opacity: 0; }' in css and "visibility var(--dur-done) var(--ease-out);" in css
    assert ".office-switch { width: 44px; min-height: 44px;" in css
    assert ".office-lamp, .office-tone, .office-stage { transition: none !important; }" in css
    assert "useTheme" not in read("components/office/palette.ts") + read("components/office/OfficeRoom.tsx")


def test_bubbles_leave_room_for_the_switch():
    assert "placed.push([B.lamp[0], 0, 640, B.lamp[1]]);" in read("components/LiveOffice.tsx")


def test_night_scene_text_is_readable():
    tokens = read("styles/design-tokens.css")
    block = tokens[tokens.index(".office-stage[data-night] {"):]

    def lum(name: str) -> float:
        rgb = [int(v) / 255 for v in block.split(f"--c-{name}:")[1].split(";")[0].split()]
        r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    for text, face in (("fg", "surface-raised"), ("fg", "surface"), ("danger", "surface-raised"), ("fg", "surface-hover")):
        a, b = lum(text), lum(face)
        assert (a + 0.05) / (b + 0.05) >= 4.5, (text, face)
