"""Engine 2.8.0 · 4단계 고정밀 'AI 다음 작업 제안' 엔진.

1. DB 사실(Fact) 기반 트리거로 후보 추출 (토큰 0원 · 환각 0%)
2. 사용자 역할·직군·참여 과제 개인화 + 팀장 PC 로컬 업무 성향 메모리(`WorkProfileStore`) 가중치 반영
3. `[실행]` / `[무시]` 피드백 학습 루프 반영 (무시한 동일 조건 제안 72시간 재노출 차단)
4. 홈 위젯(최대 4건) 및 과제 상세 1줄 컨텍스트 제안 바(최대 2건) 공통 제공
"""
from __future__ import annotations

import logging
from typing import Any, Optional

log = logging.getLogger("rdax.next_actions")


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
        limit: int = 4,
    ) -> list[dict[str, Any]]:
        em = (email or "").strip().lower()
        is_lead = role == "lead"
        profiles = getattr(self.engine, "work_profiles", None)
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
        ) -> None:
            if project_id and pid != project_id:
                return
            if profiles is not None and em and profiles.is_dismissed(em, key):
                return
            weight = profiles.action_weight(em, sugg_type) if (profiles is not None and em) else 1.0
            candidates.append({
                "key": key,
                "type": sugg_type,
                "title": title,
                "reason": reason,
                "cta_label": cta_label,
                "action_kind": action_kind,  # run_command | synthesize_urgent | open_mail_draft | open_project | open_bottlenecks
                "payload": payload,
                "project_id": pid,
                "badge": badge,
                "score": round(base_score * weight, 2),
                "weight": weight,
            })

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
                        title=f"#긴급업무 '{ut['title']}' 취합 요약 만들기",
                        reason=f"담당 항목 {ut['done_count']}/{ut['total_count']} 완료 · 첨부 {len(ut.get('files') or [])}건이 모였습니다.",
                        cta_label="1페이지 요약 생성",
                        action_kind="synthesize_urgent",
                        base_score=96.0 if is_lead else 84.0,
                        payload={"task_id": tid},
                        badge="#긴급업무",
                    )
                elif ut["status"] == "done" and ut.get("summary_md"):
                    add_candidate(
                        key=f"urg_mail:{tid}",
                        sugg_type="mail_draft",
                        title=f"'{ut['title']}' 보고 메일 초안 작성",
                        reason="취합 요약이 준비되었습니다. 이카운트 임시보관함 저장 또는 확인 후 발송할 수 있습니다.",
                        cta_label="메일 초안 작성",
                        action_kind="open_mail_draft",
                        base_score=88.0 if is_lead else 72.0,
                        payload={"context_type": "urgent_task", "context_id": tid, "instruction": f"#긴급업무 '{ut['title']}' 완료 결과 보고 메일 초안 작성"},
                        badge="메일 제안",
                    )
                elif ut["status"] != "done" and ut.get("delta_days") is not None and ut["delta_days"] <= 1:
                    add_candidate(
                        key=f"urg_due:{tid}:{ut['done_count']}",
                        sugg_type="urgent_summary",
                        title=f"마감 임박 #긴급업무 '{ut['title']}' 중간 취합",
                        reason=f"마감 {ut.get('d_label') or ut.get('due_date')} · 현재 {ut['done_count']}/{ut['total_count']} 완료 상태입니다.",
                        cta_label="중간 취합 요약",
                        action_kind="synthesize_urgent",
                        base_score=92.0,
                        payload={"task_id": tid},
                        badge="마감 임박",
                    )

        # ------------------------------------------------------------------
        # Trigger 2: 외주/부품 병목 장기화·기한 초과 → 납기 확인 메일 초안 제안
        # ------------------------------------------------------------------
        bn_store = getattr(self.engine, "bottlenecks", None)
        if bn_store is not None:
            for b in bn_store.list(statuses=("open", "escalated"), limit=40):
                bpid = b.get("project_id", "")
                if b.get("overdue") or (b.get("days_open") or 0) >= 3:
                    cp = b.get("counterparty") or "담당 부서·업체"
                    add_candidate(
                        key=f"bn_mail:{b['id']}:{b.get('days_open', 0) // 3}",
                        sugg_type="bottleneck_mail",
                        title=f"{cp}에 '{b['title']}' 일정 확인 메일 쓰기",
                        reason=f"병목 {b.get('d_label', '')} 경과" + (" · 해소 예정일 초과" if b.get("overdue") else ""),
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
                add_candidate(
                    key=f"gate:{pid}:{p.pending_human_gate.get('kind', '')}",
                    sugg_type="gate_approval",
                    title=f"'{p.project_name}' 승인 대기 검토",
                    reason="기술 검토 완료 또는 에스컬레이션으로 팀장 확인을 기다리고 있습니다.",
                    cta_label="과제 열기",
                    action_kind="open_project",
                    base_score=95.0 if is_lead else 60.0,
                    payload={"project_id": pid},
                    pid=pid,
                    badge="승인 대기",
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

        # 점수순 정렬 및 개인화 힌트 부착
        candidates.sort(key=lambda x: -x["score"])
        hint = profiles.guidance_hint_for(em) if (profiles is not None and em) else ""
        top = candidates[: max(1, min(limit, 8))]
        if hint:
            for item in top:
                item["profile_hint"] = hint
        return top
