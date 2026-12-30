"""Engine 4.18.0 · WR-01: 주간보고 양식 대조 · 시험 출력 · 금요일 취합 화면 · 시험 · 보드 기록 근거 (ADR 071).

완료 조건(통합 실행계획안 13장 3절 WR-01): 본인 초안은 비공개, 팀 PPT 는 제출본만 수록.
13장 4절 「시험 → 비서」: 미판정은 완료 실적에서 제외. 과제 · 사람 · 시험 · 보드는 모두 지어낸 것이다.
"""
from __future__ import annotations

import hashlib
import json
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from core.api_server import create_app
from core.db_utils import connect
from core.schemas import ProjectBlackboard
from core.weekly_collect import box_lines, import_plan, line_changes, likeness, template_map
from core.weekly_evidence import collect
from core.weekly_writer import verify
from core.work_calendar import KST

from .conftest import make_engine
from .test_platform_4440_weekly_deck import make_template

LEAD, KIM, PARK = "lead@example.com", "kim@example.com", "park@example.com"
FRI = date(2027, 1, 8)
THU_13 = datetime(2027, 1, 7, 13, 0, tzinfo=KST)
SECRET = "비공개초안문장ZQ"


def _utc(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=KST).astimezone(timezone.utc).isoformat()


def _text(path):
    return "\n".join(sh.text_frame.text for s in Presentation(str(path)).slides for sh in s.shapes if sh.has_text_frame)


@pytest.fixture
def engine(settings, tmp_path):
    settings.lead_emails = (LEAD,)
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    eng.ops.upsert_user(PARK, display_name="박설계", role="member", slack_user_id="UPARK")
    eng.bb.save_project(ProjectBlackboard(project_id="pA", project_name="가상 과제 가"))
    a, b = eng.weekly_flow.add_items("가상 과제 가\n가상 과제 나", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM, PARK], project_ids=["pA"])
    eng.weekly_flow.set_item(b["id"], owners=[KIM])
    tpl = make_template(tmp_path / "보고_20261228.pptx")
    eng.weekly_flow.register_template(tpl.read_bytes(), tpl.name, LEAD)
    eng.items = (a, b)
    return eng


# ================================================================ 1. 양식 대조
def test_template_map_sorts_same_similar_missing_and_unregistered():
    items = [{"id": "i1", "title": "가상 과제 가"}, {"id": "i2", "title": "가상 과제 나"}, {"id": "i3", "title": "전혀 다른 일"}]
    heads = {"result": ["지난주 과제 X (예시상사)", "기타"], "plan": ["가상 과제 가", "가상 과제 나 (예시상사)", "기타"]}
    got = template_map(items, heads)
    by = {r["id"]: r for r in got["items"]}
    assert by["i1"]["plan"]["status"] == "same" and by["i1"]["status"] == "similar"   # 실적 칸 머리 줄은 지난주 이름
    assert by["i2"]["plan"] == {"heading": "가상 과제 나 (예시상사)", "status": "similar", "score": 0.8}
    assert by["i3"]["status"] == "missing" and by["i3"]["plan"] is None
    loose = {h["heading"]: h for h in got["headings"]}
    assert loose["기타"]["skip"] and not loose["지난주 과제 X (예시상사)"]["skip"]
    assert got["count"] == {"same": 0, "similar": 2, "missing": 1, "unregistered": 1}


def test_import_plan_keeps_similar_names_as_candidates_not_duplicates():
    items = [{"id": "i1", "title": "가상 과제 나"}]
    plan = import_plan(["가상 과제 가", "가상 과제 나 (예시상사)", "가상 과제 나", "기타", " "], items)
    assert plan["new"] == ["가상 과제 가"]
    assert plan["similar"] == [{"heading": "가상 과제 나 (예시상사)", "item_id": "i1", "title": "가상 과제 나", "score": 0.8}]
    assert likeness("A-1 회로", "a1회로") == 1.0 and likeness("", "x") == 0.0


def test_setup_check_reports_map_and_template_facts(engine):
    got = engine.weekly_flow.setup_check()
    assert got["template"]["mode"] == "textbox" and got["template"]["file_present"] and len(got["template"]["sha256"]) == 12
    keys = {i["key"] for i in got["issues"]}
    assert "template_loose" in keys and got["map"]["count"]["unregistered"] == 1
    assert {r["title"]: r["co_owned"] for r in got["items"]} == {"가상 과제 가": True, "가상 과제 나": False}
    assert "stored_path" not in json.dumps(got["template"])


# ================================================================ 2. 시험 출력
def test_trial_puts_one_item_on_a_copy_and_keeps_the_original(engine):
    from core.weekly_collect import trial, trial_file, trial_info

    a, _ = engine.items
    tpl = engine.weekly.template()
    digest = hashlib.sha256(Path(tpl["stored_path"]).read_bytes()).hexdigest()
    got = trial(engine.weekly_flow, a["id"], LEAD)
    body = _text(trial_file(engine.weekly_flow))
    assert "가상 과제 가" in body and "(시험 출력) 실적 세부 줄" in body and "가상 과제 나" not in body
    assert "지난주 실적 줄" not in body                                     # 양식의 지난 글은 남기지 않는다
    assert got["styles"]["plan"]["heading"]["size_pt"] == 9.0 and got["styles"]["plan"]["heading"]["bold"]
    assert got["styles"]["result"]["detail"]["size_pt"] == 7.0 and got["styles"]["plan"]["heading"]["bullet"]
    assert hashlib.sha256(Path(tpl["stored_path"]).read_bytes()).hexdigest() == digest
    assert engine.weekly.draft(FRI) is None                                   # 팀 초안 판본으로 남기지 않는다
    assert trial_info(engine.weekly_flow)["current"] and got["filename"].startswith("시험출력_")
    with pytest.raises(KeyError):
        trial(engine.weekly_flow, "없는과제", LEAD)


# ================================================================ 3. 금요일 취합 화면 · 비공개
def test_board_takes_only_submitted_text_and_hides_personal_drafts(engine):
    a, b = engine.items
    engine.weekly.save_draft(FRI, KIM, b["id"], result="- " + SECRET, plan="- 초안 계획")
    engine.weekly.set_ai_settings(KIM, enabled=True, style="문체선호비밀값")
    engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "- 시제품 3대 측정", "plan": "- 재측정"}},
                         refs={a["id"]: [{"id": "E7777777", "source": "activity"}]})
    engine.weekly.submit(FRI, PARK, {a["id"]: {"result": "- 시제품 4대 측정", "plan": "- 재측정"}})
    from core.weekly_collect import board as make_board

    board = make_board(engine.weekly_flow, FRI)
    dumped = json.dumps(board, ensure_ascii=False)
    for hidden in (SECRET, "초안 계획", "E7777777", "문체선호비밀값"):
        assert hidden not in dumped
    rows = {r["title"]: r for r in board["items"]}
    assert rows["가상 과제 가"]["submitted"] == 2 and rows["가상 과제 가"]["co_owned"]
    assert rows["가상 과제 가"]["plan_lines"] == ["- 재측정"] and rows["가상 과제 가"]["conflicts"]
    assert rows["가상 과제 나"]["submitted"] == 0 and rows["가상 과제 나"]["result_lines"] == []
    assert board["status"]["missing"] == ["김연구"] and board["status"]["submitted"] == 1
    draft = engine.weekly_flow.make_draft(FRI, by=LEAD)
    body = _text(draft["stored_path"])
    assert SECRET not in body and "E7777777" not in body and "시제품 3대 측정" in body


def test_overflow_names_the_first_item_past_the_limit():
    items = [{"title": f"과제 {i}", "result_lines": ["- a", "- b", "- c"], "plan_lines": []} for i in range(10)]
    n, first = box_lines(items, "result_lines")
    assert n == 40 and first == "과제 8"          # 4줄씩: 아홉째 과제(과제 8)에서 32줄을 넘는다
    assert box_lines(items, "plan_lines") == (20, None)


def test_resubmission_after_draft_counts_changed_lines(engine):
    from core.weekly_collect import board

    a, b = engine.items
    engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "- 한 일", "plan": "- 할 일"}, b["id"]: {"result": "- 나 일", "plan": "- 나 계획"}})
    engine.weekly_flow.make_draft(FRI, by=LEAD)
    assert board(engine.weekly_flow, FRI)["after_draft"]["changed_lines"] == 0
    engine.weekly.submit(FRI, KIM, {a["id"]: {"result": "- 한 일\n- 추가한 일", "plan": "- 할 일"}})
    got = board(engine.weekly_flow, FRI)
    assert got["after_draft"]["items"] == [{"id": a["id"], "title": "가상 과제 가", "added": 1, "removed": 0}]
    assert got["draft"]["version"] == 1 and got["draft"]["compared"]
    assert line_changes({}, [{"id": "x", "title": "t", "result_lines": ["- a"], "plan_lines": []}])[0]["added"] == 1


# ================================================================ 4. 시험 · 보드 기록 근거
def _lab_row(conn, rid, owner, verdict, sample, *, purpose="acceptance", share="team", at, value=12.0, outside=0.0, plan="lp1"):
    body = {"test_no": "T03", "title": "점등 시간", "value": value, "unit": "ms", "outside": outside,
            "next_action": "반복 횟수를 채워 재측정" if verdict == "INDETERMINATE" else ""}
    conn.execute("INSERT INTO lab_results(id, project_id, plan_id, upload_sha, sample_id, sample_json, purpose, verdict, share, owner, "
                 "result_json, dir, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (rid, "pA", plan, "s" + rid, sample, "{}", purpose, verdict, share, owner, json.dumps(body), "", at))


def test_lab_results_feed_evidence_and_indeterminate_never_backs_done(engine):
    with closing(connect(engine.settings.db_path)) as conn, conn:
        _lab_row(conn, "r1", KIM, "PASS", "B-01", at=_utc(2027, 1, 5, 10))
        _lab_row(conn, "r2", KIM, "FAIL", "B-02", at=_utc(2027, 1, 5, 11), value=21.5, outside=1.5)
        _lab_row(conn, "r3", KIM, "INDETERMINATE", "B-03", at=_utc(2027, 1, 5, 12))
        _lab_row(conn, "r4", KIM, "PASS", "B-04", purpose="comparison", at=_utc(2027, 1, 5, 13))
        _lab_row(conn, "r5", KIM, "PASS", "B-05", share="lead_only", at=_utc(2027, 1, 5, 14))
        _lab_row(conn, "r6", PARK, "PASS", "B-06", at=_utc(2027, 1, 5, 15))               # 다른 사람 결과
        _lab_row(conn, "r0", KIM, "FAIL", "B-01", at=_utc(2027, 1, 5, 9))                 # 같은 시료 이전 결과
    a, _ = engine.items
    item = next(i for i in collect(engine, KIM, FRI, THU_13)["items"] if i["item_id"] == a["id"])
    labs = {e["kind"]: e for e in item["evidence"] if e["source"] == "lab"}
    texts = [e["text"] for e in item["evidence"] if e["source"] == "lab"]
    assert labs["test_pass"]["can_back_done"] and "B-01 통과 (12 ms)" in labs["test_pass"]["text"]
    assert labs["test_fail"]["can_back_done"] and "기준 초과 (21.5 ms)" in labs["test_fail"]["text"]
    assert not labs["test_open"]["can_back_done"] and "측정 보완 필요" in labs["test_open"]["text"]
    assert not labs["test_compare"]["can_back_done"]
    assert labs["test_summary"]["text"] == "T03 점등 시간 시험 3건 중 1건 통과, 1건 기준 벗어남, 1건 측정 보완 필요"
    assert not labs["test_summary"]["can_back_done"]                    # 미판정이 남아 있으면 묶음 줄은 완료 근거가 아님
    assert not any("B-05" in t or "B-06" in t for t in texts) and sum("B-01" in t for t in texts) == 1
    assert any("팀장 전용 시험 결과 1건" in n for n in item["notes"])
    park = next(i for i in collect(engine, PARK, FRI, THU_13)["items"] if i["item_id"] == a["id"])
    assert [e["text"] for e in park["evidence"] if e["source"] == "lab"] == ["T03 점등 시간 시료 B-06 통과 (12 ms)"]
    # 작성기 검증: 미판정 하나만 든 「완료」는 낮추고, 묶음 줄의 건수는 근거 글에 있어 수치 경고가 없다
    bundle = {"items": [item]}
    ans = {"items": [{"item_id": a["id"], "results": [
        {"text": "T03 점등 시간 시험 3건 중 1건 통과, 1건 기준 벗어남, 1건 측정 보완 필요", "state": "in_progress",
         "evidence_ids": [labs["test_summary"]["id"], labs["test_pass"]["id"]]},
        {"text": "B-03 재측정 완료", "state": "done", "evidence_ids": [labs["test_open"]["id"]]}], "plans": []}]}
    out = verify(ans, bundle)["items"][a["id"]]
    states = [r["state"] for r in out["lines"]["results"]]
    assert states == ["in_progress", "check"]
    assert not any("수치" in w and "3건" in w for w in out["warnings"])


def test_board_write_evidence_stops_at_the_write_step(engine):
    from core.fw_flash import FlashStore

    FlashStore(engine.settings.db_path)
    rows = [("j1", "verified", KIM, _utc(2027, 1, 6, 10), "", "", ""), ("j2", "waiting", KIM, "", "", "", ""),
            ("j3", "verified", PARK, _utc(2027, 1, 6, 11), "confirmed", KIM, _utc(2027, 1, 6, 12)),
            ("j4", "verify_failed", KIM, _utc(2027, 1, 6, 13), "", "", "")]
    with closing(connect(engine.settings.db_path)) as conn, conn:
        conn.execute("INSERT INTO fw_hex(id, project_id, board, rev, mcu_part, name, sha256, bytes, info_json, uploaded_by, uploaded_at, data) "
                     "VALUES ('h1','pA','B판','R1','MCU','빌드_008.hex','x',1,'{}',?, '', x'00')", (KIM,))
        for jid, state, who, fin, beh, beh_by, beh_at in rows:
            conn.execute("INSERT INTO fw_flash_jobs(id, project_id, board, rev, mcu_part, kind, hex_id, device, email, hostname, state, "
                         "requested_by, requested_at, created, finished_at, behavior, behavior_by, behavior_at) "
                         "VALUES (?,'pA','B판','R1','MCU','write','h1','d1',?,'pc',?,?,'',0,?,?,?,?)",
                         (jid, who, state, who, fin, beh, beh_by, beh_at))
    a, _ = engine.items
    item = next(i for i in collect(engine, KIM, FRI, THU_13)["items"] if i["item_id"] == a["id"])
    board = [(e["kind"], e["can_back_done"], e["text"]) for e in item["evidence"] if e["source"] == "board"]
    assert ("board_write", True, "B판 R1 · 빌드_008.hex 보드 기록 · 기록 데이터 대조 통과(실물 동작은 별도 확인)") in board
    assert ("board_behavior", True, "B판 R1 · 빌드_008.hex 실물 동작 확인") in board        # 다른 사람 기록이라도 본인이 확인한 동작
    assert ("board_write_failed", False, "B판 R1 · 빌드_008.hex 보드 기록 뒤 대조 실패") in board
    assert len(board) == 3                                                                   # 대기 · 남의 기록 끝은 뺀다


# ================================================================ 5. 웹 API
def test_api_board_and_trial_are_lead_only(settings, tmp_path):
    settings.lead_emails, settings.require_cf_access = (LEAD,), True
    eng = make_engine(settings)
    eng.ops.upsert_user(LEAD, display_name="한팀장", role="lead", slack_user_id="ULEAD")
    eng.ops.upsert_user(KIM, display_name="김연구", role="member", slack_user_id="UKIM")
    a, = eng.weekly_flow.add_items("가상 과제 나", LEAD)
    eng.weekly_flow.set_item(a["id"], owners=[KIM])
    tpl = make_template(tmp_path / "보고_20261228.pptx")
    eng.weekly_flow.register_template(tpl.read_bytes(), tpl.name, LEAD)
    eng.weekly.save_draft(FRI, KIM, a["id"], result="- " + SECRET, plan="- p")
    hl, hk = ({"Cf-Ray": "8abc-ICN", "Cf-Connecting-Ip": "203.0.113.7", "Cf-Access-Authenticated-User-Email": e} for e in (LEAD, KIM))
    with TestClient(create_app(eng)) as c:
        assert c.get("/api/admin/weekly/board", headers=hk, params={"week": "2027-01-08"}).status_code == 403
        got = c.get("/api/admin/weekly/board", headers=hl, params={"week": "2027-01-08"})
        assert got.status_code == 200 and SECRET not in got.text and got.json()["week"] == "2027-01-08"
        assert got.json()["setup"]["map"]["count"]["similar"] == 1
        tem = c.get("/api/admin/weekly/template", headers=hl).json()
        assert tem["headings"] == ["가상 과제 가"] and tem["similar"][0]["title"] == "가상 과제 나"
        imp = c.post("/api/admin/weekly/items/from-template", headers=hl).json()
        assert [x["title"] for x in imp["added"]] == ["가상 과제 가"] and imp["similar"][0]["heading"] == "가상 과제 나 (예시상사)"
        assert c.post("/api/admin/weekly/template/trial", headers=hk, json={"item_id": a["id"]}).status_code == 403
        assert c.get("/api/admin/weekly/template/trial", headers=hl).status_code == 404
        assert c.post("/api/admin/weekly/template/trial", headers=hl, json={"item_id": "없음"}).status_code == 404
        tr = c.post("/api/admin/weekly/template/trial", headers=hl, json={"item_id": a["id"]})
        assert tr.status_code == 200 and tr.json()["original_kept"] and "stored_path" not in tr.text
        f = c.get("/api/admin/weekly/template/trial", headers=hl)
        assert f.status_code == 200 and f.content[:2] == b"PK"
        assert c.get("/api/admin/weekly/template/trial", headers=hk).status_code == 403
        assert eng.weekly.draft(FRI) is None
