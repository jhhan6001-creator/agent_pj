"""Engine 2.8.0 · 4단계 고정밀 'AI 다음 작업 제안' 엔진.

1. DB 사실(Fact) 기반 트리거로 후보 추출 (토큰 0원 · 환각 0%)
2. 사용자 역할·직군·참여 과제 개인화 + 팀장 PC 로컬 업무 성향 메모리(`WorkProfileStore`) 가중치 반영
3. `[실행]` / `[무시]` 피드백 학습 루프 반영 (무시한 동일 조건 제안 72시간 재노출 차단)
4. 홈 위젯(최대 4건) 및 과제 상세 1줄 컨텍스트 제안 바(최대 2건) 공통 제공
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

from .assistant_schedule import evidence_of
from .commitments import mail_candidate_plan
from .gates import gate_offer

log = logging.getLogger("rdax.next_actions")


def default_greeting(display_name: str, is_lead: bool, top_count: int) -> str:
    who = f"{display_name}님" if display_name else ("팀장님" if is_lead else "담당자님")
    return f"{who}, 먼저 볼 일 {top_count}건을 골랐습니다." if top_count else f"{who}, 지금 권할 일은 없습니다."


def default_speech(item: dict[str, Any], who: str) -> str:
    """말풍선에 넣을 한마디. 목록은 title 과 reason 을 따로 보인다."""
    ask = {"open_mail_draft": "메일 초안을 만들까요?", "synthesize_urgent": "한 쪽 요약으로 정리할까요?",
           "run_command": "AI가 바로 반영할까요?"}.get(item.get("action_kind") or "", "")
    head = "" if ask else f"{item.get('title', '')}. "
    return f"{who}, {head}{item.get('reason', '')} {ask}".rstrip()


def due_phrase(days: int) -> str:
    """제안 이유에 적는 기한. 화면의 「2일 지남 · 오늘 마감 · D-2」 와 같은 뜻이다."""
    if days < 0:
        return f"기한이 {-days}일 지났습니다."
    return f"마감까지 {days}일 남았습니다." if days else "오늘이 마감입니다."


def day_word(label: str) -> str:
    """서버 이름표(「지연 D+2」 「오늘(D-day)」 「병목 D+5」)를 사람이 읽는 글에 적는 말로. 화면의 lib/dates.ts dayWord 와 같다."""
    held = label.startswith("병목")
    label = re.sub(r"^지연\s+(?=D\+)", "", re.sub(r"오늘\(D-day\)|D-Day", "오늘 마감", label)).replace("일정 미정", "기한 미정")
    return re.sub(r"D\+(\d+)", lambda m: f"{m[1]}일 지남" if not held else "오늘 생김" if m[1] == "0" else f"{m[1]}일째", label)


def urgent_progress(task: dict[str, Any]) -> str:
    due, total = due_phrase(int(task["delta_days"])), task.get("total_count") or 0
    return f"{due} 담당 항목 {total}개 가운데 {task.get('done_count') or 0}개가 끝났습니다." if total else due


def bottleneck_reason(b: dict[str, Any]) -> str:
    days = int(b.get("days_open") or 0)
    return " ".join(([f"{days}일째 풀리지 않았습니다."] if days else [])
                    + (["해소 예정일이 지났습니다."] if b.get("overdue") else []))


class NextActionEngine:
    def __init__(self, engine: Any):
        self.engine = engine

    def suggest_for_user(
        self,
        *,
        email: str = "",
        role: str = "member",
        discipline: str = "",
        project_id: str = "",
        route: str = "home",
        limit: int = 4,
    ) -> list[dict[str, Any]]:
        em = (email or "").strip().lower()
        is_lead = role == "lead"
        route_key = (route or "home").strip().lower()
        profiles = getattr(self.engine, "work_profiles", None)
        assistant = getattr(self.engine, "assistant", None)
        u_rec = self.engine.ops.get_user(em) if em else None
        display_name = (u_rec or {}).get("display_name") or ""
        who = f"{display_name}님" if display_name else ("팀장님" if is_lead else "담당자님")
        candidates: list[dict[str, Any]] = []

        def add_candidate(
            *,
            key: str,
            sugg_type: str,
            title: str,
            reason: str,
            cta_label: str,
            action_kind: str,
            base_score: float,
            payload: dict[str, Any],
            pid: str = "",
            badge: str = "",
            route_affinity: tuple[str, ...] = (),
        ) -> None:
            if project_id and pid != project_id:
                return
            if profiles is not None and em and profiles.is_dismissed(em, key):
                return
            evidence = evidence_of(title, reason)
            if assistant is not None and em and assistant.hidden(em, key, sugg_type, evidence):
                return  # 4.19.0 (ADR 072): 이번만 닫기 · 내일 다시 · 이 종류 숨기기
            weight = profiles.action_weight(em, sugg_type) if (profiles is not None and em) else 1.0
            route_boost = 1.18 if (route_affinity and route_key in route_affinity) else 1.0
            item = {
                "key": key,
                "type": sugg_type,
                "title": title,
                "reason": reason,
                "cta_label": cta_label,
                "action_kind": action_kind,  # run_command | synthesize_urgent | open_mail_draft | open_project | open_bottlenecks | open_route
                "needs_mail": action_kind == "open_mail_draft",
                "payload": payload,
                "project_id": pid,
                "badge": badge,
                "score": round(base_score * weight * route_boost, 2),
                "weight": weight,
                "evidence": evidence,
            }
            item["speech"] = default_speech(item, who)
            candidates.append(item)

        # ------------------------------------------------------------------
        # Trigger 1: `#긴급업무` 완료 → 취합 요약 생성 또는 보고 메일 초안 작성
        # ------------------------------------------------------------------
        urgent_store = getattr(self.engine, "urgent", None)
        if urgent_store is not None and not project_id:
            for ut in urgent_store.list(include_done=True, limit=25):
                tid = ut["id"]
                if ut["status"] == "done" and not ut.get("summary_md"):
                    add_candidate(
                        key=f"urg_synth:{tid}",
                        sugg_type="urgent_summary",
                        title=f"'{ut['title']}' 취합 요약 만들기",
                        reason=f"담당 항목 {ut['done_count']}/{ut['total_count']} 완료 · 첨부 {len(ut.get('files') or [])}건이 모였습니다.",
                        cta_label="1페이지 요약 생성",
                        action_kind="synthesize_urgent",
                        base_score=96.0 if is_lead else 84.0,
                        payload={"task_id": tid},
                        badge="#긴급업무",
                    )
                elif ut["status"] == "done" and ut.get("summary_md"):
                    # Platform 4.3.0: 이미 보낸 맥락은 다시 제안하지 않고, 내 미발송 초안은 이어서 검토하게 한다
                    plan, draft_id = mail_candidate_plan(self.engine, em, "urgent_task", tid)
                    if plan == "skip":
                        continue
                    add_candidate(
                        key=f"urg_mail:{tid}" if plan == "new" else f"urg_mail_resume:{tid}",
                        sugg_type="mail_draft",
                        title=(f"'{ut['title']}' 보고 메일 초안 작성" if plan == "new"
                               else f"'{ut['title']}' 보고 메일 초안 이어서 검토"),
                        reason="취합 요약이 준비되었습니다. 이카운트 임시보관함 저장 또는 확인 후 발송할 수 있습니다.",
                        cta_label="메일 초안 작성",
                        action_kind="open_mail_draft",
                        base_score=88.0 if is_lead else 72.0,
                        payload={"context_type": "urgent_task", "context_id": tid, "reuse_existing": plan == "resume",
                                 "instruction": f"#긴급업무 '{ut['title']}' 완료 결과 보고 메일 초안 작성"},
                        badge="메일 제안",
                    )
                elif ut["status"] != "done" and ut.get("delta_days") is not None and ut["delta_days"] <= 1:
                    add_candidate(
                        key=f"urg_due:{tid}:{ut['done_count']}",
                        sugg_type="urgent_summary",
                        title=f"긴급업무 '{ut['title']}' 중간 취합",
                        reason=urgent_progress(ut),
                        cta_label="중간 취합 요약",
                        action_kind="synthesize_urgent",
                        base_score=92.0,
                        payload={"task_id": tid},
                        badge="기한 지남" if ut["delta_days"] < 0 else "마감 임박",
                    )

        # ------------------------------------------------------------------
        # Trigger 2: 외주/부품 병목 장기화·기한 초과 → 납기 확인 메일 초안 제안
        # ------------------------------------------------------------------
        bn_store = getattr(self.engine, "bottlenecks", None)
        if bn_store is not None:
            for b in bn_store.list(statuses=("open", "escalated"), limit=40):
                bpid = b.get("project_id", "")
                if b.get("overdue") or (b.get("days_open") or 0) >= 3:
                    if mail_candidate_plan(self.engine, em, "bottleneck", b["id"], resend_after_hours=72)[0] == "skip":
                        continue  # 4.3.0: 최근 3일 안에 같은 병목 확인 메일을 보냈으면 재제안하지 않음
                    cp = b.get("counterparty") or "담당 부서·업체"
                    add_candidate(
                        key=f"bn_mail:{b['id']}:{b.get('days_open', 0) // 3}",
                        sugg_type="bottleneck_mail",
                        title=f"{cp}에 '{b['title']}' 일정 확인 메일 쓰기",
                        reason=bottleneck_reason(b),
                        cta_label="확인 메일 초안",
                        action_kind="open_mail_draft",
                        base_score=90.0 if (is_lead or b.get("overdue")) else 78.0,
                        payload={
                            "context_type": "bottleneck",
                            "context_id": b["id"],
                            "project_id": bpid,
                            "instruction": f"{cp} 담당자에게 '{b['title']}' 진행 현황 및 회신 일정 확인 요청 메일 작성",
                        },
                        pid=bpid,
                        badge="병목 대응",
                    )

        # ------------------------------------------------------------------
        # Trigger 3: 정식 과제(ACTIVE) Slack 공유 근거 신규 유입 → 설계/PPT 보완 실행 제안
        # ------------------------------------------------------------------
        metas = self.engine.ax.all_project_meta()
        for row in self.engine.bb.list_project_rows(False):
            p = row["project"]
            pid = p.project_id
            meta = metas.get(pid, {})
            stage = meta.get("lifecycle_stage", "ACTIVE")

            if p.pending_human_gate:
                offer = gate_offer(p.project_name, p.pending_human_gate.get("kind", ""))
                add_candidate(
                    key=f"gate:{pid}:{p.pending_human_gate.get('kind', '')}",
                    sugg_type="gate_approval",
                    title=offer["title"],
                    reason=offer["reason"],
                    cta_label=offer["cta"],
                    action_kind="open_project",
                    base_score=95.0 if is_lead else 60.0,
                    payload={"project_id": pid, "tab": offer["tab"]},
                    pid=pid,
                    badge=offer["badge"],
                )

            if stage == "ACTIVE":
                slack_evs = [
                    e for e in self.engine.ax.list_evidences(project_id=pid, limit=30)
                    if e.get("sub_agent") == "slack_shared"
                ]
                if slack_evs:
                    sample_titles = ", ".join(e.get("source_title") or "자료" for e in slack_evs[:2])
                    add_candidate(
                        key=f"slack_ev:{pid}:{len(slack_evs)}",
                        sugg_type="slack_evidence_sync",
                        title=f"'{p.project_name}'에 반영된 Slack 자료 {len(slack_evs)}건으로 설계 보완",
                        reason=f"최근 공유된 근거({sample_titles})를 설계안·PPT 수치에 반영할 수 있습니다.",
                        cta_label="근거 반영 AI 실행",
                        action_kind="run_command",
                        base_score=86.0 if discipline in ("hw", "me", "fw", "lead", "") else 76.0,
                        payload={
                            "project_id": pid,
                            "prompt": f"최근 Slack에서 공유되어 근거 DB에 등록된 자료({sample_titles})의 핵심 수치를 반영해 현재 설계안과 결과 PPT를 보완해줘.",
                        },
                        pid=pid,
                        badge="Slack 근거",
                    )

        # ------------------------------------------------------------------
        # Trigger 4: 아이디어방 자유의견 축적 → 제안서 초안 반영 제안
        # ------------------------------------------------------------------
        if project_id:
            meta = metas.get(project_id, {})
            if meta.get("lifecycle_stage") == "IDEA":
                try:
                    notes = self.engine.ops.list_idea_notes(project_id)
                    if len(notes) >= 2:
                        add_candidate(
                            key=f"idea_draft:{project_id}:{len(notes)}",
                            sugg_type="idea_draft_update",
                            title=f"아이디어 의견 {len(notes)}건으로 제안서 초안 정리",
                            reason=f"팀 자유의견 {len(notes)}건이 쌓여 있습니다. 핵심 내용을 제안서 초안으로 묶을 수 있습니다.",
                            cta_label="제안서 초안 갱신",
                            action_kind="open_project",
                            base_score=89.0,
                            payload={"project_id": project_id},
                            pid=project_id,
                            badge="아이디어방",
                            route_affinity=("project",),
                        )
                except Exception:  # noqa: BLE001
                    pass

        # 점수순 정렬 및 개인화 힌트 부착
        candidates.sort(key=lambda x: -x["score"])
        hint = profiles.guidance_hint_for(em) if (profiles is not None and em) else ""
        top = candidates[: max(1, min(limit, 8))]
        if hint:
            for item in top:
                item["profile_hint"] = hint
        return top

    async def suggest_conversational(
        self,
        *,
        email: str = "",
        role: str = "member",
        discipline: str = "",
        project_id: str = "",
        route: str = "home",
        limit: int = 3,
        visible: Optional[Any] = None,
    ) -> dict[str, Any]:
        """DB 실사실 후보를 결정론 문구로 돌려준다.

        Platform 4.2.0: 팀 공용 경량 LLM(`engine.quick.polish`) 동기 리라이팅을 제거했다. 선제 제안 경로의 공용 토큰
        소모는 0원이며, 자연어 승격은 개인 PC Connect 유휴 슬롯의 L3 추론(`core/proactive_engine.py`)만 담당한다.
        visible(project_id) 가 주어지면 볼 수 없는 과제의 제안은 뺀다.
        """
        em = (email or "").strip().lower()
        is_lead = role == "lead"
        route_key = (route or "home").strip().lower()
        u_rec = self.engine.ops.get_user(em) if em else None
        display_name = (u_rec or {}).get("display_name") or ""
        items = self.suggest_for_user(
            email=em, role=role, discipline=discipline, project_id=project_id, route=route_key,
            limit=max(limit, 1) + (4 if visible is not None else 0),
        )
        if visible is not None:
            items = [i for i in items if not i.get("project_id") or visible(i["project_id"])]
        items = items[: max(1, min(limit, 8))]
        greeting = default_greeting(display_name, is_lead, len(items))
        return {"greeting": greeting, "route": route_key, "items": items, "llm_polished": False}
