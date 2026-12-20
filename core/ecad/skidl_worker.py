"""Isolated worker. Only JSON data comes from the compiler. No generated Python."""
import json
import sys
from pathlib import Path


def draw():
    from skidl import Net, Part, generate_schematic, set_default_tool
    from builtins import NC
    tool = "kicad" + sys.argv[1]
    set_default_tool(tool)
    d = json.loads(Path("circuit.json").read_text("utf-8"))
    parts = {}
    for c in d["components"]:
        lib, name = c["symbol"].split(":")
        parts[c["refdes"]] = Part(lib, name, ref=c["refdes"], value=c["value"] or c["mpn"], footprint=c["footprint"])
    actual = sorted(f"{r}.{p.num}" for r, obj in parts.items() for p in obj.pins)
    declared = sorted(f'{p["comp_id"]}.{p["pin_no"]}' for p in d["pins"])
    if actual != declared:
        Path("missing.json").write_text(json.dumps(sorted(set(actual) ^ set(declared))))
        return
    for n in d["nets"]:
        net = Net(n["net_id"])
        net.stub = True  # Every net gets an explicit name for netlist round-trip.
        for pin in n["pins"]:
            ref, num = pin.split(".")
            net += parts[ref][num]
    for pin in d["pins"]:
        if pin["nc"]:
            NC += parts[pin["comp_id"]][pin["pin_no"]]
    generate_schematic(top_name="board", filepath=".", tool=tool)


if __name__ == "__main__":
    draw()
