"""외부 리서치 MCP 서버 (명세서 v0.3 4장).

    python mcp_servers/web_search_server.py   # stdio MCP 서버 (보통 core/mcp_client.py 가 자동 실행)

도구
- search_web_market   : Tavily 웹 검색 (시장 동향, 경쟁사 스펙, 리뷰)
- search_pubmed_papers: PubMed E-utilities (esearch + efetch, 키 불필요) 논문 초록/PMID/URL
- search_papers       : Crossref · Europe PMC · arXiv (키 불필요) 공학 · 의학 논문, 철회 논문 제외 (Engine 4.27.0)
- search_fda_devices  : openFDA (키 불필요) 제품 분류 · 510(k) · 리콜 · 이상사례 신고 건수 (Engine 4.27.0)
- search_patents      : Tavily + patents.google.com / patents.justia.com 도메인 제한
TAVILY_API_KEY 가 없으면 웹/특허는 빈 결과(note 포함), 모의 모드(LLM_MOCK=1)는 고정 예시를 돌려준다.
"""
from __future__ import annotations

import logging
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Settings, load_settings  # noqa: E402
from core.mcp_response import guarded  # noqa: E402
from core.public_sources import PublicSources, norm_doi, retracted_pub_types, retracted_title  # noqa: E402

log = logging.getLogger("rdax.web")

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
PATENT_DOMAINS = ["patents.google.com", "patents.justia.com"]
_PATENT_NO = re.compile(r"\b((?:US|EP|KR|WO|CN|JP)\s?-?\d{4,}[A-Z]?\d?)\b")
MAX_CONTENT = 1500
# 철회된 논문과 철회 공지는 처음부터 찾지 않는다
_NOT_RETRACTED = "NOT (retracted publication[pt] OR retraction of publication[pt])"


def _clip(text: str, n: int = MAX_CONTENT) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + "…"


def patent_number(url: str, title: str = "") -> str:
    m = re.search(r"/patent/([A-Z]{2}\d+[A-Z]?\d?)", url or "")
    if m:
        return m.group(1)
    m = _PATENT_NO.search(title or "")
    return m.group(1).replace(" ", "") if m else ""


def parse_pubmed_xml(xml_text: str) -> list[dict[str, Any]]:
    """efetch(rettype=abstract, retmode=xml) 결과 파싱."""
    root = ET.fromstring(xml_text)
    out = []
    for art in root.findall(".//PubmedArticle"):
        pmid = (art.findtext(".//PMID") or "").strip()
        title = "".join(art.find(".//ArticleTitle").itertext()).strip() if art.find(".//ArticleTitle") is not None else ""
        parts = []
        for ab in art.findall(".//Abstract/AbstractText"):
            label = ab.get("Label")
            text = "".join(ab.itertext()).strip()
            parts.append(f"{label}: {text}" if label else text)
        journal = (art.findtext(".//Journal/Title") or art.findtext(".//ISOAbbreviation") or "").strip()
        year = (art.findtext(".//JournalIssue/PubDate/Year") or art.findtext(".//ArticleDate/Year")
                or (art.findtext(".//JournalIssue/PubDate/MedlineDate") or "")[:4]).strip()
        authors = []
        for au in art.findall(".//AuthorList/Author")[:3]:
            last, init = au.findtext("LastName"), au.findtext("Initials")
            if last:
                authors.append(f"{last} {init or ''}".strip())
        types = [(t.text or "") for t in art.findall(".//PublicationTypeList/PublicationType")]
        doi = next((norm_doi(x.text) for x in art.findall("./PubmedData/ArticleIdList/ArticleId")
                    if x.get("IdType") == "doi"), "") or next(
                        (norm_doi(x.text) for x in art.findall(".//Article/ELocationID") if x.get("EIdType") == "doi"), "")
        out.append({
            "doi": doi, "retracted": retracted_pub_types(types) or retracted_title(title),
            "peer_reviewed": "preprint" not in {t.strip().lower() for t in types},
            "pmid": pmid, "title": title, "abstract": _clip(" ".join(parts)), "journal": journal, "year": year,
            "authors": ", ".join(authors) + (" et al." if len(art.findall(".//AuthorList/Author")) > 3 else ""),
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
        })
    return out


def _pubmed_term(query: str) -> str:
    q = (query or "").strip()
    if not q:
        return q
    if q.count("(") != q.count(")") or q.count('"') % 2:   # 짝이 안 맞으면 뒤에 붙는 조건까지 깨진다
        q = re.sub(r'[()"]', " ", q)
    return f"({q}) {_NOT_RETRACTED}"


async def _with_notices(error_code: str, args: dict[str, Any], fn: Any) -> dict[str, Any]:
    """guarded 와 같은 Envelope 에 notices(빠진 자료원 · 제외 건수 · 주의 문구)를 더한다."""
    box: dict[str, Any] = {"notices": []}

    async def run() -> list[Any]:
        res = await fn()
        box["notices"] = list(res.get("notices") or [])
        return list(res.get("items") or [])

    out = await guarded(error_code, args, run)
    return {**out, **box}


class WebSearchService:
    def __init__(self, settings: Settings, http_client: Any = None):
        self.settings = settings
        self.tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
        self.ncbi_key = os.getenv("NCBI_API_KEY", "").strip()
        self._http = http_client
        self._tavily: Any = None
        self.public = PublicSources(self._client_http)

    # ---------------------------------------------------------------- clients
    def _client_http(self) -> Any:
        if self._http is None:
            import httpx
            self._http = httpx.AsyncClient(timeout=30, follow_redirects=True,
                                           headers={"User-Agent": "rd-ax-core/0.3"})
        return self._http

    def _client_tavily(self) -> Any:
        if self._tavily is None:
            from tavily import AsyncTavilyClient
            self._tavily = AsyncTavilyClient(api_key=self.tavily_key)
        return self._tavily

    # ---------------------------------------------------------------- tools
    async def search_web_market(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        if self.settings.mock_llm:
            return [{"title": f"[MOCK] {query} 시장 동향", "url": "https://example.com/mock-market",
                     "content": "홈뷰티 RF 디바이스 시장은 연 12% 성장 [MOCK 예시 데이터]", "score": 0.9}][:max_results]
        if not self.tavily_key:
            log.info("TAVILY_API_KEY 없음: 웹 검색 건너뜀")
            return []
        res = await self._client_tavily().search(query, max_results=max(1, min(max_results, 10)),
                                                 search_depth="advanced")
        return [{"title": r.get("title", ""), "url": r.get("url", ""), "content": _clip(r.get("content", "")),
                 "score": round(float(r.get("score", 0) or 0), 4)} for r in res.get("results", [])]

    async def search_patents(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        if self.settings.mock_llm:
            return [{"title": "[MOCK] Radio frequency skin treatment device", "patent_number": "US1234567B2",
                     "url": "https://patents.google.com/patent/US1234567B2/en",
                     "summary": "전극 패턴과 온도 피드백 제어 [MOCK 예시]", "score": 0.8}][:max_results]
        if not self.tavily_key:
            log.info("TAVILY_API_KEY 없음: 특허 검색 건너뜀")
            return []
        res = await self._client_tavily().search(query, max_results=max(1, min(max_results, 10)),
                                                 search_depth="advanced", include_domains=PATENT_DOMAINS)
        out = []
        for r in res.get("results", []):
            url, title = r.get("url", ""), r.get("title", "")
            out.append({"title": title, "patent_number": patent_number(url, title), "url": url,
                        "summary": _clip(r.get("content", "")), "score": round(float(r.get("score", 0) or 0), 4)})
        return out

    async def search_pubmed_papers(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        if self.settings.mock_llm:
            return [{"pmid": "00000000", "title": "[MOCK] Radiofrequency for skin tightening: a review",
                     "abstract": "RF heating of the dermis to 40-45°C induces collagen remodeling. [MOCK]",
                     "journal": "Mock J Dermatol", "year": "2024", "authors": "Kim J, Lee S",
                     "url": "https://pubmed.ncbi.nlm.nih.gov/00000000/"}][:max_results]
        http = self._client_http()
        common: dict[str, Any] = {"db": "pubmed", "tool": "rd-ax-core"}
        if self.ncbi_key:
            common["api_key"] = self.ncbi_key
        r = await http.get(f"{EUTILS}/esearch.fcgi", params={**common, "term": _pubmed_term(query), "retmode": "json",
                                                             "retmax": max(1, min(max_results, 20)), "sort": "relevance"})
        r.raise_for_status()
        ids = r.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            return []
        r2 = await http.get(f"{EUTILS}/efetch.fcgi", params={**common, "id": ",".join(ids),
                                                            "rettype": "abstract", "retmode": "xml"})
        r2.raise_for_status()
        papers = {p["pmid"]: p for p in parse_pubmed_xml(r2.text) if not p.pop("retracted")}
        found = [papers[i] for i in ids if i in papers]
        bad, _ = await self.public.retracted_dois(p["doi"] for p in found)   # PubMed 표시가 늦은 철회까지 본다
        return [p for p in found if p["doi"] not in bad] if bad else found

    async def search_papers(self, query: str, max_results: int = 5) -> dict[str, Any]:
        if self.settings.mock_llm:
            return {"items": [{"title": "[MOCK] High-efficiency class-E GaN RF generator at 13.56 MHz", "pmid": "",
                               "abstract": "A GaN class-E stage reached 92% efficiency at 13.56 MHz. [MOCK]",
                               "journal": "Mock Trans Power Electron", "year": "2025", "authors": "Park H, Choi M",
                               "doi": "10.0000/mock.2025.1", "url": "https://doi.org/10.0000/mock.2025.1",
                               "peer_reviewed": True, "found_in": ["Crossref"]}][:max_results], "notices": []}
        return await self.public.papers(query, max_results)

    async def search_fda_devices(self, query: str, max_results: int = 8) -> dict[str, Any]:
        if self.settings.mock_llm:
            return {"items": [{"kind": "classification", "title": "[MOCK] FDA 제품 분류 XXX: Radiofrequency skin device",
                               "content": "FDA product code XXX · device class 2 [MOCK 예시]",
                               "url": "https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfPCD/classification.cfm?ID=XXX"}
                              ][:max_results], "notices": []}
        return await self.public.fda_devices(query, max_results)

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None


_service: Optional[WebSearchService] = None


def get_service() -> WebSearchService:
    global _service
    if _service is None:
        _service = WebSearchService(load_settings())
    return _service


def set_service(service: Optional[WebSearchService]) -> None:
    global _service
    _service = service


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-web-search")

    @mcp.tool
    async def search_web_market(query: str, max_results: int = 5) -> dict:
        """최신 뷰티디바이스 시장 동향, 경쟁사 제품 스펙, 리뷰를 웹에서 검색한다 (Tavily). 반환(Envelope items): title, url, content, score"""
        return await guarded("WEB_SEARCH_FAILED", {"query": query, "max_results": max_results},
                             lambda: get_service().search_web_market(query, max_results))

    @mcp.tool
    async def search_pubmed_papers(query: str, max_results: int = 5) -> dict:
        """PubMed 에서 피부과학 기전·임상 유효성·열 손상 안전성 논문을 검색한다 (영어 검색어 권장).
        반환(Envelope items): pmid, title, abstract, journal, year, authors, url"""
        return await guarded("PUBMED_SEARCH_FAILED", {"query": query, "max_results": max_results},
                             lambda: get_service().search_pubmed_papers(query, max_results))

    @mcp.tool
    async def search_papers(query: str, max_results: int = 5) -> dict:
        """공학 · 의학 논문을 Crossref · Europe PMC · arXiv 에서 함께 찾는다 (짧은 영어 검색어). 철회된 논문은 제외한다.
        검색어는 외부로 나가므로 과제 이름 · 회사 이름 · 연구 원문을 넣지 않는다.
        반환(Envelope items): title, abstract, journal, year, authors, doi, pmid, url, peer_reviewed(false=심사 전), cited_by,
        open_access, found_in / notices: 답하지 않은 자료원 · 제외한 철회 논문 수"""
        return await _with_notices("PAPER_SEARCH_FAILED", {"query": query, "max_results": max_results},
                                   lambda: get_service().search_papers(query, max_results))

    @mcp.tool
    async def search_fda_devices(query: str, max_results: int = 8) -> dict:
        """미국 FDA 공개 자료(openFDA)에서 의료기기 제품 분류 · 최근 510(k) · 리콜 · 이상사례 신고 건수를 찾는다.
        query 는 일반 기기 명칭 영어 1~4낱말 (예: 'light based skin'). 이상사례 건수로 발생률을 말할 수 없다.
        반환(Envelope items): kind(classification/510k/recall/event), title, content, url / notices"""
        return await _with_notices("FDA_SEARCH_FAILED", {"query": query, "max_results": max_results},
                                   lambda: get_service().search_fda_devices(query, max_results))

    @mcp.tool
    async def search_patents(query: str, max_results: int = 5) -> dict:
        """Google Patents / Justia 에서 선행 특허를 검색한다. 반환(Envelope items): title, patent_number, url, summary, score"""
        return await guarded("PATENT_SEARCH_FAILED", {"query": query, "max_results": max_results},
                             lambda: get_service().search_patents(query, max_results))

    return mcp


mcp = build_server()


if __name__ == "__main__":
    # stdio (기본) 또는 --http --port 8003 (v0.4 HTTP 상주 모드)
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8003)
