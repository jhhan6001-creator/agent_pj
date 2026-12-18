from types import SimpleNamespace
from core.connect_jobs import Jobs
from core.ai_prefs import AiPrefs
from .test_connect import accounts, ME, KIM, KIM_H, LEE_H
from .test_v07 import CHAN, _ev
from .conftest import make_engine


def test_order(accounts, monkeypatch):
    c, e = accounts
    assert c.put(ME+"/priority", headers=KIM_H, json={"provider":"claude"}).is_success
    assert c.get(ME, headers=KIM_H).json()["priority"][0] == "claude"
    assert c.get(ME, headers=LEE_H).json()["priority"][0] == "codex"
    j = Jobs()
    j.ai = AiPrefs(e.settings.db_path)
    monkeypatch.setattr(j.ai, "logged_in_on", lambda *a: True)
    assert j.preferred("pc", SimpleNamespace(allowed=lambda *a: True), KIM) == "claude"
    assert j.preferred("pc", SimpleNamespace(allowed=lambda _, p: p=="codex"), KIM) == "codex"


def test_imap_fallback(accounts, monkeypatch):
    _, e = accounts
    m = e.mail
    monkeypatch.setattr(m, "_load_secret_account", lambda _: dict(imap_host="test", imap_port=993, mail_email=KIM, password=""))
    class Server:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def login(self, *args): pass
        def list(self): return "OK", [b'() "." "&vPSwuNO4ycDVaA-"']
        def select(self, folder, readonly): return ("NO" if readonly else "OK"), []
        def search(self, *args): return "OK", [b"1 2"]
        def fetch(self, ids, query):
            if query not in ("(RFC822.HEADER)", "(BODY.PEEK[])"):
                return "NO", []
            return "OK", [(b"", b"To: Jane <jane@example.org>\r\nContent-Type: text/html\r\n\r\nHi<br>Jane<br>Tel 010-1234-5678")]
    monkeypatch.setattr("core.mail_client.imaplib.IMAP4_SSL", lambda *a, **kw: Server())
    r = m.sync_contacts(KIM)
    assert r["scanned_messages"] and any(x["contact_email"] == "jane@example.org" for x in r["items"])
    assert "010-" in m.extract_signature_from_sent(KIM)["signature_text"]


async def test_research_to_design(settings):
    settings.incubation_mode = True
    e = make_engine(settings)
    await e.handle_event(_ev(CHAN, "GaN FET 발진회로 설계 및 검증 PoC 제안서 만들어줘"))
    assert not e.design_basis(CHAN)[0]
    await e.promote(CHAN, "", "1700000000.0001")
    basis, why = e.design_basis(CHAN)
    assert basis, why
    result = await e.design_from_research(CHAN, "web_test", "충전식 회로", basis.artifact_id)
    assert result.kind == "completed", result.message
    assert {"hw","fw","wbs"} <= {a.artifact_type for a in result.artifacts}
    assert not e.is_busy(CHAN)


def test_gps_and_design_permission(accounts):
    c, e = accounts
    pid = "p_gps"
    e.bb.get_project(pid, "GPS")
    rid = e.telemetry.start_run(pid, "t", {"intent_summary":"시험 보고", "subtasks":[]})
    e.telemetry.finish_run(rid, "completed")
    data = c.get(f"/api/projects/{pid}/flow", headers=KIM_H).json()
    assert data["last_run_status"] == "completed" and not data.get("running_since") and not data["busy"]
    assert c.post(f"/api/projects/{pid}/design", headers=KIM_H, json={"message":"충전 회로"}).status_code == 403


def test_mail_search_fallback():
    from core.mail_client import _mail_ids
    box = SimpleNamespace(search=lambda *args: ("NO", []))
    assert _mail_ids(box, [b"127"], 2) == [b"126", b"127"]


async def test_lead_design_endpoint(accounts):
    import asyncio
    c, e = accounts
    e.settings.incubation_mode = True
    e.bb.incubate_new_slack = True
    e.ops.upsert_user(KIM, role="lead")
    await e.handle_event(_ev(CHAN, "GaN FET 발진회로 설계 및 검증 PoC 제안서 만들어줘"))
    await e.promote(CHAN, "", "1700000000.0001")
    url = f"/api/projects/{CHAN}"
    before = c.get(url + "/flow", headers=KIM_H).json()
    assert before["design_ready"], before["design_reason"]
    research, _ = e.design_basis(CHAN)
    e.ops.set_artifact_meta(research.artifact_id, visibility="lead_only")
    assert not c.get(url + "/flow", headers=KIM_H).json()["design_ready"]
    assert c.post(url + "/design", headers=KIM_H, json={"message":"충전식 회로"}).status_code == 403
    e.ops.set_artifact_meta(research.artifact_id, visibility="team")
    response = c.post(url + "/design", headers=KIM_H, json={"message":"충전식 회로"})
    assert response.is_success, response.text
    for _ in range(100):
        await asyncio.sleep(0.05)
        data = c.get(url + "/flow", headers=KIM_H).json()
        if not data["busy"]:
            break
    assert not data["busy"] and data["last_run_status"] == "completed", data
    assert data["run_id"] != before["run_id"] and len(data["recent_done"]) == 3
    assert e.bb.get_project(CHAN).phase == "proto_plan"
