"""Platform 4.67.0: 시험 대조 탭 (LAB-01, ADR 068). 판정은 서버가 하고 화면은 읽는 말로만 바꾼다. 자료는 합성이다."""
from __future__ import annotations

import json

from .screen_code import DASH, needs_node, read, run_screen

FIX = json.loads((DASH / "scripts/shots/fixtures/scenarios/lab.json").read_text(encoding="utf-8"))
BODY = {r["path"]: r["body"] for r in FIX["routes"]}
HOME = next(b for p, b in BODY.items() if p.endswith("/lab$"))
T03 = next(p for p in HOME["plans"] if p["test_no"] == "T03")
B02 = next(b for p, b in BODY.items() if "/results/" in p and b["sample_id"] == "B-02")
LIB = "lib/lab.ts"


def ui(names: str, expr: str):
    return run_screen({LIB: names}, expr)


def test_the_fixture_is_the_real_server_answer_for_three_samples_and_a_comparison():
    assert T03["summary"] == "점등 시간 3건 중 통과 1·실패 1·미판정 1 (비교용 1건 별도)"
    got = {r["sample_id"]: (r["verdict"], r["purpose"]) for r in T03["latest"]}
    assert got == {"A-01": ("PASS", "comparison"), "B-01": ("PASS", "acceptance"), "B-02": ("FAIL", "acceptance"), "B-03": ("INDETERMINATE", "acceptance")}
    assert all("wave" not in r for r in T03["latest"]) and B02["wave"]["t"]  # 목록은 가볍게, 파형은 고른 결과에서만
    assert all(r["owner"].endswith("@example.com") for r in T03["latest"])  # 합성 계정만
    draft = next(p for p in HOME["plans"] if p["test_no"] == "T05")
    assert draft["status"] == "draft" and not draft["latest"]


@needs_node
def test_values_differences_and_verdict_words():
    got = ui("verdictState, valueText, diffText, criteriaText, computedText", f"""(() => {{ const r = {json.dumps(B02)};
      return [verdictState('PASS'), verdictState('FAIL'), verdictState('INDETERMINATE'), valueText(r.value, r.unit), diffText(r),
              diffText({{ value: null, diff: null, diff_pct: null, unit: 'ms' }}), diffText({{ value: 0.2, diff: 0.2, diff_pct: null, unit: 'V' }}),
              criteriaText(r.criteria), computedText({{ verdict: 'INDETERMINATE', verdict_computed: 'FAIL' }}), computedText(r)]; }})()""")
    assert [s["text"] for s in got[:3]] == ["통과", "실패", "미판정"] and got[0].get("shape") is None and got[1]["tone"] == "danger"
    assert got[3] == "3,082\u00a0ms" or got[3].replace("\u00a0", " ") == "3,082 ms"
    assert got[4].replace("\u00a0", " ") == "+82 ms, +2.73%"
    assert got[5] == "계산 불가" and got[6].replace("\u00a0", " ") == "+0.2 V"  # 목표가 0 이면 %를 쓰지 않는다
    assert got[7].replace("\u00a0", " ") == "허용 2,950~3,050 ms · 목표 3,000 ms"
    assert got[8] == "계산상 실패" and got[9] == ""  # 판정이 난 결과에는 계산상 결과를 붙이지 않는다


@needs_node
def test_the_wave_breaks_at_gaps_and_marks_edges():
    got = ui("waveDraw", """(() => { const w = { t: [0, 1, 2, 3, 4], y: [0, 3.3, 3.3, 0, 0], edges: [{ t: 1, edge: 'rise' }, { t: 3, edge: 'fall' }], vih: 2, vil: 0.8 };
      const a = waveDraw(w, [], 100, 50, 0), b = waveDraw(w, [{ from: 1.5, to: 2 }], 100, 50, 0);
      return [a.line.split('M').length - 1, b.line.split('M').length - 1, a.edges.map((e) => e.x), a.vih !== null, waveDraw({ t: [], y: [] }, [], 10, 10)]; })()""")
    assert got[0] == 1 and got[1] == 2 and got[2] == [25, 75] and got[3] and got[4] is None


def test_the_panel_keeps_verdicts_apart_and_never_averages():
    panel = read("components/LabPanel.tsx")
    assert "p.summary" in panel and "평균" not in panel.split("export default")[1]  # 제목은 서버가 쓴 건수 한 줄
    assert "비교용" in panel and "computedText" in panel and "labFileUrl" in panel
    assert panel.count("btn-primary") <= 3
    run = read("components/lab/RunDialog.tsx")
    assert "previewLab" in run and "layout: seen.layout" in run  # 표본 행을 본 열 구성 그대로일 때만 판정한다
    assert "열 해석이 맞음, 판정" in run and "비교용" in run
    plan = read("components/lab/PlanDialog.tsx")
    assert "허용 범위는 양 끝을 포함합니다" in plan and "숫자로 적어 주세요" in plan
    ws = read("pages/ProjectWorkspace.tsx")
    assert '{ id: "lab", label: "시험 대조"' in ws and "<LabPanel" in ws
    css = read("styles/lab.css")
    assert "border-left" not in css and "border-inline-start" not in css  # 강조 글 앞의 색 막대를 쓰지 않는다
    assert "ws-lab" in (DASH / "scripts/shots/screens.mjs").read_text(encoding="utf-8")
