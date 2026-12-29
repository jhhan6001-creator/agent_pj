"""코어 PR 3: 하이퍼그래프 ERC · 최소 절단 · Sugiyama 다중 시트 · 3단계 회로 모음집 파서 · 오픈 툴체인 관리자 ·
Codex fw_implement 고정 경로 · GD32F310 핀 CSP · 호스트 BMC(CEGAR) · IAR/ARM GCC 이중 .hex 빌더.

시험 ID: F01~F04 (실기 지적 4건 회귀), TC01~TC04 (툴체인 · 빌드 안전), REQ-07 합성 End-to-End.
모든 데이터는 합성 값이다. 실제 회로도 · 사내 원본 · 보드 플래시 · 외부 다운로드를 쓰지 않는다.
ARM GCC · 호스트 GCC 가 없는 환경(CI)에서는 해당 실빌드 시험만 건너뛴다(가짜 통과 없음).
"""
from __future__ import annotations

import io
import json
import shutil
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core import circuit_erc as ce
from core import schematic_pdf as sp
from core.api_server import create_app
from core.arm_gcc_builder import GCC_BADGE, build_gcc, linker_script, self_test
from core.connect_jobs import FW_IMPLEMENT_KIND, FwCodexUnavailable, Jobs
from core.fw_implement import ResponseRejected, apply_response, build_request, parse_response, slice_c_source, text_sha256
from core.fw_verifier import (SI_HEADER, cegar, generate_board_c, generate_safety_interlock, package_pin_table,
                              part_info, pin_csp, req07_pins_verified, run_bmc, verification_badges)
from core.iar_assembler import (BuildError, build_iar, map_delta, parse_gnu_size, parse_iar_map, patch_ewp, pin_gate,
                                prepare_isolated_copy)
from core.toolchain_manager import ToolchainError, ToolchainManager, extract_archive, platform_key, sha256_bytes

from .conftest import make_engine

ROOT = Path(__file__).resolve().parents[1]
TUNNEL = {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7"}
LEAD = "lead@example.com"
KIM = "kim@example.com"
LEAD_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": LEAD}
KIM_H = {**TUNNEL, "Cf-Access-Authenticated-User-Email": KIM}
VERIFIED = {"SIG-CHG-PRESENT.pin": "verified", "SIG-CHG-PRESENT.asserted_level": "verified", "mcu_part": "verified"}


def _arm_gcc(tmp_path) -> ToolchainManager:
    mgr = ToolchainManager(tmp_path / "tc")
    if mgr.detect("arm_none_eabi_gcc").status != "ok":
        pytest.skip("arm-none-eabi-gcc 미설치 환경")
    return mgr


def _host_gcc() -> str:
    gcc = shutil.which("gcc") or shutil.which("cc")
    if not gcc:
        pytest.skip("호스트 GCC 미설치 환경")
    return gcc


# ====================================================================== F01: 선택 패키지 핀만 노출
def test_f01_package_pin_table_only_selected_package():
    k8 = package_pin_table("GD32F310K8T6")
    c8 = package_pin_table("GD32F310C8T6")
    assert k8["package"] == "LQFP32" and c8["package"] == "LQFP48"
    assert len(k8["pins"]) == 25 and len(c8["pins"]) == 39
    extra = sorted(set(c8["pins"]) - set(k8["pins"]))
    assert extra, "LQFP48 에만 있는 핀이 있어야 한다"
    res = pin_csp([{"signal_id": "SIG-X", "pin": extra[0], "function": "gpio_in", "epistemic_state": "verified"}],
                  "GD32F310K8T6")
    assert not res["ok"] and res["violations"][0]["code"] == "PIN_NOT_IN_PACKAGE"
    tssop = package_pin_table("GD32F310F8P6")
    assert tssop["status"] == "unknown" and tssop["pins"] == []
    assert package_pin_table("GD32F999")["status"] == "unknown"


def test_pin_csp_rules():
    base = {"epistemic_state": "verified"}
    ok = pin_csp([{**base, "signal_id": "SIG-CHG-PRESENT", "pin": "PA0", "function": "exti"},
                  {**base, "signal_id": "SIG-DRV-EN", "pin": "PB0", "function": "gpio_out"}], "GD32F310C8T6")
    assert ok["ok"] and ok["status"] == "ok" and ok["elapsed_ms"] < 1000
    exti = pin_csp([{**base, "signal_id": "A", "pin": "PA3", "function": "exti"},
                    {**base, "signal_id": "B", "pin": "PB3", "function": "exti"}], "GD32F310C8T6")
    assert [v["code"] for v in exti["violations"]] == ["EXTI_LINE_CONFLICT"]
    dbl = pin_csp([{**base, "signal_id": "A", "pin": "PA1"}, {**base, "signal_id": "B", "pin": "PA1"}], "GD32F310C8T6")
    assert "PIN_DOUBLE_USE" in [v["code"] for v in dbl["violations"]]
    five = pin_csp([{**base, "signal_id": "A", "pin": "PA0", "voltage_v": 5.0}], "GD32F310C8T6")
    assert "FIVE_V_NOT_TOLERANT" in [v["code"] for v in five["violations"]]
    res = pin_csp([{**base, "signal_id": "A", "pin": "PA6", "resource": "TIMER2_CH0"},
                   {**base, "signal_id": "B", "pin": "PA7", "resource": "TIMER2_CH0"}], "GD32F310C8T6")
    codes = [v["code"] for v in res["violations"]]
    assert "RESOURCE_DOUBLE_USE" in codes and any(w["code"] == "AF_MAP_UNVERIFIED" for w in res["warnings"])
    swd = pin_csp([{**base, "signal_id": "A", "pin": "PA13"}], "GD32F310C8T6")
    assert swd["ok"] and swd["warnings"][0]["code"] == "SWD_PIN_USED"
    unk = pin_csp([{"signal_id": "A", "pin": "PA2", "epistemic_state": "extracted"}], "GD32F310C8T6")
    assert not unk["ok"] and unk["status"] == "unknown"


# ====================================================================== F02: .ewp 빌드 훅 화이트리스트
EWP = """<?xml version="1.0" encoding="UTF-8"?>
<project><configuration><name>Release</name>
<settings><data><option><name>CCDefines</name><state>GD32F310</state></option></data></settings>
<settings><data><prebuild>{pre}</prebuild><postbuild>{post}</postbuild></data></settings>
</configuration></project>
"""


def test_f02_ewp_hooks_whitelist(tmp_path):
    good = tmp_path / "good.ewp"
    good.write_text(EWP.format(pre="", post='ielftool --ihex "$TARGET_PATH$" out.hex'), encoding="utf-8")
    res = patch_ewp(good, add_defines=["RDAX_PIN_CONFIRMED_REQ07=1"])
    assert res["defines_added"] == 1 and "RDAX_PIN_CONFIRMED_REQ07=1" in good.read_text(encoding="utf-8")
    assert patch_ewp(good, add_defines=["RDAX_PIN_CONFIRMED_REQ07=1"])["defines_added"] == 0
    for hook in ("cmd /c del C:\\x", "ielftool a b & curl http://x", "powershell -c x", "ielftool `x`"):
        bad = tmp_path / "bad.ewp"
        bad.write_text(EWP.format(pre="", post=hook.replace("&", "&amp;")), encoding="utf-8")
        with pytest.raises(BuildError) as ei:
            patch_ewp(bad)
        assert ei.value.code == "HOOK_NOT_ALLOWED"


def test_f02_ewp_external_entity_not_resolved(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET", encoding="utf-8")
    ewp = tmp_path / "xxe.ewp"
    ewp.write_text(f'<?xml version="1.0"?><!DOCTYPE p [<!ENTITY x SYSTEM "file://{secret}">]>'
                   "<project><configuration><settings><data><option><name>CCDefines</name><state>&x;</state>"
                   "</option></data></settings></configuration></project>", encoding="utf-8")
    patch_ewp(ewp, add_defines=["A=1"])
    assert "SECRET" not in ewp.read_text(encoding="utf-8")


# ====================================================================== F03: fw_implement 는 Codex 고정
def _prefs(allowed: set[str]):
    return SimpleNamespace(allowed=lambda _email, p: p in allowed)


def test_f03_fw_implement_pinned_to_codex():
    jobs = Jobs()
    assert jobs.preferred("pc1", _prefs({"codex", "claude"}), "a@x", kind=FW_IMPLEMENT_KIND) == "codex"
    with pytest.raises(FwCodexUnavailable):
        jobs.preferred("pc1", _prefs({"claude"}), "a@x", kind=FW_IMPLEMENT_KIND)
    jobs.cooldown["pc1"] = 10 ** 12  # Codex 한도 대기 중에도 Claude 로 넘어가지 않는다
    with pytest.raises(FwCodexUnavailable):
        jobs.preferred("pc1", _prefs({"codex", "claude"}), "a@x", kind=FW_IMPLEMENT_KIND)
    assert jobs.preferred("pc1", _prefs({"codex", "claude"}), "a@x") == "claude"  # 일반 질문은 기존 동작


# ====================================================================== F04: 격리 복사 · 옛 산출물 제거
def test_f04_isolated_copy_removes_stale(tmp_path):
    src = tmp_path / "Proj A"
    (src / "User").mkdir(parents=True)
    (src / "User" / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
    (src / "Debug" / "Exe").mkdir(parents=True)
    (src / "Debug" / "Exe" / "old.hex").write_text(":00000001FF\n", encoding="utf-8")
    (src / "old.map").write_text("x", encoding="utf-8")
    (src / "User" / "stale.o").write_bytes(b"\0")
    dest, removed = prepare_isolated_copy(src, "run1", base=tmp_path / "out")
    assert "검증 빌드" in str(dest) and (dest / "User" / "main.c").is_file()
    assert not (dest / "Debug").exists() and not (dest / "old.map").exists() and not (dest / "User" / "stale.o").exists()
    assert any("Debug" in r for r in removed) and "old.map" in removed
    with pytest.raises(BuildError):
        prepare_isolated_copy(tmp_path / "none", "run2", base=tmp_path / "out")


def test_map_and_size_parsers():
    iar = "  12 345 bytes of readonly  code memory\n   1 024 bytes of readonly  data memory\n   2 048 bytes of readwrite data memory\n"
    m = parse_iar_map(iar)
    assert m["parsed"] and m["flash_bytes"] == 12345 + 1024 and m["ram_bytes"] == 2048
    g = parse_gnu_size("   text\t   data\t    bss\t    dec\t    hex\tfilename\n    400\t      4\t      8\t    412\t    19c\tf.elf\n")
    assert g["flash_bytes"] == 404 and g["ram_bytes"] == 12
    d = map_delta(g, {"flash_bytes": 300, "ram_bytes": 12})
    assert d["flash_delta_bytes"] == 104 and d["ram_delta_bytes"] == 0
    assert map_delta(g, None)["flash_delta_bytes"] is None
    assert parse_iar_map("garbage")["parsed"] is False


# ====================================================================== TC02 · TC03: 툴체인 관리자
def _tar_gz(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _fake_manifest(archive: str = "tar.gz") -> dict:
    return {"flash_tools_denied": ["openocd"], "tools": {
        "demo_tool": {"license": "MIT", "license_open": True, "auto_install": True, "version": "1.0",
                      "env_dir": "RDAX_DEMO_DIR", "executables": {"bin": ["demo-bin", "demo-bin.exe"]},
                      "allowed_hosts": ["downloads.example.org"],
                      "artifacts": {platform_key(): {"url": None, "sha256": None, "archive": archive}},
                      "install_hint": "공식 주소를 고정하십시오."},
        "iar_arm_92": {"license": "Commercial", "license_open": False, "auto_install": False, "version": "9.2",
                       "env_dir": "RDAX_IAR_DIR", "executables": {"iarbuild": ["iarbuild.exe"]}, "install_hint": "IAR 설치 필요"},
        "openocd": {"license": "GPL", "license_open": True, "auto_install": True, "version": "0",
                    "executables": {"x": ["openocd"]}},
    }}


def test_tc02_hash_mismatch_aborts_and_cleans(tmp_path):
    payload = _tar_gz({"demo/bin/demo-bin": b"#!/bin/sh\necho demo 1.0\n"})
    calls = []
    mgr = ToolchainManager(tmp_path, _fake_manifest(), downloader=lambda u: calls.append(u) or payload,
                           env={}, which=lambda _n: None)
    with pytest.raises(ToolchainError) as ei:
        mgr.install("demo_tool", approved=True)
    assert ei.value.code == "NOT_PINNED" and not calls
    mgr.pin("demo_tool", "https://downloads.example.org/demo-1.0.tar.gz", "0" * 64, archive="tar.gz")
    with pytest.raises(ToolchainError) as ei:
        mgr.install("demo_tool", approved=True)
    assert ei.value.code == "HASH_MISMATCH"
    assert not (tmp_path / "tools" / "demo_tool" / "1.0").exists()
    assert not list((tmp_path / "tools" / "demo_tool").glob(".*partial"))
    mgr.pin("demo_tool", "https://downloads.example.org/demo-1.0.tar.gz", sha256_bytes(payload), archive="tar.gz")
    res = mgr.install("demo_tool", approved=True)
    assert res["status"] == "ok" and res["files"] == 1
    mark = json.loads((tmp_path / "tools" / "demo_tool" / "1.0" / ".rdax_installed.json").read_text(encoding="utf-8"))
    assert mark["sha256"] == sha256_bytes(payload)
    st = mgr.detect("demo_tool")
    assert st.status == "ok" and st.source == "portable"


def test_tc02_pin_and_url_policy(tmp_path):
    mgr = ToolchainManager(tmp_path, _fake_manifest(), downloader=lambda u: b"", env={}, which=lambda _n: None)
    for url in ("http://downloads.example.org/a.tar.gz", "https://evil.example.com/a.tar.gz",
                "https://downloads.example.org.evil.com/a.tar.gz"):
        with pytest.raises(ToolchainError) as ei:
            mgr.pin("demo_tool", url, "a" * 64)
        assert ei.value.code == "URL_NOT_ALLOWED"
    with pytest.raises(ToolchainError) as ei:
        mgr.pin("demo_tool", "https://downloads.example.org/a.tar.gz", "xyz")
    assert ei.value.code == "BAD_SHA256"
    with pytest.raises(ToolchainError) as ei:
        mgr.pin("iar_arm_92", "https://downloads.example.org/a.zip", "a" * 64)
    assert ei.value.code == "NOT_INSTALLABLE"
    mgr.pin("demo_tool", "https://downloads.example.org/a.tar.gz", "a" * 64)
    with pytest.raises(ToolchainError) as ei:
        mgr.install("demo_tool")  # 승인 없음 · 자동 정책 꺼짐
    assert ei.value.code == "APPROVAL_REQUIRED"
    assert mgr.policy()["auto_provision_open_tools"] is False
    assert mgr.set_policy(True)["auto_provision_open_tools"] is True


def test_tc02_archive_traversal_rejected(tmp_path):
    for name in ("../evil.sh", "/abs/evil.sh", "a/../../evil.sh"):
        with pytest.raises(ToolchainError):
            extract_archive(_tar_gz({name: b"x"}), "tar.gz", tmp_path / "x")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../evil.txt", "x")
    with pytest.raises(ToolchainError):
        extract_archive(buf.getvalue(), "zip", tmp_path / "z")
    sym = io.BytesIO()
    with tarfile.open(fileobj=sym, mode="w:gz") as tf:
        info = tarfile.TarInfo("link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tf.addfile(info)
    with pytest.raises(ToolchainError):
        extract_archive(sym.getvalue(), "tar.gz", tmp_path / "s")
    assert not (tmp_path / "evil.sh").exists() and not (tmp_path / "evil.txt").exists()


def test_tc03_missing_tool_is_tool_required_not_success(tmp_path):
    mgr = ToolchainManager(tmp_path, _fake_manifest(), env={}, which=lambda _n: None)
    req = mgr.require("demo_tool")
    assert req["status"] == "tool_required" and req["missing_tool_id"] == "demo_tool"
    with pytest.raises(ToolchainError) as ei:
        mgr.install("iar_arm_92", approved=True)
    assert ei.value.code == "COMMERCIAL_TOOL"
    with pytest.raises(ToolchainError) as ei:
        mgr.install("openocd", approved=True)
    assert ei.value.code == "FLASH_TOOL_DENIED"
    real = ToolchainManager(tmp_path / "r", env={}, which=lambda _n: None)
    proj = tmp_path / "P"
    (proj / "User").mkdir(parents=True)
    (proj / "User" / "main.c").write_text("int main(void){for(;;);}\n", encoding="utf-8")
    iar = build_iar(proj, "P.ewp", "Release", manager=real, mcu_part="GD32F310C8T6", pin_states=VERIFIED,
                    out_dir=tmp_path / "o")
    assert iar["status"] == "tool_required" and iar["missing_tool_id"] == "iar_arm_92" and iar["deployable"] is False
    gcc = build_gcc(proj, manager=real, mcu_part="GD32F310C8T6", pin_states=VERIFIED, out_dir=tmp_path / "o")
    assert gcc["status"] == "tool_required" and gcc["deployable"] is False


def test_real_manifest_has_no_fabricated_pins_and_denies_flash_tools():
    mf = json.loads((ROOT / "core" / "toolchain_manifest.json").read_text(encoding="utf-8"))
    for tid, spec in mf["tools"].items():
        for art in (spec.get("artifacts") or {}).values():
            assert art.get("sha256") in (None, "") or len(art["sha256"]) == 64, tid
        assert tid not in mf["flash_tools_denied"]
    assert mf["tools"]["iar_arm_92"]["license_open"] is False and mf["tools"]["iar_arm_92"]["auto_install"] is False
    assert {"st-flash", "jlink", "pyocd"} <= set(mf["flash_tools_denied"])  # OpenOCD 는 PC 에 내주려고 보관한다(ADR 066)


# ====================================================================== TC04: 핀 미확정 → 생산 .hex 차단
def test_tc04_unconfirmed_pin_blocks_production_hex(tmp_path):
    gate = pin_gate("GD32F310C8T6", {"SIG-CHG-PRESENT.pin": "extracted", "mcu_part": "verified"})
    assert gate["status"] == "blocked_unconfirmed_pin" and gate["deployable"] is False
    assert "SIG-CHG-PRESENT.asserted_level" in gate["missing"]
    assert pin_gate("GD32F999", VERIFIED)["status"] == "blocked_unconfirmed_pin"
    assert pin_gate("GD32F310C8T6", VERIFIED) is None
    mgr = ToolchainManager(tmp_path, env={}, which=lambda _n: None)
    res = build_gcc(tmp_path / "missing", manager=mgr, mcu_part="GD32F310C8T6", pin_states={}, out_dir=tmp_path / "o")
    assert res["status"] == "blocked_unconfirmed_pin"
    board = generate_board_c([{"signal_id": "SIG-CHG-PRESENT", "pin": "PA0"}], {})
    assert "#error" in board and "RDAX_PIN_CONFIRMED_REQ07" in board
    assert "#error" not in generate_board_c([], VERIFIED)
    assert req07_pins_verified(VERIFIED) == (True, [])


def test_linker_script_from_catalog():
    ld = linker_script("GD32F310K6T6")
    info = part_info("GD32F310K6T6")
    assert f"LENGTH = {info['flash_kb']}K" in ld and f"LENGTH = {info['ram_kb']}K" in ld
    assert "ORIGIN = 0x08000000" in ld and "ORIGIN = 0x20000000" in ld


# ====================================================================== TC01: 오픈 ARM GCC 실빌드 (.hex)
def test_tc01_arm_gcc_self_test_builds_hex(tmp_path):
    mgr = _arm_gcc(tmp_path)
    res = self_test(mgr, tmp_path / "out")
    assert res["status"] == "built", res.get("log_tail")
    assert res["verification_badge"] == GCC_BADGE and res["deployable"] is False and res["bench_verified"] is False
    assert res["iar_link_verified"] is False and res["memory_fits"] is True
    hexf = Path(res["artifacts"]["hex"]["path"])
    lines = hexf.read_text(encoding="ascii").splitlines()
    assert lines[0] == ":020000040800F2" and lines[-1] == ":00000001FF"
    for ln in lines:
        raw = bytes.fromhex(ln[1:])
        assert sum(raw) % 256 == 0
    assert res["hex_sha256"] == res["artifacts"]["hex"]["sha256"]


# ====================================================================== ERC · 최소 절단 · 다중 시트
def _req07_topology(hw_cutoff: bool, fw_level: str = "low", test_edge: str = "falling") -> ce.Topology:
    pins = [
        {"comp_id": "U2", "pin_no": "PG", "elec_type": "OC"},
        {"comp_id": "U1", "pin_no": "PA0", "elec_type": "IN", "voltage_domain": "3V3"},
        {"comp_id": "U1", "pin_no": "PB0", "elec_type": "OUT", "voltage_domain": "3V3"},
        {"comp_id": "R1", "pin_no": "1", "elec_type": "PASSIVE"}, {"comp_id": "R1", "pin_no": "2", "elec_type": "PASSIVE"},
        {"comp_id": "Q1", "pin_no": "G", "elec_type": "IN"},
        {"comp_id": "R2", "pin_no": "1", "elec_type": "PASSIVE"}, {"comp_id": "R2", "pin_no": "2", "elec_type": "PASSIVE"},
        {"comp_id": "Q2", "pin_no": "G", "elec_type": "IN"}, {"comp_id": "Q2", "pin_no": "D", "elec_type": "OC"},
    ]
    nets = [
        {"net_id": "N_CHG", "signal_id": "SIG-CHG-PRESENT", "asserted_level": "low", "epistemic_state": "verified",
         "pins": [["U2", "PG"], ["U1", "PA0"]] + ([["R2", "1"]] if hw_cutoff else [])},
        {"net_id": "N_DRV", "signal_id": "SIG-DRV-EN", "epistemic_state": "verified",
         "pins": [["U1", "PB0"], ["R1", "1"]] + ([["Q2", "D"]] if hw_cutoff else [])},
        {"net_id": "N_GATE", "epistemic_state": "extracted", "pins": [["R1", "2"], ["Q1", "G"]]},
    ]
    comps = [{"refdes": "U1", "block": "mcu"}, {"refdes": "U2", "block": "charger"},
             {"refdes": "R1", "block": "drive"}, {"refdes": "Q1", "block": "drive"}]
    if hw_cutoff:
        nets.append({"net_id": "N_Q2G", "epistemic_state": "verified", "pins": [["R2", "2"], ["Q2", "G"]]})
        comps += [{"refdes": "R2", "block": "drive"}, {"refdes": "Q2", "block": "drive"}]
    return ce.Topology.from_dict({
        "components": comps, "pins": pins, "nets": nets, "requirements": {"independent_hw_cutoff": True},
        "fw_board_cfg": {"SIG-CHG-PRESENT": {"active_level": fw_level}},
        "tests": [{"signal_id": "SIG-CHG-PRESENT", "trigger_edge": test_edge}]})


def test_erc_independent_cutoff_min_cut():
    bad = ce.run_erc(_req07_topology(hw_cutoff=False))
    assert bad["status"] == "error" and bad["cutoff_proof"]["status"] == "mcu_only"
    assert bad["cutoff_proof"]["single_point"] and bad["cutoff_proof"]["min_vertex_cut"] == ["U1"]
    assert "ERC_ERROR_NO_INDEPENDENT_CUTOFF" in [f["code"] for f in bad["findings"]]
    good = ce.run_erc(_req07_topology(hw_cutoff=True))
    assert good["status"] == "ok" and good["cutoff_proof"]["status"] == "independent"
    assert not good["cutoff_proof"]["single_point"] and "U1" in good["cutoff_proof"]["min_vertex_cut"]
    assert "ERC_INFO_UNVERIFIED_NET" in [f["code"] for f in good["findings"]]


def test_erc_polarity_contention_floating_level():
    pol = ce.run_erc(_req07_topology(True, fw_level="high"))
    assert "ERC_ERROR_POLARITY" in [f["code"] for f in pol["findings"]]
    edge = ce.run_erc(_req07_topology(True, test_edge="rising"))
    assert "ERC_ERROR_POLARITY" in [f["code"] for f in edge["findings"]]
    t = ce.Topology.from_dict({
        "components": [{"refdes": r} for r in ("U1", "U2", "U3", "U4")],
        "pins": [{"comp_id": "U1", "pin_no": "1", "elec_type": "OUT", "voltage_domain": "3V3"},
                 {"comp_id": "U2", "pin_no": "1", "elec_type": "OUT", "voltage_domain": "3V3"},
                 {"comp_id": "U3", "pin_no": "1", "elec_type": "IN", "voltage_domain": "3V3"},
                 {"comp_id": "U4", "pin_no": "1", "elec_type": "IN", "voltage_domain": "5V"},
                 {"comp_id": "U4", "pin_no": "2", "elec_type": "IN"}],
        "nets": [{"net_id": "A", "pins": [["U1", "1"], ["U2", "1"]], "epistemic_state": "verified"},
                 {"net_id": "B", "pins": [["U4", "2"]], "epistemic_state": "verified"},
                 {"net_id": "C", "pins": [["U3", "1"], ["U4", "1"], ["U1", "1"]], "epistemic_state": "verified"}]})
    codes = [f["code"] for f in ce.run_erc(t)["findings"]]
    assert {"ERC_ERROR_CONTENTION", "ERC_WARN_FLOATING_INPUT", "ERC_ERROR_LEVEL_MISMATCH"} <= set(codes)
    unk = ce.Topology.from_dict({"components": [], "nets": [], "fw_board_cfg": {"SIG-X": {"active_level": "unknown"}}})
    assert ce.run_erc(unk)["findings"][0]["code"] == "ERC_UNKNOWN_POLARITY"


def test_sheets_split_without_losing_edges(tmp_path):
    comps, pins, nets = [], [], []
    for blk in ("power", "mcu", "drive"):
        for i in range(10):
            comps.append({"refdes": f"{blk[0].upper()}{i}", "block": blk})
    refs = [c["refdes"] for c in comps]
    for i in range(len(refs) - 1):
        a, b = refs[i], refs[i + 1]
        pins += [{"comp_id": a, "pin_no": "o", "elec_type": "OUT"}, {"comp_id": b, "pin_no": "i", "elec_type": "IN"}]
        nets.append({"net_id": f"N{i}", "pins": [[a, "o"], [b, "i"]], "epistemic_state": "verified" if i % 2 else "unknown"})
    topo = ce.Topology.from_dict({"components": comps, "pins": pins, "nets": nets})
    lay = ce.layout_sheets(topo)
    assert len(lay["sheets"]) >= 3 and all(len(s["nodes"]) <= ce.SHEET_MAX_NODES for s in lay["sheets"])
    assert lay["edges_kept"] == lay["edges_total"] and lay["off_sheet_connectors"]
    assert all(c["direction"] == "bidirectional" for c in lay["off_sheet_connectors"])
    out = ce.export_all(topo, tmp_path)
    assert out["sheets"] == len(lay["sheets"])
    svg = "".join((tmp_path / f"topology_sheet{i}.svg").read_text(encoding="utf-8") for i in range(1, out["sheets"] + 1))
    assert "? 미확인" in svg and "stroke-dasharray" in svg
    for f in ("net_signals.csv", "pinmap.csv", "probes.csv", "bom_review.xlsx"):
        assert (tmp_path / f).is_file()


# ====================================================================== 3단계 회로 모음집 파서
KICAD_NET = """(export (version "E")
 (components
  (comp (ref "R1") (value "10k"))
  (comp (ref "U1") (value "GD32F310K8T6")))
 (nets
  (net (code "1") (name "/SIG-CHG-PRESENT")
   (node (ref "R1") (pin "1"))
   (node (ref "U1") (pin "PA0")))
  (net (code "2") (name "GND")
   (node (ref "R1") (pin "2")))))
"""


def test_tier0_netlists_and_bom(tmp_path):
    k = sp.parse_kicad_net(KICAD_NET)
    assert [n["net_id"] for n in k["nets"]] == ["SIG-CHG-PRESENT", "GND"]
    assert k["nets"][0]["pins"] == [["R1", "1"], ["U1", "PA0"]] and k["nets"][0]["confidence"] == 1.0
    ipc = ("P  JOB synthetic\n317GND             R1    -2      D0300PA00X+001000Y+002000\n"
           "317SIG-CHG         U1    -PA0    D0300PA00X+001000Y+002000\n317SIG-CHG         VIA   -       D0300\n999\n")
    i = sp.parse_ipc356(ipc)
    assert {n["net_id"]: n["pins"] for n in i["nets"]} == {"GND": [["R1", "2"]], "SIG-CHG": [["U1", "PA0"]]}
    bom = tmp_path / "bom.csv"
    bom.write_text("Reference,Value\nR1 R2,10k\nU1,GD32F310K8T6\nX9,ignored\n", encoding="utf-8")
    rows = sp.parse_bom(bom)
    assert [r["refdes"] for r in rows] == ["R1", "R2", "U1"]
    (tmp_path / "a.net").write_text(KICAD_NET, encoding="utf-8")
    t0 = sp.tier0([tmp_path / "a.net", bom])
    assert t0["confidence"] == 1.0 and len(t0["nets"]) == 2 and len(t0["components"]) == 5


def test_tier1_junction_vs_crossing_and_tier2_requests(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    pg = doc.new_page(width=400, height=300)
    pg.draw_line((50, 100), (250, 100))
    pg.draw_line((150, 50), (150, 200))
    pg.draw_circle((150, 100), 2, fill=(0, 0, 0), color=(0, 0, 0))
    pg.draw_line((50, 250), (250, 250))
    pg.draw_line((200, 220), (200, 280))
    pg.insert_text((40, 95), "R1", fontsize=8)
    pg.insert_text((255, 103), "SIG-CHG-PRESENT", fontsize=8)
    raster = doc.new_page(width=200, height=200)
    raster.insert_image(pymupdf.Rect(10, 10, 100, 100), pixmap=pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0))
    path = tmp_path / "s.pdf"
    doc.save(path)
    res = sp.parse_pdf(path)
    page = res["pages"][0]
    assert {(c["x"], c["y"], c["junction"]) for c in page["crossings"]} == {(150.0, 100.0, True), (200.0, 250.0, False)}
    joined = next(n for n in page["nets"] if n["net_id"] == "SIG-CHG-PRESENT")
    assert joined["segments"] == 2 and joined["refdes"] == ["R1"] and joined["confidence"] == 0.9
    assert all(n["epistemic_state"] == "extracted" for n in page["nets"])
    assert sum(1 for n in page["nets"] if n["segments"] == 1) == 2  # 접속점 없는 교차는 분리
    req = res["tier2_requests"]
    assert len(req) == 1 and req[0]["page"] == 2 and req[0]["dpi"] == 300
    assert req[0]["needs_evidence"] and req[0]["pin_binding_allowed"] is False


# ====================================================================== Codex fw_implement 슬라이스 · 응답 계약
SRC = """/* header { not code } */
#include "a.h"
typedef struct { int a; } cfg_t;
static int helper(int x) { const char *s = "}{"; return x + (s[0] == '}'); }
int api(void)
{
    /* } */
    return helper(1);
}
"""


def test_slicer_and_request():
    units = {u.name: u for u in slice_c_source(SRC)}
    assert {"cfg_t", "helper", "api"} <= set(units)
    assert units["api"].text.strip().startswith("int api") and units["api"].text.rstrip().endswith("}")
    req = build_request("User/a.c", SRC, "api", contract_header=SI_HEADER, requirement="REQ-07",
                        requirement_ids=["REQ-07"])
    assert req["provider"] == "codex" and req["base_sha256"] == text_sha256(SRC) and "helper(1)" in req["unit"]["text"]
    with pytest.raises(KeyError):
        build_request("User/a.c", SRC, "nope", contract_header="", requirement="", requirement_ids=[])


def _resp(**kw) -> dict:
    base = {"path": "User/a.c", "base_sha256": text_sha256(SRC), "hunks": [{"old": "return helper(1);", "new": "return helper(2);"}],
            "requirement_ids": ["REQ-07"], "tests": ["Tests/bmc_req07.c"], "assumptions": []}
    base.update(kw)
    return base


def test_codex_response_contract(tmp_path):
    with pytest.raises(ResponseRejected) as ei:
        parse_response(json.dumps(_resp())[:-5])
    assert ei.value.code == "TRUNCATED"
    for bad, code in ((_resp(path="../x.c"), "PATH_ESCAPE"), (_resp(path="/etc/x.c"), "PATH_ESCAPE"),
                      (_resp(path="C:/x.c"), "PATH_ESCAPE"), (_resp(path="User/x.py"), "EXT_NOT_ALLOWED"),
                      (_resp(hunks="diff"), "HUNKS_INVALID"), (_resp(tests="x"), "CONTRACT_TYPES"),
                      ({**_resp(), "extra": 1}, "CONTRACT_KEYS")):
        with pytest.raises(ResponseRejected) as ei:
            parse_response(json.dumps(bad))
        assert ei.value.code == code
    (tmp_path / "User").mkdir()
    (tmp_path / "User" / "a.c").write_text(SRC, encoding="utf-8")
    out = apply_response(tmp_path, parse_response(json.dumps(_resp())))
    assert "helper(2)" in (tmp_path / "User" / "a.c").read_text(encoding="utf-8") and out["hunks"] == 1
    with pytest.raises(ResponseRejected) as ei:
        apply_response(tmp_path, _resp())  # 기준 해시가 바뀌었으므로 거부
    assert ei.value.code == "BASE_MISMATCH"


# ====================================================================== 호스트 BMC · CEGAR
def test_bmc_generated_interlock_passes_and_mutation_fails():
    gcc = _host_gcc()
    src = generate_safety_interlock()["User/safety_interlock.c"]
    assert "chg_stat_charging" not in src  # CHG_STAT 은 구동 판정에 쓰지 않는다
    ok = run_bmc(src, gcc=gcc)
    assert ok["status"] == "passed" and ok["drive_reachable"] and ok["states"] > 0
    # 변이: 마지막 구동 판정에서 외부 전원 확인 조건을 빼고, 차단 상태에서도 구동을 허용한다
    bad_src = src.replace("(s->mode == SI_RUNNING) && !s->chg_confirmed", "(s->mode == SI_RUNNING || s->mode == SI_BLOCKED_CHG)", 1)
    assert bad_src != src
    bad = run_bmc(bad_src, gcc=gcc)
    assert bad["status"] == "violated" and bad["property"].startswith("P1") and bad["trace"]
    stat_src = src.replace("if (in->chg_present_raw)", "if (in->chg_present_raw || in->chg_stat_charging)", 1)
    stat = run_bmc(stat_src, gcc=gcc)
    assert stat["status"] == "violated" and stat["property"].startswith("P2")
    auto = generate_safety_interlock("auto")["User/safety_interlock.c"]
    assert run_bmc(auto, gcc=gcc, auto_resume_policy="auto")["status"] == "passed"
    assert run_bmc(auto, gcc=gcc, auto_resume_policy="unknown")["status"] == "violated"
    assert run_bmc(src, gcc=None)["status"] == "tool_required"


def test_cegar_fixes_or_hands_to_human():
    gcc = _host_gcc()
    good = generate_safety_interlock()["User/safety_interlock.c"]
    broken = generate_safety_interlock("auto")["User/safety_interlock.c"]
    seen = []
    fixed = cegar(broken, gcc=gcc, propose_fix=lambda fb, s: seen.append(fb) or good)
    assert fixed["status"] == "passed" and fixed["attempts"] == 1 and seen[0]["trace"]
    stuck = cegar(broken, gcc=gcc, propose_fix=lambda fb, s: s)
    assert stuck["status"] == "needs_human" and len(stuck["history"]) == 3


# ====================================================================== REQ-07 합성 End-to-End
def test_req07_synthetic_end_to_end(tmp_path):
    topo = _req07_topology(hw_cutoff=True)
    erc = ce.run_erc(topo)
    assert erc["status"] == "ok" and erc["cutoff_proof"]["status"] == "independent"
    bindings = [{"signal_id": "SIG-CHG-PRESENT", "pin": "PA0", "function": "exti", "asserted_level": "low",
                 "epistemic_state": "verified"},
                {"signal_id": "SIG-DRV-EN", "pin": "PB0", "function": "gpio_out", "epistemic_state": "verified"}]
    csp = pin_csp(bindings, "GD32F310C8T6")
    assert csp["ok"]
    files = generate_safety_interlock("unknown")
    assert "auto_resume_policy: unknown" in files["User/safety_interlock.c"] or "unknown" in files["User/safety_interlock.c"]
    gcc = shutil.which("gcc")
    bmc = run_bmc(files["User/safety_interlock.c"], gcc=gcc) if gcc else {"status": "tool_required"}
    if gcc:
        assert bmc["status"] == "passed"
    proj = tmp_path / "REQ07 합성"
    (proj / "User").mkdir(parents=True)
    for rel, text in files.items():
        (proj / rel).write_text(text, encoding="utf-8")
    (proj / "User" / "board.c").write_text(generate_board_c(bindings, VERIFIED), encoding="utf-8")
    (proj / "User" / "main.c").write_text(
        '#include "safety_interlock.h"\nextern volatile si_inputs_t board_inputs;\nvoid board_apply(const si_state_t *s);\n'
        "int main(void){ si_state_t s; si_init(&s, 3u); for(;;){ si_inputs_t in = board_inputs; si_step(&s, &in); board_apply(&s);} }\n",
        encoding="utf-8")
    blocked = build_gcc(proj, manager=ToolchainManager(tmp_path / "tc"), mcu_part="GD32F310C8T6",
                        pin_states={**VERIFIED, "SIG-CHG-PRESENT.asserted_level": "unknown"}, out_dir=tmp_path / "o")
    assert blocked["status"] == "blocked_unconfirmed_pin"
    mgr = ToolchainManager(tmp_path / "tc")
    link = None
    if mgr.detect("arm_none_eabi_gcc").status == "ok":
        link = build_gcc(proj, manager=mgr, mcu_part="GD32F310C8T6", pin_states=VERIFIED, out_dir=tmp_path / "o")
        assert link["status"] == "built", link.get("log_tail")
        assert link["deployable"] is True and link["bench_verified"] is False and link["memory_fits"]
    badges = verification_badges(source_ready=True, csp=csp, bmc=bmc, link=link, bench_verified=True)
    assert badges["pin_csp_ok"] and badges["bench_verified"] is False
    assert badges["host_bmc_passed"] is bool(gcc)


# ====================================================================== API · 권한 · 화면
@pytest.fixture()
def client(settings):
    settings.lead_emails = (LEAD,)
    engine = make_engine(settings)
    engine.ops.upsert_user(KIM, slack_user_id="UKIM", display_name="김민수", role="member", discipline="fw")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def test_toolchain_api_lead_only(client, settings, monkeypatch):
    for method, url in (("get", "/api/admin/toolchains"), ("post", "/api/admin/toolchains/check"),
                        ("put", "/api/admin/toolchains/policy"), ("post", "/api/admin/toolchains/ngspice/install"),
                        ("put", "/api/admin/toolchains/ngspice/pin")):
        kw = {"json": {}} if method in ("put", "post") else {}
        assert getattr(client, method)(url, headers=KIM_H, **kw).status_code == 403, url
    r = client.get("/api/admin/toolchains", headers=LEAD_H)
    assert r.status_code == 200
    ids = {t["tool_id"] for t in r.json()["tools"]}
    assert {"iar_arm_92", "arm_none_eabi_gcc", "mingw_gcc", "ngspice"} <= ids
    assert "pyocd" in r.json()["flash_tools_denied"] and "openocd" in ids
    r = client.post("/api/admin/toolchains/iar_arm_92/install", headers=LEAD_H, json={})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "COMMERCIAL_TOOL"
    # 4.28.0: Windows 주소는 매니페스트에 고정돼 있다. 고정값이 없는 플랫폼에서는 계속 거부한다.
    monkeypatch.setattr("core.toolchain_manager.platform_key", lambda: "linux")
    r = client.post("/api/admin/toolchains/arm_none_eabi_gcc/install", headers=LEAD_H, json={})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "NOT_PINNED"
    r = client.put("/api/admin/toolchains/arm_none_eabi_gcc/pin", headers=LEAD_H,
                   json={"url": "https://evil.example.com/x.tar.xz", "sha256": "a" * 64})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "URL_NOT_ALLOWED"
    assert client.post("/api/admin/toolchains/nope/install", headers=LEAD_H, json={}).status_code == 404
    r = client.put("/api/admin/toolchains/policy", headers=LEAD_H, json={"auto_provision_open_tools": True})
    assert r.json()["auto_provision_open_tools"] is True
    assert (Path(settings.data_dir) / "toolchains" / "toolchain_policy.json").is_file()


def test_dashboard_and_prompt_wiring():
    admin = (ROOT / "dashboard" / "src" / "pages" / "AdminConsole.tsx").read_text(encoding="utf-8")
    panel = (ROOT / "dashboard" / "src" / "components" / "ToolchainPanel.tsx").read_text(encoding="utf-8")
    client_ts = (ROOT / "dashboard" / "src" / "api" / "client.ts").read_text(encoding="utf-8")
    assert '"toolchain"' in admin and 'me?.role === "lead"' in admin and "ToolchainPanel" in admin
    assert "api.toolchainInstall" in panel and "/api/admin/toolchains" in client_ts
    from agents.prompts import AGENT_PROMPTS  # noqa: WPS433
    fw = AGENT_PROMPTS["fw_eng"]
    assert "GD32F310" in fw and "IAR" in fw and "fw_implement" in fw
    assert "SIG-CHG-PRESENT" in fw and "CHG_STAT" in fw and "HRTIM" not in fw
