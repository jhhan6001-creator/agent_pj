"""Platform 4.43.0: 주간보고 양식 등록과 PPT 초안 (ADR 055).

양식은 선행연구팀 주간보고와 같은 모양(「실 적」 · 「계 획」 이름표 아래 글상자)으로 시험 안에서 만든다.
과제 이름 · 내용은 모두 지어낸 것이다. 실제 양식 파일은 저장소에 넣지 않는다.
"""
from __future__ import annotations

import asyncio
import io
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Emu, Pt

from core.api_server import create_app
from core.weekly_deck import analyze, build, classify_header, detail_text, merge_texts, week_values
from core.weekly_flow import WeeklyFlow
from core.work_calendar import KST

from .conftest import make_engine

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
FRI = date(2027, 1, 8)
FRI_10 = datetime(2027, 1, 8, 10, 0, tzinfo=KST)
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _box(slide, left, top, width, height, paras):
    tb = slide.shapes.add_textbox(Emu(left), Emu(top), Emu(width), Emu(height))
    tf = tb.text_frame
    for i, (text, size, bold, bullet) in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text, r.font.size, r.font.bold = text, Pt(size), bold
        if bullet:
            from pptx.oxml import parse_xml
            ppr = p._p.get_or_add_pPr()
            ppr.append(parse_xml(f'<a:buChar xmlns:a="{A_NS[1:-1]}" char="Ø"/>'))
    return tb


def make_template(path: Path, *, with_table: bool = False) -> Path:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _box(slide, 685800, 228600, 8000000, 400000, [("기술연구소_가상팀", 18, True, False)])
    if with_table:
        shape = slide.shapes.add_table(3, 3, Emu(300000), Emu(900000), Emu(8000000), Emu(1500000))
        for c, t in enumerate(("과제", "금주 실적", "차주 계획")):
            shape.table.cell(0, c).text = t
        shape.table.cell(1, 0).text = "가상 과제 가"
        shape.table.cell(2, 0).text = "지난 과제"
    else:
        _box(slide, 175259, 915635, 1577341, 304793, [("실  적 ", 12, True, False)])
        _box(slide, 5074709, 915635, 1577341, 304793, [("계  획", 12, True, False)])
        old = [("지난주 과제 X (예시상사)", 9, True, True), ("  - 지난주 실적 줄", 7, False, False),
               ("기타", 9, True, True), ("   - 기타 줄", 7, False, False)]
        _box(slide, 132099, 1218340, 4701540, 4988225, old)
        plan = [("가상 과제 가", 9, True, True), ("  - 계획 줄", 7, False, False),
                ("가상 과제 나 (예시상사)", 9, True, True), ("  - 계획 줄", 7, False, False),
                ("기타", 9, True, True), ("   - 기타 줄", 7, False, False)]
        _box(slide, 5053569, 1218340, 4703631, 4688143, plan)
    prs.save(str(path))
    return path


def _boxes(path: Path) -> dict[str, list[tuple[str, float, bool, bool]]]:
    prs = Presentation(str(path))
    out = {}
    for sh in prs.slides[0].shapes:
        if sh.has_text_frame and len(sh.text_frame.paragraphs) > 1:
            role = "result" if sh.left < 1000000 else "plan"
            out[role] = [(p.text, p.runs[0].font.size.pt, bool(p.runs[0].font.bold),
                          p._p.find(f"{A_NS}pPr/{A_NS}buChar") is not None) for p in sh.text_frame.paragraphs]
    return out


# ================================================================ 1. 양식 읽기 · 채우기
def test_analyze_finds_result_and_plan_boxes(tmp_path):
    info = analyze(make_template(tmp_path / "t.pptx"))
    assert info["mode"] == "textbox" and info["warnings"] == []
    assert info["boxes"]["headings"]["plan"] == ["가상 과제 가", "가상 과제 나 (예시상사)", "기타"]
    assert info["boxes"]["headings"]["result"] == ["지난주 과제 X (예시상사)", "기타"]


def test_build_rewrites_both_boxes_in_template_style(tmp_path):
    tpl = make_template(tmp_path / "t.pptx")
    items = [{"title": "가상 과제 가", "result_lines": ["- 한 일", "  - 세부"], "plan_lines": ["• 할 일"]},
             {"title": "가상 과제 나", "result_lines": [], "plan_lines": []}]
    res = build(tpl, tmp_path / "out.pptx", FRI, items)
    boxes = _boxes(tmp_path / "out.pptx")
    assert boxes["result"] == [("가상 과제 가", 9.0, True, True), ("  - 한 일", 7.0, False, False),
                               ("    - 세부", 7.0, False, False), ("가상 과제 나", 9.0, True, True),
                               ("  - (입력 없음)", 7.0, False, False)]
    assert [t for t, *_ in boxes["plan"]] == ["가상 과제 가", "  - 할 일", "가상 과제 나", "  - (입력 없음)"]
    assert "지난주" not in str(boxes) and res["mode"] == "textbox"
    assert res["warnings"] == ["입력이 없어 「(입력 없음)」으로 둔 과제: 가상 과제 나"]


def test_table_mode_when_there_are_no_boxes(tmp_path):
    tpl = make_template(tmp_path / "t.pptx", with_table=True)
    assert analyze(tpl)["mode"] == "table"
    res = build(tpl, tmp_path / "o.pptx", FRI, [{"title": "가상 과제 가", "result_lines": ["r"], "plan_lines": ["p"]},
                                                {"title": "새 과제", "result_lines": ["r2"], "plan_lines": []}])
    table = next(s for s in Presentation(str(tmp_path / "o.pptx")).slides[0].shapes if s.has_table).table
    assert table.cell(1, 1).text == "r" and table.cell(1, 2).text == "p" and table.cell(3, 0).text == "새 과제"
    assert res["added"] == ["새 과제"] and res["untouched"] == ["지난 과제"]


def test_helpers():
    assert classify_header(["과제", "금주 계획", "실적", "차주 계획"]) == {"item": 0, "result": 2, "plan": 3, "this_plan": 1}
    assert classify_header(["메모", "비고"]) is None
    assert merge_texts(["- a\n- b", "- b\n\n- c"]) == ["- a", "- b", "- c"]
    assert detail_text("1) 결과") == "  - 1) 결과" and detail_text("   · 세부") == "    - 세부"
    assert week_values(FRI)["{{보고일}}"] == "2027.01.08"
    assert WeeklyFlow.draft_filename("주간업무보고_가상팀_20261228.pptx", FRI) == "주간업무보고_가상팀_20270111.pptx"
    assert WeeklyFlow.draft_filename("보고.pptx", FRI) == "보고_20270111.pptx"


# ================================================================ 2. 흐름
@pytest.fixture
def engine(settings):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    return eng


def test_register_import_and_draft(engine, tmp_path):
    flow = engine.weekly_flow
    with pytest.raises(ValueError):
        flow.register_template(b"not a pptx", "x.pptx", LEAD)
    with pytest.raises(ValueError):
        flow.register_template(b"x", "x.docx", LEAD)
    with pytest.raises(LookupError):
        flow.make_draft(FRI)
    data = make_template(tmp_path / "t.pptx").read_bytes()
    tpl = flow.register_template(data, "주간업무보고_가상팀_20261228.pptx", LEAD)
    assert Path(tpl["stored_path"]).parent == Path(engine.settings.data_dir) / "weekly" / "templates"
    assert flow.template_headings() == ["가상 과제 가", "가상 과제 나 (예시상사)"]          # 기타 제외
    added = flow.import_template_items(LEAD)
    assert [i["title"] for i in added] == ["가상 과제 가", "가상 과제 나 (예시상사)"] and flow.template_headings() == []
    a, b = added
    flow.set_item(a["id"], owners=[KIM, PARK])
    engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "- 김 실적\n- 같은 줄", "plan": "- 김 계획"}})
    engine.weekly.submit(FRI, PARK, {a["id"]: {"result": "- 같은 줄\n- 박 실적", "plan": ""}})
    d1 = flow.make_draft(FRI, by=LEAD)
    d2 = flow.make_draft(FRI, by=LEAD)
    assert (d1["version"], d2["version"]) == (1, 2) and d2["filename"] == "주간업무보고_가상팀_20270111.pptx"
    result = [t for t, *_ in _boxes(Path(d2["stored_path"]))["result"]]
    assert result == ["가상 과제 가", "  - 김 실적", "  - 같은 줄", "  - 박 실적", "가상 과제 나 (예시상사)", "  - (입력 없음)"]
    assert "제출 0/2명" in flow.draft_note(d2) or "제출" in flow.draft_note(d2)
    rows = engine.changes._rows("SELECT entity FROM change_log WHERE entity IN ('weekly_template','report_item')")
    assert {r["entity"] for r in rows} == {"weekly_template", "report_item"}


def test_friday_status_sends_draft_file_to_lead(engine, tmp_path):
    flow = engine.weekly_flow
    flow.register_template(make_template(tmp_path / "t.pptx").read_bytes(), "보고_20261228.pptx", LEAD)
    a, _ = flow.import_template_items(LEAD)
    flow.set_item(a["id"], owners=[KIM])
    files, dms = [], []

    async def dm(uid, text, blocks):
        dms.append(uid)
        return {"ok": True, "channel": "D" + uid, "ts": "1"}

    async def upload(uid, path, filename, note):
        files.append((uid, Path(path).exists(), filename, note))
        return {"ok": True}

    engine.dm_sender, engine.file_sender = dm, upload
    engine.notices.clock = lambda: FRI_10
    out = asyncio.run(flow.run_status(FRI_10))
    assert out.endswith("초안 1판 DM 1건") and dms == ["ULEAD"]
    uid, exists, name, note = files[0]
    assert uid == "ULEAD" and exists and name == "보고_20270111.pptx" and "(입력 없음)" in note


def test_lead_home_shows_template_actions(engine, tmp_path):
    flow = engine.weekly_flow
    lead = engine.ops.get_user(LEAD)
    blocks = flow.home_section(lead, FRI)
    assert any(b.get("accessory", {}).get("action_id") == "ax_weekly_template" for b in blocks)
    flow.register_template(make_template(tmp_path / "t.pptx").read_bytes(), "t.pptx", LEAD)
    labels = [e["text"]["text"] for b in flow.home_section(lead, FRI) if b["type"] == "actions" for e in b["elements"]
              if e.get("type") == "button"]
    assert "초안 받기" in labels and "양식의 과제 2개 가져오기" in labels
    modal = flow.template_modal()
    assert modal["blocks"][1]["element"]["type"] == "file_input"


# ================================================================ 3. 웹 API
def test_api(settings, tmp_path):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    hl, hk = ({"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e}
              for e in (LEAD, KIM))
    data = make_template(tmp_path / "t.pptx").read_bytes()
    pptx_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    with TestClient(create_app(eng)) as c:
        assert c.post("/api/admin/weekly/template", headers=hk,
                      files={"file": ("t.pptx", io.BytesIO(data), pptx_type)}).status_code == 403
        assert c.post("/api/admin/weekly/template", headers=hl,
                      files={"file": ("t.txt", io.BytesIO(b"x"), "text/plain")}).status_code == 400
        up = c.post("/api/admin/weekly/template", headers=hl, files={"file": ("보고_20261228.pptx", io.BytesIO(data), pptx_type)})
        assert up.status_code == 200 and up.json()["headings"] == ["가상 과제 가", "가상 과제 나 (예시상사)"]
        assert "stored_path" not in up.json()["template"]
        assert c.get("/api/admin/weekly/template", headers=hl).json()["template"]["analysis"]["mode"] == "textbox"
        assert c.get("/api/admin/weekly/draft", headers=hl, params={"week": "2027-01-08"}).status_code == 404
        assert c.post("/api/admin/weekly/draft", headers=hl, json={"week": "2027-01-08"}).status_code == 409   # 과제 없음
        assert len(c.post("/api/admin/weekly/items/from-template", headers=hl).json()["added"]) == 2
        made = c.post("/api/admin/weekly/draft", headers=hl, json={"week": "2027-01-08"}).json()
        assert made["version"] == 1 and made["filename"] == "보고_20270111.pptx"
        got = c.get("/api/admin/weekly/draft", headers=hl, params={"week": "2027-01-08"})
        assert got.status_code == 200 and got.content[:2] == b"PK"
        assert c.get("/api/admin/weekly/draft", headers=hk, params={"week": "2027-01-08"}).status_code == 403
