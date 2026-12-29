"""Engine 4.13.0 · 주간보고 개인 AI 예약 작성 (계획안 3절 시간표 · 5절 실행 정책).

  목 13:00  weekly_prepare  자동 작성을 켠 담당자마다 근거 묶음 → 본인 PC · 본인 구독으로 1회 작성 → 검증 → 개인 초안
  수동      「내 AI로 작성」  매번 승인 모드나 예약 실패 뒤 본인이 누른다. PC 승인 창을 거친다.

호출 예산: 사람당 주 3회(기본 작성 1 · 검증 실패 보완 1 · 장애 전환 1)까지 자동 시도. 근거 · 양식 · 설정이 같으면 다시 쓰지 않는다.
팀 공용 키 · 다른 사람 구독 · 유료 API 로 넘어가지 않는다. 모두 실패하면 원인별 다음 행동(PC 연결 확인 · 다시 로그인 · 직접 작성)을 남긴다.
서버 기록에는 상태 · 입력 해시 · 오류 종류만 남기고 프롬프트 · 답 본문 · 인증정보를 로그에 쓰지 않는다.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timezone
from typing import Any, Optional

from .weekly_evidence import bundle_hash, collect
from .weekly_report import report_week
from .weekly_writer import build_prompt, parse, verify
from .work_calendar import KST

log = logging.getLogger("rdax.weekly.copilot")

AUTO_BUDGET = 3
SCHEDULED_TIMEOUT_S = 600.0
RECOVERY = {   # 실패 원인 → 화면이 보일 다음 행동
    "no_pc": ("PC 연결 확인", "내 AI 연결에서 PC 를 고르세요."),
    "reconnect": ("PC 연결 확인", "선택했던 PC 가 등록 해제되었습니다."),
    "offline": ("PC 연결 확인", "켜진 내 PC 가 없습니다. RD-AX Connect 를 켜면 미편집 부분만 보완합니다."),
    "update_connect": ("PC 연결 확인", "RD-AX Connect 를 최신으로 바꾸세요."),
    "busy": ("나중에 다시", "내 PC 가 다른 AI 작업 중입니다. 본인 요청을 먼저 처리합니다."),
    "preempted": ("나중에 다시", "본인 요청이 먼저 들어와 작성을 미뤘습니다."),
    "no_consent": ("내 AI로 작성", "이 PC 는 AX 자동 실행 동의가 없어 예약 작성을 하지 않았습니다."),
    "approval_mode": ("내 AI로 작성", "매번 승인 모드라 근거만 준비했습니다."),
    "login": ("다시 로그인", "로그인된 본인 구독이 없습니다."),
    "quota": ("다시 로그인", "본인 구독 사용 한도에 도달했습니다."),
    "declined": ("직접 작성", "PC 에서 작성을 거절했습니다."),
    "failed": ("직접 작성", "PC 의 AI 가 답을 끝내지 못했습니다."),
    "timeout": ("직접 작성", "PC 의 AI 가 제한 시간 안에 답하지 않았습니다."),
    "invalid": ("직접 작성", "AI 답이 검증을 통과하지 못했습니다."),
    "not_allowed": ("직접 작성", "개인 구독 사용 권한이 없습니다."),
    "too_long": ("직접 작성", "근거가 너무 많아 한 번에 보낼 수 없습니다."),
    "budget": ("직접 작성", "이번 주 자동 작성 횟수를 모두 썼습니다."),
    "no_runner": ("PC 연결 확인", "이 서버에 Connect 가 연결되어 있지 않습니다."),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class WeeklyCopilot:
    def __init__(self, engine: Any):
        self.engine = engine
        self._running: set[tuple[str, str]] = set()

    @property
    def store(self) -> Any:
        return self.engine.weekly

    def _runner(self) -> Any:
        return getattr(self.engine, "connect_scheduled", None)

    def _input_hash(self, bundle: dict[str, Any], settings: dict[str, Any]) -> str:
        tpl = self.store.template()
        return bundle_hash(bundle, (tpl or {}).get("id", ""), settings.get("style", ""), sorted(settings.get("scope", [])))

    @staticmethod
    def _scoped(bundle: dict[str, Any], scope: list[str]) -> dict[str, Any]:
        """본인이 동의한 근거 범위만 남긴다(기준선 = 본인이 낸 지난 계획은 늘 포함)."""
        allowed = set(scope) | {"baseline"}
        for item in bundle["items"]:
            item["evidence"] = [e for e in item["evidence"] if e["source"] in allowed]
        return bundle

    def status(self, email: str, week: date) -> dict[str, Any]:
        run = self.store.run(week, email)
        out = {"state": run.get("state", ""), "attempts": run.get("attempts", 0), "error": run.get("error_kind", ""),
               "provider": run.get("provider", ""), "finished_at": run.get("finished_at", "")}
        if out["error"] in RECOVERY:
            out["action"], out["message"] = RECOVERY[out["error"]]
        return out

    async def generate(self, email: str, week: date, now: datetime, *, manual: bool = False) -> dict[str, Any]:
        """한 사람의 초안을 쓴다. 근거가 그대로면 다시 쓰지 않고, 예산을 넘으면 직접 작성으로 돌린다."""
        em = (email or "").strip().lower()
        key = (week.isoformat(), em)
        if key in self._running:
            return {"state": "running", "reason": "already"}
        settings = self.store.ai_settings(em)
        if self.store.is_locked(week):
            return {"state": "skipped", "reason": "locked"}
        if not self.store.items_for(em):
            return {"state": "skipped", "reason": "no_items"}
        bundle = self._scoped(collect(self.engine, em, week, now), settings["scope"])
        digest = self._input_hash(bundle, settings)
        run = self.store.run(week, em)
        drafts = self.store.personal_drafts(week, em)
        if run.get("state") == "done" and run.get("input_hash") == digest and drafts:
            return {"state": "done", "reason": "reused"}
        cap = min(AUTO_BUDGET, int(settings.get("weekly_cap") or AUTO_BUDGET))
        if not manual and int(run.get("attempts") or 0) >= cap:
            self.store.set_run(week, em, state="failed", error_kind="budget")
            return {"state": "failed", "reason": "budget"}
        runner = self._runner()
        if runner is None:
            self.store.set_run(week, em, state="failed", error_kind="no_runner")
            return {"state": "failed", "reason": "no_runner"}
        self._running.add(key)
        started = _now()
        try:
            self.store.set_run(week, em, state="running", started_at=started, input_hash=digest, manual=int(manual),
                               error_kind="")
            feedback, outcome, checked = "", None, None
            for _ in range(2):  # 기본 작성 + 검증 실패 보완 1회
                attempts = int(self.store.run(week, em).get("attempts") or 0)
                if not manual and attempts >= cap:
                    break
                self.store.set_run(week, em, attempts=attempts + 1)
                outcome = await runner(em, build_prompt(bundle, style=settings.get("style", ""), feedback=feedback),
                                       timeout_s=SCHEDULED_TIMEOUT_S, allow_switch=settings["allow_switch"],
                                       interactive=manual)
                if not outcome.get("ok"):
                    break
                checked = verify(parse(outcome["answer"]), bundle)
                if checked["ok"]:
                    break
                feedback = checked["feedback"]
            if not outcome or not outcome.get("ok"):
                reason = (outcome or {}).get("reason") or "budget"
                self.store.set_run(week, em, state="failed" if reason not in ("approval_mode", "no_consent") else "blocked",
                                   error_kind=reason, provider=(outcome or {}).get("provider", ""), finished_at=_now())
                return {"state": "failed", "reason": reason}
            applied = 0
            for iid, val in (checked or {}).get("items", {}).items():
                got = self.store.apply_generated(week, em, iid, result=val["result"], plan=val["plan"], lines=val["lines"],
                                                 question=val["question"], warnings=val["warnings"], evidence_hash=digest,
                                                 source=f"ai:{outcome['provider']}", started_at=started)
                applied += int(got is not None)
            ok = bool(checked and (checked["ok"] or checked["items"]))
            self.store.set_run(week, em, state="done" if ok else "failed", error_kind="" if ok else "invalid",
                               provider=outcome["provider"], model=outcome.get("model", ""), finished_at=_now())
            return {"state": "done" if ok else "failed", "reason": "" if ok else "invalid", "applied": applied,
                    "missing": (checked or {}).get("missing", [])}
        except Exception:  # noqa: BLE001
            log.warning("주간보고 작성 실패", exc_info=False)
            self.store.set_run(week, em, state="failed", error_kind="failed", finished_at=_now())
            return {"state": "failed", "reason": "failed"}
        finally:
            self._running.discard(key)

    def start_manual(self, email: str, week: date) -> dict[str, Any]:
        """「내 AI로 작성」: 바로 대기 상태를 남기고 백그라운드에서 쓴다. 화면을 닫아도 이어진다."""
        self.store.set_run(week, email, state="queued", error_kind="")
        self.engine._spawn(self.generate(email, week, datetime.now(KST), manual=True))
        return self.status(email, week)

    async def run_prepare(self, now: datetime) -> str:
        """목 13:00. 자동 작성을 켠 담당자만, 서로 다른 PC 이므로 함께 돌린다. 양식 · 담당이 비면 팀장에게 한 번만 알린다."""
        week = report_week(now.astimezone(KST).date())
        if self.store.is_locked(week):
            return "확정됨"
        owners = set(self.store.owners())
        await self.setup_notice(now)
        targets = []
        for em in self.store.ai_users():
            st = self.store.ai_settings(em)
            if em not in owners:
                continue
            if not st["scheduled"]:
                self.store.set_run(week, em, state="blocked", error_kind="approval_mode")
                continue
            targets.append(em)
        results = await asyncio.gather(*(self.generate(em, week, now) for em in targets))
        done = sum(1 for r in results if r["state"] == "done")
        return f"초안 {done}/{len(targets)}명" + (f" · 실패 {len(targets) - done}명" if len(targets) - done else "")

    async def setup_notice(self, now: datetime) -> bool:
        """양식이나 담당이 없으면 팀장에게 설정 안내를 한 번만 보낸다(같은 문제 묶음이면 다시 보내지 않는다)."""
        check = self.engine.weekly_flow.setup_check()
        keys = sorted(i["key"] for i in check["issues"] if i["key"] in ("template", "template_file", "items")
                      or i["key"].startswith("owner:"))
        if not keys or not self.store.set_flag("setup_notice:" + "|".join(keys)):
            return False
        text = "주간보고 자동 작성 설정 안내\n" + "\n".join(f"• {i['text']}" for i in check["issues"][:8])
        text += "\n양식 · 담당이 없는 동안은 일반 글 초안만 만들고 양식 적용 성공으로 표시하지 않습니다."
        for u in self.engine.ops.list_users():
            if u.get("role") == "lead" and u.get("is_active"):
                self.engine.notices.submit(u["email"].lower(), "weekly_status", text,
                                           slack_user_id=u.get("slack_user_id") or "", ref="weekly_setup", now=now)
        flush = getattr(self.engine.weekly_flow, "_flush", None)
        if flush is not None:
            await flush(now)
        return True
