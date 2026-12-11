"""서브에이전트 공용: 출처(Source) 풀, 컨텍스트, 근거 추출 LLM 호출."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlparse

from core.schemas_v07 import ClaimLLM, ResearchPlanLLM, SubAgentFindingsLLM

log = logging.getLogger("rdax.researcher")

MAX_RESULTS = 4
EXCERPT_CHARS = 700

ACADEMIC_HOSTS = ("ieee.org", "arxiv.org", "sciencedirect.com", "springer.com", "nature.com", "wiley.com", "mdpi.com",
                  "ncbi.nlm.nih.gov", "pubmed", "scholar.google", "acs.org", "iop.org", "tandfonline.com", "frontiersin.org",
                  "plos.org", "researchgate.net", "doi.org", "jstage.jst.go.jp", "kci.go.kr", "dbpia.co.kr")
MAKER_HOSTS = ("ti.com", "analog.com", "infineon.com", "st.com", "nxp.com", "onsemi.com", "microchip.com", "renesas.com",
               "epc-co.com", "gansystems.com", "navitassemi.com", "rohm.com", "toshiba", "vishay.com", "murata.com",
               "tdk.com", "wolfspeed.com", "transphormusa.com", "espressif.com", "nordicsemi.com", "maximintegrated.com",
               "dow.com", "shinetsu", "wacker.com", "momentive.com", "3m.com", "henkel", "datasheet")
REGULATORY_HOSTS = ("mfds.go.kr", "nifds.go.kr", "fda.gov", "law.go.kr", "ec.europa.eu", "iso.org", "iec.ch",
                    "accessdata.fda.gov", "kipris.or.kr")


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def host_in(url: str, hosts: tuple[str, ...]) -> bool:
    h = host_of(url) or (url or "").lower()
    return any(x in h for x in hosts)


@dataclass
class Source:
    sid: str
    source_type: str          # paper | patent | datasheet | internal_rag | web
    ref: str                  # PMID:…, DOI, 특허번호, URL, 파일명 p.N
    title: str = ""
    excerpt: str = ""
    url: str = ""
    official: bool = False    # 공식 데이터시트/규제 문서 (Grade A 후보)

    def line(self) -> str:
        t = " ".join(self.title.split())[:160]
        e = " ".join(self.excerpt.split())[:EXCERPT_CHARS]
        return f"[{self.sid}] type={self.source_type} ref={self.ref} title={t}\n    {e}"


@dataclass
class SubContext:
    settings: Any
    llm: Any
    provider: str
    model: str
    tools: Any                       # MCPGateway 또는 None
    knowledge: Optional[Callable[[str, str], Awaitable[list[dict[str, Any]]]]]
    project: Any
    plan: ResearchPlanLLM
    track_type: str
    instruction: str
    brief_text: str = ""
    usage: list[dict[str, Any]] = field(default_factory=list)


async def safe(coro: Awaitable[Any], what: str) -> list[dict[str, Any]]:
    try:
        return list(await coro or [])
    except Exception as exc:  # noqa: BLE001  검색 실패가 리서치를 막지 않게
        log.warning("리서치 검색 실패(%s): %s", what, exc)
        return []


def web_sources(items: list[dict[str, Any]], prefix: str, *, kind: str = "web") -> list[Source]:
    out = []
    for i, it in enumerate(items, 1):
        url = str(it.get("url") or "")
        if not url:
            continue
        title = str(it.get("title") or "")
        st, official = "web", False
        if kind == "literature" and host_in(url, ACADEMIC_HOSTS):
            st = "paper"
        elif kind == "part" and (host_in(url, MAKER_HOSTS) or "datasheet" in (url + title).lower()):
            st, official = "datasheet", host_in(url, MAKER_HOSTS)
        elif kind == "regulatory" and host_in(url, REGULATORY_HOSTS):
            official = True
        out.append(Source(f"{prefix}{i}", st, url, title, str(it.get("content") or ""), url, official))
    return out


def pubmed_sources(items: list[dict[str, Any]], prefix: str) -> list[Source]:
    out = []
    for i, it in enumerate(items, 1):
        pmid = str(it.get("pmid") or "").strip()
        doi = str(it.get("doi") or "").strip()
        ref = f"PMID:{pmid}" if pmid else (doi or str(it.get("url") or ""))
        if not ref:
            continue
        title = f"{it.get('title', '')} ({it.get('journal', '')}, {it.get('year', '')})"
        out.append(Source(f"{prefix}{i}", "paper", ref, title, str(it.get("abstract") or ""), str(it.get("url") or "")))
    return out


def patent_sources(items: list[dict[str, Any]], prefix: str) -> list[Source]:
    out = []
    for i, it in enumerate(items, 1):
        ref = str(it.get("patent_number") or "").strip() or str(it.get("url") or "")
        if not ref:
            continue
        out.append(Source(f"{prefix}{i}", "patent", ref, str(it.get("title") or ""), str(it.get("summary") or ""),
                          str(it.get("url") or "")))
    return out


def rag_sources(items: list[dict[str, Any]], prefix: str) -> list[Source]:
    out = []
    for i, it in enumerate(items, 1):
        name = str(it.get("source_file") or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not name:
            continue
        ref = f"{name} p.{it.get('page_no')}" if it.get("page_no") not in (None, "") else name
        out.append(Source(f"{prefix}{i}", "internal_rag", ref, f"{name} ({it.get('tier', '')})", str(it.get("text") or ""),
                          ""))
    return out


SUB_SYSTEM = """\
너는 뷰티디바이스 선행연구팀 Researcher 의 서브에이전트다. {role}

규칙
- <sources> 에 있는 자료만 근거로 쓴다. 각 주장(claim)의 source_ref 에는 해당 자료의 ref 값을 한 글자도 바꾸지 말고 그대로 적는다.
- source_excerpt 에는 근거가 된 원문 구절을 그대로 짧게 옮긴다. quantitative_data 의 숫자는 발췌에 실제로 있는 값만 쓴다.
- 자료가 직접 다루지 않은 조합·기전·효과는 주장하지 말고 gaps 에 '추가 조사 필요'로 남긴다.
- 주장은 RQ 에 답하는 것만, 최대 6개. 한국어로 짧게."""


async def extract_claims(ctx: SubContext, name: str, role: str, sources: list[Source]) -> tuple[list[ClaimLLM], list[str]]:
    if not sources:
        return [], [f"{name}: 검색된 자료가 없어 근거를 만들지 못함 (추가 조사 필요)"]
    user = ("<research_questions>\n" + "\n".join(f"- {q}" for q in ctx.plan.questions) + "\n</research_questions>\n\n"
            f"<project name=\"{ctx.project.project_name}\" track=\"{ctx.track_type}\" />\n"
            + (f"<brief>\n{ctx.brief_text[:2500]}\n</brief>\n" if ctx.brief_text else "")
            + f"<instruction>\n{ctx.instruction}\n</instruction>\n\n"
            "<sources>\n" + "\n".join(s.line() for s in sources) + "\n</sources>")
    out, usage = await ctx.llm.generate_structured(ctx.provider, ctx.model, SUB_SYSTEM.format(role=role), user,
                                                   SubAgentFindingsLLM)
    ctx.usage.append(usage)
    return list(out.claims)[:6], list(out.gaps)[:4]


_REF_NORM = re.compile(r"^(?:pmid:\s*|doi:\s*|https?://(?:dx\.)?doi\.org/|https?://|www\.)", re.I)


def norm_ref(ref: str) -> str:
    r = (ref or "").strip().strip("<>[]()").lower()
    prev = None
    while prev != r:
        prev = r
        r = _REF_NORM.sub("", r)
    return r.rstrip("/").replace(" ", "")
