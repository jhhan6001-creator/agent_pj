"""Compare self-contained KiCad files in a fresh directory without project configuration."""
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from ..toolchain_manager import ToolchainManager
from .runner import run


def validate_file(data: bytes, suffix: str) -> None:
    if suffix not in {".kicad_sch", ".kicad_pcb"} or len(data) > 32 * 1024 * 1024 or b"\0" in data:
        raise ValueError("KiCad 형식 또는 크기")
    text = data.decode("utf-8-sig").strip()
    if not re.match(r"\(\s*" + suffix[1:] + r"\s", text) or not text.endswith(")"):
        raise ValueError("KiCad 헤더")
    # Reject linked sheets, embedded archives, custom model files, and expansion of
    # arbitrary environment variables. Only stock KiCad 3D model paths are accepted.
    if re.search(r'(?i)\(\s*"?(sheet|include|embedded_files|image|file|page_layout_descr_file)\b', text):
        raise ValueError("외부 파일 또는 내장 자료")
    text = re.sub(r'\(model\s+"\$\{KICAD(?:8|9|10)_3DMODEL_DIR\}/[\w+-]+\.3dshapes/[\w.+~-]+\.(?:step|stp|wrl)"',
                  "(stock_model", text, flags=re.I)
    if re.search(r'(?i)\(\s*"?model\b|\$\{|%[A-Z_]+%|\\\\\\\\', text):
        raise ValueError("외부 모델 및 환경 변수 참조")


def bounded_read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("KiCad 출력 파일")
    return path.read_bytes()


def schematic_diff(old, new, exe, net_changes):
    nets = []
    for data in (old, new):
        with TemporaryDirectory() as td:
            tmp = Path(td)
            (tmp/"board.kicad_sch").write_bytes(data)
            run([exe, "sch", "export", "netlist", "-o", "board.net", "board.kicad_sch"], tmp)
            text = bounded_read(tmp/"board.net").decode("utf-8")
            if "(export" not in text or "(components" not in text or "(nets" not in text:
                raise ValueError("KiCad 넷리스트 오류")
            nets.append(text)
    changes = net_changes(*nets)
    if len(changes) > 2000 or len(json.dumps(changes)) > 1_000_000:
        raise ValueError("변경 범위 초과")
    if any(not re.fullmatch(r"(?:net:)?[A-Za-z0-9_+~-]{1,80}", row["node"]) for row in changes):
        raise ValueError("지원하지 않는 식별자")
    return dict(connectivity="compared", candidates=changes)


def board_checks(data, exe):
    with TemporaryDirectory() as td:
        tmp = Path(td)
        (tmp/"board.kicad_pcb").write_bytes(data)
        run([exe, "pcb", "drc", "--format", "json", "--exit-code-violations", "-o", "drc.json",
             "board.kicad_pcb"], tmp, allowed=(0, 5))
        report = json.loads(bounded_read(tmp/"drc.json"))
        issues = report["violations"] + report["unconnected_items"] + report.get("schematic_parity", [])
        result = dict(pcb_drc=not issues, drc_count=len(issues), drc=[r["description"][:300] for r in issues[:50]],
                      geometry_check="indeterminate", exports={}, interference="not_run")
        for fmt in ("step", "glb"):
            try:
                run([exe,"pcb","export",fmt,"--board-only","-o","board."+fmt,"board.kicad_pcb"],tmp)
                content = bounded_read(tmp/("board."+fmt))
                if content.startswith(b"ISO-10303-21;" if fmt == "step" else b"glTF"):
                    result["exports"][fmt] = dict(sha256=sha256(content).hexdigest(),size=len(content))
            except (ValueError, OSError):
                continue
        if len(result["exports"]) == 2:
            result["geometry_check"] = "board_only"
        return result


def compare_files(suffix, old, new, tool_root, net_changes):
    is_sch = suffix == ".kicad_sch"
    field = "connectivity" if is_sch else "geometry_check"
    try:
        validate_file(new, suffix)
        if is_sch:
            validate_file(old, suffix)
    except ValueError as err:
        return {field:"not_run", "reason":str(err)[:120], "candidates":[]}
    tool = ToolchainManager(tool_root or Path.cwd()).detect("kicad_cli")
    if tool.status != "ok":
        return {field:"not_run", "reason":"KiCad CLI 필요", "candidates":[]}
    exe = tool.paths["kicad_cli"]
    try:
        return schematic_diff(old, new, exe, net_changes) if is_sch else board_checks(new, exe)
    except (OSError, ValueError, KeyError, TypeError):
        return {field:"indeterminate", "reason":"KiCad 판독 실패 또는 시간 초과", "candidates":[]}
