"""Isolated CadQuery process. Reads structured dimensions only, never generated code."""
import argparse
import json
import sys
from pathlib import Path
from importlib.metadata import version


def compare_steps(directory):
    import cadquery as cq

    def measure(name):
        source = cq.importers.importStep(str(directory / name))
        solids = source.solids().vals()
        if not solids or not all(s.isValid() for s in solids):
            raise ValueError("invalid STEP")
        bounds = cq.Compound.makeCompound(solids).BoundingBox()
        return dict(bbox_mm=[bounds.xlen, bounds.ylen, bounds.zlen],
                    volume_mm3=sum(s.Volume() for s in solids), solids=len(solids))
    old, new = measure("base.step"), measure("revision.step")
    result = dict(before=old, after=new, bbox_delta_mm=[y-x for x, y in zip(old["bbox_mm"], new["bbox_mm"])],
                  volume_delta_mm3=new["volume_mm3"]-old["volume_mm3"])
    (directory / "comparison.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--spec", type=Path)
    mode.add_argument("--compare", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if version("cadquery") != "2.6.1":
        raise RuntimeError("cadquery==2.6.1 required")
    if args.compare:
        return compare_steps(args.out)
    scripts = Path(__file__).resolve().parent
    sys.path.insert(0, str(scripts))
    from cad_templates import generate
    config = scripts.parent / "config"
    args.out.mkdir(parents=True, exist_ok=True)
    result = generate(json.loads(args.spec.read_text(encoding="utf-8")), args.out,
                      json.loads((config / "rules/me.yaml").read_text(encoding="utf-8")),
                      json.loads((config / "mech_materials.yaml").read_text(encoding="utf-8")))
    result["version"] = version("cadquery")
    (args.out / "report.json").write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
