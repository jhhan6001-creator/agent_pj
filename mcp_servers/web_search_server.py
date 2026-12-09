"""외부 리서치 MCP 서버 (명세서 v0.3 4장).

    python mcp_servers/web_search_server.py   # stdio MCP 서버 (보통 core/mcp_client.py 가 자동 실행)

도구
- search_web_market   : Tavily 웹 검색 (시장 동향, 경쟁사 스펙, 리뷰)
- search_pubmed_papers: PubMed E-utilities (esearch + efetch, 키 불필요) 논문 초록/PMID/URL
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

log = logging.getLogger("rdax.web")

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
PATENT_DOMAINS = ["patents.google.com", "patents.justia.com"]
_PATENT_NO = re.compile(r"\b((?:US|EP|KR|WO|CN|JP)\s?-?\d{4,}[A-Z]?\d?)\b")
MAX_CONTENT = 1500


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
        out.append({
            "pmid": pmid, "title": title, "abstract": _clip(" ".join(parts)), "journal": journal, "year": year,
            "authors": ", ".join(authors) + (" et al." if len(art.findall(".//AuthorList/Author")) > 3 else ""),
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
        })
    return out


class WebSearchService:
    def __init__(self, settings: Settings, http_client: Any = None):
        self.settings = settings
        self.tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
        self.ncbi_key = os.getenv("NCBI_API_KEY", "").strip()
        self._http = http_client
        self._tavily: Any = None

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
        r = await http.get(f"{EUTILS}/esearch.fcgi", params={**common, "term": query, "retmode": "json",
                                                             "retmax": max(1, min(max_results, 20)), "sort": "relevance"})
        r.raise_for_status()
        ids = r.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            return []
        r2 = await http.get(f"{EUTILS}/efetch.fcgi", params={**common, "id": ",".join(ids),
                                                            "rettype": "abstract", "retmode": "xml"})
        r2.raise_for_status()
        papers = {p["pmid"]: p for p in parse_pubmed_xml(r2.text)}
        return [papers[i] for i in ids if i in papers]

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
