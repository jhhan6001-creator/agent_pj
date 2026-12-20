"""Expected utility, examination bias and logged-policy estimators. Time unit is one hour."""
import math
from statistics import NormalDist

import numpy as np

phi = NormalDist().cdf


def tardiness(k, median, sigma=.5):
    mean = median * math.exp(sigma ** 2 / 2)
    if k <= 0:
        return mean - k
    z = (math.log(median) - math.log(k)) / sigma
    return mean * phi(z + sigma) - k * phi(z)


def utility(k, median, cost, delay=1., beta=.05, sigma=.5):
    delta = 0. if k is None else cost * (tardiness(k-delay, median, sigma) - tardiness(k, median, sigma))
    miss = None if k is None else 1. if k <= 0 else phi(math.log(median/k)/sigma)
    return delta, (delta + beta*cost)/median, miss


def push_threshold(delta, load=0., typing=False):
    interruption = .25*(1+.5*load)*(3 if typing else 1)
    return interruption/(delta + interruption), interruption


def sigmoid(x):
    return 1/(1+np.exp(-np.clip(x, -35, 35)))


def laplace(x, y, prior, precision=1.):
    beta = np.array(prior, dtype=float)
    reg = np.eye(len(beta))*precision
    for _ in range(24):
        p = sigmoid(x @ beta)
        h = x.T @ ((p*(1-p))[:, None]*x) + reg
        step = np.linalg.solve(h, x.T @ (y-p) - reg @ (beta-prior))
        beta += step
        if np.max(abs(step)) < 1e-6:
            break
    return beta, np.linalg.inv(h)


def pbm(x, y, pos, prior):
    theta = np.array([1., .8, .6])
    p = sigmoid(x @ prior)
    for _ in range(45):
        t = theta[pos]
        denom = np.maximum(1-t*p, 1e-10)
        examined = y + (1-y)*t*(1-p)/denom
        relevant = y + (1-y)*p*(1-t)/denom
        for i in (1, 2):
            if np.any(pos == i):
                theta[i] = examined[pos == i].mean()
        beta, cov = laplace(x, relevant, prior)
        p = sigmoid(x @ beta)
    return theta, beta, cov


def similarity(a, b):
    if a["key"] == b["key"]:
        return 1.
    project = a.get("project_id") and a["project_id"] == b.get("project_id")
    return (.3 if project else 0) + (.4 if a["type"] == b["type"] else 0)


def thompson(rng, x, beta, cov, values, items, protected=None, samples=1000, mu=.5):
    """One joint posterior draw per slate. Other draws estimate marginal position probabilities."""
    draws = rng.multivariate_normal(beta, cov, size=samples, method="eigh")
    scores = sigmoid(draws @ x.T)*values
    sim = np.array([[similarity(a,b) for a in items] for b in items])
    penalty = np.zeros_like(scores)
    ranks = []
    for slot in range(min(3,len(items))):
        idx = np.argmax(scores*(1-mu*penalty), axis=1)
        if not slot and protected is not None:
            idx[:] = protected
        ranks.append(idx)
        penalty = np.maximum(penalty, sim[idx])
        scores[np.arange(samples), idx] = -np.inf
    return np.stack(ranks, axis=1)


def ope(logged, target, rewards, prediction, expected):
    w = np.asarray(target)/np.maximum(.01, logged)
    r = np.asarray(rewards)
    var = np.var(w)
    b = np.mean((w-w.mean())*w*r)/var if var > 1e-12 else 0
    ess = w.sum()**2/max(float(w@w), 1e-12)
    return dict(snips=float(w@r/max(w.sum(),1e-12)), beta_ips=float((w*(r-b)).mean()+b),
                dr=float(np.mean(expected+w*(r-prediction))), ess=float(ess), sufficient=bool(ess>=500))


def bootstrap(rows, groups, seed=0, repeats=1000):
    rng = np.random.default_rng(seed)
    blocks = [rows[groups == g] for g in np.unique(groups)]
    stats = [ope(*np.concatenate([blocks[i] for i in rng.integers(len(blocks), size=len(blocks))]).T)
             for _ in range(repeats)]
    return {k: np.percentile([s[k] for s in stats], [2.5,97.5]).tolist() for k in ("snips","beta_ips","dr")}
