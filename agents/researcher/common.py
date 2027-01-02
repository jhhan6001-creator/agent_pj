"""서브에이전트 공용: 출처(Source) 풀, 컨텍스트, 근거 추출 LLM 호출."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlparse

from core.public_sources import public_query
from core.schemas_v07 import ClaimLLM, ResearchPlanLLM, SubAgentFindingsLLM

log = logging.getLogger("rdax.researcher")

MAX_RESULTS = 4
EXCERPT_CHARS = 700

ACADEMIC_HOSTS = ("ieee.org", "arxiv.org", "sciencedirect.com", "springer.com", "nature.com", "wiley.com", "mdpi.com",
                  "ncbi.nlm.nih.gov", "pubmed", "scholar.google", "acs.org", "iop.org", "tandfonline.com", "frontiersin.org",
                  "plos.org", "researchgate.net", "doi.org", "jstage.jst.go.jp", "kci.go.kr", "dbpia.co.kr",
                  "biorxiv.org", "medrxiv.org", "chemrxiv.org", "techrxiv.org", "ssrn.com", "researchsquare.com", "preprints.org")
# 학술 자료이지만 동료심사를 거쳤다고 볼 수 없는 곳 (심사 전 논문 저장소 · 저자가 직접 올리는 곳 · 검색 결과 쪽)
UNREVIEWED_HOSTS = ("arxiv.org", "biorxiv.org", "medrxiv.org", "chemrxiv.org", "techrxiv.org", "ssrn.com", "researchsquare.com",
                    "preprints.org", "researchgate.net", "scholar.google")
PREPRINT_NOTE = "심사 전 논문(프리프린트)이라 B등급까지"
UNREVIEWED_NOTE = "동료심사를 확인할 수 없는 곳의 논문이라 B등급까지"
TITLE_ONLY_NOTE = "초록이 공개되지 않아 제목만 확인 (B등급까지)"
TITLE_ONLY_EXCERPT = "(초록 없음 — 제목만 확인됨. 제목에 없는 수치 · 결론은 이 자료로 주장하지 말 것)"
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
    capped: bool = False      # 논문 · 공식 문서라도 B등급까지만 (심사 전 · 초록 없음 · 신고 건수)
    note: str = ""            # 등급을 묶은 이유 (검증 메모에 남는다)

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


# 계획의 검색어가 비었을 때 대신 쓸 다른 영어 검색어 (앞에서부터)
_SIBLINGS = {"pubmed_query": ("literature_query", "patent_query"),
             "literature_query": ("pubmed_query", "patent_query"),
             "patent_query": ("part_query", "literature_query", "pubmed_query"),
             "market_query": ("patent_query", "literature_query", "pubmed_query"),
             "part_query": ("patent_query", "literature_query")}


def outside_query(plan: ResearchPlanLLM, name: str) -> str:
    """밖으로 보낼 검색어. 비었으면 같은 계획의 다른 검색어에서 영어 일반 낱말만 가져오고, 그것도 없으면 빈 글이다.
    지시 원문은 대신 보내지 않는다. 빈 글이면 부르는 쪽이 검색하지 않고 no_query 로 알린다."""
    own = getattr(plan, name).strip()
    return own or next((q for q in (public_query(getattr(plan, n)) for n in _SIBLINGS[name]) if q), "")


def no_query(what: str) -> str:
    return f"{what}: 검색어를 만들지 못해 검색하지 않음 (추가 조사 필요)"


async def safe(coro: Awaitable[Any], what: str) -> list[dict[str, Any]]:
    try:
        return list(await coro or [])
    except Exception as exc:  # noqa: BLE001  검색 실패가 리서치를 막지 않게
        log.warning("리서치 검색 실패(%s): %s", what, exc)
        return []


async def safe_found(coro: Awaitable[Any], what: str) -> tuple[list[dict[str, Any]], list[str]]:
    """{"items", "notices"} 를 돌려주는 검색용 safe. 실패도 notices 로 남겨 보고서의 추가 조사 항목에 보이게 한다."""
    try:
        res = await coro or {}
        return list(res.get("items") or []), [str(n) for n in res.get("notices") or []]
    except Exception as exc:  # noqa: BLE001  검색 실패가 리서치를 막지 않게
        log.warning("리서치 검색 실패(%s): %s", what, exc)
        return [], [f"{what} 검색이 되지 않아 그 자료가 빠짐"]


def web_sources(items: list[dict[str, Any]], prefix: str, *, kind: str = "web") -> list[Source]:
    out = []
    for i, it in enumerate(items, 1):
        url = str(it.get("url") or "")
        if not url:
            continue
        title = str(it.get("title") or "")
        st, official, note = "web", False, ""
        if kind == "literature" and host_in(url, ACADEMIC_HOSTS):
            st = "paper"
            if host_in(url, UNREVIEWED_HOSTS):
                note = UNREVIEWED_NOTE if host_in(url, ("researchgate.net", "scholar.google")) else PREPRINT_NOTE
        elif kind == "part" and (host_in(url, MAKER_HOSTS) or "datasheet" in (url + title).lower()):
            st, official = "datasheet", host_in(url, MAKER_HOSTS)
        elif kind == "regulatory" and host_in(url, REGULATORY_HOSTS):
            official = True
        out.append(Source(f"{prefix}{i}", st, url, title, str(it.get("content") or ""), url, official,
                          bool(note), note))
    return out


def pubmed_sources(items: list[dict[str, Any]], prefix: str) -> list[Source]:
    out = []
    for i, it in enumerate(items, 1):
        pmid = str(it.get("pmid") or "").strip()
        doi = str(it.get("doi") or "").strip()
        url = str(it.get("url") or "")
        ref = f"PMID:{pmid}" if pmid else (url or (doi and f"https://doi.org/{doi}"))
        if not ref or it.get("retracted"):
            continue
        abstract = str(it.get("abstract") or "")
        note = (PREPRINT_NOTE if it.get("peer_reviewed") is False else
                "출판본의 초록이 없어 심사 전 원고의 초록으로 확인 (B등급까지)" if it.get("abstract_from_preprint") else
                "" if abstract.strip() else TITLE_ONLY_NOTE)
        title = f"{it.get('title', '')} ({it.get('journal', '')}, {it.get('year', '')})"
        out.append(Source(f"{prefix}{i}", "paper", ref, title, abstract or TITLE_ONLY_EXCERPT, url,
                          capped=bool(note), note=note))
    return out


def fda_sources(items: list[dict[str, Any]], prefix: str) -> list[Source]:
    """openFDA 결과. 분류 · 510(k) · 리콜은 공식 기록(A), 이상사례 신고 건수는 B까지."""
    out = []
    for i, it in enumerate(items, 1):
        url = str(it.get("url") or "")
        if not url:
            continue
        event = it.get("kind") == "event"
        out.append(Source(f"{prefix}{i}", "web", url, str(it.get("title") or ""), str(it.get("content") or ""), url, True,
                          event, "신고 건수라 발생률 · 안전성 비교에 쓸 수 없음 (B등급까지)" if event else ""))
    return out


def merge_sources(*groups: list[Source]) -> list[Source]:
    """여러 검색에서 같은 자료가 나오면 먼저 나온 것 하나만 둔다."""
    out, seen = [], set()
    for s in (s for g in groups for s in g):
        keys = {k for k in (norm_ref(s.ref), norm_ref(s.url)) if k}
        if keys & seen:
            continue
        seen |= keys
        out.append(s)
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
