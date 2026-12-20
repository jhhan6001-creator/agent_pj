from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from core.copilot_math import tardiness, utility, push_threshold, pbm, ope
from core.copilot_policy_v2 import policy
from core.copilot_learning import outcome, forget, quality
from core.proactive_store import ProactiveStore
from core.prl import GATES, readiness
from core.work_calendar import KST, hours


def test_tardiness_and_expected_utility():
    rng = np.random.default_rng(42)
    samples = rng.lognormal(np.log(1.5), 0.5, 500_000)
    for remaining in (-1, 2, 3):
        assert tardiness(remaining, 1.5) == pytest.approx(np.maximum(samples-remaining, 0).mean(), rel=.01)
    candidates = [(None, 1., 1, .55), (-1,1.5,3,.35), (6,.5,2,.5), (3,1.5,1,.4)]
    result = [utility(k,m,c)[1]*p for k,m,c,p in candidates]
    assert np.argsort(result)[::-1].tolist() == [1,2,3,0]
    assert push_threshold(3)[0] == pytest.approx(.077, abs=.001)
    assert push_threshold(0)[0] == 1
    fri = datetime(2026,12,18,16,tzinfo=KST)
    mon = datetime(2026,12,21,11,tzinfo=KST)
    assert hours(fri,mon) == 4


def test_pbm_and_logged_policy_estimators():
    rng = np.random.default_rng(7)
    n = 28_000
    x = np.column_stack([np.ones(n),rng.normal(size=n)])
    expected = np.array([1.,.7,.5])
    p = 1/(1+np.exp(-x[:,1]))
    pos = rng.integers(0,3,size=n)
    y = rng.random(n) < expected[pos]*p
    theta,_,_ = pbm(x,y,pos,np.zeros(2))
    assert theta == pytest.approx(expected, abs=.05)
    out = ope(np.ones(n),np.ones(n),y,p,p)
    assert out["sufficient"]
    assert out["snips"] == pytest.approx(y.mean())
    assert out["dr"] == pytest.approx(y.mean())


@pytest.mark.parametrize("role", GATES)
def test_prl_requires_each_previous_gate(role):
    evidence = {"estimate":False}
    for level,gate in enumerate(GATES[role]):
        assert readiness(role,evidence)["level"] == level
        for key in gate:
            evidence[key] = "skipped"
        assert readiness(role,evidence)["level"] == level
        evidence.update({key:True for key in gate})
        if "anchors" in gate:
            evidence["anchor_results"] = ["match"]*4 + ["mismatch"]
    assert readiness(role,evidence)["level"] == 5
    assert readiness(role,{**evidence,"estimate":True})["level"] == 2


def test_persistent_seen_feedback_and_delete(tmp_path,monkeypatch):
    db = tmp_path/"test.db"
    engine = SimpleNamespace(settings=SimpleNamespace(db_path=db))
    email = "team@example.com"
    monkeypatch.setenv("RDAX_COPILOT_SWAP","0")
    monkeypatch.setenv("RDAX_COPILOT_RANKER","v1")
    items = [{"key":str(i), "type":"mail_draft","title":"secret customer text"} for i in range(3)]
    store = ProactiveStore(engine)
    try:
        seen = policy(store,email,items,items,{})
        assert [a["key"] for a in seen] == ["0","1","2"]
        assert len({r["request_id"] for r in store._rows("SELECT request_id FROM copilot_impressions")}) == 1
    finally:
        store.close()
    store = ProactiveStore(engine)
    try:
        iid = seen[0]["impression_id"]
        assert not outcome(store,"other@example.com",iid,"seen")
        assert not outcome(store,email,iid,"executed","wrong key")
        assert outcome(store,email,iid,"seen")
        assert outcome(store,email,iid,"executed","0")
        data = quality(store)
        assert any(row["executed"]==100 for row in data["rows"])
        assert "secret customer text" not in str(store._rows("SELECT * FROM copilot_impressions"))
        forget(store,email)
        assert not store._rows("SELECT * FROM copilot_outcomes")
        assert not store._rows("SELECT * FROM copilot_impressions")
    finally:
        store.close()
