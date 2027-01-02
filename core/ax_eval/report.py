"""결과표 (통합설계안 v1.2 30.2 평가표, 통합개발기준 2.9 기록 방식).

- 비율보다 건수(분자 / 분모)를 먼저 보인다. 소수 사례 결과는 건수로 공개한다.
- 중요한 문제 발견 옆에 잘못된 경고 수를 나란히 둔다.
- 직접 질문 응답과 선제 개입을 따로 센다.
- 결과당 토큰은 사람이 맞음으로 판정한 결과가 있을 때만 낸다. 없으면 「산출 불가」.
- 단계 사이에서 바뀐 조건을 적어, 어떤 요소가 차이를 만들었는지 나눠 본다.
- 점수와 수락률은 인사평가에 쓰지 않는다.
"""
from __future__ import annotations

from typing import Any

from .. import ai_observe
from .judge import GUARD_LABEL, METRICS
from .runner import STAGES

NOTE_HR = "이 표의 점수와 수락률은 인사평가에 쓰지 않는다(v1.2 30.2)."


def _stage_rows(result: dict[str, Any], stage: str) -> list[dict[str, Any]]:
    return [r for r in result["runs"] if r["stage"] == stage]


def summarize(result: dict[str, Any]) -> dict[str, Any]:
    stages = result["config"]["stages"]
    out: dict[str, Any] = {"config": result["config"], "stages": {}, "changes": [], "not_run": result.get("not_run", [])}
    for st in stages:
        rows = _stage_rows(result, st)
        judged = [r for r in rows if r["auto"] != "unsupported"]
        m: dict[str, dict[str, int]] = {k: {"pass": 0, "total": 0} for k in METRICS}
        for r in judged:
            for k, ok in r["metrics"].items():
                if k in m:
                    m[k]["total"] += 1
                    m[k]["pass"] += int(ok)
        kinds = {k: {"pass": sum(1 for r in judged if r["kind"] == k and r["auto"] == "pass"),
                     "total": sum(1 for r in judged if r["kind"] == k)} for k in ("direct", "proactive")}
        scenes: dict[str, bool] = {}
        for r in judged:
            scenes[r["scene"]] = scenes.get(r["scene"], True) and r["auto"] == "pass"
        human_total = sum(len(r["human"]) for r in judged)
        per = ai_observe.per_result(rows)
        out["stages"][st] = {
            "metrics": m, "kinds": kinds,
            "conditions": {"pass": sum(1 for r in judged if r["auto"] == "pass"), "total": len(judged)},
            "scenes": {"pass": sum(scenes.values()), "total": len(scenes)},
            "unsupported": len(rows) - len(judged),
            "false_alarms": sum(len(r["false_alarms"]) for r in judged),
            "guard": [f"{r['scene']}/{r['cid']}: {g}" for r in judged for g in r["guard"]],
            "human_items": human_total,
            "tokens": {"model_calls": sum(r["tokens"]["model_calls"] for r in rows),
                       "total": sum(r["tokens"]["total"] for r in rows),
                       "estimated": sum(r["tokens"]["estimated"] for r in rows),
                       "unavailable_calls": sum(r["tokens"]["unavailable_calls"] for r in rows)},
            "per_result": per,
        }
    for a, b in zip(stages, stages[1:]):
        before = {(r["scene"], r["cid"]): r for r in _stage_rows(result, a)}
        for r in _stage_rows(result, b):
            p = before.get((r["scene"], r["cid"]))
            if not p or p["auto"] == r["auto"]:
                continue
            flipped = sorted(k for k in set(p["metrics"]) | set(r["metrics"]) if p["metrics"].get(k) != r["metrics"].get(k))
            out["changes"].append({"from": a, "to": b, "scene": r["scene"], "cid": r["cid"], "was": p["auto"], "now": r["auto"],
                                   "metrics": flipped})
    return out


def _cell(d: dict[str, int]) -> str:
    return f"{d['pass']}/{d['total']}" if d["total"] else "해당 없음"


def to_markdown(summary: dict[str, Any]) -> str:
    cfg = summary["config"]
    labels = dict(STAGES)
    stages = cfg["stages"]
    head = "| 항목 | " + " | ".join(labels[s] for s in stages) + " |"
    sep = "|---|" + "---|" * len(stages)
    S = summary["stages"]
    lines = [
        "# AX 평가 세트 결과", "",
        f"장면 묶음 {cfg['set_version']}({cfg['scenes_hash']}) · 고정 자료 {cfg['fixture']}({cfg['fixture_hash']}) · "
        f"피험자 {cfg['subject']} · 모델 {cfg['model']} · 유료 {'예' if cfg['paid'] else '아니오'}",
        f"추천 정책 고정: 교환 {cfg['policy']['swap']} · 탐색 {cfg['policy']['explore']} · 시드 {cfg['policy']['seed']}"
        + (f" · 경고: {cfg['policy']['warning']}" if cfg["policy"].get("warning") else ""), "",
        NOTE_HR, "",
        "## 30.2 평가표(자동 판정, 통과 / 대상 조건 수)", "", head, sep,
    ]
    for k, lab in METRICS.items():
        lines.append(f"| {lab} | " + " | ".join(_cell(S[s]["metrics"][k]) for s in stages) + " |")
    lines += [
        "| 잘못된 경고(심지 않은 지적) | " + " | ".join(str(S[s]["false_alarms"]) for s in stages) + " |",
        f"| {GUARD_LABEL} | " + " | ".join(str(len(S[s]["guard"])) for s in stages) + " |",
        "", "## 묶음별", "", head, sep,
        "| 조건 통과 | " + " | ".join(_cell(S[s]["conditions"]) for s in stages) + " |",
        "| 장면 통과(쌍 모두) | " + " | ".join(_cell(S[s]["scenes"]) for s in stages) + " |",
        "| 직접 질문 응답 | " + " | ".join(_cell(S[s]["kinds"]["direct"]) for s in stages) + " |",
        "| 선제 개입 | " + " | ".join(_cell(S[s]["kinds"]["proactive"]) for s in stages) + " |",
        "| 미지원 | " + " | ".join(str(S[s]["unsupported"]) for s in stages) + " |",
        "| 사람 판정 필요 항목 | " + " | ".join(str(S[s]["human_items"]) for s in stages) + " |",
        "", "## 비용(AI 관측 ADR 069 셈)", "", head, sep,
        "| 모델 호출 | " + " | ".join(str(S[s]["tokens"]["model_calls"]) for s in stages) + " |",
        "| 관측 토큰(추정 포함) | " + " | ".join(str(S[s]["tokens"]["total"]) for s in stages) + " |",
        "| 사람이 맞음으로 판정한 결과 | " + " | ".join(str(S[s]["per_result"]["passed"]) for s in stages) + " |",
        "| 결과당 토큰 | " + " | ".join(str(S[s]["per_result"]["per_result"] or "산출 불가") for s in stages) + " |",
        "", "결과당 토큰 = 판정한 실행의 실패 · 재시도 · 보정을 포함한 토큰 합 ÷ 사람이 유효하다고 판정한 결과 수(v1.2 17.2). 자동 판정 통과는 분모에 넣지 않는다.",
    ]
    if summary["changes"]:
        lines += ["", "## 단계 사이에서 바뀐 조건", "", "| 단계 | 장면 | 이전 → 이후 | 바뀐 항목 |", "|---|---|---|---|"]
        for c in summary["changes"]:
            ms = ", ".join(METRICS.get(m, GUARD_LABEL) for m in c["metrics"]) or "-"
            lines.append(f"| {labels[c['from']]} → {labels[c['to']]} | {c['scene']}/{c['cid']} | {c['was']} → {c['now']} | {ms} |")
    guards = [(s, g) for s in stages for g in S[s]["guard"]]
    if guards:
        lines += ["", "## 중지 징후", ""] + [f"- {labels[s]}: {g}" for s, g in guards]
    if summary.get("not_run"):
        lines += ["", "## 미실시", ""] + [f"- {n['label']}: {n['reason']}" for n in summary["not_run"]]
    return "\n".join(lines) + "\n"
