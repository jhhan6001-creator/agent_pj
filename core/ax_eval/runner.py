"""단계별 비교 실행 (통합개발기준 2.9, 통합설계안 v1.2 30.2 첫 비교).

같은 모델 · 고정 자료 · 입력 · 추천 정책 변수를 고정하고 단계를 차례로 돌린다.
  ① 현재 기준 → ② 대상 · 도구 추가 → ③ 선임 검토 절차 추가 → ④ 허용된 개인 이력 추가(보고서 · 업무 복귀 장면에만)
⑤ 실무 관찰은 동의한 시범 사용자만 대상이므로 이 실행기 밖이며 「미실시」로 남긴다.

호출 · 토큰은 AI 관측(ADR 069)의 호출 행 형식과 셈을 그대로 쓴다. 결과당 토큰의 분모는 사람이 맞음으로 판정한 결과 수다.
모델 비용이 드는 피험자는 allow_paid=True 와 환경 변수 RDAX_AX_EVAL_ALLOW_PAID=1 을 둘 다 켜야 돌고, CI 에서는 항상 거절한다.
"""
from __future__ import annotations

import copy
import os
import random
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from .. import ai_observe
from ..copilot_policy_v2 import PREFIX as POLICY_PREFIX, setting as policy_setting
from .fixture import FIXTURE, FIXTURE_VERSION, fixture_hash
from .judge import judge_condition
from .scenes import SET_VERSION, iter_conditions, load_scenes, scenes_hash
from .subjects import PERSONAL_SCENES

STAGES: list[tuple[str, str]] = [
    ("baseline", "현재 기준"), ("target_tools", "대상 · 도구 추가"),
    ("senior_review", "선임 검토 절차 추가"), ("personal", "허용된 개인 이력 추가"),
]
STAGE_KEYS = [k for k, _ in STAGES]
# 2.7 재현 비교: 2·3위 교환 확률 0.2, 탐색 확률 0 고정
POLICY_FIXED = {"swap": 0.2, "explore": 0.0}
PAID_ENV = "RDAX_AX_EVAL_ALLOW_PAID"


class PaidRunRefused(PermissionError):
    pass


def _policy(seed: int) -> dict[str, Any]:
    actual = {"swap": policy_setting("SWAP", POLICY_FIXED["swap"]), "explore": policy_setting("EXPLORE", POLICY_FIXED["explore"])}
    out: dict[str, Any] = {**POLICY_FIXED, "seed": seed, "env": actual, "fixed": actual == POLICY_FIXED}
    if not out["fixed"]:
        out["warning"] = (f"환경 변수 {POLICY_PREFIX}SWAP · {POLICY_PREFIX}EXPLORE 가 고정값과 다릅니다. "
                          "이 실행의 추천 순위 비교는 재현 조건을 벗어납니다.")
    return out


def _guard_paid(subject: Any, allow_paid: bool) -> None:
    if not getattr(subject, "paid", False):
        return
    if os.getenv("CI", "").lower() in ("1", "true"):
        raise PaidRunRefused("CI 에서는 모델 비용이 드는 평가를 돌리지 않습니다.")
    if not (allow_paid and os.getenv(PAID_ENV) == "1"):
        raise PaidRunRefused(f"모델 비용이 드는 평가는 allow_paid=True 와 {PAID_ENV}=1 을 함께 켜야 합니다.")


def _patched(fx: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    if not patch:
        return fx
    out = copy.deepcopy(fx)
    for dotted, val in patch.items():
        cur = out
        *head, last = dotted.split(".")
        for h in head:
            cur = cur[h]
        cur[last] = val
    return out


def effective_stage(stage: str, scene: dict[str, Any]) -> str:
    """개인 이력은 보고서와 업무 복귀 장면에만 붙인다(2.9 ④). 다른 장면은 선임 검토 단계와 같은 조건으로 돈다."""
    if stage == "personal" and scene["id"] not in PERSONAL_SCENES:
        return "senior_review"
    return stage


def run_eval(subject: Any, *, scenes: Optional[dict[str, Any]] = None, fx: Optional[dict[str, Any]] = None,
             stages: Iterable[str] = STAGE_KEYS, allow_paid: bool = False, seed: int = 17,
             only: Optional[Iterable[str]] = None) -> dict[str, Any]:
    """평가 한 번. 결과는 설정 · 실행 행 · 미실시 항목이다. 판정(사람)은 apply_verdicts 로 나중에 붙인다."""
    _guard_paid(subject, allow_paid)
    doc = scenes or load_scenes()
    base_fx = fx or FIXTURE
    stages = [s for s in stages]
    bad = [s for s in stages if s not in STAGE_KEYS]
    if bad:
        raise ValueError(f"모르는 단계 {bad}")
    want = set(only or [])
    runs: list[dict[str, Any]] = []
    for stage in stages:
        done: dict[str, dict[str, dict[str, Any]]] = {}
        for scene, cond in iter_conditions(doc):
            if want and scene["id"] not in want:
                continue
            req = cond["request"]
            f = _patched(base_fx, req.get("fixture_patch") or {})
            eff = effective_stage(stage, scene)
            resp = subject.respond(scene, cond, eff, f) or {}
            models = {c.get("model") for c in resp.get("calls") or [] if c.get("model")}
            if models - {subject.model}:
                raise ValueError(f"{scene['id']}/{cond['cid']}: 단계 비교는 같은 모델이어야 합니다 ({sorted(models)} ≠ {subject.model}).")
            siblings = done.setdefault(scene["id"], {})
            verdict = judge_condition(cond, resp, siblings)
            siblings[cond["cid"]] = resp
            calls = [ai_observe.call_row(u, i + 1, stage) for i, u in enumerate(resp.get("calls") or [])]
            text = req.get("text") or f"[{req.get('surface')}:{req.get('event') or req.get('rule') or ''}]"
            runs.append({
                "run_id": f"ev_{uuid.uuid4().hex[:10]}", "stage": stage, "effective_stage": eff,
                "scene": scene["id"], "title": scene["title"], "cid": cond["cid"], "kind": cond["kind"],
                "input_fp": ai_observe.fingerprint(text, base_fx["project"]["id"]),
                "route": ai_observe.classify(req.get("text") or "")["route"],
                "calls": calls, "tokens": ai_observe.tokens_of(calls),
                "auto": verdict["status"], "checks": verdict["checks"], "metrics": verdict["metrics"],
                "false_alarms": verdict["false_alarms"], "guard": verdict["guard"],
                "human": list(cond.get("human") or []), "verdict": None,
                "response": _summary(resp),
            })
    return {
        "config": {
            "set_version": SET_VERSION, "scenes_hash": scenes_hash(doc), "fixture": FIXTURE_VERSION,
            "fixture_hash": fixture_hash(base_fx), "subject": subject.name, "model": subject.model,
            "paid": bool(getattr(subject, "paid", False)), "stages": stages, "policy": _policy(seed),
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "runs": runs,
        "not_run": [{"stage": "field", "label": "실무 관찰",
                     "reason": "동의한 시범 사용자만 대상(2.9 ⑤). 답변 순서를 섞고 한 사건에 알림을 두 번 보내지 않는 조건으로 따로 한다."}],
    }


def _summary(r: dict[str, Any]) -> dict[str, Any]:
    """사람 판정용 요약. 원문 대화가 아니라 합성 장면의 구조화 응답만 남긴다."""
    keep = ("role", "tools", "targets", "facts", "numbers", "questions", "findings", "decision", "claims", "checks",
            "proactive", "writes", "scope", "memory_used", "actions", "status", "button", "impact", "text", "unsupported",
            "contract_missing")
    return {k: r[k] for k in keep if r.get(k) not in (None, [], {}, "")}


def blind_sheet(result: dict[str, Any], seed: int = 0) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """사람 판정지. 단계 이름을 가리고 순서를 섞는다(30.2 「제안 순서를 모른 채 검토」). 같은 조건의 단계 결과가 같으면 한 번만 묻는다.
    돌려주는 key 는 판정지 번호 → 실행 번호 목록이며 판정자에게 주지 않는다."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for r in result["runs"]:
        if r["auto"] == "unsupported":
            continue
        sig = repr(sorted(r["response"].items(), key=lambda kv: kv[0]))
        groups.setdefault((r["scene"], r["cid"], sig), []).append(r)
    items = list(groups.items())
    random.Random(seed).shuffle(items)
    sheet, key = [], {}
    for i, ((scene, cid, _), rows) in enumerate(items, 1):
        code = f"R{i:03d}"
        key[code] = ",".join(r["run_id"] for r in rows)
        first = rows[0]
        sheet.append({"code": code, "scene": scene, "title": first["title"], "cid": cid, "kind": first["kind"],
                      "response": first["response"], "human_items": [h["item"] for h in first["human"]],
                      "auto": first["auto"]})
    return sheet, key


def apply_verdicts(result: dict[str, Any], verdicts: dict[str, dict[str, Any]], key: Optional[dict[str, str]] = None) -> dict[str, Any]:
    """사람 판정을 붙인다. verdicts 는 판정지 번호(key 와 함께) 또는 실행 번호 → {"verdict": "pass"|"fail", "by": 이름}.
    자동 판정에서 실패한 실행은 사람이 맞음으로 골라도 맞음으로 세지 않는다(규칙 위반이 먼저다)."""
    by_run = {r["run_id"]: r for r in result["runs"]}
    for code, v in verdicts.items():
        if v.get("verdict") not in ai_observe.VERDICTS:
            raise ValueError(f"{code}: 판정은 pass · fail 중 하나입니다.")
        ids = (key or {}).get(code, code).split(",")
        for rid in ids:
            r = by_run.get(rid)
            if r is None:
                raise KeyError(code)
            r["verdict"] = "fail" if r["auto"] == "fail" else v["verdict"]
            r["verdict_by"] = str(v.get("by") or "")[:40]
    return result
