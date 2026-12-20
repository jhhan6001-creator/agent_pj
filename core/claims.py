"""Bind technical claims to permitted, versioned PDF evidence. No LLM in verification."""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from contextlib import closing
from decimal import Decimal, DecimalException

from .fts_index import FtsIndex, Viewer
from .pdf_anchors import enabled, QTY
from .schemas import ClaimLLM
from .units import parse_quantity


def _norm(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _similarity(a, b):
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a in b:
        return 1.0
    return difflib.SequenceMatcher(None, sorted(set(a.split())), sorted(set(b.split()))).ratio()


def resolve_claim(claim: ClaimLLM, anchors: list[dict]) -> dict:
    result = claim.model_dump()
    if not claim.source_doc:
        return {**result, "status": "no_source"}
    choices = []
    for a in anchors:
        if a["doc_id"] != claim.source_doc or abs(a["page"] - claim.source_page) > 1:
            continue
        if claim.value and not a.get("value"):
            continue
        if not claim.value and a["kind"] != "line":
            continue
        text = a.get("context", a["text"])
        col = a.get("column", "")
        if col:
            text = " ".join(a[k] for k in ("param", "symbol", "condition", "column", "value", "unit"))
        if claim.column and claim.column != col:
            continue
        if claim.condition and _norm(claim.condition) not in _norm(text):
            continue
        if claim.param and _norm(claim.param) not in _norm(text):
            continue
        if claim.quote:
            sim = _similarity(claim.quote, text)
            if sim < 0.8:
                continue
        elif claim.param and claim.value:
            sim = 1.0
        else:
            continue
        # Never cherry-pick a nearby number matching the generated value.
        hit = int(bool(claim.quote and a.get("value") and a["value"] in claim.quote))
        score = (sim, hit, int(a["page"] == claim.source_page), int(col == "typ"))
        choices.append((score, a))
    if not choices:
        return {**result, "status": "quote_not_found"}
    score, a = max(choices, key=lambda v: v[0])
    if any((x.get("value"), x.get("unit")) != (a.get("value"), a.get("unit"))
           for s, x in choices if s == score):
        return {**result, "status": "quote_not_found"}
    result.update(anchor_id=a["anchor_id"], page=a["page"], bbox=a["bbox"],
                  original=a.get("value", a["text"]), original_unit=a.get("unit", ""))
    if not claim.value:
        return {**result, "status": "match"}
    try:
        src = parse_quantity(a["value"], a["unit"])
        dst = parse_quantity(claim.value, claim.unit)
        if not src or not dst or src.unit.dimension != dst.unit.dimension:
            return {**result, "status": "unit_incompatible"}
        ok = abs(dst.value - src.value) <= Decimal(".01") * abs(src.value)
        return {**result, "status": "match" if ok else "mismatch"}
    except DecimalException:
        return {**result, "status": "unit_incompatible"}


def record_claims(db, artifact, claims, allowed_docs):
    if not enabled() or (not claims and not any(QTY.search(str(v)) for v in artifact.summary.key_metrics.values())):
        return
    rows = []
    with closing(FtsIndex(db)) as fts:
        for claim in claims:
            doc = claim.source_doc
            src = fts.pdf_source(doc, Viewer.agent(), artifact.project_id) if doc in allowed_docs else None
            if src:
                anchors = [a for p in range(max(1, claim.source_page - 1), claim.source_page + 2)
                           for a in fts.pdf_page(src["source_id"], p)]
                row = resolve_claim(claim, anchors)
                row["sha"] = src["content_sha256"]
            else:
                row = {**claim.model_dump(), "status": "no_source"}
            rows.append(row)
        if rows:
            with fts._conn:
                fts._conn.execute("INSERT OR REPLACE INTO pdf_claims VALUES(?,?,?)",
                                  (artifact.artifact_id, artifact.project_id, json.dumps(rows)))
            artifact.verification.update(
                claims=True, sources=all(r["status"] not in ("no_source", "quote_not_found") for r in rows),
                anchor_results=[r["status"] for r in rows], anchor_ids=[r.get("anchor_id", "") for r in rows])
        metrics = artifact.summary.key_metrics
        missing = [k for k, v in metrics.items() if QTY.search(str(v))
                   and not any(r["param"] == k and r["status"] == "match" for r in rows)]
        if missing:
            artifact.verification["metrics_without_source"] = missing
