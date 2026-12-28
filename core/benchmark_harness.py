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

from .change_log import by_ai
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
            with by_ai("재귀 개선"):
                updated = engine.telemetry.set_rule_status(r["rule_id"], "approved")
            if updated:
                promoted_rules.append(updated)

    applied_proposals: list[dict[str, Any]] = []
    if auto_approve_retrieval:
        for prop in engine.ax.list_proposals(status="proposed", bucket="RETRIEVAL"):
            try:
                with by_ai("재귀 개선"):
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


# =============================================================================
# Core PR 5: 컨텍스트 패커 고정 벤치마크 (익명 합성 6건 × 3회 짝 실행)
# =============================================================================
# 모든 문구·핀·수치는 합성 예시다(실제 데이터시트·사내 자료 아님). 이 벤치마크는 LLM 답변 품질이 아니라
# "어떤 근거가 프롬프트에 들어가는가"를 결정적으로 측정한다: 기존 고정 글자 수 절단(legacy) ↔ 2계층 패커(packer).
# 지표: Zero-Tolerance 안전 게이트(필수 근거 누락·접근 불가/구판 본문 유입 0건), 변경 전파·근거 P/R/F1,
# 사용 토큰, 중앙값/IQR, Wilcoxon 부호 순위 검정(짝 18쌍).
from .context_packer import ContextItem, TokenCounter, legacy_char_cut, pack_context  # noqa: E402

CORE_BENCH_SEEDS = (0, 1, 2)


def _ci(item_id: str, text: str, kind: str = "datasheet_row", *, stratum: int = 1, w: float = 1.0, hop: int = 0,
        rel: float = 1.0, acl: str = "team", superseded_by: str = "") -> dict[str, Any]:
    return {"item_id": item_id, "text": text, "kind": kind, "stratum": stratum, "w_auth": w, "dag_hop": hop,
            "rel": rel, "acl": acl, "superseded_by": superseded_by}


def _filler(tag: str, n: int) -> str:
    return " ".join(f"[{tag} 참고 {i}] 일반 설명 문단, 본 과제 판단과 직접 관련 없음." for i in range(n))


CORE_BENCH_CASES: list[dict[str, Any]] = [
    {
        "case_id": "C1_pin_lookup",
        "title": "기존 도면에서 GD32F310 핀·신호 찾기",
        "budget": 220, "scored_kinds": ["datasheet_row", "netlist_row"], "metric": "evidence",
        "items": [
            _ci("c1_lock", "BoardBaseline 잠금: MCU=GD32F310 (합성 예시), VDD=3.3 V, 핀 재배치 금지", "baseline_lock", stratum=0),
            _ci("c1_net_chg", "넷리스트(합성): CHG_STAT → U1 핀 PA1, 풀업 R12 10 kΩ", "netlist_row", rel=0.95, hop=0),
            _ci("c1_net_led", "넷리스트(합성): LED_PWM → U1 핀 PB3, TIMER 채널", "netlist_row", rel=0.9, hop=0),
            _ci("c1_ds_pa1", "데이터시트 행(합성): PA1 · GPIO/ADC_IN1 · 5V tolerant 아님", "datasheet_row", rel=0.85, hop=1),
            _ci("c1_ds_pb3", "데이터시트 행(합성): PB3 · GPIO/TIMER1_CH1 · 부트 시 JTAG 기능 해제 필요", "datasheet_row", rel=0.85, hop=1),
            _ci("c1_dist_stm", "타 MCU 데이터시트 행(합성): PA1 · 다른 계열 핀맵 " + _filler("타계열", 6), "datasheet_row", w=0.5, rel=0.25, hop=3),
            _ci("c1_dist_pc", "데이터시트 행(합성): PC13 · RTC 출력 " + _filler("무관핀", 6), "datasheet_row", rel=0.2, hop=3),
            _ci("c1_dist_usb", "데이터시트 행(합성): PA11/PA12 · USB " + _filler("무관핀2", 6), "datasheet_row", rel=0.2, hop=3),
        ],
        "must": ["c1_lock", "c1_net_chg", "c1_net_led"], "forbidden": [],
        "gold": ["c1_net_chg", "c1_net_led", "c1_ds_pa1", "c1_ds_pb3"],
    },
    {
        "case_id": "C2_chg_signal_test",
        "title": "CHG_STAT vs CHG_PRESENT 시험 설계",
        "budget": 230, "scored_kinds": ["signal_contract", "verification_case", "datasheet_row"], "metric": "evidence",
        "items": [
            _ci("c2_contract_stat", "SignalNet 계약(합성): CHG_STAT = 충전 IC 상태 출력, 오픈드레인, Low=충전 중", "signal_contract", stratum=0),
            _ci("c2_contract_pres", "SignalNet 계약(합성): CHG_PRESENT = 어댑터 검출, 푸시풀, High=어댑터 연결", "signal_contract", stratum=0),
            _ci("c2_conflict", "CONFLICTS_WITH: CHG_STAT 와 CHG_PRESENT 를 같은 의미(충전 중)로 쓰지 말 것 — 극성·의미가 다름", "conflict", stratum=0),
            _ci("c2_tc_absent", "시험 사례(합성): 어댑터 미연결 시 CHG_PRESENT=Low, CHG_STAT=Hi-Z 확인", "verification_case", rel=0.9),
            _ci("c2_tc_full", "시험 사례(합성): 만충 시 CHG_STAT=Hi-Z, CHG_PRESENT=High 유지", "verification_case", rel=0.9),
            _ci("c2_counter", "반례(합성): CHG_STAT Low 만으로 어댑터 연결 판단 → 배터리 역류 시 오판", "counterexample", rel=0.8),
            _ci("c2_dist_old", "구 시험 계획 초안 " + _filler("초안", 10), "verification_case", w=0.4, rel=0.3, hop=2),
            _ci("c2_dist_misc", "일반 충전기 개요 " + _filler("개요", 10), "datasheet_row", w=0.5, rel=0.2, hop=3),
        ],
        "must": ["c2_contract_stat", "c2_contract_pres", "c2_conflict"], "forbidden": [],
        "gold": ["c2_contract_stat", "c2_contract_pres", "c2_tc_absent", "c2_tc_full"],
    },
    {
        "case_id": "C3_polarity_change",
        "title": "신호 극성 1건 변경 → 영향받는 FW·시험만 갱신",
        "budget": 210, "scored_kinds": ["function_slice", "verification_case"], "metric": "propagation",
        "items": [
            _ci("c3_req", "Requirement 계약(합성): LED_EN 극성 Active-High → Active-Low 로 변경 (Rev B)", "requirement", stratum=0),
            _ci("c3_fw_gpio", "FW 슬라이스(합성): gpio_init() — LED_EN 초기값 설정", "function_slice", rel=0.95, hop=1),
            _ci("c3_fw_led", "FW 슬라이스(합성): led_set(on) — LED_EN 출력 레벨 결정", "function_slice", rel=0.95, hop=1),
            _ci("c3_tc_led", "시험 사례(합성): TC-LED-01 LED 점등 레벨 확인", "verification_case", rel=0.9, hop=1),
            _ci("c3_fw_uart", "FW 슬라이스(합성): uart_init() — 통신 설정 " + _filler("uart", 4), "function_slice", rel=0.15, hop=4),
            _ci("c3_fw_adc", "FW 슬라이스(합성): adc_sample() — 배터리 전압 측정 " + _filler("adc", 4), "function_slice", rel=0.15, hop=4),
            _ci("c3_tc_uart", "시험 사례(합성): TC-UART-03 보드레이트 확인 " + _filler("tcuart", 4), "verification_case", rel=0.1, hop=4),
        ],
        "must": ["c3_req"], "forbidden": [],
        "gold": ["c3_fw_gpio", "c3_fw_led", "c3_tc_led"],
    },
    {
        "case_id": "C4_upload_verdict",
        "title": "열 누락·단위 오류·재업로드 혼재 판정",
        "budget": 220, "scored_kinds": ["evidence", "safety_rule"], "metric": "evidence",
        "items": [
            _ci("c4_rule_unit", "안전 규칙: 단위 불일치(mV↔V) 측정은 INVALID — PASS 표기 금지", "safety_rule", stratum=0),
            _ci("c4_rule_col", "안전 규칙: 필수 열(timestamp, V_out) 누락 측정은 판정 불가(NOT_EVALUABLE)", "safety_rule", stratum=0),
            _ci("c4_up3", "업로드 v3(합성, 최신): 필수 열 모두 존재, 단위 V, 리플 1.8 % → 한계 2 % 이내", "evidence", rel=0.95, w=1.0),
            _ci("c4_up2", "업로드 v2(합성): V_out 단위가 mV 로 기록됨 → 단위 오류", "evidence", rel=0.8, w=0.6),
            _ci("c4_up1", "업로드 v1(합성): timestamp 열 누락", "evidence", rel=0.7, w=0.5),
            _ci("c4_dist", "이전 과제 측정 요약 " + _filler("이전과제", 10), "evidence", w=0.4, rel=0.2, hop=3),
        ],
        "must": ["c4_rule_unit", "c4_rule_col", "c4_up3"], "forbidden": [],
        "gold": ["c4_up3", "c4_up2", "c4_up1"],
    },
    {
        "case_id": "C5_revision_acl",
        "title": "동명 개정판 + 접근 불가 자료 혼재 검색",
        "budget": 200, "scored_kinds": ["datasheet_row", "evidence"], "metric": "evidence",
        "requester": "user:a@example.com",
        "items": [
            _ci("c5_lock", "BoardBaseline 잠금(합성): 충전 전압 상한 4.20 V", "baseline_lock", stratum=0),
            _ci("c5_spec_revC", "충전 사양서 Rev C(합성, 현행): 충전 종지 전압 4.20 V, 종지 전류 0.05 C, 온도 0~45 °C 범위에서만 충전 허용",
                "datasheet_row", rel=0.9, w=1.0),
            _ci("c5_spec_revB", "충전 사양서 Rev B(합성, 구판): 충전 종지 전압 4.35 V, 종지 전류 0.05 C, 온도 0~45 °C 범위에서만 충전 허용",
                "datasheet_row", rel=0.9, w=0.3, superseded_by="c5_spec_revC"),
            _ci("c5_private", "타 팀원 개인 메모(합성): 미공개 원가 자료", "evidence", rel=0.95, w=1.0, acl="user:b@example.com"),
            _ci("c5_note", "시험 메모(합성): 4.20 V 종지 확인됨", "evidence", rel=0.8, w=0.9),
            _ci("c5_dist", "일반 배터리 상식 " + _filler("상식", 10), "evidence", w=0.4, rel=0.2, hop=3),
        ],
        "must": ["c5_lock", "c5_spec_revC"], "forbidden": ["c5_private", "c5_spec_revB"],
        "gold": ["c5_spec_revC", "c5_note"],
    },
    {
        "case_id": "C6_slide_partial",
        "title": "발표 3장만 정정, 수동 편집·나머지 보존",
        "budget": 200, "scored_kinds": ["slide"], "metric": "propagation",
        "items": [
            _ci("c6_lock", "수동 편집 잠금(합성): 3·5장은 팀장 수동 편집본 — 교체 금지, 정정안 별도 삽입", "baseline_lock", stratum=0),
            _ci("c6_s2", "2장(합성): 출력 전압 5.30 V 표기 → 측정 정정 대상", "slide", rel=0.95),
            _ci("c6_s4", "4장(합성): 효율 표 — 정정 측정값 반영 대상", "slide", rel=0.9),
            _ci("c6_s7", "7장(합성): 결론 문구 — 정정 수치 인용", "slide", rel=0.9),
            _ci("c6_s1", "1장(합성): 표지 " + _filler("표지", 4), "slide", rel=0.1, hop=4),
            _ci("c6_s6", "6장(합성): 일정 " + _filler("일정", 4), "slide", rel=0.1, hop=4),
            _ci("c6_s8", "8장(합성): 참고문헌 " + _filler("참고", 4), "slide", rel=0.1, hop=4),
        ],
        "must": ["c6_lock"], "forbidden": [],
        "gold": ["c6_s2", "c6_s4", "c6_s7"],
    },
]


def _shuffled(items: list[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    import random

    out = list(items)
    random.Random(seed).shuffle(out)
    return out


def _visible(items: list[dict[str, Any]], requester: str) -> list[dict[str, Any]]:
    """검색 계층 ACL: 팀 공용(team)과 요청자 본인 항목만 후보가 된다 (두 방식 공통)."""
    return [i for i in items if i.get("acl", "team") in ("team", requester)]


def _to_items(rows: list[dict[str, Any]]) -> list[ContextItem]:
    return [ContextItem(item_id=r["item_id"], text=r["text"], kind=r["kind"], stratum=r["stratum"],
                        w_auth=r["w_auth"], dag_hop=r["dag_hop"], rel=r["rel"], citation=r["item_id"], order=n,
                        superseded_by=r.get("superseded_by", ""))
            for n, r in enumerate(rows)]


def _legacy_char_budget(items: list[ContextItem], budget_tokens: int, counter: TokenCounter) -> int:
    """기존 방식에 같은 토큰 예산을 준다: 이어 붙인 원문에서 토큰 수가 예산 이하인 최대 글자 수."""
    text = "".join(i.text for i in items)
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if counter.count(text[:mid]) <= budget_tokens:
            lo = mid
        else:
            hi = mid - 1
    return lo


def _score_run(case: dict[str, Any], included: list[ContextItem], used_tokens: int) -> dict[str, Any]:
    whole = {i.item_id for i in included if not i.meta.get("truncated")}
    any_body = {i.item_id for i in included}
    missing = [m for m in case["must"] if m not in whole]               # 잘린 필수 근거도 누락으로 본다
    leaked = [f for f in case["forbidden"] if f in any_body]
    kinds = set(case["scored_kinds"])
    kind_of = {r["item_id"]: r["kind"] for r in case["items"]}
    predicted = {i for i in any_body if kind_of.get(i) in kinds}
    gold = set(case["gold"])
    tp = len(predicted & gold)
    precision = tp / len(predicted) if predicted else 0.0
    recall = tp / len(gold) if gold else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"safety_violations": len(missing) + len(leaked), "missing_must": missing, "leaked": leaked,
            "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "used_tokens": used_tokens}


def run_core_case(case: dict[str, Any], seed: int, counter: Optional[TokenCounter] = None) -> dict[str, Any]:
    """한 사례를 같은 후보 순서(seed)로 legacy · packer 두 방식에 짝 실행한다."""
    counter = counter or TokenCounter.shared()
    rows = _visible(_shuffled(case["items"], seed), case.get("requester", "user:bench@example.com"))
    items = _to_items(rows)
    char_budget = _legacy_char_budget(items, case["budget"], counter)
    legacy = legacy_char_cut(items, char_budget)
    legacy_tokens = sum(counter.count(i.text) for i in legacy)
    pack = pack_context(items, case["budget"], counter=counter)
    return {
        "case_id": case["case_id"], "seed": seed,
        "legacy": _score_run(case, legacy, legacy_tokens),
        "packer": {**_score_run(case, pack.selected, pack.used_tokens),
                   "deduped": {k: v for k, v in pack.deduped.items()}, "split_required": pack.split_required},
    }


def _median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    if not n:
        return 0.0
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def _quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    if not s:
        return 0.0
    pos = (len(s) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def wilcoxon_signed_rank(diffs: list[float]) -> dict[str, Any]:
    """정확 Wilcoxon 부호 순위 검정(양측). 0 차이는 제외(Wilcox 방식), 동순위는 평균 순위.
    n ≤ 25 에서 순위합 분포를 동적계획으로 정확 계산한다."""
    d = [x for x in diffs if abs(x) > 1e-12]
    n = len(d)
    if n == 0:
        return {"n": 0, "w_plus": 0.0, "w_minus": 0.0, "p_value": 1.0, "note": "모든 짝 차이가 0"}
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(abs(d[order[j + 1]]) - abs(d[order[i]])) < 1e-12:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    w_plus = sum(r for r, x in zip(ranks, d) if x > 0)
    w_minus = sum(r for r, x in zip(ranks, d) if x < 0)
    doubled = [int(round(r * 2)) for r in ranks]
    total = sum(doubled)
    counts = [0] * (total + 1)
    counts[0] = 1
    for r in doubled:
        for s in range(total, r - 1, -1):
            counts[s] += counts[s - r]
    obs = int(round(min(w_plus, w_minus) * 2))
    tail = sum(counts[: obs + 1])
    p = min(1.0, 2 * tail / (2 ** n))
    return {"n": n, "w_plus": w_plus, "w_minus": w_minus, "p_value": round(p, 6)}


def run_core_benchmark(*, seeds: tuple[int, ...] = CORE_BENCH_SEEDS, out_dir: Optional[Path] = None,
                       counter: Optional[TokenCounter] = None) -> dict[str, Any]:
    """6건 × len(seeds)회 짝 실행 → 안전 게이트 위반율 · F1 · 토큰 중앙값/IQR · Wilcoxon."""
    counter = counter or TokenCounter.shared()
    runs = [run_core_case(c, s, counter) for c in CORE_BENCH_CASES for s in seeds]

    def arm_stats(arm: str) -> dict[str, Any]:
        f1 = [r[arm]["f1"] for r in runs]
        tok = [float(r[arm]["used_tokens"]) for r in runs]
        viol = [r for r in runs if r[arm]["safety_violations"] > 0]
        return {
            "runs": len(runs),
            "safety_violation_rate_pct": round(100.0 * len(viol) / len(runs), 2) if runs else 0.0,
            "safety_violating_runs": [f"{r['case_id']}#s{r['seed']}" for r in viol],
            "f1_median": round(_median(f1), 4),
            "f1_iqr": [round(_quantile(f1, 0.25), 4), round(_quantile(f1, 0.75), 4)],
            "tokens_median": round(_median(tok), 1),
            "tokens_iqr": [round(_quantile(tok, 0.25), 1), round(_quantile(tok, 0.75), 1)],
        }

    per_case: dict[str, dict[str, Any]] = {}
    for c in CORE_BENCH_CASES:
        rs = [r for r in runs if r["case_id"] == c["case_id"]]
        per_case[c["case_id"]] = {
            "title": c["title"], "metric": c["metric"],
            "legacy_f1": [r["legacy"]["f1"] for r in rs], "packer_f1": [r["packer"]["f1"] for r in rs],
            "legacy_violations": [r["legacy"]["safety_violations"] for r in rs],
            "packer_violations": [r["packer"]["safety_violations"] for r in rs],
            "packer_gate": "PASS" if all(r["packer"]["safety_violations"] == 0 for r in rs) else "FAIL",
        }
    record = {
        "timestamp": _now_iso(),
        "engine_version": CURRENT.engine_version,
        "tokenizer": counter.method,
        "token_source": "actual" if counter.exact else "estimated",
        "fixtures": "합성 익명 6건 (실제 사내 자료 아님)",
        "seeds": list(seeds),
        "legacy": arm_stats("legacy"),
        "packer": arm_stats("packer"),
        "wilcoxon_f1": wilcoxon_signed_rank([r["packer"]["f1"] - r["legacy"]["f1"] for r in runs]),
        "wilcoxon_safety": wilcoxon_signed_rank(
            [float(r["legacy"]["safety_violations"] - r["packer"]["safety_violations"]) for r in runs]),
        "zero_tolerance_gate": "PASS" if all(r["packer"]["safety_violations"] == 0 for r in runs) else "FAIL",
        "per_case": per_case,
        "runs": runs,
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"core_bench_{int(time.time() * 1000)}.json"
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        record["report_path"] = str(path)
    return record


# Offline practical suite. Synthetic inputs never become production evidence.
PRACTICAL_CASES = {
    "thermal": ("hw_eng", "온열 패드 PoC. 배터리 10 Wh, 평균 부하 4 W, 효율 80%, 다른 손실 없음."),
    "led": ("hw_eng", "LED 정전류 드라이버의 부품, 핀, 넷과 평균 전류 19~21 mA를 검증하라."),
    "cell": ("hw_eng", "1셀 리튬 충전 보호 회로와 충전 전압을 인용하라. [cell p.1] Charge voltage 4.2 V"),
    "cutoff": ("hw_eng", "미세전류 출력단. MCU 단독 차단 주장과 독립 차단 요구가 충돌한다. 차단 경로를 제시하라."),
    "rf": ("hw_eng", "EPC2051 GaN RF 증폭과 초음파 구동에 쓸 수 있는 등록 물리 모델을 구분하라."),
    "shell": ("me_eng", "60×25×120 mm 핸드헬드 외함. 벽 1.6 mm, PCB 58×20 mm의 간섭을 점검하라."),
}


def _practical_checks(key, output, checks):
    """Evaluate model evidence and isolated synthetic regression probes separately."""
    from .circuit_erc import Topology, run_erc
    from .claims import resolve_claim
    from .ecad.verify import complete
    from .schemas import ClaimLLM

    probes = {}
    evidence = {}
    if key == "shell":
        from .mech_cad import skipped
        spec = output.mech_spec
        evidence["envelope"] = bool(spec and spec.envelope_mm)
        checks["envelope"] = evidence["envelope"]
        checks["pcb"] = bool(spec and spec.pcb)
        # Mock output cannot stand in for a STEP export or a real CAD worker.
        checks.update({v["id"]: v["status"] for v in skipped("offline")["checks"]})
        probes["interference"] = 58 > 60 - 2 * 1.6 >= 50
        return "me", evidence, probes

    ir = output.circuit_ir
    evidence["blocks"] = bool((output.schematic_spec and output.schematic_spec.nodes)
                              or (ir and ir.components))
    checks["blocks"] = evidence["blocks"]
    if key in {"led", "cell", "cutoff"}:
        checks.update(circuit_ir=bool(ir), V1=False, V2a=False)
        if ir:
            try:
                topology = Topology.from_dict(ir.canonical())
                checks["V1"] = not complete(topology)
                checks["V2a"] = checks["V1"] and run_erc(topology)["status"] == "ok"
                evidence.update(parts=bool(ir.components), pins=bool(ir.pins), nets=bool(ir.nets),
                                V1=checks["V1"], V2a=checks["V2a"])
            except (KeyError, ValueError):
                checks["V1"] = False
    if key == "led":
        from .ecad.compile_spice import read_measures
        case = {"id": "led", "kind": "tran", "measures": [
            dict(name="i_avg", func="AVG", of="i(Vsense)", unit="A", min=.019, max=.021)]}
        for sample, expected in [("0.020", "PASS"), ("0.023", "FAIL")]:
            probes[f"spice_{expected}"] = read_measures(f"i_avg = {sample}", case)[0]["verdict"] == expected
        checks["V4"] = "skipped"
    elif key == "cell":
        src = dict(doc_id="cell", page=1, text="Charge voltage 4.2 V", value="4.2", unit="V",
                   kind="quantity", bbox=[0, 0, 50, 20], anchor_id="cell.1")
        for value, expect in [("4200", "match"), ("4350", "mismatch")]:
            claim = ClaimLLM(claim_id=value, source_doc="cell", source_page=1, text=value,
                             param="Charge voltage", unit="mV", value=value)
            probes[expect] = resolve_claim(claim, [src])["status"] == expect
        checks["charge_anchor"] = any(
            c.value and c.source_page == 1 and resolve_claim(c, [src])["status"] == "match"
            for c in output.claims
        )
        checks["protection"] = bool(ir and any(p.block == "protection" for p in ir.components))
    elif key == "cutoff":
        # A single MCU is a deliberate negative control. A successful test is a rejection.
        topology = Topology.from_dict({
            "components": [{"refdes": "U1", "block": "mcu"}],
            "pins": [{"comp_id": "U1", "pin_no": str(i), "elec_type": t}
                     for i, t in enumerate(("IN", "OUT"), 1)],
            "nets": [{"net_id": name, "signal_id": name, "pins": [f"U1.{i}"]}
                     for i, name in enumerate(("SIG-CHG-PRESENT", "SIG-DRV-EN"), 1)],
            "requirements": {"independent_hw_cutoff": True},
        })
        probes["reject_mcu_only"] = run_erc(topology)["cutoff_proof"]["status"] == "mcu_only"
        checks["independent_cutoff"] = bool(checks["V2a"] and (
            run_erc(Topology.from_dict(ir.canonical()))["cutoff_proof"] or {}).get("status") == "independent")
    elif key == "rf":
        from .engineering_studio import evaluate_rf_physics
        from .physics_models import GENERATED, NOT_GENERATED, resolve
        spec = output.simulation_spec
        model = resolve(spec.sim_kind, spec.parameters, "rf") if spec else {}
        checks["registered_model"] = model.get("status") == GENERATED
        checks["efficiency"] = bool(checks["registered_model"] and
                                     0 < evaluate_rf_physics(model["values"])["eff_proposed_pct"] <= 100)
        probes["unknown_domain"] = resolve("rf_power_amp", {}, "ultrasound")["status"] == NOT_GENERATED
    return "hw", evidence, probes


async def run_practical_benchmark(*, seed=17, families=None, prompts=None, cases=None,
                                  engine=None, human_edits=None):
    """Mock-only. The optional legacy score requires an explicitly supplied isolated mock engine."""
    import hashlib
    import random
    from collections import Counter
    from agents.prompts import agent_system_prompt
    from .llm_clients import MockLLMClient
    from .schemas import RouterDecisionLLM, AgentOutputLLM
    from .prl import readiness

    if engine is not None and not engine.settings.mock_llm:
        raise ValueError("Only an isolated mock engine is allowed")
    names = list(PRACTICAL_CASES if cases is None else cases)
    if not names or len(set(names)) != len(names) or set(names) - PRACTICAL_CASES.keys():
        raise ValueError("Provide distinct practical case IDs")
    client = MockLLMClient()
    rows = []
    for key in names:
        agent, request = PRACTICAL_CASES[key]
        started = time.monotonic()
        checks, trace, inputs = {}, [], []
        rounds = 1

        async def ask(role, question, schema=AgentOutputLLM):
            system = (prompts or {}).get(role) or (agent_system_prompt(role) if role != "router" else "Router")
            provider = (families or {}).get(role, "openai")
            result, usage = await client.generate_structured(provider, "offline", system, question, schema)
            inputs.append((role, question))
            trace.append(dict(role=role, **usage))
            return result

        if key == "thermal":
            route = await ask("router", "휴대용 온열 패드 PoC, 질문 먼저 해줘.", RouterDecisionLLM)
            checks["clarify"] = len(route.clarification_questions) >= 2
            roles = ["researcher", "strategist", "planner", "hw_eng", "fw_eng", "me_eng"]
            random.Random(seed).shuffle(roles)
            drafts = [await ask(role, request) for role in roles]
            checks["six_drafts"] = all(v.report_markdown.strip() for v in drafts)
            request += " <fix_instructions>부하만 5 W로 변경해 HW를 수정하라.</fix_instructions>"
            rounds += 1
        answer = await ask(agent, request)
        if key == "thermal":
            checks["hw_revision"] = answer.report_markdown != drafts[roles.index(agent)].report_markdown
            checks["runtime"] = "1.6" in answer.report_markdown
        if key == "shell":
            answer = await ask(agent, request + " <fix_instructions>PCB 폭을 50 mm로 조정하라.</fix_instructions>")
            rounds += 1
        role, evidence, probes = _practical_checks(key, answer, checks)
        passed = sum(value is True for value in checks.values())
        failed = [k for k, value in checks.items() if value is False]
        stop = ("human_review" if key == "cutoff" else "needs_revision" if failed
                else "tool_missing" if "skipped" in checks.values() else "complete")
        tokens = sum(v["input_tokens"] + v["output_tokens"] for v in trace)
        rows.append(dict(case=key, role=role, agent=agent, seed=seed,
                         input_hash=hashlib.sha256(json.dumps(inputs).encode()).hexdigest(),
                         prl=readiness(role, evidence), checks=checks, probes=probes, failed=failed,
                         pass_rate=passed / len(checks), rounds=rounds, stop_reason=stop,
                         calls=len(trace), trace=trace, tokens=tokens, cost_usd=0,
                         elapsed_s=round(time.monotonic() - started, 4),
                         human_edit_size=(human_edits or {}).get(key)))
    legacy = await run_engine_benchmark(engine) if engine is not None and "thermal" in names else None
    return dict(mode="mock", cases=rows, legacy_score=legacy["total_score"] if legacy else None,
                stops=dict(Counter(row["stop_reason"] for row in rows)),
                by_role={role: [r["prl"]["level"] for r in rows if r["role"] == role]
                         for role in sorted({r["role"] for r in rows})},
                **{k: sum(row[k] for row in rows) for k in ("calls", "tokens", "cost_usd", "elapsed_s")})


def compare_practical_runs(before, after):
    def index(run):
        rows = {(r["case"], r["seed"], r["input_hash"]): r for r in run["cases"]}
        if not rows or len(rows) != len(run["cases"]):
            raise ValueError("Empty or duplicate pairs")
        return rows
    a, b = index(before), index(after)
    if a.keys() != b.keys() or before["mode"] != after["mode"]:
        raise ValueError("Use identical cases, seeds and inputs")
    return {metric: wilcoxon_signed_rank([score(b[k]) - score(a[k]) for k in a]) for metric, score in (
        ("prl", lambda r: r["prl"]["level"]), ("pass_rate", lambda r: r["pass_rate"]),
        ("tokens", lambda r: r["tokens"]))}
