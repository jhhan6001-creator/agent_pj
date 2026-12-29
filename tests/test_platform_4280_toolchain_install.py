"""Platform 4.28.0 / Engine 4.10.1: 서버 PC 한 곳에 공학 툴체인을 버튼 한 번으로 설치한다 (ADR 048).

실제 다운로드는 하지 않는다. 배포 파일은 합성 압축 파일, 설치 프로그램 · pip 는 가짜 실행으로 대신한다.
"""
from __future__ import annotations

import io
import json
import re
import threading
import zipfile
from pathlib import Path

import pytest

import core.toolchain_manager as tm
from core.toolchain_manager import (LOCKS_DIR, ToolchainError, ToolchainInstaller, ToolchainManager, extract_archive,
                                    load_manifest, platform_key, sha256_bytes)

ROOT = Path(__file__).resolve().parents[1]


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


GOOD = _zip({"top-1.0/bin/good": b"x", "top-1.0/lib/a.txt": b"y"})
BAD = _zip({"top-1.0/bin/bad": b"x"})


def _tool(name: str, payload: bytes, need: int, **extra) -> dict:
    return {"license": "MIT", "license_open": True, "auto_install": True, "version": "1.0", "strip_top": True,
            "executables": {name: [name]}, "allowed_hosts": ["dl.example.org"], "need_mb": need,
            "artifacts": {platform_key(): {"url": f"https://dl.example.org/{name}.zip", "sha256": sha256_bytes(payload),
                                           "archive": "zip"}}, **extra}


def _manager(tmp_path, *, downloader=None) -> ToolchainManager:
    files = {"good": GOOD, "bad": b"tampered", "clicked": _zip({"t/bin/clicked": b"x"})}
    manifest = {"flash_tools_denied": [], "tools": {
        "bad": _tool("bad", BAD, 1), "good": _tool("good", GOOD, 2),
        "clicked": _tool("clicked", files["clicked"], 3, needs_approval=True),
        "paid": {"license": "상용", "license_open": False, "auto_install": False, "executables": {"paid": ["paid"]}},
        "manual": {"license": "MIT", "license_open": True, "auto_install": True, "executables": {"manual": ["manual"]},
                   "artifacts": {platform_key(): {"url": None, "sha256": None}}},
    }}
    return ToolchainManager(tmp_path, manifest, env={}, which=lambda _n: None,
                            downloader=downloader or (lambda url: files[url.rsplit("/", 1)[1][:-4]]))


def test_install_all_continues_after_failure_and_skips_paid_or_unpinned(tmp_path):
    mgr = _manager(tmp_path)
    inst = ToolchainInstaller(mgr)
    assert inst.missing(approved=True) == ["bad", "good", "clicked"]
    assert inst.start(inst.missing(approved=True), approved=True)["started"] is True
    inst.wait(20)
    items = {i["tool_id"]: i for i in inst.snapshot()["items"]}
    assert inst.snapshot()["running"] is False
    assert items["bad"]["status"] == "failed" and "SHA256" in items["bad"]["message"]
    assert items["good"]["status"] == "done" and items["clicked"]["status"] == "done"
    assert (tmp_path / "tools" / "good" / "1.0" / "bin" / "good").is_file()  # 겉 폴더를 벗긴다
    assert mgr.detect("good").source == "portable" and mgr.detect("bad").status == "tool_required"
    assert not list((tmp_path / "tools").rglob(".1.0.*"))  # 받은 파일 · 임시 폴더를 남기지 않는다
    assert inst.missing(approved=True) == ["bad"]


def test_auto_fill_never_runs_tools_that_need_a_click(tmp_path):
    mgr = _manager(tmp_path)
    inst = ToolchainInstaller(mgr)
    assert "clicked" not in inst.missing(approved=False)
    mgr.set_policy(True)
    with pytest.raises(ToolchainError) as ei:
        mgr.install("clicked")
    assert ei.value.code == "APPROVAL_REQUIRED"
    assert load_manifest()["tools"]["kicad_cli"]["needs_approval"] is True


def test_second_start_joins_running_job(tmp_path):
    gate = threading.Event()

    def slow(_url: str) -> bytes:
        gate.wait(10)
        return GOOD

    inst = ToolchainInstaller(_manager(tmp_path, downloader=slow))
    assert inst.start(["good"], approved=True)["started"] is True
    again = inst.start(["bad"], approved=True)
    assert again["started"] is False and [i["tool_id"] for i in again["job"]["items"]] == ["good"]
    gate.set()
    inst.wait(20)
    assert inst.snapshot()["items"][0]["status"] == "done"


def test_disk_space_is_checked_before_download(tmp_path, monkeypatch):
    calls = []
    mgr = _manager(tmp_path, downloader=lambda u: calls.append(u) or GOOD)
    monkeypatch.setattr(tm.shutil, "disk_usage", lambda _p: type("U", (), {"free": 0})())
    with pytest.raises(ToolchainError) as ei:
        mgr.install("good", approved=True)
    assert ei.value.code == "DISK_FULL" and not calls


def test_installer_exe_runs_only_after_hash_match(tmp_path, monkeypatch):
    payload, ran = b"MZ fake installer", []
    spec = _tool("app", payload, 1, installer_args=["/S", "/currentuser"], needs_approval=True)
    spec["artifacts"][platform_key()]["archive"] = "exe"
    mgr = ToolchainManager(tmp_path, {"tools": {"app": spec}}, env={}, which=lambda n: "/x/app" if ran else None,
                           downloader=lambda _u: mgr_payload[0])
    monkeypatch.setattr(ToolchainManager, "_run", staticmethod(lambda cmd, **_k: ran.append(cmd)))
    mgr_payload = [b"tampered"]
    with pytest.raises(ToolchainError) as ei:
        mgr.install("app", approved=True)
    assert ei.value.code == "HASH_MISMATCH" and not ran
    mgr_payload[0] = payload
    assert mgr.install("app", approved=True)["status"] == "ok"
    assert ran[0][1:] == ["/S", "/currentuser"] and not Path(ran[0][0]).exists()


def test_python_env_uses_hash_locked_isolated_venv(tmp_path, monkeypatch):
    cmds = []

    def fake_run(cmd, **_k):
        cmds.append(cmd)
        if "venv" in cmd:
            (Path(cmd[-1]) / "bin").mkdir(parents=True)
            (Path(cmd[-1]) / "bin" / "python").write_text("", encoding="utf-8")

    monkeypatch.setattr(ToolchainManager, "_run", staticmethod(fake_run))
    monkeypatch.setattr(tm.sys, "version_info", (3, 12, 0))
    mgr = ToolchainManager(tmp_path, env={}, which=lambda _n: "/usr/bin/python")
    assert mgr.detect("skidl").status == "tool_required"  # 서버 Python 을 전용 환경으로 오인하지 않는다
    assert mgr.install("skidl", approved=True)["status"] == "ok"
    pips = [c for c in cmds if "pip" in c]
    assert len(pips) == 2 and all("--require-hashes" in c and c[0].startswith(str(tmp_path)) for c in pips)
    assert "--only-binary" in pips[0] and "--no-build-isolation" in pips[1] and "--no-deps" in pips[1]
    monkeypatch.setattr(tm.sys, "version_info", (3, 14, 0))
    with pytest.raises(ToolchainError) as ei:
        mgr.install("cadquery", approved=True)
    assert ei.value.code == "PYTHON_UNSUPPORTED"


def test_failed_python_env_leaves_nothing(tmp_path, monkeypatch):
    def fail(cmd, **_k):
        Path(cmd[-1]).mkdir(parents=True)
        raise ToolchainError("INSTALL_FAILED", "x")

    monkeypatch.setattr(ToolchainManager, "_run", staticmethod(fail))
    monkeypatch.setattr(tm.sys, "version_info", (3, 12, 0))
    mgr = ToolchainManager(tmp_path, env={}, which=lambda _n: None)
    with pytest.raises(ToolchainError):
        mgr.install("cadquery", approved=True)
    assert not (tmp_path / "tools" / "cadquery" / "2.6.1").exists()


def test_7z_extract_strips_top_and_rejects_escape(tmp_path, monkeypatch):
    import py7zr

    ok = tmp_path / "ok.7z"
    with py7zr.SevenZipFile(ok, "w") as z:
        z.writestr(b"x", "Spice64/bin/ngspice_con.exe")
        z.writestr(b"y", "Spice64/share/a.txt")
    assert extract_archive(ok, "7z", tmp_path / "o", strip_top=True) == 2
    assert (tmp_path / "o" / "bin" / "ngspice_con.exe").read_bytes() == b"x"
    unpacked = []

    class Evil:  # 정상 도구로는 만들 수 없는 경로라 목록만 흉내 낸다
        files = [type("M", (), {"filename": "../evil.txt", "is_symlink": False, "is_junction": False, "is_socket": False})()]
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda *_a: None  # noqa: E731
        extractall = lambda self, **_k: unpacked.append(1)  # noqa: E731

    monkeypatch.setattr(py7zr, "SevenZipFile", lambda _s: Evil())
    with pytest.raises(ToolchainError) as ei:
        extract_archive(ok, "7z", tmp_path / "e")
    assert ei.value.code == "UNSAFE_ARCHIVE" and not unpacked


def test_manifest_pins_are_complete_and_locks_have_hashes():
    tools = load_manifest()["tools"]
    for tid in ("arm_none_eabi_gcc", "mingw_gcc", "ngspice", "kicad_cli", "openocd"):
        art = tools[tid]["artifacts"]["win32"]
        assert re.fullmatch(r"[0-9a-f]{64}", art["sha256"]) and tools[tid]["pin_source"], tid
        assert art["url"].split("/")[2] in tools[tid]["allowed_hosts"], tid
    for tid in ("cadquery", "skidl"):
        env = tools[tid]["python_env"]
        for name in env["locks"] + env["source_locks"]:
            text = (LOCKS_DIR / name).read_text(encoding="utf-8")
            reqs = [b for b in re.split(r"\n(?=[a-z])", text) if "==" in b.split("\n")[0] and not b.startswith("#")]
            assert reqs and all("--hash=sha256:" in b for b in reqs), name
    assert f"cadquery=={tools['cadquery']['version']}" in (LOCKS_DIR / "cadquery.txt").read_text(encoding="utf-8")


def test_kicad_per_user_folder_is_detected(tmp_path, monkeypatch):
    exe = tmp_path / "Programs" / "KiCad" / "10.0" / "bin" / "kicad-cli.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    manifest = load_manifest()
    manifest["tools"]["kicad_cli"]["default_dirs"] = [
        d.replace("\\", "/") for d in manifest["tools"]["kicad_cli"]["default_dirs"]]
    monkeypatch.setattr(tm.sys, "platform", "win32")
    st = ToolchainManager(tmp_path / "r", manifest, env={"LOCALAPPDATA": str(tmp_path)}, which=lambda _n: None).detect("kicad_cli")
    assert st.status == "ok" and st.source == "default_dir"


def test_bmc_falls_back_to_trap_when_libubsan_is_missing(monkeypatch, tmp_path):
    from core import fw_verifier

    seen = []

    def fake(cmd, **_k):
        if "-o" not in cmd:
            return type("P", (), {"returncode": 0, "stdout": json.dumps({"result": "pass", "drive_reachable": True}), "stderr": ""})()
        seen.append(cmd)
        missing = "-fsanitize-trap=undefined" not in cmd
        return type("P", (), {"returncode": int(missing), "stdout": "", "stderr": "ld.exe: cannot find -lubsan" if missing else ""})()

    monkeypatch.setattr(fw_verifier.subprocess, "run", fake)
    res = fw_verifier.run_bmc("int x;", gcc="gcc.exe", workdir=tmp_path)
    assert res["status"] == "passed" and res["sanitizer"] is True and len(seen) == 2


@pytest.fixture()
def client(settings):
    from fastapi.testclient import TestClient

    from core.api_server import create_app
    from core.engine import Engine

    with TestClient(create_app(Engine(settings))) as c:
        yield c


def test_install_all_api_lead_only_and_reports_job(client, tmp_path):
    inst = client.app.state.toolchain_installer
    inst.manager = _manager(tmp_path / "tools-root")
    member = {"X-Dev-Role": "member"}
    assert client.post("/api/admin/toolchains/install-all", headers=member, json={}).status_code == 403
    r = client.post("/api/admin/toolchains/install-all", json={})
    assert r.status_code == 200 and r.json()["started"] is True
    inst.wait(20)
    job = client.get("/api/admin/toolchains").json()["job"]
    assert job["running"] is False and {i["status"] for i in job["items"]} == {"done", "failed"}


def test_panel_wiring():
    panel = (ROOT / "dashboard/src/components/ToolchainPanel.tsx").read_text(encoding="utf-8")
    assert "toolchainInstallAll" in panel and "팀원 PC에는 아무것도 설치할 필요가 없습니다" in panel
    assert "winget" not in panel
