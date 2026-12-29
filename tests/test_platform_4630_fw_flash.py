"""Platform 4.63.0: 승인한 HEX 의 보드 기록 (ADR 065). 보드 · GD-Link · Windows 없이 서버 규칙과 PC 기록기를 모의로 확인한다."""
from __future__ import annotations

import gzip
import hashlib
import os
import re
import secrets
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import flash_engine, fw_flash
from core.api_server import create_app
from core.fw_flash import inspect_hex, parse_hex, same_label

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"
L, K, E = ({**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM, LEE))
PID, PART, BOARD = "p_flash", "GD32F310C8T6", "시험판"
BASE, PC, ADMIN = f"/api/projects/{PID}/fw/flash", "/api/worker/connect", "/api/admin/fw-flash"
WINDOWS = Path(__file__).resolve().parents[1] / "connect" / "windows"
UID = "0123456789ABCDEF01234567"


def record(address: int, kind: int, data: bytes) -> str:
    raw = bytes([len(data), address >> 8 & 0xFF, address & 0xFF, kind]) + data
    return ":" + (raw + bytes([-sum(raw) & 0xFF])).hex().upper()


def hex_file(size: int = 3000, *, base: int = 0x0800, vector: bytes = bytes.fromhex("0010002009010008"), seed: int = 1) -> bytes:
    body = vector + bytes((i * 7 + seed) & 0xFF for i in range(8, size))
    rows = [record(0, 4, base.to_bytes(2, "big"))] + [record(i & 0xFFFF, 0, body[i:i + 16]) for i in range(0, size, 16)]
    return ("\r\n".join([*rows, ":00000001FF"]) + "\r\n").encode()


# ---------------------------------------------------------------- 파일 검사
def test_hex_is_read_strictly():
    good = hex_file()
    assert len(parse_hex(good)) == 3000
    assert inspect_hex(good, PART, []) == {"start": "0x08000000", "end": "0x08000BB7", "used": 3000, "pages": 3, "page": 1024}
    text = good.decode()
    for bad in (text.replace(":00000001FF", ""), text.replace("FF\r\n", "FE\r\n"), text + text, ":00000001FF", "hello", text.replace("\r\n", "\r\nzz", 1)):
        with pytest.raises(ValueError):
            parse_hex(bad.encode())
    for bad in (hex_file(base=0x0801), hex_file(vector=bytes.fromhex("0040002009010008")), hex_file(vector=bytes.fromhex("0010002008010008"))):
        with pytest.raises(ValueError):  # 범위 밖 · RAM 8KB 밖의 스택 · Thumb 표시 없는 시작 주소
            inspect_hex(bad, PART, [])
    with pytest.raises(ValueError, match="보존 영역"):  # HEX 는 0xBB7 에서 끝나지만 지우는 단위는 0xBFF 까지다
        inspect_hex(good, PART, [{"start": "0x08000BFF", "end": "0x08000BFF", "label": ""}])
    assert same_label("Rev 1.0", "REV_1.0") and not same_label("REV1.1", "REV1.0") and not same_label("", "")


# ---------------------------------------------------------------- 서버
@pytest.fixture
def c(settings):
    settings.lead_emails = (LEAD,)
    settings.public_worker_url = "wss://pc.example.test/ws/worker"
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    for email, name in ((KIM, "김펌웨어"), (LEE, "이회로")):
        engine.ops.upsert_user(email, display_name=name, role="member")
    engine.bb.get_project(PID, "[합성] 기록 시험")
    with TestClient(create_app(engine)) as client:
        client.engine = engine
        yield client


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()


def pair(c, who=K, version="0.16.0", host="LAB-01") -> dict[str, str]:
    code = ok(c.post("/api/me/connect/pair", headers=who, json={}))["code"]
    token = ok(c.post(PC + "/claim", headers={**TUNNEL, "Authorization": "Bearer " + code}, json={"hostname": host, "version": version}))["token"]
    return {**TUNNEL, "Authorization": "Bearer " + token}


def home(c, who=L):
    return ok(c.get(BASE, headers=who))


def ready(c, *, enable=True, allow=True, keep=()):
    """보드 등록 → HEX 올림 → 팀장 승인 → 기록 PC 허용까지."""
    ok(c.put(f"/api/projects/{PID}/fw/boards", json={"board": BOARD, "mcu_part": PART, "bindings": []}, headers=K))
    ok(c.put(BASE + "/boards", json={"board": BOARD, "rev": "REV 1.0", "keep": list(keep)}, headers=L))
    hid = ok(c.post(BASE + "/hex", files={"file": ("good.hex", hex_file())}, data={"board": BOARD}, headers=K))["id"]
    ok(c.post(f"{BASE}/hex/{hid}/decision", json={"approve": True, "note": "버튼 · LED 정상"}, headers=L))
    pc = pair(c)
    did = home(c)["pcs"][0]["id"]
    if allow:
        ok(c.put(f"{ADMIN}/pcs/{did}", json={"allowed": True}, headers=L))
    if enable:
        ok(c.put(ADMIN, json={"enabled": True}, headers=L))
    return hid, did, pc


def ask(job, **over):
    return {"attempt": secrets.token_hex(16), "label": "rev1.0", "uid": UID, "hex_sha256": job.get("sha256", ""), "before_sha256": "a" * 64,
            "desired_sha256": "d" * 64, "backup_sha256": "a" * 64, "pages": [0, 1, 2], "engine_sha256": "e" * 64, "connect": "0.16.0", **over}


def open_job(c, hid, did, pc):
    ok(c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K))
    return ok(c.post(PC + "/flash/pending", headers=pc))


def begin(c, pc, job, **over):
    body = ask(job, **over)
    return body, c.post(f"{PC}/flash/{job['job']}/begin", json=body, headers=pc)


def result(c, pc, job, body, outcome, **over):
    return c.post(f"{PC}/flash/{job['job']}/result", json={"attempt": body["attempt"], "outcome": outcome, **over}, headers=pc)


def test_everything_is_off_until_lead_board_hex_and_pc_agree(c):
    assert home(c, K)["enabled"] is False
    hid, did, pc = ready(c, enable=False, allow=False)
    send = lambda: c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K)  # noqa: E731
    assert "꺼져" in send().json()["detail"]
    ok(c.put(ADMIN, json={"enabled": True}, headers=L))
    assert "허용하지 않은 PC" in send().json()["detail"]
    ok(c.put(f"{ADMIN}/pcs/{did}", json={"allowed": True}, headers=L))
    ok(c.post(f"{BASE}/hex/{hid}/decision", json={"approve": False}, headers=L))
    assert "승인한 HEX만" in send().json()["detail"]
    ok(c.post(f"{BASE}/hex/{hid}/decision", json={"approve": True}, headers=L))
    assert ok(send())["reused"] is False
    # 권한: 팀원은 등록 · 승인 · 전원 · PC 허용을 못 한다
    assert c.put(BASE + "/boards", json={"board": BOARD, "rev": "X"}, headers=K).status_code == 403
    assert c.post(f"{BASE}/hex/{hid}/decision", json={"approve": True}, headers=K).status_code == 403
    assert c.put(ADMIN, json={"enabled": False}, headers=K).status_code == 403
    assert c.put(f"{ADMIN}/pcs/{did}", json={"allowed": True}, headers=K).status_code == 403


def test_normal_write_comes_back_to_the_project_with_four_separate_values(c):
    hid, did, pc = ready(c)
    assert ok(c.post(PC + "/ping", headers=pc, json={"hostname": "LAB-01", "version": "0.16.0"}))["flash"] is False
    job = open_job(c, hid, did, pc)
    assert ok(c.post(PC + "/ping", headers=pc, json={"hostname": "LAB-01", "version": "0.16.0"}))["flash"] is True
    assert (job["kind"], job["rev"], job["part"], job["note"]) == ("write", "REV 1.0", PART, "버튼 · LED 정상")
    assert c.post(f"{PC}/flash/{job['job']}/file", headers=pc).content == hex_file()
    row = home(c)["jobs"][0]
    assert row["proofs"] == {"file": "ok", "allowed": "waiting", "verified": "none", "behavior": "none"}
    body, res = begin(c, pc, job)
    assert ok(res) == {"ok": True, "expires_in": 120}
    assert home(c)["jobs"][0]["proofs"] == {"file": "ok", "allowed": "ok", "verified": "running", "behavior": "none"}
    behave = lambda **b: c.post(f"{BASE}/jobs/{job['job']}/behavior", json=b, headers=K)  # noqa: E731
    assert behave(ok=True, note="LED").status_code == 409  # 검증 전에는 동작 확인을 받지 않는다
    assert ok(result(c, pc, job, body, "verified", readback_sha256="d" * 64))["state"] == "verified"
    row = home(c)["jobs"][0]
    assert row["proofs"] == {"file": "ok", "allowed": "ok", "verified": "ok", "behavior": "none"} and row["uid_tail"] == UID[-8:]
    assert behave(ok=True, note="").status_code == 400
    ok(behave(ok=False, note="버튼을 눌러도 LED가 켜지지 않음"))
    row = home(c)["jobs"][0]
    assert row["proofs"]["verified"] == "ok" and row["proofs"]["behavior"] == "failed"
    log = ok(c.get(f"/api/changes?project_id={PID}", headers=K))["items"]
    assert {"보드 기록", "기록용 HEX", "보드 기록 등록"} <= {i["label"] for i in log}


def test_lost_replies_and_double_clicks_never_make_a_second_write(c):
    hid, did, pc = ready(c)
    first = ok(c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K))
    assert ok(c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K)) == {"id": first["id"], "reused": True}
    job = ok(c.post(PC + "/flash/pending", headers=pc))
    body, res = begin(c, pc, job)
    ok(res)
    assert ok(c.post(f"{PC}/flash/{job['job']}/begin", json=body, headers=pc))["ok"]  # 허가 답을 잃어 같은 번호로 다시 물음
    assert begin(c, pc, job)[1].status_code == 409  # 다른 번호는 새 기록이므로 거절
    assert ok(c.post(PC + "/flash/pending", headers=pc)) == {}
    assert "앞선 기록 결과" in c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K).json()["detail"]
    assert c.post(f"{BASE}/jobs/{job['job']}/cancel", headers=K).status_code == 409
    for _ in range(2):  # 결과 답을 잃어 두 번 보냄
        assert ok(result(c, pc, job, body, "verified", readback_sha256="d" * 64))["state"] == "verified"
    assert ok(result(c, pc, job, body, "verify_failed", readback_sha256="f" * 64))["state"] == "verified"  # 확정한 결과는 바뀌지 않는다
    assert result(c, pc, job, ask(job), "verified", readback_sha256="d" * 64).status_code == 404


@pytest.mark.parametrize("over, text", [
    ({"label": "REV 1.1"}, "판본"), ({"hex_sha256": "b" * 64}, "다른 파일"), ({"pages": [0, 1, 2, 3]}, "보존 영역"), ({"pages": [64]}, "범위 밖")])
def test_wrong_target_is_refused_before_the_grant(c, over, text):
    hid, did, pc = ready(c)
    job = open_job(c, hid, did, pc)
    _, res = begin(c, pc, job, **over)
    assert res.status_code == 409 and text in res.json()["detail"]
    row = home(c)["jobs"][0]
    assert row["state"] == "not_written" and row["proofs"]["allowed"] == "stopped" and row["reason"]
    assert begin(c, pc, job)[1].status_code == 409  # 닫힌 요청은 다시 열리지 않는다


def test_changes_after_the_request_stop_the_write(c):
    hid, did, pc = ready(c)
    job = open_job(c, hid, did, pc)
    ok(c.put(BASE + "/boards", json={"board": BOARD, "rev": "REV 1.1"}, headers=L))
    assert "바뀌었습니다" in begin(c, pc, job)[1].json()["detail"]
    assert "다시 승인" in c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K).json()["detail"]
    ok(c.put(BASE + "/boards", json={"board": BOARD, "rev": "REV 1.0"}, headers=L))
    job = open_job(c, hid, did, pc)
    ok(c.post(f"{BASE}/hex/{hid}/decision", json={"approve": False}, headers=L))
    assert c.post(f"{PC}/flash/{job['job']}/file", headers=pc).status_code == 410
    assert "승인이 거둬" in begin(c, pc, job)[1].json()["detail"]


def test_switching_off_stops_new_writes_but_takes_the_running_result(c):
    hid, did, pc = ready(c)
    job = open_job(c, hid, did, pc)
    body, res = begin(c, pc, job)
    ok(res)
    ok(c.put(ADMIN, json={"enabled": False}, headers=L))
    assert ok(result(c, pc, job, body, "verified", readback_sha256="d" * 64))["state"] == "verified"
    assert c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K).status_code == 409
    assert c.get(f"{BASE}/hex/{hid}/file", headers=K).content == hex_file() and home(c)["jobs"]  # 수동 기록용 파일과 이력은 남는다
    ok(c.put(ADMIN, json={"enabled": True}, headers=L))
    job = open_job(c, hid, did, pc)
    ok(c.put(ADMIN, json={"enabled": False}, headers=L))
    assert ok(c.post(PC + "/flash/pending", headers=pc)) == {}
    assert begin(c, pc, job)[1].status_code == 409


def test_silence_becomes_unknown_and_only_a_reading_or_the_lead_closes_it(c, monkeypatch):
    hid, did, pc = ready(c)
    job = open_job(c, hid, did, pc)
    body, res = begin(c, pc, job)
    ok(res)
    monkeypatch.setattr(fw_flash, "SILENT_S", -1)
    row = home(c)["jobs"][0]
    assert (row["state"], row["state_label"], row["proofs"]["verified"]) == ("unknown", "결과 확인 필요", "unknown")
    assert ok(c.post(PC + "/flash/pending", headers=pc)) == {}  # 자동으로 다시 보내지 않는다
    assert ok(result(c, pc, job, body, "unknown"))["state"] == "unknown"
    # 검증 통과라고 말해도 읽은 값이 다르면 통과가 아니다
    assert ok(result(c, pc, job, body, "verified", source="readback", readback_sha256="f" * 64))["state"] == "verify_failed"
    monkeypatch.setattr(fw_flash, "SILENT_S", 600)
    job = open_job(c, hid, did, pc)
    body, _ = begin(c, pc, job)
    assert ok(result(c, pc, job, body, "verified"))["state"] == "unknown"  # 읽은 값이 없는 통과 주장
    other = pair(c, L, host="LEAD-01")
    lead_pc = next(p["id"] for p in home(c)["pcs"] if p["hostname"] == "LEAD-01")
    ok(c.put(f"{ADMIN}/pcs/{lead_pc}", json={"allowed": True}, headers=L))
    second = open_job(c, hid, lead_pc, other)
    assert "이 보드의 앞선" in begin(c, other, second)[1].json()["detail"]  # 다른 PC 로 옮겨도 같은 보드는 막힌다
    close = lambda who, note: c.post(f"{BASE}/jobs/{job['job']}/close", json={"note": note}, headers=who)  # noqa: E731
    assert close(K, "보드 폐기").status_code == 403 and close(L, "").status_code == 400
    ok(close(L, "보드 폐기"))
    row = next(j for j in home(c)["jobs"] if j["id"] == job["job"])
    assert row["state"] == "closed" and row["proofs"]["verified"] == "unknown"


def test_a_board_stays_tied_to_its_revision(c):
    hid, did, pc = ready(c)
    job = open_job(c, hid, did, pc)
    body, _ = begin(c, pc, job)
    ok(result(c, pc, job, body, "verified", readback_sha256="d" * 64))
    ok(c.put(BASE + "/boards", json={"board": BOARD, "rev": "REV 2.0"}, headers=L))
    new = ok(c.post(BASE + "/hex", files={"file": ("b.hex", hex_file(seed=9))}, data={"board": BOARD}, headers=K))["id"]
    ok(c.post(f"{BASE}/hex/{new}/decision", json={"approve": True}, headers=L))
    job = open_job(c, new, did, pc)
    assert "REV 1.0" in begin(c, pc, job, label="REV 2.0")[1].json()["detail"]
    release = lambda who: c.post(f"{BASE}/jobs/{job['job']}/release", headers=who)  # noqa: E731
    assert release(K).status_code == 403
    ok(release(L))
    job = open_job(c, new, did, pc)
    ok(begin(c, pc, job, label="REV 2.0")[1])


def test_the_approved_project_baseline_decides_which_revision_may_be_written(c):
    """ADR 064 의 과제 기준이 있으면 그 판본만 쓴다. 저장소가 없거나 기준이 없는 보드는 등록한 판본만 본다."""
    class Baselines:
        rows = [{"board": BOARD, "board_rev": "REV1.0", "seq": 2, "status": "approved"}, {"board": BOARD, "board_rev": "REV1.0", "seq": 1, "status": "approved"},
                {"board": BOARD, "board_rev": "REV 9", "seq": 1, "status": "draft"}, {"board": "다른 보드", "board_rev": "Z", "seq": 1, "status": "approved"}]

        def list(self, pid):
            return self.rows

        def currents(self, pid):
            return self.rows[:1]
    hid, did, pc = ready(c)
    assert home(c)["boards"][0]["basis"] == ""
    c.engine.baselines = Baselines()
    assert home(c)["boards"][0]["basis"] == "REV1.0"
    job = open_job(c, hid, did, pc)
    assert job and home(c)["jobs"][0]["basis"] == "REV1.0 기준판 02"
    for rev in ("REV 9", "REV 1.1"):  # 작업안 판본, 기준에 없는 판본
        res = c.put(BASE + "/boards", json={"board": BOARD, "rev": rev, "keep": []}, headers=L)
        assert res.status_code == 409 and "과제 기준에 없는 판본" in res.json()["detail"]
    ok(c.post(f"{BASE}/jobs/{home(c)['jobs'][0]['id']}/cancel", json={}, headers=K))
    c.engine.baselines.rows = [{"board": BOARD, "board_rev": "REV B", "seq": 1, "status": "approved"}]  # 등록한 뒤 다른 판본만 승인된 경우
    res = c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K)
    assert res.status_code == 409 and "REV B" in res.json()["detail"]


def test_real_baselines_and_board_writing_agree(c):
    """실제 과제 기준(ADR 064) 저장소로: 작업안은 막지 않고, 승인하면 그 판본만, 쓰기 직전에도 다시 본다."""
    store = c.engine.baselines

    def base(rev, approve=True):
        b = store.open(PID, BOARD, rev, KIM)
        store.put_item(PID, b["id"], "FW", {"kind": "requirement", "title": "합성 조건", "fields": {"value": "3초"}}, KIM)
        return store.approve(PID, b["id"], store.review(b)["fingerprint"], LEAD, "lead") if approve else b

    hid, did, pc = ready(c)  # 기준이 없을 때는 등록한 판본만 본다
    waiting = open_job(c, hid, did, pc)
    draft = base("REV B", approve=False)
    assert home(c)["boards"][0]["basis"] == ""  # 작업안은 기준이 아니다
    store.approve(PID, draft["id"], store.review(draft)["fingerprint"], LEAD, "lead")
    assert home(c)["boards"][0]["basis"] == "REV B"
    res = begin(c, pc, waiting)[1]  # 요청한 뒤 다른 판본만 승인됨
    assert res.status_code == 409 and "과제 기준에 없는 판본" in res.json()["detail"] and home(c)["jobs"][0]["state"] == "not_written"
    assert c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": did}, headers=K).status_code == 409
    base("REV 1.0")
    job = open_job(c, hid, did, pc)
    ok(begin(c, pc, job)[1])
    assert home(c)["jobs"][0]["basis"] == "REV 1.0 기준판 01" and home(c)["boards"][0]["basis"] == "REV 1.0"


def test_restore_uses_the_same_pc_board_and_backup(c):
    hid, did, pc = ready(c)
    job = open_job(c, hid, did, pc)
    body, _ = begin(c, pc, job)
    ok(result(c, pc, job, body, "verify_failed", readback_sha256="f" * 64))
    ok(c.post(BASE + "/jobs", json={"restore_of": job["job"], "device_id": did}, headers=K))
    back = ok(c.post(PC + "/flash/pending", headers=pc))
    assert (back["kind"], back["base_job"], back["uid"]) == ("restore", job["job"], UID)
    _, res = begin(c, pc, back, desired_sha256="b" * 64)
    assert res.status_code == 409 and "백업" in res.json()["detail"]
    ok(c.post(BASE + "/jobs", json={"restore_of": job["job"], "device_id": did}, headers=K))
    back = ok(c.post(PC + "/flash/pending", headers=pc))
    body, res = begin(c, pc, back, desired_sha256="a" * 64, backup_sha256="c" * 64)
    ok(res)
    assert ok(result(c, pc, back, body, "verified", readback_sha256="a" * 64))["state"] == "verified"


def test_other_people_and_other_pcs_get_nothing(c):
    hid, did, pc = ready(c)
    job = open_job(c, hid, did, pc)
    other = pair(c, E, host="LAB-02")
    assert ok(c.post(PC + "/flash/pending", headers=other)) == {}
    for path in ("file", "stop", "begin", "result"):
        body = {"file": None, "stop": {}, "begin": ask(job), "result": {"attempt": "0" * 32, "outcome": "verified"}}[path]
        assert c.post(f"{PC}/flash/{job['job']}/{path}", json=body, headers=other).status_code == 404
    assert c.post(PC + "/flash/pending", headers=TUNNEL).status_code == 401
    c.engine.ops.set_project_private(PID, True)
    assert c.get(BASE, headers=K).status_code == 403
    assert c.post(f"{PC}/flash/{job['job']}/file", headers=pc).status_code == 403


def test_old_connect_and_unsupported_parts_are_told_so(c):
    hid, _, _ = ready(c)
    pair(c, L, version="0.14.0", host="OLD-01")
    old = next(p for p in home(c)["pcs"] if p["hostname"] == "OLD-01")
    assert old["ready"] is False
    assert "업데이트" in c.post(BASE + "/jobs", json={"hex_id": hid, "device_id": old["id"]}, headers=L).json()["detail"]
    ok(c.put(f"/api/projects/{PID}/fw/boards", json={"board": "작은 판", "mcu_part": "GD32F310K6T6", "bindings": []}, headers=K))
    assert c.put(BASE + "/boards", json={"board": "작은 판", "rev": "A"}, headers=L).status_code == 400


# ---------------------------------------------------------------- PC 기록기
def test_server_and_pc_agree_on_the_wire():
    src = (WINDOWS / "Connect.cs").read_text(encoding="utf-8")
    def members(name: str) -> set[str]:
        block = src[src.index(f"internal sealed class {name} {{"):]
        return set(re.findall(r"\[DataMember\] internal [\w\[\]]+ (\w+)", block[:block.index("\n}\n")]))
    assert members("BoardBegin") == set(fw_flash.Begin.model_fields)
    assert members("BoardResult") == set(fw_flash.Result.model_fields)
    board = src[src.index("async Task<string> BoardRequest"):src.index("static string BoardOutcome")] + src[src.index("internal sealed class BoardJob {"):]
    reasons = set(re.findall(r'new BoardStop\("(\w+)"', board)) | set(re.findall(r'reason = "(\w+)"', board))
    assert len(reasons) > 8
    assert reasons <= set(fw_flash.REASONS)
    spec = fw_flash.PARTS[PART]
    assert f"Flash = 0x{spec['flash']:X}, Page = 0x{spec['page']:X}" in src


def test_writer_against_a_simulated_board(tmp_path):
    """실제 기록기 코드를 가짜 OpenOCD 로 돌린다. 실제 GD-Link 와 칩은 확인하지 않는다."""
    mcs, mono = shutil.which("mcs"), shutil.which("mono")
    if os.name != "posix" or not (mcs and mono):
        pytest.skip("Mono C#5 compiler and runtime required")
    src = tmp_path / "Connect.cs"
    src.write_text((WINDOWS / "Connect.cs").read_text(encoding="utf-8").replace("__CONNECT_VERSION__", "0.16.0"), encoding="utf-8")
    fake, tests = tmp_path / "fake.exe", tmp_path / "tests.exe"
    subprocess.run([mcs, "-langversion:5", "-warnaserror", f"-out:{fake}", str(WINDOWS / "FakeOpenOcd.cs")], check=True, timeout=60)
    subprocess.run([mcs, "-codepage:utf8", "-langversion:5", "-warnaserror", "-main:BoardTests", f"-out:{tests}", "-r:System.Windows.Forms",
                    "-r:System.Drawing", "-r:System.Net.Http", "-r:System.Runtime.Serialization", "-r:System.Security", str(src),
                    str(WINDOWS / "BoardTests.cs")], check=True, timeout=60)
    source = tmp_path / "server"
    (source / "bin").mkdir(parents=True)
    (source / "openocd" / "scripts" / "target").mkdir(parents=True)
    (source / "bin" / "openocd.exe").write_bytes(bytes(range(256)) * 40)
    (source / "openocd" / "scripts" / "target" / "stm32f1x.cfg").write_text("# 합성", encoding="utf-8")
    (source / "openocd" / "scripts" / "target" / "к1986.cfg").write_text("", encoding="utf-8")  # 실제 묶음에도 키릴 문자 이름이 있다
    raw = flash_engine.pack(source)
    package = tmp_path / "engine.gz"
    package.write_bytes(gzip.compress(raw, mtime=0))
    out = subprocess.run([mono, str(tests), str(fake), str(package), hashlib.sha256(raw).hexdigest()], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0 and "BOARD TESTS OK" in out.stdout and "the server's package opens" in out.stdout, out.stdout[-2000:] + out.stderr[-2000:]
