"""Synthetic-only PDF, FTS, source visibility and deterministic citation checks."""
import hashlib

import pymupdf as pdf
import pytest

from core.claims import ClaimLLM, record_claims, resolve_claim
from core.pdf_anchors import extract_anchors, index_pdf
from .test_connect import accounts, KIM_H
from .test_core import _artifact


def datasheet():
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((20, 36), "Charge voltage 4.2 V")
        xs = range(20, 581, 80)
        for x in xs:
            page.draw_line((x, 60), (x, 110))
        for y in [60, 85, 110]:
            page.draw_line((20, y), (580, y))
        for y, row in [(78, ["Parameter", "Symbol", "Condition", "Min", "Typ", "Max", "Unit"]),
                       (103, ["Charge", "VCHG", "25 C", "4.1", "4.2", "4.35", "V"])]:
            for x, cell in zip(xs, row):
                page.insert_text((x + 2, y), cell, fontsize=9)
        doc.new_page()
        return doc.tobytes()


def claim(**kw):
    return ClaimLLM(**dict({"claim_id": "c1", "text": "Voltage is 4.2 V", "param": "Charge voltage",
                           "source_doc": "d1", "source_page": 1, "quote": "Charge voltage 4.2 V",
                           "value": "4.2", "unit": "V"}, **kw))


def test_pdf_anchors_stable():
    data = datasheet()
    rows = extract_anchors(data, "d1")
    assert rows == extract_anchors(data, "d1")
    assert {r["kind"] for r in rows} == {"line", "quantity", "cell", "needs_ocr"}
    q = next(r for r in rows if r["kind"] == "quantity")
    assert q["text"] == "4.2 V" and q["bbox"][0] > 40
    assert resolve_claim(claim(), rows)["status"] == "match"
    assert resolve_claim(claim(value="4200", unit="mV", source_page=2), rows)["status"] == "match"
    assert resolve_claim(claim(value="4.35"), rows)["status"] == "mismatch"
    assert resolve_claim(claim(unit="mA"), rows)["status"] == "unit_incompatible"
    assert resolve_claim(claim(quote="other"), rows)["status"] == "quote_not_found"
    assert resolve_claim(claim(source_doc=""), rows)["status"] == "no_source"
    row = claim(quote="", param="VCHG", column="max", condition="25 C")
    assert resolve_claim(row, rows)["original"] == "4.35"
    assert resolve_claim(row, rows)["status"] == "mismatch"
    row.column = "typ"
    assert resolve_claim(row, rows)["status"] == "match"
    row.condition = "95 C"
    assert resolve_claim(row, rows)["status"] == "quote_not_found"


def test_pdf_api(accounts, tmp_path, monkeypatch):
    c, engine = accounts
    engine.bb.get_project("p1", "P1")
    fts = c.app.state.reference_vault.fts
    data = datasheet()
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(data)
    src = fts.register_source(content_sha256=hashlib.sha256(data).hexdigest(), original_filename=path.name,
                              doc_id="d1", project_id="p1", tier="project")
    sid = src["source_id"]
    fts.index_chunks(sid, [{"chunk_id": "a", "body": "Charge voltage 4.2 V", "page_no": 1}])
    index_pdf(fts, src, path)
    art = _artifact(engine.bb, content="Voltage is 4.2 V")
    record_claims(engine.settings.db_path, art, [claim()], {"d1"})
    assert art.verification["anchor_results"] == ["match"]
    url = f"/api/projects/p1/artifacts/{art.artifact_id}/claims"
    evidence = "/api/projects/p1/anchors?doc_id=d1&page=1"
    get = lambda u: c.get(u, headers=KIM_H)
    assert get(evidence).json()["anchors"]
    assert get(url).json()["claims"][0]["status"] == "match"
    r = get("/api/docs/d1/pdf")
    assert r.content == data and "private" in r.headers["cache-control"]
    assert get("/api/docs/d1/pdf?sha=stale").status_code == 409
    fts.set_visibility(sid, "lead_only")
    assert get("/api/docs/d1/pdf").status_code == 403
    assert get(evidence).status_code == 403
    assert get(url).json()["claims"] == [{"text": claim().text, "page": 1}]
    fts.set_visibility(sid, "team")
    monkeypatch.setenv("RDAX_CLAIMS", "off")
    assert get(url).json()["claims"] == []
    monkeypatch.delenv("RDAX_CLAIMS")
    fts.revoke([sid], purge=True)
    assert get("/api/docs/d1/pdf").status_code == 403
    assert not fts.pdf_page(sid, 1)


async def test_rag_anchor_ids(settings, tmp_path, monkeypatch):
    from mcp_servers.rag_server import RagService
    rag = RagService(settings)
    path = tmp_path / "charge.pdf"
    path.write_bytes(datasheet())

    async def plain(page, *args):
        return page.text, {}

    monkeypatch.setattr(rag, "_parse_page", plain)
    try:
        await rag.ingest_document(str(path), tier="project", project_id="p1")
        hits = await rag.search_knowledge("Charge voltage", "p1", include_test=True)
        assert hits and hits[0]["anchor_ids"]
        assert not await rag.search_knowledge("Charge voltage", "p2", include_test=True)
        await rag.ingest_document(str(path), tier="project", project_id="p1")
        again = await rag.search_knowledge("Charge voltage", "p1", include_test=True)
        assert hits[0]["anchor_ids"] == again[0]["anchor_ids"]
    finally:
        rag.close()
