"""Core PR 3: IAR 9.2 격리 빌더(Track 1) + 공통 빌드 격리 · 산출물 메타데이터 · .map 델타.

- 핀 미확정이면 두 트랙 모두 생산 .hex 생성을 하드 차단한다(status="blocked_unconfirmed_pin", TC04).
- 원본을 공백 · 한글이 들어간 임시 폴더(검증 빌드/<run_id>/)로 복사하고 기존 Debug/Release/Exe/Obj/List 와
  옛 .hex/.bin/.out 을 모두 지운 뒤 빌드한다. 새 빌드가 실패하면 옛 산출물을 배포하지 않는다(F04).
- .ewp 의 Pre/Post-build 훅은 허용 목록(ielftool)만 받는다. 그 외 명령이 있으면 즉시 중단한다(F02).
- IAR 이 없으면 tool_required 를 돌려주고 가짜 성공을 만들지 않는다.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from .fw_verifier import part_info, req07_pins_verified

OUTPUT_DIRS = {"debug", "release", "exe", "obj", "list", "build", "browseinfo", "settings_out"}
STALE_EXT = {".hex", ".bin", ".elf", ".out", ".map", ".o", ".a", ".lst"}
HOOK_WHITELIST = {"ielftool", "ielftool.exe"}
IAR_BADGE = "IAR 9.2 링크 성공 · 실기 미검증"


class BuildError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def new_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)


def pin_gate(mcu_part: str, pin_states: dict[str, str]) -> Optional[dict]:
    """생산 .hex 사전 안전 잠금. 통과하면 None, 막히면 차단 결과를 돌려준다."""
    ok, missing = req07_pins_verified(pin_states)
    info = part_info(mcu_part) if mcu_part else None
    if not info:
        missing = sorted(set(missing) | {"mcu_part"})
        ok = False
    if ok:
        return None
    return {"status": "blocked_unconfirmed_pin", "missing": missing,
            "message": "핀 · 극성 · 형번이 verified 가 아니어서 생산 .hex 생성을 막았습니다. 호스트 모델체킹과 프로젝트 초안만 제공합니다.",
            "deployable": False}


def prepare_isolated_copy(src: Path, run_id: str, base: Path | None = None) -> tuple[Path, list[str]]:
    """공백 · 한글 경로의 격리 복사본을 만들고, 옛 출력 폴더 · 산출물을 지운다."""
    src = Path(src)
    if not src.is_dir():
        raise BuildError("SOURCE_MISSING", f"프로젝트 폴더가 없습니다: {src}")
    root = Path(base or tempfile.mkdtemp(prefix="rdax_build_")) / "검증 빌드" / run_id
    dest = root / src.name
    removed: list[str] = []

    def _ignore(dirpath: str, names: list[str]) -> list[str]:
        skip = []
        for n in names:
            p = Path(dirpath) / n
            if p.is_symlink():
                skip.append(n)
                removed.append(str(p.relative_to(src)) + " (symlink)")
            elif p.is_dir() and n.lower() in OUTPUT_DIRS:
                skip.append(n)
                removed.append(str(p.relative_to(src)) + "/")
            elif p.is_file() and p.suffix.lower() in STALE_EXT:
                skip.append(n)
                removed.append(str(p.relative_to(src)))
        return skip

    shutil.copytree(src, dest, ignore=_ignore)
    return dest, removed


# ---------------------------------------------------------------------- .ewp 보안 패처
def _hook_allowed(cmd: str) -> bool:
    cmd = (cmd or "").strip()
    if not cmd:
        return True
    if any(ch in cmd for ch in ("&", "|", ";", ">", "<", "`", "$(")):
        return False
    exe = cmd.split()[0].strip('"').replace("\\", "/").rsplit("/", 1)[-1].lower()
    return exe in HOOK_WHITELIST


def patch_ewp(ewp: Path, *, add_defines: list[str] | None = None) -> dict:
    """lxml 로 .ewp 를 읽어 훅을 검사하고, 필요하면 CCDefines 에 정의를 추가한다(외부 엔티티 · 네트워크 비활성)."""
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)
    tree = etree.parse(str(ewp), parser)
    hooks = []
    for el in tree.iter():
        tag = (el.tag if isinstance(el.tag, str) else "").lower()
        if tag in ("prebuild", "postbuild", "cmdline"):
            text = (el.text or "").strip()
            if text:
                hooks.append(text)
                if not _hook_allowed(text):
                    raise BuildError("HOOK_NOT_ALLOWED", f"허용되지 않은 빌드 훅: {text[:120]}")
    added = 0
    for name in tree.iter("name"):
        if (name.text or "").strip() != "CCDefines":
            continue
        option = name.getparent()
        have = {(s.text or "").strip() for s in option.findall("state")}
        for d in add_defines or []:
            if d not in have:
                st = etree.SubElement(option, "state")
                st.text = d
                added += 1
    tree.write(str(ewp), xml_declaration=True, encoding=tree.docinfo.encoding or "UTF-8")
    return {"hooks": hooks, "defines_added": added}


# ---------------------------------------------------------------------- .map · size 해석
def parse_iar_map(text: str) -> dict:
    def grab(label: str) -> Optional[int]:
        m = re.search(r"([\d ,']+)\s+bytes of\s+" + label, text)
        return int(re.sub(r"[ ,']", "", m.group(1))) if m else None

    code, rodata, rw = grab(r"readonly\s+code\s+memory"), grab(r"readonly\s+data\s+memory"), grab(r"readwrite\s+data\s+memory")
    if code is None and rodata is None and rw is None:
        return {"parsed": False}
    return {"parsed": True, "readonly_code": code or 0, "readonly_data": rodata or 0, "readwrite_data": rw or 0,
            "flash_bytes": (code or 0) + (rodata or 0), "ram_bytes": rw or 0,
            "intvec_present": bool(re.search(r"\.intvec", text))}


def parse_gnu_size(text: str) -> dict:
    """arm-none-eabi-size --format=berkeley 출력."""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 4 and all(p.isdigit() for p in parts[:3]):
            t, d, b = (int(x) for x in parts[:3])
            return {"parsed": True, "text": t, "data": d, "bss": b, "flash_bytes": t + d, "ram_bytes": d + b}
    return {"parsed": False}


def map_delta(cur: dict, baseline: Optional[dict]) -> dict:
    if not baseline or not cur.get("parsed"):
        return {"flash_delta_bytes": None, "ram_delta_bytes": None, "warnings_delta": None}
    return {"flash_delta_bytes": cur.get("flash_bytes", 0) - int(baseline.get("flash_bytes") or 0),
            "ram_delta_bytes": cur.get("ram_bytes", 0) - int(baseline.get("ram_bytes") or 0),
            "warnings_delta": (cur.get("warnings") or 0) - int(baseline.get("warnings") or 0)}


def _publish(files: dict[str, Path], out_dir: Path) -> dict[str, dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = {}
    for kind, path in files.items():
        if path and path.is_file():
            dst = out_dir / path.name
            shutil.copy2(path, dst)
            meta[kind] = {"path": str(dst), "sha256": file_sha256(dst), "bytes": dst.stat().st_size}
    return meta


# ---------------------------------------------------------------------- Track 1: IAR 9.2
def build_iar(project_dir: Path, ewp_rel: str, config: str, *, manager, mcu_part: str,
              pin_states: dict[str, str], out_dir: Path, baseline: Optional[dict] = None,
              run_id: str | None = None, timeout_s: float = 600.0) -> dict:
    gate = pin_gate(mcu_part, pin_states)
    if gate:
        return {**gate, "toolchain": "iar_9.2"}
    req = manager.require("iar_arm_92")
    if req["status"] != "ok":
        return {**req, "toolchain": "iar_9.2", "deployable": False}
    if "ielftool" not in (req.get("paths") or {}):
        return {"status": "tool_required", "missing_tool_id": "iar_arm_92", "detail": "ielftool 미검출",
                "toolchain": "iar_9.2", "deployable": False}
    rid = run_id or new_run_id()
    work, removed = prepare_isolated_copy(Path(project_dir), rid)
    ewp = (work / ewp_rel).resolve()
    if work.resolve() not in ewp.parents or not ewp.is_file():
        return {"status": "build_failed", "code": "EWP_MISSING", "toolchain": "iar_9.2", "deployable": False}
    try:
        patch = patch_ewp(ewp, add_defines=["RDAX_PIN_CONFIRMED_REQ07=1"])
    except BuildError as exc:
        return {"status": "build_failed", "code": exc.code, "message": exc.message, "toolchain": "iar_9.2",
                "deployable": False, "stale_removed": removed}
    t0 = time.perf_counter()
    proc = subprocess.run([req["paths"]["iarbuild"], str(ewp), "-build", config, "-log", "all"],
                          capture_output=True, text=True, timeout=timeout_s, cwd=str(ewp.parent))
    log = (proc.stdout or "") + (proc.stderr or "")
    outs = sorted(work.rglob("*.out"), key=lambda p: p.stat().st_mtime)
    if proc.returncode != 0 or not outs:
        return {"status": "build_failed", "code": "IAR_BUILD_FAILED", "toolchain": "iar_9.2", "deployable": False,
                "log_tail": log[-3000:], "stale_removed": removed, "run_id": rid}
    elf = outs[-1]
    hexes = [p for p in work.rglob("*.hex")]
    hex_path = hexes[0] if hexes else elf.with_suffix(".hex")
    if not hexes:
        conv = subprocess.run([req["paths"]["ielftool"], "--ihex", "--verbose", str(elf), str(hex_path)],
                              capture_output=True, text=True, timeout=120)
        if conv.returncode != 0 or not hex_path.is_file():
            return {"status": "build_failed", "code": "IELFTOOL_FAILED", "toolchain": "iar_9.2", "deployable": False,
                    "log_tail": (conv.stdout + conv.stderr)[-2000:], "run_id": rid}
    maps = list(work.rglob("*.map"))
    mem = parse_iar_map(maps[0].read_text(encoding="utf-8", errors="replace")) if maps else {"parsed": False}
    mem["warnings"] = len(re.findall(r"\bWarning\[", log))
    published = _publish({"hex": hex_path, "elf": elf, "map": maps[0] if maps else None}, Path(out_dir) / rid)
    return {"status": "built", "toolchain": "iar_9.2", "verification_badge": IAR_BADGE, "run_id": rid,
            "hex_sha256": published.get("hex", {}).get("sha256"), "elf_sha256": published.get("elf", {}).get("sha256"),
            "flash_bytes": mem.get("flash_bytes"), "ram_bytes": mem.get("ram_bytes"), "memory": mem,
            **map_delta(mem, baseline), "artifacts": published, "stale_removed": removed,
            "hooks": patch["hooks"], "elapsed_s": round(time.perf_counter() - t0, 2), "deployable": True,
            "bench_verified": False}
