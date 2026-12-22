"""Platform 4.27.0 / Connect 0.13.0: 버튼 한 번 · PC 승인 한 번으로 없는 공식 프로그램을 모두 설치한다."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from .test_connect import accounts, auth, INFO, KIM, KIM_H, LEE_H, ME, PC  # noqa: F401
from .test_platform_1100 import _device, _report

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = ROOT / "connect/windows"


def _start(c, token, device):
    made = c.post(f"{ME}/devices/{device}/install-all", headers=KIM_H)
    assert made.status_code == 200, made.text
    item = c.post(PC + "/jobs", headers=auth(token), json=INFO).json()
    assert item["job"] == made.json()["id"] and item["kind"] == "install"
    return made.json(), item


def _act(c, token, job, action, **extra):
    return c.post(f"{PC}/jobs/{job}", headers=auth(token), json={"action": action, **extra})


def _job(c):
    return c.get(ME, headers=KIM_H).json()["devices"][0]["job"]


def test_one_request_installs_every_missing_allowed_tool(accounts):
    c, _ = accounts
    token, device = _device(c)
    made, item = _start(c, token, device)
    assert made["providers"] == item["batch"] == ["codex", "claude"]  # Gemini 는 관리자가 허용해야 들어간다
    assert item["prompt"] == "" and "command" not in item
    assert _job(c)["batch"] == ["codex", "claude"]
    assert c.post(f"{ME}/devices/{device}/install-all", headers=KIM_H).status_code == 409  # 진행 중에는 겹치지 않는다
    assert _act(c, token, item["job"], "start").is_success
    report = {"items": [{"provider": p, "installed": True, "logged_in": False} for p in ("codex", "claude")]}
    assert c.post(PC + "/accounts", headers=auth(token), json=report).is_success
    assert _job(c)["state"] == "running"  # 계정 보고만으로 설치가 끝났다고 보지 않는다
    assert _act(c, token, item["job"], "complete").is_success
    assert _job(c)["state"] == "complete" and _job(c)["kind"] == "install"
    # 이어서 로그인을 바로 요청할 수 있고, 다시 설치할 것은 없다
    assert c.post(f"{ME}/devices/{device}/account", headers=KIM_H,
                  json={"provider": "codex", "action": "login"}).is_success
    assert c.post(f"{ME}/devices/{device}/install-all", headers=KIM_H).status_code == 409


def test_installed_or_blocked_tools_are_left_out(accounts):
    c, _ = accounts
    token, device = _device(c)
    _report(c, token, "codex", False)
    made, item = _start(c, token, device)
    assert made["providers"] == ["claude"]
    assert _act(c, token, item["job"], "decline").is_success and _job(c)["state"] == "decline"
    assert c.put(f"/api/admin/providers/{KIM}/claude", json={"allowed": True, "install": False}).is_success
    assert c.post(f"{ME}/devices/{device}/install-all", headers=KIM_H).status_code == 409
    assert c.post(f"{ME}/devices/{device}/install-all", headers=LEE_H).status_code == 404


def test_policy_change_before_approval_stops_the_whole_batch(accounts):
    c, _ = accounts
    token, device = _device(c)
    _, item = _start(c, token, device)
    assert c.put(f"/api/admin/providers/{KIM}/claude", json={"allowed": True, "install": False}).is_success
    assert _act(c, token, item["job"], "start").status_code == 403


def test_partial_failure_is_reported_and_can_be_retried(accounts):
    c, _ = accounts
    token, device = _device(c)
    _, item = _start(c, token, device)
    assert _act(c, token, item["job"], "start").is_success
    _report(c, token, "codex", False)
    assert _act(c, token, item["job"], "failed", reason="cli_failed").is_success
    assert _job(c)["state"] == "failed"
    assert c.post(f"{ME}/devices/{device}/install-all", headers=KIM_H).json()["providers"] == ["claude"]


def test_dashboard_fallback_commands_match_connect():
    page = (ROOT / "dashboard/src/pages/MyAiConnectionPage.tsx").read_text(encoding="utf8")
    src = (WINDOWS / "Connect.cs").read_text(encoding="utf8")
    hosts = re.findall(r'new InstallSpec\(Id, "([^"]+)"', src)
    assert len(hosts) == 3
    for host in hosts:
        assert f'"irm https://{host}/install.ps1 | iex"' in page
    assert "npm install -g @openai/codex" not in page


def test_batch_accepts_only_known_and_allowed_providers(tmp_path):
    mcs, mono = shutil.which("mcs"), shutil.which("mono")
    if not (mcs and mono):
        pytest.skip("Mono C#5 compiler and runtime required")
    src = tmp_path / "Connect.cs"
    src.write_text((WINDOWS / "Connect.cs").read_text(encoding="utf8").replace("__CONNECT_VERSION__", "0.13.0"), encoding="utf8")
    binary = tmp_path / "tests.exe"
    subprocess.run([mcs, "-codepage:utf8", "-langversion:5", "-warnaserror", "-main:InstallTests", "-out:" + str(binary),
                    "-r:System.Windows.Forms", "-r:System.Drawing", "-r:System.Net.Http",
                    "-r:System.Runtime.Serialization", "-r:System.Security", str(src),
                    str(WINDOWS / "InstallTests.cs")], check=True, timeout=60)
    out = subprocess.run([mono, str(binary)], timeout=60, capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.count("PASS") == 5, (out.stdout + out.stderr)[-800:]
