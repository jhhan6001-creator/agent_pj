import asyncio
from openpyxl import Workbook
from core.materials import compare, measurements
from core.slack_ingest import SlackIngestService
from .test_v35_collab_dialog_links import client, H, KIM


def upload(client, n):
    r = client.post("/api/projects/p_tooth/inputs", headers=H[KIM],
                    files={"file": ("temp.csv", f"온도(℃),전압(V)\n{n},1.5\n".encode(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


def test_cross_channel(client, tmp_path):
    store = client.engine.collab
    x = tmp_path / "last.xlsx"
    wb = Workbook()
    wb.active.append(["온도(°C)"])
    wb.active.append([43.1])
    wb.save(x)
    wb.close()
    asyncio.run(SlackIngestService(client.engine).ingest_files_and_urls("p_tooth", file_paths=[x]))
    item = upload(client, 41.8)
    assert item["category"] == "test_data"
    assert item["material"]["measurements"]["온도 (°C)"]["cell"] == "CSV!A2"
    assert store.materials("other") == []
    msg, options = compare(store.materials("p_tooth"), "")
    assert "-1.3" in msg and "Sheet!A2" in msg and not options
    assert "41.8" in store.inputs_prompt_block("p_tooth")
    r = client.post("/api/copilot/chat", headers=H[KIM],
                    json={"message": "측정값 비교", "view_context": {"project_id": "p_tooth"}})
    assert "-1.3" in r.text
    assert client.delete("/api/projects/p_tooth/inputs/" + item["id"], headers=H[KIM]).is_success
    assert len(store.materials("p_tooth")) == 1


def test_choice_is_stable(client):
    for n in [1, 2, 3, 3]:
        upload(client, n)
    rows = client.engine.collab.materials("p_tooth")
    assert len(rows) == 3
    _, options = compare(rows, "")
    assert len(options) == 2
    upload(client, 10)
    answer, _ = compare(client.engine.collab.materials("p_tooth"), options[1]["prompt"])
    assert "+2" in answer
    assert "다시 확인" in compare([], options[1]["prompt"])[0]


def test_no_guessing(tmp_path):
    p = tmp_path / "result.csv"
    for data in ("t\n1", "t(V)\n1\n2", "t(V),t(V)\n1,2", "t(V)\n=1+1"):
        p.write_text(data)
        assert not measurements(p)


def test_web_evidence_not_assumed_verified(client):
    item = upload(client, 38.2)
    refs = client.engine._shared_evidences("p_tooth")
    row = next(r for r in refs if r["source_ref"] == item["url_path"])
    assert "38.2" in row["quantitative_data"] and not row["verified_by_sub_verifier"]
    client.delete("/api/projects/p_tooth/inputs/" + item["id"], headers=H[KIM])
    assert row not in client.engine._shared_evidences("p_tooth")


def test_no_automatic_vision_billing(client):
    calls = client.engine.llm.calls
    count = len(calls)
    r = client.post("/api/projects/p_tooth/inputs", headers=H[KIM],
                    files={"file": ("plot.png", b"example", "image/png")})
    assert r.json()["material"]["status"] == "unread"
    assert len(calls) == count
