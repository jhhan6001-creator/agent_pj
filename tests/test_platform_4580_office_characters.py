"""Platform 4.58.0: 라이브 오피스 Blender 캐릭터 10명 — 그림 목록 · 동작 규칙 · 색 바꾸기 · 흐름도 얼굴 (ADR 060)."""
import json
import re
import subprocess
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"
ASSETS = ROOT / "dashboard" / "public" / "assets" / "office-characters-v2"
CLIPS = {"idle": 8, "working": 16, "review": 16, "error": 8, "done": 12, "walkf": 8, "walkb": 8}
AGENTS = ("router", "planner", "strategist", "researcher", "hw_eng", "fw_eng", "me_eng", "reviewer", "ppt_builder", "pmo_wbs")
POSES = ("idle", "working", "review", "error", "done")


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def run_ts(script: str):
    res = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
                         capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT), timeout=60)
    if "bad option" in res.stderr:
        pytest.skip("node 22.6 이상 필요")
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("agent", AGENTS)
def test_assets_match_sizes(agent):
    want = {f"{agent}-poses@2x.tint.webp": (1280, 320), f"{agent}-face.webp": (160, 160), f"{agent}-face.tint.webp": (160, 160)}
    for clip, n in CLIPS.items():
        want[f"{agent}-{clip}.strip.webp"] = want[f"{agent}-{clip}.tint.webp"] = (128 * n, 160)
    for pose in POSES:
        want[f"{agent}-{pose}.webp"], want[f"{agent}-{pose}@2x.webp"] = (128, 160), (256, 320)
    assert len(want) == 27
    for name, size in want.items():
        with Image.open(ASSETS / name) as im:
            assert im.size == size, name
            assert im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0, name  # 바탕은 투명


def test_manifest_lists_every_file():
    listed = json.loads((ASSETS / "manifest.json").read_text(encoding="utf-8"))["assets"]
    files = {p.name: p.stat().st_size for p in ASSETS.glob("*.webp")}
    assert {a["path"].rsplit("/", 1)[1]: a["bytes"] for a in listed} == files and len(files) == 270
    # 한 장이 커지면 첫 화면이 늦어진다: 정지 그림 16KB · 띠 72KB
    assert max(v for k, v in files.items() if k.count(".") == 1 and "@2x" not in k) <= 16 * 1024
    assert max(v for k, v in files.items() if ".strip." in k) <= 72 * 1024


def test_picture_rules():
    out = run_ts("""
import * as s from './dashboard/src/components/office/sprites.ts';
console.log(JSON.stringify({ clips: s.CLIPS, clip: ['idle', 'working', 'review', 'research', 'error'].map(s.clipOf),
  walk: [[-1, 1], [1, 1], [1, -1], [-1, -1], [5, 0]].map(([x, y]) => s.walkOf(x, y)),
  done: s.stillOf('hw_eng', 'done'), big: s.stillOf('hw_eng', 'review', true), walkStill: s.stillOf('hw_eng', 'walkf').src,
  strip: s.stripOf('router', 'working').src, tint: [s.tintOf('#01b2ba', '#01B2BA'), s.tintOf('', '#01B2BA'), s.tintOf('#FCD34D', '#01B2BA')],
  has: [s.hasSprite('pmo_wbs'), s.hasSprite('unknown')] }));""")
    assert {k: v["frames"] for k, v in out["clips"].items()} == CLIPS
    assert out["clip"] == ["idle", "working", "review", "working", "error"]
    # walkf 는 왼쪽 아래, walkb 는 오른쪽 위를 보고 그렸다. 반대쪽은 뒤집는다
    assert out["walk"] == [{"clip": "walkf", "flip": False}, {"clip": "walkf", "flip": True}, {"clip": "walkb", "flip": False},
                           {"clip": "walkb", "flip": True}, {"clip": "walkf", "flip": True}]
    assert out["done"]["sx"] == 11 * 128 and out["big"]["sx"] == 2 * 256 and out["big"]["src"].endswith("hw_eng-review@2x.webp")
    assert out["walkStill"].endswith("hw_eng-idle.webp") and out["strip"].endswith("/office-characters-v2/router-working.strip.webp")
    assert out["tint"] == ["", "", "#FCD34D"] and out["has"] == [True, False]


def test_color_keeps_blender_character():
    out = run_ts("""
import { lookOf, OFFICE_AGENTS } from './dashboard/src/components/office/agents.ts';
const m = OFFICE_AGENTS[4];
console.log(JSON.stringify([{}, { color: '#FCD34D' }, { accessory: 'coffee' }, { color: '#FCD34D', classic: true }, { accessory: 'coffee', classic: false }].map((l) => lookOf(m, l).classic)));""")
    assert out == [False, False, True, True, False]
    form = read("components/CharacterCustomizer.tsx")
    color, prop = form.index('aria-label="색"'), form.index('label="소품"')
    locks = [m.start() for m in re.finditer(r"<fieldset disabled=\{!!cur\.bodyImage \|\| isStudio\}>", form)]
    assert len(locks) == 1 and color < locks[0] < prop  # 색은 열려 있고 소품만 잠긴다


def test_motion_scope():
    css, act, office = read("styles/office-sprite.css"), read("components/office/useAct.ts"), read("components/LiveOffice.tsx")
    assert css.count("infinite") == 1 and "@media (prefers-reduced-motion: reduce)" in css
    assert "--dur-walk: 900ms" in read("styles/design-tokens.css") and "const WALK_MS = 900;" in act
    assert "reduced ? { clip: clipOf(state), moving: false }" in act
    assert "shown && awake && !still" in office  # 보이지 않거나 움직임 줄이기면 쉬는 동작도 미리 받기도 없다
    body = read("components/office/Character.tsx")
    assert "<g>{shadow}<Sprite" in body and "{shadow}\n      <g className={bob}>" in body  # 그림자는 흔들리지 않는다


def test_flow_faces_skip_human_gate():
    out = run_ts("""
import { readFileSync } from 'node:fs';
const src = readFileSync('./dashboard/src/lib/runView.ts', 'utf8');
const line = src.split('\\n').find((l) => l.startsWith('export const stepAgent')).replace('export const stepAgent = (s: Pick<RunStep, "kind" | "agent">): string =>', 'return (s) =>');
const f = new Function(line)();
console.log(JSON.stringify([f({ kind: 'gate', agent: 'human_gate' }), f({ kind: 'reviewer', agent: 'reviewer' }), f({ kind: 'router', agent: 'router' }), f({ kind: 'agent', agent: 'hw_eng' })]));""")
    assert out == ["", "reviewer", "router", "hw_eng"]
    assert "<AgentFace" in read("components/run/RunStage.tsx") and "<AgentFace" in read("pages/LivePipeline.tsx")
