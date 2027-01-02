"""Platform 4.59.0: AI 동작 이펙트 — 그림 목록 · 상태별 그림 · 끝나는 모습 · 오피스 규칙 · 움직임 범위 (ADR 061)."""
import json
import re
import subprocess
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "dashboard" / "src"
ASSETS = ROOT / "dashboard" / "public" / "assets" / "ai-fx-v1"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


def run_ts(script: str):
    res = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
                         capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT), timeout=60)
    if "bad option" in res.stderr:
        pytest.skip("node 22.6 이상 필요")
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_every_picture_has_a_name_and_a_size():
    out = run_ts("""
import * as f from './dashboard/src/components/fx/fxClips.ts';
const names = [...Object.keys(f.FX_CLIPS), ...Object.keys(f.FX_STILLS)];
console.log(JSON.stringify(names.map((n) => [f.srcOf(n), f.sizeOf(n), f.clipOf(n)?.n ?? 1])));""")
    files = {p.name for p in ASSETS.glob("*.webp")}
    assert {src.rsplit("/", 1)[1] for src, _, _ in out} == files and len(files) == 39
    for src, (w, h), n in out:
        assert src.startswith("/assets/ai-fx-v1/")
        with Image.open(ASSETS / src.rsplit("/", 1)[1]) as im:
            assert im.size == (w * n, h), src
            assert im.mode == "RGBA" and im.getpixel((0, 0))[3] == 0, src  # 바탕은 투명
            assert im.width <= 4096, src  # 휴대폰 그래픽 장치가 한 장으로 다룰 수 있는 폭


def test_manifest_lists_every_file():
    listed = json.loads((ASSETS / "manifest.json").read_text(encoding="utf-8"))["assets"]
    files = {p.name: p.stat().st_size for p in ASSETS.glob("*.webp")}
    assert {a["path"].rsplit("/", 1)[1]: a["bytes"] for a in listed} == files
    assert max(files.values()) <= 128 * 1024  # 한 장이 커지면 실행 표시가 늦게 뜬다


def test_picture_follows_the_real_state():
    out = run_ts("""
import * as f from './dashboard/src/components/fx/fxClips.ts';
console.log(JSON.stringify({
  core: [{ running: false, fresh: true }, { running: false }, { running: true, fresh: true }, { running: true, end: 'done' }, { running: false, end: 'fail' }].map(f.coreFx),
  mine: ['queued', 'approval', 'running', 'done', 'failed', undefined].map((s) => f.mineFx(s)), mineEnd: f.mineFx(undefined, 'done'),
  seam: [f.waitsForLoop('ax_core_run', 'ax_core_done'), f.waitsForLoop('ax_core_wait', 'ax_core_run'), f.waitsForLoop('prism_run', 'prism_done')],
  quiet: ['ax_core_run', 'my_ai_run', 'prism_run', 'lens_think', 'result_ppt'].map((n) => f.quietOf(n)), quietAfter: f.quietOf('ax_core_start', 'ax_core_wait'),
}));""")
    # 실행 신호가 없으면 돌지 않는다: 방금 보냈으면 한 번 켜지고, 아니면 멈춰 기다린다
    assert out["core"] == ["ax_core_start", "ax_core_wait", "ax_core_run", "ax_core_done", "ax_core_fail"]
    assert out["mine"] == ["my_ai_wait", "my_ai_wait", "my_ai_run", "my_ai_done", "my_ai_fail", "my_ai_run"] and out["mineEnd"] == "my_ai_done"
    assert out["seam"] == [True, False, True]
    assert out["quiet"] == ["ax_core", "my_ai", "prism", "lens", "result_ppt"] and out["quietAfter"] == "ax_core_wait"


def test_end_is_told_only_when_known():
    out = run_ts("""
import { endOfRun } from './dashboard/src/components/fx/fxClips.ts';
const T = Date.parse('2026-12-29T00:00:00Z'), at = (s) => new Date(T + s * 1000).toISOString();
const tone = (k) => (k === 'error' ? 'err' : k === 'gate' ? 'wait' : 'ok');
const r = (kind, s, project_id = 'p') => ({ type: 'result', project_id, kind, created_at: at(s) });
const f = (events, mine) => endOfRun(events, 'p', T, tone, mine);
console.log(JSON.stringify([f([r('answer', 5)]), f([r('error', 5)]), f([r('gate', 5)]), f([r('answer', -60)]), f([r('answer', 5, 'other')]), f([]),
  f([{ type: 'project', project_id: 'p', message: '개요서 갱신', created_at: at(3) }]), f([], 'failed'), f([r('error', 1), r('answer', 5)])]));""")
    # 사람을 기다리며 멈춘 것 · 이전 실행 · 다른 과제 · 소식 없음은 완료로 보이지 않는다
    assert out == ["done", "fail", "", "", "", "", "done", "fail", "done"]


def test_result_pictures():
    out = run_ts("""
import { artOfFiles, artOfKind } from './dashboard/src/components/fx/fxClips.ts';
console.log(JSON.stringify([['research', 'report', 'ppt', 'plan', 'lab', 'bom', 'flash', 'image', 'command', 'urgent', null].map(artOfKind),
  [['a.pptx'], ['a.kicad_sch', 'a.pdf'], ['main.c'], ['fw.hex'], ['case.STL'], ['meas.csv'], ['thumb.webp'], ['보고서.docx'], ['a.zip'], []].map(artOfFiles)]));""")
    assert out[0] == ["result_research", "result_report", "result_ppt", "result_plan", "result_lab", "result_bom", "result_flash", "result_image", "result_other", "result_other", "result_other"]
    assert out[1] == ["result_ppt", "result_circuit", "result_firmware", "result_flash", "result_housing", "result_lab", "result_image", "result_report", "result_other", None]


def test_office_shows_only_what_just_changed():
    out = run_ts("""
import { handoffs, isWaiting } from './dashboard/src/components/office/fxRules.ts';
const T = Date.parse('2026-12-29T00:00:00Z'), a = (state, status, s, projectId = 'p') => ({ state, status, at: new Date(T + s * 1000).toISOString(), projectId });
const hw = a('working', 'running', 0), rest = a('idle', '', -900, '');
console.log(JSON.stringify([
  handoffs({}, { hw_eng: hw }),
  handoffs({ hw_eng: hw, fw_eng: rest }, { hw_eng: a('idle', 'passed', 10), fw_eng: a('working', 'running', 11) }),
  handoffs({ hw_eng: hw, fw_eng: rest }, { hw_eng: a('idle', 'passed', 10), fw_eng: a('working', 'running', 11, 'other') }),
  handoffs({ hw_eng: hw }, { hw_eng: a('idle', 'running', 0) }),
  [isWaiting(a('idle', 'queued', 0), T + 60e3), isWaiting(a('idle', 'waiting', 0), T + 60e3), isWaiting(a('idle', 'queued', 0), T + 16 * 60e3), isWaiting(hw, T)],
]));""")
    assert out[0] == []  # 처음 읽은 상태
    assert out[1] == [{"from": "hw_eng", "id": "fw_eng"}]
    assert out[2] == [] and out[3] == []  # 다른 과제 · 시간이 지나 쉬게 된 것은 넘겨준 것이 아니다
    assert out[4] == [True, True, False, False]
    assert "<OfficeFx" in read("components/LiveOffice.tsx") and "on={shown && awake && !still}" in read("components/LiveOffice.tsx")


def test_one_thing_moves_and_it_can_stop():
    css, art = read("styles/ai-fx.css"), read("components/fx/FxArt.tsx")
    assert css.count("infinite") == 1 and "@media (prefers-reduced-motion: reduce)" in css
    assert "[data-offscreen] > .fx-strip" in css and "html[data-hidden] .fx-strip" in css and "useOffscreenPause" in art
    assert re.search(r"\.ai-working \.light-sweep::after \{[^}]*animation: none", css)  # 카드에서 움직이는 것은 이펙트 하나
    assert "reduced ? quietOf(name, after) : name" in art
    # 그림을 못 받으면 예전 선 그림으로 돌아간다
    for rel in ("components/AiWorking.tsx", "components/AiPulseBanner.tsx", "components/CopilotLens.tsx", "pages/LiveOfficePage.tsx"):
        assert "fallback={" in read(rel), rel


def test_drafts_use_the_prism_and_dialogue_the_core():
    assert 'core ? "ax_core_run" : done ? "prism_done" : "prism_run"' in read("components/AiPulseBanner.tsx")
    assert "<AiPulseBanner core " in read("components/ProjectDialogPanel.tsx")
    for rel in ("components/MailDraftModal.tsx", "components/PromoteModal.tsx"):
        assert "useLinger(" in read(rel), rel
