"""Personalized model training, maintenance and team-level reporting."""
import asyncio
import json
import logging
import os
from datetime import datetime,timedelta
from collections import defaultdict

import numpy as np

from . import copilot_math as cm, effort_model
from .copilot_policy_v2 import PRIOR, params, opaque, setting
from .work_calendar import KST


def outcome(store, email, iid, name, key=""):
    if not iid or not email:
        return False
    now = datetime.now(KST)
    return bool(store._exec("""INSERT OR IGNORE INTO copilot_outcomes
        SELECT impression_id, ?, ?, MAX(0,(julianday(?)-julianday(ts))*86400)
        FROM copilot_impressions WHERE impression_id=? AND user_email=? AND (?='' OR candidate_key=?)""",
        (now.isoformat(),name,now.isoformat(),iid,email.lower(),key,opaque(key))))


def forget(store,email):
    with store._lock,store._conn as db:
        db.execute("DELETE FROM copilot_outcomes WHERE impression_id IN (SELECT impression_id FROM copilot_impressions WHERE user_email=?)",(email,))
        db.execute("DELETE FROM copilot_impressions WHERE user_email=?",(email,))
        db.execute("DELETE FROM copilot_model_params WHERE owner=?",(email,))
        store._key_seen.pop(email,None)
        store._ignores.pop(email,None)
        store._ring.pop(email,None)


def prune(store,now):
    cutoff = (now-timedelta(days=int(setting("RETENTION_DAYS",180,3650)))).isoformat()
    with store._lock,store._conn as db:
        db.execute("""INSERT OR IGNORE INTO copilot_outcomes
            SELECT i.impression_id,?,'expired',1800 FROM copilot_impressions i
            JOIN copilot_outcomes o ON o.impression_id=i.impression_id AND o.outcome='seen'
            WHERE i.ts<? AND NOT EXISTS(SELECT 1 FROM copilot_outcomes t WHERE t.impression_id=i.impression_id AND t.outcome!='seen')""",
            (now.isoformat(),(now-timedelta(minutes=30)).isoformat()))
        db.execute("DELETE FROM copilot_outcomes WHERE impression_id IN (SELECT impression_id FROM copilot_impressions WHERE ts<?)",(cutoff,))
        db.execute("DELETE FROM copilot_impressions WHERE ts<?",(cutoff,))
        db.execute("DELETE FROM copilot_model_params WHERE trained_at<?",(cutoff,))


def metrics(x,y,pos,model):
    pred = np.clip(cm.sigmoid(x@np.array(model.get("beta",PRIOR)))*np.array(model.get("theta",[1,.8,.6]))[pos],1e-7,1-1e-7)
    error = np.bincount((pred*10).astype(int),weights=pred-y)
    return dict(loss=float(-np.mean(y*np.log(pred)+(1-y)*np.log1p(-pred))),ece=float(abs(error).sum()/len(y)))


def train(store,now):
    rows = store._rows("""SELECT i.*,max(o.outcome='executed') y,max(CASE WHEN o.outcome='executed' THEN latency_s END) latency_s
        FROM copilot_impressions i JOIN copilot_outcomes o USING(impression_id)
        WHERE position>0 AND i.ts>=? AND o.outcome IN ('executed','expired','dismissed','not_needed')
        GROUP BY i.impression_id ORDER BY i.ts""",((now-timedelta(days=90)).isoformat(),))
    grouped = defaultdict(list)
    for r in rows:
        grouped[r["user_email"]].append(r)
    grouped[""] = rows
    team = None
    for owner in [""]+[u for u in grouped if u]:
        group = grouped[owner]
        split = (now-timedelta(days=7)).isoformat()
        train_n = sum(r["ts"]<split for r in group)
        if train_n<20 or len(group)-train_n<5 or group[0]["ts"]>(now-timedelta(days=14)).isoformat():
            continue
        x = np.array([json.loads(r["features_json"]) for r in group])
        y = np.array([r["y"] for r in group])
        pos = np.array([r["position"]-1 for r in group])
        old, _ = params(store,owner)
        if not owner:
            theta,beta,cov = cm.pbm(x[:train_n],y[:train_n],pos[:train_n],PRIOR)
        else:
            if not team:
                continue
            theta = np.array(team["theta"])
            prior = np.array(team["beta"])
            # Personal residuals only on intercept and action types.
            beta = prior.copy()
            cov = np.array(team["cov"])
            z = x[:train_n,:17]
            for _ in range(10):
                p = cm.sigmoid(x[:train_n]@beta)
                t = theta[pos[:train_n]]
                target = y[:train_n]+(1-y[:train_n])*p*(1-t)/np.maximum(1-p*t,1e-8)
                h = z.T@((p*(1-p))[:,None]*z)+2*np.eye(17)
                cov[:17,:17] = np.linalg.inv(h)
                beta[:17] += cov[:17,:17]@(z.T@(target-p)-2*(beta[:17]-prior[:17]))
            cov[:17,17:] = cov[17:,:17] = 0.
        model = dict(beta=beta.tolist(),cov=cov.tolist(),theta=theta.tolist(),**effort_model.fit([r for r in group[:train_n] if r["y"]]))
        test = (x[train_n:],y[train_n:],pos[train_n:])
        before,after = metrics(*test,old),metrics(*test,model)
        accepted = all(after[k]<=before[k] for k in after)
        if not owner:
            team = model if accepted else old
        if owner and not store._one("SELECT 1 FROM copilot_impressions WHERE user_email=?",(owner,)):
            continue
        store._exec("INSERT OR IGNORE INTO copilot_model_params VALUES (?,?,?,?,?,?,?)",
                    ("p_accept" if accepted else "rejected","user" if owner else "team",owner,int(now.timestamp()),
                     json.dumps(model if accepted else {}),json.dumps(dict(before=before,after=after)),now.isoformat()))


async def schedule(store):
    last = None
    while True:
        now = datetime.now(KST)
        try:
            await asyncio.to_thread(prune,store,now)
            if now.hour==3 and last!=now.date() and os.getenv("RDAX_COPILOT_LOGGING","on")=="on":
                await asyncio.to_thread(train,store,now)
                last = now.date()
        except Exception:
            logging.getLogger(__name__).exception("코파일럿 학습 실패, 기존 판 유지")
        await asyncio.sleep(300)


def quality(store):
    return dict(rows=store._rows("""WITH observations AS (
        SELECT i.impression_id,cand_type,position,context_json,
        MAX(CASE WHEN o.outcome='executed' AND latency_s<=86400 THEN 1 ELSE 0 END) ran,
        MAX(CASE WHEN o.outcome='expired' THEN 1 ELSE 0 END) ignored
        FROM copilot_impressions i LEFT JOIN copilot_outcomes o USING(impression_id) GROUP BY i.impression_id)
        SELECT cand_type,position,count(*) n,round(avg(ran)*100,1) executed,round(avg(ignored*(1-ran))*100,1) ignored,
        sum(CASE WHEN position=1 AND json_extract(context_json,'$.overdue') AND NOT json_extract(context_json,'$.covered') THEN 1 ELSE 0 END) missed
        FROM observations GROUP BY cand_type,position ORDER BY n DESC"""),
        pushes=store._rows("SELECT substr(ts,1,10) day,count(*) n FROM copilot_impressions WHERE position=0 GROUP BY day ORDER BY day DESC LIMIT 7"),
        models=store._rows("SELECT model_id,trained_at,metrics_json FROM copilot_model_params WHERE scope='team' ORDER BY version DESC LIMIT 5"))
