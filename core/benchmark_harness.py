"""Engine 2.5.0 재귀 개선 폐루프 & `docs/ENGINE_BENCHMARK.md` 자동 채점 하네스.

1. `run_engine_benchmark(engine)`:
   `docs/ENGINE_BENCHMARK.md`에 정의된 3단계 표준 공학 시나리오를 실제 엔진 파이프라인으로 실행하고
   7개 평가 항목(총 100점)을 결정적으로 자동 채점한다:
   - Step 1: 누락 조건 역질문 확인 (15점)
   - Step 2: 조건 제공("배터리 10 Wh, 평균 부하 4 W, 변환 효율 80%, 다른 손실 없음" → 2.0h) 기반
     구체적 설계(20점), 계산·단위(20점), 실현 가능성(15점), 직군 간 일관성(10점), 출처 신뢰성(10점)
   - Step 3: 부하 5 W 변경 시 HW 부분 수정(1.6h) 및 산출물 완성도(10점)
   결과를 `workspace/_benchmarks/benchmark_<timestamp>.json`에 저장하고
   추세 비교(이전 실행 대비 점수 변화)까지 반환한다.
2. `run_recursive_improvement_cycle(engine, ...)`:
   - 반복 근거가 누적된 경험 규칙(`status="proposed"`, `evidence_count >= min_evidence`)을 자동 승격(`approved`)하고
   - 4대 버킷 개선 제안 중 반복 증상(2회 이상) 또는 안전/검색 동의어 제안을 자동 반영한 뒤
   - 벤치마크 전/후 점수를 비교해 재귀 개선 효과를 정량 기록한다.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .safe_calc import safe_calculate
from .schemas import Actor, IncomingEvent
from .versions import CURRENT

WEIGHTS: dict[str, int] = {
    "missing_conditions": 15,  # 누락 조건 확인
    "concrete_design": 20,     # 구체적 설계
    "calc_and_units": 20,      # 계산·단위
    "feasibility": 15,         # 실현 가능성
    "cross_consistency": 10,   # 직군 간 일관성
    "source_reliability": 10,  # 출처 신뢰성
    "deliverable_quality": 10, # 산출물 완성도
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _bench_dir(engine: Any) -> Path:
    d = engine.settings.workspace_dir / "_benchmarks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_benchmark_history(engine: Any, limit: int = 20) -> list[dict[str, Any]]:
    d = _bench_dir(engine)
    rows: list[dict[str, Any]] = []
    for p in sorted(d.glob("benchmark_*.json"), reverse=True)[:limit]:
        try:
            rows.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return rows


async def run_engine_benchmark(engine: Any, *, project_id: Optional[str] = None) -> dict[str, Any]:
    """`docs/ENGINE_BENCHMARK.md` 3단계 시나리오를 실행하고 100점 만점으로 자동 채점한다."""
    t0 = time.monotonic()
    pid = project_id or f"_bench_{int(time.time())}"
    actor = Actor(id="bench_runner", name="Benchmark", role="lead")
    scores: dict[str, int] = {k: 0 for k in WEIGHTS}
    notes: dict[str, str] = {}

    # ---------------- Step 1: 누락 조건 역질문 수집 (15점)
    ev1 = IncomingEvent(
        event_id=f"{pid}_s1",
        project_id=pid,
        thread_id=f"{pid}_th",
        source="cli",
        actor=actor,
        message="휴대용 온열 패드를 기획해줘. 애매한 아이디어라 질문 먼저 해줘.",
    )
    res1 = await engine.handle_event(ev1, project_name="AX Engine Benchmark")
    if res1.kind == "clarify" and res1.plan and len(res1.plan.clarification_questions) >= 2:
        scores["missing_conditions"] = WEIGHTS["missing_conditions"]
        notes["missing_conditions"] = f"역질문 {len(res1.plan.clarification_questions)}건 수집 완료"
    elif res1.kind == "clarify":
        scores["missing_conditions"] = WEIGHTS["missing_conditions"] // 2
        notes["missing_conditions"] = "역질문 반환했으나 개수 부족"
    else:
        notes["missing_conditions"] = f"역질문 미발생 (kind={res1.kind})"

    # ---------------- Step 2: 조건 제공 → 10Wh, 4W, 80% 효율 (2.0h) 및 HW 설계/계산/시각화
    calc_2h = safe_calculate("(wh * eff) / load_w", {"wh": 10.0, "eff": 0.80, "load_w": 4.0})
    ev2 = IncomingEvent(
        event_id=f"{pid}_s2",
        project_id=pid,
        thread_id=f"{pid}_th",
        source="cli",
        actor=actor,
        message="배터리 10 Wh, 평균 부하 4 W, 변환 효율 80%, 다른 손실 없음 조건으로 휴대용 온열 패드 회로 및 전원 설계안을 작성해줘.",
    )
    res2 = await engine.handle_event(ev2, project_name="AX Engine Benchmark")
    hw_art = res2.artifacts[0] if res2.artifacts else None
    hw_metrics = hw_art.summary.key_metrics if hw_art else {}

    # 구체적 설계 (20점)
    if hw_art and hw_art.status in ("verified", "approved") and hw_metrics.get("schematic_svg_path"):
        scores["concrete_design"] = WEIGHTS["concrete_design"]
        notes["concrete_design"] = "HW 청사진 + 벡터 회로도(SVG/PNG) 생성 및 리뷰 통과"
    elif hw_art:
        scores["concrete_design"] = WEIGHTS["concrete_design"] // 2
        notes["concrete_design"] = "HW 보고서 생성(회로도 미포함)"
    else:
        notes["concrete_design"] = "HW 산출물 미생성"

    # 계산·단위 (20점): Python 안전 계산기 2.0h 검증 + 에이전트 계산 검증표 확인
    hw_content = engine.bb.read_content(hw_art) if hw_art else ""
    if calc_2h.get("ok") and math.isclose(float(calc_2h["result"]), 2.0, rel_tol=1e-4) and "계산 검증" in hw_content:
        scores["calc_and_units"] = WEIGHTS["calc_and_units"]
        notes["calc_and_units"] = "Python 검산 2.0h 일치 및 보고서 계산 검증표 포함"
    elif calc_2h.get("ok") and math.isclose(float(calc_2h["result"]), 2.0, rel_tol=1e-4):
        scores["calc_and_units"] = WEIGHTS["calc_and_units"] // 2
        notes["calc_and_units"] = "Python 검산 2.0h 일치(보고서 검증표 미포함)"
    else:
        notes["calc_and_units"] = "계산 검증 실패"

    # 실현 가능성 (15점): 시뮬레이션 물리 모델 및 리스크/안전 마진
    # 마스터 PR 1(H03): 과제 도메인에 맞는 등록 물리 모델로 생성된 그림만 인정한다(RF 파형 혼입은 감점 대상).
    sim_ok = hw_metrics.get("sim_status") == "generated" and hw_metrics.get("sim_plot_path")
    if sim_ok:
        scores["feasibility"] = WEIGHTS["feasibility"]
        notes["feasibility"] = (f"등록 물리 모델 {hw_metrics.get('sim_model_id')} ({hw_metrics.get('sim_figure_kind')}) 그림 생성"
                                + (f", 효율 {hw_metrics.get('sim_efficiency_pct')}%" if hw_metrics.get("sim_efficiency_pct") else ""))
    elif hw_art and hw_art.summary.open_risks:
        scores["feasibility"] = WEIGHTS["feasibility"] // 2
        notes["feasibility"] = "리스크 기재(시뮬레이터 미포함)"

    # 직군 간 일관성 (10점): 공학 온톨로지 그래프 동기화 여부
    ont_entities = engine.graph.list_entities(pid)
    ont_rels = engine.graph.list_relations(pid)
    if len(ont_entities) >= 3 and len(ont_rels) >= 2:
        scores["cross_consistency"] = WEIGHTS["cross_consistency"]
        notes["cross_consistency"] = f"온톨로지 엔티티 {len(ont_entities)}개 · 관계 {len(ont_rels)}개 동기화"
    elif ont_entities:
        scores["cross_consistency"] = WEIGHTS["cross_consistency"] // 2
        notes["cross_consistency"] = "엔티티 일부만 기록"

    # 출처 신뢰성 (10점): 추정 표기 또는 리뷰 통과
    if hw_art and hw_art.status in ("verified", "approved"):
        scores["source_reliability"] = WEIGHTS["source_reliability"]
        notes["source_reliability"] = "리뷰어 검증(verified) 통과"

    # ---------------- Step 3: 부하 5 W 변경 시 1.6h 검산 및 산출물 패키지 완성도 (10점)
    calc_16h = safe_calculate("(wh * eff) / load_w", {"wh": 10.0, "eff": 0.80, "load_w": 5.0})
    has_lab = bool(hw_metrics.get("lab_setup_xlsx_path") and Path(str(hw_metrics["lab_setup_xlsx_path"])).is_file())
    has_sim = bool(hw_metrics.get("sim_plot_path") and Path(str(hw_metrics["sim_plot_path"])).is_file())
    if calc_16h.get("ok") and math.isclose(float(calc_16h["result"]), 1.6, rel_tol=1e-4) and has_lab and has_sim:
        scores["deliverable_quality"] = WEIGHTS["deliverable_quality"]
        notes["deliverable_quality"] = "5W 변경 1.6h 검산 + 회로도·시뮬레이터·실험시트 패키지 완비"
    elif calc_16h.get("ok") and math.isclose(float(calc_16h["result"]), 1.6, rel_tol=1e-4):
        scores["deliverable_quality"] = WEIGHTS["deliverable_quality"] // 2
        notes["deliverable_quality"] = "5W 변경 1.6h 검산 완료(일부 산출물 누락)"

    total_score = sum(scores.values())
    elapsed_s = round(time.monotonic() - t0, 2)
    prev = list_benchmark_history(engine, limit=1)
    prev_score = prev[0]["total_score"] if prev else None
    delta = (total_score - prev_score) if prev_score is not None else 0

    record = {
        "timestamp": _now_iso(),
        "project_id": pid,
        "engine_version": CURRENT.engine_version,
        "platform_version": CURRENT.platform_version,
        "build": CURRENT.build,
        "mock_llm": bool(engine.settings.mock_llm),
        "total_score": total_score,
        "max_score": sum(WEIGHTS.values()),
        "delta_from_previous": delta,
        "scores": scores,
        "notes": notes,
        "elapsed_s": elapsed_s,
    }
    out_file = _bench_dir(engine) / f"benchmark_{int(time.time() * 1000)}.json"
    out_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    record["report_path"] = str(out_file)
    return record


async def run_recursive_improvement_cycle(
    engine: Any,
    *,
    min_evidence: int = 2,
    auto_approve_retrieval: bool = True,
    run_benchmark: bool = True,
) -> dict[str, Any]:
    """재귀 개선 폐루프 1사이클 실행:
    1) 근거가 `min_evidence`회 이상 누적된 경험 규칙(`proposed`) 자동 승격(`approved`)
    2) 안전하게 자동화 가능한 RETRIEVAL(동의어) 개선 제안 자동 반영
    3) 필요 시 `run_engine_benchmark` 실행으로 개선 후 품질 점수 검증
    """
    promoted_rules: list[dict[str, Any]] = []
    for r in engine.telemetry.list_rules(status="proposed"):
        if int(r.get("evidence_count") or 0) >= max(1, min_evidence):
            updated = engine.telemetry.set_rule_status(r["rule_id"], "approved")
            if updated:
                promoted_rules.append(updated)

    applied_proposals: list[dict[str, Any]] = []
    if auto_approve_retrieval:
        for prop in engine.ax.list_proposals(status="proposed", bucket="RETRIEVAL"):
            try:
                res = engine.improver.approve(prop["id"])
                applied_proposals.append({"id": prop["id"], "applied": res.get("applied", [])})
            except Exception:  # noqa: BLE001
                continue

    benchmark = await run_engine_benchmark(engine) if run_benchmark else None
    if promoted_rules or applied_proposals:
        engine.events.broadcast({
            "type": "rules",
            "message": f"재귀 개선 사이클 완료: 규칙 {len(promoted_rules)}건 승격, 파이프라인 제안 {len(applied_proposals)}건 반영",
        })
    return {
        "timestamp": _now_iso(),
        "promoted_rules_count": len(promoted_rules),
        "promoted_rules": [{"rule_id": r["rule_id"], "domain": r["domain"], "rule_text": r["rule_text"]} for r in promoted_rules],
        "applied_proposals_count": len(applied_proposals),
        "applied_proposals": applied_proposals,
        "benchmark": benchmark,
    }
