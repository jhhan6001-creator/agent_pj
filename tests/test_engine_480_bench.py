"""Offline practical scenarios and controlled prompt proposals."""
from decimal import Decimal
import json

import pytest

from core.benchmark_harness import PRACTICAL_CASES, compare_practical_runs, run_practical_benchmark
from scripts.prompt_evolve import evolve, pareto


async def test_offline_scenarios():
    report = await run_practical_benchmark(families={"researcher": "gemini"}, human_edits={"cell": 12})
    cases = {row["case"]: row for row in report["cases"]}
    assert list(cases) == list(PRACTICAL_CASES) and len(cases) == 6
    assert report["calls"] == 14 and report["tokens"] > 0 and report["cost_usd"] == 0
    assert report["legacy_score"] is None
    assert all(all(row["probes"].values()) for row in cases.values())
    assert cases["thermal"]["checks"]["six_drafts"] and cases["thermal"]["checks"]["hw_revision"]
    assert cases["thermal"]["checks"]["clarify"]
    assert any(t["provider"] == "gemini" for t in cases["thermal"]["trace"])
    assert cases["cell"]["human_edit_size"] == 12
    assert cases["cutoff"]["stop_reason"] == "human_review"
    assert cases["rf"]["checks"]["efficiency"]
    assert cases["led"]["checks"]["V4"] == "skipped"
    assert cases["shell"]["rounds"] == 2
    assert all(cases["shell"]["checks"][f"M{i}"] == "skipped" for i in range(1, 8))
    assert all(v["prl"]["level"] < 3 for v in cases.values())


async def test_strict_pairing():
    a = await run_practical_benchmark(cases=["thermal"])
    b = await run_practical_benchmark(cases=["thermal"], families={"researcher": "claude"})
    assert compare_practical_runs(a, b)["prl"]["p_value"] == 1
    b["cases"][0]["input_hash"] = "different"
    with pytest.raises(ValueError):
        compare_practical_runs(a, b)


@pytest.mark.parametrize("budget", ["0", "0.02", "0.03", "0.12", "0.21"])
async def test_budget(tmp_path, budget):
    result = await evolve("hw_eng", budget, tmp_path / "proposal")
    assert result["stop_reason"] == "budget" and result["front"] == []
    assert Decimal(result["simulated_usd"]) <= Decimal(budget)
    assert result["actual_usd"] == 0


async def test_offline_evolution(tmp_path):
    out = tmp_path / "new"
    report = await evolve("hw_eng", ".22", out)
    assert report["stop_reason"] == "complete" and not report["automatic_apply"]
    assert json.loads((out / "scores.json").read_text("utf-8"))["front"] == ["baseline"]
    assert "circuit_ir" in (out / "proposal.diff").read_text("utf-8")
    assert not {r["case"] for r in report["training"]["cases"]}.intersection(
        r["case"] for r in report["proposal"]["cases"])
    assert pareto([dict(id="x", prl=1, tokens=10), dict(id="y", prl=2, tokens=12),
                   dict(id="z", prl=1, tokens=11)]) == ["x", "y"]
    with pytest.raises(FileExistsError):
        await evolve("hw_eng", 20, out)
    with pytest.raises(ValueError):
        await evolve("hw_eng", "NaN", out)
