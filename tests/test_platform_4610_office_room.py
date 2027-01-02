"""Platform 4.61.0: 라이브 오피스 방 그림 · 구역 점등 · 가구 뒤로 다니지 않기 · 다시 그린 과제 썸네일과 빈 화면 그림 (ADR 063)."""
import json

import pytest
from PIL import Image

from .screen_code import DASH, needs_node, read, run_screen

ROOM = DASH / "public" / "assets" / "office-room-v1"
STUDIO = DASH / "public" / "assets" / "rdax-beauty-med-v1"
ZONES = {"plan": (0, 0, 4, 4), "research": (4, 0, 8, 4), "lab": (8, 0, 12, 4), "review": (0, 4, 6, 8)}


def at(x: float, y: float) -> tuple[int, int]:
    """격자 → 방 그림의 픽셀 (그림판 640×350 의 2.5배)"""
    return round((248 + (x - y) * 28) * 2.5), round((64 + (x + y) * 14) * 2.5)


@pytest.mark.parametrize("time", ["day", "night"])
def test_room_lies_on_the_grid(time):
    with Image.open(ROOM / f"room_{time}.webp") as im:
        assert im.size == (1600, 875) and im.mode == "RGBA"
        a = im.getchannel("A")
    for x, y in ((0.3, 7.8), (11.8, 0.3), (11.8, 7.8), (6, 4), (3, 3)):
        assert a.getpixel(at(x, y)) == 255, (x, y)
    for x, y in ((-0.6, 8.2), (12.5, 4), (6, 8.5), (12.3, 7.6)):
        assert a.getpixel(at(x, y)) == 0, (x, y)
    w, h = a.size
    assert max(a.crop(b).getextrema()[1] for b in ((0, 0, w, 1), (0, h - 1, w, h), (0, 0, 1, h), (w - 1, 0, w, h))) == 0


@pytest.mark.parametrize("time", ["day", "night"])
@pytest.mark.parametrize("zone", ZONES)
def test_lamp_stays_in_its_zone(time, zone):
    with Image.open(ROOM / f"room_{time}_on_{zone}.webp") as im:
        assert im.size == (1600, 875)
        a = im.getchannel("A")
    assert a.getextrema()[1] > 200
    for other, (x0, y0, x1, y1) in {**ZONES, "lounge": (6, 4, 12, 8)}.items():
        for x in range(x0 + 1, x1):
            if other != zone:
                assert a.getpixel(at(x, y1 - 0.6)) <= 4, (other, x)
    x0, y0, x1, y1 = ZONES[zone]
    for x in (x0 + 0.6, (x0 + x1) / 2, x1 - 0.6):  # 빛은 옆 구역과 만나는 모서리 앞에서 사라진다
        assert a.getpixel(at(x, y1 - 0.08)) <= 60, x


def test_manifest_lists_every_room_picture():
    listed = json.loads((ROOM / "manifest.json").read_text(encoding="utf-8"))["assets"]
    files = {p.name: p.stat().st_size for p in ROOM.glob("*.webp")}
    assert {i["path"].rsplit("/", 1)[1]: i["bytes"] for i in listed} == files and len(files) == 10
    assert max(files.values()) <= 180 * 1024


@needs_node
def test_only_working_zones_light_up():
    out = run_screen({"components/office/SvgRoom.tsx": "zoneLights", "components/office/OfficeRoom.tsx": "roomSrc"}, """(() => {
      const live = (o) => Object.fromEntries(Object.entries(o).map(([id, [state, zone]]) => [id, { id, state, zone }]));
      return { on: zoneLights(live({ hw_eng: ['working', 'lab'], researcher: ['research', 'research'], me_eng: ['error', 'lab'], planner: ['idle', 'lounge'] })).map((l) => l.zone),
        off: zoneLights(live({ hw_eng: ['error', 'lab'], planner: ['idle', 'lounge'] })).length, src: [roomSrc(false), roomSrc(true, 'lab')] }; })()""")
    assert sorted(out["on"]) == ["lab", "research"] and out["off"] == 0
    assert out["src"] == ["/assets/office-room-v1/room_day.webp", "/assets/office-room-v1/room_night_on_lab.webp"]


@needs_node
def test_nobody_stands_behind_furniture():
    """캐릭터는 늘 방 앞에 그려진다. 키 큰 가구의 바로 뒤에 서면 가구를 뚫고 보인다."""
    out = run_screen({"components/office/floor.ts": "blocked, seatsOf"}, """({ machine: [blocked(10.9, 4.0), blocked(10.6, 3.7), blocked(11.4, 5.4)], sofa: [blocked(8, 6.85), blocked(8, 6.3)],
      seats: ['plan', 'research', 'lab', 'review', 'lounge'].flatMap(seatsOf).filter((s) => blocked(...s)) })""")
    assert out == {"machine": [True, True, False], "sofa": [True, False], "seats": []}


def test_room_falls_back_to_line_art():
    room, office = read("components/office/OfficeRoom.tsx"), read("components/LiveOffice.tsx")
    assert "lost ? <SvgRoom" in room and "<OfficeRoom live={live}" in office and "<SvgRoom" not in office
    assert "data-on={(on && ready)" in room  # 그림을 받은 뒤에 켜진다
    css = read("index.css")
    reduced = css[css.rindex("@media (prefers-reduced-motion: reduce)"):]
    assert ".office-lamp, .office-tone, .office-stage { transition: none !important; }" in reduced


def test_studio_pictures_have_clean_edges():
    """옛 그림은 그림자가 가장자리에서 잘려 흰 화면에 회색 사각형이 보였다."""
    files = sorted([
        *(STUDIO / "presets").glob("*.webp"),
        *(STUDIO / "empty").glob("*.webp"),
        *(STUDIO / "spots").glob("*.webp"),
        *(STUDIO / "guides").glob("*.webp"),
    ])
    assert len(files) == 32
    for f in files:
        with Image.open(f) as im:
            a, (w, h) = im.getchannel("A"), im.size
        assert max(a.crop(b).getextrema()[1] for b in ((0, 0, w, 1), (0, h - 1, w, h), (0, 0, 1, h), (w - 1, 0, w, h))) == 0, f.name
        assert a.getextrema()[1] == 255, f.name
    # 이름이 같아 브라우저가 옛 그림을 쓰지 않도록 주소에 판을 붙인다
    assert read("lib/beautyMedAssets.ts").count(".webp${STUDIO_REV}`") == 18 and "empty_${kind}.webp${STUDIO_REV}`" in read("components/EmptyArt.tsx")
