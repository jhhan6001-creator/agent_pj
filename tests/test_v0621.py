"""v0.62.1: PC 확인 피드백 수정 (QA 상세 노출 · 축 단위 · 근거 정합성 · 예산 정합성 · 슬라이드 수 · PPT 교차 검토)."""
from __future__ import annotations

from pathlib import Path

from agents.registry import RAG_AGENTS, AgentRunner, _document_text
from core.consistency import budget_reconciliation, ppt_budget_instruction
from core.engine import format_result, qa_remaining_lines, write_qa_report
from core.schemas import ChartSpec

from .test_core import _artifact
from .test_v02 import make_pdf, template  # noqa: F401  (pytest fixture 재사용)
from .test_v04 import _event
from .conftest import make_engine


# ------------------------------------------------------------------ 1. QA 미해결 항목 노출
def test_qa_remaining_lines_and_report(tmp_path):
    res = {"pptx_path": str(tmp_path / "deck.pptx"), "qa_passed": False, "slide_count": 8, "render_method": "powerpoint",
           "remaining_issues": {"5": ["label: 차트 y축 단위가 세로로 쪼개짐"], "2": ["overflow: 표 셀 넘침"]},
           "qa_fix_log": [{"attempt": 1, "slide_no": 5, "issues": ["overflow(추정): 본문"], "action": "본문 폰트 1.5pt 축소"}]}
    lines = qa_remaining_lines(res)
    assert lines == ["• 2번 슬라이드: overflow: 표 셀 넘침", "• 5번 슬라이드: label: 차트 y축 단위가 세로로 쪼개짐"]
    path = Path(write_qa_report(Path(res["pptx_path"]), res))
    text = path.read_text(encoding="utf-8")
    assert path.name == "deck_qa_report.md" and "5번 슬라이드" in text and "폰트 1.5pt" in text and "8장" in text


async def test_unresolved_qa_shown_in_note(settings, monkeypatch, template):  # noqa: F811
    settings.template_path = template
    engine = make_engine(settings)

    async def fake_build(*a, **k):
        p = settings.workspace_dir / "C01" / "outputs" / "x.pptx"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"pptx")
        return {"pptx_path": str(p), "qa_passed": False, "slide_count": 8, "render_method": "powerpoint",
                "qa_fix_log": [], "remaining_issues": {"5": ["label: 축 단위 세로 분리"]}}

    monkeypatch.setattr(engine.mcp, "build_presentation", fake_build)
    res = await engine.handle_event(_event("C01"))
    final = await engine.resume("C01", "approve")
    note = next(n for n in final.notes if "PPT 생성 완료" in n)
    assert "QA 일부 미해결" in note and "5번 슬라이드: label: 축 단위 세로 분리" in note
    assert any(f.endswith("_qa_report.md") for f in final.files)
    # 2·5. PPT Builder 도 LLM 교차 검토 (python:rules 아님)
    ppt_reviews = [r for r in final.reviews if "ppt" in r.target_artifact_id]
    assert ppt_reviews and all(r.reviewer_model != "python:rules" for r in ppt_reviews)
    assert res.kind == "gate"
    await engine.close()


def test_chart_unit_is_horizontal(tmp_path, monkeypatch):
    import matplotlib.axes

    from mcp_servers import ppt_render

    seen = {}
    orig = matplotlib.axes.Axes.set_ylabel

    def spy(self, label, *a, **k):
        seen.update(label=label, rotation=k.get("rotation"))
        return orig(self, label, *a, **k)

    monkeypatch.setattr(matplotlib.axes.Axes, "set_ylabel", spy)
    spec = ChartSpec(chart_type="bar", title="표피 온도", labels=["A", "B"],
                     datasets=[{"name": "s", "values": [40, 42]}], unit="온도\n(°C)")
    out = ppt_render.render_chart(spec, tmp_path / "c.png", size_in=(3, 2))
    assert out.exists() and seen == {"label": "온도 (°C)", "rotation": 0}


# ------------------------------------------------------------------ 2. 근거 정합성
def test_pdf_attachment_body_reaches_prompt(tmp_path, settings, blackboard):
    pdf = make_pdf(tmp_path / "rf_trial.pdf", ["가정용 RF 기기 임상 결과 주름 개선"])
    assert "RF" in _document_text(pdf)
    runner = AgentRunner(settings, None, blackboard)  # type: ignore[arg-type]
    prompt = runner.build_user_prompt(blackboard.get_project("p1"), "PRD 작성", [], attachments=[str(pdf)])
    assert "본문 앞부분" in prompt and "임상 결과" in prompt
    assert "planner" in RAG_AGENTS


def test_reviewer_prompt_mentions_source_scope():
    from agents.prompts import COMMON_RULES, REVIEWER_PROMPT

    assert "근거 범위" in COMMON_RULES and "펠티어" in COMMON_RULES
    assert "실제로 검증" in REVIEWER_PROMPT and "예산 총액과 항목 합계" in REVIEWER_PROMPT


# ------------------------------------------------------------------ 3. 예산 정합성
def test_budget_reconciliation_flags_gap(blackboard):
    arts = [
        _artifact(blackboard, atype="business", key_metrics={"est_proto_cost_krw": 11_660_000}),
        _artifact(blackboard, atype="hw", key_metrics={"est_proto_cost_krw": 8_000_000}),
        _artifact(blackboard, atype="me", key_metrics={"est_proto_cost_krw": 4_370_000}),
        _artifact(blackboard, atype="fw", key_metrics={"est_proto_cost_krw": "2,000,000원"}),
    ]
    rec = budget_reconciliation(arts, budget_krw=15_000_000)
    assert rec and not rec["consistent"] and rec["diff_krw"] == 2_710_000 and not rec["over_budget"]
    assert "1,166만 원" in rec["message"] and "1,437만 원" in rec["message"] and "차액 271만 원" in rec["message"]
    assert "범위" in ppt_budget_instruction(rec)
    ok = budget_reconciliation(arts[:1] + [_artifact(blackboard, atype="hw", key_metrics={"est_proto_cost_krw": 11_700_000})])
    assert ok and ok["consistent"] and ok["parts_krw"] == {"hw": 11_700_000}  # hw 는 최신 버전만 사용
    assert budget_reconciliation(arts[1:]) is None  # 총액이 없으면 비교 안 함


def test_gate_notes_come_first_in_text(settings):
    from core.engine import EngineResult

    r = EngineResult("gate", "🛑 승인해 주세요", "p", "t", notes=["⚠️ *예산 정합성 점검*\n차액"])
    text = format_result(r)
    assert text.index("예산 정합성") < 40


# ------------------------------------------------------------------ 4. 슬라이드 수
async def test_ppt_slide_count_metric_matches_deck(settings):
    import json

    from agents.registry import deck_path_for

    engine = make_engine(settings)
    settings.mcp_enabled = False
    await engine.handle_event(_event("C02"))
    final = await engine.resume("C02", "approve")
    ppt = next(a for a in engine.bb.list_artifacts("C02") if a.artifact_type == "ppt")
    deck = json.loads(deck_path_for(ppt).read_text(encoding="utf-8"))
    assert ppt.summary.key_metrics["slide_count"] == len(deck["slides"])
    assert not [k for k in ppt.summary.key_metrics if "슬라이드" in k]
    assert final.kind == "completed"
    await engine.close()


async def test_seed_on_start_skips_in_mock(settings):
    engine = make_engine(settings)
    assert await engine.ensure_seed_knowledge(delay_s=0) is None
    await engine.close()


# ------------------------------------------------------------------ 외부 주소 (PUBLIC_URL)
def test_public_url_links(settings):
    from adapters.slack_app import gate_blocks
    from core.engine import EngineResult

    r = EngineResult("gate", "승인", "p", "t", gate={"kind": "ppt_approval"})
    blocks = gate_blocks(r, "https://rd-ax.ziaco.dev/")
    # 4.48.0: 첫 화면이 아니라 그 과제 화면으로 연다
    assert blocks[1]["type"] == "context" and "https://rd-ax.ziaco.dev/#p/p|" in blocks[1]["elements"][0]["text"]
    assert gate_blocks(r)[1]["type"] == "actions"
