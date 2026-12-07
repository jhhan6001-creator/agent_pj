"""DAG 실행기: 병렬/직렬 실행 + 리뷰 루프 + HumanGate (명세서 5.6).

- depends_on 이 모두 끝난 태스크들을 asyncio.gather 로 병렬 실행
- 각 단계마다 on_progress(status_msg) 콜백 호출 (Slack 스레드 실시간 보고용)
- 리뷰 REJECT 시 fix_instruction 을 주입해 재실행 (최대 2회), 이후 ESCALATE
- ESCALATE 또는 pb_poc_proposal 최종 단계에서 pending_human_gate 설정 후 일시 정지
- resume(project_id, "approve" | "revise" | "view") 로 게이트를 이어서 처리
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal, Optional

from agents.registry import AGENT_SPECS, AgentRunner

from .blackboard import Blackboard
from .config import Settings
from .llm_clients import LLMClient, LLMClientProtocol, MockLLMClient
from .reviewer import Reviewer
from .router import PLAYBOOK_PHASE, Router
from .schemas import Actor, Artifact, IncomingEvent, ReviewResult, SubTask, TaskPlan

log = logging.getLogger("rdax.engine")

ProgressFn = Optional[Callable[[str], Awaitable[None]]]
ResultKind = Literal["direct", "completed", "gate", "view", "info", "error"]


@dataclass
class EngineResult:
    kind: ResultKind
    message: str
    project_id: str
    thread_id: str = ""
    plan: Optional[TaskPlan] = None
    artifacts: list[Artifact] = field(default_factory=list)
    reviews: list[ReviewResult] = field(default_factory=list)
    gate: Optional[dict[str, Any]] = None
    usage: list[dict[str, Any]] = field(default_factory=list)

    def usage_totals(self) -> dict[str, dict[str, int]]:
        totals: dict[str, dict[str, int]] = defaultdict(lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        for u in self.usage:
            if not u:
                continue
            t = totals[u.get("provider", "?")]
            t["calls"] += 1
            t["input_tokens"] += u.get("input_tokens", 0)
            t["output_tokens"] += u.get("output_tokens", 0)
        return dict(totals)


@dataclass
class _TaskOutcome:
    task: SubTask
    status: Literal["ok", "escalated", "error"]
    artifact: Optional[Artifact] = None
    review: Optional[ReviewResult] = None
    error: str = ""
    usage: list[dict[str, Any]] = field(default_factory=list)


def build_llm(settings: Settings) -> LLMClientProtocol:
    return MockLLMClient() if settings.mock_llm else LLMClient(settings)


class Engine:
    def __init__(self, settings: Settings, llm: Optional[LLMClientProtocol] = None, blackboard: Optional[Blackboard] = None):
        settings.ensure_dirs()
        self.settings = settings
        self.llm = llm or build_llm(settings)
        self.bb = blackboard or Blackboard(settings.db_path, settings.workspace_dir)
        self.router = Router(settings, self.llm, self.bb)
        self.reviewer = Reviewer(settings, self.llm, self.bb)
        self.runner = AgentRunner(settings, self.llm, self.bb)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    # ================================================================ 진입점
    async def handle_event(self, event: IncomingEvent, on_progress: ProgressFn = None,
                           project_name: Optional[str] = None) -> EngineResult:
        async with self._locks[event.project_id]:
            self.bb.log_event(event)
            project = self.bb.get_project(event.project_id, project_name)

            gate = project.pending_human_gate
            if gate and gate.get("awaiting_feedback"):
                return await self._resume_locked(event.project_id, "revise", event.message, on_progress)

            usage: list[dict[str, Any]] = []
            await _emit(on_progress, "🔄 [Router] 요청 분석 중...")
            try:
                plan, u = await self.router.route(project, event)
            except Exception as exc:  # noqa: BLE001
                log.exception("라우팅 실패")
                return EngineResult("error", f"❌ 라우팅 실패: {exc}", event.project_id, event.thread_id)
            usage.append(u)

            project = self.bb.apply_charter_updates(project, plan.charter_updates)
            if plan.playbook_id in PLAYBOOK_PHASE:
                project.phase = PLAYBOOK_PHASE[plan.playbook_id]  # type: ignore[assignment]
                self.bb.save_project(project)

            if plan.tier == "tier0_direct":
                return EngineResult("direct", plan.direct_answer or plan.intent_summary,
                                    event.project_id, event.thread_id, plan=plan, usage=usage)

            label = plan.playbook_id or "단발 업무"
            await _emit(on_progress, f"🧭 [Router] {plan.tier} / {label}: {plan.intent_summary}")
            result = await self._run_plan(event.project_id, event.thread_id, plan, {}, event.attachments,
                                          on_progress, final_gate=True)
            result.usage = usage + result.usage
            return result

    async def resume(self, project_id: str, action: Literal["approve", "revise", "view"],
                     feedback: Optional[str] = None, on_progress: ProgressFn = None) -> EngineResult:
        async with self._locks[project_id]:
            return await self._resume_locked(project_id, action, feedback, on_progress)

    # ================================================================ HumanGate
    async def _resume_locked(self, project_id: str, action: str, feedback: Optional[str],
                             on_progress: ProgressFn) -> EngineResult:
        project = self.bb.get_project(project_id)
        gate = project.pending_human_gate

        if action == "view":
            arts = self.bb.list_artifacts(project_id)
            lines = [f"- `{a.artifact_id}` [{a.status}] {a.content_path}" for a in arts] or ["- (산출물 없음)"]
            return EngineResult("view", "📄 전체 산출물 경로\n" + "\n".join(lines), project_id,
                                gate.get("thread_id", "") if gate else "", artifacts=arts, gate=gate)

        if not gate:
            return EngineResult("info", "대기 중인 승인 요청이 없습니다.", project_id)

        thread_id = gate.get("thread_id", "")
        plan = TaskPlan.model_validate(gate["plan"])
        completed: dict[str, str] = dict(gate.get("completed", {}))
        attachments: list[str] = gate.get("attachments", [])

        if action == "revise" and not (feedback and feedback.strip()):
            gate["awaiting_feedback"] = True
            project.pending_human_gate = gate
            self.bb.save_project(project)
            return EngineResult("info", "✏️ 수정 조건이나 피드백을 이 스레드에 입력해 주세요.", project_id, thread_id, gate=gate)

        # 게이트 해제
        project.pending_human_gate = None
        self.bb.save_project(project)

        if gate["kind"] == "escalation":
            escalations = gate.get("escalations", [])
            if action == "approve":
                for esc in escalations:
                    self.bb.set_artifact_status(esc["artifact_id"], "approved")
                    completed[esc["task_id"]] = esc["artifact_id"]
                await _emit(on_progress, "✅ 팀장 승인으로 에스컬레이션 산출물을 채택하고 계속 진행합니다.")
                return await self._run_plan(project_id, thread_id, plan, completed, attachments, on_progress,
                                            final_gate=gate.get("final_gate", True))
            # revise: 팀장 피드백을 수정 지시로 주입해 해당 태스크 재실행 (재시도 카운트 초기화)
            tasks = {t.task_id: t for t in plan.subtasks}
            outcomes = await asyncio.gather(*[
                self._run_task(project_id, tasks[e["task_id"]], completed, attachments, on_progress,
                               fix_instructions=[f"[팀장 피드백] {feedback}"])
                for e in escalations if e["task_id"] in tasks
            ])
            usage: list[dict[str, Any]] = []
            stop = self._collect(outcomes, completed, usage)
            if stop is not None:
                return await self._stop_with(stop, project_id, thread_id, plan, completed, attachments, outcomes, usage,
                                             final_gate=gate.get("final_gate", True))
            res = await self._run_plan(project_id, thread_id, plan, completed, attachments, on_progress,
                                       final_gate=gate.get("final_gate", True))
            res.usage = usage + res.usage
            return res

        if gate["kind"] == "ppt_approval":
            if action == "approve":
                for aid in completed.values():
                    art = self.bb.get_artifact(aid)
                    if art and art.status == "verified":
                        self.bb.set_artifact_status(aid, "approved")
                await _emit(on_progress, "✅ 승인 완료. ⚡ [PPT Builder] 경영진 보고 스토리보드 생성 중...")
                ppt_task = SubTask(
                    task_id="t_ppt", agent_id="ppt_builder",
                    instruction="지금까지 승인된 PoC 제안 산출물을 경영진 보고용 슬라이드 스토리보드로 정리하라.",
                    input_artifact_ids=list(completed.values()),
                )
                ppt_plan = TaskPlan(tier="tier1_targeted", intent_summary="PoC 제안 PPT 스토리보드 생성", subtasks=[ppt_task])
                return await self._run_plan(project_id, thread_id, ppt_plan, {}, attachments, on_progress, final_gate=False)
            # revise: 피드백을 새 요청으로 라우팅
            event = IncomingEvent(
                event_id=f"revise_{uuid.uuid4().hex[:10]}", project_id=project_id, thread_id=thread_id,
                source="slack" if thread_id and not thread_id.startswith("cli") else "cli",
                actor=Actor(id="lead_gate", name="팀장", role="lead"),
                message=f"[PoC 제안 수정 요청] {feedback}\n(원 요청 의도: {plan.intent_summary})",
                attachments=attachments,
            )
            self.bb.log_event(event)
            await _emit(on_progress, "✏️ 피드백을 반영해 다시 계획합니다.")
            project = self.bb.get_project(project_id)
            plan2, u = await self.router.route(project, event)
            self.bb.apply_charter_updates(project, plan2.charter_updates)
            if plan2.tier == "tier0_direct":
                return EngineResult("direct", plan2.direct_answer or plan2.intent_summary, project_id, thread_id,
                                    plan=plan2, usage=[u])
            res = await self._run_plan(project_id, thread_id, plan2, {}, attachments, on_progress, final_gate=True)
            res.usage = [u] + res.usage
            return res

        return EngineResult("error", f"알 수 없는 게이트 종류: {gate.get('kind')}", project_id, thread_id)

    # ================================================================ DAG
    async def _run_plan(self, project_id: str, thread_id: str, plan: TaskPlan, completed: dict[str, str],
                        attachments: list[str], on_progress: ProgressFn, *, final_gate: bool) -> EngineResult:
        tasks = {t.task_id: t for t in plan.subtasks}
        for t in tasks.values():  # 존재하지 않는 의존성은 무시
            t.depends_on = [d for d in t.depends_on if d in tasks]
        usage: list[dict[str, Any]] = []
        produced: list[Artifact] = []
        reviews: list[ReviewResult] = []

        while True:
            pending = [t for t in tasks.values() if t.task_id not in completed]
            if not pending:
                break
            ready = [t for t in pending if all(d in completed for d in t.depends_on)]
            if not ready:
                return EngineResult("error", "❌ 실행 계획에 순환 의존성이 있습니다.", project_id, thread_id, plan=plan)

            names = " + ".join(AGENT_SPECS[t.agent_id].display_name for t in ready)
            await _emit(on_progress, f"⚡ [{names}] {'병렬 ' if len(ready) > 1 else ''}실행 중...")
            outcomes = await asyncio.gather(*[
                self._run_task(project_id, t, completed, attachments, on_progress) for t in ready
            ])
            for o in outcomes:
                if o.artifact:
                    produced.append(o.artifact)
                if o.review:
                    reviews.append(o.review)
            stop = self._collect(outcomes, completed, usage)
            if stop is not None:
                res = await self._stop_with(stop, project_id, thread_id, plan, completed, attachments, outcomes, usage,
                                            final_gate=final_gate)
                res.artifacts = produced
                res.reviews = reviews
                return res

        final_artifacts = [a for a in (self.bb.get_artifact(aid) for aid in completed.values()) if a]

        if final_gate and plan.playbook_id == "pb_poc_proposal":
            gate = {
                "kind": "ppt_approval",
                "thread_id": thread_id,
                "plan": plan.model_dump(mode="json"),
                "completed": completed,
                "attachments": attachments,
                "awaiting_feedback": False,
                "final_gate": False,
            }
            self._set_gate(project_id, gate)
            return EngineResult(
                "gate", "🛑 [HumanGate] PoC 제안 검토가 끝났습니다. PPT 스토리보드 생성을 승인해 주세요.",
                project_id, thread_id, plan=plan, artifacts=final_artifacts, reviews=reviews, gate=gate, usage=usage,
            )

        return EngineResult("completed", f"🎉 완료: {plan.intent_summary}", project_id, thread_id,
                            plan=plan, artifacts=final_artifacts, reviews=reviews, usage=usage)

    @staticmethod
    def _collect(outcomes: list[_TaskOutcome], completed: dict[str, str], usage: list[dict[str, Any]]) -> Optional[str]:
        """완료 태스크를 반영하고, 멈춰야 하면 'escalated' | 'error' 를 반환."""
        for o in outcomes:
            usage.extend(o.usage)
            if o.status == "ok" and o.artifact:
                completed[o.task.task_id] = o.artifact.artifact_id
        if any(o.status == "error" for o in outcomes):
            return "error"
        if any(o.status == "escalated" for o in outcomes):
            return "escalated"
        return None

    async def _stop_with(self, stop: str, project_id: str, thread_id: str, plan: TaskPlan, completed: dict[str, str],
                         attachments: list[str], outcomes: list[_TaskOutcome], usage: list[dict[str, Any]],
                         *, final_gate: bool) -> EngineResult:
        if stop == "error":
            errs = "; ".join(f"{AGENT_SPECS[o.task.agent_id].display_name}: {o.error}" for o in outcomes if o.status == "error")
            return EngineResult("error", f"❌ 에이전트 실행 실패: {errs}", project_id, thread_id, plan=plan, usage=usage)

        escalations = [
            {
                "task_id": o.task.task_id,
                "agent_id": o.task.agent_id,
                "artifact_id": o.artifact.artifact_id if o.artifact else "",
                "issues": [i.model_dump() for i in (o.review.issues if o.review else [])],
            }
            for o in outcomes if o.status == "escalated"
        ]
        gate = {
            "kind": "escalation",
            "thread_id": thread_id,
            "plan": plan.model_dump(mode="json"),
            "completed": completed,
            "attachments": attachments,
            "escalations": escalations,
            "awaiting_feedback": False,
            "final_gate": final_gate,
        }
        self._set_gate(project_id, gate)
        who = ", ".join(AGENT_SPECS[e["agent_id"]].display_name for e in escalations)
        arts = [a for a in (self.bb.get_artifact(e["artifact_id"]) for e in escalations) if a]
        return EngineResult(
            "gate", f"⚠️ [ESCALATE] {who} 산출물이 리뷰에서 2회 이상 반려되었습니다. 팀장님 판단이 필요합니다.",
            project_id, thread_id, plan=plan, artifacts=arts,
            reviews=[o.review for o in outcomes if o.review], gate=gate, usage=usage,
        )

    def _set_gate(self, project_id: str, gate: dict[str, Any]) -> None:
        project = self.bb.get_project(project_id)
        project.pending_human_gate = gate
        self.bb.save_project(project)

    async def _run_task(self, project_id: str, task: SubTask, completed: dict[str, str], attachments: list[str],
                        on_progress: ProgressFn, fix_instructions: Optional[list[str]] = None) -> _TaskOutcome:
        name = AGENT_SPECS[task.agent_id].display_name
        input_ids = list(dict.fromkeys(task.input_artifact_ids + [completed[d] for d in task.depends_on if d in completed]))
        retry = 0
        fixes = fix_instructions
        task_usage: list[dict[str, Any]] = []
        outcome: _TaskOutcome
        try:
            while True:
                project = self.bb.get_project(project_id)  # 최신 헌장 반영
                inputs = self.bb.get_verified_artifacts(project_id, input_ids)
                artifact, u = await self.runner.run(task.agent_id, project, task.instruction, inputs, fixes, attachments)
                task_usage.append(u)
                review, u2 = await self.reviewer.review(
                    artifact, project.charter, require_llm=task.require_llm_review, retry_count=retry)
                if u2:
                    task_usage.append(u2)

                if review.decision == "PASS":
                    self.bb.set_artifact_status(artifact.artifact_id, "verified")
                    artifact.status = "verified"
                    tag = f" (리뷰: {review.reviewer_model})" if task.require_llm_review else ""
                    await _emit(on_progress, f"✅ [{name}] 완료: {artifact.summary.headline}{tag}")
                    outcome = _TaskOutcome(task, "ok", artifact, review)
                    break

                self.bb.set_artifact_status(artifact.artifact_id, "rejected")
                artifact.status = "rejected"
                if review.decision == "ESCALATE":
                    await _emit(on_progress, f"⚠️ [{name}] {retry}회 재작성 후에도 반려 → 팀장 판단 요청")
                    outcome = _TaskOutcome(task, "escalated", artifact, review)
                    break

                retry += 1
                fixes = [i.fix_instruction for i in review.issues] or ["리뷰 지적사항을 반영하라."]
                await _emit(on_progress, f"↩️ [{name}] 리뷰 반려 → 수정 후 재실행 ({retry}/{self.settings.max_review_retries})")
        except Exception as exc:  # noqa: BLE001
            log.exception("%s 실행 실패", task.task_id)
            outcome = _TaskOutcome(task, "error", error=str(exc))
        outcome.usage = task_usage
        return outcome


async def _emit(on_progress: ProgressFn, msg: str) -> None:
    log.info(msg)
    if on_progress is None:
        return
    try:
        await on_progress(msg)
    except Exception:  # noqa: BLE001  진행 보고 실패가 실행을 멈추면 안 됨
        log.warning("진행 콜백 실패", exc_info=True)


def format_result(result: EngineResult, max_artifacts: int = 8) -> str:
    """CLI/Slack 공용 결과 요약 텍스트 (Markdown)."""
    lines = [result.message]
    for art in result.artifacts[:max_artifacts]:
        card = art.summary
        lines.append(f"\n*{art.author.name}* · `{art.artifact_id}` [{art.status}]")
        lines.append(f"> {card.headline}")
        for f in card.key_findings[:3]:
            lines.append(f"• {f}")
        if card.open_risks:
            lines.append(f"⚠ 리스크: {card.open_risks[0]}")
    if result.gate and result.gate.get("kind") == "escalation":
        for esc in result.gate.get("escalations", []):
            for issue in esc.get("issues", [])[:3]:
                lines.append(f"❗ [{issue['severity']}/{issue['category']}] {issue['description']}")
    totals = result.usage_totals()
    if totals:
        lines.append("\n_토큰: " + ", ".join(
            f"{p} {t['input_tokens']:,}→{t['output_tokens']:,} ({t['calls']}회)" for p, t in totals.items()) + "_")
    return "\n".join(lines)
