"""코어 PR 4: 그림 우선 PPTX · 결정적 감사 · 3-Way 부분 정정 · 대외본 정화.

합성 데이터만 쓴다. 필수 시험:
- P01: 그림 누락 · Vision 예외 시 덱은 미검수(통과 금지)
- P02: 수동 편집 장은 보존하고 정정안을 별도 장으로 제시
- 측정값 1건 정정 → 그래프 · 3장만 갱신
"""
from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt

import mcp_servers.ppt_builder_server as pbs
from core.config import Settings
from core.figure_registry import FigureRegistry, file_sha256
from core.llm_clients import MockLLMClient
from core.schemas import SlideDeckSpec, SlideItem
from mcp_servers.lab_data_server import LabDataService
from mcp_servers.ppt_audit import audit_pptx, geometry_issues, grounding_issues
from mcp_servers.ppt_builder_server import PptBuilderService, overall_qa
from mcp_servers.ppt_merge import is_public_url, sanitize_external, slide_hash, verify_external

PID = "p_core4"


# ------------------------------------------------------------------ 도우미
def noise_png(path: Path, seed: int, size: tuple[int, int] = (160, 120)) -> Path:
    rnd = random.Random(seed)
    img = Image.new("RGB", size)
    img.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(size[0] * size[1])])
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def proj_dir(settings: Settings) -> Path:
    d = settings.workspace_dir / PID
    d.mkdir(parents=True, exist_ok=True)
    return d


def deck_with(slides: list[SlideItem]) -> SlideDeckSpec:
    return SlideDeckSpec(deck_title="합성 시험 덱", subtitle="코어 PR 4", slides=slides)


def base_slides(fig_id: str = "", image_path: str = "") -> list[SlideItem]:
    return [
        SlideItem(slide_no=1, layout_type="cover", action_title="합성 시제품 점검", subtitle="선행연구"),
        SlideItem(slide_no=2, layout_type="exec_summary", action_title="핵심 요약",
                  bullets=["구조 검토 완료", "시험 준비 진행", "일정 유지", "다음 단계 착수"]),
        SlideItem(slide_no=3, layout_type="visual_figure", action_title="출력 측정 그래프", figure_id=fig_id,
                  image_path=image_path, image_caption="그림 1. 합성 측정 그래프", bullets=["측정 조건 상온", "부하 고정"]),
        SlideItem(slide_no=4, layout_type="exec_summary", action_title="후속 계획",
                  bullets=["장기 시험 준비", "치구 보완", "측정 반복", "보고서 작성"]),
    ]


def slide_texts(pptx: Path) -> list[str]:
    out = []
    for s in Presentation(str(pptx)).slides:
        out.append("\n".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame))
    return out


def picture_shas(slide: Any) -> list[str]:
    return [hashlib.sha256(sh.image.blob).hexdigest() for sh in slide.shapes if sh.shape_type == 13]


class _FakeExport:
    """LibreOffice 없이도 PNG 단계를 재현한다 (장마다 서로 다른 잡음 PNG)."""

    def __init__(self):
        self.calls = 0

    def __call__(self, pptx: Path, qa_dir: Path) -> tuple[list[Path], str]:
        self.calls += 1
        n = len(Presentation(str(pptx)).slides)
        return [noise_png(qa_dir / f"s{i}.png", i) for i in range(1, n + 1)], "libreoffice"


class _VisionRaises(MockLLMClient):
    async def generate_vision(self, provider, model, system_prompt, user_prompt, images, response_schema=None):
        raise RuntimeError("vision quota")


@pytest.fixture
def svc(settings: Settings) -> PptBuilderService:
    settings.ensure_dirs()
    return PptBuilderService(settings, MockLLMClient())


# ------------------------------------------------------------------ 그림 등록부
def test_registry_idempotent_supersede_and_resolve_reasons(settings: Settings):
    settings.ensure_dirs()
    reg = FigureRegistry(settings.db_path)
    d = proj_dir(settings)
    a = noise_png(d / "reports" / "a.png", 1)
    first = reg.register(PID, a, "measurement_plot", "lab:vout", source_rev="r1", test_id="vout")
    again = reg.register(PID, a, "measurement_plot", "lab:vout", source_rev="r1", test_id="vout")
    assert first["created"] and not again["created"] and again["figure_id"] == first["figure_id"]

    b = noise_png(d / "reports" / "b.png", 2)
    second = reg.register(PID, b, "measurement_plot", "lab:vout", source_rev="r2", test_id="vout")
    assert second["superseded"] == [first["figure_id"]]
    assert reg.resolve(first["figure_id"], PID) == (None, "figure_superseded")
    assert reg.successor(first["figure_id"]) == second["figure_id"]
    assert reg.resolve(second["figure_id"], "p_other")[1] == "figure_other_project"
    assert reg.resolve("fig_none", PID)[1] == "figure_unregistered"

    noise_png(b, 3)  # 등록 후 파일이 바뀜
    assert reg.resolve(second["figure_id"], PID)[1] == "figure_hash_mismatch"
    b.unlink()
    assert reg.resolve(second["figure_id"], PID)[1] == "figure_file_missing"
    assert reg.whitelist(PID) == []


def test_overall_qa_never_passes_on_error_or_not_run():
    ok = {k: "pass" for k in pbs.QA_STAGES} | {"external_sanitized": "not_applicable"}
    assert overall_qa(ok) == "passed"
    assert overall_qa(ok | {"vision_qa": "error"}) == "unverified"
    assert overall_qa(ok | {"png_rendered": "not_run"}) == "unverified"
    assert overall_qa(ok | {"numeric_grounded": "fail", "vision_qa": "error"}) == "failed"


# ------------------------------------------------------------------ P01
async def test_P01_missing_figure_keeps_deck_unverified(svc: PptBuilderService, settings: Settings):
    reg = FigureRegistry(settings.db_path)
    png = noise_png(proj_dir(settings) / "reports" / "vout.png", 7)
    fig = reg.register(PID, png, "measurement_plot", "lab:vout", test_id="vout")
    png.unlink()  # 그림 파일 누락
    res = await svc.build_presentation(deck_with(base_slides(fig["figure_id"])).model_dump_json(), PID, "p01",
                                       enable_visual_qa=False)
    assert res["qa_passed"] is False and res["qa_status"] == "unverified"
    assert res["qa_states"]["storyboard"] == "not_run"
    assert any("figure_file_missing" in i for i in res["remaining_issues"]["3"])
    prs = Presentation(res["pptx_path"])
    assert picture_shas(prs.slides[2]) == []  # LLM 수치로 대신 그리지도 않는다
    assert "결과 그림 미확보" in slide_texts(Path(res["pptx_path"]))[2]


async def test_P01_unregistered_image_is_dropped_and_fails_storyboard(svc: PptBuilderService, settings: Settings):
    stray = noise_png(proj_dir(settings) / "figures" / "stray.png", 9)
    res = await svc.build_presentation(deck_with(base_slides(image_path=str(stray))).model_dump_json(), PID, "p01b",
                                       enable_visual_qa=False)
    assert res["qa_states"]["storyboard"] == "fail" and res["qa_status"] == "failed"
    assert picture_shas(Presentation(res["pptx_path"]).slides[2]) == []


async def test_P01_vision_exception_is_error_not_pass(settings: Settings, monkeypatch):
    settings.ensure_dirs()
    settings.ppt_visual_qa = True
    monkeypatch.setattr(pbs, "export_slides_png", _FakeExport())
    reg = FigureRegistry(settings.db_path)
    fig = reg.register(PID, noise_png(proj_dir(settings) / "reports" / "ok.png", 4), "measurement_plot", "lab:ok",
                       test_id="ok")
    spec = deck_with(base_slides(fig["figure_id"])).model_dump_json()

    res = await PptBuilderService(settings, _VisionRaises()).build_presentation(spec, PID, "p01v")
    assert res["qa_states"]["vision_qa"] == "error"
    assert res["qa_passed"] is False and res["qa_status"] == "unverified"
    assert all(any(i.startswith("vision_error") for i in v) for v in res["remaining_issues"].values())

    # 대조군: Vision 이 정상이면 같은 덱이 통과한다 (모든 단계가 실제로 통과 가능함을 확인)
    ok = await PptBuilderService(settings, MockLLMClient()).build_presentation(spec, PID, "p01ok")
    assert ok["qa_states"]["vision_qa"] == "pass" and ok["qa_status"] == "passed", ok["remaining_issues"]
    assert ok["figure_bindings"] == {"3": [fig["figure_id"]]} and ok["deck_id"]


# ------------------------------------------------------------------ P02
async def test_P02_manual_edit_is_preserved_and_correction_inserted(svc: PptBuilderService, settings: Settings):
    reg = FigureRegistry(settings.db_path)
    fig = reg.register(PID, noise_png(proj_dir(settings) / "reports" / "g.png", 5), "measurement_plot", "lab:g",
                       test_id="g")
    deck = deck_with(base_slides(fig["figure_id"]))
    res = await svc.build_presentation(deck.model_dump_json(), PID, "p02", enable_visual_qa=False)
    base = Path(res["pptx_path"])

    # 팀장이 2번 장을 직접 고쳐 다른 이름으로 저장
    prs = Presentation(str(base))
    for sh in prs.slides[1].shapes:
        if sh.has_text_frame and "구조 검토 완료" in sh.text_frame.text:
            sh.text_frame.paragraphs[0].runs[0].text = "팀장 수정: 구조 검토 2차 완료"
            break
    else:
        pytest.fail("수정할 글자를 찾지 못함")
    edited = base.with_name("p02_lead_edit.pptx")
    prs.save(str(edited))
    edited_sha = file_sha256(edited)
    before = [slide_hash(s) for s in Presentation(str(edited)).slides]

    deck.slides[1].bullets[1] = "시험 준비 완료"
    deck.slides[3].bullets[0] = "장기 시험 착수"
    out = await svc.update_presentation_slides(PID, deck.model_dump_json(), [2, 4], base_pptx_path=str(edited),
                                               enable_visual_qa=False)
    assert out["replaced"] == [4] and out["inserted"] == ["2b"]
    assert file_sha256(edited) == edited_sha  # 기준본을 덮어쓰지 않는다
    new = Presentation(out["pptx_path"])
    texts = slide_texts(Path(out["pptx_path"]))
    assert len(new.slides) == 5
    assert "팀장 수정: 구조 검토 2차 완료" in texts[1]  # 수동 편집 보존
    assert "[2b AX 정정안]" in texts[2] and "시험 준비 완료" in texts[2]
    assert "장기 시험 착수" in texts[4]
    after = [slide_hash(s) for s in new.slides]
    assert after[0] == before[0] and after[1] == before[1] and after[3] == before[2]  # 표지 · 2번 · 3번 그대로
    assert out["diffs"]["2b"] and Path(out["diff_report_path"]).is_file()
    assert out["parent_deck_id"] == res["deck_id"]

    # 갱신본을 기준으로 다시 정정해도 보존 장(2번)은 여전히 수동 편집으로 판별된다
    again = await svc.update_presentation_slides(PID, deck.model_dump_json(), [2], enable_visual_qa=False)
    assert again["inserted"] == ["2b"] and again["replaced"] == []
    assert len(Presentation(again["pptx_path"]).slides) == 5  # 손대지 않은 이전 정정안 장은 새 정정안으로 교체


# ------------------------------------------------------------------ 측정값 1건 정정 → 그래프 · 3장만 갱신
def _write_csv(path: Path, peak: float) -> Path:
    rows = ["time_s,vout_V"] + [f"{i * 0.1:.1f},{(peak if i == 5 else 5.0):.2f}" for i in range(20)]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


async def test_measurement_correction_refreshes_only_graph_slide(svc: PptBuilderService, settings: Settings):
    lab = LabDataService(settings)
    d = proj_dir(settings)
    spec = {"vout_V": {"max": 5.5}}  # PR 1 엄격 채널 매핑: 열 이름과 정확히 일치
    r1 = lab.generate_test_report_from_csv(PID, str(_write_csv(d / "vout.csv", 5.30)), "출력 전압", spec,
                                           register=False)
    fig1 = r1["figure_id"]
    deck = deck_with(base_slides(fig1))
    deck.slides[2].bullets = ["판정 PASS", "최대 5.30 V"]
    res = await svc.build_presentation(deck.model_dump_json(), PID, "corr", enable_visual_qa=False)
    assert res["qa_states"]["numeric_grounded"] == "pass", res["remaining_issues"]
    base_prs = Presentation(res["pptx_path"])
    before = [slide_hash(s) for s in base_prs.slides]
    old_pic = picture_shas(base_prs.slides[2])

    # 원본 CSV 의 측정값 1건 정정 → 그림 새 판
    r2 = lab.generate_test_report_from_csv(PID, str(_write_csv(d / "vout.csv", 5.40)), "출력 전압", spec,
                                           register=False)
    assert r2["figure_id"] != fig1 and r2["superseded_figures"] == [fig1]
    stale = FigureRegistry(settings.db_path).stale_slides(res["deck_id"])
    assert stale == {"3": {fig1: r2["figure_id"]}}

    out = await svc.refresh_presentation_figures(PID, enable_visual_qa=False)
    assert out["updated"] and out["replaced"] == [3] and out["inserted"] == []
    new = Presentation(out["pptx_path"])
    after = [slide_hash(s) for s in new.slides]
    assert [i for i, (a, b) in enumerate(zip(before, after)) if a != b] == [2]  # 3번 장만 바뀜
    assert picture_shas(new.slides[2]) == [FigureRegistry(settings.db_path).get(r2["figure_id"])["sha256"]]
    assert picture_shas(new.slides[2]) != old_pic
    # 장에 남은 이전 수치(5.30 V)는 새 측정값과 맞지 않으므로 감사가 잡는다 (조용히 통과시키지 않음)
    assert out["qa_states"]["numeric_grounded"] == "fail"
    assert FigureRegistry(settings.db_path).stale_slides(out["deck_id"]) == {}


# ------------------------------------------------------------------ 결정적 감사
def test_geometry_overlap_detected(tmp_path: Path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    a = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1))
    a.text_frame.text = "가"
    b = slide.shapes.add_textbox(Inches(2), Inches(1.5), Inches(3), Inches(1))
    b.text_frame.text = "나"
    c = slide.shapes.add_textbox(Inches(1), Inches(4), Inches(3), Inches(1))
    c.text_frame.text = "다"
    issues = geometry_issues(slide, prs.slide_width, prs.slide_height)
    assert len([i for i in issues if i.startswith("overlap:")]) == 1
    d = slide.shapes.add_textbox(prs.slide_width - Inches(1), Inches(6), Inches(3), Inches(1))
    d.text_frame.text = "라"
    assert any(i.startswith("off_slide") for i in geometry_issues(slide, prs.slide_width, prs.slide_height))


def test_text_overflow_measured(tmp_path: Path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(0.5))
    tb.text_frame.word_wrap = True
    p = tb.text_frame.paragraphs[0]
    p.text = "넘치는 긴 문장 " * 30
    p.runs[0].font.size = Pt(18)
    out = tmp_path / "ovf.pptx"
    prs.save(str(out))
    audit = audit_pptx(out)
    assert audit["overflow"] and audit["text_metric"]


def test_numeric_grounding_rules():
    m = {"verdict": "PASS", "values": [{"metric": "vout", "unit": "V", "stats": {"max": 5.3, "mean": 5.01},
                                        "limits": [5.5]}]}
    assert grounding_issues("판정 PASS · 최대 5.30 V · 기준 5.5 V", [m]) == []
    assert grounding_issues("최대 5300 mV", [m]) == []  # 단위 환산
    assert any(i.startswith("number_mismatch") for i in grounding_issues("최대 5.80 V", [m]))
    assert any(i.startswith("unbound_pass_claim") for i in grounding_issues("시험 합격", []))
    fail = {**m, "verdict": "FAIL"}
    assert any(i.startswith("verdict_mismatch") for i in grounding_issues("판정 PASS", [fail]))
    assert grounding_issues("판정 불합격", [fail]) == []


# ------------------------------------------------------------------ 대외 공유본 정화
def test_external_sanitizer_strips_private_parts(tmp_path: Path):
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    tb = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    run = tb.text_frame.paragraphs[0].add_run()
    run.text = "사내 위키"
    run.hyperlink.address = "http://10.0.0.5/wiki"
    tb2 = slide.shapes.add_textbox(Inches(1), Inches(3), Inches(4), Inches(1))
    run2 = tb2.text_frame.paragraphs[0].add_run()
    run2.text = "공개 자료"
    run2.hyperlink.address = "https://example.org/spec"
    pic_internal = noise_png(tmp_path / "internal.png", 11)
    pic_public = noise_png(tmp_path / "public.png", 12)
    slide.shapes.add_picture(str(pic_internal), Inches(6), Inches(1), Inches(2))
    slide.shapes.add_picture(str(pic_public), Inches(6), Inches(4), Inches(2))
    slide.notes_slide.notes_text_frame.text = "내부 발표 메모"
    hidden = prs.slides.add_slide(prs.slide_layouts[6])
    hidden._element.set("show", "0")
    prs.core_properties.author = "합성 작성자"
    src = tmp_path / "src.pptx"
    prs.save(str(src))

    allowed = {file_sha256(pic_public)}
    out = tmp_path / "ext.pptx"
    rep = sanitize_external(src, out, lambda sha: sha in allowed)
    assert rep["violations"] == [] and verify_external(out, lambda sha: sha in allowed) == []
    assert rep["removed"]["hidden_slides"] == 1 and rep["removed"]["notes"] == 1
    assert rep["removed"]["pictures"] == 1 and rep["removed"]["links"] == 1
    clean = Presentation(str(out))
    assert len(clean.slides) == 1 and not clean.slides[0].has_notes_slide
    assert picture_shas(clean.slides[0]) == list(allowed)
    assert clean.core_properties.author == ""
    assert verify_external(src, lambda sha: sha in allowed)  # 원본은 위반으로 잡힌다
    assert is_public_url("https://example.org/a") and not is_public_url("http://192.168.0.2/x")


async def test_external_build_only_allows_external_ok_figures(svc: PptBuilderService, settings: Settings):
    reg = FigureRegistry(settings.db_path)
    fig = reg.register(PID, noise_png(proj_dir(settings) / "reports" / "int.png", 21), "measurement_plot", "lab:int",
                       test_id="int")
    res = await svc.build_presentation(deck_with(base_slides(fig["figure_id"])).model_dump_json(), PID, "ext",
                                       enable_visual_qa=False, visibility="external")
    assert res["qa_states"]["external_sanitized"] == "pass"
    ext = Presentation(res["external_pptx_path"])
    assert picture_shas(ext.slides[2]) == []  # 사내 전용 그림은 대외본에서 제거
    assert picture_shas(Presentation(res["pptx_path"]).slides[2])  # 내부본에는 유지

    reg.set_disclosure(fig["figure_id"], "external_ok")
    res2 = await svc.build_presentation(deck_with(base_slides(fig["figure_id"])).model_dump_json(), PID, "ext2",
                                        enable_visual_qa=False, visibility="external")
    assert picture_shas(Presentation(res2["external_pptx_path"]).slides[2]) == [reg.get(fig["figure_id"])["sha256"]]


# ------------------------------------------------------------------ 엔진 연동: 부분 정정 경로 · 작업 GPS · 상태 라벨
async def test_engine_revise_uses_partial_update(settings: Settings, monkeypatch):
    from core.schemas import IncomingEvent
    from tests.conftest import make_engine
    import core.engine as eng_mod

    settings.ppt_visual_qa = False
    engine = make_engine(settings)
    await engine.handle_event(IncomingEvent(
        event_id="ev_c4_1", project_id="p_c4e", thread_id="t", source="cli",
        actor={"id": "lead_1", "name": "팀장", "role": "lead"}, message="합성 시제품 제안서 작성해줘"))
    await engine.resume("p_c4e", "approve")
    first = FigureRegistry(settings.db_path).latest_deck("p_c4e")
    assert first is not None and first["qa"]["status"] in ("passed", "failed", "unverified")

    monkeypatch.setattr(eng_mod, "changed_slide_numbers", lambda before, after: [2])
    res = await engine.revise_ppt_slide("p_c4e", "t", "2번 장 문구 정리", slide_no=2)
    assert res.kind == "completed", res.text
    joined = "\n".join(res.notes)
    assert "PPT 부분 갱신 완료" in joined and ("교체: #2" in joined or "정정안: 2b" in joined)
    assert "QA 미검수" in joined or "QA 통과" in joined or "QA 미통과" in joined
    latest = FigureRegistry(settings.db_path).latest_deck("p_c4e")
    assert latest["parent_deck"] == first["deck_id"]
    assert engine._ppt_partial == {}
