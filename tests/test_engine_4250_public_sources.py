"""Engine 4.25.0 (ADR 082): 키 없는 공개 자료 검색과 근거 · 공휴일 · 부품 저장 오류 수정. 응답은 모두 합성 자료다."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from agents.researcher import sub_literature, sub_market_need, sub_patent_reg, sub_tech_part, sub_verifier
from agents.researcher.common import SubContext, fda_sources, merge_sources, pubmed_sources, web_sources
from core import public_sources as ps
from core.config import Settings
from core.llm_clients import MockLLMClient
from core.mcp_client import MCPError, MCPGateway
from core.parts_lookup import PartsLookup
from core.schemas_v07 import ClaimLLM, ResearchPlanLLM
from mcp_servers.web_search_server import WebSearchService, _pubmed_term, parse_pubmed_xml

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ 합성 응답
def _work(doi: str, title: str, *, abstract: str = "", **kw) -> dict:
    return {"DOI": doi, "title": [title], "type": "journal-article", "container-title": ["Synthetic Trans"],
            "issued": {"date-parts": [[2025, 1]]}, "author": [{"family": "Kim", "given": "A"}], "abstract": abstract, **kw}


CROSSREF_ITEMS = [
    _work("10.1000/GAN.1", "GaN class-E amplifier at 13.56 MHz", abstract="<jats:p>GaN amplifier efficiency 92 %</jats:p>"),
    _work("10.1000/bare.2", "GaN amplifier efficiency measurement"),
    _work("10.1000/bad.3", "RETRACTED: GaN amplifier efficiency record", abstract="<p>GaN amplifier efficiency 99 %</p>",
          **{"updated-by": [{"type": "retraction", "DOI": "10.1000/notice.3"}]}),
    _work("10.1000/notice.3", "Notice about GaN amplifier efficiency", **{"update-to": [{"type": "retraction", "DOI": "10.1000/bad.3"}]}),
    _work("10.1000/soup.4", "History of soup", abstract="<p>Nothing relevant</p>"),
]


def _epmc(title: str, **kw) -> dict:
    return {"source": "MED", "title": title, "pubYear": "2024", "abstractText": "GaN amplifier efficiency <b>90 %</b>",
            "authorString": "Lee B, Park C, Choi D, Jung E.", "pubTypeList": {"pubType": ["Journal Article"]},
            "journalInfo": {"journal": {"title": "Synthetic J"}}, "isOpenAccess": "Y", "citedByCount": 3, **kw}


EPMC_ITEMS = [
    _epmc("GaN class-E amplifier at 13.56 MHz.", doi="10.1000/gan.1", pmid="1"),               # Crossref 와 같은 논문
    _epmc("GaN amplifier efficiency preprint", doi="10.21203/rs.1", source="PPR"),
    _epmc("GaN amplifier efficiency late retraction", doi="10.1000/late.5", pmid="5"),           # Crossref 만 철회를 안다
    _epmc("GaN amplifier efficiency withdrawn", doi="10.1000/bad.6", pmid="6",
          pubTypeList={"pubType": ["Journal Article", "Retracted Publication"]}),
]

ARXIV_XML = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/2501.00001v2</id><title>GaN amplifier
 efficiency model</title><published>2025-01-01T00:00:00Z</published><summary>GaN amplifier efficiency 88 %</summary>
<author><name>Ann Synthetic</name></author></entry>
<entry><id>http://arxiv.org/abs/2501.00002v1</id><title>GaN amplifier efficiency measurement</title>
<published>2025-02-01T00:00:00Z</published><summary>GaN amplifier efficiency 81 %</summary><arxiv:doi>10.1000/bare.2</arxiv:doi></entry>
<entry><id>http://arxiv.org/abs/2501.00003v1</id><title>GaN amplifier efficiency error</title>
<published>2025-02-01T00:00:00Z</published><summary>This paper has been withdrawn by the author. GaN amplifier efficiency</summary></entry>
</feed>"""


def _paper_handler(seen: list[httpx.Request], *, down: tuple[str, ...] = ()):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if any(h in req.url.host for h in down):
            return httpx.Response(500)
        if req.url.host == "api.crossref.org":
            flt = req.url.params.get("filter", "")
            if flt.startswith("doi:"):
                assert "," not in flt or flt.count("doi:") == flt.count(",") + 1
                return httpx.Response(200, json={"message": {"items": [
                    _work("10.1000/late.5", "GaN", **{"updated-by": [{"type": "retraction"}]})] if "late.5" in flt else []}})
            return httpx.Response(200, json={"message": {"items": CROSSREF_ITEMS}})
        if req.url.host == "www.ebi.ac.uk":
            return httpx.Response(200, json={"resultList": {"result": EPMC_ITEMS}})
        return httpx.Response(200, text=ARXIV_XML)
    return handler


class _Clock:
    def __init__(self):
        self.now, self.slept = 100.0, []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, s: float) -> None:
        self.slept.append(round(s, 3))
        self.now += s


def _sources(handler) -> tuple[ps.PublicSources, _Clock, httpx.AsyncClient]:
    http, clock = httpx.AsyncClient(transport=httpx.MockTransport(handler)), _Clock()
    return ps.PublicSources(lambda: http, sleep=clock.sleep, clock=clock), clock, http


# ------------------------------------------------------------------ 논문 검색
async def test_papers_merge_exclude_retracted_and_mark_preprints():
    seen: list[httpx.Request] = []
    src, clock, http = _sources(_paper_handler(seen))
    res = await src.papers("GaN amplifier efficiency", 10)
    by = {p["doi"]: p for p in res["items"]}
    assert set(by) == {"10.1000/gan.1", "10.1000/bare.2", "10.21203/rs.1", "10.48550/arxiv.2501.00001"}
    one = by["10.1000/gan.1"]
    assert one["found_in"] == ["Crossref", "Europe PMC"] and one["pmid"] == "1" and one["abstract"] == "GaN amplifier efficiency 92 %"
    assert one["peer_reviewed"] and one["cited_by"] == 3 and one["open_access"] is True
    assert not by["10.21203/rs.1"]["peer_reviewed"] and not by["10.48550/arxiv.2501.00001"]["peer_reviewed"]
    # 출판본은 초록이 없고 arXiv 원고에만 있다: 합치되 어디서 온 초록인지 남긴다
    assert by["10.1000/bare.2"]["abstract_from_preprint"] and by["10.1000/bare.2"]["peer_reviewed"]
    # 철회 3건(Crossref · Europe PMC 표시, 늦게 안 것) + 공지 1건 + arXiv 철회 1건
    assert res["notices"] == ["철회된 논문 · 철회와 정정 공지 5건을 검색 결과에서 제외함"]
    assert "retracted" not in one and "_hits" not in one
    # Crossref 는 1초 간격을 지킨다
    assert clock.slept == [1.0]
    await http.aclose()


async def test_papers_send_only_short_terms_and_survive_one_outage():
    seen: list[httpx.Request] = []
    src, _, http = _sources(_paper_handler(seen, down=("ebi.ac.uk",)))
    res = await src.papers('GaN amplifier efficiency) OR "AUTHOR:x" 비공개 과제명 kim@example.com', 5)
    assert res["items"] and "Europe PMC 가 답하지 않아" in res["notices"][0]
    sent = " ".join(str(r.url.params) for r in seen)
    assert "비공개" not in sent and "@" not in sent and "mailto" not in sent
    assert all("@" not in r.headers["user-agent"] for r in seen)
    q = next(r.url.params["search_query"] for r in seen if r.url.host == "export.arxiv.org")
    assert q == 'all:"GaN" AND all:"amplifier" AND all:"efficiency"'
    await http.aclose()


async def test_papers_all_down_is_an_error_and_korean_only_query_is_not_sent():
    seen: list[httpx.Request] = []
    src, _, http = _sources(_paper_handler(seen, down=("crossref", "ebi", "arxiv")))
    with pytest.raises(ps.PublicSourceError):
        await src.papers("GaN amplifier", 3)
    seen.clear()
    res = await src.papers("피부 온도 분포", 3)
    assert not res["items"] and res["notices"] and not seen
    await http.aclose()


async def test_crossref_busy_answer_is_retried_once():
    calls: list[int] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429) if len(calls) == 1 else httpx.Response(200, json={"message": {"items": []}})

    src, clock, http = _sources(handler)
    assert await src.retracted_dois(["10.1/a"]) == (set(), True)
    assert len(calls) == 2 and clock.slept == [3.0]
    assert await src.retracted_dois(["", "not-a-doi"]) == (set(), True) and len(calls) == 2
    await http.aclose()


def test_retraction_rules():
    assert ps.crossref_retracted({"title": ["X"], "updated-by": [{"type": "retraction"}]})
    assert ps.crossref_retracted({"title": ["X"], "update-to": [{"type": "correction"}]})
    assert not ps.crossref_retracted({"title": ["X"], "updated-by": [{"type": "correction"}], "update-to": [{"type": "new_version"}]})
    assert ps.retracted_title("RETRACTED: A laser study") and ps.retracted_title("Retraction of: A laser study")
    assert ps.retracted_title("Retraction notice to a laser study")
    assert not ps.retracted_title("Retraction force of a robotic gripper") and not ps.retracted_title("Gingival retraction: a review")


# ------------------------------------------------------------------ PubMed 철회 · DOI
def _pubmed(pmid: str, title: str, types: list[str], doi: str = "") -> str:
    return (f"<PubmedArticle><MedlineCitation><PMID>{pmid}</PMID><Article><Journal><Title>J</Title><JournalIssue><PubDate>"
            f"<Year>2023</Year></PubDate></JournalIssue></Journal><ArticleTitle>{title}</ArticleTitle><Abstract>"
            f"<AbstractText>Heating 42 C.</AbstractText></Abstract><PublicationTypeList>"
            + "".join(f"<PublicationType>{t}</PublicationType>" for t in types)
            + "</PublicationTypeList></Article></MedlineCitation><PubmedData><ArticleIdList>"
            + (f'<ArticleId IdType="doi">{doi}</ArticleId>' if doi else "") + "</ArticleIdList>"
            # 참고문헌의 DOI 를 이 논문의 DOI 로 읽으면 안 된다
            + '<ReferenceList><Reference><ArticleIdList><ArticleId IdType="doi">10.9/ref</ArticleId></ArticleIdList></Reference>'
              "</ReferenceList></PubmedData></PubmedArticle>")


PUBMED_SET = ("<PubmedArticleSet>" + _pubmed("11", "Good paper", ["Journal Article"], "10.1/good")
              + _pubmed("12", "Bad paper", ["Journal Article", "Retracted Publication"], "10.1/bad")
              + _pubmed("13", "Notice", ["Retraction of Publication"]) + _pubmed("14", "Late paper", ["Journal Article"], "10.1/late")
              + _pubmed("15", "Draft paper", ["Preprint"]) + "</PubmedArticleSet>")


async def test_pubmed_drops_retracted_papers(settings: Settings):
    settings.mock_llm = False
    terms: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if "esearch" in req.url.path:
            terms.append(req.url.params["term"])
            return httpx.Response(200, json={"esearchresult": {"idlist": ["11", "12", "13", "14", "15"]}})
        if "efetch" in req.url.path:
            return httpx.Response(200, text=PUBMED_SET)
        return httpx.Response(200, json={"message": {"items": [_work("10.1/late", "Late", **{"updated-by": [{"type": "retraction"}]})]}})

    svc = WebSearchService(settings, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    papers = await svc.search_pubmed_papers("laser skin", 5)
    assert [(p["pmid"], p["doi"], p["peer_reviewed"]) for p in papers] == [("11", "10.1/good", True), ("15", "", False)]
    assert terms == ["(laser skin) NOT (retracted publication[pt] OR retraction of publication[pt])"]
    await svc.close()
    assert [p["retracted"] for p in parse_pubmed_xml(PUBMED_SET)] == [False, True, True, False, False]
    assert _pubmed_term('a) OR "b').startswith("(a  OR  b) NOT")


# ------------------------------------------------------------------ 등급
def _grades(sources) -> list[tuple[str, str]]:
    rows = sub_verifier.verify([("s", ClaimLLM(rq_topic="q", claim_summary=f"주장 {s.sid}", source_type="paper", source_ref=s.ref))
                                for s in sources], sources)
    return [(r["evidence_grade"], r["verifier_note"]) for r in rows]


def test_preprints_and_title_only_papers_are_grade_b():
    web = web_sources([{"url": "https://arxiv.org/abs/2501.1", "title": "A", "content": "x"},
                       {"url": "https://ieeexplore.ieee.org/document/1", "title": "B", "content": "x"},
                       {"url": "https://www.researchgate.net/publication/1", "title": "C", "content": "x"}], "L", kind="literature")
    got = _grades(web)
    assert [g for g, _ in got] == ["B", "A", "B"] and "심사 전" in got[0][1] and "확인할 수 없는" in got[2][1]
    papers = pubmed_sources([
        {"pmid": "1", "title": "ok", "abstract": "a"},
        {"doi": "10.1/x", "title": "bare", "abstract": "", "url": "https://doi.org/10.1/x"},
        {"doi": "10.48550/arxiv.1", "title": "draft", "abstract": "a", "url": "https://arxiv.org/abs/1", "peer_reviewed": False},
        {"pmid": "9", "title": "gone", "abstract": "a", "retracted": True}], "L")
    assert [s.ref for s in papers] == ["PMID:1", "https://doi.org/10.1/x", "https://arxiv.org/abs/1"]
    got = _grades(papers)
    assert [g for g, _ in got] == ["A", "B", "B"] and "제목만" in got[1][1] and "제목만 확인됨" in papers[1].excerpt


def test_same_source_from_two_searches_is_kept_once():
    a = pubmed_sources([{"pmid": "7", "title": "t", "abstract": "a", "url": "https://pubmed.ncbi.nlm.nih.gov/7/"}], "L")
    b = pubmed_sources([{"pmid": "7", "title": "t", "abstract": "a"}, {"doi": "10.1/z", "title": "z", "abstract": "a"}], "LP")
    assert [s.sid for s in merge_sources(a, b)] == ["L1", "LP2"]


# ------------------------------------------------------------------ 미국 FDA
def _fda_handler(seen: list[httpx.Request], *, down: str = ""):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        path, search = req.url.path, req.url.params["search"]
        if down and path.endswith(down + ".json"):
            return httpx.Response(500)
        if path.endswith("classification.json"):
            if "massager" in search:
                return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
            return httpx.Response(200, json={"results": [{
                "product_code": "ZZZ", "device_name": "Synthetic light device", "device_class": "2", "regulation_number": "878.0000",
                "submission_type_id": "1", "medical_specialty_description": "General", "definition": "For tests."}]})
        if path.endswith("510k.json"):
            return httpx.Response(200, json={"results": [{"k_number": "K000000", "device_name": "Synthetic", "applicant": "Example Co",
                                                          "decision_date": "2026-01-02", "decision_description": "Substantially Equivalent",
                                                          "product_code": "ZZZ"}]})
        if path.endswith("recall.json"):
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
        return httpx.Response(200, json={"results": [{"term": "Injury", "count": 12}, {"term": "Malfunction", "count": 30}]})
    return handler


async def test_fda_devices_follow_the_product_code():
    seen: list[httpx.Request] = []
    src, _, http = _sources(_fda_handler(seen))
    res = await src.fda_devices("light skin massager", 8)
    assert [i["kind"] for i in res["items"]] == ["classification", "510k", "event"]
    assert "21 CFR 878.0000" in res["items"][0]["content"] and "2026-01-02" in res["items"][1]["content"]
    assert "Injury 12건" in res["items"][2]["content"] and ps.MAUDE_CAUTION in res["items"][2]["content"]
    assert res["notices"] == [ps.MAUDE_CAUTION]
    searches = [r.url.params["search"] for r in seen]
    assert searches[:2] == ['device_name:("light" AND "skin" AND "massager")', 'device_name:("light" AND "skin")']
    assert 'product_code:("ZZZ")' in searches and 'device.device_report_product_code:"ZZZ"' in searches
    src_rows = fda_sources(res["items"], "F")
    assert [g for g, _ in _grades(src_rows)] == ["A", "A", "B"]
    await http.aclose()


async def test_fda_partial_and_total_outage():
    src, _, http = _sources(_fda_handler([], down="event"))
    res = await src.fda_devices("light skin", 8)
    assert [i["kind"] for i in res["items"]] == ["classification", "510k"] and "이상사례 가 답하지 않아" in res["notices"][0]
    await http.aclose()
    src, _, http = _sources(_fda_handler([], down="classification"))
    with pytest.raises(ps.PublicSourceError):
        await src.fda_devices("light skin", 8)
    await http.aclose()
    src, _, http = _sources(lambda r: httpx.Response(404))
    assert "찾지 못함" in (await src.fda_devices("light skin", 8))["notices"][0]
    await http.aclose()


# ------------------------------------------------------------------ 연결: MCP · 서브에이전트
async def test_gateway_returns_items_and_notices(settings: Settings, monkeypatch):
    gw = MCPGateway(settings, transport="inprocess", llm=MockLLMClient())
    try:
        res = await gw.search_papers("gan amplifier")
        assert res["items"][0]["doi"] and res["notices"] == []
        assert (await gw.search_fda_devices("radiofrequency skin"))["items"][0]["kind"] == "classification"
        raw = await gw.call("web", "search_papers", {"query": "x"})
        assert raw["ok"] and raw["count"] == 1 and "notices" in raw

        async def fail(self, query, max_results=5):
            raise ps.PublicSourceError("모두 답하지 않음")

        monkeypatch.setattr(WebSearchService, "search_papers", fail)
        with pytest.raises(MCPError, match="모두 답하지 않음"):
            await gw.search_papers("gan amplifier")
    finally:
        await gw.close()


class _Tools:
    def __init__(self, broken: bool = False):
        self.broken, self.asked = broken, {}

    async def search_pubmed_papers(self, q, n):
        return [{"pmid": "7", "title": "t", "abstract": "a", "url": "https://pubmed.ncbi.nlm.nih.gov/7/"}]

    async def search_papers(self, q, n):
        self.asked["papers"] = q
        if self.broken:
            raise MCPError("down")
        return {"items": [{"pmid": "7", "title": "t", "abstract": "a"}, {"doi": "10.1/z", "title": "z", "abstract": "a"}],
                "notices": ["철회된 논문 1건 제외"]}

    async def search_fda_devices(self, q, n):
        self.asked["fda"] = q
        return {"items": [{"kind": "event", "title": "e", "content": "c", "url": "https://api.fda.gov/x"}], "notices": [ps.MAUDE_CAUTION]}

    async def search_web_market(self, q, n):
        return []

    async def search_patents(self, q, n):
        return []


def _ctx(tools, **plan) -> SubContext:
    return SubContext(SimpleNamespace(web_research=True), MockLLMClient(), "mock", "mock", tools, None,
                      SimpleNamespace(project_name="합성 과제"), ResearchPlanLLM(questions=["q"], **plan), "integrated_poc", "비공개 지시 원문")


async def test_sub_agents_use_new_sources_and_report_gaps():
    tools = _Tools()
    _, gaps, sources = await sub_literature.run(_ctx(tools, literature_query="gan amplifier"))
    assert [s.ref for s in sources] == ["PMID:7", "https://doi.org/10.1/z"] and gaps[0] == "철회된 논문 1건 제외"
    _, gaps, sources = await sub_literature.run(_ctx(_Tools(broken=True), literature_query="gan amplifier"))
    assert [s.ref for s in sources] == ["PMID:7"] and "그 자료가 빠짐" in gaps[0]
    _, gaps, sources = await sub_patent_reg.run(_ctx(tools, fda_query="light skin"))
    assert tools.asked["fda"] == "light skin" and gaps[0] == ps.MAUDE_CAUTION and sources[0].capped


class _AllSent(_Tools):
    """밖으로 나간 검색어를 모두 적는다."""
    def __init__(self):
        super().__init__()
        self.sent: list[tuple[str, str]] = []

    def __getattribute__(self, name):
        if not name.startswith("search_"):
            return super().__getattribute__(name)

        async def record(q, n):
            self.sent.append((name, q))
            return {"items": [], "notices": []} if name in ("search_papers", "search_fda_devices") else []
        return record


SECRET = "비공개 지시 Moonbeam 표면온도 42.7 RF collagen"
SUBS = (sub_literature, sub_patent_reg, sub_market_need, sub_tech_part)


async def test_empty_plan_never_sends_the_instruction():
    asked: list[str] = []

    async def knowledge(query, project_id):
        asked.append(query)
        return []

    tools, gaps = _AllSent(), []
    for sub in SUBS:
        ctx = _ctx(tools, pubmed_query="  ")
        ctx.instruction, ctx.knowledge, ctx.project.project_id = SECRET, knowledge, "P1"
        gaps += (await sub.run(ctx))[1]
    assert tools.sent == []
    assert [g.split(":")[0] for g in gaps if "검색어를 만들지 못해" in g] == ["논문", "선행 특허", "시장 · 경쟁 제품", "부품 · 데이터시트"]
    assert asked == [SECRET]   # 사내 지식창고는 지시로 찾는다


async def test_missing_query_borrows_general_words_from_the_plan():
    tools = _AllSent()
    for sub in SUBS:
        ctx = _ctx(tools, patent_query="홍길동 radiofrequency electrode cooling 42.7 handpiece")
        ctx.instruction = SECRET
        _, gaps, _ = await sub.run(ctx)
        assert not any("검색어를 만들지 못해" in g for g in gaps)
    borrowed = "radiofrequency electrode cooling handpiece"
    sent = dict(tools.sent)
    assert sent["search_pubmed_papers"] == sent["search_papers"] == borrowed
    assert sent["search_patents"] == "홍길동 radiofrequency electrode cooling 42.7 handpiece"   # 계획이 준 검색어는 그대로
    assert [q for k, q in tools.sent if k == "search_web_market"] == [borrowed, borrowed + " datasheet application note"]
    assert not any("Moonbeam" in q or "비공개" in q for _, q in tools.sent)


# ------------------------------------------------------------------ 공휴일
def test_labor_day_and_constitution_day_are_holidays():
    from core.scheduler import is_workday
    from core.work_calendar import HOLIDAYS

    for d in ("2026-05-01", "2026-07-17", "2027-05-01", "2027-05-03", "2027-07-17", "2027-07-19"):
        assert d in HOLIDAYS, d
    assert not is_workday(date(2026, 7, 17)) and not is_workday(date(2027, 5, 3)) and not is_workday(date(2027, 7, 19))
    assert is_workday(date(2027, 5, 4)) and is_workday(date(2027, 7, 20))


def test_fixed_holidays_and_substitutes_are_complete():
    """해가 바뀌어 목록을 늘릴 때 날짜가 고정된 공휴일과 그 대체공휴일이 빠지지 않게 한다."""
    days = set(json.loads((ROOT / "config/holidays_kr.yaml").read_text(encoding="utf-8")))
    for year in sorted({int(d[:4]) for d in days}):
        for m, d in ((1, 1), (3, 1), (5, 1), (5, 5), (6, 6), (7, 17), (8, 15), (10, 3), (10, 9), (12, 25)):
            assert date(year, m, d).isoformat() in days, (year, m, d)
        for m, d in ((3, 1), (5, 1), (5, 5), (7, 17), (8, 15), (10, 3), (10, 9), (12, 25)):  # 대체공휴일이 있는 날
            day = date(year, m, d)
            if day.weekday() >= 5:
                sub = day
                while sub.weekday() >= 5 or sub == day:
                    sub += timedelta(days=1)
                assert sub.isoformat() in days, (year, m, d, sub)


# ------------------------------------------------------------------ 부품 조회 저장
def test_mouser_answers_are_never_stored(tmp_path: Path):
    db = tmp_path / "db"
    PartsLookup(db)
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO parts_cache VALUES ('XYZ','mouser','{\"exists\": true}',?)", (int(time.time()),))
        con.execute("INSERT INTO parts_cache VALUES ('XYZ','digikey','{\"exists\": true, \"from\": \"cache\"}',?)", (int(time.time()),))
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json={"SearchResults": {"Parts": [{"ManufacturerPartNumber": "XYZ", "Manufacturer": "B"}]}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        p = PartsLookup(db, "mouser", {"api_key": "synthetic"}, http=client)
        assert p.lookup("XYZ")["manufacturer"] == "B" and p.lookup("XYZ")["exists"] and len(calls) == 2
        assert PartsLookup(db, "digikey", {"client_id": "x"}, http=client).lookup("XYZ")["from"] == "cache" and len(calls) == 2
    with sqlite3.connect(db) as con:
        assert con.execute("SELECT DISTINCT source FROM parts_cache").fetchall() == [("digikey",)]
