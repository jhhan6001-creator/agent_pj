"""두 글에서 달라진 말만 가려낸다 (변경 이력의 긴 글, 4.29.0 ADR 049).

조각은 (종류, 글) 이고 종류는 same 그대로 · del 지운 말 · add 새로 쓴 말이다. del 을 빼고 이으면 새 글이 된다.
"""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Iterable

Piece = tuple[str, str]

_END = r"[.,;:!?…)\]}」』”’\"']"  # 낱말 끝에 붙는 부호. 「정한다」 를 「정한다. 그리고 …」 로 고치면 덧붙인 곳만 달라진 것이다
_TOKEN = re.compile(rf"{_END}+\s*|\S+?(?={_END}*(?:\s|$))\s*|^\s+")
MAX_PAIRS = 100_000   # 견줄 짝(같은 낱말끼리)의 수. 넘으면 시간이 오래 걸려 달라진 가운데를 통째로 바뀐 것으로 본다
MIN_SAME = 0.25       # 그대로인 말이 이보다 적으면 새로 쓴 글이다: 섞지 않고 앞 글 · 뒤 글로 나눈다
EDGE = 48             # 간추릴 때 달라진 곳 앞뒤로 남기는 글자
BRIEF = {"del": 90, "add": 400}  # 간추릴 때 달라진 말에서 남기는 글자. 지운 말이 길어도 새 말이 함께 보이게 한다


def _keys(tokens: list[str]) -> list[str]:
    """견줄 때 쓰는 값. 부호는 앞 낱말까지 같아야 같은 것으로 본다."""
    bare = [t.strip() for t in tokens]
    return [f"{bare[i - 1]}\0{t}" if i and re.fullmatch(rf"{_END}+", t) else t for i, t in enumerate(bare)]


@lru_cache(maxsize=128)
def word_diff(before: str, after: str) -> tuple[Piece, ...]:
    """낱말 단위로 견준다. 띄어쓰기와 줄바꿈만 다른 곳은 그대로인 것으로 본다."""
    a, b = _TOKEN.findall(before), _TOKEN.findall(after)
    x, y = _keys(a), _keys(b)
    short = min(len(x), len(y))
    head = next((i for i in range(short) if x[i] != y[i]), short)
    tail = next((i for i in range(short - head) if x[-1 - i] != y[-1 - i]), short - head)
    end_a, end_b = len(x) - tail, len(y) - tail
    out: list[list[str]] = []

    def push(kind: str, tokens: Iterable[str]) -> None:
        text = "".join(tokens)
        if not text:
            return
        if out and out[-1][0] == kind:
            out[-1][1] += text
        else:
            out.append([kind, text])

    push("same", b[:head])
    seen = Counter(y[head:end_b])
    if sum(seen[t] for t in x[head:end_a]) > MAX_PAIRS:
        steps = [("replace", head, end_a, head, end_b)]
    else:
        steps = [(tag, i1 + head, i2 + head, j1 + head, j2 + head) for tag, i1, i2, j1, j2 in
                 SequenceMatcher(None, x[head:end_a], y[head:end_b], autojunk=False).get_opcodes()]
    for tag, i1, i2, j1, j2 in steps:
        if tag == "equal":
            push("same", b[j1:j2])
        else:
            push("del", a[i1:i2])
            push("add", b[j1:j2])
    push("same", b[end_b:])
    same = sum(len(text) for kind, text in out if kind == "same")
    if before and after and same < MIN_SAME * max(len(before), len(after)):
        return ("del", before), ("add", after)
    return tuple((kind, text) for kind, text in out)


def brief(pieces: Iterable[Piece]) -> tuple[list[Piece], bool]:
    """달라진 곳과 그 앞뒤만 남긴다. 줄인 곳은 … 로 표시하고, 줄인 것이 있는지도 알려 준다."""
    rows, hidden = list(pieces), False
    for i, (kind, text) in enumerate(rows):
        if kind == "same" and len(text) > 2 * EDGE + 8:
            left = text[:EDGE].rstrip() if i else ""
            right = text[-EDGE:].lstrip() if i < len(rows) - 1 else ""
            rows[i], hidden = (kind, f"{left} … {right}"), True
        elif kind != "same" and len(text) > BRIEF[kind] + 8:
            rows[i], hidden = (kind, text[:BRIEF[kind]].rstrip() + "… "), True
    return rows, hidden
