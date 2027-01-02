"""키 없이 쓰는 공개 자료 검색: 논문(Crossref · Europe PMC · arXiv)과 미국 FDA 의료기기(openFDA). (Engine 4.25.0, ADR 082)

- 밖으로 나가는 것은 짧은 영어 검색어와 DOI · 제품코드뿐이다. 과제 이름 · 연구 원문 · 파일 · 이메일은 보내지 않는다.
- 한 곳이 답하지 않아도 나머지로 계속하고, 빠진 곳은 notices 에 적는다. 모두 실패하면 PublicSourceError.
- 철회된 논문과 철회 공지는 결과에서 뺀다. 심사 전 논문(프리프린트)은 peer_reviewed=False 로 표시한다.
- FDA 이상사례는 신고 건수다. 발생률이나 제품 간 안전성 비교에 쓸 수 없다는 문구를 항상 함께 돌려준다.
"""
from __future__ import annotations

import asyncio
import html
import logging
import math
import re
import time
import xml.etree.ElementTree as ET
from typing import Any, Awaitable, Callable, Iterable

log = logging.getLogger("rdax.public_sources")

CROSSREF = "https://api.crossref.org/works"
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
ARXIV = "https://export.arxiv.org/api/query"
OPENFDA = "https://api.fda.gov/device"

SOURCE_TIMEOUT_S = 25
RETRACTION_TIMEOUT_S = 10
# 공개 서비스가 정한 요청 간격: Crossref 공용 풀 초당 1회 · 동시에 1건, arXiv 3초에 1회. 앞 요청이 끝난 때부터 센다
MIN_INTERVAL_S = {CROSSREF: 1.0, ARXIV: 3.0}
MAX_ABSTRACT = 1500
MAX_QUERY_CHARS = 200

RETRACTED_UPDATES = {"retraction", "withdrawal", "removal"}
NOTICE_UPDATES = RETRACTED_UPDATES | {"correction", "corrigendum", "erratum", "addendum", "expression_of_concern"}
RETRACTED_PUB_TYPES = {"retracted publication", "retraction of publication", "retraction notice"}
_RETRACTED_TITLE = re.compile(r"^\W*(?:retracted|retraction|withdrawn|removed)\b(?:\s+(?:article|paper))?\s*[:：]"
                              r"|^\W*(?:retraction (?:of|note|notice)|notice of retraction)\b", re.I)
PREPRINT_DOI_PREFIXES = ("10.48550/", "10.1101/", "10.64898/", "10.21203/", "10.20944/", "10.2139/", "10.26434/", "10.36227/",
                         "10.31219/", "10.31234/", "10.22541/")

MAUDE_CAUTION = ("FDA 이상사례(MAUDE)는 신고 건수다. 판매 대수를 알 수 없고 미신고 · 중복 · 인과 미확인 신고가 섞여 있어 "
                 "발생률이나 제품 간 안전성 비교에 쓸 수 없다.")

_STOPWORDS = frozenset("a an and are as at by for from in into is not of on or the to using use used via with without vs versus "
                       "study studies review effect effects analysis based novel new paper journal ieee arxiv".split())
_UNITS = frozenset("nm um mm cm hz khz mhz ghz mw kw ma mv kv mj".split())   # 어디에나 나와 관련성을 가르지 못하는 낱말
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-]*[A-Za-z0-9]|[A-Za-z0-9]")


class PublicSourceError(RuntimeError):
    """물어본 공개 자료원이 모두 답하지 않음."""


# ---------------------------------------------------------------- 글 · 검색어
def clean_text(text: Any, limit: int = MAX_ABSTRACT) -> str:
    """JATS · HTML 표식을 걷어낸 한 줄 글."""
    t = re.sub(r"<[^>]{1,200}>", " ", str(text or ""))
    t = " ".join(html.unescape(t).split())
    return t if len(t) <= limit else t[:limit] + "…"


def query_terms(query: str, limit: int = 8) -> list[str]:
    """검색어의 영문 · 숫자 낱말. 기호 · 연산자는 버려 어느 서비스의 검색 문법도 건드리지 않게 한다."""
    out: list[str] = []
    for tok in _TOKEN.findall((query or "")[:MAX_QUERY_CHARS]):
        low = tok.lower()
        if low in _STOPWORDS or (len(low) < 2 and not low.isdigit()) or low in (x.lower() for x in out):
            continue
        out.append(tok)
    return out[:limit]


_PRIVATE_RUN = re.compile(r"<[^>]*>|https?://\S+|\S+@\S+|\b(?=[A-Z]*\d)[UWCGTBD][A-Z0-9]{7,}\b")   # Slack 표식 · 주소 · 이메일 · Slack 번호
_MEASURE = re.compile(r"^\d[\d.,\-]*[A-Za-z%]{0,4}$")     # 42, 13.56, 1064nm, 3-5mm. 2D · 3D 는 남긴다
OWN_NAMES = ("easytem", "eztem", "rd-ax", "rdax")


def public_query(text: str, blocked: Iterable[str] = (), limit: int = 8) -> str:
    """대화에서 뽑은 검색어를 밖으로 보내기 전의 마지막 거르기. 영어 일반 낱말만 남긴다.
    한글 · 이메일 · 주소 · Slack 번호 · 측정값 · 우리 회사 이름과 blocked(사람 이름 등)은 모델이 넣었더라도 뺀다."""
    drop = {b.strip().lower() for b in (*OWN_NAMES, *blocked) if b and b.strip()}
    words = query_terms(_PRIVATE_RUN.sub(" ", text or ""), limit=40)
    return " ".join([w for w in words if w.lower() not in drop and w.lower() not in _UNITS
                     and (w.lower() in ("2d", "3d") or not _MEASURE.match(w))][:limit])


def norm_doi(doi: Any) -> str:
    d = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", str(doi or "").strip(), flags=re.I)
    return d.lower() if d.startswith("10.") else ""


def is_preprint_doi(doi: str) -> bool:
    return norm_doi(doi).startswith(PREPRINT_DOI_PREFIXES)


def retracted_title(title: str) -> bool:
    return bool(_RETRACTED_TITLE.search(title or ""))


def retracted_pub_types(types: Iterable[str]) -> bool:
    return any(" ".join(str(t).lower().split()) in RETRACTED_PUB_TYPES for t in types)


def _authors(names: list[str]) -> str:
    names = [n for n in names if n]
    return ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else ([] if value in (None, "") else [value])


def _paper(**kw: Any) -> dict[str, Any]:
    row = {"title": "", "abstract": "", "journal": "", "year": "", "authors": "", "doi": "", "pmid": "", "url": "",
           "peer_reviewed": True, "retracted": False, "cited_by": None, "open_access": None, "found_in": []}
    row.update(kw)
    return row


# ---------------------------------------------------------------- 응답 읽기
def crossref_retracted(work: dict[str, Any]) -> bool:
    """철회된 원 논문(updated-by)인지, 그 자체가 철회 · 정정 공지(update-to)인지. 새 판(new_version) 논문은 해당하지 않는다."""
    def kinds(key: str) -> set[str]:
        return {str(u.get("type", "")).lower() for u in _listed(work.get(key)) if isinstance(u, dict)}

    return bool(kinds("updated-by") & RETRACTED_UPDATES or kinds("update-to") & NOTICE_UPDATES
                or retracted_title(" ".join(map(str, _listed(work.get("title"))[:1]))))


def parse_crossref(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for w in (data.get("message") or {}).get("items") or []:
        doi = norm_doi(w.get("DOI"))
        title = clean_text((_listed(w.get("title")) or [""])[0], 300)
        if not doi or not title:
            continue
        issued = ((w.get("issued") or {}).get("date-parts") or [[None]])[0] or [None]
        out.append(_paper(
            title=title, abstract=clean_text(w.get("abstract")), doi=doi, url=f"https://doi.org/{doi}",
            journal=clean_text((_listed(w.get("container-title")) or [""])[0], 200), year=str(issued[0] or ""),
            authors=_authors([" ".join(x for x in (a.get("family"), a.get("given")) if x) or str(a.get("name") or "")
                              for a in _listed(w.get("author")) if isinstance(a, dict)]),
            peer_reviewed=w.get("type") != "posted-content" and not is_preprint_doi(doi),
            retracted=crossref_retracted(w), cited_by=w.get("is-referenced-by-count"), found_in=["Crossref"]))
    return out


def parse_europe_pmc(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for r in (data.get("resultList") or {}).get("result") or []:
        title = clean_text(r.get("title"), 300).rstrip(".")
        doi, pmid = norm_doi(r.get("doi")), str(r.get("pmid") or "").strip()
        if not title or not (doi or pmid):
            continue
        types = [str(t) for t in _listed((r.get("pubTypeList") or {}).get("pubType"))]
        preprint = r.get("source") == "PPR" or any(t.lower() == "preprint" for t in types) or is_preprint_doi(doi)
        journal = ((r.get("journalInfo") or {}).get("journal") or {}).get("title") or (
            (r.get("bookOrReportDetails") or {}).get("publisher") or "")
        out.append(_paper(
            title=title, abstract=clean_text(r.get("abstractText")), doi=doi, pmid=pmid,
            url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else f"https://doi.org/{doi}",
            journal=clean_text(journal, 200), year=str(r.get("pubYear") or ""),
            authors=_authors([a.strip().rstrip(".") for a in str(r.get("authorString") or "").split(",")]),
            peer_reviewed=not preprint, retracted=retracted_pub_types(types) or retracted_title(title),
            cited_by=r.get("citedByCount"), open_access=(r.get("isOpenAccess") == "Y"), found_in=["Europe PMC"]))
    return out


_ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}


def parse_arxiv(xml_text: str) -> list[dict[str, Any]]:
    out = []
    for e in ET.fromstring(xml_text).findall("a:entry", _ATOM):
        link = (e.findtext("a:id", "", _ATOM) or "").strip()
        m = re.search(r"/abs/(.+?)(?:v\d+)?$", link)
        title = clean_text(e.findtext("a:title", "", _ATOM), 300)
        if not m or not title:
            continue
        summary = clean_text(e.findtext("a:summary", "", _ATOM))
        comment = (e.findtext("x:comment", "", _ATOM) or "").lower()
        out.append(_paper(
            title=title, abstract=summary, url=f"https://arxiv.org/abs/{m.group(1)}", journal="arXiv",
            doi=norm_doi(e.findtext("x:doi", "", _ATOM)) or f"10.48550/arxiv.{m.group(1).lower()}",
            year=(e.findtext("a:published", "", _ATOM) or "")[:4],
            authors=_authors([(a.findtext("a:name", "", _ATOM) or "").strip() for a in e.findall("a:author", _ATOM)]),
            peer_reviewed=False, open_access=True, found_in=["arXiv"],
            retracted=retracted_title(title) or "has been withdrawn" in summary[:200].lower() or "withdrawn" in comment))
    return out


def merge_papers(groups: list[list[dict[str, Any]]], query: str, limit: int) -> tuple[list[dict[str, Any]], int]:
    """(고른 논문, 뺀 철회 논문 수). 서비스별 순위를 번갈아 놓고 DOI · PMID · 제목이 같은 것은 한 건으로 합친다."""
    terms = [t.lower() for t in query_terms(query) if t.lower() not in _UNITS]
    need = math.ceil(len(terms) * 0.6)           # 초록까지 본 논문은 검색어의 60%, 제목만 보이면 40%
    need_bare = min(need, max(2, math.ceil(len(terms) * 0.4)))
    word = {t: re.compile(r"(?<![a-z0-9])" + re.escape(t)) for t in terms}   # 675 가 16752 에 맞지 않게
    retracted_keys: set[str] = set()
    dropped: set[str] = set()
    rows: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}

    def keys(p: dict[str, Any]) -> list[str]:
        t = re.sub(r"[^0-9a-z가-힣]", "", p["title"].lower())
        return [k for k in (p["doi"], p["pmid"] and "pmid:" + p["pmid"], len(t) >= 25 and "t:" + t) if k]

    flat = [g[i] for i in range(max((len(g) for g in groups), default=0)) for g in groups if i < len(g)]
    for p in flat:  # 한 곳에서라도 철회로 나오면 다른 곳의 같은 논문도 뺀다
        if p["retracted"]:
            retracted_keys.update(keys(p))
            dropped.add(p["doi"] or p["pmid"] or p["title"])
    for p in flat:
        ks = keys(p)
        if p["retracted"] or any(k in retracted_keys for k in ks):
            continue
        text = f"{p['title']} {p['abstract']} {p['journal']}".lower()
        hits = sum(1 for t in terms if word[t].search(text))
        if terms and hits < (need if p["abstract"] else need_bare):
            continue
        same = next((index[k] for k in ks if k in index), None)
        if same is None:
            row = dict(p, found_in=list(p["found_in"]), _hits=hits)
            rows.append(row)
        else:
            row = same
            _fold(row, p)
        for k in ks:
            index.setdefault(k, row)
    rows.sort(key=lambda r: -r.pop("_hits"))   # 검색어를 많이 담은 순, 같으면 각 서비스의 순위
    # 초록이 있는 것을 먼저, 제목만 있는 것은 뒤에 (삼분의 일까지)
    full = [r for r in rows if r["abstract"]]
    bare = [r for r in rows if not r["abstract"]]
    keep_bare = min(len(bare), max(limit - len(full), limit // 3))
    return full[:limit - keep_bare] + bare[:keep_bare], len(dropped)


def _fold(row: dict[str, Any], other: dict[str, Any]) -> None:
    """같은 논문의 두 기록. 심사를 거친 출판 기록을 기준으로 빈칸만 채운다.
    출판 기록에 초록이 없어 심사 전 원고의 초록을 쓰면 그 사실을 남긴다."""
    found = list(dict.fromkeys(row["found_in"] + other["found_in"]))
    main, sub = (row, other) if row["peer_reviewed"] or not other["peer_reviewed"] else (other, row)
    merged = dict(main)
    for k, v in sub.items():
        if merged.get(k) in ("", None) and v not in ("", None):
            merged[k] = v
    if main["peer_reviewed"] and not sub["peer_reviewed"] and not main["abstract"] and sub["abstract"]:
        merged["abstract_from_preprint"] = True
    merged["found_in"] = found
    if "_hits" in row:
        merged["_hits"] = row["_hits"]
    row.clear()
    row.update(merged)


# ---------------------------------------------------------------- 요청
class PublicSources:
    def __init__(self, http: Callable[[], Any], sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self._http = http            # httpx.AsyncClient 를 돌려주는 함수 (필요할 때 만든다)
        self._sleep, self._clock = sleep, clock
        self._next: dict[str, float] = {}
        self._locks: dict[tuple[int, str], asyncio.Lock] = {}

    async def _get(self, base: str, params: dict[str, Any], path: str = "") -> Any:
        gap = MIN_INTERVAL_S.get(base, 0)
        if not gap:
            r = await self._http().get(base + path, params=params)
        else:
            lock = self._locks.setdefault((id(asyncio.get_running_loop()), base), asyncio.Lock())
            async with lock:
                for attempt in (0, 1):
                    wait = self._next.get(base, 0.0) - self._clock()
                    if wait > 0:
                        await self._sleep(wait)
                    try:
                        r = await self._http().get(base + path, params=params)
                    finally:
                        self._next[base] = self._clock() + gap * (attempt + 1)
                    if r.status_code not in (429, 503) or attempt:
                        break
                    self._next[base] = self._clock() + gap * 3      # 한 번만, 더 쉬었다가 다시
        if r.status_code == 404 and base == OPENFDA:
            return None              # openFDA 는 결과 없음을 404 로 답한다
        r.raise_for_status()
        return r

    # -------------------------------------------------------- 논문
    async def _crossref(self, query: str, n: int) -> list[dict[str, Any]]:
        r = await self._get(CROSSREF, {"query.bibliographic": " ".join(query_terms(query)), "rows": n,
                                       "filter": "type:journal-article,type:proceedings-article"})
        return parse_crossref(r.json())

    async def _europe_pmc(self, query: str, n: int) -> list[dict[str, Any]]:
        terms = query_terms(query, 4)
        for k in dict.fromkeys((len(terms), max(2, len(terms) - 1))):
            q = " AND ".join(f'TITLE_ABS:"{t}"' for t in terms[:k])
            r = await self._get(EUROPE_PMC, {"query": f"({q})", "format": "json", "resultType": "core", "pageSize": n})
            rows = parse_europe_pmc(r.json())
            if rows:
                return rows
        return []

    async def _arxiv(self, query: str, n: int) -> list[dict[str, Any]]:
        q = " AND ".join(f'all:"{t}"' for t in query_terms(query, 3))
        return parse_arxiv((await self._get(ARXIV, {"search_query": q, "max_results": n, "sortBy": "relevance"})).text)

    async def papers(self, query: str, limit: int = 5) -> dict[str, Any]:
        limit = max(1, min(int(limit), 10))
        if not query_terms(query):
            return {"items": [], "notices": ["논문 검색어에 영문 낱말이 없어 검색하지 않음"]}
        groups, notices = await self._all({"Crossref": self._crossref(query, limit * 2),
                                           "Europe PMC": self._europe_pmc(query, limit * 2),
                                           "arXiv": self._arxiv(query, limit)}, "논문 검색")
        items, dropped = merge_papers([g for g in groups if g], query, limit)
        # 다른 곳에만 있던 논문도 Crossref 철회 기록(Retraction Watch 포함)으로 한 번 더 본다
        unchecked = [p["doi"] for p in items if p["doi"] and "Crossref" not in p["found_in"]
                     and not p["doi"].startswith("10.48550/")]
        bad, checked = await self.retracted_dois(unchecked)
        if bad:
            dropped += len(bad)
            items = [p for p in items if p["doi"] not in bad]
        if not checked:
            notices.append("일부 논문의 철회 여부를 Crossref 에서 확인하지 못함")
        if dropped:
            notices.append(f"철회된 논문 · 철회와 정정 공지 {dropped}건을 검색 결과에서 제외함")
        for p in items:
            p.pop("retracted", None)
        return {"items": items, "notices": notices}

    async def retracted_dois(self, dois: Iterable[str]) -> tuple[set[str], bool]:
        """(철회된 DOI, 확인했는지). 확인에 실패해도 검색은 막지 않는다."""
        want = [d for d in dict.fromkeys(norm_doi(x) for x in dois) if d and "," not in d][:20]
        if not want:
            return set(), True
        try:
            r = await asyncio.wait_for(self._get(CROSSREF, {"filter": ",".join("doi:" + d for d in want),
                                                            "rows": len(want)}), RETRACTION_TIMEOUT_S)
            works = (r.json().get("message") or {}).get("items") or []
        except Exception as exc:  # noqa: BLE001
            log.warning("철회 여부 확인 실패: %s", type(exc).__name__)
            return set(), False
        return {norm_doi(w.get("DOI")) for w in works if crossref_retracted(w)}, True

    async def _all(self, jobs: dict[str, Awaitable[Any]], what: str) -> tuple[list[Any], list[str]]:
        results = await asyncio.gather(*[asyncio.wait_for(j, SOURCE_TIMEOUT_S) for j in jobs.values()],
                                       return_exceptions=True)
        out, failed = [], []
        for name, res in zip(jobs, results):
            if isinstance(res, asyncio.CancelledError):
                raise res
            if isinstance(res, BaseException):
                log.warning("%s 실패(%s): %s", what, name, type(res).__name__)
                failed.append(name)
                out.append(None)
            else:
                out.append(res)
        if len(failed) == len(jobs):
            raise PublicSourceError(f"{what}: {', '.join(failed)} 가 모두 답하지 않음")
        return out, [f"{what}에서 {name} 가 답하지 않아 그 결과가 빠짐" for name in failed]

    # -------------------------------------------------------- 미국 FDA
    async def _fda(self, path: str, search: str, **params: Any) -> list[dict[str, Any]]:
        r = await self._get(OPENFDA, {"search": search, **params}, f"/{path}.json")
        return [] if r is None else list(r.json().get("results") or [])

    async def _classes(self, terms: list[str]) -> list[dict[str, Any]]:
        for k in range(len(terms), 0, -1):   # 낱말을 모두 담은 분류가 없으면 뒤에서부터 줄인다
            rows = await self._fda("classification", "device_name:(" + " AND ".join(f'"{t}"' for t in terms[:k]) + ")", limit=5)
            if rows or k == 1:
                return rows
        return []

    async def fda_devices(self, query: str, limit: int = 8) -> dict[str, Any]:
        """제품 분류 → 그 제품코드의 최근 510(k) · 리콜 · 이상사례 신고 건수."""
        limit = max(1, min(int(limit), 12))
        terms = query_terms(query, 4)
        if not terms:
            return {"items": [], "notices": ["FDA 검색어에 영문 기기 명칭이 없어 검색하지 않음"]}
        try:
            classes = await asyncio.wait_for(self._classes(terms), SOURCE_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001
            raise PublicSourceError(f"openFDA 가 답하지 않음 ({type(exc).__name__})") from exc
        classes = [c for c in classes if re.fullmatch(r"[A-Z0-9]{3}", str(c.get("product_code") or ""))][:3]
        items = [fda_class_item(c) for c in classes]
        if not classes:
            return {"items": [], "notices": [f"FDA 제품 분류에서 '{' '.join(terms)}' 에 맞는 이름을 찾지 못함"]}
        codes = [c["product_code"] for c in classes]
        any_code = "product_code:(" + " OR ".join(f'"{c}"' for c in codes) + ")"
        event_q = f'device.device_report_product_code:"{codes[0]}"'
        try:
            (k510, recalls, events), notices = await self._all({
                "510(k)": self._fda("510k", any_code, sort="decision_date:desc", limit=3),
                "리콜": self._fda("recall", any_code, sort="event_date_initiated:desc", limit=3),
                "이상사례": self._fda("event", event_q, count="event_type.exact"),
            }, "FDA 검색")
        except PublicSourceError as exc:     # 분류는 읽었으므로 그것만이라도 돌려준다
            return {"items": items[:limit], "notices": [str(exc)]}
        items += [fda_510k_item(r) for r in k510 or [] if r.get("k_number")]
        items += [fda_recall_item(r) for r in recalls or [] if r.get("cfres_id") or r.get("product_res_number")]
        if events:
            items.append(fda_event_item(codes[0], events, event_q))
            notices.append(MAUDE_CAUTION)
        return {"items": items[:limit], "notices": notices}


_CLASS_KO = {"1": "1등급(일반 관리)", "2": "2등급(일반 · 특별 관리)", "3": "3등급(일반 관리 · 시판 전 승인)",
             "U": "미분류", "N": "분류 안 됨", "F": "HDE"}
_SUBMISSION_KO = {"1": "510(k)", "2": "PMA", "3": "FDA 문의", "4": "510(k) 면제"}
_CDRH = "https://www.accessdata.fda.gov/scripts/cdrh/cfdocs"


def fda_class_item(c: dict[str, Any]) -> dict[str, Any]:
    code, cls = c["product_code"], str(c.get("device_class") or "")
    reg = str(c.get("regulation_number") or "")
    parts = [f"FDA product code {code}", f"device class {cls} ({_CLASS_KO.get(cls, cls or '미상')})",
             f"21 CFR {reg}" if reg else "",
             f"제출 유형 {_SUBMISSION_KO.get(str(c.get('submission_type_id') or ''), '미상')}",
             f"심사 분야 {c.get('medical_specialty_description') or c.get('medical_specialty') or '미상'}",
             clean_text(c.get("definition"), 400)]
    return {"kind": "classification", "title": f"FDA 제품 분류 {code}: {clean_text(c.get('device_name'), 200)}",
            "content": " · ".join(p for p in parts if p), "url": f"{_CDRH}/cfPCD/classification.cfm?ID={code}"}


def _date(v: Any) -> str:
    s = re.sub(r"\D", "", str(v or ""))
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 else ""


def fda_510k_item(r: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "510k", "title": f"FDA 510(k) {r['k_number']}: {clean_text(r.get('device_name'), 200)}",
            "content": f"{r['k_number']} · 신청사 {clean_text(r.get('applicant'), 120)} · 결정일 {_date(r.get('decision_date')) or '미상'} · "
                       f"{clean_text(r.get('decision_description'), 120) or '결정 내용 미상'} · 제품코드 {r.get('product_code') or '미상'}",
            "url": f"{_CDRH}/cfPMN/pmn.cfm?ID={r['k_number']}"}


def fda_recall_item(r: dict[str, Any]) -> dict[str, Any]:
    rid = str(r.get("cfres_id") or "")
    return {"kind": "recall", "title": f"FDA 리콜 {r.get('product_res_number') or rid}: {clean_text(r.get('product_description'), 160)}",
            "content": f"회사 {clean_text(r.get('recalling_firm'), 120) or '미상'} · 시작 {_date(r.get('event_date_initiated')) or '미상'} · "
                       f"상태 {clean_text(r.get('recall_status'), 60) or '미상'} · 사유 {clean_text(r.get('reason_for_recall'), 400) or '미상'} · "
                       f"원인 {clean_text(r.get('root_cause_description'), 120) or '미상'}",
            "url": f"{_CDRH}/cfRES/res.cfm?ID={rid}" if rid else f"{_CDRH}/cfRES/res.cfm"}


def fda_event_item(code: str, rows: list[dict[str, Any]], search: str) -> dict[str, Any]:
    counts = " · ".join(f"{clean_text(r.get('term'), 40)} {int(r.get('count') or 0)}건" for r in rows[:6])
    return {"kind": "event", "title": f"FDA 이상사례 신고 건수(MAUDE) 제품코드 {code}",
            "content": f"{counts} · {MAUDE_CAUTION}",
            "url": f"{OPENFDA}/event.json?search={search.replace(chr(34), '%22')}&count=event_type.exact"}
