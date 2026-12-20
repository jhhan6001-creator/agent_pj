"""Server-side MCAD coordinator. No model code, file paths or installation requests are accepted."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile

from .blackboard import safe_name
from .mech_spec import MechSpecLLM, Part
from .toolchain_manager import ToolchainManager

WORKER = Path(__file__).resolve().parents[1] / "scripts" / "cad_worker.py"
NAMES = ("valid", "envelope", "interference", "wall", "dfm", "align", "mass")
OUTPUTS = ("assembly.step", "assembly.glb", "top.stl", "bottom.stl", "tray.stl", "lid.stl",
           "pcb.glb", "report.json", "spec.json")
LOG = logging.getLogger("rdax.mcad")


def skipped(reason: str) -> dict:
    return {"needs": [reason], "files": [], "checks": [
        {"id": f"M{i}", "verifier": "mcad." + key, "status": "skipped", "reason": reason, "findings": []}
        for i, key in enumerate(NAMES, 1)]}


def missing(s: MechSpecLLM) -> list[str]:
    gaps = [key for key in ("envelope_mm", "wall_mm") if getattr(s, key) is None]
    if s.pcb:
        if s.pcb.pos_mm is None:
            gaps.append("pcb.pos_mm")
        if s.pcb.source == "ir" and (len(s.pcb.outline_mm) != 2 or not s.pcb.thickness_mm):
            gaps.append("pcb.outline_mm / thickness_mm")
    if s.battery and (not s.battery.dims_mm or not s.battery.pos_mm):
        gaps.append("battery.dims_mm / pos_mm")
    for aperture in s.buttons + s.windows:
        if not aperture.pos_mm or not aperture.diameter_mm:
            gaps.append(aperture.id + " 중심 및 지름")
    if any(not e.dims_mm or not e.pos_mm for e in s.electrodes):
        gaps.append("전극 크기 및 위치")
    return gaps


def apply_ir(s: MechSpecLLM, ir: dict) -> None:
    if not s.pcb or s.pcb.source != "ir" or not ir:
        return
    by_ref = {p.refdes: p for p in s.pcb.parts}
    for row in ir.get("components", []):
        ref = row["refdes"]
        # Confirmed absence of a height overrides any guessed height from the ME agent.
        if ref not in by_ref:
            by_ref[ref] = Part(refdes=ref)
        by_ref[ref].height_mm = row.get("height_mm")
    s.pcb.parts = list(by_ref.values())
    s.pcb = type(s.pcb).model_validate(s.pcb.model_dump())


def cad_env(tmp):
    env = {k: v for k, v in os.environ.items() if k.upper() in
                   ("PATH","SYSTEMROOT","WINDIR","TEMP","TMP","LOCALAPPDATA","USERPROFILE","LANG")}
    env.update(HOME=tmp, XDG_CACHE_HOME=tmp)
    return env


def build_mcad(spec: MechSpecLLM, destination: Path, tools: ToolchainManager, *, ir=None, pcb_file=None) -> dict:
    """Work in an empty per-run staging area. Publish complete files only."""
    if os.getenv("RDAX_MCAD", "on").lower() == "off":
        return skipped("기구 CAD 사용 안 함")
    tool = tools.detect("cadquery")
    if tool.status != "ok" or tool.source not in ("env", "portable"):
        return skipped("형상 미생성 · 필요 도구: CAD 환경")
    s = spec.model_copy(deep=True)
    try:
        apply_ir(s, ir or {})
        gaps = missing(s)
        if gaps:
            return skipped("형상 미생성 · 치수 필요: " + ", ".join(gaps))
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
            d = Path(tmp)
            if s.pcb and s.pcb.source == "kicad_pcb":
                kicad = tools.detect("kicad_cli")
                if kicad.status != "ok" or not pcb_file:
                    return skipped("형상 미생성 · KiCad CLI 및 연결된 PCB 파일 필요")
                for fmt in ("step", "glb"):
                    target = d / ("board.step" if fmt == "step" else "pcb.glb")
                    subprocess.run([kicad.paths["kicad_cli"], "pcb", "export", fmt,
                                    "-o", str(target), str(pcb_file)], check=True, cwd=d,
                                   timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if not target.is_file() or not target.stat().st_size:
                        return skipped("PCB 변환 실패 · 보드 배치 확인 필요")
            path = d / "spec.json"
            path.write_text(s.model_dump_json(), encoding="utf-8")
            result = subprocess.run([tool.paths["cad_python"], "-I", str(WORKER), "--spec", str(path),
                                     "--out", tmp], timeout=120, cwd=d, env=cad_env(tmp),
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if result.returncode:
                LOG.warning("CAD worker exit %s: %s", result.returncode, result.stderr[-400:])
                if b"PackageNotFoundError" in result.stderr or b"cadquery==2.6.1 required" in result.stderr:
                    return skipped("형상 미생성 · 필요 도구: CAD 환경 (CadQuery 2.6.1)")
                return skipped("형상 미생성 · 치수·기하 연산 및 CAD 작업자 로그 확인 필요")
            report = json.loads((d / "report.json").read_text(encoding="utf-8"))
            report["files"] = [n for n in OUTPUTS if (d / n).is_file() and (d / n).stat().st_size]
            if report["checks"][0]["status"] == "pass" and not set(OUTPUTS[:4]).issubset(report["files"]):
                return skipped("형상 미생성 · 일부 CAD 파일 누락")
            report["needs"] = list(dict.fromkeys(s.needs + report["needs"]))
            (d / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            destination.mkdir(exist_ok=False)
            for name in report["files"]:
                (d / name).replace(destination / name)
            return report
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        LOG.warning("CAD generation failed: %s", type(exc).__name__)
        return skipped("형상 미생성 · CAD 변환 시간 또는 입력 자료 확인 필요")


def add_mcad(artifact, spec, settings, inputs, attachments):
    root = settings.workspace_dir / safe_name(artifact.project_id)
    destination = root / "mcad" / artifact.artifact_id
    boards = [Path(p).resolve() for p in attachments if Path(p).suffix.lower() == ".kicad_pcb"
              and Path(p).is_file() and Path(p).resolve().is_relative_to(root.resolve())]
    ir = next((a.verification["ecad"]["ir"] for a in reversed(inputs)
               if a.project_id == artifact.project_id and a.verification.get("ecad", {}).get("ir")), None)
    evidence = artifact.verification
    result = build_mcad(spec, destination, ToolchainManager(settings.data_dir / "toolchains"),
                        ir=ir, pcb_file=boards[0] if len(boards) == 1 else None)
    evidence["mcad"] = result
    evidence["envelope"] = bool(spec.envelope_mm)
    evidence["geometry"] = evidence["export"] = "assembly.step" in result["files"]
    evidence.update({row["id"]: row["status"] for row in result["checks"]})
    evidence["pcb_fit"] = bool(spec.pcb and (ir or "pcb.glb" in result["files"]) and evidence["M3"] == "pass")
    # Assembly approval is independent of a successful CAD export.
    if not evidence["geometry"]:
        if not result["files"]:
            return "## 기구 모델 검토\n" + result["needs"][0], []
    lines = ["## 기구 모델 검토", "조립 검토용 초안 · 가공 승인 및 피부 접촉 안전성은 별도 확인"]
    for check in result["checks"]:
        notes = [check.get("reason", "")] + [f["target"] + " " + f["detail"] for f in check["findings"]]
        lines.append(f"- {check['id']} {check['verifier']} · {check['status']} " + " / ".join(filter(None, notes)))
    metrics = result["checks"][-1]["metrics"]
    if metrics.get("mass_g") is not None:
        lines.append(f"- 하우징·트레이 추정 질량 {metrics['mass_g']:.2f} g · 중심(mm) {metrics['centre_mm']}")
    if metrics["skin"]:
        lines.append("- " + metrics["skin"])
    return "\n".join(lines), [str(destination / n) for n in result["files"]]
