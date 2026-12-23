"""SKiDL → KiCad. Always compare exported netlist against canonical IR."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

from .compile_netlist import same_nets
from .runner import run


def libraries(exe, major):
    roots = (Path(exe).resolve().parents[1]/"share"/"kicad", Path("/usr/share/kicad"))
    result = {}
    for var, folder in (("SYMBOL_DIR","symbols"),("FOOTPRINT_DIR","footprints"),("3DMODEL_DIR","3dmodels")):
        key = f"KICAD{major}_{var}"
        candidates = ([Path(os.environ[key])] if os.environ.get(key) else []) + [p/folder for p in roots]
        for p in candidates:
            if p.is_dir():
                result[key] = str(p.resolve())
                break
    return result


def _tables(ir, root, major):
    for kind, field, ext, libkey in (("sym","symbol",".kicad_sym","SYMBOL"),("fp","footprint",".pretty","FOOTPRINT")):
        names = {c[field].split(":")[0] for c in ir["components"]}
        if kind == "sym":
            names.add("power")
        entries = [f' (lib (name "{n}")(type "KiCad")(uri "${{KICAD{major}_{libkey}_DIR}}/{n}{ext}")(options "")(descr ""))'
                   for n in sorted(names)]
        (root / f"{kind}-lib-table").write_text(f"({kind}_lib_table\n" + "\n".join(entries)+"\n)",encoding="utf-8")


def compile_kicad(topo, ir, exe, out, python=None):
    """python: SKiDL 전용 가상환경의 실행 파일. 없으면 서버 환경에 설치된 SKiDL 을 쓴다."""
    if not exe or not (python or importlib.util.find_spec("skidl")):
        return {"status":"skipped", "reason":"KiCad 또는 SKiDL 미설치", "issues":[]}
    for c in ir["components"]:
        if not all(re.fullmatch(r"[A-Za-z0-9_+-]+:[A-Za-z0-9_+.,~-]+", c[f]) for f in ("symbol","footprint")):
            raise ValueError("지원되지 않는 KiCad 기호/풋프린트 식별자")
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        version = run([exe,"version"],tmp).strip().splitlines()[-1]
        major = version.split(".")[0]
        env = libraries(exe,major)
        if major not in ("8","9","10") or not env.get(f"KICAD{major}_SYMBOL_DIR"):
            return {"status":"skipped","reason":"KiCad 기호 라이브러리 필요","issues":[]}
        (tmp/"circuit.json").write_text(json.dumps(ir), encoding="utf-8")
        run([python or sys.executable, str(Path(__file__).with_name("skidl_worker.py").resolve()),major],tmp,extra=env)
        if (tmp/"missing.json").exists():
            return {"status":"fail","issues":["기호 핀 불일치 " + (tmp/"missing.json").read_text()[:300]],"missing":True}
        _tables(ir,tmp,major)
        (tmp/"board.kicad_pro").write_text('{"meta":{"filename":"board.kicad_pro","version":1}}')
        for name in ["board.kicad_pro","board.kicad_sch","sym-lib-table","fp-lib-table"]:
            shutil.copyfile(tmp/name,out/name)
        run([exe,"sch","erc","--format","json","--exit-code-violations","-o","erc.json","board.kicad_sch"],
            tmp,extra=env,allowed=(0,5))
        shutil.copyfile(tmp/"erc.json",out/"erc.json")
        report=json.loads((tmp/"erc.json").read_text("utf-8"))
        issues = [v["description"] for sheet in report["sheets"] for v in sheet["violations"]]
        run([exe,"sch","export","netlist","-o","roundtrip.net","board.kicad_sch"],tmp,extra=env)
        matches = same_nets(topo,(tmp/"roundtrip.net").read_text("utf-8"))
        if not matches:
            issues.insert(0, "IR ↔ KiCad 넷리스트 불일치")
        run([exe,"sch","export","svg","-o","svg","board.kicad_sch"],tmp,extra=env)
        picture = next((tmp/"svg").glob("*.svg"))
        shutil.copyfile(picture,out/"board.svg")
        return {"status":"pass" if not issues else "fail", "version":version,
                "issues":issues[:40], "roundtrip":matches, "image":"board.svg"}
