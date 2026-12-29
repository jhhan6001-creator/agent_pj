"""Platform 4.64.0: 기록 엔진(OpenOCD)을 서버의 필요 도구로 두고 보드가 꽂힌 PC 에 내준다 (ADR 066)."""
import gzip
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from core import flash_engine
from core import toolchain_manager as tm
from core.toolchain_manager import ToolchainError, ToolchainInstaller, ToolchainManager, load_manifest
from .test_platform_4630_fw_flash import ADMIN, BASE, L, PC, c, ok, ready  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr("xpack-openocd-x/" + name, data)
    return buf.getvalue()


FILES = {"bin/openocd.exe": b"MZ synthetic", "openocd/scripts/target/stm32f1x.cfg": b"# synthetic", "README.md": "설명".encode()}


@pytest.fixture
def manager(tmp_path, monkeypatch):
    """실제 매니페스트에서 파일과 지문만 합성 자료로 바꾼 설치기."""
    monkeypatch.setattr(tm, "platform_key", lambda: "win32")
    data, manifest = _zip(FILES), load_manifest()
    spec = manifest["tools"]["openocd"]
    spec["artifacts"]["win32"]["sha256"] = hashlib.sha256(data).hexdigest()
    for name, body in FILES.items():
        (tmp_path / "plain" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "plain" / name).write_bytes(body)
    spec["bundle_sha256"] = hashlib.sha256(flash_engine.pack(tmp_path / "plain")).hexdigest()
    return ToolchainManager(tmp_path / "t", manifest, downloader=lambda _u: data, env={}, which=lambda n: "/usr/bin/" + n)


def test_the_engine_is_one_of_the_tools_the_dashboard_installs(manager):
    st = manager.detect("openocd")
    assert st.status == "tool_required" and st.installable and not st.pin_editable  # PATH 의 다른 판을 이 도구로 보지 않는다
    assert "openocd" in ToolchainInstaller(manager).missing(approved=True)
    assert not flash_engine.ready(manager)
    with pytest.raises(flash_engine.EngineMissing, match="공학 툴체인"):
        flash_engine.package(manager)
    with pytest.raises(ToolchainError) as ei:
        manager.pin("openocd", "https://github.com/other.zip", "a" * 64)
    assert ei.value.code == "NOT_INSTALLABLE"
    assert manager.install("openocd", approved=True)["status"] == "ok"
    assert flash_engine.ready(manager) and manager.detect("openocd").source == "portable"
    raw = gzip.decompress(flash_engine.package(manager))
    assert raw.startswith("RDAX-ENGINE/1\n6 README.md\n12 bin/openocd.exe\n11 openocd/scripts/target/stm32f1x.cfg\n\n설명MZ".encode())
    assert b".rdax_installed" not in raw


def test_changed_files_on_the_server_are_not_handed_out(manager):
    manager.install("openocd", approved=True)
    exe = Path(manager.detect("openocd").paths["openocd"])
    exe.write_bytes(b"MZ other")
    with pytest.raises(flash_engine.EngineMissing, match="다시 설치"):
        flash_engine.package(manager)
    manager.install("openocd", approved=True)
    assert flash_engine.package(manager)


def test_only_an_allowed_pc_gets_the_engine(c, manager):  # noqa: F811
    _hid, did, pc = ready(c, enable=False, allow=False)
    live = c.app.state.toolchains
    live.manifest, live.tools_dir = manager.manifest, manager.tools_dir

    def home():
        return ok(c.get(BASE, headers=L))
    url = PC + "/flash/engine"
    assert c.post(url).status_code == 401
    assert c.post(url, headers=pc).status_code == 403
    ok(c.put(ADMIN, json={"enabled": True}, headers=L))
    assert c.post(url, headers=pc).status_code == 403  # PC 는 아직 허용 전
    ok(c.put(f"{ADMIN}/pcs/{did}", json={"allowed": True}, headers=L))
    res = c.post(url, headers=pc)
    assert res.status_code == 409 and "OpenOCD" in res.json()["detail"] and home()["engine"] is False
    manager.install("openocd", approved=True)
    res = c.post(url, headers=pc)
    assert res.status_code == 200 and home()["engine"] is True
    assert hashlib.sha256(gzip.decompress(res.content)).hexdigest() == manager.spec("openocd")["bundle_sha256"]


def test_server_and_connect_name_the_same_engine():
    spec = json.loads((ROOT / "core" / "toolchain_manifest.json").read_text(encoding="utf-8"))["tools"]["openocd"]
    src = (ROOT / "connect" / "windows" / "Connect.cs").read_text(encoding="utf-8")
    version, sha = re.search(r'Version = "([^"]+)", Sha256 = "([0-9a-f]{64})"', src).groups()
    assert (version, sha) == (spec["version"], spec["bundle_sha256"])
    assert version in spec["artifacts"]["win32"]["url"] and spec["artifacts"]["win32"]["version"] == version
    panel = (ROOT / "dashboard" / "src" / "components" / "ToolchainPanel.tsx").read_text(encoding="utf-8")
    assert "openocd:" in panel
