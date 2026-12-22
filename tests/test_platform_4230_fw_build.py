"""Platform 4.23.0: 펌웨어 검증 빌드 한 묶음 (계획안 3장, 인수 시험 A01 ~ A04).

대상 컴파일러는 가짜 도구(파이썬 스크립트)로 대신한다: 실제 Arm GCC 링크 결과가 아니라 실행 순서 · 잠금 · 묶음을 확인한다.
PC 시험은 호스트 gcc 가 있을 때만 실제로 컴파일 · 실행한다.
"""
from __future__ import annotations

import io
import json
import shutil
import stat
import sys
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.api_server import create_app
from core.fw_build import interface_check, tree_sha, unpack_source
from core.fw_implement import text_sha256

from .conftest import make_engine

TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD, KIM = "lead@example.com", "kim@example.com"
H = {e: {**TUNNEL, "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM)}
PID = "p_mask"
PART = "GD32F310C8T6"
MAIN = "#include <stdint.h>\nvolatile uint32_t hold_ms = 800u;\nint main(void) { for (;;) { } }\n"
BINDINGS = [
    {"signal_id": "SIG-BTN", "pin": "PA0", "function": "exti", "active_level": "low", "epistemic_state": "verified"},
    {"signal_id": "SIG-LED-PWM", "pin": "PA6", "function": "timer_ch", "resource": "TIMER2_CH0", "active_level": "high",
     "epistemic_state": "verified"},
]
PASS_TEST = "#include <stdio.h>\nint main(void) { puts(\"hold ok\"); return 0; }\n"
FAIL_TEST = "#include <stdio.h>\nint main(void) { puts(\"expected 800 got 500\"); return 1; }\n"

FAKE_GCC = r'''
import sys, pathlib
a = sys.argv[1:]
if any(x.startswith("-print-file-name") for x in a):
    print("libc_nano.a"); sys.exit(0)
for x in a:
    if x.endswith(".c") and "#error" in pathlib.Path(x).read_text(encoding="utf-8", errors="ignore"):
        sys.stderr.write(x + ": error: forced\n"); sys.exit(1)
for x in a:
    if x.startswith("-Wl,-Map="):
        pathlib.Path(x[9:]).write_text("map")
pathlib.Path(a[a.index("-o") + 1]).write_bytes(b"\x7fELF-fake")
'''
FAKE_OBJCOPY = "import sys, pathlib\npathlib.Path(sys.argv[-1]).write_text(':00000001FF\\n' if 'ihex' in sys.argv else 'BIN')\n"
FAKE_SIZE = "print('   text\\t   data\\t    bss\\t    dec\\t    hex\\tfilename')\nprint('   1200\\t      8\\t    256\\t   1464\\t    5b8\\tfirmware.elf')\n"
FAKE_NM = "print('08000100 T Reset_Handler')\n"


def _tool(dir_: Path, name: str, body: str) -> str:
    p = dir_ / name
    p.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return str(p)


class FakeTools:
    """ToolchainManager.require 와 같은 모양. arm 을 끄면 tool_required."""
    def __init__(self, root: Path, arm: bool = True):
        root.mkdir(parents=True, exist_ok=True)
        self.arm = arm
        self.arm_paths = {"gcc": _tool(root, "fake-arm-gcc", FAKE_GCC), "objcopy": _tool(root, "fake-objcopy", FAKE_OBJCOPY),
                          "size": _tool(root, "fake-size", FAKE_SIZE), "nm": _tool(root, "fake-nm", FAKE_NM)}
        self.host = shutil.which("gcc") or shutil.which("cc")

    def require(self, tool_id: str) -> dict:
        if tool_id == "arm_none_eabi_gcc" and self.arm:
            return {"status": "ok", "paths": self.arm_paths}
        if tool_id == "mingw_gcc" and self.host:
            return {"status": "ok", "paths": {"gcc": self.host}}
        return {"status": "tool_required", "missing_tool_id": tool_id}


def zip_of(files: dict[str, str], wrap: str = "") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for k, v in files.items():
            zf.writestr(f"{wrap}{k}", v)
    return buf.getvalue()


# ---------------------------------------------------------------- 단위
def test_unpack_strips_one_wrapper_folder_and_rejects_escape(tmp_path):
    files = unpack_source(zip_of({"User/main.c": MAIN, "Debug/old.hex": "x"}, wrap="Board_B/"), tmp_path / "a")
    assert [f["path"] for f in files] == ["Debug/old.hex", "User/main.c"] and (tmp_path / "a" / "User" / "main.c").is_file()
    assert tree_sha(files) == tree_sha(list(reversed(files)))
    with pytest.raises(ValueError):
        unpack_source(zip_of({"../evil.c": "x"}), tmp_path / "b")
    with pytest.raises(ValueError):
        unpack_source(b"not a zip", tmp_path / "c")


def test_A02_timer_conflict_and_polarity_are_reported_by_signal_and_pin():
    clash = BINDINGS + [{"signal_id": "SIG-FAN", "pin": "PA7", "function": "timer_ch", "resource": "TIMER2_CH0",
                         "active_level": "high", "epistemic_state": "verified"}]
    r = interface_check(PART, clash)
    assert r["status"] == "violation" and r["violations"][0]["code"] == "RESOURCE_DOUBLE_USE"
    assert r["violations"][0]["signal_id"] == "SIG-FAN" and r["violations"][0]["other"] == "SIG-LED-PWM"
    r = interface_check(PART, [{**BINDINGS[0], "active_level": ""}])
    assert r["status"] == "unknown" and r["unknown"][0]["code"] == "POLARITY_UNSET"
    assert interface_check(PART, BINDINGS)["ok"] is True


# ---------------------------------------------------------------- API
@pytest.fixture
def client(settings, tmp_path):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="한팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김펌웨어", role="member", discipline="fw")
    engine.bb.get_project(PID, "[합성] LED 마스크 제어 보드")
    tools = FakeTools(tmp_path / "fake_tools")
    import core.toolchain_manager as tm

    real = tm.ToolchainManager
    tm.ToolchainManager = lambda *a, **k: tools  # type: ignore[assignment]  # create_app 이 만드는 관리자를 가짜로
    try:
        with TestClient(create_app(engine)) as c:
            c.engine, c.tools = engine, tools
            yield c
    finally:
        tm.ToolchainManager = real  # type: ignore[assignment]


def base(path=""):
    return f"/api/projects/{PID}/fw{path}"


def set_board(c, who=KIM, bindings=BINDINGS, **extra):
    return c.put(base("/boards"), json={"board": "제어 보드 B", "mcu_part": PART, "bindings": bindings, **extra}, headers=H[who])


def upload(c, files, who=KIM, revision=""):
    return c.post(base("/sources"), files={"file": ("fw.zip", zip_of(files), "application/zip")},
                  data={"board": "제어 보드 B", "revision": revision}, headers=H[who])


def run_until_done(c, sid, who=KIM):
    r = c.post(base("/runs"), json={"source_id": sid}, headers=H[who]).json()
    rid = r["run"]["id"]
    for _ in range(200):
        cur = c.get(base(f"/runs/{rid}"), headers=H[who]).json()
        if cur["status"] != "running":
            return r, cur
        time.sleep(0.05)
    raise AssertionError("실행이 끝나지 않았습니다")


def steps(run):
    return {s["key"]: s["status"] for s in run["steps"]}


def bundle_names(c, rid):
    res = c.get(base(f"/runs/{rid}/bundle"), headers=H[KIM])
    assert res.status_code == 200
    return sorted(zipfile.ZipFile(io.BytesIO(res.content)).namelist())


def test_A01_one_click_builds_once_and_repeats_return_the_same_record(client):
    assert set_board(client).json()["pc_tests_allowed"] is False
    src = upload(client, {"User/main.c": MAIN, "Debug/firmware.hex": ":stale"}, revision="F07").json()
    assert src["revision"] == "F07" and src["c_files"] == 1
    first, run = run_until_done(client, src["id"])
    assert first["reused"] is False and run["status"] == "done"
    assert steps(run) == {"baseline": "ok", "interface": "ok", "change": "skipped", "pc_test": "skipped", "target": "ok", "bundle": "ok"}
    t = run["result"]["target"]
    assert t["status"] == "built" and t["flash_bytes"] == 1208 and t["bench_verified"] is False
    assert set(t["files"]) >= {"hex", "elf", "map"}
    names = bundle_names(client, run["id"])
    assert "target/firmware.hex" in names and "manifest.json" in names and "pinmap.csv" in names
    again = client.post(base("/runs"), json={"source_id": src["id"]}, headers=H[LEAD]).json()
    assert again["reused"] is True and again["run"]["id"] == run["id"]
    assert len(client.get(base(), headers=H[KIM]).json()["runs"]) == 1
    dup = upload(client, {"User/main.c": MAIN, "Debug/firmware.hex": ":stale"}).json()
    assert dup["duplicate"] is True and dup["id"] == src["id"]


def test_A02_pin_conflict_blocks_the_target_build(client):
    clash = BINDINGS + [{"signal_id": "SIG-FAN", "pin": "PA0", "function": "gpio_out", "active_level": "high", "epistemic_state": "verified"}]
    set_board(client, bindings=clash)
    src = upload(client, {"User/main.c": MAIN}).json()
    _, run = run_until_done(client, src["id"])
    assert steps(run)["interface"] == "blocked" and steps(run)["target"] == "blocked"
    assert run["result"]["target"]["status"] == "blocked" and "target/firmware.hex" not in bundle_names(client, run["id"])
    v = run["steps"][1]["data"]["violations"][0]
    assert v["code"] == "PIN_DOUBLE_USE" and v["pin"] == "PA0"


def test_unconfirmed_pin_never_produces_a_deployable_file(client):
    set_board(client, bindings=[{**BINDINGS[0], "epistemic_state": "unverified"}])
    src = upload(client, {"User/main.c": MAIN}).json()
    _, run = run_until_done(client, src["id"])
    assert steps(run)["interface"] == "warn" and run["result"]["target"]["status"] == "blocked_unconfirmed_pin"
    assert run["result"]["target"]["files"] == {}


def test_A03_missing_compiler_waits_without_an_old_hex_and_rerun_builds_after_install(client):
    set_board(client)
    src = upload(client, {"User/main.c": MAIN}).json()
    _, ok = run_until_done(client, src["id"])
    assert ok["result"]["target"]["status"] == "built"
    src2 = upload(client, {"User/main.c": MAIN + "/* B04 */\n"}).json()
    client.tools.arm = False
    _, waiting = run_until_done(client, src2["id"])
    assert waiting["status"] == "incomplete" and steps(waiting)["target"] == "waiting"
    assert waiting["result"]["target"]["files"] == {} and not any(n.startswith("target/") for n in bundle_names(client, waiting["id"]))
    client.tools.arm = True
    again, built = run_until_done(client, src2["id"])
    assert again["reused"] is False and built["id"] != waiting["id"] and built["result"]["target"]["status"] == "built"
    assert built["result"]["target"]["baseline_run"] == ok["id"] and built["result"]["target"]["flash_delta_bytes"] == 0


def test_compile_error_is_a_failed_step_with_the_log(client):
    set_board(client)
    src = upload(client, {"User/main.c": "#error broken\n"}).json()
    _, run = run_until_done(client, src["id"])
    assert steps(run)["target"] == "failed" and run["result"]["target"]["code"] == "GCC_BUILD_FAILED"
    assert "forced" in run["result"]["target"]["log_tail"] and "build.log" in bundle_names(client, run["id"])


def test_A04_change_applies_only_on_the_recorded_base_and_keeps_the_original(client):
    set_board(client)
    src = upload(client, {"User/main.c": MAIN}).json()
    resp = {"path": "User/main.c", "base_sha256": text_sha256(MAIN), "hunks": [{"old": "800u", "new": "1000u"}],
            "requirement_ids": ["REQ-03"], "tests": ["hold_boundary"], "assumptions": ["길게 누름 기준 1초"]}
    stale = client.post(base(f"/sources/{src['id']}/change"), json={"response": {**resp, "base_sha256": "0" * 64}}, headers=H[KIM])
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "BASE_MISMATCH"
    bad = client.post(base(f"/sources/{src['id']}/change"), json={"response": {**resp, "path": "../x.c"}}, headers=H[KIM])
    assert bad.status_code == 400
    new = client.post(base(f"/sources/{src['id']}/change"), json={"response": resp}, headers=H[KIM]).json()
    assert new["origin"] == "change" and new["parent_id"] == src["id"] and new["change"]["requirement_ids"] == ["REQ-03"]
    _, run = run_until_done(client, new["id"])
    assert steps(run)["change"] == "ok" and "change.patch" in bundle_names(client, run["id"])
    patch = zipfile.ZipFile(io.BytesIO(client.get(base(f"/runs/{run['id']}/bundle"), headers=H[KIM]).content)).read("change.patch").decode()
    assert "-volatile uint32_t hold_ms = 800u;" in patch and "+volatile uint32_t hold_ms = 1000u;" in patch
    orig = client.get(base(), headers=H[KIM]).json()["sources"]
    assert {s["id"]: s["tree_sha"] for s in orig}[src["id"]] == src["tree_sha"]


@pytest.mark.skipif(not (shutil.which("gcc") or shutil.which("cc")), reason="호스트 gcc 없음")
def test_pc_tests_run_only_when_the_lead_allows_and_failure_blocks_the_target(client):
    set_board(client)
    src = upload(client, {"User/main.c": MAIN, "tests/test_hold.c": PASS_TEST, "tests/test_bounce.c": FAIL_TEST}).json()
    assert src["has_tests"] is True
    _, skipped = run_until_done(client, src["id"])
    assert steps(skipped)["pc_test"] == "skipped" and skipped["result"]["pc"]["status"] == "not_allowed"
    assert set_board(client, who=KIM, pc_tests_allowed=True).status_code == 403
    assert set_board(client, who=LEAD, pc_tests_allowed=True).json()["pc_tests_by"] == LEAD
    assert set_board(client, who=KIM).json()["pc_tests_allowed"] is True  # 값을 보내지 않으면 유지
    _, run = run_until_done(client, src["id"])
    assert run["id"] != skipped["id"]  # 보드 설정이 바뀌면 새 실행
    pc = run["result"]["pc"]
    assert pc["status"] == "failed" and pc["passed"] == 1 and pc["total"] == 2
    assert steps(run)["target"] == "blocked" and run["result"]["target"]["files"] == {}
    failed = next(t for t in pc["tests"] if t["name"] == "test_bounce.c")
    assert "expected 800 got 500" in failed["output"]


def test_board_validation_and_permissions(client):
    assert set_board(client, bindings=[{"signal_id": "X", "function": "teleport"}]).status_code == 400
    assert client.put(base("/boards"), json={"mcu_part": "STM32F103"}, headers=H[KIM]).status_code == 400
    assert upload(client, {"README.md": "no sources"}).status_code == 400
    assert client.post(base("/runs"), json={"source_id": "nope"}, headers=H[KIM]).status_code == 404
    src = upload(client, {"User/main.c": MAIN}).json()
    assert client.post(base("/runs"), json={"source_id": src["id"]}, headers=H[KIM]).status_code == 400  # 보드 설정 전
    client.engine.ops.set_project_private(PID, True)
    assert client.get(base(), headers=H[KIM]).status_code == 403
    assert client.get(base(), headers=H[LEAD]).json()["sources"][0]["id"] == src["id"]
    assert json.dumps(client.get(base(), headers=H[LEAD]).json()["parts"]).count("GD32F310") >= 1
