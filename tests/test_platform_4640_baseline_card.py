"""Platform 4.64.0: 과제 기준 화면의 말과 셈 (ADR 064). 영향 판정은 서버가 하고 화면은 읽는 말로만 바꾼다. 자료는 합성이다."""
from __future__ import annotations

import json

from .screen_code import DASH, needs_node, read, run_screen

FIX = json.loads((DASH / "scripts/shots/fixtures/scenarios/baseline.json").read_text(encoding="utf-8"))
HOME, *CARDS = [r["body"] for r in FIX["routes"]]
MOVE = next(c for c in CARDS if c["baseline"]["board_rev"] == "B판")
PRICE = next(c for c in CARDS if c["baseline"]["board_rev"] == "A판" and c["baseline"]["status"] == "draft")
BASE = next(c for c in CARDS if c["baseline"]["status"] == "approved")
LIB = "lib/baseline.ts"


def ui(names: str, expr: str):
    return run_screen({LIB: names}, expr)


@needs_node
def test_the_same_part_reads_differently_when_moved_and_when_repriced():
    say = "(c: any) => [headline(c), blocked(c), ...c.impact.recheck.map((r: any) => r.title + ' < ' + causeText(r, A))]"
    got = ui("headline, blocked, causeText", f"(() => {{ const A = {json.dumps(HOME['aspects'])}; return [{json.dumps(MOVE)}, {json.dumps(PRICE)}, {json.dumps(BASE)}].map({say}); }})()")
    assert got[0][0] == "A판 기준판 01 이후 J2 전원 커넥터 항목이 바뀌었습니다" and set(got[0][2:]) == {
        "상판 케이스 < J2 전원 커넥터의 위치 변경", "충전 보드 외형 < J2 전원 커넥터의 위치 변경"}
    assert got[1][2:] == ["시제품 견적 < J2 전원 커넥터의 단가 · 금액 변경"]
    assert got[0][1] == got[1][1] == "다시 확인할 항목이 1개 남았습니다" and got[2] == ["기준 항목 9개를 확정했습니다", ""]


@needs_node
def test_unknown_and_other_revision_are_never_shown_as_fine():
    got = ui("verifiedState", "['none','ok','recheck','unknown','other_rev'].map((state: any) => { const v = verifiedState({ state, board_rev: 'A판' }); return [v.text, v.tone]; })")
    assert [t for t, _ in got] == ["검증 전", "검증함", "다시 확인 필요", "영향 미확인", "A판에서만 검증"]
    assert [tone for _, tone in got][2:] == ["warn"] * 3
    assert [u["title"] for u in MOVE["impact"]["unknown"]] == ["조립 도면"] and "조립 도면" not in [k["title"] for k in MOVE["impact"]["keep"]]


@needs_node
def test_relation_editing_keeps_one_line_per_kind():
    got = ui("toggleDep, pickDepItem, amount", """(() => {
      let d = toggleDep([], 'part', 'place'); d = toggleDep(d, 'part', 'size'); d = pickDepItem(d, 'part', 'J2');
      const one = toggleDep(d, 'part', 'size');
      return [d, one, toggleDep(one, 'part', 'place'), amount('1350', '원'), amount('13.2', 'mm'), amount('', '원')]; })()""")
    assert got[0] == [{"kind": "part", "keys": ["J2"], "aspects": ["place", "size"]}]
    assert got[1] == [{"kind": "part", "keys": ["J2"], "aspects": ["place"]}] and got[2] == []
    assert got[3:] == ["1,350 원", "13.2\u00a0mm", ""]


def test_the_screen_never_mixes_revisions_or_calls_unknown_unaffected():
    panel = read("components/BaselinePanel.tsx")
    assert "card?.baseline.id === id ? card : null" in panel and "asked.current" in panel  # 늦게 온 다른 판본의 응답을 그리지 않는다
    assert "영향 미확인" in panel and "영향 없음" not in panel.split("export default")[1]
    assert "승인 전 새 파일" in panel and "이전 자료, 판본 미상" in panel
    assert panel.count("btn-primary") == 3  # 첫 기준 만들기 · 항목이 없을 때의 항목 넣기 · 기준 승인. 한 화면에 켜지는 것은 하나다
