"""KiCad export, with strict identifiers for round-trip net identities."""
import re
from ..schematic_pdf import parse_kicad_net


def ident(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_+~-][A-Za-z0-9_+~-]{0,79}", value):
        raise ValueError(f"invalid ECAD identifier {value!r}")
    return value


def quote(x):
    return '"' + str(x or "").replace('\\', '\\\\').replace('"', '\\"').replace('\n', ' ').replace('\r', ' ') + '"'


def compile_netlist(topo):
    lines = ['(export (version "E")', ' (components']
    for ref, c in sorted(topo.components.items()):
        lib, _, name = c.get("symbol", "").partition(":")
        value = c.get("value") or c.get("mpn")
        lines.append(f'  (comp (ref "{ident(ref)}") (value {quote(value)}) (footprint {quote(c.get("footprint"))})'
                     f' (libsource (lib {quote(lib)}) (part {quote(name)})))')
    lines.extend([' )', ' (nets'])
    for code, (nid, n) in enumerate(sorted(topo.nets.items()), 1):
        lines.append(f'  (net (code "{code}") (name "{ident(nid)}")')
        for ref, pin in sorted(n["pins"]):
            lines.append(f'   (node (ref "{ident(ref)}") (pin "{ident(pin)}"))')
        lines.append('  )')
    return "\n".join(lines + [' ))', ''])


def same_nets(topo, text):
    actual = parse_kicad_net(text)["nets"]
    return ({n["net_id"]: {tuple(p) for p in n["pins"]} for n in actual}
            == {nid: set(n["pins"]) for nid, n in topo.nets.items()} and len(actual) == len(topo.nets))
