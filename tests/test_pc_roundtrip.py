import pytest

from core.tool_roundtrip import digest
from .test_connect import accounts, auth, claim, issue, ME, PC
from .test_v092 import KIM_H, LEE_H

PROJECT = "roundtrip-test"
ROUTE = f"/api/projects/{PROJECT}/files"
WORKER = PC + "/files"


@pytest.fixture
def flow(accounts, monkeypatch):
    client, engine = accounts
    monkeypatch.setenv("RDAX_TOOL_ROUNDTRIP", "on")
    engine.bb.get_project(PROJECT)
    outputs = engine.bb.project_dir(PROJECT) / "outputs"
    outputs.mkdir(exist_ok=True)
    path = outputs / "main.c"
    path.write_bytes(b"int ready;\n")
    token = claim(client, issue(client)).json()["token"]
    code = client.post(ME + "/pair", headers=LEE_H).json()["code"]
    other_token = claim(client, code).json()["token"]
    return client, engine, path, auth(token), auth(other_token)


def queue(client, path, auth_headers):
    result = client.post(f"{ROUTE}/{digest(path.name.encode())}/open-on-pc", headers=KIM_H)
    assert result.status_code == 200, result.text
    job = client.post(WORKER + "/pending", headers=auth_headers).json()
    assert job["revision"] == result.json()["revision"]
    return job


def test_pc_edit_is_a_separate_revision_and_device_bound(flow):
    client, _, path, device, other = flow
    base = path.read_bytes()
    job = queue(client, path, device)
    assert client.post(WORKER + "/pending", headers=other).json() == {}
    url = f"{WORKER}/{job['ticket']}"
    assert client.post(url+"/download", headers=other).status_code == 410
    assert client.post(url+"/download", headers=device).content == base
    assert client.post(url+"/download", headers=device).status_code == 410
    uploaded = b"int ready = 1;\n"
    params = {"base_sha256": digest(base)}
    for _ in range(2):
        r = client.post(url+"/revision",headers=device,params=params,content=uploaded)
        assert r.status_code == 200, r.text
        assert not r.json()["conflict"]
    assert client.post(url+"/revision",headers=device,params=params,content=b"changed").status_code == 409
    revs = client.get(ROUTE+"/revisions",headers=KIM_H).json()
    assert len(revs) == 1
    get = f"{ROUTE}/revisions/{job['revision']}/download"
    assert client.get(get,headers=LEE_H).status_code in (403,404)
    assert client.get(get,headers=KIM_H).content == uploaded
    assert path.read_bytes() == base


def test_pc_edit_conflict_and_permission_revocation(flow):
    client, engine, path, device, _ = flow
    job = queue(client, path, device)
    endpoint = f"{WORKER}/{job['ticket']}"
    assert client.post(endpoint+"/download",headers=device).status_code == 200
    engine.ops.set_project_private(PROJECT, True)
    params = {"base_sha256": job["sha256"]}
    assert client.post(endpoint+"/revision",headers=device,params=params,content=b"x").status_code == 403
    engine.ops.set_project_private(PROJECT, False)
    path.write_bytes(b"another editor")
    assert client.post(endpoint+"/revision",headers=device,params=params,content=b"x").json()["conflict"]
    assert path.read_bytes() == b"another editor"


def test_unsupported_files_and_decline(flow):
    client, _, path, device, _ = flow
    bad = path.with_name("payload.cmd")
    bad.write_text("ignored")
    assert client.post(f"{ROUTE}/{digest(bad.name.encode())}/open-on-pc",headers=KIM_H).status_code == 404
    job = queue(client,path,device)
    assert client.post(f"{WORKER}/{job['ticket']}/decline",headers=device).status_code == 200
    assert client.post(WORKER+"/pending",headers=device).json() == {}


def test_kicad_candidate_waits_for_approval_and_marks_dependent_sim_stale(settings):
    from contextlib import closing

    from core.design_ir import DesignIR
    from core.tool_roundtrip import approve, net_changes, propose

    settings.ensure_dirs()
    baseline = '(export (components (comp (ref "R1") (value "10k"))))'
    changes = net_changes(baseline, baseline.replace("10k", "22k"))
    with closing(DesignIR(settings.db_path)) as ir:
        ir.upsert_node(PROJECT,"ecad:Part:R1","Part",{"value":"10k"},epistemic_state="verified")
        ir.upsert_node(PROJECT,"sim1","SimCase",{"id":"case1"})
        ir.upsert_node(PROJECT,"sim2","SimCase",{"id":"case2"})
        ir.add_edge(PROJECT,"ecad:Part:R1","CONSTRAINS","sim1")
        propose(ir,PROJECT,"test",changes)
        assert ir.get_node(PROJECT,"revision:test:0")["epistemic_state"]=="unconfirmed"
        assert ir.get_node(PROJECT,"ecad:Part:R1")["payload"]["value"]=="10k"
        approve(ir,PROJECT,"test",0,"reviewer")
        propose(ir,PROJECT,"test",changes)
        assert ir.get_node(PROJECT,"revision:test:0")["epistemic_state"]=="verified"
        assert ir.get_node(PROJECT,"ecad:Part:R1")["payload"]["value"]=="22k"
        assert ir.get_node(PROJECT,"sim1")["status"]=="stale"
        assert ir.get_node(PROJECT,"sim2")["status"]=="active"


def test_roundtrip_lab_uses_original_limits(tmp_path):
    import json

    from openpyxl import load_workbook

    from core.tool_roundtrip import compare
    from core.materials import META_SHEET
    from .test_core_pr1_verdicts import _filled_xlsx

    original = _filled_xlsx(tmp_path,[],approved=True).read_bytes()
    modified = _filled_xlsx(tmp_path,[90,91,92],approved=True)
    verified = compare(".xlsx",original,modified.read_bytes())["lab"]
    assert any(row["verdict"]=="PASS" for row in verified["measurements"])
    book = load_workbook(modified)
    raw = json.loads(book[META_SHEET]["B1"].value)
    raw["limits_approved"] = False
    book[META_SHEET]["B1"] = json.dumps(raw)
    book.save(modified)
    book.close()
    result = compare(".xlsx",original,modified.read_bytes())["lab"]
    assert result["status"] == "INDETERMINATE"
    assert not any(row["verdict"]=="PASS" for row in result["measurements"])


def test_revision_preserved_when_original_removed(flow):
    client, _, path, device, _ = flow
    job = queue(client, path, device)
    url = f"{WORKER}/{job['ticket']}"
    assert client.post(url+"/download",headers=device).status_code == 200
    path.unlink()
    params = {"base_sha256":job["sha256"]}
    assert client.post(url+"/revision",headers=device,params=params,content=b"edited").json()["conflict"]
    assert client.get(f"{ROUTE}/revisions/{job['revision']}/download",headers=KIM_H).content == b"edited"
