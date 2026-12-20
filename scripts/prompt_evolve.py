"""Admin-run, offline prompt proposals. No credentials, production writes or auto-accept."""
from __future__ import annotations

import argparse
import asyncio
from decimal import Decimal
from difflib import unified_diff
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.prompts import agent_system_prompt
from core.benchmark_harness import compare_practical_runs, run_practical_benchmark

# Only HW has separate training and validation cases. Never optimize on the holdout.
TRAIN = ("led", "cell", "cutoff")
HOLDOUT = ("thermal", "rf")
# This is a simulated budget per mock call, not a provider price.
MOCK_CALL = Decimal("0.01")
RULES = {
    "circuit_ir": "회로는 circuit_ir에 부품·핀·넷을 명시하고 미정 값은 needs에 기록한다.",
    "V1": "모든 부품의 심벌과 풋프린트를 확인하고 미연결 핀에는 NC를 명시한다.",
    "V2a": "신호별 전압과 극성의 검토 결과를 근거와 함께 기록한다.",
    "charge_anchor": "충전 전압은 원문 인용·쪽·조건·단위가 담긴 claims로 제출한다.",
    "protection": "충전 IC와 독립 보호 소자의 역할 및 연결을 구분한다.",
    "independent_cutoff": "MCU 제거 후에도 차단 경로가 남는지 확인하고 이견은 사람에게 넘긴다.",
}


def pareto(rows):
    """Maximize mean PRL and minimize estimated token cost on identical held-out inputs."""
    def dominates(a, b):
        return (a["prl"] >= b["prl"] and a["tokens"] <= b["tokens"]
                and (a["prl"] > b["prl"] or a["tokens"] < b["tokens"]))
    return [row["id"] for row in rows if not any(dominates(other, row) for other in rows)]


def reflect(failures):
    """Deterministic substitute for an offline reflection model in the dry run."""
    return "\n".join(line for key, line in RULES.items() if key in failures)


async def evolve(agent, budget_usd, out_dir, *, reflector=reflect):
    if agent != "hw_eng":
        raise ValueError("현재 분리된 평가 세트는 hw_eng만 지원합니다.")
    budget = Decimal(str(budget_usd))
    if not budget.is_finite() or budget < 0:
        raise ValueError("예산은 0 이상의 유한한 값이어야 합니다.")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=False)
    spent = Decimal(0)
    result = dict(agent=agent, mode="mock", actual_usd=0, budget_usd=str(budget), scores=[],
                  stop_reason="budget", front=[], automatic_apply=False)
    original = agent_system_prompt(agent)

    def persist():
        result["simulated_usd"] = str(spent)
        (out_dir / "scores.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    async def run(names, prompt):
        nonlocal spent
        # Thermal performs one router call, six role drafts and one revision.
        reserve = MOCK_CALL * sum(8 if name == "thermal" else 1 for name in names)
        if spent + reserve > budget:
            return None
        report = await run_practical_benchmark(cases=names, prompts={agent: prompt})
        spent += MOCK_CALL * report["calls"]
        return report

    training = await run(TRAIN, original)
    if training is None:
        return persist()
    result["training"] = training
    if spent + MOCK_CALL > budget:
        return persist()
    spent += MOCK_CALL
    findings = {key for r in training["cases"] for key in r["failed"]}
    reflection = reflector(findings)
    if not reflection:
        result["stop_reason"] = "no_findings"
        return persist()
    proposal = original.rstrip() + "\n\n" + reflection.strip() + "\n"
    diff = unified_diff((original.rstrip() + "\n").splitlines(True), proposal.splitlines(True),
                        fromfile=f"{agent}.baseline", tofile=f"{agent}.proposal")
    (out_dir / "proposal.diff").write_text("".join(diff), encoding="utf-8")
    previous = None
    for name, prompt in [("baseline", original), ("proposal", proposal)]:
        report = await run(HOLDOUT, prompt)
        if report is None:
            return persist()
        result[name] = report
        result["scores"].append(dict(id=name, version=hashlib.sha256(prompt.encode()).hexdigest()[:12],
                                     tokens=report["tokens"], cost_usd=report["cost_usd"],
                                     prl=sum(r["prl"]["level"] for r in report["cases"]) / len(HOLDOUT)))
        if previous is not None:
            result["paired"] = compare_practical_runs(previous, report)
        previous = report
    result.update(front=pareto(result["scores"]), stop_reason="complete")
    return persist()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", choices=["hw_eng"], required=True)
    parser.add_argument("--budget-usd", required=True, type=Decimal)
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    from datetime import datetime, timezone
    out = args.out_dir or Path("workspace/_benchmarks") / datetime.now(timezone.utc).strftime("evolve_%Y%m%d_%H%M%S_%f")
    report = asyncio.run(evolve(args.agent, args.budget_usd, out))
    print(report["stop_reason"], out / "scores.json")
