from collections import Counter, defaultdict
from math import exp, log


def fit(rows):
    samples = defaultdict(list)
    contexts = defaultdict(Counter)
    history = defaultdict(list)
    for row in rows:
        key = row["cand_type"]
        seconds = row.get("latency_s")
        if seconds and 60 <= seconds <= 8*3600:
            samples[key].append(log(seconds/3600))
        past = history[row["user_email"]]
        for n in range(min(3,len(past))+1):
            contexts["/".join(past[len(past)-n:])][key] += 1
        past.append(key)
    return {"effort": {k: exp(sum(v)/len(v)) for k,v in samples.items() if len(v)>=5}, "ppm": contexts}


def probability(model, history, action):
    p = 1/17
    for n in range(min(3,len(history))+1):
        counts = model.get("ppm",{}).get("/".join(history[len(history)-n:]), {})
        if counts:
            p = (max(0,counts.get(action,0)-.75)+.75*len(counts)*p)/sum(counts.values())
    return p
