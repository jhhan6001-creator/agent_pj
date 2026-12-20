"""Log only numeric features and opaque identifiers. Never grant access to new candidates."""
import hashlib
import json
import math
import os
import uuid
from datetime import datetime, timedelta

import numpy as np

from . import copilot_math as cm, effort_model
from .work_calendar import KST, hours

KINDS = "bottleneck_mail brief_refine collab_reply directive_watch gate_approval idea_draft_update input_digest mail_draft research_apply slack_evidence_sync spec_review stage_prep stage_resume stage_risk urgent_due urgent_summary".split()
PRIOR = np.array([0.]*17 + [.7,.4,.3,.15,0,0,0,.15,.25,-.6,-.3,.1,0.])
PREFIX = "RDAX_COPILOT_"


def setting(name, default, upper=1):
    try:
        return max(0,min(upper,float(os.getenv(PREFIX+name,default))))
    except ValueError:
        return default


def opaque(key):
    return hashlib.sha256(key.encode()).hexdigest()


def params(store, email):
    for user in (email,""):
        row = store._one("SELECT * FROM copilot_model_params WHERE owner=? AND model_id='p_accept' ORDER BY version DESC LIMIT 1", (user,))
        if row:
            return json.loads(row["params_json"]), row["version"]
    return {},0


def features(c, current, now, model, history, fatigue, load):
    kind = c["type"]
    cmnt = c.get("commitment") or {}
    external = bool(cmnt and not str(cmnt.get("commitment_id","")).startswith("hd_"))
    days = c.get("due_days")
    due = now+timedelta(days=max(-365,min(days,365))) if days is not None else None
    if cmnt.get("due_at"):
        try:
            due = datetime.fromisoformat(cmnt["due_at"])
            if not due.tzinfo:
                due = due.replace(tzinfo=KST)
        except ValueError:
            pass
    left = (due-now).total_seconds()/3600 if due else None
    median = model.get("effort",{}).get(kind,.5 if kind=="gate_approval" else 1.5 if external else 1.)
    cost = 3 if external else 2 if kind in ("gate_approval","collab_reply") else 1
    angle = math.pi*now.hour/12
    x = [1]+[int(k==kind) for k in KINDS]+[
        int(bool(c.get("project_id") and c["project_id"]==current.get("project_id"))),
        float(c.get("_parts",{}).get("A",0)), int(left is not None and left<=24), int(external),
        math.sin(angle), math.cos(angle), int(now.weekday()>=5),
        math.log(effort_model.probability(model, history,kind)), int(bool(c.get("directive_matched"))),
        fatigue, load, float(c.get("_relevance",0)), int("_relevance" not in c)]
    return dict(x=x, due=due, left=left, external=external, median=median, cost=cost)


def policy(store,email,items,raw,current,surface="panel",now=None,limit=3,baseline_count=None):
    baseline_count = len(items) if baseline_count is None else baseline_count
    if not items or os.getenv(PREFIX+"LOGGING","on")=="off":
        return items[:baseline_count]
    if not baseline_count and surface == "panel":
        return []
    now = now or datetime.now(KST)
    req = uuid.uuid4().hex
    rng = np.random.default_rng(int(req,16))
    model,version = params(store,email)
    beta = np.array(model.get("beta",PRIOR))
    cov = np.array(model.get("cov",np.eye(len(beta))*.01))
    recent = store._rows("SELECT i.ts,i.candidate_key,i.cand_type,i.surface,o.outcome FROM copilot_impressions i LEFT JOIN copilot_outcomes o ON i.impression_id=o.impression_id AND o.outcome='executed' WHERE user_email=? AND i.ts>=? ORDER BY i.ts DESC LIMIT 1500", (email,(now-timedelta(days=7)).isoformat()))
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    pushes = store._one(
        "SELECT count(*) AS n FROM copilot_impressions WHERE user_email=? AND ts>=? AND surface='bubble'",
        (email, day_start.isoformat()),
    )["n"]
    history, fatigue, load = [], {}, 0.
    for r in reversed(recent):
        dt = datetime.fromisoformat(r["ts"])
        age = (now-dt).total_seconds()/3600
        key = r["candidate_key"]
        if r["outcome"]:
            history.append(r["cand_type"])
        if r["surface"]=="bubble":
            load += math.exp(-age/3)
        fatigue[key] = fatigue.get(key,0.) + math.exp(-age/24)
    by_key = {c["key"]:c for c in raw}
    data = [features(by_key.get(i["key"],i),current,now,model,history,fatigue.get(opaque(i["key"]),0.),load) for i in items]
    for a in data:
        due = a["due"]
        queue = sum(b["median"]*math.exp(.125) for b in data if due and b["due"] and b["due"]<due)
        k = hours(now,due)-queue if due and abs(a["left"])<8760 else a["left"]
        a["delta"],a["v"],a["miss"] = cm.utility(k,a["median"],a["cost"], delay=hours(now, now + timedelta(hours=1)))
        a["p"] = float(cm.sigmoid(np.dot(a["x"],beta)))
    urgent = [i for i,a in enumerate(data) if a["external"] and a["left"] is not None and a["left"]<=24]
    protected = min(urgent,key=lambda i:data[i]["left"],default=None)
    mode = os.getenv(PREFIX+"RANKER","shadow")
    push_mode = os.getenv(PREFIX+"PUSH","shadow")
    n = min(baseline_count,limit,3)
    slots = np.arange(n)[None,:]
    labels = ["v1"]*n
    shadow = []
    target_probs = None
    if mode!="v1" and surface=="panel":
        draws = cm.thompson(rng,np.array([a["x"] for a in data]),beta,cov,np.array([a["v"] for a in data]),items,protected)
        shadow = draws[0,:n].tolist()
        target_probs = np.stack([np.bincount(draws[:, j], minlength=len(items))/len(draws) for j in range(n)])
        if version and mode=="v2":
            slots = draws[:,:n]
            labels = ["v2"]*n
        elif version and mode=="il":
            def draft(first, ranking):
                picked = []
                for i in range(n):
                    team = (first+i)%2
                    source = ranking if team else range(len(items))
                    chosen = protected if not i and protected is not None else next(x for x in source if x not in picked)
                    picked.append(chosen)
                return picked

            first = int(rng.integers(2))
            labels = ["il:v"+str(1+(first+j)%2) for j in range(n)]
            slots = np.array([draft(first, row) for row in draws] +
                             [draft(1-first, row) for row in draws])
    swap = setting("SWAP",.2) if n==3 and surface=="panel" else 0.
    explore = setting("EXPLORE",0.) if swap or (n==3 and surface=="panel") else 0.
    selected = slots[0].tolist()
    swapped = rng.random()<swap
    if swapped:
        selected[1],selected[2] = selected[2],selected[1]
        labels[1], labels[2] = labels[2], labels[1]
    explored = rng.random()<explore
    if explored:
        labels[2] = "explore"
        selected[2] = int(rng.choice([i for i in range(len(items)) if i not in selected[:2]]))
    behavior_probs = np.stack([np.bincount(slots[:, j], minlength=len(items))/len(slots) for j in range(n)])
    if swap:
        behavior_probs[1:] = (1-swap)*behavior_probs[1:] + swap*behavior_probs[1:][::-1]
    if explore:
        eligible = np.maximum(0., 1-behavior_probs[0]-behavior_probs[1])
        behavior_probs[2] = (1-explore)*behavior_probs[2] + explore*eligible/(len(items)-2)
    if target_probs is not None:
        theta = np.asarray(model.get("theta", [1, .8, .6]))[:n]
        values = np.array([a["v"] for a in data])
        accepts = np.array([a["p"] for a in data])
        estimands = theta[:, None] * values * accepts
        expected_reward = (target_probs * estimands).sum(axis=1)
        supported_mass = (target_probs * (behavior_probs > 0)).sum(axis=1)

    rows, result = [], []
    for j, i in enumerate(selected):
        a = data[i]
        item = dict(items[i])
        iid = uuid.uuid4().hex
        prob = float(behavior_probs[j, i])
        threshold, cost = cm.push_threshold(a["delta"],load,current.get("recent_interaction",False))
        budget = int(setting("BUDGET",6,45))
        elapsed = hours(now.replace(hour=0,minute=0,second=0),now)/8
        multiplier = max(0.,.1*(pushes-budget*elapsed))
        boundary = not current.get("recent_interaction") or (i in urgent and a["left"]<=2)
        push = bool(boundary and pushes<budget and a["p"]>threshold and a["p"]*a["delta"]-(1-a["p"])*cost>multiplier)
        if surface=="bubble" and (pushes>=45 or (version and push_mode=="v2" and not push)):
            return []
        context = dict(shadow_position=shadow.index(i)+1 if i in shadow else 0, push=push if push_mode!="v1" else None,
                       overdue=bool(urgent and min(data[t]["left"] for t in urgent)<0),
                       covered=protected in selected, hour=now.hour)
        if target_probs is not None:
            context["evaluation"] = dict(target=float(target_probs[j,i]), supported=float(supported_mass[j]),
                                         prediction=float(estimands[j,i]), expected=float(expected_reward[j]))
        rows.append((iid,email,req,now.isoformat(),surface,0 if surface=="bubble" else j+1,
                     opaque(item["key"]),item["type"],item.get("project_id") or "",labels[j],str(version),prob,
                     int(swapped and j>0),int(explored and j==2),json.dumps(a["x"]),a["p"],a["v"],a["p"]*a["v"],cost,json.dumps(context)))
        item["impression_id"] = iid
        if version and mode=="v2":
            item["miss_probability"] = a["miss"]
        result.append(item)
    store._many("INSERT INTO copilot_impressions VALUES ("+",".join("?"*20)+")",rows)
    return result
