"""Platform 4.66.0: 회로 자료 읽기 창과 부품 교체 검토 칸 (ADR 067). 판정은 서버가 하고 화면은 읽는 말로만 바꾼다. 자료는 합성이다."""
from __future__ import annotations

import json

from .screen_code import DASH, needs_node, read, run_screen

FIX = json.loads((DASH / "scripts/shots/fixtures/scenarios/baseline-link.json").read_text(encoding="utf-8"))
BODY = {r["path"]: r["body"] for r in FIX["routes"]}
CARD = next(b for p, b in BODY.items() if p.endswith("$") and "link" not in p and isinstance(b, dict) and b.get("baseline", {}).get("status") == "draft")
PREVIEW = next(b for p, b in BODY.items() if p.endswith("/link/preview$") and b.get("plan", {}).get("change"))
LIB = "lib/baseline.ts"


def ui(names: str, expr: str):
    return run_screen({LIB: names}, expr)


@needs_node
def test_the_swap_check_never_reads_missing_data_as_same():
    j2 = next(c for c in CARD["changes"] if c["key"] == "J2")
    got = ui("checkState, heightState", f"(() => {{ const c = {json.dumps(j2['check'])}; return [c.rows.map((r: any) => [r.label, checkState(r).text, checkState(r).tone]), heightState(c.height)]; }})()")
    rows = {label: (text, tone) for label, text, tone in got[0]}
    assert rows["풋프린트"] == ("바뀜", "warn") and rows["높이"] == ("바뀜", "warn") and rows["핀 연결"] == ("바뀜", "warn")
    assert rows["정격"] == ("자료 없음", "warn")  # 파일에 정격이 없으면 같다고 하지 않는다
    assert got[1]["text"] == "한도 초과" and got[1]["tone"] == "danger"
    assert ui("heightState", "['ok','missing','none'].map((state: any) => heightState({ state, text: '' }).text)") == ["한도 안", "높이 자료 없음", "한도 미등록"]


@needs_node
def test_preview_summary_and_long_values_stay_short():
    got = ui("linkSummary, rowText, clip", f"""(() => {{ const p = {json.dumps(PREVIEW)};
      return [linkSummary(p), rowText(p.plan.change[0].rows).length < 400, clip('1 +3V3 · 2 UART_TX · 3 UART_RX · 4 GND · 5 SWDIO · 6 SWCLK · 7 NRST', 30), clip('짧은 값'),
              linkSummary({{ ready: false, files: [], reads: '', not_read: '' }})]; }})()""")
    assert got[0] == "부품 6개 · 네트 7개 · MCU 신호 4개" and got[1]
    assert got[2] == "1 +3V3 · 2 UART_TX · 3 UART_RX 외 4개" and got[3] == "짧은 값" and got[4] == "읽은 값이 없습니다"


def test_the_fixture_is_the_real_server_answer_for_a_swap_and_a_price():
    j2 = next(c for c in CARD["changes"] if c["key"] == "J2")
    assert j2["check"]["height"]["state"] == "over" and {r["key"] for r in CARD["impact"]["recheck"]} >= {"케이스", "UART_TX", "UART_RX", "FW"}
    assert "LED_EN" in {k["key"] for k in CARD["impact"]["keep"]} and not CARD["impact"]["unknown"]
    assert all("@example.com" in i["set_by"] for i in CARD["items"])  # 합성 계정만


def test_the_reading_window_previews_before_it_writes():
    dlg = read("components/baseline/LinkDialog.tsx")
    assert "previewBaselineLink" in dlg and "applyBaselineLink" in dlg and "print: seen.plan.print" in dlg  # 본 내용 그대로일 때만 넣는다
    assert dlg.count("btn-primary") == 2 and "!edits || !!pl?.too_many" in dlg  # 미리 보기 · 반영, 한 화면에 하나만
    assert "승인한 기준판은 바뀌지 않습니다" in dlg and "손으로 넣은 항목은 그대로 둡니다" in dlg
    panel = read("components/BaselinePanel.tsx")
    assert "회로 자료 읽기" in panel and "PartCheck" in panel and panel.count("btn-primary") == 3
    rel = read("components/baseline/RelationDialog.tsx")
    assert "i.proposal ?? null" in rel  # 회로 연결에서 만든 후보를 그대로 확인한다. 확인 전에는 효력이 없다
    css = read("styles/baseline.css")
    assert "border-left" not in css and "border-inline-start" not in css  # 강조 글 앞의 색 막대를 쓰지 않는다
