"""Deterministic validators. A missing tool never counts as a passing check."""
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Severity = Literal["blocker", "major", "minor", "info"]


@dataclass(frozen=True)
class Finding:
    verifier: str
    code: str
    severity: Severity
    target: str
    detail: str
    evidence: dict = field(default_factory=dict)


@dataclass
class VerifyResult:
    verifier: str
    status: Literal["pass", "fail", "indeterminate", "skipped"]
    findings: list[Finding] = field(default_factory=list)
    badges: dict = field(default_factory=dict)
    files: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass
class VerifyContext:
    artifact: Any
    content: str
    charter: Any
    bb: Any = None
    inputs: list = field(default_factory=list)
    data: dict = field(default_factory=dict)
    tools: frozenset[str] = frozenset()
    enforce_budget: bool = False


class Verifier(Protocol):
    id: str
    applies_to: frozenset[str]
    requires: frozenset[str]

    def run(self, ctx: VerifyContext) -> VerifyResult: ...


_REGISTRY: dict[str, Verifier] = {}


def register(v: Verifier) -> None:
    if v.id in _REGISTRY:
        raise ValueError(f"duplicate verifier {v.id}")
    _REGISTRY[v.id] = v


def run_all(ctx: VerifyContext) -> list[VerifyResult]:
    results = []
    for v in tuple(_REGISTRY.values()):
        if v.applies_to and ctx.artifact.artifact_type not in v.applies_to:
            continue
        missing = sorted(v.requires - ctx.tools)
        if missing:
            results.append(VerifyResult(v.id, "skipped", reason="도구 없음: " + ", ".join(missing)))
            continue
        try:
            results.append(v.run(ctx))
        except Exception as exc:
            results.append(VerifyResult(v.id, "indeterminate", reason=type(exc).__name__))
    return results


from . import basic  # noqa: E402,F401
