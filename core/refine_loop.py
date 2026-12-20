"""Verifier-first rounds. A round is one already-compiled artifact in Engine._run_task."""
from __future__ import annotations

import asyncio
import json
import random
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timezone, timedelta

from .families import family
from .llm_clients import current_requester
from .schemas import Assumption, ReviewIssue, ReviewResult, IssueResponse, JudgeRuling
from .verifiers import VerifyContext, run_all
from .verifiers.rules import missing


def day():
    return datetime.now(timezone(timedelta(hours=9))).date().isoformat()


def reserve(bb, member, limit):
    if limit <= 0:
        return False
    with bb._lock, bb._conn:
        return bb._conn.execute(
            "INSERT INTO refinement_usage VALUES (?,?,1) ON CONFLICT(member,day) DO UPDATE "
            "SET used=used+1 WHERE used<?", (member.lower(), day(), limit)).rowcount == 1


def history(bb, artifact, member, limit, hidden=()):
    with bb._lock:
        row = bb._conn.execute("SELECT used FROM refinement_usage WHERE member=? AND day=?",
                               (member.lower(), day())).fetchone()
        rows = bb._conn.execute(
            "SELECT * FROM refinement_rounds WHERE project_id=? AND (run_id,task_id) IN "
            "(SELECT run_id,task_id FROM refinement_rounds WHERE project_id=? AND artifact_id=?) ORDER BY round_no",
            (artifact.project_id, artifact.project_id, artifact.artifact_id)).fetchall()
    rounds = []
    for r in rows:
        if r["artifact_id"] in hidden:
            continue
        entry = {k: r[k] for k in ("round_no", "stop_reason", "author_family", "judge_family", "duration_s")}
        for key in ("issues", "responses", "rulings", "verifier"):
            entry[key] = json.loads(r[key + "_json"])
        rounds.append(entry)
    return {"rounds": rounds, "used": row[0] if row else 0, "limit": limit}


def normalize(issues, findings, refs=()):
    seen = {(f.code, f.target) for f in findings}
    valid = {f.code for f in findings} | set(refs)
    results = []
    for i in issues[:8]:
        evidence = i.evidence
        key = (evidence.ref or i.claim, i.target)
        if key in seen:
            continue
        seen.add(key)
        if evidence.kind == "none" or not evidence.ref or evidence.ref not in valid:
            i = i.model_copy(update={"severity": "minor"})
        results.append(i)
    return results


def usage_tokens(u, side):
    return u.get(side + "_tokens") or u.get("estimated_" + side + "_tokens") or 0


class Refinement:
    def __init__(self, reviewer, task, run_id):
        self.reviewer = reviewer
        self.bb = reviewer.bb
        self.settings = reviewer.settings
        self.task = task
        self.run_id = run_id or uuid.uuid4().hex
        self.started = time.monotonic()
        self.tokens = 0
        self.previous = None
        self.errors = None
        self.best = None
        self.stop = ""
        self.patches = []
        self.ledger = []
        self.shadow = self.settings.refine_loop == "shadow"

    def remaining(self):
        return self.settings.refine_budget_s - (time.monotonic() - self.started)

    def account(self, usage):
        self.usage.append(usage)
        self.tokens += usage_tokens(usage, "input") + usage_tokens(usage, "output")

    async def call(self, fn, *args):
        if self.remaining() <= 0 or self.tokens >= self.settings.refine_budget_tokens:
            raise TimeoutError
        result, usage = await asyncio.wait_for(fn(*args), self.remaining())
        self.account(usage)
        actual = family(f"{usage['provider']}:{usage.get('model', '')}")
        return result, actual

    async def discuss(self, art, checks, charter, findings):
        author = art.author_provider
        options = self.reviewer.candidates(author, self.task.agent_id)
        if not options:
            return "needs_human"
        refs = [*art.verification.get("anchor_ids", []), *art.summary.key_metrics, *art.verification]
        high = "꼼꼼히" in self.task.instruction or (
            art.artifact_type in ("hw", "me") and art.verification.get("target_prl", 0) >= 3)
        critics = {}
        seen = set()
        for provider in options[:2]:
            if self.critics and (not high or provider == author):
                break
            raw, actual = await self.call(self.reviewer.critique, provider, art, charter, checks)
            if actual == author and not self.shadow:
                art.same_family_review = True
            if actual in self.critics:
                continue
            self.critics.append(actual)
            for i in normalize(raw.issues, findings, refs):
                key = (i.target, i.evidence.ref or i.claim)
                if key in seen:
                    continue
                seen.add(key)
                i.issue_id = f"I{len(self.issues)+1}"
                critics[i.issue_id] = actual
                self.issues.append(i)
                high |= i.category == "safety_physics"
        matters = [i for i in self.issues if i.severity != "minor"]
        if not matters or self.shadow:
            return "converged" if not matters else ""
        responses, actual = await self.call(self.reviewer.respond, art, matters)
        if actual != author:
            return "needs_human"
        by_id = {r.issue_id: r for r in responses.responses}
        pending = []
        human = False
        for issue in matters:
            key = issue.issue_id
            r = by_id.get(key, IssueResponse(issue_id=key, action="defer"))
            self.responses.append(r)
            if r.action == "accept":
                self.patches.extend(r.patch)
                pending.append(issue)
                continue
            judge = next((p for p in options if p not in (author, critics[key])), None)
            if issue.category == "safety_physics" or r.action == "defer" or not judge:
                ruling = JudgeRuling(issue_id=key, ruling="needs_human", reason="담당자 판단 필요")
            else:
                verdict, actual = await self.call(self.reviewer.judge, judge, author,
                                                   [{"issue": issue.model_dump(), "response": r.model_dump()}],
                                                   (art.author.name, art.author.id))
                self.judge = actual
                ruling = next((j for j in verdict.rulings if j.issue_id == key), None)
                if actual != judge or not ruling:
                    ruling = JudgeRuling(issue_id=key, ruling="needs_human", reason="독립 판정 없음")
            self.rulings.append(ruling)
            if ruling.ruling != "dismiss":
                pending.append(issue)
            if ruling.ruling == "needs_human":
                human = True
                self.ledger.append(Assumption(assumption_id=f"{art.artifact_id}-{key}",
                                              statement=issue.claim, source="estimate", owner="팀장"))
        dismissed = {j.issue_id for j in self.rulings if j.ruling == "dismiss"}
        self.open = [i for i in self.issues if i.issue_id not in dismissed]
        return "needs_human" if human else "" if pending else "converged"

    def record(self, art, number, checks, elapsed):
        def dump(rows):
            return json.dumps([v.model_dump() for v in rows], ensure_ascii=False)
        with self.bb._lock, self.bb._conn:
            self.bb._conn.execute(
                "INSERT INTO refinement_rounds VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uuid.uuid4().hex, art.project_id, self.run_id, self.task.task_id, art.artifact_id, number,
                 art.author_provider, json.dumps(self.critics), self.judge, json.dumps(checks, ensure_ascii=False),
                 dump(self.issues), dump(self.responses), dump(self.rulings),
                 sum(usage_tokens(u, "input") for u in self.usage),
                 sum(usage_tokens(u, "output") for u in self.usage),
                 sum(u.get("cost_usd", 0) or 0 for u in self.usage), elapsed, self.stop,
                 datetime.now(timezone.utc).isoformat()))

    async def review(self, art, charter, inputs, usage, retry):
        start = time.monotonic()
        self.critics, self.judge, self.usage = [], "", []
        self.issues, self.responses, self.rulings, self.patches = [], [], [], []
        self.open = self.issues
        self.account(usage)
        req = current_requester()
        member = (req.email if req else "") or "local"
        if not self.shadow:
            for key in missing(self.task.instruction + " " + charter.model_dump_json()):
                if key not in [a.statement for a in art.assumptions]:
                    art.assumptions.append(Assumption(assumption_id=f"missing-{key}", statement=key,
                                                      source="estimate", owner=self.task.agent_id))
        ctx = VerifyContext(art, self.bb.read_content(art), charter, self.bb, inputs, usage,
                            enforce_budget=self.settings.review_enforce_budget)
        results = await asyncio.to_thread(run_all, ctx)
        findings = [f for v in results for f in v.findings]
        checks = [{**asdict(v), "files": []} for v in results]
        blockers = [f for f in findings if f.severity in ("blocker", "major")]
        errors = len(blockers)
        reason = ""
        sample = not self.shadow or random.random() < self.settings.refine_shadow_sample
        if sample and (self.remaining() <= 0 or self.tokens >= self.settings.refine_budget_tokens
                       or not reserve(self.bb, member, self.settings.refine_daily_rounds_per_member)):
            reason = "budget"
        elif not blockers:
            if sample:
                try:
                    reason = await self.discuss(art, checks, charter, findings)
                except TimeoutError:
                    reason = "budget"
            else:
                reason = "converged"
        issues = [ReviewIssue(severity="critical" if f.severity == "blocker" else "major", category="schema",
                              description=f"{f.verifier} · {f.code} · {f.detail}", fix_instruction=f.detail)
                  for f in blockers]
        for i in self.open:
            kind = i.category if i.category not in ("manufacturability", "requirement_gap") else "hypothesis_fit"
            issues.append(ReviewIssue(severity=i.severity, category=kind, description=i.claim, fix_instruction=i.fix))
        if not self.shadow:
            art.assumptions.extend(self.ledger)
            art.verification["estimate"] = any(a.source == "estimate" for a in art.assumptions)
            for v in results:
                art.verification.update(v.badges)
            self.bb.save_artifact(art)
        sig = tuple(sorted((i.category, i.description) for i in issues if i.severity != "minor"))
        if not reason and self.previous == sig and sig:
            reason = "two_strike"
        if not reason and errors and self.errors is not None and errors >= self.errors:
            reason = "no_progress"
        if not reason and retry + 1 >= self.settings.refine_max_rounds:
            reason = "max_rounds"
        self.previous, self.errors = sig, errors
        self.stop = reason
        score = tuple(sum(i.severity == sev for i in issues) for sev in ("critical", "major", "minor"))
        if reason != "budget" and (not self.best or score < self.best[0]):
            self.best = score, art, usage, issues
        self.record(art, retry + 1, checks, time.monotonic() - start)
        if reason == "budget" and self.best:
            _, art, usage, issues = self.best
        if reason and reason != "converged" and not any(i.severity != "minor" for i in issues):
            issues.append(ReviewIssue(severity="major", category="schema", description=reason,
                                      fix_instruction="자동 검토 미완료 · 담당자 확인이 필요합니다."))
        outcome = ReviewResult(target_artifact_id=art.artifact_id, reviewer_model="DRL:" + ",".join(self.critics),
                               decision="PASS" if reason == "converged" else "ESCALATE" if reason else "REJECT",
                               issues=issues, advisory_notes=[reason] if reason else [], retry_count=retry)
        return art, usage, outcome, self.usage[1:]


def patched(output, patches):
    """Apply only typed JSON pointer updates inside the author schema, then validate again."""
    data = output.model_dump(mode="json")
    for op in patches:
        if not op.path.startswith("/") or len(op.path) > 512:
            raise ValueError("invalid patch path")
        parts = [part.replace("~1", "/").replace("~0", "~") for part in op.path[1:].split("/")]
        if parts[0] in ("claims", "assumptions", "visual_concept_prompt", "deck", "wbs"):
            raise ValueError("출처·가정·외부 파일 참조는 자동 수정할 수 없습니다.")
        parent = data
        for part in parts[:-1]:
            if isinstance(parent, list) and part.isdecimal():
                parent = parent[int(part)]
            elif isinstance(parent, dict):
                parent = parent[part]
            else:
                raise ValueError("invalid patch parent")
        last = parts[-1]
        if isinstance(parent, list) and last.isdecimal():
            last = int(last)
            if op.op == "add":
                if last > len(parent):
                    raise ValueError("invalid index")
                parent.insert(last, op.value)
                continue
        elif not isinstance(parent, dict) or last not in parent:
            raise ValueError("invalid field")
        if op.op == "remove":
            del parent[last]
        else:
            parent[last] = op.value
    return type(output).model_validate(data, strict=True)


def draft_score(bb, artifact, usage, inputs, charter):
    checks = run_all(VerifyContext(artifact, bb.read_content(artifact), charter, bb, inputs, usage))
    return (sum(f.severity == "blocker" for v in checks for f in v.findings),
            sum(f.severity == "major" for v in checks for f in v.findings),
            sum(v.status in ("skipped", "indeterminate") for v in checks))
