"""Engine 4.16.0: 시험 결과 대조 — 기준 · 단위 · 시간축 (통합 실행계획안 08장 · 13장 LAB-01, ADR 068).

자료는 모두 합성이다. 「P17 제어 보드」 · 「점등 시간 3,000 ms ±50 ms」는 계획안의 가상 과제이고, 파형은 이 파일이 만든다.
"""
from __future__ import annotations

import csv
import hashlib
import io

import pytest
from fastapi.testclient import TestClient

from core import lab_compare as lc
from core.api_server import create_app
from core.lab_compare import FAIL, INDETERMINATE, PASS, LabConflict, LabStore

from .conftest import make_engine

P, BOARD = "p17", "P17 제어 보드"
LEAD, KIM = "lead@example.com", "kim@example.com"
H = {e: {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM)}
PLAN = {"test_no": "T03", "req_key": "R03", "title": "점등 시간", "board": BOARD, "board_rev": "B판", "channel": "LED_EN",
        "quantity": "pulse", "unit": "ms", "target": "3000", "lower": "2950", "upper": "3050", "vih": "2.0", "vil": "0.8", "level_unit": "V"}


def wave(pulses, *, end=4.0, step=0.001, unit="s", head=None, high=3.3, gap=None, swap=None, dup=False) -> bytes:
    """켜짐 구간 [(켜짐 s, 꺼짐 s 또는 None)] 을 가진 합성 CSV. 시간 열은 unit 으로 적는다."""
    scale = {"s": 1, "ms": 1e3, "us": 1e6}[unit]
    rows = [head or f"Time ({unit}),LED_EN (V)"]
    n = int(round(end / step))
    for i in range(n + 1):
        t = i * step
        if gap and gap[0] < t < gap[1]:
            continue
        on = any(a is not None and t >= a and (b is None or t < b) for a, b in pulses) or any(a is None and (b is None or t < b) for a, b in pulses)
        rows.append(f"{t * scale:.6f},{high if on else 0.0}")
        if dup and i == 10:
            rows.append(rows[-1])
    if swap:
        rows[swap], rows[swap + 1] = rows[swap + 1], rows[swap]
    return ("\n".join(rows) + "\n").encode()


@pytest.fixture
def store(settings):
    settings.ensure_dirs()
    return LabStore(settings.db_path, settings.workspace_dir)


def approved(store, **over):
    p = store.save_plan(P, {**PLAN, **over}, KIM)
    return store.approve(P, p["id"], p["print"], LEAD)


def measure(store, plan, data, sample="B-01", **kw):
    up = store.upload(P, f"{sample}.csv", data, KIM)
    pv = store.preview(P, plan, up["sha256"])
    return store.run(P, plan, up["sha256"], pv["layout"], {"sample_id": sample}, KIM, **kw)


# ================================================================ 08장 5절: 같은 요구에서 나온 세 가지 결과
def test_three_samples_are_pass_fail_and_indeterminate_and_never_averaged(store):
    plan = approved(store)
    b1 = measure(store, plan, wave([(0.5, 3.512)]), "B-01")
    b2 = measure(store, plan, wave([(0.5, 3.582)]), "B-02")
    b3 = measure(store, plan, wave([(0.5, None)]), "B-03")
    assert (b1["verdict"], b1["value"], b1["diff"], b1["diff_pct"]) == (PASS, 3012.0, 12.0, 0.4)
    assert (b2["verdict"], b2["value"], b2["outside"]) == (FAIL, 3082.0, 32.0) and b2["diff_pct"] == pytest.approx(2.7333, abs=1e-4)
    assert b2["next_action"] == "허용 상한보다 32 ms 큼. 시간 기준과 빌드 확인"
    assert b3["verdict"] == INDETERMINATE and b3["value"] is None and b3["reasons"] == ["EDGE_MISSING"]
    assert b3["next_action"] == "측정 구간과 채널을 다시 확인" and b1["next_action"] == ""
    assert lc.title_line("점등 시간", store.latest(P, plan["id"])) == "점등 시간 3건 중 통과 1·실패 1·미판정 1"


def test_seconds_and_milliseconds_give_the_same_verdict(store):
    """08장 7절: 같은 결과를 초와 밀리초로 읽어도 판정이 같다. 기준 단위를 s 로 적어도 같다."""
    ms_plan = approved(store)
    s_plan = approved(store, test_no="T03s", unit="s", target="3", lower="2.95", upper="3.05")
    for unit in ("s", "ms", "us"):
        data = wave([(0.5, 3.582)], unit=unit)
        a, b = measure(store, ms_plan, data, f"B-02-{unit}"), measure(store, s_plan, data, f"B-02-{unit}")
        assert a["verdict"] == b["verdict"] == FAIL and a["value"] == pytest.approx(3082.0) and b["value"] == pytest.approx(3.082)


# ================================================================ 시간축: 단위 · 순서 · 간격 · 끊김
def test_a_time_unit_is_never_guessed(store):
    plan = approved(store)
    bare = wave([(0.5, 3.512)], head="Time,LED_EN (V)")
    got = measure(store, plan, bare, "B-01")
    assert got["verdict"] == INDETERMINATE and "TIME_UNIT_UNKNOWN" in got["reasons"] and got["value"] is None
    told = approved(store, test_no="T03b", time_unit="s")
    assert measure(store, told, bare, "B-01")["verdict"] == PASS
    clash = approved(store, test_no="T03c", time_unit="ms")
    assert measure(store, clash, wave([(0.5, 3.512)]), "B-01")["reasons"][0] == "TIME_UNIT_CONFLICT"  # 열 제목은 s, 설계는 ms


def test_coarse_sampling_order_breaks_and_duplicates_are_not_trusted(store):
    plan = approved(store)
    coarse = measure(store, plan, wave([(0.5, 3.512)], step=0.02), "B-01")  # 20 ms 간격 > 허용 폭 100 ms 의 1/10
    assert coarse["verdict"] == INDETERMINATE and coarse["verdict_computed"] == PASS and "TIME_RESOLUTION" in coarse["reasons"]
    assert coarse["inspect"]["step"] == pytest.approx(20.0) and coarse["inspect"]["step_limit"] == pytest.approx(10.0)
    assert "TIME_ORDER" in measure(store, plan, wave([(0.5, 3.512)], swap=100), "B-01x")["reasons"]
    assert "TIME_DUPLICATE" in measure(store, plan, wave([(0.5, 3.512)], dup=True), "B-01y")["reasons"]


def test_a_gap_makes_only_that_repeat_indeterminate_and_a_failure_still_wins(store):
    plan = approved(store)
    gap_only = measure(store, plan, wave([(0.2, 3.212)], end=8.0, gap=(1.0, 1.4)), "B-04")
    assert gap_only["verdict"] == INDETERMINATE and gap_only["repeats"][0]["reason"] == "GAP_IN_PULSE"
    both = measure(store, plan, wave([(0.2, 3.212), (4.0, 7.2)], end=8.0, gap=(1.0, 1.4)), "B-05")
    assert [r["verdict"] for r in both["repeats"]] == [INDETERMINATE, FAIL] and both["verdict"] == FAIL  # 필수 실패가 우선
    assert both["value"] == pytest.approx(3200.0)


def test_a_signal_already_on_when_recording_starts_is_a_missing_edge(store):
    plan = approved(store)
    got = measure(store, plan, wave([(None, 1.0), (1.5, 4.512)], end=5.0), "B-06")
    assert [r["reason"] for r in got["repeats"]] == ["EDGE_MISSING", ""] and got["verdict"] == INDETERMINATE
    flat = measure(store, plan, wave([]), "B-07")
    assert flat["reasons"] == ["NO_PULSE"] and flat["verdict"] == INDETERMINATE


def test_saturation_and_threshold_units(store):
    rail = approved(store, rail_hi="3.3")
    assert "SATURATED" in measure(store, rail, wave([(0.5, 3.512)]), "B-01")["reasons"]
    mv = approved(store, test_no="T03m", vih="2000", vil="800", level_unit="mV")  # 문턱값을 mV 로 적어도 채널 V 와 맞춘다
    assert measure(store, mv, wave([(0.5, 3.512)]), "B-01")["verdict"] == PASS
    amp = approved(store, test_no="T03a", vih="2", vil="1", level_unit="mA")
    assert "LEVEL_UNIT_INCOMPATIBLE" in measure(store, amp, wave([(0.5, 3.512)]), "B-01")["reasons"]


def test_level_quantity_reports_the_value_that_decides():
    plan = lc.clean_plan({**PLAN, "test_no": "T05", "title": "대기 전압", "quantity": "level", "unit": "V", "target": "3.3", "lower": "3.2", "upper": "3.4"})
    got = lc.measure(["Time (s)", "LED_EN (V)"], {"Time (s)": [0, 0.01, 0.02], "LED_EN (V)": [3.25, 3.31, 3.45]}, plan, limits_approved=True)
    assert got["verdict"] == FAIL and got["value"] == pytest.approx(3.45)


# ================================================================ 기준 동결 · 열 구성 확인 · 다시 계산하지 않음
def test_unapproved_limits_give_a_computed_result_but_no_verdict(store):
    draft = store.save_plan(P, PLAN, KIM)
    got = measure(store, draft, wave([(0.5, 3.582)]), "B-02")
    assert got["verdict"] == INDETERMINATE and got["verdict_computed"] == FAIL and "LIMITS_NOT_APPROVED" in got["reasons"]
    assert got["next_action"] == "검토자가 측정 설계를 승인"


def test_an_approved_plan_is_frozen_and_changes_need_a_new_version(store):
    plan = approved(store)
    with pytest.raises(LabConflict):
        store.save_plan(P, {**PLAN, "upper": "3100"}, KIM, plan_id=plan["id"])
    with pytest.raises(LabConflict):
        store.save_plan(P, PLAN, KIM)  # 같은 시험 번호를 새로 열지 않는다
    v2 = store.save_plan(P, {**PLAN, "upper": "3100"}, KIM, from_id=plan["id"], reason="상한 재검토")
    assert (v2["seq"], v2["status"], v2["parent_id"]) == (2, "draft", plan["id"]) and v2["print"] != plan["print"]
    with pytest.raises(LabConflict, match="바뀌었습니다"):
        store.approve(P, v2["id"], plan["print"], LEAD)  # 본 것과 다른 기준은 승인하지 않는다


def test_column_layout_must_be_confirmed_and_identical_runs_are_reused(store):
    plan = approved(store)
    up = store.upload(P, "B-01.csv", wave([(0.5, 3.512)]), KIM)
    other = store.upload(P, "B-01b.csv", wave([(0.5, 3.512)], head="time (s),LED (V),extra"), KIM)
    pv = store.preview(P, plan, up["sha256"])
    assert pv["ready"] and pv["sample_rows"][0] == ["Time (s)", "LED_EN (V)"] and pv["inspect"]["time_unit"] == "s"
    with pytest.raises(LabConflict, match="열 구성"):
        store.run(P, plan, other["sha256"], pv["layout"], {"sample_id": "B-01"}, KIM)
    first = store.run(P, plan, up["sha256"], pv["layout"], {"sample_id": "B-01"}, KIM)
    again = store.run(P, plan, up["sha256"], pv["layout"], {"sample_id": "B-01"}, KIM)
    assert again["reused"] and again["id"] == first["id"] and len(store.results(P)) == 1
    assert store.upload(P, "copy.csv", wave([(0.5, 3.512)]), KIM)["duplicate"]


def test_raw_file_is_kept_byte_for_byte_and_derived_files_say_what_was_done(store):
    plan = approved(store)
    data = wave([(0.5, 3.512)], unit="ms")
    got = measure(store, plan, data, "B-01")
    raw = store.file_path(P, got, "raw").read_bytes()
    assert raw == data and got["files"]["raw"]["sha256"] == hashlib.sha256(data).hexdigest()
    derived = store.file_path(P, got, "derived").read_text(encoding="utf-8").splitlines()
    assert "ms → s 로 환산" in derived[0] and "보간은 하지 않았다" in derived[0] and derived[1] == "time_s,LED_EN (V)"
    table = list(csv.reader(io.StringIO(store.file_path(P, got, "table").read_text(encoding="utf-8-sig"))))
    assert table[0][2] == "측정값(ms)" and table[1][2] == "3012" and table[1][5] == "통과"
    assert got["wave"]["t"] and len(got["wave"]["t"]) <= 2 * lc.WAVE_POINTS and [e["edge"] for e in got["wave"]["edges"]] == ["rise", "fall"]
    with pytest.raises(Exception):  # 결과는 고치거나 지우지 않는다
        from contextlib import closing

        from core.db_utils import connect
        with closing(connect(store._db)) as conn, conn:
            conn.execute("DELETE FROM lab_results")


def test_handoff_counts_only_passed_acceptance_results():
    base = {"test_no": "T03", "req_key": "R03", "sample_id": "B-01", "value": 3012.0, "unit": "ms", "owner": KIM, "next_action": "", "share": "team",
            "created_at": "2026-12-29T00:00:00+00:00"}
    rows = [lc.handoff({**base, "id": f"r{i}", "verdict": v, "purpose": p}) for i, (v, p) in
            enumerate(((PASS, "acceptance"), (FAIL, "acceptance"), (INDETERMINATE, "acceptance"), (PASS, "comparison")))]
    assert [r["counts_toward_done"] for r in rows] == [True, False, False, False]
    assert set(rows[0]) == {"result_id", "test_no", "req_key", "sample_id", "value", "unit", "verdict", "verdict_label", "purpose", "owner",
                            "next_action", "share", "counts_toward_done", "at"}


def test_plan_input_is_checked():
    for bad, word in (({"unit": "furlong"}, "기준 단위"), ({"lower": "", "upper": ""}, "하한이나 상한"), ({"lower": "3100"}, "하한이 상한"),
                      ({"vih": ""}, "문턱값"), ({"unit": "V"}, "시간"), ({"time_unit": "min"}, "시간 열 단위"), ({"hex_sha256": "abc"}, "SHA-256")):
        with pytest.raises(ValueError, match=word):
            lc.clean_plan({**PLAN, **bad})


# ================================================================ 서버 주소: 대상 대조 · 기준 변경 · 권한 · 공유 등급
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="시험 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="김시험", role="member", discipline="hw")
    engine.bb.get_project(P, "합성 과제")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def ok(res, code=200):
    assert res.status_code == code, f"{res.status_code} {res.text[:300]}"
    return res.json()


U = f"/api/projects/{P}/lab"


def requirement(client, value="3000 ms", rev="B판", base=None, reason=""):
    bs = client.engine.baselines
    b = bs.open(P, BOARD, rev, KIM, from_id=base or "", reason=reason)
    bs.put_item(P, b["id"], "R03", {"kind": "requirement", "title": "LED 점등 시간", "fields": {"value": value, "tolerance": "±50 ms"}, "new": not base}, KIM)
    return bs.approve(P, b["id"], bs.review(bs.get(P, b["id"]))["fingerprint"], LEAD, "lead", note="합성 시험")


def api_plan(client, **over):
    p = ok(client.post(f"{U}/plans", headers=H[KIM], json={"plan": {**PLAN, **over}}))
    return ok(client.post(f"{U}/plans/{p['id']}/approve", headers=H[LEAD], json={"print": p["print"]}))


def api_run(client, plan, data, sample, code=200, **body):
    up = ok(client.post(f"{U}/uploads", headers=H[KIM], files={"file": (f"{sample['sample_id']}.csv", data)}))
    pv = ok(client.post(f"{U}/plans/{plan['id']}/preview", headers=H[KIM], json={"upload": up["sha256"]}))
    return ok(client.post(f"{U}/plans/{plan['id']}/runs", headers=H[KIM], json={"upload": up["sha256"], "layout": pv["layout"], "sample": sample, **body}), code)


def test_plans_bind_the_baseline_requirement_and_a_later_change_makes_results_stale(client):
    base = requirement(client)
    home = ok(client.get(U, headers=H[KIM]))
    assert [(r["key"], r["value"], r["tolerance"]) for r in home["requirements"]] == [("R03", "3000 ms", "±50 ms")]
    plan = api_plan(client)
    assert plan["body"]["baseline_id"] == base["id"] and plan["body"]["req_print"] and "3000 ms" in plan["body"]["req_text"]
    sample = {"sample_id": "B-01", "board": BOARD, "board_rev": "B판"}
    assert api_run(client, plan, wave([(0.5, 3.512)]), sample)["verdict"] == PASS
    requirement(client, "2800 ms", base=base["id"], reason="점등 시간 요구 변경")
    stale = api_run(client, plan, wave([(0.5, 3.513)]), sample)
    assert stale["verdict"] == INDETERMINATE and "CRITERIA_STALE" in stale["reasons"] and stale["verdict_computed"] == PASS
    assert next(p for p in ok(client.get(U, headers=H[KIM]))["plans"] if p["id"] == plan["id"])["stale"]


def test_a_sample_of_another_board_revision_is_comparison_only(client):
    plan = api_plan(client)
    cmp_ = api_run(client, plan, wave([(0.5, 3.512)]), {"sample_id": "A-01", "board": BOARD, "board_rev": "A판"})
    assert cmp_["purpose"] == "comparison" and cmp_["verdict"] == PASS and cmp_["next_action"].startswith("합격 판정에는")
    unknown = api_run(client, plan, wave([(0.5, 3.513)]), {"sample_id": "X-01"})  # 판본을 적지 않은 시료도 합격 판정에 넣지 않는다
    assert unknown["purpose"] == "comparison"
    home = ok(client.get(U, headers=H[KIM]))
    assert home["plans"][0]["summary"] == "점등 시간 0건 중 통과 0·실패 0·미판정 0 (비교용 2건 별도)"
    done = ok(client.get(f"{U}/handoff", headers=H[KIM]))
    assert done["done"] == 0 and all(not r["counts_toward_done"] for r in done["items"])


class FakeFlash:
    """보드 기록 이력(ADR 065)의 대역. 결과를 모르는 기록 하나와 검증된 기록 하나."""
    HEX = "ab" * 32

    def job(self, jid, pid=""):
        state = {"J-ok": "verified", "J-unknown": "unknown"}.get(jid)
        return None if not state else {"id": jid, "board": BOARD, "rev": "B판", "hex_id": "h1", "state": state, "attempt": "a1", "behavior": ""}

    def hex_row(self, hid, pid=""):
        return {"id": hid, "sha256": self.HEX}


def test_the_board_write_record_decides_board_hex_and_verification(client):
    client.app.state.fw_flash = FakeFlash()
    plan = api_plan(client, hex_sha256=FakeFlash.HEX)
    good = api_run(client, plan, wave([(0.5, 3.512)]), {"sample_id": "B-01", "flash_job": "J-ok"})
    assert good["purpose"] == "acceptance" and good["verdict"] == PASS and good["sample"]["source"] == "보드 기록 이력"
    assert good["sample"]["hex_sha256"] == FakeFlash.HEX and good["sample"]["board_rev"] == "B판"
    unsure = api_run(client, plan, wave([(0.5, 3.513)]), {"sample_id": "B-02", "flash_job": "J-unknown"})
    assert unsure["verdict"] == INDETERMINATE and "WRITE_NOT_VERIFIED" in unsure["reasons"]
    lied = api_run(client, plan, wave([(0.5, 3.514)]), {"sample_id": "B-03", "flash_job": "J-ok", "board_rev": "A판"})
    assert "WRITE_OTHER_BOARD" in lied["reasons"] and lied["sample"]["board_rev"] == "B판"
    typed = api_run(client, plan, wave([(0.5, 3.515)]), {"sample_id": "B-04", "board": BOARD, "board_rev": "B판", "hex_sha256": "cd" * 32})
    assert typed["purpose"] == "comparison"  # 설계의 HEX 와 다른 시료
    api_run(client, plan, wave([(0.5, 3.516)]), {"sample_id": "B-05", "flash_job": "J-none"}, code=404)


def test_rights_and_lead_only_results(client):
    plan = api_plan(client)
    secret = api_run(client, plan, wave([(0.5, 3.512)]), {"sample_id": "B-01", "board": BOARD, "board_rev": "B판"}, share="lead_only")
    assert ok(client.get(f"{U}/results/{secret['id']}", headers=H[LEAD]))["id"] == secret["id"]
    assert client.get(f"{U}/results/{secret['id']}", headers=H[KIM]).status_code == 404
    assert client.get(f"{U}/results/{secret['id']}/files/raw", headers=H[KIM]).status_code == 404
    assert ok(client.get(U, headers=H[KIM]))["plans"][0]["latest"] == []
    raw = client.get(f"{U}/results/{secret['id']}/files/raw", headers=H[LEAD])
    assert raw.status_code == 200 and raw.content.startswith(b"Time (s)")
    draft = ok(client.post(f"{U}/plans", headers=H[KIM], json={"plan": {**PLAN, "test_no": "T04"}}))
    assert client.post(f"{U}/plans/{draft['id']}/approve", headers=H[KIM], json={"print": draft["print"]}).status_code == 403
    ok(client.put("/api/admin/permissions", headers=H[LEAD], json={"member": {"edit_project_plans": False}}))
    assert client.post(f"{U}/uploads", headers=H[KIM], files={"file": ("x.csv", b"t,v\n0,1\n")}).status_code == 403
