"""Engine 4.2.0 · 소규모 검색 · 순위 융합 공용 도구 (모델 호출 없음, 외부 형태소 분석기 없음).

- 한글 음절 2-gram + 영문 · 숫자 토큰화: 「방수를」 같은 조사 · 어미가 붙은 질의도 「방수」 와 맞는다.
- BM25 (Robertson · Zaragoza): 후보 목록 안에서 IDF 를 계산하는 말뭉치 독립형. 수백 건 이하에서 즉시 계산.
- 가중 Reciprocal Rank Fusion (Cormack · Clarke · Büttcher, SIGIR 2009): 척도가 다른 순위 목록을 Σ w / (k + rank) 로 합친다.
- 문서 다양성 우선 정렬 (MMR 의 단순형, Carbonell · Goldstein 1998): 한 문서가 상위를 독점하지 않게 하되 결과 개수는 줄이지 않는다.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Callable, Hashable, Iterable, Sequence, TypeVar

T = TypeVar("T")

_WORD = re.compile(r"[0-9a-z가-힣]+(?:[._\-][0-9a-z가-힣]+)*")
_HANGUL = re.compile(r"[가-힣]")

RRF_K = 60


def tokenize(text: str) -> list[str]:
    """한글 어절은 음절 2-gram (1음절 어절은 그대로), 영문 · 숫자 · 단위 토큰은 2자 이상 통째로."""
    out: list[str] = []
    for w in _WORD.findall((text or "").lower()):
        if _HANGUL.search(w):
            # 한글과 영문 · 숫자가 섞인 어절(예: 「vcsel패치」)은 각각 분리해 처리한다
            for part in re.findall(r"[가-힣]+|[0-9a-z]+(?:[._\-][0-9a-z]+)*", w):
                if _HANGUL.match(part):
                    if len(part) == 1:
                        out.append(part)
                    else:
                        out.extend(part[i:i + 2] for i in range(len(part) - 1))
                elif len(part) >= 2:
                    out.append(part)
        elif len(w) >= 2:
            out.append(w)
    return out


def bm25_scores(query: str, docs: Sequence[str], *, k1: float = 1.2, b: float = 0.75) -> list[float]:
    """docs 각각에 대한 BM25 점수. IDF 는 이 docs 목록 안에서 계산한다 (Lucene 식 +1 로 음수 방지)."""
    q_terms = list(dict.fromkeys(tokenize(query)))
    if not q_terms or not docs:
        return [0.0] * len(docs)
    toks = [tokenize(d) for d in docs]
    n = len(docs)
    avgdl = (sum(len(t) for t in toks) / n) or 1.0
    df: Counter[str] = Counter()
    for t in toks:
        df.update(set(t) & set(q_terms))
    idf = {q: math.log(1.0 + (n - df[q] + 0.5) / (df[q] + 0.5)) for q in q_terms}
    out: list[float] = []
    for t in toks:
        tf = Counter(t)
        dl = len(t) or 1
        s = 0.0
        for q in q_terms:
            f = tf.get(q, 0)
            if f:
                s += idf[q] * f * (k1 + 1.0) / (f + k1 * (1.0 - b + b * dl / avgdl))
        out.append(s)
    return out


def query_coverage(query: str, text: str) -> float:
    """질의 토큰 중 본문에 나온 비율 [0, 1]. 2-gram 기준이라 조사가 붙어도 부분 일치를 센다."""
    q = set(tokenize(query))
    if not q:
        return 0.0
    d = set(tokenize(text))
    return len(q & d) / len(q)


def rrf_fuse(ranked_lists: Iterable[tuple[Sequence[Hashable], float]], *, k: int = RRF_K) -> dict[Hashable, float]:
    """가중 RRF. ranked_lists: (순위대로 정렬된 id 목록, 가중치) 들. 반환: id → 융합 점수."""
    fused: dict[Hashable, float] = {}
    for ids, w in ranked_lists:
        for rank, item in enumerate(ids, start=1):
            fused[item] = fused.get(item, 0.0) + float(w) / (k + rank)
    return fused


def rank_by(items: Sequence[T], score: Callable[[T], float], *, keep_zero: bool = False) -> list[T]:
    """점수 내림차순(동점은 원래 순서) 정렬. keep_zero=False 면 0 이하 점수는 뺀다."""
    pairs = [(score(x), i, x) for i, x in enumerate(items)]
    if not keep_zero:
        pairs = [p for p in pairs if p[0] > 0]
    pairs.sort(key=lambda p: (-p[0], p[1]))
    return [p[2] for p in pairs]


def diverse_top(items: Sequence[T], limit: int, group: Callable[[T], Any], *, per_group: int = 2) -> list[T]:
    """이미 정렬된 items 에서 그룹(문서)당 per_group 개까지 먼저 채우고, 남는 자리는 나머지로 순서대로 채운다."""
    limit = max(0, int(limit))
    first: list[T] = []
    rest: list[T] = []
    counts: Counter[Any] = Counter()
    for x in items:
        g = group(x)
        if counts[g] < per_group and len(first) < limit:
            counts[g] += 1
            first.append(x)
        else:
            rest.append(x)
    return (first + rest)[:limit]
