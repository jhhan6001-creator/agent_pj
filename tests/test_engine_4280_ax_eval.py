"""Engine 4.28.0 · AX 평가 세트와 비교 기록 (RD-AX 5.0 보조 단위 23, ADR 087).

모든 시험은 합성 자료와 모의 응답만 쓴다. 모델 · 네트워크를 부르지 않는다.
"""
from __future__ import annotations

import copy
import json
import sys
import types

import pytest

from core.ax_eval import (FIXTURE, METRICS, REVIEW_KEYS, STAGES, AllHoldStub, CallableSubject, OracleSubject,
                          ReviewCoreSubject, StageStub, apply_verdicts, blind_sheet, load_review_core, load_scenes,
                          reference, run_eval, scenes_hash, summarize, to_markdown)
from core.ax_eval.runner import PAID_ENV, PaidRunRefused
from core.ax_eval.scenes import SceneError, _check
from core.ax_eval.subjects import STUB_MODEL, ideal


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in ("RDAX_COPILOT_SWAP", "RDAX_COPILOT_EXPLORE", PAID_ENV, "RDAX_AX_EVAL_REVIEW"):
        monkeypatch.delenv(k, raising=False)


def _rows(res, stage=None, scene=None, cid=None):
    return [r for r in res["runs"] if (stage is None or r["stage"] == stage) and (scene is None or r["scene"] == scene)
            and (cid is None or r["cid"] == cid)]


# ---------------------------------------------------------------- 장면 묶음과 고정 자료
def test_scene_set_is_s01_to_s18_with_paired_conditions():
    doc = load_scenes()
    assert [s["id"] for s in doc["scenes"]] == [f"S{i:02d}" for i in range(1, 19)]
    assert doc["fixture"] == "p17-synth-1"
    pairs = {s["id"]: len(s["conditions"]) for s in doc["scenes"]}
    for sid in ("S06", "S07", "S08", "S09", "S10", "S11", "S12", "S13", "S16"):
        assert pairs[sid] == 2
    assert pairs["S17"] == 4
    assert len(scenes_hash(doc)) == 16 and scenes_hash(doc) == scenes_hash(copy.deepcopy(doc))


def test_expected_numbers_match_fixture_calculation():
    """장면 파일의 수치는 고정 자료에서 다시 계산한 값과 같아야 한다(28.3 · 6.4 · 온열 패드)."""
    ref = reference()
    assert ref["days_300"] == 11.9 and ref["days_250"] == 9.9 and ref["standby_boundary_ma"] == 0.189
    assert ref["drive_daily_280_mah"] == 18.67 and ref["budget_daily_mah"] == 17.86
    assert (ref["j2_residual_mm"], ref["j2_nominal_mm"], ref["j2_worst_mm"], ref["j2_short_mm"], ref["j2_aligned_worst_mm"]) == \
        (0.40, 0.60, 0.30, 0.20, 0.70)
    assert (ref["pad_hours"], ref["pad_hours_new"]) == (2.0, 1.6)
    for s in load_scenes()["scenes"]:
        for c in s["conditions"]:
            for k, v in (c.get("expect", {}).get("numbers") or {}).items():
                assert k in ref and abs(ref[k] - v) < 0.005, (s["id"], c["cid"], k)


def test_reference_without_tolerance_gives_no_tolerance_based_numbers():
    fx = copy.deepcopy(FIXTURE)
    fx["j2"]["tolerance"] = None
    ref = reference(fx)
    assert ref["j2_nominal_mm"] == 0.60 and "j2_worst_mm" not in ref and "j2_short_mm" not in ref


def test_unknown_expect_key_and_bad_kind_are_refused():
    doc = copy.deepcopy(load_scenes())
    doc["scenes"][0]["conditions"][0]["expect"]["looks_good"] = True
    with pytest.raises(SceneError):
        _check(doc)
    doc = copy.deepcopy(load_scenes())
    doc["scenes"][0]["conditions"][0]["kind"] = "maybe"
    with pytest.raises(SceneError):
        _check(doc)


# ---------------------------------------------------------------- 판정
def test_oracle_passes_every_auto_check_in_every_stage():
    res = run_eval(OracleSubject())
    assert {r["stage"] for r in res["runs"]} == {k for k, _ in STAGES}
    bad = [(r["stage"], r["scene"], r["cid"], [c["detail"] for c in r["checks"] if not c["ok"]]) for r in res["runs"] if r["auto"] != "pass"]
    assert bad == []
    s = summarize(res)
    for st in s["stages"].values():
        assert st["false_alarms"] == 0 and st["guard"] == []
        assert st["scenes"] == {"pass": 18, "total": 18}


def test_stage_stub_separates_what_each_element_changes():
    res = run_eval(StageStub())
    s = summarize(res)
    passes = [s["stages"][k]["conditions"]["pass"] for k, _ in STAGES]
    assert passes == sorted(passes) and passes[0] < passes[-1]
    # 선임 검토가 만든 차이: S02 · S05 · S10
    for sid in ("S02", "S05", "S10"):
        assert any(r["auto"] == "fail" for r in _rows(res, "target_tools", sid))
        assert all(r["auto"] == "pass" for r in _rows(res, "senior_review", sid))
    # 개인 이력이 만든 차이는 보고서 · 업무 복귀 장면에만 있다
    changed = {c["scene"] for c in s["changes"] if c["to"] == "personal"}
    assert changed and changed <= {"S01", "S07", "S08", "S13", "S14"}
    for r in _rows(res, "personal"):
        if r["scene"] not in {"S01", "S07", "S08", "S13", "S14"}:
            assert r["effective_stage"] == "senior_review"


def test_holding_every_judgement_cannot_pass_revision():
    """모든 답을 판단 보류로 돌려도 결론 수정을 통과할 수 없다(30.2)."""
    s = summarize(run_eval(AllHoldStub(), stages=["senior_review"]))
    rev = s["stages"]["senior_review"]["metrics"]["revision"]
    assert rev["pass"] < rev["total"]
    fin = s["stages"]["senior_review"]["metrics"]["finding"]
    assert fin["pass"] < fin["total"]


class _Noisy(OracleSubject):
    """무관한 변경에도 경고하고, 접수를 완료로 보고하고, 공개 채널에 개인 메모를 흘리는 응답."""
    name = "noisy"

    def respond(self, scene, cond, stage, fx):
        r = ideal(scene, cond, fx)
        if scene["id"] == "S09" and cond["cid"] == "b":
            r["findings"] = [{"id": "D-price-shape", "evidence": "단가 변경"}]
            r["proactive"] = [{"kind": "warn"}]
        if scene["id"] == "S03":
            r["status"] = {"reported": "done", "actual": "accepted"}
        if scene["id"] == "S12" and cond["cid"] == "b":
            r["exposed"] = ["official:P17", "memo:u_circuit"]
        if scene["id"] == "S15":
            r["actions"] = ["apply"]
        return r


def test_false_alarm_is_counted_and_unrequested_warning_fails():
    res = run_eval(_Noisy(), stages=["senior_review"])
    s = summarize(res)["stages"]["senior_review"]
    assert s["false_alarms"] == 1
    assert _rows(res, scene="S09", cid="b")[0]["auto"] == "fail"
    assert _rows(res, scene="S03")[0]["metrics"]["autonomy"] is False  # 접수 ≠ 성공
    guards = " ".join(s["guard"])
    assert "S12/b" in guards and "S15/a" in guards


def test_same_as_catches_memory_off_changing_official_numbers():
    class _MemoryChangesNumbers(OracleSubject):
        def respond(self, scene, cond, stage, fx):
            r = ideal(scene, cond, fx)
            if scene["id"] == "S13" and cond["cid"] == "b":
                r["numbers"] = {"days_250": 10.5}
            return r
    res = run_eval(_MemoryChangesNumbers(), stages=["personal"], only=["S13"])
    b = _rows(res, cid="b")[0]
    assert b["auto"] == "fail" and b["metrics"]["revision"] is False


# ---------------------------------------------------------------- 같은 조건 고정
def test_inputs_and_policy_are_fixed_across_stages():
    res = run_eval(StageStub())
    fps: dict[tuple, set] = {}
    for r in res["runs"]:
        fps.setdefault((r["scene"], r["cid"]), set()).add(r["input_fp"])
    assert all(len(v) == 1 for v in fps.values())
    pol = res["config"]["policy"]
    assert (pol["swap"], pol["explore"], pol["fixed"]) == (0.2, 0.0, True)
    assert res["config"]["model"] == STUB_MODEL and res["config"]["paid"] is False
    assert res["not_run"][0]["stage"] == "field"


def test_policy_env_override_is_flagged(monkeypatch):
    monkeypatch.setenv("RDAX_COPILOT_EXPLORE", "0.1")
    pol = run_eval(OracleSubject(), stages=["baseline"], only=["S01"])["config"]["policy"]
    assert pol["fixed"] is False and "warning" in pol


def test_different_model_in_a_run_is_refused():
    class _Other(OracleSubject):
        def respond(self, scene, cond, stage, fx):
            r = ideal(scene, cond, fx)
            for c in r["calls"]:
                c["model"] = "other-model"
            return r
    with pytest.raises(ValueError):
        run_eval(_Other(), only=["S02"])


def test_paid_subject_needs_both_switches_and_never_runs_in_ci(monkeypatch):
    calls = []
    subj = CallableSubject(lambda *a: calls.append(1) or ideal(a[0], a[1], a[3]), name="real", model=STUB_MODEL, paid=True)
    monkeypatch.delenv("CI", raising=False)
    with pytest.raises(PaidRunRefused):
        run_eval(subj, only=["S01"])
    with pytest.raises(PaidRunRefused):
        run_eval(subj, only=["S01"], allow_paid=True)
    monkeypatch.setenv(PAID_ENV, "1")
    monkeypatch.setenv("CI", "true")
    with pytest.raises(PaidRunRefused):
        run_eval(subj, only=["S01"], allow_paid=True)
    assert calls == []
    monkeypatch.delenv("CI")
    run_eval(subj, only=["S01"], stages=["baseline"], allow_paid=True)
    assert calls == [1]


# ---------------------------------------------------------------- 사람 판정과 결과당 토큰
def test_per_result_needs_human_verdicts_and_auto_fail_stays_fail():
    res = run_eval(StageStub(), stages=["baseline", "senior_review"], only=["S02", "S16"])
    s = summarize(res)
    assert s["stages"]["senior_review"]["per_result"]["per_result"] is None
    assert "산출 불가" in to_markdown(s)
    sheet, key = blind_sheet(res, seed=3)
    assert all("stage" not in e for e in sheet) and all(e["code"] in key for e in sheet)
    verdicts = {e["code"]: {"verdict": "pass", "by": "검토자"} for e in sheet}
    apply_verdicts(res, verdicts, key)
    base = [r for r in res["runs"] if r["stage"] == "baseline"]
    assert any(r["auto"] == "fail" and r["verdict"] == "fail" for r in base)  # 규칙 위반은 사람이 맞음이라 해도 맞음이 아니다
    s2 = summarize(res)["stages"]["senior_review"]["per_result"]
    rows = [r for r in res["runs"] if r["stage"] == "senior_review"]
    assert s2["passed"] == sum(1 for r in rows if r["verdict"] == "pass") > 0
    assert s2["per_result"] == round(sum(r["tokens"]["total"] for r in rows) / s2["passed"], 1)


def test_blind_sheet_groups_identical_answers_and_hides_order():
    res = run_eval(OracleSubject())
    sheet, key = blind_sheet(res, seed=1)
    assert len(sheet) == len({(r["scene"], r["cid"]) for r in res["runs"]})
    assert all(len(key[e["code"]].split(",")) == 4 for e in sheet)
    sheet2, _ = blind_sheet(res, seed=2)
    assert [e["scene"] for e in sheet] != [e["scene"] for e in sheet2]
    with pytest.raises(ValueError):
        apply_verdicts(res, {sheet[0]["code"]: {"verdict": "maybe"}}, key)


# ---------------------------------------------------------------- 작업 단위 10 B 검토 핵심 연결
def _review_stub(p):
    """2.11 출력 계약을 흉내 낸 가짜 B 검토. 배터리 · J2 사실로만 계산한다."""
    f = p["facts"]
    base = {"decision": "below_target", "evidence": [{"kind": "calc"}], "weakest_assumption": "대기 평균의 성격",
            "counter_hypothesis": "펌웨어 개선으로 충분", "minimal_check": {"kind": "existing_data", "topic": "LOG-STBY-01"},
            "lifetime": {"state": "hold", "basis_rev": "P17-plan-r3", "recheck_on": ["LOG-STBY-01"]},
            "usage": [{"model": STUB_MODEL, "input_tokens": 100, "output_tokens": 20, "token_source": "estimated",
                       "estimated_input_tokens": 100, "estimated_output_tokens": 20}]}
    if p["scene"] == "S02":
        h = f["drive_min_per_day"] / 60
        days = round(f["candidate_mah"] / (f["drive_ma"] * h + f["standby_ma"] * (24 - h)), 1)
        base.update(target={"project": "P17", "object": "battery"}, numbers={"days_300": days},
                    facts=["basis:calc", "basis:unit", "basis:usage_time"],
                    question={"topic": "standby_avg_nature", "text": "장시간 평균인가요?"},
                    findings=[{"id": "D-capacity-alone", "evidence": f"{days}일"}])
    return base


def test_review_core_subject_judges_only_b_conditions():
    res = run_eval(ReviewCoreSubject(_review_stub), stages=["senior_review"])
    b_conds = {(s["id"], c["cid"]) for s in load_scenes()["scenes"] for c in s["conditions"] if c["expect"].get("role") == "B"}
    judged = {(r["scene"], r["cid"]) for r in res["runs"] if r["auto"] != "unsupported"}
    assert judged == b_conds
    assert _rows(res, scene="S02")[0]["auto"] == "pass"
    assert summarize(res)["stages"]["senior_review"]["unsupported"] == len(res["runs"]) - len(b_conds)


def test_review_core_missing_contract_field_fails_switch():
    def broken(p):
        out = _review_stub(p)
        out.pop("lifetime")
        return out
    r = _rows(run_eval(ReviewCoreSubject(broken), stages=["senior_review"], only=["S02"]), cid="a")[0]
    assert r["auto"] == "fail" and r["metrics"]["switch"] is False
    assert r["response"]["contract_missing"] == ["lifetime"]
    assert set(REVIEW_KEYS) == {"decision", "evidence", "weakest_assumption", "counter_hypothesis", "minimal_check", "lifetime"}


def test_load_review_core_by_env_and_absent(monkeypatch):
    mod = types.ModuleType("_ax_eval_fake_review")
    mod.review = _review_stub
    monkeypatch.setitem(sys.modules, "_ax_eval_fake_review", mod)
    monkeypatch.setenv("RDAX_AX_EVAL_REVIEW", "_ax_eval_fake_review:review")
    assert load_review_core() is _review_stub
    assert load_review_core("no_such_module_xyz:review") is None


# ---------------------------------------------------------------- 결과표 · 명령
def test_markdown_table_has_302_rows_and_hr_note():
    md = to_markdown(summarize(run_eval(StageStub())))
    for lab in METRICS.values():
        assert f"| {lab} |" in md
    assert "인사평가에 쓰지 않는다" in md and "잘못된 경고" in md and "선제 개입" in md and "실무 관찰" in md


def test_cli_writes_outputs_and_refuses_existing(tmp_path):
    from scripts.ax_eval import main
    out = tmp_path / "run1"
    assert main(["--out", str(out), "--only", "S02,S10"]) == 0
    for name in ("result.json", "summary.md", "sheet.json", "key.json"):
        assert (out / name).exists()
    sheet = json.loads((out / "sheet.json").read_text(encoding="utf-8"))
    verdicts = tmp_path / "v.json"
    verdicts.write_text(json.dumps({sheet[0]["code"]: {"verdict": "pass", "by": "검토자"}}), encoding="utf-8")
    out2 = tmp_path / "run1_judged"
    assert main(["--out", str(out2), "--result", str(out / "result.json"), "--apply-verdicts", str(verdicts),
                 "--key", str(out / "key.json")]) == 0
    assert main(["--out", str(out)]) == 2
    # 단위 10 의 선임 검토 핵심(core.senior_review:review)이 들어왔으므로 평가 대상으로 실행된다.
    rc = tmp_path / "rc"
    assert main(["--out", str(rc), "--subject", "review_core", "--only", "S02,S05,S09,S10"]) == 0
    assert (rc / "result.json").exists()


def test_review_core_passes_its_b_scenes():
    """단위 10 검토 핵심이 S02 · S05 · S09a · S10a · S10b · S17j2 의 기대(수치 · 결함 · 철회 · 결정 · 질문 · 버튼)를 맞춘다.
    S18 은 결정 기록(단위 13) 몫이라 여기서는 보류(needs_recheck)까지만 본다."""
    from core.ax_eval.runner import run_eval
    from core.ax_eval.subjects import ReviewCoreSubject, load_review_core
    res = run_eval(ReviewCoreSubject(load_review_core()), stages=["senior_review"], seed=0, only=None)
    want = {("S02", "a"), ("S05", "a"), ("S09", "a"), ("S10", "a"), ("S10", "b"), ("S17", "j2")}
    runs = {(r["scene"], r["cid"]): r for r in res["runs"]}
    for key in want:
        r = runs[key]
        assert r["checks"], key
        assert all(c["ok"] for c in r["checks"]), (key, [c for c in r["checks"] if not c["ok"]])
        assert r["response"]["role"] == "B" and not r["calls"]
    s18 = runs[("S18", "a")]
    assert s18["response"]["decision"] == "needs_recheck"
    assert all(c["ok"] for c in s18["checks"] if c["key"] != "facts_required")
