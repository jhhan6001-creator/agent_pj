"""Adapters for existing deterministic checks. The LLM never supplies badges."""
from dataclasses import dataclass
from typing import Callable

from . import Finding, VerifyResult, register


@dataclass(frozen=True)
class Adapter:
    id: str
    applies_to: frozenset[str]
    run: Callable
    requires: frozenset[str] = frozenset()


def check(name, *kinds):
    def decorate(fn):
        register(Adapter(name, frozenset(kinds), fn))
        return fn
    return decorate


def finding(name, code, severity, target, detail):
    return Finding(name, code, severity, target, detail, {"kind": "verifier", "ref": code})


@check("basic.schema")
def schema(ctx):
    from ..reviewer import rule_check
    issues = rule_check(ctx.artifact, ctx.content, ctx.charter, enforce_budget=ctx.enforce_budget)
    findings = [finding("basic.schema", i.category + str(n), "minor" if i.severity == "minor" else "blocker",
                        "report", i.description + " " + i.fix_instruction) for n, i in enumerate(issues)]
    return VerifyResult("basic.schema", "fail" if any(f.severity == "blocker" for f in findings) else "pass", findings)


@check("basic.budget", "hw", "me", "fw", "business")
def budget(ctx):
    from ..consistency import budget_reconciliation
    rec = budget_reconciliation([*ctx.inputs, ctx.artifact], ctx.charter.proto_budget_krw)
    if not rec:
        return VerifyResult("basic.budget", "indeterminate", reason="비교할 예산 없음")
    if rec["consistent"] and not rec["over_budget"]:
        return VerifyResult("basic.budget", "pass")
    return VerifyResult("basic.budget", "fail", [finding("basic.budget", "BUDGET", "major", "cost", rec["message"])])


@check("basic.physics")
def physics(ctx):
    from ..physics_models import resolve, GENERATED, TOOL_REQUIRED
    from ..schemas import SimulationSpecLLM
    if not ctx.data.get("simulation_spec"):
        return VerifyResult("basic.physics", "skipped", reason="시뮬레이션 명세 없음")
    spec = SimulationSpecLLM.model_validate(ctx.data["simulation_spec"])
    result = resolve(spec.sim_kind, spec.parameters)
    if result["status"] == GENERATED:
        return VerifyResult("basic.physics", "pass")
    return VerifyResult("basic.physics", "skipped" if result["status"] == TOOL_REQUIRED else "indeterminate",
                        reason=", ".join(result["reasons"]))


@check("fw.badges", "fw")
def firmware(ctx):
    from ..fw_verifier import verification_badges
    inputs = ctx.data.get("fw_verification")
    if not inputs:
        return VerifyResult("fw.badges", "skipped", reason="빌드 검증 자료 없음")
    badges = verification_badges(**inputs)
    return VerifyResult("fw.badges", "pass" if all(badges.values()) and badges["target_link_hex_ok"] != "not_run"
                        else "indeterminate", badges=badges)


@check("lab.judge")
def lab(ctx):
    from ..lab_judge import combine
    if not ctx.data.get("lab_items"):
        return VerifyResult("lab.judge", "skipped", reason="실험 결과 없음")
    verdict = combine(ctx.data["lab_items"])["verdict"]
    findings = [finding("lab.judge", "LAB_FAIL", "blocker", "실험", "실측 실패")] if verdict == "FAIL" else []
    return VerifyResult("lab.judge", verdict.lower(), findings, {"lab_judge": verdict == "PASS"})


@check("figure.registry", "ppt")
def figures(ctx):
    from ..figure_registry import FigureRegistry
    if not ctx.data.get("figure_ids"):
        return VerifyResult("figure.registry", "skipped", reason="등록 그림 참조 없음")
    registry = FigureRegistry(ctx.bb.db_path)
    findings = []
    for fig in ctx.data["figure_ids"]:
        path, reason = registry.resolve(fig, ctx.artifact.project_id)
        if not path:
            findings.append(finding("figure.registry", reason, "blocker", fig, "그림 재확인 필요"))
    return VerifyResult("figure.registry", "fail" if findings else "pass", findings)


@check("anchor.match")
def anchors(ctx):
    data = ctx.artifact.verification
    rows = data.get("anchor_results", [])
    ids = data.get("anchor_ids", [])
    if not rows and not data.get("metrics_without_source"):
        return VerifyResult("anchor.match", "skipped", reason="원문 대조 자료 없음")
    issues = [finding("anchor.match", str(result), "major" if result == "mismatch" else "minor",
                      str(ids[i]) if i < len(ids) else str(i), "근거 대조 " + str(result))
              for i, result in enumerate(rows) if result != "match"]
    issues.extend(finding("anchor.match", "NO_SOURCE", "minor", name, "원문 출처 누락")
                  for name in data.get("metrics_without_source", []))
    return VerifyResult("anchor.match", "fail" if "mismatch" in rows else "indeterminate" if issues else "pass", issues)


def cad(ctx, key):
    rows = ctx.artifact.verification.get(key, {}).get("checks", [])
    if not rows:
        return VerifyResult(key, "skipped", reason="설계 검사 자료 없음")
    issues = []
    for row in rows:
        name = row["verifier"]
        for f in row.get("findings", []) or ([row.get("reason") or "검사 실패"] if row["status"] == "fail" else []):
            if not isinstance(f, dict):
                f = {"detail": str(f)}
            severity = f.get("severity", "major")
            if severity in ("error", "critical") or row["status"] == "fail" and severity == "major":
                severity = "blocker"
            issues.append(finding(name, f.get("code", name), severity, f.get("target", key),
                                  f.get("detail", f.get("message", name))))
    states = {row["status"] for row in rows}
    return VerifyResult(key, "fail" if "fail" in states else "pass" if states == {"pass"} else "indeterminate", issues)


register(Adapter("ecad", frozenset({"hw"}), lambda ctx: cad(ctx, "ecad")))
register(Adapter("mcad", frozenset({"me"}), lambda ctx: cad(ctx, "mcad")))


@check("team.rules")
def team_rules(ctx):
    from .rules import evaluate
    rows = list(evaluate(ctx.artifact.artifact_type, ctx.artifact.verification))
    issues = [Finding("team.rules", r["id"], r["severity"], r["condition"], r["message"],
                      {"kind": "standard", "ref": r["source"]}) for r in rows]
    return VerifyResult("team.rules", "fail" if issues else "pass", issues)
