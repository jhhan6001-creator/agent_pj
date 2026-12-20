"""Evaluate shadow recommendation log from a read-only copy of blackboard.db."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.copilot_math import bootstrap, ope


def evaluate(database):
    uri = Path(database).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        rows = conn.execute("""
            SELECT i.user_email, substr(i.ts,1,10), i.propensity, i.value, i.context_json,
                   EXISTS(SELECT 1 FROM copilot_outcomes o
                          WHERE o.impression_id=i.impression_id AND o.outcome='executed'
                            AND o.latency_s<=86400)
            FROM copilot_impressions i
            WHERE i.surface='panel' AND i.ranker='v1'
              AND julianday(i.ts)<julianday('now','-1 day')
              AND json_type(i.context_json,'$.evaluation')='object'
        """).fetchall()
    if not rows:
        return {"rows":0, "sufficient":False, "reason":"no_mature_shadow_log"}
    data, groups, support = [], [], []
    for user, day, propensity, value, context, ran in rows:
        e = json.loads(context)["evaluation"]
        data.append([propensity,e["target"],value*ran,e["prediction"],e["expected"]])
        groups.append(user+" "+day)
        support.append(e["supported"])
    data = np.asarray(data)
    result = ope(*data.T)
    result["rows"] = len(rows)
    result["unsupported_mass"] = max(0., 1-float(np.mean(support)))
    result["sufficient"] &= result["unsupported_mass"] < .01 and len(set(groups)) >= 2
    if result["sufficient"]:
        result["intervals"] = bootstrap(data,np.asarray(groups))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    print(json.dumps(evaluate(parser.parse_args().database), indent=2))
