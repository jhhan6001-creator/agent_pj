"""v0.3: 외부 리서치 MCP, 계산·WBS 엑셀 MCP, 사내 KB 일괄 적재, Stage 2 / 트레이드오프, 크레딧 부족 대체."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import openai
import httpx2
import pytest

from adapters.slack_app import SlackAdapter, modal_value, stage_blocks, stage_modal
from core.config import Settings
from core.engine import STAGE2, TRADEOFF, Engine
from core.llm_clients import LLMClient, MockLLMClient, is_quota_or_auth_error, is_transient_error
from core.mcp_client import MCPGateway
from core.safe_calc import safe_calculate
from core.schemas import (
    Actor, AgentOutputLLM, IncomingEvent, NamedValue, PoCCharter, PrototypeWBS, SummaryCardLLM, WBSTask,
)
from mcp_servers.compute_excel_server import build_wbs_workbook
from mcp_servers.web_search_server import WebSearchService, parse_pubmed_xml, patent_number

from .conftest import make_engine

PUBMED_XML = """<?xml version="1.0"?>
<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>38000001</PMID><Article>
<Journal><Title>Lasers Surg Med</Title><JournalIssue><PubDate><Year>2023</Year></PubDate></JournalIssue></Journal>
<ArticleTitle>Monopolar <i>radiofrequency</i> skin tightening</ArticleTitle>
<Abstract><AbstractText Label="BACKGROUND">RF heats dermis.</AbstractText><AbstractText Label="RESULTS">Laxity improved.</AbstractText></Abstract>
<AuthorList><Author><LastName>Kim</LastName><Initials>J</Initials></Author><Author><LastName>Lee</LastName><Initials>S</Initials></Author>
<Author><LastName>Park</LastName><Initials>H</Initials></Author><Author><LastName>Choi</LastName><Initials>Y</Initials></Author></AuthorList>
</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""


def _wbs(budget: int = 10_000_000) -> PrototypeWBS:
    return PrototypeWBS(project_name="RF PoC", total_weeks=8, total_budget_krw=budget, tasks=[
        WBSTask(task_id="T1.1", phase="Benchtop_PoC", discipline="HW", task_name="RF 앰프", deliverable="파형",
                start_week=1, duration_weeks=3, est_cost_krw=3_000_000),
        WBSTask(task_id="T1.2", phase="Benchtop_PoC", discipline="FW", task_name="튜닝 FW", deliverable="FW v0.1",
                start_week=2, duration_weeks=2, est_cost_krw=500_000, dependency="T1.1"),
        WBSTask(task_id="T2.1", phase="Working_Mockup", discipline="ME", task_name="SLA 목업", deliverable="목업",
                start_week=4, duration_weeks=3, est_cost_krw=4_000_000, dependency="T1.1"),
        WBSTask(task_id="T3.1", phase="Validation_Demo", discipline="Planner", task_name="시연", deliverable="영상",
                start_week=8, duration_weeks=1, est_cost_krw=0, dependency="T2.1"),
    ])


# ------------------------------------------------------------------ 계산기
def test_safe_calc_basic_and_script():
    assert safe_calculate("(a + b) * 1.1", {"a": 100, "b": 200})["result"] == pytest.approx(330)
    r = safe_calculate("wh = mah * 3.7 / 1000\nresult = wh / w", {"mah": 2000, "w": 4})
    assert r["ok"] and r["result"] == pytest.approx(1.85)
    assert safe_calculate("math.sqrt(16) + statistics.mean([1, 2, 3])")["result"] == pytest.approx(6)


@pytest.mark.parametrize("bad", ["__import__('os')", "open('x')", "().__class__", "9 ** 99999", "[1] * 10**9",
                                 "while True: pass"])
def test_safe_calc_blocks_dangerous(bad: str):
    assert not safe_calculate(bad)["ok"]


# ------------------------------------------------------------------ WBS 엑셀
def test_wbs_workbook(tmp_path: Path):
    from openpyxl import load_workbook

    out = tmp_path / "wbs.xlsx"
    charter = PoCCharter(proto_budget_krw=5_000_000, success_kpis={"표면 온도": "42±1℃"})
    res = build_wbs_workbook(_wbs(), out, charter)
    assert res["task_count"] == 4 and res["weeks"] == 8
    assert res["total_cost_krw"] == 7_500_000 and res["over_budget"] is True  # 헌장 예산 500만원 초과
    wb = load_workbook(out)
    assert wb.sheetnames == ["WBS_간트차트", "예산_및_KPI요약"]
    ws = wb["WBS_간트차트"]
    assert ws["A4"].value == "ID" and ws["H4"].value == "W1"
    assert ws["F9"].value == "=SUM(F5:F8)"
    assert ws["H5"].fill.fgColor.rgb.endswith("BFDBFE")          # HW 1주차 파랑
    assert ws["K5"].fill.fill_type in (None, "none")              # HW 4주차는 비어 있음
    summary = wb["예산_및_KPI요약"]
    texts = [c.value for row in summary.iter_rows() for c in row if c.value]
    assert "표면 온도" in texts and any(str(t).startswith("=SUMIF(") for t in texts)


# ------------------------------------------------------------------ 외부 리서치
def test_parse_pubmed_and_patent_number():
    papers = parse_pubmed_xml(PUBMED_XML)
    assert papers[0]["pmid"] == "38000001"
    assert papers[0]["title"] == "Monopolar radiofrequency skin tightening"
    assert "BACKGROUND: RF heats dermis." in papers[0]["abstract"]
    assert papers[0]["authors"].endswith("et al.") and papers[0]["year"] == "2023"
    assert papers[0]["url"] == "https://pubmed.ncbi.nlm.nih.gov/38000001/"
    assert patent_number("https://patents.google.com/patent/US10123456B2/en") == "US10123456B2"
    assert patent_number("https://patents.justia.com/x", "KR 1020200012345 skin device") == "KR1020200012345"


async def test_pubmed_search_with_mock_http(settings: Settings, monkeypatch):
    settings.mock_llm = False
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        if "esearch" in req.url.path:
            return httpx.Response(200, json={"esearchresult": {"idlist": ["38000001"]}})
        return httpx.Response(200, text=PUBMED_XML)

    svc = WebSearchService(settings, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    papers = await svc.search_pubmed_papers("radiofrequency skin", 3)
    assert papers[0]["pmid"] == "38000001"
    assert "tool=rd-ax-core" in seen[0] and "efetch" in seen[1]
    assert await svc.search_web_market("x") == [] and await svc.search_patents("x") == []  # Tavily 키 없음
    await svc.close()


async def test_gateway_inprocess_web_and_compute(settings: Settings):
    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    try:
        assert (await gw.search_pubmed_papers("rf"))[0]["pmid"]
        assert (await gw.search_patents("rf"))[0]["patent_number"] == "US1234567B2"
        calc = await gw.run_engineering_calc("x * 2", {"x": 21})
        assert calc["ok"] and calc["result"] == 42
        res = await gw.generate_wbs_excel(_wbs().model_dump_json(), "p1", "t.xlsx")
        assert Path(res["xlsx_path"]).exists()
    finally:
        await gw.close()


# ------------------------------------------------------------------ 사내 KB 일괄 적재
def test_ingest_company_kb_dry_run_and_manifest(settings: Settings, capsys, monkeypatch):
    from scripts import ingest_company_kb as kb

    settings.ensure_dirs()
    monkeypatch.setattr(kb, "load_settings", lambda env=None, mock=None: settings)
    assert kb.main(["--dry-run"]) == 0  # 폴더 자동 생성
    company, domain = kb.kb_dirs(settings)
    assert (domain / "regulatory").is_dir()
    (company / "과거과제.md").write_text("# 과거 RF 과제\n42℃ 5분 유지 결과 " * 20, encoding="utf-8")
    (domain / "hw" / "datasheet.txt").write_text("RF amp datasheet " * 30, encoding="utf-8")
    (domain / "hw" / "ignore.docx").write_bytes(b"x")

    assert kb.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "[신규] _company_kb/과거과제.md" in out and "domain=hw" in out and "ignore.docx" not in out
    assert not kb.manifest_path(settings).exists()

    assert kb.main(["--mock"]) == 0
    manifest = json.loads(kb.manifest_path(settings).read_text(encoding="utf-8"))
    assert manifest["_domain_kb/hw/datasheet.txt"]["domain"] == "hw"
    assert manifest["_company_kb/과거과제.md"]["tier"] == "company"

    assert kb.main(["--dry-run"]) == 0
    assert "적재 예정 0개" in capsys.readouterr().out          # 해시가 같으면 건너뜀
    (domain / "hw" / "datasheet.txt").write_text("changed " * 30, encoding="utf-8")
    files = kb.classify(kb.scan(settings), kb.load_manifest(settings))
    assert {f.key: f.status for f in files}["_domain_kb/hw/datasheet.txt"] == "changed"
    assert all(f.status != "unchanged" for f in kb.classify(kb.scan(settings), kb.load_manifest(settings), force=True))


async def test_company_kb_is_searchable_from_projects(settings: Settings):
    from mcp_servers.rag_server import RagService
    from scripts import ingest_company_kb as kb

    settings.ensure_dirs()
    kb.ensure_kb_dirs(settings)
    company, _ = kb.kb_dirs(settings)
    (company / "rf_history.md").write_text("RF 리프팅 과거 과제: 진피 온도 42도 유지 " * 10, encoding="utf-8")
    svc = RagService(settings, MockLLMClient())
    try:
        counts = await kb.ingest(settings, kb.classify(kb.scan(settings), {}), {}, service=svc, echo=lambda *_: None)
        assert counts["ingested"] == 1
        hits = await svc.search_knowledge("RF 리프팅 진피 온도", "any_project", tiers=["company"])
        assert hits and hits[0]["source_file"] == "rf_history.md"
    finally:
        svc.close()


# ------------------------------------------------------------------ 에이전트 연동
async def test_researcher_gets_web_block_and_calc_section(settings: Settings):
    engine = make_engine(settings)
    try:
        res = await engine.handle_event(IncomingEvent(
            event_id="e1", project_id="p1", thread_id="t1", source="cli",
            actor=Actor(id="u", name="팀장", role="lead"), message="RF PoC 제안서 만들어줘"))
        assert res.kind == "gate"
        prompts = [c for c in engine.llm.calls if c.get("schema") == "SearchQueriesLLM"]
        assert len(prompts) == 1  # strategist (v0.7: researcher 는 Lead Researcher 의 ResearchPlanLLM 사용)
        assert [c for c in engine.llm.calls if c.get("schema") == "ResearchPlanLLM"]
        by_type = {a.artifact_type: a for a in res.artifacts}
        hw = Path(by_type["hw"].content_path).read_text(encoding="utf-8")
        assert "## 계산 검증 (Python)" in hw and "1,199,000" in hw
        assert by_type["hw"].summary.key_metrics["est_proto_cost_krw"] == 1_199_000
    finally:
        await engine.close()


async def test_web_block_in_prompt(settings: Settings):
    engine = make_engine(settings)
    try:
        project = engine.bb.get_project("p1")
        web = await engine.runner.fetch_web("researcher", project, "RF 조사")
        block = engine.runner.web_block(web)
        assert "PMID" in block and "https://patents.google.com/patent/US1234567B2/en" in block
        assert await engine.runner.fetch_web("hw_eng", project, "x") == {}
        settings.web_research = False
        assert await engine.runner.fetch_web("strategist", project, "y") == {}
    finally:
        await engine.close()


# ------------------------------------------------------------------ Stage 2 / 트레이드오프
async def test_stage2_updates_charter_and_makes_xlsx(settings: Settings):
    from openpyxl import load_workbook

    engine = make_engine(settings)
    try:
        res = await engine.start_stage2("p1", "t1", "예산 500만 원 이내로 줄이고 6주 내 시연")
        assert res.kind == "completed", res.message
        project = engine.bb.get_project("p1")
        assert project.phase == "proto_plan"
        assert project.charter.proto_budget_krw == 5_000_000 and project.charter.target_demo_weeks == 6
        # Engine 2.4: 실험 셋팅 워크북(.xlsx)도 함께 나오므로 WBS 파일을 이름으로 고른다
        xlsx = [f for f in res.files if f.endswith(".xlsx") and "_proto_wbs_" in Path(f).name]
        md = [f for f in res.files if f.endswith(".md")]
        assert xlsx and md and Path(xlsx[0]).exists()
        assert "HW Eng" in Path(md[0]).read_text(encoding="utf-8")
        wb = load_workbook(xlsx[0])
        assert wb["WBS_간트차트"]["A5"].value == "T1.1"
        assert res.next_actions == [TRADEOFF]
    finally:
        await engine.close()


async def test_stage2_without_mcp_still_makes_xlsx(settings: Settings):
    settings.mcp_enabled = False
    engine = make_engine(settings)
    res = await engine.start_stage2("p1", "t1", "없음")
    assert any(f.endswith(".xlsx") and Path(f).exists() for f in res.files)


async def test_tradeoff_and_thread_input_gate(settings: Settings):
    engine = make_engine(settings)
    try:
        info = engine.request_stage_input("p1", "t1", TRADEOFF)
        assert info.kind == "info" and engine.bb.get_project("p1").pending_human_gate["kind"] == "stage_input"
        res = await engine.handle_event(IncomingEvent(
            event_id="e2", project_id="p1", thread_id="t1", source="slack",
            actor=Actor(id="u", name="팀장", role="lead"), message="배터리 1200mAh 로 축소"))
        assert res.kind == "completed" and res.plan.playbook_id == "pb_spec_tradeoff"
        assert {a.artifact_type for a in res.artifacts} == {"hw", "fw", "me", "business"}
        assert any("tradeoff" in f for f in res.files)
        assert res.next_actions == [STAGE2, TRADEOFF]
        assert engine.bb.get_project("p1").pending_human_gate is None
    finally:
        await engine.close()


async def test_full_flow_ppt_then_stage_buttons(settings: Settings):
    engine = make_engine(settings)
    try:
        gate = await engine.handle_event(IncomingEvent(
            event_id="e3", project_id="p1", thread_id="t1", source="cli",
            actor=Actor(id="u", name="팀장", role="lead"), message="RF PoC 제안서 만들어줘"))
        done = await engine.resume("p1", "approve")
        assert any(f.endswith(".pptx") for f in done.files)
        assert done.next_actions == [STAGE2, TRADEOFF]
        assert gate.kind == "gate"
    finally:
        await engine.close()


# ------------------------------------------------------------------ Slack
class _FakeClient:
    def __init__(self, modal_ok: bool = True):
        self.posts: list[dict[str, Any]] = []
        self.uploads: list[dict[str, Any]] = []
        self.views: list[dict[str, Any]] = []
        self.modal_ok = modal_ok

    async def chat_postMessage(self, **kw):
        self.posts.append(kw)
        return {"ts": f"1.{len(self.posts)}"}

    async def chat_update(self, **kw):
        return {"ok": True}

    async def files_upload_v2(self, **kw):
        self.uploads.append(kw)

    async def views_open(self, **kw):
        if not self.modal_ok:
            raise RuntimeError("no modal")
        self.views.append(kw)


def test_stage_blocks_and_modal():
    from core.engine import EngineResult

    res = EngineResult("completed", "ok", "C1", "t1", next_actions=[STAGE2, TRADEOFF])
    blocks = stage_blocks(res)
    ids = [e["action_id"] for e in blocks[1]["elements"]]
    assert ids == ["start_stage2", "start_tradeoff"]
    assert blocks[1]["elements"][0]["text"]["text"].startswith("🚀 결과 PPT 승인 완료")
    modal = stage_modal(STAGE2, {"project_id": "C1"})
    assert modal["callback_id"] == "stage2_modal" and json.loads(modal["private_metadata"])["project_id"] == "C1"
    view = {"state": {"values": {"feedback": {"value": {"value": " 6주 "}}}}}
    assert modal_value(view, "feedback") == "6주" and modal_value({}, "feedback") == ""


async def test_slack_stage2_modal_flow(settings: Settings):
    settings.slack_bot_token, settings.slack_app_token = "xoxb-test", "xapp-test"
    adapter = SlackAdapter(settings, engine=make_engine(settings))
    try:
        client = _FakeClient()
        value = json.dumps({"project_id": "C1", "thread_id": "t1"})
        acks: list[Any] = []

        async def ack(**kw):
            acks.append(kw)

        await adapter._stage_action(STAGE2, ack, {"actions": [{"value": value}], "trigger_id": "trg",
                                                  "channel": {"id": "C1"}}, client)
        view = client.views[0]["view"]
        assert view["callback_id"] == "stage2_modal"
        view["state"] = {"values": {"feedback": {"value": {"value": "예산 500만 원, 6주 내 시연"}}}}
        await adapter._stage_submit(STAGE2, ack, {"view": view, "user": {"id": "U1"}}, client)
        names = [u["filename"] for u in client.uploads]
        assert any(n.endswith(".xlsx") for n in names) and any(n.endswith(".md") for n in names)
        assert any(u["title"] == "프로토타입 WBS 간트차트" for u in client.uploads)
        last = client.posts[-1]
        assert last["blocks"][1]["elements"][0]["action_id"] == "start_tradeoff"

        # 트레이드오프는 빈 입력이면 모달 오류
        acks.clear()
        tview = stage_modal(TRADEOFF, {"project_id": "C1", "thread_id": "t1", "channel": "C1"})
        tview["state"] = {"values": {"change": {"value": {"value": ""}}}}
        await adapter._stage_submit(TRADEOFF, ack, {"view": tview, "user": {"id": "U1"}}, client)
        assert acks[0]["response_action"] == "errors"
    finally:
        await adapter.engine.close()


async def test_slack_modal_failure_falls_back_to_thread_input(settings: Settings):
    settings.slack_bot_token, settings.slack_app_token = "xoxb-test", "xapp-test"
    adapter = SlackAdapter(settings, engine=make_engine(settings))
    try:
        client = _FakeClient(modal_ok=False)

        async def ack(**kw):
            pass

        value = json.dumps({"project_id": "C1", "thread_id": "t1"})
        await adapter._stage_action(TRADEOFF, ack, {"actions": [{"value": value}], "trigger_id": "trg",
                                                    "channel": {"id": "C1"}}, client)
        assert "입력해 주세요" in client.posts[-1]["text"]
        assert adapter.engine.bb.get_project("C1").pending_human_gate["stage"] == TRADEOFF
    finally:
        await adapter.engine.close()


# ------------------------------------------------------------------ 크레딧 부족 → 즉시 대체
def _quota_error() -> Exception:
    resp = httpx2.Response(429, request=httpx2.Request("POST", "https://api.openai.com/v1/responses"))
    return openai.RateLimitError(
        "You exceeded your current quota, please check your plan and billing details.", response=resp,
        body={"error": {"code": "insufficient_quota", "type": "insufficient_quota"}})


def _out() -> AgentOutputLLM:
    return AgentOutputLLM(report_markdown="# r\n" + "내용 " * 60,
                          summary=SummaryCardLLM(headline="h", key_findings=["a"], key_metrics=[NamedValue(name="x", value="1")]))


class _QuotaClient(LLMClient):
    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.calls: list[str] = []

    async def _structured_once(self, provider, model, system_prompt, user_prompt, response_schema):
        self.calls.append(provider)
        if provider == "openai":
            raise _quota_error()
        return _out(), {"provider": provider, "model": model, "input_tokens": 1, "output_tokens": 1}


def _keys() -> Settings:
    return Settings(api_keys={"claude": "k", "gemini": "k", "openai": "k"}, llm_retry_base_s=0.0, llm_max_retries=3)


def test_quota_detection():
    assert is_quota_or_auth_error(_quota_error())
    assert is_transient_error(_quota_error())  # 429 이지만 재시도 대신 즉시 대체
    from google.genai import errors as genai_errors
    rpm = genai_errors.ClientError(429, {"error": {"code": 429, "message": "You exceeded your current quota"}})
    assert not is_quota_or_auth_error(rpm, "gemini")  # Gemini 분당 한도는 재시도 대상


async def test_openai_quota_falls_back_immediately_and_is_skipped_next_time():
    client = _QuotaClient(_keys())
    _, usage = await client.generate_structured("openai", "gpt-5.5", "s", "u", AgentOutputLLM)
    assert client.calls == ["openai", "claude"]          # 재시도 없이 바로 Claude
    assert usage["fallback_from"] == "openai:gpt-5.5"
    assert not client.is_healthy("openai")
    client.calls.clear()
    _, usage = await client.generate_structured("openai", "gpt-5.5", "s", "u", AgentOutputLLM)
    assert client.calls == ["claude"]                    # 이후 호출은 OpenAI 를 건너뜀
    assert usage["provider"] == "claude"


async def test_reviewer_avoids_author_when_openai_has_no_credit():
    client = _QuotaClient(_keys())
    _, usage = await client.generate_structured("openai", "gpt-5.5", "s", "u", AgentOutputLLM, avoid="claude")
    assert usage["provider"] == "gemini"                 # 작성자(claude)와 다른 제공사로 교차 리뷰
    from core.blackboard import Blackboard
    from core.reviewer import Reviewer
    rv = Reviewer(_keys(), client, Blackboard.__new__(Blackboard))
    assert rv.reviewer_provider("claude") == "gemini"     # OpenAI 제외 중이면 Gemini 가 리뷰
