import csv
from openpyxl import Workbook


def write_bom(topo, out, parts):
    rows = []
    cache = {}
    for ref,c in sorted(topo.components.items()):
        mpn = c.get("mpn","")
        if mpn not in cache:
            cache[mpn] = parts.lookup(mpn)
        item = cache[mpn]
        rows.append({"refdes":ref, **{k:c.get(k,"") for k in ("symbol","value","unit","footprint","mpn","manufacturer","tolerance_pct")},
                     **{k:item[k] for k in ("source","exists","stock","lifecycle","datasheet")}, "matched_manufacturer":item["manufacturer"]})
    if rows:
        wb = Workbook()
        with (out/"board_bom.csv").open("w",encoding="utf-8-sig",newline="") as f:
            writer = csv.writer(f)
            for values in [rows[0].keys(),*(r.values() for r in rows)]:
                safe = ["'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v for v in values]
                writer.writerow(safe)
                wb.active.append(safe)
        wb.save(out/"board_bom.xlsx")
    return rows
