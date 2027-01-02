"""Platform 4.100.0 · Engine 4.36.0: 개인 업무 이력 학습과 추천 비교 (RD-AX 5.0 작업 단위 24, ADR 102).

완료 조건(통합개발기준 4.1 단위 24 행): 비교 기록에서 이후 기간 이득이 확인되기 전 실제 순위 불변, 동의 철회 · 삭제 뒤 재사용 0.
기준: 통합설계안 v1.2 29장 · 30.3 ⑤, 통합개발기준 2.12 · 2.7. 계정 · 보고 · 노출 기록은 모두 지어낸 것이다.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from core import history_learning as hl
from core.api_server import create_app
from core.copilot_policy_v2 import PRIOR, params
from core.history_learning import HistoryStore, Refused, interpret_edit, resolve_expression, summarize
from core.rollout import SWITCHES
from core.work_calendar import KST

from .conftest import make_engine
from .test_platform_4940_weekly_links import FRI, THU_16, _draft  # noqa: F401
from .test_platform_4940_weekly_links import engine as weekly_engine  # noqa: F401 — 15 의 합성 주간보고

A, B = "acct_a", "acct_b"
LEAD, KIM, LEE = "lead@example.com", "kim@example.com", "lee@example.com"


def H(email: str) -> dict[str, str]:
    return {"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": email}


class Clock:
    def __init__(self, start: datetime):
        self.t = start

    def __call__(self) -> str:
        return self.t.isoformat(timespec="seconds")

    def go(self, **kw) -> None:
        self.t += timedelta(**kw)


@pytest.fixture
def clock():
    return Clock(datetime(2027, 1, 4, 0, 0, tzinfo=timezone.utc))


@pytest.fixture
def store(tmp_path, clock):
    return HistoryStore(tmp_path / "hl.db", clock=clock)


# ================================================================ 수정 해석 (29.2 ②)
def classes(before: str, after: str) -> list[list[str]]:
    return [p["classes"] for p in interpret_edit(before, after)]


def test_status_word_fix_is_a_work_condition_not_a_style():
    """29.3 첫 주: 「완료」 → 「측정 예정」은 업무 조건 정정이다. 「완료라는 표현을 싫어함」으로 배우지 않는다."""
    parts = interpret_edit("- 하우징 누설 시험 완료", "- 하우징 누설 시험 측정 예정")
    assert [p["classes"] for p in parts] == [["condition"]] and not parts[0]["pure_format"]
    assert summarize(parts)["format_signatures"] == []


def test_each_reason_is_separated_and_unknown_stays_unknown():
    assert classes("- 대기 전류 0.50 mA 확인", "- 대기 전류 0.80 mA 확인") == [["number"]]
    assert classes("- 1월 7일 회의", "- 1월 9일 회의") == [["timing"]]
    assert classes("- 시료 정리 담당: 김연구", "- 시료 정리 담당: 박설계") == [["owner"]]
    assert classes("- 회로 검토", "- 하우징 색상 논의") == [["unknown"]]
    assert classes("- 시료 측정", "- 시료 측정\n- 기구 도면 회신") == [["unknown"]]       # 내용 추가는 미상
    mixed = interpret_edit("- 대기 전류 0.50 mA 확인했습니다", "- 대기 전류 0.80 mA 확인함")
    assert mixed[0]["classes"] == ["format", "number"] and not mixed[0]["pure_format"]   # 수치가 섞이면 선호 근거가 아니다
    assert interpret_edit("같은 글", "같은 글") == []
    for p in interpret_edit("- 측정 완료", "- 측정 예정"):
        assert set(p) == {"classes", "labels", "signatures", "pure_format", "had_before", "has_after"}  # 본문을 돌려주지 않는다


def test_format_only_edits_get_signatures():
    assert interpret_edit("- 측정을 마쳤습니다", "- 측정을 마쳤음")[0]["signatures"] == ["terse_ending"]
    assert interpret_edit("- 도면 회신", "• 도면 회신")[0]["signatures"] == ["bullet:•"]
    table = interpret_edit("| 항목 | 값 |\n| 대기 | 0.50 |", "| 항목 | 값 | 단위 |\n| 대기 | 0.50 | mA |")
    assert [p["signatures"] for p in table] == [["unit_column"], ["unit_column"]] and all(p["pure_format"] for p in table)
    head = interpret_edit("- 시료 측정\n- 다음 주 조립", "실적:\n- 시료 측정\n계획:\n- 다음 주 조립")
    assert [p["signatures"] for p in head] == [["heading_split"], ["heading_split"]]
    assert interpret_edit("- A 측정\n- B 조립", "- B 조립\n- A 측정")[0]["signatures"] == ["line_order"]


def test_expression_order_and_official_facts_are_not_decided_here():
    got = resolve_expression({"now": "표 없이", "work": "표", "kind": "단위 열", "common": "짧게", "default": "기본"})
    assert got["from"] == "now" and got["overridden"] == ["work", "kind", "common", "default"]
    assert resolve_expression({"kind": "단위 열", "default": "기본"})["label"] == "업무 유형 설정"
    assert resolve_expression({})["value"] is None


# ================================================================ 기억 후보 (29.2 ③)
UNIT_BEFORE = "| 항목 | 값 |\n| 대기 | 0.50 |"
UNIT_AFTER = "| 항목 | 값 | 단위 |\n| 대기 | 0.50 | mA |"


def submit(s: HistoryStore, owner: str, n: int, *, unit: bool = True, week: str = "", branch: str = "", autosave: bool = False,
           retry: bool = False, before: str = UNIT_BEFORE, after: str = UNIT_AFTER) -> dict:
    work = f"weekly:w{n}:item"
    wk = week or f"2027-01-{n:02d}"
    s.record(owner, work_id=work, stage="proposal", output_kind="weekly_report", week=wk)
    s.record(owner, work_id=work, stage="edit", output_kind="weekly_report", week=wk,
             before=before, after=after if unit else before + "\n- 다른 줄")
    return s.record(owner, work_id=work, stage="save", output_kind="weekly_report", week=wk, final_ref=f"{work}:v{branch or 1}",
                    autosave=autosave, retry=retry)


def test_nothing_is_kept_without_consent(store):
    got = submit(store, A, 1)
    assert got == {"recorded": False, "why": "consent_off"}
    with closing(sqlite3.connect(store._db)) as c:
        assert c.execute("SELECT count(*) FROM hl_events").fetchone()[0] == 0
    assert store.next_ask(A) is None and store.candidates(A) == []


def test_three_of_last_four_distinct_finals_make_one_private_candidate(store, clock):
    store.set_consent(A, "behavior", True)
    for n in (1, 2, 3):
        clock.go(days=7)
        assert "ask" not in submit(store, A, n)                      # 최종본 4건이 모이기 전에는 묻지 않는다
    clock.go(days=7)
    got = submit(store, A, 4, unit=False)                             # 4건 중 3건
    ask = got["ask"]
    assert ask["signature"] == "unit_column" and ask["question"] == "다음 주간보고에도 표에 단위 열을 둘까요?"
    assert ask["evidence"] == 3 and ask["state"] == "asked" and "4건 중 3건" in ask["because"]
    assert store.next_ask(A)["id"] == ask["id"] and store.next_ask(A) is None   # 작업을 마칠 때 한 번만
    assert store.candidates(B) == []                                  # 다른 계정에는 없다
    clock.go(days=7)
    assert "ask" not in submit(store, A, 5)                           # 같은 후보를 다시 만들지 않는다


def test_autosave_retry_and_same_week_branches_are_not_separate_cases(store, clock):
    store.set_consent(A, "behavior", True)
    submit(store, A, 1)
    submit(store, A, 2, autosave=True)
    submit(store, A, 3, retry=True)
    clock.go(days=1)
    submit(store, A, 4, week="2027-01-04")
    clock.go(seconds=30)
    got = submit(store, A, 4, week="2027-01-04", branch="2")         # 같은 작업 · 같은 주의 다른 갈래
    assert "ask" not in got and store.candidates(A) == []


def test_condition_fixes_never_become_a_preference(store, clock):
    store.set_consent(A, "behavior", True)
    for n in range(1, 6):
        clock.go(days=7)
        got = submit(store, A, n, before="- 누설 시험 완료", after="- 누설 시험 측정 예정")
        assert "ask" not in got
    assert store.candidates(A) == []


def test_answers_apply_once_later_discard(store, clock):
    store.set_consent(A, "behavior", True)
    taught = []
    for n in range(1, 5):
        clock.go(days=7)
        got = submit(store, A, n)
    cid = got["ask"]["id"]
    later = store.answer(A, cid, "later")
    assert later["state"] == "later"
    assert store.next_ask(A) is None                                  # 나중에 = 지정 시각까지 보류
    clock.go(days=8)
    assert store.next_ask(A)["id"] == cid and store.next_ask(A) is None
    done = store.answer(A, cid, "apply", teach=lambda owner, text: taught.append((owner, text)) or "mem_1")
    assert taught == [(A, "주간보고에서는 표에 단위 열을 둔다")] and done["state"] == "confirmed" and done["memory_id"] == "mem_1"
    with pytest.raises(Refused) as e:
        store.answer(A, cid, "discard")
    assert e.value.status == 409


def test_unanswered_candidate_is_not_promoted_and_after_30_days_is_offered_for_discard(store, clock):
    store.set_consent(A, "behavior", True)
    for n in range(1, 5):
        clock.go(days=7)
        submit(store, A, n)
    clock.go(days=31)
    (c,) = store.candidates(A)
    assert c["state"] == "stale" and c["memory_id"] == ""            # 폐기 제안. 지우지도 올리지도 않는다
    assert store.answer(A, c["id"], "discard")["state"] == "declined"


def test_withdrawal_deletes_and_nothing_is_reused_after_consent_again(store, clock):
    """완료 조건: 동의 철회 · 삭제 뒤 재사용 0."""
    store.set_consent(A, "behavior", True)
    for n in range(1, 4):
        clock.go(days=7)
        submit(store, A, n)
    store.add_case(A, kind="review", text="대기 구간 전체 평균을 먼저 확인한다", work_kind="report", verified=True)
    rev = store.rev(A)
    out = store.set_consent(A, "behavior", False)
    assert out["removed"]["events"] == 9 and out["removed"]["cases"] == 1 and out["rev"] > rev
    assert store.recall(A, "대기 구간 평균")["cases"] == [] and store.chain(A, "weekly:w1:item") == []
    store.set_consent(A, "behavior", True)
    clock.go(days=7)
    assert "ask" not in submit(store, A, 4)                           # 지운 3건이 되살아나 4건 중 3건을 채우지 않는다
    assert store.recall(A, "대기 구간 평균")["cases"] == []
    store.forget_all(A)
    assert not any(v["on"] for v in store.consent(A).values())


# ================================================================ 검색 (29.2 ④)
def test_recall_filters_limits_and_orders(store, clock):
    store.set_consent(A, "behavior", True)
    store.set_consent(B, "behavior", True)
    add = store.add_case
    old = add(A, kind="review", text="배터리 검토는 대기 구간 전체 평균 전류를 먼저 확인한다", work_kind="report")
    clock.go(hours=1)
    ver = add(A, kind="review", text="배터리 검토에서 대기 구간 전체 평균을 확인하는 절차", work_kind="report", verified=True,
              source_ref="p17:review:12")
    add(A, kind="review", text="배터리 검토에서 대기 구간 전체 평균을 확인하는 절차", work_kind="report")   # 같은 내용의 사본
    add(A, kind="counter", text="배터리 대기 평균만 보면 펄스 구간 피크를 놓친다", work_kind="report")
    add(A, kind="counter", text="배터리 대기 평균에서 온도 조건을 빼면 안 맞는다", work_kind="report")
    add(A, kind="review", text="배터리 대기 평균 절차 메일 버전", work_kind="mail")
    add(B, kind="review", text="배터리 대기 평균 확인은 남의 기록", work_kind="report")
    got = store.recall(A, "배터리 대기 평균 확인", work_kind="report", official=[{"id": f"o{i}"} for i in range(6)])
    assert len(got["official"]) == 6                                  # 공식 근거에는 개수 제한이 없다
    kinds = [c["kind"] for c in got["cases"]]
    assert kinds == ["review", "counter"]                             # 검토 1 · 반례 1 이내(서식 사례는 없어 비움)
    assert got["cases"][0]["id"] == ver["id"]                         # 검증된 것 먼저
    why = {x["why"] for x in got["left_out"]}
    assert {"다른 업무 종류", "같은 내용의 사본", "첫 시범 개수 제한"} <= why
    assert "남의 기록" not in json.dumps(got, ensure_ascii=False)
    assert "수치와 합격 여부는 현재 원본으로" in got["cases"][0]["carry"]
    exact = store.recall(A, "전혀 다른 말", exact_ref="p17:review:12")
    assert exact["cases"][0]["id"] == ver["id"] and exact["cases"][0]["match"] == "exact"
    assert store.recall(A, "하우징 색상 취향", work_kind="report")["cases"] == []      # 관련 사례가 없으면 비운다
    # 시간 분할: 평가 대상 최종본과 그 뒤 기록은 섞지 않는다 · 이번만 제외
    split = store.recall(A, "배터리 대기 평균 확인", work_kind="report", as_of=ver["created_at"], exclude_refs=["p17:review:12"])
    assert ver["id"] not in [c["id"] for c in split["cases"]] and split["cases"][0]["id"] == old["id"]
    skip = store.recall(A, "배터리 대기 평균 확인", work_kind="report", exclude_ids=[ver["id"]])
    assert skip["cases"][0]["id"] != ver["id"]


def test_case_keeps_no_measured_values(store):
    store.set_consent(A, "behavior", True)
    with pytest.raises(Refused) as e:
        store.add_case(A, kind="review", text="기존 시료의 대기 전류 0.50 mA 면 합격")
    assert e.value.code == "case_value"
    with pytest.raises(Refused):
        store.add_case(B, kind="review", text="동의 없이 남기기")


# ================================================================ 추천 비교 (2.7 · 29.5)
class Impressions:
    """코파일럿 노출 기록 표만 가진 합성 저장소(ProactiveStore 의 _rows 와 같은 모양)."""

    def __init__(self, path: Path):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript((Path(hl.__file__).with_name("copilot_schema.sql")).read_text(encoding="utf8"))

    def _rows(self, sql, args=()):
        return [dict(r) for r in self.conn.execute(sql, tuple(args)).fetchall()]

    def add(self, email, ts, req, pos, x, p, y, ranker="v1", prop=1.0):
        iid = f"i{req}{pos}"
        self.conn.execute("INSERT INTO copilot_impressions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (iid, email, req, ts, "panel", pos, "k", "stage_prep", "", ranker, "0", prop, 0, 0, json.dumps(x), p, 1, p, 1, "{}"))
        self.conn.execute("INSERT INTO copilot_outcomes VALUES (?,?,?,?)", (iid, ts, "executed" if y else "dismissed", 1.0))
        self.conn.commit()


def synth(imp: Impressions, email: str, start: datetime, days: int, *, flip: bool = False, per_day: int = 4, seed: int = 3):
    """이 사람은 「현재 과제」(18번 특성) 제안만 실행한다. 당시 정책 예측은 0.3 으로 고르다."""
    rng = np.random.default_rng(seed)
    n = 0
    for d in range(days):
        for k in range(per_day):
            ts = (start + timedelta(days=d, hours=k)).isoformat()
            req = f"{email[:3]}{start:%m%d}_{d}_{k}_{n}"
            n += 1
            hot = int(rng.integers(3))
            for pos in range(3):
                x = [1.0] + [0.0] * (len(PRIOR) - 1)
                x[18] = 1.0 if pos == hot else 0.0
                y = int((pos == hot) != flip)
                imp.add(email, ts, req, pos + 1, x, 0.3, y)


def test_compare_needs_consent_and_is_comparison_only(store, tmp_path, clock):
    imp = Impressions(tmp_path / "imp.db")
    with pytest.raises(Refused) as e:
        store.compare(A, KIM, imp, prior=PRIOR)
    assert e.value.code == "consent_off"
    clock.t = datetime(2026, 12, 1, tzinfo=timezone.utc)
    store.set_consent(A, "ranking", True)
    now = datetime(2027, 1, 2, 12, tzinfo=KST)
    synth(imp, KIM, datetime(2026, 11, 1, tzinfo=KST), 25, flip=True, seed=1)   # 동의 전 기록(반대 성향)은 쓰지 않는다
    synth(imp, LEE, datetime(2026, 12, 2, tzinfo=KST), 30, flip=True, seed=2)   # 다른 사람 기록도 쓰지 않는다
    synth(imp, KIM, datetime(2026, 12, 2, tzinfo=KST), 30)
    got = store.compare(A, KIM, imp, prior=PRIOR, now=now, policy_vars={"fixed": {"swap": 0.2, "explore": 0.0}})
    assert got["verdict"] == "gain" and got["applied"] is False and "바뀌지 않았습니다" in got["note"]
    assert got["prep_n"] >= hl.MIN_PREP and got["eval_n"] >= hl.MIN_EVAL
    assert got["prep_n"] + got["eval_n"] == 30 * 4 * 3                 # 동의 뒤 · 본인 기록만
    assert got["personal"]["top_hit"] >= got["baseline"]["top_hit"] and got["personal"]["logloss"] < got["baseline"]["logloss"]
    assert got["policy"]["fixed"] == {"swap": 0.2, "explore": 0.0}
    n_before = len(imp._rows("SELECT * FROM copilot_model_params"))
    assert n_before == 0                                              # 실제 순위가 읽는 계수 표는 그대로(비어 있음)
    assert store.comparisons(A)[0]["id"] == got["id"]
    assert store.set_consent(A, "ranking", False)["removed"]["comparisons"] == 1   # 철회 → 비교 기록 삭제
    assert store.comparisons(A) == []


def test_compare_small_or_worse_keeps_base_order(store, tmp_path, clock):
    imp = Impressions(tmp_path / "imp.db")
    clock.t = datetime(2026, 12, 1, tzinfo=timezone.utc)
    store.set_consent(A, "ranking", True)
    synth(imp, KIM, datetime(2026, 12, 20, tzinfo=KST), 3)
    small = store.compare(A, KIM, imp, prior=PRIOR, now=datetime(2027, 1, 2, 12, tzinfo=KST))
    assert small["verdict"] == "insufficient" and "기본 순위 유지" in small["verdict_label"]
    rows = [{"ts": f"2026-12-{d:02d}T10:00", "request_id": f"r{d}_{i}", "position": i % 3 + 1,
             "features": [1.0] + [0.0] * (len(PRIOR) - 1), "p_accept": 0.9 if i % 3 == 0 else 0.05, "y": int(i % 3 == 0)}
            for d in range(1, 31) for i in range(3)]
    worse = hl.compare_rows(rows, split_at="2026-12-20", prior=PRIOR)   # 당시 정책이 이미 정확하다 → 개인 순위가 못 따라간다
    assert worse["verdict"] in ("worse", "no_gain") and worse["applied"] is False


# ================================================================ 주소 · 운영 스위치
@pytest.fixture
def client(settings):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    engine = make_engine(settings)
    engine.ops.upsert_user(LEAD, display_name="가상 팀장", role="lead", discipline="lead")
    engine.ops.upsert_user(KIM, display_name="가상 김", role="member", discipline="hw")
    engine.ops.upsert_user(LEE, display_name="가상 이", role="member", discipline="me")
    with TestClient(create_app(engine)) as c:
        c.engine = engine
        yield c


def test_default_is_pilot_only_and_nobody_changes_on_merge(client):
    c = client
    assert SWITCHES["history_learning"].default == "pilot" and c.engine.rollout.state("history_learning") == "pilot"
    mine = c.get("/api/me/history-learning", headers=H(KIM)).json()
    assert mine["available"] is False and not any(v["on"] for v in mine["consent"].values())
    assert mine["actual_ranking_changed"] is False
    r = c.put("/api/me/history-learning/consent", headers=H(KIM), json={"kind": "behavior", "on": True})
    assert r.status_code == 403 and "시범" in r.json()["detail"]
    assert c.post("/api/me/history-learning/events", headers=H(KIM), json={"work_id": "w", "stage": "save"}).status_code == 423
    assert c.get("/api/me/rollout", headers=H(KIM)).json()["paused"] == []   # 아직 안 연 기능을 「멈춤」으로 띄우지 않는다
    assert c.get("/api/me/history-learning/ask", headers=H(KIM)).json() == {"ask": None}
    # 끄기 · 지우기는 언제나 된다
    assert c.put("/api/me/history-learning/consent", headers=H(KIM), json={"kind": "ranking", "on": False}).status_code == 200
    assert c.delete("/api/me/history-learning", headers=H(KIM)).status_code == 200


def test_pilot_member_opts_in_records_and_withdraws(client):
    c = client
    assert c.put("/api/admin/rollout/pilot", headers=H(LEAD), json={"emails": [KIM]}).status_code == 200
    assert c.put("/api/me/history-learning/consent", headers=H(LEE), json={"kind": "behavior", "on": True}).status_code == 403
    on = c.put("/api/me/history-learning/consent", headers=H(KIM), json={"kind": "behavior", "on": True}).json()
    assert on["consent"]["behavior"]["on"] and not on["consent"]["ranking"]["on"]   # 따로 고른다
    got = c.post("/api/me/history-learning/events", headers=H(KIM),
                 json={"work_id": "weekly:x", "stage": "edit", "output_kind": "weekly_report", "before": "- 시험 완료",
                       "after": "- 시험 측정 예정"}).json()
    assert got["recorded"] and got["summary"]["classes"] == {"condition": 1}
    db = json.dumps([dict(r) for r in c.engine.history_learning.store._all("SELECT * FROM hl_events")], ensure_ascii=False)
    assert "시험 완료" not in db and "측정 예정" not in db            # 본문은 남기지 않는다
    case = c.post("/api/me/history-learning/cases", headers=H(KIM),
                  json={"kind": "review", "text": "대기 구간 전체 평균을 먼저 확인한다", "work_kind": "report"}).json()["case"]
    seen = c.get("/api/me/history-learning/recall", headers=H(KIM), params={"q": "대기 평균", "work_kind": "report"}).json()
    assert [x["id"] for x in seen["cases"]] == [case["id"]]
    assert c.get("/api/me/history-learning/recall", headers=H(LEE), params={"q": "대기 평균"}).json()["cases"] == []
    assert c.get("/api/me/history-learning", headers=H(LEE)).json()["cases"] == []
    assert c.delete(f"/api/me/history-learning/cases/{case['id']}", headers=H(LEE)).status_code == 404
    counts = c.get("/api/admin/history-learning", headers=H(LEAD)).json()
    assert counts["consent_on"]["behavior"] == 1 and KIM not in json.dumps(counts) and counts["applied"] == 0
    assert c.get("/api/admin/history-learning", headers=H(KIM)).status_code == 403
    off = c.put("/api/me/history-learning/consent", headers=H(KIM), json={"kind": "behavior", "on": False}).json()
    assert off["removed"]["events"] == 1 and off["removed"]["cases"] == 1
    assert c.get("/api/me/history-learning/recall", headers=H(KIM), params={"q": "대기 평균"}).json()["cases"] == []
    # 스위치를 꺼도 철회와 삭제는 된다
    c.put("/api/admin/rollout/switches/history_learning", headers=H(LEAD), json={"state": "off", "reason": "합성 점검"})
    assert c.put("/api/me/history-learning/consent", headers=H(KIM), json={"kind": "behavior", "on": True}).status_code == 403
    assert c.delete("/api/me/history-learning", headers=H(KIM)).status_code == 200


def test_apply_moves_candidate_into_my_memory(client):
    c = client
    c.put("/api/admin/rollout/pilot", headers=H(LEAD), json={"emails": [KIM]})
    c.put("/api/me/history-learning/consent", headers=H(KIM), json={"kind": "behavior", "on": True})
    store = c.engine.history_learning.store
    acct = c.engine.ops.account_id(KIM)
    for n in range(1, 5):
        got = submit(store, acct, n)
    ask = c.get("/api/me/history-learning/ask", headers=H(KIM)).json()["ask"]
    assert ask["id"] == got["ask"]["id"] and ask["signature"] == "unit_column"
    assert c.get("/api/me/history-learning/ask", headers=H(KIM)).json() == {"ask": None}
    done = c.post(f"/api/me/history-learning/candidates/{got['ask']['id']}", headers=H(KIM), json={"answer": "apply"}).json()
    mem = c.engine.copilot_memory.shared(acct, off=True)
    assert [m["text"] for m in mem] == ["주간보고에서는 표에 단위 열을 둔다"] and done["candidate"]["memory_id"] == mem[0]["id"]
    assert mem[0]["origin"] == "behavior"
    assert c.engine.copilot_memory.shared(c.engine.ops.account_id(LEE), off=True) == []
    c.delete("/api/me/history-learning", headers=H(KIM))
    assert [m["text"] for m in c.engine.copilot_memory.shared(acct, off=True)] == ["주간보고에서는 표에 단위 열을 둔다"]  # 본인이 고른 명시 기억은 남는다


def test_switch_signal_cross_account_turns_it_off(client):
    c = client
    r = c.post("/api/admin/rollout/signals", headers=H(LEAD), json={"signal": "cross_account"}).json()
    assert "history_learning" in r["turned_off"] and c.engine.rollout.state("history_learning") == "off"


def test_copilot_behavior_forget_also_deletes_comparisons(client, tmp_path):
    c = client
    c.put("/api/admin/rollout/pilot", headers=H(LEAD), json={"emails": [KIM]})
    c.put("/api/me/history-learning/consent", headers=H(KIM), json={"kind": "ranking", "on": True})
    got = c.post("/api/me/history-learning/compare", headers=H(KIM)).json()["comparison"]
    assert got["verdict"] == "insufficient" and got["applied"] is False
    assert params(c.engine.proactive_store, KIM) == ({}, 0)            # 실제 추천이 읽는 계수는 그대로
    out = c.delete("/api/me/copilot/memory", headers=H(KIM)).json()
    assert out["deleted"]["history_comparisons"] == 1
    assert c.get("/api/me/history-learning", headers=H(KIM)).json()["comparisons"] == []


# ================================================================ 주간보고 제출 지점 (15 와 연결)
def test_weekly_submit_links_proposal_edit_save_only_with_consent(weekly_engine):  # noqa: F811
    eng = weekly_engine
    a, b = eng.items
    _draft(eng, a)
    eng.weekly.save_draft(FRI, KIM, b["id"], result="- 기타 실적", plan="- 기타 계획")
    eng.weekly.save_draft(FRI, KIM, a["id"], result="- J2 개구 평면 검토 완료\n- 조립 시험 측정 예정")
    eng.weekly_flow.submit_drafts(KIM, FRI)
    store = eng.history_learning.store
    assert store._all("SELECT * FROM hl_events") == []                 # 시범 명단 · 동의 전에는 아무것도 남기지 않는다
    eng.rollout.set_pilot([KIM], by=LEAD)
    acct = eng.ops.account_id(KIM)
    store.set_consent(acct, "behavior", True)
    eng.weekly.save_draft(FRI, KIM, a["id"], result="- J2 개구 평면 검토 완료\n- 조립 시험 측정 예정함")
    eng.weekly.save_draft(FRI, KIM, b["id"], result="- 기타 실적 정리")
    eng.weekly_flow.submit_drafts(KIM, FRI)
    chain = store.chain(acct, f"weekly:{FRI.isoformat()}:{a['id']}")
    assert [e["stage"] for e in chain] == ["proposal", "edit", "save"]
    assert chain[1]["summary"]["classes"].get("condition") == 1 and chain[2]["final_ref"].endswith(":v" + str(
        eng.weekly.personal_draft(FRI, KIM, a["id"])["version"]))
    assert store.chain(acct, f"weekly:{FRI.isoformat()}:{b['id']}")[0]["stage"] == "save"   # AI 제안이 없던 과제는 저장만
