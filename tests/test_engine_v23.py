"""AX Engine 2.3.0 (Slack 통합 기억 · 공학 온톨로지 · 팀원 개인 구독 컨텍스트 증류) 종합 테스트."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from adapters.slack_spark import team_summary
from core.engineering_graph import (
    EngineeringGraphStore,
    OntologyEntityLLM,
    OntologyPatchLLM,
    OntologyRelationLLM,
)
from core.llm_clients import MockLLMClient, current_requester, requester_scope
from core.project_memory import ProjectContextDigestLLM
from core.schemas import Actor, Artifact, IncomingEvent, PoCCharter, SummaryCard
from core.versions import ENGINE

from .conftest import make_engine


def _make_png(w: int = 16, h: int = 16) -> bytes:
    raw = b"".join(b"\x00" + b"\x10\xb9\x81\xff" * w for _ in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def test_engine_version_is_at_least_2_3_0():
    assert tuple(int(x) for x in ENGINE.split(".")[:3]) >= (2, 3, 0)


def test_engineering_ontology_2hop_impact_propagation(tmp_path: Path):
    graph = EngineeringGraphStore(tmp_path / "ont.db")
    try:
        patch = OntologyPatchLLM(
            entities=[
                OntologyEntityLLM(name="EPC2051", kind="component", discipline="hw", specs=["Vds=100V", "Rds(on)=25mOhm"]),
                OntologyEntityLLM(name="GaN Half-Bridge", kind="topology", discipline="hw", specs=["fsw=1MHz"]),
                OntologyEntityLLM(name="Class-E", kind="topology", discipline="hw"),
                OntologyEntityLLM(name="PWM 데드타임", kind="parameter", discipline="fw", specs=["<= 10ns"]),
                OntologyEntityLLM(name="방열 실리콘 패드", kind="material", discipline="me", specs=["k=3.0 W/mK"]),
            ],
            relations=[
                OntologyRelationLLM(src_name="EPC2051", rel_type="DRIVES", dst_name="GaN Half-Bridge", note="고속 스위칭 구동"),
                OntologyRelationLLM(src_name="GaN Half-Bridge", rel_type="REPLACES", dst_name="Class-E", note="기존 Class-E 대체"),
                OntologyRelationLLM(src_name="GaN Half-Bridge", rel_type="REQUIRES", dst_name="PWM 데드타임", note="관통전류 방지"),
                OntologyRelationLLM(src_name="GaN Half-Bridge", rel_type="IMPACTS", dst_name="방열 실리콘 패드", note="손실 저감으로 방열 여유 증가"),
            ],
        )
        res = graph.apply_patch("p_gan", patch, default_source="Slack 대화")
        assert res["entities"] == 5 and res["relations"] == 4

        # EPC2051 변경 질의 시 2-hop(GaN Half-Bridge → PWM 데드타임 / 방열 실리콘 패드 / Class-E) 모두 추적
        sub = graph.impact_subgraph("p_gan", "EPC2051 소자로 변경할 때 영향 분석해줘", max_hops=2)
        names = {e["name"] for e in sub["entities"]}
        assert {"EPC2051", "GaN Half-Bridge", "Class-E", "PWM 데드타임", "방열 실리콘 패드"} <= names

        md = graph.render_markdown("p_gan", "EPC2051")
        assert "EPC2051" in md and "REPLACES" in md and "PWM 데드타임" in md
    finally:
        graph.close()


async def test_project_memory_distills_with_personal_subscription_not_system_scope(settings, tmp_path: Path):
    recorded_scopes: list[tuple[str, bool, str]] = []

    class RecordingLLM(MockLLMClient):
        async def generate_structured(self, provider, model, system_prompt, user_prompt, response_schema, avoid=None):
            req = current_requester()
            recorded_scopes.append((response_schema.__name__, bool(req and req.system), req.email if req else ""))
            if response_schema is ProjectContextDigestLLM:
                return ProjectContextDigestLLM(
                    summary_markdown="팀이 기존 Class-E 대신 EPC2051 기반 GaN Half-Bridge로 전환하기로 합의함.",
                    decisions=["EPC2051 GaN Half-Bridge 채택", "목표 주파수 1.0 MHz"],
                    open_questions=["데드타임 10ns MCU 타이머 해상도 확인 필요"],
                    ontology=OntologyPatchLLM(
                        entities=[
                            OntologyEntityLLM(name="EPC2051", kind="component", discipline="hw", specs=["100V"]),
                            OntologyEntityLLM(name="Class-E", kind="topology", discipline="hw"),
                        ],
                        relations=[
                            OntologyRelationLLM(src_name="EPC2051", rel_type="REPLACES", dst_name="Class-E", note="효율 개선"),
                        ],
                    ),
                ), {"provider": "connect", "model": "gpt-subscription", "input_tokens": 0, "output_tokens": 0}
            return await super().generate_structured(provider, model, system_prompt, user_prompt, response_schema, avoid=avoid)

        async def generate_text(self, provider, model, system_prompt, user_prompt, temperature=0.3):
            req = current_requester()
            recorded_scopes.append(("generate_text", bool(req and req.system), req.email if req else ""))
            return "요약 완료", {"provider": "connect", "model": "gpt-subscription", "input_tokens": 0, "output_tokens": 0}

    settings.mock_llm = False
    settings.api_keys = {"claude": "", "openai": "test", "gemini": ""}
    engine = make_engine(settings)
    engine.llm = RecordingLLM()
    engine.memory.llm = engine.llm

    # Slack 대화 3건 누적 (일반 채널 + 스레드)
    engine.ax.save_slack_message("p_mem", "1700000001.000100", "1700000001.000100", "U_HW", "Class-E 대신 EPC2051 GaN으로 가죠")
    engine.ax.save_slack_message("p_mem", "1700000002.000100", "1700000001.000100", "U_FW", "1MHz면 PWM 데드타임 10ns 이하로 맞춰야 합니다")
    engine.ax.save_slack_message("p_mem", "1700000003.000100", "1700000001.000100", "U_ME", "발열 줄면 LSR 패드 두께 1.5mm로 가능")

    # 팀원 개인 구독 컨텍스트(requester_scope)로 증류 실행 → system=False 유지 검증!
    with requester_scope(email="eng_hw@easytem.co.kr"):
        info = await engine.memory.refresh_context("p_mem", latest_request="EPC2051 검토", force_distill=True)
        txt = await team_summary(engine, "핵심 요약", "EPC2051 논의 원문")

    assert info["distilled"] is True
    assert txt == "요약 완료"
    assert engine.memory.raw_path("p_mem").is_file()
    assert engine.memory.digest_path("p_mem").is_file()
    assert engine.memory.ontology_path("p_mem").is_file()
    assert ("ProjectContextDigestLLM", False, "eng_hw@easytem.co.kr") in recorded_scopes
    assert ("generate_text", False, "eng_hw@easytem.co.kr") in recorded_scopes


async def test_memory_and_ontology_injected_into_router_agents_and_reviewer(settings, tmp_path: Path):
    engine = make_engine(settings)
    proj = engine.bb.get_project("p_inj", "GaN RF 핸드헬드")
    engine.ax.save_slack_message("p_inj", "1700000010.000100", "1700000010.000100", "U1", "EPC2051 소자로 1.0MHz GaN 증폭기 검토합시다")
    engine.graph.upsert_entity("p_inj", "EPC2051", kind="component", discipline="hw", specs=["Vds=100V"])

    # 멀티모달 이미지 첨부 기록 확인
    img = engine.bb.inputs_dir("p_inj") / "scope_wave.png"
    img.write_bytes(_make_png())
    await engine.memory.record_multimodal_file("p_inj", img, original_name="scope_wave.png")
    assert engine.memory.multimodal_path("p_inj").is_file()

    # 1) Router 프롬프트 주입 확인
    ev = IncomingEvent(
        event_id="e_inj_1", project_id="p_inj", thread_id="t1", source="slack",
        actor=Actor(id="slack_U1", name="김연구", role="lead"), message="EPC2051 회로 설계해줘",
    )
    r_prompt = engine.router.build_prompt(proj, ev)
    assert "<project_memory>" in r_prompt and "EPC2051" in r_prompt and "scope_wave.png" in r_prompt
    assert "<engineering_ontology>" in r_prompt

    # 2) AgentRunner (hw_eng) 프롬프트 주입 확인
    a_prompt = engine.runner.build_user_prompt(proj, "EPC2051 회로 청사진", [], target_agent_id="hw_eng")
    assert "<project_memory>" in a_prompt and "<engineering_ontology>" in a_prompt

    # 3) Reviewer 프롬프트 주입 확인
    seen_review_prompt: list[str] = []

    class CaptureReviewLLM(MockLLMClient):
        async def generate_structured(self, provider, model, system_prompt, user_prompt, response_schema, avoid=None):
            seen_review_prompt.append(user_prompt)
            return await super().generate_structured(provider, model, system_prompt, user_prompt, response_schema, avoid=avoid)

    engine.reviewer.llm = CaptureReviewLLM()
    aid = engine.bb.new_artifact_id("p_inj", "hw", 1)
    art = Artifact(
        artifact_id=aid, project_id="p_inj", artifact_type="hw", version=1,
        author=Actor(id="agent_hw_eng", name="HW Eng", role="ai_agent", is_human=False),
        author_model="claude:mock", status="draft",
        summary=SummaryCard(headline="EPC2051 GaN Half-Bridge 청사진", key_findings=["1MHz 구동"]),
        content_path=str(engine.bb.artifacts_dir("p_inj") / f"{aid}.md"),
    )
    engine.bb.save_artifact(art, content="EPC2051 기반 GaN 증폭기 상세 설계 본문 " * 15)
    await engine.reviewer.review(art, PoCCharter(), require_llm=True)
    assert seen_review_prompt and "<project_memory>" in seen_review_prompt[0] and "<engineering_ontology>" in seen_review_prompt[0]
