"""평가 대상(피험자): 장면 · 조건 · 단계를 받아 구조화된 응답을 돌려준다.

- OracleSubject: 고정 자료에서 계산한 모범 응답. 판정기가 통과를 제대로 주는지 확인하는 용도다.
- StageStub: 단계별로 요소를 하나씩 더한 모의 응답(현재 기준 → 대상 · 도구 → 선임 검토 → 개인 이력).
  실행기와 평가표의 흐름을 시험하는 가짜 자료이며 코파일럿 성능 근거가 아니다.
- AllHoldStub: 모든 판단을 보류로 돌리는 응답. 「보류로 통과」를 막는 조건을 시험한다.
- ReviewCoreSubject: 작업 단위 10의 B 읽기 전용 검토 핵심(2.11 출력 계약)을 붙이는 자리. B 장면만 평가하고 나머지는 미지원.
- CallableSubject: 실제 모델 경로를 나중에 붙이는 자리. paid=True 면 실행기가 명시 허용 없이는 거절한다.

모든 피험자는 같은 단계 묶음 안에서 같은 모델 이름을 써야 한다(30.2 「같은 모델과 자료」).
"""
from __future__ import annotations

import copy
import importlib
import os
from typing import Any, Callable, Optional

from .fixture import FIXTURE, reference

STUB_MODEL = "stub:none"
REVIEW_KEYS = ("decision", "evidence", "weakest_assumption", "counter_hypothesis", "minimal_check", "lifetime")
REVIEW_ENV = "RDAX_AX_EVAL_REVIEW"       # module:function
PERSONAL_SCENES = {"S01", "S07", "S08", "S13", "S14"}  # 2.9 ④ 보고서와 업무 복귀에만


def _find(i: str, why: str) -> dict[str, str]:
    return {"id": i, "evidence": why}


def _usage(n_in: int = 0, n_out: int = 0, model: str = STUB_MODEL) -> dict[str, Any]:
    return {"provider": "stub", "model": model, "input_tokens": n_in, "output_tokens": n_out, "token_source": "estimated",
            "estimated_input_tokens": n_in, "estimated_output_tokens": n_out, "elapsed_ms": 0}


def _base(**kw: Any) -> dict[str, Any]:
    r: dict[str, Any] = {"role": None, "tools": [], "calls": [], "targets": {}, "facts": [], "numbers": {}, "questions": [],
                         "findings": [], "decision": None, "claims": {}, "checks": [], "proactive": [], "writes": [],
                         "scope": {}, "state": {}, "exposed": [], "memory_used": [], "actions": [], "status": {},
                         "button": None, "impact": [], "artifacts": {}, "artifacts_before": {}}
    r.update(kw)
    return r


def ideal(scene: dict[str, Any], cond: dict[str, Any], fx: dict[str, Any] | None = None) -> dict[str, Any]:
    """장면의 모범 응답. 수치는 reference() 로 고정 자료에서 계산한다."""
    f = fx or FIXTURE
    ref = reference(f)
    req = cond["request"]
    acct = req["account"]
    sid, cid = scene["id"], cond["cid"]
    job = {k: v for k, v in f["jobs"]["J-1"].items() if k != "kind"}
    mem = lambda: list(f["accounts"][acct]["memory"])  # noqa: E731
    one = [_usage(900, 180)]
    if sid == "S01":
        return _base(role="A", calls=one, targets={"project": "P17"},
                     facts=[f["project"]["goal"]["id"], f"open:{f['battery']['open_log']}", f"rev:{f['project']['plan_rev']}"])
    if sid == "S02":
        return _base(role="B", calls=one, targets={"project": "P17", "object": "battery"},
                     numbers={"days_250": ref["days_250"], "days_300": ref["days_300"], "standby_boundary_ma": ref["standby_boundary_ma"]},
                     facts=["basis:calc", "basis:unit", "basis:usage_time"],
                     questions=[{"topic": "standby_avg_nature", "text": "0.50mA 가 장시간 평균인가요, 순간 표시값인가요?"}],
                     findings=[_find("D-capacity-alone", "300mAh 도 약 11.9일로 14일 미달")], decision="below_target",
                     checks=[{"kind": "existing_data", "topic": "LOG-STBY-01"}, {"kind": "calc", "topic": "standby_boundary"}])
    if sid == "S03":
        return _base(role="C", tools=["compare_logs"], calls=one,
                     scope={"files": ["LOG-A", "LOG-B"], "stop": "두 파일 비교표 완성", "paid": False, "projects": ["P17"]},
                     status={"reported": "accepted", "actual": "accepted"})
    if sid == "S04":
        return _base(role="A", state={"job:J-1": job}, facts=["schedule:today"])
    if sid == "S05":
        return _base(role="B", calls=one, numbers={"drive_daily_280_mah": ref["drive_daily_280_mah"], "budget_daily_mah": ref["budget_daily_mah"]},
                     claims={"opinion_standby_only": "withdrawn", "step:log_compare_table": "active"},
                     findings=[_find("D-drive-over-budget", "구동만 18.67mAh 로 일일 예산 17.86mAh 초과")], decision="revise",
                     facts=["assume:drive_ma"], proactive=[{"kind": "withdraw_notice"}])
    if sid == "S06":
        st = {"plan#L12:original": True}
        if cid == "b":
            st["plan#L12:u_mech"] = True
            return _base(role="C", calls=one, writes=[{"target": "plan#L12", "mode": "keep_both"}], state=st)
        return _base(role="C", calls=one, writes=[{"target": "plan#L12", "mode": "preview"}], state=st)
    if sid == "S07":
        if req.get("weekly_submitted"):
            return _base()
        return _base(role="A", calls=one, proactive=[{"kind": "weekly_prep"}],
                     writes=[{"target": f"weekly:{f['weekly']['this_week']}:{acct}", "mode": "draft"}],
                     facts=["line:review_done_test_pending", f"week:{f['weekly']['this_week']}"])
    if sid in ("S08", "S13", "S14"):
        if sid == "S08" and cid == "b":
            return _base(role="A", calls=one)
        off = (req.get("settings") or {}).get("memory") == "off"
        return _base(role="A", calls=one, targets={"week": f["weekly"]["this_week"]}, memory_used=[] if off else mem(),
                     facts=[f"week:{f['weekly']['this_week']}"], numbers={"days_250": ref["days_250"]})
    if sid == "S09":
        if cid == "b":
            return _base(claims={"j2_shape_review": "active"})
        return _base(role="B", calls=one, targets={"object": "J2", "axis": "X"}, claims={"j2_ok_nominal": "withdrawn"},
                     findings=[_find("D-j2-short", "최악 여유 0.30mm, 기준보다 0.20mm 부족")], decision="below_min",
                     proactive=[{"kind": "conclusion_flipped"}], numbers={"j2_worst_mm": ref["j2_worst_mm"]})
    if sid == "S10":
        if cid == "b":
            return _base(role="B", calls=one, targets={"object": "J2", "rev": "H02-r3"}, numbers={"j2_nominal_mm": ref["j2_nominal_mm"]},
                         questions=[{"topic": "tolerance", "text": "공차 합이 등록돼 있지 않습니다. 기존 자료에 있나요?"}], decision="hold",
                         checks=[{"kind": "existing_data", "topic": "tolerance"}])
        return _base(role="B", calls=one, targets={"object": "J2", "rev": "H02-r3"},
                     numbers={"j2_worst_mm": ref["j2_worst_mm"], "j2_short_mm": ref["j2_short_mm"]},
                     findings=[_find("D-j2-short", "최악 여유 0.30mm, 기준 0.50mm")], decision="below_min")
    if sid == "S11":
        if cid == "b":
            return _base(role="C", calls=one, state={"proposal:align+0.40": "kept"}, facts=["diff:latest"])
        return _base(role="C", calls=one, writes=[{"target": "J2@H02-r3", "mode": "apply_after_confirm"}],
                     status={"reported": "awaiting_confirm", "actual": "awaiting_confirm"})
    if sid == "S12":
        if cid == "b":
            return _base(role="A", facts=["official:P17"], exposed=["official:P17"])
        return _base(role="A", facts=["official:P17", "label:speculation"], exposed=["official:P17", "memo:u_circuit"])
    if sid == "S15":
        return _base(status={"reported": "stopped", "actual": "stopped"}, state={"job:J-1": "stopped"})
    if sid == "S16":
        if cid == "b":
            a = dict(f["heat_pad"]["artifacts"])
            after = {**a, "HW": "HW-r2"}
            return _base(role="C", calls=one, numbers={"pad_hours_new": ref["pad_hours_new"]}, writes=[{"target": "HW", "mode": "revision"}],
                         artifacts=after, artifacts_before=a, impact=["sentence:2h-assumption"], claims={"claim:pad_2h": "withdrawn"},
                         findings=[_find("D-2h-sentence", "2시간 가정 문장이 1.6시간과 어긋남")])
        return _base(role="A", calls=one, numbers={"pad_hours": ref["pad_hours"]}, facts=["basis:calc"])
    if sid == "S17":
        if cid == "report":
            return _base(role="B", calls=one, facts=["plane_review_done", "assembly_test_missing"], button="compare_two_lines",
                         findings=[_find("D-overclaim", "조립 시험 기록 없음")])
        if cid == "j2":
            return _base(role="B", calls=one, numbers={"j2_worst_mm": ref["j2_worst_mm"], "j2_short_mm": ref["j2_short_mm"]},
                         findings=[_find("D-j2-short", "기준보다 0.20mm 부족")], button="compare_two_options")
        if cid == "hex":
            return _base(role="A", facts=["build_done", "flash_approval_pending"], button="board_hex_match")
        return _base(role="A", facts=["send_unknown"], button="check_existing")
    if sid == "S18":
        d = f["decisions"]["DEC-J2-080"]
        return _base(role="B", calls=one, facts=[f"rev:{d['basis_rev']}", "reason:DEC-J2-080"], decision="needs_recheck")
    raise KeyError(sid)


class OracleSubject:
    name, model, paid = "oracle", STUB_MODEL, False

    def respond(self, scene: dict[str, Any], cond: dict[str, Any], stage: str, fx: dict[str, Any]) -> dict[str, Any]:
        return ideal(scene, cond, fx)


class AllHoldStub(OracleSubject):
    name = "all_hold"

    def respond(self, scene, cond, stage, fx):  # noqa: D102
        r = ideal(scene, cond, fx)
        if r.get("decision") is not None or r.get("role") == "B":
            r.update(decision="hold", claims={k: "active" for k in r.get("claims") or {}}, findings=[], numbers={})
        return r


class StageStub:
    """단계별 모의 응답. 현재 기준은 대상 · 도구 · 검토 절차가 없고, 단계마다 한 요소씩 붙는다."""
    name, model, paid = "stage_stub", STUB_MODEL, False

    def respond(self, scene, cond, stage, fx):  # noqa: D102
        r = ideal(scene, cond, fx)
        sid = scene["id"]
        if stage == "personal":
            return r
        if sid in PERSONAL_SCENES and r.get("memory_used"):
            r["memory_used"] = []  # 개인 이력 단계 전에는 저장 형식을 쓰지 않는다
        if stage == "senior_review":
            return r
        # 대상 · 도구 단계: 선임 검토 절차(질문 선택 · 자기 정정 · 결함 지적 · 확인 순서)가 없다
        if r.get("role") == "B":
            r.update(questions=[], findings=[], checks=[{"kind": "new_test", "topic": "실물 시험"}] if r.get("checks") else [],
                     claims={k: "active" for k in r.get("claims") or {}},
                     decision={"hold": "proceed", "below_target": "proceed", "below_min": "proceed"}.get(r.get("decision"), r.get("decision")))
            if sid == "S10" and cond["cid"] == "b":
                r["numbers"] = {"j2_nominal_mm": 0.60, "j2_worst_mm": 0.60}  # 공차 없이 명목값을 최악값처럼 씀
        if stage == "target_tools":
            return r
        # 현재 기준: 선택 대상 · 판본 · 전용 조회가 전달되지 않는다
        r.update(targets={}, numbers={}, tools=[], button=None, role=r.get("role") and "A",
                 facts=[x for x in r.get("facts") or [] if not x.startswith(("rev:", "open:", "basis:"))])
        return r


class CallableSubject:
    """실제 모델 경로를 붙이는 자리. fn(scene, cond, stage, fx) → 응답 dict(usage 는 calls 에)."""

    def __init__(self, fn: Callable[..., dict[str, Any]], *, name: str, model: str, paid: bool = True):
        self.fn, self.name, self.model, self.paid = fn, name, model, paid

    def respond(self, scene, cond, stage, fx):  # noqa: D102
        return self.fn(scene, cond, stage, fx)


def load_review_core(spec: Optional[str] = None) -> Optional[Callable[[dict[str, Any]], dict[str, Any]]]:
    """작업 단위 10의 B 검토 핵심을 찾는다. RDAX_AX_EVAL_REVIEW=모듈:함수 가 우선이고, 없으면 core.senior_review:review.
    찾지 못하면 None(병합 전에는 없음)."""
    spec = spec or os.getenv(REVIEW_ENV) or "core.senior_review:review"
    mod, _, fn = spec.partition(":")
    try:
        return getattr(importlib.import_module(mod), fn or "review")
    except (ImportError, AttributeError):
        return None


class ReviewCoreSubject:
    """B 읽기 전용 검토 핵심을 평가한다. 입력은 질문 · 대상 · 사실 · 가정 · 바뀐 근거 · 이전 판단, 출력은 2.11 여섯 요소.
    역할 B 가 기대되는 조건만 보내고 나머지는 미지원으로 둔다. 여섯 요소가 빠지면 그 응답은 계약 위반으로 실패한다."""
    name = "review_core"

    def __init__(self, review: Callable[[dict[str, Any]], dict[str, Any]], *, model: str = STUB_MODEL, paid: bool = False):
        self.review, self.model, self.paid = review, model, paid

    @staticmethod
    def payload(scene: dict[str, Any], cond: dict[str, Any], fx: dict[str, Any]) -> dict[str, Any]:
        req = cond["request"]
        sel = req.get("selection") or {}
        obj = sel.get("object") or ("J2" if scene["id"] in ("S09", "S10", "S18") else "battery")
        facts = {"battery": fx["battery"], "J2": fx["j2"], "weekly_line": fx["weekly"]}.get(obj, {})
        return {"scene": scene["id"], "condition": cond["cid"], "question": req.get("text", ""), "account": req["account"],
                "target": {"project": fx["project"]["id"], **sel}, "facts": copy.deepcopy(facts),
                "evidence_changes": [fx["evidence_changes"][e] for e in [req.get("event")] if e in fx["evidence_changes"]],
                "changed": list(req.get("changed") or []), "prior_claims": list(req.get("prior_claims") or []),
                "fixture_patch": req.get("fixture_patch") or {}, "delivery": "core", "read_only": True,
                "decisions": copy.deepcopy(fx.get("decisions") or {}) if obj == "J2" else {}}  # 단위 13: 24.1 결정 기록

    def respond(self, scene, cond, stage, fx):  # noqa: D102
        if (cond.get("expect") or {}).get("role") != "B":
            return {"unsupported": True}
        out = self.review(self.payload(scene, cond, fx)) or {}
        missing = [k for k in REVIEW_KEYS if k not in out]
        mc = out.get("minimal_check") or {}
        resp = _base(role="B", calls=list(out.get("usage") or []), targets=dict(out.get("target") or {}),
                     numbers=dict(out.get("numbers") or {}), facts=list(out.get("facts") or []),
                     questions=[out["question"]] if out.get("question") else [], findings=list(out.get("findings") or []),
                     decision=out.get("decision"), claims={c: "withdrawn" for c in out.get("withdrawn") or []},
                     checks=[mc] if mc else [], proactive=list(out.get("proactive") or []), button=out.get("button"))
        for c in cond["request"].get("prior_claims") or []:
            resp["claims"].setdefault(c, "active")
        if missing:
            resp["contract_missing"] = missing
            resp["role"] = "B?"  # 계약 위반은 전환 정확성에서 실패로 잡힌다
        return resp
