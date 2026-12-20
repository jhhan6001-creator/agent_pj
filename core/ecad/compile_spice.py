"""SPICE netlist compiler. Input tokens have positive grammars, never free-form expressions."""
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .runner import run
from ..lab_judge import judge_item
from .model import SimCase

MODEL_DIR = Path(__file__).resolve().parents[2] / "config" / "spice_models"
NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
SCALE = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "": 1, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}


class MissingModel(ValueError):
    pass


def _id(name):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_+-]{0,63}", name) or name.lower() in {"shell", "system", "control"}:
        raise ValueError("SPICE 식별자 오류")
    return name


def _num(value):
    m = re.fullmatch(f"({NUM})(meg|[tgkmunpf])?", str(value), re.I)
    if not m or m[2] == "M":
        raise ValueError("SPICE 숫자 오류. 메가는 meg, 밀리는 m으로 명시하세요.")
    v = float(m[1]) * SCALE[(m[2] or "").lower()]
    if not math.isfinite(v):
        raise ValueError("SPICE 수치 범위 오류")
    return v


def _model(name, models):
    name = _id(name)
    index = MODEL_DIR / "approved.json"
    item = json.loads(index.read_text("utf-8")).get(name) if index.is_file() else None
    path = MODEL_DIR / (name + ".lib")
    if not item or not path.is_file() or path.is_symlink():
        raise MissingModel(f"필요한 모델: {name}")
    data = path.read_bytes()
    if sha256(data).hexdigest() != item["sha256"]:
        raise MissingModel(f"승인 해시 불일치: {name}")
    for line in data.decode("utf-8").splitlines():
        if line.strip().startswith(".") and line.split()[0].lower() not in {".model", ".subckt", ".ends", ".param", ".func"}:
            raise ValueError("승인 모델의 지원되지 않는 명령")
    models[name + ".lib"] = data
    return item


def compile_spice(topo, case, models=None):
    case = SimCase.model_validate(case)
    models = {} if models is None else models
    nets = {k: "0" if n.get("class") == "ground" or k in ("GND", "0") else _id(k) for k,n in topo.nets.items()}
    if list(nets.values()).count("0") != 1:
        raise ValueError("SPICE 기준 접지 하나가 필요합니다.")
    pairs = [(f"{c}.{p}", nets[k]) for k,n in topo.nets.items() for c,p in n["pins"]]
    pin_net = dict(pairs)
    if len(pin_net) != len(pairs):
        raise ValueError("중복 핀")
    lines = ["RD-AX " + _id(case.id)]
    probes = set()
    probed = set()
    sources = set()
    for i, p in enumerate(case.probes):
        if p.series_with not in pin_net or p.series_with in probed or not _id(p.name).startswith("AMM_"):
            raise ValueError("측정 핀 또는 이름 오류")
        probed.add(p.series_with)
        node = f"rdax_probe{i}"
        if node.lower() in {x.lower() for x in nets.values()}:
            raise ValueError("프로브 노드 충돌")
        source = "V" + p.name
        probes.add(source)
        sources.add(source.lower())
        lines.append(f"{source} {node} {pin_net[p.series_with]} 0")
        pin_net[p.series_with] = node
    if len(sources) != len(case.probes):
        raise ValueError("중복 프로브")
    for s in case.stimulus:
        if s.net not in nets or not _id(s.name).upper().startswith(("V","I")) or s.name.lower() in sources:
            raise ValueError("전원 식별자 오류")
        sources.add(s.name.lower())
        args = [_num(a) for a in s.args]
        if len(args) != (7 if s.type == "pulse" else 1):
            raise ValueError("전원 인수 오류")
        expr = ("PULSE(" + " ".join(s.args) + ")") if s.type == "pulse" else f"{s.type} {s.args[0]}"
        lines.append(f"{s.name} {nets[s.net]} 0 {expr}")
    for ref,c in sorted(topo.components.items()):
        _id(ref)
        symbol = c["symbol"].split(":")[-1]
        name = c.get("sim_model", "")
        order = ["1", "2"]
        if symbol in ("R", "C", "L") and not name:
            prefix, token = symbol, c["value"]
            if _num(token) <= 0 or c.get("unit","") not in {"R": ("", "Ohm","ohm","Ω"),"C": ("","F"),"L": ("","H")}[symbol]:
                raise ValueError(f"{ref} 값 또는 단위 미확인")
        elif symbol == "D" and not name and not c.get("mpn"):
            prefix, token, order = "D", "RDAX_IDEAL", ["2","1"]
            if ".model RDAX_IDEAL D" not in lines:
                lines.append(".model RDAX_IDEAL D")
        else:
            if not name:
                raise MissingModel(f'필요한 모델: {c.get("mpn") or ref}')
            item = _model(name, models)
            prefix, token, order = "X", name, item["pins"]
        keys = [f"{ref}.{p}" for p in order]
        if set(keys) != {k for k in pin_net if k.startswith(ref + ".")}:
            raise ValueError(f"{ref} 핀 연결 불일치")
        lines.append(" ".join([prefix + "_" + ref] + [pin_net[k] for k in keys] + [token]))
    for fname in sorted(models):
        lines.insert(1, ".include " + fname)
    p = case.params
    if case.kind == "tran":
        dt, stop = _num(p.tstep), _num(p.tstop)
        if not 0 < dt < stop <= dt * 100000:
            raise ValueError("과도해석 범위 오류")
        lines.append(f".tran {p.tstep} {p.tstop}")
    elif case.kind == "dc":
        if _id(p.source).lower() not in sources or not 0 < _num(p.stop)-_num(p.start) <= 100000*_num(p.step):
            raise ValueError("DC 범위 오류")
        lines.append(f".dc {p.source} {p.start} {p.stop} {p.step}")
    elif case.kind == "ac":
        if not re.fullmatch(r"[1-9][0-9]{0,3}", p.points) or not 0 < _num(p.start) < _num(p.stop):
            raise ValueError("AC 범위 오류")
        lines.append(f".ac lin {p.points} {p.start} {p.stop}")
    else:
        lines.append(".op")
    names = set()
    for m in case.measures:
        if _id(m.name).lower() in names or case.kind == "op":
            raise ValueError("측정 이름 중복 또는 .op 미지원 측정")
        names.add(m.name.lower())
        if not (m.of in {f"v({n})" for n in nets.values()} or m.of in {f"i({s})" for s in probes}):
            raise ValueError("SPICE 측정식 오류")
        unit = "V" if m.of.startswith("v(") else "A"
        if m.func=="INTEG":
            unit += "*s" if case.kind=="tran" else "*Hz"
        if m.unit != unit:
            raise ValueError("SPICE 측정 단위 오류")
        interval = ""
        if m.start or m.to:
            if _num(m.start) >= _num(m.to):
                raise ValueError("SPICE 측정 구간 오류")
            interval = f" FROM={m.start} TO={m.to}"
        lines.append(f".meas {case.kind} {m.name} {m.func} {m.of}{interval}")
    if case.measures and case.kind == "tran":
        lines.append(".print tran " + case.measures[0].of)
    return "\n".join(lines + [".end", ""])


def read_measures(log, case):
    values = []
    for m in SimCase.model_validate(case).measures:
        matches = re.findall(rf"^\s*{re.escape(m.name)}\s*=\s*({NUM})(?=\s|$)", log, re.M|re.I)
        value = _num(matches[0]) if len(matches)==1 else None
        item = judge_item(m.name, [value], m.model_dump(), sample_unit=m.unit)
        values.append({**item.as_dict(), "value": value, "unit": m.unit, "requirement": m.requirement})
    return values


def simulate(topo, case, exe, out):
    models = {}
    cir = compile_spice(topo, case, models)
    label = "sim_" + _id(case["id"])
    (out / f"{label}.cir").write_text(cir, encoding="ascii")
    if not exe:
        return {"status":"skipped", "reason":"ngspice 없음", "measures":[]}
    with TemporaryDirectory() as td:
        root = Path(td)
        for fname, data in models.items():
            (root / fname).write_bytes(data)
        (root/"board.cir").write_text(cir, encoding="ascii")
        log = run([exe, "-n", "-b", "board.cir"], root)
    (out/f"{label}.log").write_text(log, encoding="utf-8")
    if re.search(r"^\s*(?:Error:|Fatal|.*simulation\(s\) aborted)", log, re.M|re.I):
        raise ValueError("ngspice 해석 오류")
    rows = read_measures(log, case)
    status = "fail" if any(r["verdict"]=="FAIL" for r in rows) else (
        "pass" if rows and all(r["verdict"]=="PASS" for r in rows) else "indeterminate")
    result = {"status":status, "measures":rows}
    if case["kind"] == "tran" and rows:
        wave = re.findall(rf"^\s*\d+\s+({NUM})\s+({NUM})\s*$", log, re.M)
        if wave:
            with (out/f"{label}.csv").open("w", newline="",encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["time_s", case["measures"][0]["of"]])
                writer.writerows(wave)
            from matplotlib.figure import Figure
            fig = Figure(figsize=(8,3),tight_layout=True)
            ax = fig.subplots()
            ax.plot(*zip(*[(float(t), float(v)) for t,v in wave]))
            ax.set(xlabel="Time [s]", ylabel=rows[0]["unit"], title="SIMULATED | " + rows[0]["metric"])
            result["image"] = label + ".png"
            fig.savefig(out/result["image"])
    return result
