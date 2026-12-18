"""Platform 4.5.0 · 개인별 개입 시점과 유용성 추정.

사용자가 직접 남긴 상시 지시(📌 내 관심·지시사항) 중 시점에 관한 문장만 개인 선호로 읽는다.
업무 문장(과제 대화 · 메일)이나 다른 사람의 지시는 선호가 되지 않는다.

- 시점 선호: 'immediate'(회의 직후 · 미리 준비) · 'morning_batch'(급하지 않으면 오전에 모아 보기)
- 적용 순서: 실제 기한 > 명시한 선호 > 기본 정책. 기한이 다음 오전 데스크보다 먼저 오면 선호를 넘어선다.
- 유용성: 개인 전체 → 목적 → 목적·상대 유형 순의 계층적 베이지안 평활(사전 0.6, 가상 관측 5건, 반감기 45일).
  '나중에' · 무응답 · 실행 오류 · PC 오프라인은 유용성 표본이 아니다.

규칙 경로만 쓰므로 모델 호출이 없다.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from . import action_policy as ap

KST = ap.KST
FLAG_ENV = "RDAX_COPILOT_PERSONAL"

MORNING_START_H = 7          # 오전 데스크로 보는 시간대 [07:00, 12:00)
MORNING_END_H = 12
MORNING_SLOT_H = 9           # 미룬 제안을 다시 보이는 시각
MIN_PREP_H = 3.0             # 오전 데스크 이후 준비에 필요한 최소 시간
IMMEDIATE_LEAD_H = 72.0      # '미리 준비' 선호가 있으면 승인된 보고 초안 준비를 3일 전부터 허용

PRIOR_MEAN = 0.6
PRIOR_WEIGHT = 5.0
HALF_LIFE_DAYS = 45.0
SUCCESS = frozenset({"executed"})
FAILURE = frozenset({"not_needed", "dismissed"})

_MORNING = re.compile(r"(오전|아침)(?:에|으로|중에)?\s*(?:모아|몰아|한꺼번에|일괄|묶어)")
_IMMEDIATE = re.compile(r"(직후|바로|즉시|미리|곧바로)\s*(?:에\s*)?(?:준비|정리|알려|챙겨|만들어|보여)")
_CP = re.compile(r"([A-Z][A-Za-z0-9]{0,15})사(?=$|[와과에가는의를도은이,\s·'’\"])")
_REPORT = re.compile(r"(보고|정리|공유|메일|답변|안내)")
_COLLAB = re.compile(r"(협조|요청|협업)")
_PROCURE = re.compile(r"(구매|발주|샘플|조달|재고)")
_HWFW = re.compile(r"(핀맵|펌웨어|회로|인터페이스)")

REPORT_PURPOSES = frozenset({"progress", "report", "request"})


def enabled() -> bool:
    return (os.environ.get(FLAG_ENV) or "on").strip().lower() != "off"


@dataclass(frozen=True)
class TimingPref:
    id: str
    kind: str                              # immediate · morning_batch
    text: str
    purposes: Optional[frozenset[str]]     # None = 모든 목적
    counterparty: str = ""                 # "" = 모든 상대
    project_id: str = ""                   # "" = 모든 과제


def classify(text: str) -> Optional[str]:
    t = " ".join(str(text or "").split())
    if _MORNING.search(t):
        return "morning_batch"
    if _IMMEDIATE.search(t):
        return "immediate"
    return None


def _scope_purposes(text: str) -> Optional[frozenset[str]]:
    out: set[str] = set()
    if _REPORT.search(text):
        out |= REPORT_PURPOSES
    if _COLLAB.search(text):
        out.add("dep_collab")
    if _PROCURE.search(text):
        out.add("dep_procure")
    if _HWFW.search(text):
        out.add("dep_hwfw")
    return frozenset(out) or None


def prefs_from_directives(directives: Iterable[dict[str, Any]]) -> list[TimingPref]:
    """켜 둔 상시 지시 → 시점 선호. 꺼 둔(일시정지) · 지운 지시는 들어오지 않는다."""
    out = []
    for d in directives or ():
        if not d.get("active", True):
            continue
        text = str(d.get("raw_text") or "")
        kind = classify(text)
        if not kind:
            continue
        m = _CP.search(text)
        out.append(TimingPref(id=str(d.get("id") or ""), kind=kind, text=text[:80], purposes=_scope_purposes(text),
                              counterparty=(m.group(1) + "사") if m else "",
                              project_id=str(d.get("scope_project_id") or "")))
    return out


def matching(prefs: Iterable[TimingPref], *, project_id: str, purpose: str, counterparty: str) -> list[TimingPref]:
    """범위가 맞는 선호 중 가장 좁은 것만 쓴다. 좁음 = 과제 지정(4) + 상대 지정(2) + 목적 지정(1)."""
    hit = [p for p in prefs
           if (not p.project_id or p.project_id == project_id)
           and (p.purposes is None or purpose in p.purposes)
           and (not p.counterparty or p.counterparty == (counterparty or ""))]
    if not hit:
        return []
    top = max(_specificity(p) for p in hit)
    return [p for p in hit if _specificity(p) == top]


def _specificity(p: TimingPref) -> int:
    return (4 if p.project_id else 0) + (2 if p.counterparty else 0) + (1 if p.purposes is not None else 0)


def in_morning(now: datetime) -> bool:
    n = now.astimezone(KST)
    return n.weekday() < 5 and MORNING_START_H <= n.hour < MORNING_END_H


def next_morning(now: datetime) -> datetime:
    """다음 오전 데스크 시각 (평일 09:00). 공휴일은 반영하지 않는다."""
    n = now.astimezone(KST)
    d = n.replace(hour=MORNING_SLOT_H, minute=0, second=0, microsecond=0)
    if n.hour >= MORNING_START_H or d <= n:
        d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def lead_window_for(prefs: Iterable[TimingPref], *, project_id: str, purpose: str, counterparty: str) -> float:
    hit = matching(prefs, project_id=project_id, purpose=purpose, counterparty=counterparty)
    return IMMEDIATE_LEAD_H if any(p.kind == "immediate" for p in hit) else ap.LEAD_WINDOW_H


def _note(p: TimingPref, effect: str) -> dict[str, Any]:
    return {"id": p.id, "kind": p.kind, "text": p.text, "effect": effect}


def apply_timing(d: ap.Decision, prefs: Iterable[TimingPref], now: datetime, *, counterparty: str = "",
                 due_changed: bool = False) -> ap.Decision:
    """결정에 개인 시점 선호를 반영한다. 제안(suggest)만 미룰 수 있고, 질문 · 대기 · 금지 행동은 바꾸지 않는다."""
    if d.mode != "suggest" or not d.project_id:
        return d
    hit = matching(prefs, project_id=d.project_id, purpose=d.purpose, counterparty=counterparty)
    if not hit:
        return d
    applied: list[dict[str, Any]] = []
    morning = next((p for p in hit if p.kind == "morning_batch"), None)
    immediate = next((p for p in hit if p.kind == "immediate"), None)
    if immediate is not None:
        applied.append(_note(immediate, "applied"))
    if morning is not None and immediate is None and not in_morning(now):
        slot = next_morning(now)
        hl = ap.hours_left(d.due_at, now)
        until_slot = (slot - now.astimezone(KST)).total_seconds() / 3600.0
        # 실제 기한이 다음 오전 데스크 + 준비 시간보다 먼저면 선호를 넘어선다 (기한 변경 여부와 무관하게 시간으로만 판단)
        urgent = hl is not None and hl < until_slot + MIN_PREP_H
        if urgent:
            applied.append(_note(morning, "overridden_by_deadline"))
            pv = dict(d.preview)
            pv["timing"] = ("상대와 다시 정한 기한이 오전 모음 선호보다 우선합니다." if due_changed
                            else "실제 기한이 오전 모음 선호보다 우선합니다.")
            return replace(d, preview=pv, personal={**d.personal, "applied": applied},
                           forbid=d.forbid + [x for x in ("defer_to_next_day",) if x not in d.forbid])
        applied.append(_note(morning, "queued_morning"))
        return replace(
            d, mode="wait", action="queue_morning", reason_code="queue_morning",
            why_now="급하지 않아 다음 오전 브리핑에 넣습니다.",
            preview={"queued_until": slot.isoformat(), "queued_action": d.action,
                     "note": "화면 알림은 생략하고 오전에 기한과 선호를 다시 확인합니다."},
            forbid=d.forbid + [x for x in ("immediate_popup", "cancel_task") if x not in d.forbid],
            next_check=["morning_window", "due_changed", "source_changed"],
            personal={**d.personal, "applied": applied})
    if not applied:
        return d
    return replace(d, personal={**d.personal, "applied": applied})


# ---------------------------------------------------------------- 유용성 (계층적 베이지안 평활)
def _ts(v: str, default: datetime) -> datetime:
    try:
        t = datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return default
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _outcomes(events: Iterable[dict[str, Any]], now: datetime) -> list[tuple[str, str, float, float]]:
    """같은 결정(제안 ID)은 마지막 의미 있는 결과 하나만 센다. (목적, 상대 유형, 성공, 가중치)."""
    last: dict[str, dict[str, Any]] = {}
    for e in events:
        t = str(e.get("event_type") or "")
        if t not in SUCCESS and t not in FAILURE:
            continue
        key = str(e.get("decision_id") or f"{e.get('action_key')}:{e.get('state_version')}")
        last[key] = e
    out = []
    for e in last.values():
        age = max(0.0, (now - _ts(e.get("at"), now)).total_seconds() / 86400.0)
        w = 0.5 ** (age / HALF_LIFE_DAYS)
        out.append((str(e.get("purpose") or ""), str(e.get("audience") or ""),
                    1.0 if e["event_type"] in SUCCESS else 0.0, w))
    return out


def usefulness(events: Iterable[dict[str, Any]], *, purpose: str = "", audience: str = "",
               now: Optional[datetime] = None) -> dict[str, float]:
    """한 사용자의 결과만 받는다 (다른 사용자 표본을 섞지 않는 것은 호출자 책임 · 저장소가 사용자별로 조회).
    표본이 적은 조합은 상위 평균에 가깝게 둔다: 1회 성공으로 취향을 고정하지 않는다."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    obs = _outcomes(events, now)

    def level(prior: float, rows: list[tuple[str, str, float, float]]) -> tuple[float, float]:
        s = sum(r[2] * r[3] for r in rows)
        n = sum(r[3] for r in rows)
        return (prior * PRIOR_WEIGHT + s) / (PRIOR_WEIGHT + n), n

    m_user, n_user = level(PRIOR_MEAN, obs)
    out = {"user": round(m_user, 4), "n_user": round(n_user, 3), "value": round(m_user, 4)}
    if purpose:
        rows = [r for r in obs if r[0] == purpose]
        m_p, n_p = level(m_user, rows)
        out.update(purpose=round(m_p, 4), n_purpose=round(n_p, 3), value=round(m_p, 4))
        if audience:
            rows = [r for r in rows if r[1] == audience]
            m_pa, n_pa = level(m_p, rows)
            out.update(purpose_audience=round(m_pa, 4), n_purpose_audience=round(n_pa, 3), value=round(m_pa, 4))
    return out
