"""CadQuery templates. Only the isolated worker imports this package."""
from itertools import combinations
from math import hypot
from pathlib import Path

import cadquery as cq


def box(dims, pos=(0, 0, 0)):
    return cq.Solid.makeBox(*dims, pnt=tuple(c - d / 2 for c, d in zip(pos, dims)))


def hole(axis, point, diameter, length):
    direction = tuple(int(axis == name) for name in 'xyz')
    origin = tuple(x - a * length / 2 for x, a in zip(point, direction))
    return cq.Solid.makeCylinder(diameter / 2, length, origin, direction)


def exterior(form, dims):
    x, y, z = dims
    if form == 'cylindrical_handpiece':
        if x != y:
            raise ValueError("원통의 x와 y 지름이 다릅니다")
        return hole("z", (0, 0, 0), x, z)
    if form == 'wearable_patch':
        # Continuous oval profile, no arbitrary corner radius.
        return cq.Workplane('XY', origin=(0, 0, -z / 2)).ellipse(x / 2, y / 2).extrude(z).val()
    return box(dims)


def generate(s, directory, rules, materials):
    directory = Path(directory)
    dims = s["envelope_mm"]
    t = s["wall_mm"]
    if any(d <= 2*t for d in dims):
        raise ValueError("외형이 벽 두께보다 작습니다")
    shell = exterior(s["form"], dims).cut(exterior(s["form"], [d-2*t for d in dims]))
    for f in s["buttons"] + s["windows"]:
        cut = hole(f["axis"], f["pos_mm"], f["diameter_mm"], 4*t)
        if shell.intersect(cut).Volume() <= 0:
            raise ValueError("창 또는 버튼 위치가 하우징을 벗어납니다")
        shell = shell.cut(cut)
    for post in s["bosses"] + s["supports"]:
        bore = post["bore_mm"]
        if bore and bore >= post["diameter_mm"]:
            raise ValueError("나사 보스 치수를 확인하세요")
        stem = hole("z", post["pos_mm"], post["diameter_mm"], post["height_mm"])
        if bore:
            stem = stem.cut(hole("z", post["pos_mm"], bore, post["height_mm"]))
        shell = shell.fuse(stem)
    axis = 2 if s["parting"] == "top_bottom" else 1
    extent = max(dims) * 2
    parts = {}
    for key, sign in (("top", 1), ("bottom", -1)):
        point = [0, 0, 0]
        point[axis] = sign * extent / 2
        parts[key] = shell.intersect(box([extent]*3, point))
    needs = []
    pcb = s.get("pcb")
    if pcb:
        if (directory / "board.step").exists():
            real = cq.importers.importStep(str(directory / "board.step")).combine().val()
            parts["pcb"] = real.translate(cq.Vector(*pcb["pos_mm"]) - real.BoundingBox().center)
        else:
            parts["pcb"] = box([*pcb["outline_mm"], pcb["thickness_mm"]], pcb["pos_mm"])
            if not pcb["parts"]:
                needs.append("PCB 부품 높이 미확인")
            for i, p in enumerate(pcb["parts"]):
                if not p["height_mm"] or len(p["footprint_mm"]) != 2 or not p["pos_mm"]:
                    needs.append(p["refdes"] + " 높이 또는 배치 미확인")
                    continue
                parts[f"part_{i}"] = box([*p["footprint_mm"], p["height_mm"]], p["pos_mm"])
    b = s.get("battery")
    if b:
        x, y, z = b["dims_mm"]
        if b["kind"] == "cylindrical" and x != y:
            raise ValueError("원통 배터리 지름을 확인하세요")
        parts["battery"] = (box(b["dims_mm"], b["pos_mm"]) if b["kind"] == "pouch"
                            else hole("z", b["pos_mm"], x, z))
        if b["bay_mm"]:
            # Removable two-piece battery holder. Both halves are exported for printing.
            tray = box([d + 2*t for d in b["bay_mm"]], b["pos_mm"]).cut(box(b["bay_mm"], b["pos_mm"]))
            for k, sign in (("tray", -1), ("lid", 1)):
                x0, y0, z0 = b["pos_mm"]
                parts[k] = tray.intersect(box([extent]*3, (x0, y0, z0 + sign*extent/2)))
        else:
            needs.append("배터리 칸 치수 필요")
    for i, e in enumerate(s["electrodes"]):
        parts[f"electrode_{i}"] = box(e["dims_mm"], e["pos_mm"])

    checks = []
    def check(name, problems, severity, pending="", **metrics):
        key = "M" + str(len(checks)+1)
        checks.append(dict(id=key, verifier="mcad." + name,
            status="fail" if problems else "indeterminate" if pending else "pass",
            findings=[dict(code=key, target=k, severity=severity, detail=v) for k, v in problems],
            reason=pending, metrics=metrics))

    invalid = [(k, "닫힌 유효 고체 필요") for k, v in parts.items()
               if not v.isValid() or not v.Solids() or any(not a.Closed() for a in v.Shells())
               or (k in ("top", "bottom") and len(v.Solids()) != 1)]
    check("valid", invalid, "blocker")
    bbox = cq.Compound.makeCompound(list(parts.values())).BoundingBox()
    sizes = [bbox.xlen, bbox.ylen, bbox.zlen]
    check("envelope", [(a, "최대 외형 초과") for a, v, d in zip("XYZ", sizes, dims) if v > d+1e-5],
          "major", bounds_mm=sizes)
    issues, centers, gaps = [], [], []
    for (left, a), (right, b) in combinations(parts.items(), 2):
        if (left, right) in (("top", "bottom"), ("tray", "lid")):
            continue
        gap = a.distance(b)
        pair = left + "/" + right
        touching = left == "pcb" and right.startswith("part_")
        if not touching:
            gaps.append(gap)
        if gap >= rules["min_gap_mm"] - 1e-6:
            continue
        intersection = a.intersect(b)
        volume = intersection.Volume()
        if volume > rules["max_overlap_mm3"]:
            issues.append((pair, f"간섭 {volume:.4f} mm³"))
            centers.append(list(intersection.Center().toTuple()))
        elif not touching and not (right == "pcb" and s["supports"] and gap < 1e-6):
            issues.append((pair, f"간격 {gap:.3f} mm 미달"))
    check("interference", issues, "blocker", " · ".join(needs),
          min_gap_mm=min(gaps, default=None), collisions_mm=centers)
    limit = rules["min_wall_mm"].get(s["process"])
    check("wall", [("shell", f"명목 벽 두께 {t} < {limit} mm")] if limit and t < limit else [], "major",
          "" if limit else "공정별 벽 두께 기준 필요", nominal_mm=t)
    dfm = [(x["id"], "최소 구멍 지름 미달") for x in s["buttons"] + s["windows"]
           if x["diameter_mm"] < rules["min_hole_mm"]]
    pending = ""
    if s["process"] == "injection":
        if s["draft_deg"] is None:
            pending = "빼기 구배 미확인"
        elif s["draft_deg"] < rules["min_draft_deg"]:
            dfm.append(("shell", "빼기 구배 부족"))
    if s["process"] == "fdm":
        if s["overhang_deg"] is None:
            pending = "출력 방향 및 돌출각 확인 필요"
        elif s["overhang_deg"] > rules["max_overhang_deg"]:
            dfm.append(("shell", "돌출각 초과"))
    check("dfm", dfm, "minor", pending, basis="입력치 사전 점검")
    offsets = {}
    for a in s["buttons"]:
        if a["actuator_mm"]:
            offsets[a["id"]] = hypot(*(p-q for p, q, axis in zip(a["pos_mm"], a["actuator_mm"], "xyz")
                                        if axis != a["axis"]))
    check("align", [(k, "버튼 축 오차 초과") for k, d in offsets.items() if d > rules["max_offset_mm"]],
          "major", "스위치 중심 미확인" if len(offsets) < len(s["buttons"]) else "", offsets_mm=offsets)
    mat = materials.get(s["material_id"])
    plastic = [p for k, p in parts.items() if k in ("top", "bottom", "tray", "lid")]
    vol = sum(p.Volume() for p in plastic)
    cog = [sum(p.Center().toTuple()[i]*p.Volume() for p in plastic) / vol for i in range(3)] if vol else None
    check("mass", [], "info", "" if mat else "공급사 밀도 자료 필요",
          scope="하우징 및 트레이", volume_mm3=vol, centre_mm=cog,
          mass_g=vol*mat["density_g_cm3"]/1000 if mat else None, material=mat,
          skin="생체 적합성 근거와 사람 승인 필요" if s["electrodes"] or s["form"]=="wearable_patch" else "")
    if not invalid:
        assembly = cq.Assembly(name="rdax")
        for k, part in parts.items():
            shade = {"top":"skyblue", "bottom":"steelblue", "pcb":"seagreen", "battery":"gold"}.get(k, "gray")
            assembly.add(part, name=k, color=cq.Color(shade))
            if part in plastic:
                part.exportStl(str(directory / (k + ".stl")))
        assembly.export(str(directory / "assembly.step"))
        assembly.export(str(directory / "assembly.glb"))
    return {"checks": checks, "parts": list(parts), "needs": needs}
