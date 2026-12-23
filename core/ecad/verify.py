"""Compilers and deterministic checks for topology/3. Nothing here approves a design."""
from collections import defaultdict
from contextlib import closing
import json
import logging
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from ..circuit_erc import Topology, run_erc, export_all
from ..design_ir import DesignIR, semantic_hash
from ..parts_lookup import PartsLookup
from ..toolchain_manager import ToolchainManager
from .bom import write_bom
from .compile_netlist import compile_netlist, ident, same_nets
from .compile_spice import simulate, MissingModel
from .compile_kicad import compile_kicad

log = logging.getLogger(__name__)
RULES = Path(__file__).resolve().parents[2] / "config" / "rules" / "hw.yaml"


def issue(code, target, detail, severity="major"):
    return dict(code=code, target=target, detail=detail, severity=severity)


def complete(t):
    findings = []
    modules = {m["id"] for m in t.modules}
    if not t.components or not t.nets:
        findings.append(issue("EMPTY", "ir", "부품 또는 넷 없음"))
    for ref,c in t.components.items():
        ident(ref)
        if not c.get("symbol") or not c.get("footprint") or not (c.get("value") or c.get("mpn")):
            findings.append(issue("PART",ref,"기호·풋프린트·값 또는 품번 누락"))
        if c.get("module") and c["module"] not in modules:
            findings.append(issue("MODULE",ref,"알 수 없는 모듈"))
        if not any(p["comp_id"]==ref for p in t.pins):
            findings.append(issue("NO_PINS",ref,"선언된 핀 없음"))
    pins = {}
    used = set()
    for p in t.pins:
        key = p["comp_id"], p["pin_no"]
        if not p["pin_no"] or key in pins or key[0] not in t.components:
            findings.append(issue("PIN", ".".join(key), "부품·핀 번호 누락 또는 중복"))
        pins[key] = p
    for nid,n in t.nets.items():
        ident(nid)
        if len(n["pins"])<2 and not (n["pins"] and n.get("probe_tp")):
            findings.append(issue("NET",nid,"시험점 외 넷은 핀 2개 이상 필요"))
        for pair in n["pins"]:
            if len(pair)!=2 or pair[0] not in t.components:
                raise ValueError(f"{nid} 부품.핀 참조 오류")
            ident(pair[1])
            if pair not in pins or pair in used or pins[pair].get("nc"):
                findings.append(issue("NET_PIN",nid, "미선언·중복 또는 NC 핀 " + ".".join(pair)))
            used.add(pair)
    for p in pins.keys()-used:
        if not pins[p].get("nc"):
            findings.append(issue("UNWIRED",".".join(p),"미연결 핀은 NC를 명시하세요."))
    return findings + [issue("NEEDS","ir", str(n)) for n in t.needs]


def design_rules(t, measurements=None):
    measurements = measurements or {}
    result = []
    for rule in json.loads(RULES.read_text("utf-8")):  # YAML 1.2 JSON subset
        op = rule["check"]
        def add(target,detail,severity=rule["severity"]):
            result.append(issue(rule["id"],target,detail,severity))
        if op == "independent_cutoff":
            domains = [t.requirements.get("domain")] + [c.get("block") for c in t.components.values()]
            if set(domains).intersection(rule["domains"]) and not t.requirements.get("independent_hw_cutoff"):
                add("cutoff","독립 하드웨어 차단 경로 증명 필요")
        elif op == "decoupling":
            ground = {r for n in t.nets.values() if n.get("class")=="ground" for r,_ in n["pins"]}
            for k,n in t.nets.items():
                if any(t.pin(*p).get("elec_type")=="PWR_IN" for p in n["pins"]) and n.get("class")=="power":
                    if not any(r in ground and t.components[r]["symbol"]=="Device:C" for r,_ in n["pins"]):
                        add(k,"동일 전원·접지 간 디커플링 커패시터 확인 필요")
        elif op in ("power_w","voltage_v"):
            for ref,c in t.components.items():
                if c["symbol"] != rule["symbol"]:
                    continue
                limit = c.get("rating",{}).get(op)
                actual = measurements.get(f'{rule["measure"]}_{ref}')
                if rule.get("status")!="approved" or limit is None or actual is None:
                    add(ref,"규칙 승인·정격·측정값 확인 필요","info")
                elif actual>limit*rule["ratio"]:
                    add(ref,"디레이팅 한도 초과")
        else:
            raise ValueError("지원되지 않는 규칙")
    return result


def sync_graph(db, project, aid, t, checks):
    with closing(DesignIR(db)) as graph:
        changed = []
        def put(kind, key, data):
            node = "ecad:"+kind+":"+key
            prev = graph.get_node(project,node)
            if prev and prev["semantic_hash"]==semantic_hash(data):
                return node
            if prev and prev["epistemic_state"] in ("verified","conflict"):
                return node
            if prev:
                changed.append(node)
            graph.upsert_node(project,node,kind,data,source_refs=[{"artifact_id":aid}])
            return node
        edges = []
        def edge(a,rel,b,note=""):
            edges.append((a,rel,b,note))
        modules = {m["id"]:put("CircuitModule",m["id"],m) for m in t.modules}
        bom = put("BOM",aid,{"artifact_id":aid})
        fig = put("Figure",aid,{"artifact_id":aid,"checks":{v["verifier"]:v["status"] for v in checks}})
        parts = {}
        for r,c in t.components.items():
            parts[r] = put("Part",r,{**c,"pins":[p for p in t.pins if p["comp_id"]==r]})
            if c["module"] in modules:
                edge(modules[c["module"]],"USES_PART",parts[r])
            edge(parts[r],"RENDERS",bom)
        for name,n in t.nets.items():
            net = put("Net",name,{**n, "pins":sorted(n["pins"])})
            by_comp = defaultdict(list)
            for ref,pin in n["pins"]:
                by_comp[ref].append(pin)
            for r,pins in by_comp.items():
                edge(parts[r],"CONNECTS",net, json.dumps({"pin":pins}))
            edge(net,"RENDERS",fig)
        for case in t.sim_cases:
            sim = put("SimCase",aid+":"+case["id"],case)
            # Include the complete signal path from probes, measurement and stimuli.
            # Power and ground are boundaries, not bridges to unrelated channels.
            related = {s["net"] for s in case["stimulus"]}
            related.update(m["of"][2:-1] for m in case["measures"] if m["of"].startswith("v("))
            refs = {p["series_with"].split(".")[0] for p in case["probes"]}
            if not related and not refs:
                refs.update(parts)
            while True:
                count = len(related) + len(refs)
                for nid, net_info in t.nets.items():
                    pins = {r for r,_ in net_info["pins"]}
                    if nid in related:
                        refs.update(pins)
                    elif net_info["class"] == "signal" and refs.intersection(pins):
                        related.add(nid)
                if count == len(related) + len(refs):
                    break
            for ref in refs & parts.keys():
                edge(parts[ref],"TESTED_BY",sim)
            for nid in related & t.nets.keys():
                edge("ecad:Net:"+nid,"TESTED_BY",sim)
        if changed:
            graph.propagate_change(project,changed)
        for a,rel,b,note in edges:
            graph.add_edge(project,a,rel,b,note=note)


def build(ir, out, parts, kicad=None, spice=None, skidl_python=None):
    out.mkdir(parents=True,exist_ok=True)
    from .model import CircuitIRLLM
    ir = CircuitIRLLM.model_validate(ir).canonical()
    t = Topology.from_dict(ir)
    checks = []
    def record(name, findings, status=None, reason=""):
        if status is None:
            status = "fail" if any(f["severity"] in ("major","blocker") for f in findings) else "pass"
        checks.append(dict(verifier=name,status=status,findings=findings,reason=reason))
        return status == "pass"
    v1 = complete(t)
    (out/"topology.json").write_text(json.dumps(ir,ensure_ascii=False,indent=2),encoding="utf-8")
    text = compile_netlist(t)
    (out/"board.net").write_text(text,encoding="utf-8")
    if not same_nets(t,text):
        v1.append(issue("NET_ROUNDTRIP","ir","넷리스트 역파싱 불일치","blocker"))
    exports = export_all(t,out)
    bom = write_bom(t,out,parts)
    erc = run_erc(t)
    detail = [issue(r["code"],r["net_id"],r["detail"],{"error":"blocker","warning":"minor","info":"info"}[r["severity"]])
              for r in erc["findings"]]
    v2 = record("ecad.erc",detail)
    kc = {"status":"indeterminate","reason":"부품·핀·넷 보완 필요","issues":[]}
    if not v1:
        try:
            kc = compile_kicad(t,ir,kicad,out,skidl_python)
        except (ValueError,OSError,KeyError,StopIteration) as e:
            kc["reason"] = str(e)[:220]
            kc["issues"].append("KiCad 생성 실패")
            kc["status"] = "fail"
    if kc.get("missing"):
        v1.append(issue("LIB_PIN","ir","KiCad 기호 핀 불일치"))
    valid = record("ecad.complete",v1)
    record("ecad.kicad_erc",[issue("KICAD","board",s,"blocker") for s in kc["issues"]],kc["status"],kc.get("reason",""))
    cases = []
    for case in t.sim_cases:
        try:
            row = simulate(t,case,spice,out)
        except (MissingModel,ValueError,KeyError,OSError) as e:
            row = {"status":"indeterminate","reason":str(e)[:240],"measures":[]}
        cases.append({"id":case["id"],**row})
    states = {c["status"] for c in cases}
    vs = ("fail" if "fail" in states else "pass" if states=={"pass"} else "skipped" if states=={"skipped"} else "indeterminate")
    v4 = record("spice.meas",[issue("SPICE",c["id"],c.get("reason") or "측정 기준 확인",
                      "blocker" if c["status"]=="fail" else "info") for c in cases if c["status"]!="pass"],vs,
                "시뮬레이션 조건 없음" if not cases else "")
    rules = design_rules(t,{m["metric"]:m["value"] for c in cases for m in c["measures"]})
    record("ecad.rules",rules,"indeterminate" if rules and all(r["severity"]=="info" for r in rules) else None)
    sourcing = []
    for r in bom:
        life = r["lifecycle"].lower()
        if life in {"obsolete","discontinued","eol","단종"}:
            sourcing.append(issue("EOL",r["refdes"],"단종"))
        elif not r["exists"] or life not in {"active","활성"} or not r["stock"] or str(r["stock"])=="0":
            sourcing.append(issue("UNCONFIRMED",r["refdes"],"실존·공급 확인 필요","info"))
    v5 = record("parts.exists",sourcing,"indeterminate" if (not bom or sourcing) and not any(f["code"]=="EOL" for f in sourcing) else None)
    previews = [kc["image"]] if kc.get("image") and kc.get("roundtrip") else [f for f in exports["files"] if f.endswith(".svg")]
    (out/"verification.json").write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding="utf-8")
    if previews:
        import pymupdf as fitz
        with fitz.open(out/previews[0]) as doc:
            doc[0].get_pixmap(matrix=fitz.Matrix(1600/doc[0].rect.width,1600/doc[0].rect.width)).save(out/"schematic.png")
    with ZipFile(out/"board.zip","w",compression=ZIP_DEFLATED) as z:
        for f in sorted(out.iterdir()):
            if f.is_file() and f.suffix != ".zip":
                z.write(f,f.name)
    return dict(blocks=bool(t.components),parts=bool(t.components),pins=bool(t.pins),nets=bool(t.nets),
                V1=valid,V2a=v2,V4=v4,V5=v5,erc=kc["status"]=="pass",
                ecad=dict(ir=ir,checks=checks,bom=bom,sim=cases,images=previews,kicad=kc,
                          cutoff=erc.get("cutoff_proof"),files=[f.name for f in out.iterdir() if f.is_file()]))


def add_ecad(artifact, model, settings):
    out = Path(artifact.content_path).parent/"ecad"/artifact.artifact_id
    manager = ToolchainManager(settings.data_dir/"toolchains")
    def exe(key):
        return (manager.detect(key).paths or {}).get(key)
    try:
        ir = model.canonical()
        result = build(ir,out,PartsLookup.configured(settings),exe("kicad_cli"),exe("ngspice"),
                       (manager.detect("skidl").paths or {}).get("skidl_python"))
        data = result["ecad"]
        artifact.verification.update(result)
        if (out/"schematic.png").is_file():
            artifact.summary.key_metrics["schematic_png_path"] = str(out/"schematic.png")
        for case in data["sim"]:
            if case.get("image"):
                artifact.summary.key_metrics["sim_plot_path"] = str(out/case["image"])
                break
        try:
            sync_graph(settings.db_path,artifact.project_id,artifact.artifact_id,Topology.from_dict(ir),data["checks"])
        except Exception:
            log.exception("ECAD DesignIR update")
            data["checks"].append({"verifier":"ecad.graph","status":"indeterminate","findings":[],"reason":"그래프 반영 실패"})
    except Exception as exc:
        log.exception("ECAD compile failed")
        why = str(exc)[:200] if isinstance(exc, ValueError) else type(exc).__name__
        data = {"checks":[{"verifier":"ecad.complete","status":"fail","findings":[issue("INVALID_IR","ir",why,"blocker")]}]}
        artifact.verification["ecad"] = data
    text = ["## 회로 설계 초안 · 실기 및 제작 승인 전"]
    for check in data["checks"]:
        text.append(f'- {check["verifier"]} · {check["status"]} ' + " ".join(f["detail"] for f in check["findings"][:3]))
    return "\n".join(text), [str(out/"board.zip")] if data.get("files") else []
